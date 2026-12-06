"""Model client: the real Anthropic binding and a scripted fake for tests and e2e."""
import copy
import logging
from dataclasses import dataclass, field

import anthropic
from django.conf import settings

logger = logging.getLogger(__name__)

BETAS = ["server-side-fallback-2026-07-01"]
MAX_TOKENS = 4096


@dataclass
class ModelTurn:
    content: list[dict] = field(default_factory=list)
    stop_reason: str = "end_turn"
    text: str = ""
    tool_uses: list[tuple[str, str, dict]] = field(default_factory=list)
    usage: dict = field(default_factory=lambda: {
        "input_tokens": 0, "output_tokens": 0,
        "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0})
    request_id: str = ""


class AssistantUnavailable(Exception):
    def __init__(self, code: str, request_id: str = ""):
        super().__init__(code)
        self.code = code
        self.request_id = request_id or ""


def _turn_from_response(response) -> ModelTurn:
    content = [block.model_dump(exclude_none=True) for block in response.content]
    text = "".join(b.get("text", "") for b in content if b.get("type") == "text").strip()
    tool_uses = [(b["id"], b["name"], b.get("input") or {})
                 for b in content if b.get("type") == "tool_use"]
    raw = response.usage
    usage = {key: int(getattr(raw, key, 0) or 0) for key in (
        "input_tokens", "output_tokens", "cache_read_input_tokens",
        "cache_creation_input_tokens")}
    return ModelTurn(content=content, stop_reason=response.stop_reason or "", text=text,
                     tool_uses=tool_uses, usage=usage,
                     request_id=getattr(response, "_request_id", "") or "")


def _request_id(exc) -> str:
    value = getattr(exc, "request_id", None)
    return value if isinstance(value, str) else ""


class AnthropicAssistantClient:
    def create(self, *, system, tools, messages, timeout=None) -> ModelTurn:
        timeout = settings.ASSISTANT_REQUEST_TIMEOUT if timeout is None else min(
            timeout, settings.ASSISTANT_REQUEST_TIMEOUT)
        client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY,
                                     timeout=timeout, max_retries=2)
        try:
            response = client.beta.messages.create(
                model=settings.ASSISTANT_MODEL, max_tokens=MAX_TOKENS, system=system,
                tools=tools, messages=messages, betas=BETAS, fallbacks="default",
                output_config={"effort": "low"})
        except anthropic.APITimeoutError as exc:
            raise AssistantUnavailable("timeout", _request_id(exc)) from exc
        except anthropic.RateLimitError as exc:
            raise AssistantUnavailable("rate_limited", _request_id(exc)) from exc
        except anthropic.APIConnectionError as exc:
            raise AssistantUnavailable("connection", _request_id(exc)) from exc
        except anthropic.APIStatusError as exc:
            raise AssistantUnavailable("api_error", _request_id(exc)) from exc
        return _turn_from_response(response)


class FakeAssistantClient:
    """`script`: list of ModelTurn consumed in order, or a callable (messages) -> ModelTurn."""

    def __init__(self, script=None):
        self.script = script
        self.calls: list[list[dict]] = []

    def create(self, *, system, tools, messages, timeout=None) -> ModelTurn:
        self.calls.append(copy.deepcopy(messages))
        if self.script is None:
            return self._default(messages)
        if callable(self.script):
            return self.script(messages)
        if not self.script:
            raise AssertionError("fake script exhausted")
        turn = self.script.pop(0)
        if isinstance(turn, Exception):
            raise turn
        return turn

    @staticmethod
    def _default(messages) -> ModelTurn:
        last = next((m["content"] for m in reversed(messages)
                     if m["role"] == "user" and isinstance(m["content"], str)), "")
        if "atendente" in last.lower():
            block = {"type": "tool_use", "id": "toolu_fake", "name": "encaminhar_atendimento",
                     "input": {"motivo": "Cliente pediu atendente"}}
            return ModelTurn(content=[block], stop_reason="tool_use",
                             tool_uses=[("toolu_fake", block["name"], block["input"])])
        text = "Resposta automática de teste."
        return ModelTurn(content=[{"type": "text", "text": text}], text=text)


def get_assistant_client():
    return FakeAssistantClient() if settings.ASSISTANT_FAKE else AnthropicAssistantClient()
