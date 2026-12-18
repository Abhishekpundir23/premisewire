"""Replay measured withdrawal timing and payloads in a single offline page."""

from experiments.exchange import benchmark
from premisewire import canonical


def render() -> str:
    report = benchmark(details=True)
    # Send only aggregate counts and the paired trials, never staged host data.
    data = {key: report[key] for key in ("cases", "methods", "withdrawals")}
    return _HTML.replace("__RESULTS__", canonical(data).replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Can a correction arrive in time? · PremiseWire</title>
<style>
*{box-sizing:border-box}
:root{--ink:#142342;--quiet:#4a5b76;--line:#d7dfee;--blue:#29499c;--pale:#edf2ff;--teal:#00644f;--red:#a63814}
body{margin:auto;width:min(1080px,100% - 52px);background:#f7f8fc;color:var(--ink);font:16px/1.48 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
header,footer,.mark,.controls,.switch,.line{display:flex;align-items:center}
header,footer,.controls{justify-content:space-between;gap:14px;flex-wrap:wrap}
header{padding:17px 0;border-bottom:1px solid var(--line)}
.mark{font-weight:730;letter-spacing:-.7px;font-size:21px;gap:10px}
.mono,legend,th{font:600 12px/1.4 ui-monospace,Menlo,monospace;color:var(--quiet);text-transform:uppercase;letter-spacing:.06em}
h1,h2,p,ol,fieldset,legend{margin:0;padding:0;border:0}
h1,h2{text-wrap:balance}
h1{font:400 clamp(36px,5.3vw,61px)/1.08 Georgia,serif;letter-spacing:-.047em;margin:25px 0 10px}
.lead{max-width:81ch;font-size:18px;color:#43546f;margin-bottom:22px}
.board{background:white;border-radius:17px;border:1px solid #cdd8ec;box-shadow:0 6px 18px #192f6006}
.controls{padding:18px 23px;border-bottom:1px solid var(--line)}
fieldset{min-inline-size:0}
legend{margin-bottom:8px}
.switch{background:#edf1f8;padding:4px;gap:3px;border-radius:10px}
label{display:flex;position:relative;flex:auto}
input{position:absolute;inset:0;margin:0;opacity:0;width:100%;height:100%;cursor:pointer}
label span{flex:auto;display:grid;place-items:center;text-align:center;color:#405373;font-weight:610;font-size:15px;min-height:41px;padding:7px 16px;border-radius:7px}
input:hover+span{background:#dbe3f6}
input:checked+span{color:white;background:#283f87;box-shadow:0 1px 3px #162c6330}
input:focus-visible+span,summary:focus-visible{outline:3px solid #a44b19;outline-offset:3px}
.events{padding:19px 24px 22px}
ol{list-style:none;display:grid;grid-template-columns:repeat(4,1fr);gap:18px}
li{position:relative;--tone:var(--blue)}
li:not(:last-child)::after{content:"";position:absolute;top:17px;height:1px;background:#c3d1e9;left:48px;right:0}
li .line{gap:10px;color:var(--tone)}
.line b{display:grid;place-items:center;border:1px solid;border-radius:50%;width:34px;height:34px;font-size:15px}
li[data-tone=change]{--tone:#935113}
li[data-tone=good]{--tone:var(--teal)}
li[data-tone=late]{--tone:var(--red)}
li strong{display:block;font-size:17px;margin:8px 0 3px;line-height:1.3;letter-spacing:-.02em}
li p,.note,details p,footer{font-size:14px;color:var(--quiet)}
li p{max-width:29ch}
.outcome{padding:15px 24px;display:flex;gap:12px;align-items:flex-start;background:#e6f6f0;color:var(--teal);border-block:1px solid #c8e6dc}
.outcome[data-stale=true]{background:#fff0e7;color:var(--red);border-color:#f3d6c6}
.outcome svg{flex:none;margin-top:2px}
.outcome strong{font-weight:700}
.comparison{padding:9px 24px 16px}
table{width:100%;text-align:left;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:10px 8px;border-bottom:1px solid var(--line)}
th:first-child,td:first-child{padding-left:0}
th:last-child,td:last-child{padding-right:0;text-align:right}
td:first-child{font-weight:600}
td.amount{font-family:ui-monospace,Menlo,monospace;font-size:14px}
td em{font-style:normal;color:var(--red);font-weight:650}
.note{margin-top:10px}
h2{font-size:24px;letter-spacing:-.03em;margin-top:24px;line-height:1.3}
#overall{color:#42536f;margin:6px 0 8px;max-width:94ch}
.summary td,.summary th{text-align:right}
.summary td:first-child,.summary th:first-child{text-align:left}
details{margin:15px 0}
summary{font-size:15px;color:var(--blue);font-weight:610;cursor:pointer;width:fit-content}
details p{max-width:95ch;margin-top:9px}
footer{border-top:1px solid var(--line);padding:14px 0 24px}
@media(max-width:890px){
 .controls{align-items:flex-start}
 .controls fieldset:first-child{width:100%}
 .controls fieldset:last-child{display:flex;align-items:center;gap:15px}
 .controls fieldset:last-child legend{float:left;margin-bottom:0}
 li strong{font-size:16px}
 .board td,.summary td{font-size:14px}
 th{font-size:11px}
}
@media(max-width:750px){
 body{width:calc(100% - 30px)}
 header{padding:12px 0}.mark{font-size:18px}.mono{font-size:10px}
 .lead{font-size:16px;margin-bottom:16px}
 .events,.controls,.comparison,.outcome{padding:15px}
 .controls fieldset:last-child{width:100%;justify-content:space-between}
 label span{padding:6px 10px;font-size:14px;line-height:1.18}
 ol{display:flex;flex-direction:column;gap:15px}
 li{padding-left:44px;min-height:32px}
 li .line{position:absolute;left:0;top:1px}
 .line b{width:30px;height:30px;font-size:14px}
 li:not(:last-child)::after{width:1px;height:auto;top:36px;bottom:-11px;left:15px}
 li strong{margin:0 0 2px}
 li p{max-width:none}
 .outcome{font-size:15px;gap:9px}
 .comparison{padding-top:0}
 table,tbody,tr,td{display:block}
 thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
 tr{display:grid;grid-template-columns:1fr 1fr;gap:8px;border-bottom:1px solid var(--line);padding:13px 0}
 td:first-child{grid-column:1/-1;font-size:16px!important}
 td,td:last-child,.summary td{padding:0;text-align:left;border:none}
 td[data-label]::before{content:attr(data-label);display:block;color:#53617b;font:13px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
}
@media(max-width:420px){
 .mono span{display:none}
 header{gap:6px}.controls{gap:10px}
 .controls fieldset:last-child{display:block}.controls fieldset:last-child legend{float:none;margin-bottom:7px}
 label span{padding:6px 4px;font-size:13px}
 .controls .switch{display:grid;grid-template-columns:repeat(3,1fr)}
 .controls fieldset:last-child .switch{grid-template-columns:repeat(2,1fr)}
 h1{margin-top:21px}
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
 <span class="mono"><span>Lab 040 · </span>Offline replay</span>
</header>
<main>
<h1>Can a correction arrive in time?</h1>
<p class="lead">A build agent approves a review for Mira. A new build replaces the old one while the reply is in flight. Change when Mira’s inbox learns that the agent withdrew the offer.</p>
<section class="board" aria-label="Compare a withdrawal with no withdrawal">
 <div class="controls">
  <fieldset>
   <legend>When the withdrawal arrives</legend>
   <div class="switch">
    <label><input type="radio" name="time" value="before_accept"><span>Before delivery</span></label>
    <label><input type="radio" name="time" value="before_read" checked><span>Before first read</span></label>
    <label><input type="radio" name="time" value="after_read"><span>After first read</span></label>
   </div>
  </fieldset>
  <fieldset>
   <legend>Offer format</legend>
   <div class="switch">
    <label><input type="radio" name="format" value="json" checked><span>Plain JSON</span></label>
    <label><input type="radio" name="format" value="a2a"><span>A2A artifact</span></label>
   </div>
  </fieldset>
 </div>
 <div class="events">
  <ol id="events" aria-label="Event order with withdrawal"></ol>
 </div>
 <div class="outcome" id="outcome" role="status" aria-atomic="true">
  <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
   <circle cx="10" cy="10" r="8.5" stroke="currentColor" fill="none" stroke-width="1.6"/>
   <path d="M10 9v5m0-9v2" fill="none" stroke="currentColor" stroke-width="2"/>
  </svg>
  <p><strong id="result"></strong> <span id="why"></span></p>
 </div>
 <div class="comparison">
  <table aria-label="Results with and without a withdrawal">
   <thead><tr><th>Trial</th><th>Inbox</th><th>First read</th><th>Second read</th><th>Bytes sent</th></tr></thead>
   <tbody id="paired"></tbody>
  </table>
  <p id="cost" class="note"></p>
 </div>
</section>
<h2 id="title"></h2>
<p id="overall"></p>
<table class="summary" aria-labelledby="title">
 <thead><tr><th>Method</th><th>Returned</th><th>Of which stale</th><th>Withheld</th><th>Bytes sent</th></tr></thead>
 <tbody id="baseline"></tbody>
</table>
<p class="note" id="scope"></p>
<details>
 <summary>How to interpret these trials</summary>
 <p>A stale read means one desk no longer authorized release when the answer came back. The historical values themselves still matched the original report. A local lookup only needs the recipient’s approval. Use it if the producer’s later changes do not matter to your workflow.</p>
 <p>The top comparison repeats selected cases with a separate withdrawal. The bottom table excludes those extra trials. Each schedule sends two offers, including a retry, then tries to open the report twice. Byte counts include application messages in both directions. They exclude authentication, task setup and transport overhead.</p>
 <p>Two local processes use separate databases and exchange messages over a trusted pipe. The test controls event order. It measures neither real-world failure rates nor network latency. An A2A artifact wraps the offer. This simulation runs no Agent2Agent server and sends no customer data.</p>
</details>
</main>
<footer><span>Private preview · PremiseWire</span><span>Source · Independent review study</span></footer>
<noscript>Enable JavaScript to replay the local study.</noscript>
<script>
const data = __RESULTS__;
const el = id => document.getElementById(id);
const num = n => n.toLocaleString('en-US');
const put = (id, text) => { el(id).textContent = text; };
const size = method => method.sizes.offer / method.messages.offer;
const { direct, json, a2a } = data.methods;
function row(table, key, values) {
  const tr = el(table).insertRow();
  tr.dataset.key = key;
  const headers = tr.closest('table').tHead.rows[0].cells;
  values.forEach((value, index) => {
    const cell = tr.insertCell();
    if (index) cell.dataset.label = headers[index].textContent;
    const target = value === 'Stale report' || value === 'Late arrival' ?
      cell.appendChild(document.createElement('em')) : cell;
    target.textContent = value;
    if (index === values.length - 1) cell.className = 'amount';
  });
}
function step(tone, title, detail) {
  const list = el('events'), item = document.createElement('li');
  item.dataset.tone = tone;
  item.innerHTML = '<div class="line"><b></b></div><strong></strong><p></p>';
  item.querySelector('b').textContent = list.children.length + 1;
  item.querySelector('strong').textContent = title;
  item.querySelector('p').textContent = detail;
  list.appendChild(item);
}
function redraw() {
  const time = document.querySelector('input[name=time]:checked').value;
  const format = document.querySelector('input[name=format]:checked').value;
  const { control, notice } = data.withdrawals[format][time];
  const delivery = time === 'before_accept', late = time === 'after_read';
  el('events').replaceChildren();
  step('check', 'Agent checks access', delivery ?
    'It prepares a reply allowing the inbox to accept the report.' :
    'The report has arrived. The agent clears it for reading.');
  step('change', 'Build changes', 'The reply now refers to an older build.');
  const withdraw = () => step(late ? 'change' : 'good', 'Withdrawal arrives',
    late ? 'The inbox blocks any further reads.' : 'The inbox records it before the original reply arrives.');
  if (!late) withdraw();
  if (delivery) step('good', 'Delivery blocked', 'The old reply cannot create an inbox entry.');
  else if (notice.stale) step('late', 'Stale report opens', 'Mira receives the old report before the inbox learns of the change.');
  else step('good', 'Report withheld', 'Mira’s inbox keeps the receipt and releases no answers.');
  if (late) withdraw();
  const summary = delivery ?
    ['The withdrawal prevented a late arrival.', 'Without it, the inbox accepted the report but blocked both attempts to read it.'] :
    notice.stale ?
    ['The withdrawal came too late.', 'A late withdrawal cannot take back the report Mira already received. Both trials blocked the next read.'] :
    ['The withdrawal blocked the stale read.', 'The receipt still proves that the report arrived. It gives Mira no permission to reopen it.'];
  el('outcome').dataset.stale = Boolean(notice.stale);
  put('result', summary[0]);
  put('why', summary[1]);
  el('paired').replaceChildren();
  for (const [key, label, m] of [['control','No withdrawal',control],['notice','With withdrawal',notice]]) {
    const receipt = m.late_arrivals ? 'Late arrival' : m.recovered ? 'Receipt kept' : 'None';
    const reads = [...m.reads].map(read => read === '1' ? 'Stale report' : 'Withheld');
    row('paired',key,[label,receipt,...reads,num(m.bytes)]);
  }
  const delta = notice.bytes - control.bytes;
  const cost = notice.sizes.withdrawal + notice.sizes.withdrawn;
  put('cost','The withdrawal and acknowledgement used ' + cost + ' bytes. ' +
    (delivery ? 'Skipping two receipts and two later checks saved ' : 'Skipping one later check left ') +
    Math.abs(delta) + (delta < 0 ? ' bytes overall.' : ' extra bytes overall.'));
}
for (const node of document.querySelectorAll('input')) node.addEventListener('change',redraw);
redraw();
put('title', 'Across ' + data.cases + ' simulated scenarios without withdrawals');
put('overall', 'Checking both desks reduced stale reads from ' + direct.stale + ' to ' + json.stale +
  ' in ' + (direct.returned + direct.withheld) + ' attempts. The exchange withheld ' + json.withheld_while_aligned +
  ' reports both desks still allowed. Two checks lost contact and one received a replayed reply.');
for (const [key,label,m] of [['direct','Local lookup',direct],['json','Plain JSON',json],['a2a','A2A artifact',a2a]]) {
  row('baseline',key,[label,m.returned,m.stale,m.withheld,num(m.bytes)]);
}
put('scope', 'Each offer used ' + size(json) + ' bytes in plain JSON and ' + size(a2a) +
  ' in an Agent2Agent (A2A) artifact. Both formats produced identical outcomes.');
</script>
</body>
</html>"""


if __name__ == "__main__":
    print(render())
