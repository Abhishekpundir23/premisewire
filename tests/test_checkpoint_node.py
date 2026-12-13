"""Compare the read-only Node checkpoint reader with guarded Python receipts."""

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import ReplyInbox, canonical, issue_checkpoint, issue_reply

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_BASE = (
    (_ROOT / "examples/network/after.pwn")
    .read_text(encoding="utf-8")
    .replace("source ci checks.pass notes", "source ci checks.pass notes\nsource audit note")
)
_AUDIT = _BASE.replace("node qa", 'audit:1 + note "FYI"\nnode qa')
_MIDDLE = _BASE.replace("node qa", 'ci:4 + notes "First note"\nnode qa')
_AHEAD = _MIDDLE.replace("node qa", 'ci:5 + notes "Later note"\nnode qa')
_FORK = _MIDDLE.replace("First note", "Different note")
_RUNNER = """
    import assert from 'node:assert/strict';
    import { readFileSync } from 'node:fs';
    import { checkCheckpoint } from './integrations/node/checkpoint.mjs';
    const data = JSON.parse(readFileSync(0, 'utf8'));
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _wire(source, scope, missing=()):
    return canonical(issue_checkpoint(source, "qa", scope=scope, unavailable=missing))


def _cases():
    with TemporaryDirectory() as directory:
        root = Path(directory)
        review = dict(before=_BASE, reviewed=_BASE, node="qa", request="r")
        sender = ReplyInbox(root / "sender")
        sender.publish(_BASE, expected_revision=0)
        sender.register(**review, notify="desk")
        sender.deliver(issue_reply(**review), request="r")
        notice = sender.prepare_notice("r")["notice"]
        for scope in ("inputs", "dependencies", "network", "snapshot"):
            for i, (authority, local, missing, offline) in enumerate(
                (
                    (_BASE, _BASE, (), ()),
                    (_AUDIT, _BASE, (), ()),
                    (_BASE, _AUDIT, ("docs",), ()),
                    (_MIDDLE, _BASE, (), ("qa",)),
                    (_FORK, _MIDDLE, (), ()),
                    (_MIDDLE, _AHEAD, (), ()),
                    (_FORK, _AHEAD, ("qa",), ("build",)),
                )
            ):
                receiver = ReplyInbox(root / f"{scope}-{i}")
                receiver.publish(_BASE, expected_revision=0)
                receiver.register(**review, receive="desk", guard=scope)
                receiver.publish(local, expected_revision=1, unavailable=offline)
                required = _wire(authority, scope, missing)
                result = receiver.receive_notice(notice, request="r", checkpoint=required)
                args = [required, _wire(local, scope, offline), "qa", scope]
                yield args, result["gate"], local == _AHEAD and scope != "snapshot"


@unittest.skipUnless(_supported(), "Node.js 22+ required for checkpoint verification")
class CheckpointNodeTest(unittest.TestCase):
    def check(self, data, script):
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _RUNNER + script],
            input=canonical(data),
            cwd=_ROOT,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_all_scopes_and_ahead_prefix_proofs_match_python(self):
        # Sequence four comes from the actual local history, even when the
        # authority holds a conflicting entry at exactly the same position.
        digest = issue_checkpoint(_MIDDLE, "qa")["writers"]["build"]["ci"][1]
        self.check(
            [list(_cases()), digest],
            r"""
            const [cases, digest] = data;
            assert.equal(cases.length, 28);
            for (const [args, expected, needsProof] of cases) {
              const calls = [];
              const prefixAt = (...args) => { calls.push(args); return digest };
              assert.deepEqual(checkCheckpoint(...args, prefixAt), expected);
              assert.deepEqual(calls, needsProof ? [['build', 'ci', 4]] : []);
              const bytes = args.map((v, i) => i < 2 ? Buffer.from(v + '\n') : v);
              assert.deepEqual(checkCheckpoint(...bytes, prefixAt), expected);
              if (needsProof) {
                for (const bad of [undefined, () => null, () => digest.toUpperCase(),
                                   () => 'short', async () => digest]) {
                  assert.throws(() => checkCheckpoint(...args, bad));
                }
              }
            }
            """,
        )

    def test_ordered_authority_remembers_holds_and_rejects_conflicts(self):
        rows = []
        with TemporaryDirectory() as directory:
            root = Path(directory)
            review = dict(before=_BASE, reviewed=_BASE, node="qa", request="r")
            sender = ReplyInbox(root / "sender")
            sender.publish(_BASE, expected_revision=0)
            sender.register(**review, notify="desk")
            sender.deliver(issue_reply(**review), request="r")
            notice = sender.prepare_notice("r")["notice"]
            for scope in ("inputs", "dependencies", "network", "snapshot"):
                recipient = ReplyInbox(root / scope)
                recipient.publish(_BASE, expected_revision=0)
                recipient.register(**review, receive="desk", guard=scope, ordered=True)
                attempts = []
                for epoch, authority in (
                    (7, _MIDDLE),
                    (6, _BASE),
                    (5, _MIDDLE),
                    (7, _MIDDLE),
                    (9, _MIDDLE),
                ):
                    local = _BASE
                    if epoch == 9:
                        local = _MIDDLE
                        recipient.publish(local, expected_revision=1)
                    wire = canonical(issue_checkpoint(authority, "qa", scope=scope, epoch=epoch))
                    receipt = recipient.receive_notice(notice, request="r", checkpoint=wire)
                    attempts.append([wire, _wire(local, scope), receipt["gate"]])
                rows.append([scope, attempts])
        self.check(
            rows,
            r"""
            for (const [scope, attempts] of data) {
              let highest = null;
              for (const [authority, local, expected] of attempts) {
                const gate = checkCheckpoint(authority, local, 'qa', scope, undefined, highest);
                assert.deepEqual(gate, expected);
                if (!highest || gate.epoch > highest.epoch) {
                  highest = Object.freeze({epoch: gate.epoch, checkpoint: gate.checkpoint});
                }
              }
              assert.equal(highest.epoch, 9);
              const [authority, local, initial] = attempts[0];
              const check = (wire, previous) =>
                checkCheckpoint(wire, local, 'qa', scope, undefined, previous);
              assert.throws(() => checkCheckpoint(authority, local, 'qa', scope));
              assert.throws(() => checkCheckpoint(authority, authority, 'qa', scope, undefined, null));
              assert.throws(() => check(local, null));
              assert.throws(() => check(authority, {epoch: 7, checkpoint: '0'.repeat(64)}));
              for (const bad of [undefined, false, {}, {epoch: 7}, {epoch: 7, checkpoint: 'bad'}]) {
                assert.throws(() => check(authority, bad));
              }
              const at = epoch => JSON.stringify({...JSON.parse(authority), epoch});
              for (const epoch of [0, -1, null, '7', false, 1.5, 2 ** 53]) {
                assert.throws(() => check(at(epoch), null));
                assert.throws(() => check(authority, {epoch, checkpoint: initial.checkpoint}));
              }
              const last = check(at(Number.MAX_SAFE_INTEGER), highest);
              assert.equal(last.minimum_epoch, Number.MAX_SAFE_INTEGER);
              assert.equal(last.state, initial.state);
            }
            """,
        )

    def test_reject_noncanonical_or_mismatched_records_on_either_side(self):
        self.check(
            _wire(_BASE, "dependencies"),
            r"""
            const raw = data, node = 'qa', scope = 'dependencies';
            const p = JSON.parse(raw);
            const changed = edit => { const copy = JSON.parse(raw); edit(copy); return JSON.stringify(copy) };
            const bad = [
              p, raw + '\r\n', ' ' + raw, raw + '\n\n', Buffer.from('\uFEFF' + raw),
              Buffer.from([0xff]), ' '.repeat(256 * 1024) + raw, '{"node":"qa",' + raw.slice(1),
              JSON.stringify(Object.fromEntries(Object.entries(p).reverse())),
              changed(x => x.format = 'other'), changed(x => x.policy = '0'.repeat(64)),
              changed(x => x.node = 'build'), changed(x => x.scope = 'inputs'),
              changed(x => x.unavailable = ['qa', 'qa']), changed(x => x.unavailable = ['docs']),
              changed(x => delete x.writers.build), changed(x => delete x.writers.build.audit),
              changed(x => x.writers.build = { ci: x.writers.build.ci, audit: null }),
              changed(x => x.writers.build.ci[0] = 0), changed(x => x.writers.build.ci[0] = true),
              changed(x => x.writers.build.ci[1] = 'bad'),
              changed(x => x.writers.build.audit = [2048, '0'.repeat(64)])
            ];
            for (const other of bad) {
              assert.throws(() => checkCheckpoint(raw, other, node, scope));
              assert.throws(() => checkCheckpoint(other, raw, node, scope));
            }
            assert.throws(() => checkCheckpoint(raw, raw, 'build', scope));
            assert.throws(() => checkCheckpoint(raw, raw, node, 'inputs'));
            """,
        )
