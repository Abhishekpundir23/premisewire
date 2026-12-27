/** Route a correction reply. The host must authenticate the action and verify the reply. */
import { _buildBytes } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { _localAssertionId } from './correction-target.mjs';

const FORMAT = 'premisewire/correction-submission/1';
const packet = value => Buffer.from(encode(value));

function check(ok, message) {
  if (!ok) throw new Error(message);
}

function parse(raw) {
  try {
    return JSON.parse(raw.toString('utf8'));
  } catch {
    throw new Error('Invalid correction submission data');
  }
}

function route(data, conversation, stage, wrapped) {
  check(typeof conversation === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(conversation),
    'Expected a conversation ID');
  check(stage === 'short' || stage === 'all' || stage === 'expanded', 'Invalid correction stage');
  const raw = _buildBytes(data, 'correction packet');
  check(raw.length <= (wrapped ? 1024 : 512), 'Correction packet too large');
  const value = parse(raw);
  const received = wrapped ? value?.reply : value;
  const selection = received?.selection;
  check(selection === null || (stage === 'short' && selection === 'all') ||
    (typeof selection === 'string' && _localAssertionId(selection, selection.split(':', 1)[0])),
    'Invalid correction selection');
  const digest = stage === 'expanded' ? received.display : received.menu;
  check(typeof digest === 'string' && /^[0-9a-f]{64}$/.test(digest), 'Invalid correction digest');
  const reply = stage === 'expanded'
    ? { format: 'premisewire/expanded-choice/1', display: digest, selection }
    : { format: 'premisewire/correction-choice/1', menu: digest, selection };
  // Rebuild from the host's route and known fields only. This also rejects duplicate keys.
  const envelope = { format: FORMAT, conversation, stage, reply };
  const bytes = packet(reply);
  check(bytes.length <= 512 && raw.equals(wrapped ? packet(envelope) : bytes),
    'Expected canonical correction data for this conversation and stage');
  return wrapped ? bytes : envelope;
}

export function correctionSubmission(replyBytes, conversation, stage) {
  check(arguments.length === 3, 'Expected a reply, conversation and stage');
  return route(replyBytes, conversation, stage, false);
}

export function readCorrectionSubmission(submissionBytes, conversation, stage) {
  check(arguments.length === 3, 'Expected a submission, conversation and stage');
  return route(submissionBytes, conversation, stage, true);
}
