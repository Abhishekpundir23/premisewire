# Resume a report without storing its answers

A worker receives a list of references and selects some of them. It can save the selection and exit without seeing a ticket, an answer or the database. The receiver later checks the file against a separately recorded digest, chooses the required fields from trusted configuration and rechecks the entire review queue. It returns every field in order or withholds the report.

**Use a [fixed host template](review-refs.md) when the layout is known and no draft needs to cross a boundary.** It avoids checkpoint storage. Use a checkpoint when a different worker must prepare a draft that can wait.

## Try a process restart

Run from the checkout on macOS or Linux with Python 3.11+. Each command runs in its own process. This demonstration uses one shell to play the trusted host, the writer and the receiver.

```sh
set -eu
export PYTHONPATH=src
d="$(mktemp -d)"
python3 -m examples.review_tool_demo --write-case "$d"
echo '[{"id":"brief","field":"status"},{"id":"audit","field":"receipt_current"}]' > "$d/menu-slots"
echo '[{"id":"audit","field":"receipt_current"}]' > "$d/required"
review_fields() {
  operation="$1"
  shift
  python3 -m premisewire observer "$operation" "$d/feed.json" \
    --database "$d/desk.db" --case reviewtool --reviewer mira \
    --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" \
    --packets "$d/packets.json" "$@"
}
review_fields refs --slots "$d/menu-slots" > "$d/offered"
pin="$(
  python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)[1:]))' < "$d/offered" |
  python3 -m premisewire observer save-draft --offered "$d/offered" \
    --draft - --checkpoint "$d/draft"
)"
review_fields resume-refs --slots "$d/required" --checkpoint "$d/draft" --digest "$pin"
```

The writer selects the second reference. The saved file contains a 50-byte one-element array. Only the receiver sees the observation below. The original receipt expired at revision two. The field `now` deliberately leaves current build status open.

```json
[{"after":false,"field":"receipt_current","id":"audit","now":"unverified","revision":2}]
```

In the same shell, confirm the neighboring Brief ticket on the synthetic desk. The unchanged checkpoint must now fail with exit 2 and empty stdout because the queue changed. This simulates a separate display acknowledgement. Saving and resuming never acknowledge anything.

```sh
python3 -c 'import json,sys; r=json.load(sys.stdin)[0]; print(json.dumps([{"id":r["id"],"ticket":r["ticket"]}]))' < "$d/pending.json" |
  python3 -m premisewire observer confirm-display "$d/desk.db" \
    --case reviewtool --reviewer mira --shown - > "$d/confirmation"
if review_fields resume-refs --slots "$d/required" --checkpoint "$d/draft" \
     --digest "$pin" > "$d/result"; then
  exit 1
else
  test "$?" -eq 2
  test ! -s "$d/result"
fi
```

## Python API

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _write_case
from premisewire import canonical
from premisewire.review_checkpoint import resume_review_refs, save_review_draft
from premisewire.review_refs import review_refs

with TemporaryDirectory() as folder:
    host, _ = _write_case(Path(folder) / "desk", "mira")
    offered = review_refs([
        dict(id="brief", field="status"),
        dict(id="audit", field="receipt_current"),
    ], **host)
    path = Path(folder) / "draft"
    digest = save_review_draft(path, canonical([offered[1]]), offered)
    required = [dict(id="audit", field="receipt_current")]
    cells = resume_review_refs(path, digest, required, **host)
    assert cells[0]["after"] is False
```

A [Node.js receiver](../integrations/node/README.md#resume-a-python-checkpoint) can open exactly the same file. On failure Python raises `WireError` and Node.js throws. Withhold all cells. Restore missing trusted inputs or start a new review. Never fill gaps from model text.

## Operating contract

1. The issuing host generates a trusted, distinct menu of 1–512 [v1 references](review-refs.md#reference-format-v1). Supply the writer with that menu independently of the draft. Keep the model away from the original evidence, permissions, digest store and filesystem configuration.
2. The host chooses an unused filename under its own private directory. The writer validates a nonempty, duplicate-free subset in draft order. Strict input is canonical JSON with at most one final LF. Use `--model-json` or `model_json=True` only to allow insignificant JSON whitespace. Input is limited to 32,768 bytes. Free text, foreign strings, escaped tokens and literal values fail before staging. Membership alone cannot establish the receiver's intended order or current authority.
3. Save returns the lowercase SHA-256 hex digest of the exact canonical file bytes without LF. Keep this pin in trusted job state with the path, recipient, original intent and routing information. Obtain it at save time. Recomputing it from the resumed file cannot establish continuity. The publication digest supplied as `--expected` is a separate host input.
4. On resume, provide current trusted review inputs. The receiver checks a bounded regular file, rejects a symlink at the final component and verifies the pin and [reference contract](review-refs.md). A confirmed neighbor, revoked grant, replacement queue, missing evidence or newer publication can block the whole report. Source changes must reach the host. Display promptly and recheck after another delay.
5. Restrict the directory and logs. Tokens reveal repetition and order. A worker choosing among allowed tokens can encode information in its selection. The file format provides neither authentication nor encryption. Never place raw model text in a durable workflow before applying the menu filter.

## Recovery and retention

Use a local POSIX filesystem supporting hard links and directory sync. All path components and directories belong to the host. The writer stages a private file in the destination directory, flushes and syncs it, creates the final name by hard link, removes the staging name and syncs the directory. A second write of identical bytes returns the same digest. A competing draft cannot overwrite the first. An I/O error can occur after publication. Retry the same trusted input when the result is uncertain.

An abruptly terminated writer can leave a private `.pw-draft-*` file. Before the link it may contain a partial or complete draft with no target. After the link both names may refer to one inode. Removing the target alone can leave the data accessible through the staging name. Use a dedicated directory per job and retire the whole directory only after its writers and readers stop. A retry never sweeps another writer's files. If the host loses the original pin and input, request a fresh draft.

The [restart study](../experiments/restart/RESULTS.md) checks recovered reads. Disk power failure, remote filesystems and exactly-once external effects are outside the contract. Repeating a read can return the same report while it is still valid. A consumer that triggers an external action needs its own delivery and acknowledgement policy.
