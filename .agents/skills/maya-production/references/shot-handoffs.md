# Shot Handoffs

## Establish the boundary poses

- Anchor the cut to the version and edit the user approved. Get the actual last delivered frame of the outgoing shot and the first delivered frame of the incoming shot. Timeline bounds, authored key bounds, and cut bounds can differ. When opening headlessly with script nodes disabled, confirm saved playback settings before using the in-memory range as the cut range.
- Sample evaluated world transforms or landmark positions with references loaded. Matching local values can still produce a jump under different parents or pivots. For image cards and fog layers, check visibility, material inputs when modified, depth ordering, and framing through the shot cameras. Track stationary items, such as a moon card inside a cloud group, separately from the animated layers.
- Get a requested bind or rest pose from the referenced source scene or rig. Per-shot reference edits and animated channels can make that scene's first frame a different pose from its bind pose.
- When the pose should hold, set it directly and check for drivers that can move it later. Confirm the cut, then sample the static shot to catch hidden or inherited motion.

## Preserve the motion intent

- Pose matching solves position. For motion continuity, also sample one or more frames either side of a cut. If the incoming object is static, an outgoing object with appreciable velocity can appear to snap to a stop. A short eased settle can work, with its duration judged against the visible displacement and cut.
- Stagger layers with distinct start and settle times. To reduce how much they travel while keeping the rhythm and the downstream pose, scale each layer's difference from the fixed endpoint. Compare the key times and the endpoint after saving.
- When a user directs downstream work from an approved shot, identify which boundaries have changed. If a later upstream revision keeps the shared boundary pose and the downstream scene inputs agree, completed downstream renders can be reused. Update dependent work when the seam or another shared input changes.
- If the user wants to inspect one shot before the rest, produce a usable staged or versioned scene at that checkpoint and follow their steering before applying it elsewhere.

## Motion checks

- Treat the loop check and the delivered range separately. If 101 matches 461, delivering 101–460 once gives 360 frames. Check 459, 460, 101 and 102 in context. A cut to the next shot need not repeat the last displayed frame.
- Trace the final camera to the intended rig control before keying. Compare evaluated camera matrices, focal length and film gate at the cut. Inspect edges at extremes of camera shake.
- For overlapping plant or crowd motion, measure a few visible landmarks from a fixed view. Check for near-identical velocities across copies and a speed dip followed by acceleration in the same direction. Vary onset, rebound count and settle time as appropriate. Preserve intentional shared beats. Validate the revised motion in the shot camera.
