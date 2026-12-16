"""Build a standalone transfer comparison from the measured message transcript."""

from premisewire import canonical
from premisewire.pilot_report import _integrity

from . import benchmark


def figures(report):
    """Keep only the sizes and outcomes needed to replay the comparison offline."""
    result = {}
    for group, scores in report["groups"].items():
        rows = [row for row in report["details"].values() if row["group"] == group]
        count = scores["delta"]["deliveries"]
        series = {}
        for method, totals in scores.items():
            sent = replies = packed = packed_replies = 0
            points = []
            for row in rows:
                for step in row["methods"][method]:
                    for i, message in enumerate(step["messages"]):
                        if i % 2:
                            replies += message["bytes"]
                            packed_replies += message["gzip"]
                        else:
                            sent += message["bytes"]
                            packed += message["gzip"]
                    points.append([sent, replies, packed, packed_replies])
            if len(points) != count or (sent + replies, packed + packed_replies) != (
                totals["bytes"],
                totals["gzip"],
            ):
                raise ValueError("message transcript differs from its totals")
            series[method] = points if group == "long" else [points[-1]]
        result[group] = dict(count=count, series=series)
    return result


def render(report):
    page = _PAGE
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(figures(report)).replace("<", "\\u003c"))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>What does an update cost? · PremiseWire</title>
<style>
:root {color:#153630;background:#f6f7f1;font:16px/1.5 system-ui,sans-serif;--teal:#006655;--line:#c4d6ce;--dim:#445f56}
* {box-sizing:border-box}
body {max-width:1060px;margin:0 auto;padding:20px 32px 32px;font-variant-numeric:tabular-nums}
header,.row,nav,.units {display:flex;align-items:center;justify-content:space-between;gap:12px}
header {border-bottom:2px solid;padding-bottom:13px}
header b {font-size:20px;letter-spacing:-.7px;display:flex;align-items:center;gap:11px;white-space:nowrap}
header b::before {content:"";border-radius:50%;width:10px;height:10px;border:4px solid var(--teal);box-shadow:5px 0 0 -1px #8ed6ba}
.label {font:600 12px/1.4 ui-monospace,monospace;color:var(--dim);letter-spacing:.05em;text-transform:uppercase}
header span {text-align:right}
h1,h2,p {margin:0}
h1 {font-size:clamp(32px,4.6vw,50px);line-height:1.08;letter-spacing:-.05em;margin:25px 0 9px}
p {max-width:82ch;color:var(--dim)}
main {display:grid;grid-template-columns:235px minmax(0,1fr);gap:22px;margin-top:26px}
aside {min-width:0}
nav {flex-direction:column;gap:5px;align-items:stretch;margin:10px 0 22px}
button {border:1px solid transparent;background:transparent;color:inherit;border-radius:6px;
  font:600 15px/1.3 system-ui,sans-serif;cursor:pointer;text-align:left;min-height:43px;padding:10px 12px}
button:hover {background:#e2eee7}
button:focus-visible,input:focus-visible,summary:focus-visible {outline:3px solid #2962b5;outline-offset:3px}
button[aria-pressed=true] {background:var(--teal);color:white}
.units {border:1px solid #9db8af;background:white;padding:3px;border-radius:7px;gap:3px;margin:10px 0 0}
.units button {flex:1;text-align:center;min-height:37px;padding:7px}
.card {border:1px solid var(--line);border-radius:12px;overflow:hidden;background:white}
.panel {background:#113d39;padding:22px 24px;color:white}
.panel .label {color:#9ae8cc;margin-bottom:5px}
.panel p {color:#dcf1eb;font-size:15px;max-width:75ch}
h2 {font-size:clamp(23px,2.7vw,30px);letter-spacing:-.035em;line-height:1.15;margin-bottom:9px}
#range {margin-top:17px;font-size:14px}
input {width:100%;margin:4px 0 0;accent-color:#9ae8cc;cursor:pointer}
#compare {padding:20px 24px}
#scale {color:var(--dim);font-size:14px}
.method {margin-top:17px}
.method b {font-size:16px}
.method strong {font:600 15px ui-monospace,monospace;white-space:nowrap}
svg {display:block;height:15px;width:100%;background:#edf1eb;border-radius:3px;margin:7px 0 4px}
.breakdown {color:var(--dim);font-size:13px}
#takeaway {border-top:1px solid var(--line);padding-top:14px;margin-top:18px;font-size:15px;color:#173832}
details {border-block:1px solid var(--line);margin:22px 0 14px;padding:13px 0}
summary {font-weight:600;cursor:pointer}
details p {margin-top:10px;font-size:15px}
footer {color:var(--dim);font-size:14px}
@media(max-width:800px){
  body {padding:16px}
  main {grid-template-columns:minmax(0,1fr);gap:16px;margin-top:19px}
  nav {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px;margin:6px 0 10px}
  nav button {padding:8px;border:1px solid var(--line);font-size:14px}
  aside .row {gap:18px}
  .units {margin:0;flex-grow:1;max-width:230px}
  .panel,#compare {padding:16px}
}
@media(max-width:520px) {
  body {padding:14px}
  header .label {font-size:10px;text-wrap:balance}
  nav {grid-template-columns:repeat(2,minmax(0,1fr))}
  h1 {margin-top:18px}
  .method b {font-size:14px}
  .method strong {font-size:13px}
  #compare .row {flex-wrap:wrap;gap:3px}
  .breakdown {font-size:12px}
  .units {max-width:175px}
}
</style>
</head>
<body>
<header><b>PremiseWire</b><span class="label">Release review / Offline study</span></header>
<h1>What does an update cost?</h1>
<p>A reviewer already has the first build record. Should the next message carry the whole history,
only the new evidence or a single numbered snapshot? Compare the bytes sent in both directions.</p>
<main>
<aside>
<div class="label">Scenario</div>
<nav aria-label="Choose a delivery scenario">
<button data-group="long" aria-pressed="true">Long history</button>
<button data-group="replay">Short histories</button>
<button data-group="stale">Old acknowledgement</button>
<button data-group="loss">Lost receiver</button>
<button data-group="extension">Conflicting update</button>
<button data-group="fork">Same final result</button>
</nav>
<div class="row"><span class="label">Encoding</span>
<div class="units" role="group" aria-label="Message encoding">
<button data-mode="gzip" aria-pressed="true">Gzip</button>
<button data-mode="bytes">Raw</button>
</div></div>
</aside>
<section class="card" aria-label="Transfer comparison">
<div class="panel">
<div class="label">Compared with sending the full history</div>
<div aria-live="polite"><h2 id="headline"></h2><p id="story"></p></div>
<div id="range">
<div class="row"><label for="attempts">Attempts delivered</label><output id="value" for="attempts"></output></div>
<input type="range" id="attempts" min="1" max="64" value="64">
</div>
</div>
<div id="compare">
<div class="row"><span class="label" id="count"></span><span id="scale"></span></div>
<div id="bars"></div>
<p id="takeaway"></p>
</div>
</section>
</main>
<details>
<summary>What did the measurement include?</summary>
<p>Every series starts with a full observation. The totals count each message, acknowledgement,
conflict notice, recovery request and retry. Gzip compresses each message separately at level 6.
A separate trusted channel supplies the order or history digest. Its cost and network framing are excluded.</p>
<p>The full and incremental methods check a shared history. A numbered snapshot checks a single
authorized position and its capture. It cannot certify how the sender reached that position.
The collector and receiver must agree on the earlier evidence to use an incremental update.</p>
<p>Each bar uses the largest total in the selected scenario as its scale. The text below it separates
data sent to the receiver from replies. This comparison measures bytes. It cannot predict billing,
latency, reviewer time or changes missed by both readers.</p>
</details>
<footer>36 synthetic schedules · Local SQLite publications · No network access</footer>
<noscript>Enable JavaScript to explore the recorded measurements.</noscript>
<script type="application/json" id="data">__DATA__</script>
<script>
const data = JSON.parse(document.getElementById('data').textContent);
const get = id => document.getElementById(id);
const fmt = new Intl.NumberFormat('en-US');
const names = {full:'Full history', delta:'Incremental', ranked:'Numbered snapshot'};
const colors = {full:'#46617b',delta:'#007361',ranked:'#a56824'};
const text = {
 long:['Each rerun has four passing jobs. The collector uses the most recent acknowledgement to send only the next capture.',
 'A full history repeats more evidence with every delivery. The incremental receiver checks the new evidence against its saved history.'],
 replay:['31 short schedules include delayed packets, outages and repeats. Each later update uses the first acknowledgement.',
 'Compression removes much of the repeated text. Two schedules hide the final change from every method. Smaller packets cannot reveal it.'],
 stale:['A reviewer already has revision 2. The sender still uses the acknowledgement for revision 1 and sends revisions 2 and 3.',
 'The receiver accepts the overlap after checking that revision 2 matches. Nobody needs to request a new packet.'],
 loss:['A replacement receiver has no cache or saved history. It requests a full copy after the incremental update arrives.',
 'Count both attempts. The rejected update, request for a full history and complete retry all consume bytes.'],
 extension:['A message claims a third revision, but replaces the recorded failure at revision 2 with an outage.',
 'Both history checks reject the conflict. The numbered snapshot advances to revision 3 and misses the disagreement.'],
 fork:['Two histories end with the same pass at revision 3. One records a failure at revision 2 and the other records an outage.',
 'The numbered snapshot calls this a duplicate. Both history checks flag the conflict, even though the final evidence is identical.']
};
let group = 'long', mode = 'gzip';
const entries = {};
for (const key of Object.keys(names)) {
 const block = document.createElement('div');
 block.className = 'method'; block.id = key;
 const top = document.createElement('div'); top.className = 'row';
 const name = document.createElement('b'); name.textContent = names[key];
 const total = document.createElement('strong');
 top.append(name,total);
 const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('aria-hidden','true');
 const bar = document.createElementNS(svg.namespaceURI,'rect');
 bar.setAttribute('height','100%'); bar.setAttribute('fill', colors[key]);
 svg.append(bar);
 const parts = document.createElement('div'); parts.className = 'breakdown';
 block.append(top,svg,parts); get('bars').append(block); entries[key]={bar,total,parts};
}
function draw(){
 const row = data[group], serial = group === 'long';
 const count = serial ? Number(get('attempts').value) : row.count;
 const cost = {};
 for(const [method, points] of Object.entries(row.series)){
   const [sent,reply] = points[serial? count-1:0].slice(mode==='gzip'?2:0);
   cost[method] = sent+reply;
   entries[method].total.textContent = fmt.format(sent+reply)+' B';
   entries[method].parts.textContent = fmt.format(sent)+' B sent  ·  '+fmt.format(reply)+' B returned';
 }
 const scale = Math.max(...Object.values(cost));
 for(const [key, value] of Object.entries(cost)) entries[key].bar.setAttribute('width', (100*value/scale)+'%');
 const diff = 100*(cost.delta-cost.full)/cost.full;
 const change = diff === 0 ? 'Same byte count' : Math.abs(diff).toFixed(1)+'% '+(diff<0?'fewer':'more')+' bytes';
 get('headline').textContent = change+' with incremental updates';
 get('story').textContent = serial && count===1 ? 'All three methods start with one observation. Incremental delivery also acknowledges its history digest.' : text[group][0];
 get('takeaway').textContent = text[group][1];
 get('range').hidden = !serial;
 get('value').textContent = count+' of 64';
 get('count').textContent = count+(count===1?' delivery':' deliveries');
 get('scale').textContent = mode==='gzip'?'Compressed bytes':'Raw bytes';
 for (const b of document.querySelectorAll('button')) b.setAttribute('aria-pressed',String(b.dataset.group===group||b.dataset.mode===mode));
}
for(const button of document.querySelectorAll('button')) button.addEventListener('click',()=>{
 if(button.dataset.group) group=button.dataset.group;
 if(button.dataset.mode) mode=button.dataset.mode;
 draw();
});
get('attempts').addEventListener('input',draw);
draw();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    print(render(benchmark(details=True)), end="")
