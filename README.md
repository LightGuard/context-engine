# context-engine
A context engine that gives coding agents durable, provenance-aware, graph-shaped engineering memory.

## Product / System Goal

Build a Python-backed context engine that gives coding agents durable, provenance-aware, graph-shaped engineering memory and bounded, task-specific context while exposing grounded next-step affordances that allow agents to adapt their investigation instead of repeatedly rediscovering the repository.

### Core Principles
- The database remembers; the model context stays small.
- Retrieve context just in time.
- Evidence must be traceable.
- Unknowns are first-class.
- Uncertainty drives investigation.
- Agents receive useful affordances rather than giant instruction dumps.
- Deterministic state and evidence rules constrain LLM reasoning.
- Generated projections are views, not canonical memory.
- MCP is an interface boundary, not the core engine.
- SQLite is the initial operational store.
- Graph relationships are first-class even though storage is relational.
- Token usage and avoided tool work are measurable engineering outcomes.
- Build vertically before expanding horizontally.

## Development

Context Engine targets Python 3.12+ and uses uv for project and environment management.

### Setup

Install Python 3.12 and sync the project:

```bash
uv python install 3.12
uv sync --frozen
```

### CLI

Run the CLI with:

```bash
uv run context-engine --help
uv run context-engine --version
```

A normal invocation resolves configuration and initializes the configured SQLite operational database:

```bash
uv run context-engine
```

The equivalent module entry point is:

```bash
uv run python -m context_engine --help
```

### Tests

Run the test suite with:

```bash
uv run pytest
```

### Runtime state

Local operational state is reserved under `.agent/` and is intentionally excluded from source control.

### Package boundaries

The initial package establishes these architectural boundaries:

- `context_engine.domain` — domain vocabulary and invariants
- `context_engine.persistence` — persistence boundary
- `context_engine.persistence.sqlite` — SQLite adapter and operational-store infrastructure
- `context_engine.observation` — repository/environment observation boundary
- `context_engine.investigation` — investigation boundary
- `context_engine.context` — context retrieval/distillation boundary
- `context_engine.affordances` — affordance boundary
- `context_engine.cli` — command-line and composition boundary

Issue #1 established the runnable foundation. Issue #2 established runtime configuration. Issue #3 established SQLite persistence infrastructure. Issue #4 established the core domain vocabulary. Issue #5 adds durable graph persistence. Issue #8 adds durable observation/evidence provenance and finding-support persistence.

## Configuration

Runtime configuration uses deterministic precedence:

1. application defaults;
2. optional `.context-engine.toml` values;
3. environment variables;
4. CLI options.

The supported settings are:

- `repository` / `CONTEXT_ENGINE_REPOSITORY` / `--repository`
- `database` / `CONTEXT_ENGINE_DATABASE` / `--database`

CLI options have highest precedence. The default repository is the current working directory. The default database is `<repository>/.agent/context.db`.

Relative repository paths are resolved against the current working directory. Relative database paths are resolved against the resolved repository path. Explicitly supplied invalid repository paths fail rather than falling back to defaults.

### SQLite persistence

The operational store uses the Python standard library `sqlite3` module; no external SQLite driver or migration framework is required. Database initialization is automatic and idempotent. Schema version is tracked with SQLite `PRAGMA user_version`, and migrations are applied in deterministic order, one transaction per migration. An unsupported schema version fails rather than being silently accepted.

Every connection enables foreign-key enforcement and WAL journal mode. Persistence owns connection cleanup and transaction commit/rollback. Persisted timestamps use canonical UTC ISO 8601 text with a `Z` suffix.

### Core domain vocabulary

Issue #4 establishes domain-only models for Entity, Relationship, Investigation, Observation, Evidence, Finding, Affordance, and Provenance. They use opaque UUIDv4 identifiers on the Python 3.12 baseline because the standard library does not provide UUIDv7 generation at that version. Timestamps are timezone-aware and normalized to UTC.

Observations and evidence require provenance containing source type, source identity, repository identity, and repository state. Location and content hash are optional. Findings retain references to their supporting observations/evidence rather than replacing them. Domain records are immutable, preserving append-oriented historical semantics. Affordances contain action identity, rationale, investigation context, and generation context, but no execution status.

The domain package has no dependency on SQLite or persistence implementation details. Persistence mapping remains an adapter concern.

### Graph relationships

Issue #5 persists generic entities and directed relationships in SQLite without introducing a graph database.

- Entity UUIDs are stored as canonical text.
- Relationship UUIDs remain independent of source/type/target, so duplicate assertions are allowed.
- The initial relationship types are documented in the application registry, while custom non-empty types remain supported without a schema change.
- Relationship metadata uses a separate `relationship_metadata` key/value table with one value per key per relationship.
- Relationship provenance uses a separate typed association table for observation/evidence identifiers.
- Source and target entity foreign keys are enforced by SQLite on every connection.
- Relationship queries support source, target, and type filters.
- Traversal is directed by default, supports explicit reverse traversal, and requires a finite depth bounded by the repository API.

### Observation provenance

Issue #8 establishes a reusable persistence boundary for traceable observations and derived knowledge.

- Every persisted observation carries required source identity, repository identity, repository state, and observation time.
- Optional location and content hash can add source detail without becoming universal requirements.
- Observations can be associated with investigation identifiers without requiring an investigation for every observation.
- Evidence retains capture time, content, and the same reusable provenance contract.
- Findings retain explicit references to supporting observations and/or evidence.
- Multiple provenance records are supported for observations that depend on multiple sources.
- Observation, evidence, and finding writes are transactional; partial persistence is rolled back on failure.
- Existing records are not silently replaced when the same stable identifier is written again.
- Provenance and support associations remain separate from payload content, allowing later context projections to expose traceability without copying all source material into each response.

Context response shaping and investigation lifecycle remain later responsibilities; this issue establishes the durable provenance substrate they consume.
