"""Show how Python and Node handled the same release review, entirely offline."""

from experiments.recipients import benchmark
from premisewire import canonical
from premisewire.pilot_report import _integrity

# Events are scripted by the study. Read decisions, the last observed phase
# and the presence of a receipt all come from the individual recipient trials.
_SCENARIOS = [
    (
        "during_read",
        "Revoked during read",
        "The build agent approves Mira’s first read, then revokes access. "
        "The withdrawal arrives ahead of the approval.",
    ),
    (
        "late",
        "Late withdrawal",
        "The same approval is in flight when access changes. This time the withdrawal "
        "arrives just after the first read returns. It cannot recall those fields.",
    ),
    (
        "wrong_task",
        "Wrong task",
        "The withdrawal reaches another task. The build agent rejects its reply and "
        "retries with the right task after the first read.",
    ),
    (
        "before_arrival",
        "Revoked en route",
        "A withdrawal gets to the release desk before the offer. "
        "The desk keeps a record so it can recognize the offer later.",
    ),
    (
        "during_accept",
        "Revoked on arrival",
        "The desk asks to accept the offer. The build agent confirms, then revokes access. "
        "The withdrawal beats the confirmation to the desk.",
    ),
    (
        "lost_ack",
        "Lost withdrawal reply",
        "The withdrawal gets through, but its reply goes missing. "
        "After the desk restarts, the build agent retries and receives the same reply.",
    ),
    (
        "lost_arrival",
        "Lost arrival receipt",
        "The sender resends the same offer in the other format after the desk restarts. "
        "The desk recovers the original receipt and checks each read separately.",
    ),
    (
        "replay",
        "Reused confirmation",
        "The first read gets a copy of the earlier arrival confirmation. "
        "The second read gets its own fresh reply.",
    ),
    (
        "offline",
        "Missing confirmation",
        "The first read gets no answer from the build agent. "
        "The agent responds to the second read.",
    ),
    (
        "producer_update",
        "Sender update",
        "The build agent publishes a new revision before the first read. "
        "Its withdrawal reaches the desk between reads.",
    ),
    (
        "recipient_update",
        "Desk update",
        "The release desk gets a new revision while waiting for the first read. "
        "It rechecks its own evidence when the reply arrives.",
    ),
    (
        "control",
        "No change",
        "The evidence and Mira’s permission stay the same. "
        "The build agent answers each request with a fresh confirmation.",
    ),
]


def render(data: dict) -> str:
    """Render a complete study without running any experiments in the browser."""
    details = data.get("details", {})
    methods = data.get("methods", {})

    def complete(panel):
        return set(panel) == {"json", "a2a"} and all(
            set(rows) == {"python", "node"} for rows in panel.values()
        )

    if (
        data.get("cases") != len(_SCENARIOS)
        or set(details) != {key for key, *_ in _SCENARIOS}
        or not complete(methods)
        or not all(complete(panel) for panel in details.values())
    ):
        raise ValueError("expected the full recipient study with details=True")

    report = dict(
        scenarios=[list(item) for item in _SCENARIOS],
        methods=methods,
        details=details,
    )
    page = _HTML
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__STUDY__", canonical(report).replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Can Mira still open the report? · PremiseWire</title>
<style>
*{box-sizing:border-box}
:root{--ink:#142f37;--muted:#496269;--line:#cfdddb;--sea:#00685d;--dark:#123e43;--warn:#a3340b}
body{margin:0 auto;width:min(1040px,100% - 56px);background:#f6f8f6;color:var(--ink);font:16px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
h1,h2,h3,p,ol{margin:0}
header,.brand,.controls,.nav,.formats,.entry,.foot,footer,.links{display:flex;align-items:center}
header,.controls,.entry,.foot,footer{justify-content:space-between;gap:10px}
header,footer{padding:18px 0;flex-wrap:wrap}
header{border-bottom:1px solid var(--line)}
.brand{font-size:21px;font-weight:720;letter-spacing:-.65px;gap:9px}
.brand svg{color:var(--sea)}
.label,.step{font:600 12px/1.4 ui-monospace,Menlo,monospace;letter-spacing:.055em;text-transform:uppercase}
.label,p,footer,th{color:var(--muted)}
h1{font:400 clamp(38px,5.2vw,60px)/1.08 Georgia,serif;letter-spacing:-.048em;margin:25px 0 10px;text-wrap:balance}
.lead{max-width:83ch;font-size:18px;line-height:1.45;margin-bottom:22px}
.board,.table{background:white;border:1px solid #c6d7d5;border-radius:16px;overflow:clip}
.controls{background:var(--dark);padding:14px 22px;flex-wrap:wrap;color:white}
.controls label{color:#d3eeea}
.nav{gap:6px;min-width:0;flex:1;max-width:455px}
button,select{background:white;color:inherit;border-radius:8px;font:inherit;font-weight:600;border:0;cursor:pointer;min-height:42px}
button{padding:5px 13px}
.nav button{background:#23545a;min-width:42px;font-size:21px;border:1px solid #679394;padding:0}
.nav button:hover,.formats button[aria-pressed=false]:hover{background:#35696d}
select{flex:1;min-width:0;padding:7px 11px;color:var(--ink)}
.formats{border-radius:10px;background:#0c3036;padding:3px}
.formats button{font-size:15px;min-height:37px;background:transparent}
.formats button[aria-pressed=true]{background:#b9f3da;color:#12423c}
:focus-visible{outline:3px solid #e6951f;outline-offset:2px}
#story{padding:16px 23px;color:var(--ink);background:#e8f3ef;border-bottom:1px solid var(--line);font-size:17px}
ol{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));padding:22px 0;list-style:none}
li{padding:0 23px}
li+li{border-left:1px solid var(--line)}
h3{display:flex;align-items:center;gap:10px;font-size:21px;letter-spacing:-.035em;margin-bottom:12px}
.step{display:grid;place-items:center;width:28px;height:28px;border-radius:50%;color:white;background:var(--sea)}
.entry{margin-top:6px;font-size:15px;font-weight:620}
.status{min-width:115px;text-align:center;padding:5px 8px;font-size:14px;border-radius:7px}
.accepted,.current{color:#005b46;background:#d7f4e7}
.held{color:#415171;background:#eaf0f8}
.stale{background:#ffe4d2;color:var(--warn)}
li .label{display:block;font-size:11px;margin:16px 0 4px}
li p{font-size:15px}
.warning p,.warning .label{color:var(--warn)}
.warning .step{background:var(--warn)}
.foot{margin:0 23px;flex-wrap:wrap;padding:14px 0;border-top:1px solid var(--line);font-size:15px}
.foot strong{font-weight:650}
details{border-top:1px solid var(--line);padding:0 23px;background:#fbfcfb}
summary{font-weight:620;color:var(--sea);cursor:pointer;padding:13px 0}
details p{margin:10px 0 15px;font-size:14px}
h2{letter-spacing:-.035em;line-height:1.2;font-size:26px;margin:30px 0 7px}
.links{gap:8px;flex-wrap:wrap;margin:12px 0 17px}
.links button{border:1px solid #e9bfa7;color:var(--warn);font-size:15px}
.links button:hover{background:#ffede2}
table{border-collapse:collapse;width:100%;font-size:15px;font-variant-numeric:tabular-nums}
th,td{padding:11px 14px;text-align:right}
th:first-child,td:first-child{text-align:left}
th{font-weight:580}
tbody th{color:var(--ink)}
tr+tr,tbody{border-top:1px solid var(--line)}
thead{background:#eff4f2}
footer{font-size:14px;margin-bottom:22px}
noscript{display:block;background:white;padding:20px}
@media(max-width:850px){
 .controls{display:grid;grid-template-columns:1fr auto}
 .nav{grid-column:1/-1;grid-row:2;max-width:none}
 .formats button{font-size:14px}
 li{padding:0 15px}
 .status{min-width:105px}
 th,td{padding:10px 7px}
}
@media(max-width:720px){
 body{width:calc(100% - 28px)}
 header{padding:13px 0}
 .brand{font-size:19px}
 header .label{font-size:10px}
 h1{margin-top:19px}
 .lead,#story{font-size:16px}
 .lead{margin-bottom:16px}
 .controls,#story,li{padding:14px}
 .controls{gap:8px}
 .controls .label{font-size:11px}
 .nav button{min-width:37px}
 select{padding:4px;font-size:15px}
 .formats button{padding:4px 9px}
 ol{display:block;padding:0}
 li+li{border-left:0;border-top:1px solid var(--line)}
 h3{margin-bottom:9px;font-size:19px}
 li .label{margin-top:10px}
 .foot{margin:0 14px;gap:4px}
 details{padding:0 14px}
 table,tbody,tr{display:block}
 thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
 tbody{border:0}
 tr{padding:12px 14px}
 tbody th{display:block;padding:0 0 5px}
 td{display:flex;justify-content:space-between;gap:8px;padding:2px 0}
 td:before{content:attr(data-label);color:var(--muted)}
 details tr{padding:10px 0}
}
@media(max-width:390px){
 .controls{grid-template-columns:minmax(0,1fr)}
 .formats{grid-row:3}
 .formats button{flex:1}
 .nav{gap:4px}
 select{font-size:14px}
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
 <span class="label">Recipient study · Offline</span>
</header>
<main>
 <h1>Can Mira still open the report?</h1>
 <p class="lead">A receipt records an accepted offer. Each read needs fresh permission.
 See how a Python desk and a Node.js desk handle the same offer from a Python build agent.</p>
 <noscript>Enable JavaScript to explore the recorded trials offline.</noscript>
 <section class="board" aria-label="Replay one scenario">
  <div class="controls">
   <label for="scenario" class="label" id="position">Scenario</label>
   <div class="nav">
    <button id="prev" aria-label="Previous scenario">←</button>
    <select id="scenario"></select>
    <button id="next" aria-label="Next scenario">→</button>
   </div>
   <div class="formats" role="group" aria-label="Initial offer format">
    <button id="json" aria-pressed="true">JSON</button>
    <button id="a2a" aria-pressed="false">A2A artifact</button>
   </div>
  </div>
  <div aria-live="polite" aria-atomic="true">
   <p id="story"></p>
   <ol id="timeline" aria-label="Decisions in order"></ol>
   <div class="foot"><strong id="receipt"></strong><p id="size"></p></div>
  </div>
  <details>
   <summary>Inspect messages and retries</summary>
   <table aria-label="Message counts for this scenario">
    <thead><tr><th>Desk</th><th>Checks sent</th><th>Notices</th><th>Replies</th><th>Rejected</th><th>Retries</th><th>Pending</th></tr></thead>
    <tbody id="traffic"></tbody>
   </table>
   <p>A check asks the sender for confirmation. Notices withdraw access. Replies count all
   withdrawal replies sent, even if lost or rejected. Retries count repeated notices.</p>
  </details>
 </section>
 <section aria-labelledby="compare">
  <h2 id="compare">Across all 12 scenarios</h2>
  <p><strong id="exposure"></strong> A stale read returned fields after a change at the sender.
  A held read returned nothing.</p>
  <div class="links" id="replays" role="group" aria-label="Replay a stale read"></div>
  <div class="table">
   <table aria-label="All scenarios by recipient and initial format">
    <thead><tr><th>Desk &amp; format</th><th>Arrivals</th><th>Current reads</th><th>Stale reads</th><th>Held reads</th><th>Checks sent</th></tr></thead>
    <tbody id="totals"></tbody>
   </table>
  </div>
 </section>
</main>
<footer>
 <p>These are recorded local trials with separate databases and a trusted host.
 A2A wraps the offer as an artifact. The test uses no live A2A service.
 Phase descriptions come from the experiment’s observations. The desk returns a generic refusal.
 Timing in a deployed system can differ.</p>
</footer>
<script id="study" type="application/json">__STUDY__</script>
<script>
'use strict';
const el=id=>document.getElementById(id);
const data=JSON.parse(el('study').textContent);
const select=el('scenario');
const desks={python:'Python',node:'Node.js'};
const formats={json:'JSON',a2a:'A2A'};
const stages={accept:'Arrival',first:'First read',second:'Second read'};
const labels={accepted:'Accepted',held:'Held',current:'Current',stale:'Stale read'};
let format='json';

function add(parent,tag,text,style){
 const node=document.createElement(tag);
 if(text!==undefined) node.textContent=text;
 if(style) node.className=style;
 parent.append(node);
 return node;
}
function row(id,key,title,values){
 const body=el(id);
 const tr=add(body,'tr');
 tr.dataset.key=key;
 add(tr,'th',title).scope='row';
 const headings=body.parentNode.tHead.rows[0].cells;
 values.forEach((value,i)=>add(tr,'td',value).dataset.label=headings[i+1].textContent);
}
function explain(trial,index,stage){
 const sent=trial.contacted[index]==='1';
 const phase=trial.phases[index];
 if(trial[stage]==='stale') return 'The earlier approval arrived before a matching withdrawal. Mira saw outdated fields.';
 switch(phase){
  case 'confirmed':
   if(index) return 'A fresh confirmation matched. Mira received both report fields.';
   return trial.receipt_recovered?'The desk recovered the same receipt after restarting.':'The desk confirmed the offer and saved a receipt.';
  case 'withdrawn':
   return sent?'The desk recorded the withdrawal while waiting for a reply.':'A matching withdrawal was already on file.';
  case 'changed':
   return sent?'Local evidence changed before the reply came back.':'Local evidence still differs from the offer.';
  case 'producer_refused':return 'The sender declined to confirm the older revision.';
  case 'replayed':return 'The old reply belongs to arrival. It cannot confirm this read.';
  case 'offline':return 'No fresh confirmation came back. The desk withheld the fields.';
  case 'missing':return 'The desk has no accepted offer for this request.';
  default:return 'No phase description recorded.';
 }
}
// Collapse identical explanations only after reading both independent trials.
function describe(panel,view){
 const a=view(panel.python),b=view(panel.node);
 return a===b?a:'Python — '+a+' · Node.js — '+b;
}
function redraw(){
 const [id,,story]=data.scenarios[select.selectedIndex];
 const panel=data.details[id][format];
 el('position').textContent='Scenario '+(select.selectedIndex+1)+' of '+select.length;
 el('story').textContent=story;
 for(const key in formats) el(key).setAttribute('aria-pressed',String(key===format));
 const timeline=el('timeline');
 timeline.replaceChildren();
 Object.entries(stages).forEach(([stage,title],index)=>{
  const step=add(timeline,'li');
  step.dataset.stage=stage;
  const heading=add(step,'h3');
  add(heading,'span',index+1,'step');
  add(heading,'span',title);
  for(const [key,name] of Object.entries(desks)){
   const state=panel[key][stage];
   const line=add(step,'div',undefined,'entry');
   line.dataset.desk=key;
   add(line,'span',name);
   add(line,'span',labels[state],'status '+state);
   if(state==='stale') step.classList.add('warning');
  }
  add(step,'span',describe(panel,m=>m.contacted[index]==='1'?'Check sent':'Local check only'),'label');
  add(step,'p',describe(panel,m=>explain(m,index,stage)));
 });
 el('receipt').textContent=describe(panel,m=>m.receipt?'Receipt still on file':'No receipt issued');
 el('size').textContent=describe(panel,m=>formats[format]+' offer · '+m.offer_bytes+' bytes');
 el('traffic').replaceChildren();
 for(const [key,name] of Object.entries(desks)){
  const m=panel[key];
  row('traffic',key,name,[m.probes,m.notices,m.acks,m.rejected,m.retries,m.pending]);
 }
}
for(const [id,title] of data.scenarios) add(select,'option',title).value=id;
for(const [type,title] of Object.entries(formats)){
 el(type).addEventListener('click',()=>{format=type;redraw()});
 for(const [key,name] of Object.entries(desks)){
  const m=data.methods[type][key];
  row('totals',type+'-'+key,name+' · '+title,[
   m.arrivals,m.returned-m.stale,m.stale,2*select.length-m.returned,m.probes
  ]);
 }
}
for(const [id,delta] of [['next',1],['prev',-1]]){
 el(id).addEventListener('click',()=>{
  select.selectedIndex=(select.selectedIndex+delta+select.length)%select.length;
  redraw();
 });
}
let matched=0,exposed=0;
for(const [id,title] of data.scenarios){
 const trials=Object.values(data.details[id]).flatMap(pair=>Object.values(pair));
 if(Object.keys(stages).every(key=>trials.every(m=>m[key]===trials[0][key]))) matched++;
 if(!trials.some(m=>m.stale)) continue;
 exposed++;
 const replay=add(el('replays'),'button','Replay '+title.toLowerCase()+' ↑');
 replay.id=id;
 replay.addEventListener('click',()=>{
  select.value=id;
  redraw();
  select.focus({preventScroll:true});
  document.querySelector('.board').scrollIntoView({block:'start'});
 });
}
el('compare').textContent='Desks and formats agreed in '+matched+' of '+select.length+' scenarios';
el('exposure').textContent='Stale reads occurred in '+exposed+(exposed===1?' scenario.':' scenarios.');
select.addEventListener('change',redraw);
redraw();
</script>
</body>
</html>"""


if __name__ == "__main__":
    print(render(benchmark(details=True)))
