"use strict";

const $ = id => document.getElementById(id);
const title = value => value[0].toUpperCase() + value.slice(1);
const cards = new Map();
let sample, inputs, original, savedChoices, revision = 0;

async function request(path, body) {
  const response = await fetch(path, body && {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Studio could not evaluate the proposal.");
  return data;
}

function showError(error) {
  $("error").hidden = !error;
  $("error").textContent = error?.message || "";
  if (error) $("error").scrollIntoView({block: "nearest"});
}

function badge(status, fallback) {
  const span = document.createElement("span");
  span.textContent = status ? title(status) : fallback;
  if (status) {
    span.className = "status";
    span.dataset.status = status;
  }
  return span;
}

function mark(card, next, messages) {
  card.node.classList.toggle("next", next);
  card.node.querySelector(".flag").hidden = !next;
  const issue = card.node.querySelector(".issue");
  issue.hidden = !messages;
  issue.textContent = messages;
}

function display(result, choices = {}) {
  savedChoices = choices;
  $("reset").disabled = !Object.keys(choices).length;
  $("save").disabled = $("reset").disabled || !result.possible.length;
  const {possible, next, pending, unresolved, settled, issues} = result;
  $("waiting").hidden = true;
  $("results").setAttribute("aria-busy", "false");
  $("committed").replaceChildren(badge(result.status));
  $("proposed").replaceChildren(badge(result.proposed, result.proposed_issues.length ? "Invalid" : "On hold"));
  $("preview").replaceChildren(badge(result.preview, issues.length ? "Check reports" : "On hold"));
  $("change").hidden = !result.change;
  if (result.change) {
    const {minimum, reports} = result.change;
    let message;
    if (reports.length === 1) {
      message = "Editing " + reports[0] + " alone gives this preview.";
    } else if (reports.length === 2) {
      message = "Changing " + reports.join(" and ") + " together gives " + title(result.preview) +
        ". Neither edit does that alone.";
    } else {
      message = "A smallest group of your edits giving this preview contains " + reports.join(", ") + ".";
    }
    $("change").textContent = minimum ? message :
      "The edits change this preview. The search stopped before proving a minimum.";
  }
  $("possible").replaceChildren(...possible.map(status => badge(status)));
  $("scope").textContent = settled ? "Fixed for all valid readings" :
    !possible.length ? "Check your choices" :
    result.mode === "exact" ? "Possible decisions" : "Conservative range";
  $("explain").textContent = settled ? "Remaining valid readings cannot change this decision." :
    !possible.length ? "No valid combination fits these choices." :
    result.mode === "exact" ? "Unchecked and unresolved readings can still change the decision." :
    "This estimate includes every valid outcome and may include additional ones.";
  const required = result.requires_assertion;
  $("required").hidden = !required.length;
  $("required").textContent = "Withdrawal requires a yes or no from " + required.join(", ") +
    ". Check the original before relying on this range.";
  $("progress").textContent = pending.length + " unchecked · " + unresolved.length + " unresolved";
  const focus = next || (settled && required.find(id => pending.includes(id)));
  $("jump").hidden = !focus;
  $("jump").textContent = next ? "Inspect " + next : focus ? "Check target " + focus : "";
  $("jump").onclick = () => cards.get(focus).reading.focus();
  for (const [id, card] of cards) {
    const messages = issues.filter(item => item.id === id).map(item => item.message);
    mark(card, next === id, messages.join(" "));
  }
}

async function update() {
  const ticket = ++revision;
  showError(null);
  const choices = {};
  for (const [id, card] of cards) {
    const reading = card.reading.value;
    const ref = reading === "withdraw" ? card.target.value || null : null;
    if (reading) choices[id] = {reading, ref};
    mark(card, false, "");
  }
  if (!Object.keys(choices).length) return display(original.result);
  $("reset").disabled = false;
  $("save").disabled = true;
  $("results").setAttribute("aria-busy", "true");
  $("waiting").hidden = false;
  try {
    const decisions = {review_id: original.result.review_id, choices};
    const data = await request("/api/review", {...inputs, decisions});
    if (ticket === revision) display(data.result, data.choices);
  } catch (error) {
    if (ticket !== revision) return;
    $("waiting").hidden = true;
    showError(error);
  }
}

// Only render server-validated report data. Keep the controls mounted across
// updates so keyboard focus and incomplete withdrawal selections survive.
function addCard({id, text, atom, reading: guess, ref}, {targets, target_text, target_literals}) {
  const node = $("card").content.firstElementChild.cloneNode(true);
  const reading = node.querySelector(".reading");
  const target = node.querySelector(".target");
  const reference = node.querySelector(".reference");
  const sources = targets[id];
  const describe = key => target_literals[key] ? key + " · " + target_literals[key] : key;
  node.querySelector(".report-id").textContent = id;
  node.querySelector(".atom").textContent = atom;
  node.querySelector(".quote").textContent = text;
  node.querySelector(".suggestion").textContent = "Proposed · " + title(guess) + (ref ? " → " + describe(ref) : "");
  reading.setAttribute("aria-label", "Reading for " + id);
  target.setAttribute("aria-label", "Target for " + id);
  reading.querySelector('[value="withdraw"]').disabled = !sources.length;
  function showTarget(ref) {
    const withdraw = reading.value === "withdraw";
    target.parentElement.hidden = !withdraw;
    if (withdraw && target.length === 1) {
      for (const key of sources) {
        target.add(new Option(describe(key) + " · " + target_text[key].slice(0, 56), key));
      }
    }
    target.value = withdraw && ref ? ref : "";
    reference.hidden = !target.value;
    reference.textContent = target.value ? describe(target.value) + " · " + target_text[target.value] : "";
  }
  node.addEventListener("change", () => {
    showTarget(target.value);
    update();
  });
  cards.set(id, {node, reading, showTarget, target});
  $("reports").append(node);
}

function populate({result, choices}) {
  ++revision;
  showError(null);
  cards.clear();
  $("reports").replaceChildren();
  for (const report of original.reports) addCard(report, original.result);
  for (const [id, answer] of Object.entries(choices)) {
    const card = cards.get(id);
    card.reading.value = answer.reading;
    card.showTarget(answer.ref);
  }
  display(result, choices);
}

function fill(data) {
  $("base").value = data.source;
  $("proposal").value = data.proposal;
}

function editor(open) {
  $("review").hidden = open;
  $("inputs").hidden = !open;
  $("edit").disabled = open;
  $("cancel").hidden = !original;
  $("sample").hidden = !sample;
  $("loading").hidden = true;
}

async function start(data) {
  showError(null);
  $("apply").disabled = $("sample").disabled = $("cancel").disabled = true;
  $("base").readOnly = $("proposal").readOnly = true;
  try {
    const result = await request("/api/review", data);
    inputs = data;
    original = result;
    $("subject").textContent = result.goal;
    $("lesson").hidden = data.source !== sample?.source || data.proposal !== sample?.proposal;
    populate(original);
    editor(false);
    $("heading").focus({preventScroll: true});
  } catch (error) {
    editor(true);
    showError(error);
  } finally {
    $("apply").disabled = $("sample").disabled = $("cancel").disabled = false;
    $("base").readOnly = $("proposal").readOnly = false;
  }
}

$("reset").onclick = () => populate(original);
$("save").onclick = () => {
  const data = {review_id: original.result.review_id, choices: savedChoices};
  const file = new Blob([JSON.stringify(data, null, 2) + "\n"], {type: "application/json"});
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = "choices-" + data.review_id.slice(0, 12) + ".json";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
};
$("load").onclick = () => $("saved").click();
$("saved").onchange = async () => {
  const file = $("saved").files[0];
  $("saved").value = "";
  if (!file) return;
  const ticket = revision;
  $("load").disabled = true;
  try {
    if (file.size > 65536) throw new Error("Choose a saved choices file up to 64 KiB.");
    const decisions = new TextDecoder("utf-8", {fatal: true}).decode(await file.arrayBuffer());
    const data = await request("/api/review", {...inputs, decisions});
    if (!data.result.possible.length) throw new Error("Saved choices contain an invalid withdrawal.");
    if (ticket === revision) populate(data);
  } catch (error) {
    if (ticket === revision) showError(error);
  } finally {
    $("load").disabled = false;
  }
};
$("edit").onclick = () => {
  ++revision;
  showError(null);
  fill(inputs);
  editor(true);
  $("base").focus();
};
$("cancel").onclick = () => {
  editor(false);
  update();
  $("edit").focus();
};
$("sample").onclick = () => fill(sample);
$("inputs").onsubmit = event => {
  event.preventDefault();
  start({source: $("base").value, proposal: $("proposal").value});
};
request("/api/review-example").then(data => {
  sample = data;
  fill(data);
  start(data);
}).catch(error => {
  editor(true);
  showError(error);
});
