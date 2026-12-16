import json
import socket
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from api.index import handler


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class DeploymentConfigTests(unittest.TestCase):
    def test_vercel_config_routes_both_api_prefixes(self):
        config = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))
        sources = {item["source"] for item in config["rewrites"]}
        self.assertIn("/kezloapi/:path*", sources)
        self.assertIn("/api/v1/:path*", sources)
        self.assertIn("api/index.py", config["functions"])

    def test_vercel_includes_remote_browser_client_but_excludes_local_training_modules(self):
        config = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))
        function = config["functions"]["api/index.py"]
        included = function["includeFiles"]
        excluded = function["excludeFiles"]
        ignored = (PROJECT_ROOT / ".vercelignore").read_text(encoding="utf-8")
        for path in ("browser_website_cloner.py", "browserless_capture.js", "kezlo_browser_runtime.py"):
            self.assertIn(path, included)
            self.assertNotIn(path, ignored)
        for path in ("ocr/model.py", "ocr/data.py", "data/ocr/**", "grpo.py"):
            self.assertTrue(path in excluded or path in ignored)
        self.assertLessEqual(len(excluded), 256)
        requirements = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertNotIn("playwright", requirements.lower())

    def test_ocr_reader_imports_without_local_pytorch(self):
        code = "\n".join([
            "import builtins",
            "original = builtins.__import__",
            "def without_torch(name, *args, **kwargs):",
            "    if name == 'torch' or name.startswith('torch.'):",
            "        raise ModuleNotFoundError('torch is intentionally unavailable')",
            "    return original(name, *args, **kwargs)",
            "builtins.__import__ = without_torch",
            "import ocr.reader",
            "assert ocr.reader.KezloOCR is None",
            "assert ocr.reader._load_model() == (None, None)",
        ])
        result = subprocess.run([sys.executable, "-c", code], cwd=PROJECT_ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_render_blueprint_uses_supabase_for_accounts_not_a_local_disk(self):
        text = (PROJECT_ROOT / "render.yaml").read_text(encoding="utf-8")
        self.assertIn("healthCheckPath: /kezloapi/v1/health", text)
        self.assertIn("--host 0.0.0.0 --port $PORT", text)
        self.assertNotIn("mountPath:", text)
        self.assertNotIn("KEZLO_DB_PATH", text)
        self.assertTrue((PROJECT_ROOT / "supabase/schema.sql").exists())

    def test_vercel_adapter_restores_path_and_preserves_query(self):
        fake = SimpleNamespace(
            path="/api?__kezlo_path=%2Fkezloapi%2Fv1%2Fknowledge%2Fsearch&q=python"
        )
        handler._restore_original_api_path(fake)
        parsed = urlsplit(fake.path)
        self.assertEqual(parsed.path, "/kezloapi/v1/knowledge/search")
        self.assertEqual(parsed.query, "q=python")

    def test_vercel_adapter_rejects_non_api_target(self):
        fake = SimpleNamespace(path="/api?__kezlo_path=%2F..%2FREADME.md")
        handler._restore_original_api_path(fake)
        self.assertEqual(fake.path, "/__invalid_kezlo_route__")

    def _dispatch_vercel_request(self, method, path, payload=None, origin=None):
        request_socket, client_socket = socket.socketpair()
        client_socket.settimeout(3)
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        headers = [f"{method} {path} HTTP/1.1", "Host: localhost", "Connection: keep-alive"]
        if origin:
            headers.append(f"Origin: {origin}")
        if payload is not None:
            headers.extend([
                "Content-Type: application/json",
                f"Content-Length: {len(body)}",
            ])
        client_socket.sendall(("\r\n".join(headers) + "\r\n\r\n").encode() + body)
        try:
            handler(request_socket, ("127.0.0.1", 12345), None)
            response = b""
            while b"\r\n\r\n" not in response:
                response += client_socket.recv(65536)
            head, response_body = response.split(b"\r\n\r\n", 1)
            content_length = 0
            for line in head.split(b"\r\n"):
                if line.lower().startswith(b"content-length:"):
                    content_length = int(line.split(b":", 1)[1].strip())
            while len(response_body) < content_length:
                response_body += client_socket.recv(65536)
            return head, response_body[:content_length]
        finally:
            client_socket.close()
            request_socket.close()

    def test_vercel_function_serves_health_endpoint(self):
        head, body = self._dispatch_vercel_request(
            "GET", "/api?__kezlo_path=%2Fkezloapi%2Fv1%2Fhealth"
        )
        self.assertIn(b"200 OK", head)
        self.assertEqual(json.loads(body), {"status": "ok"})
        self.assertIn(b"Cache-Control: no-store", head)

    def test_vercel_function_serves_local_code_generation_without_loaded_model(self):
        head, body = self._dispatch_vercel_request(
            "POST",
            "/api?__kezlo_path=%2Fkezloapi%2Fv1%2Fcode",
            {"prompt": "Write a Python binary search function for a sorted list", "stream": False},
        )
        payload = json.loads(body)
        self.assertIn(b"200 OK", head)
        self.assertNotIn("api", payload)
        self.assertNotIn("model", payload)
        self.assertIn("binary_search", payload["choices"][0]["text"])

    def test_vercel_config_adds_baseline_security_headers(self):
        config = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))
        headers = config.get("headers", [])
        all_headers = {item["key"].lower(): item["value"] for rule in headers for item in rule["headers"]}
        self.assertEqual(all_headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(all_headers.get("x-frame-options"), "DENY")
        self.assertIn("microphone=()", all_headers.get("permissions-policy", ""))

    def test_clone_website_validation_errors_are_returned_as_json(self):
        head, body = self._dispatch_vercel_request(
            "POST",
            "/api?__kezlo_path=%2Fkezloapi%2Fv1%2Fclone-website",
            {"url": "file:///etc/passwd", "mode": "hosted"},
        )
        payload = json.loads(body)
        self.assertIn(b"400", head)
        self.assertIn("error", payload)
        self.assertIn("https://", payload["error"])

    def test_weather_route_requires_location_before_fetching(self):
        head, body = self._dispatch_vercel_request(
            "POST",
            "/api?__kezlo_path=%2Fkezloapi%2Fv1%2Fweather",
            {"location": ""},
        )
        payload = json.loads(body)
        self.assertIn(b"400", head)
        self.assertFalse(payload["ok"])
        self.assertIn("city or ZIP", payload["error"])

    def test_vercel_function_serves_safe_task_planning(self):
        head, body = self._dispatch_vercel_request(
            "POST",
            "/api?__kezlo_path=%2Fkezloapi%2Fv1%2Ftools%2Fplan",
            {"task": "Build and test a simple website"},
        )
        payload = json.loads(body)
        self.assertIn(b"200 OK", head)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["title"], "Implementation plan")

    def test_vercel_function_serves_static_debugging_but_disables_command_runner(self):
        workspace_id = "6db81326-774e-4a75-9365-4ca579a7f1c0"
        head, body = self._dispatch_vercel_request(
            "POST",
            "/api?__kezlo_path=%2Fkezloapi%2Fv1%2Ftools%2Fdebug",
            {"code": "def broken(:\n    pass\n", "language": "python", "workspace_id": workspace_id},
        )
        payload = json.loads(body)
        self.assertIn(b"200 OK", head)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["diagnostics"][0]["severity"], "error")

        status_head, status_body = self._dispatch_vercel_request(
            "GET", "/api?__kezlo_path=%2Fkezloapi%2Fv1%2Ftools%2Fstatus"
        )
        status_payload = json.loads(status_body)
        self.assertIn(b"200 OK", status_head)
        self.assertEqual(status_payload, {
            "planning": True,
            "debugging": True,
            "command_execution_enabled": False,
        })
        self.assertNotIn(b"/tmp/", status_body)

    def test_vercel_api_cors_is_same_origin_only(self):
        path = "/api?__kezlo_path=%2Fkezloapi%2Fv1%2Fhealth"
        same_head, _ = self._dispatch_vercel_request("GET", path, origin="http://localhost")
        other_head, _ = self._dispatch_vercel_request("GET", path, origin="https://other.example")
        self.assertIn(b"Access-Control-Allow-Origin: http://localhost", same_head)
        self.assertNotIn(b"Access-Control-Allow-Origin", other_head)


if __name__ == "__main__":
    unittest.main()

    def test_frontend_keeps_links_in_current_tab_and_supports_responsive_layouts(self):
        script = (PROJECT_ROOT / "js/script.js").read_text(encoding="utf-8")
        styles = (PROJECT_ROOT / "css/style.css").read_text(encoding="utf-8")
        browser_cloner = (PROJECT_ROOT / "browser_website_cloner.py").read_text(encoding="utf-8")
        self.assertIn("link.target = '_self'", script)
        self.assertIn("new MutationObserver(enforceSingleTabLinks)", script)
        self.assertIn('page.on("popup", lambda popup: popup.close())', browser_cloner)
        self.assertIn("@media (max-width: 768px)", styles)
        self.assertIn("@media (max-width: 480px)", styles)
        self.assertIn("@media (max-height: 520px) and (orientation: landscape)", styles)
        self.assertIn("env(safe-area-inset-bottom)", styles)
        self.assertIn("@media (pointer: coarse)", styles)
