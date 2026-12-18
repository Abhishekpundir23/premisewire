"""Replay read-only MCP calls or export a disposable host case for a local client."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical
from premisewire.mcp import _json, _Server
from premisewire.observer import RunObserver, build_feed
from premisewire.pilot_demo import _capture
from premisewire.pilot_report import _integrity
from premisewire.review_desk import ReviewDesk
from premisewire.review_tool import _ReviewTool
from premisewire.tracked import TrackedTurnStore

_CASE = "reviewtool"
_PIN = "f36c4d43cd0e4d478e9966214be75956b439ac90f3cf9927220c919e07db488e"
_NOTES = ("brief", "audit", "handoff")
_META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}


def _history(revision):
    outcomes = ("success", "failure", "success", "failure")
    samples = [
        _capture(7300333, "8" * 40, 84033, i, "success", result, "success")
        for i, result in enumerate(outcomes[:revision], 1)
    ]
    return build_feed(case_id=_CASE, samples=samples)


def _write_case(root, reviewer):
    """Publish three builds. Each reviewer saw just one of the two alerts at R2."""
    root.mkdir(mode=0o700, exist_ok=True)
    if any(root.iterdir()):
        raise FileExistsError("expected a new or empty directory")
    db = root / "desk.db"
    TrackedTurnStore.create(db)
    observer = RunObserver(db)
    desk = ReviewDesk(db)

    def publish(revision):
        feed = _history(revision)
        observer.apply(feed, case_id=_CASE, expected=feed["digest"])
        return feed

    publish(1)
    opening = observer.head(case_id=_CASE)
    notes = [
        dict(
            id=key,
            instance="initial",
            version=1,
            opening=opening,
            baseline=opening["fingerprint"],
            select=scope,
            grant=scope if key != "handoff" else "none",
            confirmed=scope,
        )
        for key, scope in zip(_NOTES, ("status", "receipt", "both"), strict=True)
    ]

    failed = publish(2)
    for owner, note in (("mira", notes[0]), ("jo", notes[1])):
        row = desk.prepare(
            failed, case_id=_CASE, expected=failed["digest"], reviewer=owner, notes=[note]
        )[0]
        desk.confirm(
            case_id=_CASE, reviewer=owner, shown=[dict(id=row["id"], ticket=row["ticket"])]
        )

    feed = publish(3)
    host = dict(case_id=_CASE, expected=_PIN)
    rows = {
        owner: desk.prepare(feed, **host, reviewer=owner, notes=notes) for owner in ("mira", "jo")
    }
    pending = [
        dict(reviewer=reviewer, id=row["id"], ticket=row["ticket"]) for row in rows[reviewer]
    ]
    packets = desk.explain_pending_reviews(feed, **host, pending=pending)
    for key, value in (("feed", feed), ("packets", packets), ("pending", pending)):
        path = root / (key + ".json")
        with path.open("x", encoding="utf-8", newline="\n") as f:
            f.write(canonical(value) + "\n")
        host[key] = path
    with (root / "expected.txt").open("x", encoding="ascii") as f:
        print(_PIN, file=f)
    return dict(host, database=db, reviewer=reviewer), notes


def _change(event, host, notes):
    """One event per fresh session. The tool has no access to these operations."""
    if event == "unavailable":
        host["feed"].rename(host["feed"].with_suffix(".offline"))
    elif event == "damage":
        packets = json.loads(host["packets"].read_bytes())
        packets.pop()
        host["packets"].write_bytes(canonical(packets).encode())
    elif event == "publish":
        feed = _history(4)
        RunObserver(host["database"]).apply(feed, case_id=_CASE, expected=feed["digest"])
    elif event == "confirm":
        row = json.loads(host["pending"].read_bytes())[1]
        ReviewDesk(host["database"]).confirm(
            case_id=_CASE, reviewer=host["reviewer"], shown=[dict(id="audit", ticket=row["ticket"])]
        )
    elif event == "revoke":
        ReviewDesk(host["database"]).prepare(
            b"",
            case_id=_CASE,
            reviewer=host["reviewer"],
            expected=_PIN,
            notes=[dict(notes[0], version=2, grant="none")],
        )
    else:
        raise ValueError("unknown host change")


def _calls(server, *, unavailable):
    calls = {}
    for i, key in enumerate(_NOTES, 1):
        request = dict(
            jsonrpc="2.0",
            id=i + (len(_NOTES) if unavailable else 0),
            method="tools/call",
            params=dict(name="get_review_cause", arguments=dict(id=key), _meta=_META),
        )
        reply = server.handle(request)
        result = reply["result"]
        if result["isError"] is not unavailable:
            raise ValueError("unexpected review tool outcome")
        if unavailable:
            if "structuredContent" in result:
                raise ValueError("unavailable review returned data")
        else:
            data = result["structuredContent"]
            if (
                set(data) != {"id", "attention", "cause"}
                or data["id"] != key
                or json.loads(result["content"][0]["text"]) != data
            ):
                raise ValueError("unexpected review projection")
        calls[key] = dict(request=_json(request) + "\n", reply=_json(reply) + "\n")
    return calls


def records():
    """Record both sides of a real in-process tool call before and after each change."""
    sessions = {}
    for reviewer in ("mira", "jo"):
        session = {}
        for event in ("revoke", "confirm", "damage", "unavailable", "publish"):
            with TemporaryDirectory() as tmp:
                host, notes = _write_case(Path(tmp), reviewer)
                server = _Server(_ReviewTool(**host))
                initial = _calls(server, unavailable=False)
                if session.setdefault("current", initial) != initial:
                    raise ValueError("startup results differ between sessions")
                _change(event, host, notes)
                session[event] = _calls(server, unavailable=True)
        sessions[reviewer] = session
    return sessions


def render():
    page = _PAGE
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(records()).replace("<", "\\u003c"))


_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Why did my review change? · PremiseWire</title>
<style>
:root {
 --ink:#123734; --sub:#506361; --mint:#b9efcf; --green:#026651; --line:#cbd9d4;
 --paper:#f6f7f1; --alert:#9e381a; --dark:#133c39; --mist:#d4e6de; --peach:#ffbca0;
 font:16px/1.5 system-ui,sans-serif; color:var(--ink); background:var(--paper)
}
* {box-sizing:border-box; min-width:0}
body {margin:auto; max-width:1160px; padding:20px 32px; overflow-wrap:anywhere}
h1,h2,p,ol,pre {margin:0}
header,header strong,.row,ol,ol li,.options,.response {display:flex; align-items:center; gap:10px}
header,.row,.response {justify-content:space-between}
header {padding-bottom:14px; border-bottom:1px solid var(--line)}
header strong {letter-spacing:-.05em; font-size:21px; flex:none}
header strong::before {
 content:""; width:5px; height:22px; background:var(--green); margin:0 16px 0 3px;
 box-shadow:8px 0 0 var(--green),16px 0 0 #62b69b; transform:skew(-20deg)
}
.small,header span,#attention,#bytes {
 font:600 12px/1.4 ui-monospace,monospace; text-transform:uppercase; letter-spacing:.08em
}
header span {color:var(--sub); text-align:right}
header span::before {content:"●"; color:var(--green); margin-right:7px}
h1 {font:normal clamp(38px,6.4vw,66px)/1.09 Georgia,serif; letter-spacing:-.055em; margin:24px 0 10px}
em {color:var(--green)}
p,footer {color:var(--sub)}
#sessions {display:grid; grid-template-columns: .92fr 1.08fr; gap:16px; margin:24px 0 18px}
section {padding:24px; border-radius:20px}
#host {background:white; border:1px solid var(--line)}
.row {min-height:21px}
#host .small {color:var(--green)}
#host .row span {font-size:14px; color:var(--sub)}
button,select,summary {font:600 15px/1.4 system-ui,sans-serif; cursor:pointer; color:inherit}
button,select {background:transparent; border:1px solid var(--line); border-radius:10px; padding:10px; min-height:44px}
button {flex:1}
button:hover,select:hover {border-color:var(--green)}
:focus-visible {outline:3px solid #1264bc; outline-offset:3px}
button[aria-pressed=true] {background:#e4f5eb; border-color:var(--green); color:var(--green)}
.options {margin:16px 0}
ol {gap:0; padding:0; list-style:none; margin:22px 0 10px}
li {flex:1; color:var(--green); font-size:14px; font-weight:600}
ol li {gap:7px}
li:first-child {flex:0 0 auto}
li + li {justify-content:flex-end}
li + li::before {content:""; height:1px; background:var(--line); flex:1; margin-left:7px}
li:nth-child(2) {color:var(--alert)}
li b {font:600 13px/1.4 ui-monospace,monospace; padding:5px 8px; border-radius:50px; background:#e6f3eb}
li:nth-child(2) b {background:#fff1e8}
#display,#reason {font-size:15px}
#display {padding-bottom:18px; border-bottom:1px solid var(--line)}
label {margin:18px 0 8px; display:block; font-weight:650}
select {width:100%; padding-inline:12px}
#reason {margin-top:10px; min-height:3em}
#reason[data-blocked=true] {color:var(--alert)}
#tool {background:var(--dark); color:white; display:flex; flex-direction:column; --accent:var(--mint)}
#tool[data-outcome=error] {--accent:var(--peach)}
#tool .small {color:var(--mist)}
#tool :focus-visible {outline-color:white}
#tool .row span {color:var(--mint); font:14px ui-monospace,monospace}
#tool button {border-color:#5b847d}
#tool button:hover {border-color:var(--mint)}
#tool button[aria-pressed=true] {color:var(--ink); border-color:var(--mint); background:var(--mint)}
#argument {font:14px/1.5 ui-monospace,monospace; color:var(--mist); padding-bottom:18px; border-bottom:1px solid #476763}
#argument b {color:white}
.response {margin:20px 0 8px}
#attention {color:var(--accent)}
h2 {color:var(--accent); font-size:clamp(23px,2.5vw,32px); letter-spacing:-.04em; line-height:1.25}
#why {margin:6px 0 18px; color:var(--mist); font-size:15px}
pre {white-space:pre-wrap; font:13px/1.55 ui-monospace,monospace; border-radius:10px; padding:14px}
#text {margin-top:auto; background:#0b2c2a}
details {border-bottom:1px solid var(--line); padding-bottom:14px}
summary {color:var(--green)}
#bytes {text-transform:none; letter-spacing:0; color:var(--sub); margin-left:12px}
details p {margin:12px 0 6px; font-size:14px}
details pre {background:white; border:1px solid var(--line)}
footer {font-size:14px; margin:15px 0}
footer strong {color:var(--ink)}
@media(max-width:1000px){
 body {padding:16px 20px}
 section {padding:18px}
 #sessions {gap:12px}
 .options {gap:6px}
 #host .row span,#tool .row span {font-size:13px}
 #tool button {padding:8px}
 li {font-size:13px}
 li b {font-size:12px; padding:4px 6px}
 ol li {gap:4px}
 li + li::before {margin-left:4px}
}
@media(max-width:810px){
 body {max-width:660px}
 #sessions {grid-template-columns:1fr; margin:16px 0}
 .options {margin:10px 0}
 ol {margin:14px 0 8px}
 #display,#argument {padding-bottom:12px}
 #reason {min-height:0; margin-top:8px}
 label {margin:12px 0 6px}
 .response {margin:14px 0 6px}
 #why {margin-bottom:12px}
 h1 {margin:16px 0 8px}
}
@media(max-width:520px){
 body {padding:12px}
 header strong {font-size:18px}
 header span,.small,#attention {font-size:11px; letter-spacing:.04em}
 header {padding-bottom:12px}
 h1 {font-size:clamp(36px,9.5vw,46px)}
 main>p,button,select,label {font-size:14px}
 section {padding:14px; border-radius:14px}
 #host .row span,#tool .row span {font-size:12px}
 #display,#reason,#why {font-size:14px}
 #argument,pre {font-size:12px}
 pre {padding:12px}
 #bytes {display:block; margin:3px 0 0 18px}
 footer {font-size:13px}
}
@media(max-width:365px){
 body {padding:10px}
 section {padding:12px}
 li {font-size:12px}
 li b {font-size:11px; padding:4px}
 #tool button {padding:6px}
 .row {gap:4px}
}
</style>
</head>
<body>
<header><strong>PremiseWire</strong><span>Offline replay</span></header>
<main>
<h1>Why did <em>my review</em> change?</h1>
<p>Two reviewers share the same note IDs. Switch sessions to see how the last confirmed display changes the answer.</p>
<div id="sessions">
<section id="host" aria-label="Private host setup">
<div class="row"><strong class="small">Trusted host</strong><span>Choose a session</span></div>
<div class="options" role="group" aria-label="Reviewer session">
<button data-owner="mira">Mira</button>
<button data-owner="jo">Jo</button>
</div>
<ol aria-label="Build history at startup">
<li><b>R1</b> Passed</li><li><b>R2</b> Failed</li><li><b>R3</b> Passed</li>
</ol>
<p id="display"></p>
<label for="scenario">What happens after startup?</label>
<select id="scenario">
<option value="current">Queue stays current</option>
<option value="revoke">Revoke access to Brief</option>
<option value="confirm">Confirm display of Audit</option>
<option value="damage">Drop the Handoff packet</option>
<option value="unavailable">Remove the evidence file</option>
<option value="publish">Publish revision 4</option>
</select>
<p id="reason"></p>
</section>
<section id="tool" aria-label="Assistant view">
<div class="row"><strong class="small">Assistant</strong><span>get_review_cause</span></div>
<div class="options" role="group" aria-label="Note to request">
<button data-note="brief">Brief</button>
<button data-note="audit">Audit</button>
<button data-note="handoff">Handoff</button>
</div>
<div id="argument">Arguments <b id="args"></b></div>
<div role="status" aria-atomic="true">
<div class="response"><strong class="small">Tool response</strong><span id="attention"></span></div>
<h2 id="title"></h2>
<p id="why"></p>
</div>
<pre id="text" aria-label="Exact reply text"></pre>
</section>
</div>
<details>
<summary>Inspect MCP messages <span id="bytes"></span></summary>
<p>Request · Only the note ID goes into the tool arguments.</p>
<pre id="request"></pre>
<p>Reply · Sizes include the full JSON message and the line ending.</p>
<pre id="reply"></pre>
</details>
</main>
<footer><strong>Read-only replay.</strong> Python recorded these calls using synthetic builds. The host starts a separate server for each reviewer.
<br>The assistant can read one explanation at a time. It cannot switch reviewers, mark a note seen or approve a release.</footer>
<noscript>Enable JavaScript to explore these recorded tool calls.</noscript>
<script id="data" type="application/json">__DATA__</script>
<script>
const get = id => document.getElementById(id);
const sessions=JSON.parse(get('data').textContent);
const owners=document.querySelectorAll('[data-owner]');
const notes=document.querySelectorAll('[data-note]');
const reasons={
 current:'All three packets check out. Only the requested note and its permitted explanation reach the assistant.',
 revoke:'The host withdrew permission for Brief. Its old ticket invalidates the whole queue.',
 confirm:'Audit is no longer pending. Every request against this original queue fails.',
 damage:'The queue is incomplete. Even an intact Brief or Audit packet cannot be returned.',
 unavailable:'The host needs the build history to recheck this queue. It cannot reuse an earlier answer.',
 publish:'The host advanced to R4. The session is pinned to R3, so the entire queue is stale.'
};
function describe(result) {
 if(result.isError) return ['Review unavailable','The tool gives the same error for every failed check. The host can investigate privately.'];
 const cause=result.structuredContent.cause;
 if(!cause) return ['Still open','The issue remains, with no new change since the last display.'];
 if(cause.kind==='withheld') return ['Comparison withheld','The tool returned no build details for this note.'];
 const revision='R'+cause.revision;
 if(cause.fields.receipt_current) return ['Receipt expired at '+revision,'The original receipt stopped matching the build. The verdict stays private.'];
 const passed=cause.fields.status[1]==='supported';
 return [passed?'Build recovered at '+revision:'Build failed at '+revision,
   'This is the first change since the last display or opening. A later build may have changed again.'];
}
let owner='mira',note='brief';
const size=text=>new TextEncoder().encode(text).length;
function update(){
 const scenario=get('scenario').value;
 const {request,reply}=sessions[owner][scenario][note];
 const {result}=JSON.parse(reply);
 for(const b of owners)b.setAttribute('aria-pressed',String(b.dataset.owner===owner));
 for(const b of notes)b.setAttribute('aria-pressed',String(b.dataset.note===note));
 get('display').textContent=owner==='mira'?
   'Mira saw the failure in Brief at R2. Her Audit note still starts at R1.':
   'Jo saw the expired receipt in Audit at R2. Her Brief note still starts at R1.';
 get('reason').textContent=reasons[scenario];
 get('reason').dataset.blocked=String(result.isError);
 get('tool').dataset.outcome=result.isError?'error':'ok';
 get('args').textContent=JSON.stringify(JSON.parse(request).params.arguments);
 get('attention').textContent=result.isError?'Error':result.structuredContent.attention;
 const [title,why]=describe(result);
 get('title').textContent=title;
 get('why').textContent=why;
 get('text').textContent=result.content[0].text;
 get('bytes').textContent=size(request)+' bytes sent · '+size(reply)+' bytes received';
 get('request').textContent=request;
 get('reply').textContent=reply;
}
for(const button of owners)button.addEventListener('click',()=>{owner=button.dataset.owner;update()});
for(const button of notes)button.addEventListener('click',()=>{note=button.dataset.note;update()});
get('scenario').addEventListener('change',update);
update();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--write-case", type=Path, metavar="DIR", help="export Mira’s host files")
    args = parser.parse_args()
    if args.write_case:
        try:
            _write_case(args.write_case, "mira")
        except (OSError, WireError) as exc:
            parser.error(str(exc))
    else:
        print(render(), end="")
