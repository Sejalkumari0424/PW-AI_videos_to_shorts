import asyncio
import functools
import logging

from backend.utils.encoding import sanitize_unicode
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)
T = TypeVar("T")


def async_retry(
    max_attempts: int = 3,
    delay_sec: float = 2.0,
    backoff: float = 2.0,
    exceptions: tuple = (Exception,),
):
    def decorator(func: Callable):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            last_exc = None
            wait = delay_sec
            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exc = e
                    logger.warning(
                        "%s attempt %d/%d failed: %s",
                        func.__name__,
                        attempt,
                        max_attempts,
                        sanitize_unicode(str(e)),
                    )
                    if attempt < max_attempts:
                        await asyncio.sleep(wait)
                        wait *= backoff
            raise last_exc
        return wrapper
    return decorator
