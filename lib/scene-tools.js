import { fileURLToPath } from 'node:url';
import { defineTool, text } from './schema.js';

const helper = fileURLToPath(new URL('./scene_tools.py', import.meta.url));
const integer = { type: 'integer' };
const string = { type: 'string' };
const target = { type: 'string', enum: ['session', 'gui'], description: 'Default session. GUI uses local Maya command port.' };
const range = { start: integer, end: integer };
const channels = { ...range, channels: { type: 'array', items: string, minItems: 1, maxItems: 16 } };
const viewport = { camera: string, panel: string, width: integer };
const specs = [
  ['maya_scene_summary', 'Summarize scene roots, counts, cameras and playback.', {}],
  ['maya_sequence_audit', 'Check file texture frame numbers for holds and jumps. Inclusive range. Optional cycle [first,last] permits wraps. checkFiles probes numbered paths; save writes full JSON locally.', {
    ...range,
    nodes: { type: 'array', items: { ...string, minLength: 1 }, minItems: 1, maxItems: 8 },
    cycle: { type: 'array', items: integer, minItems: 2, maxItems: 2 },
    checkFiles: { type: 'boolean' }, save: { type: 'boolean' },
  }, Object.keys(range)],
  ['maya_inspect', 'Inspect one node, its mesh totals, shading groups, deformers and inputs.', { node: string }, ['node']],
  ['maya_animation_summary', 'Sample scalar plugs at every integer frame (inclusive). Return ranges, key counts and peak steps.', channels, Object.keys(channels)],
  ['maya_check_loop', 'Compare scalar values and one-sided velocities at matching endpoints, e.g. 101 and 461. Default tolerance 0.001.', { ...channels, tolerance: { type: 'number' } }, Object.keys(channels)],
  ['maya_snapshot', 'Export a temporary same-format Maya scene copy preserving references. Does not change the current filename.', {}],
  ['maya_preview', 'GUI only. Capture a PNG from a model panel, restoring time and camera.', { ...viewport, frame: integer }],
  ['maya_playblast', 'GUI only. Write a local PNG sequence (up to 1000 frames) and return its folder.', { ...viewport, ...range }, Object.keys(range)],
];

export function sceneTools(registry) {
  return specs.map(([name, description, fields, required = []]) => {
    const gui = 'panel' in fields;
    return defineTool({
      name, description,
      parameters: { type: 'object', properties: gui ? fields : { target, ...fields }, required, additionalProperties: false },
      output: { schema: { type: 'object', additionalProperties: true }, render: (_, value) => text(value.report) },
      async execute(args, exec) {
        const live = gui || args.target === 'gui';
        const code = "__import__('runpy').run_path(" + JSON.stringify(helper) + ")['main']("
          + JSON.stringify(name) + ",__import__('json').loads(" + JSON.stringify(JSON.stringify(args)) + '))';
        const runner = registry.get(live ? 'maya_cmd' : 'maya_session');
        const result = await runner.execute({ code, timeoutMs: 180000 }, exec);
        const line = (result.stdout ?? result.output ?? '').split(/\r?\n/).findLast(s => s.startsWith('MAYA_RESULT='));
        if (!result.ok || !line) throw new Error(result.report.slice(-1600));
        const data = JSON.parse(line.slice('MAYA_RESULT='.length));
        return { report: JSON.stringify(data), data };
      },
    });
  });
}

