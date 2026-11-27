"""SQL DDL parser using sqlglot for multi-dialect schema extraction."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp

from specmesh.models import SemanticEdge, SemanticNode


def parse_sql_ddl(path: Path, rel_path: str) -> tuple[list[SemanticNode], list[SemanticEdge]]:
    """Extract Table and Column nodes (types, NOT NULL, length, ENUM/CHECK) using sqlglot."""
    sql_text = path.read_text(encoding="utf-8", errors="replace")
    return parse_sql_text(sql_text, rel_path)


def parse_sql_text(sql_text: str, rel_path: str) -> tuple[list[SemanticNode], list[SemanticEdge]]:
    """Extract Table and Column nodes from raw SQL DDL text using sqlglot."""
    nodes: list[SemanticNode] = []
    edges: list[SemanticEdge] = []

    try:
        statements = sqlglot.parse(sql_text)
    except Exception:
        return nodes, edges

    for stmt in statements:
        if isinstance(stmt, exp.Alter):
            _parse_alter_table(stmt, rel_path, nodes)
            continue
        if not isinstance(stmt, exp.Create):
            continue
        schema_exp = stmt.this
        if not isinstance(schema_exp, exp.Schema):
            continue
        table_exp = schema_exp.this
        table_name = table_exp.name.lower() if hasattr(table_exp, "name") else str(table_exp).lower()
        nodes.append(SemanticNode("Table", table_name, rel_path, 1))

        table_checks: dict[str, list[str]] = {}
        for expr in schema_exp.expressions:
            if isinstance(expr, exp.Check):
                _extract_check_enums(expr, table_checks)

        for expr in schema_exp.expressions:
            if isinstance(expr, exp.ColumnDef):
                _append_column_def(expr, table_name, rel_path, table_checks, nodes)

    return nodes, edges


def _append_column_def(
    expr: exp.ColumnDef,
    table_name: str,
    rel_path: str,
    table_checks: dict[str, list[str]],
    nodes: list[SemanticNode],
) -> None:
    col_name = expr.name.lower()
    kind = expr.args.get("kind")
    data_type = kind.sql() if kind else ""
    max_len = _extract_type_length(kind)
    not_null = any(isinstance(c.kind, exp.NotNullColumnConstraint) for c in expr.constraints)
    has_default = any(isinstance(c.kind, exp.DefaultColumnConstraint) for c in expr.constraints)
    is_unique = any(
        isinstance(c.kind, (exp.UniqueColumnConstraint, exp.PrimaryKeyColumnConstraint))
        for c in expr.constraints
    )
    enum_vals = list(table_checks.get(col_name, []))
    for c in expr.constraints:
        if isinstance(c.kind, exp.CheckColumnConstraint):
            _extract_check_enums(c.kind, table_checks, forced_col=col_name)
            enum_vals = list(table_checks.get(col_name, enum_vals))

    nodes.append(
        SemanticNode(
            "Column",
            col_name,
            rel_path,
            1,
            {
                "table": table_name,
                "type": data_type,
                "max_length": max_len,
                "not_null": not_null,
                "has_default": has_default,
                "unique": is_unique,
                "enum": enum_vals,
            },
        )
    )


def _parse_alter_table(stmt: exp.Alter, rel_path: str, nodes: list[SemanticNode]) -> None:
    """Extract added columns and CHECK constraints from ALTER TABLE statements."""
    table_exp = stmt.this
    table_name = table_exp.name.lower() if hasattr(table_exp, "name") else str(table_exp).lower()
    table_checks: dict[str, list[str]] = {}

    for action in stmt.args.get("actions") or []:
        if isinstance(action, exp.ColumnDef):
            _append_column_def(action, table_name, rel_path, table_checks, nodes)
        elif isinstance(action, exp.AddConstraint):
            _extract_check_enums(action, table_checks)
            for col_name, enums in table_checks.items():
                nodes.append(
                    SemanticNode(
                        "Column",
                        col_name,
                        rel_path,
                        1,
                        {"table": table_name, "enum": enums},
                    )
                )


def _extract_type_length(kind: Any) -> int | None:
    if not isinstance(kind, exp.DataType):
        return None
    for param in kind.expressions:
        inner = getattr(param, "this", None)
        if isinstance(inner, exp.Literal) and str(inner.this).isdigit():
            return int(str(inner.this))
    return None


def _extract_check_enums(
    node: Any, out: dict[str, list[str]], forced_col: str | None = None
) -> None:
    for in_exp in node.find_all(exp.In):
        col = forced_col or (in_exp.this.name.lower() if hasattr(in_exp.this, "name") else "")
        if not col:
            continue
        vals = [
            str(item.this)
            for item in (in_exp.expressions or [])
            if isinstance(item, exp.Literal)
        ]
        if vals:
            out.setdefault(col, []).extend(vals)
