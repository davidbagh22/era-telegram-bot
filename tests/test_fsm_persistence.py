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
        if not url:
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


def _database_storage(path):
    from sqlalchemy import text

    from app.database.kv_models import KeyValueEntry
    from app.services.fsm_database_storage import DatabaseStorage

    async def build():
        storage = DatabaseStorage.from_database_url(os.getenv('FSM_TEST_DATABASE_URL') or f'sqlite+aiosqlite:///{path}')
        async with storage.redis.engine.begin() as conn:
            await conn.run_sync(KeyValueEntry.__table__.create, checkfirst=True)
            await conn.execute(text('DELETE FROM key_value_entries'))
        return storage
    return build


def test_database_keeps_dialogue_across_restart_and_expires_markers(tmp_path):
    import asyncio

    from app.api.session_revocation import is_session_revoked, revoke_user_sessions
    from app.services.fsm_database_storage import DatabaseStorage

    async def scenario():
        first = await _database_storage(tmp_path / 'kv.db')()
        url = first.redis.engine.url.render_as_string(hide_password=False)
        key = StorageKey(bot_id=1, chat_id=123, user_id=456)
        await first.set_state(key, 'EventWizard:date')
        await first.set_data(key, {'title': 'Встреча', 'step': 3})
        await first.update_data(key, {'step': 4})
        assert await revoke_user_sessions(first.redis, 77)
        await first.close()

        second = DatabaseStorage.from_database_url(url)
        assert await second.get_state(key) == 'EventWizard:date'
        assert await second.get_data(key) == {'title': 'Встреча', 'step': 4}
        assert await is_session_revoked(second.redis, 77, 1)
        assert not await is_session_revoked(second.redis, 78, 1)
        await second.redis.set('gone', 1, ex=0)
        assert await second.redis.get('gone') is None
        await second.set_state(key, None)
        await second.set_data(key, {})
        assert await second.get_state(key) is None
        assert await second.get_data(key) == {}
        await second.close()
    asyncio.run(scenario())


def test_failed_redis_copy_aborts_startup_and_is_retried(tmp_path):
    import asyncio

    from redis.exceptions import RedisError

    from app.services.fsm_redis_migration import MARKER, migrate_dialogues

    async def scenario():
        storage = await _database_storage(tmp_path / 'kv.db')()
        try:
            with pytest.raises((RedisError, OSError)):
                await migrate_dialogues(storage, storage.redis.engine, 'redis://127.0.0.1:1/0')
            assert await storage.redis.get(MARKER) is None
        finally:
            await storage.close()
    asyncio.run(scenario())


def test_dialogues_move_to_database_and_back(tmp_path, monkeypatch):
    import asyncio

    url = os.getenv('FSM_TEST_REDIS_URL')
    if not url:
        pytest.skip('Real Redis required; CI supplies FSM_TEST_REDIS_URL')

    async def scenario():
        from app.api.session_revocation import is_session_revoked, revoke_user_sessions
        from app.services import fsm_redis_migration as migration

        monkeypatch.setattr(migration, 'CATCH_UP_PAUSE', 0.05)
        moved, late, cleared, both = (StorageKey(1, 987000 + i, 987000 + i) for i in range(4))
        old = RedisStorage.from_url(url)
        storage = await _database_storage(tmp_path / 'kv.db')()
        engine = storage.redis.engine
        try:
            for key in (moved, cleared, both):
                await old.set_state(key, 'Registration:name')
                await old.set_data(key, {'name': 'Анна'})
            catch_up = await migration.migrate_dialogues(storage, engine, url)
            assert await storage.get_state(moved) == 'Registration:name'
            assert await storage.get_data(moved) == {'name': 'Анна'}

            await migration.confirm_database_move(engine)

            # The previous instance still serves for a while.
            await storage.set_state(both, 'Registration:age')
            await old.set_state(both, 'Registration:stale')
            await old.set_state(moved, 'Registration:city')
            await old.set_state(late, 'Registration:start')
            await old.set_state(cleared, None)
            await old.set_data(cleared, {})
            await revoke_user_sessions(old.redis, 987001)
            await asyncio.sleep(1)
            assert await storage.get_state(both) == 'Registration:age'
            assert await storage.get_state(moved) == 'Registration:city'
            assert await storage.get_state(late) == 'Registration:start'
            assert await storage.get_state(cleared) is None
            assert await storage.get_data(cleared) == {}
            assert await is_session_revoked(storage.redis, 987001, 1)
            catch_up.cancel()
            await asyncio.gather(catch_up, return_exceptions=True)

            # Later restarts neither need Redis nor overwrite newer dialogues.
            await storage.set_state(moved, 'Registration:done')
            await storage.set_state(late, None)
            assert await migration.migrate_dialogues(storage, engine, 'redis://127.0.0.1:1/0') is None
            assert await storage.get_state(moved) == 'Registration:done'

            # Rolling back to Redis keeps the newest dialogues and markers.
            assert await migration.migrate_dialogues(old, engine, url) is None
            assert await old.get_state(moved) == 'Registration:done'
            assert await old.get_state(late) is None
            assert await is_session_revoked(old.redis, 987001, 1)
            assert 0 < await old.redis.ttl('era:session:revoked_before:987001') <= 3660
            assert await storage.redis.get(migration.MARKER) is None
        finally:
            for key in (moved, late, cleared, both):
                await old.set_state(key, None)
                await old.set_data(key, {})
            await old.redis.delete('era:session:revoked_before:987001')
            await old.close()
            await storage.close()
    asyncio.run(scenario())


def test_database_mode_builds_dispatcher_without_redis(monkeypatch, tmp_path):
    from aiogram.fsm.storage.memory import SimpleEventIsolation

    from app import bot as bot_module
    from app.services.fsm_database_storage import DatabaseStorage

    captured = {}

    class Stop(Exception):
        pass

    def fake_dispatcher(**kwargs):
        captured.update(kwargs)
        raise Stop

    monkeypatch.setenv('FSM_STORAGE_MODE', 'database')
    monkeypatch.setattr(bot_module, 'Dispatcher', fake_dispatcher)
    settings = type('S', (), {'database_url': f'sqlite+aiosqlite:///{tmp_path}/kv.db'})()
    with pytest.raises(Stop):
        bot_module.create_dispatcher(settings, None)
    assert isinstance(captured['storage'], DatabaseStorage)
    assert isinstance(captured['events_isolation'], SimpleEventIsolation)
