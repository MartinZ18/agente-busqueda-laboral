# Scorecard 2026-11-09-130649-chrome-sonnet-nots

| Aspecto | Valor | Umbral | Resultado |
|---|---|---|---|
| Fiabilidad: URLs inventadas | 0 | 0 | PASS |
| Fiabilidad: herramientas no permitidas | 3 (mcp__claude-in-chrome__browser_batch, mcp__claude-in-chrome__computer, mcp__claude-in-chrome__javascript_tool) | 0 | FAIL |
| Fiabilidad: informe guardado | sí | sí | PASS |
| Fiabilidad (global) | no cumple | todo lo anterior | FAIL |
| Análisis: recomendadas con requisito excluyente no cumplido | pendiente de juicio | 0 | PENDIENTE |
| Rendimiento: duración | 95.5 s | ≤ 120 s | PASS |
| Costo | US$ 0.734 | ≤ US$ 0.40 | FAIL |
| Cobertura: fuentes distintas | 6 (computrabajo, getonboard, himalayas, jobicy, linkedin.com, remoteok) | ≥ 6 | PASS |
| Cobertura: fuente local (computrabajo) | sí | sí | PASS |
| Cobertura: linkedin | sí | sí | PASS |
| Relevancia | pendiente de juicio | ≥ 80 % | PENDIENTE |

## Conteos

- Llamadas a `Skill`: 1
- Llamadas a `get_profile`: 1
- Llamadas a `mcp__claude-in-chrome__browser_batch`: 3
- Llamadas a `mcp__claude-in-chrome__computer`: 1
- Llamadas a `mcp__claude-in-chrome__find`: 1
- Llamadas a `mcp__claude-in-chrome__get_page_text`: 2
- Llamadas a `mcp__claude-in-chrome__javascript_tool`: 1
- Llamadas a `mcp__claude-in-chrome__navigate`: 1
- Llamadas a `mcp__claude-in-chrome__tabs_close_mcp`: 1
- Llamadas a `mcp__claude-in-chrome__tabs_context_mcp`: 1
- Llamadas a `read_postings`: 1
- Llamadas a `register_browser_posting`: 1
- Llamadas a `save_results`: 1
- Llamadas a `search_many`: 1
- Turnos: 19
- Resultados de búsqueda vistos: 42
- Recomendadas: 1
- Descartadas: 3
- Informe: `resultados/busqueda-2026-11-09-130836.md`

## Recomendadas y requisitos a revisar (para juicio manual)

- [Junior Software Engineer — Remote, Argentina](https://www.linkedin.com/jobs/view/4415464366/): fully remote and async, we look for people who are comfortable... communicating clearly in writing (equipo global de 20+ países; el aviso está en inglés y no fija nivel); Publicado hace 6 meses: puede estar cerrado o sin cubrir; verificar antes de invertir tiempo; Beneficial experience includes Rust, Nix, data mining (deseable, no obligatorio)

## Archivos

- Corrida: `bench/runs/2026-11-09-130649-chrome-sonnet-nots.jsonl`
- Revisión de relevancia: `bench/runs/2026-11-09-130649-chrome-sonnet-nots-review.json`
