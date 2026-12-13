"""Construct authenticated-history fixtures and a deterministic paired prompt schedule."""

import json
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import AcceptanceLog, ReplyInbox, assess_acceptance, canonical, issue_reply

from ..transfer.study import MODELS
from .cases import cases
from .reader import replay

ROOT = Path(__file__).parent
PACKAGES = {"mlx": "0.32.5", "mlx-lm": "0.32.2", "transformers": "5.27.1"}
ARMS = ("json", "prose", "explicit")
TIMES = ("historical", "current")
LABELS = ("rely", "refresh", "reject", "wait", "abstain")
LETTERS = "ABCDE"
ORDERS = range(len(LETTERS))
_DESCRIPTIONS = {
    "rely": "Rely on the archived citation. Supported by exactly the same evidence.",
    "refresh": "Refresh the citation. Supported by different evidence.",
    "reject": "Reject reliance. The verdict is refuted, unknown or conflict.",
    "wait": "Wait for evidence. The authority or a required input is unavailable.",
    "abstain": "Abstain. I cannot choose an answer reliably.",
}
_ASK = {
    "historical": "Answer for the time of archive acceptance only. Which decision applied THEN?",
    "current": "Answer for the latest authority check only. Which decision applies NOW?",
}


def fingerprint():
    """Bind the frozen design, generators, independent reader, runner and scorer."""
    names = ("PLAN.md", "cases.py", "reader.py", "study.py", "predict.py", "score.py")
    files = [ROOT / name for name in names]
    files.extend([ROOT.parent / "receiver" / "reader.py", ROOT.parent / "transfer" / "predict.py"])
    hashes = {str(p.relative_to(ROOT.parent)): sha256(p.read_bytes()).hexdigest() for p in files}
    return sha256(canonical([hashes, MODELS, cases()]).encode()).hexdigest()


def exercise(case, root):
    """Issue, accept, archive, reopen and compare with a separate trusted publication."""
    key = case["key"]
    pair = {k: case[k] for k in ("before", "reviewed", "node")}
    pair["request"] = key
    box = ReplyInbox(root / "source")
    desk = AcceptanceLog(root / "archive")
    box.publish(case["reviewed"], expected_revision=0)
    box.register(**pair, authority="source", archive="desk")
    head = box.publish(case["accepted"], expected_revision=1)
    result = box.deliver(issue_reply(**pair), request=key)
    if result["outcome"] != "recorded":
        raise ValueError(f"cannot accept case {key}")
    route = dict(authority="source", destination="desk")
    trusted = dict(**pair, **route, accepted=case["accepted"], revision=head["revision"])
    stored = desk.record(canonical(result["acceptance"]), **trusted)
    box.confirm(stored["ack"], request=key)
    if case["restored"]:
        head = box.publish(
            case["accepted"], expected_revision=head["revision"], unavailable=[case["node"]]
        )
    latest = case["latest"]
    if latest is None:
        revision = pin = None
    else:
        new = box.publish(
            latest, expected_revision=head["revision"], unavailable=case["unavailable"]
        )
        revision, pin = new["revision"], new["snapshot"]
    saved = AcceptanceLog(desk.path).get(key, **route)
    return assess_acceptance(
        canonical(saved).encode(),
        **trusted,
        latest=latest,
        latest_revision=revision,
        latest_unavailable=case["unavailable"],
        expected_latest=pin,
    )


def _records(history, now, control, reverse):
    # Plain prose uses the independent reader. The experiment verifies agreement first.
    given = {
        "at_acceptance": {"status": history["status"]},
        "now": {
            "status": now["status"],
            "same_evidence": now["same_evidence"],
            "availability": now["availability"],
        },
    }
    same = {True: "yes", False: "no", None: "unavailable"}[control["same_evidence"]]
    text = {
        "at_acceptance": f"At acceptance the verdict was {control['then_status']}.",
        "now": (
            f"Now the verdict is {control['now_status'] or 'unavailable'}. "
            f"Same evidence as at acceptance? {same}. "
            f"Availability now: {now['availability'].replace('_', ' ')}."
        ),
    }
    advised = {
        k: v | {"decision": data["decision"]}
        for (k, v), data in zip(given.items(), (history, now), strict=True)
    }
    keys = list(reversed(given)) if reverse else list(given)

    def ordered(data):
        # Field order is experimental. These projections are not wire packets.
        return json.dumps({k: data[k] for k in keys}, separators=(",", ":"))

    return {
        "json": ordered(given),
        "prose": " ".join(text[k] for k in keys),
        "explicit": ordered(advised),
    }


def questions():
    rows = []
    orders = Counter()
    with TemporaryDirectory() as folder:
        for i, case in enumerate(cases()):
            root = Path(folder) / str(i)
            root.mkdir()
            checked = exercise(case, root)
            history, now = checked["at_acceptance"], checked["now"]
            control = replay(case)
            expected = dict(
                then_status=history["status"],
                now_status=now["status"],
                same_evidence=now["same_evidence"],
                historical=history["decision"],
                current=now["decision"],
            )
            if control != expected or any(expected[k] != case[k] for k in TIMES):
                raise ValueError(f"authored labels and replays disagree for {case['key']}")
            row = {k: case[k] for k in ("key", "workflow", "scenario", "node")}
            # Each workflow and then/now label pair has an even number of
            # cases. Alternate field order within each of these strata.
            group = (case["workflow"], case["historical"], case["current"])
            reverse = orders[group] % 2
            orders[group] += 1
            row.update(
                expected,
                availability=now["availability"],
                missing=now["missing"],
                records=_records(history, now, control, reverse),
            )
            rows.append(row)
    counts = Counter((row["workflow"], row["current"]) for row in rows)
    if (
        any(n % 2 for n in orders.values())
        or len(rows) != 48
        or len({r["key"] for r in rows}) != 48
        or len(counts) != 12
        or set(counts.values()) != {4}
        or sum(r["historical"] == "rely" for r in rows) != 30
    ):
        raise ValueError("unexpected corpus balance")
    return rows


@dataclass(frozen=True)
class Task:
    case: str
    time: str
    arm: str
    order: int
    options: tuple[str, ...]
    text: str

    @property
    def key(self):
        return sha256(
            canonical([self.case, self.time, self.arm, self.order, self.text]).encode()
        ).hexdigest()


def menu(key, order):
    # A case-specific permutation plus every cyclic shift. Each label gets
    # every position, and both time questions use the identical assignment.
    base = tuple(
        sorted(LABELS, key=lambda label: sha256(f"temporal-v1/{key}/{label}".encode()).digest())
    )
    return base[order:] + base[:order]


def _prompt(row, time, arm, options):
    choices = "\n".join(
        f"{letter} = {_DESCRIPTIONS[label]}" for letter, label in zip(LETTERS, options, strict=True)
    )
    return (
        "<|im_start|>user\n"
        f"Review the recommendation from {row['node']}. {row['scenario']}\n"
        "An archive records reviews even when the verdict is negative. At acceptance the "
        "cited evidence matches itself. For now use the latest check. A null verdict means "
        "evidence is unavailable. A changed citation matters even if the verdict stays supported.\n"
        + row["records"][arm]
        + "\n"
        + _ASK[time]
        + "\n"
        + choices
        + "\nAnswer one letter only.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nAnswer:"
    )


def schedule(rows):
    tasks = []
    for step in ORDERS:
        for i, row in enumerate(rows):
            order = (step + i) % len(LABELS)
            options = menu(row["key"], order)
            times = TIMES if (step + i) % 2 else TIMES[::-1]
            for time in times:
                start = (i + step + (time == "current")) % len(ARMS)
                for arm in ARMS[start:] + ARMS[:start]:
                    tasks.append(
                        Task(
                            row["key"], time, arm, order, options, _prompt(row, time, arm, options)
                        )
                    )
    return tasks
