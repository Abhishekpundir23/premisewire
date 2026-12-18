"""The offline explorer joins two scored reports and renders generated text as inert data."""

import json
import unittest
from base64 import b64encode
from hashlib import sha256

from experiments.retelling import explorer


def _report(size):
    rows = []
    for i in range(64):
        key = f"n{i}"
        held = i % 4 == 3
        case = dict(
            key=key,
            run=f"run-{i // 4 + 1:02}",
            split="heldout" if i >= 16 else "development",
            select="status",
            text="The comparison was withheld." if held else "An earlier issue remains open.",
            claim=dict(event="withheld" if held else "open", revision=None, now="unverified"),
            answers={},
            ticket="private",
        )
        if held:
            case["timeline"] = dict(id=key, allowed=False, previously_allowed=False)
            case["tool"] = dict(id=key, attention="new", cause=dict(kind="withheld"))
        else:
            sample = dict(revision=3, status="supported")
            case["timeline"] = dict(id=key, observations=[sample], prior_issue=True)
            case["tool"] = dict(id=key, attention="open", cause=None)
        for arm in ("timeline", "mcp"):
            case["answers"][arm] = dict(
                raw=f"{size}-{arm}-{key}",
                flags=["invalid"],
                unused="private",
            )
        rows.append(case)
    return dict(model=size, study="a" * 64, details=rows, extra="private")


def _data(page):
    return json.loads(page.split('type="application/json">')[1].split("</script>", 1)[0])


class RetellingExplorer(unittest.TestCase):
    def setUp(self):
        self.small = _report("0.6B")
        self.large = _report("1.7B")

    def test_reordered_answers_stay_with_their_note_and_model(self):
        self.large["details"].reverse()
        data = _data(explorer.render(self.small, self.large))
        self.assertEqual(len(data), 64)
        self.assertEqual(sum(q["split"] == "heldout" for q in data), 48)
        for q in data:
            for model in ("0.6B", "1.7B"):
                for arm in ("timeline", "mcp"):
                    result = q["models"][model][arm]
                    self.assertEqual(result["raw"], f"{model}-{arm}-{q['key']}")
                    self.assertEqual(result["flags"], ["invalid"])

    def test_only_the_projected_evidence_and_answers_are_embedded(self):
        page = explorer.render(self.small, self.large)
        self.assertNotIn("private", page)
        self.assertNotIn("a" * 64, page)
        held = [q for q in _data(page) if q["claim"]["event"] == "withheld"]
        self.assertEqual(len(held), 16)
        for q in held:
            self.assertNotIn("observations", q["timeline"])
            self.assertEqual(q["tool"]["cause"], {"kind": "withheld"})

    def test_model_text_is_inert_under_the_offline_content_policy(self):
        raw = '</script><img src="file:" onerror="alert(1)">__SCRIPT_HASH__'
        self.large["details"][17]["answers"]["mcp"]["raw"] = raw
        page = explorer.render(self.small, self.large)
        self.assertEqual(_data(page)[17]["models"]["1.7B"]["mcp"]["raw"], raw)
        self.assertNotIn(raw, page)
        self.assertNotIn("innerHTML", page)
        self.assertIn("default-src 'none'", page)
        for tag in ("style", "script"):
            body = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)

    def test_refuse_unpaired_or_inconsistent_records(self):
        with self.assertRaises(ValueError):
            explorer.render(self.small, self.small)
        with self.assertRaises(ValueError):
            explorer.render(self.small, self.large | {"study": "b" * 64})
        with self.assertRaises(ValueError):
            explorer.render(self.small, self.large | {"details": self.large["details"][1:]})
        for change in ({"key": "other"}, {"key": "n1"}, {"text": "changed"}, {"tool": None}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                other = _report("1.7B")
                other["details"][0].update(change)
                explorer.render(self.small, other)
