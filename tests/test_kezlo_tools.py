import json
import os
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch

from kezloapi.tools import KezloTools, ToolError


class KezloToolsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace_env = patch.dict(os.environ, {"KEZLO_WORKSPACE_DIR": str(Path(self.tmp.name) / "workspaces")})
        self.workspace_env.start()
        self.tools = KezloTools(Path(self.tmp.name))
        self.workspace_id = "6db81326-774e-4a75-9365-4ca579a7f1c0"

    def tearDown(self):
        self.workspace_env.stop()
        self.tmp.cleanup()

    def local_runner_env(self, **extra):
        values = {
            "KEZLO_ENABLE_LOCAL_RUNNER": "1",
            "KEZLO_ENABLE_COMMAND_RUNNER": "0",
            "KEZLO_PUBLIC_BIND": "0",
            "VERCEL": "",
            "AWS_LAMBDA_FUNCTION_NAME": "",
        }
        values.update(extra)
        return patch.dict(os.environ, values, clear=False)

    def test_create_multiple_project_files_in_workspace(self):
        result = self.tools.create_files(self.workspace_id, [
            {"path": "src/main.py", "content": "print('hello')\n"},
            {"path": "README.md", "content": "# Project\n"},
        ])
        workspace = self.tools.workspace_root / self.workspace_id
        self.assertEqual(result["file_count"], 2)
        self.assertEqual((workspace / "src" / "main.py").read_text(), "print('hello')\n")
        self.assertEqual(self.tools.list_files(self.workspace_id)["file_count"], 2)

    def test_create_files_rejects_path_traversal_and_hidden_paths(self):
        for unsafe in ("../escape.py", ".secret", "src/../escape.py", "/tmp/escape.py"):
            with self.subTest(path=unsafe), self.assertRaises(ToolError):
                self.tools.create_files(self.workspace_id, [{"path": unsafe, "content": "x"}])

    def test_create_files_caps_file_count_and_size(self):
        with self.assertRaises(ToolError):
            self.tools.create_files(self.workspace_id, [{"path": f"f{i}.txt", "content": "x"} for i in range(21)])
        with self.assertRaises(ToolError):
            self.tools.create_files(self.workspace_id, [{"path": "large.txt", "content": "x" * 100_001}])

    def test_plan_returns_visible_task_steps_not_private_reasoning(self):
        result = self.tools.plan("Debug a Python error in my project")
        self.assertEqual(result["title"], "Debugging plan")
        self.assertGreaterEqual(len(result["steps"]), 4)
        self.assertIn("not private internal reasoning", result["note"])
        self.assertIn("Run relevant checks", result["markdown"])

    def test_plan_requires_nonempty_task(self):
        with self.assertRaises(ToolError):
            self.tools.plan("  ")

    def test_python_debugger_checks_syntax_and_saves_to_workspace(self):
        result = self.tools.debug_code(
            "def greet(name):\n    return f'Hello {name}'\n",
            "python", self.workspace_id,
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["saved"])
        self.assertTrue((self.tools.workspace_root / self.workspace_id / "main.py").exists())

    def test_python_debugger_reports_syntax_error_line(self):
        result = self.tools.debug_code("def broken(:\n    pass\n", "python", self.workspace_id)
        self.assertFalse(result["ok"])
        self.assertEqual(result["diagnostics"][0]["severity"], "error")
        self.assertEqual(result["diagnostics"][0]["line"], 1)

    def test_json_debugger_reports_invalid_json(self):
        result = self.tools.debug_code('{"name": }', "json", self.workspace_id)
        self.assertFalse(result["ok"])
        self.assertIn("Expecting value", result["diagnostics"][0]["message"])

    def test_css_debugger_reports_unmatched_brace(self):
        result = self.tools.debug_code(".card { color: red;", "css", self.workspace_id)
        self.assertFalse(result["ok"])
        self.assertTrue(any("matching closing brace" in item["message"] for item in result["diagnostics"]))

    def test_debugger_rejects_path_traversal_filename(self):
        with self.assertRaises(ToolError):
            self.tools.debug_code("print('x')", "python", self.workspace_id, "../escape.py")

    def test_debugger_rejects_invalid_workspace_identifier(self):
        with self.assertRaises(ToolError):
            self.tools.debug_code("print('x')", "python", "../../etc")

    def test_debugger_caps_code_size(self):
        with self.assertRaises(ToolError) as context:
            self.tools.debug_code("x" * 100_001, "python", self.workspace_id)
        self.assertEqual(context.exception.status, 413)

    def test_debug_call_never_executes_directly_even_if_legacy_run_flag_is_true(self):
        result = self.tools.debug_code("print('no run')", "python", self.workspace_id, run=True)
        self.assertIsNone(result["execution"])

    def test_local_execution_is_disabled_by_default(self):
        with patch.dict(os.environ, {
            "KEZLO_ENABLE_LOCAL_RUNNER": "0", "KEZLO_ENABLE_COMMAND_RUNNER": "0",
            "KEZLO_PUBLIC_BIND": "0", "VERCEL": "",
        }, clear=False):
            self.assertFalse(self.tools.status()["command_execution_enabled"])
            with self.assertRaises(ToolError) as context:
                self.tools.run_code("print('hi')", "python", self.workspace_id)
            self.assertEqual(context.exception.status, 403)

    def test_runner_disabled_when_server_is_publicly_bound(self):
        with self.local_runner_env(KEZLO_PUBLIC_BIND="1"):
            self.assertFalse(self.tools.status()["command_execution_enabled"])
            with self.assertRaises(ToolError) as context:
                self.tools.run_code("print('hi')", "python", self.workspace_id)
            self.assertEqual(context.exception.status, 403)

    def test_serverless_execution_is_disabled(self):
        with self.local_runner_env(VERCEL="1"):
            self.assertTrue(self.tools.status()["serverless"])
            with self.assertRaises(ToolError) as context:
                self.tools.run_code("print('hi')", "python", self.workspace_id)
            self.assertEqual(context.exception.status, 501)

    def test_python_code_runs_without_docker_using_direct_process(self):
        with self.local_runner_env():
            result = self.tools.run_code("print('local-ok')", "python", self.workspace_id)
        self.assertTrue(result["ok"])
        self.assertEqual(result["stdout"].strip(), "local-ok")
        self.assertEqual(result["runner"], "native-local")
        self.assertFalse(result["docker_required"])

    def test_runner_uses_no_shell(self):
        from kezloapi import tools as tools_module
        real_popen = tools_module.subprocess.Popen
        observed = []

        def wrapper(*args, **kwargs):
            observed.append(kwargs.get("shell"))
            return real_popen(*args, **kwargs)

        with self.local_runner_env(), patch("kezloapi.tools.subprocess.Popen", side_effect=wrapper):
            result = self.tools.run_code("print('safe-argv')", "python", self.workspace_id)
        self.assertTrue(result["ok"])
        self.assertTrue(observed)
        self.assertTrue(all(value is False for value in observed))

    def test_custom_profile_adds_an_additional_local_language(self):
        config_dir = Path(self.tmp.name) / "config"
        config_dir.mkdir(parents=True, exist_ok=True)
        (config_dir / "runtime_profiles.json").write_text(json.dumps({
            "toy-language": {"steps": [[sys.executable, "-I", "{file}"]]}
        }), encoding="utf-8")
        with self.local_runner_env():
            result = self.tools.run_code("print('custom-runtime')", "toy-language", self.workspace_id, "main.toy")
        self.assertTrue(result["ok"])
        self.assertEqual(result["stdout"].strip(), "custom-runtime")

    def test_builtin_profiles_cover_a_broad_set_of_languages(self):
        from kezloapi.tools import RUNTIME_PROFILES
        for language in ("python", "javascript", "rust", "csharp", "cobol", "zig", "fortran", "solidity", "verilog"):
            self.assertIn(language, RUNTIME_PROFILES)

    def test_missing_runtime_returns_configuration_help(self):
        with self.local_runner_env(), patch("kezloapi.tools.shutil.which", return_value=None):
            with self.assertRaises(ToolError) as context:
                self.tools.run_code("puts 'hello'", "ruby", self.workspace_id)
        self.assertIn("No compatible runtime", str(context.exception))


    def test_runner_caps_large_output(self):
        with self.local_runner_env():
            result = self.tools.run_code(
                "print('x' * 100000)", "python", self.workspace_id
            )
        self.assertTrue(result["output_truncated"])
        self.assertLessEqual(len(result["stdout"]), 12_000)

    def test_debugger_infers_language_from_filename(self):
        result = self.tools.debug_code(
            "IDENTIFICATION DIVISION.\nPROGRAM-ID. HELLO.",
            "text", self.workspace_id, "hello.cob"
        )
        self.assertEqual(result["language"], "cobol")

    def test_chat_ui_has_no_slash_command_triggers(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "index.html").read_text(encoding="utf-8")
        script = (root / "js" / "script.js").read_text(encoding="utf-8")
        self.assertNotRegex(html, r"(?<![A-Za-z0-9_])/think\b|(?<![A-Za-z0-9_])/debug\b|(?<![A-Za-z0-9_])/run\b")
        self.assertNotRegex(script, r"\^\s*/(?:think|debug|run)\b")

    def test_status_does_not_require_or_report_docker_as_a_prerequisite(self):
        with self.local_runner_env():
            status = self.tools.status()
        self.assertTrue(status["docker_required"] is False)
        self.assertTrue(status["local_only"])
        self.assertFalse(status["limits"]["network_isolation"])
        self.assertIn("not a secure sandbox", status["warning"].lower())


if __name__ == "__main__":
    unittest.main()
