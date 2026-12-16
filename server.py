                      
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse, urlsplit, parse_qs
import argparse
import json
import ipaddress
import logging
import socket
import uuid
import math
import os
import re
import threading
import time
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from web_search import web_scavenge
from kezloapi import KezloAPI
from kezloapi.tools import ToolError
from supabase_storage import prepare_runtime_assets
from website_cloner import CloneError
from kezlo_browser_runtime import BrowserFunctionRejected, BrowserRuntimeError

try:
    import torch
    import torch.nn as nn
    from torch.nn import functional as F
except ImportError:
    torch = None
    nn = None
    F = None


def classify_website_clone_failure(exc: Exception, reference: str) -> tuple[int, dict]:
    if isinstance(exc, BrowserFunctionRejected):
        return 502, {
            "ok": False,
            "code": "browser_function_rejected",
            "error": str(exc),
            "reference": reference,
        }
    if isinstance(exc, BrowserRuntimeError):
        return 503, {
            "ok": False,
            "code": "browser_provider_unavailable",
            "error": str(exc),
            "reference": reference,
        }
    if isinstance(exc, HTTPError):
        return 502, {
            "ok": False,
            "code": "target_http_error",
            "error": f"The target website returned HTTP {exc.code} while Kezlo was downloading it.",
            "reference": reference,
        }
    if isinstance(exc, URLError):
        reason_type = type(exc.reason).__name__
        return 502, {
            "ok": False,
            "code": "target_connection_error",
            "error": f"Kezlo could not reach the target website ({reason_type}). Check the URL, DNS, and target-site availability.",
            "reference": reference,
        }
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return 504, {
            "ok": False,
            "code": "clone_timeout",
            "error": "Website export timed out before it could finish. Try a smaller site or use a faster page.",
            "reference": reference,
        }
    if isinstance(exc, OSError):
        return 502, {
            "ok": False,
            "code": "clone_io_error",
            "error": f"A network or file operation failed during export ({type(exc).__name__}).",
            "reference": reference,
        }
    return 500, {
        "ok": False,
        "code": "clone_internal_error",
        "error": f"Kezlo encountered an internal export error ({type(exc).__name__}). Check the Vercel function logs using reference {reference}.",
        "reference": reference,
    }


def inference_no_grad():
    """Apply torch.no_grad when PyTorch is installed; otherwise stay importable."""
    if torch is not None:
        return torch.no_grad()
    return lambda function: function

BASE_DIR = Path(__file__).resolve().parent


def load_local_environment():
    env_path = BASE_DIR / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key.replace("_", "").isalnum():
            os.environ.setdefault(key, value)


load_local_environment()
RUNTIME_ASSET_ROOT = prepare_runtime_assets(BASE_DIR)
DATA_DIR = RUNTIME_ASSET_ROOT / "data"
BRAIN_PATH = DATA_DIR / "brain.json"
TOKENIZER_PATH = DATA_DIR / "tokenizer.json"

_CONNECTIVITY_LOCK = threading.Lock()
_CONNECTIVITY_CACHE = {"checked_at": 0.0, "internet_connected": None}


def check_internet_connectivity(cache_seconds: int = 10) -> bool:
    """Check public internet reachability without using any AI/provider API.

    A small cache prevents frequent browser polling from making repeated
    outbound requests. The checks only request tiny public connectivity pages.
    """
    now = time.time()
    with _CONNECTIVITY_LOCK:
        cached_value = _CONNECTIVITY_CACHE["internet_connected"]
        if cached_value is not None and now - _CONNECTIVITY_CACHE["checked_at"] < cache_seconds:
            return bool(cached_value)

    probes = (
        "https://www.google.com/generate_204",
        "https://example.com/robots.txt",
    )
    connected = False
    for url in probes:
        request = Request(
            url,
            headers={"User-Agent": "Kezlo-Connectivity-Check/1.0", "Cache-Control": "no-cache"},
            method="GET",
        )
        try:
            with urlopen(request, timeout=1.8) as response:
                if 200 <= int(response.status) < 400:
                    connected = True
                    break
        except (URLError, HTTPError, TimeoutError, OSError, ValueError):
            continue

    with _CONNECTIVITY_LOCK:
        _CONNECTIVITY_CACHE["checked_at"] = time.time()
        _CONNECTIVITY_CACHE["internet_connected"] = connected
    return connected


def get_model_details() -> dict:
    model = RUNTIME.model if "RUNTIME" in globals() else None
    if model is None:
        return {}
    try:
        parameter_count = sum(int(parameter.numel()) for parameter in model.parameters())
    except Exception:
        parameter_count = 0
    return {
        "n_embd": int(getattr(model, "n_embd", 0) or 0),
        "n_head": int(getattr(model, "n_head", 0) or 0),
        "n_layer": int(getattr(model, "n_layer", len(getattr(model, "blocks", []))) or 0),
        "block_size": int(getattr(model, "block_size", 0) or 0),
        "parameters": parameter_count,
    }


def decode_bpe_tokens(raw_tokens):
    joined = "".join(raw_tokens)
    return (
        joined.replace("\u0120", " ")
        .replace("\u010a", "\n")
        .replace("\u010d", "\r")
        .replace("\u0109", "\t")
    )

if torch is not None:

    class RMSNorm(nn.Module):
        def __init__(self, dim: int, eps: float = 1e-6):
            super().__init__()
            self.eps = eps
            self.weight = nn.Parameter(torch.ones(dim))

        def forward(self, x):
            norm = x.pow(2).mean(dim=-1, keepdim=True)
            return x * torch.rsqrt(norm + self.eps) * self.weight

    def precompute_rope_freqs(
        head_dim: int, max_seq_len: int, theta: float = 10000.0, device=None
    ):
        freqs = 1.0 / (
            theta ** (torch.arange(0, head_dim, 2, device=device).float() / head_dim)
        )
        t = torch.arange(max_seq_len, device=device).float()
        angles = torch.outer(t, freqs)
        return torch.cos(angles), torch.sin(angles)

    def apply_rope(x, cos, sin):
        T = x.size(2)
        cos_t = cos[:T].unsqueeze(0).unsqueeze(0)
        sin_t = sin[:T].unsqueeze(0).unsqueeze(0)
        x_even = x[..., 0::2]
        x_odd = x[..., 1::2]
        out_even = x_even * cos_t - x_odd * sin_t
        out_odd = x_even * sin_t + x_odd * cos_t
        return torch.stack((out_even, out_odd), dim=-1).flatten(-2)

    class CausalSelfAttentionV2(nn.Module):
        def __init__(self, n_embd: int, n_head: int):
            super().__init__()
            self.n_head = n_head
            self.head_dim = n_embd // n_head
            self.q_proj = nn.Linear(n_embd, n_embd, bias=False)
            self.k_proj = nn.Linear(n_embd, n_embd, bias=False)
            self.v_proj = nn.Linear(n_embd, n_embd, bias=False)
            self.o_proj = nn.Linear(n_embd, n_embd, bias=False)

        def forward(self, x, cos, sin):
            B, T, C = x.shape
            q = self.q_proj(x).view(B, T, self.n_head, self.head_dim).transpose(1, 2)
            k = self.k_proj(x).view(B, T, self.n_head, self.head_dim).transpose(1, 2)
            v = self.v_proj(x).view(B, T, self.n_head, self.head_dim).transpose(1, 2)

            q = apply_rope(q, cos, sin)
            k = apply_rope(k, cos, sin)

            att = (q @ k.transpose(-2, -1)) * (1.0 / math.sqrt(self.head_dim))
            mask = torch.tril(torch.ones(T, T, device=x.device, dtype=torch.bool))
            att = att.masked_fill(~mask, float("-inf"))
            att = F.softmax(att, dim=-1)
            y = (att @ v).transpose(1, 2).contiguous().view(B, T, C)
            return self.o_proj(y)

    class SwiGLUFeedForward(nn.Module):
        def __init__(self, n_embd: int, hidden_dim: int):
            super().__init__()
            self.w_gate = nn.Linear(n_embd, hidden_dim, bias=False)
            self.w_up = nn.Linear(n_embd, hidden_dim, bias=False)
            self.w_down = nn.Linear(hidden_dim, n_embd, bias=False)

        def forward(self, x):
            return self.w_down(F.silu(self.w_gate(x)) * self.w_up(x))

    class TransformerBlockV2(nn.Module):
        def __init__(self, n_embd: int, n_head: int, hidden_dim: int):
            super().__init__()
            self.norm1 = RMSNorm(n_embd)
            self.attn = CausalSelfAttentionV2(n_embd, n_head)
            self.norm2 = RMSNorm(n_embd)
            self.ffn = SwiGLUFeedForward(n_embd, hidden_dim)

        def forward(self, x, cos, sin):
            x = x + self.attn(self.norm1(x), cos, sin)
            x = x + self.ffn(self.norm2(x))
            return x

    class KezloInferenceV2(nn.Module):
        def __init__(self, cfg: dict):
            super().__init__()
            self.vocab_size = int(cfg["vocab_size"])
            self.n_embd = int(cfg["n_embd"])
            self.n_head = int(cfg["n_head"])
            self.n_layer = int(cfg["n_layer"])
            self.block_size = int(cfg["block_size"])
            hidden_dim = int(
                cfg.get("hidden_dim") or (((int(8 * self.n_embd / 3) + 31) // 32) * 32)
            )

            self.tok_emb = nn.Embedding(self.vocab_size, self.n_embd)
            self.blocks = nn.ModuleList(
                [
                    TransformerBlockV2(self.n_embd, self.n_head, hidden_dim)
                    for _ in range(self.n_layer)
                ]
            )
            self.norm_f = RMSNorm(self.n_embd)
            self.lm_head = nn.Linear(self.n_embd, self.vocab_size, bias=False)
            self.lm_head.weight = self.tok_emb.weight

            cos, sin = precompute_rope_freqs(
                self.n_embd // self.n_head, self.block_size
            )
            self.register_buffer("rope_cos", cos, persistent=False)
            self.register_buffer("rope_sin", sin, persistent=False)

        @torch.no_grad()
        def forward(self, idx):
            x = self.tok_emb(idx)
            for block in self.blocks:
                x = block(x, self.rope_cos, self.rope_sin)
            x = self.norm_f(x)
            return self.lm_head(x)

class KezloRuntime:
    def __init__(self):
        self.model = None
        self.architecture = "unloaded"
        self.tokenizer_mode = "none"
        self.hf_tokenizer = None
        self.stoi = {}
        self.itos = {}
        self.is_bpe = False
        self.last_mtime = 0.0
        self.device = (
            "cuda"
            if (torch is not None and torch.cuda.is_available())
            else (
                "mps"
                if (
                    torch is not None
                    and hasattr(torch.backends, "mps")
                    and torch.backends.mps.is_available()
                )
                else "cpu"
            )
        )
        self.reload_if_needed()

    def reload_if_needed(self):
        if os.environ.get("KEZLO_DISABLE_MODEL_LOAD", "").strip().lower() in {"1", "true", "yes", "on"}:
            self.architecture = "disabled-hosted-runtime"
            return
        if not BRAIN_PATH.exists() or torch is None:
            return
        mtime = BRAIN_PATH.stat().st_mtime
        if mtime <= self.last_mtime and self.model is not None:
            return

        try:
            payload = json.loads(BRAIN_PATH.read_text(encoding="utf-8"))
            arch = payload.get("architecture", "kezlo-v1")
            cfg = payload.get("config", {})
            weights = payload.get("weights", {})

            self.stoi = {str(k): int(v) for k, v in payload.get("stoi", {}).items()}
            self.itos = {int(k): str(v) for k, v in payload.get("itos", {}).items()}
            self.is_bpe = bool(payload.get("is_bpe", False))

            if TOKENIZER_PATH.exists():
                try:
                    from tokenizers import Tokenizer

                    self.hf_tokenizer = Tokenizer.from_file(str(TOKENIZER_PATH))
                    self.tokenizer_mode = "bpe"
                    self.is_bpe = True
                except Exception:
                    self.hf_tokenizer = None
                    self.tokenizer_mode = "vocab-table"
            else:
                self.hf_tokenizer = None
                self.tokenizer_mode = "vocab-table"

            if arch == "kezlo-v2-rope-swiglu":
                model = KezloInferenceV2(cfg)
                with torch.no_grad():
                    model.tok_emb.weight.copy_(
                        torch.tensor(weights["tok_emb"], dtype=torch.float32)
                    )
                    model.norm_f.weight.copy_(
                        torch.tensor(weights["norm_f"], dtype=torch.float32)
                    )
                    blocks_list = weights.get("blocks") or weights.get("layers") or []
                    for i, b in enumerate(blocks_list):
                        blk = model.blocks[i]
                        blk.norm1.weight.copy_(
                            torch.tensor(
                                b.get("norm1") or b["ln1_weight"], dtype=torch.float32
                            )
                        )
                        blk.norm2.weight.copy_(
                            torch.tensor(
                                b.get("norm2") or b["ln2_weight"], dtype=torch.float32
                            )
                        )
                        if "q_proj" in b:
                            blk.attn.q_proj.weight.copy_(
                                torch.tensor(b["q_proj"], dtype=torch.float32)
                            )
                            blk.attn.k_proj.weight.copy_(
                                torch.tensor(b["k_proj"], dtype=torch.float32)
                            )
                            blk.attn.v_proj.weight.copy_(
                                torch.tensor(b["v_proj"], dtype=torch.float32)
                            )
                            blk.attn.o_proj.weight.copy_(
                                torch.tensor(b["o_proj"], dtype=torch.float32)
                            )
                        elif "c_attn_weight" in b:
                            c_attn = torch.tensor(
                                b["c_attn_weight"], dtype=torch.float32
                            )
                            q_w, k_w, v_w = c_attn.chunk(3, dim=0)
                            blk.attn.q_proj.weight.copy_(q_w)
                            blk.attn.k_proj.weight.copy_(k_w)
                            blk.attn.v_proj.weight.copy_(v_w)
                            blk.attn.o_proj.weight.copy_(
                                torch.tensor(b["c_proj_weight"], dtype=torch.float32)
                            )
                        blk.ffn.w_gate.weight.copy_(
                            torch.tensor(b["w_gate"], dtype=torch.float32)
                        )
                        blk.ffn.w_up.weight.copy_(
                            torch.tensor(b["w_up"], dtype=torch.float32)
                        )
                        blk.ffn.w_down.weight.copy_(
                            torch.tensor(b["w_down"], dtype=torch.float32)
                        )

                model.to(self.device).eval()
                self.model = model
                self.architecture = arch
                self.last_mtime = mtime
                print(
                    f"[Server] Loaded {arch} ({cfg.get('vocab_size')} vocab, "
                    f"tokenizer={self.tokenizer_mode}) on {self.device}."
                )
        except Exception as exc:
            print(f"[Server] Failed to load brain.json: {exc}")

    def encode(self, text: str):
        if self.hf_tokenizer is not None:
            return self.hf_tokenizer.encode(text).ids
        if not self.stoi:
            return []
        if not self.is_bpe:
            return [self.stoi[c] for c in text if c in self.stoi]

        norm = text.replace(" ", "\u0120").replace("\n", "\u010a")
        ids = []
        i = 0
        max_len = max((len(k) for k in self.stoi.keys()), default=1)
        while i < len(norm):
            matched = False
            for length in range(min(max_len, len(norm) - i), 0, -1):
                sub = norm[i : i + length]
                if sub in self.stoi:
                    ids.append(self.stoi[sub])
                    i += length
                    matched = True
                    break
            if not matched:
                i += 1
        return ids

    def decode(self, ids):
        if self.hf_tokenizer is not None:
            return self.hf_tokenizer.decode(ids, skip_special_tokens=False)
        raw_tokens = [self.itos.get(int(i), "") for i in ids]
        if self.is_bpe:
            return decode_bpe_tokens(raw_tokens)
        return "".join(raw_tokens)

    @inference_no_grad()
    def stream_tokens(
        self,
        prompt: str,
        max_tokens: int = 256,
        temperature: float = 0.5,
        top_k: int = 24,
        top_p: float = 0.9,
        stop_seqs=None,
    ):
        self.reload_if_needed()
        if self.model is None or torch is None:
            return

        stop_seqs = stop_seqs or ["<END>", "<|endoftext|>", "\nUser:"]
        prompt_ids = self.encode(prompt)
        if not prompt_ids:
            prompt_ids = [0]

        idx = torch.tensor(
            [prompt_ids[-self.model.block_size :]], dtype=torch.long, device=self.device
        )
        generated_ids = []
        emitted_text = ""

        for _ in range(max_tokens):
            idx_cond = idx[:, -self.model.block_size :]
            logits = self.model(idx_cond)[:, -1, :]

            if temperature <= 1e-5:
                next_id = torch.argmax(logits, dim=-1, keepdim=True)
            else:
                logits = logits / temperature
                if top_k > 0:
                    v, _ = torch.topk(logits, min(top_k, logits.size(-1)))
                    logits[logits < v[:, [-1]]] = float("-inf")
                probs = F.softmax(logits, dim=-1)
                if 0.0 < top_p < 1.0:
                    sorted_probs, sorted_indices = torch.sort(probs, descending=True)
                    cum_probs = torch.cumsum(sorted_probs, dim=-1)
                    remove_mask = cum_probs > top_p
                    remove_mask[..., 1:] = remove_mask[..., :-1].clone()
                    remove_mask[..., 0] = False
                    sorted_probs[remove_mask] = 0.0
                    sorted_probs = sorted_probs / sorted_probs.sum(dim=-1, keepdim=True)
                    sampled = torch.multinomial(sorted_probs, num_samples=1)
                    next_id = sorted_indices.gather(-1, sampled)
                else:
                    next_id = torch.multinomial(probs, num_samples=1)

            tok_val = int(next_id.item())
            generated_ids.append(tok_val)
            idx = torch.cat((idx, next_id), dim=1)

            full_decoded = self.decode(generated_ids)

            hit_stop = False
            clean_decoded = full_decoded
            for s in stop_seqs:
                if s and s in clean_decoded:
                    clean_decoded = clean_decoded.split(s)[0]
                    hit_stop = True

            if len(clean_decoded) > len(emitted_text):
                delta = clean_decoded[len(emitted_text) :]
                emitted_text = clean_decoded
                yield delta

            if hit_stop:
                break

RUNTIME = KezloRuntime()
KEZLO_API = KezloAPI(RUNTIME, BASE_DIR, asset_root=RUNTIME_ASSET_ROOT)

class KezloHTTPHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def log_message(self, format, *args):
        print(f"[HTTP] {self.address_string()} - {format % args}")

    def _cors_origin(self):
        origin = self.headers.get("Origin", "").strip()
        if not origin:
            return None
        if origin == "null" and not os.environ.get("VERCEL"):
            return origin
        try:
            parsed = urlsplit(origin)
        except ValueError:
            return None
        request_host = self.headers.get("Host", "").strip().lower()
        if parsed.scheme in {"http", "https"} and parsed.netloc.lower() == request_host:
            return origin
        if not os.environ.get("VERCEL") and parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
            return origin
        return None

    def send_json(self, status: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        allowed_origin = self._cors_origin()
        if allowed_origin:
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        allowed_origin = self._cors_origin()
        if allowed_origin:
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _is_hidden_path(self, path: str) -> bool:
        decoded_path = unquote(path)
        return any(
            part.startswith(".")
            for part in Path(decoded_path).parts
            if part not in {".", "..", "/"}
        )

    def do_HEAD(self):
        parsed = urlparse(self.path)
        if self._is_hidden_path(parsed.path):
            self.send_error(404, "Not found")
            return
        super().do_HEAD()

    def do_GET(self):
        parsed = urlparse(self.path)
        if self._is_hidden_path(parsed.path):
            self.send_error(404, "Not found")
            return
        if parsed.path in {"/api/v1/health", "/kezloapi/v1/health"}:
            if os.environ.get("VERCEL"):
                self.send_json(200, {"status": "ok"})
            else:
                RUNTIME.reload_if_needed()
                health = KEZLO_API.health()
                health["account_backend"] = "supabase-client"
                health["model"] = get_model_details()
                self.send_json(200, health)
            return
        if parsed.path == "/kezloapi/v1/training/status":
            if os.environ.get("VERCEL") or not self._local_execution_request_allowed():
                self.send_json(403, {"error": "Background training is available only in the local Kezlo app."})
            else:
                from background_training import status as background_training_status
                self.send_json(200, background_training_status())
            return
        if parsed.path == "/kezloapi/v1/connectivity":
            RUNTIME.reload_if_needed()
            self.send_json(200, {
                "local_server": True,
                "internet_connected": check_internet_connectivity(),
                "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            })
            return
        if parsed.path == "/kezloapi/v1/knowledge/search":
            query = parse_qs(parsed.query).get("q", [""])[0]
            result = KEZLO_API.search_knowledge(query)
            if os.environ.get("VERCEL"):
                result = {"query": result.get("query", query), "results": result.get("results", [])}
            self.send_json(200, result)
            return
        if parsed.path == "/kezloapi/v1/tools/status":
            if os.environ.get("VERCEL"):
                self.send_json(200, {"planning": True, "debugging": True, "command_execution_enabled": False})
            else:
                self.send_json(200, KEZLO_API.tools.status())
            return
        if parsed.path == "/kezloapi/v1/tools/files":
            workspace_id = parse_qs(parsed.query).get("workspace_id", [""])[0]
            try:
                self.send_json(200, KEZLO_API.tools.list_files(workspace_id))
            except ToolError as exc:
                self.send_json(exc.status, {"error": str(exc)})
            return
        if parsed.path == "/kezloapi/v1/worksheet/status":
            if os.environ.get("VERCEL"):
                manifest_path = DATA_DIR / "worksheet" / "dataset_manifest.json"
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    manifest = {}
                sample_dir = DATA_DIR / "worksheet" / "sample_pages"
                sample_count = len(list(sample_dir.glob("worksheet_*.jpg"))) if sample_dir.exists() else 0
                self.send_json(200, {
                    "available": True,
                    "image_preprocessing": True,
                    "math_solver_available": True,
                    "math_training_examples": int(manifest.get("math_rows", 0)),
                    "math_ocr_training_examples": int(manifest.get("math_ocr_rows", 0)),
                    "sample_worksheet_pages": sample_count,
                    "web_research_available": True,
                    "hosted_ai_api": False,
                })
                return
            try:
                from ocr.reader import OCR_CHECKPOINT, _load_model
                from worksheet.router import MODEL_PATH
                import importlib.util
                model, metadata = _load_model()
                manifest_path = DATA_DIR / "worksheet" / "dataset_manifest.json"
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    manifest = {}
                self.send_json(200, {
                    "available": True,
                    "image_preprocessing": True,
                    "deskew_and_adaptive_threshold": True,
                    "layout_region_detection": True,
                    "question_router_available": MODEL_PATH.exists(),
                    "question_router_training_rows": int((json.loads(MODEL_PATH.read_text(encoding="utf-8")).get("training") or {}).get("rows", 0)) if MODEL_PATH.exists() else 0,
                    "math_solver_available": importlib.util.find_spec("sympy") is not None,
                    "math_solver_card_available": (DATA_DIR / "worksheet" / "math_solver_card.json").exists(),
                    "math_training_examples": int(manifest.get("math_rows", 0)),
                    "math_ocr_training_examples": int(manifest.get("math_ocr_rows", 0)),
                    "ocr_checkpoint_available": OCR_CHECKPOINT.exists() and model is not None,
                    "ocr_training_steps": int((metadata or {}).get("steps", 0)),
                    "sample_worksheet_pages": len(list((DATA_DIR / "worksheet" / "sample_pages").glob("worksheet_*.jpg"))) if (DATA_DIR / "worksheet" / "sample_pages").exists() else 0,
                    "optional_local_tesseract": os.environ.get("KEZLO_OCR_USE_TESSERACT", "1").lower() not in {"0", "false", "no"},
                    "web_research_available": True,
                    "hosted_ai_api": False,
                    "note": "The local OCR/worksheet pipeline is experimental. Review recognized text, extracted math symbols, and answers before relying on them.",
                })
            except ImportError as exc:
                self.send_json(503, {
                    "available": False,
                    "error": "Run setup_local.py to enable worksheet analysis.",
                    "detail": str(exc),
                })
            return
        if parsed.path == "/kezloapi/v1/ocr/status":
            if os.environ.get("VERCEL"):
                self.send_json(200, {"available": False})
                return
            try:
                from ocr.reader import OCR_CHECKPOINT, _load_model
                model, metadata = _load_model()
                self.send_json(200, {
                    "available": True,
                    "custom_model_ready": bool(model is not None and int((metadata or {}).get("steps", 0)) >= 100),
                    "custom_model_steps": int((metadata or {}).get("steps", 0)),
                    "custom_model_checkpoint": OCR_CHECKPOINT.exists(),
                    "local_tesseract_fallback": bool(os.environ.get("KEZLO_OCR_USE_TESSERACT", "1").lower() not in {"0", "false", "no"}),
                    "no_hosted_ocr_api": True,
                })
            except ImportError as exc:
                self.send_json(503, {"available": False, "error": "Run setup_local.py to enable local OCR.", "detail": str(exc)})
            return
        super().do_GET()

    def _stream_local_completion(self, body: dict, force_code: bool = False):
        prompt = str(body.get("prompt", ""))
        try:
            max_tokens = max(16, min(int(body.get("max_tokens", 256)), 1200))
            temperature = max(0.0, min(float(body.get("temperature", 0.45)), 1.5))
            top_k = max(0, min(int(body.get("top_k", 24)), 256))
            top_p = max(0.05, min(float(body.get("top_p", 0.9)), 1.0))
        except (TypeError, ValueError):
            self.send_json(400, {"error": "Invalid KezloAPI generation settings."})
            return

        code_mode = bool(body.get("code_mode", False) or force_code)
        if code_mode:
            max_tokens = min(max_tokens, 1200)
        stop_seqs = body.get("stop") or ["<END>", "<|endoftext|>", "\nUser:"]
        stream = bool(body.get("stream", False))

        RUNTIME.reload_if_needed()

        if not stream:
            result = KEZLO_API.complete(
                prompt, max_tokens, temperature, top_k, top_p, stop_seqs,
                force_code=code_mode,
            )
            self.send_json(200, {
                "id": f"kezlo-{int(time.time())}",
                "object": "text_completion",
                "choices": [{"text": result["text"], "index": 0, "finish_reason": "stop"}],
            })
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "keep-alive")
        allowed_origin = self._cors_origin()
        if allowed_origin:
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.send_header("Vary", "Origin")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        try:
            for delta in KEZLO_API.stream(
                prompt, max_tokens, temperature, top_k, top_p, stop_seqs,
                force_code=code_mode,
            ):
                frame = json.dumps({"choices": [{"text": delta, "index": 0}]})
                self.wfile.write(f"data: {frame}\n\n".encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _local_execution_request_allowed(self) -> bool:
        """Accept execution requests only from the loopback browser/app origin."""
        try:
            remote = ipaddress.ip_address(str(self.client_address[0]).split("%", 1)[0])
            if getattr(remote, "ipv4_mapped", None):
                remote = remote.ipv4_mapped
            if not remote.is_loopback:
                return False
        except ValueError:
            return False
        if os.environ.get("KEZLO_PUBLIC_BIND") == "1":
            return False
        origin = self.headers.get("Origin", "").strip()
        if origin:
            try:
                origin_host = urlsplit(origin).hostname
                if origin.lower() != "null" and origin_host not in {"localhost", "127.0.0.1", "::1"}:
                    return False
            except ValueError:
                return False
        return True

    def do_POST(self):
        parsed = urlparse(self.path)
        content_len = int(self.headers.get("Content-Length", 0))
        image_routes = {"/kezloapi/v1/ocr", "/kezloapi/v1/worksheet/analyze"}
        max_body_bytes = 10_000_000 if parsed.path in image_routes else 2_000_000
        if content_len < 0 or content_len > max_body_bytes:
            self.send_json(413, {"error": "Request body is too large."})
            return
        raw_body = self.rfile.read(content_len) if content_len > 0 else b"{}"
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except json.JSONDecodeError:
            self.send_json(400, {"error": "Invalid JSON body"})
            return
        if not isinstance(body, dict):
            self.send_json(400, {"error": "Request body must be a JSON object."})
            return

        if parsed.path == "/kezloapi/v1/training/start":
            if os.environ.get("VERCEL") or not self._local_execution_request_allowed():
                self.send_json(403, {"error": "Background training is available only in the local Kezlo app."})
                return
            try:
                from background_training import start_training
                result = start_training(body)
                self.send_json(202 if result.get("started") else 409, result)
            except (TypeError, ValueError) as exc:
                self.send_json(400, {"error": str(exc)})
            return

        if parsed.path == "/kezloapi/v1/clone-website":
            website_url = str(body.get("url", "")).strip()[:2048]
            if not website_url:
                self.send_json(400, {"error": "Enter a website URL."})
                return
            try:
                clone_mode = str(body.get("mode", "hosted")).strip().lower()
                if clone_mode == "browser":
                    if not os.environ.get("KEZLO_BROWSER_WS_ENDPOINT", "").strip():
                        self.send_json(503, {"error": "Hosted Chromium is not configured. Add KEZLO_BROWSER_WS_ENDPOINT to the server environment, then redeploy Kezlo."})
                        return
                    from browser_website_cloner import clone_with_browser
                    result = clone_with_browser(website_url)
                else:
                    from website_cloner import clone_public_website
                    result = clone_public_website(website_url)
                self.send_json(200, {"ok": True, **result})
            except CloneError as exc:
                self.send_json(400, {"ok": False, "code": "clone_rejected", "error": str(exc)})
            except Exception as exc:
                reference = uuid.uuid4().hex[:12]
                status_code, payload = classify_website_clone_failure(exc, reference)
                if status_code == 500:
                    logging.exception("Website clone failed; reference=%s", reference)
                self.send_json(status_code, payload)
            return

        if parsed.path in {"/api/v1/search", "/kezloapi/v1/search"}:
            query = str(body.get("query", "")).strip()
            result = web_scavenge(query)
            self.send_json(200, {"result": result})
            return

        if parsed.path == "/kezloapi/v1/weather":
            location = str(body.get("location", "")).strip()[:120]
            if not location:
                self.send_json(400, {"ok": False, "error": "A city or ZIP code is required."})
                return
            try:
                from web_search.weather import scrape_weather
                self.send_json(200, scrape_weather(location))
            except Exception:
                self.send_json(502, {"ok": False, "error": "Weather.com could not be read right now."})
            return

        if parsed.path == "/kezloapi/v1/knowledge/search":
            query = str(body.get("query", "")).strip()
            try:
                top_k = int(body.get("top_k", 5))
            except (TypeError, ValueError):
                top_k = 5
            result = KEZLO_API.search_knowledge(query, top_k)
            if os.environ.get("VERCEL"):
                result = {"query": result.get("query", query), "results": result.get("results", [])}
            self.send_json(200, result)
            return

        if parsed.path == "/kezloapi/v1/knowledge/reindex":
            if os.environ.get("VERCEL"):
                self.send_json(403, {"error": "This operation is not available on the hosted service."})
            else:
                self.send_json(200, {"knowledge": KEZLO_API.reindex_knowledge()})
            return

        if parsed.path == "/kezloapi/v1/tools/plan":
            try:
                self.send_json(200, KEZLO_API.tools.plan(str(body.get("task", ""))))
            except ToolError as exc:
                self.send_json(exc.status, {"error": str(exc)})
            return

        if parsed.path == "/kezloapi/v1/tools/debug":
            try:
                result = KEZLO_API.tools.debug_code(
                    code=str(body.get("code", "")),
                    language=str(body.get("language", "text")),
                    filename=str(body.get("filename", "")),
                    workspace_id=str(body.get("workspace_id", "")),
                    run=False,
                    token="",
                )
                self.send_json(200, result)
            except ToolError as exc:
                self.send_json(exc.status, {"error": str(exc)})
            return

        if parsed.path == "/kezloapi/v1/tools/execute":
            if not self._local_execution_request_allowed():
                self.send_json(403, {"error": "Local code execution is available only from the Kezlo app running on this computer."})
                return
            try:
                result = KEZLO_API.tools.run_code(
                    code=str(body.get("code", "")),
                    language=str(body.get("language", "text")),
                    workspace_id=str(body.get("workspace_id", "")),
                    filename=str(body.get("filename", "")),
                )
                self.send_json(200, result)
            except ToolError as exc:
                self.send_json(exc.status, {"error": str(exc)})
            return

        if parsed.path == "/kezloapi/v1/tools/files/create":
            try:
                result = KEZLO_API.tools.create_files(
                    workspace_id=str(body.get("workspace_id", "")),
                    files=body.get("files", []),
                )
                self.send_json(200, result)
            except ToolError as exc:
                self.send_json(exc.status, {"error": str(exc)})
            return

        if parsed.path == "/kezloapi/v1/worksheet/analyze":
            try:
                import base64
                import binascii
                import re
                from ocr.reader import MAX_IMAGE_BYTES, fetch_public_image
                from worksheet.processor import analyze_worksheet_bytes

                filename = str(body.get("filename", "worksheet image"))[:180]
                if body.get("image_url"):
                    image_bytes, final_url = fetch_public_image(str(body["image_url"]))
                    filename = final_url
                else:
                    encoded = str(body.get("image_data_url", body.get("image_base64", "")))
                    match = re.fullmatch(r"(?:data:image/[a-zA-Z0-9.+-]+;base64,)?([A-Za-z0-9+/=\s]+)", encoded)
                    if not match:
                        self.send_json(400, {"error": "Provide an image data URL or a public image_url."})
                        return
                    try:
                        image_bytes = base64.b64decode(match.group(1), validate=True)
                    except (binascii.Error, ValueError):
                        self.send_json(400, {"error": "The uploaded image data is not valid base64."})
                        return
                    if len(image_bytes) > MAX_IMAGE_BYTES:
                        self.send_json(413, {"error": "Image is larger than the 7 MB worksheet limit."})
                        return

                use_web_search = bool(body.get("use_web_search", False))
                result = analyze_worksheet_bytes(
                    image_bytes,
                    filename=filename,
                    knowledge_base=KEZLO_API.knowledge,
                    use_web_search=use_web_search,
                    search_fn=web_scavenge if use_web_search else None,
                    max_web_questions=3,
                )
                self.send_json(200, result)
            except ImportError as exc:
                self.send_json(503, {"error": "Local worksheet dependencies are missing. Run setup_local.py.", "detail": str(exc)})
            except ValueError as exc:
                self.send_json(400, {"error": str(exc)})
            except Exception as exc:
                self.send_json(500, {"error": f"Local worksheet analysis failed: {exc}"})
            return

        if parsed.path == "/kezloapi/v1/ocr":
            try:
                import base64
                import binascii
                import re
                from ocr.reader import MAX_IMAGE_BYTES, fetch_public_image, read_image_bytes
                filename = str(body.get("filename", "uploaded image"))[:180]
                if body.get("image_url"):
                    image_bytes, final_url = fetch_public_image(str(body["image_url"]))
                    filename = final_url
                else:
                    encoded = str(body.get("image_data_url", body.get("image_base64", "")))
                    match = re.fullmatch(r"(?:data:image/[a-zA-Z0-9.+-]+;base64,)?([A-Za-z0-9+/=\s]+)", encoded)
                    if not match:
                        self.send_json(400, {"error": "Provide an image data URL or a public image_url."})
                        return
                    try:
                        image_bytes = base64.b64decode(match.group(1), validate=True)
                    except (binascii.Error, ValueError):
                        self.send_json(400, {"error": "The uploaded image data is not valid base64."})
                        return
                    if len(image_bytes) > MAX_IMAGE_BYTES:
                        self.send_json(413, {"error": "Image is larger than the 7 MB OCR limit."})
                        return
                result = read_image_bytes(image_bytes, filename)
                self.send_json(200, result)
            except ImportError as exc:
                self.send_json(503, {"error": "Local OCR dependencies are missing. Run setup_local.py.", "detail": str(exc)})
            except ValueError as exc:
                self.send_json(400, {"error": str(exc)})
            except Exception as exc:
                self.send_json(500, {"error": f"Local OCR failed: {exc}"})
            return

        if parsed.path == "/kezloapi/v1/ocr/search":
            try:
                from ocr.reader import fetch_public_image, read_image_bytes
                query = str(body.get("query", "")).strip()[:300]
                if not query:
                    self.send_json(400, {"error": "Provide an image search query."})
                    return
                search_result = web_scavenge(query)
                found = []
                seen = set()
                for source in search_result.get("sources", []):
                    for image_url in source.get("image_urls", []):
                        if image_url in seen:
                            continue
                        seen.add(image_url)
                        found.append({"url": image_url, "title": source.get("title", "Web image"), "page_url": source.get("url", ""), "domain": source.get("domain", "")})
                        if len(found) >= 4:
                            break
                    if len(found) >= 4:
                        break
                results = []
                for item in found:
                    try:
                        image_bytes, final_url = fetch_public_image(item["url"])
                        ocr_result = read_image_bytes(image_bytes, final_url)
                        results.append({**item, "url": final_url, **ocr_result})
                    except Exception as exc:
                        results.append({**item, "ok": False, "text": "", "error": str(exc)[:300]})
                self.send_json(200, {"query": query, "search_title": search_result.get("title", "Image search"), "results": results, "sources": search_result.get("sources", [])})
            except ImportError as exc:
                self.send_json(503, {"error": "Local OCR dependencies are missing. Run setup_local.py.", "detail": str(exc)})
            except Exception as exc:
                self.send_json(500, {"error": f"Online image OCR failed: {exc}"})
            return

        if parsed.path in {
            "/api/v1/completions",
            "/kezloapi/v1/completions",
            "/kezloapi/v1/chat",
            "/kezloapi/v1/code",
        }:
            self._stream_local_completion(
                body,
                force_code=(parsed.path == "/kezloapi/v1/code"),
            )
            return

        self.send_json(404, {"error": "Not found"})


def main():
    parser = argparse.ArgumentParser(description="Start Kezlo local assistant server")
    parser.add_argument(
        "--host", default=os.environ.get("HOST", "127.0.0.1"),
        help="Bind address (default: HOST environment variable or 127.0.0.1)"
    )
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("PORT", "8000")),
        help="Port number (default: PORT environment variable or 8000)"
    )
    args = parser.parse_args()
    os.environ["KEZLO_PUBLIC_BIND"] = "1" if args.host not in {"127.0.0.1", "localhost", "::1"} else "0"

    server = ThreadingHTTPServer((args.host, args.port), KezloHTTPHandler)
    if not os.environ.get("VERCEL"):
        from background_training import start_automatic_training_worker, start_sync_worker
        start_sync_worker()
        start_automatic_training_worker()
    print(f"[Server] Kezlo running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[Server] Kezlo shutting down.")
        server.server_close()

if __name__ == "__main__":
    main()