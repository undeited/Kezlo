(function () {
    "use strict";
    const scriptUrl = document.currentScript ? document.currentScript.src : window.location.href;
    const pythonWorkerUrl = new URL('./python-worker.js', scriptUrl);
    const javascriptWorkerUrl = new URL('./javascript-worker.js', scriptUrl);
    const pythonLanguages = new Set(['python', 'py', 'python3']);
    const javascriptLanguages = new Set(['javascript', 'js', 'mjs', 'cjs', 'node']);

    function run(code, language) {
        const source = String(code || '');
        const normalizedLanguage = String(language || '').toLowerCase();
        if (!source.trim()) return Promise.reject(new Error('There is no code to run.'));
        if (source.length > 100000) return Promise.reject(new Error('Code is limited to 100 KB per run.'));
        if (typeof Worker === 'undefined') return Promise.reject(new Error('This browser does not support Web Workers.'));
        let workerUrl;
        if (pythonLanguages.has(normalizedLanguage)) workerUrl = pythonWorkerUrl;
        else if (javascriptLanguages.has(normalizedLanguage)) workerUrl = javascriptWorkerUrl;
        else return Promise.reject(new Error('Hosted execution supports Python and JavaScript.'));

        return new Promise((resolve, reject) => {
            let worker;
            let settled = false;
            let startupTimeout;
            let executionTimeout;
            function finish(error, result) {
                if (settled) return;
                settled = true;
                window.clearTimeout(startupTimeout);
                window.clearTimeout(executionTimeout);
                if (worker) worker.terminate();
                if (error) reject(error);
                else resolve(result);
            }
            try {
                worker = new Worker(workerUrl, { type: 'module', name: 'kezlo-code-runner' });
                startupTimeout = window.setTimeout(() => finish(new Error('The code runtime did not finish loading. Check the connection and try again.')), 90000);
                worker.onmessage = (event) => {
                    const payload = event.data || {};
                    if (payload.type === 'ready') {
                        window.clearTimeout(startupTimeout);
                        executionTimeout = window.setTimeout(() => finish(new Error('Execution stopped after 12 seconds.')), 12000);
                    } else if (payload.type === 'result') {
                        finish(null, payload.result || {});
                    } else if (payload.type === 'error') {
                        finish(new Error(payload.message || 'The code could not run.'));
                    }
                };
                worker.onerror = (event) => finish(new Error(event.message || 'The code worker failed to start.'));
                worker.postMessage({ type: 'run', code: source, language: normalizedLanguage });
            } catch (error) {
                finish(error instanceof Error ? error : new Error(String(error)));
            }
        });
    }

    window.KezloCodeRunner = Object.freeze({ run });
})();
