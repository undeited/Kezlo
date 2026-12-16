from __future__ import annotations

import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


class BrowserRuntimeError(RuntimeError):
    pass


class BrowserFunctionRejected(BrowserRuntimeError):
    pass


def remote_browser_endpoint() -> str:
    endpoint = os.environ.get("KEZLO_BROWSER_WS_ENDPOINT", "").strip()
    if not endpoint:
        raise BrowserRuntimeError(
            "Hosted Chromium is not configured. Set KEZLO_BROWSER_WS_ENDPOINT to your Browserless secure WebSocket URL."
        )
    try:
        parsed = urlsplit(endpoint)
        valid = parsed.scheme == "wss" and bool(parsed.hostname) and not parsed.username and not parsed.password and not parsed.fragment
    except ValueError:
        valid = False
    if not valid:
        raise BrowserRuntimeError(
            "KEZLO_BROWSER_WS_ENDPOINT must be a valid wss:// secure WebSocket URL for Browserless."
        )
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if not query.get("token"):
        raise BrowserRuntimeError(
            "KEZLO_BROWSER_WS_ENDPOINT must include the Browserless token query parameter."
        )
    return endpoint


def remote_browser_function_endpoint() -> str:
    endpoint = remote_browser_endpoint()
    parsed = urlsplit(endpoint)
    query_items = parse_qsl(parsed.query, keep_blank_values=True)
    if not any(key == "timeout" for key, _ in query_items):
        try:
            timeout_ms = int(os.environ.get("KEZLO_BROWSER_FUNCTION_TIMEOUT_MS", "52000"))
        except ValueError:
            timeout_ms = 52000
        timeout_ms = max(10000, min(timeout_ms, 55000))
        query_items.append(("timeout", str(timeout_ms)))
    query = urlencode(query_items)
    return urlunsplit(("https", parsed.netloc, "/function", query, ""))


def remote_browser_status() -> dict:
    configured = bool(os.environ.get("KEZLO_BROWSER_WS_ENDPOINT", "").strip())
    return {
        "provider_configured": configured,
        "browser_engine": "Hosted Chromium via Browserless Function API",
        "local_browser_required": False,
        "local_playwright_driver_required": False,
    }
