from __future__ import annotations

import importlib
import importlib.metadata
import os
from pathlib import Path
import subprocess
import sys
import threading

PINNED_PLAYWRIGHT_VERSION = "1.66.0"
_INSTALL_LOCK = threading.Lock()


class BrowserRuntimeError(RuntimeError):
    pass


def browser_runtime_directory() -> Path:
    configured = os.environ.get("KEZLO_BROWSER_HOME", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(__file__).resolve().parent / ".kezlo-runtime" / "chromium"


def configure_browser_environment() -> Path:
    runtime_dir = browser_runtime_directory()
    try:
        runtime_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BrowserRuntimeError(f"Kezlo cannot create its private browser folder: {runtime_dir}") from exc
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(runtime_dir)
    os.environ["PLAYWRIGHT_SKIP_BROWSER_GC"] = "1"
    os.environ.setdefault("PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT", "120000")
    return runtime_dir


def _run_install(command: list[str], timeout: int, purpose: str) -> None:
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=os.environ.copy(),
        )
    except subprocess.TimeoutExpired as exc:
        raise BrowserRuntimeError(f"Kezlo's {purpose} timed out. Check your internet connection and try again.") from exc
    except OSError as exc:
        raise BrowserRuntimeError(f"Kezlo could not start the {purpose} installer: {exc}") from exc
    if result.returncode != 0:
        details = (result.stderr or result.stdout or "").strip()
        if len(details) > 1400:
            details = details[-1400:]
        suffix = f" Details: {details}" if details else ""
        raise BrowserRuntimeError(f"Kezlo could not install {purpose}.{suffix}")


def _playwright_executable() -> Path:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserRuntimeError("Kezlo could not load its browser automation package.") from exc
    with sync_playwright() as playwright:
        return Path(playwright.chromium.executable_path)


def ensure_managed_chromium() -> dict:
    if sys.version_info < (3, 10):
        raise BrowserRuntimeError("Kezlo's managed Chromium requires Python 3.10 or newer.")
    runtime_dir = configure_browser_environment()
    with _INSTALL_LOCK:
        try:
            installed_version = importlib.metadata.version("playwright")
        except importlib.metadata.PackageNotFoundError:
            installed_version = None
        if installed_version != PINNED_PLAYWRIGHT_VERSION:
            _run_install(
                [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--upgrade", f"playwright=={PINNED_PLAYWRIGHT_VERSION}"],
                240,
                f"Playwright {PINNED_PLAYWRIGHT_VERSION}",
            )
            importlib.invalidate_caches()
        executable = _playwright_executable()
        if not executable.is_file():
            _run_install(
                [sys.executable, "-m", "playwright", "install", "chromium"],
                600,
                "Kezlo Chromium",
            )
            executable = _playwright_executable()
        if not executable.is_file():
            raise BrowserRuntimeError("Kezlo finished installing Chromium, but its browser executable could not be found.")
        try:
            version = importlib.metadata.version("playwright")
        except importlib.metadata.PackageNotFoundError:
            version = PINNED_PLAYWRIGHT_VERSION
        return {
            "runtime_dir": str(runtime_dir),
            "executable": str(executable),
            "playwright_version": version,
            "browser_name": "Kezlo Chromium",
        }


def managed_chromium_status() -> dict:
    runtime_dir = configure_browser_environment()
    try:
        version = importlib.metadata.version("playwright")
    except importlib.metadata.PackageNotFoundError:
        return {"installed": False, "runtime_dir": str(runtime_dir), "playwright_version": None}
    try:
        executable = _playwright_executable()
    except Exception:
        executable = None
    return {
        "installed": bool(executable and executable.is_file()),
        "runtime_dir": str(runtime_dir),
        "playwright_version": version,
        "executable": str(executable) if executable else None,
    }
