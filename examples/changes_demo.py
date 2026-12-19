"""Render a self-contained comparison of recorded and possible meeting histories."""

from pathlib import Path

from premisewire import canonical, parse, trace_changes
from premisewire.pilot_report import _integrity
from premisewire.protocol import decode

FIXTURES = Path(__file__).with_name("changes")
GOAL = "meeting.ready"


def _replay() -> dict:
    before, after = (
        parse((FIXTURES / name).read_text(encoding="utf-8")) for name in ("before.pw", "after.pw")
    )
    possible = trace_changes(before, after, GOAL)

    def steps(order):
        if order is None:
            return None
        return trace_changes(before, after, GOAL, order=order)["steps"]

    recorded = [steps(decode((FIXTURES / f"agent-{agent}.json").read_bytes())) for agent in "ab"]
    findings = {
        key: dict(
            result=row["result"],
            count=row["count"],
            yes=steps(row["yes"]),
            no=steps(row["no"]),
        )
        for key, row in possible["findings"].items()
    }
    return dict(
        goal=GOAL,
        messages={e.id: e.evidence for e in after[1]},
        start=possible["before"],
        end=possible["after"],
        orders=possible["orders"],
        recorded=recorded,
        findings=findings,
    )


def render() -> str:
    """Embed only this example's public messages, counts and step summaries."""
    page = _HTML
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DEMO__", canonical(_replay()).replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Did both agents see a conflict? · PremiseWire</title>
<style>
:root{
 color-scheme:light;--ink:#122f39;--teal:#006459;--muted:#476064;--line:#ccd8d3;
 --mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace
}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{max-width:1110px;margin:auto;padding:0 26px 36px;overflow-wrap:anywhere;
 background:#f5f7f3;color:var(--ink);font:16px/1.45 system-ui,-apple-system,sans-serif}
h1,h2,p,ol,blockquote,fieldset{margin:0;padding:0}
header,.brand,.status,.intro,.controls,.current,.note,.heading{display:flex;align-items:center;gap:10px}
header,.intro,.controls,.heading{justify-content:space-between}
header{padding:16px 0;border-bottom:1px solid var(--line)}
.brand{font-weight:760;font-size:21px;letter-spacing:-.045em;gap:7px}
.tag,.src,.change,.mini,.eyebrow{font:650 12px/1.4 var(--mono);letter-spacing:.045em;text-transform:uppercase}
.tag{color:var(--teal)}
h1{font:normal clamp(39px,5vw,62px)/1.07 Georgia,serif;letter-spacing:-.055em;
 margin:22px 0 10px;text-wrap:balance}
h1 em{color:var(--teal)}
p{color:var(--muted);text-wrap:pretty}
.intro{font-size:clamp(16px,1.45vw,19px);max-width:48em}
.controls{flex-wrap:wrap;margin:23px 0 13px}
fieldset{border:0;min-width:0;display:flex;gap:4px}
label{min-width:0;position:relative;cursor:pointer}
input,.reader{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
label>span{display:grid;place-items:center;padding:9px 16px;background:white;
 border:1px solid var(--line);border-radius:8px;min-height:44px;text-align:center;
 font-weight:630;font-size:15px;line-height:1.3}
label:hover>span{border-color:var(--teal)}
input:checked+span{background:var(--ink);border-color:var(--ink);color:white}
input:focus-visible+span,summary:focus-visible{outline:3px solid #2772bf;outline-offset:3px}
#steps label>span{min-width:44px;padding:9px 12px}
#steps input:checked+span{background:var(--teal);border-color:var(--teal)}
#questions{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
#questions label>span{justify-items:start;text-align:left;gap:5px;height:100%;padding:11px 14px}
#questions strong{font-variant-numeric:tabular-nums;color:var(--teal)}
#questions input:checked+span{background:#e0f5ea;box-shadow:inset 0 0 0 1px var(--teal);
 border-color:var(--teal);color:var(--ink)}
#explain{font-size:15px;margin:12px 0}
#pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}
article,.empty{min-width:0;display:flex;flex-direction:column;padding:17px 21px 13px;
 background:white;border-radius:16px;border:1px solid var(--line)}
h2{font-size:21px;line-height:1.25;letter-spacing:-.03em}
.eyebrow{color:var(--muted)}
.status{font-weight:700;line-height:1.25;text-transform:capitalize;gap:6px}
.status::before{display:grid;place-items:center;width:1.45em;height:1.45em;
 font:700 .78em/1 system-ui;border-radius:50%}
.unknown{color:#4c6068}
.unknown::before{background:#e8eef1;content:"?"}
.supported{color:#00604b}
.supported::before{background:#d4f0de;content:"✓"}
.refuted{color:#a32e3d}
.refuted::before{background:#ffe5e7;content:"×"}
.conflict{color:#934000}
.conflict::before{background:#ffebc4;content:"!"}
.current{margin:15px 0 11px;flex-wrap:wrap}
.current .status{font-size:26px;letter-spacing:-.03em}
.change,.mini,.src{color:var(--muted);font-size:11px}
.change{background:#edf2ee;padding:4px 7px;border-radius:5px}
blockquote{min-height:101px;padding:12px 14px;border-radius:9px;flex:1;
 background:#f3f6f2;font:19px/1.32 Georgia,serif}
.src{display:block;margin-bottom:6px;color:var(--teal)}
ol{list-style:none;margin-top:12px}
li{display:grid;grid-template-columns:22px 1fr auto;align-items:center;
 padding:7px 10px;min-height:35px;font-size:14px;border-radius:5px}
li .status{font-size:13px}
li[aria-current]{background:#e2f4ed;box-shadow:inset 3px 0 0 var(--teal);font-weight:650}
.later{color:#54696c}
.later small{font-size:13px}
.empty{background:#edf3ef;justify-content:center;padding:24px;gap:13px;
 border-style:dashed;border-color:#9eb2a8}
.empty h2{font:normal 33px/1.06 Georgia,serif}
.note{background:var(--ink);color:white;border-radius:14px;margin:14px 0;padding:17px 22px;gap:24px}
#position{flex:none;min-width:148px;color:#a4f4d0;font-weight:700}
#insight{color:white;font-size:15px}
details{margin-top:18px;border-top:1px solid var(--line);padding-top:15px}
summary{cursor:pointer;font-weight:630}
details p{margin-top:10px;max-width:75ch;font-size:15px}
@media(max-width:860px){
 body{padding:0 18px 30px}.controls{gap:12px}
 #pair{gap:10px}article,.empty{padding:15px}
 .current{gap:7px}.current .status{font-size:22px}
 .change{padding:4px}li{padding:7px;grid-template-columns:17px 1fr auto;font-size:13px}
 blockquote{font-size:18px;min-height:110px}#questions{grid-template-columns:1fr 1fr}
 #questions label>span{padding:9px 12px}
}
@media(max-width:740px){
 .controls{display:grid;grid-template-columns:1fr}
 .controls label{flex:1}
 #steps label>span{min-width:0;padding:9px 4px}
 .current,.heading{align-items:start;flex-direction:column;gap:5px}
 .note{display:block;padding:14px 16px}#insight{margin-top:6px}
}
@media(max-width:655px){
 body{padding:0 12px 28px}header{padding:13px 0}.brand{font-size:17px}.brand svg{width:24px}
 .tag{font-size:10px;letter-spacing:0}h1{font-size:36px;margin:16px 0 8px}
 .intro{font-size:15px}.controls{margin:16px 0 10px;gap:7px}
 label>span{font-size:14px;padding:8px 5px}
 #questions label>span{font-size:13px;padding:8px;align-content:space-between}
 #questions,#pair{gap:6px}#explain{font-size:14px}
 article,.empty{padding:12px 9px;border-radius:11px}
 h2{font-size:17px}.eyebrow,.src,.change{font-size:10px;letter-spacing:0}
 .current{margin:10px 0 8px}.current .status{font-size:clamp(17px,4.9vw,22px);gap:4px}
 blockquote{font-size:16px;min-height:137px;padding:9px}
 ol{margin-top:7px}li{font-size:12px;grid-template-columns:15px 1fr;
  padding:5px;min-height:62px;align-content:center;line-height:1.28;gap:2px}
 li .status,li small{grid-column:2;font-size:12px;gap:4px}.mini{font-size:10px}
 .empty{justify-content:start}.empty h2{font-size:25px}.empty p{font-size:15px}
}
@media(max-width:370px){
 .tag{max-width:94px;text-align:right}label>span{font-size:13px}
 .controls label>span{padding:9px 2px}#steps label:first-of-type,#steps label:last-of-type{flex:1.2}
 .current .status{font-size:16px}blockquote{min-height:160px;padding:8px}
 li{min-height:67px}.mini{font-size:9px}
}
@media(forced-colors:active){
 input:checked+span,li[aria-current]{outline:2px solid ButtonText;outline-offset:-5px}
}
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
 <h1>Did both agents see a <em>conflict?</em></h1>
 <p class="intro">Two agents decide if a meeting can go ahead. The same five messages reach their inboxes in different orders. Follow the host’s confirmation and the venue’s correction.</p>
 <noscript>Turn on JavaScript to replay the two inboxes offline.</noscript>
 <div id="replay" hidden>
  <div class="controls">
   <fieldset id="mode"><legend class="reader">Compare arrival orders</legend>
    <label><input name="mode" type="radio" value="recorded" checked><span>Two inboxes</span></label>
    <label><input name="mode" type="radio" value="possible"><span>All possible orders</span></label>
   </fieldset>
   <fieldset id="steps"><legend class="reader">Number of messages received</legend></fieldset>
  </div>
  <section id="possible" hidden>
   <fieldset id="questions"><legend class="reader">Choose a finding to explore</legend></fieldset>
   <p id="explain"></p>
  </section>
  <section id="pair" aria-label="Meeting decisions"></section>
  <div class="note">
   <div id="position"></div>
   <p id="insight"></p>
  </div>
  <div id="update" class="reader" role="status" aria-atomic="true"></div>
 </div>
 <details>
  <summary>How does the meeting decision work?</summary>
  <p>A free time slot, enough seats and a confirmed host support the meeting. A closure counts against it. The agent reports a conflict when both arguments hold. If only the closure stands, the answer is refuted. With neither argument, the answer is unknown.</p>
  <p>Each message can change the facts an agent has without changing its answer. The correction withdraws only the closure report. A return means the answer revisited any earlier value after leaving it, including unknown.</p>
  <p>These two inboxes are synthetic records. PremiseWire replays each supplied order separately. To study possible orders it keeps each sender’s messages in sequence and assumes no other timing constraints. Each count describes what could happen. We have no data on how frequently each order occurs.</p>
  <p>This page uses local, precomputed results for <code>meeting.ready</code> and makes no network requests.</p>
 </details>
</main>
<script type="application/json" id="demo">__DEMO__</script>
<script>
"use strict";
const get=id=>document.getElementById(id);
const demo=JSON.parse(get("demo").textContent);
const names={"desk:1":"Slot free","venue:1":"Enough seats","host:1":"Host confirms",
             "venue:2":"Room closed","venue:3":"Closure withdrawn"};
const questions={
 conflict:["Conflict appeared","A closure and the facts supporting the meeting were active together."],
 returned:["An answer returned","The answer revisited an earlier value after changing, including a return to unknown."],
 changed:["The answer changed","The inbox starts with no evidence and ends with support for the meeting."],
 evidence_only:["Facts changed alone","At least one step changed the facts while the answer stayed the same."]
};
const reason={
 changed:"Receiving all five messages in any order eventually gives the agents the same facts. Their answer must change from unknown to supported.",
 evidence_only:"The desk, the host or the venue can send the first message. Each adds a relevant fact, and none can decide the meeting alone."
};
const changes={verdict:"Answer changed",evidence:"Facts only",none:"No change"};
const make=(tag,cls,text)=>{
 const el=document.createElement(tag);
 if(cls)el.className=cls;
 if(text!==undefined)el.textContent=text;
 return el;
};
function option(group,name,value,title,initial,description){
 const label=make("label"),input=make("input"),caption=make("span","",title);
 input.setAttribute("aria-label",description);
 input.type="radio";input.name=name;input.value=value;input.checked=initial;
 label.append(input,caption);get(group).append(label);
 return caption;
}
const total=demo.recorded[0].length;
for(let i=0;i<=total;i++){
 option("steps","step",i,i===0?"Start":i===total?"Final":i,i===4,
        (i===0?"Start, ":i===total?"Final, ":"")+i+" of "+total+" messages");
}
for(const [key,[title]] of Object.entries(questions)){
 const count=demo.findings[key].count+" of "+demo.orders;
 option("questions","finding",key,title,key==="conflict",title+", "+count).append(make("strong","",count));
}
function lane(title,steps,n){
 if(!steps){
  const aside=make("aside","empty");
  aside.append(make("div","eyebrow","Why this holds"),
               make("h2","","All "+demo.orders+" agree"),
               make("p","",reason[chosen("finding")]));
  return aside;
 }
 const panel=make("article"),head=make("div","heading"),state=make("div","current");
 const quote=make("blockquote"),list=make("ol"),latest=steps[n-1];
 const status=latest?.status??demo.start;
 const host=steps.findIndex(s=>s.event==="host:1")+1;
 head.append(make("h2","",title),make("span","eyebrow","Host at step "+host));
 state.append(make("span","status "+status,status),
              make("span","change",latest?changes[latest.change]:"Starting point"));
 quote.append(make("span","src",latest?latest.event:"Empty inbox"),
              latest?"“"+demo.messages[latest.event]+"”":"Waiting for the first message.");
 steps.forEach(({event,status},i)=>{
  const item=make("li",i<n?"":"later");
  if(i+1===n)item.setAttribute("aria-current","step");
  item.append(make("span","mini",i+1),make("span","",names[event]),
              i<n?make("span","status "+status,status):make("small","","Later"));
  list.append(item);
 });
 panel.append(head,state,quote,list);
 return panel;
}
const insight=[
 "Neither agent has enough information yet. Select a number to deliver that many messages to each inbox.",
 "Both agents learn that the time is free. They still need a room that fits and a host who can attend.",
 "Both have enough seats and a free slot. Neither has heard from the host. The facts have changed twice while both answers stayed unknown.",
 "Agent A gets the host’s confirmation and can proceed. Agent B hears the room will close before hearing from the host.",
 "Agent A now has two opposing answers. Agent B has the correction and is still waiting for the host.",
 "Only Agent A saw a conflict. Both now support the meeting. The identical final evidence cannot tell us which agent saw a conflict."
];
const chosen=name=>document.querySelector('input[name="'+name+'"]:checked').value;
function draw(){
 const n=Number(chosen("step")),possible=chosen("mode")==="possible";
 const key=chosen("finding"),finding=demo.findings[key],pair=get("pair");
 get("possible").hidden=!possible;
 if(possible){
  const scope=finding.result==="always"?"Every complete order matches.":"Only the first example matches over all five steps.";
  get("explain").textContent=questions[key][1]+" "+scope;
  pair.replaceChildren(lane("Example A",finding.yes,n),lane("Example B",finding.no,n));
  get("insight").textContent="These are possible arrivals. The venue’s three messages must stay in sequence. The host and desk messages can arrive at any point. Only an arrival log can identify the actual order.";
 }else{
  pair.replaceChildren(lane("Agent A",demo.recorded[0],n),lane("Agent B",demo.recorded[1],n));
  get("insight").textContent=insight[n];
 }
 get("position").textContent=n+" of "+total+" messages";
 const panels=[...pair.querySelectorAll("article")].map(panel=>
   ["h2",".current .status",".change","blockquote"].map(selector=>
    panel.querySelector(selector).textContent).join(". "));
 get("update").textContent=[get("position").textContent,...panels,
  possible?get("explain").textContent:get("insight").textContent].join(". ");
}
get("replay").addEventListener("change",draw);
draw();
get("replay").hidden=false;
</script>
</body>
</html>"""


def main() -> None:
    print(render())


if __name__ == "__main__":
    main()
