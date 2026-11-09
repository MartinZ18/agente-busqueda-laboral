"""E2E checks for the job-search tools against the real public APIs (no mocks).

Run: python tests/e2e_tools.py
Exits non-zero on any failure. A check that ends with nothing to assert on prints
"SIN DATOS" and counts as a warning, not a pass.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from agent.tools import GENERIC_ROLE_SYNONYMS, Toolbox  # noqa: E402

HIMALAYAS_URL = "https://himalayas.app/companies/concurrences/jobs/ai-full-stack-developer-new-grad"
UNKNOWN_URL = "https://himalayas.app/companies/nope/jobs/does-not-exist-123"

passed: list[str] = []
failed: list[str] = []
warnings: list[str] = []
all_items: list[dict] = []  # every search result, for the mojibake check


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
    name = "himalayas read_posting on unseen URL, fresh Toolbox"
    try:
        tb = Toolbox()
        text = tb.read_posting(url)
        if "Concurrences" not in text and "No pude encontrar" in text:
            # Job likely expired: take any live himalayas URL from a search and read it with another Toolbox.
            live = Toolbox().search_jobs("python", "himalayas", limit=3)
            if not live:
                return no_data(name)
            url = live[0]["url"]
            print(f"  original job gone; using live URL {url}")
            tb = Toolbox()
            text = tb.read_posting(url)
            expected = live[0]["company"]
        else:
            expected = "Concurrences"
        ok = expected in text and url in tb.seen_urls and url in tb.postings
        record(name, ok, f"{len(text)} chars, mentions {expected!r}, in seen_urls={url in tb.seen_urls}")
    except Exception as exc:  # noqa: BLE001 - any exception is a failure here
        record(name, False, f"raised {exc.__class__.__name__}: {exc}")


def check_himalayas_unknown() -> None:
    name = "himalayas unknown URL returns Spanish guidance, no exception"
    try:
        tb = Toolbox()
        text = tb.read_posting(UNKNOWN_URL)
        ok = "búsqueda" in text and "himalayas" in text and UNKNOWN_URL not in tb.seen_urls
        record(name, ok, text[:80])
    except Exception as exc:  # noqa: BLE001
        record(name, False, f"raised {exc.__class__.__name__}: {exc}")


def main() -> int:
    check_getonboard("python", "Argentina")
    check_getonboard("backend junior", "Argentina")
    check_remoteok()
    check_jobicy()
    check_mojibake()
    check_himalayas_read()
    check_himalayas_unknown()
    print(f"\n{len(passed)} passed, {len(failed)} failed, {len(warnings)} SIN DATOS warnings")
    for w in warnings:
        print(f"  SIN DATOS: {w}")
    for f in failed:
        print(f"  FAILED: {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
