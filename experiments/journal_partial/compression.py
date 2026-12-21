"""Check whether lossless compression changes the partial-delivery comparison."""

import gzip
import random
import string
import zlib
from dataclasses import replace
from itertools import product

from premisewire import Journal, canonical, parse

from ..journal.schedules import reject, require
from . import estimate, receive, send
from .timing import HISTORIES, workload


def varied(n, width, history):
    """Use distinct ASCII evidence at the same byte widths and prefix lengths."""
    rng = random.Random(59000 + width * 100 + n)
    lines = ["wire 1 stage", "source audio ready", "source video ready"]
    for i in range(1, n // 2 + 2):
        for w in ("audio", "video"):
            text = "".join(rng.choices(string.ascii_letters + string.digits, k=width))
            verb = "+ ready" if i % 2 else f"- {w}:{i - 1}"
            lines.append(f'{w}:{i} {verb} "{text}"')
    original, full, mirror, fork = workload(n, width, history)
    policy, events = parse("\n".join(lines))
    left = [(x.id, x.kind, x.value) for x in events]
    right = [(x.id, x.kind, x.value) for x in full.events]
    require(left == right, "varying evidence changed the actions")
    opening = Journal(policy, "stage", events[:2], boundaries=original.boundaries)
    closing = Journal(policy, "stage", events, boundaries=full.boundaries)
    wanted = {e.id for e in mirror.events}
    available = [e for e in closing.events if e.id in wanted]
    if fork:
        available[-1] = replace(available[-1], evidence="x" * width)
    other = Journal(policy, "archive", available, boundaries=mirror.boundaries)
    return opening, closing, other, fork


def size(raw):
    """Charge the smaller payload, excluding any transport selector."""
    if not raw:
        return 0
    zipped = gzip.compress(raw, compresslevel=6, mtime=0)
    require(gzip.decompress(zipped) == raw, "compression changed the payload")
    return min(len(raw), len(zipped))


def compare(opening, closing, local, fork):
    inline = closing.update(opening.pin)
    request, minimum = estimate(opening, local)
    if fork:
        reject(send, opening, closing, request)
        # As in the timing study, the host independently authorizes this response.
        frame, suffix = inline, b""
        saved = opening.apply(frame, target=closing.pin)
        retry = saved.apply(frame, target=closing.pin)
    else:
        frame, suffix = send(opening, closing, request)
        saved = receive(opening, local, frame, suffix, closing.pin)
        retry = receive(saved, local, frame, suffix, closing.pin)
    require(saved.update() == closing.update() and retry is saved, "different delivery")
    parts = (request, frame, suffix)
    chosen = tuple(map(size, parts))
    return dict(
        raw=[len(inline), sum(map(len, parts))],
        inline=size(inline),
        inventory=chosen[0],
        response=sum(chosen[1:]),
        joined_response=size(frame + suffix),
        would_request=minimum > 0,
    )


def measure():
    cases = []
    for label, build in (("repeated", workload), ("varied", varied)):
        for n, width, history in product((4, 32), (16, 512), HISTORIES):
            result = compare(*build(n, width, history))
            cases.append(dict(text=label, updates=n, width=width, history=history, **result))
    return dict(zlib=zlib.ZLIB_RUNTIME_VERSION, cases=cases)


if __name__ == "__main__":
    print(canonical(measure()))
