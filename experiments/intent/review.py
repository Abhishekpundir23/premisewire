"""A local review exercise that keeps the proposals hidden until the caller chooses."""

from pathlib import Path

from premisewire import canonical
from premisewire.pilot_report import _integrity

from ..scope.score import load
from ..scope.study import MODELS
from .score import score
from .study import ROOT


def render(archive):
    """Derive every displayed answer from the same validated primary schedule."""
    report = score(archive)
    if report["model"] != MODELS["1.7B"]:
        raise ValueError("the review requires the registered primary checkpoint")
    columns = ("key", "group", "text", "gold", "menu", "fields", "bits", "rule")
    rows = [{k: row[k] for k in columns} for row in report["rows"] if row["split"] == "heldout"]
    payload = canonical(dict(study=report["study"], rows=rows)).replace("<", "\\u003c")
    page = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", payload)


if __name__ == "__main__":
    print(render(load(ROOT / "results-1.7B.json")), end="")
