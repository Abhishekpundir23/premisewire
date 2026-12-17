"""Replay two reviewers' display confirmations against a temporary SQLite desk."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical
from premisewire.observer import RunObserver, build_feed
from premisewire.pilot_demo import _capture
from premisewire.pilot_report import _integrity
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore

_CASE = "desk"
_REVIEWERS = ("mira", "dev")
_NOTES = (
    dict(id="brief", title="Release brief", scope="Verdict", select="status"),
    dict(id="receipt", title="Audit record", scope="R1 receipt", select="receipt"),
    dict(id="handoff", title="QA handoff", scope="Both fields", select="both"),
)


def _history():
    return [
        _capture(7300303, "d" * 40, 84025, attempt, "success", result, "success")
        for attempt, result in enumerate(("success", "failure", "success"), 1)
    ]


def _notes(opening):
    return [
        dict(
            id=note["id"],
            instance="first",
            version=1,
            opening=opening.copy(),
            baseline=opening["fingerprint"],
            select=note["select"],
            grant=note["select"],
            confirmed=note["select"],
        )
        for note in _NOTES
    ]


def fixtures():
    """Export the R2 feed and the original host records without any display state."""
    samples = _history()
    first = build_feed(case_id=_CASE, samples=samples[:1])
    opening = dict(
        case=_CASE, revision=1, digest=first["digest"], fingerprint=samples[0]["fingerprint"]
    )
    return build_feed(case_id=_CASE, samples=samples[:2]), _notes(opening)


def _story(path, size):
    """Prepare the same three notes each time. Only confirmed displays can advance."""
    TrackedTurnStore.create(path)
    observer = RunObserver(path)
    samples = _history()

    def publish(revision):
        feed = build_feed(case_id=_CASE, samples=samples[:revision])
        observer.apply(feed, case_id=_CASE, expected=feed["digest"])
        return feed

    publish(1)
    notes = _notes(observer.head(case_id=_CASE))
    steps = []

    def snapshot(feed, title, outcome, count=0):
        private = {}
        public = {}
        for reviewer in _REVIEWERS:
            queue = ReviewDesk(path).prepare(
                feed, case_id=_CASE, reviewer=reviewer, expected=feed["digest"], notes=notes
            )
            private[reviewer] = [dict(id=r["id"], ticket=r["ticket"]) for r in queue]
            public[reviewer] = [
                {k: r[k] for k in ("id", "action", "reason", "changed", "attention")} for r in queue
            ]
        steps.append(
            dict(
                step=len(steps) + 1,
                title=title,
                revision=len(feed["samples"]),
                outcome=outcome,
                count=count,
                rows=public,
            )
        )
        return private

    def confirm(feed, reviewer, shown, title, expected):
        result = ReviewDesk(path).confirm(case_id=_CASE, reviewer=reviewer, shown=shown)
        if result != [dict(id=r["id"], outcome=expected) for r in shown]:
            raise ValueError("unexpected display confirmation")
        snapshot(feed, title, result[0]["outcome"], len(result))

    failed = publish(2)
    prepared = snapshot(failed, "Prepare", "prepared")
    first_page = prepared["mira"][:size]
    confirm(failed, "mira", first_page, "First page", "saved")
    # The worker lost the response. A new worker resends exactly the same request.
    confirm(failed, "mira", first_page, "Retry", "duplicate")
    confirm(failed, "dev", prepared["dev"], "Dev opens", "saved")

    restored = publish(3)
    latest = snapshot(restored, "Recovery", "published")
    confirm(restored, "mira", latest["mira"], "Mira returns", "saved")
    try:
        ReviewDesk(path).confirm(case_id=_CASE, reviewer="mira", shown=first_page)
    except WireError as error:
        if "stale display ticket" not in str(error):
            raise
        snapshot(restored, "Late tab", "rejected")
    else:
        raise ValueError("a late confirmation unexpectedly succeeded")
    return steps


def records():
    """Project public decisions only. Each first page size starts from a separate file."""
    with TemporaryDirectory() as tmp:
        stories = {str(n): _story(Path(tmp) / f"desk-{n}.db", n) for n in range(1, len(_NOTES) + 1)}
    return dict(notes=list(_NOTES), reviewers=list(_REVIEWERS), stories=stories)


def render():
    page = _PAGE
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(records()).replace("<", "\\u003c"))


_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Review desk · PremiseWire</title>
<style>
:root {
 --ink:#15353a; --muted:#496269; --line:#c6d5d1; --green:#006b58; --mint:#adf0d4;
 color:var(--ink); background:#f6f7f3; font:16px/1.45 system-ui,sans-serif;
 font-variant-numeric:tabular-nums
}
* {box-sizing:border-box; min-width:0}
body {max-width:1110px; margin:auto; padding:18px 28px 32px; overflow-wrap:anywhere}
header,.brand,.row,.options {display:flex; align-items:center; justify-content:space-between; gap:12px}
header {border-bottom:2px solid; padding-bottom:14px}
.brand {font-size:20px; letter-spacing:-.04em; white-space:nowrap; flex:none}
.brand::before {
 content:""; width:18px; height:18px; border:4px solid var(--green); border-radius:50%;
 box-shadow:5px 0 0 -1px #94dfc1; margin-right:2px
}
.tag {font:650 12px/1.45 ui-monospace,monospace; text-transform:uppercase; letter-spacing:.05em; color:var(--muted)}
header .tag {text-align:right; text-wrap:balance}
h1,h2,p {margin:0}
h1,h2 {line-height:1.15; letter-spacing:-.04em; text-wrap:balance}
h1 {font-size:clamp(32px,4.7vw,46px); margin:22px 0 9px}
h2 {font-size:23px}
p,small,footer {color:var(--muted)}
button,select {
 cursor:pointer; font:600 15px system-ui,sans-serif; border:1px solid var(--line);
 color:var(--ink); background:white; padding:9px 12px; min-height:42px; border-radius:7px
}
button:hover,select:hover {background:#eef7f4}
button:focus-visible,select:focus-visible {outline:3px solid #2264c9; outline-offset:3px}
button:disabled {cursor:default; background:#f7f9f8; color:#647c7f}
.history {margin:18px 0 16px; padding:15px 20px 18px; background:var(--ink); border-radius:12px; color:white}
.history :focus-visible {outline-color:white}
.options {justify-content:flex-start; font-weight:600; font-size:15px}
#reset {margin-left:auto; padding:0; border:none; min-height:32px; color:white; background:none; text-decoration:underline; text-underline-offset:3px}
#timeline {display:grid; grid-template-columns:repeat(7,1fr); gap:7px; margin-top:12px}
#timeline button {background:#24474c; color:white; border-color:#537478; text-align:left}
#timeline button:hover {border-color:white}
#timeline button[aria-pressed=true] {background:var(--mint); color:var(--ink); border-color:var(--mint)}
#timeline span {display:block; font:600 12px/1.4 ui-monospace,monospace; margin-bottom:5px}
.desk {display:grid; grid-template-columns:1fr 1.25fr; align-items:start; gap:16px}
.panel {border:1px solid var(--line); border-radius:12px; background:white; padding:19px}
#event h2 {margin:10px 0}
#result {background:#e6f5ed; border-left:4px solid var(--green); border-radius:7px; padding:14px; margin:16px 0}
[data-outcome=rejected] #result {background:#fff1d7; border-color:#a8600e}
#outcome {display:block; font-size:18px; margin-top:4px; letter-spacing:-.025em}
#next {background:var(--green); color:white; border-color:var(--green)}
#next:hover {background:#00483e}
#next:disabled {background:#e6f5ed; color:#46635e; border-color:#bbd7cf}
table {width:100%; table-layout:fixed; border-spacing:0; margin:10px 0 14px}
th,td {padding:7px 4px; border-bottom:1px solid var(--line)}
th {font-weight:650; font-size:15px}
th:first-child {width:43%; text-align:left; padding-left:0}
td:last-child {padding-right:0}
small {display:block; font-size:13px; font-weight:450; margin-top:1px}
[data-attention=new] {--paper:#fff1d7; --accent:#854908}
[data-attention=open] {--paper:#e9effc; --accent:#254f84}
#matrix button {width:100%; color:var(--accent); background:var(--paper); font-size:14px; padding:7px; border-color:transparent}
#matrix button:hover {border-color:var(--accent)}
#matrix button[aria-pressed=true] {border-color:currentColor; box-shadow:inset 0 0 0 1px currentColor}
#detail {background:var(--paper); border-left:4px solid var(--accent); border-radius:7px; padding:14px}
#explanation {color:var(--ink); margin-top:5px; font-size:15px}
.hint,footer {font-size:14px}
.hint {margin-top:7px}
footer {margin-top:21px; padding-top:15px; border-top:1px solid var(--line)}
@media(max-width:970px) {
 body {padding:14px 18px}
 .desk {gap:12px}
 .panel {padding:14px}
 #timeline button {font-size:14px; padding:8px}
}
@media(max-width:850px) {
 .desk {grid-template-columns:1fr}
 #timeline {grid-template-columns:repeat(4,1fr)}
 .history {padding:12px 14px}
 #event h2 {margin:8px 0}
 #result {margin:12px 0; padding:10px 12px}
}
@media(max-width:490px) {
 body {padding-inline:12px}
 header .tag {font-size:10px}
 h2 {font-size:20px}
 .row,.options {gap:7px}
 .options,#size,#reset {font-size:13px}
 #size {padding:6px 4px; flex:none}
 #timeline {gap:5px; margin-top:9px}
 #timeline button {padding:7px 4px; font-size:13px}
 #timeline span {margin-bottom:3px}
 .panel {padding:12px}
 th,#matrix button {font-size:13px}
 th,td {padding-inline:2px}
 #matrix button {padding-inline:3px}
 #outcome {font-size:16px}
 small {font-size:12px}
}
@media(max-width:350px) {
 #timeline button {padding-inline:2px; font-size:12px; text-align:center}
}
</style>
</head>
<body>
<header><strong class="brand">PremiseWire</strong><span class="tag">Review desk / Offline replay</span></header>
<main>
<h1>Which notes reached the screen?</h1>
<p>Two reviewers share a queue. Choose how much Mira sees on her first visit, then follow a retry and a late reply.</p>
<section class="history" aria-label="Replay controls">
<div class="options">
<label for="size">Mira’s first page</label>
<select id="size">
<option value="1">First row</option>
<option value="2">First two rows</option>
<option value="3">All three rows</option>
</select>
<button id="reset">Reset</button>
</div>
<div id="timeline" role="group" aria-label="Replay step"></div>
</section>
<div class="desk">
<section id="event" class="panel" aria-labelledby="headline">
<div aria-live="polite" aria-atomic="true">
<div class="row"><span id="progress" class="tag"></span><span id="build" class="tag"></span></div>
<h2 id="headline"></h2>
<p id="story"></p>
<div id="result"><span class="tag">Host response</span><strong id="outcome"></strong></div>
</div>
<div class="row"><button id="back">Back</button><button id="next">Next step</button></div>
</section>
<section class="panel" aria-labelledby="matrix-title">
<h2 id="matrix-title">Each reviewer’s queue</h2>
<p class="hint">Select a cell to inspect a note. New flags need a fresh look. Open reviews still need a decision.</p>
<table aria-labelledby="matrix-title">
<thead><tr><th scope="col">Note</th><th scope="col">Mira</th><th scope="col">Dev</th></tr></thead>
<tbody id="matrix"></tbody>
</table>
<div id="detail" aria-live="polite" aria-atomic="true">
<strong id="selection"></strong>
<p id="explanation"></p>
</div>
</section>
</div>
</main>
<footer>Offline simulation with synthetic build history. Each replay comes from a temporary SQLite database.
A display confirmation records that a row was shown. It cannot tell us whether the reviewer read or understood it.</footer>
<noscript>Enable JavaScript to explore the saved decisions.</noscript>
<script id="data" type="application/json">__DATA__</script>
<script>
const get = id => document.getElementById(id);
const {notes,reviewers,stories} = JSON.parse(get('data').textContent);
const names = {mira:'Mira',dev:'Dev'};
const labels = {new:'New',open:'Open'};
const cells = [];
let step = 2, reviewer = 'mira', active = 'brief';
function summary(event){
 const rows = event.count===1 ? '1 row' : event.count+' rows';
 return {
  prepared:'No displays recorded',
  saved:rows+' saved for '+(step===4 ? 'Dev' : 'Mira'),
  duplicate:'Already saved · No second write',
  published:'R3 is now current',
  rejected:'Old confirmation rejected'
 }[event.outcome];
}
function narrative(size){
 const reached = ['','Only the release brief reaches Mira’s screen.','Mira sees the release brief and audit record.',
  'Mira sees all three notes on one page.'][size];
 return [
  ['The queue is ready','The release passed at R1. Tests fail at R2 and the original receipt becomes obsolete. The host prepares three notes for each reviewer.'],
  ['Mira opens the queue',reached+' The host confirms just the rows on her page. Dev’s queue is untouched.'],
  ['The reply goes missing','The host saved Mira’s display, but the reply never reached her browser. The browser retries the same confirmation.'],
  ['Dev opens all three notes','Dev sees the entire queue at R2. His display record belongs to him alone. Mira’s page stays as it was.'],
  ['The tests pass again','The recovery matters to both notes that cover the verdict. The original receipt stays obsolete. The audit record needs a flag only for someone who has yet to see it.'],
  ['Mira sees the recovery','Mira opens the full queue at R3. Dev’s verdict and handoff still need a fresh look. Neither reviewer has resolved a note.'],
  ['An old tab replies late','Another tab sends Mira’s original R2 confirmation. The host keeps her newer R3 display. The old tab must reload the queue.']
 ][step-1];
}
function explain(row,size){
 const name = names[reviewer];
 const seenAtFailure = reviewer==='dev' ? step>=4 :
  step>=2 && notes.findIndex(n=>n.id===active)<size;
 if(row.attention==='open'){
  if(step>=6 && reviewer==='mira') return 'Mira saw this note at R3. It stays open until someone resolves the review.';
  if(step>=5) return name+' saw the audit record at R2. The R1 receipt remains obsolete, so this review stays open without a fresh flag.';
  return name+' saw this note at R2. The existing request stays open, with no new activity since that display.';
 }
 if(!seenAtFailure) return 'The queue is ready, but the host has no confirmed display of this note for '+name+'. The flag stays new.';
 return name+' saw the failure at R2. This note covers the verdict, so the recovery at R3 deserves a fresh look.';
}
function update(){
 const size = Number(get('size').value);
 const story = stories[size];
 const event = story[step-1];
 get('back').disabled = step===1;
 get('next').disabled = step===story.length;
 for(const button of get('timeline').children){
  button.setAttribute('aria-pressed',String(Number(button.dataset.step)===step));
 }
 Object.assign(get('event').dataset,{step,revision:event.revision,outcome:event.outcome});
 get('progress').textContent = 'Step '+step+' of '+story.length;
 get('build').textContent = event.revision===2 ? 'R2 · Failed' : 'R3 · Passed';
 const [headline,description] = narrative(size);
 get('headline').textContent = headline;
 get('story').textContent = description;
 get('outcome').textContent = summary(event);
 for(const {button,who,note} of cells){
  const record = event.rows[who].find(row=>row.id===note.id);
  const {attention,reason,action} = record;
  Object.assign(button.dataset,{attention,reason,action});
  button.textContent = labels[attention];
  button.setAttribute('aria-label',[names[who],note.title,labels[attention]].join(' · '));
  const selected = active===note.id && reviewer===who;
  button.setAttribute('aria-pressed',String(selected));
  if(selected){
   Object.assign(get('detail').dataset,button.dataset);
   get('selection').textContent = names[who]+' · '+note.title+' · '+labels[attention];
   get('explanation').textContent = explain(record,size);
  }
 }
}
for(const event of stories[1]){
 const button = document.createElement('button');
 const number = document.createElement('span');
 number.textContent = String(event.step).padStart(2,'0');
 button.append(number,document.createTextNode(event.title));
 button.dataset.step = event.step;
 button.addEventListener('click',()=>{step=event.step;update()});
 get('timeline').append(button);
}
for(const note of notes){
 const tr = get('matrix').insertRow();
 const title = document.createElement('th');
 title.scope = 'row';
 const scope = document.createElement('small');
 scope.textContent = note.scope;
 title.append(document.createTextNode(note.title),scope);
 tr.append(title);
 for(const who of reviewers){
  const button = document.createElement('button');
  Object.assign(button.dataset,{reviewer:who,id:note.id});
  button.addEventListener('click',()=>{reviewer=who;active=note.id;update()});
  tr.insertCell().append(button);
  cells.push({button,who,note});
 }
}
get('size').addEventListener('change',update);
get('back').addEventListener('click',()=>{step--;update();if(step===1)get('next').focus()});
get('next').addEventListener('click',()=>{step++;update();if(step===stories[1].length)get('back').focus()});
get('reset').addEventListener('click',()=>{
 get('size').value = '1';
 step=2;
 reviewer='mira';
 active='brief';
 update();
});
update();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--emit", choices=("feed", "notes"), help="export a synthetic R2 input as JSON"
    )
    args = parser.parse_args()
    if args.emit:
        feed, notes = fixtures()
        print(canonical(feed if args.emit == "feed" else notes))
    else:
        print(render(), end="")
