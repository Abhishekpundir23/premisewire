"""Read-only local MCP tools for documents, traces, decision briefs and pending reviews."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from typing import Any, Protocol

from . import (
    WireError,
    __version__,
    digest,
    evaluate,
    impact,
    investigate,
    make_event,
    parse,
    review,
)

_MODERN = "2026-07-28"
_LEGACY = ("2025-11-25", "2025-06-18")
_NS = "io.modelcontextprotocol/"
_SERVER = {"name": "premisewire", "version": __version__}
_CAPABILITIES: dict[str, Any] = {"tools": {}}
_CACHE = {"ttlMs": 0, "cacheScope": "private"}
_MAX_LINE = 65536

Json = dict[str, Any]


def _json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), allow_nan=False)


def _tool(name: str, description: str, *, optional: Json | None = None, **fields: Json) -> Json:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": fields | (optional or {}),
            "additionalProperties": False,
            "required": list(fields),
        },
        "annotations": {
            "readOnlyHint": True,
            "openWorldHint": False,
            "idempotentHint": True,
        },
    }


def _validate_args(schema: Json, args: Json) -> None:
    fields = schema["properties"]
    required = set(schema["required"])
    if not required <= args.keys() <= fields.keys():
        if not fields:
            raise WireError("This tool takes no arguments")
        if required == fields.keys():
            raise WireError("Expected exactly " + ", ".join(fields))
        raise WireError("Use only declared arguments and supply " + ", ".join(schema["required"]))
    for field, value in args.items():
        spec = fields[field]
        if spec["type"] == "array":
            if (
                not isinstance(value, list)
                or len(value) > spec["maxItems"]
                or any(not isinstance(v, str) or v not in spec["items"]["enum"] for v in value)
                or len(set(value)) != len(value)
            ):
                raise WireError("Choose a list of distinct input names for " + field)
        elif not isinstance(value, str) or value not in spec["enum"]:
            raise WireError(f"Choose a declared {field} from the tool schema")


def _summary(result: Json) -> Json:
    """Return direct dependencies only. Never pass free-form evidence to the client."""
    goal = result["goal"]
    node = result["nodes"][goal]
    brief: Json = {"goal": goal, "status": result["status"], "truncated": False}
    for sign in ("positive", "negative"):
        brief[sign] = node[sign][:8]
        if len(node[sign]) > 8:
            brief["truncated"] = True
    brief["frontier"] = {}
    for sign, paths in result["frontier"].items():
        brief["frontier"][sign] = paths[:3]
        if len(paths) > 3 or result["frontier_truncated"][sign]:
            brief["truncated"] = True

    direct = [rule for rule in result["rules"] if rule["head"].removeprefix("!") == goal]
    direct.sort(key=lambda rule: (not rule["fired"], rule["id"]))
    brief["rules"] = direct[:6]
    premises = {lit.removeprefix("!") for rule in brief["rules"] for lit in rule["body"]}
    brief["premises"] = {atom: result["nodes"][atom]["status"] for atom in sorted(premises)}
    if len(direct) > 6:
        brief["truncated"] = True
    # Reserve space for the snapshot, simulation and withdrawal metadata.
    if len(_json(brief)) > 7680:
        # Avoid returning half of a conjunctive premise set as a complete one.
        for key in ("rules", "premises", "frontier"):
            del brief[key]
        brief["truncated"] = True
    return brief


def _question_summary(result: Json) -> Json:
    """Keep the question and its outcomes together, even with many supporting IDs."""
    brief = {**result, "truncated": False}
    if result["question"] is not None:
        question = brief["question"] = result["question"].copy()
        for sign in ("positive", "negative"):
            ids = question[sign]
            question[sign + "_count"] = len(ids)
            question[sign] = ids[:8]
            if len(ids) > 8:
                brief["truncated"] = True
        if len(_json(brief)) > 8192:
            # A partial witness could suggest that fewer conditions suffice.
            del question["witness"]
            brief["truncated"] = True
    return brief


def _review_summary(result: Json, report_count: int) -> Json:
    """Keep conditional report IDs intact. No target maps, source text or issue details."""
    fields = (
        "goal",
        "snapshot",
        "review_id",
        "hypothetical",
        "status",
        "proposed",
        "preview",
        "possible",
        "settled",
        "mode",
        "next",
        "requires_assertion",
    )
    summary = {key: result[key] for key in fields}
    change = result["change"]
    summary.update(
        report_count=report_count,
        pending_count=len(result["pending"]),
        unresolved_count=len(result["unresolved"]),
        proposed_issue_count=len(result["proposed_issues"]),
        issue_count=len(result["issues"]),
        change=None if change is None else {key: change[key] for key in ("reports", "minimum")},
    )
    # The 32-report limit bounds both ID lists. Never truncate a condition or
    # part of a joint correction if a future format increases that limit.
    if len(_json(summary)) > 8192:
        raise WireError("review summary exceeds 8 KiB")
    return summary


class _Snapshot:
    def __init__(self, source: str, *, proposal: Json | None = None, decisions: Json | None = None):
        self.policy, self.events = parse(source)
        self.digest = digest(self.policy, self.events)
        inputs = {atom for atoms in self.policy.sources.values() for atom in atoms}
        atoms = inputs | {rule.head.removeprefix("!") for rule in self.policy.rules}
        goal = {"type": "string", "enum": sorted(atoms)}
        self.tools = {
            "inspect_state": _tool(
                "inspect_state",
                "Check a goal in the loaded snapshot. Returns direct support IDs, premise "
                "states, possible resolutions and the effects of single withdrawals.",
                goal=goal,
            ),
            "simulate_claim": _tool(
                "simulate_claim",
                "Add one hypothetical claim in isolation. Existing claims remain active. "
                "Use ! for explicit negation. No writes or external actions.",
                goal=goal,
                agent={"type": "string", "enum": sorted(self.policy.sources)},
                literal={
                    "type": "string",
                    "enum": sorted(inputs | {"!" + a for a in inputs}),
                },
            ),
            "next_question": _tool(
                "next_question",
                "Suggest which unresolved input to investigate and compare hypothetical "
                "outcomes. Status describes the snapshot. A null stable means the search "
                "was inconclusive. List unavailable inputs to hold them fixed for this "
                "call. No changes to evidence.",
                goal=goal,
                optional={
                    "unavailable": {
                        "type": "array",
                        "items": {"type": "string", "enum": sorted(inputs)},
                        "uniqueItems": True,
                        "maxItems": len(inputs),
                    }
                },
            ),
        }

        if proposal is not None:
            result = review(self.policy, self.events, proposal, decisions=decisions)
            self.review = _review_summary(result, len(proposal["reports"]))
            self.tools["inspect_review"] = _tool(
                "inspect_review",
                "Inspect the loaded draft. Only status describes committed evidence. "
                "Possible outcomes assume valid readings, including a yes or no for "
                "each report in requires_assertion. Settled is conditional, never approval.",
            )
        elif decisions is not None:
            raise WireError("review decisions require a proposal")

    def call(self, name: str, args: Json) -> Json:
        _validate_args(self.tools[name]["inputSchema"], args)
        if name == "inspect_review":
            return self.review
        goal = args["goal"]
        if name == "next_question":
            plan = investigate(
                self.policy, self.events, goal, unavailable=args.get("unavailable", ())
            )
            return _question_summary(plan)

        current = evaluate(self.policy, self.events, goal)
        if name == "inspect_state":
            summary = _summary(current)
            effects = impact(self.policy, self.events, goal)["changes"]
            summary["withdrawal_count"] = len(effects)
            summary["withdrawals"] = []
            for change in effects[:8]:
                row = {"id": change["id"], "status": change["status"]}
                if len(_json(summary)) + len(_json(row)) + 1 > 8000:
                    break
                summary["withdrawals"].append(row)
            if len(summary["withdrawals"]) < len(effects):
                summary["truncated"] = True
            return {"snapshot": self.digest, "hypothetical": False, **summary}

        event = make_event(
            self.policy,
            self.events,
            args["agent"],
            "assert",
            args["literal"],
            "hypothetical",
        )
        trial = evaluate(self.policy, (*self.events, event), goal)
        return {
            "snapshot": self.digest,
            "hypothetical": True,
            "claim": {"id": event.id, "literal": event.value},
            "before": current["status"],
            **_summary(trial),
        }


def _error(request_id: Any, code: int, message: str, **data: Any) -> Json:
    error: Json = {"code": code, "message": message}
    if data:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _client_info(value: Any) -> bool:
    return isinstance(value, dict) and all(
        isinstance(value.get(k), str) for k in ("name", "version")
    )


class _Trace:
    """A separate tool set with no source arguments or observation text."""

    def __init__(
        self,
        before: str,
        after: str,
        unavailable: Iterable[str],
        *,
        reply_for: str | None = None,
        request: str | None = None,
    ):
        from .followup import PROPOSALS
        from .network import _pair, _trace, _unavailable

        self.old, self.new = _pair(before, after)
        self.absent = _unavailable(self.new, unavailable)
        self.report = _trace(self.old, self.new, self.absent)
        self.pins = {f"{k}_snapshot": self.report[k]["fingerprint"] for k in ("before", "after")}
        self.tools = {
            "list_decisions": _tool(
                "list_decisions",
                "Find earlier decisions needing review. Changed means a different verdict, "
                "renew means the same verdict with different evidence, and blocked means "
                "a missing snapshot. Current decisions have matching receipts.",
            ),
            "inspect_decision": _tool(
                "inspect_decision",
                "Trace one decision to all affected sources. For a changed verdict, example "
                "lists one hypothetical group of original inputs sufficient to explain it. "
                "A null after means unavailable. No result grants approval.",
                node={"type": "string", "enum": sorted(self.new.nodes)},
            ),
            "check_followup": _tool(
                "check_followup",
                "Return a read-only review step for a previously supported recommendation. "
                "Supply a proposal to check it. A disagreement returns matches=false. "
                "This tool never changes evidence or authorizes an action.",
                node={"type": "string", "enum": sorted(self.new.nodes)},
                optional={"proposed": {"type": "string", "enum": list(PROPOSALS)}},
            ),
        }
        if (reply_for is None) != (request is None):
            raise WireError("supply both --reply-for and --request")
        if reply_for is not None and request is not None:
            from .reply import _issue

            # Bind the request before discovery. Tool arguments cannot change
            # its scope. Sorted ASCII fields give a canonical text block.
            reply = _issue(self.report, reply_for, request)
            self.reply = dict(sorted(reply.items()))
            self.tools["get_reply"] = _tool(
                "get_reply",
                "Read the host-selected review reply for delivery. Forward the exact "
                "text to the receiver for verification against the latest evidence. "
                "The reply alone grants no authority.",
            )
        self.examples: dict[str, Json] = {}

    def call(self, name: str, args: Json) -> Json:
        from .network import _explain

        _validate_args(self.tools[name]["inputSchema"], args)
        if name == "get_reply":
            return self.reply.copy()
        if name == "list_decisions":
            keys = ("review", "changed", "renew", "blocked", "current")
            return {**self.pins, **{k: self.report[k] for k in keys}}
        node = args["node"]
        if name == "check_followup":
            from .followup import _review_step

            # The host constructed this report directly from both snapshots.
            # Clients cannot substitute a report, a digest or an availability list.
            step = _review_step(self.report, node, args.get("proposed"))
            if len(_json(step)) > 8192:
                raise WireError("follow-up exceeds 8 KiB")
            return step
        change = self.report["nodes"][node]
        summary = {
            **self.pins,
            "node": node,
            "goal": self.new.nodes[node].goal,
            "before": self.report["before"]["nodes"][node]["status"],
            "after": self.report["after"]["nodes"][node]["status"],
            **change,
        }
        if change["state"] == "changed":
            if node not in self.examples:
                why = _explain(self.old, self.new, node, self.absent)
                # One whole group fits the 8 KiB budget at the exact limit.
                # For larger searches never show a partial group as sufficient.
                self.examples[node] = {
                    "example": why["sets"][0] if why["minimum"] else None,
                    "total": why["total"],
                    "minimum": why["minimum"],
                }
            summary.update(self.examples[node])
        if len(_json(summary)) > 8192:
            raise WireError("decision summary exceeds 8 KiB")
        return summary


def _brief_schema() -> Json:
    """Describe the verified output independently of the optional submitted JSON."""
    from .brief import _CLAIM, _DECISIONS, _REASONS

    def closed(**fields):
        return {
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        }

    def enum(*items):
        return {"type": "string", "enum": list(items)}

    name = {"type": "string", "pattern": r"^[a-z][a-z0-9_-]{0,47}$"}
    pin = {"type": "string", "pattern": r"^[0-9a-f]{64}$"}
    rev = {"type": "integer", "minimum": 1, "maximum": 2**53 - 1}

    def nullable(field):
        return {"anyOf": [field, {"type": "null"}]}

    status = enum("supported", "unknown", "conflict", "refuted")
    claim = closed(
        format=enum(_CLAIM),
        request=name,
        node=name,
        time=enum("now"),
        decision=enum(*_DECISIONS),
        revision=nullable(rev),
        citation=pin,
    )
    return closed(
        format=enum("premisewire/brief/1"),
        claim=claim,
        explanation=enum(*_REASONS.values()),
        comparison=closed(
            outcome=enum("absent", "matched", "mismatch", "invalid"),
            differences={"type": "array", "uniqueItems": True, "items": enum(*claim["properties"])},
        ),
        assessment=closed(
            format=enum("premisewire/assessment/1"),
            request=name,
            authority=name,
            destination=name,
            node=name,
            at_acceptance=closed(
                revision=rev, snapshot=pin, status=status, decision=enum("rely", "reject")
            ),
            now=closed(
                revision=nullable(rev),
                snapshot=nullable(pin),
                status=nullable(status),
                same_evidence=nullable({"type": "boolean"}),
                decision=enum(*_DECISIONS),
                availability=enum("available", "missing_inputs", "authority_unreachable"),
                missing={"type": "array", "uniqueItems": True, "items": name, "maxItems": 32},
            ),
        ),
    )


class _Brief:
    """One host-selected assessment per server lifetime. No client file reads."""

    def __init__(self, wire: dict | str | bytes, **trusted):
        from .brief import present_acceptance
        from .protocol import canonical

        # A fresh copy on every call prevents accidental cross-request mutation.
        self._snapshot = canonical(present_acceptance(wire, **trusted))
        tool = _tool(
            "get_brief",
            "Read the checked decision at the host's fixed publication. Use claim for "
            "the current result at that revision. The optional proposal is canonical "
            "claim JSON, up to 512 bytes. A match covers only the claim fields. "
            "This tool does not poll for updates, verify prose or authorize any action.",
            optional={"proposal": {"type": "string"}},
        )
        tool["outputSchema"] = _brief_schema()
        self.tools = {"get_brief": tool}

    def call(self, name: str, args: Json) -> Json:
        from .brief import _compare

        if args.keys() - {"proposal"} or (
            "proposal" in args and not isinstance(args["proposal"], str)
        ):
            raise WireError("Only an optional proposal string is accepted")
        result = json.loads(self._snapshot)
        result["comparison"] = _compare(result["claim"], args.get("proposal"))
        return result


def serve_brief(wire: dict | str | bytes, **trusted) -> None:
    """Verify the fixed archive and current publication before accepting requests."""
    _serve(_Server(_Brief(wire, **trusted)))


class _Tools(Protocol):
    tools: dict[str, Json]

    def call(self, name: str, args: Json) -> Json: ...


class _Server:
    def __init__(self, snapshot: _Tools):
        self.snapshot = snapshot
        self.legacy_initialized = False
        self.legacy_ready = False

    def handle(self, request: Any) -> Json | None:
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            return _error(None, -32600, "Invalid request")
        method = request.get("method")
        if not isinstance(method, str):
            return _error(None, -32600, "Invalid method")
        params = request.get("params", {})
        if "id" not in request:
            if method == "notifications/initialized" and self.legacy_initialized:
                self.legacy_ready = True
            return None
        rid = request["id"]
        if type(rid) not in (str, int):
            return _error(None, -32600, "Invalid request ID")
        if not isinstance(params, dict) or not isinstance(params.get("_meta", {}), dict):
            return _error(rid, -32602, "Expected object parameters and metadata")

        meta = params.get("_meta", {})
        modern = _NS + "protocolVersion" in meta or _NS + "clientCapabilities" in meta
        if modern:
            version = meta.get(_NS + "protocolVersion")
            if (
                not isinstance(version, str)
                or not isinstance(meta.get(_NS + "clientCapabilities"), dict)
                or (_NS + "clientInfo" in meta and not _client_info(meta[_NS + "clientInfo"]))
            ):
                return _error(rid, -32602, "Invalid MCP request metadata")
            if version != _MODERN:
                return _error(
                    rid,
                    -32022,
                    "Unsupported protocol version",
                    supported=[_MODERN, *_LEGACY],
                    requested=version,
                )
        elif method == "initialize":
            version = params.get("protocolVersion")
            if (
                self.legacy_initialized
                or not isinstance(version, str)
                or not _client_info(params.get("clientInfo"))
                or not isinstance(params.get("capabilities"), dict)
            ):
                return _error(rid, -32602, "Invalid or repeated initialization")
            self.legacy_initialized = True
            return {
                "jsonrpc": "2.0",
                "id": rid,
                "result": {
                    "protocolVersion": version if version in _LEGACY else _LEGACY[0],
                    "serverInfo": _SERVER,
                    "capabilities": _CAPABILITIES,
                },
            }
        elif not self.legacy_ready and not (self.legacy_initialized and method == "ping"):
            return _error(rid, -32602, "Missing MCP metadata or initialization")

        result: Json = {}
        if modern:
            result.update(resultType="complete", _meta={_NS + "serverInfo": _SERVER})
        if modern and method == "server/discover":
            result.update(
                supportedVersions=[_MODERN, *_LEGACY],
                capabilities=_CAPABILITIES,
                **_CACHE,
            )
        elif method == "tools/list":
            if "cursor" in params:
                return _error(rid, -32602, "No additional pages")
            result["tools"] = list(self.snapshot.tools.values())
            if modern:
                result.update(_CACHE)
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments", {})
            if not isinstance(name, str) or name not in self.snapshot.tools:
                return _error(rid, -32602, "Unknown tool")
            if not isinstance(args, dict):
                return _error(rid, -32602, "Expected object arguments")
            try:
                data = self.snapshot.call(name, args)
            except WireError as exc:
                result.update(content=[{"type": "text", "text": str(exc)}], isError=True)
            else:
                result.update(
                    structuredContent=data,
                    content=[{"type": "text", "text": _json(data)}],
                    isError=False,
                )
        elif method != "ping":
            return _error(rid, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": rid, "result": result}


def _invalid_number(value: str) -> None:
    raise ValueError("Invalid numeric constant")


def _unique_fields(pairs: list[tuple[str, Any]]) -> Json:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON member")
    return obj


def serve(source: str, *, proposal: Json | None = None, decisions: Json | None = None) -> None:
    """Validate the snapshot and any opt-in review before accepting requests."""
    _serve(_Server(_Snapshot(source, proposal=proposal, decisions=decisions)))


def serve_trace(
    before: str,
    after: str,
    *,
    unavailable: Iterable[str] = (),
    reply_for: str | None = None,
    request: str | None = None,
) -> None:
    """Serve a fixed comparison and an optional host-selected reply."""
    trace = _Trace(before, after, unavailable, reply_for=reply_for, request=request)
    _serve(_Server(trace))


def _serve(server: _Server) -> None:
    stream = sys.stdin.buffer
    while line := stream.readline(_MAX_LINE + 1):
        if len(line) > _MAX_LINE:
            while line and not line.endswith(b"\n"):
                line = stream.readline(_MAX_LINE + 1)
            response = _error(None, -32600, "Request exceeds 64 KiB")
        else:
            try:
                request = json.loads(
                    line.decode("utf-8"),
                    parse_constant=_invalid_number,
                    object_pairs_hook=_unique_fields,
                )
            except (ValueError, RecursionError):
                response = _error(None, -32700, "Parse error")
            else:
                response = server.handle(request)
        if response is not None:
            sys.stdout.buffer.write((_json(response) + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()


def main() -> int:
    from .cli import main as cli_main

    return cli_main(["mcp", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
