"""Bounded, single-use preview reader for saved Nuclei HTTP JSON Lines."""

import hashlib
import re
from uuid import UUID

from app.models.enums import Severity
from app.services.report_import import (
    MAX_BYTES,
    MAX_OBSERVATIONS,
    InvalidReport,
    NucleiObservation,
    NucleiPreview,
    Provenance,
    decode_json,
    reject_schema_version,
    sanitize_location,
    validate_provenance,
)

MAX_LINE_BYTES = 8192


class DocumentTooLarge(InvalidReport):
    """The whole upload must be rejected, even if earlier lines were valid."""


class NucleiReader:
    def __init__(self, *, project_id: UUID, actor_id: UUID, project_url: str) -> None:
        validate_provenance(project_id, actor_id)
        self.provenance = Provenance(project_id, actor_id, "nuclei_jsonl")
        self._host, _ = sanitize_location(project_url)
        self._digest = hashlib.sha256()
        self._size = 0
        self._closed = False
        self._line = bytearray()
        self._number = 0
        self._seen: set[tuple[str, str | None, bytes, str]] = set()
        self._observations: list[NucleiObservation] = []
        self._warnings: list[str] = []
        self._rejected: list[int] = []

    def feed(self, chunk: bytes) -> None:
        if self._closed:
            raise InvalidReport("Reader closed")
        if type(chunk) is not bytes:
            self._closed = True
            raise InvalidReport("Expected local document bytes")
        if len(chunk) > MAX_BYTES - self._size:
            self._closed = True
            raise DocumentTooLarge("Report exceeds the byte limit")
        self._size += len(chunk)
        self._digest.update(chunk)
        start = 0
        while start < len(chunk):
            newline = chunk.find(b"\n", start)
            end = len(chunk) if newline == -1 else newline
            # Keep room for CRLF and one overflow byte. Never decode a truncated row.
            remaining = MAX_LINE_BYTES + 2 - len(self._line)
            self._line.extend(chunk[start : min(end, start + remaining)])
            if newline == -1:
                break
            self._consume()
            start = end + 1

    def _consume(self) -> None:
        self._number += 1
        if self._number > MAX_OBSERVATIONS:
            self._closed = True
            raise InvalidReport("Too many Nuclei lines")
        line = bytes(self._line).removesuffix(b"\r")
        self._line.clear()
        try:
            if len(line) > MAX_LINE_BYTES:
                raise InvalidReport("Line exceeds byte limit")
            self._record(decode_json(line))
        except InvalidReport as exc:
            self._rejected.append(self._number)
            self._warnings.append(f"Line {self._number}: {exc}")

    def _record(self, row: object) -> None:
        if not isinstance(row, dict) or row.get("type", "http") != "http":
            raise InvalidReport("Expected an HTTP result")
        reject_schema_version(row)
        rule = row.get("template-id")
        if not isinstance(rule, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}", rule):
            raise InvalidReport("Invalid rule ID")
        version = row.get("nuclei-version", row.get("tool-version"))
        if "tool-version" in row and row["tool-version"] != version:
            raise InvalidReport("Conflicting tool versions")
        if version is not None and (
            not isinstance(version, str)
            or not re.fullmatch(r"v?[0-9]{1,4}(?:\.[0-9]{1,4}){1,2}", version)
        ):
            raise InvalidReport("Invalid tool version")
        info = row.get("info")
        severity = info.get("severity") if isinstance(info, dict) else None
        if (
            not isinstance(severity, str)
            or not severity.isascii()
            or severity.lower() not in Severity
        ):
            raise InvalidReport("Unsupported severity")
        uri = row.get("matched-at")
        if not isinstance(uri, str):
            raise InvalidReport("Missing location")
        host, location = sanitize_location(uri)
        # Distinct locations can redact to the same path. Never return the location hash.
        key = (rule, version, hashlib.sha256(uri.encode()).digest(), severity.lower())
        if key in self._seen:
            self._warnings.append(f"Line {self._number}: duplicate ignored")
            return
        self._seen.add(key)
        self._observations.append(
            NucleiObservation(rule, version, location, severity, self._number, host != self._host)
        )

    def finish(self) -> NucleiPreview:
        if self._closed:
            raise InvalidReport("Reader closed")
        self._closed = True
        if self._line:
            self._consume()
        if not self._observations:
            numbers = ", ".join(map(str, self._rejected))
            raise InvalidReport(
                f"No usable Nuclei results. Rejected lines: {numbers}"
                if numbers
                else "Empty Nuclei document"
            )
        return NucleiPreview(
            provenance=self.provenance,
            source_sha256=self._digest.hexdigest(),
            parser_version="nuclei-jsonl/1.0",
            observations=tuple(self._observations),
            warnings=tuple(self._warnings),
            import_status="partial" if self._rejected else "parsed",
            rejected_lines=tuple(self._rejected),
        )
