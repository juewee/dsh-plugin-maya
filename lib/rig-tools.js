import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { stat } from 'node:fs/promises';
import { isAbsolute } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineTool, text } from './schema.js';

const helper = fileURLToPath(new URL('./rig_tools.py', import.meta.url));
const string = { type: 'string', minLength: 1 };
const names = { type: 'array', items: string, maxItems: 32 };
const scope = {
  group: { ...string, description: 'Exact id from maya_rig_scan. Required with multiple groups.' },
  roots: { ...names, description: 'Explicit absolute DAG paths to separate rigs sharing a root.' },
  sets: { ...names, description: 'Restrict candidates to these controller sets.' },
};
const output = { schema: { type: 'object', additionalProperties: true }, render: (_, value) => text(value.report) };
const reply = data => ({ report: JSON.stringify(data), data });

function parse(result) {
  const prefix = 'MAYA_RESULT=';
  const line = (result.stdout ?? result.output ?? '').split(/\r?\n/).findLast(s => s.startsWith(prefix));
  if (!result.ok || !line) throw new Error(result.report.slice(-1600));
  return JSON.parse(line.slice(prefix.length));
}

async function hashFile(path) {
  if (!(await stat(path)).isFile()) throw new Error('Expected a regular file');
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(path)) hash.update(chunk);
  return hash.digest('hex');
}

async function fingerprint(paths) {
  const stamps = [];
  for (const path of paths) stamps.push(await hashFile(path));
  return stamps.join(':');
}

async function valid(entry) {
  try {
    return (await stat(entry.data.reportPath)).isFile()
      && entry.digest === await fingerprint(entry.refs);
  } catch {
    return false;
  }
}

export function rigTools(registry) {
  const cache = new Map();
  return [
    defineTool({
      name: 'maya_rig_scan',
      description: 'Read-only rig groups, controller search, one control or key-time audit. Returns 8 rows per page. Candidates and role hints require verification.',
      parameters: {
        type: 'object', additionalProperties: false,
        properties: {
          ...scope, target: { enum: ['session', 'gui'], type: 'string' },
          op: { enum: ['list', 'find', 'detail', 'audit'], type: 'string' },
          name: { ...string, description: 'Substring for find, unique name or full DAG path for detail.' },
          start: { type: 'integer' }, save: { type: 'boolean', description: 'Write full inventory to temporary JSON.' },
        },
      },
      output,
      async execute(args, exec) {
        if (['find', 'detail'].includes(args.op) && !args.name) throw new Error('name required');
        const code = "__import__('runpy').run_path(" + JSON.stringify(helper) + ")['main']("
          + "__import__('json').loads(" + JSON.stringify(JSON.stringify(args)) + '))';
        const runner = registry.get(args.target === 'gui' ? 'maya_cmd' : 'maya_session');
        return reply(parse(await runner.execute({ code, timeoutMs: 180000 }, exec)));
      },
    }),
    defineTool({
      name: 'maya_rig_probe',
      description: 'Test free translate/rotate axes in a fresh mayapy process on a trusted saved scene. Restores and checks marker matrices. Returns [plug,status,count,topMarkers] samples and a local report path.',
      parameters: {
        type: 'object', required: ['scene'], additionalProperties: false,
        properties: {
          ...scope, scene: { ...string, description: 'Absolute .ma/.mb path. Never saves changes.' },
          plugs: { ...names, description: 'For example FKElbow_R.rotateZ. Omit for automatic trials.' },
          markers: { ...names, description: 'Joint or control names. Defaults to group joints.' },
          frame: { type: 'integer' }, limit: { type: 'integer', description: '1-32, default 6.' },
          refresh: { type: 'boolean', description: 'Bypass this server’s probe cache.' },
        },
      },
      output,
      async execute({ refresh, ...job }, exec) {
        if (!isAbsolute(job.scene) || !/\.m[ab]$/i.test(job.scene)) throw new Error('Expected an absolute .ma or .mb path');
        const limit = job.limit ?? 6;
        if (limit < 1 || limit > 32 || job.plugs?.length > limit) throw new Error('Check plug count and limit (1-32)');
        const key = JSON.stringify(job, Object.keys(job).sort());
        const previous = cache.get(key);
        if (!refresh && previous && await valid(previous)) return reply({ ...previous.data, cache: 'hit' });
        cache.delete(key);
        const before = await hashFile(job.scene);
        const runner = registry.get('maya_standalone');
        const result = await runner.execute({ script: helper, args: [JSON.stringify(job)], cleanPrefs: true, timeoutMs: 180000 }, exec);
        const { data, refs } = parse(result);
        if (before !== await hashFile(job.scene)) throw new Error('Scene changed during probe. Retry.');
        try {
          const digest = refs.length ? before + ':' + await fingerprint(refs) : before;
          if (cache.size >= 32) cache.delete(cache.keys().next().value);
          cache.set(key, { data, digest, refs: [job.scene, ...refs] });
        } catch {
          return reply({ ...data, cache: 'unresolved reference' });
        }
        return reply({ ...data, cache: 'miss' });
      },
    }),
  ];
}
