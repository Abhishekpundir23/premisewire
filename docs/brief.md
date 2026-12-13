# Keep the checked answer visible

A release desk asks an assistant to summarize QA's review. The assistant replies with an older build number. A second check catches the mistake. The desk still needs the answer.

Use `present_acceptance` to replay the record against a trusted publication and prepare the answer the desk should display. The optional agent proposal affects only the comparison. The explanation comes from a fixed set of reasons selected by the replay. Free text supplied by an agent stays outside the checked result.

## Try the correction

```sh
PYTHONPATH=src python3 -m examples.brief_demo > brief.html
```

Open `brief.html`. Start with **Quality assurance**, **Build 30 passed** and **Reuse a saved answer**. The saved claim says `rely`. The device test still supports QA's verdict, but the build evidence has changed. The desk shows `refresh` and identifies the changed citation, decision and revision.

Switch to **Build report restored**. The build evidence returns to its earlier state. The claim from revision 3 still has the correct decision, but its citation refers to the wrong check. Open **Inspect full citations and records**. Revision 5 has its own citation. With **Authority offline**, the current decision becomes `wait`. The historical review remains visible.

## Use the CLI

From a checkout with PremiseWire installed, create a local review and retain its acceptance. The commands use a disposable authority database.

```sh
work=$(mktemp -d)
db="$work/authority.db"
base=examples/network/before.pwn
review=examples/network/after.pwn
latest=examples/network/latest.pwn
premisewire inbox publish "$db" "$review" --expect-revision 0
premisewire inbox register "$db" "$base" "$review" qa \
  --request qa-29 --authority builds --archive desk
premisewire reply "$base" "$review" qa --request qa-29 > "$work/reply"
premisewire inbox deliver "$db" "$work/reply" --request qa-29 > /dev/null
premisewire inbox acceptance "$db" --request qa-29 > "$work/record"
```

Save the first checked claim, then compare it with a later publication.

```sh
read_qa_review() {
  operation=$1
  shift
  premisewire archive "$operation" "$work/record" \
    --authority builds --destination desk --node qa --request qa-29 \
    --revision 1 --before "$base" --reviewed "$review" --accepted "$review" "$@"
}
read_qa_review present --latest "$review" --latest-revision 1 |
  python3 -c 'import sys,json,premisewire as pw; print(pw.canonical(json.load(sys.stdin)["claim"]))' > "$work/old"
premisewire inbox publish "$db" "$latest" --expect-revision 1
read_qa_review present --latest "$latest" --latest-revision 2 --proposal "$work/old"
read_qa_review present --unreachable --proposal "$work/old"
```

The first comparison reports `mismatch` on `citation`, `decision` and `revision`. The last returns a current `wait` with no current revision. The CLI starts this example at the review. The demo starts one publication earlier, so its revision numbers differ.

An exit code of 0 means a checked answer was produced, including a mismatch or an invalid proposal. Host input errors, contradictory publications and unreadable files exit 2. Only one input can use `-` for stdin. All [archive assessment options](temporal.md) apply, including `--expect-latest` and the three sets of unavailable nodes.

## Render in Python

Use the files created by the CLI in the same shell. Preserve `claim` as a structured field. Render `explanation` as a separate text element. The optional copy from another agent may be canonical JSON or a Python dictionary.

```sh
python3 - "$work/record" "$work/old" <<'PY'
import sys
from pathlib import Path
from premisewire import present_acceptance

def source(name):
    return Path(f"examples/network/{name}.pwn").read_text(encoding="utf-8")

base, review, latest = map(source, ("before", "after", "latest"))
checked = present_acceptance(
    Path(sys.argv[1]).read_bytes(), proposal=Path(sys.argv[2]).read_bytes(),
    authority="builds", destination="desk", request="qa-29", node="qa",
    before=base, reviewed=review, accepted=review, revision=1,
    latest=latest, latest_revision=2,
)
assert checked["comparison"]["outcome"] == "mismatch"
assert checked["claim"]["decision"] == "refresh"
print(checked["claim"]["decision"], checked["explanation"])
PY
```

The [Node.js reader](../integrations/node/README.md#present-a-current-claim-alongside-an-agents-proposal) accepts the same claim bytes. Its host must validate continuity between the review, acceptance and current writer histories. Matching traces with a common baseline cannot establish that continuity by themselves.

## Serve one fixed check over MCP

Use the same shell function and files. This command waits for an MCP client on stdin.

```sh
read_qa_review mcp --latest "$latest" --latest-revision 2
```

For a client that launches a process directly, use `premisewire archive mcp` with the expanded arguments in the shell function and absolute paths. Stdin is reserved for MCP. The server verifies all inputs before exposing its single read-only tool, `get_brief`. It snapshots **one** publication at startup. It does not poll the database or watch the files.

1. Call `get_brief` with `{}`. Read `structuredContent.claim` and `structuredContent.explanation`. The tool advertises a closed output schema.
2. To compare a claim from a previous check, call the same tool with `{"proposal":"..."}`. Put the canonical JSON text of that claim inside the string. Return values never include raw proposed text. A malformed string yields `invalid`. An extra tool argument or a non-string proposal is a tool input error.
3. To check a newer publication, the host must fetch it and reopen the tool or call the Python API directly. A second call to the same server reuses the original evidence, even if the files have changed.

## What a citation covers

A `premisewire/brief/1` result contains the [assessment](temporal.md), a `claim`, a deterministic `explanation` and a `comparison`. The claim is a compact reference to a check. It cannot establish the truth, freshness or origin of evidence on its own.

| Claim field | Checked value |
| --- | --- |
| `format` | `premisewire/claim/1` |
| `request`, `node` | Host-selected review and target |
| `time` | `now`, meaning the latest publication supplied to this check |
| `revision` | Current positive safe integer, or `null` if the authority was unreachable |
| `decision` | `rely`, `refresh`, `reject` or `wait` |
| `citation` | Lowercase hexadecimal SHA-256 of canonical UTF-8 JSON for `["premisewire/claim/1", acceptance.id, assessment]` |

The assessment binds both times, the authority and archive, the target, the request, the snapshots, revisions and relevant availability. The accepted record ID also binds the original reply. A citation can change even when the same observations still support the recommendation. The citation identifies this **check**, while `assessment.now.same_evidence` compares the **evidence** for the recommendation. When offline, a citation identifies an unavailable assessment and conveys no new observation or clock time.

A proposal uses exactly those seven keys. `time` also accepts `at_acceptance` and `decision` also accepts `abstain` so a reader can diagnose the disagreement. Encode with sorted keys, compact JSON, UTF-8 and at most one final LF. The limit is 512 bytes including that LF. The comparison never copies proposal values into the output.

| Comparison | Meaning |
| --- | --- |
| `absent` | No proposal supplied |
| `matched` | Every field equals the checked claim |
| `mismatch` | Well formed, with unequal field names in sorted `differences` |
| `invalid` | Incomplete, extended, malformed or oversized proposal |

Authenticate the authority and archive, bind the request outside the message and read a consistent current publication. An out-of-date host can still produce an out-of-date answer. Check again when the publication advances. If evidence validation fails, show a check failure and withhold reliance. Never promote a proposed answer to fill the gap. A matching claim grants no authority and verifies no accompanying prose.

See the [replay comparison and measured costs](brief-results.md).
