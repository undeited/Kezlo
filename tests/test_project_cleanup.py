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


def test_managed_chromium_is_excluded_from_source_archives():
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".kezlo-runtime/" in ignore
