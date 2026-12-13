"""An archived acceptance must survive reassessment without standing in for a fresh read."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import (
    ReplyInbox,
    WireError,
    assess_acceptance,
    canonical,
    capture_network,
    issue_reply,
    trace_network,
)

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_A, _B, _C = (_DIR / f"{name}.pwn" for name in ("before", "after", "latest"))
_BEFORE, _REVIEWED, _LATEST = (p.read_text(encoding="utf-8") for p in (_A, _B, _C))
_REQUEST = "qa-29"
_ROUTE = dict(authority="builds", destination="desk", request=_REQUEST)


def _accept(node="qa", accepted=_REVIEWED):
    with TemporaryDirectory() as tmp:
        box = ReplyInbox(Path(tmp) / "authority.db")
        box.publish(_BEFORE, expected_revision=0)
        box.publish(_REVIEWED, expected_revision=1)
        review = dict(before=_BEFORE, reviewed=_REVIEWED, node=node, request=_REQUEST)
        box.register(**review, authority="builds", archive="desk")
        head = box.publish(accepted, expected_revision=2)
        record = box.deliver(issue_reply(**review), request=_REQUEST)["acceptance"]
        trusted = dict(
            **review,
            authority="builds",
            destination="desk",
            accepted=accepted,
            revision=head["revision"],
        )
        return record, trusted


class TemporalTest(unittest.TestCase):
    def setUp(self):
        self.record, self.trusted = _accept()
        self.pin = capture_network(_LATEST)["fingerprint"]

    def assess(self, latest=_LATEST, revision=3, **kwargs):
        return assess_acceptance(
            self.record, **self.trusted, latest=latest, latest_revision=revision, **kwargs
        )

    def test_supported_with_a_new_citation_requires_refresh(self):
        report = self.assess(expected_latest=self.pin)
        self.assertEqual(
            report,
            dict(
                format="premisewire/assessment/1",
                node="qa",
                **_ROUTE,
                at_acceptance=dict(
                    revision=2,
                    snapshot=capture_network(_REVIEWED)["fingerprint"],
                    status="supported",
                    decision="rely",
                ),
                now=dict(
                    revision=3,
                    snapshot=self.pin,
                    status="supported",
                    decision="refresh",
                    same_evidence=False,
                    availability="available",
                    missing=[],
                ),
            ),
        )
        self.assertNotIn("Run 29", canonical(report))

    def test_a_negative_decision_remains_historical_when_support_returns(self):
        record, trusted = _accept("release")
        report = assess_acceptance(record, **trusted, latest=_LATEST, latest_revision=3)
        self.assertEqual(report["at_acceptance"]["decision"], "reject")
        self.assertEqual(report["at_acceptance"]["status"], "refuted")
        self.assertEqual(report["now"]["decision"], "refresh")
        self.assertEqual(report["now"]["status"], "supported")

    def test_only_missing_dependencies_block_reliance(self):
        for missing in ([], ["docs", "release"]):
            current = self.assess(_REVIEWED, latest_unavailable=missing)["now"]
            self.assertTrue(current["same_evidence"])
            self.assertEqual(current["decision"], "rely")
            self.assertEqual(current["missing"], [])
        missing = ["qa", "docs", "build"]
        pin = capture_network(_LATEST, unavailable=missing)["fingerprint"]
        blocked = self.assess(latest_unavailable=missing, expected_latest=pin)["now"]
        self.assertEqual(
            blocked,
            dict(
                revision=3,
                snapshot=pin,
                same_evidence=None,
                status=None,
                decision="wait",
                availability="missing_inputs",
                missing=["build", "qa"],
            ),
        )

    def test_unreachable_authority_still_requires_a_verified_archive(self):
        report = self.assess(None, None)
        self.assertEqual(report["at_acceptance"]["decision"], "rely")
        self.assertEqual(
            report["now"],
            dict(
                revision=None,
                snapshot=None,
                same_evidence=None,
                status=None,
                decision="wait",
                availability="authority_unreachable",
                missing=[],
            ),
        )
        for wire in (
            self.record | {"id": "0" * 64},
            self.record | {"reply": self.record["reply"] | {"action": "keep"}},
            canonical(self.record) + "\n\n",
        ):
            with self.assertRaises(WireError):
                assess_acceptance(wire, **self.trusted, latest=None, latest_revision=None)
        for extras in (
            dict(expected_latest=self.pin),
            dict(latest_unavailable=["build"]),
            dict(latest_unavailable=""),
            dict(latest_unavailable=None),
        ):
            with self.assertRaises(WireError):
                self.assess(None, None, **extras)
        with self.assertRaises(WireError):
            self.assess(None, 3)

    def test_pin_revision_and_availability_must_describe_one_publication(self):
        self.assertEqual(self.assess(_REVIEWED, 2)["now"]["decision"], "rely")
        self.assertEqual(self.assess(_REVIEWED, 2**53 - 1)["now"]["decision"], "rely")
        for revision in (None, False, True, 0, 1, 2, 3.0, "3", 2**53):
            with self.subTest(revision=revision), self.assertRaises(WireError):
                self.assess(_LATEST, revision)
        with self.assertRaises(WireError):
            self.assess(_REVIEWED, 2, latest_unavailable=["docs"])
        for invalid in ("", self.record["snapshot"], False):
            with self.assertRaises(WireError):
                self.assess(expected_latest=invalid)
        for invalid in (["unknown"], ["qa", "qa"], "qa"):
            with self.assertRaises(WireError):
                self.assess(latest_unavailable=invalid)

    def test_latest_must_extend_acceptance_even_outside_the_target_scope(self):
        record, trusted = _accept("support", _LATEST)
        fork = _LATEST.replace("Test fixture repaired", "A different correction")
        self.assertNotEqual(_LATEST, fork)
        for latest in (_REVIEWED, fork):
            # Both extend the review. Neither preserves all accepted writer prefixes.
            trace_network(_REVIEWED, latest)
            with self.assertRaises(WireError):
                assess_acceptance(record, **trusted, latest=latest, latest_revision=4)

    def command(self, *args, expected=None):
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "premisewire",
                "archive",
                "assess",
                "-",
                "--before",
                _A,
                "--reviewed",
                _B,
                "--accepted",
                _B,
                "--revision",
                "2",
                "--node",
                "qa",
                "--request",
                _REQUEST,
                "--authority",
                "builds",
                "--destination",
                "desk",
                *args,
            ],
            input=canonical(self.record).encode() + b"\n",
            capture_output=True,
            timeout=10,
        )
        if expected is None:
            self.assertEqual(run.returncode, 2)
            self.assertEqual(run.stdout, b"")
            self.assertTrue(run.stderr)
            self.assertNotIn(b"Traceback", run.stderr)
        else:
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stdout, canonical(expected).encode() + b"\n")
            self.assertFalse(run.stderr)

    def test_cli_reports_verified_answers_and_rejects_partial_reads(self):
        live = ["--latest", _C, "--latest-revision", "3"]
        self.command(*live, "--expect-latest", self.pin, expected=self.assess())
        self.command(
            *live,
            "--latest-unavailable",
            "build",
            expected=self.assess(latest_unavailable=["build"]),
        )
        self.command("--unreachable", expected=self.assess(None, None))
        for args in (
            (),
            ("--latest", _C),
            ("--latest", "-", "--latest-revision", "3"),
            ("--unreachable", "--latest-revision", "3"),
            (*live, "--unreachable"),
            (*live, "--expect-latest", self.record["snapshot"]),
        ):
            with self.subTest(args=args):
                self.command(*args)
