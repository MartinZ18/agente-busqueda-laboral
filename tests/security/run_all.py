"""Run every security attack test. Exit code 1 if any check fails (a FAIL = confirmed hole).

    python tests/security/run_all.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    worst = 0
    for script in sorted(HERE.glob("test_*.py")):
        print(f"\n===== {script.name} =====", flush=True)
        code = subprocess.run([sys.executable, str(script)], cwd=HERE.parent.parent).returncode
        worst = max(worst, code)
    return worst


if __name__ == "__main__":
    sys.exit(main())
