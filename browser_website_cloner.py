from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import socket
import time
import zipfile
from pathlib import PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from website_cloner import CloneError, _local_path
from kezlo_browser_runtime import BrowserFunctionRejected, BrowserRuntimeError, remote_browser_function_endpoint

MAX_PAGES = 80
MAX_RESOURCES = 500
MAX_FILE_BYTES = 2_900_000 if os.environ.get("VERCEL") else 4_000_000
MAX_TOTAL_BYTES = 2_900_000 if os.environ.get("VERCEL") else 35_000_000

def _max_runtime_seconds() -> int:
    default = 45 if os.environ.get("VERCEL") else 150
    ceiling = 48 if os.environ.get("VERCEL") else 180
    try:
        configured = int(os.environ.get("KEZLO_BROWSER_MAX_RUNTIME_SECONDS", str(default)))
    except ValueError:
        configured = default
    return max(15, min(configured, ceiling))


MAX_RUNTIME_SECONDS = _max_runtime_seconds()
NAVIGATION_TIMEOUT_MS = 18000


def _public_addresses(host: str) -> set[str]:
    try:
        found = {entry[4][0] for entry in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except OSError:
        return set()
    result = set()
    for value in found:
        try:
            import ipaddress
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


def _browser_function_code() -> str:
    code_path = os.path.join(os.path.dirname(__file__), "browserless_capture.js")
    try:
        with open(code_path, "r", encoding="utf-8") as stream:
            return stream.read()
    except OSError as exc:
        raise BrowserRuntimeError("Kezlo could not load its hosted browser capture function.") from exc


def _browser_function_timeout() -> int:
    try:
        configured = int(os.environ.get("KEZLO_BROWSER_FUNCTION_TIMEOUT_MS", "52000"))
    except ValueError:
        configured = 52000
    return max(10000, min(configured, 55000))


def _browserless_error_detail(error: HTTPError) -> str:
    try:
        raw = error.read(4096)
    except OSError:
        raw = b""
    if not raw:
        return "Browserless did not include an error message."
    message = raw.decode("utf-8", "replace").strip()
    try:
        decoded = json.loads(message)
    except json.JSONDecodeError:
        decoded = None
    if isinstance(decoded, dict):
        for key in ("error", "message", "detail", "description"):
            value = decoded.get(key)
            if isinstance(value, str) and value.strip():
                message = value.strip()
                break
        else:
            message = json.dumps(decoded, ensure_ascii=True)
    message = re.sub(r"(?i)(token=)[^&\s\"']+", r"\1[redacted]", message)
    message = re.sub(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+", r"\1[redacted]", message)
    message = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", message)
    message = re.sub(r"\s+", " ", message).strip()
    return message[:500] or "Browserless did not include an error message."


def _read_browserless_zip(payload: bytes) -> tuple[bytes, dict]:
    if payload.startswith(b"PK\x03\x04"):
        archive_bytes = payload
    else:
        try:
            error_payload = json.loads(payload.decode("utf-8", "replace"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            message = payload[:300].decode("utf-8", "replace").strip()
            raise BrowserRuntimeError("Browserless returned an unexpected response instead of a ZIP archive." + (f" ({message})" if message else ""))
        if isinstance(error_payload, dict) and error_payload.get("ok") is False:
            code = str(error_payload.get("code", "browser_capture_failed"))[:80]
            message = str(error_payload.get("error", "The hosted browser could not capture the website."))[:300]
            if code == "no_files":
                raise CloneError(message)
            raise BrowserRuntimeError(message)
        raise BrowserRuntimeError("Browserless returned an invalid website export response.")
    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as archive:
            report = json.loads(archive.read("KEZLO-CLONE-REPORT.json").decode("utf-8"))
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise BrowserRuntimeError("Browserless returned a ZIP archive that Kezlo could not verify.") from exc
    return archive_bytes, report


def clone_with_browser(start_url: str, max_pages: int = MAX_PAGES) -> dict:
    start_url = _safe_http_url(start_url.strip())
    root_host = (urlsplit(start_url).hostname or "").lower().rstrip(".")
    max_pages = max(1, min(int(max_pages), MAX_PAGES))
    endpoint = remote_browser_function_endpoint()
    payload = {
        "code": _browser_function_code(),
        "context": {
            "startUrl": start_url,
            "maxPages": max_pages,
            "maxResources": MAX_RESOURCES,
            "maxFileBytes": MAX_FILE_BYTES,
            "maxTotalBytes": MAX_TOTAL_BYTES,
            "maxRuntimeMs": MAX_RUNTIME_SECONDS * 1000,
            "navigationTimeout": NAVIGATION_TIMEOUT_MS,
        },
    }
    request = Request(
        endpoint,
        data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/zip, application/octet-stream, application/json", "Cache-Control": "no-cache"},
        method="POST",
    )
    started = time.monotonic()
    try:
        with urlopen(request, timeout=_browser_function_timeout() / 1000) as response:
            if response.status < 200 or response.status >= 300:
                raise BrowserRuntimeError(f"Browserless website capture failed with HTTP {response.status}.")
            archive_bytes = response.read(MAX_TOTAL_BYTES + 600_000)
            if len(archive_bytes) > MAX_TOTAL_BYTES + 600_000:
                raise BrowserRuntimeError("The hosted website export exceeded Kezlo's response-size limit.")
    except HTTPError as exc:
        if exc.code == 400:
            detail = _browserless_error_detail(exc)
            raise BrowserFunctionRejected(f"Browserless rejected Kezlo's capture function (HTTP 400): {detail}") from exc
        if exc.code in {401, 403}:
            raise BrowserRuntimeError("Browserless rejected the API token. Check KEZLO_BROWSER_WS_ENDPOINT in Vercel environment variables.") from exc
        if exc.code == 429:
            raise BrowserRuntimeError("Browserless rate or concurrency limit was reached. Check the Browserless plan and active sessions.") from exc
        if exc.code in {408, 504}:
            raise BrowserRuntimeError("Browserless timed out while rendering the website.") from exc
        raise BrowserRuntimeError(f"Browserless website capture failed with HTTP {exc.code}.") from exc
    except URLError as exc:
        reason = getattr(exc, "reason", None)
        reason_name = type(reason).__name__ if reason is not None else type(exc).__name__
        raise BrowserRuntimeError(f"Kezlo could not reach the Browserless Function API ({reason_name}).") from exc
    except TimeoutError as exc:
        raise BrowserRuntimeError("The Browserless Function API request timed out.") from exc
    archive_bytes, report = _read_browserless_zip(archive_bytes)
    host_name = re.sub(r"[^A-Za-z0-9._-]", "_", root_host)
    return {
        "filename": host_name + "-website.zip",
        "files": int(report.get("resources_captured", 0)),
        "pages": int(report.get("pages_visited", 0)),
        "bytes": int(report.get("bytes_captured", 0)),
        "hosts": int(report.get("hosts_captured", 0)),
        "zip_base64": base64.b64encode(archive_bytes).decode("ascii"),
        "warnings": report.get("warnings", [])[:30],
        "mode": "browser",
        "browser_engine": "Hosted Chromium via Browserless Function API",
        "browser_version": report.get("browser_version"),
        "runtime_seconds": report.get("runtime_seconds", round(time.monotonic() - started, 2)),
    }


def main():
    parser = argparse.ArgumentParser(description="Export a public website using hosted Chromium.")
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
