"""Keep prepared edits local while grants, readers and journal publications change."""

import multiprocessing
import os
import pickle
import unittest
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import ExitStack
from copy import copy, deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import Mock, patch

import premisewire as pw
from examples.correction_answer_demo import POLICY, approve, encode


def _reopen(path, opening, closing, grant, approval):
    # The new process receives the original wire records, never a prepared reader.
    before = pw.Journal(POLICY, "desk").apply(opening[0], target=opening[1])
    after = before.apply(closing, target=grant["after"])
    store = pw.JournalStore(path, POLICY, "desk")
    with pw.prepare_correction(before=before, after=after, **approval) as reader:
        fetch = Mock()
        answer = reader.refresh(store, latest=grant.copy, fetch=fetch)
        fetch.assert_not_called()
        return encode(answer)


class PreparedCorrectionRaces(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.source = pw.Replica(root / "source.db", POLICY)
        self.source.record("qa", "assert", "!east.pass", "QA saw the preview.")
        self.before = self.source.journal("desk")
        queue = pw.CorrectionQueue.create(root / "queue.db")
        data, edit = approve(self.source, queue, self.before)
        self.after = self.source.journal("desk")
        self.approval = dict(
            data=data, edit=edit, review_id=pw.correction_queue_id(queue), generation=1
        )
        self.store = pw.JournalStore(root / "reader.db", POLICY, "desk")
        self.store.apply(self.after.update(), target=self.after.pin)
        self.grant = dict(
            scope="correction-answer",
            receiver="desk",
            goal="east.pass",
            after=self.after.pin,
            pin=self.after.pin,
            generation=7,
        )

    def prepare(self):
        return pw.prepare_correction(before=self.before, after=self.after, **self.approval)

    def denied(self):
        return self.assertRaisesRegex(pw.WireError, r"^Current correction answer unavailable\.$")

    def publish(self):
        self.source.record("audit", "assert", "!east.pass", "Missing tile.")
        tip = self.source.journal("desk")
        self.grant["pin"] = tip.pin
        return tip

    def test_only_the_active_context_can_request_a_grant(self):
        session = self.prepare()
        latest = Mock(return_value=self.grant)
        with self.denied():
            session.answer(self.after, latest=latest)
        latest.assert_not_called()
        with session as reader:
            with self.denied(), session:
                self.fail("reentered an active session")
            self.assertEqual(reader.answer(self.after, latest=latest)["status"], "supported")

    def test_close_during_first_grant_sample_never_requests_the_missing_update(self):
        tip = self.publish()
        with ExitStack() as stack:
            reader = stack.enter_context(self.prepare())

            def close_reader():
                stack.close()
                return self.grant.copy()

            latest = Mock(side_effect=close_reader)
            fetch = Mock(return_value=tip.update(self.after.pin))
            with self.denied():
                reader.refresh(self.store, latest=latest, fetch=fetch)
            fetch.assert_not_called()
            latest.assert_called_once_with()
            self.assertEqual(self.store.read().pin, self.after.pin)

    def test_close_during_fetch_stops_before_rechecking_access_or_saving(self):
        tip = self.publish()
        with ExitStack() as stack:
            reader = stack.enter_context(self.prepare())

            def close_reader(saved, target):
                stack.close()
                return tip.update(saved)

            latest = Mock(return_value=self.grant)
            fetch = Mock(side_effect=close_reader)
            with self.denied():
                reader.refresh(self.store, latest=latest, fetch=fetch)
            fetch.assert_called_once_with(self.after.pin, tip.pin)
            self.assertEqual(self.store.read().pin, self.after.pin)
            latest.assert_called_once_with()

    def test_close_during_final_grant_sample_withholds_result(self):
        with ExitStack() as stack:
            reader = stack.enter_context(self.prepare())

            samples = 0

            def latest():
                nonlocal samples
                samples += 1
                if samples == 2:
                    stack.close()
                return self.grant.copy()

            with self.denied():
                reader.answer(self.after, latest=latest)
            self.assertEqual(samples, 2)
            with self.denied():
                reader.answer(self.after, latest=self.grant.copy)

    def test_exception_closes_session_and_all_bound_methods_without_reading_access(self):
        session = self.prepare()
        with self.assertRaisesRegex(RuntimeError, "caller"), session as reader:
            packet = encode(reader.answer(self.after, latest=self.grant.copy))
            refresh = reader.refresh
            raise RuntimeError("caller")
        latest = Mock(return_value=self.grant)
        fetch = Mock()
        with self.denied(), session:
            self.fail("reused a closed session")
        for operation, args in (
            (reader.answer, (self.after,)),
            (reader.render, (self.after,)),
            (reader.verify, (packet, self.after)),
        ):
            with self.denied():
                operation(*args, latest=latest)
        with self.denied():
            refresh(self.store, latest=latest, fetch=fetch)
        latest.assert_not_called()
        fetch.assert_not_called()

    def test_no_copy_serialization_or_transfer_to_another_thread_or_process(self):
        latest = Mock(return_value=self.grant)
        with self.prepare() as reader:
            for operation in (copy, deepcopy, pickle.dumps):
                with self.subTest(operation=operation), self.assertRaises(TypeError):
                    operation(reader)
            with ThreadPoolExecutor(max_workers=1) as pool, self.denied():
                pool.submit(reader.answer, self.after, latest=latest).result(timeout=10)
            with patch.object(os, "getpid", return_value=-1), self.denied():
                reader.render(self.after, latest=latest)
            latest.assert_not_called()
            self.assertEqual(reader.answer(self.after, latest=latest)["status"], "supported")

    def test_reentry_from_grant_callback_cannot_start_a_second_display(self):
        nested = Mock(return_value=self.grant)
        with self.prepare() as reader:

            def latest():
                with self.denied():
                    reader.render(self.after, latest=nested)
                return self.grant.copy()

            answer = reader.answer(self.after, latest=latest)
            nested.assert_not_called()
            self.assertEqual(
                reader.verify(encode(answer), self.after, latest=self.grant.copy), answer
            )

    def test_two_threads_confirm_one_delivery_under_independent_grants(self):
        tip = self.publish()
        both_requested = Barrier(2, timeout=10)

        def fetch(saved, target):
            both_requested.wait()
            return tip.update(saved)

        def recover(generation):
            latest = Mock(return_value=dict(self.grant, generation=generation))
            with self.prepare() as reader:
                answer = reader.refresh(self.store, latest=latest, fetch=fetch)
                self.assertEqual(latest.call_count, 3)
                return answer

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(recover, (7, 8))
        self.assertEqual((first["generation"], first["status"]), (7, "conflict"))
        self.assertEqual(second, dict(first, generation=8))
        self.assertEqual(self.store.read().boundaries, tip.boundaries)

    def test_lost_or_renewed_access_during_fetch_prevents_save_and_allows_retry(self):
        tip = self.publish()
        with self.prepare() as reader:
            for changed in (None, dict(self.grant, generation=8)):
                latest = Mock(side_effect=[self.grant.copy(), changed])
                fetch = Mock(return_value=tip.update(self.after.pin))
                with self.denied():
                    reader.refresh(self.store, latest=latest, fetch=fetch)
                fetch.assert_called_once_with(self.after.pin, tip.pin)
                self.assertEqual(self.store.read().pin, self.after.pin)
            self.grant["generation"] = 8
            retry = Mock(return_value=tip.update(self.after.pin))
            row = reader.refresh(self.store, latest=self.grant.copy, fetch=retry)
            retry.assert_called_once_with(self.after.pin, tip.pin)
            self.assertEqual((row["pin"], row["generation"]), (tip.pin, 8))

    def test_newer_delivery_wins_even_if_the_late_reply_has_the_same_verdict(self):
        first = self.publish()
        self.source.record("audit", "retract", "audit:1", "Old inspection withdrawn.")
        newest = self.publish()
        old_grant = dict(self.grant, pin=first.pin)

        def deliver(saved, target):
            peer = pw.JournalStore(self.store.path, POLICY, "desk")
            peer.apply(newest.update(saved), target=newest.pin)
            return first.update(saved)

        with self.prepare() as reader:
            old = reader.answer(first, latest=old_grant.copy)
            with self.denied():
                reader.refresh(self.store, latest=old_grant.copy, fetch=deliver)
            saved = self.store.read()
            self.assertEqual(saved.pin, newest.pin)
            self.assertEqual(
                reader.answer(saved, latest=self.grant.copy), dict(old, pin=newest.pin)
            )
            with self.denied():
                reader.verify(encode(old), saved, latest=self.grant.copy)

    def test_revocation_after_save_and_fresh_verification_in_new_process(self):
        tip = self.publish()
        latest = Mock(side_effect=[self.grant.copy(), self.grant.copy(), None])
        fetch = Mock(return_value=tip.update(self.after.pin))
        with self.prepare() as reader, self.denied():
            reader.refresh(self.store, latest=latest, fetch=fetch)
        self.assertEqual(self.store.read().pin, tip.pin)
        self.grant["generation"] = 8
        with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
            packet = pool.submit(
                _reopen,
                self.store.path,
                (self.before.update(), self.before.pin),
                self.after.update(self.before.pin),
                self.grant,
                self.approval,
            ).result(timeout=20)
        expected = pw.correction_answer(
            before=self.before,
            after=self.after,
            current=tip,
            latest=self.grant.copy,
            **self.approval,
        )
        self.assertEqual(packet, encode(expected))
