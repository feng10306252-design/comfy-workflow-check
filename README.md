# Comfy Workflow Check

[简体中文](README.zh-CN.md) · MIT License · Python 3.10+

**Catch broken ComfyUI graph wiring and MiniMax H3 reference mistakes before starting a long GPU job.**

Comfy Workflow Check is an independent, offline preflight tool for exported workflow JSON. It is not a ComfyUI extension: it works without installing ComfyUI, loading models, connecting to a server, or running a single node.

## Features

- Visual workflow 0.4 / 1.x — dangling endpoints, duplicate IDs, out-of-range ports, mismatched input/output link pointers, multiple connections to an input, common datatype mismatches and dependency cycles. Subgraph boundary links are included.
- Executable API prompt JSON — missing sources and dependency cycles, including wrapped `{"prompt": ...}` payloads. With an optional local `object_info` snapshot, also check available node classes, required inputs, and output indexes.
- Local MiniMax H3 — recognize standard generator/guide nodes, check frame counts, width/height steps, guide positions, unmatched video soundtracks, reference tags, and media counts. Dynamic inputs stay explicitly unresolved rather than using stale widget defaults.
- H3 timeline calculator — calculate the 24 fps frame grid and zero-based first/middle/last indexes independently of ComfyUI.
- Bilingual desktop file picker, CLI batch checks and portable JSON reports. No third-party runtime dependencies; Tk is only needed for the desktop UI.
- Read-only inputs, no telemetry, no downloads, no workflow edits. Reports omit raw prompt text and asset paths; numeric timing, counts and structural locations are shown. Optional filename redaction.

## Quick start

Extract the source archive or clone this repository. Run the commands from the source directory with Python 3.10 or newer.

On Windows, double-click `start_gui.cmd`, or run:

```shell
python -m comfy_workflow_check gui
```

Choose one or more exported JSON files, then **Check**. The report points to JSON array indexes, for example `$.nodes[7].inputs[2]`. Save a separate JSON report if needed; the GUI refuses to overwrite existing files.

On Linux, the desktop UI needs the Python Tk package from your system distribution. The CLI does not need Tk.

### Command line

```shell
python -m comfy_workflow_check check examples/healthy-workflow.json
python -m comfy_workflow_check check examples/h3-broken-api.json
python -m comfy_workflow_check check path/to/workflow.json --json --redact-names
python -m comfy_workflow_check check path/to/workflows --recursive --strict
python -m comfy_workflow_check timeline 10
```

The last command returns 243 frames, first index 0, midpoint 121 and last index 242 at the modeled 24 fps grid. The encoded duration may differ from the requested duration because H3 snaps the frame count.

Exit status: **0** no errors; **1** one or more errors (or warnings with `--strict`); **2** command-line or setup error. Informational diagnostics do not fail a check. Use `--quiet-info` for compact text output.

Optional environment validation:
```shell
python -m comfy_workflow_check check path/to/api.json --object-info object_info.json
```

Supply a JSON snapshot from your own trusted ComfyUI installation's `/object_info` endpoint. This utility does not request the snapshot or connect to your server.

Optional editable installation:
```shell
python -m pip install -e .
comfy-workflow-check --help
```

## What the bundled examples demonstrate

All four examples are original, small synthetic graph fixtures, not downloaded user workflows. The H3 example uses placeholder model/media names; it is for validation only, not a runnable generation workflow.

| Example | Expected |
| --- | --- |
| `healthy-workflow.json` | 0 errors |
| `broken-workflow.json` | Missing endpoint and stale input pointer |
| `h3-api.json` | Bound picture/video and two audio labels, valid midpoint |
| `h3-broken-api.json` | Unbound/malformed references, orphan soundtrack, snapped length, guide out of range |

### Why reference audio numbering matters

A reference video's paired soundtrack has its own audio tag; standalone audio follows the paired tracks. Thus the first standalone audio may be `<Audio 2>` even when it is plugged into the first standalone slot. Reference numbers refer to available media, not the raw port suffixes. Disconnected or dynamic references require a runtime review.

## Limits and privacy

This is a **static preflight**, not a complete ComfyUI JSON Schema or runtime validator. It cannot evaluate arbitrary expressions, execute custom nodes, identify installed model files, inspect the content of linked media, guarantee GPU compatibility, or decide whether a rendered video follows the prompt. Visual cycles are warnings; executable API cycles are errors. An inconsistency on an inactive node can still be a structural error, without implying that the current render will fail.

The local H3 checks follow documented standard ComfyUI nodes. The cloud API H3 partner nodes and custom forks may use other fields, reference syntax, timing rules, or runtime switches. No claims are made about those variants. The tool never accesses the internet. It rejects duplicate JSON keys and limits input files to 64 MiB. Review any exported report before sharing it; counts, locations and optional filenames may still reveal graph structure.

## Tests

```shell
python -m unittest discover -s tests -v
```

The synthetic tests exercise both visual link shapes, subgraph boundary ports, broken node/link records, common schema mismatches, API dependencies, guide timing, tag numbering, a linked-widget regression, malformed JSON and CLI return codes. The project is new and is not affiliated with ComfyUI or MiniMax; it has no claimed adoption metrics.

## References

- [ComfyUI workflow JSON specification](https://docs.comfy.org/specs/workflow_json)
- [ComfyUI local MiniMax H3 node implementation](https://github.com/Comfy-Org/ComfyUI/blob/master/comfy_extras/nodes_minimax_h3.py)
- [ComfyUI multiframe H3 tutorial](https://github.com/Comfy-Org/docs/blob/main/tutorials/video/minimax/minimax-h3-multiframe.mdx)
- [ComfyUI H3 workflow guidance](https://github.com/Comfy-Org/docs/blob/main/tutorials/video/minimax/minimax-h3.mdx)

The implementation and examples here are original; no upstream code, model weights, images or videos are bundled.

## Contribute

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). The project is licensed under [MIT](LICENSE).
