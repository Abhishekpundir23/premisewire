"""Standalone, printable view of an evaluated release pilot."""

from base64 import b64encode
from hashlib import sha256
from importlib.resources import files

from .model import WireError
from .protocol import canonical


def _integrity(template: str, tag: str) -> str:
    """Authorize exactly one fixed inline block, independently of report data."""
    body = template.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
    return "sha256-" + b64encode(sha256(body.encode()).digest()).decode("ascii")


def render_report(report: dict) -> str:
    """Embed a validated pilot report as inert JSON, never as HTML or JavaScript."""
    if not isinstance(report, dict) or report.get("format") != "premisewire/pilot-report/1":
        raise WireError("expected a pilot report")
    page = files("premisewire").joinpath("static", "pilot_report.html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    # Replace data last. A job name can itself contain template markers or delimiters.
    return page.replace("__PILOT_DATA__", canonical(report).replace("<", "\\u003c"))
