from __future__ import annotations

import pytest

from app.api import rate_limit


@pytest.fixture(autouse=True)
def _reset_in_process_rate_limit():
    # Without Redis the limiter keeps per-process counters; isolate tests.
    rate_limit._LOCAL_BUCKETS.clear()
    yield
    rate_limit._LOCAL_BUCKETS.clear()
