"""Connections to the AI model that writes CivicPathAI's explanations.

Two options, chosen in .env:
- CENT IoT Portal (CENT_API_KEY): Claude Haiku through the iSchool portal's
  Azure AI Foundry endpoint. Free for SU students, 250 requests a day, and
  each request can hold only about 4,000 tokens.
- Anthropic API (ANTHROPIC_API_KEY): Claude Opus directly, with no size limit
  that matters here and guaranteed answer formats. Pay-as-you-go.

Both return answers as Python dicts that match the schema they were given.
"""
from __future__ import annotations

import json
import os
import re

import requests


class LLMError(Exception):
    pass


def make_llm():
    provider = os.environ.get("AI_PROVIDER", "").lower()
    if not provider:
        provider = "cent" if os.environ.get("CENT_API_KEY") else "anthropic"
    if provider == "cent":
        return CentLLM()
    if provider == "anthropic":
        return AnthropicLLM()
    raise LLMError(f"AI_PROVIDER must be 'cent' or 'anthropic', not '{provider}'.")


def conform(value, schema: dict):
    """Coerces a model's answer into the shape `schema` describes.

    Missing fields get empty defaults, unknown fields are dropped, and enum
    values the schema doesn't allow are removed (so a made-up bill ID never
    gets through).
    """
    kind = schema.get("type")
    if kind == "object":
        value = value if isinstance(value, dict) else {}
        return {key: conform(value.get(key), sub) for key, sub in schema["properties"].items()}
    if kind == "array":
        items = value if isinstance(value, list) else []
        out = [conform(item, schema["items"]) for item in items]
        return [item for item in out if item is not None]
    if "enum" in schema and value not in schema["enum"]:
        return None
    if kind == "string":
        return value if isinstance(value, str) else ("" if value is None else str(value))
    if kind == "boolean":
        return value if isinstance(value, bool) else str(value).lower() == "true"
    if kind == "integer":
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    return value


def _drop_none_objects(value, schema: dict):
    """An object whose enum field was rejected is removed from its list."""
    if schema.get("type") == "array" and schema["items"].get("type") == "object":
        enum_keys = [k for k, s in schema["items"]["properties"].items() if "enum" in s]
        return [v for v in value if all(v.get(k) is not None for k in enum_keys)]
    if schema.get("type") == "object":
        return {k: _drop_none_objects(v, schema["properties"][k]) for k, v in value.items()}
    return value


def _skeleton(schema: dict):
    """A compact example of the expected JSON, with each field's description in place."""
    kind = schema.get("type")
    if kind == "object":
        return {key: _skeleton(sub) for key, sub in schema["properties"].items()}
    if kind == "array":
        item = _skeleton(schema["items"])
        return [item] if not schema.get("description") else [item, f"({schema['description']})"]
    hint = schema.get("description", kind)
    if "enum" in schema:
        hint = f"one of {schema['enum']}"
    return f"<{kind}: {hint}>"


def _extract_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object found")
    return json.loads(text[start : end + 1])


class CentLLM:
    """Claude Haiku through the CENT IoT Portal (portal.app.cent-su.org)."""

    BASE_URL = "https://portal.app.cent-su.org"
    # The portal allows about 4,000 tokens (4 characters each) per request.
    max_input_chars = 14_000

    def __init__(self):
        # Spaces, line breaks or quote marks picked up when pasting the key are removed.
        self.api_key = (os.environ.get("CENT_API_KEY") or "").strip().strip("\"'").strip()
        if not self.api_key:
            raise LLMError("CENT_API_KEY is not set. See README.md.")
        # Claude first. The portal lists it but sometimes answers "currently not supported";
        # then CivicPathAI switches to the portal's main GPT model for the rest of the session.
        self.model = os.environ.get("CENT_MODEL", "claude-haiku-5-5")
        self.fallback_model = os.environ.get("CENT_FALLBACK_MODEL", "gpt-6-luna")
        self.session = requests.Session()

    def _post(self, messages: list[dict], cache: bool) -> str:
        try:
            resp = self.session.post(
                f"{self.BASE_URL}/api/azure/foundry/chat/completions",
                params={
                    "model": self.model,
                    "max_tokens": 4000,
                    "reasoning_effort": "low",
                    "cache": str(cache).lower(),
                },
                headers={"X-API-KEY": self.api_key},
                json=messages,
                timeout=120,
            )
        except requests.RequestException as e:
            raise LLMError(f"Could not reach the CENT portal: {e.__class__.__name__}") from e
        if resp.status_code in (401, 403):
            # Shown only in the server log, never on the page: helps spot a mis-pasted key.
            print(f"CENT portal rejected the key ({resp.status_code}). Key length: {len(self.api_key)} characters.")
            try:
                reason = resp.json().get("error", "")
            except ValueError:
                reason = ""
            raise LLMError(
                "The CENT portal rejected the API key"
                + (f" ({reason})" if reason else "")
                + ". Check CENT_API_KEY in .env, or in Secrets on Streamlit Cloud."
            )
        if resp.status_code == 429:
            raise LLMError("Today's 250-request limit on the CENT portal is used up. It resets tomorrow.")
        if (
            resp.status_code == 404
            and "not supported" in resp.text
            and self.fallback_model
            and self.model != self.fallback_model
        ):
            print(f"CENT portal: {self.model} isn't available right now, using {self.fallback_model}.")
            self.model = self.fallback_model
            return self._post(messages, cache)
        if resp.status_code == 413:
            raise LLMError("This request was too long for the CENT portal.")
        if not resp.ok:
            raise LLMError(f"The CENT portal returned an error ({resp.status_code}): {resp.text[:200]}")

        try:
            data = resp.json()
        except ValueError:
            return resp.text
        if isinstance(data, str):
            return data
        if isinstance(data, dict):
            if data.get("choices"):  # OpenAI-style response
                return data["choices"][0].get("message", {}).get("content") or ""
            for key in ("response", "content", "text", "message", "answer"):
                if isinstance(data.get(key), str):
                    return data[key]
        return json.dumps(data)

    def ask(self, system: str, prompt: str, schema: dict, effort: str) -> dict:
        system = (
            f"{system}\n\nReply with only a JSON object in exactly this shape, with no other text "
            f"and no code fences. Replace each <...> with your answer:\n"
            f"{json.dumps(_skeleton(schema), ensure_ascii=False)}"
        )
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        # A cached answer that can't be read is retried once, fresh.
        for cache in (True, False):
            text = self._post(messages, cache)
            try:
                answer = _extract_json(text)
            except ValueError:
                continue
            return _drop_none_objects(conform(answer, schema), schema)
        raise LLMError("The AI returned an answer CivicPathAI couldn't read. Try again.")


class AnthropicLLM:
    """Claude Opus through the Anthropic API."""

    MODEL = "claude-opus-5-5"
    max_input_chars = None  # Bills fit; congress.py already caps very long text.

    def __init__(self):
        import anthropic

        self.anthropic = anthropic
        self.client = anthropic.Anthropic()

    def ask(self, system: str, prompt: str, schema: dict, effort: str) -> dict:
        anthropic = self.anthropic
        try:
            response = self.client.beta.messages.create(
                model=self.MODEL,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={
                    "effort": effort,
                    "format": {"type": "json_schema", "schema": schema},
                },
                # If a safety check declines, retry on Anthropic's recommended fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as e:
            raise LLMError("The Claude API key is missing or invalid. See README.md.") from e
        except anthropic.RateLimitError as e:
            raise LLMError("Too many requests to Claude right now. Try again in a minute.") from e
        except anthropic.BadRequestError as e:
            raise LLMError(f"Claude could not process this request: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude API error ({e.status_code}). Try again later.") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("Could not reach the Claude API. Check your internet connection.") from e

        if response.stop_reason == "refusal":
            raise LLMError("CivicPathAI could not answer this. Try rewording your question.")
        if response.stop_reason == "max_tokens":
            raise LLMError("The answer was cut off. Try again.")

        text = "".join(block.text for block in response.content if block.type == "text")
        try:
            return conform(json.loads(text), schema)
        except json.JSONDecodeError as e:
            raise LLMError("Claude returned an unreadable response. Try again.") from e
