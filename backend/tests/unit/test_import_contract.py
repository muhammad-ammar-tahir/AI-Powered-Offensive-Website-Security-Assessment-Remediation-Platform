"""S8. Original synthetic inputs and hand-authored expected outputs, no tool captures."""

import hashlib
import json
from dataclasses import dataclass
from datetime import date

import pytest
from fastapi.encoders import jsonable_encoder

from app.services.configuration_import import parse_lynis
from app.services.inventory_import import parse_inventory
from app.services.nuclei_import import NucleiReader
from app.services.report_import import MAX_BYTES, MAX_OBSERVATIONS, ImportPreview, InvalidReport
from app.services.zap_import import parse_json_preview
from tests.import_support import ACTOR, PROJECT, offline

HOST = "https://demo.invalid"
DAY = date(2026, 12, 24)
MARKER = "synthetic-private-marker-482169"
type Fields = dict[str, object]


def encoded(data: object) -> bytes:
    return json.dumps(data, separators=(",", ":")).encode()


@dataclass(frozen=True)
class Case:
    source: str
    parser: str
    document: bytes
    observations: list[Fields]
    warnings: tuple[str, ...] = ()
    extra: Fields | None = None


def read(source: str, document: bytes, replay: bool) -> ImportPreview:
    if source in ("nmap_xml", "httpx_jsonl"):
        return parse_inventory(
            document,
            source="nmap_xml" if source == "nmap_xml" else "httpx_jsonl",
            project_id=PROJECT,
            actor_id=ACTOR,
            project_url=HOST,
        )
    if source == "lynis_report":
        return parse_lynis(document, project_id=PROJECT, actor_id=ACTOR, as_of=DAY)
    if source == "nuclei_jsonl":
        reader = NucleiReader(project_id=PROJECT, actor_id=ACTOR, project_url=HOST)
        step = 17 if replay else len(document)
        for offset in range(0, len(document), step):
            reader.feed(document[offset : offset + step])
        return reader.finish()
    return parse_json_preview(
        document, project_id=PROJECT, actor_id=ACTOR, project_url=HOST, as_of=DAY
    )


FIXTURE = {
    "version": 1,
    "observations": [{"rule": "missing_label", "component": "api", "severity": "LOW"}],
}
XML = (
    b'<nmaprun scanner="nmap" xmloutputversion="1.05"><host>'
    b'<address addr="192.0.2.1" addrtype="ipv4"/></host></nmaprun>'
)
HTTPX = {"url": HOST, "status_code": 200}
ZAP = {
    "@version": "2.15.0",
    "site": [
        {
            "@name": HOST,
            "alerts": [
                {
                    "pluginid": "100",
                    "riskcode": "2",
                    "confidence": "3",
                    "solution": "Review settings.",
                    "instances": [
                        {
                            "method": "GET",
                            "uri": HOST + "/login?token=" + MARKER,
                            "evidence": MARKER,
                        }
                    ],
                }
            ],
        }
    ],
}
NUCLEI = {
    "template-id": "demo",
    "nuclei-version": "v3.2.1",
    "info": {"severity": "Low"},
    "matched-at": HOST + "/users/" + MARKER,
    "request": MARKER,
}
SEM = {
    "version": "1.0.0",
    "revision": "abc1234",
    "results": [
        {"check_id": "demo", "path": "src/a.py", "start": {"line": 2}, "extra": {"lines": MARKER}}
    ],
}
LEAK = {
    "RuleID": "demo",
    "File": "src/a.py",
    "StartLine": 2,
    "Commit": "abc1234",
    "Message": MARKER,
    "Secret": "REDACTED",
}
SARIF = {
    "version": "2.1.0",
    "runs": [
        {
            "tool": {"driver": {"name": "Semgrep"}},
            "versionControlProvenance": [{"revisionId": "abc1234"}],
            "results": [
                {
                    "ruleId": "demo",
                    "message": {"text": MARKER},
                    "locations": [
                        {
                            "physicalLocation": {
                                "artifactLocation": {"uri": "src/a.py"},
                                "region": {"startLine": 2},
                            }
                        }
                    ],
                }
            ],
        }
    ],
}
TRIVY = {
    "SchemaVersion": 2,
    "Results": [
        {
            "Type": "npm",
            "Packages": [{"Name": "demo", "Version": "1"}],
            "Vulnerabilities": [
                {
                    "VulnerabilityID": "DEMO-1",
                    "PkgName": "demo",
                    "InstalledVersion": "1",
                    "Severity": "LOW",
                    "Description": MARKER,
                }
            ],
        }
    ],
}
DC = {
    "reportSchema": "1.1",
    "dependencies": [
        {"packages": [{"id": "pkg:npm/demo@1"}], "filePath": MARKER, "vulnerabilities": []}
    ],
}
TLS = {"id": "TLS1_3", "finding": "offered", "severity": "OK", "ip": MARKER}
LYNIS = f"hostname={MARKER}\nreview_date=2026-12-01\nsuggestion[]=TEST-1234|{MARKER}".encode()

CODE: Fields = dict(
    rule_id="demo",
    path="src/a.py",
    previous_path=None,
    start_line=2,
    end_line=None,
    source_revision="abc1234",
    source_index=0,
    synthetic=True,
    tool="semgrep",
)
PACKAGE = dict(ecosystem="npm", name="demo", version="1")
CONFIG: Fields = dict(
    expected=None,
    valid_until=None,
    target_index=0,
    port=None,
    skipped=False,
    verified_fix=False,
    review_required=True,
    synthetic=True,
)
MATCH: Fields = dict(
    rule_id="demo",
    tool_version="v3.2.1",
    location="/users/{redacted}",
    original_severity="Low",
    source_line=1,
    review_required=False,
    synthetic=True,
)

ACCEPTED = [
    Case(
        "local_json_fixture",
        "fixture-json/1.0",
        encoded(FIXTURE),
        [
            dict(
                rule="missing_label",
                title="Label missing",
                component="api",
                severity="low",
                source_index=0,
                synthetic=True,
            )
        ],
    ),
    Case(
        "nmap_xml",
        "nmap-xml/1.0",
        XML,
        [
            dict(
                asset="192.0.2.1",
                labels=[],
                services=[],
                source_indices=[0],
                review_required=True,
                synthetic=True,
            )
        ],
        ("Asset identity differs from project host. Review required.",),
    ),
    Case(
        "httpx_jsonl",
        "httpx-jsonl/1.0",
        encoded(HTTPX),
        [
            dict(
                asset="demo.invalid",
                labels=[],
                services=[dict(transport="tcp", port=443, name="https", status_code=200)],
                source_indices=[0],
                review_required=False,
                synthetic=True,
            )
        ],
    ),
    Case(
        "zap_json",
        "zap-json/1.0",
        encoded(ZAP),
        [
            dict(
                alert_id="100",
                plugin_id="100",
                risk="medium",
                source_confidence="high",
                remediation="Review settings.",
                review_required=False,
                synthetic=True,
                instances=[
                    dict(
                        method="GET",
                        route="/login",
                        evidence_locator="/site/0/alerts/0/instances/0",
                    )
                ],
            )
        ],
    ),
    Case(
        "nuclei_jsonl",
        "nuclei-jsonl/1.0",
        encoded(NUCLEI),
        [MATCH],
        extra=dict(import_status="parsed", rejected_lines=[]),
    ),
    Case("semgrep_json", "source-json/1.0", encoded(SEM), [CODE]),
    Case("gitleaks_json", "source-json/1.0", encoded([LEAK]), [{**CODE, "tool": "gitleaks"}]),
    Case("sarif", "sarif/2.1.0", encoded(SARIF), [CODE]),
    Case(
        "trivy_json",
        "dependency-json/1.0",
        encoded(TRIVY),
        [
            dict(
                package=PACKAGE,
                advisory_id="DEMO-1",
                aliases=[],
                original_severity="LOW",
                severity_source=None,
                fixed_versions=None,
                synthetic=True,
            )
        ],
        extra=dict(inventory=[PACKAGE], import_status="parsed"),
    ),
    Case(
        "dependency_check_json",
        "dependency-json/1.0",
        encoded(DC),
        [],
        extra=dict(inventory=[PACKAGE], import_status="parsed"),
    ),
    Case(
        "testssl_json",
        "configuration/1.0",
        encoded([TLS]),
        [
            dict(
                CONFIG,
                property="TLS1_3",
                observed="offered",
                category="protocols",
                source_index=0,
                review_date=None,
                freshness="undated",
                source_severity="OK",
            )
        ],
        ("Review date unavailable",),
    ),
    Case(
        "lynis_report",
        "configuration/1.0",
        LYNIS,
        [
            dict(
                CONFIG,
                property="TEST-1234",
                observed=None,
                category="suggestion",
                source_index=3,
                review_date="2026-12-01",
                freshness="dated",
                source_severity=None,
            )
        ],
        ("Unsupported Lynis fields omitted",),
    ),
]
PARTIAL = [
    Case(
        "nuclei_jsonl",
        "nuclei-jsonl/1.0",
        encoded(NUCLEI) + b"\n{",
        [MATCH],
        ("Line 2: Malformed UTF-8 JSON",),
        dict(import_status="partial", rejected_lines=[2]),
    ),
    Case(
        "trivy_json",
        "dependency-json/1.0",
        encoded({"SchemaVersion": 2, "Results": []}),
        [],
        ("Empty or incomplete dependency report",),
        dict(import_status="partial", inventory=[]),
    ),
    Case(
        "dependency_check_json",
        "dependency-json/1.0",
        encoded(
            {"reportSchema": "1.1", "dependencies": [{"packages": [{"id": "pkg:npm/demo@1"}]}]}
        ),
        [],
        ("Dependency 0: incomplete issue data",),
        dict(import_status="partial", inventory=[PACKAGE]),
    ),
]
REJECTED = {
    "local_json_fixture": encoded({**FIXTURE, "version": 2}),
    "nmap_xml": XML.replace(b"1.05", b"9.99"),
    "httpx_jsonl": encoded({**HTTPX, "schema_version": 99}),
    "zap_json": encoded({**ZAP, "@version": "3.0"}),
    "nuclei_jsonl": encoded({**NUCLEI, "schema_version": 99}),
    "semgrep_json": encoded({**SEM, "schema_version": 99}),
    "gitleaks_json": encoded([{**LEAK, "schemaVersion": 99}]),
    "sarif": encoded({**SARIF, "version": "3.0.0"}),
    "trivy_json": encoded({**TRIVY, "SchemaVersion": 99}),
    "dependency_check_json": encoded({**DC, "reportSchema": "99"}),
    "testssl_json": encoded([{**TLS, "schema_version": 99}]),
    "lynis_report": b"schema_version=99\n" + LYNIS,
}


@pytest.mark.parametrize("case", ACCEPTED + PARTIAL, ids=lambda c: c.source)
def test_normalized_contract(
    case: Case, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    expected = dict(
        version=1,
        parser_version=case.parser,
        coverage="unavailable",
        eligible_for_metrics=False,
        source_sha256=hashlib.sha256(case.document).hexdigest(),
        provenance=dict(
            source=case.source, project_id=str(PROJECT), actor_id=str(ACTOR), synthetic=True
        ),
        observations=case.observations,
        warnings=list(case.warnings),
        **(case.extra or {}),
    )
    with offline(monkeypatch):
        first = read(case.source, case.document, False)
        second = read(case.source, case.document, True)
    wire = encoded(jsonable_encoder(first))
    assert MARKER.encode() not in wire and MARKER not in caplog.text
    assert wire == encoded(jsonable_encoder(second))
    assert json.loads(wire) == expected
    assert (expected.get("import_status") == "partial") == (case in PARTIAL)


@pytest.mark.parametrize("case", ACCEPTED, ids=lambda c: c.source)
@pytest.mark.parametrize("limit", [False, True], ids=["future", "oversized"])
def test_contract_rejections(
    case: Case, limit: bool, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    document = case.document.ljust(MAX_BYTES + 1, b" ") if limit else REJECTED[case.source]
    errors = []
    with offline(monkeypatch):
        for replay in (False, True):
            with pytest.raises(InvalidReport) as error:
                read(case.source, document, replay)
            errors.append(str(error.value))
    assert errors[0] == errors[1] and MARKER not in errors[0] and MARKER not in caplog.text
    if limit:
        assert errors[0] in (
            "Report exceeds the byte limit",
            "Expected 1 to 65536 local document bytes",
        )


UNSUPPORTED = {
    "testssl-future-grouped": (
        "testssl_json",
        encoded(
            {
                "schema_version": 99,
                "scanResult": [{"protocols": [TLS]}],
            }
        ),
    ),
    "bandit": (
        "json",
        encoded({"results": [{"test_id": "B000", "filename": "demo.py", "issue_text": MARKER}]}),
    ),
    "whatweb": ("json", encoded([{"target": HOST, "plugins": {"Title": {"string": [MARKER]}}}])),
}


@pytest.mark.parametrize("name", UNSUPPORTED)
def test_unsupported_exports(
    name: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    source, document = UNSUPPORTED[name]
    errors = []
    with offline(monkeypatch):
        for replay in (False, True):
            with pytest.raises(InvalidReport) as error:
                read(source, document, replay)
            errors.append(str(error.value))
    assert errors[0] == errors[1] and MARKER not in errors[0] and MARKER not in caplog.text


def test_contract_inventory() -> None:
    assert (MAX_BYTES, MAX_OBSERVATIONS) == (65536, 64)
    assert len(ACCEPTED) == len(REJECTED) == 12 and len(PARTIAL) == 3
    assert {case.source for case in ACCEPTED} == set(REJECTED)
    assert sum(len(case.observations) for case in ACCEPTED + PARTIAL) == 12
    assert sum(len(case.warnings) for case in ACCEPTED + PARTIAL) == 6
    inventories = [(case.extra or {}).get("inventory", []) for case in ACCEPTED + PARTIAL]
    assert sum(len(rows) for rows in inventories if isinstance(rows, list)) == 3
    assert len(REJECTED) + len(ACCEPTED) + len(UNSUPPORTED) == 27
