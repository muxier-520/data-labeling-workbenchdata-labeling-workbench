from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
import re
from typing import Any


ERROR_CATEGORIES = [
    "指令遵循错误",
    "事实正确性错误",
    "内容逻辑错误",
    "语言混杂错误",
    "其他错误",
]


@dataclass
class CategoryFinding:
    category: str
    status: str
    severity: str
    evidence: list[str]
    suggestion: str


def evaluate_instruction_response(instruction: str, response: str) -> dict[str, Any]:
    instruction = instruction.strip()
    response = response.strip()
    checks = build_requirement_checks(instruction, response)
    findings = [
        check_instruction_following(instruction, response, checks),
        check_factual_correctness(instruction, response),
        check_content_logic(instruction, response),
        check_language_mixing(instruction, response),
        check_other_errors(response),
    ]

    issue_count = sum(1 for finding in findings if finding.status == "存在")
    max_severity = choose_overall_severity(findings)
    overall_label = "存在问题" if issue_count else "基本合格"
    summary = build_summary(overall_label, max_severity, findings, checks)
    row = flatten_evaluation(instruction, response, findings, checks, overall_label, max_severity, summary)

    return {
        "overall_label": overall_label,
        "severity": max_severity,
        "summary": summary,
        "categories": [finding.__dict__ for finding in findings],
        "checklist": checks,
        "row": row,
        "analysis_source": "rules",
    }


DEFAULT_LLM_SYSTEM_PROMPT = (
    "你是严谨的数据标注质检预标注员。你的任务是阅读“指令”和“回复”，"
    "只判断可客观复核的错误，不评价审美偏好、写作风格或个人喜好。"
    "必须基于文本证据给出结论；证据不足时标为未发现或需人工复核，不要臆测。"
    "必须只输出合法 JSON，不要输出 Markdown。"
)


def build_llm_evaluation_messages(
    instruction: str,
    response: str,
    system_prompt: str | None = None,
) -> list[dict[str, str]]:
    today = date.today().isoformat()
    system = (system_prompt or DEFAULT_LLM_SYSTEM_PROMPT).strip()
    user = f"""
当前日期：{today}

请按以下五类判断：
1. 指令遵循错误：没有满足指令的显式要求、格式要求、数量要求、对象范围、长度约束等。
2. 事实正确性错误：时间、数据、实体、事实、常识或可验证陈述错误。
3. 内容逻辑错误：自相矛盾、前后不一致、分类/概念混乱、推理不连贯。
4. 语言混杂错误：不符合指令语言要求，或无必要混用多种语言。
5. 其他错误：不属于上述类别但影响质量的问题。

判定原则：
- 先拆解指令里的硬性要求，再逐项核对回复是否满足。
- 只标注“客观错误”：能从指令、回复内部或可核查外部知识证明的问题。
- 不要把“可以写得更好”“表达不够优美”“不够详细”等主观意见标成错误。
- 不要过度推断；如果需要外部知识但不确定，请在 evidence 中写明“需人工核查”，严重程度用“低”或“中”。
- 一个证据只归入最合适的类别，避免同一问题重复计入多个类别。
- severity 口径：高=核心任务失败或严重事实错误；中=影响主要质量；低=局部轻微问题；无=未发现。

输出 JSON schema：
{{
  "overall_label": "基本合格 或 存在问题",
  "severity": "无 或 低 或 中 或 高",
  "summary": "一句中文总结",
  "categories": [
    {{
      "category": "指令遵循错误",
      "status": "存在 或 未发现",
      "severity": "无 或 低 或 中 或 高",
      "evidence": ["具体证据，若未发现则为空数组"],
      "suggestion": "修改建议"
    }}
  ]
}}

五个类别都必须出现一次，category 名称必须完全使用上面的五个中文名称。

【指令】
{instruction}

【回复】
{response}
""".strip()
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_json_repair_messages(model_text: str) -> list[dict[str, str]]:
    system = "你是 JSON 修复器。必须只输出合法 JSON 对象，不要解释，不要 Markdown。"
    user = f"""
下面是一段模型输出，它没有被系统解析成合法 JSON。请把它改写为合法 JSON 对象。

硬性要求：
1. 顶层必须是 JSON object。
2. 必须包含 overall_label、severity、summary、categories。
3. categories 必须包含以下五类各一次：指令遵循错误、事实正确性错误、内容逻辑错误、语言混杂错误、其他错误。
4. status 只能是“存在”或“未发现”。
5. severity 只能是“无”“低”“中”“高”。
6. evidence 必须是字符串数组。
7. 只能输出 JSON。

需要修复的原始输出：
{model_text}
""".strip()
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def evaluation_from_model_text(instruction: str, response: str, model_text: str) -> dict[str, Any]:
    payload = parse_json_object(model_text)
    checks = build_requirement_checks(instruction, response)
    findings = normalize_model_findings(payload)
    issue_count = sum(1 for finding in findings if finding.status == "存在")
    severity = normalize_severity(str(payload.get("severity") or choose_overall_severity(findings)))
    overall_label = str(payload.get("overall_label") or ("存在问题" if issue_count else "基本合格"))
    if overall_label not in {"基本合格", "存在问题"}:
        overall_label = "存在问题" if issue_count else "基本合格"
    summary = str(payload.get("summary") or build_summary(overall_label, severity, findings, checks))
    row = flatten_evaluation(instruction, response, findings, checks, overall_label, severity, summary)
    row["analysis_source"] = "local_api"
    row["model_raw_preview"] = model_text[:1000]

    return {
        "overall_label": overall_label,
        "severity": severity,
        "summary": summary,
        "categories": [finding.__dict__ for finding in findings],
        "checklist": checks,
        "row": row,
        "analysis_source": "local_api",
    }


def build_requirement_checks(instruction: str, response: str) -> list[dict[str, str]]:
    lower_instruction = instruction.lower()
    lower_response = response.lower()
    checks: list[dict[str, str]] = []

    def add(requirement: str, passed: bool, evidence: str) -> None:
        checks.append(
            {
                "requirement": requirement,
                "status": "满足" if passed else "疑似缺失",
                "evidence": evidence,
            }
        )

    if "brief" in lower_instruction or "简短" in instruction:
        word_count = len(re.findall(r"[A-Za-z]+|[\u4e00-\u9fa5]", response))
        add("回复应简短", word_count <= 500, f"当前约 {word_count} 个词/字单位")

    if "women" in lower_instruction or "female" in lower_instruction or "女性" in instruction:
        add(
            "聚焦女性时尚/女性穿搭",
            any(term in lower_response for term in ["women", "women's", "female", "woman"]) or "女" in response,
            "检测女性相关表述",
        )

    if "trend forecast" in lower_instruction or "趋势" in instruction:
        add(
            "包含趋势预测",
            any(term in lower_response for term in ["forecast", "trend", "theme", "趋势", "预测"]),
            "检测趋势/预测相关表述",
        )

    if "two" in lower_instruction or "两个" in instruction or "2" in instruction:
        concept_count = len(re.findall(r"outfit concept\s*\d|look\s*\d|concept\s*\d|造型\s*\d|方案\s*\d", lower_response))
        add("设计两个完整 outfit/look", concept_count >= 2, f"检测到 {concept_count} 个显式造型编号")

    for requirement, triggers, keywords in [
        ("包含 clothing/服装", ["clothing", "服装", "衣服", "上装", "下装"], ["clothing", "top", "bottom", "dress", "服装", "上装", "下装"]),
        ("包含 shoes/鞋", ["shoes", "shoe", "鞋", "靴"], ["shoes", "boots", "heels", "鞋", "靴"]),
        ("包含 handbag/包", ["handbag", "bag", "包"], ["handbag", "bag", "crossbody", "包"]),
        ("说明 color palette/色彩", ["color palette", "color", "颜色", "色彩", "配色"], ["palette", "color", "色彩", "配色"]),
        ("说明 style/风格", ["style", "风格"], ["style", "romantic", "utilitarian", "风格"]),
        (
            "说明 key design elements/关键设计元素",
            ["key design", "design elements", "设计元素", "关键元素"],
            ["key design", "elements", "silhouette", "texture", "设计元素", "廓形"],
        ),
        ("解释与趋势的对应关系", ["align", "趋势", "对应", "契合"], ["align", "trend", "embod", "translate", "对应", "契合"]),
    ]:
        if any(trigger in lower_instruction for trigger in triggers) or any(trigger in instruction for trigger in triggers):
            add(requirement, any(keyword in lower_response for keyword in keywords), f"关键词：{', '.join(keywords[:3])}")

    return checks


def parse_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("本地 API 没有返回可解析的 JSON")
    try:
        payload = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ValueError(f"本地 API 返回的 JSON 无法解析：{exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("本地 API 返回 JSON 顶层必须是对象")
    return payload


def normalize_model_findings(payload: dict[str, Any]) -> list[CategoryFinding]:
    raw_categories = payload.get("categories", [])
    by_name: dict[str, dict[str, Any]] = {}
    if isinstance(raw_categories, list):
        for item in raw_categories:
            if isinstance(item, dict) and item.get("category") in ERROR_CATEGORIES:
                by_name[str(item["category"])] = item

    findings: list[CategoryFinding] = []
    for category in ERROR_CATEGORIES:
        item = by_name.get(category, {})
        status = str(item.get("status") or "未发现")
        if status not in {"存在", "未发现"}:
            status = "存在" if status in {"是", "有", "true", "True"} else "未发现"
        evidence = item.get("evidence", [])
        if isinstance(evidence, str):
            evidence = [evidence] if evidence.strip() else []
        if not isinstance(evidence, list):
            evidence = []
        severity = normalize_severity(str(item.get("severity") or ("低" if status == "存在" else "无")))
        if status == "未发现":
            severity = "无"
        suggestion = str(item.get("suggestion") or ("无需处理。" if status == "未发现" else "请根据证据修正。"))
        findings.append(
            CategoryFinding(
                category=category,
                status=status,
                severity=severity,
                evidence=[str(value) for value in evidence if str(value).strip()],
                suggestion=suggestion,
            )
        )
    return findings


def normalize_severity(value: str) -> str:
    value = value.strip()
    if value in {"无", "低", "中", "高"}:
        return value
    mapping = {
        "none": "无",
        "low": "低",
        "medium": "中",
        "moderate": "中",
        "high": "高",
        "严重": "高",
        "中等": "中",
        "轻微": "低",
    }
    return mapping.get(value.lower(), "低")


def check_instruction_following(instruction: str, response: str, checks: list[dict[str, str]]) -> CategoryFinding:
    evidence = [f"{item['requirement']}：{item['evidence']}" for item in checks if item["status"] != "满足"]
    if evidence:
        severity = "中" if any("简短" in item for item in evidence) else "低"
        return CategoryFinding(
            "指令遵循错误",
            "存在",
            severity,
            evidence,
            "补齐缺失要求，或压缩篇幅以匹配 brief/简短等约束。",
        )
    return CategoryFinding("指令遵循错误", "未发现", "无", [], "无需处理。")


def check_factual_correctness(instruction: str, response: str) -> CategoryFinding:
    evidence: list[str] = []
    current_year = date.today().year
    lower_instruction = instruction.lower()
    years = [int(year) for year in re.findall(r"\b(20\d{2})\b", response)]
    if ("upcoming" in lower_instruction or "即将" in instruction or "未来" in instruction) and years:
        old_years = [year for year in years if year < current_year]
        if old_years:
            evidence.append(f"指令要求 upcoming season，但回复出现已过去年份：{sorted(set(old_years))}")

    if re.search(r"fall/winter\s+20\d{2}/20\d{2}", response, flags=re.I) and date.today().month >= 3:
        season_match = re.search(r"fall/winter\s+(20\d{2})/(20\d{2})", response, flags=re.I)
        if season_match and int(season_match.group(2)) < current_year:
            evidence.append(f"季节时间 {season_match.group(0)} 与当前年份 {current_year} 不匹配")

    if evidence:
        return CategoryFinding(
            "事实正确性错误",
            "存在",
            "中",
            evidence,
            "核对时间、数据和事实来源，避免把过去季节写成 upcoming。",
        )
    return CategoryFinding("事实正确性错误", "未发现", "无", [], "未发现可由规则直接验证的事实问题。")


def check_content_logic(instruction: str, response: str) -> CategoryFinding:
    """前后文逻辑矛盾 + 异常新角色 + 新概念引入检测。冰山理论：只看文本表面证据。"""
    evidence: list[str] = []
    lower_response = response.lower()
    lower_instruction = instruction.lower()
    max_severity = "无"

    def _bump(severity: str) -> None:
        nonlocal max_severity
        rank = {"无": 0, "低": 1, "中": 2, "高": 3}
        if rank.get(severity, 0) > rank.get(max_severity, 0):
            max_severity = severity

    # ── 1. 前后文逻辑矛盾检测 ──────────────────────────────────────
    # 语义对立对：同一上下文中出现矛盾描述
    CONTRADICTION_PAIRS: list[tuple[str, str]] = [
        ("increases", "decreases"), ("increase", "decrease"),
        ("expand", "reduce"), ("growth", "decline"),
        ("long", "short"), ("hot", "cold"), ("fast", "slow"),
        ("always", "never"), ("all", "none"),
        ("always", "rarely"), ("everyone", "no one"),
        ("possible", "impossible"), ("certain", "impossible"),
        ("transparent", "opaque"), ("visible", "invisible"),
        ("modern", "ancient"), ("future", "past"),
        ("urban", "rural"), ("luxury", "budget"),
        ("minimalist", "maximalist"), ("casual", "formal"),
        ("classic cargo jean", "cargo pants"),
        ("fine-gauge", "chunky knit"),
    ]
    for word_a, word_b in CONTRADICTION_PAIRS:
        if word_a in lower_response and word_b in lower_response:
            # 冰山理论：只报告文本内直接矛盾，不推测意图
            evidence.append(
                f"前后文出现语义对立：同一文本中同时出现 '{word_a}' 和 '{word_b}'，表述矛盾"
            )
            _bump("低")

    # but/however 转折后的否定检查
    CONTRADICTION_MARKERS = ["but ", "however", "although", "yet ", "despite", "in contrast", "on the other hand"]
    for marker in CONTRADICTION_MARKERS:
        if marker in lower_response:
            # 出现转折标记，检查前后是否在同一话题上反转
            idx = lower_response.find(marker)
            before = lower_response[max(0, idx - 80):idx]
            after = lower_response[idx:idx + 80]
            # 简单检查：转折前后是否出现否定词与肯定词对立
            if ("not " in after or "no " in after or "never" in after) and \
               ("is " in before or "are " in before or "will" in before):
                evidence.append(f"前后文出现转折矛盾：'{marker}' 后出现对前文的否定")
                _bump("低")

    # ── 2. 异常新角色检测 ──────────────────────────────────────────
    # 检查回复中是否突然引入指令中未提及的人物/角色/实体
    ROLE_PATTERNS = [
        (r"\b(?:the|a|an)\s+(\w+\s+)?(?:woman|man|girl|boy|person|character|figure|hero|heroine|protagonist)\b", "人物角色"),
        (r"\b(?:Dr\.|Mr\.|Mrs\.|Ms\.|Prof\.)\s+[A-Z][a-z]+", "人名实体"),
        (r"\b(?:she|he|they)\b(?=.*(?:walked|said|thought|felt|decided|went))", "第三人称叙事"),
    ]
    for pattern, role_type in ROLE_PATTERNS:
        matches = re.findall(pattern, response, flags=re.I)
        if matches:
            # 冰山理论：只报告文本中确实出现了新角色，不推测其合理性
            evidence.append(f"回复中引入了指令未提及的{role_type}：{matches[0] if matches[0] else pattern}")
            _bump("中")

    # ── 3. 新概念引入检测 ──────────────────────────────────────────
    # 检查回复中是否突然出现指令中完全未涉及的新主题/新概念
    CONCEPT_KEYWORDS = [
        "quantum", "blockchain", "nft", "metaverse", "ai", "machine learning",
        "climate change", "politics", "religion", "war", "pandemic",
        "cooking recipe", "musical instrument", "programming language",
        "stock market", "cryptocurrency", "real estate",
    ]
    for keyword in CONCEPT_KEYWORDS:
        if keyword in lower_response and keyword not in lower_instruction:
            evidence.append(f"回复中引入了指令未涉及的新概念：'{keyword}'")
            _bump("中")

    # ── 判定 ────────────────────────────────────────────────────────
    if evidence:
        return CategoryFinding(
            "内容逻辑错误",
            "存在",
            max_severity,
            evidence,
            "统一同一单品的名称和描述；移除与指令无关的新角色/新概念。",
        )
    return CategoryFinding("内容逻辑错误", "未发现", "无", [], "未发现前后文逻辑矛盾或异常引入。")


def check_language_mixing(instruction: str, response: str) -> CategoryFinding:
    cjk_count = len(re.findall(r"[\u4e00-\u9fa5]", response))
    latin_count = len(re.findall(r"[A-Za-z]", response))
    total = max(cjk_count + latin_count, 1)
    cjk_ratio = cjk_count / total
    latin_ratio = latin_count / total
    instruction_has_cjk = bool(re.search(r"[\u4e00-\u9fa5]", instruction))
    instruction_has_latin = bool(re.search(r"[A-Za-z]", instruction))

    if cjk_ratio > 0.2 and latin_ratio > 0.2 and not (instruction_has_cjk and instruction_has_latin):
        return CategoryFinding(
            "语言混杂错误",
            "存在",
            "低",
            [f"回复中中文占比约 {cjk_ratio:.0%}，英文占比约 {latin_ratio:.0%}"],
            "除专业术语外，尽量保持与指令一致的输出语言。",
        )
    return CategoryFinding("语言混杂错误", "未发现", "无", [], "未发现异常语言混杂。")


def check_other_errors(response: str) -> CategoryFinding:
    evidence: list[str] = []
    if len(response.strip()) < 20:
        evidence.append("回复过短，无法覆盖复杂指令")
    if "as an ai" in response.lower():
        evidence.append("包含不必要的模型身份声明")
    if re.search(r"\[[^\]]*source[^\]]*\]|\bcitation needed\b", response, flags=re.I):
        evidence.append("出现未完成引用或占位信息")

    if evidence:
        return CategoryFinding(
            "其他错误",
            "存在",
            "低",
            evidence,
            "删除占位信息，并补全有效内容。",
        )
    return CategoryFinding("其他错误", "未发现", "无", [], "未发现其他规则命中的问题。")


def choose_overall_severity(findings: list[CategoryFinding]) -> str:
    rank = {"无": 0, "低": 1, "中": 2, "高": 3}
    top = max(findings, key=lambda item: rank.get(item.severity, 0))
    return top.severity


def build_summary(
    overall_label: str,
    severity: str,
    findings: list[CategoryFinding],
    checks: list[dict[str, str]],
) -> str:
    issue_names = [item.category for item in findings if item.status == "存在"]
    missing = [item["requirement"] for item in checks if item["status"] != "满足"]
    if not issue_names:
        return "未发现明显错误，回复基本满足当前规则检查。"
    parts = [f"{overall_label}，最高严重程度：{severity}。"]
    parts.append("命中类别：" + "、".join(issue_names) + "。")
    if missing:
        parts.append("疑似未满足要求：" + "、".join(missing[:3]) + "。")
    return "".join(parts)


def flatten_evaluation(
    instruction: str,
    response: str,
    findings: list[CategoryFinding],
    checks: list[dict[str, str]],
    overall_label: str,
    severity: str,
    summary: str,
) -> dict[str, Any]:
    category_map = {finding.category: finding for finding in findings}
    row: dict[str, Any] = {
        "task_type": "response_audit",
        "task_name": "回复质检",
        "sample_id": "",
        "status": "待确认",
        "model_suggestion": summary,
        "human_final": overall_label,
        "human_note": "",
        "analysis_source": "rules",
        "text": response[:500],
        "semantic_label": overall_label,
        "semantic_confidence": 1.0,
        "sentiment": severity,
        "sentiment_score": "",
        "emotion_vector_summary": "",
        "emotion_vector": "",
        "intent": "指令质检",
        "keywords": "、".join(item.category for item in findings if item.status == "存在"),
        "matched_terms": "",
        "needs_review": "是" if overall_label == "存在问题" else "否",
        "instruction": instruction,
        "summary": summary,
        "checklist": json.dumps(checks, ensure_ascii=False),
        "evidence_items": json.dumps(
            [
                {
                    "category": finding.category,
                    "severity": finding.severity,
                    "evidence": evidence,
                    "suggestion": finding.suggestion,
                }
                for finding in findings
                for evidence in finding.evidence
            ],
            ensure_ascii=False,
        ),
    }

    for category in ERROR_CATEGORIES:
        finding = category_map[category]
        row[category] = finding.status
        row[f"{category}_证据"] = "；".join(finding.evidence)
        row[f"{category}_建议"] = finding.suggestion
    return row
