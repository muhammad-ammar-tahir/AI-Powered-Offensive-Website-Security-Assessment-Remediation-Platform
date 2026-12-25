"""Write synthetic R1 examples only. Run from backend with python -m scripts.report_examples."""

import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from app.models import Finding, ImportBatch, ImportObservation, Report
from app.models.enums import Confidence, FindingStatus, ReportType
from app.services.report_snapshot import ReportSnapshot, snapshot
from app.services.report_templates import render

STAMP = datetime(2026, 12, 24, 9, tzinfo=UTC)
PROJECT = UUID(int=42)


def inputs(count: int) -> tuple[Report, list[ImportBatch], list[tuple[Finding, ImportObservation]]]:
    report = Report(project_id=PROJECT, type=ReportType.TECHNICAL, created_at=STAMP)
    batches = []
    pairs = []
    for i in range(-1 if count else 0, count):
        partial = i == -1
        batch = ImportBatch(
            project_id=PROJECT,
            id=UUID(int=100 + i),
            source="nuclei_jsonl" if partial else "local_json_fixture",
            created_at=STAMP,
            synthetic=True,
            redaction_version=1,
            status="partial" if partial else "parsed",
            warnings=["missing row"] if partial else [],
            rejected_lines=[2] if partial else [],
        )
        batches.append(batch)
        if partial:
            continue
        component = "api" if i < 2 else "dashboard"
        finding = Finding(
            project_id=PROJECT,
            id=UUID(int=200 + i),
            scanner=batch.source,
            component=component,
            confidence=Confidence.POTENTIAL,
            status_revision=int(i > 0),
            status=FindingStatus.FIXED if i else FindingStatus.OPEN,
        )
        observation = ImportObservation(
            project_id=PROJECT,
            finding_id=finding.id,
            batch_id=batch.id,
            ordinal=0,
            kind="issue",
            evidence_ref=UUID(int=300 + i),
            expires_at=datetime.max.replace(tzinfo=UTC),
            evidence={
                "component": component,
                "rule": "missing_label" if i < 2 else "configuration_review",
                "severity": "high" if i else "low",
            },
        )
        pairs.append((finding, observation))
    return report, batches, pairs


def examples() -> dict[str, ReportSnapshot]:
    return {
        name: snapshot(*inputs(n)) for name, n in (("empty", 0), ("incomplete", 1), ("mixed", 3))
    }


if __name__ == "__main__":
    directory = Path(__file__).resolve().parents[2] / "docs" / "report-examples"
    directory.mkdir(exist_ok=True)
    for name, example in examples().items():
        (directory / f"{name}.json").write_text(
            json.dumps(asdict(example), default=str, indent=2) + "\n"
        )
        if name == "mixed":
            (directory / "preview.html").write_text(render(example))
