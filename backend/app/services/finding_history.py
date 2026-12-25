"""Serialize imported finding decisions. No import or absence of evidence closes an issue."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Finding, FindingTransition, ImportBatch, ImportObservation, User
from app.models.enums import AuditResult, FindingStatus
from app.schemas.import_batch import FindingDecision, FindingHistoryEvent
from app.services.audit import AuditService
from app.services.correlation import observation_identity
from app.services.evidence import state

S = FindingStatus
_ALLOWED = {
    S.OPEN: {S.FIXED, S.ACCEPTED_RISK},
    S.REGRESSED: {S.FIXED, S.ACCEPTED_RISK},
    S.FIXED: {S.REGRESSED},
    S.ACCEPTED_RISK: {S.OPEN},
}
_REASONS = {
    S.OPEN: {"acceptance_withdrawn"},
    S.FIXED: {"remediation_verified"},
    S.ACCEPTED_RISK: {"temporary_exception", "compensating_controls"},
    S.REGRESSED: {"issue_reproduced"},
}


def now() -> datetime:
    return datetime.now(UTC)


async def _locked(db: AsyncSession, project_id: UUID, finding_id: UUID) -> Finding:
    row = await db.scalar(
        select(Finding)
        .where(
            Finding.project_id == project_id,
            Finding.id == finding_id,
            Finding.scan_job_id.is_(None),
            select(ImportObservation.batch_id)
            .where(
                ImportObservation.finding_id == Finding.id,
                ImportObservation.project_id == project_id,
            )
            .exists(),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise HTTPException(404, "Imported finding not found")
    return row


async def _append(
    db: AsyncSession,
    finding: Finding,
    *,
    actor: User | None,
    target: FindingStatus,
    rationale: str,
    batch_id: UUID,
    version: str | None,
    deadline: datetime | None,
) -> FindingTransition:
    revision = finding.status_revision + 1
    audit = await AuditService.record(
        db,
        actor_id=actor.id if actor else None,
        actor_email=actor.email if actor else "system",
        action="finding.status_changed",
        target=str(finding.id),
        ip="withheld",
        result=AuditResult.SUCCESS,
        details={
            "project_id": str(finding.project_id),
            "finding_revision": revision,
            "finding_batch_id": str(batch_id),
            "finding_from": finding.status.value,
            "finding_to": target.value,
        },
    )
    if deadline is not None and deadline <= audit.timestamp:
        raise HTTPException(422, "Acceptance must expire in the future")
    event = FindingTransition(
        finding_id=finding.id,
        project_id=finding.project_id,
        revision=revision,
        actor_id=audit.actor_id,
        audit_id=audit.id,
        timestamp=audit.timestamp,
        from_status=finding.status,
        to_status=target,
        confidence=finding.confidence,
        rationale=rationale,
        reviewed=actor is not None,
        batch_id=batch_id,
        affected_version=version,
        expires_at=deadline,
    )
    db.add(event)
    # The database checks the matching append before the current state can change.
    await db.flush()
    finding.status = target
    finding.regressed = target == S.REGRESSED
    finding.risk_expires_at = deadline
    finding.status_revision = revision
    await db.flush()
    return event


def _due(row: Finding) -> bool:
    return (
        row.status == S.ACCEPTED_RISK
        and row.risk_expires_at is not None
        and row.risk_expires_at <= now()
    )


async def expire_due(db: AsyncSession, rows: list[Finding]) -> None:
    # Lock all due rows in the same order before taking the shared audit chain lock.
    due = [
        await _locked(db, r.project_id, r.id) for r in sorted(rows, key=lambda f: f.id) if _due(r)
    ]
    for finding in due:
        if not _due(finding):
            continue
        previous = await db.get(FindingTransition, (finding.id, finding.status_revision))
        if previous is None:
            raise HTTPException(409, "Acceptance history unavailable")
        await _append(
            db,
            finding,
            actor=None,
            target=S.OPEN,
            rationale="acceptance_expired",
            batch_id=previous.batch_id,
            version=previous.affected_version,
            deadline=None,
        )
    if due:
        await db.commit()


async def decide(
    db: AsyncSession, project_id: UUID, finding_id: UUID, actor: User, decision: FindingDecision
) -> FindingHistoryEvent:
    finding = await _locked(db, project_id, finding_id)
    if _due(finding):
        await expire_due(db, [finding])
        raise HTTPException(409, "Acceptance expired. Reload the finding.")
    if finding.status_revision != decision.expected_revision:
        raise HTTPException(409, "Finding changed. Reload before reviewing.")
    if decision.status not in _ALLOWED[finding.status]:
        raise HTTPException(409, "Invalid finding transition")
    if not decision.reviewed or decision.rationale not in _REASONS[decision.status]:
        raise HTTPException(422, "Explicit review and an appropriate reason are required")
    if (decision.status == S.ACCEPTED_RISK) != (decision.expires_at is not None):
        raise HTTPException(422, "A deadline is required only for risk acceptance")
    if decision.expires_at and decision.expires_at <= now():
        raise HTTPException(422, "Acceptance must expire in the future")

    original = (
        await db.scalars(
            select(ImportObservation)
            .where(
                ImportObservation.project_id == project_id,
                ImportObservation.finding_id == finding_id,
            )
            .with_for_update(read=True)
        )
    ).one()
    batch = await db.scalar(
        select(ImportBatch).where(
            ImportBatch.id == decision.batch_id, ImportBatch.project_id == project_id
        )
    )
    if not batch:
        raise HTTPException(404, "Source batch not found")
    if decision.status == S.OPEN:
        prior = await db.get(FindingTransition, (finding.id, finding.status_revision))
        if not prior or prior.batch_id != batch.id:
            raise HTTPException(409, "Acceptance source mismatch")
        version = prior.affected_version
    else:
        if state(original) != "available" or batch.status != "parsed":
            raise HTTPException(409, "Complete, available evidence required")
        if decision.status == S.REGRESSED:
            prior = await db.get(FindingTransition, (finding.id, finding.status_revision))
            if not prior or batch.created_at <= prior.timestamp:
                raise HTTPException(409, "Regression requires a new observation after review")

            def identity(row: ImportObservation, source: str) -> tuple[str, ...] | None:
                rule = row.evidence.get("rule")
                return (
                    observation_identity(source, row.evidence, rule, set())
                    if isinstance(rule, str)
                    else None
                )

            key = identity(original, finding.scanner)
            candidates = await db.scalars(
                select(ImportObservation)
                .where(
                    ImportObservation.project_id == project_id,
                    ImportObservation.batch_id == batch.id,
                    ImportObservation.kind == "issue",
                )
                .with_for_update(read=True)
            )
            if not key or not any(
                state(row) == "available" and identity(row, batch.source) == key
                for row in candidates
            ):
                raise HTTPException(409, "No comparable positive observation")
        elif batch.id != original.batch_id:
            raise HTTPException(409, "Review requires this finding's source batch")
        raw = original.evidence.get("version") or original.evidence.get("source_revision")
        version = raw if isinstance(raw, str) else None
    event = await _append(
        db,
        finding,
        actor=actor,
        target=decision.status,
        rationale=decision.rationale,
        batch_id=batch.id,
        version=version,
        deadline=decision.expires_at,
    )
    result = FindingHistoryEvent.model_validate(event)
    await db.commit()
    return result


async def history(
    db: AsyncSession, project_id: UUID, finding_id: UUID, after: int, limit: int
) -> list[FindingHistoryEvent]:
    finding = await db.scalar(
        select(Finding)
        .join(ImportObservation, ImportObservation.finding_id == Finding.id)
        .where(
            Finding.project_id == project_id,
            ImportObservation.project_id == project_id,
            Finding.id == finding_id,
            Finding.scan_job_id.is_(None),
        )
    )
    if not finding:
        raise HTTPException(404, "Imported finding not found")
    await expire_due(db, [finding])
    events = await db.scalars(
        select(FindingTransition)
        .where(
            FindingTransition.project_id == project_id,
            FindingTransition.finding_id == finding_id,
            FindingTransition.revision > after,
        )
        .order_by(FindingTransition.revision)
        .limit(limit)
    )
    return [FindingHistoryEvent.model_validate(row) for row in events]
