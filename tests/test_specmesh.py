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
    assert rule_ids == {"RULE-SEQ-01", "RULE-DB-01", "RULE-FSM-01", "RULE-ERR-01", "RULE-ASYNC-01"}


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
