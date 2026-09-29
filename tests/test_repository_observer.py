from __future__ import annotations

import os
from pathlib import Path

import pytest

from context_engine.observation.repository import (
    RepositoryObserver,
    RepositoryObserverConfig,
    RepositoryObservationError,
)
from context_engine.persistence.sqlite.database import SQLiteDatabase
from context_engine.persistence.sqlite.graph import SQLiteGraphRepository
from context_engine.persistence.sqlite.provenance import SQLiteProvenanceRepository


@pytest.fixture
def stores(tmp_path):
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    return (
        SQLiteGraphRepository(database),
        SQLiteProvenanceRepository(database),
        database,
    )


def build_observer(root: Path, stores, *, config=None):
    graph, provenance, _ = stores
    return RepositoryObserver(root, graph, graph, provenance, provenance, config=config)


def test_discovers_repository_files_directories_metadata_and_contains_relationships(tmp_path, stores):
    root = tmp_path / "repo"
    (root / "src" / "nested").mkdir(parents=True)
    source = root / "src" / "nested" / "example.py"
    source.write_text("print('hello')", encoding="utf-8")

    result = build_observer(root, stores).observe()
    graph, provenance, _ = stores
    entities = [graph.get_entity(entity_id) for entity_id in result.entity_ids]
    by_path = {entity.attributes["path"]: entity for entity in entities if entity is not None}

    assert set(by_path) == {".", "src", "src/nested", "src/nested/example.py"}
    assert by_path["src"].entity_type == "directory"
    assert by_path["src/nested/example.py"].entity_type == "file"
    assert by_path["src/nested/example.py"].attributes["size_bytes"] == "14"
    assert "content_hash" in by_path["src/nested/example.py"].attributes
    assert len(graph.find_relationships(relationship_type="contains")) == 3
    assert provenance.get_observation(result.observation_id) is not None


def test_entity_identity_and_relationships_are_stable_across_repeated_observation(tmp_path, stores):
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "example.py").write_text("pass", encoding="utf-8")

    first = build_observer(root, stores).observe()
    second = build_observer(root, stores).observe()
    graph, _, database = stores

    assert first.entity_ids == second.entity_ids
    assert len(graph.find_relationships(relationship_type="contains")) == 2
    with database.read() as connection:
        assert connection.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 2


def test_default_and_configured_exclusions(tmp_path, stores):
    root = tmp_path / "repo"
    root.mkdir()
    (root / ".git").mkdir()
    (root / ".git" / "ignored").write_text("ignored", encoding="utf-8")
    (root / "generated").mkdir()
    (root / "generated" / "value.txt").write_text("generated", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "value.py").write_text("source", encoding="utf-8")

    config = RepositoryObserverConfig(exclusions=frozenset({"generated"}))
    result = build_observer(root, stores, config=config).observe()
    graph, _, _ = stores
    paths = {graph.get_entity(entity_id).attributes["path"] for entity_id in result.entity_ids}

    assert ".git" not in paths
    assert "generated" not in paths
    assert "generated/value.txt" not in paths
    assert "src/value.py" in paths


def test_exclusions_can_replace_defaults(tmp_path, stores):
    root = tmp_path / "repo"
    root.mkdir()
    (root / ".agent").mkdir()
    (root / ".agent" / "state").write_text("state", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "value.py").write_text("source", encoding="utf-8")

    config = RepositoryObserverConfig(
        exclusions=frozenset({"src"}),
        replace_default_exclusions=True,
    )
    result = build_observer(root, stores, config=config).observe()
    graph, _, _ = stores
    paths = {graph.get_entity(entity_id).attributes["path"] for entity_id in result.entity_ids}

    assert ".agent" in paths
    assert "src" not in paths
    assert "src/value.py" not in paths


def test_directory_symlink_is_recorded_but_not_followed(tmp_path, stores):
    root = tmp_path / "repo"
    target = tmp_path / "outside"
    target.mkdir()
    (target / "secret.txt").write_text("secret", encoding="utf-8")
    root.mkdir()
    link_path = root / "link"
    try:
        link_path.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symlinks are unavailable: {exc}")

    result = build_observer(root, stores).observe()
    graph, _, _ = stores
    paths = {graph.get_entity(entity_id).attributes["path"] for entity_id in result.entity_ids}
    link = graph.get_entity(
        next(entity_id for entity_id in result.entity_ids
             if graph.get_entity(entity_id).attributes["path"] == "link")
    )

    assert "link" in paths
    assert "link/secret.txt" not in paths
    assert link.entity_type == "symlink"
    assert link.attributes["symlink_target"] == str(target)


def test_large_files_have_bounded_hashing(tmp_path, stores):
    root = tmp_path / "repo"
    root.mkdir()
    source = root / "large.bin"
    source.write_bytes(b"x" * 32)

    result = build_observer(
        root, stores, config=RepositoryObserverConfig(max_hash_bytes=16)
    ).observe()
    graph, _, _ = stores
    entity = graph.get_entity(
        next(entity_id for entity_id in result.entity_ids
             if graph.get_entity(entity_id).attributes["path"] == "large.bin")
    )

    assert "content_hash" not in entity.attributes
    assert entity.attributes["content_hash_skipped"] == "true"


def test_unreadable_directory_is_recorded_as_failure_evidence(tmp_path, stores, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "known.txt").write_text("known", encoding="utf-8")

    original_scandir = os.scandir

    def failing_scandir(path):
        if Path(path) == root:
            raise PermissionError("permission denied")
        return original_scandir(path)

    monkeypatch.setattr(os, "scandir", failing_scandir)

    result = build_observer(root, stores).observe()
    _, provenance, _ = stores

    assert len(result.failure_evidence_ids) == 1
    evidence = provenance.get_evidence(result.failure_evidence_ids[0])
    assert evidence is not None
    assert "permission denied" in (evidence.content or "")
    assert evidence.provenance.location == "."


def test_invalid_repository_is_rejected(tmp_path, stores):
    with pytest.raises(RepositoryObservationError, match="does not exist"):
        build_observer(tmp_path / "missing", stores)


def test_observer_does_not_parse_source_code(tmp_path, stores):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "source.cs").write_text("class Example { void Run() {} }", encoding="utf-8")

    result = build_observer(root, stores).observe()
    graph, _, _ = stores
    entity = graph.get_entity(
        next(entity_id for entity_id in result.entity_ids
             if graph.get_entity(entity_id).attributes["path"] == "source.cs")
    )

    assert entity.entity_type == "file"
    assert entity.attributes["name"] == "source.cs"
    assert "symbol" not in entity.attributes
