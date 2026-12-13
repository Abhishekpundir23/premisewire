"""Offline, printable comparison of paired reviews against a supplied reference."""

from importlib.resources import files

from .model import WireError
from .pilot_report import _integrity
from .protocol import canonical


def render_report(report: dict, *, scripted: bool = False) -> str:
    """Present a scored trial without recomputing its metrics or loading external files."""
    if not isinstance(report, dict) or report.get("format") != "premisewire/trial-report/1":
        raise WireError("expected a trial report")
    page = files("premisewire").joinpath("static", "trial_report.html").read_text(encoding="utf-8")
    note = ""
    if scripted:
        if report.get("observed") is not False:
            raise WireError("a scripted report cannot be attested")
        note = "<p><strong>Scripted demonstration.</strong> No human reviews or measured times. The scripts deliberately disagree.</p>"
    page = page.replace("__TRIAL_NOTE__", note)
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    # A job name can contain a script delimiter or even a template marker.
    return page.replace("__TRIAL_DATA__", canonical(report).replace("<", "\\u003c"))
