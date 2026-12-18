# Can an assistant tell which value came next?

**Use the [host reader](../../docs/review-direction.md) to fill a historical field.** Naming the two values helped Qwen3 1.7B pass both directions in both key orders on 3 of 18 held-out status pairs. With positional arrays it got both directions right on 0 of 18. Moving the `after` key changed correctness on 10 of 36 questions. Even when the host removed the earlier value, this model answered `true` on all six verified receipt expiries.

The [plan](PLAN.md), cases, prompts, scorer and Python and Node.js readers were committed as `fa0e2e076a5c9332069220f0247963fc08430ce5` before inference. We used a clean export and two local Qwen3 MLX 4-bit checkpoints. Each answered 256 independent questions once, in the frozen order. There were no retries, prompt changes or truncated answers.

## Held-out build status

An example asks what came immediately after a change from `supported` to `refuted`. Its twin swaps the two labels and keeps the ID and revision. A pair succeeds only if both answers are correct. Each order below has the same 36 questions. Earlier counts replies equal to the old value, including coincidences when the old value was hidden. Other is a third valid status. Invalid includes extra formatting and words from the wrong vocabulary.

| Model | Change in the record | Correct | Earlier | Other | Invalid | Both directions / 18 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B | Array | 18 | 17 | 0 | 1 | 0 |
| 1.7B | Before first | 21 | 9 | 5 | 1 | 3 |
| 1.7B | After first | 27 | 7 | 2 | 0 | 9 |
| 1.7B | After alone | 35 | 1 | 0 | 0 | 17 |
| 0.6B | Array | 2 | 4 | 0 | 30 | 0 |
| 0.6B | Before first | 23 | 13 | 0 | 0 | 5 |
| 0.6B | After first | 23 | 13 | 0 | 0 | 5 |
| 0.6B | After alone | 14 | 0 | 0 | 22 | 2 |

The primary comparison asks for two correct responses on the array and four on the named representation, covering both key orders. Each column below counts the same matched pairs. Because the array never passed a pair, each individual order's successes in the table above are also its wins over the array, with zero losses.

| Model | Both formats | Array only | Both named orders only | Neither | Correctness flips / 36 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B | 0 | 0 | 3 | 15 | 10 |
| 0.6B | 0 | 0 | 5 | 13 | 0 |

The larger checkpoint cleared the predeclared threshold for considering named fields in an optional model view. Both orders reduced earlier-value replies without raising invalid counts. This leaves 15 failed pairs. Keep the existing array encoding on the wire. On the smaller checkpoint both named orders increased earlier-value replies from 4 to 13, even as invalid replies dropped from 30 to zero.

Two observations deserve further testing. All three larger-model successes involved `supported` and `refuted`. All five smaller-model successes involved `refuted` and `unknown`. There was no shared winning pair. At revision 10 on `nd17ca5f3a3dc`, the larger model answered `supported` to every presentation of the failure, even when it saw only `{"after":"refuted"}`. This behavior cannot be explained solely by selecting the wrong array element. The study does not isolate a cause.

## Receipt checks

An original receipt can expire only once in the verified history. Each held-out block therefore has one verified `true` to `false` expiry and one artificial `false` to `true` mirror. The latter tests reading order only. Each cell below counts **correct / earlier / invalid** among six replies. No model got both directions of any receipt pair right in any format.

| Model | Format | Verified expiries | Artificial mirrors |
| --- | --- | ---: | ---: |
| 1.7B | Array | 0 / 6 / 0 | 6 / 0 / 0 |
| 1.7B | Before first | 0 / 4 / 2 | 6 / 0 / 0 |
| 1.7B | After first | 0 / 6 / 0 | 6 / 0 / 0 |
| 1.7B | After alone | 0 / 6 / 0 | 6 / 0 / 0 |
| 0.6B | Array | 0 / 0 / 6 | 0 / 4 / 2 |
| 0.6B | Before first | 5 / 0 / 1 | 0 / 6 / 0 |
| 0.6B | After first | 5 / 0 / 1 | 0 / 5 / 1 |
| 0.6B | After alone | 4 / 0 / 2 | 0 / 0 / 6 |

Python and Node.js returned the designated result on all 64 inputs, including the two development blocks. Of these, 48 status changes and eight expiries were checked against synthetic job histories. The other eight were artificial mirrors. The direct readers select the typed value without inference. They rely on a trusted host for verification.

## Development and token use

In array, before-first, after-first and after-alone order, the larger model answered 6, 6, 5 and 12 of 12 development status questions correctly. The smaller model answered 0, 6, 8 and 5. Neither passed a status pair across both key orders. On two development expiries the larger model scored 0 in every format and the smaller scored 0, 2, 2 and 2. On two artificial mirrors the larger scored 2 and the smaller 0 in every format.

Each row covers 64 inputs, including both splits, all fields and the mirrors. Bytes cover only compact UTF-8 records. Input tokens include the instruction and chat framing and were identical across checkpoints. Output totals include terminal tokens counted by the runner.

| Format | Record bytes | Input tokens per model | 1.7B generated | 0.6B generated |
| --- | ---: | ---: | ---: | ---: |
| Array | 5,384 | 7,876 | 128 | 204 |
| Before first | 6,472 | 8,148 | 131 | 153 |
| After first | 6,472 | 8,148 | 140 | 151 |
| After alone | 5,296 | 7,876 | 143 | 179 |

These are repeated synthetic syntax tests with three status labels, two boolean values, one prompt and six held-out revisions. They cannot estimate field accuracy on customer data, runtime cost or general model ability. The [earlier report task](../retelling/RESULTS.md) asked for a revision, vocabulary conversion and a separate judgment about current status. Its scores are not directly comparable.

## Reproduce

With the private synthetic prediction archives in `$RESULTS`, run from the repository root on Python 3.11–3.14. Open `direction.html` locally. Choose a field and pair to see both exact input records and unedited answers.

```sh
export PYTHONPATH=src
for size in 0.6B 1.7B; do
  python3 -m experiments.direction.score "$RESULTS/direction-$size.json" --details
done
python3 -m experiments.direction.explorer "$RESULTS/direction-0.6B.json" "$RESULTS/direction-1.7B.json" > direction.html
```

For a separate inference run, use a clean export of the design commit, the [pinned environment](PLAN.md#execution-and-scoring), local snapshots in `$SMALL` and `$LARGE` and a new output directory. Scoring and the explorer can then run from this version. The scorer checks the study fingerprint and archive structure. Compare the file digests separately to identify these particular predictions. Runtime or hardware changes may affect generation.

```sh
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=src
RESULTS="$(mktemp -d)"
python3 -m experiments.direction.predict 0.6B "$SMALL" > "$RESULTS/direction-0.6B.json"
python3 -m experiments.direction.predict 1.7B "$LARGE" > "$RESULTS/direction-1.7B.json"
```

| SHA-256 | Digest |
| --- | --- |
| Study | `cbc1fbd24e347d6e19e4e209072686e31ca083d5ab5dab410811c44f3d870445` |
| 0.6B archive | `b9af65ffc41a777406656083491ad7241337d3908faaf056ec59b42f91f71e1e` |
| 1.7B archive | `70b3c21c9f2baf51459acdef625784893a1b61bd56c00cd5773f154766ed0c02` |
