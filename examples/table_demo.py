"""Explore the 27 generated release rows and optionally inspect local setup costs."""

import argparse
from pathlib import Path

from experiments.tables import study
from experiments.tables.cost import validate
from premisewire import canonical
from premisewire.pilot_report import _integrity
from premisewire.protocol import MAX_PACKET, decode


def render(cost=None):
    """The example always computes its own rows. External input is limited to costs."""
    if cost is not None:
        validate(cost)
    data = study()
    if cost and any(
        data["versions"][row["version"]]["bytes"] != row["table_bytes"] for row in cost["rows"]
    ):
        raise ValueError("costs refer to different table sizes")
    page = _HTML
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DEMO__", canonical(dict(study=data, cost=cost)).replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Portable decision tables · PremiseWire</title>
<style>
:root{
 color-scheme:light;--ink:#102f3b;--dim:#46616a;--edge:#d3deda;--mint:#a3f0d5;--teal:#006456;
 --ice:#eff4f3;--sky:#204c90;--rust:#983b12;--sand:#fff1de;--orange:#d56726;
 --mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace;
}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0 auto;padding:0 28px;max-width:1192px;background:#f5f7f3;color:var(--ink);
 font:16px/1.45 system-ui,-apple-system,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
header,.brand,.bar,.inline,.switch{display:flex;align-items:center}
header,.bar{justify-content:space-between;gap:10px;flex-wrap:wrap}
header{padding:17px 0;border-bottom:1px solid var(--edge)}
.brand{font-weight:760;font-size:21px;letter-spacing:-.04em;gap:7px}
.tag{font:650 12px/1.4 var(--mono);letter-spacing:.07em;text-transform:uppercase;color:var(--dim)}
header .tag{color:var(--teal);display:flex;align-items:center;gap:9px}
header .tag:before{content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
h1,h2,h3,p,fieldset,legend,pre,dl,dd{padding:0;margin:0}
h1{font:normal clamp(41px,5.55vw,76px)/1.06 Georgia,serif;letter-spacing:-.05em;margin:25px 0 11px;text-wrap:balance}
h1 em{color:var(--teal)}
h2{font-size:22px;line-height:1.23;letter-spacing:-.035em}
h3{font-size:18px;letter-spacing:-.025em;line-height:1.3}
p,footer,dt{color:var(--dim)}
.intro{font-size:clamp(16px,1.4vw,19px);line-height:1.5;max-width:95ch;text-wrap:pretty}
button,input,summary,label{font:inherit;cursor:pointer}
button{background:none;border:0;color:inherit}
button:focus-visible,summary:focus-visible,input:focus-visible+span{outline:3px solid #2081da;outline-offset:3px}
.inline{gap:8px;flex-wrap:wrap}
.panel{background:white;border:1px solid var(--edge);border-radius:17px}
.workbench{margin-top:24px}
.top{display:grid;grid-template-columns:minmax(260px,30%) minmax(0,1fr)}
.editor{margin:-1px 0 0 -1px;border-radius:17px 0 0;background:#113646;color:#fff;padding:22px 24px}
.editor .tag{background:#254b59;color:#d9ecec;border-radius:6px;padding:4px 8px;letter-spacing:.11em;font-size:14px}
fieldset{border:0;min-width:0;margin-top:16px}
legend{font-size:15px;font-weight:550;margin-bottom:6px}
.switch{padding:3px;gap:3px;border-radius:8px;background:var(--ice)}
.editor .switch{background:#062736}
label{flex:1;position:relative;text-align:center;font-size:14px;font-weight:600}
input{position:absolute;opacity:0;inset:0;width:100%;height:100%;margin:0}
label span{display:block;padding:7px 5px;border-radius:6px;line-height:1.3}
input:hover+span{box-shadow:0 0 0 1px currentColor inset}
input:checked+span{color:white;background:var(--ink)}
.editor input:checked+span{background:var(--mint);color:#0a4439}
.editor input:focus-visible+span{outline-color:#ffd490}
.keys,.answer{padding:22px 25px}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;color:var(--dim);font-size:14px;font-weight:550}
.legend span{display:flex;gap:7px;align-items:center}
.legend span:before{content:"";width:11px;height:11px;border:1px solid #bbc9c8;border-radius:3px;background:var(--ice)}
.legend .diff:before{background:var(--sand);border-color:var(--orange)}
#slices{margin-top:15px;display:grid;gap:18px;grid-template-columns:repeat(3,minmax(0,1fr))}
.slice{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.slice .tag{grid-column:1/-1;margin:0 0 4px}
.key{min-height:42px;border-radius:7px;font:650 15px/1 var(--mono);letter-spacing:.06em;
 background:var(--ice);color:#39545f;border:1px solid #e5ece9;position:relative;padding:6px 0}
.key.diff{background:var(--sand);color:var(--rust);border-color:#f2ccb0}
.key.diff:before{content:"";position:absolute;right:4px;top:4px;width:5px;height:5px;background:currentColor;border-radius:50%}
.key:hover{border-color:currentColor}
.key[aria-pressed=true]{background:var(--teal);color:white;border-color:var(--teal);
 box-shadow:0 0 0 2px white,0 0 0 4px #007969}
.key[aria-pressed=true]:before{background:#ffca8e}
.key[aria-pressed=true]:focus-visible{outline:3px solid #2081da;outline-offset:2px;box-shadow:none}
.hint{font-size:14px;margin-top:15px}
.output{display:grid;grid-template-columns:minmax(295px,40%) minmax(0,1fr);border-top:1px solid var(--edge)}
.answer{align-self:center}
#heading{font-size:23px;line-height:1.24;margin-top:6px;letter-spacing:-.035em}
#reason{margin-top:8px;font-size:15px}
.codes{font:600 14px/1.5 var(--mono);display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:14px}
.codes b{font-size:12px;color:var(--dim);font-weight:600}
.codes>span{border:1px solid var(--edge);border-radius:6px;padding:5px 8px;word-spacing:2px}
.codes strong{color:var(--teal)}
.sheet{align-self:center;padding:12px 22px 15px}
table{width:100%;border-collapse:collapse;text-align:left}
th,td{padding:8px 10px}
tbody tr{border-top:1px solid #dee6e4}
thead th{font:650 12px/1.4 var(--mono);color:var(--dim);text-transform:uppercase;letter-spacing:.05em}
tbody th,td{font-size:15px;font-weight:610;line-height:1.4}
tbody th{width:41%;font-weight:550}
tbody td{width:29.5%}
[data-state=supported]{color:var(--teal)}
[data-state=refuted]{color:var(--sky)}
[data-state=conflict]{color:var(--rust)}
[data-state=unknown]{color:var(--dim)}
tr.diff{background:var(--sand)}
tr.diff th{box-shadow:3px 0 0 var(--orange) inset}
.receipt{display:flex;align-items:center;gap:15px;border-top:1px solid #c9e1d8;padding:15px 24px;
 background:#e6f4ed;border-radius:0 0 17px 17px}
.receipt svg{flex:0 0 30px;color:var(--teal)}
.receipt p{font-size:15px;margin-top:2px;color:#294e4b}
details,footer,.note{font-size:14px;color:var(--dim)}
summary{font-weight:650;color:var(--teal);width:fit-content}
details{margin:16px 0}
details p{margin:10px 0}
.files{display:grid;gap:16px;grid-template-columns:repeat(2,minmax(0,1fr))}
.file{padding:14px 17px}
.file p,pre{font:13px/1.55 var(--mono)}
pre{white-space:pre-wrap;color:var(--ink)}
pre .active{background:#ffdcad;color:#733000}
#budget{margin-top:27px}
#versions{min-width:145px}
#paths label{flex:1 0 auto;white-space:nowrap}
#budget .panel{margin-top:13px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
#budget .sheet{align-self:start;padding:16px 20px}
#budget td{text-align:right;width:auto}
#budget tbody th{width:60%}
#budget thead th:last-child{text-align:right}
#budget .switch span{padding:7px 11px}
.chart{padding:24px;border-right:1px solid var(--edge)}
.chart .bar{align-items:start}
#breakEven{display:block;color:var(--teal);font:normal 40px/1.15 Georgia,serif;letter-spacing:-.04em}
.chart svg{display:block;width:100%;height:125px;border-bottom:1px solid var(--edge);margin-top:7px}
.chart svg line{vector-effect:non-scaling-stroke}
.chartkey{margin-top:14px;font-size:14px;color:var(--dim);gap:16px}
.chartkey span:before{display:inline-block;content:"";width:22px;border-top:3px solid var(--teal);margin:0 6px 4px 0}
.chartkey span:last-child:before{border-color:var(--rust);border-top-style:dashed}
#setup{margin:10px 0 0;font-size:15px}
.axis{font:600 12px/1.5 var(--mono);color:var(--dim);margin-top:5px}
.note{margin:12px 0 0}
footer{margin:22px 0 32px;padding-top:15px;border-top:1px solid var(--edge)}
@media (max-width:1000px){
 .editor{padding:18px}
 .keys,.answer{padding:18px}
 .sheet{padding:10px 12px}
 #slices{gap:12px}
 .slice{gap:6px}
 .key{font-size:14px}
 .codes{gap:6px;font-size:13px}
 .codes>span{padding:4px 6px}
 th,td{padding:8px}
}
@media (max-width:850px){
 body{padding:0 18px}
 .top{grid-template-columns:1fr}
 .editor{border-radius:17px 17px 0 0;margin:-1px -1px 0;padding:16px 18px}
 .editor fieldset{margin-top:11px}
 #facts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
 legend{font-size:14px}
 label{font-size:13px}
 .sheet{padding:8px 12px}
 .answer{padding-right:2px}
 .codes{font-size:12px;gap:5px}
 .codes>span{word-spacing:0}
 .receipt{padding:15px 18px}
 #budget .sheet{padding:14px}
 .chart{padding:20px}
}
@media(max-width:740px){
 #facts{display:block}
 .editor fieldset{display:grid;grid-template-columns:minmax(0,1fr) minmax(240px,55%);gap:6px;align-items:center}
 legend{float:left;margin:0}
 .output{grid-template-columns:1fr}
 .answer{padding:16px 18px 5px}
 .sheet{padding:9px 13px 15px}
 .codes{font-size:14px;gap:9px}
 .codes>span{padding:5px 9px;word-spacing:2px}
 #budget .panel,.files{grid-template-columns:1fr}
 .chart{border-right:0;border-bottom:1px solid var(--edge)}
 h2{font-size:20px}
}
@media(max-width:575px){
 body{padding:0 12px}
 h1{font-size:clamp(37px,9.7vw,51px);margin-top:22px}
 header{padding:12px 0}
 .brand{font-size:18px}
 header .tag{font-size:10px}
 .top{display:flex;flex-direction:column}
 .workbench{margin-top:18px}
 .editor,.keys{padding:16px}
 #facts fieldset{display:block}
 legend{float:none;margin-bottom:4px}
 .hint{font-size:13px;margin-top:12px}
 #slices{margin-top:12px;gap:8px}
 .slice{gap:5px}
 .slice .tag{font-size:11px;letter-spacing:0;text-align:center}
 .key{font-size:12px;letter-spacing:0}
 .key.diff:before{width:4px;height:4px;top:3px;right:3px}
 .answer{padding:14px 15px 6px}
 .receipt{padding:15px}
 .receipt svg{display:none}
 .codes{font-size:13px;gap:6px}
 .codes>span{padding:4px 6px;word-spacing:0}
 .sheet{padding:8px 9px 13px}
 th,td{padding:9px 5px}
 tbody th,td{font-size:14px}
 thead th{font-size:11px}
 .chart{padding:16px}
}
@media(max-width:430px){
 #slices{grid-template-columns:1fr;gap:10px}
 .slice{grid-template-columns:repeat(9,minmax(0,1fr));gap:5px}
 .slice .tag{text-align:left;margin:0}
 .key{min-height:36px;font-size:11px}
 .key.diff:before{width:3px;height:3px}
 .keys{padding:15px 11px}
 .intro{font-size:15px}
 .brand{font-size:17px}
 .tag,header .tag{letter-spacing:.025em}
 .codes{font-size:12px}
 .codes>span{padding:5px}
 .legend{font-size:13px}
}
@media(max-width:350px){
 .slice{grid-template-columns:repeat(3,minmax(0,1fr))}
 .codes{font-size:11px}
 .codes>span{padding:4px}
 tbody th,td{font-size:13px}
 th,td{padding:9px 3px}
 header .tag{font-size:9px}
 .brand{gap:4px}
}
</style>
</head>
<body>
<header>
 <div class="brand">
  <svg width="27" height="27" viewBox="0 0 28 28" fill="none" aria-hidden="true">
   <path d="M4 22V7l9 6 10-7v15M4 16l9 6 10-7" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/>
   <circle cx="23" cy="6" r="4" fill="#d35c24"/>
  </svg>
  PremiseWire
 </div>
 <span class="tag" id="mode">Offline example</span>
</header>
<main>
<h1>One policy, <em>27 combinations</em></h1>
<p class="intro">A release team turns one Rego policy into a table that agents can use offline. In v2, a change to the cited jobs triggers review even if every check passed.</p>
<section class="panel workbench" aria-label="Compare two revisions">
 <div class="top">
  <div class="editor">
   <div class="bar"><h2>Set the facts</h2><span class="tag" id="key"></span></div>
   <div id="facts"></div>
  </div>
  <div class="keys">
   <div class="bar"><h2>Choose a row</h2>
    <div class="legend"><span class="diff" id="changed"></span><span id="same"></span></div>
   </div>
   <div id="slices" role="group" aria-label="Table keys. Use arrow keys to move between rows."></div>
   <p class="hint">Read the facts in order. Y means yes, N means no and U means unknown. The dot marks a changed answer.</p>
  </div>
 </div>
 <div class="output" aria-live="polite" aria-atomic="true">
  <div class="answer">
   <div class="tag" id="selected"></div>
   <h2 id="heading"></h2>
   <p id="reason"></p>
   <div class="codes" aria-label="Selected rows in the generated files">
    <span><b>v1</b> <strong id="old"></strong></span><span aria-hidden="true">→</span>
    <span><b>v2</b> <strong id="new"></strong></span>
   </div>
  </div>
  <div class="sheet">
   <table aria-label="Decisions for the selected facts">
    <thead><tr><th scope="col">Decision</th><th scope="col">v1</th><th scope="col">v2</th></tr></thead>
    <tbody id="results"></tbody>
   </table>
  </div>
 </div>
 <div class="receipt">
  <svg width="30" height="34" viewBox="0 0 30 34" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
   <path d="M4 3h22v27l-6-3-5 3-5-3-6 3Z" stroke-linejoin="round"/>
   <path d="M10 10l10 10m0-10L10 20" stroke-linecap="round"/>
  </svg>
  <div><h3 id="stale"></h3><p id="scope"></p></div>
 </div>
</section>
<details id="inspect">
 <summary>Inspect the generated tables</summary>
 <p>Each row starts with three input letters. The next four letters give the decisions in goal order.
 S means supported, R refuted, C conflict and U unknown. The highlight follows the selected key.</p>
 <div class="files"></div>
</details>
<section id="budget" hidden aria-label="Local cost comparison">
 <div class="bar">
  <h2>When does setup pay off?</h2>
  <div class="switch" id="versions" role="radiogroup" aria-label="Measured policy revision"></div>
 </div>
 <div class="panel">
  <div class="chart">
   <div class="bar">
    <div aria-live="polite"><p class="tag">Break-even estimate</p><strong id="breakEven"></strong></div>
    <div id="paths" class="switch" role="radiogroup" aria-label="Table loading method"></div>
   </div>
   <p id="setup"></p>
   <div class="inline chartkey"><span id="tableLine"></span><span>OPA CLI</span></div>
   <svg viewBox="0 0 360 120" preserveAspectRatio="none" role="img" id="chart" aria-label="Projected total time by number of reads">
    <path d="M0 5h360M0 60h360M0 115h360" stroke="#d8e3df" fill="none"/>
    <line id="tableCost" stroke="#006456" stroke-width="3"/>
    <line id="opaCost" stroke="#983b12" stroke-width="3" stroke-dasharray="7 4"/>
    <line id="marker" stroke="#102f3b" stroke-dasharray="3 3" stroke-width="1.5"/>
   </svg>
   <div class="bar axis"><span>0 reads</span><span id="maxTime"></span><span id="end"></span></div>
  </div>
  <div class="sheet">
   <table aria-label="Measured processing time"><thead><tr><th scope="col">Local path</th><th scope="col">Median per read</th></tr></thead>
    <tbody id="times"></tbody>
   </table>
   <p id="size" class="note"></p>
  </div>
 </div>
 <p class="note" id="method"></p>
</section>
<footer>
 <p id="origin"></p>
 <p>These are synthetic inputs. Some combinations cannot occur in a real build. No answer authorizes a release.</p>
</footer>
</main>
<script type="application/json" id="demo">__DEMO__</script>
<script>
'use strict';
const { study, cost } = JSON.parse(document.getElementById('demo').textContent);
const el = id => document.getElementById(id);
function make(tag, text, css) {
 const element = document.createElement(tag);
 element.textContent = text;
 if (css) element.className = css;
 return element;
}
function radio(group, name, value, label, action) {
 const control = make('input', '');
 control.type = 'radio';
 control.name = name;
 control.value = value;
 control.onchange = action;
 const box = make('label', '');
 box.append(control, make('span', label));
 group.append(box);
 return control;
}
const states = { Y:'Yes', N:'No', U:'Unknown' };
const inputs = ['Checks passing now?', 'Passed throughout?', 'Cited jobs still match?'];
const questions = ['Review required', 'Release approved', 'Citation reusable', 'Rerun required'];
const revision = ['v1','v2'];
const { rows } = study;
const controls = inputs.map((text, i) => {
 const field = make('fieldset','');
 const group = make('div','','switch');
 field.append(make('legend',text),group);
 el('facts').append(field);
 return Object.entries(states).map(([key, label]) => radio(group,'fact'+i,key,label,() => {
  const value = controls.map(set=>set.find(r=>r.checked).value).join('');
  choose(rows.findIndex(row=>row.key===value));
 }));
});
const changed = row => row.v1.some((s,i)=>s!==row.v2[i]);
const count = rows.filter(changed).length;
el('changed').textContent = count+' changed';
el('same').textContent = (rows.length-count)+' unchanged';
const slices = Object.values(states).map(label=>{
 const group = make('div','','slice');
 group.append(make('span','Now · '+label,'tag'));
 el('slices').append(group);
 return group;
});
const keys = rows.map((row,i)=>{
 const button = make('button',row.key,changed(row)?'key diff':'key');
 button.type='button';
 button.setAttribute('aria-label',row.key+', '+Array.from(row.key,k=>states[k]).join(', ')+
   (changed(row)?', changed':', unchanged'));
 button.onclick=()=>choose(i);
 button.onkeydown=event=>{
  const step = { ArrowRight:1, ArrowLeft:-1, ArrowUp:-3, ArrowDown:3 }[event.key];
  if (!step && event.key!=='Home' && event.key!=='End') return;
  event.preventDefault();
  const next = step ? (i+step+rows.length)%rows.length : event.key==='Home'?0:rows.length-1;
  choose(next);
  keys[next].focus();
 };
 slices[Math.floor(i/9)].append(button);
 return button;
});
const letters = (row,v) => row.key+' '+row[v].map(s=>s[0].toUpperCase()).join('');
const sections = revision.map(v=>{
 const source = study.versions[v];
 const panel = make('div','','file panel');
 const title = make('h3',v+' · '+source.bytes+' bytes');
 const body = make('pre','');
 body.append('pwtable 1\nrego '+source.rego+'\nfacts current continuous citation\ngoals '+study.goals.join(' ')+'\n');
 const lines=rows.map(row=>{
  const line=make('span',letters(row,v));
  body.append(line,'\n');
  return line;
 });
 panel.append(title,make('p','Table SHA-256 '+source.artifact),body);
 document.querySelector('.files').append(panel);
 return lines;
});
function choose(index) {
 const row = rows[index];
 controls.forEach((set,i)=>set.forEach(r=>r.checked=r.value===row.key[i]));
 keys.forEach((button,i)=>{
  button.setAttribute('aria-pressed',String(i===index));
  button.tabIndex=i===index?0:-1;
 });
 el('key').textContent = row.key;
 el('selected').textContent = row.key+' · '+(index+1)+' of '+rows.length;
 el('heading').textContent=changed(row)?(row.v2[0]==='supported'?'Review now required':'Review now uncertain'):'All four answers agree';
 const [before, after] = [row.v1[0],row.v2[0]];
 el('reason').textContent=before==='supported'?
  'A recorded failure already requires review. Changing the citation has no further effect.':
  after==='supported'?'The original evidence changed. Only v2 requires review on that basis.':
  before!==after?'Checks passed throughout, but the citation is uncertain. Version 2 leaves review unresolved.':
  after==='refuted'?'Checks passed throughout and the cited jobs still match. Both revisions clear the review.':
  'The evidence leaves continuity uncertain. Neither revision can settle the review.';
 el('old').textContent = letters(row,'v1');
 el('new').textContent = letters(row,'v2');
 el('results').replaceChildren();
 questions.forEach((label,i)=>{
  const line = make('tr','',row.v1[i]!==row.v2[i]?'diff':'');
  const heading = make('th',label);
  heading.scope='row';
  line.append(heading);
  for(const v of revision) {
   const status=row[v][i];
   const cell=make('td',status[0].toUpperCase()+status.slice(1));
   cell.dataset.state=status;
   line.append(cell);
  }
  el('results').append(line);
 });
 sections.forEach(lines=>lines.forEach((line,i)=>line.classList.toggle('active',i===index)));
}
el('stale').textContent=study.rejected+' of '+study.histories+' older receipts rejected';
el('scope').textContent='In a separate replay, '+study.unchanged+' build histories kept all four answers and '+
 study.changed+' changed one. Each 32-byte receipt still refers to its original table and Rego revision.';
el('mode').textContent=cost?'Recorded OPA costs':'Offline example';
el('origin').textContent='A deterministic application generated these examples. '+
 (cost?'Timing data come from a separate local Open Policy Agent run.':'This page needs no Open Policy Agent installation.');
choose(1);

function duration(ns) {
 const [scale,unit]=ns>=1e9?[1e9,'s']:ns>=1e6?[1e6,'ms']:ns>=1e3?[1e3,'µs']:[1,'ns'];
 return (ns/scale).toLocaleString('en-US',{maximumSignificantDigits:4})+' '+unit;
}
const number = n=>n.toLocaleString('en-US');
function line(id,x1,y1,x2,y2) {
 for(const [key,value] of Object.entries({x1,y1,x2,y2}))el(id).setAttribute(key,value);
}
function costs() {
 const version=document.querySelector('input[name=version]:checked').value;
 const path=document.querySelector('input[name=loading]:checked').value;
 const row=cost.rows.find(m=>m.version===version);
 const ns=row.median_ns;
 const crossover=row.break_even[path];
 const warm=path==='prepared';
 const setup=row.compile_ns+(warm?row.prepare_ns:0);
 el('breakEven').textContent=crossover===null?'No crossover':number(crossover)+(crossover===1?' read':' reads');
 el('setup').textContent='Compiling takes '+duration(row.compile_ns)+'. '+
  (warm?'Preparing the table once adds '+duration(row.prepare_ns)+'.':'Each read validates the table from bytes.');
 const end=crossover===null?100:2*crossover;
 const upper=Math.max(setup+ns[path]*end,ns.opa*end);
 const y=value=>115-110*value/upper;
 line('tableCost',0,y(setup),360,y(setup+ns[path]*end));
 line('opaCost',0,y(0),360,y(ns.opa*end));
 line('marker',180,5,180,115);
 el('marker').setAttribute('visibility',crossover===null?'hidden':'visible');
 el('tableLine').textContent=warm?'Prepared table':'Cold table';
 el('end').textContent=number(end)+' reads';
 el('maxTime').textContent='Total up to '+duration(upper);
 el('chart').setAttribute('aria-label','Projected total time for '+number(end)+' reads. '+
  'Table including setup takes '+duration(setup+ns[path]*end)+'. OPA CLI takes '+duration(ns.opa*end)+'.');
 el('times').replaceChildren();
 for(const [k,label] of Object.entries({direct:'Trusted application',wire:'Paired Wire policy',
  opa:'OPA CLI',cold:'Cold table',prepared:'Prepared table'})) {
  const tr=make('tr','',k===path?'diff':'');
  const th=make('th',label);
  th.scope='row';
  tr.append(th,make('td',duration(ns[k])));
  el('times').append(tr);
 }
 el('size').textContent=version+' file sizes · '+row.table_bytes+' bytes for the table, '+
  row.source_bytes+' for Rego and '+row.wire_bytes+' for Wire.';
}
if (cost) {
 el('budget').hidden=false;
 for(const v of revision)radio(el('versions'),'version',v,v,costs).checked=v==='v2';
 for(const [k,l] of [['cold','Cold'],['prepared','Prepared']])radio(el('paths'),'loading',k,l,costs).checked=k==='prepared';
 el('method').textContent='The estimate compares setup plus repeated reads with starting Open Policy Agent (OPA) for each read. '+
  'Each version has '+cost.setup_repeats+' setup runs and '+cost.repeats+' reads per method on each of '+
  cost.histories+' histories. The application trusts its inputs. Other paths verify the history. A running OPA service may cost less.';
 costs();
}
</script>
</body>
</html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cost", nargs="?", type=Path, help="JSON from experiments.tables.cost")
    args = parser.parse_args()
    try:
        cost = None
        if args.cost is not None:
            with args.cost.open("rb") as stream:
                cost = decode(stream.read(MAX_PACKET + 1))
            if cost is None:
                raise ValueError("expected a recorded cost report")
        print(render(cost))
    except (OSError, ValueError):
        parser.error("expected a complete, valid decision table benchmark")


if __name__ == "__main__":
    main()
