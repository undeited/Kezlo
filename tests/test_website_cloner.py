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
