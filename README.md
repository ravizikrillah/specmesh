# SpecMesh

**Deterministic Cross-Artifact Semantic Coherence & Pre-Refinement Gate for System Analysts.**

`SpecMesh` verifies structural consistency across heterogeneous System Analyst (SA) artifacts **before development starts**—catching hidden cross-artifact drift across:
- **PlantUML & Mermaid Sequence Diagrams** (`.puml`, `.mmd`, `.mermaid`, and ` ```plantuml ` / ` ```mermaid ` blocks inside `.md`)
- **Markdown IFA / LLD Contracts** (`.md` tables, state/error matrices, JSON, `protobuf`, and `sql` blocks — ideal when OpenAPI isn't used)
- **OpenAPI / AsyncAPI / Protobuf** (`.yaml`, `.yml`, `.json`, `.proto`)
- **SQL DDL** (`.sql` `CREATE TABLE` & `ALTER TABLE` parsed via `sqlglot`)

## How It Works

```text
  [.puml]         [IFA/LLD .md]      [openapi/proto]      [.sql DDL]
     │                  │                   │                  │
     ▼                  ▼                   ▼                  ▼
  [Stage 1: Multi-Parser AST Extraction (sqlglot, pyyaml, PlantUML, MD)]
                                    │
                                    ▼
  [Stage 2: Unified Semantic Architecture Graph (SemanticNode + Edges)]
                                    │
                                    ▼
  [Stage 3: 5 Deterministic Rules -> Terminal / JSON / SARIF + Questionnaire]
```

### Core Rules

| Rule ID | Default Severity | What It Checks |
| :--- | :--- | :--- |
| `RULE-SEQ-01` | `ERROR` | Sequence diagram endpoints, gRPC methods, and key payload fields exist in OpenAPI / `.proto` / Markdown IFA. |
| `RULE-DB-01` | `ERROR` | Contract `required`, `maxLength`, and `enum` values align with SQL DDL `NOT NULL`, `VARCHAR(n)`, and `CHECK`/`ENUM`. |
| `RULE-FSM-01` | `ERROR` | LLD State Transition Matrix states align with DB constraints and have no dead-end or unreachable states. |
| `RULE-ERR-01` | `ERROR` | `.puml` `alt`/`opt` error codes (`4xx`/`5xx`/`ESxx`) match API responses and LLD Error Matrix. |
| `RULE-CONTRACT-01` | `ERROR` | Detects field type conflicts between REST/IFA contracts and Protobuf messages. |
| `RULE-ASYNC-01` | `WARNING` | Async Kafka/webhook DB mutations include `idempotency_key` protection. |
| `RULE-ORPHAN-01` | `WARNING` | Contract endpoints (`IFA.md`/OpenAPI) that are never called in any sequence diagram. |
| `RULE-SEC-01` | `WARNING` | Flags sensitive PII/auth fields (`nik`, `otp`, `password`, `pin`, `token`) exposed in `GET` endpoints/params. |

## Installation

### Global CLI with `uv tool` (Recommended)

Install once so you can run `specmesh` directly from any project directory:

```bash
uv tool install git+https://github.com/ravizikrillah/specmesh.git
```

### Zero-Install with `uvx`

```bash
uvx --from git+https://github.com/ravizikrillah/specmesh.git specmesh --help
```

### Local Clone

```bash
cd specmesh
uv venv
uv pip install -e ".[dev]"
uv run pytest -v
```

## Quickstart

```bash
specmesh init          # creates specmesh.yaml & adds .specmesh/ to .gitignore (alias: -i / i)
specmesh check         # runs full cross-artifact check (alias: -c / c)
specmesh questionnaire # generates stakeholder Refinement Gap Questionnaire (alias: -q / q)
specmesh watch         # watches files and re-runs check on save (alias: -w / w)
specmesh graph --open  # exports interactive HTML architecture & drift graph (alias: -g / g)
```

Filter to a specific sprint/feature folder or only git-changed files, and export SARIF + JSON:

```bash
specmesh check --scope flows/sprint-31 --json-out .specmesh/report.json --sarif-out .specmesh/specmesh.sarif --questionnaire-out .specmesh/refinement.md
specmesh check --changed
```

## CI/CD Integration (SARIF)

A ready-to-use GitHub Actions workflow is included at [`.github/workflows/specmesh.yml`](.github/workflows/specmesh.yml) to annotate PR lines directly via SARIF 2.1.0.

## Installing the Agent Skill

```bash
npx skills add ravizikrillah/specmesh
```

Or locally:

```bash
chmod +x install-skill.sh
./install-skill.sh
```

## Documentation

- [`GLOSSARY.md`](GLOSSARY.md) — Canonical domain terminology (`SourceArtifact`, `SemanticNode`, `CoherenceFinding`, `RefinementQuestion`).
- [`docs/adr/0001-unified-semantic-architecture-graph.md`](docs/adr/0001-unified-semantic-architecture-graph.md) — Architecture decision record.

## License

MIT
