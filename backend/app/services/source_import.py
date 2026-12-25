"""Allowlisted metadata from saved source reports. Paths are lexical identifiers only."""

import hashlib
import re
from collections.abc import Iterator
from typing import Literal
from uuid import UUID

from app.services.report_import import (
    MAX_OBSERVATIONS,
    ImportPreview,
    InvalidReport,
    Provenance,
    SourceObservation,
    reject_schema_version,
)

type Tool = Literal["semgrep", "gitleaks"]
type Fields = dict[str, object]


def _object(value: object) -> Fields:
    if not isinstance(value, dict):
        raise InvalidReport("Expected a source report object")
    return value


def _rows(value: object) -> list[object]:
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_OBSERVATIONS:
        raise InvalidReport("Invalid source report count")
    return value


def _single(value: object) -> Fields:
    rows = _rows(value)
    if len(rows) != 1:
        raise InvalidReport("Expected one source location or revision")
    return _object(rows[0])


def _path(value: object) -> str:
    if isinstance(value, str) and len(value) <= 512:
        path = value.removeprefix("./")
        if all(
            part not in (".", "..") and re.fullmatch(r"[A-Za-z0-9_.-]{1,255}", part)
            for part in path.split("/")
        ):
            return path
    raise InvalidReport("Expected a repository-relative path")


def _line(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not 1 <= value <= 2**31 - 1:
        raise InvalidReport("Invalid source line")
    return value


def _finding(
    tool: Tool,
    index: int,
    rule: object,
    path: object,
    previous: object,
    start: object,
    end: object,
    revision: object,
) -> SourceObservation:
    if not isinstance(rule, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", rule):
        raise InvalidReport("Invalid source rule ID")
    if revision is not None:
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-fA-F]{7,64}", revision):
            raise InvalidReport("Invalid source revision")
        revision = revision.lower()
    first, last = _line(start), _line(end)
    if last is not None and (first is None or last < first):
        raise InvalidReport("Invalid source range")
    return SourceObservation(
        tool,
        rule,
        _path(path),
        None if previous is None else _path(previous),
        first,
        last,
        revision,
        index,
    )


def _sarif(data: Fields) -> Iterator[SourceObservation]:
    if data.get("version") != "2.1.0" or data.keys() - {"version", "$schema", "runs"}:
        raise InvalidReport("Unsupported SARIF document")
    index = 0
    for raw in _rows(data["runs"]):
        run = _object(raw)
        driver = _object(_object(run.get("tool")).get("driver"))
        name = driver.get("name")
        if (
            not isinstance(name, str)
            or name.lower() not in ("semgrep", "gitleaks")
            or "externalPropertyFileReferences" in run
        ):
            raise InvalidReport("Unsupported SARIF run")
        tool: Tool = "semgrep" if name.lower() == "semgrep" else "gitleaks"
        revision = None
        if "versionControlProvenance" in run:
            revision = _single(run["versionControlProvenance"]).get("revisionId")
        for item in _rows(run.get("results")):
            row = _object(item)
            location = _object(_single(row.get("locations")).get("physicalLocation"))
            artifact = _object(location.get("artifactLocation"))
            if artifact.keys() != {"uri"}:
                raise InvalidReport("Expected a direct relative SARIF URI")
            region = _object(location.get("region", {}))
            properties = _object(row.get("properties", {}))
            yield _finding(
                tool,
                index,
                row.get("ruleId"),
                artifact["uri"],
                properties.get("previousPath"),
                region.get("startLine"),
                region.get("endLine"),
                revision,
            )
            index += 1


def _native(data: Fields | list[object]) -> Iterator[SourceObservation]:
    if isinstance(data, list):
        for index, item in enumerate(_rows(data)):
            row = _object(item)
            reject_schema_version(row)
            for key in ("Secret", "Match"):
                if row.get(key) not in (None, "", "REDACTED", "[REDACTED]", "***"):
                    raise InvalidReport("Only redacted Gitleaks summaries are accepted")
            yield _finding(
                "gitleaks",
                index,
                row.get("RuleID"),
                row.get("File"),
                row.get("PreviousFile"),
                row.get("StartLine"),
                row.get("EndLine"),
                row.get("Commit"),
            )
        return
    if data.keys() - {
        "results",
        "revision",
        "version",
        "errors",
        "paths",
        "time",
        "skipped_rules",
        "interfile_languages_requested",
        "engine_requested",
    }:
        raise InvalidReport("Unsupported Semgrep document")
    for index, item in enumerate(_rows(data["results"])):
        row = _object(item)
        yield _finding(
            "semgrep",
            index,
            row.get("check_id"),
            row.get("path"),
            row.get("previous_path"),
            _object(row.get("start", {})).get("line"),
            _object(row.get("end", {})).get("line"),
            data.get("revision"),
        )


def normalize_source(
    document: bytes, data: Fields | list[object], *, project_id: UUID, actor_id: UUID
) -> ImportPreview:
    """Called after common byte, identity and duplicate-key checks."""
    observations: list[SourceObservation] = []
    warnings: list[str] = []
    if isinstance(data, dict) and "runs" in data:
        provenance = Provenance(project_id, actor_id, "sarif")
        rows = _sarif(data)
    else:
        provenance = Provenance(
            project_id, actor_id, "gitleaks_json" if isinstance(data, list) else "semgrep_json"
        )
        rows = _native(data)
    for finding in rows:
        if len(observations) >= MAX_OBSERVATIONS:
            raise InvalidReport("Too many source results")
        observations.append(finding)
        if finding.start_line is None:
            warnings.append(f"Result {finding.source_index}: source line unavailable")
        if finding.source_revision is None:
            warnings.append(f"Result {finding.source_index}: source revision unavailable")
    return ImportPreview(
        provenance,
        hashlib.sha256(document).hexdigest(),
        tuple(observations),
        tuple(warnings),
        parser_version="sarif/2.1.0" if provenance.source == "sarif" else "source-json/1.0",
    )
