"""Exercise the offline explorer with synthetic predictions on the scheduled tasks."""

import json
import unittest
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from experiments.routing import explorer, study


def _archive(size):
    predictions = []
    for task in study.schedule():
        choice = {"jobs": "retain", "fields": "both", "guidance": task.question.gold}[task.arm]
        if size == "0.6B":
            choice = "invalid"
        logits = [int(option == choice) for option in task.options]
        predictions.append([task.key, logits, 80, 51000, -1])
    return dict(
        model=study.MODELS[size],
        packages=study.PACKAGES,
        study=study.fingerprint(),
        predictions=predictions,
    )


def _data(page):
    raw = page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
    return json.loads(raw)


class RoutingExplorer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archives = {size: _archive(size) for size in ("1.7B", "0.6B")}
        files = {f"results-{size}.json": obj for size, obj in cls.archives.items()}
        with patch.object(explorer, "load", side_effect=lambda path: files[Path(path).name]):
            cls.page = explorer.render()
        cls.data = _data(cls.page)

    def test_scored_models_and_choices_are_bound_to_the_correct_question(self):
        self.assertEqual(len(self.data["cases"]), 64)
        for split, n in [("heldout", 48), ("development", 16)]:
            primary = self.data["models"]["1.7B"][split]
            self.assertEqual(primary["cases"], n)
            self.assertEqual(sum(primary["paired"].values()), n)
            self.assertEqual(len(primary["runs"]["delta_by_group"]), n // 4)
            self.assertEqual(primary["methods"]["guidance"]["exact"], n)
            self.assertEqual(primary["methods"]["deterministic"]["exact"], n)
            self.assertEqual(self.data["models"]["0.6B"][split]["methods"]["jobs"]["invalid"], n)
            rows = [q for q in self.data["cases"] if q["split"] == split]
            self.assertEqual(len(rows), n)
            for arm in study.ARMS:
                choices = [q["choices"]["1.7B"][arm] for q in rows]
                self.assertEqual(
                    sum(row["extra_fields"] for row in choices),
                    primary["methods"][arm]["extra_fields"],
                )
                self.assertEqual(
                    sum(c["label"] == r["gold"] for r, c in zip(rows, choices, strict=True)),
                    primary["methods"][arm]["exact"],
                )

    def test_menu_inspector_preserves_all_seven_orders_and_ties(self):
        self.assertEqual(self.data["gloss"], study.GLOSS)
        cases = {q["key"]: q for q in self.data["cases"]}
        for t in study.schedule():
            q = cases[t.question.key]
            original = q["menu"]
            self.assertEqual(original[t.order :] + original[: t.order], list(t.options))
            self.assertEqual(q["choices"]["0.6B"][t.arm]["rotations"][t.order], "invalid")
            self.assertEqual(
                q["choices"]["1.7B"]["guidance"]["rotations"][t.order], t.question.gold
            )

    def test_page_only_embeds_prompt_evidence(self):
        self.assertNotRegex(self.page, r"https?://|fingerprint|[0-9a-f]{40}")
        skipped = set()
        for q, row in zip(study.questions(), self.data["cases"], strict=True):
            self.assertEqual((row["key"], row["gold"]), (q.key, q.gold))
            self.assertEqual(row["inputs"], {arm: study.evidence(q, arm) for arm in study.ARMS})
            self.assertNotIn("samples", row)
            self.assertNotIn("observations", row)
            if q.confirmed != q.select or q.grant not in (q.select, "both"):
                skipped.add(row["reason"])
                self.assertNotIn("baseline", row)
                self.assertNotIn("opening", row)
                self.assertEqual(row["inputs"]["jobs"], "Evidence withheld.")
                self.assertEqual(row["inputs"]["fields"], "Evidence withheld.")
            else:
                self.assertEqual((row["opening"], row["baseline"]), (q.opening, q.baseline))
        self.assertEqual(skipped, {"denied", "mismatch", "unconfirmed"})

    def test_inert_data_and_exact_inline_content_policy(self):
        item = {"text": "</script><script>__STYLE_HASH__</script>"}
        with patch.object(explorer, "_records", return_value=item):
            page = explorer.render()
        self.assertEqual(_data(page), item)
        self.assertNotIn("innerHTML", page)
        self.assertNotIn(item["text"], page)
        self.assertIn("default-src 'none'", page)
        for tag in ("style", "script"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)

    def test_wrong_checkpoint_rejected(self):
        with patch.object(explorer, "load", return_value=self.archives["0.6B"]):
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                explorer.render()
