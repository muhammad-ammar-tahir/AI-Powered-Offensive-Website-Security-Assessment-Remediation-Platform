"""Regression checks for the CI/disposable test split."""

import pytest

from scripts.verify_test import (
    ALIASES,
    DELIVERY,
    HEALTH,
    HONESTY,
    HOST_ONLY,
    PREFLIGHT,
    READINESS,
    inventory,
)


def test_gate_requires_top_level_tests_and_separates_host_checks() -> None:
    fixtures = {
        f"{path}::test_fixture" for path in (HEALTH, READINESS, PREFLIGHT, HONESTY, DELIVERY)
    }
    for required in (HONESTY, DELIVERY):
        with pytest.raises(ValueError, match="missing"):
            inventory(fixtures - {f"{required}::test_fixture"})
    alias, source = next(iter(ALIASES.items()))
    with pytest.raises(ValueError, match="alias"):
        inventory(fixtures | {f"{alias}::test_copy"})
    with pytest.raises(ValueError, match="Unclassified"):
        inventory(fixtures | {"tests/integration/test_unknown.py::test_unknown"})
    groups = inventory(
        fixtures
        | {f"{alias}::test_copy", f"{source}::test_copy"}
        | {f"{path}::test_host" for path in HOST_ONLY}
    )
    assert groups["aliases"] == groups["other unit"] == 1
    assert sum(groups[path] for path in HOST_ONLY) == 2
