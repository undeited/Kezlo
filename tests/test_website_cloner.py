import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from website_cloner import CloneError, _local_path, _validate_url


def test_local_paths_keep_folder_and_filename_structure():
    assert _local_path('https://example.com/assets/site.css') == 'assets/site.css'
    assert _local_path('https://example.com/docs/') == 'docs/index.html'
    assert _local_path('https://example.com/') == 'index.html'


def test_local_paths_sanitize_dotfiles_and_traversal():
    assert '..' not in _local_path('https://example.com/a/../.env')
    assert not _local_path('https://example.com/.env').startswith('.')


def test_external_hosts_are_rejected():
    with pytest.raises(CloneError):
        _validate_url('https://other.example/path', 'example.com')


def test_non_http_schemes_are_rejected():
    with pytest.raises(CloneError):
        _validate_url('file:///etc/passwd', 'example.com')


def test_external_script_hosts_are_allowed_only_when_discovered(monkeypatch):
    import website_cloner
    monkeypatch.setattr(website_cloner, "_public_host", lambda host: True)
    from website_cloner import _validate_url
    with pytest.raises(CloneError):
        _validate_url('https://cdn.example.net/app.js', {'example.com'})
    assert _validate_url('https://cdn.example.net/app.js', {'example.com', 'cdn.example.net'})


def test_external_paths_are_namespaced_by_host():
    from website_cloner import _local_path
    assert _local_path('https://cdn.example.net/assets/app.js', 'example.com') == '_external/cdn.example.net/assets/app.js'


def test_javascript_url_patterns_include_fetch_import_and_absolute_urls():
    import re
    source = '''fetch("https://api.example.net/v1/data"); import("/modules/app.js"); new Worker("https://cdn.example.net/worker.js");'''
    patterns = [r"(?:fetch|import|from|require|open|Worker|SharedWorker)\s*\(?\s*[\"']([^\"']+)"]
    found = {value for pattern in patterns for value in re.findall(pattern, source, re.I)}
    assert 'https://api.example.net/v1/data' in found
    assert '/modules/app.js' in found
    assert 'https://cdn.example.net/worker.js' in found


def test_browser_clone_response_paths_preserve_query_variants():
    from browser_website_cloner import _response_path
    first = _response_path('https://example.com/assets/app.js?v=1', 'example.com')
    second = _response_path('https://example.com/assets/app.js?v=2', 'example.com')
    assert first != second
    assert first.startswith('assets/')


def test_browser_clone_rejects_non_public_hosts(monkeypatch):
    import browser_website_cloner
    monkeypatch.setattr(browser_website_cloner, '_public_addresses', lambda host: set())
    with pytest.raises(CloneError):
        browser_website_cloner._safe_http_url('https://example.com/')


def test_browser_clone_rejects_credentials_and_non_http_schemes():
    from browser_website_cloner import _safe_http_url
    with pytest.raises(CloneError):
        _safe_http_url('https://user:pass@example.com/')
    with pytest.raises(CloneError):
        _safe_http_url('file:///etc/passwd')


def test_remote_browser_requires_secure_websocket_endpoint(monkeypatch):
    import kezlo_browser_runtime
    monkeypatch.delenv("KEZLO_BROWSER_WS_ENDPOINT", raising=False)
    with pytest.raises(kezlo_browser_runtime.BrowserRuntimeError, match="KEZLO_BROWSER_WS_ENDPOINT"):
        kezlo_browser_runtime.remote_browser_endpoint()
    monkeypatch.setenv("KEZLO_BROWSER_WS_ENDPOINT", "ws://browser.example/devtools")
    with pytest.raises(kezlo_browser_runtime.BrowserRuntimeError, match="wss://"):
        kezlo_browser_runtime.remote_browser_endpoint()


def test_remote_browser_connects_over_cdp_without_launching_locally(monkeypatch):
    import importlib.metadata
    from types import SimpleNamespace
    import kezlo_browser_runtime
    endpoint = "wss://browser.example/?token=secret"
    calls = {}
    browser = object()

    def connect_over_cdp(received_endpoint, timeout):
        calls["endpoint"] = received_endpoint
        calls["timeout"] = timeout
        return browser

    monkeypatch.setenv("KEZLO_BROWSER_WS_ENDPOINT", endpoint)
    monkeypatch.setenv("KEZLO_BROWSER_CONNECT_TIMEOUT_MS", "9000")
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "1.66.0")
    playwright = SimpleNamespace(chromium=SimpleNamespace(connect_over_cdp=connect_over_cdp))
    connected, metadata = kezlo_browser_runtime.connect_remote_chromium(playwright)
    assert connected is browser
    assert calls == {"endpoint": endpoint, "timeout": 9000}
    assert metadata == {"playwright_version": "1.66.0", "browser_name": "Hosted Chromium"}


def test_remote_browser_rejects_unencrypted_endpoints(monkeypatch):
    import kezlo_browser_runtime
    monkeypatch.setenv("KEZLO_BROWSER_WS_ENDPOINT", "https://browser.example/devtools")
    with pytest.raises(kezlo_browser_runtime.BrowserRuntimeError):
        kezlo_browser_runtime.remote_browser_endpoint()


def test_browser_clone_rejects_mixed_public_and_private_dns_results(monkeypatch):
    import browser_website_cloner
    monkeypatch.setattr(
        browser_website_cloner.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (2, 1, 6, "", ("93.184.216.34", 0)),
            (2, 1, 6, "", ("127.0.0.1", 0)),
        ],
    )
    assert browser_website_cloner._public_addresses("mixed.example") == set()


def test_website_clone_failures_distinguish_browser_provider_errors():
    from server import classify_website_clone_failure
    from kezlo_browser_runtime import BrowserRuntimeError
    status, payload = classify_website_clone_failure(
        BrowserRuntimeError("Hosted Chromium is not reachable."), "abc123"
    )
    assert status == 503
    assert payload["code"] == "browser_provider_unavailable"
    assert payload["reference"] == "abc123"


def test_website_clone_failures_distinguish_target_http_errors():
    from urllib.error import HTTPError
    from server import classify_website_clone_failure
    error = HTTPError("https://example.com", 403, "Forbidden", {}, None)
    status, payload = classify_website_clone_failure(error, "abc123")
    assert status == 502
    assert payload["code"] == "target_http_error"
    assert "403" in payload["error"]


def test_website_clone_failures_distinguish_timeouts():
    from server import classify_website_clone_failure
    status, payload = classify_website_clone_failure(TimeoutError(), "abc123")
    assert status == 504
    assert payload["code"] == "clone_timeout"


def test_website_clone_internal_errors_include_safe_reference_and_type():
    from server import classify_website_clone_failure
    status, payload = classify_website_clone_failure(RuntimeError("private detail"), "abc123")
    assert status == 500
    assert payload["code"] == "clone_internal_error"
    assert "RuntimeError" in payload["error"]
    assert "abc123" in payload["error"]
    assert "private detail" not in payload["error"]
