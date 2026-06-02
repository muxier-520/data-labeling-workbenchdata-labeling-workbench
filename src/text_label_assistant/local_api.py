from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": False,
    "base_url": "http://127.0.0.1:11434/v1",
    "api_key": "",
    "model": "qwen2.5:7b",
    "provider": "ollama",
    "protocol": "openai",
    "system_prompt": "你是严谨的数据标注预标注员，服务对象是人工标注员。你只做客观、可复核、可落证据的标注建议；证据不足时标为需人工复核，不要臆测。必须输出合法 JSON，不要输出 Markdown。",
    "timeout": 90,
    "temperature": 0.1,
    "max_tokens": 1600,
}


def load_local_api_config(path: str | Path) -> dict[str, Any]:
    config_path = Path(path)
    if not config_path.exists():
        save_local_api_config(config_path, DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)
    with config_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return normalize_config({**DEFAULT_CONFIG, **data})


def save_local_api_config(path: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    config_path = Path(path)
    current = dict(DEFAULT_CONFIG)
    if config_path.exists():
        try:
            current = load_local_api_config(config_path)
        except Exception:
            current = dict(DEFAULT_CONFIG)

    merged = {**current, **payload}
    same_api_target = all(
        str(payload.get(key, current.get(key, ""))).rstrip("/") == str(current.get(key, "")).rstrip("/")
        for key in ("provider", "base_url", "protocol")
    )
    if (
        not payload.get("api_key")
        and current.get("api_key")
        and not payload.get("clear_api_key")
        and same_api_target
    ):
        merged["api_key"] = current["api_key"]
    elif not payload.get("api_key"):
        merged["api_key"] = ""
    if payload.get("clear_api_key"):
        merged["api_key"] = ""

    normalized = normalize_config(merged)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(normalized, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return normalized


def sanitize_config(config: dict[str, Any]) -> dict[str, Any]:
    return {
        "enabled": bool(config.get("enabled", False)),
        "base_url": str(config.get("base_url", "")),
        "model": str(config.get("model", "")),
        "provider": str(config.get("provider", "custom")),
        "protocol": str(config.get("protocol", "openai")),
        "system_prompt": str(config.get("system_prompt", "")),
        "timeout": int(config.get("timeout", DEFAULT_CONFIG["timeout"])),
        "temperature": float(config.get("temperature", DEFAULT_CONFIG["temperature"])),
        "max_tokens": int(config.get("max_tokens", DEFAULT_CONFIG["max_tokens"])),
        "has_api_key": bool(config.get("api_key")),
    }


def normalize_config(config: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(DEFAULT_CONFIG)
    normalized.update(config)
    normalized["enabled"] = bool(normalized.get("enabled", False))
    normalized["base_url"] = str(normalized.get("base_url") or DEFAULT_CONFIG["base_url"]).rstrip("/")

    # 优先使用环境变量中的 API Key（如果设置了的话）
    env_api_key = os.environ.get("TextLabelApiKEY") or os.environ.get("TextLabel_API_KEY", "")
    normalized["api_key"] = env_api_key or str(normalized.get("api_key") or "")

    normalized["model"] = str(normalized.get("model") or DEFAULT_CONFIG["model"])
    normalized["provider"] = str(normalized.get("provider") or "custom")
    normalized["protocol"] = str(normalized.get("protocol") or "openai")
    if normalized["protocol"] not in {"openai", "anthropic"}:
        normalized["protocol"] = "openai"
    normalized["system_prompt"] = str(normalized.get("system_prompt") or DEFAULT_CONFIG["system_prompt"])
    normalized["timeout"] = clamp_int(normalized.get("timeout"), 5, 600, DEFAULT_CONFIG["timeout"])
    normalized["max_tokens"] = clamp_int(normalized.get("max_tokens"), 128, 8192, DEFAULT_CONFIG["max_tokens"])
    normalized["temperature"] = clamp_float(
        normalized.get("temperature"),
        0.0,
        2.0,
        DEFAULT_CONFIG["temperature"],
    )
    return normalized


def chat_completion(config: dict[str, Any], messages: list[dict[str, Any]]) -> str:
    normalized = normalize_config(config)
    if normalized["protocol"] == "anthropic":
        return anthropic_messages_completion(normalized, messages)
    return openai_chat_completion(normalized, messages)


def openai_chat_completion(config: dict[str, Any], messages: list[dict[str, Any]]) -> str:
    normalized = normalize_config(config)
    endpoint = normalized["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": normalized["model"],
        "messages": messages,
        "temperature": normalized["temperature"],
        "max_tokens": normalized["max_tokens"],
        "stream": False,
    }
    if asks_for_json(messages):
        payload["response_format"] = {"type": "json_object"}

    try:
        response = post_json(endpoint, payload, normalized)
    except RuntimeError as exc:
        if "response_format" not in payload:
            raise
        payload.pop("response_format", None)
        response = post_json(endpoint, payload, normalized)
    try:
        return str(response["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"本地 API 返回格式不兼容：{response}") from exc


def anthropic_messages_completion(config: dict[str, Any], messages: list[dict[str, Any]]) -> str:
    normalized = normalize_config(config)
    base = normalized["base_url"].rstrip("/")
    endpoint = (base + "/messages") if base.endswith("/v1") else (base + "/v1/messages")
    system_parts: list[str] = []
    formatted_messages: list[dict[str, Any]] = []

    for message in messages:
        role = message.get("role", "user")
        content = message.get("content", "")
        if role == "system":
            system_parts.append(str(content) if not isinstance(content, str) else content)
        elif role == "assistant":
            formatted_messages.append({"role": "assistant", "content": content})
        else:
            formatted_messages.append({"role": "user", "content": content})

    payload = {
        "model": normalized["model"],
        "messages": formatted_messages,
        "system": "\n\n".join(system_parts),
        "temperature": normalized["temperature"],
        "max_tokens": normalized["max_tokens"],
        "stream": False,
    }
    response = post_json(endpoint, payload, normalized)
    try:
        content = response["content"]
        if isinstance(content, list):
            return "".join(str(item.get("text", "")) for item in content if isinstance(item, dict))
        return str(content)
    except (KeyError, TypeError) as exc:
        raise RuntimeError(f"Anthropic 兼容 API 返回格式不兼容：{response}") from exc


def test_local_api(config: dict[str, Any]) -> dict[str, Any]:
    content = chat_completion(
        config,
        [
            {"role": "system", "content": "你是一个接口连通性测试助手。"},
            {"role": "user", "content": "只回复 OK。"},
        ],
    )
    return {
        "ok": True,
        "model": normalize_config(config)["model"],
        "preview": content.strip()[:200],
    }


def post_json(endpoint: str, payload: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if config.get("api_key"):
        if config.get("protocol") == "anthropic":
            headers["x-api-key"] = str(config["api_key"])
            headers["anthropic-version"] = "2023-06-01"
        headers["Authorization"] = f"Bearer {config['api_key']}"
    elif config.get("protocol") == "anthropic":
        headers["anthropic-version"] = "2023-06-01"

    request = Request(endpoint, data=data, headers=headers, method="POST")
    try:
        with urlopen(request, timeout=int(config.get("timeout", DEFAULT_CONFIG["timeout"]))) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw)
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"本地 API HTTP {exc.code}：{body[:500]}") from exc
    except URLError as exc:
        raise RuntimeError(f"无法连接本地 API：{exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError("本地 API 请求超时") from exc


def _extract_text_from_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return " ".join(parts)
    return str(content)


def asks_for_json(messages: list[dict[str, Any]]) -> bool:
    joined = "\n".join(_extract_text_from_content(message.get("content", "")) for message in messages).lower()
    return "json" in joined or ("只输出" in joined and "{" in joined)


def clamp_int(value: Any, minimum: int, maximum: int, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(maximum, parsed))


def clamp_float(value: Any, minimum: float, maximum: float, default: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(maximum, parsed))
