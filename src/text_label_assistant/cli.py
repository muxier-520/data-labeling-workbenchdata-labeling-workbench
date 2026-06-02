from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from .analyzer import analyze_text, load_labels, result_to_row


DEFAULT_LABELS = Path(__file__).resolve().parent.parent.parent / "config" / "labels.json"


def main() -> None:
    parser = argparse.ArgumentParser(description="文本语义预标注与浏览器采集助手")
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze_parser = subparsers.add_parser("analyze", help="分析 CSV 文本")
    analyze_parser.add_argument("--input", required=True, help="输入 CSV 文件")
    analyze_parser.add_argument("--text-column", default="text", help="文本列名")
    analyze_parser.add_argument("--labels", default=str(DEFAULT_LABELS), help="标签关键词配置")
    analyze_parser.add_argument("--out", default="outputs/analysis.csv", help="输出 CSV")
    analyze_parser.add_argument("--jsonl", default="", help="可选 JSONL 输出")

    crawl_parser = subparsers.add_parser("crawl", help="抓取授权网页并分析")
    crawl_parser.add_argument("--urls", required=True, help="URL 列表文件")
    crawl_parser.add_argument("--labels", default=str(DEFAULT_LABELS), help="标签关键词配置")
    crawl_parser.add_argument("--out", default="outputs/crawl.csv", help="输出 CSV")
    crawl_parser.add_argument("--jsonl", default="", help="可选 JSONL 输出")
    crawl_parser.add_argument("--max-pages", type=int, default=20, help="最多抓取页面数")
    crawl_parser.add_argument("--delay", type=float, default=1.0, help="页面间隔秒数")
    crawl_parser.add_argument("--wait", type=float, default=3.0, help="页面加载后等待秒数")
    crawl_parser.add_argument("--headful", action="store_true", help="打开可见浏览器窗口")
    crawl_parser.add_argument("--follow-links", action="store_true", help="继续抓取页面内链接")
    crawl_parser.add_argument("--allow-cross-domain", action="store_true", help="允许跨域链接")
    crawl_parser.add_argument(
        "--browser-channel",
        default="auto",
        help="浏览器通道：auto、msedge、chrome。默认先尝试 Playwright Chromium，再尝试本机 Edge/Chrome",
    )

    args = parser.parse_args()
    if args.command == "analyze":
        run_analyze(args)
    elif args.command == "crawl":
        run_crawl(args)


def run_analyze(args: argparse.Namespace) -> None:
    labels = load_labels(args.labels)
    rows: list[dict[str, Any]] = []

    with open(args.input, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if args.text_column not in (reader.fieldnames or []):
            raise SystemExit(f"找不到文本列：{args.text_column}")
        for source_row in reader:
            text = source_row.get(args.text_column, "")
            result = analyze_text(text, labels)
            extra = {key: value for key, value in source_row.items() if key != args.text_column}
            rows.append(result_to_row(result, extra=extra))

    write_outputs(rows, args.out, args.jsonl)
    print(f"完成分析：{len(rows)} 条，CSV 输出到 {args.out}")


def run_crawl(args: argparse.Namespace) -> None:
    try:
        from .crawler import crawl_urls, read_urls
    except ModuleNotFoundError as exc:
        if exc.name == "playwright":
            raise SystemExit(
                "缺少 Playwright。请先运行：pip install -r requirements.txt，"
                "然后运行：python -m playwright install chromium"
            ) from exc
        raise

    labels = load_labels(args.labels)
    pages = crawl_urls(
        read_urls(args.urls),
        max_pages=args.max_pages,
        delay=args.delay,
        wait=args.wait,
        headful=args.headful,
        follow_links=args.follow_links,
        same_domain=not args.allow_cross_domain,
        browser_channel=args.browser_channel,
    )

    rows: list[dict[str, Any]] = []
    for page in pages:
        result = analyze_text(page.text, labels)
        rows.append(result_to_row(result, extra={"url": page.url, "title": page.title}))

    write_outputs(rows, args.out, args.jsonl)
    print(f"完成抓取与分析：{len(rows)} 页，CSV 输出到 {args.out}")


def write_outputs(rows: list[dict[str, Any]], csv_path: str, jsonl_path: str = "") -> None:
    Path(csv_path).parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return

    fieldnames = list(rows[0].keys())
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    if jsonl_path:
        Path(jsonl_path).parent.mkdir(parents=True, exist_ok=True)
        with open(jsonl_path, "w", encoding="utf-8", newline="") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
