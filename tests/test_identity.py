"""A request key can expire while its build is still in the queue."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from lost_ack import queue
from lost_ack.experiment import KEY, OP, TARGET, run


class OperationIdentityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "queue.sqlite"
        queue.initialize(self.db, identity="operation")

    def test_expiry_preserves_both_receipt_and_target(self):
        first = queue.enqueue(self.db, OP, TARGET, KEY)
        queue.expire(self.db, KEY)
        with self.assertRaises(ValueError):
            queue.enqueue(self.db, OP, "different", "fresh")
        self.assertEqual(queue.enqueue(self.db, OP, TARGET, "fresh"), first)
        self.assertEqual(queue.lookup(self.db, OP, TARGET), first)

    def test_concurrent_keys_are_all_bound_to_one_build(self):
        keys = ["first", "second", "third"]
        start = Barrier(len(keys))

        def submit(key):
            start.wait(timeout=5)
            return queue.enqueue(self.db, OP, TARGET, key)

        with ThreadPoolExecutor(max_workers=len(keys)) as pool:
            receipts = list(pool.map(submit, keys))
        self.assertEqual(receipts, ["r1"] * len(keys))
        self.assertEqual(queue.snapshot(self.db, OP), (("r1", TARGET),))
        for key in keys:
            with self.subTest(key=key), self.assertRaises(ValueError):
                queue.enqueue(self.db, "another", TARGET, key)
        self.assertEqual(queue.snapshot(self.db, "another"), ())

    def test_failed_key_binding_leaves_the_original_build_intact(self):
        def abort():
            raise RuntimeError("interrupted")

        first = queue.enqueue(self.db, OP, TARGET, KEY)
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            queue.enqueue(self.db, OP, TARGET, "fresh", before_commit=abort)
        # The failed request cannot reserve the key or merge distinct operations.
        second = queue.enqueue(self.db, "another", TARGET, "fresh")
        self.assertNotEqual(first, second)
        self.assertEqual(queue.lookup(self.db, OP, TARGET), first)
        self.assertEqual(queue.lookup(self.db, "another", TARGET), second)


class LateExpiryTests(unittest.TestCase):
    def test_same_client_receipt_different_settled_effects(self):
        by_key = run("late-expiry", "guarded")
        by_op = run("late-expiry", "guarded", identity="operation")
        self.assertEqual((by_key["identity"], by_op["identity"]), ("key", "operation"))
        for result in (by_key, by_op):
            self.assertEqual((result["attempts"], result["reads"]), (2, 0))
            self.assertEqual(result["confirmed"], "r1")
        self.assertEqual(by_key["effects"], ["r1", "r2"])
        self.assertEqual(by_key["verdict"], "duplicate")
        self.assertEqual(by_op["effects"], ["r1"])
        self.assertEqual(by_op["verdict"], "ok")
