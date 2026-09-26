import sqlite3
from uuid import uuid4

import pytest

from context_engine.domain import Entity, Relationship
from context_engine.persistence.sqlite.database import SQLiteDatabase
from context_engine.persistence.sqlite.graph import (
    INITIAL_RELATIONSHIP_TYPES,
    MAX_TRAVERSAL_DEPTH,
    SQLiteGraphRepository,
)


@pytest.fixture
def graph(tmp_path):
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    return SQLiteGraphRepository(database)


def test_relationship_identity_allows_duplicate_assertions(graph):
    source, target = Entity("file"), Entity("service")
    graph.save_entity(source)
    graph.save_entity(target)

    first = Relationship(source.id, "depends_on", target.id)
    second = Relationship(source.id, "depends_on", target.id)
    graph.save_relationship(first, provenance=[("observation", uuid4())])
    graph.save_relationship(second, provenance=[("observation", uuid4())])

    assert {r.id for r in graph.find_relationships(source_id=source.id)} == {first.id, second.id}


def test_relationship_requires_existing_entities(graph):
    relationship = Relationship(uuid4(), "contains", uuid4())

    with pytest.raises(ValueError, match="unknown entity"):
        graph.save_relationship(relationship)


def test_initial_relationship_types_are_documented_and_extensible():
    assert INITIAL_RELATIONSHIP_TYPES == {
        "contains", "observed_in", "derived_from", "supports",
        "affects", "depends_on", "changed_by", "discovered_during",
    }


def test_custom_relationship_type_is_allowed(graph):
    source, target = Entity("a"), Entity("b")
    graph.save_entity(source)
    graph.save_entity(target)

    relationship = Relationship(source.id, "custom_relation", target.id)
    graph.save_relationship(relationship)

    assert graph.find_relationships(relationship_type="custom_relation") == [relationship]


def test_metadata_is_separate_and_unique_per_key(graph):
    source, target = Entity("a"), Entity("b")
    graph.save_entity(source)
    graph.save_entity(target)
    relationship = Relationship(source.id, "supports", target.id)

    graph.save_relationship(relationship, metadata={"confidence": "high", "source": "test"})

    assert graph.relationship_metadata(relationship.id) == {
        "confidence": "high",
        "source": "test",
    }


def test_provenance_is_explicitly_typed(graph):
    source, target = Entity("a"), Entity("b")
    graph.save_entity(source)
    graph.save_entity(target)
    observation_id = uuid4()
    relationship = Relationship(source.id, "supports", target.id)

    graph.save_relationship(
        relationship,
        provenance=[("observation", observation_id), ("evidence", uuid4())],
    )

    assert ("observation", observation_id) in graph.relationship_provenance(relationship.id)


def test_relationship_write_is_atomic_for_metadata_and_provenance(graph):
    source, target = Entity("a"), Entity("b")
    graph.save_entity(source)
    graph.save_entity(target)
    relationship = Relationship(source.id, "supports", target.id)

    with pytest.raises(ValueError):
        graph.save_relationship(
            relationship,
            metadata={"valid": "value"},
            provenance=[("invalid", uuid4())],
        )

    assert graph.find_relationships() == []


def test_directed_and_reverse_traversal_are_explicit(graph):
    a, b, c = Entity("a"), Entity("b"), Entity("c")
    for entity in (a, b, c):
        graph.save_entity(entity)
    graph.save_relationship(Relationship(a.id, "contains", b.id))
    graph.save_relationship(Relationship(b.id, "contains", c.id))

    forward = graph.traverse(a.id, max_depth=2)
    reverse = graph.traverse(c.id, max_depth=2, reverse=True)

    assert [step.entity_id for step in forward] == [a.id, b.id, c.id]
    assert [step.entity_id for step in reverse] == [c.id, b.id, a.id]
    assert forward[1].relationship_type == "contains"
    assert forward[1].relationship_id is not None


def test_traversal_depth_is_bounded(graph):
    a, b, c = Entity("a"), Entity("b"), Entity("c")
    for entity in (a, b, c):
        graph.save_entity(entity)
    graph.save_relationship(Relationship(a.id, "contains", b.id))
    graph.save_relationship(Relationship(b.id, "contains", c.id))

    assert [step.entity_id for step in graph.traverse(a.id, max_depth=1)] == [a.id, b.id]
    with pytest.raises(ValueError):
        graph.traverse(a.id, max_depth=MAX_TRAVERSAL_DEPTH + 1)


def test_unknown_start_entity_is_rejected(graph):
    with pytest.raises(ValueError, match="unknown start entity"):
        graph.traverse(uuid4(), max_depth=1)


def test_foreign_keys_reject_invalid_relationship_rows(graph):
    database = graph.database
    with pytest.raises(Exception):
        with database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO relationships
                    (id, source_id, target_id, relationship_type, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (str(uuid4()), str(uuid4()), str(uuid4()), "contains", "2026-01-01T00:00:00Z"),
            )


def test_entity_round_trip_preserves_identity_and_attributes(graph):
    entity = Entity("file", attributes={"path": "src/example.py", "kind": "source"})

    graph.save_entity(entity)

    assert graph.get_entity(entity.id) == entity


def test_missing_entity_returns_none(graph):
    assert graph.get_entity(uuid4()) is None


def test_entity_save_is_idempotent_for_identity(graph):
    entity = Entity("file", attributes={"path": "before"})
    graph.save_entity(entity)

    replacement = Entity(
        "updated-file",
        id=entity.id,
        created_at=entity.created_at,
        attributes={"path": "after"},
    )
    graph.save_entity(replacement)

    assert graph.get_entity(entity.id) == replacement


def test_relationship_query_filters_are_composable(graph):
    a, b, c = Entity("a"), Entity("b"), Entity("c")
    for entity in (a, b, c):
        graph.save_entity(entity)

    first = Relationship(a.id, "contains", b.id)
    second = Relationship(a.id, "supports", c.id)
    third = Relationship(c.id, "contains", b.id)
    for relationship in (first, second, third):
        graph.save_relationship(relationship)

    assert graph.find_relationships(source_id=a.id) == [first, second]
    assert graph.find_relationships(target_id=b.id) == [first, third]
    assert graph.find_relationships(
        source_id=a.id, target_id=c.id, relationship_type="supports"
    ) == [second]


def test_traversal_zero_depth_returns_only_start(graph):
    entity = Entity("a")
    graph.save_entity(entity)

    assert graph.traverse(entity.id, max_depth=0) == [
        graph.traverse(entity.id, max_depth=0)[0]
    ]
    assert graph.traverse(entity.id, max_depth=0)[0].entity_id == entity.id
    assert graph.traverse(entity.id, max_depth=0)[0].depth == 0


@pytest.mark.parametrize("max_depth", [-1, MAX_TRAVERSAL_DEPTH + 1, True, False])
def test_traversal_rejects_invalid_depth(graph, max_depth):
    entity = Entity("a")
    graph.save_entity(entity)

    with pytest.raises(ValueError, match="max_depth"):
        graph.traverse(entity.id, max_depth=max_depth)


def test_traversal_handles_cycles_with_depth_bound(graph):
    a, b = Entity("a"), Entity("b")
    graph.save_entity(a)
    graph.save_entity(b)
    graph.save_relationship(Relationship(a.id, "depends_on", b.id))
    graph.save_relationship(Relationship(b.id, "depends_on", a.id))

    steps = graph.traverse(a.id, max_depth=3)

    assert [step.depth for step in steps] == [0, 1, 1, 2, 2, 3, 3]
    assert all(step.depth <= 3 for step in steps)


def test_sql_failure_rolls_back_relationship_and_provenance(graph):
    source, target = Entity("a"), Entity("b")
    graph.save_entity(source)
    graph.save_entity(target)
    relationship = Relationship(source.id, "supports", target.id)
    provenance_id = uuid4()

    with pytest.raises(sqlite3.IntegrityError):
        graph.save_relationship(
            relationship,
            provenance=[
                ("observation", provenance_id),
                ("observation", provenance_id),
            ],
        )

    assert graph.find_relationships() == []
    assert graph.relationship_provenance(relationship.id) == []


def test_foreign_keys_reject_invalid_relationship_rows(graph):
    database = graph.database
    with pytest.raises(sqlite3.IntegrityError):
        with database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO relationships
                    (id, source_id, target_id, relationship_type, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    str(uuid4()),
                    str(uuid4()),
                    str(uuid4()),
                    "contains",
                    "2026-01-01T00:00:00Z",
                ),
            )
