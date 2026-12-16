"""A local exploration of model choices and host outcomes after a correction."""

from pathlib import Path

from premisewire import canonical
from premisewire.pilot_report import _integrity

from ..scope.score import load
from ..scope.study import MODELS
from .score import score
from .study import ROOT

COLUMNS = (
    "key",
    "group",
    "anchor",
    "opening",
    "reply",
    "kind",
    "gold",
    "direct",
    "focused",
    "direct_question",
    "focused_question",
)


def render(archive):
    report = score(archive)
    if report["model"] != MODELS["1.7B"]:
        raise ValueError("the explorer requires the primary checkpoint")
    rows = [{key: r[key] for key in COLUMNS} for r in report["rows"] if r["split"] == "heldout"]
    data = canonical(dict(study=report["study"], rows=rows)).replace("<", "\\u003c")
    page = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", data)


if __name__ == "__main__":
    print(render(load(ROOT / "results-1.7B.json")), end="")
