---
name: specmesh
description: Use SpecMesh to deterministically check cross-artifact consistency across PlantUML sequence diagrams (.puml), Markdown IFA/LLD specs (.md), OpenAPI/Protobuf contracts, and SQL DDL (.sql), and generate a Refinement Gap Questionnaire before development.
---

# SpecMesh Agent Workflow

Use this skill whenever reviewing or authoring System Analyst specifications (`.puml`, `IFA/LLD .md`, `openapi.yaml`, `.proto`, `.sql`) for a new feature or Change Request.

## Quick Commands

- Initialize `specmesh.yaml`: `specmesh init --repo .`
- Run deterministic cross-artifact check: `specmesh check --repo . --format json`
- Export SARIF & Refinement Questionnaire: `specmesh check --repo . --sarif-out .specmesh/specmesh.sarif --questionnaire-out .specmesh/refinement.md`

## Rules

1. Always run `specmesh check` before declaring an FSD/LLD or Refinement package ready for development.
2. Treat `ERROR` findings (`RULE-SEQ-01`, `RULE-DB-01`, `RULE-FSM-01`, `RULE-ERR-01`) as blocking specification drift; fix the mismatched artifact or surface the generated `RefinementQuestion` to the responsible stakeholder (`PO`, `Backend`, `Frontend`, `QA`).
3. Review `WARNING` findings (`RULE-ASYNC-01`) for idempotency gaps in Kafka/webhook flows.
