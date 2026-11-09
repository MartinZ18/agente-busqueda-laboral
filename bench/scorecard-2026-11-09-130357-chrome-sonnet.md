# Scorecard 2026-11-09-130357-chrome-sonnet

| Aspecto | Valor | Umbral | Resultado |
|---|---|---|---|
| Fiabilidad: URLs inventadas | 0 | 0 | PASS |
| Fiabilidad: herramientas no permitidas | 0 | 0 | PASS |
| Fiabilidad: informe guardado | sí | sí | PASS |
| Fiabilidad (global) | cumple | todo lo anterior | PASS |
| Análisis: recomendadas con requisito excluyente no cumplido | pendiente de juicio | 0 | PENDIENTE |
| Rendimiento: duración | 96.5 s | ≤ 120 s | PASS |
| Costo | US$ 0.739 | ≤ US$ 0.40 | FAIL |
| Cobertura: fuentes distintas | 6 (computrabajo, getonboard, himalayas, jobicy, linkedin.com, remoteok) | ≥ 6 | PASS |
| Cobertura: fuente local (computrabajo) | sí | sí | PASS |
| Cobertura: linkedin | sí | sí | PASS |
| Relevancia | pendiente de juicio | ≥ 80 % | PENDIENTE |

## Conteos

- Llamadas a `Skill`: 1
- Llamadas a `ToolSearch`: 1
- Llamadas a `get_profile`: 1
- Llamadas a `mcp__claude-in-chrome__get_page_text`: 2
- Llamadas a `mcp__claude-in-chrome__navigate`: 2
- Llamadas a `mcp__claude-in-chrome__read_page`: 1
- Llamadas a `mcp__claude-in-chrome__tabs_close_mcp`: 1
- Llamadas a `mcp__claude-in-chrome__tabs_context_mcp`: 1
- Llamadas a `read_postings`: 1
- Llamadas a `register_browser_posting`: 1
- Llamadas a `save_results`: 1
- Llamadas a `search_many`: 1
- Turnos: 16
- Resultados de búsqueda vistos: 40
- Recomendadas: 1
- Descartadas: 15
- Informe: `resultados/busqueda-2026-11-09-130533.md`

## Recomendadas y requisitos a revisar (para juicio manual)

- [Junior Software Engineer — Remote, Argentina](https://www.linkedin.com/jobs/view/4415464366/): Because MixRank is fully remote and async, we look for people comfortable ... communicating clearly in writing; Effectively all of our codebase is written in Python, Rust, SQL, JavaScript/TypeScript, and Nix (el aviso no fija nivel de inglés, pero el trabajo es asíncrono y por escrito con un equipo en 20+ países; tu inglés es A2); Publicado hace 6 meses en LinkedIn: puede estar ya cubierto o cerrado

## Archivos

- Corrida: `bench/runs/2026-11-09-130357-chrome-sonnet.jsonl`
- Revisión de relevancia: `bench/runs/2026-11-09-130357-chrome-sonnet-review.json`
