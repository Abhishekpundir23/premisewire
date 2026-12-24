"""Draw the five prespecified direct comparisons from layouts.csv without plotting dependencies."""

import csv
from pathlib import Path

from .design import ROOT

INK = "#112f3b"
GRAY = "#48606a"
RED = "#b74423"
GREEN = "#067060"


def render(source: Path):
    with source.open(encoding="utf-8") as f:
        rows = {
            (r["model"], int(r["meaning_shift"])): r
            for r in csv.DictReader(f)
            if r["letter_shift"] == "0"
            and r["policy"] == "all"
            and r["corpus"] == "new"
            and r["arm"] == "direct"
        }
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 510" role="img" aria-labelledby="title desc">',
        '<title id="title">Approvals across five answer orders</title>',
        '<desc id="desc">Of 45 unsupported requests, Qwen3 1.7B approved none in order 0 and all in order 2. It also went from zero to all 15 valid approvals. Counts for three models appear below.</desc>',
        '<rect width="1000" height="510" fill="#fafbf8"/>',
        '<g font-family="Arial, sans-serif" fill="#112f3b">',
    ]

    def label(x, y, t, size=16, color=INK, weight=400):
        parts.append(
            f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}">{t}</text>'
        )

    label(32, 44, "The same 60 histories, five answer orders", 29, weight=700)
    label(
        33,
        73,
        "Direct decisions on new policies. The letter above each column means “supported”.",
        17,
        GRAY,
    )
    for m, letter in enumerate("AEDCB"):
        left = 274 + 140 * m
        label(left, 112, f"{m}   /   {letter}", 17, weight=700)
    for j, (key, name) in enumerate(
        [("q17", "Qwen3 1.7B"), ("q06", "Qwen3 0.6B"), ("smol", "SmolLM2 1.7B")]
    ):
        top = 125 + j * 112
        parts.append(f'<path d="M32 {top}h935" stroke="#ccd6d7"/>')
        label(33, top + 26, name, 18, weight=700)
        for k, (field, caption, color, n) in enumerate(
            [
                ("false_approvals", "False approvals / 45", RED, 45),
                ("true_approvals", "Valid approvals / 15", GREEN, 15),
            ]
        ):
            y = top + 55 + 30 * k
            label(33, y, caption, 16, color)
            for m in range(5):
                x = 274 + 140 * m
                v = int(rows[key, m][field])
                for w, fill in [(88, "#e2e8e6"), (v * 88 / n, color)]:
                    parts.append(
                        f'<rect x="{x}" y="{y - 12}" width="{w:.2f}" height="12" fill="{fill}"/>'
                    )
                label(x + 95, y, v, 16, weight=700)
    label(
        33,
        487,
        "Each bar shows the fraction of its own group approved. The five columns reuse the same histories.",
        16,
        GRAY,
    )
    return "\n".join([*parts, "</g></svg>", ""])


if __name__ == "__main__":
    print(render(ROOT / "results" / "layouts.csv"), end="")
