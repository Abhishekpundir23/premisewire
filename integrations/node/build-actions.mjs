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

function verified(data, args, options) {
  const raw = readMenu(data, options);
  const stable = () => check(raw.equals(_buildBytes(data, 'action menu')), 'Menu changed during check');
  const menu = fresh(options, args, stable);
  check(raw.equals(Buffer.from(encode(menu))), 'Menu differs from current checks');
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

/** Accept only a single exact letter for the independently checked next step. */
export function checkBuildAction(data, proposal, ...args) {
  const options = optionsFor(args);
  check(typeof proposal === 'string' && /^[A-F]$/.test(proposal), 'Expected one letter A through F');
  const choice = options[proposal.charCodeAt(0) - 65];
  check(choice !== 'read', 'A saved plan cannot authorize another archive read');
  const result = decision(verified(data, args, options));
  check(result.action === choice, 'Proposal differs from the checked next step');
  return result;
}
