"""Explore a fixed series of rule changes, retries and delayed review decisions offline."""

from experiments.ledger import study
from experiments.ledger.scenarios import NOTES
from premisewire import canonical
from premisewire.pilot_report import _integrity


def render() -> str:
    """Embed the deterministic labelled simulation, without clocks or live review state."""
    payload = canonical(dict(study=study(details=True), notes=NOTES))
    page = _HTML
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DEMO__", payload.replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>What if the answer changes back? · PremiseWire</title>
<style>
:root{
 color-scheme:light;--ink:#102f3b;--muted:#4d6469;--line:#d4dfda;--teal:#006453;
 --mint:#daf5e9;--rust:#923808;--cream:#fff0db;--mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace;
}
*{box-sizing:border-box}
body{max-width:1168px;margin:auto;padding:0 26px;background:#f5f7f3;color:var(--ink);
 font:16px/1.45 system-ui,-apple-system,sans-serif;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
h1,h2,p,fieldset{margin:0;padding:0}
p{color:var(--muted);text-wrap:pretty}
header,.brand,.tag,.line,.event,.option>span{display:flex;align-items:center;gap:10px}
header,.line,.option>span{justify-content:space-between}
header,.line{flex-wrap:wrap}
header{padding:17px 0;border-bottom:1px solid var(--line)}
.brand{font-size:21px;font-weight:760;letter-spacing:-.045em;gap:7px}
.tag,.eyebrow{font:650 12px/1.45 var(--mono);letter-spacing:.065em;text-transform:uppercase}
.tag{color:var(--teal)}
.tag:before{content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
.eyebrow{color:var(--muted)}
h1{font:normal clamp(36px,5.25vw,68px)/1.08 Georgia,serif;letter-spacing:-.056em;
 margin:24px 0 8px;text-wrap:balance}
h1 em{color:var(--teal)}
.intro{font-size:clamp(16px,1.45vw,19px);margin-bottom:23px}
h2{font-size:22px;line-height:1.22;letter-spacing:-.035em}
.board{border:1px solid var(--line);border-radius:18px;background:white}
fieldset{border:none;min-width:0}
label{position:relative;cursor:pointer}
input{position:absolute;opacity:0;width:1px;height:1px}
select:focus-visible,input:focus-visible+span{outline:3px solid #e97a2e;outline-offset:3px}
.filters{background:var(--ink);color:white;margin:-1px;border-radius:18px 18px 0 0;padding:20px 25px;
 display:grid;grid-template-columns:30% 1fr;gap:30px;align-items:center}
.filters .eyebrow{color:#a6d8cc}
.filters label{display:block;min-width:0}
.select{display:block;position:relative;margin-top:7px}
.select:after{position:absolute;right:16px;top:18px;content:"";width:7px;height:7px;
 border:solid #d6fcf3;border-width:0 2px 2px 0;transform:rotate(45deg);pointer-events:none}
select{appearance:none;width:100%;min-width:0;font:620 16px/1.4 system-ui;color:white;
 background:#254653;border:1px solid #62828a;border-radius:8px;padding:11px 34px 11px 13px;cursor:pointer}
select:hover{border-color:#acf2de}
option{color:white;background:var(--ink)}
#timeline{display:grid;grid-template-columns:repeat(5,1fr);position:relative}
#timeline:before{content:"";background:#62828a;position:absolute;top:20px;left:10%;right:10%;height:2px}
#timeline span{display:grid;justify-items:center;gap:6px;border-radius:8px;color:#d4e5e4;font-size:14px;font-weight:550}
#timeline b{display:grid;place-items:center;width:40px;height:40px;border:2px solid #77949c;
 background:var(--ink);border-radius:50%;font:650 16px/1 var(--mono)}
#timeline label:hover b{border-color:var(--mint)}
#timeline :checked+span{color:white;font-weight:700}
#timeline :checked+span b{background:#a6f3d4;color:var(--ink);border-color:#a6f3d4;box-shadow:0 0 0 4px #a6f3d421}
.event{padding:15px 25px;gap:18px;border-bottom:1px solid var(--line);background:#eef6f3}
.event p{color:#334f54;font-size:15px}
.event .eyebrow{flex:none;color:var(--teal)}
.split{display:grid;grid-template-columns:32% 1fr}
.queue{border-right:1px solid var(--line)}
.queue,.inspect{padding:22px 25px;min-width:0}
#counts{font-size:21px;letter-spacing:-.03em;font-weight:670;margin-bottom:12px}
#counts span{color:var(--rust)}
#counts b{color:var(--teal);font-weight:inherit}
#choices{display:grid;gap:5px}
.option>span{border:1px solid transparent;border-radius:9px;padding:10px 12px;min-height:48px;
 font-weight:600;letter-spacing:-.02em}
.option:hover>span{border-color:#92b5ae}
.option :checked+span{border-color:var(--teal);background:#f1f8f4;box-shadow:inset 3px 0 var(--teal)}
.badge{display:inline-block;font-weight:650;font-size:13px;padding:3px 9px;letter-spacing:0;border-radius:6px;
 color:var(--teal);background:var(--mint)}
.badge.pending{color:var(--rust);background:var(--cream)}
.badge.missed{color:#90291c;background:#ffe0d8}
#why{margin:9px 0 14px;font-size:15px;min-height:2.9em}
table{width:100%;border-collapse:collapse;text-align:left;font-size:15px}
th,td{padding:10px 9px;border-bottom:1px solid var(--line)}
thead th{font-size:12px;letter-spacing:.05em;text-transform:uppercase;color:var(--muted);padding-top:3px}
tbody th{font-weight:550;line-height:1.3}
#answers td{text-transform:capitalize}
#answers td:last-child{font-weight:680}
td.changed{background:#fff3df;color:var(--rust)}
#historyLine{font-size:14px;margin-top:13px}
#historyLine b{margin-right:10px;color:var(--ink)}
.comparison{padding:24px 0}
.comparison p{font-size:15px;margin:7px 0 14px}
.comparison td{font-variant-numeric:tabular-nums}
.comparison tbody tr:last-child{background:#e5f1eb}
.comparison td:nth-child(n+3),.comparison thead th:nth-child(n+3){text-align:right}
footer{padding:1px 0 23px;font-size:14px}
@media(max-width:980px){
 .filters{grid-template-columns:275px 1fr;gap:15px}
 .split{grid-template-columns:295px 1fr}
 .queue,.inspect{padding:18px 16px}
 .option>span{padding:9px}
 #answers{font-size:14px}
 th,td{padding:9px 6px}
}
@media(max-width:820px){
 .filters{grid-template-columns:1fr;padding:17px 20px;gap:20px}
 .split{grid-template-columns:1fr}
 .queue{border-right:0;border-bottom:1px solid var(--line)}
 .queue,.inspect{padding:16px 20px}
 #choices{grid-template-columns:1fr 1fr;gap:5px 9px}
 .event{padding:14px 20px;display:grid;gap:4px}
 #why{min-height:0}
}
@media(max-width:620px){
 body{padding:0 12px}
 .brand{font-size:18px}
 .tag,.eyebrow{font-size:11px}
 header{padding:13px 0}
 h1{margin-top:18px}
 .intro{margin-bottom:16px}
 .filters,.queue,.inspect,.event{padding:14px}
 .filters{gap:15px}
 #timeline span{font-size:12px}
 #timeline b{width:34px;height:34px;font-size:14px}
 #timeline:before{top:16px}
 #timeline{margin:3px -6px}
 .event p,#why,.comparison p{font-size:14px}
 .option>span{flex-direction:column;align-items:start;gap:5px;font-size:15px}
 #counts,h2{font-size:20px}
 #counts{margin-bottom:7px}
 .badge{font-size:12px;padding:2px 7px}
 .line{gap:5px}
 th,td{padding:9px 5px}
 thead th{font-size:11px;letter-spacing:.02em}
 .comparison table{font-size:14px}
}
@media(max-width:500px){
 #historyLine b{display:block}
 #answers tr{display:grid;grid-template-columns:repeat(3,1fr);text-align:center}
 #answers thead th:first-child{position:absolute;width:1px;height:1px;padding:0;overflow:hidden;clip-path:inset(50%)}
 #answers tbody th{grid-column:1/-1;text-align:left;padding-bottom:0;border:0}
 #answers td{padding:7px 0;margin-top:6px}
 .comparison th,.comparison td{padding:9px 3px}
 .comparison thead th{font-size:10px}
 .comparison th:first-child{width:35%}
}
@media(max-width:395px){
 .tag{font-size:9px;letter-spacing:.03em}
 .brand{font-size:17px}
 .option>span{font-size:14px;padding:8px}
 .comparison table,#answers{font-size:13px}
 #timeline span{font-size:11px}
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
 <span class="tag">Offline simulation</span>
</header>
<main>
<h1>What if the answer <em>changes back?</em></h1>
<p class="intro">Follow four release notes through changing rules and evidence. See which changes still need a reviewer.</p>
<noscript>Enable JavaScript to replay the local examples.</noscript>
<section class="board" aria-label="Replay a release review">
 <div class="filters">
  <label><span class="eyebrow">Build history</span>
   <span class="select"><select id="history"></select></span>
  </label>
  <fieldset aria-label="Select a step" id="timeline"></fieldset>
 </div>
 <div class="event" aria-live="polite" aria-atomic="true">
  <span class="eyebrow" id="stage"></span>
  <p id="event"></p>
 </div>
 <div class="split">
  <fieldset class="queue" aria-label="Select a note from the durable queue">
   <div id="counts" aria-live="polite" aria-atomic="true"></div>
   <div id="choices"></div>
  </fieldset>
  <section class="inspect" aria-live="polite" aria-atomic="true">
   <div class="line"><h2 id="title"></h2><span class="eyebrow" id="baseline"></span></div>
   <p id="why"></p>
   <table id="answers" aria-labelledby="title">
    <thead><tr><th scope="col">Question</th><th scope="col">Reviewed</th><th scope="col">Previous</th><th scope="col">Current</th></tr></thead>
    <tbody></tbody>
   </table>
   <div id="historyLine"></div>
  </section>
 </div>
</section>
<section class="comparison" aria-labelledby="compare">
 <div class="line"><h2 id="compare">Which methods keep the note open?</h2><span class="eyebrow" id="selected"></span></div>
 <p id="coverage"></p>
 <table aria-labelledby="compare">
  <thead><tr><th scope="col">Method</th><th scope="col">This note</th><th scope="col">Missed</th><th scope="col">Extra</th></tr></thead>
  <tbody id="methods"></tbody>
 </table>
</section>
<footer>
 <p>All histories are synthetic. Each step shows the queue before any acknowledgment at that step.
    Selecting a note changes only this view. The host must check access again before use. No result authorizes a release.</p>
</footer>
</main>
<script type="application/json" id="demo">__DEMO__</script>
<script>
'use strict';
const {study,notes} = JSON.parse(document.getElementById('demo').textContent);
const byId = id => document.getElementById(id);
const selected = name => document.querySelector('input[name="'+name+'"]:checked').value;
function make(tag, text, css) {
 const element = document.createElement(tag);
 element.textContent = text;
 if (css) element.className = css;
 return element;
}
const labels = {review:'Review request',release:'Release summary',citation:'Evidence note',recovery:'Rerun plan'};
const questions = {
 'review.required':'Do we need a review?',
 'release.approved':'Is the release approved?',
 'citation.reusable':'Can we reuse the citation?',
 'rerun.required':'Do the checks need a rerun?'
};
const shortNames = {
 'review.required':'Review required', 'release.approved':'Release approval',
 'citation.reusable':'Citation reuse','rerun.required':'Rerun required'
};
const histories = {
 steady:'Passing rerun',recovered:'Recovered failure',workflow:'Workflow completed',
 skipped:'Skipped attempt',unresolved:'Check in progress',failed:'Failed check',
 restored:'Connection restored',outage:'No current signal',partial:'Missing job',gapfailure:'Failure after gap'
};
const stages = [
 ['Start','The first checks passed. All four notes start from this reviewed decision.'],
 ['Jobs','The full build history arrives. The rule stays the same.'],
 ['Rule v2','A new rule calls for a review when the cited jobs change.'],
 ['Rule v3','Release approval now depends on the latest checks alone.'],
 ['Rule v1','The original rule returns. The full build history stays in place.']
];
const methods = {
 adjacent:'Compare to previous step',baseline:'Compare to last review',
 replay:'Replay every change',ledger:'Keep a durable queue'
};
function radio(group, value, checked, caption) {
 const input = document.createElement('input');
 input.type = 'radio';
 input.name = group;
 input.value = value;
 input.checked = checked;
 const label = make('label','',group === 'note'?'option':'');
 label.append(input,caption);
 label.addEventListener('change',refresh);
 return label;
}
const selector = byId('history');
for (const row of study.rows) {
 const [block,example] = row.key.split('-');
 const name = example.replace(/\d+$/,'');
 const suffix = example.slice(name.length);
 const label = histories[name]+(suffix?' '+suffix:'')+' · Set '+block.slice(1);
 selector.add(new Option(label,row.key));
}
selector.value = 'b1-recovered1';
selector.addEventListener('change',refresh);
stages.forEach(([name],i) => {
 const caption = make('span',name);
 caption.prepend(make('b',i+1));
 byId('timeline').append(radio('step',i+1,i===3,caption));
});
for (const note of notes) {
 const caption = make('span',labels[note.id]);
 const badge = make('span','','badge');
 badge.id = 'badge-'+note.id;
 caption.append(badge);
 byId('choices').append(radio('note',note.id,note.id==='recovery',caption));
}
function describe(step) {
 const text = [stages[step.epoch-1][1]];
 for (const {event,outcome} of step.controls) {
  if (event==='withdraw' && outcome==='deny') {
   text.push('Loss of access interrupted the first attempt. Only the authorized retry returned a queue.');
  }
  if (event==='retry_update' && outcome==='duplicate') text.push('A second delivery left the queue unchanged.');
  if (event==='late_ack' && outcome==='rejected') text.push('The queue rejected a late acknowledgment for step 2.');
 }
 if (step.acknowledged.includes('citation')) text.push('The reviewer acknowledged the evidence note after this snapshot.');
 if (step.controls.some(c=>c.event==='retry_ack' && c.outcome==='duplicate')) {
  text.push('A repeat had no effect.');
 }
 byId('stage').textContent = 'Step '+step.epoch+' · '+step.version+' · Revision '+step.revision;
 byId('event').textContent = text.join(' ');
}
function inspect(steps,step,note) {
 const earlier = steps.slice(0,step.epoch-1);
 const baseline = earlier.filter(s=>s.acknowledged.includes(note.id)).at(-1) || steps[0];
 const previous = earlier.at(-1);
 const since = steps.slice(baseline.epoch-1,step.epoch);
 const pending = step.pending.includes(note.id);
 const matches = note.goals.every(g=>step.answers[g]===baseline.answers[g]);
 byId('title').textContent = labels[note.id];
 byId('baseline').textContent = 'Last reviewed at step '+baseline.epoch;
 let reason = 'The answers have held since this note was reviewed. No change is waiting.';
 if (step.epoch===1) reason = 'The opening answers form the starting point for this note.';
 if (pending) {
  const first = since.find(s=>s.pending.includes(note.id));
  reason = matches
   ? 'The answers match the last review again. The change at step '+first.epoch+' still needs acknowledgment.'
   : 'The answers differ from the last review. This note has been pending since step '+first.epoch+'.';
  if (matches && note.goals.includes('release.approved') && first.answers['release.approved']==='conflict') {
   reason = 'A failed check followed by a pass created a conflict at step '+first.epoch+
    '. The answer has returned to its original value, but nobody has reviewed that conflict.';
  }
 }
 byId('why').textContent = reason;
 byId('answers').querySelector('tbody').replaceChildren(...note.goals.map(goal=>{
  const row = document.createElement('tr');
  row.dataset.goal = goal;
  const question = make('th',questions[goal]);
  question.scope = 'row';
  row.append(question);
  for (const record of [baseline,previous,step]) {
   const answer = record?record.answers[goal]:'—';
   const changed = record && answer!==baseline.answers[goal];
   row.append(make('td',answer,changed?'changed':''));
  }
  return row;
 }));
 const changed = note.goals.filter(g=>since.some(s=>s.answers[g]!==baseline.answers[g]));
 const line = byId('historyLine');
 line.replaceChildren();
 for (const goal of changed) {
  const values = since.map(s=>s.answers[goal]).filter((value,i,list)=>!i||value!==list[i-1]);
  const path = make('p','');
  path.append(make('b',shortNames[goal]),values.join(' → '));
  line.append(path);
 }
 if (!changed.length) line.append(make('p','Only a current acknowledgment can close a pending note.'));
}
function compare(step,note) {
 byId('selected').textContent = labels[note.id]+' · Step '+step.epoch;
 byId('methods').replaceChildren(...Object.entries(methods).map(([id,name])=>{
  const result = study.methods[id];
  const pending = (id==='ledger'?step.pending:step[id]).includes(note.id);
  const row = document.createElement('tr');
  row.dataset.method = id;
  const method = make('th',name);
  method.scope = 'row';
  const current = make('td','');
  const missed = !pending && step.expected.includes(note.id);
  const status = missed?'Missed':pending?'Pending':'Clear';
  current.append(make('span',status,'badge '+status.toLowerCase()));
  row.append(method,current,make('td',result.missed),make('td',result.unnecessary));
  return row;
 }));
}
function refresh() {
 const {steps} = study.rows[selector.selectedIndex];
 const step = steps[Number(selected('step'))-1];
 const note = notes.find(n=>n.id===selected('note'));
 describe(step);
 byId('counts').replaceChildren(make('span',step.pending.length+' pending'),' · ',
   make('b',notes.length-step.pending.length+' reviewed'));
 for (const {id} of notes) {
  const badge = byId('badge-'+id);
  const pending = step.pending.includes(id);
  badge.textContent = pending?'Pending':'Reviewed';
  badge.className = pending?'badge pending':'badge';
 }
 inspect(steps,step,note);
 compare(step,note);
}
byId('coverage').textContent = 'Across '+study.histories+' histories, '+study.required+' of '+
 study.notes.toLocaleString('en-US')+' note checks required review. We count missed and extra reviews at each update, so one note can count more than once.';
refresh();
</script>
</body>
</html>"""


def main():
    print(render())


if __name__ == "__main__":
    main()
