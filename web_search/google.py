"""Google result-page parsing helpers."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse

from .utils import clean_text


def extract_destination_url(raw_href: str) -> str:
    href = html.unescape((raw_href or "").strip())
    if href.startswith("/url?"):
        qs = parse_qs(urlparse(href).query)
        href = unquote((qs.get("q") or qs.get("url") or [""])[0])
    if not href.startswith(("http://", "https://")):
        return ""
    host = (urlparse(href).hostname or "").lower()
    blocked_hosts = {
        "google.com", "www.google.com", "google.co.uk", "gstatic.com",
        "www.gstatic.com", "googleapis.com", "googleusercontent.com",
    }
    if host in blocked_hosts or host.endswith((".google.com", ".gstatic.com", ".googleapis.com")):
        return ""
    if host == "youtube.com" and "/results" in urlparse(href).path:
        return ""
    return href


def extract_ai_overview_and_snippets(page_html: str):
    ai_blocks = []
    overview_markers = [
        r'<div[^>]+(?:data-attrid="SGE[^"]*"|data-al="[^"]*"|jsname="txosbe")[^>]*>([\s\S]{80,4500}?)</div>\s*</div>',
        r"(?:AI Overview|Generative AI is experimental)[\s\S]{0,300}?<div[^>]*>([\s\S]{80,4000}?)</div>",
    ]
    for pattern in overview_markers:
        for match in re.findall(pattern, page_html, flags=re.IGNORECASE):
            cleaned = clean_text(re.sub(r"<[^>]+>", " ", match))
            cleaned = re.sub(
                r"^(?:AI Overview|Show more|Learn more|Generative AI is experimental)\s*",
                "", cleaned, flags=re.IGNORECASE,
            ).strip()
            if len(cleaned) >= 45 and cleaned not in ai_blocks:
                ai_blocks.append(cleaned[:1400])

    direct_cards = []
    card_patterns = [
        r'<div[^>]+class="[^"]*\b(?:Z0LcW|hgKElc|LGOjhe|IZ6rdc|ayqGOc|wDYxhc|BNeawe iBp4i AP7Wnd|BNeawe s3v9rd AP7Wnd)\b[^"]*"[^>]*>([\s\S]{15,2200}?)</div>',
        r'<span[^>]+class="[^"]*\b(?:hgKElc|ILfuVd|LrzXr)\b[^"]*"[^>]*>([\s\S]{15,1800}?)</span>',
    ]
    for pattern in card_patterns:
        for match in re.findall(pattern, page_html, flags=re.IGNORECASE):
            cleaned = clean_text(re.sub(r"<[^>]+>", " ", match))
            if len(cleaned) >= 12 and not cleaned.lower().startswith(("http", "people also ask", "images for", "videos")) and cleaned not in direct_cards and cleaned not in ai_blocks:
                direct_cards.append(cleaned[:900])
    return ai_blocks, direct_cards



class GoogleResultParser(HTMLParser):
    """Find organic result anchors by their nested heading text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchor = None
        self.heading_depth = 0
        self.results = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attrs = dict(attrs)
        if tag == "a" and self.anchor is None:
            self.anchor = {"href": attrs.get("href", ""), "title": []}
        elif tag in {"h3", "h2"} and self.anchor is not None:
            self.heading_depth += 1

    def handle_data(self, data):
        if self.anchor is not None and self.heading_depth:
            self.anchor["title"].append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in {"h3", "h2"} and self.anchor is not None and self.heading_depth:
            self.heading_depth -= 1
        elif tag == "a" and self.anchor is not None:
            destination = extract_destination_url(self.anchor.get("href", ""))
            title = clean_text(" ".join(self.anchor.get("title", [])))
            if destination and len(title) >= 3:
                parsed = urlparse(destination)
                self.results.append({
                    "title": title[:120],
                    "domain": (parsed.hostname or "").removeprefix("www."),
                    "url": destination,
                    "snippet": "",
                })
            self.anchor = None
            self.heading_depth = 0

def extract_google_links_and_results(page_html: str):
    sources = []
    seen_urls = set()
    organic_bullets = []

    heading_parser = GoogleResultParser()
    try:
        heading_parser.feed(page_html)
        heading_parser.close()
        for item in heading_parser.results:
            if item["url"] not in seen_urls:
                seen_urls.add(item["url"])
                sources.append(item)
    except Exception:
        pass

    blocks = re.findall(
        r'<div[^>]+class="[^"]*\b(?:g|tF2Cxc|MjjYud|ZINbbc)\b[^"]*"[^>]*>([\s\S]{60,6000}?</div>)\s*</div>',
        page_html, flags=re.IGNORECASE,
    )
    for block in blocks:
        link_match = re.search(r'<a[^>]+href="([^\"]+)"[^>]*>([\s\S]*?)</a>', block, flags=re.IGNORECASE)
        if not link_match:
            continue
        destination = extract_destination_url(link_match.group(1))
        if not destination:
            continue

        title_match = re.search(r"<h3[^>]*>([\s\S]*?)</h3>", block, flags=re.IGNORECASE)
        title = clean_text(re.sub(r"<[^>]+>", " ", title_match.group(1) if title_match else link_match.group(2)))
        if len(title) < 3:
            continue
        snippet_match = re.search(
            r'<div[^>]+class="[^"]*\b(?:VwiC3b|yXK7lf|BNeawe s3v9rd AP7Wnd)\b[^"]*"[^>]*>([\s\S]{20,1500}?)</div>',
            block, flags=re.IGNORECASE,
        )
        snippet = clean_text(re.sub(r"<[^>]+>", " ", snippet_match.group(1))) if snippet_match else ""
        parsed = urlparse(destination)
        domain = (parsed.hostname or "").removeprefix("www.")
        if destination in seen_urls:
            existing = next((item for item in sources if item["url"] == destination), None)
            if existing and snippet and not existing.get("snippet"):
                existing["snippet"] = snippet[:420]
            if snippet:
                organic_bullets.append(f"• **{title}** ({domain}): {snippet[:320]}")
            continue
        seen_urls.add(destination)
        sources.append({"title": title[:120], "domain": domain, "url": destination, "snippet": snippet[:420]})
        if snippet:
            organic_bullets.append(f"• **{title}** ({domain}): {snippet[:320]}")
        if len(sources) >= 8:
            break

    # Google occasionally changes the result-card wrappers. This looser parser
    # keeps valid organic links available if the structured pass finds none.
    if not sources:
        for raw_href, raw_inner in re.findall(
            r'<a[^>]+href="([^\"]+)"[^>]*>([\s\S]*?)</a>', page_html, flags=re.IGNORECASE
        ):
            destination = extract_destination_url(raw_href)
            title = clean_text(re.sub(r"<[^>]+>", " ", raw_inner))
            if not destination or destination in seen_urls or len(title) < 5:
                continue
            parsed = urlparse(destination)
            domain = (parsed.hostname or "").removeprefix("www.")
            seen_urls.add(destination)
            sources.append({"title": title[:120], "domain": domain, "url": destination, "snippet": ""})
            if len(sources) >= 8:
                break

    return sources, organic_bullets
