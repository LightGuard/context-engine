# AGENTS.md

## Project

Context Engine is a Python-backed context engineering system for agentic software development.

Its purpose is to give coding agents **durable, provenance-aware engineering memory and bounded, task-specific context** without repeatedly loading repository history, investigation transcripts, and tool output into the model context.

### North Star

> **The database remembers; the context window stays small.**

The system should help an agent investigate a software task, preserve what it learned, identify uncertainty, and retrieve only the information needed for the next decision.

---

# 1. Before You Work

For every task:

1. Read the relevant GitHub issue completely.
2. Inspect the repository before proposing implementation.
3. Identify the issue's dependencies.
4. Read only the project files relevant to the issue.
5. Check the current implementation before assuming something is missing.
6. Produce a concise implementation plan before making substantial changes.
7. Implement the smallest vertical slice that satisfies the issue.
8. Run relevant tests.
9. Review the implementation against the issue's acceptance criteria.
10. Report unresolved questions or assumptions explicitly.

Do not redesign the entire system for an individual issue.

---

# 2. Architecture

The intended architecture is:

```text
Azure DevOps
     │
     │ work-item intent
     ▼
Context Engine
     │
     ├── Investigation
     ├── Retrieval
     ├── Affordances
     ├── Distillation
     └── Provenance
     │
     ├──────────────┐
     ▼              ▼
  SQLite        Observers
graph-shaped       │
 memory            ├── Repository
                   ├── Git
                   ├── Tests
                   ├── Build
                   ├── Tools
                   └── Agent
     │
     ▼
Context API
     │
     ▼
Agent / Copilot
```

The Context Engine is the core system.

MCP, CLI, Azure DevOps, and agent integrations are interfaces or adapters around the core.

### Keep these boundaries

```text
Domain
  ↓
Application / Services
  ↓
Persistence / Observers / Adapters
  ↓
Interfaces
```

Domain logic should not depend directly on:

- SQLite implementation details
- CLI frameworks
- MCP
- GitHub Copilot
- Azure DevOps APIs
- LLM providers

---

# 3. MVP Scope

The current MVP requires:

- Python
- SQLite
- Repository observation
- Git observation
- Work-item intent
- Investigation state
- Evidence and provenance
- Findings
- Deterministic affordances
- Bounded context snapshots
- CLI
- Context-efficiency measurements

The MVP does **not** require:

- Neo4j
- MCP
- Live Azure DevOps API integration
- Universal code parsing
- Symbol-level analysis
- Test/build observers
- Tool/agent observers
- Sophisticated LLM orchestration
- MAP planning
- Vertical-slice planning automation
- Multi-model debate
- Autonomous agents
- LLM-generated affordances
- Large Markdown/YAML context frameworks

Do not introduce excluded functionality unless the current issue explicitly requires it.

---

# 4. Core Design Principles

## 4.1 Durable memory lives outside the model

Do not use the agent's context window as the system's memory.

Important investigation knowledge should be persisted in the Context Engine.

Avoid designs that require repeatedly replaying:

- repository scans
- Git history
- tool output
- investigation transcripts
- previous reasoning

---

## 4.2 Retrieve just in time

Do not preload everything available.

Context should be selected based on:

- current task
- current investigation state
- known facts
- unresolved questions
- relevant evidence
- current decision
- available affordances

The desired behavior is:

```text
Large durable store
        ↓
Relevant retrieval
        ↓
Small working context
```

---

## 4.3 Evidence is authoritative

Distinguish:

### Fact

Supported by evidence.

### Finding

An interpretation or conclusion derived from evidence.

### Hypothesis

A possible explanation that has not been established.

### Unknown

Information that has not yet been determined.

Never silently convert:

```text
unknown → fact
```

Do not invent evidence to make an implementation or affordance appear justified.

---

## 4.4 Preserve provenance

Important information must be traceable.

Prefer:

```text
Finding
   ↓
Evidence
   ↓
Observation
   ↓
Source
```

Derived information should retain references to the evidence from which it was derived.

Do not discard provenance merely to make data structures simpler.

---

## 4.5 History should not be silently overwritten

The system is an investigation memory.

When information changes:

- preserve relevant history
- record timestamps
- represent supersession where necessary
- preserve contradictory findings when they matter

Do not mutate historical knowledge into the newest state without retaining its origin.

---

# 5. SQLite

SQLite is the initial canonical operational store.

Use SQLite because it provides:

- local durability
- simple deployment
- no server dependency
- relational queries
- JSON support
- FTS5
- recursive traversal
- easy Python integration

### Important

The data model should be **graph-shaped**, even though the implementation uses relational tables.

Relationships are first-class data.

Do not introduce Neo4j or another graph database during MVP implementation.

---

# 6. Graph Relationships

Relationships should support concepts such as:

```text
contains
observed_in
derived_from
supports
affects
depends_on
changed_by
discovered_during
```

Future relationships may include:

```text
implements
satisfies
calls
imports
tested_by
introduced_by
supersedes
contradicts
constrained_by
verified_by
```

When implementing relationships:

- validate source and target entities
- preserve relationship type
- preserve provenance where appropriate
- support bounded traversal
- avoid unrestricted graph expansion

Do not build sophisticated graph algorithms unless required by an issue.

---

# 7. Observers

Observers answer:

> **What happened?**

They should primarily collect deterministic evidence.

Examples:

- repository observer
- Git observer
- test observer
- build observer
- tool observer
- agent observer
- Azure DevOps observer

Interpretation belongs primarily in investigation/finding/distillation logic.

Avoid putting LLM reasoning inside basic observers.

---

# 8. Investigation

Investigation is adaptive.

Do **not** implement a rigid sequence such as:

```text
Recon → Architecture → History → Tests → Plan
```

Instead:

```text
Current state
    ↓
Known facts
    ↓
Unknowns / uncertainty
    ↓
Possible useful actions
    ↓
Agent chooses
    ↓
New evidence
    ↓
Updated state
```

The engine should help answer:

- What do we know?
- What evidence supports it?
- What don't we know?
- What has already been investigated?
- What remains unresolved?
- What should be investigated next?

Avoid repeating work when existing evidence is sufficient.

---

# 9. Affordances

Affordances describe meaningful actions available from the current investigation state.

Example:

```json
{
  "id": "investigate-history",
  "kind": "investigation",
  "reason": "The cause of the current behavior has not been established.",
  "prerequisites": ["repository", "git"],
  "expected_information": "Historical evidence explaining the behavior",
  "cost": "low",
  "risk": "low"
}
```

### Critical rule

The deterministic engine is authoritative over:

- prerequisites
- state
- available evidence
- completed actions
- valid transitions

Prefer:

```text
Deterministic rules
      ↓
Valid candidate affordances
      ↓
Optional LLM ranking/reasoning
      ↓
Agent selection
```

Never allow an LLM to silently invent facts, prerequisites, or evidence.

Affordances should normally be bounded to a small number of useful choices.

Target approximately **3–5** unless the issue specifies otherwise.

---

# 10. Context Snapshots

A context snapshot is a projection of durable state into a small working set.

A typical snapshot contains:

```text
objective
state
facts
findings
uncertainties
evidence
affordances
provenance
context_budget
```

The snapshot should:

- be derived from persisted state
- respect a context budget
- prioritize relevant information
- exclude lower-priority information when necessary
- identify provenance
- preserve uncertainty
- avoid dumping raw repository contents

Important:

> Excluded context is not nonexistent context.

The database may contain information that is intentionally omitted from the current working context.

---

# 11. Context Efficiency

Context efficiency is a first-class engineering requirement.

When choosing between two implementations, prefer the one that:

- retrieves less unnecessary information
- avoids repeated work
- produces smaller useful responses
- preserves enough evidence for the next decision
- makes context selection deterministic and inspectable

Do not optimize for minimum bytes at the expense of useful information.

The goal is:

> **Useful context, not maximum context.**

The project should eventually measure:

- context requested
- context consumed
- raw observation size
- snapshot size
- repeated work
- retrieval latency
- relevant findings returned
- excluded information

---

# 12. Vertical Slices

Prefer small end-to-end functionality over large horizontal infrastructure layers.

A useful slice looks like:

```text
Input
  ↓
Domain
  ↓
Persistence
  ↓
Application behavior
  ↓
Output
```

For example:

```text
Work item
   ↓
Investigation
   ↓
Repository observation
   ↓
SQLite
   ↓
Finding
   ↓
Affordance
   ↓
Bounded context
```

A thin working path is generally more valuable than implementing a large abstraction without exercising it.

---

# 13. Testing

Every behavior should have tests appropriate to its risk.

Prefer:

- unit tests for domain rules
- integration tests for persistence
- observer tests using controlled repositories
- investigation lifecycle tests
- affordance rule tests
- context-budget tests
- end-to-end tests for the walking skeleton

Tests should verify both:

### Positive behavior

The expected thing happens.

### Negative behavior

Invalid or unsafe behavior does not happen.

Examples:

- invalid state transitions are rejected
- missing prerequisites prevent affordance execution
- duplicate observations do not create duplicate entities
- context budgets are respected
- unsupported assumptions are not represented as facts

---

## 13.5 Testing Gate Skill

For implementation, review, and completion work, use the repository skill:

`/.github/skills/testing-gates/SKILL.md`

The skill defines the required test-category review and completion gate. It must be treated as part of the implementation contract, not as optional guidance.

For each issue, explicitly classify applicable testing categories as **Required**, **N/A**, or **Deferred**. Do not expand issue scope merely to satisfy an inapplicable category.


# 14. Dependencies

Before adding a dependency, ask:

1. Is it required by the current issue?
2. Does Python's standard library already solve the problem?
3. Does it materially simplify the implementation?
4. Does it introduce operational complexity?
5. Will it help the MVP walking skeleton?

Avoid dependencies that exist primarily to support future architecture.

Especially avoid introducing infrastructure for:

- Neo4j
- distributed storage
- agent orchestration
- MCP
- LLM providers

before those capabilities are actually being implemented.

---

# 15. Repository Hygiene

Do not turn the repository into an agent-memory dump.

Avoid accumulating files such as:

```text
context/
  investigation-001.md
  findings.yaml
  state.json
  agent-run-42.md
```

Operational Context Engine state should live in:

```text
.agent/context.db
```

The runtime directory should be ignored by Git.

Generated Markdown/JSON should be treated as projections/views and generated only when needed.

Human-maintained architectural decisions may belong in normal Git-tracked ADRs or documentation.

---

# 16. Git and Repository Safety

Do not:

- rewrite history
- force-push
- delete unrelated work
- reset user changes
- overwrite files unrelated to the current issue
- commit secrets
- commit the operational context database

Before destructive Git operations, stop and obtain explicit confirmation.

Preserve existing user changes.

---

# 17. Issue Discipline

The GitHub issue is the primary implementation contract for the current task.

Treat:

- description
- user story
- acceptance criteria
- dependencies
- out-of-scope section

as authoritative for that issue.

Do not expand scope merely because a future architecture could benefit from it.

If implementation reveals that an issue is underspecified:

1. Identify the ambiguity.
2. State the assumption if it is safe to proceed.
3. Otherwise stop before making a consequential design decision.
4. Record the issue that needs clarification.

Do not silently redefine requirements.

---

# 18. Acceptance Criteria

Before declaring an issue complete:

```text
Issue
 ↓
Acceptance criteria
 ↓
Implementation
 ↓
Tests
 ↓
Review
```

Check every acceptance criterion explicitly.

Do not declare an issue complete merely because:

- the code compiles
- tests pass
- the feature exists

The implementation must satisfy the actual acceptance criteria.

---

# 19. Implementation Style

Prefer:

- small functions
- explicit data flow
- clear domain boundaries
- deterministic behavior
- testable components
- descriptive names
- narrow interfaces
- simple abstractions

Avoid:

- premature abstraction
- speculative frameworks
- global mutable state
- hidden side effects
- giant service classes
- generic "utils" modules that become dumping grounds
- unnecessary metaprogramming

Keep the implementation boring where boring is sufficient.

The interesting part of this project is the context-engineering behavior, not framework complexity.

---

# 20. Error Handling

Errors should be:

- explicit
- actionable
- associated with the operation that failed
- safe to expose to the developer/agent
- non-destructive

Do not silently swallow failures.

Distinguish between:

```text
not found
invalid state
missing prerequisite
external command failure
invalid input
persistence failure
```

where doing so improves agent decision-making.

---

# 21. Agent Working Method

For a normal implementation issue, use this sequence:

### Step 1 — Understand

Read the issue and relevant repository code.

### Step 2 — Investigate

Determine:

- existing behavior
- relevant files
- dependencies
- constraints
- tests
- unknowns

### Step 3 — Plan

Create a short implementation plan.

Prefer a vertical slice.

### Step 4 — Implement

Make the smallest coherent change satisfying the issue.

### Step 5 — Verify

Run:

- relevant unit tests
- integration tests
- lint/type checks where configured
- the relevant CLI workflow where applicable

### Step 6 — Review

Compare implementation against every acceptance criterion.

### Step 7 — Report

Summarize:

```text
Implemented
Tests
Acceptance criteria
Assumptions
Remaining issues
```

Do not provide a long transcript of the work unless requested.

---

# 22. Context Management for Agents

Because this project is specifically about context efficiency, agents working on it should follow the same principle.

Do not repeatedly read the entire repository.

Prefer:

```text
issue
  ↓
relevant files
  ↓
targeted investigation
  ↓
implementation
  ↓
tests
```

Avoid loading:

- unrelated documentation
- unrelated source directories
- complete Git history
- generated files
- large logs
- entire dependency trees

When a large output is available, extract the relevant information rather than repeatedly carrying the entire output forward.

---

# 23. Current MVP Dependency Order

The current implementation sequence is:

```text
CE-001 Project Foundation
        ↓
CE-002 Configuration
        ↓
CE-003 SQLite
        ↓
CE-004 Domain Entities
        ↓
CE-005 Graph Relationships
        ↓
CE-006 Repository Observer
        ↓
CE-007 Git Observer
        ↓
CE-008 Provenance
        ↓
CE-009 Investigation Creation
        ↓
CE-010 Investigation Lifecycle
        ↓
CE-011 Investigation Knowledge
        ↓
CE-012 Findings
        ↓
CE-013 Repository Investigation
CE-014 Git Investigation
        ↓
CE-015 Affordance Contract
        ↓
CE-016 Deterministic Affordances
        ↓
CE-017 Affordance Ranking
        ↓
CE-018 Context Snapshot
        ↓
CE-019 CLI
        ↓
CE-020 Walking Skeleton
        ↓
CE-021 Context Efficiency
```

When working on an issue, do not implement downstream capabilities simply because they are visible in this list.

---

# 24. Architectural Decision Rules

When making a design decision not explicitly covered by an issue, prefer the option that:

1. Keeps the domain independent of infrastructure.
2. Keeps SQLite replaceable.
3. Preserves provenance.
4. Preserves historical information.
5. Makes state deterministic.
6. Keeps context bounded.
7. Avoids repeated investigation.
8. Requires fewer dependencies.
9. Supports a vertical slice.
10. Can be replaced later without rewriting the domain.

When a decision has significant future architectural consequences, document the decision rather than burying it in implementation details.

---

# 25. Future Architecture

The project will eventually support more advanced capabilities:

```text
Work Item
    ↓
Investigation
    ↓
Adaptive Investigation
    ↓
MAP-style planning
    ↓
Vertical slices
    ↓
Implementation
    ↓
Observation
    ↓
Distillation
    ↓
Multi-model debate
    ↓
Decision
    ↓
Verification
    ↓
Re-plan
```

These are future capabilities.

Do not implement them prematurely.

The MVP exists to prove the foundational loop first.

---

# 26. Walking Skeleton

The most important MVP scenario is:

```text
Work-item intent
      ↓
Create investigation
      ↓
Observe repository + Git
      ↓
Persist observations
      ↓
Identify findings / uncertainties
      ↓
Generate grounded affordances
      ↓
Agent selects an affordance
      ↓
Execute investigation
      ↓
Persist result
      ↓
Generate updated bounded context
```

The system should eventually be able to perform this workflow without replaying the original agent conversation.

This is the primary architectural proving ground.

---

# 27. Final Rule

When in doubt, optimize for:

```text
Less context
Less repeated work
More evidence
More provenance
More explicit uncertainty
Smaller vertical slices
Simpler infrastructure
Deterministic behavior
```

The Context Engine should make agents **better informed without making them more heavily loaded**.