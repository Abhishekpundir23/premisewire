# Can I still cite this review?

QA cleared a device on the strength of a lab report while the build was failing. The build now passes. QA is still clear, yet a reader using yesterday's review would cite the wrong build. A different reader needs to know what QA saw when it filed the review. Those readers need different answers from the same record.

Use `assess_acceptance` to replay [the original acceptance](acceptance.md) and evaluate the archived recommendation against a second, independently trusted publication. A review can record the loss of support for a recommendation. Recording that review successfully does not mean the recommendation was supported.

| Current result | Meaning for a receiving agent |
| --- | --- |
| `rely` | The recommendation is supported by the same evidence. The original citation still applies at this revision. |
| `refresh` | The recommendation is supported on different evidence. Obtain a fresh citation. This includes a return to support after a negative verdict. |
| `reject` | The recommendation is refuted, unknown or in conflict. Withhold reliance. Inspect `status` to tell which. |
| `wait` | The authority could not be reached or a required input was missing. There is no current verdict. |

`at_acceptance.decision` can be `rely` or `reject`. `now.decision` can be any of the four. `now.same_evidence` tests the target's evidence receipt. A positive match can accompany a negative verdict. A different snapshot can still have the same relevant evidence. Check both decisions even when the hashes agree.

## Try it from a checkout

Install PremiseWire and run these commands in the repository root. This creates a disposable authority, records the review and saves the original acceptance before the correction arrives.

```sh
work=$(mktemp -d)
db="$work/builds.db"
base=examples/network/before.pwn
review=examples/network/after.pwn
latest=examples/network/latest.pwn
premisewire inbox publish "$db" "$review" --expect-revision 0
premisewire inbox register "$db" "$base" "$review" qa \
  --request qa-29 --authority builds --archive desk
premisewire reply "$base" "$review" qa --request qa-29 > "$work/reply"
premisewire inbox deliver "$db" "$work/reply" --request qa-29 > /dev/null
premisewire inbox acceptance "$db" --request qa-29 > "$work/record"
premisewire inbox publish "$db" "$latest" --expect-revision 1
```

Replay the review against revision 2. Then try the same review while the authority is unreachable.

```sh
assess_qa() {
  premisewire archive assess "$work/record" --authority builds --destination desk \
    --request qa-29 --node qa --revision 1 --before "$base" \
    --reviewed "$review" --accepted "$review" "$@"
}
assess_qa --latest "$latest" --latest-revision 2
assess_qa --unreachable
```

The first report says `rely` at revision 1 and `refresh` at revision 2. Both statuses are `supported`. The second keeps the same historical result and reports `wait` with `authority_unreachable`. Both exit 0. Invalid records or contradictory publications exit 2. An exit code of 0 means the assessment succeeded. Branch on `now.decision` for the answer.

For an independent latest fingerprint use `--expect-latest`. If the publisher has marked sources unavailable, repeat `--reviewed-unavailable`, `--unavailable` and `--latest-unavailable` for the relevant nodes in the reviewed, accepted and current publications respectively. Supply these sets exactly as published. A local timeout belongs under `--unreachable` when the authority cannot supply a publication.

## Check a missing input in Python

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from premisewire import ReplyInbox, assess_acceptance, issue_reply

def source(name):
    return Path(f"examples/network/{name}.pwn").read_text(encoding="utf-8")

before, reviewed, latest = map(source, ("before", "after", "latest"))
with TemporaryDirectory() as folder:
    box = ReplyInbox(Path(folder) / "authority.db")
    review = dict(before=before, reviewed=reviewed, node="qa", request="qa-29")
    saved = box.publish(reviewed, expected_revision=0)
    box.register(**review, authority="builds", archive="desk")
    record = box.deliver(issue_reply(**review), request="qa-29")["acceptance"]
    head = box.publish(latest, expected_revision=1, unavailable=["build"])
    report = assess_acceptance(
        record, **review, authority="builds", destination="desk",
        accepted=reviewed, revision=saved["revision"],
        latest=latest, latest_revision=head["revision"],
        latest_unavailable=["build"], expected_latest=head["snapshot"],
    )
    assert report["at_acceptance"]["decision"] == "rely"
    assert report["now"]["decision"] == "wait"
    assert report["now"]["missing"] == ["build"]
    assert report["now"]["status"] is None
```

An unavailable input in the target's dependency graph withholds the verdict, even if another proof path would suffice. An unrelated unavailable node does not block the check. When no current publication is available, pass `latest=None, latest_revision=None` and omit the current pin and missing list. Both paths still validate the acceptance.

## Keep the read trustworthy

1. Authenticate the publishing authority and archive. Bind the expected request, target, routing, revision and historical documents independently of the incoming record. Supply the latest revision, document, availability and optional fingerprint from a consistent read of the same authority. An old, valid copy may pass if the host calls it the latest.
2. Python checks that every accepted writer history continues into the current publication. A lower revision fails. An equal revision requires the same publication fingerprint. Recovery can restore the exact fingerprint at a higher revision. A host handling successive reads must also track the greatest revision seen across those reads. The function has no memory across calls.
3. The [Node.js reader](../integrations/node/README.md#check-whether-an-archived-decision-still-applies) uses three traces with the same baseline and separately supplied pins. Its host must check writer continuity between endpoints before calling it.
4. Keep the verified decision in application code. A user-facing summary can explain it. Never promote the summary into a new trusted decision. A later publication can invalidate a read immediately. A report neither reserves a revision nor authorizes an external action.

Use a [decision brief](brief.md) to show the checked answer next to any disagreement with a proposed claim, including a correct answer carrying an obsolete citation.

The [paired model study](../experiments/temporal/RESULTS.md) measures how often a receiving model preserves these distinctions.
