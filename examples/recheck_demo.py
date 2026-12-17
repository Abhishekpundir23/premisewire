"""Generate an offline walkthrough of a release note after a correction."""

from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.observer import RunObserver, build_feed
from premisewire.pilot_demo import demo_plan
from premisewire.pilot_report import _integrity
from premisewire.recheck import assess_review
from premisewire.tracked import TrackedTurnStore

_FIELDS = ("status", "receipt", "both")


def _scenarios():
    cases = {row["id"]: row for row in demo_plan()["cases"]}

    def history(group):
        earlier, later = (cases[f"run-{group:02d}-{n}"] for n in (1, 2))
        return [earlier["before"], earlier["after"], later["after"]]

    passing = history(2)
    restored = history(8)
    yield (
        "rerun",
        "Passing rerun",
        "Build and Tests pass again on a new attempt. Compare a note about the verdict "
        "with one about the first receipt.",
        ["First run", "Docs finish", "New attempt"],
        passing,
        1,
    )
    yield (
        "optional",
        "Optional job",
        "The optional Docs job finishes. The reviewer follows only Build and Tests.",
        ["First run", "Docs finish"],
        passing[:2],
        1,
    )
    yield (
        "restored",
        "Checks restored",
        "A test fails on the second attempt. The third attempt restores the original verdict. "
        "A comparison of just the endpoints would miss the change.",
        ["First run", "Test fails", "Test recovers"],
        restored,
        1,
    )
    yield (
        "later",
        "Later note",
        "The reviewer writes at revision 2, when the first receipt is already out of date. "
        "Compare that note with the next attempt.",
        ["First run", "Test fails", "Test recovers"],
        restored,
        2,
    )
    yield (
        "outage",
        "Ongoing outage",
        "The collector loses contact with the build service after the reviewer writes the note.",
        ["First run", "Outage"],
        [passing[0], None],
        1,
    )
    yield (
        "recovery",
        "After an outage",
        "The collector reconnects and sees the original checks again. "
        "The recorded history still includes the interruption.",
        ["First run", "Outage", "Reconnected"],
        [passing[0], None, passing[0]],
        1,
    )


def records():
    """Record host decisions only. The page never needs the captures or their digests."""
    results = {}
    with TemporaryDirectory() as folder:
        path = Path(folder) / "desk.db"
        TrackedTurnStore.create(path)
        observer = RunObserver(path)
        for key, title, story, steps, samples, start in _scenarios():
            initial = build_feed(case_id=key, samples=samples[:start])
            target = build_feed(case_id=key, samples=samples)
            # The fixture collector supplies both trusted digests before delivery.
            opening_pin, target_pin = initial["digest"], target["digest"]
            observer.apply(initial, case_id=key, expected=opening_pin)
            opening = observer.head(case_id=key)
            observer.apply(target, case_id=key, expected=target_pin)
            if observer.head(case_id=key)["revision"] != len(steps):
                raise ValueError("scenario timeline differs from the normalized history")
            outcomes = {}
            for select, grant, confirmed in product(_FIELDS, (*_FIELDS, "none"), (*_FIELDS, None)):
                outcome = assess_review(
                    target,
                    case_id=key,
                    expected=target_pin,
                    opening=opening,
                    baseline=samples[0]["fingerprint"],
                    select=select,
                    grant=grant,
                    confirmed=confirmed,
                )
                outcomes[f"{select}/{grant}/{confirmed or 'missing'}"] = outcome
            results[key] = dict(
                title=title,
                story=story,
                steps=steps,
                opening=opening["revision"],
                outcomes=outcomes,
            )
    return results


def render():
    page = _PAGE
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(records()).replace("<", "\\u003c"))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Does the note need another review? · PremiseWire</title>
<style>
:root {
  --ink:#12343a; --teal:#006958; --muted:#466169; --line:#c5d5d2;
  color:var(--ink); background:#f6f7f3; font:16px/1.46 system-ui,sans-serif;
}
* {box-sizing:border-box; min-width:0}
body {max-width:1050px; margin:auto; padding:20px 30px 32px; overflow-wrap:anywhere}
header,.rail,.brand {display:flex; align-items:center; justify-content:space-between; gap:10px}
header {border-bottom:2px solid; padding-bottom:13px}
.brand {font-size:20px; letter-spacing:-.7px; white-space:nowrap; flex:none}
.brand::before {
  content:""; width:18px; height:18px; border:4px solid var(--teal); border-radius:50%;
  box-sizing:border-box; box-shadow:5px 0 0 -1px #8fdbbf; margin-right:3px
}
.eyebrow,li span {
  font:600 12px/1.45 ui-monospace,monospace; letter-spacing:.045em;
  text-transform:uppercase; color:var(--muted)
}
header .eyebrow {text-align:right; text-wrap:balance}
h1,h2,h3,p,ol {margin:0}
h1 {font-size:clamp(32px,4.7vw,48px); line-height:1.08; letter-spacing:-.045em; margin:26px 0 10px; text-wrap:balance}
h2,h3 {font-size:clamp(23px,2.75vw,29px); letter-spacing:-.035em; line-height:1.18}
p,footer {color:var(--muted)}
.intro {max-width:84ch}
.workspace {display:grid; grid-template-columns:218px 1fr; gap:24px; margin:22px 0 18px}
.rail {min-height:34px}
#scenarios {display:grid; gap:6px; margin-top:8px}
button,select,summary {cursor:pointer}
button,select {
  color:var(--ink); background:white; border:1px solid #a0b7b3; border-radius:6px;
  min-height:44px; font:600 15px system-ui,sans-serif; text-align:left; padding:9px 12px
}
button:hover,select:hover {background:#e8f4ee}
button:focus-visible,select:focus-visible,summary:focus-visible {outline:3px solid #215cd4; outline-offset:3px}
button[aria-pressed=true] {background:var(--teal); color:white; border-color:var(--teal)}
#reset {background:transparent; border:0; color:var(--teal); min-height:32px; text-decoration:underline; text-underline-offset:3px; padding:3px 0}
.hint {font-size:14px; line-height:1.55; margin-top:18px}
.scene {border-radius:12px; background:#12343a; padding:20px 22px 18px; color:white}
.scene p {color:#e1eeeb; margin:8px 0 16px; font-size:15px}
ol {display:flex; gap:8px; padding:0; list-style:none}
li {flex:1; border-top:2px solid #759d98; padding-top:7px; font-size:14px; font-weight:600}
li span {display:block; color:#c1dcd8; font-size:11px; margin-bottom:3px}
li.open {border-color:#93ebc5}
li.open span {color:#93ebc5}
.controls {display:grid; grid-template-columns:1fr 1fr 1.12fr; gap:10px; margin:17px 0}
label {font-size:14px; font-weight:600}
select {margin-top:5px; width:100%; font-weight:500; padding-inline:8px}
#result {
  --accent:#006958; --paper:#e7f4ec;
  background:var(--paper); border:1px solid var(--line); border-left:5px solid var(--accent);
  padding:17px 20px 18px; border-radius:8px
}
#result[data-action=ask] {--accent:#875010; --paper:#fff2d9}
#result[data-action=deny] {--accent:#953f26; --paper:#fcedea}
#result[data-action=wait] {--accent:#385781; --paper:#e8f0ff}
#result .eyebrow,#fields {color:var(--accent)}
h3 {margin:4px 0 6px}
#explanation {color:#2f4a4d}
#fields {font-size:15px; font-weight:650; margin-top:9px}
details {margin:14px 0 0; border-bottom:1px solid var(--line); padding-bottom:12px}
summary {font-weight:600; font-size:15px}
code {display:block; margin-top:11px; font-size:13px}
footer {font-size:14px; border-top:1px solid var(--line); padding-top:15px}
@media(max-width:850px) {
 body {padding:14px 16px 26px}
 .workspace {grid-template-columns:1fr; gap:14px; margin:12px 0 16px}
 #scenarios {grid-template-columns:repeat(3,1fr); margin-top:5px}
 #scenarios button {font-size:14px; padding:7px 9px}
 .hint {margin-top:10px}
 h1 {margin-top:18px}
}
@media(max-width:540px) {
 body {padding-inline:14px}
 header .eyebrow {font-size:10px}
 #scenarios {grid-template-columns:repeat(2,1fr)}
 .scene {padding:15px}
 li {font-size:13px}
 li span {font-size:10px}
 .controls {grid-template-columns:1fr; gap:8px; margin:12px 0}
 label {display:grid; grid-template-columns:37% 1fr; align-items:center; gap:6px}
 select {margin:0; font-size:15px}
 #result {padding:14px}
}
</style>
</head>
<body>
<header><strong class="brand">PremiseWire</strong><span class="eyebrow">Release review / Offline replay</span></header>
<main>
<h1>Does the note need another review?</h1>
<p class="intro">A reviewer recorded whether Build and Tests passed, whether the first receipt could still be cited, or both.
Choose what the note covered and see how later observations affect it.</p>
<div class="workspace">
<aside>
<div class="rail"><span class="eyebrow">Scenario</span><button id="reset">Reset</button></div>
<nav id="scenarios" aria-label="Choose a scenario"></nav>
<p class="hint">Try the passing rerun. Switch the note from <b>Verdict</b> to <b>First receipt</b>.
Then try a narrower permission.</p>
</aside>
<div>
<section class="scene" aria-labelledby="title">
<h2 id="title"></h2>
<p id="story"></p>
<ol id="history" aria-label="Recorded observations"></ol>
</section>
<div class="controls">
<label>Note covers
<select id="scope">
<option value="status">Verdict</option>
<option value="receipt">First receipt</option>
<option value="both">Both fields</option>
</select></label>
<label>Current permission
<select id="grant">
<option value="both">Both fields</option>
<option value="status">Verdict only</option>
<option value="receipt">First receipt only</option>
<option value="none">None</option>
</select></label>
<label>Caller confirmation
<select id="confirmed">
<option value="match">Matches note</option>
<option value="missing">Missing</option>
<option value="status">Verdict only</option>
<option value="receipt">First receipt only</option>
<option value="both">Both fields</option>
</select></label>
</div>
<section id="result" aria-live="polite" aria-atomic="true">
<span class="eyebrow">Host decision · Existing note</span>
<h3 id="decision"></h3>
<p id="explanation"></p>
<p id="fields" hidden></p>
</section>
<details>
<summary>Inspect the host decision</summary>
<code id="record"></code>
</details>
</div>
</div>
</main>
<footer>Synthetic cases with simulated independent caller confirmation. The decision concerns an existing note.
A new answer requires its own permission and confirmation. All original turns stay closed.</footer>
<noscript>Enable JavaScript to explore the recorded decisions.</noscript>
<script id="data" type="application/json">__DATA__</script>
<script>
const get = id => document.getElementById(id);
const scenes = JSON.parse(get('data').textContent);
const controls = ['scope', 'grant', 'confirmed'];
const messages = {
 unchanged: ['Keep the existing note', 'Every field the note covers stayed consistent across all observed revisions.'],
 changed: ['Ask for a new review', 'At least one field the note covers changed. Even a temporary change requires another review.'],
 interrupted: ['Ask for a new review', 'An interruption broke the record of continuous observation. Check with the reviewer again.'],
 unavailable: ['Wait for evidence', 'The collector cannot verify the latest observation. Wait for a new publication.'],
 denied: ['Stop the comparison', 'The current permission does not cover the whole note. No fields were compared.'],
 unconfirmed: ['Ask for confirmation', 'The original field selection has no independent confirmation. Check with the caller first.'],
 mismatch: ['Confirm which fields to review', 'The caller confirmed a different selection. Resolve the mismatch before comparing evidence.']
};
const nav = get('scenarios');
let active;
function show(){
 const selected = get('scope').value;
 const confirmed = get('confirmed').value;
 const key = [selected, get('grant').value, confirmed === 'match' ? selected : confirmed].join('/');
 const result = scenes[active].outcomes[key];
 const [heading, explanation] = messages[result.reason];
 get('result').dataset.action = result.action;
 get('result').dataset.reason = result.reason;
 get('decision').textContent = heading;
 get('explanation').textContent = explanation;
 const names = {status:'verdict',receipt_current:'first receipt validity'};
 const changed = result.changed.map(field => names[field]);
 const labels = get('fields');
 labels.hidden = !changed.length;
 labels.textContent = changed.length ? 'Changed during review · '+changed.join(' and ') : '';
 get('record').textContent = JSON.stringify(result);
}
function choose(key){
 active = key;
 const scene = scenes[key];
 for(const button of nav.children) button.setAttribute('aria-pressed',String(button.dataset.case===key));
 get('title').textContent = scene.title;
 get('story').textContent = scene.story;
 get('history').replaceChildren();
 scene.steps.forEach((text,i)=>{
   const item = document.createElement('li'), label = document.createElement('span');
   const written = scene.opening===i+1;
   label.textContent = 'R'+(i+1)+(written?' · Note written':'');
   if(written) item.className = 'open';
   item.append(label,document.createTextNode(text));
   get('history').append(item);
 });
 show();
}
for(const key of ['rerun','optional','restored','later','outage','recovery']){
 const button = document.createElement('button');
 button.dataset.case = key;
 button.textContent = scenes[key].title;
 button.addEventListener('click',()=>choose(key));
 nav.append(button);
}
for(const id of controls) get(id).addEventListener('change',show);
function reset(){
 for(const id of controls) get(id).selectedIndex=0;
 choose('rerun');
}
get('reset').addEventListener('click',reset);
reset();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    print(render(), end="")
