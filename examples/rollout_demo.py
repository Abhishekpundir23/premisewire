"""Replay saved release notes through an approved policy change, entirely offline."""

from experiments.rollout import study
from experiments.rollout.scenarios import NOTES
from premisewire import canonical
from premisewire.pilot_report import _integrity


def render() -> str:
    """Show only the labelled examples returned by the local simulation."""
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
<title>Which notes need a second look? · PremiseWire</title>
<style>
:root{
 color-scheme:light;--ink:#102f3b;--muted:#4d6469;--paper:#f5f7f3;--line:#d4dfda;
 --teal:#006453;--mint:#daf5e9;--rust:#923808;--cream:#fff0db;--gold:#ee8844;
 --mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace;
}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{max-width:1168px;margin:auto;padding:0 26px;color:var(--ink);background:var(--paper);
 font:16px/1.45 system-ui,-apple-system,sans-serif;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
h1,h2,p,fieldset{margin:0;padding:0}
p{color:var(--muted);text-wrap:pretty}
header,.line,.brand,.tag,.result,.option,.receipt,.segmented{display:flex;align-items:center;gap:10px}
header,.line{justify-content:space-between;flex-wrap:wrap}
header{padding:17px 0;border-bottom:1px solid var(--line)}
.brand{font-size:21px;font-weight:760;letter-spacing:-.045em;gap:7px}
.tag,.eyebrow,.case{font:650 12px/1.45 var(--mono);letter-spacing:.075em;text-transform:uppercase}
.tag{color:var(--teal)}
.tag:before{content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
.eyebrow,.case{color:var(--muted)}
h1{font:normal clamp(36px,5.25vw,68px)/1.08 Georgia,serif;letter-spacing:-.056em;
 margin:24px 0 8px;text-wrap:balance}
h1 em{color:var(--teal)}
.intro{font-size:clamp(16px,1.45vw,19px);margin-bottom:23px}
h2{font-size:22px;line-height:1.22;letter-spacing:-.035em}
.board{border:1px solid var(--line);border-radius:18px;background:white}
.filters{margin:-1px;border-radius:18px 18px 0 0;background:var(--ink);color:white;
 display:grid;grid-template-columns:1fr 1.2fr 1.5fr;gap:22px;align-items:center;padding:23px 26px}
.filters label{display:grid;gap:7px;min-width:0}
.filters .eyebrow{color:#a6d8cc}
.filters p{color:#f1f7f4;line-height:1.47;font-size:15px}
select{appearance:none;width:100%;min-width:0;font:620 16px/1.4 system-ui;color:white;
 background:#254653;border:1px solid #62828a;border-radius:8px;padding:11px 34px 11px 13px;cursor:pointer}
.select{position:relative;min-width:0}
.select:after{position:absolute;right:16px;top:18px;content:"";width:7px;height:7px;
 border:solid #d6fcf3;border-width:0 2px 2px 0;transform:rotate(45deg);pointer-events:none}
select:hover{border-color:#acf2de}
option{color:white;background:var(--ink)}
.result{justify-content:space-between;padding:18px 26px;border-bottom:1px solid var(--line);flex-wrap:wrap;gap:16px}
#counts{font-size:clamp(20px,2.1vw,25px);font-weight:670;letter-spacing:-.035em;line-height:1.2}
#counts .pending{color:var(--rust)}
#counts .done{color:var(--teal)}
#counts .divider{color:#91a7a5;margin:0 10px}
fieldset{border:none;min-width:0}
label{cursor:pointer}
.segmented{background:#edf2ef;padding:4px;border-radius:10px;gap:0}
.segmented label,.option{position:relative}
input{position:absolute;width:1px;height:1px;opacity:0}
.segmented span{display:block;text-align:center;padding:9px 14px;color:#41565e;font-size:14px;font-weight:640;border-radius:7px}
.segmented :checked+span{background:white;color:var(--ink);box-shadow:0 1px 4px #0c3c342f}
.segmented label:hover span{text-decoration:underline;text-underline-offset:4px}
select:focus-visible,input:focus-visible+span{outline:3px solid #de7025;outline-offset:3px}
.split{display:grid;grid-template-columns:36% 1fr;min-height:310px}
.queue{padding:23px 22px;border-right:1px solid var(--line);min-width:0}
.queue .eyebrow{padding-bottom:11px}
.option{display:block}
.option+.option{margin-top:6px}
.option>span{display:flex;align-items:center;justify-content:space-between;gap:8px;
 border:1px solid transparent;border-radius:10px;min-height:52px;padding:11px 13px;font-weight:610;letter-spacing:-.018em}
.option input:checked+span{background:#eef6f3;border-color:var(--teal);box-shadow:inset 3px 0 var(--teal)}
.option:hover>span{border-color:#92b5ae}
.badge{font-size:13px;line-height:1.4;font-weight:640;padding:3px 9px;letter-spacing:0;border-radius:6px}
.badge.renew{color:var(--teal);background:var(--mint)}
.badge.reopen{color:var(--rust);background:var(--cream)}
.inspect{padding:24px 26px;min-width:0}
.inspect .line{align-items:baseline;gap:5px 14px}
#explanation{font-size:15px;margin-top:6px}
table{margin:17px 0 14px;width:100%;border-collapse:collapse;text-align:left;font-size:15px}
th,td{padding:9px 12px;border-bottom:1px solid var(--line)}
thead th{font-size:12px;letter-spacing:.065em;text-transform:uppercase;color:var(--muted);padding-top:3px}
thead th:first-child{width:54%}
tbody th{font-weight:550;line-height:1.3}
td{text-transform:capitalize}
tr.changed{background:#fff5e6}
tr.changed td:last-child{color:var(--rust);font-weight:720}
tr.changed th{box-shadow:inset 3px 0 var(--gold)}
.receipt{font-size:14px;color:var(--muted)}
.receipt svg{flex:none}
#restricted{padding:35px 26px;max-width:68ch}
#restricted p{margin-top:8px}
.study{padding:26px 0}
.study p{font-size:15px;margin-top:7px}
.study h2{font-size:21px}
.compare{margin:17px 0 16px;display:grid;gap:10px}
.compare>div{display:grid;grid-template-columns:140px minmax(60px,1fr) 150px;align-items:center;gap:15px;font-size:14px}
.compare span{font-weight:610}
.compare b{text-align:right}
.track{height:15px;background:#cde7de;border-radius:4px;overflow:hidden}
.track path{fill:#b34f17}
footer{padding:17px 0 24px;border-top:1px solid var(--line);font-size:14px}
@media(max-width:1000px){
 .filters{grid-template-columns:1fr 1.2fr;gap:13px 20px}
 .filters p{grid-column:1/-1}
 .split{grid-template-columns:38% 1fr}
 .queue,.inspect{padding:20px 16px}
 th,td{padding:8px}
 thead th:first-child{width:48%}
 .option>span{padding:10px}
}
@media(max-width:790px){
 body{padding:0 18px}
 .split{display:block}
 .queue{border-right:none;border-bottom:1px solid var(--line);padding:18px 20px}
 #choices{display:grid;grid-template-columns:1fr 1fr;gap:5px}
 .option+.option{margin-top:0}
 .option>span{height:100%;background:#f8faf8}
 .inspect,.filters,.result{padding:19px 20px}
 .result{gap:12px}
 .filters{gap:12px}
}
@media(max-width:620px){
 body{padding:0 14px}
 header{padding:14px 0}
 .brand{font-size:19px}
 .brand svg{width:24px;height:24px}
 .tag{font-size:10px;gap:6px}
 h1{font-size:clamp(38px,9vw,48px);margin:18px 0 9px}
 .intro{margin-bottom:17px}
 .filters{grid-template-columns:1fr;gap:14px}
 .filters,.result,.queue,.inspect,#restricted{padding:17px 15px}
 .filters label{gap:5px}
 .filters p,#explanation,.study p{font-size:14px}
 .segmented{width:100%}
 .segmented label{flex:1}
 .segmented span{padding:9px 3px;font-size:13px}
 .option>span{flex-direction:column;gap:5px;align-items:start;justify-content:start;padding:8px 10px;font-size:15px}
 .badge{font-size:12px;padding:2px 7px}
 .inspect .line{align-items:center}
 .case{font-size:11px}
 table{font-size:14px}
 th,td{padding:9px 6px}
 thead th{font-size:11px}
 .compare>div{grid-template-columns:1fr auto;gap:6px}
 .track{grid-row:2;grid-column:1/-1;height:11px}
}
@media(max-width:395px){
 .tag{font-size:9px;letter-spacing:.03em}
 .brand{font-size:17px}
 .inspect{padding:16px 11px}
 .option>span{font-size:14px}
 table{font-size:13px}
 th,td{padding:9px 4px}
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
<h1>Which notes need <em>a second look?</em></h1>
<p class="intro">A release team updates its rules. See which saved notes need a reviewer and which can get a fresh receipt.</p>
<noscript>Enable JavaScript to explore the local examples.</noscript>
<section class="board" aria-label="Replay a policy update">
 <div class="filters">
  <label><span class="eyebrow">What changed</span>
   <span class="select"><select id="scenario">
    <option value="rule">New review rule</option>
    <option value="evidence">New rule and evidence</option>
    <option value="source">Whitespace edit only</option>
    <option value="partial">Insufficient access</option>
    <option value="withdraw">Access withdrawn</option>
    <option value="interrupt">Interrupted update</option>
   </select></span>
  </label>
  <label><span class="eyebrow">Build history</span>
   <span class="select"><select id="history"></select></span>
  </label>
  <p id="reason"></p>
 </div>
 <div class="result">
  <h2 id="counts" aria-live="polite" aria-atomic="true"></h2>
  <fieldset class="segmented" aria-label="Which notes should go back to a reviewer?">
   <label><input type="radio" name="method" value="indexed" checked><span>Changed only</span></label>
   <label><input type="radio" name="method" value="all"><span>Reopen all</span></label>
  </fieldset>
 </div>
 <div class="split" id="review">
  <fieldset class="queue" aria-labelledby="note-label">
   <p class="eyebrow" id="note-label">Select a saved note</p>
   <div id="choices"></div>
  </fieldset>
  <div class="inspect" aria-live="polite" aria-atomic="true">
   <div class="line"><h2 id="title"></h2><span class="case" id="difference"></span></div>
   <p id="explanation"></p>
   <table aria-labelledby="title">
    <thead><tr><th scope="col">Question</th><th scope="col">Before</th><th scope="col">After</th></tr></thead>
    <tbody id="answers"></tbody>
   </table>
   <div class="receipt">
    <svg viewBox="0 0 24 24" width="23" height="23" aria-hidden="true" fill="none"
         stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">
     <path d="M5 21V3h14v18l-3.5-2-3.5 2-3.5-2z"/><path d="M9 8h6M9 12h4"/>
    </svg>
    <span id="receipt"></span>
   </div>
  </div>
 </div>
 <div id="restricted" hidden role="status">
  <h2>Review withheld</h2>
  <p>No answers or receipts can be shown. Both approaches require current permission to read the result and its evidence.</p>
 </div>
</section>
<section class="study" aria-labelledby="totals">
 <div class="line"><h2 id="totals">Across the full simulation</h2><span class="eyebrow" id="coverage"></span></div>
 <p id="outcomes"></p>
 <div class="compare"></div>
 <p id="comparison"></p>
</section>
<footer>
 <p>Each receipt refers to one policy and its evidence. Earlier receipts stay invalid even if the answers match.
    The host must check access again before using a result. No example authorizes a release.</p>
</footer>
</main>
<script type="application/json" id="demo">__DEMO__</script>
<script>
'use strict';
const {study, notes} = JSON.parse(document.getElementById('demo').textContent);
const byId = id => document.getElementById(id);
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
const reasons = {
 rule:'The new rule calls for review if a rerun replaces the cited jobs, even when all checks passed.',
 evidence:'The saved notes describe the opening pass. A new rule and the latest evidence can both change the answers.',
 source:'The policy file gained a blank line. Its answers stayed the same, but the file now has a different fingerprint.',
 partial:'The reviewer lacks permission to read the decision and evidence together.',
 withdraw:'The reviewer lost access during processing or just before the results were about to be shown.',
 interrupt:'The first attempt stopped before it could publish anything. A retry checked access and evidence again.'
};
const histories = {
 steady:'Passing rerun',recovered:'Recovered failure',workflow:'Workflow completed',
 skipped:'Skipped attempt',unresolved:'Check in progress',failed:'Failed check',
 restored:'Connection restored',outage:'No current signal',partial:'Missing job',gapfailure:'Failure after gap'
};
const scenario = byId('scenario'), historySelect = byId('history');
const selected = name => document.querySelector('input[name="'+name+'"]:checked').value;
let rows = [];
function chooseHistory() {
 const previous = historySelect.value;
 rows = study.rows.filter(row => row.scenario === scenario.value);
 historySelect.replaceChildren();
 for (const row of rows) {
  const [block, example] = row.key.split('-');
  const key = example.replace(/\d+$/, '');
  const number = example.slice(key.length);
  const label = histories[key] + (number ? ' '+number : '') + ' · Set '+block.slice(1);
  historySelect.add(new Option(label, block+'-'+example));
 }
 if ([...historySelect.options].some(item => item.value === previous)) historySelect.value = previous;
 else historySelect.value = 'b1-steady1';
 byId('reason').textContent = reasons[scenario.value];
 refresh();
}
function why(change) {
 if (change.after === 'unknown') return 'The available evidence can no longer settle this question.';
 if (change.after === 'conflict') return 'The latest checks passed, but an earlier failure still counts against the release.';
 if (change.goal === 'review.required') return 'The cited jobs no longer match. The new rule calls for another review.';
 if (change.goal === 'citation.reusable') return 'The jobs behind the original citation have been replaced.';
 return 'The latest checks failed. The opening pass no longer describes this build.';
}
function inspect(row, all) {
 const definition = notes.find(item => item.id === selected('note'));
 const note = row.notes.find(item => item.id === definition.id);
 const n = note.changes.length;
 byId('title').textContent = labels[note.id];
 byId('difference').textContent = n+' of '+definition.goals.length+' changed';
 if (n) {
  byId('explanation').textContent = why(note.changes[0]);
 } else {
  byId('explanation').textContent = all
   ? 'The answers match. Reopening every note sends this one back anyway.'
   : 'Every answer in this note still holds under the current rule and evidence.';
 }
 byId('receipt').textContent = n || all
  ? 'Earlier receipt invalid. No automatic replacement.'
  : 'Fresh receipt issued for this note. The earlier receipt stays invalid.';
 byId('answers').replaceChildren(...definition.goals.map(goal => {
  const cell = make('th',questions[goal]);
  cell.scope = 'row';
  const tr = document.createElement('tr');
  tr.dataset.goal = goal;
  if (note.changes.some(c => c.goal === goal)) tr.className = 'changed';
  tr.append(cell,make('td',row.before[goal]),make('td',row.after[goal]));
  return tr;
 }));
}
function refresh() {
 const row = rows[historySelect.selectedIndex];
 const denied = row.outcome === 'deny';
 const all = selected('method') === 'all';
 const counts = byId('counts');
 byId('review').hidden = denied;
 byId('restricted').hidden = !denied;
 if (denied) {
  counts.textContent = notes.length+' withheld';
  for (const id of ['answers','difference','title','explanation','receipt']) byId(id).replaceChildren();
  for (const badge of document.querySelectorAll('#choices .badge')) {
   badge.className = 'badge';
   badge.textContent = '';
  }
  return;
 }
 const reopened = row.notes.filter(note => all || note.action === 'reopen').length;
 counts.replaceChildren(make('span',reopened+' to review','pending'),make('span','/','divider'),
  make('span',(notes.length-reopened)+' renewed','done'));
 for (const note of row.notes) {
  const action = all?'reopen':note.action;
  const badge = byId('badge-'+note.id);
  badge.textContent = action === 'reopen'?'Reopen':'Renewed';
  badge.className = 'badge '+action;
 }
 inspect(row, all);
}
for (const note of notes) {
 const option = make('label','','option');
 const radio = document.createElement('input');
 radio.type = 'radio';
 radio.name = 'note';
 radio.value = note.id;
 radio.checked = note.id === 'release';
 const text = make('span',labels[note.id]);
 const badge = make('span','','badge');
 badge.id = 'badge-'+note.id;
 text.append(badge);
 option.append(radio,text);
 byId('choices').append(option);
}
function totals() {
 const {all,indexed} = study.methods;
 byId('coverage').textContent = study.histories+' histories · '+study.trials+' trials';
 byId('outcomes').textContent = 'Of '+study.notes+' note checks, '+indexed.withheld+' were withheld. '+
  'The bars compare how many of the remaining '+(study.notes-indexed.withheld)+' went back to a reviewer.';
 for (const [name, method] of [['Changed only', indexed],['Reopen all', all]]) {
  const line = document.createElement('div');
  const track = document.createElementNS(document.querySelector('svg').namespaceURI,'svg');
  track.classList.add('track');
  track.setAttribute('width','100%');
  track.setAttribute('viewBox','0 0 '+(study.notes-method.withheld)+' 1');
  track.setAttribute('preserveAspectRatio','none');
  track.setAttribute('aria-hidden','true');
  const fill = document.createElementNS(track.namespaceURI,'path');
  fill.setAttribute('d','M0 0h'+method.reopen+'v1H0Z');
  track.append(fill);
  line.append(make('span',name),track,make('b',method.reopen+' to review'));
  document.querySelector('.compare').append(line);
 }
 const shortcut = study.policy_only;
 byId('comparison').textContent = 'The full comparison, the change index and a direct application check all flagged '+
  indexed.reopen+' notes. When the evidence also changed, checking both rules against only the latest jobs missed '+
  shortcut.missed+' of '+shortcut.required+' required reviews. Actual reviewer time is unknown.';
}
scenario.addEventListener('change',chooseHistory);
historySelect.addEventListener('change',refresh);
for (const option of document.querySelectorAll('input')) option.addEventListener('change',refresh);
chooseHistory();
totals();
</script>
</body>
</html>"""


def main():
    print(render())


if __name__ == "__main__":
    main()
