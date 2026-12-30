import json

import pytest

from ai_providers import (CompletionRequest, LocalProvider, ProviderConfigError, ProviderHTTPError, ProviderSchemaError,
                          ProviderUnsupported, Transport, get_provider, provider_status, validate_schema)
from ai_providers.anthropic import AnthropicProvider
from ai_providers.base import ProviderRateLimited, ProviderTransportError
from ai_providers.gemini import GeminiProvider
from ai_providers.openai import OpenAIProvider
from core.config import load_settings

SCHEMA = {"type": "object", "required": ["answer"], "properties": {"answer": {"type": "string"}, "n": {"type": "integer", "minimum": 0}}}


class FakeTransport(Transport):
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post_json(self, url, headers, body, timeout):
        self.calls.append((url, headers, body, timeout))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def openai_ok(text):
    return 200, {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}


def make(cls, transport, **kw):
    return cls("key-123", transport=transport, sleep=lambda s: None, **kw)


def test_local_default_no_key_and_deterministic():
    p = get_provider(load_settings({}))
    assert isinstance(p, LocalProvider)
    r = CompletionRequest("A pump moves water. The tank stores water.", task="extract_structure")
    a, b = p.complete(r), p.complete(r)
    assert a.text == b.text and a.provenance == "computation" and "problem" in a.parsed


def test_local_refuses_unsupported_task_instead_of_fabricating():
    with pytest.raises(ProviderUnsupported):
        LocalProvider().complete(CompletionRequest("write a poem", task="creative"))


def test_local_summarize():
    r = LocalProvider().complete(CompletionRequest("One. Two. Three. Four.", task="summarize"))
    assert r.parsed["summary"] == "One. Two. Three."


def test_remote_without_key_raises_not_falls_back():
    with pytest.raises(ProviderConfigError):
        get_provider(load_settings({}), "openai")
    with pytest.raises(ProviderConfigError):
        get_provider(load_settings({}), "bogus")


def test_provider_status_has_no_key_material():
    s = load_settings({"OPENAI_API_KEY": "sk-secret-value", "AI_PROVIDER": "openai"})
    st = provider_status(s)
    assert "sk-secret-value" not in json.dumps(st)
    assert {x["name"]: x["configured"] for x in st} == {
        "local": True, "openai": True, "gemini": False, "anthropic": False, "ollama": False,
    }


def test_openai_request_shape_and_structured_output():
    t = FakeTransport([openai_ok('{"answer": "yes", "n": 2}')])
    p = make(OpenAIProvider, t)
    res = p.complete(CompletionRequest("q", system="sys", schema=SCHEMA))
    url, headers, body, timeout = t.calls[0]
    assert url.startswith("https://api.openai.com/") and headers["Authorization"] == "Bearer key-123"
    assert body["messages"][0] == {"role": "system", "content": "sys"} and body["response_format"]["type"] == "json_object"
    assert res.parsed == {"answer": "yes", "n": 2} and res.provenance == "ai_hypothesis"
    assert res.usage == {"prompt_tokens": 7, "completion_tokens": 3}
    assert p.usage.snapshot()["prompt_tokens"] == 7


def test_fenced_json_is_accepted():
    p = make(OpenAIProvider, FakeTransport([openai_ok('```json\n{"answer": "x"}\n```')]))
    assert p.complete(CompletionRequest("q", schema=SCHEMA)).parsed == {"answer": "x"}


@pytest.mark.parametrize("text", ["not json", '{"n": 1}', '{"answer": 5}', '{"answer": "a", "n": -1}', "[]"])
def test_schema_violation_raises_and_is_not_retried(text):
    t = FakeTransport([openai_ok(text), openai_ok('{"answer": "late"}')])
    p = make(OpenAIProvider, t)
    with pytest.raises(ProviderSchemaError):
        p.complete(CompletionRequest("q", schema=SCHEMA))
    assert len(t.calls) == 1
    assert p.usage.snapshot()["failures"] == 1


def test_retry_on_429_then_success_and_backoff():
    sleeps = []
    t = FakeTransport([(429, {"error": {"message": "slow down"}}), (503, {}), openai_ok("hi")])
    p = OpenAIProvider("k", transport=t, sleep=sleeps.append, max_retries=2, backoff=0.5)
    r = p.complete(CompletionRequest("q"))
    assert r.text == "hi" and r.attempts == 3 and sleeps == [0.5, 1.0]
    assert p.usage.snapshot()["retries"] == 2


def test_retries_exhausted_raises_last_error():
    t = FakeTransport([(500, {})] * 3)
    p = make(OpenAIProvider, t, max_retries=2)
    with pytest.raises(ProviderHTTPError) as ei:
        p.complete(CompletionRequest("q"))
    assert ei.value.status == 500 and len(t.calls) == 3


def test_non_retryable_http_error_fails_fast():
    t = FakeTransport([(401, {"error": {"message": "bad key"}})])
    with pytest.raises(ProviderHTTPError, match="bad key"):
        make(OpenAIProvider, t).complete(CompletionRequest("q"))
    assert len(t.calls) == 1


def test_transport_timeout_is_retried_then_raised():
    t = FakeTransport([ProviderTransportError("timeout")] * 2)
    p = make(OpenAIProvider, t, max_retries=1)
    with pytest.raises(ProviderTransportError):
        p.complete(CompletionRequest("q"))
    assert len(t.calls) == 2


def test_local_rate_limit():
    t = FakeTransport([openai_ok("a"), openai_ok("b")])
    p = make(OpenAIProvider, t, requests_per_minute=1)
    p.complete(CompletionRequest("q"))
    with pytest.raises(ProviderRateLimited):
        p.complete(CompletionRequest("q"))
    assert len(t.calls) == 1


def test_anthropic_adapter():
    t = FakeTransport([(200, {"content": [{"type": "text", "text": '{"answer":"a"}'}], "usage": {"input_tokens": 4, "output_tokens": 2}})])
    r = make(AnthropicProvider, t).complete(CompletionRequest("q", system="s", schema=SCHEMA))
    url, headers, body, _ = t.calls[0]
    assert headers["x-api-key"] == "key-123" and "anthropic-version" in headers and body["system"] == "s"
    assert r.parsed == {"answer": "a"} and r.usage == {"prompt_tokens": 4, "completion_tokens": 2}


def test_gemini_adapter_and_empty_response():
    t = FakeTransport([(200, {"candidates": [{"content": {"parts": [{"text": '{"answer":"g"}'}]}}], "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 1}}),
                       (200, {"candidates": []})])
    p = make(GeminiProvider, t)
    r = p.complete(CompletionRequest("q", schema=SCHEMA))
    assert "generateContent" in t.calls[0][0] and t.calls[0][1]["x-goog-api-key"] == "key-123"
    assert "key-123" not in t.calls[0][0]
    assert r.usage["prompt_tokens"] == 5
    with pytest.raises(ProviderSchemaError):
        p.complete(CompletionRequest("q"))


def test_malformed_provider_response_shape_raises():
    with pytest.raises(ProviderSchemaError):
        make(OpenAIProvider, FakeTransport([(200, {"nothing": 1})])).complete(CompletionRequest("q"))


def test_validate_schema_basics():
    assert validate_schema({"answer": "x"}, SCHEMA) == []
    assert validate_schema(True, {"type": "integer"})
    assert validate_schema([1, "a"], {"type": "array", "items": {"type": "integer"}, "minItems": 1})
    assert validate_schema("z", {"enum": ["a"]})


def test_ollama_url_normalization_and_loopback_policy():
    from ai_providers.base import UrllibTransport, is_loopback_url
    from ai_providers.ollama import normalize_chat_url

    assert normalize_chat_url("") == "http://localhost:11434/v1/chat/completions"
    assert normalize_chat_url("http://localhost:11434") == "http://localhost:11434/v1/chat/completions"
    assert normalize_chat_url("http://127.0.0.1:1234/v1/") == "http://127.0.0.1:1234/v1/chat/completions"
    assert normalize_chat_url("http://[::1]:8080/v1/chat/completions") == "http://[::1]:8080/v1/chat/completions"
    assert normalize_chat_url("https://vllm.example.com/v1") == "https://vllm.example.com/v1/chat/completions"
    assert is_loopback_url("http://localhost:11434/v1/chat/completions")
    assert is_loopback_url("http://127.0.0.1:11434/v1/chat/completions")
    assert is_loopback_url("http://[::1]:11434/v1/chat/completions")
    assert not is_loopback_url("http://localhost.evil.com:11434/v1/chat/completions")
    assert not is_loopback_url("http://0.0.0.0:11434/v1/chat/completions")

    for bad in ("http://remote.example.com:11434", "http://localhost.evil.com:11434", "ftp://localhost:11434"):
        with pytest.raises(ProviderConfigError):
            normalize_chat_url(bad)

    with pytest.raises(ProviderConfigError):
        UrllibTransport(allow_local_http=False).post_json("http://localhost:11434/v1/chat/completions", {}, {}, 1.0)
    with pytest.raises(ProviderConfigError):
        UrllibTransport(allow_local_http=True).post_json("http://example.com/v1/chat/completions", {}, {}, 1.0)


def test_ollama_request_shape_optional_key_and_factory():
    from ai_providers.ollama import OllamaProvider

    t1 = FakeTransport([openai_ok('{"answer": "ok", "n": 1}')])
    p1 = OllamaProvider(base_url="http://127.0.0.1:11434", model="qwen2.5", transport=t1, sleep=lambda s: None)
    res1 = p1.complete(CompletionRequest("hello", system="sys", schema=SCHEMA))
    url, headers, body, _ = t1.calls[0]
    assert url == "http://127.0.0.1:11434/v1/chat/completions"
    assert "Authorization" not in headers
    assert body["model"] == "qwen2.5" and body["response_format"] == {"type": "json_object"}
    assert body["messages"][0] == {"role": "system", "content": "sys"}
    assert res1.parsed == {"answer": "ok", "n": 1} and res1.provenance == "ai_hypothesis"

    t2 = FakeTransport([openai_ok('{"answer": "auth"}')])
    s = load_settings({
        "AI_PROVIDER": "ollama",
        "OPENAI_COMPAT_BASE_URL": "https://llm.example.com/v1",
        "OPENAI_COMPAT_MODEL": "llama3.3",
        "OPENAI_COMPAT_API_KEY": "secret-compat-key",
    })
    p2 = get_provider(s, transport=t2)
    assert isinstance(p2, OllamaProvider)
    res2 = p2.complete(CompletionRequest("hello", schema=SCHEMA))
    assert t2.calls[0][0] == "https://llm.example.com/v1/chat/completions"
    assert t2.calls[0][1]["Authorization"] == "Bearer secret-compat-key"
    assert res2.parsed == {"answer": "auth"}

    st = provider_status(s)
    assert "secret-compat-key" not in json.dumps(st)
    entry = next(x for x in st if x["name"] == "ollama")
    assert entry["configured"] is True and entry["default"] is True and entry["model"] == "llama3.3"


def test_ollama_loopback_http_end_to_end():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from ai_providers.ollama import OllamaProvider

    seen = []

    class MockHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(n).decode("utf-8"))
            seen.append((self.path, self.headers.get("Authorization"), payload))
            resp = json.dumps({"choices": [{"message": {"content": '{"answer": "local-ok", "n": 4}'}}],
                               "usage": {"prompt_tokens": 9, "completion_tokens": 5}}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

    srv = HTTPServer(("127.0.0.1", 0), MockHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        port = srv.server_address[1]
        p = OllamaProvider(base_url=f"http://127.0.0.1:{port}", model="llama3.1", sleep=lambda s: None)
        res = p.complete(CompletionRequest("ping", schema=SCHEMA))
        assert res.parsed == {"answer": "local-ok", "n": 4}
        assert seen[0][0] == "/v1/chat/completions"
        assert seen[0][1] is None
        assert seen[0][2]["model"] == "llama3.1"
    finally:
        srv.shutdown()
        srv.server_close()

