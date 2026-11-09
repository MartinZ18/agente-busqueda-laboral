"""Open Claude Code ready to run /buscar-empleo with the cheapest tool setup.

    python buscar_empleo.py                      (Windows; or double-click buscar-empleo.bat)
    python3 buscar_empleo.py                     (macOS / Linux)
    python buscar_empleo.py priorizá empresas de producto
    python buscar_empleo.py --sin-chrome
    python buscar_empleo.py --dry-run            (print the command without running it)

Anything after `--` goes straight to `claude` (for example `-- -p` to run without
the interactive session).

Why a launcher: Claude Code loads the Chrome tools on demand by default, and that
mid-session load rewrites the whole prompt cache. Here every tool the search needs
is loaded up front and everything else is left out, which roughly halves the cost
of a search with Chrome (measured: US$0.60 -> US$0.35, 59 s -> 40 s).
Uses only the standard library.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVER = "mcp__busqueda-laboral__"
CHROME = "mcp__claude-in-chrome__"

SERVER_TOOLS = [
    "get_profile", "search_jobs", "search_many", "read_posting",
    "read_postings", "save_results", "register_browser_posting",
]
# save_profile belongs to /configurar-perfil; a search never writes the profile.
# read_external_posting reads any public URL: only /analizar-oferta uses it, with the user approving each call.
SERVER_TOOLS_DENIED = ["save_profile", "read_external_posting"]
CHROME_TOOLS = [
    "tabs_context_mcp", "tabs_create_mcp", "navigate", "get_page_text",
    "read_page", "find", "tabs_close_mcp",
]
# Everything the extension offers that a read-only search never needs
# (clicks, typing, forms, uploads, scripts). Listed so they are never loaded.
CHROME_TOOLS_DENIED = [
    "browser_batch", "computer", "file_upload", "form_input", "gif_creator",
    "javascript_tool", "list_connected_browsers", "read_console_messages",
    "read_network_requests", "resize_window", "select_browser", "switch_browser",
    "upload_image", "shortcuts_list", "shortcuts_execute", "update_plan",
]


def allowed_tools(chrome: bool) -> list[str]:
    allowed = [SERVER + t for t in SERVER_TOOLS] + ["Skill"]
    return allowed + [CHROME + t for t in CHROME_TOOLS] if chrome else allowed


def navigation_guard_settings() -> str:
    """--settings JSON with the hook that limits Chrome navigation to the job sites.

    The reading tools are approved up front, so this hook is what keeps a prompt
    injection in a posting from sending the agent to other sites where the user is
    signed in. Forward slashes work in both cmd and bash on Windows.
    """
    python = Path(sys.executable).as_posix()
    hook = (ROOT / "hooks" / "allow_job_sites.py").as_posix()
    return json.dumps({"hooks": {"PreToolUse": [{
        "matcher": CHROME + "navigate",
        "hooks": [{"type": "command", "command": f'"{python}" "{hook}"'}],
    }]}})


def build_command(claude: str, request: str, chrome: bool, passthrough: list[str]) -> list[str]:
    allowed = allowed_tools(chrome)
    denied = [SERVER + t for t in SERVER_TOOLS_DENIED]
    guard: list[str] = []
    if chrome:
        denied += [CHROME + t for t in CHROME_TOOLS_DENIED]
        guard = ["--settings", navigation_guard_settings()]
    prompt = f"/buscar-empleo {request}".strip()
    return [
        claude, prompt,
        "--chrome" if chrome else "--no-chrome",
        "--model", "sonnet",
        # Only this project's settings: the user's plugins and hooks add tokens to every turn.
        "--setting-sources", "project,local",
        "--mcp-config", str(ROOT / ".mcp.json"), "--strict-mcp-config",
        # Built-in tools: only Skill. No terminal, files or web in this session.
        "--tools", "Skill",
        "--allowedTools", ",".join(allowed),
        "--disallowedTools", ",".join(denied),
        *guard,
        *passthrough,
    ]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    passthrough: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, passthrough = argv[:cut], argv[cut + 1:]

    ap = argparse.ArgumentParser(description="Abre Claude Code listo para /buscar-empleo.")
    ap.add_argument("pedido", nargs="*", help="Pedido opcional para la búsqueda.")
    ap.add_argument("--sin-chrome", action="store_true", help="No usar Chrome ni preguntar por él.")
    ap.add_argument("--dry-run", action="store_true", help="Mostrar el comando sin ejecutarlo.")
    args = ap.parse_args(argv)

    if not (ROOT / ".mcp.json").is_file():
        print("Falta .mcp.json. Corré primero:  python setup_claude_code.py")
        return 1
    claude = shutil.which("claude")
    if claude is None:
        print("No se encontró Claude Code (`claude`). Instalalo: https://claude.com/claude-code")
        return 1

    request = " ".join(args.pedido)
    if args.sin_chrome and not request:
        # The skill asks about Chrome unless the request already answers it.
        request = "No uses Chrome."
    cmd = build_command(claude, request, chrome=not args.sin_chrome, passthrough=passthrough)

    if args.dry_run:
        print(subprocess.list2cmdline(cmd) if os.name == "nt" else " ".join(cmd))
        return 0
    if os.environ.get("ANTHROPIC_API_KEY"):
        print("Aviso: ANTHROPIC_API_KEY está definida, así que Claude Code va a usar esa API key "
              "en lugar de tu suscripción.")

    # Load every tool up front: an on-demand load mid-session rewrites the prompt cache.
    env = {**os.environ, "ENABLE_TOOL_SEARCH": "false"}
    return subprocess.run(cmd, cwd=ROOT, env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
