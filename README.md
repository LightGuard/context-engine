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

The initial package establishes these architectural boundaries without implementing their future behavior:

- `context_engine.domain` — domain model and rules
- `context_engine.persistence` — persistence boundary
- `context_engine.persistence.sqlite` — future SQLite adapter boundary
- `context_engine.observation` — repository/environment observation boundary
- `context_engine.investigation` — investigation boundary
- `context_engine.context` — context retrieval/distillation boundary
- `context_engine.affordances` — affordance boundary
- `context_engine.cli` — command-line and composition boundary

Issue #1 establishes the runnable foundation only. SQLite behavior, configuration semantics, domain models, investigation logic, context retrieval, affordance generation, and agent integration are implemented by later issues.


## Configuration

Runtime configuration uses deterministic precedence:

1. application defaults;
2. optional `.context-engine.toml` values and environment variables;
3. CLI options.

The supported settings are:

- `repository` / `CONTEXT_ENGINE_REPOSITORY` / `--repository`
- `database` / `CONTEXT_ENGINE_DATABASE` / `--database`

CLI options have highest precedence. The default repository is the current working directory. The default database is `<repository>/.agent/context.db`.

Relative repository paths are resolved against the current working directory. Relative database paths are resolved against the resolved repository path. Explicitly supplied invalid repository paths fail rather than falling back to defaults.

The optional configuration file is TOML:

```toml
repository = "../my-repository"
database = ".agent/context.db"
```

An explicitly supplied `--config` file must exist and contain valid TOML. The default `.context-engine.toml` is optional.

Configuration can be tested without process-global mutation by passing explicit values and environment mappings to the configuration API. Database parent directories are created when configuration is consumed by the CLI; actual database initialization belongs to the SQLite persistence issue.
