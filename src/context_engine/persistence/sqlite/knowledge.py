"""SQLite persistence for investigation knowledge state."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from uuid import UUID

from context_engine.domain import (
    Entity, Evidence, Finding, FindingStatus, FindingStatusChange, Provenance, Relationship,
)
from context_engine.domain.knowledge import (
    ActionStatus,
    InvestigationAction,
    InvestigationContextSnapshot,
    InvestigationQuestion,
    KnowledgeCategory,
    KnowledgeItem,
    KnowledgeStateChange,
    QuestionStatus,
    SnapshotBudget,
)
from context_engine.persistence.sqlite.database import SQLiteDatabase
from context_engine.persistence.sqlite.graph import SQLiteGraphRepository


def _uuid(value: UUID) -> str:
    return str(value)


def _parse_uuid(value: str) -> UUID:
    return UUID(value)


def _timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


_REF_TARGET_COLUMNS = {
    "knowledge_evidence": "evidence_id",
    "knowledge_findings": "finding_id",
    "knowledge_history_evidence": "evidence_id",
    "knowledge_history_findings": "finding_id",
    "question_evidence": "evidence_id",
    "question_findings": "finding_id",
    "question_knowledge": "knowledge_id",
    "action_evidence": "evidence_id",
    "action_findings": "finding_id",
}


class SQLiteInvestigationKnowledgeRepository:
    """Persist investigation knowledge while retaining bounded retrieval APIs."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self.database = database

    def save_knowledge(self, item: KnowledgeItem) -> None:
        with self.database.transaction() as connection:
            self._require_investigation(connection, item.investigation_id)
            self._require_refs(connection, item.evidence_ids, "evidence", "evidence")
            self._require_refs(connection, item.finding_ids, "finding", "finding")
            connection.execute(
                """
                INSERT INTO investigation_knowledge
                    (id, investigation_id, category, statement, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (_uuid(item.id), _uuid(item.investigation_id), item.category.value, item.statement, _iso(item.created_at)),
            )
            self._insert_refs(connection, "knowledge_evidence", "knowledge_id", item.id, item.evidence_ids)
            self._insert_refs(connection, "knowledge_findings", "knowledge_id", item.id, item.finding_ids)
            self._append_state_change(
                connection,
                KnowledgeStateChange(
                    knowledge_id=item.id,
                    investigation_id=item.investigation_id,
                    prior_category=None,
                    new_category=item.category,
                    changed_at=item.created_at,
                    evidence_ids=item.evidence_ids,
                    finding_ids=item.finding_ids,
                ),
            )

    def change_knowledge_state(
        self,
        knowledge_id: UUID,
        category: KnowledgeCategory,
        *,
        evidence_ids: tuple[UUID, ...] = (),
        finding_ids: tuple[UUID, ...] = (),
    ) -> KnowledgeItem:
        if not isinstance(category, KnowledgeCategory):
            raise ValueError("category must be a KnowledgeCategory")
        with self.database.transaction(immediate=True) as connection:
            row = connection.execute(
                """
                SELECT investigation_id, statement, created_at, category
                FROM investigation_knowledge WHERE id = ?
                """,
                (_uuid(knowledge_id),),
            ).fetchone()
            if row is None:
                raise ValueError(f"unknown knowledge item: {knowledge_id}")
            investigation_id = _parse_uuid(row[0])
            if category is KnowledgeCategory.FACT and not evidence_ids:
                raise ValueError("facts require at least one supporting evidence reference")
            self._require_refs(connection, evidence_ids, "evidence", "evidence")
            self._require_refs(connection, finding_ids, "finding", "finding")
            changed_at = datetime.now(timezone.utc)
            current = KnowledgeItem(
                id=knowledge_id,
                investigation_id=investigation_id,
                category=category,
                statement=row[1],
                created_at=_timestamp(row[2]),
                evidence_ids=evidence_ids,
                finding_ids=finding_ids,
            )
            self._append_state_change(
                connection,
                KnowledgeStateChange(
                    knowledge_id=knowledge_id,
                    investigation_id=investigation_id,
                    prior_category=KnowledgeCategory(row[3]),
                    new_category=category,
                    changed_at=changed_at,
                    evidence_ids=evidence_ids,
                    finding_ids=finding_ids,
                ),
            )
            connection.execute(
                """
                UPDATE investigation_knowledge
                SET category = ?
                WHERE id = ?
                """,
                (category.value, _uuid(knowledge_id)),
            )
            self._replace_refs(connection, "knowledge_evidence", "knowledge_id", knowledge_id, evidence_ids)
            self._replace_refs(connection, "knowledge_findings", "knowledge_id", knowledge_id, finding_ids)
            return current

    def get_knowledge(self, knowledge_id: UUID) -> KnowledgeItem | None:
        with self.database.read() as connection:
            row = connection.execute(
                """
                SELECT id, investigation_id, category, statement, created_at
                FROM investigation_knowledge WHERE id = ?
                """,
                (_uuid(knowledge_id),),
            ).fetchone()
            if row is None:
                return None
            return self._knowledge_from_row(connection, row)

    def knowledge_history(self, knowledge_id: UUID) -> tuple[KnowledgeStateChange, ...]:
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT id, knowledge_id, investigation_id, prior_category, new_category,
                       changed_at
                FROM investigation_knowledge_history
                WHERE knowledge_id = ? ORDER BY changed_at, id
                """,
                (_uuid(knowledge_id),),
            ).fetchall()
            result = []
            for row in rows:
                evidence = self._refs(connection, "knowledge_history_evidence", "history_id", row[0])
                findings = self._refs(connection, "knowledge_history_findings", "history_id", row[0])
                result.append(
                    KnowledgeStateChange(
                        id=_parse_uuid(row[0]),
                        knowledge_id=_parse_uuid(row[1]),
                        investigation_id=_parse_uuid(row[2]),
                        prior_category=KnowledgeCategory(row[3]) if row[3] else None,
                        new_category=KnowledgeCategory(row[4]),
                        changed_at=_timestamp(row[5]),
                        evidence_ids=evidence,
                        finding_ids=findings,
                    )
                )
            return tuple(result)

    def save_question(self, question: InvestigationQuestion) -> None:
        with self.database.transaction() as connection:
            self._require_investigation(connection, question.investigation_id)
            self._require_refs(connection, question.evidence_ids, "evidence", "evidence")
            self._require_refs(connection, question.finding_ids, "finding", "finding")
            self._require_refs(connection, question.knowledge_ids, "knowledge", "knowledge")
            connection.execute(
                """
                INSERT INTO investigation_questions
                    (id, investigation_id, text, status, created_at, resolved_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    _uuid(question.id),
                    _uuid(question.investigation_id),
                    question.text,
                    question.status.value,
                    _iso(question.created_at),
                    _iso(question.resolved_at) if question.resolved_at else None,
                ),
            )
            self._insert_refs(connection, "question_evidence", "question_id", question.id, question.evidence_ids)
            self._insert_refs(connection, "question_findings", "question_id", question.id, question.finding_ids)
            self._insert_refs(connection, "question_knowledge", "question_id", question.id, question.knowledge_ids)

    def resolve_question(
        self,
        question_id: UUID,
        *,
        evidence_ids: tuple[UUID, ...] = (),
        finding_ids: tuple[UUID, ...] = (),
        knowledge_ids: tuple[UUID, ...] = (),
        resolved_at: datetime | None = None,
    ) -> InvestigationQuestion:
        resolved_at = resolved_at or datetime.now().astimezone()
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                SELECT investigation_id, text, created_at, status
                FROM investigation_questions WHERE id = ?
                """,
                (_uuid(question_id),),
            ).fetchone()
            if row is None:
                raise ValueError(f"unknown question: {question_id}")
            self._require_refs(connection, evidence_ids, "evidence", "evidence")
            self._require_refs(connection, finding_ids, "finding", "finding")
            self._require_refs(connection, knowledge_ids, "knowledge", "knowledge")
            question = InvestigationQuestion(
                id=question_id,
                investigation_id=_parse_uuid(row[0]),
                text=row[1],
                status=QuestionStatus.RESOLVED,
                created_at=_timestamp(row[2]),
                resolved_at=resolved_at,
                evidence_ids=evidence_ids,
                finding_ids=finding_ids,
                knowledge_ids=knowledge_ids,
            )
            connection.execute(
                """
                UPDATE investigation_questions SET status = 'resolved', resolved_at = ?
                WHERE id = ?
                """,
                (_iso(resolved_at), _uuid(question_id)),
            )
            self._replace_refs(connection, "question_evidence", "question_id", question_id, evidence_ids)
            self._replace_refs(connection, "question_findings", "question_id", question_id, finding_ids)
            self._replace_refs(connection, "question_knowledge", "question_id", question_id, knowledge_ids)
            return question

    def get_question(self, question_id: UUID) -> InvestigationQuestion | None:
        with self.database.read() as connection:
            row = connection.execute(
                """
                SELECT id, investigation_id, text, status, created_at, resolved_at
                FROM investigation_questions WHERE id = ?
                """,
                (_uuid(question_id),),
            ).fetchone()
            if row is None:
                return None
            return self._question_from_row(connection, row)

    def open_questions(self, investigation_id: UUID) -> tuple[InvestigationQuestion, ...]:
        return self._questions(investigation_id, "open")

    def facts(self, investigation_id: UUID) -> tuple[KnowledgeItem, ...]:
        return self._knowledge_by_category(investigation_id, KnowledgeCategory.FACT)

    def hypotheses(self, investigation_id: UUID) -> tuple[KnowledgeItem, ...]:
        return self._knowledge_by_category(investigation_id, KnowledgeCategory.HYPOTHESIS)

    def unknowns(self, investigation_id: UUID) -> tuple[KnowledgeItem, ...]:
        return self._knowledge_by_category(investigation_id, KnowledgeCategory.UNKNOWN)

    def save_finding(self, finding: Finding, *, investigation_id: UUID) -> None:
        if finding.investigation_id is not None and finding.investigation_id != investigation_id:
            raise ValueError("finding investigation does not match association")
        with self.database.transaction(immediate=True) as connection:
            self._require_investigation(connection, investigation_id)
            self._require_refs(connection, finding.evidence_ids, "evidence", "evidence")
            self._require_refs(connection, finding.observation_ids, "observations", "observation")
            connection.execute(
                """
                INSERT INTO findings (id, statement, explanation, status, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (_uuid(finding.id), finding.statement, finding.explanation, finding.status.value, _iso(finding.created_at)),
            )
            for observation_id in finding.observation_ids:
                connection.execute(
                    """
                    INSERT INTO finding_support (finding_id, support_type, support_id)
                    VALUES (?, 'observation', ?)
                    """,
                    (_uuid(finding.id), _uuid(observation_id)),
                )
            for evidence_id in finding.evidence_ids:
                connection.execute(
                    """
                    INSERT INTO finding_support (finding_id, support_type, support_id)
                    VALUES (?, 'evidence', ?)
                    """,
                    (_uuid(finding.id), _uuid(evidence_id)),
                )
            connection.execute(
                "INSERT INTO investigation_findings (investigation_id, finding_id) VALUES (?, ?)",
                (_uuid(investigation_id), _uuid(finding.id)),
            )
            self._append_finding_status(
                connection,
                FindingStatusChange(
                    finding_id=finding.id,
                    new_status=finding.status,
                    prior_status=None,
                    changed_at=finding.created_at,
                    evidence_ids=finding.evidence_ids,
                ),
            )

    def get_finding(self, finding_id: UUID) -> Finding | None:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT id, statement, explanation, status, created_at FROM findings WHERE id = ?",
                (_uuid(finding_id),),
            ).fetchone()
            if row is None:
                return None
            return self._finding_from_row(connection, row)

    def findings_by_status(
        self, investigation_id: UUID, status: FindingStatus
    ) -> tuple[Finding, ...]:
        if not isinstance(status, FindingStatus):
            raise ValueError("status must be a FindingStatus")
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT f.id, f.statement, f.explanation, f.status, f.created_at
                FROM findings f
                JOIN investigation_findings i ON i.finding_id = f.id
                WHERE i.investigation_id = ? AND f.status = ?
                ORDER BY f.created_at, f.id
                """,
                (_uuid(investigation_id), status.value),
            ).fetchall()
            return tuple(self._finding_from_row(connection, row) for row in rows)

    def change_finding_status(
        self,
        finding_id: UUID,
        status: FindingStatus,
        *,
        evidence_ids: tuple[UUID, ...],
    ) -> Finding:
        if not isinstance(status, FindingStatus):
            raise ValueError("status must be a FindingStatus")
        if not evidence_ids:
            raise ValueError("finding status changes require supporting evidence")
        with self.database.transaction(immediate=True) as connection:
            row = connection.execute(
                "SELECT id, statement, explanation, status, created_at FROM findings WHERE id = ?",
                (_uuid(finding_id),),
            ).fetchone()
            if row is None:
                raise ValueError(f"unknown finding: {finding_id}")
            self._require_refs(connection, evidence_ids, "evidence", "evidence")
            prior = FindingStatus(row[3])
            changed_at = datetime.now(timezone.utc)
            self._append_finding_status(
                connection,
                FindingStatusChange(
                    finding_id=finding_id,
                    new_status=status,
                    prior_status=prior,
                    changed_at=changed_at,
                    evidence_ids=evidence_ids,
                ),
            )
            connection.execute(
                "UPDATE findings SET status = ? WHERE id = ?",
                (status.value, _uuid(finding_id)),
            )
            return self._finding_from_row(connection, row[:3] + (status.value, row[4]))

    def finding_status_history(self, finding_id: UUID) -> tuple[FindingStatusChange, ...]:
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT id, finding_id, prior_status, new_status, changed_at
                FROM finding_status_history
                WHERE finding_id = ? ORDER BY changed_at, id
                """,
                (_uuid(finding_id),),
            ).fetchall()
            return tuple(
                FindingStatusChange(
                    id=_parse_uuid(row[0]),
                    finding_id=_parse_uuid(row[1]),
                    prior_status=FindingStatus(row[2]) if row[2] else None,
                    new_status=FindingStatus(row[3]),
                    changed_at=_timestamp(row[4]),
                    evidence_ids=self._finding_status_evidence(connection, row[0]),
                )
                for row in rows
            )

    def add_finding_relationship(
        self,
        source_finding_id: UUID,
        relationship_type: str,
        target_id: UUID,
        *,
        target_kind: str,
        evidence_ids: tuple[UUID, ...] = (),
    ) -> Relationship:
        if target_kind not in {"finding", "knowledge", "question"}:
            raise ValueError("target_kind must be finding, knowledge, or question")
        if not relationship_type.strip():
            raise ValueError("relationship_type must not be empty")
        with self.database.transaction() as connection:
            self._require_row(connection, "findings", source_finding_id, "finding")
            target_table = {
                "finding": "findings",
                "knowledge": "investigation_knowledge",
                "question": "investigation_questions",
            }[target_kind]
            self._require_row(connection, target_table, target_id, target_kind)
            self._require_refs(connection, evidence_ids, "evidence", "evidence")
        self._ensure_graph_entity(source_finding_id, "finding", None, None)
        self._ensure_graph_entity(target_id, target_kind, None, None)
        relationship = Relationship(
            source_id=source_finding_id,
            relationship_type=relationship_type,
            target_id=target_id,
        )
        SQLiteGraphRepository(self.database).save_relationship(
            relationship,
            provenance=[("evidence", evidence_id) for evidence_id in evidence_ids],
        )
        return relationship

    def associate_finding(self, investigation_id: UUID, finding_id: UUID) -> None:
        with self.database.transaction() as connection:
            self._require_investigation(connection, investigation_id)
            self._require_row(connection, "findings", finding_id, "finding")
            connection.execute(
                """
                INSERT INTO investigation_findings (investigation_id, finding_id)
                VALUES (?, ?)
                """,
                (_uuid(investigation_id), _uuid(finding_id)),
            )

    def findings(self, investigation_id: UUID) -> tuple[Finding, ...]:
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT f.id, f.statement, f.explanation, f.status, f.created_at
                FROM findings f
                JOIN investigation_findings i ON i.finding_id = f.id
                WHERE i.investigation_id = ?
                ORDER BY f.created_at, f.id
                """,
                (_uuid(investigation_id),),
            ).fetchall()
            result = []
            for row in rows:
                support = connection.execute(
                    """
                    SELECT support_type, support_id FROM finding_support
                    WHERE finding_id = ? ORDER BY support_type, support_id
                    """,
                    (row[0],),
                ).fetchall()
                result.append(
                    Finding(
                        id=_parse_uuid(row[0]),
                        statement=row[1],
                        explanation=row[2],
                        status=FindingStatus(row[3]),
                        created_at=_timestamp(row[4]),
                        investigation_id=investigation_id,
                        observation_ids=tuple(_parse_uuid(v) for k, v in support if k == "observation"),
                        evidence_ids=tuple(_parse_uuid(v) for k, v in support if k == "evidence"),
                    )
                )
            return tuple(result)

    def supporting_evidence(self, investigation_id: UUID) -> tuple[Evidence, ...]:
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT e.id, e.captured_at, e.content
                FROM evidence e
                JOIN knowledge_evidence ke ON ke.evidence_id = e.id
                JOIN investigation_knowledge k ON k.id = ke.knowledge_id
                WHERE k.investigation_id = ?
                UNION
                SELECT DISTINCT e.id, e.captured_at, e.content
                FROM evidence e
                JOIN finding_support fs ON fs.support_type = 'evidence' AND fs.support_id = e.id
                JOIN investigation_findings i ON i.finding_id = fs.finding_id
                WHERE i.investigation_id = ?
                ORDER BY captured_at, id
                """,
                (_uuid(investigation_id), _uuid(investigation_id)),
            ).fetchall()
            return tuple(self._evidence_from_row(connection, row) for row in rows)

    def save_action(self, action: InvestigationAction) -> None:
        with self.database.transaction() as connection:
            self._require_investigation(connection, action.investigation_id)
            self._require_refs(connection, action.evidence_ids, "evidence", "evidence")
            self._require_refs(connection, action.finding_ids, "finding", "finding")
            connection.execute(
                """
                INSERT INTO investigation_actions
                    (id, investigation_id, action_type, started_at, completed_at,
                     status, outcome)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _uuid(action.id),
                    _uuid(action.investigation_id),
                    action.action_type,
                    _iso(action.started_at),
                    _iso(action.completed_at) if action.completed_at else None,
                    action.status.value,
                    action.outcome,
                ),
            )
            self._insert_action_provenance(connection, action)
            self._insert_refs(connection, "action_evidence", "action_id", action.id, action.evidence_ids)
            self._insert_refs(connection, "action_findings", "action_id", action.id, action.finding_ids)

    def actions(
        self,
        investigation_id: UUID,
        *,
        completed_only: bool = False,
        limit: int = 20,
    ) -> tuple[InvestigationAction, ...]:
        if limit <= 0:
            raise ValueError("limit must be greater than zero")
        with self.database.read() as connection:
            where = "AND a.status IN ('completed', 'failed')" if completed_only else ""
            rows = connection.execute(
                f"""
                SELECT a.id, a.investigation_id, a.action_type, a.started_at,
                       a.completed_at, a.status, a.outcome
                FROM investigation_actions a
                WHERE a.investigation_id = ? {where}
                ORDER BY COALESCE(a.completed_at, a.started_at) DESC, a.id DESC
                LIMIT ?
                """,
                (_uuid(investigation_id), limit),
            ).fetchall()
            return tuple(self._action_from_row(connection, row) for row in rows)

    def snapshot(
        self,
        investigation_id: UUID,
        *,
        budget: SnapshotBudget = SnapshotBudget(),
    ) -> InvestigationContextSnapshot:
        if budget.max_records <= 0:
            raise ValueError("snapshot budget must be greater than zero")
        groups = [
            list(self.facts(investigation_id)),
            list(self.hypotheses(investigation_id)),
            list(self.unknowns(investigation_id)),
            list(self.open_questions(investigation_id)),
            list(self.findings(investigation_id)),
            list(self.supporting_evidence(investigation_id)),
            list(self.actions(investigation_id, limit=budget.max_records)),
        ]
        selected: list[list] = [[] for _ in groups]
        remaining = budget.max_records
        for index, group in enumerate(groups):
            take = min(len(group), remaining)
            selected[index] = group[:take]
            remaining -= take
            if remaining == 0:
                break
        return InvestigationContextSnapshot(
            facts=tuple(selected[0]),
            hypotheses=tuple(selected[1]),
            unknowns=tuple(selected[2]),
            open_questions=tuple(selected[3]),
            findings=tuple(item.id for item in selected[4]),
            evidence=tuple(item.id for item in selected[5]),
            actions=tuple(selected[6]),
            truncated=any(len(selected[i]) < len(groups[i]) for i in range(len(groups))),
        )

    def _knowledge_by_category(
        self, investigation_id: UUID, category: KnowledgeCategory
    ) -> tuple[KnowledgeItem, ...]:
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT id, investigation_id, category, statement, created_at
                FROM investigation_knowledge
                WHERE investigation_id = ? AND category = ?
                ORDER BY created_at, id
                """,
                (_uuid(investigation_id), category.value),
            ).fetchall()
            return tuple(self._knowledge_from_row(connection, row) for row in rows)

    def _knowledge_from_row(self, connection: sqlite3.Connection, row) -> KnowledgeItem:
        evidence = self._refs(connection, "knowledge_evidence", "knowledge_id", row[0])
        findings = self._refs(connection, "knowledge_findings", "knowledge_id", row[0])
        return KnowledgeItem(
            id=_parse_uuid(row[0]),
            investigation_id=_parse_uuid(row[1]),
            category=KnowledgeCategory(row[2]),
            statement=row[3],
            created_at=_timestamp(row[4]),
            evidence_ids=evidence,
            finding_ids=findings,
        )

    def _questions(self, investigation_id: UUID, status: str) -> tuple[InvestigationQuestion, ...]:
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT id, investigation_id, text, status, created_at, resolved_at
                FROM investigation_questions
                WHERE investigation_id = ? AND status = ?
                ORDER BY created_at, id
                """,
                (_uuid(investigation_id), status),
            ).fetchall()
            return tuple(self._question_from_row(connection, row) for row in rows)

    def _question_from_row(self, connection: sqlite3.Connection, row) -> InvestigationQuestion:
        return InvestigationQuestion(
            id=_parse_uuid(row[0]),
            investigation_id=_parse_uuid(row[1]),
            text=row[2],
            status=QuestionStatus(row[3]),
            created_at=_timestamp(row[4]),
            resolved_at=_timestamp(row[5]) if row[5] else None,
            evidence_ids=self._refs(connection, "question_evidence", "question_id", row[0]),
            finding_ids=self._refs(connection, "question_findings", "question_id", row[0]),
            knowledge_ids=self._refs(connection, "question_knowledge", "question_id", row[0]),
        )

    def _evidence_from_row(self, connection: sqlite3.Connection, row) -> Evidence:
        provenance = connection.execute(
            """
            SELECT source_type, source_id, repository_id, repository_state, location, content_hash
            FROM evidence_provenance
            WHERE evidence_id = ?
            ORDER BY source_type, source_id, repository_id, repository_state, COALESCE(location, '')
            LIMIT 1
            """,
            (row[0],),
        ).fetchone()
        if provenance is None:
            raise RuntimeError(f"evidence {row[0]} has no provenance")
        return Evidence(
            id=_parse_uuid(row[0]),
            captured_at=_timestamp(row[1]),
            content=row[2],
            provenance=Provenance(
                source_type=provenance[0],
                source_id=provenance[1],
                repository_id=provenance[2],
                repository_state=provenance[3],
                location=provenance[4],
                content_hash=provenance[5],
            ),
        )

    def _action_from_row(self, connection: sqlite3.Connection, row) -> InvestigationAction:
        provenance = connection.execute(
            """
            SELECT source_type, source_id, repository_id, repository_state, location, content_hash
            FROM investigation_action_provenance
            WHERE action_id = ?
            """,
            (row[0],),
        ).fetchone()
        if provenance is None:
            raise RuntimeError(f"action {row[0]} has no provenance")
        return InvestigationAction(
            id=_parse_uuid(row[0]),
            investigation_id=_parse_uuid(row[1]),
            action_type=row[2],
            started_at=_timestamp(row[3]),
            completed_at=_timestamp(row[4]) if row[4] else None,
            status=ActionStatus(row[5]),
            outcome=row[6],
            provenance=Provenance(
                source_type=provenance[0],
                source_id=provenance[1],
                repository_id=provenance[2],
                repository_state=provenance[3],
                location=provenance[4],
                content_hash=provenance[5],
            ),
            evidence_ids=self._refs(connection, "action_evidence", "action_id", row[0]),
            finding_ids=self._refs(connection, "action_findings", "action_id", row[0]),
        )

    def _finding_from_row(self, connection: sqlite3.Connection, row) -> Finding:
        support = connection.execute(
            """
            SELECT support_type, support_id FROM finding_support
            WHERE finding_id = ? ORDER BY support_type, support_id
            """,
            (row[0],),
        ).fetchall()
        return Finding(
            id=_parse_uuid(row[0]),
            statement=row[1],
            explanation=row[2],
            status=FindingStatus(row[3]),
            created_at=_timestamp(row[4]),
            observation_ids=tuple(_parse_uuid(v) for k, v in support if k == "observation"),
            evidence_ids=tuple(_parse_uuid(v) for k, v in support if k == "evidence"),
            investigation_id=self._finding_investigation(connection, _parse_uuid(row[0])),
        )

    @staticmethod
    def _finding_investigation(connection: sqlite3.Connection, finding_id: UUID) -> UUID | None:
        row = connection.execute(
            "SELECT investigation_id FROM investigation_findings WHERE finding_id = ? ORDER BY investigation_id LIMIT 1",
            (_uuid(finding_id),),
        ).fetchone()
        return _parse_uuid(row[0]) if row else None

    @staticmethod
    def _append_finding_status(connection: sqlite3.Connection, change: FindingStatusChange) -> None:
        connection.execute(
            """
            INSERT INTO finding_status_history
                (id, finding_id, prior_status, new_status, changed_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                _uuid(change.id), _uuid(change.finding_id),
                change.prior_status.value if change.prior_status else None,
                change.new_status.value, _iso(change.changed_at),
            ),
        )
        for evidence_id in change.evidence_ids:
            connection.execute(
                "INSERT INTO finding_status_evidence (history_id, evidence_id) VALUES (?, ?)",
                (_uuid(change.id), _uuid(evidence_id)),
            )

    @staticmethod
    def _finding_status_evidence(connection: sqlite3.Connection, history_id: str) -> tuple[UUID, ...]:
        rows = connection.execute(
            "SELECT evidence_id FROM finding_status_evidence WHERE history_id = ? ORDER BY evidence_id",
            (history_id,),
        ).fetchall()
        return tuple(_parse_uuid(row[0]) for row in rows)

    @staticmethod
    def _ensure_graph_entity_in_connection(
        connection: sqlite3.Connection,
        entity_id: UUID,
        entity_type: str,
        statement: str | None,
        investigation_id: UUID | None,
    ) -> None:
        import json
        attributes = {}
        if statement is not None:
            attributes["statement"] = statement
        if investigation_id is not None:
            attributes["investigation_id"] = str(investigation_id)
        connection.execute(
            """
            INSERT INTO entities (id, entity_type, created_at, attributes_json)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                entity_type = excluded.entity_type,
                attributes_json = excluded.attributes_json
            """,
            (
                _uuid(entity_id),
                entity_type,
                _iso(datetime.now(timezone.utc)),
                json.dumps(attributes, sort_keys=True, separators=(",", ":")),
            ),
        )

    def _ensure_graph_entity(
        self, entity_id: UUID, entity_type: str, statement: str | None, investigation_id: UUID | None
    ) -> None:
        attributes = {}
        if statement is not None:
            attributes["statement"] = statement
        if investigation_id is not None:
            attributes["investigation_id"] = str(investigation_id)
        SQLiteGraphRepository(self.database).save_entity(
            Entity(entity_type=entity_type, id=entity_id, attributes=attributes)
        )

    @staticmethod
    def _require_investigation(connection: sqlite3.Connection, investigation_id: UUID) -> None:
        if connection.execute(
            "SELECT 1 FROM investigations WHERE id = ?", (_uuid(investigation_id),)
        ).fetchone() is None:
            raise ValueError(f"unknown investigation: {investigation_id}")

    @staticmethod
    def _require_row(connection: sqlite3.Connection, table: str, entity_id: UUID, label: str) -> None:
        if connection.execute(
            f"SELECT 1 FROM {table} WHERE id = ?", (_uuid(entity_id),)
        ).fetchone() is None:
            raise ValueError(f"unknown {label}: {entity_id}")

    def _require_refs(
        self, connection: sqlite3.Connection, ids: tuple[UUID, ...], table: str, label: str
    ) -> None:
        for entity_id in ids:
            self._require_row(connection, table, entity_id, label)

    @staticmethod
    def _insert_refs(
        connection: sqlite3.Connection, table: str, owner_column: str, owner_id: UUID, ids: tuple[UUID, ...]
    ) -> None:
        try:
            target_column = _REF_TARGET_COLUMNS[table]
        except KeyError as exc:
            raise ValueError(f"unsupported reference table: {table}") from exc
        for entity_id in ids:
            connection.execute(
                f"INSERT INTO {table} ({owner_column}, {target_column}) VALUES (?, ?)",
                (_uuid(owner_id), _uuid(entity_id)),
            )

    @staticmethod
    def _replace_refs(
        connection: sqlite3.Connection, table: str, owner_column: str, owner_id: UUID, ids: tuple[UUID, ...]
    ) -> None:
        connection.execute(f"DELETE FROM {table} WHERE {owner_column} = ?", (_uuid(owner_id),))
        SQLiteInvestigationKnowledgeRepository._insert_refs(connection, table, owner_column, owner_id, ids)

    @staticmethod
    def _refs(connection: sqlite3.Connection, table: str, owner_column: str, owner_id) -> tuple[UUID, ...]:
        try:
            target_column = _REF_TARGET_COLUMNS[table]
        except KeyError as exc:
            raise ValueError(f"unsupported reference table: {table}") from exc
        rows = connection.execute(
            f"SELECT {target_column} FROM {table} WHERE {owner_column} = ? ORDER BY {target_column}",
            (_uuid(owner_id),),
        ).fetchall()
        return tuple(_parse_uuid(row[0]) for row in rows)

    @staticmethod
    def _append_state_change(connection: sqlite3.Connection, change: KnowledgeStateChange) -> None:
        connection.execute(
            """
            INSERT INTO investigation_knowledge_history
                (id, knowledge_id, investigation_id, prior_category, new_category, changed_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                _uuid(change.id),
                _uuid(change.knowledge_id),
                _uuid(change.investigation_id),
                change.prior_category.value if change.prior_category else None,
                change.new_category.value,
                _iso(change.changed_at),
            ),
        )
        SQLiteInvestigationKnowledgeRepository._insert_refs(
            connection, "knowledge_history_evidence", "history_id", change.id, change.evidence_ids
        )
        SQLiteInvestigationKnowledgeRepository._insert_refs(
            connection, "knowledge_history_findings", "history_id", change.id, change.finding_ids
        )

    @staticmethod
    def _insert_action_provenance(connection: sqlite3.Connection, action: InvestigationAction) -> None:
        p = action.provenance
        connection.execute(
            """
            INSERT INTO investigation_action_provenance
                (action_id, source_type, source_id, repository_id, repository_state, location, content_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _uuid(action.id), p.source_type, p.source_id, p.repository_id,
                p.repository_state, p.location, p.content_hash,
            ),
        )
