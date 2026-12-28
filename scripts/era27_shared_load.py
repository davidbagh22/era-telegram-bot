"""Four concurrent readers on one temporary SQLite database. No network, users or app credentials."""
import sqlite3
import statistics
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from app.services.era27_control import dashboard_sql
from scripts.era27_load import database


def measure_shared(n):
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "synthetic.sqlite"
        source = database(n)
        copy = sqlite3.connect(path)
        source.backup(copy)
        source.close()
        if copy.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Broken snapshot")
        copy.close()
        barrier = Barrier(4, timeout=30)

        def read(_):
            db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
            try:
                timings = []
                barrier.wait()
                start = time.perf_counter()
                for _ in range(25):
                    tick = time.perf_counter()
                    result = db.execute(dashboard_sql(), {"now":100, "recent":70, "prior":40}).fetchone()
                    timings.append((time.perf_counter()-tick)*1000)
                    if result != (n,n//2,n//4,n//10,n//20):
                        raise AssertionError(result)
                return start, time.perf_counter(), timings
            finally:
                db.close()

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(read, range(4)))
        samples = sorted(t for _,_,times in results for t in times)
        elapsed = max(end for _,end,_ in results) - min(start for start,_,_ in results)
        return [n, len(samples), *[round(t,2) for t in (
            statistics.median(samples),samples[94],samples[-1],len(samples)/elapsed)]]


if __name__ == "__main__":
    print("members queries median_ms p95_ms max_ms queries_per_second")
    for size in (500, 1000, 5000, 10000):
        print(*measure_shared(size))
