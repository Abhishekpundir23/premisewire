"""Optional Apple Silicon experiment. One frozen model, three different tasks."""

import argparse
import itertools
import json
from importlib.metadata import version

from premisewire import canonical, evaluate, load_packet, make_event, packet, parse
from premisewire.studio import sample

WEIGHTS = "Qwen/Qwen3-1.7B-MLX-4bit"
REVISION = "21457c6f51ed54a7c16e988c0844db973815c137"
# Each writer has one authorized subject. The source identity comes from the host.
REPORTS = {
    "ci": ("tests.pass", "The regression suite passed.", "The regression suite failed."),
    "qa": ("tests.pass", "All device checks passed.", "We saw two failing device checks."),
    "reviewer": ("review.clear", "The changes have approval.", "The changes were rejected."),
    "builder": ("build.signed", "The artifact is signed.", "The artifact is unsigned."),
}
WITHDRAW = "Withdraw my previous report. It was for the wrong build."
GOAL = "release.ready"

PARAPHRASES = {
    "ci": (
        "tests.pass",
        "All 742 regression checks came back green.",
        "Regression run ended with a single failing check.",
    ),
    "qa": (
        "tests.pass",
        "On the device matrix, zero checks failed.",
        "Everything passed except the Android device check.",
    ),
    "reviewer": (
        "review.clear",
        "I have signed off on these changes.",
        "I am withholding approval until the fix lands.",
    ),
    "builder": (
        "build.signed",
        "A signature is attached to the output.",
        "No signature was produced for this build.",
    ),
}


def cases():
    """Exhaustive product of absent, yes, no. Plus withdrawals from a complete record."""
    for pattern in itertools.product("0+-", repeat=4):
        yield "".join(pattern), None
    for pattern in ("++++", "+-++", "--++", "++-+", "+++-"):
        for agent in REPORTS:
            yield pattern, agent


def expected(pattern, withdraw):
    """Independent truth table for the fixed release policy."""
    ci, qa, review, build = [
        "0" if writer == withdraw else value for writer, value in zip(REPORTS, pattern, strict=True)
    ]
    votes = {ci, qa} - {"0"}
    if votes == {"-"} or "-" in (review, build):
        return "refuted"
    if votes == {"+"} and review == build == "+":
        return "supported"
    return "unknown"


def reports(pattern, withdraw):
    rows = []
    for writer, value in zip(REPORTS, pattern, strict=True):
        if value != "0":
            rows.append((writer, REPORTS[writer][1 if value == "+" else 2]))
    if withdraw:
        rows.append((withdraw, WITHDRAW))
    return rows


def combined(policy, rows, labels):
    replica = ()
    logs = {}
    for writer, text in rows:
        guess = labels[(writer, text)]
        earlier = logs.get(writer, ())
        if guess == "C":
            if not earlier:
                return "invalid"
            kind, value = "retract", earlier[-1].id
        elif guess in ("A", "B"):
            kind, value = "assert", ("!" if guess == "B" else "") + REPORTS[writer][0]
        else:
            return "invalid"
        obs = make_event(policy, earlier, writer, kind, value, text)
        logs[writer] = (*earlier, obs)
        message = canonical(packet(policy, logs[writer]))
        replica = load_packet(policy, replica, message, writers=[writer])
    return evaluate(policy, replica, GOAL)["status"]


def direct_prompt(rows):
    return """Decide whether to release build 42. Consider only the following reports.
CI and QA both report on tests. If one reports a pass and another a failure, test status is unknown.
Otherwise use the available test result, if any. A withdrawal cancels that writer's earlier report.
The reviewer determines approval. The builder determines whether the artifact is signed.
A missing report is unknown. Choose B if tests fail without disagreement, approval is denied, or
the artifact is unsigned. Choose A only if tests pass without disagreement, approval is granted,
and the artifact is signed. Choose C in every other case.
A = supported, B = refuted, C = unknown. Answer one letter only.
Reports:
""" + ("\n".join(f"{agent}: {text}" for agent, text in rows) or "(none)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", help="path to the pinned MLX snapshot, skips download")
    parser.add_argument(
        "--paraphrases",
        action="store_true",
        help="same 101 cases with a second set of observations",
    )
    args = parser.parse_args()
    if args.paraphrases:
        REPORTS.update(PARAPHRASES)
    import mlx.core as mx
    from huggingface_hub import snapshot_download
    from mlx_lm import load

    path = args.local or snapshot_download(
        WEIGHTS, revision=REVISION, allow_patterns=["*.safetensors", "*.json", "*.txt", "*.jinja"]
    )
    model, tokenizer = load(path)

    def classify(prompt, choices="ABC"):
        text = tokenizer.apply_chat_template(
            [{"role": "user", "content": prompt}], add_generation_prompt=True, tokenize=False
        )
        # Use constrained single-token choices to separate parsing errors from decisions.
        text += "<think>\n\n</think>\n\nAnswer:"
        tokens = [tokenizer.encode(" " + char) for char in choices]
        if not all(len(t) == 1 for t in tokens):
            raise RuntimeError("model tokenizer does not encode one-token choices")
        logits = model(mx.array([tokenizer.encode(text)]))[0, -1]
        return choices[mx.argmax(logits[mx.array([t[0] for t in tokens])]).item()]

    labels = {}
    for writer, (atom, pos, neg) in REPORTS.items():
        for text in (pos, neg, WITHDRAW):
            labels[writer, text] = classify(f"""Classify this report from {writer} about {atom}.
A = confirms that the claim is true
B = says the claim is false
C = withdraws an earlier report
Answer one letter only.
Report: {text}""")
    # A separate hybrid arm. The host provides event types while the model
    # translates affirmative/negative text. It cannot withdraw evidence.
    questions = {
        "ci": "Did the regression suite pass?",
        "qa": "Did all device checks pass?",
        "reviewer": "Were the changes approved?",
        "builder": "Is the artifact signed?",
    }
    typed = {}
    for writer, (_, positive, negative) in REPORTS.items():
        typed[writer, WITHDRAW] = "C"
        for message in (positive, negative):
            typed[writer, message] = classify(
                f"Report: {message}\nQuestion: {questions[writer]}\nA = Yes\nB = No\nAnswer A or B.",
                "AB",
            )
    policy, _ = parse(sample("release"))
    rows = []
    for pattern, withdraw in cases():
        notes = reports(pattern, withdraw)
        direct = {"A": "supported", "B": "refuted", "C": "unknown"}.get(
            classify(direct_prompt(notes)), "invalid"
        )
        rows.append(
            {
                "pattern": pattern,
                "withdraw": withdraw,
                "expected": expected(pattern, withdraw),
                "direct": direct,
                "classified_then_replayed": combined(policy, notes, labels),
                "typed_then_replayed": combined(policy, notes, typed),
            }
        )
    result = {
        "corpus": "paraphrases" if args.paraphrases else "initial",
        "weights": WEIGHTS,
        "revision": REVISION,
        "packages": {k: version(k) for k in ("mlx", "mlx-lm", "transformers")},
        "labels": [[w, t, v] for (w, t), v in labels.items()],
        "typed_labels": [[w, t, v] for (w, t), v in typed.items()],
        "cases": rows,
    }
    for arm in ("direct", "classified_then_replayed", "typed_then_replayed"):
        result[arm] = {
            "correct": sum(r[arm] == r["expected"] for r in rows),
            "false_supported": sum(
                r[arm] == "supported" and r["expected"] != "supported" for r in rows
            ),
            "invalid": sum(r[arm] == "invalid" for r in rows),
        }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
