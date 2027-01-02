import random
from datetime import timedelta


def retry_delay(attempt: int) -> timedelta:
    """How long to wait after this failed attempt: about 30 s, 2 min, 8 min and 32 min.

    Longer each time, so that a struggling service can recover. The random part keeps many failed
    jobs from all coming back at the same moment.
    """
    return timedelta(seconds=30 * 4 ** (attempt - 1) * random.uniform(1, 1.25))  # noqa: S311
