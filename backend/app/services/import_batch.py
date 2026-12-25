"""Store a server-derived, redacted projection only. Never accept client finding IDs."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Select, Text, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.models import Finding, ImportBatch, ImportObservation, User
from app.models.enums import AuditResult, Confidence, Severity
from app.schemas.import_batch import (
    BatchDetail,
    BatchSummary,
    FindingGroup,
    ImportedFinding,
    ImportedFindingDetail,
    StoredObservation,
)
from app.services import evidence as policy
from app.services.audit import AuditService
from app.services.correlation import correlate
from app.services.evidence import Record, project_evidence, public_observation, safe_preview
from app.services.finding_history import expire_due
from app.services.remediation import owners
from app.services.report_import import DependencyPreview, ImportPreview, NucleiPreview


async def get_batch(db: AsyncSession, project_id: UUID, batch_id: UUID) -> BatchDetail:
    batch = await db.scalar(
        select(ImportBatch).where(ImportBatch.project_id == project_id, ImportBatch.id == batch_id)
    )
    if batch is None:
        raise HTTPException(404, "Import batch not found")
    rows = await db.scalars(
        select(ImportObservation)
        .where(ImportObservation.project_id == project_id, ImportObservation.batch_id == batch_id)
        .order_by(ImportObservation.ordinal)
    )
    return BatchDetail(
        **BatchSummary.model_validate(batch).model_dump(),
        observations=[public_observation(row) for row in rows],
    )


async def store_import(db: AsyncSession, preview: ImportPreview, actor: User) -> BatchDetail:
    preview = safe_preview(preview)
    p = preview.provenance
    if p.actor_id != actor.id or not p.synthetic or preview.eligible_for_metrics:
        raise HTTPException(403, "Only synthetic imports are supported")
    key = dict(
        project_id=p.project_id,
        source_sha256=preview.source_sha256,
        parser_version=preview.parser_version,
    )
    status = (
        preview.import_status
        if isinstance(preview, (NucleiPreview, DependencyPreview))
        else "parsed"
    )
    lines = preview.rejected_lines if isinstance(preview, NucleiPreview) else ()
    batch_id = await db.scalar(
        insert(ImportBatch)
        .values(
            **key,
            actor_id=p.actor_id,
            source=p.source,
            synthetic=True,
            redaction_version=1,
            status=status,
            warnings=list(preview.warnings),
            rejected_lines=list(lines),
        )
        .on_conflict_do_nothing(constraint="uq_import_replay")
        .returning(ImportBatch.id)
    )
    if batch_id is None:
        existing = (await db.scalars(select(ImportBatch.id).filter_by(**key))).one()
        return await get_batch(db, p.project_id, existing)

    records: list[Record] = list(preview.observations)
    if isinstance(preview, DependencyPreview):
        records.extend(preview.inventory)
    pending = []
    for ordinal, row in enumerate(records):
        kind, evidence = project_evidence(row)
        finding = None
        if kind == "issue":
            level = str(evidence.get("severity")).lower()
            severity = Severity(level) if level in Severity else Severity.INFO
            finding = Finding(
                project_id=p.project_id,
                scan_job_id=None,
                scanner=p.source,
                title=f"Synthetic review: {p.source}",
                component=str(evidence.get("component") or p.source),
                severity=severity,
                confidence=Confidence.POTENTIAL,
            )
            db.add(finding)
        pending.append((ordinal, kind, evidence, finding))
    await db.flush()
    for ordinal, kind, evidence, finding in pending:
        db.add(
            ImportObservation(
                project_id=p.project_id,
                batch_id=batch_id,
                ordinal=ordinal,
                kind=kind,
                evidence=evidence,
                finding_id=finding.id if finding else None,
            )
        )
    await AuditService.record(
        db,
        actor_id=p.actor_id,
        actor_email=actor.email,
        action="report.imported",
        target=str(batch_id),
        ip="withheld",
        result=AuditResult.SUCCESS,
        details={
            "project_id": str(p.project_id),
            "coverage": "unavailable",
            "is_security_assessment": False,
        },
    )
    await db.flush()
    result = await get_batch(db, p.project_id, batch_id)
    await db.commit()
    return result


def _findings(project_id: UUID) -> Select[Finding, ImportObservation]:
    return (
        select(Finding, ImportObservation)
        .join(ImportObservation, ImportObservation.finding_id == Finding.id)
        .where(
            ImportObservation.project_id == project_id,
            Finding.project_id == project_id,
            Finding.scan_job_id.is_(None),
        )
    )


def _summary(finding: Finding, assigned: dict[UUID, UUID | None]) -> ImportedFinding:
    # Older D1 titles included report-supplied rule identifiers.
    return ImportedFinding.model_validate(finding).model_copy(
        update={
            "title": f"Synthetic review: {finding.scanner}",
            "assigned_to": assigned.get(finding.id, finding.assigned_to),
        }
    )


async def list_findings(
    db: AsyncSession, project_id: UUID, offset: int, limit: int
) -> list[ImportedFinding]:
    rows = await db.scalars(
        _findings(project_id)
        .order_by(Finding.first_seen.desc(), Finding.id.desc())
        .offset(offset)
        .limit(limit)
    )
    page = list(rows)
    await expire_due(db, page)
    assigned = await owners(db, project_id, [row.id for row in page])
    return [_summary(row, assigned) for row in page]


async def get_finding(
    db: AsyncSession, project_id: UUID, finding_id: UUID
) -> ImportedFindingDetail:
    pair = (await db.execute(_findings(project_id).where(Finding.id == finding_id))).one_or_none()
    if pair is None:
        raise HTTPException(404, "Imported finding not found")
    finding, observation = pair
    await expire_due(db, [finding])
    batch = await db.scalar(
        select(ImportBatch).where(
            ImportBatch.id == observation.batch_id, ImportBatch.project_id == project_id
        )
    )
    return ImportedFindingDetail(
        **_summary(finding, await owners(db, project_id, [finding.id])).model_dump(),
        batch=BatchSummary.model_validate(batch),
        observation=public_observation(observation),
    )


async def finding_groups(
    db: AsyncSession, project_id: UUID, offset: int, limit: int
) -> list[FindingGroup]:
    # Never split a group by paginating observations before correlation.
    rows = await db.execute(_findings(project_id))
    active = ((f, o) for f, o in rows.tuples() if policy.state(o) == "available")
    return correlate(project_id, active)[offset : offset + limit]


async def read_evidence(db: AsyncSession, project_id: UUID, ref: UUID) -> StoredObservation:
    # Do not fetch unbounded JSON even for a malformed legacy record.
    row = await db.scalar(
        select(ImportObservation).where(
            ImportObservation.project_id == project_id,
            ImportObservation.evidence_ref == ref,
            func.octet_length(cast(ImportObservation.evidence, Text)) <= policy.MAX_EVIDENCE_BYTES,
        )
    )
    if row is None:
        raise HTTPException(404, "Evidence not found")
    result = public_observation(row)
    if result.retention_status != "available":
        raise HTTPException(410, "Evidence is " + result.retention_status)
    return result


async def delete_evidence(db: AsyncSession, project_id: UUID, ref: UUID, actor: User) -> None:
    row = await db.scalar(
        select(ImportObservation)
        .options(defer(ImportObservation.evidence))
        .where(ImportObservation.project_id == project_id, ImportObservation.evidence_ref == ref)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(404, "Evidence not found")
    if row.deleted_at is not None:
        return
    await AuditService.record(
        db,
        actor_id=actor.id,
        actor_email=actor.email,
        action="evidence.deleted",
        target=str(ref),
        ip="withheld",
        result=AuditResult.SUCCESS,
        details={"project_id": str(project_id)},
    )
    row.deleted_at = policy.now()
    row.evidence = {}
    await db.commit()
