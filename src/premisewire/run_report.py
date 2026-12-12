"""Render one validated comparison as a self-contained, printable document."""

from html import escape
from importlib.resources import files
from string import Template


def _text(value) -> str:
    return escape(str(value))


def _label(status: str, conclusion: str | None) -> str:
    if status == "completed":
        return _text(conclusion or "no conclusion").replace("_", " ").capitalize()
    return _text(status).replace("_", " ").capitalize()


def _badge(state: str, label: str) -> str:
    return f'<span class="badge {_text(state)}">{label}</span>'


def _job(job: dict) -> str:
    badge = _badge(job["state"], _label(job["status"], job["conclusion"]))
    if job["id"] is None:
        return badge
    return f"{badge}<small>Job <code>{_text(job['id'])}</code></small>"


def _row(name: str, old: dict, new: dict, revisit: bool) -> str:
    if not revisit:
        reason = "Unchanged"
    elif new["id"] is None:
        reason = "Missing now"
    elif old["id"] is None:
        reason = "Now reported"
    elif old["state"] != new["state"]:
        reason = "Result changed"
    elif (old["status"], old["conclusion"]) != (new["status"], new["conclusion"]):
        reason = "Status updated"
    else:
        reason = "New job ID"
    action = "revisit" if revisit else ""
    if revisit:
        reason = "Revisit · " + reason
    return (
        f'<tr class="{action}"><th scope="row"><bdi>{_text(name)}</bdi></th>'
        f'<td data-label="Before">{_job(old)}</td>'
        f'<td data-label="After">{_job(new)}</td>'
        f'<td data-label="Evidence">{reason}</td></tr>'
    )


def _explanation(result: dict) -> str:
    if not result["verdict_changed"]:
        return ""
    change = result["explanation"]
    groups = []
    for names in change["sets"]:
        items = " + ".join(f"<code><bdi>{_text(name)}</bdi></code>" for name in names)
        groups.append(f"<li>{items}</li>")
    qualifier = " Each group uses the fewest changes possible." if change["minimum"] else ""
    limit = ""
    if change["truncated"] and change["total"] is not None:
        limit = f" Showing {len(groups)} of {_text(change['total'])} groups."
    return (
        '<section class="why"><h2>Which changes explain the verdict?</h2>'
        "<p>Each line is a hypothetical change to the earlier checks. Replacing only the "
        "listed results with their later values would give the new verdict."
        f"{qualifier}{limit}</p><ul>{''.join(groups)}</ul></section>"
    )


def _attempt(label: str, data: dict) -> str:
    verdict = _badge(data["status"], _text(data["status"]).capitalize())
    overall = _label(data["run_status"], data["run_conclusion"])
    return (
        f"<div><h2>{label} · Attempt {_text(data['attempt'])}</h2>{verdict}"
        f"<p>Whole workflow · {overall}</p></div>"
    )


def _identifiers(label: str, data: dict) -> str:
    return (
        f"<h3>{label}</h3><dl>"
        f"<dt>Snapshot</dt><dd><code>{_text(data['snapshot'])}</code></dd>"
        f"<dt>Fingerprint</dt><dd><code>{_text(data['fingerprint'])}</code></dd></dl>"
    )


def _headline(result: dict) -> str:
    jobs = result["after"]["jobs"]
    failed, unresolved = result["blockers"], result["unresolved"]
    if len(failed) > 1:
        return f"{len(failed)} required jobs failed."
    if failed:
        action = "timed out" if jobs[failed[0]]["conclusion"] == "timed_out" else "failed"
        return f"<bdi>{_text(failed[0])}</bdi> {action}."
    if len(unresolved) > 1:
        return f"{len(unresolved)} required jobs remain unresolved."
    if unresolved:
        name = unresolved[0]
        label = f"<bdi>{_text(name)}</bdi>"
        if jobs[name]["status"] == "missing":
            return f"This attempt has no result for {label}."
        return f"The result for {label} remains unresolved."
    return "All required jobs passed."


def render_report(result: dict) -> str:
    """Format compare_runs output without including raw workflow data or links."""
    before, after = result["before"], result["after"]
    jobs = after["jobs"]
    revisit = set(result["revisit"])
    rows = [
        _row(name, before["jobs"][name], jobs[name], name in revisit)
        for name in sorted(jobs, key=lambda key: (key not in revisit, key))
    ]
    if result["receipt_current"]:
        receipt, reason = "Current", "The recorded evidence still matches."
    elif result["kind"] == "rerun":
        receipt, reason = "Stale", "The earlier receipt belongs to a different attempt."
    else:
        receipt, reason = "Stale", "The recorded evidence changed."

    template = files("premisewire").joinpath("static", "run-report.html")
    return Template(template.read_text(encoding="utf-8")).substitute(
        repository=_text(after["repository"]),
        workflow=_text(after["workflow_id"]),
        run=_text(after["run_id"]),
        sha=_text(after["sha"]),
        kind={"rerun": "Rerun", "update": "Same attempt", "replay": "Replay"}[result["kind"]],
        summary=_headline(result),
        before=_attempt("Before", before),
        after=_attempt("After", after),
        receipt=receipt,
        reason=reason,
        revisit=len(revisit),
        pending=len(result["unresolved"]),
        rows="\n".join(rows),
        explanation=_explanation(result),
        identifiers=_identifiers("Before", before) + _identifiers("After", after),
    )
