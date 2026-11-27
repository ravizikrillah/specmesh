# SpecMesh

**Deterministic Cross-Artifact Semantic Coherence & Pre-Refinement Gate for System Analysts.**

`SpecMesh` verifies structural consistency across heterogeneous System Analyst (SA) artifacts **before development starts**—catching hidden cross-artifact drift across:
- **PlantUML Sequence Diagrams** (`.puml`)
- **Markdown IFA / LLD Contracts** (`.md` tables, state/error matrices, JSON blocks — ideal when OpenAPI isn't used)
- **OpenAPI / AsyncAPI / Protobuf** (`.yaml`, `.yml`, `.json`, `.proto`)
- **SQL DDL** (`.sql` parsed via `sqlglot`)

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
| `RULE-FSM-01` | `ERROR` | LLD State Transition Matrix states align with DB status constraints. |
| `RULE-ERR-01` | `ERROR` | `.puml` `alt`/`opt` error codes (`4xx`/`5xx`/`ESxx`) match API responses and LLD Error Matrix. |
| `RULE-ASYNC-01` | `WARNING` | Async Kafka/webhook DB mutations include `idempotency_key` protection. |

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
specmesh init
specmesh check --json-out .specmesh/report.json --sarif-out .specmesh/specmesh.sarif --questionnaire-out .specmesh/refinement.md
specmesh questionnaire
```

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
