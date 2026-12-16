from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_project_has_one_requirements_file():
    files = list(ROOT.glob("requirements*.txt"))
    assert [path.name for path in files] == ["requirements.txt"]


def test_project_contains_no_markdown_files_or_migration_directory():
    assert not [path for path in ROOT.rglob("*.md") if ".pytest_cache" not in path.parts and "__pycache__" not in path.parts]
    assert not (ROOT / "supabase" / "migrations").exists()


def test_knowledge_files_are_plain_text_and_still_present():
    files = list((ROOT / "knowledge").rglob("*.txt"))
    assert len(files) >= 30
    assert all(path.stat().st_size > 0 for path in files)


def test_browser_capture_uses_remote_chromium_only():
    runtime = (ROOT / "kezlo_browser_runtime.py").read_text(encoding="utf-8")
    cloner = (ROOT / "browser_website_cloner.py").read_text(encoding="utf-8")
    setup = (ROOT / "setup_local.py").read_text(encoding="utf-8")
    assert "remote_browser_function_endpoint" in runtime
    assert ".launch(" not in cloner
    assert "playwright install chromium" not in setup
    assert "ensure_managed_chromium" not in setup


def test_web_search_is_not_in_settings_but_remains_available_in_tools_menu():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    script = (ROOT / "js" / "script.js").read_text(encoding="utf-8")
    assert "webSearchSettingsToggle" not in html
    assert 'settings-card-title">Web search</div>' not in html
    assert "webSearchSettingsToggle" not in script
    assert "webSearchMenuItem" in script
    assert "Web Search" in script
