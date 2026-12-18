"""Replay the synthetic review study through actual local LangGraph interrupts.

LangGraph supplies the pause, checkpoint and resume for every path. We choose
what the application puts in the draft and how it checks a resumed request.
The local guard, references and template share PremiseWire evidence checks.
The naive copy path illustrates the consequences of skipping a local check.

From the private checkout, provision an isolated Python 3.12 environment with
langgraph==1.3.4 and langgraph-checkpoint==4.4.1 from PyPI. Run
python -BI integrations/langgraph/replay.py
with an empty environment. The graph uses InMemorySaver. Deliveries go to a
local test collector after resume. No model, remote service or deployment.

https://docs.langchain.com/oss/python/langgraph/interrupts
https://docs.langchain.com/oss/python/langgraph/persistence
"""

# Activate the offline guard before importing either library.
import os
import re
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypedDict

network_attempts = []


def offline(event, args):
    if event in {
        "socket.connect",
        "socket.sendto",
        "socket.sendmsg",
        "socket.getaddrinfo",
        "socket.gethostbyname",
        "socket.gethostbyaddr",
        "socket.getnameinfo",
        "http.client.connect",
        "urllib.Request",
        "subprocess.Popen",
    }:
        network_attempts.append(event)
        raise RuntimeError("Local replay only")


class State(TypedDict):
    draft: str


def paused_graph(saver, receiver=None):
    """No report, host path, tickets or delivery callback in graph channels."""

    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt

    def wait_for_host(state):
        go = interrupt("continue")
        assert go is True and receiver is not None
        receiver(state["draft"])
        return {}

    flow = StateGraph(State)
    flow.add_node("wait", wait_for_host)
    flow.add_edge(START, "wait")
    flow.add_edge("wait", END)
    return flow.compile(checkpointer=saver)


def deliver(method, draft, slots, host):
    from premisewire import WireError, canonical
    from premisewire.protocol import decode
    from premisewire.review_refs import resolve_review_refs, review_values

    # The application selects its own resume policy. LangGraph runs all four.
    if method == "copy":
        return decode(draft)
    try:
        if method == "refs":
            return resolve_review_refs(draft, slots, **host)
        fresh = review_values(slots, **host)
        if method == "checked" and canonical(fresh) != draft:
            return None
        return fresh
    except WireError:
        return None


def drafts(case, sender):
    from experiments import review_refs as study
    from premisewire import canonical

    # Use the same typed answers and independent tokens as the non-graph trial.
    origin, refs = study._offers(sender)
    selection = case.draft or case.request
    values = [origin[key] for key in selection]
    handles = [refs[key] for key in selection]
    if case.id == "miswritten":
        values[1] = dict(values[1], after=True)
        ref = handles[1]
        handles[1] = ref[:3] + ("B" if ref[3] == "A" else "A") + ref[4:]
    return dict(
        copy=canonical(values), checked=canonical(values), refs=canonical(handles), template=""
    )


def inspect_pause(state, draft):
    from premisewire.protocol import decode

    assert state.next == ("wait",) and state.values == dict(draft=draft)
    (prompt,) = state.interrupts
    assert prompt.value == "continue"
    items = decode(state.values["draft"]) if draft else []
    for item in items:
        if type(item) is str:
            assert re.fullmatch(r"r1\.[a-zA-Z0-9_-]{43}", item)
        else:
            assert set(item) == {"id", "field", "revision", "after", "now"}
    return sum(type(x) is dict and "after" in x for x in items)


def inspect_history(saver, config, draft):
    # Inspect the actual saved channels and pending writes, including after resume.
    # Checkpointer bookkeeping and the constant prompt/Boolean reply are expected.
    records = list(saver.list(config))
    assert len(records) >= 2
    for record in records:
        channels = record.checkpoint["channel_values"]
        assert set(channels) <= {"draft", "__start__", "branch:to:wait"}
        if "__start__" in channels:
            assert channels["__start__"] == dict(draft=draft)
        if "draft" in channels:
            assert channels["draft"] == draft
        assert channels.get("branch:to:wait") is None
        for _, channel, item in record.pending_writes:
            if channel == "draft":
                assert item == draft
            elif channel == "__interrupt__":
                assert len(item) == 1 and item[0].value == "continue"
            elif channel == "__resume__":
                assert item is True or item == [True]
            else:
                assert channel in ("branch:to:wait", "__no_writes__") and item is None
    return len(records)


def run(root):
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import Command

    from experiments import review_refs as study
    from premisewire import __version__, canonical

    # Cross-check policy outcomes against the separate deterministic study.
    expected = {r["id"]: r for r in study.benchmark(details=True)["details"]}
    details = []
    totals = {
        name: Counter(
            correct=0,
            wrong=0,
            withheld_valid=0,
            withheld_invalid=0,
            draft_bytes=0,
            pauses_with_answers=0,
            cells_in_pauses=0,
        )
        for name in ("copy", "checked", "refs", "template")
    }
    checkpoints = 0
    for index, case in enumerate(study._CASES):
        work = root / str(index)
        work.mkdir(mode=0o700)
        mira, notes = study._setup(work / "mira")
        sender = study._setup(work / "jo", "jo")[0] if case.id == "other_reviewer" else mira
        slots = [study._slot(k) for k in case.request]
        source = study._answers(mira)
        gold = None if case.id in study._BLOCKED else [source[k] for k in case.request]
        assert canonical(gold) == canonical(expected[case.id]["expected"])
        paused = {}
        for method, draft in drafts(case, sender).items():
            saver = InMemorySaver()
            config = {"configurable": {"thread_id": str(len(paused) + 1)}}
            app = paused_graph(saver)
            response = app.invoke({"draft": draft}, config)
            assert len(response["__interrupt__"]) == 1
            saved = app.get_state(config)
            cells = inspect_pause(saved, draft)
            assert bool(cells) == (method in ("copy", "checked"))
            totals[method].update(
                draft_bytes=len(draft.encode()),
                pauses_with_answers=int(cells > 0),
                cells_in_pauses=cells,
            )
            paused[method] = saver, config, draft
        assert len(paused) == 4

        # Apply the same change only after every application has paused.
        if case.id in study._BLOCKED:
            study._change(case.id, mira, notes)
        elif case.id == "replacement":
            mira, _ = study._setup(work / "new")
            assert canonical(source) == canonical(study._answers(mira))

        outcomes = {}
        for method, (saver, config, draft) in paused.items():
            delivered = []

            def receiver(
                saved_draft, *, policy=method, result=delivered, selection=slots, host=mira
            ):
                result.append(deliver(policy, saved_draft, selection, host))

            # Recompile with the original checkpointer and resume solely via a Boolean.
            app = paused_graph(saver, receiver)
            assert app.invoke(Command(resume=True), config) == {"draft": draft}
            resumed = app.get_state(config)
            assert not resumed.next and not resumed.interrupts
            assert resumed.values == {"draft": draft}
            checkpoints += inspect_history(saver, config, draft)
            (result,) = delivered
            baseline = expected[case.id]["methods"][method]
            assert canonical(result) == canonical(baseline["released"])
            if result is None:
                score = "withheld_valid" if baseline["draft_valid"] else "withheld_invalid"
            else:
                score = "correct" if canonical(result) == canonical(gold) else "wrong"
            assert baseline["outcome"] == score and baseline["bytes"] == len(draft.encode())
            outcomes[method] = score
            totals[method][score] += 1
        details.append(dict(case=case.id, outcomes=outcomes))
    assert len(details) == 19 and not network_attempts
    return dict(
        cases=len(details),
        interruptions=len(details) * 4,
        resumptions=len(details) * 4,
        checkpoints_inspected=checkpoints,
        blocked_network_or_subprocess_attempts=len(network_attempts),
        checkpointer="InMemorySaver",
        python=sys.version.split()[0],
        premisewire=__version__,
        langgraph=version("langgraph"),
        langgraph_checkpoint=version("langgraph-checkpoint"),
        methods=totals,
        details=details,
    )


def configure(guard=offline):
    """Install the experiment guard before importing the optional dependencies."""
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        raise RuntimeError("Run with python -BI and assertions enabled")
    assert version("langgraph") == "1.3.4"
    assert version("langgraph-checkpoint") == "4.4.1"
    assert not any(name.endswith("API_KEY") for name in os.environ)
    for name in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
        os.environ[name] = "false"

    sys.addaudithook(guard)
    repo = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(repo / "src"), str(repo)]


if __name__ == "__main__":
    configure()
    from premisewire import canonical

    with TemporaryDirectory(prefix="refs-langgraph-") as tmp:
        print(canonical(run(Path(tmp))))
