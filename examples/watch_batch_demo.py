"""Review the same ferry decisions under three overnight publication histories."""

from premisewire import Journal, Watch, canonical, parse
from premisewire.pilot_report import _integrity

ROUTES = ("Aster", "Cedar", "Pine", "Reef")
GOALS = tuple(f"{r.lower()}.ready" for r in ROUTES)
HISTORY = ("singles", "pairs", "gaps")


def _source(shared):
    routes = [r.lower() for r in ROUTES]
    inputs = ["channel.open", *(f"{name}.open" for name in routes)]
    lines = ["wire 1 harbor", "source port " + " ".join(inputs)]
    for name in routes:
        lines.extend(
            [
                f"rule board_{name} {name}.ready <- channel.open & {name}.open",
                f"rule channel_{name} !{name}.ready <- !channel.open",
                f"rule berth_{name} !{name}.ready <- !{name}.open",
            ]
        )
    lines.append("")
    places = ["Main channel", *(f"{r} berth" for r in ROUTES)]
    for i, (atom, place) in enumerate(zip(inputs, places, strict=True), 1):
        lines.append(f'port:{i} + {atom} "{place} cleared for the night shift."')
    reasons = ("a depth check", "a debris check", "a buoy inspection", "a visibility check")
    for i, reason in enumerate(reasons):
        seq = len(inputs) + 2 * i + 1
        index = 0 if shared else i + 1
        prior = seq - 1 if shared and i else index + 1
        lines.extend(
            [
                f'port:{seq} - port:{prior} "{places[index]} clearance withdrawn for {reason}."',
                f'port:{seq + 1} + {inputs[index]} "{places[index]} cleared again after {reason}."',
            ]
        )
    return "\n".join(lines) + "\n"


def _scenario(shared):
    source = _source(shared)
    policy, events = parse(source)
    n = len(ROUTES) + 1
    opening = [dict(kind="commit", events=[e.id for e in events[:n]])]
    saved = Watch(Journal(policy, "ferries", events[:n], boundaries=opening), GOALS)
    suffix = [e.id for e in events[n:]]
    histories = {}
    receipts = None
    for mode in HISTORY:
        width = 1 if mode == "singles" else 2
        groups = [
            dict(kind="gap" if mode == "gaps" else "commit", events=suffix[i : i + width])
            for i in range(0, len(suffix), width)
        ]
        end = Journal(policy, "ferries", events, boundaries=opening + groups)
        plan = saved.plan(end, target=end.pin)
        data = end.update(saved.pin)
        view, report = saved.advance(data, target=end.pin)
        closing = {goal: view.receipt(goal) for goal in GOALS}
        if receipts is not None and receipts != closing:
            raise ValueError("same notices gave different closing receipts")
        receipts = closing
        for strategy in ("batch", "incremental"):
            other, row = saved.advance(data, target=end.pin, strategy=strategy)
            if row != report or closing != {goal: other.receipt(goal) for goal in GOALS}:
                raise ValueError("methods disagree")
        histories[mode] = dict(plan=plan, report=report)
    return dict(
        source=source,
        opening=opening,
        notices={e.id: e.evidence for e in events[n:]},
        histories=histories,
        receipts=receipts,
    )


def _replay():
    return dict(
        routes=dict(zip(GOALS, ROUTES, strict=True)),
        channel=_scenario(True),
        berths=_scenario(False),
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
<title>Morning ferry review · PremiseWire</title>
<style>
:root{--ink:#12383d;--green:#006458;--tone:#49656a;--edge:#cbd7d1;--paper:#f7f8f3;
 --mint:#def2e9;--mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace}
*{box-sizing:border-box}
body{margin:auto;max-width:1180px;padding:0 28px 24px;color:var(--ink);background:var(--paper);
 font:16px/1.45 system-ui,-apple-system,sans-serif;overflow-wrap:anywhere}
h1,h2,h3,p,fieldset,legend,blockquote,dl,dd,pre{margin:0;padding:0}
p{text-wrap:pretty}
header,.brand,.kicker,.hero,.controls,.switch,.heading,.legend,.board,article,dl>div,.confirmed{
 display:flex;align-items:center}
header,.hero,.heading,.controls,dl>div{justify-content:space-between}
header{border-bottom:1px solid var(--edge);padding:15px 0}
.brand{font-size:21px;letter-spacing:-.045em;font-weight:740;gap:8px}
.kicker,.small,.index{font:650 12px/1.4 var(--mono);text-transform:uppercase;letter-spacing:.05em}
.kicker{color:var(--green);gap:9px}
.dot{width:8px;height:8px;background:currentColor;border-radius:50%}
.hero{padding:19px 0 17px;gap:14px}
h1{font:normal clamp(41px,5.6vw,67px)/1.05 Georgia,serif;letter-spacing:-.054em}
h1 em{color:var(--green)}
.hero p{color:var(--tone);font-size:clamp(16px,1.6vw,19px);max-width:37em;margin-top:10px}
.scene{flex:none;width:30%;max-width:344px}
.controls{justify-content:flex-start;align-items:stretch;gap:25px;margin-bottom:17px}
fieldset{border:none;min-width:0}
.controls fieldset{display:flex;gap:13px;align-items:center;flex:1 auto}
.controls legend{float:left;font-size:15px;font-weight:650;letter-spacing:-.02em}
.switch{background:#e6ebe5;padding:4px;gap:3px;border-radius:12px;flex:1}
label{position:relative;cursor:pointer;min-width:0;flex:auto}
input,.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.switch span{display:grid;place-items:center;border-radius:9px;padding:8px 11px;min-height:44px;
 font-size:15px;font-weight:625;letter-spacing:-.02em;text-align:center}
label:hover input:not(:checked)+span{box-shadow:inset 0 0 0 1px #77948b}
.switch input:checked+span{color:white;background:var(--green)}
input:focus-visible+span,summary:focus-visible{outline:3px solid #315ca5;outline-offset:2px}
.layout{display:grid;grid-template-columns:1.9fr 1fr;gap:15px}
.paper,aside{min-width:0;padding:23px 25px;border-radius:18px}
.paper{background:white;border:1px solid var(--edge)}
h2{font-size:23px;letter-spacing:-.04em}
.legend{font-size:14px;font-weight:590;gap:7px}
.symbol{display:inline-grid;place-items:center;border-radius:8px;font:700 17px/1 system-ui;min-height:34px}
.go{background:var(--mint);color:#005b4a}
.wait{background:#ffe5bc;color:#7d4200}
.legend .symbol{min-height:23px;width:23px;font-size:14px;border-radius:6px}
.legend .wait{margin-left:5px;font-size:12px}
#summary,.hint,details p{color:var(--tone)}
#summary{margin-top:4px}
.board{margin:15px 0 9px;gap:6px}
#saves{display:flex;flex:1;gap:4px}
#ports,.column{display:grid;grid-template-rows:24px repeat(4,34px);gap:5px;align-items:center;
 padding:5px;border-radius:10px;border:1.5px solid transparent}
#ports{min-width:14%;padding-inline:0;font-weight:630}
#axis,.index{color:var(--tone);font-size:11px}
.column{align-items:stretch;text-align:center}
.column .index{display:grid;place-items:center}
#saves label{flex:1}
#saves input:checked+.column{background:#f5faf6;border-color:var(--green)}
#saves input:checked+.column .index{color:var(--green)}
.hint{font-size:14px;margin-bottom:13px}
article{border-top:1px solid var(--edge);padding-top:14px;align-items:baseline;gap:13px}
#stamp{color:var(--green);font-size:12px;min-width:14%;flex:none}
blockquote{font:normal 18px/1.33 Georgia,serif}
blockquote+blockquote{margin-top:4px}
aside{background:#10363c;color:white;display:flex;flex-direction:column;justify-content:space-between;gap:19px}
aside .small{color:#aedacc}
#method{font:normal clamp(33px,3.5vw,45px)/1.1 Georgia,serif;letter-spacing:-.045em;color:#ffe1a8;margin:7px 0 9px}
#reason{max-width:44ch}
dl>div{padding:8px 0;border-top:1px solid #ffffff36;gap:12px}
dt{color:#d5eee7;font-size:15px}
dd{font:normal 26px/1.1 Georgia,serif}
#criteria{margin-top:4px;color:#d5eee7;font-size:14px}
.confirmed{font-size:15px;gap:8px;font-weight:600}
.confirmed span{color:var(--ink);background:#a2eeca;border-radius:50%;display:grid;place-items:center;
 width:21px;height:21px;line-height:1}
details{margin-top:16px;padding-top:12px;border-top:1px solid var(--edge)}
summary{font-weight:650;cursor:pointer}
details p{margin:10px 0;max-width:83ch}
details h3{margin:16px 0 8px;font-size:17px}
pre{background:white;border-radius:12px;border:1px solid var(--edge);padding:15px;
 white-space:pre-wrap;font:13px/1.5 var(--mono)}
@media(max-width:1100px){
 body{padding-inline:20px}
 .paper,aside{padding:20px}.layout{gap:12px;grid-template-columns:1.8fr 1fr}
 .controls{gap:17px}.controls fieldset{display:block;flex:auto}
 .controls legend{float:none;margin-bottom:6px}
 .column{padding-inline:3px}#saves{gap:2px}.board{gap:3px}
}
@media(max-width:885px){
 .hero{padding:20px 0}.scene{width:27%}
 .layout{grid-template-columns:1fr}
 .paper,aside{padding:18px 20px}.paper{border-radius:15px}
 aside{display:grid;grid-template-columns:1fr 1fr;column-gap:24px;row-gap:15px}
 .math{grid-area:1/2/3/3;align-self:center}
 #reason{font-size:15px}
 .controls{margin-bottom:12px;gap:11px}
 .switch span{padding:6px 8px;font-size:14px}
 .column{padding-inline:4px}.board{gap:5px;margin:12px 0 8px}
 #saves{gap:4px}.symbol{min-height:30px}#ports,.column{grid-template-rows:22px repeat(4,30px)}
}
@media(max-width:675px){
 body{padding:0 14px 24px}
 header{padding:12px 0}.brand{font-size:18px;gap:6px}.brand svg{width:24px}
 .kicker{font-size:11px;letter-spacing:.02em}
 .hero{position:relative;padding:17px 0;display:block}
 .scene{width:39%;max-width:217px;position:absolute;top:27px;right:0}
 h1{font-size:clamp(32px,8vw,43px);max-width:60%}h1 em{display:block}
 .hero p{font-size:15px;margin-top:10px}
 .controls{display:grid;grid-template-columns:1fr;gap:9px}
 .controls legend{font-size:14px;margin-bottom:3px}
 .switch span{min-height:44px}
 .paper,aside{padding:15px;border-radius:14px}
 .heading{display:block}
 h2{font-size:20px}.legend{margin-top:7px;font-size:13px}
 .legend .symbol{min-height:20px;width:20px;font-size:12px}
 #summary{font-size:15px;margin-top:7px}
 #ports,.column{padding:4px 2px;grid-template-rows:24px repeat(4,29px);gap:4px;border-width:1px}
 #ports{font-size:14px}
 #saves{gap:2px}.board{margin-top:8px;gap:1px}
 .symbol{min-height:29px;border-radius:6px;font-size:14px}
 .wait{font-size:12px}.column{border-radius:7px}
 .index,#axis{letter-spacing:0}
 .hint{font-size:13px;margin-bottom:10px}article{display:block;padding-top:10px}
 #stamp{margin-bottom:4px;font-size:11px}
 blockquote{font-size:17px}
 aside{display:flex;gap:13px}.math{align-self:stretch}#method{font-size:33px;margin:4px 0}
 #reason{max-width:none}aside .small{font-size:11px}
 dl>div{padding:7px 0}dd{font-size:22px}details{margin-top:13px}
}
@media(max-width:440px){
 body{padding-inline:11px}
 .extra{display:none}
 .paper,aside{padding:14px 12px}
 #ports,.column{padding-inline:1px}.symbol{font-size:13px}
 .wait{font-size:11px}
 #saves{gap:1px}
 #ports{font-size:13px;min-width:45px}
 .switch span{padding-inline:3px}
}
@media(max-width:355px){
 .paper{padding-inline:9px}
 .switch span{font-size:13px}
 #ports{font-size:12px;min-width:39px}
 .hero p{font-size:14px}
}
@media(forced-colors:active){
 input:checked+span{outline:2px solid Highlight;outline-offset:-3px}
 input:focus-visible+span{outline-offset:1px;border:2px dotted CanvasText}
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
 <span class="kicker"><span class="dot"></span><span>Ferry desk<span class="extra"> · Offline replay</span></span></span>
</header>
<main>
 <div class="hero">
  <div>
   <h1>Four routes <em>at dawn.</em></h1>
   <p>All four ferry routes look ready this morning. Replay eight overnight notices to see which departures went on hold.</p>
  </div>
  <svg class="scene" aria-hidden="true" viewBox="0 0 344 130" fill="none" stroke-linecap="round" stroke-linejoin="round">
   <defs><clipPath id="water"><rect x="0" y="0" width="344" height="86"/></clipPath></defs>
   <circle cx="251" cy="59" r="49" fill="#ffcc79" clip-path="url(#water)"/>
   <path d="M19 88C30 80 61 59 80 66S108 84 133 80S163 61 187 67S202 79 226 74S243 60 261 59S290 65 326 88" fill="#cedfd4"/>
   <path d="M209 85L227 80L244 78L261 74L270 74L277 70L296 68L305 72L319 77L337 86" fill="#78ada1"/>
   <g stroke="#15504e" stroke-width="1.8">
    <path d="M278 69l4-27h9l4 25" fill="#fffdf6"/>
    <path d="M280 53h13l1 7h-15z" fill="#e88755"/>
    <path d="M280 42h13v-3h-13zM279 32l7.5-7 7.5 7z" fill="#154449"/>
    <path d="M282 39v-7h9v7" fill="#ffe59f"/>
    <path d="M35 43q10-3 14 6q4-9 13-9m4-15q7-1 11 6q4-8 10-6m68 11q7-1 11 5q3-7 10-6"/>
    <path d="M14 87h228m12 0h53m6 0h25M32 97h77m190 1h18m-38 7h22m-83 9h48m-214-7h73m-14 12h73"/>
   </g>
   <g stroke="#124549" stroke-width="2">
    <path d="M58 75h183l-14 27H86L70 94z" fill="#00695d"/>
    <path d="M72 74V56h112l20 18z" fill="#fffdf5"/>
    <path d="M126 56V39h47l11 17H126z" fill="#fffdf5"/>
    <path d="M120 39h59M66 56h119m-80-1V35h9v20" fill="#e7834f"/>
    <path d="M144 39V13l20 5-20 6" fill="#df7c41"/>
    <path d="M61 82h175" stroke="#fecc7e" stroke-width="4"/>
    <path d="M136 46h9v4h-9zM152 46h8v4h-8zM166 46h6l3 4h-9z
     M82 62h11v6H82zM100 62h11v6h-11zM118 62h11v6h-11zM136 62h11v6h-11zM154 62h11v6h-11zM172 62h11v6h-11z" fill="#2e7069"/>
    <path d="M205 74v-9h23v9m-12-8v8"/>
    <path d="M68 101q10 5 18 0t18 0t18 0t18 0t18 0t18 0t18 0t18 0t18 0t18 0t18 0" fill="#f7f8f3"/>
   </g>
   <path d="M93 110h69m8 0h13m17-1h32m19 6h12m-78 5h35m-174-11h15" stroke="#79b4a4" stroke-width="3"/>
  </svg>
 </div>
 <noscript>Enable JavaScript to explore this offline replay.</noscript>
 <div id="demo" hidden>
  <div class="controls">
   <fieldset id="scope">
    <legend>What changed?</legend>
    <div class="switch">
     <label><input type="radio" name="scope" value="channel" checked><span>Shared channel</span></label>
     <label><input type="radio" name="scope" value="berths"><span>Individual berths</span></label>
    </div>
   </fieldset>
   <fieldset id="history">
    <legend>How were notices saved?</legend>
    <div class="switch">
     <label><input type="radio" name="history" value="singles" checked><span>One by one</span></label>
     <label><input type="radio" name="history" value="pairs"><span>In pairs</span></label>
     <label><input type="radio" name="history" value="gaps"><span>With gaps</span></label>
    </div>
   </fieldset>
  </div>
  <div class="layout">
   <section class="paper" aria-labelledby="headline">
    <div class="heading">
     <h2 id="headline" aria-live="polite"></h2>
     <div class="legend" aria-hidden="true"><span class="symbol go">✓</span> Ready <span class="symbol wait">Ⅱ</span> Hold</div>
    </div>
    <p id="summary"></p>
    <div class="board">
     <div id="ports" aria-hidden="true"><span id="axis" class="small"></span></div>
     <fieldset id="saves"><legend class="sr">Select a column to read the notices</legend></fieldset>
    </div>
    <p class="hint">Select a column to inspect its notices.</p>
    <article aria-labelledby="stamp" aria-live="polite" aria-atomic="true">
     <h3 id="stamp" class="small"></h3>
     <div id="notices"></div>
    </article>
   </section>
   <aside aria-live="polite" aria-atomic="true" aria-labelledby="method">
    <div>
     <div class="small">Automatic choice</div>
     <h2 id="method"></h2>
     <p id="reason"></p>
    </div>
    <div class="math">
     <dl>
      <div><dt id="unit"></dt><dd id="savesCount"></dd></div>
      <div><dt>Possible rule checks</dt><dd id="possible"></dd></div>
      <div><dt>Checks needed for batch</dt><dd id="minimum"></dd></div>
     </dl>
     <p id="criteria"></p>
    </div>
    <p class="confirmed"><span aria-hidden="true">✓</span> Both methods agree</p>
   </aside>
  </div>
  <details>
   <summary>How the reviewer chose a method</summary>
   <p>The reviewer counts saves, including spans with a missing boundary. For each one it counts every rule that might depend on the notices, including rules on paths that remain inactive. It counts shared rules once per save.</p>
   <p id="formula"></p>
   <p>The choice comes before the answers. Processing a batch keeps the individual saves intact. Saving two notices together changes the history itself. The example compares answers and evidence under both methods. It does not measure speed.</p>
   <p>This is a simulation. The local example supplies both the checked history and its expected target. In use, a reviewer needs an independent trusted source for the target.</p>
   <h3>Example source</h3>
   <pre id="source"></pre>
   <h3>Plan, verified report and closing receipts</h3>
   <pre id="raw"></pre>
  </details>
 </div>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
"use strict";
const get=id=>document.getElementById(id);
const selected=name=>get(name).querySelector("input:checked").value;
const data=JSON.parse(get("data").textContent);
let picked=0;
function make(tag,cls,text){
 const el=document.createElement(tag);
 el.className=cls;
 if(text!==undefined)el.textContent=text;
 return el;
}
function inspect(){
 const item=data[selected("scope")];
 const {steps}=item.histories[selected("history")].report;
 const step=steps[picked];
 get("stamp").textContent=(step.kind==="gap"?"Gap ":"Save ")+(picked+1);
 get("notices").replaceChildren(...step.events.map(key=>make("blockquote","",item.notices[key])));
}
function board(report){
 const routes=Object.entries(data.routes);
 const statuses={};
 const holds={};
 const gap=!report.complete;
 get("axis").textContent=gap?"Gap":"Save";
 const ports=get("ports");
 ports.replaceChildren(get("axis"));
 for(const [goal,name] of routes){
  statuses[goal]=report.answers[goal].before;
  holds[goal]=0;
  ports.append(make("span","",name));
 }
 const controls=get("saves");
 controls.replaceChildren(controls.querySelector("legend"));
 report.steps.forEach(({changes},i)=>{
  const label=make("label","");
  const radio=make("input","");
  radio.name="save";
  radio.type="radio";
  radio.value=String(i);
  radio.checked=i===picked;
  const prefix=(gap?"End of gap ":"Save ")+(i+1);
  const spoken=[prefix];
  const column=make("span","column");
  column.setAttribute("aria-hidden","true");
  column.append(make("span","index",i+1));
  for(const [goal,name] of routes){
   const change=changes[goal];
   if(change){
    statuses[goal]=change.status;
    if(change.change==="verdict"&&change.status==="unknown")holds[goal]++;
   }
   const ready=statuses[goal]==="supported";
   column.append(make("span",ready?"symbol go":"symbol wait",ready?"✓":"Ⅱ"));
   spoken.push(name+(ready?" ready":" on hold"));
  }
  radio.setAttribute("aria-label",spoken.join(", "));
  label.append(radio,column);
  controls.append(label);
 });
 const count=Object.values(holds)[0];
 get("headline").textContent=gap?"Holds unconfirmed":!count?"No holds recorded":
  (count===1?"1 hold":count+" holds")+" per route";
 get("summary").textContent=gap?"Each column shows the end of a gap. Missing save boundaries leave any hold in between unconfirmed.":
  !count?"Each withdrawal and clearance arrived in one save. All routes stayed ready at each save.":
  selected("scope")==="channel"?"Every channel check paused all four routes until the port cleared them again.":
  "Each berth check paused just one route. The other three stayed ready.";
}
function method(plan){
 const {strategy,publications:n,rules:r,potential:p}=plan;
 const threshold=Math.max(8*n,4*r);
 const gap=selected("history")==="gaps";
 const batch=strategy==="batch";
 get("method").textContent=batch?"Batch":"Incremental";
 get("reason").textContent=batch?
  "The shared channel can affect all "+r+" rules at every save. The reviewer computes all saved states together and keeps each pause visible.":
  n<8?"Only "+n+(gap?" gap endpoints":" saves")+" need review. The reviewer checks one at a time and updates affected decisions.":
  "Each berth affects only "+(p/n)+" of "+r+" rules. The reviewer updates affected decisions one save at a time.";
 get("unit").textContent=gap?"Gap endpoints":"Saves";
 get("savesCount").textContent=n;
 get("possible").textContent=p;
 get("minimum").textContent=threshold;
 get("criteria").textContent=n<8?"Batch needs at least 8 saves.":batch?
  "Both thresholds are met. Each save still has its own result.":
  "The reviewer has enough saves. The possible rule checks fall below the threshold.";
 get("formula").textContent="Batch needs at least eight saves. Possible rule checks must reach both eight times the save count ("+
  8*n+") and four times the number of rules ("+4*r+"). This history has "+n+
  " saves or gap endpoints and "+p+" possible checks.";
}
function draw(){
 const item=data[selected("scope")];
 const row=item.histories[selected("history")];
 board(row.report);
 method(row.plan);
 inspect();
 get("source").textContent=item.source;
 get("raw").textContent=JSON.stringify({...row,receipts:item.receipts},null,2);
}
get("scope").addEventListener("change",draw);
get("history").addEventListener("change",()=>{
 const steps=data[selected("scope")].histories[selected("history")].report.steps;
 const prior=get("saves").querySelectorAll("input").length;
 picked=Math.floor(picked*steps.length/prior);
 draw();
});
get("saves").addEventListener("change",e=>{picked=Number(e.target.value);inspect()});
draw();
get("demo").hidden=false;
</script>
</body>
</html>"""


def main():
    print(render())


if __name__ == "__main__":
    main()
