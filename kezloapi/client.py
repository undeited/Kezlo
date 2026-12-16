"""Tiny standard-library client for the locally running Kezlo application API."""
from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


class KezloClientError(RuntimeError):
    pass


class KezloClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8000", timeout: float = 60.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = max(1.0, float(timeout))

    def _get(self, path: str):
        request = Request(self.base_url + path, headers={"Accept": "application/json"})
        return self._read(request)

    def _post(self, path: str, payload: dict, headers: dict | None = None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request_headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if headers:
            request_headers.update(headers)
        request = Request(
            self.base_url + path,
            data=body,
            headers=request_headers,
            method="POST",
        )
        return self._read(request)

    def _read(self, request: Request):
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = response.read(2_000_000)
        except HTTPError as exc:
            detail = exc.read(4000).decode("utf-8", errors="replace")
            raise KezloClientError(f"KezloAPI returned HTTP {exc.code}: {detail}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise KezloClientError(f"Could not connect to KezloAPI at {self.base_url}: {exc}") from exc
        try:
            return json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise KezloClientError("KezloAPI returned invalid JSON.") from exc

    def health(self):
        return self._get("/kezloapi/v1/health")

    def search_knowledge(self, query: str, top_k: int = 5):
        return self._post("/kezloapi/v1/knowledge/search", {"query": query, "top_k": top_k})

    def chat(self, prompt: str, **options):
        return self._post("/kezloapi/v1/chat", {"prompt": prompt, **options, "stream": False})

    def generate_code(self, prompt: str, **options):
        return self._post("/kezloapi/v1/code", {"prompt": prompt, **options, "stream": False})

    def plan(self, task: str):
        return self._post("/kezloapi/v1/tools/plan", {"task": task})

    def debug(self, code: str, language: str, workspace_id: str, filename: str = ""):
        return self._post("/kezloapi/v1/tools/debug", {
            "code": code, "language": language, "workspace_id": workspace_id,
            "filename": filename,
        })

    def run_code(self, code: str, language: str, workspace_id: str, filename: str = ""):
        return self._post("/kezloapi/v1/tools/execute", {
            "code": code, "language": language, "workspace_id": workspace_id,
            "filename": filename,
        })

    def create_files(self, files: list[dict], workspace_id: str):
        return self._post("/kezloapi/v1/tools/files/create", {
            "files": files, "workspace_id": workspace_id,
        })

    def list_files(self, workspace_id: str):
        return self._get("/kezloapi/v1/tools/files?workspace_id=" + quote(workspace_id, safe=""))

    def read_image(self, image_data_url: str, filename: str = "uploaded-image"):
        return self._post("/kezloapi/v1/ocr", {
            "image_data_url": image_data_url, "filename": filename,
        })

    def analyze_worksheet(self, image_data_url: str, filename: str = "worksheet-image", use_web_search: bool = False):
        return self._post("/kezloapi/v1/worksheet/analyze", {
            "image_data_url": image_data_url, "filename": filename,
            "use_web_search": bool(use_web_search),
        })

    def worksheet_status(self):
        return self._get("/kezloapi/v1/worksheet/status")

    def read_text_from_web_images(self, query: str):
        return self._post("/kezloapi/v1/ocr/search", {"query": query})

    def tools_status(self):
        return self._get("/kezloapi/v1/tools/status")


# Backwards-compatible aliases for scripts using the previous project name.
KezloClient = KezloClient
KezloClientError = KezloClientError
