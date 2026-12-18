"""Cold restart study using a LangGraph SQLite file per application policy.

The local coordinator owns the synthetic desks and an independent answer key.
Only drafts go to the writer. Only receiver configuration goes to its successor.
See README.md for the pinned environment and execution command.
"""

import os
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import ExitStack, closing
from importlib.metadata import version
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

METHODS = ("copy", "checked", "refs", "template")
CHILD = [sys.executable, "-BI", str(Path(__file__).resolve())]


def coordinator_guard(event, args):
    if event == "subprocess.Popen" and args[1] in (CHILD + ["pause"], CHILD + ["resume"]):
        return
    replay.offline(event, args)


def worker(root, phase, inputs):
    # Pass trusted configuration over a pipe, never via workflow state or filenames.
    started = perf_counter_ns()
    output = subprocess.check_output(
        [*CHILD, phase],
        cwd=root,
        env={key: str(root) for key in ("HOME", "TMPDIR")},
        input=canonical(inputs).encode(),
        timeout=90,
    )
    elapsed = (perf_counter_ns() - started) // 1000
    return decode(output), elapsed


def config(index):
    return {"configurable": {"thread_id": str(index)}}


def pause(savers, drafts):
    for method, saver in savers.items():
        app = replay.paused_graph(saver)
        for index, row in enumerate(drafts):
            result = app.invoke({"draft": row[method]}, config(index))
            assert len(result["__interrupt__"]) == 1
    return len(drafts) * len(savers)


def resume(savers, requests):
    from langgraph.types import Command

    # Rotate which policy goes first. Time only invocation, including the check.
    results = []
    for index, request in enumerate(requests):
        offset = index % len(METHODS)
        answers = {}
        for method in METHODS[offset:] + METHODS[:offset]:
            delivered = []

            def receiver(draft, *, policy=method, target=delivered, selection=request):
                target.append(replay.deliver(policy, draft, **selection))

            app = replay.paused_graph(savers[method], receiver)
            start = perf_counter_ns()
            app.invoke(Command(resume=True), config(index))
            elapsed = (perf_counter_ns() - start) // 1000
            (report,) = delivered
            answers[method] = dict(report=report, us=elapsed)
        results.append(answers)
    return results


def run_worker(phase):
    data = decode(sys.stdin.buffer.read())
    with ExitStack() as stack:
        savers = {}
        for method in METHODS:
            path = Path(method + ".sqlite")
            assert path.exists() == (phase == "resume")
            savers[method] = stack.enter_context(SqliteSaver.from_conn_string(str(path)))
        return {"pause": pause, "resume": resume}[phase](savers, data)


def inspect_file(path, drafts, private, *, paused):
    # The writer or receiver has exited. Reopen the committed rows read-only.
    assert path.is_file()
    files = [p for p in path.parent.glob(path.name + "*") if p.is_file()]
    disk_bytes = sum(f.stat().st_size for f in files)
    for f in files:
        data = f.read_bytes()
        assert not any(marker in data for marker in private)
    stats = Counter(cells=0, stored_cells=0, stored_draft_bytes=0)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        saver = SqliteSaver(db)
        app = replay.paused_graph(saver)
        for i, (case, draft) in enumerate(zip(study._CASES, drafts, strict=True)):
            state = app.get_state(config(i))
            if paused:
                cells = replay.inspect_pause(state, draft)
            else:
                assert state.values == {"draft": draft} and not state.next and not state.interrupts
                cells = sum(isinstance(item, dict) for item in decode(draft)) if draft else 0
            history = replay.inspect_history(saver, config(i), draft)
            blobs = []
            for payload, metadata in db.execute(
                "SELECT checkpoint, metadata FROM checkpoints WHERE thread_id=? ORDER BY checkpoint_id",
                (str(i),),
            ):
                step = len(blobs) - 1
                assert decode(metadata) == dict(
                    source="input" if step == -1 else "loop", step=step, parents={}
                )
                blobs.append(payload)
                stats["payload_bytes"] += len(metadata)
            assert len(blobs) == history == (2 if paused else 3)
            writes = [
                value
                for (value,) in db.execute("SELECT value FROM writes WHERE thread_id=?", (str(i),))
            ]
            assert len(writes) == (3 if paused else 6)
            # Count exact contiguous draft strings in serialized logical values.
            # One at graph input, one per later checkpoint and one pending write.
            copies = sum(b.count(draft.encode()) for b in blobs + writes) if draft else 0
            assert copies == (history + 1 if draft else 0)
            stats.update(
                checkpoints=history,
                writes=len(writes),
                cells=cells,
                stored_cells=cells * copies,
                unavailable_stored_cells=cells * copies if case.id in study._BLOCKED else 0,
                stored_draft_bytes=copies * len(draft.encode()),
                payload_bytes=sum(map(len, blobs + writes)),
            )
        assert db.execute("SELECT count(*) FROM checkpoints").fetchone()[0] == stats["checkpoints"]
        assert db.execute("SELECT count(*) FROM writes").fetchone()[0] == stats["writes"]
    return dict(stats, disk_bytes=disk_bytes)


def inspect(root, drafts, *, paused):
    # Scan for literal host markers in addition to checking decoded channels,
    # pending writes and the complete metadata of every checkpoint.
    markers = {str(root).encode(), b"reviewtool", b"pending.json", b"packets.json"}
    for pending in root.glob("*/*/pending.json"):
        markers.update(row["ticket"].encode() for row in decode(pending.read_bytes()))
        markers.add((pending.parent / "expected.txt").read_bytes().strip())
    assert len(markers) > len(drafts)
    return {
        k: inspect_file(root / (k + ".sqlite"), [row[k] for row in drafts], markers, paused=paused)
        for k in METHODS
    }


def run(root):
    baseline = study.benchmark(details=True)
    desks = []
    drafts = []
    for case in study._CASES:
        folder = root / case.id
        folder.mkdir()
        mira, notes = study._setup(folder / "mira")
        sender = study._setup(folder / "jo", "jo")[0] if case.id == "other_reviewer" else mira
        desks.append((mira, notes))
        drafts.append(replay.drafts(case, sender))

    count, _ = worker(root, "pause", drafts)
    assert count == len(drafts) * len(METHODS) == 76
    before = inspect(root, drafts, paused=True)

    # No worker runs while publication, queue and permission changes happen.
    requests = []
    for case, (host, notes) in zip(study._CASES, desks, strict=True):
        if case.id in study._BLOCKED:
            study._change(case.id, host, notes)
        elif case.id == "replacement":
            old = host
            host, _ = study._setup(root / case.id / "new")
            assert canonical(study._answers(old)) == canonical(study._answers(host))
        requests.append(
            dict(
                host={k: str(v) for k, v in host.items()},
                slots=[study._slot(label) for label in case.request],
            )
        )

    received, process_us = worker(root, "resume", requests)
    after = inspect(root, drafts, paused=False)
    methods = {}
    for method in METHODS:
        scores = Counter(
            correct=0, wrong=0, withheld_valid=0, withheld_invalid=0, unavailable_sent=0
        )
        timings = []
        outcomes = []
        for key, row in zip(baseline["details"], received, strict=True):
            report = row[method]["report"]
            expected = key["methods"][method]
            assert canonical(report) == canonical(expected["released"])
            if report is None:
                score = "withheld_valid" if expected["draft_valid"] else "withheld_invalid"
            else:
                score = "correct" if canonical(report) == canonical(key["expected"]) else "wrong"
                scores["unavailable_sent"] += int(key["expected"] is None)
            assert score == expected["outcome"]
            scores[score] += 1
            timings.append(row[method]["us"])
            outcomes.append(score)
        assert not scores["withheld_valid"]
        if method != "copy":
            assert not scores["wrong"]
        assert (
            before[method]["cells"]
            == after[method]["cells"]
            == (34 if method in ("copy", "checked") else 0)
        )
        methods[method] = dict(
            scores,
            paused=before[method],
            completed=after[method],
            draft_bytes=sum(len(row[method].encode()) for row in drafts),
            median_invoke_us=median(timings),
            invoke_us=timings,
            outcomes=outcomes,
        )
    return dict(
        cases=[c.id for c in study._CASES],
        interruptions=count,
        resumptions=len(received) * len(METHODS),
        receiver_process_us=process_us,
        methods=methods,
        python=sys.version.split()[0],
        premisewire=__version__,
        langgraph=version("langgraph"),
        sqlite=sqlite3.sqlite_version,
        langgraph_checkpoint=version("langgraph-checkpoint"),
        langgraph_checkpoint_sqlite=version("langgraph-checkpoint-sqlite"),
    )


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from integrations.langgraph import replay

    os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"
    replay.configure(coordinator_guard if len(sys.argv) == 1 else replay.offline)
    assert version("langgraph-checkpoint-sqlite") == "3.2.0"
    from langgraph.checkpoint.sqlite import SqliteSaver

    from experiments import review_refs as study
    from premisewire import __version__, canonical
    from premisewire.protocol import decode

    if len(sys.argv) == 1:
        with TemporaryDirectory(prefix="lg-restart-") as tmp:
            result = run(Path(tmp).resolve())
    else:
        assert len(sys.argv) == 2 and sys.argv[1] in ("pause", "resume")
        assert Path.cwd().name.startswith("lg-restart-")
        result = run_worker(sys.argv[1])
    assert not replay.network_attempts
    print(canonical(result))
