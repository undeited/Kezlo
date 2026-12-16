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


def test_remote_browser_requires_secure_browserless_websocket_endpoint(monkeypatch):
    import kezlo_browser_runtime
    monkeypatch.delenv("KEZLO_BROWSER_WS_ENDPOINT", raising=False)
    with pytest.raises(kezlo_browser_runtime.BrowserRuntimeError, match="KEZLO_BROWSER_WS_ENDPOINT"):
        kezlo_browser_runtime.remote_browser_endpoint()
    monkeypatch.setenv("KEZLO_BROWSER_WS_ENDPOINT", "ws://browser.example/devtools?token=secret")
    with pytest.raises(kezlo_browser_runtime.BrowserRuntimeError, match="wss://"):
        kezlo_browser_runtime.remote_browser_endpoint()
    monkeypatch.setenv("KEZLO_BROWSER_WS_ENDPOINT", "wss://browser.example/devtools")
    with pytest.raises(kezlo_browser_runtime.BrowserRuntimeError, match="token"):
        kezlo_browser_runtime.remote_browser_endpoint()


def test_browserless_function_endpoint_uses_https_and_preserves_token(monkeypatch):
    import kezlo_browser_runtime
    monkeypatch.setenv("KEZLO_BROWSER_WS_ENDPOINT", "wss://production-sfo.browserless.io?token=secret&blockAds=true")
    assert kezlo_browser_runtime.remote_browser_function_endpoint() == "https://production-sfo.browserless.io/function?token=secret&blockAds=true&timeout=52000"


def test_remote_browser_rejects_non_websocket_endpoint(monkeypatch):
    import kezlo_browser_runtime
    monkeypatch.setenv("KEZLO_BROWSER_WS_ENDPOINT", "https://browser.example/devtools?token=secret")
    with pytest.raises(kezlo_browser_runtime.BrowserRuntimeError):
        kezlo_browser_runtime.remote_browser_endpoint()


def test_browser_capture_function_uses_browserless_and_no_local_playwright_driver():
    import browser_website_cloner
    code = browser_website_cloner._browser_function_code()
    assert "export default async ({ page, context })" in code
    assert "page.setRequestInterception(true)" in code
    assert "return zipFiles" in code
    assert "connect_over_cdp" not in code
    assert "node:dns/promises" not in code
    assert "node:net" not in code
    assert "node:path" not in code
    assert __import__("re").search(r"\bBuffer\.", code) is None
    assert "new Uint8Array" in code


def test_browserless_zip_parser_reads_metadata():
    import io
    import json
    import zipfile
    from browser_website_cloner import _read_browserless_zip
    output = io.BytesIO()
    report = {"resources_captured": 2, "pages_visited": 1, "bytes_captured": 12}
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("index.html", "<h1>Test</h1>")
        archive.writestr("KEZLO-CLONE-REPORT.json", json.dumps(report))
    data, parsed = _read_browserless_zip(output.getvalue())
    assert data.startswith(b"PK\x03\x04")
    assert parsed == report


def test_browserless_clone_posts_function_to_provider_and_returns_verified_zip(monkeypatch):
    import base64
    import io
    import json
    import zipfile
    import browser_website_cloner
    output = io.BytesIO()
    report = {"resources_captured": 1, "pages_visited": 1, "bytes_captured": 5, "hosts_captured": 1, "warnings": []}
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("index.html", "hello")
        archive.writestr("KEZLO-CLONE-REPORT.json", json.dumps(report))
    calls = {}

    class Response(io.BytesIO):
        status = 200
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.close()

    def fake_urlopen(request, timeout):
        calls["url"] = request.full_url
        calls["payload"] = json.loads(request.data)
        calls["timeout"] = timeout
        return Response(output.getvalue())

    monkeypatch.setenv("KEZLO_BROWSER_WS_ENDPOINT", "wss://production-sfo.browserless.io?token=secret")
    monkeypatch.setattr(browser_website_cloner, "_safe_http_url", lambda value: value)
    monkeypatch.setattr(browser_website_cloner, "urlopen", fake_urlopen)
    result = browser_website_cloner.clone_with_browser("https://example.com/")
    assert calls["url"] == "https://production-sfo.browserless.io/function?token=secret&timeout=52000"
    assert calls["payload"]["context"]["startUrl"] == "https://example.com/"
    assert "page.setRequestInterception(true)" in calls["payload"]["code"]
    assert result["files"] == 1
    assert result["pages"] == 1
    assert result["hosts"] == 1
    assert base64.b64decode(result["zip_base64"]).startswith(b"PK\x03\x04")


def test_browserless_error_response_is_classified():
    import json
    from browser_website_cloner import _read_browserless_zip
    from website_cloner import CloneError
    with pytest.raises(CloneError, match="could not capture"):
        _read_browserless_zip(json.dumps({"ok": False, "code": "no_files", "error": "The browser could not capture any public website files."}).encode())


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


def test_browserless_http_400_includes_provider_detail_without_token(monkeypatch):
    import io
    import browser_website_cloner
    from urllib.error import HTTPError
    from kezlo_browser_runtime import BrowserFunctionRejected

    def fake_urlopen(request, timeout):
        raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(b'{"error":"Unsupported import node:dns/promises; token=bodysecret"}'))

    monkeypatch.setenv("KEZLO_BROWSER_WS_ENDPOINT", "wss://production-sfo.browserless.io?token=topsecret")
    monkeypatch.setattr(browser_website_cloner, "_safe_http_url", lambda value: value)
    monkeypatch.setattr(browser_website_cloner, "urlopen", fake_urlopen)
    with pytest.raises(BrowserFunctionRejected, match="Unsupported import node:dns/promises") as failure:
        browser_website_cloner.clone_with_browser("https://example.com/")
    assert "bodysecret" not in str(failure.value)
    assert "[redacted]" in str(failure.value)


def test_browser_function_rejection_maps_to_bad_gateway():
    from server import classify_website_clone_failure
    from kezlo_browser_runtime import BrowserFunctionRejected
    status, payload = classify_website_clone_failure(BrowserFunctionRejected("Browserless rejected the function."), "ref123")
    assert status == 502
    assert payload["code"] == "browser_function_rejected"


def test_browserless_function_endpoint_preserves_existing_timeout(monkeypatch):
    import kezlo_browser_runtime
    monkeypatch.setenv("KEZLO_BROWSER_WS_ENDPOINT", "wss://production-sfo.browserless.io?token=secret&timeout=30000")
    assert kezlo_browser_runtime.remote_browser_function_endpoint() == "https://production-sfo.browserless.io/function?token=secret&timeout=30000"
