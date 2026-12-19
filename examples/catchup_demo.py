"""Explore missed decisions and interruptions using an offline catch-up study."""

from experiments.catchup import study
from experiments.ledger.scenarios import NOTES
from premisewire import canonical
from premisewire.pilot_report import _integrity


def render() -> str:
    """Publish labelled outcomes only. No live permissions, receipts or note tickets."""
    result = study(details=True)
    for row in result["rows"]:
        row["pending"] = [
            {key: value for key, value in entry.items() if key != "ticket"}
            for entry in row["pending"]
        ]
    page = _HTML
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    payload = canonical(dict(study=result, notes=NOTES))
    return page.replace("__DEMO__", payload.replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>What changed while you were away? · PremiseWire</title>
<style>
:root{
 color-scheme:light;--ink:#102f3b;--teal:#006453;--muted:#485f63;--line:#d1ddd8;
 --mint:#d9f5e9;--rust:#90380b;--cream:#fff0db;--mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace;
}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{max-width:1160px;margin:auto;background:#f5f7f3;padding:0 24px;color:var(--ink);
 font:16px/1.45 system-ui,-apple-system,sans-serif;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
p,h1,h2,h3,fieldset,ol,legend{margin:0;padding:0}
p{color:var(--muted);text-wrap:pretty}
header,.brand,.tag,.line,.state,.switch,.choice>span{display:flex;align-items:center;gap:10px}
header,.line,.choice>span{justify-content:space-between}
header,.line{flex-wrap:wrap}
header{padding:16px 0;border-bottom:1px solid var(--line)}
.brand{font-weight:760;font-size:21px;letter-spacing:-.045em;gap:7px}
.tag,.small{font:650 12px/1.4 var(--mono);text-transform:uppercase;letter-spacing:.06em}
.tag{color:var(--teal)}
.tag:before{content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
.small{color:var(--muted)}
h1{font:normal clamp(36px,5.1vw,65px)/1.06 Georgia,serif;letter-spacing:-.055em;
 margin:23px 0 9px;text-wrap:balance}
h1 em{color:var(--teal)}
.intro{font-size:clamp(16px,1.45vw,19px);margin-bottom:22px}
h2{font-size:22px;line-height:1.2;letter-spacing:-.035em}
h3{font-size:17px;line-height:1.3;letter-spacing:-.02em}
.panel{border:1px solid var(--line);background:#fff;border-radius:18px}
fieldset{border:0;min-width:0}
label{position:relative;display:block;cursor:pointer;min-width:0}
input{position:absolute;opacity:0;height:1px;width:1px}
select:focus-visible,input:focus-visible+span{outline:3px solid #eb7823;outline-offset:3px}
.filters{display:grid;align-items:center;grid-template-columns:28% 25% 1fr;gap:24px;
 margin:-1px;background:var(--ink);border-radius:18px 18px 0 0;padding:19px 24px}
.filters .small{color:#b0dad0;display:block;margin-bottom:6px}
.picker{display:block;position:relative}
.picker:after{position:absolute;right:15px;top:16px;content:"";pointer-events:none;
 width:7px;height:7px;border:solid #c3ffea;border-width:0 2px 2px 0;transform:rotate(45deg)}
select,.switch span{font:620 16px/1.4 system-ui;color:white;background:#254653;
 border:1px solid #698991;border-radius:8px;min-height:46px}
select{appearance:none;width:100%;padding:10px 35px 10px 13px;cursor:pointer}
.switch{gap:6px}
.switch label{flex:1}
.switch span{display:grid;place-items:center;padding:8px}
.switch :checked+span{background:#aff4d7;color:var(--ink);border-color:#aff4d7}
select:hover,.switch label:hover span{border-color:#aff4d7}
option{color:white;background:var(--ink)}
.state{background:#edf7f2;border-bottom:1px solid var(--line);padding:16px 24px;gap:18px}
.state.error{background:#fff4e5}
.state h2{font-size:20px;color:var(--teal);margin-bottom:5px}
.state.error h2{color:var(--rust)}
.state p{color:#344f52;font-size:15px}
.route{display:flex;align-items:center;flex:none;gap:3px;font:660 14px/1 var(--mono)}
.route li{display:flex;align-items:center;gap:3px;list-style:none}
.route li+li:before{content:"→";color:var(--muted)}
.route b{background:white;color:var(--ink);border:1px solid #b6c8c1;display:grid;place-items:center;
 width:32px;height:32px;border-radius:50%}
.route li:first-child b{background:var(--ink);color:white;border-color:var(--ink)}
.state:not(.error) li:last-child b{background:var(--teal);color:white;border-color:var(--teal)}
.error .route li:not(:first-child) b{color:var(--rust);border-color:#cba381;border-style:dashed}
.split{display:grid;grid-template-columns:29% 1fr}
.queue,.review,.blocked{padding:20px 23px 22px;min-width:0}
.queue{border-right:1px solid var(--line)}
#notes{display:grid;margin-top:11px;gap:5px}
.choice>span{border:1px solid transparent;border-radius:9px;padding:9px 11px;min-height:46px;
 font-weight:600;letter-spacing:-.02em}
.choice:hover>span{border-color:#9ebeb6}
.choice :checked+span{background:#eff8f3;border-color:var(--teal);box-shadow:inset 3px 0 var(--teal)}
.badge{display:inline-block;font-size:13px;font-weight:650;letter-spacing:0;padding:3px 9px;
 color:var(--teal);background:var(--mint);border-radius:6px}
.badge.pending{color:var(--rust);background:var(--cream)}
.badge.missed{color:#90291c;background:#ffe0d8}
.review .small{color:var(--teal)}
#why{font-size:15px;margin:8px 0 14px;min-height:2.9em}
table{border-collapse:collapse;width:100%;text-align:left;font-size:15px}
th,td{padding:10px 8px;border-bottom:1px solid var(--line)}
thead th{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.035em}
tbody th{line-height:1.25;font-weight:550}
#answers td,#answers th:not(:first-child){text-align:center}
#answers th:first-child{width:24%;padding-left:0}
#answers thead th{padding-top:0}
#answers thead span{display:block;font:500 13px/1.4 system-ui;color:var(--ink);
 letter-spacing:0;text-transform:none;margin-top:3px}
#answers td{text-transform:capitalize;white-space:nowrap;overflow-wrap:normal}
#answers td:last-child{font-weight:700}
#answers td.changed{background:#fff3df;color:var(--rust)}
#summary{font-size:14px;margin-top:14px}
#summary strong{color:var(--ink)}
.blocked{display:grid;grid-template-columns:1fr 1fr;gap:30px}
.blocked p{margin-top:4px;font-size:15px}
.comparison{margin:24px 0 20px}
.comparison p{font-size:15px;margin:8px 0 12px}
.comparison th:first-child{width:38%}
.comparison td:nth-last-child(-n+2),.comparison thead th:nth-last-child(-n+2){text-align:right}
.comparison tbody tr:last-child{background:#e4f2ea}
footer{margin:0 0 25px;font-size:14px}
@media(max-width:1020px){
 .filters{grid-template-columns:260px 1fr 31%;gap:16px}
 .split{grid-template-columns:268px 1fr}
 .queue,.review{padding:17px 14px}
 .choice>span{padding:8px 9px;font-size:15px}
 #answers{font-size:14px}
 #answers th,#answers td{padding:8px 3px}
 #answers th:first-child{width:19%}
}
@media(max-width:905px){
 .filters{grid-template-columns:1fr 1fr}
 .filters>label:last-child{grid-column:1/-1}
 .state{align-items:flex-start;flex-direction:column;gap:10px}
 .split{grid-template-columns:1fr}
 .queue{border-right:none;border-bottom:1px solid var(--line)}
 .queue,.review{padding:16px 22px}
 #notes{grid-template-columns:1fr 1fr;margin-top:8px}
 #why{min-height:0}
}
@media(max-width:640px){
 body{padding:0 12px}
 header{padding:13px 0}
 .brand{font-size:18px}
 .tag,.small{font-size:11px}
 h1{margin:17px 0 9px}
 .intro{margin-bottom:16px}
 .queue,.review,.state,.blocked,.filters{padding:15px}
 .filters{grid-template-columns:1fr;gap:11px}
 .filters .small{margin-bottom:4px}
 .state p,.blocked p,#why,.comparison p{font-size:14px}
 .blocked{grid-template-columns:1fr;gap:16px}
 h2{font-size:20px}
 .line{gap:5px}
 .choice>span{align-items:start;flex-direction:column;gap:4px;padding:7px 9px}
 .badge{font-size:12px;padding:2px 6px}
 th,td{padding:9px 5px}
 .comparison th:first-child{width:35%}
 .comparison table{font-size:14px}
 .comparison thead th{font-size:11px}
 .comparison td,.comparison th{padding:9px 3px}
}
@media(max-width:445px){
 .tag{font-size:9px;letter-spacing:.03em}
 .brand{font-size:17px}
 .choice>span{font-size:14px;padding:8px}
 .comparison table{font-size:13px}
 .comparison thead th{font-size:10px}
}
@media(max-width:640px){
 #answers,#answers tbody,#answers thead{display:block}
 #answers tr{display:grid;grid-template-columns:1fr 1fr}
 #answers tbody th:first-child{grid-column:1/-1;width:auto;border:0;padding:12px 0 4px}
 #answers thead{position:absolute;width:1px;height:1px;padding:0;overflow:hidden;clip-path:inset(50%)}
 #answers tr td{font-size:14px;display:flex;gap:6px;justify-content:space-between;
  grid-column:1/-1;padding:6px 4px}
 #answers tr td:before{content:attr(data-step);font-weight:500;color:var(--muted);text-transform:none}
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
<h1>What changed <em>while you were away?</em></h1>
<p class="intro">You reviewed four notes at step 1. Reconnect after several decisions and try sending them together.</p>
<noscript>Enable JavaScript to explore these local examples.</noscript>
<section class="panel" aria-label="Return to a release review">
 <div class="filters">
  <label><span class="small">Build history</span>
   <span class="picker"><select id="history"></select></span>
  </label>
  <fieldset><legend class="small">Return at</legend>
   <div class="switch">
    <label><input type="radio" name="end" value="4" checked><span>Step 4</span></label>
    <label><input type="radio" name="end" value="5"><span>Step 5</span></label>
   </div>
  </fieldset>
  <label><span class="small">Delivery</span>
   <span class="picker">
    <select id="mode">
     <option value="complete">Complete delivery</option>
     <option value="omission">Omit step 2</option>
     <option value="reorder">Swap steps 2 and 3</option>
     <option value="withdraw">Withdraw access</option>
     <option value="retry">Send again</option>
    </select>
   </span>
  </label>
 </div>
 <div class="state" id="status" aria-live="polite" aria-atomic="true">
  <ol class="route" id="route" aria-label="Starting step and offered sequence"></ol>
  <div><h2 id="result"></h2><p id="reason"></p></div>
 </div>
 <div class="split" id="details">
  <fieldset class="queue" aria-label="Select a note to inspect">
   <h2 id="count"></h2>
   <div id="notes"></div>
  </fieldset>
  <section class="review" aria-live="polite" aria-atomic="true">
   <div class="line"><h2 id="title"></h2><span class="small" id="updates"></span></div>
   <p id="why"></p>
   <table id="answers" aria-labelledby="title"><thead></thead><tbody></tbody></table>
   <p id="summary"></p>
  </section>
 </div>
 <div class="blocked" id="blocked" hidden>
  <div><h3>Nothing was saved from this delivery</h3>
   <p>The ledger stayed at step 1. The receiver returned no notes. A rejected batch cannot leave a partially updated queue.</p>
  </div>
  <div><h3>How to recover</h3><p id="remedy"></p></div>
 </div>
</section>
<section class="comparison" aria-labelledby="comparison">
 <div class="line"><h2 id="comparison">Which reviews would we miss?</h2><span class="small">Complete deliveries only</span></div>
 <p id="coverage"></p>
 <table aria-labelledby="comparison">
  <thead><tr><th scope="col">Method</th><th scope="col" class="single">This note</th><th scope="col">Found</th><th scope="col">Missed</th></tr></thead>
  <tbody id="methods"></tbody>
 </table>
</section>
<footer><p>These are synthetic examples. Each delivery choice starts a separate trial. The host supplies the ordered history and checks current access. The receiver saves the changes together. If access changes after saving, it can still withhold the reply.</p></footer>
</main>
<script type="application/json" id="demo">__DEMO__</script>
<script>
'use strict';
const byId = id => document.getElementById(id);
const {study,notes} = JSON.parse(byId('demo').textContent);
const selected = name => document.querySelector('input[name="'+name+'"]:checked').value;
function make(tag,text,css) {
 const el = document.createElement(tag);
 el.textContent = text;
 if (css) el.className = css;
 return el;
}
const names = {review:'Review request',release:'Release summary',citation:'Evidence note',recovery:'Rerun plan'};
const histories = {
 steady:'Passing rerun',recovered:'Recovered failure',workflow:'Workflow completed',
 skipped:'Skipped attempt',unresolved:'Check in progress',failed:'Failed check',
 restored:'Connection restored',outage:'No current signal',partial:'Missing job',gapfailure:'Failure after gap'
};
const questions = {
 'review.required':'Review required', 'release.approved':'Release approval',
 'citation.reusable':'Citation reuse', 'rerun.required':'Rerun required'
};
const stages = ['Reviewed','Job history','Rule v2','Rule v3','Rule v1'];
const methods = {
 endpoint:'Compare first and last',replay:'Trusted replay',
 sequential:'Apply one at a time',catchup:'Verify and save together'
};
const historySelect = byId('history');
for (const key of new Set(study.rows.map(r=>r.key))) {
 const [block,id] = key.split('-');
 const name = id.replace(/\d+$/,'');
 const suffix = id.slice(name.length);
 historySelect.add(new Option(histories[name]+(suffix?' '+suffix:'')+' · Set '+block.slice(1),key));
}
historySelect.value = 'b1-recovered1';
for (const {id} of notes) {
 const radio = make('input','');
 radio.type = 'radio';
 radio.name = 'note';
 radio.value = id;
 radio.checked = id==='recovery';
 const caption = make('span',names[id]);
 const badge = make('span','','badge');
 badge.id = 'badge-'+id;
 caption.append(badge);
 const label = make('label','','choice');
 label.append(radio,caption);
 byId('notes').append(label);
}
function delivery(row,mode) {
 const outcome = mode==='complete'?'advanced':row.controls[mode];
 const failed = outcome==='deny'||outcome==='rejected';
 const sequence = row.steps.map(s=>s.epoch);
 if (mode==='omission') sequence.splice(1,1);
 if (mode==='reorder') sequence.splice(1,2,3,2);
 byId('route').replaceChildren(...sequence.map(n=>{
  const item = make('li','');
  item.append(make('b',n));
  return item;
 }));
 const messages = {
  complete:['Saved through step '+row.epoch,'The receiver checked all '+(row.epoch-1)+' decisions before saving any changes. Try omitting step 2.'],
  retry:['Already saved through step '+row.epoch,'The first delivery succeeded. The receiver recognized the retry and kept the same queue.'],
  omission:['Missing decision · Still at step 1','Step 3 depends on the missing decision from step 2.',
   'Recover the missing decision and send the whole sequence again. Choose Complete delivery to see the result.'],
  reorder:['Wrong order · Still at step 1','Step 3 arrived ahead of step 2. Each decision must follow its predecessor.',
   'Put the decisions back in their original order and choose Complete delivery.'],
  withdraw:['Access denied · Still at step 1','The host withdrew permission as the receiver loaded the first policy. Old decisions cannot grant access.',
   'Only a fresh grant can allow a retry. Choose Complete delivery to simulate restored permission.']
 };
 const [title,reason,remedy] = messages[mode];
 byId('status').classList.toggle('error',failed);
 byId('result').textContent = title;
 byId('reason').textContent = reason;
 byId('remedy').textContent = remedy||'';
 byId('blocked').hidden = !failed;
 byId('details').hidden = failed;
 return !failed;
}
function showNote(row,note) {
 const entry = row.pending.find(p=>p.id===note.id);
 byId('count').textContent = row.pending.length+' of '+notes.length+(row.pending.length===1?' needs review':' need review');
 for (const {id} of notes) {
  const pending = row.catchup.includes(id);
  const badge = byId('badge-'+id);
  badge.textContent = pending?'Pending':'Clear';
  badge.className = pending?'badge pending':'badge';
 }
 byId('title').textContent = names[note.id];
 byId('updates').textContent = entry?entry.updates+(entry.updates===1?' update':' updates'):'Unchanged';
 let reason = 'All answers on this note held steady. No review is waiting.';
 if (entry) {
  reason = 'The first change came at step '+entry.first_epoch+'. A reviewer still needs to acknowledge this note.';
  if (!row.endpoint.includes(note.id)) {
   reason = entry.changes.some(c=>c.observed.includes('conflict'))
    ? 'A failure followed by a pass created a conflict. At step 4 the rule considered only the latest attempt, so the answer returned to its starting value.'
    : 'The answers changed and then returned to their original values. Checking only the first and last steps would miss this note.';
  }
 }
 byId('why').textContent = reason;
 const table = byId('answers');
 const header = make('tr','');
 header.append(make('th','Question'));
 for (const step of row.steps) {
  const cell = make('th','Step '+step.epoch);
  cell.scope = 'col';
  cell.append(make('span',stages[step.epoch-1]));
  header.append(cell);
 }
 table.querySelector('thead').replaceChildren(header);
 table.querySelector('tbody').replaceChildren(...note.goals.map(goal=>{
  const tr = make('tr','');
  tr.dataset.goal = goal;
  const caption = make('th',questions[goal]);
  caption.scope = 'row';
  tr.append(caption);
  for (const step of row.steps) {
   const value = step.answers[goal];
   const cell = make('td',value,value===row.steps[0].answers[goal]?'':'changed');
   cell.dataset.step = 'Step '+step.epoch+' · '+stages[step.epoch-1];
   tr.append(cell);
  }
  return tr;
 }));
 const size = row.sizes.catchup;
 byId('summary').replaceChildren(make('strong',size.stamp+' bytes of receipts'),
  ' for '+(row.epoch-1)+' decisions. The host also needs the build history, approved rules and current permission.');
}
function compare(row,note,visible) {
 document.querySelector('th.single').hidden = !visible;
 byId('methods').replaceChildren(...Object.entries(methods).map(([key,title])=>{
  const tr = make('tr','');
  tr.dataset.method = key;
  const label = make('th',title);
  label.scope = 'row';
  tr.append(label);
  if (visible) {
   const status = row[key].includes(note.id)?'Pending':row.expected.includes(note.id)?'Missed':'Clear';
   const cell = make('td','');
   cell.append(make('span',status,'badge '+status.toLowerCase()));
   tr.append(cell);
  }
  const result = study.methods[key];
  tr.append(make('td',result.pending-result.unnecessary),make('td',result.missed));
  return tr;
 }));
}
function refresh() {
 const row = study.rows.find(r=>r.key===historySelect.value&&r.epoch===Number(selected('end')));
 const note = notes.find(n=>n.id===selected('note'));
 const visible = delivery(row,byId('mode').value);
 if (visible) showNote(row,note);
 compare(row,note,visible);
}
byId('coverage').textContent = 'Across '+study.histories+' histories, '+study.required+' of '+study.notes+
 ' note checks needed review. Each history was tested twice, returning at steps 4 and 5. Applying one decision at a time can save part of a sequence before a later check fails.';
document.querySelector('main').addEventListener('change',refresh);
refresh();
</script>
</body>
</html>"""


def main():
    print(render())


if __name__ == "__main__":
    main()
