import json
import logging
from collections.abc import Callable

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """The configured language-model provider failed."""


def run_tool_loop(
    *,
    system: str,
    user: str,
    tools: list[dict],
    executor: Callable[[str, dict], dict],
    max_rounds: int = 4,
) -> str | None:
    """Run a tool-calling chat completion.

    Returns None when no provider is configured so the caller can answer
    from tool results directly. Raises LLMError on provider failures.
    """
    settings = get_settings()
    if not settings.LLM_API_KEY:
        return None

    messages: list[dict] = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    url = settings.LLM_API_BASE.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {settings.LLM_API_KEY}"}

    for _ in range(max_rounds):
        try:
            response = httpx.post(
                url,
                headers=headers,
                json={
                    "model": settings.LLM_MODEL,
                    "messages": messages,
                    "tools": tools,
                    "temperature": 0,
                },
                timeout=settings.LLM_TIMEOUT_SECONDS,
            )
        except httpx.HTTPError as exc:
            logger.warning("LLM request failed error=%s", exc.__class__.__name__)
            raise LLMError("Language model provider is unavailable") from exc
        if response.status_code >= 400:
            logger.warning("LLM provider status=%s", response.status_code)
            raise LLMError("Language model provider is unavailable")
        try:
            message = response.json()["choices"][0]["message"]
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError("Language model provider returned an invalid response") from exc

        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            content = message.get("content")
            return content if isinstance(content, str) else None

        messages.append(message)
        for call in tool_calls:
            function = call.get("function") or {}
            name = function.get("name") or ""
            raw_args = function.get("arguments") or "{}"
            try:
                arguments = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            result = executor(name, arguments)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id"),
                    "content": json.dumps(result, default=str),
                }
            )
    return None
