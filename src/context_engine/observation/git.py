"""Deterministic observer for the current Git repository state."""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from context_engine.domain import Entity, Observation, Provenance, Relationship


class GitObservationError(RuntimeError):
    """Raised when Git state cannot be observed reliably."""


class EntityStore(Protocol):
    def save_entity(self, entity: Entity) -> None: ...


class RelationshipStore(Protocol):
    def save_relationship(
        self,
        relationship: Relationship,
        *,
        metadata: dict[str, str] | None = None,
        provenance: list[tuple[str, UUID]] | None = None,
    ) -> None: ...

    def find_relationships(
        self,
        *,
        source_id: UUID | None = None,
        target_id: UUID | None = None,
        relationship_type: str | None = None,
    ) -> list[Relationship]: ...


class ObservationStore(Protocol):
    def save_observation(
        self,
        observation: Observation,
        *,
        investigation_ids: tuple[UUID, ...] = (),
    ) -> None: ...

    def find_git_observation(
        self,
        repository_id: str,
        repository_state: str,
    ) -> UUID | None: ...


@dataclass(frozen=True, slots=True)
class GitChangedFile:
    path: str
    change_type: str
    old_path: str | None = None
    new_path: str | None = None


@dataclass(frozen=True, slots=True)
class GitObservationResult:
    observation_id: UUID
    repository_id: str
    repository_state: str
    commit_sha: str
    branch: str | None
    detached: bool
    working_tree_status: tuple[str, ...]
    changed_files: tuple[GitChangedFile, ...]
    reused_existing_observation: bool


class GitObserver:
    """Observe only the current checkout/ref state; never traverse Git history."""

    def __init__(
        self,
        repository_root: Path,
        entity_store: EntityStore,
        relationship_store: RelationshipStore,
        observation_store: ObservationStore,
    ) -> None:
        self.repository_root = Path(repository_root).expanduser().resolve()
        self.entity_store = entity_store
        self.relationship_store = relationship_store
        self.observation_store = observation_store

    def observe(self) -> GitObservationResult:
        if not (self.repository_root / ".git").exists():
            self._run(["rev-parse", "--git-dir"])  # raises a clear Git error
        commit_sha = self._run(["rev-parse", "HEAD"]).strip()
        branch_result = self._run(["symbolic-ref", "--quiet", "--short", "HEAD"], allow_failure=True)
        branch = branch_result.strip() or None
        detached = branch is None
        status = self._run(["status", "--porcelain=v1", "--untracked-files=all"])
        changed_files = self._parse_status(status)
        message = self._run(["log", "-1", "--format=%B"]).rstrip("\n")

        repository_id = str(self.repository_root)
        state_payload = {
            "commit_sha": commit_sha,
            "branch": branch,
            "detached": detached,
            "status": list(status.splitlines()),
            "changed_files": [
                {
                    "path": item.path,
                    "change_type": item.change_type,
                    "old_path": item.old_path,
                    "new_path": item.new_path,
                }
                for item in changed_files
            ],
        }
        repository_state = hashlib.sha256(
            json.dumps(state_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        existing_observation_id = self.observation_store.find_git_observation(
            repository_id,
            repository_state,
        )
        if existing_observation_id is not None:
            return GitObservationResult(
                observation_id=existing_observation_id,
                repository_id=repository_id,
                repository_state=repository_state,
                commit_sha=commit_sha,
                branch=branch,
                detached=detached,
                working_tree_status=tuple(status.splitlines()),
                changed_files=changed_files,
                reused_existing_observation=True,
            )

        run_id = uuid5(NAMESPACE_URL, f"context-engine:git-observation:{repository_id}:{repository_state}")
        observation = Observation(
            content=json.dumps(
                {
                    "commit_sha": commit_sha,
                    "branch": branch,
                    "detached": detached,
                    "working_tree_status": list(status.splitlines()),
                    "changed_files": state_payload["changed_files"],
                    "commit_message": message,
                },
                sort_keys=True,
                separators=(",", ":"),
            ),
            observer_type="git",
            provenance=(
                Provenance(
                    source_type="git_observer",
                    source_id=str(run_id),
                    repository_id=repository_id,
                    repository_state=repository_state,
                ),
            ),
            id=run_id,
        )
        self.observation_store.save_observation(observation)

        commit_entity = Entity(
            entity_type="git_commit",
            id=uuid5(NAMESPACE_URL, f"context-engine:git-commit:{commit_sha}"),
            attributes={
                "commit_sha": commit_sha,
                "repository_id": repository_id,
                "commit_message": message,
            },
        )
        self.entity_store.save_entity(commit_entity)

        if branch is not None:
            branch_entity = Entity(
                entity_type="git_branch",
                id=uuid5(NAMESPACE_URL, f"context-engine:git-branch:{repository_id}:{branch}"),
                attributes={"name": branch, "repository_id": repository_id},
            )
            self.entity_store.save_entity(branch_entity)
            self._save_relationship(branch_entity.id, "points_to", commit_entity.id, observation.id)

        for changed in changed_files:
            target_path = changed.new_path or changed.path
            file_id = self._find_file_entity(target_path)
            if file_id is not None:
                self._save_relationship(commit_entity.id, "changed_file", file_id, observation.id)
            if changed.old_path and changed.new_path:
                old_id = self._find_file_entity(changed.old_path)
                if old_id is not None:
                    self._save_relationship(commit_entity.id, "changed_file", old_id, observation.id, {"path_role": "old"})
                if file_id is not None:
                    self._save_relationship(commit_entity.id, "changed_file", file_id, observation.id, {"path_role": "new"})

        return GitObservationResult(
            observation_id=observation.id,
            repository_id=repository_id,
            repository_state=repository_state,
            commit_sha=commit_sha,
            branch=branch,
            detached=detached,
            working_tree_status=tuple(status.splitlines()),
            changed_files=changed_files,
            reused_existing_observation=False,
        )

    def _find_file_entity(self, relative_path: str) -> UUID | None:
        normalized = str(PurePosixPath(relative_path))
        finder = getattr(self.entity_store, "find_entities", None)
        if finder is None:
            return None
        matches = finder(entity_type="file", attribute_key="path", attribute_value=normalized)
        return matches[0].id if matches else None

    def _save_relationship(
        self,
        source_id: UUID,
        relationship_type: str,
        target_id: UUID,
        observation_id: UUID,
        metadata: dict[str, str] | None = None,
    ) -> None:
        existing = self.relationship_store.find_relationships(
            source_id=source_id, target_id=target_id, relationship_type=relationship_type
        )
        if existing:
            return
        relationship = Relationship(
            source_id=source_id,
            relationship_type=relationship_type,
            target_id=target_id,
            id=uuid5(
                NAMESPACE_URL,
                f"context-engine:{relationship_type}:{source_id}:{target_id}:{metadata or {}}",
            ),
        )
        self.relationship_store.save_relationship(
            relationship,
            metadata=metadata,
            provenance=[("observation", observation_id)],
        )

    def _run(self, args: list[str], *, allow_failure: bool = False) -> str:
        try:
            completed = subprocess.run(
                ["git", *args],
                cwd=self.repository_root,
                check=not allow_failure,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise GitObservationError(f"git command failed: {' '.join(args)}: {exc}") from exc
        if completed.returncode != 0 and not allow_failure:
            detail = completed.stderr.strip() or completed.stdout.strip() or "unknown Git error"
            raise GitObservationError(f"git command failed: git {' '.join(args)}: {detail}")
        return completed.stdout

    @staticmethod
    def _parse_status(output: str) -> tuple[GitChangedFile, ...]:
        changes: list[GitChangedFile] = []
        for line in output.splitlines():
            if len(line) < 3:
                continue
            code = line[:2]
            value = line[3:]
            if "->" in value and code[0] in "RC" or "->" in value and code[1] in "RC":
                old_path, new_path = [part.strip() for part in value.split("->", 1)]
                changes.append(GitChangedFile(new_path, "renamed", old_path, new_path))
                continue
            path = value.strip()
            change_type = {
                "A": "added",
                "M": "modified",
                "D": "deleted",
                "R": "renamed",
                "C": "copied",
                "?": "untracked",
            }.get(code[0] if code[0] != " " else code[1], "changed")
            changes.append(GitChangedFile(path=path, change_type=change_type))
        return tuple(changes)
