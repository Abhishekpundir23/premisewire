"""Replay the three desks' actual read and withdrawal outcomes without a server."""

from experiments.withdrawals import benchmark
from premisewire import canonical
from premisewire.pilot_report import _integrity

# The experiment fixes these events. Read outcomes and retry counts come from
# the recorded trials, including the independent application control.
_RACE = "Mira loses access to Brief while QA waits for an earlier approval."
_SCENARIOS = [
    (
        "lost_ack",
        "Lost reply",
        _RACE,
        "QA records the withdrawal, but its reply disappears. The sender retries only QA. "
        "The second notice leaves a single withdrawal on file.",
    ),
    (
        "lost_notice",
        "Lost withdrawal",
        _RACE,
        "The first notice to QA disappears before delivery. The retry reaches QA before "
        "the earlier approval does.",
    ),
    (
        "misrouted",
        "Wrong task",
        _RACE,
        "The host pairs QA’s reply with Packaging’s task. Both outboxes reject the mismatch "
        "and retry QA’s notice.",
    ),
    (
        "reordered",
        "Reordered replies",
        _RACE,
        "Packaging replies before QA. Both outboxes match the replies to their original "
        "tasks and finish without a retry.",
    ),
    (
        "in_flight",
        "Notice arrives first",
        _RACE,
        "The withdrawal overtakes the old approval. QA blocks the first read even though "
        "the sender had already cleared it.",
    ),
    (
        "late",
        "Notice arrives late",
        _RACE,
        "QA opens its first report before the host sends any notices. Both withdrawals "
        "arrive, but neither can take back an answer QA has already seen.",
    ),
    (
        "partition",
        "Both attempts fail",
        _RACE,
        "Neither withdrawal reaches QA. Its first read uses an outdated approval. "
        "A fresh check blocks the second read, and the sender still owes QA a notice.",
    ),
    (
        "restart",
        "Restart before reads",
        "Mira loses access to Brief before any desk opens a report.",
        "Even a live check alone detects the change in time.",
    ),
    (
        "confirmed",
        "Audit confirmed",
        "Mira confirms Audit before the first read.",
        "All three reports depend on its pending ticket, so all three need withdrawals.",
    ),
    (
        "published",
        "New build published",
        "A new build replaces the one all three reports relied on.",
        "The sender records the change before the first read. Every desk blocks both reads.",
    ),
    (
        "unseen",
        "Unreported change",
        "Mira loses access to Brief, but the sender never learns of it.",
        "Every policy lets QA and Packaging read stale reports twice.",
    ),
    (
        "unchanged",
        "No change",
        "The sender exits with the original permissions intact.",
        "All six reads remain valid and the outboxes have nothing to send.",
    ),
]


def render(data: dict) -> str:
    """Embed one complete benchmark(details=True) without rerunning the study."""
    if (
        data["peers"] != ["qa", "pack", "release"]
        or data["cases"] != len(_SCENARIOS)
        or set(data["details"]) != {case[0] for case in _SCENARIOS}
    ):
        raise ValueError("expected the complete three-desk withdrawal study")
    report = {key: data[key] for key in ("details", "methods", "peers")}
    report["scenarios"] = [list(item) for item in _SCENARIOS]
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
<title>Who still needs a correction? · PremiseWire</title>
<style>
*{box-sizing:border-box}
:root{--ink:#152444;--soft:#485b77;--line:#d8dfec;--blue:#294898}
body{width:min(1050px,100% - 52px);margin:0 auto;background:#f7f8fc;color:var(--ink);font:16px/1.48 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
header,.mark,.picker,.switch,footer,.desk{display:flex;align-items:center}
header,.picker,footer{justify-content:space-between;gap:12px;flex-wrap:wrap}
header{padding:17px 0;border-bottom:1px solid var(--line)}
.mark{font-weight:730;letter-spacing:-.7px;font-size:21px;gap:10px}
.mono,.picker label{font:600 12px/1.4 ui-monospace,Menlo,monospace;text-transform:uppercase;letter-spacing:.06em}
.mono,p,footer{color:var(--soft)}
h1,h2,p{margin:0}
h1{font:400 clamp(36px,5.2vw,61px)/1.06 Georgia,serif;letter-spacing:-.045em;margin:26px 0 11px;text-wrap:balance}
h2{font-size:25px;letter-spacing:-.035em;margin:26px 0 4px;line-height:1.22}
.lead{font-size:18px;margin-bottom:20px;max-width:82ch}
.board{border:1px solid #cdd8ec;background:white;border-radius:17px;box-shadow:0 6px 18px #192f6006}
.picker{background:#203976;color:white;padding:15px 24px;border-radius:16px 16px 0 0}
.picker label{color:#d5e0ff}
.switch{gap:7px}
select,button{min-height:42px;cursor:pointer;font:inherit;color:inherit;border:1px solid #8eabef;border-radius:8px}
select{max-width:100%;min-width:0;flex:auto;padding:7px 12px;background:white;color:var(--ink);font-weight:600}
button{display:grid;place-items:center;background:#29488f;width:42px;flex:none}
button:hover{background:#4162ab}
:focus-visible{outline:3px solid #f3af51;outline-offset:2px}
button svg{pointer-events:none}
.story{padding:15px 24px 16px;background:#edf2ff;border-bottom:1px solid #cedbf7;line-height:1.43}
.story strong{color:#203976}
#story{color:var(--ink)}
.body{padding:0 24px}
table{border-collapse:collapse;width:100%;font-size:15px;font-variant-numeric:tabular-nums}
th,td{text-align:left;border-bottom:1px solid var(--line);padding:13px 9px}
th:first-child,td:first-child{padding-left:0}
th:last-child,td:last-child{padding-right:0}
.matrix{table-layout:fixed;text-align:center}
.matrix thead th,.matrix td{text-align:center}
.matrix thead th:first-child{width:25%;text-align:left}
.matrix th{font-size:16px;line-height:1.25}
.matrix th small,.notice{display:block;font-size:13px;font-weight:400;color:var(--soft);margin-top:4px}
.twins{display:grid;grid-template-columns:1fr 1fr;gap:5px;align-items:center}
.badge{border-radius:6px;font-weight:640;display:block;line-height:1.25;padding:6px 3px;font-size:14px}
.current{color:#00624d;background:#dcf5eb}
.stale{color:#9c3015;background:#ffe7da}
.held{color:#40516e;background:#edf1f7}
.pending{color:#9c3015;font-weight:600}
.received{color:#00624d}
.desk{gap:11px}
.desk::before{content:"";height:28px;width:3px;border-radius:2px;background:#899fd9;flex:none}
.key{font-size:14px;margin:13px 0 14px}
details{border-top:1px solid var(--line);padding:12px 0 14px}
summary{color:var(--blue);font-size:15px;font-weight:620;cursor:pointer;width:fit-content}
details p,.study p,footer{font-size:14px}
details p{margin-top:10px}
.tallies th,.tallies td{text-align:right}
.tallies th:first-child{text-align:left}
.tallies thead th,.log thead th{color:var(--soft);font-size:13px}
.tallies th,.tallies td,.log th,.log td{padding-block:10px}
.tallies{margin-top:5px}
.conclusion{max-width:96ch;margin-top:10px}
footer{border-top:1px solid var(--line);margin-top:22px;padding:14px 0 24px}
@media(max-width:890px){
 body{width:calc(100% - 32px)}
 .picker,.story{padding:14px 16px}
 .body{padding:0 16px}
 .matrix th{font-size:15px}
 th,td{padding:11px 5px}
 .desk{gap:7px}
 .badge,.notice{font-size:13px}
 .matrix th small{font-size:12px}
}
@media(max-width:740px){
 header{padding:13px 0}.mark{font-size:18px}.mono{font-size:10px}
 h1{margin-top:20px}.lead{font-size:16px;margin-bottom:16px}
 .picker{gap:8px}.switch{width:100%}
 .picker label{font-size:11px}.story{font-size:15px}
 .matrix,.matrix tbody,.matrix th,.matrix td,.log,.log tbody,.log td,.log th,.tallies,.tallies tbody,.tallies td,.tallies th{display:block}
 thead{position:absolute;left:0;overflow:hidden;clip-path:inset(50%);width:90%;height:1px}
 .matrix thead th:first-child{width:auto}
 tr{display:grid;grid-template-columns:1fr 1fr;gap:7px;border-bottom:1px solid var(--line);padding:12px 0}
 td,th{padding:0;border:none;font-size:14px}
 .matrix tbody th,tbody th{grid-column:1/-1;font-size:16px}
 table.matrix thead tr,table thead tr{grid-template-columns:1fr}
 .matrix tr{grid-template-columns:repeat(3,minmax(0,1fr))}
 .matrix td::before{content:attr(data-title);display:block;font-size:13px;font-weight:620;margin-bottom:5px}
 .matrix th small{font-size:13px}
 .desk span{display:block}
 .twins{gap:3px}
 .notice{font-size:12px;line-height:1.3}
 .log td::before,.tallies td::before{content:attr(data-title);display:block;color:var(--soft);font-size:13px}
 .tallies td{text-align:left}
}
@media(max-width:500px){
 .matrix tr{display:block}
 .matrix tbody td{display:grid;grid-template-columns:1.14fr 1.7fr 1fr;gap:6px;align-items:center;margin-top:9px;text-align:left}
 .matrix td::before{margin:0;line-height:1.3}
 .twins{text-align:center}
 .badge{font-size:12px}
 .notice{margin:0}
 .body{padding:0 12px}.story,.picker{padding:12px}
 .switch{gap:5px}.switch button{width:34px}
 select{padding:5px;font-size:14px}
 .mono span{display:none}
}
@media(max-width:390px){
 body{width:calc(100% - 22px)}
 .matrix tbody td{grid-template-columns:1fr 1.6fr .85fr;gap:4px}
 .matrix td::before,.notice{font-size:11px}
 .badge{padding:6px 1px;font-size:11px}
 .tallies td::before,.log td::before{font-size:12px}
}
</style>
</head>
<body>
<header>
 <div class="mark">
  <svg width="29" height="29" viewBox="0 0 30 30" aria-hidden="true">
   <path fill="#2b4388" d="M1 8 15 1l14 7-14 7z"/>
   <path fill="#536ccd" d="m2 13 13 6.5L28 13v3L15 22.5 2 16zm0 6 13 6.5L28 19v3L15 28.5 2 22z"/>
  </svg>PremiseWire
 </div>
 <span class="mono"><span>Lab 041 · </span>Offline replay</span>
</header>
<main>
<h1>Who still needs a correction?</h1>
<p class="lead">Mira’s build agent sends three reports, then exits before it can send corrections. QA and Packaging depend on both the Brief and Audit notes. Release uses only Audit.</p>
<section class="board" aria-label="Replay a sender restart">
 <div class="picker">
  <label for="scenario" id="position">Choose a scenario</label>
  <div class="switch">
   <button id="prev" aria-label="Previous scenario"><svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M13 3l-7 7 7 7" fill="none" stroke="currentColor" stroke-width="2"/></svg></button>
   <select id="scenario" aria-label="Scenario"></select>
   <button id="next" aria-label="Next scenario"><svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M7 3l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2"/></svg></button>
  </div>
 </div>
 <noscript>This offline replay needs JavaScript to display the recorded trials.</noscript>
 <div class="story" aria-live="polite" aria-atomic="true"><strong id="event"></strong> <span id="story"></span></div>
 <div class="body">
  <table class="matrix" aria-label="First and second read, then final withdrawal status">
   <thead><tr>
    <th scope="col">Recipient<small>Report and scope</small></th>
    <th scope="col">Probe only<small>Check on demand</small></th>
    <th scope="col">App outbox<small>Scan saved tickets</small></th>
    <th scope="col">ReviewOutbox<small>Queue on change</small></th>
   </tr></thead>
   <tbody id="readings"></tbody>
  </table>
  <p class="key">Each pair shows the first and second read, left to right. <b>Held</b> means no report opened. <b>Stale</b> means access or evidence had changed by the time the report opened. Withdrawal status reflects the end of both delivery passes.</p>
  <details>
   <summary>Inspect withdrawal traffic</summary>
   <table class="log" aria-label="Delivery attempts and replies">
    <thead><tr><th>Policy</th><th>Sent in order</th><th>Replies accepted</th><th>Retries</th><th>In queue</th></tr></thead>
    <tbody id="deliveries"></tbody>
   </table>
   <p id="traffic"></p>
  </details>
 </div>
</section>
<section class="study">
 <h2>Across all 12 scenarios</h2>
 <p>Each policy ran 72 reads. All three checked access on demand. Only the outboxes sent withdrawals after restart.</p>
 <table class="tallies" aria-label="All scenarios by policy">
  <thead><tr>
   <th>Policy</th><th>Withdrawals recorded</th><th>Stale, known change</th>
   <th>Stale, unseen change</th><th>Current reads</th><th>Control messages</th>
  </tr></thead>
  <tbody id="totals"></tbody>
 </table>
 <p class="conclusion">Both outboxes had identical outcomes. A late notice and a broken link each let one stale report through. An unreported change caused four more stale reads under each policy. Control messages count notices and replies, including those lost in transit.</p>
</section>
</main>
<footer>Scripted events on one machine with separate databases and simulated delivery. These counts cannot predict failure rates in production.</footer>
<script id="study" type="application/json">__STUDY__</script>
<script>
'use strict';
const data=JSON.parse(document.getElementById('study').textContent);
const policies={probe:'Probe only',app:'App outbox',outbox:'ReviewOutbox'};
const names={qa:'QA',pack:'Packaging',release:'Release'};
const inputs={qa:'Brief status · Full queue',pack:'Audit receipt · Full queue',release:'Audit receipt · Audit only'};
const el=id=>document.getElementById(id);
const select=el('scenario');
for(const [id,title] of data.scenarios) select.add(new Option(title,id));
function add(parent,tag,text,css){
 const node=document.createElement(tag);
 if(text!==undefined) node.textContent=text;
 if(css) node.className=css;
 parent.append(node);
 return node;
}
function row(body,key,label){
 const tr=add(el(body),'tr');
 tr.dataset.key=key;
 const th=add(tr,'th',label);
 th.scope='row';
 return tr;
}
function cells(tr,values){
 const headers=tr.closest('table').tHead.rows[0].cells;
 values.forEach((value,i)=>{add(tr,'td',value).dataset.title=headers[i+1].textContent});
}
for(const [key,name] of Object.entries(policies)){
 const m=data.methods[key];
 cells(row('totals',key,name),[
  (m.known_affected-m.missed)+' / '+m.known_affected,m.stale,m.unseen_stale,
  m.returned-m.stale-m.unseen_stale,m.messages
 ]);
}
function pair(tr,peer,index,key,m){
 const cell=add(tr,'td');
 cell.dataset.title=policies[key];
 cell.dataset.method=key;
 const pair=add(cell,'div',undefined,'twins');
 const changed=m.affected[index]==='1';
 for(const read of ['first','second']){
  const status=m[read][index]==='0'?'Held':changed?'Stale':'Current';
  const badge=add(pair,'span',status,'badge '+status.toLowerCase());
  badge.setAttribute('aria-label',read+' read, '+status);
 }
 const attempts=m.sent.filter(name=>name===peer).length;
 const recorded=m.withdrawn[index]==='1';
 const state=recorded?'Recorded':attempts?'Pending':!changed?'No change':!m.known?'Unseen':'No notice';
 const suffix=attempts?' · '+attempts+(attempts===1?' try':' tries'):'';
 add(cell,'span',state+suffix,'notice '+(recorded?'received':attempts?'pending':''));
}
function redraw(){
 const [id,,event,story]=data.scenarios[select.selectedIndex];
 const trial=data.details[id];
 const methods=Object.keys(policies);
 el('position').textContent='Scenario '+(select.selectedIndex+1)+' of '+data.scenarios.length;
 el('event').textContent=event;
 el('story').textContent=story;
 el('readings').replaceChildren();
 el('deliveries').replaceChildren();
 for(const [index,peer] of data.peers.entries()){
  const tr=row('readings',peer,'');
  const title=add(add(tr.cells[0],'div',undefined,'desk'),'span',names[peer]);
  add(title,'small',inputs[peer]);
  for(const key of methods) pair(tr,peer,index,key,trial[key]);
 }
 const order=list=>list.map(peer=>names[peer]).join(' → ')||'None';
 for(const key of methods){
  const m=trial[key];
  cells(row('deliveries',key,policies[key]),[order(m.sent),order(m.accepted),m.retries,m.unresolved]);
 }
 const m=trial.outbox;
 const replies=m.acks===1?'1 reply':m.acks+' replies';
 el('traffic').textContent='With either outbox, the sender issued '+m.notices+' notices and the desks sent '+
  replies+' ('+m.control_bytes+' bytes of compact JSON). '+
  (m.rejected?'The sender rejected a reply for the wrong task. ':'')+
  'The app scans saved tickets after restart. ReviewOutbox records the work when permission or evidence changes.';
}
function move(delta){
 select.selectedIndex=(select.selectedIndex+delta+select.length)%select.length;
 redraw();
}
el('prev').addEventListener('click',()=>move(-1));
el('next').addEventListener('click',()=>move(1));
select.addEventListener('change',redraw);
redraw();
</script>
</body>
</html>"""


if __name__ == "__main__":
    print(render(benchmark(details=True)))
