"""Fetch public web pages and extract their readable content and site icons."""

from __future__ import annotations

from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
import ssl

from .utils import clean_text, is_public_http_url, safe_favicon_url

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MAX_PAGE_BYTES = 1_500_000
MAX_PAGE_TEXT = 2_400

try:
    import certifi
    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()


class SafeRedirectHandler(HTTPRedirectHandler):
    """Validate redirect targets too, so a public result cannot redirect locally."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_public_http_url(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class PageParser(HTMLParser):
    """Extract title, description, favicon, and useful article/body text."""

    SKIP_TAGS = {
        "script", "style", "noscript", "svg", "iframe", "canvas", "nav",
        "footer", "header", "aside", "form", "button", "select", "option",
        "template", "dialog",
    }
    BLOCK_TAGS = {
        "article", "main", "section", "p", "h1", "h2", "h3", "h4", "h5",
        "h6", "li", "blockquote", "pre", "td", "th", "br", "div",
    }
    TEXT_TAGS = {
        "article", "main", "section", "p", "h1", "h2", "h3", "h4", "h5",
        "h6", "li", "blockquote", "pre", "td", "th",
    }

    def __init__(self, page_url: str):
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.title_parts: list[str] = []
        self.og_title = ""
        self.description = ""
        self.favicon = ""
        self.image_urls: list[str] = []
        self.text_parts: list[str] = []
        self.tag_stack: list[str] = []
        self.skip_stack: list[str] = []
        self.title_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attrs = dict(attrs)

        if tag == "title":
            self.title_depth += 1
        if tag == "meta":
            name = (attrs.get("name") or attrs.get("property") or "").lower()
            if name in {"description", "og:description", "twitter:description"} and not self.description:
                self.description = clean_text(attrs.get("content", ""))[:500]
            if name in {"og:title", "twitter:title"} and not self.og_title:
                self.og_title = clean_text(attrs.get("content", ""))
            if name in {"og:image", "og:image:url", "twitter:image", "twitter:image:src"}:
                candidate = (attrs.get("content") or "").strip()
                image_url = urljoin(self.page_url, candidate)
                if candidate and is_public_http_url(image_url, resolve_host=False) and image_url not in self.image_urls:
                    self.image_urls.append(image_url)
        if tag == "img":
            candidate = (attrs.get("src") or attrs.get("data-src") or attrs.get("data-original") or "").strip()
            if not candidate and attrs.get("srcset"):
                candidate = attrs["srcset"].split(",", 1)[0].strip().split(" ", 1)[0]
            image_url = urljoin(self.page_url, candidate)
            if candidate and is_public_http_url(image_url, resolve_host=False) and image_url not in self.image_urls:
                self.image_urls.append(image_url)
        if len(self.image_urls) > 12:
            self.image_urls = self.image_urls[:12]
        if tag == "link":
            rel = set((attrs.get("rel") or "").lower().split())
            if rel.intersection({"icon", "shortcut"}) and attrs.get("href") and not self.favicon:
                self.favicon = urljoin(self.page_url, attrs["href"])

        if tag in self.SKIP_TAGS:
            self.skip_stack.append(tag)
        self.tag_stack.append(tag)
        if tag in self.BLOCK_TAGS and not self.skip_stack:
            self.text_parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "title" and self.title_depth:
            self.title_depth -= 1
        if tag in self.SKIP_TAGS and self.skip_stack:
            # Pop through the matching skipped element; malformed HTML is common.
            for index in range(len(self.skip_stack) - 1, -1, -1):
                if self.skip_stack[index] == tag:
                    del self.skip_stack[index:]
                    break
        for index in range(len(self.tag_stack) - 1, -1, -1):
            if self.tag_stack[index] == tag:
                del self.tag_stack[index:]
                break
        if tag in self.BLOCK_TAGS and not self.skip_stack:
            self.text_parts.append("\n")

    def handle_data(self, data):
        if self.title_depth:
            piece = clean_text(data)
            if piece:
                self.title_parts.append(piece)
            return
        if self.skip_stack:
            return
        if any(tag in self.TEXT_TAGS for tag in self.tag_stack):
            piece = clean_text(data)
            if piece:
                self.text_parts.append(piece)

    def result(self):
        title = clean_text(" ".join(self.title_parts)) or self.og_title
        text = clean_text(" ".join(self.text_parts))
        # Keep useful multi-paragraph separation after normalization.
        if not text:
            text = clean_text(" ".join(self.text_parts))
        return {
            "title": title[:140],
            "description": self.description,
            "favicon_url": safe_favicon_url(self.favicon, self.page_url),
            "image_urls": self.image_urls[:8],
            "text": text[:MAX_PAGE_TEXT],
        }


def fetch_html(url: str, timeout: float = 6.5, allow_xml: bool = False) -> tuple[str, str] | None:
    """Fetch a bounded HTML document from a publicly routable URL."""
    if not is_public_http_url(url):
        return None

    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": (
                "text/html,application/xhtml+xml,application/rss+xml,application/xml,text/xml;q=0.9"
                if allow_xml else "text/html,application/xhtml+xml;q=0.9"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "DNT": "1",
        },
    )
    try:
        # Use the configured certifi context when it is available.
        from urllib.request import HTTPSHandler
        opener = build_opener(SafeRedirectHandler(), HTTPSHandler(context=SSL_CONTEXT))
        with opener.open(request, timeout=timeout) as response:
            final_url = response.geturl()
            if not is_public_http_url(final_url):
                return None
            content_type = (response.headers.get("Content-Type") or "").lower()
            accepted_types = ("text/html", "application/xhtml+xml")
            if allow_xml:
                accepted_types += ("application/rss+xml", "application/xml", "text/xml")
            if not any(kind in content_type for kind in accepted_types):
                return None
            raw = response.read(MAX_PAGE_BYTES + 1)
            if len(raw) > MAX_PAGE_BYTES:
                raw = raw[:MAX_PAGE_BYTES]
            charset = response.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, errors="replace"), final_url
    except Exception:
        return None


def scrape_page(source: dict) -> dict:
    """Enrich a Google result with page text, canonical title, and favicon."""
    url = source.get("url", "")
    fallback_icon = safe_favicon_url("", url)
    page = fetch_html(url)
    enriched = dict(source)
    enriched.update({
        "search_url": url,
        "favicon_url": source.get("favicon_url") or fallback_icon,
        "scraped": False,
        "page_text": "",
        "description": "",
        "image_urls": [],
    })
    if not page:
        return enriched

    raw_html, final_url = page
    parser = PageParser(final_url)
    try:
        parser.feed(raw_html)
        parser.close()
        details = parser.result()
    except Exception:
        return enriched

    parsed = urlparse(final_url)
    enriched["url"] = final_url
    enriched["domain"] = (parsed.hostname or source.get("domain") or "").removeprefix("www.")
    enriched["title"] = details["title"] or source.get("title") or enriched["domain"]
    enriched["favicon_url"] = details["favicon_url"] or enriched["favicon_url"]
    enriched["description"] = details["description"] or source.get("snippet", "")
    enriched["image_urls"] = details.get("image_urls", [])
    enriched["page_text"] = details["text"]
    enriched["scraped"] = bool(details["text"])
    return enriched
