"""One-time setup to use the agent from Claude Code, with no API key.

    python setup_claude_code.py      (Windows)
    python3 setup_claude_code.py     (macOS / Linux)

Creates .venv, installs the dependencies and writes .mcp.json pointing to this
machine's virtual environment. Uses only the standard library, so it runs before
anything is installed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
SERVER_NAME = "busqueda-laboral"


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main() -> int:
    if sys.version_info < (3, 10):
        print("Necesitás Python 3.10 o superior: https://www.python.org/downloads/")
        return 1

    if not venv_python().exists():
        print("Creando el entorno virtual (.venv)...")
        venv.create(VENV, with_pip=True)

    print("Instalando dependencias (puede tardar unos minutos la primera vez)...")
    subprocess.run(
        [str(venv_python()), "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")],
        check=True,
    )

    config = {
        "mcpServers": {
            SERVER_NAME: {
                "command": str(venv_python()),
                "args": ["-m", "agent.mcp_server"],
                "env": {"PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"},
            }
        }
    }
    (ROOT / ".mcp.json").write_text(json.dumps(config, indent=2), encoding="utf-8")

    print("\nListo. Ahora:")
    print(f"  1. Abrí Claude Code en esta carpeta:  cd \"{ROOT}\"  y  claude")
    print(f"  2. Aprobá el servidor MCP '{SERVER_NAME}' cuando te lo pregunte.")
    print("  3. Escribí /configurar-perfil")
    print("  4. Para buscar, cerrá Claude Code y corré:  python buscar_empleo.py  (más barato que /buscar-empleo)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
