"""Persistent headless Maya session driver for dsh-plugin-maya.

Started once by lib/session.js as `mayapy.exe session-driver.py <token>`. It reads
one JSON request per line from stdin, executes the request's Python source in a
persistent namespace, and answers with one sentinel-framed JSON line on stdout:

    __DSH_SESSION_<token>__{"ok": true, "stdout": "...", ...}__END__<token>

The sentinel lets the client separate protocol messages from anything the user's
code writes straight to file descriptor 1, so the protocol survives a stray
`os.write(1, ...)` or a C extension printing to the real stdout.

Protocol:
    {"action": "run", "id": "...", "code": "...", "mode": "script"}   capture printed output
    {"action": "run", "id": "...", "code": "...", "mode": "query"}    also return the last expression
    {"action": "shutdown", "id": "..."}             reply, then exit

Because the namespace is reused, variables, imports and the loaded scene persist
between requests: this is a Maya session, not a fresh interpreter per call.
"""

import ast
import io
import json
import os
import sys
import time
import traceback

TOKEN = sys.argv[1] if len(sys.argv) > 1 else "local"
_real_stdout = sys.stdout
_real_stderr = sys.stderr


def _emit(payload):
    _real_stdout.write("__DSH_SESSION_%s__%s__END__%s\n" % (TOKEN, json.dumps(payload), TOKEN))
    _real_stdout.flush()


def _scene_state():
    """Cheap snapshot of the session scene, for status lines and reports."""
    try:
        import maya.cmds as cmds
        selection = cmds.ls(selection=True) or []
        return {
            "file": cmds.file(query=True, sceneName=True) or None,
            "modified": bool(cmds.file(query=True, modified=True)),
            "nodes": len(cmds.ls()),
            "selection": selection[:20],
        }
    except BaseException:
        return None


def _jsonable(_v, _depth=0):
    """Convert a query result into a JSON-safe value without losing structure."""
    if _depth > 8:
        return str(_v)
    if _v is None or isinstance(_v, (bool, int, str)):
        return _v
    if isinstance(_v, float):
        return _v if _v == _v and _v not in (float("inf"), float("-inf")) else str(_v)
    if isinstance(_v, (list, tuple, set, frozenset)):
        return [_jsonable(_x, _depth + 1) for _x in _v]
    if isinstance(_v, dict):
        return {str(_k): _jsonable(_x, _depth + 1) for _k, _x in _v.items()}
    try:
        return [_jsonable(_x, _depth + 1) for _x in _v]
    except Exception:
        return str(_v)


def main():
    import maya.standalone
    maya.standalone.initialize(name="python")
    import maya.cmds as cmds

    _emit({
        "event": "ready",
        "pid": os.getpid(),
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "appDir": os.environ.get("MAYA_APP_DIR") or None,
        "elapsedMs": 0,
        "scene": _scene_state(),
    })

    namespace = {"__name__": "__dsh_maya_session__", "__doc__": None, "cmds": cmds}

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except Exception:
            continue

        request_id = request.get("id")
        if request.get("action") == "shutdown":
            _emit({"id": request_id, "ok": True, "stdout": "", "stderr": "", "event": "bye", "scene": _scene_state()})
            return 0

        code = request.get("code", "")
        mode = "query" if request.get("mode") == "query" else "script"
        captured_out, captured_err = io.StringIO(), io.StringIO()
        started = time.time()
        ok, error = True, None
        has_result, result, result_type = False, None, None
        sys.stdout, sys.stderr = captured_out, captured_err
        try:
            if mode == "query":
                tree = ast.parse(code, "<dsh-maya-session>", "exec")
                last = None
                if tree.body and isinstance(tree.body[-1], ast.Expr):
                    last = tree.body.pop()
                if tree.body:
                    exec(compile(tree, "<dsh-maya-session>", "exec"), namespace)
                if last is not None:
                    value = eval(compile(ast.Expression(last.value), "<dsh-maya-session>", "eval"), namespace)
                    has_result, result_type, result = True, type(value).__name__, _jsonable(value)
            else:
                exec(compile(code, "<dsh-maya-session>", "exec"), namespace)
        except BaseException:
            ok = False
            error = traceback.format_exc()
        finally:
            sys.stdout, sys.stderr = _real_stdout, _real_stderr

        payload = {
            "id": request_id,
            "ok": ok,
            "mode": mode,
            "stdout": captured_out.getvalue(),
            "stderr": captured_err.getvalue(),
            "error": error,
            "elapsedMs": int((time.time() - started) * 1000),
            "scene": _scene_state(),
        }
        if mode == "query":
            payload.update({"hasResult": has_result, "resultType": result_type, "result": result if has_result else None})
        _emit(payload)

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BaseException:
        _emit({"event": "fatal", "error": traceback.format_exc()})
        sys.exit(1)
