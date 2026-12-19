"""Inspect synthetic review handoffs across application, queue and contract readers."""

import argparse
from pathlib import Path

from experiments.contracts import study, validate
from premisewire import canonical
from premisewire.pilot_report import _integrity
from premisewire.protocol import MAX_PACKET, decode


def render(report=None):
    """Build a standalone page with only the public, validated synthetic results."""
    if report is None:
        report = study()
    validate(report)
    page = _HTML
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__STUDY__", canonical(report).replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Can we keep our policy engine? · PremiseWire</title>
<style>
:root{color-scheme:light;--ink:#172e43;--dim:#465c70;--line:#d4dfdf;--paper:#f6f8f8;
 --teal:#096958;--mint:#d9f4e8;--hot:#a23b13;--peach:#fff0e3;--night:#102b40;--blue:#24558f}
*{box-sizing:border-box}
body{margin:0 auto;padding:0 30px;max-width:1176px;background:var(--paper);color:var(--ink);
 font:16px/1.45 system-ui,-apple-system,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
header,.row,.wordmark,.mode{display:flex;align-items:center;gap:12px}
.row,header{justify-content:space-between}
header{padding:18px 0;border-bottom:1px solid var(--line);flex-wrap:wrap}
.wordmark{font-size:21px;font-weight:760;letter-spacing:-.045em;gap:7px}
.tag,.mode{font:650 12px/1.4 ui-monospace,Menlo,Consolas,monospace;text-transform:uppercase;letter-spacing:.075em}
.tag{color:var(--dim)}
.mode{color:var(--blue);gap:8px}
.mode::before{content:"";width:9px;height:9px;border-radius:50%;background:currentColor}
h1,h2,h3,p{margin:0}
h1{text-wrap:balance;font:normal clamp(40px,5.6vw,76px)/1.02 Georgia,serif;letter-spacing:-.052em;margin:29px 0 13px}
h1 em{color:var(--teal)}
h2{font-size:23px;line-height:1.25;text-wrap:balance;letter-spacing:-.035em}
h3{font-size:19px;letter-spacing:-.025em}
p,footer{color:var(--dim)}
.intro{font-size:clamp(16px,1.45vw,19px);max-width:85ch;line-height:1.48}
button,select,summary{font:inherit;cursor:pointer;color:inherit;font-weight:620;font-size:15px}
button{background:none;border:none;text-align:left}
button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #1970dc;outline-offset:3px}
select{appearance:auto;max-width:100%;border:1px solid #a6bcc7;background:white;padding:8px 10px;border-radius:8px}
[hidden]{display:none!important}
.panel{background:#fff;border:1px solid var(--line);border-radius:18px}
.board{margin-top:24px;display:grid;grid-template-columns:minmax(210px,25%) minmax(0,1fr)}
aside{padding:22px 18px;border-right:1px solid var(--line)}
aside .tag{display:block;padding:2px 10px;margin-bottom:10px}
#scenarios{display:grid;gap:4px}
#scenarios button{display:flex;align-items:center;justify-content:space-between;gap:8px;
 padding:9px 11px;border-radius:9px;line-height:1.35;min-width:0}
#scenarios button:hover{background:#eaf1f4}
#scenarios button[aria-pressed=true]{background:var(--night);color:white}
#scenarios button::after{content:"→";font-size:17px;line-height:1;visibility:hidden}
#scenarios button[aria-pressed=true]::after{visibility:visible;color:#84efd5}
.detail{min-width:0;padding:24px 28px;align-self:center}
.detail>.row{flex-wrap:wrap;gap:8px}
#story{margin-top:8px;max-width:74ch}
.route{display:grid;grid-template-columns:1fr minmax(125px,.85fr) 1fr;align-items:center;gap:12px;
 color:white;background-color:var(--night);background-image:radial-gradient(#335167 1px,transparent 1px);
 background-size:15px 15px;border-radius:13px;padding:20px 16px;margin:18px 0 12px;text-align:center}
.agent{display:grid;justify-items:center;gap:5px}
.agent svg{width:34px;height:34px;color:#89f4cc}
.agent strong{font-size:18px;letter-spacing:-.02em}
.route .tag{color:#d7e5ed;font-size:11px}
.stamp{position:relative;display:grid;justify-items:center;gap:11px}
.stamp svg{display:block;width:100%;height:15px;color:#9cebd2}
.stamp strong{font:700 14px/1.3 ui-monospace,Menlo,Consolas,monospace;background:var(--mint);color:var(--teal);border-radius:5px;padding:5px 10px}
.outcome{display:flex;align-items:flex-start;gap:14px;padding:14px 18px;border-radius:11px;color:var(--hot);background:var(--peach)}
.outcome.good{color:var(--teal);background:var(--mint)}
.outcome svg{flex:0 0 26px;margin-top:2px}
.outcome p{color:var(--ink);margin-top:3px;font-size:15px}
.foot{margin:12px 0 0;font-size:14px}
.compare{margin-top:26px}
.compare>.row{flex-wrap:wrap;gap:10px}
.sheet{margin-top:12px;padding:3px 20px}
table{width:100%;border-collapse:collapse;text-align:right;font-size:15px}
th,td{padding:14px 8px}
th:first-child{text-align:left;padding-left:0}
th:last-child,td:last-child{padding-right:0}
thead th{font-size:13px;color:var(--dim);font-weight:600;vertical-align:bottom}
tbody tr{border-top:1px solid var(--line)}
tbody th{font-weight:640}
details{margin-top:16px;font-size:15px}
summary{color:var(--teal)}
details p{margin-top:9px;max-width:96ch}
footer{margin:23px 0 30px;padding-top:16px;border-top:1px solid var(--line);font-size:14px}
.detail .tag{display:inline-flex;align-items:center}
#nav{display:flex;max-width:100%;gap:5px;align-items:center}
#nav button{padding:6px 10px;color:var(--ink);font-size:19px;line-height:1.3;border-radius:8px;border:1px solid #a6bcc7}
#nav button:hover{background:#eaf1f4}
#nav select{min-width:0}
#answers{display:grid;margin:12px 0 0;gap:6px;grid-template-columns:repeat(4,minmax(0,1fr))}
#answers div{background:var(--paper);padding:10px;border-radius:9px}
dt{color:var(--dim);font-size:13px;font-weight:600}
dd{margin:2px 0 0;font-size:15px;font-weight:640}
[data-state=conflict]{color:var(--hot)}
[data-state=supported]{color:var(--teal)}
[data-state=unknown]{color:var(--dim)}
#rule{font-size:14px;margin-top:10px}
tbody tr:last-child th{color:var(--teal)}
.cell{color:var(--hot);font-weight:650}
.cell.match{color:var(--teal)}
#scope{font-size:14px;text-wrap:balance;max-width:60ch}
@media(max-width:940px){
 .detail{padding:20px}
 aside{padding:18px 12px}
 .sheet{padding:2px 12px}
 thead th{font-size:12px}
 th,td{padding:13px 6px}
 #answers{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media(max-width:800px){
 body{padding:0 18px}
 .board{grid-template-columns:1fr}
 aside{padding:16px 18px;border-bottom:1px solid var(--line);border-right:none}
 aside .tag{margin-bottom:8px;padding:0}
 #scenarios{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
 #scenarios button{font-size:14px;justify-content:center;text-align:center;padding:9px 4px;border:1px solid var(--line)}
 #scenarios button::after{content:none}
 .detail{padding:18px}
 .route{padding:15px 10px}
 .sheet{padding:0 14px}
 table,tbody{display:block}
 thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
 tbody tr{display:grid;grid-template-columns:1fr 1fr;gap:6px 20px;align-items:end;padding:12px 0}
 tbody tr:first-child{border:0}
 td,tbody th{padding:0}
 td{display:flex;justify-content:space-between;gap:6px;align-items:baseline}
 td::before{content:attr(data-label);font-size:13px;color:var(--dim);text-align:left;font-weight:500}
 tbody th,.cell{font-size:16px;align-self:center}
 .cell{display:block}
 .cell::before{content:none}
}
@media(max-width:540px){
 h1{margin-top:20px;font-size:42px}
 header{gap:6px;padding:13px 0}
 .mode,.tag{font-size:11px}
 .wordmark{font-size:19px}
 .mode{gap:6px}
 h2{font-size:21px}
 h3{font-size:17px}
 .detail,aside{padding:14px}
 .board{margin-top:18px}
 #scenarios{gap:4px}
 #scenarios button{font-size:13px;padding:6px 4px;min-height:42px}
 .outcome{gap:9px;padding:12px}
 .outcome svg{flex:0 0 22px;margin-top:0}
 .stamp strong{font-size:12px;padding:4px 7px}
 .agent strong{font-size:16px}
 .agent svg{width:26px;height:26px}
 .route{gap:5px;grid-template-columns:1fr minmax(86px,.82fr) 1fr;padding:14px 7px}
 .route .tag{font-size:10px}
 .agent{gap:4px}
 tbody tr{display:flex;flex-direction:column;gap:4px;align-items:stretch;position:relative}
 tbody th,.cell{font-size:15px;align-self:stretch;padding-bottom:3px}
 tbody th{padding-right:89px}
 .cell{position:absolute;top:12px;right:0;font-size:14px}
 td::before{font-size:14px}
}
@media(max-width:380px){
 body{padding:0 12px}
 .detail,aside{padding:12px}
 h1{font-size:37px}
 .route{padding:14px 3px}
 #scenarios button{font-size:12px}
 .agent strong{font-size:14px}
 .route .tag{font-size:9px}
 .sheet{padding:0 11px}
 .stamp strong{padding:4px}
}
</style>
</head>
<body>
<header>
 <div class="wordmark">
  <svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden="true">
   <path d="M4 22V7l9 6 10-7v15M4 16l9 6 10-7" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/>
   <circle cx="23" cy="6" r="4" fill="#d35c24"/>
  </svg>
  PremiseWire
 </div>
 <span id="mode" class="mode"></span>
</header>
<main>
<h1>Can we keep our <em>policy engine?</em></h1>
<p class="intro">Release engineering uses Wire. QA uses Rego. Each team checks the same build with its own rules. A shared receipt lets QA detect a disagreement before showing the answers.</p>
<section class="panel board" aria-label="Replay a release review">
 <aside>
  <span class="tag">Choose a scenario</span>
  <div id="scenarios" role="group" aria-label="Scenarios"></div>
 </aside>
 <div class="detail">
  <div class="row">
   <h2 id="title"></h2>
   <span id="count" class="tag"></span>
   <div id="nav" hidden>
    <button id="prev" aria-label="Previous example" type="button">←</button>
    <select id="trial" aria-label="Matching example and policy version"></select>
    <button id="next" aria-label="Next example" type="button">→</button>
   </div>
  </div>
  <p id="story"></p>
  <div class="route" aria-label="Cross-engine review">
   <div class="agent">
    <svg viewBox="0 0 36 36" fill="none" stroke="currentColor" stroke-width="2.5" aria-hidden="true">
     <path d="M6 28V8l12 8L30 8v20M6 20l12 8 12-8" stroke-linejoin="round"/>
     <circle cx="30" cy="8" r="4" fill="#f7ac77" stroke="none"/>
    </svg>
    <strong>Wire</strong><span class="tag">Sender</span>
   </div>
   <div class="stamp">
    <strong>32 bytes</strong>
    <svg viewBox="0 0 160 16" preserveAspectRatio="none" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
     <path d="M5 8h145" stroke-dasharray="6 5"/><circle cx="4" cy="8" r="3" fill="currentColor"/>
     <path d="M146 1l10 7-10 7"/>
    </svg>
    <span class="tag">Receipt</span>
   </div>
   <div class="agent">
    <svg viewBox="0 0 36 36" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round" aria-hidden="true">
     <path d="M13 5c-10 0 0 13-10 13 10 0 0 13 10 13M23 5c10 0 0 13 10 13-10 0 0 13-10 13"/>
     <circle cx="18" cy="18" r="4" fill="#f7ac77" stroke="none"/>
    </svg>
    <strong>Rego</strong><span class="tag">Recipient</span>
   </div>
  </div>
  <div aria-live="polite" aria-atomic="true">
   <div class="outcome" id="outcome">
    <svg viewBox="0 0 26 26" stroke="currentColor" stroke-width="2" fill="none" aria-hidden="true">
     <circle cx="13" cy="13" r="11.5"/><path id="mark" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
    <div><h3 id="verdict"></h3><p id="why"></p></div>
   </div>
   <dl id="answers" hidden></dl>
   <p id="rule"></p>
  </div>
 </div>
</section>
<section class="compare" aria-label="Compare handoff methods">
 <div class="row">
  <h2>How the three approaches compare</h2>
  <span class="tag" id="scope"></span>
 </div>
 <div class="panel sheet">
  <table aria-label="Results for the selected case and totals per method">
   <thead><tr><th scope="col">Method</th><th scope="col">This case</th><th scope="col">Receipt bytes</th><th scope="col">Policy calls</th><th scope="col">Stale without guard</th><th scope="col">Stale with guard</th><th scope="col">False holds</th><th scope="col" class="timing">Median time</th></tr></thead>
   <tbody id="methods"></tbody>
  </table>
 </div>
 <p class="foot">“This case” shows the selected scenario. Counts cover all deliveries. Stale counts show how often an answer could reach a reviewer after a change. The guard checks permission at the moment of use. False holds count current answers unnecessarily withheld.</p>
 <p class="foot" id="measure"></p>
 <details>
  <summary>What does a match prove?</summary>
  <p>The application checks Rego against Rego. The queue checks Wire against Wire. The contract compares Wire with Rego. Each delivery counts one policy call per side that loads its policy. A team independently approves the exact bytes of both policy files for a contract. Each side runs its own file.</p>
  <p>The receipt binds the build history, opening observation, reviewer, permission revision, approved policies, questions and answers. A mismatch by itself cannot identify the cause. This replay knows what changed because the cases are scripted.</p>
  <p>A match covers one input. The rules can disagree on another build. The receipt cannot authenticate its sender or grant permission to release a build. Receipt bytes exclude evidence, policy distribution, credentials and networking.</p>
 </details>
</section>
<footer>PremiseWire · Offline replay on synthetic build histories. No release action is taken.</footer>
</main>
<script id="study" type="application/json">__STUDY__</script>
<script>
'use strict';
const el=id=>document.getElementById(id);
const data=JSON.parse(el('study').textContent);
const measured=data.engine==='opa';
const words={checked:'Matched',deny:'Withheld',missing:'Unavailable',reject:'Rejected'};
const methods={app:'App + Rego',queue:'Wire queue',contract:'Wire → Rego'};
const questions=['Review required','Release approved','Citation reusable','Rerun required'];
const stories={
 split:['Mixed rollout','Two teams get different answers',
  'The build stayed green, but a rerun replaced the cited jobs. The old Wire review rule checks for failures. The new Rego rule also requires review when the citation changes.',
  'Each engine agrees with another copy of itself. Comparing the two engines reveals the disagreement on whether to review.',
  'Check the policy pair before retrying. A match within one engine cannot establish agreement across teams.'],
 aligned:['Matching rules','Both teams agree',
  'The reviewer, build history, policy pair and questions are current. Choose an example to inspect the four answers.',
  'QA reproduced all four answers using its own policy. A match can include a conflict or an unknown answer.'],
 rerun:['New attempt','Same answers, newer evidence',
  'The receiver has a newer build attempt. It reaches the same conclusions, but the old receipt refers to a different history.',
  'The build history changed. Ask the sender for a fresh receipt before reusing its review.'],
 rule:['Policy change','The review rule changed',
  'A policy update reached the receiver before the review arrived. The new rule asks for a fresh review when a rerun replaces the original citation.',
  'The new rule changes the answer. Recompute under the current approved pair of policies.'],
 late:['Late delivery','An old review arrives late',
  'An earlier receipt arrives after the policy rollout. Applying the new rules to this build happens to give the same answers.',
  'The old receipt still refers to a superseded policy. Only a current receipt can confirm which rules the sender used.'],
 missing:['Missing history','The receiver lacks evidence',
  'The sender has a complete build history. QA cannot load its local copy of the evidence needed to check the receipt.',
  'The 32 bytes cannot reconstruct a job history. Restore the missing evidence and verify the receipt again.'],
 withdraw:['Access revoked','Access changes during verification',
  'The reviewer loses access while QA is checking the release. The receiver checks the approval again before returning the answers.',
  'The permission check stops delivery. None of the answers may be shown.'],
 at_use:['Before display','Verification finished, then access changed',
  'QA has already checked the receipt when the reviewer loses access. The application checks permission once more just before displaying the review.',
  'The application stops display. Without this separate guard, a verified answer could reach someone who just lost access.',
  'The host must enforce current permission when it actually displays a result or commits an action.'],
 restored:['Access restored','A restored grant has a new revision',
  'The reviewer lost access and later regained it. The build and rules are unchanged, but the host recorded the interruption.',
  'The receipt refers to the earlier approval. Ask for a fresh receipt under the new permission revision.']
};
function node(tag,text){
 const element=document.createElement(tag);
 element.textContent=text;
 return element;
}
const count=value=>value.toLocaleString('en-US');
function duration(ns){
 const [scale,unit]=ns>=1e6?[1e6,'ms']:ns>=1e3?[1e3,'µs']:[1,'ns'];
 return (ns/scale).toLocaleString('en-US',{maximumSignificantDigits:4})+' '+unit;
}
function compare(row){
 const body=el('methods'),headers=document.querySelectorAll('thead th');
 body.replaceChildren();
 for(const [key,label] of Object.entries(methods)){
  const m=data.methods[key],result=row.outcomes[key];
  const tr=node('tr',''),head=node('th',label),status=node('td',words[result]);
  head.scope='row';
  status.className=result==='checked'?'cell match':'cell';
  tr.append(head,status);
  const cells=[m.bytes,m.calls,m.stale_without_guard,m.stale,m.false_holds].map(count);
  if(measured)cells.push(duration(m.median_ns));
  cells.forEach((value,i)=>{
   const cell=node('td',value);
   cell.dataset.label=headers[i+2].textContent;
   tr.append(cell);
  });
  body.append(tr);
 }
}
let group=[];
const trial=el('trial');
function show(){
 const row=group[trial.selectedIndex],outcome=row.outcomes.contract;
 const [,title,story,why,note]=stories[row.scenario];
 const checked=outcome==='checked';
 el('title').textContent=title;
 el('story').textContent=story;
 el('outcome').classList.toggle('good',checked);
 el('verdict').textContent=checked?'Receipt matched · 4 answers':
   ({reject:'Receipt rejected',deny:'Display blocked',missing:'Verification unavailable'})[outcome]+' · 0 answers';
 el('why').textContent=why;
 el('mark').setAttribute('d',checked?'M7 13l4 4 8-9':'M8 13h10');
 const list=el('answers');
 list.replaceChildren();
 list.hidden=!checked;
 if(checked){
  row.answers.forEach((answer,i)=>{
   const box=node('div',''),status=node('dd',answer);
   status.dataset.state=answer;
   box.append(node('dt',questions[i]),status);
   list.append(box);
  });
 }
 el('rule').textContent=checked?(row.version==='v1'?
  'Version 1 requires review after a recorded failure.':
  'Version 2 also requires review if the cited job evidence changed.'):note||'';
 el('rule').hidden=!el('rule').textContent;
 compare(row);
}
function choose(name){
 for(const button of el('scenarios').children){
  button.setAttribute('aria-pressed',String(button.value===name));
 }
 group=data.rows.filter(r=>r.scenario===name);
 trial.replaceChildren();
 group.forEach(({version},i)=>trial.add(new Option((i+1)+' of '+group.length+' · '+version,i)));
 el('count').textContent=group.length+' deliveries';
 el('count').hidden=name==='aligned';
 el('nav').hidden=name!=='aligned';
 show();
}
for(const [name,[label]] of Object.entries(stories)){
 const button=node('button',label);
 button.value=name;
 button.type='button';
 button.onclick=()=>choose(name);
 el('scenarios').append(button);
}
function move(delta){
 trial.selectedIndex=(trial.selectedIndex+delta+group.length)%group.length;
 show();
}
el('prev').onclick=()=>move(-1);
el('next').onclick=()=>move(1);
trial.onchange=show;
el('mode').textContent=measured?'Recorded OPA run':'Simulated Rego';
el('scope').textContent=data.histories+' histories · '+data.rows.length+' deliveries per method';
el('measure').textContent=measured?
 'Recorded Open Policy Agent run. Median time covers 144 matching handoffs per method. Timings include local process startup for each Rego call and exclude the final display guard.':
 'A test double simulates Rego decisions. Open Policy Agent did not run in this replay. Timing requires a separate measured run.';
document.querySelector('.timing').hidden=!measured;
choose('split');
</script>
</body>
</html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, nargs="?", help="detailed experiments.contracts JSON")
    args = parser.parse_args()
    try:
        report = None
        if args.report:
            with args.report.open("rb") as source:
                report = decode(source.read(MAX_PACKET + 1))
            if type(report) is not dict:
                raise ValueError("expected a replay report")
        print(render(report))
    except (OSError, ValueError):
        parser.error("expected a complete, valid contract replay")


if __name__ == "__main__":
    main()
