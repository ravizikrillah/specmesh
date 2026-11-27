"""Main SpecMesh orchestrator loading specmesh.yaml, parsing artifacts, and running rules."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from specmesh.graph import SemanticArchitectureGraph
from specmesh.models import (
    ArtifactKind,
    CheckReport,
    RefinementQuestion,
    Severity,
    SourceArtifact,
)
from specmesh.parsers.contracts import parse_openapi_or_asyncapi, parse_protobuf
from specmesh.parsers.markdown_spec import parse_markdown_spec
from specmesh.parsers.plantuml import parse_plantuml
from specmesh.parsers.sql_ddl import parse_sql_ddl
from specmesh.rules import evaluate_rules


@dataclass
class SpecMeshConfig:
    """Declarative configuration loaded from specmesh.yaml."""

    flows: list[str] = field(
        default_factory=lambda: [
            "flows/**/*.puml",
            "**/*.puml",
            "flows/**/*.mmd",
            "flows/**/*.mermaid",
            "**/*.mmd",
            "**/*.mermaid",
        ]
    )
    contracts: list[str] = field(
        default_factory=lambda: [
            "contracts/**/*.yaml",
            "contracts/**/*.yml",
            "contracts/**/*.proto",
            "contracts/**/*.md",
        ]
    )
    db: list[str] = field(default_factory=lambda: ["db/**/*.sql", "**/*.sql"])
    docs: list[str] = field(default_factory=lambda: ["docs/**/*.md"])
    sql_dialect: str = "auto"
    severity_overrides: dict[str, str] = field(default_factory=dict)

    def to_yaml(self) -> str:
        return yaml.safe_dump(
            {
                "flows": self.flows,
                "contracts": self.contracts,
                "db": self.db,
                "docs": self.docs,
                "sql_dialect": self.sql_dialect,
                "severity_overrides": self.severity_overrides,
            },
            sort_keys=False,
        )

    @classmethod
    def from_file(cls, path: Path) -> SpecMeshConfig:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls(
            flows=data.get("flows", ["flows/**/*.puml", "**/*.puml"]),
            contracts=data.get(
                "contracts",
                ["contracts/**/*.yaml", "contracts/**/*.yml", "contracts/**/*.proto", "contracts/**/*.md"],
            ),
            db=data.get("db", ["db/**/*.sql", "**/*.sql"]),
            docs=data.get("docs", ["docs/**/*.md"]),
            sql_dialect=data.get("sql_dialect", "auto"),
            severity_overrides=data.get("severity_overrides", {}),
        )


class SpecMesh:
    """Deterministic cross-artifact coherence checker for System Analysts."""

    def __init__(self, repo_root: Path, config: SpecMeshConfig | None = None) -> None:
        self.repo_root = repo_root.resolve()
        cfg_path = self.repo_root / "specmesh.yaml"
        if config is not None:
            self.config = config
        elif cfg_path.exists():
            self.config = SpecMeshConfig.from_file(cfg_path)
        else:
            self.config = SpecMeshConfig()

    def discover_artifacts(self) -> list[SourceArtifact]:
        """Discover matching SourceArtifacts without duplicating files."""
        seen: set[Path] = set()
        artifacts: list[SourceArtifact] = []

        def _collect(patterns: list[str], default_kind: ArtifactKind | None = None) -> None:
            for pat in patterns:
                for p in sorted(self.repo_root.glob(pat)):
                    if not p.is_file() or p in seen:
                        continue
                    if any(part.startswith(".") for part in p.relative_to(self.repo_root).parts):
                        continue
                    seen.add(p)
                    rel = p.relative_to(self.repo_root).as_posix()
                    kind = default_kind or _infer_kind(p)
                    if kind is not None:
                        artifacts.append(SourceArtifact(path=rel, kind=kind))

        _collect(self.config.flows, ArtifactKind.PLANTUML)
        _collect(self.config.contracts, None)
        _collect(self.config.db, ArtifactKind.SQL_DDL)
        _collect(self.config.docs, ArtifactKind.MARKDOWN_SPEC)
        return artifacts

    def build_graph(self) -> tuple[list[SourceArtifact], SemanticArchitectureGraph]:
        """Discover and parse all artifacts into a SemanticArchitectureGraph."""
        artifacts = self.discover_artifacts()
        graph = SemanticArchitectureGraph()

        for art in artifacts:
            full_path = self.repo_root / art.path
            if art.kind in (ArtifactKind.PLANTUML, ArtifactKind.MERMAID):
                n, e = parse_plantuml(full_path, art.path)
            elif art.kind == ArtifactKind.MARKDOWN_SPEC:
                n, e = parse_markdown_spec(full_path, art.path, sql_dialect=self.config.sql_dialect)
            elif art.kind in (ArtifactKind.OPENAPI, ArtifactKind.ASYNCAPI):
                n, e = parse_openapi_or_asyncapi(full_path, art.path)
            elif art.kind == ArtifactKind.PROTOBUF:
                n, e = parse_protobuf(full_path, art.path)
            elif art.kind == ArtifactKind.SQL_DDL:
                n, e = parse_sql_ddl(full_path, art.path, dialect=self.config.sql_dialect)
            else:
                continue
            graph.add(n, e)
        return artifacts, graph

    def check(
        self,
        scope_prefixes: list[str] | None = None,
        changed_only: bool = False,
    ) -> CheckReport:
        """Parse all discovered artifacts, build the graph, and run deterministic rules."""
        artifacts, graph = self.build_graph()

        findings = evaluate_rules(graph, self.config.severity_overrides)

        if scope_prefixes:
            norm_prefixes = [p.strip("./") for p in scope_prefixes if p.strip()]
            findings = [
                f
                for f in findings
                if any(
                    f.artifact_path.startswith(pref) or f.related_artifact.startswith(pref)
                    for pref in norm_prefixes
                )
            ]

        if changed_only:
            changed = _git_changed_files(self.repo_root)
            findings = [
                f
                for f in findings
                if f.artifact_path in changed or f.related_artifact in changed
            ]

        questions = [
            RefinementQuestion(
                role=f.refinement_role,
                rule_id=f.rule_id,
                question=f.refinement_question,
                artifact_path=f.artifact_path,
                line=f.line,
            )
            for f in findings
            if f.refinement_question
        ]
        passed = not any(f.severity == Severity.ERROR for f in findings)

        return CheckReport(
            passed=passed,
            artifacts_scanned=len(artifacts),
            nodes_extracted=len(graph.nodes),
            findings=findings,
            questions=questions,
        )


def _git_changed_files(repo_root: Path) -> set[str]:
    """Return relative paths of modified/untracked files in git working tree."""
    if not (repo_root / ".git").exists():
        return set()
    changed: set[str] = set()
    proc = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    for line in proc.stdout.splitlines():
        if len(line) > 3:
            changed.add(line[3:].strip().split(" -> ")[-1])
    return changed


def _infer_kind(path: Path) -> ArtifactKind | None:
    suf = path.suffix.lower()
    if suf == ".puml":
        return ArtifactKind.PLANTUML
    if suf in (".mmd", ".mermaid"):
        return ArtifactKind.MERMAID
    if suf == ".proto":
        return ArtifactKind.PROTOBUF
    if suf == ".sql":
        return ArtifactKind.SQL_DDL
    if suf == ".md":
        return ArtifactKind.MARKDOWN_SPEC
    if suf in (".yaml", ".yml", ".json"):
        return ArtifactKind.OPENAPI
    return None
