"""Watch strategy selection and exact parity across publication endpoints."""

import unittest
from unittest.mock import patch

from experiments.watch.releases import chain
from premisewire import Journal, Watch, WireError, parse, receipt


class BatchTest(unittest.TestCase):
    def test_frozen_threshold_and_executor(self):
        # Depth 6 gives 8 rules reachable from every approved change.
        ref, parts = chain(depth=6, cycles=4)
        start, end = ref.journals(parts, 1)
        saved = Watch(start, ref.goals)
        self.assertEqual(
            saved.plan(end, target=end.pin),
            dict(strategy="batch", publications=8, rules=8, potential=64),
        )
        data = end.update(start.pin)
        expected = saved.advance(data, target=end.pin, strategy="incremental")[1]
        with patch("premisewire.watch._State.settle", side_effect=AssertionError("incremental")):
            updated, report = saved.advance(data, target=end.pin)
        self.assertEqual(report, expected)
        self.assertEqual(report["work"], dict(hashed=4, rules=64))
        self.assertEqual(report["answers"]["ship0"]["findings"]["returned"], "yes")
        self.assertEqual(
            updated.receipt("ship0"),
            receipt(ref.policy, ref.events, "ship0"),
        )
        self.assertEqual(
            saved.plan(start, target=start.pin),
            dict(strategy="incremental", publications=0, rules=8, potential=0),
        )

    def test_both_thresholds_and_unrelated_branches(self):
        for size, count, separate, method in [
            (7, 8, 0, "incremental"),
            (8, 7, 0, "incremental"),
            (8, 8, 8, "batch"),
            (8, 8, 9, "incremental"),
            (8, 9, 10, "incremental"),
        ]:
            # Other branches are watched but receive no reports.
            body = ["wire 1 roads", "source lab test extra"]
            body.extend(f"rule r{i} open <- test" for i in range(count))
            body.extend(f"rule e{i} extra.open <- extra" for i in range(separate))
            body.extend(f'lab:{i + 1} + test "Reading"' for i in range(size))
            policy, events = parse("\n".join(body))
            end = Journal(
                policy,
                "roads",
                events,
                boundaries=[dict(kind="commit", events=[e.id]) for e in events],
            )
            saved = Watch(
                Journal(policy, "roads"), ["open", "extra.open"] if separate else ["open"]
            )
            with self.subTest(size=size, count=count, separate=separate):
                self.assertEqual(
                    saved.plan(end, target=end.pin),
                    dict(
                        strategy=method,
                        publications=size,
                        rules=count + separate,
                        potential=count * size,
                    ),
                )
                _, row = saved.follow(end, target=end.pin)
                self.assertEqual(row["work"], dict(hashed=size, rules=count))
                only = Watch(saved.journal, ["test"])
                self.assertEqual(
                    only.plan(end, target=end.pin),
                    dict(strategy="incremental", publications=size, rules=0, potential=0),
                )
                next_view, forced = only.follow(end, target=end.pin, strategy="batch")
                self.assertEqual(forced["work"]["rules"], 0)
                self.assertEqual(next_view.receipt("test"), receipt(policy, events, "test"))

    def test_mixed_signs_gaps_and_changing_strategy_midstream(self):
        # A diamond with a competing rule and an unrelated observer.
        policy, events = parse("""wire 1 shop
source a signal gate
source b signal gate
source c spare
rule left first <- signal
rule complement !first <- !signal
rule right second <- signal & gate
rule join ready <- first & second
rule stop !ready <- !first
rule veto !ready <- !gate
rule direct top <- ready
rule opposite top <- !ready
a:1 + signal "Ready"
a:2 + gate "OK"
b:1 + !signal "Conflicting"
b:2 + signal "Another"
a:3 - a:1 "Withdraw first"
b:3 - b:2 "Withdraw second"
b:4 + !gate "Hold"
b:5 - b:1 "Cancel"
b:6 - b:4 "Cancel hold"
c:1 + spare "Ignored"
a:4 + !signal "No"
a:5 - a:4 "Cancel no"
a:6 + signal "Yes"
""")
        steps = [dict(kind="commit", events=[e.id]) for e in events]
        steps[6:8] = [dict(kind="gap", events=["b:4", "b:5"])]
        goals = ("ready", "first", "second", "signal", "top")
        end = Journal(policy, "shop", events, boundaries=steps)
        for i in range(len(steps) + 1):
            prefix = steps[:i]
            base = Journal(
                policy, "shop", events[: sum(len(s["events"]) for s in prefix)], boundaries=prefix
            )
            with self.subTest(i=i):
                watch = Watch(base, goals)
                wanted = watch.follow(end, target=end.pin, strategy="incremental")[1]
                for goal in goals:
                    ref = end.visibility(goal, since=base.pin)
                    self.assertEqual(
                        wanted["answers"][goal],
                        {k: ref[k] for k in ("before", "after", "evidence_changed", "findings")},
                    )
                for mode in ("auto", "batch"):
                    current, report = watch.follow(end, target=end.pin, strategy=mode)
                    self.assertEqual(report, wanted)
                    for goal in goals:
                        self.assertEqual(current.receipt(goal), receipt(policy, events, goal))
                initial = Watch(Journal(policy, "shop"), goals)
                resumed, _ = initial.follow(base, target=base.pin, strategy="batch")
                self.assertEqual(
                    resumed.follow(end, target=end.pin, strategy="incremental")[1], wanted
                )

    def test_independent_pin_required_and_bad_strategy_never_replays(self):
        ref, groups = chain(depth=6, cycles=4)
        start, end = ref.journals(groups, 1)
        view = Watch(start, ref.goals)
        wrong = Journal(
            ref.policy,
            end.receiver,
            end.events,
            boundaries=[dict(kind="commit", events=[e.id for e in end.events])],
        )
        for invalid in (wrong, None):
            with self.assertRaises(WireError):
                view.plan(invalid, target=wrong.pin)
        with self.assertRaises(WireError):
            view.plan(end, target=start.pin)
        for option in ("", None, False, {}, ["batch"], "Batch", "batch "):
            with self.assertRaises(WireError):
                view.advance(start.update(start.pin), target=start.pin, strategy=option)
            with self.assertRaises(WireError):
                view.follow(end, target=end.pin, strategy=option)
            with self.assertRaises(WireError):
                Watch.replay(end, ref.goals, target=end.pin, strategy=option)
        for mode in ("batch", "incremental", "auto"):
            for cached in (True, False):
                frame = end.update(view.pin, cached=cached)
                args = dict(cache=end.events if cached else None, target=end.pin, strategy=mode)
                with self.assertRaises(WireError):
                    view.advance(frame[:-1], **args)
                updated, report = view.advance(frame, **args)
                self.assertEqual(
                    report,
                    Watch.replay(end, ref.goals, target=end.pin, since=view.pin, strategy=mode)[1],
                )
                same, retry = updated.advance(frame, **args)
                self.assertIs(same, updated)
                self.assertEqual(retry["steps"], [])
                self.assertEqual(retry["work"], dict(hashed=0, rules=0))

    def test_plan_counts_inactive_paths_and_collapsed_changes_once_per_group(self):
        ref, groups = chain(depth=6, cycles=4)
        opening, separate = ref.journals(groups, 1)
        start = Watch(opening, ref.goals)
        together = Journal(
            ref.policy,
            opening.receiver,
            separate.events,
            boundaries=opening.boundaries
            + [dict(kind="commit", events=[e.id for e in separate.events[2:]])],
        )
        self.assertEqual(
            start.plan(together, target=together.pin),
            dict(strategy="incremental", publications=1, rules=8, potential=8),
        )
        _, row = start.advance(together.update(start.pin), target=together.pin, strategy="batch")
        self.assertEqual(row["work"], dict(hashed=4, rules=0))
        self.assertEqual(row["answers"]["ship0"]["findings"]["evidence_only"], "yes")

    def test_2048_publications_with_no_synthetic_intermediate_positions(self):
        source = ["wire 1 max", "source ci ok"]
        for i in range(1, 2049, 2):
            source.extend([f'ci:{i} + ok "Yes"', f'ci:{i + 1} - ci:{i} "No"'])
        policy, events = parse("\n".join(source))
        end = Journal(
            policy, "max", events, boundaries=[dict(kind="commit", events=[e.id]) for e in events]
        )
        view = Watch(Journal(policy, "max"), ["ok"])
        current, full = view.follow(end, target=end.pin, strategy="batch")
        self.assertEqual(full, view.follow(end, target=end.pin, strategy="incremental")[1])
        self.assertEqual(full["answers"]["ok"]["findings"]["returned"], "yes")
        self.assertEqual(current.receipt("ok"), view.receipt("ok"))
