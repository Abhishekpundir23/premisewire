/** Reopen a two-answer review only under stable, independently sampled permissions. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { verifyBuildExplanation } from './build-explanation.mjs';
import {
  _chooseFollowup, _consistentPositions, _readPositions,
} from './build-followup.mjs';
import { _approvedPair } from './build-refresh.mjs';
import { _buildBytes, _buildPositions, _buildSnapshot as snapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';

const LIMIT = 4096;
const CONTEXT = 1024 * 1024;
const HISTORY = 8 * CONTEXT;
const hash = value => createHash('sha256').update(encode(value)).digest('hex');
const same = (a, b) => encode(a) === encode(b);
const synchronous = fn => typeof fn === 'function' && !isProxy(fn) &&
  !isAsyncFunction(fn) && !isGeneratorFunction(fn);

function check(ok, message) {
  if (!ok) throw new Error(message);
}

function packet(input) {
  const bytes = _buildBytes(input, 'follow-up');
  check(bytes.length <= LIMIT, 'Expected a packet of at most 4096 bytes');
  return bytes;
}

function pair(value) {
  const { first, second } = value ?? {};
  for (const side of [first, second]) {
    const { generation, context, permission, grant } = side ?? {};
    check(Number.isSafeInteger(generation) && generation > 0 &&
      typeof context === 'string' && /^[0-9a-f]{64}$/.test(context) &&
      _approvedPair(permission, grant) && same(side, {
        format: 'premisewire/build-authority/1', generation, context, permission, grant,
      }), 'Expected an authority for each question');
  }
  check(same(value, { format: 'premisewire/build-followup-authority/1', first, second }),
    'Expected both authority decisions');
  return value;
}

function sameJournal(state) {
  check(['archive', 'revision', 'target'].every(k =>
    state.first.permission[k] === state.second.permission[k]),
    'Two questions on one desk require the same journal revision and target');
}

function fields(bytes) {
  let value;
  try {
    value = JSON.parse(bytes.toString('utf8'));
  } catch {
    throw new Error('Expected a build answer packet');
  }
  const { grant, answer } = value ?? {};
  check(typeof grant === 'string' && /^[0-9a-f]{64}$/.test(grant) &&
    [null, 'before', 'together', 'after'].includes(answer), 'Expected an answer and a grant digest');
  return { grant, answer };
}

function relation([a, b]) {
  return a === null || b === null ? null : a < b ? 'before' : a > b ? 'after' : 'together';
}

function firstReply(report, grant, answer) {
  const { question, exact, outcomes } = report;
  return {
    format: 'premisewire/build-answer/1', explanation: hash(report), grant,
    question, answer, original: exact, updated: { ...exact, ...outcomes[answer] },
  };
}

function secondReply(plan, grant, answer) {
  return {
    format: 'premisewire/build-followup-answer/1', plan: hash(plan), grant,
    answer, updated: { ...plan.original, ...plan.outcomes[answer] },
  };
}

// Reconstruct the complete chain before I/O. Only the relation and grant
// digest are taken from each historical reply. No old journal is needed.
function historical(raw, report, view) {
  const a = fields(raw.first), b = fields(raw.answer);
  check(report.question && a.answer !== null, 'Expected an original question and a complete answer');
  const prior = firstReply(report, a.grant, a.answer);
  check(raw.first.equals(Buffer.from(encode(prior))) && prior.updated.evidence === 'uncertain',
    'Expected the first answer to leave uncertainty');
  const plan = _chooseFollowup(prior, view);
  check(raw.plan.equals(Buffer.from(encode(plan))), 'Expected the accepted follow-up plan');
  const reply = secondReply(plan, b.grant, b.answer);
  check(raw.answer.equals(Buffer.from(encode(reply))), 'Expected the accepted follow-up reply');
  const shared = report.question.side === plan.question.side;

  function bind(state) {
    const { first, second } = state;
    check(first.context === report.context && second.context === report.context &&
      first.grant?.explanation === prior.explanation && second.grant?.explanation === reply.plan &&
      hash(first.grant) === prior.grant && hash(second.grant) === reply.grant,
      'Expected approval of both accepted questions');
    if (shared) sameJournal(state);
    return {
      format: 'premisewire/build-followup-bookmark/1', context: report.context,
      explanation: prior.explanation, first: plan.first, plan: reply.plan,
      answer: hash(reply), authority: state,
    };
  }
  return { prior, plan, reply, shared, bind };
}

function active(open, saved, shared) {
  for (const key of ['first', 'second']) {
    const old = saved[key], now = open[key];
    check(now.generation >= old.generation &&
      (now.generation > old.generation || same(now, old)) &&
      now.grant.archive === old.grant.archive &&
      now.grant.revision >= old.grant.revision &&
      (now.grant.revision > old.grant.revision ||
       (same(now.grant, old.grant) && same(now.permission, old.permission))),
      'Authority cannot roll back or replace a saved approval in place');
  }
  check(open.first.grant.explanation === saved.first.grant.explanation,
    'Approval does not cover this first question');
  if (open.first.grant.revision === saved.first.grant.revision) {
    check(open.second.grant.explanation === saved.second.grant.explanation,
      'Approval does not cover this plan');
    if (shared) sameJournal(open);
  }
}

function run(accept, data, answer, planBytes, first, explanation, left, right, expected, bookmark,
  authority, lookup, nextLookup) {
  const proof = data === null ? null : packet(data);
  const raw = { answer: packet(answer), plan: packet(planBytes), first: packet(first),
    explanation: _buildBytes(explanation, 'explanation') };
  const series = [left, right, expected];
  const report = verifyBuildExplanation(raw.explanation, ...series);
  const view = _buildPositions(...series);
  const { prior, plan, reply, shared, bind } = historical(raw, report, view);
  const saved = accept ? null : snapshot(bookmark, LIMIT);
  if (!accept) {
    check(same(saved, bind(pair(saved?.authority))), 'Expected a protected follow-up bookmark');
  }

  const pins = () => [hash(snapshot(left, HISTORY)), hash(snapshot(right, HISTORY)),
    hash(snapshot(expected, CONTEXT))];
  const original = pins();
  function unchanged() {
    check(raw.answer.equals(packet(answer)) && raw.plan.equals(packet(planBytes)) &&
      raw.first.equals(packet(first)) && raw.explanation.equals(_buildBytes(explanation, 'explanation')) &&
      (!proof || proof.equals(packet(data))) && (accept || same(saved, snapshot(bookmark, LIMIT))) &&
      same(original, pins()), 'Saved inputs changed during the check');
  }

  const samples = [];
  function sample() {
    check(synchronous(authority), 'Expected a synchronous authority reader');
    let value;
    try {
      value = snapshot(authority(), LIMIT);
    } catch {
      throw new Error('Could not read the current approvals');
    }
    unchanged();
    samples.push(hash(pair(value)));
    return value;
  }

  const open = sample();
  const accepted = accept ? bind(open) : null;

  function finish(status, current = null, fresh = null) {
    if (accept) {
      check(status === 'current', 'Could not confirm both original answers');
      return structuredClone(accepted);
    }
    const result = {
      format: 'premisewire/build-followup-refresh/1', bookmark: hash(saved),
      samples, status, first: fresh, current,
    };
    check(!proof || proof.equals(Buffer.from(encode(result))), 'Refresh differs from local checks');
    return result;
  }

  if (open.first.context !== report.context || open.second.context !== report.context) {
    return finish('recaptured');
  }
  if (!open.first.grant || !open.second.grant) return finish('withdrawn');
  if (!accept) active(open, saved.authority, shared);

  // Sample after every attempted read, including a failed one. A change
  // overrides the lookup outcome and prevents all subsequent archive I/O.
  function read(side, question, fn) {
    let positions;
    try {
      if (synchronous(fn)) {
        positions = _readPositions(side.grant, question, () => fn({ ...side.permission }));
      }
    } catch {
      // Never forward an archive's exception or path to the caller.
    }
    unchanged();
    if (!same(open, sample())) return { problem: 'changed' };
    return positions ? { positions } : { problem: 'unavailable' };
  }

  const row = read(open.first, report.question, lookup);
  if (row.problem) return finish(row.problem);
  const fresh = firstReply(report, hash(open.first.grant), relation(row.positions));
  if (!same(fresh, prior)) return finish('replan', null, fresh);

  const next = read(open.second, plan.question, nextLookup);
  if (next.problem) return finish(next.problem);
  const source = { question: report.question, first: row.positions };
  try {
    _consistentPositions(source, plan.question, next.positions, view[plan.question.side]);
  } catch {
    return finish('unavailable');
  }
  const closing = read(open.first, report.question, lookup);
  if (closing.problem) return finish(closing.problem);
  if (!same(row.positions, closing.positions)) return finish('unavailable');
  const current = secondReply(plan, hash(open.second.grant), relation(next.positions));
  return finish(same(reply, current) ? 'current' : 'replaced', current);
}

/** Store this bookmark under host control only after confirming both records. */
export function bookmarkBuildFollowup(answer, plan, first, explanation, left, right, expected,
  authority, lookup, nextLookup) {
  check(arguments.length === 10, 'Expected a complete two-answer review and three readers');
  return run(true, null, answer, plan, first, explanation, left, right, expected, null,
    authority, lookup, nextLookup);
}

/** Recheck current permissions and the exact live records without reopening prior revisions. */
export function refreshBuildFollowup(...args) {
  check(args.length === 11, 'Expected the saved review, bookmark and three readers');
  return run(false, null, ...args);
}

/** A recipient obtains fresh inputs independently of the received refresh. */
export function verifyBuildFollowupRefresh(data, ...args) {
  check(args.length === 11 && data !== null, 'Expected a refresh packet and its verification inputs');
  return run(false, data, ...args);
}
