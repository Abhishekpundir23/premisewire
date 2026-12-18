"""Offline direction reports preserve exact input order and untrusted model replies."""

import json
import unittest
from base64 import b64encode
from hashlib import sha256

from experiments.direction import explorer


def _report(size):
    rows = []
    changes = (
        ("supported", "refuted"),
        ("supported", "unknown"),
        ("refuted", "unknown"),
        (True, False),
    )
    for i in range(32):
        a, b = changes[i % 4]
        field = "status" if isinstance(a, str) else "receipt_current"
        pair = f"note-{i}"
        revision = 3 + i // 4
        for reverse, (before, after) in enumerate(((a, b), (b, a))):
            key = f"{pair}-{reverse}"
            row = dict(
                key=key,
                pair=pair,
                split="development" if i < 8 else "heldout",
                row=dict(id=pair, cause=dict(revision=revision), unused="private"),
                field=field,
                before=before,
                after=after,
                counterfactual=field == "receipt_current" and bool(reverse),
                answers={},
            )
            for arm, change in {
                "pair": [before, after],
                "named": dict(before=before, after=after),
                "reordered": dict(after=after, before=before),
                "destination": dict(after=after),
            }.items():
                data = dict(id=pair, revision=revision, field=field, change=change)
                row["answers"][arm] = dict(
                    raw=f"{size}-{arm}-{key}",
                    record=json.dumps(data, separators=(",", ":")),
                    outcome="invalid",
                    unused="private",
                )
            rows.append(row)
    return dict(model=size, study="a" * 64, details=rows, extra="private")


def _data(page):
    return json.loads(page.split('type="application/json">')[1].split("</script>", 1)[0])


class DirectionExplorer(unittest.TestCase):
    def setUp(self):
        self.small = _report("0.6B")
        self.large = _report("1.7B")

    def test_aligns_reversals_and_models_by_id_without_reserializing_inputs(self):
        self.large["details"].reverse()
        page = explorer.render(self.small, self.large)
        self.assertNotIn("private", page)
        pairs = _data(page)
        self.assertEqual(len(pairs), 32)
        self.assertEqual(sum(b["counterfactual"] for a, b in pairs), 8)
        by_key = {q["key"]: q["answers"] for q in self.small["details"]}
        for a, b in pairs:
            self.assertEqual(a["pair"], b["pair"])
            self.assertEqual([a["before"], a["after"]], [b["after"], b["before"]])
            self.assertFalse(a["counterfactual"])
            self.assertEqual(b["counterfactual"], a["field"] == "receipt_current")
            for q in (a, b):
                expected = by_key[q["key"]]
                for arm, answer in expected.items():
                    self.assertEqual(q["inputs"][arm], answer["record"])
                    for size in ("0.6B", "1.7B"):
                        result = q["models"][size][arm]
                        self.assertEqual(result["raw"], f"{size}-{arm}-{q['key']}")
                        self.assertEqual(result["outcome"], "invalid")

    def test_reply_text_stays_inert_and_preserves_outer_whitespace(self):
        raw = '\r\n</script><img src="file:" onerror="alert(1)">__STYLE_HASH__\t'
        self.large["details"][0]["answers"]["named"]["raw"] = raw
        page = explorer.render(self.small, self.large)
        self.assertEqual(_data(page)[0][0]["models"]["1.7B"]["named"]["raw"], raw)
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)
        self.assertIn("default-src 'none'", page)
        for tag in ("style", "script"):
            body = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)

    def test_rejects_incomplete_or_mixed_reports(self):
        for other in (
            self.small,
            self.large | {"study": "b" * 64},
            self.large | {"details": self.large["details"][1:]},
        ):
            with self.assertRaises(ValueError):
                explorer.render(self.small, other)
        for change in ({"key": "other"}, {"key": "note-0-1"}, {"after": "unknown"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                other = _report("1.7B")
                other["details"][0].update(change)
                explorer.render(self.small, other)
        answers = self.large["details"][0]["answers"]
        answers["named"]["record"] = answers["reordered"]["record"]
        with self.assertRaises(ValueError):
            explorer.render(self.small, self.large)

    def test_rejects_unmatched_changes_and_unmarked_mirrors(self):
        for index, change in ((1, {"before": "unknown"}), (7, {"counterfactual": False})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                reports = [_report(size) for size in ("0.6B", "1.7B")]
                for report in reports:
                    report["details"][index].update(change)
                explorer.render(*reports)
