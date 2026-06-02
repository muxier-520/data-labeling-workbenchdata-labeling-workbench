from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
import math
import re
from pathlib import Path
from typing import Any


POSITIVE_WORDS = {
    "满意",
    "感谢",
    "认可",
    "顺利",
    "清楚",
    "及时",
    "专业",
    "不错",
    "解决",
    "喜欢",
    "放心",
}

NEGATIVE_WORDS = {
    "不满",
    "投诉",
    "失败",
    "报错",
    "异常",
    "延迟",
    "拖延",
    "退款",
    "质疑",
    "无法",
    "崩溃",
    "破损",
    "污染",
    "担心",
    "焦虑",
    "差",
}

URGENT_WORDS = {"紧急", "马上", "立即", "尽快", "急", "今天", "现在", "催"}
QUESTION_WORDS = {"请问", "怎么", "为什么", "是否", "能不能", "可以吗", "吗", "？", "?"}
UNCERTAINTY_WORDS = {"可能", "大概", "也许", "不确定", "怀疑", "似乎", "是否", "吗", "？", "?"}
SATISFACTION_WORDS = {"满意", "感谢", "认可", "专业", "不错", "放心", "及时"}
COMPLAINT_WORDS = {"投诉", "不满", "退款", "差评", "态度差", "拖延", "没有回复", "质疑"}

STOPWORDS = {
    "一个",
    "这个",
    "那个",
    "我们",
    "你们",
    "他们",
    "进行",
    "需要",
    "可以",
    "没有",
    "因为",
    "所以",
    "如果",
    "但是",
}


@dataclass
class AnalysisResult:
    text: str
    clean_text: str
    semantic_label: str
    semantic_confidence: float
    sentiment: str
    sentiment_score: float
    emotion_vector: dict[str, float]
    intent: str
    keywords: list[str]
    matched_terms: list[str]
    needs_review: bool


def load_labels(path: str | Path) -> dict[str, list[str]]:
    label_path = Path(path)
    with label_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return {str(label): [str(term) for term in terms] for label, terms in data.items()}


def clean_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    text = re.sub(r"[\u200b-\u200f\ufeff]", "", text)
    return text


def analyze_text(text: str, labels: dict[str, list[str]]) -> AnalysisResult:
    cleaned = clean_text(text)
    semantic_label, confidence, matched_terms = classify_semantics(cleaned, labels)
    sentiment, sentiment_score = classify_sentiment(cleaned)
    emotion_vector = build_emotion_vector(cleaned)
    intent = classify_intent(cleaned)
    keywords = extract_keywords(cleaned, labels)
    needs_review = confidence < 0.35 or abs(sentiment_score) < 0.15
    return AnalysisResult(
        text=text,
        clean_text=cleaned,
        semantic_label=semantic_label,
        semantic_confidence=confidence,
        sentiment=sentiment,
        sentiment_score=sentiment_score,
        emotion_vector=emotion_vector,
        intent=intent,
        keywords=keywords,
        matched_terms=matched_terms,
        needs_review=needs_review,
    )


def classify_semantics(text: str, labels: dict[str, list[str]]) -> tuple[str, float, list[str]]:
    scores: list[tuple[str, float, list[str]]] = []
    for label, terms in labels.items():
        matched = [term for term in terms if term and term.lower() in text.lower()]
        if not matched:
            scores.append((label, 0.0, []))
            continue
        raw_score = sum(len(term) for term in matched)
        normalized = raw_score / max(len(text), 1)
        boosted = min(0.98, 0.25 + math.log1p(raw_score) / 4 + normalized)
        scores.append((label, boosted, matched))

    scores.sort(key=lambda item: item[1], reverse=True)
    top_label, top_score, top_terms = scores[0] if scores else ("未分类", 0.0, [])
    if top_score == 0:
        return "未分类", 0.0, []
    return top_label, round(top_score, 3), top_terms


def classify_sentiment(text: str) -> tuple[str, float]:
    positive = sum(1 for word in POSITIVE_WORDS if word in text)
    negative = sum(1 for word in NEGATIVE_WORDS if word in text)
    urgent = sum(1 for word in URGENT_WORDS if word in text)
    score = (positive - negative - urgent * 0.4) / max(positive + negative + urgent, 1)

    if score >= 0.25:
        return "正向", round(score, 3)
    if score <= -0.25:
        return "负向", round(score, 3)
    return "中性/不确定", round(score, 3)


def build_emotion_vector(text: str) -> dict[str, float]:
    positive = count_matches(text, POSITIVE_WORDS)
    negative = count_matches(text, NEGATIVE_WORDS)
    urgent = count_matches(text, URGENT_WORDS)
    uncertain = count_matches(text, UNCERTAINTY_WORDS)
    question = count_matches(text, QUESTION_WORDS)
    satisfaction = count_matches(text, SATISFACTION_WORDS)
    complaint = count_matches(text, COMPLAINT_WORDS)
    exclamation = text.count("!") + text.count("！")

    total = max(positive + negative + urgent + uncertain + question + satisfaction + complaint, 1)
    polarity = (positive - negative - urgent * 0.35) / total
    intensity = min(1.0, (positive + negative + urgent + exclamation) / 4)

    return {
        "positive": round(min(1.0, positive / 2), 3),
        "negative": round(min(1.0, negative / 2), 3),
        "urgency": round(min(1.0, urgent / 2), 3),
        "uncertainty": round(min(1.0, uncertain / 2), 3),
        "questioning": round(min(1.0, question / 2), 3),
        "satisfaction": round(min(1.0, satisfaction / 2), 3),
        "complaint": round(min(1.0, complaint / 2), 3),
        "intensity": round(intensity, 3),
        "polarity": round(max(-1.0, min(1.0, polarity)), 3),
    }


def count_matches(text: str, words: set[str]) -> int:
    return sum(1 for word in words if word and word in text)


def classify_intent(text: str) -> str:
    if any(word in text for word in URGENT_WORDS):
        return "紧急处理"
    if any(word in text for word in QUESTION_WORDS):
        return "询问/求助"
    if any(word in text for word in NEGATIVE_WORDS):
        return "反馈/投诉"
    return "陈述/记录"


def extract_keywords(text: str, labels: dict[str, list[str]] | None = None, limit: int = 8) -> list[str]:
    known_terms: list[str] = []
    if labels:
        for terms in labels.values():
            known_terms.extend(terms)
    known_terms.extend(POSITIVE_WORDS | NEGATIVE_WORDS | URGENT_WORDS | QUESTION_WORDS)

    found: list[str] = []
    for term in sorted(set(known_terms), key=len, reverse=True):
        if term and term in text and term not in found:
            found.append(term)
        if len(found) >= limit:
            return found

    english_terms = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{1,}", text)
    for term in english_terms:
        if term not in found:
            found.append(term)
        if len(found) >= limit:
            return found

    found = [term for term in found if len(term) >= 2 and re.search(r"[\u4e00-\u9fa5A-Za-z0-9]", term)]
    if found:
        return found[:limit]

    chinese_chunks = re.split(r"[，。！？；、,.!?;\s]+", text)
    fallback = [chunk[:12] for chunk in chinese_chunks if 2 <= len(chunk) <= 20 and chunk not in STOPWORDS]
    counts = Counter(fallback)
    for term, _ in counts.most_common(limit - len(found)):
        if term not in found:
            found.append(term)
    return found[:limit]


def result_to_row(result: AnalysisResult, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "text": result.clean_text,
        "semantic_label": result.semantic_label,
        "semantic_confidence": result.semantic_confidence,
        "sentiment": result.sentiment,
        "sentiment_score": result.sentiment_score,
        "emotion_vector_summary": format_emotion_vector(result.emotion_vector),
        "emotion_vector": json.dumps(result.emotion_vector, ensure_ascii=False),
        "intent": result.intent,
        "keywords": "、".join(result.keywords),
        "matched_terms": "、".join(result.matched_terms),
        "needs_review": "是" if result.needs_review else "否",
    }
    if extra:
        row = {**extra, **row}
    return row


def format_emotion_vector(vector: dict[str, float]) -> str:
    labels = [
        ("positive", "正向"),
        ("negative", "负向"),
        ("urgency", "紧急"),
        ("uncertainty", "不确定"),
        ("questioning", "疑问"),
        ("complaint", "投诉"),
        ("polarity", "极性"),
    ]
    return " / ".join(f"{name}:{vector.get(key, 0)}" for key, name in labels)
