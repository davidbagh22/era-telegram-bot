import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Chat, Message, User as TelegramUser

from app.database.base import Base
from app.database.models import AppSetting
from app.utils.constants import ApplicationStatus
from app.handlers.era_spyfall import (
    LOCATIONS,
    MIN_PLAYERS,
    MAX_PLAYERS,
    _card,
    spy_guess_callback,
    spy_callback,
    activate_private,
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

class SpyfallGroupFlowTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.key = "era_spyfall:-100123:77"
        self.token = "flow123"
        self.bot = Mock()
        self.bot.send_message = AsyncMock()
        self.bot.edit_message_text = AsyncMock()
        self.room = {
            "token": self.token,
            "status": "lobby",
            "chat_id": -100123,
            "thread_id": 77,
            "message_id": 99,
            "creator_id": 4,
            "active_user": 4,
            "bot_username": "ERA_1bot",
            "participants": [1, 2, 3, 4],
            "players": {str(i): f"Игрок {i}" for i in range(1, 5)},
            "private_ready": ["1", "2", "3", "4"],
            "votes": {},
            "expires_at": (
                datetime.now(timezone.utc) + timedelta(minutes=5)
            ).isoformat(),
        }
        async with self.sessions() as session:
            session.add(AppSetting(key=self.key, value=json.dumps(self.room)))
            await session.commit()

    async def asyncTearDown(self):
        await self.engine.dispose()

    def group_query(self, uid, action):
        message = Message(
            message_id=99,
            date=datetime.now(timezone.utc),
            chat=Chat(id=-100123, type="supergroup"),
            message_thread_id=77,
        ).as_(self.bot)
        return SimpleNamespace(
            message=message,
            from_user=TelegramUser(id=uid, first_name=f"Игрок {uid}", is_bot=False),
            data=action,
            answer=AsyncMock(),
            bot=self.bot,
        )

    async def load_room(self):
        async with self.sessions() as session:
            row = await session.scalar(
                select(AppSetting).where(AppSetting.key == self.key)
            )
            return json.loads(row.value)

    async def test_group_lobby_to_private_role_guess_result(self):
        update = AsyncMock()
        start = self.group_query(4, f"spy:start:{self.token}")
        dm_guess = SimpleNamespace(
            from_user=TelegramUser(id=4, first_name="Игрок 4", is_bot=False),
            data=f"spy:answer:{self.token}:0",
            answer=AsyncMock(),
            bot=self.bot,
        )
        with (
            patch(
                "app.handlers.era_spyfall.secrets.choice",
                side_effect=[4, LOCATIONS[0]],
            ),
            patch("app.handlers.era_spyfall._update", new=update),
        ):
            async with self.sessions() as session:
                await spy_callback(start, SimpleNamespace(), session)
            started = await self.load_room()
            assert started["status"] == "playing"
            assert started["spy_id"] == 4
            assert started["location"] == LOCATIONS[0]
            assert self.bot.send_message.await_count == 4

            async with self.sessions() as session:
                await spy_guess_callback(dm_guess, session)

        finished = await self.load_room()
        assert finished["status"] == "finished"
        assert finished["spy_guessed"] is True
        assert "Шпион угадал локацию" in finished["result"]
        assert update.await_count == 3

    async def test_interrupted_role_delivery_is_persisted_and_never_replayed(self):
        start = self.group_query(4, f"spy:start:{self.token}")
        self.bot.send_message.side_effect = [None, RuntimeError("simulated process crash")]
        update = AsyncMock()

        with (
            patch(
                "app.handlers.era_spyfall.secrets.choice",
                side_effect=[4, LOCATIONS[0]],
            ),
            patch("app.handlers.era_spyfall._update", new=update),
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated process crash"):
                async with self.sessions() as session:
                    await spy_callback(start, SimpleNamespace(), session)

        saved = await self.load_room()
        self.assertEqual(saved["status"], "starting")
        self.assertEqual(saved["spy_id"], 4)
        self.assertEqual(saved["location"], LOCATIONS[0])
        self.assertEqual(self.bot.send_message.await_count, 2)
        card_text, card_markup = _card(saved)
        self.assertIn("результат отправки ролей пока не подтверждён", card_text.lower())
        self.assertIsNone(card_markup)

        self.bot.send_message.side_effect = None
        retry = self.group_query(4, f"spy:start:{self.token}")
        async with self.sessions() as session:
            await spy_callback(retry, SimpleNamespace(), session)

        self.assertIn("повтор заблокирован", retry.answer.await_args.args[0].lower())
        self.assertTrue(retry.answer.await_args.kwargs.get("show_alert"))
        self.assertEqual(self.bot.send_message.await_count, 2)
        self.assertEqual((await self.load_room())["status"], "starting")

    async def test_pending_card_edit_failure_does_not_prevent_role_delivery(self):
        start = self.group_query(4, f"spy:start:{self.token}")
        update = AsyncMock(
            side_effect=[
                TelegramAPIError(method=Mock(), message="message edit failed"),
                None,
            ]
        )

        with (
            patch(
                "app.handlers.era_spyfall.secrets.choice",
                side_effect=[4, LOCATIONS[0]],
            ),
            patch("app.handlers.era_spyfall._update", new=update),
        ):
            async with self.sessions() as session:
                await spy_callback(start, SimpleNamespace(), session)

        saved = await self.load_room()
        self.assertEqual(saved["status"], "playing")
        self.assertEqual(saved["spy_id"], 4)
        self.assertEqual(saved["location"], LOCATIONS[0])
        self.assertEqual(self.bot.send_message.await_count, 4)
        self.assertEqual(update.await_count, 2)
        self.assertEqual(start.answer.await_args.args, ("Игра началась!",))

    async def test_private_readiness_does_not_restore_lobby_after_start_wins_race(self):
        self.room["private_ready"] = ["2", "3", "4"]
        async with self.sessions() as session:
            row = await session.scalar(
                select(AppSetting).where(AppSetting.key == self.key)
            )
            row.value = json.dumps(self.room)
            await session.commit()

        message = SimpleNamespace(
            from_user=TelegramUser(id=1, first_name="Игрок 1", is_bot=False),
            answer=AsyncMock(),
            bot=self.bot,
        )
        user = SimpleNamespace(
            telegram_id=1,
            application_status=ApplicationStatus.APPROVED,
            is_blocked=False,
            is_archived=False,
        )

        async def start_won_lock(session, key):
            started = {
                **self.room,
                "status": "playing",
                "spy_id": 4,
                "location": LOCATIONS[0],
            }
            await session.execute(
                update(AppSetting)
                .where(AppSetting.key == key)
                .values(value=json.dumps(started))
                .execution_options(synchronize_session=False)
            )
            await session.commit()

        card_update = AsyncMock()
        with (
            patch("app.handlers.era_spyfall._lock", new=start_won_lock),
            patch("app.handlers.era_spyfall._update", new=card_update),
        ):
            async with self.sessions() as session:
                handled = await activate_private(
                    message, f"spy_{self.token}", session, user
                )

        saved = await self.load_room()
        assert handled is True
        assert saved["status"] == "playing"
        assert saved["private_ready"] == ["2", "3", "4"]
        assert "Раунд уже начался" in message.answer.await_args.args[0]
        card_update.assert_not_awaited()

    async def test_replayed_start_callback_does_not_resend_roles_or_reset_round(self):
        self.room.update(
            status="playing",
            spy_id=4,
            location=LOCATIONS[0],
            votes={},
        )
        async with self.sessions() as session:
            row = await session.scalar(
                select(AppSetting).where(AppSetting.key == self.key)
            )
            row.value = json.dumps(self.room)
            await session.commit()

        query = self.group_query(4, f"spy:start:{self.token}")
        card_update = AsyncMock()
        with patch("app.handlers.era_spyfall._update", new=card_update):
            async with self.sessions() as session:
                await spy_callback(query, SimpleNamespace(), session)

        saved = await self.load_room()
        assert query.answer.await_args.args == ("Раунд уже начался.",)
        assert query.answer.await_args.kwargs == {"show_alert": True}
        self.bot.send_message.assert_not_awaited()
        card_update.assert_not_awaited()
        assert saved["status"] == "playing"
        assert saved["spy_id"] == 4
        assert saved["location"] == LOCATIONS[0]

    async def test_negative_group_vote_index_is_rejected(self):
        self.room.update(status="voting", spy_id=4, location=LOCATIONS[0], votes={})
        async with self.sessions() as session:
            row = await session.scalar(
                select(AppSetting).where(AppSetting.key == self.key)
            )
            row.value = json.dumps(self.room)
            await session.commit()

        query = self.group_query(1, f"spy:pick:{self.token}:-1")
        card_update = AsyncMock()
        with patch("app.handlers.era_spyfall._update", new=card_update):
            async with self.sessions() as session:
                await spy_callback(query, SimpleNamespace(), session)

        assert query.answer.await_args.args == ("Кнопка устарела.",)
        assert query.answer.await_args.kwargs == {"show_alert": True}
        saved = await self.load_room()
        assert saved["votes"] == {}
        card_update.assert_not_awaited()

    async def test_stale_leave_button_does_not_claim_success_during_round(self):
        self.room.update(status="playing", spy_id=4, location=LOCATIONS[0])
        async with self.sessions() as session:
            row = await session.scalar(
                select(AppSetting).where(AppSetting.key == self.key)
            )
            row.value = json.dumps(self.room)
            await session.commit()

        query = self.group_query(4, f"spy:leave:{self.token}")
        card_update = AsyncMock()
        with patch("app.handlers.era_spyfall._update", new=card_update):
            async with self.sessions() as session:
                await spy_callback(query, SimpleNamespace(), session)

        assert query.answer.await_args.args == (
            "Раунд уже начался. Выйти из лобби уже нельзя.",
        )
        assert query.answer.await_args.kwargs == {"show_alert": True}
        saved = await self.load_room()
        assert saved["status"] == "playing"
        assert saved["participants"] == [1, 2, 3, 4]
        card_update.assert_not_awaited()

    async def test_group_votes_finish_round_with_team_result(self):
        self.room.update(status="voting", spy_id=4, location=LOCATIONS[0])
        async with self.sessions() as session:
            row = await session.scalar(
                select(AppSetting).where(AppSetting.key == self.key)
            )
            row.value = json.dumps(self.room)
            await session.commit()

        update = AsyncMock()
        with patch("app.handlers.era_spyfall._update", new=update):
            for uid in (1, 2, 3, 4):
                query = self.group_query(uid, f"spy:pick:{self.token}:3")
                async with self.sessions() as session:
                    await spy_callback(query, SimpleNamespace(), session)
                assert query.answer.await_args.args == ("Голос принят.",)

        finished = await self.load_room()
        assert finished["status"] == "finished"
        assert "Шпиона нашли!" in finished["result"]
        assert update.await_count == 4

    async def test_host_leaving_lobby_reassigns_creator_and_active_user(self):
        query = self.group_query(4, f"spy:leave:{self.token}")
        card_update = AsyncMock()
        with patch("app.handlers.era_spyfall._update", new=card_update):
            async with self.sessions() as session:
                await spy_callback(query, SimpleNamespace(), session)

        saved = await self.load_room()
        self.assertEqual(saved["participants"], [1, 2, 3])
        self.assertEqual(saved["creator_id"], 1)
        self.assertEqual(saved["active_user"], 1)
        self.assertNotIn("4", saved["players"])
        self.assertNotIn("4", saved["private_ready"])
        self.assertEqual(query.answer.await_args.args, ("Ты вышел из лобби.",))
        card_update.assert_awaited_once()

    async def test_last_player_leaving_lobby_closes_room(self):
        self.room.update(
            participants=[4],
            players={"4": "Игрок 4"},
            private_ready=["4"],
            creator_id=4,
            active_user=4,
        )
        async with self.sessions() as session:
            row = await session.scalar(
                select(AppSetting).where(AppSetting.key == self.key)
            )
            row.value = json.dumps(self.room)
            await session.commit()

        query = self.group_query(4, f"spy:leave:{self.token}")
        card_update = AsyncMock()
        with patch("app.handlers.era_spyfall._update", new=card_update):
            async with self.sessions() as session:
                await spy_callback(query, SimpleNamespace(), session)

        saved = await self.load_room()
        self.assertEqual(saved["status"], "finished")
        self.assertEqual(saved["result"], "Лобби закрыто.")
        self.assertEqual(saved["participants"], [])
        self.assertEqual(query.answer.await_args.args, ("Ты вышел из лобби.",))
        card_update.assert_awaited_once()

    async def test_start_is_rejected_below_minimum_player_count(self):
        self.room.update(
            participants=[1, 2, 3],
            players={str(i): f"Игрок {i}" for i in (1, 2, 3)},
            private_ready=["1", "2", "3"],
            creator_id=1,
            active_user=1,
        )
        async with self.sessions() as session:
            row = await session.scalar(
                select(AppSetting).where(AppSetting.key == self.key)
            )
            row.value = json.dumps(self.room)
            await session.commit()

        query = self.group_query(1, f"spy:start:{self.token}")
        card_update = AsyncMock()
        with patch("app.handlers.era_spyfall._update", new=card_update):
            async with self.sessions() as session:
                await spy_callback(query, SimpleNamespace(), session)

        saved = await self.load_room()
        self.assertEqual(saved["status"], "lobby")
        self.assertEqual(query.answer.await_args.args, (
            "Нужно 4 игрока и открытая личка у каждого.",
        ))
        self.assertTrue(query.answer.await_args.kwargs.get("show_alert"))
        self.bot.send_message.assert_not_awaited()
        card_update.assert_not_awaited()

    async def test_previous_session_start_callback_cannot_mutate_replacement_room(self):
        query = self.group_query(4, "spy:start:oldtoken")
        card_update = AsyncMock()
        with patch("app.handlers.era_spyfall._update", new=card_update):
            async with self.sessions() as session:
                await spy_callback(query, SimpleNamespace(), session)

        saved = await self.load_room()
        self.assertEqual(saved["token"], self.token)
        self.assertEqual(saved["status"], "lobby")
        self.assertEqual(query.answer.await_args.args, ("Раунд уже закрыт.",))
        self.assertTrue(query.answer.await_args.kwargs.get("show_alert"))
        self.bot.send_message.assert_not_awaited()
        card_update.assert_not_awaited()


