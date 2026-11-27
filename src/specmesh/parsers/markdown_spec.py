"""Flexible Markdown IFA/LLD parser (.md) supporting tables and fenced code blocks."""

from __future__ import annotations

import json
import re
from pathlib import Path

from specmesh.models import SemanticEdge, SemanticNode
from specmesh.parsers.contracts import parse_protobuf_lines
from specmesh.parsers.plantuml import parse_sequence_lines, parse_state_diagram_lines
from specmesh.parsers.sql_ddl import parse_sql_text

_ENDPOINT_HDR_RE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/[A-Za-z0-9_{}/.\-]+)")
_RPC_HDR_RE = re.compile(r"`?([A-Z][A-Za-z0-9_]*\.[A-Z][A-Za-z0-9_]*)`?")
_ERR_CODE_RE = re.compile(r"\b(ES\d{1,3}|ERR_[A-Z0-9_]+|4\d\d|5\d\d)\b")

_FIELD_ALIASES = {"field", "parameter", "param", "name", "column", "attribute", "property"}
_TYPE_ALIASES = {"type", "data_type", "datatype", "format"}
_REQ_ALIASES = {"required", "mandatory", "nullable", "optional"}
_LEN_ALIASES = {"maxlength", "max_length", "length", "size"}
_ENUM_ALIASES = {"enum", "allowed", "allowed_values", "values", "options"}
_STATE_FROM_ALIASES = {"current_state", "from_state", "from", "source_state", "state", "status"}
_STATE_TO_ALIASES = {"next_state", "to_state", "target_state", "to", "next"}
_ERR_COL_ALIASES = {"error_code", "code", "http_status", "status_code", "status"}


def _norm_header(cell: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", cell.strip().lower()).strip("_")


def _parse_md_row(line: str) -> list[str]:
    stripped = line.strip().strip("|")
    return [c.strip().strip("`") for c in stripped.split("|")]


def _is_separator_row(cells: list[str]) -> bool:
    return all(re.match(r"^:?-{2,}:?$", c.replace(" ", "")) for c in cells if c)


def _parse_bool_required(val: str, header_name: str) -> bool | None:
    v = val.strip().lower()
    if not v:
        return None
    if header_name == "optional":
        if v in ("yes", "true", "y", "ya"):
            return False
        if v in ("no", "false", "n", "tidak"):
            return True
    if header_name == "nullable":
        if v in ("yes", "true", "y", "ya"):
            return False
        if v in ("no", "false", "n", "tidak"):
            return True
    if v in ("yes", "true", "y", "ya", "mandatory", "required", "m", "wajib"):
        return True
    if v in ("no", "false", "n", "tidak", "optional", "o", "opsional"):
        return False
    return None


def parse_markdown_spec(
    path: Path, rel_path: str, sql_dialect: str = "auto"
) -> tuple[list[SemanticNode], list[SemanticEdge]]:
    """Extract Endpoint, RpcMethod, Column/Field, State, and ErrorCode nodes from .md."""
    nodes: list[SemanticNode] = []
    edges: list[SemanticEdge] = []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()

    current_owner = "markdown_contract"
    i = 0
    while i < len(lines):
        line = lines[i]
        line_num = i + 1

        # 1. Headings or endpoint/RPC declarations outside code blocks
        if ep_match := _ENDPOINT_HDR_RE.search(line):
            ep_name = f"{ep_match.group(1).upper()} {ep_match.group(2)}"
            current_owner = ep_name
            nodes.append(
                SemanticNode("Endpoint", ep_name, rel_path, line_num, {"source": "markdown_ifa"})
            )
        elif line.lstrip().startswith("#") and (rpc_match := _RPC_HDR_RE.search(line)):
            rpc_name = rpc_match.group(1)
            current_owner = rpc_name
            nodes.append(
                SemanticNode("RpcMethod", rpc_name, rel_path, line_num, {"source": "markdown_ifa"})
            )

        # 2. Fenced code blocks (json, mermaid, plantuml/puml, protobuf, sql)
        stripped_fence = line.lstrip()
        if stripped_fence.startswith(("```plantuml", "```puml")):
            block_start = line_num
            i += 1
            buf_puml: list[str] = []
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                buf_puml.append(lines[i])
                i += 1
            p_nodes, p_edges = parse_sequence_lines(buf_puml, rel_path, start_line=block_start + 1)
            nodes.extend(p_nodes)
            edges.extend(p_edges)
            i += 1
            continue

        if stripped_fence.startswith(("```protobuf", "```proto")):
            block_start = line_num
            i += 1
            buf_proto: list[str] = []
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                buf_proto.append(lines[i])
                i += 1
            p_nodes, p_edges = parse_protobuf_lines(buf_proto, rel_path, start_line=block_start + 1)
            nodes.extend(p_nodes)
            edges.extend(p_edges)
            i += 1
            continue

        if stripped_fence.startswith("```sql"):
            block_start = line_num
            i += 1
            buf_sql: list[str] = []
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                buf_sql.append(lines[i])
                i += 1
            s_nodes, s_edges = parse_sql_text(
                "\n".join(buf_sql), rel_path, dialect=sql_dialect, line_offset=block_start
            )
            nodes.extend(s_nodes)
            edges.extend(s_edges)
            i += 1
            continue

        if stripped_fence.startswith("```mermaid"):
            block_start = line_num
            i += 1
            buf_mmd: list[str] = []
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                buf_mmd.append(lines[i])
                i += 1
            if any("sequencediagram" in b.lower() for b in buf_mmd):
                m_nodes, m_edges = parse_sequence_lines(buf_mmd, rel_path, start_line=block_start + 1)
                nodes.extend(m_nodes)
                edges.extend(m_edges)
            elif any("statediagram" in b.lower() for b in buf_mmd):
                s_nodes, s_edges = parse_state_diagram_lines(buf_mmd, rel_path, start_line=block_start + 1)
                nodes.extend(s_nodes)
                edges.extend(s_edges)
            i += 1
            continue

        if line.lstrip().startswith("```json"):
            block_start = line_num
            i += 1
            buf: list[str] = []
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                buf.append(lines[i])
                i += 1
            try:
                parsed = json.loads("\n".join(buf))
                if isinstance(parsed, dict):
                    for key, val in parsed.items():
                        nodes.append(
                            SemanticNode(
                                "ContractField",
                                key,
                                rel_path,
                                block_start,
                                {
                                    "owner": current_owner,
                                    "type": type(val).__name__,
                                    "source": "json_block",
                                },
                            )
                        )
            except json.JSONDecodeError:
                pass
            i += 1
            continue

        # 3. Markdown tables
        if "|" in line and i + 1 < len(lines) and "|" in lines[i + 1]:
            headers_raw = _parse_md_row(line)
            sep_cells = _parse_md_row(lines[i + 1])
            if _is_separator_row(sep_cells) and len(headers_raw) >= 2:
                norm_headers = [_norm_header(h) for h in headers_raw]
                i += 2
                while i < len(lines) and "|" in lines[i] and lines[i].strip():
                    row_num = i + 1
                    cells = _parse_md_row(lines[i])
                    row_map = {
                        norm_headers[idx]: cells[idx]
                        for idx in range(min(len(norm_headers), len(cells)))
                    }
                    _extract_table_row(row_map, norm_headers, current_owner, rel_path, row_num, nodes, edges)
                    i += 1
                continue

        i += 1

    return nodes, edges


def _extract_table_row(
    row: dict[str, str],
    headers: list[str],
    owner: str,
    rel_path: str,
    row_num: int,
    nodes: list[SemanticNode],
    edges: list[SemanticEdge],
) -> None:
    h_set = set(headers)

    # State Transition Matrix
    from_key = next((h for h in headers if h in _STATE_FROM_ALIASES), None)
    to_key = next((h for h in headers if h in _STATE_TO_ALIASES), None)
    if from_key and to_key:
        src_state = row.get(from_key, "").strip().upper()
        dst_state = row.get(to_key, "").strip().upper()
        if src_state and src_state not in ("-", "N/A"):
            nodes.append(SemanticNode("State", src_state, rel_path, row_num, {"terminal": False}))
        if dst_state and dst_state not in ("-", "N/A"):
            nodes.append(SemanticNode("State", dst_state, rel_path, row_num))
        if src_state and dst_state and src_state != "-" and dst_state != "-":
            edges.append(SemanticEdge("TRANSITIONS_TO", src_state, dst_state, rel_path, row_num))
        return

    # Error Matrix
    if h_set & _ERR_COL_ALIASES and not (h_set & _FIELD_ALIASES):
        for col in headers:
            if col in _ERR_COL_ALIASES:
                val = row.get(col, "").strip()
                for code in _ERR_CODE_RE.findall(val):
                    nodes.append(SemanticNode("ErrorCode", code, rel_path, row_num, {"owner": owner}))
        return

    # Field / Parameter table
    field_key = next((h for h in headers if h in _FIELD_ALIASES), None)
    if field_key:
        fname = row.get(field_key, "").strip()
        if not fname or fname in ("-", "N/A"):
            return
        type_key = next((h for h in headers if h in _TYPE_ALIASES), None)
        req_key = next((h for h in headers if h in _REQ_ALIASES), None)
        len_key = next((h for h in headers if h in _LEN_ALIASES), None)
        enum_key = next((h for h in headers if h in _ENUM_ALIASES), None)

        max_len: int | None = None
        if len_key and row.get(len_key, "").strip().isdigit():
            max_len = int(row[len_key].strip())

        enum_vals: list[str] = []
        if enum_key and row.get(enum_key, "").strip():
            enum_vals = [
                v.strip().strip("`'\"")
                for v in re.split(r"[,/|]", row[enum_key])
                if v.strip()
            ]

        required = _parse_bool_required(row[req_key], req_key) if req_key else None

        nodes.append(
            SemanticNode(
                "ContractField",
                fname,
                rel_path,
                row_num,
                {
                    "owner": owner,
                    "type": row.get(type_key, "") if type_key else "",
                    "required": required,
                    "max_length": max_len,
                    "enum": enum_vals,
                    "source": "markdown_table",
                },
            )
        )
