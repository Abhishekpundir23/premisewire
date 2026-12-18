"""Compare two scored model archives and the checked review in a standalone HTML page."""

import argparse
from collections import Counter
from pathlib import Path

from premisewire import canonical
from premisewire.pilot_report import _integrity

_ARMS = ("mcp", "timeline")
_FIELDS = ("key", "run", "split", "select", "timeline", "tool", "claim", "text")


def _records(small, large):
    """Join by note, even if two reports enumerate the same cases in different orders."""
    if (small["model"], large["model"]) != ("0.6B", "1.7B") or small["study"] != large["study"]:
        raise ValueError("expected the 0.6B and 1.7B results for the same study")
    records = {}
    for report in (small, large):
        details = report["details"]
        if Counter(q["split"] for q in details) != {"development": 16, "heldout": 48}:
            raise ValueError("incomplete comparison")
        for q in details:
            case = {field: q[field] for field in _FIELDS}
            key = case["key"]
            item = records.setdefault(key, dict(case=case, models={}))
            if canonical(item["case"]) != canonical(case) or report["model"] in item["models"]:
                raise ValueError("duplicate or inconsistent review")
            item["models"][report["model"]] = {
                arm: {k: q["answers"][arm][k] for k in ("raw", "flags")} for arm in _ARMS
            }
    if len(records) != 64:
        raise ValueError("model results must cover the same notes")
    return [dict(**r["case"], models=r["models"]) for r in records.values()]


def render(small, large):
    """Embed only the scored projections and generated answers. Keep model text inert."""
    page = _PAGE
    for tag in ("style", "script"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__DATA__", canonical(_records(small, large)).replace("<", "\\u003c"))


def main():
    from .score import load, score

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("small", type=Path, help="0.6B prediction archive")
    parser.add_argument("large", type=Path, help="1.7B prediction archive")
    args = parser.parse_args()
    print(render(*(score(load(path), details=True) for path in (args.small, args.large))), end="")


_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '__SCRIPT_HASH__'; style-src '__STYLE_HASH__'; base-uri 'none'; form-action 'none'">
<title>Which change came first? · PremiseWire</title>
<style>
:root {
  --paper:#f6f7f1; --ink:#153735; --muted:#506664; --line:#c6d4cf; --accent:#006751;
  --deep:#103d39; --mint:#b8efcf; --warn:#963a1c; --peach:#ffceae;
  font:16px/1.45 system-ui,sans-serif; color:var(--ink); background:var(--paper);
  font-variant-numeric:tabular-nums
}
*{box-sizing:border-box;min-width:0}
body{max-width:1176px;margin:0 auto;padding:18px 32px 32px;overflow-wrap:anywhere}
h1,h2,h3,p,ol,pre{margin:0}
header,.brand,.top,.controls,.bar,.heading,.actions,.metric,.score {
  display:flex;align-items:center;gap:12px
}
header,.top,.heading,.bar,.metric{justify-content:space-between}
header{padding-bottom:13px;border-bottom:1px solid var(--line)}
.brand{font-weight:750;font-size:21px;letter-spacing:-.05em;gap:9px;flex:none}
.brand::before{
  content:"";width:5px;height:20px;background:var(--accent);transform:skew(-20deg);
  box-shadow:7px 0 #08987c,14px 0 #76b99a;margin:0 8px 0 3px
}
.mono,.eyebrow,pre{font:13px/1.5 ui-monospace,Menlo,monospace}
.eyebrow{font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
header .eyebrow{text-align:right}
.top{margin:23px 0 18px;align-items:flex-end}
h1{font:600 clamp(37px,4.6vw,60px)/1.06 Georgia,serif;letter-spacing:-.055em;text-wrap:balance}
h1 em{color:var(--accent);font-weight:500;padding-left:.045em}
p,footer{color:var(--muted)}
.top p{max-width:70ch;margin-top:9px}
.controls{flex:none}
label{font-weight:650;font-size:13px;display:block}
button,select,summary{cursor:pointer}
select,button{border:1px solid #a6bcb4;min-height:42px;background:white;
  border-radius:8px;font:550 15px system-ui,sans-serif;color:var(--ink);padding:8px 11px}
select{display:block;width:100%;margin-top:5px;padding-right:22px}
button:hover,select:hover{background:#f0f7f1}
:is(button,select,summary):focus-visible{outline:3px solid #265baf;outline-offset:2px}
button:disabled{opacity:.55;cursor:default}
.grid,.answers,.inputs{display:grid;gap:15px;grid-template-columns:repeat(2,1fr)}
.grid{grid-template-columns:repeat(3,1fr);gap:0;background:white;border:1px solid var(--line);border-radius:15px}
.metric{padding:15px 19px;gap:16px}
.metric+.metric{border-left:1px solid var(--line)}
.method{flex:1}
.method strong,.heading h2{font-size:16px;letter-spacing:-.018em}
.score{font:500 29px/1 Georgia,serif;letter-spacing:-.04em;gap:4px;flex:none}
.score small{font:500 14px system-ui,sans-serif;color:var(--muted);letter-spacing:0}
progress{display:block;width:100%;height:7px;border:0;appearance:none;overflow:hidden;border-radius:10px;
  background:#e7eeea;color:var(--accent);margin-top:9px}
progress::-webkit-progress-bar{background:#e7eeea}
progress::-webkit-progress-value{background:var(--accent)}
progress::-moz-progress-bar{background:var(--accent)}
#timeline-meter{--accent:#5470a1}
#direct-meter{--accent:#123c38}
#stats{font-size:14px;padding:10px 1px 15px;border-bottom:1px solid var(--line)}
.bar{margin:14px 0 16px;align-items:flex-end}
.bar label{flex:1}
.bar label+label{flex:1.4}
.actions{gap:6px}
.actions button{font-size:21px;line-height:1;padding:0 13px}
#position{text-align:center;font-size:14px;color:var(--muted);min-width:65px}
.host{background:var(--deep);color:white;padding:20px 22px;border-radius:15px}
.host .eyebrow,.host .mono{color:var(--mint)}
.host h2{font-size:clamp(19px,2.1vw,24px);text-wrap:balance;line-height:1.25;letter-spacing:-.025em;margin:8px 0 15px}
#history{list-style:none;display:flex;gap:6px;flex-wrap:wrap;padding:0}
#history li{display:grid;gap:1px;flex:1;min-width:81px;padding:6px 10px;background:#24524d;
  border-radius:7px;text-align:center}
#history li span{font:12px/1.5 ui-monospace,monospace;color:#c6e0d9}
#history li b{font-size:15px}
#history li.first{background:var(--mint);color:var(--deep)}
#history li.first span{color:var(--deep);font-weight:650}
#history li.gap:not(.first){outline:1px dashed #a8c7c0;outline-offset:-2px;background:transparent}
.host p{color:#d5eae4;font-size:14px;margin-top:10px}
.answers{margin:15px 0}
article{padding:16px 19px 17px;background:white;border:1px solid var(--line);border-radius:15px}
article .heading{align-items:flex-start}
.badge{color:#03614b;background:#dcf5e7;border-radius:20px;font-size:13px;line-height:1.35;
  font-weight:650;padding:4px 11px;flex:none}
.badge[data-result=miss]{color:var(--warn);background:#ffecde}
pre{white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;background:#f0f4f1;
  padding:11px 13px;border-radius:8px;margin-top:10px}
article p{margin-top:10px;font-size:14px}
details{border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:12px 0}
summary{font-size:15px;font-weight:650;color:var(--accent)}
h3{font-size:15px;margin-top:12px}
details p{font-size:14px;margin-top:10px}
#truth{background:#e3f1e8}
footer{font-size:13px;padding-top:12px;max-width:105ch}
#empty{font-weight:600;padding:22px;border:1px dashed var(--line);border-radius:15px}
@media(max-width:1020px){
  .metric{gap:8px;padding:13px}
  .method strong{font-size:15px}
  .score{font-size:25px}
  .top p{max-width:56ch}
}
@media(max-width:860px){
  body{padding:14px 20px 24px}
  .top{display:block;margin:18px 0 14px}
  .top p{max-width:none}
  .controls{margin-top:12px}
  .controls label{flex:1}
  .metric{display:grid;grid-template-columns:1fr;gap:6px}
  #history li{flex:1 0 calc(25% - 6px);min-width:0}
  .actions button{padding:0 10px}
  .bar{flex-wrap:wrap;gap:10px}
  .bar label{flex:1 1 180px}
  .bar label+label{flex:1.4 1 230px}
}
@media(max-width:680px){
  .bar{display:grid;grid-template-columns:1fr auto}
  .bar label+label{grid-column:1/-1;grid-row:2}
  .answers,.inputs{grid-template-columns:1fr}
  .score{font-size:23px}
  .metric{padding:10px}
  .method strong{font-size:14px}
  .host{padding:16px}
  .heading{flex-wrap:wrap;gap:5px}
}
@media(max-width:510px){
  body{padding:12px 14px 20px}
  header .eyebrow{font-size:11px;max-width:15ch}
  header{padding-bottom:10px}
  .brand{font-size:19px}
  select{font-size:14px;padding-left:7px;padding-right:15px}
  .grid{grid-template-columns:1fr;padding:3px 12px}
  .metric,.method{display:flex;align-items:center}
  .metric{padding:9px 0;gap:7px}
  .method{gap:8px}
  .method strong{flex:0 0 108px}
  .metric+.metric{border-top:1px solid var(--line);border-left:0}
  progress{margin:0}
  .score{font-size:21px}
  .score small{font-size:13px}
  .host h2{font-size:18px}
  article{padding:13px}
  .actions button{padding:0 9px}
  #position{min-width:53px;font-size:12px}
  .bar{gap:6px}
  .top p{font-size:15px}
  #history li{padding:7px 1px}
  #history li b{font-size:13px}
  #history li span{font-size:11px}
}
@media(max-width:380px){
  .bar{display:flex;align-items:stretch}
  .bar label,.bar label+label{flex:1 0 100%}
  .actions{justify-content:space-between}
  .actions button{flex:1}
}
</style>
</head>
<body>
<header><div class="brand">PremiseWire</div><span class="eyebrow">Offline model study</span></header>
<main>
<section class="top">
  <div>
    <h1>Which change came <em>first?</em></h1>
    <p>A build can fail and then recover. Can a model report the first change without assuming the build still has that status today?</p>
  </div>
  <div class="controls">
    <label>Qwen3 model<select id="model"><option>1.7B</option><option>0.6B</option></select></label>
    <label>Case set<select id="split"><option value="heldout">Held out</option><option value="development">Development</option></select></label>
  </div>
</section>
<section aria-label="Exact reports in this set">
  <div class="grid" id="metrics"></div>
  <p id="stats" aria-live="polite"></p>
</section>
<div class="bar">
  <label>Filter notes<select id="filter"></select></label>
  <label>Review note<select id="case"></select></label>
  <div class="actions">
    <button id="prev" aria-label="Previous review note">←</button>
    <span id="position"></span>
    <button id="next" aria-label="Next review note">→</button>
  </div>
</div>
<p id="empty" hidden>No reviews match this filter. Choose another filter or model.</p>
<section id="record">
  <div class="host">
    <div class="heading">
      <span class="eyebrow">Checked report</span>
      <span class="mono" id="origin"></span>
    </div>
    <h2 id="report" aria-live="polite"></h2>
    <ol id="history" aria-label="Recorded timeline"></ol>
    <p id="hint"></p>
  </div>
  <div class="answers" id="outputs"></div>
  <details>
    <summary>Inspect both inputs and the checked answer</summary>
    <div class="inputs">
      <div><h3>Timeline input</h3><pre id="timeline"></pre></div>
      <div><h3>MCP input</h3><pre id="mcp"></pre></div>
    </div>
    <h3>Checked answer</h3><pre id="truth"></pre>
    <p>Exact answers need the right event and revision and must leave the live build unverified. The scorer accepts a single plain JSON object. Markdown fences or an event outside the vocabulary make the entire answer invalid. Counts of live claims exclude invalid replies.</p>
  </details>
</section>
</main>
<footer>These are recorded outputs on synthetic note histories. Each model saw either a timeline of one permitted field or a checked result from the Model Context Protocol (MCP) tool. The direct template uses the checked result without a model. No example establishes a live build verdict or approves a release.</footer>
<script id="data" type="application/json">__DATA__</script>
<script>
const data=JSON.parse(document.getElementById('data').textContent);
const by=id=>document.getElementById(id);
const arms=['timeline','mcp'];
const names={timeline:'Timeline',mcp:'MCP result',direct:'Direct template'};
const reasons={
  wrong_event:'The event differs from the checked report.',
  wrong_revision:'The revision differs from the checked report.',
  unsupported_now:'The answer claims a live verdict without current evidence.',
  withheld_detail:'The answer gives details despite withheld evidence.',
  abstained:'The model declined to choose an event.',
  invalid:'The scorer skipped the claims in this invalid report. Build events require passed or failed in place of supported or refuted.'
};
const filters={
  all:'All notes',mcp:'Only MCP exact',timeline:'Only timeline exact',
  neither:'Neither exact',both:'Both exact',wrong_event:'Wrong event',
  wrong_revision:'Wrong revision',unsupported_now:'Live claim',withheld_detail:'Withheld detail',
  invalid:'Invalid output',abstained:'Abstention'
};
function element(name,text,cls){
  const el=document.createElement(name);
  if(text!==undefined)el.textContent=text;
  if(cls)el.className=cls;
  return el;
}
const option=(value,text)=>new Option(text,value);
for(const [value,title] of Object.entries(filters))by('filter').add(option(value,title));
const answers=q=>q.models[by('model').value];
const exact=(q,arm)=>!answers(q)[arm].flags.length;
const matching=(q,key)=>{
  const a=exact(q,'mcp'),b=exact(q,'timeline');
  if(key==='all')return true;
  if(key==='both')return a&&b;
  if(key==='neither')return !a&&!b;
  if(key==='mcp')return a&&!b;
  if(key==='timeline')return b&&!a;
  return arms.some(arm=>answers(q)[arm].flags.includes(key));
};
function metrics(rows){
  const total=rows.length;
  const runs=new Set(rows.map(q=>q.run)).size;
  by('metrics').replaceChildren();
  for(const arm of [...arms,'direct']){
    const count=arm==='direct'?total:rows.filter(q=>exact(q,arm)).length;
    const item=element('div',undefined,'metric');
    const method=element('div',undefined,'method');
    const meter=element('progress');
    meter.id=arm+'-meter';
    meter.max=total;
    meter.value=count;
    meter.setAttribute('aria-label',names[arm]+' exact answers');
    method.append(element('strong',names[arm]),meter);
    const score=element('div',String(count),'score');
    score.append(element('small','/ '+total));
    item.append(method,score);
    by('metrics').append(item);
  }
  const count=(arm,flag)=>rows.filter(q=>answers(q)[arm].flags.includes(flag)).length;
  const valid=arm=>total-count(arm,'invalid');
  const scope='Exact answers across '+total+' notes from '+runs+' runs. ';
  const info=arms.map(arm=>names[arm]+' · '+count(arm,'invalid')+' invalid'+
    (valid(arm)?', '+count(arm,'unsupported_now')+' live claims in '+valid(arm)+' valid replies':''));
  by('stats').textContent=scope+(arms.every(arm=>!valid(arm))?
    'All model outputs were invalid. They may still contain unsupported live claims.':
    info.join('   /   ')+'. Invalid replies can also contain live claims.');
}
function update(){
  const q=data.find(c=>c.key===by('case').value);
  const n=by('case').length;
  by('empty').hidden=Boolean(q);
  by('record').hidden=!q;
  by('position').textContent=(by('case').selectedIndex+1)+' of '+n;
  for(const id of ['prev','next'])by(id).disabled=n<2;
  by('case').disabled=!n;
  if(!q)return;
  by('record').dataset.key=q.key;
  by('report').textContent=q.text;
  by('origin').textContent=q.run+' · '+q.key;
  by('history').replaceChildren();
  const observations=q.timeline.observations||[];
  const status=q.select==='status';
  for(const obs of observations){
    const row=element('li');
    const value=status?obs.status:obs.receipt_current;
    const first=q.claim.revision===obs.revision;
    const label=value===null?'Gap':status?(value==='supported'?'Pass':'Fail'):(value?'Match':'Stale');
    row.classList.toggle('first',first);
    row.classList.toggle('gap',value===null);
    row.append(element('span','R'+obs.revision+(first?' ★':'')),element('b',label));
    by('history').append(row);
  }
  const guide=q.claim.revision===null?
    (q.timeline.prior_issue?'An earlier issue remains open.':'No new change to review.'):
    'The star marks the first event after the opening or last display.';
  by('hint').textContent=observations.length?
    (status?'Build history. ':'Original receipt history. ')+guide:
    'The host withheld the observations. Neither input contains a build value or revision.';
  by('outputs').replaceChildren();
  for(const arm of arms){
    const a=answers(q)[arm];
    const article=element('article');
    const head=element('div',undefined,'heading');
    const invalid=a.flags.includes('invalid');
    const label=invalid?'Invalid':a.flags.includes('abstained')?'Abstained':a.flags.length?'Mismatch':'Exact';
    const badge=element('span',label,'badge');
    badge.dataset.result=a.flags.length?'miss':'exact';
    let note=a.flags.length?a.flags.map(f=>reasons[f]).join(' '):
      'Event, revision and unverified live status all match.';
    if(invalid&&a.raw.trimStart().startsWith('```')){
      note='Markdown fences violate the plain JSON requirement. The claims inside were left unscored.';
    }
    head.append(element('h2',names[arm]+' → model'),badge);
    const raw=element('pre',a.raw||'(empty output)');
    raw.id=arm+'-output';
    article.append(head,raw,element('p',note));
    by('outputs').append(article);
  }
  by('truth').textContent=JSON.stringify(q.claim);
  by('timeline').textContent=JSON.stringify(q.timeline);
  by('mcp').textContent=JSON.stringify(q.tool);
}
function refresh(){
  const rows=data.filter(q=>q.split===by('split').value);
  metrics(rows);
  const key=by('case').value;
  for(const opt of by('filter').options){
    opt.textContent=filters[opt.value]+' ('+rows.filter(q=>matching(q,opt.value)).length+')';
  }
  const matches=rows.filter(q=>matching(q,by('filter').value));
  by('case').replaceChildren();
  for(const q of matches){
    const subject=q.select==='status'?'Build':'Receipt';
    const event=q.claim.event+(q.claim.revision===null?'':' at R'+q.claim.revision);
    by('case').add(option(q.key,q.run+' · '+subject+' · '+event));
  }
  if(matches.some(q=>q.key===key))by('case').value=key;
  update();
}
for(const control of ['model','split','filter'])by(control).addEventListener('change',refresh);
by('case').addEventListener('change',update);
for(const [id,delta] of [['next',1],['prev',-1]])by(id).addEventListener('click',()=>{
  const select=by('case');
  select.selectedIndex=(select.selectedIndex+delta+select.length)%select.length;
  update();
});
refresh();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
