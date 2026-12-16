from __future__ import annotations
import base64, ipaddress, io, re, socket, zipfile
from collections import deque
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urldefrag, unquote
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler

MAX_FILES = 120
MAX_FILE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 2_800_000
MAX_DEPTH = 5
MAX_HOSTS = 8
TIMEOUT = 8
UA = "KezloWebsiteExporter/1.0 (+public-site-static-export)"

class CloneError(ValueError):
    pass

def _public_host(host: str) -> bool:
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except OSError:
        return False
    if not addresses:
        return False
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            return False
    return True

def _validate_url(url: str, allowed_hosts: set[str] | str) -> str:
    if isinstance(allowed_hosts, str):
        allowed_hosts = {allowed_hosts}
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise CloneError("Only public HTTP and HTTPS website URLs are supported.")
    host = parts.hostname.lower().rstrip(".")
    if host not in allowed_hosts:
        raise CloneError("The URL host was not discovered in the website source.")
    if not _public_host(host):
        raise CloneError("The website host does not resolve to a public IP address.")
    return url

def _local_path(url: str, root_host: str | None = None) -> str:
    path = unquote(urlsplit(url).path or "/")
    if path.endswith("/"):
        path += "index.html"
    elif not path.rsplit("/", 1)[-1].count("."):
        path += "/index.html"
    parts = []
    for item in path.split("/"):
        if item in {"", ".", ".."}:
            continue
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", item)[:120]
        if safe.startswith("."):
            safe = "_" + safe
        parts.append(safe or "file")
    result = "/".join(parts) or "index.html"
    if root_host and urlsplit(url).hostname and urlsplit(url).hostname.lower().rstrip(".") != root_host:
        host = re.sub(r"[^A-Za-z0-9._-]", "_", urlsplit(url).hostname.lower())
        result = "_external/" + host + "/" + result
    return result

class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.urls = []
        self.script_urls = set()
    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        for key in ("href", "src", "action", "poster"):
            value = values.get(key)
            if value:
                self.urls.append(value)
                if tag.lower() == "script" and key == "src":
                    self.script_urls.add(value)
        srcset = values.get("srcset", "")
        for entry in srcset.split(","):
            candidate = entry.strip().split(" ")[0]
            if candidate:
                self.urls.append(candidate)

class _SafeRedirect(HTTPRedirectHandler):
    def __init__(self, allowed_hosts):
        super().__init__()
        self.allowed_hosts = allowed_hosts
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(newurl, self.allowed_hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def clone_public_website(start_url: str) -> dict:
    parts = urlsplit(start_url.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise CloneError("Enter a complete website URL beginning with https://")
    root_host = parts.hostname.lower().rstrip(".")
    allowed_hosts = {root_host}
    start_url = _validate_url(start_url.strip(), allowed_hosts)
    queue = deque([(start_url, 0)])
    opener = build_opener(_SafeRedirect(allowed_hosts))
    seen, files, total = set(), {}, 0
    failures = []

    def enqueue(raw: str, base_url: str, depth: int, discover_host: bool = False):
        if not raw or raw.startswith(("#", "data:", "javascript:", "mailto:", "tel:", "blob:", "about:")):
            return
        candidate = urldefrag(urljoin(base_url, raw))[0]
        candidate_parts = urlsplit(candidate)
        if candidate_parts.scheme not in {"http", "https"} or not candidate_parts.hostname:
            return
        host = candidate_parts.hostname.lower().rstrip(".")
        if host not in allowed_hosts:
            if not discover_host or len(allowed_hosts) >= MAX_HOSTS:
                return
            allowed_hosts.add(host)
        queue.append((candidate, depth))

    while queue and len(files) < MAX_FILES:
        url, depth = queue.popleft()
        url, _ = urldefrag(url)
        if url in seen:
            continue
        seen.add(url)
        try:
            _validate_url(url, allowed_hosts)
            request = Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,text/css,application/javascript,*/*;q=0.7"})
            with opener.open(request, timeout=TIMEOUT) as response:
                final_url = response.geturl()
                _validate_url(final_url, allowed_hosts)
                content_type = response.headers.get_content_type().lower()
                data = response.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                failures.append(url + " (file too large)")
                continue
            if total + len(data) > MAX_TOTAL_BYTES:
                failures.append(url + " (site size limit reached)")
                continue
            path = _local_path(final_url, root_host)
            if path in files:
                continue
            files[path] = {"url": final_url, "data": data, "type": content_type}
            total += len(data)
            if depth >= MAX_DEPTH:
                continue
            if content_type in {"text/html", "application/xhtml+xml"}:
                parser = _Links()
                try:
                    parser.feed(data.decode("utf-8", "replace"))
                except Exception:
                    continue
                for raw in parser.urls:
                    candidate = urljoin(final_url, raw)
                    candidate_host = (urlsplit(candidate).hostname or "").lower().rstrip(".")
                    same_host = candidate_host == root_host
                    enqueue(raw, final_url, depth + 1, discover_host=(raw in parser.script_urls) or same_host)
            elif content_type in {"text/css", "application/javascript", "text/javascript", "application/x-javascript", "text/ecmascript"}:
                text = data.decode("utf-8", "replace")
                patterns = [r"url\(\s*[\"']?([^\"')]+)", r"@import\s+(?:url\()?\s*[\"']([^\"']+)", r"sourceMappingURL=([^\s*]+)"]
                if "javascript" in content_type or "ecmascript" in content_type:
                    patterns.extend([
                        r"(?:fetch|import|importScripts|from|require|open|Worker|SharedWorker|new URL|axios\.get|axios\.post)\s*\(?\s*[\"']([^\"']+)",
                        r"(?:src|href|url|endpoint|apiUrl|baseURL)\s*[:=]\s*[\"']([^\"']+)",
                        r"[\"'](https?://[^\"'\s<>]+)[\"']",
                        r"[\"'](//[^\"'\s<>]+)[\"']"
                    ])
                discovered = set()
                for pattern in patterns:
                    for raw in re.findall(pattern, text, re.I):
                        raw = raw.strip().rstrip(";,)")
                        if raw in discovered:
                            continue
                        discovered.add(raw)
                        candidate = urljoin(final_url, raw)
                        candidate_host = (urlsplit(candidate).hostname or "").lower().rstrip(".")
                        enqueue(raw, final_url, depth + 1, discover_host=("javascript" in content_type or "ecmascript" in content_type) and bool(candidate_host))
        except Exception as exc:
            failures.append(f"{url} ({type(exc).__name__})")

    url_to_path = {item["url"]: path for path, item in files.items()}
    replacements = sorted(url_to_path.items(), key=lambda pair: len(pair[0]), reverse=True)
    for path, item in files.items():
        if item["type"] not in {"text/html", "application/xhtml+xml", "text/css", "application/javascript", "text/javascript", "application/x-javascript", "text/ecmascript"}:
            continue
        try:
            text = item["data"].decode("utf-8")
        except UnicodeDecodeError:
            continue
        for absolute, target_path in replacements:
            relative = __import__("posixpath").relpath(target_path, __import__("posixpath").dirname(path) or ".")
            relative = relative if relative.startswith(".") else "./" + relative
            text = text.replace(absolute, relative)
        item["data"] = text.encode("utf-8")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, item in files.items():
            archive.writestr(path, item["data"])
        archive.writestr("KEZLO-CLONE-REPORT.txt", "Static public-site export. The crawler also follows URLs discovered in JavaScript and CSS, including public external hosts explicitly referenced by those sources. Dynamic server code, databases, private assets, authenticated pages, and browser-generated runtime requests are not included.\nFiles downloaded: %d\nHosts visited: %d\nTotal bytes: %d\nFailed/skipped: %d\n" % (len(files), len(allowed_hosts), total, len(failures)))
    return {"filename": re.sub(r"[^A-Za-z0-9._-]", "_", root_host) + "-website.zip", "files": len(files), "bytes": total, "hosts": len(allowed_hosts), "zip_base64": base64.b64encode(output.getvalue()).decode("ascii"), "warnings": failures[:15]}
