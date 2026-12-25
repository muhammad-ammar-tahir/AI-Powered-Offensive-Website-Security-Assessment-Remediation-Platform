"""Offline report preview v1. The caller supplies authorized IDs, never document metadata."""

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from app.models.enums import Severity

MAX_BYTES = 64 * 1024
MAX_OBSERVATIONS = 64
RULES = {
    "configuration_review": "Configuration review requested",
    "missing_label": "Label missing",
}
COMPONENTS = frozenset({"dashboard", "api", "worker"})


class InvalidReport(ValueError):
    """Only fixed, public diagnostics may cross the preview boundary."""


@dataclass(frozen=True)
class Provenance:
    project_id: UUID
    actor_id: UUID
    source: Literal[
        "local_json_fixture",
        "nmap_xml",
        "httpx_jsonl",
        "zap_json",
        "nuclei_jsonl",
        "semgrep_json",
        "gitleaks_json",
        "sarif",
        "trivy_json",
        "dependency_check_json",
        "testssl_json",
        "lynis_report",
    ] = "local_json_fixture"
    synthetic: Literal[True] = True


@dataclass(frozen=True)
class Observation:
    rule: str
    title: str
    component: str
    severity: Severity
    source_index: int
    synthetic: Literal[True] = True


@dataclass(frozen=True)
class InventoryService:
    transport: str
    port: int
    name: str | None
    status_code: int | None = None


@dataclass(frozen=True)
class InventoryObservation:
    asset: str
    labels: tuple[str, ...]
    services: tuple[InventoryService, ...]
    source_indices: tuple[int, ...]
    review_required: bool
    synthetic: Literal[True] = True


@dataclass(frozen=True)
class ZapInstance:
    method: str
    route: str
    evidence_locator: str


@dataclass(frozen=True)
class ZapAlert:
    alert_id: str
    plugin_id: str
    risk: Severity | None
    source_confidence: str
    remediation: str
    instances: tuple[ZapInstance, ...]
    review_required: bool
    synthetic: Literal[True] = True


@dataclass(frozen=True)
class NucleiObservation:
    rule_id: str
    tool_version: str | None
    location: str
    original_severity: str
    source_line: int
    review_required: bool
    synthetic: Literal[True] = True


@dataclass(frozen=True)
class SourceObservation:
    tool: Literal["semgrep", "gitleaks"]
    rule_id: str
    path: str
    previous_path: str | None
    start_line: int | None
    end_line: int | None
    source_revision: str | None
    source_index: int
    synthetic: Literal[True] = True


@dataclass(frozen=True)
class DependencyPackage:
    ecosystem: str
    name: str
    version: str | None


@dataclass(frozen=True)
class DependencyIssue:
    package: DependencyPackage
    advisory_id: str
    aliases: tuple[str, ...]
    original_severity: str | None
    severity_source: str | None
    fixed_versions: tuple[str, ...] | None
    synthetic: Literal[True] = True


@dataclass(frozen=True)
class ConfigurationObservation:
    property: str
    observed: str | None
    expected: str | None
    category: Literal[
        "protocols", "serverDefaults", "configuration", "warning", "suggestion", "skipped"
    ]
    source_index: int
    review_date: date | None
    valid_until: date | None
    freshness: Literal["expired", "undated", "dated"]
    target_index: int = 0
    port: int | None = None
    source_severity: str | None = None
    skipped: bool = False
    verified_fix: Literal[False] = False
    review_required: Literal[True] = True
    synthetic: Literal[True] = True


@dataclass(frozen=True)
class ImportPreview:
    provenance: Provenance
    source_sha256: str
    observations: (
        tuple[Observation, ...]
        | tuple[InventoryObservation, ...]
        | tuple[ZapAlert, ...]
        | tuple[NucleiObservation, ...]
        | tuple[SourceObservation, ...]
        | tuple[DependencyIssue, ...]
        | tuple[ConfigurationObservation, ...]
    )
    warnings: tuple[str, ...]
    version: Literal[1] = 1
    parser_version: Literal[
        "fixture-json/1.0",
        "nmap-xml/1.0",
        "httpx-jsonl/1.0",
        "zap-json/1.0",
        "nuclei-jsonl/1.0",
        "source-json/1.0",
        "sarif/2.1.0",
        "dependency-json/1.0",
        "configuration/1.0",
    ] = "fixture-json/1.0"
    coverage: Literal["unavailable"] = "unavailable"
    eligible_for_metrics: Literal[False] = False


@dataclass(frozen=True, kw_only=True)
class DependencyPreview(ImportPreview):
    inventory: tuple[DependencyPackage, ...]
    import_status: Literal["parsed", "partial"]


@dataclass(frozen=True, kw_only=True)
class NucleiPreview(ImportPreview):
    import_status: Literal["parsed", "partial"]
    rejected_lines: tuple[int, ...]


# Only structural route words survive. Arbitrary identifiers are not evidence locators.
_ROUTE_WORDS = frozenset(
    [
        "api",
        "account",
        "accounts",
        "auth",
        "dashboard",
        "files",
        "items",
        "login",
        "logout",
        "orders",
        "profile",
        "projects",
        "reports",
        "search",
        "session",
        "settings",
        "users",
    ]
)


def sanitize_location(uri: object) -> tuple[str, str]:
    if not isinstance(uri, str) or len(uri) > 2048 or not uri.isascii():
        raise InvalidReport("Invalid report location")
    try:
        # Keep paths, query strings and fragments out of urlsplit's process-wide cache.
        scheme, separator, rest = uri.partition("://")
        authority, _, path = rest.partition("#")[0].partition("?")[0].partition("/")
        if not separator or "@" in authority:
            raise ValueError
        parts = urlsplit(scheme + separator + authority)
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username is not None
            or parts.port == 0
            or "\\" in uri
            or any(ord(c) <= 32 for c in uri)
        ):
            raise ValueError
    except ValueError:
        raise InvalidReport("Invalid report location") from None
    segments = [
        s if s in _ROUTE_WORDS or re.fullmatch(r"v[0-9]{1,2}", s) else "{redacted}"
        for s in path.split("/")
        if s
    ]
    return parts.hostname.removesuffix("."), "/" + "/".join(segments)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InvalidReport("Duplicate JSON field")
    return result


def reject_schema_version(fields: Iterable[str]) -> None:
    """Unversioned subsets cannot claim compatibility with a declared schema."""
    if any(key.lower().replace("_", "").replace("-", "") == "schemaversion" for key in fields):
        raise InvalidReport("Unsupported schema version")


def validate_provenance(project_id: UUID, actor_id: UUID) -> None:
    if not isinstance(project_id, UUID) or not isinstance(actor_id, UUID):
        raise InvalidReport("Invalid provenance")


def validate_input(document: bytes, project_id: UUID, actor_id: UUID) -> None:
    validate_provenance(project_id, actor_id)
    if type(document) is not bytes or not 0 < len(document) <= MAX_BYTES:
        raise InvalidReport("Expected 1 to 65536 local document bytes")


def _invalid_number(_: str) -> None:
    raise InvalidReport("Invalid JSON number")


def decode_json(document: bytes) -> object:
    try:
        return json.loads(
            document.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_invalid_number,
        )
    except InvalidReport:
        raise
    except ValueError, RecursionError:
        raise InvalidReport("Malformed UTF-8 JSON") from None


def parse_fixture(document: bytes, *, project_id: UUID, actor_id: UUID) -> ImportPreview:
    """Normalize a closed vocabulary. No paths, free text, references or tool inputs."""
    validate_input(document, project_id, actor_id)
    return normalize_fixture(
        document, decode_json(document), project_id=project_id, actor_id=actor_id
    )


def normalize_fixture(
    document: bytes,
    data: object,
    *,
    project_id: UUID,
    actor_id: UUID,
) -> ImportPreview:
    if not isinstance(data, dict) or data.keys() != {"version", "observations"}:
        raise InvalidReport("Invalid fixture fields")
    if type(data["version"]) is not int or data["version"] != 1:
        raise InvalidReport("Unsupported fixture version")
    rows = data["observations"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_OBSERVATIONS:
        raise InvalidReport("Expected 1 to 64 observations")

    seen: dict[tuple[str, str], Severity] = {}
    observations: list[Observation] = []
    warnings: list[str] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or row.keys() != {"rule", "component", "severity"}:
            raise InvalidReport("Invalid observation fields")
        rule, component, level = row["rule"], row["component"], row["severity"]
        if not (
            isinstance(rule, str)
            and rule in RULES
            and isinstance(component, str)
            and component in COMPONENTS
            and isinstance(level, str)
            and level.isascii()
            and len(level) <= 8
        ):
            raise InvalidReport("Invalid fixture observation")
        try:
            severity = Severity(level.lower())
        except ValueError:
            raise InvalidReport("Invalid severity") from None
        key = (rule, component)
        if key in seen:
            if seen[key] != severity:
                raise InvalidReport("Conflicting duplicate observation")
            warnings.append(f"Duplicate observation at index {index} ignored")
            continue
        seen[key] = severity
        observations.append(Observation(rule, RULES[rule], component, severity, index))
    return ImportPreview(
        provenance=Provenance(project_id, actor_id),
        source_sha256=hashlib.sha256(document).hexdigest(),
        observations=tuple(observations),
        warnings=tuple(warnings),
    )
