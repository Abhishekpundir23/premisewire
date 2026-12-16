/** Bind one follow-up reply to the caller's original field and a host-issued turn. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction, isProxy, isUint8Array } from 'node:util/types';
import { encodeChallenge } from './challenge.mjs';
import { resolveConfirmedScope } from './scope-confirm.mjs';
import { scopeRequest } from './scope.mjs';

const format = 'premisewire/clarify/1';
const direct = ['status', 'receipt', 'both', 'clarify'];
const focused = ['keep', 'switch', 'add', 'clarify'];
const states = ['active', 'cancelled', 'unsupported', 'replaced', 'skipped'];
const grants = ['none', 'status', 'receipt', 'both'];

function makeQuestion(caseId, baseline, observed, turn, anchor, mode) {
  scopeRequest(caseId, baseline, anchor);
  if (typeof observed !== 'string' || !/^[0-9a-f]{64}$/.test(observed)) {
    throw new Error('Invalid observed fingerprint');
  }
  if (typeof turn !== 'string' || !/^[a-z][a-z0-9_-]{0,47}$/.test(turn)) {
    throw new Error('Invalid clarification turn');
  }
  if (anchor !== 'status' && anchor !== 'receipt') throw new Error('Expected one initial field');
  if (mode !== 'direct' && mode !== 'focused') throw new Error('Invalid clarification mode');
  return { format, case: caseId, baseline, observed, turn, anchor, mode };
}

function validate(question) {
  if (question === null || typeof question !== 'object' || isProxy(question) ||
      ![Object.prototype, null].includes(Object.getPrototypeOf(question)) ||
      Reflect.ownKeys(question).length !== 7) {
    throw new Error('Expected an exact clarification question');
  }
  const field = key => {
    const d = Object.getOwnPropertyDescriptor(question, key);
    if (!d?.enumerable || !Object.hasOwn(d, 'value')) throw new Error('Expected a data field');
    return d.value;
  };
  if (field('format') !== format) throw new Error('Invalid clarification format');
  return makeQuestion(field('case'), field('baseline'), field('observed'),
    field('turn'), field('anchor'), field('mode'));
}

const choices = q => q.mode === 'direct' ? direct : focused;
const digest = q => createHash('sha256').update(encodeChallenge(q)).digest('hex');
const reply = (question, choice) => ({ format: 'premisewire/clarify-reply/1', question, choice });

export function clarificationReply(question, choice) {
  const wire = typeof question === 'string' || isUint8Array(question) ? payload(question) : null;
  const q = validate(wire ? JSON.parse(wire.toString('utf8')) : question);
  if (wire && !wire.equals(Buffer.from(encodeChallenge(q)))) {
    throw new Error('Expected a canonical clarification question');
  }
  if (!choices(q).includes(choice)) throw new Error('Invalid clarification choice');
  return reply(digest(q), choice);
}

function payload(wire) {
  if (!(typeof wire === 'string' || isUint8Array(wire)) || Buffer.byteLength(wire) > 512) {
    throw new Error('Expected up to 512 bytes of UTF-8 JSON');
  }
  const raw = typeof wire === 'string' ? Buffer.from(wire) : Buffer.copyBytesFrom(wire);
  return raw.at(-1) === 10 ? raw.subarray(0, -1) : raw;
}

function read(wire, question) {
  const data = payload(wire);
  const hash = digest(question);
  // Only four replies can match. Comparing their canonical bytes also excludes duplicate keys.
  for (const choice of choices(question)) {
    if (!data.equals(Buffer.from(encodeChallenge(reply(hash, choice))))) continue;
    if (choice === 'keep') return question.anchor;
    if (choice === 'add') return 'both';
    if (choice === 'switch') return question.anchor === 'status' ? 'receipt' : 'status';
    return choice;
  }
  throw new Error('Expected a canonical reply to this clarification');
}

export function openClarification({ caseId, baseline, observed, turn, anchor, mode }) {
  const question = Object.freeze(makeQuestion(caseId, baseline, observed, turn, anchor, mode));
  let closed = false;
  function finish(wire, host) {
    if (closed) throw new Error('Clarification already closed');
    // Claim first, including before any host getters that might throw or re-enter.
    closed = true;
    const { state, confirmed, grant } = host;
    if (!states.includes(state) || !direct.includes(confirmed) || !grants.includes(grant)) {
      throw new Error('Invalid clarification state, confirmation or grant');
    }
    if (state !== 'active') return { outcome: state, answer: null };
    const select = read(wire, question);
    if (select === 'clarify') return { outcome: 'clarify', answer: null };
    if (select !== confirmed) return { outcome: 'mismatch', answer: null };
    const request = scopeRequest(caseId, baseline, select);
    // Validate the original reader before wrapping it, including on a denied grant.
    const { load, latest } = host;
    if (typeof latest !== 'function' || isAsyncFunction(latest) || isGeneratorFunction(latest)) {
      throw new Error('Expected a synchronous freshness reader');
    }
    let head;
    const { outcome, answer } = resolveConfirmedScope(encodeChallenge(request), {
      caseId, baseline, confirmed, grant, load,
      latest() { head = latest(); return head; },
    });
    // The resolver checked the loaded capture. Also require the one seen when asking.
    if (outcome === 'answered' && head !== observed) return { outcome: 'superseded', answer: null };
    return { outcome, answer };
  }
  return Object.freeze({ question, finish });
}
