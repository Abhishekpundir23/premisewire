"""One publication and a current host grant for every approved correction."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import premisewire as pw
from examples.correction_answer_demo import encode
from examples.correction_group_demo import approve
from examples.correction_group_demo import grant as row_grant


class CorrectionGroupTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        goals = ("east.pass", "west.pass")
        policy = pw.Policy("exports", {"qa": goals, "audit": goals}, ())
        self.source = pw.Replica(root / "source.db", policy)
        self.queue = pw.CorrectionQueue.create(root / "review.db")
        self.edits = [approve(self.source, self.queue, goal, i) for i, goal in enumerate(goals)]
        self.sessions = self.enterContext(ExitStack())
        self.readers = self.prepare()
        self.opening = self.source.journal("desk")
        self.store = pw.JournalStore(root / "desk.db", policy, "desk")
        self.store.apply(self.opening.update(), target=self.opening.pin)
        self.rows = [row_grant(edit, generation=7 + i) for i, edit in enumerate(self.edits)]

    def prepare(self):
        return tuple(
            self.sessions.enter_context(pw.prepare_correction(**edit)) for edit in self.edits
        )

    def grant(self, journal):
        return dict(
            scope="correction-group", receiver="desk", pin=journal.pin, grants=deepcopy(self.rows)
        )

    def denied(self):
        return self.assertRaisesRegex(pw.WireError, r"^Current correction group unavailable\.$")

    def publish(self):
        self.source.record("audit", "assert", "!east.pass", "Missing tile.")
        return self.source.journal("desk")

    def expected(self, journal):
        answers = []
        for edit, row in zip(self.edits, self.rows, strict=True):
            latest = dict(
                scope="correction-answer",
                receiver="desk",
                goal=row["goal"],
                generation=row["generation"],
                after=row["after"],
                pin=journal.pin,
            )
            answers.append(pw.correction_answer(**edit, current=journal, latest=latest.copy))
        return dict(
            format="premisewire/correction-group/1",
            receiver="desk",
            pin=journal.pin,
            answers=answers,
        )

    def test_group_matches_individual_verification_across_publications(self):
        for journal in (self.opening, self.publish()):
            latest = Mock(return_value=self.grant(journal))
            group = pw.correction_group(self.readers, journal, latest=latest)
            self.assertEqual(latest.call_count, 2)
            expected = self.expected(journal)
            self.assertEqual(encode(group), encode(expected))
            packet = encode(group)
            group["answers"][0].clear()
            result = pw.verify_correction_group(packet, self.readers, journal, latest=latest)
            self.assertEqual(result, expected)
            self.assertEqual(latest.call_count, 4)
        self.assertEqual([row["status"] for row in result["answers"]], ["conflict", "supported"])

    def test_invalid_reader_sets_and_duplicate_approvals(self):
        duplicate = self.enterContext(pw.prepare_correction(**self.edits[0]))
        first, second = self.readers
        with pw.prepare_correction(**self.edits[1]) as closed:
            pass
        for bad in (
            (),
            list(self.readers),
            (first, first),
            (first, duplicate),
            (first, closed),
            (first, object()),
        ):
            latest = Mock(return_value=self.grant(self.opening))
            with self.subTest(size=len(bad)), self.denied():
                pw.correction_group(bad, self.opening, latest=latest)
            latest.assert_not_called()
        repeated = dict(self.grant(self.opening), grants=[self.rows[0], self.rows[0]])
        with self.denied():
            pw.correction_group((first, duplicate), self.opening, latest=repeated.copy)
        self.assertEqual(
            pw.correction_group(
                (first, second), self.opening, latest=self.grant(self.opening).copy
            ),
            self.expected(self.opening),
        )

    def test_single_answer_group_and_host_order(self):
        for indices in ((1,), (1, 0)):
            readers = tuple(self.readers[i] for i in indices)
            grant = self.grant(self.opening)
            grant["grants"] = [self.rows[i] for i in indices]
            group = pw.correction_group(readers, self.opening, latest=grant.copy)
            rows = self.expected(self.opening)["answers"]
            self.assertEqual(group["answers"], [rows[i] for i in indices])
        with self.denied():
            pw.correction_group(self.readers, self.opening, latest=grant.copy)

    def test_every_approval_must_belong_to_the_same_receiver_history(self):
        first = self.edits[0]["after"]
        other = self.source.journal("other")
        for current in (first, other):
            grant = dict(self.grant(current), receiver=current.receiver)
            with self.denied():
                pw.correction_group(self.readers, current, latest=grant.copy)

    def test_grant_shape_scope_identity_and_generation(self):
        tip = self.publish()
        state = self.grant(tip)
        left, right = state["grants"]
        invalid = [
            None,
            dict(state, scope="correction-answer"),
            dict(state, receiver="elsewhere"),
            dict(state, pin=self.opening.pin),
            dict(state, extra=True),
            dict(state, grants=(left, right)),
            dict(state, grants=[left]),
            dict(state, grants=[left, right, None]),
            dict(state, grants=[right, left]),
            dict(state, grants=[left, left]),
        ]
        for delta in (
            dict(correction=left["correction"]),
            dict(goal=left["goal"]),
            dict(after=left["after"]),
            dict(extra=1),
            dict(generation=True),
            dict(generation=0),
            dict(generation=2**31),
            dict(generation=8.0),
        ):
            invalid.append(dict(state, grants=[left, dict(right, **delta)]))
        for i, grant in enumerate(invalid):
            with self.subTest(index=i), self.denied():
                pw.correction_group(self.readers, tip, latest=Mock(return_value=grant))

    def test_noncanonical_stale_or_mixed_packets(self):
        stale = self.expected(self.opening)
        tip = self.publish()
        current = self.expected(tip)
        a, b = current["answers"]
        packet = encode(current)
        for bad in (
            bytearray(packet),
            packet + b"\n",
            b"x" * 32769,
            encode(stale),
            encode(dict(current, answers=[b, a])),
            encode(dict(current, answers=[a])),
            encode(dict(current, answers=[a, stale["answers"][1]])),
            encode(dict(current, answers=[dict(a, support=True), b])),
        ):
            with self.denied():
                pw.verify_correction_group(bad, self.readers, tip, latest=self.grant(tip).copy)

    def test_final_grant_invalidates_even_an_unchanged_verdict(self):
        packet = encode(self.expected(self.opening))
        for fn, args in ((pw.correction_group, ()), (pw.verify_correction_group, (packet,))):
            state = self.grant(self.opening)
            samples = 0

            def latest(state=state):
                nonlocal samples
                samples += 1
                if samples == 2:
                    # The host reuses its list and edits an earlier grant in place.
                    state["grants"][0]["generation"] += 1
                return state

            with self.denied():
                fn(*args, self.readers, self.opening, latest=latest)
            self.assertEqual(samples, 2)
            with self.denied():
                pw.verify_correction_group(packet, self.readers, self.opening, latest=state.copy)

    def test_limit_counts_approvals_not_unique_goals(self):
        for i in range(2, 33):
            self.edits.append(approve(self.source, self.queue, "east.pass", i))
            self.rows.append(row_grant(self.edits[-1], generation=i + 7))
        readers = self.prepare()
        tip = self.source.journal("desk")
        state = self.grant(tip)
        with self.denied():
            pw.correction_group(readers, tip, latest=state.copy)
        state["grants"].pop()
        group = pw.correction_group(readers[:-1], tip, latest=state.copy)
        self.assertEqual(
            [r["correction"] for r in group["answers"]], [g["correction"] for g in state["grants"]]
        )
        self.assertLessEqual(len(encode(group)), 32768)
        self.assertEqual(
            pw.verify_correction_group(encode(group), readers[:-1], tip, latest=state.copy), group
        )

    def test_repeated_claims_count_current_reports_once_per_approval(self):
        extra = approve(self.source, self.queue, "east.pass", 2)
        self.edits.append(extra)
        self.readers += (self.sessions.enter_context(pw.prepare_correction(**extra)),)
        self.rows.append(row_grant(extra, generation=9))
        self.publish()
        self.publish()
        self.source.record("audit", "retract", "audit:1", "Withdrawn.")
        tip = self.source.journal("desk")
        group = pw.correction_group(self.readers, tip, latest=self.grant(tip).copy)
        self.assertEqual(group, self.expected(tip))
        self.assertEqual(
            [(r["support"], r["opposition"]) for r in group["answers"]], [(2, 1), (1, 0), (2, 1)]
        )

    def test_reservation_excludes_nested_calls_and_releases_after_host_failure(self):
        nested = Mock()

        def fail():
            with self.denied():
                pw.correction_group(self.readers, self.opening, latest=nested)
            with self.assertRaises(pw.WireError):
                self.readers[-1].answer(self.opening, latest=nested)
            raise OSError("private database path")

        latest = Mock(side_effect=fail)
        with self.denied():
            pw.correction_group(self.readers, self.opening, latest=latest)
        latest.assert_called_once_with()
        nested.assert_not_called()
        self.assertEqual(
            pw.correction_group(self.readers, self.opening, latest=self.grant(self.opening).copy),
            self.expected(self.opening),
        )

    def test_foreign_thread_never_reads_a_grant(self):
        latest = Mock(return_value=self.grant(self.opening))
        with ThreadPoolExecutor(max_workers=1) as pool, self.denied():
            pool.submit(pw.correction_group, self.readers, self.opening, latest=latest).result(
                timeout=10
            )
        latest.assert_not_called()

    def test_one_suffix_then_restart_without_refetching(self):
        tip = self.publish()
        with pw.observe_replica(self.source, "desk", opening=tip.pin) as source:
            fetch = Mock(wraps=source.fetch)
            latest = Mock(return_value=self.grant(tip))
            group = pw.refresh_correction_group(
                self.readers, self.store, latest=latest, fetch=fetch
            )
            self.assertEqual(group, self.expected(tip))
            fetch.assert_called_once_with(self.opening.pin, tip.pin)
            self.assertEqual(latest.call_count, 3)
        self.sessions.close()
        reopened = pw.JournalStore(self.store.path, self.source.policy, "desk")
        again = pw.refresh_correction_group(self.prepare(), reopened, latest=latest, fetch=fetch)
        self.assertEqual(again, group)
        self.assertEqual(latest.call_count, 5)
        self.assertEqual(fetch.call_count, 1)

    def test_source_advance_during_delivery_keeps_saved_base(self):
        tip = self.publish()
        with pw.observe_replica(self.source, "desk", opening=tip.pin) as source:

            def latest():
                return dict(self.grant(tip), pin=source.pin())

            def advance(saved, target):
                frame = source.fetch(saved, target)
                self.publish()
                return frame

            with self.denied():
                pw.refresh_correction_group(self.readers, self.store, latest=latest, fetch=advance)
            self.assertEqual(self.store.read().pin, self.opening.pin)
            newer = pw.refresh_correction_group(
                self.readers, self.store, latest=latest, fetch=source.fetch
            )
            self.assertEqual(newer, self.expected(self.source.journal("desk")))

    def test_denial_or_one_renewed_grant_after_fetch_prevents_save(self):
        tip = self.publish()
        old = self.grant(tip)
        updated = self.grant(tip)
        updated["grants"][-1]["generation"] += 1
        for state in (None, updated):
            fetch = Mock(return_value=tip.update(self.opening.pin))
            with self.denied():
                pw.refresh_correction_group(
                    self.readers, self.store, latest=Mock(side_effect=[old, state]), fetch=fetch
                )
            fetch.assert_called_once_with(self.opening.pin, tip.pin)
            self.assertEqual(self.store.read().pin, self.opening.pin)

    def test_final_revocation_withholds_group_even_after_valid_save(self):
        tip = self.publish()
        state = self.grant(tip)
        fetch = Mock(return_value=tip.update(self.opening.pin))
        latest = Mock(side_effect=[state, state, None])
        with self.denied():
            pw.refresh_correction_group(self.readers, self.store, latest=latest, fetch=fetch)
        self.assertEqual(latest.call_count, 3)
        self.assertEqual(self.store.read().pin, tip.pin)

    def test_closing_one_session_during_fetch_stops_before_save(self):
        tip = self.publish()
        latest = Mock(return_value=self.grant(tip))
        with ExitStack() as stack:
            last = stack.enter_context(pw.prepare_correction(**self.edits[-1]))

            def close(saved, target):
                stack.close()
                return tip.update(saved)

            with self.denied():
                pw.refresh_correction_group(
                    (self.readers[0], last), self.store, latest=latest, fetch=close
                )
        latest.assert_called_once_with()
        self.assertEqual(self.store.read().pin, self.opening.pin)

    def test_delivery_race_preserves_a_newer_commit(self):
        tip = self.publish()
        newer = self.publish()

        def concurrent(saved, target):
            peer = pw.JournalStore(self.store.path, self.source.policy, "desk")
            peer.apply(newer.update(saved), target=newer.pin)
            return tip.update(saved)

        with self.denied():
            pw.refresh_correction_group(
                self.readers, self.store, latest=self.grant(tip).copy, fetch=concurrent
            )
        self.assertEqual(self.store.read().pin, newer.pin)

    def test_missing_or_malformed_suffix_is_not_a_partial_success(self):
        tip = self.publish()
        for fetch in (
            Mock(side_effect=OSError("offline")),
            Mock(return_value=b"unknown"),
            Mock(return_value=tip.update()),
        ):
            with self.denied():
                pw.refresh_correction_group(
                    self.readers, self.store, latest=self.grant(tip).copy, fetch=fetch
                )
            self.assertEqual(self.store.read().pin, self.opening.pin)
