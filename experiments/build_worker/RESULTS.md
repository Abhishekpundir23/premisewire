# What does it cost to let another process check a correction?

A Node.js reader checked ten [synthetic reviews](PLAN.md) without receiving
a database path. The Python worker read the selected local SQLite journal.
The resulting refresh packets matched direct Python access byte for byte.
The worker added a second set of permission checks and 2,209 bytes of
socket traffic across the ten reviews.

## What the reviewer could see

Four schedules supported a current answer. Six required withholding it.
All three readers checked permission before and after any lookup.

| Method | Correct out of 4 | Missed out of 4 | Withheld out of 6 | Unsupported out of 6 | Reader checks | Worker checks | Journal attempts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct Python | 4 | 0 | 6 | 0 | 20 | 0 | 8 |
| Cached projection | 1 | 3 | 4 | 2 | 20 | 0 | 0 |
| Node.js with Python worker | 4 | 0 | 6 | 0 | 20 | 16 | 8 |

The cache checked the original approved row against the current permission.
Of eight attempts, five could reuse the row. Two of those were withheld
after authority changed. One was current. The other two showed unsupported
answers when the journal was missing or replaced under unchanged permission.
The cache missed all three new revisions, including one that preserved the
finding. The other two revisions established a disagreement and recorded
a gap, respectively. The verified gap supports an uncertain finding.

## What crossed the socket

Withdrawal before opening and a new poll each skipped the socket.
The other eight cases sent 191 bytes each, totaling 1,528 bytes.
Each request contained a format, a fresh nonce and the reader's opening
authority digest. The worker checked the opening digest against its own
authority and selected the archive from its local configuration.

Five responses carried two positions each, including one pair of nulls.
Four cost 135 bytes each and the null pair cost 141 bytes, totaling 681.
The worker refused to send positions for a missing or substituted journal
or a withdrawal during the read. In one more case the generation advanced
after the worker replied. The receiver withheld the finding, although the
positions had crossed the channel. A later withdrawal cannot recall bytes.

The study checked each message against the exact allowed fields. No raw
repository name, job name, commit ID, archive name or journal path appeared
in a socket payload. The receiver already held the original captures and
host inputs. Keep both the channel and those inputs private. The two
processes ran under the same account. This tests the data exchanged and
reader behavior, without isolating an untrusted operating-system user.

## Three additional channel controls

All three returned unavailable with no current answer. The controls used
unchanged reader authority and the original journal.

| Fault | Worker checks | Journal attempts | Reply bytes delivered |
| --- | ---: | ---: | ---: |
| Worker has a newer generation | 1 | 0 | 0 |
| Reply lost after successful read | 2 | 1 | 0 |
| Earlier reply substituted after successful read | 2 | 1 | 135 |

The replay had the right positions and authority. Its request digest
belonged to an earlier nonce. The three controls added 573 request bytes
and six reader checks. They are separate from the ten comparisons.

## Reproduce

From the checkout, use Python 3.11+, Node.js 22+ and Unix domain sockets.

```sh
PYTHONPATH=src python3 -m experiments.build_worker
```

The [reader](peer.mjs) verified all 13 refreshes again with fresh requests
where permitted. The counts above cover issuance only. Journal attempts
count approved lookups that reached the worker's closing permission check,
including unsuccessful opens. They exclude the separate SQLite connection
used to monitor changes. Bytes exclude setup, transport headers and the
returned refresh packet. See the [local timing experiment](TIMING.md)
for elapsed time. The frequency of these scenarios in practice is unknown.

The SHA-256 over the 13 canonical refresh packets in trial order, each
followed by one LF, was
`f3e2e705ff8d41e3b5502c390d1e31400a3b5abcee58f67e7f618ecb69418036`.
The nonce and its matching reply digest stay inside the local exchange.
