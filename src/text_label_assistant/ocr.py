from __future__ import annotations

from typing import Any

from .local_api import chat_completion

OCR_SYSTEM_PROMPT = (
    "你是一个文字识别助手。请仔细识别图片中的所有文字内容，"
    "按原文顺序输出，保持原始排版格式。只输出识别到的文字，不要添加解释。"
)


def recognize_from_screenshot(
    config: dict[str, Any],
    screenshot_b64: str,
    instruction: str = "",
) -> str:
    text_prompt = (
        f"请识别并提取这张图片中的所有文字内容。{instruction}"
        if instruction
        else "请识别并提取这张图片中的所有文字内容，按原文顺序输出，保持原始排版格式。"
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": OCR_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": text_prompt},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{screenshot_b64}"},
                },
            ],
        },
    ]

    return chat_completion(config, messages)
