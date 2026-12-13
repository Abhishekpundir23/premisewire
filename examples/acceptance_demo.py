"""An offline replay of the gap between reading a decision and recording it."""

import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import AcceptanceLog, ReplyInbox, canonical, issue_reply, verify_reply

_KEY = "withdraw-29"
_ROUTE = {"authority": "builds", "destination": "desk"}


def _write_separately(check):
    """Ordinary application write based on a check that has already returned."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE decisions(request TEXT PRIMARY KEY, action TEXT NOT NULL)")
        if check["current"]:
            with db:
                db.execute(
                    "INSERT INTO decisions VALUES (?, ?)",
                    (check["request"], check["issued_action"]),
                )
        return db.execute("SELECT count(*) FROM decisions").fetchone()[0]


def _archive(root, box, review, accepted, revision, lose_ack):
    """Replay either successful delivery or a retry after the first acknowledgement is lost."""
    log = AcceptanceLog(root / "desk.sqlite")
    trusted = dict(**review, **_ROUTE, accepted=accepted, revision=revision)
    record = box.acceptance(_KEY)
    result = log.record(canonical(record).encode(), **trusted)
    delivery = {"first": result}
    if lose_ack:
        # Reopen both services. The authority discovers the unconfirmed ID and
        # sends exactly the same historical record even if its head has changed.
        box = ReplyInbox(root / "authority.sqlite")
        log = AcceptanceLog(root / "desk.sqlite")
        pending = box.unconfirmed()
        delivery["reopened"] = pending
        key = pending["requests"][0]["request"]
        result = log.record(canonical(box.acceptance(key)).encode(), **trusted)
        delivery["retry"] = result
    delivery["confirmation"] = box.confirm(canonical(result["ack"]).encode(), request=_KEY)
    delivery["saved"] = log.get(_KEY, **_ROUTE)
    delivery["remaining"] = box.unconfirmed()
    return delivery


def _trial(root, review, reply, update, timing, lose_ack):
    box = ReplyInbox(root / "authority.sqlite")
    source, missing = review["reviewed"], ()
    box.publish(source, expected_revision=0)
    box.register(**review, authority=_ROUTE["authority"], archive=_ROUTE["destination"])

    def check():
        return verify_reply(reply, **review, latest=source, unavailable=missing)

    def publish():
        nonlocal source, missing
        source, missing = update
        box.publish(source, expected_revision=1, unavailable=missing)

    first = check()
    if timing == "before":
        publish()
    second = check()
    if timing == "gap":
        publish()

    # Use the same publication order in both paths. Only the authority rechecks
    # the evidence in the transaction that saves its own decision.
    accepted = source
    revision = box.checkpoint()["revision"]
    written = _write_separately(second)
    decision = box.deliver(reply, request=_KEY)
    at_write = check()
    if timing == "after":
        publish()
    now = check()
    outstanding = box.unconfirmed()
    archive = None
    if decision["acceptance"] is not None:
        archive = _archive(root, box, review, accepted, revision, lose_ack)
    return {
        "first": first,
        "second": second,
        "written": written,
        "decision": decision,
        "at_write": at_write,
        "now": now,
        "outstanding": outstanding,
        "archive": archive,
    }


def records():
    """Generate each event order in isolation with two independent archive outcomes."""
    root = Path(__file__).parent / "network"
    before, failed, passed = (
        (root / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
    )
    guide = failed.replace(
        "\nnode support ", '\neditor:3 - editor:1 "Revising guide"\n\nnode support ', 1
    )
    review = dict(before=before, reviewed=failed, node="release", request=_KEY)
    reply = issue_reply(**review)
    updates = {"build": (passed, ()), "guide": (guide, ()), "missing": (failed, ("build",))}
    cases = {}
    for name, update in updates.items():
        for timing in ("before", "gap", "after"):
            with TemporaryDirectory() as directory:
                trial = _trial(Path(directory), review, reply, update, timing, False)
            if trial["archive"] is not None:
                with TemporaryDirectory() as directory:
                    loss = _trial(Path(directory), review, reply, update, timing, True)
                trial["recovery"] = loss["archive"]
            cases[f"{name}-{timing}"] = trial
    return {"reply": reply, "cases": cases}


def render():
    return _PAGE.replace("__RECORDS__", canonical(records()).replace("<", "\\u003c"))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>The acceptance window · PremiseWire</title>
<style>
:root {
  --ink:#122f30; --muted:#496661; --line:#d3e1db; --teal:#006453;
  font:15px/1.48 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  color:var(--ink); background:#f5f8f6; font-variant-numeric:tabular-nums
}
* {box-sizing:border-box}
body {margin:auto; max-width:1070px; padding:0 26px 24px}
h1,h2,p,pre {margin:0}
header,.brand,.controls,.timing,.archive,.switch,.row {display:flex; align-items:center}
header,.controls,.archive,.row {justify-content:space-between}
header {height:62px; color:var(--muted); font-size:14px; border-bottom:1px solid var(--line)}
.brand {color:var(--teal); gap:9px}
.brand b {color:var(--ink); font-size:19px; letter-spacing:-.04em}
h1 {font-size:clamp(29px,4vw,44px); letter-spacing:-.045em; line-height:1.1; margin:21px 0 7px}
.intro {max-width:750px; font-size:17px; color:var(--muted)}
.controls {gap:20px; margin:17px 0 16px}
.controls label,.controls p {font-weight:600; margin-bottom:6px; display:block}
.change {flex:1}
.timing {gap:6px}
button,select {font:inherit; color:inherit; background:white; border:1px solid #b8ccc7;
  cursor:pointer; border-radius:8px; padding:9px 13px; height:42px}
button {font-weight:600}
select {width:100%}
:focus-visible {outline:3px solid #2167b4; outline-offset:2px}
button:hover,select:hover {background:#edf6f3}
button[aria-pressed=true] {color:white; background:var(--teal); border-color:var(--teal)}
.panel {background:white; border:1px solid var(--line); border-radius:15px}
.timeline {display:grid; grid-template-columns:repeat(4,minmax(0,1fr));
  padding:18px 20px 15px; border-radius:14px 14px 0 0; background:#143e3b; color:white}
.stage {position:relative; text-align:center}
.stage span,.stage b {display:block}
.stage span {font-size:14px; font-weight:550; color:#c4dbd6}
.stage b {font-size:17px; letter-spacing:-.02em}
.stage i {display:block; height:13px; width:13px; margin:11px auto;
  border:3px solid #143e3b; border-radius:50%; outline:1px solid currentColor;
  color:#88e9cd; background:currentColor}
.stage:not(:first-child)::before {position:absolute; content:""; left:calc(-50% + 11px);
  top:36px; width:calc(100% - 22px); border-top:1px solid #789892}
.stage.changed::before {border-top:2px dashed #ffcc89; top:35px}
.stage.changed i,.stage.changed b {color:#ffcc89}
.copy {padding:17px 23px 15px}
h2 {font-size:21px; line-height:1.25; letter-spacing:-.03em}
#story,#delivery {color:var(--muted); margin-top:6px}
.comparison {display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); margin-top:14px; gap:13px}
.method {padding:12px 14px; border:1px solid var(--line); border-radius:10px}
.row {gap:8px}
.row b {font-size:16px; letter-spacing:-.02em}
.badge {font-size:13px; font-weight:600; padding:3px 8px; border-radius:6px; white-space:nowrap;
  background:#dff4ec; color:#006453}
.badge[data-tone=risk] {color:#962642; background:#ffe6ec}
.badge[data-tone=stop] {color:#854405; background:#fff0d8}
.method p {font-size:14px; color:var(--muted); margin-top:7px}
.replay,details {padding:14px 23px; border-top:1px solid var(--line)}
.archive h2 {font-size:17px}
.switch {gap:7px; font-size:14px; color:var(--teal); font-weight:600; cursor:pointer}
.switch:has(:disabled) {cursor:default; color:var(--muted); opacity:.65}
input {width:17px; height:17px; margin:0; accent-color:var(--teal)}
#delivery {font-size:14px}
summary {cursor:pointer; font-weight:600; color:var(--teal)}
pre {margin-top:12px; padding:15px; color:#e4f7f2; background:#143e3b;
  font:13px/1.5 ui-monospace,"SFMono-Regular",Consolas,monospace;
  white-space:pre-wrap; overflow-wrap:anywhere; max-height:360px; overflow:auto; border-radius:9px}
footer {margin-top:12px; color:var(--muted); font-size:13px}
@media(max-width:890px) {
  body {padding-inline:16px}
  .controls {gap:12px}
  button,select {padding:7px 8px}
  .timeline {padding-inline:8px}
  .stage b {font-size:16px}
  .copy,.replay,details {padding-inline:15px}
  .method {padding:10px}
  .row b {font-size:15px}
  .badge {font-size:12px}
}
@media(max-width:770px) {
  header {height:50px; font-size:12px}
  .brand {gap:5px}
  .brand b {font-size:17px}
  .brand svg {width:26px}
  h1 {margin-top:16px}
  .intro {font-size:15px}
  .controls {display:block; margin:12px 0}
  .when {margin-top:10px}
  .controls label,.controls p {font-size:14px; margin-bottom:4px}
  select {font-size:16px; height:39px}
  button {flex:1; font-size:14px; padding:5px; line-height:1.2; height:46px}
  .comparison {grid-template-columns:1fr; gap:8px; margin-top:11px}
  .method p {margin-top:4px}
  .timeline {padding:13px 5px}
  .stage span {font-size:12px; line-height:18px}
  .stage:not(:first-child)::before {top:33px}
  .stage.changed::before {top:32px}
  .stage i {margin:9px auto}
  .stage b {font-size:14px}
  .copy,.replay,details {padding:13px}
  h2 {font-size:19px}
  #story {font-size:14px}
}
@media(max-width:540px) {
  body {padding-inline:10px}
  h1 {font-size:clamp(25px,7vw,29px)}
  .stage b {font-size:13px; line-height:1.3; margin:auto; max-width:68px}
  .stage span {font-size:11px}
  .method p,#delivery {font-size:13px}
  .switch {font-size:13px}
  .archive h2 {font-size:16px}
  .timing {gap:5px; align-items:stretch}
  .timing button {height:auto; min-height:47px}
  .replay,.copy,details {padding:12px 10px}
}
@media(max-width:370px) {
  header {font-size:11px}
  .brand b {font-size:15px}
  h1 {font-size:23px}
  .stage span {font-size:10px}
  .stage b {font-size:12px}
  button {font-size:13px}
  .row b {font-size:14px}
  .archive {display:block}
  .switch {margin:7px 0}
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
  <span>Acceptance · Offline replay</span>
</header>
<main>
  <h1>Is a second check enough?</h1>
  <p class="intro">Build 29 failed, so a reviewer asks to withdraw a release approval. Move the next update
    across the timeline and compare what two services would save.</p>
  <noscript>Enable JavaScript to explore these precomputed local results.</noscript>
  <div class="controls">
    <div class="change">
      <label for="update">What changes?</label>
      <select id="update">
        <option value="build">Build 30 passes</option>
        <option value="guide">A user guide changes</option>
        <option value="missing">Build report missing</option>
      </select>
    </div>
    <div class="when">
      <p id="timing">When does it happen?</p>
      <div role="group" aria-labelledby="timing" class="timing">
        <button data-time="before">Before the second check</button>
        <button data-time="gap">Between check and write</button>
        <button data-time="after">After the write</button>
      </div>
    </div>
  </div>
  <div class="panel">
    <section aria-live="polite" aria-atomic="true">
      <div class="timeline">
        <div class="stage"><span>First check</span><i></i><b id="first"></b></div>
        <div class="stage"><span>Second check</span><i></i><b id="second"></b></div>
        <div class="stage"><span>Decision</span><i></i><b id="at_write"></b></div>
        <div class="stage"><span id="last">Delivery</span><i></i><b id="now"></b></div>
      </div>
      <div class="copy">
        <h2 id="headline"></h2>
        <p id="story"></p>
        <div class="comparison">
          <div class="method">
            <div class="row"><b>Check twice, then write</b><span id="ordinary" class="badge"></span></div>
            <p id="separate"></p>
          </div>
          <div class="method">
            <div class="row"><b>Decide at the authority</b><span id="authority" class="badge"></span></div>
            <p id="together"></p>
          </div>
        </div>
      </div>
    </section>
    <section class="replay">
      <div class="archive">
        <h2>Historical archive</h2>
        <label class="switch"><input type="checkbox" id="loss"> Lose confirmation</label>
      </div>
      <p id="delivery" aria-live="polite"></p>
    </section>
    <details>
      <summary>Inspect the replay records</summary>
      <pre tabindex="0" id="payload" aria-label="Checks, decision and archival in JSON"></pre>
    </details>
  </div>
</main>
<footer>Offline simulation with synthetic builds and local SQLite files. The authority coordinates updates and acceptance in one database. A remote release action would need its own safeguards. No release runs here.</footer>
<script type="application/json" id="records">__RECORDS__</script>
<script>
"use strict";
const get = id => document.getElementById(id);
const {reply, cases} = JSON.parse(get("records").textContent);
const buttons = [...document.querySelectorAll("[data-time]")];
let timing = "gap";

function describe(update) {
  if (update === "guide") return ["The guide edit can pass",
    "The user guide changes the network snapshot. The release decision depends on the build and the signed package, so the withdrawal still holds."];
  const build = update === "build";
  if (timing === "before") return ["Both checks catch the change",
    build ? "The second check sees that build 30 passed. Both services set the original withdrawal aside." :
      "The report disappears before the second check. Both services wait for evidence before recording a decision."];
  if (timing === "gap") return ["An update slips between the check and the write",
    (build ? "Build 30 passes" : "The build report disappears") +
    " after the second check returns. The authority checks the evidence and saves its decision in one transaction."];
  return ["Valid at acceptance, different at delivery",
    "Both services recorded a valid withdrawal for build 29. " +
    (build ? "Build 30 passed before the archive received it. The release now needs a fresh review." :
      "By delivery the build report is missing. Restoring the report is necessary for a new decision.")];
}
function badge(id, label, tone) {
  get(id).textContent = label;
  get(id).dataset.tone = tone;
}
function draw() {
  const update = get("update").value;
  const {archive, recovery, ...trial} = cases[update + "-" + timing];
  const {written, decision, at_write, second, now} = trial;
  for (const button of buttons) button.setAttribute("aria-pressed", button.dataset.time === timing);
  const changed = {build:"Build 30 passed", guide:"Guide edited", missing:"Report missing"}[update];
  let previous = trial.first.latest_snapshot;
  for (const id of ["first", "second", "at_write", "now"]) {
    const check = trial[id];
    get(id).textContent = check.same_snapshot ? "Build 29 failed" : changed;
    get(id).parentNode.classList.toggle("changed", previous !== check.latest_snapshot);
    previous = check.latest_snapshot;
  }
  const [headline, story] = describe(update);
  get("headline").textContent = headline;
  get("story").textContent = story;
  get("last").textContent = archive ? "Delivery" : "Later view";
  get("authority").dataset.outcome = decision.outcome;
  const noWrite = second.state === "blocked" ? "Blocked" : "Withheld";
  if (written && !at_write.current) {
    badge("ordinary", at_write.state === "blocked" ? "Missing proof" : "Stale write", "risk");
    get("separate").textContent = "The service wrote the withdrawal using the earlier answer. It did not check again inside the write.";
  } else if (written) {
    badge("ordinary", "Recorded", "ok");
    get("separate").textContent = "The second check still matched the release evidence when the service wrote the decision.";
  } else {
    badge("ordinary", noWrite, "stop");
    get("separate").textContent = "The second check stopped the service from writing the withdrawal.";
  }
  if (decision.acceptance) {
    badge("authority", "Recorded", "ok");
    get("together").textContent = "The authority accepted the withdrawal at revision " +
      decision.revision + " and queued that exact record for delivery.";
  } else {
    badge("authority", decision.outcome === "blocked" ? "Blocked" : "Withheld", "stop");
    get("together").textContent = "The authority saw the change inside the transaction. It left the request open without saving the withdrawal.";
  }
  const loss = get("loss");
  loss.disabled = !archive;
  if (!archive) loss.checked = false;
  const selected = loss.checked ? recovery : archive;
  if (!selected) {
    get("delivery").textContent = "There is no record to deliver. Choose “After the write” to explore recovery from a lost confirmation.";
  } else {
    const result = selected.retry ? "The archive saved one record, but its confirmation was lost. Both services reopened. The archive recognized the retry and confirmed the same record." :
      "The archive verified the accepted revision and confirmed one record.";
    get("delivery").textContent = result + (now.current ?
      " The release evidence still matches." : " The record documents a past decision only.");
  }
  get("payload").textContent = JSON.stringify({reply, ...trial, archive:selected}, null, 2);
}
buttons.forEach(button => button.onclick = () => {timing = button.dataset.time; draw()});
get("update").onchange = get("loss").onchange = draw;
draw();
</script>
</body>
</html>"""


if __name__ == "__main__":
    print(render())
