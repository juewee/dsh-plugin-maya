#!/usr/bin/env node
// Local stdio only. The Python execution tools have the user's privileges.
import { createInterface } from 'node:readline';
import { readFileSync } from 'node:fs';
import { apply } from '../lib/index.js';

const { version } = JSON.parse(readFileSync(new URL('../package.json', import.meta.url)));
const tools = new Map();
let dispose;
apply({
  tools: { register: tool => tools.set(tool.name, tool) },
  on(event, fn) { if (event === 'dispose') dispose = fn; },
});

const versions = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];
const limit = Math.max(512, Math.min(65536, Number(process.env.MAYA_REPORT_LIMIT) || 4000));
function compact(message) {
  if (message.length <= limit) return message;
  return message.slice(0, limit - 240) + '\n… truncated (MAYA_REPORT_LIMIT) …\n' + message.slice(-180);
}

async function invoke(name, args = {}, signal) {
  try {
    const tool = tools.get(name);
    if (!tool) throw new Error('Unknown tool: ' + name);
    const value = await tool.execute(args, { signal });
    return { content: [{ type: 'text', text: compact(value.report) }], isError: value.ok === false };
  } catch (error) {
    return { content: [{ type: 'text', text: compact(error.message || String(error)) }], isError: true };
  }
}

function send(id, result, error) {
  process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id, result, error }) + '\n');
}

async function handle(req, signal) {
  const { method, params = {}, id } = req;
  switch (method) {
    case 'initialize':
      return send(id, {
        protocolVersion: versions.includes(params.protocolVersion) ? params.protocolVersion : versions[0],
        capabilities: { tools: {} }, serverInfo: { name: 'dsh-plugin-maya', version },
      });
    case 'ping': return send(id, {});
    case 'tools/list':
      return send(id, { tools: Array.from(tools.values(), ({ name, description, parameters }) =>
        ({ name, description, inputSchema: parameters })) });
    case 'tools/call':
      if (typeof params.name !== 'string') return send(id, undefined, { code: -32602, message: 'Missing tool name' });
      return send(id, await invoke(params.name, params.arguments, signal));
    default: return send(id, undefined, { code: -32601, message: 'Method not found' });
  }
}

async function serve() {
  const pending = new Map();
  let queue = Promise.resolve();
  for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
    let req;
    try { req = JSON.parse(line); }
    catch { send(null, undefined, { code: -32700, message: 'Parse error' }); continue; }
    if (req?.jsonrpc !== '2.0' || typeof req.method !== 'string') {
      send(null, undefined, { code: -32600, message: 'Invalid request' });
      continue;
    }
    if (req.method === 'notifications/cancelled') pending.get(req.params?.requestId)?.abort();
    if (req.id === undefined) continue;
    const controller = new AbortController();
    pending.set(req.id, controller);
    // Keep scene edits, session lifecycle calls and queries in arrival order.
    queue = queue.then(() => {
      if (!controller.signal.aborted) return handle(req, controller.signal);
    }).catch(e => send(req.id, undefined, { code: -32603, message: e.message }))
      .finally(() => pending.delete(req.id));
  }
  await queue;
}

try {
  const [name, json] = process.argv.slice(2);
  if (!name) await serve();
  else {
    const result = await invoke(name, JSON.parse(json || '{}'));
    console.log(result.content[0].text);
    if (result.isError) process.exitCode = 1;
  }
} finally {
  await tools.get('maya_session').execute({ action: 'stop' });
  dispose();
}

