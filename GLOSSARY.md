# Glossary

Canonical domain terminology for **SpecMesh**.

## Core Concepts

### SourceArtifact
A physical specification file authored by a System Analyst or engineer in a project repository, such as a behavioral sequence diagram, an API or event contract, a database schema definition, or a functional/low-level design document.

### SemanticNode
A structured, normalized architectural entity extracted from a `SourceArtifact`. Examples include `Participant`, `Endpoint`, `RpcMethod`, `EventTopic`, `Table`, `Column`, `State`, and `ErrorCode`.

### CoherenceFinding
A deterministic rule violation linking two or more `SemanticNode` entities across different `SourceArtifact` files when their definitions, constraints, or behavioral references contradict one another.

### RefinementQuestion
An actionable stakeholder question automatically derived from a `CoherenceFinding` and routed to a responsible role (Product Owner, Backend, Frontend, or QA) for resolution before development begins.

### SemanticArchitectureGraph
The unified directed graph of all `SemanticNode` entities and their cross-artifact relationships (`CALLS`, `PUBLISHES`, `MUTATES_TABLE`, `TRANSITIONS_TO`, `MAPS_TO`, `RETURNS_ERROR`) for a feature or Change Request.
