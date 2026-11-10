"""Steps 1, 4 and 5 - a single call, the agent loop, and its limits.

match_posting(): one model call, CV + one posting -> structured verdict.
run_agent():     the loop. The model asks for a tool, our code runs it, the result
                 goes back to the model, and it decides the next step.
Limits live in code, not in the prompt: max turns, an allowlist of tools,
bounded context, and validated output.

Both functions take a Backend (see backends.py), so the same loop runs on
Claude or on any OpenAI-compatible provider.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from .backends import Backend, ToolResult
from .backends import ModelError as AgentError
from .profile import Profile
from .prompts import AGENT_INSTRUCTIONS, MATCH_INSTRUCTIONS, MATCH_SCHEMA, build_context
from .tools import TOOL_SCHEMAS, Toolbox, run_tool

# Step 5: the only actions the agent can take. There is no "apply" or "send CV" tool.
ALLOWED_TOOLS = frozenset({"search_jobs", "search_many", "read_posting", "read_postings", "submit_results"})
DEFAULT_MAX_TURNS = 12
WRAP_UP_TURNS = 3  # the model is told to wrap up when this many turns remain
VERDICTS = {"encaja", "encaja_parcial", "no_encaja"}
GATES = {"fail", "flag"}
GATE_SHAPE = '[{"text": "lo que pide la oferta", "gate": "fail" | "flag"}]'

__all__ = ["AgentError", "AgentResult", "match_posting", "run_agent"]


# --------------------------------------------------------------------------
# Step 1 + 2: one call
# --------------------------------------------------------------------------
def _validate_match(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("la respuesta no es un objeto")
    if data.get("verdict") not in VERDICTS:
        raise ValueError(f"verdict inválido: {data.get('verdict')!r}")
    score = data.get("score")
    if not isinstance(score, int) or not 0 <= score <= 100:
        raise ValueError(f"score inválido: {score!r}")
    for key in ("matched_requirements", "missing_requirements", "blockers"):
        if not isinstance(data.get(key), list):
            raise ValueError(f"{key} debe ser una lista")
    if not isinstance(data.get("summary"), str):
        raise ValueError("summary debe ser texto")
    return data


def match_posting(backend: Backend, profile: Profile, posting: str, retries: int = 2) -> dict[str, Any]:
    user = f"{build_context(profile)}\n\n<oferta>\n{posting.strip()[:8000]}\n</oferta>"
    last_error = ""
    for _ in range(retries + 1):
        prompt = user if not last_error else f"{user}\n\nTu respuesta anterior era inválida ({last_error}). Devolvé solo el JSON pedido."
        raw = backend.json_call(MATCH_INSTRUCTIONS, prompt, MATCH_SCHEMA)
        try:
            return _validate_match(json.loads(raw))
        except (json.JSONDecodeError, ValueError) as exc:
            last_error = str(exc)
    raise AgentError(f"El modelo no devolvió un JSON válido: {last_error}")


# --------------------------------------------------------------------------
# Step 4 + 5: the loop with limits
# --------------------------------------------------------------------------
@dataclass
class AgentResult:
    status: str  # "done" | "max_turns"
    recommended: list[dict[str, Any]] = field(default_factory=list)
    discarded: list[dict[str, Any]] = field(default_factory=list)
    notes: str = ""
    turns: int = 0
    trace: list[dict[str, Any]] = field(default_factory=list)


def _validate_gates(rec: dict[str, Any]) -> str | None:
    """Check missing_requirements of one recommendation. Shared by the web app and the MCP server."""
    items = rec.get("missing_requirements", [])
    shape_hint = f"missing_requirements debe tener esta forma: {GATE_SHAPE}."
    if not isinstance(items, list):
        return shape_hint
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str) or item.get("gate") not in GATES:
            return f"Requisito inválido en {rec['url']}: {item!r}. {shape_hint}"
    for item in items:
        if item["gate"] == "fail":
            return (
                f"La oferta {rec['url']} tiene un requisito excluyente no cumplido ({item['text']!r}) y no puede ir en recomendadas. "
                "Movela a descartadas con ese requisito como motivo."
            )
    return None


def _validate_submission(args: dict[str, Any], seen_urls: set[str]) -> str | None:
    """Return an error message for the model, or None when the submission is valid."""
    if not isinstance(args.get("recommended"), list) or not isinstance(args.get("discarded"), list):
        return "recommended y discarded deben ser listas."
    for rec in args["recommended"]:
        if not isinstance(rec, dict) or not rec.get("url"):
            return "Cada recomendación necesita una url."
        if rec["url"] not in seen_urls:
            return f"La URL {rec['url']} no fue devuelta por una búsqueda. No inventes URLs."
        if not isinstance(rec.get("score"), int):
            return "score debe ser un entero."
        if (gate_error := _validate_gates(rec)) is not None:
            return gate_error
    for disc in args["discarded"]:
        if not isinstance(disc, dict) or not isinstance(disc.get("url"), str) or not disc["url"].strip():
            return "Cada descartada necesita la url de la oferta."
        if disc["url"] not in seen_urls:
            return (
                f"La URL descartada {disc['url']} no fue devuelta por una búsqueda. "
                "Usá la URL de la oferta, no la de una página de resultados, y no inventes URLs."
            )
    discarded_urls = {d["url"] for d in args["discarded"]}
    both = sorted(discarded_urls & {r["url"] for r in args["recommended"]})
    if both:
        return f"Estas ofertas aparecen recomendadas y descartadas a la vez: {both}. Decidí una sola lista para cada una."
    return None


def run_agent(
    backend: Backend,
    profile: Profile,
    request: str = "",
    max_turns: int = DEFAULT_MAX_TURNS,
    toolbox: Toolbox | None = None,
    on_event: Callable[[dict[str, Any]], None] | None = None,
) -> AgentResult:
    toolbox = toolbox or Toolbox()
    emit = on_event or (lambda _e: None)
    result = AgentResult(status="max_turns")
    conv = backend.start(
        AGENT_INSTRUCTIONS,
        f"{build_context(profile)}\n\nPedido: {request or 'Buscá ofertas que encajen con mi perfil.'}",
        TOOL_SCHEMAS,
    )

    for turn in range(1, max_turns + 1):
        result.turns = turn
        calls = conv.step(last_turn=turn == max_turns)

        if not calls:
            conv.add_user_text("Para terminar tenés que llamar a submit_results.")
            emit({"type": "nudge", "turn": turn})
            continue

        results: list[ToolResult] = []
        for call in calls:
            is_error = True
            if call.name not in ALLOWED_TOOLS:
                output = f"Acción no permitida: {call.name}. Solo podés usar {sorted(ALLOWED_TOOLS)}."
            elif call.args is None:
                output = "Los argumentos no son un JSON válido."
            elif call.name == "submit_results":
                error = _validate_submission(call.args, toolbox.seen_urls)
                if error is None:
                    result.status = "done"
                    result.recommended = call.args["recommended"]
                    result.discarded = call.args["discarded"]
                    result.notes = call.args.get("notes", "")
                    emit({"type": "done", "turn": turn})
                    return result
                output = f"Entrega rechazada: {error}"
            else:
                output = run_tool(toolbox, call.name, call.args)
                is_error = output.startswith(("Error", "Herramienta no permitida"))

            entry = {"turn": turn, "tool": call.name, "args": call.args, "output": output[:300]}
            result.trace.append(entry)
            emit({"type": "tool", **entry})
            results.append(ToolResult(call.id, output, is_error))
        conv.add_tool_results(results)
        if max_turns - turn == WRAP_UP_TURNS:
            conv.add_user_text(
                f"Te quedan {WRAP_UP_TURNS} turnos. No abras búsquedas nuevas: "
                "leé como mucho una oferta más y llamá a submit_results."
            )

    emit({"type": "max_turns", "turn": result.turns})
    return result
