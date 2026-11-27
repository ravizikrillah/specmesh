"""Canonical domain models for SpecMesh."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class ArtifactKind(str, Enum):
    """Supported System Analyst source artifact types."""

    PLANTUML = "plantuml"
    MERMAID = "mermaid"
    MARKDOWN_SPEC = "markdown_spec"
    OPENAPI = "openapi"
    ASYNCAPI = "asyncapi"
    PROTOBUF = "protobuf"
    SQL_DDL = "sql_ddl"


class Severity(str, Enum):
    """Rule finding severity levels."""

    ERROR = "error"
    WARNING = "warning"
    OFF = "off"


@dataclass(frozen=True)
class SourceArtifact:
    """Physical specification file in the repository."""

    path: str
    kind: ArtifactKind


@dataclass(frozen=True)
class SemanticNode:
    """Normalized architectural entity extracted from a SourceArtifact."""

    node_type: str  # Participant | Endpoint | RpcMethod | EventTopic | Table | Column | State | ErrorCode
    name: str
    artifact_path: str
    line: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SemanticEdge:
    """Directed relationship between two SemanticNode entities."""

    edge_type: str  # CALLS | PUBLISHES | MUTATES_TABLE | TRANSITIONS_TO | RETURNS_ERROR
    source_name: str
    target_name: str
    artifact_path: str
    line: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CoherenceFinding:
    """Deterministic cross-artifact rule violation."""

    rule_id: str
    severity: Severity
    message: str
    artifact_path: str
    line: int = 1
    related_artifact: str = ""
    related_line: int = 1
    refinement_role: str = "Backend"  # PO | Backend | Frontend | QA
    refinement_question: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["severity"] = self.severity.value
        return data


@dataclass(frozen=True)
class RefinementQuestion:
    """Stakeholder-routed question generated from a CoherenceFinding."""

    role: str
    rule_id: str
    question: str
    artifact_path: str
    line: int


@dataclass(frozen=True)
class CheckReport:
    """Full result of running SpecMesh over a specification workspace."""

    passed: bool
    artifacts_scanned: int
    nodes_extracted: int
    findings: list[CoherenceFinding] = field(default_factory=list)
    questions: list[RefinementQuestion] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.WARNING)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "artifacts_scanned": self.artifacts_scanned,
            "nodes_extracted": self.nodes_extracted,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "findings": [f.to_dict() for f in self.findings],
            "questions": [asdict(q) for q in self.questions],
        }
