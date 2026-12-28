"""PostgreSQL smoke and bounded load measurements, restricted to disposable CI."""
import asyncio
import os
import statistics
import time
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from cryptography.fernet import Fernet
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.models import AppSetting
from app.services import leadership_weekly_service as pulse
from app.services.era27_control import dashboard_sql
from app.services.era27_inbox import WebhookInbox, inbox


async def check_pulse(engine):
    # Use a private schema with no inherited application settings.
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE app_settings (id serial PRIMARY KEY, key varchar(100) UNIQUE, "
                                "value json, updated_by integer, created_at timestamptz DEFAULT now(), "
                                "updated_at timestamptz DEFAULT now())"))
    config = SimpleNamespace(leaders_chat_id=-700, general_chat_id=-701)
    cycle = SimpleNamespace(id=81, announcement_message_id=None, week_number=4,
                            submitted_count=1, eligible_count=5)
    bot = SimpleNamespace(get_me=AsyncMock(return_value=SimpleNamespace(username=None)))
    send = AsyncMock(return_value=SimpleNamespace(status="sent", message_id=88))
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        async def announce():
            return await pulse._send_cycle_announcement(db, bot, config, cycle, datetime.now(timezone.utc))

        with patch.object(pulse, "safe_send_once", send):
            assert not await announce()
            route = AppSetting(key="leaders_forum:-700:pulse", value={"thread_id":42})
            other = AppSetting(key="leaders_forum:-700:tasks", value={"thread_id":42})
            db.add_all([route, other])
            await db.commit()
            assert not await announce()
            send.assert_not_awaited()
            other.value = {"thread_id":43}
            await db.commit()
            await announce()
            assert cycle.announcement_message_id == 88
            await announce()
            send.assert_awaited_once()
            assert send.await_args.kwargs["message_thread_id"] == 42
    print("Pulse: missing + conflicting route blocked, repaired route sent exactly once to fake transport")


async def check_inbox(engine):
    key = Fernet.generate_key()
    seen = Counter()

    async def dispatch(payload):
        seen[payload["update_id"]] += 1
        if payload["update_id"] == 17:
            raise TimeoutError("synthetic timeout")

    def new():
        return WebhookInbox(engine, 999, key, dispatch)

    writers = [new() for _ in range(4)]
    await asyncio.gather(*(q.prepare() for q in writers))
    payloads = [{"update_id": n, "message": {"text": "synthetic"}} for n in range(1, 101)]
    await asyncio.gather(*(q.put(p) for q in writers for p in payloads))
    await engine.dispose()
    readers = [new() for _ in range(4)]
    await asyncio.gather(*(q.prepare() for q in readers))

    async def drain(queue):
        while await queue.process_one():
            pass

    await asyncio.wait_for(asyncio.gather(*(drain(q) for q in readers)), 60)
    await readers[0].put(payloads[16])
    assert not await new().process_one()
    assert seen == Counter(range(1, 101))
    async with engine.connect() as conn:
        rows = (await conn.execute(select(inbox.c.status, inbox.c.payload))).all()
        assert Counter(r.status for r in rows) == {"done":99, "uncertain":1}
        assert all(r.payload is None for r in rows)
    print("Inbox: 4 concurrent starts, 400 receipts, 100 dispatches, 1 unknown outcome not replayed")


async def inbox_burst(engine, n):
    # One queued update per synthetic participant. No actual Telegram requests.
    seen = set()

    async def dispatch(payload):
        uid = payload["update_id"]
        assert uid not in seen
        seen.add(uid)

    queue = WebhookInbox(engine, 10000+n, Fernet.generate_key(), dispatch)
    await queue.prepare()
    start = time.perf_counter()
    for base in range(0, n, 20):
        await asyncio.gather(*(queue.put({"update_id": i, "message":{"text":"/start","from":{"id":i}}})
                               for i in range(base+1, base+21)))
    inserted = time.perf_counter()
    while await queue.process_one():
        pass
    end = time.perf_counter()
    assert seen == set(range(1, n+1)), (n,len(seen))
    async with engine.connect() as conn:
        done = await conn.scalar(text("SELECT count(*) FROM era_webhook_inbox "
                                      "WHERE bot_id=:bid AND status='done' AND payload IS NULL"),
                                 {"bid":10000+n})
        assert done == n
    print(f"ERA27 burst n={n} insert_s={inserted-start:.3f} drain_s={end-inserted:.3f} "
          f"dispatch_per_s={n/(end-inserted):.1f}", flush=True)


async def load(engine, n):
    now = datetime.now(timezone.utc)
    async with engine.begin() as conn:
        for name in ("users","task_submissions","tasks"):
            await conn.execute(text(f"TRUNCATE {name}"))
        await conn.execute(text("INSERT INTO users SELECT i,'approved',false,false FROM generate_series(1,CAST(:n AS integer)) i"), {"n":n})
        await conn.execute(text("INSERT INTO tasks SELECT CAST(:now AS timestamptz) - interval '1 hour', CASE WHEN i%20=0 THEN 'review' "
                                "WHEN i%10=1 THEN 'new' ELSE 'completed' END FROM generate_series(1,CAST(:n AS integer)) i"),
                           {"now":now, "n":n})
        await conn.execute(text("INSERT INTO task_submissions SELECT i, CAST(:now AS timestamptz) - "
                                "((CASE WHEN i%2=0 THEN 1 WHEN i%4=1 THEN 35 ELSE 70 END) + j)*interval '1 day' "
                                "FROM generate_series(1,CAST(:n AS integer)) i CROSS JOIN generate_series(1,5) j"), {"now":now,"n":n})
        for name in ("users","task_submissions","tasks"):
            await conn.execute(text(f"ANALYZE {name}"))
    samples = []
    barrier = asyncio.Barrier(4)

    async def read():
        async with engine.connect() as conn:
            await barrier.wait()
            for _ in range(25):
                start = time.perf_counter()
                row = (await conn.execute(text(dashboard_sql()), {
                    "now":now, "recent":now-timedelta(days=30), "prior":now-timedelta(days=60)})).one()
                samples.append(1000*(time.perf_counter()-start))
                assert tuple(row) == (n,n//2,n//4,n//10,n//20), tuple(row)

    await asyncio.wait_for(asyncio.gather(*(read() for _ in range(4))), 90)
    print(f"ERA27 PG users={n} queries={len(samples)} median_ms={statistics.median(samples):.2f} "
          f"p95_ms={sorted(samples)[94]:.2f} max_ms={max(samples):.2f}")


def isolated_url():
    if not __debug__:
        raise RuntimeError("Tests require assertions enabled")
    url = make_url(os.environ["DATABASE_URL"])
    if (os.getenv("GITHUB_ACTIONS") != "true" or url.host != "127.0.0.1" or url.database != "era_test"
            or url.username != "era_test" or url.port != 5432 or url.query or url.drivername != "postgresql+asyncpg"):
        raise RuntimeError("Only the isolated CI PostgreSQL service is allowed")
    return url


def simulated_crash(schema, key):
    """Child process only. Die after the claim commits, before acknowledging dispatch."""
    async def child():
        engine = create_async_engine(isolated_url(), connect_args={"server_settings":{"search_path":schema}})

        async def exit_during_send(payload):
            if payload["update_id"] == 201:
                os._exit(71)

        await WebhookInbox(engine, 1001, key, exit_during_send).process_one()
    asyncio.run(child())


async def check_crash(engine, schema):
    import multiprocessing
    key = Fernet.generate_key()
    dispatch = AsyncMock()
    queue = WebhookInbox(engine, 1001, key, dispatch)
    await queue.prepare()
    for update_id in (201, 202):
        await queue.put({"update_id":update_id})
    child = multiprocessing.get_context("spawn").Process(target=simulated_crash, args=(schema, key))
    child.start()
    try:
        await asyncio.to_thread(child.join, 30)
        assert child.exitcode == 71, child.exitcode
    finally:
        if child.is_alive():
            child.terminate()
            child.join(5)
        child.close()
    recovered = WebhookInbox(engine, 1001, key, dispatch, clock=lambda:time.time()+1900)
    await recovered.prepare()
    assert await recovered.process_one()
    assert not await recovered.process_one()
    dispatch.assert_awaited_once_with({"update_id":202})
    async with engine.connect() as conn:
        states = (await conn.execute(select(inbox.c.update_id, inbox.c.status).where(inbox.c.bot_id==1001))).all()
        assert dict(states) == {201:"uncertain", 202:"done"}, states
    print("ERA27 crash: interrupted receipt isolated; pending sibling delivered exactly once")


async def verify():
    url = isolated_url()
    schema = "era27_" + uuid.uuid4().hex
    engine = create_async_engine(url, connect_args={"server_settings":{"search_path":schema}})
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
            assert await conn.scalar(text("SELECT current_schema()")) == schema
            await conn.execute(text("CREATE TABLE users(id integer PRIMARY KEY,application_status text,is_archived bool,is_blocked bool)"))
            await conn.execute(text("CREATE TABLE tasks(deadline timestamptz,status text)"))
            await conn.execute(text("CREATE TABLE task_submissions(user_id int,created_at timestamptz)"))
            await conn.execute(text("CREATE INDEX task_by_user ON task_submissions(user_id)"))
        await check_inbox(engine)
        await check_crash(engine, schema)
        await check_pulse(engine)
        for n in (500,1000,5000,10000):
            await load(engine,n)
            await inbox_burst(engine,n)
    finally:
        await engine.dispose()
    # The private schema lives only in the disposable GitHub service container.
