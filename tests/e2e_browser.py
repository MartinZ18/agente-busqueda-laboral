"""E2E checks for register_browser_posting + save_results (no mocks of our own code).

Calls the MCP server tool functions directly. Results and history go to a temp dir, never to
resultados/. The browser is not involved: the posting text is what Claude in Chrome would hand over.

Failure modes covered: http scheme, lookalike hosts (suffix and prefix tricks), userinfo and backslash
tricks, ports, unlisted domains, LinkedIn URLs without a job id, empty title, short text, budget
exhaustion, registrations leaking into the next round, fail gate on a browser posting, URLs never
registered, tracking-param URLs.

Design choice: save_results canonicalizes allowed-domain URLs before validating, so the tracking-param
URL of a registered posting is accepted and saved under its canonical form.

Run: python tests/e2e_browser.py   (exits non-zero on any failure)
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import agent.mcp_server as srv  # noqa: E402

failed: list[str] = []
scratch = Path(tempfile.mkdtemp(prefix="e2e_browser_"))
srv.RESULTS_DIR = scratch / "resultados"
srv.HISTORY_PATH = scratch / "resultados" / "historial.json"


def record(name: str, ok: bool, detail: str = "") -> None:
    if not ok:
        failed.append(name)
    print(f"[{'OK' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


def fresh_round() -> None:
    srv._state["toolbox"] = srv._new_toolbox()
    srv._state["calls"] = 0


TEXT = (
    "Backend Developer (Python) - Acme Software\nBuenos Aires, Argentina (Remoto)\n\n"
    "Sobre el puesto\nBuscamos una persona para sumarse al equipo de plataforma. Trabajarás con Python, FastAPI "
    "y PostgreSQL, diseñando APIs REST y mejorando la observabilidad de los servicios.\n\n"
    "Requisitos\n- 1 año de experiencia con Python\n- Conocimientos de SQL y Git\n- Inglés intermedio (B1)\n"
    "- Deseable: Docker y AWS\n\nBeneficios\nTrabajo remoto, horario flexible, capacitaciones y obra social.\n"
    "Modalidad: contrato full time en relación de dependencia. Zona horaria: GMT-3."
)
GOOD1 = "https://www.linkedin.com/jobs/view/3912345678/?refId=abc&trackingId=xyz"
CANON1 = "https://www.linkedin.com/jobs/view/3912345678/"
GOOD2 = "https://www.linkedin.com/jobs/search/?currentJobId=3999999999&keywords=python"
CANON2 = "https://www.linkedin.com/jobs/view/3999999999/"
EXTRA = "https://www.linkedin.com/jobs/view/python-developer-at-acme-3888888888/"
CANON3 = "https://www.linkedin.com/jobs/view/3888888888/"


def reg(url, title="Backend Developer", company="Acme", text=TEXT) -> str:
    return srv.register_browser_posting(url, title, company, text)


def rec(url, missing=None):
    return {"title": "Backend Developer", "company": "Acme", "url": url, "score": 72, "why": "Encaja con Python.",
            "missing_requirements": missing or []}


def disc(url):
    return {"title": "Otra", "url": url, "reason": "Pide inglés C1."}


def saved(out: str) -> bool:
    return out.startswith("Informe guardado")


def latest_report() -> str:
    files = sorted(srv.RESULTS_DIR.glob("busqueda-*.md"))
    return files[-1].read_text(encoding="utf-8") if files else ""


try:
    # --- happy path: tracking-param, search-page and slug URLs ---------------------------------
    fresh_round()
    o1, o2, o3 = reg(GOOD1), reg(GOOD2), reg(EXTRA)
    record("register canonicalizes /jobs/view with tracking params", CANON1 in o1 and "refId" not in o1, o1[:90])
    record("register canonicalizes currentJobId from /jobs/search", CANON2 in o2, o2[:90])
    record("register canonicalizes slug-id URL", CANON3 in o3)
    o4 = reg("https://www.linkedin.com/jobs/search-results/?currentJobId=4482773981&keywords=python")
    record("register canonicalizes currentJobId from /jobs/search-results", "https://www.linkedin.com/jobs/view/4482773981/" in o4, o4[:90])
    record("confirmation carries the posting text", "Requisitos" in o1 and "Inglés intermedio" in o1)
    out = srv.save_results(
        [rec(CANON1), rec(CANON2, [{"text": "Inglés intermedio (B1)", "gate": "flag"}])],
        [disc(CANON3)],
    )
    body = latest_report()
    record("save_results saves canonical browser URLs", saved(out) and CANON1 in body and CANON2 in body and CANON3 in body, out[:100])
    record("flag gate shows in report", "A revisar: Inglés intermedio" in body)
    record("history recorded with canonical URL", CANON1 in srv.HISTORY_PATH.read_text(encoding="utf-8"))

    # --- ya_vista in a later round -------------------------------------------------------------
    o = reg(GOOD1)
    record("previously saved posting is marked ya_vista", "ya_vista" in o or "(recomendada)" in o, o[:80])

    # --- non-canonical URL given to save_results: accepted via canonicalization ---------------
    fresh_round()
    reg(GOOD1)
    out = srv.save_results([rec(GOOD1)], [])
    body = latest_report()
    record("non-canonical URL of a registered posting is canonicalized and saved", saved(out) and "refId" not in body, out[:100])

    # --- rejections: nothing registered, nothing accepted ---------------------------------------
    bad_urls = {
        "http scheme": "http://www.linkedin.com/jobs/view/1234567/",
        "suffix lookalike": "https://linkedin.com.evil.com/jobs/view/1234567/",
        "prefix lookalike": "https://evillinkedin.com/jobs/view/1234567/",
        "userinfo trick": "https://linkedin.com@evil.com/jobs/view/1234567/",
        "backslash trick": "https://evil.com\\@linkedin.com/jobs/view/1234567/",
        "odd port": "https://www.linkedin.com:8443/jobs/view/1234567/",
        "unlisted domain": "https://www.indeed.com/viewjob?jk=1",
        "linkedin without job id": "https://www.linkedin.com/jobs/search/?keywords=python",
        "linkedin profile page": "https://www.linkedin.com/in/someone/",
        "empty url": "  ",
        "whitespace in url": "https://www.linkedin.com/jobs/view/1234567/ x",
    }
    fresh_round()
    for label, url in bad_urls.items():
        out = reg(url)
        after = srv.save_results([rec(url)], [])
        ok = out.startswith("Error en los parámetros") and not saved(after) and not srv._state["toolbox"].seen_urls
        record(f"reject {label}", ok, out[:90])
    out = reg(CANON1, title="   ")
    record("reject empty title", out.startswith("Error") and not srv._state["toolbox"].seen_urls, out[:80])
    out = reg(CANON1, text="x" * 50)
    after = srv.save_results([rec(CANON1)], [])
    record("reject short text and URL stays unaccepted", out.startswith("Error") and "texto completo" in out and not saved(after), out[:100])
    record("reject blank text", reg(CANON1, text="   ").startswith("Error"))
    after = srv.save_results([rec("https://www.linkedin.com/jobs/view/5550001/")], [])
    record("never-registered LinkedIn URL is rejected", not saved(after), after[:90])

    # --- discarded postings follow the same URL rule as recommended ones -----------------------
    # A saved report resets the round, so each case starts from its own fresh, registered round.
    results_page = "https://www.linkedin.com/jobs/search/?keywords=python&location=Argentina"
    bad_discards = {
        "search results page": disc(results_page),
        "never-returned URL": disc("https://www.linkedin.com/jobs/view/5550002/"),
        "empty url": disc(""),
        "no url key": {"title": "Sin URL", "reason": "no encaja"},
    }
    for label, bad in bad_discards.items():
        fresh_round()
        reg(GOOD1)
        after = srv.save_results([rec(CANON1)], [bad])
        record(f"discarded with {label} is rejected", not saved(after) and "descart" in after.lower(), after[:110])
        # The same round still saves once the discarded entry is fixed: the rejection did not burn it.
        fixed = srv.save_results([rec(CANON1)], [])
        record(f"round still saves after rejecting {label}", saved(fixed), fixed[:80])

    # --- allowed non-LinkedIn domains and subdomains -----------------------------------------
    fresh_round()
    o = reg("https://www.bumeran.com.ar/empleos/dev-python-1117.html?utm=x#frag")
    record("bumeran query/fragment stripped", "https://www.bumeran.com.ar/empleos/dev-python-1117.html" in o and "utm" not in o, o[:100])
    o = reg("https://ar.linkedin.com/jobs/view/4440001/")
    record("linkedin country subdomain accepted", "https://www.linkedin.com/jobs/view/4440001/" in o, o[:90])

    # --- fail gate still rejects ------------------------------------------------------------
    fresh_round()
    reg(GOOD1)
    after = srv.save_results([rec(CANON1, [{"text": "Inglés C1 requerido", "gate": "fail"}])], [])
    record("fail gate on a browser posting is rejected", not saved(after), after[:100])

    # --- budget -----------------------------------------------------------------------------
    fresh_round()
    for i in range(10):
        reg(f"https://www.linkedin.com/jobs/view/{7000000 + i}/")
    for _ in range(5):
        reg("https://www.linkedin.com/jobs/view/1/", title="")  # rejected calls still use the budget
    for i in range(5):
        reg(f"https://www.zonajobs.com.ar/empleos/x-{i}.html")
    last = reg("https://www.linkedin.com/jobs/view/9990001/")
    record("21st call returns the limit message", last == srv.LIMIT_MESSAGE and srv._state["calls"] == 20, last[:60])
    record("registration over the budget is not stored", "https://www.linkedin.com/jobs/view/9990001/" not in srv._state["toolbox"].seen_urls)

    # --- isolation between rounds --------------------------------------------------------------
    fresh_round()
    reg(GOOD1)
    first = srv.save_results([rec(CANON1)], [])
    second = srv.save_results([rec(CANON1)], [])
    record("registration does not leak into the next round", saved(first) and not saved(second) and srv._state["calls"] == 0, second[:90])
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print(f"\n{len(failed)} failure(s)" if failed else "\nAll browser checks passed")
sys.exit(1 if failed else 0)
