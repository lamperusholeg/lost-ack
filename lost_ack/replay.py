"""Write a self-contained HTML replay of a fresh experiment to stdout."""

import json
from pathlib import Path

from .experiment import POLICIES, SCENARIOS, run
from .queue import IDENTITIES


def render(rows):
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    if template.count("__RESULTS__") != 1:
        raise ValueError("expected exactly one replay data slot")
    data = json.dumps(rows, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("__RESULTS__", data)


if __name__ == "__main__":
    print(render([run(s, p, i) for s in SCENARIOS for p in POLICIES for i in IDENTITIES]))
