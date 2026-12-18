/** Local MCP client for one host-selected reviewer. Only get(id) takes a model input. */
import { spawn } from 'node:child_process';
import { isDeepStrictEqual } from 'node:util';

const name = 'get_review_cause';
const meta = {
  'io.modelcontextprotocol/protocolVersion': '2026-07-28',
  'io.modelcontextprotocol/clientCapabilities': {}
};
const unavailable = () => new Error('Review unavailable. Ask the host to refresh the review.');

function exact(value, ...keys) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}

function validCause(cause) {
  if (['access', 'withheld'].includes(cause?.kind)) return exact(cause, 'kind');
  if (!Number.isInteger(cause?.revision) || cause.revision < 2 || cause.revision > 256) return false;
  if (['lost', 'restored'].includes(cause.kind)) return exact(cause, 'kind', 'revision');
  if (cause.kind !== 'change' || !exact(cause, 'kind', 'revision', 'fields')) return false;
  const changes = Object.entries(cause.fields ?? {});
  return changes.length > 0 && changes.every(([key, pair]) => {
    if (!Array.isArray(pair) || pair.length !== 2 || pair[0] === pair[1]) return false;
    if (key === 'receipt_current') return pair.every(value => typeof value === 'boolean');
    return key === 'status' && pair.every(value => ['supported', 'refuted', 'unknown'].includes(value));
  });
}

function projection(result, id) {
  const row = result.structuredContent;
  const text = result.content?.[0];
  if (result.isError !== false || !exact(row, 'id', 'attention', 'cause') || row.id !== id ||
      !(row.attention === 'new' ? validCause(row.cause) :
        ['open', 'clear'].includes(row.attention) && row.cause === null) ||
      !Array.isArray(result.content) || result.content.length !== 1 || text?.type !== 'text' ||
      typeof text.text !== 'string' || !isDeepStrictEqual(JSON.parse(text.text), row)) {
    throw unavailable();
  }
  return row;
}

// One request at a time. Fail the session on a protocol error or an unresponsive process.
function session(child) {
  let sequence = 0;
  let pending;
  let stopped = false;
  function abort() {
    stopped = true;
    pending?.reject(unavailable());
    pending = undefined;
    if (child.pid && !child.killed && child.exitCode === null) child.kill();
  }
  const done = new Promise(resolve => child.once('close', () => {
    abort();
    resolve();
  }));
  child.on('error', abort);
  child.stdin.on('error', abort);
  child.stdout.on('error', abort);
  child.stdout.setEncoding('utf8').on('data', chunk => {
    if (!pending) return abort();
    pending.line += chunk;
    const { line } = pending;
    if (Buffer.byteLength(line) > 65536) return abort();
    const lf = line.indexOf('\n');
    if (lf < 0) return;
    if (lf !== line.length - 1) return abort();
    pending.resolve(line);
    pending = undefined;
  });

  async function request(method, params) {
    if (stopped || pending) throw unavailable();
    const id = ++sequence;
    const message = { jsonrpc: '2.0', id, method, params: { ...params, _meta: meta } };
    const timer = setTimeout(abort, 30000);
    try {
      const line = await new Promise((resolve, reject) => {
        pending = { resolve, reject, line: '' };
        child.stdin.write(JSON.stringify(message) + '\n');
      });
      const reply = JSON.parse(line);
      if (!exact(reply, 'jsonrpc', 'id', 'result') || reply.jsonrpc !== '2.0' ||
          reply.id !== id || reply.result?.resultType !== 'complete') throw unavailable();
      return reply.result;
    } catch {
      abort();
      throw unavailable();
    } finally {
      clearTimeout(timer);
    }
  }

  function close() {
    if (pending) abort();
    if (!stopped) {
      stopped = true;
      child.stdin.end();
    }
    return done;
  }
  return { request, close };
}

/** Launch a trusted local interpreter, verify tool discovery and keep its stdio private. */
export async function openReviewTool({
  python = 'python3', feed, database, pending, packets, caseId, reviewer, expected
}) {
  const args = ['-m', 'premisewire', 'observer', 'mcp', feed, '--database', database,
    '--pending', pending, '--packets', packets, '--case', caseId, '--reviewer', reviewer,
    '--expected', expected];
  if (![python, ...args].every(v => typeof v === 'string' && v && v !== '-' && !v.includes('\0'))) {
    throw unavailable();
  }
  const { request, close } = session(spawn(python, args, { stdio: ['pipe', 'pipe', 'ignore'] }));
  try {
    const { tools } = await request('tools/list');
    if (!Array.isArray(tools) || tools.length !== 1 || tools[0]?.name !== name ||
        tools[0]?.annotations?.readOnlyHint !== true) throw unavailable();
  } catch {
    await close();
    throw unavailable();
  }

  async function get(id) {
    if (typeof id !== 'string' || !/^[a-z][a-z0-9_-]{0,47}$/.test(id)) throw unavailable();
    const result = await request('tools/call', { name, arguments: { id } });
    if (result.isError === true) throw unavailable();
    try {
      return projection(result, id);
    } catch {
      await close();
      throw unavailable();
    }
  }
  return Object.freeze({ get, close });
}
