"""Static, printable archive review. Only generated labels and checked positions are displayed."""

from .build_refresh import _LABELS

_HEADINGS = {
    "current": ("Still current", "The saved answer holds."),
    "replaced": ("Superseded", "Use the newer record."),
    "changed": ("Check interrupted", "Check again before relying on this answer."),
    "withdrawn": ("Access withdrawn", "The earlier answer is historical."),
    "recaptured": ("New observations", "Compare the new captures first."),
    "unavailable": ("Record unavailable", "The earlier answer is unconfirmed."),
}


def _finding(doc):
    if doc is None:
        return """<section><h2>No current finding</h2>
        <p>The saved result stays in the review history. This page withholds it
        because the check could not establish a current answer.</p></section>"""
    q = doc["question"]
    i, j = q["jobs"]
    start, end = q["interval"]
    relation = {
        "before": f"Job {i} was saved before job {j}.",
        "after": f"Job {i} was saved after job {j}.",
        "together": f"Jobs {i} and {j} were saved together.",
        None: "A first save is missing for one or both jobs.",
    }[doc["answer"]]
    revised = doc["updated"]
    title = {
        "same": "The evidence histories match.",
        "different": "The evidence histories differ.",
        "uncertain": "The evidence is inconclusive.",
    }[revised["evidence"]]
    return f"""<section>
    <div class="kicker">Evidence at this check</div>
    <h2>{title}</h2>
    <p>{relation} The lookup covers the {q["side"]} worker after capture {start}
    through capture {end}.</p>
    <dl>
    <div><dt>Left histories</dt><dd>{revised["left"]:,}</dd></div>
    <div><dt>Right histories</dt><dd>{revised["right"]:,}</dd></div>
    <div><dt>In common</dt><dd>{revised["shared"]:,}</dd></div>
    </dl>
    <p class="note">Counts show possible save orders. A shared history alone
    cannot prove a match if either worker could have followed a different one.</p>
    </section>"""


def _page(result):
    tag, heading = _HEADINGS[result["status"]]
    accent = "checked" if result["current"] is not None else "withheld"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{tag} · PremiseWire archive review</title>
<style>{_STYLE}</style></head>
<body class="{accent}"><main>
<header><strong>PremiseWire</strong><span>Archive review</span></header>
<div class="banner"><div class="kicker">{tag}</div>
<h1>{heading}</h1><p>{_LABELS[result["status"]]}</p></div>
{_finding(result["current"])}
<footer><strong>Read-only snapshot</strong>
<p>The original answer is unchanged. This page does not update automatically.
Run the check again after a change to evidence or access. This check does not authorize a release.</p>
</footer>
</main></body></html>
"""


_STYLE = """
*{box-sizing:border-box}
body{margin:auto;background:#f4f6f3;color:#123934;
font:normal 16px/1.54 system-ui,sans-serif;--accent:#075f4f;--wash:#e2f2e9}
.withheld{--accent:#804222;--wash:#fff2e3}
main{max-width:50rem;margin:auto;padding:clamp(16px,5vw,44px)}
header{display:flex;align-items:baseline;gap:8px 24px;flex-wrap:wrap;padding-bottom:18px}
header strong{font-size:1.35rem;letter-spacing:-.055em}
header span,.note,footer{font-size:.9rem;color:#425c56}
.kicker,dt{text-transform:uppercase;font-size:.75rem;font-weight:700;letter-spacing:.1em}
.banner,section{padding:clamp(18px,4vw,34px);overflow-wrap:anywhere}
.banner{color:var(--accent);background:var(--wash);border:1px solid var(--accent);
border-radius:16px 16px 0 0}
h1,h2{font:normal clamp(32px,5vw,48px)/1.08 Georgia,serif;letter-spacing:-.04em;margin:10px 0}
h2{font-size:clamp(26px,4vw,36px)}
p{margin:.6em 0 0}
section{background:white;border:1px solid #c9d9d2;border-top:none;border-radius:0 0 16px 16px}
section .kicker{color:#44665f}
dl{margin:1.5rem 0 1rem;padding-top:1rem;border-top:1px solid #c9d9d2;
display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(min(100%,10rem),1fr))}
dd{margin:0;font-size:1.35rem;line-height:1.35;font-variant-numeric:tabular-nums;font-weight:600}
footer{padding:1.25rem 0}
@media print{body{background:white}main{padding:0}section{break-inside:avoid}}
"""
