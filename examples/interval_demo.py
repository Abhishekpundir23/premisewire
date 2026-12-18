"""Render an offline comparison of paired build histories and optional scored choices."""

import argparse
from pathlib import Path

from experiments.interval.corpus import cases
from experiments.interval.score import validate_report
from experiments.interval.study import ARMS, MODELS, ORDERS, QUESTIONS, evidence
from premisewire import canonical
from premisewire.pilot_report import _integrity
from premisewire.protocol import MAX_PACKET, decode
from premisewire.review_interval import review_interval


def _validated(reports):
    if not reports:
        return {}
    if len(reports) != len(MODELS):
        raise ValueError("supply a complete detail report for each model")
    scores = {}
    for report in reports:
        checked = validate_report(report)
        scores[checked["model"]] = checked
    if scores.keys() != MODELS.keys():
        raise ValueError("expected one detail report per model")
    return scores


def _history(case, checked, scores):
    steps = []
    for sample in case.feed["samples"]:
        failures = [
            [name, job["conclusion"]]
            for name, job in sample["jobs"].items()
            if job["state"] == "refuted"
        ]
        steps.append(dict(attempt=sample["attempt"], status=sample["status"], failures=failures))
    return dict(
        steps=steps,
        checked=checked,
        views={arm: evidence(case, arm) for arm in ARMS},
        answers={model: report["answers"][case.key] for model, report in scores.items()},
    )


def _study(scores):
    records = [c for c in cases() if c.split == "test" and c.grant == "both"]
    by_case = {(c.block, c.scenario): c for c in records}
    checked = {}
    for case in records:
        decision = review_interval(
            case.feed,
            case_id=case.feed["case"],
            expected=case.feed["digest"],
            opening=case.opening,
            grant=case.grant,
        )
        answers = {q: decision[q] for q in QUESTIONS}
        if answers != case.truth:
            raise ValueError("interval check disagrees with the source jobs")
        checked[case.key] = answers

    pairs = []
    for block in sorted({c.block for c in records}):
        for index in range(1, 5):
            pair = [by_case[block, f"{name}{index}"] for name in ("steady", "recovered")]
            left, right = (c.feed["samples"] for c in pair)
            if (
                (left[0], left[-1]) != (right[0], right[-1])
                or len(left) != len(right)
                or [c.truth["continuous"] for c in pair] != ["yes", "no"]
            ):
                raise ValueError("expected matching endpoints and opposite continuity answers")
            pairs.append([_history(c, checked[c.key], scores) for c in pair])
    if len(pairs) != 24 or len(checked) != 72:
        raise ValueError("expected all held-out histories")

    return dict(
        pairs=pairs,
        count=len(checked),
        orders=ORDERS,
        arms=ARMS,
        scores={
            model: dict(
                pairs=report["pairs"]["test"],
                paired=report["paired"]["test"],
                summary=report["summary"]["test"],
            )
            for model, report in scores.items()
        },
    )


def render(reports=()):
    """Show the checked histories alone or add both revalidated local model reports."""
    data = _study(_validated(reports))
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
<title>Did the build stay green? · PremiseWire</title>
<style>
*{box-sizing:border-box;min-width:0}
:root{--ink:#16363b;--muted:#496267;--line:#d0dbd6;--green:#036550;--mint:#ddf4e9;--rust:#9b391d;--peach:#ffe6d8;--navy:#123942}
body{background:#f5f7f2;color:var(--ink);margin:auto;padding:0 28px;max-width:1140px;font:16px/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
h1,h2,h3,p,ol,pre{margin:0}
header,.brand,.row,.nav,.tabs,.check,.legend,.status{display:flex;align-items:center;gap:10px}
header,.row,.check{justify-content:space-between}
header{padding:15px 0;border-bottom:1px solid var(--line)}
.brand{font-size:21px;letter-spacing:-.7px;font-weight:700}
.brand svg,em,summary{color:var(--green)}
.kicker,.letter,.label{font:600 12px/1.45 ui-monospace,Menlo,monospace;letter-spacing:.055em;text-transform:uppercase}
.kicker{text-align:right}
p,.muted,footer,.kicker{color:var(--muted)}
h1{font:400 clamp(42px,5.5vw,67px)/1.04 Georgia,serif;letter-spacing:-.05em;margin:22px 0 10px;text-wrap:balance}
.lead{font-size:18px;text-wrap:pretty;margin-bottom:20px}
h2{font-size:22px;letter-spacing:-.55px;line-height:1.2}
h3{font-size:19px;letter-spacing:-.4px}
.board,.sheet{border:1px solid var(--line);background:white;border-radius:17px;overflow:clip}
.tools{background:var(--navy);color:white;padding:13px 20px;flex-wrap:wrap}
.tools .label{color:#bce6dc}
.nav{gap:5px}
button,select,summary{font:600 15px/1.3 system-ui,sans-serif;cursor:pointer;color:inherit}
button,select{min-height:42px;border:1px solid transparent;border-radius:9px;background:transparent;padding:8px 13px}
button:hover,select:hover{border-color:currentColor}
:focus-visible{outline:3px solid #1972cf;outline-offset:2px}
.tools :focus-visible{outline-color:#ffbd7a}
.nav button,.nav select{border-color:#698489;background:#204a52}
.nav button{font-size:21px;line-height:1;min-width:42px;padding:7px}
.nav select{padding:7px 9px}
.nav :hover{border-color:white}
.tabs{gap:4px}
.tabs button[aria-pressed=true]{background:var(--mint);color:#004836}
.prompt{padding:15px 20px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.prompt select{background:#f5f8f6;border-color:var(--line);color:var(--ink)}
.split{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
article,.sheet{padding:19px 22px}
article+article{border-left:1px solid var(--line)}
.letter{display:grid;place-items:center;width:26px;height:26px;border-radius:6px;background:#eaf0ef}
ol{padding:0;display:flex;list-style:none;margin:20px 0 13px}
li{flex:1;text-align:center;position:relative}
li:not(:first-child)::before,li:not(:last-child)::after{content:"";position:absolute;top:16px;left:0;width:50%;border-top:2px solid #97cdbc}
li:not(:last-child)::after{left:50%}
.short li::before,.short li::after{border-color:#a4b4b3;border-top-style:dashed}
.mark{position:relative;z-index:1;display:grid;place-items:center;margin:0 auto 6px;width:34px;height:34px;border-radius:50%;color:white;background:var(--green);font:700 21px/1 system-ui}
.fail .mark{background:var(--rust)}
.omit .mark{background:#eff2f2;color:var(--muted)}
li strong,li small{display:block;font-size:14px}
li small{font-size:12px;color:var(--muted)}
.fail strong,.wrong{color:var(--rust)}
.explain{min-height:24px;text-align:center;font-size:14px}
.check{margin-top:16px;padding:11px 14px;border-radius:10px;background:var(--mint);color:var(--green);font-size:15px;font-weight:600}
.check strong{font-size:19px}
.check[data-value=no]{color:var(--rust);background:var(--peach)}
table{border-collapse:collapse;width:100%;font-size:14px}
td,th{text-align:right;padding:7px 4px}
th{font-weight:600}
thead th{color:var(--muted);font-weight:500;font-size:13px}
th:first-child{text-align:left}
tbody tr{border-top:1px solid var(--line)}
.correct{color:var(--green)}
.choices{margin-top:10px;table-layout:fixed}
.choices th:first-child{width:25%}
.choices td{font-weight:600}
.choices td span{padding-left:5px}
.foot{padding:14px 22px;background:#f1f6f5;border-top:1px solid var(--line)}
.foot p,.legend,.note,footer,details p{font-size:14px}
.foot p{color:var(--ink)}
.legend{margin:10px 0;color:var(--muted);gap:6px 22px;flex-wrap:wrap}
summary{width:fit-content;margin-top:10px}
pre{margin-top:12px;font:13px/1.5 ui-monospace,Menlo,monospace;white-space:pre-wrap;overflow-wrap:anywhere;background:white;border:1px solid var(--line);padding:12px;border-radius:9px}
.raw,.scores{gap:14px}
.scores .only{grid-column:1/-1}
.results{margin-top:25px}
.note{margin:7px 0 13px}
.sheet{padding:15px}
caption{text-align:left;font-size:17px;font-weight:700;margin-bottom:5px}
.active{background:var(--mint)}
.endnote{padding:14px 0 22px}
footer{margin-top:16px;border-top:1px solid var(--line);padding-top:14px}
details p{max-width:92ch;margin-top:10px}
#matched{margin-top:12px}
[hidden]{display:none!important}
@media(max-width:970px){
 .scores{grid-template-columns:1fr}
 .tools .label{display:none}
 .tools{gap:10px;padding:12px}
 .tabs button{padding:8px 9px}
}
@media(max-width:785px){
 .tools{justify-content:center}
 .nav{width:100%;justify-content:space-between;order:-1}
 .nav select{flex:1;text-align:center}
 .tabs{flex:1;justify-content:space-between}
 .prompt{padding:13px}
 article{padding:14px}
 body{padding:0 16px}
 li small{font-size:11px}
 li strong{font-size:13px}
 .mark{width:28px;height:28px;font-size:17px}
 li:not(:first-child)::before,li:not(:last-child)::after{top:13px}
 .explain{min-height:42px}
}
@media(max-width:650px){
 .split{grid-template-columns:1fr}
 .prompt select{width:100%}
 article+article{border-left:0;border-top:1px solid var(--line)}
 .foot{padding:12px 14px}
 .raw{gap:0}
 pre::before{display:block;content:attr(aria-label);font-weight:700;color:var(--green);margin-bottom:5px}
 .explain{min-height:0}
 .check{margin-top:10px;padding:6px 12px}
 ol{margin:12px 0 6px}
 h2{font-size:19px}
 h3,.lead{font-size:16px}
 .tabs{display:grid;grid-template-columns:1fr 1fr}
 .kicker{font-size:11px}
 .brand{font-size:19px;gap:6px}
 .brand svg{flex:none}
}
@media(max-width:450px){
 body{padding:0 10px}
 .tabs button,.nav select,.prompt select{font-size:14px;padding:6px}
 .sheet{padding:12px 7px}
 .sheet table{font-size:12px}
 .sheet thead th{font-size:11px}
 .sheet td,.sheet th{padding:7px 3px}
 .sheet th:first-child{max-width:64px}
 .scores th:last-child,.scores td:last-child{white-space:nowrap}
 .kicker{max-width:110px}
 .check,.explain{font-size:13px}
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
 <span class="kicker">Build review · Synthetic study</span>
</header>
<main>
<h1>Did the build <em>stay green?</em></h1>
<p class="lead">Both histories start and finish with passing checks. Can a reader tell which one had a failure in between?</p>
<section class="board" aria-label="Compare two histories">
 <div class="row tools">
  <span class="label">Evidence</span>
  <div class="tabs" role="group" aria-label="Evidence format" id="arms"></div>
  <div class="nav">
   <button type="button" id="prev" aria-label="Previous pair">←</button>
   <select id="pair" aria-label="Matched pair"></select>
   <button type="button" id="next" aria-label="Next pair">→</button>
  </div>
 </div>
 <div class="row prompt">
  <h2 id="ask"></h2>
  <select id="question" aria-label="Review question">
   <option value="continuous">Continuity</option>
   <option value="current">Latest verdict</option>
   <option value="citation">Original receipt</option>
  </select>
 </div>
 <div class="split" id="histories" aria-live="polite"></div>
 <div class="foot">
  <p id="finding"></p>
  <div class="legend" id="legend" hidden></div>
  <details id="evidence">
   <summary id="inspect"></summary>
   <div class="split raw"><pre id="left" aria-label="History A evidence"></pre><pre id="right" aria-label="History B evidence"></pre></div>
  </details>
 </div>
</section>
<section class="results">
 <h2>Across the held-out histories</h2>
 <p class="note" id="check"></p>
 <div class="split scores" id="scores"></div>
 <p class="note" id="metrics"></p>
 <details id="match-detail" hidden>
  <summary>Where did verified events change the outcome?</summary>
  <p>For each comparison, count the pairs solved with verified events alone, with the alternative alone, with both or with neither. Each pair needs four correct continuity answers.</p>
  <div id="matched" class="split scores"></div>
 </details>
</section>
<div class="endnote">
 <details>
  <summary>How the comparison works</summary>
  <p>The paired histories share the same first and last observations. The remaining test histories include gaps, outages, workflow changes and unfinished or failed jobs. Histories share templates. Only authorized evidence enters the comparison. One required job fails or times out in the middle of history B. Job names in the diagrams come from the source logs. The full checker reads the verified history in every view. Its answers are checked against labels derived independently from the original jobs.</p>
  <p>Job records include individual outcomes and IDs. Verified events summarize checked transitions. The prose baseline independently describes the same facts from the jobs. Endpoints keep only the first and last verdicts. Two identical inputs give a deterministic reader no way to recover opposite answers.</p>
  <p>Any observed failure rules out continuity. Otherwise a missing attempt, outage or unresolved check leaves continuity unknown. The latest verdict uses only the last observation. A receipt identifies the attempt and decisive job evidence.</p>
  <p id="methods" hidden></p>
 </details>
 <footer>Offline replay · Synthetic build histories only. These results do not measure live release safety or performance on customer data.</footer>
</div>
</main>
<script id="study" type="application/json">__STUDY__</script>
<script>
'use strict';
const el=id=>document.getElementById(id);
const data=JSON.parse(el('study').textContent);
const models=Object.keys(data.scores);
const names={jobs:'Job records',events:'Verified events',plain:'Plain text',ends:'Endpoints'};
const asks={continuous:'Did the required jobs pass throughout?',current:'Do the required jobs pass now?',citation:'Does the original receipt still match?'};
const menu=el('pair'), question=el('question');
const pretty=value=>value[0].toUpperCase()+value.slice(1);
const node=(tag,text,cls)=>{
 const elem=document.createElement(tag);
 if(text!==undefined)elem.textContent=text;
 if(cls)elem.className=cls;
 return elem;
};
let arm='events';

function table(labels){
 const result=node('table'),row=result.createTHead().insertRow();
 for(const label of labels){
  const cell=node('th',label);
  cell.scope='col';
  row.append(cell);
 }
 result.createTBody();
 return result;
}
function line(grid,label){
 const row=grid.tBodies[0].insertRow(), cell=node('th',label);
 cell.scope='row';
 row.append(cell);
 return row;
}
function timeline(steps){
 const chart=node('ol');
 const masked=arm==='ends';
 if(masked)chart.classList.add('short');
 const visible=masked?[steps[0],null,steps.at(-1)]:steps;
 visible.forEach((step,i)=>{
  const failed=step?.status==='refuted';
  const item=node('li',undefined,!step?'omit':failed?'fail':'pass');
  const mark=node('span',!step?'…':failed?'×':'✓','mark');
  mark.setAttribute('aria-hidden','true');
  const title=!step?'Hidden':failed?'Fail':'Pass';
  const detail=masked?['First','Middle','Last'][i]:'Try '+step.attempt;
  item.append(mark,node('strong',title),node('small',detail));
  chart.append(item);
 });
 return chart;
}
function history(item,index){
 const article=node('article'),head=node('div',undefined,'status');
 head.append(node('span',index?'B':'A','letter'),node('h3',index?'Recovered':'Uninterrupted'));
 const failure=item.steps.find(step=>step.failures.length);
 let note='Every required job passed on every attempt.';
 if(failure){
  const [job,result]=failure.failures[0];
  note='Attempt '+failure.attempt+' · '+job+(result==='timed_out'?' timed out.':' failed.');
 }
 if(arm==='ends')note='The reader sees only the two passing verdicts.';
 const truth=item.checked[question.value];
 const verdict=node('div',undefined,'check');
 verdict.dataset.value=truth;
 verdict.append(node('span','Full history check'),node('strong',pretty(truth)));
 article.append(head,timeline(item.steps),node('p',note,'explain'),verdict);
 if(models.length){
  const grid=table(['Qwen3','Order 1','Order 2']);
  grid.className='choices';
  for(const model of models){
   const row=line(grid,model);
   for(const answer of item.answers[model][arm][question.value]){
    const cell=row.insertCell(),correct=answer===truth;
    cell.className=correct?'correct':'wrong';
    cell.textContent=pretty(answer);
    const icon=node('span',correct?'✓':'×');
    icon.setAttribute('role','img');
    icon.setAttribute('aria-label',correct?'matches full check':'differs from full check');
    cell.append(icon);
   }
  }
  article.append(grid);
 }
 return article;
}

function comparison(){
 el('match-detail').hidden=false;
 for(const model of models){
  const grid=table(['Alternative','Events only','Other only','Both','Neither']);
  grid.createCaption().textContent='Qwen3 '+model+' · Continuity';
  grid.dataset.model=model;
  for(const key of data.arms){
   if(key==='events')continue;
   const row=line(grid,names[key]);
   row.dataset.arm=key;
   const counts=data.scores[model].paired[key];
   for(const field of ['only_events','only_other','both','neither']){
    row.insertCell().textContent=counts[field];
   }
  }
  const sheet=node('div',undefined,'sheet');
  sheet.append(grid);
  el('matched').append(sheet);
 }
}

function scores(){
 const panel=el('scores');
 panel.replaceChildren();
 if(!models.length){
  const grid=table(['Evidence','Distinct pairs','Evidence bytes']);
  const encoder=new TextEncoder();
  for(const key of data.arms){
   const row=line(grid,names[key]);
   row.dataset.arm=key;
   if(arm===key)row.className='active';
   const distinct=data.pairs.filter(([a,b])=>a.views[key]!==b.views[key]).length;
   const bytes=data.pairs.flat().reduce((n,item)=>n+encoder.encode(item.views[key]).length,0);
   row.insertCell().textContent=distinct+'/'+data.pairs.length;
   row.insertCell().textContent=bytes.toLocaleString('en-US');
  }
  const sheet=node('div',undefined,'sheet only');
  sheet.append(grid);
  panel.append(sheet);
 }
 for(const model of models){
  const report=data.scores[model];
  const grid=table(['Evidence','Pairs','Both orders','Wrong yes','Tokens']);
  grid.createCaption().textContent='Qwen3 '+model+' · '+question.selectedOptions[0].text;
  grid.dataset.model=model;
  for(const key of data.arms){
   const stat=report.summary[key][question.value];
   const row=line(grid,names[key]);
   row.dataset.arm=key;
   if(arm===key)row.className='active';
   const values=[report.pairs[key]+'/'+data.pairs.length,stat.robust+'/'+stat.n,
     stat.false_yes,stat.tokens.toLocaleString('en-US')];
   for(const value of values)row.insertCell().textContent=value;
  }
  const sheet=node('div',undefined,'sheet');
  sheet.append(grid);
  panel.append(sheet);
 }
}

function draw(){
 const pair=data.pairs[menu.selectedIndex],q=question.value;
 for(const key of data.arms)el(key).setAttribute('aria-pressed',String(arm===key));
 el('ask').textContent=asks[q];
 el('histories').replaceChildren(...pair.map(history));
 const [a,b]=pair.map(item=>item.views[arm]);
 el('left').textContent=a;
 el('right').textContent=b;
 el('inspect').textContent='Inspect the exact evidence · '+names[arm];
 const same=pair[0].checked[q]===pair[1].checked[q];
 el('finding').textContent=a===b?
  'The evidence is identical. '+(same?(q==='current'?'Both final verdicts are visible.':'The reader cannot compare receipts from verdicts alone.'):'The reader cannot distinguish a recovery from an uninterrupted pass.'):
  (q==='continuous'?'A later pass brings B back to green. The earlier failure still counts against continuity.':
   q==='current'?'The final checks pass in both histories. An earlier failure changes the continuity answer only.':
   'Both final attempts use new job evidence. The opening receipts no longer match.');
 scores();
}

for(const key of data.arms){
 const button=node('button',names[key]);
 button.id=key;
 button.type='button';
 button.addEventListener('click',()=>{arm=key;draw()});
 el('arms').append(button);
}
data.pairs.forEach((pair,i)=>menu.add(new Option('Pair '+(i+1)+' of '+data.pairs.length,String(i))));
function shift(step){
 menu.selectedIndex=(menu.selectedIndex+step+menu.length)%menu.length;
 draw();
}
el('prev').addEventListener('click',()=>shift(-1));
el('next').addEventListener('click',()=>shift(1));
menu.addEventListener('change',draw);
question.addEventListener('change',draw);
el('check').textContent='The full checker matched all three answers on '+data.count+' histories, including '+data.pairs.length+' matched pairs.';
if(models.length){
 comparison();
 el('legend').hidden=false;
 data.orders.forEach((order,i)=>el('legend').append(node('span','Order '+(i+1)+' · '+order.join(' / '))));
 el('metrics').textContent='Pairs always score continuity. Both histories must be correct in both orders. For the selected question, “Both orders” counts histories answered correctly twice. “Wrong yes” counts incorrect yes answers across '+(data.count*2)+' choices. Tokens sum prompt lengths across those choices.';
 el('methods').hidden=false;
 el('methods').textContent='Two local 4-bit Qwen3 models chose one of three letters in two answer orders. The study designated 1.7B as the primary reader. Ties count as unknown. Identical prompts reused one result. A check mark means agreement with the full history. Unknown can be the cautious choice when evidence is omitted and still miss the full-history answer. The two sizes share one model family. Archive checks reproduce the scores. Confirming a run’s origin requires a separately trusted archive hash.';
}else{
 el('evidence').open=true;
 el('metrics').textContent='Distinct pairs have different evidence texts. Bytes include each paired history once, encoded as UTF-8 without the question or instructions. No model results loaded.';
}
draw();
</script>
</body>
</html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="*", type=Path, help="two score --details JSON files")
    args = parser.parse_args()
    try:
        reports = []
        for path in args.reports:
            with path.open("rb") as source:
                reports.append(decode(source.read(MAX_PACKET + 1)))
        print(render(reports))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
