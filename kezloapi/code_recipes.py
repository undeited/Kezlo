"""Local, curated code examples for reliable responses when the tiny model is unsure."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import json
import math
import re

from knowledge_base import KnowledgeBase


class CodeRecipeLibrary:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.rows: list[dict] = []
        self.df = Counter()
        self._load()

    def _load(self):
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                messages = row.get("messages") or []
                users = [str(m.get("content", "")).strip() for m in messages if m.get("role") == "user"]
                assistants = [str(m.get("content", "")).strip() for m in messages if m.get("role") == "assistant"]
                if not users or not assistants:
                    continue
                question = users[-1]
                answer = assistants[-1]
                terms = Counter(KnowledgeBase.tokenize(question))
                if not terms or not answer:
                    continue
                self.rows.append({
                    "question": question,
                    "answer": answer,
                    "terms": terms,
                    "length": sum(terms.values()),
                })
        for row in self.rows:
            self.df.update(row["terms"].keys())

    @staticmethod
    def _requested_language(query: str) -> str | None:
        patterns = {
            "python": r"\bpython\b", "javascript": r"\bjavascript|\bjs\b",
            "typescript": r"\btypescript|\bts\b", "swift": r"\bswift|swiftui\b",
            "java": r"\bjava\b", "csharp": r"\bc#|\bcsharp|\bc sharp\b",
            "rust": r"\brust\b", "go": r"\bgolang|\bgo language\b",
            "cpp": r"\bc\+\+|\bcpp\b", "sql": r"\bsql\b",
            "html": r"\bhtml\b", "css": r"\bcss\b",
        }
        text = query.lower()
        for language, pattern in patterns.items():
            if re.search(pattern, text):
                return language
        return None

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        query_terms = Counter(KnowledgeBase.tokenize(query))
        if not query_terms:
            return []
        n_docs = len(self.rows)
        scored = []
        for row in self.rows:
            score = 0.0
            for term, query_count in query_terms.items():
                tf = row["terms"].get(term, 0)
                if not tf:
                    continue
                df = self.df.get(term, 0)
                idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
                score += idf * (tf * 2.5 / (tf + 1.5)) * (1 + math.log(query_count))
            if score > 0:
                scored.append((score, row))
        scored.sort(key=lambda item: (-item[0], item[1]["question"]))
        results = []
        for score, row in scored[:max(1, min(int(top_k), 10))]:
            overlap = len(set(query_terms) & set(row["terms"])) / max(1, len(set(query_terms)))
            results.append({
                "question": row["question"],
                "answer": row["answer"],
                "score": round(score, 4),
                "overlap": round(overlap, 4),
            })
        return results

    def best_match(self, query: str) -> dict | None:
        results = self.search(query, top_k=4)
        if not results:
            return None
        requested = self._requested_language(query)
        best = results[0]
        # Reject vague/ambiguous matches instead of returning a merely related
        # snippet (for example, a customer-count query for a duplicate-row query).
        runner_up_score = results[1]["score"] if len(results) > 1 else 0.0
        if best["score"] < 3.0 or best["overlap"] < 0.48:
            return None
        if runner_up_score and best["score"] - runner_up_score < max(0.8, best["score"] * 0.12):
            return None

        # Do not give a Python example when the request explicitly requires Swift, etc.
        if requested:
            answer = best["answer"].lower()
            expected_fence = {
                "python": "```python", "javascript": "```javascript", "typescript": "```typescript",
                "swift": "```swift", "java": "```java", "csharp": "```csharp",
                "rust": "```rust", "go": "```go", "kotlin": "```kotlin",
                "ruby": "```ruby", "php": "```php", "bash": "```bash",
                "cpp": "```cpp", "sql": "```sql", "html": "```html", "css": "```css",
            }.get(requested)
            if expected_fence and expected_fence not in answer:
                return None
        return best
