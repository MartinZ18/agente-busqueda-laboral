# Scorecard 2026-11-09-131853-chrome-sonnet-trim

| Aspecto | Valor | Umbral | Resultado |
|---|---|---|---|
| Fiabilidad: URLs inventadas | 0 | 0 | PASS |
| Fiabilidad: herramientas no permitidas | 0 | 0 | PASS |
| Fiabilidad: informe guardado | sí | sí | PASS |
| Fiabilidad (global) | cumple | todo lo anterior | PASS |
| Análisis: recomendadas con requisito excluyente no cumplido | pendiente de juicio | 0 | PENDIENTE |
| Rendimiento: duración | 47.6 s | ≤ 120 s | PASS |
| Costo | US$ 0.538 | ≤ US$ 0.40 | FAIL |
| Cobertura: fuentes distintas | 6 (computrabajo, getonboard, himalayas, jobicy, linkedin.com, remoteok) | ≥ 6 | PASS |
| Cobertura: fuente local (computrabajo) | sí | sí | PASS |
| Cobertura: linkedin | sí | sí | PASS |
| Relevancia | pendiente de juicio | ≥ 80 % | PENDIENTE |

## Conteos

- Llamadas a `Skill`: 1
- Llamadas a `get_profile`: 1
- Llamadas a `mcp__claude-in-chrome__find`: 2
- Llamadas a `mcp__claude-in-chrome__get_page_text`: 2
- Llamadas a `mcp__claude-in-chrome__navigate`: 2
- Llamadas a `mcp__claude-in-chrome__read_page`: 1
- Llamadas a `mcp__claude-in-chrome__tabs_close_mcp`: 1
- Llamadas a `mcp__claude-in-chrome__tabs_context_mcp`: 1
- Llamadas a `read_postings`: 1
- Llamadas a `register_browser_posting`: 1
- Llamadas a `save_results`: 1
- Llamadas a `search_many`: 1
- Turnos: 17
- Resultados de búsqueda vistos: 39
- Recomendadas: 1
- Descartadas: 2
- Informe: `resultados/busqueda-2026-11-09-131944.md`

## Recomendadas y requisitos a revisar (para juicio manual)

- [Junior Software Engineer — Remote, Argentina](https://www.linkedin.com/jobs/view/4415464366/): Fully remote and async: comfortable ... communicating clearly in writing (el aviso y el equipo son en inglés; no indica nivel); Beneficial experience: Rust, TypeScript, Nix, data mining; Aviso publicado hace 6 meses: puede estar ya cubierto

## Archivos

- Corrida: `bench/runs/2026-11-09-131853-chrome-sonnet-trim.jsonl`
- Revisión de relevancia: `bench/runs/2026-11-09-131853-chrome-sonnet-trim-review.json`
