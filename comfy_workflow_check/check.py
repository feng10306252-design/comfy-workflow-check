"""File loading and dispatch. No node execution and no network access."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .api import inspect_api
from .graph import inspect_visual
from .h3 import inspect_h3
from .model import Report

MAX_BYTES = 64 * 1024 * 1024


class DuplicateKey(ValueError):
    pass


def _pairs(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise DuplicateKey("Duplicate JSON object key")
        result[k] = v
    return result


def _reject_constant(value):
    raise ValueError("Non-finite JSON number")


def load_json(path: str | Path) -> Any:
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("JSON exceeds 64 MiB")
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
                      parse_constant=_reject_constant)


def check_document(data: Any, object_info: dict | None = None) -> Report:
    report = Report()
    if not isinstance(data, dict):
        report.add("error", "FORMAT", "$", "Expected a JSON object.")
        return report
    if "nodes" in data and ("links" in data or "version" in data):
        report.format = "workflow"
        for views in inspect_visual(data, report, object_info):
            inspect_h3(views, report)
        return report
    prompt = data.get("prompt", data)
    if isinstance(prompt, dict) and prompt and (
        any(isinstance(x, dict) and "class_type" in x for x in prompt.values())
        or all(isinstance(x, dict) and "inputs" in x for x in prompt.values())
    ):
        report.format = "api"
        inspect_h3(inspect_api(prompt, report, object_info), report)
    else:
        report.add("error", "FORMAT", "$",
                   "Unrecognized ComfyUI visual workflow or API prompt.")
    return report


def check_file(path: str | Path, object_info: dict | None = None) -> Report:
    try:
        return check_document(load_json(path), object_info)
    except DuplicateKey:
        r = Report()
        r.add("error", "JSON_DUPLICATE_KEY", "$", "Duplicate JSON object key.")
    except json.JSONDecodeError as exc:
        r = Report()
        r.add("error", "JSON_PARSE", "$",
              f"Invalid JSON at line {exc.lineno}, column {exc.colno}.")
    except (OSError, ValueError, RecursionError, UnicodeError):
        r = Report()
        r.add("error", "FILE_READ", "$",
              "Cannot read this JSON (permissions, encoding, nesting or size limit).")
    return r
