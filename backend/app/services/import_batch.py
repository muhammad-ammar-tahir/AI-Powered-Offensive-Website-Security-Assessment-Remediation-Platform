"""Store a server-derived, redacted projection only. Never accept client finding IDs."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Select, Text, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.models import Finding, ImportBatch, ImportObservation, User
from app.models.enums import AuditResult, Confidence, FindingStatus, Severity
from app.schemas.import_batch import (
    BatchDetail,
    BatchSummary,
    FindingGroup,
    ImportedFinding,
    ImportedFindingDetail,
    ImportedFindingPage,
    StoredObservation,
)
from app.services import evidence as policy
from app.services.audit import AuditService
from app.services.correlation import correlate, observation_identity, rule_label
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


def _import_key(preview: ImportPreview) -> dict[str, UUID | str]:
    return {
        "project_id": preview.provenance.project_id,
        "source_sha256": preview.source_sha256,
        "parser_version": preview.parser_version,
    }


async def existing_batch_id(db: AsyncSession, preview: ImportPreview) -> UUID | None:
    return await db.scalar(select(ImportBatch.id).filter_by(**_import_key(preview)))


async def store_import(
    db: AsyncSession, preview: ImportPreview, actor: User
) -> tuple[BatchDetail, bool]:
    """Return the batch and whether this transaction won the unique insert."""
    preview = safe_preview(preview)
    p = preview.provenance
    if p.actor_id != actor.id or not p.synthetic or preview.eligible_for_metrics:
        raise HTTPException(403, "Only synthetic imports are supported")
    key = _import_key(preview)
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
        existing = await existing_batch_id(db, preview)
        if existing is None:
            raise HTTPException(409, "Import changed. Preview again.")
        return await get_batch(db, p.project_id, existing), False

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
    return result, True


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


async def finding_page(
    db: AsyncSession,
    project_id: UUID,
    offset: int,
    limit: int,
    *,
    severity: Severity | None,
    status: FindingStatus | None,
    confidence: Confidence | None,
    source: str | None,
    q: str,
) -> ImportedFindingPage:
    base = _findings(project_id)
    # Apply the existing audited expiry transition before counting or filtering.
    due = await db.scalars(
        base.where(
            Finding.status == FindingStatus.ACCEPTED_RISK, Finding.risk_expires_at <= policy.now()
        )
    )
    await expire_due(db, list(due))
    totals = await db.execute(
        base.with_only_columns(Finding.scanner, func.count()).group_by(Finding.scanner)
    )
    counts = {scanner: count for scanner, count in totals}
    query = base.order_by(Finding.first_seen.desc(), Finding.id.desc())
    if severity is not None:
        query = query.where(Finding.severity == severity)
    if status is not None:
        query = query.where(Finding.status == status)
    if confidence is not None:
        query = query.where(Finding.confidence == confidence)
    if source is not None:
        query = query.where(Finding.scanner == source)
    if q:
        # Only search public labels. A raw JSON predicate would reveal withheld rules.
        needle = q.lower()
        matches = []
        for finding, obs in await db.execute(query):
            rule = rule_label(obs) if policy.state(obs) == "available" else ""
            label = f"{finding.id} {finding.component} Synthetic review: {finding.scanner} {rule}"
            if needle in label.lower():
                matches.append((finding, obs))
        matched = len(matches)
    else:
        matched = await db.scalar(query.order_by(None).with_only_columns(func.count())) or 0
    offset = min(offset, max(0, matched - 1) // limit * limit)
    if q:
        rows = matches[offset : offset + limit]
    else:
        rows = [(f, o) for f, o in await db.execute(query.offset(offset).limit(limit))]
    ids = {f.id for f, _ in rows}
    active = [(f, o) for f, o in rows if policy.state(o) == "available"]
    # Singleton identities cannot have off-page peers. Otherwise correlate the
    # unfiltered project once so aliases, disagreements and source links survive.
    if any(
        rule_label(o) and observation_identity(f.scanner, o.evidence, rule_label(o), set())
        for f, o in active
    ):
        pairs = await db.execute(base)
        active = [(f, o) for f, o in pairs if policy.state(o) == "available"]
    groups = [
        group
        for group in correlate(project_id, active)
        if any(member.finding_id in ids for member in group.members)
    ]
    assigned = await owners(db, project_id, list(ids))
    return ImportedFindingPage(
        findings=[_summary(f, assigned) for f, _ in rows],
        groups=groups,
        total=sum(counts.values()),
        matched=matched,
        sources=sorted(counts),
        offset=offset,
    )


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
