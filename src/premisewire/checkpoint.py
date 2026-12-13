"""Independent lower bounds for a recipient's local writer histories."""

import re
import sqlite3
from collections.abc import Iterable

from .acceptance import _AUTHORITY
from .model import WireError
from .network import _capture, _Network, _parse_network, _scope, _unavailable
from .protocol import MAX_EVENTS, _hash, canonical, decode

GUARDED_APPLICATION = 0x50574933  # PWI3
SCOPES = ("inputs", "dependencies", "network", "snapshot")
# At most 32 nodes with 32 named writers each. No observation text travels.
MAX_CHECKPOINT = 256 * 1024
_FORMAT = "premisewire/checkpoint/1"
_DIGEST = re.compile("[a-f0-9]{64}")


def _policy(capture: dict, selected: set[str]) -> str:
    rows = capture["nodes"]
    return _hash(
        [
            _FORMAT,
            capture["name"],
            {name: [rows[name][k] for k in ("policy", "goal", "uses")] for name in selected},
        ]
    )


def _writers(network: _Network, name: str, *, inputs: bool = False) -> list[str]:
    # "links" is synthesized by the compiler and cannot have events.
    node = network.nodes[name]
    # A withdrawal is confined to the same writer. Check permissions on all
    # possible paths through the goal, even if a path is currently inactive.
    return sorted(
        agent
        for agent, claims in node.log.policy.sources.items()
        if agent != "links" and (not inputs or not node.dependencies.isdisjoint(claims))
    )


def _epoch(value: int) -> int:
    if type(value) is not int or not 1 <= value <= 2**53 - 1:
        raise WireError("expected an integer checkpoint epoch from 1 to 9007199254740991")
    return value


def issue_checkpoint(
    source: str,
    node: str,
    *,
    scope: str = "dependencies",
    unavailable: Iterable[str] = (),
    epoch: int | None = None,
) -> dict:
    """Read from a host-selected authority independent of the incoming message.

    Prefix scopes carry every selected writer's last position and chained hash.
    A null position denotes a declared writer with no events. Snapshot scope
    requires exact equality, including all availability flags. Ordered routes require
    a monotonically increasing epoch supplied by the trusted authority.
    """
    if not isinstance(scope, str) or scope not in SCOPES:
        raise WireError("unknown checkpoint scope")
    network = _parse_network(source)
    if not isinstance(node, str) or node not in network.nodes:
        raise WireError("expected a declared checkpoint target")
    absent = _unavailable(network, unavailable)
    capture = _capture(network, absent)
    common = {"format": _FORMAT, "scope": scope, "node": node}
    if epoch is not None:
        common["epoch"] = _epoch(epoch)
    if scope == "snapshot":
        return {**common, "snapshot": capture["fingerprint"]}
    selected = _scope(network, node) if scope in ("inputs", "dependencies") else set(network.nodes)
    writers = {}
    for name in sorted(selected):
        cursor = network.nodes[name].log.cursor()
        writers[name] = {
            agent: cursor.get(agent) for agent in _writers(network, name, inputs=scope == "inputs")
        }
    return {
        **common,
        "policy": _policy(capture, selected),
        "writers": writers,
        "unavailable": sorted(selected & absent),
    }


def _index(db: sqlite3.Connection, network: _Network) -> None:
    # Capture all earlier hashes so an ahead receiver can prove membership of
    # an older tip without keeping the underlying observation text.
    for name, node in network.nodes.items():
        relevant = set(_writers(network, name, inputs=True))
        for agent in _writers(network, name):
            chain = bytes.fromhex("".join(node.log.tips.get(agent, ())))
            db.execute(
                """INSERT INTO guard_history VALUES (?, ?, ?, ?)
                   ON CONFLICT(node, agent) DO UPDATE SET chain=excluded.chain
                   WHERE guard_history.chain != excluded.chain""",
                (name, agent, chain, int(agent in relevant)),
            )


def _has_guard(db: sqlite3.Connection) -> bool:
    app = db.execute("PRAGMA application_id").fetchone()[0]
    return app == GUARDED_APPLICATION or (
        app == _AUTHORITY
        and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='guard_history'"
        ).fetchone()
        is not None
    )


def _enable_guard(db: sqlite3.Connection, reviewed: _Network) -> None:
    if _has_guard(db):
        return
    db.execute("""CREATE TABLE guard_history (
        node TEXT NOT NULL, agent TEXT NOT NULL, chain BLOB NOT NULL, relevant INTEGER NOT NULL,
        PRIMARY KEY(node,agent)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE guard_epochs (
        request TEXT PRIMARY KEY NOT NULL REFERENCES requests(request),
        epoch INTEGER NOT NULL, digest TEXT NOT NULL) WITHOUT ROWID""")
    _index(db, reviewed)
    if db.execute("PRAGMA application_id").fetchone()[0] != _AUTHORITY:
        db.execute(f"PRAGMA application_id={GUARDED_APPLICATION}")


def _parse_packet(value: dict | str | bytes) -> dict:
    try:
        if isinstance(value, dict):
            value = canonical(value)
        if not isinstance(value, (str, bytes)) or len(value) > MAX_CHECKPOINT:
            raise WireError("expected checkpoint JSON of at most 256 KiB")
        raw = value.encode() if isinstance(value, str) else value
        data = decode(raw)
        expected = canonical(data).encode()
        if (
            not isinstance(data, dict)
            or len(raw) > MAX_CHECKPOINT
            or raw not in (expected, expected + b"\n")
        ):
            raise WireError("expected canonical checkpoint JSON")
        return data
    except WireError:
        raise
    except (ValueError, TypeError, RecursionError) as exc:
        raise WireError("invalid checkpoint") from exc


def _compare_node(
    db: sqlite3.Connection, name: str, writers: dict, inputs: bool
) -> tuple[bool, bool]:
    chains = dict(
        db.execute(
            "SELECT agent, chain FROM guard_history WHERE node=? AND relevant>=?",
            (name, int(inputs)),
        )
    )
    if not isinstance(writers, dict) or writers.keys() != chains.keys():
        raise WireError(f"checkpoint must include every declared writer at {name}")
    behind = fork = False
    total = 0
    for agent, tip in writers.items():
        if tip is None:
            continue
        if not (
            isinstance(tip, list)
            and len(tip) == 2
            and type(tip[0]) is int
            and 1 <= tip[0] <= MAX_EVENTS
            and isinstance(tip[1], str)
            and _DIGEST.fullmatch(tip[1])
        ):
            raise WireError(f"invalid checkpoint tip at {name}")
        total += tip[0]
        chain = chains[agent]
        end = tip[0] * 32
        if end > len(chain):
            behind = True
        elif chain[end - 32 : end].hex() != tip[1]:
            fork = True
    if total > MAX_EVENTS:
        raise WireError(f"too many checkpoint events at {name}")
    return behind, fork


def _compare(db: sqlite3.Connection, context: dict, capture: dict, packet: dict) -> dict:
    scope = context["guard"]
    if (
        packet.get("format") != _FORMAT
        or packet.get("scope") != scope
        or packet.get("node") != context["issued"]["node"]
    ):
        raise WireError("checkpoint differs from registered scope or target")
    check = {
        "scope": scope,
        "checkpoint": _hash(packet),
        "state": "ready",
        "behind": [],
        "fork": [],
        "unavailable": [],
    }
    basic = {"format", "scope", "node"}
    if context.get("ordered"):
        basic.add("epoch")
        check["epoch"] = _epoch(packet.get("epoch"))
    if scope == "snapshot":
        if (
            packet.keys() != basic | {"snapshot"}
            or not isinstance(packet["snapshot"], str)
            or not _DIGEST.fullmatch(packet["snapshot"])
        ):
            raise WireError("invalid snapshot checkpoint")
        if packet["snapshot"] != capture["fingerprint"]:
            check["state"] = "mismatch"
        return check

    selected = set(context["local"] if scope in ("inputs", "dependencies") else capture["nodes"])
    if (
        packet.keys() != basic | {"policy", "unavailable", "writers"}
        or packet["policy"] != _policy(capture, selected)
        or not isinstance(packet["writers"], dict)
        or packet["writers"].keys() != selected
    ):
        raise WireError("checkpoint differs from the expected network policies or dependency set")
    absent = packet["unavailable"]
    if (
        not isinstance(absent, list)
        or any(not isinstance(k, str) or k not in selected for k in absent)
        or absent != sorted(set(absent))
    ):
        raise WireError("invalid checkpoint availability")
    check["unavailable"] = sorted(selected & (set(absent) | set(capture["unavailable"])))
    for name in sorted(selected):
        behind, fork = _compare_node(db, name, packet["writers"][name], scope == "inputs")
        if fork:
            check["fork"].append(name)
        if behind:
            check["behind"].append(name)
    for reason in ("fork", "unavailable", "behind"):
        if check[reason]:
            check["state"] = reason
            break
    return check


def _gate(db: sqlite3.Connection, context: dict, capture: dict, packet: dict) -> dict:
    # A held request still learned something. Serialize that knowledge with
    # the decision so an older, delayed read cannot reopen the route.
    check = _compare(db, context, capture, packet)
    if "epoch" not in check:
        return check
    request = context["epoch_root"]
    previous = db.execute(
        "SELECT epoch,digest FROM guard_epochs WHERE request=?", (request,)
    ).fetchone()
    epoch, digest = check["epoch"], check["checkpoint"]
    if previous is None or epoch > previous[0]:
        db.execute(
            """INSERT INTO guard_epochs VALUES (?, ?, ?)
               ON CONFLICT(request) DO UPDATE SET epoch=excluded.epoch,digest=excluded.digest""",
            (request, epoch, digest),
        )
    elif epoch < previous[0]:
        check["state"] = "older"
    elif digest != previous[1]:
        raise WireError("checkpoint epoch already bound to a different checkpoint")
    check["minimum_epoch"] = epoch if previous is None else max(epoch, previous[0])
    return check
