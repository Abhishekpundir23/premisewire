/** Check a single archive observation against a pinned build explanation. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { verifyBuildExplanation } from './build-explanation.mjs';
import { _buildBytes, _buildSnapshot as snapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';

const LIMIT = 4096;
const hash = value => createHash('sha256').update(encode(value)).digest('hex');
const positive = value => Number.isSafeInteger(value) && value > 0;

function authorize(explanation, left, right, expected, grant) {
  const report = verifyBuildExplanation(explanation, left, right, expected);
  if (!report.question) throw new Error('This build explanation has no archive question');
  const permit = snapshot(grant, LIMIT);
  const { archive, revision, record } = permit ?? {};
  if (typeof archive !== 'string' || !/^[a-z][a-z0-9_-]{0,47}$/.test(archive) ||
      !positive(revision) || typeof record !== 'string' || !/^[0-9a-f]{64}$/.test(record) ||
      encode(permit) !== encode({
        format: 'premisewire/build-lookup/1', explanation: hash(report), archive, revision, record,
      })) {
    throw new Error('Expected a grant for this build explanation');
  }
  return { report, permit };
}

function read(lookup, permit, question) {
  if (typeof lookup !== 'function' || isProxy(lookup) ||
      isAsyncFunction(lookup) || isGeneratorFunction(lookup)) {
    throw new Error('Expected a synchronous archive lookup');
  }
  let row;
  try {
    row = snapshot(lookup(), LIMIT);
  } catch {
    throw new Error('Could not read the build archive');
  }
  const { archive, revision, explanation, record } = permit;
  const first = row?.first;
  if (!Array.isArray(first) || first.length !== 2 || !first.every(n => n === null || positive(n)) ||
      encode(row) !== encode({
        format: 'premisewire/build-publications/1', archive, revision, explanation, question, first,
      }) || hash(row) !== record) {
    throw new Error('Archive record differs from the authorized question or publication');
  }
  const [x, y] = first;
  if (x === null || y === null) return null;
  return x < y ? 'before' : x > y ? 'after' : 'together';
}

/** The host supplies the current context, grant and local first-publication reader. */
export function answerBuild(explanation, left, right, expected, grant, lookup) {
  if (arguments.length !== 6) throw new Error('Expected a build question, histories and archive inputs');
  const { report, permit } = authorize(explanation, left, right, expected, grant);
  const { question, exact, outcomes } = report;
  const answer = read(lookup, permit, question);
  // A host callback may have changed even a valid pair of histories and its
  // explanation together. The original permit binds the entire prior request.
  const current = authorize(explanation, left, right, expected, grant);
  if (encode(current.permit) !== encode(permit)) throw new Error('Build lookup grant changed');
  const updated = answer === null ? { ...exact } : { ...outcomes[answer], verdict: exact.verdict };
  return {
    format: 'premisewire/build-answer/1', explanation: permit.explanation, grant: hash(permit),
    question, answer, original: exact, updated,
  };
}

/** Rebuild the answer locally and compare the complete canonical byte sequence. */
export function verifyBuildAnswer(data, explanation, left, right, expected, grant, lookup) {
  if (arguments.length !== 7) throw new Error('Expected a packet, question, histories and archive inputs');
  const bytes = _buildBytes(data, 'answer');
  if (bytes.length > LIMIT) throw new Error('Expected a build answer of at most 4096 bytes');
  const value = answerBuild(explanation, left, right, expected, grant, lookup);
  if (!bytes.equals(Buffer.from(encode(value))) || !bytes.equals(_buildBytes(data, 'answer'))) {
    throw new Error('Build answer differs from the verified publication');
  }
  return value;
}
