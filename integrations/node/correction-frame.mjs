/** PWS1 is an optional binary encoding of a canonical correction submission. */
import { _buildBytes } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { correctionSubmission, readCorrectionSubmission } from './correction-submission.mjs';

const MAGIC = Buffer.from('PWS1');
const STAGES = ['short', 'all', 'expanded'];
const wire = value => Buffer.from(encode(value));

function check(ok) {
  if (!ok) throw new Error('Expected one PWS1 frame for the original conversation and stage');
}

export function packCorrectionSubmission(submissionBytes, conversation, stage) {
  check(arguments.length === 3);
  const raw = readCorrectionSubmission(submissionBytes, conversation, stage);
  const reply = JSON.parse(raw.toString('utf8'));
  const digest = stage === 'expanded' ? reply.display : reply.menu;
  const { selection } = reply;
  const parts = [MAGIC, Buffer.from([STAGES.indexOf(stage), conversation.length]),
    Buffer.from(conversation), Buffer.from(digest, 'hex')];
  if (selection === null || selection === 'all') {
    parts.push(Buffer.from([selection === null ? 0 : 255]));
  } else {
    const [writer, number] = selection.split(':');
    const seq = Buffer.alloc(2);
    seq.writeUInt16BE(Number(number));
    parts.push(Buffer.from([writer.length]), Buffer.from(writer), seq);
  }
  return Buffer.concat(parts);
}

export function unpackCorrectionSubmission(frameBytes, conversation, stage) {
  check(arguments.length === 3);
  const frame = _buildBytes(frameBytes, 'correction frame');
  check(frame.length >= 40 && frame.length <= 137 && frame.subarray(0, 4).equals(MAGIC));
  const size = frame[5], digestAt = 6 + size, tagAt = digestAt + 32;
  check(size >= 1 && size <= 48 && tagAt < frame.length && frame[4] === STAGES.indexOf(stage));
  // latin1 preserves high bits so the submission grammar rejects non-ASCII names.
  check(frame.toString('latin1', 6, digestAt) === conversation);
  const digest = frame.toString('hex', digestAt, tagAt);
  const tag = frame[tagAt], start = tagAt + 1;
  let selection;
  if (tag === 0 || tag === 255) {
    check(frame.length === start);
    selection = tag === 0 ? null : 'all';
  } else {
    check(tag <= 48 && frame.length === start + tag + 2);
    selection = frame.toString('latin1', start, start + tag) + ':' + frame.readUInt16BE(start + tag);
  }
  const reply = stage === 'expanded'
    ? { format: 'premisewire/expanded-choice/1', display: digest, selection }
    : { format: 'premisewire/correction-choice/1', menu: digest, selection };
  return wire(correctionSubmission(wire(reply), conversation, stage));
}
