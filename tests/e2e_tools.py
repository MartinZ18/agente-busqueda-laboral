"""E2E checks for the job-search tools against the real public APIs (no mocks).

Run: python tests/e2e_tools.py
Exits non-zero on any failure. A check that ends with nothing to assert on prints
"SIN DATOS" and counts as a warning, not a pass.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import requests  # noqa: E402

from agent.tools import COMPUTRABAJO_DISALLOWED, GENERIC_ROLE_SYNONYMS, Toolbox, run_tool  # noqa: E402

HIMALAYAS_URL = "https://himalayas.app/companies/concurrences/jobs/ai-full-stack-developer-new-grad"
UNKNOWN_URL = "https://himalayas.app/companies/nope/jobs/does-not-exist-123"

passed: list[str] = []
failed: list[str] = []
warnings: list[str] = []
all_items: list[dict] = []  # every search result, for the mojibake check
requested_urls: list[str] = []  # every URL the computrabajo checks asked for, for the robots check


def record(name: str, ok: bool, detail: str = "") -> None:
    (passed if ok else failed).append(name)
    print(f"[{'OK' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


def no_data(name: str) -> None:
    warnings.append(name)
    print(f"[SIN DATOS] {name}")


def search(query: str, source: str, country: str = "", limit: int = 10) -> list[dict]:
    items = Toolbox().search_jobs(query, source, limit=limit, country=country)
    all_items.extend(items)
    print(f"  {source} '{query}' country='{country}': {len(items)} items")
    for it in items:
        print(f"    - {it['title']} | {it['company']} | {it['remote']} | {it['location']}")
    return items


def check_getonboard(query: str, country: str) -> None:
    name = f"getonboard '{query}' {country}: no remote_local/hybrid/no_remote outside {country}"
    items = search(query, "getonboard", country)
    if not items:
        return no_data(name)
    bad = [
        i for i in items
        if i["remote"] != "fully_remote" and country.lower() not in i["location"].lower()
    ]
    record(name, not bad, f"{len(items)} items, offenders: {[b['title'] for b in bad]}")


def check_remoteok() -> None:
    name = "remoteok 'junior python': every title/tag matches python"
    items = search("junior python", "remoteok", limit=10)
    if not items:
        return no_data(name)
    tb = Toolbox()
    # Titles may omit the language when it is only a tag; accept the tag via the stored posting header.
    bad = [i for i in items if "python" not in i["title"].lower() and "python" not in (i.get("tags") or "")]
    # Tags are not part of the output dict, so re-run the filter's haystack through the raw API.
    if bad:
        raw = tb._get_json("https://remoteok.com/api", {"tag": "python"})
        tags_by_url = {j.get("url"): " ".join(j.get("tags") or []).lower() for j in raw[1:]}
        bad = [i for i in bad if "python" not in tags_by_url.get(i["url"], "")]
    record(name, not bad, f"{len(items)} items, offenders: {[b['title'] for b in bad]}")


def check_jobicy() -> None:
    # "junior" is seniority filler; "developer" is a generic role noun, so any dev/engineer/software
    # synonym in the title (or the job industry) is accepted. Titles like "Sales Manager" must not appear.
    name = "jobicy 'junior developer' Argentina: dev-related titles only"
    items = search("junior developer", "jobicy", "Argentina")
    if not items:
        return no_data(name)
    bad = [
        i for i in items
        if not any(s in i["title"].lower() for s in GENERIC_ROLE_SYNONYMS)
    ]
    # Industry (e.g. "Dev & Engineering") may be what matched; only report titles that also lack it in the posting.
    tb = Toolbox()
    tb.search_jobs("junior developer", "jobicy", limit=10, country="Argentina")
    bad = [i for i in bad if "dev" not in tb.postings.get(i["url"], "").split("\n\n")[0].lower()]
    record(name, not bad, f"{len(items)} items, offenders: {[b['title'] for b in bad]}")


def check_mojibake() -> None:
    name = "no mojibake in titles/companies"
    if not all_items:
        return no_data(name)
    bad = [i for i in all_items if "Ã" in f"{i['title']}{i['company']}" or "Â" in f"{i['title']}{i['company']}"]
    record(name, not bad, f"{len(all_items)} items, offenders: {[b['title'] for b in bad]}")


def check_himalayas_read() -> None:
    url = HIMALAYAS_URL
    name = "himalayas URL pasted by the user (read_external_posting), fresh Toolbox"
    try:
        tb = Toolbox()
        text = tb.read_external_posting(url)
        if "Concurrences" not in text and "No pude encontrar" in text:
            # Job likely expired: take any live himalayas URL from a search and read it with another Toolbox.
            live = Toolbox().search_jobs("python", "himalayas", limit=3)
            if not live:
                return no_data(name)
            url = live[0]["url"]
            print(f"  original job gone; using live URL {url}")
            tb = Toolbox()
            text = tb.read_external_posting(url)
            expected = live[0]["company"]
        else:
            expected = "Concurrences"
        ok = expected in text and url in tb.seen_urls and url in tb.postings
        if expected == "Concurrences":
            # The language requirement sits in a closing paragraph; trimming must not drop it (fail/flag gates).
            ok = ok and "English required" in text
        record(name, ok, f"{len(text)} chars, mentions {expected!r}, in seen_urls={url in tb.seen_urls}")
    except Exception as exc:  # noqa: BLE001 - any exception is a failure here
        record(name, False, f"raised {exc.__class__.__name__}: {exc}")


def check_himalayas_unknown() -> None:
    name = "himalayas unknown URL returns Spanish guidance, no exception"
    try:
        tb = Toolbox()
        text = tb.read_external_posting(UNKNOWN_URL)
        ok = "búsqueda" in text and "himalayas" in text and UNKNOWN_URL not in tb.seen_urls
        record(name, ok, text[:80])
    except Exception as exc:  # noqa: BLE001
        record(name, False, f"raised {exc.__class__.__name__}: {exc}")


def recording_toolbox() -> Toolbox:
    """A Toolbox whose HTTP calls are recorded so the robots check can inspect every request URL."""
    def recorder(url, *args, **kwargs):
        requested_urls.append(url)
        return requests.get(url, *args, **kwargs)
    return Toolbox(http_get=recorder)


def computrabajo_search(query: str, province: str, limit: int = 10) -> tuple[Toolbox, list[dict]]:
    tb = recording_toolbox()
    items = tb.search_jobs(query, "computrabajo", limit=limit, province=province)
    all_items.extend(items)
    print(f"  computrabajo '{query}' province='{province}': {len(items)} items")
    for it in items:
        print(f"    - {it['title']} | {it['company']} | {it['remote']} | {it['location']} | {it['salary_usd']}")
    return tb, items


def check_computrabajo_mendoza() -> Toolbox | None:
    # "programador": Mendoza listings rarely have "python" in the title, and titles are now filtered by the query.
    name = "computrabajo 'programador' Mendoza: absolute ar.computrabajo.com URLs without query, local or remote"
    tb, items = computrabajo_search("programador", "Mendoza")
    if not items:
        no_data(name)
        return None
    bad_url = [i["url"] for i in items if not re.fullmatch(r"https://ar\.computrabajo\.com/[^?#\s]+", i["url"])]
    mendoza = [i for i in items if "mendoza" in i["location"].lower()]
    # The listing mixes province jobs with nationwide remote ones; anything else would be a filter leak.
    stray = [i["title"] for i in items if "mendoza" not in i["location"].lower() and "remot" not in i["remote"].lower()]
    ok = not bad_url and not stray and all(i["title"] and i["company"] for i in items)
    record(name, ok, f"{len(items)} items, {len(mendoza)} in Mendoza, bad urls: {bad_url}, neither local nor remote: {stray}")
    return tb


def check_computrabajo_nationwide() -> None:
    name = "computrabajo 'desarrollador' nationwide: at least 3 items"
    _, items = computrabajo_search("desarrollador", "")
    record(name, len(items) >= 3, f"{len(items)} items")


def check_computrabajo_read(tb: Toolbox | None) -> None:
    name = "computrabajo read_posting: real description (same and fresh Toolbox), URL in seen_urls"
    if tb is None:
        return no_data(name)
    # Prefer the Mendoza offer (the one that matters to the candidate), else the first result.
    url = next((u for u in tb.postings if "-en-mendoza-" in u), next(iter(tb.postings)))
    boilerplate = ("cookies", "Iniciar sesión", "Ver oferta completa")
    try:
        same = tb.read_posting(url)
        fresh_tb = recording_toolbox()
        fresh = fresh_tb.read_external_posting(url + "?utm_source=x#frag")  # query/fragment must be stripped before requesting
        results = []
        for label, box, text in (("same", tb, same), ("fresh", fresh_tb, fresh)):
            good = len(text) > 300 and "Descripción de la oferta" in text and not any(b in text for b in boilerplate[:2])
            results.append((label, good, len(text), url in box.seen_urls))
        record(name, all(g and seen for _, g, _, seen in results), f"{url} -> {results}")
        print("  fresh text head:", fresh[:200].replace("\n", " | "))
    except Exception as exc:  # noqa: BLE001
        record(name, False, f"raised {exc.__class__.__name__}: {exc}")


def check_computrabajo_unknown() -> None:
    name = "computrabajo unknown province 'zzzz': no exception, empty result or message"
    try:
        tb = recording_toolbox()
        text = run_tool(tb, "search_jobs", {"query": "python", "source": "computrabajo", "province": "zzzz"})
        record(name, "Traceback" not in text and isinstance(text, str), text[:100])
    except Exception as exc:  # noqa: BLE001
        record(name, False, f"raised {exc.__class__.__name__}: {exc}")


def check_computrabajo_latam() -> None:
    name = "computrabajo_latam: only fully remote offers, from 2+ countries, whose detail page can be read"
    tb = recording_toolbox()
    items = tb.search_jobs("desarrollador junior", "computrabajo_latam", limit=10) + tb.search_jobs("python", "computrabajo_latam", limit=10)
    if not items:
        return no_data(name)
    all_items.extend(items)
    hosts = {urlsplit(i["url"]).hostname for i in items}
    hybrid = [i["title"] for i in items if i["remote"].strip().lower() != "remoto"]
    text = tb.read_posting(items[0]["url"])
    record(name, len(hosts) >= 2 and "ar.computrabajo.com" not in hosts and not hybrid and len(text) > 300 and items[0]["url"] in tb.details,
           f"{len(items)} items, hosts {sorted(hosts)}, not fully remote: {hybrid}, read {len(text)} chars")


def check_computrabajo_latam_partial_failure() -> None:
    """One country down must not lose the others; all of them down must be reported, not returned as 'no results'."""
    def broken(only: str | None):
        def http_get(url: str, **kwargs):
            if only is None or only in url:
                raise requests.ConnectionError("down")
            return requests.get(url, **kwargs)
        return http_get
    items = Toolbox(http_get=broken("mx.")).search_jobs("desarrollador", "computrabajo_latam")
    out = Toolbox(http_get=broken(None)).search_many([{"query": "python", "source": "computrabajo_latam"}])
    record("computrabajo_latam: survives one country down, reports all down",
           bool(items) and not any("//mx." in i["url"] for i in items) and len(out["errores"]) == 1 and not out["resultados"],
           f"{len(items)} items without mx, errors: {out['errores']}")


def check_language_tag() -> None:
    spanish = search("desarrollador", "himalayas", "Argentina")
    english = search("junior developer", "jobicy", "Argentina")
    if not spanish or not english:
        return no_data("idioma_aviso")
    es, en = [i["idioma_aviso"] for i in spanish], [i["idioma_aviso"] for i in english]
    record("idioma_aviso: 'desarrollador' ads read as es, jobicy ads as en",
           es.count("es") >= 0.8 * len(es) and en.count("en") >= 0.8 * len(en), f"es {es} / en {en}")


def check_computrabajo_robots() -> None:
    name = "computrabajo robots: no requested URL matches a disallowed pattern"
    if not requested_urls:
        return no_data(name)
    patterns = [re.compile("^" + re.escape(p).replace(r"\*", ".*")) for p in COMPUTRABAJO_DISALLOWED]
    offenders = []
    for u in requested_urls:
        parts = urlsplit(u)
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        if parts.query or any(r.match(target) for r in patterns):
            offenders.append(u)
    record(name, not offenders, f"{len(requested_urls)} requests, offenders: {offenders}")


def main() -> int:
    check_getonboard("python", "Argentina")
    check_getonboard("backend junior", "Argentina")
    check_remoteok()
    check_jobicy()
    check_mojibake()
    check_himalayas_read()
    check_himalayas_unknown()
    tb = check_computrabajo_mendoza()
    check_computrabajo_nationwide()
    check_computrabajo_read(tb)
    check_computrabajo_unknown()
    check_computrabajo_latam()
    check_computrabajo_latam_partial_failure()
    check_language_tag()
    check_computrabajo_robots()
    check_mojibake()
    print(f"\n{len(passed)} passed, {len(failed)} failed, {len(warnings)} SIN DATOS warnings")
    for w in warnings:
        print(f"  SIN DATOS: {w}")
    for f in failed:
        print(f"  FAILED: {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
