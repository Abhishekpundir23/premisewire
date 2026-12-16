"""Build an offline comparison of receipt decisions from the actual replay."""

from pathlib import Path

from premisewire import canonical
from premisewire.pilot_report import _integrity

from . import benchmark


def render() -> str:
    page = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    data = canonical(benchmark(details=True)).replace("<", "\\u003c")
    return page.replace("__DATA__", data)


if __name__ == "__main__":
    print(render(), end="")
