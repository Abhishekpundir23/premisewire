"""Render an offline replay of every ordering of two replies, an update and a reopen."""

from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import ReplyInbox, canonical, issue_reply, verify_reply

_REQUEST = "qa-29"


def records():
    """Run each ordered scenario against its own fresh database."""
    root = Path(__file__).parent / "network"
    before, reviewed, latest = (
        (root / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
    )
    review = dict(before=before, reviewed=reviewed, node="qa", request=_REQUEST)
    reply = issue_reply(**review)
    # Show what a fresh check would say even on a step without a delivery.
    checks = {}
    for source in (reviewed, latest):
        check = verify_reply(reply, latest=source, **review)
        checks[check["latest_snapshot"]] = check

    orders = {}
    with TemporaryDirectory() as directory:
        for order in map("".join, permutations("abur")):
            path = Path(directory) / f"{order}.sqlite"
            inbox = ReplyInbox(path)
            inbox.publish(reviewed, expected_revision=0)
            inbox.register(**review)
            steps = []
            for event in order:
                result = None
                if event == "u":
                    inbox.publish(latest, expected_revision=1)
                elif event == "r":
                    inbox = ReplyInbox(path)
                else:
                    result = inbox.deliver(canonical(reply).encode(), request=_REQUEST)
                steps.append(
                    {
                        "checkpoint": inbox.checkpoint(),
                        "request": inbox.status(_REQUEST),
                        "result": result,
                    }
                )
            orders[order] = steps
    return {"reply": reply, "checks": checks, "orders": orders}


def render():
    """Include only precomputed results. Opening the page needs no server."""
    return _PAGE.replace("__RECORDS__", canonical(records()).replace("<", "\\u003c"))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>One request, two workers · PremiseWire</title>
<style>
:root {
  --ink:#122f30; --soft:#4a6565; --line:#d5e2dd; --teal:#006453; --mint:#e1f4ec;
  font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  color:var(--ink); background:#f5f8f6; font-variant-numeric:tabular-nums
}
* {box-sizing:border-box}
body {max-width:1080px; margin:auto; padding:0 26px 24px}
h1,h2,p,ol,pre,dl,dd {margin:0}
header,.brand,.tools,.presets,.row,.event,.controls,.status,dl div {display:flex; align-items:center}
header,.tools,.status,dl div {justify-content:space-between}
header {height:66px; border-bottom:1px solid var(--line); font-size:14px; color:var(--soft)}
.brand {color:var(--teal); gap:9px}
.brand b {font-size:19px; letter-spacing:-.04em; color:var(--ink)}
h1 {margin:25px 0 8px; font-size:clamp(30px,4.3vw,46px); line-height:1.08; letter-spacing:-.046em}
.intro {max-width:780px; font-size:17px; color:var(--soft)}
.tools {margin:21px 0 13px; gap:12px}
h2 {font-size:18px; letter-spacing:-.025em}
.presets {gap:6px}
button {font:inherit; color:inherit; border:0; font-weight:600; background:none; cursor:pointer}
button:disabled {cursor:default; color:#9aafae}
:focus-visible {outline:3px solid #2167b4; outline-offset:2px}
.presets button {padding:8px 15px; border:1px solid #b8cdc7; border-radius:8px; background:white}
.presets button:hover,.controls button:hover:enabled,.row:hover {background:#edf6f3}
.presets button[aria-pressed=true] {background:var(--teal); color:white; border-color:var(--teal)}
.panel {background:white; border-radius:16px; border:1px solid var(--line); overflow:hidden}
.grid {display:grid; grid-template-columns:1.13fr 1fr; gap:23px; padding:20px}
.timeline {padding:0; list-style:none; display:grid; gap:6px}
.row {border:1px solid var(--line); border-radius:10px; padding:4px 6px; gap:8px}
.row.selected {background:#f1f8f5; border-color:var(--teal)}
.event {padding:8px 6px; min-height:54px; gap:10px; flex:1; text-align:left}
.step {border-radius:50%; background:#eaf1ef; color:var(--soft); width:27px; line-height:27px;
  font-size:14px; text-align:center}
.selected .step {color:white; background:var(--teal)}
.tag {margin-left:auto; border-radius:5px; color:var(--soft); font-size:13px; padding:3px 8px}
.tag[data-outcome=recorded] {color:var(--teal); background:var(--mint)}
.tag[data-outcome=duplicate] {color:#244d89; background:#e7effc}
.tag[data-outcome=stale] {color:#874603; background:#fff0d8}
.controls {gap:2px}
.controls button {border-radius:6px; color:var(--teal); width:34px; height:38px}
.controls button:disabled {color:#a9bcb8}
.controls svg {display:block; margin:auto}
.help,footer {font-size:13px; color:var(--soft)}
.help {margin:12px 0 0 3px}
.result {background:#133b39; color:white; border-radius:12px; padding:21px 24px;
  display:flex; flex-direction:column; gap:10px}
.status {color:#c0d9d3; font-weight:550; font-size:14px}
#count {font-size:30px; line-height:1.17; letter-spacing:-.04em}
#explanation {color:#e2f4ef; margin-bottom:4px; min-height:4.5em}
dl {margin-top:auto; font-size:14px}
dl div {padding:8px 0; border-top:1px solid #40635e}
dl div:last-child {padding-bottom:0}
dt {color:#c0d9d3}
dd {font-weight:600}
#freshness {color:#86edce}
#freshness[data-fresh=false] {color:#ffca87}
details {border-top:1px solid var(--line); padding:15px 22px}
summary {cursor:pointer; font-weight:600; color:var(--teal)}
pre {margin-top:12px; padding:15px; font:13px/1.5 ui-monospace,"SFMono-Regular",Consolas,monospace;
  background:#133b39; color:#e4f7f2; border-radius:9px; overflow:auto; white-space:pre-wrap;
  overflow-wrap:anywhere; max-height:340px}
footer {margin-top:14px}
@media(max-width:930px) {
  body {padding-inline:16px}
  .grid {padding:14px; gap:14px; grid-template-columns:1.17fr 1fr}
  .result {padding:18px}
  .row,.event {gap:4px}
  .tag {padding:3px 5px}
}
@media(max-width:790px) {
  body {max-width:620px}
  header {height:50px; font-size:12px}
  .brand {gap:5px}
  .brand b {font-size:17px}
  h1 {margin-top:18px}
  .intro {font-size:15px}
  #explanation {font-size:14px}
  .grid {grid-template-columns:minmax(0,1fr)}
  .tools {display:block; margin:14px 0 10px}
  .presets {margin-top:7px}
  .presets button {flex:1; font-size:14px; padding:8px 4px}
  .event {padding:4px 3px; min-height:42px; gap:8px}
  .row {padding:2px 5px}
  .timeline {gap:5px}
  .help {margin-top:8px}
  .result {gap:7px; padding:15px 17px}
  #count {font-size:26px}
  #explanation {min-height:0}
  details {padding:13px 16px}
}
@media(max-width:440px) {
  body {padding-inline:10px}
  .grid {padding:9px; gap:10px}
  .presets button {font-size:13px}
  .step {width:21px; line-height:21px; font-size:12px}
  .event {font-size:14px; gap:5px}
  .tag {font-size:12px}
  .brand svg {width:26px}
  .help {font-size:12px}
}
@media(max-width:360px) {
  h1 {font-size:26px}
  .step {display:none}
  .controls button {width:29px}
  .brand b {font-size:15px}
  .row {padding-inline:2px}
  .event,.presets button {font-size:12px}
  .result {padding-inline:11px}
  dl {font-size:13px}
}
</style>
</head>
<body>
<header>
  <div class="brand">
    <svg width="34" height="28" viewBox="0 0 46 34" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="3">
      <path d="m8 24 15-5 6-12M23 19l15 5"/><circle cx="5" cy="25" r="3.5"/><circle cx="31" cy="5" r="3.5"/><circle cx="41" cy="25" r="3.5"/>
    </svg>
    <b>PremiseWire</b>
  </div>
  <span>Local inbox · Offline replay</span>
</header>
<main>
  <h1>Can a reply count twice?</h1>
  <p class="intro">Two workers deliver the same QA reply for build 29.
    Move build 30 or restart the receiver to see when the inbox records a decision.</p>
  <noscript>Enable JavaScript to explore the precomputed results.</noscript>
  <div class="tools">
    <h2 id="when">When does build 30 arrive?</h2>
    <div class="presets" role="group" aria-labelledby="when">
      <button data-before="0">Before both</button>
      <button data-before="1">Between</button>
      <button data-before="2">After both</button>
    </div>
  </div>
  <div class="panel">
    <div class="grid">
      <section aria-label="Event order">
        <ol class="timeline" id="timeline"></ol>
        <p class="help">Move events with the arrows. Select a row for details.</p>
      </section>
      <section class="result" aria-live="polite" aria-atomic="true">
        <div class="status"><span id="position"></span><span>Request qa-29</span></div>
        <h2 id="count"></h2>
        <p id="explanation"></p>
        <dl>
          <div><dt>Recorded at</dt><dd id="saved"></dd></div>
          <div><dt>Latest checkpoint</dt><dd id="head"></dd></div>
          <div><dt>Reply at this step</dt><dd id="freshness"></dd></div>
        </dl>
      </section>
    </div>
    <details>
      <summary>Inspect the records for this step</summary>
      <p class="help">Each worker submits the same reply. A separate check compares it with the latest evidence at every step.</p>
      <pre tabindex="0" aria-label="Records as JSON" id="payload"></pre>
    </details>
  </div>
</main>
<footer>Offline simulation of 24 orders using synthetic builds. Each restart reopens the same SQLite file. No external action runs.</footer>
<script type="application/json" id="records">__RECORDS__</script>
<script>
"use strict";
const get = id => document.getElementById(id);
const {reply, checks, orders} = JSON.parse(get("records").textContent);
const names = {a:"Worker A", b:"Worker B", u:"Build 30", r:"Restart"};
const tags = {u:"Published", r:"Reopened", stale:"Stale", duplicate:"Duplicate", recorded:"Recorded"};
const presets = document.querySelectorAll("[data-before]");
let order = "aurb", index = 3;

function describe(event, step, fresh) {
  const done = step.request.completion;
  if (event === "r") return done ?
    "The receiver reopened the database and found the original completion. A retry cannot add a second one." :
    "The receiver reopened the database. The request is still pending and the original review is intact.";
  if (event === "u") return "Build 30 passed, replacing the failed build 29. A separate device test keeps QA positive, but the evidence changed. " +
    (done ? "The earlier record stays on file." : "The old reply is now stale.");
  if (step.result.outcome === "recorded") return names[event] +
    " delivered first. The receipt matched build 29, so the inbox recorded the reply and its checkpoint together.";
  if (step.result.outcome === "duplicate") return names[event] +
    " retried a completed request. " + (fresh ?
    "The evidence still matches, but the inbox keeps a single record." :
    "The inbox kept the original record. Its evidence is too old for build 30.");
  return names[event] + " cited build 29 after build 30 arrived. The recommendation still says “refresh”, but its evidence changed. The request stays pending.";
}

function draw() {
  const steps = orders[order], step = steps[index], done = step.request.completion;
  const check = checks[step.checkpoint.snapshot];
  const deliveries = order.split("u")[0].replace("r", "").length;
  for (const button of presets) button.setAttribute("aria-pressed", +button.dataset.before === deliveries);
  get("timeline").replaceChildren();
  steps.forEach((record, i) => {
    const event = order[i], label = names[event], outcome = record.result?.outcome || event;
    const row = document.createElement("li");
    row.className = i === index ? "row selected" : "row";
    row.innerHTML = '<button class="event"><span class="step"></span><span></span><span class="tag"></span></button><div class="controls"></div>';
    const target = row.firstChild;
    target.setAttribute("aria-pressed", i === index);
    target.children[0].textContent = i+1;
    target.children[1].textContent = label;
    target.children[2].textContent = tags[outcome];
    target.children[2].dataset.outcome = outcome;
    target.onclick = () => {index = i; draw(); get("timeline").children[i].firstChild.focus()};
    for (const shift of [-1,1]) {
      const move = document.createElement("button");
      const up = shift === -1, j = i+shift;
      move.setAttribute("aria-label", "Move " + label + (up ? " up" : " down"));
      move.disabled = j < 0 || j >= steps.length;
      move.innerHTML = '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 18 18" stroke="currentColor" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M9 3v12M4 8l5-5 5 5"/></svg>';
      if (!up) move.firstChild.style.transform = "rotate(180deg)";
      move.onclick = () => {
        const list = [...order];
        [list[i],list[j]] = [list[j],list[i]];
        order = list.join("");
        index = steps.length-1;
        draw();
        const controls = get("timeline").children[j].lastChild.children;
        const next = controls[up ? 0 : 1];
        (next.disabled ? controls[up ? 1 : 0] : next).focus();
      };
      row.lastChild.append(move);
    }
    get("timeline").append(row);
  });
  get("position").textContent = "After step " + (index+1) + " of 4";
  get("count").textContent = done ? "1 local completion" : "0 local completions";
  get("explanation").textContent = describe(order[index], step, check.current);
  get("saved").textContent = done ? "Build 29 · Rev " + done.revision : "Pending";
  get("head").textContent = (check.current ? "Build 29" : "Build 30") + " · Rev " + step.checkpoint.revision;
  get("freshness").textContent = check.current ? "Current" : "Stale";
  get("freshness").dataset.fresh = check.current;
  get("payload").textContent = JSON.stringify({reply, ...step, check}, null, 2);
}
// Changing the build timing leaves the worker and restart sequence intact.
for (const button of presets) button.onclick = () => {
  const events = [...order.replace("u", "")];
  const workers = events.map((event, i) => event === "r" ? -1 : i).filter(i => i >= 0);
  const before = +button.dataset.before;
  events.splice(before ? workers[before-1] + 1 : workers[0], 0, "u");
  order = events.join("");
  index = events.length - 1;
  draw();
};
draw();
</script>
</body>
</html>"""


if __name__ == "__main__":
    print(render())
