/** Incremental receipts and publication changes for several questions at once. */
import { createHash } from 'node:crypto';
import { Journal } from './journal.mjs';

const CONTINUE = Symbol();
const atom = literal => literal.replace(/^!/, '');
const status = (yes, no) => yes ? (no ? 'conflict' : 'supported') : (no ? 'refuted' : 'unknown');
const answer = (state, key) => state.statuses.get(key) ?? 'unknown';
const NAME = /^[a-z][a-z0-9_-]{0,47}$/;
const ATOM = /^[a-z][a-z0-9_-]*(?:\.[a-z0-9_-]+)*$/;

function check(ok, reason) {
  if (!ok) throw new Error(reason);
}

function compile({ name, sources, rules }, requested) {
  check(Array.isArray(requested) && requested.length && requested.length <= 128,
    'Expected 1 to 128 goals');
  const goals = Array.from({ length: requested.length }, (_, i) => requested[i]);
  check(goals.every(g => typeof g === 'string') && new Set(goals).size === goals.length,
    'Expected distinct goal names');
  Object.freeze(goals.sort());

  // Journal validates source permissions. Validate the rule graph here, including
  // the parts that happen to be inactive at the opening.
  const valid = key => typeof key === 'string' && key.length <= 64 && ATOM.test(key);
  check(valid(name), 'Invalid policy name');
  const inputs = new Set(Object.values(sources).flat()), ids = new Set(), groups = new Map();
  for (const rule of rules) {
    const { id, head, body } = rule;
    check(typeof id === 'string' && NAME.test(id) && !ids.has(id) &&
      Array.isArray(body) && body.length && body.length <= 16 &&
      [head, ...body].every(term => typeof term === 'string' && valid(atom(term))) &&
      new Set(body.map(atom)).size === body.length, 'Invalid watch rule');
    ids.add(id);
    const key = atom(head);
    check(!inputs.has(key), 'Derived goal is also an input');
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(rule);
  }
  check(groups.size + inputs.size <= 128, 'Too many atoms');

  // Compute the union of every path to an input, including opposing rules.
  const paths = new Map([...inputs].map(key => [key, new Set([key])]));
  const visiting = new Set(), order = [];
  function visit(key) {
    if (paths.has(key)) return paths.get(key);
    check(groups.has(key) && !visiting.has(key), 'Unknown atom or cyclic dependency');
    visiting.add(key);
    const parents = new Set(groups.get(key).flatMap(rule => rule.body.map(atom)));
    const facts = new Set();
    for (const parent of parents) for (const input of visit(parent)) facts.add(input);
    visiting.delete(key);
    paths.set(key, facts);
    order.push({ key, parents, rules: groups.get(key) });
    return facts;
  }
  for (const key of groups.keys()) visit(key);

  const consumers = new Map();
  for (const goal of goals) {
    check(paths.has(goal), 'Expected a declared unsigned goal');
    for (const input of paths.get(goal)) {
      if (!consumers.has(input)) consumers.set(input, []);
      consumers.get(input).push(goal);
    }
  }
  const children = new Map(), needed = new Set(goals);
  for (const { key, parents } of order.toReversed()) {
    if (!needed.has(key)) continue;
    for (const parent of parents) {
      needed.add(parent);
      if (!children.has(parent)) children.set(parent, []);
      children.get(parent).push(key);
    }
  }
  return { goals, paths, consumers, children, order: order.filter(group => needed.has(group.key)) };
}

function toggle(changed, id, key) {
  if (!changed.delete(id)) changed.set(id, key);
}

function affected(plan, changed) {
  const result = new Set();
  for (const key of new Set(changed.values())) {
    for (const goal of plan.consumers.get(key)) result.add(goal);
  }
  return result;
}

function processGroup(plan, state, events, work, detached) {
  const { active, byLiteral, statuses } = state;
  const changed = new Map();
  for (const { agent, seq, kind, value, evidence } of events) {
    const add = kind === 'assert';
    const id = add ? agent + ':' + seq : value;
    const literal = add ? value : active.get(id)?.literal;
    if (literal === undefined || !plan.consumers.has(atom(literal))) continue;
    // A fork shares the input index until a literal changes. Each bucket is
    // copied at most once across all the groups in a single update.
    if (!detached.has(literal)) {
      byLiteral.set(literal, new Set(byLiteral.get(literal)));
      detached.add(literal);
    }
    if (add) {
      const hash = createHash('sha256').update(JSON.stringify([id, value, evidence])).digest('hex');
      active.set(id, { literal, hash });
      byLiteral.get(literal).add(id);
      work.hashed++;
    } else {
      active.delete(id);
      byLiteral.get(literal).delete(id);
    }
    toggle(changed, id, atom(literal));
  }

  // A same-group withdrawal cancels its own assertion. Replacement evidence
  // changes a receipt, but only a status transition can affect another rule.
  const pending = new Set();
  function assign(key, next) {
    if (answer(state, key) === next) return;
    statuses.set(key, next);
    for (const child of plan.children.get(key) ?? []) pending.add(child);
  }
  for (const key of new Set(changed.values())) {
    assign(key, status(byLiteral.get(key)?.size, byLiteral.get('!' + key)?.size));
  }
  for (const { key, rules } of plan.order) {
    if (!pending.size) break;
    if (!pending.delete(key)) continue;
    let yes = false, no = false;
    for (const { head, body } of rules) {
      work.rules++;
      if (body.every(term =>
        answer(state, atom(term)) === (term.startsWith('!') ? 'refuted' : 'supported'))) {
        if (head === key) yes = true;
        else no = true;
      }
    }
    assign(key, status(yes, no));
  }
  return changed;
}

function advance(plan, state, previous, current) {
  const { goals } = plan;
  const history = new Map(goals.map(goal => {
    const before = answer(state, goal);
    return [goal, { before, last: before, seen: new Set([before]), returned: false, evidence: false }];
  }));
  const steps = [], interval = new Map(), detached = new Set(), work = { hashed: 0, rules: 0 };
  let offset = previous.events.length, complete = true;
  for (const group of current.boundaries.slice(previous.boundaries.length)) {
    const { kind, events } = group;
    const batch = current.events.slice(offset, offset + events.length);
    offset += events.length;
    const changed = processGroup(plan, state, batch, work, detached);
    for (const [id, key] of changed) toggle(interval, id, key);
    if (kind === 'gap') complete = false;
    const changes = {};
    for (const goal of [...affected(plan, changed)].sort()) {
      const row = history.get(goal);
      const status = answer(state, goal);
      const change = row.last === status ? 'evidence' : 'verdict';
      changes[goal] = { status, change };
      if (change === 'verdict' && row.seen.has(status)) row.returned = true;
      if (kind === 'commit' && change === 'evidence') row.evidence = true;
      row.seen.add(status);
      row.last = status;
    }
    steps.push({ kind, events: events.slice(), changes });
  }

  const different = affected(plan, interval);
  const finding = observed => observed ? 'yes' : complete ? 'no' : 'unknown';
  const answers = {};
  for (const [goal, row] of history) {
    answers[goal] = {
      before: row.before, after: row.last, evidence_changed: different.has(goal),
      findings: {
        changed: finding(row.seen.size > 1), returned: finding(row.returned),
        conflict: finding(row.seen.has('conflict')), evidence_only: finding(row.evidence),
      },
    };
  }
  return {
    format: 'premisewire/watch/1', since: previous.pin, target: current.pin,
    events: offset - previous.events.length, complete, steps, answers, work,
  };
}

function local(journal, options, replay = false) {
  check(Journal.isJournal(journal), 'Expected a local journal');
  check(options && typeof options === 'object' &&
    [Object.prototype, null].includes(Object.getPrototypeOf(options)), 'Expected watch options');
  const values = Object.create(null);
  for (const key of Reflect.ownKeys(options)) {
    const field = Object.getOwnPropertyDescriptor(options, key);
    check((key === 'target' || (replay && key === 'since')) && field.value !== undefined,
      'Unexpected watch option');
    values[key] = field.value;
  }
  check(journal.pin === values.target, 'Journal does not match the trusted target');
  return values;
}

export class Watch {
  #journal;
  #plan;
  #state;

  constructor(journal, goals, mode = null) {
    if (mode === CONTINUE) {
      this.#plan = goals.plan;
      this.#state = goals.state;
    } else {
      check(arguments.length === 2 && Journal.isJournal(journal), 'Expected a journal and goals');
      this.#plan = compile(journal.policy, goals);
      this.#state = { active: new Map(), byLiteral: new Map(), statuses: new Map() };
      // The opening only needs the final answer. Its earlier boundaries do
      // not contribute to findings about the next update.
      processGroup(this.#plan, this.#state, journal.events, { hashed: 0, rules: 0 }, new Set());
    }
    this.#journal = journal;
    Object.freeze(this);
  }

  get journal() { return this.#journal; }
  get goals() { return this.#plan.goals; }
  get pin() { return this.#journal.pin; }

  static replay(journal, goals, options) {
    check(arguments.length === 3, 'Expected a journal, goals and replay options');
    const { since = null, target } = local(journal, options, true);
    const position = since === null ? 0 : journal.pins.indexOf(since);
    check(position >= 0, 'Unknown opening pin');
    const boundaries = journal.boundaries.slice(0, position);
    const count = boundaries.reduce((n, row) => n + row.events.length, 0);
    const prefix = new Journal({
      policy: journal.policy, receiver: journal.receiver,
      events: journal.events.slice(0, count), boundaries,
    });
    return new Watch(prefix, goals).follow(journal, { target });
  }

  receipt(goal) {
    check(this.goals.includes(goal), 'Goal is not watched');
    const inputs = this.#plan.paths.get(goal);
    const { active, byLiteral } = this.#state;
    const facts = {}, ids = [];
    for (const key of inputs) {
      for (const literal of [key, '!' + key]) {
        for (const id of byLiteral.get(literal) ?? []) ids.push(id);
      }
    }
    for (const id of ids.sort()) facts[id] = active.get(id).hash;
    return {
      format: 'premisewire/receipt/1', policy: this.#journal.policyId, goal,
      status: answer(this.#state, goal), facts,
    };
  }

  advance(data, options) {
    check(arguments.length === 2, 'Expected a frame and journal options');
    return this.#advance(this.#journal.apply(data, options));
  }

  follow(journal, options) {
    check(arguments.length === 2, 'Expected a journal and target options');
    local(journal, options);
    check(journal.pins[this.#journal.boundaries.length] === this.pin,
      'Journal does not extend the saved history');
    return this.#advance(journal);
  }

  #advance(journal) {
    const retry = journal.pin === this.pin;
    const { active, byLiteral, statuses } = this.#state;
    const state = retry ? this.#state : {
      active: new Map(active), byLiteral: new Map(byLiteral), statuses: new Map(statuses),
    };
    const plan = this.#plan;
    const report = advance(plan, state, this.#journal, journal);
    const watch = retry ? this : new Watch(journal, { plan, state }, CONTINUE);
    return { watch, report };
  }
}
