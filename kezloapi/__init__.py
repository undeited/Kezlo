"""KezloAPI: the project's own local, offline application interface.

This module never contacts a hosted AI provider. It answers from local
knowledge retrieval and curated code examples. A small from-scratch model
checkpoint is bundled for experimentation, but the response path does not
allow it to freely invent code or factual answers.
"""
from __future__ import annotations

from pathlib import Path
import re
from typing import Iterator

from knowledge_base import KnowledgeBase
from kezloapi.code_recipes import CodeRecipeLibrary
from kezloapi.tools import KezloTools

CODE_PATTERN = re.compile(
    r"\b(code|coding|program|programming|script|function|class|debug|bug|stack trace|source code|compiler|runtime|language|algorithm|terminal|api|endpoint|database|"
    r"python|javascript|typescript|html|css|sql|swift|java|kotlin|c\+\+|c#|c|rust|golang|go|ruby|php|perl|lua|rscript|julia|dart|elixir|scala|haskell|powershell|"
    r"cobol|fortran|assembly|zig|nim|crystal|objective[- ]?c|pascal|fsharp|f#|clojure|erlang|scheme|prolog|lisp|brainfuck|"
    r"react|node(?:\.js)?|deno|bun|compiler|interpreter)\b",
    re.IGNORECASE,
)


class KezloAPI:
    """Offline response service shared by the web server and Python clients."""

    version = "1.2.0"
    name = "KezloAPI"

    def __init__(self, runtime, project_root: Path, asset_root: Path | None = None):
        self.runtime = runtime
        project_root = Path(project_root).resolve()
        asset_root = Path(asset_root or project_root).resolve()
        self.asset_root = asset_root
        self.knowledge = KnowledgeBase(
            asset_root / "knowledge",
            asset_root / "custom_texts",
        )
        self.code_recipes = CodeRecipeLibrary(asset_root / "knowledge" / "training_examples.jsonl")
        self.tools = KezloTools(project_root)

    @staticmethod
    def _latest_user_message(prompt: str) -> str:
        matches = re.findall(
            r"(?ms)^User:\s*(.*?)(?=^(?:Kezlo|User):|\Z)",
            str(prompt or ""),
        )
        return matches[-1].strip() if matches else str(prompt or "").strip()

    @staticmethod
    def is_code_request(text: str, force_code: bool = False) -> bool:
        if force_code:
            return True
        value = str(text or "")
        coding_action = re.search(
            r"\b(write|generate|create|build|make|implement|debug|fix|refactor|rewrite|modify|update|test|show|explain|review|analyze|read)\b",
            value,
            re.IGNORECASE,
        )
        coding_subject = re.search(
            r"\b(code|coding|program|programming|script|function|class|source|algorithm|compiler|interpreter|runtime|language)\b",
            value, re.IGNORECASE,
        )
        if coding_action and (coding_subject or CODE_PATTERN.search(value)):
            return True
        fenced = re.search(r"```([a-zA-Z0-9_+#.-]+)\s*\n", value)
        return bool(fenced and coding_action)

    def search_knowledge(self, query: str, top_k: int = 5) -> dict:
        return {
            "query": str(query or ""),
            "results": self.knowledge.search(query, top_k=top_k),
            "knowledge": self.knowledge.stats(),
            "capabilities": self.tools.status(),
        }

    def reindex_knowledge(self) -> dict:
        return self.knowledge.reindex()

    def health(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            "status": "ok",
            "mode": "fully-local-no-hosted-model-api",
            "model_loaded": self.runtime.model is not None,
            "architecture": self.runtime.architecture,
            "tokenizer": self.runtime.tokenizer_mode,
            "device": self.runtime.device,
            "knowledge": self.knowledge.stats(),
        }

    def prepare_prompt(self, prompt: str, force_code: bool = False) -> tuple[str, list[dict]]:
        latest = self._latest_user_message(prompt)
        code_mode = self.is_code_request(latest, force_code)
        hits = self.knowledge.search(latest, top_k=4 if code_mode else 3)

        model = self.runtime.model
        block_size = int(getattr(model, "block_size", 512)) if model is not None else 512
        is_bpe = bool(getattr(self.runtime, "is_bpe", False))
        budget = min(6000, block_size * (4 if is_bpe else 1))

        if code_mode:
            system = (
                "System: You are Kezlo, a locally trained programming assistant. "
                "Use the supplied local notes. Produce complete, readable code; include imports, "
                "input validation, and error handling. State assumptions and limits. Never invent "
                "library APIs or claim tests were run when they were not.\n"
            )
        else:
            system = (
                "System: You are Kezlo, a clear and careful local AI assistant. "
                "Use supplied notes as references; distinguish facts from uncertainty.\n"
            )

        note_budget = max(0, min(2400 if is_bpe else 190, budget // 3))
        note_lines = []
        used_notes = 0
        for hit in hits:
            excerpt = re.sub(r"\s+", " ", hit["excerpt"]).strip()
            remaining = note_budget - used_notes
            if remaining <= 40:
                break
            excerpt = excerpt[:remaining]
            section = f" / {hit['section']}" if hit.get("section") else ""
            line = f"[{hit['source']} — {hit['title']}{section}] {excerpt}"
            note_lines.append(line)
            used_notes += len(line)
        notes = "Local notes (offline):\n" + "\n".join(note_lines) + "\n" if note_lines else ""

        latest_limit = max(100, min(2200 if is_bpe else 250, budget - len(system) - len(notes) - 20))
        latest = latest[-latest_limit:]
        prompt_tail = f"User: {latest}\nKezlo:"
        combined = system + notes + prompt_tail
        if len(combined) > budget:
            overflow = len(combined) - budget
            notes = notes[:max(0, len(notes) - overflow)]
            combined = system + notes + prompt_tail
        if len(combined) > budget:
            combined = combined[-budget:]
        return combined, hits

    @staticmethod
    def _fixed_response(latest: str) -> str | None:
        normalized = re.sub(r"[^a-z0-9 ]", "", latest.casefold()).strip()
        if normalized in {"test", "testing", "test kezlo", "testing kezlo", "ping"}:
            return "Test received. Kezlo is responding and ready for your next prompt."
        if normalized in {"hi", "hello", "hey", "hi kezlo", "hello kezlo", "hey kezlo"}:
            return "Hi! I'm Kezlo, a local-first assistant. I can search my offline notes, help with programming, review code, and use local tools when you approve."
        if normalized in {"who are you", "what are you"}:
            return "I'm Kezlo, a local assistant project with its own KezloAPI, an offline knowledge index, and a small model trained from random weights on the included local corpus."
        if normalized in {"what can you do", "what can you help me with", "help"}:
            return "I can search Kezlo's local notes, explain topics covered by the offline library, and return verified examples for supported coding tasks. My local model is an early prototype and does not match a large general-purpose assistant."
        return None

    @staticmethod
    def _reference_excerpt(text: str, limit: int = 1_100) -> str:
        code_line = re.compile(
            r"^\s*(?:```|import\s+|from\s+\S+\s+import\s+|def\s+|async\s+def\s+|class\s+|if\s+__name__|return\b|raise\b|with\s+|self\.|[A-Za-z_][\w.]*\s*\([^)]*\)\s*:\s*$|[A-Za-z_][\w.]*\s*=)"
        )
        paragraphs = re.split(r"\n\s*\n", str(text or "").strip())
        kept = []
        used = 0
        for paragraph in paragraphs:
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            lines = [line for line in paragraph.splitlines() if line.strip()]
            if any(code_line.match(line) for line in lines):
                continue
            remaining = limit - used - (2 if kept else 0)
            if remaining <= 0:
                break
            if len(paragraph) > remaining:
                if kept:
                    break
                sentence = re.split(r"(?<=[.!?])\s+", paragraph)
                paragraph = ""
                for item in sentence:
                    candidate = f"{paragraph} {item}".strip()
                    if len(candidate) > remaining:
                        break
                    paragraph = candidate
                if not paragraph:
                    break
            kept.append(paragraph)
            used += len(paragraph) + (2 if len(kept) > 1 else 0)
        return "\n\n".join(kept)

    def _knowledge_response(self, query: str) -> str:
        hits = self.knowledge.search(query, top_k=5)
        supported = [hit for hit in hits if hit.get("score", 0) >= 0.15 and hit.get("overlap", 0) >= 0.45]
        if supported:
            sections = []
            displayed_hits = []
            for hit in supported[:3]:
                excerpt = self._reference_excerpt(hit["excerpt"])
                if not excerpt:
                    continue
                displayed_hits.append(hit)
                heading = hit["title"]
                if hit.get("section") and hit["section"] != heading:
                    heading = f"{heading} — {hit['section']}"
                sections.append(f"### {heading}\n\n{excerpt}")
            sources = []
            seen_sources = set()
            for hit in displayed_hits:
                source_key = (hit["source"], hit["source_sha256"])
                if source_key in seen_sources:
                    continue
                seen_sources.add(source_key)
                sources.append(f"Source: {hit['source']} (SHA-256: {hit['source_sha256'][:12]})")
            return (
                "Here are the most relevant references in Kezlo's offline library:\n\n"
                + "\n\n".join(sections)
                + "\n\nLocal sources:\n"
                + "\n".join(sources)
                + "\n\nThese excerpts are reference material, not a complete or independently verified answer."
            )

        lines = [
            "I couldn't find a sufficiently relevant, verified answer in Kezlo's offline knowledge library yet.",
            "Kezlo's small from-scratch language model is still experimental, so I won't fill the gap with a guess.",
        ]
        if hits:
            lines.append("Closest local references (not confirmed answers):")
            for hit in hits[:3]:
                section = f" / {hit['section']}" if hit.get("section") else ""
                lines.append(f"- {hit['source']} — {hit['title']}{section}")
        lines.append(
            "Add trusted material under `knowledge/imports/` or `custom_texts/`, then reindex. "
            "To include it in model training too, run `python train_all.py --profile laptop`."
        )
        return "\n".join(lines)

    def stream(self, prompt: str, max_tokens: int = 320, temperature: float = 0.45,
               top_k: int = 24, top_p: float = 0.9, stop_seqs=None,
               force_code: bool = False) -> Iterator[str]:
        latest = self._latest_user_message(prompt)
        code_mode = self.is_code_request(latest, force_code)
        if code_mode:
            match = self.code_recipes.best_match(latest)
            if match:
                answer = match["answer"]
            else:
                hits = self.knowledge.search(latest, top_k=3)
                lines = [
                    "I don't have a sufficiently close, verified offline code example for this exact request yet.",
                    "I won't invent code that may be incorrect. Here are the closest local references:",
                ]
                for hit in hits:
                    excerpt = re.sub(r"\s+", " ", hit["excerpt"]).strip()
                    lines.append(f"- {hit['source']} — {hit['title']}: {excerpt[:360]}")
                lines.extend([
                    "To teach Kezlo this task, add a verified example to `knowledge/training_examples.jsonl` "
                    "or add reference material under `knowledge/imports/`, then rebuild the local index and retrain.",
                    "Kezlo is an early small model; this offline prototype is not yet comparable to a large coding assistant.",
                ])
                answer = "\n".join(lines)
            return (answer[index:index + 48] for index in range(0, len(answer), 48))

        fixed = self._fixed_response(latest)
        answer = fixed if fixed is not None else self._knowledge_response(latest)
        return (answer[index:index + 48] for index in range(0, len(answer), 48))

    def complete(self, prompt: str, max_tokens: int = 320, temperature: float = 0.45,
                 top_k: int = 24, top_p: float = 0.9, stop_seqs=None,
                 force_code: bool = False) -> dict:
        chunks = list(self.stream(
            prompt, max_tokens, temperature, top_k, top_p, stop_seqs, force_code
        ))
        return {"text": "".join(chunks), "model": "kezlo-local", "api": self.name}


from .client import KezloClient, KezloClientError, KezloClient, KezloClientError


__all__ = ["KezloAPI", "KezloClient", "KezloClientError", "KezloAPI", "KezloClient", "KezloClientError"]


KezloAPI = KezloAPI
