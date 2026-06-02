from __future__ import annotations

import argparse
import json
import mimetypes
import re
import socket
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .analyzer import analyze_text, load_labels, result_to_row
from .annotation_tasks import (
    build_annotation_repair_messages,
    build_instruction_dimensions_messages,
    build_judgement_review_messages,
    build_translation_grammar_messages,
    evaluate_instruction_dimensions,
    evaluate_judgement_review,
    evaluate_translation_grammar,
    infer_task_type_from_headers,
    instruction_dimensions_from_model_text,
    judgement_review_from_model_text,
    translation_grammar_from_model_text,
)
from .automation import discover_annotation_page, run_annotation_automation
from .cli import write_outputs
from .evaluator import (
    build_json_repair_messages,
    build_llm_evaluation_messages,
    evaluate_instruction_response,
    evaluation_from_model_text,
)
from .local_api import (
    chat_completion,
    load_local_api_config,
    sanitize_config,
    save_local_api_config,
    test_local_api,
)
from .ocr import recognize_from_screenshot
from .web_auto_flow import run_web_auto_flow


PROJECT_ROOT = Path(__file__).resolve().parents[2]
UI_ROOT = PROJECT_ROOT / "web"
LABELS_PATH = PROJECT_ROOT / "config" / "labels.json"
LOCAL_API_CONFIG_PATH = PROJECT_ROOT / "config" / "local_api.json"
OUTPUTS_ROOT = PROJECT_ROOT / "outputs"


class WebHandler(BaseHTTPRequestHandler):
    server_version = "TextLabelAssistant/1.0"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self.send_json(
                {
                    "ok": True,
                    "labels": load_labels(LABELS_PATH),
                    "local_api": sanitize_config(load_local_api_config(LOCAL_API_CONFIG_PATH)),
                }
            )
            return
        if parsed.path == "/api/labels":
            self.send_json({"labels": load_labels(LABELS_PATH)})
            return
        if parsed.path == "/api/local-api":
            self.send_json({"config": sanitize_config(load_local_api_config(LOCAL_API_CONFIG_PATH))})
            return

        path = "/index.html" if parsed.path == "/" else parsed.path
        self.send_static(path)

    def do_POST(self) -> None:
        try:
            if self.path == "/api/analyze-text":
                self.handle_analyze_text()
            elif self.path == "/api/analyze-rows":
                self.handle_analyze_rows()
            elif self.path == "/api/crawl":
                self.handle_crawl()
            elif self.path == "/api/evaluate-response":
                self.handle_evaluate_response()
            elif self.path == "/api/evaluate-judgement":
                self.handle_evaluate_judgement()
            elif self.path == "/api/evaluate-instruction-dimensions":
                self.handle_evaluate_instruction_dimensions()
            elif self.path == "/api/evaluate-translation":
                self.handle_evaluate_translation()
            elif self.path == "/api/analyze-image":
                self.handle_analyze_image()
            elif self.path == "/api/automation-run":
                self.handle_automation_run()
            elif self.path == "/api/automation-discover":
                self.handle_automation_discover()
            elif self.path == "/api/web-auto-flow":
                self.handle_web_auto_flow()
            elif self.path == "/api/labels":
                self.handle_save_labels()
            elif self.path == "/api/local-api":
                self.handle_save_local_api()
            elif self.path == "/api/local-api/test":
                self.handle_test_local_api()
            else:
                self.send_json({"error": "接口不存在"}, status=404)
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=500)

    def handle_analyze_text(self) -> None:
        payload = self.read_json()
        text = str(payload.get("text", ""))
        chunks = [item.strip() for item in re.split(r"\n\s*\n|[\r\n]+", text) if item.strip()]
        labels = load_labels(LABELS_PATH)
        rows: list[dict[str, Any]] = []

        for index, chunk in enumerate(chunks, start=1):
            result = analyze_text(chunk, labels)
            rows.append(result_to_row(result, extra={"id": str(index), "source": "text"}))

        saved = save_result_files(rows, "ui_text")
        self.send_json({"rows": rows, "saved": saved})

    def handle_analyze_rows(self) -> None:
        payload = self.read_json()
        text_column = str(payload.get("text_column") or "text")
        task_type = str(payload.get("task_type") or "semantic_text")
        source_rows = payload.get("rows", [])
        if not isinstance(source_rows, list):
            raise ValueError("rows 必须是数组")
        if task_type == "auto":
            headers = set()
            for source_row in source_rows:
                if isinstance(source_row, dict):
                    headers.update(str(key) for key in source_row.keys())
            task_type = infer_task_type_from_headers(headers)

        if task_type != "semantic_text":
            annotations = self.evaluate_task_rows(
                task_type,
                source_rows,
                use_local_api=bool(payload.get("use_local_api", False)),
            )
            rows = [item["row"] for item in annotations]
            saved = save_result_files(rows, f"ui_{task_type}")
            self.send_json({"task_type": task_type, "annotations": annotations, "rows": rows, "saved": saved})
            return

        labels = load_labels(LABELS_PATH)
        rows: list[dict[str, Any]] = []
        for index, source_row in enumerate(source_rows, start=1):
            if not isinstance(source_row, dict):
                continue
            text = str(source_row.get(text_column, ""))
            if not text.strip():
                continue
            extra = {
                str(key): value
                for key, value in source_row.items()
                if str(key) != text_column
            }
            extra.setdefault("id", str(index))
            result = analyze_text(text, labels)
            rows.append(result_to_row(result, extra=extra))

        saved = save_result_files(rows, "ui_csv")
        self.send_json({"rows": rows, "saved": saved})

    def handle_crawl(self) -> None:
        try:
            from .crawler import crawl_urls
        except ModuleNotFoundError as exc:
            if exc.name == "playwright":
                raise RuntimeError("缺少 Playwright，请运行：python -m pip install -r requirements.txt") from exc
            raise

        payload = self.read_json()
        urls = normalize_urls(payload.get("urls", []))
        if not urls:
            raise ValueError("请输入至少一个 http/https 地址")

        max_pages = clamp_int(payload.get("max_pages", 5), 1, 30)
        wait = clamp_float(payload.get("wait", 1.5), 0, 15)
        delay = clamp_float(payload.get("delay", 0.5), 0, 10)
        labels = load_labels(LABELS_PATH)
        do_screenshot = bool(payload.get("screenshot", False))

        pages = crawl_urls(
            urls,
            max_pages=max_pages,
            delay=delay,
            wait=wait,
            headful=bool(payload.get("headful", False)),
            follow_links=bool(payload.get("follow_links", False)),
            same_domain=not bool(payload.get("allow_cross_domain", False)),
            browser_channel=str(payload.get("browser_channel") or "auto"),
            screenshot=do_screenshot,
            auto_scroll=bool(payload.get("auto_scroll", False)),
            scroll_times=clamp_int(payload.get("scroll_times", 3), 1, 20, 3),
            scroll_wait=clamp_float(payload.get("scroll_wait", 1.0), 0, 10, 1.0),
            click_selectors=str(payload.get("click_selectors", "")),
            wait_selector=str(payload.get("wait_selector", "")),
            wait_until=str(payload.get("wait_until") or "domcontentloaded"),
        )

        # 自动加载模型 API 配置（截图时自动进行 OCR + AI 分析）
        config = None
        if do_screenshot:
            try:
                loaded = load_local_api_config(LOCAL_API_CONFIG_PATH)
                if loaded.get("enabled"):
                    config = loaded
            except Exception:
                pass

        rows: list[dict[str, Any]] = []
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
            if do_screenshot and page.screenshot_b64:
                row["screenshot"] = page.screenshot_b64
            if ocr_text:
                row["ocr_text"] = ocr_text
            rows.append(row)

        saved = save_result_files(rows, "ui_crawl")
        self.send_json({"rows": rows, "saved": saved})

    def handle_evaluate_response(self) -> None:
        payload = self.read_json()
        instruction = str(payload.get("instruction", ""))
        response = str(payload.get("response", ""))
        if not instruction.strip():
            raise ValueError("请输入指令")
        if not response.strip():
            raise ValueError("请输入回复")

        if bool(payload.get("use_local_api", False)):
            config = load_local_api_config(LOCAL_API_CONFIG_PATH)
            if not config.get("enabled"):
                raise ValueError("本地 API 未启用，请先在右侧保存配置")
            model_text = chat_completion(
                config,
                build_llm_evaluation_messages(
                    instruction,
                    response,
                    system_prompt=str(config.get("system_prompt") or ""),
                ),
            )
            try:
                evaluation = evaluation_from_model_text(instruction, response, model_text)
            except ValueError as first_error:
                try:
                    repair_text = chat_completion(config, build_json_repair_messages(model_text))
                    evaluation = evaluation_from_model_text(instruction, response, repair_text)
                    evaluation["json_repaired"] = True
                    evaluation["row"]["json_repaired"] = "是"
                except Exception as repair_error:
                    evaluation = evaluate_instruction_response(instruction, response)
                    evaluation["analysis_source"] = "rules_fallback"
                    evaluation["json_repaired"] = False
                    evaluation["parse_error"] = str(first_error)
                    evaluation["repair_error"] = str(repair_error)
                    evaluation["model_raw_preview"] = model_text[:1000]
                    evaluation["summary"] = (
                        "模型 API 未返回可解析 JSON，系统已自动回退到规则质检。"
                        + evaluation["summary"]
                    )
                    evaluation["row"]["summary"] = evaluation["summary"]
                    evaluation["row"]["analysis_source"] = "rules_fallback"
                    evaluation["row"]["model_parse_error"] = str(first_error)
                    evaluation["row"]["model_repair_error"] = str(repair_error)
                    evaluation["row"]["model_raw_preview"] = model_text[:1000]
            evaluation["local_api"] = {
                "used": True,
                "model": config.get("model"),
                "base_url": config.get("base_url"),
            }
        else:
            evaluation = evaluate_instruction_response(instruction, response)
            evaluation["local_api"] = {"used": False}

        evaluation["task_type"] = "response_audit"
        evaluation["sample_id"] = str(payload.get("sample_id") or "")
        evaluation["row"]["sample_id"] = evaluation["sample_id"]
        saved = save_result_files([evaluation["row"]], "ui_evaluation")
        evaluation["rows"] = [evaluation["row"]]
        evaluation["annotations"] = [annotation_payload(evaluation)]
        evaluation["saved"] = saved
        self.send_json(evaluation)

    def handle_evaluate_judgement(self) -> None:
        payload = self.read_json()
        instruction = str(payload.get("instruction", ""))
        response = str(payload.get("response", ""))
        judgement = str(payload.get("judgement", ""))
        if not instruction.strip():
            raise ValueError("请输入指令")
        if not response.strip():
            raise ValueError("请输入回复")
        if not judgement.strip():
            raise ValueError("请输入 judgement")

        evaluation = self.evaluate_single_judgement(
            instruction,
            response,
            judgement,
            use_local_api=bool(payload.get("use_local_api", False)),
            sample_id=str(payload.get("sample_id") or ""),
        )
        saved = save_result_files([evaluation["row"]], "ui_judgement_review")
        evaluation["rows"] = [evaluation["row"]]
        evaluation["annotations"] = [annotation_payload(evaluation)]
        evaluation["saved"] = saved
        self.send_json(evaluation)

    def handle_evaluate_instruction_dimensions(self) -> None:
        payload = self.read_json()
        instruction = str(payload.get("instruction", ""))
        if not instruction.strip():
            raise ValueError("请输入指令")

        evaluation = self.evaluate_single_instruction_dimensions(
            instruction,
            use_local_api=bool(payload.get("use_local_api", False)),
            sample_id=str(payload.get("sample_id") or ""),
        )
        saved = save_result_files([evaluation["row"]], "ui_instruction_dimensions")
        evaluation["rows"] = [evaluation["row"]]
        evaluation["annotations"] = [annotation_payload(evaluation)]
        evaluation["saved"] = saved
        self.send_json(evaluation)

    def handle_evaluate_translation(self) -> None:
        payload = self.read_json()
        source_text = str(payload.get("source_text", ""))
        translated_text = str(payload.get("translated_text", ""))
        if not source_text.strip():
            raise ValueError("请输入中文原文")
        if not translated_text.strip():
            raise ValueError("请输入英文译文")

        evaluation = self.evaluate_single_translation(
            source_text,
            translated_text,
            use_local_api=bool(payload.get("use_local_api", False)),
            sample_id=str(payload.get("sample_id") or ""),
        )
        saved = save_result_files([evaluation["row"]], "ui_translation_grammar")
        evaluation["rows"] = [evaluation["row"]]
        evaluation["annotations"] = [annotation_payload(evaluation)]
        evaluation["saved"] = saved
        self.send_json(evaluation)

    def handle_analyze_image(self) -> None:
        payload = self.read_json()
        image_b64 = str(payload.get("image", ""))
        instruction = str(payload.get("instruction", ""))

        if not image_b64.strip():
            raise ValueError("请上传图片")

        # 去掉 data:image/xxx;base64, 前缀
        if "," in image_b64:
            image_b64 = image_b64.split(",", 1)[1]

        config = load_local_api_config(LOCAL_API_CONFIG_PATH)
        if not config.get("enabled"):
            raise ValueError("请先在右侧启用并配置模型 API")

        # AI 视觉识别
        ocr_text = ""
        try:
            ocr_text = recognize_from_screenshot(config, image_b64, instruction=instruction)
        except Exception as exc:
            raise RuntimeError(f"AI 识别失败：{exc}") from exc

        # 语义分析
        labels = load_labels(LABELS_PATH)
        result = analyze_text(ocr_text, labels) if ocr_text else None

        row = {}
        if result:
            row = result_to_row(result, extra={"source": "image_upload"})

        self.send_json({
            "ocr_text": ocr_text,
            "row": row,
            "rows": [row] if row else [],
        })

    def handle_automation_run(self) -> None:
        payload = self.read_json()
        task_type = str(payload.get("task_type") or "judgement_review")
        use_local_api = bool(payload.get("use_local_api", False))

        def annotate(source_row: dict[str, Any], index: int) -> dict[str, Any] | None:
            source_row = dict(source_row)
            source_row.setdefault("sample_id", str(index))
            annotations = self.evaluate_task_rows(task_type, [source_row], use_local_api=use_local_api)
            return annotations[0] if annotations else None

        result = run_annotation_automation(payload, annotate)
        saved = save_result_files(result["rows"], "ui_automation")
        result["saved"] = saved
        self.send_json(result)

    def handle_automation_discover(self) -> None:
        payload = self.read_json()
        result = discover_annotation_page(payload)
        self.send_json(result)

    def handle_web_auto_flow(self) -> None:
        payload = self.read_json()
        use_local_api = bool(payload.get("use_local_api", False))
        config = load_local_api_config(LOCAL_API_CONFIG_PATH) if use_local_api else None

        def analyze_semantic_text(text: str) -> dict[str, Any]:
            labels = load_labels(LABELS_PATH)
            result = analyze_text(text, labels)
            row = result_to_row(result, extra={"source": "web_auto_flow"})
            row["task_type"] = "semantic_text"
            return row

        result = run_web_auto_flow(
            payload,
            api_config=config,
            evaluate_task_rows=self.evaluate_task_rows,
            analyze_semantic_text=analyze_semantic_text,
        )
        saved = save_result_files(result["rows"], "ui_web_auto_flow")
        result["saved"] = saved
        result.setdefault("events", []).append(
            {
                "sample_id": "page",
                "status": "saved",
                "message": f"结果已保存：{saved.get('csv', '')}",
            }
        )
        self.send_json(result)

    def evaluate_task_rows(
        self,
        task_type: str,
        source_rows: list[Any],
        use_local_api: bool,
    ) -> list[dict[str, Any]]:
        annotations: list[dict[str, Any]] = []
        for index, source_row in enumerate(source_rows, start=1):
            if not isinstance(source_row, dict):
                continue
            sample_id = str(first_value(source_row, ["sample_id", "id", "ID", "编号"]) or index)
            if task_type == "judgement_review":
                instruction = str(first_value(source_row, ["instruction", "指令"]) or "")
                response = str(first_value(source_row, ["response", "回复"]) or "")
                judgement = str(first_value(source_row, ["judgement", "judgment", "Judgement", "Judgment"]) or "")
                if instruction.strip() and response.strip() and judgement.strip():
                    annotations.append(
                        self.evaluate_single_judgement(
                            instruction,
                            response,
                            judgement,
                            use_local_api=use_local_api,
                            sample_id=sample_id,
                        )
                    )
            elif task_type == "response_audit":
                instruction = str(first_value(source_row, ["instruction", "指令"]) or "")
                response = str(first_value(source_row, ["response", "回复"]) or "")
                if instruction.strip() and response.strip():
                    annotations.append(
                        self.evaluate_single_response_audit(
                            instruction,
                            response,
                            use_local_api=use_local_api,
                            sample_id=sample_id,
                        )
                    )
            elif task_type == "instruction_dimensions":
                instruction = str(first_value(source_row, ["instruction", "指令", "text", "文本"]) or "")
                if instruction.strip():
                    annotations.append(
                        self.evaluate_single_instruction_dimensions(
                            instruction,
                            use_local_api=use_local_api,
                            sample_id=sample_id,
                        )
                    )
            elif task_type == "translation_grammar":
                source_text = str(first_value(source_row, ["source_text", "source", "中文原文", "原文"]) or "")
                translated_text = str(
                    first_value(source_row, ["translated_text", "translation", "target", "英文译文", "译文"]) or ""
                )
                if source_text.strip() and translated_text.strip():
                    annotations.append(
                        self.evaluate_single_translation(
                            source_text,
                            translated_text,
                            use_local_api=use_local_api,
                            sample_id=sample_id,
                        )
                    )
            else:
                raise ValueError(f"不支持的任务类型：{task_type}")
        return annotations

    def evaluate_single_response_audit(
        self,
        instruction: str,
        response: str,
        use_local_api: bool,
        sample_id: str = "",
    ) -> dict[str, Any]:
        if use_local_api:
            config = load_local_api_config(LOCAL_API_CONFIG_PATH)
            if not config.get("enabled"):
                raise ValueError("模型 API 未启用，请先在右侧保存配置")
            model_text = chat_completion(
                config,
                build_llm_evaluation_messages(
                    instruction,
                    response,
                    system_prompt=str(config.get("system_prompt") or ""),
                ),
            )
            try:
                evaluation = evaluation_from_model_text(instruction, response, model_text)
            except ValueError as first_error:
                try:
                    repair_text = chat_completion(config, build_json_repair_messages(model_text))
                    evaluation = evaluation_from_model_text(instruction, response, repair_text)
                    evaluation["json_repaired"] = True
                    evaluation["row"]["json_repaired"] = "是"
                except Exception as repair_error:
                    evaluation = evaluate_instruction_response(instruction, response)
                    evaluation["analysis_source"] = "rules_fallback"
                    evaluation["parse_error"] = str(first_error)
                    evaluation["repair_error"] = str(repair_error)
                    evaluation["model_raw_preview"] = model_text[:1000]
                    evaluation["row"]["analysis_source"] = "rules_fallback"
                    evaluation["row"]["model_parse_error"] = str(first_error)
                    evaluation["row"]["model_repair_error"] = str(repair_error)
                    evaluation["row"]["model_raw_preview"] = model_text[:1000]
        else:
            evaluation = evaluate_instruction_response(instruction, response)
        evaluation["task_type"] = "response_audit"
        evaluation["sample_id"] = sample_id
        evaluation["row"]["sample_id"] = sample_id
        evaluation["row"]["human_final"] = evaluation["row"].get("human_final") or evaluation.get("overall_label", "")
        return evaluation

    def evaluate_single_judgement(
        self,
        instruction: str,
        response: str,
        judgement: str,
        use_local_api: bool,
        sample_id: str = "",
    ) -> dict[str, Any]:
        if not use_local_api:
            return evaluate_judgement_review(instruction, response, judgement, sample_id=sample_id)

        config = load_local_api_config(LOCAL_API_CONFIG_PATH)
        if not config.get("enabled"):
            raise ValueError("模型 API 未启用，请先在右侧保存配置")
        model_text = chat_completion(
            config,
            build_judgement_review_messages(
                instruction,
                response,
                judgement,
                system_prompt=str(config.get("system_prompt") or ""),
            ),
        )
        try:
            return judgement_review_from_model_text(instruction, response, judgement, model_text, sample_id=sample_id)
        except ValueError as first_error:
            try:
                repair_text = chat_completion(config, build_annotation_repair_messages(model_text, "judgement_review"))
                evaluation = judgement_review_from_model_text(instruction, response, judgement, repair_text, sample_id=sample_id)
                evaluation["json_repaired"] = True
                evaluation["row"]["json_repaired"] = "是"
                return evaluation
            except Exception as repair_error:
                evaluation = evaluate_judgement_review(instruction, response, judgement, sample_id=sample_id)
                attach_model_fallback(evaluation, first_error, repair_error, model_text)
                return evaluation

    def evaluate_single_instruction_dimensions(
        self,
        instruction: str,
        use_local_api: bool,
        sample_id: str = "",
    ) -> dict[str, Any]:
        if not use_local_api:
            return evaluate_instruction_dimensions(instruction, sample_id=sample_id)

        config = load_local_api_config(LOCAL_API_CONFIG_PATH)
        if not config.get("enabled"):
            raise ValueError("模型 API 未启用，请先在右侧保存配置")
        model_text = chat_completion(
            config,
            build_instruction_dimensions_messages(
                instruction,
                system_prompt=str(config.get("system_prompt") or ""),
            ),
        )
        try:
            return instruction_dimensions_from_model_text(instruction, model_text, sample_id=sample_id)
        except ValueError as first_error:
            try:
                repair_text = chat_completion(config, build_annotation_repair_messages(model_text, "instruction_dimensions"))
                evaluation = instruction_dimensions_from_model_text(instruction, repair_text, sample_id=sample_id)
                evaluation["json_repaired"] = True
                evaluation["row"]["json_repaired"] = "是"
                return evaluation
            except Exception as repair_error:
                evaluation = evaluate_instruction_dimensions(instruction, sample_id=sample_id)
                attach_model_fallback(evaluation, first_error, repair_error, model_text)
                return evaluation

    def evaluate_single_translation(
        self,
        source_text: str,
        translated_text: str,
        use_local_api: bool,
        sample_id: str = "",
    ) -> dict[str, Any]:
        if not use_local_api:
            return evaluate_translation_grammar(source_text, translated_text, sample_id=sample_id)

        config = load_local_api_config(LOCAL_API_CONFIG_PATH)
        if not config.get("enabled"):
            raise ValueError("模型 API 未启用，请先在右侧保存配置")
        model_text = chat_completion(
            config,
            build_translation_grammar_messages(
                source_text,
                translated_text,
                system_prompt=str(config.get("system_prompt") or ""),
            ),
        )
        try:
            return translation_grammar_from_model_text(source_text, translated_text, model_text, sample_id=sample_id)
        except ValueError as first_error:
            try:
                repair_text = chat_completion(config, build_annotation_repair_messages(model_text, "translation_grammar"))
                evaluation = translation_grammar_from_model_text(source_text, translated_text, repair_text, sample_id=sample_id)
                evaluation["json_repaired"] = True
                evaluation["row"]["json_repaired"] = "是"
                return evaluation
            except Exception as repair_error:
                evaluation = evaluate_translation_grammar(source_text, translated_text, sample_id=sample_id)
                attach_model_fallback(evaluation, first_error, repair_error, model_text)
                return evaluation

    def handle_save_labels(self) -> None:
        payload = self.read_json()
        labels = payload.get("labels")
        if not isinstance(labels, dict):
            raise ValueError("labels 必须是对象")

        normalized: dict[str, list[str]] = {}
        for label, terms in labels.items():
            if not isinstance(label, str) or not label.strip():
                continue
            if isinstance(terms, str):
                items = re.split(r"[,，、\n]+", terms)
            elif isinstance(terms, list):
                items = [str(item) for item in terms]
            else:
                raise ValueError(f"{label} 的关键词格式不正确")
            normalized[label.strip()] = [item.strip() for item in items if item.strip()]

        if not normalized:
            raise ValueError("至少保留一个标签")

        LABELS_PATH.write_text(
            json.dumps(normalized, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self.send_json({"labels": normalized})

    def handle_save_local_api(self) -> None:
        payload = self.read_json()
        saved = save_local_api_config(LOCAL_API_CONFIG_PATH, payload)
        self.send_json({"config": sanitize_config(saved)})

    def handle_test_local_api(self) -> None:
        payload = self.read_json()
        config = {**load_local_api_config(LOCAL_API_CONFIG_PATH), **payload}
        result = test_local_api(config)
        self.send_json(result)

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw or "{}")

    def send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_static(self, request_path: str) -> None:
        relative = unquote(request_path).lstrip("/")
        target = (UI_ROOT / relative).resolve()
        if target != UI_ROOT and UI_ROOT not in target.parents:
            self.send_response(403)
            self.end_headers()
            return
        if not target.is_file():
            self.send_response(404)
            self.end_headers()
            return

        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        return


def normalize_urls(value: Any) -> list[str]:
    if isinstance(value, str):
        items = re.split(r"[\r\n,，]+", value)
    elif isinstance(value, list):
        items = [str(item) for item in value]
    else:
        items = []

    urls: list[str] = []
    for item in items:
        url = item.strip()
        parsed = urlparse(url)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            urls.append(url)
    return urls


def first_value(row: dict[str, Any], keys: list[str]) -> Any:
    lower_map = {str(key).lower(): value for key, value in row.items()}
    for key in keys:
        if key in row and str(row[key]).strip():
            return row[key]
        lowered = key.lower()
        if lowered in lower_map and str(lower_map[lowered]).strip():
            return lower_map[lowered]
    return ""


def attach_model_fallback(
    evaluation: dict[str, Any],
    first_error: Exception,
    repair_error: Exception,
    model_text: str,
) -> None:
    evaluation["analysis_source"] = "rules_fallback"
    evaluation["json_repaired"] = False
    evaluation["parse_error"] = str(first_error)
    evaluation["repair_error"] = str(repair_error)
    evaluation["model_raw_preview"] = model_text[:1000]
    row = evaluation.get("row", {})
    if isinstance(row, dict):
        row["analysis_source"] = "rules_fallback"
        row["model_parse_error"] = str(first_error)
        row["model_repair_error"] = str(repair_error)
        row["model_raw_preview"] = model_text[:1000]


def annotation_payload(evaluation: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in evaluation.items()
        if key not in {"rows", "annotations", "saved"}
    }


def save_result_files(rows: list[dict[str, Any]], stem: str) -> dict[str, str]:
    OUTPUTS_ROOT.mkdir(parents=True, exist_ok=True)
    csv_path = OUTPUTS_ROOT / f"{stem}.csv"
    jsonl_path = OUTPUTS_ROOT / f"{stem}.jsonl"
    if rows:
        write_outputs(rows, str(csv_path), str(jsonl_path))
    return {
        "csv": str(csv_path),
        "jsonl": str(jsonl_path),
    }


def clamp_int(value: Any, minimum: int, maximum: int, default: int | None = None) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = minimum if default is None else default
    return max(minimum, min(maximum, parsed))


def clamp_float(value: Any, minimum: float, maximum: float, default: float | None = None) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = minimum if default is None else default
    return max(minimum, min(maximum, parsed))


def find_available_port(host: str, preferred_port: int) -> int:
    for port in range(preferred_port, preferred_port + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
            except OSError:
                continue
            return port
    raise RuntimeError("没有找到可用端口")


def run_server(host: str, port: int, open_browser: bool) -> None:
    actual_port = find_available_port(host, port)
    url = f"http://{host}:{actual_port}"
    httpd = ThreadingHTTPServer((host, actual_port), WebHandler)
    print(f"UI 服务已启动：{url}")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    httpd.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description="启动文本语义预标注 Web UI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    run_server(args.host, args.port, open_browser=not args.no_browser)
