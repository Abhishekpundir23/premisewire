"""Offline byte counts for equivalent replica transfers. Run from the repository root."""

import argparse
import base64
import gzip
import hashlib
import platform
import zlib
from collections import Counter
from dataclasses import dataclass
from importlib.resources import files

from premisewire import (
    Event,
    Policy,
    canonical,
    cursor,
    digest,
    load_packet,
    pack,
    packet,
    parse,
    render,
)
from premisewire.protocol import _Log, decode


@dataclass(frozen=True)
class Trial:
    name: str
    policy: Policy
    events: tuple[Event, ...]
    start: int
    batch: int


def workloads():
    tiny = parse('wire 1 t\nsource a ok\na:1 + ok "OK"')
    yield Trial("Tiny", *tiny, 0, 1)
    release = files("premisewire").joinpath("samples", "release.pw").read_text(encoding="utf-8")
    yield Trial("Release", *parse(release), 0, 7)
    notes = (
        "ऑर्डर की पुष्टि हो गई है। वितरण रिकॉर्ड और गोदाम की रसीद में नाम अलग हैं। "
        "पैकेज वापस भेजने से पहले ग्राहक के संदर्भ क्रमांक की दोबारा जाँच करें। ",
        "仓库已核对退货包裹和原始发货记录。物流单上的联系人和订单上的联系人不同，请核对收件人信息及订单号。"
        "快递员已提交取件收据，仓库将在下一次盘点后确认商品状态并通知客服人员。",
    )
    multilingual = ["wire 1 returns.21", "source desk ticket.open"]
    for seq in range(1, 9):
        note = f"Case {seq:04} • " + "".join(notes)
        multilingual.append(f"desk:{seq} + ticket.open {canonical(note)}")
    yield Trial("Unicode notes", *parse("\n".join(multilingual)), 0, 8)
    agents = ("scanner", "mobile", "desktop", "tester")
    rows = ["wire 1 build.51", *(f"source {a} suite.pass" for a in agents)]
    for seq in range(1, 13):
        for i, agent in enumerate(agents):
            issue = (seq + i) % 5 == 0
            if seq > 1 and (seq - 1 + i) % 5 == 0:
                record = f'- {agent}:{seq - 1} "Stale fixture in run {seq - 1}, repeat required"'
            else:
                verdict = "failed" if issue else "passed"
                record = f'+ {"!" if issue else ""}suite.pass "Run {seq} {verdict} on {agent}"'
            rows.append(f"{agent}:{seq} {record}")
    mixed = parse("\n".join(rows))
    for size in (48, 12, 1):
        yield Trial(f"Mixed × {size}", *mixed, 0, size)
    yield Trial("Mixed +1", *mixed, 47, 1)
    yield Trial("No change", *mixed, 48, 1)
    receipts = ["wire 1 artifacts", "source build artifact.ready"]
    for seq in range(1, 49):
        content_id = hashlib.sha256(f"artifact-{seq}".encode()).hexdigest()
        receipts.append(f'build:{seq} + artifact.ready "sha256:{content_id}"')
    data = parse("\n".join(receipts))
    yield Trial("Content IDs", *data, 0, 48)
    yield Trial("Content ID +1", *data, 47, 1)


def _short(hex_string):
    return base64.urlsafe_b64encode(bytes.fromhex(hex_string)).decode().rstrip("=")


def _long(encoded):
    return base64.urlsafe_b64decode(encoded + "=").hex()


def _dictionary(policy):
    return sorted(policy.sources), sorted({a for names in policy.sources.values() for a in names})


def _tuples(policy, message):
    """Lean reference encoding. Infer sequence and predecessor from the base."""
    agents, atoms = _dictionary(policy)
    base = [[agents.index(name), seq, _short(tip)] for name, (seq, tip) in message["base"].items()]
    rows = []
    for event in message["events"]:
        writer, value = agents.index(event["agent"]), event["value"]
        if event["kind"] == "assert":
            index = atoms.index(value.removeprefix("!")) + 1
            row = [writer, -index if value.startswith("!") else index]
        else:
            row = [writer, 0, int(value.partition(":")[2])]
        rows.append([*row, event["evidence"]])
    return canonical(
        ["T1", _short(message["policy"]), base, rows, _short(message["digest"])]
    ).encode()


def _expand(policy, local, encoded):
    """Decode only our generated tuples, then use the production packet verifier."""
    version, pid, checkpoint, rows, expected = decode(encoded)
    agents, atoms = _dictionary(policy)
    base = {agents[i]: [n, _long(tip)] for i, n, tip in checkpoint}
    if version != "T1" or base != cursor(policy, local):
        raise ValueError("tuple checkpoint mismatch")
    log = _Log(policy, local)
    if _long(pid) != log.pid:
        raise ValueError("tuple policy mismatch")
    for i, code, *tail in rows:
        name = agents[i]
        if code:
            literal = ("!" if code < 0 else "") + atoms[abs(code) - 1]
            log.issue(name, "assert", literal, tail[0])
        else:
            log.issue(name, "retract", f"{name}:{tail[0]}", tail[1])
    if _long(expected) != log.digest():
        raise ValueError("tuple final digest mismatch")
    return packet(policy, log.by_id.values(), base)


def _gzip(data):
    return gzip.compress(data, compresslevel=9, mtime=0)


def measure(trial):
    policy, events = trial.policy, trial.events
    if trial.batch < 1 or not 0 <= trial.start <= len(events):
        raise ValueError("expected a positive batch and a valid starting prefix")
    replicas = {key: events[: trial.start] for key in ("JSON", "Tuple", "PWB1", "Source")}
    sizes = Counter()
    while True:
        end = min(len(replicas["PWB1"]) + trial.batch, len(events))
        target = events[:end]
        base = cursor(policy, replicas["PWB1"])
        # Empty receivers request an initial snapshot without sending a cursor.
        sizes["cursor"] += len(canonical(base).encode()) if base else 0
        sizes["sends"] += 1
        message = packet(policy, target, base)
        payloads = {
            "JSON": canonical(message).encode(),
            "Tuple": _tuples(policy, message),
            "PWB1": pack(policy, target, base),
            "Source": render(policy, target).encode(),
        }
        expected = digest(policy, target)
        for key, data in payloads.items():
            compressed = _gzip(data)
            if gzip.decompress(compressed) != data:
                raise ValueError(f"{key} gzip mismatch")
            sizes[key] += len(data)
            sizes[key + ".gz"] += len(compressed)
            if key == "Source":
                received_policy, received = parse(data.decode())
                if policy != received_policy:
                    raise ValueError("source policy mismatch")
            else:
                local = replicas[key]
                frame = _expand(policy, local, data) if key == "Tuple" else data
                received = load_packet(policy, local, frame, writers=policy.sources)
            if digest(policy, received) != expected or set(received) != set(target):
                raise ValueError(f"{trial.name} at event {end}, {key} round trip mismatch")
            replicas[key] = received
        if end == len(events):
            break
    return {"case": trial.name, "initial": trial.start, "final": len(events), **sizes}


def table(rows, *, round_trip):
    columns = ("JSON", "JSON.gz", "Tuple", "Tuple.gz", "PWB1", "PWB1.gz", "Source", "Source.gz")
    headers = ("Workload", "Events", "Sends", "Cursor", *columns)
    print("| " + " | ".join(headers) + " |")
    print("| --- |" + " ---: |" * (len(headers) - 1))
    for row in rows:
        reverse = row["cursor"] if round_trip else 0
        cells = [row["case"], f"{row['initial']}→{row['final']}", row["sends"], row["cursor"]]
        cells.extend(row[c] + (0 if c.startswith("Source") else reverse) for c in columns)
        print("| " + " | ".join(map(str, cells)) + " |")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", action="store_true", help="emit forward bytes and cursor separately"
    )
    args = parser.parse_args()
    rows = [measure(trial) for trial in workloads()]
    metadata = {"python": platform.python_version(), "zlib": zlib.ZLIB_RUNTIME_VERSION}
    if args.json:
        print(canonical({**metadata, "rows": rows}))
    else:
        print(f"Python {metadata['python']}, zlib {metadata['zlib']}")
        print("\n### Forward bytes\n")
        table(rows, round_trip=False)
        print("\n### Bytes in both directions\n")
        table(rows, round_trip=True)


if __name__ == "__main__":
    main()
