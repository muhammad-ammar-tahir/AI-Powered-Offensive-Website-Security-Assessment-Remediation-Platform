import json
from typing import Any

import pytest

from app.schemas.ai_recommendation import validate_output

VALID: dict[str, Any] = {
    "summary": "The available observation is insufficient to establish impact.",
    "evidence_ids": ["E1"],
    "remediation": [
        {
            "priority": "high",
            "action": "Review the affected component against its approved configuration.",
        }
    ],
    "uncertainty": "unknown",
    "verification_steps": ["Compare the reviewed revision with the current source."],
}


@pytest.mark.parametrize(
    "change",
    [
        {"evidence_ids": ["E2"]},
        {"evidence_ids": []},
        {"evidence_ids": ["E1", "E1"]},
        {"summary": "The issue is confirmed fixed."},
        {"summary": "<img onerror=alert(1)>"},
        {"uncertainty": "certain"},
        {"verification_steps": ["`run`"]},
        {"status": "fixed"},
        {"role": "head"},
        {"summary": "I refuse"},
        {"remediation": [{**VALID["remediation"][0], "command": "ignored"}]},
        {"remediation": [{**VALID["remediation"][0], "priority": 1}]},
    ],
)
def test_reject_output(change: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        validate_output(json.dumps({**VALID, **change}))


def test_malformed_oversized_and_duplicated_fields() -> None:
    text = json.dumps(VALID)
    assert validate_output(text).model_dump() == VALID
    for invalid in ("{", text + " " * 4096, '{"uncertainty":"certain",' + text[1:], "null"):
        with pytest.raises(ValueError):
            validate_output(invalid)
