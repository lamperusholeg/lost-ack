# Checking a queue export

Use one UTF-8 JSON object per line, one line per intended operation. Join the caller's record of intent to the tool owner's complete, settled ledger. Include operations that never produced a row. An export of successes alone cannot reveal missing jobs.

```json
{"operation":"job-7","expected":"build-A","effects":[["r1","build-A"],["r2","build-A"]],"confirmed":"r2"}
```

* `operation` is stable across retries and unique within this file.
* `expected` identifies the intended target. If parameters matter, include them in the canonical target label.
* `effects` lists pairs of durable receipt ID and actual target. Use the same ID when observing the same row twice. Distinct writes must have distinct IDs across the export.
* `confirmed` is the receipt the caller accepted, or `null` if it has none.

Use nonempty printable strings for all labels. Matching is exact. The auditor rejects repeated operation rows, conflicting receipt mappings, duplicate JSON fields and unexpected fields. A run with any invalid row prints no partial findings.

## Read the result

One primary verdict per line, evaluated in this order.

| Settled evidence | Verdict |
| --- | --- |
| No effect but the client supplied a receipt | `false-confirmation` |
| No effect and no receipt | `missing` |
| More than one distinct effect | `duplicate` |
| One effect for a different target | `wrong-target` |
| One matching effect without a client receipt | `unconfirmed` |
| One matching effect with an unrelated receipt | `wrong-receipt` |
| One matching effect and its receipt | `ok` |

```sh
python3 -m lost_ack audit - < examples/incident.jsonl
```

Exit **0** when all rows pass, **1** for valid data with findings, **2** for invalid input or usage. Output contains line numbers and verdicts. The checker cannot detect an operation omitted from both sources or verify that the export is complete. Run locally on small, appropriately scoped files. It keeps operation and receipt IDs in memory for cross-row validation.
