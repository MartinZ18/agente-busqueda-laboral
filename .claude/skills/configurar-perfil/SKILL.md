---
name: configurar-perfil
description: Carga o actualiza el perfil del candidato (CV y preferencias de búsqueda) para el agente de búsqueda laboral. Usar cuando el usuario quiere configurar su perfil, cambiar su CV o sus preferencias, o cuando get_profile dice que no hay perfil.
model: sonnet
---

# Configurar el perfil

Objetivo: dejar guardado el perfil con la herramienta `save_profile` del servidor `busqueda-laboral`.

1. Llamá a `get_profile` para ver si ya hay un perfil. Si existe, mostrá un resumen y preguntá qué quiere cambiar.
2. Pedí la ruta del CV (PDF, TXT o MD). Si no la sabe, sugerile copiarlo a la carpeta del proyecto. No transcribas el CV: `save_profile` extrae el texto del archivo.
3. Preguntá, de a una pregunta por vez y esperando cada respuesta:
   - roles objetivo (por ejemplo "Backend Developer, Python Developer"),
   - desde qué país trabaja y si busca solo remoto,
   - seniority (Trainee, Junior, Semi Senior, Senior),
   - idiomas y nivel,
   - salario mínimo en USD por mes (opcional),
   - qué quiere evitar (opcional).
   Si el CV ya responde algo con claridad, proponelo y pedí confirmación en vez de preguntar desde cero.
4. Llamá a `save_profile` con los datos y mostrale el resultado.
5. Terminá diciendo que ya puede usar `/buscar-empleo` o `/analizar-oferta`.

No inventes datos del candidato. Si algo no está claro, preguntá.
