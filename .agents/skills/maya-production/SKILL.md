---
name: maya-production
description: "Plan, write, inspect, debug, and verify Autodesk Maya Python workflows using maya.cmds. Invoke for Maya scene automation, modeling, rigging, animation, rendering setup, batch processing, or when reviewing Maya scripts/scenes."
---

# Maya Production Workflow

Create Maya scripts that are grounded in the target Maya version, safe to run, and easy to verify. Treat documentation, execution, and scene changes as separate steps.

## Choose the execution environment

1. Inspect available Maya integrations and target version first. If `maya_status` exists, call it once.
2. For command names, flags, return values, or unfamiliar APIs, search the version-matched Autodesk command docs before coding. Prefer exact command lookup, then retrieve the full entry and official example. Do not dump large documentation JSON into context.
3. Use a headless `mayapy` run for repeatable checks in a clean scene. Use a persistent headless Maya session for multi-step work on one scene. Use the user's live Maya only when the task depends on their open scene or GUI state.
4. If those tools are unavailable, deliver a self-contained script and clearly label it unverified. Never imply code ran when it did not.

## Safe workflow

1. Clarify the intended output from the available context: target objects, Maya version, frame range, units, output path, and whether edits should be saved. Ask only for details that materially change the result.
2. Inspect before editing: list candidate nodes, types, hierarchy, relevant attributes, key ranges, and current values. Use exact names or explicit selection; do not silently act on an ambiguous selection.
3. Make the smallest reversible change. Prefer a dry-run/plan mode, one undo chunk, stable explicit names, and idempotent behavior. Never delete, overwrite, rename broadly, change render settings, or save over a user's scene without explicit task authorization.
4. Verify by querying the resulting scene state, not merely by observing that the script returned. Check counts, names, attributes, key times, and important invariants. For animation, inspect the full requested range and preserve the authored final pose unless asked otherwise.
5. Report what changed, what was verified, the target version/environment, and any unverified assumptions. Give the exact run instructions or saved artifact path.

## Script conventions

- Start with `import maya.cmds as cmds`; import `maya.mel` only when needed.
- Use explicit node names and capture created nodes from command return values. Do not rely on Maya's auto-numbered names.
- Handle empty query results (`cmds.ls`, `listRelatives`, connections) with `or []`; check `objExists` before operating on optional nodes.
- Keep scene edits inside `cmds.undoInfo(openChunk=True, chunkName="...")` / `closeChunk=True` with `try/finally`.
- Separate discovery from mutation. Emit concise, machine-readable verification output such as `RESULT nodes=...`.
- Avoid GUI-only commands in headless runs. Initialize/uninitialize `maya.standalone` once per process; load required plugins explicitly.
- For file writes, use an explicit path and format, check whether the destination exists, and never overwrite implicitly.

## Animation and scene-specific checks

- Read keyframe values from the curve or requested frame, not from the current playhead attribute.
- Check tangent types, monotonicity, frame bounds, and final-frame values when reshaping animation.
- For growth along an object, inspect world-space mesh bounds to determine its long axis; do not assume Y. Check that width and length behavior supports the intended visual read.
- For transforms and geometry, verify world/local space assumptions, parent transforms, pivot, units, and history where relevant.
- For batch edits, report both matched and skipped nodes with reasons; avoid wildcard mutation unless the target set was previewed.

## Verification template

For headless scripts, assert observable results and print a compact summary:

```python
import maya.standalone
maya.standalone.initialize(name="python")
try:
    import maya.cmds as cmds
    # Build or inspect the scene here.
    result = cmds.ls(type="transform") or []
    assert result, "Expected at least one transform"
    print("RESULT transforms={}".format(len(result)))
finally:
    maya.standalone.uninitialize()
```

If a Maya tool exposes a timeout, keep live-scene probes short: a client timeout may not cancel code already running on Maya's main thread.
