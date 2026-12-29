# lost-ack

**An agent gets one receipt. The build queue gets two jobs.** Which one do you trust?

`lost-ack` is a Python lab for testing how a tool caller recovers when a reply goes missing. It also checks JSONL exports from other queues. Everything runs locally with SQLite and the Python standard library.

## Reproduce a duplicate

From the repository root, with Python 3.9 or newer and SQLite support, run

```sh
python3 -m lost_ack demo --scenario late
```

```text
SCENARIO  POLICY    CALLS  READS  ACK   BUILDS  VERDICT
late      stop      1      0      -     1       unconfirmed
late      retry     2      0      r1    2       duplicate
late      lookup    2      1      r1    2       duplicate
late      keyed     2      0      r1    1       ok
late      guarded   2      0      r1    1       ok
```

The first request is still in flight. A status check correctly returns an empty queue. The retry creates `r1`, then the original request arrives and creates `r2`. A successful lookup tells you what exists **now**. It cannot cancel an earlier request.

[Follow the failing schedule](tests/test_experiment.py) · [Read the client](lost_ack/experiment.py) · [Inspect the transaction](lost_ack/queue.py)

## Where the fix breaks

Reusing a key works while the service remembers it. What if the service forgets sooner than the client expects?

![In the early eviction case, Guarded confirms r2 while both r1 and r2 exist.](docs/early-eviction.png)

[Compare the same queue with a different client assumption](docs/decision.md). The experiment includes seven deliberately chosen schedules and five policies. The cell counts describe these cases only.

```sh
python3 -m lost_ack demo --scenario drift --policy guarded --trace
python3 -m lost_ack demo --json
python3 -m lost_ack.replay > replay.html
python3 -m unittest -v
```

Open the generated `replay.html` locally. Select any cell to compare client receipts, durable rows and event order. The browser reads the embedded results offline.

## Check your own export

```sh
python3 -m lost_ack audit examples/clean.jsonl
python3 -m lost_ack audit examples/incident.jsonl
```

The second command intentionally exits with status **1**. It finds a duplicate and a confirmation with no corresponding effect. The first row observes one receipt twice and passes. See the [input contract and exit codes](docs/audit.md).

## Scope and provenance

The measured effect is a row in a build queue. No builds run. Two schedules terminate an actual child process around a SQLite commit. The other schedules control the order of calls and key eviction. There is no language model in the loop.

The account owner requested an AI-assisted portfolio. OpenAI Codex proposed this experiment, implemented the first version and ran the checks. A separate Codex review identified the early-eviction assumption. [The decision record](docs/decision.md) documents the resulting change and what remains unproven.
