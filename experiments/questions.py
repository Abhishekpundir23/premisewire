"""Exhaustive question-selection comparison on five synthetic review workflows."""

from collections import Counter
from functools import cache
from itertools import combinations, permutations, product

from premisewire import canonical, evaluate, investigate, make_event, parse

# Each case has four unresolved inputs. No traces are sampled or learned.
CASES = (
    (
        "release.ready",
        """wire 1 release
source ci tests.pass
source qa tests.pass
source builder build.signed
source review review.clear
source docs notes.ready
rule ship release.ready <- tests.pass & review.clear & build.signed & notes.ready
rule failed !release.ready <- !tests.pass
rule blocked !release.ready <- !review.clear
rule unsigned !release.ready <- !build.signed
rule unpublished !release.ready <- !notes.ready
ci:1 + tests.pass "Unit suite passed"
ci:2 + tests.pass "Integration suite passed"
qa:1 + !tests.pass "Tablet regression"
qa:2 + !tests.pass "Phone regression"
review:1 + review.clear "Initial review"
review:2 - review:1 "The patch changed"
""",
    ),
    (
        "refund.ready",
        """wire 1 refund
source orders order.found order.recent
source courier item.returned
source store item.returned
source support exception.granted
rule eligible return.eligible <- order.found & order.recent
rule standard refund.ready <- return.eligible & item.returned
rule exception refund.ready <- order.found & exception.granted
rule missing !refund.ready <- !order.found
rule denied !refund.ready <- !item.returned & !exception.granted
courier:1 + item.returned "Pickup receipt"
store:1 + !item.returned "No package at intake"
""",
    ),
    (
        "delivery.verified",
        """wire 1 delivery
source dispatch direct.route transfer.logged
source vendor vendor.receipt
source depot depot.receipt
rule direct delivery.verified <- direct.route & vendor.receipt
rule indirect delivery.verified <- !direct.route & depot.receipt
rule from_depot delivery.verified <- direct.route & depot.receipt & transfer.logged
rule from_vendor delivery.verified <- !direct.route & vendor.receipt & transfer.logged
""",
    ),
    (
        "listing.ready",
        """wire 1 listing
source catalog description.ready
source sales seller.active preorder.allowed
source inventory stock.empty
source moderation hold
source appeals hold
rule shown listing.ready <- description.ready
rule empty !listing.ready <- stock.empty & !preorder.allowed
rule suspended !listing.ready <- !seller.active
rule blocked !listing.ready <- hold
catalog:1 + description.ready "Description approved"
moderation:1 + hold "Listing withheld"
appeals:1 + !hold "Appeal accepted"
""",
    ),
    (
        "copy.accepted",
        """wire 1 copy
source editor text.ready image.ready
source reviewers style.clear rights.clear
rule text text.accepted <- text.ready & style.clear
rule image image.accepted <- image.ready & rights.clear
rule publish copy.accepted <- text.accepted & image.accepted
rule rewrite !copy.accepted <- !text.ready & !style.clear
rule replace !copy.accepted <- !image.ready & !rights.clear
""",
    ),
)
ANSWERS = "+-?"  # supported, refuted, unchanged
STRATEGIES = ("all", "missing_only", "dependency", "best_fixed", "adaptive")


def _inputs(initial):
    """Depth-first order, with the evaluator's canonical rule and premise order."""
    seen = set()
    names = []

    def visit(atom):
        if atom in seen:
            return
        seen.add(atom)
        rules = [r for r in initial["rules"] if r["head"].removeprefix("!") == atom]
        if not rules and initial["nodes"][atom]["status"] in ("unknown", "conflict"):
            names.append(atom)
        for rule in rules:
            for literal in rule["body"]:
                visit(literal.removeprefix("!"))

    visit(initial["goal"])
    return names


def _resolve(policy, events, initial, atom, answer):
    """Replay a simulated resolution with ordinary writer-owned events."""
    if answer == "?":
        return events
    node = initial["nodes"][atom]
    if node["status"] == "conflict":
        # A new vote by itself cannot resolve an existing disagreement.
        for target in node["negative" if answer == "+" else "positive"]:
            writer = target.split(":")[0]
            events += (make_event(policy, events, writer, "retract", target, "Rechecked"),)
    else:
        writer = min(w for w, atoms in policy.sources.items() if atom in atoms)
        literal = atom if answer == "+" else "!" + atom
        events += (make_event(policy, events, writer, "assert", literal, "Observed"),)
    return events


def _put(state, index, answer):
    return state[:index] + answer + state[index + 1 :]


def measure(goal, source):
    policy, events = parse(source)
    initial = evaluate(policy, events, goal)
    atoms = _inputs(initial)
    conflicts = {i for i, a in enumerate(atoms) if initial["nodes"][a]["status"] == "conflict"}
    n = len(atoms)
    if n > 4:
        raise ValueError("fixed-order benchmark is limited to four open inputs")
    empty = "." * n  # unasked, distinct from an inconclusive answer

    # Ground truth is ordinary forward replay, independent of the planner.
    outcomes = {}
    for answers in product(ANSWERS, repeat=n):
        history = events
        for atom, answer in zip(atoms, answers, strict=True):
            history = _resolve(policy, history, initial, atom, answer)
        result = evaluate(policy, history, goal)
        for atom, answer in zip(atoms, answers, strict=True):
            expected = {"+": "supported", "-": "refuted", "?": initial["nodes"][atom]["status"]}
            if result["nodes"][atom]["status"] != expected[answer]:
                raise RuntimeError("simulated evidence failed to realize the requested input")
        outcomes["".join(answers)] = result["status"]

    @cache
    def useful(state):
        """Which unasked inputs can change the outcome in any compatible context?"""
        worlds = [w for w in outcomes if all(c == "." or c == w[i] for i, c in enumerate(state))]
        return {
            i
            for i, c in enumerate(state)
            if c == "." and any(outcomes[w] != outcomes[_put(w, i, "?")] for w in worlds)
        }

    @cache
    def certificate(world):
        # Smallest subset of the supplied answers guaranteeing the verdict.
        known = [i for i, c in enumerate(world) if c != "."]
        for size in range(len(known) + 1):
            for subset in combinations(known, size):
                state = "".join(c if i in subset else "." for i, c in enumerate(world))
                if not useful(state):
                    return size
        raise RuntimeError("asked for a certificate from incomplete evidence")

    def fixed(world, order):
        state = empty
        for i in order:
            if i in useful(state):
                state = _put(state, i, world[i])
        return state

    @cache
    def next_query(state, history):
        unavailable = [atoms[i] for i, c in enumerate(state) if c == "?"]
        result = investigate(policy, history, goal, unavailable=unavailable)
        if result["status"] != outcomes[state.replace(".", "?")]:
            raise RuntimeError("planner current verdict differs from observed evidence")
        eligible = useful(state)
        expected_stable = not eligible
        if result["stable"] is not expected_stable:
            raise RuntimeError("stopping decision differs from full replay")
        question = result["question"]
        if question is None and not eligible:
            return None
        if question is None or atoms.index(question["atom"]) not in eligible:
            raise RuntimeError("expected a decision-relevant question")
        return atoms.index(question["atom"])

    def adaptive(world):
        state, history = empty, events
        while (i := next_query(state, history)) is not None:
            state = _put(state, i, world[i])
            history = _resolve(policy, history, initial, atoms[i], world[i])
        return state

    # Give the fixed-order baseline the best permutation for this entire table.
    best = min(
        permutations(range(n)),
        key=lambda order: sum(n - fixed(w, order).count(".") for w in outcomes),
    )
    totals = {name: Counter() for name in STRATEGIES}
    minimum = 0
    for world, verdict in outcomes.items():
        bound = certificate(world)
        minimum += bound
        runs = {
            "all": world,
            "missing_only": "".join("." if i in conflicts else c for i, c in enumerate(world)),
            "dependency": fixed(world, range(n)),
            "best_fixed": fixed(world, best),
            "adaptive": adaptive(world),
        }
        for method, state in runs.items():
            observed = outcomes[state.replace(".", "?")]
            stable = not useful(state)
            count = n - state.count(".")
            if method != "missing_only" and (not stable or observed != verdict or count < bound):
                raise RuntimeError("complete strategy failed to certify the verdict")
            row = totals[method]
            row["questions"] += count
            if method != "missing_only":
                row["redundant"] += count - certificate(state)
            row["false_support"] += observed == "supported" and verdict != "supported"
            row["unresolved"] += observed in ("unknown", "conflict")
            row["wrong"] += observed != verdict
            row["premature"] += not stable
            row["missed_conflicts"] += sum(
                state[i] == "." and outcomes[_put(world, i, "?")] != verdict for i in conflicts
            )
    estimated = investigate(policy, events, goal)["cost"]
    if estimated != {"questions": totals["adaptive"]["questions"], "worlds": len(outcomes)}:
        raise RuntimeError("forecast cost differs from actual adaptive requests")
    return {
        "case": policy.name,
        "worlds": len(outcomes),
        "dependency_order": atoms,
        "best_order": [atoms[i] for i in best],
        "minimum": minimum,
        "outcomes": Counter(outcomes.values()),
        "methods": totals,
    }


def benchmark():
    cases = [measure(*case) for case in CASES]
    minimum = sum(case["minimum"] for case in cases)
    totals = {}
    for method in STRATEGIES:
        row = Counter()
        for case in cases:
            row.update(case["methods"][method])
        totals[method] = dict(row)
        if method != "missing_only":
            totals[method]["excess"] = row["questions"] - minimum
    return {
        "cases": cases,
        "worlds": sum(case["worlds"] for case in cases),
        "minimum": minimum,
        "methods": totals,
    }


if __name__ == "__main__":
    print(canonical(benchmark()))
