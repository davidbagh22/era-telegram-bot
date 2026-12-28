"""FSM persistence across clients, using isolated real Redis keys in CI."""
import inspect
import os
from uuid import uuid4

import pytest
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.redis import DefaultKeyBuilder, RedisStorage

from app import webapp


def test_startup_never_flushes_user_dialogues():
    assert '.flushdb(' not in inspect.getsource(webapp)


def test_redis_retains_dialogue_across_client_restart():
    import asyncio

    async def scenario():
        url = os.getenv('FSM_TEST_REDIS_URL')
        if url != "redis://127.0.0.1:6379/0" or os.getenv("GITHUB_ACTIONS") != "true":
            pytest.skip('Real Redis required; CI supplies FSM_TEST_REDIS_URL')
        builder = DefaultKeyBuilder(prefix='era-fsm-test:' + uuid4().hex)
        key = StorageKey(bot_id=1, chat_id=123, user_id=456)
        first = RedisStorage.from_url(url, key_builder=builder)
        second = RedisStorage.from_url(url, key_builder=builder)
        try:
            await first.set_state(key, 'EventWizard:date')
            await first.set_data(key, {'title': 'Test event', 'step': 3})
            await first.close()
            assert await second.get_state(key) == 'EventWizard:date'
            assert await second.get_data(key) == {'title': 'Test event', 'step': 3}
        finally:
            await second.set_state(key, None)
            await second.set_data(key, {})
            await second.close()
    asyncio.run(scenario())


def test_redis_dialogue_isolation_and_recovery_in_ci():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.services.era27_control import readiness

    async def scenario():
        url = os.getenv("FSM_TEST_REDIS_URL")
        if url != "redis://127.0.0.1:6379/0" or os.getenv("GITHUB_ACTIONS") != "true":
            pytest.skip("Requires the isolated CI Redis service")
        prefix = "era27-" + uuid4().hex
        builder = DefaultKeyBuilder(prefix=prefix)
        keys = [StorageKey(bot_id=1, chat_id=-123, user_id=n) for n in range(1, 101)]
        store = RedisStorage.from_url(url, key_builder=builder)
        try:
            await asyncio.gather(*(store.set_data(k, {"step": k.user_id}) for k in keys))
            await store.close()
            store = RedisStorage.from_url(url, key_builder=builder)
            state = SimpleNamespace(
                settings=SimpleNamespace(effective_base_url="mock", effective_webhook_secret="mock"),
                scheduler=SimpleNamespace(running=True), dispatcher=SimpleNamespace(storage=store))
            state.dispatcher.storage = SimpleNamespace(redis=SimpleNamespace(ping=AsyncMock(side_effect=ConnectionError())))
            assert await readiness(state) == ["redis"]
            state.dispatcher.storage = store
            assert not await readiness(state)
            await store.redis.connection_pool.disconnect()
            assert not await readiness(state)
            assert await asyncio.gather(*(store.get_data(k) for k in keys)) == [{"step": k.user_id} for k in keys]
        finally:
            await asyncio.gather(*(store.set_data(k, {}) for k in keys))
            await store.close()

    asyncio.run(scenario())
