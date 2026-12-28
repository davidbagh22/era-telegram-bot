"""Synthetic SQLite benchmark for the chairman's aggregate, never opens a network connection."""
import sqlite3
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from app.services.era27_control import dashboard_sql


def database(n):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE users(id INTEGER PRIMARY KEY, application_status TEXT, is_archived BOOL, is_blocked BOOL);
        CREATE TABLE tasks(id INTEGER PRIMARY KEY, deadline INTEGER, status TEXT);
        CREATE TABLE task_submissions(user_id INTEGER, created_at INTEGER);
        CREATE INDEX by_user ON task_submissions(user_id);
    """)
    db.executemany("INSERT INTO users VALUES (?,'approved',false,false)", ((i,) for i in range(n)))
    db.executemany("INSERT INTO tasks VALUES (?,80,?)", (
        (i, "review" if i%20 == 0 else "new" if i%10 == 1 else "completed") for i in range(n)))
    db.executemany("INSERT INTO task_submissions VALUES (?,?)", (
        (i, (95,50,20,90)[i%4]-j) for i in range(n) for j in range(5)))
    db.commit()
    return db


def measure(n):
    db = database(n)
    times = []
    try:
        for _ in range(25):
            start = time.perf_counter()
            row = db.execute(dashboard_sql(), {"now":100,"recent":70,"prior":40}).fetchone()
            times.append((time.perf_counter()-start)*1000)
            if row != (n,n//2,n//4,n//10,n//20):
                raise AssertionError(row)
        return times
    finally:
        db.close()


if __name__ == "__main__":
    for size in (500,1000,5000,10000):
        with ThreadPoolExecutor(max_workers=4) as pool:
            samples = sorted(t for batch in pool.map(measure, [size]*4) for t in batch)
        print(size, len(samples), "median_ms", round(statistics.median(samples),2),
              "p95_ms", round(samples[94],2), "max_ms", round(samples[-1],2))
