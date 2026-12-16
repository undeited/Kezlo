"""Local planning, code diagnostics, and opt-in native code execution.

Execution is available only to a locally bound Kezlo server. It invokes an
installed language runtime directly (never through a shell) and requires an
explicit approval in the browser. This is NOT an OS security sandbox: executed
programs run with the permissions of the account that started Kezlo.
"""
from __future__ import annotations

import ast
import html.parser
import json
import os
import signal
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any

WORKSPACE_ID_RE = __import__("re").compile(r"^[a-f0-9-]{36}$", __import__("re").I)
SAFE_FILENAME_RE = __import__("re").compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")
MAX_CODE_BYTES = 100_000
MAX_OUTPUT_CHARS = 12_000
MAX_OUTPUT_BYTES = MAX_OUTPUT_CHARS * 4
MAX_WORKSPACE_FILES = 20
MAX_WORKSPACE_BYTES = 2 * 1024 * 1024
MAX_WORKSPACES = 100
MAX_RUNS_PER_MINUTE = 4
MAX_CONCURRENT_RUNS = 1
RUN_TIMEOUT_SECONDS = 10

# The runner is language-agnostic at the process layer. These profiles cover
# common installed toolchains; additional languages can be added in
# config/runtime_profiles.json without changing the application code.
RUNTIME_PROFILES: dict[str, dict[str, Any]] = {
    "python": {"extensions": [".py"], "steps": [["python3", "-I", "{file}"]], "alternates": [[["python", "-I", "{file}"]]]},
    "javascript": {"extensions": [".js", ".mjs", ".cjs"], "steps": [["node", "{file}"]]},
    "typescript": {"extensions": [".ts", ".tsx"], "steps": [["tsx", "{file}"]], "alternates": [[["bun", "run", "{file}"]], [["deno", "run", "--no-prompt", "--deny-all", "{file}"]]]},
    "ruby": {"extensions": [".rb"], "steps": [["ruby", "{file}"]]},
    "php": {"extensions": [".php"], "steps": [["php", "{file}"]]},
    "perl": {"extensions": [".pl", ".pm"], "steps": [["perl", "{file}"]]},
    "lua": {"extensions": [".lua"], "steps": [["lua", "{file}"]], "alternates": [[ ["lua5.4", "{file}"] ], [ ["lua5.3", "{file}"] ]]},
    "r": {"extensions": [".r", ".R"], "steps": [["Rscript", "{file}"]]},
    "julia": {"extensions": [".jl"], "steps": [["julia", "--startup-file=no", "{file}"]]},
    "go": {"extensions": [".go"], "steps": [["go", "run", "{file}"]]},
    "rust": {"extensions": [".rs"], "steps": [["rustc", "{file}", "-o", "{output}"], ["{output}"]]},
    "c": {"extensions": [".c"], "steps": [["cc", "{file}", "-o", "{output}"], ["{output}"]], "alternates": [[ ["gcc", "{file}", "-o", "{output}"], ["{output}"] ]]},
    "cpp": {"extensions": [".cc", ".cpp", ".cxx", ".c++"], "steps": [["c++", "{file}", "-std=c++17", "-o", "{output}"], ["{output}"]], "alternates": [[ ["g++", "{file}", "-std=c++17", "-o", "{output}"], ["{output}"] ]]},
    "java": {"extensions": [".java"], "steps": [["javac", "-d", "{workspace}", "{file}"], ["java", "-cp", "{workspace}", "{class_name}"]]},
    "swift": {"extensions": [".swift"], "steps": [["swift", "{file}"]]},
    "kotlin": {"extensions": [".kt", ".kts"], "steps": [["kotlin", "{file}"]], "alternates": [[ ["kotlinc", "{file}", "-include-runtime", "-d", "{output}"], ["java", "-jar", "{output}"] ]]},
    "dart": {"extensions": [".dart"], "steps": [["dart", "run", "{file}"]]},
    "deno": {"extensions": [".ts", ".tsx", ".js"], "steps": [["deno", "run", "--no-prompt", "--deny-all", "{file}"]]},
    "elixir": {"extensions": [".ex", ".exs"], "steps": [["elixir", "{file}"]]},
    "scala": {"extensions": [".scala"], "steps": [["scala", "{file}"]]},
    "haskell": {"extensions": [".hs"], "steps": [["runghc", "{file}"]]},
    "groovy": {"extensions": [".groovy"], "steps": [["groovy", "{file}"]]},
    "ocaml": {"extensions": [".ml"], "steps": [["ocaml", "{file}"]]},
    "powershell": {"extensions": [".ps1"], "steps": [["pwsh", "-NoProfile", "-NonInteractive", "-File", "{file}"]], "alternates": [[["powershell", "-NoProfile", "-NonInteractive", "-File", "{file}"]]]},
    "fortran": {"extensions": [".f", ".f90", ".f95"], "steps": [["gfortran", "{file}", "-o", "{output}"], ["{output}"]]},
    "csharp": {"extensions": [".cs"], "steps": [["dotnet", "script", "{file}"]], "alternates": [[["csi", "{file}"]], [["csc", "{file}", "/out:{output}"], ["{output}"]], [["mcs", "-out:{output}", "{file}"], ["{output}"]]]},
    "objective-c": {"extensions": [".m", ".mm"], "steps": [["clang", "{file}", "-o", "{output}"], ["{output}"]]},
    "cobol": {"extensions": [".cob", ".cbl"], "steps": [["cobc", "-x", "-o", "{output}", "{file}"], ["{output}"]]},
    "pascal": {"extensions": [".pas", ".pp"], "steps": [["fpc", "-o{output}", "{file}"], ["{output}"]]},
    "zig": {"extensions": [".zig"], "steps": [["zig", "run", "{file}"]]},
    "nim": {"extensions": [".nim"], "steps": [["nim", "r", "--hints:off", "{file}"]]},
    "crystal": {"extensions": [".cr"], "steps": [["crystal", "run", "{file}"]]},
    "d": {"extensions": [".d"], "steps": [["dmd", "-of{output}", "{file}"], ["{output}"]], "alternates": [[["ldc2", "-of={output}", "{file}"], ["{output}"]]]},
    "fsharp": {"extensions": [".fsx"], "steps": [["dotnet", "fsi", "{file}"]]},
    "lisp": {"extensions": [".lisp", ".lsp", ".cl"], "steps": [["sbcl", "--script", "{file}"]]},
    "clojure": {"extensions": [".clj", ".cljs"], "steps": [["clojure", "{file}"]]},
    "erlang": {"extensions": [".erl"], "steps": [["escript", "{file}"]]},
    "scheme": {"extensions": [".scm", ".ss"], "steps": [["guile", "{file}"],], "alternates": [[["racket", "{file}"]]]},
    "prolog": {"extensions": [".plg", ".pro"], "steps": [["swipl", "-q", "-s", "{file}", "-g", "main", "-t", "halt"]]},
    "objective-c++": {"extensions": [".mm"], "steps": [["clang++", "{file}", "-o", "{output}"], ["{output}"]]},
    "ada": {"extensions": [".adb", ".ads"], "steps": [["gnatmake", "-o", "{output}", "{file}"], ["{output}"]]},
    "basic": {"extensions": [".bas"], "steps": [["fbc", "{file}", "-x", "{output}"], ["{output}"]]},
    "forth": {"extensions": [".fs"], "steps": [["gforth", "{file}"]]},
    "tcl": {"extensions": [".tcl"], "steps": [["tclsh", "{file}"]]},
    "matlab": {"extensions": [".m"], "steps": [["octave", "--quiet", "--no-gui", "{file}"]]},
    "verilog": {"extensions": [".v", ".sv"], "steps": [["iverilog", "-g2012", "-o", "{output}", "{file}"], ["vvp", "{output}"]]},
    "solidity": {"extensions": [".sol"], "steps": [["solc", "--bin", "--output-dir", "{workspace}", "{file}"]]},
}

DEFAULT_FILENAMES = {
    "python": "main.py", "py": "main.py", "javascript": "main.js", "js": "main.js",
    "typescript": "main.ts", "ts": "main.ts", "tsx": "main.tsx", "ruby": "main.rb",
    "php": "main.php", "perl": "main.pl", "lua": "main.lua", "r": "main.R",
    "csharp": "Program.cs", "objective-c": "main.m", "cobol": "main.cob", "pascal": "main.pas",
    "zig": "main.zig", "nim": "main.nim", "crystal": "main.cr", "d": "main.d",
    "fsharp": "main.fsx", "lisp": "main.lisp", "clojure": "main.clj", "erlang": "main.erl",
    "scheme": "main.scm", "prolog": "main.pro", "ada": "main.adb", "basic": "main.bas",
    "forth": "main.fs", "tcl": "main.tcl", "matlab": "main.m", "verilog": "main.v", "solidity": "main.sol",
    "objective-c++": "main.mm",
    "julia": "main.jl", "go": "main.go", "rust": "main.rs", "c": "main.c",
    "cpp": "main.cpp", "c++": "main.cpp", "java": "Main.java", "swift": "main.swift",
    "kotlin": "main.kt", "dart": "main.dart", "json": "data.json", "html": "index.html",
    "css": "styles.css", "sql": "query.sql",
}

LANGUAGE_ALIASES = {
    "py": "python", "python3": "python", "js": "javascript", "node": "javascript",
    "mjs": "javascript", "cjs": "javascript", "ts": "typescript", "tsx": "typescript",
    "c++": "cpp", "cc": "cpp", "cxx": "cpp", "golang": "go", "rs": "rust",
    "cs": "csharp", "c#": "csharp", "rb": "ruby", "sh": "shell", "bash": "shell",
    "ps1": "powershell", "kt": "kotlin", "ex": "elixir", "exs": "elixir",
    "cs": "csharp", "fsx": "fsharp", "m": "objective-c", "mm": "objective-c",
    "cob": "cobol", "cbl": "cobol", "pas": "pascal", "pp": "pascal",
    "zig": "zig", "nim": "nim", "cr": "crystal", "d": "d", "lisp": "lisp",
    "lsp": "lisp", "cl": "lisp", "clj": "clojure", "erl": "erlang",
    "scm": "scheme", "ss": "scheme", "pro": "prolog", "plg": "prolog",
    "adb": "ada", "ads": "ada", "bas": "basic", "fs": "forth", "tcl": "tcl",
    "v": "verilog", "sv": "verilog", "sol": "solidity", "objc": "objective-c", "objcpp": "objective-c++",
    "matlab": "matlab", "m": "objective-c",
}


EXTENSION_LANGUAGES = {
    ".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".rb": "ruby", ".php": "php",
    ".pl": "perl", ".lua": "lua", ".r": "r", ".jl": "julia", ".go": "go",
    ".rs": "rust", ".c": "c", ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp",
    ".java": "java", ".swift": "swift", ".kt": "kotlin", ".kts": "kotlin",
    ".dart": "dart", ".ex": "elixir", ".exs": "elixir", ".scala": "scala",
    ".hs": "haskell", ".groovy": "groovy", ".ml": "ocaml", ".ps1": "powershell",
    ".f": "fortran", ".f90": "fortran", ".f95": "fortran", ".json": "json",
    ".cs": "csharp", ".m": "objective-c", ".mm": "objective-c", ".cob": "cobol", ".cbl": "cobol",
    ".pas": "pascal", ".pp": "pascal", ".zig": "zig", ".nim": "nim", ".cr": "crystal", ".d": "d",
    ".fsx": "fsharp", ".lisp": "lisp", ".lsp": "lisp", ".cl": "lisp", ".clj": "clojure",
    ".erl": "erlang", ".scm": "scheme", ".ss": "scheme", ".pro": "prolog", ".plg": "prolog",
    ".adb": "ada", ".ads": "ada", ".bas": "basic", ".fs": "forth", ".tcl": "tcl",
    ".v": "verilog", ".sv": "verilog", ".sol": "solidity",
    ".html": "html", ".htm": "html", ".css": "css", ".sql": "sql",
}


class ToolError(RuntimeError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _env_true(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class KezloTools:
    """Tool layer used internally by the Kezlo browser client and KezloAPI."""

    def __init__(self, project_root: Path):
        self.project_root = Path(project_root).resolve()
        default_workspace = self.project_root / "data" / "workspaces"
        self.workspace_root = Path(os.environ.get("KEZLO_WORKSPACE_DIR", default_workspace)).resolve()
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        try:
            self.workspace_root.chmod(0o700)
        except OSError:
            pass
        self._run_lock = threading.Lock()
        self._active_runs = 0
        self._run_history: dict[str, list[float]] = {}

    @staticmethod
    def plan(task: str) -> dict[str, Any]:
        task = str(task or "").strip()
        if not task:
            raise ToolError("Add a task so Kezlo can make a plan.")
        if len(task) > 8_000:
            raise ToolError("The task description is too long.")
        text = task.casefold()
        if any(word in text for word in ("debug", "bug", "error", "traceback", "fix")):
            title = "Debugging plan"
            steps = [
                "Reproduce the problem and identify the expected behavior.",
                "Inspect the relevant source, error message, and inputs.",
                "Check syntax, control flow, edge cases, and likely causes.",
                "Make the smallest targeted correction.",
                "Run relevant checks and summarize what passed or remains unresolved.",
            ]
        elif any(word in text for word in ("deploy", "render", "vercel", "hosting", "host")):
            title = "Deployment plan"
            steps = [
                "Identify the hosting platform, runtime, and required configuration.",
                "Check the entry point, routes, and build dependencies.",
                "Prepare deployment settings and safe secret handling.",
                "Verify health checks, static assets, and API routes.",
                "Document deployment steps and platform-specific limitations.",
            ]
        elif any(word in text for word in ("build", "create", "make", "implement", "write", "develop")):
            title = "Implementation plan"
            steps = [
                "Translate the request into concrete requirements and constraints.",
                "Inspect the relevant project files and existing architecture.",
                "Choose a small implementation that fits the project.",
                "Implement it with validation and error handling.",
                "Run focused checks and report files changed and remaining gaps.",
            ]
        else:
            title = "Task plan"
            steps = [
                "Restate the goal and identify its important constraints.",
                "Gather the relevant code or reference material.",
                "Break the work into small, verifiable actions.",
                "Complete the actions in dependency order.",
                "Check the result and report any uncertainty.",
            ]
        markdown = "## " + title + "\n\n" + "\n".join(
            f"{i}. {step}" for i, step in enumerate(steps, 1)
        )
        return {
            "ok": True, "title": title, "task": task, "steps": steps,
            "note": "This is a concise action plan, not private internal reasoning.",
            "markdown": markdown,
        }

    def _workspace(self, workspace_id: str) -> Path:
        import re
        workspace_id = str(workspace_id or "")
        if not WORKSPACE_ID_RE.fullmatch(workspace_id):
            raise ToolError("Invalid workspace ID. Refresh Kezlo and try again.")
        if self.workspace_root.is_symlink():
            raise ToolError("The workspace directory cannot be a symbolic link.", 500)
        root = self.workspace_root.resolve()
        workspace = root / workspace_id
        if not workspace.exists():
            now = time.time()
            existing = [p for p in root.iterdir() if p.is_dir() and not p.is_symlink()]
            for old in existing:
                try:
                    if now - old.stat().st_mtime > 7 * 24 * 60 * 60:
                        shutil.rmtree(old, ignore_errors=True)
                except OSError:
                    pass
            existing = [p for p in root.iterdir() if p.is_dir() and not p.is_symlink()]
            if len(existing) >= MAX_WORKSPACES:
                raise ToolError("The temporary workspace limit has been reached. Try again later.", 429)
        if workspace.exists() and workspace.is_symlink():
            raise ToolError("The workspace cannot be a symbolic link.")
        resolved = workspace.resolve()
        if resolved.parent != root:
            raise ToolError("The requested workspace is outside the workspace area.")
        resolved.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            resolved.chmod(0o700)
        except OSError:
            pass
        return resolved

    @staticmethod
    def _validate_filename(filename: str, language: str) -> str:
        filename = str(filename or "").strip() or DEFAULT_FILENAMES.get(language, "snippet.txt")
        if not SAFE_FILENAME_RE.fullmatch(filename) or filename in {".", ".."} or filename.startswith("."):
            raise ToolError("Use a simple filename without folders or path traversal.")
        return filename

    @staticmethod
    def _validate_relative_file_path(value: str) -> str:
        from pathlib import PurePosixPath
        raw = str(value or "").strip().replace("\\", "/")
        path = PurePosixPath(raw)
        if not raw or path.is_absolute() or len(raw) > 180:
            raise ToolError("Use a relative project file path (for example src/main.py).")
        parts = path.parts
        if not parts or any(part in {"", ".", ".."} or part.startswith(".") for part in parts):
            raise ToolError("Hidden folders and path traversal are not allowed in generated project files.")
        if any(not SAFE_FILENAME_RE.fullmatch(part) for part in parts):
            raise ToolError("Project paths may contain only letters, numbers, dots, underscores, and hyphens.")
        return "/".join(parts)

    def create_files(self, workspace_id: str, files: list[dict[str, Any]]) -> dict[str, Any]:
        """Create/update several files inside the current Kezlo workspace only."""
        if not isinstance(files, list) or not files or len(files) > MAX_WORKSPACE_FILES:
            raise ToolError(f"Provide between 1 and {MAX_WORKSPACE_FILES} project files.")
        workspace = self._workspace(workspace_id)
        normalized: list[tuple[str, str]] = []
        seen: set[str] = set()
        total_bytes = 0
        for item in files:
            if not isinstance(item, dict):
                raise ToolError("Each file must be an object with path and content fields.")
            relative_path = self._validate_relative_file_path(item.get("path", ""))
            content = item.get("content")
            if not isinstance(content, str):
                raise ToolError(f"File content for {relative_path} must be text.")
            encoded_size = len(content.encode("utf-8"))
            if encoded_size > MAX_CODE_BYTES:
                raise ToolError(f"File {relative_path} exceeds the 100 KB per-file limit.", 413)
            if relative_path in seen:
                raise ToolError(f"Duplicate project file path: {relative_path}.")
            seen.add(relative_path)
            total_bytes += encoded_size
            normalized.append((relative_path, content))
        if total_bytes > MAX_WORKSPACE_BYTES:
            raise ToolError("The combined project files exceed the 2 MB workspace limit.", 413)

        # Account for already-existing files not being overwritten.
        existing_files = [p for p in workspace.rglob("*") if p.is_file() and not p.is_symlink()]
        new_paths = 0
        for relative_path, _content in normalized:
            target = workspace.joinpath(*relative_path.split("/"))
            if target.exists() and target.is_symlink():
                raise ToolError(f"Kezlo will not overwrite a symbolic link: {relative_path}.")
            if not target.exists():
                new_paths += 1
            parent = target.parent
            parent.mkdir(parents=True, exist_ok=True)
            resolved_parent = parent.resolve()
            if workspace.resolve() not in (resolved_parent, *resolved_parent.parents):
                raise ToolError("A project file resolved outside the workspace.")
            current = workspace
            for part in relative_path.split("/")[:-1]:
                current = current / part
                if current.is_symlink():
                    raise ToolError("Symbolic links are not allowed in generated project paths.")
        if len(existing_files) + new_paths > MAX_WORKSPACE_FILES:
            raise ToolError(f"A workspace can contain at most {MAX_WORKSPACE_FILES} files.", 413)
        existing_bytes = sum(p.stat().st_size for p in existing_files if p not in [workspace.joinpath(*path.split("/")) for path, _ in normalized])
        if existing_bytes + total_bytes > MAX_WORKSPACE_BYTES:
            raise ToolError("The total workspace size cannot exceed 2 MB.", 413)

        created = []
        for relative_path, content in normalized:
            target = workspace.joinpath(*relative_path.split("/"))
            target.write_text(content, encoding="utf-8", newline="\n")
            created.append({"path": relative_path, "bytes": len(content.encode("utf-8"))})
        return {
            "ok": True,
            "workspace_id": workspace_id,
            "created_files": created,
            "file_count": len(created),
            "workspace_directory": str(workspace),
            "note": "Files were created inside Kezlo's application workspace, not elsewhere on the computer.",
        }

    def list_files(self, workspace_id: str) -> dict[str, Any]:
        workspace = self._workspace(workspace_id)
        files = []
        for path in sorted(workspace.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(workspace).as_posix()
            if any(part.startswith(".") for part in Path(relative).parts):
                continue
            files.append({"path": relative, "bytes": path.stat().st_size})
        return {"workspace_id": workspace_id, "files": files, "file_count": len(files)}

    @staticmethod
    def _check_css(code: str) -> list[dict[str, Any]]:
        diagnostics: list[dict[str, Any]] = []
        stack: list[int] = []
        quote: str | None = None
        escaped = False
        comment = False
        index = 0
        while index < len(code):
            char = code[index]
            nxt = code[index + 1] if index + 1 < len(code) else ""
            if comment:
                if char == "*" and nxt == "/":
                    comment = False
                    index += 2
                    continue
                index += 1
                continue
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
                index += 1
                continue
            if char == "/" and nxt == "*":
                comment = True
                index += 2
                continue
            if char in {"'", '"'}:
                quote = char
            elif char == "{":
                stack.append(index)
            elif char == "}":
                if not stack:
                    diagnostics.append({"severity": "error", "line": code.count("\n", 0, index) + 1, "message": "Unexpected closing brace."})
                else:
                    stack.pop()
            index += 1
        if quote:
            diagnostics.append({"severity": "error", "line": code.count("\n") + 1, "message": "Unterminated string literal."})
        if comment:
            diagnostics.append({"severity": "warning", "line": code.count("\n") + 1, "message": "Unterminated block comment."})
        for pos in stack:
            diagnostics.append({"severity": "error", "line": code.count("\n", 0, pos) + 1, "message": "Opening brace has no matching closing brace."})
        return diagnostics

    @staticmethod
    def _check_html(code: str) -> list[dict[str, Any]]:
        class Parser(html.parser.HTMLParser):
            def __init__(self):
                super().__init__(convert_charrefs=True)
                self.errors: list[dict[str, Any]] = []
            def unknown_decl(self, data):
                self.errors.append({"severity": "warning", "line": self.getpos()[0], "message": f"Unrecognized declaration: {data[:80]}"})
        parser = Parser()
        try:
            parser.feed(code)
            parser.close()
        except Exception as exc:
            parser.errors.append({"severity": "error", "line": 1, "message": str(exc)})
        return parser.errors

    def _save_code(self, code: str, language: str, workspace_id: str, filename: str) -> tuple[Path, str]:
        code = str(code or "")
        language = str(language or "text").strip().lower()
        language = LANGUAGE_ALIASES.get(language, language)
        if language in {"", "text", "plain", "plaintext"} and filename:
            language = EXTENSION_LANGUAGES.get(Path(filename).suffix.lower(), language)
        if not code.strip():
            raise ToolError("Add the source code you want Kezlo to inspect.")
        if len(code.encode("utf-8")) > MAX_CODE_BYTES:
            raise ToolError("The code sample is too large. The maximum is 100 KB.", 413)
        workspace = self._workspace(workspace_id)
        filename = self._validate_filename(filename, language)
        target = workspace / filename
        if target.is_symlink() or (target.exists() and target.resolve().parent != workspace.resolve()):
            raise ToolError("Kezlo will not overwrite a link or a file outside the workspace.")
        existing = [p for p in workspace.iterdir() if p.is_file() and not p.is_symlink() and p != target]
        if not target.exists() and len(existing) >= MAX_WORKSPACE_FILES:
            raise ToolError(f"A workspace can contain at most {MAX_WORKSPACE_FILES} code files.", 413)
        existing_bytes = sum(p.stat().st_size for p in existing)
        if existing_bytes + len(code.encode("utf-8")) > MAX_WORKSPACE_BYTES:
            raise ToolError("The total code saved in one workspace cannot exceed 2 MB.", 413)
        target.write_text(code, encoding="utf-8")
        return target, language

    def debug_code(self, code: str, language: str, workspace_id: str, filename: str = "", run: bool = False, token: str = "") -> dict[str, Any]:
        target, normalized_language = self._save_code(code, language, workspace_id, filename)
        code = str(code)
        diagnostics: list[dict[str, Any]] = []
        if normalized_language == "python":
            try:
                ast.parse(code, filename=target.name)
            except SyntaxError as exc:
                diagnostics.append({"severity": "error", "line": exc.lineno or 1, "column": exc.offset or 1, "message": exc.msg})
        elif normalized_language == "javascript":
            node = shutil.which("node")
            if node:
                try:
                    check = subprocess.run([node, "--check", str(target)], cwd=str(target.parent), capture_output=True, text=True, timeout=5, check=False, shell=False)
                    if check.returncode:
                        diagnostics.append({"severity": "error", "line": None, "message": (check.stderr or check.stdout or "JavaScript syntax check failed.")[:2000]})
                except subprocess.TimeoutExpired:
                    diagnostics.append({"severity": "warning", "line": None, "message": "Node.js syntax checking timed out."})
            else:
                diagnostics.append({"severity": "warning", "line": None, "message": "Node.js is not installed; JavaScript syntax was not checked."})
        elif normalized_language == "json":
            try:
                json.loads(code)
            except json.JSONDecodeError as exc:
                diagnostics.append({"severity": "error", "line": exc.lineno, "column": exc.colno, "message": exc.msg})
        elif normalized_language == "css":
            diagnostics.extend(self._check_css(code))
        elif normalized_language == "html":
            diagnostics.extend(self._check_html(code))
        elif normalized_language == "sql":
            if code.count("(") != code.count(")"):
                diagnostics.append({"severity": "error", "line": None, "message": "Unbalanced parentheses."})
            if code.count("'") % 2:
                diagnostics.append({"severity": "error", "line": None, "message": "Check SQL string literals; an odd number of single quotes was found."})
        else:
            diagnostics.append({"severity": "info", "line": None, "message": f"No built-in parser is installed for {normalized_language}. Kezlo can still review the code, and it can run it if a compatible local runtime profile is available."})
        errors = [item for item in diagnostics if item["severity"] == "error"]
        return {
            "ok": not errors, "filename": target.name, "language": normalized_language,
            "workspace_id": workspace_id, "saved": True, "diagnostics": diagnostics,
            "summary": f"Found {len(errors)} error(s) and {len(diagnostics) - len(errors)} other diagnostic(s)." if diagnostics else "No problems were found by the available syntax checker.",
            "execution": None,
            "execution_note": "Code execution is a separate, opt-in action and requires local approval.",
        }

    def _custom_profiles(self) -> dict[str, Any]:
        config = self.project_root / "config" / "runtime_profiles.json"
        try:
            parsed = json.loads(config.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def _profile_steps(self, language: str, filename: str, workspace: Path) -> tuple[list[list[str]], str | None]:
        profile = RUNTIME_PROFILES.get(language)
        custom = self._custom_profiles().get(language)
        values = {
            "file": str(workspace / filename),
            "workspace": str(workspace),
            "output": str(workspace / ("program.exe" if os.name == "nt" else "program")),
            "class_name": Path(filename).stem,
        }
        if custom:
            profile = custom
        if not profile:
            return [], None
        raw_steps = profile.get("steps")
        alternatives = profile.get("alternates", [])
        choices = ([raw_steps] if raw_steps else []) + (alternatives if isinstance(alternatives, list) else [])
        for candidate in choices:
            if not isinstance(candidate, list) or not candidate:
                continue
            expanded: list[list[str]] = []
            valid = True
            for command in candidate:
                if not isinstance(command, list) or not command or not all(isinstance(arg, str) for arg in command):
                    valid = False
                    break
                args = [arg.format(**values) for arg in command]
                executable = args[0]
                if command[0].startswith("{") and command[0].endswith("}"):
                    executable_path = executable
                else:
                    executable_path = shutil.which(executable)
                    if not executable_path:
                        valid = False
                        break
                args[0] = executable_path
                expanded.append(args)
            if valid:
                return expanded, None
        expected = []
        for candidate in choices:
            if isinstance(candidate, list) and candidate and isinstance(candidate[0], list) and candidate[0]:
                expected.append(str(candidate[0][0]))
        return [], f"No compatible runtime is installed for {language}. Install one of: {', '.join(expected) or 'a configured runtime'}; see config/runtime_profiles.json for custom languages."

    def status(self) -> dict[str, Any]:
        serverless = _env_true("VERCEL", False) or bool(os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
        public_bind = _env_true("KEZLO_PUBLIC_BIND", False)
        enabled = _env_true("KEZLO_ENABLE_LOCAL_RUNNER", False)
        runtimes = {}
        for language, profile in RUNTIME_PROFILES.items():
            candidates = ([profile.get("steps", [])] if profile.get("steps") else []) + profile.get("alternates", [])
            if any(
                isinstance(candidate, list) and candidate and isinstance(candidate[0], list)
                and candidate[0] and isinstance(candidate[0][0], str)
                and candidate[0][0].startswith("{") is False and shutil.which(candidate[0][0])
                for candidate in candidates
            ):
                runtimes[language] = True
        for language, custom in self._custom_profiles().items():
            first = custom.get("steps", []) if isinstance(custom, dict) else []
            if first and isinstance(first[0], list) and first[0] and isinstance(first[0][0], str):
                if first[0][0].startswith("{") or shutil.which(first[0][0]):
                    runtimes[language] = True
        if serverless:
            reason = "Code execution is disabled in serverless deployments. Use the local Kezlo app to run code on your computer."
        elif public_bind:
            reason = "The local runner is disabled on publicly reachable servers. Start Kezlo bound to 127.0.0.1 for local execution."
        elif not enabled:
            reason = "Local execution is off. Enable it with KEZLO_ENABLE_LOCAL_RUNNER=1 after reviewing the local-execution warning."
        else:
            reason = "Local runner ready. Supported runtimes depend on which compilers and interpreters are installed on this computer."
        return {
            "planning": True,
            "debugging": True,
            "command_execution_enabled": bool(enabled and not serverless and not public_bind),
            "local_only": True,
            "docker_required": False,
            "docker_available": bool(shutil.which("docker")),
            "serverless": serverless,
            "public_bind": public_bind,
            "available_runtimes": sorted(runtimes),
            "reason": reason,
            "warning": "This is not a secure sandbox. Approved programs run with the permissions of the account running Kezlo and may access files or networks available to that account. Only run code you understand and trust.",
            "limits": {"timeout_seconds": RUN_TIMEOUT_SECONDS, "max_code_bytes": MAX_CODE_BYTES, "network_isolation": False},
        }

    def _authorize_local_execution(self) -> None:
        status = self.status()
        if status["serverless"]:
            raise ToolError(status["reason"], 501)
        if status["public_bind"]:
            raise ToolError("For safety, local code execution only works when the server is bound to localhost.", 403)
        if not status["command_execution_enabled"]:
            raise ToolError(status["reason"], 403)

    def run_code(self, code: str, language: str, workspace_id: str, filename: str = "") -> dict[str, Any]:
        self._authorize_local_execution()
        target, normalized_language = self._save_code(code, language, workspace_id, filename)
        workspace = target.parent
        steps, profile_error = self._profile_steps(normalized_language, target.name, workspace)
        if profile_error:
            raise ToolError(profile_error, 501)
        now = time.monotonic()
        with self._run_lock:
            history = [t for t in self._run_history.get(workspace_id, []) if now - t < 60]
            if len(history) >= MAX_RUNS_PER_MINUTE:
                raise ToolError(f"Limit reached: at most {MAX_RUNS_PER_MINUTE} runs per workspace each minute.", 429)
            if self._active_runs >= MAX_CONCURRENT_RUNS:
                raise ToolError("A program is already running. Try again after it finishes.", 429)
            history.append(now)
            self._run_history[workspace_id] = history
            self._active_runs += 1
        started = time.monotonic()
        outputs: list[str] = []
        errors: list[str] = []
        exit_code = 0
        try:
            for index, argv in enumerate(steps):
                # Every step is an argv vector. No shell, shell interpolation,
                # or free-form command string is accepted by this endpoint.
                step_result = self._run_process(argv, workspace)
                if step_result["stdout"]:
                    outputs.append(step_result["stdout"])
                if step_result["stderr"]:
                    errors.append(step_result["stderr"])
                if step_result["timed_out"]:
                    return {
                        "ok": False, "filename": target.name, "language": normalized_language,
                        "exit_code": None, "stdout": "".join(outputs)[-MAX_OUTPUT_CHARS:],
                        "stderr": ("".join(errors) + f"\nExecution stopped after {RUN_TIMEOUT_SECONDS} seconds.")[-MAX_OUTPUT_CHARS:],
                        "duration_ms": round((time.monotonic() - started) * 1000),
                        "runner": "native-local", "docker_required": False,
                        "output_truncated": step_result["output_truncated"],
                    }
                exit_code = int(step_result["exit_code"])
                if exit_code != 0:
                    break
                if step_result["output_truncated"]:
                    return {
                        "ok": False, "filename": target.name, "language": normalized_language,
                        "exit_code": exit_code, "stdout": "".join(outputs)[-MAX_OUTPUT_CHARS:],
                        "stderr": "Output reached Kezlo's capture limit; execution output was truncated.",
                        "duration_ms": round((time.monotonic() - started) * 1000),
                        "runner": "native-local", "docker_required": False, "output_truncated": True,
                    }
        except OSError as exc:
            raise ToolError(f"Could not start the selected local runtime: {exc}", 503) from exc
        finally:
            with self._run_lock:
                self._active_runs = max(0, self._active_runs - 1)
        stdout = "".join(outputs)
        stderr = "".join(errors)
        return {
            "ok": exit_code == 0,
            "filename": target.name,
            "language": normalized_language,
            "exit_code": exit_code,
            "stdout": stdout[:MAX_OUTPUT_CHARS],
            "stderr": stderr[:MAX_OUTPUT_CHARS],
            "output_truncated": len(stdout) > MAX_OUTPUT_CHARS or len(stderr) > MAX_OUTPUT_CHARS,
            "duration_ms": round((time.monotonic() - started) * 1000),
            "runner": "native-local",
            "docker_required": False,
        }

    def _run_process(self, argv: list[str], workspace: Path) -> dict[str, Any]:
        """Run one argv vector while bounding captured output and wall time."""
        process = subprocess.Popen(
            argv,
            cwd=str(workspace),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            env=self._runtime_environment(workspace),
            start_new_session=(os.name == "posix"),
        )
        collected = {"stdout": bytearray(), "stderr": bytearray()}
        truncated = {"value": False}

        def drain(stream, bucket: bytearray):
            try:
                while True:
                    chunk = stream.read(4096)
                    if not chunk:
                        break
                    remaining = MAX_OUTPUT_BYTES - len(bucket)
                    if remaining > 0:
                        bucket.extend(chunk[:remaining])
                    if len(chunk) > max(0, remaining):
                        truncated["value"] = True
            finally:
                try:
                    stream.close()
                except OSError:
                    pass

        out_thread = threading.Thread(target=drain, args=(process.stdout, collected["stdout"]), daemon=True)
        err_thread = threading.Thread(target=drain, args=(process.stderr, collected["stderr"]), daemon=True)
        out_thread.start()
        err_thread.start()
        timed_out = False
        try:
            exit_code = process.wait(timeout=RUN_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except (OSError, ProcessLookupError):
                pass
            try:
                exit_code = process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                exit_code = -9
        out_thread.join(timeout=1)
        err_thread.join(timeout=1)
        return {
            "exit_code": int(exit_code),
            "stdout": collected["stdout"].decode("utf-8", errors="replace"),
            "stderr": collected["stderr"].decode("utf-8", errors="replace"),
            "timed_out": timed_out,
            "output_truncated": truncated["value"],
        }

    @staticmethod
    def _runtime_environment(workspace: Path) -> dict[str, str]:
        # Do not pass provider keys, Supabase secrets, or the full server
        # environment into a child process. This is hygiene, not isolation.
        keys = ("PATH", "SYSTEMROOT", "WINDIR", "PATHEXT")
        env = {key: os.environ[key] for key in keys if key in os.environ}
        env.update({
            "HOME": str(workspace),
            "USERPROFILE": str(workspace),
            "TMP": str(workspace),
            "TEMP": str(workspace),
            "TMPDIR": str(workspace),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PIP_NO_INDEX": "1",
            "npm_config_offline": "true",
            "CARGO_NET_OFFLINE": "true",
            "GOPROXY": "off",
            "NO_COLOR": "1",
        })
        return env


# Backwards-compatible internal name for older integrations.
KezloTools = KezloTools
