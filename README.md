# Agente de búsqueda laboral

Aplicación local que busca ofertas de trabajo actuales y las compara con tu CV. Te dice cuáles encajan, qué requisitos no cumplís y por qué descartó las demás.

- Corre en tu computadora. Tu CV se guarda solo en `profile.json`, en tu equipo.
- Usás tu propia API key (Groq tiene plan gratuito). Nadie más paga ni ve tus datos, salvo el proveedor del modelo que elijas.
- El agente **solo busca y lee**. No postula ni envía tu CV.

## Instalación

Requiere Python 3.10 o superior.

**Windows:** doble clic en `iniciar.bat`.

**Mac / Linux:**

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Se abre en el navegador. En la barra lateral elegí el proveedor y pegá tu API key:

| Proveedor | Dónde sacar la key | Costo |
|---|---|---|
| Groq | https://console.groq.com/keys | Plan gratuito |
| Claude (Anthropic) | https://console.anthropic.com/settings/keys | Pago por uso. Por defecto `claude-opus-5-5`; para gastar menos escribí `claude-haiku-5-5` en el campo Modelo |
| OpenAI | https://platform.openai.com/api-keys | Pago por uso |
| OpenRouter | https://openrouter.ai/keys | Pago por uso, muchos modelos |
| Ollama | No necesita key, corre local | Gratis (requiere buena PC) |

Opcional: copiá `.env.example` a `.env` y cargá la key ahí para no pegarla cada vez.

## Usar con Claude Code (sin API key)

Si tenés Claude Code, podés usar el agente con tu suscripción de Claude, sin crear ninguna API key. Claude Code hace de modelo y de loop; este repo le agrega las herramientas de búsqueda (un servidor MCP) y las instrucciones (skills).

```bash
python setup_claude_code.py     # Windows
python3 setup_claude_code.py    # macOS / Linux
claude                          # abrir Claude Code en esta carpeta
```

La primera vez, Claude Code pregunta si aprobás el servidor MCP `busqueda-laboral`: respondé que sí. Es un control de seguridad normal de Claude Code (ningún proyecto puede ejecutar un servidor sin tu permiso), no un error; se pregunta una sola vez por carpeta. Después:

| Comando | Qué hace |
|---|---|
| `/configurar-perfil` | Lee tu CV (PDF, TXT o MD) y te pregunta tus preferencias |
| `/buscar-empleo` | Busca, lee y filtra ofertas; guarda un informe en `resultados/` |
| `/analizar-oferta <texto o URL>` | Compara una oferta puntual con tu perfil |

**Búsqueda más barata y rápida (recomendado).** Para buscar, usá el lanzador en vez de `claude` + `/buscar-empleo`:

```bash
python buscar_empleo.py                 # Windows (o doble clic en buscar-empleo.bat)
python3 buscar_empleo.py                # macOS / Linux
python buscar_empleo.py --sin-chrome    # sin preguntar por Chrome
python buscar_empleo.py priorizá empresas de producto
```

Abre Claude Code con Sonnet y solo con las herramientas que usa la búsqueda: el servidor `busqueda-laboral` y las de lectura de Chrome. Sin terminal, sin archivos, sin web y sin las de Chrome que hacen clics o completan formularios. Además, todas se cargan desde el arranque. Por defecto, Claude Code carga las herramientas de Chrome a mitad de la sesión, y eso vuelve a escribir toda la caché del contexto. Medido con Chrome: de US$0,60 y 59 s a unos US$0,35-0,40 y 40-60 s. Como el lanzador aprueba de antemano las herramientas de lectura de Chrome, un hook (`hooks/allow_job_sites.py`) bloquea cualquier navegación fuera de las secciones de empleo de LinkedIn, Bumeran y ZonaJobs: si un aviso trae instrucciones escondidas, el agente no puede abrir tu mail ni otro sitio donde tengas sesión. No cambia tu configuración de Claude Code. `--dry-run` muestra el comando sin ejecutarlo, y lo que va después de `--` se le pasa directo a `claude`.

Cuando el agente use una herramienta por primera vez, Claude Code pide permiso: elegí la opción de no volver a preguntar, **salvo en `read_external_posting`**. Esa es la única que lee cualquier link (la usa `/analizar-oferta` con el link que pegaste), y que te pregunte cada vez es lo que impide que un aviso con instrucciones escondidas la use para mandar tus datos a otro sitio. Por eso no agregues `"mcp__busqueda-laboral__*"` a `permissions.allow`: si querés aprobar las demás desde el principio, listalas una por una. Las herramientas de búsqueda (`read_posting`, `read_postings`) solo leen URLs que salieron de una búsqueda.

Si tenés la variable de entorno `ANTHROPIC_API_KEY` definida, Claude Code la usa en lugar de tu suscripción. Borrala para usar el plan de Claude.

Los límites viven en el servidor, no en las instrucciones: no hay ninguna herramienta para postular, corta después de 20 búsquedas y lecturas por ronda, solo guarda el informe si cada URL, recomendada o descartada, salió de una búsqueda real, y rechaza una recomendada que tenga un requisito excluyente no cumplido (por ejemplo, inglés C1 con un perfil A2): esa oferta va a descartadas. Los requisitos dudosos sí se recomiendan, pero aparecen en el informe como "A revisar". Claude Code conserva sus otras herramientas (web, terminal), pero pide permiso antes de usarlas.

**LinkedIn, Bumeran y ZonaJobs (opcional, solo Claude Code).** El servidor nunca hace scraping de esas webs. Si respondés que sí cuando `/buscar-empleo` te lo pregunta, Claude lee unas pocas ofertas en tu propio Chrome, con tu sesión ya iniciada (extensión Claude in Chrome), y las registra con `register_browser_posting`. Nunca escribe contraseñas ni postula. Sin un sí explícito no toca el navegador. La app web (Streamlit) no admite esto.

El perfil (`profile.json`) es el mismo para la app web y para Claude Code.

## Uso de la app web

1. **Mi perfil**: subí tu CV (PDF o TXT), indicá desde dónde trabajás, roles objetivo y preferencias. Guardá.
2. **Analizar una oferta**: pegá un aviso copiado a mano y obtené un veredicto con requisitos cumplidos, faltantes y bloqueantes.
3. **Buscar ofertas**: el agente busca en las fuentes, lee los avisos prometedores y entrega recomendadas y descartadas con el motivo.

## Fuentes

Solo APIs públicas de bolsas de empleo y listados públicos que su robots.txt permite, con pocos pedidos por búsqueda (no se scrapea LinkedIn ni sitios que lo prohíben):

| Fuente | Cobertura |
|---|---|
| [Himalayas](https://himalayas.app) | Remoto global; filtra por país e informa desde qué países se acepta |
| [Get on Board](https://www.getonbrd.com) | Tecnología, Latinoamérica |
| [Jobicy](https://jobicy.com) | Remoto global; filtra por país |
| [Remote OK](https://remoteok.com) | Remoto global, en inglés |
| [Computrabajo](https://ar.computrabajo.com) | Ofertas locales de Argentina (presenciales, híbridas y remotas) en la provincia del candidato; un pedido por búsqueda al listado público |
| Computrabajo LATAM (`computrabajo_latam`) | Avisos 100 % remotos de México, Colombia, Chile, Perú, Ecuador y Uruguay, casi todos en español; un pedido por país y por búsqueda |

Cada resultado enlaza al aviso original en su fuente. Remotive se descartó: su API pública devuelve siempre los mismos avisos e ignora los filtros (verificado en noviembre de 2026).

## Cómo está construido

Cada archivo corresponde a un concepto de un agente:

| Paso | Archivo | Qué hace |
|---|---|---|
| 1. Una llamada | `agent/loop.py` → `match_posting` | CV + una oferta → veredicto en JSON validado |
| 2. Instrucciones y contexto | `agent/prompts.py` | Instrucciones fijas (cómo trabajar) separadas del perfil del usuario (qué saber) |
| 3. Tools | `agent/tools.py` | `search_jobs`, `search_many`, `read_posting` y `read_postings`, con su descripción y parámetros para el modelo. `resultados/historial.json` guarda lo ya visto y marca esas ofertas con `ya_vista` |
| 4. Loop | `agent/loop.py` → `run_agent` | El modelo pide una tool, el código la ejecuta y le devuelve el resultado hasta que entrega |
| 5. Límites | `agent/loop.py` | Límite de turnos en código, lista cerrada de tools (no existe "postular"), URLs verificadas, contexto acotado |

`agent/llm.py` elige el proveedor y `agent/backends.py` adapta el historial al formato de cada API: Claude usa el SDK oficial de Anthropic y el resto cualquier endpoint compatible con OpenAI. El loop es el mismo para todos.

Diferencias que maneja el adaptador de Claude:

- Los modelos actuales no aceptan forzar una tool: en el último turno se le pide por texto que llame a `submit_results`, y el código igual corta en el límite.
- El historial no se edita (los bloques de razonamiento solo son válidos sin cambios), así que el contexto queda acotado por el límite de turnos y el recorte de cada resultado.
- Si Claude rechaza un pedido, la API reintenta con otro modelo (`fallbacks: "default"`); si igual lo rechaza, la app muestra el motivo.

## Evals

`evals/cases.json` guarda casos donde el análisis podría fallar (oferta remota solo para EE.UU., presencial en otro país, seniority muy superior, aviso con instrucciones ocultas para la IA). Repetilos después de cada cambio de prompt o de modelo:

```bash
python -m evals.run_evals --provider groq
python -m evals.run_evals --provider claude
```

Cada vez que encuentres un aviso real que el agente evalúa mal, agregalo a `cases.json`.

## Resultados medidos

`bench/run_bench.py` corre una búsqueda completa y escribe un scorecard en `bench/`. La relevancia es el porcentaje de ofertas entregadas que una revisión manual consideró acordes al perfil. Estas son todas las corridas con relevancia juzgada, incluidas las que no llegaron al umbral de 80 %:

| Corrida | Relevancia | Costo |
|---|---|---|
| 2026-11-08 baseline | 31 % (15/49) | US$ 0,99 |
| 2026-11-08 22:24 | 58 % (26/45) | US$ 0,79 |
| 2026-11-08 22:31 | 71 % (24/34) | US$ 0,30 |
| 2026-11-08 22:39 | 80 % (20/25) | US$ 0,65 |
| 2026-11-08 22:43 | 79 % (19/24) | US$ 0,30 |
| 2026-11-08 22:48 | 84 % (27/32) | US$ 0,32 |
| 2026-11-08 22:50 | 84 % (16/19) | US$ 0,34 |
| 2026-11-08 22:52 | 76 % (35/46) | US$ 0,33 |
| 2026-11-09 13:43 | 79 % (31/39) | US$ 0,32 |
| 2026-11-09 13:54 | 82 % (31/38) | US$ 0,35 |
| 2026-11-09 13:55 | 86 % (36/42) | US$ 0,35 |
| 2026-11-09 13:56 | 82 % (32/39) | US$ 0,33 |

URLs inventadas: 0 en 22 de los 23 scorecards. La excepción es una corrida de prueba con Chrome (`scorecard-2026-11-09-132009-chrome-sonnet-min.md`), que entregó una URL de resultados de búsqueda de LinkedIn en lugar de un aviso. Después de esa corrida el servidor pasó a rechazar el informe si alguna URL, recomendada o descartada, no salió de una búsqueda o del navegador.

Lo que estos números no prueban: son pocas corridas, con un solo perfil y con la relevancia juzgada a mano. El costo es el de Claude Code con Sonnet; por API directa no está medido.

## Próximos pasos

- Más fuentes con API pública.
- Subagentes que investiguen varias empresas en paralelo.
- Evals del agente completo, no solo del análisis de una oferta.
