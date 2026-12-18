/** Optional adapter for model output. The canonical reference wire remains strict. */
import { resolveReviewRefs } from './review-refs.mjs';

const token = /^r1\.[A-Za-z0-9_-]{43}$/;
const invalid = () => new Error('Expected a review reference array with JSON whitespace only');

export function resolveModelRefs(draft, slots, host) {
  if (!(typeof draft === 'string' || draft instanceof Uint8Array) ||
      Buffer.byteLength(draft) > 32768) throw invalid();

  // A one-to-one byte conversion preserves BOMs and invalid bytes for rejection.
  const raw = typeof draft === 'string' ? draft : Buffer.from(draft).toString('latin1');
  if (/[^\x00-\x7f]/.test(raw)) throw invalid();
  let refs;
  try {
    refs = JSON.parse(raw);
  } catch {
    throw invalid();
  }
  if (!Array.isArray(refs) || refs.length < 1 || refs.length > 512 ||
      !refs.every(ref => typeof ref === 'string' && token.test(ref))) throw invalid();

  // Token validation excludes whitespace inside strings. Exact comparison also
  // rejects JSON escapes that decode to otherwise valid reference characters.
  const compact = JSON.stringify(refs);
  if (raw.replace(/[ \t\r\n]/g, '') !== compact) throw invalid();
  return resolveReviewRefs(compact, slots, host);
}
