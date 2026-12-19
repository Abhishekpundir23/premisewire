# Compare release decisions with Open Policy Agent

For a team that already has verified build facts, a [Rego policy](release.rego) can express all four questions in this replay. [Open Policy Agent](https://www.openpolicyagent.org/docs) (OPA) v1.23.3, PremiseWire and the direct application lookup agreed on **288 of 288 decisions** across 72 authorized synthetic histories. The results included 75 supported, 153 refuted, 36 unknown and 24 conflicting answers. Those 72 histories reduced to just eight distinct combinations of the three input facts.

## Send the same policy to a service without OPA

[Build and check a table](../../docs/decision-table.md) with the [compiler](compile_table.py). The destination needs independently approved digests and the original evidence. [Compare the local costs](../../experiments/tables/RESULTS.md) before choosing this approach. It covers only trusted, deterministic release rules over the three declared facts.

## Verify a handoff across engines

The [review contract guide](../../docs/review-contract.md) walks through a local policy preflight and a two-way exchange with the [Python CLI adapter](adapter.py). The [paired study](../../experiments/contracts/RESULTS.md) includes both v1 and [v2](release_v2.rego), an interrupted delivery and a rule substitution that leaves today's answers unchanged. The adapter is optional. It executes trusted, self-contained Rego locally and provides no sandbox for untrusted policies.

## What the engines decide

The [runner](replay.py) uses the held-out [interval histories](../../experiments/interval/corpus.py). It compares the queue with an [application lookup](../../experiments/policy_queue/fixtures.py) over raw job records. It checks three interval facts against the labels from the original exports and sends only those facts to OPA through standard input. The host withholds all six restricted histories before constructing the Rego input.

| Question | Support | Refutation |
| --- | --- | --- |
| `review.required` | A failure occurred | Checks passed throughout |
| `release.approved` | Checks pass now | A failure occurred |
| `citation.reusable` | The original proof still matches | The proof changed |
| `rerun.required` | Checks fail now | Checks pass now |

The [Rego rules](https://www.openpolicyagent.org/docs/policy-language) explicitly map both signs to `conflict` and neither sign to `unknown`. A recovered failure supports release on the current result and refutes it on the history. This produces a conflict in all 24 recovered histories. These are test rules. No outcome authorizes a deployment.

This comparison covers the four statuses for each history in order. It measures neither relative speed nor the cost of obtaining trustworthy evidence. Rego receives verified facts from the host. The replay does not compare grant changes, evidence validation, rule traces or cross-service delivery in OPA. A team evaluating PremiseWire alongside an existing policy engine should test whether checking the evidence and decisions across services solves a problem in its own workflow.

## Reproduce locally

Use a trusted OPA v1 executable outside the checkout. OPA is optional for the project and its test suite. The following one-time download is for macOS on Apple silicon. For other platforms, select the appropriate executable and SHA-256 file from the [v1.23.3 release](https://github.com/open-policy-agent/opa/releases/tag/v1.23.3).

```sh
set -e
d="$(mktemp -d)"
opa="$d/opa_darwin_arm64"
url="https://github.com/open-policy-agent/opa/releases/download/v1.23.3/opa_darwin_arm64"
curl --fail --location --output "$opa" "$url"
printf '%s  %s\n' 25bb390076004088c21f5f8ecf99ff75f3d7510a208217301d8d009bc7d384f1 "$opa" | shasum -a 256 -c -
chmod u+x "$opa"
```

From the repository root, use Python 3.11 through 3.14. The [OPA CLI](https://www.openpolicyagent.org/docs/cli) and Python replay run locally with the prepared binary. The runner fails on a missing answer, changed decision or unexpected history count.

```sh
"$opa" version
"$opa" check --strict integrations/opa/release.rego
PYTHONPATH=src python3 -m integrations.opa.replay "$opa"
```

All four Python versions returned the same summary.

```json
{"histories":72,"matched":288,"status":{"conflict":24,"refuted":153,"supported":75,"unknown":36},"withheld":6}
```
