                      
from pathlib import Path
import argparse
import hashlib
import json
import random

from knowledge_base import SUPPORTED_SUFFIXES

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CUSTOM_DIR = BASE_DIR / "custom_texts"
PRETRAIN_PATH = DATA_DIR / "pretrain.txt"
DATASET_PATH = DATA_DIR / "dataset.jsonl"
VALIDATION_PATH = DATA_DIR / "validation.jsonl"
TEST_PATH = DATA_DIR / "test.jsonl"
DATASET_MANIFEST_PATH = DATA_DIR / "dataset_manifest.json"

SYSTEM_PROMPT = (
    "You are Kezlo, a clear, accurate, and helpful AI assistant. "
    "Answer directly using facts and concise formatting."
)

PRETRAIN_PASSAGES = [
    "Gravity is the fundamental force of attraction between all objects with mass or energy. On Earth, gravity gives weight to physical objects and keeps the Moon in orbit around the planet.",
    "Photosynthesis is the biochemical process by which green plants, algae, and certain bacteria convert light energy into chemical energy, transforming carbon dioxide and water into glucose and oxygen.",
    "DNA, or deoxyribonucleic acid, is a double-helix molecule that carries the genetic instructions used in the growth, development, functioning, and reproduction of all known living organisms.",
    "The speed of light in a vacuum is exactly 299,792,458 meters per second. According to special relativity, nothing with mass can travel at or faster than the speed of light.",
    "Water is a polar inorganic molecule with the chemical formula H2O. Its hydrogen bonds give water a high specific heat capacity, strong surface tension, and the ability to dissolve many ionic and polar substances.",
    "Plate tectonics is the scientific theory explaining how Earth's lithosphere is divided into large rigid plates that move slowly over the asthenosphere, driving earthquakes, volcanic activity, and mountain formation.",
    "The human brain contains roughly 86 billion neurons connected by trillions of synapses. Neural signals travel via electrical action potentials and chemical neurotransmitters.",
    "Atoms consist of a dense central nucleus containing positively charged protons and neutral neutrons, surrounded by a cloud of negatively charged electrons.",
    "Electricity is the flow of electric charge, typically carried by moving electrons in a conductor. Voltage measures electric potential difference, current measures charge flow rate, and resistance opposes that flow.",
    "Algorithms are step-by-step procedures for solving computational problems. Big-O notation describes how an algorithm's runtime or memory usage scales as the input size grows.",
    "A neural network learns patterns from data by adjusting numerical weights through gradient descent and backpropagation to minimize a loss function.",
    "Transformers are deep learning architectures built on self-attention mechanisms, allowing models to weigh relationships between all tokens in a sequence simultaneously.",
    "The Renaissance was a cultural, artistic, and scientific rebirth in Europe from the 14th to the 17th century that bridged the Middle Ages and modern history.",
    "The Industrial Revolution began in Great Britain in the late 18th century, introducing mechanized manufacturing, steam power, and major economic and social transformations.",
    "World War II lasted from 1939 to 1945 and involved most of the world's nations, ending with the defeat of the Axis powers and the establishment of the United Nations.",
    "The solar system consists of the Sun and the objects bound to it by gravity, including eight planets: Mercury, Venus, Earth, Mars, Jupiter, Saturn, Uranus, and Neptune.",
    "Cellular respiration breaks down glucose in the presence of oxygen to produce adenosine triphosphate (ATP), the primary energy currency of living cells.",
    "Python is a high-level, interpreted programming language known for its readable syntax and extensive ecosystem for web development, automation, and machine learning.",
    "HTTP and HTTPS are application-layer protocols used to transfer hypertext documents across the World Wide Web, with HTTPS encrypting traffic using TLS.",
    "The periodic table organizes chemical elements by increasing atomic number, grouping elements with similar electron configurations and chemical properties into columns.",
]

CURATED_QA = [
    ("Who are you?", "I am Kezlo, an AI assistant built to help answer questions, explain concepts, solve math problems, and assist with writing or coding."),
    ("What can you help me with?", "I can explain science and history topics, help write and debug code, solve arithmetic and algebra problems, summarize text, and search the web for up-to-date facts."),
    ("Explain photosynthesis simply.", "Photosynthesis is how plants make their own food. Using sunlight, water from their roots, and carbon dioxide from the air, plants produce sugar (glucose) for energy and release oxygen."),
    ("What is the difference between RAM and storage?", "RAM is fast, temporary memory that holds active programs and data while your computer is running, clearing when powered off. Storage (like an SSD) keeps your files and operating system saved permanently."),
    ("How does gravity work?", "Gravity is an invisible force that pulls objects with mass toward one another. The more massive an object is, the stronger its gravitational pull—which is why Earth keeps us on the ground and orbits the Sun."),
    ("What is a neural network?", "A neural network is a machine learning model inspired by the human brain. It passes data through layers of interconnected nodes (weights) and adjusts those weights during training to recognize patterns and make predictions."),
    ("Explain Big-O notation in simple terms.", "Big-O notation measures how fast an algorithm slows down as the amount of data grows. For example, O(1) takes constant time, O(n) grows linearly with input size, and O(n^2) grows quadratically."),
    ("Write a short haiku about morning.", "Morning dew glistens,\nGolden sunlight wakes the trees,\nA fresh day begins."),
    ("Write a Python function to reverse a string.", "Here is a clean Python function to reverse a string:\n\n```python\ndef reverse_string(text: str) -> str:\n    return text[::-1]\n```"),
    ('Write a Python function that checks whether a number is even.', '```python\ndef is_even(number: int) -> bool:\n    return number % 2 == 0\n```\nThe modulo operator returns the remainder after division by 2. An even integer has remainder 0.'),
    ('Write a Python program that reads a JSON file safely.', "```python\nimport json\nfrom pathlib import Path\n\ndef load_json(path: str | Path):\n    file_path = Path(path)\n    try:\n        with file_path.open('r', encoding='utf-8') as file:\n            return json.load(file)\n    except FileNotFoundError:\n        raise FileNotFoundError(f'JSON file not found: {file_path}')\n    except json.JSONDecodeError as exc:\n        raise ValueError(f'Invalid JSON in {file_path}: {exc}') from exc\n```"),
    ('Create a JavaScript function that removes duplicate values from an array.', '```javascript\nfunction uniqueValues(items) {\n  return [...new Set(items)];\n}\n\nconsole.log(uniqueValues([1, 2, 2, 3])); // [1, 2, 3]\n```'),
    ('Show a basic HTML page with a heading and button.', "```html\n<!doctype html>\n<html lang='en'>\n<head>\n  <meta charset='utf-8'>\n  <meta name='viewport' content='width=device-width, initial-scale=1'>\n  <title>Example page</title>\n</head>\n<body>\n  <h1>Hello!</h1>\n  <button type='button' id='helloButton'>Click me</button>\n  <script>\n    document.getElementById('helloButton').addEventListener('click', () => {\n      alert('Hello!');\n    });\n  </script>\n</body>\n</html>\n```"),
    ('Write a SQL query that selects the five newest users.', '```sql\nSELECT id, username, created_at\nFROM users\nORDER BY created_at DESC\nLIMIT 5;\n```'),
    ('Write a Python unit test for a function that adds two numbers.', "```python\nimport unittest\n\ndef add(a, b):\n    return a + b\n\nclass TestAdd(unittest.TestCase):\n    def test_adds_integers(self):\n        self.assertEqual(add(2, 3), 5)\n\nif __name__ == '__main__':\n    unittest.main()\n```"),
    ('Explain how to handle errors in a Python function.', "Use `try` and `except` around the operation that may fail, catch the specific exception you expect, and either recover or raise a clearer error. Avoid hiding every error with a bare `except`. For example:\n\n```python\ndef read_number(value: str) -> int:\n    try:\n        return int(value)\n    except ValueError as exc:\n        raise ValueError('value must contain a whole number') from exc\n```"),
    ("What is the difference between HTTP and HTTPS?", "HTTP transfers web data in plain text, whereas HTTPS encrypts the connection using TLS/SSL so third parties cannot read or tamper with the data in transit."),
    ("Why is the sky blue?", "Sunlight contains all colors of the visible spectrum. When it hits Earth's atmosphere, gas molecules scatter shorter blue wavelengths much more strongly than longer red wavelengths, making the sky appear blue."),
    ("What is DNA?", "DNA (deoxyribonucleic acid) is the molecule inside living cells that stores genetic instructions for building, running, and reproducing an organism."),
    ("Give me three tips for studying effectively.", "1. **Active recall:** Test yourself instead of only re-reading notes.\n2. **Spaced repetition:** Review material across multiple days rather than cramming.\n3. **Teach the concept:** Explaining an idea in simple words quickly reveals gaps in understanding."),
    ("What causes earthquakes?", "Earthquakes occur when tectonic plates along fault lines in Earth's crust get stuck due to friction and then suddenly slip, releasing built-up energy as seismic waves."),
    ("What is an API?", "An API (Application Programming Interface) is a set of rules and endpoints that lets two software applications communicate and exchange data reliably."),
]

MULTI_TURN_CONVERSATIONS = [
    [
        ("Hi Kezlo!", "Hello! How can I help you today?"),
        ("Can you explain what an atom is?", "An atom is the smallest unit of ordinary matter that keeps the properties of a chemical element. It has a dense center (nucleus) made of protons and neutrons, surrounded by orbiting electrons."),
        ("Which part has a negative charge?", "The **electrons** carry a negative electric charge, while protons are positive and neutrons have no charge."),
    ],
    [
        ("I want to learn Python. Where should I start?", "Start with variables, data types (strings, integers, lists, dictionaries), conditionals (`if/else`), loops (`for`, `while`), and functions. Building small CLI scripts is the fastest way to practice."),
        ("Show me an example of a list comprehension.", "Here is an example that squares every even number in a list:\n\n```python\nnums = [1, 2, 3, 4, 5, 6]\neven_squares = [n ** 2 for n in nums if n % 2 == 0]\nprint(even_squares)  # [4, 16, 36]\n```"),
    ],
    [
        ("What is the speed of light?", "The speed of light in a vacuum is approximately **299,792 kilometers per second** (or about 186,282 miles per second)."),
        ("How long does sunlight take to reach Earth?", "Because Earth is about 150 million kilometers from the Sun, sunlight takes roughly **8 minutes and 20 seconds** to reach us."),
    ],
]

def generate_math_examples(count: int, rng: random.Random):
    examples = []
    for _ in range(count):
        kind = rng.choice(["add", "sub", "mul", "div", "percent", "linear"])
        if kind == "add":
            a, b = rng.randint(12, 950), rng.randint(12, 950)
            q = f"What is {a} + {b}?"
            ans = f"{a} + {b} equals **{a + b}**."
        elif kind == "sub":
            a = rng.randint(100, 1200)
            b = rng.randint(10, a)
            q = f"Calculate {a} - {b}."
            ans = f"{a} - {b} equals **{a - b}**."
        elif kind == "mul":
            a, b = rng.randint(4, 45), rng.randint(4, 35)
            q = f"What is {a} * {b}?"
            ans = f"{a} multiplied by {b} is **{a * b}**."
        elif kind == "div":
            b = rng.randint(2, 25)
            quot = rng.randint(3, 40)
            a = b * quot
            q = f"What is {a} divided by {b}?"
            ans = f"{a} divided by {b} is **{quot}**."
        elif kind == "percent":
            pct = rng.choice([5, 10, 15, 20, 25, 30, 50, 75])
            base = rng.randint(2, 40) * 20
            val = (pct * base) // 100
            q = f"What is {pct}% of {base}?"
            ans = f"{pct}% of {base} is **{val}**."
        else:
            x = rng.randint(2, 20)
            m = rng.randint(2, 9)
            c = rng.randint(1, 30)
            rhs = m * x + c
            q = f"Solve for x: {m}x + {c} = {rhs}"
            ans = f"Subtract {c} from both sides to get {m}x = {rhs - c}, then divide by {m} to find **x = {x}**."

        examples.append({
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": q},
                {"role": "assistant", "content": ans},
            ]
        })
    return examples

def load_custom_texts():
    docs = []
    if not CUSTOM_DIR.exists():
        return docs

    for path in sorted(CUSTOM_DIR.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        if any(part.startswith(".") for part in path.relative_to(CUSTOM_DIR).parts):
            continue
        if any(part.lower() in {".git", "node_modules", "vendor", "venv", ".venv", "__pycache__", "dist", "build"} for part in path.parts):
            continue
        try:
            if path.stat().st_size > 1_000_000:
                continue
            text = path.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                docs.append(f"Custom source: {path.relative_to(CUSTOM_DIR).as_posix()}\n\n{text}")
        except Exception as exc:
            print(f"[Generate] Skipping {path.name}: {exc}")
    return docs

def load_knowledge_documents():
    """Load only bundled/local Markdown and text notes; never download datasets."""
    knowledge_dir = BASE_DIR / "knowledge"
    docs = []
    for path in sorted(knowledge_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES or path.suffix.lower() == ".jsonl":
            continue
        if path.name.lower() == "readme.txt":
            continue
        if any(part.startswith(".") for part in path.relative_to(knowledge_dir).parts):
            continue
        if any(part.lower() in {".git", "node_modules", "vendor", "venv", ".venv", "__pycache__", "dist", "build"} for part in path.parts):
            continue
        try:
            if path.stat().st_size > 1_000_000:
                continue
            content = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError as exc:
            print(f"[Generate] Skipping knowledge file {path.name}: {exc}")
            continue
        if content:
            relative = path.relative_to(knowledge_dir).as_posix()
            docs.append(f"Knowledge source: {relative}\n\n{content}")
    return docs


def load_training_examples():
    """Load curated, locally authored JSONL conversations."""
    path = BASE_DIR / "knowledge" / "training_examples.jsonl"
    rows = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                print(f"[Generate] Skipping malformed training example at line {line_number}: {exc}")
                continue
            messages = row.get("messages")
            valid_messages = (
                isinstance(messages, list)
                and len(messages) >= 2
                and all(
                    isinstance(message, dict)
                    and message.get("role") in {"system", "user", "assistant"}
                    and isinstance(message.get("content"), str)
                    and message["content"].strip()
                    for message in messages
                )
                and any(message.get("role") == "user" for message in messages)
                and any(message.get("role") == "assistant" for message in messages)
            )
            if valid_messages:
                rows.append({"messages": messages})
    return rows


def _canonical_row(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _write_jsonl(path: Path, rows: list[dict]) -> str:
    payload = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(payload, encoding="utf-8", newline="\n")
    temporary.replace(path)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _split_dataset(rows: list[dict], seed: int, validation_fraction: float, test_fraction: float):
    if validation_fraction < 0 or test_fraction < 0 or validation_fraction + test_fraction >= 0.5:
        raise ValueError("validation and test fractions must be non-negative and sum to less than 0.5")
    unique_rows = {}
    for row in rows:
        key = hashlib.sha256(_canonical_row(row).encode("utf-8")).hexdigest()
        unique_rows.setdefault(key, row)
    assignments = {"train": [], "validation": [], "test": []}
    seed_bytes = str(int(seed)).encode("ascii")
    for key, row in sorted(unique_rows.items()):
        value = int(hashlib.sha256(seed_bytes + key.encode("ascii")).hexdigest()[:16], 16) / 0xFFFFFFFFFFFFFFFF
        if value < test_fraction:
            assignments["test"].append(row)
        elif value < test_fraction + validation_fraction:
            assignments["validation"].append(row)
        else:
            assignments["train"].append(row)
    if rows and not assignments["train"]:
        largest = "test" if len(assignments["test"]) > len(assignments["validation"]) else "validation"
        assignments["train"].append(assignments[largest].pop())
    return assignments, len(rows) - len(unique_rows)


def main():
    parser = argparse.ArgumentParser(description="Generate Kezlo's reproducible local training corpus")
    parser.add_argument("--math-count", type=int, default=300, help="Number of randomized math examples")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic data-generation and split seed")
    parser.add_argument("--validation-fraction", type=float, default=0.10)
    parser.add_argument("--test-fraction", type=float, default=0.10)
    args = parser.parse_args()
    if args.math_count < 0:
        parser.error("math-count must be non-negative")
    if args.validation_fraction < 0 or args.test_fraction < 0 or args.validation_fraction + args.test_fraction >= 0.5:
        parser.error("validation/test fractions must be non-negative and sum to less than 0.5")

    rng = random.Random(args.seed)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CUSTOM_DIR.mkdir(parents=True, exist_ok=True)

    pretrain_docs = list(PRETRAIN_PASSAGES)
    pretrain_docs.extend(load_knowledge_documents())
    custom_docs = load_custom_texts()
    if custom_docs:
        print(f"[Generate] Loaded {len(custom_docs)} custom text files from '{CUSTOM_DIR}'.")
        pretrain_docs.extend(custom_docs)
    rng.shuffle(pretrain_docs)
    pretrain_text = "\n<|endoftext|>\n".join(pretrain_docs) + "\n<|endoftext|>\n"
    temporary_pretrain = PRETRAIN_PATH.with_suffix(PRETRAIN_PATH.suffix + ".tmp")
    temporary_pretrain.write_text(pretrain_text, encoding="utf-8", newline="\n")
    temporary_pretrain.replace(PRETRAIN_PATH)
    pretrain_hash = hashlib.sha256(pretrain_text.encode("utf-8")).hexdigest()
    print(f"[Generate] Wrote {len(pretrain_docs)} reference documents ({len(pretrain_text):,} chars) to '{PRETRAIN_PATH}'.")

    sft_rows = []
    for question, answer in CURATED_QA:
        sft_rows.append({
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": question},
                {"role": "assistant", "content": answer},
            ]
        })
    for turns in MULTI_TURN_CONVERSATIONS:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        for user_text, assistant_text in turns:
            messages.append({"role": "user", "content": user_text})
            messages.append({"role": "assistant", "content": assistant_text})
        sft_rows.append({"messages": messages})
    sft_rows.extend(load_training_examples())
    sft_rows.extend(generate_math_examples(args.math_count, rng))

    splits, duplicate_count = _split_dataset(
        sft_rows, args.seed, args.validation_fraction, args.test_fraction
    )
    hashes = {
        "train": _write_jsonl(DATASET_PATH, splits["train"]),
        "validation": _write_jsonl(VALIDATION_PATH, splits["validation"]),
        "test": _write_jsonl(TEST_PATH, splits["test"]),
    }
    manifest = {
        "format": "kezlo-training-data",
        "version": 2,
        "seed": int(args.seed),
        "split_strategy": "sha256(content + seed), deterministic row-level holdout",
        "fractions": {"validation": args.validation_fraction, "test": args.test_fraction},
        "counts": {name: len(rows) for name, rows in splits.items()},
        "duplicates_removed": duplicate_count,
        "pretraining": {"path": "pretrain.txt", "documents": len(pretrain_docs), "characters": len(pretrain_text), "sha256": pretrain_hash},
        "files": {
            "dataset.jsonl": {"rows": len(splits["train"]), "sha256": hashes["train"]},
            "validation.jsonl": {"rows": len(splits["validation"]), "sha256": hashes["validation"]},
            "test.jsonl": {"rows": len(splits["test"]), "sha256": hashes["test"]},
        },
        "notes": [
            "Pretraining text is sourced from reference documents and does not include generated SFT answers.",
            "Validation and test rows are excluded from data/dataset.jsonl.",
            "Synthetic arithmetic examples are not a substitute for a broad natural-language corpus.",
        ],
    }
    temporary_manifest = DATASET_MANIFEST_PATH.with_suffix(".json.tmp")
    temporary_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary_manifest.replace(DATASET_MANIFEST_PATH)
    print(f"[Generate] SFT rows: train={len(splits['train'])}, validation={len(splits['validation'])}, test={len(splits['test'])}; removed duplicates={duplicate_count}.")
    print("[Generate] Offline-only mode: no hosted datasets or AI APIs were contacted.")

if __name__ == "__main__":
    main()
