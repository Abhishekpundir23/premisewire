/** Compare the same Python bytes with both JavaScript readers and return the replies. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Journal } from '../../integrations/node/journal.mjs';
import { Watch } from '../../integrations/node/watch.mjs';
import { inventory, receive, send } from '../journal_partial/peer.mjs';

const bytes = value => Buffer.from(value, 'hex');
const flip = (data, index) => {
  const copy = Buffer.from(data);
  copy[index] ^= 1;
  return copy;
};
function read(policy, receiver, frame, target) {
  return new Journal({ policy, receiver }).apply(bytes(frame), { target });
}

function exchange(row) {
  const { policy, receiver, local_receiver: at, target } = row;
  const opening = read(policy, receiver, row.opening, row.opening_pin);
  const local = read(policy, at, row.local, row.local_pin);
  const closing = read(policy, receiver, row.closing, target);
  const request = opening.inventory(local);
  assert.deepEqual(request, inventory(opening, local));
  assert.deepEqual(request, bytes(row.request));
  const { frame, suffix } = closing.supply(opening, bytes(row.request));
  assert.deepEqual({frame, suffix}, send(opening, closing, request));
  assert.deepEqual(frame, bytes(row.frame));
  assert.deepEqual(suffix, bytes(row.suffix));

  const saved = opening.applyPartial(bytes(row.frame), {local, suffix: bytes(row.suffix), target});
  const legacy = receive(opening, local, frame, suffix, target);
  assert.deepEqual(saved.update(), legacy.update());
  assert.deepEqual(saved.update(), closing.update());
  assert.equal(saved.applyPartial(frame, {local, suffix, target}), saved);
  assert.equal(receive(legacy, local, frame, suffix, target), legacy);
  const faults = [
    [local, frame, suffix, local.pin],
    [local, flip(frame, 4), suffix, target],
    [local, frame.subarray(0, -1), suffix, target],
    [local, frame, Buffer.concat([suffix, Buffer.from('!')]), target],
  ];
  if (suffix.length) faults.push(
    [local, frame, flip(suffix, 36), target],
    [local, frame, Buffer.alloc(0), target],
    [closing, frame, suffix, target],
  );
  for (const now of [opening, saved]) {
    for (const [other, part, packet, pin] of faults) {
      assert.throws(() => receive(now, other, part, packet, pin));
      assert.throws(() => now.applyPartial(part, {local: other, suffix: packet, target: pin}));
    }
  }
  return { request: request.toString('hex'), frame: frame.toString('hex'),
    suffix: suffix.toString('hex'), inline: saved.update().toString('hex'),
    refusals: 2 * faults.length };
}

function bookstore(data) {
  const {policy, receiver, local_receiver: at, target} = data;
  const opening = read(policy, receiver, data.opening, data.since);
  const local = read(policy, at, data.local, data.local_pin);
  const newer = read(policy, at, data.retry.advanced, data.retry.advanced_pin);
  const request = opening.inventory(local);
  assert.equal(request.toString(), data.inventory);
  const frame = bytes(data.frame), watch = new Watch(opening, ['pickup']);
  const packet = bytes(data.cases.receipt.suffix);
  const approved = opening.applyPartial(frame, {local, suffix: packet, target});
  for (const choice of Object.values(data.cases)) {
    const suffix = bytes(choice.suffix);
    const saved = opening.applyPartial(frame, {local, suffix, target: choice.pin});
    assert.deepEqual(saved.supply(opening, request), {frame, suffix});
    assert.deepEqual(saved.update(), receive(opening, local, frame, suffix, choice.pin).update());
    assert.deepEqual(watch.follow(saved, {target: choice.pin}).report, choice.report);
    if (!choice.accepted) for (const journal of [opening, approved]) {
      assert.throws(() => journal.applyPartial(frame, {local, suffix, target}));
      assert.throws(() => receive(journal, local, frame, suffix, target));
    }
  }
  assert.throws(() => approved.applyPartial(frame, {local: newer, suffix: packet, target}));
  assert.throws(() => receive(approved, newer, frame, packet, target));
  assert.equal(approved.applyPartial(frame, {local, suffix: packet, target}), approved);
}

const { rows, pickup } = JSON.parse(readFileSync(0, 'utf8'));
if (pickup) bookstore(pickup);
process.stdout.write(JSON.stringify(rows.map(exchange)));
