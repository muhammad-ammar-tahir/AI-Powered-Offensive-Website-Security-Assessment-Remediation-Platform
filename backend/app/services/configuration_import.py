"""Pure metadata readers. Never expose targets, free text or inferred compliance."""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal
from uuid import UUID

from app.services.report_import import (
    MAX_OBSERVATIONS,
    ConfigurationObservation,
    ImportPreview,
    InvalidReport,
    Provenance,
    reject_schema_version,
    validate_input,
)

_PROTOCOLS = {"SSLv2", "SSLv3", "TLS1", "TLS1_1", "TLS1_2", "TLS1_3"}
_CERTIFICATE = {"cert_expirationStatus", "cert_notAfter", "cert_notBefore"}
_SETTINGS = {"firewall_active", "firewall_installed", "ssh_permit_root_login", "hardening_index"}
_VALUES = {
    "enabled",
    "disabled",
    "yes",
    "no",
    "active",
    "inactive",
    "offered",
    "not offered",
    "expired",
    "valid",
    "aktiv",
    "inaktiv",
    "ja",
    "nein",
    "angeboten",
    "nicht angeboten",
    "aktiviert",
    "deaktiviert",
    "abgelaufen",
    "oui",
    "non",
    "activé",
    "désactivé",
    "expiré",
}
_SKIP = {"skipped", "not tested", "not checked", "übersprungen", "nicht getestet", "ignoré"}
_SEVERITIES = {
    "OK",
    "INFO",
    "WARN",
    "WARNING",
    "LOW",
    "MEDIUM",
    "HIGH",
    "CRITICAL",
    "FATAL",
    "SKIPPED",
}


def _date(value: object) -> date | None:
    if value is None:
        return None
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise InvalidReport("Expected an ISO calendar date")


def _value(value: object, key: str) -> str | None:
    if key == "hardening_index":
        return (
            value if isinstance(value, str) and re.fullmatch(r"(?:[0-9]{1,2}|100)", value) else None
        )
    if isinstance(value, str):
        text = value.strip()
        if text.casefold() in _VALUES:
            return text
        if key in _CERTIFICATE and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
            _date(text)
            return text
    return None


@dataclass
class _Review:
    reviewed: date | None
    until: date | None
    as_of: date | None
    items: list[ConfigurationObservation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)

    def add(self, item: ConfigurationObservation) -> None:
        if len(self.items) >= MAX_OBSERVATIONS:
            raise InvalidReport("Too many configuration observations")
        if item.skipped:
            self.warn("Skipped checks provide no evidence")
        if item.observed is not None and any(
            old.property == item.property
            and old.target_index == item.target_index
            and old.port == item.port
            and old.observed is not None
            and old.observed.casefold() != item.observed.casefold()
            for old in self.items
        ):
            self.warn("Differing observations retained for review")
        self.items.append(item)

    def freshness(self) -> Literal["expired", "undated", "dated"]:
        if self.until:
            if self.as_of is None:
                raise InvalidReport("A reference date is required for expiring evidence")
            if self.until < self.as_of:
                return "expired"
        return "dated" if self.reviewed else "undated"

    def finish(self, document: bytes, provenance: Provenance) -> ImportPreview:
        if not self.items:
            raise InvalidReport("No supported configuration evidence")
        if self.freshness() == "expired":
            self.warn("Evidence validity has expired")
        if self.reviewed is None:
            self.warn("Review date unavailable")
        if self.reviewed and self.as_of and self.reviewed > self.as_of:
            self.warn("Review date is in the future")
        return ImportPreview(
            provenance,
            hashlib.sha256(document).hexdigest(),
            tuple(self.items),
            tuple(self.warnings),
            parser_version="configuration/1.0",
        )


def _rows(value: object) -> list[dict[str, object]]:
    if (
        not isinstance(value, list)
        or len(value) > MAX_OBSERVATIONS
        or not all(isinstance(v, dict) for v in value)
    ):
        raise InvalidReport("Invalid testssl.sh list")
    return value


def _port(value: object) -> int | None:
    if value is None:
        return None
    if (
        isinstance(value, (int, str))
        and re.fullmatch(r"[0-9]{1,5}", str(value))
        and 1 <= int(value) <= 65535
    ):
        return int(value)
    raise InvalidReport("Invalid evidence port")


def normalize_testssl(
    document: bytes,
    data: dict[str, object] | list[object],
    *,
    project_id: UUID,
    actor_id: UUID,
    as_of: date | None,
) -> ImportPreview:
    flat = isinstance(data, list)
    if isinstance(data, dict):
        reject_schema_version(data)
        if data.keys() & {"results", "runs", "site", "Results", "dependencies", "observations"}:
            raise InvalidReport("Ambiguous report format")
        review = _Review(_date(data.get("review_date")), _date(data.get("valid_until")), as_of)
        targets = _rows(data["scanResult"])
    else:
        review = _Review(None, None, as_of)
        targets = [{"flat": data}]
    for target_index, target in enumerate(targets):
        reject_schema_version(target)
        if not flat and target.keys() - {
            "targetHost",
            "ip",
            "port",
            "service",
            "protocols",
            "serverDefaults",
        }:
            review.warn("Unsupported target fields omitted")
        for group in ("flat",) if flat else ("protocols", "serverDefaults"):
            for index, row in enumerate(_rows(target.get(group, []))):
                reject_schema_version(row)
                key = row.get("id")
                if not isinstance(key, str) or key not in _PROTOCOLS | _CERTIFICATE:
                    review.warn("Unsupported TLS check omitted")
                    continue
                if "skipped" in row and type(row["skipped"]) is not bool:
                    raise InvalidReport("Invalid skipped flag")
                finding = row.get("finding", "")
                severity = row.get("severity")
                if not isinstance(severity, str) or severity not in _SEVERITIES:
                    severity = None
                    review.warn("Unknown TLS severity")
                skipped = (
                    severity == "SKIPPED"
                    or (isinstance(finding, str) and finding.strip().casefold() in _SKIP)
                    or (
                        isinstance(row.get("status"), str)
                        and str(row["status"]).casefold() in _SKIP
                    )
                    or row.get("skipped") is True
                )
                if not skipped and (not isinstance(finding, str) or not finding.strip()):
                    raise InvalidReport("Missing TLS finding")
                observed = None if skipped else _value(finding, key)
                if observed is None and not skipped:
                    review.warn("Unrecognized TLS value withheld")
                expected = _value(row.get("expected"), key)
                if "expected" in row and expected is None:
                    review.warn("Unrecognized expected value withheld")
                review.add(
                    ConfigurationObservation(
                        key,
                        observed,
                        expected,
                        "protocols" if key in _PROTOCOLS else "serverDefaults",
                        index,
                        review.reviewed,
                        review.until,
                        review.freshness(),
                        index if flat else target_index,
                        _port(target.get("port", row.get("port"))),
                        None if skipped or (observed is None and severity == "OK") else severity,
                        skipped,
                    )
                )
    return review.finish(document, Provenance(project_id, actor_id, "testssl_json"))


def parse_lynis(
    document: bytes, *, project_id: UUID, actor_id: UUID, as_of: date | None = None
) -> ImportPreview:
    validate_input(document, project_id, actor_id)
    try:
        lines = document.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        raise InvalidReport("Expected UTF-8 Lynis text") from None
    metadata: dict[str, str] = {}
    records: list[tuple[int, str, str]] = []
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        reject_schema_version((key,))
        if not sep or not re.fullmatch(r"[a-zA-Z0-9_]+(?:\[\])?", key):
            raise InvalidReport("Malformed Lynis field")
        if (
            key in ("review_date", "valid_until")
            or key.startswith("expected_")
            and key[9:] in _SETTINGS
        ):
            if key in metadata:
                raise InvalidReport("Duplicate Lynis metadata")
            metadata[key] = value
        else:
            records.append((number, key, value))
    review = _Review(_date(metadata.get("review_date")), _date(metadata.get("valid_until")), as_of)
    for number, key, value in records:
        if key in ("warning[]", "suggestion[]", "test_skipped[]", "tests_skipped[]"):
            check = value.partition("|")[0]
            if not re.fullmatch(r"[A-Z]{2,12}-[0-9]{4}", check):
                raise InvalidReport("Invalid Lynis check identifier")
            category: Literal["warning", "suggestion", "skipped"] = "skipped"
            if key == "warning[]":
                category = "warning"
            elif key == "suggestion[]":
                category = "suggestion"
            review.add(
                ConfigurationObservation(
                    check,
                    None,
                    None,
                    category,
                    number,
                    review.reviewed,
                    review.until,
                    review.freshness(),
                    skipped=category == "skipped",
                )
            )
        elif key in _SETTINGS:
            skipped = value.strip().casefold() in _SKIP
            observed = _value(value, key)
            expected = _value(metadata.get("expected_" + key), key)
            if observed is None and not skipped:
                review.warn("Unrecognized Lynis value withheld")
            if "expected_" + key in metadata and expected is None:
                review.warn("Unrecognized expected value withheld")
            review.add(
                ConfigurationObservation(
                    key,
                    observed,
                    expected,
                    "configuration",
                    number,
                    review.reviewed,
                    review.until,
                    review.freshness(),
                    skipped=skipped,
                )
            )
        else:
            review.warn("Unsupported Lynis fields omitted")
    return review.finish(document, Provenance(project_id, actor_id, "lynis_report"))
