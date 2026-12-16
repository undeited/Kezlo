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


def test_managed_browser_runtime_uses_a_kezlo_specific_directory(monkeypatch, tmp_path):
    import kezlo_browser_runtime
    browser_home = tmp_path / "browser-runtime"
    monkeypatch.setenv("KEZLO_BROWSER_HOME", str(browser_home))
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    configured = kezlo_browser_runtime.configure_browser_environment()
    assert configured == browser_home
    assert configured.is_dir()
    assert __import__("os").environ["PLAYWRIGHT_BROWSERS_PATH"] == str(browser_home)


def test_managed_browser_runtime_downloads_chromium_only_when_missing(monkeypatch, tmp_path):
    import importlib.metadata
    import kezlo_browser_runtime
    executable = tmp_path / "chromium" / "chrome.exe"
    monkeypatch.setenv("KEZLO_BROWSER_HOME", str(tmp_path / "browser-runtime"))
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "1.66.0")
    monkeypatch.setattr(kezlo_browser_runtime, "_playwright_executable", lambda: executable)
    installs = []

    def install(command, timeout, purpose):
        installs.append(purpose)
        executable.parent.mkdir(parents=True, exist_ok=True)
        executable.write_bytes(b"managed chromium")

    monkeypatch.setattr(kezlo_browser_runtime, "_run_install", install)
    result = kezlo_browser_runtime.ensure_managed_chromium()
    assert installs == ["Kezlo Chromium"]
    assert result["browser_name"] == "Kezlo Chromium"
    assert result["playwright_version"] == "1.66.0"
    assert result["executable"] == str(executable)


def test_managed_browser_runtime_reuses_existing_chromium(monkeypatch, tmp_path):
    import importlib.metadata
    import kezlo_browser_runtime
    executable = tmp_path / "chromium" / "chrome.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"managed chromium")
    monkeypatch.setenv("KEZLO_BROWSER_HOME", str(tmp_path / "browser-runtime"))
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "1.66.0")
    monkeypatch.setattr(kezlo_browser_runtime, "_playwright_executable", lambda: executable)

    def unexpected_install(*args, **kwargs):
        raise AssertionError("An installed browser must be reused.")

    monkeypatch.setattr(kezlo_browser_runtime, "_run_install", unexpected_install)
    result = kezlo_browser_runtime.ensure_managed_chromium()
    assert result["executable"] == str(executable)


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


def test_default_managed_browser_directory_is_inside_kezlo(monkeypatch):
    import kezlo_browser_runtime
    monkeypatch.delenv("KEZLO_BROWSER_HOME", raising=False)
    expected = Path(kezlo_browser_runtime.__file__).resolve().parent / ".kezlo-runtime" / "chromium"
    assert kezlo_browser_runtime.browser_runtime_directory() == expected
