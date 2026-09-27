"""Deterministic filesystem observer for repository structure."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from context_engine.domain import Entity, Evidence, Observation, Provenance, Relationship

DEFAULT_EXCLUSIONS = frozenset(
    {
        ".agent",
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        "venv",
        "node_modules",
        "dist",
        "build",
        "coverage",
    }
)
DEFAULT_MAX_HASH_BYTES = 1024 * 1024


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


class EvidenceStore(Protocol):
    def save_evidence(self, evidence: Evidence) -> None: ...


class RepositoryObservationError(RuntimeError):
    """Raised when the repository cannot be observed at all."""


@dataclass(frozen=True, slots=True)
class RepositoryObserverConfig:
    exclusions: frozenset[str] = DEFAULT_EXCLUSIONS
    replace_default_exclusions: bool = False
    max_hash_bytes: int = DEFAULT_MAX_HASH_BYTES

    def __post_init__(self) -> None:
        if self.max_hash_bytes < 0:
            raise ValueError("max_hash_bytes must be non-negative")
        if any(not pattern.strip() for pattern in self.exclusions):
            raise ValueError("exclusion patterns must not be empty")


@dataclass(frozen=True, slots=True)
class RepositoryObservationInspection:
    """Deterministic repository state prepared before persistence."""

    repository_id: str
    repository_state: str
    configuration_fingerprint: str
    entries: tuple["_Entry", ...]
    failures: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class RepositoryObservationResult:
    observation_id: UUID
    repository_id: str
    repository_state: str
    entity_ids: tuple[UUID, ...]
    relationship_ids: tuple[UUID, ...]
    failure_evidence_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class _Entry:
    relative_path: str
    kind: str
    name: str
    size: int | None
    modified_at: str | None
    content_hash: str | None
    hash_skipped: bool
    symlink_target: str | None


class RepositoryObserver:
    """Observe repository structure without parsing or interpreting source code."""

    def __init__(
        self,
        repository_root: Path,
        entity_store: EntityStore,
        relationship_store: RelationshipStore,
        observation_store: ObservationStore,
        evidence_store: EvidenceStore,
        *,
        config: RepositoryObserverConfig | None = None,
    ) -> None:
        root = Path(repository_root).expanduser().resolve()
        if not root.exists():
            raise RepositoryObservationError(f"repository path '{root}' does not exist")
        if not root.is_dir():
            raise RepositoryObservationError(f"repository path '{root}' is not a directory")
        self.repository_root = root
        self.entity_store = entity_store
        self.relationship_store = relationship_store
        self.observation_store = observation_store
        self.evidence_store = evidence_store
        self.config = config or RepositoryObserverConfig()

    def inspect(self) -> RepositoryObservationInspection:
        entries, failures = self._discover()
        return RepositoryObservationInspection(
            repository_id=str(self.repository_root),
            repository_state=self._state_hash(entries, failures),
            configuration_fingerprint=self.configuration_fingerprint(),
            entries=tuple(entries),
            failures=tuple(failures),
        )

    def observe(
        self,
        *,
        inspection: RepositoryObservationInspection | None = None,
    ) -> RepositoryObservationResult:
        run_id = uuid4()
        inspection = inspection or self.inspect()
        entries = list(inspection.entries)
        failures = list(inspection.failures)
        repository_id = inspection.repository_id
        repository_state = inspection.repository_state
        observation = Observation(
            content=(
                f"repository observation discovered {len(entries)} entries "
                f"with {len(failures)} observation failures"
            ),
            observer_type="repository",
            provenance=(
                Provenance(
                    source_type="repository_observer",
                    source_id=str(run_id),
                    repository_id=repository_id,
                    repository_state=repository_state,
                    content_hash=inspection.configuration_fingerprint,
                ),
            ),
        )
        self.observation_store.save_observation(observation)

        root_entry = _Entry(
            relative_path=".",
            kind="repository",
            name=self.repository_root.name or ".",
            size=None,
            modified_at=None,
            content_hash=None,
            hash_skipped=False,
            symlink_target=None,
        )
        all_entries = [root_entry, *entries]
        entities = {
            entry.relative_path: self._entity_for(entry, repository_id)
            for entry in all_entries
        }
        for entity in entities.values():
            self.entity_store.save_entity(entity)

        relationship_ids: list[UUID] = []
        for entry in entries:
            parent = self._parent_path(entry.relative_path)
            relationship = Relationship(
                source_id=entities[parent].id,
                relationship_type="contains",
                target_id=entities[entry.relative_path].id,
                id=uuid5(
                    NAMESPACE_URL,
                    f"context-engine:contains:{repository_id}:{entry.relative_path}",
                ),
            )
            existing = self.relationship_store.find_relationships(
                source_id=relationship.source_id,
                target_id=relationship.target_id,
                relationship_type="contains",
            )
            if existing:
                relationship_ids.append(existing[0].id)
                continue
            self.relationship_store.save_relationship(
                relationship,
                provenance=[("observation", observation.id)],
            )
            relationship_ids.append(relationship.id)

        failure_evidence_ids: list[UUID] = []
        for failure_path, message in failures:
            evidence = Evidence(
                content=f"repository observation could not inspect '{failure_path}': {message}",
                provenance=Provenance(
                    source_type="repository_observer",
                    source_id=str(run_id),
                    repository_id=repository_id,
                    repository_state=repository_state,
                    location=failure_path,
                ),
            )
            self.evidence_store.save_evidence(evidence)
            failure_evidence_ids.append(evidence.id)

        return RepositoryObservationResult(
            observation_id=observation.id,
            repository_id=repository_id,
            repository_state=repository_state,
            entity_ids=tuple(entity.id for entity in entities.values()),
            relationship_ids=tuple(relationship_ids),
            failure_evidence_ids=tuple(failure_evidence_ids),
        )

    def configuration_fingerprint(self) -> str:
        payload = {
            "exclusions": sorted(self.config.exclusions),
            "replace_default_exclusions": self.config.replace_default_exclusions,
            "max_hash_bytes": self.config.max_hash_bytes,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    def _discover(self) -> tuple[list[_Entry], list[tuple[str, str]]]:
        entries: list[_Entry] = []
        failures: list[tuple[str, str]] = []
        stack = [self.repository_root]

        while stack:
            directory = stack.pop()
            try:
                children = sorted(os.scandir(directory), key=lambda item: item.name)
            except OSError as exc:
                failures.append((self._relative(directory), str(exc)))
                continue

            for child in children:
                relative = self._relative(Path(child.path))
                try:
                    if self._is_excluded(relative):
                        continue

                    if child.is_symlink():
                        entries.append(
                            _Entry(
                                relative,
                                "symlink",
                                child.name,
                                None,
                                None,
                                None,
                                False,
                                os.readlink(child.path),
                            )
                        )
                        continue

                    if child.is_dir(follow_symlinks=False):
                        stat = child.stat(follow_symlinks=False)
                        entries.append(
                            _Entry(
                                relative,
                                "directory",
                                child.name,
                                None,
                                self._timestamp(stat.st_mtime_ns),
                                None,
                                False,
                                None,
                            )
                        )
                        stack.append(Path(child.path))
                        continue

                    stat = child.stat(follow_symlinks=False)
                    digest = None
                    skipped = False
                    if self.config.max_hash_bytes > 0 and stat.st_size <= self.config.max_hash_bytes:
                        digest = self._hash_file(Path(child.path))
                    elif stat.st_size > self.config.max_hash_bytes:
                        skipped = True
                    entries.append(
                        _Entry(
                            relative,
                            "file",
                            child.name,
                            stat.st_size,
                            self._timestamp(stat.st_mtime_ns),
                            digest,
                            skipped,
                            None,
                        )
                    )
                except OSError as exc:
                    failures.append((relative, str(exc)))

        entries.sort(key=lambda entry: entry.relative_path)
        return entries, failures

    def _entity_for(self, entry: _Entry, repository_id: str) -> Entity:
        attributes: dict[str, str] = {
            "path": entry.relative_path,
            "name": entry.name,
            "kind": entry.kind,
            "repository_id": repository_id,
        }
        if entry.size is not None:
            attributes["size_bytes"] = str(entry.size)
        if entry.modified_at is not None:
            attributes["modified_at"] = entry.modified_at
        if entry.content_hash is not None:
            attributes["content_hash"] = entry.content_hash
        if entry.hash_skipped:
            attributes["content_hash_skipped"] = "true"
        if entry.symlink_target is not None:
            attributes["symlink_target"] = entry.symlink_target

        return Entity(
            entity_type=entry.kind,
            id=self._entity_id(repository_id, entry.relative_path),
            attributes=attributes,
        )

    @staticmethod
    def _entity_id(repository_id: str, relative_path: str) -> UUID:
        return uuid5(
            NAMESPACE_URL,
            f"context-engine:repository:{repository_id}:path:{relative_path}",
        )

    def _is_excluded(self, relative_path: str) -> bool:
        patterns = self.config.exclusions
        if not self.config.replace_default_exclusions:
            patterns = DEFAULT_EXCLUSIONS | patterns
        path = PurePosixPath(relative_path)
        return any(
            fnmatch.fnmatchcase(relative_path, pattern)
            or any(fnmatch.fnmatchcase(part, pattern) for part in path.parts)
            or path.match(pattern)
            for pattern in patterns
        )

    @staticmethod
    def _parent_path(relative_path: str) -> str:
        parent = str(PurePosixPath(relative_path).parent)
        return "." if parent == "" else parent

    def _relative(self, path: Path) -> str:
        relative = path.relative_to(self.repository_root)
        return str(PurePosixPath(relative.as_posix()))

    @staticmethod
    def _timestamp(value: int) -> str:
        return datetime.fromtimestamp(value / 1_000_000_000, tz=timezone.utc).isoformat()

    @staticmethod
    def _hash_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _state_hash(
        entries: list[_Entry],
        failures: list[tuple[str, str]],
    ) -> str:
        digest = hashlib.sha256()
        for entry in entries:
            digest.update(
                "|".join(
                    (
                        entry.relative_path,
                        entry.kind,
                        entry.name,
                        "" if entry.size is None else str(entry.size),
                        entry.modified_at or "",
                        entry.content_hash or "",
                        "hash-skipped" if entry.hash_skipped else "",
                        entry.symlink_target or "",
                    )
                ).encode()
            )
            digest.update(b"\n")
        for path, message in failures:
            digest.update(f"failure|{path}|{message}\n".encode())
        return digest.hexdigest()
