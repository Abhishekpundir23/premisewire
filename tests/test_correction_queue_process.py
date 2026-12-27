"""Competing hosts, delayed grants and lost acknowledgements on one local queue."""

import multiprocessing
import os
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST, journal

_SPAWN = multiprocessing.get_context("spawn")
_LOG = journal()


def _grant():
    return dict(writer="qa", pin=_LOG.pin, generation=1, scope="correction-choices")


def _wire(value):
    return pw.canonical(value).encode()


def _menu(view):
    return _wire(pw.correction_choices(_LOG, REQUEST, writer="qa", latest=_grant, view=view))


def _action(selection, *, conversation="atlas", stage="short"):
    access = dict(writer="qa", latest=_grant)
    if stage == "expanded":
        menu = _menu("short")
        more = _wire(
            pw.answer_correction_choices(menu, _LOG, REQUEST, "all", view="short", **access)
        )
        opening = menu, more, _LOG, REQUEST
        display = _wire(pw.expand_correction_choices(*opening, **access))
        reply = pw.answer_expanded_choices(display, *opening, selection, **access)
    else:
        reply = pw.answer_correction_choices(
            _menu(stage), _LOG, REQUEST, selection, view=stage, **access
        )
    route = dict(conversation=conversation, stage=stage)
    return _wire(pw.correction_submission(_wire(reply), **route)), selection, route


def _deliver(queue, action, latest=_grant):
    data, selection, route = action
    return queue.submit(data, _LOG, REQUEST, selection, **route, writer="qa", latest=latest)


def _worker(path, action, *, barrier=None, result=None, crash=None, renewal=None):
    queue = pw.CorrectionQueue(path)
    transaction = queue._transaction
    samples = []

    @contextmanager
    def boundary(*, write=False):
        if write and barrier is not None:
            barrier.wait(timeout=15)
        with transaction(write=write) as db:
            yield db
            if write and crash:
                if not db.in_transaction or not db.total_changes:
                    raise AssertionError("expected uncommitted changes")
                if crash == "before":
                    os._exit(71)
        if write and crash == "after":
            os._exit(72)

    queue._transaction = boundary

    def latest():
        generation = 2 if renewal is not None and renewal.is_set() else 1
        samples.append(generation)
        return dict(_grant(), generation=generation)

    try:
        reply = _deliver(queue, action, latest)
    except pw.WireError:
        reply = None
    if result is not None:
        result.send((reply, samples))


class CorrectionQueueProcessTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "queue.db"
        self.queue = pw.CorrectionQueue.create(self.path)
        self.register("atlas")

    def register(self, conversation):
        self.queue.register(
            conversation, _menu("short"), _LOG, REQUEST, writer="qa", view="short", latest=_grant
        )

    def start(self, action, **kwargs):
        process = _SPAWN.Process(target=_worker, args=(self.path, action), kwargs=kwargs)
        process.start()

        def cleanup():
            if process.is_alive():
                process.kill()
            process.join(timeout=5)
            process.close()

        self.addCleanup(cleanup)
        return process

    def launch(self, action, barrier, **kwargs):
        reader, writer = _SPAWN.Pipe(duplex=False)
        self.addCleanup(reader.close)
        with writer:
            worker = self.start(action, result=writer, barrier=barrier, **kwargs)
        return worker, reader

    def finish(self, worker, reader):
        worker.join(timeout=25)
        self.assertEqual(worker.exitcode, 0)
        self.assertTrue(reader.poll(1), "expected a worker result")
        return reader.recv()

    def race(self, *actions):
        barrier = _SPAWN.Barrier(len(actions))
        workers = [self.launch(action, barrier) for action in actions]
        return [self.finish(*worker)[0] for worker in workers]

    def test_identical_answers_are_distinct_only_across_conversations(self):
        self.register("second")
        a = _action("qa:4")
        b = _action("qa:4", conversation="second")
        replies = self.race(a, a, b, b)
        reopened = pw.CorrectionQueue(self.path)
        entries = reopened.entries()
        self.assertEqual([row["sequence"] for row in entries], [1, 2])
        self.assertCountEqual([row["conversation"] for row in entries], ["atlas", "second"])
        for name, pair in [("atlas", replies[:2]), ("second", replies[2:])]:
            self.assertCountEqual([r["outcome"] for r in pair], ["recorded", "duplicate"])
            seq = reopened.status(name)["sequence"]
            self.assertEqual([r["sequence"] for r in pair], [seq, seq])
            self.assertEqual(
                entries[seq - 1],
                dict(sequence=seq, conversation=name, stage="short", selection="qa:4"),
            )

    def test_concurrent_show_all_then_conflicting_expanded_answers(self):
        show = _action("all")
        results = self.race(show, show)
        self.assertCountEqual([r["outcome"] for r in results], ["expanded", "duplicate"])
        self.assertEqual(self.queue.entries(), [])
        actions = [_action(x, stage="expanded") for x in ("qa:2", None)]
        replies = self.race(*actions)
        self.assertEqual(replies.count(None), 1)
        winner = 1 - replies.index(None)
        self.assertEqual(replies[winner]["outcome"], "recorded")
        reopened = pw.CorrectionQueue(self.path)
        with self.assertRaises(pw.WireError):
            _deliver(reopened, actions[1 - winner])
        self.assertEqual(_deliver(reopened, actions[winner])["outcome"], "duplicate")
        self.assertEqual(
            reopened.entries(),
            [
                dict(
                    sequence=1, conversation="atlas", stage="expanded", selection=actions[winner][1]
                )
            ],
        )

    def test_show_all_and_direct_answer_cannot_both_win(self):
        show, direct = _action("all"), _action("qa:5")
        expanded, recorded = self.race(show, direct)
        reopened = pw.CorrectionQueue(self.path)
        if expanded is None:
            self.assertEqual(recorded["outcome"], "recorded")
            with self.assertRaises(pw.WireError):
                _deliver(reopened, show)
            stage, selection = "short", "qa:5"
        else:
            self.assertIsNone(recorded)
            self.assertEqual(expanded["outcome"], "expanded")
            self.assertEqual(reopened.entries(), [])
            with self.assertRaises(pw.WireError):
                _deliver(reopened, direct)
            stage, selection = "expanded", "qa:2"
            self.assertEqual(
                _deliver(reopened, _action(selection, stage=stage))["outcome"], "recorded"
            )
        self.assertEqual(
            reopened.entries(),
            [dict(sequence=1, conversation="atlas", stage=stage, selection=selection)],
        )

    def test_waiting_answer_observes_renewal_after_lock_handoff(self):
        barrier = _SPAWN.Barrier(2)
        renewal = _SPAWN.Event()
        # The child starts with a valid grant. Hold the writer lock until
        # the child reaches its transaction boundary and permission changes.
        worker = self.launch(_action("qa:4"), barrier, renewal=renewal)
        with self.queue._transaction(write=True):
            barrier.wait(timeout=15)
            renewal.set()
        reply, samples = self.finish(*worker)
        self.assertIsNone(reply)
        self.assertEqual(set(samples), {2})
        self.assertEqual(self.queue.status("atlas"), dict(stage="short", sequence=None))
        self.assertEqual(self.queue.entries(), [])

    def test_crash_windows_at_both_stages_and_delayed_retries(self):
        show = _action("all")
        final = _action("qa:2", stage="expanded")
        for action, stage, next_stage, seq in [
            (show, "short", "expanded", None),
            (final, "expanded", "recorded", 1),
        ]:
            for when, code in (("before", 71), ("after", 72)):
                worker = self.start(action, crash=when)
                worker.join(timeout=20)
                self.assertEqual(worker.exitcode, code)
                reopened = pw.CorrectionQueue(self.path)
                if when == "before":
                    self.assertEqual(reopened.status("atlas"), dict(stage=stage, sequence=None))
                    self.assertEqual(reopened.entries(), [])
                else:
                    self.assertEqual(reopened.status("atlas"), dict(stage=next_stage, sequence=seq))
                    self.assertEqual(
                        _deliver(reopened, action),
                        dict(**action[2], outcome="duplicate", sequence=seq),
                    )
        self.register("atlas")
        self.assertEqual(_deliver(self.queue, show)["outcome"], "duplicate")
        self.assertEqual(self.queue.status("atlas"), dict(stage="recorded", sequence=1))
        self.assertEqual(
            self.queue.entries(),
            [dict(sequence=1, conversation="atlas", stage="expanded", selection="qa:2")],
        )
