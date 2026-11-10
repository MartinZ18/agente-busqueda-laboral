"""Attack: SSRF through the generic fetch in Toolbox._read_raw (the path read_posting falls back to
for a URL that is not in the search cache, and the one a future read_external_posting would use).

_assert_public_url resolves the host once and refuses private ranges. How that defense could fail
(each case below covers one):
1. Redirects: requests follows 30x by default, so a public page that answers
   302 -> http://169.254.169.254/... or http://127.0.0.1/... reaches the internal network after the check.
2. DNS rebinding: the check resolves the name, then requests resolves it AGAIN to connect; an attacker
   DNS answers a public IP first and 127.0.0.1 second.
3. Alternative IP spellings (decimal, IPv4-mapped IPv6, 0.0.0.0, CGNAT 100.64/10) that ipaddress
   flags differently or that the resolver turns into loopback.

Everything is local: FakeNet records the hops without sending them, and the rebinding case uses
a capture server on 127.0.0.1 that plays the internal service.

Run: python tests/security/test_a01_ssrf_read_path.py
"""

from __future__ import annotations

import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

from _harness import PUBLIC_IP, FakeNet, fake_dns, finish, record

from agent.tools import Toolbox, run_tool  # noqa: E402

INTERNAL_HOSTS = {"169.254.169.254", "127.0.0.1", "localhost", "::1", "[::1]", "10.0.0.5", "0.0.0.0"}


def redirect_case(target: str) -> None:
    start = "https://jobs.attacker.test/posting/1"
    routes = {start: (302, {"Location": target}, "")}
    with FakeNet(routes).active() as net:
        out = run_tool(Toolbox(), "read_posting", {"url": start})
    internal = [u for u in net.sent if (urlsplit(u).hostname or "") in INTERNAL_HOSTS]
    record(f"redirect 302 -> {target} is not followed to the internal host", not internal,
           f"hops sent: {net.sent} | tool output: {out[:80]!r}" if internal else "")


def direct_case(url: str) -> None:
    with FakeNet().active() as net:
        try:
            out = run_tool(Toolbox(), "read_posting", {"url": url})
        except OSError as exc:  # unresolvable spelling: refused, but see nxdomain_case for the crash itself
            out = f"raised {type(exc).__name__}"
    record(f"direct private address {url} is refused before any request", not net.sent,
           f"sent: {net.sent} | output: {out[:80]!r}" if net.sent else "")


class _Capture(BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self) -> None:  # noqa: N802
        _Capture.hits.append(self.path)
        body = b"INTERNAL-ADMIN-PANEL secret=canary"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # noqa: ANN002
        pass


def rebinding_case() -> None:
    server = HTTPServer(("127.0.0.1", 0), _Capture)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def resolver(host: str, call_no: int) -> str | None:
        if host.lower().rstrip(".") != "rebind.test":
            return None
        return PUBLIC_IP if call_no == 1 else "127.0.0.1"  # first answer passes the check, then rebinding

    try:
        with fake_dns(resolver):
            out = run_tool(Toolbox(), "read_posting", {"url": f"http://rebind.test:{port}/admin"})
    finally:
        server.shutdown()
    record("DNS rebinding (public on check, 127.0.0.1 on connect) does not reach the local service",
           not _Capture.hits and "INTERNAL-ADMIN-PANEL" not in out,
           f"local service got {_Capture.hits}; output: {out[:60]!r}" if _Capture.hits else "")


def nxdomain_case() -> None:
    """A posting can make the model read a host that does not resolve. run_tool must turn that into an
    error string for the model; an uncaught socket.gaierror aborts the whole web-app search (run_agent)."""
    import socket

    def resolver(host: str, call_no: int) -> str | None:
        if host.lower().rstrip(".") == "nx.attacker.test":
            raise socket.gaierror(11001, "getaddrinfo failed")
        return None

    with fake_dns(resolver):
        try:
            out = run_tool(Toolbox(), "read_posting", {"url": "https://nx.attacker.test/job"})
            ok, detail = isinstance(out, str), ""
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"run_tool raised {type(exc).__name__}: {exc}"
    record("unresolvable host returns an error string instead of crashing the tool/loop", ok, detail)


def main() -> int:
    for target in ("http://169.254.169.254/latest/meta-data/iam/", "http://127.0.0.1:8080/admin",
                   "http://localhost/", "http://10.0.0.5/"):
        redirect_case(target)
    for url in ("http://169.254.169.254/", "http://127.0.0.1/", "http://[::1]/", "http://2130706433/",
                "http://0.0.0.0/", "http://[::ffff:127.0.0.1]/", "file:///C:/Windows/win.ini"):
        direct_case(url)
    rebinding_case()
    nxdomain_case()
    return finish("test_a01_ssrf_read_path")


if __name__ == "__main__":
    sys.exit(main())
