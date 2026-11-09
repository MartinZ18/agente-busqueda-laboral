"""E2E checks for the Etapa 4 performance tools: search_many, read_postings, compact output and the history.

Real network, MCP server over stdio exactly as .mcp.json starts it (same approach as e2e_gates.py).
Every section starts its own server process, so each one has a fresh call budget.

Isolation: resultados/historial.json is backed up before and restored after (try/finally), the reports this test
created are deleted, and any historial.corrupt-*.json it provoked is removed.

Run: python tests/e2e_perf.py
Exits non-zero on any failure. A check without data to assert on prints "SIN DATOS" (warning, not a pass).
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

RESULTS_DIR = ROOT / "resultados"
HISTORY = RESULTS_DIR / "historial.json"
MAX_SECTION_CHARS = 2600
MAX_SEARCH_SECONDS = 25

failed: list[str] = []
warnings: list[str] = []
created_reports: list[Path] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    if not ok:
        failed.append(name)
    print(f"[{'OK' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


def no_data(name: str, why: str = "") -> None:
    warnings.append(name)
    print(f"[SIN DATOS] {name}" + (f" - {why}" if why else ""))


def text_of(result) -> str:
    return "\n".join(c.text for c in result.content if getattr(c, "text", None))


@asynccontextmanager
async def server_session():
    cfg = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["busqueda-laboral"]
    params = StdioServerParameters(command=cfg["command"], args=cfg["args"], env=cfg.get("env"), cwd=ROOT)
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        yield session


async def call(session, tool: str, args: dict) -> str:
    return text_of(await session.call_tool(tool, args))


async def search_many(session, searches: list[dict]) -> tuple[dict, float]:
    start = time.perf_counter()
    out = await call(session, "search_many", {"searches": searches})
    elapsed = time.perf_counter() - start
    try:
        return json.loads(out), elapsed
    except json.JSONDecodeError:
        return {"raw": out}, elapsed


def s(source: str, query: str = "python", **extra) -> dict:
    return {"query": query, "source": source, **extra}


async def save(session, recommended: list[dict], discarded: list[dict]) -> str:
    out = await call(session, "save_results", {"recommended": recommended, "discarded": discarded, "notes": "e2e_perf"})
    if m := re.search(r"Informe guardado en (.+?\.md)", out):
        created_reports.append(Path(m.group(1)))
    return out


def sections_of(text: str) -> dict[str, str]:
    """'## <url>' headed sections of a read_postings answer."""
    parts = re.split(r"(?m)^## (\S+)\n", text)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


async def check_search_many() -> list[dict]:
    name = "search_many 6 búsquedas"
    async with server_session() as session:
        searches = [
            s("himalayas", "python", country="Argentina"),
            s("computrabajo", "python", province="Mendoza"),
            s("jobicy", "developer", country="Argentina"),
            s("remoteok", "python"),
            s("getonboard", "python", country="Argentina"),
            s("bogus", "python"),
        ]
        data, elapsed = await search_many(session, searches)
        results = data.get("resultados", [])
        errors = data.get("errores", [])
        print(f"  {len(results)} resultados en {elapsed:.1f} s; fuentes: {sorted({r['source'] for r in results})}")
        print(f"  errores: {errors}; sin resultados: {data.get('sin_resultados')}")
        record(f"{name}: la fuente inválida da un error en línea y no tumba a las demás",
               len(errors) == 1 and "bogus" in errors[0] and len(results) > 0, f"errores={errors}")
        urls = [r["url"] for r in results]
        record(f"{name}: sin URLs repetidas", len(urls) == len(set(urls)), f"{len(urls)} urls")
        sources = {r["source"] for r in results}
        record(f"{name}: devuelve resultados de al menos 3 fuentes válidas distintas", len(sources) >= 3, str(sorted(sources)))
        record(f"{name}: cada resultado trae fuente, título y URL", all(r.get("source") and r.get("title") and r.get("url") for r in results))
        record(f"{name}: salida compacta (sin nulos ni vacíos)", all(v not in (None, "", [], {}) for r in results for v in r.values()))
        record(f"{name}: tiempo total {elapsed:.1f} s < {MAX_SEARCH_SECONDS} s", elapsed < MAX_SEARCH_SECONDS)
        raw = await call(session, "search_many", {"searches": searches})
        record(f"{name}: JSON sin indentación", "\n" not in raw and ": " not in raw[:200], raw[:80])
        return results


async def check_validation() -> None:
    name = "search_many/read_postings: tope por llamada"
    async with server_session() as session:
        out = await call(session, "search_many", {"searches": [s("remoteok")] * 9})
        record(f"{name}: 9 búsquedas se rechazan", out.startswith("Error en los parámetros") or "validation error" in out.lower(), out[:120])
        out = await call(session, "read_postings", {"urls": [f"https://example.com/{i}" for i in range(7)]})
        record(f"{name}: 7 URLs se rechazan", out.startswith("Error en los parámetros") or "validation error" in out.lower(), out[:120])
        out = await call(session, "search_jobs", {"query": "python", "source": "remoteok", "limit": 2})
        record("search_jobs sigue funcionando (compatibilidad)", out.startswith("["), out[:80])


async def check_budget() -> None:
    name = "presupuesto"
    queries = ["python", "java", "react", "node", "golang", "rust", "php", "ruby"]
    batch = [s("himalayas", q, country="Argentina", limit=2) for q in queries]
    async with server_session() as session:
        first, _ = await search_many(session, batch)
        second, _ = await search_many(session, batch)
        third, _ = await search_many(session, batch)
        record(f"{name}: las dos primeras de 8 corren completas", "omitidas" not in first and "omitidas" not in second)
        omitted = third.get("omitidas", [])
        record(f"{name}: la tercera corre solo 4 y avisa las 4 omitidas", len(omitted) == 4 and "aviso" in third, f"omitidas={omitted}")
        out = await call(session, "search_jobs", {"query": "python", "source": "remoteok"})
        record(f"{name}: después, search_jobs recibe el mensaje de límite", out.startswith("Límite alcanzado"), out[:80])
        out = await call(session, "search_many", {"searches": [s("remoteok")]})
        record(f"{name}: después, search_many recibe el mensaje de límite", out.startswith("Límite alcanzado"), out[:80])
        out = await call(session, "read_postings", {"urls": ["https://example.com/x"]})
        record(f"{name}: después, read_postings recibe el mensaje de límite", out.startswith("Límite alcanzado"), out[:80])
        # The round resets after a successful save_results.
        results = [r for d in (first, second, third) for r in d.get("resultados", [])]
        if not results:
            return no_data(f"{name}: reinicio tras save_results", "ninguna búsqueda trajo resultados")
        saved = await save(session, [], [{"title": results[0]["title"], "url": results[0]["url"], "reason": "e2e_perf"}])
        record(f"{name}: save_results guarda", saved.startswith("Informe guardado"), saved[:80])
        out = await call(session, "search_jobs", {"query": "python", "source": "remoteok", "limit": 2})
        record(f"{name}: tras guardar se reinicia el contador", not out.startswith("Límite alcanzado"), out[:80])


async def check_read_postings() -> None:
    name = "read_postings"
    async with server_session() as session:
        data, _ = await search_many(session, [s("himalayas", "python", country="Argentina", limit=6), s("getonboard", "python", country="Argentina", limit=6)])
        urls = [r["url"] for r in data.get("resultados", [])][:3]
        if len(urls) < 3:
            return no_data(name, f"solo {len(urls)} URLs")
        start = time.perf_counter()
        out = await call(session, "read_postings", {"urls": urls})
        elapsed = time.perf_counter() - start
        secs = sections_of(out)
        sizes = {u: len(secs.get(u, "")) for u in urls}
        print(f"  salida total: {len(out)} caracteres en {elapsed:.1f} s; secciones: {list(sizes.values())}")
        record(f"{name}: 3 secciones, una por URL y con su encabezado", set(secs) == set(urls), f"{len(secs)} secciones")
        record(f"{name}: cada sección <= {MAX_SECTION_CHARS} caracteres", all(0 < n <= MAX_SECTION_CHARS for n in sizes.values()), str(sizes))
        mixed = await call(session, "read_postings", {"urls": [urls[0], "https://himalayas.app/companies/nope/jobs/does-not-exist-123"]})
        mixed_secs = sections_of(mixed)
        record(f"{name}: una URL mala no tumba a las otras", len(mixed_secs) == 2 and len(mixed_secs[urls[0]]) > 100, mixed[-120:])
        single = await call(session, "read_posting", {"url": urls[0]})
        record("read_posting sigue funcionando (mismo texto recortado)", single.strip() == secs[urls[0]], f"{len(single)} caracteres")


def read_history_bytes() -> bytes | None:
    return HISTORY.read_bytes() if HISTORY.exists() else None


def restore_history(backup: bytes | None) -> None:
    if backup is None:
        HISTORY.unlink(missing_ok=True)
    else:
        RESULTS_DIR.mkdir(exist_ok=True)
        HISTORY.write_bytes(backup)


async def check_history() -> None:
    name = "historial"
    HISTORY.unlink(missing_ok=True)
    async with server_session() as session:
        query = [s("himalayas", "python", country="Argentina", limit=4)]
        data, _ = await search_many(session, query)
        found = data.get("resultados", [])
        if len(found) < 2:
            return no_data(name, f"solo {len(found)} resultados")
        rec_job, disc_job = found[0], found[1]
        record(f"{name}: sin historial no hay ya_vista", not any("ya_vista" in r for r in found))
        recommended = [{"title": rec_job["title"], "company": rec_job.get("company", ""), "url": rec_job["url"], "score": 70,
                        "why": "Encaja con el stack.", "missing_requirements": []}]
        discarded = [{"title": disc_job["title"], "url": disc_job["url"], "reason": "Pide inglés C1."}]
        saved = await save(session, recommended, discarded)
        record(f"{name}: save_results guarda", saved.startswith("Informe guardado"), saved[:80])
        hist = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else {}
        entry_r, entry_d = hist.get(rec_job["url"], {}), hist.get(disc_job["url"], {})
        record(f"{name}: el archivo guarda first_seen, title, company, last_decision y reason",
               entry_r.get("first_seen") == date.today().isoformat() and entry_r.get("last_decision") == "recommended"
               and entry_r.get("title") == rec_job["title"] and entry_d.get("last_decision") == "discarded"
               and entry_d.get("reason") == "Pide inglés C1.", json.dumps(hist, ensure_ascii=False)[:200])
        again, _ = await search_many(session, query)
        by_url = {r["url"]: r for r in again.get("resultados", [])}
        if rec_job["url"] not in by_url or disc_job["url"] not in by_url:
            return no_data(f"{name}: ya_vista en search_many", "la búsqueda ya no devuelve las mismas ofertas")
        record(f"{name}: search_many marca la recomendada", "recomendada" in by_url[rec_job["url"]].get("ya_vista", ""), by_url[rec_job["url"]].get("ya_vista", ""))
        record(f"{name}: search_many marca la descartada", "descartada" in by_url[disc_job["url"]].get("ya_vista", ""), by_url[disc_job["url"]].get("ya_vista", ""))
        others = [r for u, r in by_url.items() if u not in (rec_job["url"], disc_job["url"])]
        record(f"{name}: las demás no llevan ya_vista", not any("ya_vista" in r for r in others))
        one = json.loads(await call(session, "search_jobs", {"query": "python", "source": "himalayas", "country": "Argentina", "limit": 4}))
        marked = {r["url"]: r.get("ya_vista", "") for r in one}
        if rec_job["url"] in marked:
            record(f"{name}: search_jobs también marca ya_vista", "recomendada" in marked[rec_job["url"]], marked[rec_job["url"]])
        else:
            no_data(f"{name}: ya_vista en search_jobs", "la búsqueda ya no devuelve la oferta")


async def check_corrupt_history() -> None:
    name = "historial corrupto"
    before = set(RESULTS_DIR.glob("historial.corrupt-*.json"))
    RESULTS_DIR.mkdir(exist_ok=True)
    HISTORY.write_text("{bad json", encoding="utf-8")
    try:
        async with server_session() as session:
            data, _ = await search_many(session, [s("himalayas", "python", country="Argentina", limit=3)])
            record(f"{name}: la búsqueda funciona igual", len(data.get("resultados", [])) > 0, str(data)[:120])
            made = set(RESULTS_DIR.glob("historial.corrupt-*.json")) - before
            record(f"{name}: aparece historial.corrupt-*.json con el contenido original",
                   len(made) == 1 and next(iter(made)).read_text(encoding="utf-8") == "{bad json", str([p.name for p in made]))
            record(f"{name}: el archivo corrupto ya no está en su lugar", not HISTORY.exists())
            first = data["resultados"][0]
            saved = await save(session, [], [{"title": first["title"], "url": first["url"], "reason": "e2e_perf"}])
            hist = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else None
            record(f"{name}: save_results arranca un historial nuevo y válido", saved.startswith("Informe guardado") and isinstance(hist, dict) and first["url"] in hist)
    finally:
        for path in set(RESULTS_DIR.glob("historial.corrupt-*.json")) - before:
            path.unlink(missing_ok=True)


async def run() -> None:
    backup = read_history_bytes()
    try:
        await check_search_many()
        await check_validation()
        await check_read_postings()
        await check_budget()
        await check_history()
        await check_corrupt_history()
    finally:
        restore_history(backup)


def main() -> int:
    try:
        asyncio.run(run())
    finally:
        for path in created_reports:
            print(f"Borrando informe creado por este test: {path}")
            path.unlink(missing_ok=True)
    print(f"\n{len(failed)} falla(s), {len(warnings)} SIN DATOS" + (": " + ", ".join(failed) if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
