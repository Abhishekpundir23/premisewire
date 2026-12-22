# Can I still rely on this archive answer?

QA recorded Unit first and Build second. The release worker initially
agreed. Before the reviewer returned, the worker corrected its archive.
It had saved both jobs together. The old answer remains a valid record of
what the reviewer saw. Showing it as current would hide the correction.

Use `bookmark-build` at acceptance and `refresh-build` when redisplaying
the answer. A refresh checks the active permission before and after the
lookup. A different generation between the two checks withholds the
result even when the record still looks identical.

## Try the correction

With the package installed, run the following blocks in the same shell
from the checkout. The [fixture](../examples/build_refresh_demo.py)
creates two local SQLite journals and simulates the authorized host.
It keeps the original report and its bookmark alongside the new authority.

```sh
d=$(mktemp -d)/review
python3 -m examples.build_refresh_demo "$d" --scenario corrected
refresh_archive() {
  premisewire refresh-build \
    --left "$d/start.json" "$d/unit.json" "$d/final.json" \
    --right "$d/start.json" "$d/final.json" --expect "$d/context.json" \
    --explanation "$d/explanation.json" --previous "$d/previous.json" \
    --bookmark "$d/bookmark.json" --authority "$d/authority.json" \
    --journal "$d/active.sqlite" "$@"
}
refresh_archive --text
```

The second revision replaces the original answer. The new evidence
histories differ. Both workers still saw the build pass.

Save a machine-readable reply, verify it again and open the printable
`review.html` in the example directory. Each call makes a fresh check.
This HTML file is a static snapshot. Regenerate it before relying on it.

```sh
refresh_archive > "$d/refresh.json"
refresh_archive --verify "$d/refresh.json" --html > "$d/review.html"
export REVIEW="$d"
```

Try another new directory with `--scenario withdrawn`, `missing`, `swapped`,
`recaptured`, `renewed`, `current` or `gap`. The last one has an authorized
record with missing positions. Its evidence is uncertain. An inaccessible
archive gives no current finding at all.

## Read the status first

| Status | What the reviewer sees | Next step |
| --- | --- | --- |
| `current` | The saved answer matches a new check | Use the checked answer for this display |
| `replaced` | A newer revision supplies a replacement, possibly with the same label | Read the new answer and keep the old one in history |
| `withdrawn` | The owner no longer allows the lookup | Withhold the finding |
| `recaptured` | The active capture context differs | Compare the new histories and ask a new question |
| `unavailable` | The live lookup failed or the record could not be verified | Restore the archive or obtain the correct pinned record |
| `changed` | The host decision changed during the check | Start a new check under the new decision |

Only the first two statuses contain an answer under `current`. Read
`current.updated.evidence` for the checked finding. It can be `same`,
`different` or `uncertain`. For every other status `current` is null.
No status grants release approval.

## At acceptance

Verify the [original answer](build-answer.md) against the independently
authorized record. The synthetic host already did this. Reproduce the
bookmark with the original test grant below. Only perform this step
while that access is permitted. Store the bookmark separately from a
peer's messages. Never regenerate one from inputs a peer supplies.

```sh
premisewire bookmark-build \
  --left "$d/start.json" "$d/unit.json" "$d/final.json" \
  --right "$d/start.json" "$d/final.json" --expect "$d/context.json" \
  --explanation "$d/explanation.json" --previous "$d/previous.json" \
  --grant "$d/grant.json" --record "$d/record.json" | cmp - "$d/bookmark.json"
```

In Python use `bookmark_build_answer(previous, explanation, left, right,
expected=context, grant=grant, lookup=read_original)`. The callback takes
no arguments. Protect the returned bookmark and retain the exact
historical answer and explanation bytes and their original inputs. A
later refresh reconstructs the possible historical answers and checks
which one the bookmark identifies. It does not reread the retired archive.

## At display time

The recipient supplies its own authority reader and live archive reader.
For this example, the active worker is on the same machine.

```sh
python3 - <<'PY'
import os
from pathlib import Path
from premisewire import read_build_publications, verify_build_refresh
from premisewire.protocol import decode

root = Path(os.environ["REVIEW"])
def data(name):
    return (root / (name + ".json")).read_bytes()
def load(name):
    return decode(data(name))

left = [load(name) for name in ("start", "unit", "final")]
right = left[::2]
expected = load("context")
explanation = data("explanation")

def lookup(permission):
    return read_build_publications(root / "active.sqlite", explanation, left, right,
                                   expected=expected, permission=permission)

result = verify_build_refresh(
    data("refresh"), data("previous"), explanation, left, right,
    expected=expected, bookmark=load("bookmark"),
    authority=lambda: load("authority"), lookup=lookup,
)
print(result["status"])
if result["current"] is not None:
    print(result["current"]["updated"]["evidence"])
PY
```

The example prints `replaced` and `different`. For a sender use
`refresh_build_answer` with the same arguments except the first reply
packet. To verify and display text in one operation, use
`render_build_refresh` with the same arguments as `verify_build_refresh`.
The [Node.js peer](../integrations/node/build-refresh.mjs) has the same
contract. Its synchronous host callback must verify the approved journal
target before returning the projection. The [A2A adapter](../integrations/a2a/REFRESH.md)
checks a completed task against the receiving host's live inputs.

### Host contract

Use lowercase SHA-256 of canonical JSON bytes for `H`. All objects use
the exact listed fields. Use integers from 1 through 9,007,199,254,740,991
for revisions and generations.

| Format | Additional fields |
| --- | --- |
| `premisewire/build-bookmark/1` | `answer = H(previous)`, `grant = H(original grant)`, original `archive` and `revision` |
| `premisewire/build-authority/1` | `generation`, `context = H(active build context)`, `permission`, `grant` |
| `premisewire/build-refresh/1` | `bookmark = H(bookmark)`, `opening` and `closing` as hashes of the two authority samples, `status`, `current` |

The protected host publishes the active decision as one complete object.
Increment the generation on every change, including restoration of a
previous state. Advance the context on every new capture, even a duplicate.
A withdrawn decision has both permission and grant null. Otherwise supply
the [journal permission and projection grant](build-answer.md#what-the-host-must-supply)
for one matching archive, revision and explanation. For the original
context, a lower revision, a different archive or a changed grant under the
same revision is invalid. The host must prevent rollback across requests.

The second authority read runs even on a failed lookup. A changed sample
takes precedence. When authority is withdrawn or the context is new before
the lookup, the worker journal stays closed. A recipient verifies the whole
reply against its own two samples and at most one live lookup. A newly
settled authority can invalidate an honest earlier `changed` response.

### Operational boundaries

* Protect the authority file separately and publish updates atomically.
  The host must keep its generation consistent with the journal. The CLI
  also checks file identity and SQLite's data version across an allowed
  lookup. This helps catch ordinary replacements and writes through the
  write-ahead log. The API requires equivalent coordination by its host.
* Use stable local snapshots for the original inputs. A complete rollback
  of every trusted input is indistinguishable from historical replay.
  Changes after the final check are outside the result. Refresh again
  when a reviewer returns. Treat even packet fingerprints as private.
* Use real files for `--journal` and `--authority`. At most one other input
  can be stdin via `-`. The [previous limits](build-answer.md#limits) apply.
  Authority, bookmark and refresh messages are each bounded at 4,096 bytes.
  The machine output is canonical JSON without a newline. Choose either
  `--text` or `--html` for display.
* Exit 0 means there is a checked status. Inspect it before displaying an
  answer. Invalid historical inputs, an untrusted or unreadable authority,
  a detected file change during a successful check or a mismatching reply
  exit 2 without a result. Never substitute a cached answer on error.

In the [360 scheduled displays](../experiments/build_refresh/RESULTS.md),
a script checking authority twice tied the product. A check only at the
start produced 96 unsupported claims. These are simulated scenarios.
