"""Check executable ComfyUI API prompt JSON without invoking its server."""
from __future__ import annotations

from typing import Any

from .model import Input, MISSING, Node, Report, cycle_check, slot


def _link(value: Any) -> tuple[str, int] | None:
    # Comfy's API represents edges as [node_id (string), output_index].
    if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
        index = slot(value[1])
        if index is not None:
            return value[0], index
    return None


def _flatten(inputs: dict) -> list[tuple[str, Any]]:
    pending = list(reversed(list(inputs.items())))
    flattened = []
    while pending:
        name, value = pending.pop()
        if isinstance(value, dict) and name in {
                "ref_images", "ref_videos", "ref_video_audios", "ref_audios"}:
            for field, item in reversed(list(value.items())):
                pending.append((f"{name}.{field}", item))
        else:
            flattened.append((name, value))
    return flattened


def _definition(object_info: dict | None, kind: str) -> dict:
    value = object_info.get(kind) if object_info is not None else None
    return value if isinstance(value, dict) else {}


def inspect_api(prompt: dict, report: Report,
                object_info: dict | None = None) -> dict[str, Node]:
    report.graphs += 1
    report.nodes += len(prompt)
    nodes: dict[str, Node] = {}
    for idx, (nid, raw) in enumerate(prompt.items()):
        location = f"$.api.nodes[{idx}]"
        if not isinstance(nid, str) or not nid or not isinstance(raw, dict):
            report.add("error", "API_NODE", location, "Invalid API node record.")
            continue
        kind = raw.get("class_type")
        if not isinstance(kind, str) or not kind:
            report.add("error", "API_CLASS", location, "Missing class_type.")
            kind = ""
        inputs = raw.get("inputs")
        if not isinstance(inputs, dict):
            report.add("error", "API_INPUTS", location, "Missing inputs object.")
            inputs = {}
        node = Node(nid, kind, location, raw=raw)
        nodes[nid] = node
        if object_info is not None and kind not in object_info:
            report.add("error", "API_NODE_UNAVAILABLE", location,
                       "Node class is absent from the supplied object_info snapshot.")
        for name, value in _flatten(inputs):
            edge = _link(value)
            node.inputs[name] = (Input(linked=True, source=edge[0], source_slot=edge[1])
                                 if edge else Input(value=value))
        definition = _definition(object_info, kind)
        schema = definition.get("input")
        required = schema.get("required", {}) if isinstance(schema, dict) else {}
        if isinstance(required, dict):
            for name, descriptor in required.items():
                tag = descriptor[0] if isinstance(descriptor, list) and descriptor else None
                dynamic = isinstance(tag, str) and ("DYNAMIC" in tag or "AUTOGROW" in tag)
                if not dynamic and name not in inputs:
                    report.add("error", "API_REQUIRED_INPUT", location,
                               "Required input absent according to the supplied object_info.")
    edges = []
    for node in nodes.values():
        for idx, inp in enumerate(node.inputs.values()):
            if not inp.linked:
                continue
            report.links += 1
            where = f"{node.location}.inputs[{idx}]"
            source = nodes.get(inp.source or "")
            if source is None:
                report.add("error", "API_SOURCE_MISSING", where,
                           "Referenced source node does not exist.")
                continue
            edges.append((source.id, node.id))
            definition = _definition(object_info, source.kind)
            ports = definition.get("output")
            if isinstance(ports, list) and inp.source_slot >= len(ports):
                report.add("error", "API_PORT_MISSING", where,
                           "Source output index exceeds the supplied object_info.")
            # Simple scalar nodes are safe to inspect; never execute extension code.
            if source.kind in {"PrimitiveInt", "PrimitiveFloat", "PrimitiveString",
                               "PrimitiveStringMultiline", "PrimitiveBoolean"}:
                value = source.input("value")
                if not value.linked and value.value is not MISSING:
                    inp.value = value.value
    cycle_check(nodes, edges, report, "$.api", "error")
    return nodes
