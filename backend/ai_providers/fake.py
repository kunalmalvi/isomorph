"""Deterministic FAKE provider for testing the AI perception plumbing. It is not an AI and is never selectable
through settings or the factory.

Its default answer is derived from the rule based perception of the same text, so any score it earns says
nothing about a language model. Measurement code must label results from this provider as plumbing tests.
"""
from __future__ import annotations

import json
from typing import Callable, Optional

from .base import CompletionRequest, CompletionResult, Provider, ProviderError

FAKE_PROVENANCE = "test_fake"


class FakeProvider(Provider):
    name = "fake"
    provenance = FAKE_PROVENANCE
    model = "fake-deterministic-v1"

    def __init__(self, responder: Optional[Callable[[str], object]] = None, error: Optional[ProviderError] = None,
                 tokens_per_call: int = 10):
        super().__init__()
        self.responder = responder
        self.error = error
        self.tokens_per_call = tokens_per_call
        self.calls = []

    @staticmethod
    def text_of(req: CompletionRequest) -> str:
        marker = "problem_text_json: "
        line = next(x for x in req.prompt.splitlines() if x.startswith(marker))
        return json.loads(line[len(marker):])

    def complete(self, req: CompletionRequest) -> CompletionResult:
        self.calls.append(req)
        if self.error is not None:
            self.usage.record_failure(1)
            raise self.error
        text = self.text_of(req)
        parsed = self.responder(text) if self.responder else self._from_rules(text)
        usage = {"prompt_tokens": self.tokens_per_call, "completion_tokens": self.tokens_per_call}
        self.usage.record_success(usage, 1)
        return CompletionResult(json.dumps(parsed), parsed, self.name, self.model, self.provenance, usage, 1)

    @staticmethod
    def _from_rules(text: str) -> dict:
        from intelligence.perception import perceive_text
        g = perceive_text(text, "fake").problem.graph
        ents = [{"label": n.span or n.label, "role": n.role or "unknown", "confidence": "low"}
                for n in g.nodes if n.kind == "entity" and (n.span or n.label) and (n.span or n.label).lower() in text.lower()]
        seen, uniq = set(), []
        for e in ents:
            if e["label"].lower() not in seen:
                seen.add(e["label"].lower())
                uniq.append(e)
        return {"entities": uniq, "relations": [], "constraints": []}
