"""D3. Only typed, bounded metadata crosses an evidence boundary."""

import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from typing import Literal

from app.models import ImportObservation
from app.schemas.import_batch import StoredObservation
from app.services.report_import import (
    _ROUTE_WORDS,
    ConfigurationObservation,
    DependencyIssue,
    DependencyPackage,
    DependencyPreview,
    ImportPreview,
    InvalidReport,
    InventoryObservation,
    NucleiObservation,
    Observation,
    SourceObservation,
    ZapAlert,
)

type Evidence = dict[str, object]
type Record = (
    Observation
    | InventoryObservation
    | ZapAlert
    | NucleiObservation
    | SourceObservation
    | DependencyIssue
    | DependencyPackage
    | ConfigurationObservation
)


def _package(p: DependencyPackage) -> Evidence:
    return dict(ecosystem=p.ecosystem, name=p.name, version=p.version)


def _fields(row: Record) -> tuple[str, Evidence]:
    # This is deliberately narrower than preview. No generic document/dataclass serialization.
    if isinstance(row, InventoryObservation):
        return "inventory", dict(
            ports=[s.port for s in row.services],
            source_indices=row.source_indices,
            review_required=row.review_required,
        )
    if isinstance(row, DependencyPackage):
        return "inventory", _package(row)
    if isinstance(row, ConfigurationObservation):
        return "review", dict(
            property=row.property,
            observed=row.observed,
            expected=row.expected,
            category=row.category,
            source_index=row.source_index,
            target_index=row.target_index,
            port=row.port,
            skipped=row.skipped,
            severity=row.source_severity,
            review_required=True,
            review_date=str(row.review_date) if row.review_date else None,
            valid_until=str(row.valid_until) if row.valid_until else None,
            freshness=row.freshness,
        )
    if isinstance(row, Observation):
        return "issue", dict(
            rule=row.rule,
            component=row.component,
            severity=row.severity.value,
            source_index=row.source_index,
        )
    if isinstance(row, ZapAlert):
        return "issue", dict(
            alert_id=row.alert_id,
            plugin_id=row.plugin_id,
            severity=row.risk.value if row.risk else None,
            confidence=row.source_confidence,
            routes=[i.route for i in row.instances],
            locators=[i.evidence_locator for i in row.instances],
            review_required=row.review_required,
        )
    if isinstance(row, NucleiObservation):
        return "issue", dict(
            rule=row.rule_id,
            tool_version=row.tool_version,
            location=row.location,
            severity=row.original_severity,
            source_line=row.source_line,
            review_required=row.review_required,
        )
    if isinstance(row, SourceObservation):
        return "issue", dict(
            rule=row.rule_id,
            tool=row.tool,
            path=row.path,
            previous_path=row.previous_path,
            start_line=row.start_line,
            end_line=row.end_line,
            source_revision=row.source_revision,
            source_index=row.source_index,
        )
    return "issue", dict(
        _package(row.package),
        rule=row.advisory_id,
        aliases=row.aliases,
        severity=row.original_severity,
        severity_source=row.severity_source,
        fixed_versions=row.fixed_versions,
    )


MAX_EVIDENCE_BYTES = 65536
# Fields accepted even when reading old records. Never deserialize arbitrary nested objects.
_NUMBERS = {"source_index", "source_line", "start_line", "end_line", "target_index", "port"}
_LISTS = {"aliases", "fixed_versions", "routes", "locators", "ports", "source_indices"}
_TOKENS = {
    "rule",
    "component",
    "severity",
    "alert_id",
    "plugin_id",
    "confidence",
    "tool_version",
    "tool",
    "ecosystem",
    "name",
    "version",
    "severity_source",
    "property",
    "category",
    "freshness",
    "review_date",
    "valid_until",
}
_PRIVATE = re.compile(
    r"(?i)(?:[a-z0-9]{24,}|[a-f0-9]{16,}|[0-9]{10,}|"
    r"(?:^|[./_-])(?:canary|bearer|authorization|cookie|ssn|phone|email|passwd|token|api[_-]?key)(?:[._-]|$)|"
    r"(?:^|[./_-])(?:users?|home|private|personal|canary|bearer|authorization|cookie|"
    r"password|passwd|api[_-]?key|token|session|secret)[_-]?[a-z0-9]{4,}|"
    r"(?:^|/)(?:users|home|private|profiles|documents)/|(?:ghp_|github_pat_|sk-|AKIA|eyJ)[a-z0-9_-]{6,})"
)


def _safe(key: str, value: object) -> bool:
    if value is None:
        return key in _TOKENS | _LISTS | _NUMBERS | {
            "path",
            "previous_path",
            "source_revision",
            "observed",
            "expected",
        }
    if key in _NUMBERS:
        return type(value) is int and 0 <= value <= 2**31 - 1
    if key in {"skipped", "review_required"}:
        return type(value) is bool
    if key in _LISTS:
        child = {
            "ports": "port",
            "source_indices": "source_index",
            "routes": "location",
            "locators": "locator",
            "aliases": "rule",
            "fixed_versions": "version",
        }[key]
        return (
            isinstance(value, (list, tuple))
            and len(value) <= 64
            and all(_safe(child, v) for v in value)
        )
    if not isinstance(value, str) or len(value) > 2048:
        return False
    if key == "source_revision":
        return bool(re.fullmatch(r"(?:[a-f0-9]{7,12}|[a-f0-9]{40}|[a-f0-9]{64})", value))
    if key == "locator":
        return bool(re.fullmatch(r"/site/0/alerts/[0-9]{1,2}/instances/[0-9]{1,2}", value))
    if key == "location":
        return value.startswith("/") and all(
            part in _ROUTE_WORDS or part == "{redacted}" or re.fullmatch("v[0-9]{1,2}", part)
            for part in value.split("/")
            if part
        )
    if _PRIVATE.search(value):
        return False
    if key in ("path", "previous_path", "name"):
        return bool(re.fullmatch(r"@?[a-zA-Z0-9_.+-]+(?:/[a-zA-Z0-9_.+-]+)*", value)) and not set(
            value.split("/")
        ) & {".", ".."}
    if key in ("observed", "expected"):
        from app.services.configuration_import import _VALUES

        return value.casefold() in _VALUES or bool(
            re.fullmatch(r"[0-9]{1,3}|[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
        )
    return key in _TOKENS and bool(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+~-]{0,127}", value))


def safe_fields(data: Evidence) -> Evidence:
    if any(not _safe(key, value) for key, value in data.items()):
        return {}
    if len(json.dumps(data, ensure_ascii=False).encode()) > MAX_EVIDENCE_BYTES:
        return {}
    return data


def project_evidence(row: Record) -> tuple[str, Evidence]:
    kind, fields = _fields(row)
    if not safe_fields(fields):
        raise InvalidReport("Unsafe or oversized evidence metadata")
    return kind, fields


def safe_preview(preview: ImportPreview) -> ImportPreview:
    for item in preview.observations:
        project_evidence(item)
    if isinstance(preview, DependencyPreview):
        for package in preview.inventory:
            project_evidence(package)
    if preview.provenance.source in ("nmap_xml", "httpx_jsonl"):
        return replace(
            preview,
            observations=tuple(
                replace(
                    row,
                    asset="[redacted]",
                    labels=(),
                    services=tuple(replace(service, name=None) for service in row.services),
                )
                for row in preview.observations
                if isinstance(row, InventoryObservation)
            ),
        )
    if preview.provenance.source == "zap_json":
        # Free prose is not a safe identity or locator.
        return replace(
            preview,
            observations=tuple(
                replace(
                    row,
                    remediation=row.remediation
                    if re.fullmatch(
                        r"(?i)(?:(?:read|review|check|set|enable|disable|use) "
                        r"(?:secure )?(?:guidance|settings|httponly|cookies|headers|"
                        r"configuration|tls)[.]? ?){0,3}",
                        row.remediation,
                    )
                    else "[redacted]",
                )
                for row in preview.observations
                if isinstance(row, ZapAlert)
            ),
        )
    return preview


def now() -> datetime:
    return datetime.now(UTC)


def state(row: ImportObservation) -> Literal["available", "expired", "deleted", "withheld"]:
    if row.deleted_at is not None:
        return "deleted"
    if row.expires_at <= now():
        return "expired"
    return "available" if safe_fields(row.evidence) else "withheld"


def project_channel(
    row: ImportObservation, channel: Literal["ui", "export", "ai", "log", "snapshot"]
) -> Evidence:
    if channel == "log" or state(row) != "available":
        return {}
    if channel == "ui":
        return safe_fields(row.evidence)
    # No identifiers, paths or content in model, snapshot or export projections.
    if channel in ("export", "ai", "snapshot"):
        return {
            key: value
            for key, value in row.evidence.items()
            if key
            in (
                "start_line",
                "end_line",
                "source_index",
                "source_line",
                "skipped",
                "review_required",
            )
        }
    return {}


def public_observation(row: ImportObservation) -> StoredObservation:
    return StoredObservation(
        ordinal=row.ordinal,
        kind=row.kind,
        finding_id=row.finding_id,
        evidence_ref=row.evidence_ref,
        expires_at=row.expires_at,
        deleted_at=row.deleted_at,
        retention_status=state(row),
        evidence=project_channel(row, "ui"),
    )
