from __future__ import annotations

from typing import Any, Callable

from playwright._impl._errors import Error as PlaywrightError
from playwright.sync_api import Locator, Page, sync_playwright

from .crawler import launch_browser


TASK_FIELDS = {
    "response_audit": ["instruction", "response"],
    "judgement_review": ["instruction", "response", "judgement"],
    "instruction_dimensions": ["instruction"],
    "translation_grammar": ["source_text", "translated_text"],
}


def run_annotation_automation(
    payload: dict[str, Any],
    annotate_row: Callable[[dict[str, Any], int], dict[str, Any] | None],
) -> dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if not url:
        raise ValueError("请输入自动化页面 URL")

    task_type = str(payload.get("task_type") or "judgement_review")
    if task_type not in TASK_FIELDS:
        raise ValueError(f"不支持的自动化任务类型：{task_type}")

    selectors = payload.get("selectors") if isinstance(payload.get("selectors"), dict) else {}
    output_selectors = payload.get("output_selectors") if isinstance(payload.get("output_selectors"), dict) else {}
    row_selector = str(selectors.get("row") or "").strip()
    max_items = clamp_int(payload.get("max_items"), 1, 200, 1)
    wait = clamp_float(payload.get("wait"), 0, 20, 1.0)
    wait_until = str(payload.get("wait_until") or "domcontentloaded")
    browser_channel = str(payload.get("browser_channel") or "auto")
    headful = bool(payload.get("headful", True))
    auto_fill = bool(payload.get("auto_fill", False))
    auto_submit = bool(payload.get("auto_submit", False))
    dry_run = bool(payload.get("dry_run", not auto_fill))
    auto_detect_selectors = bool(payload.get("auto_detect_selectors", False))

    annotations: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    selector_suggestions: dict[str, Any] = {}

    with sync_playwright() as p:
        browser = launch_browser(p, headful=headful, browser_channel=browser_channel)
        page = browser.new_page()
        try:
            page.goto(url, wait_until=wait_until, timeout=45000)
            prepare_page(page, payload, wait)

            if auto_detect_selectors:
                selector_suggestions = discover_selectors(page, task_type)
                selectors = merge_selectors(selectors, selector_suggestions.get("selectors", {}))
                output_selectors = merge_selectors(
                    output_selectors,
                    selector_suggestions.get("output_selectors", {}),
                )
                row_selector = str(selectors.get("row") or "").strip()
                events.append(
                    {
                        "sample_id": "-",
                        "status": "selector_discovery",
                        "message": "已尝试自动识别页面字段",
                    }
                )

            scopes = build_scopes(page, row_selector, max_items)
            if not scopes:
                raise ValueError("没有找到可处理的样本区域，请检查 row selector")

            for index, scope in enumerate(scopes, start=1):
                source_row = extract_source_row(scope, selectors, task_type)
                source_row.setdefault("sample_id", str(index))
                missing = [key for key in TASK_FIELDS[task_type] if not str(source_row.get(key, "")).strip()]
                if missing:
                    events.append(
                        {
                            "sample_id": str(index),
                            "status": "skipped",
                            "message": "缺少字段：" + ", ".join(missing),
                        }
                    )
                    if should_advance(payload):
                        click_optional(page, str(output_selectors.get("next") or ""))
                    continue

                annotation = annotate_row(source_row, index)
                if not annotation:
                    events.append({"sample_id": str(index), "status": "skipped", "message": "未生成标注结果"})
                    continue

                annotations.append(annotation)
                row = annotation.get("row", {})
                if isinstance(row, dict):
                    rows.append(row)

                fill_status = "dry_run"
                if auto_fill and not dry_run:
                    fill_page_outputs(page, scope, output_selectors, annotation)
                    fill_status = "filled"
                    if auto_submit:
                        click_optional(page, str(output_selectors.get("submit") or ""))
                        fill_status = "submitted"

                events.append(
                    {
                        "sample_id": str(index),
                        "status": fill_status,
                        "task_type": task_type,
                        "human_final": str(row.get("human_final") or row.get("semantic_label") or ""),
                    }
                )

                if should_advance(payload):
                    clicked = click_optional(page, str(output_selectors.get("next") or ""))
                    if clicked:
                        page.wait_for_timeout(int(wait * 1000))
                    elif not row_selector:
                        break
        finally:
            browser.close()

    return {
        "task_type": task_type,
        "selector_suggestions": selector_suggestions,
        "annotations": annotations,
        "rows": rows,
        "events": events,
    }


def discover_annotation_page(payload: dict[str, Any]) -> dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if not url:
        raise ValueError("请输入自动化页面 URL")

    task_type = str(payload.get("task_type") or "judgement_review")
    if task_type not in TASK_FIELDS:
        raise ValueError(f"不支持的自动化任务类型：{task_type}")

    wait = clamp_float(payload.get("wait"), 0, 20, 1.0)
    wait_until = str(payload.get("wait_until") or "domcontentloaded")
    browser_channel = str(payload.get("browser_channel") or "auto")
    headful = bool(payload.get("headful", True))

    with sync_playwright() as p:
        browser = launch_browser(p, headful=headful, browser_channel=browser_channel)
        page = browser.new_page()
        try:
            page.goto(url, wait_until=wait_until, timeout=45000)
            prepare_page(page, payload, wait)
            return discover_selectors(page, task_type)
        finally:
            browser.close()


def prepare_page(page: Page, payload: dict[str, Any], wait: float) -> None:
    page.wait_for_timeout(int(wait * 1000))

    if bool(payload.get("auto_scroll", False)):
        scroll_times = clamp_int(payload.get("scroll_times"), 1, 20, 3)
        scroll_wait = clamp_float(payload.get("scroll_wait"), 0, 10, 0.5)
        for _ in range(scroll_times):
            page.evaluate("window.scrollBy(0, window.innerHeight)")
            page.wait_for_timeout(int(scroll_wait * 1000))

    for selector in selector_list(payload.get("pre_click_selectors") or payload.get("click_selectors")):
        click_optional(page, selector)
        page.wait_for_timeout(300)

    wait_selector = str(payload.get("wait_selector") or "").strip()
    if wait_selector:
        try:
            page.wait_for_selector(wait_selector, timeout=10000)
        except PlaywrightError:
            pass

    page.wait_for_timeout(int(wait * 1000))


def build_scopes(page: Page, row_selector: str, max_items: int) -> list[Page | Locator]:
    if row_selector:
        rows = page.locator(row_selector)
        count = min(rows.count(), max_items)
        return [rows.nth(index) for index in range(count)]
    return [page for _ in range(max_items)]


def merge_selectors(primary: dict[str, Any], discovered: Any) -> dict[str, Any]:
    merged = dict(primary)
    if not isinstance(discovered, dict):
        return merged
    for key, value in discovered.items():
        if not str(merged.get(key) or "").strip() and str(value or "").strip():
            merged[key] = value
    return merged


def extract_source_row(scope: Page | Locator, selectors: dict[str, Any], task_type: str) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for field in TASK_FIELDS[task_type]:
        selector = str(selectors.get(field) or "").strip()
        row[field] = read_selector(scope, selector)
    return row


def read_selector(scope: Page | Locator, selector: str) -> str:
    if not selector:
        return ""
    try:
        locator = scope.locator(selector).first
        locator.wait_for(timeout=3000)
        tag_name = str(locator.evaluate("el => el.tagName")).lower()
        if tag_name in {"input", "textarea", "select"}:
            return locator.input_value().strip()
        return locator.inner_text(timeout=3000).strip()
    except Exception:
        return ""


def fill_page_outputs(
    page: Page,
    scope: Page | Locator,
    selectors: dict[str, Any],
    annotation: dict[str, Any],
) -> None:
    row = annotation.get("row", {})
    if not isinstance(row, dict):
        row = {}
    final_value = str(row.get("human_final") or row.get("semantic_label") or "")
    note_value = build_note_text(annotation, row)
    evidence_value = build_evidence_text(annotation, row)

    fill_optional(page, scope, str(selectors.get("final") or ""), final_value)
    fill_optional(page, scope, str(selectors.get("note") or ""), note_value)
    fill_optional(page, scope, str(selectors.get("evidence") or ""), evidence_value)


def fill_optional(page: Page, scope: Page | Locator, selector: str, value: str) -> bool:
    selector = selector.strip()
    if not selector:
        return False
    locator = find_locator(page, scope, selector)
    if locator is None:
        return False
    try:
        tag_name = str(locator.evaluate("el => el.tagName")).lower()
        if tag_name == "select":
            if select_option_flexible(locator, value):
                return True
            return False
        input_type = str(locator.evaluate("el => el.getAttribute('type') || ''")).lower()
        if tag_name == "input" and input_type in {"radio", "checkbox"}:
            locator.check()
        elif str(locator.evaluate("el => el.isContentEditable")).lower() == "true":
            locator.fill(value)
        else:
            locator.fill(value)
        return True
    except Exception:
        try:
            if click_matching_text(locator, value):
                return True
            locator.evaluate(
                "(el, value) => { el.textContent = value; el.value = value; el.dispatchEvent(new Event('input', {bubbles:true})); }",
                value,
            )
            return True
        except Exception:
            return False


def select_option_flexible(locator: Locator, value: str) -> bool:
    try:
        locator.select_option(value=value)
        return True
    except PlaywrightError:
        pass
    try:
        locator.select_option(label=value)
        return True
    except PlaywrightError:
        pass
    try:
        option = locator.locator("option").filter(has_text=value).first
        option_value = str(option.get_attribute("value") or "")
        if option_value:
            locator.select_option(value=option_value)
            return True
    except Exception:
        return False
    return False


def click_matching_text(locator: Locator, value: str) -> bool:
    value = value.strip()
    if not value:
        return False
    try:
        locator.get_by_text(value, exact=True).first.click(timeout=1500)
        return True
    except Exception:
        pass
    try:
        locator.get_by_text(value).first.click(timeout=1500)
        return True
    except Exception:
        return False


def click_optional(page: Page, selector: str) -> bool:
    selector = selector.strip()
    if not selector:
        return False
    try:
        page.locator(selector).first.click(timeout=5000)
        return True
    except Exception:
        return False


def find_locator(page: Page, scope: Page | Locator, selector: str) -> Locator | None:
    for owner in (scope, page):
        try:
            locator = owner.locator(selector).first
            locator.wait_for(timeout=1500)
            return locator
        except Exception:
            continue
    return None


def build_note_text(annotation: dict[str, Any], row: dict[str, Any]) -> str:
    parts = [
        str(row.get("model_suggestion") or ""),
        str(row.get("final_explanation") or ""),
        str(annotation.get("summary") or ""),
        str(annotation.get("final_explanation") or ""),
    ]
    return "\n".join(part for part in parts if part.strip())


def build_evidence_text(annotation: dict[str, Any], row: dict[str, Any]) -> str:
    evidence = row.get("evidence_items") or annotation.get("evidence_items") or ""
    if isinstance(evidence, str):
        return evidence
    if isinstance(evidence, list):
        parts = []
        for item in evidence:
            if isinstance(item, dict):
                text = first_non_empty(item, ["error", "claim", "evidence", "correction", "type"])
                parts.append(str(text or item))
            else:
                parts.append(str(item))
        return "\n".join(part for part in parts if part.strip())
    return str(evidence)


def should_advance(payload: dict[str, Any]) -> bool:
    output_selectors = payload.get("output_selectors") if isinstance(payload.get("output_selectors"), dict) else {}
    return bool(str(output_selectors.get("next") or "").strip())


def discover_selectors(page: Page, task_type: str) -> dict[str, Any]:
    candidates = collect_selector_candidates(page)
    selectors: dict[str, str] = {}
    output_selectors: dict[str, str] = {}

    for field in TASK_FIELDS[task_type]:
        match = best_candidate(candidates, FIELD_KEYWORDS[field], wanted_kinds={"control", "text"})
        if match:
            selectors[field] = match["selector"]

    row_match = best_candidate(candidates, ROW_KEYWORDS, wanted_kinds={"container"})
    if row_match:
        selectors["row"] = row_match["selector"]

    for field, keywords in OUTPUT_KEYWORDS.items():
        wanted = {"button"} if field in {"submit", "next"} else {"control", "button"}
        match = best_candidate(candidates, keywords, wanted_kinds=wanted)
        if match:
            output_selectors[field] = match["selector"]

    return {
        "selectors": selectors,
        "output_selectors": output_selectors,
        "candidates": candidates[:80],
    }


FIELD_KEYWORDS = {
    "instruction": ["指令", "任务要求", "用户要求", "instruction", "prompt", "user prompt"],
    "response": ["回复", "回答", "模型输出", "response", "answer", "assistant"],
    "judgement": ["judgement", "judgment", "评判", "判断", "质检", "分析结果"],
    "source_text": ["中文原文", "原文", "source", "source text", "chinese"],
    "translated_text": ["英文译文", "译文", "translation", "translated", "english"],
}

OUTPUT_KEYWORDS = {
    "final": ["最终结论", "结论", "标注结果", "是否存在问题", "final", "result"],
    "note": ["备注", "说明", "原因", "note", "remark", "comment"],
    "evidence": ["证据", "依据", "错误清单", "evidence", "proof"],
    "submit": ["提交", "完成标注", "提交标注", "submit", "finish"],
    "next": ["下一条", "下一题", "下一个", "next"],
}

ROW_KEYWORDS = ["样本", "任务", "卡片", "sample", "task", "card", "item"]


def best_candidate(
    candidates: list[dict[str, Any]],
    keywords: list[str],
    *,
    wanted_kinds: set[str],
) -> dict[str, Any] | None:
    best: dict[str, Any] | None = None
    best_score = 0
    lowered = [keyword.lower() for keyword in keywords]
    for candidate in candidates:
        kind = str(candidate.get("kind") or "")
        if kind not in wanted_kinds:
            continue
        text = str(candidate.get("text") or "").lower()
        score = 0
        for keyword in lowered:
            if not keyword:
                continue
            keyword_score = metadata_keyword_score(candidate, keyword)
            if keyword_score and keyword in {"指令", "回复", "judgement", "judgment"}:
                keyword_score += 4
            if keyword_score:
                score += keyword_score
            elif kind == "text" and keyword in text:
                score += 6
            elif kind in {"control", "button"} and keyword in text:
                score += 2
        if candidate.get("label"):
            score += 2
        if candidate.get("selector", "").startswith("#"):
            score += 1
        if str(candidate.get("tag") or "") in {"textarea", "select"}:
            score += 2
        if score > best_score:
            best = candidate
            best_score = score
    return best if best_score >= 8 else None


def metadata_keyword_score(candidate: dict[str, Any], keyword: str) -> int:
    label = str(candidate.get("label") or "").lower()
    if keyword in label:
        return 34

    score = 0
    for key in ("data_field", "data_testid", "name", "placeholder", "aria", "id"):
        if keyword in str(candidate.get(key) or "").lower():
            score += 18
    if keyword in str(candidate.get("selector") or "").lower():
        score += 6
    if keyword in str(candidate.get("class_name") or "").lower():
        score += 4
    return score


def collect_selector_candidates(page: Page) -> list[dict[str, Any]]:
    return page.evaluate(
        """
        () => {
          const blocked = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'SVG']);
          const results = [];
          const seen = new Set();
          const cssEscape = (value) => {
            if (window.CSS && CSS.escape) return CSS.escape(value);
            return String(value).replace(/[^a-zA-Z0-9_-]/g, (char) => `\\\\${char}`);
          };
          const attrEscape = (value) => String(value).replace(/\\\\/g, '\\\\\\\\').replace(/"/g, '\\\\"');
          const safeText = (node) => {
            if (!node) return '';
            const value = node.innerText ?? node.textContent ?? node.value ?? node.getAttribute?.('aria-label') ?? '';
            return String(value).replace(/\\s+/g, ' ').trim();
          };
          const safeClass = (el) => {
            const value = el.className;
            if (typeof value === 'string') return value;
            return value?.baseVal || '';
          };
          const isVisible = (el) => {
            const style = window.getComputedStyle(el);
            const rect = el.getBoundingClientRect();
            return style.display !== 'none'
              && style.visibility !== 'hidden'
              && style.opacity !== '0'
              && rect.width > 0
              && rect.height > 0;
          };
          const selectorFor = (el) => {
            if (el.id) return `#${cssEscape(el.id)}`;
            const tag = el.tagName.toLowerCase();
            const attrs = ['data-field', 'data-testid', 'name', 'aria-label', 'placeholder'];
            for (const attr of attrs) {
              const value = el.getAttribute(attr);
              if (value && value.length <= 80) return `${tag}[${attr}="${attrEscape(value)}"]`;
            }
            const path = [];
            let current = el;
            while (current && current.nodeType === 1 && current !== document.body && path.length < 4) {
              const currentTag = current.tagName.toLowerCase();
              let piece = currentTag;
              const classes = Array.from(current.classList || [])
                .filter((item) => item && item.length < 32)
                .slice(0, 2);
              if (classes.length) piece += '.' + classes.map(cssEscape).join('.');
              const parent = current.parentElement;
              if (parent) {
                const siblings = Array.from(parent.children).filter((item) => item.tagName === current.tagName);
                if (siblings.length > 1) piece += `:nth-of-type(${siblings.indexOf(current) + 1})`;
              }
              path.unshift(piece);
              current = parent;
            }
            return path.join(' > ');
          };
          const labelFor = (el) => {
            const id = el.id;
            if (id) {
              const label = document.querySelector(`label[for="${attrEscape(id)}"]`);
              if (label) return safeText(label);
            }
            const wrapped = el.closest('label');
            if (wrapped) return safeText(wrapped);
            const parent = el.parentElement;
            if (parent) {
              const label = parent.querySelector('label');
              if (label) return safeText(label);
              const previous = el.previousElementSibling;
              if (previous) return safeText(previous);
            }
            return '';
          };
          const add = (el, kind) => {
            if (!el || blocked.has(el.tagName) || !isVisible(el)) return;
            const selector = selectorFor(el);
            if (!selector || seen.has(selector)) return;
            seen.add(selector);
            const text = safeText(el).slice(0, 500);
            results.push({
              kind,
              selector,
              tag: el.tagName.toLowerCase(),
              id: el.id || '',
              name: el.getAttribute('name') || '',
              placeholder: el.getAttribute('placeholder') || '',
              aria: el.getAttribute('aria-label') || '',
              data_field: el.getAttribute('data-field') || '',
              data_testid: el.getAttribute('data-testid') || '',
              class_name: safeClass(el),
              label: labelFor(el).replace(/\\s+/g, ' ').trim().slice(0, 300),
              text,
            });
          };
          document.querySelectorAll('textarea,input:not([type="hidden"]),select,[contenteditable="true"]')
            .forEach((el) => add(el, 'control'));
          document.querySelectorAll('button,input[type="button"],input[type="submit"],[role="button"],a')
            .forEach((el) => add(el, 'button'));
          document.querySelectorAll('[data-field],[data-testid],article,section,.sample,.sample-card,.task,.task-card,.row,.card,pre,p,div')
            .forEach((el) => {
              if (results.length > 260) return;
              const text = safeText(el);
              if (text.length >= 8 && text.length <= 12000) {
                add(el, text.length > 1500 || /sample|task|row|card|样本|任务/.test(safeClass(el)) ? 'container' : 'text');
              }
            });
          return results;
        }
        """
    )


def selector_list(value: Any) -> list[str]:
    if isinstance(value, list):
        raw_items = value
    else:
        raw_items = re_split_selectors(str(value or ""))
    return [str(item).strip() for item in raw_items if str(item).strip()]


def re_split_selectors(value: str) -> list[str]:
    separators = ["\n", ";"]
    items = [value]
    for separator in separators:
        next_items: list[str] = []
        for item in items:
            next_items.extend(item.split(separator))
        items = next_items
    return items


def first_non_empty(data: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        value = data.get(key)
        if str(value or "").strip():
            return value
    return ""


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
