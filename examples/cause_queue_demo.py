"""Replay complete, damaged and repaired queues of release explanations offline."""

import argparse

from premisewire import WireError, canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture
from premisewire.pilot_report import _integrity
from premisewire.recheck import review_updates
from premisewire.review_cause import explain_reviews, verify_review_causes

_CASE = "queue"
_PIN = "3ce25849a6954f8f137f8cf44ec3dd9091f9e84085c074e9f8a5fcf0f1e8a81c"
_QUEUE = (
    ("mira", "brief", "status", 2),
    ("dev", "audit", "receipt", 1),
    ("jo", "brief", "status", 2),
    ("mira", "audit", "receipt", 3),
)


def fixtures():
    """Four private host records. Mira and Jo have independently seen the same failure."""
    samples = [
        _capture(7300321, "7" * 40, 84026, i, "success", outcome, "success")
        for i, outcome in enumerate(("success", "failure", "failure", "success", "success"), 1)
    ]
    first = build_feed(case_id=_CASE, samples=samples[:1])
    baseline = samples[0]["fingerprint"]
    opening = dict(case=_CASE, revision=1, digest=first["digest"], fingerprint=baseline)
    reviews = []
    for reviewer, key, select, revision in _QUEUE:
        note = dict(
            id=key,
            instance="initial",
            opening=opening.copy(),
            baseline=baseline,
            grant=select,
            select=select,
            confirmed=select,
            seen=None,
        )
        prior = build_feed(case_id=_CASE, samples=samples[:revision])
        row = review_updates(prior, case_id=_CASE, expected=prior["digest"], notes=[note])[0]
        reviews.append(dict(reviewer=reviewer, note=dict(note, version=1, seen=row["checkpoint"])))
    return build_feed(case_id=_CASE, samples=samples), reviews


def _packets(feed, reviews):
    return explain_reviews(feed, case_id=_CASE, expected=_PIN, reviews=reviews)


def _changed(reviews, index, fault):
    current = reviews.copy()
    note = reviews[index]["note"]
    if fault == "reassign":
        # Kai gets a separate review and has never seen this build.
        current[index] = dict(reviewer="kai", note=dict(note, seen=None))
    if fault == "revoke":
        current[index] = dict(reviews[index], note=dict(note, grant="none", version=2))
    return current


def _check(feed, reviews, packets, valid):
    wire = canonical(packets)
    try:
        actual = verify_review_causes(wire, feed, case_id=_CASE, expected=_PIN, reviews=reviews)
    except WireError as exc:
        if valid or "do not match" not in str(exc):
            raise
        count = 0
    else:
        if not valid or canonical(actual) != wire:
            raise ValueError("unexpected queue accepted")
        count = len(actual)
    return dict(wire=wire, count=count)


def records():
    """Run all cases in Python. The offline page only navigates the recorded results."""
    feed, reviews = fixtures()
    packets = _packets(feed, reviews)
    original = _check(feed, reviews, packets, True)
    rows = []
    for i, (reviewer, _, select, revision) in enumerate(_QUEUE):
        trials = {}
        for fault in ("missing", "duplicate", "reassign", "revoke"):
            current = _changed(reviews, i, fault)
            incoming = packets.copy()
            if fault == "missing":
                del incoming[i]
            elif fault == "duplicate":
                # Rows 1 and 3 have the same visible change but a different recipient.
                incoming[i] = packets[(i + 2) % len(packets)]
            attempt = _check(feed, current, incoming, False)
            rebuilt = _packets(feed, current)
            repair = _check(feed, current, rebuilt, True)
            trials[fault] = dict(attempt=attempt, repair=repair)
        rows.append(dict(reviewer=reviewer, select=select, revision=revision, trials=trials))
    return dict(original=original, rows=rows)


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
<title>Check the whole queue · PremiseWire</title>
<style>
:root {
 --paper:#f7f7f3; --ink:#24223e; --muted:#5d5e72; --line:#d8d9e5; --iris:#4d43b7;
 --lime:#d8fb8a; --red:#a32c1b; --salmon:#ffaf97; --fog:#d3d2ed;
 font:16px/1.45 system-ui,sans-serif; font-variant-numeric:tabular-nums;
 background:var(--paper); color:var(--ink)
}
* {box-sizing:border-box; min-width:0}
body {max-width:1152px; margin:auto; padding:20px 32px 30px; overflow-wrap:anywhere}
header,.brand,.row,.rowhead,.action {display:flex; align-items:center; gap:10px}
header,.row,.rowhead {justify-content:space-between}
header {padding-bottom:16px; border-bottom:1px solid var(--line)}
.brand {letter-spacing:-.05em; font-size:20px; flex:none}
.brand::before {
 content:""; width:5px; height:22px; background:var(--iris); margin:0 16px 0 2px;
 box-shadow:8px 0 0 var(--iris),16px 0 0 #9692f9; transform:skew(-20deg)
}
.label,header span,#history li,.number,#size {
 font:650 12px/1.45 ui-monospace,monospace; text-transform:uppercase; letter-spacing:.06em
}
header span {color:var(--muted); text-align:right}
header span::before {content:"●"; color:#167754; margin-right:6px}
ol,li,h1,h2,p {margin:0; padding:0}
ol {list-style:none}
h1 {font:normal clamp(37px,5.9vw,60px)/1.08 Georgia,serif; letter-spacing:-.05em; margin:20px 0 8px}
h1 em {color:var(--iris)}
p,footer {color:var(--muted)}
#history {display:flex; gap:16px; align-items:center; margin:20px 0}
#history ol {display:flex; flex-wrap:wrap; gap:12px}
#history li {text-transform:none; letter-spacing:0; color:var(--muted)}
#history b {font:600 14px/1.4 system-ui,sans-serif; color:#157351; margin-left:6px}
#history .failed {color:var(--red)}
#history li + li::before {content:"→"; margin-right:12px; color:#85869d}
#history .label {color:var(--muted)}
button,summary {cursor:pointer; color:inherit; font:600 15px/1.4 system-ui,sans-serif}
button {background:white; border:1px solid var(--line); border-radius:9px; padding:10px 14px; min-height:44px}
button:hover {border-color:var(--iris)}
:focus-visible {outline:3px solid var(--iris); outline-offset:2px}
#cases {display:flex; flex-wrap:wrap; gap:6px; margin-bottom:18px}
#cases button[aria-pressed=true] {color:white; background:var(--iris); border-color:var(--iris)}
#desk {display:grid; grid-template-columns: minmax(0,1.75fr) 58px minmax(0,1fr); align-items:center}
#queue {
 border:1px solid var(--line); border-radius:16px; padding:20px;
 background:white
}
.rowhead {padding:0 3px 14px}
h2 {font-size:21px; letter-spacing:-.035em}
#queue .label {color:var(--iris)}
#queue .hint {color:var(--muted); font-size:14px}
.slot,.columns {display:grid; gap:6px; grid-template-columns:1.1fr 1fr .55fr 1.2fr; align-items:center}
.columns {color:var(--muted); padding:1px 12px 7px; font-size:13px}
.slot {
 text-align:left; padding:10px 11px; width:100%; font-size:15px; background:#fafafc;
 min-height:57px; margin:0; font-weight:500
}
.slot span {display:block}
#inputs li+li {margin-top:7px}
.slot[aria-pressed=true] {background:#efeeff; border-color:#746ce0; box-shadow:inset 3px 0 0 var(--iris)}
.slot[aria-pressed=true] .number {color:var(--iris)}
.slot[aria-pressed=true] .who {font-weight:700}
.number {font-weight:500; margin-right:10px; color:var(--muted)}
.slot .seen {color:var(--muted)}
.slot .value {font-weight:650; color:#006847; font-size:14px}
.slot .value[data-type=open],.slot .value[data-type=held] {color:var(--muted)}
.slot .value[data-type=fault] {color:var(--red)}
.slot .value[data-type=access] {color:var(--iris)}
#arcs {display:block; height:264px; width:100%; margin-top:65px; color:var(--iris)}
#desk[data-blocked=true] #arcs {color:var(--red)}
#arcs path {fill:none; stroke:currentColor; stroke-width:1.3}
#arcs circle {fill:currentColor}
#result {
 background:var(--ink); color:white; border-radius:16px; padding:22px 24px;
 display:flex; flex-direction:column; align-self:stretch; --highlight:var(--lime)
}
#result[data-outcome=rejected] {--highlight:var(--salmon)}
#result .label {color:var(--fog)}
#result h2 {font-size:25px; color:var(--highlight); margin:3px 0 10px}
#result p {font-size:15px; color:#ecebf8; margin-bottom:16px}
#summary {display:flex; align-items:baseline; gap:10px; margin:12px 0 0}
#summary strong {font:normal 64px/1 Georgia,serif; letter-spacing:-.06em; color:var(--highlight)}
#summary span {font-size:16px; font-weight:550}
#progress {display:flex; gap:5px; margin:12px 0}
#progress i {display:block; flex:1; height:6px; background:var(--highlight); border-radius:6px}
[data-outcome=rejected] i {outline:1px solid var(--salmon); outline-offset:-1px}
#result[data-outcome=rejected] i {background:none}
.action {margin-top:auto; border-top:1px solid #565470; padding-top:14px}
.action small {color:var(--fog); font-size:14px}
#result :focus-visible {outline-color:white}
#repair {background:var(--salmon); border-color:var(--salmon); color:var(--ink); padding:8px 12px}
#repair:hover {background:white; border-color:white}
details {margin-top:16px; border-bottom:1px solid var(--line); padding-bottom:13px}
summary {color:var(--iris); line-height:1.6}
#size {color:var(--muted); margin-left:10px; text-transform:none; letter-spacing:0}
pre {
 margin:12px 0 0; padding:14px; background:white; border:1px solid var(--line); border-radius:10px;
 white-space:pre-wrap; font:13px/1.5 ui-monospace,monospace
}
footer {font-size:14px; margin-top:14px}
footer strong {color:var(--ink); font-weight:600}
@media(max-width:1000px) {
 body {padding:16px 20px}
 #desk {grid-template-columns: minmax(0,1.65fr) 35px minmax(0,1fr)}
 #result,#queue {padding:16px}
 .slot {font-size:14px; padding:8px 9px}
 .columns {padding-inline:10px}
 .number {margin-right:5px}
 #result h2 {font-size:22px}
 #summary strong {font-size:54px}
 #history,#history ol {gap:8px}
 #history li + li::before {margin-right:8px}
}
@media(max-width:850px) {
 #desk {grid-template-columns:1fr; gap:12px}
 #arcs {display:none}
 #result {display:grid; grid-template-columns:1fr 2fr; column-gap:22px; align-items:center}
 .action {grid-column:1/-1; padding-top:10px}
 #history .label {display:none}
 .slot {min-height:49px}
 #cases {margin-bottom:12px}
 #cases button {font-size:14px; padding:8px 11px}
 #result p {margin-bottom:9px}
 #result h2 {margin:2px 0 5px}
 #summary {margin-top:3px}
}
@media(max-width:630px) {
 body {padding:12px}
 header {padding-bottom:10px}
 header span {font-size:10px}
 .brand {font-size:18px}
 h1 {font-size:clamp(32px,8.3vw,42px); margin-top:15px}
 main>p {font-size:15px}
 #history {margin:14px 0}
 #history ol {width:100%; gap:0; display:grid; grid-template-columns:repeat(5,1fr)}
 #history li {border-left:1px solid var(--line); padding-left:10px}
 #history li + li::before {display:none}
 #history li b {display:block; margin-left:0; font-size:13px}
 #cases {display:grid; grid-template-columns:repeat(6,1fr); gap:5px}
 #cases button {grid-column:span 2; padding:6px 3px; font-size:13px}
 #cases button:nth-child(n+4) {grid-column:span 3}
 #queue {padding:12px}
 .slot,.columns {grid-template-columns:1fr .96fr .55fr 1.19fr; gap:5px}
 .slot {padding:7px; font-size:13px}
 .slot .value {font-size:13px}
 .number {display:none}
 .columns {padding:0 8px 6px; font-size:12px}
 .rowhead {padding:0 0 10px; gap:5px}
 #queue .hint {font-size:13px}
 h2 {font-size:18px}
 #inputs li+li {margin-top:4px}
 #result {display:block; padding:15px}
 #result .top {display:flex; align-items:center; justify-content:space-between; gap:5px}
 #summary strong {font-size:36px}
 #summary {margin:0; gap:6px}
 #summary span {font-size:13px}
 #progress {margin:9px 0 12px}
 #progress i {height:4px}
 #result p {font-size:14px}
 footer {font-size:13px}
}
@media(max-width:390px) {
 #history li {padding-left:6px}
 #queue {padding:10px 7px}
 .slot {padding:6px 4px}
 .slot,.columns {gap:3px; grid-template-columns:.8fr 1fr .54fr 1.24fr}
 .columns {font-size:11px; padding-inline:5px}
 #result .label {font-size:10px; letter-spacing:.015em}
 .slot .value {font-size:12px}
 #cases button {font-size:12px}
 #size {display:block; margin:1px 0 0 17px}
}
</style>
</head>
<body>
<header><strong class="brand">PremiseWire</strong><span>Offline replay</span></header>
<main>
<h1>One queue, <em>one decision.</em></h1>
<p>Four explanations share one build history. Select a review and change its delivery to test the whole queue.</p>
<section id="history" aria-label="Synthetic build history">
<span class="label">Shared history</span>
<ol>
<li>R1<b>Passed</b></li>
<li>R2<b class="failed">Failed</b></li>
<li>R3<b class="failed">Failed</b></li>
<li>R4<b>Passed</b></li>
<li>R5<b>Passed</b></li>
</ol>
</section>
<div id="cases" role="group" aria-label="Delivery scenario">
<button data-fault="clean">Original</button>
<button data-fault="missing">Missing</button>
<button data-fault="duplicate">Duplicate</button>
<button data-fault="reassign">New reviewer</button>
<button data-fault="revoke">Access revoked</button>
</div>
<div id="desk">
<section id="queue" aria-label="Trusted receiver’s queue">
<div class="rowhead"><h2>Review queue</h2><span class="hint">Select a row</span></div>
<div class="columns" aria-hidden="true"><span>Reviewer</span><span>Track</span><span>Seen</span><span>First change</span></div>
<ol id="inputs"></ol>
</section>
<svg id="arcs" aria-hidden="true" viewBox="0 0 58 264" preserveAspectRatio="none">
<path d="M0 34 H7 C29 34 26 106 52 106 H58 M0 98 H7 C29 98 26 106 52 106 M0 162 H7 C29 162 26 106 52 106 M0 226 H7 C29 226 26 106 52 106"/>
<circle cx="50" cy="106" r="4"/>
</svg>
<section id="result" role="status" aria-atomic="true" aria-label="Receiving agent">
<div>
<div class="top">
<div class="label">Agent B · Receiver</div>
<div id="summary"><strong id="count"></strong><span>of 4 returned</span></div>
</div>
<div id="progress" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
</div>
<div>
<h2 id="decision"></h2>
<p id="why"></p>
</div>
<div class="action">
<small id="detail"></small>
<button id="repair">Rebuild and verify</button>
</div>
</section>
</div>
<details>
<summary>Inspect the incoming queue <span id="size"></span></summary>
<pre id="wire"></pre>
</details>
</main>
<footer><strong>Private desk.</strong> Only the trusted host sees the queue. Deliver each verified result to its intended reviewer only.
<br>Offline simulation with synthetic records. Verification never confirms a display or approves a release.</footer>
<noscript>Enable JavaScript to explore the recorded deliveries.</noscript>
<script id="data" type="application/json">__DATA__</script>
<script>
const get = id => document.getElementById(id);
const {original,rows} = JSON.parse(get('data').textContent);
const tests = Array.from(get('cases').children);
const nameOf = row => row.reviewer[0].toUpperCase()+row.reviewer.slice(1);
let index = 2, fault = 'clean', rebuilt = false;

function describe(packet){
 const cause = packet.cause;
 if(!cause) return ['Still open','open'];
 if(cause.kind==='access') return ['Access only','access'];
 const value = cause.fields.status ? (cause.fields.status[1]==='supported'?'Passed':'Failed') : 'Expired';
 return ['R'+cause.revision+' · '+value, 'verified'];
}
const views = rows.map((row,i)=>{
 const item = document.createElement('li');
 const button = document.createElement('button');
 button.className = 'slot';
 button.dataset.slot = i+1;
 const who = document.createElement('span');
 who.className='who';
 const number = document.createElement('b');
 number.className='number';
 number.textContent='0'+(i+1);
 const reviewer = document.createElement('strong');
 who.append(number,reviewer);
 const scope = document.createElement('span');
 scope.textContent=row.select==='status'?'Verdict':'Receipt';
 const seen = document.createElement('span');
 seen.className='seen';
 const value = document.createElement('span');
 value.className='value';
 button.append(who,scope,seen,value);
 button.addEventListener('click',()=>{index=i;rebuilt=false;update()});
 item.append(button);
 get('inputs').append(item);
 return {button,reviewer,scope,seen,value};
});
function update(){
 const target = rows[index];
 const trial = target.trials[fault];
 const delivery = !trial ? original : rebuilt ? trial.repair : trial.attempt;
 const accepted = delivery.count === rows.length;
 const wire = delivery.wire, packets=JSON.parse(wire);
 const name = nameOf(target);
 for(const b of tests) b.setAttribute('aria-pressed',String(b.dataset.fault===fault));
 const problems={missing:'Missing',duplicate:'Copy',reassign:'Wrong owner',revoke:'Revoked'};
 views.forEach(({button,reviewer,scope,seen,value},i)=>{
   const row = rows[i], active = i===index;
   const assigned = active && fault==='reassign';
   button.setAttribute('aria-pressed',String(active));
   reviewer.textContent = assigned?'Kai':nameOf(row);
   seen.textContent = assigned?'None':'R'+row.revision;
   const [text,type] = accepted ? describe(packets[i]) :
      active ? [problems[fault],'fault'] : ['Held','held'];
   value.textContent = text;
   value.dataset.type = type;
   button.setAttribute('aria-label','Select row '+(i+1)+' · '+reviewer.textContent+' · '+
     scope.textContent+' · Last display '+seen.textContent+' · '+text);
 });
 const previous=rows[(index+2)%4];
 const explanation={
   missing:'Agent A omitted '+name+'’s packet. The remaining three cannot stand in for the complete queue.',
   duplicate:'A second copy of '+nameOf(previous)+'’s packet replaced '+name+'’s.'+
     (target.select==='status'?' Their verdict changes look identical, but the reviewers differ.':' Their last displays differ.'),
   reassign:'The review now belongs to Kai. The packet was prepared for '+name+' and cannot be reused.',
   revoke:name+' lost access after Agent A prepared the queue. The old comparison is no longer permitted.'
 };
 const recovery={
   missing:'Agent A supplied the missing packet and sent the complete queue again.',
   duplicate:'Agent A restored the packet for '+name+'. The two reviews now match their own recipients.',
   reassign:'Kai has no previous display. The new packet starts at R1, without using '+name+'’s review history.',
   revoke:'Access stays revoked. The new packet reports the permission change without revealing either build field.'
 };
 get('wire').textContent=wire;
 get('size').textContent=packets.length+' packets · '+new TextEncoder().encode(wire).length+' bytes';
 get('count').textContent=delivery.count;
 get('desk').dataset.blocked=String(!accepted);
 get('result').dataset.outcome=accepted?'verified':'rejected';
 get('decision').textContent=rebuilt?'New queue verified':accepted?'Queue verified':'Queue rejected';
 get('why').textContent=rebuilt?recovery[fault]:accepted?
   'Mira and Jo saw the same failure at R2. Each gets a separate explanation of the recovery at R4.':
   explanation[fault]+' No results leave the verifier.';
 get('detail').hidden=!accepted;
 get('detail').textContent='One verified history. Four independent review records.';
 get('repair').hidden=accepted;
}
for(const button of tests){
 button.addEventListener('click',()=>{
  fault=button.dataset.fault;
  rebuilt=false;
  update();
 });
}
get('repair').addEventListener('click',()=>{
 rebuilt=true;
 update();
 tests.find(b=>b.dataset.fault===fault).focus({preventScroll:true});
});
update();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--emit", choices=("feed", "reviews", "packets"), help="export the original queue"
    )
    args = parser.parse_args()
    if args.emit:
        feed, reviews = fixtures()
        if args.emit == "packets":
            print(canonical(_packets(feed, reviews)))
        else:
            print(canonical(feed if args.emit == "feed" else reviews))
    else:
        print(render(), end="")
