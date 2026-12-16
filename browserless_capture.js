const encoder = new TextEncoder();
const decoder = new TextDecoder("utf-8");

function normalizeHost(value) {
  return String(value || "").toLowerCase().replace(/^\[|\]$/g, "").replace(/\.$/, "");
}

function isPublicIPv4(value) {
  const parts = value.split(".");
  if (parts.length !== 4) return false;
  const bytes = parts.map(part => /^\d{1,3}$/.test(part) ? Number(part) : -1);
  if (bytes.some(part => part < 0 || part > 255)) return false;
  const [a, b, c] = bytes;
  const blocked =
    a === 0 || a === 10 || a === 127 ||
    (a === 100 && b >= 64 && b <= 127) ||
    (a === 169 && b === 254) ||
    (a === 172 && b >= 16 && b <= 31) ||
    (a === 192 && b === 168) ||
    (a === 192 && b === 0 && c === 0) ||
    (a === 192 && b === 0 && c === 2) ||
    (a === 192 && b === 88 && c === 99) ||
    (a === 198 && (b === 18 || b === 19)) ||
    (a === 198 && b === 51 && c === 100) ||
    (a === 203 && b === 0 && c === 113) ||
    a >= 224;
  return !blocked;
}

function isPublicIPv6(value) {
  const host = value.toLowerCase();
  if (!host.includes(":")) return false;
  if (host.startsWith("::ffff:") || host.startsWith("2001:db8:") || host.startsWith("2001:10:") || host.startsWith("2002:") || host.startsWith("3fff:")) return false;
  const first = Number.parseInt(host.split(":", 1)[0] || "0", 16);
  return Number.isFinite(first) && first >= 0x2000 && first <= 0x3fff;
}

function isPublicAddress(value) {
  const host = normalizeHost(value);
  return host.includes(":") ? isPublicIPv6(host) : isPublicIPv4(host);
}

const dnsCache = new Map();
async function isPublicHost(hostname) {
  const host = normalizeHost(hostname);
  if (!host || host === "localhost" || host.endsWith(".localhost") || host.endsWith(".local") || host.endsWith(".internal") || host.endsWith(".test") || host.endsWith(".invalid")) return false;
  if (/^\d+(?:\.\d+){3}$/.test(host) || host.includes(":")) return isPublicAddress(host);
  if (!dnsCache.has(host)) {
    dnsCache.set(host, (async () => {
      try {
        const queries = await Promise.all([1, 28].map(type => fetch(`https://dns.google/resolve?name=${encodeURIComponent(host)}&type=${type}`, {
          headers: { accept: "application/dns-json" },
          signal: AbortSignal.timeout(2500)
        })));
        if (queries.some(response => !response.ok)) return false;
        const payloads = await Promise.all(queries.map(response => response.json()));
        const addresses = payloads.flatMap(payload => Array.isArray(payload.Answer) ? payload.Answer.filter(answer => answer.type === 1 || answer.type === 28).map(answer => answer.data) : []);
        return addresses.length > 0 && addresses.every(isPublicAddress);
      } catch {
        return false;
      }
    })());
  }
  return dnsCache.get(host);
}

function cleanUrl(value) {
  const parsed = new URL(value);
  parsed.hash = "";
  return parsed.toString();
}

function safeSegment(value) {
  const cleaned = value.replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 120);
  return cleaned.startsWith(".") ? `_${cleaned}` : cleaned || "file";
}

function dirname(value) {
  const index = value.lastIndexOf("/");
  return index < 0 ? "." : index === 0 ? "/" : value.slice(0, index);
}

function basename(value) {
  return value.slice(value.lastIndexOf("/") + 1);
}

function extension(value) {
  const name = basename(value);
  const index = name.lastIndexOf(".");
  return index > 0 ? name.slice(index) : "";
}

function relativePath(fromDirectory, targetPath) {
  const fromParts = fromDirectory === "." || fromDirectory === "/" ? [] : fromDirectory.split("/").filter(Boolean);
  const targetParts = targetPath.split("/").filter(Boolean);
  let common = 0;
  while (common < fromParts.length && common < targetParts.length && fromParts[common] === targetParts[common]) common++;
  return [...Array(fromParts.length - common).fill(".."), ...targetParts.slice(common)].join("/");
}

function responsePath(value, rootHost) {
  const parsed = new URL(value);
  let pathname = parsed.pathname || "/";
  try { pathname = decodeURIComponent(pathname); } catch {}
  if (pathname.endsWith("/")) pathname += "index.html";
  else if (!pathname.split("/").pop().includes(".")) pathname += "/index.html";
  const segments = pathname.split("/").filter(part => part && part !== "." && part !== "..").map(safeSegment);
  let result = segments.join("/") || "index.html";
  if (normalizeHost(parsed.hostname) !== rootHost) result = `_external/${safeSegment(normalizeHost(parsed.hostname))}/${result}`;
  if (parsed.search) {
    const query = parsed.search.slice(1).replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 90);
    const directory = dirname(result);
    const filename = basename(result);
    const ext = extension(result);
    const changed = ext ? `${filename.slice(0, -ext.length)}__q_${query}${ext}` : `${filename}__q_${query}`;
    result = directory === "." ? changed : `${directory}/${changed}`;
  }
  return result;
}

function asBytes(value) {
  if (value instanceof Uint8Array) return value;
  if (value instanceof ArrayBuffer) return new Uint8Array(value);
  if (ArrayBuffer.isView(value)) return new Uint8Array(value.buffer, value.byteOffset, value.byteLength);
  return encoder.encode(String(value ?? ""));
}

function concatBytes(parts) {
  const total = parts.reduce((size, part) => size + part.length, 0);
  const result = new Uint8Array(total);
  let offset = 0;
  for (const part of parts) {
    result.set(part, offset);
    offset += part.length;
  }
  return result;
}

function crc32(data) {
  let crc = 0xffffffff;
  for (let index = 0; index < data.length; index++) {
    crc ^= data[index];
    for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function zipFiles(files) {
  const localParts = [];
  const centralParts = [];
  let offset = 0;
  const date = new Date();
  const year = Math.min(2107, Math.max(1980, date.getFullYear()));
  const dosTime = (date.getHours() << 11) | (date.getMinutes() << 5) | Math.floor(date.getSeconds() / 2);
  const dosDate = ((year - 1980) << 9) | ((date.getMonth() + 1) << 5) | date.getDate();

  for (const [filename, rawData] of files) {
    const name = encoder.encode(filename.replace(/\\/g, "/"));
    const data = asBytes(rawData);
    const checksum = crc32(data);
    const local = new Uint8Array(30);
    const localView = new DataView(local.buffer);
    localView.setUint32(0, 0x04034b50, true);
    localView.setUint16(4, 20, true);
    localView.setUint16(6, 0x0800, true);
    localView.setUint16(8, 0, true);
    localView.setUint16(10, dosTime, true);
    localView.setUint16(12, dosDate, true);
    localView.setUint32(14, checksum, true);
    localView.setUint32(18, data.length, true);
    localView.setUint32(22, data.length, true);
    localView.setUint16(26, name.length, true);
    localView.setUint16(28, 0, true);
    localParts.push(local, name, data);

    const central = new Uint8Array(46);
    const centralView = new DataView(central.buffer);
    centralView.setUint32(0, 0x02014b50, true);
    centralView.setUint16(4, 20, true);
    centralView.setUint16(6, 20, true);
    centralView.setUint16(8, 0x0800, true);
    centralView.setUint16(10, 0, true);
    centralView.setUint16(12, dosTime, true);
    centralView.setUint16(14, dosDate, true);
    centralView.setUint32(16, checksum, true);
    centralView.setUint32(20, data.length, true);
    centralView.setUint32(24, data.length, true);
    centralView.setUint16(28, name.length, true);
    centralView.setUint16(30, 0, true);
    centralView.setUint16(32, 0, true);
    centralView.setUint16(34, 0, true);
    centralView.setUint16(36, 0, true);
    centralView.setUint32(38, 0, true);
    centralView.setUint32(42, offset, true);
    centralParts.push(central, name);
    offset += local.length + name.length + data.length;
  }

  const centralDirectory = concatBytes(centralParts);
  const end = new Uint8Array(22);
  const endView = new DataView(end.buffer);
  endView.setUint32(0, 0x06054b50, true);
  endView.setUint16(4, 0, true);
  endView.setUint16(6, 0, true);
  endView.setUint16(8, files.length, true);
  endView.setUint16(10, files.length, true);
  endView.setUint32(12, centralDirectory.length, true);
  endView.setUint32(16, offset, true);
  endView.setUint16(20, 0, true);
  return concatBytes([...localParts, centralDirectory, end]);
}

function sameSiteHost(hostname, rootHost) {
  const host = normalizeHost(hostname);
  if (host === rootHost) return true;
  if (rootHost.startsWith("www.")) return host === rootHost.slice(4);
  return host === `www.${rootHost}`;
}

export default async ({ page, context }) => {
  const startUrl = String(context.startUrl || "");
  const root = new URL(startUrl);
  const rootHost = normalizeHost(root.hostname);
  const maxPages = Math.max(1, Math.min(Number(context.maxPages) || 80, 80));
  const maxResources = Math.max(1, Math.min(Number(context.maxResources) || 500, 500));
  const maxFileBytes = Math.max(100000, Math.min(Number(context.maxFileBytes) || 2900000, 2900000));
  const maxTotalBytes = Math.max(100000, Math.min(Number(context.maxTotalBytes) || 2900000, 2900000));
  const maxRuntimeMs = Math.max(10000, Math.min(Number(context.maxRuntimeMs) || 45000, 48000));
  const navigationTimeout = Math.max(5000, Math.min(Number(context.navigationTimeout) || 18000, 25000));
  const started = Date.now();
  const deadline = started + maxRuntimeMs;
  const queue = [cleanUrl(startUrl)];
  const queued = new Set(queue);
  const visited = new Set();
  const files = new Map();
  const seenResponses = new Set();
  const failures = [];
  const allowedHosts = new Set([rootHost]);
  const pendingCaptures = new Set();
  let totalBytes = 0;
  let capturedResources = 0;
  let requestCount = 0;

  function saveFile(url, data, contentType) {
    if (Date.now() > deadline || files.size >= maxResources) return false;
    const bytes = asBytes(data);
    if (bytes.length > maxFileBytes) {
      failures.push(`${url} (file too large)`);
      return false;
    }
    const outputPath = responsePath(url, rootHost);
    const previous = files.get(outputPath);
    const newTotal = totalBytes - (previous ? previous.data.length : 0) + bytes.length;
    if (newTotal > maxTotalBytes) {
      failures.push(`${url} (site size limit reached)`);
      return false;
    }
    files.set(outputPath, { url, data: bytes, type: contentType });
    totalBytes = newTotal;
    return true;
  }

  async function captureResponse(response) {
    const request = response.request();
    const requestUrl = cleanUrl(response.url());
    if (!requestUrl || !["GET", "HEAD"].includes(request.method()) || seenResponses.has(requestUrl)) return;
    seenResponses.add(requestUrl);
    if (Date.now() > deadline || files.size >= maxResources) return;
    const status = response.status();
    if (status < 200 || status >= 400 || ["websocket", "eventsource"].includes(request.resourceType())) return;
    const headers = response.headers();
    const contentType = String(headers["content-type"] || "application/octet-stream").split(";", 1)[0].trim().toLowerCase();
    const declaredLength = Number(headers["content-length"] || 0);
    if (declaredLength > maxFileBytes) {
      failures.push(`${requestUrl} (file too large)`);
      return;
    }
    const body = await response.buffer();
    if (saveFile(requestUrl, body, contentType)) capturedResources++;
  }

  function trackCapture(response) {
    const task = captureResponse(response).catch(error => {
      if (failures.length < 100) failures.push(`${response.url()} (${error && error.name ? error.name : "CaptureError"})`);
    });
    pendingCaptures.add(task);
    task.finally(() => pendingCaptures.delete(task));
  }

  async function flushCaptures() {
    while (pendingCaptures.size && Date.now() < deadline) {
      await Promise.race([Promise.allSettled(Array.from(pendingCaptures)), new Promise(resolve => setTimeout(resolve, 100))]);
    }
  }

  try {
    await page.setViewport({ width: 1440, height: 1000 });
    page.setDefaultNavigationTimeout(navigationTimeout);
    page.setDefaultTimeout(5000);
    await page.setRequestInterception(true);
    page.on("request", request => {
      const task = (async () => {
        const rawUrl = request.url();
        if (/^(data|blob|about):/i.test(rawUrl)) return request.continue();
        const parsed = new URL(rawUrl);
        if (!["http:", "https:"].includes(parsed.protocol) || parsed.username || parsed.password) return request.abort();
        if (!["GET", "HEAD"].includes(request.method())) return request.abort();
        const hostname = normalizeHost(parsed.hostname);
        if (request.isNavigationRequest() && request.frame() === page.mainFrame() && !sameSiteHost(hostname, rootHost)) return request.abort();
        if (!allowedHosts.has(hostname) && allowedHosts.size >= 24) return request.abort();
        if (!(await isPublicHost(hostname))) return request.abort();
        allowedHosts.add(hostname);
        requestCount++;
        return request.continue();
      })();
      task.catch(() => request.abort().catch(() => {}));
    });
    page.on("response", trackCapture);
    page.on("popup", popup => popup.close().catch(() => {}));

    while (queue.length && visited.size < maxPages && Date.now() < deadline) {
      const target = queue.shift();
      if (visited.has(target)) continue;
      visited.add(target);
      try {
        await page.goto(target, { waitUntil: "domcontentloaded", timeout: navigationTimeout });
        try { await page.waitForNetworkIdle({ idleTime: 500, timeout: 2500 }); } catch {}
        for (const fraction of [0.35, 0.7, 1]) {
          if (Date.now() >= deadline) break;
          await page.evaluate(value => window.scrollTo(0, Math.max(0, document.body.scrollHeight * value)), fraction).catch(() => {});
          await new Promise(resolve => setTimeout(resolve, 300));
        }
        await page.evaluate(() => window.scrollTo(0, 0)).catch(() => {});
        await new Promise(resolve => setTimeout(resolve, 150));
        const renderedUrl = cleanUrl(page.url());
        const renderedHtml = await page.content();
        saveFile(renderedUrl, encoder.encode(renderedHtml), "text/html");
        const links = await page.$$eval("a[href]", nodes => nodes.map(node => node.href).filter(Boolean)).catch(() => []);
        for (const link of links) {
          try {
            const absolute = cleanUrl(link);
            const parsed = new URL(absolute);
            if (["http:", "https:"].includes(parsed.protocol) && sameSiteHost(parsed.hostname, rootHost) && !queued.has(absolute) && queued.size < maxPages * 4) {
              queued.add(absolute);
              queue.push(absolute);
            }
          } catch {}
        }
        await flushCaptures();
      } catch (error) {
        if (failures.length < 100) failures.push(`${target} (${error && error.name ? error.name : "NavigationError"})`);
      }
    }
    await flushCaptures();
  } catch (error) {
    return { ok: false, code: "browser_capture_failed", error: error && error.message ? String(error.message).slice(0, 300) : "The hosted browser could not complete the capture." };
  }

  if (!files.size) return { ok: false, code: "no_files", error: "The hosted browser could not capture any public website files. The site may block automated browsing, require authentication, or have failed to load." };

  const urlToPath = new Map();
  for (const [filename, item] of files) urlToPath.set(item.url, filename);
  const replacements = Array.from(urlToPath.entries()).sort((a, b) => b[0].length - a[0].length);
  const textTypes = new Set(["text/html", "application/xhtml+xml", "text/css", "application/javascript", "text/javascript", "application/x-javascript", "text/ecmascript", "application/json", "application/manifest+json", "image/svg+xml"]);
  for (const [filename, item] of files) {
    if (!textTypes.has(item.type)) continue;
    let text;
    try { text = decoder.decode(item.data); } catch { continue; }
    for (const [absoluteUrl, targetPath] of replacements) {
      let relative = relativePath(dirname(filename) || ".", targetPath);
      if (!relative.startsWith(".")) relative = `./${relative}`;
      text = text.split(absoluteUrl).join(relative);
    }
    item.data = encoder.encode(text);
  }

  const browserVersion = await page.browser().version().catch(() => "Hosted Chromium");
  const report = {
    mode: "browser-rendered static export",
    browser_engine: "Hosted Chromium via Browserless Function API",
    browser_version: browserVersion,
    start_url: startUrl,
    pages_visited: visited.size,
    resources_captured: files.size,
    response_resources_captured: capturedResources,
    request_count: requestCount,
    hosts_captured: allowedHosts.size,
    bytes_captured: totalBytes,
    runtime_seconds: Math.round((Date.now() - started) / 100) / 10,
    limitations: [
      "Server-side code, databases, secrets, private pages, authenticated sessions, and POST/PUT/DELETE side effects are not exported.",
      "WebSockets, streaming APIs, browser storage, service-worker state, and some runtime-generated content cannot be reproduced as a static ZIP.",
      "External top-level navigation is not followed; public external resources requested by pages may be captured."
    ],
    warnings: failures.slice(0, 100)
  };
  files.set("KEZLO-CLONE-REPORT.json", { url: "KEZLO-CLONE-REPORT.json", data: encoder.encode(JSON.stringify(report, null, 2)), type: "application/json" });
  return zipFiles(Array.from(files.entries()).map(([filename, item]) => [filename, item.data]));
};
