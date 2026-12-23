/** Recheck a saved answer through a host-selected local publication worker. */
import { createHash, randomBytes } from 'node:crypto';
import { lstatSync } from 'node:fs';
import { createConnection } from 'node:net';
import { dirname, normalize } from 'node:path';
import { isGeneratorFunction, isProxy } from 'node:util/types';
import { _expectBuildRefresh, _openBuildRefresh } from './build-refresh.mjs';
import { _buildBytes } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';

const LIMIT = 512;
const unavailable = () => new Error('Build worker unavailable');
const packet = value => Buffer.from(encode(value));

function bounded(data) {
  const bytes = _buildBytes(data, 'worker message');
  if (bytes.length > LIMIT) throw unavailable();
  return bytes;
}

/** One absolute deadline and one EOF-delimited request per Unix socket. */
export function buildWorkerChannel(path, timeoutMs = 3000) {
  if (arguments.length > 2 || process.platform === 'win32' ||
      typeof path !== 'string' || !path.isWellFormed() || !path.startsWith('/') ||
      path.includes('\0') || path.split('/').includes('..') || Buffer.byteLength(path) > 103 ||
      !Number.isSafeInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 30000) {
    throw new Error('Expected a local Unix socket path and a timeout of 1–30000 ms');
  }
  return async request => {
    try {
      const bytes = bounded(request);
      const { authority, nonce } = JSON.parse(bytes);
      if (![authority, nonce].every(x => typeof x === 'string' && /^[0-9a-f]{64}$/.test(x)) ||
          !bytes.equals(packet({ format: 'premisewire/build-read/1', authority, nonce }))) {
        throw unavailable();
      }
      // The host controls the directory and its ancestors. Recheck the
      // immediate parent on each connection, never following a final link.
      const dir = lstatSync(dirname(normalize(path)));
      if (!dir.isDirectory() || dir.uid !== process.geteuid() || (dir.mode & 0o7777) !== 0o700 ||
          !lstatSync(path).isSocket()) throw unavailable();

      const response = Buffer.alloc(LIMIT);
      let size = 0;
      return await new Promise((resolve, reject) => {
        const deadline = performance.now() + timeoutMs;
        const socket = createConnection({ path, allowHalfOpen: true });
        const timer = setTimeout(() => socket.destroy(unavailable()), timeoutMs);
        socket.on('error', () => reject(unavailable()));
        socket.on('data', chunk => {
          if (size + chunk.length > LIMIT) return socket.destroy(unavailable());
          size += chunk.copy(response, size);
        });
        socket.once('close', failed => {
          clearTimeout(timer);
          if (failed || !size || !socket.readableEnded || !socket.writableFinished ||
              performance.now() >= deadline) return reject(unavailable());
          resolve(response.subarray(0, size));
        });
        socket.end(bytes);
      });
    } catch {
      // A system error may include the private socket name.
      throw unavailable();
    }
  };
}

/** Rebuild the complete publication locally and check it against the host's grant. */
export async function refreshBuildFromWorker(previous, explanation, left, right, expected,
  bookmark, authority, exchange) {
  if (arguments.length !== 8) throw new Error('Expected a saved answer, authority and worker');
  const check = _openBuildRefresh(previous, explanation, left, right, expected, bookmark, authority);
  if (!check.allowed) return check.finish();
  let first;
  try {
    if (typeof exchange !== 'function' || isProxy(exchange) || isGeneratorFunction(exchange)) {
      throw unavailable();
    }
    const bytes = packet({
      format: 'premisewire/build-read/1', authority: check.opening, nonce: randomBytes(32).toString('hex'),
    });
    // Commit to the exact request before handing the mutable buffer to the channel.
    const request = createHash('sha256').update(bytes).digest('hex');
    const response = bounded(await exchange(bytes));
    first = JSON.parse(response).first;
    const exact = { format: 'premisewire/build-read-result/1', request, first };
    if (!response.equals(packet(exact))) throw unavailable();
  } catch {
    // The second authority sample still runs after a disconnect or bad response.
    return check.finish();
  }
  return check.finish(({ archive, revision, explanation }) => ({
    format: 'premisewire/build-publications/1', archive, revision, explanation,
    question: check.question, first,
  }));
}

/** A prior refresh, even if well formed, never supplies positions for a fresh check. */
export async function verifyBuildFromWorker(data, previous, explanation, left, right, expected,
  bookmark, authority, exchange) {
  if (arguments.length !== 9) throw new Error('Expected a refresh packet and original request');
  const check = _expectBuildRefresh(data);
  return check(await refreshBuildFromWorker(previous, explanation, left, right, expected,
    bookmark, authority, exchange));
}
