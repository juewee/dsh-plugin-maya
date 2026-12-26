# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[semantic versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Texture sequence audit** for DSH and MCP with bounded transition samples,
  optional disk checks and a local JSON report. Added a shot handoff checklist.

- **Query mode for `maya_cmd` and `maya_session`** — pass `mode: "query"` and end
  the Python with a bare expression. The command port's native last-expression
  value is returned as a JSON-safe, typed `result` (`hasResult`, `resultType`),
  while `print()` logs stay separate in `stdout` (and `stderr`). No print/sentinel
  scraping is needed for frame numbers, controller lists, counts or dicts.
- Query mode uses one base64-wrapped expression that returns a JSON envelope;
  tuples/sets become arrays, non-JSON objects become strings, exceptions return
  `ok: false` with a traceback, and replies stay capped at 512 KiB. Script mode
  remains the default and is unchanged.
- The persistent session driver now evaluates the last expression for
  `mode: "query"` and includes `result`/`hasResult`/`resultType` in its framed
  reply. Tests cover print/result separation, Unicode, multiline setup,
  exceptions, no-result queries and session queries.

## [0.4.0] - 2026-11-04

### Added

- **`scripts/growth_curve_tool.py`** — diagnose and reshape mass-produced growth
  animation (crystal clusters, plants, scales, debris). A cluster whose parts are
  all keyed `scale 0 -> final` on two frames reads as a bamboo shoot inflating;
  the module measures that fingerprint and rewrites the curves:
  - `collect_roots(*roots)` — every transform under the roots that carries scale keys.
  - `diagnose(nodes, frames)` — read-only per-node symptoms and a summary:
    `two_key_linear`, `uniform_scale` (final axes within 2% = whole-object
    scaling), `born_before_range` / `born_late` (growth happens off-screen or in
    the last few frames), `rotation_last_frame_only` (the part snaps to its final
    orientation at the end). Also records `axis_spans` so the real length axis can
    be identified instead of assuming Y.
  - `rebuild(nodes, frames, apply=False)` — width axes land before the length
    axis, the length axis gets a birth pop and a fast-then-slow rate, births are
    remapped into `[start+6, end-30]`, and last-frame-only rotations are fixed at
    birth. Dry run by default, one undo chunk, last-frame pose verified unchanged
    (`mismatched` is returned when it is not).
  - `restore(nodes, frames, apply=False)` — back to the naive `[birth, last] linear` form.
- **`skills/maya-growth-animation`** — the method: what each symptom means, what
  each curve anchor does visually, and the measure-then-verify rules.
- **`test/growth_curve_tool_test.py`** — real `mayapy` end-to-end test on a synthetic
  cluster: symptom detection, dry run leaving keys alone, final pose untouched,
  birth pop present, width landing before length, monotonic curves, single-undo,
  restore, and empty input.

### Notes

Verified on the real S40B crystal-tree scene (36 parts, 108 scale channels):
35/36 nodes were two-key linear, 6 were born before the shot start, 4 were born in
the last 15% and 23 had last-frame-only rotations. `rebuild` reproduced the
hand-tuned curve shape and left the final pose at 0 differences.

## [0.3.0] - 2026-10-28

### Added

- **`scripts/anim_curve_tool.py`** — a dependency-free animation-curve inspector
  and reshaper, runnable in the Script Editor, via `maya_cmd`, or under `mayapy`:
  - `inspect()` reports per channel: key count, tangent types and angles,
    negative-velocity frames (bounce), overshoot frames, speed dips, and
    `max_jerk` with the frame it occurs on — which is where a visible hard turn
    actually comes from.
  - `fit_exp(attr, first, mid, last)` solves `y(u) = A*exp(k*u) + B` through
    three anchor frames and rewrites the channel as a five-key exponential ease
    with analytic tangent handles (C1 continuous, no segment seams). Measured on
    a real camera channel: `max_jerk` 0.0386 → 0.0165, monotonic, no overshoot.
  - `unflatten_ends(attr, limit_deg=1.0)` gives a channel's first/last tangent a
    small nonzero angle, where `auto`/`spline`/`clamped` pin the endpoints to
    exactly 0 degrees.
  - Every mutating helper defaults to a dry run, is undoable as one chunk, and
    never touches first/last key values unless asked.
- **`skills/maya-anim-curve-diagnostics`** — the method around the tool: what
  each symptom means, the verified gotchas (clamped pins entry to 0°, moving keys
  cannot fix a value-driven bounce, one tangent angle bends the segment before
  it), and the five-keys-beat-per-frame-baking result.
- **`test/anim_curve_tool_test.py`** — real `mayapy` end-to-end test: builds a
  stiff curve, checks the diagnosis, proves the dry run mutates nothing, applies
  the fit, and asserts monotonicity, preserved anchor values, tangent types and a
  lower `max_jerk`.

## [0.2.0] - 2026-09-09

### Added

- **`maya_session`** — a persistent headless Maya: one `mayapy.exe` process driven
  over stdin/stdout with a sentinel-framed JSON protocol (`lib/session-driver.py`,
  `lib/session.js`). Namespace, imports and the loaded scene survive between calls,
  so a scene can be opened, inspected (Outliner walk), edited and saved across many
  calls while paying Maya's ~5s startup once. Actions: `run`, `start`, `status`, `stop`.
- `cleanPrefs` option for `maya_standalone` (default **true**): points `MAYA_APP_DIR`
  at an empty directory, which skips the user's `userSetup.py`, roughly halves
  startup (measured 11.5s → 5.0s) and makes verification reproducible.
- `examples/walk-scene.mjs` — open any `.ma`/`.mb` headlessly and print its Outliner tree.
- `examples/edit-scene.mjs` — open, edit, save to a new file and verify, without
  touching the input.

### Changed

- `maya_status` also reports whether a persistent session is running.
- Test harness covers the session end to end: state persistence, building and saving
  a scene, opening a `.ma`, walking the DAG, reading attributes, and stop/cleanup.

## [0.1.0] - 2026-09-09

### Added

- DSH plugin (`lib/index.js`) registering six tools on `ctx.tools`:
  `maya_status`, `maya_doc_search`, `maya_doc_get`, `maya_doc_categories`,
  `maya_cmd` and `maya_standalone`.
- Offline Maya command documentation store for Maya 2020 / 2022 / 2025
  (4 523 commands) with ranked search and a category tree.
- Sentinel-framed Maya command-port client: single-line base64 payload,
  captured stdout, captured tracebacks, timeouts and cooperative cancellation.
- Headless `mayapy.exe` runner with stream caps, wall-clock timeout,
  kill-on-timeout and automatic interpreter detection.
- Two DSH skills: `maya-script-dev` (workflow) and `maya-script-templates`
  (ten copy-ready `maya.cmds` patterns).
- Scripts: `sync-docs`, `install-skills`, `enable`, `link-dsh-modules`.
- End-to-end test harness that mounts the plugin into a real Cordis context and
  runs the real DSH tool pipeline (`test/smoke.mjs`).

[0.2.0]: https://github.com/juewee/dsh-plugin-maya/releases/tag/v0.2.0
[0.1.0]: https://github.com/juewee/dsh-plugin-maya/releases/tag/v0.1.0
