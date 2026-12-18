"""Replay checked report delivery from the synthetic review reference study."""

import re

from experiments.review_refs import benchmark
from premisewire import canonical
from premisewire.pilot_report import _integrity


def records():
    """The diagram uses descriptive aliases. Keep opaque tokens out of the page."""
    study = benchmark(details=True)
    for case in study["details"]:
        for label in case["methods"]["refs"]["draft"]:
            if not re.fullmatch(
                r"(?:(?:old|jo|damaged)/)?[a-z][a-z0-9_-]{0,47}\.(?:status|receipt_current)", label
            ):
                raise ValueError("expected a reference alias")
    return study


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
<title>Can this draft still go out? · PremiseWire</title>
<style>
:root {
 --ink:#113734; --muted:#506663; --line:#cbd9d3; --green:#026650;
 --wash:#e3f5ec; --mint:#b9f4d3; --paper:#f6f7f1; --dark:#113b38;
 --rust:#973519; --pale:#ffebdd; --peach:#ffc6a6;
 background:var(--paper); color:var(--ink); font:16px/1.45 system-ui,sans-serif;
 font-variant-numeric:tabular-nums
}
* {box-sizing:border-box; min-width:0}
body {max-width:1180px; margin:auto; padding:20px 30px 24px; overflow-wrap:anywhere}
h1,h2,p,ol,li {margin:0; padding:0}
ol {list-style:none}
header,header strong,.head,.line,.choices,.methods,.result li {display:flex; gap:10px; align-items:center}
header,.head,.line,.result li {justify-content:space-between}
header {padding-bottom:13px; border-bottom:1px solid var(--line)}
header strong {font-size:21px; letter-spacing:-.05em; flex:none}
header strong::before {
 content:""; width:5px; height:21px; margin:0 15px 0 3px; background:var(--green);
 box-shadow:8px 0 0 var(--green),16px 0 0 #65bb9f; transform:skew(-20deg)
}
.label,.stage,.size,.tag,code,.number {
 font:600 12px/1.35 ui-monospace,monospace; letter-spacing:.05em
}
.label,.stage {text-transform:uppercase}
.label {color:var(--muted); text-align:right}
.label::before {content:"●"; color:var(--green); margin-right:6px}
h1 {font:normal clamp(38px,6vw,65px)/1.04 Georgia,serif; letter-spacing:-.055em; margin:21px 0 10px}
em,summary {color:var(--green)}
em {white-space:nowrap}
p,footer {color:var(--muted)}
button,summary,select {font:600 15px/1.35 system-ui,sans-serif; color:inherit; cursor:pointer}
button,select {
 min-height:44px; background:white; border:1px solid var(--line); padding:10px 14px; border-radius:10px
}
button:hover,select:hover {border-color:var(--green)}
:focus-visible {outline:3px solid #155eb5; outline-offset:3px}
.choices {margin:20px 0 10px}
.choices button {white-space:nowrap}
.choices button[aria-pressed=true] {background:var(--dark); border-color:var(--dark); color:white}
.choices label {display:flex; align-items:center; gap:9px; color:var(--muted); margin-left:auto;
 font-size:14px; font-weight:600}
select {width:235px; color:var(--ink)}
#story {font-size:15px; margin-bottom:14px}
#story strong,footer strong {color:var(--ink)}
section {border-radius:17px}
.board {display:grid; grid-template-columns:1.75fr 1fr; gap:14px; margin-bottom:19px}
.plan,.result {padding:21px; display:flex; flex-direction:column; gap:15px}
.plan {background:white; border:1px solid var(--line)}
.stage {color:var(--green)}
.size {color:var(--muted); letter-spacing:0}
.mapping {display:grid; grid-template-columns:1fr 13% 1fr; align-items:start}
h2 {font-size:21px; line-height:1.3; letter-spacing:-.035em}
.mapping ol {margin-top:11px}
.mapping li {background:#f2f5f2; min-height:58px; display:flex; align-items:center;
 gap:10px; border-radius:10px; padding:9px 11px}
.mapping li+li {margin-top:8px}
.mapping li div {font-size:15px; font-weight:650; line-height:1.3}
.mapping small {display:block; font-size:13px; font-weight:500; color:var(--muted); margin-top:2px}
.mapping li[data-issue=true] {background:var(--pale)}
.mapping li[data-issue=true] small {color:var(--rust)}
#sent li {border:1px solid var(--line); background:white}
#sent li[data-issue=true] {border-color:#d88461}
.number {color:var(--muted)}
.tag,code {display:inline-block; border-radius:6px; padding:5px 7px; font-size:13px; letter-spacing:0;
 font-weight:600; color:var(--green); background:var(--wash)}
.tag {flex:none}
[data-issue=true] .tag,[data-issue=true] code {color:var(--rust); background:var(--pale)}
.links {position:relative; align-self:stretch}
#routes {position:absolute; display:block; width:100%; height:100%; color:var(--green)}
#routes path {fill:none; stroke:currentColor; stroke-width:1.7}
#routes .miss {color:var(--rust); stroke-dasharray:4 4}
#routes .moved {color:var(--rust)}
#routes[data-blocked=true] {color:var(--muted); stroke-dasharray:4 4}
.local {color:var(--muted); font-size:14px; margin-top:11px; line-height:1.4}
#explain {border-top:1px solid var(--line); padding-top:12px; margin-top:auto; font-size:14px}
.result {background:var(--dark); --accent:var(--mint); color:white}
.result[data-outcome=wrong] {background:#602816; --accent:var(--peach)}
.result[data-outcome^=withheld] {--accent:var(--peach)}
.result .stage,.result p {color:#daebe4}
.result h2 {color:var(--accent); font-size:clamp(25px,2.5vw,32px); line-height:1.12}
.result ol {display:flex; flex-direction:column}
.result li {padding:9px 0; border-block-start:1px solid #ffffff38; font-size:14px}
.result code {color:var(--accent); background:#0003; font-size:15px}
.result .tag {color:var(--accent); background:#ffffff13; font-size:12px}
.result p {font-size:14px}
.result .blocked {border:1px dashed #ffffff59; color:var(--accent); border-radius:10px;
 text-align:center; padding:18px 8px; font-weight:650}
#reason {margin-top:auto}
#methodsHeading {font-size:19px; margin:0 0 9px}
.methods {align-items:stretch}
.methods button {flex:1; min-height:82px; text-align:left; padding:11px 13px}
.methods strong {display:block; font-size:16px; line-height:1.25}
.methods button[aria-pressed=true] {border-color:var(--green); background:var(--wash);
 box-shadow:inset 0 0 0 1px var(--green)}
.methods span {font-size:13px; font-weight:550}
.methods .line {margin-top:7px; flex-wrap:wrap; gap:4px}
.methods .size {font-size:12px}
.methods [data-outcome=correct] {color:var(--green)}
.methods [data-outcome=wrong] {color:var(--rust)}
.methods [data-outcome^=withheld] {color:var(--muted)}
details {margin-top:18px; padding:13px 0; border-block:1px solid var(--line)}
summary {width:fit-content}
details p,footer {font-size:14px; margin-top:12px}
table {width:100%; border-collapse:collapse; text-align:right; margin-top:12px; font-size:14px}
th,td {padding:9px; border-bottom:1px solid var(--line)}
th {font-weight:600}
th:first-child {text-align:left}
tr[data-current=true] {background:var(--wash)}
@media(max-width:1040px) {
 body {padding:16px 20px}
 .board {grid-template-columns:1.55fr 1fr}
 .plan,.result {padding:17px}
 .mapping li {gap:6px; padding:8px}
 .mapping {grid-template-columns:1.1fr 12% 1fr}
 .mapping li div {font-size:14px}
 .choices {gap:7px}
 .choices button,.choices select {padding-inline:11px}
 .choices select {width:200px}
 .methods {gap:7px}
 .methods button {padding:10px}
 .methods strong {font-size:15px}
}
@media(max-width:880px) {
 .choices {display:grid; grid-template-columns:repeat(4,1fr)}
 .choices label {margin:2px 0; grid-column:1/-1}
 .choices select {flex:1; width:auto}
 .board {grid-template-columns:1fr; gap:10px}
 .plan,.result {gap:12px}
 .mapping {grid-template-columns:1fr 15% 1fr}
 .result {grid-row:1}
 .result li {justify-content:flex-start}
 .result li code {margin-left:auto}
 .result .blocked {padding:11px}
 .methods {display:grid;grid-template-columns:1fr 1fr}
 .methods button {min-height:70px}
}
@media(max-width:610px) {
 body {padding:13px}
 header strong {font-size:18px}
 .label {font-size:11px}
 h1 {margin-top:18px}
 p {font-size:15px}
 .choices {grid-template-columns:1fr 1fr; margin-top:14px}
 .choices button {font-size:14px}
 .mapping h2 {font-size:17px}
 .plan,.result {padding:14px}
 .mapping {grid-template-columns:1fr 13% 1fr}
 .mapping li {display:block}
 .mapping li .tag,.mapping li code {font-size:12px; padding:2px 4px; margin-bottom:4px}
 .number {display:block; margin:2px 0 6px}
 .methods .size {font-size:11px}
 .methods strong {font-size:14px}
 .methods .line {gap:5px 10px}
 .methods span {font-size:12px}
 .stage,.size {font-size:11px}
 table {font-size:13px}
 thead {display:none}
 table,tbody,tr {display:block}
 tr {border-bottom:1px solid var(--line); padding:7px}
 th,td {display:flex; justify-content:space-between; border:none; padding:4px}
 td::before {content:attr(data-title); color:var(--muted)}
}
</style>
</head>
<body>
<header><strong>PremiseWire</strong><span class="label">Offline replay</span></header>
<main>
<h1>Can this draft still <em>go out?</em></h1>
<p>A drafting assistant can send references without copying the values. See what reaches Mira when the review changes.</p>
<div class="choices" role="group" aria-label="Change the scenario">
 <button data-case="ready">As drafted</button>
 <button data-case="reordered">Swap fields</button>
 <button data-case="revoke">Revoke access</button>
 <button data-case="publish">New build</button>
 <label><span id="count">All cases</span><select id="scenario"></select></label>
</div>
<p id="story" aria-live="polite"></p>
<div class="board">
 <section class="plan" aria-label="Draft and host request">
  <div class="head"><span id="method" class="stage"></span><span class="size" id="size"></span></div>
  <div class="mapping">
   <div><h2>Draft sent</h2><ol id="sent"></ol></div>
   <div class="links"><svg id="routes" aria-hidden="true"></svg></div>
   <div><h2>Host request</h2><ol id="wanted"></ol></div>
  </div>
  <p id="explain"></p>
 </section>
 <section class="result" id="result" aria-live="polite" aria-atomic="true" aria-label="Delivery result">
  <div class="head"><span class="stage">Mira’s report</span><span id="cells" class="tag"></span></div>
  <h2 id="outcome"></h2>
  <div id="output"></div>
  <p id="reason"></p>
 </section>
</div>
<h2 id="methodsHeading">Compare delivery methods</h2>
<div class="methods" id="methods" role="group" aria-labelledby="methodsHeading"></div>
<details>
 <summary id="totals">All cases</summary>
 <table aria-labelledby="totals">
  <thead><tr><th>Method</th><th>Correct</th><th>Wrong release</th><th>Valid held</th><th>Invalid held</th><th>Draft bytes</th></tr></thead>
  <tbody id="scores"></tbody>
 </table>
 <p id="scope"></p>
</details>
</main>
<footer><strong>Offline simulation.</strong> This page replays recorded outcomes from synthetic reviews. It does not call a model, contact a build service or authorize a release.</footer>
<script id="data" type="application/json">__DATA__</script>
<script>
const by=id=>document.getElementById(id);
const study=JSON.parse(by('data').textContent);
const methods={refs:'References',copy:'Unchecked copy',checked:'Checked copy',template:'Host template'};
const badges={correct:'Delivered',wrong:'Wrong release',withheld_invalid:'Withheld',withheld_valid:'Valid held'};
const help={
 refs:'Letters stand for opaque references. Only the references travel in the draft. The host checks the entire review queue and the order it requested.',
 copy:'The assistant sends historical values and revisions. The receiver displays them without checking the content or permission to deliver.',
 checked:'The assistant copies the historical values and revisions. The host compares every field with a fresh reading of the requested cells.',
 template:'The host selects and fills each cell directly after checking the queue. It can do this when the report layout is already known.'
};
let selected='refs';
const make=(name,text,cls)=>{
  const el=document.createElement(name);
  if(text!==undefined)el.textContent=text;
  if(cls)el.className=cls;
  return el;
};
const title=id=>id[0].toUpperCase()+id.slice(1);
const field=key=>key==='status'?'Build status':'Receipt matched';
const label=q=>q.id+'.'+q.field;
const bytes=n=>n.toLocaleString('en-US')+' B';
const count=(n,word)=>n+' '+word+(n===1?'':'s');
const aliases=[...new Set(study.details.flatMap(row=>row.methods.refs.draft))];
const menu=by('scenario');
by('count').textContent='All '+study.cases+' cases';
for(const row of study.details)menu.append(new Option(row.title,row.id));
const sample=()=>study.details[menu.selectedIndex];
const shortcuts=document.querySelectorAll('button[data-case]');
for(const button of shortcuts){
  button.addEventListener('click',()=>{menu.value=button.dataset.case;refresh()});
}
menu.addEventListener('change',refresh);
const metrics=['correct','wrong','withheld_valid','withheld_invalid','bytes'];
for(const [key,text] of Object.entries(methods)){
  const b=make('button');
  b.id=key;
  b.append(make('strong',text),make('span',undefined,'line'));
  b.addEventListener('click',()=>{selected=key;refresh()});
  by('methods').append(b);
  const tr=make('tr'),th=make('th',text);
  th.scope='row';
  tr.append(th);
  for(const [i,metric] of metrics.entries()){
    const cell=make('td',study.methods[key][metric].toLocaleString('en-US'));
    cell.dataset.title=document.querySelectorAll('thead th')[i+1].textContent;
    tr.append(cell);
  }
  by('scores').append(tr);
}
by('totals').textContent='Study totals across '+study.cases+' cases';
by('scope').textContent='A fresh host could fill '+study.available+' reports. A wrong release includes any delivery after permission or evidence failed. Each method has its own validity rules. Draft bytes cover the outgoing message only. Sending just the raw values would take '+study.scalar_bytes+' bytes without note IDs, event revisions or context.';
function item(q,mark,hint,bad){
  const line=make('li'),name=make('div',title(q.id));
  name.append(make('small',hint||field(q.field)));
  line.append(mark,name);
  line.dataset.key=label(q);
  line.dataset.issue=String(bad);
  return line;
}
function map(row,result){
  const wanted=by('wanted'),sent=by('sent');
  by('routes').dataset.blocked=String(row.expected===null);
  sent.replaceChildren();
  wanted.replaceChildren();
  if(!result.draft)sent.append(make('li','No assistant draft.','local'));
  for(const [i,entry] of (result.draft||[]).entries()){
    const ref=selected==='refs';
    const parts=ref?entry.split('/'):[];
    const [id,key]=ref?parts.at(-1).split('.'):[entry.id,entry.field];
    const q={id,field:key};
    const origin=parts.length>1?{old:'Earlier desk',jo:'Jo’s draft',damaged:'Changed token'}[parts[0]]:'';
    const mismatch=!row.slots[i]||label(row.slots[i])!==label(q);
    const changed=!ref&&row.expected?.[i]&&entry.after!==row.expected[i].after;
    const alias=ref?'Ref '+String.fromCharCode(65+aliases.indexOf(entry)):null;
    const mark=ref?make('span',alias,'tag'):make('code',String(entry.after));
    const text=origin?origin+' · '+field(key):field(key);
    sent.append(item(q,mark,ref?text:'R'+entry.revision+' · '+text,!!(origin||mismatch||changed)));
  }
  for(const [i,slot] of row.slots.entries()){
    const offered=sent.children[i];
    const bad=result.draft&&(!offered||offered.dataset.issue==='true');
    wanted.append(item(slot,make('span','0'+(i+1),'number'),'',!!bad));
  }
}
function draw(){
  const svg=by('routes');
  svg.replaceChildren();
  if(selected==='template')return;
  const {width:w,top}=svg.getBoundingClientRect();
  const center=el=>el.getBoundingClientRect().top-top+el.offsetHeight/2;
  const targets=Array.from(by('wanted').children);
  for(const from of by('sent').children){
    const to=targets.find(t=>t.dataset.key===from.dataset.key);
    const a=center(from),b=to?center(to):a;
    const end=to?w-2:w*.56;
    const path=document.createElementNS(svg.namespaceURI,'path');
    path.setAttribute('class',!to?'miss':from.dataset.issue==='true'?'moved':'match');
    path.setAttribute('d','M2 '+a+' C'+w*.5+' '+a+' '+w*.5+' '+b+' '+end+' '+b+
      (to?' m-6 -5 l6 5 -6 5':' m0 -6 v12'));
    svg.append(path);
  }
}
function reason(row,result){
  if(result.outcome==='wrong')return row.expected
    ?'Mira received an incorrect report. The copied draft failed to match the required cells, values or order.'
    :'The draft reached Mira even though the host could no longer verify the pending queue.';
  if(result.outcome==='withheld_valid')return 'A valid report was withheld.';
  if(result.outcome==='withheld_invalid'){
    if(!row.expected)return {
      revoke:'Mira lost access to Brief. The host withheld both cells, including Audit.',
      confirm:'The host rechecked the whole queue. A confirmation on Audit also stopped delivery of Brief.',
      publish:'The report belongs to a previous build. The host needs a review against the new publication.',
      damage:'The host checks every packet in the queue. Losing the Relay packet also blocks Brief and Audit.',
      unavailable:'The host needs the history to verify the first change. Both cells stay empty.'
    }[row.id];
    if(row.id==='replacement')return 'The values match, but the references belong to the earlier desk. The host needs fresh references.';
    return 'The draft failed the host’s check. It withheld every cell, including any that were correct.';
  }
  if(row.id==='replacement'&&selected==='checked')return 'The values still match. This check accepts identical answers from another desk.';
  return 'Each value describes the event at its recorded revision. The live build still needs a separate check.';
}
function report(row,result){
  const cells=result.released;
  by('result').dataset.outcome=result.outcome;
  by('outcome').textContent=badges[result.outcome];
  by('cells').textContent=count(cells?.length||0,'cell');
  by('reason').textContent=reason(row,result);
  const out=by('output');
  if(!cells){
    out.replaceChildren(make('p','No values released','blocked'));
    return;
  }
  const list=make('ol');
  for(const cell of cells){
    const li=make('li');
    li.append(make('span',title(cell.id)+' · '+field(cell.field)+' · R'+cell.revision),
      make('code',String(cell.after)));
    list.append(li);
  }
  out.replaceChildren(list);
}
function refresh(){
  const row=sample(),result=row.methods[selected];
  for(const b of shortcuts)b.setAttribute('aria-pressed',String(row.id===b.dataset.case));
  by('story').replaceChildren(make('strong',row.title+' · '),row.description);
  by('method').textContent=methods[selected];
  by('size').textContent=bytes(result.bytes)+' sent';
  by('explain').textContent=help[selected];
  map(row,result);
  report(row,result);
  for(const [i,key] of Object.keys(methods).entries()){
    const b=by(key),m=row.methods[key],state=make('span',badges[m.outcome]);
    state.dataset.outcome=m.outcome;
    b.setAttribute('aria-pressed',String(key===selected));
    b.querySelector('.line').replaceChildren(state,make('span',bytes(m.bytes),'size'));
    by('scores').children[i].dataset.current=String(key===selected);
  }
  draw();
}
new ResizeObserver(draw).observe(document.querySelector('.mapping'));
refresh();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    print(render(), end="")
