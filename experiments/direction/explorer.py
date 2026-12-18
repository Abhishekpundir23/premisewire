"""Explore both directions of each change with the exact records and model replies."""

import argparse
from collections import Counter
from pathlib import Path

from premisewire import canonical
from premisewire.pilot_report import _integrity

_ARMS = ("pair", "named", "reordered", "destination")
_CASE = ("pair", "split", "field", "before", "after", "counterfactual")
_OUTCOMES = ("correct", "source", "other", "invalid")


def _records(small, large):
    """Keep serialized model inputs intact. Join by case ID independently of row order."""
    if (small["model"], large["model"]) != ("0.6B", "1.7B") or small["study"] != large["study"]:
        raise ValueError("expected two checkpoints from the same direction study")
    cases = {}
    for report in (small, large):
        details = report["details"]
        if Counter((q["split"], q["field"]) for q in details) != {
            ("heldout", "status"): 36,
            ("heldout", "receipt_current"): 12,
            ("development", "status"): 12,
            ("development", "receipt_current"): 4,
        }:
            raise ValueError("incomplete direction study")
        for q in details:
            answers = q["answers"]
            case = {field: q[field] for field in _CASE}
            case["revision"] = q["row"]["cause"]["revision"]
            case["inputs"] = {arm: answers[arm]["record"] for arm in _ARMS}
            item = cases.setdefault(q["key"], dict(case=case, models={}))
            if report["model"] in item["models"] or canonical(case) != canonical(item["case"]):
                raise ValueError("duplicate case or inconsistent model inputs")
            if any(answers[arm]["outcome"] not in _OUTCOMES for arm in _ARMS):
                raise ValueError("unknown answer category")
            item["models"][report["model"]] = {
                arm: {k: answers[arm][k] for k in ("raw", "outcome")} for arm in _ARMS
            }

    groups = {}
    for key, item in cases.items():
        if len(item["models"]) != 2:
            raise ValueError("models cover different cases")
        groups.setdefault(item["case"]["pair"], []).append(
            dict(key=key, **item["case"], models=item["models"])
        )
    for rows in groups.values():
        if len(rows) != 2:
            raise ValueError("expected two cases per pair")
        rows.sort(key=lambda q: (q["counterfactual"], q["key"]))
        a, b = rows
        if (
            any(a[k] != b[k] for k in ("field", "split", "revision"))
            or a["before"] == a["after"]
            or (a["before"], a["after"]) != (b["after"], b["before"])
            or a["counterfactual"]
            or b["counterfactual"] != (a["field"] == "receipt_current")
            or (b["counterfactual"] and (b["before"] is not False or b["after"] is not True))
        ):
            raise ValueError("expected matching reversed transitions")
    return sorted(groups.values(), key=lambda pair: (pair[0]["revision"], pair[0]["pair"]))


def render(small, large):
    """Render an inert JSON projection, independent of either model's generation format."""
    page = _PAGE
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(_records(small, large)).replace("<", "\\u003c"))


def main():
    from .score import load, score

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("small", type=Path, help="0.6B prediction archive")
    parser.add_argument("large", type=Path, help="1.7B prediction archive")
    args = parser.parse_args()
    print(render(*(score(load(path), details=True) for path in (args.small, args.large))), end="")


_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Which value came next? · PremiseWire</title>
<style>
:root{
 --paper:#f6f7f1;--ink:#153735;--hint:#506664;--line:#c5d4cd;--focus:#006953;
 --mint:#b8efcf;--dark:#113d39;--amber:#fff1d4;--burnt:#85390c;
 font:16px/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums;
 background:var(--paper);color:var(--ink)
}
*{box-sizing:border-box;min-width:0}
body{margin:auto;max-width:1192px;padding:17px 32px 28px;overflow-wrap:anywhere}
h1,h2,h3,p,pre{margin:0}
header,.brand,.top,.row,.controls,.actions,.bar,.result,.tabs,.reference{
 display:flex;align-items:center;gap:12px
}
header,.top,.row,.bar,.reference,.result{justify-content:space-between}
header{padding-bottom:13px;border-bottom:1px solid var(--line)}
.brand{font-weight:750;font-size:21px;letter-spacing:-.05em;gap:9px;flex:none}
.brand::before{content:"";width:5px;height:20px;background:var(--focus);transform:skew(-20deg);
 box-shadow:7px 0 #08987c,14px 0 #76b99a;margin:0 8px 0 3px}
.eyebrow,pre,.mono{font:13px/1.45 ui-monospace,Menlo,monospace}
.eyebrow{font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.055em}
header .eyebrow{text-align:right;color:var(--hint)}
.top{align-items:flex-end;margin:22px 0 18px}
h1{font:600 clamp(36px,4.5vw,59px)/1.06 Georgia,serif;letter-spacing:-.052em;text-wrap:balance}
h1 em{font-weight:500;color:var(--focus);margin-left:.045em}
p,footer{color:var(--hint)}
.top p{max-width:68ch;margin-top:9px;text-wrap:pretty}
.controls{flex:none}
label{display:block;font-size:13px;font-weight:650}
button,select{color:inherit;font:550 15px system-ui,sans-serif;cursor:pointer;background:white;
 min-height:42px;border:1px solid #a2b9b0;border-radius:8px;padding:8px 11px}
select{display:block;width:100%;margin-top:5px;padding-right:22px}
button:hover,select:hover{background:#edf6ef}
:is(button,select):focus-visible{outline:3px solid #265baf;outline-offset:2px}
button:disabled{opacity:.55;cursor:default}
.info{font-size:14px;margin:11px 0 14px}
#joint{font-size:15px;margin-bottom:3px}
.info b{color:var(--ink)}
.tabs{align-items:stretch}
.tab{flex:1;padding:13px 15px;text-align:left;border:1px solid var(--line);border-radius:13px}
.tab strong{display:block;font-size:16px;letter-spacing:-.024em}
.tab[aria-pressed=true]{background:var(--dark);color:white;border-color:var(--dark)}
.tab[aria-pressed=true] small,.tab[aria-pressed=true] .singles{color:#d4e9e4}
.score{font-size:22px;font-weight:700;letter-spacing:-.03em}
.tab small,.singles{font-size:14px;color:var(--hint);letter-spacing:0;font-weight:500}
.tab small{padding-left:5px}
.singles{display:block}
progress{appearance:none;display:block;height:7px;border:none;background:#e2ebe6;width:100%;
 overflow:hidden;border-radius:5px;margin:5px 0 8px;--progress:#0c8267}
.tab[aria-pressed=true] progress{--progress:var(--mint);background:#426561}
progress::-webkit-progress-bar{background:transparent}
progress::-webkit-progress-value{background:var(--progress)}
progress::-moz-progress-bar{background:var(--progress)}
.bar{border-top:1px solid var(--line);padding-top:12px;align-items:end;margin-bottom:14px}
.bar label{flex:1}
.bar label+label{flex:1.6}
.actions{gap:7px}
.actions button{font-size:21px;line-height:1;padding:0 13px}
#position{font-size:14px;color:var(--hint);min-width:61px;text-align:center}
#record{border:1px solid var(--line);border-radius:15px;background:white;overflow:hidden}
#record>.row{flex-wrap:wrap;padding:13px 19px 11px;gap:5px;border-bottom:1px solid var(--line)}
h2{font-size:18px;letter-spacing:-.025em}
.mono{color:var(--hint)}
#directions{display:grid;grid-template-columns:1fr 1fr}
article{padding:16px 19px}
@media(min-width:751px){
 article{display:grid;grid-template-rows:subgrid;grid-row:span 6}
}
article+article{border-left:1px solid var(--line)}
.reference{color:var(--hint);gap:8px}
.kind,.badge{font-weight:650;font-size:13px;line-height:1.3;border-radius:20px;padding:4px 10px}
.kind{color:#365452;background:#ebf0ed}
[data-mirror=true] .kind{background:var(--amber);color:var(--burnt)}
.edge{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:12px;margin-top:11px}
.value{background:#f0f4f1;border-radius:8px;padding:9px 13px;line-height:1.15}
.value small{display:block;font:550 13px/1.3 system-ui,sans-serif;color:var(--hint);margin-bottom:4px}
.value b{font-size:20px;letter-spacing:-.02em}
.value.after{background:#d8f4e7;color:#064d40}
.value.after small{color:#1a5b47}
.arrow{font-size:23px;color:var(--focus)}
h3{font:650 14px/1.4 system-ui,sans-serif;margin:14px 0 6px}
.result h3{margin:0}
pre{white-space:pre-wrap;word-break:break-word;overflow-wrap:anywhere}
.input{background:#f4f6f3;border-radius:7px;padding:10px 12px}
.result{margin-top:12px;flex-wrap:wrap;gap:4px}
.output{font-size:17px;font-weight:650;margin-top:5px}
.badge{background:#ffe9da;color:#873813}
[data-outcome=correct]{background:#dcf5e7;color:#04624c}
[data-outcome=invalid]{background:#f4e7f2;color:#783267}
#context{padding:11px 19px 14px;font-size:14px;border-top:1px solid var(--line)}
#empty{padding:18px;border:1px dashed var(--line);border-radius:12px}
footer{margin-top:15px;padding-top:12px;border-top:1px solid var(--line);font-size:13px}
@media(max-width:1020px){
 .top{align-items:flex-start;flex-direction:column;margin:17px 0 15px}
 .top p{max-width:none}
 .controls{width:100%}
 .controls label{flex:1}
 .tabs{gap:8px}
 .tab{padding:11px}
 .tab strong{font-size:15px}
 .tab small,.singles{font-size:13px}
}
@media(max-width:860px){
 body{padding:14px 20px 22px}
 .tab{padding:10px}
 .score{font-size:20px}
 .value b{font-size:18px}
 .bar{align-items:end;gap:9px}
 article{padding:15px}
 .edge{gap:5px}
 .value{padding:9px}
 .arrow{font-size:18px}
}
@media(max-width:750px){
 #directions{grid-template-columns:1fr}
 article+article{border-top:1px solid var(--line);border-left:0}
 .tabs{display:grid;grid-template-columns:1fr 1fr}
 .tab{padding:10px 14px}
 .bar{display:grid;grid-template-columns:1fr auto}
 .bar label+label{grid-column:1/-1;grid-row:2}
 .actions button{padding:0 10px}
 .tab strong{font-size:16px}
 .edge{gap:10px}
 .controls{gap:8px}
 select{font-size:14px;padding:8px 5px}
 #record>.row,#context{padding:12px 15px}
}
@media(max-width:510px){
 body{padding:12px 14px 20px}
 header .eyebrow{max-width:15ch;font-size:11px}
 .brand{font-size:19px}
 .controls{display:grid;grid-template-columns:1fr 1fr}
 .controls label:last-child{grid-column:1/-1}
 .tab{padding:9px}
 .tab strong{font-size:14px}
 .tab small,.singles{font-size:12px}
 .score{font-size:18px}
 .actions{gap:4px}
 #position{min-width:50px;font-size:12px}
 .top p{font-size:15px}
 .reference{flex-wrap:wrap}
 .edge{gap:7px}
 .value b{font-size:17px}
}
@media(max-width:400px){
 .bar{display:flex;flex-wrap:wrap;align-items:stretch}
 .bar label,.bar label+label{flex:1 0 100%}
 .actions{width:100%}
 .actions button{flex:1}
 .value b{font-size:15px}
 .value small{font-size:12px}
 .tab small{display:block;padding:0}
 .tab strong{font-size:13px}
 .tab{padding:8px}
 .edge{gap:5px}
 .kind{font-size:12px}
}
</style>
</head>
<body>
<header><div class="brand">PremiseWire</div><span class="eyebrow">Offline model study</span></header>
<main>
<section class="top">
  <div>
    <h1>Which value came <em>next?</em></h1>
    <p>Ask for the value after a change, then reverse the change. A model must get both directions right to score a pair.</p>
  </div>
  <div class="controls">
    <label>Qwen3 model<select id="model"><option>1.7B</option><option>0.6B</option></select></label>
    <label>Case set<select id="split"><option value="heldout">Held out</option><option value="development">Development</option></select></label>
    <label>Field<select id="field"><option value="status">Build status</option><option value="receipt_current">Receipt match</option><option value="all">All fields</option></select></label>
  </div>
</section>
<section aria-label="Compare input formats">
  <div class="tabs" id="methods" role="group" aria-label="Choose an input format"></div>
  <div class="info" aria-live="polite"><p id="joint"></p><p id="stats"></p></div>
</section>
<div class="bar">
  <label>Filter pairs<select id="filter"></select></label>
  <label>Transition pair<select id="case"></select></label>
  <div class="actions">
    <button id="prev" aria-label="Previous pair">←</button>
    <span id="position"></span>
    <button id="next" aria-label="Next pair">→</button>
  </div>
</div>
<p id="empty" hidden>No pairs match this filter. Change the filter or input format.</p>
<section id="record">
  <div class="row"><h2 id="title" aria-live="polite"></h2><span class="mono" id="origin"></span></div>
  <div id="directions"></div>
  <p id="context"></p>
</section>
</main>
<footer>The array needs two correct replies to pass. Named fields need all four across both key orders. Filtering pairs leaves the totals unchanged. Each prompt uses the same instructions and one synthetic record. A historical value cannot establish the live build status.</footer>
<script id="data" type="application/json">__DATA__</script>
<script>
const by=id=>document.getElementById(id);
const pairs=JSON.parse(by('data').textContent);
const labels={pair:'Ordered array',named:'Named · before first',reordered:'Named · after first',destination:'After only'};
const outcomes={correct:'Correct',source:'Earlier value',other:'Other value',invalid:'Invalid reply'};
const selected={all:'All pairs',both:'Both correct',one:'One correct',neither:'Neither correct',
  source:'Earlier value',other:'Other value',invalid:'Invalid reply'};
const matched={both_win:'Both pass',pair_only:'Array only',named_only:'Named only',neither_win:'Neither passes'};
const filters={...selected,...matched,flip:'Order matters'};
let arm='pair';
function make(tag,text,cls){
  const el=document.createElement(tag);
  if(text!==undefined)el.textContent=text;
  if(cls)el.className=cls;
  return el;
}
const answer=(q,format=arm)=>q.models[by('model').value][format];
const hits=(pair,format)=>pair.filter(q=>answer(q,format).outcome==='correct').length;
function comparison(pair){
  const array=hits(pair,'pair')===2;
  const named=hits(pair,'named')===2&&hits(pair,'reordered')===2;
  return array?(named?'both_win':'pair_only'):(named?'named_only':'neither_win');
}
const flip=q=>(answer(q,'named').outcome==='correct')!==(answer(q,'reordered').outcome==='correct');
function matches(pair,key){
  if(key==='flip')return pair.some(flip);
  if(key in matched)return comparison(pair)===key;
  const n=hits(pair,arm);
  if(key==='all')return true;
  if(key==='both')return n===2;
  if(key==='one')return n===1;
  if(key==='neither')return n===0;
  return pair.some(q=>answer(q).outcome===key);
}
for(const [key,name] of Object.entries(labels)){
  const btn=make('button',undefined,'tab');
  btn.id=key;
  const meter=make('progress');
  meter.setAttribute('aria-label',name+' pairs correct');
  btn.append(make('strong',name),make('span',undefined,'score'),meter,make('span',undefined,'singles'));
  btn.addEventListener('click',()=>{arm=key;refresh()});
  by('methods').append(btn);
}
for(const [label,options] of [
  ['Selected format',selected],
  ['Array vs both key orders',matched],
  ['Named fields',{flip:filters.flip}],
]){
  const group=make('optgroup');
  group.label=label;
  for(const [key,name] of Object.entries(options))group.append(new Option(name,key));
  by('filter').append(group);
}
function scores(rows){
  const total=rows.length;
  for(const key of Object.keys(labels)){
    const btn=by(key);
    btn.setAttribute('aria-pressed',String(key===arm));
    const counts=rows.map(pair=>hits(pair,key));
    const wins=counts.filter(n=>n===2).length;
    const singles=counts.reduce((a,b)=>a+b,0);
    const score=btn.querySelector('.score');
    score.textContent=wins+' / '+total;
    score.append(make('small','pairs correct'));
    const meter=btn.querySelector('progress');
    meter.max=total;meter.value=wins;
    btn.querySelector('.singles').textContent=singles+' / '+2*total+' replies correct';
  }
  const robust=rows.filter(pair=>['both_win','named_only'].includes(comparison(pair))).length;
  const flips=rows.flat().filter(flip).length;
  by('joint').replaceChildren(make('b','Named fields · '+robust+' / '+total+' pairs '),
    'passed in both key orders. Only one order gave the right answer on '+flips+' of '+2*total+' changes.');
  const summary=by('stats');
  const count=result=>rows.flat().filter(q=>answer(q).outcome===result).length;
  const mirrors=rows.filter(pair=>pair[1].counterfactual).length;
  summary.replaceChildren(make('b',labels[arm]+' · '),
    'Across '+2*total+' replies, '+count('source')+' gave the earlier value, '+count('other')+
    ' gave another value and '+count('invalid')+(count('invalid')===1?' was':' were')+' invalid. ',
    mirrors?mirrors+' receipt reversals are artificial.':'Choose a format to compare both directions.');
}
function draw(q,index){
  const article=make('article');
  article.dataset.key=q.key;
  article.dataset.mirror=String(q.counterfactual);
  const ref=make('div',undefined,'reference');
  ref.append(make('b','Direction '+(index?'B':'A'),'eyebrow'),
    make('span',q.counterfactual?'Artificial reversal':'Synthetic history','kind'));
  const edge=make('div',undefined,'edge');
  for(const key of ['before','after']){
    if(key==='after') edge.append(make('div','→','arrow'));
    const value=make('div',undefined,'value '+key);
    value.append(make('small',key==='before'?'Before':'After · target'),make('b',String(q[key])));
    edge.append(value);
  }
  const result=make('div',undefined,'result');
  const badge=make('span',outcomes[answer(q).outcome],'badge');
  badge.dataset.outcome=answer(q).outcome;
  result.append(make('h3','Model reply'),badge);
  article.append(ref,edge,make('h3','Input record'),make('pre',q.inputs[arm],'input'),
    result,make('pre',answer(q).raw||'(empty reply)','output'));
  return article;
}
function update(){
  const pair=pairs.find(p=>p[0].pair===by('case').value);
  const total=by('case').length;
  by('empty').hidden=Boolean(pair);
  by('record').hidden=!pair;
  by('position').textContent=by('case').selectedIndex+1+' of '+total;
  for(const id of ['prev','next'])by(id).disabled=total<2;
  by('case').disabled=!total;
  if(!pair)return;
  const q=pair[0];
  by('origin').textContent=q.pair+' · Revision '+q.revision;
  by('title').textContent=labels[arm]+' · '+hits(pair,arm)+' of 2 correct';
  by('directions').replaceChildren(...pair.map(draw));
  const notes=['Array vs both key orders · '+matched[comparison(pair)].toLowerCase()+'.'];
  if(pair.some(flip)){
    const directions=pair.flatMap((q,i)=>flip(q)?[i?'B':'A']:[]);
    notes.push('Key order affected accuracy in '+(directions.length===2?'both directions':'direction '+directions[0])+'.');
  }
  if(q.field==='receipt_current'){
    notes.push('True means the original receipt still matched. The reverse from false to true is artificial. This feed cannot undo a completed job or attempt.');
  }
  notes.push(arm==='destination'?
    'The host supplies only the target. This format tests how well the model copies it.':
    'Both directions use the same note ID and revision. Only the two values trade places.');
  by('context').textContent=notes.join(' ');
}
function refresh(){
  const rows=pairs.filter(([q])=>q.split===by('split').value&&
    (by('field').value==='all'||q.field===by('field').value));
  scores(rows);
  for(const opt of by('filter').options){
    opt.textContent=filters[opt.value]+' ('+rows.filter(pair=>matches(pair,opt.value)).length+')';
  }
  const key=by('case').value;
  const choices=rows.filter(pair=>matches(pair,by('filter').value));
  by('case').replaceChildren();
  for(const [q] of choices){
    const subject=q.field==='status'?'Build':'Receipt';
    by('case').add(new Option('R'+q.revision+' · '+subject+' · '+q.before+' ↔ '+q.after,q.pair));
  }
  if(choices.some(([q])=>q.pair===key))by('case').value=key;
  update();
}
for(const id of ['model','split','field','filter'])by(id).addEventListener('change',refresh);
by('case').addEventListener('change',update);
for(const [id,delta] of [['next',1],['prev',-1]])by(id).addEventListener('click',()=>{
  const list=by('case');
  list.selectedIndex=(list.selectedIndex+delta+list.length)%list.length;
  update();
});
refresh();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
