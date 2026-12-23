/** Recheck a saved answer against a live worker and two host authority readings. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { answerBuild, verifyBuildAnswer } from './build-answer.mjs';
import { verifyBuildExplanation } from './build-explanation.mjs';
import { _buildBytes, _buildSnapshot as snapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';

const LIMIT = 4096;
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const hash = value => digest(encode(value));
const pin = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const name = value => typeof value === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(value);
const positive = value => Number.isSafeInteger(value) && value > 0;
const synchronous = fn => typeof fn === 'function' && !isProxy(fn) &&
  !isAsyncFunction(fn) && !isGeneratorFunction(fn);

function packet(data) {
  const bytes = _buildBytes(data, 'answer or refresh');
  if (bytes.length > LIMIT) throw new Error('Expected a packet of at most 4096 bytes');
  return bytes;
}

/** The host keeps this bookmark separately from the verified answer bytes. */
export function bookmarkBuildAnswer(previous, explanation, left, right, expected, grant, lookup) {
  if (arguments.length !== 7) throw new Error('Expected a complete archive answer request');
  const answer = verifyBuildAnswer(previous, explanation, left, right, expected, grant, lookup);
  const { archive, revision } = snapshot(grant, LIMIT);
  return {
    format: 'premisewire/build-bookmark/1', answer: hash(answer), grant: answer.grant,
    archive, revision,
  };
}

// Reconstruct the four possible packets. The bookmark identifies the one
// verified earlier, without requiring permission to reopen that old archive.
function checkSaved(bytes, report, saved) {
  const { question, exact, outcomes } = report;
  const { archive, revision, grant } = saved ?? {};
  if (!question || !name(archive) || !positive(revision) || !pin(grant) ||
      encode(saved) !== encode({
        format: 'premisewire/build-bookmark/1', answer: digest(bytes), grant, archive, revision,
      })) throw new Error('Expected a verified bookmark for the saved answer');
  const explanation = hash(report);
  for (const answer of [null, 'before', 'together', 'after']) {
    const candidate = {
      format: 'premisewire/build-answer/1', explanation, grant, question,
      answer, original: exact, updated: { ...exact, ...outcomes[answer] },
    };
    if (bytes.equals(Buffer.from(encode(candidate)))) return;
  }
  throw new Error('Saved answer differs from the original explanation');
}

function approvedPair(permit, grant) {
  if (permit === null || grant === null) return permit === grant;
  const { archive, revision, explanation, target } = permit ?? {};
  if (!name(archive) || !positive(revision) || !pin(explanation) || !pin(target) ||
      !pin(grant?.record)) return false;
  const scope = { archive, revision, explanation };
  return encode(permit) === encode({ format: 'premisewire/build-archive/1', ...scope, target }) &&
    encode(grant) === encode({ format: 'premisewire/build-lookup/1', ...scope, record: grant.record });
}

export { approvedPair as _approvedPair };

function readAuthority(authority, report, saved) {
  if (!synchronous(authority)) throw new Error('Expected a synchronous authority reader');
  let value;
  try {
    value = snapshot(authority(), LIMIT);
  } catch {
    throw new Error('Could not read the build authority');
  }
  const { generation, context, permission, grant } = value ?? {};
  if (!positive(generation) || !pin(context) || !approvedPair(permission, grant) ||
      encode(value) !== encode({
        format: 'premisewire/build-authority/1', generation, context, permission, grant,
      })) throw new Error('Expected a complete build authority');
  if (context === report.context && grant &&
      (grant.explanation !== hash(report) || grant.archive !== saved.archive ||
       grant.revision < saved.revision ||
       (grant.revision === saved.revision && hash(grant) !== saved.grant))) {
    throw new Error('Approval does not cover this saved answer');
  }
  return value;
}

// Both readers validate the original inputs before any I/O. The async reader
// can now ask for two positions without passing the host decision to a peer.
export function _openBuildRefresh(previous, explanation, left, right, expected, bookmark, authority) {
  const bytes = packet(previous);
  const saved = snapshot(bookmark, LIMIT);
  const report = verifyBuildExplanation(explanation, left, right, expected);
  checkSaved(bytes, report, saved);

  function unchanged() {
    if (!bytes.equals(packet(previous)) || encode(snapshot(bookmark, LIMIT)) !== encode(saved) ||
        encode(verifyBuildExplanation(explanation, left, right, expected)) !== encode(report)) {
      throw new Error('Original inputs changed while refreshing the answer');
    }
  }

  const first = readAuthority(authority, report, saved);
  unchanged();
  const opening = hash(first);
  const skip = first.context !== report.context ? 'recaptured' : !first.grant ? 'withdrawn' : null;

  function finish(lookup) {
    let current = null, status = skip;
    if (!skip) {
      try {
        current = answerBuild(explanation, left, right, expected, first.grant, () => {
          if (!synchronous(lookup)) throw new Error('Expected a synchronous archive reader');
          return lookup({ ...first.permission });
        });
      } catch {
        // An unreadable or inconsistent live projection supplies no answer.
        // Fail separately if the callback changed any original input.
        current = null;
      }
      unchanged();
      status = !current ? 'unavailable' : hash(current) === saved.answer ? 'current' : 'replaced';
    }
    const last = readAuthority(authority, report, saved);
    unchanged();
    if (encode(first) !== encode(last)) {
      status = 'changed';
      current = null;
    }
    return {
      format: 'premisewire/build-refresh/1', bookmark: hash(saved),
      opening, closing: hash(last), status, current,
    };
  }

  return { allowed: skip === null, opening, question: report.question, finish };
}

/** The host must check the permitted publication target at the live worker. */
export function refreshBuildAnswer(previous, explanation, left, right, expected, bookmark,
  authority, lookup) {
  if (arguments.length !== 8) throw new Error('Expected a saved answer and both host readers');
  const check = _openBuildRefresh(previous, explanation, left, right, expected, bookmark, authority);
  return check.finish(lookup);
}

// Snapshot before any callbacks and compare both copies after the new read.
export function _expectBuildRefresh(data) {
  const bytes = packet(data);
  return result => {
    if (!bytes.equals(Buffer.from(encode(result))) || !bytes.equals(packet(data))) {
      throw new Error('Refresh differs from the local authority or archive');
    }
    return result;
  };
}

/** Verify by observing the current authority again, never by trusting a sender's status. */
export function verifyBuildRefresh(data, previous, explanation, left, right, expected, bookmark,
  authority, lookup) {
  if (arguments.length !== 9) throw new Error('Expected a refresh packet and original request');
  const check = _expectBuildRefresh(data);
  return check(refreshBuildAnswer(previous, explanation, left, right, expected, bookmark,
    authority, lookup));
}
