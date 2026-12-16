"""Vercel Python Function adapter for Kezlo's existing HTTP API.

Vercel rewrites /kezloapi/* and /api/v1/* to this one function. The original
path is passed in the __kezlo_path query parameter and restored before the
existing KezloHTTPHandler dispatches the request.
"""
from __future__ import annotations

import os
from urllib.parse import parse_qs, urlencode, urlsplit

# Account credentials and cloud-synced user data are managed by Supabase in
# the browser. This Python function serves Kezlo's local inference/search API.
os.environ.setdefault("KEZLO_DISABLE_MODEL_LOAD", "1")
os.environ.setdefault("KEZLO_PUBLIC_BIND", "1")
os.environ.setdefault("VERCEL", "1")
os.environ.setdefault("KEZLO_WORKSPACE_DIR", "/tmp/kezlo-workspaces")

from server import KezloHTTPHandler  # noqa: E402


class handler(KezloHTTPHandler):
    """Run Kezlo's existing API handler inside a Vercel Python Function."""

    def _restore_original_api_path(self) -> None:
        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query, keep_blank_values=True)
        target = query.pop("__kezlo_path", [None])[0]
        if not target:
            return

        # Only allow the two API prefixes. Never turn a rewrite parameter into
        # an arbitrary filesystem path for SimpleHTTPRequestHandler.
        if not (target.startswith("/kezloapi/") or target.startswith("/api/v1/")):
            self.path = "/__invalid_kezlo_route__"
            return

        forwarded_query = urlencode(query, doseq=True)
        self.path = target + ("?" + forwarded_query if forwarded_query else "")

    def do_GET(self):
        self._restore_original_api_path()
        return super().do_GET()

    def do_HEAD(self):
        self._restore_original_api_path()
        return super().do_HEAD()

    def do_POST(self):
        self._restore_original_api_path()
        return super().do_POST()

    def do_OPTIONS(self):
        self._restore_original_api_path()
        return super().do_OPTIONS()
