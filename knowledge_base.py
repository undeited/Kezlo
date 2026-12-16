"""Deterministic local retrieval over curated notes, code, and structured examples."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from math import log
from pathlib import Path, PurePosixPath
import re
import unicodedata

SUPPORTED_SUFFIXES = {
    ".md", ".mdx", ".rst", ".txt", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".html", ".htm", ".css", ".json", ".jsonl", ".sql", ".java", ".swift", ".go",
    ".rs", ".cpp", ".cc", ".c", ".h", ".hpp", ".cs", ".php", ".rb", ".sh", ".bash",
    ".ps1", ".yaml", ".yml", ".toml", ".xml", ".kt", ".lua", ".r", ".ipynb",
}
TOKEN_RE = re.compile(r"(?u)(?:c\+\+|c#|f#|\.net|[\w]+(?:[./:#+'-][\w+#'-]*)*)")
CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "for", "from",
    "how", "i", "in", "is", "it", "me", "my", "of", "on", "or", "our", "the",
    "this", "to", "use", "what", "when", "where", "which", "why", "with", "you",
    "your", "please", "make", "write", "create", "explain", "tell", "about",
}
IGNORED_DIRECTORIES = {
    ".git", "node_modules", "vendor", "venv", ".venv", "__pycache__", "dist", "build",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "workspaces",
}


@dataclass(frozen=True)
class KnowledgeChunk:
    source: str
    title: str
    text: str
    terms: Counter
    length: int
    section: str = ""
    kind: str = "reference"


class KnowledgeBase:
    """Bounded BM25 retrieval with title/section boosts and stable source metadata."""

    def __init__(
        self,
        root: Path,
        custom_root: Path | None = None,
        max_file_bytes: int = 5_000_000,
        max_total_bytes: int = 250_000_000,
        max_files: int = 10_000,
        chunk_chars: int = 2_400,
    ):
        self.root = Path(root).resolve()
        self.custom_root = Path(custom_root).resolve() if custom_root else None
        self.max_file_bytes = max(1, int(max_file_bytes))
        self.max_total_bytes = max(1, int(max_total_bytes))
        self.max_files = max(1, int(max_files))
        self.chunk_chars = max(256, int(chunk_chars))
        self.chunks: list[KnowledgeChunk] = []
        self.avg_length = 1.0
        self.document_frequency: Counter = Counter()
        self.source_hashes: dict[str, str] = {}
        self.index_fingerprint = ""
        self.indexed_bytes = 0
        self.skipped_files = 0
        self._load()

    @staticmethod
    def tokenize(text: str) -> list[str]:
        normalized = unicodedata.normalize("NFKC", str(text or "")).casefold()
        expanded: list[str] = []
        for raw in TOKEN_RE.findall(normalized):
            if raw not in STOPWORDS and len(raw) > 1:
                expanded.append(raw)
            pieces = re.split(r"[_./:#+'-]+", raw)
            for piece in pieces:
                if len(piece) > 1 and piece not in STOPWORDS and piece != raw:
                    expanded.append(piece)
            camel_pieces = CAMEL_RE.sub(" ", raw).split()
            for piece in camel_pieces:
                piece = piece.casefold()
                if len(piece) > 1 and piece not in STOPWORDS and piece != raw:
                    expanded.append(piece)
        return expanded

    def _candidate_files(self):
        seen: set[Path] = set()
        count = 0
        total_size = 0
        for base in (self.root, self.custom_root):
            if base is None or not base.exists() or not base.is_dir():
                continue
            for path in sorted(base.rglob("*")):
                if count >= self.max_files or total_size >= self.max_total_bytes:
                    self.skipped_files += 1
                    return
                try:
                    if path.is_symlink() or not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
                        continue
                    relative_parts = path.relative_to(base).parts
                    if any(part.startswith(".") or part.lower() in IGNORED_DIRECTORIES for part in relative_parts):
                        continue
                    resolved = path.resolve(strict=True)
                    if base not in resolved.parents:
                        self.skipped_files += 1
                        continue
                    if resolved in seen:
                        continue
                    size = resolved.stat().st_size
                    if size > self.max_file_bytes or total_size + size > self.max_total_bytes:
                        self.skipped_files += 1
                        continue
                    seen.add(resolved)
                    count += 1
                    total_size += size
                    yield base, resolved, size
                except (OSError, ValueError):
                    self.skipped_files += 1
                    continue

    def _split_chunks(self, text: str, initial_title: str = "Untitled note") -> list[tuple[str, str, str]]:
        lines = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
        heading_stack: list[str] = []
        current_title = initial_title
        buffer: list[str] = []
        chunks: list[tuple[str, str, str]] = []

        def append_bounded(title: str, section: str, content: str):
            content = content.strip()
            if not content:
                return
            paragraphs = re.split(r"\n\s*\n", content)
            current = ""
            for paragraph in paragraphs:
                paragraph = paragraph.strip()
                if not paragraph:
                    continue
                if len(paragraph) > self.chunk_chars:
                    if current:
                        chunks.append((title, section, current.strip()))
                        current = ""
                    for start in range(0, len(paragraph), self.chunk_chars):
                        piece = paragraph[start:start + self.chunk_chars].strip()
                        if piece:
                            chunks.append((title, section, piece))
                    continue
                candidate = f"{current}\n\n{paragraph}".strip() if current else paragraph
                if len(candidate) > self.chunk_chars and current:
                    chunks.append((title, section, current.strip()))
                    current = paragraph
                else:
                    current = candidate
            if current:
                chunks.append((title, section, current.strip()))

        def flush():
            nonlocal buffer
            content = "\n".join(buffer).strip()
            if content:
                section = " > ".join(heading_stack)
                append_bounded(current_title, section, content)
            buffer = []

        for line in lines:
            match = HEADING_RE.match(line)
            if match:
                flush()
                level = len(match.group(1))
                heading = match.group(2).strip()
                heading_stack[:] = heading_stack[:level - 1]
                heading_stack.append(heading)
                current_title = heading
                buffer.append(line)
            else:
                buffer.append(line)
        flush()
        if not chunks and str(text or "").strip():
            append_bounded(initial_title, "", str(text).strip())
        return chunks

    @staticmethod
    def _jsonl_chunks(content: str, initial_title: str) -> list[tuple[str, str, str]]:
        output: list[tuple[str, str, str]] = []
        for line_number, line in enumerate(content.splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict):
                continue
            messages = row.get("messages")
            if isinstance(messages, list):
                user_text = [str(item.get("content", "")).strip() for item in messages if isinstance(item, dict) and item.get("role") in {"user", "human"}]
                assistant_text = [str(item.get("content", "")).strip() for item in messages if isinstance(item, dict) and item.get("role") in {"assistant", "bot"}]
                if user_text or assistant_text:
                    title = user_text[-1][:120] if user_text else f"{initial_title} example {line_number}"
                    body = f"Question:\n{user_text[-1] if user_text else ''}\n\nAnswer:\n{assistant_text[-1] if assistant_text else ''}"
                    output.append((title, "Training example", body[:12_000]))
                    continue
            fields = []
            for key in ("question", "prompt", "text", "answer", "chosen", "description", "steps", "target"):
                value = row.get(key)
                if isinstance(value, str) and value.strip():
                    fields.append(f"{key.title()}: {value.strip()}")
                elif isinstance(value, list) and value and all(isinstance(item, str) for item in value):
                    fields.append(f"{key.title()}: " + "\n".join(value))
            if fields:
                title = str(row.get("title") or row.get("question") or row.get("prompt") or f"{initial_title} row {line_number}")[:120]
                output.append((title, "Structured record", "\n\n".join(fields)[:12_000]))
        return output

    @staticmethod
    def _notebook_text(content: str) -> str:
        try:
            notebook = json.loads(content)
        except json.JSONDecodeError:
            return content
        cells = notebook.get("cells", []) if isinstance(notebook, dict) else []
        parts = []
        for cell in cells:
            if not isinstance(cell, dict) or cell.get("cell_type") not in {"markdown", "code"}:
                continue
            source = cell.get("source", "")
            if isinstance(source, list):
                source = "".join(str(item) for item in source)
            if str(source).strip():
                parts.append(str(source).strip())
        return "\n\n".join(parts) or content

    def _load(self):
        chunks: list[KnowledgeChunk] = []
        hashes: dict[str, str] = {}
        indexed_bytes = 0
        self.skipped_files = 0
        for base, path, size in self._candidate_files():
            if path.name.casefold() == "training_examples.jsonl" and base == self.root:
                continue
            try:
                payload = path.read_bytes()
                content = payload.decode("utf-8-sig", errors="replace").strip()
            except OSError:
                self.skipped_files += 1
                continue
            if not content:
                continue
            try:
                source = path.relative_to(base).as_posix()
                if self.custom_root is not None and base == self.custom_root:
                    source = f"custom_texts/{source}"
            except ValueError:
                source = path.name
            hashes[source] = hashlib.sha256(payload).hexdigest()
            indexed_bytes += size
            if path.suffix.lower() == ".jsonl":
                sections = self._jsonl_chunks(content, path.stem)
            elif path.suffix.lower() == ".ipynb":
                sections = self._split_chunks(self._notebook_text(content), path.stem)
            else:
                sections = self._split_chunks(content, path.stem.replace("-", " ").replace("_", " ").title())
            for title, section, body in sections:
                combined = f"{title}\n{section}\n{body}"
                terms = Counter(self.tokenize(combined))
                if terms:
                    kind = "code" if path.suffix.lower() in {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sql", ".sh", ".bash", ".ps1", ".java", ".swift", ".go", ".rs", ".cpp", ".cc", ".c", ".h", ".hpp", ".cs", ".php", ".rb", ".kt", ".lua"} else "reference"
                    chunks.append(KnowledgeChunk(source, title, body, terms, sum(terms.values()), section, kind))
        self.chunks = chunks
        self.avg_length = (sum(chunk.length for chunk in chunks) / len(chunks)) if chunks else 1.0
        df = Counter()
        for chunk in chunks:
            df.update(chunk.terms.keys())
        self.document_frequency = df
        self.source_hashes = hashes
        self.indexed_bytes = indexed_bytes
        digest = hashlib.sha256()
        for source, value in sorted(hashes.items()):
            digest.update(source.encode("utf-8"))
            digest.update(b"\0")
            digest.update(value.encode("ascii"))
            digest.update(b"\n")
        self.index_fingerprint = digest.hexdigest()

    def reindex(self):
        self._load()
        return self.stats()

    def stats(self):
        return {
            "documents": len(self.source_hashes),
            "chunks": len(self.chunks),
            "terms": len(self.document_frequency),
            "indexed_bytes": self.indexed_bytes,
            "skipped_files": self.skipped_files,
            "fingerprint": self.index_fingerprint,
            "mode": "offline-bm25",
        }

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        query_text = unicodedata.normalize("NFKC", str(query or "")).strip()
        query_terms = self.tokenize(query_text)
        if not query_terms or not self.chunks:
            return []
        try:
            result_limit = max(1, min(int(top_k), 20))
        except (TypeError, ValueError):
            result_limit = 5
        query_counts = Counter(query_terms)
        unique_terms = set(query_terms)
        n_docs = len(self.chunks)
        k1, b = 1.5, 0.72
        scored = []
        normalized_query = re.sub(r"\s+", " ", query_text.casefold())
        phrase_terms = [term for term in normalized_query.split() if len(term) > 2]
        phrase = " ".join(phrase_terms)
        for chunk in self.chunks:
            title_terms = Counter(self.tokenize(chunk.title))
            section_terms = Counter(self.tokenize(chunk.section))
            score = 0.0
            matched: set[str] = set()
            for term, q_count in query_counts.items():
                tf = chunk.terms.get(term, 0)
                title_tf = title_terms.get(term, 0)
                section_tf = section_terms.get(term, 0)
                if not tf and not title_tf and not section_tf:
                    continue
                matched.add(term)
                df = self.document_frequency.get(term, 0)
                idf = log(1 + (n_docs - df + 0.5) / (df + 0.5))
                norm = tf + k1 * (1 - b + b * chunk.length / self.avg_length)
                body_score = (tf * (k1 + 1) / norm) if tf else 0.0
                score += idf * (body_score + min(2.0, title_tf * 1.35) + min(1.0, section_tf * 0.65)) * (1 + log(q_count))
            if not score:
                continue
            searchable_text = f"{chunk.title} {chunk.section} {chunk.text}".casefold()
            if len(phrase) > 4 and phrase in searchable_text:
                score *= 1.25
            coverage = len(matched) / max(1, len(unique_terms))
            score *= 0.75 + (0.5 * coverage)
            scored.append((score, coverage, chunk))
        scored.sort(key=lambda item: (-item[0], -item[1], item[2].source, item[2].title, item[2].section))

        results = []
        seen = set()
        for score, overlap, chunk in scored:
            dedupe_key = (chunk.source, chunk.title, chunk.section, chunk.text[:120])
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            results.append({
                "source": chunk.source,
                "title": chunk.title,
                "section": chunk.section,
                "kind": chunk.kind,
                "excerpt": chunk.text[:2_200],
                "score": round(float(score), 4),
                "overlap": round(float(overlap), 4),
                "source_sha256": self.source_hashes.get(chunk.source, ""),
            })
            if len(results) >= result_limit:
                break
        return results

    def audit(self) -> dict:
        source_counts = Counter(chunk.source for chunk in self.chunks)
        empty_sources = sorted(source for source, count in source_counts.items() if count == 0)
        short_chunks = sum(1 for chunk in self.chunks if len(chunk.text.strip()) < 40)
        return {
            "stats": self.stats(),
            "sources": [
                {"path": source, "chunks": source_counts[source], "sha256": self.source_hashes[source]}
                for source in sorted(self.source_hashes)
            ],
            "quality": {
                "short_chunks": short_chunks,
                "empty_sources": empty_sources,
                "has_indexed_content": bool(self.chunks),
                "recommendation": "Review very short chunks and verify source metadata before production use." if short_chunks else "No short chunks were detected by the basic length check.",
            },
        }

    def export_index(self, destination: Path):
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format": "kezlo-local-knowledge-index",
            "version": 2,
            "fingerprint": self.index_fingerprint,
            "stats": self.stats(),
            "sources": self.audit()["sources"],
            "chunks": [
                {
                    "source": chunk.source,
                    "title": chunk.title,
                    "section": chunk.section,
                    "kind": chunk.kind,
                    "text": chunk.text,
                }
                for chunk in self.chunks
            ],
        }
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(destination)
        return {"path": destination.as_posix(), "fingerprint": self.index_fingerprint, "chunks": len(self.chunks)}
