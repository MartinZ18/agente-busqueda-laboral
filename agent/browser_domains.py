"""Job sites the agent may read in the user's own Chrome (Claude Code mode only).

Standard library only: the navigation hook (hooks/allow_job_sites.py) loads this file
without the project's dependencies, so the server and the hook share one allowlist.
"""

from __future__ import annotations

from urllib.parse import SplitResult, urlsplit

BROWSER_DOMAINS = ("linkedin.com", "bumeran.com.ar", "zonajobs.com.ar")


def check_browser_url(url: str) -> tuple[SplitResult, str, str]:
    """(parts, host, allowed domain) of an https URL on BROWSER_DOMAINS; raises ValueError with a user-facing reason."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("Falta la URL de la oferta.")
    url = url.strip()
    if any(ch.isspace() or ch == "\\" or ord(ch) < 32 for ch in url):
        raise ValueError("La URL tiene caracteres no válidos.")
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        port = parts.port
    except ValueError:
        raise ValueError("La URL no es válida.") from None
    if parts.scheme != "https":
        raise ValueError("Solo se aceptan URLs https.")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise ValueError("La URL no puede llevar usuario ni contraseña.")
    if port not in (None, 443):
        raise ValueError("La URL no puede usar un puerto distinto del estándar.")
    domain = next((d for d in BROWSER_DOMAINS if host == d or host.endswith("." + d)), None)
    if domain is None:
        raise ValueError(f"Dominio no permitido. Solo se aceptan {', '.join(BROWSER_DOMAINS)} (y sus subdominios).")
    return parts, host, domain
