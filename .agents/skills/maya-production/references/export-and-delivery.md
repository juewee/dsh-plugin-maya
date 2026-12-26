# Export and Delivery

## FBX and selective geometry export

- Resolve the exact transforms, renderable shapes, and attachments the user expects. A selection by name alone can miss a relevant child or include intermediate shapes. A portable export can use a temporary scene or duplicate with the required geometry and evaluated motion, leaving the source scene available as a reference.
- Confirm axis, units, frame rate, and export extent. Bake driven motion to the destination format when necessary, evaluating the intended range rather than inferring it from the key bounds. Verify start and end frames and representative interior poses. Use denser checks for retimed or baked movement.
- For cutout image cards, inspect UVs and the opacity connection. A shader supported in Maya may need a compatible temporary export material. Embed media when portability is expected and supported. If the destination needs external textures, include the needed files and verify that the package resolves them.
- Re-import into a clean scene, preferably in the requested destination app. Check object scope, world positions, UVs, animation range, and texture/alpha binding as relevant. Maya round-trip verification establishes Maya import behavior. When appearance in another app matters, inspect that app's import as well or state which app was verified.

## Viewport renders and shot videos

- Record the source version, frame range, camera, resolution, frame rate, render mode, and color transform for each shot. Use the user's requested view/output transform for the render. Apply export-only overrides to a render copy when the scene settings should be preserved.
- Estimate scratch volume from frame count, pixel dimensions, and format. Confirm working space and GPU headroom before deciding concurrency. Separate scratch frames from delivery files. An MP4's expected size is a poor estimate of the uncompressed frame volume.
- Check a first frame or representative frame when setup is uncertain. For each completed range, check expected frame numbers, dimensions, and readable output. Where the renderer has produced partial clears or damaged frames, inspect the suspect frames or run a targeted pixel check. Retry affected work, preserving verified outputs.
- Track render sessions by shot, version, and output path so a long render can be monitored, resumed, or reused safely. Publish usable individual clips as they pass verification when that helps the user review progress.
- Assemble according to the editorial cut list. If an established sequence drops a shared endpoint, apply that only at the specified seams and keep the requested shot lengths for individual clips. Verify the final shot order, boundary index mapping, frame count, dimensions, frame rate, and duration from the delivered video.

## Repeat deliveries

- Compare the intended deliverables with enabled scene entries, resolved roots, output paths and final bake ranges. Flag empty jobs, cancelled jobs, missing items and collisions. A file left by an older run is not evidence of success.
- Reuse only verified outputs whose dependencies still match. Color-only texture changes usually require a preview. Check for driven geometry or displacement before reusing a cache. For a single edited group include dependent copies. A camera edit may affect camera-driven geometry.
- For a local revision, include handles around the changed frames. Reuse other frames only when references, shading, camera, lighting, simulation state and render settings agree. Compare shots at the same frame and label before/after clearly.
- Stage and verify before an authorized overwrite. Record any outputs deliberately left at a previous revision, such as a reel after a shot-only refresh. Keep cleanup scoped to the requested artifacts.
