"""SpecMesh: Deterministic Cross-Artifact Semantic Coherence & Pre-Refinement Gate."""

from specmesh.engine import SpecMesh, SpecMeshConfig
from specmesh.models import (
    ArtifactKind,
    CoherenceFinding,
    RefinementQuestion,
    SemanticNode,
    Severity,
    SourceArtifact,
)

__all__ = [
    "ArtifactKind",
    "CoherenceFinding",
    "RefinementQuestion",
    "SemanticNode",
    "Severity",
    "SourceArtifact",
    "SpecMesh",
    "SpecMeshConfig",
]
