"""Parsers for OpenAPI, AsyncAPI, and Protobuf (.proto) contracts."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from specmesh.models import SemanticEdge, SemanticNode

_PROTO_SERVICE_RE = re.compile(r"^\s*service\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{")
_PROTO_RPC_RE = re.compile(r"^\s*rpc\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_PROTO_MSG_RE = re.compile(r"^\s*message\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{")
_PROTO_FIELD_RE = re.compile(
    r"^\s*(?:repeated\s+|optional\s+)?([A-Za-z0-9_.]+)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\d+"
)
_PROTO_ENUM_RE = re.compile(r"^\s*enum\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{")
_PROTO_ENUM_VAL_RE = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*\d+\s*;")


def parse_openapi_or_asyncapi(
    path: Path, rel_path: str
) -> tuple[list[SemanticNode], list[SemanticEdge]]:
    """Extract Endpoint, EventTopic, ContractField, and ErrorCode nodes from OpenAPI/AsyncAPI."""
    nodes: list[SemanticNode] = []
    edges: list[SemanticEdge] = []
    raw_text = path.read_text(encoding="utf-8", errors="replace")
    data: Any = (
        json.loads(raw_text) if path.suffix == ".json" else yaml.safe_load(raw_text)
    )
    if not isinstance(data, dict):
        return nodes, edges

    # OpenAPI paths
    paths = data.get("paths") or {}
    if isinstance(paths, dict):
        for route, methods in paths.items():
            if not isinstance(methods, dict):
                continue
            for method, spec in methods.items():
                if method.lower() not in {"get", "post", "put", "patch", "delete", "head", "options"}:
                    continue
                ep_name = f"{method.upper()} {route}"
                nodes.append(
                    SemanticNode("Endpoint", ep_name, rel_path, 1, {"source": "openapi"})
                )
                if not isinstance(spec, dict):
                    continue
                for status_code in (spec.get("responses") or {}):
                    s = str(status_code)
                    if s.startswith(("4", "5")):
                        nodes.append(
                            SemanticNode("ErrorCode", s, rel_path, 1, {"owner": ep_name})
                        )
                        edges.append(SemanticEdge("RETURNS_ERROR", ep_name, s, rel_path, 1))

                # Inline requestBody properties
                req_schema = (
                    spec.get("requestBody", {})
                    .get("content", {})
                    .get("application/json", {})
                    .get("schema", {})
                )
                _extract_json_schema_fields(req_schema, ep_name, rel_path, nodes)

    # Components schemas
    schemas = (data.get("components") or {}).get("schemas") or {}
    if isinstance(schemas, dict):
        for schema_name, schema_def in schemas.items():
            if isinstance(schema_def, dict):
                _extract_json_schema_fields(schema_def, schema_name, rel_path, nodes)

    # AsyncAPI channels
    channels = data.get("channels") or {}
    if isinstance(channels, dict):
        for ch_name in channels:
            nodes.append(SemanticNode("EventTopic", str(ch_name), rel_path, 1, {"source": "asyncapi"}))

    return nodes, edges


def _extract_json_schema_fields(
    schema: dict[str, Any], owner: str, rel_path: str, nodes: list[SemanticNode]
) -> None:
    required_set = set(schema.get("required") or [])
    props = schema.get("properties") or {}
    if not isinstance(props, dict):
        return
    for fname, fdef in props.items():
        if not isinstance(fdef, dict):
            continue
        nodes.append(
            SemanticNode(
                "ContractField",
                fname,
                rel_path,
                1,
                {
                    "owner": owner,
                    "type": fdef.get("type", ""),
                    "required": fname in required_set,
                    "max_length": fdef.get("maxLength"),
                    "enum": [str(v) for v in (fdef.get("enum") or [])],
                    "source": "openapi_schema",
                },
            )
        )


def parse_protobuf(path: Path, rel_path: str) -> tuple[list[SemanticNode], list[SemanticEdge]]:
    """Extract RpcMethod and EnumValue nodes from a .proto file."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return parse_protobuf_lines(lines, rel_path, start_line=1)


def parse_protobuf_lines(
    lines: list[str], rel_path: str, start_line: int = 1
) -> tuple[list[SemanticNode], list[SemanticEdge]]:
    """Extract RpcMethod and EnumValue nodes from Protobuf definition lines."""
    nodes: list[SemanticNode] = []
    edges: list[SemanticEdge] = []
    block_stack: list[tuple[str, str]] = []

    for line_num, raw_line in enumerate(lines, start=start_line):
        line = raw_line.split("//", 1)[0].strip()
        if not line:
            continue

        if svc_m := _PROTO_SERVICE_RE.match(line):
            block_stack.append(("service", svc_m.group(1)))
            continue
        if msg_m := _PROTO_MSG_RE.match(line):
            block_stack.append(("message", msg_m.group(1)))
            continue
        if enum_m := _PROTO_ENUM_RE.match(line):
            block_stack.append(("enum", enum_m.group(1)))
            continue
        if line.endswith("{"):
            block_stack.append(("other", ""))
            continue
        if line == "}":
            if block_stack:
                block_stack.pop()
            continue

        top_kind, top_name = block_stack[-1] if block_stack else ("", "")
        if top_kind == "service" and (rpc_m := _PROTO_RPC_RE.match(line)):
            rpc_name = f"{top_name}.{rpc_m.group(1)}"
            nodes.append(
                SemanticNode("RpcMethod", rpc_name, rel_path, line_num, {"source": "protobuf"})
            )
        elif top_kind == "message" and (fld_m := _PROTO_FIELD_RE.match(line)):
            nodes.append(
                SemanticNode(
                    "ContractField",
                    fld_m.group(2),
                    rel_path,
                    line_num,
                    {
                        "owner": top_name,
                        "type": fld_m.group(1),
                        "source": "protobuf",
                    },
                )
            )
        elif top_kind == "enum" and (val_m := _PROTO_ENUM_VAL_RE.match(line)):
            val = val_m.group(1)
            if not val.endswith("_UNSPECIFIED"):
                nodes.append(
                    SemanticNode(
                        "EnumValue",
                        val,
                        rel_path,
                        line_num,
                        {"enum_name": top_name, "source": "protobuf"},
                    )
                )

    return nodes, edges
