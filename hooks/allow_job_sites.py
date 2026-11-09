"""PreToolUse hook: Claude in Chrome may only navigate to the job sites in BROWSER_DOMAINS.

buscar_empleo.py approves the Chrome reading tools up front, so without this guard a
prompt injection inside a posting could send the agent to any site where the user is
signed in (mail, bank) and leak what it reads through the next URL. Blocking navigation
closes that path: the extension's other tools only act on tabs of its own group.

Reads the hook JSON on stdin. Exit 0 allows; exit 2 blocks and the reason on stderr goes
back to Claude. Anything unexpected blocks (fails closed). Standard library only.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

DOMAINS_FILE = Path(__file__).resolve().parent.parent / "agent" / "browser_domains.py"
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
# Path prefixes the agent may open on each allowed domain (the job search and posting pages).
NAVIGATION_PATHS = {
    "linkedin.com": ("/jobs",),
    "bumeran.com.ar": ("/empleos",),
    "zonajobs.com.ar": ("/empleos",),
}


def _load_checker():
    # Load the module by path: importing the `agent` package would pull in the project's dependencies.
    spec = importlib.util.spec_from_file_location("browser_domains", DOMAINS_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.check_browser_url


def reason_to_block(payload: object) -> str | None:
    """None when the navigation is allowed; otherwise the reason it is blocked."""
    if not isinstance(payload, dict):
        return "Entrada del hook no válida."
    tool_input = payload.get("tool_input")
    url = tool_input.get("url") if isinstance(tool_input, dict) else None
    if not isinstance(url, str) or not url.strip():
        return "Falta la URL."
    url = url.strip()
    # navigate accepts URLs without a protocol and defaults to https. Anything else
    # (back, forward, javascript:, file:) becomes an invalid host and is blocked.
    if not _SCHEME.match(url):
        url = "https://" + url
    try:
        _, _, domain = _load_checker()(url)
    except ValueError as exc:
        return str(exc)
    # Only the job sections: the rest of these sites has redirectors (for example
    # linkedin.com/redir/...) that would take the tab anywhere after the check.
    path = urlsplit(url).path.lower()
    # Chrome resolves dot segments before navigating (/jobs/../redir/x opens /redir/x), so a
    # path that could be rewritten is blocked before the prefix check.
    if any(t in path for t in ("%2f", "%5c", "//")) or any(
        seg.replace("%2e", ".") in (".", "..") for seg in path.split("/")
    ):
        return "La ruta de la URL no puede tener segmentos '.' o '..' ni barras codificadas."
    if not any(path == p or path.startswith((p + "/", p + "-", p + ".")) for p in NAVIGATION_PATHS[domain]):
        return f"En {domain} solo se puede navegar por {', '.join(NAVIGATION_PATHS[domain])}."
    return None


def main() -> int:
    try:
        # Claude Code sends UTF-8; sys.stdin would decode with the locale (cp1252 on Windows).
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        reason = reason_to_block(payload)
    except Exception as exc:  # noqa: BLE001 - any failure must block, never allow
        reason = f"No se pudo validar la navegación ({type(exc).__name__})."
    if reason is None:
        return 0
    sys.stderr.buffer.write(f"Navegación bloqueada: {reason} Solo se puede navegar a LinkedIn, Bumeran o ZonaJobs.\n".encode("utf-8"))
    return 2


if __name__ == "__main__":
    sys.exit(main())
