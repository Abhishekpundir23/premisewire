"""Replay the evidence behind an interrupted build review without a running service."""

from experiments.renewals import benchmark
from premisewire import canonical
from premisewire.pilot_report import _integrity

_SCENARIOS = (
    ("recovered", "Failure and recovery"),
    ("failed", "Failed rerun"),
    ("partial", "Partial rerun"),
    ("proof", "Different proof"),
    ("finish", "Workflow finished"),
    ("outage", "Observer offline"),
    ("restored", "Observer restored"),
    ("producer_revoked", "Sender access lost"),
    ("recipient_revoked", "Reader access lost"),
    ("wrong_cache", "Wrong history"),
    ("lost_ack", "Lost reply"),
)

_METHODS = {"full", "delta", "patch", "endpoint"}
_COUNTS = {"bytes", "control_bytes", "requests", "probes", "retries", "repeated_rows"}
_OUTCOMES = {"stale", "held", "renewed"}


def _complete(row):
    timeline = row.get("timeline", [])
    methods = row.get("methods", {})
    return (
        {"review", "proof", "reason"} <= row.keys()
        and len(timeline) >= 2
        and all(
            event.get("revision") == revision
            and {"status", "run", "attempt", "changed_jobs", "proof_changed"} <= event.keys()
            for revision, event in enumerate(timeline, 2)
        )
        and set(methods) == _METHODS
        and all(
            method.get("outcome") in _OUTCOMES and _COUNTS | {"fallback"} <= method.keys()
            for method in methods.values()
        )
    )


def render(data: dict) -> str:
    """Embed the recorded decisions. The browser never makes a new one."""
    details = data.get("details", {})
    methods = data.get("methods", {})
    if (
        data.get("cases") != len(_SCENARIOS)
        or set(details) != {key for key, _ in _SCENARIOS}
        or set(methods) != _METHODS
        or not all(_complete(row) for row in details.values())
        or not all(
            _OUTCOMES | {"bytes", "control_bytes"} <= counts.keys() for counts in methods.values()
        )
    ):
        raise ValueError("expected the complete renewal study with details=True")

    study = dict(scenarios=_SCENARIOS, methods=methods, details=details)
    page = _HTML
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__STUDY__", canonical(study).replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Can we reuse this review? · PremiseWire</title>
<style>
*{box-sizing:border-box}
:root{--ink:#162f39;--muted:#48606a;--line:#d7dfdb;--teal:#006455;--navy:#123942;--rose:#973627;--paper:#f5f7f2}
body{margin:0 auto;padding:0 30px;max-width:1140px;background:var(--paper);color:var(--ink);font:16px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
h1,h2,h3,p,ol,dl,dd{margin:0}
header,.brand,.nav,.toolbar,.switch,.cost,.choice-top,.result,.aggregate,.count{display:flex;align-items:center}
header,.toolbar,.cost,.choice-top,.result,.count,.aggregate{justify-content:space-between;gap:10px}
header{border-bottom:1px solid var(--line);padding:18px 0;flex-wrap:wrap}
.brand{font-size:21px;letter-spacing:-.7px;font-weight:700;gap:10px}
.brand svg{color:var(--teal)}
.label,.meta{font:600 12px/1.4 ui-monospace,Menlo,monospace;letter-spacing:.05em;text-transform:uppercase}
p,.label,.meta,th{color:var(--muted)}
h1{margin:23px 0 9px;font:400 clamp(39px,5vw,60px)/1.08 Georgia,serif;letter-spacing:-.045em;text-wrap:balance}
.lead{font-size:18px;max-width:70ch;text-wrap:balance;margin-bottom:21px}
.lead b{color:var(--ink);font-weight:600}
.panel,.box{border:1px solid #cad6d1;border-radius:16px;overflow:clip;background:white}
.toolbar{background:var(--navy);padding:13px 22px;color:white}
.toolbar .label{color:#c1e9df}
.nav,.switch{gap:6px}
.nav{width:min(400px,54%)}
button,select{color:inherit;font:inherit;font-weight:600;cursor:pointer;border:1px solid transparent;border-radius:8px;min-height:42px}
button{background:transparent}
.nav button{width:42px;flex-shrink:0;border-color:#65868b;font-size:21px;background:#224b53}
.nav button:hover,#compare:hover{background:#39636a}
#compare{border:1px solid #76a7a3;padding:5px 13px;color:#d4f9ed}
select{background:white;color:var(--ink);min-width:0;flex:1;padding:4px 10px}
button:focus-visible,select:focus-visible,input:focus-visible{outline:3px solid #cf7121;outline-offset:2px}
.switch{cursor:pointer;font-size:14px;font-weight:550}
input{accent-color:var(--teal);width:17px;height:17px;cursor:pointer}
#story{background:#e5f1ed;color:#183c3a;font-size:17px;padding:14px 22px;text-wrap:pretty}
ol{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);position:relative;list-style:none;padding:18px 0 20px}
li{position:relative;min-width:0;padding:0 16px;text-align:center;color:var(--teal);--tint:#d7f4e7}
.refuted,.stale{color:var(--rose);--tint:#fce3db}
.unknown,.held{color:#3c5182;--tint:#e9edf7}
.unavailable,.unseen{color:#54616a;--tint:#eaf0ef}
li:before{content:"";position:absolute;top:42px;left:0;right:0;border-top:2px solid #b5c8c3}
li:first-child:before{left:50%}
li:last-child:before{right:50%}
li.unseen:before{border-top-style:dashed}
.marker{position:relative;display:grid;margin:9px auto 7px;place-items:center;width:34px;height:34px;font-size:21px;line-height:1;border-radius:50%;background:currentColor;box-shadow:0 0 0 6px var(--tint)}
.marker b{color:white}
.unseen .marker{color:#788686}
li h3{margin:11px 0 1px;font-size:21px;letter-spacing:-.035em}
li small{display:block;color:var(--muted);font-size:14px;overflow-wrap:anywhere}
li .job{color:var(--ink);font-weight:550;margin-top:2px}
.note{display:flex;align-items:center;justify-content:space-between;gap:7px;flex-wrap:wrap;border-top:1px solid var(--line);background:#f8faf7;padding:13px 22px;font-size:15px}
.note div{display:flex;gap:8px;align-items:center;color:var(--muted)}
.note strong{color:var(--ink);background:#e5eeea;border-radius:7px;padding:3px 8px}
.note strong.ask{color:#893712;background:#fae8d7}
.note strong.deny{color:var(--rose);background:#fce3db}
.split{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:18px;margin-top:18px}
.box{padding:19px 22px;min-width:0}
h2{font-size:23px;letter-spacing:-.035em;line-height:1.2}
.cost,.result{margin-bottom:9px;flex-wrap:wrap}
.hint{font-size:14px}
#choices{display:grid;gap:5px;margin-top:12px}
.choice{position:relative;width:100%;text-align:left;color:var(--ink);padding:8px 12px 10px;border-color:var(--line)}
.choice[aria-pressed=true]{border-color:var(--teal);box-shadow:inset 0 0 0 1px var(--teal);background:#ecf8f3;color:var(--teal)}
.choice:hover{background:#eff4f3}
.choice .num{font:600 14px/1.3 ui-monospace,Menlo,monospace}
meter{display:block;appearance:none;-webkit-appearance:none;margin-top:7px;width:100%;height:6px;background:#e4ebe8;border:0;border-radius:4px;--bar:#758b94}
meter::-webkit-meter-bar{background:#e4ebe8;border:0;height:6px}
meter::-webkit-meter-optimum-value{background:var(--bar);border-radius:4px}
meter::-moz-meter-bar{background:var(--bar);border-radius:4px}
[aria-pressed=true] meter{--bar:var(--teal)}
#decision{color:var(--teal);background:#d7f4e7;border-radius:7px;font-weight:650;font-size:14px;padding:4px 9px}
#decision.held{background:#e9edf7;color:#3c5182}
#decision.stale{background:#fce3db;color:var(--rose)}
#explain{font-size:17px;color:var(--ink);margin:12px 0 8px;text-wrap:pretty}
dl{margin-top:15px;border-top:1px solid var(--line);padding-top:11px}
.count{font-size:15px;margin:3px 0}
dd,td{font-variant-numeric:tabular-nums;font-weight:600}
#summary{margin:28px 0 8px;font-size:26px}
.aggregate{margin:13px 0 26px}
.aggregate .box{flex:1;padding:0}
table{border-collapse:collapse;width:100%;font-size:15px}
th,td{padding:11px 14px;text-align:right}
th{font-weight:550}
th:first-child{text-align:left}
tbody,tr+tr{border-top:1px solid var(--line)}
thead{background:#eff3f0}
tbody th{color:var(--ink)}
footer{border-top:1px solid var(--line);padding:15px 0 34px;font-size:14px}
noscript{display:block;background:white;padding:15px}
@media(max-width:920px){
 .toolbar{padding:12px 16px}
 .box{padding:16px}
 .split{gap:12px}
 th,td{padding:10px 8px}
}
@media(max-width:800px){
 .note{display:grid;grid-template-columns:1fr 1fr}
 .note .label{grid-column:1/-1}
 .toolbar{display:grid;grid-template-columns:1fr auto}
 .nav{grid-column:1/-1;grid-row:2;width:auto;min-width:0}
 .split{grid-template-columns:1fr}
 #choices{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
 .choice-top{flex-wrap:wrap;gap:2px}
 li{padding:0 10px}
}
@media(max-width:700px){
 body{padding:0 14px}
 header{padding:13px 0}
 .brand{font-size:19px}
 header .label{font-size:10px}
 h1{margin-top:18px}
 .lead,#story{font-size:16px}
 .lead{margin-bottom:15px}
 .split{margin-top:12px}
 #story,.note{padding:12px 14px}
 .toolbar{padding:11px 14px}
 .toolbar .label{font-size:11px}
 .nav button{width:36px}
 #compare{font-size:14px;min-height:37px}
 .note{display:block}
 .note div{margin-top:5px;justify-content:space-between;gap:5px}
 select{font-size:15px;padding:4px}
 ol{grid-auto-flow:row;grid-auto-columns:auto;padding:4px 0 8px}
 li{padding:11px 14px 11px 68px;text-align:left}
 li:before{top:0;bottom:0;left:31px;right:auto;border:0;border-left:2px solid #b5c8c3}
 li:first-child:before{left:31px;top:34px}
 li:last-child:before{right:auto;bottom:calc(100% - 34px)}
 li.unseen:before{border-left-style:dashed}
 .marker{position:absolute;top:18px;left:16px;margin:0;width:32px;height:32px}
 li h3{margin:3px 0 0;font-size:19px}
 li small{font-size:14px}
 table,tbody,tr{display:block}
 thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
 tbody{border:0}
 tr{padding:12px 16px}
 tbody th{display:block;padding:0 0 5px;font-weight:650}
 td{display:flex;justify-content:space-between;gap:8px;padding:2px 0}
 td:before{content:attr(data-label);color:var(--muted);font-weight:450}
}
@media(max-width:485px){
 .nav{gap:4px}
 #choices{grid-template-columns:1fr;gap:6px}
 .note{font-size:14px}
 .note strong{padding:3px 6px}
 #compare{grid-row:3}
 .toolbar{grid-template-columns:minmax(0,1fr)}
 select{font-size:14px}
}
</style>
</head>
<body>
<header>
 <div class="brand">
  <svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden="true">
   <path d="M4 22V7l9 6 10-7v15M4 16l9 6 10-7" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/>
   <circle cx="23" cy="6" r="4" fill="#d35c24"/>
  </svg>
  PremiseWire
 </div>
 <span class="label">Review renewals · Offline</span>
</header>
<main>
 <h1>Can we reuse this review?</h1>
 <p class="lead">Both required checks passed at revision 2. Can a release agent still share that result?
 <b>Does the build need another look?</b></p>
 <noscript>Enable JavaScript to explore the recorded study offline.</noscript>
 <section aria-label="Review history" class="panel">
  <div class="toolbar">
   <label class="label" id="position" for="scenario">Scenario</label>
   <div class="nav">
    <button id="prev" aria-label="Previous scenario">←</button>
    <select id="scenario"></select>
    <button id="next" aria-label="Next scenario">→</button>
   </div>
   <button id="compare">Try endpoints only</button>
  </div>
  <div aria-live="polite" aria-atomic="true">
   <p id="story"></p>
   <ol id="timeline" aria-label="Selected checks at each observation"></ol>
   <div class="note">
    <span class="label">Full review advice</span>
    <div>Verdict only <strong id="status-check"></strong></div>
    <div>Verdict and proof <strong id="proof-check"></strong></div>
   </div>
  </div>
 </section>
 <div class="split">
  <section class="box" aria-labelledby="traffic">
   <div class="cost">
    <h2 id="traffic">Evidence bytes</h2>
    <label for="combined" class="switch"><input id="combined" type="checkbox">Include control messages</label>
   </div>
   <p class="hint">Select a transfer method or compare the simulated shortcut.</p>
   <div id="choices" role="group" aria-label="Delivery method"></div>
  </section>
  <section class="box" aria-labelledby="method" aria-live="polite" aria-atomic="true">
   <div class="result"><h2 id="method"></h2><span id="decision"></span></div>
   <p id="explain"></p>
   <p id="outcome"></p>
   <dl id="metrics"></dl>
  </section>
 </div>
 <section aria-labelledby="summary">
  <h2 id="summary"></h2>
  <p id="finding"></p>
  <div class="aggregate"><div class="box">
   <table aria-label="Study totals by method">
    <thead><tr><th>Method</th><th>Renewed</th><th>Held</th><th>Stale</th><th>Evidence bytes</th><th>Control bytes</th></tr></thead>
    <tbody id="totals"></tbody>
   </table>
  </div></div>
 </section>
</main>
<footer>
 <p>This offline study uses synthetic build histories and two local databases.
 Control messages include offers, live checks, withdrawals and replies. A renewed report covers only the earlier finding.
 Evidence bytes count uncompressed response payloads across both desks after the first read.
 The study excludes requests for evidence, checkpoint and trusted digest delivery, and network overhead.</p>
</footer>
<script id="study" type="application/json">__STUDY__</script>
<script>
'use strict';
const el=id=>document.getElementById(id);
const study=JSON.parse(el('study').textContent);
const select=el('scenario');
const fmt=n=>n.toLocaleString('en-US');
const states={
 supported:['Passed','✓'],refuted:['Failed','×'],unknown:['Unresolved','?'],
 unavailable:['No signal','–'],unseen:['Skipped','…']
};
const follow={retain:'Keep answer',ask:'Ask again',wait:'Wait',deny:'Access lost'};
const names={full:'Full history',delta:'New snapshots',patch:'Job patch',endpoint:'Endpoints only'};
const verdicts={stale:'Stale copy',held:'Withheld',renewed:'Renewed'};
const descriptions={
 full:'Both desks receive the full history, including evidence they already had.',
 delta:'Each desk receives every new snapshot, including unchanged jobs.',
 patch:'Each desk rebuilds the missing history from changed jobs and workflow updates.',
 endpoint:'The simulated shortcut compares the latest verdict with the original one.'
};
let method='patch';

function add(parent,tag,text,style){
 const node=document.createElement(tag);
 if(text!==undefined) node.textContent=text;
 if(style) node.className=style;
 parent.append(node);
 return node;
}

function historyPanel(row,shortcut){
 const history=el('timeline');
 history.replaceChildren();
 row.timeline.forEach((event,i)=>{
  const skipped=shortcut && i>0 && i<row.timeline.length-1;
  const state=skipped?'unseen':event.status;
  const [label,icon]=states[state];
  const item=add(history,'li',undefined,state);
  add(item,'div','Revision '+event.revision,'meta');
  const mark=add(item,'div',undefined,'marker');
  mark.setAttribute('aria-hidden','true');
  add(mark,'b',icon);
  add(item,'h3',label);
  if(skipped){
   add(item,'small','No intermediate check');
   add(item,'small','Try the job patch','job');
  }else if(shortcut && i){
   add(item,'small','Latest verdict only');
   add(item,'small','No job evidence','job');
  }else if(event.attempt===null){
   add(item,'small','Observer offline');
   add(item,'small','No job evidence','job');
  }else{
   add(item,'small','Attempt '+event.attempt+' · '+event.run.replaceAll('_',' '));
   const jobs=event.changed_jobs;
   let change=i===0?'Original review':'No job changes';
   if(jobs.length) change=jobs.join(' + ')+(event.proof_changed?' · New proof':' changed');
   add(item,'small',change,'job');
  }
 });
 for(const [key,value] of [['status-check',row.review],['proof-check',row.proof]]){
  el(key).textContent=follow[value];
  el(key).className=value;
 }
}

function decision(id,m){
 el('method').textContent=names[method];
 el('decision').textContent=verdicts[m.outcome];
 el('decision').className=m.outcome;
 let how=descriptions[method];
 if(method==='endpoint' && m.outcome!=='stale') how+=' It then requests the full history for both desks.';
 if(m.fallback) how+=' One desk needs the full history because its cache differs.';
 el('explain').textContent=how;
 let result;
 if(m.outcome==='stale'){
  result='The simulated reader assumes permission because both verdicts match. It copies the old text without asking either desk. PremiseWire never reopens the expired offer.';
 }else if(m.outcome==='held'){
  if(id==='producer_revoked') result='The build desk withdrew permission to share this report.';
  else if(id==='recipient_revoked') result='The release desk withdrew permission to open this report.';
  else result='The observer is offline. The desks wait for fresh evidence.';
 }else{
  result='Both agents confirm permission again. A new offer lets the reader open the revision 2 result.';
 }
 el('outcome').textContent=result;
 el('metrics').replaceChildren();
 const metrics=[
  ['Evidence requests',m.requests],
  ['Repeated job rows',m.repeated_rows],
  ['Live checks for the new offer',m.probes],
  ['Withdrawal retries',m.retries],
  ['Control bytes',m.control_bytes]
 ];
 for(const [name,value] of metrics){
  const line=add(el('metrics'),'div',undefined,'count');
  add(line,'dt',name);
  add(line,'dd',fmt(value));
 }
}

function chart(row){
 const combined=el('combined').checked;
 el('traffic').textContent=combined?'Message bytes':'Evidence bytes';
 const bytes=m=>m.bytes+(combined?m.control_bytes:0);
 const largest=Math.max(1,...Object.values(row.methods).map(bytes));
 for(const key of Object.keys(names)){
  const button=el(key);
  const value=bytes(row.methods[key]);
  button.setAttribute('aria-pressed',String(key===method));
  button.querySelector('.num').textContent=fmt(value)+' B';
  const bar=button.querySelector('meter');
  bar.max=largest;
  bar.value=value;
 }
}

function draw(){
 const id=select.value;
 const row=study.details[id];
 const m=row.methods[method];
 el('position').textContent='Scenario '+(select.selectedIndex+1)+' of '+select.length;
 el('compare').textContent=method==='endpoint'?'Try the job patch':'Try endpoints only';
 el('story').textContent=row.reason;
 historyPanel(row,m.outcome==='stale');
 decision(id,m);
 chart(row);
}

for(const [id,title] of study.scenarios) add(select,'option',title).value=id;
for(const [key,name] of Object.entries(names)){
 const button=add(el('choices'),'button',undefined,'choice');
 button.id=key;
 const top=add(button,'span',undefined,'choice-top');
 add(top,'span',name);
 add(top,'span',undefined,'num');
 add(button,'meter').setAttribute('aria-hidden','true');
 button.addEventListener('click',()=>{method=key;draw()});
 const totals=study.methods[key];
 const row=add(el('totals'),'tr');
 row.dataset.method=key;
 add(row,'th',name).scope='row';
 const titles=row.closest('table').tHead.rows[0].cells;
 ['renewed','held','stale','bytes','control_bytes'].forEach((field,i)=>{
  add(row,'td',fmt(totals[field])).dataset.label=titles[i+1].textContent;
 });
}
for(const [key,delta] of [['prev',-1],['next',1]]){
 el(key).addEventListener('click',()=>{
  select.selectedIndex=(select.selectedIndex+delta+select.length)%select.length;
  draw();
 });
}
el('compare').addEventListener('click',()=>{method=method==='endpoint'?'patch':'endpoint';draw()});
el('combined').addEventListener('change',()=>chart(study.details[select.value]));
select.addEventListener('change',draw);
el('summary').textContent='Across all '+select.length+' scenarios';
const totals=study.methods;
const savings=totals.delta.bytes-totals.patch.bytes;
el('finding').textContent='Sending job changes used '+fmt(Math.abs(savings))+(savings>=0?' fewer':' more')+
 ' evidence bytes than sending new snapshots. The simulated shortcut reused '+
 totals.endpoint.stale+' stale copies. A copy counts as stale when its authorization has expired, even if its wording still holds.';
draw();
</script>
</body>
</html>"""


if __name__ == "__main__":
    print(render(benchmark(details=True)))
