# What if the original worker comes back?

A release reviewer asks whether an earlier receipt is still current. One worker begins reading, then stops responding. The host issues a replacement question and gets a fresh confirmation. When the first worker resumes, it still sees a valid receipt. Should it answer?

**Only the replacement should answer.** A unique claim keeps two workers from starting the same turn. The first worker already owns its turn, so a replacement also needs to invalidate the old worker's right to return the result.

## Fifteen scripted interruptions and controls

Each method returned a valid answer for all seven eligible requests. Recreating the in-memory handle for each delivery repeated four callbacks across two requests. A unique SQLite claim eliminated those repeats. Five obsolete answers still escaped until the host also checked the current policy before returning.

| Host | Valid requests answered | Repeated answers | Obsolete answers | Load calls | Freshness checks | Repeated callbacks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Recreated handle | 7/7 | 2 | 5 | 17 | 16 | 4 |
| SQLite claim | 7/7 | 0 | 5 | 15 | 14 | 0 |
| SQLite claim and policy check | 7/7 | 0 | 0 | 15 | 14 | 0 |
| TurnStore | 7/7 | 0 | 0 | 15 | 14 | 0 |

The [replay](__init__.py) uses the same [clarification protocol](../../docs/clarify.md), selected fields, independent confirmations and evidence readers for every host. The caller initially selects the verdict and then switches to the receipt. Each attempt starts with a fresh worker.

- **Recreated handle** models a host that rebuilds the question after a handoff. Sharing the original live handle would reject a second attempt in the same process.
- **SQLite claim** commits a unique turn ID before reading. A duplicate cannot reach either callback.
- **SQLite claim and policy check** adds a final check of the caller's current permission, cancellation, expiry and replacement. The three controls have a reliable external source for these values at dispatch. The final check uses that source again immediately before returning.
- **TurnStore** persists the question and its lifecycle, commits ownership before reading and checks the turn again when committing the outcome. It matched the stronger control on these schedules. The control depends on the external source to retain policy changes.

An eligible request counts once if its intended turn returns the right field and value, even if the acknowledgement is lost. Further answers on that turn count as repeats. Answers from a turn that has lost authority count as obsolete. A repeated callback is another invocation of the same reader on the same turn. A fresh question has its own ID, confirmation and costs.

## What happened at each interruption

The five basic schedules cover a clean read, a competing delivery inside the loader, a retry after losing an acknowledgement, a loader exception and a paused owner. The ten others apply cancellation, expiry, withdrawal of the requested permission, replacement or changed evidence either before dispatch or inside the first load.

- The competing copy and the lost acknowledgement each triggered an extra load and freshness check with recreated handles. TurnStore retained the outcome `answered` after a lost acknowledgement. The retry received no copy of the answer.
- Cancellation, expiry, permission withdrawal and replacement during a load account for four obsolete answers in the claim-only arm. The paused owner accounts for the fifth. Replacement after a correction asks for the verdict alone. Recovery after a pause asks the receipt question again.
- Each method used **four fresh confirmations** across the main schedules. Two were corrections, one followed a loader failure and one replaced a paused owner. Relative to a clean read, recovering a paused owner required one extra confirmation, load and freshness check. A failed loader cost an extra confirmation and load, with no freshness check on the failed attempt.
- All four methods withheld **both stale receipts**. The three [synthetic observations](../../src/premisewire/pilot_demo.py) for run 02 have the same passing verdict. Only the third invalidates the original receipt. The update arrives either before loading or between loading and the freshness check.

## A stricter policy can cost another question

One separate probe narrows permission from both fields to the receipt while the receipt is being read. The selected field remains permitted. The control checking just the requested field answered in one load. TurnStore closed the in-flight turn on any reduction. The scripted caller explicitly confirmed a new question under the narrower permission. That added one confirmation, one load and one freshness check. This probe is excluded from the table.

## Replay offline

Run from the checkout on Python 3.11 or newer.

```sh
PYTHONPATH=src python3 -m experiments.turns
PYTHONPATH=src python3 -m experiments.turns --details > turns.json
```

The detailed JSON includes each attempt in start order, its callback names and its outcome. TurnStore also reports the final state for each ID after the script ends. SHA-256 of the detailed JSON including the final LF is `dc413b99f4f71293d42b232b88143d6faed307c4541dbe7e89bd2a9d558a9d58`.

These are deterministic interleavings inside one Python process using temporary SQLite files. The [worker tests](../../tests/test_turn_workers.py) exercise separate processes. The replay measures work counts only. It cannot establish latency, end-user delivery, customer behavior or protection against evidence changes after the last observation.
