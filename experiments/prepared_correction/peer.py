"""Check prepared reads against the saved synthetic sequence and the Node.js verifier."""

from pathlib import Path
from subprocess import run

import premisewire as pw

from ..correction_answers.cases import sequences
from ..correction_answers.replay import run as replay
from ..correction_edits.replay import wire
from ..journal.schedules import reject, require

PEER = Path(__file__).parent.parent / "correction_answers" / "peer.mjs"


def _compare(saved):
    policy = pw.Policy(**saved["policy"])
    before = pw.Journal(policy, saved["receiver"]).apply(
        bytes.fromhex(saved["initial"]), target=saved["opening"]
    )
    after = before.apply(bytes.fromhex(saved["delta"]), target=saved["closing"])
    displayed = 0
    # The receiving store reopens before request 3 (zero-based).
    for part in (saved["reads"][:3], saved["reads"][3:]):
        with pw.prepare_correction(
            saved["packet"].encode(),
            before,
            after,
            pw.CorrectionEdit(**saved["edit"]),
            review_id=saved["queue"],
            generation=1,
        ) as reader:
            for row in part:
                current = after.apply(bytes.fromhex(row["delta"]), target=row["pin"])
                grant = row["grant"]
                latest = grant.copy if grant else _deny
                if row["answer"] is None:
                    reject(reader.answer, current, latest=latest)
                    reject(reader.render, current, latest=latest)
                    continue
                answer = reader.answer(current, latest=latest)
                packet = wire(answer)
                text = reader.render(current, latest=latest)
                require(reader.verify(packet, current, latest=latest) == answer, "bad receipt")
                require(packet.decode() == row["answer"] and text == row["text"], "peer mismatch")
                row.update(answer=packet.decode(), text=text)
                displayed += 1
    return displayed


def _deny():
    return None


def check_peer():
    vectors = []
    displayed = 0
    for i, sequence in enumerate(sequences()):
        _, saved = replay(sequence, i, peer=True)
        displayed += _compare(saved)
        vectors.append(saved)
    result = run(["node", PEER], input=wire(vectors), timeout=60, capture_output=True)
    require(result.returncode == 0 and result.stdout == b"320\n", "Node.js disagreed")
    require(displayed == 256, "wrong display count")
    return dict(sequences=len(vectors), displayed=displayed, withheld=320 - displayed)
