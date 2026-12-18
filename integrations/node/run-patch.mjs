/** Transfer only changed CI job rows while retaining every observation and outage. */
import { _captureFromRows, _jobNames, _jobRows, encodeChallenge } from './challenge.mjs';
import { _buildTransfer, _restoreTransfer } from './observer.mjs';
export { NeedFullFeed } from './observer.mjs';

const FORMAT = 'premisewire/run-patch/1';

// A rerun starts with no observed jobs. An outage, by contrast, does not
// erase the last available observation or reset the current attempt.
function startingRows(previous, attempt) {
  const rows = _jobRows(previous);
  return attempt === previous.attempt ? rows : rows.map(() => [null, 'missing', null]);
}

const unchanged = (row, prior) => row.every((value, i) => value === prior[i]);

function pack(prefix, samples) {
  let previous = prefix.findLast(sample => sample !== null);
  return samples.map(sample => {
    if (sample === null) return null;
    const prior = startingRows(previous, sample.attempt);
    const rows = [];
    _jobRows(sample).forEach((row, i) => {
      if (!unchanged(row, prior[i])) rows.push([i, ...row]);
    });
    previous = sample;
    return { attempt: sample.attempt, status: sample.run_status,
      conclusion: sample.run_conclusion, rows };
  });
}

function unpack(previous, steps) {
  return steps.map(step => {
    if (step === null) return null;
    const rows = startingRows(previous, step.attempt);
    if (Object.keys(step).length !== 4 || !Array.isArray(step.rows) ||
        step.rows.length > rows.length) throw new Error('Invalid run patch step');
    let last = -1;
    for (const entry of step.rows) {
      if (!Array.isArray(entry) || entry.length !== 4) throw new Error('Invalid run patch row');
      const [index, ...row] = entry;
      if (!Number.isSafeInteger(index) || index <= last || index >= rows.length ||
          row[0] === null || unchanged(row, rows[index])) {
        throw new Error('Expected changed jobs in strictly increasing index order');
      }
      rows[index] = row;
      last = index;
    }
    previous = _captureFromRows(previous, step, rows);
    return previous;
  });
}

/** Encode the suffix after an acknowledged prefix of a trusted collector's feed. */
export function buildRunPatch(feed, { since }) {
  return _buildTransfer(feed, since, FORMAT, 'steps', pack);
}

/** Rebuild and verify a complete feed. Supply the expected digest independently. */
export function restoreRunPatch(patch, options) {
  return _restoreTransfer(patch, options, FORMAT, 'steps', unpack).target;
}

/** Classify every checked observation. A matching receipt does not grant permission to read. */
export function inspectRunPatch(patch, options) {
  const { target, offset } = _restoreTransfer(patch, options, FORMAT, 'steps', unpack);
  const prefix = target.samples.slice(0, offset);
  let previous = prefix.findLast(sample => sample !== null);
  let unavailable = prefix.at(-1) === null;
  const names = _jobNames(previous);
  const events = target.samples.slice(offset).map((current, index) => {
    const revision = offset + index + 1;
    if (current === null) {
      unavailable = true;
      return { revision, kind: 'outage' };
    }
    const jobs = names.filter(name =>
      encodeChallenge(previous.jobs[name]) !== encodeChallenge(current.jobs[name]));
    const receipt_current = encodeChallenge(previous.receipt) === encodeChallenge(current.receipt);
    let kind = 'workflow';
    if (previous.status !== current.status) kind = 'verdict';
    else if (!receipt_current) kind = 'proof';
    else if (jobs.length) kind = 'jobs';
    else if (previous.fingerprint === current.fingerprint) kind = 'replay';
    const event = { revision, kind, after_outage: unavailable, attempt: current.attempt,
      skipped_attempts: Math.max(0, current.attempt - previous.attempt - 1),
      before: previous.status, after: current.status, jobs, receipt_current };
    previous = current;
    unavailable = false;
    return event;
  });
  return { format: 'premisewire/run-impact/1', case: target.case, offset, digest: target.digest,
    revision: target.samples.length, events };
}
