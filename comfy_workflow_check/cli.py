"""Command-line entry point and report formatting shared by the desktop GUI."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Iterable

from . import __version__
from .check import check_file, load_json
from .h3 import timeline


def load_object_info(path: str | Path | None) -> dict | None:
    if path is None:
        return None
    data = load_json(path)
    if not isinstance(data, dict):
        raise ValueError("object_info must be a JSON object")
    return data


def collect(paths: Iterable[str], recursive: bool = False) -> list[Path]:
    found = []
    seen = set()
    for item in paths:
        path = Path(item)
        if path.is_dir():
            candidates = sorted(path.rglob("*.json") if recursive else path.glob("*.json"))
        else:
            candidates = [path]
        for candidate in candidates:
            normalized = candidate.resolve()
            if normalized not in seen:
                found.append(candidate)
                seen.add(normalized)
    return found


def run_checks(paths: Iterable[Path], object_info: dict | None = None,
               redact_names: bool = False) -> list[dict[str, Any]]:
    results = []
    for i, path in enumerate(paths, 1):
        results.append({"file": f"file-{i}" if redact_names else path.name,
                        **check_file(path, object_info).as_dict()})
    return results


def render_text(results: list[dict], include_info: bool = True) -> str:
    sections = []
    for r in results:
        # Escape control characters in filenames on terminal output.
        filename = "".join(c if c.isprintable() else "?" for c in r["file"])
        lines = [f"{filename}: {r['format']} | {r['graphs']} graphs | "
                 f"{r['nodes']} nodes | {r['links']} links | {r['h3_nodes']} H3",
                 f"  {r['errors']} errors, {r['warnings']} warnings, {r['infos']} info"]
        for d in r["diagnostics"]:
            if not include_info and d["severity"] == "info":
                continue
            lines.append(f"  {d['severity'].upper():7} {d['code']}: "
                         f"{d['location']} — {d['message']}")
        sections.append("\n".join(lines))
    return "\n\n".join(sections) + (
        "\n\n" if sections else "") + (
        f"Total: {len(results)} files; {sum(r['errors'] for r in results)} errors; "
        f"{sum(r['warnings'] for r in results)} warnings.")


def exit_code(results: list[dict], strict: bool = False) -> int:
    return int(any(r["errors"] or (strict and r["warnings"]) for r in results))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="comfy-workflow-check",
                                     description="Offline JSON preflight for ComfyUI and MiniMax H3.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Check workflow/API JSON exports")
    check.add_argument("paths", nargs="+", help="JSON files or directories")
    check.add_argument("--recursive", action="store_true", help="Scan nested JSON files")
    check.add_argument("--object-info", help="Optional trusted local object_info JSON snapshot")
    check.add_argument("--json", action="store_true", help="Emit machine-readable results")
    check.add_argument("--strict", action="store_true", help="Exit 1 on warnings too")
    check.add_argument("--quiet-info", action="store_true", help="Hide info in text output")
    check.add_argument("--redact-names", action="store_true", help="Omit input filenames")
    calc = sub.add_parser("timeline", help="Compute H3 frame grid and anchor indexes")
    calc.add_argument("seconds", help="Duration in seconds, e.g. 10")
    gui = sub.add_parser("gui", help="Open the local file-picker GUI")
    gui.add_argument("--self-test", metavar="JSON", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        if args.command == "timeline":
            print(json.dumps(timeline(args.seconds), ensure_ascii=False, indent=2))
            return 0
        if args.command == "gui":
            try:
                from .gui import launch
            except ImportError:
                parser.exit(2, "Tkinter is not installed; use the check or timeline command.\n")
            return launch(args.self_test)
        info = load_object_info(args.object_info)
        paths = collect(args.paths, args.recursive)
        if not paths:
            parser.error("no JSON files found")
        result = run_checks(paths, info, args.redact_names)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(render_text(result, not args.quiet_info))
        return exit_code(result, args.strict)
    except (OSError, ValueError, RecursionError) as exc:
        # Avoid accidentally printing private input content/paths from exceptions.
        parser.exit(2, f"Input or environment error ({type(exc).__name__}). See --help.\n")
    return 2
