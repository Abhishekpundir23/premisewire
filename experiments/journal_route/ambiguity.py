"""A receiver cannot know how well the unseen records will compress together."""

from random import Random
from string import ascii_letters, digits

from premisewire import Journal, canonical, parse

from ..journal.schedules import require
from .compare import compare
from .select import choose


def pair():
    """Supplemental example written after measurement. Neither sender is timed."""

    def attachment(seed):
        return "".join(Random(seed).choices(ascii_letters + digits, k=512))

    known = (attachment(1), attachment(2))
    source = f"""wire 1 exhibit
source gallery open hold
source studio sent
source archive stored
rule release publish <- open & sent & stored
rule suspend !publish <- hold
gallery:1 + open "Exhibit approved"
studio:1 + sent "{known[0]}"
studio:2 + sent "{known[1]}"
gallery:2 + hold "Check receipt"
archive:1 + stored "ATTACHMENT1"
archive:2 + stored "ATTACHMENT2"
gallery:3 - gallery:2 "Receipt confirmed"
"""
    for label, value in (("shared", known), ("different", (attachment(3), attachment(4)))):
        policy, events = parse(
            source.replace("ATTACHMENT1", value[0]).replace("ATTACHMENT2", value[1])
        )
        cuts = [dict(kind="commit", events=[e.id]) for e in events]
        yield (
            label,
            Journal(policy, "desk", events[:1], boundaries=cuts[:1]),
            Journal(policy, "desk", events, boundaries=cuts),
            Journal(policy, "other", events[1:3], boundaries=cuts[1:3]),
        )


def demonstrate():
    profile = dict(mbps=10, delay_us=0)
    results = {}
    views = set()
    for label, opening, end, local in pair():
        decision = choose(opening, local, **profile)
        views.add((opening.pin, local.pin, decision))
        data = compare(opening, end, local, **profile)
        results[label] = dict(
            inline=data["first"]["inline"]["bytes"],
            partial=data["first"]["partial"]["bytes"],
            raw=data["messages"]["inline"]["raw"],
        )
    require(len(views) == 1, "different receiver inputs")
    require(results["shared"]["raw"] == results["different"]["raw"], "different original lengths")
    return dict(route=decision.route, **profile, cases=results)


if __name__ == "__main__":
    print(canonical(demonstrate()))
