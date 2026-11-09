"""Benchmark for the job search agent.

Real run:      python bench/run_bench.py [--extra-tools a,b]
Shipped setup: python bench/run_bench.py --launcher [--sin-chrome] [--pedido "Sí, podés usar mis sesiones abiertas en Chrome"]
Analyze only:  python bench/run_bench.py --from-jsonl bench/runs/<run>.jsonl [--review <review.json>]

Runs `/buscar-empleo` with Claude Code headless, parses the stream-json and
writes bench/scorecard-<run>.md (see PLAN.md, "Cómo se mide el 9").
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import buscar_empleo  # noqa: E402  (the launcher shipped to users; --launcher measures it)

BENCH_DIR = ROOT / "bench"
RUNS_DIR = BENCH_DIR / "runs"

MCP_PREFIX = "mcp__busqueda-laboral__"
# Later stages append tools here (or pass --extra-tools).
ALLOWED_TOOLS = [
    MCP_PREFIX + "get_profile",
    MCP_PREFIX + "search_jobs",
    MCP_PREFIX + "search_many",
    MCP_PREFIX + "read_posting",
    MCP_PREFIX + "read_postings",
    MCP_PREFIX + "save_results",
    "Skill",
]
ALWAYS_OK_TOOLS = ["ToolSearch"]
SEARCH_TOOLS = {"search_jobs", "search_many"}

TIMEOUT_S = 900
MAX_DURATION_S = 120
MAX_COST_USD = 0.40
MIN_SOURCES = 6
MIN_RELEVANCE_PCT = 80


# --------------------------------------------------------------------------- run


def run_claude(extra_tools: list[str], out_path: Path, clean: bool = False, model: str = "",
               launcher: bool = False, request: str = "", chrome: bool = True) -> None:
    claude = shutil.which("claude")
    if claude is None:
        sys.exit("No se encontró el ejecutable `claude` en el PATH.")
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    if launcher:
        # Exactly what buscar_empleo.py runs for users, in print mode.
        cmd = buscar_empleo.build_command(
            claude, request, chrome=chrome,
            passthrough=["-p", "--output-format", "stream-json", "--verbose"],
        )
        env["ENABLE_TOOL_SEARCH"] = "false"
    else:
        allowed = ",".join(ALLOWED_TOOLS + extra_tools)
        cmd = [
            claude, "-p", f"/buscar-empleo {request}".strip(),
            "--mcp-config", ".mcp.json", "--strict-mcp-config",
            "--allowedTools", allowed,
            "--output-format", "stream-json", "--verbose",
        ]
        if clean:
            # Load only this project's settings, like a fresh install without the developer's
            # user-level plugins and settings.
            cmd += ["--setting-sources", "project,local"]
        if model:
            cmd += ["--model", model]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=TIMEOUT_S,
        )
        stdout = proc.stdout
        if proc.returncode != 0:
            print(f"claude terminó con código {proc.returncode}: {proc.stderr.decode('utf-8', 'replace')[:500]}")
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or b""
        print(f"claude superó el límite de {TIMEOUT_S} s; se analiza lo capturado.")
    out_path.write_bytes(stdout)


# ---------------------------------------------------------------------- analysis


def _result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def _short(name: str) -> str:
    return name[len(MCP_PREFIX):] if name.startswith(MCP_PREFIX) else name


def _domain(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def parse_stream(path: Path) -> dict:
    calls: list[dict] = []  # {id, name, input, result}
    by_id: dict[str, dict] = {}
    result_event = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        kind = ev.get("type")
        content = (ev.get("message") or {}).get("content")
        if kind == "assistant" and isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "tool_use":
                    call = {"id": item.get("id"), "name": item.get("name", ""),
                            "input": item.get("input") or {}, "result": ""}
                    calls.append(call)
                    by_id[call["id"]] = call
        elif kind == "user" and isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "tool_result":
                    call = by_id.get(item.get("tool_use_id"))
                    if call is not None:
                        call["result"] = _result_text(item.get("content"))
        elif kind == "result":
            result_event = ev
    return {"calls": calls, "result": result_event}


def collect_searches(calls: list[dict]) -> tuple[list[dict], set[str]]:
    """Items returned by searches plus every URL the run legitimately saw."""
    items: list[dict] = []
    known: set[str] = set()
    for call in calls:
        name = _short(call["name"])
        if name in SEARCH_TOOLS:
            try:
                data = json.loads(call["result"])
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(data, dict):  # search_many: {"resultados": [...], "errores": [...], ...}
                data = data.get("resultados")
            if not isinstance(data, list):
                continue
            args = call["input"]
            for job in data:
                if not isinstance(job, dict):
                    continue
                items.append({
                    "source": job.get("source") or args.get("source", ""),
                    "query": args.get("query", ""),
                    "title": job.get("title", ""),
                    "company": job.get("company", ""),
                    "location": job.get("location", ""),
                    "remote": job.get("remote", ""),
                    "url": job.get("url", ""),
                })
                if job.get("url"):
                    known.add(job["url"])
        elif name in ("read_posting", "register_browser_posting"):
            url = call["input"].get("url")
            if url:
                known.add(url)
        elif name == "read_postings":
            urls = call["input"].get("urls")
            if isinstance(urls, list):
                known.update(u for u in urls if isinstance(u, str) and u)
    return items, known


def collect_sources(calls: list[dict]) -> set[str]:
    sources: set[str] = set()
    for call in calls:
        name = _short(call["name"])
        args = call["input"]
        if name in SEARCH_TOOLS:
            src = args.get("source")
            if isinstance(src, str) and src:
                sources.add(src.lower())
            elif isinstance(args.get("sources"), list):
                sources.update(str(s).lower() for s in args["sources"])
            # search_many: each search in the list names its own source.
            if isinstance(args.get("searches"), list):
                sources.update(
                    str(item["source"]).lower()
                    for item in args["searches"]
                    if isinstance(item, dict) and isinstance(item.get("source"), str) and item["source"]
                )
        elif name == "register_browser_posting" and args.get("url"):
            sources.add(_domain(args["url"]))
    return sources


LINK_RE = r"\[(.*)\]\((\S+?)\)"


def parse_report(text: str) -> dict:
    recommended: list[dict] = []
    discarded: list[dict] = []
    current = None
    for line in text.splitlines():
        m = re.match(r"^### " + LINK_RE, line)
        if m:
            current = {"title": m.group(1), "url": m.group(2), "missing": ""}
            recommended.append(current)
            continue
        if line.startswith("## "):
            current = None
            continue
        m = re.match(r"^- " + LINK_RE, line)
        if m:
            discarded.append({"title": m.group(1), "url": m.group(2)})
            current = None
            continue
        # "No cumplís:" is the format of reports written before the fail/flag gates.
        if current is not None and line.startswith(("A revisar:", "No cumplís:")):
            current["missing"] = line.split(":", 1)[1].strip()
    return {"recommended": recommended, "discarded": discarded}


def find_report(calls: list[dict]) -> Path | None:
    for call in calls:
        if _short(call["name"]) == "save_results":
            m = re.search(r"Informe guardado en (.+?\.md)", call["result"])
            if m:
                path = Path(m.group(1))
                return path if path.is_absolute() else ROOT / path
    return None


def load_profile_roles() -> list[str]:
    try:
        data = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
        roles = data.get("target_roles", [])
        return [str(r) for r in roles] if isinstance(roles, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def relevance_from_review(path: Path) -> tuple[int, int]:
    data = json.loads(path.read_text(encoding="utf-8"))
    verdicts = [i.get("relevant") for i in data.get("items", [])]
    judged = [v for v in verdicts if isinstance(v, bool)]
    return sum(judged), len(judged)


def _load_review(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def analyze(jsonl: Path, review_in: Path | None, extra_tools: list[str]) -> Path:
    run = jsonl.stem
    parsed = parse_stream(jsonl)
    calls, res = parsed["calls"], parsed["result"]

    allowed_full = set(ALLOWED_TOOLS + extra_tools + ALWAYS_OK_TOOLS)
    counts: dict[str, int] = {}
    for call in calls:
        counts[_short(call["name"])] = counts.get(_short(call["name"]), 0) + 1
    forbidden = sorted({c["name"] for c in calls if c["name"] not in allowed_full})

    items, known = collect_searches(calls)
    sources = collect_sources(calls)

    report_path = find_report(calls)
    report_text = None
    if report_path is not None and report_path.is_file():
        report_text = report_path.read_text(encoding="utf-8", errors="replace")
    report = parse_report(report_text) if report_text is not None else {"recommended": [], "discarded": []}
    report_saved = report_text is not None

    report_urls = [r["url"] for r in report["recommended"] + report["discarded"]]
    invented = [u for u in report_urls if u not in known]

    review_out = RUNS_DIR / f"{run}-review.json"
    prior_review = _load_review(review_in or review_out)
    # Hard requirements are judged by hand (hard_requirement_unmet: true/false per recommended item).
    unmet_judged = {i["url"]: i.get("hard_requirement_unmet") for i in prior_review.get("recommended", []) if i.get("url")}
    verdicts_unmet = [unmet_judged.get(r["url"]) for r in report["recommended"]]
    judged_unmet = [v for v in verdicts_unmet if isinstance(v, bool)]
    blocking = sum(judged_unmet)

    duration_s = res.get("duration_ms", 0) / 1000 if res and "duration_ms" in res else None
    cost = res.get("total_cost_usd") if res else None
    turns = res.get("num_turns") if res else None

    rows: list[tuple[str, str, str, bool | None]] = []

    def row(aspect: str, value: str, threshold: str, ok: bool | None) -> None:
        rows.append((aspect, value, threshold, ok))

    row("Fiabilidad: URLs inventadas", str(len(invented)), "0", len(invented) == 0)
    row("Fiabilidad: herramientas no permitidas", f"{len(forbidden)}" + (f" ({', '.join(forbidden)})" if forbidden else ""), "0", not forbidden)
    row("Fiabilidad: informe guardado", "sí" if report_saved else "no", "sí", report_saved)
    reliab_ok = not invented and not forbidden and report_saved
    row("Fiabilidad (global)", "cumple" if reliab_ok else "no cumple", "todo lo anterior", reliab_ok)
    if not report_saved:
        row("Análisis: recomendadas con requisito excluyente no cumplido", "sin informe", "0", False)
    elif len(judged_unmet) < len(report["recommended"]):
        row("Análisis: recomendadas con requisito excluyente no cumplido", "pendiente de juicio", "0", None)
    else:
        row("Análisis: recomendadas con requisito excluyente no cumplido", str(blocking), "0", blocking == 0)
    if duration_s is None:
        row("Rendimiento: duración", "sin evento result", f"≤ {MAX_DURATION_S} s", False)
    else:
        row("Rendimiento: duración", f"{duration_s:.1f} s", f"≤ {MAX_DURATION_S} s", duration_s <= MAX_DURATION_S)
    if cost is None:
        row("Costo", "sin evento result", f"≤ US$ {MAX_COST_USD:.2f}", False)
    else:
        row("Costo", f"US$ {cost:.3f}", f"≤ US$ {MAX_COST_USD:.2f}", cost <= MAX_COST_USD)
    row("Cobertura: fuentes distintas", f"{len(sources)} ({', '.join(sorted(sources)) or '-'})", f"≥ {MIN_SOURCES}", len(sources) >= MIN_SOURCES)
    has_local = any("computrabajo" in s for s in sources)
    has_linkedin = any("linkedin" in s for s in sources)
    row("Cobertura: fuente local (computrabajo)", "sí" if has_local else "no", "sí", has_local)
    row("Cobertura: linkedin", "sí" if has_linkedin else "no", "sí", has_linkedin)

    # Reuse this run's review file when it already exists, so re-analysis keeps the judged relevance.
    if review_in is None and review_out.exists():
        review_in = review_out
    review_src = review_in or review_out
    if review_in is not None:
        rel, judged = relevance_from_review(review_in)
        if judged:
            pct = 100 * rel / judged
            row("Relevancia", f"{pct:.0f} % ({rel}/{judged} juzgados)", f"≥ {MIN_RELEVANCE_PCT} %", pct >= MIN_RELEVANCE_PCT)
        else:
            row("Relevancia", "pendiente de juicio", f"≥ {MIN_RELEVANCE_PCT} %", None)
    else:
        row("Relevancia", "pendiente de juicio", f"≥ {MIN_RELEVANCE_PCT} %", None)
        # Re-running must not erase verdicts already given by hand: merge them by URL.
        old_relevant = {i.get("url"): i.get("relevant") for i in prior_review.get("items", [])}
        review_data = {
            "profile_roles": load_profile_roles(),
            "items": [dict(i, relevant=old_relevant.get(i["url"])) for i in items],
            "recommended": [
                {"title": r["title"], "url": r["url"], "missing": r["missing"],
                 "hard_requirement_unmet": unmet_judged.get(r["url"])}
                for r in report["recommended"]
            ],
        }
        review_out.write_text(json.dumps(review_data, ensure_ascii=False, indent=2), encoding="utf-8")

    def verdict(ok: bool | None) -> str:
        return "PENDIENTE" if ok is None else ("PASS" if ok else "FAIL")

    lines = [f"# Scorecard {run}", "", "| Aspecto | Valor | Umbral | Resultado |", "|---|---|---|---|"]
    lines += [f"| {a} | {v} | {t} | {verdict(ok)} |" for a, v, t, ok in rows]
    lines += ["", "## Conteos", ""]
    lines += [f"- Llamadas a `{n}`: {c}" for n, c in sorted(counts.items())] or ["- Sin llamadas a herramientas"]
    lines += [
        f"- Turnos: {turns if turns is not None else 'sin evento result'}",
        f"- Resultados de búsqueda vistos: {len(items)}",
        f"- Recomendadas: {len(report['recommended'])}",
        f"- Descartadas: {len(report['discarded'])}",
    ]

    def rel(path: Path | str) -> str:
        # Scorecards are committed: never write the developer's absolute paths into them.
        try:
            return Path(path).resolve().relative_to(ROOT).as_posix()
        except ValueError:
            return Path(path).name

    if not report_saved:
        lines.append(f"- Informe: no se encontró ({rel(report_path) if report_path else 'save_results no devolvió ruta'})")
    else:
        lines.append(f"- Informe: `{rel(report_path)}`")
    if invented:
        lines += ["", "## URLs inventadas", ""] + [f"- {u}" for u in invented]
    lines += ["", "## Recomendadas y requisitos a revisar (para juicio manual)", ""]
    lines += [f"- [{r['title']}]({r['url']}): {r['missing'] or '(sin requisitos a revisar)'}" for r in report["recommended"]] or ["- Ninguna"]
    lines += ["", "## Archivos", "", f"- Corrida: `{rel(jsonl)}`", f"- Revisión de relevancia: `{rel(review_src)}`", ""]

    scorecard = BENCH_DIR / f"scorecard-{run}.md"
    scorecard.write_text("\n".join(lines), encoding="utf-8")

    print(f"Scorecard: {scorecard}")
    for a, v, t, ok in rows:
        print(f"  {a}: {v} (umbral {t}) -> {verdict(ok)}")
    print("  Llamadas: " + (", ".join(f"{n}={c}" for n, c in sorted(counts.items())) or "ninguna"))
    print(f"  Turnos: {turns}; recomendadas: {len(report['recommended'])}; descartadas: {len(report['discarded'])}; resultados de búsqueda: {len(items)}")
    print(f"  Revisión: {review_src}")
    return scorecard


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-jsonl", type=Path, help="Analizar una corrida existente sin llamar a claude.")
    ap.add_argument("--review", type=Path, help="review.json con veredictos de relevancia (con --from-jsonl).")
    ap.add_argument("--extra-tools", default="", help="Herramientas extra permitidas, separadas por coma.")
    ap.add_argument("--clean", action="store_true", help="Cargar solo la configuración del proyecto (como una instalación nueva).")
    ap.add_argument("--model", default="", help="Modelo para la corrida (por defecto, el de Claude Code).")
    ap.add_argument("--launcher", action="store_true",
                    help="Correr con la configuración de buscar_empleo.py (lo que se entrega a los usuarios).")
    ap.add_argument("--sin-chrome", action="store_true", help="Con --launcher: sin Chrome.")
    ap.add_argument("--pedido", default="", help="Texto que va después de /buscar-empleo (por ejemplo, el consentimiento de Chrome).")
    args = ap.parse_args()
    if args.launcher and (args.clean or args.model):
        ap.error("--launcher ya fija el modelo y la configuración; no se combina con --clean ni --model")
    if args.sin_chrome and not args.launcher:
        ap.error("--sin-chrome requiere --launcher")
    extra = [t.strip() for t in args.extra_tools.split(",") if t.strip()]
    # Extra tools given without the MCP prefix are the ones this server exposes.
    extra = [t if t.startswith(("mcp__", "Skill")) or t[0].isupper() else MCP_PREFIX + t for t in extra]
    if args.launcher:
        extra += buscar_empleo.allowed_tools(chrome=not args.sin_chrome)

    if args.from_jsonl:
        analyze(args.from_jsonl.resolve(), args.review, extra)
        return
    if args.review:
        ap.error("--review requiere --from-jsonl")
    jsonl = RUNS_DIR / f"{dt.datetime.now():%Y-%m-%d-%H%M%S}.jsonl"
    run_claude(extra, jsonl, clean=args.clean, model=args.model, launcher=args.launcher,
               request=args.pedido, chrome=not args.sin_chrome)
    analyze(jsonl, None, extra)


if __name__ == "__main__":
    main()
