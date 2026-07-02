from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any
from urllib import error, request

from .telegram_adapter import call_telegram_bot_api


OPENAI_CHAT_COMPLETIONS_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
OPENAI_SYSTEM_PROMPT = (
    "Ты аналитик системы HermesOps. Твоя единственная задача - проанализировать "
    "диалог с пользователем и вытащить структурированные данные для создания заявки. "
    "Будь максимально объективен, убирай спам и воду."
)
_TICKET_FIELDS = frozenset({"client_name", "contact", "intent", "priority", "summary"})
_PRIORITIES = frozenset({"Low", "Medium", "High"})
OpenAITransport = Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]]


def openai_config_from_env(env: dict[str, str] | None = None) -> dict[str, str]:
    source = os.environ if env is None else env
    api_key = source.get("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY is required")
    return {"api_key": api_key}


def lead_ticket_json_schema() -> dict[str, Any]:
    return {
        "name": "lead_ticket_schema",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "client_name": {
                    "type": "string",
                    "description": "Имя или никнейм клиента. Если неизвестно: 'Не указано'.",
                },
                "contact": {
                    "type": "string",
                    "description": "Контактные данные: телефон, email или username. Если неизвестно: 'Не указано'.",
                },
                "intent": {
                    "type": "string",
                    "description": "Суть запроса, строго до 5 слов.",
                },
                "priority": {
                    "type": "string",
                    "enum": ["Low", "Medium", "High"],
                    "description": "Приоритет задачи.",
                },
                "summary": {
                    "type": "string",
                    "description": "Лаконичное резюме сути обращения в 1-2 предложениях.",
                },
            },
            "required": ["client_name", "contact", "intent", "priority", "summary"],
            "additionalProperties": False,
        },
    }


def generate_lead_ticket(
    conversation_history: list[dict[str, str]],
    *,
    config: dict[str, str],
    model: str = DEFAULT_OPENAI_MODEL,
    transport: OpenAITransport | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    body = build_lead_ticket_request(conversation_history, model=model)
    response = call_openai_chat_completions(body, config=config, transport=transport, timeout=timeout)
    content = _extract_message_content(response)
    try:
        ticket = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ValueError("openai_structured_output_invalid_json") from exc
    return _validate_lead_ticket(ticket)


def build_lead_ticket_request(conversation_history: list[dict[str, str]], *, model: str) -> dict[str, Any]:
    if not isinstance(model, str) or not model:
        raise ValueError("openai_model_required")
    messages = [{"role": "system", "content": OPENAI_SYSTEM_PROMPT}]
    messages.extend(_validate_conversation_history(conversation_history))
    return {
        "model": model,
        "messages": messages,
        "response_format": {
            "type": "json_schema",
            "json_schema": lead_ticket_json_schema(),
        },
        "temperature": 0.1,
    }


def call_openai_chat_completions(
    body: dict[str, Any],
    *,
    config: dict[str, str],
    transport: OpenAITransport | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    api_key = _require_openai_api_key(config)
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    sender = _openai_json_transport if transport is None else transport
    response = sender(OPENAI_CHAT_COMPLETIONS_URL, body, headers, timeout)
    if not isinstance(response, dict):
        raise ValueError("openai_api_response_invalid")
    return response


def run_lead_processing_pipeline(
    chat_history: list[dict[str, str]],
    *,
    target_chat_id: int,
    openai_config: dict[str, str],
    telegram_config: dict[str, str],
    openai_transport: OpenAITransport | None = None,
    telegram_transport: Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]] | None = None,
    model: str = DEFAULT_OPENAI_MODEL,
    timeout: float = 10.0,
) -> dict[str, Any]:
    if not isinstance(target_chat_id, int):
        raise ValueError("telegram_target_chat_id_required")
    ticket = generate_lead_ticket(
        chat_history,
        config=openai_config,
        model=model,
        transport=openai_transport,
        timeout=timeout,
    )
    telegram_response = call_telegram_bot_api(
        "sendMessage",
        {
            "chat_id": target_chat_id,
            "text": render_lead_ticket_message(ticket),
        },
        config=telegram_config,
        transport=telegram_transport,
        timeout=timeout,
    )
    return {
        "message": "lead_ticket_sent",
        "ticket": ticket,
        "telegram_response": telegram_response,
    }


def render_lead_ticket_message(ticket: dict[str, Any]) -> str:
    valid = _validate_lead_ticket(ticket)
    badge = {
        "High": "[HIGH]",
        "Medium": "[MEDIUM]",
        "Low": "[LOW]",
    }[valid["priority"]]
    return "\n".join(
        [
            f"{badge} Заявка: {valid['intent']}",
            f"Клиент: {valid['client_name']}",
            f"Контакт: {valid['contact']}",
            f"Приоритет: {valid['priority']}",
            f"Суть обращения: {valid['summary']}",
        ]
    )


def _validate_conversation_history(conversation_history: list[dict[str, str]]) -> list[dict[str, str]]:
    if not isinstance(conversation_history, list):
        raise ValueError("openai_conversation_history_invalid")
    validated = []
    for message in conversation_history:
        if not isinstance(message, dict):
            raise ValueError("openai_conversation_message_invalid")
        role = message.get("role")
        content = message.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            raise ValueError("openai_conversation_message_invalid")
        validated.append({"role": role, "content": content})
    return validated


def _validate_lead_ticket(ticket: Any) -> dict[str, Any]:
    if not isinstance(ticket, dict):
        raise ValueError("openai_lead_ticket_invalid")
    missing = _TICKET_FIELDS.difference(ticket)
    if missing:
        raise ValueError("openai_lead_ticket_field_required")
    extra = set(ticket).difference(_TICKET_FIELDS)
    if extra:
        raise ValueError("openai_lead_ticket_field_unexpected")
    validated: dict[str, Any] = {}
    for field in ("client_name", "contact", "intent", "summary"):
        value = ticket[field]
        if not isinstance(value, str):
            raise ValueError("openai_lead_ticket_field_invalid")
        validated[field] = value
    priority = ticket["priority"]
    if priority not in _PRIORITIES:
        raise ValueError("openai_lead_ticket_priority_invalid")
    validated["priority"] = priority
    return validated


def _extract_message_content(response: dict[str, Any]) -> str:
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("openai_api_response_invalid") from exc
    if not isinstance(content, str):
        raise ValueError("openai_api_response_invalid")
    return content


def _openai_json_transport(
    url: str,
    body: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
) -> dict[str, Any]:
    payload = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    req = request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with request.urlopen(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        raise RuntimeError(f"OpenAI API Error ({exc.code}): {raw}") from exc
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("openai_api_response_invalid")
    return parsed


def _require_openai_api_key(config: dict[str, str]) -> str:
    api_key = config.get("api_key")
    if not isinstance(api_key, str) or not api_key:
        raise ValueError("OpenAI API key is required")
    return api_key
