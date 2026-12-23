# Reopen a review that used two archive answers

QA and release initially agreed that they saved Build before Unit. When
a reviewer returns, either archive may have changed. Suppose one desk
corrects its record to show a single joint save. The build still passed.
Which answer the reviewer can use now depends on **who corrected it**.

- If release corrected the **second** answer, the original question still
  applies. Check the replacement. The save histories now differ.
- If QA corrected the **first** answer, the [second question](build-followup.md)
  was chosen using superseded evidence. Stop before consulting release.
  Check whether the new first answer still calls for another question.

## Try both corrections

From a checkout with PremiseWire installed, run the following blocks in
one shell. The [demo](../examples/build_reopen_demo.py) plays the role
of both archive owners. It creates the original journals, verifies the
answers and saves a bookmark. It then creates the active journals, issues
a fresh reply and independently verifies it. The data is synthetic and stays local.

```sh
workdir=$(mktemp -d "${TMPDIR:-/tmp}/build-reopen.XXXXXXXX")
for scenario in corrected first; do
  python3 -m examples.build_reopen_demo "$workdir/$scenario" --scenario "$scenario"
done
```

The first run reports `replaced` and a difference. The second reports
`replan` and withholds the old two-answer finding. Both runs start with
the same original review. The first answer is in `previous.json`, the
second question in `plan.json` and the second answer in `answer.json`.

## Reproduce acceptance and redisplay

Use the demo's original approvals to reproduce its protected bookmark.
In a real review do this once, at acceptance, while both permissions
are active. Keep the bookmark in trusted storage separate from the
sender's messages. It contains private approval details for both owners.

```sh
check_saved_build() {
  local action=$1
  shift
  premisewire "$action" \
    --left "$d/start.json" "$d/final.json" \
    --right "$d/start.json" "$d/final.json" --expect "$d/context.json" \
    --explanation "$d/explanation.json" --previous "$d/previous.json" \
    --plan "$d/plan.json" --answer "$d/answer.json" "$@"
}
d="$workdir/corrected"
check_saved_build bookmark-build-followup --authority "$d/saved-authority.json" \
  --journal "$d/left.sqlite" --next-journal "$d/right.sqlite" > "$d/saved.json"
cmp "$d/saved.json" "$d/bookmark.json"
```

At display time supply the active permissions and journals. The old
journals can stay closed. The receiving host uses its own trusted
inputs to verify the exact reply bytes.

```sh
reopen_saved_build() {
  check_saved_build refresh-build-followup --bookmark "$d/bookmark.json" \
    --authority "$d/authority.json" --journal "$d/journal.sqlite" \
    --next-journal "$d/next-journal.sqlite" "$@"
}
reopen_saved_build > "$d/display.json"
cmp "$d/display.json" "$d/refresh.json"
reopen_saved_build --verify "$d/display.json" --text
d="$workdir/first"
reopen_saved_build --verify "$d/refresh.json" --text
```

Verifying a reply repeats the live check. If permission, a journal or
even a generation number changes, a previously valid reply may fail
verification. Obtain a fresh result before redisplay. A successful exit
means a checked status is available. On an error the CLI exits 2 without
a result. Never fall back to a saved label.

## Which finding can the reviewer use?

Use a new directory for each `--scenario` below. The final row describes
a change during a lookup, which requires a concurrent update.

| Scenario | Status | Action |
| --- | --- | --- |
| `current`, `renewed` | `current` | Use the newly checked second answer. Both desks saved Build first. |
| `corrected` | `replaced` | Use the replacement. Release saved the jobs together. |
| `gap` | `replaced` | Release retained only a gap. Show uncertainty. |
| `first` | `replan` | Read the new first answer. Retire the old plan and second reply. |
| `withdrawn-first`, `withdrawn-second` | `withdrawn` | Withhold the comparison. Leave both journals closed. |
| `recaptured` | `recaptured` | Obtain the new capture context. Start another comparison. |
| `missing`, `swapped` | `unavailable` | Restore access to the approved journal or obtain a valid approval. |
| Permission changes during a read | `changed` | Discard this result and retry under stable permissions. |

Only `current` and `replaced` supply `current.updated.evidence`. A verified
gap still supplies a reply with a null relation. An inaccessible journal
supplies no finding. Only `replan` supplies a new `first` answer. If its
relation is known and its evidence is still uncertain, [plan again](build-followup.md)
and ask for fresh permission. This applies even when the same job pair
wins again. A missing first position needs better evidence. A settled
first comparison needs no further question. None of these outcomes
authorizes a release.

## Integrate a reader

The Python adapters `bookmark_build_followup_journals` and
`refresh_build_followup_journals` take the first and second SQLite paths,
then the exact second answer, plan, first answer and explanation bytes,
then the two ordered capture lists. Supply `expected=` for the trusted
context and `authority=` for a function that reads the complete current
decision on each call. For refresh, add `bookmark=` and optionally
`verify=` with the received refresh bytes. The demo uses both adapters.

For an embedded host, call `bookmark_build_followup` or
`refresh_build_followup` with the same inputs except the paths. Provide
`lookup(permission)` and `next_lookup(permission)` for the two archive
reads. Each callback must check the independently pinned journal target
and return the permitted [publication record](build-answer.md#what-the-host-must-supply).
Use `verify_build_followup_refresh` with the received bytes prepended to
the refresh arguments. The [Node.js reader](../integrations/node/build-reopen.mjs)
offers the same checks with synchronous callbacks.

### Protect both permissions

Publish the two approvals as a single `premisewire/build-followup-authority/1`
object with `format`, `first` and `second`. Each nested approval follows the
[build authority contract](build-refresh.md#host-contract) and has its
own generation. Advance that generation on every change, including
withdrawal and restoration. Both contexts must identify the active polls.
The first approval binds the explanation. The second binds the exact plan.
For two questions at one desk, supply the same archive, revision and
journal target for both reads. Both paths can point to that journal.
Each question still needs its own permission and grant.

A renewal can advance a generation while retaining the same permission
and grant. For a correction, advance the revision as well and issue new
approval details. Reusing a revision for a different journal target or
record fails the check. A new capture context takes precedence over
withdrawal, and either condition keeps the journals closed.

The reader checks both approvals before opening a journal and after each
attempted read. A full check reads the first record, the second record
and the first record again. A changed approval stops the check. Keep the
capture inputs stable and publish authority updates atomically. The host
must prevent rollback and coordinate journal and permission changes.
These checks cannot guarantee a simultaneous snapshot across services
or catch a complete rollback of every trusted input.

The protected `premisewire/build-followup-bookmark/1` stores the original
authority and SHA-256 digests of the context, explanation, first reply,
plan and second reply. The `premisewire/build-followup-refresh/1` packet
includes the bookmark digest and a `samples` list with one digest per
authority check. Each digest uses lowercase hex and exact canonical
JSON bytes. A digest can identify a bookmark only when the receiver
already has a trusted copy.

The authority, bookmark and refresh packet each have a 4,096-byte
limit. Keep machine output as exact canonical bytes without a trailing
newline. Use real local paths for both journals and authority. At most
one other input can be `-` for stdin. Treat fingerprints and all
review packets as private.
