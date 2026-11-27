"""PlantUML sequence diagram parser (.puml)."""

from __future__ import annotations

import re
from pathlib import Path

from specmesh.models import SemanticEdge, SemanticNode

_PARTICIPANT_RE = re.compile(
    r"^\s*(?:participant|actor|boundary|control|entity|database|queue)\s+\"?([A-Za-z0-9_.\-]+)\"?",
    re.IGNORECASE,
)
_MSG_RE = re.compile(
    r"^\s*([A-Za-z0-9_.\-]+)\s*(?:->|-->|->>|-->>|<-|<--)[+-]?\s*([A-Za-z0-9_.\-]+)\s*:\s*(.+)$"
)
_ENDPOINT_RE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/[A-Za-z0-9_{}/.\-]+)")
_RPC_SERVICE_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]*Service\.[A-Z][A-Za-z0-9_]*)\b")
_RPC_GRPC_CTX_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]{2,}\.[A-Z][A-Za-z0-9_]{2,})\b")
_TOPIC_RE = re.compile(
    r"(?:publish|emit|consume|kafka|topic)\s*[:(]?\s*`?([A-Za-z0-9_.\-]+)`?",
    re.IGNORECASE,
)
_SQL_MUTATION_RE = re.compile(
    r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+`?([A-Za-z_][A-Za-z0-9_]*)`?",
    re.IGNORECASE,
)
_ALT_ERR_RE = re.compile(r"^\s*(?:alt|else|opt)\s+(.+)$", re.IGNORECASE)
_ERR_CODE_RE = re.compile(r"\b(ES\d{1,3}|ERR_[A-Z0-9_]+|4\d\d|5\d\d)\b")
_PAYLOAD_FIELD_RE = re.compile(r"\b([a-z][a-z0-9_]{2,40})\b")


_STATE_TRANSITION_RE = re.compile(
    r"^\s*(\[\*\]|[A-Za-z0-9_]+)\s*-->\s*(\[\*\]|[A-Za-z0-9_]+)(?:\s*:\s*(.+))?$"
)


def parse_state_diagram_lines(
    lines: list[str], rel_path: str, start_line: int = 1
) -> tuple[list[SemanticNode], list[SemanticEdge]]:
    """Extract State nodes and TRANSITIONS_TO edges from Mermaid stateDiagram or PlantUML state diagrams."""
    nodes: list[SemanticNode] = []
    edges: list[SemanticEdge] = []

    for line_num, raw_line in enumerate(lines, start=start_line):
        line = raw_line.strip()
        if not line or line.startswith(("'", "%%")):
            continue
        m = _STATE_TRANSITION_RE.match(line)
        if not m:
            continue
        src_raw, dst_raw = m.group(1), m.group(2)
        if src_raw == "[*]" and dst_raw != "[*]":
            nodes.append(
                SemanticNode("State", dst_raw.upper(), rel_path, line_num, {"initial": True})
            )
        elif dst_raw == "[*]" and src_raw != "[*]":
            nodes.append(
                SemanticNode("State", src_raw.upper(), rel_path, line_num, {"terminal": True})
            )
        elif src_raw != "[*]" and dst_raw != "[*]":
            src = src_raw.upper()
            dst = dst_raw.upper()
            nodes.append(SemanticNode("State", src, rel_path, line_num))
            nodes.append(SemanticNode("State", dst, rel_path, line_num))
            edges.append(SemanticEdge("TRANSITIONS_TO", src, dst, rel_path, line_num))

    return nodes, edges


def parse_plantuml(path: Path, rel_path: str) -> tuple[list[SemanticNode], list[SemanticEdge]]:
    """Extract behavioral nodes and edges from a PlantUML or Mermaid diagram."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if any("statediagram" in ln.lower() for ln in lines[:10]):
        return parse_state_diagram_lines(lines, rel_path, start_line=1)
    return parse_sequence_lines(lines, rel_path, start_line=1)


def parse_sequence_lines(
    lines: list[str], rel_path: str, start_line: int = 1
) -> tuple[list[SemanticNode], list[SemanticEdge]]:
    """Shared line parser for PlantUML (.puml) and Mermaid (sequenceDiagram) flows."""
    nodes: list[SemanticNode] = []
    edges: list[SemanticEdge] = []
    seen_participants: set[str] = set()
    branch_stack: list[bool] = []
    is_async_flow = False

    for line_num, raw_line in enumerate(lines, start=start_line):
        line = raw_line.strip()
        if not line or line.startswith(("'", "%%")):
            continue

        if p_match := _PARTICIPANT_RE.match(line):
            name = p_match.group(1)
            if name not in seen_participants:
                seen_participants.add(name)
                nodes.append(SemanticNode("Participant", name, rel_path, line_num))
            continue

        if alt_match := _ALT_ERR_RE.match(line):
            cond = alt_match.group(1)
            is_err_branch = any(
                kw in cond.lower()
                for kw in ("fail", "error", "timeout", "duplicate", "invalid", "4", "5", "es")
            )
            branch_stack.append(is_err_branch)
            for code in _ERR_CODE_RE.findall(cond):
                nodes.append(
                    SemanticNode(
                        "ErrorCode",
                        code,
                        rel_path,
                        line_num,
                        {"branch": cond, "source": "sequence_flow"},
                    )
                )
            continue

        if re.match(r"^(?:loop|group|par|critical|break)\b", line, re.IGNORECASE):
            branch_stack.append(False)
            continue

        if line.lower() in ("end", "end alt", "end opt"):
            if branch_stack:
                branch_stack.pop()
            continue

        if msg_match := _MSG_RE.match(line):
            src, dst, label = msg_match.group(1), msg_match.group(2), msg_match.group(3)
            for p in (src, dst):
                if p not in seen_participants:
                    seen_participants.add(p)
                    nodes.append(SemanticNode("Participant", p, rel_path, line_num))

            if ep_match := _ENDPOINT_RE.search(label):
                ep_name = f"{ep_match.group(1).upper()} {ep_match.group(2)}"
                fields = [
                    f
                    for f in _PAYLOAD_FIELD_RE.findall(label.split(ep_match.group(0), 1)[-1])
                    if "_" in f
                ]
                nodes.append(
                    SemanticNode(
                        "Endpoint",
                        ep_name,
                        rel_path,
                        line_num,
                        {"referenced_fields": fields, "source": "sequence_call"},
                    )
                )
                edges.append(SemanticEdge("CALLS", src, ep_name, rel_path, line_num))

            rpc_match = _RPC_SERVICE_RE.search(label)
            if not rpc_match and "grpc" in label.lower():
                candidate = _RPC_GRPC_CTX_RE.search(label)
                if candidate and not candidate.group(1).split(".")[0].endswith(("Response", "Request")):
                    rpc_match = candidate
            if rpc_match:
                rpc_name = rpc_match.group(1)
                nodes.append(
                    SemanticNode("RpcMethod", rpc_name, rel_path, line_num, {"source": "sequence_call"})
                )
                edges.append(SemanticEdge("CALLS", src, rpc_name, rel_path, line_num))

            if any(kw in src.lower() for kw in ("kafka", "mq", "webhook", "queue")):
                is_async_flow = True

            if topic_match := _TOPIC_RE.search(label):
                topic = topic_match.group(1)
                is_async_flow = True
                nodes.append(SemanticNode("EventTopic", topic, rel_path, line_num))
                edges.append(SemanticEdge("PUBLISHES", src, topic, rel_path, line_num))

            if "webhook" in label.lower() or "callback" in label.lower():
                is_async_flow = True

            if sql_match := _SQL_MUTATION_RE.search(label):
                tbl = sql_match.group(1).lower()
                edges.append(
                    SemanticEdge(
                        "MUTATES_TABLE",
                        src,
                        tbl,
                        rel_path,
                        line_num,
                        {"async_flow": is_async_flow, "has_idempotency": "idempotency" in label.lower()},
                    )
                )

            if any(branch_stack) or "return" in label.lower() or "error" in label.lower():
                for code in _ERR_CODE_RE.findall(label):
                    nodes.append(
                        SemanticNode(
                            "ErrorCode",
                            code,
                            rel_path,
                            line_num,
                            {"label": label, "source": "sequence_flow"},
                        )
                    )
                    edges.append(SemanticEdge("RETURNS_ERROR", src, code, rel_path, line_num))

    return nodes, edges
