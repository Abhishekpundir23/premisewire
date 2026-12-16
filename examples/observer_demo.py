"""Print an offline replay of an out-of-order GitHub checks review."""

from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.clarify import clarification_reply
from premisewire.github import compare_runs
from premisewire.observer import RunObserver, build_feed
from premisewire.pilot_demo import demo_plan
from premisewire.pilot_report import _integrity
from premisewire.tracked import TrackedTurnStore

_CASE = "paintbox"
_DELIVERIES = (
    (1, "The first checks pass", "A reviewer saves the receipt for Build and Tests."),
    (2, "Tests fail on the rerun", "The failure replaces the pass while a request is open."),
    (
        1,
        "The first pass arrives again",
        "This older delivery can hide a failure. Check which view still shows the failed test.",
    ),
    (
        2,
        "The failed result repeats",
        "The reviewer needs a new request only if the published evidence changed.",
    ),
    (
        4,
        "One delivery goes missing",
        "R4 includes the R3 outage and a new pass. Both required checks pass on attempt 3. "
        "The optional Docs job fails, so the whole workflow still fails.",
    ),
    (
        5,
        "The collector reports an outage",
        "The collector can no longer confirm the pass. Both workers close their requests "
        "and withhold the answer.",
    ),
    (
        4,
        "An old pass arrives during the outage",
        "The R4 pass predates the outage. It cannot establish that the collector is back.",
    ),
    (
        6,
        "The collector confirms the same pass",
        "R6 contains the same checks as R4. The outage in between makes this a new observation.",
    ),
    (
        5,
        "The outage notice arrives late",
        "A delayed outage can also hide a valid pass. The reviewer still needs the new receipt.",
    ),
)


def _question(store, original, capture, step):
    """Open a real request before the next delivery. Confirmation follows delivery."""
    if capture is None:
        return None
    key = dict(session="review", turn=f"check-{step}")
    question = store.issue(
        **key,
        case_id=_CASE,
        revision=store.head(case_id=_CASE)["revision"],
        baseline=original["fingerprint"],
        observed=capture["fingerprint"],
        anchor="status",
        mode="direct",
        grant="both",
        expires_at=200,
    )

    def finish(latest):
        return store.finish(
            clarification_reply(question, "both"),
            **key,
            confirmed="both",
            load=lambda: (original, capture),
            latest=lambda: latest,
        )

    return finish


def _source(original, sample, digest):
    view = None
    if sample is not None:
        fields = compare_runs(original, sample)
        view = dict(status=sample["status"], receipt_current=fields["receipt_current"])
    return dict(
        attempt=sample and sample["attempt"],
        fingerprint=sample and sample["fingerprint"],
        digest=digest,
        view=view,
    )


def records():
    """Collect the history once, then replay the same deliveries through two SQLite stores."""
    cases = {c["id"]: c for c in demo_plan()["cases"]}
    earlier, later = cases["run-08-1"], cases["run-08-2"]
    first, failure, recovered = earlier["before"], earlier["after"], later["after"]
    samples = [first, failure, None, recovered, None, recovered]
    # In this simulation the trusted collector supplies the pins separately before transport.
    feeds = [build_feed(case_id=_CASE, samples=samples[:i]) for i in range(1, len(samples) + 1)]
    source = [_source(first, f["samples"][-1], f["digest"]) for f in feeds]
    packets = [canonical(f) for f in feeds]
    steps = []
    with TemporaryDirectory() as folder:
        path = Path(folder) / "checked.db"
        checked = TrackedTurnStore.create(path, clock=lambda: 100)
        observer = RunObserver(path)
        arrival = TrackedTurnStore.create(Path(folder) / "arrival.db", clock=lambda: 100)
        pending = dict(arrival=None, checked=None)
        newest = previous = 0
        for step, (received, title, story) in enumerate(_DELIVERIES, 1):
            newest = max(newest, received)
            latest = source[newest - 1]["fingerprint"]
            result = observer.apply(
                packets[received - 1], case_id=_CASE, expected=source[received - 1]["digest"]
            )
            if received != previous:
                arrival.publish(
                    case_id=_CASE, revision=step, fingerprint=source[received - 1]["fingerprint"]
                )
            previous = received
            event = dict(received=received, title=title, story=story, outcome=result["outcome"])
            for method, store, revision in (
                ("arrival", arrival, received),
                ("checked", checked, result["revision"]),
            ):
                if store.head(case_id=_CASE)["fingerprint"] != source[revision - 1]["fingerprint"]:
                    raise RuntimeError("publication differs from the chosen capture")
                finish = pending[method]
                event[method] = dict(revision=revision, pending=finish and finish(latest))
                if step < len(_DELIVERIES):
                    pending[method] = _question(store, first, samples[revision - 1], step)
            steps.append(event)
    return dict(source=source, steps=steps)


def render():
    page = _PAGE
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(records()).replace("<", "\\u003c"))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Can a late pass hide a failure? · PremiseWire</title>
<style>
:root {
  --ink:#122f36; --sea:#006958; --muted:#49636a; --rule:#c5d5d2;
  background:#f6f7f3; color:var(--ink); font:16px/1.46 system-ui,sans-serif;
  font-variant-numeric:tabular-nums;
}
* {box-sizing:border-box; min-width:0}
body {max-width:1020px; margin:auto; padding:0 30px 40px; overflow-wrap:anywhere}
header,.bar,.controls,article header {display:flex; align-items:center; justify-content:space-between; gap:10px}
body>header {padding:20px 0 12px; border-bottom:2px solid}
.brand {flex:none; white-space:nowrap; font-size:20px; letter-spacing:-.7px; display:flex; align-items:center; gap:9px}
.mark {width:18px; height:18px; border:4px solid var(--sea); border-radius:50%; box-shadow:5px 0 0 -1px #8fdbbf; margin-right:4px}
small,#counter,code,.kicker,button[data-step] {
  font:600 .78rem/1.45 ui-monospace,monospace; letter-spacing:.025em; color:var(--muted);
}
small,#counter,.kicker {text-transform:uppercase}
h1,h2,h3,p,dd,dl {margin:0}
h1 {margin:26px 0 9px; font-size:clamp(32px,4.7vw,48px); line-height:1.07; letter-spacing:-.046em; text-wrap:balance}
p {color:var(--muted); max-width:80ch}
nav {margin:20px 0 12px}
#steps {display:grid; grid-template-columns:repeat(9,minmax(0,1fr)); gap:6px; margin:6px 0 10px}
button,summary {cursor:pointer}
button {
  font:600 15px system-ui,sans-serif; background:white; color:var(--ink);
  border:1px solid #8ba5a2; border-radius:6px; min-height:42px; padding:6px 14px;
}
button:disabled {cursor:default; color:#667782; border-color:var(--rule); background:transparent}
button:hover:enabled {background:#e1f3ed}
button:focus-visible,summary:focus-visible {outline:3px solid #195bd2; outline-offset:3px}
button[data-step] {font-size:15px; padding:0; color:var(--ink)}
button[data-step][aria-current],#next:enabled {color:white; background:var(--sea); border-color:var(--sea)}
#next:hover:enabled {background:#024939}
#reset {border:0; background:transparent; color:var(--sea); padding:0 4px; min-height:32px; text-decoration:underline; text-underline-offset:3px}
#reset:hover {color:var(--ink)}
.controls {gap:7px}
.scene {background:var(--ink); color:white; padding:20px 24px; border-radius:10px}
.kicker {color:#93ebc5}
h2 {font-size:clamp(21px,3vw,27px); letter-spacing:-.03em; line-height:1.22; margin:5px 0}
.scene p {color:#e1eeeb; font-size:16px}
.methods {display:grid; grid-template-columns:1fr 1fr; gap:12px; margin:12px 0}
article {padding:16px 20px; background:white; border:1px solid var(--rule); border-radius:10px}
#checked {background:#e8f4ee; border-color:#abd1c2}
h3 {font-size:19px; letter-spacing:-.035em}
article code {font-size:14px; white-space:nowrap}
dl>div {display:flex; justify-content:space-between; align-items:baseline; gap:12px; padding:8px 0; border-top:1px solid var(--rule)}
dl {margin-top:10px; font-size:15px}
dt {color:var(--muted)}
dd {font-weight:600; text-align:right}
dl>div:last-child {padding-bottom:0}
[data-state="supported"] {color:var(--sea)}
[data-state="refuted"], [data-late="true"] {color:#9e321b}
.note,footer,details {font-size:14px}
.note {max-width:100%}
details {margin:18px 0 12px; padding:12px 0; border-block:1px solid var(--rule)}
summary {font-weight:650; font-size:16px}
table {border-collapse:collapse; margin:12px 0; width:100%; text-align:left}
th,td {padding:6px 10px; border-bottom:1px solid var(--rule)}
thead {background:#e4eceb}
[data-incoming="true"] {background:#d8f0df}
details p {margin:8px 0}
details code {display:block; margin:4px 0; font-weight:400}
footer {color:var(--muted)}
@media (max-width:720px) {
  body {padding-inline:14px}
  body>header {padding-top:14px}
  small {font-size:11px; text-align:right; text-wrap:balance}
  h1 {margin-top:19px}
  nav {margin-top:12px}
  #steps {gap:3px}
  button[data-step] {font-size:13px}
  .methods {gap:7px}
  .scene {padding:15px}
  article {padding:12px 10px}
  article header,dl>div {display:block}
  h3 {font-size:16px}
  article code,dt {font-size:13px}
  dd {text-align:left; line-height:1.3; margin-top:3px}
  th,td {padding:6px 3px}
  #counter {font-size:12px}
}
@media (max-width:380px) {
  .controls {gap:4px}
  .controls button {padding-inline:9px}
  article {padding-inline:7px}
  h3 {font-size:15px}
}
</style>
</head>
<body>
<header><strong class="brand"><span class="mark" aria-hidden="true"></span>PremiseWire</strong>
<small>Release review / Offline replay</small></header>
<main>
<h1>Can a late pass hide a failure?</h1>
<p>A reviewer wants to know whether Build and Tests pass and whether the first receipt still counts.
Follow the deliveries below. R1, R2 and so on mark the order the collector recorded them.</p>
<nav aria-label="Replay a delivery">
<div class="bar">
<span id="counter"></span>
<div class="controls">
<button id="prev" type="button">Back</button>
<button id="next" type="button">Next</button>
</div>
</div>
<div id="steps"></div>
<div class="bar"><span class="note">Delivered revisions, left to right</span>
<button id="reset" type="button">Start over</button></div>
</nav>
<div aria-live="polite" aria-atomic="true">
<section class="scene" aria-labelledby="title">
<span class="kicker" id="decision"></span>
<h2 id="title"></h2>
<p id="story"></p>
</section>
<div class="methods">
<article id="arrival">
<header><h3>Last arrival</h3><code></code></header>
<dl>
<div><dt>Required checks</dt><dd class="checks"></dd></div>
<div><dt>First receipt</dt><dd class="receipt"></dd></div>
<div><dt>Open request</dt><dd class="question"></dd></div>
</dl>
</article>
<article id="checked">
<header><h3>Checked order</h3><code></code></header>
<dl>
<div><dt>Required checks</dt><dd class="checks"></dd></div>
<div><dt>First receipt</dt><dd class="receipt"></dd></div>
<div><dt>Open request</dt><dd class="question"></dd></div>
</dl>
</article>
</div>
</div>
<p class="note">The first two rows describe each published view. The last row tracks a request opened
just before delivery wherever evidence was available. A changed publication closes that request.
During an outage the reviewer must wait and ask again after recovery.</p>
<details>
<summary>Inspect the full collector log</summary>
<table aria-label="All source revisions in capture order">
<thead><tr><th>Revision</th><th>Attempt</th><th>Checks</th><th>First receipt</th></tr></thead>
<tbody id="log"></tbody>
</table>
<p id="pin"></p><code id="digest"></code>
<p>Each delivery carries the history through the highlighted revision. The host checks the history
against a digest it obtained separately from the trusted collector. The last arrival view simply shows the last sample delivered. Checked order
keeps the longest matching history. If the collector misses a change, neither view can reveal it.</p>
</details>
</main>
<footer>Synthetic GitHub Actions run · Recorded with two local SQLite stores · No live requests</footer>
<noscript>Enable JavaScript for the recorded walkthrough.</noscript>
<script id="evidence" type="application/json">__DATA__</script>
<script>
const get = id => document.getElementById(id);
const {source, steps} = JSON.parse(get('evidence').textContent);
const statuses = {supported: 'Pass', refuted: 'Fail', unknown: 'Pending'};
const checks = view => view ? statuses[view.status] : 'Unavailable';
const receipt = view => view ? (view.receipt_current ? 'Current' : 'Out of date') : 'Unknown';
const request = {answered: 'Answered', superseded: 'Ask again', unavailable: 'Withheld'};
const controls = get('steps'), log = get('log');
let index = 0;
source.forEach(({attempt, view}, i) => {
  const row = log.insertRow();
  for (const value of ['R' + (i + 1), attempt ?? '—', checks(view), receipt(view)]) {
    row.insertCell().textContent = value;
  }
});
steps.forEach(({received, title}, i) => {
  const button = document.createElement('button');
  button.dataset.step = i + 1;
  button.textContent = 'R' + received;
  button.setAttribute('aria-label', 'Delivery ' + (i + 1) + ', revision ' + received + '. ' + title);
  button.addEventListener('click', () => show(i));
  controls.append(button);
});
function show(i) {
  index = i;
  const step = steps[i], rev = step.received;
  get('prev').disabled = !i;
  get('next').disabled = i === steps.length - 1;
  get('counter').textContent = 'Delivery ' + (i + 1) + ' of ' + steps.length;
  for (const button of controls.children) button.removeAttribute('aria-current');
  controls.children[i].setAttribute('aria-current', 'step');
  get('decision').textContent = 'Received R' + rev + '  ·  ' + step.outcome;
  get('title').textContent = step.title;
  get('story').textContent = step.story;
  for (const name of ['arrival', 'checked']) {
    const panel = get(name), {revision, pending} = step[name];
    const {view} = source[revision - 1];
    const late = revision < step.checked.revision;
    const label = panel.querySelector('code');
    label.dataset.late = late;
    label.textContent = 'R' + revision + (late ? ' · Older' : '');
    const result = panel.querySelector('.checks');
    result.textContent = checks(view);
    result.dataset.state = view?.status ?? 'unavailable';
    panel.querySelector('.receipt').textContent = receipt(view);
    panel.querySelector('.question').textContent = pending ? request[pending.outcome] : 'None open';
  }
  for (const row of log.rows) row.dataset.incoming = row.sectionRowIndex === rev - 1;
  get('pin').textContent = 'Trusted digest for the history through R' + rev;
  get('digest').textContent = source[rev - 1].digest;
}
get('prev').addEventListener('click', () => show(index - 1));
get('next').addEventListener('click', () => show(index + 1));
get('reset').addEventListener('click', () => show(0));
show(0);
</script>
</body>
</html>
"""


if __name__ == "__main__":
    print(render(), end="")
