# ADR-0001: Unified Semantic Architecture Graph over Heterogeneous SA Artifacts

- **Status:** Accepted
- **Date:** 2026-11-27

## Context

System Analysts maintain 4–5 heterogeneous specification artifacts per feature or Change Request: PlantUML sequence diagrams (`.puml`), API/event contracts (`openapi.yaml`, `.proto`, `asyncapi.yaml`, or Markdown IFA `.md`), SQL DDL (`.sql`), and FSD/LLD Markdown documents. Existing tools either lint a single format in isolation or require adopting a custom DSL to generate all targets.

## Decision

Adopt a **multi-parser extraction pipeline** into a single **Unified Semantic Architecture Graph** (`SemanticNode` entities + typed edges) without requiring teams to abandon their existing `.puml`, `.md`, `.proto`, OpenAPI, or `.sql` files, and use `sqlglot` + `pyyaml` for accurate multi-dialect SQL and YAML parsing.

## Consequences

- **Positive:** Zero migration tax—existing enterprise SA workflows (including Markdown-first IFA/LLD repositories) can be verified deterministically without introducing a new DSL.
- **Negative:** Requires maintaining per-format extractors and flexible column-alias heuristics for Markdown tables, plus `sqlglot` and `pyyaml` as core runtime dependencies.
