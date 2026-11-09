"""Provider adapters. The agent loop talks to a Conversation; each backend keeps the
message history in its own API's format.

- OpenAICompatBackend: Groq, OpenAI, OpenRouter, Ollama (chat.completions).
- ClaudeBackend: Anthropic's native SDK (messages API).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic
import openai
from openai import OpenAI

KEEP_FULL_TOOL_RESULTS = 6
COMPACTED_CHARS = 400
CLAUDE_MAX_TOKENS = 16_000
# Models that accept the server-side refusal fallback (`fallbacks: "default"`).
CLAUDE_FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-sonnet-5-5"}
LAST_TURN_NOTE = "Este es tu último turno: llamá a submit_results ahora con lo que tengas."
FINAL_JSON_REQUEST = (
    "Se terminaron los turnos. No llames herramientas. Respondé SOLO con un objeto JSON con la forma de "
    'submit_results: {"recommended": [{"title", "company", "url", "score", "why", '
    '"missing_requirements": [{"text", "gate": "fail" | "flag"}]}], '
    '"discarded": [{"title", "url", "reason"}], "notes"}. Usá solo URLs que devolvieron las herramientas.'
)


class ModelError(RuntimeError):
    """The model call failed or its answer cannot be used, with a message fit for the user."""


def _provider_message(exc: Exception) -> str:
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict) and isinstance(err.get("message"), str):
            return err["message"]
    return str(getattr(exc, "message", "")) or exc.__class__.__name__


def _friendly(exc: Exception) -> ModelError:
    if isinstance(exc, (anthropic.AuthenticationError, openai.AuthenticationError)):
        return ModelError("La API key no es válida para este proveedor. Revisala en la barra lateral.")
    if isinstance(exc, (anthropic.PermissionDeniedError, openai.PermissionDeniedError)):
        return ModelError("La API key no tiene permiso para usar este modelo.")
    if isinstance(exc, (anthropic.NotFoundError, openai.NotFoundError)):
        return ModelError("El modelo no existe o no está disponible con esta key. Revisá el nombre del modelo.")
    if isinstance(exc, (anthropic.RateLimitError, openai.RateLimitError)):
        return ModelError("El proveedor limitó la cantidad de pedidos. Esperá un minuto y probá de nuevo.")
    if isinstance(exc, (anthropic.APIConnectionError, openai.APIConnectionError)):
        return ModelError("No se pudo conectar con el proveedor. Revisá tu conexión a internet.")
    if isinstance(exc, (anthropic.BadRequestError, openai.BadRequestError)):
        # 400s are not transient (no credits, bad parameter): show the provider's own reason.
        return ModelError(f"El proveedor rechazó el pedido: {_provider_message(exc)}")
    if isinstance(exc, (anthropic.APIStatusError, openai.APIStatusError)):
        return ModelError(f"El proveedor devolvió un error ({exc.status_code}). Probá de nuevo en unos minutos.")
    return ModelError(f"Error del proveedor: {exc.__class__.__name__}")


PROVIDER_ERRORS = (anthropic.APIError, openai.APIError)


def _guarded(fn: Any) -> Any:
    """Turn SDK exceptions into ModelError so the app can show them instead of crashing."""

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except PROVIDER_ERRORS as exc:
            raise _friendly(exc) from exc

    return wrapper


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any] | None  # None when the model sent invalid JSON


@dataclass
class ToolResult:
    call_id: str
    content: str
    is_error: bool = False


class Conversation(Protocol):
    def step(self, last_turn: bool) -> list[ToolCall]: ...
    def add_tool_results(self, results: list[ToolResult]) -> None: ...
    def add_user_text(self, text: str) -> None: ...


class Backend(Protocol):
    def json_call(self, system: str, user: str, schema: dict[str, Any]) -> str: ...
    def start(self, system: str, user: str, tools: list[dict[str, Any]]) -> Conversation: ...


# --------------------------------------------------------------------------
# OpenAI-compatible
# --------------------------------------------------------------------------
def _to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
        for t in tools
    ]


@dataclass
class OpenAIConversation:
    client: OpenAI
    model: str
    tools: list[dict[str, Any]]
    messages: list[dict[str, Any]]

    def _compact(self) -> None:
        """Bounded context: older tool results are shortened, recent ones stay intact."""
        tool_idx = [i for i, m in enumerate(self.messages) if m["role"] == "tool"]
        for i in tool_idx[:-KEEP_FULL_TOOL_RESULTS]:
            content = self.messages[i]["content"]
            if len(content) > COMPACTED_CHARS:
                self.messages[i]["content"] = content[:COMPACTED_CHARS] + " …[recortado: ya procesado]"

    def _final_as_json(self) -> list[ToolCall]:
        """Plan B for the last turn: ask for the submission as plain JSON, no tools involved."""
        self.messages.append({"role": "user", "content": FINAL_JSON_REQUEST})
        resp = self.client.chat.completions.create(
            model=self.model, messages=self.messages, response_format={"type": "json_object"}, temperature=0
        )
        raw = resp.choices[0].message.content or ""
        self.messages.append({"role": "assistant", "content": raw})
        try:
            args = json.loads(raw)
        except json.JSONDecodeError:
            args = None
        return [ToolCall("final-json", "submit_results", args if isinstance(args, dict) else None)]

    @_guarded
    def step(self, last_turn: bool) -> list[ToolCall]:
        self._compact()
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=self.messages,
                # On the last turn the code forces the model to deliver what it has.
                tools=_to_openai_tools([t for t in self.tools if t["name"] == "submit_results"] if last_turn else self.tools),
                tool_choice={"type": "function", "function": {"name": "submit_results"}} if last_turn else "auto",
                temperature=0.2,
            )
        except openai.BadRequestError:
            # Some providers (Groq) reject the whole request when the model still tries
            # another tool despite the forced choice. On the last turn, fall back to JSON.
            if not last_turn:
                raise
            return self._final_as_json()
        msg = resp.choices[0].message
        out: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
        calls: list[ToolCall] = []
        if msg.tool_calls:
            out["tool_calls"] = [
                {"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in msg.tool_calls
            ]
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = None
                calls.append(ToolCall(tc.id, tc.function.name, args if isinstance(args, dict) else None))
        self.messages.append(out)
        return calls

    def add_tool_results(self, results: list[ToolResult]) -> None:
        for r in results:
            self.messages.append({"role": "tool", "tool_call_id": r.call_id, "content": r.content})

    def add_user_text(self, text: str) -> None:
        self.messages.append({"role": "user", "content": text})


@dataclass
class OpenAICompatBackend:
    client: OpenAI
    model: str

    @_guarded
    def json_call(self, system: str, user: str, schema: dict[str, Any]) -> str:
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0,
            response_format={"type": "json_object"},
        )
        return resp.choices[0].message.content or ""

    def start(self, system: str, user: str, tools: list[dict[str, Any]]) -> OpenAIConversation:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        return OpenAIConversation(self.client, self.model, tools, messages)


# --------------------------------------------------------------------------
# Claude (native Anthropic SDK)
# --------------------------------------------------------------------------
def _claude_extra(model: str) -> dict[str, Any]:
    if model in CLAUDE_FALLBACK_MODELS:
        return {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    return {}


def _check_stop(resp: Any) -> None:
    if resp.stop_reason == "refusal":
        category = getattr(resp.stop_details, "category", None) if resp.stop_details else None
        raise ModelError(f"El modelo rechazó la solicitud (categoría: {category or 'sin categoría'}).")
    if resp.stop_reason == "max_tokens":
        raise ModelError("La respuesta del modelo se cortó por longitud.")


@dataclass
class ClaudeConversation:
    client: anthropic.Anthropic
    model: str
    system: str
    tools: list[dict[str, Any]]
    effort: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    pending: list[dict[str, Any]] = field(default_factory=list)

    @_guarded
    def step(self, last_turn: bool) -> list[ToolCall]:
        # History is append-only: thinking blocks are only valid in an unedited history,
        # so instead of trimming old results, the context stays bounded by max_turns and
        # the per-result character cap in tools.py.
        if last_turn:
            # Recent Claude models reject a forced tool_choice; steer from the prompt instead.
            self.pending.append({"type": "text", "text": LAST_TURN_NOTE})
        if self.pending:
            self.messages.append({"role": "user", "content": self.pending})
            self.pending = []
        resp = self.client.beta.messages.create(
            model=self.model,
            max_tokens=CLAUDE_MAX_TOKENS,
            system=self.system,
            tools=self.tools,
            messages=self.messages,
            output_config={"effort": self.effort},
            **_claude_extra(self.model),
        )
        _check_stop(resp)
        # Append the full content unchanged (thinking blocks included).
        self.messages.append({"role": "assistant", "content": resp.content})
        return [
            ToolCall(b.id, b.name, b.input if isinstance(b.input, dict) else None)
            for b in resp.content
            if b.type == "tool_use"
        ]

    def add_tool_results(self, results: list[ToolResult]) -> None:
        # All results of one turn go back in a single user message.
        self.pending.extend(
            {"type": "tool_result", "tool_use_id": r.call_id, "content": r.content, "is_error": r.is_error}
            for r in results
        )

    def add_user_text(self, text: str) -> None:
        self.pending.append({"type": "text", "text": text})


@dataclass
class ClaudeBackend:
    client: anthropic.Anthropic
    model: str
    effort: str = "medium"

    @_guarded
    def json_call(self, system: str, user: str, schema: dict[str, Any]) -> str:
        resp = self.client.beta.messages.create(
            model=self.model,
            max_tokens=CLAUDE_MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            **_claude_extra(self.model),
        )
        _check_stop(resp)
        return next((b.text for b in resp.content if b.type == "text"), "")

    def start(self, system: str, user: str, tools: list[dict[str, Any]]) -> ClaudeConversation:
        conv = ClaudeConversation(self.client, self.model, system, tools, self.effort)
        conv.pending.append({"type": "text", "text": user})
        return conv
