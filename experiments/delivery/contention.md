# Can a correction get through during a slow read?

A reviewer loses access while a worker is loading a draft. Should a stalled file read also delay the permission update? In this [local test](contention.py), the answer depends on when the application takes the SQLite writer lock.

| Change attempted during the read | ReviewDelivery | [Single transaction outbox](outbox.py) | Read after the change |
| --- | --- | --- | --- |
| Revoke permission on Brief | Change committed, no arrival | Busy, then one arrival, then revocation | Withheld by both |
| Confirm the adjacent Audit ticket | Change committed, no arrival | Busy, then one arrival, then confirmation | Withheld by both |
| Publish a new build | Change committed, no arrival | Busy, then one arrival, then publication | Withheld by both |

## Reproduce

```sh
PYTHONPATH=src python3 -m experiments.delivery.contention
```

Each trial starts with a new synthetic review desk. The requested report contains only Brief's status. At the checkpoint file read, the harness suspends the first delivery, runs a real update on a second connection with a zero busy timeout and resumes the read. An update that saw `SQLITE_BUSY` gets one more attempt after delivery completes. The experiment queries committed arrivals directly and attempts to open the report after the update. No wall clock threshold or scheduler timing determines the order.

ReviewDelivery reads files before taking the write lock. It verifies the current publication and every ticket again in the transaction that can record an arrival. The comparison outbox holds its write lock while checking the same draft. Its three arrivals were valid at commit time. Their corrections had to wait.

This measures one interleaving for each of three changes. It does not establish higher throughput or faster recovery. A developer can add the same final check to an existing outbox. See the [lost reply comparison](RESULTS.md) for timings and the [process tests](../../tests/test_review_delivery_workers.py) for competing workers.
