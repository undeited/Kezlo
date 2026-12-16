from __future__ import annotations
import argparse
import base64
import ipaddress
import io
import json
import os
import re
import socket
import time
import zipfile
from collections import deque
from pathlib import PurePosixPath
from urllib.parse import urljoin, urlsplit, urldefrag, unquote

from website_cloner import CloneError, _local_path
from kezlo_browser_runtime import BrowserRuntimeError, connect_remote_chromium

MAX_PAGES = 80
MAX_RESOURCES = 500
MAX_FILE_BYTES = 2_900_000 if os.environ.get("VERCEL") else 4_000_000
MAX_TOTAL_BYTES = 2_900_000 if os.environ.get("VERCEL") else 35_000_000
def _max_runtime_seconds() -> int:
    default = 45 if os.environ.get("VERCEL") else 150
    ceiling = 50 if os.environ.get("VERCEL") else 180
    try:
        configured = int(os.environ.get("KEZLO_BROWSER_MAX_RUNTIME_SECONDS", str(default)))
    except ValueError:
        configured = default
    return max(15, min(configured, ceiling))


MAX_RUNTIME_SECONDS = _max_runtime_seconds()
NAVIGATION_TIMEOUT_MS = 18000
TEXT_TYPES = {"text/html", "application/xhtml+xml", "text/css", "application/javascript", "text/javascript", "application/x-javascript", "text/ecmascript", "application/json", "application/manifest+json", "image/svg+xml"}


def _public_addresses(host: str) -> set[str]:
    try:
        found = {entry[4][0] for entry in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except OSError:
        return set()
    result = set()
    for value in found:
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            return set()
        if not address.is_global:
            return set()
        result.add(str(address))
    return result


def _safe_http_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise CloneError("Only public HTTP and HTTPS URLs are allowed.")
    if not _public_addresses(parts.hostname):
        raise CloneError("A requested host did not resolve exclusively to public IP addresses.")
    return url


def _response_path(url: str, root_host: str) -> str:
    parts = urlsplit(url)
    path = _local_path(url, root_host)
    if parts.query:
        suffix = re.sub(r"[^A-Za-z0-9._-]", "_", parts.query)[:90]
        source = PurePosixPath(path)
        path = str(source.with_name(source.stem + "__q_" + suffix + source.suffix))
    return path


def clone_with_browser(start_url: str, max_pages: int = MAX_PAGES) -> dict:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise CloneError("Kezlo could not load the Playwright Python client. Install the dependencies from requirements.txt.") from exc

    start_url = _safe_http_url(start_url.strip())
    root_host = (urlsplit(start_url).hostname or "").lower().rstrip(".")
    max_pages = max(1, min(int(max_pages), MAX_PAGES))
    started = time.monotonic()
    queue = deque([start_url])
    queued = {start_url}
    visited_pages = set()
    files = {}
    failures = []
    total_bytes = 0
    seen_requests = set()
    captured = 0
    browser_version = None

    def capture_response(response):
        nonlocal total_bytes, captured
        request = response.request
        url = urldefrag(response.url)[0]
        if request.method not in {"GET", "HEAD"} or url in seen_requests:
            return
        seen_requests.add(url)
        if len(files) >= MAX_RESOURCES or time.monotonic() - started > MAX_RUNTIME_SECONDS:
            return
        try:
            _safe_http_url(url)
            status = response.status
            if status < 200 or status >= 400 or request.resource_type in {"websocket", "eventsource"}:
                return
            headers = response.all_headers()
            content_type = headers.get("content-type", "application/octet-stream").split(";", 1)[0].strip().lower()
            length = int(headers.get("content-length", "0") or 0)
            if length > MAX_FILE_BYTES:
                failures.append(url + " (file too large)")
                return
            body = response.body()
            if len(body) > MAX_FILE_BYTES or total_bytes + len(body) > MAX_TOTAL_BYTES:
                failures.append(url + " (size limit reached)")
                return
            path = _response_path(url, root_host)
            if path in files:
                return
            files[path] = {"url": url, "data": body, "type": content_type}
            total_bytes += len(body)
            captured += 1
        except Exception as exc:
            failures.append(url + " (" + type(exc).__name__ + ")")

    with sync_playwright() as playwright:
        try:
            browser, browser_runtime = connect_remote_chromium(playwright)
        except BrowserRuntimeError as exc:
            raise CloneError(str(exc)) from exc
        context = None
        try:
            browser_version = browser.version
            context = browser.new_context(ignore_https_errors=False, service_workers="block", accept_downloads=False, viewport={"width": 1440, "height": 1000})
            page = context.new_page()
            page.set_default_navigation_timeout(NAVIGATION_TIMEOUT_MS)
            page.set_default_timeout(5000)
            page.on("popup", lambda popup: popup.close())

            def guard(route):
                request = route.request
                try:
                    if request.method not in {"GET", "HEAD"}:
                        route.abort()
                        return
                    url = request.url
                    _safe_http_url(url)
                    if request.is_navigation_request() and (urlsplit(url).hostname or "").lower().rstrip(".") != root_host:
                        route.abort()
                        return
                    route.continue_()
                except Exception:
                    route.abort()

            page.route("**/*", guard)
            page.on("response", capture_response)
            while queue and len(visited_pages) < max_pages and time.monotonic() - started < MAX_RUNTIME_SECONDS:
                target = queue.popleft()
                if target in visited_pages:
                    continue
                visited_pages.add(target)
                try:
                    page.goto(target, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
                    try:
                        page.wait_for_load_state("networkidle", timeout=3500)
                    except Exception:
                        pass
                    try:
                        for position in (0.35, 0.7, 1.0):
                            page.evaluate("position => window.scrollTo(0, Math.max(0, document.body.scrollHeight * position))", position)
                            page.wait_for_timeout(350)
                        page.evaluate("() => window.scrollTo(0, 0)")
                        page.wait_for_timeout(200)
                    except Exception:
                        pass
                    try:
                        rendered_html = page.content().encode("utf-8")
                        rendered_url = urldefrag(page.url)[0]
                        rendered_path = _response_path(rendered_url, root_host)
                        if len(rendered_html) <= MAX_FILE_BYTES and total_bytes - len(files.get(rendered_path, {}).get("data", b"")) + len(rendered_html) <= MAX_TOTAL_BYTES:
                            previous_size = len(files.get(rendered_path, {}).get("data", b""))
                            files[rendered_path] = {"url": rendered_url, "data": rendered_html, "type": "text/html"}
                            total_bytes += len(rendered_html) - previous_size
                    except Exception:
                        pass
                    links = page.locator("a[href]").evaluate_all("els => els.map(a => a.href).filter(Boolean)")
                    for link in links:
                        clean = urldefrag(link)[0]
                        parts = urlsplit(clean)
                        if parts.scheme in {"http", "https"} and (parts.hostname or "").lower().rstrip(".") == root_host and clean not in queued and len(queued) < max_pages * 4:
                            queued.add(clean)
                            queue.append(clean)
                except Exception as exc:
                    failures.append(target + " (" + type(exc).__name__ + ")")

        finally:
            try:
                if context is not None:
                    context.close()
            finally:
                browser.close()

    if not files:
        raise CloneError("The browser could not capture any public website files. The site may block automated browsing or require authentication.")

    url_to_path = {item["url"]: path for path, item in files.items()}
    replacements = sorted(url_to_path.items(), key=lambda pair: len(pair[0]), reverse=True)
    for path, item in files.items():
        if item["type"] not in TEXT_TYPES:
            continue
        try:
            text = item["data"].decode("utf-8")
        except UnicodeDecodeError:
            continue
        for absolute, target_path in replacements:
            relative = os.path.relpath(target_path, os.path.dirname(path) or ".").replace(os.sep, "/")
            if not relative.startswith("."):
                relative = "./" + relative
            text = text.replace(absolute, relative)
        item["data"] = text.encode("utf-8")

    output = io.BytesIO()
    report = {
        "mode": "browser-rendered static export",
        "browser_engine": "Hosted Chromium",
        "browser_version": browser_version,
        "playwright_version": browser_runtime["playwright_version"],
        "start_url": start_url,
        "pages_visited": len(visited_pages),
        "resources_captured": len(files),
        "bytes_captured": total_bytes,
        "runtime_seconds": round(time.monotonic() - started, 2),
        "limitations": ["Server-side code, databases, secrets, private pages, authenticated sessions, and POST/PUT/DELETE side effects are not exported.", "WebSockets, streaming APIs, browser storage, service-worker state, and some runtime-generated content cannot be reproduced as a static ZIP.", "External top-level navigation is not followed; public external resources requested by pages may be captured."],
        "warnings": failures[:100],
    }
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, item in files.items():
            archive.writestr(path, item["data"])
        archive.writestr("KEZLO-CLONE-REPORT.json", json.dumps(report, indent=2))
    host_name = re.sub(r"[^A-Za-z0-9._-]", "_", root_host)
    return {"filename": host_name + "-website.zip", "files": len(files), "pages": len(visited_pages), "bytes": total_bytes, "hosts": len({(urlsplit(item['url']).hostname or '').lower() for item in files.values()}), "zip_base64": base64.b64encode(output.getvalue()).decode("ascii"), "warnings": failures[:30], "mode": "browser", "browser_engine": "Hosted Chromium", "browser_version": browser_version, "playwright_version": browser_runtime["playwright_version"]}


def main():
    parser = argparse.ArgumentParser(description="Export a public website using a real Chromium browser.")
    parser.add_argument("url")
    parser.add_argument("-o", "--output", default=None)
    parser.add_argument("--max-pages", type=int, default=MAX_PAGES)
    args = parser.parse_args()
    result = clone_with_browser(args.url, args.max_pages)
    data = base64.b64decode(result.pop("zip_base64"))
    output = args.output or result["filename"]
    with open(output, "wb") as stream:
        stream.write(data)
    print(json.dumps({**result, "output": output}, indent=2))


if __name__ == "__main__":
    main()
