"""Compare collection scheduling and the Austrian circuit breaker without live sources or mail.

Run the same file with PYTHONPATH set to each checkout. The delay of the two source lanes is
scripted, and the outage uses a simulated clock. Neither scenario estimates production runtime.
"""

import argparse
import io
import json
import statistics
import time
from contextlib import closing
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.monitor import http, measurement
from scripts.monitor.model import Batch, Evidence
from scripts.monitor.sources import parlament_at as at
from scripts.monitor.store import Store
from scripts.monitor.targets import SQLiteTarget, Study


class TenCases(SQLiteTarget):
    def studies(self):
        return {f"2099/{n:04d}(COD)": Study(None, [], []) for n in range(1, 11)}


def adapter(source, wait):
    def read(batch, client, case):
        time.sleep(wait)
        evidence = Evidence(source, "https://example.invalid/synthetic", case, "Synthetic replay")
        batch.add("case", case, evidence, title=case)
        batch.check(source, evidence.url, "parsed", case=case, query="identity")
    return read


def collect_once():
    with TemporaryDirectory() as work, patch.multiple(
        measurement.tracker, timeline=adapter("tracker", 0.02)
    ), patch.multiple(measurement.cellar, collect=adapter("cellar", 0.04)), patch.object(
        measurement.rss, "observe", side_effect=ValueError("Synthetic feed omitted")
    ), patch.object(measurement.ft_oda, "enabled", return_value=False):
        store = Store(Path(work) / "collection.sqlite")
        with closing(store.db):
            started = time.monotonic()
            summary = measurement.collect(store, Path(work) / "report", 0, target=TenCases())
            elapsed = time.monotonic() - started
            observations = [(r["case"], r["source"]) for r in summary["sources"]
                            if r["source"] in ("tracker", "cellar")]
    expected = [(case, source) for case in TenCases().studies() for source in ("tracker", "cellar")]
    assert observations == expected
    assert len(summary["cases"]) == 10
    return elapsed


class SimulatedHTTP:
    def __init__(self):
        self.now = 100.0
        self.attempts = 0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def open(self, request, timeout):
        if request.full_url == at.ROBOTS:
            robots = io.BytesIO(b"User-agent: *\nDisallow:\n")
            robots.url = at.ROBOTS
            robots.status = 200
            robots.headers = Message()
            robots.headers["Content-Type"] = "text/plain"
            return robots
        self.attempts += 1
        self.sleep(timeout)
        raise TimeoutError("Synthetic network timeout")


def outage():
    batch = Batch()
    clock = SimulatedHTTP()
    started = clock.now
    with patch.object(http, "time", clock), patch.object(http, "build_opener", return_value=clock):
        transport = at.Transport(batch, at.AtSettings(mode="live", interval=4.0))
        for n in range(at.NETWORK_FAILURE_LIMIT):
            try:
                transport.search("WFP_030", {**at.BASE_QUERY, "JAMO": [str(2020 + n)]})
            except http.SourceError:
                continue
    assert transport.stopped
    assert transport.requests == at.NETWORK_FAILURE_LIMIT
    return {"seconds": clock.now - started, "attempts": clock.attempts, "queue_units": transport.requests}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()
    samples = [round(collect_once(), 4) for _ in range(args.runs)]
    print(json.dumps({"collection_seconds": samples, "median_collection_seconds": statistics.median(samples),
                      "simulated_at_outage": outage()}, indent=2))
