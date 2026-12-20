"""Replay a warehouse recount for three decisions in a standalone offline viewer."""

from pathlib import Path

from premisewire import Journal, Watch, canonical, parse
from premisewire.pilot_report import _integrity

ORDER = Path(__file__).with_name("watch") / "order.pw"
GOALS = ("packing.ready", "dispatch.ready", "receipt.ready")


def _replay():
    source = ORDER.read_text(encoding="utf-8")
    policy, events = parse(source)
    opening = [dict(kind="commit", events=[e.id for e in events[:3]])]
    saved = Watch(Journal(policy, "orders", events[:3], boundaries=opening), GOALS)
    new = [e.id for e in events[3:]]
    modes = {
        "separate": [dict(kind="commit", events=[key]) for key in new],
        "together": [dict(kind="commit", events=new)],
        "gap": [dict(kind="gap", events=new)],
    }
    reports = {}
    after = {}
    for mode, groups in modes.items():
        end = Journal(policy, "orders", events, boundaries=opening + groups)
        updated, reports[mode] = saved.advance(end.update(saved.pin), target=end.pin)
        current = {goal: updated.receipt(goal) for goal in GOALS}
        if after and current != after:
            raise ValueError("closing receipts differ across save histories")
        after = current
    return dict(
        source=source,
        messages={e.id: e.evidence for e in events},
        before={goal: saved.receipt(goal) for goal in GOALS},
        after=after,
        reports=reports,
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
<title>One recount, three decisions · PremiseWire</title>
<style>
:root{--ink:#12343b;--teal:#006458;--muted:#4a6467;--line:#cbd9d2;--paper:#f6f8f4;
 --mint:#e0f1e9;--mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace}
*{box-sizing:border-box}
body{margin:auto;max-width:1140px;padding:0 26px 30px;color:var(--ink);background:var(--paper);
 font:16px/1.45 system-ui,-apple-system,sans-serif;overflow-wrap:anywhere}
h1,h2,p,blockquote,ul,fieldset,dl,dd,pre{margin:0;padding:0}
p{text-wrap:pretty}
header,.brand,.row,.hero,.mode,.switch,.decision,.label,.mark,.kept li,dl{
 display:flex;align-items:center;gap:10px}
header,.hero,.row,dl{justify-content:space-between}
header{padding:16px 0;border-bottom:1px solid var(--line)}
.brand{flex:none;font-weight:760;letter-spacing:-.045em;font-size:21px;gap:7px}
.tag,dt,.label,.captions,.marker,.eyebrow{font:650 12px/1.35 var(--mono);text-transform:uppercase;
 letter-spacing:.04em}
.tag,.marker,.label{color:var(--teal)}
.tag{text-align:right}
.hero{margin:24px 0 22px}
.hero svg{flex:none;width:21%;max-width:216px;margin-right:12px}
h1{font:normal clamp(38px,4.8vw,59px)/1.09 Georgia,serif;letter-spacing:-.05em;
 margin-bottom:10px;text-wrap:balance}
h1 em{color:var(--teal)}
.hero p{font-size:clamp(16px,1.5vw,19px);max-width:43em;color:var(--muted)}
fieldset{min-width:0;border:none}
.mode{gap:20px;margin-bottom:16px}
.mode>p{font-weight:650}
.switch{gap:6px}
label{position:relative;cursor:pointer;min-width:0}
input,.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.option{display:grid;place-items:center;padding:10px 19px;min-height:44px;height:100%;text-align:center;
 border:1px solid var(--line);border-radius:9px;background:white;font-weight:640;font-size:15px}
label:hover .option,label:hover .track{border-color:var(--teal)}
input:checked+.option{background:var(--teal);color:white;border-color:var(--teal)}
input:focus-visible+span,summary:focus-visible{outline:3px solid #3370cf;outline-offset:2px}
.grid{display:grid;grid-template-columns:1.88fr 1fr;gap:14px}
section,aside{min-width:0;padding:20px 22px;border-radius:15px}
section{background:white;border:1px solid var(--line)}
h2{font-size:20px;letter-spacing:-.033em}
.hint{color:var(--muted);font-size:14px}
.captions,.track{display:grid;grid-template-columns:1.62fr repeat(3,1fr);align-items:center;
 text-align:center;gap:6px;padding:0 12px;border:1px solid transparent}
.captions{font-size:11px;color:var(--muted);margin:18px 0 5px}
.captions span:first-child{text-align:left}
.list{display:grid;gap:5px}
.track{min-height:54px;padding-block:8px;border-radius:9px;border-color:#e3eae6}
input:checked+.track{background:#f2faf6;border-color:var(--teal)}
.decision{font-size:16px;font-weight:640;text-align:left;letter-spacing:-.02em}
.decision:before{content:"";width:15px;height:15px;flex:none;box-sizing:border-box;
 border-radius:50%;border:1px solid #849e97;background:white}
input:checked+.track .decision:before{background:var(--teal);box-shadow:inset 0 0 0 3px white;
 border-color:var(--teal)}
.mark{margin:auto;padding:6px 12px;justify-content:center;color:#005546;border-radius:8px;
 background:var(--mint);font-size:14px;font-weight:660;line-height:1.32;gap:5px}
.wait{background:#ffe9c2;color:#844303}
.missing,.single{color:var(--muted);background:transparent;padding-inline:0;font-size:13px}
.missing{border:1px dashed #98aaa5;padding:4px 9px}
aside{display:flex;flex-direction:column;background:var(--ink);color:#fff}
.eyebrow,dt{color:#b8e5dc}
#outcome{font:normal clamp(31px,3.3vw,40px)/1.05 Georgia,serif;letter-spacing:-.035em;
 color:#a4f3d4;margin:12px 0 10px}
aside.caution #outcome{color:#ffd294}
#reason{font-size:16px;max-width:39em;margin-bottom:18px}
dl{margin-top:auto;border-top:1px solid #ffffff38;padding-top:14px;align-items:start}
dt{text-transform:none;font:normal 14px/1.3 system-ui;letter-spacing:0}
dd{font:normal 30px/1.12 Georgia,serif;margin-top:3px}
.evidence{margin-top:14px}
#trail{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:15px}
#trail:empty{display:none}
blockquote{background:var(--paper);border-radius:10px;padding:12px 15px;
 font:normal 18px/1.35 Georgia,serif}
.label{gap:8px;margin-bottom:6px;font-size:11px}
.label:before{content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
.old{color:var(--muted)}
.withdraw{color:#9c5200}
.kept{list-style:none;font-size:15px}
.kept li{padding-top:12px;color:var(--muted)}
.kept li .marker{font-size:11px;flex:none}
details{margin-top:16px;border-top:1px solid var(--line);padding-top:12px}
summary{cursor:pointer;font-weight:660}
details p{margin:10px 0;max-width:84ch;color:var(--muted);font-size:15px}
details h2{margin:16px 0 8px;font-size:17px}
pre{border-radius:9px;border:1px solid var(--line);padding:14px;background:white;
 white-space:pre-wrap;font:13px/1.5 var(--mono)}
@media(max-width:1020px){
 body{padding:0 18px 24px}section,aside{padding:17px}.grid{grid-template-columns:1.75fr 1fr;gap:10px}
 .track,.captions{padding-inline:8px;gap:4px}.mark{font-size:13px;padding-inline:6px}
 .decision{font-size:15px;gap:7px}.hint{font-size:13px}
 #trail{gap:7px}blockquote{font-size:17px;padding:10px 12px}
}
@media(max-width:890px){
 .grid{grid-template-columns:1fr}.hero svg{width:18%;margin-right:0}
 aside{display:grid;grid-template-columns:1fr auto;column-gap:16px}
 dl{grid-area:1/2/4/3;margin:0;padding:0 0 0 17px;border-left:1px solid #ffffff38;
  border-top:0;flex-direction:column;justify-content:center;gap:8px}
 #reason{margin-bottom:0;max-width:none;font-size:15px}
 #outcome{margin:5px 0 6px}.evidence{margin-top:10px}
 .track{min-height:48px}.mark{padding:5px 9px;font-size:14px}
 .captions{margin:14px 0 4px}.missing,.single{padding-inline:0}
 .mode{gap:12px}.option{padding-inline:14px}
}
@media(max-width:680px){
 body{padding:0 13px 24px}header{padding:13px 0}
 .brand{font-size:17px;gap:5px}.brand svg{width:24px}.tag{font-size:11px;letter-spacing:0}
 .hero{position:relative;margin:19px 0 15px}.hero svg{position:absolute;top:1px;right:1px;width:30%;max-width:132px}
 h1{font-size:clamp(31px,8.3vw,38px);max-width:66%;margin-bottom:11px}
 .hero p{font-size:15px}
 .mode{display:block;margin-bottom:10px}.mode>p{font-size:14px;margin-bottom:6px}
 .switch{align-items:stretch;gap:5px}.switch label{flex:1}.option{font-size:14px;padding:7px 3px}
 section,aside{padding:14px;border-radius:13px}
 .row{display:block}.hint{margin-top:1px}h2{font-size:18px}
 .captions,.track{grid-template-columns:1.53fr repeat(3,1fr);padding-inline:6px;gap:3px}
 .captions{font-size:10px;letter-spacing:0}
 .decision{font-size:14px;gap:5px;line-height:1.2}
 .decision:before{width:14px;height:14px}
 .mark{font-size:13px;padding:5px 6px}
 .missing,.single{font-size:12px;padding-inline:0}
 aside{display:flex}.eyebrow{font-size:11px}#outcome{font-size:29px}
 dl{margin-top:11px;padding:10px 0 0;border-top:1px solid #ffffff38;border-left:none;
  flex-direction:row;justify-content:space-between;gap:12px}
 dt{font-size:13px}dd{font-size:24px}
 #trail{grid-template-columns:1fr;margin-top:10px}
 .evidence .tag{margin-top:4px;text-align:left}
 .kept{font-size:14px}.kept li{align-items:start}.kept li .marker{margin-top:2px}
 .label{margin-bottom:4px}blockquote{font-size:16px;padding:10px 11px}
}
@media(max-width:420px){
 .track,.captions{padding-inline:4px;grid-template-columns:1.68fr repeat(3,1fr)}
 .mark{font-size:12px;padding:5px 4px}
 .missing,.single{font-size:11px;padding-inline:0}
 .decision{font-size:13px}.tag{font-size:10px}
 section,aside{padding:12px}
}
@media(max-width:365px){
 header .tag span{display:none}.decision{font-size:12px}.decision:before{width:12px;height:12px}
 input:checked+.track .decision:before{box-shadow:inset 0 0 0 2px white}
 .mark{font-size:11px}.missing,.single{padding-inline:0}
 .captions{font-size:9px}.option{font-size:13px}section,aside{padding:11px 9px}
}
@media(forced-colors:active){input:checked+span{outline:2px solid Highlight;outline-offset:-4px}}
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
 <span class="tag">Order 8421<span> · Offline replay</span></span>
</header>
<main>
 <div class="hero">
  <div>
   <h1>One recount, <em>three decisions.</em></h1>
   <p>The warehouse withdrew a stock reservation and then confirmed it again.
    Could the order agent see a pause between those reports?</p>
  </div>
  <svg aria-hidden="true" viewBox="0 0 216 121" fill="none" stroke="#21534f"
   stroke-linecap="round" stroke-linejoin="round" stroke-width="2">
   <ellipse cx="115" cy="100" rx="77" ry="13" fill="#dceae1" stroke="none"/>
   <path stroke="#599588" stroke-dasharray="3 5" d="M9 86q42 13 45-30c1-16-24-14-17 2 4 11 32 4 47-8M170 55q27 0 30-34"/>
   <circle cx="9" cy="86" r="4" fill="#8cd1b0"/>
   <path d="m75 28 57-18 47 22-58 19z" fill="#ffdda1"/>
   <path d="m75 28 46 23v58L75 85z" fill="#efb970"/>
   <path d="m121 51 58-19v57l-58 20z" fill="#ffcf87"/>
   <path d="m96 21 48 23v17l6-6 6 2V40l-47-23z" fill="#fff4d5" stroke-width="1.5"/>
   <path d="m132 74 36-12v21l-36 12z" fill="#fffff9" stroke-width="1.5"/>
   <path d="M138 78v10m4-11v9m3-10v9m5-11v10m4-11v9m2-10v10m5-12v10" stroke-width="1.7"/>
   <path d="M87 81V65m-4 4 4-4 4 8m8 14V71m-4 4 4-4 4 8"/>
   <circle cx="196" cy="22" r="14" fill="#006458" stroke="none"/>
   <path d="m190 22 4 4 8-9" stroke="#fff" stroke-width="2.5"/>
  </svg>
 </div>
 <noscript>Enable JavaScript for this offline comparison.</noscript>
 <div id="demo" hidden>
  <div class="mode">
   <p id="saved">How did the agent save the reports?</p>
   <fieldset class="switch" id="mode" aria-labelledby="saved">
    <label><input name="mode" type="radio" value="separate" checked><span class="option">Two saves</span></label>
    <label><input name="mode" type="radio" value="together"><span class="option">One save</span></label>
    <label><input name="mode" type="radio" value="gap"><span class="option">Record gap</span></label>
   </fieldset>
  </div>
  <div class="grid">
   <section aria-labelledby="history">
    <div class="row">
     <h2 id="history">Decision history</h2>
     <p class="hint">Select a row to inspect its evidence.</p>
    </div>
    <div class="captions" aria-hidden="true"><span>Decision</span><span>Before</span><span>Between</span><span>After</span></div>
    <fieldset class="list" id="decisions">
     <legend class="sr">Choose a decision to inspect</legend>
     <label><input name="goal" type="radio" value="packing.ready" checked><span class="track"><span class="decision">Pack order</span></span></label>
     <label><input name="goal" type="radio" value="dispatch.ready"><span class="track"><span class="decision">Ship parcel</span></span></label>
     <label><input name="goal" type="radio" value="receipt.ready"><span class="track"><span class="decision">Email receipt</span></span></label>
    </fieldset>
   </section>
   <aside aria-labelledby="summary" aria-live="polite" aria-atomic="true" id="result">
    <p class="eyebrow" id="summary">What the agent recorded</p>
    <h2 id="outcome"></h2>
    <p id="reason"></p>
    <dl>
     <div><dt>Evidence changed</dt><dd id="count"></dd></div>
     <div><dt>Rule checks</dt><dd id="rules"></dd></div>
    </dl>
   </aside>
  </div>
  <section class="evidence" aria-live="polite" aria-atomic="true" aria-labelledby="evidence">
   <div class="row">
    <h2 id="evidence"></h2>
    <p id="change" class="tag"></p>
   </div>
   <div id="trail"></div>
   <ul class="kept" id="kept"></ul>
  </section>
  <details>
   <summary>See the rules and checked answers</summary>
   <p>Python checked this simulated order using the same messages and three different save histories.
    Each history supplies its own trusted target. In use, the reviewer needs an independent trusted source for that target.</p>
   <p>Ready means the rules support a decision. Wait means a required fact is missing.
    Each save triggers a rule check only if one of its inputs changes status.
    The counts exclude the initial setup and the work of verifying the messages.
    A gap preserves both endpoints and leaves any intermediate answers unconfirmed.</p>
   <h2>PremiseWire source</h2>
   <pre id="source"></pre>
   <h2>Watch report and selected receipts</h2>
   <pre id="report"></pre>
  </details>
 </div>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
"use strict";
const get=id=>document.getElementById(id);
const data=JSON.parse(get("data").textContent);
const selected=group=>get(group).querySelector("input:checked").value;
const names={"packing.ready":"packing","dispatch.ready":"shipping","receipt.ready":"emailing the receipt"};
const labels={supported:"Ready",unknown:"Wait",single:"Merged",missing:"Gap"};
const reasons={
 separate:"The agent checked packing and shipping after each save. The receipt only needed payment.",
 together:"The stock stayed reserved at every save. The agent updated the evidence for packing and shipping without rechecking the rules.",
 gap:"All three decisions started and ended ready. The missing record leaves any pause in between unconfirmed."
};
function make(tag,cls,text){
 const el=document.createElement(tag);
 el.className=cls;
 if(text!==undefined)el.textContent=text;
 return el;
}
function mark(stage,status){
 const node=make("span","mark "+(status==="unknown"?"wait":status),labels[status]);
 node.prepend(make("span","sr",stage+" "));
 return node;
}
function history(report,mode){
 const {steps,answers,work}=report;
 for(const input of get("decisions").querySelectorAll("input")){
  const goal=input.value;
  const {before,after}=answers[goal];
  let between=report.complete?"single":"missing";
  if(steps.length===2)between=steps[0].changes[goal]?.status??before;
  const row=input.nextElementSibling;
  row.replaceChildren(row.firstElementChild,mark("Before",before),mark("Between",between),mark("After",after));
 }
 const all=Object.values(answers);
 const paused=all.filter(a=>a.findings.returned==="yes").length;
 get("result").classList.toggle("caution",!report.complete||paused>0);
 get("outcome").textContent=!report.complete?"Incomplete history":paused?paused+" decisions paused":"No pause recorded";
 get("reason").textContent=reasons[mode];
 get("count").textContent=all.filter(a=>a.evidence_changed).length+" of "+all.length;
 get("rules").textContent=work.rules;
}
function evidence(report){
 const goal=selected("decisions");
 const before=data.before[goal],after=data.after[goal];
 const changed=report.answers[goal].evidence_changed;
 get("evidence").textContent="Evidence for "+names[goal];
 get("change").textContent=changed?"Reservation replaced":"Payment unchanged";
 const trail=get("trail"),kept=get("kept");
 trail.replaceChildren();
 if(changed){
  const marks=["Original reservation","Withdrawal","New reservation"];
  const ids=[...Object.keys(before.facts).filter(id=>!(id in after.facts)),...report.steps.flatMap(s=>s.events)];
  ids.forEach((id,i)=>{
   const quote=make("blockquote","");
   quote.append(make("span","label "+["old","withdraw","new"][i],marks[i]),data.messages[id]);
   trail.append(quote);
  });
 }
 kept.replaceChildren();
 for(const id of Object.keys(after.facts)){
  if(before.facts[id]!==after.facts[id])continue;
  const row=make("li","");
  row.append(make("span","marker","Kept"),data.messages[id]);
  kept.append(row);
 }
 get("report").textContent=JSON.stringify({report,before,after},null,2);
}
function draw(){
 const mode=selected("mode");
 const report=data.reports[mode];
 history(report,mode);
 evidence(report);
}
get("source").textContent=data.source;
get("mode").addEventListener("change",draw);
get("decisions").addEventListener("change",()=>evidence(data.reports[selected("mode")]));
draw();
get("demo").hidden=false;
</script>
</body>
</html>"""


def main():
    print(render())


if __name__ == "__main__":
    main()
