"""Check minimum-history comparisons against the individual scripted schedules."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.checkpoint import (
    _CASES,
    _FAIL,
    _GUARDS,
    _REVIEW,
    _deliver,
    _notice,
    _packet,
    _setup,
    benchmark,
)
from premisewire import WireError


def _label(authority, local):
    # The CI result at position 3 and the signature at position 1 were
    # accepted at review. Only the two named writers can change them.
    views = (authority, local)
    if any(set(v.unavailable) & {"build", "desk"} for v in views):
        return "blocked"
    for writer in ("ci", "signer"):
        a, b = (getattr(v, writer) for v in views)
        n = min(len(a), len(b))
        if a[:n] != b[:n]:
            return "fork"
    if any("+ !passed" in v.ci or "+ !signed" in v.signer for v in views):
        return "lost"
    if any("- ci:3" in v.ci for v in views):
        return "renewed"
    return "eligible"


class CheckpointStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = benchmark(details=True)
        cls.panel = cls.report["synchronized"]
        cls.methods = cls.panel["methods"]
        cls.traces = cls.panel["details"]

    def test_truth_labels_and_publication_order(self):
        self.assertEqual(set(self.traces), set(_CASES))
        self.assertEqual(self.panel["cases"], 21)
        self.assertEqual(self.panel["eligible_first"], 11)
        self.assertEqual(self.panel["eligible_ever"], 14)
        self.assertEqual(self.panel["ahead_first"], 3)
        for case, schedule in _CASES.items():
            for authority, local, truth in schedule:
                self.assertEqual(truth, _label(authority, local), case)
            for prior, successor in zip(schedule, schedule[1:], strict=False):
                for i in (0, 1):
                    for k in ("ci", "signer", "log", "editor"):
                        old = getattr(prior[i], k)
                        self.assertEqual(getattr(successor[i], k)[: len(old)], old, case)

    def test_local_writes_are_not_all_valid(self):
        local = self.methods["local"]
        self.assertEqual(local["writes"], 20)
        self.assertEqual(local["stale_writes"], 3)
        self.assertEqual(local["lost_support_writes"], 2)
        self.assertEqual(local["blocked_writes"], 2)
        self.assertEqual(local["fork_writes"], 2)
        self.assertEqual(local["missed_eligible"], 1)
        for name, totals in self.methods.items():
            if name == "local":
                continue
            for metric in ("stale_writes", "blocked_writes", "fork_writes"):
                self.assertEqual(totals[metric], 0, (name, metric))
            self.assertEqual(totals["writes"] + totals["missed_eligible"], 14, name)

    def test_avoidable_holds_and_steps_until_success_exclude_misses(self):
        for method, first, recovery, missed, resumed, steps in (
            ("snapshot", 10, 2, 3, 10, 13),
            ("network", 7, 1, 1, 9, 11),
            ("dependencies", 3, 1, 0, 6, 8),
            ("inputs", 2, 1, 0, 5, 7),
            ("application", 2, 1, 0, 5, 7),
        ):
            stats = self.methods[method]
            self.assertEqual(stats["unnecessary_first"], first)
            self.assertEqual(stats["unnecessary_recovery"], recovery)
            self.assertEqual(stats["missed_eligible"], missed)
            self.assertEqual(stats["resumed"], resumed)
            self.assertEqual(stats["publication_steps"], steps)
            # One additional ahead attempt occurs after crossed publications.
            self.assertEqual(stats["unnecessary_ahead"], 4 if method == "snapshot" else 0)

    def test_policy_selected_inputs_and_fixed_application_agree_on_every_attempt(self):
        for case, methods in self.traces.items():
            expected = [(row["gate"], row["outcome"]) for row in methods["application"]]
            actual = [(row["gate"], row["outcome"]) for row in methods["inputs"]]
            self.assertEqual(actual, expected, case)
        memo = self.traces["memo_only_writer"]
        self.assertEqual(memo["inputs"][0]["outcome"], "recorded")
        self.assertEqual(memo["dependencies"][0]["gate"], "behind")
        self.assertEqual(self.traces["same_writer_note"]["inputs"][0]["gate"], "behind")
        for case in ("equal_length_fork", "longer_fork"):
            for scope in ("network", "dependencies", "inputs"):
                self.assertEqual(self.traces[case][scope][0]["gate"], "fork")
        after_loss = self.traces["outage_then_loss"]["inputs"]
        self.assertEqual([r["gate"] for r in after_loss], ["unavailable", "behind", "ready"])
        self.assertEqual(after_loss[-1]["outcome"], "stale")

    def test_packet_cost_is_per_attempt_and_does_not_include_the_notice(self):
        self.assertEqual(self.report["notice_bytes"], 255)
        self.assertNotIn("median_us", self.report)
        for method, stats in self.methods.items():
            sizes = [[r["bytes"] for r in row[method]] for row in self.traces.values()]
            self.assertEqual(stats["attempts"], sum(map(len, sizes)))
            self.assertEqual(stats["first_bytes"], sum(s[0] for s in sizes))
            self.assertEqual(stats["total_bytes"], sum(map(sum, sizes)))
        self.assertEqual(self.methods["local"]["total_bytes"], 0)
        self.assertEqual(self.methods["snapshot"]["first_bytes"], 148 * 21)
        self.assertLess(
            self.methods["application"]["total_bytes"], self.methods["inputs"]["total_bytes"]
        )
        self.assertLess(
            self.methods["inputs"]["total_bytes"], self.methods["dependencies"]["total_bytes"]
        )

    def test_authority_read_cannot_predict_a_later_correction(self):
        late = self.report["after_read"]
        self.assertEqual(late["cases"], 1)
        self.assertEqual(set(late["methods"]), set(self.methods))
        for method, row in late["methods"].items():
            self.assertEqual(row["writes"], 1, method)
            self.assertEqual(row["lost_support_writes"], 1, method)

    def test_older_authority_read_cannot_displace_an_ordered_hold_after_restart(self):
        panel = self.report["reordered"]
        self.assertEqual((panel["cases"], panel["scopes"]), (2, 4))
        unordered, ordered = (panel["methods"][name] for name in ("per_call", "ordered"))
        for totals in (unordered, ordered):
            self.assertEqual(totals["trials"], 8)
            self.assertEqual(totals["first_held"], 8)
        self.assertEqual(unordered["older_writes"], 8)
        self.assertEqual(unordered["stale_writes"], 4)
        self.assertEqual(unordered["blocked_writes"], 4)
        self.assertEqual(unordered["recovery_duplicates"], 8)
        self.assertEqual(ordered["older_held"], 8)
        self.assertEqual(ordered["older_writes"], 0)
        self.assertEqual(ordered["recovery_stale"], 4)
        self.assertEqual(ordered["recovery_writes"], 4)
        self.assertGreater(ordered["total_bytes"], unordered["total_bytes"])
        for case, scopes in panel["details"].items():
            self.assertEqual(set(scopes), {"inputs", "dependencies", "snapshot", "network"})
            for pair in scopes.values():
                self.assertEqual(
                    [r["outcome"] for r in pair["per_call"]], ["held", "recorded", "duplicate"]
                )
                trace = pair["ordered"]
                self.assertEqual([r["read"] for r in trace], [2, 1, 3])
                self.assertEqual(trace[1]["gate"], "older")
                self.assertEqual(trace[1]["outcome"], "held")
                self.assertEqual(trace[2]["gate"], "ready")
                self.assertEqual(trace[2]["outcome"], "stale" if case == "loss" else "recorded")
                self.assertEqual(sum(r["writes"] for r in trace), int(case == "outage"))

    def test_conflicting_and_missing_epoch_do_not_reset_a_held_request(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            notice = _notice(root / "sender")
            for scope in _GUARDS:
                path = root / scope
                _setup(path, scope, ordered=True)
                later = _packet(scope, _FAIL, epoch=2)
                self.assertEqual(_deliver(path, scope, later, notice)[1], "held")
                for epoch in (None, 2):
                    with self.assertRaises(WireError):
                        _deliver(path, scope, _packet(scope, _REVIEW, epoch=epoch), notice)
                older = _packet(scope, _REVIEW, epoch=1)
                self.assertEqual(_deliver(path, scope, older, notice), ("older", "held"))
                self.assertEqual(_deliver(path, scope, later, notice)[1], "held")
