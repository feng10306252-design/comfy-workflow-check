"""Visual workflow graph checks for ComfyUI 0.4 and 1.x exports."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from .model import Input, MISSING, Node, Report, cycle_check, key, slot


def _array(value: Any, report: Report, where: str) -> list:
    if isinstance(value, list):
        return value
    report.add("error", "ARRAY_EXPECTED", where, "Expected an array.")
    return []


def _ports(raw: dict, direction: str, report: Report, where: str) -> list:
    value = raw.get(direction, [])
    return _array(value, report, f"{where}.{direction}")


def _field(raw: Any, name: str) -> Any:
    return raw.get(name) if isinstance(raw, dict) else None


def _as_link(raw: Any) -> tuple | None:
    if isinstance(raw, list) and len(raw) >= 6:
        return tuple(raw[:6])
    if isinstance(raw, dict) and all(k in raw for k in
                                     ("id", "origin_id", "origin_slot",
                                      "target_id", "target_slot", "type")):
        return tuple(raw[k] for k in ("id", "origin_id", "origin_slot",
                                      "target_id", "target_slot", "type"))
    return None


def _types(value: Any) -> set[str] | None:
    # Only compare familiar port types. Combo lists, numeric LiteGraph types,
    # and extension-specific descriptors need the real backend validator.
    known = {"IMAGE", "MASK", "AUDIO", "VIDEO", "LATENT", "MODEL", "CLIP",
             "VAE", "CONDITIONING", "STRING", "INT", "FLOAT", "BOOLEAN"}
    if isinstance(value, str):
        members = set(x.strip() for x in value.split(","))
        if members and members <= known:
            return members
    return None


def _widget_values(raw: dict, ports: list) -> dict[str, Any]:
    values = raw.get("widgets_values")
    if isinstance(values, dict):
        return values
    if not isinstance(values, list):
        return {}
    widgets = []
    for port in ports:
        if not isinstance(port, dict) or not isinstance(port.get("widget"), dict):
            continue
        name = port["widget"].get("name", port.get("name"))
        if isinstance(name, str):
            widgets.append(name)
    # Hidden or custom widgets may insert extra values; never guess indexes.
    return dict(zip(widgets, values)) if len(widgets) == len(values) else {}


def _inspect_one(graph: dict, report: Report, label: str,
                 known_types: dict | None, subgraph_ids: set[str]) -> dict[str, Node]:
    report.graphs += 1
    raw_nodes = _array(graph.get("nodes"), report, f"{label}.nodes")
    raw_links = _array(graph.get("links", []), report, f"{label}.links")
    report.nodes += len(raw_nodes)
    report.links += len(raw_links)
    nodes: dict[str, Node] = {}
    endpoints: dict[str, tuple[list, list]] = {}
    virtual: set[str] = set()
    for idx, raw in enumerate(raw_nodes):
        where = f"{label}.nodes[{idx}]"
        if not isinstance(raw, dict) or (nid := key(raw.get("id"))) is None:
            report.add("error", "NODE_ID", where, "Missing or invalid node ID.")
            continue
        if nid in nodes:
            report.add("error", "NODE_DUPLICATE", where, "Duplicate node ID.")
            continue
        kind = raw.get("type")
        if not isinstance(kind, str) or not kind:
            report.add("error", "NODE_TYPE", where, "Missing node type.")
            kind = ""
        ins = _ports(raw, "inputs", report, where)
        outs = _ports(raw, "outputs", report, where)
        endpoints[nid] = (ins, outs)
        values = _widget_values(raw, ins)
        v = Node(nid, kind, where, mode=raw.get("mode", 0), raw=raw)
        for port in ins:
            if not isinstance(port, dict) or not isinstance(port.get("name"), str):
                continue
            name = port["name"]
            widget_name = _field(port.get("widget"), "name") or name
            value = values.get(widget_name, MISSING) if isinstance(widget_name, str) else MISSING
            linked = port.get("link") is not None
            v.inputs[name] = Input(value=MISSING if linked else value, linked=linked)
        nodes[nid] = v
        ui_only = {"Reroute", "PrimitiveNode", "Note", "MarkdownNote"}
        if known_types is not None and kind and kind not in known_types and (
                kind not in subgraph_ids and kind not in ui_only):
            report.add("warning", "NODE_NOT_IN_SNAPSHOT", where,
                       "Node type absent from supplied object_info; may be frontend-only.")
    # Subgraph boundaries are pseudo nodes, not real backend nodes.
    for node_field, boundary_field, is_source in (
            ("inputNode", "inputs", True), ("outputNode", "outputs", False)):
        boundary = graph.get(node_field)
        nid = key(_field(boundary, "id"))
        if nid is None:
            continue
        where = f"{label}.{boundary_field}"
        if nid in endpoints:
            report.add("error", "NODE_DUPLICATE", where,
                       "Subgraph boundary ID conflicts with an internal node.")
            continue
        ports = _array(graph.get(boundary_field, []), report, where)
        endpoints[nid] = ([], ports) if is_source else (ports, [])
        virtual.add(nid)
    edge_by_id: dict[str, tuple[str, int, str, int]] = {}
    target_ports: dict[tuple[str, int], list[str]] = defaultdict(list)
    source_ports: dict[tuple[str, int], list[str]] = defaultdict(list)
    edges: list[tuple[str, str]] = []
    for idx, raw in enumerate(raw_links):
        where = f"{label}.links[{idx}]"
        entry = _as_link(raw)
        if entry is None:
            report.add("error", "LINK_FORMAT", where, "Invalid link record.")
            continue
        lid, a, s, b, t, wire_type = entry
        link_id, origin, target = key(lid), key(a), key(b)
        source_slot, target_slot = slot(s), slot(t)
        if None in (link_id, origin, target, source_slot, target_slot):
            report.add("error", "LINK_FORMAT", where, "Invalid link ID, endpoint or port index.")
            continue
        if link_id in edge_by_id:
            report.add("error", "LINK_DUPLICATE", where, "Duplicate link ID.")
            continue
        edge_by_id[link_id] = (origin, source_slot, target, target_slot)
        if origin not in endpoints or target not in endpoints:
            report.add("error", "LINK_NODE_MISSING", where, "Link endpoint node does not exist.")
            continue
        out_ports, in_ports = endpoints[origin][1], endpoints[target][0]
        if source_slot >= len(out_ports) or target_slot >= len(in_ports):
            report.add("error", "LINK_PORT_MISSING", where, "Link points outside a node's port list.")
            continue
        src, dst = out_ports[source_slot], in_ports[target_slot]
        if not isinstance(src, dict) or not isinstance(dst, dict):
            report.add("error", "PORT_FORMAT", where, "Link attaches to a malformed port.")
            continue
        source_ports[(origin, source_slot)].append(link_id)
        target_ports[(target, target_slot)].append(link_id)
        if target in nodes and isinstance(dst.get("name"), str):
            inp = nodes[target].inputs.setdefault(dst["name"], Input())
            inp.linked, inp.source, inp.source_slot = True, origin, source_slot
            inp.value = MISSING
        edges.append((origin, target))
        compatible = [_types(x) for x in (src.get("type"), wire_type, dst.get("type"))]
        concrete = [x for x in compatible if x is not None]
        if len(concrete) >= 2 and not set.intersection(*concrete):
            report.add("warning", "LINK_TYPE", where,
                       "Known port/link datatypes have no compatible member.")
    for nid, (ins, outs) in endpoints.items():
        where = nodes[nid].location if nid in nodes else f"{label}.boundary"
        for idx, port in enumerate(ins):
            loc = f"{where}.inputs[{idx}]"
            if not isinstance(port, dict):
                report.add("error", "PORT_FORMAT", loc, "Invalid input port record.")
                continue
            actual = target_ports[(nid, idx)]
            if len(actual) > 1:
                report.add("error", "INPUT_MULTIPLE_LINKS", loc, "Multiple links target one input.")
            if nid in virtual:
                raw_ids = port.get("linkIds", [])
                declared = [key(x) for x in raw_ids] if isinstance(raw_ids, list) else []
            else:
                declared = [] if port.get("link") is None else [key(port["link"])]
            if len(actual) != len(declared) or set(actual) != set(declared):
                report.add("error", "INPUT_LINK_MISMATCH", loc,
                           "Input link pointer disagrees with the graph link table.")
        for idx, port in enumerate(outs):
            loc = f"{where}.outputs[{idx}]"
            if not isinstance(port, dict):
                report.add("error", "PORT_FORMAT", loc, "Invalid output port record.")
                continue
            raw_ids = port.get("linkIds" if nid in virtual else "links")
            if raw_ids is None:
                declared = []
            elif isinstance(raw_ids, list):
                declared = [key(x) for x in raw_ids]
            else:
                report.add("error", "PORT_LINKS_FORMAT", loc, "Output link list is not an array.")
                continue
            actual = source_ports[(nid, idx)]
            if len(actual) != len(declared) or set(actual) != set(declared):
                report.add("error", "OUTPUT_LINK_MISMATCH", loc,
                           "Output link pointers disagree with the graph link table.")
    cycle_check(nodes, edges, report, label, "warning")
    # Resolve only simple core primitive widgets, never evaluate graph expressions.
    for n in nodes.values():
        for inp in n.inputs.values():
            source = nodes.get(inp.source or "")
            if source and source.mode == 0 and source.kind in {
                    "PrimitiveInt", "PrimitiveFloat", "PrimitiveString",
                    "PrimitiveStringMultiline", "PrimitiveBoolean", "PrimitiveNode"}:
                val = source.input("value").value
                if val is MISSING:
                    widgets = source.raw.get("widgets_values")
                    if isinstance(widgets, list) and widgets and isinstance(
                            widgets[0], (str, int, float, bool)):
                        val = widgets[0]
                if val is not MISSING and not source.input("value").linked:
                    inp.value = val
    return nodes


def inspect_visual(document: dict, report: Report,
                   object_info: dict | None = None) -> list[dict[str, Node]]:
    version = document.get("version")
    if version not in (0.4, 1, 1.0, None):
        report.add("warning", "WORKFLOW_VERSION", "$",
                   "Unknown workflow version; only structural checks are attempted.")
    pending = [(document, "$")]
    graphs = []
    seen: set[int] = set()
    while pending:
        graph, label = pending.pop()
        if id(graph) in seen:
            continue
        seen.add(id(graph))
        graphs.append((graph, label))
        definitions = graph.get("definitions")
        if not isinstance(definitions, dict):
            continue
        subgraphs = definitions.get("subgraphs", [])
        if not isinstance(subgraphs, list):
            report.add("error", "SUBGRAPH_FORMAT", label, "Invalid subgraph list.")
            continue
        for idx, subgraph in reversed(list(enumerate(subgraphs))):
            where = f"{label}.definitions.subgraphs[{idx}]"
            if isinstance(subgraph, dict):
                pending.append((subgraph, where))
            else:
                report.add("error", "SUBGRAPH_FORMAT", where, "Invalid subgraph.")
    subgraph_ids = {k for g, _ in graphs[1:] if (k := key(g.get("id"))) is not None}
    return [_inspect_one(g, report, label, object_info, subgraph_ids)
            for g, label in graphs]
