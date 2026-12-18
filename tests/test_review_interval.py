"""A latest pass, an uninterrupted pass and an unchanged citation can differ."""

import shutil
import subprocess
import unittest
from hashlib import sha256
from itertools import product
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture
from premisewire.review_interval import review_interval


def capture(attempt, required="success", docs="success"):
    return _capture(350, "a" * 40, 87, attempt, "success", required, docs)


def feed(*samples):
    return build_feed(case_id="parcel", samples=list(samples))


def options(packet, offset=1):
    prefix = feed(*packet["samples"][:offset])
    last = prefix["samples"][-1]
    return dict(
        case_id="parcel",
        expected=packet["digest"],
        opening=dict(
            case="parcel",
            revision=offset,
            fingerprint=last and last["fingerprint"],
            digest=prefix["digest"],
        ),
        grant="both",
    )


def examples():
    start = capture(1, docs="in_progress")
    done, rerun, later = capture(1), capture(2), capture(3)
    failed, pending = capture(2, "failure"), capture(2, "queued")
    # The optional Docs job can change the workflow fingerprint without
    # changing the selected checks or the evidence cited for those checks.
    yield [start], 1, ("yes", "yes", "yes")
    yield [start, capture(1, docs="failure")], 1, ("yes", "yes", "yes")
    yield [start, None, done], 1, ("yes", "unknown", "yes")
    yield [done, rerun], 1, ("yes", "yes", "no")
    yield [done, later], 1, ("yes", "unknown", "no")
    yield [done, pending, rerun], 1, ("yes", "unknown", "no")
    yield [done, None], 1, ("unknown", "unknown", "unknown")
    yield [done, failed, None, later], 1, ("yes", "no", "no")
    yield [done, None, failed], 1, ("no", "no", "no")
    yield [done, None, capture(3, "timed_out")], 1, ("no", "no", "no")
    yield [done, failed, None, later], 4, ("yes", "yes", "yes")
    yield [done, failed, None, later, capture(4)], 4, ("yes", "yes", "no")
    yield [done, None, done, rerun], 3, ("yes", "yes", "no")
    yield [done, None] * 127 + [done, rerun], 256, ("yes", "yes", "yes")
    for state in ("-", "skipped", "cancelled", "in_progress"):
        yield [done, capture(2, state)], 1, ("unknown", "unknown", "no")

    # Exercise both directions of every verdict change, including outages.
    verdict = {"success": "yes", "failure": "no", "queued": "unknown", None: "unknown"}
    for middle, end in product(verdict, repeat=2):
        if middle is end is None:
            continue  # A duplicate outage poll is not a revision.
        states = (middle, end)
        samples = [done, middle and capture(2, middle), end and capture(3, end)]
        if "failure" in states:
            continuous = "no"
        else:
            continuous = "yes" if states == ("success", "success") else "unknown"
        yield samples, 1, (verdict[end], continuous, "unknown" if end is None else "no")


def invalid():
    a, b, c = capture(1), capture(2), capture(3)
    packet = feed(a, b, c)
    host = options(packet, 2)
    opening = host["opening"]
    for change in [
        {"case": "other"},
        {"fingerprint": a["fingerprint"]},
        {"digest": packet["digest"]},
        {"extra": True},
        *({"revision": v} for v in (True, "2", 0, -1, 1, 4, 257)),
    ]:
        yield packet, dict(host, opening=opening | change)
    yield packet, dict(host, opening=None)
    yield packet, dict(host, case_id="other", opening=dict(opening, case="other"))
    yield packet, dict(host, expected=opening["digest"])
    # Same opening revision and fingerprint, different prefix.
    yield packet, dict(host, opening=options(feed(capture(1, "failure"), b), 2)["opening"])
    for sample in (None, capture(2, "failure"), capture(2, "in_progress")):
        target = feed(a, sample, c)
        yield target, options(target, 2)

    for wire in (
        " " + canonical(packet),
        canonical(packet) + "\n\n",
        '{"case":"parcel",' + canonical(packet)[1:],
    ):
        yield wire, host
    yield dict(packet, extra=True), host
    yield dict(packet, samples=[dict(a, status="refuted"), b, c]), host
    yield dict(packet, samples=[a, b, dict(c, status="refuted")]), host
    yield dict(packet, samples=[a, dict(b, receipt=a["receipt"]), c]), host
    # Supply matching pins even for illegal histories. Every revision must be
    # checked, including history before the opening and after a known failure.
    for samples in (
        [a, a],
        [a, None, None],
        [a, c, None, b],
        [a, capture(2, "failure"), capture(2)],
        [a, capture(2, "failure"), dict(c, receipt=b["receipt"])],
    ):
        preimage = [packet["format"], packet["case"], [s and s["fingerprint"] for s in samples]]
        digest = sha256(canonical(preimage).encode()).hexdigest()
        yield dict(packet, samples=samples, digest=digest), dict(options(packet), expected=digest)


class ReviewInterval(unittest.TestCase):
    def test_endpoints_and_inclusive_history(self):
        for samples, offset, (current, continuous, citation) in examples():
            packet = feed(*samples)
            host = options(packet, offset)
            expected = dict(
                action="checked",
                case="parcel",
                digest=packet["digest"],
                offset=offset,
                revision=len(samples),
                current=current,
                continuous=continuous,
                citation=citation,
            )
            original = canonical([packet, host])
            for value in (packet, canonical(packet), canonical(packet).encode() + b"\n"):
                self.assertEqual(review_interval(value, **host), expected)
            self.assertEqual(canonical([packet, host]), original)

    def test_extending_a_fixed_interval_cannot_undo_a_gap_or_a_failure(self):
        samples = [capture(1), capture(2), None, capture(2), capture(3, "failure"), capture(4)]
        observed = []
        for length in range(1, len(samples) + 1):
            packet = feed(*samples[:length])
            observed.append(review_interval(packet, **options(packet))["continuous"])
        self.assertEqual(observed, ["yes", "yes", "unknown", "unknown", "no", "no"])

    def test_reject_invalid_wire_history_and_authority(self):
        for index, (packet, host) in enumerate(invalid()):
            with self.subTest(index=index), self.assertRaises(WireError):
                review_interval(packet, **host)

    def test_grant_precedes_all_evidence_and_authority_checks(self):
        poison = object()
        host = dict(case_id=poison, opening=poison, expected=poison)
        for grant in ("none", "status", "receipt"):
            self.assertEqual(review_interval(poison, grant=grant, **host), {"action": "deny"})
        for grant in (None, False, [], "Both", "clarify"):
            with self.assertRaisesRegex(WireError, "grant"):
                review_interval(poison, grant=grant, **host)

    @unittest.skipUnless(shutil.which("node"), "requires Node")
    def test_node_agrees_on_answers_rejections_and_denials(self):
        good = []
        for samples, offset, _ in examples():
            packet = feed(*samples)
            host = options(packet, offset)
            good.append([packet, host, review_interval(packet, **host)])
        result = subprocess.run(
            ["node", "--input-type=module", "-e", _NODE],
            input=canonical(dict(good=good, bad=list(invalid()))).encode(),
            capture_output=True,
            cwd=Path(__file__).resolve().parents[1],
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode())


_NODE = r"""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import { reviewInterval as read } from './integrations/node/review-interval.mjs';
const { good, bad } = JSON.parse(readFileSync(0, 'utf8'));
const host = ({ case_id, ...rest }) => ({ caseId: case_id, ...rest });
for (const [feed, options, answer] of good) {
  const args = host(options);
  const original = encode([feed, args]);
  for (const value of [feed, encode(feed), new Uint8Array(Buffer.from(encode(feed) + '\n'))]) {
    assert.deepEqual(read(value, args), answer);
  }
  assert.equal(encode([feed, args]), original);
}
for (const [feed, options] of bad) assert.throws(() => read(feed, host(options)));
const fail = () => { throw new Error('unexpected read'); };
const poison = new Proxy({}, { get: fail, ownKeys: fail });
for (const grant of ['none', 'status', 'receipt', 'bad', null, {}, true, undefined]) {
  const opts = new Proxy({ grant }, { get: (obj, k) => k === 'grant' ? obj.grant : fail() });
  if (typeof grant === 'string' && grant !== 'bad') {
    assert.deepEqual(read(poison, opts), { action: 'deny' });
  } else assert.throws(() => read(poison, opts), /grant/);
}
"""
