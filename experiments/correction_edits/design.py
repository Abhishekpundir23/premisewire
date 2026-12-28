"""Fingerprint the correction workflow, layouts and pinned models together."""

from hashlib import sha256
from pathlib import Path

import premisewire as pw

from ..correction_targets.language import MODELS, PACKAGES, stamp
from .cases import cases, render, schedule

ROOT = Path(__file__).parent


def fingerprint():
    files = [
        ROOT / name
        for name in (
            "PLAN.md",
            "cases.py",
            "design.py",
            "replay.py",
            "peer.mjs",
            "predict.py",
            "score.py",
            "../menu_order/run.py",
            "../correction_targets/language.py",
            "../../integrations/node/correction-edit.mjs",
        )
    ]
    files.extend(
        Path(pw.__file__).with_name(name)
        for name in (
            "correction_edit.py",
            "correction_queue.py",
            "correction_choices.py",
            "correction_expansion.py",
            "store.py",
            "journal.py",
            "visibility.py",
        )
    )
    histories = cases()
    return stamp(
        [
            {p.name: sha256(p.read_bytes()).hexdigest() for p in files},
            MODELS,
            PACKAGES,
            [
                stamp(render(histories[i], r, a, m, histories[i].expected))
                for m in MODELS
                for i, r, a in schedule()
            ],
        ]
    )


def metadata(model, frozen):
    ids = [330, 389, 340, 422] if model == "smol" else [362, 425, 356, 422]
    return dict(study=frozen, model=MODELS[model], packages=PACKAGES, choices=ids)
