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
