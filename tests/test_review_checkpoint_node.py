"""A Node receiver gets the saved array and a separately supplied host pin."""

import json
import os
import shutil
import subprocess
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.review_checkpoint import resume_review_refs, save_review_draft
from premisewire.review_refs import review_refs, review_values

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_SLOTS = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]
_CHECK = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resumeReviewRefs } from './integrations/node/review-checkpoint.mjs';

const rows = JSON.parse(readFileSync(0, 'utf8'));
for (const {path, digest, slots, host, expected} of rows) {
  const read = () => resumeReviewRefs(path, digest, slots, host);
  if (expected === null) {
    assert.throws(read, {message:'Review unavailable. Ask the host to refresh the review.'});
  } else {
    assert.deepEqual(read(), expected);
  }
}
"""

_REPLACE = """
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { syncBuiltinESMExports } from 'node:module';
import { resumeReviewRefs } from './integrations/node/review-checkpoint.mjs';
import { resolveReviewRefs } from './integrations/node/review-refs.mjs';

const [{host, path, digest, slots}, {host:other, expected}] = JSON.parse(fs.readFileSync(0, 'utf8'));
const target = fs.statSync(path);
const original = fs.readSync;
let replaced = false;
fs.readSync = function(fd, ...args) {
  if (!replaced && fs.fstatSync(fd).ino === target.ino) {
    replaced = true;
    for (const key of ['database', 'feed', 'pending', 'packets']) {
      fs.copyFileSync(other[key], host[key]);
    }
  }
  return original(fd, ...args);
};
syncBuiltinESMExports();
const read = () => resumeReviewRefs(path, digest, slots, host);
assert.throws(read, {message:'Review unavailable. Ask the host to refresh the review.'});
assert.ok(replaced);
assert.deepEqual(read(), expected);
assert.throws(() => resolveReviewRefs(() => fs.readFileSync(path), slots, host));
"""


def _supported():
    return (
        os.name == "posix"
        and _NODE
        and not subprocess.run(
            [_NODE, "--input-type=module", "-e", "import 'node:sqlite'"],
            capture_output=True,
            timeout=10,
        ).returncode
    )


@unittest.skipUnless(_supported(), "requires POSIX and node:sqlite")
class ReviewCheckpointNode(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())) / "desk #1 ? %"
        self.host, self.notes = _write_case(self.root, "mira")
        self.refs = review_refs(_SLOTS, **self.host)
        self.path = self.root / "paused"
        self.digest = save_review_draft(
            self.path, json.dumps(self.refs, indent=2), self.refs, model_json=True
        )
        self.rows = []

    def compare(self, path, digest, *, slots=_SLOTS, host=None, expected=None):
        host = self.host if host is None else host
        if expected is None:
            with self.assertRaises(WireError):
                resume_review_refs(path, digest, slots, **host)
        else:
            self.assertEqual(resume_review_refs(path, digest, slots, **host), expected)
        options = {"caseId" if k == "case_id" else k: str(v) for k, v in host.items()}
        self.rows.append(
            dict(path=str(path), digest=digest, slots=slots, host=options, expected=expected)
        )

    def check_node(self, program=_CHECK):
        proc = subprocess.run(
            [_NODE, "--no-warnings", "--input-type=module", "-e", program],
            cwd=_ROOT,
            input=canonical(self.rows),
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(proc.stdout or proc.stderr)

    def test_python_save_node_read_and_reject_changes(self):
        wire = canonical(self.refs).encode()
        self.assertEqual(self.digest, sha256(wire).hexdigest())
        self.assertEqual(self.path.read_bytes(), wire)
        before = self.host["database"].read_bytes()
        values = review_values(_SLOTS, **self.host)
        self.compare(self.path, self.digest, expected=values)
        self.compare(self.path, self.digest, slots=_SLOTS[::-1])
        other, _ = _write_case(self.root / "replacement", "mira")
        self.assertEqual(values, review_values(_SLOTS, **other))
        self.compare(self.path, self.digest, host=other)
        for pin in (None, [self.digest], "A" * 64, self.digest + "\n", "0" * 64):
            self.compare(self.path, pin)
        for i, body in enumerate((b"", wire + b"\n", b" " + wire, wire[:-1], b"x" * 32769)):
            changed = self.root / str(i)
            changed.write_bytes(body)
            self.compare(changed, sha256(body).hexdigest())
        self.check_node()
        self.assertEqual(self.path.read_bytes(), wire)
        self.assertEqual(self.host["database"].read_bytes(), before)

    def test_only_regular_files_without_a_final_symlink(self):
        link = self.root / "link"
        link.symlink_to(self.path)
        pipe = self.root / "pipe"
        os.mkfifo(pipe)
        for path in ("-", "", "x\0y", self.root, self.root / "missing", link, pipe):
            self.compare(path, self.digest)
        self.check_node()

    def test_confirming_another_ticket_invalidates_the_saved_report(self):
        path = self.root / "one"
        digest = save_review_draft(path, canonical(self.refs[:1]), self.refs)
        _change("confirm", self.host, self.notes)
        self.compare(path, digest, slots=_SLOTS[:1])
        self.check_node()

    def test_waiting_for_storage_cannot_redirect_the_pinned_host(self):
        other, _ = _write_case(self.root / "replacement", "mira")
        refs = review_refs(_SLOTS, **other)
        path = self.root / "foreign"
        digest = save_review_draft(path, canonical(refs), refs)
        self.compare(path, digest)
        self.compare(path, digest, host=other, expected=review_values(_SLOTS, **other))
        self.check_node(_REPLACE)
