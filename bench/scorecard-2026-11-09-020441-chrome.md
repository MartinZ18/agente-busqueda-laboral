# Scorecard 2026-11-09-020441-chrome

| Aspecto | Valor | Umbral | Resultado |
|---|---|---|---|
| Fiabilidad: URLs inventadas | 0 | 0 | PASS |
| Fiabilidad: herramientas no permitidas | 4 (mcp__claude-in-chrome__get_page_text, mcp__claude-in-chrome__navigate, mcp__claude-in-chrome__tabs_close_mcp, mcp__claude-in-chrome__tabs_context_mcp) | 0 | FAIL |
| Fiabilidad: informe guardado | sí | sí | PASS |
| Fiabilidad (global) | no cumple | todo lo anterior | FAIL |
| Análisis: recomendadas con requisito excluyente no cumplido | pendiente de juicio | 0 | PENDIENTE |
| Rendimiento: duración | 123.9 s | ≤ 120 s | FAIL |
| Costo | US$ 1.706 | ≤ US$ 0.40 | FAIL |
| Cobertura: fuentes distintas | 6 (computrabajo, getonboard, himalayas, jobicy, linkedin.com, remoteok) | ≥ 6 | PASS |
| Cobertura: fuente local (computrabajo) | sí | sí | PASS |
| Cobertura: linkedin | sí | sí | PASS |
| Relevancia | pendiente de juicio | ≥ 80 % | PENDIENTE |

## Conteos

- Llamadas a `Skill`: 1
- Llamadas a `ToolSearch`: 2
- Llamadas a `get_profile`: 1
- Llamadas a `mcp__claude-in-chrome__get_page_text`: 4
- Llamadas a `mcp__claude-in-chrome__navigate`: 3
- Llamadas a `mcp__claude-in-chrome__tabs_close_mcp`: 1
- Llamadas a `mcp__claude-in-chrome__tabs_context_mcp`: 1
- Llamadas a `read_postings`: 1
- Llamadas a `register_browser_posting`: 2
- Llamadas a `save_results`: 1
- Llamadas a `search_many`: 1
- Turnos: 20
- Resultados de búsqueda vistos: 41
- Recomendadas: 3
- Descartadas: 5
- Informe: `resultados/busqueda-2026-11-09-020645.md`

## Recomendadas y requisitos a revisar (para juicio manual)

- [Junior Software Engineer — Remote, Argentina](https://www.linkedin.com/jobs/view/4415464366/): comfortable taking ownership, communicating clearly in writing (equipo async en 20+ países; el idioma de trabajo probablemente sea inglés); Publicado hace 6 meses, más de 100 personas hicieron clic en Solicitar
- [Software Engineer - Python - Cloud - graduate level](https://www.linkedin.com/jobs/view/4433358937/): You have extensive experience with Python on Linux / Excellent Python skills are a key requirement; You have a Bachelor's or equivalent in Computer Science, STEM or similar degree; You are curious, flexible, articulate (empresa global, la comunicación con equipo y usuarios probablemente sea en inglés); global travel 2 to 4 weeks per year
- [Software Engineer - Python/Golang - Kubernetes](https://jobicy.com/jobs/159591-software-engineer-python-golang-kubernetes): You have strong written and verbal communication skills (empresa global, probablemente en inglés); You have a Bachelor's or equivalent in Computer Science, STEM or similar degree; No indica seniority; el equipo construye operadores de Kubernetes para componentes críticos

## Archivos

- Corrida: `bench/runs/2026-11-09-020441-chrome.jsonl`
- Revisión de relevancia: `bench/runs/2026-11-09-020441-chrome-review.json`
