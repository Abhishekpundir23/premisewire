"""Compare four release-desk checks in a standalone, offline replay."""

from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import ReplyInbox, canonical, issue_checkpoint, issue_reply, verify_reply

_REQUEST = "review-1"
_SCOPES = ("local", "snapshot", "network", "dependencies")
# Each triple is the authority at consultation, the desk at arrival and the
# authoritative history at arrival. Only the simulation sees the final column.
_CASES = {
    "behind": ("passed", "failed", "passed"),
    "caught": ("passed", "passed", "passed"),
    "guide": ("guide", "failed", "guide"),
    "ahead": ("failed", "note", "note"),
    "fork": ("note", "other", "note"),
    "missing": ("failed", "offline", "failed"),
    "late": ("failed", "failed", "passed"),
    "aligned": ("failed", "failed", "failed"),
}


def _arrive(path, review, wire, scope, authority, desk, unavailable):
    receiver = ReplyInbox(path)
    receiver.publish(review["reviewed"], expected_revision=0)
    receiver.register(**review, receive="desk", guard=None if scope == "local" else scope)
    pin = encoded = None
    if scope != "local":
        pin = issue_checkpoint(authority, review["node"], scope=scope)
        encoded = canonical(pin).encode()
    receiver.publish(desk, expected_revision=1, unavailable=unavailable)
    result = receiver.receive_notice(wire, request=_REQUEST, checkpoint=encoded)
    return {
        "checkpoint": pin,
        "bytes": len(encoded) if encoded is not None else 0,
        "result": result,
        "saved": receiver.status(_REQUEST),
    }


def records():
    """Use the same notice for every trial, each with a fresh desk database."""
    root = Path(__file__).parent / "network"
    before, failed, passed = (
        (root / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
    )
    review = dict(before=before, reviewed=failed, node="release", request=_REQUEST)
    reply = issue_reply(**review)
    note = failed.replace("\nnode qa ", '\nci:4 + notes "Archive A"\n\nnode qa ', 1)
    histories = {
        "failed": failed,
        "passed": passed,
        "guide": failed.replace(
            "\nnode support ", '\neditor:3 - editor:1 "Revising guide"\n\nnode support ', 1
        ),
        "note": note,
        "other": note.replace("Archive A", "Archive B"),
        "offline": failed,
    }
    missing = {"offline": ["build"]}
    checks = {
        name: verify_reply(reply, **review, latest=source, unavailable=missing.get(name, ()))
        for name, source in histories.items()
    }
    cases = {}
    with TemporaryDirectory() as directory:
        sender = ReplyInbox(Path(directory) / "sender.sqlite")
        sender.publish(failed, expected_revision=0)
        sender.register(**review, notify="desk")
        sender.deliver(reply, request=_REQUEST)
        notice = sender.prepare_notice(_REQUEST)["notice"]
        wire = canonical(notice).encode()
        for key, (authority, desk, latest) in _CASES.items():
            results = {
                scope: _arrive(
                    Path(directory) / f"{key}-{scope}.sqlite",
                    review,
                    wire,
                    scope,
                    histories[authority],
                    histories[desk],
                    missing.get(desk, ()),
                )
                for scope in _SCOPES
            }
            cases[key] = {
                "authority": authority,
                "desk": desk,
                "latest": latest,
                "results": results,
            }
    return {"notice": notice, "checks": checks, "cases": cases}


def render():
    """Embed only the precomputed comparisons and small wire records."""
    return _PAGE.replace("__RECORDS__", canonical(records()).replace("<", "\\u003c"))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Should the release desk wait? · PremiseWire</title>
<style>
:root {
  font:15px/1.48 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  --ink:#122f30; --soft:#486763; --line:#d4e1dc; --teal:#006453;
  background:#f5f8f6; color:var(--ink); font-variant-numeric:tabular-nums
}
* {box-sizing:border-box}
body {max-width:1060px; margin:auto; padding:0 24px 24px}
h1,h2,p,pre {margin:0}
header,.brand,nav,.controls,.pick {display:flex; align-items:center}
header,nav {justify-content:space-between}
header {height:62px; border-bottom:1px solid var(--line); font-size:14px; color:var(--soft)}
.brand {color:var(--teal); gap:9px}
.brand b {font-size:19px; letter-spacing:-.04em; color:var(--ink)}
h1 {font-size:clamp(29px,4vw,43px); letter-spacing:-.045em; line-height:1.1; margin:22px 0 7px}
.intro {font-size:17px; max-width:795px; color:var(--soft)}
nav {margin:18px 0 14px; gap:9px}
.pick {gap:13px; font-weight:600}
.controls {gap:7px}
#position {font-size:14px; color:var(--soft); margin-right:6px}
select,button {font:inherit; border-radius:8px; background:white; color:inherit; cursor:pointer}
select,.controls button {border:1px solid #b8ccc7; padding:8px 12px}
#scenario {min-width:305px}
button {font-weight:600}
button:disabled {cursor:default; opacity:.5}
:focus-visible {outline:3px solid #2167b4; outline-offset:2px}
.controls button:enabled:hover,select:hover {background:#edf6f3}
button#next:enabled {background:var(--teal); border-color:var(--teal); color:white}
button#next:enabled:hover {background:#004c40}
.panel {border:1px solid var(--line); background:white; border-radius:15px}
.views {display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); padding:17px 0;
  background:#143e3b; color:#fff; border-radius:14px 14px 0 0}
.views div {padding:0 22px}
.views div+div {border-left:1px solid #436763}
.views b,.views span {display:block}
.views span {font-size:14px; color:#bcd9d2; font-weight:500}
.views b {font-size:20px; letter-spacing:-.025em; margin-top:4px}
.views .different b {color:#ffcf91}
.content {padding:17px 22px 14px}
h2 {font-size:21px; letter-spacing:-.03em; line-height:1.25}
#story {color:var(--soft); margin-top:5px}
table {margin:14px 0 0; border-collapse:collapse; width:100%; text-align:left; font-size:14px}
thead {background:#f0f6f3}
thead th {font-size:13px; font-weight:600; color:var(--soft)}
tbody tr {border-bottom:1px solid var(--line)}
tbody tr:last-child {border-bottom:none}
td,th {padding:8px 12px}
table :is(td,th):last-child {text-align:right; white-space:nowrap}
tbody th {font-weight:600}
tbody td:nth-child(3) {color:var(--soft)}
.badge {display:inline-block; font-size:13px; padding:3px 9px; border-radius:6px;
  color:#006453; background:#dff4ec; font-weight:600; white-space:nowrap}
[data-tone=wait] {color:#854405; background:#fff0d8}
[data-tone=risk] {color:#962642; background:#ffe6ec}
[data-tone=reject] {color:#244d89; background:#e7effc}
details {padding:14px 22px; border-top:1px solid var(--line)}
summary {font-weight:600; cursor:pointer; color:var(--teal)}
.help,footer {color:var(--soft); font-size:13px; margin-top:11px}
#method {margin:10px 0 0 6px}
pre {margin:12px 0 0; padding:15px; background:#143e3b; color:#e4f7f2;
  font:13px/1.5 ui-monospace,"SFMono-Regular",Consolas,monospace; white-space:pre-wrap;
  overflow-wrap:anywhere; max-height:350px; overflow:auto; border-radius:9px}
@media(max-width:860px) {
  body {padding-inline:16px}
  .views div,.content,details {padding-inline:16px}
  .views b {font-size:18px}
  td,th {padding:8px}
}
@media(max-width:735px) {
  body {padding-inline:12px}
  header {height:51px; font-size:12px}
  .brand {gap:5px}
  .brand b {font-size:17px}
  .brand svg {width:26px}
  h1 {font-size:clamp(24px,7vw,29px); margin-top:16px}
  .intro {font-size:15px}
  nav {margin:12px 0; display:block}
  .pick {gap:8px}
  .pick label {position:absolute; width:1px; height:1px; overflow:hidden}
  #scenario {font-size:16px; width:100%; min-width:0}
  .controls {margin-top:7px}
  #position {margin-right:auto}
  .controls button {padding:6px 14px}
  .views {padding:13px 0}
  .views div {padding-inline:9px}
  .views span {font-size:12px}
  .views b {font-size:15px; line-height:1.25}
  .content,details {padding:13px}
  h2 {font-size:19px}
  #story {font-size:14px}
  table {font-size:13px}
  td,th {padding:7px 5px}
  .badge {font-size:12px; padding:3px 6px}
}
@media(max-width:570px) {
  .views {display:block; padding:9px 13px}
  .views div {display:flex; align-items:center; justify-content:space-between; padding:4px 0}
  .views div+div {border:0}
  .views b {margin:0}
  .views span {font-size:13px}
  tr {display:grid; grid-template-columns:1fr auto 54px; align-items:center; gap:3px}
  table,thead,tbody {display:block}
  th,td {padding:0}
  thead tr {padding:7px 5px}
  tbody tr {padding:8px 5px}
  tbody td:nth-child(3) {grid-row:2; grid-column:1/-1; font-size:12px}
  thead th:nth-child(3) {position:absolute; width:1px; height:1px; overflow:hidden}
  thead th:nth-child(2) {text-align:right; padding-right:8px}
  .badge {padding:3px 6px}
}
@media(max-width:360px) {
  body {padding-inline:9px}
  .brand b {font-size:15px}
  header {font-size:11px}
  h1 {font-size:23px}
  .content,details {padding:12px 9px}
  .views b {font-size:14px}
  .views span {font-size:12px}
  tr {grid-template-columns:1fr auto 43px}
  #scenario {padding-inline:5px; font-size:15px}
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
  <span>Checkpoints · Offline replay</span>
</header>
<main>
  <h1>Should the release desk wait?</h1>
  <p class="intro">Build 29 failed. A notice asks the desk to withdraw an approval. Compare four checks when the evidence changes before the notice arrives.</p>
  <noscript>Enable JavaScript to explore these precomputed local results.</noscript>
  <nav aria-label="Explore scenarios">
    <div class="pick">
      <label for="scenario">Scenario</label>
      <select id="scenario">
        <option value="behind">Desk missed build 30</option>
        <option value="caught">Desk caught up</option>
        <option value="guide">Unrelated guide edit</option>
        <option value="ahead">Desk has an extra note</option>
        <option value="fork">Conflicting build histories</option>
        <option value="missing">Build report unavailable</option>
        <option value="late">Correction after the check</option>
        <option value="aligned">Both sides agree on build 29</option>
      </select>
    </div>
    <div class="controls">
      <span id="position"></span><button id="prev">← Back</button><button id="next">Next →</button>
    </div>
  </nav>
  <div class="panel">
    <section aria-live="polite" aria-atomic="true">
      <div class="views">
        <div><span>Authority at check</span><b id="authority"></b></div>
        <div><span>Desk at arrival</span><b id="desk"></b></div>
        <div><span>Authority at arrival</span><b id="latest"></b></div>
      </div>
      <div class="content">
        <h2 id="headline"></h2>
        <p id="story"></p>
        <table aria-label="Desk outcome and extra checkpoint bytes by check">
          <thead><tr><th scope="col">Check</th><th scope="col">Desk outcome</th>
            <th scope="col">Reason</th><th scope="col">Bytes</th></tr></thead>
          <tbody id="rows"></tbody>
        </table>
        <p class="help">Bytes measure only the extra checkpoint sent to the desk. A hold leaves the request pending.</p>
      </div>
    </section>
    <details>
      <summary>Inspect the checkpoint and desk record</summary>
      <label>Check
        <select id="method">
          <option value="local">Desk only</option>
          <option value="snapshot">Exact snapshot</option>
          <option value="network">All writers</option>
          <option value="dependencies" selected>Dependencies</option>
        </select>
      </label>
      <p class="help">Both the build and release writers can affect this decision. For these histories, the narrower inputs check selects the same two writers as the dependencies check.</p>
      <pre tabindex="0" id="payload" aria-label="Records in JSON"></pre>
    </details>
  </div>
</main>
<footer>Offline replay with synthetic builds. The desk checks its own history and any trusted checkpoint it received.
  Only the replay sees later changes at the authority. No external release action runs.</footer>
<script type="application/json" id="records">__RECORDS__</script>
<script>
"use strict";
const get = id => document.getElementById(id);
const {notice, checks, cases} = JSON.parse(get("records").textContent);
const views = {
  failed: "Build 29 failed", passed: "Build 30 passed", note: "Build 29 + note A",
  other: "Build 29 + note B", guide: "Build 29 + guide edit", offline: "Build report missing"
};
const stories = {
  behind: ["The desk needs the newer build",
    "The authority already saw build 30. The desk missed it. Every independent check prevents an outdated record."],
  caught: ["The withdrawal no longer applies",
    "Once the desk has build 30, it can judge the notice itself. All four checks leave it unrecorded. A new review must use the newer evidence."],
  guide: ["The release decision does not depend on the guide",
    "The authority saw an edit to the user guide. Two broad checks make the desk wait for it. Checking only the build and package histories lets the desk proceed."],
  ahead: ["A newer note keeps the earlier evidence intact",
    "The desk has an extra build note that changes no test result. The snapshot differs, but the desk already has every event the authority required."],
  fork: ["A matching event number can hide different histories",
    "The same writer saved two different versions of its next note. The verdict still matches. The histories disagree, so the desk should wait for a trusted resolution."],
  missing: ["A missing report prevents a decision",
    "The authority saw the failed build. The desk cannot verify that evidence locally. It needs the report before it can record the withdrawal."],
  late: ["All four checks miss a later correction",
    "Build 30 passed after the authority answered and before the desk recorded the notice. Even the exact snapshot matched. None of these checks can see a future update."],
  aligned: ["The withdrawal still matches",
    "The desk and the authority have the same history. No newer build replaced the failure. Every method records the notice once in a separate test database."]
};

function verdict(scope, result, latest, key) {
  const {gate, outcome} = result;
  if (outcome === "held") {
    const reasons = {
      mismatch: "The full snapshots differ",
      behind: gate.behind.includes("docs") ? "Waiting for the guide edit" : "Waiting for build 30",
      fork: "The build histories disagree",
      unavailable: "The build report is missing"
    };
    return ["Held", "wait", reasons[gate.state]];
  }
  if (outcome === "blocked") return ["Blocked", "wait", "The build report is missing"];
  if (outcome === "stale") return ["Stale", "reject", "Build 30 replaced the failed build"];
  if (!latest.current) return ["Recorded", "risk", "Outdated at arrival"];
  if (key === "fork") return ["Recorded", "risk", "The conflicting note went undetected"];
  const reasons = {
    local: "The notice matches local evidence",
    snapshot: "Both snapshots match exactly",
    network: "Every required writer history is present",
    dependencies: "Build and package histories are present"
  };
  return ["Recorded", "ok", reasons[scope]];
}
function inspect() {
  const {authority, desk, latest, results} = cases[get("scenario").value];
  const selected = results[get("method").value];
  const comparison = {authority:checks[authority], desk:checks[desk], latest:checks[latest]};
  get("payload").textContent = JSON.stringify({notice, ...selected, comparison}, null, 2);
}
function draw() {
  const picker = get("scenario"), index = picker.selectedIndex, key = picker.value;
  const data = cases[key];
  get("position").textContent = (index+1) + " of " + picker.length;
  get("prev").disabled = index === 0;
  get("next").disabled = index === picker.length-1;
  for (const name of ["authority", "desk", "latest"]) {
    get(name).textContent = views[data[name]];
    get(name).parentNode.classList.toggle("different", data[name] !== data.latest);
  }
  get("headline").textContent = stories[key][0];
  get("story").textContent = stories[key][1];
  get("rows").replaceChildren();
  for (const method of get("method").options) {
    const {bytes, result} = data.results[method.value];
    const [outcome, tone, why] = verdict(method.value, result, checks[data.latest], key);
    const row = document.createElement("tr");
    row.innerHTML = '<th scope="row"></th><td><span class="badge"></span></td><td></td><td></td>';
    row.children[0].textContent = method.textContent;
    row.querySelector("span").dataset.tone = tone;
    row.querySelector("span").textContent = outcome;
    row.children[2].textContent = why;
    row.children[3].textContent = bytes;
    get("rows").append(row);
  }
  inspect();
}
get("prev").onclick = () => {get("scenario").selectedIndex--; draw()};
get("next").onclick = () => {get("scenario").selectedIndex++; draw()};
get("scenario").onchange = draw;
get("method").onchange = inspect;
draw();
</script>
</body>
</html>"""


if __name__ == "__main__":
    print(render())
