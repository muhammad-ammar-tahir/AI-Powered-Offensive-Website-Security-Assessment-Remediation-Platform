from dataclasses import FrozenInstanceError, replace
from typing import Any
from uuid import UUID

import pytest

from app.models.enums import FindingStatus, ReportType
from app.services.correlation import correlate
from app.services.report_snapshot import snapshot
from app.services.report_templates import render
from scripts.report_examples import STAMP, examples, inputs


@pytest.mark.parametrize("view", list(ReportType))
def test_group_counts_and_templates(view: ReportType) -> None:
    report, batches, pairs = inputs(3)
    report.type = view
    saved = snapshot(report, batches, pairs)
    assert [g.id for g in saved.groups] == [g.group_id for g in correlate(report.project_id, pairs)]
    assert sorted(len(g.records) for g in saved.groups) == [1, 2]
    assert saved == snapshot(report, batches[::-1], pairs[::-1])
    html = render(saved)
    assert "2 groups · 1 open or outstanding" in html and "1 reviewed fixed" in html
    assert "Reviewed fixed" in html and "Source review needed" in html
    assert "Severity high" in html and "Severity low" in html
    assert "Confidence potential" in html and "Partial input" in html
    assert ("Correlation ID" in html) == (view == ReportType.TECHNICAL)
    if view == ReportType.EXECUTIVE:
        assert "mixed · 1" in html and "high · 1" in html
    assert all(html.count(str(o.evidence_ref)) == 1 for _, o in pairs)
    assert all(label in html for label in ("Simulated", "Imported", "Advisory", "dashboard", "api"))
    pairs[0][0].status = FindingStatus.FIXED
    batches[0].warnings.clear()
    assert render(saved) == html
    record: Any = saved.groups[0].records[0]
    with pytest.raises(FrozenInstanceError):
        record.component = "changed"


def test_empty_and_incomplete_are_never_clean() -> None:
    samples = examples()
    assert "No batches supplied" in render(samples["empty"])
    assert "No reportable issue groups" in render(samples["empty"])
    assert samples["incomplete"].partial
    for sample in samples.values():
        assert "Coverage: Unavailable" in render(sample)
        assert "Missing results do not establish" in render(sample)


def test_redaction_and_escaping() -> None:
    report, batches, pairs = inputs(1)
    attack = "<script>alert(1)</script>" + "x" * 270
    report.title = pairs[0][0].title = pairs[0][0].component = attack
    batches[0].warnings = ["canary"]
    pairs[0][1].evidence.pop("severity")
    saved = snapshot(report, batches, pairs)
    assert "canary" not in repr(saved) and attack not in repr(saved)
    html = render(replace(saved, title=attack))
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "Severity unknown" in html and "Withheld or unknown" in html


def test_withheld_and_foreign_sources() -> None:
    report, batches, pairs = inputs(3)
    pairs[0][1].deleted_at = STAMP
    pairs[1][1].expires_at = STAMP.replace(year=2000)
    pairs[2][1].evidence["body"] = "canary"
    saved = snapshot(report, batches, pairs)
    assert saved.withheld == 3 and not saved.groups and saved.partial
    batches[0].project_id = UUID(int=12)
    with pytest.raises(ValueError):
        snapshot(report, batches, pairs)


def test_accepted_risk_remains_outstanding() -> None:
    report, batches, pairs = inputs(3)
    pairs[-1][0].status = FindingStatus.ACCEPTED_RISK
    pairs[-1][0].risk_expires_at = STAMP.replace(year=2027)
    html = render(snapshot(report, batches, pairs))
    assert "2 open or outstanding" in html and "accepted risk until 2027" in html
