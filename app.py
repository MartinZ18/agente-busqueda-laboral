"""Local web app. Run with:  streamlit run app.py"""

from __future__ import annotations

import os
from urllib.parse import urlparse

import streamlit as st
from dotenv import load_dotenv

from agent import (
    PROVIDERS,
    AgentError,
    LLMConfig,
    Profile,
    cv_text_from_upload,
    load_profile,
    make_backend,
    match_posting,
    run_agent,
    save_profile,
)

load_dotenv(override=True)  # the project .env wins over stale system variables
st.set_page_config(page_title="Agente de búsqueda laboral", page_icon="🔎", layout="wide")

if "profile" not in st.session_state:
    st.session_state.profile = load_profile()
profile: Profile = st.session_state.profile

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Modelo")
    provider = st.selectbox("Proveedor", list(PROVIDERS), index=0)
    key_env = PROVIDERS[provider]["key_env"]
    env_key = os.getenv(key_env, "") if key_env else ""
    # The key from .env stays on the server: pre-filling the field would ship it to every browser.
    typed_key = st.text_input(
        "API key",
        type="password",
        placeholder="Usando la key de .env" if env_key else "",
        help="Se usa solo en esta sesión. No se guarda en ningún archivo. Vacío = la key de .env.",
        disabled=provider == "ollama",
    )
    api_key = typed_key or env_key
    model = st.text_input("Modelo", value=PROVIDERS[provider]["model"])
    max_turns = st.slider("Límite de turnos del agente", 4, 20, 12)
    st.caption("El agente solo busca y lee ofertas. Nunca postula ni envía tu CV.")


def get_backend():
    if provider != "ollama" and not api_key:
        st.error("Cargá tu API key en la barra lateral.")
        st.stop()
    cfg = LLMConfig(provider=provider, api_key=api_key, model=model or None)
    return make_backend(cfg)


st.title("Agente de búsqueda laboral")
tab_profile, tab_match, tab_search = st.tabs(["Mi perfil", "Analizar una oferta", "Buscar ofertas"])

# ---------------------------------------------------------------- profile
with tab_profile:
    uploaded = st.file_uploader("Subí tu CV (PDF o TXT)", type=["pdf", "txt", "md"])
    if uploaded is not None:
        try:
            profile.cv_text = cv_text_from_upload(uploaded.name, uploaded.getvalue())
            st.success(f"CV leído: {len(profile.cv_text)} caracteres.")
        except ValueError as exc:
            st.error(str(exc))

    with st.form("profile_form"):
        cv_text = st.text_area("Texto del CV (podés corregirlo)", profile.cv_text, height=220)
        col1, col2 = st.columns(2)
        with col1:
            location = st.text_input("Desde dónde trabajás", profile.location)
            remote_only = st.checkbox("Solo trabajos remotos", profile.remote_only)
            seniority = st.selectbox(
                "Seniority",
                ["Trainee", "Junior", "Semi Senior", "Senior"],
                index=["Trainee", "Junior", "Semi Senior", "Senior"].index(profile.seniority)
                if profile.seniority in ["Trainee", "Junior", "Semi Senior", "Senior"]
                else 1,
            )
            min_salary = st.number_input("Salario mínimo (USD/mes, 0 = sin mínimo)", 0, 50_000, profile.min_salary_usd or 0)
        with col2:
            roles = st.text_input("Roles objetivo (separados por coma)", ", ".join(profile.target_roles))
            languages = st.text_input("Idiomas", profile.languages)
            avoid = st.text_input("Evitar (separado por coma)", ", ".join(profile.must_avoid))
            notes = st.text_area("Otras preferencias", profile.notes, height=80)
        if st.form_submit_button("Guardar perfil"):
            profile.cv_text = cv_text.strip()
            profile.location = location.strip()
            profile.remote_only = remote_only
            profile.seniority = seniority
            profile.min_salary_usd = int(min_salary) or None
            profile.target_roles = [r.strip() for r in roles.split(",") if r.strip()]
            profile.languages = languages.strip()
            profile.must_avoid = [a.strip() for a in avoid.split(",") if a.strip()]
            profile.notes = notes.strip()
            save_profile(profile)
            st.success("Perfil guardado en profile.json (solo en tu computadora).")


def require_profile() -> None:
    if not profile.is_complete():
        st.warning("Completá tu CV y al menos un rol objetivo en la pestaña 'Mi perfil'.")
        st.stop()


# ---------------------------------------------------------------- single match
VERDICT_LABEL = {"encaja": "✅ Encaja", "encaja_parcial": "🟡 Encaja parcialmente", "no_encaja": "❌ No encaja"}

with tab_match:
    st.caption("Pegá una oferta copiada a mano y el modelo la compara con tu CV.")
    posting = st.text_area("Texto de la oferta", height=260)
    if st.button("Analizar", type="primary", disabled=not posting.strip()):
        require_profile()
        backend = get_backend()
        with st.spinner("Analizando…"):
            try:
                res = match_posting(backend, profile, posting)
            except AgentError as exc:
                st.error(str(exc))
                st.stop()
        st.subheader(f"{VERDICT_LABEL[res['verdict']]} · {res['score']}/100")
        st.write(res["summary"])
        c1, c2, c3 = st.columns(3)
        c1.markdown("**Cumplís**\n" + "\n".join(f"- {x}" for x in res["matched_requirements"]))
        c2.markdown("**No cumplís**\n" + "\n".join(f"- {x}" for x in res["missing_requirements"]))
        c3.markdown("**Bloqueantes**\n" + ("\n".join(f"- {x}" for x in res["blockers"]) or "- ninguno"))

# ---------------------------------------------------------------- agent search
with tab_search:
    request = st.text_input("Pedido (opcional)", placeholder="Ej.: priorizá empresas de producto y ofertas en inglés")
    if st.button("Buscar ofertas", type="primary"):
        require_profile()
        backend = get_backend()
        status = st.status("El agente está buscando…", expanded=True)

        def show(event):
            if event["type"] == "tool":
                args = event["args"] or {}
                label = args.get("query") or args.get("url") or ""
                status.write(f"Turno {event['turn']} · `{event['tool']}` {label}")
            elif event["type"] == "max_turns":
                status.write("Se alcanzó el límite de turnos.")

        try:
            result = run_agent(backend, profile, request, max_turns=max_turns, on_event=show)
        except Exception as exc:  # noqa: BLE001 - shown to the user, never swallowed
            status.update(label="Error", state="error")
            st.error(f"{exc.__class__.__name__}: {exc}")
            st.stop()

        done = result.status == "done"
        status.update(
            label=f"Listo en {result.turns} turnos" if done else "Se cortó por el límite de turnos",
            state="complete" if done else "error",
            expanded=False,
        )
        if not done:
            st.warning("El agente no llegó a entregar resultados. Probá subir el límite de turnos o afinar el pedido.")

        st.subheader(f"Recomendadas ({len(result.recommended)})")
        for rec in sorted(result.recommended, key=lambda r: -r.get("score", 0)):
            with st.container(border=True):
                st.markdown(f"**[{rec['title']}]({rec['url']})** · {rec['company']} · {rec['score']}/100")
                st.write(rec["why"])
                flags = [m["text"] for m in rec.get("missing_requirements") or [] if m.get("gate") == "flag"]
                if flags:
                    st.caption("A revisar: " + "; ".join(flags))
                st.caption(f"Fuente: {urlparse(rec['url']).netloc.removeprefix('www.')}")
        if result.discarded:
            with st.expander(f"Descartadas ({len(result.discarded)})"):
                for d in result.discarded:
                    st.markdown(f"- [{d['title']}]({d['url']}): {d['reason']}")
        if result.notes:
            st.info(result.notes)
