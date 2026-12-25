"""Offline projection of Trivy v2 and Dependency-Check 1.1 JSON metadata."""

import hashlib
import re
from uuid import UUID

from app.services.report_import import (
    MAX_OBSERVATIONS,
    DependencyIssue,
    DependencyPackage,
    DependencyPreview,
    InvalidReport,
    Provenance,
)

type Fields = dict[str, object]


def _rows(value: object) -> list[Fields]:
    if (
        not isinstance(value, list)
        or len(value) > MAX_OBSERVATIONS
        or not all(isinstance(row, dict) for row in value)
    ):
        raise InvalidReport("Invalid dependency list")
    return value


def _token(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9_][A-Za-z0-9_.:+~-]{0,127}", value
    ):
        raise InvalidReport("Invalid dependency identifier")
    return value


def _optional(value: object) -> str | None:
    return None if value in (None, "") else _token(value)


def _package(ecosystem: object, name: object, version: object) -> DependencyPackage:
    if (
        not isinstance(name, str)
        or len(name) > 256
        or not re.fullmatch(
            r"@?[A-Za-z0-9_][A-Za-z0-9_.+-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.+-]*)*", name
        )
    ):
        raise InvalidReport("Invalid package name")
    return DependencyPackage(_token(ecosystem), name, _optional(version))


def _purl(value: object) -> DependencyPackage:
    if not isinstance(value, str):
        raise InvalidReport("Expected a package URL identifier")
    match = re.fullmatch(r"pkg:([a-z][a-z0-9.+-]*)/([^@?#]+)(?:@([^@?#]+))?", value)
    if not match:
        raise InvalidReport("Unsupported package URL identifier")
    ecosystem, name, version = match.groups()
    if ecosystem == "npm" and name.startswith("%40"):
        name = "@" + name[3:]
    return _package(ecosystem, name, version)


def _tokens(value: object) -> tuple[str, ...]:
    if value in (None, ""):
        return ()
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",")]
    if not isinstance(value, list) or len(value) > MAX_OBSERVATIONS:
        raise InvalidReport("Invalid advisory identifiers or fixes")
    return tuple(dict.fromkeys(_token(item) for item in value))


def _issue(package: DependencyPackage, row: Fields, *, trivy: bool) -> DependencyIssue:
    advisory = _token(row.get("VulnerabilityID" if trivy else "name"))
    aliases = _tokens(row.get("Aliases" if trivy else "aliases"))
    fixes = _tokens(row.get("FixedVersion" if trivy else "fixedVersion"))
    fixes += _tokens(row.get("FixedVersions" if trivy else "fixedVersions"))
    return DependencyIssue(
        package,
        advisory,
        tuple(alias for alias in aliases if alias != advisory),
        _optional(row.get("Severity" if trivy else "severity")),
        _optional(row.get("SeveritySource" if trivy else "source")),
        tuple(dict.fromkeys(fixes)) or None,
    )


def normalize_dependencies(
    document: bytes, data: Fields, *, project_id: UUID, actor_id: UUID
) -> DependencyPreview:
    trivy = "Results" in data
    if trivy:
        if (
            type(data.get("SchemaVersion")) is not int
            or data["SchemaVersion"] != 2
            or data.keys()
            - {
                "SchemaVersion",
                "ReportID",
                "CreatedAt",
                "ArtifactID",
                "ArtifactName",
                "ArtifactType",
                "Metadata",
                "Results",
                "Errors",
            }
        ):
            raise InvalidReport("Unsupported Trivy report")
    elif data.get("reportSchema") != "1.1" or data.keys() - {
        "reportSchema",
        "scanInfo",
        "projectInfo",
        "dependencies",
        "analysisExceptions",
    }:
        raise InvalidReport("Unsupported Dependency-Check report")

    rows = _rows(data["Results" if trivy else "dependencies"])
    inventory: list[DependencyPackage] = []
    issues: list[DependencyIssue] = []
    warnings: list[str] = []
    if not rows or data.get("Errors") or data.get("analysisExceptions"):
        warnings.append("Empty or incomplete dependency report")
    for index, row in enumerate(rows):
        if trivy:
            ecosystem = _token(row.get("Type"))
            for item in _rows(row.get("Packages", [])):
                inventory.append(_package(ecosystem, item.get("Name"), item.get("Version")))
            for issue in _rows(row.get("Vulnerabilities", [])):
                package = _package(ecosystem, issue.get("PkgName"), issue.get("InstalledVersion"))
                issues.append(_issue(package, issue, trivy=True))
            if not row.get("Packages") or "Vulnerabilities" not in row or row.get("Errors"):
                warnings.append(f"Result {index}: incomplete inventory or issue data")
        else:
            packages = _rows(row.get("packages", []))
            # Several candidate identities cannot safely be assigned the same advisories.
            if len(packages) != 1:
                warnings.append(
                    f"Dependency {index}: missing or ambiguous package identity, skipped"
                )
                continue
            package = _purl(packages[0].get("id"))
            inventory.append(package)
            for issue in _rows(row.get("vulnerabilities", [])):
                issues.append(_issue(package, issue, trivy=False))
            if "vulnerabilities" not in row or row.get("analysisExceptions"):
                warnings.append(f"Dependency {index}: incomplete issue data")
        if len(inventory) + len(issues) > MAX_OBSERVATIONS:
            raise InvalidReport("Too many dependency records")
    if any(p.version is None for p in inventory) or any(i.package.version is None for i in issues):
        warnings.append("Some package versions are unknown")
    return DependencyPreview(
        Provenance(project_id, actor_id, "trivy_json" if trivy else "dependency_check_json"),
        hashlib.sha256(document).hexdigest(),
        tuple(issues),
        tuple(warnings),
        parser_version="dependency-json/1.0",
        inventory=tuple(inventory),
        import_status="partial" if warnings else "parsed",
    )
