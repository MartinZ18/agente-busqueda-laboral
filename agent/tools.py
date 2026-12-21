"""Step 3 - tools: plain Python functions plus a description the model can read.

Only public job-board APIs and public listing pages that robots.txt allows are used, at low volume
(no scraping of LinkedIn or sites that forbid it).
Each agent run gets its own Toolbox instance, so concurrent users never share state.
"""

from __future__ import annotations

import ipaddress
import datetime as dt
import json
import os
import re
import socket
import sys
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html import unescape
from itertools import zip_longest
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urljoin, urlparse, urlsplit

import requests
from bs4 import BeautifulSoup

from .browser_domains import BROWSER_DOMAINS, check_browser_url  # noqa: F401  (BROWSER_DOMAINS re-exported)

USER_AGENT = "job-search-agent/0.1 (+local app)"
HTTP_TIMEOUT = 20
MAX_RESULTS = 10
MAX_POSTING_CHARS = 2_500  # per posting, after trimming (see trim_posting)
MAX_RAW_POSTING_CHARS = 60_000  # generic pages are cut before trimming so a huge page stays cheap
MAX_SEARCHES_PER_CALL = 8
MAX_URLS_PER_CALL = 6
SOURCES = ("himalayas", "getonboard", "jobicy", "remoteok", "computrabajo", "computrabajo_latam")

# Computrabajo (Argentina) serves public server-rendered listing pages. Its robots.txt (read 2026-11-08, "User-agent: *")
# allows /trabajo-de-* listings and offer detail pages, and disallows the patterns below; we never request them.
# The site answers 403 to the plain USER_AGENT above and to a bare "Mozilla/5.0", but 200 once the UA looks like a
# browser, so computrabajo requests use COMPUTRABAJO_USER_AGENT (the smallest change that works).
COMPUTRABAJO_BASE = "https://ar.computrabajo.com"
# Sister sites with the same markup and the same robots.txt (read 2026-12-21). computrabajo_latam asks each one once per search.
COMPUTRABAJO_LATAM_SITES = {
    "México": "https://mx.computrabajo.com",
    "Colombia": "https://co.computrabajo.com",
    "Chile": "https://cl.computrabajo.com",
    "Perú": "https://pe.computrabajo.com",
    "Ecuador": "https://ec.computrabajo.com",
    "Uruguay": "https://uy.computrabajo.com",
}
COMPUTRABAJO_HOSTS = frozenset(urlsplit(u).hostname for u in (COMPUTRABAJO_BASE, *COMPUTRABAJO_LATAM_SITES.values()))
COMPUTRABAJO_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) job-search-agent/0.1"
COMPUTRABAJO_DISALLOWED = (
    "/hojas-de-vida/*", "/curriculums/*", "/Ajax/*", "/_services/*", "/go/*",
    "/ofertas-de-trabajo/*dis=", "/ofertas-de-trabajo/*cont=", "/ofertas-de-trabajo/*pubdate=",
    "/ofertas-de-trabajo/*sal=", "/ofertas-de-trabajo/*by=", "/ofertas-de-trabajo/*emp=",
    "/ofertas-de-trabajo/*emcont=", "/ofertas-de-trabajo/*emsal=", "/ofertas-de-trabajo/*empubdate=",
    "/ofertas-de-trabajo/*ememsal=", "/ofertas-de-trabajo/*emdis=", "/ofertas-de-trabajo/*emq=",
    "/ofertas-de-trabajo/*ememq=", "/ofertas-de-trabajo/*ememcont=", "/ofertas-de-trabajo/*emempubdate",
    "/ofertas-de-trabajo/Detail/Print.aspx", "/empresas/*city=", "/empresas/*cat=", "/empresas/*prov=", "/empresas/*t=",
)
_COMPUTRABAJO_DISALLOWED_RE = [re.compile("^" + re.escape(p).replace(r"\*", ".*")) for p in COMPUTRABAJO_DISALLOWED]
COMPUTRABAJO_OFFER_PATH = "/ofertas-de-trabajo/oferta-de-trabajo-de-"
COMPUTRABAJO_PARSE_ERROR = "No pude leer los resultados de computrabajo; probá otra fuente."
COMPUTRABAJO_NO_RESULTS_MARKER = "no hay ofertas para el empleo que buscas"
MAX_LISTED_COUNTRIES = 6
GETONBOARD_MAX_PER_PAGE = 100
OVERFETCH = 3  # request more than `limit` when results are filtered client-side

# Words that say nothing about the role, so they never pick a tag or satisfy the title filter.
SENIORITY_WORDS = frozenset(
    {"junior", "jr", "senior", "sr", "ssr", "semi", "semisenior", "trainee", "pasante", "intern", "internship",
     "lead", "entry", "level", "new", "grad", "remote", "remoto", "de", "en", "the", "and", "y", "for", "a"}
)
# Role nouns are weak signals: used only when the query has nothing more specific
# (for example "junior developer"), and then any of their synonyms in the title counts.
GENERIC_ROLE_WORDS = frozenset({"developer", "dev", "engineer", "programmer", "software", "desarrollador", "programador"})
GENERIC_ROLE_SYNONYMS = ("developer", "dev", "engineer", "programmer", "software", "desarrollador", "programador")

_FUNCTION_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_jobs",
            "description": (
                "Busca ofertas laborales actuales en bolsas de empleo públicas. "
                "Devuelve una lista corta con título, empresa, ubicación permitida, modalidad y URL. "
                "himalayas: remoto global, filtra por país y dice desde qué países se acepta (la más útil). "
                "getonboard: tecnología en Latinoamérica, en español. "
                "jobicy: remoto global, filtra por país. remoteok: remoto global, en inglés. "
                "computrabajo: ofertas locales de Argentina (presenciales, híbridas y remotas) en la provincia del candidato; "
                "usala con 'province'. "
                "computrabajo_latam: avisos 100% remotos, casi todos en español, publicados en México, Colombia, Chile, Perú, "
                "Ecuador y Uruguay (los seis en una sola búsqueda)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Palabras clave cortas, por ejemplo 'python backend' o 'data analyst'.",
                    },
                    "source": {"type": "string", "enum": list(SOURCES)},
                    "country": {
                        "type": "string",
                        "description": (
                            "País del candidato en inglés, por ejemplo 'Argentina'. "
                            "himalayas, jobicy y getonboard lo usan para devolver solo ofertas abiertas a ese país."
                        ),
                    },
                    "province": {
                        "type": "string",
                        "description": (
                            "Solo para computrabajo: provincia argentina del candidato, por ejemplo 'Mendoza' "
                            "(sacala de la ubicación del perfil, como 'Argentina (Mendoza)'). Vacío busca en todo el país."
                        ),
                    },
                    "limit": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
                },
                "required": ["query", "source"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_posting",
            "description": (
                "Lee la publicación completa de una oferta a partir de su URL "
                "(requisitos, ubicación permitida, beneficios). Usala antes de recomendar una oferta."
            ),
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "URL devuelta por search_jobs."}},
                "required": ["url"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_many",
            "description": (
                f"Hace hasta {MAX_SEARCHES_PER_CALL} búsquedas en paralelo en una sola llamada (mismas fuentes y parámetros que search_jobs). "
                "Devuelve los resultados juntos, sin URLs repetidas y con la fuente de cada uno; "
                "si una búsqueda falla, el error aparece aparte y las demás siguen. "
                "Preferila a varias llamadas a search_jobs. Cada búsqueda cuenta como una llamada del límite."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "searches": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": MAX_SEARCHES_PER_CALL,
                        "items": {
                            "type": "object",
                            "properties": {
                                "query": {"type": "string", "description": "Palabras clave cortas, por ejemplo 'python backend'."},
                                "source": {"type": "string", "enum": list(SOURCES)},
                                "country": {"type": "string", "description": "País del candidato en inglés (himalayas, jobicy, getonboard)."},
                                "province": {"type": "string", "description": "Solo computrabajo: provincia argentina del candidato."},
                                "limit": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
                            },
                            "required": ["query", "source"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["searches"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_postings",
            "description": (
                f"Lee varias publicaciones (hasta {MAX_URLS_PER_CALL}) en una sola llamada, a partir de URLs devueltas por las búsquedas. "
                "Cada texto va con su URL como encabezado y recortado a lo importante (requisitos, ubicación, salario). "
                "Cada URL cuenta como una llamada del límite."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "urls": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": MAX_URLS_PER_CALL,
                        "items": {"type": "string"},
                        "description": "URLs devueltas por search_jobs o search_many.",
                    }
                },
                "required": ["urls"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_results",
            "description": "Entrega el resultado final y termina la búsqueda. Es la única forma de terminar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "recommended": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "company": {"type": "string"},
                                "url": {"type": "string"},
                                "score": {"type": "integer", "minimum": 0, "maximum": 100},
                                "why": {"type": "string"},
                                "missing_requirements": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "text": {"type": "string"},
                                            "gate": {"type": "string", "enum": ["fail", "flag"]},
                                        },
                                        "required": ["text", "gate"],
                                    },
                                },
                            },
                            "required": ["title", "company", "url", "score", "why", "missing_requirements"],
                        },
                    },
                    "discarded": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "url": {"type": "string"},
                                "reason": {"type": "string"},
                            },
                            "required": ["title", "url", "reason"],
                        },
                    },
                    "notes": {"type": "string"},
                },
                "required": ["recommended", "discarded"],
                "additionalProperties": False,
            },
        },
    },
]

# Provider-neutral tool definitions; each backend converts them to its own format.
TOOL_SCHEMAS: list[dict[str, Any]] = [
    {"name": f["name"], "description": f["description"], "input_schema": f["parameters"]}
    for f in (spec["function"] for spec in _FUNCTION_SPECS)
]


def _clean_html(html: str) -> str:
    text = BeautifulSoup(html or "", "html.parser").get_text("\n")
    text = unescape(text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _summarize_countries(countries: list[str], candidate_country: str) -> str:
    """Long country lists waste context; keep what the model needs to decide."""
    if not countries:
        return "sin restricción de país"
    if len(countries) <= MAX_LISTED_COUNTRIES:
        return ", ".join(countries)
    summary = f"{len(countries)} países"
    if candidate_country:
        included = candidate_country.lower() in (c.lower() for c in countries)
        summary += f", {'incluye' if included else 'NO incluye'} {candidate_country}"
    return summary


def _query_keywords(query: str) -> tuple[list[str], list[str]]:
    """Return (tag candidates, title-filter terms) for a free-text query.

    Seniority/filler words are dropped. Specific words ("python", "backend") win; if only
    generic role nouns remain ("junior developer"), the first one is the tag and any synonym counts.
    """
    words = [w for w in re.findall(r"[a-z0-9+#.-]+", _norm(query)) if w not in SENIORITY_WORDS]
    specific = [w for w in words if w not in GENERIC_ROLE_WORDS]
    if specific:
        return specific, specific
    if words:
        return [words[0]], list(GENERIC_ROLE_SYNONYMS)
    return [], []


def _matches_terms(text: str, terms: list[str]) -> bool:
    """True when no filter applies or at least one term appears in the text (accent-insensitive).

    Short terms ("ia", "ai", "qa") must match a whole word; otherwise "ia" would match "Técnico Electrónico Mendoza"."""
    text = _norm(text)
    return not terms or any(
        re.search(rf"(?<![a-z0-9]){re.escape(_norm(t))}(?![a-z0-9])", text) if len(t) <= 3 else _norm(t) in text
        for t in terms
    )


def _norm(text: str) -> str:
    """Lowercase and strip accents so 'Perú' == 'peru'."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c)).strip()


_OPEN_LOCATION_WORDS = ("anywhere", "worldwide", "global", "latam", "latin america", "south america", "americas")
# Titles that lock the offer to another region ("APAC Python", "Backend Engineer (US only)").
_REGION_LOCKED_TITLE_RE = re.compile(r"\b(?:apac|emea|us only|usa only|uk only|eu only|europe only)\b")


def _remoteok_open_to(location: str, country: str) -> bool:
    """remoteok's location is free text. With a candidate country, keep offers with no location, an open one
    ("Anywhere", "LATAM") or one naming the country; drop ones tied elsewhere ("APAC", "Madrid", "Toronto")."""
    loc = _norm(location)
    if not country or not loc or loc == "no especificado":
        return True
    return _norm(country) in loc or any(w in loc for w in _OPEN_LOCATION_WORDS)


def _getonboard_open_to(attrs: dict[str, Any], country: str) -> bool:
    """Fully remote jobs are open to everyone. Any other modality (remote_local lists
    countries=['Remote'] without naming where) must name the candidate country."""
    if attrs.get("remote_modality") == "fully_remote":
        return True
    wanted = _norm(country)
    return any(_norm(c) == wanted for c in attrs.get("countries") or [])


def _slugify(text: str) -> str:
    """'Santa Fe' -> 'santa-fe', 'Córdoba' -> 'cordoba'."""
    return re.sub(r"[^a-z0-9]+", "-", _norm(text)).strip("-")


def _computrabajo_allowed(url: str) -> bool:
    """True when robots.txt does not disallow this URL (path plus query)."""
    parts = urlsplit(url)
    target = parts.path + (f"?{parts.query}" if parts.query else "")
    return not any(r.match(target) for r in _COMPUTRABAJO_DISALLOWED_RE)


def _canonical_computrabajo_url(href: str, base: str = COMPUTRABAJO_BASE) -> str:
    """Absolute offer URL without query string or fragment. `base` is the country site the link was found on."""
    parts = urlsplit(href if href.startswith("http") else base + href)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def _is_computrabajo_offer(url: str) -> bool:
    parts = urlsplit(url)
    return (parts.hostname or "").lower() in COMPUTRABAJO_HOSTS and parts.path.startswith(COMPUTRABAJO_OFFER_PATH)


_ES_WORDS = frozenset(
    "el los las del una que para con por en y se su sus como más experiencia trabajo buscamos conocimientos empresa equipo".split()
)
_EN_WORDS = frozenset(
    "the of and to for with you your our we are is will this that experience work team from as on".split()
)
MIN_LANGUAGE_HITS = 8  # fewer common words than this is too little text to tell (listing cards carry only a title)


def posting_language(text: str) -> str | None:
    """'es' or 'en' by counting common words; None when the text is too short or mixed. Language of the ad, not of the job."""
    words = re.findall(r"[a-záéíóúñü]+", (text or "").lower())
    es, en = sum(w in _ES_WORDS for w in words), sum(w in _EN_WORDS for w in words)
    if es + en < MIN_LANGUAGE_HITS:
        return None
    return "es" if es >= 2 * en else "en" if en >= 2 * es else None


class SourceParseError(Exception):
    """A source answered 200 but its page no longer has the structure we parse."""


MAX_REDIRECTS = 5
NOT_FROM_SEARCH = (
    "No leo esa URL: no salió de una búsqueda ni se registró en esta ronda. "
    "Usá una URL de los resultados de search_jobs o search_many."
)


def _assert_public_url(url: str) -> None:
    """Refuse non-http(s) URLs and hosts that resolve to private networks."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Solo se permiten URLs http(s).")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except OSError:
        raise ValueError("No se pudo resolver el dominio de la URL.") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("URL no permitida (red privada).")


# --------------------------------------------------------------------------
# Posting trimming
# --------------------------------------------------------------------------
# Heuristic (deterministic, keyword based). A posting that already fits MAX_POSTING_CHARS is returned untouched.
# Otherwise:
#   1. The header (text up to the first blank line: title, company, location, seniority, salary) is always kept.
#   2. The body is read line by line. A short line (<= 6 words, or <= 9 ending in ":"; not a bullet or sentence)
#      containing a requirements keyword starts a "requirements" section; one containing a boilerplate keyword
#      (benefits, about us, EEO...) starts a "boilerplate" section that lasts until the next requirements heading.
#      Requirements keywords win when a heading has both ("Requirements and benefits").
#   3. Boilerplate lines and any line mentioning equal opportunity / discrimination are dropped.
#   4. Lines about a gate topic (_GATE_RE: language, location, schedule, degree, years) are always kept, even from
#      dropped sections (only their matching sentences when the line is long). Then requirements lines while they
#      fit, then the intro, cut at the first line that does not fit. Output keeps the original order; if it still
#      exceeds the cap it is cut with an ellipsis.
_REQUIREMENT_HEADINGS = (
    "requirement", "qualification", "requisito", "must have", "must-have", "nice to have", "nice-to-have", "deseable",
    "excluyente", "responsibilit", "responsabilidad", "what you", "you will", "you'll", "you have", "you bring", "about you",
    "who you are", "your profile", "tu perfil", "perfil", "skills", "habilidades", "conocimientos", "experience", "experiencia",
    "tasks", "tareas", "funciones", "the role", "el puesto", "tech stack", "stack", "tecnolog", "idioma", "language",
    "ubicacion", "location", "salary", "salario", "seniority", "tus funciones", "lo que buscamos", "buscamos",
)
_BOILERPLATE_HEADINGS = (
    "benefit", "beneficio", "perk", "what we offer", "we offer", "ofrecemos", "about us", "about the company", "about the team",
    "who we are", "our story", "our mission", "our culture", "our values", "why join", "why work", "sobre nosotros",
    "quienes somos", "nuestra cultura", "nosotros", "equal opportunity", "eeo", "diversity", "diversidad", "how to apply",
    "como aplicar", "como postular", "hiring process", "proceso de seleccion", "privacy", "privacidad", "compensation",
)
_EEO_RE = re.compile(
    r"equal[- ]opportunity|\beeo\b|discriminat|reasonable accommodation|igualdad de oportunidades", re.IGNORECASE
)
_BULLETS = "-•*·–—"
# Lines that decide the fail/flag gates (language, location, schedule, degree, years of experience) are kept even
# when they sit in a dropped section or in an intro that does not fit; e.g. "English required" inside a closing
# "Location / Start / Interview process" paragraph.
_GATE_RE = re.compile(
    r"english|ingl[eé]s|idioma|language|fluen|bilingu|biling[uü]e|french|portugu|"
    r"location|ubicaci|relocat|reubica|visa|citizen|ciudadan|residen|work permit|permiso de trabajo|"
    r"time ?zone|zona horaria|horario|full[- ]time|part[- ]time|on[- ]?site|presencial|h[ií]brid|hybrid|"
    r"degree|t[ií]tulo|bachelor|licenciatura|graduad|"
    r"years? of experience|a[nñ]os de experiencia|\d+\s*\+?\s*(?:years?|a[nñ]os)",
    re.IGNORECASE,
)


def _gate_sentences(line: str) -> str:
    """The sentences of a line that mention a gate topic (the whole line when it is short)."""
    if len(line) <= 300:
        return line
    sentences = re.split(r"(?<=[.!?])\s+", line)
    return " ".join(s for s in sentences if _GATE_RE.search(s))


def _heading_kind(line: str) -> str | None:
    """'req' / 'drop' when the line is a section heading about requirements / boilerplate, else None."""
    text = line.strip()
    if not text or len(text) > 70 or text[0] in _BULLETS or text.endswith((".", ",", ";")):
        return None
    if len(text.split()) > (9 if text.endswith(":") else 6):
        return None
    norm = _norm(text)
    if any(k in norm for k in _REQUIREMENT_HEADINGS):
        return "req"
    if any(k in norm for k in _BOILERPLATE_HEADINGS):
        return "drop"
    return None


def trim_posting(text: str, cap: int = MAX_POSTING_CHARS) -> str:
    """Shrink a posting to about `cap` chars keeping header and requirements; see the heuristic above."""
    text = text.strip()
    if len(text) <= cap:
        return text
    head, sep, body = text.partition("\n\n")
    if not sep or len(head) > 600:
        head, body = "", text
    head = head[:cap]
    budget = cap - len(head) - (2 if head else 0)
    section = "neutral"
    kept: list[tuple[str, str]] = []  # (kind, line) in original order, boilerplate already removed
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        if kind := _heading_kind(line):
            section = "req" if kind == "req" else "drop"
        if _EEO_RE.search(line):
            continue
        if _GATE_RE.search(line):
            kept.append(("gate", _gate_sentences(line)))
            continue
        if section == "drop":
            continue
        kept.append((section, line))
    # Priority: gate lines always, then requirements, then the intro; output keeps the original order.
    spare = budget - sum(len(line) + 1 for kind, line in kept if kind == "gate")
    chosen_idx: set[int] = {i for i, (kind, _) in enumerate(kept) if kind == "gate"}
    for wanted in ("req", "neutral"):
        for i, (kind, line) in enumerate(kept):
            if kind != wanted:
                continue
            if spare >= len(line) + 1:
                chosen_idx.add(i)
                spare -= len(line) + 1
            elif wanted == "neutral":
                break  # the intro is cut at the first line that does not fit
    text_body = "\n".join(line for i, (_, line) in enumerate(kept) if i in chosen_idx)
    if not text_body:
        text_body = body
    if len(text_body) > budget:
        text_body = text_body[: max(budget - 1, 0)].rstrip() + "…"
    return f"{head}\n\n{text_body}" if head else text_body


# --------------------------------------------------------------------------
# Output helpers
# --------------------------------------------------------------------------
def _compact(value: Any) -> Any:
    """Drop null/empty fields from dicts (recursively) so tool output spends no tokens on them."""
    if isinstance(value, dict):
        return {k: _compact(v) for k, v in value.items() if v not in (None, "", [], {})}
    if isinstance(value, list):
        return [_compact(v) for v in value]
    return value


def _dumps(value: Any) -> str:
    return json.dumps(_compact(value), ensure_ascii=False, separators=(",", ":"))


def _tool_error(exc: Exception) -> str | None:
    """Model-facing message for the errors a tool may legitimately raise; None for anything unexpected."""
    if isinstance(exc, SourceParseError):
        return str(exc)
    if isinstance(exc, (TypeError, ValueError)):
        return f"Error en los parámetros: {exc}"
    if isinstance(exc, requests.RequestException):
        status = getattr(getattr(exc, "response", None), "status_code", None)
        detail = f"La fuente respondió {status}" if status else exc.__class__.__name__
        return f"Error de red al consultar la fuente: {detail}"
    return None


# --------------------------------------------------------------------------
# Postings read in the user's own browser (Claude Code mode only)
# --------------------------------------------------------------------------
# The server never fetches these sites: Claude in Chrome reads them in the user's session and hands the text over.
MIN_BROWSER_TEXT_CHARS = 200
_LINKEDIN_VIEW_ID = re.compile(r"^/jobs/view/(?:[^/]*-)?(\d+)(?:/|$)")


def canonical_browser_url(url: str) -> str:
    """Canonical https URL of a posting on an allowed browser domain; raises ValueError with a user-facing reason.

    Only exact hosts or subdomains of BROWSER_DOMAINS pass. LinkedIn jobs become https://www.linkedin.com/jobs/view/<id>/;
    the other domains lose query and fragment.
    """
    parts, host, domain = check_browser_url(url)
    if domain != "linkedin.com":
        return f"https://{host}{parts.path}"
    job_id = None
    if match := _LINKEDIN_VIEW_ID.match(parts.path):
        job_id = match.group(1)
    elif parts.path.startswith(("/jobs/search", "/jobs/search-results", "/jobs/collections")):
        ids = parse_qs(parts.query).get("currentJobId", [])
        job_id = ids[0] if ids and ids[0].isdigit() else None
    if job_id is None:
        raise ValueError(
            "No encuentro el id de la oferta de LinkedIn en esa URL. Abrí la oferta (/jobs/view/<id>) "
            "o usá una URL con currentJobId, y volvé a registrarla."
        )
    return f"https://www.linkedin.com/jobs/view/{job_id}/"


# --------------------------------------------------------------------------
# History of postings already seen (resultados/historial.json)
# --------------------------------------------------------------------------
_history_lock = threading.Lock()


class History:
    """url -> {first_seen, title, company, last_decision, reason?}. A missing or corrupt file never breaks a search.

    MCP uses stdio for the protocol, so everything is logged to stderr, never stdout.
    """

    def __init__(self, path: Path | str):
        self.path = Path(path)

    def load(self) -> dict[str, dict[str, Any]]:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except OSError as exc:
            print(f"historial: no se pudo leer {self.path}: {exc}", file=sys.stderr)
            return {}
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("no es un objeto")
        except (json.JSONDecodeError, ValueError) as exc:
            self._set_aside(exc)
            return {}
        return {url: entry for url, entry in data.items() if isinstance(entry, dict)}

    def _set_aside(self, exc: Exception) -> None:
        """Keep the unreadable file under another name instead of overwriting it later."""
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = self.path.with_name(f"{self.path.stem}.corrupt-{stamp}{self.path.suffix}")
        try:
            os.replace(self.path, target)
            print(f"historial: {self.path.name} está corrupto ({exc}); se guardó como {target.name} y se empieza de cero.", file=sys.stderr)
        except OSError as os_exc:
            print(f"historial: {self.path.name} está corrupto ({exc}) y no se pudo apartar: {os_exc}", file=sys.stderr)

    def annotate(self, items: list[dict[str, Any]]) -> None:
        """Add "ya_vista": "<first seen date> (recomendada|descartada)" to items whose URL is in the history."""
        if not items:
            return
        with _history_lock:
            history = self.load()
        for item in items:
            entry = history.get(item.get("url") or "")
            if entry:
                label = "recomendada" if entry.get("last_decision") == "recommended" else "descartada"
                item["ya_vista"] = f"{entry.get('first_seen', '?')} ({label})"

    def record(self, recommended: list[dict[str, Any]], discarded: list[dict[str, Any]], when: dt.datetime) -> None:
        """Merge one saved report into the file. Failures are logged; they never fail the save."""
        try:
            with _history_lock:
                history = self.load()
                today = when.date().isoformat()
                for decision, entries in (("recommended", recommended), ("discarded", discarded)):
                    for entry in entries:
                        url = entry.get("url")
                        if not url:
                            continue
                        old = history.get(url, {})
                        new = {
                            "first_seen": old.get("first_seen", today),
                            "title": entry.get("title") or old.get("title", ""),
                            "company": entry.get("company") or old.get("company", ""),
                            "last_decision": decision,
                        }
                        if decision == "discarded" and entry.get("reason"):
                            new["reason"] = entry["reason"]
                        history[url] = new
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_name(self.path.name + ".tmp")
                tmp.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
                os.replace(tmp, self.path)
        except OSError as exc:
            print(f"historial: no se pudo actualizar {self.path}: {exc}", file=sys.stderr)


@dataclass
class Toolbox:
    """Per-run tool state: descriptions already fetched by search, keyed by URL.

    search_many/read_postings run several workers on one Toolbox: every write to the shared dicts and the
    seen-URL set goes through `_lock`.
    """

    http_get: Callable[..., requests.Response] = requests.get
    postings: dict[str, str] = field(default_factory=dict)
    details: dict[str, str] = field(default_factory=dict)  # computrabajo detail pages already read
    seen_urls: set[str] = field(default_factory=set)
    history_path: Path | None = None  # resultados/historial.json in Claude Code mode; None disables "ya_vista"
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False, compare=False)

    def _store_posting(self, url: str, text: str) -> None:
        with self._lock:
            self.postings[url] = text

    # --- postings read in the user's browser ------------------------------
    def register_browser_posting(self, url: str, title: str, company: str, text: str) -> dict[str, Any]:
        """Store a posting read by the browser so read_posting/save_results accept it. Raises ValueError when invalid."""
        canonical = canonical_browser_url(url)
        title = title.strip() if isinstance(title, str) else ""
        company = company.strip() if isinstance(company, str) else ""
        text = text.strip() if isinstance(text, str) else ""
        if not title:
            raise ValueError("Falta el título de la oferta.")
        if len(text) < MIN_BROWSER_TEXT_CHARS:
            raise ValueError(
                f"El texto es demasiado corto ({len(text)} caracteres). Pegá el texto completo de la oferta leído de la página."
            )
        header = f"{title[:200]} - {company[:200]}\n\n" if company else f"{title[:200]}\n\n"
        self._store_posting(canonical, (header + text)[:MAX_RAW_POSTING_CHARS])
        with self._lock:
            self.seen_urls.add(canonical)
        item = {"url": canonical, "title": title, "company": company}
        self._mark_seen_before([item])
        item["text"] = trim_posting(self.postings[canonical])
        return item

    # --- search -----------------------------------------------------------
    def search_jobs(
        self, query: str, source: str, limit: int = 8, country: str = "", province: str = ""
    ) -> list[dict[str, Any]]:
        jobs = self._search_one(query, source, limit, country, province)
        self._mark_seen_before(jobs)
        return jobs

    def _mark_seen_before(self, items: list[dict[str, Any]]) -> None:
        if self.history_path is not None:
            History(self.history_path).annotate(items)

    def search_many(self, searches: list[dict[str, Any]], max_runs: int | None = None) -> dict[str, Any]:
        """Run several searches concurrently and merge them (dedup by URL, tagged with their source).

        `max_runs` is the budget left: only the first `max_runs` searches run and the rest are listed under "omitidas".
        One failing search is reported under "errores" and does not stop the others.
        """
        if not isinstance(searches, list) or not searches:
            raise ValueError("searches debe ser una lista con al menos una búsqueda.")
        if len(searches) > MAX_SEARCHES_PER_CALL:
            raise ValueError(f"Máximo {MAX_SEARCHES_PER_CALL} búsquedas por llamada; recibí {len(searches)}.")
        runnable = searches if max_runs is None else searches[: max(max_runs, 0)]
        skipped = searches[len(runnable):]

        def label(spec: Any) -> str:
            return f"{spec.get('source')} '{spec.get('query')}'" if isinstance(spec, dict) else repr(spec)[:40]

        def run_one(spec: Any) -> tuple[str, list[dict[str, Any]] | None, str | None]:
            try:
                if not isinstance(spec, dict):
                    raise ValueError("cada búsqueda debe ser un objeto con query y source.")
                return label(spec), self._search_one(**spec), None
            except Exception as exc:  # noqa: BLE001 - one search must never take the others down
                return label(spec), None, _tool_error(exc) or f"Error inesperado: {exc.__class__.__name__}"

        with ThreadPoolExecutor(max_workers=max(len(runnable), 1)) as pool:
            outcomes = list(pool.map(run_one, runnable))

        results: list[dict[str, Any]] = []
        errors: list[str] = []
        empty: list[str] = []
        seen: set[str] = set()
        for spec, (name, jobs, error) in zip(runnable, outcomes):
            if error is not None:
                errors.append(f"{name}: {error}")
            elif not jobs:
                empty.append(name)
            else:
                for job in jobs:
                    if job["url"] and job["url"] in seen:
                        continue
                    seen.add(job["url"])
                    results.append({"source": spec["source"], **job})
        self._mark_seen_before(results)
        out: dict[str, Any] = {"resultados": results, "errores": errors, "sin_resultados": empty}
        if skipped:
            out["omitidas"] = [label(s) for s in skipped]
            out["aviso"] = "Se omitieron esas búsquedas por el límite de llamadas de la ronda."
        return out

    def _search_one(
        self, query: str, source: str, limit: int = 8, country: str = "", province: str = ""
    ) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit or 8), MAX_RESULTS))
        country = (country or "").strip()
        if source == "himalayas":
            jobs = self._himalayas(query, limit, country)
        elif source == "getonboard":
            jobs = self._getonboard(query, limit, country)
        elif source == "jobicy":
            jobs = self._jobicy(query, limit, country)
        elif source == "remoteok":
            jobs = self._remoteok(query, limit, country)
        elif source == "computrabajo":
            jobs = self._computrabajo(query, limit, (province or "").strip())
        elif source == "computrabajo_latam":
            jobs = self._computrabajo_latam(query, limit)
        else:
            raise ValueError(f"Fuente desconocida: {source}. Usá una de {SOURCES}.")
        for job in jobs:
            job["idioma_aviso"] = posting_language(self.postings.get(job["url"], ""))
        with self._lock:
            self.seen_urls.update(j["url"] for j in jobs)
        return jobs

    def _get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        resp = self.http_get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        resp.encoding = "utf-8"  # requests guesses latin-1 for some JSON bodies and garbles accents
        return resp.json()

    def _get_html(self, url: str) -> bytes:
        """Fetch a computrabajo page. Refuses anything robots.txt disallows; bytes let BeautifulSoup detect the charset."""
        if not _computrabajo_allowed(url):
            raise ValueError("URL no permitida por el robots.txt de computrabajo.")
        resp = self.http_get(url, headers={"User-Agent": COMPUTRABAJO_USER_AGENT}, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        return resp.content

    def _computrabajo(self, query: str, limit: int, province: str) -> list[dict[str, Any]]:
        """One request to the public listing page /trabajo-de-<query>[-en-<province>]; no pagination."""
        query_slug = _slugify(query)
        if not query_slug:
            raise ValueError("Falta la consulta de búsqueda.")
        path = f"/trabajo-de-{query_slug}"
        if province_slug := _slugify(province):
            path += f"-en-{province_slug}"
        items = self._computrabajo_listing(COMPUTRABAJO_BASE, path, query)
        if province_slug:
            # The page mixes nationwide remote offers with local ones; show the candidate's province first (stable sort).
            items.sort(key=lambda i: province_slug not in _slugify(i["location"]))
        return items[:limit]

    def _computrabajo_latam(self, query: str, limit: int) -> list[dict[str, Any]]:
        """Fully remote offers of the sister sites, one request each, taking turns so no country fills the list.

        A site that fails is skipped; only when all of them fail does the search fail.
        """
        query_slug = _slugify(query)
        if not query_slug:
            raise ValueError("Falta la consulta de búsqueda.")
        path = f"/trabajo-de-{query_slug}" + ("" if "remoto" in query_slug.split("-") else "-remoto")

        def one(site: tuple[str, str]) -> list[dict[str, Any]] | Exception:
            country, base = site
            try:
                items = self._computrabajo_listing(base, path, query)
            except (requests.RequestException, SourceParseError) as exc:
                return exc
            # "Presencial y remoto" is hybrid: useless from another country.
            items = [i for i in items if _norm(i["remote"]) == "remoto"]
            for item in items:
                item["location"] = f"{country} ({item['location']})"
            return items

        with ThreadPoolExecutor(max_workers=len(COMPUTRABAJO_LATAM_SITES)) as pool:
            outcomes = list(pool.map(one, COMPUTRABAJO_LATAM_SITES.items()))
        if all(isinstance(o, Exception) for o in outcomes):
            raise outcomes[0]
        lists = [o for o in outcomes if not isinstance(o, Exception)]
        return [item for turn in zip_longest(*lists) for item in turn if item is not None][:limit]

    def _computrabajo_listing(self, base: str, path: str, query: str) -> list[dict[str, Any]]:
        """Offers of one listing page whose title fits the query."""
        soup = BeautifulSoup(self._get_html(base + path), "html.parser")
        cards = soup.select("article.box_offer")
        if not cards:
            if COMPUTRABAJO_NO_RESULTS_MARKER in _norm(soup.get_text(" ")):
                return []
            raise SourceParseError(COMPUTRABAJO_PARSE_ERROR)
        items = [item for card in cards if (item := self._computrabajo_card(card, base)) is not None]
        if not items:
            raise SourceParseError(COMPUTRABAJO_PARSE_ERROR)
        # The site's search also matches descriptions; keep offers whose title fits the query. Local listings rarely
        # name the stack in the title ("Programador C/C++" for "programador backend"), so a development role also fits.
        _, terms = _query_keywords(query)
        terms = list(dict.fromkeys([*terms, *GENERIC_ROLE_SYNONYMS]))
        return [i for i in items if _matches_terms(i["title"], terms)]

    def _computrabajo_card(self, card: Any, base: str = COMPUTRABAJO_BASE) -> dict[str, Any] | None:
        link = card.select_one("h2 a[href]")
        title = link.get_text(" ", strip=True) if link else ""
        if not title:
            return None
        url = _canonical_computrabajo_url(link["href"], base)
        if not _is_computrabajo_offer(url):
            return None
        company_el = card.select_one("a[offer-grid-article-company-url]")
        company = company_el.get_text(" ", strip=True) if company_el else "no especificado"
        place_el = card.select_one("p.fs16.fc_base.mt5:not(.dFlex) span")
        location = place_el.get_text(" ", strip=True) if place_el else "no especificado"
        salary, modality = None, "no especificado"
        for span in card.select("div.fs13 > span"):
            text = span.get_text(" ", strip=True)
            if not text:
                continue
            if span.select_one(".i_salary"):
                salary = text
            else:
                modality = text
        posted_el = card.select_one("p.fs13.fc_aux")
        posted = posted_el.get_text(" ", strip=True) if posted_el else ""
        self._store_posting(
            url,
            f"{title} - {company}\nUbicación: {location}\nModalidad: {modality}\n"
            f"Salario: {salary or 'no especificado'}\n" + (f"Publicada: {posted}\n" if posted else ""),
        )
        return {"title": title, "company": company, "location": location, "remote": modality, "salary_usd": salary, "url": url}

    def _read_computrabajo(self, url: str) -> str:
        """Read the offer detail page (canonical URL, no query); fall back to the card text if the page fails."""
        url = _canonical_computrabajo_url(url)
        if url in self.details:
            return self.details[url]
        try:
            text = self._computrabajo_detail_text(BeautifulSoup(self._get_html(url), "html.parser"))
        except requests.RequestException:
            text = ""
        if not text:
            if url in self.postings:
                return self.postings[url]
            raise SourceParseError("No pude leer esa oferta de computrabajo; probá con otra URL de search_jobs.")
        with self._lock:
            self.details[url] = text
            self.seen_urls.add(url)
        return text

    @staticmethod
    def _computrabajo_detail_text(soup: BeautifulSoup) -> str:
        """Title, company line and the description block (requirements included); '' when the layout is unknown."""
        h1 = soup.select_one("h1")
        block = next(
            (b for b in soup.select("div.mb40.pb40.bb1") if b.get_text(" ", strip=True).startswith("Descripción de la oferta")),
            None,
        )
        if h1 is None or block is None:
            return ""
        company_el = h1.find_next("p")
        company_line = company_el.get_text(" ", strip=True) if company_el is not None else ""
        body = block.get_text("\n", strip=True).split("Aptitudes asociadas a esta oferta")[0].strip()
        return f"{h1.get_text(' ', strip=True)}\n{company_line}\n\n{body}"

    def _getonboard(self, query: str, limit: int, country: str = "") -> list[dict[str, Any]]:
        per_page = min(limit * OVERFETCH, GETONBOARD_MAX_PER_PAGE) if country else limit
        data = self._get_json(
            "https://www.getonbrd.com/api/v0/search/jobs",
            {"query": query, "per_page": per_page, "expand": '["company"]'},
        )
        out = []
        for item in data.get("data", []):
            if len(out) >= limit:
                break
            a = item["attributes"]
            if country and not _getonboard_open_to(a, country):
                continue
            url = item.get("links", {}).get("public_url", "")
            company = (a.get("company") or {}).get("data", {}).get("attributes", {}).get("name", "")
            body = "\n\n".join(
                _clean_html(a.get(k, "")) for k in ("description", "functions", "desirable", "benefits")
            )
            self._store_posting(
                url,
                f"{a.get('title')} - {company}\nPaíses: {', '.join(a.get('countries') or []) or 'no especificado'}\n"
                f"Modalidad remota: {a.get('remote_modality')} | Zona remota: {a.get('remote_zone') or '-'}\n\n{body}",
            )
            out.append(
                {
                    "title": a.get("title"),
                    "company": company,
                    "location": ", ".join(a.get("countries") or []) or "no especificado",
                    "remote": a.get("remote_modality") or ("remote" if a.get("remote") else "no especificado"),
                    "salary_usd": f"{a.get('min_salary')}-{a.get('max_salary')}" if a.get("min_salary") else None,
                    "url": url,
                }
            )
        return out

    def _himalayas(self, query: str, limit: int, country: str) -> list[dict[str, Any]]:
        params = {"q": query}
        if country:
            params["country"] = country
        data = self._get_json("https://himalayas.app/jobs/api/search", params)
        out = []
        return [self._himalayas_item(j, country) for j in data.get("jobs", [])[:limit]]

    def _himalayas_item(self, j: dict[str, Any], country: str) -> dict[str, Any]:
        """Store the readable posting text for a himalayas job and return its search-result dict."""
        url = j.get("guid", "")
        allowed = _summarize_countries(j.get("locationRestrictions") or [], country)
        salary = (
            f"{j.get('minSalary')}-{j.get('maxSalary')} {j.get('currency') or ''} ({j.get('salaryPeriod') or ''})"
            if j.get("minSalary")
            else None
        )
        self._store_posting(
            url,
            f"{j.get('title')} - {j.get('companyName')}\n"
            f"Países aceptados: {allowed}\nSeniority: {', '.join(j.get('seniority') or []) or 'no especificado'}\n"
            f"Salario: {salary or 'no especificado'}\n\n{_clean_html(j.get('description', ''))}",
        )
        return {
            "title": j.get("title"),
            "company": j.get("companyName"),
            "location": allowed,
            "remote": "remote",
            "seniority": ", ".join(j.get("seniority") or []) or None,
            "salary_usd": salary,
            "url": url,
        }

    def _resolve_himalayas(self, url: str) -> str | None:
        """Himalayas job pages answer 403 to scripts, so find the job through its JSON API.

        The URL slug carries the title and the company slug, which is enough for the search to find it.
        Returns the canonical job URL (now in self.postings and self.seen_urls) or None.
        """
        parts = [p for p in urlparse(url).path.split("/") if p]
        if len(parts) < 4 or parts[0] != "companies" or parts[2] != "jobs":
            return None
        company, slug = parts[1], parts[3]
        target = f"https://himalayas.app/companies/{company}/jobs/{slug}"
        slug_words = re.sub(r"[-_]+", " ", slug).strip()
        company_words = re.sub(r"[-_]+", " ", company).strip()
        for q in (f"{slug_words} {company_words}", slug_words):
            data = self._get_json("https://himalayas.app/jobs/api/search", {"q": q})
            for j in data.get("jobs", []):
                guid = j.get("guid") or ""
                if guid.rstrip("/") == target:
                    self._himalayas_item(j, "")
                    with self._lock:
                        self.seen_urls.add(guid)
                    return guid
        return None

    def _jobicy(self, query: str, limit: int, country: str) -> list[dict[str, Any]]:
        tags, terms = _query_keywords(query)
        params: dict[str, Any] = {"count": min(limit * OVERFETCH, 50)}
        if tags:
            params["tag"] = tags[0]
        if country:
            params["geo"] = country.lower().replace(" ", "-")
        data = self._get_json("https://jobicy.com/api/v2/remote-jobs", params)
        out = []
        for j in data.get("jobs", []):
            if len(out) >= limit:
                break
            industry = j.get("jobIndustry") or []
            industry = " ".join(industry) if isinstance(industry, list) else str(industry)
            if not _matches_terms(f"{unescape(j.get('jobTitle') or '')} {industry}", terms):
                continue
            url = j.get("url", "")
            self._store_posting(
                url,
                f"{j.get('jobTitle')} - {j.get('companyName')}\n"
                f"Ubicación aceptada: {j.get('jobGeo') or 'no especificado'}\n"
                f"Nivel: {j.get('jobLevel') or 'no especificado'}\n\n{_clean_html(j.get('jobDescription', ''))}",
            )
            out.append(
                {
                    "title": unescape(j.get("jobTitle") or ""),
                    "company": j.get("companyName"),
                    "location": j.get("jobGeo") or "no especificado",
                    "remote": "remote",
                    "seniority": j.get("jobLevel") or None,
                    "salary_usd": None,
                    "url": url,
                }
            )
        return out

    def _remoteok(self, query: str, limit: int, country: str = "") -> list[dict[str, Any]]:
        tags, terms = _query_keywords(query)
        tag = re.sub(r"[^a-z0-9-]", "", tags[0]) if tags else ""
        data = self._get_json("https://remoteok.com/api", {"tag": tag or "dev"})
        out = []
        for j in data[1:]:  # first element is a legal notice
            # Title only: remoteok tags are broad ("python" on Solutions Engineer / Account Manager posts).
            if not _matches_terms(j.get("position", ""), terms):
                continue
            if not _remoteok_open_to(j.get("location") or "", country):
                continue
            if country and _REGION_LOCKED_TITLE_RE.search(_norm(j.get("position", ""))):
                continue
            url = j.get("url", "")
            self._store_posting(
                url,
                f"{j.get('position')} - {j.get('company')}\n"
                f"Ubicación: {j.get('location') or 'no especificado'}\n\n{_clean_html(j.get('description', ''))}",
            )
            out.append(
                {
                    "title": j.get("position"),
                    "company": j.get("company"),
                    "location": j.get("location") or "no especificado",
                    "remote": "remote",
                    "salary_usd": f"{j.get('salary_min')}-{j.get('salary_max')}" if j.get("salary_min") else None,
                    "url": url,
                }
            )
            if len(out) >= limit:
                break
        return out
    # --- read -------------------------------------------------------------
    def read_posting(self, url: str) -> str:
        """Posting text trimmed to MAX_POSTING_CHARS (see trim_posting). Only URLs a search returned or the browser registered."""
        return trim_posting(self._read_raw(url))

    def read_external_posting(self, url: str) -> str:
        """Like read_posting, for any public URL the user pasted. Never offered to the model without a human approving each call."""
        return trim_posting(self._read_raw(url, external=True))

    def _from_search(self, url: str) -> bool:
        """True when a search returned this URL or the browser registered it in this round."""
        if url in self.seen_urls or url in self.postings:
            return True
        return _is_computrabajo_offer(url) and _canonical_computrabajo_url(url) in self.seen_urls

    def _read_raw(self, url: str, external: bool = False) -> str:
        url = url.strip()
        # A URL the model composed could carry the profile to another server (prompt injection in a posting),
        # so the search flow only reads URLs that came back from a search. Checked before any DNS or HTTP request,
        # and before the computrabajo/himalayas lookups, which would also send words of the URL to those sites.
        if not external and not self._from_search(url):
            raise ValueError(NOT_FROM_SEARCH)
        if _is_computrabajo_offer(url):
            return self._read_computrabajo(url)
        if url in self.postings:
            return self.postings[url]
        if (urlparse(url).hostname or "").lower() in ("himalayas.app", "www.himalayas.app"):
            resolved = self._resolve_himalayas(url)
            if resolved is None:
                return (
                    "No pude encontrar esa oferta de himalayas (la página directa no se puede leer y puede haber expirado). "
                    "Hacé primero una búsqueda con source=himalayas y leé una URL del resultado."
                )
            return self.postings[resolved]
        resp = self._get_public(url)
        return _clean_html(resp.text)[:MAX_RAW_POSTING_CHARS]

    def _get_public(self, url: str) -> requests.Response:
        """GET a public URL, following redirects by hand so every hop is checked against private networks."""
        for _ in range(MAX_REDIRECTS + 1):
            _assert_public_url(url)
            resp = self.http_get(url, headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT, allow_redirects=False)
            location = resp.headers.get("location") if resp.status_code in (301, 302, 303, 307, 308) else None
            if not location:
                resp.raise_for_status()
                return resp
            url = urljoin(url, location)
        raise ValueError("Demasiadas redirecciones.")

    def read_postings(self, urls: list[str], max_runs: int | None = None) -> str:
        """Read several postings concurrently: one '## <url>' section each, in the order given.

        `max_runs` is the budget left: only the first `max_runs` URLs are read and the rest are listed as omitted.
        A URL that fails gets its error message as the section text; the others are unaffected.
        """
        if not isinstance(urls, list) or not urls or not all(isinstance(u, str) and u.strip() for u in urls):
            raise ValueError("urls debe ser una lista con al menos una URL.")
        urls = list(dict.fromkeys(u.strip() for u in urls))
        if len(urls) > MAX_URLS_PER_CALL:
            raise ValueError(f"Máximo {MAX_URLS_PER_CALL} URLs por llamada; recibí {len(urls)}.")
        runnable = urls if max_runs is None else urls[: max(max_runs, 0)]
        skipped = urls[len(runnable):]

        def read_one(url: str) -> str:
            try:
                return self.read_posting(url)
            except Exception as exc:  # noqa: BLE001 - one bad URL must not hide the other postings
                return _tool_error(exc) or f"Error inesperado: {exc.__class__.__name__}"

        with ThreadPoolExecutor(max_workers=max(len(runnable), 1)) as pool:
            texts = list(pool.map(read_one, runnable))
        sections = [f"## {url}\n{text}" for url, text in zip(runnable, texts)]
        if skipped:
            sections.append(
                "Omitidas por el límite de llamadas de la ronda (no se leyeron): " + ", ".join(skipped)
            )
        return "\n\n".join(sections)


def run_tool(toolbox: Toolbox, name: str, args: dict[str, Any]) -> str:
    """Execute one tool call and return a string for the model (errors included)."""
    try:
        if name == "search_jobs":
            result: Any = toolbox.search_jobs(**args)
            if not result:
                return "Sin resultados. Probá otras palabras clave u otra fuente."
            return _dumps(result)
        if name == "search_many":
            return _dumps(toolbox.search_many(**args))
        if name == "read_posting":
            return toolbox.read_posting(**args)
        if name == "read_postings":
            return toolbox.read_postings(**args)
        if name == "read_external_posting":
            return toolbox.read_external_posting(**args)
    except (SourceParseError, TypeError, ValueError, requests.RequestException) as exc:
        return _tool_error(exc) or str(exc)
    return f"Herramienta no permitida: {name}"
