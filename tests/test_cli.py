import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from lost_ack.__main__ import main


class CommandTests(unittest.TestCase):
    def invoke(self, *args, data=""):
        out, err = io.StringIO(), io.StringIO()
        with patch("sys.stdin", io.StringIO(data)), redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(list(args))
            except SystemExit as exit_request:
                status = exit_request.code
        return status, out.getvalue(), err.getvalue()

    def test_json_output(self):
        code, out, err = self.invoke("demo", "--scenario", "late", "--policy", "lookup", "--json")
        self.assertEqual((code, err), (0, ""))
        result, = json.loads(out)
        self.assertEqual(result["verdict"], "duplicate")
        self.assertEqual(result["effects"], ["r1", "r2"])

    def test_exit_status_for_findings(self):
        code, out, err = self.invoke("audit", "examples/incident.jsonl")
        self.assertEqual((code, err), (1, ""))
        self.assertEqual([r["verdict"] for r in json.loads(out)],
                         ["ok", "duplicate", "false-confirmation"])

    def test_clean_stdin_and_partial_batch(self):
        good = '{"operation":"a","expected":"x","effects":[["r","x"]],"confirmed":"r"}'
        code, out, err = self.invoke("audit", "-", data=good)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), [{"line": 1, "verdict": "ok"}])
        code, out, err = self.invoke("audit", "-", data=good + "\ninvalid-row")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("line 2", err)
        self.assertNotIn("invalid-row", err)

    def test_bad_flags(self):
        for args in [("demo", "--trace", "--json"), ("demo", "--scenario", "unknown")]:
            self.assertEqual(self.invoke(*args)[0], 2)
