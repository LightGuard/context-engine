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

The isolated Relatedb .NET feasibility spike is documented in
[`spikes/relatedb/README.md`](spikes/relatedb/README.md); it does not add
production OKF projects or abstractions.

### Setup

Install Python 3.12 and sync the project:

```bash
uv python install 3.12
uv sync --frozen
```

### Using Context Engine

Context Engine is currently a local CLI and SQLite-backed component. A typical workflow is:

1. initialize the local store for a repository;
2. observe the repository and Git state;
3. provide a work-item intent;
4. run an investigation;
5. retrieve bounded context, findings, or affordances using the returned investigation ID.

### 1. Initialize

From the repository you want Context Engine to reason about:

```bash
uv run context-engine init
```

This creates the configured SQLite database and applies any required schema migrations. The default database is `<repository>/.agent/context.db`.

You can point Context Engine at another repository:

```bash
uv run context-engine --repository /path/to/repository init
```

Use `--database` when the operational store should live somewhere else.

### 2. Observe the repository

Run the repository and Git observers explicitly:

```bash
uv run context-engine observe
```

For agent/tool consumption, add `--json`:

```bash
uv run context-engine --json observe
```

Observation is persisted in the SQLite operational store. The result reports the resolved `database` path and the `observation_id` for each observer; use those values to verify the exact records written. The Git observer reports the existing ID and `"reused": true` when unchanged state is found.

The default store is `<repository>/.agent/context.db`. Relative `--database` paths are resolved against the resolved `--repository` path, not the shell's working directory. When changing `--repository`, use the path reported by `observe` rather than assuming another invocation targets the same database.

For example, after `context-engine --repository /path/to/repository --database ../state/context.db observe --json`, query the reported IDs in the reported database:

```sql
SELECT o.id, o.observer_type, p.source_type, p.repository_id, p.repository_state
FROM observations AS o
JOIN observation_provenance AS p ON p.observation_id = o.id
WHERE o.id IN ('<repository.observation_id>', '<git.observation_id>');
```

Both IDs should have an `observations` row and at least one matching provenance row after the command exits.

### 3. Create an investigation from a work item

The investigation entry point accepts a versioned JSON work-item intent. For example, save this as `intent.json`:

```json
{
  "schema_version": 1,
  "provider": "local",
  "work_item_id": "example-001",
  "title": "Process payment",
  "description": "Understand the repository behavior involved in processing a payment.",
  "acceptance_criteria": [
    {
      "id": "criterion-1",
      "text": "Identify the relevant payment behavior."
    }
  ],
  "metadata": {}
}
```

Then run:

```bash
uv run context-engine investigate --intent intent.json
```

The result includes an `investigation_id`, the repository/Git state used for the investigation, generated affordances, the action result, and an initial bounded context snapshot.

For an agent pipeline that already has the JSON in memory, use stdin instead:

```bash
cat intent.json | uv run context-engine investigate --intent -
```

### 4. Retrieve bounded context

Use the `investigation_id` returned by `investigate`:

```bash
uv run context-engine context <investigation-id>
```

The default context budget is 1200 approximate tokens. To request a smaller bound:

```bash
uv run context-engine context <investigation-id> --budget 600
```

Use `--json` for deterministic machine-readable output:

```bash
uv run context-engine --json context <investigation-id> --budget 600
```

The snapshot is a projection of durable state; it is not the canonical store.

### 5. Retrieve findings and affordances separately

Findings:

```bash
uv run context-engine findings <investigation-id>
uv run context-engine --json findings <investigation-id>
```

You can filter findings by status (`unresolved`, `confirmed`, or `rejected`) and limit the number returned:

```bash
uv run context-engine findings <investigation-id> --status unresolved --limit 10
```

Affordances:

```bash
uv run context-engine affordances <investigation-id>
uv run context-engine --json affordances <investigation-id> --limit 5
```

Affordances describe grounded next actions; they are not autonomous execution.

### Configuration

Runtime configuration has this precedence, from lowest to highest:

1. application defaults;
2. optional `.context-engine.toml`;
3. environment variables;
4. CLI options.

The repository setting can be supplied as `--repository`, `CONTEXT_ENGINE_REPOSITORY`, or configuration key `repository`. The database setting can be supplied as `--database`, `CONTEXT_ENGINE_DATABASE`, or configuration key `database`.

The CLI options take precedence.

### Measure context efficiency

The MVP includes a repeatable baseline collector. It creates its own deterministic fixture and does not require an LLM, ADO, MCP, or network services.

Run the CI-comparable fixture baseline locally:

```bash
uv run python scripts/context_efficiency_baseline.py
```

Write the machine-readable result to a JSON file:

```bash
uv run python scripts/context_efficiency_baseline.py --output context-efficiency-baseline.json
```

To also measure the current repository, pass `--repository`. That result is explicitly informational and should not be compared directly with the deterministic fixture across runs:

```bash
uv run python scripts/context_efficiency_baseline.py --repository .
```

The baseline measures serialized size, the deterministic approximate token estimate, context budget usage, included/excluded context, findings/knowledge counts, and repeated-work reuse. Timing is informational; the baseline does not define a performance or reduction target.

### Command reference

```text
context-engine init
context-engine observe
context-engine investigate --intent <path-or-stdin>
context-engine context <investigation-id> [--budget <tokens>]
context-engine findings <investigation-id> [--status <status>] [--limit <count>]
context-engine affordances <investigation-id> [--limit <count>]
```

Run `uv run context-engine --help` or `uv run context-engine <command> --help` for the authoritative command-line help.

## Tests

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
