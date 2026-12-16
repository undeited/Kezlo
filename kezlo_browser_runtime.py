from __future__ import annotations

import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


class BrowserRuntimeError(RuntimeError):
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
    query = urlencode(parse_qsl(parsed.query, keep_blank_values=True))
    return urlunsplit(("https", parsed.netloc, "/function", query, ""))


def remote_browser_status() -> dict:
    configured = bool(os.environ.get("KEZLO_BROWSER_WS_ENDPOINT", "").strip())
    return {
        "provider_configured": configured,
        "browser_engine": "Hosted Chromium via Browserless Function API",
        "local_browser_required": False,
        "local_playwright_driver_required": False,
    }
