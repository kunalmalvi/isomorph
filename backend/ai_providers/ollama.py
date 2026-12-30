"""Local/OpenAI-compatible Chat Completions adapter (Ollama, LM Studio, llama.cpp, vLLM). Stdlib only.

Uses the OpenAI `/v1/chat/completions` JSON shape. Plain http:// is allowed strictly on loopback hosts
(localhost, 127.0.0.1, ::1); any non-loopback endpoint must use https://. No API key is required for loopback servers.
"""
from __future__ import annotations

from typing import Callable, Optional

from core.rate_limit import RateLimiter

from .base import (
    CompletionRequest,
    HttpProvider,
    ProviderConfigError,
    ProviderSchemaError,
    Transport,
    UrllibTransport,
    is_loopback_url,
)

DEFAULT_OLLAMA_HOST = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "llama3.1"


def normalize_chat_url(base_url: str) -> str:
    base = (base_url or DEFAULT_OLLAMA_HOST).strip().rstrip("/")
    if not base.startswith(("https://", "http://")):
        raise ProviderConfigError(f"ollama/openai-compat base URL must start with http:// or https://, got {base!r}")
    if base.startswith("http://") and not is_loopback_url(base):
        raise ProviderConfigError("plain http:// is only allowed for loopback hosts (localhost, 127.0.0.1, ::1); use https://")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


class OllamaProvider(HttpProvider):
    """OpenAI-compatible local or self-hosted endpoint adapter (default: Ollama on localhost:11434)."""
    name = "ollama"
    default_model = DEFAULT_OLLAMA_MODEL

    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None, model: Optional[str] = None,
                 transport: Optional[Transport] = None, timeout: float = 30.0, max_retries: int = 2,
                 requests_per_minute: int = 60, sleep: Optional[Callable[[float], None]] = None, backoff: float = 0.5,
                 limiter: Optional[RateLimiter] = None):
        endpoint = normalize_chat_url(base_url or DEFAULT_OLLAMA_HOST)
        # Non-loopback https endpoints can still omit keys on private VPNs; loopback never requires a key.
        # Pass a sentinel to HttpProvider only if api_key is None, then store the real optional key.
        kwargs = dict(model=model or self.default_model,
                      transport=transport or UrllibTransport(allow_local_http=True),
                      timeout=timeout, max_retries=max_retries, requests_per_minute=requests_per_minute,
                      backoff=backoff, limiter=limiter)
        if sleep is not None:
            kwargs["sleep"] = sleep
        super().__init__(api_key or "__no_key__", **kwargs)
        self._api_key = api_key or ""
        self._endpoint = endpoint

    def url(self) -> str:
        return self._endpoint

    def headers(self):
        return {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}

    def build_body(self, req: CompletionRequest) -> dict:
        msgs = []
        if req.system:
            msgs.append({"role": "system", "content": req.system})
        msgs.append({"role": "user", "content": self._prompt(req)})
        body = {"model": self.model, "messages": msgs, "temperature": req.temperature, "max_tokens": req.max_tokens}
        if req.schema:
            body["response_format"] = {"type": "json_object"}
        return body

    def parse_response(self, data):
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderSchemaError("unexpected OpenAI-compatible response shape")
        if not isinstance(text, str) or not text.strip():
            raise ProviderSchemaError("empty response from OpenAI-compatible provider")
        u = data.get("usage") or {}
        return text, {"prompt_tokens": int(u.get("prompt_tokens", 0)), "completion_tokens": int(u.get("completion_tokens", 0))}
