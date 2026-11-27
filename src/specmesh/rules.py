"""Deterministic cross-artifact rule engine (RULE-SEQ-01, DB-01, FSM-01, ERR-01, ASYNC-01)."""

from __future__ import annotations

import re

from specmesh.graph import SemanticArchitectureGraph
from specmesh.models import CoherenceFinding, Severity

DEFAULT_RULE_SEVERITIES: dict[str, Severity] = {
    "RULE-SEQ-01": Severity.ERROR,
    "RULE-DB-01": Severity.ERROR,
    "RULE-FSM-01": Severity.ERROR,
    "RULE-ERR-01": Severity.ERROR,
    "RULE-CONTRACT-01": Severity.ERROR,
    "RULE-ASYNC-01": Severity.WARNING,
    "RULE-ORPHAN-01": Severity.WARNING,
    "RULE-SEC-01": Severity.WARNING,
}


def evaluate_rules(
    graph: SemanticArchitectureGraph,
    severity_overrides: dict[str, str] | None = None,
) -> list[CoherenceFinding]:
    """Run all deterministic cross-artifact coherence rules on ``graph``."""
    severities = dict(DEFAULT_RULE_SEVERITIES)
    for rule_id, sev_str in (severity_overrides or {}).items():
        severities[rule_id] = Severity(sev_str.lower())

    findings: list[CoherenceFinding] = []
    if severities["RULE-SEQ-01"] != Severity.OFF:
        findings.extend(_rule_seq_01(graph, severities["RULE-SEQ-01"]))
    if severities["RULE-DB-01"] != Severity.OFF:
        findings.extend(_rule_db_01(graph, severities["RULE-DB-01"]))
    if severities["RULE-FSM-01"] != Severity.OFF:
        findings.extend(_rule_fsm_01(graph, severities["RULE-FSM-01"]))
    if severities["RULE-ERR-01"] != Severity.OFF:
        findings.extend(_rule_err_01(graph, severities["RULE-ERR-01"]))
    if severities["RULE-ASYNC-01"] != Severity.OFF:
        findings.extend(_rule_async_01(graph, severities["RULE-ASYNC-01"]))
    if severities["RULE-ORPHAN-01"] != Severity.OFF:
        findings.extend(_rule_orphan_01(graph, severities["RULE-ORPHAN-01"]))
    if severities["RULE-CONTRACT-01"] != Severity.OFF:
        findings.extend(_rule_contract_01(graph, severities["RULE-CONTRACT-01"]))
    if severities["RULE-SEC-01"] != Severity.OFF:
        findings.extend(_rule_sec_01(graph, severities["RULE-SEC-01"]))
    return findings



def _rule_seq_01(graph: SemanticArchitectureGraph, severity: Severity) -> list[CoherenceFinding]:
    """Sequence-to-Contract Reachability."""
    findings: list[CoherenceFinding] = []
    contract_endpoints = {
        n.name
        for n in graph.nodes_by_type("Endpoint")
        if n.metadata.get("source") in ("openapi", "markdown_ifa")
    }
    contract_rpcs = {
        n.name
        for n in graph.nodes_by_type("RpcMethod")
        if n.metadata.get("source") in ("protobuf", "markdown_ifa")
    }
    contract_fields = {n.name for n in graph.nodes_by_type("ContractField")}

    # Only enforce if at least one contract endpoint/RPC exists in the workspace
    if contract_endpoints:
        for ep in graph.nodes_by_type("Endpoint"):
            if ep.metadata.get("source") != "sequence_call":
                continue
            if ep.name not in contract_endpoints:
                findings.append(
                    CoherenceFinding(
                        rule_id="RULE-SEQ-01",
                        severity=severity,
                        message=f"Sequence diagram calls '{ep.name}', which is missing from API contracts.",
                        artifact_path=ep.artifact_path,
                        line=ep.line,
                        refinement_role="Backend",
                        refinement_question=(
                            f"Sequence flow `{ep.artifact_path}` (L{ep.line}) calls `{ep.name}`, "
                            "but it is not defined in OpenAPI or Markdown IFA. Should the contract be added or is the path outdated?"
                        ),
                    )
                )
            for field_name in ep.metadata.get("referenced_fields") or []:
                if contract_fields and field_name not in contract_fields:
                    findings.append(
                        CoherenceFinding(
                            rule_id="RULE-SEQ-01",
                            severity=severity,
                            message=(
                                f"Sequence diagram references payload field '{field_name}' for "
                                f"'{ep.name}', missing from contract fields."
                            ),
                            artifact_path=ep.artifact_path,
                            line=ep.line,
                            refinement_role="Backend",
                            refinement_question=(
                                f"Payload field `{field_name}` appears in `{ep.artifact_path}` (L{ep.line}) "
                                f"for `{ep.name}` but is absent from the API contract schema. Is it required?"
                            ),
                        )
                    )

    if contract_rpcs:
        for rpc in graph.nodes_by_type("RpcMethod"):
            if rpc.metadata.get("source") != "sequence_call":
                continue
            if rpc.name not in contract_rpcs:
                findings.append(
                    CoherenceFinding(
                        rule_id="RULE-SEQ-01",
                        severity=severity,
                        message=f"Sequence diagram calls gRPC '{rpc.name}', missing from .proto/IFA contracts.",
                        artifact_path=rpc.artifact_path,
                        line=rpc.line,
                        refinement_role="Backend",
                        refinement_question=(
                            f"gRPC method `{rpc.name}` in `{rpc.artifact_path}` (L{rpc.line}) "
                            "is missing from `.proto` / Markdown IFA. Should it be added?"
                        ),
                    )
                )

    return findings



def _rule_db_01(graph: SemanticArchitectureGraph, severity: Severity) -> list[CoherenceFinding]:
    """Contract-to-DDL Type & Constraint Alignment."""
    findings: list[CoherenceFinding] = []
    columns_by_name: dict[str, list] = {}
    for col in graph.nodes_by_type("Column"):
        columns_by_name.setdefault(col.name.lower(), []).append(col)

    if not columns_by_name:
        return findings


    for field in graph.nodes_by_type("ContractField"):
        fname = field.name.lower()
        if fname not in columns_by_name:
            continue
        for col in columns_by_name[fname]:
            # 1. Optional in contract vs NOT NULL (without default) in DB
            if (
                field.metadata.get("required") is False
                and col.metadata.get("not_null") is True
                and col.metadata.get("has_default") is False
            ):
                findings.append(
                    CoherenceFinding(
                        rule_id="RULE-DB-01",
                        severity=severity,
                        message=(
                            f"Field '{field.name}' is optional in contract ({field.artifact_path}:L{field.line}) "
                            f"but NOT NULL without DEFAULT in table '{col.metadata.get('table')}' ({col.artifact_path})."
                        ),
                        artifact_path=field.artifact_path,
                        line=field.line,
                        related_artifact=col.artifact_path,
                        refinement_role="Backend",
                        refinement_question=(
                            f"Field `{field.name}` is optional in `{field.artifact_path}` yet `NOT NULL` without a default "
                            f"in `{col.metadata.get('table')}` (`{col.artifact_path}`). Should the column be nullable, have a default, or be required in the API?"
                        ),
                    )
                )

            # 2. maxLength > VARCHAR(n)
            c_len = field.metadata.get("max_length")
            db_len = col.metadata.get("max_length")
            if isinstance(c_len, int) and isinstance(db_len, int) and c_len > db_len:
                findings.append(
                    CoherenceFinding(
                        rule_id="RULE-DB-01",
                        severity=severity,
                        message=(
                            f"Field '{field.name}' maxLength ({c_len}) exceeds DB column length ({db_len}) "
                            f"in table '{col.metadata.get('table')}'."
                        ),
                        artifact_path=field.artifact_path,
                        line=field.line,
                        related_artifact=col.artifact_path,
                        refinement_role="Backend",
                        refinement_question=(
                            f"Contract allows `{field.name}` up to {c_len} chars, but `{col.metadata.get('table')}.{col.name}` "
                            f"only allows {db_len}. Which limit is authoritative?"
                        ),
                    )
                )

            # 3. Contract enum values missing in SQL CHECK/ENUM
            c_enums = {str(v).upper() for v in (field.metadata.get("enum") or [])}
            db_enums = {str(v).upper() for v in (col.metadata.get("enum") or [])}
            if c_enums and db_enums:
                missing_in_db = sorted(c_enums - db_enums)
                if missing_in_db:
                    findings.append(
                        CoherenceFinding(
                            rule_id="RULE-DB-01",
                            severity=severity,
                            message=(
                                f"Field '{field.name}' enum values {missing_in_db} are missing from "
                                f"SQL constraint in '{col.metadata.get('table')}'."
                            ),
                            artifact_path=field.artifact_path,
                            line=field.line,
                            related_artifact=col.artifact_path,
                            refinement_role="Backend",
                            refinement_question=(
                                f"Enum values `{missing_in_db}` for `{field.name}` exist in `{field.artifact_path}` "
                                f"but are missing from `{col.metadata.get('table')}` DDL constraint. Should the DB migration add them?"
                            ),
                        )
                    )

    return findings



_TERMINAL_STATES = {
    "COMPLETED",
    "CANCELLED",
    "CANCELED",
    "FAILED",
    "REJECTED",
    "EXPIRED",
    "CLOSED",
    "DONE",
    "TERMINATED",
    "SUCCESS",
    "ARCHIVED",
    "ABORTED",
}
_INITIAL_STATES = {"NEW", "INIT", "INITIAL", "CREATED", "DRAFT", "START", "OPEN"}


def _rule_fsm_01(graph: SemanticArchitectureGraph, severity: Severity) -> list[CoherenceFinding]:
    """State-Machine & Transition Completeness (DB enum alignment + dead-end/unreachable states)."""
    findings: list[CoherenceFinding] = []
    states = graph.nodes_by_type("State")
    if not states:
        return findings


    # 1. Check if SQL status column has ENUM/CHECK values
    db_status_enums: set[str] = set()
    db_status_file = ""
    for col in graph.nodes_by_type("Column"):
        if "status" in col.name.lower() or "state" in col.name.lower():
            enums = {str(v).upper() for v in (col.metadata.get("enum") or [])}
            if enums:
                db_status_enums.update(enums)
                db_status_file = col.artifact_path

    if db_status_enums:
        seen_states: set[str] = set()
        for st in states:
            if st.name in seen_states:
                continue
            seen_states.add(st.name)
            if st.name not in db_status_enums:
                findings.append(
                    CoherenceFinding(
                        rule_id="RULE-FSM-01",
                        severity=severity,
                        message=(
                            f"State '{st.name}' in LLD ({st.artifact_path}:L{st.line}) is not allowed "
                            f"by DB status constraint in '{db_status_file}'."
                        ),
                        artifact_path=st.artifact_path,
                        line=st.line,
                        related_artifact=db_status_file,
                        refinement_role="PO",
                        refinement_question=(
                            f"LLD defines state `{st.name}` (`{st.artifact_path}` L{st.line}), "
                            f"but `{db_status_file}` only allows {sorted(db_status_enums)}. Is `{st.name}` a valid persisted state?"
                        ),
                    )
                )

    # 2. Dead-end & unreachable state detection on TRANSITIONS_TO edges
    transitions = graph.edges_by_type("TRANSITIONS_TO")
    if transitions:
        outgoing: dict[str, set[str]] = {}
        incoming: dict[str, set[str]] = {}
        state_loc: dict[str, tuple[str, int]] = {}
        explicit_initial: set[str] = set()
        explicit_terminal: set[str] = set()
        for st in states:
            state_loc.setdefault(st.name, (st.artifact_path, st.line))
            if st.metadata.get("initial"):
                explicit_initial.add(st.name)
            if st.metadata.get("terminal"):
                explicit_terminal.add(st.name)
        for edge in transitions:
            outgoing.setdefault(edge.source_name, set()).add(edge.target_name)
            incoming.setdefault(edge.target_name, set()).add(edge.source_name)

        all_state_names = set(state_loc.keys()) | set(outgoing.keys()) | set(incoming.keys())
        for s_name in sorted(all_state_names):
            art_path, line_num = state_loc.get(s_name, (transitions[0].artifact_path, transitions[0].line))
            if (
                s_name not in _TERMINAL_STATES
                and s_name not in explicit_terminal
                and not outgoing.get(s_name)
            ):
                findings.append(
                    CoherenceFinding(
                        rule_id="RULE-FSM-01",
                        severity=severity,
                        message=(
                            f"Non-terminal state '{s_name}' in {art_path}:L{line_num} is a dead-end "
                            "(no outgoing transition)."
                        ),
                        artifact_path=art_path,
                        line=line_num,
                        refinement_role="PO",
                        refinement_question=(
                            f"State `{s_name}` (`{art_path}` L{line_num}) has no outgoing transitions. "
                            "Which trigger or terminal state can it transition to?"
                        ),
                    )
                )
            if (
                s_name not in _INITIAL_STATES
                and s_name not in explicit_initial
                and not incoming.get(s_name)
            ):
                findings.append(
                    CoherenceFinding(
                        rule_id="RULE-FSM-01",
                        severity=severity,
                        message=(
                            f"State '{s_name}' in {art_path}:L{line_num} is unreachable "
                            "(no incoming transition)."
                        ),
                        artifact_path=art_path,
                        line=line_num,
                        refinement_role="PO",
                        refinement_question=(
                            f"State `{s_name}` (`{art_path}` L{line_num}) has no incoming transitions. "
                            "Is it an initial state or is a transition missing from the State Matrix?"
                        ),
                    )
                )

    return findings



def _rule_err_01(graph: SemanticArchitectureGraph, severity: Severity) -> list[CoherenceFinding]:
    """Error Branch Symmetry between .puml and API/LLD matrices."""
    findings: list[CoherenceFinding] = []
    puml_errors = [
        n for n in graph.nodes_by_type("ErrorCode") if n.metadata.get("source") == "sequence_flow"
    ]
    if not puml_errors:
        return findings


    documented_errors = {
        n.name.upper()
        for n in graph.nodes_by_type("ErrorCode")
        if n.metadata.get("source") != "sequence_flow"
    }
    if not documented_errors:
        return findings


    seen: set[tuple[str, str]] = set()
    for err in puml_errors:
        key = (err.name.upper(), err.artifact_path)
        if key in seen:
            continue
        seen.add(key)
        if err.name.upper() not in documented_errors:
            findings.append(
                CoherenceFinding(
                    rule_id="RULE-ERR-01",
                    severity=severity,
                    message=(
                        f"Error code '{err.name}' in sequence diagram ({err.artifact_path}:L{err.line}) "
                        "is missing from OpenAPI responses / LLD Error Matrix."
                    ),
                    artifact_path=err.artifact_path,
                    line=err.line,
                    refinement_role="QA",
                    refinement_question=(
                        f"Sequence diagram `{err.artifact_path}` (L{err.line}) returns error `{err.name}`, "
                        "but it is undocumented in the API responses and LLD Error Matrix. What is the exact HTTP/gRPC status and client handling?"
                    ),
                )
            )

    return findings



def _rule_async_01(graph: SemanticArchitectureGraph, severity: Severity) -> list[CoherenceFinding]:
    """Async & Idempotency Guard."""
    findings: list[CoherenceFinding] = []
    db_cols = {col.name.lower() for col in graph.nodes_by_type("Column")}
    contract_fields = {f.name.lower() for f in graph.nodes_by_type("ContractField")}
    has_idempotency_anywhere = any("idempotency" in c for c in (db_cols | contract_fields))

    for edge in graph.edges_by_type("MUTATES_TABLE"):
        if edge.metadata.get("async_flow") and not edge.metadata.get("has_idempotency") and not has_idempotency_anywhere:
            findings.append(
                CoherenceFinding(
                    rule_id="RULE-ASYNC-01",
                    severity=severity,
                    message=(
                        f"Async flow mutates table '{edge.target_name}' ({edge.artifact_path}:L{edge.line}) "
                        "without an idempotency_key in diagram, contracts, or DDL."
                    ),
                    artifact_path=edge.artifact_path,
                    line=edge.line,
                    refinement_role="Backend",
                    refinement_question=(
                        f"Async flow in `{edge.artifact_path}` (L{edge.line}) mutates `{edge.target_name}`. "
                        "How are duplicate Kafka/webhook deliveries prevented (e.g., `idempotency_key` unique constraint)?"
                    ),
                )
            )

    return findings

def _rule_orphan_01(graph: SemanticArchitectureGraph, severity: Severity) -> list[CoherenceFinding]:
    """Orphan / Unused Contract Detector: flags contract endpoints never called by any sequence flow."""
    findings: list[CoherenceFinding] = []
    seq_endpoints = {
        n.name
        for n in graph.nodes_by_type("Endpoint")
        if n.metadata.get("source") == "sequence_call"
    }
    if not seq_endpoints:
        return findings

    seen: set[str] = set()
    for ep in graph.nodes_by_type("Endpoint"):
        if ep.metadata.get("source") not in ("openapi", "markdown_ifa"):
            continue
        if ep.name in seen or ep.name in seq_endpoints:
            continue
        seen.add(ep.name)
        findings.append(
            CoherenceFinding(
                rule_id="RULE-ORPHAN-01",
                severity=severity,
                message=f"Contract endpoint '{ep.name}' ({ep.artifact_path}:L{ep.line}) is never called in any sequence diagram.",
                artifact_path=ep.artifact_path,
                line=ep.line,
                refinement_role="PO",
                refinement_question=(
                    f"Endpoint `{ep.name}` is defined in `{ep.artifact_path}` (L{ep.line}) "
                    "but never appears in any `.puml`/`.mmd` sequence flow. Is it deprecated or missing a flow diagram?"
                ),
            )
        )
    return findings


def _canonical_type(raw_type: str) -> str:
    t = raw_type.strip().lower()
    if t in ("str", "string", "text", "uuid"):
        return "string"
    if t in ("int", "int32", "int64", "integer", "uint32", "uint64", "sint32", "sint64"):
        return "integer"
    if t in ("float", "double", "number", "decimal"):
        return "number"
    if t in ("bool", "boolean"):
        return "boolean"
    return t


def _rule_contract_01(graph: SemanticArchitectureGraph, severity: Severity) -> list[CoherenceFinding]:
    """Contract-to-Contract Drift: detects field type conflicts between REST/IFA and Protobuf."""
    findings: list[CoherenceFinding] = []
    proto_fields: dict[str, list] = {}
    rest_fields: dict[str, list] = {}

    for f in graph.nodes_by_type("ContractField"):
        src = f.metadata.get("source")
        if src == "protobuf":
            proto_fields.setdefault(f.name.lower(), []).append(f)
        elif src in ("openapi_schema", "markdown_table"):
            rest_fields.setdefault(f.name.lower(), []).append(f)

    if not proto_fields or not rest_fields:
        return findings

    seen: set[tuple[str, str, str]] = set()
    for fname, p_list in proto_fields.items():
        if fname not in rest_fields:
            continue
        for pf in p_list:
            p_type = _canonical_type(pf.metadata.get("type", ""))
            if not p_type:
                continue
            for rf in rest_fields[fname]:
                r_type = _canonical_type(rf.metadata.get("type", ""))
                if not r_type or p_type == r_type:
                    continue
                if {p_type, r_type} == {"integer", "number"}:
                    continue
                key = (fname, rf.artifact_path, pf.artifact_path)
                if key in seen:
                    continue
                seen.add(key)
                findings.append(
                    CoherenceFinding(
                        rule_id="RULE-CONTRACT-01",
                        severity=severity,
                        message=(
                            f"Field '{pf.name}' type '{r_type}' in {rf.artifact_path}:L{rf.line} "
                            f"conflicts with Protobuf type '{p_type}' in {pf.artifact_path}:L{pf.line}."
                        ),
                        artifact_path=rf.artifact_path,
                        line=rf.line,
                        related_artifact=pf.artifact_path,
                        related_line=pf.line,
                        refinement_role="Backend",
                        refinement_question=(
                            f"Field `{pf.name}` is `{r_type}` in `{rf.artifact_path}` (L{rf.line}) "
                            f"but `{p_type}` in `{pf.artifact_path}` (L{pf.line}). Which contract type is authoritative?"
                        ),
                    )
                )
    return findings


_PII_SENSITIVE_NAMES = {
    "nik",
    "no_kk",
    "ktp",
    "password",
    "passwd",
    "pin",
    "otp",
    "otp_code",
    "token",
    "secret",
    "api_key",
}


def _rule_sec_01(graph: SemanticArchitectureGraph, severity: Severity) -> list[CoherenceFinding]:
    """PII & Security Hygiene Gate: flags sensitive PII/auth fields exposed in GET URLs or params."""
    findings: list[CoherenceFinding] = []
    seen: set[tuple[str, str, int]] = set()

    for ep in graph.nodes_by_type("Endpoint"):
        if not ep.name.startswith("GET "):
            continue
        lower_ep = ep.name.lower()
        ref_fields = {f.lower() for f in (ep.metadata.get("referenced_fields") or [])}
        for pii in sorted(_PII_SENSITIVE_NAMES):
            if pii in ref_fields or re.search(rf"(?<![a-z0-9]){re.escape(pii)}(?![a-z0-9])", lower_ep):
                key = (pii, ep.artifact_path, ep.line)
                if key in seen:
                    continue
                seen.add(key)
                findings.append(
                    CoherenceFinding(
                        rule_id="RULE-SEC-01",
                        severity=severity,
                        message=(
                            f"Sensitive PII/auth field '{pii}' exposed in GET endpoint '{ep.name}' "
                            f"({ep.artifact_path}:L{ep.line}); risk of URL/access-log leakage."
                        ),
                        artifact_path=ep.artifact_path,
                        line=ep.line,
                        refinement_role="Backend",
                        refinement_question=(
                            f"Endpoint `{ep.name}` (`{ep.artifact_path}` L{ep.line}) exposes `{pii}` via GET. "
                            "Should this be moved to a POST body or tokenized/masked?"
                        ),
                    )
                )

    for field in graph.nodes_by_type("ContractField"):
        owner = str(field.metadata.get("owner", ""))
        if owner.startswith("GET ") and field.name.lower() in _PII_SENSITIVE_NAMES:
            key = (field.name.lower(), field.artifact_path, field.line)
            if key in seen:
                continue
            seen.add(key)
            findings.append(
                CoherenceFinding(
                    rule_id="RULE-SEC-01",
                    severity=severity,
                    message=(
                        f"Sensitive PII/auth parameter '{field.name}' defined under GET contract "
                        f"'{owner}' ({field.artifact_path}:L{field.line})."
                    ),
                    artifact_path=field.artifact_path,
                    line=field.line,
                    refinement_role="Backend",
                    refinement_question=(
                        f"Sensitive field `{field.name}` is under `{owner}` (`{field.artifact_path}` L{field.line}). "
                        "Should it be moved to POST body to avoid URL/log exposure?"
                    ),
                )
            )

    return findings
