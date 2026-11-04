---
name: maya-growth-animation
description: "Diagnose and reshape mass-produced growth animation in Maya (crystal clusters, plants, scales, debris, crystals growing out of a base): find why it reads as a bamboo shoot or a whole object scaling up, then rebuild the scale curves as axis-aligned growth with a birth pop and a fast-then-slow rate. Uses scripts/growth_curve_tool.py. Invoke when a user says a growth animation looks like bamboo, a balloon inflating, uniformly scaled, reads as 'the whole model got bigger', or that crystals / plants do not grow like crystals or plants."
---

# Maya Growth Animation

A growth animation made of many small parts (a crystal cluster, a plant, a pile of
scales) is almost always built the cheap way: one `scale` curve per part, keyed
`0 -> final` on two frames. That cheap way has a specific, measurable fingerprint,
and it explains three complaints at once — "it looks like a bamboo shoot", "it looks
like the whole tree inflates", "the pieces just appear". `scripts/growth_curve_tool.py`
measures that fingerprint and rewrites the curves.

## Load it

```python
import sys
sys.path.insert(0, r"<plugin>/scripts")
import growth_curve_tool as gct
```

## Step 1 — measure the curves, do not watch the viewport

The viewport shows *shape*; the complaint is about *motion*, and motion is in the
curves. Ask for the nodes, then read the symptom table:

```python
nodes = gct.collect_roots("group", "group1")   # every transform with scale keys
rep = gct.diagnose(nodes, frames=(101, 240))
print(rep["summary"])
```

| Symptom (summary key) | What it means in the curves | What the viewer sees |
|---|---|---|
| `two_key_linear` | a channel with ≤2 keys, `linear` tangents | constant-speed grow = a bamboo shoot telescoping up |
| `uniform_scale` | final X/Y/Z within 2% of each other | the whole object inflating, not growing from a base |
| `born_before_range` | birth frame earlier than the shot start | it is full size from frame 1; the growth is never seen |
| `born_late` | birth after 85% of the range | pieces pop in during the last few frames |
| `rotation_last_frame_only` | `rotate*` has exactly one key, on the last frame | the part snaps to its final orientation at the end |

Also worth checking by hand: whether the **length axis** is really Y. `diagnose`
records `axis_spans` (world-space mesh extents); when the longest span is not Y,
the part's "length" is that axis, and `rebuild` switches to it automatically.

## Step 2 — rebuild as axis growth

```python
plan = gct.rebuild(nodes, frames=(101, 240))              # dry run: prints the plan
res  = gct.rebuild(nodes, frames=(101, 240), apply=True)   # one undo chunk
```

What `rebuild` writes, per part:

- **Length axis** — 0 at birth, a *pop* to `DEFAULTS["pop"]` on the next frame,
  42% at the 20% mark, 100% at the last frame. Fast first, then slow.
- **Width axes** — already 3% at birth, 42% within a few frames, 54% when the
  width "lands", then slowly to 100%. Width lands *before* length, which is what
  makes it read as a crystal extruding out of its base instead of a balloon.
- **Birth frames** — remapped into `[start + 6, end - 30]`, so parts born before
  the shot start read as already grown and the rest spread across the shot.
- **Last-frame rotations** — turned into a single orientation fixed at birth, so
  nothing snaps at the end.

The last frame's values are never touched. `rebuild` returns `mismatched` — the
list of nodes whose final pose changed — and it must be empty.

## Step 3 — verify on the curves

Same rule as `maya-anim-curve-diagnostics`: one change, then re-measure.

```python
rep2 = gct.diagnose(nodes, frames=(101, 240))
```

Accept only when `two_key_linear == 0`, births all fall inside the range, and
`rotation_last_frame_only == 0` — and when every part's scale curves are monotonic
(a scale that grows then shrinks reads as a visible glitch).

## Step 4 — undo / restore

- One `cmds.undo()` reverts a whole `rebuild` (it is one chunk).
- `gct.restore(nodes, frames=(101, 240), apply=True)` puts the curves back to the
  naive `[birth, last] linear` form. It keeps final values but does **not** trust
  key-by-key identity with the original file — if the user needs the original back
  bit-for-bit, reopen the file.

## Tuning

```python
gct.DEFAULTS["pop"] = 0.18                 # bigger birth pop
gct.DEFAULTS["width_land_frames"] = (1, 3)  # width lands even sooner
gct.DEFAULTS["tail_frames"] = 10            # let growth continue to the very end
```

## Rules

1. **Never judge growth animation from one frame.** A merged, unlabelled playblast
   of the whole shot tells you nothing — measure the birth frames and curve shapes.
2. Never change the last frame's pose; it is the user's in/out pose.
3. Always record the final values before writing (`_final_scale` reads the *last
   key*, not the current attribute: the Playhead may be anywhere).
4. Never save the user's scene for them.
5. Report measured numbers: births before/after, how many channels were 2-key
   linear before, final-pose mismatches after.
6. A blanket "bump a few keys" fix cannot make a two-key linear channel read as
   growth. The rate *and* the width/length relationship both have to change.
