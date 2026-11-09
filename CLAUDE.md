# Job search agent

This repository is a job search agent with two front ends that share the same tools and profile:

- Web app (`app.py`, Streamlit): the user brings an API key; `agent/loop.py` runs the agent loop.
- Claude Code: the MCP server `busqueda-laboral` (`agent/mcp_server.py`) exposes the tools, and the skills in `.claude/skills/` hold the instructions. No API key needed.

When the user wants to search for jobs, use `/buscar-empleo`; to load their CV and preferences, `/configurar-perfil`; to check a single posting, `/analizar-oferta`. If the `busqueda-laboral` tools are missing, tell the user to run `python setup_claude_code.py` and restart Claude Code.

Never apply to jobs, send the CV, fill in forms or contact companies on the user's behalf.

## Development

- Agent rules live in `agent/prompts.py` (web app) and in the skills (Claude Code). Keep both in sync when changing a rule.
- Re-run `python -m evals.run_evals --provider <provider>` after changing prompts or models.
- Job sources must be public APIs or public listing pages allowed by the site's robots.txt, at low volume (one request per search, no pagination); do not scrape LinkedIn or sites that forbid it.
- LinkedIn, Bumeran and ZonaJobs are never fetched by the server. In Claude Code mode only, `/buscar-empleo` may read them in the user's own open Chrome (Claude in Chrome), after explicit consent, and hand the text to `register_browser_posting` (allowlist `BROWSER_DOMAINS` in `agent/tools.py`). The Streamlit app has no browser and does not support this.
- `buscar_empleo.py` is the recommended way for users to search: it starts Claude Code with Sonnet, only the tools the search needs, and tool search off (an on-demand tool load mid-session rewrites the whole prompt cache). If a skill starts needing another tool, add it to the lists in `buscar_empleo.py`. Chrome navigation is limited by the PreToolUse hook `hooks/allow_job_sites.py` (domains from `agent/browser_domains.py`, job paths only); run `python tests/e2e_navigation_guard.py` after touching either.
- Measure changes with `python bench/run_bench.py --launcher` (add `--pedido "Sí, podés usar mis sesiones abiertas en Chrome"` to include Chrome); it runs exactly what the launcher runs.
- `read_posting`/`read_postings` only read URLs a search returned or the browser registered (a URL the model composes could carry the profile out). `read_external_posting` reads any public link, is only for `/analizar-oferta` with a link the user pasted, and must never be pre-approved (the launcher denies it, the web app does not offer it). Run `tests/e2e_read_guard.py` after touching the read path.
