"""Small wrapper around Gemini so every agent calls it the same way.

If GEMINI_API_KEY is not set, ``generate`` returns None and callers fall back
to a non-LLM answer. That keeps tests and offline demos working.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-3.5-flash-lite"


def model_name() -> str:
    return os.getenv("GEMINI_MODEL", DEFAULT_MODEL)


def generate(prompt: str, system: str | None = None, max_output_tokens: int = 800) -> str | None:
    if not os.getenv("GEMINI_API_KEY"):
        return None
    try:
        from google import genai
        from google.genai import types

        client = genai.Client()  # reads GEMINI_API_KEY
        resp = client.models.generate_content(
            model=model_name(),
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=0.4,
                max_output_tokens=max_output_tokens,
            ),
        )
        return resp.text
    except Exception as exc:  # network, quota, safety block...
        log.warning("Gemini call failed, using fallback: %s", exc)
        return None


def generate_json(prompt: str, schema, system: str | None = None, max_output_tokens: int = 2000):
    """Ask Gemini for JSON matching ``schema`` (a pydantic model or list[...]).

    Returns the validated object, or None when there is no key, the call
    fails, or the answer does not match the schema.
    """
    if not os.getenv("GEMINI_API_KEY"):
        return None
    try:
        from google import genai
        from google.genai import types
        from pydantic import TypeAdapter

        client = genai.Client()
        resp = client.models.generate_content(
            model=model_name(),
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=0.2,
                max_output_tokens=max_output_tokens,
                response_mime_type="application/json",
                response_schema=schema,
            ),
        )
        return TypeAdapter(schema).validate_json(resp.text)
    except Exception as exc:
        log.warning("Gemini JSON call failed, using fallback: %s", exc)
        return None


def has_key() -> bool:
    return bool(os.getenv("GEMINI_API_KEY"))
