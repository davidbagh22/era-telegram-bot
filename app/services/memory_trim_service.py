"""Return freed heap memory to the operating system.

glibc keeps freed blocks for reuse, so after certificates, PDF exports and the
per-minute jobs the process stayed larger although nothing was leaking (object
counts are flat). On the 512 MB instance that slack grew until a restart.
"""
from __future__ import annotations

import ctypes
import gc
import logging
import os

logger = logging.getLogger(__name__)

_baseline_frozen = False


def _rss_mb() -> float:
    with open("/proc/self/statm", encoding="ascii") as handle:
        return int(handle.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1024 / 1024


async def release_free_memory() -> None:
    """Collect reference cycles, then hand free heap pages back to the system.

    Stays a coroutine on purpose: APScheduler runs plain functions in a worker
    thread, and finalizers of asyncio objects must run on the event loop thread.
    """
    global _baseline_frozen
    try:
        before = _rss_mb()
        gc.collect()
        if not _baseline_frozen:
            # Modules and models live until exit. Excluding them keeps every
            # later collection short instead of walking ~700k objects.
            gc.freeze()
            _baseline_frozen = True
        ctypes.CDLL(None).malloc_trim(0)
        after = _rss_mb()
    except (OSError, AttributeError):
        # Not Linux/glibc (local development): nothing to trim.
        return
    logger.info("Memory trimmed: rss_mb before=%.0f after=%.0f", before, after)
