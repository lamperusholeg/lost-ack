import json
import unittest

from lost_ack.audit import InvalidTrace, audit


def row(**changes):
    data = dict(operation="op", expected="A", effects=[["r1", "A"]], confirmed="r1")
    return json.dumps({**data, **changes})


class AuditTests(unittest.TestCase):
    def test_two_observations_are_not_two_effects(self):
        same = [["r1", "A"], ["r1", "A"]]
        distinct = [["r1", "A"], ["r2", "A"]]
        self.assertEqual(audit([row(effects=same)])[0]["verdict"], "ok")
        self.assertEqual(audit([row(effects=distinct)])[0]["verdict"], "duplicate")

    def test_outcome_is_independent_of_success_claim(self):
        cases = [
            (dict(effects=[]), "false-confirmation"),
            (dict(effects=[], confirmed=None), "missing"),
            (dict(confirmed=None), "unconfirmed"),
            (dict(confirmed="r2"), "wrong-receipt"),
            (dict(expected="B"), "wrong-target"),
        ]
        for changes, verdict in cases:
            with self.subTest(verdict=verdict):
                self.assertEqual(audit([row(**changes)]), [{"line": 1, "verdict": verdict}])

    def test_invalid_batches_fail_closed(self):
        malformed = [
            [], [""], ["{}"], [row(), row()], [row(), row(operation="different")],
            [row(effects=[["r1", "A"], ["r1", "B"]])],
            [row(expected=0)], [row(extra=True)], [row(confirmed=" ")],
            [row(effects={})], [row(effects=["xx"])], [row(effects=[[1, "A"]])],
            [row()[:-1] + ', "operation": "other"}'],
        ]
        for batch in malformed:
            with self.subTest(batch=batch), self.assertRaises(InvalidTrace):
                audit(batch)

    def test_error_has_line_number_without_contents(self):
        with self.assertRaisesRegex(InvalidTrace, "^line 2: invalid JSON$"):
            audit([row(), "untrusted text"])
