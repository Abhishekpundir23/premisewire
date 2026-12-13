"""Join scored model archives to the exact records and menus shown during the study."""

from .cases import cases as histories
from .score import load
from .study import MODELS, ORDERS, ROOT, menu, questions


def payload():
    cases = questions()
    sources = {h["key"]: h for h in histories()}
    for row in cases:
        history = sources[row["key"]]
        row["source"] = {
            k: history[k]
            for k in ("before", "reviewed", "accepted", "latest", "restored", "unavailable")
        }
        row["menus"] = [menu(row["key"], i) for i in ORDERS]
    models = {}
    for size in ("0.6B", "1.7B"):
        result = load(ROOT / f"results-{size}.json")
        if result["model"] != MODELS[size]["repo"]:
            raise ValueError(f"unexpected checkpoint in the {size} archive")
        models[size] = {row["key"]: row["answers"] for row in result["cases"]}
    return {"cases": cases, "models": models}
