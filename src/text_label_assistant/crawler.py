from __future__ import annotations

import base64
from dataclasses import dataclass, field
from time import sleep
from typing import Iterable
from urllib.parse import urljoin, urlparse

from playwright._impl._errors import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright


@dataclass
class CrawlPage:
    url: str
    title: str
    text: str
    screenshot_b64: str = ""


def read_urls(path: str) -> list[str]:
    urls: list[str] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                urls.append(line)
    return urls


def crawl_urls(
    seed_urls: Iterable[str],
    *,
    max_pages: int = 20,
    delay: float = 1.0,
    wait: float = 3.0,
    headful: bool = False,
    follow_links: bool = False,
    same_domain: bool = True,
    browser_channel: str = "auto",
    screenshot: bool = False,
    auto_scroll: bool = False,
    scroll_times: int = 3,
    scroll_wait: float = 1.0,
    click_selectors: str = "",
    wait_selector: str = "",
    wait_until: str = "domcontentloaded",
) -> list[CrawlPage]:
    pages: list[CrawlPage] = []
    queue = list(seed_urls)
    visited: set[str] = set()
    seed_domains = {urlparse(url).netloc for url in queue}

    with sync_playwright() as p:
        browser = launch_browser(p, headful=headful, browser_channel=browser_channel)
        page = browser.new_page()

        while queue and len(pages) < max_pages:
            url = queue.pop(0)
            if url in visited:
                continue
            visited.add(url)

            try:
                page.goto(url, wait_until=wait_until, timeout=30000)
                page.wait_for_timeout(int(wait * 1000))

                # 自动滚动
                if auto_scroll:
                    for _ in range(scroll_times):
                        page.evaluate("window.scrollBy(0, window.innerHeight)")
                        page.wait_for_timeout(int(scroll_wait * 1000))

                # 点击展开
                if click_selectors:
                    for selector in click_selectors.split(","):
                        selector = selector.strip()
                        if selector:
                            try:
                                page.click(selector, timeout=3000)
                            except PlaywrightError:
                                pass

                # 等待特定元素
                if wait_selector:
                    try:
                        page.wait_for_selector(wait_selector, timeout=10000)
                    except PlaywrightError:
                        pass

                title = page.title()
                text = visible_text(page)

                # 截图
                screenshot_b64 = ""
                if screenshot:
                    try:
                        img_bytes = page.screenshot(type="png", full_page=False)
                        screenshot_b64 = base64.b64encode(img_bytes).decode("ascii")
                    except Exception:
                        screenshot_b64 = ""

                pages.append(CrawlPage(
                    url=url, title=title, text=text, screenshot_b64=screenshot_b64,
                ))

                if follow_links:
                    for link in collect_links(page, url):
                        parsed = urlparse(link)
                        if same_domain and parsed.netloc not in seed_domains:
                            continue
                        if link not in visited and link not in queue:
                            queue.append(link)
            except Exception as exc:
                pages.append(CrawlPage(url=url, title="抓取失败", text=f"ERROR: {exc}"))

            sleep(delay)

        browser.close()

    return pages


def launch_browser(playwright, *, headful: bool, browser_channel: str):
    headless = not headful
    if browser_channel != "auto":
        return playwright.chromium.launch(channel=browser_channel, headless=headless)

    errors: list[str] = []
    launch_options = [
        {},
        {"channel": "msedge"},
        {"channel": "chrome"},
    ]
    for options in launch_options:
        try:
            return playwright.chromium.launch(headless=headless, **options)
        except PlaywrightError as exc:
            channel = options.get("channel", "playwright chromium")
            errors.append(f"{channel}: {str(exc).splitlines()[0]}")

    raise RuntimeError(
        "无法启动浏览器。请安装 Microsoft Edge/Chrome，"
        "或运行：python -m playwright install chromium。"
        f" 失败详情：{' | '.join(errors)}"
    )


def visible_text(page: Page) -> str:
    return page.evaluate(
        """
        () => {
          const blocked = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'SVG']);
          const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
          const chunks = [];
          while (walker.nextNode()) {
            const node = walker.currentNode;
            const parent = node.parentElement;
            if (!parent || blocked.has(parent.tagName)) continue;
            const style = window.getComputedStyle(parent);
            if (style.display === 'none' || style.visibility === 'hidden') continue;
            const value = node.nodeValue.replace(/\\s+/g, ' ').trim();
            if (value) chunks.push(value);
          }
          return chunks.join('\\n');
        }
        """
    )


def collect_links(page: Page, base_url: str) -> list[str]:
    hrefs = page.evaluate(
        """
        () => Array.from(document.querySelectorAll('a[href]'))
          .map(a => a.getAttribute('href'))
          .filter(Boolean)
        """
    )
    urls: list[str] = []
    for href in hrefs:
        absolute = urljoin(base_url, href)
        parsed = urlparse(absolute)
        if parsed.scheme in {"http", "https"}:
            urls.append(absolute.split("#")[0])
    return urls
