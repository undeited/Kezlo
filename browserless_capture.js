import { lookup } from "node:dns/promises";
import { BlockList, isIP } from "node:net";
import path from "node:path";

const blockedIPv4 = new BlockList();
for (const [network, prefix] of [
  ["0.0.0.0", 8], ["10.0.0.0", 8], ["100.64.0.0", 10], ["127.0.0.0", 8],
  ["169.254.0.0", 16], ["172.16.0.0", 12], ["192.0.0.0", 24], ["192.0.2.0", 24],
  ["192.88.99.0", 24], ["192.168.0.0", 16], ["198.18.0.0", 15], ["198.51.100.0", 24],
  ["203.0.113.0", 24], ["224.0.0.0", 4], ["240.0.0.0", 4]
]) blockedIPv4.addSubnet(network, prefix, "ipv4");
const globalIPv6 = new BlockList();
globalIPv6.addSubnet("2000::", 3, "ipv6");
const blockedIPv6 = new BlockList();
for (const [network, prefix] of [["2001:db8::", 32], ["2001:10::", 28], ["2002::", 16], ["3fff::", 20]]) blockedIPv6.addSubnet(network, prefix, "ipv6");

function isPublicAddress(value) {
  const address = value.startsWith("[") && value.endsWith("]") ? value.slice(1, -1) : value;
  const family = isIP(address);
  if (family === 4) return !blockedIPv4.check(address, "ipv4");
  if (family === 6) return globalIPv6.check(address, "ipv6") && !blockedIPv6.check(address, "ipv6");
  return false;
}

const dnsCache = new Map();
async function isPublicHost(hostname) {
  const host = hostname.toLowerCase().replace(/^\[|\]$/g, "").replace(/\.$/, "");
  if (isIP(host)) return isPublicAddress(host);
  if (!dnsCache.has(host)) {
    dnsCache.set(host, lookup(host, { all: true, verbatim: true }).then(records => records.length > 0 && records.every(item => isPublicAddress(item.address))).catch(() => false));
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

function responsePath(value, rootHost) {
  const parsed = new URL(value);
  let pathname = parsed.pathname || "/";
  try { pathname = decodeURIComponent(pathname); } catch {}
  if (pathname.endsWith("/")) pathname += "index.html";
  else if (!pathname.split("/").pop().includes(".")) pathname += "/index.html";
  const segments = pathname.split("/").filter(part => part && part !== "." && part !== "..").map(safeSegment);
  let result = segments.join("/") || "index.html";
  if (parsed.hostname.toLowerCase().replace(/\.$/, "") !== rootHost) result = `_external/${safeSegment(parsed.hostname.toLowerCase())}/${result}`;
  if (parsed.search) {
    const query = parsed.search.slice(1).replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 90);
    const directory = path.posix.dirname(result);
    const filename = path.posix.basename(result);
    const extension = path.posix.extname(filename);
    const changed = extension ? `${filename.slice(0, -extension.length)}__q_${query}${extension}` : `${filename}__q_${query}`;
    result = directory === "." ? changed : `${directory}/${changed}`;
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
  const dosTime = (date.getHours() << 11) | (date.getMinutes() << 5) | Math.floor(date.getSeconds() / 2);
  const dosDate = ((Math.max(1980, date.getFullYear()) - 1980) << 9) | ((date.getMonth() + 1) << 5) | date.getDate();
  for (const [filename, rawData] of files) {
    const name = Buffer.from(filename.replace(/\\/g, "/"), "utf8");
    const data = Buffer.isBuffer(rawData) ? rawData : Buffer.from(rawData);
    const checksum = crc32(data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0x0800, 6);
    local.writeUInt16LE(0, 8);
    local.writeUInt16LE(dosTime, 10);
    local.writeUInt16LE(dosDate, 12);
    local.writeUInt32LE(checksum, 14);
    local.writeUInt32LE(data.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(name.length, 26);
    local.writeUInt16LE(0, 28);
    localParts.push(local, name, data);

    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0x0800, 8);
    central.writeUInt16LE(0, 10);
    central.writeUInt16LE(dosTime, 12);
    central.writeUInt16LE(dosDate, 14);
    central.writeUInt32LE(checksum, 16);
    central.writeUInt32LE(data.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(name.length, 28);
    central.writeUInt16LE(0, 30);
    central.writeUInt16LE(0, 32);
    central.writeUInt16LE(0, 34);
    central.writeUInt16LE(0, 36);
    central.writeUInt32LE(0, 38);
    central.writeUInt32LE(offset, 42);
    centralParts.push(central, name);
    offset += local.length + name.length + data.length;
  }
  const centralDirectory = Buffer.concat(centralParts);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(0, 4);
  end.writeUInt16LE(0, 6);
  end.writeUInt16LE(files.length, 8);
  end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(centralDirectory.length, 12);
  end.writeUInt32LE(offset, 16);
  end.writeUInt16LE(0, 20);
  return Buffer.concat([...localParts, centralDirectory, end]);
}

export default async ({ page, context }) => {
  const startUrl = String(context.startUrl || "");
  const root = new URL(startUrl);
  const rootHost = root.hostname.toLowerCase().replace(/\.$/, "");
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
    const buffer = Buffer.isBuffer(data) ? data : Buffer.from(data);
    if (buffer.length > maxFileBytes) {
      failures.push(`${url} (file too large)`);
      return false;
    }
    const outputPath = responsePath(url, rootHost);
    const previous = files.get(outputPath);
    const newTotal = totalBytes - (previous ? previous.data.length : 0) + buffer.length;
    if (newTotal > maxTotalBytes) {
      failures.push(`${url} (site size limit reached)`);
      return false;
    }
    files.set(outputPath, { url, data: buffer, type: contentType });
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
        if (request.isNavigationRequest() && request.frame() === page.mainFrame() && parsed.hostname.toLowerCase().replace(/\.$/, "") !== rootHost) return request.abort();
        if (!allowedHosts.has(parsed.hostname.toLowerCase().replace(/\.$/, "")) && allowedHosts.size >= 24) return request.abort();
        if (!(await isPublicHost(parsed.hostname))) return request.abort();
        allowedHosts.add(parsed.hostname.toLowerCase().replace(/\.$/, ""));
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
        saveFile(renderedUrl, Buffer.from(renderedHtml, "utf8"), "text/html");
        const links = await page.$$eval("a[href]", nodes => nodes.map(node => node.href).filter(Boolean)).catch(() => []);
        for (const link of links) {
          try {
            const absolute = cleanUrl(link);
            const parsed = new URL(absolute);
            if (["http:", "https:"].includes(parsed.protocol) && parsed.hostname.toLowerCase().replace(/\.$/, "") === rootHost && !queued.has(absolute) && queued.size < maxPages * 4) {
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
    try { text = item.data.toString("utf8"); } catch { continue; }
    for (const [absoluteUrl, targetPath] of replacements) {
      let relative = path.posix.relative(path.posix.dirname(filename) || ".", targetPath);
      if (!relative.startsWith(".")) relative = `./${relative}`;
      text = text.split(absoluteUrl).join(relative);
    }
    item.data = Buffer.from(text, "utf8");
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
  files.set("KEZLO-CLONE-REPORT.json", { url: "KEZLO-CLONE-REPORT.json", data: Buffer.from(JSON.stringify(report, null, 2), "utf8"), type: "application/json" });
  return zipFiles(Array.from(files.entries()).map(([filename, item]) => [filename, item.data]));
};
