"""E2E checks for the fail/flag requirement gates (no mocks of our own code).

Spawns the MCP server over stdio exactly as .mcp.json does, gets real URLs from a real
search_jobs call and exercises save_results. Also drives the web-app path (the shared
validator used by run_agent's submit_results handling).

Run: python tests/e2e_gates.py
Exits non-zero on any failure. Deletes only the report files it created.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

from agent.loop import _validate_submission  # noqa: E402

failed: list[str] = []
created_reports: list[Path] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    if not ok:
        failed.append(name)
    print(f"[{'OK' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


def text_of(result) -> str:
    return "\n".join(c.text for c in result.content if getattr(c, "text", None))


def rec(job: dict, missing) -> dict:
    return {"title": job["title"], "company": job.get("company", ""), "url": job["url"], "score": 70,
            "why": "Encaja con el stack.", "missing_requirements": missing}


def disc(job: dict) -> dict:
    return {"title": job["title"], "url": job["url"], "reason": "Pide inglés C1 y el perfil tiene A2."}


async def save(session, recommended, discarded, notes="") -> str:
    res = await session.call_tool("save_results", {"recommended": recommended, "discarded": discarded, "notes": notes})
    out = text_of(res)
    if m := re.search(r"Informe guardado en (.+?\.md)", out):
        created_reports.append(Path(m.group(1)))
    return out


def report_of(out: str) -> str:
    m = re.search(r"Informe guardado en (.+?\.md)", out)
    return Path(m.group(1)).read_text(encoding="utf-8") if m else ""


async def run() -> None:
    cfg = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["busqueda-laboral"]
    params = StdioServerParameters(command=cfg["command"], args=cfg["args"], env=cfg.get("env"), cwd=ROOT)
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        found = text_of(await session.call_tool("search_jobs", {"query": "python", "source": "himalayas", "country": "Argentina", "limit": 8}))
        jobs = json.loads(found)
        jobs = [j for j in jobs if isinstance(j, dict) and j.get("url")]
        if len(jobs) < 3:
            record("search_jobs trae al menos 3 ofertas reales", False, f"trajo {len(jobs)}")
            return
        a, b, c = jobs[:3]
        fail_item = {"text": "Fluent English (C1) is mandatory", "gate": "fail"}
        flag_item = {"text": "Good English is a plus", "gate": "flag"}

        out = await save(session, [rec(a, [fail_item])], [])
        record("recomendada con fail se rechaza y pide mover a descartadas",
               out.startswith("No se guardó") and "descartadas" in out and "C1" in out, out[:160])

        out = await save(session, [rec(a, ["Inglés C1"])], [])
        record("string legacy se rechaza con la forma esperada",
               out.startswith("No se guardó") and '"gate"' in out and "fail" in out and "flag" in out, out[:160])

        out = await save(session, [rec(a, [{"text": "x", "gate": "maybe"}])], [])
        record("gate desconocido se rechaza", out.startswith("No se guardó") and '"gate"' in out, out[:160])

        out = await save(session, [rec(a, [{"text": "x"}])], [])
        record("ítem sin gate se rechaza", out.startswith("No se guardó"), out[:160])

        out = await save(session, [rec(a, [flag_item]), rec(b, [])], [disc(c)], notes="e2e")
        text = report_of(out)
        record("solo flags + descartada: se guarda", out.startswith("Informe guardado"), out[:120])
        record("informe tiene 'A revisar:' con el texto del flag",
               "A revisar: Good English is a plus" in text and "No cumplís" not in text)
        lines = text.splitlines()
        idx = [i for i, l in enumerate(lines) if l.startswith("### ") and b["url"] in l]
        b_block = "\n".join(lines[idx[0]:idx[0] + 4]) if idx else ""
        record("recomendada sin requisitos no lleva línea 'A revisar'", bool(idx) and "A revisar" not in b_block)
        record("formato de descartadas intacto", f"- [{c['title']}]({c['url']}): {disc(c)['reason']}" in text)
        record("encabezado de recomendada intacto", f"### [{a['title']}]({a['url']}) · {a['company']} · 70/100" in text)

    # Web-app path: run_agent handles submit_results with the same _validate_submission.
    seen = {a["url"], b["url"], c["url"]}
    err = _validate_submission({"recommended": [rec(a, [fail_item])], "discarded": []}, seen)
    record("web app: fail se rechaza", err is not None and "descartadas" in err, str(err)[:120])
    err = _validate_submission({"recommended": [rec(a, ["Inglés C1"])], "discarded": []}, seen)
    record("web app: string legacy se rechaza", err is not None and '"gate"' in err, str(err)[:120])
    err = _validate_submission({"recommended": [rec(a, [flag_item])], "discarded": [disc(c)]}, seen)
    record("web app: solo flags se acepta", err is None, str(err))


def main() -> int:
    # save_results updates the search history; keep the user's history untouched.
    history = ROOT / "resultados" / "historial.json"
    backup = history.read_bytes() if history.exists() else None
    try:
        asyncio.run(run())
    finally:
        for path in created_reports:
            print(f"Borrando informe creado por este test: {path}")
            path.unlink(missing_ok=True)
        if backup is None:
            history.unlink(missing_ok=True)
        else:
            history.write_bytes(backup)
    print(f"\n{len(failed)} falla(s)" + (": " + ", ".join(failed) if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
