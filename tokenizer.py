                      
from pathlib import Path
import argparse
import json
import sys

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
PRETRAIN_PATH = DATA_DIR / "pretrain.txt"
DATASET_PATH = DATA_DIR / "dataset.jsonl"
TOKENIZER_PATH = DATA_DIR / "tokenizer.json"

SPECIAL_TOKENS = [
    "<unk>",
    "<|endoftext|>",
    "<|system|>",
    "<|user|>",
    "<|kezlo|>",
    "<END>",
]

def iter_training_texts():
    """Yields text lines from `data/pretrain.txt` and `data/dataset.jsonl`."""
    yielded = 0

    if PRETRAIN_PATH.exists():
        raw = PRETRAIN_PATH.read_text(encoding="utf-8", errors="ignore")
        for doc in raw.split("<|endoftext|>"):
            cleaned = doc.strip()
            if cleaned:
                yielded += 1
                yield cleaned

    if DATASET_PATH.exists():
        with DATASET_PATH.open("r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                    msgs = row.get("messages") or []
                    for m in msgs:
                        content = (m.get("content") or "").strip()
                        if content:
                            yielded += 1
                            yield content
                except json.JSONDecodeError:
                    yielded += 1
                    yield line

    if yielded == 0:
        raise FileNotFoundError(
            "No training text found in 'data/pretrain.txt' or 'data/dataset.jsonl'. "
            "Run `python generate.py` first."
        )

def decode_bpe_preview(raw_tokens):
    joined = "".join(raw_tokens)
    return (
        joined.replace("\u0120", " ")
        .replace("\u010a", "\n")
        .replace("\u010d", "\r")
        .replace("\u0109", "\t")
    )

def main():
    parser = argparse.ArgumentParser(description="Train Kezlo Byte-Level BPE Tokenizer")
    parser.add_argument(
        "--vocab-size",
        type=int,
        default=8192,
        help="Target vocabulary size (default: 8192)",
    )
    parser.add_argument(
        "--min-frequency",
        type=int,
        default=2,
        help="Minimum pair frequency for BPE merges (default: 2)",
    )
    args = parser.parse_args()

    try:
        from tokenizers import Tokenizer, decoders, models, pre_tokenizers, trainers
    except ImportError:
        print(
            "[Tokenizer] Error: 'tokenizers' library is not installed.\n"
            "Install it with: pip install tokenizers",
            file=sys.stderr,
        )
        sys.exit(1)

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    tokenizer = Tokenizer(models.BPE(unk_token="<unk>"))
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tokenizer.decoder = decoders.ByteLevel()

    trainer = trainers.BpeTrainer(
        vocab_size=args.vocab_size,
        min_frequency=args.min_frequency,
        special_tokens=SPECIAL_TOKENS,
        initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
    )

    print(
        f"[Tokenizer] Training Byte-Level BPE tokenizer (target vocab_size={args.vocab_size})..."
    )
    tokenizer.train_from_iterator(iter_training_texts(), trainer=trainer)

    tokenizer.save(str(TOKENIZER_PATH))
    actual_vocab = tokenizer.get_vocab_size()
    print(
        f"[Tokenizer] Saved tokenizer with {actual_vocab} tokens to '{TOKENIZER_PATH}'."
    )

    sample = "User: Explain gravity in simple terms.\nKezlo: Gravity pulls objects with mass together.<END>"
    encoded = tokenizer.encode(sample)
    decoded = tokenizer.decode(encoded.ids, skip_special_tokens=False)
    print(f"[Tokenizer] Sanity check: {len(sample)} chars -> {len(encoded.ids)} tokens")
    print(f"[Tokenizer] Decoded preview: {decoded!r}")

if __name__ == "__main__":
    main()