"""Hosted models on build.nvidia.com, reached through its OpenAI-compatible API."""

from typing import Any, Literal, Protocol

from openai import OpenAI

from app.config import Settings

type Vector = list[float]


class Models(Protocol):
    """What the pipeline needs from the models. Tests use a fake one."""

    def embed(self, texts: list[str], kind: Literal["query", "passage"]) -> list[Vector]: ...

    def ask(self, system_prompt: str, user_prompt: str, schema: dict[str, Any]) -> str: ...


class NvidiaModels:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = OpenAI(
            base_url=settings.nvidia_base_url,
            # The client rejects an empty key when it is created. A missing key should
            # show up as a failed call, so that the service falls back to human review.
            api_key=settings.nvidia_api_key.get_secret_value() or "missing",
            timeout=settings.model_timeout_s,
            max_retries=1,
        )

    def embed(self, texts: list[str], kind: Literal["query", "passage"]) -> list[Vector]:
        response = self._client.embeddings.create(
            model=self._settings.embedding_model,
            input=texts,
            encoding_format="float",
            extra_body={"input_type": kind},
        )
        return [item.embedding for item in response.data]

    def ask(self, system_prompt: str, user_prompt: str, schema: dict[str, Any]) -> str:
        """Return the model's answer as JSON. An empty answer is returned as an empty string."""
        response = self._client.chat.completions.create(
            model=self._settings.chat_model,
            temperature=0,
            max_tokens=400,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "triage", "schema": schema, "strict": True},
            },
            # Reasoning takes over ten seconds and can use up all the output tokens.
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
        return response.choices[0].message.content or ""
