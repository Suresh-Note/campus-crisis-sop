"""Groq adapter for schema-constrained agent decisions."""

import os
from pathlib import Path

from dotenv import dotenv_values
from groq import APIError, APITimeoutError, Groq
from pydantic import BaseModel

from .base import messages


class ProviderTimeoutError(RuntimeError):
    """The provider exhausted its request retries."""


class GroqProvider:
    def __init__(self, env_path: Path):
        config = {**dotenv_values(env_path), **os.environ}
        if not config.get("GROQ_API_KEY"):
            raise ValueError("Set GROQ_API_KEY for the Groq provider.")
        self.model = config.get("GROQ_MODEL") or "openai/gpt-oss-120b"
        self.client = Groq(
            api_key=config["GROQ_API_KEY"],
            base_url="https://api.groq.com",
            timeout=45,
            max_retries=1,
        )

    def decide(self, role: str, context: dict, schema: type[BaseModel]) -> dict:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                temperature=0,
                messages=messages(role, context),
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": role, "strict": True, "schema": schema.model_json_schema()},
                },
            )
        except APITimeoutError:
            raise ProviderTimeoutError(f"Groq {role} timed out after request retries.") from None
        except APIError as error:
            status = getattr(error, "status_code", None) or type(error).__name__
            raise RuntimeError(f"Groq {role} request failed ({status}).") from None
        if not response.choices:
            raise RuntimeError(f"Groq returned no choices for {role}.")
        choice = response.choices[0]
        if choice.finish_reason != "stop" or not choice.message or not choice.message.content:
            raise RuntimeError(f"Groq returned an incomplete {role} decision.")
        return schema.model_validate_json(choice.message.content).model_dump()
