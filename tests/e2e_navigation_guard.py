"""E2E for the Chrome navigation guard (hooks/allow_job_sites.py) and its wiring in buscar_empleo.py.

    python tests/e2e_navigation_guard.py

Runs the hook as Claude Code does: hook JSON on stdin, exit code 0 (allow) or 2 (block).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "hooks" / "allow_job_sites.py"
sys.path.insert(0, str(ROOT))

import buscar_empleo  # noqa: E402

NAV = "mcp__claude-in-chrome__navigate"

ALLOWED = [
    "https://www.linkedin.com/jobs/search/?keywords=python&location=Argentina",
    "https://www.linkedin.com/jobs/view/4415464366/",
    "www.linkedin.com/jobs/search/?keywords=python",  # navigate defaults to https
    "linkedin.com/jobs",
    "https://WWW.LinkedIn.com./jobs/",
    "https://www.bumeran.com.ar/empleos-busqueda-python.html",
    "https://www.zonajobs.com.ar/empleos.html",
    "https://ar.linkedin.com/jobs/view/123/",
    "https://www.linkedin.com/jobs/search/?keywords=Ánalista&location=Córdoba",  # raw non-ASCII
    "www.linkedin.com/jobs/search/?ref=https://x.com",  # '://' only in the query
    "https://www.linkedin.com/jobs",
    "https://www.bumeran.com.ar/empleos/desarrollador-python-1234.html",
]

BLOCKED = [
    "https://mail.google.com/mail/u/0/",
    "https://www.linkedin.com.attacker.com/jobs",
    "https://attackerlinkedin.com/",
    "https://linkedin.com@attacker.com/",
    "https://www.linkedin.com:8443/jobs",
    "http://www.linkedin.com/jobs",
    "javascript:alert(1)",
    "file:///C:/Users/x/secret.txt",
    "chrome://settings",
    "back",
    "forward",
    "https://www.linkedin.com\\@attacker.com/",
    "https://attacker.com/?q=https://www.linkedin.com/",
    "https://xn--linkedn-yxa.com/",
    "",
    # Allowed domains, but outside the job sections (redirectors, account pages).
    "https://www.linkedin.com/redir/redirect?url=https%3A%2F%2Fattacker.com",
    "https://www.linkedin.com/safety/go?url=https%3A%2F%2Fattacker.com",
    "https://www.linkedin.com/messaging/",
    "https://www.linkedin.com/jobsx",
    "https://www.linkedin.com/",
    "https://www.bumeran.com.ar/postulantes/perfil",
    # Paths Chrome would rewrite out of the job section.
    "https://www.linkedin.com/jobs/../redir/redirect?url=https%3A%2F%2Fattacker.com",
    "https://www.linkedin.com/jobs/%2e%2e/redir/redirect?url=x",
    "https://www.linkedin.com/jobs/%2E./safety/go?url=x",
    "https://www.linkedin.com/jobs/./../messaging/",
    "https://www.linkedin.com/jobs/..%2fredir/redirect",
    "https://www.linkedin.com/jobs%5c..%5credir",
    "https://www.linkedin.com/jobs//attacker.com",
    "www.linkedin.com/jobs/../redir/redirect",
]


def run_hook(stdin: str) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, str(HOOK)], input=stdin.encode("utf-8"), capture_output=True, timeout=20)
    return proc.returncode, proc.stderr.decode("utf-8", "replace")


def payload(url: object) -> str:
    return json.dumps({"tool_name": NAV, "tool_input": {"url": url}})


def main() -> int:
    failures: list[str] = []

    for url in ALLOWED:
        code, err = run_hook(payload(url))
        if code != 0:
            failures.append(f"debía permitir {url!r}: código {code}, {err.strip()}")

    for url in BLOCKED:
        code, err = run_hook(payload(url))
        if code != 2 or "Navegación bloqueada" not in err:
            failures.append(f"debía bloquear {url!r}: código {code}, {err.strip()!r}")

    malformed = ["", "no es json", "[]", json.dumps({"tool_name": NAV}), json.dumps({"tool_input": {"url": 5}})]
    for raw in malformed:
        code, _ = run_hook(raw)
        if code != 2:
            failures.append(f"entrada rota {raw!r} debía bloquear: código {code}")

    # Wiring: the launcher attaches the hook only when Chrome is on, with absolute paths that exist.
    with_chrome = buscar_empleo.build_command("claude", "", chrome=True, passthrough=[])
    without = buscar_empleo.build_command("claude", "", chrome=False, passthrough=[])
    if "--settings" not in with_chrome:
        failures.append("con Chrome, el lanzador no pasa --settings con el hook")
    else:
        settings = json.loads(with_chrome[with_chrome.index("--settings") + 1])
        entry = settings["hooks"]["PreToolUse"][0]
        command = entry["hooks"][0]["command"]
        paths = [p for p in command.split('"') if p.strip()]
        if entry["matcher"] != NAV:
            failures.append(f"matcher inesperado: {entry['matcher']}")
        if not all(Path(p).is_file() for p in paths):
            failures.append(f"el comando del hook apunta a rutas que no existen: {command}")
    if "--settings" in without:
        failures.append("sin Chrome, el lanzador no debería pasar el hook")

    total = len(ALLOWED) + len(BLOCKED) + len(malformed) + 1
    if failures:
        print(f"FALLAS ({len(failures)}):")
        for f in failures:
            print(" -", f)
        return 1
    print(f"OK: {total} casos (permitidas {len(ALLOWED)}, bloqueadas {len(BLOCKED)}, entradas rotas {len(malformed)}, conexión del lanzador)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
