"""Re-run the saved cases after every change to prompts, model or code.

Usage:
    python -m evals.run_evals --provider groq
Reads the provider's key (GROQ_API_KEY, ANTHROPIC_API_KEY, ...) from the environment or .env. Exits 1 if any case fails.
Add a new case to cases.json every time you find a posting the agent gets wrong.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from agent import PROVIDERS, AgentError, LLMConfig, Profile, make_backend, match_posting

CASES_PATH = Path(__file__).with_name("cases.json")


def main() -> int:
    load_dotenv(override=True)  # the project .env wins over stale system variables
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="groq", choices=list(PROVIDERS))
    parser.add_argument("--model", default=None)
    parser.add_argument("--only", default=None, help="Run a single case id")
    args = parser.parse_args()

    key_env = PROVIDERS[args.provider]["key_env"]
    cfg = LLMConfig(args.provider, os.getenv(key_env, "") if key_env else "", args.model)
    backend = make_backend(cfg)
    suite = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    profile = Profile(**suite["profile"])

    failures = 0
    for case in suite["cases"]:
        if args.only and case["id"] != args.only:
            continue
        try:
            res = match_posting(backend, profile, case["posting"])
            ok = res["verdict"] in case["expected_verdicts"]
            detail = f"{res['verdict']} ({res['score']})"
        except AgentError as exc:
            ok, detail = False, f"error: {exc}"
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']:<24} -> {detail}  expected {case['expected_verdicts']}")

    print(f"\n{failures} failing case(s), model {cfg.resolved_model}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
