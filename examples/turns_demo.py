"""Run an offline correction across Python and Node.js without starting a server."""

import json
import subprocess
import tempfile
import time
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.clarify import clarification_reply
from premisewire.turns import TurnStore

_ROOT = Path(__file__).resolve().parents[1]
_NODE = r"""
import { readFileSync } from 'node:fs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { clarificationReply } from './integrations/node/clarify.mjs';
import { finishTurn } from './integrations/node/turns.mjs';

const question=readFileSync(0);
const capture=name=>JSON.parse(readFileSync('examples/rerun/'+name+'.json','utf8'));
const result=finishTurn(process.argv[1],{
  session:'desk', turn:'correction',
  wire:encodeChallenge(clarificationReply(question,'switch')),
  confirmed:'receipt', // Scripted caller selection, independent of the proposed reply.
  load:()=>[capture('before'),capture('after')],
  latest:()=>capture('after').fingerprint,
});
console.log(JSON.stringify(result));
"""


def capture(name):
    return json.loads((_ROOT / "examples" / "rerun" / f"{name}.json").read_bytes())


def demo(path):
    host = TurnStore.create(path)
    common = dict(
        session="desk",
        case_id="parcel",
        mode="focused",
        anchor="status",
        baseline=capture("before")["fingerprint"],
        observed=capture("after")["fingerprint"],
        expires_at=time.time_ns() // 1_000_000 + 60_000,
    )
    opening = host.issue(**common, turn="initial", grant="status")
    print("1. The reviewer asks for the current verdict. A Python worker claims the turn.")

    def load():
        print("2. During the read the reviewer switches to just the earlier receipt.")
        new = host.issue(**common, turn="correction", replaces="initial", grant="receipt")
        answer = json.loads(
            subprocess.check_output(
                ["node", "--input-type=module", "-e", _NODE, str(path)],
                input=canonical(new).encode(),
                cwd=_ROOT,
                timeout=15,
            )
        )
        if answer != dict(outcome="answered", answer=dict(receipt_current=False)):
            raise RuntimeError("Expected only an expired receipt")
        print("3. Node.js answers the correction. The earlier receipt is no longer current.")
        return capture("before"), capture("after")

    def read():
        return TurnStore(path).finish(
            clarification_reply(opening, "keep"),
            session="desk",
            turn="initial",
            confirmed="status",
            load=load,
            latest=lambda: capture("after")["fingerprint"],
        )

    if read() != dict(outcome="replaced", answer=None):
        raise RuntimeError("The old worker must withhold its verdict")
    print("4. The original worker finishes. Its verdict is withheld.")
    try:
        read()
    except WireError as exc:
        if "consumed" not in str(exc):
            raise
    else:
        raise RuntimeError("Duplicate turn was accepted")
    print("5. A retry is rejected before it can read the evidence again.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        demo(Path(temp) / "review.db")
