"""ADR-243: OpenRouter, one key that reaches many models (Claude, Gemini, Perplexity...).

OpenRouter speaks the OpenAI Chat Completions API, so this reuses the `openai` SDK with
base_url https://openrouter.ai/api/v1 and OPENROUTER_API_KEY.

Sources (read 2026-12-17):
- https://openrouter.ai/pricing.md: inference "billed at the provider's list price" (no
  markup); a 5.5% fee when buying credits (Standard). Free `:free` models: 20 requests a
  minute, 50 a day, 1,000 a day once $10 of credits were ever bought.
- https://openrouter.ai/docs/guides/routing/model-fallbacks.md: send a `models` list; if
  the first errors OpenRouter tries the next; you pay for the model that answered, named in
  the response's `model`.
- https://openrouter.ai/blog/tutorials/image-generation-models/: POST /api/v1/images with
  {model, prompt}; the picture comes back base64 in data[0].b64_json with media_type.

Cost: OpenRouter's own figure (`usage.cost`, asked for with usage.include) when it sends
one, else tokens x the list prices in jobs.PRICES. Not yet run against the live API (no
key is set and this workspace can't reach openrouter.ai); tested with a fake transport.
"""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass, field

import httpx
import openai

from .base import ModelRefused, ModelRequest, ModelRequestInvalid, ModelResponse, cost_micros

BASE_URL = "https://openrouter.ai/api/v1"
KEY_ENV = "OPENROUTER_API_KEY"


def _usd_micros(v) -> int | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(round(f * 1_000_000)) if f >= 0 else None


@dataclass
class ImageResult:
    data: bytes
    media_type: str
    model: str
    cost_usd_micros: int
    notes: list[str] = field(default_factory=list)


class OpenRouterProvider:
    name = "openrouter"

    def __init__(self, client: openai.OpenAI | None = None,
                 http: httpx.Client | None = None, max_retries: int = 1):
        self._client = client
        self._http = http
        self._max_retries = max_retries
        # set by the router per call: the models to try after the first one
        self.default_model = None

    @staticmethod
    def key() -> str:
        return os.environ.get(KEY_ENV, "").strip()

    def available(self) -> bool:
        return self._client is not None or bool(self.key())

    @property
    def client(self) -> openai.OpenAI:
        if self._client is None:
            self._client = openai.OpenAI(base_url=BASE_URL, api_key=self.key(),
                                         max_retries=self._max_retries)
        return self._client

    def complete(self, req: ModelRequest, model: str,
                 fallbacks: list[str] | None = None) -> ModelResponse:
        from .jobs import price_for

        if req.attachments:  # ADR-206: never let a text lane "see" photos it never got
            raise ModelRequestInvalid("this model lane doesn't take photos or PDFs")
        extra: dict = {"usage": {"include": True}}
        rest = [m for m in (fallbacks or []) if m and m != model]
        if rest:
            extra["models"] = [model, *rest]
        if req.effort in ("high", "xhigh", "max"):
            extra["reasoning"] = {"effort": "high"}
        kwargs: dict = {
            "model": model,
            "messages": [{"role": "system", "content": req.system},
                         {"role": "user", "content": req.user}],
            "max_completion_tokens": req.max_tokens,
            "extra_body": extra,
        }
        if req.json_schema is not None:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "result", "schema": req.json_schema, "strict": True},
            }
        try:
            resp = self.client.chat.completions.create(**kwargs)
        except openai.RateLimitError:
            raise
        except openai.APIStatusError as e:
            if e.status_code >= 500 or e.status_code in (402, 408):
                raise  # out of credits / timeout: let the worker fall back to Claude direct
            raise ModelRequestInvalid(f"openrouter {e.status_code}: {e.message}") from None
        choice = resp.choices[0]
        msg = choice.message
        if getattr(msg, "refusal", None):
            raise ModelRefused(f"model declined the request: {msg.refusal}")
        text = msg.content or ""
        if req.json_schema is not None:
            json.loads(text)
        used = resp.model or model
        usage = resp.usage
        in_tok = getattr(usage, "prompt_tokens", 0) or 0
        out_tok = getattr(usage, "completion_tokens", 0) or 0
        notes: list[str] = []
        reported = _usd_micros(getattr(usage, "cost", None)) if usage is not None else None
        if reported is None and usage is not None and getattr(usage, "model_extra", None):
            reported = _usd_micros(usage.model_extra.get("cost"))
        if reported is not None:
            cost = reported
            notes.append("cost as reported by OpenRouter")
        else:
            p = price_for(used)
            est = cost_micros(used, in_tok, out_tok, {used: p}) if p else None
            cost = est or 0
            notes.append("cost from list prices" if est is not None
                         else f"no price on file for {used}; cost recorded as 0")
        if used != model:
            notes.append(f"{model} failed; OpenRouter answered with {used}")
        return ModelResponse(
            text=text, provider=self.name, model=used, mode="live",
            input_tokens=in_tok, output_tokens=out_tok, cost_usd_micros=cost,
            stop_reason=choice.finish_reason, request_id=getattr(resp, "id", None),
            notes=notes,
        )

    def image(self, prompt: str, model: str) -> ImageResult:
        """One picture from an image model (default: Nano Banana, google/gemini-2.5-flash-image)."""
        from .jobs import IMAGE_PRICE_USD

        if not prompt.strip():
            raise ModelRequestInvalid("an image needs a description")
        http = self._http or httpx.Client(timeout=120)
        try:
            r = http.post(f"{BASE_URL}/images", json={"model": model, "prompt": prompt},
                          headers={"Authorization": f"Bearer {self.key()}"})
        finally:
            if self._http is None:
                http.close()
        if r.status_code >= 500 or r.status_code in (402, 408, 429):
            raise RuntimeError(f"openrouter images {r.status_code}")
        if r.status_code >= 400:
            raise ModelRequestInvalid(f"openrouter images {r.status_code}: {r.text[:300]}")
        body = r.json()
        item = (body.get("data") or [{}])[0]
        if not item.get("b64_json"):
            raise ModelRequestInvalid("openrouter sent no picture back")
        notes = []
        cost = _usd_micros((body.get("usage") or {}).get("cost"))
        if cost is None:
            price = IMAGE_PRICE_USD.get(model)
            cost = int(round(price * 1_000_000)) if price is not None else 0
            notes.append("cost from list price per picture" if price is not None
                         else f"no price on file for {model}; cost recorded as 0")
        return ImageResult(data=base64.b64decode(item["b64_json"]),
                           media_type=item.get("media_type") or "image/png",
                           model=body.get("model") or model, cost_usd_micros=cost,
                           notes=notes)
