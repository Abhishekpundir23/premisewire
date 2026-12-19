"""Offline check of three release journals with the same events and closing verdict."""

from pathlib import Path

from premisewire import Journal, WireError, canonical, pack, parse
from premisewire.pilot_report import _integrity
from premisewire.protocol import decode

FIXTURES = Path(__file__).with_name("journal")
GOAL = "release.ready"


def _groups(name):
    return decode((FIXTURES / f"{name}.json").read_bytes())


def _check(base, data, target, cache):
    """Save the real verifier response and exercise a lost reply on success."""
    try:
        updated = base.apply(data, target=target, cache=cache)
    except WireError as exc:
        return dict(accepted=False, error=str(exc))
    repeated = updated.apply(data, target=target, cache=cache)
    if repeated.pin != target or repeated.pins != updated.pins:
        raise ValueError("retry changed the reviewed journal")
    return dict(accepted=True, saved=updated.pin, retried=repeated.pin)


def _replay():
    before, after = (
        parse((FIXTURES / file).read_text(encoding="utf-8")) for file in ("before.pw", "after.pw")
    )
    policy, events = after
    sources = {
        "release": Journal(policy, "release", events, boundaries=_groups("after")),
        "staging": Journal(policy, "staging", events, boundaries=_groups("after")),
        "together": Journal(policy, "release", events, boundaries=_groups("together")),
    }
    saved = Journal(before[0], "release", before[1], boundaries=_groups("before"))
    empty = Journal(policy, "release")
    target = sources["release"].pin
    records = {}
    for name, source in sources.items():
        opening = Journal(before[0], source.receiver, before[1], boundaries=_groups("before"))
        transfers = {}
        for mode in ("full", "update", "cached"):
            cached = mode == "cached"
            base = empty if mode == "full" else saved
            since = None if mode == "full" else opening.pin
            data = source.update(since, cached=cached)
            result = _check(base, data, target, events if cached else None)
            if result["accepted"] != (name == "release"):
                raise ValueError("unexpected decision for this release record")
            transfers[mode] = dict(
                packet=data.hex(),
                size=len(data),
                format=data[:4].decode("ascii"),
                base=base.pin,
                offered=data[4:36].hex(),
                evidence=sum(e.evidence.encode() in data for e in events),
                result=result,
            )
        records[name] = dict(
            receiver=source.receiver,
            pin=source.pin,
            report=source.visibility(GOAL, since=opening.pin),
            transfers=transfers,
        )
    return dict(
        records=records,
        target=target,
        snapshot=sources["release"].snapshot,
        messages={e.id: e.evidence for e in events[len(before[1]) :]},
        cache_bytes=len(pack(*after)),
    )


def render() -> str:
    page = _HTML
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(_replay()).replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Can we trust this release history? · PremiseWire</title>
<style>
:root{--ink:#13343b;--accent:#046456;--muted:#476368;--line:#ccd8d2;--paper:#f5f7f3;
 --mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace;--mint:#e3f1e8}
*{box-sizing:border-box}
body{margin:auto;max-width:1100px;padding:0 24px 32px;color:var(--ink);background:var(--paper);
 font:16px/1.45 system-ui,-apple-system,sans-serif;overflow-wrap:anywhere}
h1,h2,p,fieldset,dl,dd,ol,pre,blockquote{margin:0;padding:0}
header,.brand,.row,.tag,.switch,.choice,dl>div,.point,.summary,.check{display:flex;align-items:center;gap:10px}
header,.row,.point,.summary,dl>div{justify-content:space-between}
header{padding:16px 0;border-bottom:1px solid var(--line)}
.brand{font-weight:760;font-size:21px;letter-spacing:-.045em;gap:7px}
.tag,.eyebrow,#agent,.id{font:650 12px/1.4 var(--mono);text-transform:uppercase;letter-spacing:.045em}
.tag,.id,#agent{color:var(--accent)}
h1{font:normal clamp(39px,5vw,58px)/1.09 Georgia,serif;letter-spacing:-.055em;
 margin:25px 0 10px;text-wrap:balance}
h1 em{color:var(--accent)}
.intro{max-width:820px;color:var(--muted);font-size:clamp(16px,1.5vw,19px);text-wrap:pretty}
fieldset{min-width:0;border:none}
.switch{margin:21px 0 14px;gap:6px}
label{position:relative;cursor:pointer;min-width:0}
input,.reader{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.choice,.method{border:1px solid var(--line);border-radius:9px;background:white;font-weight:650;
 font-size:15px;line-height:1.2;min-height:44px}
.choice{padding:9px 17px;justify-content:center;text-align:center}
label:hover>span{border-color:var(--accent)}
input:checked+.choice{color:#fff;background:var(--accent);border-color:var(--accent)}
input:focus-visible+span,summary:focus-visible{outline:3px solid #327ac9;outline-offset:3px}
.grid{display:grid;grid-template-columns:1.1fr 1fr;gap:15px}
section,aside{border-radius:16px;padding:19px 22px;min-width:0}
section{border:1px solid var(--line);background:white}
h2{font-size:20px;letter-spacing:-.035em}
#agent{text-align:right}
.row{padding-bottom:13px;border-bottom:1px solid var(--line)}
ol{list-style:none;margin-top:14px}
li{display:flex;flex-direction:column;position:relative;padding-left:27px}
li:not(:last-child){padding-bottom:12px}
li:before{content:"";border:2px solid var(--accent);background:white;left:1px;top:8px;
 position:absolute;border-radius:50%;width:10px;height:10px}
li.conflict:before{border-color:#924400;background:#ffe0a8}
li:not(:last-child):after{content:"";position:absolute;left:7px;top:22px;bottom:-8px;
 border-left:2px solid #a8c9bd}
.point{font-size:15px;line-height:1.25}
.status{padding:5px 10px;border-radius:7px;color:#035c51;background:var(--mint);
 font-size:14px;font-weight:690}
.conflict .status{color:#873905;background:#ffebcd}
li p{font-size:14px;color:var(--muted)}
.bundle{margin-top:9px;padding:11px 14px;border-radius:10px;background:var(--paper)}
blockquote{font:normal 18px/1.3 Georgia,serif}
blockquote+blockquote{border-top:1px dashed var(--line);margin-top:9px;padding-top:9px}
.id{display:block;font-size:11px;margin-bottom:3px}
aside{display:flex;flex-direction:column;background:var(--ink);color:white}
.eyebrow,dt{color:#cde5df}
.check{color:#a1f2cf;margin:8px 0 9px;gap:12px}
#outcome{font:normal 49px/1.03 Georgia,serif;letter-spacing:-.04em}
#symbol{border:2px solid currentColor;width:34px;height:34px;display:grid;place-items:center;
 font:650 22px/1 system-ui;border-radius:50%}
aside.rejected .check{color:#ffcf87}
#reason{font-size:17px;margin-bottom:20px;text-wrap:pretty}
dl{margin-top:auto;font-size:15px}
dl>div{border-top:1px solid #ffffff38;padding:11px 0}
dl>div:last-child{padding-bottom:1px}
dd{font-weight:650;text-align:right}
dd.mismatch{color:#ffcf87}
.summary{margin-bottom:11px}
#charge{color:var(--accent);font-weight:690}
#size{font:normal 27px/1 Georgia,serif;letter-spacing:-.04em}
.cost{margin-top:15px}
.methods{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.method{display:grid;grid-template-columns:1fr auto;padding:12px 14px;align-items:center;gap:11px;height:100%}
.method b{font:650 14px/1.3 var(--mono);color:var(--accent)}
input:checked+.method{background:#edf7f1;border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}
.method svg{grid-column:1/-1;width:100%;height:7px;background:var(--mint);
 border-radius:8px;fill:var(--accent)}
#costNote{font-size:15px;line-height:1.45;margin-top:12px;color:var(--muted)}
details{margin-top:17px;border-top:1px solid var(--line);padding-top:13px}
summary{cursor:pointer;font-weight:660}
details p{font-size:15px;margin:10px 0;max-width:82ch;color:var(--muted)}
pre{background:white;border:1px solid var(--line);padding:14px;border-radius:10px;
 white-space:pre-wrap;font:13px/1.5 var(--mono)}
@media(max-width:850px){
 body{padding:0 17px 30px}.grid{gap:10px}section,aside{padding:16px}
 .method{padding:10px;font-size:14px;gap:7px}.method b{font-size:13px}
 #reason{font-size:16px}dl{font-size:14px}.point{font-size:14px}blockquote{font-size:17px}
}
@media(max-width:700px){
 body{padding:0 13px 26px}header{padding:13px 0}
 .brand{font-size:17px}.brand svg{width:24px}.tag{font-size:10px;letter-spacing:0}
 h1{font-size:clamp(32px,8vw,40px);margin:18px 0 9px}.intro{font-size:15px}
 .switch{margin:16px 0 11px;align-items:stretch;gap:5px}
 .switch label{flex:1}.choice{font-size:14px;padding:8px 4px;height:100%}
 .grid{grid-template-columns:1fr}.grid aside{grid-row:1}
 section,aside{padding:15px;border-radius:13px}h2{font-size:18px}
 .eyebrow{font-size:11px}.check{gap:8px;margin:5px 0}#symbol{font-size:16px;width:26px;height:26px}
 #outcome{font-size:36px}#reason{font-size:15px;margin:0 0 12px}
 dl{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;font-size:12px;line-height:1.3}
 dl>div{padding:9px 0 0;display:flex;align-items:start;flex-direction:column;gap:4px}
 dd{font-size:14px}ol{margin-top:10px}li{padding-left:22px}li:not(:last-child){padding-bottom:10px}
 .row{padding-bottom:10px}.bundle{margin-top:8px;padding:9px 11px}
 .cost{margin-top:10px}.methods{grid-template-columns:1fr;gap:6px}.method{gap:7px;padding:8px 10px}
 #costNote{font-size:14px}#size{font-size:23px}.summary{margin-bottom:10px}
}
@media(forced-colors:active){input:checked+span{outline:2px solid ButtonText;outline-offset:-5px}}
</style>
</head>
<body>
<header>
 <div class="brand">
  <svg aria-hidden="true" width="29" height="29" viewBox="0 0 30 30" fill="#006459">
   <path d="M4 7h8l6 16h8M4 23h8l6-16h8" fill="none" stroke="#006459" stroke-width="3"/>
   <circle cx="4" cy="7" r="3.5"/><circle cx="26" cy="7" r="3.5"/>
   <circle cx="4" cy="23" r="3.5"/><circle cx="26" cy="23" r="3.5"/>
  </svg>
  PremiseWire
 </div>
 <span class="tag">Build 418 · Release review</span>
</header>
<main>
 <h1>Can we trust this <em>release history?</em></h1>
 <p class="intro">The lab reported a failure, then withdrew the report. The release agent saved each message separately.
 Choose a record to send to a second reviewer.</p>
 <noscript>Enable JavaScript to compare the three records offline.</noscript>
 <div id="demo" hidden>
  <fieldset class="switch" id="record"><legend class="reader">Record to check</legend>
   <label><input name="record" type="radio" value="release" checked><span class="choice">Release agent</span></label>
   <label><input name="record" type="radio" value="staging"><span class="choice">Staging agent</span></label>
   <label><input name="record" type="radio" value="together"><span class="choice">Merged saves</span></label>
  </fieldset>
  <div class="grid">
   <section aria-labelledby="history">
    <div class="row"><h2 id="history">Incoming record</h2><span id="agent"></span></div>
    <ol id="timeline"></ol>
   </section>
   <aside id="verdict" aria-label="Verification" aria-live="polite" aria-atomic="true">
    <p class="eyebrow">Reviewer's decision</p>
    <div class="check">
     <span id="symbol" aria-hidden="true"></span>
     <h2 id="outcome"></h2>
    </div>
    <p id="reason"></p>
    <dl>
     <div><dt>Final snapshot</dt><dd id="snapshot"></dd></div>
     <div><dt>Starting pin</dt><dd id="base"></dd></div>
     <div><dt>History pin</dt><dd id="target"></dd></div>
    </dl>
   </aside>
  </div>
  <section class="cost" aria-labelledby="delivery">
   <div class="summary">
    <h2 id="delivery">What travels?</h2>
    <span id="charge"><span id="size"></span> bytes</span>
   </div>
   <fieldset class="methods" id="mode"><legend class="reader">How to send the record</legend>
    <label><input name="mode" type="radio" value="full"><span class="method">Full history<b></b><svg aria-hidden="true"><rect height="7" rx="3.5"/></svg></span></label>
    <label><input name="mode" type="radio" value="update" checked><span class="method">New messages<b></b><svg aria-hidden="true"><rect height="7" rx="3.5"/></svg></span></label>
    <label><input name="mode" type="radio" value="cached"><span class="method">Use local cache<b></b><svg aria-hidden="true"><rect height="7" rx="3.5"/></svg></span></label>
   </fieldset>
   <p id="costNote" aria-live="polite"></p>
  </section>
  <details>
   <summary>Inspect the pins and packet</summary>
   <p>The final snapshot identifies the policy and all four events. A journal pin also covers the
    receiving agent and each group it saved. The reviewer obtains the expected history pin from a trusted
    source separately. The pin checks consistency. The host is responsible for authentication.</p>
   <p>The comparison counts only packet bytes. Every packet includes a four-byte format marker and
    a 32-byte starting pin. The counts exclude the shared policy, trusted history pin, network overhead and
    cache setup. The page shows offline results computed by Python using synthetic records.</p>
   <pre id="report"></pre>
  </details>
 </div>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
"use strict";
const get=id=>document.getElementById(id);
const data=JSON.parse(get("data").textContent);
const labels={supported:"Ready",conflict:"Conflict"};
const why={
 release:"Both saves match the release agent’s record. The reviewer can confirm the brief conflict and see why the build is ready again.",
 staging:"The staging agent saved the same messages in the same order. Its starting pin identifies staging, so the release reviewer cannot use it.",
 together:"Saving the warning and correction together hides the conflict. The first two reports match, but the later saves lead to a different history pin."
};
function make(tag,cls,text){
 const el=document.createElement(tag);
 if(cls)el.className=cls;
 if(text!==undefined)el.textContent=text;
 return el;
}
function showPoint(title,status){
 const item=make("li",status);
 const point=make("div","point");
 point.append(make("b","",title),make("span","status",labels[status]));
 item.append(point);
 get("timeline").append(item);
 return item;
}
function timeline({receiver,report}){
 const n=report.steps.length;
 get("agent").textContent=receiver+" · "+n+(n===1?" new save":" new saves");
 get("timeline").replaceChildren();
 let previous=showPoint("Before the warning",report.before);
 previous.append(make("p","","Tests passed. The owner approved the build."));
 report.steps.forEach(({events,status},i)=>{
  const bundle=make("div","bundle");
  for(const id of events){
   const quote=make("blockquote");
   quote.append(make("span","id",id),"“"+data.messages[id]+"”");
   bundle.append(quote);
  }
  previous.append(bundle);
  previous=showPoint(n===1?"After both messages":"After save "+(i+1),status);
 });
}
function compare(id,match){
 get(id).textContent=match?"Matches":"Differs";
 get(id).classList.toggle("mismatch",!match);
}
function draw(){
 const key=document.querySelector("input[name=record]:checked").value;
 const mode=document.querySelector("input[name=mode]:checked").value;
 const record=data.records[key];
 const transfer=record.transfers[mode];
 const valid=transfer.result.accepted;
 timeline(record);
 get("verdict").classList.toggle("rejected",!valid);
 get("symbol").textContent=valid?"✓":"×";
 get("outcome").textContent=valid?"Verified":"Rejected";
 get("reason").textContent=why[key];
 compare("snapshot",data.snapshot===record.report.after_snapshot);
 compare("base",transfer.base===transfer.offered);
 compare("target",record.pin===data.target);
 const max=record.transfers.full.size;
 for(const input of document.querySelectorAll("input[name=mode]")){
  const parent=input.parentElement;
  const size=record.transfers[input.value].size;
  parent.querySelector("b").textContent=size+" B";
  parent.querySelector("rect").setAttribute("width",(100*size/max)+"%");
 }
 const notes={
  full:"Start from an empty journal. All four reports travel with their save boundaries.",
  update:"Resume from the first two saved reports. Only the two lab messages travel, saving "+(max-transfer.size)+" bytes.",
  cached:"All four events must already be available locally. Two control bytes describe who sent the updates and how the agent saved them. Filling an empty cache with a PWB1 packet would add "+data.cache_bytes+" bytes, for a total of "+(data.cache_bytes+transfer.size)+" bytes."
 };
 get("size").textContent=transfer.size;
 get("costNote").textContent=transfer.format+" includes a 36-byte header. "+notes[mode];
 get("report").textContent=JSON.stringify({
  expected_receiver:"release",incoming_receiver:record.receiver,
  expected_snapshot:data.snapshot,incoming_snapshot:record.report.after_snapshot,
  expected_start:transfer.base,packet_start:transfer.offered,
  expected_target:data.target,incoming_target:record.pin,
  check:transfer.result,format:transfer.format,bytes:transfer.size,
  evidence_texts_sent:transfer.evidence,packet_hex:transfer.packet,
  incoming_history:record.report
 },null,2);
}
get("record").addEventListener("change",draw);
get("mode").addEventListener("change",draw);
draw();
get("demo").hidden=false;
</script>
</body>
</html>"""


def main():
    print(render())


if __name__ == "__main__":
    main()
