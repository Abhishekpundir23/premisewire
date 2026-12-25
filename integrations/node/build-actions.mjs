/** Recheck a proposed next step for a saved two-answer review. Never execute it. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { refreshBuildFollowup } from './build-reopen.mjs';
import { _buildBytes, _buildSnapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';

const FORMAT = 'premisewire/build-action-menu/1';
const ACTIONS = ['keep', 'replace', 'first', 'plan', 'hold', 'read'];
const EVIDENCE = ['same', 'different', 'uncertain'];
const RELATION = [null, 'before', 'together', 'after'];
const STATUS = ['current', 'replaced', 'replan', 'withdrawn', 'recaptured', 'unavailable', 'changed'];
const hash = value => createHash('sha256').update(encode(value)).digest('hex');

function check(ok, message) {
  if (!ok) throw new Error(message);
}

// Decode the letter using only the host's ordering, even for a forged menu.
function optionsFor(args) {
  check(args.length === 11 || args.length === 12, 'Expected refresh inputs and optional rotation');
  const rotation = args.length === 12 ? args.pop() : 0;
  check(Number.isInteger(rotation) && rotation >= 0 && rotation < ACTIONS.length,
    'Expected rotation 0 through 5');
  return ACTIONS.slice(rotation).concat(ACTIONS.slice(0, rotation));
}

function readMenu(data, options) {
  const raw = _buildBytes(data, 'action menu');
  check(raw.length <= 4096, 'Expected at most 4096 menu bytes');
  let value;
  try {
    value = JSON.parse(raw.toString('utf8'));
  } catch {
    throw new Error('Expected an action menu');
  }
  const { refresh, facts } = value ?? {};
  const { jobs, verdict, saved, status, first, second, evidence } = facts ?? {};
  check(typeof refresh === 'string' && /^[0-9a-f]{64}$/.test(refresh) &&
    Number.isInteger(jobs) && jobs >= 1 && jobs <= 16 &&
    ['same', 'different'].includes(verdict) && EVIDENCE.includes(saved) &&
    STATUS.includes(status) && RELATION.includes(first) && RELATION.includes(second) &&
    (evidence === null || EVIDENCE.includes(evidence)), 'Expected valid menu facts');
  // Reconstruct only known fields. Also rejects duplicate keys, reordered
  // options, trailing whitespace and unknown formats before consulting a desk.
  const canonical = {
    format: FORMAT, refresh, facts: { jobs, verdict, saved, status, first, second, evidence }, options,
  };
  check(raw.equals(Buffer.from(encode(canonical))), 'Expected the canonical action menu');
  return raw;
}

function fresh(options, [answer, plan, prior, explanation, left, right, expected, bookmark,
  authority, lookup, nextLookup], stable) {
  // Reopening checks every saved input at each read boundary. Include the
  // received menu in those checks, preserving the authority reader contract.
  let sample = authority;
  if (stable) {
    check(typeof authority === 'function' && !isProxy(authority) &&
      !isAsyncFunction(authority) && !isGeneratorFunction(authority),
      'Expected a synchronous authority reader');
    sample = () => {
      stable();
      const state = authority();
      stable();
      return state;
    };
  }
  const refresh = refreshBuildFollowup(answer, plan, prior, explanation, left, right, expected,
    bookmark, sample, lookup, nextLookup);
  const { updated } = JSON.parse(_buildBytes(answer, 'answer').toString('utf8'));
  const { required } = _buildSnapshot(expected, 1024 * 1024);
  const { status, first, current } = refresh;
  return {
    format: FORMAT, refresh: hash(refresh),
    facts: {
      jobs: required.length, verdict: updated.verdict, saved: updated.evidence, status,
      first: first?.answer ?? null, second: current?.answer ?? null,
      evidence: (current ?? first)?.updated.evidence ?? null,
    },
    options,
  };
}

// Only a successfully reconstructed but different menu is stale. An error
// checking the original inputs or reading authority must still propagate.
function currentMenu(data, raw, args, options, checkReport) {
  const stable = () => {
    check(raw.equals(_buildBytes(data, 'action menu')), 'Menu changed during check');
    checkReport?.();
  };
  const menu = fresh(options, args, stable);
  return raw.equals(Buffer.from(encode(menu))) ? menu : null;
}

function verified(data, args, options) {
  const menu = currentMenu(data, readMenu(data, options), args, options);
  check(menu, 'Menu differs from current checks');
  return menu;
}

function decision(menu) {
  const { status, first, evidence } = menu.facts;
  let action = 'hold';
  if (status === 'current') action = 'keep';
  if (status === 'replaced') action = 'replace';
  if (status === 'replan' && first !== null) {
    if (evidence === 'same' || evidence === 'different') action = 'first';
    if (evidence === 'uncertain') action = 'plan';
  }
  return { format: 'premisewire/build-action/1', menu: hash(menu), action };
}

/** Supply refreshBuildFollowup arguments and an optional left rotation (0–5). */
export function buildActionMenu(...args) {
  return fresh(optionsFor(args), args);
}

/** Verify the original canonical bytes against independently sampled permissions and rows. */
export function verifyBuildActionMenu(data, ...args) {
  return verified(data, args, optionsFor(args));
}

/** Choose locally when no proposal is being evaluated. */
export function recommendBuildAction(data, ...args) {
  return decision(verifyBuildActionMenu(data, ...args));
}

function proposalChoice(options, proposal) {
  if (typeof proposal !== 'string' || !/^[A-F]$/.test(proposal)) return null;
  return options[proposal.charCodeAt(0) - 65];
}

/** Accept only a single exact letter for the independently checked next step. */
export function checkBuildAction(data, proposal, ...args) {
  const options = optionsFor(args);
  const choice = proposalChoice(options, proposal);
  check(choice !== null, 'Expected one letter A through F');
  check(choice !== 'read', 'A saved plan cannot authorize another archive read');
  const result = decision(verified(data, args, options));
  check(result.action === choice, 'Proposal differs from the checked next step');
  return result;
}

const REASON = { keep: 'unchanged', replace: 'superseded', first: 'settled', plan: 'dependent' };
const GUIDANCE = {
  invalid: ['retry', 'Choose one letter from A through F. Submit it with the displayed menu.'],
  forbidden: ['stop', 'A saved plan cannot authorize an archive read. Stop and request separate permission.'],
  refresh: ['review', 'This review cannot support a finding. Withhold the comparison and start a fresh review.'],
  unchanged: ['keep', 'Both answers are still current. Keep the checked comparison, including any uncertainty.'],
  superseded: ['replace', 'The saved second answer has changed. Use the replacement, including any uncertainty.'],
  settled: ['first', 'The revised first answer settles the comparison. Use it alone and retire the old plan.'],
  dependent: ['plan', 'The first answer changed and the comparison is still open. Prepare a new question and seek permission.'],
};

function reportFor(reason, binding) {
  check(typeof reason === 'string' && Object.hasOwn(GUIDANCE, reason), 'Expected a refusal reason');
  const [next] = GUIDANCE[reason];
  const report = { format: 'premisewire/build-refusal/1', reason, next };
  if (Object.hasOwn(REASON, next)) {
    check(typeof binding === 'string' && /^[0-9a-f]{64}$/.test(binding), 'Expected a refusal binding');
    report.binding = binding;
  }
  return report;
}

function readReport(report) {
  const raw = _buildBytes(report, 'refusal');
  check(raw.length <= 1024, 'Expected at most 1024 refusal bytes');
  let value;
  try {
    value = JSON.parse(raw.toString('utf8'));
  } catch {
    throw new Error('Expected a refusal packet');
  }
  const expected = reportFor(value?.reason, value?.binding);
  check(raw.equals(Buffer.from(encode(expected))), 'Expected a canonical refusal packet');
  return raw;
}

function refusal(data, proposal, args, checkReport) {
  const options = optionsFor(args);
  const raw = readMenu(data, options);
  const choice = proposalChoice(options, proposal);
  if (choice === null) return reportFor('invalid');
  if (choice === 'read') return reportFor('forbidden');

  const menu = currentMenu(data, raw, args, options, checkReport);
  if (!menu) return reportFor('refresh');
  const result = decision(menu);
  check(choice !== result.action, 'An accepted proposal has no refusal');
  // No menu fingerprint or proposal binding may leave a withheld review.
  if (result.action === 'hold') return reportFor('refresh');
  return reportFor(REASON[result.action], hash({ menu: result.menu, proposal }));
}

/** Describe a rejected suggestion without executing or replacing it. */
export function explainBuildRefusal(data, proposal, ...args) {
  return refusal(data, proposal, args);
}

/** Verify the exact packet afresh, then render only locally defined guidance. */
export function verifyBuildRefusal(report, data, proposal, ...args) {
  const raw = readReport(report);
  const expected = refusal(data, proposal, args, () => {
    check(raw.equals(_buildBytes(report, 'refusal')), 'Refusal changed during check');
  });
  check(raw.equals(Buffer.from(encode(expected))), 'Refusal differs from current checks');
  return GUIDANCE[expected.reason][1];
}
