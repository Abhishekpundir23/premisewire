import assert from 'node:assert/strict';

// A fresh host per call. Return the same mutable authority object at every
// sample to exercise the reader's obligation to preserve the previous value.
export function invoke(t, reads, call) {
  const state = structuredClone(t.opening);
  let log = '';
  function authority() {
    log += 'A';
    return state;
  }
  function lookup(key, phase, permission) {
    log += phase === 2 ? '2' : '1';
    if (t.at === phase) Object.assign(state, structuredClone(t.closing));
    if (t.fault === 'offline-' + phase || t.fault === 'target-' + phase ||
        permission.target !== t.targets[key]) throw new Error('Archive unavailable');
    const row = structuredClone(t.rows[key]);
    if (t.fault === 'row-' + phase) row.revision++;
    return row;
  }
  const value = call(authority, access => lookup('first', log.includes('1') ? 3 : 1, access),
    access => lookup('second', 2, access));
  assert.equal(log, reads, t.name);
  return value;
}
