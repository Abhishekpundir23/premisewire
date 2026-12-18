"""The saved bytes are a constrained proposal. Only the receiver can release answers."""

import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical, review_checkpoint
from premisewire.review_checkpoint import resume_review_refs, save_review_draft
from premisewire.review_refs import review_refs, review_values


@unittest.skipUnless(os.name == "posix", "local POSIX checkpoints")
class SavedDraft(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "checkpoint"
        self.host, self.notes = _write_case(self.root / "host", "mira")
        self.slots = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]
        self.offer = review_refs(self.slots, **self.host)
        self.wire = canonical(self.offer).encode()
        self.digest = sha256(self.wire).hexdigest()

    def save(self, draft):
        return save_review_draft(self.path, draft, self.offer)

    def resume(self, digest):
        return resume_review_refs(self.path, digest, self.slots, **self.host)

    def test_idempotent_private_canonical_subset_in_chosen_order(self):
        raw = self.wire + b"\n"
        self.assertEqual(self.save(raw), self.digest)
        inode = self.path.stat().st_ino
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        self.assertEqual(self.save(raw.decode()), self.digest)
        pretty = json.dumps(self.offer, indent=2)
        self.assertEqual(
            save_review_draft(self.path, pretty, self.offer[::-1], model_json=True), self.digest
        )
        self.assertEqual(self.path.stat().st_ino, inode)
        self.assertEqual(self.path.read_bytes(), self.wire)
        self.assertEqual(self.resume(self.digest), review_values(self.slots, **self.host))
        self.assertIs(self.resume(self.digest)[1]["after"], False)
        subset = self.root / "second"
        digest = save_review_draft(subset, canonical(self.offer[1:]), self.offer)
        with self.assertRaises(WireError):
            resume_review_refs(subset, digest, self.slots, **self.host)
        self.assertEqual(
            resume_review_refs(subset, digest, self.slots[1:], **self.host),
            review_values(self.slots[1:], **self.host),
        )

    def test_only_unique_menu_tokens_can_reach_disk(self):
        foreign = "r1." + "A" * 43
        with patch.object(review_checkpoint, "_publish") as publish:
            for invalid in (
                [],
                self.offer,
                canonical(self.offer + [foreign]),
                canonical([self.offer[0]] * 2),
                canonical(review_values(self.slots, **self.host)),
                self.wire + b"\r\n",
                self.wire.replace(b"r1.", rb"\u00721."),
                self.wire.ljust(32769),
                b"[]",
                b" \xff",
            ):
                with self.subTest(invalid=str(invalid)[:10]), self.assertRaises(WireError):
                    self.save(invalid)
            for offer in (self.offer[0], [], [None], self.offer * 2, self.offer + ["invalid"]):
                with self.assertRaises(WireError):
                    save_review_draft(self.path, self.wire, offer)
            for invalid in (self.wire + b" trailing", canonical([foreign]), self.wire.ljust(32769)):
                with self.assertRaises(WireError):
                    save_review_draft(self.path, invalid, self.offer, model_json=True)
            with self.assertRaises(WireError):
                save_review_draft(self.path, self.wire, self.offer, model_json=1)
            publish.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_reversing_a_valid_menu_never_changes_the_receiving_order(self):
        digest = self.save(canonical(self.offer[::-1]))
        with self.assertRaises(WireError):
            self.resume(digest)
        self.assertEqual(
            resume_review_refs(self.path, digest, self.slots[::-1], **self.host),
            review_values(self.slots[::-1], **self.host),
        )

    def test_verify_independent_digest_and_wire_even_when_answers_match(self):
        self.save(self.wire)
        for bad in (None, self.digest.encode(), self.digest.upper(), self.digest + "\n", "0" * 64):
            with self.assertRaises(WireError):
                self.resume(bad)
        for changed in (b"", self.wire[:-1], self.wire + b"\n", self.wire.ljust(32769), b"\xff"):
            self.path.write_bytes(changed)
            for digest in (self.digest, sha256(changed).hexdigest()):
                with self.assertRaises(WireError):
                    self.resume(digest)

    def test_regular_local_files_only_and_no_write_on_conflict(self):
        self.save(self.wire)
        alias = self.root / "link"
        alias.symlink_to(self.path)
        pipe = self.root / "fifo"
        os.mkfifo(pipe)
        for candidate in (
            alias,
            pipe,
            self.root,
            "",
            "-",
            "x\0y",
            None,
            self.root / "absent" / "x",
        ):
            with self.assertRaises(WireError):
                save_review_draft(candidate, self.wire, self.offer)
            with self.assertRaises(WireError):
                resume_review_refs(candidate, self.digest, self.slots, **self.host)
        self.assertTrue(alias.is_symlink())
        self.assertEqual(self.path.read_bytes(), self.wire)

    def test_retry_after_failed_file_or_directory_sync(self):
        with (
            patch.object(os, "fsync", side_effect=OSError("private path")),
            self.assertRaisesRegex(WireError, "^Review checkpoint unavailable"),
        ):
            self.save(self.wire)
        self.assertEqual(list(self.root.glob(".pw-draft-*")), [])
        self.assertFalse(self.path.exists())
        with patch.object(os, "fsync", side_effect=[None, OSError()]), self.assertRaises(WireError):
            self.save(self.wire)
        self.assertEqual(self.path.read_bytes(), self.wire)
        self.assertEqual(self.save(self.wire), self.digest)

    def test_concurrent_writers_agree_or_leave_winner_untouched(self):
        barrier = Barrier(6)
        other = canonical(self.offer[::-1]).encode()

        def save(wire):
            barrier.wait(timeout=10)
            try:
                return self.save(wire)
            except WireError:
                return None

        wires = [self.wire, other] * 3
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(save, wires))
        winner = self.path.read_bytes()
        self.assertIn(winner, wires)
        self.assertEqual(results, [sha256(w).hexdigest() if w == winner else None for w in wires])
        self.assertFalse(list(self.root.glob(".pw-draft-*")))

    def test_replacement_and_changed_permissions_block_a_saved_draft(self):
        digest = self.save(self.wire)
        new, _ = _write_case(self.root / "new", "mira")
        self.assertEqual(review_values(self.slots, **new), self.resume(digest))
        with self.assertRaises(WireError):
            resume_review_refs(self.path, digest, self.slots, **new)
        _change("revoke", self.host, self.notes)
        with self.assertRaises(WireError):
            self.resume(digest)
        self.assertEqual(self.path.read_bytes(), self.wire)

    def test_waiting_for_storage_cannot_redirect_the_pinned_host(self):
        other, _ = _write_case(self.root / "other", "mira")
        foreign = review_refs(self.slots, **other)
        digest = save_review_draft(self.path, canonical(foreign), foreign)
        read = review_checkpoint._read

        def replace(path):
            for key in ("database", "feed", "pending", "packets"):
                self.host[key].write_bytes(other[key].read_bytes())
            return read(path)

        with (
            patch.object(review_checkpoint, "_read", side_effect=replace),
            self.assertRaises(WireError),
        ):
            self.resume(digest)
        self.assertEqual(self.resume(digest), review_values(self.slots, **other))

    def test_cli_new_process_each_time(self):
        def run(args, *, data=b"", code=0):
            proc = subprocess.run(
                [sys.executable, "-m", "premisewire", "observer", *args],
                capture_output=True,
                input=data,
                timeout=20,
            )
            self.assertEqual(proc.returncode, code, proc.stderr)
            if code:
                self.assertFalse(proc.stdout)
                self.assertNotIn(b"Traceback", proc.stderr)
            else:
                self.assertFalse(proc.stderr)
            return proc.stdout

        menu = self.root / "offered"
        menu.write_bytes(self.wire)
        slots = self.root / "slots"
        slots.write_text(canonical(self.slots))
        save = ["save-draft", "--draft", "-", "--offered", menu, "--checkpoint", self.path]
        pretty = json.dumps(self.offer, indent=2).encode()
        run(save, data=pretty, code=2)
        self.assertFalse(self.path.exists())
        self.assertEqual(run([*save, "--model-json"], data=pretty), self.digest.encode() + b"\n")
        resume = [
            "resume-refs",
            self.host["feed"],
            "--slots",
            slots,
            "--checkpoint",
            self.path,
            "--digest",
            self.digest,
        ]
        for key in ("case_id", "expected", "reviewer", "database", "pending", "packets"):
            resume.extend(["--case" if key == "case_id" else "--" + key, self.host[key]])
        self.assertEqual(json.loads(run(resume)), review_values(self.slots, **self.host))
        _change("confirm", self.host, self.notes)
        run(resume, code=2)

    def test_abrupt_writer_exit_either_side_of_publication(self):
        program = """
import json, os, sys
from premisewire.review_checkpoint import save_review_draft
original = os.link
def terminate(source, path):
    if sys.argv[2] == "after":
        original(source, path)
    os._exit(73)
os.link = terminate
wire = sys.stdin.buffer.read()
save_review_draft(sys.argv[1], wire, json.loads(wire))
"""
        for stage in ("before", "after"):
            folder = self.root / stage
            folder.mkdir()
            self.path = folder / "report"
            result = subprocess.run(
                [sys.executable, "-c", program, self.path, stage],
                input=self.wire,
                capture_output=True,
                timeout=15,
            )
            self.assertEqual(result.returncode, 73, result.stderr)
            (orphan,) = folder.glob(".pw-draft-*")
            self.assertEqual(orphan.read_bytes(), self.wire)
            self.assertFalse(orphan.stat().st_mode & 0o077)
            if stage == "before":
                self.assertFalse(self.path.exists())
                with self.assertRaises(WireError):
                    self.resume(self.digest)
            else:
                self.assertTrue(self.path.samefile(orphan))
                self.assertEqual(self.path.read_bytes(), self.wire)
            self.assertEqual(self.save(self.wire), self.digest)
            self.assertEqual(self.resume(self.digest), review_values(self.slots, **self.host))
