# Can a second service use the same rules without maintaining its own copy?

Yes for this three-fact release policy. We generated one 429-byte table for each Rego revision. A Python service ran the original policy with Open Policy Agent (OPA). A Node.js service read only the approved table. In each direction they accepted 144 current receipts and rejected all 72 from the old policy, including 39 with the same answers.

A team using one trusted application should first try the direct check. It was the fastest method here. The table is useful when a separate service needs to check a decision without a second handwritten rule file or a local Rego runtime.

## What changed

A rerun can pass every time while replacing the job evidence cited by a reviewer. Revision 2 adds a reason to reopen a review. Over all 27 assignments to `current`, `continuous` and `citation`, only 9 of 108 answers change. The [comparison command](../../docs/decision-table.md) reports exactly three conditions. Over the [72 held-out synthetic histories](../interval/RESULTS.md), 33 decisions change. The other 39 still require new receipts.

Each policy is evaluated twice over the finite domain. The resulting artifact must match an independent digest. For each of the 144 history and revision pairs the raw and prepared tables must agree with each other, a receipt from the source evaluator, the [handwritten Wire rules](../contracts/RESULTS.md) and labels from the underlying jobs. We also compare every generated table cell with the application model. These histories form a designed test set. They do not estimate how often these changes occur in deployment.

| Policy | Rego bytes | Wire bytes | Table bytes | Build, ms | Prepare once, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| v1 | 596 | 477 | 429 | 539.311375 | 0.040417 |
| v2 | 637 | 550 | 429 | 536.295208 | 0.037625 |

Sizes cover only the distributed file, excluding engine, evidence and approval. Each build includes 54 local OPA invocations and hashing the artifact. Preparation validates the digest, headers and all rows. The median of three runs is shown for each setup step.

## Cost per decision

| Method | v1 median, ms | v2 median, ms |
| --- | ---: | ---: |
| Direct trusted Python logic | 0.015083 | 0.015354 |
| Handwritten Wire under a paired approval | 0.645312 | 0.642020 |
| Source through a fresh OPA CLI process | 10.767687 | 10.777625 |
| Table checked and parsed on every read | 0.654104 | 0.643854 |
| Prepared table, fresh evidence and approval checks | 0.596958 | 0.603645 |

We ran Python 3.12.13 on an Apple M5 with OPA v1.23.3. Each method received one warm-up, then three passes over the same 72 histories in rotating method order, or 216 timed decisions per method per revision. Inputs were in memory. We checked every timed result outside the measurement. The direct application trusts the job data and implements the policies in code. It skips feed and policy digest verification. All other paths perform the full local review. No method includes transport, creating a receipt, an independent rebuild, approval work or an external action.

The estimated number of reads to recover setup against starting OPA each time is the ceiling of setup time divided by the difference between the OPA and table medians. Add preparation once for a prepared reader. Both paths yield 54 reads for v1 and 53 for v2. These are local projections. These projections apply only to CLI startup. See the separate service experiment below. Small differences between the table and Wire reader could reflect machine load.

## Reproduce

From a checkout with Python 3.11+ and Node.js 22+, run the deterministic version first. It uses the application model in place of the OPA process.

```sh
export PYTHONPATH=src
python3 -m experiments.tables --details
python3 -m experiments.tables.peers
```

[Prepare OPA](../../integrations/opa/README.md#reproduce-locally), set `opa` to its absolute path and use the same shell. The generated page combines example decisions with your fresh timing results.

```sh
python3 -m experiments.tables --details --opa "$opa"
python3 -m experiments.tables.peers --opa "$opa"
folder="$(mktemp -d)"
python3 -m experiments.tables.cost "$opa" > "$folder/cost.json"
python3 -m examples.table_demo "$folder/cost.json" > "$folder/replay.html"
printf '%s\n' "$folder/replay.html"
```

SHA-256 of the detailed stdout including LF is `f84661a49c8749d23637b9d3c9cd9b06fb997c00e2a8c1b4a23153741369fea9` for the fixture and `db950ea5089736cce829b228e5c6310d0a30f97b56d39bf33a489bfaceb65405` for OPA. Timings vary.

## Keep OPA running

A fresh CLI process per read overstates the cost for a team with an existing OPA service. Run this additional check with the same trusted binary on macOS or Linux.

```sh
python3 -m experiments.tables.service "$opa"
```

The [service benchmark](service.py) starts a local OPA process for each approved revision using a private [Unix socket](https://www.openpolicyagent.org/docs/cli). It uses a persistent HTTP connection to the [Data API](https://www.openpolicyagent.org/docs/rest-api) with the three verified facts. Both paths check the same history, current authorization and exact policy binding. The table performs a local lookup. The service time includes the local HTTP round trip. Both exclude service startup and stamp exchange.

For each method and revision, compare four passes over 72 paired histories. Each history runs first on each method twice. Inspect the medians per pass, the combined median and the 95th percentile. The experiment also measures the cost of generating a table using the running service. Never use the CLI setup estimates above for this path.

On the same machine and software versions as above, the medians and nearest-rank 95th percentiles were as follows. Each row covers 288 checked decisions per method.

| Revision | OPA median, ms | Prepared median, ms | OPA p95, ms | Prepared p95, ms | Generate via service, ms | Prepare, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| v1 | 0.684563 | 0.566562 | 0.978875 | 0.892167 | 4.637500 | 0.020459 |
| v2 | 0.682771 | 0.572208 | 0.999291 | 0.902000 | 4.925000 | 0.022166 |

The observed median gap was about 0.11–0.12 ms per decision. This includes the cost of crossing the process boundary. Both paths use PremiseWire to verify the inputs. It would be misleading to interpret this as a general engine speed comparison.

The result is specific to two small rules, serial requests and one host. Use the same evidence and approval costs when comparing with an existing application. A service that already checks this evidence may have little to gain by changing how the rule itself is evaluated.

## Boundaries

Two passes cannot establish determinism or detect every undeclared input. Only use trusted, self-contained policies over these facts. Every additional ternary fact triples the number of rows. A digest cannot prove correct compilation, authenticate an issuer or protect against withdrawal after verification. See the [operating limits](../../docs/decision-table.md#operating-limits).
