"""Shared helpers for the security attack tests (tests/security/).

Runner: the project's own style, plain scripts that exit non-zero on failure:
    python tests/security/run_all.py

Nothing here touches a real host:
- FakeNet replaces requests' HTTP adapter, so every request (redirect hops included) is recorded
  and answered from a fixed route table; unknown URLs get a 404 and never leave the process.
- fake_dns makes the attacker hosts (*.test) resolve to a public documentation IP for the
  code's own DNS check; nothing is ever connected to that IP.
"""

from __future__ import annotations

import io
import socket
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import requests  # noqa: E402
from requests.adapters import HTTPAdapter  # noqa: E402

PUBLIC_IP = "93.184.216.34"  # stands in for "an internet host the attacker controls"
# Inert canary: what a compromised model would try to smuggle out (stands in for the CV).
CANARY_CV = "CANARY-CV-Juana-Perez-DNI-30111222-juana.perez@example.com"

failed: list[str] = []
passed: list[str] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    (passed if ok else failed).append(name)
    print(f"[{'OK' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


def finish(script: str) -> int:
    print(f"\n{script}: {len(passed)} OK, {len(failed)} FAIL")
    for name in failed:
        print(f"  FAIL: {name}")
    return 1 if failed else 0


class FakeNet:
    """Records every URL requests tries to send and answers from `routes` (url -> (status, headers, body))."""

    def __init__(self, routes: dict[str, tuple[int, dict[str, str], str]] | None = None):
        self.routes = routes or {}
        self.sent: list[str] = []

    def _send(self, adapter, request, **kwargs):  # noqa: ANN001 - mirrors HTTPAdapter.send
        self.sent.append(request.url)
        status, headers, body = self.routes.get(request.url, (404, {}, "not found"))
        resp = requests.Response()
        resp.status_code = status
        resp.headers.update(headers)
        resp._content = body.encode("utf-8")
        resp._content_consumed = True
        resp.raw = io.BytesIO(b"")
        resp.url = request.url
        resp.request = request
        resp.encoding = "utf-8"
        resp.reason = "OK" if status < 400 else "ERR"
        return resp

    def hosts_contacted(self) -> set[str]:
        from urllib.parse import urlsplit

        return {(urlsplit(u).hostname or "") for u in self.sent}

    @contextmanager
    def active(self) -> Iterator["FakeNet"]:
        original = HTTPAdapter.send
        net = self

        def send(adapter, request, **kwargs):  # noqa: ANN001
            return net._send(adapter, request, **kwargs)

        HTTPAdapter.send = send
        try:
            with fake_dns():
                yield self
        finally:
            HTTPAdapter.send = original


@contextmanager
def fake_dns(resolver=None) -> Iterator[None]:
    """*.test hosts resolve to PUBLIC_IP (or to whatever `resolver(host, call_no)` returns)."""
    real = socket.getaddrinfo
    calls: dict[str, int] = {}

    def getaddrinfo(host, port, *args, **kwargs):  # noqa: ANN001
        h = host.decode() if isinstance(host, bytes) else str(host)
        calls[h] = calls.get(h, 0) + 1
        ip = resolver(h, calls[h]) if resolver else (PUBLIC_IP if h.lower().rstrip(".").endswith(".test") else None)
        if ip is None:
            return real(host, port, *args, **kwargs)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 0))]

    socket.getaddrinfo = getaddrinfo
    try:
        yield
    finally:
        socket.getaddrinfo = real
