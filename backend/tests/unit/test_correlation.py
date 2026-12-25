from itertools import permutations
from uuid import UUID

import pytest

from app.models import Finding, ImportObservation
from app.models.enums import Confidence
from app.services.correlation import correlate

PROJECT = UUID(int=101)


def pair(
    index: int,
    source: str = "trivy_json",
    **fields: object,
) -> tuple[Finding, ImportObservation]:
    finding = Finding(
        id=UUID(int=index),
        project_id=PROJECT,
        scanner=source,
        title="Same title",
        component=source,
        confidence=fields.pop("confidence", Confidence.POTENTIAL),
    )
    evidence: dict[str, object] = {
        "ecosystem": "npm",
        "name": "demo",
        "version": "1",
        "rule": "CVE-2026-1000",
        "severity": "HIGH",
        **fields,
    }
    return finding, ImportObservation(
        batch_id=UUID(int=index + 1000),
        ordinal=0,
        project_id=PROJECT,
        finding_id=finding.id,
        kind="issue",
        evidence=evidence,
    )


def test_alias_disagreement_and_stable_order() -> None:
    rows = [
        pair(1),
        pair(
            2,
            "dependency_check_json",
            rule="GHSA-demo-1234-abcd",
            severity="Medium",
            confidence=Confidence.INFORMATIONAL,
        ),
        pair(3, version="2"),
        pair(4, ecosystem="pip"),
    ]
    expected = correlate(PROJECT, rows)
    assert sorted([[m.finding_id.int for m in g.members] for g in expected]) == [[1, 2], [3], [4]]
    for ordering in permutations(rows):
        assert correlate(PROJECT, ordering) == expected
    group = next(g for g in expected if len(g.members) == 2)
    assert group.group_id == correlate(PROJECT, rows[:1])[0].group_id
    assert "reviewed alias" in group.merge_reason
    assert group.review_reasons == ["Reported confidence differs.", "Reported severities disagree."]
    assert [m.source_severity for m in group.members] == ["HIGH", "Medium"]
    assert [m.mapped_severity for m in group.members] == ["high", "medium"]
    assert [m.confidence for m in group.members] == ["potential", "informational"]
    assert rows[0][1].evidence["severity"] == "HIGH"


def test_no_alias_bridge_unknown_versions_or_title_match() -> None:
    rows = [
        pair(1, aliases=["CVE-2026-1001"]),
        pair(2, rule="CVE-2026-1001"),
        pair(3, version=None),
        pair(4, version=None),
        pair(5, name="another"),
        pair(6, rule="LOCAL-1"),
        pair(7, "dependency_check_json", rule="LOCAL-1"),
    ]
    groups = correlate(PROJECT, rows)
    assert len(groups) == 7
    assert sum("Unreviewed advisory alias ignored." in g.review_reasons for g in groups) == 1
    assert (
        sum("Package identity or exact version unavailable." in g.review_reasons for g in groups)
        == 2
    )


def test_code_context_and_reviewed_mapping() -> None:
    fields: dict[str, object] = dict(
        tool="semgrep",
        rule="fixture.path-traversal",
        path="src/a.py",
        start_line=2,
        source_revision="a" * 40,
        severity=None,
    )
    rows = [pair(1, "semgrep_json", **fields), pair(2, "sarif", **fields)]
    changes: list[dict[str, object]] = [
        {"path": "src/b.py"},
        {"start_line": 3},
        {"source_revision": "b" * 40},
        {"source_revision": "abcdef0"},
        {"tool": "gitleaks"},
        {"rule": "unmapped"},
    ]
    for i, change in enumerate(changes, 3):
        rows.append(pair(i, "sarif", **{**fields, **change}))
    groups = correlate(PROJECT, rows)
    assert sorted([[m.finding_id.int for m in g.members] for g in groups]) == [
        [1, 2],
        [3],
        [4],
        [5],
        [6],
        [7],
        [8],
    ]
    for group in groups:
        for member in group.members:
            assert member.cwe == ("CWE-22" if member.finding_id.int < 7 else None)
            assert member.mapped_severity is None


def test_project_scope_is_part_of_identity() -> None:
    row = pair(1)
    other = UUID(int=102)
    group = correlate(PROJECT, [row])[0]
    with pytest.raises(ValueError):
        correlate(other, [row])
    row[0].project_id = other
    with pytest.raises(ValueError):
        correlate(other, [row])
    row[1].project_id = other
    assert correlate(other, [row])[0].group_id != group.group_id


def test_repeat_fixture_keeps_component_and_unknown_severity_distinct() -> None:
    rows = [
        pair(i, "local_json_fixture", rule="missing_label", component=component, severity=level)
        for i, (component, level) in enumerate(
            [("api", "HIGH"), ("api", "high"), ("worker", "unknown")], 1
        )
    ]
    groups = correlate(PROJECT, rows)
    assert sorted([[m.finding_id.int for m in g.members] for g in groups]) == [[1, 2], [3]]
    assert next(g for g in groups if len(g.members) == 2).review_reasons == []
    assert next(g for g in groups if len(g.members) == 1).members[0].mapped_severity is None
