from __future__ import annotations

import base64
from typing import Any, Callable

from playwright.sync_api import sync_playwright

from .automation import prepare_page
from .crawler import launch_browser, visible_text
from .evaluator import parse_json_object
from .local_api import chat_completion


TASK_TYPES = {
    "response_audit",
    "judgement_review",
    "instruction_dimensions",
    "translation_grammar",
    "semantic_text",
    "unknown",
}


def run_web_auto_flow(
    payload: dict[str, Any],
    *,
    api_config: dict[str, Any] | None,
    evaluate_task_rows: Callable[[str, list[Any], bool], list[dict[str, Any]]],
    analyze_semantic_text: Callable[[str], dict[str, Any]],
) -> dict[str, Any]:
    page_data = capture_page_text(payload)
    page_text = page_data["text"]
    screenshot_b64 = page_data.get("screenshot_b64", "")
    max_chars = clamp_int(payload.get("max_extract_chars"), 2000, 60000, 18000)
    clipped_text = page_text[:max_chars]

    detection = detect_web_task(clipped_text, api_config=api_config)
    task_type = str(detection.get("task_type") or "unknown")
    if task_type not in TASK_TYPES:
        task_type = "unknown"
        detection["task_type"] = task_type

    sample = detection.get("sample") if isinstance(detection.get("sample"), dict) else {}
    events = [
        {
            "sample_id": "page",
            "status": "crawled",
            "message": f"已抓取 {len(page_text)} 个字符，可见文本截取 {len(clipped_text)} 个字符用于识别。",
        },
        {
            "sample_id": "page",
            "status": "screenshot",
            "message": "已完成网页截图。" if screenshot_b64 else "未生成截图。",
        },
        {
            "sample_id": "page",
            "status": "task_detected",
            "task_type": task_type,
            "message": str(detection.get("final_explanation") or ""),
        },
    ]

    annotations: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    use_model_for_task = bool(api_config and api_config.get("enabled") and payload.get("use_local_api", False))

    if task_type in {"response_audit", "judgement_review", "instruction_dimensions", "translation_grammar"}:
        source_row = normalize_sample_for_task(task_type, sample, clipped_text)
        source_row.setdefault("sample_id", "page")
        annotations = evaluate_task_rows(task_type, [source_row], use_model_for_task)
        rows = [item["row"] for item in annotations if isinstance(item.get("row"), dict)]
        if not rows:
            events.append(
                {
                    "sample_id": "page",
                    "status": "needs_review",
                    "message": "已识别任务类型，但缺少必要字段，未生成任务评估结果。",
                }
            )
        else:
            events.append(
                {
                    "sample_id": "page",
                    "status": "analyzed",
                    "task_type": task_type,
                    "message": f"已提交到 {task_type} 模式并生成结构化标注结果。",
                }
            )
    elif task_type == "semantic_text":
        row = analyze_semantic_text(clipped_text)
        row.setdefault("sample_id", "page")
        row.setdefault("source", page_data["url"])
        rows = [row]
        events.append(
            {
                "sample_id": "page",
                "status": "semantic_analyzed",
                "task_type": "semantic_text",
                "message": "页面不是结构化标注样本，已输出普通网页文本的语义/情感分析。",
            }
        )
    else:
        row = analyze_semantic_text(clipped_text)
        row["task_type"] = "unknown"
        row["status"] = "待确认"
        row["needs_review"] = "是"
        row["model_suggestion"] = "未能从网页文本中稳定识别出标注任务，请人工确认页面内容或改用字段选择器。"
        rows = [row]
        events.append(
            {
                "sample_id": "page",
                "status": "unknown_task",
                "message": "未识别到明确任务类型，已回退为普通文本语义分析。",
            }
        )

    result = {
        "task_type": task_type,
        "page": {
            "url": page_data["url"],
            "title": page_data["title"],
            "text_length": len(page_text),
            "text_preview": clipped_text[:1200],
            "screenshot_b64": screenshot_b64,
        },
        "detection": detection,
        "annotations": annotations,
        "rows": rows,
        "events": events,
    }
    if screenshot_b64:
        for row in rows:
            row.setdefault("screenshot", screenshot_b64)
            row.setdefault("url", page_data["url"])
            row.setdefault("title", page_data["title"])
    if rows:
        first = rows[0]
        events.append(
            {
                "sample_id": "page",
                "status": "result_ready",
                "task_type": task_type,
                "message": build_result_summary(first),
            }
        )
    return result


def build_result_summary(row: dict[str, Any]) -> str:
    if row.get("human_final"):
        return f"最终结论：{row.get('human_final')}。"
    parts = []
    if row.get("semantic_label"):
        parts.append(f"语义标签：{row.get('semantic_label')}")
    if row.get("sentiment"):
        parts.append(f"情感：{row.get('sentiment')}")
    if row.get("intent"):
        parts.append(f"意图：{row.get('intent')}")
    if row.get("keywords"):
        parts.append(f"关键词：{row.get('keywords')}")
    return "；".join(parts) if parts else "结果已生成。"


def capture_page_text(payload: dict[str, Any]) -> dict[str, str]:
    url = str(payload.get("url") or "").strip()
    if not url:
        raise ValueError("请输入目标页面 URL")

    wait = clamp_float(payload.get("wait"), 0, 20, 1.0)
    wait_until = str(payload.get("wait_until") or "domcontentloaded")
    browser_channel = str(payload.get("browser_channel") or "auto")
    headful = bool(payload.get("headful", True))
    do_screenshot = bool(payload.get("screenshot", True))
    full_page_screenshot = bool(payload.get("full_page_screenshot", False))

    with sync_playwright() as p:
        browser = launch_browser(p, headful=headful, browser_channel=browser_channel)
        page = browser.new_page()
        try:
            page.goto(url, wait_until=wait_until, timeout=45000)
            prepare_page(page, payload, wait)
            screenshot_b64 = ""
            if do_screenshot:
                try:
                    image = page.screenshot(type="png", full_page=full_page_screenshot)
                    screenshot_b64 = base64.b64encode(image).decode("ascii")
                except Exception:
                    screenshot_b64 = ""
            return {
                "url": page.url,
                "title": page.title(),
                "text": collect_page_text(page),
                "screenshot_b64": screenshot_b64,
            }
        finally:
            browser.close()


def collect_page_text(page) -> str:
    chunks = []
    form_text = page.evaluate(
        """
        () => {
          const isVisible = (el) => {
            const style = window.getComputedStyle(el);
            const rect = el.getBoundingClientRect();
            return style.display !== 'none'
              && style.visibility !== 'hidden'
              && style.opacity !== '0'
              && rect.width > 0
              && rect.height > 0;
          };
          const labelFor = (el) => {
            if (el.id) {
              const label = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
              if (label) return label.innerText || label.textContent || '';
            }
            const wrapped = el.closest('label');
            if (wrapped) return wrapped.innerText || wrapped.textContent || '';
            const previous = el.previousElementSibling;
            return previous ? (previous.innerText || previous.textContent || '') : '';
          };
          return Array.from(document.querySelectorAll('textarea,input:not([type="hidden"]),select,[contenteditable="true"]'))
            .filter(isVisible)
            .map((el) => {
              const tag = el.tagName.toLowerCase();
              const label = labelFor(el).replace(/\\s+/g, ' ').trim();
              let value = '';
              if (tag === 'select') {
                value = el.selectedOptions?.[0]?.textContent || el.value || '';
              } else if (el.isContentEditable) {
                value = el.innerText || el.textContent || '';
              } else {
                value = el.value || el.getAttribute('value') || '';
              }
              value = String(value).replace(/\\s+/g, ' ').trim();
              if (!value) return '';
              return label ? `${label}\\n${value}` : value;
            })
            .filter(Boolean)
            .join('\\n\\n');
        }
        """
    )
    if form_text:
        chunks.append(str(form_text))
    chunks.append(visible_text(page))
    seen: set[str] = set()
    merged = []
    for chunk in "\n\n".join(chunks).splitlines():
        line = chunk.strip()
        if not line or line in seen:
            continue
        seen.add(line)
        merged.append(line)
    return "\n".join(merged)


def detect_web_task(page_text: str, api_config: dict[str, Any] | None) -> dict[str, Any]:
    if api_config and api_config.get("enabled"):
        try:
            model_text = chat_completion(api_config, build_web_task_detection_messages(page_text))
            detection = normalize_detection_payload(parse_json_object(model_text))
            detection["analysis_source"] = "local_api"
            detection["model_raw_preview"] = model_text[:1000]
            return detection
        except Exception as exc:
            fallback = heuristic_detect_web_task(page_text)
            fallback["analysis_source"] = "rules_fallback"
            fallback["model_error"] = str(exc)
            return fallback

    detection = heuristic_detect_web_task(page_text)
    detection["analysis_source"] = "rules"
    return detection


def build_web_task_detection_messages(page_text: str) -> list[dict[str, str]]:
    user = f"""
你要把网页可见文本转换成数据标注任务输入。

目标流程：
1. 判断网页文本中最像哪一种任务。
2. 抽取该任务所需字段。
3. 如果不是标注样本页，返回 semantic_text 或 unknown。

任务类型只能使用：
- response_audit：网页里有“指令 + 回复”，需要判断回复是否有客观错误。
- judgement_review：网页里有“指令 + 回复 + judgement/judgment”，需要评价 judgement 本身。
- instruction_dimensions：网页里只有一条待评价指令，需要做七维度评价。
- translation_grammar：网页里有“中文原文 + 英文译文”，需要判定语法/翻译错误。
- semantic_text：普通网页文本，只适合做语义、情感、关键词分析。
- unknown：网页文本不足或无法判断。

输出 JSON schema：
{{
  "task_type": "response_audit/judgement_review/instruction_dimensions/translation_grammar/semantic_text/unknown",
  "confidence": 0.0,
  "sample": {{
    "instruction": "抽取到的指令，可为空",
    "response": "抽取到的回复，可为空",
    "judgement": "抽取到的 judgement，可为空",
    "source_text": "中文原文，可为空",
    "translated_text": "英文译文，可为空"
  }},
  "evidence": ["为什么这样判断"],
  "final_explanation": "给标注员看的简短中文说明"
}}

只输出合法 JSON，不要 Markdown，不要代码块。
如果网页只是聊天产品首页、导航、营销文案或普通文章，不要硬判成标注任务。

【网页可见文本】
{page_text}
""".strip()
    return [
        {"role": "system", "content": "你是数据标注任务路由器。必须只输出合法 JSON。"},
        {"role": "user", "content": user},
    ]


def normalize_detection_payload(payload: dict[str, Any]) -> dict[str, Any]:
    task_type = str(payload.get("task_type") or "unknown")
    if task_type not in TASK_TYPES:
        task_type = "unknown"
    sample = payload.get("sample") if isinstance(payload.get("sample"), dict) else {}
    normalized_sample = {
        "instruction": str(sample.get("instruction") or ""),
        "response": str(sample.get("response") or ""),
        "judgement": str(sample.get("judgement") or sample.get("judgment") or ""),
        "source_text": str(sample.get("source_text") or sample.get("source") or ""),
        "translated_text": str(sample.get("translated_text") or sample.get("translation") or ""),
    }
    confidence = payload.get("confidence", 0)
    try:
        confidence_value = float(confidence)
    except (TypeError, ValueError):
        confidence_value = 0.0
    evidence = payload.get("evidence")
    if not isinstance(evidence, list):
        evidence = [str(evidence)] if evidence else []
    return {
        "task_type": task_type,
        "confidence": max(0.0, min(1.0, confidence_value)),
        "sample": normalized_sample,
        "evidence": [str(item) for item in evidence if str(item).strip()],
        "final_explanation": str(payload.get("final_explanation") or ""),
    }


def heuristic_detect_web_task(page_text: str) -> dict[str, Any]:
    text = page_text.strip()
    sample = extract_labeled_fields(text)
    lower = text.lower()

    if sample.get("instruction") and sample.get("response") and sample.get("judgement"):
        task_type = "judgement_review"
        confidence = 0.86
    elif sample.get("source_text") and sample.get("translated_text"):
        task_type = "translation_grammar"
        confidence = 0.82
    elif sample.get("instruction") and sample.get("response"):
        task_type = "response_audit"
        confidence = 0.78
    elif sample.get("instruction") and has_instruction_dimension_signal(text):
        task_type = "instruction_dimensions"
        confidence = 0.72
    elif any(term in lower for term in ["instruction", "prompt", "指令", "任务要求"]):
        task_type = "instruction_dimensions"
        sample["instruction"] = sample.get("instruction") or text[:5000]
        confidence = 0.48
    elif len(text) >= 20:
        task_type = "semantic_text"
        confidence = 0.45
    else:
        task_type = "unknown"
        confidence = 0.0

    return {
        "task_type": task_type,
        "confidence": confidence,
        "sample": sample,
        "evidence": build_detection_evidence(task_type, sample),
        "final_explanation": f"规则识别为 {task_type}，置信度 {confidence:.2f}。",
    }


def extract_labeled_fields(text: str) -> dict[str, str]:
    fields = {
        "instruction": extract_between_labels(text, ["📥 指令", "指令", "Instruction", "Prompt"], ["💬 回复", "回复", "Response", "Answer", "Judgement", "Judgment", "🔍"]),
        "response": extract_between_labels(text, ["💬 回复", "回复", "Response", "Answer"], ["🔍 Judgement", "Judgement", "Judgment", "judgement", "judgment", "中文原文", "英文译文"]),
        "judgement": extract_between_labels(text, ["🔍 Judgement", "Judgement", "Judgment", "judgement", "judgment"], ["中文原文", "英文译文", "最终结论", "结论"]),
        "source_text": extract_between_labels(text, ["中文原文", "原文", "Source Text", "Source"], ["英文译文", "译文", "Translation", "Translated Text"]),
        "translated_text": extract_between_labels(text, ["英文译文", "译文", "Translation", "Translated Text"], ["最终结论", "结论", "备注", "Evidence"]),
    }
    return {key: clean_extracted(value) for key, value in fields.items()}


def extract_between_labels(text: str, start_labels: list[str], end_labels: list[str]) -> str:
    lower = text.lower()
    starts: list[tuple[int, str]] = []
    for label in start_labels:
        index = lower.find(label.lower())
        if index >= 0:
            starts.append((index, label))
    if not starts:
        return ""
    start_index, label = min(starts, key=lambda item: item[0])
    content_start = start_index + len(label)
    while content_start < len(text) and text[content_start] in "：:\n\r\t ":
        content_start += 1

    end_index = len(text)
    for end_label in end_labels:
        index = lower.find(end_label.lower(), content_start)
        if index >= 0:
            end_index = min(end_index, index)
    return text[content_start:end_index]


def clean_extracted(value: str) -> str:
    return "\n".join(line.strip() for line in value.strip().splitlines() if line.strip())[:12000]


def has_instruction_dimension_signal(text: str) -> bool:
    return any(term in text for term in ["七维度", "意图", "约束", "语义", "材料", "结构", "示例", "指令质量"])


def build_detection_evidence(task_type: str, sample: dict[str, str]) -> list[str]:
    evidence = [f"识别任务类型：{task_type}"]
    for key, value in sample.items():
        if value:
            evidence.append(f"抽取字段 {key}，长度 {len(value)}")
    return evidence


def normalize_sample_for_task(task_type: str, sample: dict[str, Any], fallback_text: str) -> dict[str, str]:
    normalized = {
        "instruction": str(sample.get("instruction") or ""),
        "response": str(sample.get("response") or ""),
        "judgement": str(sample.get("judgement") or sample.get("judgment") or ""),
        "source_text": str(sample.get("source_text") or sample.get("source") or ""),
        "translated_text": str(sample.get("translated_text") or sample.get("translation") or ""),
    }
    if task_type == "instruction_dimensions" and not normalized["instruction"]:
        normalized["instruction"] = fallback_text[:12000]
    return normalized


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
