"""Saved ZAP JSON preview. Keep raw instance fields outside the output model."""

import hashlib
import re
from dataclasses import replace
from datetime import date
from html.parser import HTMLParser
from uuid import UUID

from app.models.enums import Severity
from app.services.configuration_import import normalize_testssl
from app.services.dependency_import import normalize_dependencies
from app.services.report_import import (
    MAX_OBSERVATIONS,
    ImportPreview,
    InvalidReport,
    Provenance,
    ZapAlert,
    ZapInstance,
    decode_json,
    normalize_fixture,
    sanitize_location,
    validate_input,
)
from app.services.source_import import normalize_source

_RISK = {"0": Severity.INFO, "1": Severity.LOW, "2": Severity.MEDIUM, "3": Severity.HIGH}
_CONFIDENCE = {"0": "false_positive", "1": "low", "2": "medium", "3": "high", "4": "confirmed"}
_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
_ALERT_KEYS = set(
    [
        "pluginid",
        "alertRef",
        "alert",
        "name",
        "riskcode",
        "confidence",
        "riskdesc",
        "desc",
        "instances",
        "count",
        "solution",
        "otherinfo",
        "reference",
        "cweid",
        "wascid",
        "sourceid",
        "tags",
    ]
)
_INSTANCE_KEYS = set(
    [
        "uri",
        "method",
        "param",
        "attack",
        "evidence",
        "otherinfo",
        "requestHeader",
        "requestBody",
        "responseHeader",
        "responseBody",
        "request",
        "response",
        "messageId",
    ]
)


class _SolutionText(HTMLParser):
    """Allow simple formatting and anchor text. Never emit attributes or markup."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in {"p", "br", "a", "strong", "em", "b", "i", "code", "ul", "ol", "li"}:
            raise InvalidReport("Unsupported remediation markup")
        if tag in {"p", "br", "li"}:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"p", "li"}:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _remediation(value: object) -> str:
    if not isinstance(value, str) or len(value) > 4096:
        raise InvalidReport("Invalid remediation")
    parser = _SolutionText()
    try:
        parser.feed(value)
        parser.close()
    except AssertionError, ValueError:
        return "[redacted]"
    text = " ".join("".join(parser.parts).split())
    text = re.sub(r"(?i)\b[a-z][a-z0-9+.-]*://\S+|\bwww\.\S+", "[link]", text)
    # Do not partially reproduce a credential, encoded fragment or suspicious markup.
    if not text.isprintable() or re.search(
        r"(?i)[<>@=\\%]|\b(?:bearer|basic)\s+|(?:token|secret|password|cookie|api[-_ ]?key)"
        r"\s*[:=]|[\w.-]{24,}|\b[0-9a-f]{12,}\b|\w+[_-]\w+[_-]\w+|\w*[a-z]\w*\d\w{5,}",
        text,
    ):
        return "[redacted]"
    return text


def _code(value: object) -> str:
    return str(value) if type(value) in (int, str) else ""


def parse_json_preview(
    document: bytes,
    *,
    project_id: UUID,
    actor_id: UUID,
    project_url: str,
    as_of: date | None = None,
) -> ImportPreview:
    validate_input(document, project_id, actor_id)
    data = decode_json(document)
    if (isinstance(data, dict) and "scanResult" in data) or (
        isinstance(data, list)
        and data
        and isinstance(data[0], dict)
        and "id" in data[0]
        and ("finding" in data[0] or "severity" in data[0] or "skipped" in data[0])
    ):
        return normalize_testssl(
            document, data, project_id=project_id, actor_id=actor_id, as_of=as_of
        )
    if isinstance(data, dict) and ("Results" in data or "dependencies" in data):
        return normalize_dependencies(document, data, project_id=project_id, actor_id=actor_id)
    if isinstance(data, list) or isinstance(data, dict) and ("runs" in data or "results" in data):
        return normalize_source(document, data, project_id=project_id, actor_id=actor_id)
    if not isinstance(data, dict) or "site" not in data:
        return normalize_fixture(document, data, project_id=project_id, actor_id=actor_id)

    version = data.get("@version", "2.0")
    if not isinstance(version, str) or not re.fullmatch(
        r"2[.][0-9]{1,3}(?:[.][0-9]{1,3})?", version
    ):
        raise InvalidReport("Unsupported ZAP version")
    sites = data["site"]
    if (
        data.keys() - {"@version", "@generated", "@programName", "site"}
        or not isinstance(sites, list)
        or len(sites) != 1
        or not isinstance(sites[0], dict)
        or sites[0].keys() - {"@name", "@host", "@port", "@ssl", "alerts"}
    ):
        raise InvalidReport("Expected a single ZAP site")
    site = sites[0]
    chosen, _ = sanitize_location(project_url)
    host, _ = sanitize_location(site.get("@name"))
    alerts = site.get("alerts")
    if not isinstance(alerts, list) or not 1 <= len(alerts) <= MAX_OBSERVATIONS:
        raise InvalidReport("Invalid ZAP alert count")

    groups: dict[str, ZapAlert] = {}
    seen: set[tuple[str, str, str, str]] = set()
    warnings: list[str] = []
    total = 0
    for i, alert in enumerate(alerts):
        if not isinstance(alert, dict) or alert.keys() - _ALERT_KEYS:
            raise InvalidReport("Unsupported ZAP alert")
        plugin = _code(alert.get("pluginid"))
        ref = _code(alert.get("alertRef", plugin))
        if not re.fullmatch(r"[0-9]{1,9}", plugin) or not re.fullmatch(
            r"[0-9]{1,9}(?:-[0-9]{1,6})?", ref
        ):
            raise InvalidReport("Invalid ZAP alert ID")
        risk = _RISK.get(_code(alert.get("riskcode")))
        confidence = _CONFIDENCE.get(_code(alert.get("confidence")), "unknown")
        if risk is None:
            warnings.append(f"Unknown or missing risk at alert {i}")
        if confidence == "unknown":
            warnings.append(f"Unknown or missing confidence at alert {i}")
        solution = _remediation(alert.get("solution", ""))
        previous = groups.get(ref)
        group = ZapAlert(ref, plugin, risk, confidence, solution, (), host != chosen)
        if previous:
            if replace(previous, instances=(), review_required=host != chosen) != group:
                raise InvalidReport("Conflicting ZAP alert metadata")
            group = previous
        rows = alert.get("instances")
        if not isinstance(rows, list) or not rows:
            raise InvalidReport("Missing ZAP instances")
        total += len(rows)
        if total > MAX_OBSERVATIONS:
            raise InvalidReport("Too many ZAP instances")
        instances = list(group.instances)
        review = group.review_required
        for j, row in enumerate(rows):
            if not isinstance(row, dict) or row.keys() - _INSTANCE_KEYS:
                raise InvalidReport("Unsupported ZAP instance")
            method, uri, param = row.get("method"), row.get("uri"), row.get("param", "")
            if (
                not isinstance(method, str)
                or method not in _METHODS
                or not isinstance(uri, str)
                or not isinstance(param, str)
            ):
                raise InvalidReport("Invalid ZAP instance")
            location, route = sanitize_location(uri)
            review = review or location != chosen
            key = (ref, method, uri, param)
            if key in seen:
                warnings.append(f"Duplicate instance at alert {i}, index {j} ignored")
                continue
            seen.add(key)
            instances.append(ZapInstance(method, route, f"/site/0/alerts/{i}/instances/{j}"))
        groups[ref] = replace(group, instances=tuple(instances), review_required=review)
    if any(group.review_required for group in groups.values()):
        warnings.append("Site or instance differs from project host. Review required.")
    return ImportPreview(
        provenance=Provenance(project_id, actor_id, "zap_json"),
        source_sha256=hashlib.sha256(document).hexdigest(),
        parser_version="zap-json/1.0",
        observations=tuple(groups.values()),
        warnings=tuple(warnings),
    )
