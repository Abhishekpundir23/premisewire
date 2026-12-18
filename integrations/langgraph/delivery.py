"""Compare three local delivery designs inside a replayed LangGraph node. Run in the pinned LangGraph environment with -BI.

Five interrupted nodes per policy. An arrival commits in the external desk,
then the worker exits before the node can return its completion to the graph.
"""

import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypedDict

REPO = Path(__file__).resolve().parents[2]
CHILD = [sys.executable, "-BI", str(Path(__file__).resolve())]
METHODS = ("append", "outbox", "delivery")
CASES = ("lost_reply", "revoked_late", "rerun_late", "confirmed_late", "deleted_late")


class State(TypedDict):
    request: str


def guard(event, args):
    if event == "subprocess.Popen" and args[1] in (CHILD + ["first"], CHILD + ["resume"]):
        return
    replay.offline(event, args)


def action(folder, name, request, retry):
    if name == "append":
        # Same file, independent host pin, selected fields, authority and answer verification.
        # This variant does not check a durable receipt or deduplicate its external append.
        files = study._files(folder)
        checkpoint = files.pop("checkpoint")
        try:
            result = resume_review_refs(
                checkpoint,
                (folder / "digest").read_text(),
                study._SLOTS,
                database=folder / "desk.db",
                expected=(folder / "expected.txt").read_text().strip(),
                **study._ROUTE,
                **files,
            )
        except WireError:
            return False
        assert result == study._GOLD
        with closing(sqlite3.connect(folder / "desk.db")) as db, db:
            db.execute("INSERT INTO witness VALUES ('append')")
        return True
    coordinator = study._reader(name, folder)
    receipt = coordinator.deliver(request, **study._files(folder))
    if retry:
        coordinator.acknowledge(request, receipt)
        assert coordinator.outbox() == []
        try:
            cells = coordinator.read(request, **study._files(folder))
        except WireError:
            return False
        assert cells == study._GOLD
    return True


def graph(folder, method, retry, save):
    from langgraph.graph import END, START, StateGraph

    calls = []

    def deliver(state):
        assert state == {"request": study._REQUEST}
        permitted = action(folder, method, state["request"], retry)
        if not retry:
            assert permitted and not replay.network_attempts
            os._exit(73)
        calls.append(permitted)
        return {}

    flow = StateGraph(State)
    flow.add_node("arrive", deliver)
    flow.add_edge(START, "arrive")
    flow.add_edge("arrive", END)
    return flow.compile(checkpointer=save), calls


def worker(retry):
    from langgraph.checkpoint.sqlite import SqliteSaver

    root = Path.cwd()
    assert root.name.startswith("pw-graph-delivery-")
    config = {"configurable": {"thread_id": "local"}}
    for case in CASES:
        for method in METHODS:
            if not retry and [case, method] != selection:
                continue
            folder = root / case
            file = folder / (method + ".sqlite")
            assert file.is_file() == retry
            with SqliteSaver.from_conn_string(str(file)) as saver:
                app, calls = graph(folder, method, retry, saver)
                if retry:
                    before = app.get_state(config)
                    assert before.next == ("arrive",)
                    assert before.values == {"request": study._REQUEST}
                app.invoke(
                    None if retry else {"request": study._REQUEST}, config, durability="sync"
                )
                assert retry and calls == [case == "lost_reply"]
                after = app.get_state(config)
                assert not after.next and after.values == {"request": study._REQUEST}
                app.invoke(None, config, durability="sync")
                assert calls == [case == "lost_reply"]
                print(canonical([case, method, calls[0]]), flush=True)


def launch(root, phase, task=None):
    run = subprocess.run(
        CHILD + [phase],
        input=canonical(task).encode(),
        cwd=root,
        env={"HOME": str(root), "TMPDIR": str(root)},
        capture_output=True,
        timeout=60,
    )
    assert run.returncode == (73 if phase == "first" else 0) and not run.stderr, (
        phase,
        task,
        run.returncode,
        run.stderr,
    )
    return run.stdout


def main(root):
    study._enqueue(root)
    for name in CASES:
        folder = root / name
        with closing(sqlite3.connect(folder / "desk.db")) as db:
            (pin,) = db.execute("SELECT digest FROM app_queue").fetchone()
        (folder / "digest").write_text(pin)
        for method in METHODS:
            assert launch(root, "first", [name, method]) == b""
        assert study._witness(folder) == dict.fromkeys(METHODS, 1)
        study._intervene(folder, next(c.between for c in study._CASES if c.name == name))
    rows = [decode(x) for x in launch(root, "resume").splitlines()]
    assert rows == [[case, m, case == "lost_reply"] for case in CASES for m in METHODS]
    commits = {}
    for case in CASES:
        commits[case] = dict(study._witness(root / case))
        assert commits[case] == dict(append=1 + int(case == "lost_reply"), delivery=1, outbox=1)
    return dict(
        langgraph=version("langgraph"),
        sqlite_saver=version("langgraph-checkpoint-sqlite"),
        premisewire=__version__,
        abrupt_exits=len(rows),
        resumed_nodes=len(rows),
        commitments=commits,
        reads_after_retry=rows,
        second_resume_calls=0,
    )


if __name__ == "__main__":
    sys.path.insert(0, str(REPO))
    from integrations.langgraph import replay

    os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"
    replay.configure(guard if len(sys.argv) == 1 else replay.offline)
    assert version("langgraph-checkpoint-sqlite") == "3.2.0"
    from experiments import delivery as study
    from premisewire import WireError, __version__, canonical
    from premisewire.protocol import decode
    from premisewire.review_checkpoint import resume_review_refs

    if len(sys.argv) == 1:
        with TemporaryDirectory(prefix="pw-graph-delivery-") as temp:
            print(canonical(main(Path(temp).resolve())))
    else:
        assert len(sys.argv) == 2 and sys.argv[1] in ("first", "resume")
        selection = decode(sys.stdin.buffer.read())
        worker(sys.argv[1] == "resume")
    assert not replay.network_attempts
