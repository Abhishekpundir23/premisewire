# Reproducing the menu experiment

## Offline analysis

Run from the top of a clean checkout with Python 3.11 or newer. The replay uses the standard library. It reads saved outputs and runs both rule checkers. No model, API key, package installation or GPU is needed.

```sh
export PYTHONPATH=src
python3 -m unittest discover -s tests -p 'test_menu_order*.py' -v
out=$(mktemp -d)
python3 -m experiments.menu_order.analyze --out "$out"
for f in cases.csv layouts.csv summary.json; do
    diff -u "experiments/menu_order/results/$f" "$out/$f"
done
python3 -m experiments.menu_order.figure > "$out/approvals.svg"
diff -u experiments/menu_order/results/approvals.svg "$out/approvals.svg"
```

The tests check archive hashes, prompt identities, both original Qwen layouts, three independent ways of deriving the new reference verdicts, aggregation, controls and replayed files. Recomputing the tables cannot establish the correctness of the English annotations or substitute for collecting new predictions.

## Read the data

* [Original](../transfer/cases.json) and [new](new.json) cases include policy text, source questions, reports, reference labels and expected verdict. The inference prompt has only policy instructions and report data. Source IDs and reference links come from the host.
* [Raw JSON Lines](raw/) begins with a metadata object binding the checkpoint, package versions, candidate token IDs and study fingerprint. Each subsequent line is an array of the SHA-256 digest of the canonical JSON list of ordered prompt texts, token count per variant and score rows. Each score row contains five raw logits in A to E order followed by a Boolean indicating whether the unrestricted next token was one of the five choices.
* Traverse original then new histories in file order. Each history has one direct group and one extraction group per report. Direct rows follow lexicographic order on (meaning shift, letter shift), both zero through four. Report rows always have letter shift zero. The [renderer](design.py) reconstructs every prompt. The [runner](run.py) does not send labels, paths or case IDs to a model.
* The three files ending in `-serial.jsonl` cover the first direct and first extraction group of the first new history of each workflow. The extra `q17-primary.jsonl` covers all 60 new direct questions in standard-letter orders only. These checks repeat observations and are excluded from the main tables.
* [cases.csv](results/cases.csv) has one row per model and history. A suffix like `_20` means meaning shift 2, letter shift 0. The pooled column is a separate decision per history. [layouts.csv](results/layouts.csv) has counts for each method, control, policy and layout. Filter policy to `all` for corpus totals. Do not add these totals to policy rows. False approval rate divides by n minus eligible. True approval rate divides by eligible.
* [summary.json](results/summary.json) contains matched disagreements, frequency diagnostics, the primary interval and serial comparisons. The label counts and unrestricted-token statistics for direct prompts span the full 25 cells. See [the plan](PLAN.md) for the distinction between these diagnostics and the five ordinary orders.

## Collect new predictions on Apple Silicon

The recorded runs used Python 3.12.13 on an Apple M5 with 16 GB of unified memory. The optional commands below download public snapshots (about 4.7 GB total) to a separate cache. Model weights are excluded from this repository. Use a clean environment and preserve the original archives.

```sh
python3.12 -m venv /tmp/menu-study-env
. /tmp/menu-study-env/bin/activate
python -m pip install mlx==0.32.5 mlx-lm==0.32.2 transformers==5.27.1 tokenizers==0.23.3 huggingface-hub==2.7.0
export PYTHONPATH=src
export RUNS=$(mktemp -d)
python - <<'PY'
from pathlib import Path
import os
from huggingface_hub import snapshot_download
from experiments.menu_order.design import MODELS
from experiments.transfer.predict import FILES

for name, spec in MODELS.items():
    files = list(FILES) + (["special_tokens_map.json"] if name == "smol" else [])
    path = snapshot_download(spec["repo"], revision=spec["revision"],
                             allow_patterns=files, token=False,
                             cache_dir=os.environ["RUNS"] + "/cache")
    Path(os.environ["RUNS"], name + ".path").write_text(path)
PY
export HF_HUB_OFFLINE=1
for model in q06 q17 smol; do
    checkpoint=$(cat "$RUNS/$model.path")
    python -m experiments.menu_order.run "$model" "$checkpoint" > "$RUNS/$model.jsonl"
    python -m experiments.menu_order.serial "$model" "$checkpoint" > "$RUNS/$model-serial.jsonl"
done
python -m experiments.menu_order.serial q17 "$(cat "$RUNS/q17.path")" --primary > "$RUNS/q17-primary.jsonl"
python -m experiments.menu_order.analyze --archives "$RUNS" --out "$RUNS/results"
```

The loader checks the full set of named files and a combined digest of their bytes before use. A populated cache with additional files will fail verification. The scoring code checks row counts, prompt order and finite logits. Floating-point kernels, device and software versions can change near-tied decisions. Compare new decisions and scores explicitly rather than expecting byte-identical inference. The saved-data replay is deterministic.
