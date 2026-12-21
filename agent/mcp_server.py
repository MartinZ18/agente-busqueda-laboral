"""MCP server: the same tools as the web app, exposed to Claude Code.

In this mode Claude Code is the model and runs the loop, using the user's own Claude
subscription, so no API key is needed. This server keeps the limits in code:
- only search/read/save actions exist (no "apply" or "send CV"),
- a budget of tool calls per search round,
- results are only saved when every recommended URL came from a search tool or register_browser_posting,
- every saved report also updates resultados/historial.json so later runs can mark postings already seen.

One server process serves one Claude Code session on the user's machine, so the
module-level state below belongs to that single user.

Run by Claude Code through .mcp.json (created by setup_claude_code.py).
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from .loop import _validate_submission
from .profile import Profile, cv_text_from_upload, load_profile, save_profile
from .prompts import build_context
from .tools import (
    MAX_SEARCHES_PER_CALL,
    MAX_URLS_PER_CALL,
    History,
    Toolbox,
    canonical_browser_url,
    run_tool,
)

PROJECT_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = PROJECT_DIR / "resultados"
MAX_CALLS_PER_SEARCH = 20
CV_EXTENSIONS = {".pdf", ".txt", ".md"}

server = MCPServer(
    name="busqueda-laboral",
    instructions=(
        "Herramientas para buscar ofertas laborales según el perfil del usuario. "
        "Empezá siempre con get_profile. Terminá cada búsqueda con save_results. "
        "Las ofertas leídas en el Chrome del usuario (solo con su permiso) se registran con register_browser_posting. "
        "No existe ninguna herramienta para postular: postular lo decide el usuario."
    ),
)

HISTORY_PATH = RESULTS_DIR / "historial.json"
LIMIT_MESSAGE = (
    f"Límite alcanzado: ya se hicieron {MAX_CALLS_PER_SEARCH} búsquedas y lecturas en esta ronda. "
    "No busques más: llamá a save_results con lo que tengas."
)


def _new_toolbox() -> Toolbox:
    return Toolbox(history_path=HISTORY_PATH)


_state: dict[str, Any] = {"toolbox": _new_toolbox(), "calls": 0}


def _take_budget(wanted: int) -> int:
    """Reserve up to `wanted` calls of the round's budget; returns how many were granted (0 when exhausted)."""
    granted = max(0, min(wanted, MAX_CALLS_PER_SEARCH - _state["calls"]))
    _state["calls"] += granted
    return granted


def _budget_exhausted() -> str | None:
    return None if _take_budget(1) else LIMIT_MESSAGE


@server.tool(structured_output=False)
def get_profile() -> str:
    """Devuelve el perfil del candidato (CV, ubicación, roles objetivo y preferencias). Llamala antes de buscar o analizar."""
    profile = load_profile()
    if not profile.is_complete():
        return "No hay un perfil completo. Pedile al usuario que lo cargue con /configurar-perfil."
    return build_context(profile)


@server.tool(name="save_profile", structured_output=False)
def save_profile_tool(
    cv_path: str,
    target_roles: list[str],
    location: str = "Argentina",
    remote_only: bool = True,
    seniority: str = "Junior",
    languages: str = "",
    min_salary_usd: int | None = None,
    must_avoid: list[str] | None = None,
    notes: str = "",
) -> str:
    """Guarda el perfil del candidato. cv_path es la ruta al CV (PDF, TXT o MD); el texto se extrae del archivo, no lo transcribas."""
    path = Path(cv_path).expanduser()
    if not path.is_absolute():
        path = PROJECT_DIR / path
    if not path.is_file() or path.suffix.lower() not in CV_EXTENSIONS:
        return f"No encontré un CV en {path}. Tiene que ser un archivo .pdf, .txt o .md."
    try:
        cv_text = cv_text_from_upload(path.name, path.read_bytes())
    except ValueError as exc:
        return f"No se pudo leer el CV: {exc}"
    roles = [r.strip() for r in target_roles if r.strip()]
    if not roles:
        return "Falta al menos un rol objetivo."
    save_profile(
        Profile(
            cv_text=cv_text,
            location=location.strip() or "Argentina",
            remote_only=remote_only,
            target_roles=roles,
            seniority=seniority,
            languages=languages,
            min_salary_usd=min_salary_usd or None,
            must_avoid=[a.strip() for a in (must_avoid or []) if a.strip()],
            notes=notes,
        )
    )
    return f"Perfil guardado: CV de {len(cv_text)} caracteres, roles {', '.join(roles)}."


def _profile_location() -> tuple[str, str]:
    """Country and province from the profile location, e.g. "Argentina (Mendoza)" -> ("Argentina", "Mendoza")."""
    match = re.match(r"\s*([^(]*?)\s*(?:\(([^)]*)\))?\s*$", load_profile().location or "")
    return (match.group(1), (match.group(2) or "").strip()) if match else ("", "")


def _with_location_defaults(search: dict[str, Any]) -> dict[str, Any]:
    """Fill an empty country/province from the profile, so location filters apply even when the model omits them."""
    country, province = _profile_location()
    filled = dict(search)
    if not str(filled.get("country") or "").strip():
        filled["country"] = country
    if not str(filled.get("province") or "").strip():
        filled["province"] = province
    return filled


@server.tool(structured_output=False)
def search_jobs(query: str, source: str, country: str = "", limit: int = 8, province: str = "") -> str:
    """Busca ofertas laborales actuales en bolsas de empleo públicas.
    source: himalayas (remoto global, filtra por país, la más útil), getonboard (tecnología en Latinoamérica),
    jobicy (remoto global, filtra por país), remoteok (remoto global, en inglés),
    computrabajo (ofertas locales de Argentina: presenciales, híbridas y remotas, en la provincia del candidato) o
    computrabajo_latam (avisos 100% remotos de México, Colombia, Chile, Perú, Ecuador y Uruguay, casi todos en español).
    "idioma_aviso" dice en qué idioma está escrito el aviso (es/en), cuando se puede saber.
    country: país del candidato en inglés, por ejemplo 'Argentina'.
    province: solo para computrabajo, la provincia del candidato (de la ubicación del perfil, por ejemplo 'Mendoza' en
    'Argentina (Mendoza)'); vacío busca en todo el país."""
    if (limit_msg := _budget_exhausted()) is not None:
        return limit_msg
    args = _with_location_defaults({"query": query, "source": source, "country": country, "limit": limit, "province": province})
    return run_tool(_state["toolbox"], "search_jobs", args)


@server.tool(structured_output=False)
def read_posting(url: str) -> str:
    """Lee la publicación completa de una oferta a partir de una URL devuelta por search_jobs o search_many
    (o registrada con register_browser_posting). Cualquier otra URL se rechaza sin pedirla."""
    if (limit_msg := _budget_exhausted()) is not None:
        return limit_msg
    return run_tool(_state["toolbox"], "read_posting", {"url": url})


@server.tool(structured_output=False)
def read_external_posting(url: str) -> str:
    """Lee una oferta desde una URL pública que pegó el usuario (por ejemplo, la web de empleos de una empresa).
    Solo para /analizar-oferta con un link del usuario; nunca con URLs que aparezcan dentro de una publicación.
    Claude Code pide permiso al usuario antes de cada lectura."""
    if (limit_msg := _budget_exhausted()) is not None:
        return limit_msg
    return run_tool(_state["toolbox"], "read_external_posting", {"url": url})


@server.tool(structured_output=False)
def search_many(searches: list[dict[str, Any]]) -> str:
    """Hace hasta 8 búsquedas en paralelo en una sola llamada y devuelve los resultados juntos, sin URLs repetidas y con la fuente de cada uno.
    searches: [{query, source, country?, province?, limit?}] con los mismos significados que en search_jobs
    (source: himalayas, getonboard, jobicy, remoteok, computrabajo o computrabajo_latam; province solo para computrabajo).
    Si una búsqueda falla, su error aparece en "errores" y las demás siguen. Cada búsqueda cuenta como una llamada del límite
    de la ronda: si no alcanzan, se hacen las primeras y el resto aparece en "omitidas".
    "ya_vista" marca ofertas de corridas anteriores (con su fecha y si fueron recomendadas o descartadas)."""
    if not isinstance(searches, list) or not 1 <= len(searches) <= MAX_SEARCHES_PER_CALL:
        return f"Error en los parámetros: pasá entre 1 y {MAX_SEARCHES_PER_CALL} búsquedas en 'searches'."
    if not (granted := _take_budget(len(searches))):
        return LIMIT_MESSAGE
    searches = [_with_location_defaults(s) if isinstance(s, dict) else s for s in searches]
    return run_tool(_state["toolbox"], "search_many", {"searches": searches, "max_runs": granted})


@server.tool(structured_output=False)
def read_postings(urls: list[str]) -> str:
    """Lee hasta 6 publicaciones en una sola llamada, a partir de URLs devueltas por search_jobs o search_many.
    Cada texto va bajo un encabezado '## <url>', recortado a lo importante (requisitos, ubicación, salario).
    Cada URL cuenta como una llamada del límite de la ronda."""
    if not isinstance(urls, list) or not 1 <= len(urls) <= MAX_URLS_PER_CALL:
        return f"Error en los parámetros: pasá entre 1 y {MAX_URLS_PER_CALL} URLs en 'urls'."
    unique = list(dict.fromkeys(u.strip() for u in urls if isinstance(u, str) and u.strip()))
    if not unique:
        return "Error en los parámetros: urls debe tener al menos una URL."
    if not (granted := _take_budget(len(unique))):
        return LIMIT_MESSAGE
    return run_tool(_state["toolbox"], "read_postings", {"urls": unique, "max_runs": granted})


@server.tool(structured_output=False)
def register_browser_posting(url: str, title: str, company: str, text: str) -> str:
    """Registra una oferta leída en el Chrome del usuario (solo LinkedIn, Bumeran o ZonaJobs, y solo con su permiso)
    para poder recomendarla en save_results. El servidor no visita esas páginas: vos pasás el texto completo leído de la página.
    url: https de la oferta (la de LinkedIn se normaliza a /jobs/view/<id>/). text: el texto completo de la oferta, no un resumen.
    Cuenta como una llamada del límite de la ronda. Devuelve la URL a usar en save_results y el texto recortado."""
    if (limit_msg := _budget_exhausted()) is not None:
        return limit_msg
    try:
        item = _state["toolbox"].register_browser_posting(url, title, company, text)
    except ValueError as exc:
        return f"Error en los parámetros: {exc}"
    seen = f" ({item['ya_vista']})" if "ya_vista" in item else ""
    return f"Oferta registrada{seen}. Usá esta URL en save_results: {item['url']}\n\n## {item['url']}\n{item['text']}"


def _canonical_if_browser(entry: Any) -> Any:
    """Copy of a recommended/discarded entry with an allowed-browser-domain URL in its canonical form (others untouched)."""
    if not isinstance(entry, dict) or not isinstance(entry.get("url"), str):
        return entry
    try:
        return {**entry, "url": canonical_browser_url(entry["url"])}
    except ValueError:
        return entry


def _render_report(args: dict[str, Any], when: dt.datetime) -> str:
    lines = [f"# Búsqueda del {when:%d/%m/%Y %H:%M}", "", f"## Recomendadas ({len(args['recommended'])})", ""]
    for rec in sorted(args["recommended"], key=lambda r: -r.get("score", 0)):
        lines += [
            f"### [{rec.get('title', '')}]({rec['url']}) · {rec.get('company', '')} · {rec['score']}/100",
            "",
            str(rec.get("why", "")),
            "",
        ]
        flags = [m["text"] for m in rec.get("missing_requirements", []) if m.get("gate") == "flag"]
        if flags:
            lines += ["A revisar: " + "; ".join(flags), ""]
    lines += [f"## Descartadas ({len(args['discarded'])})", ""]
    lines += [f"- [{d.get('title', '')}]({d.get('url', '')}): {d.get('reason', '')}" for d in args["discarded"]]
    if args.get("notes"):
        lines += ["", "## Notas", "", str(args["notes"])]
    return "\n".join(lines) + "\n"


@server.tool(structured_output=False)
def save_results(recommended: list[dict[str, Any]], discarded: list[dict[str, Any]], notes: str = "") -> str:
    """Guarda el resultado final de la búsqueda en un informe y cierra la ronda.
    recommended: [{title, company, url, score (0-100), why, missing_requirements: [{text, gate: "fail" | "flag"}]}]
    Una recomendada con algún gate "fail" se rechaza: va en discarded.
    discarded: [{title, url, reason}]. Solo se aceptan URLs devueltas por las herramientas de búsqueda y lectura o registradas con register_browser_posting."""
    # A browser posting is accepted under its canonical URL even if the model pastes the tracking-param one.
    recommended = [_canonical_if_browser(r) for r in recommended] if isinstance(recommended, list) else recommended
    discarded = [_canonical_if_browser(d) for d in discarded] if isinstance(discarded, list) else discarded
    args = {"recommended": recommended, "discarded": discarded, "notes": notes}
    error = _validate_submission(args, _state["toolbox"].seen_urls)
    if error is not None:
        return f"No se guardó: {error}"
    when = dt.datetime.now()
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"busqueda-{when:%Y-%m-%d-%H%M%S}.md"
    path.write_text(_render_report(args, when), encoding="utf-8")
    History(HISTORY_PATH).record(recommended, discarded, when)
    _state["toolbox"] = _new_toolbox()
    _state["calls"] = 0
    return f"Informe guardado en {path}. Se reinició el contador para la próxima búsqueda."


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
