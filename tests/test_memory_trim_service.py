"""Freed memory must go back to the system instead of piling up until a restart."""
import asyncio
import gc
import logging
import sys

import pytest

from app.services import memory_trim_service as service


@pytest.fixture(autouse=True)
def _unfreeze(monkeypatch):
    monkeypatch.setattr(service, "_baseline_frozen", False)
    yield
    gc.unfreeze()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="glibc only")
def test_release_returns_freed_heap_to_the_system(caplog):
    # Small blocks stay below the mmap threshold, so free() alone keeps them.
    blocks = [bytearray(4096) for _ in range(20_000)]
    pin = bytearray(4096)
    del blocks
    before = service._rss_mb()

    with caplog.at_level(logging.INFO, logger=service.__name__):
        asyncio.run(service.release_free_memory())

    assert pin is not None
    assert before - service._rss_mb() > 40
    assert "Memory trimmed" in caplog.text


def test_release_is_silent_without_glibc(monkeypatch, caplog):
    def missing(_name):
        raise OSError("no libc")

    monkeypatch.setattr(service.ctypes, "CDLL", missing)
    with caplog.at_level(logging.INFO, logger=service.__name__):
        asyncio.run(service.release_free_memory())
    assert "Memory trimmed" not in caplog.text
