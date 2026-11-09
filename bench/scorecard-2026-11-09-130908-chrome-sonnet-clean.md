# Scorecard 2026-11-09-130908-chrome-sonnet-clean

| Aspecto | Valor | Umbral | Resultado |
|---|---|---|---|
| Fiabilidad: URLs inventadas | 0 | 0 | PASS |
| Fiabilidad: herramientas no permitidas | 0 | 0 | PASS |
| Fiabilidad: informe guardado | sí | sí | PASS |
| Fiabilidad (global) | cumple | todo lo anterior | PASS |
| Análisis: recomendadas con requisito excluyente no cumplido | pendiente de juicio | 0 | PENDIENTE |
| Rendimiento: duración | 58.8 s | ≤ 120 s | PASS |
| Costo | US$ 0.595 | ≤ US$ 0.40 | FAIL |
| Cobertura: fuentes distintas | 6 (computrabajo, getonboard, himalayas, jobicy, linkedin.com, remoteok) | ≥ 6 | PASS |
| Cobertura: fuente local (computrabajo) | sí | sí | PASS |
| Cobertura: linkedin | sí | sí | PASS |
| Relevancia | pendiente de juicio | ≥ 80 % | PENDIENTE |

## Conteos

- Llamadas a `Skill`: 2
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
- Turnos: 18
- Resultados de búsqueda vistos: 47
- Recomendadas: 4
- Descartadas: 5
- Informe: `resultados/busqueda-2026-11-09-131014.md`

## Recomendadas y requisitos a revisar (para juicio manual)

- [Junior Software Engineer — Remote, Argentina](https://www.linkedin.com/jobs/view/4415464366/): Because MixRank is fully remote and async, we look for people comfortable ... communicating clearly in writing (el aviso no dice nivel de inglés, pero el trabajo asíncrono con un equipo de 20+ países probablemente sea en inglés; tu A2 es una brecha posible); Aviso publicado hace 6 meses según LinkedIn: puede estar cerrado o sin respuesta
- [Web Developer JR](https://himalayas.app/companies/refindable/jobs/web-developer-jr): Experience with Wordpress or Shopify (no figuran en tu CV); El puesto es de desarrollo web en Shopify/WordPress, no de backend en Python
- [Junior / Semi Senior Developers - Fully Automated Process](https://himalayas.app/companies/devsu/jobs/junior-semi-senior-developers-fully-automated-process-8262431768): Excellent communication skills / Good English skills (Highly Desired); Programming skills at a medium level (any programming language); No es una vacante concreta: es una base de talento para futuras oportunidades
- [Junior Software Developer - Observability](https://himalayas.app/companies/canonical/jobs/junior-software-developer-observability-9517049738): You have a Bachelor's or equivalent in Computer Science, STEM or similar degree (cursás la tecnicatura, no la terminaste); You are a skilled Python developer, preferably with a track record in open source; You have a working knowledge of Go; Collaborate proactively with a globally distributed team / viajes de 2 a 4 semanas (el aviso no dice nivel de inglés; con tu A2 es una brecha posible)

## Archivos

- Corrida: `bench/runs/2026-11-09-130908-chrome-sonnet-clean.jsonl`
- Revisión de relevancia: `bench/runs/2026-11-09-130908-chrome-sonnet-clean-review.json`
