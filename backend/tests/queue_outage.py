"""Selected only by verify_test --o1 after it stops its own disposable Redis."""

import time

import pytest
from kombu.exceptions import OperationalError

from app.workers.tasks import health_check


@pytest.mark.parametrize("retry", [False, True])
def test_broker_down_fails_promptly(retry: bool) -> None:
    # Avoid subscribing to the unavailable result backend before testing broker I/O.
    start = time.monotonic()
    with pytest.raises(OperationalError):
        health_check.apply_async(ignore_result=True, retry=retry)
    assert time.monotonic() - start < 5
