import pytest

from tests.unit.test_scope_immutability import (
    scope_immut_env,  # noqa: F401
    test_url_change_invalidates_scope_and_blocks_scan_until_reapproved,
)

pytestmark = pytest.mark.integration

__all__ = [
    "scope_immut_env",
    "test_url_change_invalidates_scope_and_blocks_scan_until_reapproved",
]
