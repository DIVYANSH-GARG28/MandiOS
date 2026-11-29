import functools
from typing import Callable, TypeVar
import anyio
from app.core.config import settings

T = TypeVar("T")
_AI_LIMITER: anyio.CapacityLimiter | None = None


def _get_limiter() -> anyio.CapacityLimiter:
    global _AI_LIMITER
    cap = max(1, int(getattr(settings, "AI_MAX_CONCURRENT_JOBS", 2)))
    if _AI_LIMITER is None or _AI_LIMITER.total_tokens != cap:
        _AI_LIMITER = anyio.CapacityLimiter(cap)
    return _AI_LIMITER


async def run_cpu_inference(func: Callable[..., T], *args, **kwargs) -> T:
    """
    Offload CPU-heavy Whisper/OCR execution to a bounded AnyIO worker thread
    so the FastAPI asyncio event loop remains responsive for healthchecks & API calls.
    """
    limiter = _get_limiter()
    return await anyio.to_thread.run_sync(functools.partial(func, *args, **kwargs), limiter=limiter)
