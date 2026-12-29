"""Deterministic schedules. The client never sees the injected failure label."""

import multiprocessing
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import queue
from .audit import Observation

SCENARIOS = ("clean", "before", "after", "late", "expired", "opaque", "drift", "late-expiry")
POLICIES = ("stop", "retry", "lookup", "keyed", "guarded")
OP, TARGET, KEY = "job-7", "build-A", "request-7"
CRASH = 73


def _crash() -> None:
    # Deliberately skip Python cleanup in the isolated worker process.
    os._exit(CRASH)


def _worker(db: Path, before: bool) -> None:
    queue.enqueue(db, OP, TARGET, KEY, before_commit=_crash if before else None)
    _crash()


def interrupted_request(db: Path, before: bool) -> None:
    """Exercise SQLite recovery across an actual worker process boundary."""
    worker = multiprocessing.get_context("spawn").Process(target=_worker, args=(db, before))
    worker.start()
    try:
        worker.join(15)
        if worker.is_alive():
            worker.kill()
            worker.join()
            raise TimeoutError("worker did not reach its fault point")
        if worker.exitcode != CRASH:
            raise RuntimeError(f"unexpected worker exit {worker.exitcode}")
    finally:
        worker.close()


@dataclass
class Client:
    db: Path
    events: list
    within_window: bool
    readable: bool
    attempts: int = 1
    reads: int = 0

    def retry(self, key: str) -> str:
        self.attempts += 1
        receipt = queue.enqueue(self.db, OP, TARGET, key)
        kind = "same key" if key == KEY else "new key"
        self.events.append(f"Client retries with the {kind} and receives {receipt}.")
        return receipt

    def recover(self, policy: str) -> Optional[str]:
        if policy == "stop":
            self.events.append("Client stops without a receipt.")
            return None
        if policy == "retry":
            return self.retry("request-8")
        if policy == "keyed" or (policy == "guarded" and self.within_window):
            return self.retry(KEY)
        if policy not in ("lookup", "guarded"):
            raise ValueError("unknown policy")
        self.reads += 1
        if not self.readable:
            self.events.append("Status unavailable. Client leaves the result unresolved.")
            return None
        found = queue.lookup(self.db, OP, TARGET)
        if found:
            self.events.append(f"Client reads receipt {found} from the build queue.")
            return found
        self.events.append("Status check finds no build at this instant.")
        if policy == "guarded":
            self.events.append("Key protection has expired. Client declines to retry.")
            return None
        return self.retry("request-8")


def run(scenario: str, policy: str, identity: str = "key") -> dict:
    if scenario not in SCENARIOS or policy not in POLICIES:
        raise ValueError("unknown scenario or policy")
    with tempfile.TemporaryDirectory() as directory:
        db = Path(directory) / "queue.sqlite"
        queue.initialize(db, identity=identity)
        events = ["Agent requests one build of build-A."]
        delayed = scenario in ("late", "late-expiry")
        believes_expired = scenario in ("expired", "opaque")
        client = Client(db, events, within_window=not believes_expired,
                        readable=scenario != "opaque")

        if scenario == "clean":
            receipt = queue.enqueue(db, OP, TARGET, KEY)
            events.append(f"Service commits the build. Client receives {receipt}.")
        else:
            if scenario in ("before", "after"):
                interrupted_request(db, before=scenario == "before")
                events.append(f"Worker exits {scenario} commit. No reply arrives.")
            elif delayed:
                events.append("Original request is delayed. Client times out.")
            else:
                queue.enqueue(db, OP, TARGET, KEY)
                queue.expire(db, KEY)
                events.append("Build committed, reply lost. The replay key expires.")
                if scenario == "drift":
                    events.append("Client still believes the key is valid.")
            receipt = client.recover(policy)
            if delayed:
                if scenario == "late-expiry":
                    queue.expire(db, KEY)
                    events.append("The replay window for the original key closes.")
                original = queue.enqueue(db, OP, TARGET, KEY)
                events.append(f"Original request finally reaches the service and resolves to {original}.")

        # A fresh connection observes the final effects once all calls have settled.
        effects = queue.snapshot(db, OP)
        observation = Observation(OP, TARGET, effects, receipt)
        return dict(scenario=scenario, policy=policy, identity=identity,
                    attempts=client.attempts,
                    reads=client.reads, confirmed=receipt, effects=[r for r, _ in effects],
                    verdict=observation.verdict(), events=events)
