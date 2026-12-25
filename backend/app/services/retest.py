"""Read-only, project-local comparison. Import time is the historical cutoff."""

from collections import Counter, defaultdict
from typing import Literal, get_args
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FindingTransition, ImportBatch, ImportObservation
from app.models.enums import FindingStatus
from app.services.correlation import Key, observation_identity
from app.services.evidence import state

Outcome = Literal["new", "persistent", "candidate_resolved", "regressed", "unverified"]


class Difference(BaseModel):
    outcome: Outcome
    reason: str
    baseline_findings: list[UUID]
    followup_findings: list[UUID]


class Comparison(BaseModel):
    project_id: UUID
    baseline_id: UUID
    followup_id: UUID
    synthetic: Literal[True] = True
    coverage: Literal["unavailable"] = "unavailable"
    counts: dict[str, int]
    records: list[Difference]


def compare(
    before: ImportBatch, after: ImportBatch, rows: list[ImportObservation], fixed: set[UUID]
) -> Comparison:
    """Group positive records by the existing identity policy, never by title."""
    if (
        before.project_id != after.project_id
        or before.id == after.id
        or before.created_at >= after.created_at
    ):
        raise HTTPException(422, "Select distinct batches in increasing import order")
    same_source = (
        before.source == after.source
        and before.parser_version == after.parser_version
        and before.source in ("trivy_json", "dependency_check_json")
        and before.parser_version == "dependency-json/1.0"
    )
    inventory: dict[UUID, set[Key]] = {before.id: set(), after.id: set()}
    issues: dict[Key, dict[UUID, list[UUID]]] = defaultdict(lambda: defaultdict(list))
    incomplete = {
        b.id for b in (before, after) if b.status != "parsed" or b.warnings or b.rejected_lines
    }
    for row in rows:
        if row.project_id != before.project_id or row.batch_id not in inventory:
            raise ValueError("Foreign comparison record")
        available = state(row) == "available"
        if not available:
            incomplete.add(row.batch_id)
        if row.kind == "inventory":
            if available and same_source:
                asset = observation_identity(before.source, row.evidence, "inventory", set())
                if asset:
                    inventory[row.batch_id].add(asset[:4])
                else:
                    incomplete.add(row.batch_id)
            continue
        if row.kind != "issue" or not row.finding_id:
            continue
        key = None
        if available and same_source:
            rule = row.evidence.get("rule")
            if isinstance(rule, str) and rule:
                warnings: set[str] = set()
                key = observation_identity(before.source, row.evidence, rule, warnings)
                if warnings:
                    key = None
        if not key:
            incomplete.add(row.batch_id)
            key = ("unknown", str(row.finding_id))
        issues[key][row.batch_id].append(row.finding_id)

    records = []
    left_scope, right_scope = inventory[before.id], inventory[after.id]
    for key, pair in sorted(issues.items()):
        left = sorted(pair[before.id])
        right = sorted(pair[after.id])
        outcome: Outcome = "unverified"
        if not same_source:
            reason = "Matching dependency source and parser scope unavailable."
        elif key[0] == "unknown":
            reason = "Evidence unavailable or package, version or advisory identity uncertain."
        elif key[:4] not in left_scope & right_scope:
            reason = "Exact package, ecosystem and version not inventoried in both batches."
        elif left and right:
            if all(fid in fixed for fid in left):
                outcome = "regressed"
                reason = "Same advisory observed again after a reviewed fix before follow-up."
            elif any(fid in fixed for fid in left):
                reason = "Conflicting review history for duplicate baseline observations."
            else:
                outcome = "persistent"
                reason = "Same advisory and exact package version observed in both batches."
        elif left and after.id in incomplete:
            reason = "Partial or unavailable follow-up evidence cannot establish resolution."
        elif right and before.id in incomplete:
            reason = "Partial or unavailable baseline cannot establish a new observation."
        elif left_scope != right_scope:
            reason = "Package inventory scope changed between batches."
        elif right:
            outcome = "new"
            reason = "First reported in the follow-up for the same inventoried package version."
        elif before.id in incomplete:
            reason = "Incomplete baseline prevents a resolution comparison."
        else:
            outcome = "candidate_resolved"
            reason = "Absent from matching parsed inventory. Independent fix review required."
        records.append(
            Difference(
                outcome=outcome, reason=reason, baseline_findings=left, followup_findings=right
            )
        )
    counts = Counter(item.outcome for item in records)
    return Comparison(
        project_id=before.project_id,
        baseline_id=before.id,
        followup_id=after.id,
        counts={k: counts[k] for k in get_args(Outcome)},
        records=records,
    )


async def compare_batches(
    db: AsyncSession, project: UUID, baseline: UUID, followup: UUID
) -> Comparison:
    ids = (baseline, followup)
    batches = {
        b.id: b
        for b in await db.scalars(
            select(ImportBatch).where(
                ImportBatch.project_id == project,
                ImportBatch.id.in_(ids),
                ImportBatch.synthetic.is_(True),
                ImportBatch.redaction_version == 1,
            )
        )
    }
    if baseline not in batches or followup not in batches:
        raise HTTPException(404, "Report batch unavailable")
    before, after = batches[baseline], batches[followup]
    rows = list(
        await db.scalars(
            select(ImportObservation).where(
                ImportObservation.project_id == project, ImportObservation.batch_id.in_(ids)
            )
        )
    )
    # Changes after the follow-up cannot retroactively turn persistence into regression.
    history = await db.scalars(
        select(FindingTransition)
        .where(
            FindingTransition.project_id == project,
            FindingTransition.finding_id.in_(
                [r.finding_id for r in rows if r.batch_id == baseline and r.finding_id]
            ),
            FindingTransition.timestamp > before.created_at,
            FindingTransition.timestamp < after.created_at,
        )
        .ext(distinct_on(FindingTransition.finding_id))
        .order_by(FindingTransition.finding_id, FindingTransition.revision.desc())
    )
    fixed = {
        event.finding_id
        for event in history
        if event.reviewed
        and event.to_status == FindingStatus.FIXED
        and event.batch_id == baseline
        and event.rationale == "remediation_verified"
    }
    return compare(before, after, rows, fixed)
