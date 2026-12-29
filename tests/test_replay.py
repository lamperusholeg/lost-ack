import json
import unittest

from lost_ack.replay import render


class ReplayTests(unittest.TestCase):
    def test_embedded_data_round_trip(self):
        rows = [{"events": ["</script> & <example>"]}]
        html = render(rows)
        opening = '<script id="results" type="application/json">'
        data = html.split(opening)[1].split("</script>")[0]
        self.assertEqual(json.loads(data), rows)
        self.assertNotIn("<", data)
        self.assertNotIn("__RESULTS__", html)
