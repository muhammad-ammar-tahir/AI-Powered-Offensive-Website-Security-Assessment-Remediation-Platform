"""Closed guidance vocabulary for synthetic evidence with unknown coverage."""

import json
from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.ai_providers import MAX_TEXT, Provider


class StrictOutput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


class Remediation(StrictOutput):
    priority: Literal["high", "medium", "low"]
    action: Literal[
        "Review the affected component against its approved configuration.",
        "Prepare a minimal correction only if the issue is reproduced.",
        "Request peer review of the proposed change before release.",
        "Document any remaining gaps in coverage.",
    ]


class Guidance(StrictOutput):
    summary: Literal[
        "The synthetic observation suggests a possible control gap.",
        "The available observation is insufficient to establish impact.",
        "The reviewed change still needs independent verification.",
    ]
    evidence_ids: list[Literal["E1"]] = Field(min_length=1, max_length=1)
    remediation: list[Remediation] = Field(min_length=1, max_length=4)
    uncertainty: Literal["unknown", "limited"]
    verification_steps: list[
        Literal[
            "Compare the reviewed revision with the current source.",
            "Reproduce the reported condition using an isolated fixture.",
            "Add a regression test that fails before the correction.",
            "Repeat the test after the change and record the result.",
            "Check unaffected behavior with a negative control.",
        ]
    ] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def unique_steps(self) -> Self:
        if len({r.action for r in self.remediation}) != len(self.remediation) or len(
            set(self.verification_steps)
        ) != len(self.verification_steps):
            raise ValueError("Duplicate guidance")
        return self


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate key")
    return obj


def validate_output(text: str) -> Guidance:
    if len(text.encode()) > MAX_TEXT:
        raise ValueError("Oversized guidance")
    try:
        data = json.loads(text, object_pairs_hook=unique_object)
    except RecursionError:
        raise ValueError("Nested guidance") from None
    return Guidance.model_validate(data)


class Recommendation(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    finding_id: UUID
    revision: int
    provider: Provider
    model: str
    input_digest: str
    prompt_version: str
    state: Literal["pending", "approved", "rejected"]
    created_at: datetime
    approved_at: datetime | None
    rejected_at: datetime | None
    guidance: Guidance
