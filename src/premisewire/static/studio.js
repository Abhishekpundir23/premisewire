"use strict";

// All source text, rule names, and evidence stay in text nodes.
const $ = id => document.getElementById(id);
const svgNS = "http://www.w3.org/2000/svg";
const label = status => status[0].toUpperCase() + status.slice(1);
const atom = literal => literal.replace(/^!/, "");
const ui = {
  examples: [], exampleIndex: 0, result: null, source: "", selected: "",
  request: null, events: new Map(), rules: new Map(), graph: null,
};

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function svg(tag, attributes) {
  const node = document.createElementNS(svgNS, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

function icon(name) {
  const shape = svg("svg", {viewBox: "0 0 20 20", "aria-hidden": "true"});
  if (name === "down") {
    shape.append(svg("path", {d: "m5 8 5 5 5-5"}));
  } else if (name === "target") {
    shape.classList.add("target");
    shape.append(svg("circle", {cx: 10, cy: 10, r: 9}), svg("circle", {cx: 10, cy: 10, r: 5}));
  } else {
    const shapes = {
      supported: "m5.8 10 2.8 3 5.8-6",
      refuted: "m7 7 6 6m0-6-6 6",
      conflict: "M10 5v6M10 14v.1",
      unknown: "M7.4 7.6C7.4 4 13 4 13 7.4s-3 2-3 4.3M10 14.8v.1",
    };
    shape.classList.add("symbol");
    shape.append(svg("circle", {cx: 10, cy: 10, r: 9.5}), svg("path", {d: shapes[name]}));
  }
  return shape;
}

function disclose(name, subtitle) {
  const panel = el("details");
  const summary = el("summary");
  summary.append(el("code", name), icon("down"));
  if (subtitle) summary.append(el("small", subtitle));
  panel.append(summary);
  return panel;
}

function choose(name) {
  ui.selected = name;
  for (const [key, button] of ui.graph.buttons) {
    button.setAttribute("aria-pressed", String(key === name));
  }
  inspect();
  document.querySelector("aside").scrollTop = 0;
  $("announcement").textContent = name + " is " + ui.result.nodes[name].status;
}

// Place dependencies before their consumers. Include both signs of every rule
// for the current goal, so a blocked path remains discoverable during replay.
function buildGraph(result) {
  const parents = new Map();
  const dependencies = new Map();
  const edges = new Map();
  const ordered = [...result.rules].sort((a, b) => b.body.length - a.body.length);
  for (const rule of ordered) {
    const to = atom(rule.head);
    if (!dependencies.has(to)) dependencies.set(to, new Set());
    for (const literal of rule.body) {
      const from = atom(literal);
      dependencies.get(to).add(from);
      const key = from + " " + to;
      if (!edges.has(key) || rule.fired) edges.set(key, {from, to, fired: rule.fired});
    }
  }
  const pending = [result.goal];
  const rank = new Map([[result.goal, 0]]);
  const visited = new Set();
  for (const name of pending) {
    if (visited.has(name)) continue;
    visited.add(name);
    for (const child of dependencies.get(name) || []) {
      parents.set(child, (parents.get(child) || 0) + 1);
      pending.push(child);
    }
  }
  const queue = [result.goal];
  for (const name of queue) {
    for (const child of dependencies.get(name) || []) {
      rank.set(child, Math.max(rank.get(child) || 0, rank.get(name) + 1));
      parents.set(child, parents.get(child) - 1);
      if (parents.get(child) === 0) queue.push(child);
    }
  }
  const firstSeen = new Map();
  for (const event of result.events) {
    const name = atom(event.value);
    if (event.kind === "assert" && !firstSeen.has(name)) firstSeen.set(name, firstSeen.size);
  }
  const byInput = (a, b) => (firstSeen.get(a) ?? Infinity) - (firstSeen.get(b) ?? Infinity);
  const columns = [];
  const buttons = new Map();
  for (const [name, depth] of [...rank].sort(([a],[b]) => byInput(a, b))) {
    const button = el("button", undefined, "node");
    if (name === result.goal) {
      button.classList.add("goal");
      button.append(icon("target"));
    }
    const status = result.nodes[name].status;
    button.dataset.status = status;
    const content = el("span");
    const identifier = el("code");
    if (name.length > 14) identifier.classList.add("long");
    for (const [i, part] of name.split(".").entries()) {
      if (i) identifier.append(".", el("wbr"));
      identifier.append(part);
    }
    content.append(identifier, el("small", label(status)));
    button.append(icon(status), content);
    button.setAttribute("aria-pressed", String(ui.selected === name));
    button.addEventListener("click", () => {
      choose(name);
      if (matchMedia("(max-width: 900px)").matches) {
        document.querySelector("aside").scrollIntoView({block: "nearest"});
      }
    });
    buttons.set(name, button);
    columns[depth] ||= el("div", undefined, "column");
    columns[depth].append(button);
  }
  ui.graph = {buttons, rank, byInput, edges: [...edges.values()].filter(edge => rank.has(edge.to))};
  $("nodes").classList.toggle("deep", columns.length > 2);
  $("nodes").replaceChildren(...columns.reverse());
  drawLinks();
}

function drawLinks() {
  if (!ui.graph || $("graph").hidden) return;
  const area = $("diagram").getBoundingClientRect();
  const {buttons, edges, rank} = ui.graph;
  const boxes = new Map([...buttons].map(([name, button]) => [name, button.getBoundingClientRect()]));
  const lines = document.createDocumentFragment();
  for (const {from, to, fired} of edges) {
    const a = boxes.get(from), b = boxes.get(to);
    const x = a.right - area.left, y = a.top + a.height / 2 - area.top;
    const u = b.left - area.left, v = b.top + b.height / 2 - area.top;
    const mid = (u + x) / 2;
    // Use the space above the columns for a dependency skipping a layer.
    const path = rank.get(from) - rank.get(to) === 1
      ? `M${x} ${y} C${mid} ${y} ${mid} ${v} ${u} ${v}`
      : `M${x} ${y} Q${x+12} ${y} ${x+12} ${y-12} V26 Q${x+12} 14 ${x+24} 14 H${u-24} Q${u-12} 14 ${u-12} 26 V${v-12} Q${u-12} ${v} ${u} ${v}`;
    const group = svg("g", {"data-status": ui.result.nodes[from].status});
    const wire = svg("path", {d: path});
    if (!fired) wire.classList.add("inactive");
    group.append(wire, svg("circle", {cx: x, cy: y, r: 5}), svg("circle", {cx: u, cy: v, r: 5}));
    lines.append(group);
  }
  $("links").replaceChildren(lines);
}

function showEvidence(container, name) {
  const node = ui.result.nodes[name];
  const ids = [...node.positive, ...node.negative];
  const info = ids.map(id => {
    const event = ui.events.get(id);
    return event ? id + " · " + event.evidence : "Rule " + id;
  });
  const panel = disclose(name, info.join("\n") || "No active support for either sign");
  panel.append(el("p", label(node.status), "detail"));
  for (const id of ids) {
    const event = ui.events.get(id);
    const rule = ui.rules.get(id);
    const detail = el("div", undefined, "detail");
    detail.append(el("code", event ? event.id + " → " + event.value : rule.head + " ← " + rule.body.join(" & ")));
    panel.append(detail);
  }
  if (ui.selected !== name) {
    const inspectButton = el("button", "Inspect " + name, "jump");
    inspectButton.addEventListener("click", () => {
      choose(name);
      $("inspection").querySelector("strong").focus();
    });
    panel.append(inspectButton);
  }
  container.append(panel);
}

// A skipped question is local to this replay step. It never changes the
// event stream or the exported handoff.
function showQuestion(inspector) {
  const {investigation: plan, unavailable: held, step} = ui.result;
  if (!plan || (!held.length && !plan.unresolved_count)) return;
  const card = el("section", undefined, "investigation");
  const title = el("h3", "Next question");
  title.tabIndex = -1;
  card.append(title);
  const q = plan.question;
  if (q) {
    const input = el("div", undefined, "question");
    input.append(el("code", q.atom));
    const badge = el("span", label(q.state));
    badge.dataset.status = q.state;
    input.append(badge);
    card.append(input);
    const context = q.witness.given;
    if (context.length) {
      const given = el("p", "No change on its own. Compare outcomes assuming ");
      given.append(el("code", context.join(" & ")), ".");
      card.append(given);
    }
    const table = el("table");
    const header = table.createTHead().insertRow();
    header.append(el("th", "If resolved as"), el("th", "Goal becomes"));
    const body = table.createTBody();
    for (const answer of ["supported", "refuted", "unchanged"]) {
      const row = body.insertRow();
      const outcome = q.witness.outcomes[answer];
      row.insertCell().textContent = label(answer);
      const cell = row.insertCell();
      cell.dataset.status = outcome;
      cell.append(icon(outcome), label(outcome));
    }
    card.append(table);
    const note = el("p", "Sources · " + q.sources.join(", "));
    card.append(note);
    if (q.state === "conflict") {
      card.append(el("p", "Each opposing report needs a correction from its writer."));
    }
    if (plan.mode === "bounded") card.append(el("p", "Suggested from a limited search."));
  } else {
    card.append(el("p", plan.stable
      ? "Resolving the remaining available inputs cannot change this verdict."
      : "Search limit reached. Another question may still matter."));
  }
  const actions = el("div", undefined, "question-actions");
  if (q && q.atom !== ui.selected) {
    const inspect = el("button", "Inspect input", "jump");
    inspect.addEventListener("click", () => {
      choose(q.atom);
      $("inspection").querySelector("strong").focus();
    });
    actions.append(inspect);
  }
  const adjust = (text, unavailable) => {
    const button = el("button", text, "jump replan");
    button.addEventListener("click", () => {
      if (!ui.request && $("draft").hidden) evaluate(step, false, unavailable);
    });
    actions.append(button);
  };
  if (q) adjust("Skip for now", [...held, q.atom]);
  if (held.length) {
    card.append(el("p", "Skipped this step · " + held.join(", ")));
    adjust("Reset", []);
  }
  card.append(actions);
  inspector.append(card);
}

function inspect() {
  const {nodes, rules, goal, frontier, frontier_truncated, digest, retracted} = ui.result;
  const name = ui.selected;
  const status = nodes[name].status;
  const inspector = $("inspection");
  const selected = el("div", undefined, "selected");
  selected.dataset.status = status;
  const title = el("strong");
  title.tabIndex = -1;
  title.append(icon(status), el("code", name));
  selected.append(title, el("span", label(status), "status"));
  inspector.replaceChildren(selected);
  if (name === goal) showQuestion(inspector);

  if (name === goal && (status === "unknown" || status === "conflict")) {
    const paths = disclose("Resolution paths");
    paths.classList.add("blocked");
    inspector.append(paths);
    for (const [sign, action] of [["positive", "Support"], ["negative", "Refute"]]) {
      const plans = frontier[sign];
      if (!plans.length && !frontier_truncated[sign]) continue;
      const line = el("p", action + " with ");
      line.append(el("code", plans.map(plan => plan.join(" & ")).join(" or ") || "no plan found"));
      paths.append(line);
      if (frontier_truncated[sign]) paths.append(el("p", "Search limit reached. Other paths may exist."));
    }
    if (!frontier.positive.length && !frontier.negative.length) {
      paths.append(el("p", "No resolution found by changing only unknown or conflicting inputs."));
    }
  }
  const relevant = rules.filter(rule => atom(rule.head) === name);
  const fired = relevant.filter(rule => rule.fired);
  const shown = fired.length ? fired : relevant;
  if (shown.length) {
    const group = fired.length ? inspector : disclose("Blocked rules (" + shown.length + ")");
    if (fired.length) inspector.append(el("h3", fired.length > 1 ? "Active rules" : "Active rule"));
    else {
      group.classList.add("blocked");
      inspector.append(group);
    }
    for (const rule of shown) {
      const panel = disclose(rule.id, rule.fired ? "" : "Needs " + rule.blocked_by.join(" & "));
      panel.classList.add("rule");
      panel.append(el("code", rule.head + " ← " + rule.body.join(" & ")));
      group.append(panel);
    }
  }
  inspector.append(el("h3", "Evidence"));
  if (relevant.length) {
    const inputs = new Set(shown.flatMap(rule => rule.body.map(atom)));
    for (const input of [...inputs].sort(ui.graph.byInput)) showEvidence(inspector, input);
  } else {
    showEvidence(inspector, name);
    for (const id of retracted) {
      if (atom(ui.events.get(id).value) !== name) continue;
      const removal = ui.result.events.slice(0, ui.result.step).find(e => e.kind === "retract" && e.value === id);
      const panel = disclose(id, "Retracted by " + removal.id);
      panel.append(el("p", ui.events.get(id).evidence), el("p", removal.evidence));
      inspector.append(panel);
    }
  }
  const fingerprint = disclose("Digest · " + digest.slice(0, 14) + "…");
  fingerprint.classList.add("digest");
  fingerprint.append(el("code", digest));
  inspector.append(fingerprint);
}

function renderReplay() {
  const {events, step, total, retracted} = ui.result;
  const removed = new Set(retracted);
  const rail = $("timeline");
  const focused = rail.contains(document.activeElement) ? document.activeElement.dataset.step : null;
  $("counter").textContent = step + " of " + total;
  const current = events[step - 1];
  $("summary").textContent = current ? current.id + " · " + current.evidence : "No events applied";
  const markers = events.map((event, i) => {
    const text = event.kind === "retract" ? "Retract " + event.value : event.value;
    const marker = el("button", undefined, "event");
    marker.dataset.step = i + 1;
    marker.dataset.status = event.kind === "retract" ? "unknown"
      : event.value.startsWith("!") ? "refuted" : "supported";
    marker.title = event.evidence;
    if (removed.has(event.id)) marker.classList.add("retracted");
    if (i < step) marker.classList.add("past");
    if (i + 1 === step) marker.setAttribute("aria-current", "step");
    marker.append(el("span", undefined, "dot"), el("code", event.id), el("small", text));
    marker.addEventListener("click", () => replay(i + 1));
    return marker;
  });
  rail.replaceChildren(...markers);
  if (focused) markers[Number(focused) - 1]?.focus({preventScroll: true});
  centerEvent();
}

function centerEvent() {
  const rail = $("timeline");
  const marker = rail.querySelector('[aria-current="step"]');
  rail.scrollLeft = marker
    ? marker.offsetLeft + marker.offsetWidth / 2 - rail.clientWidth / 2
    : 0;
}

function controls() {
  const dirty = ui.result && (ui.source !== $("source").value || ui.result.goal !== $("goal").value);
  const disabled = Boolean(dirty || ui.request || !ui.result);
  $("draft").hidden = !dirty;
  $("run").disabled = Boolean(ui.request || !ui.examples.length);
  $("export").disabled = disabled;
  for (const button of document.querySelectorAll(".replan")) button.disabled = disabled;
  $("prev").disabled = disabled || !ui.result.step;
  $("next").disabled = disabled || ui.result.step === ui.result.total;
  $("timeline").inert = Boolean(dirty);
  $("example").disabled = !ui.examples.length;
  $("restore").disabled = !ui.examples.length;
}

function view(editor) {
  $("editor").hidden = !editor;
  $("graph").hidden = editor;
  $("source-tab").setAttribute("aria-pressed", String(editor));
  $("graph-tab").setAttribute("aria-pressed", String(!editor));
  if (!editor) drawLinks();
}

function fail(error) {
  $("error").textContent = error.message || "Request failed";
  $("error").hidden = false;
}

async function evaluate(step, fresh = false, unavailable) {
  const source = $("source").value;
  const goal = $("goal").value.trim();
  $("goal").value = goal;
  const request = new AbortController();
  ui.request?.abort();
  ui.request = request;
  controls();
  $("error").hidden = true;
  try {
    const response = await fetch("/api/evaluate", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({source, goal, step, unavailable}), signal: request.signal,
    });
    const data = await response.json();
    if (request !== ui.request) return;
    if (!response.ok) throw new Error(data.error || "Evaluation failed");
    ui.source = source;
    ui.result = data;
    ui.events = new Map(data.events.map(event => [event.id, event]));
    ui.rules = new Map(data.rules.map(rule => [rule.id, rule]));
    if (fresh) {
      ui.selected = data.goal;
      document.querySelector("aside").scrollTop = 0;
    }
    buildGraph(data);
    if (fresh && source === $("source").value && goal === $("goal").value) view(false);
    if (fresh) {
      $("graph").scrollLeft = $("graph").scrollWidth - $("graph").clientWidth;
      $("graph").scrollTop = 0;
    }
    inspect();
    if (unavailable) {
      const heading = document.querySelector(".investigation h3") || $("inspection").querySelector("strong");
      heading.focus();
    }
    renderReplay();
    $("announcement").textContent = "Event " + data.step + ". " + data.goal + " is " + data.status;
    if (unavailable) {
      $("announcement").textContent += data.investigation.question
        ? ". Next question " + data.investigation.question.atom
        : ". No further question suggested.";
    }
  } catch (error) {
    if (!request.signal.aborted) fail(error);
  } finally {
    if (request === ui.request) {
      ui.request = null;
      controls();
    }
  }
}

function replay(step) {
  if (ui.result && !ui.request && $("draft").hidden) evaluate(step);
}

function loadExample(index) {
  const example = ui.examples[index];
  ui.exampleIndex = index;
  $("example").selectedIndex = index;
  $("source").value = example.source;
  $("goal").value = example.goal;
  evaluate(example.step, true);
}

function selectExample(index) {
  const previous = ui.examples[ui.exampleIndex];
  if ($("source").value !== previous.source && !window.confirm("Discard your edits to this example?")) {
    $("example").selectedIndex = ui.exampleIndex;
    return;
  }
  loadExample(index);
}

function download() {
  const json = JSON.stringify(ui.result.envelope, null, 2) + "\n";
  const link = el("a");
  link.href = URL.createObjectURL(new Blob([json], {type: "application/json"}));
  link.download = "premisewire-" + ui.result.digest.slice(0, 12) + ".json";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

$("graph-tab").addEventListener("click", () => view(false));
$("source-tab").addEventListener("click", () => view(true));
$("query").addEventListener("submit", event => {
  event.preventDefault();
  evaluate(undefined, true);
});
$("source").addEventListener("keydown", event => {
  if ((event.metaKey || event.ctrlKey) && event.key === "Enter" && !$("run").disabled) {
    event.preventDefault();
    $("query").requestSubmit();
  }
});
$("source").addEventListener("input", controls);
$("goal").addEventListener("input", controls);
$("prev").addEventListener("click", () => replay(ui.result.step - 1));
$("next").addEventListener("click", () => replay(ui.result.step + 1));
$("export").addEventListener("click", download);
$("example").addEventListener("change", () => selectExample($("example").selectedIndex));
$("restore").addEventListener("click", () => selectExample(ui.exampleIndex));
new ResizeObserver(drawLinks).observe($("nodes"));
new ResizeObserver(centerEvent).observe($("timeline"));

async function start() {
  try {
    const response = await fetch("/api/examples");
    const data = await response.json();
    if (!response.ok || !data.examples?.length) throw new Error(data.error || "No examples available");
    ui.examples = data.examples;
    for (const example of ui.examples) $("example").append(el("option", example.name));
    loadExample(0);
  } catch (error) {
    fail(error);
    $("inspection").textContent = "Check the local server and reload this page.";
  }
}
start();
