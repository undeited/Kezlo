import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from kezloapi import KezloAPI
from kezloapi.code_recipes import CodeRecipeLibrary
from knowledge_base import KnowledgeBase


class FakeRuntime:
    def __init__(self):
        self.model = SimpleNamespace(block_size=512)
        self.is_bpe = False
        self.architecture = "test-model"
        self.tokenizer_mode = "test"
        self.device = "cpu"

    def stream_tokens(self, prompt, max_tokens, temperature, top_k, top_p, stop_seqs):
        yield "local response"


class KnowledgeBaseTests(unittest.TestCase):
    def test_retrieves_relevant_python_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "knowledge"
            root.mkdir()
            (root / "python.md").write_text(
                "# Python async\n\nUse async and await with asyncio for asynchronous I/O.\n",
                encoding="utf-8",
            )
            kb = KnowledgeBase(root)
            result = kb.search("Python asyncio await", top_k=3)
            self.assertTrue(result)
            self.assertEqual(result[0]["source"], "python.md")
            self.assertIn("async", result[0]["excerpt"])

    def test_skips_hidden_and_vendor_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "knowledge"
            root.mkdir()
            (root / ".secret.md").write_text("private token secret", encoding="utf-8")
            vendor = root / "node_modules" / "pkg"
            vendor.mkdir(parents=True)
            (vendor / "index.js").write_text("vendor code", encoding="utf-8")
            (root / "visible.md").write_text("Visible algorithm notes", encoding="utf-8")
            kb = KnowledgeBase(root)
            all_sources = {item["source"] for item in kb.search("secret vendor algorithm", top_k=10)}
            self.assertNotIn(".secret.md", all_sources)
            self.assertNotIn("node_modules/pkg/index.js", all_sources)


class CodeRecipeTests(unittest.TestCase):
    def test_finds_a_matching_local_python_recipe(self):
        project = Path(__file__).resolve().parents[1]
        library = CodeRecipeLibrary(project / "knowledge" / "training_examples.jsonl")
        match = library.best_match("Write a Python binary search function for a sorted list")
        self.assertIsNotNone(match)
        self.assertIn("binary_search", match["answer"])

    def test_rejects_ambiguous_or_unrelated_recipe_match(self):
        project = Path(__file__).resolve().parents[1]
        library = CodeRecipeLibrary(project / "knowledge" / "training_examples.jsonl")
        self.assertIsNone(library.best_match("Create a Python Flask API endpoint"))
        self.assertIsNone(library.best_match("Write a SQL query to find duplicate rows"))

    def test_finds_local_html_form_recipe(self):
        project = Path(__file__).resolve().parents[1]
        library = CodeRecipeLibrary(project / "knowledge" / "training_examples.jsonl")
        match = library.best_match("Create an HTML form with CSS")
        self.assertIsNotNone(match)
        self.assertIn('<form', match["answer"])


class KezloAPITests(unittest.TestCase):
    def test_recognizes_programming_requests(self):
        self.assertTrue(KezloAPI.is_code_request("Write a Python function"))
        self.assertTrue(KezloAPI.is_code_request("show me SQL code"))
        self.assertTrue(KezloAPI.is_code_request("Create a COBOL program that prints a greeting"))
        self.assertTrue(KezloAPI.is_code_request("Generate a Brainfuck script that prints a character"))
        self.assertTrue(KezloAPI.is_code_request("Explain this custom DSL source code"))
        self.assertFalse(KezloAPI.is_code_request("What is Python?"))
        self.assertFalse(KezloAPI.is_code_request("What caused the Renaissance?"))

    def test_builds_local_knowledge_context_for_code_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            knowledge = root / "knowledge"
            knowledge.mkdir()
            (knowledge / "python.md").write_text(
                "# Python functions\n\nA function uses def and can have type annotations.\n",
                encoding="utf-8",
            )
            api = KezloAPI(FakeRuntime(), root)
            prompt, hits = api.prepare_prompt(
                "System: previous\nUser: Write a Python function with type hints.\nKezlo:",
                force_code=True,
            )
            self.assertIn("locally trained programming assistant", prompt)
            self.assertIn("User: Write a Python function", prompt)
            self.assertTrue(hits)
            self.assertIn("python.md", prompt)

    def test_local_completion_handles_greeting_without_external_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "knowledge").mkdir()
            api = KezloAPI(FakeRuntime(), root)
            result = api.complete("User: Hi Kezlo!\nKezlo:")
            self.assertIn("local-first assistant", result["text"])
            self.assertEqual(result["api"], "KezloAPI")

    def test_short_test_prompt_returns_acknowledgement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            knowledge = root / "knowledge"
            knowledge.mkdir()
            (knowledge / "testing-debugging.txt").write_text(
                "Software Testing and Debugging\n\nUnit tests isolate a function.",
                encoding="utf-8",
            )
            api = KezloAPI(FakeRuntime(), root)
            result = api.complete("User: test\nKezlo:")
            self.assertEqual(
                result["text"],
                "Test received. Kezlo is responding and ready for your next prompt.",
            )
            self.assertNotIn("offline knowledge library", result["text"])

    def test_generic_knowledge_retrieval_excludes_training_examples_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "knowledge"
            root.mkdir()
            (root / "training_examples.jsonl").write_text(
                '{"messages":[{"role":"user","content":"Write a unit test"},{"role":"assistant","content":"```python\\npass\\n```"}]}\n',
                encoding="utf-8",
            )
            kb = KnowledgeBase(root)
            results = kb.search("unit test", top_k=10)
            self.assertNotIn("training_examples.jsonl", {item["source"] for item in results})

    def test_reference_excerpt_does_not_return_partial_code(self):
        excerpt = KezloAPI._reference_excerpt(
            "Testing levels\nUnit tests isolate a function.\n\n"
            "Python unittest example\nimport unittest\n\n"
            "def test_example():\n    with self.assertRaises(ValueError):\n        run()"
        )
        self.assertIn("Unit tests isolate a function.", excerpt)
        self.assertNotIn("import unittest", excerpt)
        self.assertNotIn("assertRaises", excerpt)

    def test_general_answer_retrieves_local_source_excerpt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            knowledge = root / "knowledge"
            knowledge.mkdir()
            (knowledge / "science.md").write_text(
                "# Photosynthesis\n\nPhotosynthesis uses light energy, carbon dioxide, and water to produce sugars and oxygen.\n",
                encoding="utf-8",
            )
            api = KezloAPI(FakeRuntime(), root)
            result = api.complete("User: What is photosynthesis?\nKezlo:")
            self.assertIn("Photosynthesis uses light energy", result["text"])
            self.assertIn("Source: science.md", result["text"])

    def test_unknown_general_question_does_not_guess(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "knowledge").mkdir()
            api = KezloAPI(FakeRuntime(), root)
            result = api.complete("User: Who was the first emperor of Rome?\nKezlo:")
            self.assertIn("couldn't find a sufficiently relevant", result["text"])

    def test_unknown_code_request_does_not_fabricate_a_snippet(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "knowledge").mkdir()
            (root / "knowledge" / "web.md").write_text(
                "# Web server\n\nA Flask route maps an HTTP path to a Python function.\n",
                encoding="utf-8",
            )
            api = KezloAPI(FakeRuntime(), root)
            result = api.complete("User: Create a Python Flask API endpoint\nKezlo:", force_code=True)
            self.assertIn("don't have a sufficiently close", result["text"])
            self.assertIn("web.md", result["text"])


if __name__ == "__main__":
    unittest.main()
