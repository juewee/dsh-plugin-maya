---
name: maya-production
description: Inspect, script, edit, and verify Autodesk Maya production scenes. Use for maya.cmds automation, modeling and rigging, animation and shot handoffs, selected geometry or FBX export, and viewport rendering or multi-shot delivery.
---

# Maya Production

Use Maya's evaluated scene state to decide what to edit and whether the result is correct.

## Choose the execution environment

- Discover the available Maya tools and the version that can open the scene. Use `maya_status` if available. For unfamiliar commands or flags, look up the exact Autodesk command in matching-version docs and read its relevant example.
- Use `mayapy` and `maya.standalone` for saved scenes, batch work, and clean round-trips. Reuse one headless session when successive operations depend on a loaded scene. Use live Maya for unsaved edits, viewport state, or steps that require the GUI. Keep live probes short because a client timeout can leave Maya executing them.
- Initialize and uninitialize standalone once per process. Load required plug-ins explicitly and confirm that needed references resolve. If Maya is unavailable, distinguish script or file inspection from execution and runtime validation.

## Inspect, edit, verify

1. Confirm the intended scene version, frame range and units, output, and approved parts of the shot. Read playback and delivery ranges separately when a cut uses a different frame. Resolve long DAG paths, reference namespaces, and evaluated attributes before editing.
2. Prefer a new version when changing a user's saved scene, and recheck the source before publishing if the user may be editing in parallel. Use a single undo chunk with `try/finally` for live edits. Inspect incoming connections before changing a channel. Preserve unrelated animation, reference edits, and settings.
3. Reopen saved results for consequential scene edits. Verify the requested behavior at representative, boundary, and edited frames. Check objects, paths, key times, and relevant world-space results. For selective changes, sample untouched animation or compare the relevant curves, camera and reference paths against the input.
4. Report the saved version and exactly what was checked. Give users an inspection frame or range when it helps them review the change.

## Workflows

- For pose matching, curve revisions, or continuity across shots, read [Shot handoffs](references/shot-handoffs.md).
- For FBX, hardware/viewport rendering, or assembling shot videos, read [Export and delivery](references/export-and-delivery.md) and use the relevant section.
- For modeling and rigging, confirm transform versus shape, object versus world space, pivots, history, and intermediate shapes. Choose a growth axis from the geometry and its parent space. Verify rig or deformer connections through the scene's normal evaluation path.

In scripts, use explicit target paths and returned names, handle empty Maya queries, and emit concise, inspectable results. Treat the set of objects discovered in a scene as input to the change, especially for anything that could modify a reference or many nodes.

## Keep recurring tasks small

- Start from the approved shot, its protected objects and the last delivery record. Track the source scene, resolved references, delivery range, loop check, cache sources, shot clip and reel independently. Recheck stale inputs. Never infer every item from a folder version.
- Reuse the same session for related reads. Prefer `maya_scene_summary`, scoped tools and typed queries. Keep arrays and logs local. Return changed items, checked range, exceptions and output paths. Retrieve details only for the failing shot or time window.
- For suspected holds or skips, read [Texture sequence checks](references/texture-sequences.md). For repeated delivery, read [Export and delivery](references/export-and-delivery.md).
