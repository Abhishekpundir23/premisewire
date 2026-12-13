"""Render a standalone replay of a sender and a release desk losing their connection."""

from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import ReplyInbox, canonical, issue_reply, verify_reply

_REQUEST = "review-1"


def _run(directory, review, reply, latest, interruption, update, visibility):
    """Run one fixed event order against two independent, local SQLite files."""
    paths = directory / "sender.sqlite", directory / "desk.sqlite"
    sender, desk = map(ReplyInbox, paths)
    for store in (sender, desk):
        store.publish(review["reviewed"], expected_revision=0)
    sender.register(**review, notify="desk")
    desk.register(**review, receive="desk")
    steps = []

    def snapshot(**event):
        steps.append(
            {
                "event": event,
                "sender": sender.checkpoint(),
                "desk": desk.checkpoint(),
                "outbox": sender.outbox(),
                "recipient": desk.status(_REQUEST),
            }
        )

    def advance():
        sender.publish(latest, expected_revision=1)
        if visibility == "seen":
            desk.publish(latest, expected_revision=1)

    def transmit(prepared):
        # Publish after the last sender check and before the first actual arrival.
        wire = canonical(prepared["notice"]).encode()
        if update == "flight" and sender.checkpoint()["revision"] == 1:
            advance()
        return desk.receive_notice(wire, request=_REQUEST)

    snapshot(delivery=sender.deliver(reply, request=_REQUEST))
    if interruption == "after":
        prepared = sender.prepare_notice(_REQUEST)
        snapshot(prepared=prepared, arrival=transmit(prepared))
    else:
        snapshot()

    # Preserve only the files. Any acknowledgement on the first attempt was lost.
    sender, desk = map(ReplyInbox, paths)
    if update == "outage":
        advance()
    snapshot()

    prepared = sender.prepare_notice(_REQUEST)
    if prepared["state"] == "ready":
        arrival = transmit(prepared)
        snapshot(prepared=prepared, arrival=arrival)
        ack = arrival["ack"]
    else:
        ack = desk.notice_ack(_REQUEST)
        snapshot(prepared=prepared, lookup=ack)
    outcome = None
    if ack is not None:
        outcome = sender.acknowledge(canonical(ack).encode(), request=_REQUEST)
    snapshot(acknowledgement=outcome)
    return steps


def records():
    """Compute ten interruption scenarios and independent checks at both checkpoints."""
    root = Path(__file__).parent / "network"
    before, reviewed, latest = (
        (root / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
    )
    review = dict(before=before, reviewed=reviewed, node="release", request=_REQUEST)
    reply = issue_reply(**review)
    checks = {}
    for source in (reviewed, latest):
        check = verify_reply(reply, latest=source, **review)
        checks[check["latest_snapshot"]] = check
    cases = {}
    for interruption in ("before", "after"):
        for update in ("none", "outage", "flight"):
            for visibility in ("seen",) if update == "none" else ("seen", "delayed"):
                key = f"{interruption}-{update}-{visibility}"
                with TemporaryDirectory() as directory:
                    cases[key] = _run(
                        Path(directory), review, reply, latest, interruption, update, visibility
                    )
    return {"reply": reply, "checks": checks, "cases": cases}


def render():
    """Keep the histories, files and any network activity out of the browser."""
    return _PAGE.replace("__RECORDS__", canonical(records()).replace("<", "\\u003c"))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Recover a handoff · PremiseWire</title>
<style>
:root {
  --ink:#122f30; --muted:#486763; --line:#d4e1dc; --teal:#006453;
  font:15px/1.48 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  background:#f5f8f6; color:var(--ink); font-variant-numeric:tabular-nums
}
* {box-sizing:border-box}
body {max-width:1070px; margin:auto; padding:0 24px 24px}
h1,h2,p,ol,pre {margin:0}
header,.brand,nav,.controls,.summary,.counter {display:flex; align-items:center}
header,nav,.summary {justify-content:space-between}
header {height:64px; border-bottom:1px solid var(--line); color:var(--muted); font-size:14px}
.brand {gap:9px; color:var(--teal)}
.brand b {font-size:19px; letter-spacing:-.04em; color:var(--ink)}
h1 {margin:24px 0 8px; font-size:clamp(29px,4vw,44px); letter-spacing:-.045em; line-height:1.1}
.intro {font-size:17px; color:var(--muted); max-width:780px}
form,.route {display:grid; grid-template-columns:1fr 1fr 1fr; gap:16px}
form {margin:19px 0 17px}
label {font-weight:600}
select,button {font:inherit; color:inherit; cursor:pointer; border:1px solid #b8ccc7;
  background:white; border-radius:8px}
select {display:block; width:100%; padding:10px; margin-top:6px; font-weight:450}
select:disabled,button:disabled {opacity:.55; cursor:default}
select:focus-visible,button:focus-visible,summary:focus-visible {outline:3px solid #2167b4;
  outline-offset:2px}
.panel {border-radius:15px; border:1px solid var(--line); background:white}
nav {padding:14px 20px; gap:14px}
ol {list-style:none; padding:0; display:flex; gap:6px}
button {padding:8px 12px; font-size:14px; font-weight:600}
button:enabled:hover,select:enabled:hover {background:#edf6f3}
ol button {border-color:transparent; color:var(--muted)}
ol button[aria-current=step] {color:white; background:var(--teal)}
.controls {gap:7px}
.route {background:#143e3b; color:#fff; grid-template-columns:1fr .8fr 1fr; gap:16px;
  margin:0 18px; border-radius:12px; padding:20px 26px; text-align:center; align-items:center}
.role {font-weight:550; color:#bbd9d2; font-size:14px}
.metric {margin:3px 0 4px; font-size:clamp(20px,2.75vw,28px); line-height:1.2; font-weight:650;
  letter-spacing:-.035em}
.check {font-size:14px; color:#8defce}
.check span + span::before {content:" · "}
.check[data-state=stale],#wire[data-state=lost] {color:#ffcb8e}
#wire {font-weight:600; font-size:14px; color:#a1f1d8}
#wire svg {width:100%; height:30px; display:block}
#wire path {fill:none; stroke:currentColor; stroke-width:2.4; stroke-linecap:round;
  stroke-linejoin:round}
.description {padding:19px 25px}
.counter {gap:14px; font-size:13px; color:var(--muted)}
h2 {font-size:22px; letter-spacing:-.03em; line-height:1.25}
#explain {margin-top:6px; color:var(--muted); min-height:3em}
details {border-top:1px solid var(--line); padding:14px 25px}
summary {cursor:pointer; font-weight:600; color:var(--teal)}
pre {margin-top:12px; padding:15px; font:13px/1.5 ui-monospace,"SFMono-Regular",Consolas,monospace;
  background:#133b39; color:#e4f7f2; border-radius:9px; overflow:auto; white-space:pre-wrap;
  overflow-wrap:anywhere; max-height:360px}
.help,footer {font-size:13px; color:var(--muted); margin-top:11px}
@media(max-width:850px) {
  body {padding-inline:16px}
  nav {padding-inline:12px; gap:8px}
  ol {gap:3px}
  button {padding:8px}
  .route {gap:7px; padding:20px 10px; margin-inline:12px}
  .description,details {padding-inline:19px}
  form {gap:10px}
  label {font-size:14px}
}
@media(max-width:710px) {
  header {height:50px; font-size:12px}
  .brand {gap:5px}
  .brand b {font-size:17px}
  .brand svg {width:26px}
  h1 {margin-top:17px}
  .intro {font-size:15px}
  form {grid-template-columns:1fr; gap:7px; margin:15px 0}
  label {display:flex; align-items:center; justify-content:space-between; gap:5px}
  select {width:58%; margin:0; padding:7px 5px; font-size:16px}
  nav {display:block; padding:9px}
  ol {justify-content:space-between}
  ol button {padding:8px 6px; font-size:13px}
  .controls {display:none}
  .route {margin-inline:9px; padding:16px 6px; grid-template-columns:1fr .7fr 1fr; gap:4px}
  .role,.check,#wire {font-size:12px}
  .metric {font-size:18px}
  .summary {display:block}
  h2 {font-size:20px}
  .counter {margin-top:5px}
  .description,details {padding:13px 15px}
  #explain {min-height:0; font-size:14px}
}
@media(max-width:450px) {
  body {padding-inline:10px}
  .metric {font-size:16px}
  .check span {display:block}
  .check span + span::before {content:""}
  ol button {padding:7px 4px}
  .route {grid-template-columns:1fr .68fr 1fr}
}
@media(max-width:370px) {
  header {font-size:11px}
  .brand b {font-size:15px}
  h1 {font-size:26px}
  label,ol button {font-size:12px}
  ol button {padding-inline:2px}
  .metric {font-size:15px}
  .role,.check,#wire {font-size:11px}
  .description,details {padding-inline:11px}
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
  <span>Two services · Offline replay</span>
</header>
<main>
  <h1>Did the release desk get the message?</h1>
  <p class="intro">Build 29 failed, so the sender wants to withdraw its release approval.
    Break the connection and change when the desk learns that build 30 passed.</p>
  <noscript>Enable JavaScript to explore the precomputed replay.</noscript>
  <form aria-label="Replay conditions">
    <label>Connection drops
      <select id="interruption">
        <option value="before">Before sending</option>
        <option value="after" selected>After arrival</option>
      </select>
    </label>
    <label>Build 30 passes
      <select id="update">
        <option value="none">No update</option>
        <option value="outage" selected>During the outage</option>
        <option value="flight">In transit</option>
      </select>
    </label>
    <label>Desk learns of it
      <select id="visibility">
        <option value="seen">Immediately</option>
        <option value="delayed">Later</option>
      </select>
    </label>
  </form>
  <div class="panel">
    <nav aria-label="Replay steps">
      <ol>
        <li><button>Queue</button></li>
        <li><button>Outage</button></li>
        <li><button>Reopen</button></li>
        <li><button>Recover</button></li>
        <li><button>Result</button></li>
      </ol>
      <div class="controls"><button id="prev">← Back</button><button id="next">Next →</button></div>
    </nav>
    <div aria-live="polite" aria-atomic="true">
      <div class="route">
        <div>
          <p class="role">Sender outbox</p>
          <p class="metric" id="queue"></p>
          <p id="sender" class="check"><span></span><span></span></p>
        </div>
        <div id="wire">
          <svg aria-hidden="true" viewBox="0 0 180 32">
            <path id="line" d=""/>
          </svg>
          <span id="signal"></span>
        </div>
        <div>
          <p class="role">Release desk</p>
          <p class="metric" id="count"></p>
          <p id="desk" class="check"><span></span><span></span></p>
        </div>
      </div>
      <section class="description">
        <div class="summary">
          <h2 id="heading"></h2>
          <div class="counter"><span id="sent"></span><span id="position"></span></div>
        </div>
        <p id="explain"></p>
      </section>
    </div>
    <details>
      <summary>Inspect both local records</summary>
      <p class="help">The checks compare the original withdrawal with each service’s own evidence.
        The request at the desk keeps its first result even when a newer build changes the recommendation.</p>
      <pre tabindex="0" aria-label="Step records in JSON" id="payload"></pre>
    </details>
  </div>
</main>
<footer>Offline simulation with two SQLite files. Both services trust the connection and keep the request ID.
  Confirmation covers the desk’s local record only. No external release action runs.</footer>
<script type="application/json" id="records">__RECORDS__</script>
<script>
"use strict";
const get = id => document.getElementById(id);
const {reply, checks, cases} = JSON.parse(get("records").textContent);
const buttons = [...document.querySelectorAll("nav ol button")];
let index = 4;
const paths = {
  lost:"M8 16H72 M108 16H172 M81 7L99 25 M81 25L99 7",
  send:"M8 16H172 M162 6L172 16 162 26",
  ack:"M172 16H8 M18 6L8 16 18 26",
  hold:"M8 16H68 M112 16H172 M85 9V23 M95 9V23"
};

function explain(steps, lagging) {
  const first = steps[1].event.arrival, retry = steps[3].event;
  if (index === 0) return ["hold", "Queued", "The sender saves a withdrawal",
    "One local write saves the decision and queues a notice for the desk. Both services have the same review ID and the failed build 29."];
  if (index === 1) {
    if (!first) return ["lost", "Offline", "The connection drops before sending",
      "The notice is still in the outbox. The desk has the agreed request ID but has received no decision."];
    if (first.outcome === "stale") return ["lost", "Offline", "The desk rejects the old evidence",
      "Build 30 passed in transit. The desk already knows, so it refuses to record the withdrawal. The connection drops with nothing to confirm."];
    return ["lost", "Reply lost", "The desk saves the notice, then the connection drops",
      (lagging ? "The desk missed build 30 and still trusts build 29. " : "Build 29 still supports withdrawal. ") +
      "The acknowledgement never reaches the sender. Its outbox stays open."];
  }
  if (index === 2) return ["hold", "Reopened", "Both services reopen their files",
    (steps[2].recipient.completion ? "The desk found one record. " : "The desk found no completion. ") +
    "The sender still sees one unconfirmed notice. " +
    (lagging ? "Only the sender knows that build 30 passed." :
      steps[2].sender.revision === 2 ? "Both sides now know that build 30 passed." : "Both sides still have build 29.")];
  if (index === 3) {
    if ("lookup" in retry) return ["hold", "Lookup", "The sender checks the desk’s records",
      "Build 30 made the withdrawal stale. The sender asks about the original request without sending it again. " +
      (retry.lookup ? "The desk returns its saved acknowledgement." : "The desk has no record to confirm.")];
    if (retry.arrival.outcome === "duplicate") return ["send", "Retry", "The desk recognizes the retry",
      "Build 29 still supports the notice. The desk finds the same request ID and returns its original acknowledgement without adding another record."];
    if (retry.arrival.outcome === "stale") return ["send", "Rejected", "The desk catches a change in transit",
      "The sender checked against build 29. Build 30 passed before the notice arrived. The desk already has the update, so it rejects the withdrawal."];
    return ["send", "Arrived", "The desk records its first notice",
      (lagging ? "Build 30 passed in transit, but the desk still checks against build 29. " : "The notice still matches build 29. ") +
      "The desk records the withdrawal and returns an acknowledgement."];
  }
  if (!steps[4].event.acknowledgement) return ["hold", "Held", "No withdrawal recorded",
    "The sender keeps the request open. Build 30 supersedes the withdrawal, and the desk has no earlier record to confirm. A new review needs a new ID."];
  if (lagging) return ["ack", "Confirmed", "The desk still trusts build 29",
    (get("update").value === "flight" ? "The desk recorded the withdrawal after build 30 passed. " :
      "The desk recorded the withdrawal before the outage. ") +
    "The sender recovered confirmation, but the desk cannot check evidence it has never seen."];
  if ("lookup" in retry) return ["ack", "Confirmed", "The sender recovers the lost acknowledgement",
    "The desk confirmed its earlier record. The sender closes the outbox without resending a stale withdrawal. Build 30 still requires a fresh review."];
  return ["ack", "Confirmed", first ? "Two arrivals, one record" : "The notice survives the interruption",
    (first ? "The desk kept the original record through the retry. " : "The desk received the notice after the restart. ") +
    "The sender closes its outbox only after matching the acknowledgement to this request."];
}

function draw() {
  const update = get("update").value;
  get("visibility").disabled = update === "none";
  const visibility = update === "none" ? "seen" : get("visibility").value;
  const steps = cases[[get("interruption").value, update, visibility].join("-")];
  const step = steps[index];
  const sender = checks[step.sender.snapshot], desk = checks[step.desk.snapshot];
  const [wire, label, heading, description] = explain(steps, sender.latest_snapshot !== desk.latest_snapshot);
  buttons.forEach((b,i) => b.setAttribute("aria-current", i === index ? "step" : "false"));
  get("prev").disabled = index === 0;
  get("next").disabled = index === steps.length-1;
  get("queue").textContent = step.outbox.requests.length ? "1 pending" : "Cleared";
  get("count").textContent = step.recipient.completion ? "1 record" : "0 records";
  for (const [name, check] of Object.entries({sender, desk})) {
    get(name).firstChild.textContent = check.current ? "Build 29" : "Build 30";
    get(name).lastChild.textContent = check.current ? "Notice current" : "Notice stale";
    get(name).dataset.state = check.state;
  }
  get("line").setAttribute("d", paths[wire]);
  get("wire").dataset.state = wire;
  get("signal").textContent = label;
  get("heading").textContent = heading;
  get("explain").textContent = description;
  const count = steps.slice(0,index+1).filter(s => s.event.arrival).length;
  get("sent").textContent = count + (count === 1 ? " notice sent" : " notices sent");
  get("position").textContent = "Step " + (index+1) + " of " + steps.length;
  get("payload").textContent = JSON.stringify({reply, ...step, checks:{sender, desk}}, null, 2);
}
buttons.forEach((button,i) => button.onclick = () => {index = i; draw()});
get("prev").onclick = () => {index--; draw()};
get("next").onclick = () => {index++; draw()};
for (const select of document.querySelectorAll("select")) select.onchange = draw;
draw();
</script>
</body>
</html>"""


if __name__ == "__main__":
    print(render())
