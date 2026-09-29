from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from context_engine.observation.git import GitChangedFile, GitObservationError, GitObserver
from context_engine.persistence.sqlite.database import SQLiteDatabase
from context_engine.persistence.sqlite.graph import SQLiteGraphRepository
from context_engine.persistence.sqlite.provenance import SQLiteProvenanceRepository


@pytest.fixture
def stores(tmp_path):
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    return SQLiteGraphRepository(database), SQLiteProvenanceRepository(database), database


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def init_repo(root: Path) -> None:
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Test User")
    git(root, "config", "user.email", "test@example.invalid")


def commit(root: Path, message: str) -> str:
    git(root, "add", ".")
    git(root, "-c", "user.name=Test User", "-c", "user.email=test@example.invalid",
        "commit", "-m", message)
    return git(root, "rev-parse", "HEAD").strip()


def build_observer(root: Path, stores):
    graph, provenance, _ = stores
    return GitObserver(root, graph, graph, provenance)


def test_observes_current_commit_branch_message_and_clean_status(tmp_path, stores):
    root = tmp_path / "repo"
    init_repo(root)
    (root / "README.md").write_text("hello\n", encoding="utf-8")
    sha = commit(root, "Initial commit\n\nFull body")

    result = build_observer(root, stores).observe()
    graph, provenance, _ = stores
    observation = provenance.get_observation(result.observation_id)

    assert result.commit_sha == sha
    assert result.branch == "main"
    assert result.detached is False
    assert result.working_tree_status == ()
    assert result.changed_files == ()
    assert observation is not None
    assert "Initial commit" in observation.content
    assert "Full body" in observation.content
    assert "Test User" not in observation.content
    assert "test@example.invalid" not in observation.content

    commit_entity = graph.find_entities(entity_type="git_commit")
    assert commit_entity[0].attributes["commit_sha"] == sha


def test_observes_working_tree_changes_and_untracked_files(tmp_path, stores):
    root = tmp_path / "repo"
    init_repo(root)
    (root / "tracked.txt").write_text("one\n", encoding="utf-8")
    commit(root, "initial")
    (root / "tracked.txt").write_text("two\n", encoding="utf-8")
    (root / "new.txt").write_text("new\n", encoding="utf-8")

    result = build_observer(root, stores).observe()

    assert {"modified", "untracked"} == {item.change_type for item in result.changed_files}
    assert {item.path for item in result.changed_files} == {"tracked.txt", "new.txt"}


def test_associates_changed_files_with_repository_entities(tmp_path, stores):
    root = tmp_path / "repo"
    init_repo(root)
    source = root / "source.cs"
    source.write_text("class Example {}\n", encoding="utf-8")
    commit(root, "initial")

    graph, provenance, _ = stores
    # Establish the structural entity before the Git observer runs.
    from context_engine.observation.repository import RepositoryObserver
    RepositoryObserver(root, graph, graph, provenance, provenance).observe()

    source.write_text("class Example { }\n", encoding="utf-8")
    result = build_observer(root, stores).observe()

    commit_entity = graph.find_entities(entity_type="git_commit")[0]
    relationships = graph.find_relationships(
        source_id=commit_entity.id, relationship_type="changed_file"
    )
    assert len(relationships) == 1
    assert relationships[0].target_id == graph.find_entities(
        entity_type="file", attribute_key="path", attribute_value="source.cs"
    )[0].id
    assert graph.relationship_provenance(relationships[0].id) == [("observation", result.observation_id)]


def test_unchanged_state_is_reused(tmp_path, stores):
    root = tmp_path / "repo"
    init_repo(root)
    (root / "file.txt").write_text("content\n", encoding="utf-8")
    commit(root, "initial")

    observer = build_observer(root, stores)
    first = observer.observe()
    second = observer.observe()

    assert first.reused_existing_observation is False
    assert second.reused_existing_observation is True
    assert second.observation_id == first.observation_id
    assert stores[1].get_observation(second.observation_id) is not None
    with stores[2].read() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM observations WHERE observer_type = 'git'"
        ).fetchone()[0] == 1


def test_changed_state_creates_historical_observation(tmp_path, stores):
    root = tmp_path / "repo"
    init_repo(root)
    (root / "file.txt").write_text("one\n", encoding="utf-8")
    first_sha = commit(root, "initial")
    first = build_observer(root, stores).observe()

    (root / "file.txt").write_text("two\n", encoding="utf-8")
    second_sha = commit(root, "second")
    second = build_observer(root, stores).observe()

    assert second_sha != first_sha
    assert second.reused_existing_observation is False
    assert second.repository_state != first.repository_state
    with stores[2].read() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM observations WHERE observer_type = 'git'"
        ).fetchone()[0] == 2


def test_rename_preserves_old_and_new_paths(tmp_path, stores):
    root = tmp_path / "repo"
    init_repo(root)
    old = root / "old.txt"
    old.write_text("content\n", encoding="utf-8")
    commit(root, "initial")
    git(root, "mv", "old.txt", "new.txt")

    result = build_observer(root, stores).observe()

    assert result.changed_files == (
        GitChangedFile("new.txt", "renamed", "old.txt", "new.txt"),
    )


def test_detached_head_is_explicit(tmp_path, stores):
    root = tmp_path / "repo"
    init_repo(root)
    (root / "file.txt").write_text("content\n", encoding="utf-8")
    sha = commit(root, "initial")
    git(root, "checkout", "--detach", sha)

    result = build_observer(root, stores).observe()

    assert result.branch is None
    assert result.detached is True
    assert result.commit_sha == sha


def test_non_git_repository_fails_clearly(tmp_path, stores):
    root = tmp_path / "not-git"
    root.mkdir()

    with pytest.raises(GitObservationError, match="git command failed"):
        build_observer(root, stores).observe()


def test_git_command_failure_is_not_recorded_as_success(tmp_path, stores, monkeypatch):
    root = tmp_path / "repo"
    init_repo(root)
    (root / "file.txt").write_text("content\n", encoding="utf-8")
    commit(root, "initial")

    observer = build_observer(root, stores)
    original = observer._run

    def fail_status(args, *, allow_failure=False):
        if args[0] == "status":
            raise GitObservationError("simulated status failure")
        return original(args, allow_failure=allow_failure)

    monkeypatch.setattr(observer, "_run", fail_status)

    with pytest.raises(GitObservationError, match="simulated"):
        observer.observe()

    with stores[2].read() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM observations WHERE observer_type = 'git'"
        ).fetchone()[0] == 0
