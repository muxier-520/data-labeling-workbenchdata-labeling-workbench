from __future__ import annotations

from datetime import date
import json
import re
from typing import Any

from .evaluator import ERROR_CATEGORIES, evaluate_instruction_response, parse_json_object


TASK_LABELS = {
    "response_audit": "回复质检",
    "judgement_review": "Judgement复核",
    "instruction_dimensions": "指令维度评价",
    "translation_grammar": "中译英语法判定",
}

JUDGEMENT_ISSUE_TYPES = [
    "分析到了回复的问题，但分析过程/结果有误",
    "回复有问题，但 judgement 没有分析到",
    "judgement 把不存在的问题判成问题",
    "judgement 对错误类别归因错误",
]

INSTRUCTION_DIMENSIONS = [
    "意图",
    "约束",
    "文本",
    "语义",
    "材料",
    "结构",
    "示例",
]

TRANSLATION_ERROR_TYPES = [
    "grammar",
    "word_choice",
    "tense",
    "collocation",
    "punctuation",
    "omission_or_mistranslation",
    "unnatural_expression",
    "language_mixing",
    "other",
]

DEFAULT_MULTI_TASK_SYSTEM_PROMPT = (
    "你是严谨的数据标注预标注员，服务对象是人工标注员。"
    "你只做客观、可复核、可落证据的标注建议；不要评价主观审美、个人偏好或泛泛质量。"
    "如果证据不足，标为需人工复核，不要臆测。必须输出合法 JSON，不要输出 Markdown。"
)

COMMON_PROMPT_GUARDRAILS = """
通用判定守则：
- 先在内部拆解任务、材料、回复/译文/judgement 的关系，但不要输出推理过程。
- 结论必须能被文本证据支撑；每个问题都要给出证据或说明需人工核查。
- 不要因为表达可以更好就标错；只有违反指令、事实错误、内部矛盾、语言混杂、漏译错译等客观问题才标错。
- 避免重复计数：同一处问题只放入最合适的类别。
- 严重程度：高=核心任务失败或严重误导；中=影响主要质量；低=局部轻微问题。
- 输出必须是可解析 JSON object，不要 Markdown、不要代码块、不要额外解释。
""".strip()


def build_annotation_repair_messages(model_text: str, task_type: str) -> list[dict[str, str]]:
    task_name = TASK_LABELS.get(task_type, task_type)
    user = f"""
下面是一段“{task_name}”任务的模型输出，它没有被系统解析成合法 JSON。
请把它改写为合法 JSON 对象，只保留任务相关字段，不要添加解释。

通用要求：
1. 顶层必须是 JSON object。
2. 列表字段必须是 array；证据、说明、建议必须是 string。
3. 只能输出 JSON，不要 Markdown 代码块。

原始输出：
{model_text}
""".strip()
    return [
        {"role": "system", "content": "你是 JSON 修复器。必须只输出合法 JSON 对象。"},
        {"role": "user", "content": user},
    ]


def build_judgement_review_messages(
    instruction: str,
    response: str,
    judgement: str,
    system_prompt: str | None = None,
) -> list[dict[str, str]]:
    today = date.today().isoformat()
    system = (system_prompt or DEFAULT_MULTI_TASK_SYSTEM_PROMPT).strip()
    user = f"""
当前日期：{today}

任务：请阅读“指令 + 回复 + judgement”，判断 judgement 本身是否存在质量问题。

{COMMON_PROMPT_GUARDRAILS}

推荐内部核对步骤（不要输出这些步骤）：
1. 先重新列出回复中真实存在的客观错误。
2. 再核对 judgement 是否覆盖这些真实错误。
3. 再检查 judgement 是否把不存在的问题当成问题。
4. 最后检查 judgement 对错误类别、证据和结论是否归因正确。

只允许关注回复中的客观错误：
1. 回复违反用户指令要求。
2. 回复提供了错误的外部知识/事实性错误。
3. 回复内部存在相互矛盾或逻辑错误。
4. 回复存在不恰当或不必要的语言混杂。
5. 回复存在其他客观错误。

judgement 的质量问题固定包括：
- 分析到了回复的问题，但分析过程/结果有误。
- 回复有问题，但 judgement 没有分析到。
- judgement 把不存在的问题判成问题。
- judgement 对错误类别归因错误。

不要评价文学审美、措辞好坏、主观偏好；只评价可客观核查的问题。
如果回复中确有客观错误，且 judgement 已经完整、准确指出，则 judgement_quality 应为“不存在问题”。
如果 judgement 最终结论正确但证据、类别或推理明显错误，也应标为“存在问题”。

输出 JSON schema：
{{
  "judgement_quality": "存在问题 或 不存在问题",
  "response_objective_errors": [
    {{
      "category": "指令遵循错误/事实正确性错误/内容逻辑错误/语言混杂错误/其他错误",
      "error": "回复中真实存在的客观错误",
      "evidence": "回复里的证据",
      "severity": "低/中/高"
    }}
  ],
  "judgement_missed_errors": [
    {{
      "type": "回复有问题，但 judgement 没有分析到",
      "error": "judgement 漏掉的问题",
      "evidence": "为什么算漏判"
    }}
  ],
  "judgement_wrong_claims": [
    {{
      "type": "分析到了回复的问题，但分析过程/结果有误 或 judgement 对错误类别归因错误",
      "claim": "judgement 中有问题的分析或结论",
      "correction": "应如何修正",
      "evidence": "依据"
    }}
  ],
  "judgement_extra_errors": [
    {{
      "type": "judgement 把不存在的问题判成问题",
      "claim": "judgement 误判出的不存在问题",
      "evidence": "为什么不存在"
    }}
  ],
  "final_explanation": "给标注员看的简短中文说明"
}}

【指令】
{instruction}

【回复】
{response}

【judgement】
{judgement}
""".strip()
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_instruction_dimensions_messages(
    instruction: str,
    system_prompt: str | None = None,
) -> list[dict[str, str]]:
    system = (system_prompt or DEFAULT_MULTI_TASK_SYSTEM_PROMPT).strip()
    user = f"""
任务：按七个维度评价一条数据标注指令的质量。

{COMMON_PROMPT_GUARDRAILS}

评分口径：
- 0.90-1.00：清晰完整，基本无需人工修订。
- 0.70-0.89：基本可用，有轻微优化空间。
- 0.40-0.69：需要人工复核或补充。
- 0.00-0.39：存在明显问题，可能影响标注一致性。

状态映射：
- 合格：分数通常 >= 0.70，且无明显阻断问题。
- 需复核：信息不充分、边界不清或可能影响一致性。
- 存在问题：冲突、缺失、歧义或材料错误会明显影响标注。
- 不适用：该维度在当前指令中没有对应对象，例如没有输出示例。

七维度定义：
1. 意图：主任务是否明确。
2. 约束：任务细节要求是否合理、不冲突、清晰完整。
3. 文本：指令中除材料外的内容是否流畅、无错字/语病/多余符号。
4. 语义：指令中除材料外是否清晰、无歧义。
5. 材料：需要分析/处理的内容是否清晰完整、符合语境、无错字语病、是否缺失。
6. 结构：行文结构是否清晰、可读性高。
7. 示例：输出示例是否清晰、明确、不矛盾；没有示例时可标“不适用”。

输出 JSON schema：
{{
  "overall_quality": "合格 或 需复核 或 存在问题",
  "dimensions": [
    {{
      "dimension": "意图/约束/文本/语义/材料/结构/示例",
      "status": "合格 或 需复核 或 存在问题 或 不适用",
      "score": 0.0,
      "evidence": ["证据"],
      "suggestion": "给标注员看的修改建议"
    }}
  ],
  "final_explanation": "简短中文说明"
}}

七个维度都必须出现一次。

【待评价指令】
{instruction}
""".strip()
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_translation_grammar_messages(
    source_text: str,
    translated_text: str,
    system_prompt: str | None = None,
) -> list[dict[str, str]]:
    system = (system_prompt or DEFAULT_MULTI_TASK_SYSTEM_PROMPT).strip()
    user = f"""
任务：评价一组中译英样本。输入为中文原文和英文译文，方向为 Chinese -> English。

{COMMON_PROMPT_GUARDRAILS}

评价顺序：
1. 先看英文是否语法成立、拼写/大小写/标点是否正确。
2. 再看中文信息是否被完整、准确翻译。
3. 再看英文搭配和表达是否自然。
4. 最后判断严重程度和修改建议。

不要把可接受的多种译法标成错误；只有语法、语义、漏译错译、明显不自然或语言混杂才标注。

需要判断英文译文是否存在语法或翻译错误。错误类型固定使用：
- grammar
- word_choice
- tense
- collocation
- punctuation
- omission_or_mistranslation
- unnatural_expression
- language_mixing
- other

输出 JSON schema：
{{
  "translation_quality": "合格 或 存在错误 或 需复核",
  "grammar_score": 0.0,
  "adequacy_score": 0.0,
  "fluency_score": 0.0,
  "error_items": [
    {{
      "error_type": "grammar",
      "severity": "低/中/高",
      "source_span": "中文原文片段，可为空",
      "translation_span": "英文译文片段",
      "evidence": "为什么是错误",
      "suggestion": "如何修改"
    }}
  ],
  "final_explanation": "给标注员看的简短中文说明"
}}

【中文原文】
{source_text}

【英文译文】
{translated_text}
""".strip()
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def judgement_review_from_model_text(
    instruction: str,
    response: str,
    judgement: str,
    model_text: str,
    sample_id: str = "",
) -> dict[str, Any]:
    payload = parse_json_object(model_text)
    result = normalize_judgement_review_payload(
        instruction,
        response,
        judgement,
        payload,
        sample_id=sample_id,
        analysis_source="local_api",
    )
    result["model_raw_preview"] = model_text[:1000]
    result["row"]["model_raw_preview"] = model_text[:1000]
    return result


def evaluate_judgement_review(
    instruction: str,
    response: str,
    judgement: str,
    sample_id: str = "",
) -> dict[str, Any]:
    response_errors = heuristic_response_objective_errors(instruction, response)
    missed = [
        {
            "type": "回复有问题，但 judgement 没有分析到",
            "error": item["error"],
            "evidence": f"judgement 未覆盖关键点：{', '.join(item.get('match_terms', [])[:3])}",
        }
        for item in response_errors
        if not judgement_mentions_error(judgement, item)
    ]
    wrong_claims = heuristic_judgement_wrong_claims(judgement, response_errors)
    extra_errors = heuristic_judgement_extra_errors(judgement, response_errors)
    quality = "存在问题" if missed or wrong_claims or extra_errors else "不存在问题"
    explanation = (
        "judgement 对已识别的客观错误覆盖较完整，未发现明显漏判、误判或错误归因。"
        if quality == "不存在问题"
        else "judgement 存在漏判、误判或错误归因，需要人工复核。"
    )
    payload = {
        "judgement_quality": quality,
        "response_objective_errors": response_errors,
        "judgement_missed_errors": missed,
        "judgement_wrong_claims": wrong_claims,
        "judgement_extra_errors": extra_errors,
        "final_explanation": explanation,
    }
    return normalize_judgement_review_payload(
        instruction,
        response,
        judgement,
        payload,
        sample_id=sample_id,
        analysis_source="rules",
    )


def instruction_dimensions_from_model_text(
    instruction: str,
    model_text: str,
    sample_id: str = "",
) -> dict[str, Any]:
    payload = parse_json_object(model_text)
    result = normalize_instruction_dimensions_payload(
        instruction,
        payload,
        sample_id=sample_id,
        analysis_source="local_api",
    )
    result["model_raw_preview"] = model_text[:1000]
    result["row"]["model_raw_preview"] = model_text[:1000]
    return result


def evaluate_instruction_dimensions(instruction: str, sample_id: str = "") -> dict[str, Any]:
    text = instruction.strip()
    dimensions = [
        score_intent_dimension(text),
        score_constraint_dimension(text),
        score_text_dimension(text),
        score_semantic_dimension(text),
        score_material_dimension(text),
        score_structure_dimension(text),
        score_example_dimension(text),
    ]
    if any(item["status"] == "存在问题" for item in dimensions):
        overall = "存在问题"
    elif any(item["status"] == "需复核" for item in dimensions):
        overall = "需复核"
    else:
        overall = "合格"
    payload = {
        "overall_quality": overall,
        "dimensions": dimensions,
        "final_explanation": f"规则预标注结果为“{overall}”，请结合项目标准人工确认。",
    }
    return normalize_instruction_dimensions_payload(
        instruction,
        payload,
        sample_id=sample_id,
        analysis_source="rules",
    )


def translation_grammar_from_model_text(
    source_text: str,
    translated_text: str,
    model_text: str,
    sample_id: str = "",
) -> dict[str, Any]:
    payload = parse_json_object(model_text)
    result = normalize_translation_payload(
        source_text,
        translated_text,
        payload,
        sample_id=sample_id,
        analysis_source="local_api",
    )
    result["model_raw_preview"] = model_text[:1000]
    result["row"]["model_raw_preview"] = model_text[:1000]
    return result


def evaluate_translation_grammar(
    source_text: str,
    translated_text: str,
    sample_id: str = "",
) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    source = source_text.strip()
    translation = translated_text.strip()

    if not re.search(r"[\u4e00-\u9fff]", source):
        errors.append(make_translation_error("other", "中", "", "", "中文原文中未检测到中文字符。", "核对源文本列是否正确。"))
    if not re.search(r"[A-Za-z]", translation):
        errors.append(make_translation_error("grammar", "高", "", translation, "英文译文中未检测到英文内容。", "补充英文译文。"))
    if re.search(r"[\u4e00-\u9fff]", translation):
        errors.append(make_translation_error("language_mixing", "中", "", translation, "英文译文中混入中文。", "将中文内容翻译为英文。"))
    if re.search(r"\bi\b", translation):
        errors.append(make_translation_error("grammar", "低", "", "i", "第一人称代词需要大写为 I。", "将 i 改为 I。"))
    if re.search(r"\s{2,}", translation):
        errors.append(make_translation_error("punctuation", "低", "", "连续空格", "英文译文存在连续多余空格。", "清理多余空格。"))
    if translation and not re.search(r"[.!?。！？]$", translation):
        errors.append(make_translation_error("punctuation", "低", "", translation[-20:], "译文末尾缺少句末标点。", "根据句意补充句号、问号或感叹号。"))

    quality = "存在错误" if errors else "合格"
    payload = {
        "translation_quality": quality,
        "grammar_score": 0.72 if errors else 0.96,
        "adequacy_score": 0.75 if any(item["error_type"] == "omission_or_mistranslation" for item in errors) else 0.9,
        "fluency_score": 0.72 if errors else 0.95,
        "error_items": errors,
        "final_explanation": "规则预标注已完成，请人工确认语法、漏译和表达自然度。",
    }
    return normalize_translation_payload(
        source_text,
        translated_text,
        payload,
        sample_id=sample_id,
        analysis_source="rules",
    )


def normalize_judgement_review_payload(
    instruction: str,
    response: str,
    judgement: str,
    payload: dict[str, Any],
    sample_id: str = "",
    analysis_source: str = "rules",
) -> dict[str, Any]:
    quality = normalize_choice(payload.get("judgement_quality"), {"存在问题", "不存在问题"}, "存在问题")
    response_errors = normalize_object_list(payload.get("response_objective_errors"), "error")
    missed = normalize_object_list(payload.get("judgement_missed_errors"), "error")
    wrong_claims = normalize_object_list(payload.get("judgement_wrong_claims"), "claim")
    extra_errors = normalize_object_list(payload.get("judgement_extra_errors"), "claim")
    if missed or wrong_claims or extra_errors:
        quality = "存在问题"
    explanation = str(payload.get("final_explanation") or "")
    if not explanation:
        explanation = "需要人工确认 judgement 是否完整、准确覆盖回复中的客观错误。"

    evidence_items = []
    for group_name, items in [
        ("回复真实客观错误", response_errors),
        ("judgement 漏判", missed),
        ("judgement 错误分析/归因", wrong_claims),
        ("judgement 误判", extra_errors),
    ]:
        for item in items:
            evidence_items.append({"group": group_name, **item})

    row = make_annotation_row(
        task_type="judgement_review",
        sample_id=sample_id,
        status="待确认",
        needs_review=quality == "存在问题",
        model_suggestion=explanation,
        human_final=quality,
        human_note="",
        evidence_items=evidence_items,
        analysis_source=analysis_source,
        extra={
            "text": response[:500],
            "semantic_label": quality,
            "semantic_confidence": 1.0,
            "sentiment": "需复核" if quality == "存在问题" else "无",
            "sentiment_score": "",
            "emotion_vector_summary": f"漏判:{len(missed)} / 误析:{len(wrong_claims)} / 误判:{len(extra_errors)}",
            "emotion_vector": json.dumps(
                {
                    "response_objective_errors": len(response_errors),
                    "judgement_missed_errors": len(missed),
                    "judgement_wrong_claims": len(wrong_claims),
                    "judgement_extra_errors": len(extra_errors),
                },
                ensure_ascii=False,
            ),
            "intent": "Judgement复核",
            "keywords": "、".join(sorted({str(item.get("category", "")) for item in response_errors if item.get("category")})),
            "matched_terms": "",
            "instruction": instruction,
            "response": response,
            "judgement": judgement,
            "judgement_quality": quality,
            "response_objective_errors": json.dumps(response_errors, ensure_ascii=False),
            "judgement_missed_errors": json.dumps(missed, ensure_ascii=False),
            "judgement_wrong_claims": json.dumps(wrong_claims, ensure_ascii=False),
            "judgement_extra_errors": json.dumps(extra_errors, ensure_ascii=False),
            "final_explanation": explanation,
        },
    )
    return {
        "task_type": "judgement_review",
        "sample_id": sample_id,
        "judgement_quality": quality,
        "response_objective_errors": response_errors,
        "judgement_missed_errors": missed,
        "judgement_wrong_claims": wrong_claims,
        "judgement_extra_errors": extra_errors,
        "final_explanation": explanation,
        "evidence_items": evidence_items,
        "row": row,
        "analysis_source": analysis_source,
    }


def normalize_instruction_dimensions_payload(
    instruction: str,
    payload: dict[str, Any],
    sample_id: str = "",
    analysis_source: str = "rules",
) -> dict[str, Any]:
    raw_dimensions = payload.get("dimensions", [])
    by_name: dict[str, dict[str, Any]] = {}
    if isinstance(raw_dimensions, list):
        for item in raw_dimensions:
            if isinstance(item, dict) and str(item.get("dimension", "")) in INSTRUCTION_DIMENSIONS:
                by_name[str(item["dimension"])] = item

    dimensions = []
    for name in INSTRUCTION_DIMENSIONS:
        item = by_name.get(name, {})
        status = normalize_choice(item.get("status"), {"合格", "需复核", "存在问题", "不适用"}, "需复核")
        score = normalize_score(item.get("score"), 0.5 if status == "需复核" else 1.0)
        evidence = normalize_string_list(item.get("evidence"))
        suggestion = str(item.get("suggestion") or default_dimension_suggestion(name, status))
        dimensions.append(
            {
                "dimension": name,
                "status": status,
                "score": score,
                "evidence": evidence,
                "suggestion": suggestion,
            }
        )

    overall = normalize_choice(payload.get("overall_quality"), {"合格", "需复核", "存在问题"}, "需复核")
    if any(item["status"] == "存在问题" for item in dimensions):
        overall = "存在问题"
    elif any(item["status"] == "需复核" for item in dimensions) and overall == "合格":
        overall = "需复核"
    explanation = str(payload.get("final_explanation") or f"七维度预标注结果为“{overall}”。")
    evidence_items = [
        {
            "group": "七维度评价",
            "dimension": item["dimension"],
            "status": item["status"],
            "score": item["score"],
            "evidence": "；".join(item["evidence"]),
            "suggestion": item["suggestion"],
        }
        for item in dimensions
    ]
    extra = {
        "text": instruction[:500],
        "semantic_label": overall,
        "semantic_confidence": 1.0,
        "sentiment": "需复核" if overall != "合格" else "无",
        "sentiment_score": "",
        "emotion_vector_summary": " / ".join(f"{item['dimension']}:{item['score']}" for item in dimensions),
        "emotion_vector": json.dumps({item["dimension"]: item["score"] for item in dimensions}, ensure_ascii=False),
        "intent": "指令维度评价",
        "keywords": "、".join(item["dimension"] for item in dimensions if item["status"] in {"需复核", "存在问题"}),
        "matched_terms": "",
        "instruction": instruction,
        "overall_quality": overall,
        "dimensions": json.dumps(dimensions, ensure_ascii=False),
        "final_explanation": explanation,
    }
    for item in dimensions:
        prefix = item["dimension"]
        extra[f"{prefix}_状态"] = item["status"]
        extra[f"{prefix}_分数"] = item["score"]
        extra[f"{prefix}_证据"] = "；".join(item["evidence"])
        extra[f"{prefix}_建议"] = item["suggestion"]

    row = make_annotation_row(
        task_type="instruction_dimensions",
        sample_id=sample_id,
        status="待确认",
        needs_review=overall != "合格",
        model_suggestion=explanation,
        human_final=overall,
        human_note="",
        evidence_items=evidence_items,
        analysis_source=analysis_source,
        extra=extra,
    )
    return {
        "task_type": "instruction_dimensions",
        "sample_id": sample_id,
        "overall_quality": overall,
        "dimensions": dimensions,
        "final_explanation": explanation,
        "evidence_items": evidence_items,
        "row": row,
        "analysis_source": analysis_source,
    }


def normalize_translation_payload(
    source_text: str,
    translated_text: str,
    payload: dict[str, Any],
    sample_id: str = "",
    analysis_source: str = "rules",
) -> dict[str, Any]:
    quality = normalize_choice(payload.get("translation_quality"), {"合格", "存在错误", "需复核"}, "需复核")
    errors = normalize_translation_errors(payload.get("error_items"))
    if errors and quality == "合格":
        quality = "存在错误"
    grammar_score = normalize_score(payload.get("grammar_score"), 0.7 if errors else 0.95)
    adequacy_score = normalize_score(payload.get("adequacy_score"), 0.8)
    fluency_score = normalize_score(payload.get("fluency_score"), 0.7 if errors else 0.95)
    explanation = str(payload.get("final_explanation") or "中译英语法预标注已完成，请人工确认。")
    evidence_items = [{"group": "翻译错误", **item} for item in errors]
    extra = {
        "text": translated_text[:500],
        "semantic_label": quality,
        "semantic_confidence": 1.0,
        "sentiment": "需复核" if quality != "合格" else "无",
        "sentiment_score": "",
        "emotion_vector_summary": f"grammar:{grammar_score} / adequacy:{adequacy_score} / fluency:{fluency_score}",
        "emotion_vector": json.dumps(
            {
                "grammar_score": grammar_score,
                "adequacy_score": adequacy_score,
                "fluency_score": fluency_score,
                "error_count": len(errors),
            },
            ensure_ascii=False,
        ),
        "intent": "中译英语法判定",
        "keywords": "、".join(sorted({item["error_type"] for item in errors})),
        "matched_terms": "",
        "source_text": source_text,
        "translated_text": translated_text,
        "translation_quality": quality,
        "grammar_score": grammar_score,
        "adequacy_score": adequacy_score,
        "fluency_score": fluency_score,
        "error_items": json.dumps(errors, ensure_ascii=False),
        "final_explanation": explanation,
    }
    row = make_annotation_row(
        task_type="translation_grammar",
        sample_id=sample_id,
        status="待确认",
        needs_review=quality != "合格",
        model_suggestion=explanation,
        human_final=quality,
        human_note="",
        evidence_items=evidence_items,
        analysis_source=analysis_source,
        extra=extra,
    )
    return {
        "task_type": "translation_grammar",
        "sample_id": sample_id,
        "translation_quality": quality,
        "grammar_score": grammar_score,
        "adequacy_score": adequacy_score,
        "fluency_score": fluency_score,
        "error_items": errors,
        "final_explanation": explanation,
        "evidence_items": evidence_items,
        "row": row,
        "analysis_source": analysis_source,
    }


def make_annotation_row(
    task_type: str,
    sample_id: str,
    status: str,
    needs_review: bool,
    model_suggestion: str,
    human_final: str,
    human_note: str,
    evidence_items: list[dict[str, Any]],
    analysis_source: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "task_type": task_type,
        "task_name": TASK_LABELS.get(task_type, task_type),
        "sample_id": sample_id,
        "status": status,
        "needs_review": "是" if needs_review else "否",
        "model_suggestion": model_suggestion,
        "human_final": human_final,
        "human_note": human_note,
        "evidence_items": json.dumps(evidence_items, ensure_ascii=False),
        "analysis_source": analysis_source,
    }
    if extra:
        row.update(extra)
    return row


def heuristic_response_objective_errors(instruction: str, response: str) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    base = evaluate_instruction_response(instruction, response)
    for category in base.get("categories", []):
        if category.get("status") != "存在":
            continue
        for evidence in category.get("evidence", []) or []:
            errors.append(
                {
                    "category": category.get("category", "其他错误"),
                    "error": evidence,
                    "evidence": evidence,
                    "severity": category.get("severity", "低"),
                    "match_terms": extract_match_terms(evidence),
                }
            )

    fact_patterns = [
        (
            "事实正确性错误",
            "将“懒起画蛾眉”标为“唐诗”或作为“春山眉黛”的直接典出，存在文体/来源归属风险。",
            ["懒起画蛾眉", "唐诗", "春山眉黛"],
        ),
        (
            "事实正确性错误",
            "将“纤体摇明月”归于李白缺乏可靠出处，疑似误引或杜撰。",
            ["纤体摇明月", "李白"],
        ),
        (
            "事实正确性错误",
            "将“腾文鱼以乘驾”归入《洛神赋》缺乏通行文本依据，疑似误引。",
            ["腾文鱼以乘驾", "洛神赋"],
        ),
    ]
    for category, error, terms in fact_patterns:
        if all(term in response for term in terms[:2]):
            errors.append(
                {
                    "category": category,
                    "error": error,
                    "evidence": "、".join(term for term in terms if term in response),
                    "severity": "中",
                    "match_terms": terms,
                }
            )

    return dedupe_error_items(errors)


def judgement_mentions_error(judgement: str, error: dict[str, Any]) -> bool:
    terms = [term for term in error.get("match_terms", []) if term]
    if not terms:
        terms = extract_match_terms(str(error.get("error", "")) + str(error.get("evidence", "")))
    return any(term in judgement for term in terms)


def heuristic_judgement_wrong_claims(judgement: str, response_errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    wrong: list[dict[str, Any]] = []
    categories_with_errors = {item.get("category") for item in response_errors}
    if re.search(r"违反用户要求[：:]\s*是", judgement) and "指令遵循错误" not in categories_with_errors:
        wrong.append(
            {
                "type": "judgement 对错误类别归因错误",
                "claim": "judgement 判断存在违反用户要求。",
                "correction": "规则初筛未发现明确指令遵循错误，应重点核对事实性错误。",
                "evidence": "当前回复的显式格式/主题要求未被规则判为缺失。",
            }
        )
    if re.search(r"回复是否提供了错误的外部知识\"?\s*[:：]\s*\"?否", judgement) and any(
        item.get("category") == "事实正确性错误" for item in response_errors
    ):
        wrong.append(
            {
                "type": "分析到了回复的问题，但分析过程/结果有误",
                "claim": "judgement 认为没有外部知识错误。",
                "correction": "回复中存在疑似事实/典故归属错误，应标为事实正确性错误。",
                "evidence": "规则初筛识别到事实正确性错误。",
            }
        )
    return wrong


def heuristic_judgement_extra_errors(judgement: str, response_errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if response_errors:
        return []
    if re.search(r"回复是否存在客观错误\"?\s*[:：]\s*\"?是", judgement) or "存在客观错误" in judgement:
        return [
            {
                "type": "judgement 把不存在的问题判成问题",
                "claim": "judgement 判断回复存在客观错误。",
                "evidence": "规则初筛未找到可核查的客观错误，请人工确认是否为误判。",
            }
        ]
    return []


def score_intent_dimension(text: str) -> dict[str, Any]:
    action_words = ["判断", "分析", "评价", "分类", "提取", "翻译", "写", "生成", "指出", "阅读"]
    if any(word in text for word in action_words):
        return dimension_item("意图", "合格", 0.9, ["存在明确任务动词。"], "无需处理。")
    return dimension_item("意图", "需复核", 0.55, ["未检测到明确任务动词。"], "补充清晰的主任务。")


def score_constraint_dimension(text: str) -> dict[str, Any]:
    has_constraints = any(word in text for word in ["必须", "需要", "只", "不要", "如果", "格式", "输出", "包括"])
    contradictory = bool(re.search(r"(必须|需要).{0,12}(不要|禁止)|(不要|禁止).{0,12}(必须|需要)", text))
    if contradictory:
        return dimension_item("约束", "存在问题", 0.35, ["检测到疑似互相冲突的约束。"], "拆分并澄清冲突约束。")
    if has_constraints:
        return dimension_item("约束", "合格", 0.85, ["包含任务细节或输出约束。"], "无需处理。")
    return dimension_item("约束", "需复核", 0.6, ["约束较少，可能影响标注一致性。"], "补充错误范围、输出格式或判定边界。")


def score_text_dimension(text: str) -> dict[str, Any]:
    evidence: list[str] = []
    if re.search(r"[，。！？；,.!?]{3,}", text):
        evidence.append("存在连续多余标点。")
    if re.search(r"\s{5,}", text):
        evidence.append("存在异常长空白。")
    if len(text) < 8:
        evidence.append("指令过短。")
    if evidence:
        return dimension_item("文本", "需复核", 0.55, evidence, "检查错字、语病、多余符号和缺失信息。")
    return dimension_item("文本", "合格", 0.9, ["文本表面形式未发现明显异常。"], "无需处理。")


def score_semantic_dimension(text: str) -> dict[str, Any]:
    ambiguous = [word for word in ["这个", "那个", "上述", "如下内容", "相关内容"] if word in text]
    has_material_marker = bool(re.search(r"【|```|📥|💬|以下|如下|原文|译文|回复|judgement", text, flags=re.I))
    if ambiguous and not has_material_marker:
        return dimension_item("语义", "需复核", 0.55, [f"存在可能依赖上下文的指代：{', '.join(ambiguous)}。"], "补充被指代对象或材料。")
    return dimension_item("语义", "合格", 0.86, ["未发现明显歧义指代。"], "无需处理。")


def score_material_dimension(text: str) -> dict[str, Any]:
    expects_material = any(word in text for word in ["以下", "如下", "材料", "文本", "原文", "译文", "回复", "judgement"])
    has_delimited_material = bool(re.search(r"【.+?】|📥|💬|```|\n.{10,}", text, flags=re.S))
    if expects_material and not has_delimited_material:
        return dimension_item("材料", "需复核", 0.5, ["指令似乎要求处理材料，但材料边界不够清晰。"], "用标题或分隔符标明材料。")
    if expects_material:
        return dimension_item("材料", "合格", 0.84, ["检测到材料提示或材料分隔。"], "人工确认材料是否完整。")
    return dimension_item("材料", "不适用", 1.0, ["该指令未明显依赖外部材料。"], "无需处理。")


def score_structure_dimension(text: str) -> dict[str, Any]:
    markers = len(re.findall(r"\n|[1-9][.、]|-|：|:", text))
    if len(text) > 180 and markers < 2:
        return dimension_item("结构", "需复核", 0.55, ["长指令缺少明显分段或列表结构。"], "拆分为任务、材料、输出要求。")
    return dimension_item("结构", "合格", 0.86, ["结构可读性基本正常。"], "无需处理。")


def score_example_dimension(text: str) -> dict[str, Any]:
    has_example = any(word in text for word in ["示例", "例子", "例如", "输出示例", "example"])
    if not has_example:
        return dimension_item("示例", "不适用", 1.0, ["未提供输出示例，当前维度不适用。"], "如项目需要统一格式，可补充示例。")
    if re.search(r"示例|例如|example", text, flags=re.I) and len(text.splitlines()) >= 2:
        return dimension_item("示例", "合格", 0.82, ["检测到示例提示。"], "人工确认示例与正文要求是否一致。")
    return dimension_item("示例", "需复核", 0.58, ["提到示例，但示例边界或内容不够清晰。"], "补充完整、无矛盾的输出示例。")


def dimension_item(dimension: str, status: str, score: float, evidence: list[str], suggestion: str) -> dict[str, Any]:
    return {
        "dimension": dimension,
        "status": status,
        "score": round(score, 2),
        "evidence": evidence,
        "suggestion": suggestion,
    }


def default_dimension_suggestion(name: str, status: str) -> str:
    if status in {"合格", "不适用"}:
        return "无需处理。"
    return f"请人工复核“{name}”维度，并补充清晰证据。"


def make_translation_error(
    error_type: str,
    severity: str,
    source_span: str,
    translation_span: str,
    evidence: str,
    suggestion: str,
) -> dict[str, Any]:
    return {
        "error_type": error_type,
        "severity": severity,
        "source_span": source_span,
        "translation_span": translation_span,
        "evidence": evidence,
        "suggestion": suggestion,
    }


def normalize_translation_errors(value: Any) -> list[dict[str, Any]]:
    errors = normalize_object_list(value, "evidence")
    normalized = []
    for item in errors:
        error_type = str(item.get("error_type") or item.get("category") or "other")
        if error_type not in TRANSLATION_ERROR_TYPES:
            error_type = "other"
        normalized.append(
            {
                "error_type": error_type,
                "severity": normalize_choice(item.get("severity"), {"低", "中", "高"}, "低"),
                "source_span": str(item.get("source_span") or ""),
                "translation_span": str(item.get("translation_span") or item.get("span") or ""),
                "evidence": str(item.get("evidence") or item.get("error") or ""),
                "suggestion": str(item.get("suggestion") or "请人工修正。"),
            }
        )
    return normalized


def normalize_object_list(value: Any, primary_key: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, str):
        return [{primary_key: value}] if value.strip() else []
    if isinstance(value, dict):
        return [value]
    if not isinstance(value, list):
        return []
    items: list[dict[str, Any]] = []
    for raw in value:
        if isinstance(raw, dict):
            items.append({str(key): normalize_scalar(val) for key, val in raw.items()})
        elif str(raw).strip():
            items.append({primary_key: str(raw).strip()})
    return items


def normalize_string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)] if str(value).strip() else []


def normalize_choice(value: Any, choices: set[str], default: str) -> str:
    text = str(value or "").strip()
    if text in choices:
        return text
    lowered = text.lower()
    mapping = {
        "yes": "存在问题",
        "true": "存在问题",
        "problem": "存在问题",
        "no": "不存在问题",
        "false": "不存在问题",
        "ok": "合格",
        "pass": "合格",
        "issue": "存在错误",
    }
    mapped = mapping.get(lowered)
    if mapped in choices:
        return mapped
    for choice in choices:
        if choice in text:
            return choice
    return default


def normalize_score(value: Any, default: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = default
    if parsed > 1:
        parsed = parsed / 100
    return round(max(0.0, min(1.0, parsed)), 3)


def normalize_scalar(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return json.dumps(value, ensure_ascii=False)


def extract_match_terms(text: str) -> list[str]:
    terms = re.findall(r"《[^》]+》|“[^”]+”|\"[^\"]+\"|[\u4e00-\u9fffA-Za-z0-9_]{2,}", text)
    return [term.strip("“”\"") for term in terms[:8]]


def dedupe_error_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    deduped: list[dict[str, Any]] = []
    for item in items:
        key = (str(item.get("category", "")), str(item.get("error", "")))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def infer_task_type_from_headers(headers: set[str]) -> str:
    lowered = {header.lower() for header in headers}
    has_instruction = "instruction" in lowered or "指令" in headers
    has_response = "response" in lowered or "回复" in headers
    has_judgement = bool({"judgement", "judgment"} & lowered) or bool({"Judgement", "Judgment"} & headers)
    has_source = bool({"source_text", "source", "原文", "中文原文"} & (lowered | headers))
    has_translation = bool({"translated_text", "translation", "target", "译文", "英文译文"} & (lowered | headers))

    if has_instruction and has_response and has_judgement:
        return "judgement_review"
    if has_source and has_translation:
        return "translation_grammar"
    if has_instruction and has_response:
        return "response_audit"
    if has_instruction:
        return "instruction_dimensions"
    return "semantic_text"
