"""Local, stateless replay workbench. No filesystem paths accepted over HTTP."""

from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.resources import files

from . import WireError, canonical, evaluate, packet, parse
from .investigation import _plan
from .protocol import MAX_PACKET, decode

SAMPLES = [
    ("Release review", "release", "release.ready", 4),
    ("Return exception", "returns", "refund.ready", 5),
    ("Delivery review", "delivery", "delivery.verified", 0),
]

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/review": ("review.html", "text/html; charset=utf-8"),
    "/review.js": ("review.js", "text/javascript; charset=utf-8"),
    "/review.css": ("review.css", "text/css; charset=utf-8"),
    "/studio.js": ("studio.js", "text/javascript; charset=utf-8"),
    "/studio.css": ("studio.css", "text/css; charset=utf-8"),
}


def sample(name, extension=".pw"):
    return files("premisewire").joinpath("samples", name + extension).read_text(encoding="utf-8")


def examples():
    return {
        "examples": [
            {"name": title, "source": sample(key), "goal": goal, "step": step}
            for title, key, goal, step in SAMPLES
        ]
    }


def review_reports(request):
    from . import review

    if (
        not isinstance(request, dict)
        or set(request) - {"source", "proposal", "decisions"}
        or not isinstance(request.get("proposal"), str)
        or not isinstance(request.get("source"), str)
        or ("decisions" in request and not isinstance(request["decisions"], (str, dict)))
    ):
        raise WireError("expected source and proposal text, with optional decisions")
    # Parse the original JSON here. A browser parse would silently accept duplicate keys.
    proposal = decode(request["proposal"])
    policy, events = parse(request["source"])
    decisions = request.get("decisions")
    if isinstance(decisions, str):
        decisions = decode(decisions)
        if not isinstance(decisions, dict):
            raise WireError("expected a saved decisions object")
    result = review(policy, events, proposal, decisions=decisions)
    return {
        "goal": proposal["goal"],
        "reports": proposal["reports"],
        "result": result,
        "choices": decisions["choices"] if decisions is not None else {},
    }


def replay(request):
    if (
        not isinstance(request, dict)
        or set(request) - {"source", "goal", "step", "unavailable"}
        or not isinstance(request.get("unavailable", []), list)
        or not isinstance(request.get("goal"), str)
    ):
        raise WireError("expected source, goal and optional step or unavailable input list")
    policy, events = parse(request.get("source"))
    goal, step = request["goal"], request.get("step", len(events))
    if type(step) is not int or not 0 <= step <= len(events):
        raise WireError(f"step must be between 0 and {len(events)}")
    current = events[:step]
    result = evaluate(policy, current, goal)
    previous = evaluate(policy, current[:-1], goal)["nodes"] if step else result["nodes"]
    envelope = packet(policy, current)
    unavailable = request.get("unavailable", [])
    return {
        **result,
        "investigation": _plan(policy, result, envelope["digest"], unavailable),
        "unavailable": unavailable,
        "step": step,
        "total": len(events),
        "digest": envelope["digest"],
        "envelope": envelope,
        "events": [{"id": e.id, **asdict(e)} for e in events],
        "changed": [atom for atom, data in result["nodes"].items() if data != previous[atom]],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "PremiseWire"

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body, mime="application/json; charset=utf-8"):
        if not isinstance(body, bytes):
            body = canonical(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _local(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin", "http://" + host) != "http://" + host
        ):
            self._send(403, {"error": "use the printed loopback URL"})
            return False
        return True

    def do_GET(self):
        if not self._local():
            return
        if self.path == "/api/examples":
            self._send(200, examples())
        elif self.path == "/api/review-example":
            self._send(200, {"source": sample("visit"), "proposal": sample("visit", ".json")})
        elif self.path in ASSETS:
            name, mime = ASSETS[self.path]
            asset = files("premisewire").joinpath("static", name)
            if asset.is_file():
                self._send(200, asset.read_bytes(), mime)
            else:
                self._send(404, {"error": "missing asset"})
        elif self.path == "/favicon.ico":
            self._send(204, b"")
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._local():
            return
        handler = {"/api/evaluate": replay, "/api/review": review_reports}.get(self.path)
        if handler is None:
            return self._send(404, {"error": "not found"})
        if self.headers.get_content_type() != "application/json":
            return self._send(415, {"error": "expected application/json"})
        length = self.headers.get("Content-Length", "")
        if (
            not length.isascii()
            or not length.isdigit()
            or len(length) > 8
            or int(length) > MAX_PACKET
        ):
            return self._send(413, {"error": "expected at most 8 MiB"})
        try:
            result = handler(decode(self.rfile.read(int(length))))
        except WireError as exc:
            return self._send(400, {"error": str(exc)})
        self._send(200, result)


def serve(port, *, launch=False):
    if not 0 <= port <= 65535:
        raise WireError("port must be in 0–65535")
    with HTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"PremiseWire Studio   http://127.0.0.1:{server.server_port}/", flush=True)
        if launch:
            import webbrowser

            webbrowser.open(f"http://127.0.0.1:{server.server_port}/")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
