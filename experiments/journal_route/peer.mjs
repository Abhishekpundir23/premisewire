/** Experimental delivery choice using only the two local journals and the link profile. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { Journal } from '../../integrations/node/journal.mjs';

function delayBytes(profile) {
  if (!profile || typeof profile !== 'object' ||
      ![Object.prototype, null].includes(Object.getPrototypeOf(profile)) ||
      Reflect.ownKeys(profile).length !== 2) {
    throw new TypeError('Expected just mbps and delay_us');
  }
  const rate = Object.getOwnPropertyDescriptor(profile, 'mbps')?.value;
  const wait = Object.getOwnPropertyDescriptor(profile, 'delay_us')?.value;
  if (!Number.isSafeInteger(rate) || rate < 1 || rate > 10000 ||
      !Number.isSafeInteger(wait) || wait < 0 || wait > 10000000) {
    throw new RangeError('Expected integer Mbit/s and extra microseconds within range');
  }
  return Math.ceil(rate * (wait + 150) / 8);
}

export function choose(opening, local, profile) {
  if (arguments.length !== 3 || !Journal.isJournal(opening)) {
    throw new TypeError('Expected a checked opening, a second journal or null and a link profile');
  }
  const delay = delayBytes(profile);
  const skip = { route: 'inline', request: Buffer.alloc(0), credit: 0, overhead: 0, delay };
  if (local === null) return skip;
  const request = opening.inventory(local); // Reject even a shorter competing writer history.
  if (request.toString() === '{}') return skip;

  const counts = new Map(opening.events.map(row => [row.agent, row.seq]));
  const writers = new Set(counts.keys());
  const samples = new Set();
  for (const row of local.events) {
    if (row.seq <= (counts.get(row.agent) ?? 0)) continue;
    writers.add(row.agent);
    // Restart at each record. A sample may start or end mid-character.
    const text = Buffer.from(row.evidence, 'utf8');
    for (let start = 0; start + 64 <= text.length; start += 64) {
      samples.add(text.toString('hex', start + 24, start + 40));
    }
  }
  const credit = 32 * samples.size;
  const overhead = request.length + 69 + 5 * Object.keys(opening.policy.sources).length + 32 * writers.size;
  return credit > overhead + delay
    ? { route: 'partial', request, credit, overhead, delay }
    : { ...skip, credit, overhead };
}

// The following fixture runner sees the supplier only after all choices are made.
function read(policy, receiver, hex, target) {
  const bytes = Buffer.from(hex, 'hex');
  assert.equal(bytes.toString('hex'), hex);
  return new Journal({ policy, receiver }).apply(bytes, { target });
}

function exchange(row) {
  const { policy, receiver, since, target } = row;
  const opening = read(policy, receiver, row.opening, since);
  const local = row.local === null ? null : read(policy, row.local_receiver, row.local, row.local_pin);
  if (local === null) assert.deepEqual([row.local_receiver, row.local_pin], [null, null]);
  const choices = row.profiles.map(profile => choose(opening, local, profile));

  const end = read(policy, receiver, row.end, target);
  const other = row.alternate === null ? null : read(policy, receiver, row.alternate, row.other_target);
  if (other === null) assert.equal(row.other_target, null);
  else assert.notEqual(other.pin, target);

  return choices.map(choice => {
    const partial = choice.route === 'partial';
    const reply = journal => partial
      ? journal.supply(opening, choice.request)
      : { frame: journal.update({ since }), suffix: Buffer.alloc(0) };
    const apply = (journal, { frame, suffix }) => partial
      ? journal.applyPartial(frame, { local, suffix, target })
      : journal.apply(frame, { target });
    const response = reply(end);
    const saved = apply(opening, response);
    assert.equal(saved.update().toString('hex'), row.end);
    assert.equal(apply(saved, response), saved);
    if (other) {
      const wrong = reply(other);
      assert.throws(() => apply(opening, wrong));
      assert.throws(() => apply(saved, wrong));
    }
    return { ...choice, request: choice.request.toString('hex'),
      frame: response.frame.toString('hex'), suffix: response.suffix.toString('hex') };
  });
}

if (import.meta.main ?? (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href)) {
  process.stdout.write(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(exchange)));
}
