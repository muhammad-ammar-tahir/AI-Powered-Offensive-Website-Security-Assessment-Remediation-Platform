import hashlib
import json
import secrets
import uuid
from datetime import date

import pytest
from fastapi.encoders import jsonable_encoder

from app.models.enums import Severity
from app.services.configuration_import import parse_lynis
from app.services.inventory_import import parse_inventory
from app.services.nuclei_import import MAX_LINE_BYTES, DocumentTooLarge, NucleiReader
from app.services.report_import import (
    MAX_BYTES,
    MAX_OBSERVATIONS,
    ImportPreview,
    InvalidReport,
    InventoryObservation,
    NucleiObservation,
    NucleiPreview,
    Observation,
    ZapAlert,
)
from app.services.zap_import import parse_json_preview
from tests.import_support import ACTOR, PROJECT, offline

ROW = {"rule": "configuration_review", "component": "dashboard", "severity": "LOW"}


def fixture(*rows: object, **extra: object) -> bytes:
    return json.dumps({"version": 1, "observations": rows, **extra}).encode()


def test_normalized_preview_is_pure(monkeypatch: pytest.MonkeyPatch) -> None:
    document = fixture(ROW, dict(ROW, rule="missing_label", severity="info"))
    with offline(monkeypatch) as parse:
        result = parse(document)
        again = parse(document)
        changed_bytes = parse(document + b" ")
    assert result == again
    assert result.source_sha256 == hashlib.sha256(document).hexdigest()
    assert result.source_sha256 != changed_bytes.source_sha256
    assert result.provenance.project_id == PROJECT
    assert result.provenance.actor_id == ACTOR
    assert result.provenance.source == "local_json_fixture" and result.provenance.synthetic
    assert result.version == 1 and result.parser_version == "fixture-json/1.0"
    assert result.coverage == "unavailable" and not result.eligible_for_metrics
    assert not result.warnings
    first, second = result.observations
    assert isinstance(first, Observation) and isinstance(second, Observation)
    assert [first.severity, second.severity] == [Severity.LOW, Severity.INFO]
    assert first.title == "Configuration review requested"
    assert first.component == "dashboard" and first.source_index == 0
    assert first.synthetic and second.synthetic and second.source_index == 1


def test_duplicate_observation(monkeypatch: pytest.MonkeyPatch) -> None:
    with offline(monkeypatch) as parse:
        result = parse(fixture(ROW, dict(ROW, severity="low")))
    assert len(result.observations) == 1
    assert result.warnings == ("Duplicate observation at index 1 ignored",)


def test_exact_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    document = fixture(*([ROW] * MAX_OBSERVATIONS)).ljust(MAX_BYTES)
    with offline(monkeypatch) as parse:
        result = parse(document)
    assert len(result.warnings) == MAX_OBSERVATIONS - 1


@pytest.mark.parametrize(
    ("case", "document"),
    [
        ("empty", b""),
        ("empty-list", fixture()),
        ("malformed", b'{"version":'),
        ("invalid-utf8", b"\xff"),
        ("oversized", fixture(ROW).ljust(MAX_BYTES + 1)),
        ("too-many", fixture(*([ROW] * (MAX_OBSERVATIONS + 1)))),
        ("deeply-nested", b"[" * 3000 + b"]" * 3000),
        ("duplicate-key", fixture(ROW).replace(b'"version":', b'"version":2,"version":')),
        ("conflicting-duplicate", fixture(ROW, dict(ROW, severity="high"))),
        ("future-version", fixture(ROW, version=2)),
        ("boolean-version", fixture(ROW, version=True)),
        ("forged-project", fixture(ROW, project_id=str(uuid.uuid4()))),
        ("forged-origin", fixture(ROW, synthetic=False)),
        ("command", fixture(ROW, command="private-marker")),
        ("command-value", fixture(dict(ROW, rule="private-marker --flag"))),
        ("url", b"https://private-marker.invalid"),
        ("source", fixture(ROW, source="https://private-marker.invalid")),
        ("reference", fixture({**ROW, "$ref": "https://private-marker.invalid"})),
        ("remote-component", fixture(dict(ROW, component="//private-marker.invalid"))),
        ("archive", b"PK\x03\x04" + fixture(ROW)),
        ("gzip", b"\x1f\x8b" + fixture(ROW)),
        ("unknown-severity", fixture(dict(ROW, severity="private-marker"))),
        ("raw-evidence", fixture(dict(ROW, evidence="private-marker"))),
    ],
    ids=lambda item: "bytes" if isinstance(item, bytes) else item,
)
def test_rejected(case: str, document: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    with offline(monkeypatch) as parse, pytest.raises(InvalidReport) as error:
        parse(document)
    assert "private-marker" not in str(error.value), case


def nmap(hosts: bytes) -> bytes:
    return b'<nmaprun scanner="nmap" xmloutputversion="1.05">' + hosts + b"</nmaprun>"


HOST = (
    b'<host><address addr="2001:0db8::1" addrtype="ipv6"/>'
    b'<hostnames><hostname name="Demo.INVALID." type="user"/></hostnames>'
    b'<ports><port protocol="tcp" portid="443"><state state="open"/>'
    b'<service name="https"/></port></ports></host>'
)
HTTPX = b'{"url":"https://Demo.invalid/", "status_code":200,"scheme":"https","port":"443"}'


def inventory(data: bytes, *, xml: bool, url: str = "https://demo.invalid") -> ImportPreview:
    return parse_inventory(
        data,
        source="nmap_xml" if xml else "httpx_jsonl",
        project_id=PROJECT,
        actor_id=ACTOR,
        project_url=url,
    )


def test_nmap_repeated_ipv6_and_missing_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    unlabeled = (
        b'<host><address addr="192.0.2.2" addrtype="ipv4"/>'
        b'<ports><port protocol="udp" portid="53"><state state="open"/></port>'
        b'<port protocol="tcp" portid="80"><state state="closed"/></port></ports></host>'
    )
    document = nmap(HOST + HOST.replace(b"0db8", b"db8") + unlabeled)
    with offline(monkeypatch):
        preview = inventory(document, xml=True)
    assert preview.source_sha256 == hashlib.sha256(document).hexdigest()
    assert preview.provenance.source == "nmap_xml" and preview.parser_version == "nmap-xml/1.0"
    first, second = preview.observations
    assert isinstance(first, InventoryObservation) and isinstance(second, InventoryObservation)
    assert first.asset == "2001:db8::1" and first.labels == ("demo.invalid",)
    assert first.source_indices == (0, 1) and not first.review_required
    assert len(first.services) == 1 and first.services[0].name == "https"
    assert second.asset == "192.0.2.2" and second.labels == () and second.review_required
    assert len(second.services) == 1 and second.services[0].name is None
    assert second.services[0].transport == "udp" and second.services[0].port == 53
    assert len(preview.warnings) == 2


def test_conflicting_labels_stay_in_review(monkeypatch: pytest.MonkeyPatch) -> None:
    with offline(monkeypatch):
        preview = inventory(nmap(HOST.replace(b"Demo", b"Other") + HOST), xml=True)
    (asset,) = preview.observations
    assert isinstance(asset, InventoryObservation)
    assert asset.review_required and asset.labels == ("other.invalid", "demo.invalid")


def test_httpx_json_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    document = b"\r\n".join(
        [
            HTTPX,
            HTTPX,
            b'{"url":"http://demo.invalid:8080","status_code":404}',
            b'{"url":"https://[2001:db8::2]","status_code":200}',
        ]
    )
    with offline(monkeypatch):
        preview = inventory(document, xml=False)
    first, second = preview.observations
    assert isinstance(first, InventoryObservation) and isinstance(second, InventoryObservation)
    assert first.asset == "demo.invalid" and first.source_indices == (0, 1, 2)
    assert [(s.port, s.status_code) for s in first.services] == [(443, 200), (8080, 404)]
    assert second.asset == "2001:db8::2" and second.review_required
    assert preview.provenance.source == "httpx_jsonl"
    assert not preview.eligible_for_metrics and preview.coverage == "unavailable"


@pytest.mark.parametrize(
    "document",
    [
        b"<!DOCTYPE nmaprun>" + nmap(HOST),
        b'<!DOCTYPE nmaprun SYSTEM "https://private-marker.invalid/dtd">' + nmap(HOST),
        b'<!DOCTYPE nmaprun [<!ENTITY x SYSTEM "file:///private-marker">]>'
        + nmap(HOST.replace(b"Demo", b"&x;")),
        b'<!DOCTYPE nmaprun [<!ENTITY x "repeat">]>' + nmap(HOST.replace(b"Demo", b"&x;")),
        b'<?xml-stylesheet href="https://private-marker.invalid"?>' + nmap(HOST),
        nmap(HOST.replace(b"Demo", b"&lt;img&gt;")),
        nmap(HOST.replace(b"Demo", b"$(private-marker)")),
        nmap(HOST.replace(b"Demo", b"https://other")),
        nmap(HOST.replace(b"<host>", b'<host><script id="private-marker"/>')),
        nmap(HOST).replace(b"1.05", b"2.00"),
        nmap(HOST).replace(b"scanner=", b'args="private-marker" scanner='),
        nmap(HOST.replace(b"443", b"65536")),
        nmap(b"<host/>"),
        nmap(HOST * (MAX_OBSERVATIONS + 1)),
        b"<host>",
        b"PK\x03\x04" + nmap(HOST),
    ],
    ids=[f"xml-{i}" for i in range(16)],
)
def test_unsafe_xml(document: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    with offline(monkeypatch), pytest.raises(InvalidReport) as error:
        inventory(document, xml=True)
    assert "private-marker" not in str(error.value)


@pytest.mark.parametrize(
    "document",
    [
        b'{"url":"https://user@demo.invalid","status_code":200}',
        b'{"url":"https://demo.invalid/path?private-marker","status_code":200}',
        b'{"url":"https://[not-ip]","status_code":200}',
        b'{"url":"https://demo.invalid","status_code":true}',
        b'{"url":"https://demo.invalid","status_code":200,"project_id":"private-marker"}',
        b'{"url":"https://demo.invalid","status_code":200,"$ref":"private-marker"}',
        b'{"url":"https://demo.invalid","status_code":200,"port":80}',
        b'{"url":"https://demo.invalid","status_code":200,"version":2}',
        HTTPX + b"\n{}",
        b"[" + HTTPX + b"]",
        HTTPX.ljust(MAX_BYTES + 1),
    ],
    ids=[f"json-{i}" for i in range(11)],
)
def test_unsafe_httpx(document: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    with offline(monkeypatch), pytest.raises(InvalidReport) as error:
        inventory(document, xml=False)
    assert "private-marker" not in str(error.value)


def test_no_project_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    with offline(monkeypatch), pytest.raises(InvalidReport, match="Unknown project identity"):
        inventory(HTTPX, xml=False, url="")


def zap_document(*alerts: object, version: str = "2.15.0") -> bytes:
    return json.dumps(
        {
            "@version": version,
            "site": [{"@name": "https://demo.invalid", "alerts": alerts}],
        }
    ).encode()


def zap(data: bytes) -> ImportPreview:
    return parse_json_preview(
        data,
        project_id=PROJECT,
        actor_id=ACTOR,
        project_url="https://demo.invalid",
    )


ZAP_ROW = {"method": "GET", "uri": "https://demo.invalid/login"}
ZAP_ALERT = {
    "pluginid": "12345",
    "alertRef": "12345-1",
    "riskcode": "2",
    "confidence": "3",
    "instances": [ZAP_ROW],
}


def test_zap_redacted_group(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret = secrets.token_hex(24)
    row = {
        "uri": f"https://demo.invalid/api/v1/users/{secret}?key={secret}#{secret}",
        "method": "POST",
        "param": secret,
        "attack": secret,
        "evidence": secret,
        "requestHeader": "Authorization: Bearer " + secret,
        "responseHeader": "Set-Cookie: " + secret,
        "requestBody": secret,
        "responseBody": secret,
        "response": secret,
        "request": secret,
    }
    alert = dict(
        ZAP_ALERT,
        instances=[row, ZAP_ROW, row],
        name=secret,
        desc=secret,
        reference=f"https://reference.invalid/{secret}",
        solution=(
            "<p>Use <strong>secure</strong> cookies.</p>"
            f'<a href="https://demo.invalid/{secret}">Read guidance</a>'
        ),
    )
    document = zap_document(alert, alert)
    with offline(monkeypatch):
        preview = zap(document)
    assert preview.provenance.source == "zap_json" and preview.parser_version == "zap-json/1.0"
    assert preview.source_sha256 == hashlib.sha256(document).hexdigest()
    assert preview.provenance.project_id == PROJECT and not preview.eligible_for_metrics
    (item,) = preview.observations
    assert isinstance(item, ZapAlert)
    assert (item.alert_id, item.plugin_id) == ("12345-1", "12345")
    assert item.risk == Severity.MEDIUM and item.source_confidence == "high"
    assert item.remediation == "Use secure cookies. Read guidance"
    assert not item.review_required and item.synthetic
    first, second = item.instances
    assert (first.method, first.route) == ("POST", "/api/v1/users/{redacted}")
    assert second.route == "/login"
    assert first.evidence_locator == "/site/0/alerts/0/instances/0"
    assert second.evidence_locator == "/site/0/alerts/0/instances/1"
    assert len(preview.warnings) == 4
    encoded = json.dumps(jsonable_encoder(preview))
    assert "https:" not in encoded and "requestBody" not in encoded
    assert (
        secret not in encoded and secret not in str(preview.warnings) and secret not in caplog.text
    )


def test_zap_unknown_ratings(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret = secrets.token_hex(24)
    document = zap_document(
        {
            "pluginid": 42,
            "confidence": secret,
            "solution": "<p>Authorization: Bearer " + secret + "</p>",
            "instances": [dict(ZAP_ROW, uri="https://other.invalid/account")],
        }
    )
    with offline(monkeypatch):
        preview = zap(document)
    (alert,) = preview.observations
    assert isinstance(alert, ZapAlert)
    assert alert.risk is None and alert.source_confidence == "unknown"
    assert alert.alert_id == "42" and alert.review_required
    assert alert.remediation == "[redacted]"
    assert len(preview.warnings) == 3
    assert secret not in json.dumps(jsonable_encoder(preview)) + str(preview.warnings) + caplog.text


@pytest.mark.parametrize(
    ("solution", "expected"),
    [
        ("<script>alert(1)</script>", "[redacted]"),
        ("&lt;img src=x&gt;", "[redacted]"),
        ("<p>Read https://manual.invalid/docs?key=hidden</p>", "Read [link]"),
        ("<p>Set <code>HttpOnly</code>.</p>", "Set HttpOnly."),
    ],
)
def test_zap_markup(monkeypatch: pytest.MonkeyPatch, solution: str, expected: str) -> None:
    with offline(monkeypatch):
        result = zap(zap_document(dict(ZAP_ALERT, solution=solution)))
    (alert,) = result.observations
    assert isinstance(alert, ZapAlert) and alert.remediation == expected


@pytest.mark.parametrize(
    "document",
    [
        zap_document(ZAP_ALERT, version="3.0"),
        zap_document(dict(ZAP_ALERT, instances=[])),
        zap_document(dict(ZAP_ALERT, instances=[ZAP_ROW] * 65)),
        zap_document(dict(ZAP_ALERT, solution="X" * 4097)),
        zap_document(dict(ZAP_ALERT, pluginid="private-marker")),
        zap_document(dict(ZAP_ALERT, instances=[dict(ZAP_ROW, uri="file:///private-marker")])),
        zap_document(dict(ZAP_ALERT, instances=[dict(ZAP_ROW, command="private-marker")])),
        zap_document(ZAP_ALERT, dict(ZAP_ALERT, riskcode=3)),
        zap_document(ZAP_ALERT).ljust(MAX_BYTES + 1),
    ],
    ids=[f"zap-{i}" for i in range(9)],
)
def test_bad_zap_document(monkeypatch: pytest.MonkeyPatch, document: bytes) -> None:
    with offline(monkeypatch), pytest.raises(InvalidReport) as exc:
        zap(document)
    assert "private-marker" not in str(exc.value)


def nuclei_line(number: int = 1, /, **updates: object) -> bytes:
    row = {
        "template-id": "fixture-review",
        "type": "http",
        "info": {"severity": "Medium"},
        "matched-at": f"https://demo.invalid/api/users/{number}",
        **updates,
    }
    return json.dumps(row).encode()


def nuclei_reader() -> NucleiReader:
    return NucleiReader(project_id=PROJECT, actor_id=ACTOR, project_url="https://demo.invalid")


def nuclei(document: bytes, step: int = MAX_BYTES) -> NucleiPreview:
    reader = nuclei_reader()
    for start in range(0, len(document), step):
        reader.feed(document[start : start + step])
    return reader.finish()


def test_nuclei_partial_deterministic_and_offline(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    canary = secrets.token_hex(24)
    first = nuclei_line(
        **{
            "nuclei-version": "v3.2.1",
            "matched-at": f"https://demo.invalid/api/users/{canary}?key={canary}#{canary}",
            "template-url": f"https://example.invalid/{canary}",
            "template": canary,
            "template-encoded": canary,
            "command": canary,
            "curl-command": canary,
            "request": canary,
            "response": canary,
            "extracted-results": [canary],
        }
    )
    data = b"\r\n".join(
        [
            first,
            b"{",
            nuclei_line(info={"severity": canary}),
            first,
            b"\xff",
            nuclei_line(**{"matched-at": "https://other.invalid/login"}),
        ]
    )
    with offline(monkeypatch):
        result = nuclei(data)
        repeated = [nuclei(data, step) for step in (1, 7, 128, MAX_BYTES)]
    encoded = json.dumps(jsonable_encoder(result))
    assert all(json.dumps(jsonable_encoder(r)) == encoded for r in repeated)
    assert canary not in encoded + caplog.text and "https:" not in encoded
    assert result.provenance.source == "nuclei_jsonl" and result.provenance.synthetic
    assert result.parser_version == "nuclei-jsonl/1.0"
    assert result.source_sha256 == hashlib.sha256(data).hexdigest()
    assert result.import_status == "partial" and result.rejected_lines == (2, 3, 5)
    assert result.coverage == "unavailable" and not result.eligible_for_metrics
    assert result.warnings == (
        "Line 2: Malformed UTF-8 JSON",
        "Line 3: Unsupported severity",
        "Line 4: duplicate ignored",
        "Line 5: Malformed UTF-8 JSON",
    )
    a, b = result.observations
    assert isinstance(a, NucleiObservation) and isinstance(b, NucleiObservation)
    assert a.rule_id == "fixture-review" and a.tool_version == "v3.2.1"
    assert a.original_severity == "Medium" and a.source_line == 1
    assert a.location == "/api/users/{redacted}" and not a.review_required
    assert b.source_line == 6 and b.review_required and b.tool_version is None


def test_nuclei_oversize_line_is_never_decoded(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import nuclei_import
    from app.services.report_import import decode_json as original

    lengths: list[int] = []

    def checked(line: bytes) -> object:
        lengths.append(len(line))
        return original(line)

    monkeypatch.setattr(nuclei_import, "decode_json", checked)
    # The oversized line starts with valid JSON padded to the limit.
    exact = nuclei_line().ljust(MAX_LINE_BYTES)
    data = exact + b"\r\n" + exact + b" " * 32000 + b"\n" + nuclei_line(2)
    with offline(monkeypatch):
        result = nuclei(data, 83)
    assert lengths == [MAX_LINE_BYTES, len(nuclei_line(2))]
    assert result.import_status == "partial" and result.rejected_lines == (2,)
    assert len(result.observations) == 2
    assert result.warnings == ("Line 2: Line exceeds byte limit",)


def test_nuclei_document_and_count_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    exact = b"".join(nuclei_line(i).ljust(1023) + b"\n" for i in range(MAX_OBSERVATIONS))
    assert len(exact) == MAX_BYTES
    with offline(monkeypatch):
        result = nuclei(exact)
        reader = nuclei_reader()
        reader.feed(exact)
        with pytest.raises(DocumentTooLarge):
            reader.feed(b"x")
        with pytest.raises(InvalidReport, match="closed"):
            reader.finish()
        with pytest.raises(InvalidReport, match="Too many"):
            nuclei(b"\n".join(nuclei_line(i) for i in range(MAX_OBSERVATIONS + 1)))
    assert len(result.observations) == MAX_OBSERVATIONS
    assert result.import_status == "parsed" and not result.rejected_lines
    assert result.coverage == "unavailable" and not result.eligible_for_metrics


def test_nuclei_duplicates_only(monkeypatch: pytest.MonkeyPatch) -> None:
    row = nuclei_line(**{"tool-version": "3.3.0"})
    with offline(monkeypatch):
        result = nuclei(row + b"\n" + row + b"\n")
    assert result.import_status == "parsed" and result.warnings == ("Line 2: duplicate ignored",)
    (item,) = result.observations
    assert isinstance(item, NucleiObservation) and item.tool_version == "3.3.0"


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        b"\n",
        b"{}\n[]",
        b'{"info":NaN}',
        b"PK\x03\x04",
        nuclei_line(info={"severity": "unsupported"}),
        nuclei_line(type="other"),
        nuclei_line(**{"matched-at": "file:///private-marker"}),
        nuclei_line(**{"template-id": "https://private-marker.invalid"}),
        nuclei_line(**{"tool-version": "private-marker"}),
        nuclei_line(**{"tool-version": "1.0", "nuclei-version": "2.0"}),
    ],
    ids=lambda _: "invalid",
)
def test_nuclei_no_usable_results(bad: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    with offline(monkeypatch), pytest.raises(InvalidReport) as error:
        nuclei(bad)
    assert "private-marker" not in str(error.value)


def json_preview(data: object) -> ImportPreview:
    return parse_json_preview(
        json.dumps(data).encode(),
        project_id=PROJECT,
        actor_id=ACTOR,
        project_url="https://source.invalid",
    )


def sarif_run(tool: str, marker: str, **artifact: object) -> dict[str, object]:
    return {
        "tool": {"driver": {"name": tool}},
        "versionControlProvenance": [{"revisionId": "A" * 40}],
        "results": [
            {
                "ruleId": "fixture.rule",
                "message": {"text": marker},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": "src/config.py", **artifact},
                            "region": {"startLine": 3, "endLine": 5, "snippet": {"text": marker}},
                        }
                    }
                ],
            }
        ],
    }


def test_shared_sarif_preserves_both_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    marker = secrets.token_hex(24)
    report = {
        "version": "2.1.0",
        "runs": [sarif_run(name, marker) for name in ("Semgrep", "Gitleaks")],
    }
    with offline(monkeypatch):
        result = json_preview(report)
    encoded = jsonable_encoder(result)
    assert marker not in json.dumps(encoded)
    assert result.provenance.source == "sarif" and not result.eligible_for_metrics
    assert encoded["observations"] == [
        dict(
            tool=name,
            rule_id="fixture.rule",
            path="src/config.py",
            previous_path=None,
            start_line=3,
            end_line=5,
            source_revision="a" * 40,
            source_index=i,
            synthetic=True,
        )
        for i, name in enumerate(("semgrep", "gitleaks"))
    ]


def test_source_rename_and_missing_coordinates(monkeypatch: pytest.MonkeyPatch) -> None:
    marker = secrets.token_hex(24)
    with offline(monkeypatch):
        before = json_preview(
            {
                "revision": "abc1234",
                "results": [
                    {
                        "check_id": "demo.rule",
                        "path": "./src/old.py",
                        "start": {"line": 4},
                        "end": {"line": 6},
                        "extra": {"lines": marker, "message": "/private/" + marker},
                    }
                ],
            }
        )
        after = json_preview(
            [
                {
                    "File": "src/new.py",
                    "PreviousFile": "src/old.py",
                    "RuleID": "demo.rule",
                    "Commit": "def5678",
                    "Secret": "REDACTED",
                    "Match": "***",
                    "Fingerprint": marker,
                },
                {"File": "src/other.py", "RuleID": "demo.rule"},
            ]
        )
    assert marker not in json.dumps(jsonable_encoder([before, after]))
    (old,) = jsonable_encoder(before.observations)
    new, other = jsonable_encoder(after.observations)
    assert old["path"] == new["previous_path"] == "src/old.py"
    assert new["path"] == "src/new.py" and new["source_revision"] == "def5678"
    assert old["source_revision"] == "abc1234" and (old["start_line"], old["end_line"]) == (4, 6)
    assert new["start_line"] is new["end_line"] is other["source_revision"] is None
    assert len(after.warnings) == 3


@pytest.mark.parametrize(
    "path",
    [
        "",
        ".",
        "..",
        "../x",
        "src/../../x",
        "/root/file",
        "C:/file",
        r"..\x",
        "src/%2e%2e/x",
        "%252e%252e/x",
        "file:///x",
        "a//b",
        "a\x00b",
        "https://example.invalid",
    ],
)
def test_source_paths_never_escape(monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    with offline(monkeypatch):
        for report in (
            {"results": [{"check_id": "rule", "path": path}]},
            [{"File": "ok", "RuleID": "rule", "PreviousFile": path}],
            {"version": "2.1.0", "runs": [sarif_run("Gitleaks", "", uri=path)]},
        ):
            with pytest.raises(InvalidReport, match="repository-relative"):
                json_preview(report)


def test_source_rejects_ambiguous_or_unbounded_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    row = {"File": "src/config.py", "RuleID": "rule"}
    with offline(monkeypatch):
        for report in (
            [{**row, "StartLine": True}],
            [{**row, "EndLine": 3}],
            [{**row, "StartLine": 4, "EndLine": 3}],
            [{**row, "Commit": "not a revision"}],
            [row] * (MAX_OBSERVATIONS + 1),
            {"version": "2.1.0", "runs": [sarif_run("Semgrep", "", uriBaseId="ROOT")]},
            {"version": "2.1.0", "runs": [sarif_run("unknown", "")]},
            {"version": "2.1.0", "runs": [sarif_run("Semgrep", "")] * (MAX_OBSERVATIONS + 1)},
            {
                "version": "2.1.0",
                "runs": [{**sarif_run("Semgrep", ""), "externalPropertyFileReferences": {}}],
            },
        ):
            with pytest.raises(InvalidReport):
                json_preview(report)


def test_trivy_versions_advisories_and_ecosystems(monkeypatch: pytest.MonkeyPatch) -> None:
    first = {
        "PkgName": "demo",
        "InstalledVersion": "1.0",
        "VulnerabilityID": "CVE-2026-1000",
        "Severity": "HIGH",
        "SeveritySource": "vendor",
        "Aliases": ["GHSA-demo-1234-abcd"],
        "FixedVersion": "1.2, 2.1",
    }
    row = {
        "Type": "npm",
        "Packages": [{"Name": "demo", "Version": version} for version in ("1.0", "2.0")],
        "Vulnerabilities": [
            first,
            {"PkgName": "demo", "InstalledVersion": "1.0", "VulnerabilityID": "OTHER-2"},
            {**first, "InstalledVersion": "2.0"},
        ],
    }
    report = {"SchemaVersion": 2, "Results": [row, {**row, "Type": "pip"}]}
    with offline(monkeypatch):
        result = json_preview(report)
        assert result == json_preview(report)
    output = jsonable_encoder(result)
    assert output["provenance"]["source"] == "trivy_json"
    assert output["import_status"] == "parsed"
    assert [(p["ecosystem"], p["version"]) for p in output["inventory"]] == [
        ("npm", "1.0"),
        ("npm", "2.0"),
        ("pip", "1.0"),
        ("pip", "2.0"),
    ]
    issues = output["observations"]
    assert [i["package"] for i in issues] == [output["inventory"][n] for n in (0, 0, 1, 2, 2, 3)]
    assert issues[0]["aliases"] == ["GHSA-demo-1234-abcd"]
    assert issues[0]["fixed_versions"] == ["1.2", "2.1"]
    assert issues[0]["original_severity"] == "HIGH" and issues[0]["severity_source"] == "vendor"
    assert issues[1]["advisory_id"] == "OTHER-2" and issues[1]["fixed_versions"] is None


def test_dependency_check_identity_and_aliases(monkeypatch: pytest.MonkeyPatch) -> None:
    marker = secrets.token_hex(16)
    issue = {
        "name": "GHSA-demo-1234-abcd",
        "aliases": ["CVE-2026-1000"],
        "source": "NVD",
        "severity": "Medium",
        "fixedVersions": ["2.3", "3.0"],
        "description": marker,
    }
    report = {
        "reportSchema": "1.1",
        "dependencies": [
            {
                "packages": [{"id": "pkg:maven/org.example/demo@1.2"}],
                "vulnerabilities": [issue, {"name": "OTHER-2"}],
            },
            {"packages": [{"id": "pkg:npm/%40example/demo"}], "vulnerabilities": [issue]},
            {"filePath": "/private/" + marker, "vulnerabilities": [issue]},
            {
                "packages": [{"id": "pkg:npm/demo@1"}, {"id": "pkg:npm/demo@2"}],
                "vulnerabilities": [issue],
            },
        ],
    }
    with offline(monkeypatch):
        result = json_preview(report)
    output = jsonable_encoder(result)
    assert marker not in json.dumps(output)
    assert output["provenance"]["source"] == "dependency_check_json"
    assert output["import_status"] == "partial" and len(output["warnings"]) == 3
    assert output["inventory"] == [
        {"ecosystem": "maven", "name": "org.example/demo", "version": "1.2"},
        {"ecosystem": "npm", "name": "@example/demo", "version": None},
    ]
    one, two, three = output["observations"]
    assert one["original_severity"] == "Medium" and one["severity_source"] == "NVD"
    assert one["aliases"] == ["CVE-2026-1000"] and one["fixed_versions"] == ["2.3", "3.0"]
    assert two["fixed_versions"] is None and three["package"]["version"] is None


@pytest.mark.parametrize(
    ("document", "count", "status"),
    [
        ({"SchemaVersion": 2, "Results": []}, 0, "partial"),
        (
            {
                "SchemaVersion": 2,
                "Results": [
                    {
                        "Type": "pip",
                        "Packages": [{"Name": "demo", "Version": "1"}],
                        "Vulnerabilities": [],
                    }
                ],
            },
            1,
            "parsed",
        ),
        (
            {
                "reportSchema": "1.1",
                "dependencies": [{"packages": [{"id": "pkg:npm/demo@1"}], "vulnerabilities": []}],
            },
            1,
            "parsed",
        ),
        (
            {"reportSchema": "1.1", "dependencies": [{"packages": [{"id": "pkg:npm/demo@1"}]}]},
            1,
            "partial",
        ),
    ],
)
def test_inventory_never_implies_coverage(
    monkeypatch: pytest.MonkeyPatch, document: object, count: int, status: str
) -> None:
    with offline(monkeypatch):
        result = json_preview(document)
    output = jsonable_encoder(result)
    assert output["observations"] == [] and len(output["inventory"]) == count
    assert output["import_status"] == status and output["coverage"] == "unavailable"
    assert not result.eligible_for_metrics


def test_trivy_issue_without_inventory(monkeypatch: pytest.MonkeyPatch) -> None:
    with offline(monkeypatch):
        result = json_preview(
            {
                "SchemaVersion": 2,
                "Results": [
                    {
                        "Type": "pip",
                        "Vulnerabilities": [{"PkgName": "demo", "VulnerabilityID": "TEST-1"}],
                    }
                ],
            }
        )
    output = jsonable_encoder(result)
    assert output["inventory"] == [] and output["import_status"] == "partial"
    assert output["observations"][0]["package"]["version"] is None


def test_invalid_dependency_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    with offline(monkeypatch):
        for report in (
            {"SchemaVersion": 3, "Results": []},
            {"reportSchema": "2", "dependencies": []},
            {
                "reportSchema": "1.1",
                "dependencies": [{"packages": [{"id": "https://example.invalid"}]}],
            },
            {
                "SchemaVersion": 2,
                "Results": [{"Type": "npm", "Vulnerabilities": [{"PkgName": "demo"}]}],
            },
            {
                "SchemaVersion": 2,
                "Results": [{"Type": "npm", "Packages": [{"Name": "demo"}] * 33}] * 2,
            },
        ):
            with pytest.raises(InvalidReport):
                json_preview(report)


REVIEW_DAY = date(2026, 12, 24)


def tls_preview(report: object) -> ImportPreview:
    return parse_json_preview(
        json.dumps(report).encode(),
        project_id=PROJECT,
        actor_id=ACTOR,
        project_url="https://fixture.invalid",
        as_of=REVIEW_DAY,
    )


def lynis_preview(text: str) -> ImportPreview:
    return parse_lynis(text.encode(), project_id=PROJECT, actor_id=ACTOR, as_of=REVIEW_DAY)


def test_tls_review_expiry_context_and_conflict(monkeypatch: pytest.MonkeyPatch) -> None:
    host = secrets.token_hex(12) + ".internal"
    tls = {"id": "TLS1_2", "finding": "offered", "expected": "not offered", "severity": "WARN"}
    report = {
        "review_date": "2026-10-01",
        "valid_until": "2026-12-23",
        "scanResult": [
            {
                "targetHost": host,
                "port": "443",
                "protocols": [tls, {**tls, "finding": "not offered"}],
                "serverDefaults": [
                    {"id": "cert_expirationStatus", "finding": "expired", "severity": "HIGH"}
                ],
                "unknown": [host],
            }
        ],
    }
    with offline(monkeypatch):
        result = tls_preview(report)
        assert result == tls_preview(report)
    output = jsonable_encoder(result)
    assert host not in json.dumps(output)
    assert result.provenance.source == "testssl_json"
    first, second, cert = output["observations"]
    assert first["review_date"] == "2026-10-01" and first["valid_until"] == "2026-12-23"
    assert (
        first["freshness"] == "expired"
        and first["port"] == 443
        and first["source_severity"] == "WARN"
    )
    assert (
        first["observed"] == "offered" and first["expected"] == second["observed"] == "not offered"
    )
    assert cert["observed"] == "expired" and cert["expected"] is None
    assert "Differing observations retained for review" in result.warnings
    assert "Unsupported target fields omitted" in result.warnings


def test_tls_flat_undated_skip_and_untrusted_values(monkeypatch: pytest.MonkeyPatch) -> None:
    host = secrets.token_hex(16) + ".internal"
    with offline(monkeypatch):
        result = tls_preview(
            [
                {"id": "TLS1_3", "ip": host, "finding": "übersprungen", "severity": "OK"},
                {"id": "TLS1", "finding": "offered", "skipped": True, "severity": "OK"},
                {"id": "cert_expirationStatus", "finding": "expired", "severity": "HIGH"},
                {"id": "TLS1_2", "finding": host, "expected": host, "severity": host},
                {"id": host, "finding": host},
            ]
        )
    output = jsonable_encoder(result)
    assert host not in json.dumps(output)
    first, second, cert, unknown = output["observations"]
    for item in (first, second):
        assert item["skipped"] and item["observed"] is item["source_severity"] is None
        assert item["review_required"] and not item["verified_fix"] and "pass" not in item
    assert (
        cert["freshness"] == "undated"
        and cert["review_date"] is None
        and cert["observed"] == "expired"
    )
    assert unknown["observed"] is unknown["expected"] is None and unknown["review_required"]
    assert "Unsupported TLS check omitted" in result.warnings


def test_lynis_localized_review_only(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    host = secrets.token_hex(16) + ".internal"
    document = f"""# Sanitized
hostname={host}
warning[]=FIRE-1234|{host}|details
suggestion[]=FIRE-1234|enable {host}
test_skipped[]=FIRE-1234|OK
firewall_active=Nein
expected_firewall_active=Ja
hardening_index=77
expected_hardening_index=80
review_date=2026-12-01
valid_until=2026-12-24
other[]={host}
"""
    with offline(monkeypatch):
        result = lynis_preview(document)
        other = lynis_preview("firewall_active=Ja\n")
    output = jsonable_encoder(result)
    assert host not in json.dumps(output) and host not in caplog.text
    assert (
        result.provenance.source == "lynis_report" and result.source_sha256 != other.source_sha256
    )
    warning, suggestion, skip, setting, score = output["observations"]
    assert [i["category"] for i in (warning, suggestion, skip)] == [
        "warning",
        "suggestion",
        "skipped",
    ]
    for item in (warning, suggestion, skip):
        assert item["property"] == "FIRE-1234" and item["expected"] is item["observed"] is None
        assert item["review_required"] and not item["verified_fix"]
    assert skip["skipped"] and skip["source_index"] == 5
    assert (
        setting["observed"] == "Nein"
        and setting["expected"] == "Ja"
        and setting["freshness"] == "dated"
    )
    assert jsonable_encoder(other)["observations"][0]["observed"] == "Ja"
    assert score["observed"] == "77" and score["expected"] == "80"
    assert not result.eligible_for_metrics and result.coverage == "unavailable"


@pytest.mark.parametrize(
    "document",
    [
        "review_date=01/02/26\nfirewall_active=yes",
        "valid_until=2026-02-30\nfirewall_active=no",
        "hostname=private.invalid",
        "suggestion[]=untrusted.invalid|details",
        "firewall_active=yes\n" * (MAX_OBSERVATIONS + 1),
        "expected_firewall_active=yes\nexpected_firewall_active=no\nfirewall_active=yes",
    ],
    ids=["ambiguous-date", "invalid-date", "unknown-only", "unsafe-id", "limit", "duplicate"],
)
def test_invalid_lynis(monkeypatch: pytest.MonkeyPatch, document: str) -> None:
    with offline(monkeypatch), pytest.raises(InvalidReport):
        lynis_preview(document)


@pytest.mark.asyncio
async def test_configuration_preview_in_process(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from app.api.v1.routers.projects import router
    from app.models import Project, User
    from app.security import get_writable_project

    async def fixture_access() -> tuple[Project, User]:
        return Project(id=PROJECT, url="https://fixture.invalid"), User(id=ACTOR)

    api = FastAPI()
    api.include_router(router)
    api.dependency_overrides[get_writable_project] = fixture_access
    route = f"/projects/{PROJECT}/report-imports/preview"
    async with AsyncClient(
        transport=ASGITransport(app=api), base_url="http://fixture.invalid"
    ) as client:
        with offline(monkeypatch):
            for media, body, source in (
                (
                    "text/plain",
                    b"hostname=hidden.internal\ntest_skipped[]=TEST-1234|OK",
                    "lynis_report",
                ),
                (
                    "application/json",
                    b'[{"id":"TLS1_2","ip":"hidden.internal","finding":"skipped","severity":"OK"}]',
                    "testssl_json",
                ),
            ):
                response = await client.post(route, content=body, headers={"Content-Type": media})
                assert response.status_code == 200 and "hidden.internal" not in response.text
                data = response.json()
                assert data["provenance"] == {
                    "project_id": str(PROJECT),
                    "actor_id": str(ACTOR),
                    "synthetic": True,
                    "source": source,
                }
                (item,) = data["observations"]
                assert item["skipped"] and not item["verified_fix"] and item["review_required"]
                assert item["observed"] is item["source_severity"] is None
            for body, status in ((b"unknown=hidden.internal", 422), (b"x" * (MAX_BYTES + 1), 413)):
                denied = await client.post(
                    route, content=body, headers={"Content-Type": "text/plain"}
                )
                assert denied.status_code == status and "hidden.internal" not in denied.text


def test_skipped_without_finding_and_explicit_status(monkeypatch: pytest.MonkeyPatch) -> None:
    with offline(monkeypatch):
        result = tls_preview(
            [
                {"id": "TLS1_2", "severity": "SKIPPED"},
                {"id": "TLS1_3", "status": "SKIPPED", "finding": "offered", "severity": "OK"},
            ]
        )
        lynis = lynis_preview("tests_skipped[]=SSH-1234|passed\nfirewall_active=not tested")
    for output in (result, lynis):
        for row in jsonable_encoder(output.observations):
            assert row["skipped"] and row["review_required"] and not row["verified_fix"]
            assert row["source_severity"] is row["observed"] is None


def test_independent_conflicting_reports_remain_review_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with offline(monkeypatch):
        reports = [
            tls_preview(
                {
                    "review_date": "2026-12-24",
                    "scanResult": [
                        {"protocols": [{"id": "TLS1_2", "severity": "OK", "finding": finding}]}
                    ],
                }
            )
            for finding in ("offered", "not offered")
        ]
    assert reports[0].source_sha256 != reports[1].source_sha256
    rows = [jsonable_encoder(report.observations)[0] for report in reports]
    assert [row["observed"] for row in rows] == ["offered", "not offered"]
    assert all(
        row["review_required"] and row["expected"] is None and not row["verified_fix"]
        for row in rows
    )
