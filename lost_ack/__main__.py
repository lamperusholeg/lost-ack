"""Run a failure schedule or check an independent JSONL export."""

import argparse
import json
import sys

from .audit import InvalidTrace, audit
from .experiment import POLICIES, SCENARIOS, run
from .queue import IDENTITIES


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m lost_ack", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="exercise one or more schedules")
    demo.add_argument("--scenario", choices=SCENARIOS)
    demo.add_argument("--policy", choices=POLICIES)
    demo.add_argument("--identity", choices=(*IDENTITIES, "both"), default="key",
                      help="deduplicate by temporary key or retained operation ID")
    demo.add_argument("--json", action="store_true")
    demo.add_argument("--trace", action="store_true", help="print the sequence of events")
    check = commands.add_parser("audit", help="check a settled JSONL export")
    check.add_argument("file", help="UTF-8 JSONL file or - for stdin")
    args = parser.parse_args(argv)

    if args.command == "audit":
        try:
            if args.file == "-":
                findings = audit(sys.stdin)
            else:
                with open(args.file, encoding="utf-8") as source:
                    findings = audit(source)
        except InvalidTrace as exc:
            parser.error(str(exc))
        except (OSError, UnicodeError):
            parser.error("cannot read the export as UTF-8")
        print(json.dumps(findings, indent=2))
        return int(any(item["verdict"] != "ok" for item in findings))

    if args.json and args.trace:
        parser.error("--json already includes the trace")
    scenarios = [args.scenario] if args.scenario else SCENARIOS
    policies = [args.policy] if args.policy else POLICIES
    compare = args.identity == "both"
    identities = IDENTITIES if compare else (args.identity,)
    rows = [run(s, p, i) for s in scenarios for p in policies for i in identities]
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        width = max(10, max(map(len, scenarios)) + 2)
        prefix = "IDENTITY   " if compare else ""
        print(f"{prefix}{'SCENARIO':<{width}}POLICY    CALLS  READS  ACK   BUILDS  VERDICT")
        for row in rows:
            label = f"{row['identity']:<11}" if compare else ""
            print(f"{label}{row['scenario']:<{width}}{row['policy']:<10}{row['attempts']:<7}"
                  f"{row['reads']:<7}{row['confirmed'] or '-':<6}"
                  f"{len(row['effects']):<8}{row['verdict']}")
            if args.trace:
                for step, event in enumerate(row["events"], 1):
                    print(f"  {step}. {event}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
