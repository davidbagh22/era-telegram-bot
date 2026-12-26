"""Optional encrypted inbox. Only unclaimed updates may be dispatched after restart.

ERA_WEBHOOK_INBOX=1 requires ERA_WEBHOOK_INBOX_KEY (a dedicated Fernet key).
Drain queued updates before disabling or rotating keys. Never replay uncertain
receipts automatically. This table is separate from application model metadata.
"""
import asyncio
import json
import logging
import os
import time

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import BigInteger, Column, Index, LargeBinary, MetaData, String, Table, delete, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

logger = logging.getLogger(__name__)
DAY = 86400
inbox = Table(
    "era_webhook_inbox", MetaData(),
    Column("bot_id", BigInteger, primary_key=True),
    Column("update_id", BigInteger, primary_key=True),
    Column("status", String(16), nullable=False),
    Column("payload", LargeBinary),
    Column("created", BigInteger, nullable=False),
    Column("changed", BigInteger, nullable=False),
    Index("ix_era_inbox_pending", "bot_id", "status", "created", "update_id"),
)


key_check = Table(
    "era_webhook_key_check", inbox.metadata,
    Column("bot_id", BigInteger, primary_key=True),
    Column("probe", LargeBinary, nullable=False),
)


class WebhookInbox:
    @classmethod
    def configured(cls, engine, bot_id, dispatch):
        if os.getenv("ERA_WEBHOOK_INBOX", "0") != "1":
            return None
        try:
            return cls(engine, bot_id, os.environ["ERA_WEBHOOK_INBOX_KEY"].encode(), dispatch)
        except (KeyError, ValueError):
            raise RuntimeError("Webhook inbox requires a dedicated valid Fernet key") from None

    def __init__(self, engine, bot_id, key, dispatch, clock=time.time):
        self.engine = engine
        self.bot_id = bot_id
        self.dispatch = dispatch
        self.cipher = Fernet(key)
        self.clock = clock
        self.wake = asyncio.Event()
        self.stopping = False
        self.maintenance_at = time.monotonic() + 300
        self.last_progress = time.monotonic()

    async def prepare(self):
        async with self.engine.begin() as conn:
            if conn.dialect.name == "postgresql":
                # Serialise the check/create pair across overlapping deploys.
                # This transaction-scoped lock has no relation to scheduler leadership.
                await conn.execute(text("SELECT pg_advisory_xact_lock(7202612270002)"))
            await conn.run_sync(inbox.metadata.create_all)
            insert = sqlite_insert if self.engine.dialect.name == "sqlite" else pg_insert
            marker = b"era-inbox-v1"
            await conn.execute(insert(key_check).values(
                bot_id=self.bot_id, probe=self.cipher.encrypt(marker)
            ).on_conflict_do_nothing(index_elements=["bot_id"]))
            probe = await conn.scalar(select(key_check.c.probe).where(key_check.c.bot_id == self.bot_id))
            try:
                if self.cipher.decrypt(probe) != marker:
                    raise InvalidToken
            except (InvalidToken, TypeError):
                raise RuntimeError("Cannot verify webhook inbox key") from None
        await self.cleanup()

    async def put(self, payload):
        now = int(self.clock())
        encrypted = self.cipher.encrypt(json.dumps(payload, ensure_ascii=False).encode())
        insert = sqlite_insert if self.engine.dialect.name == "sqlite" else pg_insert
        query = insert(inbox).values(
            bot_id=self.bot_id, update_id=payload["update_id"], status="queued",
            payload=encrypted, created=now, changed=now,
        ).on_conflict_do_nothing(index_elements=["bot_id", "update_id"])
        async with self.engine.begin() as conn:
            await conn.execute(query)
        self.wake.set()

    async def process_one(self):
        now = int(self.clock())
        c = inbox.c
        pending = (c.bot_id == self.bot_id, c.status == "queued", c.created > now - DAY)
        async with self.engine.connect() as conn:
            row = (await conn.execute(
                select(c.update_id, c.payload).where(*pending)
                .order_by(c.created, c.update_id).limit(1)
            )).first()
        if row is None:
            return False
        try:
            payload = json.loads(self.cipher.decrypt(row.payload))
            if not isinstance(payload, dict) or payload.get("update_id") != row.update_id:
                raise ValueError("invalid receipt")
        except (InvalidToken, ValueError, TypeError):
            async with self.engine.begin() as conn:
                await conn.execute(update(inbox).where(*pending, c.update_id == row.update_id)
                                   .values(status="quarantined", changed=now))
            logger.error("Isolated unreadable webhook receipt %s", row.update_id)
            return True
        # Commit the claim before any side effects. A competing worker must
        # observe that the queued state has already changed and skip dispatch.
        async with self.engine.begin() as conn:
            claimed = await conn.execute(
                update(inbox).where(*pending, c.update_id == row.update_id)
                .values(status="processing", changed=now, payload=None)
            )
            if claimed.rowcount != 1:
                return True
        cancelled = False
        try:
            await asyncio.wait_for(self.dispatch(payload), timeout=120)
            status = "done"
        except asyncio.CancelledError:
            cancelled = True
            status = "uncertain"
            logger.error("Webhook interrupted; review receipt %s", row.update_id)
        except Exception:  # noqa: BLE001 - payload must not enter logs
            status = "uncertain"
            logger.error("Webhook dispatch uncertain; review receipt %s", row.update_id)
        async with self.engine.begin() as conn:
            await conn.execute(
                update(inbox).where(c.bot_id == self.bot_id, c.update_id == row.update_id,
                                    c.status == "processing")
                .values(status=status, changed=int(self.clock()))
            )
        if cancelled:
            raise asyncio.CancelledError()
        return True

    async def cleanup(self):
        now = int(self.clock())
        c = inbox.c
        async with self.engine.begin() as conn:
            for old, new, age in (("processing", "uncertain", 1800), ("queued", "expired", DAY), ("quarantined", "expired", DAY)):
                result = await conn.execute(
                    update(inbox).where(c.bot_id == self.bot_id, c.status == old, c.changed <= now - age)
                    .values(status=new, changed=now, payload=None)
                )
                if result.rowcount:
                    logger.error("Webhook receipts require review: %d %s", result.rowcount, new)
            await conn.execute(
                delete(inbox).where(c.bot_id == self.bot_id,
                                    c.status.in_(["done", "uncertain", "expired"]),
                                    c.changed <= now - 7 * DAY)
            )

    def stop(self):
        self.stopping = True
        self.wake.set()

    async def run(self):
        while not self.stopping:
            self.wake.clear()
            try:
                if time.monotonic() >= self.maintenance_at:
                    self.maintenance_at = time.monotonic() + 300
                    try:
                        await self.cleanup()
                    except Exception:  # noqa: BLE001 - no SQL or payload in logs
                        logger.error("Inbox retention failed; check cleanup permissions")
                processed = await self.process_one()
                self.last_progress = time.monotonic()
                if processed:
                    continue
            except asyncio.CancelledError:
                if self.stopping or asyncio.current_task().cancelling():
                    raise
                # A cancelled child dispatch has already been marked uncertain.
                continue
            except Exception:  # noqa: BLE001 - retain pending receipts without logging data
                logger.error("Webhook inbox unavailable; inspect storage and encryption key")
                await asyncio.sleep(2)
                continue
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=5)
            except asyncio.TimeoutError:
                pass
