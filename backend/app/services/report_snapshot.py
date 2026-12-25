"""R1. Freeze authorized, complete project inputs before rendering either view."""

from dataclasses import dataclass
from datetime import datetime
from typing import get_args, get_type_hints
from uuid import UUID

from app.models import Finding, ImportBatch, ImportObservation, Report
from app.models.enums import Confidence, FindingStatus, ReportType, Severity
from app.services.correlation import correlate
from app.services.evidence import state
from app.services.report_import import COMPONENTS, RULES, Provenance

_SOURCES = get_args(get_type_hints(Provenance)["source"])


@dataclass(frozen=True, slots=True)
class Source:
    id: UUID
    tool: str
    imported: datetime
    partial: bool
    warnings: int
    rejected: int


@dataclass(frozen=True, slots=True)
class Record:
    batch: UUID
    reference: UUID
    issue: str
    component: str
    severity: Severity | None
    confidence: Confidence
    status: FindingStatus
    revision: int
    expires: datetime | None


@dataclass(frozen=True, slots=True)
class Group:
    id: str
    records: tuple[Record, ...]
    needs_review: bool

    @property
    def unresolved(self) -> bool:
        # Accepted risk is still outstanding. One fixed member cannot close a group.
        return any(r.status != FindingStatus.FIXED or not r.revision for r in self.records)


@dataclass(frozen=True, slots=True)
class ReportSnapshot:
    project: UUID
    generated: datetime
    view: ReportType
    title: str
    sources: tuple[Source, ...]
    groups: tuple[Group, ...]
    withheld: int
    version: int = 1
    coverage: str = "Unavailable"

    @property
    def partial(self) -> bool:
        return bool(self.withheld) or any(s.partial for s in self.sources)


def snapshot(
    report: Report,
    batches: list[ImportBatch],
    rows: list[tuple[Finding, ImportObservation]],
) -> ReportSnapshot:
    """Use all issue pairs before pagination, as in import_batch.finding_groups."""
    project = report.project_id
    sources: dict[UUID, Source] = {}
    for b in sorted(batches, key=lambda b: (b.created_at, b.id)):
        if (
            b.project_id != project
            or not b.synthetic
            or b.redaction_version != 1
            or b.status not in ("parsed", "partial")
            or b.id in sources
            or b.source not in _SOURCES
        ):
            raise ValueError("Unsupported report batch")
        sources[b.id] = Source(
            b.id,
            b.source,
            b.created_at,
            b.status == "partial" or bool(b.rejected_lines),
            len(b.warnings),
            len(b.rejected_lines),
        )

    active: dict[UUID, tuple[Finding, ImportObservation]] = {}
    seen: set[UUID] = set()
    for f, o in rows:
        if (
            o.batch_id not in sources
            or f.scanner != sources[o.batch_id].tool
            or f.project_id != project
            or o.project_id != project
            or o.finding_id != f.id
            or f.id in seen
            or f.scan_job_id is not None
            or o.kind != "issue"
        ):
            raise ValueError("Invalid report source link")
        seen.add(f.id)
        if state(o) == "available":
            active[f.id] = f, o

    groups = []
    for group in correlate(project, active.values()):
        records = []
        for member in group.members:
            f, o = active[member.finding_id]
            # Never copy title, prose, raw component paths, rules or evidence dictionaries.
            component = f.component if f.component in COMPONENTS else "Withheld or unknown"
            records.append(
                Record(
                    o.batch_id,
                    o.evidence_ref,
                    RULES.get(member.rule, "Imported issue")
                    if f.scanner == "local_json_fixture"
                    else "Imported issue",
                    component,
                    member.mapped_severity,
                    f.confidence,
                    f.status,
                    f.status_revision,
                    f.risk_expires_at,
                )
            )
        groups.append(Group(group.group_id, tuple(records), bool(group.review_reasons)))

    # Report titles are free text. Use a fixed public heading instead.
    return ReportSnapshot(
        project,
        report.created_at,
        report.type,
        "Imported finding review",
        tuple(sources.values()),
        tuple(groups),
        len(rows) - len(active),
    )
