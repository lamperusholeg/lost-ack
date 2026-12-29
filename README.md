# lost-ack

An agent asks for one build and gets one receipt. The queue contains two jobs.

This Python experiment reproduces the failure with SQLite. Change the database constraint while keeping the caller and the delivery order fixed. The same receipt now corresponds to a single job.

[Open the offline demo](https://github.com/lamperusholeg/lost-ack/releases/latest) · [Inspect the regression test](tests/test_identity.py) · [Check a queue export](docs/audit.md)

## Reproduce a duplicate

From the repository root, run this with Python 3.9+ and SQLite 3.24+.

```sh
python3 -m lost_ack demo --scenario late-expiry --policy guarded --identity both
```

```text
IDENTITY   SCENARIO     POLICY    CALLS  READS  ACK   BUILDS  VERDICT
key        late-expiry  guarded   2      0      r1    2       duplicate
operation  late-expiry  guarded   2      0      r1    1       ok
```

1. The original request stalls. The client times out.
2. A retry arrives first. The service records the build and returns `r1`.
3. The service drops its replay key.
4. The original request arrives. A key-only queue accepts another build. The second queue finds the existing operation and returns `r1`.

Even a caller that retries **inside** the promised window cannot bound how late the first request arrives. Add `--trace` to see which request produced each receipt.

## What changed

The [queue](lost_ack/queue.py) can enforce a unique operation ID on the retained build row. It checks the target before returning a previous receipt. A caller trying to reuse an operation for a different build gets an error. A new request key for an existing operation is recorded in the same transaction.

| Outcome across the same 40 cases | Temporary key | Retained operation |
| --- | ---: | ---: |
| One build with a matching receipt | 17 | 31 |
| More than one build | 14 | 0 |
| One build without client confirmation | 8 | 8 |
| No build | 1 | 1 |

These are eight hand-picked schedules times five client policies. They are not estimates of production failure rates. Keeping a job unique does not guarantee delivery, confirmation or execution. Each operation ID must remain unique for as long as old requests might arrive. [Design trade-offs and limits](docs/decision.md)

## Repeat the experiment

```sh
python3 -m unittest -v
python3 -m lost_ack demo --identity both --json
python3 -m lost_ack.replay > replay.html
```

Open the generated file locally. Choose a cell, compare both queues, then switch the event log to the other run. No dependencies outside the standard library, network requests or model calls are required. The CLI defaults to the original key-only behaviour.

## Check your own export

```sh
python3 -m lost_ack audit examples/clean.jsonl
python3 -m lost_ack audit examples/incident.jsonl
```

The second command exits with status **1** by design. The first line observes one receipt twice. The second has two distinct builds. The third contains a confirmation without a build. See the [input contract](docs/audit.md) before interpreting missing rows.

## Scope and provenance

The measured effect is a committed queue row. No builds run. Two schedules terminate an actual worker process on opposite sides of a SQLite commit. The remaining schedules control the order of local calls. The inputs are synthetic.

Codex wrote the initial implementation and tests. A separate Codex review found the late-arrival counterexample. Both queue designs are kept here so the result can be checked without trusting a generated report. The [regression tests](tests/test_identity.py) let you check that result independently.
