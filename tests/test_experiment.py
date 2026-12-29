import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from lost_ack import queue
from lost_ack.experiment import Client, KEY, OP, POLICIES, SCENARIOS, TARGET, run


class PolicyTests(unittest.TestCase):
    def test_all_schedules(self):
        # Expected (settled build count, client receipt) in policy order.
        ok, dup, unknown, lost = (1, "r1"), (2, "r2"), (1, None), (0, None)
        expected = {
            "clean":   [ok, ok, ok, ok, ok],
            "before":  [lost, ok, ok, ok, ok],
            "after":   [unknown, dup, ok, ok, ok],
            "late":    [unknown, (2, "r1"), (2, "r1"), ok, ok],
            "expired": [unknown, dup, ok, dup, ok],
            "opaque":  [unknown, dup, unknown, dup, unknown],
            "drift":   [unknown, dup, ok, dup, dup],
            "late-expiry": [unknown] + [(2, "r1")] * 4,
        }
        self.assertEqual(tuple(expected), SCENARIOS)
        self.assertEqual(POLICIES, ("stop", "retry", "lookup", "keyed", "guarded"))
        for scenario, cases in expected.items():
            for policy, pair in zip(POLICIES, cases):
                with self.subTest(scenario=scenario, policy=policy):
                    row = run(scenario, policy)
                    self.assertEqual((len(row["effects"]), row["confirmed"]), pair)
                    verdict = {ok: "ok", lost: "missing", unknown: "unconfirmed"}
                    self.assertEqual(row["verdict"], verdict.get(pair, "duplicate"))

    def test_negative_read_is_not_a_fence(self):
        result = run("late", "lookup")
        self.assertEqual(result["reads"], 1)
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(result["confirmed"], "r1")
        self.assertEqual(result["effects"], ["r1", "r2"])
        self.assertEqual(result["verdict"], "duplicate")

    def test_early_eviction_breaks_the_clients_assumption(self):
        known = run("expired", "guarded")
        mistaken = run("drift", "guarded")
        self.assertEqual((known["reads"], known["effects"]), (1, ["r1"]))
        self.assertEqual((mistaken["reads"], mistaken["effects"]), (0, ["r1", "r2"]))
        self.assertEqual(mistaken["confirmed"], "r2")
        self.assertEqual(mistaken["verdict"], "duplicate")

    def test_guarded_does_not_invent_a_receipt(self):
        result = run("opaque", "guarded")
        self.assertEqual((result["attempts"], result["reads"]), (1, 1))
        self.assertIsNone(result["confirmed"])
        self.assertEqual(result["effects"], ["r1"])


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "queue.sqlite"
        queue.initialize(self.db)

    def test_concurrent_first_writers_share_one_receipt(self):
        barrier = Barrier(6)

        def submit(_):
            barrier.wait(timeout=5)
            return queue.enqueue(self.db, OP, TARGET, KEY)

        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(list(pool.map(submit, range(6))), ["r1"] * 6)
        self.assertEqual(queue.snapshot(self.db, OP), (("r1", TARGET),))

    def test_rejects_changed_target_or_operation_for_same_key(self):
        queue.enqueue(self.db, OP, TARGET, KEY)
        for op, target in [(OP, "other"), ("another", TARGET)]:
            with self.assertRaises(ValueError):
                queue.enqueue(self.db, op, target, KEY)
        self.assertEqual(queue.snapshot(self.db, OP), (("r1", TARGET),))
        self.assertEqual(queue.snapshot(self.db, "another"), ())

    def test_readback_rejects_conflicting_history(self):
        queue.enqueue(self.db, OP, TARGET, KEY)
        with self.assertRaises(ValueError):
            queue.lookup(self.db, OP, "other")
        queue.enqueue(self.db, OP, TARGET, "second")
        with self.assertRaises(ValueError):
            queue.lookup(self.db, OP, TARGET)

    def test_expired_key_and_empty_history_stop_the_retry(self):
        client = Client(self.db, [], within_window=False, readable=True)
        self.assertIsNone(client.recover("guarded"))
        self.assertEqual((client.attempts, client.reads), (1, 1))
        self.assertEqual(queue.snapshot(self.db, OP), ())
