"""Self-contained, interactive replay of a checked review across two services."""

from collections import Counter

from experiments.policy_exchange import study
from premisewire import canonical
from premisewire.pilot_report import _integrity

_METHODS = ("local", "direct", "literal", "json", "program", "stamp")
_FIELDS = ("current", "continuous", "citation")
_OUTCOMES = ("accepted", "stale", "denied", "withheld")


def _counts(row, keys):
    result = {key: row[key] for key in keys}
    if any(type(n) is not int or n < 0 for n in result.values()):
        raise ValueError("invalid cost or count")
    return result


def _desk(desk):
    # Never serialize observations or check results for a desk lacking permission.
    if desk["grant"] != "both":
        return dict(status="denied")
    steps = [
        dict(attempt=step["attempt"], status=step["status"]) if step is not None else None
        for step in desk["steps"]
    ]
    return dict(
        version=desk["version"],
        status=desk["status"],
        truth={name: desk["truth"][name] for name in _FIELDS},
        steps=steps,
    )


def _display(report):
    rows = [
        dict(
            key=row["key"],
            scenario=row["scenario"],
            outcome=row["outcome"],
            sent=_desk(row["sent"]),
            live=_desk(row["live"]) if row["outcome"] != "withheld" else dict(status="skipped"),
            bytes=_counts(row["bytes"], (*_METHODS, "digest")),
        )
        for row in report["rows"]
    ]
    counts = _counts(report["counts"], _OUTCOMES)
    if not rows or Counter(row["outcome"] for row in rows) != Counter(counts):
        raise ValueError("outcome counts disagree with trials")
    cost = {}
    for name in (*_METHODS, "digest"):
        source = report["digest_control"] if name == "digest" else report["cost"][name]
        totals = _counts(source, ("inputs", "payload", "total", "sender", "receiver"))
        if (
            totals["inputs"] + totals["payload"] != totals["total"]
            or sum(row["bytes"].get(name, 0) for row in rows) != totals["payload"]
        ):
            raise ValueError("byte counts disagree with trials")
        cost[name] = totals
    digest = cost.pop("digest")
    if digest["payload"] != cost["stamp"]["payload"]:
        raise ValueError("fingerprint comparison requires equal message bytes")
    return dict(
        rows=rows,
        digest_control=digest,
        rules={v: report["rules"][v] for v in ("v1", "v2")},
        cost=cost,
        counts=counts,
    )


def render():
    """Run both readers before embedding the measured data in one offline page."""
    data = _display(study())
    page = _HTML
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__STUDY__", canonical(data).replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Can we reuse the decision? · PremiseWire</title>
<style>
*{box-sizing:border-box;min-width:0}
:root{--ink:#16363b;--muted:#496267;--line:#d0dbd6;--green:#036550;--mint:#ddf4e9;--rust:#98381d;--peach:#ffe6d8;--navy:#123942;--grey:#edf2f0}
body{margin:auto;max-width:1140px;padding:0 28px;color:var(--ink);background:#f5f7f2;font:16px/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
h1,h2,h3,p,ol,dl,dd,pre{margin:0}
header,.brand,.row,.tabs,.nav,.result,.answer,.badge{display:flex;align-items:center;gap:10px}
header,.row,.answer{justify-content:space-between}
header{padding:15px 0;border-bottom:1px solid var(--line)}
.brand{font-size:21px;font-weight:700;letter-spacing:-.7px}
.brand svg,em,summary{color:var(--green)}
.brand svg{flex:none}
.eyebrow,.number,.label,.badge{font:600 12px/1.4 ui-monospace,Menlo,monospace;letter-spacing:.06em;text-transform:uppercase}
.eyebrow{text-align:right}
p,footer,.eyebrow,.note,dt,small,thead{color:var(--muted)}
h1{font:400 clamp(44px,5.5vw,67px)/1.04 Georgia,serif;letter-spacing:-.05em;margin:22px 0 10px;text-wrap:balance}
.lead{font-size:18px;text-wrap:pretty;margin-bottom:20px}
h2{font-size:22px;line-height:1.25;letter-spacing:-.55px}
h3{display:flex;align-items:center;gap:9px;font-size:19px;letter-spacing:-.4px}
button,select,summary{cursor:pointer;color:inherit;font:600 15px/1.3 system-ui,sans-serif}
select,button{min-height:42px;border:1px solid transparent;border-radius:9px;padding:7px 12px;background:none}
:focus-visible{outline:3px solid #1873d0;outline-offset:2px}
button:hover,select:hover{border-color:currentColor}
summary{width:fit-content;font-size:14px}
.board,.sheet{border:1px solid var(--line);border-radius:17px;background:white;overflow:clip}
.tools{padding:13px 18px;color:white;background:var(--navy);flex-wrap:wrap}
.tools :focus-visible{outline-color:#ffbd7a}
.tabs,.nav{gap:4px}
.nav select,.nav button{background:#204a52;border-color:#698489}
.nav button,.number{display:grid;place-items:center}
.nav button{width:42px;font-size:20px;line-height:1}
.nav select{padding:7px 9px}
.nav :hover{border-color:white}
.tabs button[aria-pressed=true]{color:#004836;background:var(--mint)}
.prompt{padding:16px 22px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.prompt .label{color:var(--muted);text-transform:none;font-size:13px}
.split{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
article{padding:17px 22px;display:flex;flex-direction:column}
article+article{border-left:1px solid var(--line)}
.number{width:26px;height:26px;border-radius:6px;background:var(--grey)}
.badge{padding:4px 8px;border-radius:7px;color:var(--muted);background:var(--grey)}
ol{padding:0;display:flex;list-style:none;margin:15px 0}
li{flex:1;text-align:center;position:relative}
li:not(:first-child)::before,li:not(:last-child)::after{content:"";position:absolute;top:14px;left:0;width:50%;border-top:2px solid #96cbbb}
li:not(:last-child)::after{left:50%}
li.gap::before,li.gap::after{border-color:#b9cbc7;border-top-style:dashed}
.mark{display:grid;position:relative;place-items:center;z-index:1;width:30px;height:30px;margin:0 auto 3px;border-radius:50%;background:var(--green);color:white;font:700 18px/1 system-ui}
li.fail .mark{background:var(--rust)}
li.gap .mark{background:#617479}
li strong,small{display:block;font-size:13px}
small{font-size:12px}
dl{display:flex;flex-wrap:wrap;justify-content:space-around;gap:6px;padding:9px 0;border-block:1px solid var(--line);text-align:center;font-size:14px}
dt{font-size:13px}
dd{font-weight:650}
[data-flag=yes]{color:var(--green)}
[data-flag=no]{color:var(--rust)}
.explanation{margin:12px 0;font-size:14px;flex:1}
.answer{font-weight:600;background:var(--grey);padding:10px 13px;border-radius:9px;font-size:15px}
.answer strong{font-size:18px}
.answer.supported,.result.stale{background:var(--peach);color:var(--rust)}
.answer.refuted,.result.accepted{background:var(--mint);color:var(--green)}
.lock{align-content:center;text-align:center;min-height:140px;flex:1;background:#f5f7f6;margin:16px 0;border-radius:10px;padding:18px}
.lock p{font-size:14px;margin-top:6px}
.result{background:var(--grey);padding:15px 22px;gap:16px}
.result strong{font-size:17px;flex:none}
.result p{font-size:14px;color:var(--ink)}
.foot{padding:13px 22px}
pre{margin:10px 0;padding:12px;background:#f5f8f6;border-radius:9px;white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.5 ui-monospace,Menlo,monospace}
.sources{gap:15px;margin-top:16px}
.sources .label{color:var(--muted)}
.results{margin:24px 0}
.note,footer,details p{font-size:14px}
.note{margin:8px 0 13px}
.sheet{padding:10px 19px}
table{width:100%;border-collapse:collapse;font-size:14px}
td,th{text-align:right;padding:9px 5px;vertical-align:middle}
th:first-child{text-align:left}
th{font-weight:600}
thead th{font-size:13px;font-weight:500}
tbody tr{border-top:1px solid var(--line)}
.measure{width:24%}
.chart{display:flex;align-items:center;gap:12px}
.chart svg{width:100%;height:12px;flex:1;background:#edf2ef;border-radius:3px}
.chart span{min-width:10ch}
.payload rect{fill:#097561}
.total rect{fill:#337485}
.controls{background:white;padding:3px;border:1px solid var(--line);border-radius:11px}
.controls button{min-height:34px;font-size:14px}
.controls button[aria-pressed=true]{background:var(--navy);color:white}
.footnote{margin-top:16px}
footer{padding:15px 0 23px;margin-top:18px;border-top:1px solid var(--line)}
details p{max-width:96ch;margin-top:10px}
[hidden]{display:none!important}
@media(max-width:910px){
 .tools{padding:12px;justify-content:center}
 .tools button{padding:7px 9px}
 .nav{order:-1;justify-content:space-between;width:100%}
 .nav select{flex:1;text-align:center}
 .tools .tabs{flex:1;justify-content:space-between}
 .sheet{padding:7px}
 article{padding:15px}
 .prompt{padding:14px}
 .measure{width:19%}
 .chart{gap:6px}
 .chart span{min-width:9ch}
}
@media(max-width:780px){
 body{padding:0 15px}
 .chart svg{display:none}
 .chart span{min-width:0}
 .chart{justify-content:flex-end}
 .measure{width:auto}
 td,th{padding:8px 4px}
 table{font-size:13px}
 .result{align-items:flex-start;gap:4px;flex-direction:column;padding:12px 15px}
 .foot{padding:12px 15px}
}
@media(max-width:660px){
 body{padding:0 10px}
 .split{grid-template-columns:1fr}
 article+article{border-left:none;border-top:1px solid var(--line)}
 h2{font-size:19px}
 h3,.lead{font-size:16px}
 .brand{font-size:19px;gap:6px}
 .eyebrow{font-size:11px;max-width:146px}
 .tools .tabs{display:grid;grid-template-columns:repeat(6,1fr);width:100%}
 .tools .tabs button{grid-column:span 2}
 .tools button{font-size:14px;padding:6px}
 .tools .tabs button:nth-last-child(-n+2){grid-column:span 3}
 .nav button{font-size:20px}
 .answer{padding:7px 10px}
 .answer strong{font-size:16px}
 .heading{flex-wrap:wrap}
 .controls{flex:1 0 100%;justify-content:space-between}
 .controls button{flex:1;font-size:13px;padding:5px}
 .sources{gap:4px}
 .lock{min-height:100px}
 .sheet table{font-size:12px}
 .sheet td,.sheet th{padding:8px 3px}
 thead th{font-size:11px}
 .sheet td{white-space:nowrap}
 .sheet th:first-child{width:32%}
 .sheet .work{display:none}
 .mobile{display:block}
}
@media(max-width:410px){
 .sheet{padding:7px 5px}
 .sheet table{font-size:11.5px}
 .tools{padding:10px}
 dt{font-size:12px}
 article{padding:13px}
 .tools button{padding:5px 2px;font-size:13px}
 .nav button{font-size:20px}
 .prompt{gap:6px}
 .eyebrow{max-width:106px}
 .sheet td,.sheet th{padding:7px 2px}
}
@media(min-width:661px){.mobile{display:none}}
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
 <span class="eyebrow">Review policies · Offline replay</span>
</header>
<main>
<h1>Can we <em>reuse the decision?</em></h1>
<p class="lead">The sender checks a build. By the time the answer arrives, the rules, jobs or permissions may have changed.</p>
<section class="board" aria-label="Replay a decision">
 <div class="row tools">
  <div class="tabs" id="groups" role="group" aria-label="Example group"></div>
  <div class="nav">
   <button type="button" aria-label="Previous example" id="prev">←</button>
   <select id="trial" aria-label="Example in this group"></select>
   <button type="button" aria-label="Next example" id="next">→</button>
  </div>
 </div>
 <div class="row prompt"><h2>Is another review required?</h2><span class="label">review.required</span></div>
 <div aria-live="polite">
  <div class="split" id="desks"></div>
  <div id="result" class="result"><strong id="action"></strong><p id="finding"></p></div>
 </div>
 <details class="foot">
  <summary>Compare the two rule files</summary>
  <div class="split sources">
   <div><span class="label">Policy v1</span><pre id="v1"></pre></div>
   <div><span class="label">Policy v2</span><pre id="v2"></pre></div>
  </div>
  <p>A leading exclamation mark means the evidence explicitly refutes a claim. Missing evidence leaves it unknown. Both services receive an independently approved copy of each policy.</p>
 </details>
</section>
<section class="results">
 <div class="row heading">
  <h2>What does each approach cost?</h2>
  <div role="group" class="tabs controls" aria-label="Cost measurement">
   <button type="button" id="payload">Messages only</button>
   <button type="button" id="total">With trusted inputs</button>
  </div>
 </div>
 <p class="note" id="counts"></p>
 <div class="sheet">
  <table aria-label="Message bytes for this example and cumulative costs">
   <thead><tr><th scope="col">Method</th><th scope="col">This message</th><th class="work" scope="col">Sender checks</th><th class="work" scope="col">Recipient checks</th><th id="unit" scope="col" class="measure"></th></tr></thead>
   <tbody id="cost"></tbody>
  </table>
  <details class="mobile">
   <summary>Checks by service</summary>
   <table aria-label="Checks for all examples"><thead><tr><th scope="col">Method</th><th scope="col">Sender</th><th scope="col">Recipient</th></tr></thead><tbody id="work"></tbody></table>
  </details>
 </div>
 <p class="note" id="explain"></p>
 <p class="note" id="control"></p>
 <details class="footnote">
  <summary>What travels between services?</summary>
  <p>One owner reads the current jobs locally. Direct lookup forwards a question for a fresh decision. Neither method checks an earlier decision. The other four methods bind the sender’s decision to the evidence and rule, and the recipient checks it again under its own permissions.</p>
  <p>Literal JSON uses hand-coded logic on both sides. Checked JSON includes the IDs of rules that fired. A program contains executable rules and observations. A stamp is a 32-byte fingerprint. A stamp requires both sides to reproduce the same decision independently.</p>
  <p>Trusted inputs include the authorized history, the opening checkpoint, case, target digest, grant, goal and policy identifier. The shared rule methods also count one copy of each rule file per service that uses it. The two direct approaches and literal JSON use rules written into the application.</p>
  <p>Checks count decisions computed by each service. The one-owner row counts its local decisions in the recipient column. The totals count one direction of the replay and exclude transport headers. They do not measure runtime or money saved.</p>
 </details>
</section>
<footer>Local replay · Synthetic build histories. The result checks an earlier decision. It grants no release permission.</footer>
</main>
<script id="study" type="application/json">__STUDY__</script>
<script>
'use strict';
const el=id=>document.getElementById(id);
const data=JSON.parse(el('study').textContent);
const num=n=>n.toLocaleString('en-US');
const node=(tag,text,cls)=>{
 const elem=document.createElement(tag);
 if(text!==undefined)elem.textContent=text;
 if(cls)elem.className=cls;
 return elem;
};
const pretty=s=>s[0].toUpperCase()+s.slice(1);
const answer={supported:'Yes',refuted:'No',unknown:'Unknown',denied:'Hidden',skipped:'No delivery'};
const actions={accepted:'Decision verified',stale:'Decision expired',denied:'Access denied',withheld:'Nothing sent'};
const methods={local:'One owner',direct:'Direct lookup',literal:'Literal JSON',json:'Checked JSON',program:'Program',stamp:'Stamp'};
const menu=el('trial');
const groups={'New rule':[],'New evidence':[],'Same answer':[],'Access':[],'Aligned':[]};
for(const row of data.rows){
 let group='Access';
 if(row.outcome==='accepted')group='Aligned';
 if(row.outcome==='stale'){
  group=row.sent.status===row.live.status?'Same answer':
    row.sent.version!==row.live.version?'New rule':'New evidence';
 }
 groups[group].push(row);
}
let active,metric='payload';

function timeline(steps){
 const chart=node('ol');
 for(const step of steps){
  const ok=step?.status==='supported',fail=step?.status==='refuted';
  const item=node('li',undefined,ok?'pass':fail?'fail':'gap');
  const mark=node('span',ok?'✓':fail?'×':'?','mark');
  mark.setAttribute('aria-hidden','true');
  item.append(mark,node('strong',!step?'Outage':ok?'Pass':fail?'Fail':'Open'),
   node('small',step?'Try '+step.attempt:'No data'));
  chart.append(item);
 }
 return chart;
}
function reasoning(desk){
 const {version,truth:{continuous,citation}}=desk;
 if(continuous==='no')return 'A recorded failure requires a review, even if a later attempt passes.';
 if(version==='v1')return continuous==='yes'?
  'Every recorded check passed. Policy v1 only asks whether the jobs stayed green.':
  'Gaps or unresolved checks leave continuity uncertain.';
 if(citation==='no')return 'Policy v2 requires review because a rerun replaced the original job evidence.';
 return continuous==='yes'&&citation==='yes'?
  'Both conditions hold. The checks stayed green and the original evidence still matches.':
  'The available records cannot establish both continuity and matching evidence.';
}
function desk(item,index){
 const section=node('article'), head=node('div',undefined,'row');
 const title=node('h3');
 title.append(node('span',index?'02':'01','number'),index?'Recipient · Node.js':'Sender · Python');
 head.append(title);
 section.append(head);
 if(item.status==='denied'||item.status==='skipped'){
  const block=node('div',undefined,'lock');
  if(item.status==='skipped'){
   block.append(node('strong','No request received'),node('p','The recipient never runs a check.'));
  }else{
   block.append(node('strong','Permission missing'),node('p','This service cannot inspect the full interval.'));
  }
  section.append(block);
 }else{
  head.append(node('span','Policy '+item.version,'badge'));
  const facts=node('dl');
  for(const [key,name] of [['current','Passing now'],['continuous','Stayed green'],['citation','Proof matches']]){
   const pair=node('div'),value=node('dd',pretty(item.truth[key]));
   value.dataset.flag=item.truth[key];
   pair.append(node('dt',name),value);
   facts.append(pair);
  }
  section.append(timeline(item.steps),facts,node('p',reasoning(item),'explanation'));
 }
 const decision=node('div',undefined,'answer '+item.status);
 decision.append(node('span','Review required'),node('strong',answer[item.status]));
 section.append(decision);
 return section;
}
function explain(row){
 if(row.outcome==='accepted')return 'Both services checked the same history under the same rule. The original answer still applies to that snapshot.';
 if(row.outcome==='denied')return 'The recipient lacks permission to check the full interval. It withholds the decision.';
 if(row.outcome==='withheld')return 'The sender lacks permission to prepare a decision. The recipient gets no message.';
 const change=row.sent.version!==row.live.version?'The rule changed.':
  row.scenario==='outage'?'The latest observation is missing.':
  row.scenario==='restored'?'The job records returned after an outage.':'A later attempt changed the history.';
 return change+' '+(row.sent.status===row.live.status?
  'The answer stayed the same, but the old decision no longer covers these inputs.':
  'The recipient reached a different answer. Request a fresh decision for the current inputs.');
}
function bars(value,maximum){
 const chart=node('div',undefined,'chart');
 const svg=document.createElementNS(document.querySelector('svg').namespaceURI,'svg');
 const rect=document.createElementNS(svg.namespaceURI,'rect');
 svg.setAttribute('aria-hidden','true');
 svg.setAttribute('viewBox','0 0 100 12');
 svg.setAttribute('preserveAspectRatio','none');
 rect.setAttribute('width',String(100*value/Math.max(maximum,1)));
 rect.setAttribute('height','12');
 svg.append(rect);
 chart.append(svg,node('span',num(value)+' B'));
 return chart;
}
function line(body,title){
 const tr=body.insertRow(),th=node('th',title);
 th.scope='row';
 tr.append(th);
 return tr;
}
function costs(row){
 const body=el('cost'),compact=el('work');
 body.replaceChildren();
 compact.replaceChildren();
 const maximum=Math.max(...Object.values(data.cost).map(c=>c[metric]));
 const total=metric==='total';
 body.className=metric;
 for(const key of ['payload','total'])el(key).setAttribute('aria-pressed',String(key===metric));
 el('unit').textContent=total?'All bytes':'All messages';
 for(const [key,title] of Object.entries(methods)){
  const stats=data.cost[key];
  const tr=line(body,title),small=line(compact,title);
  tr.dataset.method=key;
  tr.insertCell().textContent=num(row.bytes[key]??0)+' B';
  for(const field of ['sender','receiver']){
   const td=tr.insertCell();
   td.className='work';
   td.textContent=num(stats[field]);
   small.insertCell().textContent=td.textContent;
  }
  tr.insertCell().append(bars(stats[metric],maximum));
 }
 el('explain').textContent='“This message” follows the selected example. The remaining columns cover all '+data.rows.length+' examples. '+
  (total?'Totals include the trusted inputs needed by each service.':'Message sizes exclude the trusted inputs. Switch views to count both.');
}
function draw(){
 const row=groups[active][menu.selectedIndex];
 el('desks').replaceChildren(desk(row.sent,0),desk(row.live,1));
 el('result').className='result '+row.outcome;
 el('action').textContent=actions[row.outcome];
 el('finding').textContent=explain(row);
 costs(row);
}
function select(name){
 active=name;
 for(const button of el('groups').children)button.setAttribute('aria-pressed',String(button.textContent===name));
 menu.replaceChildren();
 const trials=groups[name];
 trials.forEach((trial,i)=>menu.add(new Option('Example '+(i+1)+' of '+trials.length,String(i))));
 draw();
}
for(const [title,rows] of Object.entries(groups)){
 if(!rows.length)continue;
 const button=node('button',title);
 button.type='button';
 button.addEventListener('click',()=>select(title));
 el('groups').append(button);
}
function step(amount){
 menu.selectedIndex=(menu.selectedIndex+amount+menu.length)%menu.length;
 draw();
}
el('prev').addEventListener('click',()=>step(-1));
el('next').addEventListener('click',()=>step(1));
menu.addEventListener('change',draw);
for(const key of ['payload','total'])el(key).addEventListener('click',()=>{metric=key;draw()});
for(const version of ['v1','v2'])el(version).textContent=data.rules[version];
const control=data.digest_control;
el('control').textContent='The same size is possible without sharing rules. Both the hand-coded fingerprint and the stamp used '+
 num(control.payload)+' B in messages. Including trusted inputs, the fingerprint used '+num(control.total)+' B and the stamp used '+
 num(data.cost.stamp.total)+' B.';
const counts=data.counts;
el('counts').textContent='In '+data.rows.length+' trials, the recipient verified '+counts.accepted+' decisions and rejected '+
 counts.stale+' stale ones. Permissions blocked '+counts.denied+' at receipt and '+counts.withheld+' before sending.';
select(el('groups').firstElementChild.textContent);
</script>
</body>
</html>"""


if __name__ == "__main__":
    print(render())
