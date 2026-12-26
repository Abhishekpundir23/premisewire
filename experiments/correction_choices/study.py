"""Read-only simulation with one correction between opening and answering each menu."""

from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from subprocess import run

import premisewire as pw
from premisewire.protocol import _Log, decode

from ..journal.schedules import reject, require

ROOT = Path(__file__).parent
VIEWS = ("all", "short")


def fingerprint():
    package = Path(pw.__file__).parent
    files = [ROOT / name for name in ("PLAN.md", "study.py", "cases.json", "peer.mjs")]
    files += [package / name for name in ("correction_target.py", "correction_choices.py")]
    node = ROOT.parents[1] / "integrations/node"
    files += [node / name for name in ("correction-target.mjs", "correction-choices.mjs")]
    return sha256(
        pw.canonical({p.name: sha256(p.read_bytes()).hexdigest() for p in files}).encode()
    ).hexdigest()


@dataclass(frozen=True)
class Trial:
    name: str
    family: str
    policy: pw.Policy
    before: pw.Journal
    after: pw.Journal
    writer: str
    request: str
    gold: str | None
    eligible: dict[str, pw.Event]
    foreign: str
    withdrawn: str

    def grant(self, journal, generation=1):
        return dict(
            pin=journal.pin, writer=self.writer, generation=generation, scope="correction-choices"
        )

    def options(self, view):
        return dict(view=view, writer=self.writer, latest=lambda: self.grant(self.before))


def compile_case(case):
    writer = case["writer"]
    rows = case["history"]
    sources = {
        agent: tuple(
            sorted({v.removeprefix("!") for a, v, _ in rows if a == agent and ":" not in v})
        )
        for agent, _, _ in rows
    }
    policy = pw.Policy("clarify", sources, ())
    log = _Log(policy)
    events = [log.issue(a, "retract" if ":" in v else "assert", v, e) for a, v, e in rows]

    def journal():
        cuts = [dict(kind="commit", events=[e.id]) for e in events]
        return pw.Journal(policy, "review", events, boundaries=cuts)

    before = journal()
    retired = {e.value for e in events if e.kind == "retract"}
    eligible = {
        e.id: e for e in events if e.agent == writer and e.kind == "assert" and e.id not in retired
    }
    require(
        len(eligible) == 6 and (case["gold"] is None or case["gold"] in eligible),
        "unexpected eligible IDs or label",
    )
    old = next(iter(eligible.values()))
    foreign = next(e.id for e in events if e.agent != writer and e.kind == "assert")
    withdrawn = next(e.value for e in events if e.agent == writer and e.kind == "retract")
    events.append(log.issue(writer, "retract", old.id, "The first report used an obsolete run."))
    opposite = old.value[1:] if old.value.startswith("!") else "!" + old.value
    events.append(
        log.issue(writer, "assert", opposite, "The corrected run has the opposite outcome.")
    )
    return Trial(
        case["name"],
        case["family"],
        policy,
        before,
        journal(),
        writer,
        case["request"],
        case["gold"],
        eligible,
        foreign,
        withdrawn,
    )


def trials():
    cases = [compile_case(c) for c in decode((ROOT / "cases.json").read_bytes())]
    require(len(cases) == len({t.name for t in cases}) == 48, "expected 48 unique conversations")
    positions = Counter(list(t.eligible).index(t.gold) for t in cases if t.gold is not None)
    require(positions == dict.fromkeys(range(6), 6), "unexpected label balance")
    return cases


def display(t, menu):
    """Count the actual choice labels, including repeated rows after expansion."""
    rows = []
    for ident in menu["choices"]:
        event = t.eligible[ident]
        rows.append(f"{ident} {event.value} {event.evidence}")
    if menu["more"]:
        rows.append("Show all")
    return rows + ["None of these"]


def words(t, menu):
    return sum(len(line.split()) for line in display(t, menu))


def screen(t, view):
    opts = t.options(view)
    inputs = t.before, t.request
    menu = pw.correction_choices(*inputs, **opts)
    data = pw.canonical(menu).encode()
    require(pw.verify_correction_choices(data, *inputs, **opts) == menu, "different Python menu")
    choices = menu["choices"]
    if view == "all":
        require(choices == list(t.eligible) and not menu["more"], "wrong full list")
    else:
        require(
            len(set(choices)) == len(choices) == 2
            and set(choices) <= t.eligible.keys()
            and menu["more"],
            "wrong short list",
        )
    replies = []
    for selection in [*choices, None, *(["all"] if menu["more"] else [])]:
        answer = pw.answer_correction_choices(data, *inputs, selection, **opts)
        require(answer["selection"] == selection, "changed selection")
        replies.append(dict(selection=selection, reply=pw.canonical(answer)))
    invalid = [t.foreign, t.withdrawn, *[i for i in t.eligible if i not in choices]]
    if view == "all":
        invalid.append("all")
    for bad in invalid:
        reject(pw.answer_correction_choices, data, *inputs, bad, **opts)
    return dict(view=view, menu=data.decode(), replies=replies, invalid=invalid)


def fixture(t):
    return dict(
        policy=asdict(t.policy),
        receiver=t.before.receiver,
        pin=t.before.pin,
        update=t.before.update().hex(),
        writer=t.writer,
        request=t.request,
        afterPin=t.after.pin,
        afterUpdate=t.after.update().hex(),
        screens=[screen(t, view) for view in VIEWS],
    )


def peer(fixtures):
    proc = run(
        ["node", ROOT / "peer.mjs"],
        input=pw.canonical(fixtures).encode(),
        capture_output=True,
        timeout=75,
    )
    require(proc.returncode == 0, proc.stderr[:1600].decode(errors="replace"))
    return decode(proc.stdout)


def verify_screen(t, original, returned, checks):
    view = original["view"]
    opts = t.options(view)
    require(
        returned == dict(menu=original["menu"], replies=[e["reply"] for e in original["replies"]]),
        "different peer menu or replies",
    )
    data = returned["menu"].encode()
    menu = pw.verify_correction_choices(data, t.before, t.request, **opts)
    checks["menus"] += 1
    checks["invalid_selections"] += len(original["invalid"])
    checks["hidden_ids"] += len(t.eligible) - len(menu["choices"])
    situations = [
        (t.before, lambda: None),
        (t.before, lambda: t.grant(t.before, 2)),
        (t.after, lambda: t.grant(t.after)),
    ]
    for original_reply, answer in zip(original["replies"], returned["replies"], strict=True):
        selection = original_reply["selection"]
        raw = answer.encode()
        report = pw.verify_correction_choice(raw, data, t.before, t.request, selection, **opts)
        require(pw.canonical(report) == answer, "different Python reply")
        checks["replies"] += 1
        if selection in t.eligible and selection != next(iter(t.eligible)):
            checks["still_active"] += 1
        swap = menu["choices"][0] if selection is None else None
        reject(pw.verify_correction_choice, raw, data, t.before, t.request, swap, **opts)
        checks["substitutions"] += 1
        for journal, latest in situations:
            changed = dict(opts, latest=latest)
            args = data, journal, t.request, selection
            reject(pw.answer_correction_choices, *args, **changed)
            reject(pw.verify_correction_choice, raw, *args, **changed)
            checks["stale_answers"] += 1
            checks["stale_verifications"] += 1
    return menu


def measure(t, full, short):
    clear = t.gold is not None
    hit = t.gold in short["choices"]
    expand = not hit
    all_cost = words(t, full)
    initial_cost = words(t, short)
    return dict(
        cases=1,
        clear=int(clear),
        full_visible=int(t.gold in full["choices"]),
        short_visible=int(hit),
        recent_visible=int(t.gold in list(t.eligible)[-2:]),
        final_visible=int(t.gold in (full if expand else short)["choices"]),
        full_words=all_cost,
        short_words=initial_cost + expand * all_cost,
        short_words_early_none=initial_cost + (clear and expand) * all_cost,
        followups=int(expand),
        clear_followups=int(clear and expand),
        full_first_wrong=int(full["choices"][0] != t.gold),
        short_first_wrong=int(short["choices"][0] != t.gold),
    )


def study():
    frozen = fingerprint()
    cases = trials()
    fixtures = [fixture(t) for t in cases]
    responses = peer(fixtures)
    checks = Counter()
    totals = Counter()
    families = {}
    for t, f, response in zip(cases, fixtures, responses, strict=True):
        full, short = [
            verify_screen(t, s, r, checks) for s, r in zip(f["screens"], response, strict=True)
        ]
        counts = measure(t, full, short)
        totals.update(counts)
        families.setdefault(t.family, Counter()).update(counts)
    # Any accepted invalid or stale reply stops the run before this decision.
    passes = (
        totals["short_visible"] >= 27
        and totals["final_visible"] == 36
        and 4 * totals["short_words"] <= 3 * totals["full_words"]
    )
    require(frozen == fingerprint(), "study changed during replay")
    return dict(
        study=frozen, totals=totals, families=families, per_reader=checks, meets_screen=passes
    )
