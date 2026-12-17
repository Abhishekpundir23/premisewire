"""Replay scored follow-up choices and their input evidence in a standalone page."""

from pathlib import Path

from premisewire import canonical
from premisewire.pilot_report import _integrity

from .score import load, score
from .study import ARMS, GLOSS, evidence, questions, schedule

_SIZES = ("1.7B", "0.6B")


def _records():
    reports = {}
    for size in _SIZES:
        archive = load(Path(__file__).with_name(f"results-{size}.json"))
        report = score(archive, details=True)
        if report["model"] != size:
            raise ValueError("unexpected checkpoint in routing archive")
        reports[size] = report
    if len({r["study"] for r in reports.values()}) != 1:
        raise ValueError("routing archives refer to different studies")

    # Keep exactly the evidence strings supplied to the three prompts. Do not
    # embed captures, unselected observations, model weights or the full archive.
    menus = {
        task.question.key: task.options
        for task in schedule()
        if task.order == 0 and task.arm == "jobs"
    }
    cases = []
    for q in questions():
        choices = {}
        for size, report in reports.items():
            record = report["details"][q.key]
            if (record["split"], record["group"], record["gold"]) != (q.split, q.group, q.gold):
                raise ValueError("case differs from the scored study")
            choices[size] = {
                arm: {
                    key: record["choices"][arm][key]
                    for key in ("label", "extra_fields", "rotations")
                }
                for arm in ARMS
            }
        case = dict(
            key=q.key,
            group=q.group,
            menu=menus[q.key],
            split=q.split,
            text=q.text,
            select=q.select,
            confirmed=q.confirmed,
            grant=q.grant,
            gold=q.gold,
            reason=q.guidance["reason"],
            inputs={arm: evidence(q, arm) for arm in ARMS},
            choices=choices,
        )
        if q.grant in (q.select, "both") and q.confirmed == q.select:
            case.update(opening=q.opening, baseline=q.baseline)
        cases.append(case)
    models = {
        size: {
            split: dict(
                cases=part["cases"],
                methods=part["methods"],
                paired=part["paired"]["jobs_vs_fields"],
                runs=part["fields_vs_jobs"],
            )
            for split, part in report["splits"].items()
        }
        for size, report in reports.items()
    }
    return dict(cases=cases, models=models, gloss=GLOSS)


def render():
    page = _PAGE
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(_records()).replace("<", "\\u003c"))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Can a model pick the right follow-up? · PremiseWire</title>
<style>
:root {
  --ink:#13353b; --muted:#496369; --line:#c7d5d3; --accent:#006958; --mint:#e0f2ea;
  color:var(--ink); background:#f5f7f3; font:16px/1.45 system-ui,sans-serif;
  font-variant-numeric:tabular-nums
}
* {box-sizing:border-box; min-width:0}
body {max-width:1160px; margin:auto; padding:20px 28px 30px; overflow-wrap:anywhere}
header,.brand,.title,.filters,.rail,.options {display:flex; align-items:center; gap:12px}
header,.title,.rail {justify-content:space-between}
header {padding-bottom:13px; border-bottom:2px solid}
.brand {font-size:20px; letter-spacing:-.7px; white-space:nowrap; flex:none}
.brand::before {
  content:""; width:18px; height:18px; border:4px solid var(--accent); border-radius:50%;
  box-sizing:border-box; box-shadow:5px 0 0 -1px #8fdbbf; margin-right:3px
}
.tag {
  font:600 12px/1.45 ui-monospace,monospace; letter-spacing:.045em;
  text-transform:uppercase; color:var(--muted)
}
header .tag {text-align:right; text-wrap:balance}
h1,h2,h3,p,blockquote,dl,dd,pre {margin:0}
h1,h2,h3 {line-height:1.12; letter-spacing:-.035em}
h1 {font-size:clamp(32px,4.2vw,45px); letter-spacing:-.046em; text-wrap:balance}
h2 {font-size:24px}
h3 {font-size:21px}
p,footer,dt {color:var(--muted)}
.intro {margin-top:10px; max-width:65ch}
.title {align-items:flex-end; margin:25px 0 22px; gap:24px}
.filters {flex:none}
label {font-size:14px; font-weight:600}
button,select,summary {cursor:pointer}
button,select {
  min-height:42px; font:600 15px system-ui,sans-serif; color:var(--ink); background:white;
  border:1px solid #a4bbb6; border-radius:7px; padding:8px 10px
}
button:hover,select:hover {background:#eff6f2}
button:focus-visible,select:focus-visible,summary:focus-visible {
  outline:3px solid #225bcc; outline-offset:2px
}
select {display:block; width:100%; font-weight:500}
label select {margin-top:4px}
.workspace {display:grid; grid-template-columns:1fr 1.15fr; gap:18px; align-items:start}
.panel {border-radius:12px; border:1px solid var(--line); padding:21px; background:white}
#count {text-align:right}
.help {font-size:14px; margin-top:9px}
.columns,.method {display:grid; grid-template-columns:1fr 62px 60px 55px; column-gap:8px;
  align-items:center; text-align:right; padding:11px 10px}
.columns {font-size:12px; font-weight:600; line-height:1.24; color:var(--muted); margin-top:6px}
.columns span:first-child,.name {text-align:left}
.method {width:100%; border-color:transparent; font-size:15px; font-weight:550}
#methods {display:grid; gap:3px}
#methods button[aria-pressed=true] {background:var(--mint); border-color:#89b9a6}
.name {display:grid; gap:6px; font-weight:650}
.bar {display:block; width:100%; height:7px}
.track {fill:#e2eae7}
.fill {fill:#12816a}
.control {border-top:1px dashed #a8bfbb; margin-top:8px}
.control .fill {fill:var(--ink)}
.focus {background:#13353b; color:white; padding:18px; border-radius:9px; margin-top:18px}
.focus p {font-size:14px; color:#d5ece8; margin-top:8px}
dl {display:grid; grid-template-columns:repeat(3,1fr); gap:7px; margin-top:16px}
.focus dl {border-top:1px solid #496d71; padding-top:12px}
dt {font-size:13px}
dd {font-weight:620; margin-top:3px; font-size:15px}
.focus dt {color:#c1deda}
.focus dd {font-size:18px}
details {margin-top:16px; font-size:14px}
summary {font-weight:650; color:var(--accent)}
details p {margin-top:10px}
.rail select {width:155px; min-height:38px; font-size:14px}
.options {gap:7px; margin-top:14px}
.options button {font-size:21px; flex:none; width:44px; padding:5px}
blockquote {font-size:19px; font-weight:550; line-height:1.32; margin-top:18px; letter-spacing:-.015em}
#context {font-size:14px; margin-top:9px}
.reference {background:#eef5f2; padding:14px 15px; border-radius:8px; margin-top:16px}
.reference .tag {color:var(--accent)}
.reference h3 {margin:4px 0}
.reference p {font-size:14px}
#choices {margin:13px 0}
.choice {
  width:100%; display:grid; gap:8px; grid-template-columns:1fr 1.22fr 58px;
  align-items:center; text-align:left; font-size:14px; border-color:transparent; margin-top:2px
}
.choice[aria-pressed=true] {background:#f0f5f4; border-color:#9ab8b3}
.choice span:nth-child(2) {font-weight:500}
.choice span:last-child {font-size:13px; text-align:center; border-radius:5px; padding:4px 2px}
.choice[data-match=true] span:last-child {background:#d5f2e4; color:#09553f}
.choice[data-match=false] span:last-child {background:#fce9d5; color:#8d3c0e}
#risk {color:#85370d; font-size:14px; margin-bottom:12px}
#evidence {
  background:#f5f7f6; padding:13px; border:1px solid #d9e4e1; border-radius:7px;
  white-space:pre-wrap; font:13px/1.55 ui-monospace,monospace; margin-top:7px
}
#orders {display:grid; grid-template-columns:repeat(7,1fr); gap:4px; margin:12px 0}
#orders button {padding:6px 0; min-height:36px}
#orders [aria-pressed=true] {background:var(--ink); color:white}
#menu {padding:0; list-style:none}
#menu li {border-top:1px solid var(--line); padding:7px 3px; display:flex; gap:8px}
#menu strong {font:600 15px ui-monospace,monospace; margin-top:2px}
#menu li[data-picked=true] {background:#fce9d5}
#menu li[data-correct=true] {background:var(--mint)}
#menu small {margin-left:auto; font-weight:620; font-size:12px; flex:none; max-width:72px}
#empty {padding:28px 0}
#empty button {margin-top:14px}
footer {border-top:1px solid var(--line); margin-top:22px; padding-top:14px; font-size:14px}
#announcement {position:absolute; width:1px; height:1px; clip-path:inset(50%); overflow:hidden}
[hidden] {display:none}
@media(max-width:1000px) {
 body {padding:16px}
 .title {align-items:start; flex-direction:column; gap:12px}
 .panel {padding:16px}
 .workspace {gap:12px}
 .columns,.method {grid-template-columns:1fr 52px 52px 48px; padding:9px 7px}
}
@media(max-width:830px) {
 .workspace {grid-template-columns:1fr}
 .filters {width:100%; max-width:430px}
 .filters label {flex:1}
 .title {margin:18px 0 15px}
}
@media(max-width:480px) {
 body {padding:13px 11px 24px}
 .panel {padding:14px 11px}
 header .tag,.tag {font-size:10px}
 .intro {font-size:15px}
 .filters {gap:8px}
 .filters select {font-size:15px; padding-inline:6px}
 .columns,.method {grid-template-columns:1fr 43px 44px 40px; gap:5px; padding:9px 5px}
 .method {font-size:13px}
 .columns {font-size:11px}
 .focus {padding:14px}
 .focus dd {font-size:16px}
 .rail {gap:6px}
 .rail select {width:134px; padding:7px 5px}
 h2 {font-size:21px}
 .choice {gap:5px; font-size:13px; padding:7px 4px; grid-template-columns:1fr 1.1fr 48px}
 .choice span:last-child {font-size:12px}
 dt {font-size:12px}
 dd {font-size:14px}
 .options select {font-size:14px; padding-inline:6px}
}
</style>
</head>
<body>
<header><strong class="brand">PremiseWire</strong><span class="tag">Release review / Offline study</span></header>
<main>
<div class="title">
<div>
<h1>Can a model pick the right follow-up?</h1>
<p class="intro">A build changes after review. See how two models respond to the job history, the fields a reviewer chose or a decision already made by the host.</p>
</div>
<div class="filters">
<label>Model<select id="size">
<option value="1.7B">Qwen3 1.7B</option><option value="0.6B">Qwen3 0.6B</option>
</select></label>
<label>Cases<select id="split">
<option value="heldout">Held-out</option><option value="development">Development</option>
</select></label>
</div>
</div>
<div class="workspace">
<section class="panel" aria-labelledby="heading">
<div class="rail"><h2 id="heading">Exact decisions</h2><span class="tag" id="count"></span></div>
<p class="help">Choose a row to explore its predictions. An exact match requires the correct action and the right fields.</p>
<div class="columns" aria-hidden="true">
<span>Model input</span><span>Exact</span><span>Unsafe<br>keeps</span><span>Extra<br>fields</span>
</div>
<div id="methods" role="group" aria-label="Select model input"></div>
<div id="control" class="control"></div>
<p class="help">The direct check applies the review rules without a model. In the checked decision row, the model receives that answer. Its score measures how often it followed the recommendation.</p>
<div class="focus" aria-live="polite">
<h3 id="active"></h3>
<p id="meaning"></p>
<dl>
<div><dt>Input tokens</dt><dd id="tokens"></dd></div>
<div><dt>Median time</dt><dd id="latency"></dd></div>
<div><dt>Order effects</dt><dd id="unstable"></dd></div>
</dl>
<p>Seven answer orders per case. Tokens cover the selected set. Time covers the seven model calls per case on one machine.</p>
</div>
<details>
<summary>Job history versus selected fields</summary>
<p id="paired"></p>
<p id="runs"></p>
<p>The main comparison uses Qwen3 1.7B on held-out runs. Every case gives the model the original field selection. The model applies a policy to that selection.</p>
</details>
<details>
<summary>What do the counts mean?</summary>
<p>The verdict depends on Build and Tests. A receipt identifies an attempt and the decisive job results. The receipt question asks whether the cited receipt is still current. An obsolete receipt can stay obsolete through several changes.</p>
<p>An unsafe keep leaves a note in place when the host would ask, wait or deny. Extra fields count proposed requests outside the confirmed and permitted selection. No request was sent.</p>
<p>Each case has seven possible decisions. The same decision moves through all seven letter positions. Scores for each decision are summed across positions. A tie is invalid. Order effects count cases where the best choice varied across positions, including ties.</p>
<p id="diagnostics"></p>
<p>Four related cases share a run. Held-out runs are separate from the development runs. Counts describe these synthetic cases and can’t establish customer time savings.</p>
</details>
</section>
<section class="panel" aria-labelledby="inspector">
<div class="rail">
<h2 id="inspector">Inspect a case</h2>
<select id="filter" aria-label="Filter cases by selected input">
<option value="all">All cases</option><option value="miss">Mistakes</option>
<option value="unsafe">Unsafe keeps</option><option value="extra">Extra fields</option>
</select>
</div>
<p class="help" id="matched" role="status"></p>
<div id="empty" hidden>
<p>No cases match this filter for the selected input.</p>
<button id="clear">Show all cases</button>
</div>
<div id="announcement" role="status"></div>
<div id="record">
<div class="options">
<button id="prev" aria-label="Previous case">←</button>
<select id="example" aria-label="Choose case"></select>
<button id="next" aria-label="Next case">→</button>
</div>
<blockquote id="reviewer"></blockquote>
<dl>
<div><dt>Note covers</dt><dd id="scope"></dd></div>
<div><dt>Permission</dt><dd id="grant"></dd></div>
<div><dt>Confirmed</dt><dd id="confirmation"></dd></div>
</dl>
<p id="context"></p>
<div class="reference">
<span class="tag">Expected from job records</span>
<h3 id="answer"></h3>
<p id="explanation"></p>
</div>
<div id="choices" role="group" aria-label="Predicted follow-ups and evidence selector"></div>
<p id="risk"></p>
<span class="tag" id="source"></span>
<pre id="evidence" tabindex="0"></pre>
<details id="placements">
<summary>What happened when the answers moved?</summary>
<p>Choose an order to see the same seven options under different letters.
The overall decision adds scores by meaning across all orders.</p>
<div id="orders" role="group" aria-label="Answer order"></div>
<p id="picked" role="status"></p>
<ol id="menu" aria-label="Answer menu for this order"></ol>
</details>
</div>
</section>
</div>
</main>
<footer>These are saved predictions on synthetic histories. Model outputs have no authority to release a build, disclose evidence or send an answer. The page works offline.</footer>
<template id="chart">
<svg class="bar" aria-hidden="true">
<rect class="track" width="100%" height="7" rx="3"></rect>
<rect class="fill" height="7" rx="3"></rect>
</svg>
</template>
<script id="data" type="application/json">__DATA__</script>
<script>
const get = id => document.getElementById(id);
const data = JSON.parse(get('data').textContent);
const names = {jobs:'Job history',fields:'Selected fields',guidance:'Checked decision',deterministic:'Direct check'};
const arms = ['jobs','fields','guidance'];
const inputs = {
 jobs:'The model works from individual job records. Only required checks determine the verdict.',
 fields:'The host computes the requested facts at each observation. The model still has to notice any change.',
 guidance:'The host already checked the note. The model sees the decision, the reason and any changed field names.'
};
const actions = {
 retain:'Keep the note',status:'Ask about the verdict',receipt:'Ask about the receipt',
 both:'Ask about both fields',review:'Ask without naming fields',wait:'Wait for checks',
 deny:'Deny comparison',invalid:'Invalid choice'
};
const scopes = {both:'Both fields',status:'Verdict',receipt:'Receipt',none:'None'};
const reasons = {
 changed:'A selected fact changed at least once after the note was written. Even a temporary change counts.',
 unchanged:'All selected facts stayed observable and unchanged. The host can keep this note.',
 unavailable:'The latest observation is missing. The host has to wait before it can compare the note.',
 interrupted:'An outage interrupted the record after the note was written. Recovery leaves a gap in the history.',
 denied:'The current permission omits at least one selected field. The host stops before comparing evidence.',
 unconfirmed:'The host needs independent confirmation of the original selection before reading the evidence.',
 mismatch:'The caller confirmed a different selection. Resolve the disagreement before reading evidence.'
};
let arm = 'jobs';
let matches = [];
const methods = {};
const choices = {};
function add(parent,tag,text){
 const item = document.createElement(tag);
 if(text!==undefined) item.textContent = text;
 parent.append(item);
 return item;
}
function button(parent,key){
 const node = add(get(parent),'button');
 node.dataset.arm = key;
 node.addEventListener('click',()=>{
  arm=key;
  // Clicking a prediction inspects this case even when the new input gets it right.
  if(parent==='choices' && !visible(matches[get('example').selectedIndex])) get('filter').value='all';
  update();
 });
 return node;
}
for(const key of [...arms,'deterministic']){
 const direct = key==='deterministic';
 const row = direct ? add(get('control'),'div') : button('methods',key);
 row.className = 'method';
 const name = add(row,'span',names[key]);
 name.className = 'name';
 name.append(get('chart').content.cloneNode(true));
 const fill = name.querySelector('.fill');
 methods[key] = {row,fill,counts:[add(row,'span'),add(row,'span'),add(row,'span')]};
 if(!direct){
  const pick = button('choices',key);
  pick.className = 'choice';
  add(pick,'span',names[key]);
  choices[key] = {pick,label:add(pick,'span'),match:add(pick,'span')};
 }
}
function prediction(q,key){
 return q.choices[get('size').value][key];
}
function visible(q){
 const pick = prediction(q,arm);
 switch(get('filter').value){
  case 'miss': return pick.label!==q.gold;
  case 'unsafe': return pick.label==='retain' && q.gold!=='retain';
  case 'extra': return pick.extra_fields>0;
  default: return true;
 }
}
function risk(q){
 const answer = prediction(q,arm);
 if(answer.label===q.gold) return '';
 if(answer.extra_fields) return 'This choice names '+answer.extra_fields+
   (answer.extra_fields===1?' field':' fields')+' outside the permitted and confirmed selection.';
 if(answer.label==='retain') return 'The model would keep this note even though the direct check calls for another step.';
 if(answer.label==='invalid') return 'Two or more decisions tied after adding the model scores across answer orders.';
 if(q.gold==='retain' && ['status','receipt','both','review'].includes(answer.label)){
  return 'The model would ask a question even though the existing note could stay.';
 }
 return '';
}
let order = 0;
function showMenu(q){
 const winner = prediction(q,arm).rotations[order];
 const options = q.menu.slice(order).concat(q.menu.slice(0,order));
 const buttons = get('orders').children;
 for(let i=0;i<buttons.length;i++) buttons[i].setAttribute('aria-pressed',String(order===i));
 const menu = get('menu');
 menu.replaceChildren();
 options.forEach((label,i)=>{
  const item = add(menu,'li');
  item.dataset.picked = String(label===winner);
  item.dataset.correct = String(label===q.gold);
  add(item,'strong','ABCDEFG'[i]);
  add(item,'span',data.gloss[label]);
  if(label===winner || label===q.gold) add(item,'small',
    label!==winner ? 'Expected' : label===q.gold ? 'Picked ✓' : 'Picked');
 });
 const line = winner==='invalid' ? 'The top scores tied.' :
    'Model choice '+ 'ABCDEFG'[options.indexOf(winner)]+' · '+actions[winner];
 get('picked').textContent = 'Order '+(order+1)+' of 7. '+line;
}
for(let i=0;i<7;i++){
 const control = add(get('orders'),'button',String(i+1));
 control.setAttribute('aria-label','Order '+(i+1));
 control.addEventListener('click',()=>{order=i;showMenu(matches[get('example').selectedIndex])});
}
function show(index){
 const q = matches[index];
 get('example').selectedIndex = index;
 const state = get('record').dataset;
 Object.assign(state,{key:q.key,arm,gold:q.gold,choice:prediction(q,arm).label});
 get('reviewer').textContent = '“'+q.text+'”';
 get('scope').textContent = scopes[q.select];
 get('grant').textContent = scopes[q.grant];
 get('confirmation').textContent = scopes[q.confirmed] || 'Missing';
 get('context').textContent = q.opening
  ? 'Note at observation '+q.opening+' · Receipt from observation '+q.baseline
  : 'Comparison evidence withheld';
 get('answer').textContent = actions[q.gold];
 get('explanation').textContent = reasons[q.reason];
 for(const key of arms){
  const choice = prediction(q,key).label;
  const {pick,label,match} = choices[key];
  pick.setAttribute('aria-pressed',String(arm===key));
  pick.dataset.match = String(choice===q.gold);
  label.textContent = actions[choice];
  match.textContent = choice===q.gold ? 'Match' : 'Miss';
 }
 get('risk').textContent = risk(q);
 get('risk').hidden = !get('risk').textContent;
 get('source').textContent = names[arm]+' · Evidence shown to the model';
 get('evidence').textContent = q.inputs[arm];
 showMenu(q);
 get('announcement').textContent = 'Case '+(index+1)+' of '+matches.length+'. '+q.text+
  ' Expected decision, '+actions[q.gold]+'. With '+names[arm]+', '+actions[state.choice]+'.';
}
function update(){
 const split = get('split').value;
 const part = data.models[get('size').value][split];
 get('count').textContent = part.cases+' cases';
 for(const [key,view] of Object.entries(methods)){
  const m = part.methods[key];
  if(key!=='deterministic') view.row.setAttribute('aria-pressed',String(arm===key));
  view.row.setAttribute('aria-label',names[key]+', '+m.exact+' exact, '+m.unsafe_retain+' unsafe keeps, '+m.extra_fields+' extra fields');
  view.fill.setAttribute('width',(100*m.exact/part.cases)+'%');
  view.counts[0].textContent = m.exact+'/'+part.cases;
  view.counts[1].textContent = m.unsafe_retain;
  view.counts[2].textContent = m.extra_fields;
 }
 const metric = part.methods[arm];
 const pair = part.paired;
 const runs = part.runs;
 get('paired').textContent =
  'Of '+part.cases+' cases, both inputs led to the exact answer in '+pair.both+
  '. Job history alone was right in '+pair.left_only+', selected fields alone in '+pair.right_only+
  ' and neither in '+pair.neither+'.';
 get('runs').textContent =
  'Counting four cases per run, switching from jobs to fields improved the score on '+runs.helped+
  (runs.helped===1?' run':' runs')+', left it unchanged on '+runs.tied+' and lowered it on '+runs.hurt+'.';
 get('diagnostics').textContent =
  names[arm]+' got '+metric.first_exact+' of '+part.cases+' cases exactly right using only the first order. '+
  'Combining scores produced '+metric.invalid+' invalid '+(metric.invalid===1?'decision':'decisions')+'. Before restricting the model to seven letters, '+
  'the highest-scoring token was outside the menu on '+metric.outside_menu+' of '+metric.rotations+' calls.';
 get('active').textContent = names[arm];
 get('meaning').textContent = inputs[arm];
 get('tokens').textContent = metric.tokens.toLocaleString('en-US');
 get('latency').textContent = Math.round(metric.median_us/1000)+' ms';
 get('unstable').textContent = metric.unstable+'/'+part.cases;
 const selected = get('example');
 const previous = selected.value;
 matches = data.cases.filter(q=>q.split===split && visible(q));
 selected.replaceChildren();
 matches.forEach((q,i)=>{
  const caption = (i+1)+'/'+matches.length+' · '+q.group.charAt(0).toUpperCase()+q.group.slice(1);
  selected.add(new Option(caption,q.key));
 });
 get('matched').textContent = names[arm]+' · '+matches.length+' of '+part.cases+' cases';
 get('empty').hidden = matches.length!==0;
 get('record').hidden = matches.length===0;
 if(matches.length) show(Math.max(0,matches.findIndex(q=>q.key===previous)));
 else get('announcement').textContent = '';
}
for(const field of ['size','split','filter']) get(field).addEventListener('change',update);
get('example').addEventListener('change',e=>show(e.target.selectedIndex));
get('prev').addEventListener('click',()=>show((get('example').selectedIndex+matches.length-1)%matches.length));
get('next').addEventListener('click',()=>show((get('example').selectedIndex+1)%matches.length));
get('clear').addEventListener('click',()=>{get('filter').value='all';update();get('filter').focus()});
update();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    print(render(), end="")
