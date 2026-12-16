const MAX_OUTPUT_CHARS = 12000;

function disableNetworkAccess() {
    const blocked = () => Promise.reject(new Error('This network API is blocked during code execution.'));
    self.fetch = blocked;
    self.XMLHttpRequest = undefined;
    self.WebSocket = undefined;
    self.EventSource = undefined;
    self.importScripts = () => { throw new Error('Importing external scripts is disabled during code execution.'); };
}

function createConsole(output, errors) {
    const write = (target, values) => {
        target.push(values.map((value) => {
            if (typeof value === 'string') return value;
            try { return JSON.stringify(value); } catch (_) { return String(value); }
        }).join(' '));
    };
    return {
        log: (...values) => write(output, values),
        info: (...values) => write(output, values),
        warn: (...values) => write(errors, values),
        error: (...values) => write(errors, values),
        debug: (...values) => write(output, values),
        table: (value) => write(output, [value]),
        clear: () => { output.length = 0; errors.length = 0; }
    };
}

self.onmessage = async (event) => {
    if (event.data?.type !== 'run') return;
    const started = performance.now();
    const output = [];
    const errors = [];
    try {
        const source = String(event.data.code || '');
        disableNetworkAccess();
        const localConsole = createConsole(output, errors);
        const print = (...values) => localConsole.log(...values);
        self.postMessage({ type: 'ready' });
        const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
        const execute = new AsyncFunction('print', 'console', `"use strict";\n${source}`);
        await execute(print, localConsole);
        const stdout = output.join('\n');
        const stderr = errors.join('\n');
        self.postMessage({
            type: 'result',
            result: {
                stdout: stdout.slice(0, MAX_OUTPUT_CHARS),
                stderr: stderr.slice(0, MAX_OUTPUT_CHARS),
                runner: 'javascript-web-worker',
                duration_ms: Math.round(performance.now() - started),
                exit_code: errors.length ? 1 : 0,
                output_truncated: stdout.length > MAX_OUTPUT_CHARS || stderr.length > MAX_OUTPUT_CHARS
            }
        });
    } catch (error) {
        self.postMessage({ type: 'error', message: String(error?.message || error).slice(0, 1200) });
    }
};
