# Check a correction without opening the worker's database

QA recorded Unit and Build in two saves. The release desk initially
agreed, then corrected its journal to show one joint save. Both jobs
still passed. A Node.js reader needs to learn that the histories now
differ. It can ask a Python worker for just two publication positions
and verify the answer against its own grant.

## Try the handoff

Use a POSIX machine with Unix domain sockets, Node.js 22 or later and
Python 3.11 or later. Run from the checkout with PremiseWire installed.

```sh
python3 -m examples.build_worker_demo
python3 -m examples.build_worker_demo --json
```

The [host](../examples/build_worker_demo.py) creates synthetic histories,
starts the CLI worker and gives a [separate reader](../examples/build_worker_demo.mjs)
the original review inputs, its own permission file and a socket address.
Only the worker gets the journal path. The host changes the revision
between worker runs and removes the temporary files when finished.

| Reader action | Status | Current evidence | Request attempts |
| --- | --- | --- | ---: |
| Open and verify the original | `current` | Same | 2 |
| Reopen, verify the correction and try the old reply | `replaced` | Different | 3 |
| Reopen after the worker exits | `unavailable` | Withheld | 1 |
| Reopen after permission is withdrawn | `withdrawn` | Withheld | 0 |

The third request against the corrected journal tests the old reply.
The worker returns a live answer and verification rejects the old reply.
The JSON field `old_rejected` records that check. An offline worker
cannot confirm a saved answer. A live worker may instead confirm a
recorded gap, in which case the current evidence can be `uncertain`.

## Start the worker

The host selects a single journal, the two observed histories, a trusted
context, an open question and a live authority file. For the corrected
[refresh fixture](build-refresh.md#try-the-correction), `d` names the
fixture directory. The host provides `channel`, a fresh absolute socket
path in a dedicated directory. Here is the worker command for three
connections.

```text
premisewire serve-build \
  --left "$d/start.json" "$d/unit.json" "$d/final.json" \
  --right "$d/start.json" "$d/final.json" --expect "$d/context.json" \
  --explanation "$d/explanation.json" --authority "$d/authority.json" \
  --journal "$d/active.sqlite" --channel "$channel" \
  --requests 3 --timeout-ms 10000
```

Wait for the flushed `READY` line on stdout before invoking the reader.
It signals that the listener is up. Permission and the journal are
checked at request time. The worker handles connections serially. Each
accepted connection consumes one slot, even a malformed or interrupted
one. A clean exit after the requested count does not imply that a
finding was delivered. Read the verified status on the consumer side.

* The parent directory must belong to the current user, have mode
  `0700` and be a real directory. Use a short absolute socket path
  without `..` components, at most 103 encoded bytes. The worker creates
  a mode `0600` socket and refuses an occupied name. It checks the same socket and
  parent permissions again before dispatch and before responding. If a process dies
  abruptly, choose a fresh private directory for the next run.
* The default is one connection. Set `--requests` from 1 through 256.
  `--timeout-ms` ranges from 1 through 30,000 and defaults to 3,000.
  It limits each idle accept and the time to exchange one request and
  response. A slow handler can continue after the deadline. The worker
  withholds a late reply. Supervise worker lifetime separately.
* Keep `--journal`, `--authority` and `--channel` local. At most one
  other input may use stdin. Start a new worker for a new question or
  journal path. Protect the authority file and replace it atomically.

For an embedded Python worker, bind
`answer_build_read(request, journal, explanation, left, right, expected=context, authority=read_authority)`
to a trusted one-argument handler. Call
`serve_build_worker(channel, handler, requests=3, timeout=10, ready=on_ready)`.
The Python timeout is in seconds. The no-argument readiness callback
runs after the listener starts. A refused read raises `WireError` in
the handler. The transport closes that connection without an answer.

## Connect the reader

Reuse the [saved inputs and protected bookmark](build-refresh.md#at-acceptance).
The first two arguments are the exact answer and explanation bytes.
The host supplies its own expected context and a synchronous
`authority()` function that returns a fresh, trusted decision on every
call. Both sides must agree on the complete decision, including its
generation. The host selects the socket address independently of
incoming messages.

```js
import {
  buildWorkerChannel, refreshBuildFromWorker, verifyBuildFromWorker,
} from './integrations/node/build-worker.mjs';
import { encodeChallenge } from './integrations/node/challenge.mjs';

const exchange = buildWorkerChannel(channel, 3000);
const inputs = [previous, explanation, left, right, expected, bookmark, authority, exchange];
const fresh = await refreshBuildFromWorker(...inputs);
const packet = Buffer.from(encodeChallenge(fresh));
const checked = await verifyBuildFromWorker(packet, ...inputs);
console.log(checked.status, checked.current?.updated.evidence ?? 'withheld');
```

Each call checks the original inputs and samples the reader's authority
before and after at most one lookup. Verification repeats the live
check, so an honest earlier packet can become invalid. A new capture or
prior withdrawal skips the lookup. A change between the reader's two
samples yields `changed`. A disconnect, refusal, mismatch or timeout with
unchanged reader authority yields `unavailable`. A malformed original
or unreadable reader authority raises an error. Withhold on error.
Only `current` and `replaced` carry a current finding. See the
[complete status table](build-refresh.md#read-the-status-first).

## What crosses the socket

One connection carries one request and at most one response.
Use canonical UTF-8 JSON, no trailing newline, at most 512 bytes in each
direction. The reader closes its write half after the request. Both
sides require end of stream before accepting a message. Let `H(x)` be
lowercase SHA-256 of the canonical bytes of `x`.

| Format | Remaining fields |
| --- | --- |
| `premisewire/build-read/1` | `authority` is H of the opening authority. `nonce` is 32 fresh random bytes encoded as 64 lowercase hexadecimal digits. |
| `premisewire/build-read-result/1` | `request` is H of the entire request. `first` is a pair of one-based publication numbers or nulls in question order. |

The worker independently checks the question, host decision, journal
target and granted row. It samples permission again and checks the file
identity and SQLite data version before returning the positions. The
reader reconstructs the full publication record and checks its digest
against the grant. A recorded response to another nonce fails the
request check. The message contains no path, job names or credentials.
Positions and digests can still reveal information. Keep them private.

## Trust boundary

Use a trusted local host that controls the directory, its ancestors,
the participants and both sources of authority. The example uses the
same account for both processes. It supplies no peer authentication,
encryption or protection against a malicious process running as that
user. A nonce cannot prevent an impostor with the old positions from
constructing a new reply. The host must prevent rollback and advance
the generation on every change, including restoration of an earlier
decision. The [authority contract](build-refresh.md#host-contract)
also requires a new context on each capture. Changes after the final
sample require a fresh check. No finding authorizes a release.
