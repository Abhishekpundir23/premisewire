"""Can a gap in the log hide a lapse in test coverage?"""

from premisewire import Journal, analyze_gaps, canonical, parse, render_gap_analysis

POLICY = """wire 1 checkout
source runner passed
rule ship ready <- passed
"""


def replacement(*, withdraw_first=False):
    old = 'runner:1 + passed "Original run passed."'
    changes = ['+ passed "Repeat run passed."', '- runner:1 "Retire the original run."']
    if withdraw_first:
        changes.reverse()
    policy, events = parse(f"{POLICY}{old}\nrunner:2 {changes[0]}\nrunner:3 {changes[1]}\n")

    def desk(receiver, kind):
        saves = [
            dict(kind="commit", events=["runner:1"]),
            dict(kind=kind, events=["runner:2", "runner:3"]),
        ]
        return Journal(policy, receiver, events, boundaries=saves)

    return policy, desk("qa", "gap"), desk("release", "commit")


def main():
    for first in (False, True):
        _, left, right = replacement(withdraw_first=first)
        pins = dict(left_target=left.pin, right_target=right.pin)
        report = analyze_gaps(left, right, "ready", **pins)
        packet = canonical(report).encode()
        print("Withdraw first" if first else "Replace first")
        print(render_gap_analysis(packet, left, right, "ready", **pins))
        print()


if __name__ == "__main__":
    main()
