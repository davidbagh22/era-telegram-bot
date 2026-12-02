import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.base import Base
from app.database.models import AppSetting
from app.handlers.era_spyfall import (
    LOCATIONS,
    MIN_PLAYERS,
    MAX_PLAYERS,
    _card,
    spy_guess_callback,
)
from app.services.game_room_presenter import GAME_CARDS


def test_spyfall_lobby_shows_ready_state_and_private_role_link():
    room = {
        "status": "lobby",
        "token": "abc123",
        "bot_username": "ERA_1bot",
        "participants": [1, 2, 3, 4],
        "players": {str(i): f"Игрок {i}" for i in range(1, 5)},
        "private_ready": ["1", "2", "3", "4"],
        "creator_id": 1,
        "active_user": 1,
    }
    text, markup = _card(room)
    buttons = [button for row in markup.inline_keyboard for button in row]
    assert "4/4" in text and all(name in text for name in room["players"].values())
    assert any(
        button.url == "https://t.me/ERA_1bot?start=spy_abc123" for button in buttons
    )
    assert any(button.callback_data == "spy:start:abc123" for button in buttons)
    assert MIN_PLAYERS == 4


def test_spyfall_locations_are_unique_and_neutral():
    assert len(LOCATIONS) == len(set(LOCATIONS))
    assert len(LOCATIONS) >= 15
    assert not any(
        "полит" in location.casefold() or "войн" in location.casefold()
        for location in LOCATIONS
    )


def test_vote_keyboard_uses_short_callback_data():
    room = {
        "status": "voting",
        "token": "abc123",
        "participants": [1, 2, 3, 4],
        "players": {str(i): f"Имя игрока {i}" for i in range(1, 5)},
        "votes": {},
    }
    _, markup = _card(room)
    callbacks = [
        button.callback_data for row in markup.inline_keyboard for button in row
    ]
    assert all(len(value.encode()) <= 64 for value in callbacks)

class SpyfallGuessCallbackTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.key = "era_spyfall:-100123:77"
        self.token = "abc123"
        self.room = {
            "token": self.token,
            "status": "playing",
            "spy_id": 4,
            "location": LOCATIONS[0],
            "participants": [1, 2, 3, 4],
            "expires_at": (
                datetime.now(timezone.utc) + timedelta(minutes=5)
            ).isoformat(),
        }
        async with self.sessions() as session:
            session.add(AppSetting(key=self.key, value=json.dumps(self.room)))
            await session.commit()

    async def asyncTearDown(self):
        await self.engine.dispose()

    def query(self, index):
        return SimpleNamespace(
            from_user=SimpleNamespace(id=4),
            data=f"spy:answer:{self.token}:{index}",
            answer=AsyncMock(),
            bot=Mock(),
        )

    async def load_room(self):
        async with self.sessions() as session:
            row = await session.scalar(
                select(AppSetting).where(AppSetting.key == self.key)
            )
            return json.loads(row.value)

    async def test_first_guess_finishes_round_and_replay_cannot_change_result(self):
        update = AsyncMock()
        first = self.query(0)
        with patch("app.handlers.era_spyfall._update", new=update):
            async with self.sessions() as session:
                await spy_guess_callback(first, session)
            finished = await self.load_room()
            assert finished["status"] == "finished"
            assert finished["spy_guessed"] is True
            original_result = finished["result"]

            replay = self.query(1)
            async with self.sessions() as session:
                await spy_guess_callback(replay, session)

        assert replay.answer.await_args.args == ("Раунд уже закрыт.",)
        assert replay.answer.await_args.kwargs == {"show_alert": True}
        assert (await self.load_room())["result"] == original_result
        assert update.await_count == 1

    async def test_finished_round_rejects_stale_guess_without_overwriting_timeout_result(self):
        self.room.update(
            status="finished",
            result="⏱ Раунд уже завершён по времени.",
        )
        async with self.sessions() as session:
            row = await session.scalar(
                select(AppSetting).where(AppSetting.key == self.key)
            )
            row.value = json.dumps(self.room)
            await session.commit()

        query = self.query(0)
        update = AsyncMock()
        with patch("app.handlers.era_spyfall._update", new=update):
            async with self.sessions() as session:
                await spy_guess_callback(query, session)

        assert query.answer.await_args.args == ("Раунд уже закрыт.",)
        assert query.answer.await_args.kwargs == {"show_alert": True}
        assert (await self.load_room())["result"] == (
            "⏱ Раунд уже завершён по времени."
        )
        update.assert_not_awaited()

    async def test_malformed_and_negative_guess_indices_are_rejected(self):
        malformed = self.query(0)
        malformed.data = "spy:answer:abc123"
        negative = self.query(-1)
        for query in (malformed, negative):
            async with self.sessions() as session:
                await spy_guess_callback(query, session)
            assert query.answer.await_args.args == ("Кнопка устарела.",)
            assert query.answer.await_args.kwargs == {"show_alert": True}
        assert (await self.load_room())["status"] == "playing"

    async def test_spyfall_player_count_matches_runtime_limits(self):
        assert GAME_CARDS["spyfall"]["players"] == f"{MIN_PLAYERS}–{MAX_PLAYERS}"
        room = {
            "status": "lobby",
            "token": "abc123",
            "bot_username": "ERA_1bot",
            "participants": [1, 2, 3, 4],
            "players": {str(i): f"Игрок {i}" for i in range(1, 5)},
            "private_ready": ["1", "2", "3", "4"],
            "creator_id": 1,
            "active_user": 1,
        }
        text, _ = _card(room)
        assert f"{MIN_PLAYERS}–{MAX_PLAYERS} игроков" in text
