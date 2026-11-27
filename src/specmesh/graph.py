"""Unified Semantic Architecture Graph indexing SemanticNodes and SemanticEdges."""

from __future__ import annotations

from dataclasses import dataclass, field

from specmesh.models import SemanticEdge, SemanticNode


@dataclass
class SemanticArchitectureGraph:
    """In-memory graph of extracted architectural entities and edges."""

    nodes: list[SemanticNode] = field(default_factory=list)
    edges: list[SemanticEdge] = field(default_factory=list)

    def add(self, nodes: list[SemanticNode], edges: list[SemanticEdge]) -> None:
        self.nodes.extend(nodes)
        self.edges.extend(edges)

    def nodes_by_type(self, node_type: str) -> list[SemanticNode]:
        return [n for n in self.nodes if n.node_type == node_type]

    def edges_by_type(self, edge_type: str) -> list[SemanticEdge]:
        return [e for e in self.edges if e.edge_type == edge_type]
