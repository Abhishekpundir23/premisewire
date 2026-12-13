"""Build a standalone reviewer session from one assigned trial task."""

from importlib.resources import files
from string import Template

from .model import WireError
from .pilot_report import _integrity
from .protocol import canonical
from .trial import response_template, resume_responses


def _visible(task: dict) -> dict:
    """Include only this reviewer's raw observations and assigned suggestions."""
    if not isinstance(task, dict) or task.get("format") != "premisewire/trial-task/1":
        raise WireError("expected a trial task")
    keys = (
        "format",
        "design",
        "reviewer",
        "scope",
        "repository",
        "workflow_id",
        "required",
        "digest",
    )
    view = {key: task[key] for key in keys}
    view["cases"] = []
    for case in task["cases"]:
        item = {key: case[key] for key in ("id", "run_id", "sha", "method")}
        for stage in ("before", "after"):
            raw = case[stage]
            jobs = {
                name: {key: raw["jobs"][name][key] for key in ("id", "status", "conclusion")}
                for name in view["required"]
            }
            item[stage] = dict(attempt=raw["attempt"], jobs=jobs)
        if case["method"] == "assisted":
            fields = ("status", "receipt_current", "revisit", "blockers", "unresolved")
            item["suggestion"] = {key: case["suggestion"][key] for key in fields}
        elif case["method"] == "manual" and case["suggestion"] is None:
            item["suggestion"] = None
        else:
            raise WireError("unexpected method or suggestion on manual case")
        view["cases"].append(item)
    return view


def render_task(task: dict, *, resume: dict | None = None) -> str:
    """Render one assigned task, optionally restoring this reviewer's recorded attempts."""
    try:
        visible = _visible(task)
        if resume is None:
            response_template(visible)  # Check the task digest after projection.
            prior = None
        else:
            prior = resume_responses(visible, resume)["responses"]
    except (KeyError, TypeError) as exc:
        raise WireError("malformed trial task") from exc
    page = files("premisewire").joinpath("static", "trial_task.html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    # Substitute both inert JSON blocks at once. Job names may contain template markers.
    return Template(page).substitute(
        task=canonical(visible).replace("<", "\\u003c"),
        prior=canonical(prior).replace("<", "\\u003c"),
    )
