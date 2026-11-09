# Scorecard 2026-11-08-baseline

| Aspecto | Valor | Umbral | Resultado |
|---|---|---|---|
| Fiabilidad: URLs inventadas | 0 | 0 | PASS |
| Fiabilidad: herramientas no permitidas | 0 | 0 | PASS |
| Fiabilidad: informe guardado | sí | sí | PASS |
| Fiabilidad (global) | cumple | todo lo anterior | PASS |
| Análisis: recomendadas con requisito excluyente no cumplido | pendiente de juicio | 0 | PENDIENTE |
| Rendimiento: duración | 84.9 s | ≤ 120 s | PASS |
| Costo | US$ 0.989 | ≤ US$ 0.40 | FAIL |
| Cobertura: fuentes distintas | 4 (getonboard, himalayas, jobicy, remoteok) | ≥ 6 | FAIL |
| Cobertura: fuente local (computrabajo) | no | sí | FAIL |
| Cobertura: linkedin | no | sí | FAIL |
| Relevancia | 31 % (15/49 juzgados) | ≥ 80 % | FAIL |

## Conteos

- Llamadas a `Skill`: 1
- Llamadas a `ToolSearch`: 1
- Llamadas a `get_profile`: 1
- Llamadas a `read_posting`: 7
- Llamadas a `save_results`: 1
- Llamadas a `search_jobs`: 8
- Turnos: 21
- Resultados de búsqueda vistos: 49
- Recomendadas: 4
- Descartadas: 12
- Informe: `resultados\busqueda-2026-11-08-213354.md`

## Recomendadas y requisitos a revisar (para juicio manual)

- [AI Full-Stack Developer, New Grad](https://himalayas.app/companies/concurrences/jobs/ai-full-stack-developer-new-grad): Inglés requerido (el candidato tiene A2); Weaviate, frameworks agénticos (CrewAI/LangGraph/LlamaIndex), Terraform/Pulumi y GCP son pluses que no figuran en el CV; Piden ownership end-to-end y Python de producción diario: es exigente para un primer puesto; Contrato como independiente con facturación mensual
- [Junior Ubuntu Software Engineer](https://himalayas.app/companies/canonical/jobs/junior-ubuntu-software-engineer): Inglés profesional escrito y oral (el candidato tiene A2); Piden un historial académico excepcional y título de grado en CS/STEM o una trayectoria alternativa convincente; Hay que viajar dos veces al año, hasta dos semanas cada vez; Rust, Go, Flutter y C/C++ no figuran en el CV; empaquetado Debian/Snap tampoco
- [Systems Engineer, New College Grad – 2026 (LATAM)](https://himalayas.app/companies/jobs-for-humanity/jobs/systems-engineer-new-college-grad-2026-latam-2794543233): Piden título de grado o máster (el candidato cursa una tecnicatura); Fecha de egreso entre mayo de 2025 y agosto de 2026: el cursado termina en 2026 pero falta la pasantía; Comunicación escrita y oral excelente (en inglés); Es un rol de infraestructura, no de backend puro; El horario varía según las necesidades del área global
- [Developer/Programmer (LATAM only)](https://himalayas.app/companies/my-va-support-inc/jobs/developer-programmer-latam-only): Inglés C1 obligatorio (el candidato tiene A2): es el bloqueante principal; Piden ser bilingüe español-inglés; Salario no especificado

## Archivos

- Corrida: `bench\runs\2026-11-08-baseline.jsonl`
- Revisión de relevancia: `bench\runs\2026-11-08-baseline-review.json`
