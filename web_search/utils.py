"""Shared URL, text, and favicon helpers for web search."""

from __future__ import annotations

import html
import ipaddress
import re
import socket
from urllib.parse import urlparse


def clean_text(value: str) -> str:
    """Normalize scraped text without retaining HTML entities or excess spacing."""
    value = html.unescape(value or "")
    value = re.sub(r"\s+", " ", value).strip()
    return value


def is_public_http_url(url: str, *, resolve_host: bool = True) -> bool:
    """Reject non-web URLs and local/private network destinations (SSRF defense)."""
    try:
        parsed = urlparse((url or "").strip())
        if parsed.scheme.lower() not in {"http", "https"}:
            return False
        if not parsed.hostname or parsed.username or parsed.password:
            return False

        host = parsed.hostname.rstrip(".").lower()
        if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal")):
            return False

        try:
            address = ipaddress.ip_address(host)
            return address.is_global
        except ValueError:
            pass

        if not resolve_host:
            return True

        records = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        if not records:
            return False
        # If a hostname resolves to even one non-public address, reject it.
        for record in records:
            try:
                if not ipaddress.ip_address(record[4][0]).is_global:
                    return False
            except ValueError:
                return False
        return True
    except (OSError, ValueError, TypeError):
        return False


def fallback_favicon_url(page_url: str) -> str:
    """Use the website's own conventional favicon path as a no-proxy fallback."""
    parsed = urlparse(page_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}/favicon.ico"


def safe_favicon_url(candidate: str, page_url: str) -> str:
    """Resolve and validate a page's declared favicon URL."""
    from urllib.parse import urljoin

    candidate = (candidate or "").strip()
    if candidate:
        absolute = urljoin(page_url, candidate)
        parsed = urlparse(absolute)
        if parsed.scheme in {"http", "https"} and parsed.hostname and is_public_http_url(absolute, resolve_host=False):
            return absolute
    return fallback_favicon_url(page_url)
