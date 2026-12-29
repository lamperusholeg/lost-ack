# What must outlive a retry?

A request key describes a particular delivery. An operation ID describes the job that the caller intended to queue. Both can prevent duplicates, but only for as long as the queue keeps the corresponding record.

The question here is whether the job itself can serve as that record.

## Two different expiry failures

The first version varied the client's estimate of a key's lifetime. In both of these cases, the queue has one build, its response was lost, and its request key is gone.

| Command suffix for `python3 -m lost_ack demo --policy guarded` | What the client knows | Key-only result |
| --- | --- | --- |
| `--scenario expired` | It knows the key is gone and finds the original receipt | [One build](expired-key.png) |
| `--scenario drift` | It still expects protection and resends | [Two builds](early-eviction.png) |

Those screenshots show the original viewer. The more interesting counterexample needs no clock error. A retry can return a valid receipt and the key can expire **afterwards**, before the original request is delivered.

```sh
python3 -m lost_ack demo --scenario late-expiry --policy guarded --identity both --trace
```

In this pair of runs, both clients make two calls, receive `r1` and stop. An evaluator looking only at the client transcript would score both as successful. The [evaluator](../lost_ack/audit.py) counts distinct receipts from a separate connection after all deliveries settle.

## Why an empty lookup is insufficient

The `late` schedule keeps the key alive. A client performs a correct read, finds an empty queue, and issues a new request with a fresh key. The first delivery was still in flight. By the time it arrives, two request keys describe one intent. Caching each key perfectly cannot catch this case.

```sh
python3 -m lost_ack demo --scenario late --policy lookup --identity both
```

## Decision

Keep the original table of keys. In operation mode also enforce a unique index on the operation column of the build table. Reserve the write transaction with `BEGIN IMMEDIATE` before looking up a key. On an operation conflict, compare the stored target. Return the original ID only for a matching target. Store each fresh key against that ID before commit.

This keeps the invariant at the storage boundary. A caller cannot silently downgrade the constraint by switching its retry policy. The [implementation](../lost_ack/queue.py) creates fresh databases for each experiment. It does not migrate an existing queue with duplicates.

| Risk | Observable check |
| --- | --- |
| Different keys arrive together | [Concurrent callers](../tests/test_identity.py) agree on one receipt, then each key rejects a different operation |
| An interrupted transaction leaves part of a write | [The worker exits](../lost_ack/experiment.py) before or after commit. A failed key binding also rolls back |
| Two distinct jobs target the same build | A new operation can still produce its own row for the same target |
| A caller abandons an uncertain operation | Stop can leave a build absent or unconfirmed. Guarded leaves an unknown result if an expired key cannot be reconciled |

## What this costs

The extra index consumes storage and adds work to writes. SQLite serializes writers in this experiment. There is no throughput comparison. Removing a completed job also removes its identity constraint. A real queue that deletes jobs would need a separate retained record or a protocol for rejecting expired requests. The experiment assumes one caller namespace. A shared service must scope operation IDs to the correct caller.

A unique row says nothing about a build worker performing a second external action. A crash between an external effect and the worker's own acknowledgement needs a separate design. The lab tests one retry, a consistent read when available, and controlled ordering. It measures neither language-model behaviour nor real network latency.

Further reading · [Late deliveries and request identifiers](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) · [SQLite transaction behaviour](https://www.sqlite.org/lang_transaction.html) · [Key pruning in a real API](https://docs.stripe.com/api/idempotent_requests).
