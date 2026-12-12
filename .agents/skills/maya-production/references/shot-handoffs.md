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
