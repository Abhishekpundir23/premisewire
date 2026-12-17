"""Node and Python share one authority for confirmations of actual displays."""

import json
import shutil
import sqlite3
import subprocess
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical
from premisewire.observer import RunObserver, build_feed
from premisewire.pilot_demo import _capture
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_START = r"""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { confirmDisplay } from './integrations/node/review-desk.mjs';

const path = process.argv[1];
const host = JSON.parse(readFileSync(0, 'utf8'));
const confirm = (options = host) => confirmDisplay(path, options);
"""
_FIRST = _capture(74001, "d" * 40, 84101, 1, "success", "success", "success")
_NEXT = _capture(74001, "d" * 40, 84101, 2, "success", "failure", "success")


def _feed(*samples, case="desk"):
    return build_feed(case_id=case, samples=list(samples))


def _note(key, *, case="desk"):
    first = _feed(_FIRST, case=case)
    opening = dict(case=case, revision=1, fingerprint=_FIRST["fingerprint"], digest=first["digest"])
    return dict(
        id=key,
        instance="original",
        version=1,
        opening=opening,
        baseline=opening["fingerprint"],
        select="status",
        grant="status",
        confirmed="status",
    )


def _host(rows, *, reviewer="alice", case="desk"):
    return dict(
        caseId=case, reviewer=reviewer, shown=[dict(id=r["id"], ticket=r["ticket"]) for r in rows]
    )


def _supported():
    return (
        _NODE
        and not subprocess.run(
            [_NODE, "--input-type=module", "-e", "import 'node:sqlite'"],
            capture_output=True,
            timeout=10,
        ).returncode
    )


@unittest.skipUnless(_supported(), "requires node:sqlite")
class ReviewDeskNode(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "release #1 % ?.sqlite"
        TrackedTurnStore.create(self.path)
        self.observer = RunObserver(self.path)
        self.desk = ReviewDesk(self.path)
        self.feed = _feed(_FIRST, _NEXT)
        self.publish(self.feed)
        self.notes = [_note("brief"), _note("qa")]

    def publish(self, feed):
        self.observer.apply(feed, case_id=feed["case"], expected=feed["digest"])

    def prepare(self, notes=None, *, feed=None, reviewer="alice"):
        target = self.feed if feed is None else feed
        return self.desk.prepare(
            target,
            case_id=target["case"],
            reviewer=reviewer,
            expected=target["digest"],
            notes=self.notes if notes is None else notes,
        )

    def python(self, host):
        return self.desk.confirm(
            case_id=host["caseId"], reviewer=host["reviewer"], shown=host["shown"]
        )

    def node(self, host, script="console.log(JSON.stringify(confirm()))", *, path=None):
        run = subprocess.run(
            [
                _NODE,
                "--no-warnings",
                "--input-type=module",
                "-e",
                _START + script,
                path or self.path,
            ],
            cwd=_ROOT,
            text=True,
            input=canonical(host),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        if run.stdout:
            return json.loads(run.stdout)

    def test_partial_display_and_retries_in_both_directions(self):
        first, second = self.prepare()
        self.assertEqual(self.node(_host([second])), [dict(id="qa", outcome="saved")])
        self.assertEqual([r["attention"] for r in self.prepare()], ["new", "open"])
        self.assertEqual(
            self.python(_host([second, first])),
            [dict(id="qa", outcome="duplicate"), dict(id="brief", outcome="saved")],
        )
        self.assertEqual(
            self.node(_host([first, second])),
            [dict(id="brief", outcome="duplicate"), dict(id="qa", outcome="duplicate")],
        )
        self.assertEqual([r["attention"] for r in self.prepare()], ["open", "open"])

    def test_wrong_scope_or_late_bad_row_rolls_back_the_whole_call(self):
        a, b = self.prepare()
        other = self.prepare(reviewer="bob")
        branch = _feed(_FIRST, _NEXT, case="other")
        self.publish(branch)
        foreign = self.prepare([_note("brief", case="other")], feed=branch)
        invalid = [
            _host([a], reviewer="bob"),
            _host([a], case="other"),
            _host([a, other[1]]),
            _host([b, foreign[0]]),
            _host([a, b | dict(ticket=a["ticket"])]),
        ]
        self.node(invalid, "for (const options of host) assert.throws(() => confirm(options));")
        self.assertEqual(self.prepare(), [a, b])
        self.assertEqual(self.prepare(reviewer="bob"), other)
        self.assertEqual(self.prepare([_note("brief", case="other")], feed=branch), foreign)

    def test_same_head_replacement_and_revoked_access_invalidate_old_tickets(self):
        previous = self.prepare()
        self.python(_host(previous[:1]))
        revised = [
            self.notes[0] | dict(instance="replacement", version=2),
            self.notes[1] | dict(grant="none", version=2),
        ]
        current = self.prepare(revised)
        self.assertEqual([r["attention"] for r in current], ["new", "new"])
        self.assertEqual(current[1]["reason"], "denied")
        self.node(
            _host(previous),
            "for (const row of host.shown) assert.throws(() => confirm({...host,shown:[row]}));",
        )
        self.assertEqual(self.prepare(revised), current)
        self.assertEqual([r["outcome"] for r in self.node(_host(current))], ["saved"] * 2)
        self.assertEqual([r["attention"] for r in self.prepare(revised)], ["open", "open"])
        revised[1].update(grant="status", version=3)
        self.assertEqual([r["attention"] for r in self.prepare(revised)], ["open", "new"])

    def test_cross_language_checkpoint_for_every_access_combination(self):
        fields = ["status", "receipt", "both"]
        notes = [
            _note(f"n-{i}") | dict(select=select, grant=grant, confirmed=confirmed)
            for i, (select, grant, confirmed) in enumerate(
                product(fields, [*fields, "none"], [*fields, None])
            )
        ]
        rows = self.prepare(notes)
        self.assertEqual(
            {r["reason"] for r in rows}, {"denied", "mismatch", "unconfirmed", "changed"}
        )
        host = _host(rows)
        self.assertEqual([r["outcome"] for r in self.node(host)], ["saved"] * 48)
        self.assertEqual([r["outcome"] for r in self.python(host)], ["duplicate"] * 48)
        self.assertEqual([r["attention"] for r in self.prepare(notes)], ["open"] * 48)

    def test_new_publication_rejects_delayed_receipts_even_when_fingerprint_returns(self):
        prior = self.prepare()
        self.python(_host(prior[:1]))
        gap = _feed(_FIRST, _NEXT, None)
        self.publish(gap)
        verify = (
            "for (const row of host.shown) assert.throws(() => confirm({...host, shown:[row]}));"
        )
        self.node(_host(prior), verify)
        offline = self.prepare(feed=gap)
        self.assertEqual([r["action"] for r in offline], ["wait", "wait"])
        self.assertEqual([r["outcome"] for r in self.node(_host(offline))], ["saved", "saved"])
        back = _feed(_FIRST, _NEXT, None, _NEXT)
        self.publish(back)
        self.node(_host([prior[0], *offline]), verify)
        with self.assertRaises(WireError):
            self.python(_host(offline))
        self.assertEqual([r["attention"] for r in self.prepare(feed=back)], ["new", "new"])

    def test_input_shape_maximum_and_nonexistent_store(self):
        rows = self.prepare([_note(f"item-{i}") for i in range(256)])
        host = _host(rows)
        missing = self.path.with_name("missing #.db")
        self.node(host, "assert.throws(() => confirm());", path=missing)
        self.assertFalse(missing.exists())
        result = self.node(
            host,
            r"""
            const row = host.shown[0];
            const bad = [null,{},[],[row,row],Array(1),[{...row,ticket:'0'.repeat(63)}],
              [{...row,id:'x.'}],[{...row,id:1}],[{...row,extra:true}], [{...row,[Symbol()]:null}],
              [...host.shown,{...row,id:'last'}], Object.assign([row],{side:true})];
            for (const shown of bad) assert.throws(() => confirm({...host,shown}));
            for (const options of [null, {}, {...host,reviewer:'Alice'}, {...host,caseId:[]},
                                  {...host,other:0}]) assert.throws(() => confirm(options));
            const raw = JSON.stringify(host);
            const result = confirm();
            assert.equal(JSON.stringify(host),raw);
            console.log(JSON.stringify(result));
        """,
        )
        self.assertEqual(result, [dict(id=r["id"], outcome="saved") for r in rows])

    def test_conflicting_stored_checkpoint_or_published_head_cannot_advance_display(self):
        rows = self.prepare()
        changes = [
            ("UPDATE heads SET revision=1 WHERE case_id='desk'", "heads", "revision"),
            (
                "UPDATE observer_streams SET pins='[]' WHERE case_id='desk'",
                "observer_streams",
                "pins",
            ),
            (
                "UPDATE review_displays SET pending='{}' WHERE note_id='qa'",
                "review_displays",
                "pending",
            ),
            ("UPDATE review_displays SET note='{}' WHERE note_id='qa'", "review_displays", "note"),
        ]
        with closing(sqlite3.connect(self.path)) as db:
            for sql, table, column in changes:
                where = "note_id='qa'" if table == "review_displays" else "case_id='desk'"
                with self.subTest(column=column):
                    before = db.execute(f"SELECT {column} FROM {table} WHERE {where}").fetchone()[0]
                    with db:
                        db.execute(sql)
                    self.node(_host(rows), "assert.throws(() => confirm());")
                    with db:
                        db.execute(f"UPDATE {table} SET {column}=? WHERE {where}", (before,))
                    self.assertEqual(self.prepare(), rows)

    def test_reject_contradictory_opening_or_late_baseline_even_with_matching_tag(self):
        host = _host(self.prepare())
        note = self.notes[-1]
        with closing(sqlite3.connect(self.path)) as db:
            for change in [
                dict(opening=note["opening"] | dict(digest="a" * 64)),
                dict(opening=note["opening"] | dict(fingerprint="b" * 64)),
                dict(baseline=_NEXT["fingerprint"]),
            ]:
                modified = note | change
                digest = self.feed["digest"]
                data = [
                    "premisewire/review-display/1",
                    modified["id"],
                    modified["instance"],
                    modified["opening"],
                    modified["baseline"],
                    "status",
                    "status",
                    "status",
                    2,
                    digest,
                ]
                tag = sha256(canonical(data).encode()).hexdigest()
                pending = dict(
                    tag=tag, grant="status", confirmed="status", revision=2, digest=digest
                )
                with db:
                    db.execute(
                        "UPDATE review_displays SET note=?,pending=? WHERE note_id='qa'",
                        (canonical(modified), canonical(pending)),
                    )
                self.node(host, "assert.throws(() => confirm());")
                with self.assertRaises(WireError):
                    self.python(host)
                self.assertEqual(
                    db.execute("SELECT SUM(confirmed) FROM review_displays").fetchone()[0], 0
                )

    def test_simultaneous_workers_save_the_entire_queue_once(self):
        rows = self.prepare()
        host = _host(rows)
        # Start the two Node workers behind a barrier before racing Python.
        script = r"""
            import {readSync} from 'node:fs';
            import {confirmDisplay} from './integrations/node/review-desk.mjs';
            const [store,raw] = process.argv.slice(1);
            console.log("ready");
            if (readSync(0,Buffer.alloc(1),0,1,null) !== 1) throw Error("missing start");
            console.log(JSON.stringify(confirmDisplay(store,JSON.parse(raw))));
        """
        with ThreadPoolExecutor(max_workers=2) as pool:
            workers = []
            try:
                for _ in range(2):
                    worker = subprocess.Popen(
                        [
                            _NODE,
                            "--no-warnings",
                            "--input-type=module",
                            "-e",
                            script,
                            self.path,
                            canonical(host),
                        ],
                        cwd=_ROOT,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                    )
                    workers.append(worker)
                    self.assertEqual(
                        pool.submit(worker.stdout.readline).result(timeout=15), b"ready\n"
                    )
                for worker in workers:
                    worker.stdin.write(b".")
                    worker.stdin.flush()
                results = [self.python(host)]
                for worker in workers:
                    self.assertEqual(worker.wait(timeout=15), 0)
                    results.append(json.loads(worker.stdout.read()))
            finally:
                for worker in workers:
                    if worker.poll() is None:
                        worker.kill()
                    worker.wait(timeout=5)
                    worker.stdin.close()
                    worker.stdout.close()
        self.assertEqual(
            Counter(tuple(r["outcome"] for r in result) for result in results),
            {("saved", "saved"): 1, ("duplicate", "duplicate"): 2},
        )
        self.assertEqual([r["attention"] for r in self.prepare()], ["open", "open"])
