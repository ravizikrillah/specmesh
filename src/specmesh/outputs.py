"""Output formatters: Terminal summary, SARIF 2.1.0, and Refinement Gap Questionnaire."""

from __future__ import annotations

import json
from typing import Any

from specmesh.models import CheckReport, Severity


def format_terminal(report: CheckReport) -> str:
    """Format concise human/agent terminal summary."""
    status = "PASS" if report.passed else "FAIL"
    lines = [
        f"[{status}] SpecMesh scanned {report.artifacts_scanned} artifact(s), "
        f"extracted {report.nodes_extracted} semantic node(s): "
        f"{report.error_count} error(s), {report.warning_count} warning(s)."
    ]
    for idx, f in enumerate(report.findings, start=1):
        lines.append(
            f"{idx}. [{f.severity.value.upper()}][{f.rule_id}] {f.artifact_path}:{f.line} — {f.message}"
        )
    return "\n".join(lines)


def format_sarif(report: CheckReport) -> dict[str, Any]:
    """Generate SARIF 2.1.0 payload for GitHub/GitLab PR annotations."""
    results = []
    for f in report.findings:
        level = "error" if f.severity == Severity.ERROR else "warning"
        results.append(
            {
                "ruleId": f.rule_id,
                "level": level,
                "message": {"text": f.message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": f.artifact_path},
                            "region": {"startLine": max(1, f.line)},
                        }
                    }
                ],
            }
        )

    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "SpecMesh",
                        "version": "0.1.0",
                        "informationUri": "https://github.com/ravizikrillah/specmesh",
                    }
                },
                "results": results,
            }
        ],
    }


def format_questionnaire_markdown(report: CheckReport) -> str:
    """Generate a stakeholder-grouped Refinement Gap Questionnaire in Markdown."""
    if not report.questions:
        return "# Refinement Gap Questionnaire\n\nNo cross-artifact gaps detected. Ready for Refinement!\n"

    grouped: dict[str, list[str]] = {}
    for q in report.questions:
        grouped.setdefault(q.role, []).append(
            f"- **[{q.rule_id}]** (`{q.artifact_path}:{q.line}`) {q.question}"
        )

    lines = [
        "# Refinement Gap Questionnaire",
        "",
        f"Generated deterministically by **SpecMesh** ({report.error_count} error(s), {report.warning_count} warning(s)).",
        "",
    ]
    for role in ("PO", "Backend", "Frontend", "QA"):
        items = grouped.get(role, [])
        if not items:
            continue
        lines.append(f"## For {role}")
        lines.extend(items)
        lines.append("")

    return "\n".join(lines)


def sarif_json(report: CheckReport) -> str:
    return json.dumps(format_sarif(report), indent=2)
