import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';

const calls = [
  ['initialize', { protocolVersion: '2025-06-18' }],
  ['notifications/initialized', {}],
  ['tools/list', {}],
  ['tools/call', { name: 'maya_doc_search', arguments: { query: 'polyCube' } }],
  ['tools/call', { name: 'maya_check_loop', arguments: { channels: [] } }],
  ['tools/call', { name: 'maya_doc_get', arguments: { names: ['polyCube'] } }],
  ['ping', {}],
];
const input = calls.map(([method, params], i) =>
  JSON.stringify({ jsonrpc: '2.0', id: i === 1 ? undefined : i, method, params })).join('\n') + '\n';
const result = spawnSync(process.execPath, ['scripts/maya-mcp.mjs'], {
  input, encoding: 'utf8', env: { ...process.env, MAYA_REPORT_LIMIT: '512' },
});
assert.equal(result.status, 0, result.stderr);
const replies = result.stdout.trim().split('\n').map(s => JSON.parse(s));
assert.deepEqual(replies.map(r => r.id), [0, 2, 3, 4, 5, 6]);
assert.equal(replies[0].result.protocolVersion, '2025-06-18');
assert.equal(replies[1].result.tools.length, 17);
const audit = replies[1].result.tools.find(t => t.name === 'maya_sequence_audit');
assert.deepEqual(audit.inputSchema.required, ['start', 'end']);
assert.equal(audit.inputSchema.properties.nodes.maxItems, 8);
assert.equal(replies[2].result.isError, false);
assert.match(replies[2].result.content[0].text, /polyCube/);
assert.equal(replies[3].result.isError, true);
assert.equal(replies[4].result.isError, false);
assert.ok(replies[4].result.content[0].text.length <= 512);
assert.deepEqual(replies[5].result, {});
console.log('MCP stdio checks passed');
