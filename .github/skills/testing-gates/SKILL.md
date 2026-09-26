---
name: testing-gates
description: Apply the project's implementation testing gate to every implementation task. Use when planning, implementing, reviewing, or completing a GitHub issue so that applicable test categories, invariants, failure modes, and architectural constraints are explicitly addressed without expanding scope.
---

# Testing Gates

Testing is part of the implementation scope, not an afterthought. For every implementation issue, explicitly review the categories below and classify each as **Required**, **N/A**, or **Deferred**.

Do not add meaningless tests solely to satisfy a category. If a category is N/A or Deferred, record the reason. If testing is deferred, identify the later ticket or work item that owns it.

## Required test review

### 1. Happy path
Test the normal successful behavior described by the issue.

### 2. Exceptional/failure paths
Test expected errors, rejected operations, dependency failures, and other failure behavior that the implementation must handle.

### 3. Edge cases
Test relevant boundaries, empty/missing inputs, duplicates, invalid values, unusual states, and other cases where behavior could differ from the normal path.

### 4. Domain invariants
Test rules that must always hold regardless of implementation details.

### 5. Persistence round-trip
When persistence is involved, verify that required state can be written and reconstructed correctly.

### 6. Failure atomicity
When a multi-step operation changes durable state, test that partial failure cannot leave inconsistent state.

### 7. Determinism
Where deterministic behavior is required, test that equivalent inputs and repeated operations produce deterministic results.

### 8. Idempotency and deduplication
Where repeated equivalent operations are expected to be safe, test that behavior explicitly.

### 9. Historical behavior
Where the issue introduces append-only, history, revision, or observation semantics, verify that prior state remains correctly preserved.

### 10. Architecture conformance
Verify dependency direction and architectural boundaries. Update or add executable architecture tests when the change affects those boundaries.

### 11. Migration compatibility
When persistence schema changes, test migration application, resulting schema/state, and relevant compatibility behavior.

### 12. Integration / walking-skeleton behavior
When the issue crosses architectural boundaries, test the behavior through the relevant integration boundary rather than relying exclusively on isolated unit tests.

### 13. Concurrency
When shared mutable or persistent state makes concurrency relevant, test the applicable race, serialization, or conflict behavior.

### 14. Security / privacy / data minimization
When the issue handles sensitive, identifying, externally supplied, or repository-derived data, test applicable protection and minimization requirements.

### 15. Performance / scale
When the issue has meaningful size, depth, count, or resource bounds, test the relevant bounded behavior. Do not invent arbitrary performance targets.

## Test design principles

- Test externally observable behavior and invariants rather than implementation details where practical.
- Prefer deterministic fixtures over live external services.
- Test both success and failure semantics for every meaningful state transition or persistence boundary.
- Treat architecture constraints as executable requirements when practical.
- Do not equate line coverage or a coverage percentage with adequate testing.
- Do not expand the implementation merely to create tests for an unrelated concern.

## Required implementation-plan section

Each implementation plan or ticket refinement should contain a **Testing Requirements** section using this checklist:

- [ ] Happy path
- [ ] Exceptional/failure paths
- [ ] Edge cases
- [ ] Domain invariants
- [ ] Persistence round-trip, if applicable
- [ ] Failure atomicity, if applicable
- [ ] Determinism, if applicable
- [ ] Idempotency/deduplication, if applicable
- [ ] Historical behavior, if applicable
- [ ] Architecture conformance
- [ ] Migration compatibility, if applicable
- [ ] Integration/walking-skeleton behavior, if applicable
- [ ] Concurrency, if applicable
- [ ] Security/privacy/data minimization, if applicable
- [ ] Performance/scale, if applicable

For each item, the implementation must be classified as **Required**, **N/A**, or **Deferred** and the latter two must have a reason.

## Testing Gate

An implementation is not complete until:

1. Every applicable category has corresponding tests.
2. Every category marked N/A or Deferred has a documented reason.
3. Existing tests continue to pass.
4. Tests verify behavior and invariants rather than implementation details where practical.
5. Architecture/conformance tests are updated when the change affects architectural boundaries.
6. No unrelated functionality has been introduced merely to satisfy a test category.
7. Any deferred testing concern identifies its owning later ticket or work item.

## Scope discipline

This skill is a testing gate, not permission to expand an issue.

When a test exposes behavior that belongs to another capability or future ticket:

1. Fix the issue if it is required by the current ticket's stated behavior.
2. Otherwise document the finding and defer it to the appropriate existing or future ticket.
3. Do not pull future functionality into the current implementation merely to make the test pass.

The issue's acceptance criteria, dependencies, and out-of-scope sections remain authoritative.
