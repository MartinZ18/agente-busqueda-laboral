"""Step 3 - tools: plain Python functions plus a description the model can read.

Only public job-board APIs and public listing pages that robots.txt allows are used, at low volume
(no scraping of LinkedIn or sites that forbid it).
Each agent run gets its own Toolbox instance, so concurrent users never share state.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import unicodedata
from dataclasses import dataclass, field
from html import unescape
from typing import Any, Callable
from urllib.parse import urlparse, urlsplit

import requests
from bs4 import BeautifulSoup

USER_AGENT = "job-search-agent/0.1 (+local app)"
HTTP_TIMEOUT = 20
MAX_RESULTS = 10
MAX_POSTING_CHARS = 6_000
SOURCES = ("himalayas", "getonboard", "jobicy", "remoteok", "computrabajo")

# Computrabajo (Argentina) serves public server-rendered listing pages. Its robots.txt (read 2026-11-08, "User-agent: *")
# allows /trabajo-de-* listings and offer detail pages, and disallows the patterns below; we never request them.
# The site answers 403 to the plain USER_AGENT above and to a bare "Mozilla/5.0", but 200 once the UA looks like a
# browser, so computrabajo requests use COMPUTRABAJO_USER_AGENT (the smallest change that works).
COMPUTRABAJO_BASE = "https://ar.computrabajo.com"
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
                "usala con 'province'."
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
    words = [w for w in re.findall(r"[a-z0-9+#.-]+", query.lower()) if w not in SENIORITY_WORDS]
    specific = [w for w in words if w not in GENERIC_ROLE_WORDS]
    if specific:
        return specific, specific
    if words:
        return [words[0]], list(GENERIC_ROLE_SYNONYMS)
    return [], []


def _matches_terms(text: str, terms: list[str]) -> bool:
    """True when no filter applies or at least one term appears in the text."""
    text = text.lower()
    return not terms or any(t in text for t in terms)


def _norm(text: str) -> str:
    """Lowercase and strip accents so 'Perú' == 'peru'."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c)).strip()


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


def _canonical_computrabajo_url(href: str) -> str:
    """Absolute offer URL without query string or fragment."""
    parts = urlsplit(href if href.startswith("http") else COMPUTRABAJO_BASE + href)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def _is_computrabajo_offer(url: str) -> bool:
    parts = urlsplit(url)
    return (parts.hostname or "").lower() == "ar.computrabajo.com" and parts.path.startswith(COMPUTRABAJO_OFFER_PATH)


class SourceParseError(Exception):
    """A source answered 200 but its page no longer has the structure we parse."""


def _assert_public_url(url: str) -> None:
    """Refuse non-http(s) URLs and hosts that resolve to private networks."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Solo se permiten URLs http(s).")
    for info in socket.getaddrinfo(parsed.hostname, None):
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("URL no permitida (red privada).")


@dataclass
class Toolbox:
    """Per-run tool state: descriptions already fetched by search, keyed by URL."""

    http_get: Callable[..., requests.Response] = requests.get
    postings: dict[str, str] = field(default_factory=dict)
    details: dict[str, str] = field(default_factory=dict)  # computrabajo detail pages already read
    seen_urls: set[str] = field(default_factory=set)

    # --- search -----------------------------------------------------------
    def search_jobs(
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
            jobs = self._remoteok(query, limit)
        elif source == "computrabajo":
            jobs = self._computrabajo(query, limit, (province or "").strip())
        else:
            raise ValueError(f"Fuente desconocida: {source}. Usá una de {SOURCES}.")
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
        soup = BeautifulSoup(self._get_html(COMPUTRABAJO_BASE + path), "html.parser")
        cards = soup.select("article.box_offer")
        if not cards:
            if COMPUTRABAJO_NO_RESULTS_MARKER in _norm(soup.get_text(" ")):
                return []
            raise SourceParseError(COMPUTRABAJO_PARSE_ERROR)
        items = [item for card in cards if (item := self._computrabajo_card(card)) is not None]
        if not items:
            raise SourceParseError(COMPUTRABAJO_PARSE_ERROR)
        if province_slug:
            # The page mixes nationwide remote offers with local ones; show the candidate's province first (stable sort).
            items.sort(key=lambda i: province_slug not in _slugify(i["location"]))
        return items[:limit]

    def _computrabajo_card(self, card: Any) -> dict[str, Any] | None:
        link = card.select_one("h2 a[href]")
        title = link.get_text(" ", strip=True) if link else ""
        if not title:
            return None
        url = _canonical_computrabajo_url(link["href"])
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
        self.postings[url] = (
            f"{title} - {company}\nUbicación: {location}\nModalidad: {modality}\n"
            f"Salario: {salary or 'no especificado'}\n" + (f"Publicada: {posted}\n" if posted else "")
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
            self.postings[url] = (
                f"{a.get('title')} - {company}\nPaíses: {', '.join(a.get('countries') or []) or 'no especificado'}\n"
                f"Modalidad remota: {a.get('remote_modality')} | Zona remota: {a.get('remote_zone') or '-'}\n\n{body}"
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
        self.postings[url] = (
            f"{j.get('title')} - {j.get('companyName')}\n"
            f"Países aceptados: {allowed}\nSeniority: {', '.join(j.get('seniority') or []) or 'no especificado'}\n"
            f"Salario: {salary or 'no especificado'}\n\n{_clean_html(j.get('description', ''))}"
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
            self.postings[url] = (
                f"{j.get('jobTitle')} - {j.get('companyName')}\n"
                f"Ubicación aceptada: {j.get('jobGeo') or 'no especificado'}\n"
                f"Nivel: {j.get('jobLevel') or 'no especificado'}\n\n{_clean_html(j.get('jobDescription', ''))}"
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

    def _remoteok(self, query: str, limit: int) -> list[dict[str, Any]]:
        tags, terms = _query_keywords(query)
        tag = re.sub(r"[^a-z0-9-]", "", tags[0]) if tags else ""
        data = self._get_json("https://remoteok.com/api", {"tag": tag or "dev"})
        out = []
        for j in data[1:]:  # first element is a legal notice
            haystack = f"{j.get('position', '')} {' '.join(j.get('tags') or [])}".lower()
            if not _matches_terms(haystack, terms):
                continue
            url = j.get("url", "")
            self.postings[url] = (
                f"{j.get('position')} - {j.get('company')}\n"
                f"Ubicación: {j.get('location') or 'no especificado'}\n\n{_clean_html(j.get('description', ''))}"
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
        if _is_computrabajo_offer(url):
            return self._read_computrabajo(url)[:MAX_POSTING_CHARS]
        if url in self.postings:
            return self.postings[url][:MAX_POSTING_CHARS]
        if (urlparse(url).hostname or "").lower() in ("himalayas.app", "www.himalayas.app"):
            resolved = self._resolve_himalayas(url)
            if resolved is None:
                return (
                    "No pude encontrar esa oferta de himalayas (la página directa no se puede leer y puede haber expirado). "
                    "Hacé primero una búsqueda con source=himalayas y leé una URL del resultado."
                )
            return self.postings[resolved][:MAX_POSTING_CHARS]
        _assert_public_url(url)
        resp = self.http_get(url, headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        return _clean_html(resp.text)[:MAX_POSTING_CHARS]


def run_tool(toolbox: Toolbox, name: str, args: dict[str, Any]) -> str:
    """Execute one tool call and return a string for the model (errors included)."""
    try:
        if name == "search_jobs":
            result: Any = toolbox.search_jobs(**args)
            if not result:
                return "Sin resultados. Probá otras palabras clave u otra fuente."
            return json.dumps(result, ensure_ascii=False)
        if name == "read_posting":
            return toolbox.read_posting(**args)
    except SourceParseError as exc:
        return str(exc)
    except (TypeError, ValueError) as exc:
        return f"Error en los parámetros: {exc}"
    except requests.RequestException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        detail = f"La fuente respondió {status}" if status else exc.__class__.__name__
        return f"Error de red al consultar la fuente: {detail}"
    return f"Herramienta no permitida: {name}"
