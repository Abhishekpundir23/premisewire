"""Check packet handoff, trust settings and read-only behavior on two local histories."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.build_answer_demo import prepare
from premisewire import canonical, cli
from premisewire.github import capture_run


def capture(completed, attempt=1, names=("Build", "Unit")):
    sha = "d" * 40
    record = {
        "url": f"https://github.com/example/project/actions/runs/101/attempts/{attempt}",
        "workflowDatabaseId": 11,
        "databaseId": 101,
        "attempt": attempt,
        "headSha": sha,
        "status": "completed" if completed == len(names) else "in_progress",
        "conclusion": "success" if completed == len(names) else None,
        "jobs": [
            dict(
                name=name,
                databaseId=attempt * 10 + i,
                status="completed" if i < completed else "queued",
                conclusion="success" if i < completed else None,
            )
            for i, name in enumerate(reversed(names))
        ],
    }
    return capture_run(record, sha, list(names))


class BuildReviewCLITest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.files = []
        for i in range(3):
            path = self.root / f"Private desk {i}.json"
            path.write_bytes(canonical(capture(i)).encode() + b"\n")
            self.files.append(str(path))
        self.first, self.unit, self.last = self.files
        self.paths = ("--left", *self.files, "--right", self.first, self.last)
        self.context = self.root / "Private context.json"

    def call(self, *args, stdin=b"", fail=False):
        errors = StringIO()
        with (
            TextIOWrapper(BytesIO(stdin)) as source,
            TextIOWrapper(BytesIO(), newline="\r\n") as out,
        ):
            with patch("sys.stdin", source), redirect_stdout(out), redirect_stderr(errors):
                status = cli.main(args)
            out.flush()
            data = out.buffer.getvalue()
        self.assertEqual(status, 2 if fail else 0, errors.getvalue())
        self.assertEqual(bool(errors.getvalue()), fail)
        if fail:
            self.assertEqual(data, b"")
            self.assertNotIn("Private", errors.getvalue())
        return data

    def _answer_inputs(self, scenario="before"):
        root = self.root / scenario
        prepare(root, scenario)

        def file(stem):
            return str(root / (stem + ".json"))

        return (
            "answer-build",
            "--left",
            file("start"),
            file("unit"),
            file("final"),
            "--right",
            file("start"),
            file("final"),
            "--expect",
            file("context"),
            "--explanation",
            file("explanation"),
            "--grant",
            file("grant"),
            "--record",
            file("record"),
        )

    def test_archive_answer_is_read_only_and_can_be_verified_from_stdin(self):
        for variant, label in (
            ("before", "same"),
            ("together", "different"),
            ("after", "different"),
            ("gap", "uncertain"),
        ):
            args = self._answer_inputs(variant)
            directory = self.root / variant
            before = {p: p.read_bytes() for p in directory.iterdir()}
            packet = self.call(*args)
            checked = json.loads(packet)
            self.assertEqual(checked["updated"]["evidence"], label)
            self.assertEqual(checked["answer"], None if variant == "gap" else variant)
            self.assertEqual(packet, self.call(*args, "--verify", "-", stdin=packet))
            text = self.call(*args, "--verify", "-", "--text", stdin=packet)
            self.assertIn(b"does not authorize a release", text)
            self.assertEqual(text, self.call(*args, "--text"))
            self.assertEqual({p: p.read_bytes() for p in directory.iterdir()}, before)

    def test_archive_record_is_opened_once_after_the_grant_is_checked(self):
        args = self._answer_inputs()
        with patch.object(cli, "_read_bytes", wraps=cli._read_bytes) as read:
            self.call(*args, "--text")
            self.assertEqual(sum(c.args[0] == args[-1] for c in read.call_args_list), 1)
            read.reset_mock()
            Path(args[-3]).write_bytes(b'{"archive":"Private"}')
            self.call(*args, fail=True)
            self.assertNotIn(args[-1], [c.args[0] for c in read.call_args_list])

    def test_invalid_archive_inputs_emit_no_result_or_private_error(self):
        args = self._answer_inputs()
        packet = self.call(*args)
        for change in [b"Private", packet + b"\n", b"x" * 4097, Path(args[-5]).read_bytes()]:
            self.call(*args, "--verify", "-", "--text", stdin=change, fail=True)
        self.call(*args, "--grant", "Private", fail=True)
        self.call(*args[:-1], "-", "--verify", "-", fail=True)
        self.call(*args[:-1], "Private", fail=True)
        self.call(*args[:-1], "-", stdin=b"Private", fail=True)
        self.call(*args[:-1], "-", stdin=b"x" * 4097, fail=True)
        self.call(*args[:-1], "-", stdin=b'{"first":null,"first":false}', fail=True)

    def test_explanation_round_trip_is_local_and_read_only(self):
        context = self.call("pin-build", *self.paths, "--left-commits")
        self.context.write_bytes(context)
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        args = ("explain-build", *self.paths, "--expect", str(self.context))
        packet = self.call(*args)
        report = json.loads(packet)
        self.assertEqual(packet, canonical(report).encode())
        self.assertEqual(report["question"], dict(side="right", jobs=[2, 1], interval=[1, 2]))
        self.assertEqual(packet, self.call(*args, "--verify", "-", stdin=packet))
        text = self.call(*args, "--text")
        self.assertEqual(text, self.call(*args, "--verify", "-", "--text", stdin=packet))
        self.assertIn(b"after capture 1 through capture 2", text)
        self.assertIn(b"job 2 saved before job 1", text)
        self.assertIn(b"hypothetical", text)
        self.assertIn(b"Evidence history is uncertain", text)
        self.assertTrue(text.endswith(b"\n"))
        self.assertNotIn(b"Private", text)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir()})

    def test_explanation_refuses_a_changed_lookup_or_review_instead_of_explanation(self):
        context = self.call("pin-build", *self.paths)
        self.context.write_bytes(context)
        args = ("explain-build", *self.paths, "--expect", str(self.context))
        packet = self.call(*args)
        review = self.call("review-build", *args[1:])
        changed = json.loads(packet)
        changed["question"]["jobs"].reverse()
        for data in (packet + b"\n", review, canonical(changed).encode(), b"x" * ((1 << 20) + 1)):
            for extra in ([], ["--text"]):
                self.call(*args, "--verify", "-", *extra, stdin=data, fail=True)
        for extra in (
            ["--left-commits"],
            ["--text", "--text"],
            ["--ver", "-"],
            ["--expect", str(self.context)],
            ["--verify", "Private-invalid-file"],
        ):
            self.call(*args, *extra, fail=True)
        self.call("explain-build", *self.paths, "--expect", "-", "--verify", "-", fail=True)

    def test_verify_files_and_pipes_and_render_only_after_a_byte_match(self):
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        context = self.call("pin-build", *self.paths, "--left-commits")
        self.assertEqual(context, canonical(json.loads(context)).encode())
        self.context.write_bytes(context)
        args = ("review-build", *self.paths)
        expect = ("--expect", str(self.context))
        packet = self.call(*args, "--expect", "-", stdin=context)
        report = json.loads(packet)
        self.assertEqual(packet, canonical(report).encode())
        self.assertEqual(report["left"]["mode"], "commits")
        self.assertEqual(report["right"]["mode"], "snapshots")
        self.assertEqual(
            report["exact"],
            dict(verdict="same", evidence="uncertain", left=1, right=3, shared=1),
        )
        self.assertEqual(report["analysis"]["verdict"]["result"], "same")
        self.assertEqual(report["analysis"]["evidence"]["result"], "uncertain")
        self.assertEqual(self.call(*args, *expect, "--verify", "-", stdin=packet), packet)

        file = self.root / "Private packet.json"
        file.write_bytes(packet)
        text = self.call(*args, *expect, "--text")
        self.assertEqual(text, self.call(*args, *expect, "--verify", str(file), "--text"))
        self.assertIn(b"Build review", text)
        self.assertIn(b"Verdict history", text)
        self.assertIn(b"Evidence history", text)
        self.assertTrue(text.endswith(b"\n"))
        self.assertNotIn(b"\r", text)
        before.update({self.context: context, file: packet})
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir()})

    def test_text_uses_the_attempt_rule_even_when_the_search_was_capped(self):
        names = [f"job-{i}" for i in range(5)]
        for path, completed in ((self.first, 0), (self.last, 5)):
            Path(path).write_bytes(canonical(capture(completed, names=names)).encode())
        pair = ("--left", self.first, self.last, "--right", self.first, self.last)
        self.context.write_bytes(self.call("pin-build", *pair))
        args = ("review-build", *pair, "--expect", str(self.context))
        data = self.call(*args)
        report = json.loads(data)
        self.assertEqual(report["analysis"]["verdict"]["result"], "uncertain")
        self.assertEqual(report["exact"]["verdict"], "same")
        self.assertEqual(report["exact"]["shared"], 541)
        text = self.call(*args, "--verify", "-", "--text", stdin=data)
        self.assertIn(b"Verdict history is the same", text)
        self.assertIn(b"541", text)
        report["exact"]["verdict"] = "uncertain"
        self.call(*args, "--verify", "-", "--text", stdin=canonical(report).encode(), fail=True)

    def test_changed_observation_or_mode_invalidates_saved_handoff(self):
        left_pipe = ("--left", self.first, "-", self.last, "--right", self.first, self.last)
        context = self.call("pin-build", *left_pipe, stdin=Path(self.unit).read_bytes())
        self.assertEqual(json.loads(context)["left"]["mode"], "snapshots")
        self.context.write_bytes(context)
        expected = ("--expect", str(self.context))
        packet = self.call("review-build", *self.paths, *expected)
        args = ("review-build", *left_pipe, *expected)
        for raw in (Path(self.first).read_bytes(), canonical(capture(1, 2)).encode(), b"null"):
            self.call(*args, stdin=raw, fail=True)
        # Adjacent repeated polls change the host context even when no new job has completed.
        self.call("review-build", "--left", self.first, *self.paths[1:], *expected, fail=True)
        self.context.write_bytes(self.call("pin-build", *self.paths, "--right-commits"))
        changed = self.call("review-build", *self.paths, *expected)
        self.assertEqual(json.loads(changed)["analysis"]["evidence"]["result"], "different")
        self.call("review-build", *self.paths, *expected, "--verify", "-", stdin=packet, fail=True)

    def test_invalid_inputs_and_tampered_bytes_never_generate_a_report(self):
        context = self.call("pin-build", *self.paths)
        self.context.write_bytes(context)
        args = ("review-build", *self.paths, "--expect", str(self.context))
        packet = self.call(*args)
        forged = json.loads(packet)
        forged["analysis"]["verdict"]["result"] = "different"
        for bad in (b"", packet + b"\n", canonical(forged).encode(), b"x" * (2**20 + 1)):
            self.call(*args, "--verify", "-", "--text", stdin=bad, fail=True)
        for data in (b'{"Private":1,"Private":2}', b'{"Private":1}', b"\xff", b"x" * (2**20 + 1)):
            self.call("review-build", *self.paths, "--expect", "-", stdin=data, fail=True)
        self.call("review-build", *self.paths, "--expect", "Private missing", fail=True)
        self.call("pin-build", *self.paths, "Private missing", fail=True)
        self.call("pin-build", *self.paths, "-", stdin=b"Private bad JSON", fail=True)

    def test_history_length_and_stdin_limits_are_checked_before_opening_any_input(self):
        with patch.object(cli, "_read_bytes", side_effect=AssertionError("unexpected read")):
            self.call("pin-build", "--left", "a", "--right", "a", "b", fail=True)
            self.call("pin-build", *self.paths, *([self.last] * 255), fail=True)
            self.call("pin-build", *self.paths, "-", "-", fail=True)
            self.call("review-build", *self.paths, "--expect", "-", "--verify", "-", fail=True)
            self.call("review-build", *self.paths, "-", "--expect", "-", fail=True)

    def test_raw_capture_budget_is_per_desk_and_cumulative(self):
        # Whitespace consumes the file budget even when decoded captures are small.
        a, b = Path(self.first).read_bytes(), Path(self.last).read_bytes()
        total = 2**23
        run = ("pin-build", "--left", self.first, self.last, "--right", self.first, "-")
        data = b.ljust(total - len(a))
        valid = self.call(*run, stdin=data)
        self.assertEqual(valid, self.call(*run[:-1], self.last))
        self.call(*run, stdin=data + b" ", fail=True)

    def test_reject_duplicate_abbreviated_and_misplaced_arguments(self):
        for extra in (
            ("--left-commits", "--left-commits"),
            ("--left", *self.files),
            ("--rig", self.first, self.last),
            ("--left-commits=Private",),
        ):
            self.call("pin-build", *self.paths, *extra, fail=True)
        base = ("review-build", *self.paths)
        self.call(*base, fail=True)
        for extra in (
            ("--verify", "x", "--verify", "y"),
            ("--text", "--text"),
            ("--expect", "y"),
            ("--left-commits",),
            ("--ver", "Private packet"),
        ):
            self.call(*base, "--expect", "x", *extra, fail=True)
