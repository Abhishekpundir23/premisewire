"""Pin, publication, citation and strict canonical byte checks."""

import json
import shutil
import unittest
from copy import deepcopy
from hashlib import sha256

from experiments.journal_brief import exchange, peers, study
from experiments.journal_brief.cases import cases
from premisewire import (
    Journal,
    WireError,
    canonical,
    decision_brief,
    parse,
    receipt,
    render_brief,
    verify_brief,
)
from premisewire.journal_brief import MAX_BRIEF


def packet(end, goal, start):
    return decision_brief(end, goal, since=start, target=end.pin)


def fixture():
    policy, events = parse("""wire 1 decisions
source meter packed clear noise
rule one intact <- packed
rule two deliver <- intact
rule three deliver <- clear
meter:1 + packed "Box one"
meter:2 + clear "Second source"
meter:3 + noise "Must stay out"
meter:4 - meter:2 "Same group"
meter:5 - meter:1 "Unpacked"
meter:6 + !clear "Negative evidence"
meter:7 + packed "Packed again"
meter:8 - meter:7 "Second withdrawal"
meter:9 + clear "Backup path"
meter:10 - meter:6 "Final confirmation"
""")
    groups = [
        ["meter:1"],
        ["meter:2", "meter:3", "meter:4"],
        ["meter:5"],
        ["meter:6"],
        ["meter:7"],
        ["meter:8"],
        ["meter:9", "meter:10"],
    ]
    end = Journal(
        policy,
        "courier",
        events,
        boundaries=[
            dict(kind="gap" if i == 3 else "commit", events=group) for i, group in enumerate(groups)
        ],
    )
    return policy, end


class JournalBriefTests(unittest.TestCase):
    def test_omitted_transitions_do_not_corrupt_the_last_citation(self):
        policy, end = fixture()
        data = packet(end, "deliver", end.pins[1])
        body = verify_brief(data, end, "deliver", since=end.pins[1], target=end.pin)
        self.assertEqual(
            (
                body["outcome"],
                body["gaps"],
                body["first"],
                body["first_verdict"],
                body["last_verdict"],
            ),
            ("returned", [3], 2, 2, 6),
        )
        self.assertEqual([r["at"] for r in body["changes"]], [2, 6])
        first, last = body["changes"]
        self.assertEqual(first["withdrawn"], [dict(id="meter:1", by="meter:5")])
        self.assertEqual(last["added"], ["meter:9"])
        self.assertEqual(last["withdrawn"], [dict(id="meter:6", by="meter:10")])
        self.assertEqual((last["before"], last["after"]), ("unknown", "supported"))
        self.assertEqual(
            body["receipt"],
            sha256(canonical(receipt(policy, end.events, "deliver")).encode()).hexdigest(),
        )
        self.assertNotIn(b"meter:3", data)
        self.assertNotIn(b"Second source", data)
        self.assertNotIn(b"Final confirmation", data)

    def test_no_publications_after_the_trusted_target(self):
        _, end = fixture()
        body = json.loads(packet(end, "packed", end.pin))
        self.assertEqual(body["steps"], 0)
        self.assertEqual(body["changes"], [])
        self.assertIsNone(body["first"])
        self.assertEqual(body["gaps"], [])
        self.assertEqual(body["outcome"], "steady")
        root = Journal(end._log.policy, "empty")
        self.assertEqual(json.loads(packet(root, "packed", root.pin))["before"], "unknown")

    def test_wrong_pins_policy_and_question_stop_even_for_compatible_answers(self):
        policy, end = fixture()
        data = packet(end, "deliver", end.pins[1])
        copy = Journal(policy, "other", end.events, boundaries=end.boundaries)
        for peer, goal, since, target in [
            (end, "intact", end.pins[1], end.pin),
            (copy, "deliver", copy.pins[1], copy.pin),
            (end, "deliver", end.pins[2], end.pin),
            (end, "deliver", end.pins[1], end.pins[-2]),
            (end, "deliver", None, end.pin),
            (None, "deliver", end.pins[1], end.pin),
            (end, "!deliver", end.pins[1], end.pin),
            (end, False, end.pins[1], end.pin),
        ]:
            with self.assertRaises(WireError):
                verify_brief(data, peer, goal, since=since, target=target)

    def test_canonical_only_and_no_echo_of_forged_report(self):
        _, end = fixture()
        ctx = dict(since=end.pins[1], target=end.pin)
        data = decision_brief(end, "deliver", **ctx)
        body = json.loads(data)
        altered = deepcopy(body)
        altered["changes"][-1]["withdrawn"][0]["by"] = "meter:4"
        for other in (
            canonical(altered).encode(),
            data[:-1],
            data + b"\n",
            b"\xff",
            json.dumps(body).encode(),
            b'{"steps":6,' + data[1:],
            None,
            bytearray(data),
            b"X" * (MAX_BRIEF + 1),
        ):
            with self.assertRaises(WireError):
                render_brief(other, end, "deliver", **ctx)
        verified = verify_brief(data, end, "deliver", **ctx)
        verified["changes"].clear()
        self.assertEqual(verify_brief(data, end, "deliver", **ctx), body)

    def test_same_final_receipt_can_mask_a_different_interval(self):
        docs = [
            c for c in cases() if c.name in {"checkout_steady", "checkout_gap", "checkout_returned"}
        ]
        data = [packet(c.end, c.goal, c.opening.pin) for c in docs]
        self.assertEqual(len({json.loads(d)["receipt"] for d in data}), 1)
        for i, c in enumerate(docs):
            for j, raw in enumerate(data):
                if i != j:
                    with self.assertRaises(WireError):
                        verify_brief(raw, c.end, c.goal, since=c.opening.pin, target=c.end.pin)
            text = render_brief(data[i], c.end, c.goal, since=c.opening.pin, target=c.end.pin)
            self.assertEqual("unknown" in text, c.name == "checkout_gap")
            self.assertEqual("runner:5 withdrew runner:3" in text, c.name == "checkout_returned")

    def test_maximal_group_has_all_citations_in_lexical_order(self):
        source = ["wire 1 bulk", "source desk confirmed"]
        source.extend(f'desk:{i} + confirmed "Row {i}"' for i in range(1, 2049))
        policy, events = parse("\n".join(source))
        end = Journal(
            policy, "view", events, boundaries=[dict(kind="commit", events=[e.id for e in events])]
        )
        raw = packet(end, "confirmed", end.pins[0])
        self.assertLess(len(raw), MAX_BRIEF)
        self.assertEqual(json.loads(raw)["changes"][0]["added"], sorted(e.id for e in events))

    @unittest.skipUnless(shutil.which("node"), "requires Node 22+")
    def test_cross_runtime_and_trusted_template(self):
        measured = study()
        self.assertEqual(
            (measured["histories"], measured["template_matches"], measured["refusals"]),
            (24, 24, 272),
        )
        self.assertEqual(
            measured["digest"], "59f7cb8f302d1223847cf121e220e6e08f33638338599b090b5548f236f692bd"
        )
        policy, end = fixture()
        rows = []
        for i in range(len(end.pins)):
            cuts = end.boundaries[:i]
            count = sum(len(c["events"]) for c in cuts)
            opening = Journal(policy, end.receiver, end.events[:count], boundaries=cuts)
            for goal in ("clear", "deliver", "intact"):
                rows.append(exchange(policy, opening, end, goal)[0])
        peers(rows)
