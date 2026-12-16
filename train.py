                      
from pathlib import Path
import argparse
import json
import math
import random
import time
import torch
import torch.nn as nn
from torch.nn import functional as F

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
PRETRAIN_PATH = DATA_DIR / "pretrain.txt"
DATASET_PATH = DATA_DIR / "dataset.jsonl"
TOKENIZER_PATH = DATA_DIR / "tokenizer.json"
CHECKPOINT_PATH = DATA_DIR / "checkpoint.pth"
BRAIN_PATH = DATA_DIR / "brain.json"

class KezloTokenizer:
    def __init__(self, tokenizer_path: Path, fallback_texts=None):
        self.is_bpe = False
        self.hf_tok = None
        self.stoi = {}
        self.itos = {}

        if tokenizer_path.exists():
            try:
                from tokenizers import Tokenizer

                self.hf_tok = Tokenizer.from_file(str(tokenizer_path))
                vocab = self.hf_tok.get_vocab()
                self.stoi = dict(vocab)
                self.itos = {int(idx): tok for tok, idx in vocab.items()}
                self.is_bpe = True
                print(
                    f"[Train] Loaded BPE tokenizer ({len(self.stoi)} tokens) from '{tokenizer_path}'.",
                    flush=True,
                )
                return
            except ImportError:
                print(
                    "[Train] Warning: 'tokenizers' package missing; falling back to char vocab.",
                    flush=True,
                )

        corpus = "\n".join(fallback_texts or ["User: Hello\nKezlo: Hi!\n<END>\n"])
        chars = sorted(list(set(corpus)))
        self.stoi = {ch: i for i, ch in enumerate(chars)}
        self.itos = {i: ch for i, ch in enumerate(chars)}
        print(
            f"[Train] Using fallback character tokenizer ({len(self.stoi)} chars).",
            flush=True,
        )

    @property
    def vocab_size(self) -> int:
        return len(self.stoi)

    def encode(self, text: str):
        if self.is_bpe and self.hf_tok is not None:
            return self.hf_tok.encode(text).ids
        return [self.stoi[c] for c in text if c in self.stoi]

    def decode(self, ids):
        if self.is_bpe and self.hf_tok is not None:
            return self.hf_tok.decode(ids, skip_special_tokens=False)
        return "".join(self.itos.get(int(i), "") for i in ids)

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
    cos = cos[:T].unsqueeze(0).unsqueeze(0)
    sin = sin[:T].unsqueeze(0).unsqueeze(0)
    x_even = x[..., 0::2]
    x_odd = x[..., 1::2]
    out_even = x_even * cos - x_odd * sin
    out_odd = x_even * sin + x_odd * cos
    return torch.stack((out_even, out_odd), dim=-1).flatten(-2)

class CausalSelfAttention(nn.Module):
    def __init__(self, n_embd: int, n_head: int, dropout: float = 0.1):
        super().__init__()
        assert n_embd % n_head == 0
        self.n_head = n_head
        self.head_dim = n_embd // n_head
        self.q_proj = nn.Linear(n_embd, n_embd, bias=False)
        self.k_proj = nn.Linear(n_embd, n_embd, bias=False)
        self.v_proj = nn.Linear(n_embd, n_embd, bias=False)
        self.o_proj = nn.Linear(n_embd, n_embd, bias=False)
        self.attn_drop = nn.Dropout(dropout)
        self.resid_drop = nn.Dropout(dropout)

    def forward(self, x, cos, sin, attention_mask=None):
        B, T, C = x.shape
        q = self.q_proj(x).view(B, T, self.n_head, self.head_dim).transpose(1, 2)
        k = self.k_proj(x).view(B, T, self.n_head, self.head_dim).transpose(1, 2)
        v = self.v_proj(x).view(B, T, self.n_head, self.head_dim).transpose(1, 2)

        q = apply_rope(q, cos, sin)
        k = apply_rope(k, cos, sin)

        att = (q @ k.transpose(-2, -1)) * (1.0 / math.sqrt(self.head_dim))
        causal_mask = torch.tril(torch.ones(T, T, device=x.device, dtype=torch.bool))
        if attention_mask is not None:
            if attention_mask.shape != (B, T):
                raise ValueError(f"attention_mask must have shape {(B, T)}, got {tuple(attention_mask.shape)}")
            key_mask = attention_mask.to(device=x.device, dtype=torch.bool)[:, None, None, :]
            attn_mask = causal_mask[None, None, :, :] & key_mask
        else:
            attn_mask = causal_mask[None, None, :, :]
        att = att.masked_fill(~attn_mask, float("-inf"))
        att = F.softmax(att, dim=-1)
        att = self.attn_drop(att)

        y = att @ v
        y = y.transpose(1, 2).contiguous().view(B, T, C)
        return self.resid_drop(self.o_proj(y))

class SwiGLUFeedForward(nn.Module):
    def __init__(self, n_embd: int, hidden_dim: int, dropout: float = 0.1):
        super().__init__()
        self.w_gate = nn.Linear(n_embd, hidden_dim, bias=False)
        self.w_up = nn.Linear(n_embd, hidden_dim, bias=False)
        self.w_down = nn.Linear(hidden_dim, n_embd, bias=False)
        self.drop = nn.Dropout(dropout)

    def forward(self, x):
        return self.drop(self.w_down(F.silu(self.w_gate(x)) * self.w_up(x)))

class TransformerBlock(nn.Module):
    def __init__(self, n_embd: int, n_head: int, hidden_dim: int, dropout: float = 0.1):
        super().__init__()
        self.norm1 = RMSNorm(n_embd)
        self.attn = CausalSelfAttention(n_embd, n_head, dropout)
        self.norm2 = RMSNorm(n_embd)
        self.ffn = SwiGLUFeedForward(n_embd, hidden_dim, dropout)

    def forward(self, x, cos, sin, attention_mask=None):
        x = x + self.attn(self.norm1(x), cos, sin, attention_mask=attention_mask)
        x = x + self.ffn(self.norm2(x))
        return x

class KezloV2(nn.Module):
    def __init__(
        self,
        vocab_size: int,
        n_embd: int,
        n_head: int,
        n_layer: int,
        block_size: int,
        dropout: float = 0.1,
    ):
        super().__init__()
        self.vocab_size = vocab_size
        self.n_embd = n_embd
        self.n_head = n_head
        self.n_layer = n_layer
        self.block_size = block_size
        self.hidden_dim = int((8 * n_embd) / 3)
        self.hidden_dim = ((self.hidden_dim + 31) // 32) * 32

        self.tok_emb = nn.Embedding(vocab_size, n_embd)
        self.drop = nn.Dropout(dropout)
        self.blocks = nn.ModuleList(
            [
                TransformerBlock(n_embd, n_head, self.hidden_dim, dropout)
                for _ in range(n_layer)
            ]
        )
        self.norm_f = RMSNorm(n_embd)
        self.lm_head = nn.Linear(n_embd, vocab_size, bias=False)
        self.lm_head.weight = self.tok_emb.weight

        cos, sin = precompute_rope_freqs(n_embd // n_head, block_size)
        self.register_buffer("rope_cos", cos, persistent=False)
        self.register_buffer("rope_sin", sin, persistent=False)

        self.apply(self._init_weights)

    def _init_weights(self, module):
        if isinstance(module, nn.Linear):
            nn.init.normal_(module.weight, mean=0.0, std=0.02)
        elif isinstance(module, nn.Embedding):
            nn.init.normal_(module.weight, mean=0.0, std=0.02)

    def forward_hidden(self, idx, attention_mask=None):
        """Return final normalized token states before the LM head.

        `attention_mask` uses 1/True for real tokens and 0/False for padding.
        It masks padded keys while preserving the original causal attention.
        """
        B, T = idx.shape
        if T > self.block_size:
            raise ValueError(f"Sequence length {T} exceeds block_size {self.block_size}.")
        if attention_mask is not None and attention_mask.shape != (B, T):
            raise ValueError(f"attention_mask must have shape {(B, T)}.")
        x = self.drop(self.tok_emb(idx))
        for block in self.blocks:
            x = block(x, self.rope_cos, self.rope_sin, attention_mask=attention_mask)
        return self.norm_f(x)

    def forward(self, idx, targets=None, attention_mask=None):
        hidden = self.forward_hidden(idx, attention_mask=attention_mask)
        logits = self.lm_head(hidden)

        loss = None
        if targets is not None:
            loss = F.cross_entropy(
                logits.reshape(-1, logits.size(-1)), targets.reshape(-1), ignore_index=-100
            )
        return logits, loss

def load_pretrain_ids(tokenizer: KezloTokenizer, block_size: int):
    if not PRETRAIN_PATH.exists():
        return torch.empty(0, dtype=torch.long)
    raw = PRETRAIN_PATH.read_text(encoding="utf-8", errors="ignore")
    ids = tokenizer.encode(raw)
    if len(ids) < block_size + 2:
        repeats = max(2, ((block_size + 16) // max(1, len(ids))) + 1)
        ids = ids * repeats
    return torch.tensor(ids, dtype=torch.long)

def build_sft_sequences(tokenizer: KezloTokenizer, block_size: int, dataset_path: Path = DATASET_PATH):
    dataset_path = Path(dataset_path)
    if not dataset_path.exists():
        return []

    sequences = []
    with dataset_path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue

            messages = row.get("messages") or []
            input_ids = []
            label_ids = []

            for msg in messages:
                role = msg.get("role", "")
                content = (msg.get("content") or "").strip()
                if not content:
                    continue

                if role == "system":
                    prefix_ids = tokenizer.encode(f"System: {content}\n")
                    input_ids.extend(prefix_ids)
                    label_ids.extend([-100] * len(prefix_ids))
                elif role == "user":
                    user_ids = tokenizer.encode(f"User: {content}\n")
                    input_ids.extend(user_ids)
                    label_ids.extend([-100] * len(user_ids))
                elif role == "assistant":
                    prompt_tag = tokenizer.encode("Kezlo: ")
                    reply_ids = tokenizer.encode(f"{content}\n<END>\n")
                    input_ids.extend(prompt_tag + reply_ids)
                    label_ids.extend(([-100] * len(prompt_tag)) + reply_ids)

            if len(input_ids) < 4:
                continue

            for start in range(0, len(input_ids) - 1, block_size):
                chunk_x = input_ids[start : start + block_size]
                chunk_y = label_ids[start + 1 : start + block_size + 1]
                if len(chunk_x) < 2:
                    continue

                if len(chunk_x) < block_size:
                    chunk_x = chunk_x + ([0] * (block_size - len(chunk_x)))
                if len(chunk_y) < block_size:
                    chunk_y = chunk_y + ([-100] * (block_size - len(chunk_y)))

                if any(lbl != -100 for lbl in chunk_y):
                    sequences.append(
                        (
                            torch.tensor(chunk_x, dtype=torch.long),
                            torch.tensor(chunk_y, dtype=torch.long),
                        )
                    )
    return sequences


def evaluate_sft(model: KezloV2, sequences, device, batch_size: int) -> float | None:
    if not sequences:
        return None
    model.eval()
    total_loss = 0.0
    total_tokens = 0
    with torch.no_grad():
        for start in range(0, len(sequences), max(1, batch_size)):
            batch = sequences[start:start + max(1, batch_size)]
            inputs = torch.stack([item[0] for item in batch]).to(device)
            targets = torch.stack([item[1] for item in batch]).to(device)
            _, loss = model(inputs, targets)
            token_count = int((targets != -100).sum().item())
            if token_count:
                total_loss += float(loss.item()) * token_count
                total_tokens += token_count
    return total_loss / total_tokens if total_tokens else None


def save_training_checkpoint(model, tokenizer, args, device, stage, completed_steps, validation_loss=None):
    payload = {
        "format_version": 2,
        "architecture": "kezlo-v2-rope-swiglu",
        "model_state": model.state_dict(),
        "vocab_size": tokenizer.vocab_size,
        "n_embd": model.n_embd,
        "n_head": model.n_head,
        "n_layer": model.n_layer,
        "block_size": model.block_size,
        "hidden_dim": model.hidden_dim,
        "dropout": float(args.dropout),
        "training": {
            "stage": stage,
            "completed_steps": completed_steps,
            "seed": int(args.seed),
            "device": str(device),
            "pretrain_steps_requested": int(args.pretrain_steps),
            "sft_steps_requested": int(args.sft_steps),
            "validation_loss": validation_loss,
            "train_file": "data/dataset.jsonl",
            "validation_file": str(Path(args.validation_path).name),
        },
    }
    temporary_checkpoint = CHECKPOINT_PATH.with_suffix(CHECKPOINT_PATH.suffix + ".tmp")
    torch.save(payload, temporary_checkpoint)
    temporary_checkpoint.replace(CHECKPOINT_PATH)

    model_card_path = DATA_DIR / "model_card.json"
    model_card = {}
    try:
        if model_card_path.exists():
            current_card = json.loads(model_card_path.read_text(encoding="utf-8"))
            if isinstance(current_card, dict):
                model_card = current_card
    except (OSError, json.JSONDecodeError):
        pass
    model_card.update({
        "name": "Kezlo Local Transformer",
        "architecture": "kezlo-v2-rope-swiglu",
        "parameters": sum(int(parameter.numel()) for parameter in model.parameters()),
        "vocabulary": {"type": "byte-level-bpe" if tokenizer.is_bpe else "character", "size": tokenizer.vocab_size},
        "n_embd": model.n_embd,
        "n_head": model.n_head,
        "n_layer": model.n_layer,
        "block_size": model.block_size,
        "training": {
            "initialized_from_random_weights": bool(args.fresh or not args.resumed_checkpoint),
            "stage": stage,
            "completed_steps": completed_steps,
            "seed": int(args.seed),
            "device": str(device),
            "validation_loss": validation_loss,
            "training_data": "Local reference documents and curated conversation examples; see data/dataset_manifest.json.",
            "external_ai_apis": False,
            "hosted_datasets": False,
        },
        "limitations": [
            "This is an experimental small transformer, not a large general-purpose language model.",
            "A small locally authored corpus does not provide comprehensive world knowledge.",
            "Retrieval and live web tools provide separate evidence and must not be described as learned model knowledge.",
        ],
    })
    temporary_card = model_card_path.with_suffix(".json.tmp")
    temporary_card.write_text(json.dumps(model_card, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary_card.replace(model_card_path)


def export_brain_json(
    model: KezloV2, tokenizer: KezloTokenizer, stage_name: str, step: int
):
    model.eval()
    state = model.state_dict()

    def to_list(tensor):
        return tensor.detach().cpu().float().tolist()

    blocks_data = []
    for i in range(model.n_layer):
        prefix = f"blocks.{i}."
        blocks_data.append(
            {
                "norm1": to_list(state[prefix + "norm1.weight"]),
                "q_proj": to_list(state[prefix + "attn.q_proj.weight"]),
                "k_proj": to_list(state[prefix + "attn.k_proj.weight"]),
                "v_proj": to_list(state[prefix + "attn.v_proj.weight"]),
                "o_proj": to_list(state[prefix + "attn.o_proj.weight"]),
                "norm2": to_list(state[prefix + "norm2.weight"]),
                "w_gate": to_list(state[prefix + "ffn.w_gate.weight"]),
                "w_up": to_list(state[prefix + "ffn.w_up.weight"]),
                "w_down": to_list(state[prefix + "ffn.w_down.weight"]),
            }
        )

    payload = {
        "architecture": "kezlo-v2-rope-swiglu",
        "is_bpe": tokenizer.is_bpe,
        "stage": stage_name,
        "step": step,
        "config": {
            "vocab_size": model.vocab_size,
            "n_embd": model.n_embd,
            "n_head": model.n_head,
            "n_layer": model.n_layer,
            "block_size": model.block_size,
            "hidden_dim": model.hidden_dim,
        },
        "stoi": tokenizer.stoi,
        "itos": {str(k): v for k, v in tokenizer.itos.items()},
        "weights": {
            "tok_emb": to_list(state["tok_emb.weight"]),
            "norm_f": to_list(state["norm_f.weight"]),
            "blocks": blocks_data,
        },
    }

    tmp_path = BRAIN_PATH.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, separators=(",", ":"))
    tmp_path.replace(BRAIN_PATH)
    model.train()

def main():
    has_gpu = torch.cuda.is_available() or (
        hasattr(torch.backends, "mps") and torch.backends.mps.is_available()
    )

    parser = argparse.ArgumentParser(description="Train Kezlo v2 Transformer")
    parser.add_argument("--stage", choices=["auto", "pretrain", "sft"], default="auto")
    parser.add_argument("--num-threads", type=int, default=2, help="CPU thread count")
    parser.add_argument(
        "--n-embd",
        type=int,
        default=192 if has_gpu else 128,
        help="Embedding dimension",
    )
    parser.add_argument(
        "--n-head", type=int, default=6 if has_gpu else 4, help="Attention heads"
    )
    parser.add_argument(
        "--n-layer", type=int, default=6 if has_gpu else 4, help="Transformer blocks"
    )
    parser.add_argument(
        "--block-size",
        type=int,
        default=256 if has_gpu else 128,
        help="Context window in tokens",
    )
    parser.add_argument(
        "--batch-size", type=int, default=16 if has_gpu else 8, help="Batch size"
    )
    parser.add_argument(
        "--pretrain-steps",
        type=int,
        default=400 if has_gpu else 150,
        help="Pre-training iterations",
    )
    parser.add_argument(
        "--sft-steps", type=int, default=500 if has_gpu else 200, help="SFT iterations"
    )
    parser.add_argument("--lr", type=float, default=4e-4, help="Peak learning rate")
    parser.add_argument(
        "--log-every",
        type=int,
        default=1,
        help="Log progress every N steps (default: 1)",
    )
    parser.add_argument(
        "--export-every", type=int, default=50, help="Export brain.json every N steps"
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Ignore existing checkpoint and train from scratch",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducible training")
    parser.add_argument("--validation-path", default=str(DATA_DIR / "validation.jsonl"))
    parser.add_argument("--dropout", type=float, default=0.1)
    args = parser.parse_args()
    if args.num_threads < 1 or args.n_embd < 8 or args.n_head < 1 or args.n_layer < 1 or args.block_size < 8 or args.batch_size < 1:
        parser.error("threads, dimensions, layers, block size, and batch size must be positive")
    if args.n_embd % args.n_head:
        parser.error("n-embd must be divisible by n-head")
    if args.pretrain_steps < 0 or args.sft_steps < 0 or args.lr <= 0 or args.log_every < 1 or args.export_every < 1:
        parser.error("training steps must be non-negative and learning rate/log/export intervals must be positive")
    if not 0 <= args.dropout < 1:
        parser.error("dropout must be in the range [0, 1)")
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    args.resumed_checkpoint = False
    torch.set_num_threads(max(1, args.num_threads))

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    device = (
        "cuda"
        if torch.cuda.is_available()
        else (
            "mps"
            if hasattr(torch.backends, "mps") and torch.backends.mps.is_available()
            else "cpu"
        )
    )
    mode_label = "GPU" if has_gpu else "CPU-fast"
    print(f"[Train] Running on device: {device} ({mode_label} profile)", flush=True)

    fallback_corpus = []
    if PRETRAIN_PATH.exists():
        fallback_corpus.append(
            PRETRAIN_PATH.read_text(encoding="utf-8", errors="ignore")
        )
    tokenizer = KezloTokenizer(TOKENIZER_PATH, fallback_texts=fallback_corpus)

    model = KezloV2(
        vocab_size=tokenizer.vocab_size,
        n_embd=args.n_embd,
        n_head=args.n_head,
        n_layer=args.n_layer,
        block_size=args.block_size,
        dropout=args.dropout,
    ).to(device)

    param_count = sum(p.numel() for p in model.parameters())
    print(
        f"[Train] KezloV2 initialized: {param_count:,} parameters | "
        f"embd={args.n_embd}, layers={args.n_layer}, block_size={args.block_size}, batch={args.batch_size}",
        flush=True,
    )

    if CHECKPOINT_PATH.exists() and not args.fresh:
        try:
            try:
                ckpt = torch.load(CHECKPOINT_PATH, map_location=device, weights_only=False)
            except TypeError:
                ckpt = torch.load(CHECKPOINT_PATH, map_location=device)
            expected = {
                "vocab_size": tokenizer.vocab_size,
                "n_embd": args.n_embd,
                "n_head": args.n_head,
                "n_layer": args.n_layer,
                "block_size": args.block_size,
            }
            if all(int(ckpt.get(key, value)) == int(value) for key, value in expected.items()):
                model.load_state_dict(ckpt["model_state"], strict=True)
                args.resumed_checkpoint = True
                print(f"[Train] Resumed weights from '{CHECKPOINT_PATH}'.", flush=True)
            else:
                print("[Train] Existing checkpoint dimensions differ; starting from initialized weights.", flush=True)
        except Exception as exc:
            print(f"[Train] Starting fresh weights ({exc}).", flush=True)

    if args.stage in {"auto", "pretrain"}:
        pt_ids = load_pretrain_ids(tokenizer, args.block_size)
        if len(pt_ids) > args.block_size + 1:
            print(
                f"\n--- Stage 1: Pre-training ({args.pretrain_steps} steps on {len(pt_ids):,} tokens) ---",
                flush=True,
            )
            optimizer = torch.optim.AdamW(
                model.parameters(), lr=args.lr, weight_decay=0.05
            )
            model.train()
            t0 = time.time()

            for step in range(1, args.pretrain_steps + 1):
                step_t0 = time.time()
                ix = torch.randint(
                    len(pt_ids) - args.block_size - 1, (args.batch_size,)
                )
                x = torch.stack([pt_ids[i : i + args.block_size] for i in ix]).to(
                    device
                )
                y = torch.stack(
                    [pt_ids[i + 1 : i + args.block_size + 1] for i in ix]
                ).to(device)

                _, loss = model(x, y)
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()

                if (
                    step % args.log_every == 0
                    or step == 1
                    or step == args.pretrain_steps
                ):
                    dt = time.time() - t0
                    step_dt = time.time() - step_t0
                    print(
                        f"[Pretrain] Step {step:4d}/{args.pretrain_steps} | "
                        f"Loss: {loss.item():.4f} | Step: {step_dt:.2f}s | Total: {dt:.1f}s",
                        flush=True,
                    )
                if step % args.export_every == 0 or step == args.pretrain_steps:
                    export_brain_json(model, tokenizer, "pretrain", step)

            save_training_checkpoint(model, tokenizer, args, device, "pretrain", args.pretrain_steps)
        else:
            print(
                "[Train] Skipping pre-training (not enough tokens in data/pretrain.txt).",
                flush=True,
            )

    if args.stage in {"auto", "sft"}:
        sft_pairs = build_sft_sequences(tokenizer, args.block_size)
        if sft_pairs:
            print(
                f"\n--- Stage 2: Supervised Fine-Tuning ({args.sft_steps} steps on {len(sft_pairs)} chat chunks) ---",
                flush=True,
            )
            sft_lr = args.lr * 0.5
            optimizer = torch.optim.AdamW(
                model.parameters(), lr=sft_lr, weight_decay=0.02
            )
            model.train()
            t0 = time.time()

            for step in range(1, args.sft_steps + 1):
                step_t0 = time.time()
                batch = [random.choice(sft_pairs) for _ in range(args.batch_size)]
                x = torch.stack([b[0] for b in batch]).to(device)
                y = torch.stack([b[1] for b in batch]).to(device)

                _, loss = model(x, y)
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()

                if step % args.log_every == 0 or step == 1 or step == args.sft_steps:
                    dt = time.time() - t0
                    step_dt = time.time() - step_t0
                    print(
                        f"[SFT]      Step {step:4d}/{args.sft_steps} | "
                        f"Loss: {loss.item():.4f} | Step: {step_dt:.2f}s | Total: {dt:.1f}s",
                        flush=True,
                    )
                if step % args.export_every == 0 or step == args.sft_steps:
                    export_brain_json(model, tokenizer, "sft", step)

            validation_sequences = build_sft_sequences(
                tokenizer, args.block_size, Path(args.validation_path)
            )
            validation_loss = evaluate_sft(model, validation_sequences, device, args.batch_size)
            if validation_loss is None:
                print("[Validation] No held-out SFT examples were available; metrics are unavailable.", flush=True)
            else:
                print(f"[Validation] Held-out SFT token loss: {validation_loss:.4f}", flush=True)
            save_training_checkpoint(model, tokenizer, args, device, "sft", args.sft_steps, validation_loss)
            print(
                f"\n[Train] Complete! Exported weights to '{BRAIN_PATH}' and '{CHECKPOINT_PATH}'.", flush=True
            )
        else:
            print(
                "[Train] Skipping SFT (no valid conversations in data/dataset.jsonl).",
                flush=True,
            )

if __name__ == "__main__":
    main()