"""MCP server: the same tools as the web app, exposed to Claude Code.

In this mode Claude Code is the model and runs the loop, using the user's own Claude
subscription, so no API key is needed. This server keeps the limits in code:
- only search/read/save actions exist (no "apply" or "send CV"),
- a budget of tool calls per search round,
- results are only saved when every recommended URL came from search_jobs.

One server process serves one Claude Code session on the user's machine, so the
module-level state below belongs to that single user.

Run by Claude Code through .mcp.json (created by setup_claude_code.py).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from .loop import _validate_submission
from .profile import Profile, cv_text_from_upload, load_profile, save_profile
from .prompts import build_context
from .tools import Toolbox, run_tool

PROJECT_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = PROJECT_DIR / "resultados"
MAX_CALLS_PER_SEARCH = 20
CV_EXTENSIONS = {".pdf", ".txt", ".md"}

server = MCPServer(
    name="busqueda-laboral",
    instructions=(
        "Herramientas para buscar ofertas laborales según el perfil del usuario. "
        "Empezá siempre con get_profile. Terminá cada búsqueda con save_results. "
        "No existe ninguna herramienta para postular: postular lo decide el usuario."
    ),
)

_state: dict[str, Any] = {"toolbox": Toolbox(), "calls": 0}


def _budget_exhausted() -> str | None:
    if _state["calls"] >= MAX_CALLS_PER_SEARCH:
        return (
            f"Límite alcanzado: ya se hicieron {MAX_CALLS_PER_SEARCH} búsquedas y lecturas en esta ronda. "
            "No busques más: llamá a save_results con lo que tengas."
        )
    _state["calls"] += 1
    return None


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


@server.tool(structured_output=False)
def search_jobs(query: str, source: str, country: str = "", limit: int = 8, province: str = "") -> str:
    """Busca ofertas laborales actuales en bolsas de empleo públicas.
    source: himalayas (remoto global, filtra por país, la más útil), getonboard (tecnología en Latinoamérica),
    jobicy (remoto global, filtra por país), remoteok (remoto global, en inglés) o
    computrabajo (ofertas locales de Argentina: presenciales, híbridas y remotas, en la provincia del candidato).
    country: país del candidato en inglés, por ejemplo 'Argentina'.
    province: solo para computrabajo, la provincia del candidato (de la ubicación del perfil, por ejemplo 'Mendoza' en
    'Argentina (Mendoza)'); vacío busca en todo el país."""
    if (limit_msg := _budget_exhausted()) is not None:
        return limit_msg
    return run_tool(_state["toolbox"], "search_jobs", {"query": query, "source": source, "country": country, "limit": limit, "province": province})


@server.tool(structured_output=False)
def read_posting(url: str) -> str:
    """Lee la publicación completa de una oferta a partir de una URL devuelta por search_jobs."""
    if (limit_msg := _budget_exhausted()) is not None:
        return limit_msg
    return run_tool(_state["toolbox"], "read_posting", {"url": url})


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
    discarded: [{title, url, reason}]. Solo se aceptan URLs devueltas por search_jobs."""
    args = {"recommended": recommended, "discarded": discarded, "notes": notes}
    error = _validate_submission(args, _state["toolbox"].seen_urls)
    if error is not None:
        return f"No se guardó: {error}"
    when = dt.datetime.now()
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"busqueda-{when:%Y-%m-%d-%H%M%S}.md"
    path.write_text(_render_report(args, when), encoding="utf-8")
    _state["toolbox"] = Toolbox()
    _state["calls"] = 0
    return f"Informe guardado en {path}. Se reinició el contador para la próxima búsqueda."


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
