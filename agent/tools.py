"""Step 3 - tools: plain Python functions plus a description the model can read.

Only public job-board APIs are used (no scraping of LinkedIn or sites that forbid it).
Each agent run gets its own Toolbox instance, so concurrent users never share state.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from dataclasses import dataclass, field
from html import unescape
from typing import Any, Callable
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

USER_AGENT = "job-search-agent/0.1 (+local app)"
HTTP_TIMEOUT = 20
MAX_RESULTS = 10
MAX_POSTING_CHARS = 6_000
SOURCES = ("himalayas", "getonboard", "jobicy", "remoteok")
MAX_LISTED_COUNTRIES = 6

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
                "jobicy: remoto global, filtra por país. remoteok: remoto global, en inglés."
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
                            "himalayas y jobicy lo usan para devolver solo ofertas abiertas a ese país."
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
                                "missing_requirements": {"type": "array", "items": {"type": "string"}},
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
    seen_urls: set[str] = field(default_factory=set)

    # --- search -----------------------------------------------------------
    def search_jobs(self, query: str, source: str, limit: int = 8, country: str = "") -> list[dict[str, Any]]:
        limit = max(1, min(int(limit or 8), MAX_RESULTS))
        country = (country or "").strip()
        if source == "himalayas":
            jobs = self._himalayas(query, limit, country)
        elif source == "getonboard":
            jobs = self._getonboard(query, limit)
        elif source == "jobicy":
            jobs = self._jobicy(query, limit, country)
        elif source == "remoteok":
            jobs = self._remoteok(query, limit)
        else:
            raise ValueError(f"Fuente desconocida: {source}. Usá una de {SOURCES}.")
        self.seen_urls.update(j["url"] for j in jobs)
        return jobs

    def _get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        resp = self.http_get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        return resp.json()

    def _getonboard(self, query: str, limit: int) -> list[dict[str, Any]]:
        data = self._get_json(
            "https://www.getonbrd.com/api/v0/search/jobs",
            {"query": query, "per_page": limit, "expand": '["company"]'},
        )
        out = []
        for item in data.get("data", [])[:limit]:
            a = item["attributes"]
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
        for j in data.get("jobs", [])[:limit]:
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
            out.append(
                {
                    "title": j.get("title"),
                    "company": j.get("companyName"),
                    "location": allowed,
                    "remote": "remote",
                    "seniority": ", ".join(j.get("seniority") or []) or None,
                    "salary_usd": salary,
                    "url": url,
                }
            )
        return out

    def _jobicy(self, query: str, limit: int, country: str) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"count": limit}
        words = query.lower().split()
        if words:
            params["tag"] = words[0]
        if country:
            params["geo"] = country.lower().replace(" ", "-")
        data = self._get_json("https://jobicy.com/api/v2/remote-jobs", params)
        out = []
        for j in data.get("jobs", [])[:limit]:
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
        tag = re.sub(r"[^a-z0-9-]", "", query.lower().split()[0]) if query.strip() else "dev"
        data = self._get_json("https://remoteok.com/api", {"tag": tag})
        words = [w for w in query.lower().split() if w]
        out = []
        for j in data[1:]:  # first element is a legal notice
            haystack = f"{j.get('position', '')} {' '.join(j.get('tags') or [])}".lower()
            if words and not all(w in haystack for w in words[1:]):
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
        if url in self.postings:
            return self.postings[url][:MAX_POSTING_CHARS]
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
    except (TypeError, ValueError) as exc:
        return f"Error en los parámetros: {exc}"
    except requests.RequestException as exc:
        return f"Error de red al consultar la fuente: {exc.__class__.__name__}"
    return f"Herramienta no permitida: {name}"
