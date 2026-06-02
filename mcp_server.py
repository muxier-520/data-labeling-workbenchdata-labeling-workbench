"""
Text Label Assistant MCP Server
文本语义预标注助手 MCP Server — 直连模式
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent
SRC = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC))

from mcp.server.fastmcp import FastMCP

from text_label_assistant.analyzer import analyze_text, load_labels, result_to_row
from text_label_assistant.evaluator import evaluate_instruction_response
from text_label_assistant.annotation_tasks import (
    evaluate_judgement_review,
    evaluate_instruction_dimensions,
    evaluate_translation_grammar,
)
from text_label_assistant.crawler import crawl_urls
from text_label_assistant.ocr import recognize_from_screenshot
from text_label_assistant.local_api import load_local_api_config

LABELS_PATH = PROJECT_ROOT / "config" / "labels.json"
LOCAL_API_PATH = PROJECT_ROOT / "config" / "local_api.json"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"

mcp = FastMCP(
    "text-label-assistant",
    instructions="文本语义预标注与浏览器采集助手，提供文本分析、CSV批量分析、质检评估等功能。",
)


@mcp.tool()
def analyze_single_text(text: str) -> dict[str, Any]:
    """分析单条文本：语义标签、情感倾向、意图识别、关键词抽取、情感向量。"""
    labels = load_labels(LABELS_PATH)
    result = analyze_text(text, labels)
    row = result_to_row(result)
    return {
        "semantic_label": row["semantic_label"],
        "semantic_confidence": row["semantic_confidence"],
        "sentiment": row["sentiment"],
        "sentiment_score": row["sentiment_score"],
        "intent": row["intent"],
        "keywords": row["keywords"],
        "matched_terms": row["matched_terms"],
        "needs_review": row["needs_review"],
        "emotion_vector": row["emotion_vector"],
    }


@mcp.tool()
def analyze_csv_file(
    file_path: str,
    text_column: str = "text",
    output_stem: str = "mcp_analysis",
) -> dict[str, Any]:
    """批量分析 CSV 文件中的文本列，输出结果到 outputs/ 目录。返回分析数量和输出文件路径。"""
    csv_path = Path(file_path)
    if not csv_path.exists():
        return {"error": f"文件不存在：{file_path}"}

    labels = load_labels(LABELS_PATH)
    rows: list[dict[str, Any]] = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if text_column not in (reader.fieldnames or []):
            return {"error": f"找不到文本列：{text_column}，可用列：{reader.fieldnames}"}
        for source_row in reader:
            text = source_row.get(text_column, "")
            if not text.strip():
                continue
            extra = {k: v for k, v in source_row.items() if k != text_column}
            result = analyze_text(text, labels)
            rows.append(result_to_row(result, extra=extra))

    if not rows:
        return {"error": "CSV 中没有有效文本行"}

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    out_csv = OUTPUTS_DIR / f"{output_stem}.csv"
    out_jsonl = OUTPUTS_DIR / f"{output_stem}.jsonl"

    fieldnames = list(rows[0].keys())
    with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    with out_jsonl.open("w", encoding="utf-8", newline="") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    return {
        "count": len(rows),
        "csv_path": str(out_csv),
        "jsonl_path": str(out_jsonl),
        "sample": rows[0] if rows else {},
    }


@mcp.tool()
def evaluate_response_quality(
    instruction: str,
    response: str,
) -> dict[str, Any]:
    """质检：判断指令-回复是否存在客观错误（指令遵循、事实正确性、内容逻辑、语言混杂、其他）。"""
    evaluation = evaluate_instruction_response(instruction, response)
    return {
        "overall_label": evaluation["overall_label"],
        "severity": evaluation["severity"],
        "summary": evaluation["summary"],
        "categories": evaluation["categories"],
        "checklist": evaluation["checklist"],
    }


@mcp.tool()
def evaluate_judgement(
    instruction: str,
    response: str,
    judgement: str,
) -> dict[str, Any]:
    """复核 Judgement：判断 judgement 本身是否存在漏判、误判或错误归因。"""
    result = evaluate_judgement_review(instruction, response, judgement)
    return {
        "judgement_quality": result["judgement_quality"],
        "response_objective_errors": result["response_objective_errors"],
        "judgement_missed_errors": result["judgement_missed_errors"],
        "judgement_wrong_claims": result["judgement_wrong_claims"],
        "judgement_extra_errors": result["judgement_extra_errors"],
        "final_explanation": result["final_explanation"],
    }


@mcp.tool()
def evaluate_instruction_quality(instruction: str) -> dict[str, Any]:
    """按七维度评价指令质量：意图、约束、文本、语义、材料、结构、示例。"""
    result = evaluate_instruction_dimensions(instruction)
    return {
        "overall_quality": result["overall_quality"],
        "dimensions": result["dimensions"],
        "final_explanation": result["final_explanation"],
    }


@mcp.tool()
def evaluate_translation(
    source_text: str,
    translated_text: str,
) -> dict[str, Any]:
    """中译英语法判定：检查英文译文的语法、漏译、语言混杂等问题。"""
    result = evaluate_translation_grammar(source_text, translated_text)
    return {
        "translation_quality": result["translation_quality"],
        "grammar_score": result["grammar_score"],
        "adequacy_score": result["adequacy_score"],
        "fluency_score": result["fluency_score"],
        "error_items": result["error_items"],
        "final_explanation": result["final_explanation"],
    }


@mcp.tool()
def list_labels() -> dict[str, list[str]]:
    """列出当前所有语义标签及其关键词配置。"""
    return load_labels(LABELS_PATH)


@mcp.tool()
def update_labels(labels: dict[str, list[str]]) -> dict[str, Any]:
    """更新语义标签配置。传入 {标签名: [关键词列表]}。"""
    if not labels:
        return {"error": "至少保留一个标签"}
    LABELS_PATH.write_text(
        json.dumps(labels, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"ok": True, "labels": labels}


@mcp.tool()
def list_outputs() -> list[dict[str, str]]:
    """列出 outputs/ 目录下的所有输出文件（CSV/JSONL/PNG）。"""
    if not OUTPUTS_DIR.exists():
        return []
    files = []
    for p in sorted(OUTPUTS_DIR.iterdir()):
        if p.is_file() and p.suffix in {".csv", ".jsonl", ".png"}:
            files.append({
                "name": p.name,
                "path": str(p),
                "size_kb": f"{p.stat().st_size / 1024:.1f}",
                "suffix": p.suffix,
            })
    return files


@mcp.tool()
def read_output_file(name: str, max_lines: int = 50) -> dict[str, Any]:
    """读取 outputs/ 目录下的输出文件内容。支持 CSV（返回前 N 行）和 JSONL。"""
    target = OUTPUTS_DIR / name
    if not target.exists():
        return {"error": f"文件不存在：{name}"}
    if not target.resolve().is_relative_to(OUTPUTS_DIR.resolve()):
        return {"error": "路径越界"}

    if target.suffix == ".csv":
        with target.open("r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = [row for _, row in zip(range(max_lines), reader)]
        return {"format": "csv", "columns": list(rows[0].keys()) if rows else [], "rows": rows, "shown": len(rows)}

    if target.suffix == ".jsonl":
        lines = target.read_text(encoding="utf-8").strip().splitlines()[:max_lines]
        rows = [json.loads(line) for line in lines if line.strip()]
        return {"format": "jsonl", "rows": rows, "shown": len(rows)}

    return {"error": f"不支持的格式：{target.suffix}"}


@mcp.tool()
def crawl_and_analyze(
    urls: list[str],
    max_pages: int = 5,
    wait: float = 1.5,
    screenshot: bool = False,
    auto_scroll: bool = False,
    follow_links: bool = False,
) -> dict[str, Any]:
    """抓取网页内容并进行语义分析。传入 URL 列表，返回每个页面的标题、正文、语义标签、情感分析。支持截图（通过 mimo 多模态 API 自动识别页面视觉内容）和自动滚动。"""
    if not urls:
        return {"error": "请提供至少一个 URL"}

    valid_urls = []
    for url in urls:
        url = url.strip()
        if url.startswith("http://") or url.startswith("https://"):
            valid_urls.append(url)
    if not valid_urls:
        return {"error": "没有有效的 http/https URL"}

    labels = load_labels(LABELS_PATH)

    # 截图时尝试加载本地 API 配置用于 OCR
    config = None
    if screenshot:
        try:
            loaded = load_local_api_config(LOCAL_API_PATH)
            if loaded.get("enabled"):
                config = loaded
        except Exception:
            pass

    pages = crawl_urls(
        valid_urls,
        max_pages=max_pages,
        wait=wait,
        headful=False,
        follow_links=follow_links,
        same_domain=True,
        screenshot=screenshot,
        auto_scroll=auto_scroll,
    )

    results = []
    for page in pages:
        text = page.text
        ocr_text = ""

        # 截图时自动进行 AI 视觉分析
        if config and page.screenshot_b64:
            try:
                ocr_result = recognize_from_screenshot(config, page.screenshot_b64)
                if ocr_result and ocr_result.strip():
                    ocr_text = ocr_result
                    text = f"{page.text}\n\n{ocr_text}" if page.text else ocr_text
            except Exception:
                pass

        result = analyze_text(text, labels)
        row = result_to_row(result, extra={"url": page.url, "title": page.title})

        entry: dict[str, Any] = {
            "url": page.url,
            "title": page.title,
            "text_preview": text[:500],
            "semantic_label": row["semantic_label"],
            "sentiment": row["sentiment"],
            "intent": row["intent"],
            "keywords": row["keywords"],
        }
        if ocr_text:
            entry["ocr_text"] = ocr_text[:300]
        results.append(entry)

    return {
        "pages_crawled": len(results),
        "results": results,
    }


@mcp.tool()
def analyze_image(
    image_path: str,
    instruction: str = "",
) -> dict[str, Any]:
    """识别图片中的文字内容并进行语义分析。支持本地图片文件路径（jpg/png/bmp）。已通过 mimo 多模态 API 自动识别。"""
    img_path = Path(image_path)
    if not img_path.exists():
        return {"error": f"图片文件不存在：{image_path}"}

    import base64

    # 读取图片并转 base64
    try:
        img_bytes = img_path.read_bytes()
        img_b64 = base64.b64encode(img_bytes).decode("ascii")
    except Exception as exc:
        return {"error": f"读取图片失败：{exc}"}

    # 加载本地 API 配置
    try:
        config = load_local_api_config(LOCAL_API_PATH)
    except Exception as exc:
        return {"error": f"加载 API 配置失败：{exc}"}

    if not config.get("enabled"):
        return {"error": "本地模型 API 未启用，请先在 Web UI 中配置并启用"}

    # AI 视觉识别
    try:
        ocr_text = recognize_from_screenshot(config, img_b64, instruction=instruction)
    except Exception as exc:
        return {"error": f"AI 识别失败：{exc}"}

    if not ocr_text or not ocr_text.strip():
        return {"ocr_text": "", "message": "未识别到文字内容"}

    # 语义分析
    labels = load_labels(LABELS_PATH)
    result = analyze_text(ocr_text, labels)
    row = result_to_row(result, extra={"source": "image"})

    return {
        "ocr_text": ocr_text,
        "semantic_label": row["semantic_label"],
        "sentiment": row["sentiment"],
        "intent": row["intent"],
        "keywords": row["keywords"],
        "emotion_vector": row["emotion_vector"],
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")