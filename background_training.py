from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from supabase_storage import SupabaseStorageError, prepare_runtime_assets, upload_asset_bundle

ROOT = Path(__file__).resolve().parent
RUNTIME_DIR = ROOT / ".kezlo-runtime"
STATE_PATH = RUNTIME_DIR / "background_training_status.json"
_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()
_WORKER_ID = f"kezlo-{uuid.uuid4()}"
_STATE = {
    "status": "idle", "phase": "idle", "progress": 0,
    "started_at": None, "finished_at": None, "last_error": None,
    "last_sync_at": None, "last_sync_error": None, "synced_files": 0,
    "log": [],
}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _save_state():
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    temporary = STATE_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(_STATE, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(STATE_PATH)


try:
    saved = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if isinstance(saved, dict):
        _STATE.update({key: saved.get(key, value) for key, value in _STATE.items()})
        if _STATE.get("status") == "running":
            _STATE.update({"status": "interrupted", "phase": "interrupted", "last_error": "Kezlo restarted before training completed."})
except (OSError, ValueError, TypeError):
    pass


def status():
    with _STATE_LOCK:
        return json.loads(json.dumps(_STATE))


def _log(line: str):
    with _STATE_LOCK:
        _STATE["log"] = (_STATE.get("log", []) + [line.rstrip()])[-100:]
        _save_state()


def _set_phase(phase: str, progress: int):
    with _STATE_LOCK:
        _STATE["phase"] = phase
        _STATE["progress"] = max(0, min(100, progress))
        _save_state()


def _credentials():
    url = (os.environ.get("SUPABASE_URL") or os.environ.get("KEZLO_SUPABASE_URL") or "").strip().rstrip("/")
    key = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SECRET_KEY") or "").strip()
    if not url or not key:
        raise SupabaseStorageError("Configure server-side Supabase URL and service-role key.")
    return url, key


def _rpc(name: str, payload: dict):
    url, key = _credentials()
    request = Request(
        f"{url}/rest/v1/rpc/{name}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def _pull_shared_assets() -> int:
    cache_root = prepare_runtime_assets(ROOT)
    if cache_root.resolve() == ROOT.resolve():
        return 0
    copied = 0
    for folder in ("knowledge", "data", "custom_texts"):
        source = cache_root / folder
        if not source.is_dir():
            continue
        for item in source.rglob("*"):
            if not item.is_file() or item.is_symlink():
                continue
            relative = item.relative_to(cache_root)
            destination = ROOT / relative
            if destination.exists():
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, destination)
            copied += 1
    return copied


def sync_once() -> dict:
    result = upload_asset_bundle(ROOT)
    with _STATE_LOCK:
        _STATE["last_sync_at"] = _now()
        _STATE["last_sync_error"] = None
        _STATE["synced_files"] = result["files"]
        _save_state()
    return result


def _run_training(options: dict):
    profile = str(options.get("profile", "laptop"))
    if profile not in {"laptop", "balanced", "max-local"}:
        raise ValueError("Unsupported training profile.")
    commands = [
        ([sys.executable, "train_all.py", "--profile", profile], "Language model, reward, preference and OCR training", 5),
    ]
    for command, phase, progress in commands:
        _set_phase(phase, progress)
        _log("$ " + " ".join(command))
        process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1)
        if process.stdout:
            for line in process.stdout:
                _log(line)
        code = process.wait()
        if code:
            raise RuntimeError(f"{phase} failed with exit code {code}.")
        _set_phase("Publishing shared training artifacts", 90)
        result = sync_once()
        _log(f"Published {result['files']} shared files ({result['bytes']} bytes) to Supabase.")


def start_training(options: dict | None = None) -> dict:
    options = options or {}
    if not _LOCK.acquire(blocking=False):
        return {"started": False, "reason": "training_already_running", **status()}
    with _STATE_LOCK:
        _STATE.update({"status": "running", "phase": "Preparing training", "progress": 0, "started_at": _now(), "finished_at": None, "last_error": None, "log": []})
        _save_state()

    def worker():
        error = None
        try:
            _run_training(options)
            with _STATE_LOCK:
                _STATE.update({"status": "completed", "phase": "completed", "progress": 100, "finished_at": _now()})
                _save_state()
        except Exception as exc:
            error = str(exc)
            with _STATE_LOCK:
                _STATE.update({"status": "failed", "phase": "failed", "last_error": error, "finished_at": _now()})
                _save_state()
            _log(f"ERROR: {error}")
        finally:
            _LOCK.release()
            try:
                _rpc("release_kezlo_training_lease", {"p_worker_id": _WORKER_ID, "p_error": error})
            except Exception as exc:
                _log(f"Could not release training lease; it will expire automatically: {exc}")

    threading.Thread(target=worker, name="kezlo-background-training", daemon=False).start()
    return {"started": True, **status()}


def start_sync_worker(interval_seconds: int = 300):
    if os.environ.get("VERCEL") or os.environ.get("KEZLO_DISABLE_AUTO_SYNC", "").lower() in {"1", "true", "yes"}:
        return None
    if not (os.environ.get("SUPABASE_URL") or os.environ.get("KEZLO_SUPABASE_URL")):
        return None

    def worker():
        while True:
            try:
                copied = _pull_shared_assets()
                if copied:
                    _log(f"Downloaded {copied} shared knowledge/training files from Supabase.")
            except Exception as exc:
                with _STATE_LOCK:
                    _STATE["last_sync_error"] = str(exc)
                    _save_state()
            time.sleep(max(60, interval_seconds))

    thread = threading.Thread(target=worker, name="kezlo-shared-assets-sync", daemon=True)
    thread.start()
    return thread


def start_automatic_training_worker(interval_seconds: int = 60):
    if os.environ.get("VERCEL") or os.environ.get("KEZLO_AUTO_TRAIN", "1").lower() in {"0", "false", "no", "off"}:
        return None
    if not (os.environ.get("SUPABASE_URL") or os.environ.get("KEZLO_SUPABASE_URL")):
        return None

    def worker():
        while True:
            if _LOCK.acquire(blocking=False):
                _LOCK.release()
                try:
                    _pull_shared_assets()
                    claimed = _rpc("claim_kezlo_training_lease", {
                        "p_worker_id": _WORKER_ID,
                        "p_lease_seconds": 900,
                        "p_min_interval_hours": int(os.environ.get("KEZLO_TRAINING_INTERVAL_HOURS", "24")),
                    })
                    if claimed is True:
                        _log("This instance acquired the shared training lease; starting scheduled training.")
                        heartbeat_stop = threading.Event()

                        def heartbeat():
                            while not heartbeat_stop.wait(60):
                                try:
                                    if _rpc("renew_kezlo_training_lease", {"p_worker_id": _WORKER_ID, "p_lease_seconds": 900}) is not True:
                                        _log("Training lease renewal was rejected; stopping to avoid competing trainers.")
                                        return
                                except Exception as exc:
                                    _log(f"Training lease heartbeat failed: {exc}")

                        threading.Thread(target=heartbeat, name="kezlo-training-lease-heartbeat", daemon=True).start()
                        result = start_training({"profile": os.environ.get("KEZLO_TRAINING_PROFILE", "laptop")})
                        if not result.get("started"):
                            heartbeat_stop.set()
                            _rpc("release_kezlo_training_lease", {"p_worker_id": _WORKER_ID, "p_error": "Could not start training worker."})
                except Exception as exc:
                    _log(f"Automatic training coordinator will retry: {exc}")
            time.sleep(max(30, interval_seconds))

    thread = threading.Thread(target=worker, name="kezlo-automatic-training-coordinator", daemon=True)
    thread.start()
    return thread
