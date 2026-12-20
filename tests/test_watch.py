"""Account for current answers, evidence and changes at publication boundaries."""

import unittest

from premisewire import Journal, Watch, WireError, parse, receipt

POLICY, EVENTS = parse("""wire 1 depot
source audit safe
source team safe packed
source driver permit
source shelf stock
rule approval signed <- safe
rule hand deliver <- signed & packed
rule block !deliver <- !permit
rule check review <- !safe
rule reserve ready <- stock
team:1 + safe "Gate checked."
team:2 + packed "Parcel packed."
audit:1 + safe "Independent check."
team:3 - team:1 "Duplicate."
audit:2 - audit:1 "Wrong site."
audit:3 + !safe "Fault."
team:4 + safe "Disputed."
team:5 - team:4 "Wrong truck."
shelf:1 + stock "Unrelated."
""")
GOALS = ("deliver", "review", "safe", "signed")


def history(n, groups=None):
    rows = groups or [dict(kind="commit", events=[e.id]) for e in EVENTS[:n]]
    return Journal(POLICY, "dispatch", EVENTS[:n], boundaries=rows)


class WatchTests(unittest.TestCase):
    def test_against_every_opening_and_closing(self):
        for i in range(len(EVENTS) + 1):
            start = history(i)
            saved = Watch(start, list(reversed(GOALS)))
            self.assertEqual(saved.goals, GOALS)
            for j in range(i, len(EVENTS) + 1):
                end = history(j)
                with self.subTest(i=i, j=j):
                    frame = end.update(start.pin)
                    next_watch, report = saved.advance(frame, target=end.pin)
                    self.assertEqual(next_watch.pin, end.pin)
                    self.assertEqual(report["events"], j - i)
                    for goal in GOALS:
                        self.assertEqual(saved.receipt(goal), receipt(POLICY, EVENTS[:i], goal))
                        self.assertEqual(
                            next_watch.receipt(goal), receipt(POLICY, EVENTS[:j], goal)
                        )
                        row = end.visibility(goal, since=start.pin)
                        self.assertEqual(
                            report["answers"][goal],
                            {
                                k: row[k]
                                for k in ("before", "after", "findings", "evidence_changed")
                            },
                        )

    def test_same_verdict_and_no_new_rules(self):
        start = Watch(history(2), GOALS)
        end = history(4)
        updated, report = start.advance(end.update(start.pin), target=end.pin)
        self.assertEqual(report["work"], dict(hashed=1, rules=0))
        self.assertEqual(report["answers"]["deliver"]["findings"]["evidence_only"], "yes")
        self.assertEqual(set(updated.receipt("deliver")["facts"]), {"audit:1", "team:2"})
        with self.assertRaises(WireError):
            updated.receipt("ready")

    def test_shared_withdrawal_and_irrelevant_input(self):
        prior = Watch(history(4), GOALS)
        current, report = prior.follow(history(5), target=history(5).pin)
        self.assertEqual(report["work"], dict(hashed=0, rules=4))
        self.assertEqual(
            report["steps"][0]["changes"]["review"], dict(change="evidence", status="unknown")
        )
        for goal in ("deliver", "signed", "safe"):
            self.assertEqual(current.receipt(goal)["status"], "unknown")
            self.assertEqual(report["answers"][goal]["findings"]["changed"], "yes")
        prior = Watch(history(8), GOALS)
        _, result = prior.follow(history(9), target=history(9).pin)
        self.assertEqual(result["steps"], [dict(kind="commit", events=["shelf:1"], changes={})])
        self.assertEqual(result["work"], dict(hashed=0, rules=0))

    def test_two_saves_versus_one_or_gap_and_retry(self):
        start = Watch(history(6), GOALS)
        for mode in ("commit", "gap", "two"):
            merged = start.journal.boundaries + [dict(kind=mode, events=["team:4", "team:5"])]
            end = history(8) if mode == "two" else history(8, merged)
            for cached in (True, False):
                frame = end.update(start.pin, cached=cached)
                args = dict(cache=EVENTS[:8] if cached else None, target=end.pin)
                next_watch, row = start.advance(frame, **args)
                self.assertEqual(next_watch.receipt("safe"), start.receipt("safe"))
                self.assertFalse(row["answers"]["safe"]["evidence_changed"])
                self.assertEqual(row["complete"], mode != "gap")
                for key in ("conflict", "changed", "returned"):
                    self.assertEqual(
                        row["answers"]["safe"]["findings"][key],
                        {"commit": "no", "gap": "unknown", "two": "yes"}[mode],
                    )
                self.assertEqual(row["work"], dict(hashed=1, rules=4 if mode == "two" else 0))
                same, retry = next_watch.advance(frame, **args)
                self.assertIs(same, next_watch)
                self.assertEqual(retry["steps"], [])
                self.assertTrue(retry["complete"])
                self.assertEqual(retry["work"], dict(hashed=0, rules=0))
                self.assertEqual(retry["since"], end.pin)
                with self.assertRaises(WireError):
                    next_watch.advance(frame[:-1], **args)

    def test_open_conflict_with_empty_suffix(self):
        start = Watch(history(7), GOALS)
        same, row = start.follow(start.journal, target=start.pin)
        self.assertIs(same, start)
        self.assertEqual(row["answers"]["safe"]["findings"]["conflict"], "yes")
        self.assertEqual(row["answers"]["safe"]["findings"]["changed"], "no")

    def test_declarations_and_detached_values(self):
        journal = history(1)
        for goals in (
            None,
            [],
            ["!safe"],
            ["not.declared"],
            ["safe", "safe"],
            [[]],
            ["safe"] * 129,
            "safe",
            {"safe"},
        ):
            with self.assertRaises(WireError):
                Watch(journal, goals)
        with self.assertRaises(WireError):
            Watch(None, GOALS)
        goals = ["safe"]
        watch = Watch(journal, goals)
        goals.append("review")
        self.assertEqual(watch.goals, ("safe",))
        with self.assertRaises(AttributeError):
            watch.pin = history(2).pin
        end = history(5)
        previous = watch.receipt("safe")
        previous["facts"].clear()
        updated, report = watch.follow(end, target=end.pin)
        report["steps"][0]["events"].clear()
        report["answers"]["safe"].clear()
        self.assertEqual(watch.receipt("safe"), receipt(POLICY, EVENTS[:1], "safe"))
        self.assertEqual(updated.receipt("safe"), receipt(POLICY, EVENTS[:5], "safe"))
        self.assertEqual(updated.journal.boundaries, history(5).boundaries)

    def test_alternate_groups_stale_pins_and_bad_batch_do_not_advance(self):
        saved = Watch(history(2), GOALS)
        merged = history(2, [dict(kind="commit", events=["team:1", "team:2"])])
        alien = Journal(POLICY, "other", EVENTS, boundaries=history(9).boundaries)
        self.assertEqual(merged.snapshot, saved.journal.snapshot)
        for wrong in [merged, alien, history(1)]:
            with self.assertRaises(WireError):
                saved.follow(wrong, target=wrong.pin)
        end = history(9)
        data = end.update(saved.pin)
        with self.assertRaises(WireError):
            saved.follow(end, target=saved.pin)
        with self.assertRaises(WireError):
            Watch.replay(end, GOALS, target=saved.pin)
        with self.assertRaises(WireError):
            Watch.replay(end, GOALS, target=end.pin, since=alien.pin)
        for malformed in [data[:-1], data + b"\x80", data[:-1] + b"x"]:
            with self.assertRaises(WireError):
                saved.advance(malformed, target=end.pin)
        self.assertEqual(saved.pin, history(2).pin)
        for goal in GOALS:
            self.assertEqual(saved.receipt(goal), receipt(POLICY, EVENTS[:2], goal))
        self.assertEqual(
            saved.advance(data, target=end.pin)[1],
            Watch.replay(end, GOALS, target=end.pin, since=saved.pin)[1],
        )

    def test_long_diamond_and_opposing_rules(self):
        policy, events = parse(
            "wire 1 circuit\nsource source trigger veto\n"
            "rule begin x0 <- trigger\n"
            + "".join(f"rule next{i} x{i} <- x{i - 1}\n" for i in range(1, 124))
            + "rule join done <- x123 & x1\nrule stop !done <- veto\n"
            + 'source:1 + trigger "Reached."\nsource:2 + veto "Stop."\n'
        )
        receiver = Journal(policy, "review")
        end = Journal(
            policy,
            "review",
            events,
            boundaries=[dict(kind="commit", events=[e.id for e in events])],
        )
        updated, row = Watch(receiver, ["done"]).advance(end.update(), target=end.pin)
        self.assertEqual(row["work"], dict(hashed=2, rules=126))
        self.assertEqual(updated.receipt("done"), receipt(policy, events, "done"))
        self.assertEqual(updated.receipt("done")["status"], "conflict")

    def test_inline_update_never_rebuilds_the_policy_or_rehashes_saved_facts(self):
        from unittest.mock import patch

        from premisewire import protocol

        start = Watch(history(6), GOALS)
        end = history(7)
        frame = end.update(start.pin)
        with (
            patch.object(protocol, "policy_id", side_effect=AssertionError("recompiled policy")),
            patch("premisewire.watch._hash", wraps=protocol._hash) as hashed,
        ):
            current, row = start.advance(frame, target=end.pin)
            for goal in GOALS:
                current.receipt(goal)
        hashed.assert_called_once_with(["team:4", "safe", "Disputed."])
        self.assertEqual(row["work"]["hashed"], 1)
