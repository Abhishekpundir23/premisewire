"""Replay every display interval in a synthetic release history, offline."""

import argparse

from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture
from premisewire.pilot_report import _integrity
from premisewire.recheck import review_updates

_CASE = "desk"
_NOTES = (
    dict(id="brief", title="Release brief", select="status", scope="Verdict only"),
    dict(id="receipt", title="Audit record", select="receipt", scope="R1 receipt only"),
    dict(id="handoff", title="QA handoff", select="both", scope="Verdict and R1 receipt"),
)
_TITLES = ("Passed", "Failed", "Failed", "Passed", "Failed", "Offline", "Back")


def _history():
    attempts = [
        _capture(7300302, "c" * 40, 84025, index, "success", outcome, "success")
        for index, outcome in enumerate(("success", "failure", "failure", "success", "failure"), 1)
    ]
    return [*attempts, None, attempts[-1]]


def _notes(samples):
    first = build_feed(case_id=_CASE, samples=samples[:1])
    opening = dict(
        case=_CASE, revision=1, digest=first["digest"], fingerprint=samples[0]["fingerprint"]
    )
    return [
        dict(
            id=note["id"],
            instance="first",
            opening=opening,
            baseline=opening["fingerprint"],
            select=note["select"],
            confirmed=note["select"],
            grant=note["select"],
        )
        for note in _NOTES
    ]


def fixtures():
    """Export the default R5 target and the simulated host records last displayed at R3."""
    samples = _history()
    notes = _notes(samples)
    prior = build_feed(case_id=_CASE, samples=samples[:3])
    rows = review_updates(
        prior, case_id=_CASE, expected=prior["digest"], notes=[dict(n, seen=None) for n in notes]
    )
    shown = {row["id"]: row["checkpoint"] for row in rows}
    return build_feed(case_id=_CASE, samples=samples[:5]), [
        dict(n, seen=shown[n["id"]]) for n in notes
    ]


def records():
    """Keep checkpoints with the simulated host. Export only the display fields."""
    samples = _history()
    notes = _notes(samples)

    def read(feed, previous):
        return review_updates(
            feed,
            case_id=_CASE,
            expected=feed["digest"],
            notes=[dict(note, seen=previous[note["id"]]) for note in notes],
        )

    steps = []
    displays = [{note["id"]: None for note in notes}]
    for revision, title in enumerate(_TITLES, 1):
        feed = build_feed(case_id=_CASE, samples=samples[:revision])

        first_view = read(feed, displays[0])
        displays.append({row["id"]: row["checkpoint"] for row in first_view})
        decisions = {}
        for seen, display in enumerate(displays):
            rows = read(feed, display) if seen else first_view
            decisions[str(seen)] = [
                {k: row[k] for k in ("id", "action", "reason", "changed", "attention")}
                for row in rows
            ]
        steps.append(dict(revision=revision, title=title, decisions=decisions))
    return dict(notes=list(_NOTES), steps=steps)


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
<title>Review updates · PremiseWire</title>
<style>
:root {
 --ink:#15353a; --muted:#496269; --green:#006b58; --line:#c6d5d1; --mint:#adf0d4;
 background:#f6f7f3; color:var(--ink); font:16px/1.45 system-ui,sans-serif;
 font-variant-numeric:tabular-nums
}
* {box-sizing:border-box; min-width:0}
body {max-width:1110px; margin:auto; padding:18px 28px 32px; overflow-wrap:anywhere}
header,.brand,.row,.controls,#queue button {display:flex; gap:12px; align-items:center; justify-content:space-between}
header {padding-bottom:14px; border-bottom:2px solid}
.brand {font-size:20px; letter-spacing:-.04em; white-space:nowrap; flex:none}
.brand::before {
 content:""; width:18px; height:18px; border:4px solid var(--green); border-radius:50%;
 box-shadow:5px 0 0 -1px #94dfc1; margin-right:2px
}
.tag {font:650 12px/1.45 ui-monospace,monospace; text-transform:uppercase; letter-spacing:.05em; color:var(--muted)}
header .tag {text-align:right; text-wrap:balance}
h1,h2,p,dl,dd {margin:0}
h1,h2 {line-height:1.16; letter-spacing:-.04em; text-wrap:balance}
h1 {font-size:clamp(32px,4.7vw,46px); margin:22px 0 9px}
h2 {font-size:23px}
p,dt,small,footer {color:var(--muted)}
button,select {
 cursor:pointer; font:600 15px system-ui,sans-serif; text-align:left; border:1px solid var(--line);
 color:var(--ink); background:white; padding:10px 12px; min-height:42px; border-radius:7px
}
button:hover,select:hover {background:#eef7f4}
button:focus-visible,select:focus-visible {outline:3px solid #2264c9; outline-offset:3px}
.history {background:var(--ink); color:white; border-radius:12px; padding:15px 20px 18px; margin:18px 0 16px}
.history .tag {color:#c4eae0}
.history :focus-visible {outline-color:white}
#reset {color:white; background:none; min-height:30px; padding:0; border:none; text-decoration:underline; text-underline-offset:3px}
#timeline {display:grid; grid-template-columns:repeat(7,1fr); gap:7px; margin:11px 0 17px}
#timeline button {background:#24474c; color:white; border-color:#537478}
#timeline button:hover {border-color:white}
#timeline button.seen {box-shadow:inset 0 -4px #ffd394}
#timeline button[aria-pressed=true] {background:var(--mint); color:var(--ink); border-color:var(--mint)}
#timeline span {display:block; margin-bottom:5px; font:600 12px ui-monospace,monospace}
#timeline span::before {content:""; display:inline-block; border-radius:50%; width:8px; height:8px; margin-right:7px; background:currentColor}
#timeline button[data-title=Failed]:not([aria-pressed=true]) span::before {background:#ffb89b}
#timeline button[data-title=Passed]:not([aria-pressed=true]) span::before {background:var(--mint)}
.controls {justify-content:flex-start; flex-wrap:wrap}
.controls label {font-size:15px; font-weight:600}
#seen {padding:8px; min-width:153px}
#mark {background:transparent; color:white; border-color:#81b3ac}
#mark:enabled:hover {background:#2d5457}
#mark:disabled {cursor:default; color:#b8d0d0; border-color:#598180}
.controls p {font-size:14px; color:#dbece9; flex:1 1 245px; margin-left:6px}
.desk {display:grid; grid-template-columns:2fr 3fr; gap:16px; align-items:start}
.panel {border:1px solid var(--line); border-radius:12px; background:white; padding:18px}
#counts {font-size:14px; margin:7px 0 12px}
#queue {display:grid; gap:7px}
#queue button {padding:11px}
#queue button[aria-pressed=true] {background:#eff9f5; border-color:var(--green); box-shadow:inset 3px 0 0 var(--green)}
small {display:block; font-size:13px; font-weight:450; margin-top:3px}
[data-attention=new] {--paper:#fff1d7; --accent:#854908}
[data-attention=open] {--paper:#e9effc; --accent:#254f84}
[data-attention=clear] {--paper:#def5eb; --accent:#005e4f}
.badge {font-size:13px; font-weight:650; padding:5px 8px; background:var(--paper); color:var(--accent); border-radius:5px; flex:none}
dl {display:grid; grid-template-columns:1fr 1fr; margin:17px 0 14px}
dl div {padding:0 12px}
dl div:first-child {border-right:1px solid var(--line); padding-left:0}
dd {font-size:18px; font-weight:650; margin-top:5px; letter-spacing:-.02em}
#explanation {padding:15px; background:var(--paper); color:var(--ink); border-left:4px solid var(--accent); border-radius:7px}
#tip,footer {font-size:14px}
#tip {margin-top:14px}
footer {margin-top:21px; padding-top:15px; border-top:1px solid var(--line)}
@media(max-width:940px) {
 body {padding:14px 18px}
 .desk {grid-template-columns:1fr 1.4fr; gap:12px}
 .panel {padding:14px}
 #timeline button {padding:9px}
 .controls p {flex-basis:100%; margin:0}
}
@media(max-width:760px) {
 .desk {grid-template-columns:1fr}
 #timeline {grid-template-columns:repeat(4,1fr)}
 .history {padding:12px 14px}
 #queue button {padding:9px 10px}
}
@media(max-width:480px) {
 body {padding-inline:12px}
 header .tag {font-size:10px}
 h2 {font-size:20px}
 .row,#queue button,.controls {gap:7px}
 #timeline {gap:5px; margin:8px 0 12px}
 #timeline button {font-size:13px; padding:8px 5px}
 .controls label {flex-basis:100%}
 #seen,#mark {flex:1; min-width:0; padding:7px; font-size:13px}
 #mark {text-align:center}
 .panel {padding:12px}
 .badge,small {font-size:12px}
 dd {font-size:16px}
 dl div {padding:0 7px}
 dl div:last-child {padding-right:0}
}
</style>
</head>
<body>
<header><strong class="brand">PremiseWire</strong><span class="tag">Review updates / Offline replay</span></header>
<main>
<h1>What changed since your last look?</h1>
<p>Three reviewers wrote notes at R1. A new event can matter even when the request for review stays the same.</p>
<section class="history" aria-labelledby="history-heading">
<div class="row">
<h2 class="tag" id="history-heading">Choose a build revision</h2>
<button id="reset">Reset</button>
</div>
<div id="timeline" role="group" aria-label="Current revision"></div>
<div class="controls">
<label for="seen">Last display</label>
<select id="seen"></select>
<button id="mark">Mark as seen</button>
<p>Choose an earlier display to compare more revisions. Marking the queue as seen leaves unresolved notes open.</p>
</div>
</section>
<div class="desk">
<section class="panel" aria-labelledby="queue-heading">
<h2 id="queue-heading">Review queue</h2>
<p id="counts" role="status"></p>
<div id="queue" role="group" aria-label="Compare one note"></div>
</section>
<section class="panel" id="detail" aria-live="polite" aria-atomic="true" aria-labelledby="title">
<div class="row"><h2 id="title"></h2><span class="badge" id="badge"></span></div>
<dl>
<div><dt class="tag" id="prior"></dt><dd id="before"></dd></div>
<div><dt class="tag" id="target"></dt><dd id="now"></dd></div>
</dl>
<p id="explanation"></p>
<p id="tip">Try R2 for the first failure, R3 for a repeat and R4 for a recovery. Reset to see what happens if you miss R4.</p>
</section>
</div>
</main>
<footer>This simulation replays saved decisions. It assumes the caller confirmed each selection and the host granted permission. All changes stay on this page. No review is sent or closed.</footer>
<noscript>Enable JavaScript to explore the saved decisions.</noscript>
<script id="data" type="application/json">__DATA__</script>
<script>
const get = id => document.getElementById(id);
const {notes,steps} = JSON.parse(get('data').textContent);
const labels = {clear:'Clear',new:'New activity',open:'Still open'};
function instruction(row){
 if(row.reason==='unchanged') return 'Keep the note';
 if(row.reason==='unavailable') return 'Wait for evidence';
 if(row.reason==='interrupted') return 'Review the gap';
 if(row.changed.length===2) return 'Review both fields';
 return row.changed[0]==='status' ? 'Review verdict' : 'Review receipt';
}
let current, active;
function explanation(row,seen){
 const rev = current.revision;
 if(row.attention==='clear') return 'At R1 each note still agrees with the evidence used to write it.';
 if(seen===rev) return 'You saw this revision already. The request remains open, with no new activity since that display.';
 if(row.reason==='unavailable') return 'The collector went offline at R6. Wait for another observation before comparing this note.';
 if(row.reason==='interrupted') return 'The collector is back, but R6 left a gap. You cannot confirm that this note held throughout the interruption.';
 if(!seen) return 'This is the first display. The selected evidence changed after the note was written at R1, so the reviewer needs to take a look.';
 if(seen===1) {
  if(row.id==='receipt') return 'The rerun at R2 replaced the R1 receipt. The audit record needs review because it cited that receipt as current.';
  if(row.id==='handoff') return 'At R2 the verdict changed and the R1 receipt became obsolete. The handoff covered both claims.';
  return 'The first failure at R2 calls the passing verdict into question. Even a later recovery cannot erase that failure.';
 }
 if(row.id==='receipt') return 'The R1 receipt was already obsolete when you last looked. A change to the verdict alone would make no difference to this note.';
 if(row.attention==='open') return 'The rerun failed again. No selected fact changed since the last display. The existing review can stay open.';
 if(rev===4) return 'The checks passed again at R4. The review request stayed the same, but the recovery is new information.';
 if(seen===4) return 'The tests failed again after the recovery at R4. The same request for review now covers a fresh change.';
 return 'Tests failed at R'+seen+' and R5. They passed at R4 in between. Comparing only the two review requests would hide that recovery.';
}
function update(){
 const seen = Number(get('seen').value);
 const rows = current.decisions[seen];
 for(const button of get('timeline').children){
  const rev = Number(button.dataset.revision);
  button.setAttribute('aria-pressed',String(rev===current.revision));
  button.classList.toggle('seen',rev===seen);
 }
 get('mark').disabled = seen===current.revision;
 const fresh = rows.filter(row=>row.attention==='new').length;
 const pending = rows.filter(row=>row.attention==='open').length;
 get('counts').textContent = fresh+' new · '+pending+' still open · '+(rows.length-fresh-pending)+' clear';
 for(const button of get('queue').children){
  const item = rows.find(r=>r.id===button.dataset.id);
  Object.assign(button.dataset,{attention:item.attention,action:item.action,reason:item.reason});
  button.lastElementChild.textContent = labels[item.attention];
  button.setAttribute('aria-pressed',String(item.id===active));
 }
 const row = rows.find(r=>r.id===active);
 const {id,attention,action,reason} = row;
 Object.assign(get('detail').dataset,{id,attention,action,reason});
 get('title').textContent = notes.find(note=>note.id===active).title;
 get('badge').textContent = labels[attention];
 get('prior').textContent = seen ? 'Last · R'+seen : 'Last display';
 get('target').textContent = 'Now · R'+current.revision;
 const prior = seen && steps[seen-1].decisions[0].find(r=>r.id===active);
 get('before').textContent = prior ? instruction(prior) : 'Never shown';
 get('now').textContent = instruction(row);
 get('explanation').textContent = explanation(row,seen);
}
function select(step,seen){
 current = step;
 const picker = get('seen');
 picker.replaceChildren(new Option('Never shown','0'));
 for(const prior of steps.slice(0,current.revision)){
  picker.add(new Option('R'+prior.revision+' · '+prior.title,String(prior.revision)));
 }
 picker.value = String(seen);
 update();
}
function reset(){
 active = 'brief';
 select(steps[4],3);
}
for(const step of steps){
 const button = document.createElement('button');
 const revision = document.createElement('span');
 revision.textContent = 'R'+step.revision;
 button.append(revision,document.createTextNode(step.title));
 Object.assign(button.dataset,{revision:step.revision,title:step.title});
 button.addEventListener('click',()=>select(step,step.revision-1));
 get('timeline').append(button);
}
for(const note of notes){
 const button = document.createElement('button');
 const name = document.createElement('span');
 const scope = document.createElement('small');
 const badge = document.createElement('span');
 name.textContent = note.title;
 scope.textContent = note.scope;
 name.append(scope);
 badge.className = 'badge';
 button.dataset.id = note.id;
 button.append(name,badge);
 button.addEventListener('click',()=>{active=note.id;update()});
 get('queue').append(button);
}
get('seen').addEventListener('change',update);
get('mark').addEventListener('click',()=>{
 get('seen').value = String(current.revision);
 update();
 get('seen').focus();
});
get('reset').addEventListener('click',reset);
reset();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--emit", choices=("feed", "notes"), help="print a JSON input for R5 after R3"
    )
    args = parser.parse_args()
    if args.emit:
        feed, notes = fixtures()
        print(canonical(feed if args.emit == "feed" else notes))
    else:
        print(render(), end="")
