"""Replay a release review using local build evidence and a missing scan.

Run python -m examples.journal_partial_demo to generate a standalone page.
Pass --json to inspect its measured payloads. Trusted pins are synthetic.
"""

import argparse

from experiments.journal_partial import inventory, receive, send
from experiments.journal_partial.compression import size
from premisewire import Journal, Watch, WireError, canonical, parse
from premisewire.pilot_report import _integrity

SOURCE = """wire 1 release
source build passed failed
source scan clean
rule allow ship <- passed & clean
rule hold !ship <- failed
build:1 + passed "Tests passed."
scan:1 + clean "Scan clear."
build:2 + failed "Checkout failed.{failure}"
build:3 - build:2 "Wrong revision.{correction}"
scan:2 + clean "Rescan clear."
"""


def _release(logs):
    failure = correction = ""
    if logs:
        for i in range(1, 16):
            failure += f" checkout-{i:02d} returned HTTP 500."
            correction += f" checkout-{i:02d} ran on revision 417."
    source = SOURCE.format(failure=failure, correction=correction)
    policy, events = parse(source)
    cuts = [dict(kind="commit", events=[e.id]) for e in events]
    opening = Journal(policy, "review", events[:2], boundaries=cuts[:2])
    closing = Journal(policy, "review", events, boundaries=cuts)
    inline = closing.update(opening.pin)
    watch = Watch(opening, ["ship"])
    _, reference = watch.advance(inline, target=closing.pin)
    cases = {}
    _, competing = parse(
        source.replace("Checkout failed.", "Search failed.").replace("checkout-", "search-")
    )
    for mode, rows in (("build", events[:4]), ("both", events), ("fork", competing[:4])):
        local = Journal(
            policy, "mirror", rows, boundaries=[dict(kind="commit", events=[e.id for e in rows])]
        )
        request = inventory(opening, local)
        if mode == "fork":
            try:
                send(opening, closing, request)
            except WireError:
                pass
            else:
                raise RuntimeError("accepted a competing build history")
            # The demo offers a separately authorized inline transfer. The
            # refused request cannot change the trusted target or opening.
            frame, suffix = inline, b""
            saved = opening.apply(frame, target=closing.pin)
            retry = saved.apply(frame, target=closing.pin)
        else:
            frame, suffix = send(opening, closing, request)
            saved = receive(opening, local, frame, suffix, closing.pin)
            retry = receive(saved, local, frame, suffix, closing.pin)
        checked, report = watch.follow(saved, target=closing.pin)
        _, repeated = checked.follow(retry, target=closing.pin)
        if report != reference or saved.update() != closing.update() or repeated["steps"]:
            raise RuntimeError("delivery or repeat differs from the release history")
        cases[mode] = dict(
            local=local.update().hex(),
            pin=local.pin,
            inventory=request.decode(),
            rejected=mode == "fork",
            frame=frame.hex(),
            suffix=suffix.hex(),
            reply=len(frame) + len(suffix),
            compressed=dict(inventory=size(request), reply=size(frame) + size(suffix)),
            bytes=len(request) + len(frame) + len(suffix),
            extra_saves=len(repeated["steps"]),
        )
    return dict(
        source=source,
        opening=opening.update().hex(),
        since=opening.pin,
        inline=inline.hex(),
        compressed_inline=size(inline),
        target=closing.pin,
        report=reference,
        cases=cases,
    )


def run():
    return dict(notes=_release(False), logs=_release(True))


def render() -> str:
    page = _HTML
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(run()).replace("<", r"\u003c"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit the checked examples")
    args = parser.parse_args(argv)
    print(canonical(run()) if args.json else render())


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Release 418 · PremiseWire</title>
<style>
:root{--ink:#122d34;--muted:#52656b;--rule:#cedad9;--blue:#1d48ab;--rust:#993712;
 --mono:ui-monospace,Menlo,Consolas,monospace}
*{box-sizing:border-box}
body{margin:0;background:#f1f5f3;color:var(--ink);font:16px/1.48 "Helvetica Neue",Arial,sans-serif;overflow-wrap:anywhere}
h1,h2,p,ol,fieldset,legend{margin:0;padding:0}
main{margin:auto;width:91%;max-width:1040px;padding-bottom:36px}
header,.brand,.line{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
header{min-height:68px;border-bottom:1px solid var(--rule);padding:10px 0}
.brand{font-weight:700;font-size:1.28rem;letter-spacing:-.05em}
small{font:600 .74rem/1.5 var(--mono);color:var(--muted);letter-spacing:.07em;text-transform:uppercase}
h1{font:normal clamp(2.15rem,5vw,3.75rem)/1.06 Georgia,serif;letter-spacing:-.045em;margin:30px 0 12px;text-wrap:balance}
.intro{font-size:1.12rem;color:var(--muted);max-width:71ch}
.choices,.panel{display:grid;grid-template-columns:2fr 3fr;gap:25px}
.choices{margin:28px 0 22px}
fieldset{border:0;min-width:0}
legend{font-weight:650;margin-bottom:8px}
.options{display:flex;gap:4px;border-radius:12px;background:#dfe7e5;padding:4px}
.options label{position:relative;flex:1;cursor:pointer;min-width:0}
input{position:absolute;clip-path:inset(50%);width:1px;height:1px;margin:0}
label span{display:flex;justify-content:center;align-items:center;border-radius:9px;min-height:44px;height:100%;
 padding:6px;text-align:center;line-height:1.22;font-size:.95rem;font-weight:550}
label:hover span{background:#edf1f2}
input:checked+span{background:var(--ink);color:white}
input:focus-visible+span,button:focus-visible,summary:focus-visible{outline:3px solid #ad461e;outline-offset:3px}
.panel{grid-template-columns:53% 47%;gap:0;border-radius:18px;background:white;
 border:1px solid var(--rule);box-shadow:0 8px 20px #25443808}
article,aside{padding:clamp(20px,3.15vw,32px);min-width:0}
aside{border-left:1px solid var(--rule)}
h2{font-size:1.48rem;line-height:1.2;letter-spacing:-.04em;margin-top:8px}
#delta{font-size:clamp(1.8rem,3.3vw,2.45rem);letter-spacing:-.055em;color:var(--blue)}
#delta.warn,.alert b{color:var(--rust)}
.line{margin-top:20px;font-size:.94rem}
.line strong{font-family:var(--mono)}
progress{width:100%;height:12px;display:block;appearance:none;border:0;background:#e5ebee;accent-color:var(--bar);
 border-radius:3px;overflow:hidden;margin-top:5px;--bar:#64787e}
#trial{--bar:var(--blue)}
progress::-webkit-progress-bar{background:#e5ebee}
progress::-webkit-progress-value{background:var(--bar)}
progress::-moz-progress-bar{background:var(--bar)}
#math,#after,.fine,details{font-size:.91rem;color:var(--muted)}
#math{margin:14px 0}
#compressed{background:#edf4f2;color:#244443;padding:12px 14px;border-radius:9px;margin:0 0 16px;font-size:.94rem}
button{font-family:inherit;font-size:1rem;font-weight:600;cursor:pointer;
 min-height:46px;border:1px solid var(--blue);border-radius:9px;padding:10px 17px;background:var(--blue);color:white}
button:hover{background:#153581}
#after{margin-top:10px}
ol{list-style:none}
li{position:relative;padding-left:26px;margin:14px 0}
li:before{content:"";position:absolute;left:0;top:6px;width:9px;height:9px;border:3px solid #1d7066;border-radius:50%}
li.alert:before{border-color:var(--rust);border-radius:2px}
li span{display:block;font-size:.94rem;color:var(--muted)}
#reason{margin-top:14px;max-width:44ch}
details{border-bottom:1px solid var(--rule);padding:6px 0}
summary{cursor:pointer;padding:14px 0;font-weight:650;color:var(--ink)}
pre{font: .85rem/1.5 var(--mono);white-space:pre-wrap;overflow-wrap:anywhere}
.fine{margin-top:13px;max-width:98ch}
@media(max-width:810px){
 .choices,.panel{grid-template-columns:1fr}
 .choices{gap:15px}
 aside{border:0;border-top:1px solid var(--rule)}
 .intro{font-size:1rem}
}
@media(max-width:490px){
 label span{font-size:.85rem;padding:5px}
 header small{font-size:.67rem}
 .brand{font-size:1.1rem}
 .line{font-size:.88rem}
 h1{margin-top:22px}
}
@media(forced-colors:active){input:checked+span{outline:2px solid Highlight}progress{appearance:auto}}
</style>
</head>
<body>
<main>
<header>
 <div class="brand">
 <svg viewBox="0 0 30 28" width="30" height="28" fill="none" stroke="#1d48ab" stroke-width="3" aria-hidden="true">
 <path d="M1 20H9V7H22V1M9 27V20H22V7H29"/><circle cx="22" cy="20" r="3" fill="#1d48ab"/>
 </svg>PremiseWire</div>
 <small>Release 418 · Offline replay</small>
</header>
<h1>Do we need to resend the logs?</h1>
<p class="intro">A reviewer returns after a failed checkout test, a correction and a fresh scan.
Compare a full update with asking which records another local service already has.</p>
<noscript>Enable JavaScript to explore these six synthetic transfers offline.</noscript>
<div class="choices">
 <fieldset><legend>Test evidence</legend><div class="options">
 <label><input type="radio" name="size" value="logs" checked><span>Detailed logs</span></label>
 <label><input type="radio" name="size" value="notes"><span>Short notes</span></label>
 </div></fieldset>
 <fieldset><legend>Local records</legend><div class="options">
 <label><input type="radio" name="mode" value="build" checked><span>Build only</span></label>
 <label><input type="radio" name="mode" value="both"><span>Build and scan</span></label>
 <label><input type="radio" name="mode" value="fork"><span>Conflicting build</span></label>
 </div></fieldset>
</div>
<div class="panel">
 <article>
 <small>Uncompressed transfer</small>
 <h2 id="delta" aria-live="polite" aria-atomic="true"></h2>
 <div class="line"><label for="full">All evidence inline</label><strong id="base"></strong></div>
 <progress id="full"></progress>
 <div class="line"><label for="trial" id="route"></label><strong id="cost"></strong></div>
 <progress id="trial"></progress>
 <p id="math"></p>
 <p id="compressed"></p>
 <button type="button" id="next"></button>
 <p id="after" role="status"></p>
 </article>
 <aside>
 <small>Reviewer’s history</small>
 <h2 id="status"></h2>
 <ol id="timeline"></ol>
 <p id="reason"></p>
 </aside>
</div>
<details><summary>Inspect inventory and trusted pins</summary>
 <p>The local service lists the latest sequence number and digest for each writer ahead of the reviewer.
 The host supplies the reviewer’s target separately.</p>
 <pre id="record"></pre>
</details>
<p class="fine">Each example counts the inventory once and every reply, including any repeat.
The inventory can travel with an existing request. A push may need an extra exchange.
The gzip comparison keeps the smaller of raw and level 6 gzip for each message.
Counts exclude authentication, transport headers, error notices and acknowledgments.
The records and trusted pins are synthetic. A smaller transfer does not guarantee a faster review.</p>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
const byId = id => document.getElementById(id);
const samples = JSON.parse(byId('data').textContent);
const pick = name => document.querySelector('input[name="'+name+'"]:checked').value;
const fmt = n => n.toLocaleString('en-US') + ' B';
const put = (id, value) => { byId(id).textContent = value; };
const captions = {
  'build:2': 'A checkout failure contradicted the earlier pass.',
  'build:3': 'The failure came from a different revision. The build service withdrew it.',
  'scan:2': 'A fresh scan confirmed the same verdict.'
};
let stage = 0;
function show(){
  const sample = samples[pick('size')], row = sample.cases[pick('mode')];
  const pending = row.rejected && stage===0, repeat = stage > Number(row.rejected);
  const times = repeat ? 2 : 1;
  const inline = sample.inline.length / 2 * times, request = row.bytes - row.reply;
  const cost = pending ? request : request + times * row.reply;
  const gap = inline - cost;
  const heading = pending ? 'Inventory rejected' : fmt(Math.abs(gap)) + (gap>0 ? ' less' : ' more');
  put('delta', heading);
  byId('delta').classList.toggle('warn', pending || gap<0);
  put('base',fmt(inline));
  put('route',pending ? 'Inventory only' : row.rejected ? 'Inventory then inline' : 'Using local records');
  put('cost',fmt(cost));
  for(const id of ['full','trial']) byId(id).max = Math.max(inline,cost);
  byId('full').value = inline;
  byId('trial').value = cost;
  const parts = [fmt(request)+' inventory'];
  if(!pending){
    parts.push(fmt(row.frame.length/2) + (row.rejected ? ' inline' : ' save order'));
    if(row.suffix) parts.push(fmt(row.suffix.length/2)+' scan packet');
    if(repeat) parts.push(fmt(row.reply)+' repeated reply');
  }
  put('math',parts.join(' + '));
  const compressedCost=row.compressed.inventory+(pending ? 0 : times*row.compressed.reply);
  const compressedInline=sample.compressed_inline*times;
  put('compressed',pending ? 'With gzip, the refused request costs '+fmt(compressedCost)+'.' :
    'With gzip, inline costs '+fmt(compressedInline)+' and the inventory route costs '+fmt(compressedCost)+'.');
  put('next',pending ? 'Use a fresh inline transfer' : repeat ? 'Start over' : 'Repeat the reply');
  put('after',pending ? 'Only the request crossed the link. No update was delivered.' :
    repeat ? 'Both replies were sent twice. The repeat added '+row.extra_saves+' saves.' :
    'Simulate a lost acknowledgment on both routes. Only the reply travels again.');
  const list = byId('timeline');
  list.replaceChildren();
  if(!pending){
    for(const step of sample.report.steps){
      const item=document.createElement('li'), label=document.createElement('b'), note=document.createElement('span');
      const status=step.changes.ship.status;
      if(status==='conflict') item.className='alert';
      label.textContent=step.events[0]+' · '+status;
      note.textContent=captions[step.events[0]];
      item.append(label,note);
      list.append(item);
    }
  }
  put('status',pending ? 'Still at the opening' : 'The pass hid a conflict');
  put('reason',pending ? 'The local build reports a search failure where the publisher recorded checkout. The sender refused the competing history. Try a separate transfer with the original target.' :
    row.rejected ? 'The fresh inline update matched the original target. No competing records were used.' :
    row.suffix ? 'The build records stayed local. The reply supplied the missing scan and the order of all three saves.' :
    'Both writers were current. Only the order of saves came back.');
  put('record','Inventory\n'+row.inventory+'\n\nOpening\n'+sample.since+'\n\nTrusted target\n'+sample.target+
    '\n\nLocal service pin\n'+row.pin);
}
byId('next').addEventListener('click',()=>{
  stage = (stage+1) % (samples[pick('size')].cases[pick('mode')].rejected ? 3 : 2);
  show();
});
for(const input of document.querySelectorAll('input')) input.addEventListener('change',()=>{stage=0;show()});
show();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
