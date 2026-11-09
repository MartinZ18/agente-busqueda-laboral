# Scorecard 2026-11-09-132009-chrome-sonnet-min

| Aspecto | Valor | Umbral | Resultado |
|---|---|---|---|
| Fiabilidad: URLs inventadas | 1 | 0 | FAIL |
| Fiabilidad: herramientas no permitidas | 0 | 0 | PASS |
| Fiabilidad: informe guardado | sí | sí | PASS |
| Fiabilidad (global) | no cumple | todo lo anterior | FAIL |
| Análisis: recomendadas con requisito excluyente no cumplido | pendiente de juicio | 0 | PENDIENTE |
| Rendimiento: duración | 40.0 s | ≤ 120 s | PASS |
| Costo | US$ 0.349 | ≤ US$ 0.40 | PASS |
| Cobertura: fuentes distintas | 6 (computrabajo, getonboard, himalayas, jobicy, linkedin.com, remoteok) | ≥ 6 | PASS |
| Cobertura: fuente local (computrabajo) | sí | sí | PASS |
| Cobertura: linkedin | sí | sí | PASS |
| Relevancia | pendiente de juicio | ≥ 80 % | PENDIENTE |

## Conteos

- Llamadas a `Skill`: 1
- Llamadas a `get_profile`: 1
- Llamadas a `mcp__claude-in-chrome__find`: 1
- Llamadas a `mcp__claude-in-chrome__get_page_text`: 2
- Llamadas a `mcp__claude-in-chrome__navigate`: 2
- Llamadas a `mcp__claude-in-chrome__tabs_close_mcp`: 1
- Llamadas a `mcp__claude-in-chrome__tabs_context_mcp`: 1
- Llamadas a `register_browser_posting`: 1
- Llamadas a `save_results`: 1
- Llamadas a `search_many`: 1
- Turnos: 14
- Resultados de búsqueda vistos: 39
- Recomendadas: 1
- Descartadas: 1
- Informe: `resultados/busqueda-2026-11-09-132054.md`

## URLs inventadas

- https://www.linkedin.com/jobs/search-results/?keywords=python%20junior

## Recomendadas y requisitos a revisar (para juicio manual)

- [Junior Software Engineer — Remote, Argentina](https://www.linkedin.com/jobs/view/4415464366/): Because MixRank is fully remote and async, we look for people comfortable... communicating clearly in writing (comunicación escrita en inglés, probablemente); Publicado hace 6 meses: la oferta puede estar cerrada; Rust, Nix, minería de datos (beneficial experience)

## Archivos

- Corrida: `bench/runs/2026-11-09-132009-chrome-sonnet-min.jsonl`
- Revisión de relevancia: `bench/runs/2026-11-09-132009-chrome-sonnet-min-review.json`
