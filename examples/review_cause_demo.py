"""Replay a build review between two agents using independently checked explanations."""

import argparse

from premisewire import WireError, canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture
from premisewire.pilot_report import _integrity
from premisewire.recheck import review_updates
from premisewire.review_cause import explain_review, verify_review_cause

_CASE = "handoff"
_HISTORIES = {
    "pass": ("Hidden pass", "PFPFF"),
    "split": ("Receipt first", "PPPFF"),
    "gap": ("Missing result", "PF-FF"),
}


def _history(key):
    run = 7300311 + list(_HISTORIES).index(key)
    samples = [
        None
        if status == "-"
        else _capture(
            run, "e" * 40, 84025, i, "success", "success" if status == "P" else "failure", "success"
        )
        for i, status in enumerate(_HISTORIES[key][1], 1)
    ]
    return build_feed(case_id=_CASE, samples=samples)


def _display(feed, select, revision):
    """Simulate the host keeping a checkpoint after showing Mira a single review."""
    samples = feed["samples"]
    first = build_feed(case_id=_CASE, samples=samples[:1])
    fingerprint = samples[0]["fingerprint"]
    note = dict(
        id="brief",
        instance="original",
        opening=dict(case=_CASE, revision=1, digest=first["digest"], fingerprint=fingerprint),
        baseline=fingerprint,
        select=select,
        confirmed=select,
        grant=select,
        seen=None,
    )
    history = build_feed(case_id=_CASE, samples=samples[:revision])
    row = review_updates(history, case_id=_CASE, expected=history["digest"], notes=[note])[0]
    return dict(note, seen=row["checkpoint"], version=1)


def fixtures():
    """A failure at R2, a passing rerun at R3, then two failures."""
    feed = _history("pass")
    return feed, _display(feed, "status", 2)


def _host(feed):
    # Stand in for two hosts configured by the same trusted collector.
    return dict(case_id=_CASE, reviewer="mira", expected=feed["digest"])


def _delivery(feed, note, later):
    packet = explain_review(feed, note=note, **_host(feed))
    wire = canonical(packet)
    checks = {}
    for key, local in (
        ("same", note),
        ("later", later),
        ("revoked", dict(note, version=2, grant="none")),
    ):
        try:
            received = verify_review_cause(wire, feed, note=local, **_host(feed))
        except WireError as error:
            if key == "same" or "does not match" not in str(error):
                raise
            checks[key] = False
        else:
            if key != "same" or received != packet:
                raise ValueError("unexpected explanation accepted")
            checks[key] = True
    return dict(wire=wire, checks=checks)


def records():
    """Keep the synthetic timeline and checked wire messages separate from private host state."""
    stories = []
    for key, (title, _) in _HISTORIES.items():
        feed = _history(key)
        samples = feed["samples"]
        first = samples[0]["receipt"]
        timeline = [
            dict(status=s["status"], receipt=s["receipt"] == first) if s else None for s in samples
        ]
        deliveries = {}
        for select in ("status", "receipt", "both"):
            notes = [_display(feed, select, i) for i in range(1, len(samples) + 1)]
            deliveries[select] = [
                _delivery(feed, a, b) for a, b in zip(notes[:-1], notes[1:], strict=True)
            ]
        stories.append(dict(id=key, title=title, timeline=timeline, deliveries=deliveries))
    return stories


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
<title>Find the first change · PremiseWire</title>
<style>
:root {
 --paper:#f7f7f3; --ink:#22213c; --soft:#5d5e70; --line:#d9dae2; --indigo:#4941b2;
 --lime:#d7fb88; --fog:#c2c4e1; font:16px/1.45 system-ui,sans-serif;
 background:var(--paper); color:var(--ink); font-variant-numeric:tabular-nums
}
* {box-sizing:border-box; min-width:0}
body {max-width:1104px; margin:auto; padding:20px 32px 28px; overflow-wrap:anywhere}
header,.brand,.row,.group {display:flex; align-items:center; gap:12px}
header,.row {justify-content:space-between}
header {border-bottom:1px solid var(--line); padding-bottom:16px}
.brand {letter-spacing:-.05em; font-size:20px; flex:none}
.brand::before {
 content:""; width:5px; height:22px; background:var(--indigo); margin:0 16px 0 2px;
 box-shadow:8px 0 0 var(--indigo),16px 0 0 #9692f9; transform:skew(-20deg)
}
.label,header span,#graph .mark,#size {
 font:650 12px/1.4 ui-monospace,monospace; letter-spacing:.055em; text-transform:uppercase
}
header span {color:var(--soft); text-align:right}
header span::before {content:"●"; color:#1c7e60; margin-right:6px}
h1,h2,p,ol {margin:0}
h1 {font:normal clamp(34px,5.5vw,58px)/1.1 Georgia,serif; letter-spacing:-.05em; margin:21px 0 9px}
h1 em {color:var(--indigo)}
p,footer {color:var(--soft)}
button,select {
 cursor:pointer; font:600 15px system-ui,sans-serif; border:1px solid var(--line);
 border-radius:8px; padding:10px 14px; background:white; color:var(--ink); min-height:42px
}
button:hover,select:hover {border-color:var(--indigo)}
:focus-visible {outline:3px solid var(--indigo); outline-offset:3px}
#stories {display:flex; gap:8px; margin:20px 0 12px}
#stories button[aria-pressed=true] {color:white; background:var(--indigo); border-color:var(--indigo)}
#history {background:var(--ink); color:white; border-radius:14px; padding:18px 22px 20px}
#history :focus-visible {outline-color:white}
#history select {background:#373654; border-color:#636381; color:white}
#history .label {color:var(--fog)}
#history p {font-size:17px; font-weight:600; color:white; margin-top:2px}
#graph {padding:0; display:grid; grid-template-columns:repeat(5,1fr); margin-top:15px; list-style:none}
#graph .point {
 display:flex; flex-direction:column; align-items:center; justify-content:space-between; padding:10px 0;
 background:none; width:100%; color:white; border:none; font:600 15px/1.45 system-ui,sans-serif
}
#graph button:hover {background:#343354}
#graph button[aria-pressed=true] {background:#393960; box-shadow:inset 0 0 0 2px #9d9df3}
#graph .mark {color:var(--fog)}
#graph .first .mark,#graph .first {color:var(--lime)}
#graph .receipt {color:var(--fog); font-size:13px; font-weight:500}
#graph .stage {display:block; height:48px; width:100%; position:relative; margin:7px 0}
.stage::before,.stage::after,.stage span {
 position:absolute; top:var(--y); content:""; transform:translateY(-50%); left:0; right:0;
 border-top:2px solid #8f8fb0
}
li:first-child .stage::before {left:50%}
li:last-child .stage::before {right:50%}
.stage::after {top:9px; height:30px; left:100%; width:0; transform:none; border:none}
.stage[data-link=step]::after {border-left:2px solid #8f8fb0}
.stage[data-link=gap]::after {top:24px; height:15px; border-left:2px dashed #8f8fb0}
.stage[data-link=gap][data-level=high]::after {top:9px}
.stage span {
 left:50%; width:14px; height:14px; z-index:1; border:3px solid var(--ink); border-radius:50%;
 transform:translate(-50%,-50%); background:white
}
.stage[data-level=high] {--y:9px}
.stage[data-level=low] {--y:39px}
.stage[data-level=gap] {--y:24px}
.stage[data-level=gap]::before {border-top-style:dashed}
.stage[data-level=gap] span {background:var(--ink); border-color:var(--fog)}
#graph .first .stage span {background:var(--lime); box-shadow:0 0 0 3px var(--lime)}
#caption {padding-top:13px; margin-top:14px; border-top:1px solid #4d4c6c; font-size:14px; color:var(--fog)}
#caption strong {color:var(--lime)}
#exchange {display:grid; grid-template-columns:1fr 1fr; gap:14px; margin-top:14px}
article {background:white; border-radius:14px; border:1px solid var(--line); padding:18px 22px}
article .row {min-height:36px}
article .label {color:var(--indigo)}
#size {color:var(--soft); text-transform:none; letter-spacing:0}
h2 {letter-spacing:-.035em; font:650 23px/1.22 system-ui,sans-serif; margin:14px 0 7px}
article p {font-size:15px; min-height:44px}
#test {font-size:14px; padding:7px 10px; min-height:36px}
#reply[data-result=verified] h2 {color:#006a51}
#reply[data-result=rejected] h2 {color:#a43333}
details {border-top:1px solid var(--line); margin-top:12px; padding-top:12px}
summary {cursor:pointer; font-size:14px; font-weight:600; color:var(--indigo)}
pre {white-space:pre-wrap; margin:10px 0 0; font:13px/1.45 ui-monospace,monospace}
footer {font-size:14px; margin-top:20px}
@media(max-width:880px) {
 body {padding:16px 20px}
 #history,article {padding:16px}
 #exchange {gap:10px}
 .row {gap:8px}
 h2 {font-size:20px}
 article .label {font-size:11px}
}
@media(max-width:730px) {
 #exchange {grid-template-columns:1fr}
 article p {min-height:0}
 #history .row {flex-wrap:wrap}
 #history .group {width:100%; justify-content:space-between}
}
@media(max-width:550px) {
 body {padding:12px}
 header {gap:6px; padding-bottom:10px}
 header span {font-size:10px}
 h1 {margin-top:14px}
 header .brand {font-size:18px}
 main>p {font-size:15px}
 #history {padding:14px 9px}
 #history .row {padding:0 4px}
 #history p {font-size:15px}
 #graph .point {font-size:13px}
 #graph .mark {font-size:11px; letter-spacing:0}
 #graph .receipt {font-size:11px; white-space:pre-line; min-height:2.9em}
 #graph {margin-top:8px}
 #stories {display:grid; grid-template-columns:repeat(3,1fr); gap:4px; margin:14px 0 9px}
 #stories button {font-size:13px; padding:7px 4px; text-wrap:balance}
 #history select {padding:6px; font-size:14px}
 #caption {margin:10px 4px 0}
 article {padding:14px}
 #test {font-size:13px; padding-inline:6px}
}
@media(max-width:405px) {
 #graph .mark span {display:block; min-height:1.4em}
 #graph .point {font-size:12px}
 #graph .receipt {font-size:10px}
}
</style>
</head>
<body>
<header><strong class="brand">PremiseWire</strong><span>Offline replay</span></header>
<main>
<h1>Find the <em>first</em> change.</h1>
<p>The last two builds both failed. Can one agent show another what changed since Mira’s last review?</p>
<div id="stories" role="group" aria-label="Build scenario"></div>
<section id="history" aria-label="Simulated shared history">
<div class="row">
<div><div class="label">Shared history</div><p>Choose Mira’s last display.</p></div>
<div class="group">
<label for="scope" class="label">Track</label>
<select id="scope">
<option value="status">Build verdict</option>
<option value="receipt">R1 receipt</option>
<option value="both">Both fields</option>
</select>
</div>
</div>
<ol id="graph" aria-label="Build observations"></ol>
<div id="caption" aria-live="polite"></div>
</section>
<section id="exchange" aria-label="Agent handoff">
<article aria-live="polite" aria-atomic="true">
<div class="row"><span class="label">Agent A · Sender</span><span id="size"></span></div>
<h2 id="cause"></h2>
<p id="why"></p>
<details><summary>Inspect the message</summary><pre id="wire"></pre></details>
</article>
<article id="reply">
<div class="row">
<label class="label" for="test">Agent B · Receiver</label>
<select id="test">
<option value="same">Same context</option>
<option value="later">Later display</option>
<option value="revoked">Access revoked</option>
</select>
</div>
<div aria-live="polite" aria-atomic="true">
<h2 id="decision"></h2>
<p id="reason"></p>
</div>
</article>
</section>
</main>
<footer>Offline simulation with synthetic builds and display records. Verifying a message never approves a release.</footer>
<noscript>Enable JavaScript to explore the recorded handoffs.</noscript>
<script id="data" type="application/json">__DATA__</script>
<script>
const get = id => document.getElementById(id);
const stories = JSON.parse(get('data').textContent);
const verdict = {supported:'Passed',refuted:'Failed'};
const currency = valid => valid ? 'Current' : 'Old';
const points = [];
let story = stories[0], seen = 2;

function describe(cause){
 if(!cause) return ['No new change','This review is still open. The selected facts have stayed the same since R'+seen+'.'];
 const at = 'R'+cause.revision;
 if(cause.kind==='lost') return [at+' · Result missing','No result was available. Even with the same verdict on both sides of the gap, continuity is uncertain.'];
 if(cause.kind==='restored') return [at+' · Results resumed','Mira last saw a gap. The next build has evidence again, so the agent flags the recovery.'];
 const {status,receipt_current} = cause.fields;
 if(status && receipt_current) return [at+' · Both fields changed','The verdict flipped and the R1 receipt stopped matching in the very same build.'];
 if(receipt_current) return [at+' · R1 receipt went stale','Another attempt changed the evidence behind the original receipt. The agent reports only the first relevant change.'];
 const title = at+' · '+status.map(v=>verdict[v]).join(' → ');
 if(status[1]==='supported') return [title,'A passing build sits between failures. Comparing the last two results alone misses it.'];
 return [title,'The first failure after Mira’s last review matters even though the latest two results agree.'];
}
function level(sample,scope){
 if(!sample) return 'gap';
 const high = scope==='receipt' ? sample.receipt : sample.status==='supported';
 return high ? 'high' : 'low';
}
function makePoint(revision){
 const li = document.createElement('li');
 const latest = revision===5;
 const button = document.createElement(latest?'div':'button');
 button.className = 'point';
 button.dataset.revision = revision;
 const mark = document.createElement('span'), key = document.createElement('span');
 mark.className = 'mark';
 mark.append('R'+revision+' ',key);
 const stage = document.createElement('span');
 stage.className = 'stage';
 stage.append(document.createElement('span'));
 stage.setAttribute('aria-hidden','true');
 const state = document.createElement('span'), receipt = document.createElement('span');
 receipt.className = 'receipt';
 button.append(mark,stage,state,receipt);
 if(!latest) button.addEventListener('click',()=>{seen=revision;update()});
 li.append(button);
 get('graph').append(li);
 return {button,key,stage,state,receipt};
}
function update(){
 const scope = get('scope').value;
 const delivery = story.deliveries[scope][seen-1];
 const packet = JSON.parse(delivery.wire), cause = packet.cause;
 for(const tab of get('stories').children){
  tab.setAttribute('aria-pressed',String(tab.dataset.story===story.id));
 }
 story.timeline.forEach((sample,index)=>{
  const revision = index+1, current = revision===seen, first = revision===cause?.revision;
  const {button,key,stage,state,receipt} = points[index];
  button.classList.toggle('first',first);
  if(revision<5) button.setAttribute('aria-pressed',String(current));
  key.textContent = current ? 'Seen' : first ? 'First' : revision===5 ? 'Now' : '';
  const y = level(sample,scope), next = level(story.timeline[index+1],scope);
  stage.dataset.level = y;
  stage.dataset.link = revision===5 || y===next ? 'flat' : y==='gap' || next==='gap' ? 'gap' : 'step';
  state.textContent = sample ? (scope==='receipt'?currency(sample.receipt):verdict[sample.status]) : 'Missing';
  receipt.hidden = scope!=='both';
  receipt.textContent = sample ? currency(sample.receipt)+'\nreceipt' : '—';
  if(revision<5) button.setAttribute('aria-label','Use R'+revision+' as last display · '+state.textContent+
    (receipt.hidden?'':' · '+receipt.textContent)+(first?' · First change':''));
 });
 const caption = document.createElement('strong');
 caption.textContent = cause ? 'First change at R'+cause.revision : 'No new change';
 const hint = scope==='status' ? 'Only the verdict matters.' :
  scope==='receipt' ? 'Old means the R1 receipt no longer matches the evidence.' :
  'The line tracks the verdict. Each point also shows whether the R1 receipt still matches.';
 get('caption').replaceChildren(caption,' · '+hint);
 const [title,why] = describe(cause);
 get('cause').textContent = title;
 get('why').textContent = why;
 get('size').textContent = new TextEncoder().encode(delivery.wire).length+' bytes';
 get('wire').textContent = delivery.wire;
 const test = get('test').value;
 const valid = delivery.checks[test];
 get('reply').dataset.result = valid?'verified':'rejected';
 get('decision').textContent = valid?'Message verified':'Message rejected';
 get('reason').textContent = {
  same:'Agent B starts at R'+seen+' with the same permissions and independently computes the same message.',
  later:'Agent B has a newer display at R'+(seen+1)+'. A message for R'+seen+' cannot explain that review, even if the result looks identical.',
  revoked:'Agent B no longer has permission to compare these fields. The sender’s earlier message cannot restore access.'
 }[test];
}
for(const item of stories){
 const button = document.createElement('button');
 button.dataset.story = item.id;
 button.textContent = item.title;
 button.addEventListener('click',()=>{
  story=item;
  seen=item.id==='split'?1:2;
  get('scope').value=item.id==='split'?'both':'status';
  get('test').value='same';
  update();
 });
 get('stories').append(button);
}
for(let i=1;i<=5;i++) points.push(makePoint(i));
for(const id of ['scope','test']) get(id).addEventListener('change',update);
update();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--emit", choices=("feed", "note", "packet"), help="export the default case"
    )
    args = parser.parse_args()
    if args.emit:
        feed, note = fixtures()
        if args.emit == "packet":
            print(canonical(explain_review(feed, note=note, **_host(feed))))
        else:
            print(canonical(feed if args.emit == "feed" else note))
    else:
        print(render(), end="")
