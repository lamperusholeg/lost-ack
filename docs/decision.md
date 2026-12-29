# A receipt is evidence of a write, not of uniqueness

A caller wants to enqueue one build of a given target. It knows the operation ID before the first attempt. A receipt names a committed queue entry. Only the queue can tell us how many distinct entries exist after all requests settle.

## Two runs, one changed assumption

Both runs start with the same durable state. Build `r1` is committed, its reply is lost and the service has already removed the replay key. The only change is the client's belief about the key's lifetime.

```sh
python3 -m lost_ack demo --policy guarded --scenario expired --trace
python3 -m lost_ack demo --policy guarded --scenario drift --trace
```

**The client knows the key expired.** It reads the queue and finds the original receipt.

![One write, one lookup, one durable build.](expired-key.png)

**The client still expects protection.** It resubmits the same key. The service treats it as new. Both receipts are valid.

![Two writes, no lookup, two durable builds.](early-eviction.png)

The initial six scenarios gave the guarded client perfect information about expiry. An independent AI review challenged that assumption. The [added regression test](../tests/test_experiment.py) keeps the counterexample in the suite. A passing test here means the experiment successfully exposed the duplicate.

## What each policy spends

| Policy | Action after a lost reply | Failure to watch |
| --- | --- | --- |
| Stop | Make no further calls | The worker may have died before commit |
| Retry | Send a new key | A committed build can be queued twice |
| Lookup | Read once, use a new key on an empty result | The first request can arrive after the read |
| Keyed | Always replay the original key | The service can forget the key |
| Guarded | Replay within the estimated window, otherwise read and withhold confirmation unless verified | An overestimate can produce another write |

For `opaque`, the read path is unavailable. Lookup and Guarded leave the outcome open. The final evaluator can still see the committed build. A client lacking evidence must not manufacture a receipt.

## How to use the result

For a queue you own, enforce a durable unique operation ID in the same transaction as the job. Reject a changed target under the same ID. Decide how long that identity must survive, including delayed deliveries and restarts. If an external tool cannot offer a trustworthy guarantee, keep ambiguous cases available for reconciliation. Do not turn an empty read into permission for an irreversible retry.

The lab intentionally keeps the replay table separate from the job table so it can forget keys without erasing evidence. SQLite serializes first writers via `BEGIN IMMEDIATE`. The tests also release six concurrent callers on the same key. In the crash schedules a child exits after both inserts, either immediately before commit or immediately after it. A new connection checks the surviving rows.

The simulation fixes a single retry budget, atomic storage and a consistent lookup when available. It does not simulate arbitrary network partitions, long chains of retries, a build worker performing external actions or partial audit exports. Read and write counts are observable costs. No latency, user adoption or model-quality claims follow from them.

Further reading · [AWS on caller-provided request identifiers and late requests](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) · [SQLite transactions](https://www.sqlite.org/lang_transaction.html) · [An API that documents key pruning](https://docs.stripe.com/api/idempotent_requests).
