importScripts("./engine.js");

let engine = null;
let stopRequested = false;

KezloEngine.load("../data/brain.json")
    .then((loadedEngine) => {
        engine = loadedEngine;
        self.postMessage({ type: "ready" });
    })
    .catch((err) => {
        self.postMessage({ type: "error", error: err.message });
    });

self.onmessage = (e) => {
    const {
        type,
        id,
        prompt,
        history = [],
        maxNewTokens = 200,
        temperature = 0.5,
        topK = 12,
        topP = 0.9
    } = e.data;

    if (type === "stop") {
        stopRequested = true;
        return;
    }

    if (type === "ask") {
        if (!engine) {
            self.postMessage({ type: "done", id, text: "" });
            return;
        }

        stopRequested = false;

        const text = engine.askStream(
            prompt,
            maxNewTokens,
            temperature,
            (partialText) => {
                self.postMessage({ type: "token", id, text: partialText });
            },
            () => stopRequested,
            topK,
            topP,
            history
        );

        self.postMessage({ type: "done", id, text });
    }
};