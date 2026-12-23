# Can a second process check the answer without opening SQLite?

Use the [local review fixtures](../../examples/build_refresh_demo.py).
The QA desk saw Unit first and Build second. Its initial answer from
the release desk agreed. Keep that accepted record and its original
bookmark fixed. In every trial the receiver sees both desks' captures,
the verified explanation and bookmark and its own authority samples.
The Python worker alone selects a journal. The Node.js reader must
operate without a database path in its inputs.

## Scheduled observations

Apply these changes separately. Count a new approved revision as a
replacement even when the evidence finding agrees. A known gap supports
an uncertain answer. An inaccessible journal supplies no answer.

| Trial | Reader outcome | Authorized positions that can leave the worker |
| --- | --- | --- |
| Current | Original answer | 1 and 2 |
| Corrected to a joint save | Replacement, different | 1 and 1 |
| Renewed at the next revision | Replacement, same | 1 and 2 |
| One known gap | Replacement, uncertain | Both null |
| Withdrawn before opening | Withhold without lookup | None |
| Different journal at the selected path | Unavailable | None |
| Missing journal | Unavailable | None |
| New poll before opening | Recompare without lookup | None |
| Withdrawal on the worker's closing sample and reader's closing sample | Retry | None |
| Generation advances after the worker checks and before the reader closes | Retry | 1 and 2 |

Compare three methods on all ten. Each samples reader authority twice.
The direct Python refresh can open the active SQLite journal. The
cached Python refresh can only serve the previously approved projection
under its original permission. The Node.js refresh requests a fresh
projection over a private Unix socket. Its worker independently checks
authority. All methods use the same decision rule. Verify every expected
status and full current answer, count missed replacements and unsupported
displays and require both live methods to produce identical bytes.

Add three controls specific to the channel using the unchanged original
journal and unchanged reader authority. The worker sees a newer generation
in the first. The second loses the reply after a successful read. The
third substitutes a prior reply with the exact same positions and
authority but an old request identifier. All three must withhold. Do
not credit the local methods with detecting a channel fault they never
encounter.

## Checks and costs

Send one request per connection with fresh randomness, requiring exact
canonical fields and a new nonce on every lookup. Use a trusted schedule
at the worker to supply each fixture in order. No request selects a path.
Independently verify each refresh using another exchange under the same
schedule. Count traffic and reads for issuance alone. Count journal
attempts after successful permission checks, even on missing or mismatched
journals. Distinguish receiver and worker authority reads. Count the
UTF-8 bytes on the socket in each direction. Exclude transport framing,
test setup, fixture delivery to the reader and the final refresh packet.

Check all request and response fields against their expected values.
Count disclosures of raw repository names, job names, commit IDs, archive
names and local file paths. Also report the number of pairs of positions
that cross the boundary, including nulls. Digests, nonces and positions
still require a private channel. Verify the original files are unchanged.
Hash refresh packets in trial order, appending one LF per packet for the
digest. The output excludes random nonces and per-request hashes. This
is a deterministic schedule study, without latency or customer incidence
estimates.
