"""Replaceable AI providers. The rest of the app calls `complete_json()` only.

Providers:
  * none               - AI disabled; callers fall back to deterministic logic.
  * anthropic          - Claude via the official Anthropic SDK, structured JSON output.
  * openai_compatible  - any /chat/completions endpoint: OpenAI, Ollama, LM Studio, OpenRouter, vLLM...

Models, base URL and keys are settings, so changing provider never needs a code change.
Contact details (emails, phone numbers) are stripped from text before it is sent.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

import requests

from . import db, settings

log = logging.getLogger(__name__)

# Models that accept the server-side refusal fallback (see Anthropic docs); others are sent without it.
_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}


class AIUnavailable(Exception):
    """No provider configured, or the provider is missing its key."""


class AIError(Exception):
    pass


@dataclass
class AIResult:
    data: dict
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")


def redact(text: str) -> str:
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", text or ""))


def provider_name() -> str:
    return settings.get("ai_provider")


def available() -> bool:
    p = provider_name()
    if p == "anthropic":
        return bool(settings.get_secret("anthropic_api_key"))
    if p == "openai_compatible":
        # local servers (Ollama, LM Studio) need no key
        return bool(settings.get("openai_base_url"))
    return False


def complete_json(*, purpose: str, system: str, user: str, schema: dict, model: str, effort: str = "medium",
                  max_tokens: int = 16000, cache_system: bool = True, run_id: int | None = None) -> AIResult:
    p = provider_name()
    if p == "anthropic":
        res = _anthropic(system, redact(user), schema, model, effort, max_tokens, cache_system)
    elif p == "openai_compatible":
        res = _openai(system, redact(user), schema, model, max_tokens)
    else:
        raise AIUnavailable("AI provider is set to 'none'.")
    conn = db.get_conn()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO ai_usage(at, purpose, provider, model, input_tokens, output_tokens, run_id) VALUES (?,?,?,?,?,?,?)",
            (db.now_iso(), purpose, res.provider, res.model, res.input_tokens, res.output_tokens, run_id),
        )
    return res


# ---------------------------------------------------------------- Anthropic

_anthropic_client = None
_anthropic_key = None


def _anthropic_client_for(key: str):
    global _anthropic_client, _anthropic_key
    if _anthropic_client is None or key != _anthropic_key:
        import anthropic
        _anthropic_client = anthropic.Anthropic(api_key=key, timeout=settings.get("ai_timeout"), max_retries=3)
        _anthropic_key = key
    return _anthropic_client


def _anthropic(system: str, user: str, schema: dict, model: str, effort: str, max_tokens: int,
               cache_system: bool) -> AIResult:
    import anthropic

    key = settings.get_secret("anthropic_api_key")
    if not key:
        raise AIUnavailable("No Anthropic API key configured.")
    client = _anthropic_client_for(key)
    sys_block = [{"type": "text", "text": system}]
    if cache_system:
        sys_block[0]["cache_control"] = {"type": "ephemeral"}
    kwargs = dict(
        model=model,
        max_tokens=max_tokens,
        system=sys_block,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
    )
    try:
        if model in _FALLBACK_MODELS:
            with client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs) as s:
                msg = s.get_final_message()
        else:
            with client.messages.stream(**kwargs) as s:
                msg = s.get_final_message()
    except anthropic.AuthenticationError as e:
        raise AIUnavailable(f"Anthropic rejected the API key: {e}") from e
    except anthropic.RateLimitError as e:
        raise AIError(f"Anthropic rate limit: {e}") from e
    except anthropic.APIStatusError as e:
        raise AIError(f"Anthropic error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise AIError(f"Could not reach Anthropic: {e}") from e
    if msg.stop_reason == "refusal":
        raise AIError("The model declined this request (refusal).")
    if msg.stop_reason == "max_tokens":
        raise AIError("AI output was cut off (max_tokens).")
    text = next((b.text for b in msg.content if getattr(b, "type", "") == "text"), "")
    usage = msg.usage
    return AIResult(_parse_json(text), "anthropic", getattr(msg, "model", model),
                    getattr(usage, "input_tokens", 0) or 0, getattr(usage, "output_tokens", 0) or 0)


# ---------------------------------------------------------------- OpenAI-compatible

def _openai(system: str, user: str, schema: dict, model: str, max_tokens: int) -> AIResult:
    base = settings.get("openai_base_url").rstrip("/")
    key = settings.get_secret("openai_api_key")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    body = {"model": model, "messages": msgs, "max_tokens": max_tokens,
            "response_format": {"type": "json_schema", "json_schema": {"name": "result", "schema": schema, "strict": True}}}
    timeout = settings.get("ai_timeout")
    try:
        r = requests.post(f"{base}/chat/completions", json=body, headers=headers, timeout=timeout)
        if r.status_code == 400:
            # Older/local servers: plain JSON mode, schema in the prompt.
            body["response_format"] = {"type": "json_object"}
            body["messages"] = [{"role": "system", "content": system + "\n\nReturn only JSON matching this schema:\n"
                                 + json.dumps(schema)}, {"role": "user", "content": user}]
            r = requests.post(f"{base}/chat/completions", json=body, headers=headers, timeout=timeout)
    except requests.RequestException as e:
        raise AIError(f"Could not reach {base}: {e}") from e
    if r.status_code in (401, 403):
        raise AIUnavailable(f"Provider rejected the key (HTTP {r.status_code}).")
    if r.status_code >= 400:
        raise AIError(f"Provider error HTTP {r.status_code}: {r.text[:300]}")
    j = r.json()
    text = j["choices"][0]["message"].get("content") or ""
    u = j.get("usage") or {}
    return AIResult(_parse_json(text), "openai_compatible", model, u.get("prompt_tokens", 0), u.get("completion_tokens", 0))


def _parse_json(text: str) -> dict:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                pass
    raise AIError("AI returned text that is not valid JSON.")
