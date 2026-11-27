"""Unit and integration tests for SpecMesh across Markdown IFA/LLD, OpenAPI/Proto, .puml, and SQL DDL."""

from __future__ import annotations

import json
from pathlib import Path

from specmesh.cli import main as cli_main
from specmesh.engine import SpecMesh


def test_markdown_ifa_lld_puml_sql_catches_all_five_rules(tmp_path: Path) -> None:
    (tmp_path / "flows").mkdir()
    (tmp_path / "contracts").mkdir()
    (tmp_path / "db").mkdir()
    (tmp_path / "docs").mkdir()

    # 1. Sequence diagram calling undocumented endpoint, returning ES12, and async DB mutation without idempotency
    (tmp_path / "flows" / "cancel.puml").write_text(
        "@startuml\n"
        "OrderSvc -> PaymentSvc : POST /v1/refunds\n"
        "OrderSvc -> Kafka : publish order.cancelled\n"
        "Kafka -> OrderSvc : UPDATE orders SET status='PENDING_CANCEL'\n"
        "alt failure\n"
        "  PaymentSvc --> OrderSvc : return ES12\n"
        "end\n"
        "@enduml\n",
        encoding="utf-8",
    )

    # 2. Markdown IFA contract (no OpenAPI!) with different endpoint & mismatched field constraints
    (tmp_path / "contracts" / "ifa-order.md").write_text(
        "# Order IFA\n\n"
        "## POST /v1/orders/cancel\n\n"
        "| Parameter | Type | Mandatory | MaxLength | Allowed Values |\n"
        "| :--- | :--- | :--- | :--- | :--- |\n"
        "| reason | string | No | 120 | |\n"
        "| status | string | Yes | 32 | NEW, PENDING_CANCEL, CANCELLED |\n",
        encoding="utf-8",
    )

    # 3. SQL DDL with NOT NULL (no default), shorter VARCHAR(50), and missing PENDING_CANCEL enum
    (tmp_path / "db" / "orders.sql").write_text(
        "CREATE TABLE orders (\n"
        "  id VARCHAR(36) PRIMARY KEY,\n"
        "  reason VARCHAR(50) NOT NULL,\n"
        "  status VARCHAR(32) NOT NULL CHECK (status IN ('NEW', 'CANCELLED'))\n"
        ");\n",
        encoding="utf-8",
    )

    # 4. LLD Markdown with State Matrix & Error Matrix (missing ES12)
    (tmp_path / "docs" / "lld.md").write_text(
        "# Order LLD\n\n"
        "## State Transition Matrix\n"
        "| Current State | Trigger | Next State |\n"
        "| :--- | :--- | :--- |\n"
        "| NEW | cancel_request | PENDING_CANCEL |\n\n"
        "## Error Matrix\n"
        "| Error Code | HTTP Status | Description |\n"
        "| :--- | :--- | :--- |\n"
        "| ES01 | 400 | Invalid payload |\n",
        encoding="utf-8",
    )

    report = SpecMesh(tmp_path).check()
    assert not report.passed
    rule_ids = {f.rule_id for f in report.findings}
    assert rule_ids == {
        "RULE-SEQ-01",
        "RULE-DB-01",
        "RULE-FSM-01",
        "RULE-ERR-01",
        "RULE-ASYNC-01",
        "RULE-ORPHAN-01",
    }


def test_openapi_protobuf_puml_sql_clean_pass_and_cli_outputs(tmp_path: Path) -> None:
    (tmp_path / "flows").mkdir()
    (tmp_path / "contracts").mkdir()
    (tmp_path / "db").mkdir()
    (tmp_path / "docs").mkdir()

    (tmp_path / "flows" / "pay.puml").write_text(
        "@startuml\n"
        "ApiGw -> PaySvc : POST /v1/payments\n"
        "ApiGw -> LedgerSvc : LedgerService.PostEntry\n"
        "PaySvc --> ApiGw : return GeneratePDFResponse.PdfContent / K.TEL5765\n"
        "alt invalid\n"
        "  PaySvc --> ApiGw : return 400\n"
        "end\n"
        "@enduml\n",
        encoding="utf-8",
    )
    (tmp_path / "contracts" / "payments.yaml").write_text(
        "openapi: 3.0.3\n"
        "paths:\n"
        "  /v1/payments:\n"
        "    post:\n"
        "      requestBody:\n"
        "        content:\n"
        "          application/json:\n"
        "            schema:\n"
        "              type: object\n"
        "              required: [idempotency_key]\n"
        "              properties:\n"
        "                idempotency_key:\n"
        "                  type: string\n"
        "                  maxLength: 64\n"
        "      responses:\n"
        "        '200': {description: OK}\n"
        "        '400': {description: Bad Request}\n",
        encoding="utf-8",
    )
    (tmp_path / "contracts" / "ledger.proto").write_text(
        "syntax = \"proto3\";\n"
        "service LedgerService {\n"
        "  rpc PostEntry (EntryReq) returns (EntryResp);\n"
        "}\n",
        encoding="utf-8",
    )
    (tmp_path / "db" / "payments.sql").write_text(
        "CREATE TABLE payments (\n"
        "  idempotency_key VARCHAR(64) NOT NULL UNIQUE\n"
        ");\n",
        encoding="utf-8",
    )

    assert cli_main(["init", "--repo", str(tmp_path)]) == 0
    report_json = tmp_path / ".specmesh" / "report.json"
    sarif_out = tmp_path / ".specmesh" / "specmesh.sarif"
    q_out = tmp_path / ".specmesh" / "refinement.md"

    exit_code = cli_main(
        [
            "check",
            "--repo",
            str(tmp_path),
            "--json-out",
            str(report_json),
            "--sarif-out",
            str(sarif_out),
            "--questionnaire-out",
            str(q_out),
        ]
    )
    assert exit_code == 0
    assert json.loads(report_json.read_text(encoding="utf-8"))["passed"] is True
    assert json.loads(sarif_out.read_text(encoding="utf-8"))["version"] == "2.1.0"
    assert "Ready for Refinement" in q_out.read_text(encoding="utf-8")

    # Verify short flags (-c, -q) and subcommand aliases (c, q)
    assert cli_main(["c", "--repo", str(tmp_path)]) == 0
    assert cli_main(["q", "--repo", str(tmp_path)]) == 0
    assert cli_main(["-c", "--repo", str(tmp_path)]) == 0
    assert cli_main(["-q", "--repo", str(tmp_path)]) == 0


def test_init_updates_gitignore_idempotently(tmp_path: Path) -> None:
    gitignore = tmp_path / ".gitignore"
    gitignore.write_text("node_modules/\n", encoding="utf-8")

    assert cli_main(["init", "--repo", str(tmp_path)]) == 0
    assert cli_main(["init", "--repo", str(tmp_path)]) == 0
    lines = gitignore.read_text(encoding="utf-8").splitlines()
    assert lines.count(".specmesh/") == 1


def test_mermaid_file_and_embedded_markdown_sequence(tmp_path: Path) -> None:
    (tmp_path / "flows").mkdir()
    (tmp_path / "contracts").mkdir()
    (tmp_path / "docs").mkdir()

    (tmp_path / "flows" / "checkout.mmd").write_text(
        "sequenceDiagram\n"
        "  participant Web\n"
        "  Web->>+OrderSvc: POST /v1/checkout\n"
        "  alt invalid\n"
        "    OrderSvc-->>-Web: return ES99\n"
        "  end\n",
        encoding="utf-8",
    )
    (tmp_path / "contracts" / "ifa.md").write_text(
        "## POST /v1/orders\n", encoding="utf-8"
    )
    (tmp_path / "docs" / "lld.md").write_text(
        "## Error Matrix\n"
        "| Error Code | HTTP Status |\n"
        "| :--- | :--- |\n"
        "| ES01 | 400 |\n\n"
        "```mermaid\n"
        "sequenceDiagram\n"
        "  Kafka->>OrderSvc: UPDATE orders SET status='PAID'\n"
        "```\n",
        encoding="utf-8",
    )

    report = SpecMesh(tmp_path).check()
    assert not report.passed
    rule_ids = {f.rule_id for f in report.findings}
    assert {"RULE-SEQ-01", "RULE-ERR-01", "RULE-ASYNC-01"}.issubset(rule_ids)


def test_alter_table_fsm_dead_end_and_scope_filter(tmp_path: Path) -> None:
    (tmp_path / "contracts").mkdir()
    (tmp_path / "db").mkdir()
    (tmp_path / "docs").mkdir()

    (tmp_path / "contracts" / "ifa.md").write_text(
        "| Parameter | Type | Mandatory | MaxLength |\n"
        "| :--- | :--- | :--- | :--- |\n"
        "| note | string | No | 120 |\n",
        encoding="utf-8",
    )
    (tmp_path / "db" / "002_alter.sql").write_text(
        "ALTER TABLE orders ADD COLUMN note VARCHAR(50) NOT NULL;\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "lld.md").write_text(
        "## State Transition Matrix\n"
        "| Current State | Trigger | Next State |\n"
        "| :--- | :--- | :--- |\n"
        "| NEW | submit | PENDING_REVIEW |\n"
        "| ORPHAN_STATE | expire | CANCELLED |\n",
        encoding="utf-8",
    )

    report = SpecMesh(tmp_path).check()
    assert not report.passed
    msgs = "\n".join(f.message for f in report.findings)
    assert "maxLength (120) exceeds DB column length (50)" in msgs
    assert "dead-end" in msgs  # PENDING_REVIEW
    assert "unreachable" in msgs  # ORPHAN_STATE

    # Scope filter to docs/ should only surface docs/ findings
    scoped = SpecMesh(tmp_path).check(scope_prefixes=["docs/"])
    assert all(f.artifact_path.startswith("docs/") or f.related_artifact.startswith("docs/") for f in scoped.findings)
    assert any(f.rule_id == "RULE-FSM-01" for f in scoped.findings)


def test_embedded_protobuf_sql_in_markdown_and_watch_mode(tmp_path: Path, capsys) -> None:
    (tmp_path / "flows").mkdir()
    (tmp_path / "contracts").mkdir()

    (tmp_path / "flows" / "auth.puml").write_text(
        "@startuml\nApiGw -> AuthService : AuthService.VerifyOtp\n@enduml\n",
        encoding="utf-8",
    )
    (tmp_path / "contracts" / "auth-ifa.md").write_text(
        "# Auth IFA\n\n"
        "```protobuf\n"
        "service AuthService {\n"
        "  rpc VerifyOtp (OtpReq) returns (OtpResp);\n"
        "}\n"
        "```\n\n"
        "| Parameter | Type | Mandatory | MaxLength |\n"
        "| :--- | :--- | :--- | :--- |\n"
        "| otp_code | string | No | 10 |\n\n"
        "```sql\n"
        "CREATE TABLE otp_logs (otp_code VARCHAR(6) NOT NULL);\n"
        "```\n",
        encoding="utf-8",
    )

    report = SpecMesh(tmp_path).check()
    assert not report.passed
    assert any("maxLength (10) exceeds DB column length (6)" in f.message for f in report.findings)
    # Verify AuthService.VerifyOtp from embedded protobuf block satisfied RULE-SEQ-01
    assert not any(f.rule_id == "RULE-SEQ-01" for f in report.findings)

    # Verify watch mode runs cleanly with max_iterations=1
    assert cli_main(["watch", "--repo", str(tmp_path), "--interval", "0.01", "--max-iterations", "1"]) == 0
    assert "SpecMesh scanned" in capsys.readouterr().out

    # Verify graph export (HTML & Mermaid)
    html_out = tmp_path / ".specmesh" / "graph.html"
    mmd_out = tmp_path / ".specmesh" / "graph.mmd"
    assert cli_main(["graph", "--repo", str(tmp_path), "--out", str(html_out)]) == 0
    assert "SpecMesh" in html_out.read_text(encoding="utf-8")
    assert "AuthService.VerifyOtp" in html_out.read_text(encoding="utf-8")

    assert cli_main(["g", "--repo", str(tmp_path), "--format", "mermaid", "--out", str(mmd_out)]) == 0
    assert "flowchart LR" in mmd_out.read_text(encoding="utf-8")


def test_mysql_dialect_orphan_rule_and_visual_fsm_html(tmp_path: Path) -> None:
    (tmp_path / "flows").mkdir()
    (tmp_path / "contracts").mkdir()
    (tmp_path / "db").mkdir()

    (tmp_path / "flows" / "order.puml").write_text(
        "@startuml\nWeb -> OrderSvc : POST /v1/orders\n@enduml\n", encoding="utf-8"
    )
    (tmp_path / "contracts" / "ifa.md").write_text(
        "## POST /v1/orders\n\n## DELETE /v1/orders/legacy\n", encoding="utf-8"
    )
    (tmp_path / "db" / "001.sql").write_text(
        "ALTER TABLE customers ADD COLUMN billing_cycle VARCHAR(10) NULL DEFAULT NULL AFTER crm_email;\n",
        encoding="utf-8",
    )

    report = SpecMesh(tmp_path).check()
    assert report.passed  # RULE-ORPHAN-01 is WARNING
    assert any(f.rule_id == "RULE-ORPHAN-01" and "DELETE /v1/orders/legacy" in f.message for f in report.findings)

    # Can silence RULE-ORPHAN-01 via severity_overrides
    from specmesh.engine import SpecMeshConfig

    silent = SpecMesh(tmp_path, SpecMeshConfig(severity_overrides={"RULE-ORPHAN-01": "off"})).check()
    assert not any(f.rule_id == "RULE-ORPHAN-01" for f in silent.findings)

    html_out = tmp_path / ".specmesh" / "graph.html"
    assert cli_main(["graph", "--repo", str(tmp_path), "--out", str(html_out)]) == 0
    html = html_out.read_text(encoding="utf-8")
    assert "Visual Topology" in html and "FSM View" in html


def test_mermaid_statediagram_v2_populates_fsm_graph(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "lifecycle.md").write_text(
        "```mermaid\n"
        "stateDiagram-v2\n"
        "  [*] --> NEW\n"
        "  NEW --> PAID : pay\n"
        "  PAID --> COMPLETED : done\n"
        "  COMPLETED --> [*]\n"
        "```\n",
        encoding="utf-8",
    )
    report = SpecMesh(tmp_path).check()
    assert report.passed
    html_out = tmp_path / ".specmesh" / "graph.html"
    assert cli_main(["graph", "--repo", str(tmp_path), "--out", str(html_out)]) == 0
    html = html_out.read_text(encoding="utf-8")
    assert '"TRANSITIONS_TO"' in html and '"COMPLETED"' in html


def test_contract_to_contract_drift_and_pii_security_rule(tmp_path: Path) -> None:
    (tmp_path / "contracts").mkdir()
    (tmp_path / "flows").mkdir()

    (tmp_path / "flows" / "verify.puml").write_text(
        "@startuml\nWeb -> AuthSvc : GET /v1/users/verify?nik=123\n@enduml\n",
        encoding="utf-8",
    )
    (tmp_path / "contracts" / "auth.md").write_text(
        "## GET /v1/users/verify\n\n"
        "| Parameter | Type | Mandatory |\n"
        "| :--- | :--- | :--- |\n"
        "| retry_count | string | Yes |\n"
        "| otp_code | string | Yes |\n",
        encoding="utf-8",
    )
    (tmp_path / "contracts" / "auth.proto").write_text(
        "syntax = \"proto3\";\n"
        "message VerifyRequest {\n"
        "  int32 retry_count = 1;\n"
        "}\n",
        encoding="utf-8",
    )

    report = SpecMesh(tmp_path).check()
    assert not report.passed
    rule_ids = {f.rule_id for f in report.findings}
    assert "RULE-CONTRACT-01" in rule_ids
    assert "RULE-SEC-01" in rule_ids


def test_bugfixes_pii_word_boundary_nested_proto_nested_alt_and_cli_scope(tmp_path: Path) -> None:
    (tmp_path / "flows").mkdir()
    (tmp_path / "contracts").mkdir()
    (tmp_path / "docs").mkdir()

    # 1. /v1/shipping contains "pin" as substring -> MUST NOT trigger RULE-SEC-01
    # 2. Nested opt inside alt failure -> outer failure branch must still catch ES77
    (tmp_path / "flows" / "ship.puml").write_text(
        "@startuml\n"
        "Web -> ShipSvc : GET /v1/shipping/rates\n"
        "alt failure\n"
        "  opt log\n"
        "    ShipSvc -> Log : write\n"
        "  end\n"
        "  ShipSvc --> Web : ES77\n"
        "end\n"
        "@enduml\n",
        encoding="utf-8",
    )
    (tmp_path / "contracts" / "ship.md").write_text(
        "## GET /v1/shipping/rates\n\n"
        "| Parameter | Type | Mandatory |\n"
        "| :--- | :--- | :--- |\n"
        "| weight | string | Yes |\n",
        encoding="utf-8",
    )
    # Nested message inside Outer should not clear Outer's message context
    (tmp_path / "contracts" / "ship.proto").write_text(
        "syntax = \"proto3\";\n"
        "message Outer {\n"
        "  message Inner {\n"
        "    string inner_id = 1;\n"
        "  }\n"
        "  int32 weight = 2;\n"
        "}\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "lld.md").write_text(
        "## Error Matrix\n| Error Code | HTTP |\n| :--- | :--- |\n| ES01 | 400 |\n",
        encoding="utf-8",
    )

    report = SpecMesh(tmp_path).check()
    rule_ids = {f.rule_id for f in report.findings}
    assert "RULE-SEC-01" not in rule_ids  # "pin" in "shipping" must not false-trigger
    assert "RULE-ERR-01" in rule_ids      # ES77 after nested opt..end must still be caught
    assert "RULE-CONTRACT-01" in rule_ids # weight string vs int32 after nested Inner{}

    # Top-level -c with --scope works
    assert cli_main(["-c", "--repo", str(tmp_path), "--scope", "docs/"]) == 0


def test_embedded_plantuml_block_inside_markdown(tmp_path: Path) -> None:
    (tmp_path / "contracts").mkdir()
    (tmp_path / "docs").mkdir()

    (tmp_path / "contracts" / "ifa.md").write_text("## POST /v1/orders\n", encoding="utf-8")
    (tmp_path / "docs" / "fsd.md").write_text(
        "# Feature Spec\n\n"
        "```plantuml\n"
        "@startuml\n"
        "Web -> OrderSvc : POST /v1/missing-from-embedded-puml\n"
        "@enduml\n"
        "```\n",
        encoding="utf-8",
    )

    report = SpecMesh(tmp_path).check()
    assert not report.passed
    assert any(
        f.rule_id == "RULE-SEQ-01" and "POST /v1/missing-from-embedded-puml" in f.message
        for f in report.findings
    )
