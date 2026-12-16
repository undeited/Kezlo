class KezloEngine {
    constructor(brain) {
        this.arch = brain.arch || "kezlo-v1";
        this.config = brain.config;
        this.stoi = brain.stoi || {};
        this.itos = brain.itos || {};
        this.w = brain.weights;
        this.isBPE = this.arch === "kezlo-v2-rope-swiglu" || Object.keys(this.stoi).some((k) => k.length > 1);
        this.vocabTokensSorted = Object.keys(this.stoi).sort((a, b) => b.length - a.length);
    }

    static async load(url = "./data/brain.json") {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`Failed to load ${url}`);
        const brain = await res.json();
        return new KezloEngine(brain);
    }

    encode(text) {
        if (!this.isBPE) {
            const ids = [];
            for (const ch of text) {
                if (ch in this.stoi) ids.push(this.stoi[ch]);
            }
            return ids;
        }

        const ids = [];
        let i = 0;
        const normalized = text.replace(/ /g, "Ġ").replace(/\n/g, "Ċ");
        const candidates = [normalized, text];

        for (const source of candidates) {
            ids.length = 0;
            i = 0;
            while (i < source.length) {
                let matched = false;
                for (const tok of this.vocabTokensSorted) {
                    if (source.startsWith(tok, i)) {
                        ids.push(this.stoi[tok]);
                        i += tok.length;
                        matched = true;
                        break;
                    }
                }
                if (!matched) {
                    const ch = source[i];
                    if (ch in this.stoi) {
                        ids.push(this.stoi[ch]);
                    }
                    i += 1;
                }
            }
            if (ids.length > 0) break;
        }
        return ids;
    }

    decode(ids) {
        const raw = ids.map((id) => this.itos[String(id)] ?? "").join("");
        if (!this.isBPE) return raw;
        return raw
            .replace(/Ġ/g, " ")
            .replace(/Ċ/g, "\n")
            .replace(/▁/g, " ");
    }

    gelu(x) {
        return 0.5 * x * (1 + Math.tanh(Math.sqrt(2 / Math.PI) * (x + 0.044715 * x * x * x)));
    }

    silu(x) {
        return x / (1 + Math.exp(-x));
    }

    rmsNorm(x, weight, eps = 1e-6) {
        const len = x.length;
        let sqSum = 0;
        for (let i = 0; i < len; i++) {
            sqSum += x[i] * x[i];
        }
        const invRms = 1 / Math.sqrt(sqSum / len + eps);
        const out = new Array(len);
        for (let i = 0; i < len; i++) {
            out[i] = x[i] * invRms * weight[i];
        }
        return out;
    }

    layerNorm(x, weight, bias, eps = 1e-5) {
        const len = x.length;
        let sum = 0;
        for (let i = 0; i < len; i++) sum += x[i];
        const mean = sum / len;

        let sqSum = 0;
        for (let i = 0; i < len; i++) {
            const diff = x[i] - mean;
            sqSum += diff * diff;
        }
        const invStd = 1 / Math.sqrt(sqSum / len + eps);

        const out = new Array(len);
        for (let i = 0; i < len; i++) {
            out[i] = ((x[i] - mean) * invStd) * weight[i] + bias[i];
        }
        return out;
    }

    applyRoPE(vec, posIdx, theta = 10000.0) {
        const headSize = vec.length;
        const out = new Array(headSize);
        for (let i = 0; i < headSize; i += 2) {
            const freq = 1.0 / Math.pow(theta, i / headSize);
            const angle = posIdx * freq;
            const cos = Math.cos(angle);
            const sin = Math.sin(angle);
            const x1 = vec[i];
            const x2 = vec[i + 1];
            out[i] = x1 * cos - x2 * sin;
            out[i + 1] = x1 * sin + x2 * cos;
        }
        return out;
    }

    linear(x, weight, bias = null) {
        const outLen = weight.length;
        const inLen = x.length;
        const out = new Array(outLen);
        for (let i = 0; i < outLen; i++) {
            const row = weight[i];
            let sum = bias ? bias[i] : 0;
            for (let j = 0; j < inLen; j++) {
                sum += row[j] * x[j];
            }
            out[i] = sum;
        }
        return out;
    }

    softmax(logits) {
        let maxVal = -Infinity;
        for (let i = 0; i < logits.length; i++) {
            if (logits[i] > maxVal) maxVal = logits[i];
        }
        const exps = new Array(logits.length);
        let sum = 0;
        for (let i = 0; i < logits.length; i++) {
            const e = Math.exp(logits[i] - maxVal);
            exps[i] = e;
            sum += e;
        }
        for (let i = 0; i < logits.length; i++) {
            exps[i] /= sum;
        }
        return exps;
    }

    sampleTopKTopP(logits, temperature = 0.5, topK = 12, topP = 0.9) {
        const vocabLen = logits.length;

        if (temperature <= 1e-5) {
            let bestIdx = 0;
            for (let i = 1; i < vocabLen; i++) {
                if (logits[i] > logits[bestIdx]) bestIdx = i;
            }
            return bestIdx;
        }

        const invTemp = 1 / temperature;
        const candidates = new Array(vocabLen);
        for (let i = 0; i < vocabLen; i++) {
            candidates[i] = { id: i, logit: logits[i] * invTemp };
        }

        candidates.sort((a, b) => b.logit - a.logit);

        const kLimit = topK > 0 ? Math.min(topK, vocabLen) : vocabLen;
        const topCandidates = candidates.slice(0, kLimit);

        const maxLogit = topCandidates[0].logit;
        let expSum = 0;
        for (let i = 0; i < topCandidates.length; i++) {
            const p = Math.exp(topCandidates[i].logit - maxLogit);
            topCandidates[i].prob = p;
            expSum += p;
        }
        for (let i = 0; i < topCandidates.length; i++) {
            topCandidates[i].prob /= expSum;
        }

        let nucleusEnd = topCandidates.length;
        if (topP > 0 && topP < 1.0) {
            let cumulativeProb = 0;
            for (let i = 0; i < topCandidates.length; i++) {
                cumulativeProb += topCandidates[i].prob;
                if (cumulativeProb >= topP) {
                    nucleusEnd = i + 1;
                    break;
                }
            }
        }

        const nucleus = topCandidates.slice(0, nucleusEnd);
        let nucleusSum = 0;
        for (let i = 0; i < nucleus.length; i++) {
            nucleusSum += nucleus[i].prob;
        }

        const r = Math.random() * nucleusSum;
        let running = 0;
        for (let i = 0; i < nucleus.length; i++) {
            running += nucleus[i].prob;
            if (r <= running) return nucleus[i].id;
        }

        return nucleus[nucleus.length - 1].id;
    }

    createKVCache() {
        const { n_layer, n_head } = this.config;
        return Array.from({ length: n_layer }, () =>
            Array.from({ length: n_head }, () => ({ k: [], v: [] }))
        );
    }

    forwardToken(tokenId, posIdx, kvCache) {
        const { n_embd, n_head, n_layer } = this.config;
        const headSize = Math.floor(n_embd / n_head);
        const scale = 1 / Math.sqrt(headSize);
        const isV2 = this.arch === "kezlo-v2-rope-swiglu";

        const tok = this.w["token_embedding_table.weight"][tokenId];
        let x = new Array(n_embd);

        if (isV2 || !this.w["position_embedding_table.weight"]) {
            for (let c = 0; c < n_embd; c++) {
                x[c] = tok[c];
            }
        } else {
            const pos = this.w["position_embedding_table.weight"][posIdx];
            for (let c = 0; c < n_embd; c++) {
                x[c] = tok[c] + pos[c];
            }
        }

        for (let l = 0; l < n_layer; l++) {
            const ln1W = this.w[`blocks.${l}.ln1.weight`];
            const ln1B = this.w[`blocks.${l}.ln1.bias`];
            const xNorm1 = ln1B ? this.layerNorm(x, ln1W, ln1B) : this.rmsNorm(x, ln1W);

            const headOutputs = new Array(n_embd);
            let offset = 0;

            for (let h = 0; h < n_head; h++) {
                const kW = this.w[`blocks.${l}.sa.heads.${h}.key.weight`];
                const qW = this.w[`blocks.${l}.sa.heads.${h}.query.weight`];
                const vW = this.w[`blocks.${l}.sa.heads.${h}.value.weight`];

                let kNew = this.linear(xNorm1, kW);
                let qNew = this.linear(xNorm1, qW);
                const vNew = this.linear(xNorm1, vW);

                if (isV2) {
                    kNew = this.applyRoPE(kNew, posIdx);
                    qNew = this.applyRoPE(qNew, posIdx);
                }

                const headCache = kvCache[l][h];
                headCache.k.push(kNew);
                headCache.v.push(vNew);

                const seqLen = headCache.k.length;
                const scores = new Array(seqLen);

                for (let s = 0; s < seqLen; s++) {
                    const ks = headCache.k[s];
                    let dot = 0;
                    for (let d = 0; d < headSize; d++) {
                        dot += qNew[d] * ks[d];
                    }
                    scores[s] = dot * scale;
                }

                const attn = this.softmax(scores);

                for (let d = 0; d < headSize; d++) {
                    let val = 0;
                    for (let s = 0; s < seqLen; s++) {
                        val += attn[s] * headCache.v[s][d];
                    }
                    headOutputs[offset + d] = val;
                }
                offset += headSize;
            }

            const projW = this.w[`blocks.${l}.sa.proj.weight`];
            const projB = this.w[`blocks.${l}.sa.proj.bias`] || null;
            const projected = this.linear(headOutputs, projW, projB);
            for (let c = 0; c < n_embd; c++) {
                x[c] += projected[c];
            }

            const ln2W = this.w[`blocks.${l}.ln2.weight`];
            const ln2B = this.w[`blocks.${l}.ln2.bias`];
            const normed = ln2B ? this.layerNorm(x, ln2W, ln2B) : this.rmsNorm(x, ln2W);

            let ffnOut;
            if (this.w[`blocks.${l}.ffwd.w_gate.weight`]) {
                const wGate = this.w[`blocks.${l}.ffwd.w_gate.weight`];
                const wUp = this.w[`blocks.${l}.ffwd.w_up.weight`];
                const wDown = this.w[`blocks.${l}.ffwd.w_down.weight`];

                const gate = this.linear(normed, wGate);
                const up = this.linear(normed, wUp);
                const gated = new Array(gate.length);
                for (let i = 0; i < gate.length; i++) {
                    gated[i] = this.silu(gate[i]) * up[i];
                }
                ffnOut = this.linear(gated, wDown);
            } else {
                const ffnW1 = this.w[`blocks.${l}.ffwd.net.0.weight`];
                const ffnB1 = this.w[`blocks.${l}.ffwd.net.0.bias`];
                const ffnW2 = this.w[`blocks.${l}.ffwd.net.2.weight`];
                const ffnB2 = this.w[`blocks.${l}.ffwd.net.2.bias`];

                const hiddenRaw = this.linear(normed, ffnW1, ffnB1);
                for (let i = 0; i < hiddenRaw.length; i++) {
                    hiddenRaw[i] = this.gelu(hiddenRaw[i]);
                }
                ffnOut = this.linear(hiddenRaw, ffnW2, ffnB2);
            }

            for (let c = 0; c < n_embd; c++) {
                x[c] += ffnOut[c];
            }
        }

        const lnFW = this.w["ln_f.weight"];
        const lnFB = this.w["ln_f.bias"];
        const lmW = this.w["lm_head.weight"];
        const lmB = this.w["lm_head.bias"] || null;

        const lastHidden = lnFB ? this.layerNorm(x, lnFW, lnFB) : this.rmsNorm(x, lnFW);
        return this.linear(lastHidden, lmW, lmB);
    }

    forward(idx) {
        const kvCache = this.createKVCache();
        const blockSize = this.config.block_size;
        const clipped = idx.slice(-blockSize);
        let logits = null;
        for (let t = 0; t < clipped.length; t++) {
            logits = this.forwardToken(clipped[t], t, kvCache);
        }
        return logits;
    }

    buildConversationPrompt(userPrompt, history = []) {
        const blockSize = this.config.block_size;
        const currentTurn = `User: ${userPrompt}\nKezlo:`;
        if (!Array.isArray(history) || history.length === 0) {
            return currentTurn;
        }

        const maxPromptChars = Math.max(128, Math.floor(blockSize * (this.isBPE ? 2.2 : 0.65)));
        let context = currentTurn;

        for (let i = history.length - 1; i >= 0; i--) {
            const msg = history[i];
            if (!msg || !msg.text || msg.text === "(Generation stopped)") continue;
            const roleLabel = msg.sender === "user" ? "User" : "Kezlo";
            const turnBlock = `${roleLabel}: ${msg.text}\n${msg.sender === "kezlo" ? "<END>\n" : ""}`;
            if (turnBlock.length + context.length > maxPromptChars) {
                break;
            }
            context = turnBlock + context;
        }

        return context;
    }

    askStream(
        userPrompt,
        maxNewTokens = 200,
        temperature = 0.5,
        onToken = null,
        shouldStop = null,
        topK = 12,
        topP = 0.9,
        history = []
    ) {
        const formattedPrompt = this.buildConversationPrompt(userPrompt, history);
        const blockSize = this.config.block_size;
        let idx = this.encode(formattedPrompt);
        if (idx.length === 0) return "";

        const initWindow = idx.slice(-blockSize);
        let kvCache = this.createKVCache();
        let logits = null;

        for (let t = 0; t < initWindow.length; t++) {
            if (shouldStop && shouldStop()) return "";
            logits = this.forwardToken(initWindow[t], t, kvCache);
        }

        let cacheLen = initWindow.length;
        const generatedIds = [];

        for (let step = 0; step < maxNewTokens; step++) {
            if (shouldStop && shouldStop()) break;

            const nextId = this.sampleTopKTopP(logits, temperature, topK, topP);
            idx.push(nextId);
            generatedIds.push(nextId);

            const replyText = this.decode(generatedIds);
            const hasEnd =
                replyText.includes("<END>") ||
                replyText.includes("<|endoftext|>") ||
                replyText.includes("\nUser:");
            const cleanReply = replyText
                .split("<END>")[0]
                .split("<|endoftext|>")[0]
                .split("\nUser:")[0]
                .replace(/<[^>]*$/, "")
                .trimStart();

            if (onToken) {
                onToken(cleanReply);
            }

            if (hasEnd) break;

            if (cacheLen >= blockSize) {
                const slideWindow = idx.slice(-(blockSize - 1));
                kvCache = this.createKVCache();
                for (let t = 0; t < slideWindow.length; t++) {
                    logits = this.forwardToken(slideWindow[t], t, kvCache);
                }
                cacheLen = slideWindow.length;
            } else {
                logits = this.forwardToken(nextId, cacheLen, kvCache);
                cacheLen++;
            }
        }

        return this.decode(generatedIds)
            .split("<END>")[0]
            .split("<|endoftext|>")[0]
            .split("\nUser:")[0]
            .trim();
    }

    ask(userPrompt, maxNewTokens = 200, temperature = 0.5, topK = 12, topP = 0.9, history = []) {
        return this.askStream(userPrompt, maxNewTokens, temperature, null, null, topK, topP, history);
    }
}