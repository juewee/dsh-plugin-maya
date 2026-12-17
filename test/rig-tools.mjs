import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { rigTools } from '../lib/rig-tools.js';

const dir = await mkdtemp(join(tmpdir(), 'dsh-rig-test-'));
try {
  const scene = join(dir, 'actor.mb');
  const ref = join(dir, 'reference.ma');
  const reportPath = join(dir, 'report.json');
  await writeFile(scene, 'asset');
  await writeFile(ref, 'first');
  const calls = [];
  const registry = {
    get(name) {
      return {
        async execute(args) {
          calls.push(name);
          if (name === 'maya_standalone') {
            assert.equal(JSON.parse(args.args[0]).scene, scene);
            assert.equal(args.cleanPrefs, true);
            await writeFile(reportPath, '{}');
            const result = { refs: [ref], data: { reportPath, tried: 1 } };
            return { ok: true, stdout: 'noise\nMAYA_RESULT=' + JSON.stringify(result) + '\n' };
          }
          const stream = name === 'maya_cmd' ? 'output' : 'stdout';
          return { ok: true, [stream]: 'MAYA_RESULT={"groups":2}' };
        },
      };
    },
  };
  const [scan, probe] = rigTools(registry);
  assert.equal((await scan.execute({})).data.groups, 2);
  await scan.execute({ target: 'gui' });
  await assert.rejects(scan.execute({ op: 'detail' }), /name required/);
  await assert.rejects(probe.execute({ scene, target: 'gui' }), /not allowed/);
  await assert.rejects(probe.execute({ scene, limit: 99 }), /limit/);
  assert.deepEqual(calls, ['maya_session', 'maya_cmd']);
  const run = async args => (await probe.execute({ scene, ...args })).data.cache;
  assert.equal(await run(), 'miss');
  assert.equal(await run(), 'hit');
  assert.equal(calls.length, 3);
  await writeFile(ref, 'other');
  assert.equal(await run(), 'miss');
  await writeFile(scene, 'changed');
  assert.equal(await run(), 'miss');
  assert.equal(await run({ frame: 2 }), 'miss');
  assert.equal(await run({ refresh: true }), 'miss');
  await rm(reportPath);
  assert.equal(await run(), 'miss');
  console.log('Rig runner routing and cache checks passed');
} finally {
  await rm(dir, { recursive: true, force: true });
}
