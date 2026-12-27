"""Node and Python produce identical private submissions for the same authenticated actions."""

import shutil
import subprocess
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST, THREAD, journal
from premisewire.protocol import decode

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
PEER = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Journal } from './integrations/node/journal.mjs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import {
  correctionChoices, answerCorrectionChoices,
} from './integrations/node/correction-choices.mjs';
import {
  expandCorrectionChoices, answerExpandedChoices,
} from './integrations/node/correction-expansion.mjs';
import {
  correctionSubmission, readCorrectionSubmission,
} from './integrations/node/correction-submission.mjs';

const { policy, receiver, history, request, grant, actions } = JSON.parse(readFileSync(0, 'utf8'));
const j = new Journal({policy, receiver}).apply(Buffer.from(history, 'hex'), {target: grant.pin});
const latest = () => ({...grant});
const wire = x => Buffer.from(encode(x));
const { writer } = grant;
const short = [writer, 'short', latest], opts = [writer, latest];
const menu = wire(correctionChoices(j, request, ...short));
const full = wire(correctionChoices(j, request, writer, 'all', latest));
const more = wire(answerCorrectionChoices(menu, j, request, 'all', ...short));
const original = [menu, more, j, request];
const display = wire(expandCorrectionChoices(...original, ...opts));
const submissions = actions.map(({conversation, stage, selection, packet}) => {
  const reply = stage === 'expanded'
    ? answerExpandedChoices(display, ...original, selection, ...opts)
    : answerCorrectionChoices(stage === 'all' ? full : menu, j, request, selection,
        writer, stage, latest);
  const data = Buffer.from(packet);
  assert.deepEqual(readCorrectionSubmission(data, conversation, stage), wire(reply));
  assert.throws(() => readCorrectionSubmission(data, 'other', stage));
  const made = encode(correctionSubmission(wire(reply), conversation, stage));
  assert.equal(made, packet);
  return made;
});
console.log(encode(submissions));
"""


def supported():
    if not NODE:
        return False
    version = subprocess.check_output([NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def wire(value):
    return pw.canonical(value).encode()


@unittest.skipUnless(supported(), "Node.js 22+ required for correction submissions")
class SubmissionPeerTests(unittest.TestCase):
    def test_node_replies_survive_restart_and_only_run_once_per_conversation(self):
        current = journal()
        history = current.update()
        grant = dict(pin=current.pin, writer="qa", scope="correction-choices", generation=1)
        opts = dict(writer="qa", latest=grant.copy)
        inputs = current, REQUEST
        menus = {
            view: wire(pw.correction_choices(*inputs, view=view, **opts))
            for view in ("short", "all")
        }
        more = wire(
            pw.answer_correction_choices(menus["short"], *inputs, "all", view="short", **opts)
        )
        original = menus["short"], more, *inputs
        display = wire(pw.expand_correction_choices(*original, **opts))
        path = Path(self.enterContext(TemporaryDirectory())) / "reviews.db"
        queue = pw.CorrectionQueue.create(path)
        actions, expected = [], []

        def action(conversation, stage, selection, raw):
            route = dict(conversation=conversation, stage=stage)
            packet = wire(pw.correction_submission(raw, **route))
            actions.append(dict(**route, selection=selection, packet=packet.decode()))

        for stage in ("short", "all", "expanded"):
            view = "short" if stage == "expanded" else stage
            choices = decode(display if stage == "expanded" else menus[view])["choices"]
            for selection in [*choices, None]:
                sequence = len(expected) + 1
                conversation = f"case-{sequence}"
                queue.register(conversation, menus[view], *inputs, view=view, **opts)
                if stage == "expanded":
                    action(conversation, "short", "all", more)
                    reply = pw.answer_expanded_choices(display, *original, selection, **opts)
                else:
                    reply = pw.answer_correction_choices(
                        menus[view], *inputs, selection, view=view, **opts
                    )
                action(conversation, stage, selection, wire(reply))
                expected.append(
                    dict(
                        sequence=sequence,
                        conversation=conversation,
                        stage=stage,
                        selection=selection,
                    )
                )

        frames = dict(
            policy=asdict(pw.parse(THREAD)[0]),
            receiver=current.receiver,
            history=history.hex(),
            request=REQUEST,
            grant=grant,
            actions=actions,
        )
        result = subprocess.run(
            [NODE, "--input-type=module", "-e", PEER],
            cwd=ROOT,
            input=wire(frames),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        packets = decode(result.stdout)
        self.assertEqual(packets, [a["packet"] for a in actions])

        conversations = [a["conversation"] for a in actions if a["selection"] == "all"]
        for event, packet in zip(actions, packets, strict=True):
            conversation, stage = event["conversation"], event["stage"]
            route = dict(conversation=conversation, stage=stage)
            data = packet.encode()
            self.assertEqual(
                pw.read_correction_submission(data, **route), wire(decode(data)["reply"])
            )
            args = data, *inputs, event["selection"]
            if event["selection"] == "all":
                # Another registered conversation has the very same menu and Show all reply.
                other = next(c for c in conversations if c != conversation)
                self.assertRaises(
                    pw.WireError, queue.submit, *args, conversation=other, stage=stage, **opts
                )
            receipt = queue.submit(*args, **route, **opts)
            self.assertEqual(
                receipt["outcome"], "expanded" if event["selection"] == "all" else "recorded"
            )
            queue = pw.CorrectionQueue(path)
            self.assertEqual(
                queue.submit(*args, **route, **opts), dict(receipt, outcome="duplicate")
            )
        self.assertEqual(queue.entries(), expected)
        self.assertEqual(current.update(), history)
