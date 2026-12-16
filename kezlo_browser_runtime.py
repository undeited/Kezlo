from __future__ import annotations

import importlib.metadata
import os
import sys
from urllib.parse import urlsplit

PINNED_PLAYWRIGHT_VERSION = "1.66.0"


class BrowserRuntimeError(RuntimeError):
    pass


def remote_browser_endpoint() -> str:
    endpoint = os.environ.get("KEZLO_BROWSER_WS_ENDPOINT", "").strip()
    if not endpoint:
        raise BrowserRuntimeError(
            "Hosted Chromium is not configured. Set KEZLO_BROWSER_WS_ENDPOINT to your provider's secure CDP WebSocket URL."
        )
    try:
        parsed = urlsplit(endpoint)
        valid = parsed.scheme == "wss" and bool(parsed.hostname) and not parsed.username and not parsed.password and not parsed.fragment
    except ValueError:
        valid = False
    if not valid:
        raise BrowserRuntimeError(
            "KEZLO_BROWSER_WS_ENDPOINT must be a valid wss:// secure WebSocket URL for a remote Chromium CDP endpoint."
        )
    return endpoint


def remote_browser_status() -> dict:
    endpoint_configured = bool(os.environ.get("KEZLO_BROWSER_WS_ENDPOINT", "").strip())
    try:
        version = importlib.metadata.version("playwright")
    except importlib.metadata.PackageNotFoundError:
        version = None
    return {
        "provider_configured": endpoint_configured,
        "playwright_installed": version is not None,
        "playwright_version": version,
        "browser_engine": "Hosted Chromium",
    }


def connect_remote_chromium(playwright):
    if sys.version_info < (3, 10):
        raise BrowserRuntimeError("Remote browser automation requires Python 3.10 or newer.")
    endpoint = remote_browser_endpoint()
    try:
        version = importlib.metadata.version("playwright")
    except importlib.metadata.PackageNotFoundError as exc:
        raise BrowserRuntimeError(
            "The Playwright Python client is missing. Install the dependencies from requirements.txt."
        ) from exc
    try:
        timeout = int(os.environ.get("KEZLO_BROWSER_CONNECT_TIMEOUT_MS", "15000"))
    except ValueError:
        timeout = 15000
    timeout = max(3000, min(timeout, 30000))
    try:
        browser = playwright.chromium.connect_over_cdp(endpoint, timeout=timeout)
    except Exception as exc:
        raise BrowserRuntimeError(
            f"Kezlo could not connect to the hosted Chromium service ({type(exc).__name__}). Check the endpoint, provider token, and provider session limits."
        ) from exc
    return browser, {"playwright_version": version, "browser_name": "Hosted Chromium"}
