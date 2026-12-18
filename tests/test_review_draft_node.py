"""Only JSON whitespace may vary in an opt-in model draft on either runtime."""

import json
import shutil
import subprocess
import unittest
from base64 import b64encode
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.review_draft import resolve_model_refs
from premisewire.review_refs import review_refs

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_JS = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolveModelRefs } from './integrations/node/review-draft.mjs';
import { resolveReviewRefs } from './integrations/node/review-refs.mjs';

const {host, slots, entries} = JSON.parse(readFileSync(0, 'utf8'));
for (const {text, bytes, expected, strict} of entries) {
  const draft = bytes === undefined ? text : new Uint8Array(Buffer.from(bytes, 'base64'));
  if (expected === null) {
    assert.throws(() => resolveModelRefs(draft, slots, host));
  } else {
    assert.deepEqual(resolveModelRefs(draft, slots, host), expected);
  }
  if (strict) assert.deepEqual(resolveReviewRefs(draft, slots, host), expected);
  else assert.throws(() => resolveReviewRefs(draft, slots, host));
}
"""


def _supported():
    return (
        _NODE
        and not subprocess.run(
            [_NODE, "--input-type=module", "-e", "import 'node:sqlite'"],
            capture_output=True,
            timeout=10,
        ).returncode
    )


@unittest.skipUnless(_supported(), "requires node:sqlite")
class ReviewDraftNode(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.host, self.notes = _write_case(root, "mira")
        self.slots = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]
        self.refs = review_refs(self.slots, **self.host)
        self.draft = canonical(self.refs)
        self.pretty = json.dumps(self.refs, indent=2)
        self.values = [
            dict(id="brief", field="status", revision=3, after="supported", now="unverified"),
            dict(id="audit", field="receipt_current", revision=2, after=False, now="unverified"),
        ]

    def compare(self, drafts, expected):
        entries = []
        for draft in drafts:
            if expected is None:
                with self.assertRaises(WireError):
                    resolve_model_refs(draft, self.slots, **self.host)
            else:
                self.assertEqual(resolve_model_refs(draft, self.slots, **self.host), expected)
            wire = (
                dict(bytes=b64encode(draft).decode("ascii"))
                if isinstance(draft, bytes)
                else dict(text=draft)
            )
            strict = expected is not None and draft in (
                self.draft,
                self.draft + "\n",
                self.draft.encode(),
                self.draft.encode() + b"\n",
            )
            entries.append(dict(**wire, expected=expected, strict=strict))
        host = {"caseId" if k == "case_id" else k: str(v) for k, v in self.host.items()}
        result = subprocess.run(
            [_NODE, "--no-warnings", "--input-type=module", "-e", _JS],
            cwd=_ROOT,
            text=True,
            input=json.dumps(dict(host=host, slots=self.slots, entries=entries)),
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(result.stderr or result.stdout)

    def test_formatting_does_not_relax_the_canonical_wire(self):
        self.compare(
            [
                self.draft,
                self.draft + "\n",
                self.draft.encode(),
                self.pretty,
                b"\t\r\n" + self.pretty.encode() + b" \t",
                self.draft.replace(",", "\t \r,\n "),
                self.draft.ljust(32768).encode(),
            ],
            self.values,
        )

    def test_no_repairs_or_reordering(self):
        self.compare(
            [
                self.pretty.replace("r1.", "r 1."),
                self.pretty.replace("r1.", r"\u00721."),
                self.pretty.replace("r1.", "r2."),
                self.pretty.replace(",", ",\u00a0"),
                self.pretty.replace(",", ",\v"),
                "\ufeff" + self.pretty,
                b"\xef\xbb\xbf" + self.pretty.encode(),
                self.pretty.encode().replace(b"r1.", b"\xf21."),
                "```json\n" + self.pretty + "\n```",
                canonical(self.refs[::-1]),
                canonical([self.refs[0]] * 513),
                self.draft.ljust(32769),
                "[]",
                self.refs,
            ],
            None,
        )

    def test_model_formatting_cannot_restore_a_stale_queue(self):
        _change("confirm", self.host, self.notes)
        self.compare([self.pretty, self.pretty.encode()], None)
