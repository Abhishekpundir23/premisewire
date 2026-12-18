/** Resume a saved reference draft with an independent pin and the live review desk. */
import { createHash } from 'node:crypto';
import { closeSync, constants, fstatSync, openSync, readSync } from 'node:fs';
import { _resolveFromReader } from './review-refs.mjs';

function checkpoint(path) {
  if (typeof path !== 'string' || !path || path === '-' || path.includes('\0') ||
      !constants.O_NOFOLLOW || !constants.O_NONBLOCK) throw new Error();
  const fd = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const stat = fstatSync(fd);
    if (!stat.isFile() || !stat.size || stat.size > 32768) throw new Error();
    // Read one extra byte to catch growth without letting a growing file set the bound.
    const bytes = Buffer.alloc(stat.size + 1);
    let used = 0;
    while (used < bytes.length) {
      const count = readSync(fd, bytes, used, bytes.length - used);
      if (!count) break;
      used += count;
    }
    if (used !== stat.size) throw new Error();
    return bytes.subarray(0, used);
  } finally {
    closeSync(fd);
  }
}

export function resumeReviewRefs(path, digest, slots, host) {
  return _resumeReviewRefs(path, digest, slots, host);
}

/** Internal variant for a receiver that must also recheck its inbox entry. */
export function _resumeReviewRefs(path, digest, slots, host, checkArrival) {
  try {
    if (typeof digest !== 'string' || !/^[a-f0-9]{64}$/.test(digest)) throw new Error();
    return _resolveFromReader(() => {
      const bytes = checkpoint(path);
      if (createHash('sha256').update(bytes).digest('hex') !== digest) throw new Error();
      return bytes;
    }, slots, host, checkArrival);
  } catch {
    throw new Error('Review unavailable. Ask the host to refresh the review.');
  }
}
