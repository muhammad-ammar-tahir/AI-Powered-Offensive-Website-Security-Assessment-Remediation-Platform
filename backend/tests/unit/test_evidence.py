"""Offline evidence boundary checks use generated metadata only."""

import json
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal

import pytest
from fastapi.encoders import jsonable_encoder

from app.core.logging import EvidenceAccessFilter
from app.models import ImportObservation
from app.services.evidence import project_channel, project_evidence, safe_fields, safe_preview
from app.services.report_import import DependencyPreview, InvalidReport
from tests.import_support import offline
from tests.unit.test_import_contract import ACCEPTED, MARKER, Case, read

CHANNELS: tuple[Literal["ui", "export", "snapshot", "ai", "log"], ...] = (
    "ui",
    "export",
    "snapshot",
    "ai",
    "log",
)


def assert_channels(data: dict[str, object], marker: str) -> None:
    row = ImportObservation(evidence=data, expires_at=datetime.now(UTC) + timedelta(days=1))
    for channel in CHANNELS:
        sample = project_channel(row, channel)
        assert marker not in json.dumps(sample)
        if channel == "log":
            assert sample == {}
        elif channel != "ui":
            assert all(type(v) in (int, bool, type(None)) for v in sample.values())
    row.expires_at = datetime.now(UTC) - timedelta(days=1)
    for channel in CHANNELS:
        assert project_channel(row, channel) == {}


@pytest.mark.parametrize("case", ACCEPTED, ids=lambda case: case.source)
def test_adapter_channels(
    case: Case, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with offline(monkeypatch):
        preview = safe_preview(read(case.source, case.document, False))
    assert MARKER not in json.dumps(jsonable_encoder(preview)) and MARKER not in caplog.text
    for row in preview.observations:
        assert_channels(project_evidence(row)[1], MARKER)
    if isinstance(preview, DependencyPreview):
        for package in preview.inventory:
            assert_channels(project_evidence(package)[1], MARKER)


def test_reject_disguised_or_oversized_metadata() -> None:
    marker = secrets.token_hex(24)
    unsafe: list[dict[str, object]] = [
        {"headers": {"Authorization": marker}},
        {"request": marker},
        {"body": marker},
        {"rule": marker},
        {"path": "src/" + marker + ".py"},
        {"previous_path": "home/alice/report"},
        {"aliases": [marker]},
        {"name": marker + "@example.invalid"},
        {"severity_source": marker},
        {"routes": ["/users?key=" + marker]},
        {"locators": ["../../" + marker]},
        {"fixed_versions": [{"raw": marker}]},
        {"ports": [1] * 65},
        {"routes": ["/login" * 300] * 64},
        {"component": "<script>" + marker},
    ]
    for data in unsafe:
        assert not safe_fields(data)
        assert_channels(data, marker)
    assert safe_fields({"path": "src/app.py", "start_line": 10, "source_index": 2})
    assert safe_fields(
        {"location": "/users/{redacted}", "locators": ["/site/0/alerts/0/instances/0"]}
    )


def test_preview_inventory_and_prose_do_not_reveal_personal_data() -> None:
    marker = secrets.token_hex(10)
    rows = [
        ("httpx_jsonl", {"url": f"https://{marker}.invalid", "status_code": 200}),
        (
            "zap_json",
            {
                "site": [
                    {
                        "@name": "https://demo.invalid",
                        "alerts": [
                            {
                                "pluginid": "1",
                                "solution": "Contact Jane Doe " + marker,
                                "instances": [
                                    {
                                        "method": "GET",
                                        "uri": "https://demo.invalid/login?key=" + marker,
                                    }
                                ],
                            }
                        ],
                    }
                ]
            },
        ),
    ]
    for source, doc in rows:
        public = json.dumps(
            jsonable_encoder(safe_preview(read(source, json.dumps(doc).encode(), False)))
        )
        assert marker not in public and "Jane Doe" not in public
    with pytest.raises(InvalidReport):
        safe_preview(
            read(
                "gitleaks_json",
                json.dumps([{"RuleID": "example", "File": "home/alice/config.py"}]).encode(),
                False,
            )
        )


def test_access_log_filter_omits_untrusted_targets() -> None:
    marker = secrets.token_hex(24)
    for segment in ("report-imports", "evidence", "findings", "finding-groups"):
        record = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            "",
            0,
            "%s %s %s %s %s",
            ("fixture", "GET", f"/api/v1/projects/{marker}/{segment}?token={marker}", "1.1", 422),
            None,
        )
        assert EvidenceAccessFilter().filter(record)
        assert marker not in record.getMessage() and "422" in record.getMessage()
