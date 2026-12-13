"""Render the selected observations as a standalone, unlabelled review worksheet."""

from importlib.resources import files

from .model import WireError
from .pilot_report import _integrity
from .protocol import canonical


def _observations(sheet: dict) -> dict:
    """Project only the named jobs and raw fields, even if extra metadata is present."""
    if not isinstance(sheet, dict) or sheet.get("format") != "premisewire/pilot-sheet/1":
        raise WireError("expected a pilot worksheet")
    view = {
        k: sheet[k] for k in ("format", "pilot", "repository", "workflow_id", "required", "scope")
    }
    view["cases"] = []
    for case in sheet["cases"]:
        item = {k: case[k] for k in ("id", "run_id", "sha")}
        for stage in ("before", "after"):
            observation = case[stage]
            jobs = {
                name: {k: observation["jobs"][name][k] for k in ("id", "status", "conclusion")}
                for name in view["required"]
            }
            item[stage] = {"attempt": observation["attempt"], "jobs": jobs}
        view["cases"].append(item)
    return view


def render_sheet(sheet: dict) -> str:
    """Render pilot_sheet output without a server, external assets or prefilled answers."""
    try:
        data = canonical(_observations(sheet)).replace("<", "\\u003c")
    except (KeyError, TypeError) as exc:
        raise WireError("malformed pilot worksheet") from exc
    page = files("premisewire").joinpath("static", "pilot_sheet.html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__SHEET_DATA__", data)
