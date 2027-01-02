import pytest

from app.core.retry import retry_delay


@pytest.mark.parametrize(("attempt", "seconds"), [(1, 30), (2, 120), (3, 480), (4, 1920)])
def test_each_wait_is_four_times_as_long(attempt, seconds) -> None:
    waits = [retry_delay(attempt).total_seconds() for _ in range(200)]
    assert seconds <= min(waits) and max(waits) <= seconds * 1.25
    assert len(set(waits)) > 1  # not all at the same moment
