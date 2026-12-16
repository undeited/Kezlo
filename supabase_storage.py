from __future__ import annotations

import hashlib
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

BUCKET_NAME = "kezlo-app-data"
WORKSPACE_BUCKET_NAME = "kezlo-workspaces"
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_BUNDLE_BYTES = 900 * 1024 * 1024
ASSET_DIRECTORIES = ("knowledge", "data", "custom_texts")


class SupabaseStorageError(RuntimeError):
    pass


def _credentials() -> tuple[str, str] | None:
    url = (os.environ.get("SUPABASE_URL") or os.environ.get("KEZLO_SUPABASE_URL") or "").strip().rstrip("/")
    key = (
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        or os.environ.get("SUPABASE_SECRET_KEY")
        or ""
    ).strip()
    if not url or not key:
        return None
    if not url.startswith("https://"):
        raise SupabaseStorageError("SUPABASE_URL must use HTTPS.")
    return url, key


def _api_request(method: str, path: str, body: bytes | None = None, content_type: str | None = None, upsert: bool = False):
    credentials = _credentials()
    if credentials is None:
        raise SupabaseStorageError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY on the server.")
    url, key = credentials
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Cache-Control": "no-store",
    }
    if content_type:
        headers["Content-Type"] = content_type
    if upsert:
        headers["x-upsert"] = "true"
    request = Request(f"{url}/storage/v1{path}", data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=60) as response:
            return response.read()
    except HTTPError as exc:
        detail = exc.read(2048).decode("utf-8", errors="replace")
        raise SupabaseStorageError(f"Supabase Storage returned HTTP {exc.code}: {detail[:500]}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise SupabaseStorageError(f"Could not reach Supabase Storage: {exc}") from exc


def _safe_asset_path(value: str) -> str:
    raw = str(value or "").replace("\\", "/")
    path = PurePosixPath(raw)
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} or part.startswith(".") for part in path.parts):
        raise SupabaseStorageError("The Supabase asset manifest contains an unsafe file path.")
    if path.parts[0] not in ASSET_DIRECTORIES:
        raise SupabaseStorageError("The Supabase asset manifest contains an unsupported path.")
    return path.as_posix()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def prepare_runtime_assets(project_root: Path) -> Path:
    """Download the private, versioned knowledge/data bundle into the instance cache."""
    project_root = Path(project_root).resolve()
    credentials = _credentials()
    required = os.environ.get("KEZLO_REQUIRE_SUPABASE_ASSETS", "").strip().lower() in {"1", "true", "yes", "on"}
    if credentials is None:
        if required:
            raise SupabaseStorageError("Supabase assets are required, but server credentials are not configured.")
        return project_root

    cache_root = Path(os.environ.get("KEZLO_SUPABASE_CACHE_DIR", "/tmp/kezlo-supabase-assets")).resolve()
    cache_root.mkdir(parents=True, exist_ok=True)
    try:
        manifest_bytes = _api_request(
            "GET",
            f"/object/authenticated/{BUCKET_NAME}/manifest.json",
        )
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        entries = manifest.get("files")
        if not isinstance(entries, list):
            raise SupabaseStorageError("The Supabase asset manifest is invalid.")
        total_size = sum(int(item.get("size", -1)) for item in entries if isinstance(item, dict))
        if total_size < 0 or total_size > MAX_BUNDLE_BYTES:
            raise SupabaseStorageError("The Supabase asset bundle exceeds the configured safety limit.")

        for item in entries:
            if not isinstance(item, dict):
                raise SupabaseStorageError("The Supabase asset manifest contains an invalid entry.")
            relative_path = _safe_asset_path(item.get("path", ""))
            expected_size = int(item.get("size", -1))
            expected_hash = str(item.get("sha256", ""))
            if expected_size < 0 or expected_size > MAX_FILE_BYTES or len(expected_hash) != 64:
                raise SupabaseStorageError(f"The Supabase asset metadata is invalid for {relative_path}.")
            destination = cache_root.joinpath(*PurePosixPath(relative_path).parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            cached_ok = False
            try:
                if destination.is_file() and destination.stat().st_size == expected_size:
                    cached_ok = _sha256(destination.read_bytes()) == expected_hash
            except OSError:
                cached_ok = False
            if cached_ok:
                continue

            encoded_path = quote(relative_path, safe="/")
            payload = _api_request("GET", f"/object/authenticated/{BUCKET_NAME}/{encoded_path}")
            if len(payload) != expected_size or _sha256(payload) != expected_hash:
                raise SupabaseStorageError(f"The downloaded Supabase asset failed verification: {relative_path}.")
            with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".kezlo-", delete=False) as temporary:
                temporary.write(payload)
                temporary_path = Path(temporary.name)
            temporary_path.replace(destination)

        expected_paths = {_safe_asset_path(item.get("path", "")) for item in entries if isinstance(item, dict)}
        for directory_name in ASSET_DIRECTORIES:
            managed_directory = cache_root / directory_name
            if not managed_directory.is_dir():
                continue
            for cached_file in managed_directory.rglob("*"):
                if cached_file.is_file() and not cached_file.is_symlink():
                    relative = cached_file.relative_to(cache_root).as_posix()
                    if relative not in expected_paths:
                        cached_file.unlink(missing_ok=True)

        marker = {
            "version": manifest.get("version", 1),
            "manifest_sha256": _sha256(manifest_bytes),
            "file_count": len(entries),
        }
        marker_path = cache_root / ".kezlo-manifest.json"
        marker_path.write_text(json.dumps(marker), encoding="utf-8")
        return cache_root
    except (SupabaseStorageError, OSError, ValueError, TypeError, json.JSONDecodeError):
        if required:
            raise
        return project_root


def collect_asset_files(project_root: Path) -> list[dict]:
    project_root = Path(project_root).resolve()
    files = []
    for directory_name in ASSET_DIRECTORIES:
        root = project_root / directory_name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(project_root).as_posix()
            if any(part.startswith(".") or part in {"__pycache__", "workspaces", ".git"} for part in PurePosixPath(relative).parts):
                continue
            size = path.stat().st_size
            if size > MAX_FILE_BYTES:
                raise SupabaseStorageError(f"{relative} exceeds Supabase Free's 50 MB per-file limit.")
            payload = path.read_bytes()
            files.append({
                "path": relative,
                "size": size,
                "sha256": _sha256(payload),
                "content_type": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                "payload": payload,
            })
    if sum(item["size"] for item in files) > MAX_BUNDLE_BYTES:
        raise SupabaseStorageError("The selected files exceed the 900 MB safety limit for one Kezlo asset bundle.")
    return files


def upload_asset_bundle(project_root: Path, dry_run: bool = False) -> dict:
    files = collect_asset_files(project_root)
    total_bytes = sum(item["size"] for item in files)
    manifest = {
        "version": 1,
        "files": [
            {key: item[key] for key in ("path", "size", "sha256", "content_type")}
            for item in files
        ],
    }
    if dry_run:
        return {"files": len(files), "bytes": total_bytes, "dry_run": True}

    for item in files:
        encoded_path = quote(item["path"], safe="/")
        _api_request(
            "POST",
            f"/object/{BUCKET_NAME}/{encoded_path}",
            body=item["payload"],
            content_type=item["content_type"],
            upsert=True,
        )
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    _api_request(
        "POST",
        f"/object/{BUCKET_NAME}/manifest.json",
        body=manifest_bytes,
        content_type="application/json",
        upsert=True,
    )
    return {"files": len(files), "bytes": total_bytes, "dry_run": False}
