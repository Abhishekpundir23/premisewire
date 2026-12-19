"""Replay a queue of synthetic reviews offline, optionally with local processing costs."""

import argparse
from collections import Counter
from pathlib import Path

from experiments.policy_queue import study
from experiments.policy_queue.cost import SHAPES, validate
from premisewire import canonical
from premisewire.pilot_report import _integrity
from premisewire.policy_queue import MAX_POLICIES, MAX_QUESTIONS
from premisewire.protocol import MAX_PACKET, decode

_OUTCOMES = {
    "before": "deny",
    "during": "deny",
    "final": "deny",
    "policy": "deny",
    "reorder": "reject",
    "rerun": "reject",
    "restored": "reject",
    "edited": "reject",
    "aligned": "checked",
}


def _count(n):
    if type(n) is not int or not 0 <= n <= 2**53 - 1:
        raise ValueError("invalid queue count")
    return n


def _trial(row):
    # Synthetic history labels can imply a verdict. Omit them, authority records and pins.
    scenario, outcome = row["scenario"], row["outcome"]
    n, policies = _count(row["size"]), _count(row["policies"])
    if (
        scenario not in _OUTCOMES
        or outcome != _OUTCOMES[scenario]
        or not 1 <= policies <= min(n, MAX_POLICIES)
        or n > MAX_QUESTIONS
        or _count(row["bytes"]) != 32
    ):
        raise ValueError("unexpected queue or outcome")
    reads = {k: _count(row["reads"][k]) for k in ("authority", "feed", "policy")}
    expected = {"before": (1, 0, 0), "during": (3, 1, 1), "policy": (3, 1, 1)}
    if tuple(reads.values()) != expected.get(scenario, (policies + 3, 1, policies)):
        raise ValueError("unexpected receiver read counts")
    trial = dict(scenario=scenario, outcome=outcome, size=n, policies=policies, reads=reads)
    if outcome != "checked":
        return trial

    decision = row["decision"]
    if decision["action"] != "checked" or len(decision["answers"]) != n:
        raise ValueError("incomplete checked queue")
    numbers = {}
    answers = []
    for answer in decision["answers"]:
        number = numbers.setdefault(answer["policy"], len(numbers) + 1)
        answers.append(dict(policy=number, goal=answer["goal"], status=answer["status"]))
    if len(numbers) != policies or len({(a["policy"], a["goal"]) for a in answers}) != n:
        raise ValueError("policies or questions disagree with the queue")
    trial["answers"] = answers
    return trial


def _display(report):
    trials = report["rows"]
    if len({row["key"] for row in trials}) != _count(report["histories"]) or len(
        {(row["key"], row["scenario"], row["size"], row["policies"]) for row in trials}
    ) != len(trials):
        raise ValueError("missing histories or duplicate trials")
    rows = [_trial(row) for row in trials]
    counts = {k: _count(report["counts"][k]) for k in ("checked", "deny", "reject")}
    if {row["scenario"] for row in rows} != _OUTCOMES.keys() or Counter(
        row["outcome"] for row in rows
    ) != Counter(counts):
        raise ValueError("incomplete or inconsistent replay")
    return dict(rows=rows, counts=counts, histories=report["histories"])


def render(cost=None):
    """Embed only checked answers, workload counts and optional validated measurements."""
    if cost is not None:
        validate(cost)
    data = _display(study())
    data["cost"] = cost
    if cost is None:
        data["shapes"] = [dict(n=n, policies=p) for n, p in SHAPES]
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
<title>When access changes mid-review · PremiseWire</title>
<style>
*{box-sizing:border-box;min-width:0}
:root{--ink:#16363b;--muted:#496267;--line:#d0dbd6;--green:#036550;--mint:#ddf4e9;--rust:#98381d;--peach:#ffe6d8;--navy:#123942;--grey:#edf2f0}
body{margin:auto;max-width:1140px;padding:0 28px;color:var(--ink);background:#f5f7f2;font:16px/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
h1,h2,h3,p,ol,dl,dd{margin:0}
header,.brand,.row,.tabs,.nav,.result,.chart{display:flex;align-items:center;gap:10px}
header,.row{justify-content:space-between}
header{padding:15px 0;border-bottom:1px solid var(--line)}
.brand{font-size:21px;font-weight:700;letter-spacing:-.7px}
.brand svg,em,summary{color:var(--green)}
.brand svg{flex:none}
.eyebrow,.label{font:600 12px/1.4 ui-monospace,Menlo,monospace;letter-spacing:.06em;text-transform:uppercase}
.eyebrow{text-align:right}
p,footer,.eyebrow,dt,small,thead{color:var(--muted)}
h1{font:400 clamp(42px,5.1vw,67px)/1.04 Georgia,serif;letter-spacing:-.05em;margin:22px 0 10px;text-wrap:balance}
.lead{font-size:18px;text-wrap:pretty;margin-bottom:20px;max-width:96ch}
h2{font-size:22px;line-height:1.25;letter-spacing:-.55px}
h3{font-size:19px;letter-spacing:-.4px}
button,select,summary{cursor:pointer;color:inherit;font:600 15px/1.3 system-ui,sans-serif}
select,button{min-height:42px;border:1px solid var(--line);border-radius:9px;padding:7px 12px;background:white}
:focus-visible{outline:3px solid #1873d0;outline-offset:2px}
button:hover,select:hover{border-color:currentColor}
summary{width:fit-content;font-size:14px;color:var(--green)}
.board,.sheet{border:1px solid var(--line);border-radius:17px;background:white;overflow:clip}
.tools{padding:13px 18px;color:white;background:var(--navy)}
.tools :focus-visible{outline-color:#ffbd7a}
.tabs,.nav{gap:5px}
.tabs button{background:none;border-color:transparent}
.tabs button:hover,.nav button:hover,.nav select:hover{border-color:white}
.tabs button[aria-pressed=true]{color:#004836;background:var(--mint)}
.nav select,.nav button{background:#204a52;border-color:#698489}
.nav button{width:42px;font-size:20px;line-height:1}
.nav select{padding:7px 9px}
.prompt{padding:16px 22px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.prompt .label{color:var(--muted)}
.split{display:grid;grid-template-columns:1.15fr 1fr;align-items:center;gap:24px;padding:20px 22px}
ol{display:flex;list-style:none;margin:17px 0;padding:0}
li{flex:1;text-align:center;position:relative}
li::before,li::after{content:"";position:absolute;top:14px;left:0;width:50%;border-top:2px solid #96cbbb}
li::after{left:50%}
li:first-child::before,li:last-child::after{display:none}
li.skip::before,li.skip::after,li.stop::after{border-color:#b9cbc7;border-top-style:dashed}
.mark{display:grid;position:relative;place-items:center;z-index:1;width:30px;height:30px;margin:0 auto 4px;border-radius:50%;background:var(--green);color:white;font:700 17px/1 system-ui}
li.stop .mark{background:var(--rust)}
li.skip .mark{background:var(--grey);color:var(--muted)}
li strong{display:block;font-size:13px}
dl{display:grid;grid-template-columns:repeat(3,1fr);text-align:center;padding:10px 0;border-top:1px solid var(--line)}
dt{font-size:14px}
dd{font-size:22px;font-weight:650}
dl div+div{border-left:1px solid var(--line)}
.result{align-self:stretch;justify-content:center;flex-direction:column;gap:6px;text-align:center;padding:20px;border-radius:12px}
.deny,.reject{background:#fff0e6;color:var(--rust)}
.checked{background:var(--mint);color:var(--green)}
.result p{font-size:15px;color:var(--ink);max-width:48ch}
.result strong{font-size:23px;letter-spacing:-.5px}
.result select{max-width:100%;margin-top:6px}
.foot{border-top:1px solid var(--line);padding:11px 22px;font-size:14px;background:#fafcfb}
.results{margin:24px 0}
.note,footer,details p{font-size:14px}
.note{margin:9px 0 13px}
.sheet{padding:8px 17px}
table{width:100%;border-collapse:collapse;font-size:14px}
td,th{text-align:right;padding:11px 6px;vertical-align:middle}
th:first-child{text-align:left}
th{font-weight:600}
thead th{font-size:13px;font-weight:500}
tbody tr{border-top:1px solid var(--line)}
.chart{justify-content:flex-end}
.chart svg{height:11px;width:100%;flex:1;background:var(--grey);border-radius:3px}
.chart span{min-width:10ch}
.chart rect{fill:#437783}
tr:last-child rect{fill:var(--green)}
tbody tr:last-child{color:var(--green);font-weight:600}
footer{padding:15px 0 23px;margin-top:18px;border-top:1px solid var(--line)}
details p{max-width:96ch;margin-top:10px}
[hidden],.untimed .timing{display:none!important}
@media(min-width:926px){
 .timing{width:30%}
 .sheet th:first-child{width:16%}
}
@media(max-width:925px){
 .tools{padding:12px;flex-direction:column}
 .tabs,.nav{width:100%}
 .tabs button,.nav select{flex:1;padding:6px;text-align:center}
 .split{gap:12px;padding:15px}
 .chart svg{display:none}
 .chart span{min-width:0}
 .sheet{padding:7px}
 .result{padding:13px}
 .prompt,.foot{padding:13px 15px}
}
@media(max-width:790px){
 body{padding:0 15px}
 dt,td,th{font-size:13px}
 td,th{padding:9px 4px}
 .result strong{font-size:21px}
 .mark{width:26px;height:26px}
 li::before,li::after{top:12px}
}
@media(max-width:700px){
 body{padding:0 10px}
 .split{grid-template-columns:1fr}
 h2{font-size:19px}
 h3,.lead{font-size:16px}
 .brand{font-size:19px;gap:6px}
 .eyebrow{font-size:11px;max-width:120px}
 .tabs{display:grid;grid-template-columns:repeat(2,1fr)}
 .tabs button{font-size:14px}
 .result p{font-size:14px}
 .heading{flex-wrap:wrap}
 .heading select{flex-basis:100%}
 .prompt{gap:6px}
 .prompt .label{font-size:11px}
 .result svg{width:28px;height:28px}
 dl{padding:9px 0 0}
 ol{margin:13px 0}
 .tools{padding:10px}
 .sheet td,.sheet th{font-size:12px;padding:9px 3px}
 .sheet td{white-space:nowrap}
 .sheet th:first-child{width:23%}
 .sheet{padding:5px}
 .foot{font-size:13px}
}
@media(max-width:450px){
 .nav select,.result select{font-size:13px;padding:6px 3px}
 .nav button{width:36px;padding:5px}
 .split{padding:13px 9px}
 .sheet thead th{font-size:11px}
 .sheet td,.sheet th{padding:8px 2px}
 .mark{width:22px;height:22px;font-size:14px}
 li::before,li::after{top:10px}
 li strong,.sheet td{font-size:11px}
 dt{font-size:12px}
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
 <span class="eyebrow">Review queue · Offline replay</span>
</header>
<main>
<h1>What if access changes <em>mid-review?</em></h1>
<p class="lead">One agent sends a 32-byte stamp for a queue of release questions. The recipient checks its own evidence, policies and permissions before returning any answers.</p>
<section class="board" aria-label="Replay a delivery">
 <div class="row tools">
  <div class="tabs" id="groups" role="group" aria-label="Delivery scenario"></div>
  <div class="nav">
   <button type="button" aria-label="Previous example" id="prev">←</button>
   <select id="trial" aria-label="Example in this group"></select>
   <button type="button" aria-label="Next example" id="next">→</button>
  </div>
 </div>
 <div aria-live="polite">
  <div class="row prompt"><h2 id="title"></h2><span class="label" id="size"></span></div>
  <div class="split">
   <div>
    <h3>Permission checks</h3>
    <ol id="checks" aria-label="Access at each checkpoint"></ol>
    <dl>
     <div><dt>Access checks</dt><dd id="authority"></dd></div>
     <div><dt>History reads</dt><dd id="feed"></dd></div>
     <div><dt>Policy reads</dt><dd id="policy"></dd></div>
    </dl>
   </div>
   <div id="result" class="result">
    <svg id="lock" width="36" height="36" viewBox="0 0 36 36" stroke="currentColor" fill="none" stroke-width="2.5" aria-hidden="true">
     <rect x="6" y="15" width="24" height="17" rx="4" fill="none"/>
     <path d="M11 15v-5a7 7 0 0 1 14 0v5M18 21v5"/>
    </svg>
    <strong id="verdict"></strong>
    <p id="finding"></p>
    <select id="question" aria-label="Checked question"></select>
    <p id="answer"></p>
   </div>
  </div>
 </div>
 <p id="summary" class="foot"></p>
</section>
<section class="results" aria-label="Compare local processing">
 <div class="row heading">
  <h2>What does sharing the work save?</h2>
  <select id="workload" aria-label="Local workload"></select>
 </div>
 <p class="note" id="savings" aria-live="polite"></p>
 <div class="sheet">
  <table aria-label="Local work per authorized queue">
   <thead><tr><th scope="col">Method</th><th scope="col">History reads</th><th scope="col">Policy reads</th><th class="timing" scope="col">Median time</th><th class="timing" scope="col">Peak memory</th></tr></thead>
   <tbody id="methods"></tbody>
  </table>
 </div>
 <p class="note" id="method"></p>
 <details>
  <summary>How the two comparisons work</summary>
  <p>The delivery replay checks one ordered stamp at the recipient. The host confirms permission before reading records, after checking the history, after each distinct policy (P1, P2, …) and once more before returning results. A cross marks a changed authorization. A dash marks a skipped check.</p>
  <p>The scenarios identify the change because we scripted it. A stamp mismatch alone cannot tell the recipient what changed. A withdrawal after the final check can arrive too late. The host must enforce fresh access at display time.</p>
  <p>The local comparison uses authorized inputs without sending a stamp. Direct lookup trusts the jobs and uses rules built into the application. Separate checks reload the history and policy for each question. One queue checks the history once, runs each policy once and discards the shared calculation when the request ends.</p>
  <p class="timing">Timing includes local request setup and processing. Peak memory is the median peak traced Python allocation from separate runs. Measurements exclude creating the synthetic histories and approved files, transport and human review.</p>
 </details>
</section>
<footer>Synthetic release histories · Offline replay. A checked answer grants no permission to release a build.</footer>
</main>
<script id="study" type="application/json">__STUDY__</script>
<script>
'use strict';
const el=id=>document.getElementById(id);
const data=JSON.parse(el('study').textContent);
const node=(tag,text,cls)=>{
 const element=document.createElement(tag);
 if(text!==undefined)element.textContent=text;
 if(cls)element.className=cls;
 return element;
};
const size=(n,p)=>n+(n===1?' question':' questions')+' · '+p+(p===1?' policy':' policies');
const scenarios={
 final:['At the end','Access withdrawn at the last check',
        'The recipient finished the work, but the final permission check failed. Even answers computed earlier stay private.'],
 during:['During review','Access withdrawn after the first policy',
         'The recipient detected the withdrawal after loading the first policy. It stopped before reading the next file and returned no partial results.'],
 before:['Before review','Access withdrawn before review',
         'The first permission check failed. The recipient skipped the history and every policy file.'],
 policy:['New rules','The approved policy changed during review',
         'The first policy ran under the earlier approval. The recipient stopped to avoid mixing two sets of rules. A fresh queue is required.'],
 restored:['Restored access','Access withdrawn and restored before delivery',
           'The host recorded a new permission version. Access is back, but the old stamp belongs to an earlier grant.'],
 rerun:['New build','A later build attempt reached the recipient',
        'The recipient checked a newer history. The stamp binds the earlier evidence, even when a conclusion stays the same.'],
 reorder:['New order','The recipient expected a different question order',
          'The stamp covers the order of the questions. Results in one order cannot verify a request in another.'],
 edited:['Edited stamp','The stamp changed in transit',
         'The received bytes differ from the stamp the recipient computed. Passing every permission check is only part of verification.'],
 aligned:['Aligned','Both agents agree on the queue',
          'The stamp matched and every permission check passed. Select a question to inspect its result.']
};
const groups={
 'Withdrawal':['final','during','before'],
 'Policy change':['policy'],
 'Mismatch':['restored','rerun','reorder','edited'],
 'Aligned':['aligned']
};
const trial=el('trial'),question=el('question');
function showQuestion(){
 const item=data.rows[trial.value].answers[question.value];
 el('answer').textContent='Policy '+item.policy+' · '+item.status;
}
function display(){
 const row=data.rows[trial.value];
 const {scenario,outcome,size:n,policies:p,reads}=row;
 el('title').textContent=scenarios[scenario][1];
 el('size').textContent=size(n,p);
 for(const field of ['authority','feed','policy'])el(field).textContent=reads[field];
 const labels=['Start','Jobs',...Array.from({length:p},(_,i)=>'P'+(i+1)),'End'];
 const checks=el('checks');
 checks.replaceChildren();
 labels.forEach((label,i)=>{
  const skip=i>=reads.authority,stop=outcome==='deny'&&i===reads.authority-1;
  const item=node('li',undefined,skip?'skip':stop?'stop':'pass');
  const state=skip?'skipped':stop?'authorization changed':'passed';
  item.setAttribute('aria-label',label+', '+state);
  item.title=label+' · '+state;
  item.append(node('span',skip?'–':stop?'×':'✓','mark'),node('strong',label));
  checks.append(item);
 });
 const checked=outcome==='checked';
 el('result').className='result '+outcome;
 el('lock').toggleAttribute('hidden',checked);
 el('verdict').textContent=checked?n+(n===1?' answer returned':' answers returned'):
     outcome==='deny'?'All '+n+' answers withheld':'Stamp rejected · 0 answers';
 el('finding').textContent=scenarios[scenario][2];
 question.replaceChildren();
 question.hidden=el('answer').hidden=!checked;
 el('answer').textContent='';
 if(checked){
  row.answers.forEach((item,i)=>question.add(new Option((i+1)+' · '+item.goal,i)));
  showQuestion();
 }
}
function choose(button){
 for(const other of el('groups').children)other.setAttribute('aria-pressed',other===button);
 trial.replaceChildren();
 const variants=[];
 for(const name of groups[button.textContent]){
  const choices=data.rows.map((r,i)=>[r,i]).filter(([r])=>r.scenario===name);
  for(const n of new Set(choices.map(([r])=>r.size))){
   const subset=choices.filter(([r])=>r.size===n);
   const label=name==='aligned'?n+(n===1?' question':' questions'):scenarios[name][0];
   variants.push(subset.map(([,i],j)=>new Option(label+' · '+(j+1)+'/'+subset.length,i)));
  }
 }
 for(let j=0;j<Math.max(...variants.map(v=>v.length));j++){
  for(const variant of variants)if(variant[j])trial.add(variant[j]);
 }
 display();
}
for(const name of Object.keys(groups)){
 const button=node('button',name);
 button.type='button';
 button.onclick=()=>choose(button);
 el('groups').append(button);
}
for(const [id,step] of [['prev',-1],['next',1]]){
 el(id).onclick=()=>{
  trial.selectedIndex=(trial.selectedIndex+step+trial.length)%trial.length;
  display();
 };
}
trial.onchange=display;
question.onchange=showQuestion;
choose(el('groups').firstChild);
const {checked,deny,reject}=data.counts;
el('summary').textContent=data.rows.length+' deliveries across '+data.histories+' synthetic histories · '+
 checked+' verified, '+deny+' denied, '+reject+' rejected. No answers returned on denial or rejection.';

const workload=el('workload'),cost=data.cost;
const workloads=cost?cost.rows:data.shapes;
document.body.classList.toggle('untimed',!cost);
const number=n=>n.toLocaleString('en-US',{maximumSignificantDigits:4});
const time=ns=>ns<1000?ns+' ns':ns<1e6?number(ns/1000)+' µs':number(ns/1e6)+' ms';
function chart(value,max,label){
 const cell=node('td'),wrap=node('div',undefined,'chart');
 const svg=tag=>document.createElementNS(el('lock').namespaceURI,tag);
 const bar=svg('svg'),fill=svg('rect');
 bar.setAttribute('aria-hidden','true');
 fill.setAttribute('width',100*value/max+'%');
 fill.setAttribute('height','100%');
 bar.append(fill);
 wrap.append(bar,node('span',label));
 cell.append(wrap);
 return cell;
}
function compare(){
 const row=workloads[workload.value],{n,policies:p}=row;
 const methods=[['direct','Direct lookup',1,0],['full','Separate checks',n,n],['queue','One queue',1,p]];
 el('methods').replaceChildren();
 for(const [key,label,histories,files] of methods){
  const tr=node('tr'),head=node('th',label);
  head.scope='row';
  tr.append(head,node('td',histories),node('td',files));
  if(cost){
   const max=field=>Math.max(...methods.map(([name])=>row[name][field]));
   const {ns,peak_bytes:bytes}=row[key];
   tr.append(chart(ns,max('ns'),time(ns)),chart(bytes,max('peak_bytes'),number(bytes/1024)+' KiB'));
  }
  el('methods').append(tr);
 }
 let savings=n===1?'One question leaves no repeated history reads to share.':
   'One queue avoids '+(n-1)+' repeated history '+(n===2?'read':'reads')+' and '+(n-p)+' repeated policy reads.';
 if(cost){
  const delta=row.full.ns-row.queue.ns;
  savings+=delta===0?' The two checked methods tied on median time.':
   ' Its median time was '+time(Math.abs(delta))+(delta>0?' lower':' higher')+' than separate checks.';
 }
 el('savings').textContent=savings;
}
workloads.forEach(({n,policies},i)=>{
 workload.add(new Option(size(n,policies),i));
 if(n===16&&policies===4)workload.selectedIndex=i;
});
workload.onchange=compare;
compare();
el('method').textContent=cost?
 'Local Python measurements · Medians of '+cost.samples+' authorized requests per method and workload. Direct lookup uses built-in rules.':
 'These counts describe authorized local requests. Include a local cost report to see measured time and memory.';
</script>
</body>
</html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "cost", type=Path, nargs="?", help="JSON from experiments.policy_queue.cost"
    )
    args = parser.parse_args()
    try:
        cost = None
        if args.cost:
            with args.cost.open("rb") as source:
                cost = decode(source.read(MAX_PACKET + 1))
            if cost is None:
                raise ValueError("expected a queue cost report")
        print(render(cost))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
