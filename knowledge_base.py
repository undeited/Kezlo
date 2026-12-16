"""Offline BM25 search over Kezlo's bundled and user-added knowledge files."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import log
from pathlib import Path
import re

SUPPORTED_SUFFIXES = {
    ".md", ".txt", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".html", ".htm", ".css", ".json", ".sql", ".java", ".swift", ".go",
    ".rs", ".cpp", ".cc", ".c", ".h", ".hpp", ".cs", ".php", ".rb",
    ".sh", ".bash", ".ps1", ".yaml", ".yml", ".toml", ".xml", ".kt",
    ".lua", ".r", ".ipynb",
}
TOKEN_RE = re.compile(r"[a-z0-9_+#.-]+", re.IGNORECASE)
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "for",
    "from", "how", "i", "in", "is", "it", "me", "my", "of", "on", "or",
    "our", "the", "this", "to", "use", "what", "when", "where", "which",
    "why", "with", "you", "your", "please", "make", "write", "create",
}


@dataclass(frozen=True)
class KnowledgeChunk:
    source: str
    title: str
    text: str
    terms: Counter
    length: int


class KnowledgeBase:
    """Small dependency-free BM25 index built entirely from local files."""

    def __init__(self, root: Path, custom_root: Path | None = None, max_file_bytes: int = 1_000_000):
        self.root = Path(root).resolve()
        self.custom_root = Path(custom_root).resolve() if custom_root else None
        self.max_file_bytes = max_file_bytes
        self.chunks: list[KnowledgeChunk] = []
        self.avg_length = 1.0
        self.document_frequency: Counter = Counter()
        self._load()

    @staticmethod
    def tokenize(text: str) -> list[str]:
        raw = [item.lower() for item in TOKEN_RE.findall(text)]
        expanded: list[str] = []
        for item in raw:
            if item not in STOPWORDS and len(item) > 1:
                expanded.append(item)
            # Make snake_case and dotted identifiers searchable by component.
            for piece in re.split(r"[_./:-]+", item):
                if len(piece) > 1 and piece not in STOPWORDS and piece != item:
                    expanded.append(piece)
        return expanded

    def _candidate_files(self):
        for base in (self.root, self.custom_root):
            if base is None or not base.exists():
                continue
            for path in sorted(base.rglob("*")):
                if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
                    continue
                if any(part.startswith(".") for part in path.relative_to(base).parts):
                    continue
                if any(part.lower() in {".git", "node_modules", "vendor", "venv", ".venv", "__pycache__", "dist", "build"} for part in path.parts):
                    continue
                try:
                    if path.stat().st_size > self.max_file_bytes:
                        continue
                    yield base, path
                except OSError:
                    continue

    @staticmethod
    def _split_chunks(text: str, max_chars: int = 1900) -> list[tuple[str, str]]:
        lines = text.splitlines()
        title = "Untitled note"
        current_title = title
        buffer: list[str] = []
        chunks: list[tuple[str, str]] = []

        def flush():
            content = "\n".join(buffer).strip()
            if content:
                # Keep paragraphs intact where practical, but bound retrieval size.
                if len(content) <= max_chars:
                    chunks.append((current_title, content))
                else:
                    paragraphs = re.split(r"\n\s*\n", content)
                    part = ""
                    for paragraph in paragraphs:
                        if part and len(part) + len(paragraph) + 2 > max_chars:
                            chunks.append((current_title, part.strip()))
                            part = ""
                        if len(paragraph) > max_chars:
                            for start in range(0, len(paragraph), max_chars):
                                piece = paragraph[start:start + max_chars].strip()
                                if piece:
                                    chunks.append((current_title, piece))
                        else:
                            part = f"{part}\n\n{paragraph}".strip()
                    if part.strip():
                        chunks.append((current_title, part.strip()))
            buffer.clear()

        for line in lines:
            match = re.match(r"^#{1,3}\s+(.+?)\s*$", line)
            if match:
                flush()
                current_title = match.group(1)
                buffer.append(line)
            else:
                buffer.append(line)
        flush()

        # Very short files still become searchable documents.
        if not chunks and text.strip():
            chunks.append((title, text.strip()[:max_chars]))
        return chunks

    def _load(self):
        chunks: list[KnowledgeChunk] = []
        for base, path in self._candidate_files():
            try:
                content = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            if not content:
                continue
            try:
                source = path.relative_to(base).as_posix()
                if self.custom_root is not None and base == self.custom_root:
                    source = f"custom_texts/{source}"
            except ValueError:
                source = path.name
            for title, body in self._split_chunks(content):
                terms = Counter(self.tokenize(title + " " + body))
                if terms:
                    chunks.append(KnowledgeChunk(source, title, body, terms, sum(terms.values())))

        self.chunks = chunks
        self.avg_length = (sum(chunk.length for chunk in chunks) / len(chunks)) if chunks else 1.0
        df = Counter()
        for chunk in chunks:
            df.update(chunk.terms.keys())
        self.document_frequency = df

    def reindex(self):
        self._load()
        return self.stats()

    def stats(self):
        return {
            "documents": len({chunk.source for chunk in self.chunks}),
            "chunks": len(self.chunks),
            "terms": len(self.document_frequency),
            "mode": "offline-bm25",
        }

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        query_terms = self.tokenize(query)
        if not query_terms or not self.chunks:
            return []
        query_counts = Counter(query_terms)
        n_docs = len(self.chunks)
        k1, b = 1.5, 0.75
        scored = []
        for chunk in self.chunks:
            score = 0.0
            for term, q_count in query_counts.items():
                tf = chunk.terms.get(term, 0)
                if not tf:
                    continue
                df = self.document_frequency.get(term, 0)
                idf = log(1 + (n_docs - df + 0.5) / (df + 0.5))
                norm = tf + k1 * (1 - b + b * chunk.length / self.avg_length)
                score += idf * (tf * (k1 + 1) / norm) * (1 + log(q_count))
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda item: (-item[0], item[1].source, item[1].title))

        results = []
        seen = set()
        for score, chunk in scored:
            dedupe_key = (chunk.source, chunk.title)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            query_terms_set = set(query_terms)
            overlap = len(query_terms_set.intersection(chunk.terms)) / max(1, len(query_terms_set))
            results.append({
                "source": chunk.source,
                "title": chunk.title,
                "excerpt": chunk.text[:1800],
                "score": round(float(score), 4),
                "overlap": round(overlap, 4),
            })
            if len(results) >= max(1, min(int(top_k), 10)):
                break
        return results
