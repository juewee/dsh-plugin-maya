---
name: maya-script-dev
description: "Workflow for writing, verifying and delivering Maya Python (maya.cmds) scripts using the dsh-plugin-maya tools: look commands up in the offline Autodesk docs, execute code in a live Maya through its command port, and test headlessly with mayapy. Invoke when the user asks for Maya scripts, maya.cmds usage, rigging/animation/modeling automation, or Maya tool development."
---

# Maya Script Development

How to write Maya Python that actually runs. The `maya_*` tools are the ground truth: **look it up, run it, then deliver it.**

## Tool selection

| Need | Tool |
|---|---|
| What Maya can this session control? | `maya_status` (call once at the start of a Maya task) |
| Does a command exist / exact name / category | `maya_doc_search` |
| Syntax, flags, official Python examples | `maya_doc_get` |
| Browse by topic when no name is known | `maya_doc_categories` then `maya_doc_search` with `category` |
| Run code in the user's running Maya | `maya_cmd` (script mode) or `maya_cmd` with `mode="query"` for a returned value |
| Test a script headlessly in a fresh scene | `maya_standalone` |
| Open a scene and inspect/edit it over several steps | `maya_session` (persistent headless Maya) |

## Standard workflow

1. `maya_status` — learn the mayapy path, whether a command port is open, and which doc versions exist.
2. Look up every non-trivial command with `maya_doc_search` / `maya_doc_get`. Do not guess flag names or return-value shapes; the docs contain verbatim examples.
3. Write the script with named nodes and explicit error handling (see below).
4. Verify with `maya_standalone` (headless, safe, repeatable) — assert the result with `print()` lines, then read the captured stdout. This is the cheapest way to prove a script works. For work that needs several steps against one scene (open a file, walk the DAG, tweak, save), use `maya_session` instead: it keeps the interpreter and the scene alive, so you pay Maya's startup once.
5. If the user has Maya open, verify in their real session with `maya_cmd` (inspect or create, then query back). For a value, use `maya_cmd` with `mode="query"` ending in a bare expression; the last expression's value is returned in `result` with no `print` needed. Warn before destructive operations (delete, `file -new`, batch rename).
6. Deliver the script plus the exact way to run it.

## Doc data

Offline scrape of the Autodesk Maya CHS Tech-Docs: **2020 / 2022 / 2025**, ~1500 commands each, with description + verbatim Python examples + official URL. Default version is 2025; pass `version` when the user targets another release. Differences that matter:

| Version | Note |
|---|---|
| 2020 | no `standardSurface` — use `aiStandardSurface` (Arnold), `lambert`, `blinn` |
| 2022 | full `standardSurface`; improved `polyRetopo` |
| 2025 | newest; `maya.cmds` stays backward compatible |

Commands marked `isMelScript` are MEL scripts wrapped for Python — they work through `cmds` but may behave differently. Some entries carry `HTTP 404`: the command exists but has no Python-specific doc page.

### When the offline docs are not enough

For a release the corpus lacks (verified 2020–2026), a command that 404'd, or an example longer than the crawler's 3000-character cap, read the live official page:

```
https://help.autodesk.com/cloudhelp/<VERSION>/<LANG>/Maya-Tech-Docs/CommandsPython/<command>.html
```

- `<LANG>`: `CHS` or `ENU` (`ENG` is a 404).
- The page's `<h2>` sections are Synopsis · Return value · Related · Flags · Python examples. The nav bar also says "Python examples", so anchor on the `<h2>` / `name="hExamples"`, not the first text match.
- Examples are the `<pre>` blocks in that section; quote them verbatim and cite the URL.
- Details, boilerplate to strip and a runnable one-liner: `docs/data.md` in the plugin repo.

## Running in a live Maya (`maya_cmd`)

The command port must be open in Maya:

```python
import maya.cmds as cmds
cmds.commandPort(name=":6000", sourceType="python")
```

Persist it in `Documents/maya/<version>/scripts/userSetup.py` to have it every launch. Notes:

- `maya.cmds` is **not** pre-imported in the payload — start with `import maya.cmds as cmds`.
- Code runs on Maya's main thread; a long loop blocks the UI. Keep probes short.
- The default **script mode** captures `print()` output and tracebacks; a raised exception returns `maya_cmd FAILED` with the traceback. A bare return value is **not** returned in script mode — `cmds.currentTime(q=True)` runs but its value is discarded.
- To read data, pass `mode="query"` and end the code with a bare expression. Its JSON-safe value comes back as `result` (numbers, strings, lists, dicts), while `print()` logs remain separate in `stdout`. No `print()` and no log parsing is needed:

  ```js
  await tools.maya_cmd({ mode: 'query', code: 'import maya.cmds as cmds\ncmds.currentTime(q=True)' });
  // → { ok: true, result: 136.0, resultType: 'float', stdout: '', ... }

  await tools.maya_cmd({ mode: 'query', code: 'import maya.cmds as cmds\n{"frame": cmds.currentTime(q=True), "meshes": len(cmds.ls(type="mesh"))}' });
  // → result: { frame: 136.0, meshes: 17 }
  ```
- Query replies are capped at 512 KiB; end on a statement and `hasResult` is false. Use query mode for inspection, script mode for side effects/logs.
- No authentication: never expose the port beyond localhost.

## Testing headlessly (`maya_standalone`)

```python
import maya.standalone
maya.standalone.initialize(name="python")

import maya.cmds as cmds
# ... work ...
print("RESULT", cmds.ls(type="mesh"))

maya.standalone.uninitialize()
```

- `initialize()` once per process; `uninitialize()` at the end.
- No GUI: `promptDialog`, `fileDialog`, `playblast` windows and other interactive commands fail.
- No default persp/top/front/side cameras in the standalone world.
- Load plugins explicitly with `cmds.loadPlugin(...)` after `initialize()`.
- Print machine-checkable lines (`print("RESULT", value)`) so the captured stdout is easy to assert.
- `cleanPrefs` (default true) points `MAYA_APP_DIR` at an empty directory: the user's `userSetup.py` does not run, startup is about twice as fast, and a broken userSetup cannot pollute the result. Pass `cleanPrefs: false` when the script needs the user's plugins or shelves.

## Persistent headless session (`maya_session`)

Use it when a task is naturally several steps against one scene — open a file, walk the DAG, read attributes, modify, save — instead of paying ~5s of Maya startup per `maya_standalone` call.

```
maya_session action="run" code="import maya.cmds as cmds; cmds.file('D:/scenes/a.ma', open=True, force=True); print(len(cmds.ls()))"
maya_session action="run" code="print(cmds.listRelatives('rig', children=True))"   # namespace still there
maya_session action="run" mode="query" code="cmds.currentTime(q=True)"            # value in result, no print
maya_session action="stop"
```

- The namespace, imports and loaded scene persist between calls; `cmds` is already imported.
- On `action="run"`, `mode="query"` returns the last expression's value as `result` (with `hasResult` and `resultType`) just like `maya_cmd`; `print()` stays in `stdout`.
- It is a private Maya instance: it cannot see the user's open GUI scene — use `maya_cmd` for that.
- Opening a file replaces the session scene; saving with `cmds.file(path, save=True)` on a new scene fails — `cmds.file(rename=path)` first, then `cmds.file(save=True, type="mayaAscii")`.
- A call that exceeds `timeoutMs` kills the session; the next `run` starts a fresh one.
- Outliner walk pattern:

```python
def walk(node, depth=0):
    print("  " * depth + "- " + node + " [" + cmds.nodeType(node) + "]")
    for child in cmds.listRelatives(node, children=True, fullPath=False) or []:
        walk(child, depth + 1)

for root in cmds.ls(assemblies=True):
    walk(root)
```

## Script style that survives review

1. `import maya.cmds as cmds` at the top; `import maya.mel as mel` only when needed.
2. Always name nodes (`name="MyCube"`); Maya's auto names (`polyCube1`) are fragile.
3. `cmds.ls()` / `cmds.listRelatives()` can return `None` — use `or []`.
4. Check existence with `cmds.objExists()` before operating.
5. Use full attribute names (`translateX`) unless brevity matters.
6. Wrap risky operations in `try/except` and report via `print` so script-mode `maya_standalone` / `maya_cmd` show the failure; in query mode an exception already comes back as `ok=false` with the traceback.
7. Prefer `force=True` on file operations that may overwrite, and never save over the user's scene without saying so.
8. Guard UI code with `cmds.window(name, exists=True)` / `deleteUI` before rebuilding.
9. Return values: most create commands return `[transform, shape]` — take `[0]` for the transform.

## See also

The `maya-script-templates` skill holds copy-ready patterns for modeling, animation, shading, deformers, UI and batch processing.
