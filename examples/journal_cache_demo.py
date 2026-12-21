"""Reuse one audio desk's observations for three possible front desk histories.

Run python -m examples.journal_cache_demo to generate the offline page. Pass --json
for the actual replay data. The synthetic pins stand in for independent trusted input.
"""

import argparse
from dataclasses import asdict

from premisewire import Journal, Watch, WireError, canonical, parse
from premisewire.pilot_report import _integrity

SOURCE = """wire 1 soundcheck
source sound passed
source wing fault
rule ready start <- passed
rule wait !start <- fault
sound:1 + passed "Lead mic A passed soundcheck."
wing:1 + fault "Mic A is cutting out. Please hold."
wing:2 - wing:1 "Correction. The fault is on spare mic B."
"""


def run():
    policy, events = parse(SOURCE)
    single = [dict(kind="commit", events=[e.id]) for e in events]
    audio = Journal(
        policy, "audio", events, boundaries=[dict(kind="commit", events=[e.id for e in events])]
    )
    opening = Journal(policy, "front", events[:1], boundaries=single[:1])
    prior = Watch(opening, ["start"])
    cases = {}
    for mode in ("separate", "atomic", "gap"):
        cuts = (
            single
            if mode == "separate"
            else [
                single[0],
                dict(kind="gap" if mode == "gap" else "commit", events=[e.id for e in events[1:]]),
            ]
        )
        end = Journal(policy, opening.receiver, events, boundaries=cuts)
        data = end.update(opening.pin, cached=True)
        checked, report = prior.advance(data, target=end.pin, cache=audio)
        inline = end.update(opening.pin)
        full, reference = prior.advance(inline, target=end.pin)
        receipt = checked.receipt("start")
        if (
            report != reference
            or receipt != full.receipt("start")
            or receipt != prior.receipt("start")
        ):
            raise RuntimeError("front desk replays disagree")
        # The event cache contributes evidence. It cannot choose the front desk's history.
        try:
            prior.advance(data, target=audio.pin, cache=audio)
        except WireError:
            pass
        else:
            raise RuntimeError("accepted the audio desk pin for the front desk")
        cases[mode] = dict(
            target=end.pin,
            cached=data.hex(),
            inline=inline.hex(),
            report=report,
            receipt=receipt,
            audio_pin_rejected=True,
        )
    return dict(
        policy=asdict(policy),
        source=SOURCE,
        receiver=opening.receiver,
        cache_receiver=audio.receiver,
        cache_frame=audio.update().hex(),
        cache_pin=audio.pin,
        opening_frame=opening.update().hex(),
        opening_pin=opening.pin,
        evidence={e.id: e.evidence for e in events},
        cases=cases,
    )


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
<title>Soundcheck · PremiseWire</title>
<style>
:root{--night:#171622;--paper:#f8f5ed;--ink:#221f30;--line:#cecaca;--muted:#605c67;
 --lilac:#c6b7ff;--orange:#ffab7f;--mint:#bce9c3;--mono:ui-monospace,Menlo,Consolas,monospace}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.46 "Helvetica Neue",Arial,sans-serif;overflow-wrap:anywhere}
h1,h2,h3,p,blockquote,pre,legend,ol,fieldset{margin:0;padding:0}
a{color:inherit;text-underline-offset:4px}
svg{display:block}
.wrap{width:89%;max-width:1110px;margin:auto}
header{background:var(--night);color:var(--paper)}
nav,.brand,.eyebrow,.line,.head,.source,.tag,.result,.transfer,footer{display:flex;align-items:center;gap:12px}
nav,.head,.source,footer{justify-content:space-between}
nav{min-height:64px;border-bottom:1px solid #44404e}
nav a,footer a{display:flex;align-items:center;min-height:44px}
.brand{font-size:1.26rem;letter-spacing:-.045em;font-weight:700;gap:9px}
nav a,footer,.mono,.eyebrow,.tag,.source,.key{font-family:var(--mono)}
nav a,footer{font-size:.8rem}
nav a{text-decoration:none;color:#e5defe}
nav a:hover{text-decoration:underline}
.hero{display:grid;grid-template-columns:minmax(0,1.38fr) minmax(0,1fr);align-items:center;gap:14px;padding:29px 0 33px}
.eyebrow,.tag,.source,.key{text-transform:uppercase;letter-spacing:.09em;font-size:.72rem;font-weight:600}
.eyebrow{color:var(--lilac);gap:10px;width:fit-content}
.eyebrow:before{content:"";height:10px;width:10px;border:2px solid currentColor;border-radius:50%}
h1,h2,h3{line-height:1.05;letter-spacing:-.055em;text-wrap:balance}
h1{margin:13px 0 14px;font-size:clamp(3.1rem,5.7vw,4.9rem);line-height:.99}
h1 i{font-family:Georgia,serif;font-weight:400;color:var(--orange);letter-spacing:-.06em}
p{text-wrap:pretty}
.hero p:last-child{font-size:clamp(1.025rem,1.5vw,1.18rem);line-height:1.45;max-width:53ch;color:#d8d4e0}
.poster{width:100%;max-height:250px}
fieldset{min-width:0;border:none}
.controls{margin:28px 0 22px}
legend{font-size:1.06rem;font-weight:600;letter-spacing:-.015em}
.switch{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;background:#e8e4dc;padding:4px;border-radius:12px}
label{cursor:pointer;position:relative;min-width:0}
input{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden;white-space:nowrap;margin:0}
label span{display:flex;min-height:44px;text-align:center;align-items:center;justify-content:center;padding:7px 12px;
 font-size:.93rem;font-weight:550;border-radius:9px;line-height:1.24}
label:hover span{background:#f6f3ee}
input:checked+span{background:var(--ink);color:white}
a:focus-visible,summary:focus-visible,input:focus-visible+span{outline:3px solid #b43b0c;outline-offset:3px}
nav a:focus-visible{outline-color:var(--orange)}
.board{display:grid;grid-template-columns:minmax(0,1.44fr) minmax(0,1fr);background:#fffefb;
 border:1px solid #d9d4ca;border-radius:17px;box-shadow:0 5px 16px #20142107}
.sheet,.answer{padding:26px 30px}
.source{color:var(--muted);font-size:.74rem;flex-wrap:wrap;gap:4px}
.source span:last-child{letter-spacing:.025em;text-transform:none;font-weight:500}
ol{list-style:none;margin-top:14px;position:relative}
ol:before{content:"";position:absolute;left:14px;top:17%;bottom:17%;border-left:1px solid #b5afb8}
.line{position:relative;display:grid;grid-template-columns:30px minmax(0,1fr) auto;gap:16px;padding:13px 0;min-height:78px}
.index{display:grid;place-items:center;border-radius:50%;height:30px;background:#fffefb;border:1px solid #bbb6bf;font-size:.72rem}
.key{color:var(--muted);font-size:.675rem;letter-spacing:.06em}
blockquote{font-size:1.02rem;line-height:1.35;letter-spacing:-.01em;margin-top:3px;text-wrap:pretty}
.tag{padding:5px 10px;color:#105735;background:#dcf2df;border-radius:5px;gap:6px;font-size:.71rem;letter-spacing:.045em;white-space:nowrap}
.tag:before{content:"✓";font-family:system-ui}
#desk[data-answer=yes] .middle{color:#88340f;background:#ffe0cd}
#desk[data-answer=yes] .middle:before{content:"Ⅱ"}
#desk[data-answer=no] .middle{color:#4a3479;background:#eae4fd}
#desk[data-answer=no] .middle:before{content:"+"}
#desk[data-answer=unknown] .middle{color:#464153;background:#ebe9ed}
#desk[data-answer=unknown] .middle:before{content:"?"}
.answer{display:flex;flex-direction:column;border-left:1px dashed #968b94;background:#e0d8ff;border-radius:0 16px 16px 0}
#desk[data-answer=yes] .answer{background:#ffdec8}
#desk[data-answer=unknown] .answer{background:#e9e5dc}
.answer .eyebrow,.reuse .eyebrow{color:var(--ink)}
.answer h2{font:400 clamp(2.3rem,4.15vw,3.65rem)/1.05 Georgia,serif;letter-spacing:-.065em;margin:24px 0 12px}
.answer p{font-size:1.05rem;line-height:1.45;margin-bottom:20px}
.answer .head{margin-top:auto;padding-top:15px;border-top:1px solid #21173133;font-size:.95rem;flex-wrap:wrap}
.answer strong{font-size:1.02rem}
.after{padding:17px 0 28px;color:var(--muted);font-size:.92rem}
.reuse{border-top:1px solid var(--line);padding:32px 0 0;margin-bottom:36px}
.reuse h2{font-size:clamp(2rem,3.2vw,2.65rem);margin:14px 0 16px}
.reuse h2 i{font-family:Georgia,serif;font-weight:400;letter-spacing:-.07em}
.transfer{justify-content:space-between;gap:6%;margin:24px 0;align-items:flex-start}
.reading,.try{flex:1;min-width:0}
.reading p,.try>p{color:#524d5b;margin:0 0 14px}
.meters{display:flex;gap:8%;margin:20px 0 14px}
.meters div{display:flex;flex-direction:column-reverse;gap:2px}
.meters strong{font-size:1.95rem;line-height:1.16;font-weight:550;letter-spacing:-.05em;font-variant-numeric:tabular-nums}
.meters .key{letter-spacing:.04em}
.switch.pins{grid-template-columns:repeat(2,1fr);margin-top:12px}
.try legend{font-size:1rem}
.result{align-items:start;gap:10px;padding-top:14px;font-size:.96rem}
.result strong{font-weight:650;color:#105735}
.result.bad strong{color:#9a310e}
.result .mono{font-size:.79rem;color:var(--muted);display:block;margin-top:7px}
details{border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
summary{cursor:pointer;padding:15px 2px;font-weight:550}
details p{max-width:77ch;font-size:.97rem;margin:0 0 16px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#ede9e1;font:13px/1.5 var(--mono);padding:16px;margin-bottom:16px}
footer{justify-content:space-between;color:var(--muted);gap:8px;flex-wrap:wrap;padding-bottom:16px;font-size:.74rem}
@media(min-width:940px){
 .controls legend{float:left;line-height:52px}
 .controls .switch{float:right;width:53%}
}
@media(max-width:1000px){
 .wrap{width:92%}.sheet,.answer{padding:22px}
 .line{gap:12px}.key{font-size:.65rem}
}
@media(max-width:939px){
 .controls legend{margin-bottom:10px}
 .hero{grid-template-columns:1.35fr 1fr}
 .board{grid-template-columns:1.35fr 1fr}
 .answer p,blockquote{font-size:1rem}
 .sheet,.answer{padding:21px}.transfer{gap:5%}.result{font-size:.91rem}
}
@media(max-width:760px){
 .wrap{width:89%}
 .hero{position:relative;display:block}
 .poster{position:absolute;right:0;width:37%;max-height:17vw;top:36px}
 h1{font-size:clamp(2.75rem,7.1vw,3.5rem);max-width:62%}
 .hero p:last-child{max-width:100%}
 .board{display:flex;flex-direction:column}
 .answer{border:none;border-top:1px dashed #968b94;border-radius:0 0 16px 16px}
 .answer h2{margin:12px 0 9px}
 .line{min-height:68px;padding:9px 0}
 .transfer{display:block}.try{margin-top:25px}
}
@media(max-width:540px){
 nav{min-height:56px}.brand{font-size:1.06rem;gap:6px}.brand svg{width:25px}nav a{font-size:.72rem}
 .hero{padding:22px 0 25px}.hero p:last-child{font-size:1rem}
 .poster{width:35%;max-height:20vw;top:41px}h1{font-size:clamp(1.86rem,7vw,2.45rem);max-width:63%}
 .eyebrow{font-size:.65rem;gap:8px}.eyebrow:before{height:8px;width:8px}
 .controls{margin:22px 0 16px}legend{font-size:1rem;line-height:1.35}
 label span{font-size:.87rem;padding:7px 3px}
 .sheet,.answer{padding:19px 16px}.source{font-size:.68rem}
 .line{grid-template-columns:minmax(0,1fr) auto;gap:0 8px;padding:11px 0;min-height:0}
 ol{margin-top:10px}ol:before,.index{display:none}
 blockquote{font-size:.96rem}.tag{font-size:.65rem;padding:5px 7px;gap:4px}
 .answer h2{font-size:2.1rem}.answer p{font-size:.97rem;margin-bottom:14px}
 .answer .head{font-size:.87rem;gap:6px}
 .answer strong{font-size:.9rem}
 .after{padding:12px 0 24px}.reuse{padding-top:24px;margin-bottom:22px}
 .meters{gap:6%}.meters strong{font-size:1.55rem}
}
@media(max-width:365px){.wrap{width:92%}.brand svg{width:21px}.brand{font-size:.99rem}.sheet,.answer{padding:16px 12px}.key{letter-spacing:.02em}}
@media(forced-colors:active){input:checked+span{outline:4px double Highlight;outline-offset:-5px}.tag{border:1px solid}.board,.answer{border-color:CanvasText}}
@media print{*{print-color-adjust:exact}.hero{padding:14px 0}.board,.reuse{break-inside:avoid}nav a,footer a{display:none}}
</style>
</head>
<body id="top">
<header>
  <div class="wrap">
    <nav aria-label="Page">
      <div class="brand">
        <svg aria-hidden="true" width="30" height="30" viewBox="0 0 30 30" stroke-width="3" stroke-linecap="round" fill="none">
          <path d="M3 12v6M9 7v16M15 3v24" stroke="#ffab7f"/>
          <path d="M21 8v14M27 12v6" stroke="#c6b7ff"/>
        </svg>
        PremiseWire
      </div>
      <a href="#reuse">Check the handoff ↓</a>
    </nav>
    <div class="hero">
      <div>
        <p class="eyebrow">Concert replay &nbsp;/&nbsp; Hall B</p>
        <h1>Was the show<br>put <i>on hold?</i></h1>
        <p>The audio desk and front desk have the same three messages about a microphone fault. Change how the front desk saved them to see what it can prove.</p>
      </div>
      <svg class="poster" aria-hidden="true" viewBox="0 0 430 250" fill="none">
        <defs>
          <pattern width="7" height="7" id="grain" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="2" r="1.25" fill="#171622"/>
          </pattern>
          <clipPath id="lens"><circle cx="215" cy="125" r="113"/></clipPath>
        </defs>
        <circle cx="215" cy="125" r="122" stroke="#655575" stroke-width="1.3" stroke-dasharray="1 5"/>
        <g clip-path="url(#lens)">
          <circle cx="215" cy="125" r="113" fill="#4d4077"/>
          <path d="M103 0 308 238H179L135 0" fill="#7b6fa4"/>
          <path d="M284 0 128 238H295L311 0" fill="#a999dc"/>
          <circle cx="215" cy="125" r="113" fill="url(#grain)" opacity=".33"/>
          <circle cx="215" cy="125" r="86" stroke="#c9b4ff" stroke-width="1.7"/>
          <path d="M40 190h350v65H40z" fill="#302845"/>
          <path d="M40 201h350M40 212h350M40 229h350" stroke="#8e80b9" stroke-width="1.5"/>
        </g>
        <g stroke-width="4" stroke-linecap="round">
          <path stroke="#ffab7f" d="M18 123h23m10-7v14m9-29v44m9-65v84m9-55v24m9-11v2m9-24v44m9-74v104m9-116v128m9-95v63m9-40v17m9-32v48m9-62v74m9-46v15m9-5h22"/>
          <path stroke="#d5c4ff" d="M259 123h17m10-8v17m9-45v73m9-83v92m9-108v122m9-75v29m9-18v7m9-28v47m9-64v80m9-58v37m9-30v22m9-12v4m9-3h25"/>
          <path stroke="#fef8dc" d="M81 39v18m-9-9h18m254 147v14m-7-7h14"/>
        </g>
        <g transform="rotate(17 214 119)" stroke="#171622" stroke-width="4" stroke-linejoin="round">
          <path d="M206 157h18v94h-18z" fill="#fff9df"/>
          <path d="M215 168v73M205 183h20" stroke-width="2"/>
          <path d="M158 93h13v12a44 44 0 0 0 88 0V93h13v12a57 57 0 0 1-114 0z" fill="#ffaf85"/>
          <rect x="173" y="21" width="84" height="120" rx="36" fill="#fff9df"/>
          <rect x="182" y="28" width="71" height="110" rx="32" fill="#ffab7f" stroke="none"/>
          <g stroke-width="6" stroke-linecap="round">
            <path d="M192 45h14m-21 12h21m-21 12h21m-21 12h21m-21 12h21m-21 12h21m-15 12h15"/>
            <path d="M226 45h14m-14 12h21m-21 12h21m-21 12h21m-21 12h21m-21 12h21m-21 12h14"/>
          </g>
          <path d="M216 34v95" stroke="#fff9df"/>
          <circle cx="166" cy="99" r="10" fill="#fef8dc"/>
          <circle cx="264" cy="99" r="10" fill="#fef8dc"/>
        </g>
      </svg>
    </div>
  </div>
</header>
<main class="wrap">
  <section aria-label="Front desk replay">
    <fieldset class="controls">
      <legend>How were the last two messages saved?</legend>
      <div class="switch">
        <label><input type="radio" name="mode" value="separate" checked><span>Separately</span></label>
        <label><input type="radio" name="mode" value="atomic"><span>Together</span></label>
        <label><input type="radio" name="mode" value="gap"><span>Unknown</span></label>
      </div>
    </fieldset>
    <div class="board" id="desk" aria-live="polite" aria-atomic="true">
      <div class="sheet">
        <div class="source">Front desk <span>Lead mic A</span></div>
        <ol>
          <li class="line">
            <span class="index mono" aria-hidden="true">01</span>
            <div><div class="key">Soundcheck</div><blockquote id="check"></blockquote></div>
            <span class="tag" id="opening"></span>
          </li>
          <li class="line">
            <span class="index mono" aria-hidden="true">02</span>
            <div><div class="key">Fault report</div><blockquote id="fault"></blockquote></div>
            <span class="tag middle" id="during"></span>
          </li>
          <li class="line">
            <span class="index mono" aria-hidden="true">03</span>
            <div><div class="key">Correction</div><blockquote id="fix"></blockquote></div>
            <span class="tag" id="closing"></span>
          </li>
        </ol>
      </div>
      <div class="answer">
        <span class="eyebrow">Recorded hold</span>
        <h2 id="answer"></h2>
        <p id="why"></p>
        <div class="head">Final decision <strong id="decision"></strong></div>
      </div>
    </div>
    <p class="after">The first and last receipts show the same passing test. Comparing just those two receipts would miss a temporary hold.</p>
  </section>
  <section class="reuse" id="reuse" aria-labelledby="handoff">
    <div class="eyebrow">Evidence handoff</div>
    <h2 id="handoff">One set of messages. <i>Two histories.</i></h2>
    <div class="transfer">
      <div class="reading">
        <p>The audio desk saved all three messages together. A reviewer can reuse that checked copy to verify the front desk’s update.</p>
        <div class="meters">
          <div><span class="key">Reuse events</span><strong id="small"></strong></div>
          <div><span class="key">Send in full</span><strong id="large"></strong></div>
        </div>
        <p>Both sizes cover the last two messages. They exclude the cost of building and keeping the local copy.</p>
      </div>
      <div class="try">
        <p>A pin identifies a particular saved history. Try verifying the front desk update with each desk’s final pin.</p>
        <fieldset>
          <legend>Which pin should the reviewer use?</legend>
          <div class="switch pins">
            <label><input type="radio" name="pin" value="front" checked><span>Front desk</span></label>
            <label><input type="radio" name="pin" value="audio"><span>Audio desk</span></label>
          </div>
        </fieldset>
        <div class="result" id="result" role="status" aria-atomic="true">
          <p><strong id="validation"></strong> <span id="reason"></span><span class="mono" id="fingerprint"></span></p>
        </div>
      </div>
    </div>
    <details>
      <summary>Inspect the replay data</summary>
      <p>The report and receipt come from the verified front desk replay. The <code>accepted</code> field shows whether your chosen pin passed the same check in the Python simulation. A live reviewer needs an independently trusted front desk pin.</p>
      <pre id="raw"></pre>
    </details>
  </section>
</main>
<footer class="wrap"><span>PremiseWire · Offline simulation</span><a href="#top">Back to top ↑</a></footer>
<noscript>Enable JavaScript to explore the saved results offline.</noscript>
<script type="application/json" id="data">__DATA__</script>
<script>
"use strict";
const el=id=>document.getElementById(id);
const text=(id,value)=>{el(id).textContent=value};
const selected=name=>document.querySelector('input[name="'+name+'"]:checked').value;
const data=JSON.parse(el("data").textContent);
const holds={
  yes:["Hold","Yes, briefly.","The fault appeared in its own save. It conflicted with the passing test. The next save withdrew the report and cleared mic A."],
  no:["Joint save","No hold.","The desk saved the fault and its withdrawal together. The reviewer saw a single update that left mic A cleared."],
  unknown:["Unknown","Uncertain.","Both messages reached the desk. A gap in the record means we cannot tell whether the desk published a hold in between."]
};
const verdicts={supported:"Ready",conflict:"Hold"};
text("check",data.evidence["sound:1"]);
text("fault",data.evidence["wing:1"]);
text("fix",data.evidence["wing:2"]);
function draw(){
  const mode=selected("mode"), row=data.cases[mode], answer=row.report.answers.start;
  const finding=answer.findings.conflict;
  const [middle,headline,why]=holds[finding];
  el("desk").dataset.answer=finding;
  text("opening",verdicts[answer.before]);
  text("during",middle);
  text("closing",verdicts[answer.after]);
  text("answer",headline);
  text("why",why);
  text("decision",verdicts[answer.after]+" to start");
  text("small",row.cached.length/2+" bytes");
  text("large",row.inline.length/2+" bytes");
  const audio=selected("pin")==="audio", pin=audio?data.cache_pin:row.target;
  const rejected=audio&&row.audio_pin_rejected;
  el("result").classList.toggle("bad",rejected);
  text("validation",rejected?"Rejected.":"Verified.");
  text("reason",rejected?"The audio desk’s pin identifies its own history. The reviewer needs the front desk’s pin.":"The update reaches the selected front desk history. Its final receipt matches full replay.");
  text("fingerprint","Pin "+pin.slice(0,9)+"…"+pin.slice(-7));
  text("raw",JSON.stringify({source:data.source, audioPin:data.cache_pin, openingPin:data.opening_pin,
    frontHistory:mode, suppliedPin:pin, accepted:!rejected, ...row},null,2));
}
document.addEventListener("change",draw);
draw();
</script>
</body>
</html>"""


if __name__ == "__main__":
    main()
