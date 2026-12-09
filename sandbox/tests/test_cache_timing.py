import os
import random

import pytest

FLAKY_RATE = float(os.environ.get("FLAKY_RATE", "0"))


@pytest.mark.parametrize("attempt", range(5))
def test_cache_warmup_is_fast(attempt):
    """Simulated timing-sensitive test; FLAKY_RATE > 0 makes it nondeterministic."""
    elapsed = 0.2 if random.random() < FLAKY_RATE else 0.01
    assert elapsed < 0.1
