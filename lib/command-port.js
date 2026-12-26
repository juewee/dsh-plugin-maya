/**
 * Maya command-port client.
 *
 * Maya's command port (opened in Maya with
 * `cmds.commandPort(name=":6000", sourceType="python")`) executes Python text
 * sent over the socket. Its native reply is the value of the last expression
 * (`<value>\n\0`), not a pipe of printed text.
 *
 * Two framed modes are supported:
 *  - script (default): base64-wrap a script, run it via exec(), capture printed
 *    output and tracebacks, and end with a random sentinel line.
 *  - query: evaluate the code in an expression that returns one JSON envelope.
 *    The last expression's value is the `result` (JSON-safe); print() text keeps
 *    going to `stdout`, with no print/sentinel scraping by the caller.
 */
import { randomBytes } from 'node:crypto';
import net from 'node:net';

const MAX_RESPONSE_BYTES = 512 * 1024;

/** Error thrown when Maya's command port is not reachable. */
export class MayaPortUnavailableError extends Error {
  constructor(host, port, cause) {
    super(
      'Maya command port ' + host + ':' + port + ' is not reachable (' + (cause?.code ?? cause?.message ?? 'unknown') + '). '
      + 'Open it inside Maya with: import maya.cmds as cmds; cmds.commandPort(name=":' + port + '", sourceType="python") '
      + '— or persist it in userSetup.py under <documents>/maya/<version>/scripts/.',
    );
    this.name = 'MayaPortUnavailableError';
    this.code = cause?.code;
  }
}

/** Build the single-line Python statement Maya will execute. */
function buildStatement(payload, melWrapper) {
  const encoded = Buffer.from(payload, 'utf8').toString('base64');
  const inner = "exec(compile(__import__('base64').b64decode('" + encoded + "').decode('utf-8'),'<dsh-maya>','exec'))";
  return melWrapper ? 'python("' + inner + '")' : inner;
}

/** Build the wrapper program: run the user code, then always print the sentinel. */
function buildPayload(code, sentinel) {
  const literal = JSON.stringify(code);
  return [
    'import traceback as _dsh_tb',
    '_dsh_src = ' + literal,
    '_dsh_ok = 1',
    'try:',
    '    exec(compile(_dsh_src, "<dsh-maya>", "exec"), {"__name__": "__dsh_maya__"})',
    'except BaseException:',
    '    _dsh_ok = 0',
    '    print(_dsh_tb.format_exc())',
    'print("' + sentinel + '" + str(_dsh_ok))',
  ].join('\n');
}

/** Build the query-mode program: evaluate the last expression, keep logs separate. */
function buildQueryPayload(code) {
  return [
    '_dsh_src = ' + JSON.stringify(code),
    'import ast as _dsh_ast, contextlib as _dsh_ctx, io as _dsh_io, json as _dsh_json, traceback as _dsh_tb',
    'def _dsh_jsonable(_v, _depth=0):',
    '    if _depth > 8:',
    '        return str(_v)',
    '    if _v is None or isinstance(_v, (bool, int, str)):',
    '        return _v',
    '    if isinstance(_v, float):',
    '        return _v if _v == _v and _v not in (float("inf"), float("-inf")) else str(_v)',
    '    if isinstance(_v, (list, tuple, set, frozenset)):',
    '        return [_dsh_jsonable(_x, _depth + 1) for _x in _v]',
    '    if isinstance(_v, dict):',
    '        return {str(_k): _dsh_jsonable(_x, _depth + 1) for _k, _x in _v.items()}',
    '    try:',
    '        return [_dsh_jsonable(_x, _depth + 1) for _x in _v]',
    '    except Exception:',
    '        return str(_v)',
    '_dsh_env = {"ok": True, "result": None, "hasResult": False, "resultType": None, "stdout": "", "stderr": "", "error": None}',
    '_dsh_out, _dsh_err = _dsh_io.StringIO(), _dsh_io.StringIO()',
    '_dsh_ns = {"__name__": "__dsh_maya_query__"}',
    'try:',
    '    _dsh_tree = _dsh_ast.parse(_dsh_src, "<dsh-maya>", "exec")',
    '    _dsh_last = None',
    '    if _dsh_tree.body and isinstance(_dsh_tree.body[-1], _dsh_ast.Expr):',
    '        _dsh_last = _dsh_tree.body.pop()',
    '    with _dsh_ctx.redirect_stdout(_dsh_out), _dsh_ctx.redirect_stderr(_dsh_err):',
    '        if _dsh_tree.body:',
    '            exec(compile(_dsh_tree, "<dsh-maya>", "exec"), _dsh_ns)',
    '        if _dsh_last is not None:',
    '            _dsh_val = eval(compile(_dsh_ast.Expression(_dsh_last.value), "<dsh-maya>", "eval"), _dsh_ns)',
    '            _dsh_env["hasResult"] = True',
    '            _dsh_env["resultType"] = type(_dsh_val).__name__',
    '            _dsh_env["result"] = _dsh_jsonable(_dsh_val)',
    'except BaseException:',
    '    _dsh_env["ok"] = False',
    '    _dsh_env["error"] = _dsh_tb.format_exc()',
    'finally:',
    '    _dsh_env["stdout"] = _dsh_out.getvalue()',
    '    _dsh_env["stderr"] = _dsh_err.getvalue()',
    '__dsh_query__ = _dsh_env',
  ].join('\n');
}

/** Build the ONE expression Maya evaluates and returns over the socket in query mode. */
function buildQueryExpression(code, melWrapper) {
  const encoded = Buffer.from(buildQueryPayload(code), 'utf8').toString('base64');
  const expression = "(lambda _json: (lambda _ns: (exec(compile(__import__('base64').b64decode('" + encoded
    + "').decode('utf-8'), '<dsh-maya-query>', 'exec'), _ns), _json.dumps(_ns['__dsh_query__']))[1])({'__name__': '__dsh_maya_query__'}))(__import__('json'))";
  return melWrapper ? 'python("' + expression + '")' : expression;
}

/**
 * Execute Python inside a running Maya GUI.
 *
 * `mode: "script"` (default) captures printed output and tracebacks.
 * `mode: "query"` evaluates the last expression and returns its JSON-safe value
 * as `result`; print() logs stay in `stdout`/`stderr`.
 * @param {object} options
 * @param {string} options.code Python source to execute inside Maya.
 * @param {string} [options.host] command port host.
 * @param {number} [options.port] command port port.
 * @param {number} [options.timeoutMs] overall budget.
 * @param {boolean} [options.melWrapper] wrap in MEL `python("...")` for ports opened with sourceType="mel".
 * @param {'script'|'query'} [options.mode] capture-printed-script mode or typed last-expression query mode.
 * @param {AbortSignal} [options.signal] cooperative cancellation.
 * @returns {Promise<{ok: boolean, mode: string, output: string, result?: any, hasResult?: boolean, resultType?: string|null, stdout?: string, stderr?: string, error?: string|null, truncated: boolean, elapsedMs: number, host: string, port: number}>}
 */
export function runInMaya({ code, host = '127.0.0.1', port = 6000, timeoutMs = 20000, melWrapper = false, mode = 'script', signal }) {
  if (mode === 'query') return runQueryInMaya({ code, host, port, timeoutMs, melWrapper, signal });
  if (mode !== 'script') throw new Error('unsupported Maya command mode: ' + mode);
  const sentinel = '__DSH_MAYA_DONE_' + randomBytes(6).toString('hex') + '__';
  const statement = buildStatement(buildPayload(code, sentinel), melWrapper);
  const started = Date.now();
  const maxBytes = 512 * 1024;

  return new Promise((resolve, reject) => {
    let settled = false;
    let buffer = '';
    let truncated = false;
    let truncatedNoted = false;
    const socket = new net.Socket();

    const finish = (fn, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(deadline);
      signal?.removeEventListener?.('abort', onAbort);
      socket.destroy();
      fn(value);
    };

    const onAbort = () => finish(reject, new Error('maya_cmd aborted by caller'));
    const deadline = setTimeout(() => {
      finish(resolve, {
        ok: false,
        output: clean(buffer, statement) + (buffer ? '\n' : '') + '[timeout after ' + timeoutMs + 'ms — Maya may still be executing]',
        truncated,
        elapsedMs: Date.now() - started,
        host,
        port,
      });
    }, timeoutMs);

    if (signal) {
      if (signal.aborted) return finish(reject, new Error('maya_cmd aborted before dispatch'));
      signal.addEventListener('abort', onAbort, { once: true });
    }

    socket.setTimeout(timeoutMs);
    socket.setEncoding('utf8');
    socket.on('error', (error) => finish(reject, new MayaPortUnavailableError(host, port, error)));
    socket.on('timeout', () => finish(reject, new MayaPortUnavailableError(host, port, { code: 'ETIMEDOUT' })));
    socket.on('close', () => {
      if (buffer.includes(sentinel)) return;
      finish(resolve, {
        ok: false,
        output: clean(buffer, statement) + (buffer ? '\n' : '') + '[connection closed before Maya reported completion]',
        truncated,
        elapsedMs: Date.now() - started,
        host,
        port,
      });
    });
    socket.on('data', (chunk) => {
      if (buffer.length < maxBytes) {
        buffer += chunk.toString('utf8');
        if (buffer.length > maxBytes) {
          truncated = true;
          buffer = buffer.slice(0, maxBytes);
          if (!truncatedNoted) {
            truncatedNoted = true;
            buffer += '\n[... output truncated at ' + maxBytes + ' bytes ...]\n';
          }
        }
      } else {
        truncated = true;
      }
      const index = buffer.indexOf(sentinel);
      if (index === -1) return;
      const ok = buffer.slice(index + sentinel.length, index + sentinel.length + 1) === '1';
      finish(resolve, {
        ok,
        output: clean(buffer.slice(0, index), statement),
        truncated,
        elapsedMs: Date.now() - started,
        host,
        port,
      });
    });

    socket.connect(port, host, () => {
      socket.write(statement + '\n');
    });
  });
}

/** Query-mode socket client: Maya returns the JSON envelope as the last-expression value. */
function runQueryInMaya({ code, host, port, timeoutMs, melWrapper, signal }) {
  const statement = buildQueryExpression(code, melWrapper);
  const started = Date.now();
  return new Promise((resolve, reject) => {
    let settled = false;
    let buffer = '';
    let truncated = false;
    const socket = new net.Socket();

    const finish = (fn, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(deadline);
      signal?.removeEventListener?.('abort', onAbort);
      socket.destroy();
      fn(value);
    };
    const failure = (message, raw = buffer, extra = {}) => ({
      ok: false,
      mode: 'query',
      result: null,
      hasResult: false,
      resultType: null,
      stdout: '',
      stderr: '',
      error: message,
      output: clean(raw, statement) + (raw ? '\n' : '') + '[' + message + ']',
      truncated,
      elapsedMs: Date.now() - started,
      host,
      port,
      ...extra,
    });
    const onAbort = () => finish(reject, new Error('maya_cmd aborted by caller'));
    const deadline = setTimeout(() => {
      finish(resolve, failure('timeout after ' + timeoutMs + 'ms — Maya may still be executing'));
    }, timeoutMs);

    if (signal) {
      if (signal.aborted) return finish(reject, new Error('maya_cmd aborted before dispatch'));
      signal.addEventListener('abort', onAbort, { once: true });
    }

    socket.setTimeout(timeoutMs);
    socket.setEncoding('utf8');
    socket.on('error', (error) => finish(reject, new MayaPortUnavailableError(host, port, error)));
    socket.on('timeout', () => finish(reject, new MayaPortUnavailableError(host, port, { code: 'ETIMEDOUT' })));
    socket.on('close', () => {
      if (!settled) finish(resolve, failure('connection closed before Maya returned a query result'));
    });
    socket.on('data', (chunk) => {
      const text = chunk.toString('utf8');
      if (truncated) {
        if (text.includes('\0')) finish(resolve, failure('query response exceeded ' + MAX_RESPONSE_BYTES + ' bytes', buffer, { truncated: true }));
        return;
      }
      buffer += text;
      const nul = buffer.indexOf('\0');
      if (nul !== -1) {
        finish(resolve, decodeQueryResponse(buffer.slice(0, nul), statement, {
          truncated,
          elapsedMs: Date.now() - started,
          host,
          port,
        }));
        return;
      }
      if (buffer.length > MAX_RESPONSE_BYTES) {
        truncated = true;
        buffer = buffer.slice(0, MAX_RESPONSE_BYTES);
      }
    });

    socket.connect(port, host, () => {
      socket.write(statement + '\n');
    });
  });
}

/** Parse the JSON envelope returned by buildQueryExpression. */
function decodeQueryResponse(raw, statement, { truncated, elapsedMs, host, port }) {
  const text = clean(raw, statement).trim();
  let env = null;
  if (!truncated) {
    try {
      env = JSON.parse(text);
    } catch {
      const first = text.indexOf('{');
      const last = text.lastIndexOf('}');
      if (first !== -1 && last > first) {
        try { env = JSON.parse(text.slice(first, last + 1)); } catch { /* not JSON */ }
      }
    }
  }
  if (!env || typeof env !== 'object' || Array.isArray(env)) {
    return {
      ok: false,
      mode: 'query',
      result: null,
      hasResult: false,
      resultType: null,
      stdout: '',
      stderr: '',
      error: 'Maya returned a non-JSON query response' + (truncated ? ' (truncated)' : ''),
      output: text,
      truncated,
      elapsedMs,
      host,
      port,
    };
  }
  const stdout = typeof env.stdout === 'string' ? env.stdout : '';
  const stderr = typeof env.stderr === 'string' ? env.stderr : '';
  const error = typeof env.error === 'string' ? env.error : null;
  return {
    ok: env.ok === true,
    mode: 'query',
    result: Object.prototype.hasOwnProperty.call(env, 'result') ? env.result : null,
    hasResult: Boolean(env.hasResult),
    resultType: typeof env.resultType === 'string' ? env.resultType : null,
    stdout,
    stderr,
    error,
    output: joinStreams(stdout, stderr),
    truncated,
    elapsedMs,
    host,
    port,
  };
}

/** Join captured streams for the generic `output` field. */
function joinStreams(stdout, stderr) {
  return [stdout, stderr].map((text) => String(text ?? '').replace(/\n+$/, '')).filter(Boolean).join('\n');
}

/** Drop the echoed command line and normalize line endings. */
function clean(text, statement) {
  let out = text.replace(/\r\n/g, '\n');
  const head = statement.slice(0, 60);
  if (out.startsWith(head)) {
    const newline = out.indexOf('\n');
    out = newline === -1 ? '' : out.slice(newline + 1);
  }
  return out.replace(/^\n+/, '').replace(/\n+$/, '');
}

/**
 * Probe a command port without running user code.
 * @param {object} options
 * @param {string} [options.host]
 * @param {number} [options.port]
 * @param {number} [options.timeoutMs]
 * @returns {Promise<{reachable: boolean, detail: string}>}
 */
export function probePort({ host = '127.0.0.1', port = 6000, timeoutMs = 1500 }) {
  return new Promise((resolve) => {
    const socket = new net.Socket();
    let done = false;
    const finish = (reachable, detail) => {
      if (done) return;
      done = true;
      socket.destroy();
      resolve({ reachable, detail });
    };
    socket.setTimeout(timeoutMs);
    socket.on('error', (error) => finish(false, error.code ?? error.message));
    socket.on('timeout', () => finish(false, 'ETIMEDOUT'));
    socket.on('close', () => finish(false, 'closed'));
    socket.connect(port, host, () => finish(true, 'listening'));
  });
}
