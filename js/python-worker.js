import { loadPyodide } from 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs';

const PYODIDE_BASE = 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/';
const MAX_OUTPUT_CHARS = 12000;

function disableNetworkAccess() {
    const blocked = () => Promise.reject(new Error('This network API is blocked during code execution.'));
    self.fetch = blocked;
    self.XMLHttpRequest = undefined;
    self.WebSocket = undefined;
    self.EventSource = undefined;
}

self.onmessage = async (event) => {
    if (event.data?.type !== 'run') return;
    const started = performance.now();
    try {
        const pyodide = await loadPyodide({ indexURL: PYODIDE_BASE });
        await pyodide.loadPackagesFromImports(String(event.data.code || ''));
        disableNetworkAccess();
        self.postMessage({ type: 'ready' });
        const source = String(event.data.code || '');
        pyodide.globals.set('__kezlo_source', source);
        const result = await pyodide.runPythonAsync(`
import ast
import contextlib
import io
import traceback

__kezlo_stdout = io.StringIO()
__kezlo_stderr = io.StringIO()
try:
    with contextlib.redirect_stdout(__kezlo_stdout), contextlib.redirect_stderr(__kezlo_stderr):
        __kezlo_tree = ast.parse(__kezlo_source, filename="<kezlo>")
        if __kezlo_tree.body and isinstance(__kezlo_tree.body[-1], ast.Expr):
            __kezlo_prefix = ast.Module(body=__kezlo_tree.body[:-1], type_ignores=[])
            if __kezlo_prefix.body:
                exec(compile(__kezlo_prefix, "<kezlo>", "exec"), globals(), globals())
            __kezlo_last = ast.Expression(__kezlo_tree.body[-1].value)
            __kezlo_value = eval(compile(__kezlo_last, "<kezlo>", "eval"), globals(), globals())
            if __kezlo_value is not None:
                print(repr(__kezlo_value))
        else:
            exec(compile(__kezlo_tree, "<kezlo>", "exec"), globals(), globals())
except BaseException:
    traceback.print_exc(file=__kezlo_stderr)
(__kezlo_stdout.getvalue(), __kezlo_stderr.getvalue())
`);
        const values = result.toJs();
        result.destroy();
        const stdout = String(values[0] || '');
        const stderr = String(values[1] || '');
        self.postMessage({
            type: 'result',
            result: {
                stdout: stdout.slice(0, MAX_OUTPUT_CHARS),
                stderr: stderr.slice(0, MAX_OUTPUT_CHARS),
                runner: 'pyodide-web-worker',
                duration_ms: Math.round(performance.now() - started),
                exit_code: stderr ? 1 : 0,
                output_truncated: stdout.length > MAX_OUTPUT_CHARS || stderr.length > MAX_OUTPUT_CHARS
            }
        });
    } catch (error) {
        self.postMessage({ type: 'error', message: String(error?.message || error).slice(0, 1200) });
    }
};
