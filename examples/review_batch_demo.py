"""Explore a synthetic release queue offline, or export its exact CLI inputs."""

import argparse

from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture
from premisewire.pilot_report import _integrity
from premisewire.recheck import assess_reviews

_CASE = "desk"
_NOTES = (
    dict(id="brief", title="Release brief", select="status", opening=1, baseline=1),
    dict(id="receipt", title="Audit receipt", select="receipt", opening=1, baseline=1),
    dict(id="archive", title="Archive entry", select="receipt", opening=2, baseline=1),
    dict(id="handoff", title="QA handoff", select="both", opening=2, baseline=2),
    dict(id="partner", title="Partner update", select="both", opening=2, baseline=2),
    dict(id="support", title="Support summary", select="status", opening=1, baseline=1),
)
_PROFILES = {
    "standard": (
        "Mixed permissions",
        "The partner update has only partial permission. The support summary lacks confirmation.",
    ),
    "verified": (
        "All confirmed",
        "Every note has permission and independent confirmation for its original selection.",
    ),
    "restricted": (
        "Verdict only",
        "All selections are confirmed. Permission covers only the verdict, even on two-field notes.",
    ),
    "missing": (
        "No confirmations",
        "Every note has permission but lacks confirmation. The host skips reading the history.",
    ),
    "mismatch": (
        "QA mismatch",
        "Only the QA handoff changes from mixed permissions. Its caller confirmed the receipt alone.",
    ),
}
_STEPS = {
    2: (
        "First rerun",
        "A rerun produces a new receipt. The audit receipt and archive entry cite R1, but the archive entry was written later.",
    ),
    3: (
        "New receipt",
        "A new attempt replaces the receipt. Compare the QA handoff and the archive entry, both written at R2.",
    ),
    4: (
        "Correction",
        "A required check changes on another attempt. An older receipt may already have been out of date.",
    ),
    5: (
        "Restored",
        "The checks return to their earlier state. The release brief still needs review because the change at R4 counts.",
    ),
    6: (
        "Outage",
        "The collector loses contact. Even a permitted note has to wait for the next observation.",
    ),
    7: (
        "Reconnected",
        "The collector reconnects. The gap after R5 still prevents a continuous comparison.",
    ),
}


def _history():
    def capture(attempt, outcome):
        return _capture(7300301, "b" * 40, 84025, attempt, "success", outcome, "success")

    restored = capture(5, "success")
    return [
        capture(1, "success"),
        capture(2, "success"),
        capture(3, "success"),
        capture(4, "failure"),
        restored,
        None,
        restored,
    ]


def _access(note, profile):
    grant = confirmed = note["select"]
    if profile in ("standard", "mismatch"):
        if note["id"] == "partner":
            grant = "status"
        if note["id"] == "support":
            confirmed = None
        if profile == "mismatch" and note["id"] == "handoff":
            confirmed = "receipt"
    elif profile == "restricted":
        grant = "status"
    elif profile == "missing":
        confirmed = None
    return dict(grant=grant, confirmed=confirmed)


def fixtures(revision=3, profile="standard"):
    """Simulate separate collector and host inputs to the batch review."""
    if revision not in _STEPS or profile not in _PROFILES:
        raise ValueError("unknown demo revision or permission profile")
    samples = _history()[:revision]
    packet = build_feed(case_id=_CASE, samples=samples)
    notes = []
    for note in _NOTES:
        start = note["opening"]
        prefix = build_feed(case_id=_CASE, samples=samples[:start])
        notes.append(
            dict(
                id=note["id"],
                select=note["select"],
                baseline=samples[note["baseline"] - 1]["fingerprint"],
                opening=dict(
                    case=_CASE,
                    revision=start,
                    fingerprint=samples[start - 1]["fingerprint"],
                    digest=prefix["digest"],
                ),
                **_access(note, profile),
            )
        )
    return packet, notes


def records():
    """Embed only simulated host choices, collector digests and projected decisions."""
    profiles = {
        key: dict(
            title=title,
            description=description,
            access={note["id"]: _access(note, key) for note in _NOTES},
        )
        for key, (title, description) in _PROFILES.items()
    }
    steps = []
    for revision, (title, story) in _STEPS.items():
        target = build_feed(case_id=_CASE, samples=_history()[:revision])["digest"]
        decisions = {}
        for key in profiles:
            packet, notes = fixtures(revision, key)
            decisions[key] = assess_reviews(packet, case_id=_CASE, expected=target, notes=notes)
        steps.append(
            dict(revision=revision, title=title, story=story, digest=target, decisions=decisions)
        )
    return dict(notes=list(_NOTES), profiles=profiles, steps=steps)


def render():
    page = _PAGE
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(records()).replace("<", "\\u003c"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--emit", choices=("feed", "notes"), help="write one synthetic input as JSON"
    )
    parser.add_argument("--revision", type=int, choices=tuple(_STEPS))
    parser.add_argument("--profile", choices=tuple(_PROFILES))
    args = parser.parse_args()
    if args.emit:
        packet, notes = fixtures(args.revision or 3, args.profile or "standard")
        print(canonical(packet if args.emit == "feed" else notes))
    elif args.revision or args.profile:
        parser.error("--revision and --profile apply only to --emit")
    else:
        print(render(), end="")


_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Release desk · PremiseWire</title>
<style>
:root {
 --ink:#15353a; --green:#006b58; --line:#c5d6d1; --muted:#496269; --mint:#dff4eb;
 color:var(--ink); background:#f6f7f3; font:16px/1.45 system-ui,sans-serif;
 font-variant-numeric:tabular-nums
}
* {box-sizing:border-box; min-width:0}
body {max-width:1130px; margin:auto; padding:18px 28px 32px; overflow-wrap:anywhere}
header,.brand,.rail,.title {display:flex; align-items:center; justify-content:space-between; gap:12px}
header {padding-bottom:13px; border-bottom:2px solid}
.brand {font-size:20px; letter-spacing:-.04em; white-space:nowrap; flex:none}
.brand::before {
 content:""; width:18px; height:18px; border:4px solid var(--green); border-radius:50%;
 box-shadow:5px 0 0 -1px #94dfc1; margin-right:2px
}
.tag {
 font:650 12px/1.4 ui-monospace,monospace; text-transform:uppercase;
 letter-spacing:.05em; color:var(--muted)
}
header .tag {text-align:right; text-wrap:balance}
h1,h2,h3,p,dl,dd,pre {margin:0}
h1,h2,h3 {line-height:1.12; letter-spacing:-.04em; text-wrap:balance}
h1 {font-size:clamp(32px,4.7vw,46px)}
h2 {font-size:23px}
h3 {font-size:26px}
p,footer,dt {color:var(--muted)}
.title {margin:22px 0 17px; align-items:flex-end; gap:24px}
.title p {margin-top:8px; max-width:62ch}
label {font-size:14px; font-weight:600}
button,select,summary {cursor:pointer}
button,select {
 font:600 15px system-ui,sans-serif; border:1px solid #99b2ac; color:var(--ink);
 background:white; padding:8px 11px; border-radius:7px; min-height:42px; text-align:left
}
select {display:block; padding:8px}
label select {width:100%; margin-top:4px}
.title label {flex:none; min-width:224px}
button:hover,select:hover {background:#eef7f4}
button:focus-visible,select:focus-visible,summary:focus-visible,pre:focus-visible {
 outline:3px solid #2360c6; outline-offset:3px
}
.history {background:var(--ink); color:white; border-radius:12px; padding:18px 20px}
.history .tag {color:#b5e9db}
#reset {min-height:30px; padding:0; border:none; text-decoration:underline; text-underline-offset:3px; color:white; background:none}
#timeline {display:grid; grid-template-columns:repeat(6,1fr); gap:6px; margin:10px 0 13px}
#timeline button {background:#25494d; color:white; border:1px solid #507477; padding:9px 10px; font-size:14px}
#timeline button:hover {border-color:#aaecca}
#timeline button:focus-visible,#reset:focus-visible {outline-color:white}
#timeline span {font:600 12px/1.4 ui-monospace,monospace; display:block; margin-bottom:3px}
#timeline [aria-pressed=true] {background:#adf0d4; border-color:#adf0d4; color:var(--ink)}
.history p {color:#ecf7f4; font-size:15px}
.workspace {display:grid; grid-template-columns:1.15fr 1fr; gap:16px; align-items:start; margin-top:16px}
.panel {background:white; border:1px solid var(--line); border-radius:12px; padding:18px}
#filter {font-size:14px; min-height:38px}
#counts,#description,#origin {font-size:14px; margin:9px 0 14px}
#queue {display:grid; gap:5px}
#queue button {display:flex; align-items:center; justify-content:space-between; gap:8px; border-color:var(--line); padding:9px 11px}
#queue [aria-pressed=true] {background:#eff9f5; border-color:var(--green); box-shadow:inset 3px 0 0 var(--green)}
small {display:block; font-size:13px; font-weight:450; margin-top:3px; color:var(--muted)}
[data-action=retain] {--accent:#006451; --paper:#dff4eb}
[data-action=ask] {--accent:#814b0e; --paper:#fff2d8}
[data-action=deny] {--accent:#863b31; --paper:#fde7e1}
[data-action=wait] {--accent:#2c5084; --paper:#e6efff}
.badge {padding:5px 8px; color:var(--accent); background:var(--paper); font-size:13px; border-radius:5px; flex:none}
#empty {padding:20px 0}
#clear {margin-top:14px}
#verdict {padding:15px 16px; background:var(--paper); border-radius:7px; border-left:4px solid var(--accent)}
#decision {color:var(--accent); margin:6px 0 8px}
#fields {margin-top:10px; font-size:14px; color:var(--accent); font-weight:650}
#verdict p {font-size:15px; color:#274649}
dl {display:grid; grid-template-columns:1fr 1fr; gap:9px 12px; margin-top:14px}
dl div {border-bottom:1px solid var(--line); padding:6px 0 9px}
dt {font-size:13px}
dd {margin-top:3px; font-weight:600; font-size:15px}
#access {margin-top:17px}
details {margin:17px 0 0; padding:14px 0 15px; border-top:1px solid var(--line)}
summary {font-weight:650; color:var(--green)}
details p,footer {font-size:14px; margin-top:10px}
pre {background:#eef3f0; font:13px/1.55 ui-monospace,monospace; white-space:pre-wrap; padding:13px; border-radius:8px; margin-top:12px}
footer {border-top:1px solid var(--line); padding-top:14px}
#queue button[hidden], [hidden] {display:none}
@media(max-width:900px) {
 body {padding:15px 17px}
 #timeline {grid-template-columns:repeat(3,1fr)}
 .workspace {grid-template-columns:1fr 1fr; gap:12px}
 .panel {padding:14px}
}
@media(max-width:740px) {
 .title {flex-direction:column; align-items:start; gap:12px}
 .title label {width:100%}
 .workspace {grid-template-columns:1fr}
 #queue button {padding:8px 10px}
 #timeline button {padding:8px}
 .history {padding:12px 14px}
}
@media(max-width:480px) {
 body {padding-inline:12px}
 header .tag {font-size:10px}
 #timeline {grid-template-columns:repeat(2,1fr)}
 #timeline span {display:inline; margin-right:6px}
 #timeline button {padding:7px; font-size:13px}
 .rail {gap:6px}
 #filter {font-size:13px; padding-inline:4px}
 h2 {font-size:21px}
 .panel {padding:12px}
 #queue button {font-size:14px}
 .badge,small {font-size:12px}
}
</style>
</head>
<body>
<header><strong class="brand">PremiseWire</strong><span class="tag">Release desk / Offline replay</span></header>
<main>
<div class="title">
<div>
<h1>Which notes need attention?</h1>
<p>Six notes share one build history. Move through its revisions to see how each decision depends on what the reviewer recorded and what the host can check.</p>
</div>
<label>Simulated access
<select id="profile"></select>
</label>
</div>
<section class="history" aria-labelledby="history-heading">
<div class="rail">
<h2 class="tag" id="history-heading">Build history · Notes start at R1</h2>
<button id="reset">Reset</button>
</div>
<div id="timeline" role="group" aria-label="Compare through revision"></div>
<p id="story" aria-live="polite"></p>
</section>
<div class="workspace">
<section class="panel" aria-labelledby="heading">
<div class="rail">
<h2 id="heading">Note queue</h2>
<select id="filter" aria-label="Filter the queue">
<option value="all">All notes</option>
<option value="attention">Needs attention</option>
<option value="retain">Can stay</option>
</select>
</div>
<p id="counts" role="status"></p>
<div id="queue" role="group" aria-label="Inspect one note"></div>
<div id="empty" hidden>
<p>No notes match this filter.</p>
<button id="clear">Show all notes</button>
</div>
</section>
<section class="panel" aria-label="Individual review and access">
<div id="detail" aria-live="polite" aria-atomic="true">
<h2 id="title"></h2>
<p id="origin"></p>
<div id="verdict">
<div class="tag">Recommendation</div>
<h3 id="decision"></h3>
<p id="explanation"></p>
<div id="fields"></div>
</div>
<dl>
<div><dt>Note covers</dt><dd id="scope"></dd></div>
<div><dt>Receipt cited</dt><dd id="baseline"></dd></div>
<div><dt>Permission</dt><dd id="grant"></dd></div>
<div><dt>Caller confirmed</dt><dd id="confirmed"></dd></div>
</dl>
</div>
<h2 id="access" class="tag">Simulated access</h2>
<p id="description"></p>
</section>
</div>
<details id="export">
<summary>Replay this queue with the command line</summary>
<p>Run these commands in a PremiseWire checkout with Python 3.11 or later.
They write two synthetic files in a new temporary folder and check all six notes, regardless of the display filter.
An exit code of 1 means at least one note needs attention.</p>
<pre id="commands" tabindex="0"></pre>
<p>The demo supplies the expected digest in advance. A live host must obtain it independently and protect each note’s permissions and confirmation.</p>
</details>
</main>
<footer>Synthetic data only. This desk replays recorded decisions. It cannot change a note, send an answer or release a build. A new answer needs fresh permission and confirmation.</footer>
<noscript>Enable JavaScript to explore the saved decisions.</noscript>
<script id="data" type="application/json">__DATA__</script>
<script>
const get = id => document.getElementById(id);
const {notes,profiles,steps} = JSON.parse(get('data').textContent);
const scopes = {status:'Verdict', receipt:'Receipt validity', both:'Both fields'};
const badges = {retain:'Keep', ask:'Review', wait:'Wait', deny:'Denied'};
const explanations = {
 unchanged: ['Keep this note', 'The selected facts stayed unchanged across all observations since the note was written.'],
 changed: ['Ask for another review', 'At least one selected fact changed. A later reversal cannot erase the intervening change.'],
 unavailable: ['Wait for evidence', 'The latest observation is unavailable. Check this note again after the next update.'],
 interrupted: ['Ask for another review', 'A gap in observations means the host cannot confirm that the note held throughout the review.'],
 denied: ['Stop the comparison', 'Permission must cover the entire note. No fields were compared.'],
 unconfirmed: ['Check with the caller', 'The host has no independent confirmation of the original selection. No fields were compared.'],
 mismatch: ['Confirm the selection', 'The caller confirmed different fields from the ones in this note. No fields were compared.']
};
const names = {status:'verdict',receipt_current:'receipt validity'};
const buttons = new Map();
let current, active;
function show(id){
 active = id;
 const note = notes.find(n=>n.id===id);
 const profile = get('profile').value;
 const access = profiles[profile].access[id];
 const decision = current.decisions[profile].find(row=>row.id===id);
 const {action,reason,changed} = decision;
 for(const [key,button] of buttons) button.setAttribute('aria-pressed',String(key===id));
 Object.assign(get('detail').dataset,{id,action,reason});
 get('title').textContent = note.title;
 get('origin').textContent = 'Written at R'+note.opening+' · Reviewed through R'+current.revision;
 get('decision').textContent = explanations[reason][0];
 get('explanation').textContent = explanations[reason][1];
 get('fields').hidden = !changed.length;
 get('fields').textContent = changed.length ? 'Changed · '+changed.map(field=>names[field]).join(' and ') : '';
 get('scope').textContent = scopes[note.select];
 get('baseline').textContent = note.select==='status' ? 'No receipt claim' : 'R'+note.baseline;
 get('grant').textContent = scopes[access.grant];
 get('confirmed').textContent = scopes[access.confirmed] || 'Missing';
}
function update(){
 const profile = get('profile').value;
 const filter = get('filter').value;
 const decisions = current.decisions[profile];
 get('description').textContent = profiles[profile].description;
 get('story').textContent = current.story;
 for(const button of get('timeline').children){
  button.setAttribute('aria-pressed',String(Number(button.dataset.revision)===current.revision));
 }
 const keeps = decisions.filter(row=>row.action==='retain').length;
 const visible = [];
 for(const {id,action,reason} of decisions){
  const button = buttons.get(id);
  Object.assign(button.dataset,{action,reason});
  button.lastElementChild.textContent = badges[action];
  button.hidden = filter!=='all' && (filter==='retain')!==(action==='retain');
  if(!button.hidden) visible.push(id);
 }
 get('counts').textContent = keeps+' can stay · '+(notes.length-keeps)+(notes.length-keeps===1?' needs':' need')+' attention · '+visible.length+' shown';
 get('empty').hidden = visible.length!==0;
 get('detail').hidden = visible.length===0;
 if(visible.length) show(visible.includes(active)?active:visible[0]);
 const emit = 'PYTHONPATH=src python3 -m examples.review_batch_demo --revision '+current.revision+' --profile '+profile+' --emit ';
 get('commands').textContent = [
  'd="$(mktemp -d)"',
  emit+'feed > "$d/feed.json"',
  emit+'notes > "$d/notes.json"',
  'PYTHONPATH=src python3 -m premisewire observer recheck-batch "$d/feed.json" --case desk --expected '+current.digest+' --notes "$d/notes.json"'
 ].join('\n');
}
function reset(){
 current = steps.find(step=>step.revision===3);
 active = 'handoff';
 get('profile').value = 'standard';
 get('filter').value = 'all';
 update();
}
for(const key of ['standard','verified','restricted','missing','mismatch']){
 get('profile').add(new Option(profiles[key].title,key));
}
for(const step of steps){
 const button = document.createElement('button');
 const num = document.createElement('span');
 num.textContent = 'R'+step.revision;
 button.dataset.revision = step.revision;
 button.append(num,document.createTextNode(step.title));
 button.addEventListener('click',()=>{current=step;update()});
 get('timeline').append(button);
}
for(const note of notes){
 const button = document.createElement('button');
 const name = document.createElement('span');
 const scope = document.createElement('small');
 const badge = document.createElement('span');
 name.textContent = note.title;
 scope.textContent = scopes[note.select]+' · Written at R'+note.opening;
 name.append(scope);
 badge.className = 'badge';
 button.dataset.id = note.id;
 button.append(name,badge);
 button.addEventListener('click',()=>show(note.id));
 buttons.set(note.id,button);
 get('queue').append(button);
}
for(const key of ['profile','filter']) get(key).addEventListener('change',update);
get('reset').addEventListener('click',reset);
get('clear').addEventListener('click',()=>{get('filter').value='all';update();get('filter').focus()});
reset();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
