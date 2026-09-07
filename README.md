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
