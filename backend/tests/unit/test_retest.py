from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from app.models import ImportBatch, ImportObservation
from app.services.retest import compare

PROJECT = UUID(int=123)
STAMP = datetime(2026, 12, 24, tzinfo=UTC)


def batch(index: int) -> ImportBatch:
    return ImportBatch(
        id=UUID(int=index),
        project_id=PROJECT,
        source="trivy_json",
        parser_version="dependency-json/1.0",
        created_at=STAMP + timedelta(hours=index),
        status="parsed",
        warnings=[],
        rejected_lines=[],
    )


def observation(b: ImportBatch, issue: int = 0, name: str = "demo") -> ImportObservation:
    row = ImportObservation(
        batch_id=b.id,
        project_id=PROJECT,
        ordinal=issue,
        expires_at=datetime.max.replace(tzinfo=UTC),
        kind="issue" if issue else "inventory",
        evidence={"ecosystem": "npm", "name": name, "version": "1.0"},
    )
    if issue:
        row.finding_id = UUID(int=100 * b.id.int + issue)
        row.evidence["rule"] = "DEMO-1"
    return row


@pytest.mark.parametrize(
    "condition",
    [
        "expired",
        "deleted",
        "partial",
        "warning",
        "scope",
        "parser",
        "tool",
        "unknown_version",
        "ambiguous_alias",
        "missing_inventory",
    ],
)
def test_omission_requires_comparable_inventory(condition: str) -> None:
    a, b = batch(1), batch(2)
    issue = observation(a, 1)
    later = observation(b)
    rows = [observation(a), issue, later]
    if condition == "expired":
        later.expires_at = STAMP.replace(year=2000)
    elif condition == "deleted":
        later.deleted_at = STAMP
    elif condition == "partial":
        b.status = "partial"
    elif condition == "warning":
        b.warnings = ["incomplete"]
    elif condition == "scope":
        rows.append(observation(b, name="different"))
    elif condition == "parser":
        b.parser_version = "dependency-json/2.0"
    elif condition == "tool":
        b.source = "dependency_check_json"
    elif condition == "unknown_version":
        issue.evidence["version"] = None
    elif condition == "ambiguous_alias":
        issue.evidence["aliases"] = ["OTHER-99"]
    else:
        rows.pop()
    diff = compare(a, b, rows, set())
    assert diff.counts["unverified"] == len(diff.records) == 1
    assert diff.records[0].reason
    assert diff == compare(a, b, rows[::-1], set())


def test_partial_baseline_and_duplicate_reviews() -> None:
    a, b = batch(1), batch(2)
    a.status = "partial"
    rows = [observation(a), observation(b), observation(b, 1)]
    assert compare(a, b, rows, set()).counts["unverified"] == 1
    a.status = "parsed"
    rows.extend([observation(a, 1), observation(a, 2)])
    diff = compare(a, b, rows, {UUID(int=101)})
    assert diff.counts["unverified"] == len(diff.records) == 1
    assert "Conflicting" in diff.records[0].reason
