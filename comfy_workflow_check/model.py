"""Shared diagnostic and normalized graph structures."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

MISSING = object()


def key(value: Any) -> str | None:
    """Normalize ordinary JSON IDs without treating bool as an integer."""
    if isinstance(value, str) and value:
        return value
    if type(value) is int:
        return str(value)
    return None


def slot(value: Any) -> int | None:
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 10:
        return int(value)
    return None


@dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    location: str
    message: str


@dataclass
class Report:
    format: str = "unknown"
    graphs: int = 0
    nodes: int = 0
    links: int = 0
    h3_nodes: int = 0
    diagnostics: list[Diagnostic] = field(default_factory=list)

    def add(self, severity: str, code: str, location: str, message: str) -> None:
        self.diagnostics.append(Diagnostic(severity, code, location, message))

    @property
    def errors(self) -> int:
        return sum(d.severity == "error" for d in self.diagnostics)

    @property
    def warnings(self) -> int:
        return sum(d.severity == "warning" for d in self.diagnostics)

    @property
    def infos(self) -> int:
        return sum(d.severity == "info" for d in self.diagnostics)

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "errors": self.errors, "warnings": self.warnings,
                "infos": self.infos}


@dataclass
class Input:
    value: Any = MISSING
    linked: bool = False
    source: str | None = None
    source_slot: int | None = None

    @property
    def present(self) -> bool:
        return self.linked or (self.value is not MISSING and self.value is not None)


@dataclass
class Node:
    id: str
    kind: str
    location: str
    inputs: dict[str, Input] = field(default_factory=dict)
    mode: int = 0
    raw: dict[str, Any] = field(default_factory=dict)

    def input(self, name: str) -> Input:
        return self.inputs.get(name, Input())


def cycle_check(nodes: dict[str, Node], edges: list[tuple[str, str]],
                report: Report, location: str, severity: str) -> None:
    # Kahn's algorithm: iterative and linear even on very deep workflows.
    from collections import deque

    degree = dict.fromkeys(nodes, 0)
    outgoing: dict[str, list[str]] = {k: [] for k in nodes}
    for a, b in edges:
        if a in nodes and b in nodes:
            degree[b] += 1
            outgoing[a].append(b)
    pending = deque(k for k, n in degree.items() if n == 0)
    visited = 0
    while pending:
        visited += 1
        for child in outgoing[pending.popleft()]:
            degree[child] -= 1
            if degree[child] == 0:
                pending.append(child)
    if visited != len(nodes):
        report.add(severity, "GRAPH_CYCLE", location,
                   "Dependency cycle found; some nodes cannot be ordered.")
