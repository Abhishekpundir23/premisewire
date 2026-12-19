"""Offline meeting replay with three possible receiver records for the same messages."""

from pathlib import Path

from premisewire import canonical, parse, trace_visibility
from premisewire.pilot_report import _integrity
from premisewire.protocol import decode

FIXTURES = Path(__file__).with_name("visibility")
GOAL = "meeting.ready"


def _replay():
    before, after = (
        parse((FIXTURES / file).read_text(encoding="utf-8")) for file in ("before.pw", "after.pw")
    )
    return {
        "messages": {e.id: e.evidence for e in after[1][len(before[1]) :]},
        "reports": {
            mode: trace_visibility(
                before,
                after,
                GOAL,
                boundaries=decode((FIXTURES / f"{mode}.json").read_bytes()),
            )
            for mode in ("separate", "together", "gap")
        },
    }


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
<title>Could the booking agent see a conflict? · PremiseWire</title>
<style>
:root{--ink:#122f39;--teal:#006459;--paper:#f5f7f3;--muted:#466065;--line:#ccd8d3;
 --mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace}
*{box-sizing:border-box}
body{max-width:1110px;margin:auto;padding:0 26px 36px;background:var(--paper);color:var(--ink);
 font:16px/1.45 system-ui,-apple-system,sans-serif;overflow-wrap:anywhere}
h1,h2,p,ol,blockquote,fieldset,dd,dl,pre{margin:0;padding:0}
header,.brand,fieldset,label>span,.row,.status,.point,dl>div{display:flex;align-items:center;gap:10px}
header,.point,.row,dl>div{justify-content:space-between}
header{padding:16px 0;border-bottom:1px solid var(--line)}
.brand{font-size:21px;letter-spacing:-.045em;font-weight:760;gap:7px}
.tag,.source,.eyebrow,#count{font:650 12px/1.4 var(--mono);letter-spacing:.05em;text-transform:uppercase}
.tag,.source,#count{color:var(--teal)}
h1{font:normal clamp(38px,5vw,58px)/1.07 Georgia,serif;letter-spacing:-.053em;
 margin:24px 0 10px;text-wrap:balance}
h1 em{color:var(--teal)}
p{text-wrap:pretty}
.intro{font-size:clamp(16px,1.5vw,19px);max-width:46em;color:var(--muted)}
fieldset{border:0;min-width:0;gap:6px;margin:23px 0 14px}
label{position:relative;min-width:0;cursor:pointer}
input,.reader{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
label>span{justify-content:center;min-height:44px;border:1px solid var(--line);border-radius:8px;
 padding:9px 18px;line-height:1.25;font-size:15px;font-weight:640;text-align:center;background:white}
label:hover>span{border-color:var(--teal)}
input:checked+span{background:var(--teal);color:white;border-color:var(--teal)}
input:focus-visible+span,summary:focus-visible{outline:3px solid #2870bd;outline-offset:3px}
.grid{display:grid;grid-template-columns:1.28fr 1fr;gap:15px}
section,aside{min-width:0;border-radius:17px;padding:22px 25px}
section{background:white;border:1px solid var(--line)}
h2{font-size:20px;letter-spacing:-.03em}
.row{padding-bottom:15px;border-bottom:1px solid var(--line)}
#count{letter-spacing:0;text-align:right}
ol{list-style:none;position:relative;margin-top:18px}
li{position:relative;padding-left:28px}
li:not(:last-child){padding-bottom:13px}
li:not(:last-child):after{content:"";position:absolute;top:19px;left:6px;bottom:-9px;
 border-left:2px solid #aacac2}
li.gap-line:after{border-left-style:dashed}
li:before{content:"";position:absolute;top:9px;left:0;width:10px;height:10px;
 border-radius:50%;background:white;border:2px solid var(--teal)}
li.conflict:before{background:#ffdb9c;border-color:#924403}
.point{min-height:32px;font-size:15px;line-height:1.2}
.status{gap:5px;background:#e0f5ea;color:#006056;font-size:14px;font-weight:680;
 padding:6px 10px;border-radius:7px}
.status.conflict{background:#ffebcb;color:#8c3a00}
.start p{margin-top:4px;font-size:14px;color:var(--muted)}
.messages{padding:11px 15px;background:#f4f6f2;border-radius:11px;margin-top:9px}
.messages.gap{background:#f7f7fc;outline:1px dashed #7b7799;outline-offset:-1px}
blockquote{font:19px/1.35 Georgia,serif}
blockquote+blockquote{margin-top:11px;padding-top:11px;border-top:1px solid var(--line)}
.source{display:block;font-size:11px;margin-bottom:3px}
aside{display:flex;flex-direction:column;background:var(--ink);color:white}
.eyebrow{color:#d3e6e3;margin-top:3px}
#outcome{font:normal 58px/1.04 Georgia,serif;letter-spacing:-.04em;margin:9px 0;color:#ffd28d}
[data-result=no] #outcome{color:#9af2cf}
[data-result=unknown] #outcome{color:#e1dafa}
#reason{font-size:17px;line-height:1.42;margin-bottom:20px}
dl{margin-top:auto;font-size:15px}
dl>div{border-top:1px solid #ffffff38;padding:10px 0}
dl>div:last-child{padding-bottom:0}
dt{color:#d3e6e3}
dd{font-weight:680}
#counterfactual{margin:15px 0;padding:15px 20px;background:#e3efe8;border-radius:12px;
 color:#214842;line-height:1.5}
details{border-top:1px solid var(--line);padding-top:13px}
summary{font-weight:640;cursor:pointer}
details p{color:var(--muted);font-size:15px;max-width:78ch;margin:10px 0}
pre{background:white;border:1px solid var(--line);padding:14px;border-radius:10px;
 font:13px/1.45 var(--mono);white-space:pre-wrap}
@media(max-width:850px){
 body{padding:0 17px 30px}.grid{grid-template-columns:1.1fr 1fr;gap:10px}
 section,aside{padding:18px}.point{font-size:14px}blockquote{font-size:18px}
 dl{font-size:14px}
}
@media(max-width:700px){
 body{padding:0 13px 26px}header{padding:13px 0}.brand{font-size:17px}.brand svg{width:24px}
 .tag{font-size:10px;letter-spacing:0}h1{font-size:clamp(33px,7.5vw,40px);margin:18px 0 9px}
 .intro{font-size:15px}fieldset{margin:17px 0 11px;align-items:stretch;gap:5px}
 label{flex:1}label>span{font-size:14px;padding:7px 4px;height:100%}
 .grid{grid-template-columns:1fr}aside{grid-row:1}section,aside{border-radius:13px;padding:15px}
 .eyebrow{font-size:11px;margin:0}#outcome{font-size:37px;margin:5px 0}
 #reason{font-size:15px;margin:0 0 12px}
 dl{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;font-size:12px;line-height:1.25}
 dl>div{display:flex;align-items:start;flex-direction:column;padding:9px 0 0;gap:5px}
 dd{font-size:14px}h2{font-size:18px}.row{padding-bottom:10px}
 ol{margin-top:12px}li{padding-left:22px}.messages{padding:9px 11px}
 #counterfactual{padding:12px 14px;font-size:15px}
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
 <span class="tag">Meeting · r3268</span>
</header>
<main>
 <h1>Could the booking agent see a <em>conflict?</em></h1>
 <p class="intro">The venue announces a closure, then corrects itself. Both messages reach the agent in the same order. Change how the agent saves them.</p>
 <noscript>Enable JavaScript to compare the three records offline.</noscript>
 <div id="demo" hidden>
  <fieldset id="mode"><legend class="reader">How the agent saved the two messages</legend>
   <label><input name="mode" type="radio" value="separate" checked><span>Saved separately</span></label>
   <label><input name="mode" type="radio" value="together"><span>Saved together</span></label>
   <label><input name="mode" type="radio" value="gap"><span>Missing record</span></label>
  </fieldset>
  <div class="grid">
   <section aria-labelledby="heading">
    <div class="row"><h2 id="heading">Saved decisions</h2><span id="count"></span></div>
    <ol id="timeline"></ol>
   </section>
   <aside aria-label="What the record shows" aria-live="polite" aria-atomic="true">
    <p class="eyebrow">Conflict visible?</p>
    <h2 id="outcome"></h2>
    <p id="reason"></p>
    <dl>
     <div><dt>Answer changed</dt><dd id="changed"></dd></div>
     <div><dt>Answer returned</dt><dd id="returned"></dd></div>
     <div><dt>Evidence changed alone</dt><dd id="evidence_only"></dd></div>
    </dl>
   </aside>
  </div>
  <p id="counterfactual"></p>
  <details>
   <summary>Inspect the replay report</summary>
   <p>The same question, <code>meeting.ready</code>, starts and ends supported in all three examples.
    The venue withdraws only its closure report. The host confirmation, free slot and seating evidence remain.</p>
   <p>Each circle marks a known decision. An interior answer is what the rules could yield between
    messages if each were applied individually. A saved decision establishes what an agent could read.
    It cannot prove that the agent read it.</p>
   <pre id="report"></pre>
  </details>
 </div>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
"use strict";
const get=id=>document.getElementById(id);
const data=JSON.parse(get("data").textContent);
const answer={yes:"Yes",no:"No",unknown:"Unknown"};
const state={supported:"Ready",conflict:"Conflict"};
const why={
 yes:"The closure was visible after the first save. The correction restored the original decision on the second save.",
 no:"The closure and its withdrawal took effect together. The agent could read the same decision before and after the save.",
 unknown:"Both messages are present. The record cannot tell us whether the closure was ever visible on its own."
};
const make=(tag,cls,text)=>{
 const el=document.createElement(tag);
 if(cls)el.className=cls;
 if(text!==undefined)el.textContent=text;
 return el;
};
function point(label,status){
 const row=make("div","point");
 row.append(make("b","",label),make("span","status "+status,state[status]));
 return row;
}
function draw(){
 const mode=document.querySelector("input[name=mode]:checked").value;
 const report=data.reports[mode],steps=report.steps,findings=report.findings;
 const conflict=findings.conflict;
 get("demo").dataset.result=conflict;
 get("outcome").textContent=answer[conflict];
 get("reason").textContent=why[conflict];
 for(const key of ["changed","returned","evidence_only"])get(key).textContent=answer[findings[key]];
 get("count").textContent=report.complete?steps.length+(steps.length===1?" save":" saves"):"Record gap";
 const first=make("li","start");
 first.append(point("Before the messages",report.before),
              make("p","","Free slot, enough seats and a confirmed host."));
 const timeline=get("timeline");
 timeline.replaceChildren(first);
 steps.forEach(({kind,status,events},i)=>{
  const gap=kind==="gap";
  const messages=make("div","messages "+kind);
  for(const id of events){
   const quote=make("blockquote");
   quote.append(make("span","source",id),"“"+data.messages[id]+"”");
   messages.append(quote);
  }
  const previous=timeline.lastElementChild;
  if(gap)previous.classList.add("gap-line");
  previous.append(messages);
  const title=gap?"Next known decision":steps.length===1?"After both messages":"After save "+(i+1);
  const next=make("li",status);
  next.append(point(title,status));
  timeline.append(next);
 });
 const possible=steps.some(s=>s.interior.includes("conflict"));
 const note=possible?"Replaying one message at a time produces a conflict. ":
  "Checking just the final decision would miss the conflict. ";
 const detail=!possible?"An agent checking after the first save could have put the meeting on hold.":
  report.complete?"This recipient saved both messages together, so that intermediate answer stayed hidden.":
  "A single save would have hidden it. Either history fits the surviving record.";
 get("counterfactual").replaceChildren(make("strong","",note),detail);
 get("report").textContent=JSON.stringify(report,null,2);
}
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
