# How much work moves to the receiver?

A release desk has seen eight observations of 16 jobs. One more job finishes. Sending the changed job took **319 response bytes**, compared with 2,806 for the latest complete capture and 20,444 for the full history. Both incremental approaches used a 188-byte acknowledgement. A compressed full response was 1,847 bytes.

The local timing favors a full feed when the collector already has a checked history in memory. Preparing that response only serializes the history. Constructing either incremental response calls a public API that revalidates the collector’s history and matches the acknowledgement. The receiver still needs to verify its cache and check all transitions before publishing. [The receiver test](../../tests/test_run_patch.py) counts one receipt reconstruction per available observation within a call, including previously cached observations. Every new call verifies its inputs again.

## Local measurements

The first column gives the number of required jobs, the number of prior captures and the number of jobs changed in the update. Each earlier capture completed one job. The last workload finishes the workflow after all required jobs passed. The request column counts the acknowledged head sent to the collector. A full transfer needs no head. The other byte columns show two alternative response sizes.

| Jobs / prior / changed | Method | Head bytes | JSON bytes | zlib bytes | Send ms | Receive ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2 / 1 / 1 | full | 0 | 1852 | 689 | 0.011 | 0.594 |
| 2 / 1 / 1 | delta | 188 | 1126 | 595 | 0.328 | 0.614 |
| 2 / 1 / 1 | patch | 188 | 322 | 227 | 0.326 | 0.598 |
| 16 / 1 / 1 | full | 0 | 4085 | 777 | 0.022 | 1.865 |
| 16 / 1 / 1 | delta | 188 | 2239 | 712 | 1.631 | 1.901 |
| 16 / 1 / 1 | patch | 188 | 319 | 233 | 1.615 | 1.861 |
| 16 / 8 / 1 | full | 0 | 20444 | 1847 | 0.091 | 6.839 |
| 16 / 8 / 1 | delta | 188 | 2806 | 1019 | 6.610 | 7.010 |
| 16 / 8 / 1 | patch | 188 | 319 | 236 | 6.578 | 6.967 |
| 16 / 8 / 8 | full | 0 | 21025 | 2216 | 0.094 | 6.776 |
| 16 / 8 / 8 | delta | 188 | 3387 | 1282 | 6.537 | 6.944 |
| 16 / 8 / 8 | patch | 188 | 545 | 266 | 6.535 | 6.899 |
| 16 / 16 / 0 | full | 0 | 43965 | 3009 | 0.183 | 11.966 |
| 16 / 16 / 0 | delta | 189 | 3388 | 1280 | 11.770 | 12.268 |
| 16 / 16 / 0 | patch | 189 | 293 | 219 | 11.812 | 12.177 |

The [benchmark](cost.py) rotated the order of the three methods over 15 rounds per workload, using 225 fresh local SQLite databases on one Mac. Python 3.12.13, SQLite 3.53.4, zlib 1.2.12, PremiseWire 0.43.0. Each receive time covers one advance on a database that already holds the correct prefix. The receiver starts with serialized cache bytes in memory. All three methods must publish the expected digest at the expected revision. The table gives medians of individual calls, with timing and size measured separately.

JSON sizes use canonical UTF-8 without a newline. Each zlib measurement compresses one response independently at the default level. Timing excludes compression, creating the database, preparing the cached bytes and acknowledgement, network latency, request framing, digest distribution and permission checks. The [two-desk study](RESULTS.md) measures review control messages separately. Local timing differences of a few tenths of a millisecond here cannot predict a deployment.

## Reproduce

Run from the checkout. The first command prints the table. The second records every timing and the runtime versions. Timings will vary.

```sh
PYTHONPATH=src python3 -m experiments.renewals.cost
PYTHONPATH=src python3 -m experiments.renewals.cost --details
```
