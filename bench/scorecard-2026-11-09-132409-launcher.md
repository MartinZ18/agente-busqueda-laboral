# Scorecard 2026-11-09-132409-launcher

| Aspecto | Valor | Umbral | Resultado |
|---|---|---|---|
| Fiabilidad: URLs inventadas | 0 | 0 | PASS |
| Fiabilidad: herramientas no permitidas | 0 | 0 | PASS |
| Fiabilidad: informe guardado | sí | sí | PASS |
| Fiabilidad (global) | cumple | todo lo anterior | PASS |
| Análisis: recomendadas con requisito excluyente no cumplido | pendiente de juicio | 0 | PENDIENTE |
| Rendimiento: duración | 59.3 s | ≤ 120 s | PASS |
| Costo | US$ 0.396 | ≤ US$ 0.40 | PASS |
| Cobertura: fuentes distintas | 6 (computrabajo, getonboard, himalayas, jobicy, linkedin.com, remoteok) | ≥ 6 | PASS |
| Cobertura: fuente local (computrabajo) | sí | sí | PASS |
| Cobertura: linkedin | sí | sí | PASS |
| Relevancia | pendiente de juicio | ≥ 80 % | PENDIENTE |

## Conteos

- Llamadas a `get_profile`: 1
- Llamadas a `mcp__claude-in-chrome__find`: 2
- Llamadas a `mcp__claude-in-chrome__get_page_text`: 2
- Llamadas a `mcp__claude-in-chrome__navigate`: 1
- Llamadas a `mcp__claude-in-chrome__read_page`: 2
- Llamadas a `mcp__claude-in-chrome__tabs_close_mcp`: 1
- Llamadas a `mcp__claude-in-chrome__tabs_context_mcp`: 1
- Llamadas a `read_postings`: 1
- Llamadas a `register_browser_posting`: 1
- Llamadas a `save_results`: 1
- Llamadas a `search_many`: 2
- Turnos: 16
- Resultados de búsqueda vistos: 75
- Recomendadas: 2
- Descartadas: 1
- Informe: `resultados/busqueda-2026-11-09-132514.md`

## Recomendadas y requisitos a revisar (para juicio manual)

- [Junior Software Engineer — Remote, Argentina](https://www.linkedin.com/jobs/view/4415464366/): Because MixRank is fully remote and async, we look for people comfortable ... communicating clearly in writing (el aviso está en inglés y el trabajo es async; no pide un nivel de inglés); Effectively all of our codebase is written in Python, Rust, SQL, JavaScript/TypeScript, and Nix (Rust y Nix son beneficiosos, no obligatorios); El aviso en LinkedIn figura como publicado hace 6 meses: puede estar ya cubierto o inactivo
- [Analista de sistemas Jr / QA Jr / Scrum Jr](https://himalayas.app/companies/webexport-sistemas-y-diseno-web/jobs/analista-de-sistemas-jr-qa-jr-scrum-jr): Estar graduado/a o estar próximo en la carreras: Ingeniero en Sistemas/Licenciado en Computación/Analista de Sistemas (tu título es Tecnicatura en Desarrollo de Software y te falta la pasantía); Dedicación Full Time; Conocimientos sobre: Testing; Metodologías de Desarrollo de Software agiles (Scrum) (el CV no menciona Scrum); El rol es de testing/análisis y no de backend, Python ni IA

## Archivos

- Corrida: `bench/runs/2026-11-09-132409-launcher.jsonl`
- Revisión de relevancia: `bench/runs/2026-11-09-132409-launcher-review.json`
