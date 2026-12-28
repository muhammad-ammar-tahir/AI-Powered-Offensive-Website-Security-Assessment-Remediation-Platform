"""Read-only correlation of D1 records. Identity is independent of risk and insertion order."""

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from app.models import Finding, ImportObservation
from app.models.enums import Severity
from app.schemas.import_batch import FindingGroup, GroupMember

# Reviewed synthetic fixtures only. Never infer equivalence from a document's alias list.
_ALIASES = {
    ("npm", "demo", "GHSA-demo-1234-abcd"): "CVE-2026-1000",
}
_CWE = {
    ("semgrep", "fixture.hardcoded-credentials"): "CWE-798",
    ("semgrep", "fixture.path-traversal"): "CWE-22",
}
_LEVELS = {
    "critical": Severity.CRITICAL,
    "high": Severity.HIGH,
    "medium": Severity.MEDIUM,
    "low": Severity.LOW,
    "info": Severity.INFO,
    "informational": Severity.INFO,
}
type Key = tuple[str, ...]


def observation_identity(
    source: str, evidence: dict[str, object], rule: str, warnings: set[str]
) -> Key | None:
    if source in ("trivy_json", "dependency_check_json"):
        ecosystem, name, version = (evidence.get(k) for k in ("ecosystem", "name", "version"))
        if (
            not isinstance(ecosystem, str)
            or not isinstance(name, str)
            or not isinstance(version, str)
            or version.lower() in ("", "unknown", "unspecified", "none", "latest", "n/a")
        ):
            warnings.add("Package identity or exact version unavailable.")
            return None
        advisory = _ALIASES.get((ecosystem, name, rule), rule)
        aliases = evidence.get("aliases") or []
        if isinstance(aliases, list) and any(
            _ALIASES.get((ecosystem, name, alias), alias) != advisory
            for alias in aliases
            if isinstance(alias, str)
        ):
            warnings.add("Unreviewed advisory alias ignored.")
        # Local advisory numbers from different tools may collide.
        namespace = "CVE" if re.fullmatch(r"CVE-[0-9]{4}-[0-9]{4,}", advisory) else source
        return ("package", ecosystem, name, version, namespace, advisory)
    if source in ("semgrep_json", "gitleaks_json", "sarif"):
        revision, path, tool = (evidence.get(k) for k in ("source_revision", "path", "tool"))
        start, end = evidence.get("start_line"), evidence.get("end_line")
        if (
            not isinstance(revision, str)
            or len(revision) not in (40, 64)
            or not isinstance(path, str)
            or not isinstance(tool, str)
            or type(start) is not int
        ):
            warnings.add("Full source revision, file or line unavailable.")
            return None
        return ("code", tool, rule, revision, path, str(start), str(end))
    if source == "local_json_fixture" and isinstance(evidence.get("component"), str):
        return ("fixture", rule, str(evidence["component"]))
    warnings.add("Stable asset and exact location unavailable after redaction.")
    return None


def _reason(key: Key, members: list[GroupMember]) -> str:
    if len(members) == 1:
        return (
            "Kept separate for review." if key[0] == "single" else "No other exact identity match."
        )
    if key[0] == "package":
        _, eco, name, version, _, advisory = key
        via = " via reviewed alias" if any(m.rule != advisory for m in members) else ""
        return f"Same {eco} package {name} at version {version} and advisory {advisory}{via}."
    if key[0] == "code":
        return "Same tool, rule, full source revision, repository path and line range."
    return "Same project fixture rule and component."


def rule_label(observation: ImportObservation) -> str:
    data = observation.evidence
    return str(data.get("rule") or data.get("alert_id") or "")


def correlate(
    project_id: UUID, rows: Iterable[tuple[Finding, ImportObservation]]
) -> list[FindingGroup]:
    groups: dict[Key, list[GroupMember]] = defaultdict(list)
    reasons: dict[Key, set[str]] = defaultdict(set)
    for finding, observation in rows:
        if (
            finding.project_id != project_id
            or observation.project_id != project_id
            or observation.finding_id != finding.id
            or observation.kind != "issue"
            or finding.scan_job_id is not None
        ):
            raise ValueError("Invalid project observation link")
        data = observation.evidence
        source = finding.scanner
        rule = rule_label(observation)
        warnings: set[str] = set()
        identity = observation_identity(source, data, rule, warnings) if rule else None
        if not rule:
            warnings.add("Missing rule identity.")
        key = identity or ("single", str(observation.batch_id), str(observation.ordinal))
        severity = data.get("severity")
        reported = severity if isinstance(severity, str) else None
        mapped = _LEVELS.get(reported.lower()) if reported else None
        if mapped is None:
            warnings.add("Severity missing or unmapped.")
        if data.get("review_required"):
            warnings.add("Source requested review.")
        confidence = data.get("confidence")
        groups[key].append(
            GroupMember(
                finding_id=finding.id,
                batch_id=observation.batch_id,
                ordinal=observation.ordinal,
                source=source,
                rule=rule,
                confidence=finding.confidence,
                source_confidence=confidence if isinstance(confidence, str) else None,
                source_severity=reported,
                mapped_severity=mapped,
                cwe=_CWE.get((str(data.get("tool")), rule)),
            )
        )
        reasons[key].update(warnings)
    output = []
    for key, members in groups.items():
        members.sort(key=lambda m: (m.batch_id, m.ordinal))
        if len({m.mapped_severity for m in members if m.mapped_severity is not None}) > 1:
            reasons[key].add("Reported severities disagree.")
        if len({(m.confidence, m.source_confidence) for m in members}) > 1:
            reasons[key].add("Reported confidence differs.")
        encoded = json.dumps(
            ["correlation/1", str(project_id), *key], separators=(",", ":")
        ).encode()
        output.append(
            FindingGroup(
                project_id=project_id,
                group_id=hashlib.sha256(encoded).hexdigest(),
                merge_reason=_reason(key, members),
                review_reasons=sorted(reasons[key]),
                members=members,
            )
        )
    return sorted(output, key=lambda group: group.group_id)
