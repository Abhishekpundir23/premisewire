"""Check three application designs across a process boundary using synthetic reviews."""

from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from multiprocessing import get_context
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from premisewire import WireError, canonical
from premisewire.review_checkpoint import _publish, _read, resume_review_refs, save_review_draft
from premisewire.review_refs import review_refs, review_values

from .. import review_refs as study
from . import lookup

_METHODS = ("direct", "lookup", "refs")
_EARLY = {"miswritten", "duplicate"}
_ACCEPT = {"ready", "recovery", "expiry", "combined", "composed"}


def _require(condition, why):
    if not condition:
        raise ValueError(why)


def _cold(fn, *args):
    """One fresh interpreter per batch. Shut it down before modifying host state."""
    start = perf_counter_ns()
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as worker:
        result = worker.submit(fn, *args).result(timeout=90)
    return result, (perf_counter_ns() - start) // 1000


def _save(path, menu, chosen, method):
    wire = canonical(chosen).encode()
    if method == "refs":
        return save_review_draft(path, wire, menu)
    # Give the app the same menu filter, atomic file storage and independent pin.
    if len(set(chosen)) != len(chosen) or not set(chosen).issubset(menu):
        raise WireError("outside the menu")
    _publish(path, wire)
    return sha256(wire).hexdigest()


def _write_batch(offers):
    # This process has no desk, recipient, ticket, answer or private handle mapping.
    pins = []
    for folder, menus in offers:
        row = {}
        for method, (menu, chosen) in menus.items():
            try:
                row[method] = _save(folder / method, menu, chosen, method)
            except WireError:
                row[method] = None
        pins.append(row)
    return pins


def _receive(method, folder, digest, slots, host, mapping):
    if method == "direct":
        # No drafter. Reconstruct from current evidence for the fixed host layout.
        return review_values(slots, **host)
    if method == "refs":
        return resume_review_refs(folder / method, digest, slots, **host)
    wire = _read(folder / method)
    if sha256(wire).hexdigest() != digest:
        raise WireError("unexpected lookup checkpoint")
    return lookup.resolve(mapping, wire, slots, **host)


def _read_batch(requests, mapping, rotation):
    outputs = []
    elapsed = []
    for index, (folder, pins, slots, host) in enumerate(requests):
        values, times = {}, {}
        start = (index + rotation) % len(_METHODS)
        for method in _METHODS[start:] + _METHODS[:start]:
            if method != "direct" and pins[method] is None:
                values[method] = None
                continue
            begin = perf_counter_ns()
            try:
                values[method] = _receive(method, folder, pins.get(method), slots, host, mapping)
            except WireError:
                values[method] = None
            times[method] = (perf_counter_ns() - begin) // 1000
        outputs.append(values)
        elapsed.append(times)
    return outputs, elapsed


def _offers(case, sender, mapping):
    labels = list(study._answers(sender))
    slots = [study._slot(key) for key in labels]
    menus = {}
    for method, menu in (
        ("lookup", lookup.issue(mapping, slots, **sender)),
        ("refs", review_refs(slots, **sender)),
    ):
        by_key = dict(zip(labels, menu, strict=True))
        chosen = [by_key[key] for key in (case.draft or case.request)]
        if case.id == "miswritten":
            token = chosen[1]
            chosen[1] = token[:3] + ("A" if token[3] != "A" else "B") + token[4:]
        menus[method] = menu, chosen
    return menus


def _inspect(folder, menus, pins, early):
    names = set() if early else {"lookup", "refs"}
    _require({p.name for p in folder.iterdir()} == names, "unexpected checkpoint files")
    sizes = {}
    for method, (menu, chosen) in menus.items():
        _require((pins[method] is None) == early, "unexpected menu rejection")
        if early:
            continue
        wire = (folder / method).read_bytes()
        _require(wire == canonical(chosen).encode(), "extra or changed checkpoint data")
        _require(set(chosen).issubset(menu), "unknown handle on disk")
        _require(sha256(wire).hexdigest() == pins[method], "recorded digest mismatch")
        sizes[method] = len(wire)
    return sizes


def _prepare(root, mapping):
    offers, desks = [], []
    for number, case in enumerate(study._CASES):
        here = root / str(number)
        here.mkdir()
        folder = here / "draft"
        folder.mkdir()
        host, notes = study._setup(here / "desk")
        sender = study._setup(here / "jo", "jo")[0] if case.id == "other_reviewer" else host
        offers.append((folder, _offers(case, sender, mapping)))
        desks.append((host, notes, study._answers(host)))
    pins, _ = _cold(_write_batch, offers)
    requests, expected, details = [], [], []
    for case, (folder, menus), row, (host, notes, answers) in zip(
        study._CASES, offers, pins, desks, strict=True
    ):
        sizes = _inspect(folder, menus, row, case.id in _EARLY)
        slots = [study._slot(k) for k in case.request]
        available = case.id not in study._BLOCKED
        if not available:
            study._change(case.id, host, notes)
        elif case.id == "replacement":
            host, _ = study._setup(folder.parent / "new")
            _require(study._answers(host) == answers, "replacement changed visible values")
        requests.append((folder, row, slots, host))
        gold = [answers[key] for key in case.request]
        eligible = gold if case.id in _ACCEPT else None
        expected.append(dict(direct=gold if available else None, lookup=eligible, refs=eligible))
        details.append(dict(case=case.id, checkpoint_bytes=sizes))
    return requests, expected, details


def _outcome(observed, expected, persisted):
    if observed is None:
        if expected is not None:
            return "valid_withheld"
        return "withheld" if persisted else "rejected_at_save"
    return "delivered" if canonical(observed) == canonical(expected) else "wrong"


def _measure(requests, mapping, repeats, expected, details):
    wall = []
    reads = {method: [] for method in _METHODS}
    for iteration in range(max(1, repeats)):
        (values, times), duration = _cold(_read_batch, requests, mapping, iteration)
        for row, observed, gold in zip(details, values, expected, strict=True):
            scores = {
                k: _outcome(observed[k], gold[k], k == "direct" or k in row["checkpoint_bytes"])
                for k in _METHODS
            }
            _require(row.setdefault("outcomes", scores) == scores, "inconsistent restart")
            for method, score in scores.items():
                if score in ("valid_withheld", "wrong"):
                    raise ValueError(f"{row['case']} {method} {score}")
        wall.append(duration)
        for row, required in zip(times, expected, strict=True):
            # Compare only the five reports for which every method should deliver.
            if required["refs"] is not None:
                for method in _METHODS:
                    reads[method].append(row[method])
    return dict(
        batches=len(wall),
        batch_us=wall,
        median_batch_us=median(wall),
        eligible_per_method=len(reads["refs"]),
        median_read_us={key: median(samples) for key, samples in reads.items()},
    )


def benchmark(*, details=False, repeats=0):
    """Reopen local drafts. Keep nondeterministic timings separate from outcome counts."""
    with TemporaryDirectory(prefix="pw-restart-") as tmp:
        root = Path(tmp)
        mapping = root / "handles.db"
        requests, expected, rows = _prepare(root, mapping)
        timing = _measure(requests, mapping, repeats, expected, rows)
        # Remove only the disposable mapping after a clean run. A fresh process
        # should still resolve all eligible references. No lookup should create a DB.
        eligible = [i for i, gold in enumerate(expected) if gold["refs"] is not None]
        mapping.unlink()
        (retry, _), _ = _cold(_read_batch, [requests[i] for i in eligible], mapping, 0)
        _require(not mapping.exists(), "reader created a missing registry")
        _require(
            canonical(retry) == canonical([dict(expected[i], lookup=None) for i in eligible]),
            "unexpected delivery without registry",
        )

    result = dict(cases=len(rows), methods={}, without_registry={})
    for method in _METHODS:
        results = [row["outcomes"][method] for row in rows]
        result["methods"][method] = dict(
            delivered=results.count("delivered"),
            rejected_at_save=results.count("rejected_at_save"),
            withheld_at_resume=results.count("withheld"),
            wrong=results.count("wrong"),
            valid_withheld=results.count("valid_withheld"),
            checkpoint_bytes=sum(row["checkpoint_bytes"].get(method, 0) for row in rows),
            checkpoints=sum(method in row["checkpoint_bytes"] for row in rows),
        )
        result["without_registry"][method] = sum(row[method] is not None for row in retry)
    if details:
        result["details"] = rows
    if repeats:
        result["timing"] = timing
    return result
