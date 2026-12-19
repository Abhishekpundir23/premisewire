"""Check published decisions in a reopened LangGraph SQLite workflow.

Use Python 3.12, langgraph 1.3.4, langgraph-checkpoint 4.4.1,
langgraph-checkpoint-sqlite 3.2.0 and Node.js 22+. See visibility.md.
"""

import os
import subprocess
import sys
from collections import Counter
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypedDict

NODE_SCRIPT = """
import {readFileSync} from "node:fs";
import {verifyVisibility} from "./integrations/node/visibility.mjs";
const rows=JSON.parse(readFileSync(0,"utf8"));
for (const [host,report,other] of rows){
  verifyVisibility(report,host);
  if(other!==null){
    let refused=false;
    try{verifyVisibility(other,host)}catch{refused=true;}
    if(!refused)throw Error("Accepted another publication history");
  }
}
console.log(rows.length)
"""


class Session(TypedDict, total=False):
    case: str
    previous: list[str]
    arriving: list[str]
    decision: dict


def build(db, fixtures):
    def decide(state):
        policy, goal, index = fixtures[state["case"]]
        seen = state.get("previous", []) + state["arriving"]
        result = _record(policy, goal, [index[k] for k in seen])
        return {"previous": seen, "decision": result}

    flow = StateGraph(Session)
    flow.add_node("publish", decide)
    flow.add_edge(START, "publish")
    flow.add_edge("publish", END)
    return flow.compile(checkpointer=db)


def compare(path):
    work = []
    peer = []
    fixtures = {}
    stats = Counter()
    for key, policy, events, goal, _ in cases():
        fixtures[key] = (policy, goal, {e.id: e for e in events})
        for start, orders in windows(events):
            if not start:
                continue
            for order in orders:
                bounds = boundaries(pairs(order))
                args = ((policy, start), (policy, events), goal)
                config = {"configurable": {"thread_id": str(len(work))}}
                work.append((key, config, args, bounds))
    assert len(work) == 1222
    with SqliteSaver.from_conn_string(str(path)) as db:
        graph = build(db, fixtures)
        for key, config, args, bounds in work:
            initial = [e.id for e in args[0][1]]
            for ids in [initial] + [g["events"] for g in bounds]:
                result = graph.invoke({"case": key, "arriving": ids}, config, durability="sync")
                assert "decision" in result
                stats["publications"] += 1
    # Reopen the on-disk checkpoint store. Rebuild the graph. Infer only the
    # published views from finished graph invocations, ignoring internal writes.
    with SqliteSaver.from_conn_string(str(path)) as db:
        graph = build(db, fixtures)
        for key, config, args, bounds in work:
            history = list(graph.get_state_history(config))
            stats["checkpoints"] += len(history)
            published = [
                s.values for s in reversed(history) if not s.next and "decision" in s.values
            ]
            assert len(published) == len(bounds) + 1
            start = [e.id for e in args[0][1]]
            assert published[0]["previous"] == start
            rebuilt = []
            for record in published[1:]:
                assert record["case"] == key and record["previous"][: len(start)] == start
                rebuilt.append({"kind": "commit", "events": record["previous"][len(start) :]})
                start = record["previous"]
            assert rebuilt == bounds
            app = [s["decision"] for s in published]
            report = trace_visibility(*args, boundaries=rebuilt)
            checked = verify_visibility(*args, report, boundaries=bounds)
            states = [checked["before"]] + [s["status"] for s in checked["steps"]]
            assert states == [r["status"] for r in app]
            assert findings(app) == checked["findings"]
            before, after, goal = args
            trusted = dict(
                policy=asdict(after[0]),
                events=packet(*after)["events"],
                opening=cursor(*before),
                before_snapshot=digest(*before),
                after_snapshot=digest(*after),
                goal=goal,
                boundaries=bounds,
            )
            other = None
            singles = [
                dict(kind="commit", events=[eid]) for group in bounds for eid in group["events"]
            ]
            if singles != bounds:
                alternate = trace_visibility(*args, boundaries=singles)
                other = canonical(alternate)
                stats["same_findings_changed_grouping"] += int(
                    alternate["findings"] == checked["findings"]
                )
                try:
                    verify_visibility(*args, alternate, boundaries=bounds)
                except WireError:
                    stats["alternate_reports_rejected"] += 1
                else:
                    raise AssertionError("Accepted another publication history")
            peer.append([trusted, canonical(checked), other])
            stats["decisions_matched"] += len(states)
            stats["histories_matched"] += 1
            stats["findings_matched"] += len(checked["findings"])
            stats["workflow_log_bytes"] += len(canonical(app).encode())
            stats["visibility_report_bytes"] += len(canonical(report).encode())
    stats["agreed_node"] = int(
        subprocess.check_output(READER, cwd=repo, input=canonical(peer).encode(), timeout=60)
    )
    assert stats["agreed_node"] == len(work)
    assert stats["alternate_reports_rejected"] - stats["same_findings_changed_grouping"] == 501
    assert stats["publications"] == stats["decisions_matched"] == 3377
    return dict(
        versions={
            package: version(package)
            for package in ("langgraph", "langgraph-checkpoint", "langgraph-checkpoint-sqlite")
        },
        premisewire=__version__,
        cases=len(fixtures),
        totals=stats,
    )


def guard(event, args):
    if event == "subprocess.Popen" and args[1] == READER:
        return
    replay.offline(event, args)


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo))
    from integrations.langgraph import replay

    os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"
    READER = ["node", "--input-type=module", "-e", NODE_SCRIPT]
    replay.configure(guard)
    assert version("langgraph-checkpoint-sqlite") == "3.2.0"
    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.graph import END, START, StateGraph

    from experiments.changes.oracle import windows
    from experiments.changes.scenarios import cases
    from experiments.visibility.reference import _record, boundaries, findings, pairs
    from premisewire import (
        WireError,
        __version__,
        canonical,
        cursor,
        digest,
        packet,
        trace_visibility,
        verify_visibility,
    )

    with TemporaryDirectory() as d:
        result = compare(Path(d) / "graph.sqlite")
        assert not replay.network_attempts
        print(canonical(result))
