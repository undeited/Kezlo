let activeController = null;
let neuralReady = false;
let requestCounter = 0;
const pendingRequests = new Map();
const definitionCache = new Map();

let kezloWorker = null;
if (window.location.protocol !== "file:") {
    try {
        kezloWorker = new Worker("js/worker.js");
        kezloWorker.onmessage = (e) => {
            const { type, id, text } = e.data;

            if (type === "ready") {
                neuralReady = true;
                return;
            }

            if (type === "error") {
                return;
            }

            const req = pendingRequests.get(id);
            if (!req) return;

            if (type === "token") {
                if (req.onStream) req.onStream(text);
            } else if (type === "done") {
                pendingRequests.delete(id);
                req.resolve(text);
            }
        };
    } catch {
        // Background worker unavailable
    }
}

function stopKezloGeneration() {
    if (activeController) {
        activeController.abort();
        activeController = null;
    }
    if (kezloWorker) {
        kezloWorker.postMessage({ type: "stop" });
    }
}

function formatMathNumber(n) {
    if (Math.abs(n) < 1e-10) return "0";
    return String(Number(n.toFixed(6)));
}

function formatLinearFactor(root) {
    if (Math.abs(root) < 1e-10) return "x";
    return root > 0 ? `(x - ${formatMathNumber(root)})` : `(x + ${formatMathNumber(Math.abs(root))})`;
}

function evaluateMathExpression(expr) {
    const sanitized = expr.replace(/×/g, "*").replace(/÷/g, "/").replace(/\^/g, "**");
    if (!/^[0-9+\-*/().\s]+$/.test(sanitized)) return null;
    if (!/[+\-*/]/.test(sanitized)) return null;
    try {
        const result = Function(`"use strict"; return (${sanitized});`)();
        if (typeof result !== "number" || !Number.isFinite(result)) return null;
        return Number(result.toFixed(6));
    } catch {
        return null;
    }
}

function parsePolynomialSide(sideStr) {
    let s = sideStr
        .replace(/²/g, "^2")
        .replace(/−/g, "-")
        .replace(/–/g, "-")
        .replace(/\s+/g, "");

    if (!s || !/^[0-9a-zA-Z.+\-^()]+$/.test(s)) return null;

    if (!s.startsWith("+") && !s.startsWith("-")) {
        s = "+" + s;
    }

    const terms = s.match(/[+-][^+-]+/g);
    if (!terms || terms.join("") !== s) return null;

    let a = 0;
    let b = 0;
    let c = 0;
    let variable = null;

    for (const term of terms) {
        const quadMatch = term.match(/^([+-](?:\d+(?:\.\d+)?)?)([a-zA-Z])\^2$/);
        if (quadMatch) {
            const v = quadMatch[2].toLowerCase();
            if (variable && variable !== v) return null;
            variable = v;
            const rawCoef = quadMatch[1];
            const coef = rawCoef === "+" ? 1 : rawCoef === "-" ? -1 : parseFloat(rawCoef);
            if (!Number.isFinite(coef)) return null;
            a += coef;
            continue;
        }

        const linMatch = term.match(/^([+-](?:\d+(?:\.\d+)?)?)([a-zA-Z])$/);
        if (linMatch) {
            const v = linMatch[2].toLowerCase();
            if (variable && variable !== v) return null;
            variable = v;
            const rawCoef = linMatch[1];
            const coef = rawCoef === "+" ? 1 : rawCoef === "-" ? -1 : parseFloat(rawCoef);
            if (!Number.isFinite(coef)) return null;
            b += coef;
            continue;
        }

        const constMatch = term.match(/^[+-]\d+(?:\.\d+)?$/);
        if (constMatch) {
            const val = parseFloat(term);
            if (!Number.isFinite(val)) return null;
            c += val;
            continue;
        }

        return null;
    }

    return { a, b, c, variable };
}

function solveAlgebraEquation(rawInput) {
    let cleaned = rawInput
        .trim()
        .replace(/^(?:what\s+is|solve|factor|simplify|find\s+the\s+roots\s+of|graph|evaluate)\s+/i, "")
        .replace(/\?+$/, "")
        .trim();

    if (!/[a-zA-Z]/.test(cleaned)) return null;

    let isFunctionForm = false;
    let functionLabel = "y";
    let exprToSolve = cleaned;

    const funcPrefix = cleaned.match(/^(y|f\([a-zA-Z]\))\s*=\s*(.+)$/i);
    if (funcPrefix) {
        isFunctionForm = true;
        functionLabel = funcPrefix[1];
        exprToSolve = funcPrefix[2].trim();
    } else if (cleaned.includes("=")) {
        const parts = cleaned.split("=");
        if (parts.length !== 2) return null;
        const left = parsePolynomialSide(parts[0]);
        const right = parsePolynomialSide(parts[1]);
        if (!left || !right) return null;

        const variable = left.variable || right.variable || "x";
        if (left.variable && right.variable && left.variable !== right.variable) return null;

        const a = left.a - right.a;
        const b = left.b - right.b;
        const c = left.c - right.c;

        return buildAlgebraSteps(a, b, c, variable, false, functionLabel);
    } else {
        if (!/[0-9+\-^]/.test(exprToSolve)) return null;
    }

    const poly = parsePolynomialSide(exprToSolve);
    if (!poly || !poly.variable) return null;

    return buildAlgebraSteps(poly.a, poly.b, poly.c, poly.variable, isFunctionForm, functionLabel);
}

function buildAlgebraSteps(a, b, c, v, isFunctionForm, functionLabel) {
    const eps = 1e-10;
    const isQuadratic = Math.abs(a) > eps;
    const isLinear = !isQuadratic && Math.abs(b) > eps;

    if (!isQuadratic && !isLinear) {
        if (!isFunctionForm) {
            return Math.abs(c) < eps
                ? "Identity: 0 = 0 (infinitely many solutions)."
                : `Contradiction: ${formatMathNumber(c)} = 0 (no solution).`;
        }
        return null;
    }

    const lines = [];

    if (isQuadratic) {
        const aStr = formatMathNumber(a);
        const bStr = formatMathNumber(b);
        const cStr = formatMathNumber(c);
        const discriminant = b * b - 4 * a * c;
        const discStr = formatMathNumber(discriminant);

        const h = -b / (2 * a);
        const k = a * h * h + b * h + c;
        const hStr = formatMathNumber(h);
        const kStr = formatMathNumber(k);

        if (isFunctionForm) {
            lines.push(`Quadratic Function Analysis (${functionLabel} = ${aStr}${v}² + ${bStr}${v} + ${cStr}):`);
        } else {
            lines.push(`Quadratic Equation Step-by-Step (${aStr}${v}² + ${bStr}${v} + ${cStr} = 0):`);
        }

        lines.push(`1. Identify coefficients: a = ${aStr}, b = ${bStr}, c = ${cStr}`);
        lines.push(`2. Discriminant (Δ = b² - 4ac): (${bStr})² - 4(${aStr})(${cStr}) = ${discStr}`);

        if (discriminant > eps) {
            const sqrtD = Math.sqrt(discriminant);
            const r1 = (-b - sqrtD) / (2 * a);
            const r2 = (-b + sqrtD) / (2 * a);
            const sortedRoots = [r1, r2].sort((x, y) => x - y);
            const x1 = formatMathNumber(sortedRoots[0]);
            const x2 = formatMathNumber(sortedRoots[1]);

            lines.push(`3. Quadratic Formula: ${v} = (-b ± √Δ) / 2a = (${formatMathNumber(-b)} ± √${discStr}) / ${formatMathNumber(2 * a)}`);
            lines.push(`4. Roots (${v}-intercepts): ${v} = ${x1} and ${v} = ${x2}`);

            if (Number.isInteger(sortedRoots[0]) && Number.isInteger(sortedRoots[1]) && v === "x") {
                const lead = a === 1 ? "" : a === -1 ? "-" : aStr;
                lines.push(`5. Factored form: ${lead}${formatLinearFactor(sortedRoots[0])}${formatLinearFactor(sortedRoots[1])}`);
            }
        } else if (Math.abs(discriminant) <= eps) {
            const root = formatMathNumber(-b / (2 * a));
            lines.push(`3. Repeated real root (Δ = 0): ${v} = ${root}`);
            if (Number.isInteger(-b / (2 * a)) && v === "x") {
                const lead = a === 1 ? "" : a === -1 ? "-" : aStr;
                lines.push(`4. Factored form: ${lead}${formatLinearFactor(-b / (2 * a))}²`);
            }
        } else {
            const realPart = formatMathNumber(-b / (2 * a));
            const imagPart = formatMathNumber(Math.sqrt(Math.abs(discriminant)) / Math.abs(2 * a));
            lines.push(`3. Complex roots (Δ < 0): ${v} = ${realPart} ± ${imagPart}i`);
        }

        const direction = a > 0 ? "upward (minimum)" : "downward (maximum)";
        lines.push(`• Vertex: (${hStr}, ${kStr}) — opens ${direction}`);
        if (isFunctionForm) {
            lines.push(`• ${functionLabel}-intercept: (0, ${cStr})`);
        }

        return lines.join("\n");
    }

    const bStr = formatMathNumber(b);
    const cStr = formatMathNumber(c);
    const sol = -c / b;
    const solStr = formatMathNumber(sol);

    lines.push(`Linear Equation Step-by-Step (${bStr}${v} + ${cStr} = 0):`);
    lines.push(`1. Subtract ${cStr} from both sides: ${bStr}${v} = ${formatMathNumber(-c)}`);
    lines.push(`2. Divide both sides by ${bStr}: ${v} = ${solStr}`);
    if (isFunctionForm) {
        lines.push(`• Slope (m): ${bStr} | ${functionLabel}-intercept: (0, ${cStr})`);
    }

    return lines.join("\n");
}

function solveTrigonometry(rawInput) {
    const cleaned = rawInput
        .trim()
        .replace(/^(?:what\s+is|calculate|evaluate|compute|find|convert)\s+/i, "")
        .replace(/\?+$/, "")
        .trim();

    const degToRadMatch = cleaned.match(/^(-?\d+(?:\.\d+)?)\s*(?:deg|degrees|°)\s+(?:to|in)\s+rad(?:ians)?$/i);
    if (degToRadMatch) {
        const deg = parseFloat(degToRadMatch[1]);
        const rad = (deg * Math.PI) / 180;
        return `Angle Conversion (${formatMathNumber(deg)}° → Radians):\n1. Multiply by π / 180: ${formatMathNumber(deg)} × (π / 180)\n2. Result: ${formatMathNumber(rad)} radians (≈ ${formatMathNumber(deg / 180)}π)`;
    }

    const radToDegMatch = cleaned.match(/^(-?\d+(?:\.\d+)?(?:\s*\*?\s*pi|\s*π)?(?:\s*\/\s*\d+(?:\.\d+)?)?)\s*rad(?:ians)?\s+(?:to|in)\s+deg(?:rees)?$/i);
    if (radToDegMatch) {
        let token = radToDegMatch[1].toLowerCase().replace(/\s+/g, "").replace(/π/g, "pi");
        let radVal = null;
        if (token.includes("pi")) {
            const m = token.match(/^([+-]?\d*(?:\.\d+)?)\*?pi(?:\/(\d+(?:\.\d+)?))?$/);
            if (m) {
                const num = m[1] === "" || m[1] === "+" ? 1 : m[1] === "-" ? -1 : parseFloat(m[1]);
                const den = m[2] ? parseFloat(m[2]) : 1;
                radVal = (num * Math.PI) / den;
            }
        } else {
            radVal = parseFloat(token);
        }
        if (radVal !== null && Number.isFinite(radVal)) {
            const deg = (radVal * 180) / Math.PI;
            return `Angle Conversion (${radToDegMatch[1].trim()} rad → Degrees):\n1. Multiply by 180 / π\n2. Result: ${formatMathNumber(deg)}°`;
        }
    }

    const trigMatch = cleaned.match(/^(sin|cos|tan|csc|sec|cot|arcsin|arccos|arctan|asin|acos|atan)\s*\(?\s*([+-]?\d+(?:\.\d+)?(?:\s*\*?\s*(?:pi|π))?(?:\s*\/\s*\d+(?:\.\d+)?)?)\s*(deg|degrees|°|rad|radians)?\s*\)?$/i);
    if (!trigMatch) return null;

    const fn = trigMatch[1].toLowerCase();
    let argRaw = trigMatch[2].toLowerCase().replace(/\s+/g, "").replace(/π/g, "pi");
    const unitRaw = (trigMatch[3] || "").toLowerCase();

    if (fn.startsWith("arc") || fn === "asin" || fn === "acos" || fn === "atan") {
        const val = parseFloat(argRaw);
        if (!Number.isFinite(val)) return null;
        let radRes = null;
        if (fn === "arcsin" || fn === "asin") {
            if (val < -1 || val > 1) return `${fn}(${val}) is undefined for real numbers (domain is [-1, 1]).`;
            radRes = Math.asin(val);
        } else if (fn === "arccos" || fn === "acos") {
            if (val < -1 || val > 1) return `${fn}(${val}) is undefined for real numbers (domain is [-1, 1]).`;
            radRes = Math.acos(val);
        } else {
            radRes = Math.atan(val);
        }
        const degRes = (radRes * 180) / Math.PI;
        return `Inverse Trigonometry (${fn}(${formatMathNumber(val)})):\n• Radians: ${formatMathNumber(radRes)} rad\n• Degrees: ${formatMathNumber(degRes)}°`;
    }

    let angleRad = null;
    let angleLabel = "";
    let isDegrees = false;

    if (argRaw.includes("pi")) {
        const piMatch = argRaw.match(/^([+-]?\d*(?:\.\d+)?)\*?pi(?:\/(\d+(?:\.\d+)?))?$/);
        if (!piMatch) return null;
        const mult = piMatch[1] === "" || piMatch[1] === "+" ? 1 : piMatch[1] === "-" ? -1 : parseFloat(piMatch[1]);
        const div = piMatch[2] ? parseFloat(piMatch[2]) : 1;
        if (!Number.isFinite(mult) || !Number.isFinite(div) || div === 0) return null;
        angleRad = (mult * Math.PI) / div;
        angleLabel = `${trigMatch[2].trim()} rad`;
    } else {
        const num = parseFloat(argRaw);
        if (!Number.isFinite(num)) return null;
        if (unitRaw === "rad" || unitRaw === "radians") {
            angleRad = num;
            angleLabel = `${formatMathNumber(num)} rad`;
        } else {
            isDegrees = true;
            angleRad = (num * Math.PI) / 180;
            angleLabel = `${formatMathNumber(num)}°`;
        }
    }

    const s = Math.sin(angleRad);
    const c = Math.cos(angleRad);
    const eps = 1e-10;

    let resultStr = "";
    if (fn === "sin") {
        resultStr = formatMathNumber(s);
    } else if (fn === "cos") {
        resultStr = formatMathNumber(c);
    } else if (fn === "tan") {
        resultStr = Math.abs(c) < eps ? "undefined (cos = 0)" : formatMathNumber(s / c);
    } else if (fn === "csc") {
        resultStr = Math.abs(s) < eps ? "undefined (sin = 0)" : formatMathNumber(1 / s);
    } else if (fn === "sec") {
        resultStr = Math.abs(c) < eps ? "undefined (cos = 0)" : formatMathNumber(1 / c);
    } else if (fn === "cot") {
        resultStr = Math.abs(s) < eps ? "undefined (sin = 0)" : formatMathNumber(c / s);
    }

    const altUnit = isDegrees
        ? `${formatMathNumber(angleRad)} rad`
        : `${formatMathNumber((angleRad * 180) / Math.PI)}°`;

    return `Trigonometry Calculation:\n• ${fn}(${angleLabel}) = ${resultStr}\n• Angle equivalent: ${altUnit}`;
}

function solveGeometry(rawInput) {
    const cleaned = rawInput
        .trim()
        .replace(/\?+$/, "")
        .trim();

    const hypMatch = cleaned.match(/hypotenuse.*?(?:legs|sides)\s+(?:of\s+)?(\d+(?:\.\d+)?)\s*(?:,|and)\s*(\d+(?:\.\d+)?)/i);
    if (hypMatch) {
        const a = parseFloat(hypMatch[1]);
        const b = parseFloat(hypMatch[2]);
        const cSq = a * a + b * b;
        const c = Math.sqrt(cSq);
        return (
            `Right Triangle Hypotenuse (Pythagorean Theorem):\n` +
            `1. Formula: c² = a² + b²\n` +
            `2. Substitute legs: c² = ${formatMathNumber(a)}² + ${formatMathNumber(b)}² = ${formatMathNumber(a * a)} + ${formatMathNumber(b * b)} = ${formatMathNumber(cSq)}\n` +
            `3. Hypotenuse: c = √${formatMathNumber(cSq)} = ${formatMathNumber(c)}`
        );
    }

    const circleMatch = cleaned.match(/(area|circumference)\s+of\s+(?:a\s+)?circle.*?(radius|diameter)\s*(?:of|=|is)?\s*(\d+(?:\.\d+)?)/i);
    if (circleMatch) {
        const prop = circleMatch[1].toLowerCase();
        const dimType = circleMatch[2].toLowerCase();
        const dimVal = parseFloat(circleMatch[3]);
        const r = dimType === "diameter" ? dimVal / 2 : dimVal;

        if (prop === "area") {
            const exactCoeff = r * r;
            const approx = exactCoeff * Math.PI;
            return (
                `Circle Area Calculation (r = ${formatMathNumber(r)}):\n` +
                `1. Formula: A = πr²\n` +
                `2. Exact area: ${formatMathNumber(exactCoeff)}π\n` +
                `3. Approximate area: ${formatMathNumber(approx)}`
            );
        } else {
            const exactCoeff = 2 * r;
            const approx = exactCoeff * Math.PI;
            return (
                `Circle Circumference Calculation (r = ${formatMathNumber(r)}):\n` +
                `1. Formula: C = 2πr\n` +
                `2. Exact circumference: ${formatMathNumber(exactCoeff)}π\n` +
                `3. Approximate circumference: ${formatMathNumber(approx)}`
            );
        }
    }

    const triMatch = cleaned.match(/area\s+of\s+(?:a\s+)?triangle.*?(?:base\s*(?:of|=|is)?\s*(\d+(?:\.\d+)?).*?height\s*(?:of|=|is)?\s*(\d+(?:\.\d+)?)|height\s*(?:of|=|is)?\s*(\d+(?:\.\d+)?).*?base\s*(?:of|=|is)?\s*(\d+(?:\.\d+)?))/i);
    if (triMatch) {
        const base = parseFloat(triMatch[1] || triMatch[4]);
        const height = parseFloat(triMatch[2] || triMatch[3]);
        const area = 0.5 * base * height;
        return (
            `Triangle Area Calculation:\n` +
            `1. Formula: A = ½ × base × height\n` +
            `2. Substitute: A = 0.5 × ${formatMathNumber(base)} × ${formatMathNumber(height)}\n` +
            `3. Area: ${formatMathNumber(area)}`
        );
    }

    const rectMatch = cleaned.match(/(area|perimeter)\s+of\s+(?:a\s+)?rectangle.*?(?:length|width|sides)\s*(?:of|=|is)?\s*(\d+(?:\.\d+)?)\s*(?:,|and|by|x|×)\s*(?:width\s*(?:of|=|is)?\s*)?(\d+(?:\.\d+)?)/i);
    if (rectMatch) {
        const prop = rectMatch[1].toLowerCase();
        const l = parseFloat(rectMatch[2]);
        const w = parseFloat(rectMatch[3]);
        if (prop === "area") {
            return `Rectangle Area Calculation:\n1. Formula: A = length × width = ${formatMathNumber(l)} × ${formatMathNumber(w)}\n2. Area: ${formatMathNumber(l * w)}`;
        }
        return `Rectangle Perimeter Calculation:\n1. Formula: P = 2(length + width) = 2(${formatMathNumber(l)} + ${formatMathNumber(w)})\n2. Perimeter: ${formatMathNumber(2 * (l + w))}`;
    }

    const sphereMatch = cleaned.match(/(volume|surface\s+area)\s+of\s+(?:a\s+)?sphere.*?(radius|diameter)\s*(?:of|=|is)?\s*(\d+(?:\.\d+)?)/i);
    if (sphereMatch) {
        const prop = sphereMatch[1].toLowerCase();
        const dimType = sphereMatch[2].toLowerCase();
        const dimVal = parseFloat(sphereMatch[3]);
        const r = dimType === "diameter" ? dimVal / 2 : dimVal;

        if (prop === "volume") {
            const exactCoeff = (4 / 3) * r * r * r;
            const approx = exactCoeff * Math.PI;
            return (
                `Sphere Volume Calculation (r = ${formatMathNumber(r)}):\n` +
                `1. Formula: V = (4/3)πr³\n` +
                `2. Exact volume: ${formatMathNumber(exactCoeff)}π\n` +
                `3. Approximate volume: ${formatMathNumber(approx)}`
            );
        }
        const exactCoeff = 4 * r * r;
        const approx = exactCoeff * Math.PI;
        return (
            `Sphere Surface Area Calculation (r = ${formatMathNumber(r)}):\n` +
            `1. Formula: A = 4πr²\n` +
            `2. Exact surface area: ${formatMathNumber(exactCoeff)}π\n` +
            `3. Approximate surface area: ${formatMathNumber(approx)}`
        );
    }

    const cylMatch = cleaned.match(/volume\s+of\s+(?:a\s+)?cylinder.*?radius\s*(?:of|=|is)?\s*(\d+(?:\.\d+)?).*?height\s*(?:of|=|is)?\s*(\d+(?:\.\d+)?)/i);
    if (cylMatch) {
        const r = parseFloat(cylMatch[1]);
        const h = parseFloat(cylMatch[2]);
        const exactCoeff = r * r * h;
        const approx = exactCoeff * Math.PI;
        return (
            `Cylinder Volume Calculation (r = ${formatMathNumber(r)}, h = ${formatMathNumber(h)}):\n` +
            `1. Formula: V = πr²h\n` +
            `2. Exact volume: ${formatMathNumber(exactCoeff)}π\n` +
            `3. Approximate volume: ${formatMathNumber(approx)}`
        );
    }

    return null;
}

function solveStatistics(rawInput) {
    const cleaned = rawInput.trim().replace(/\?+$/, "").trim();

    const statKeywordRegex = /\b(mean|average|median|mode|range|standard\s+deviation|std\s*dev|variance|stats|statistics)\b/i;
    if (!statKeywordRegex.test(cleaned)) return null;

    const listSectionMatch = cleaned.match(/(?:of|for|:|\[)\s*([+-]?\d+(?:\.\d+)?(?:[\s,]+(?:and\s+)?[+-]?\d+(?:\.\d+)?)+)\s*\]?$/i);
    if (!listSectionMatch) return null;

    const rawNums = listSectionMatch[1].match(/[+-]?\d+(?:\.\d+)?/g);
    if (!rawNums || rawNums.length < 2) return null;

    const nums = rawNums.map(Number).filter(Number.isFinite);
    if (nums.length < 2) return null;

    const n = nums.length;
    const sorted = [...nums].sort((a, b) => a - b);
    const sum = nums.reduce((acc, v) => acc + v, 0);
    const mean = sum / n;

    const mid = Math.floor(n / 2);
    const median = n % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;

    const freq = new Map();
    let maxFreq = 0;
    for (const v of nums) {
        const count = (freq.get(v) || 0) + 1;
        freq.set(v, count);
        if (count > maxFreq) maxFreq = count;
    }

    let modeStr = "No mode (all values occur equally)";
    if (maxFreq > 1) {
        const modes = Array.from(freq.entries())
            .filter(([, count]) => count === maxFreq)
            .map(([val]) => formatMathNumber(val));
        modeStr = `${modes.join(", ")} (appears ${maxFreq} times)`;
    }

    const minVal = sorted[0];
    const maxVal = sorted[n - 1];
    const range = maxVal - minVal;

    const sqDiffSum = nums.reduce((acc, v) => acc + (v - mean) ** 2, 0);
    const popVariance = sqDiffSum / n;
    const popStdDev = Math.sqrt(popVariance);
    const sampleStdDev = Math.sqrt(sqDiffSum / (n - 1));

    const lines = [
        `Statistics Summary for [${nums.map(formatMathNumber).join(", ")}] (n = ${n}):`,
        `• Mean (average): ${formatMathNumber(mean)} (${formatMathNumber(sum)} ÷ ${n})`,
        `• Median (middle value): ${formatMathNumber(median)}`,
        `• Mode (most frequent): ${modeStr}`,
        `• Range: ${formatMathNumber(range)} (${formatMathNumber(maxVal)} - ${formatMathNumber(minVal)})`,
        `• Population Std Dev (σ): ${formatMathNumber(popStdDev)} | Sample Std Dev (s): ${formatMathNumber(sampleStdDev)}`
    ];

    return lines.join("\n");
}

function extractDefinitionTarget(input) {
    const cleaned = input.trim();
    const patterns = [
        /^(?:what\s+does|what\s+do)\s+["']?([a-zA-Z0-9\s-]+?)["']?\s+mean\??$/i,
        /^(?:what\s+is\s+the\s+meaning\s+of|meaning\s+of|definition\s+of|define)\s+["']?([a-zA-Z0-9\s-]+?)["']?\??$/i,
        /^(?:what\s+is|what's|whats)\s+(?:a|an|the)?\s*["']?([a-zA-Z-]+)["']?\??$/i
    ];

    for (const pattern of patterns) {
        const match = cleaned.match(pattern);
        if (match && match[1]) {
            const term = match[1].trim().replace(/[?.!,]+$/, "");
            if (term.length >= 2 && term.length <= 40) {
                return term;
            }
        }
    }
    return null;
}

async function fetchWordDefinition(term) {
    const normalized = term.toLowerCase();
    if (definitionCache.has(normalized)) return definitionCache.get(normalized);
    try {
        const base = window.location.protocol === "file:"
            ? "http://127.0.0.1:8000/kezloapi/v1/knowledge/search"
            : "/kezloapi/v1/knowledge/search";
        const response = await fetch(`${base}?q=${encodeURIComponent(normalized)}`);
        if (!response.ok) return null;
        const payload = await response.json();
        const first = payload?.results?.[0];
        const formatted = first
            ? `**${term}**\n\n${first.excerpt}\n\n*Local source: ${first.source}*`
            : null;
        definitionCache.set(normalized, formatted);
        return formatted;
    } catch {
        definitionCache.set(normalized, null);
        return null;
    }
}

function extractWebSearchTrigger(input) {
    const trimmed = input.trim();

    const slashMatch = trimmed.match(/^\/(?:web|search|google|lookup)(?:\s+(.*))?$/i);
    if (slashMatch) {
        return { triggered: true, query: (slashMatch[1] || "").trim() };
    }

    return { triggered: false, query: "" };
}

async function scavengeWeb(query, onStatus = null, signal = null) {
    const searchUrl =
        window.location.protocol === "file:"
            ? "http://127.0.0.1:8000/kezloapi/v1/search"
            : "/kezloapi/v1/search";

    if (onStatus) {
        onStatus(`Searching the web for "${query}"...`);
    }

    try {
        const res = await fetch(searchUrl, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal,
            body: JSON.stringify({ query })
        });
        if (!res.ok) return null;
        const data = await res.json();
        const item = data?.result;
        if (!item || !item.content) return null;

        if (onStatus && item.domain) {
            onStatus(`Reading ${item.domain}...`);
        }

        return {
            text: `${item.title}\n\n${item.content}`,
            sources: Array.isArray(item.sources) ? item.sources : []
        };
    } catch (err) {
        if (err && err.name === "AbortError") {
            return { text: "(Generation stopped)", sources: [] };
        }
        return null;
    }
}

const GREETING_REPLIES = [
    "Hello! Ask me anything—coding, science, history, math, writing, or click + to search the web.",
    "Hi there! What is on your mind today?",
    "Hey! Ready whenever you are.",
    "Greetings! What shall we explore today?"
];

const ACKNOWLEDGMENT_REPLIES = [
    "Got it! Let me know if you need anything else.",
    "Sounds good. What's next?",
    "Alright! I'm here whenever you're ready.",
    "Okay—just let me know how I can help."
];

const KEZLO_RESPONSES = [
    {
        patterns: [/good\s*mornin/i, /^mornin/i],
        replies: [
            "Good morning! Hope your day gets off to a great start.",
            "Morning! What are we tackling today?",
            "Good morning! Ready to learn, model, and adapt whenever you are."
        ]
    },
    {
        patterns: [/good\s*afternoon/i, /^afternoon/i],
        replies: [
            "Good afternoon! How is your day going so far?",
            "Afternoon! Need a hand with anything?"
        ]
    },
    {
        patterns: [/good\s*evenin/i, /^evenin/i],
        replies: [
            "Good evening! Winding down or working late?",
            "Evening! How can I assist you tonight?"
        ]
    },
    {
        patterns: [/good\s*night/i, /^gn+\b/i, /going to sleep/i, /bedtime/i],
        replies: [
            "Good night! Get some good rest.",
            "Sleep well! I'll be right here tomorrow.",
            "Good night! Shutting down non-essential processes—talk soon."
        ]
    },
    {
        patterns: [
            /^(h+i+|h+e+l+o+|h+e+y+|h+o+l+a+|h+i+y+a+|h+o+w+d+y+|y+o+|s+u+p+|w+a+s+u+p+|w+h+a+t+s+u+p+|w+s+p+|g+r+e+e+t+i+n+g+s+)[a-z!?.,\s]*$/i
        ],
        replies: GREETING_REPLIES
    },
    {
        patterns: [/^(?:k+|o+k+(?:a+y+)?|alright|got\s*it|sounds\s*good)[!.,?\s]*$/i],
        replies: ACKNOWLEDGMENT_REPLIES
    },
    {
        patterns: [/who are you/i, /what are you/i, /what is (?:kezlo|kezlo)/i, /your name/i, /introduce yourself/i],
        replies: [
            "I am Kezlo, a locally run assistant with its own API and knowledge library.",
            "I'm Kezlo, a custom local assistant built around its own application service and offline knowledge library."
        ]
    },
    {
        patterns: [/who (made|created|built|programmed|coded) you/i, /your creator/i, /your developer/i],
        replies: [
            "Barry made this.",
            "Barry built me from scratch.",
            "I was created by Barry."
        ]
    },
    {
        patterns: [/flip a coin/i, /heads or tails/i, /coin toss/i],
        replies: [
            () => `I flipped a coin and got: ${Math.random() < 0.5 ? "Heads" : "Tails"}!`,
            () => `It landed on ${Math.random() < 0.5 ? "Heads" : "Tails"}.`
        ]
    },
    {
        patterns: [/roll a die/i, /roll a dice/i, /roll dice/i, /random number/i],
        replies: [
            () => `I rolled a 6-sided die and got: ${Math.floor(Math.random() * 6) + 1}.`,
            () => `Your random number (1–100) is: ${Math.floor(Math.random() * 100) + 1}.`
        ]
    },
    {
        patterns: [
            /\bday\s+or\s+night\b/i,
            /\bnight\s+or\s+day\b/i,
            /\bis\s+it\s+(day|daytime|night|nighttime)\b/i
        ],
        replies: [
            () => {
                const now = new Date();
                const hour = now.getHours();
                const timeStr = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
                const isDay = hour >= 6 && hour < 18;
                return isDay
                    ? `It's currently daytime (${timeStr}).`
                    : `It's currently nighttime (${timeStr}).`;
            }
        ]
    },
    {
        patterns: [/\btime\b/i, /what time is it/i],
        replies: [
            () => `The current time is ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}.`
        ]
    },
    {
        patterns: [/\b(date|today|day is it|what day)\b/i],
        replies: [
            () => `Today is ${new Date().toLocaleDateString([], { weekday: "long", year: "numeric", month: "long", day: "numeric" })}.`
        ]
    }
];

function getEditDistance(a, b) {
    const dp = Array.from({ length: a.length + 1 }, (_, i) => [i]);
    for (let j = 1; j <= b.length; j++) dp[0][j] = j;
    for (let i = 1; i <= a.length; i++) {
        for (let j = 1; j <= b.length; j++) {
            dp[i][j] = a[i - 1] === b[j - 1]
                ? dp[i - 1][j - 1]
                : 1 + Math.min(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1]);
        }
    }
    return dp[a.length][b.length];
}

function matchFuzzyPhrase(input) {
    const normalized = input.toLowerCase().replace(/[^a-z\s]/g, "").replace(/\s+/g, " ").trim();
    if (!normalized || normalized.length < 3 || normalized.length > 14) return null;

    const greetingTargets = ["hello", "howdy", "greetings", "whatsup", "whats up"];
    for (const target of greetingTargets) {
        const maxTypos = target.length >= 6 ? 2 : 1;
        if (getEditDistance(normalized, target) <= maxTypos) {
            return GREETING_REPLIES[Math.floor(Math.random() * GREETING_REPLIES.length)];
        }
    }

    const acknowledgmentTargets = ["alright", "okay", "got it", "sounds good", "sure", "cool"];
    for (const target of acknowledgmentTargets) {
        const maxTypos = target.length >= 6 ? 2 : 1;
        if (getEditDistance(normalized, target) <= maxTypos) {
            return ACKNOWLEDGMENT_REPLIES[Math.floor(Math.random() * ACKNOWLEDGMENT_REPLIES.length)];
        }
    }

    return null;
}

const FALLBACK_RESPONSES = [
    "My neural brain is still loading—try asking again in a second!",
    "Start server.py and open http://127.0.0.1:8000 (instead of double-clicking index.html) so Kezlo's local model can load!"
];

function buildConversationPrompt(userPrompt, history = []) {
    const currentTurn = `User: ${userPrompt}\nKezlo:`;
    if (!Array.isArray(history) || history.length === 0) {
        return currentTurn;
    }

    const maxPromptChars = 320;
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

async function queryWorkerFallback(cleaned, onStream = null, history = []) {
    if (!kezloWorker || !neuralReady) {
        return FALLBACK_RESPONSES[1];
    }

    const reply = await new Promise((resolve) => {
        const id = ++requestCounter;
        pendingRequests.set(id, { resolve, onStream });
        kezloWorker.postMessage({
            type: "ask",
            id,
            prompt: cleaned,
            history,
            maxNewTokens: 240,
            temperature: 0.5,
            topK: 12,
            topP: 0.9
        });
    });

    return reply || "";
}

async function getKezloResponse(input, onStream = null, history = [], options = {}) {
    const cleaned = input.trim();

    if (!cleaned) {
        return "It looks like you sent an empty message. What's on your mind?";
    }

    const searchTrigger = extractWebSearchTrigger(cleaned);
    const shouldSearchWeb = Boolean(options?.forceWebSearch) || searchTrigger.triggered;
    if (shouldSearchWeb) {
        const queryToRun = searchTrigger.triggered ? searchTrigger.query : cleaned;
        if (!queryToRun) {
            return "Type what you want to search for—for example: `How do quantum computers work?`";
        }
        stopKezloGeneration();
        const searchController = new AbortController();
        activeController = searchController;
        try {
            const webFindings = await scavengeWeb(
                queryToRun,
                (statusText) => {
                    if (onStream) onStream(`__SEARCHING__:${statusText}`);
                },
                searchController.signal
            );
            if (webFindings) {
                return webFindings;
            }
            return `I couldn't reach the web search service right now. Make sure \`server.py\` is running and try again.`;
        } finally {
            if (activeController === searchController) {
                activeController = null;
            }
        }
    }

    const mathPrefixStripped = cleaned
        .replace(/^(?:what is|calculate|solve|evaluate|compute)\s+/i, "")
        .replace(/\?+$/, "")
        .trim();
    const mathResult = evaluateMathExpression(mathPrefixStripped);
    if (mathResult !== null) {
        return `${mathPrefixStripped} = ${mathResult}`;
    }

    const trigResult = solveTrigonometry(cleaned);
    if (trigResult !== null) {
        return trigResult;
    }

    const geometryResult = solveGeometry(cleaned);
    if (geometryResult !== null) {
        return geometryResult;
    }

    const statsResult = solveStatistics(cleaned);
    if (statsResult !== null) {
        return statsResult;
    }

    const algebraResult = solveAlgebraEquation(cleaned);
    if (algebraResult !== null) {
        return algebraResult;
    }

    for (const entry of KEZLO_RESPONSES) {
        if (entry.patterns.some((pattern) => pattern.test(cleaned))) {
            const choice = entry.replies[Math.floor(Math.random() * entry.replies.length)];
            return typeof choice === "function" ? choice(cleaned) : choice;
        }
    }

    const fuzzyReply = matchFuzzyPhrase(cleaned);
    if (fuzzyReply) {
        return fuzzyReply;
    }

    const defTarget = extractDefinitionTarget(cleaned);
    if (defTarget) {
        const apiDefinition = await fetchWordDefinition(defTarget);
        if (apiDefinition) {
            return apiDefinition;
        }
    }

    const apiUrl =
        window.location.protocol === "file:"
            ? "http://127.0.0.1:8000/kezloapi/v1/completions"
            : "/kezloapi/v1/completions";

    stopKezloGeneration();
    const controller = new AbortController();
    activeController = controller;

    let accumulated = "";

    try {
        const response = await fetch(apiUrl, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: controller.signal,
            body: JSON.stringify({
                model: "kezlo-1",
                prompt: buildConversationPrompt(cleaned, history),
                max_tokens: 240,
                temperature: 0.5,
                top_k: 12,
                top_p: 0.9,
                stream: true
            })
        });

        if (!response.ok) {
            if (response.status === 404 || response.status === 405 || response.status >= 500) {
                return await queryWorkerFallback(cleaned, onStream, history);
            }
            let errMsg = `Server error (${response.status})`;
            try {
                const errData = await response.json();
                if (errData?.error?.message) errMsg = errData.error.message;
            } catch { }
            return errMsg;
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";

        while (true) {
            const { value, done } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split("\n");
            buffer = lines.pop() || "";

            for (const rawLine of lines) {
                const line = rawLine.trim();
                if (!line.startsWith("data:")) continue;

                const payload = line.slice(5).trim();
                if (payload === "[DONE]") {
                    return accumulated.trim();
                }

                try {
                    const parsed = JSON.parse(payload);
                    const delta = parsed?.choices?.[0]?.text ?? "";
                    if (delta) {
                        accumulated += delta;
                        if (onStream) onStream(accumulated);
                    }
                } catch { }
            }
        }

        return accumulated.trim();
    } catch (err) {
        if (err && err.name === "AbortError") {
            return accumulated.trim();
        }
        return await queryWorkerFallback(cleaned, onStream, history);
    } finally {
        if (activeController === controller) {
            activeController = null;
        }
    }
}