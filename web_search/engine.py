"""Search Google, open its organic results, and return grounded page content."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote_plus, urlparse
import re
import xml.etree.ElementTree as ET

from .crawler import fetch_html, scrape_page
from .google import extract_ai_overview_and_snippets, extract_google_links_and_results
from .utils import clean_text, fallback_favicon_url

MAX_SOURCES = 6
MAX_SOURCE_CHARS = 2_100


def _google_search_html(query: str):
    google_query = f"{query} -site:news.google.com"
    candidates = [
        f"https://www.google.com/search?q={quote_plus(google_query)}&hl=en&gl=us&num=10",
        f"https://www.google.com/search?q={quote_plus(google_query)}&udm=14&hl=en&gl=us",
        f"https://www.google.com/search?q={quote_plus(google_query)}&gbv=1&hl=en&gl=us",
    ]
    for url in candidates:
        fetched = fetch_html(url, timeout=7.0)
        if not fetched:
            continue
        page_html, _final_url = fetched
        low = page_html.lower()
        if "unusual traffic from your computer network" in low or "sorry/index" in low:
            continue
        sources, snippets = extract_google_links_and_results(page_html)
        sources = [
            source for source in sources
            if (urlparse(source.get("url", "")).hostname or "").lower() not in {"news.google.com", "news.googleusercontent.com"}
        ]
        sources = _deduplicate_sources(sources)
        ai_blocks, direct_cards = extract_ai_overview_and_snippets(page_html)
        if sources or snippets or ai_blocks or direct_cards:
            return sources, snippets, ai_blocks, direct_cards
    return [], [], [], []


def _enrich_sources(sources: list[dict]) -> list[dict]:
    candidates = sources[:MAX_SOURCES]
    if not candidates:
        return []
    output = []
    with ThreadPoolExecutor(max_workers=min(5, len(candidates))) as pool:
        future_map = {pool.submit(scrape_page, source): source for source in candidates}
        for future in as_completed(future_map):
            source = future_map[future]
            try:
                output.append(future.result())
            except Exception:
                item = dict(source)
                item["search_url"] = item.get("url", "")
                item["favicon_url"] = fallback_favicon_url(item.get("url", ""))
                item["scraped"] = False
                item["page_text"] = ""
                item["image_urls"] = []
                output.append(item)

    # Preserve Google's result relevance order, not network completion order.
    by_url = {item.get("search_url"): item for item in output}
    ordered = []
    for source in candidates:
        match = by_url.get(source.get("url"))
        if match:
            match.pop("search_url", None)
            ordered.append(match)
    return ordered


def _build_page_content(query: str, sources: list[dict], snippets: list[str], ai_blocks: list[str], direct_cards: list[str]) -> str:
    sections = [f"Web search results for: **{query}**"]
    scraped_count = 0
    for index, source in enumerate(sources, 1):
        title = source.get("title") or source.get("domain") or f"Source {index}"
        domain = source.get("domain") or "Website"
        page_text = clean_text(source.get("page_text", ""))[:MAX_SOURCE_CHARS]
        description = clean_text(source.get("description", ""))
        snippet = clean_text(source.get("snippet", ""))
        sections.append(f"\n### {index}. {title}\n**Website:** {domain}")
        if description and description.lower() not in title.lower():
            sections.append(f"**Description:** {description[:420]}")
        if page_text:
            sections.append(f"**Page content:** {page_text}")
            scraped_count += 1
        elif snippet:
            sections.append(f"**Google snippet:** {snippet[:420]}")
        else:
            sections.append("The result page could not be read, but the source link is available.")

    if scraped_count == 0:
        if snippets:
            sections.append("\n### Google result summaries\n" + "\n".join(snippets[:6]))
        elif ai_blocks:
            sections.append(ai_blocks[0])
        elif direct_cards:
            sections.append("\n".join(direct_cards[:2]))
    return "\n".join(sections).strip()


def _is_news_query(query: str) -> bool:
    return bool(re.search(r"\b(news|headlines|breaking|latest news|news update|news updates|current events)\b", query, re.I))


def _deduplicate_sources(sources: list[dict]) -> list[dict]:
    output = []
    seen_urls = set()
    seen_titles = set()
    for source in sources:
        url = str(source.get("url", "")).strip()
        title = re.sub(r"\W+", " ", clean_text(source.get("title", "")).lower()).strip()
        if not url:
            continue
        canonical = url.split("#", 1)[0].rstrip("/")
        if canonical in seen_urls or (title and title in seen_titles):
            continue
        seen_urls.add(canonical)
        if title:
            seen_titles.add(title)
        output.append(source)
    return output


def search_google_web(query: str):
    sources, snippets, ai_blocks, direct_cards = _google_search_html(query)
    if not _is_news_query(query):
        sources = [
            source for source in sources
            if (urlparse(source.get("url", "")).hostname or "").lower() not in {"news.google.com", "news.googleusercontent.com"}
        ]
    sources = _deduplicate_sources(sources)
    if not sources and not snippets and not ai_blocks and not direct_cards:
        return None

    enriched = _enrich_sources(sources)
    content = _build_page_content(query, enriched, snippets, ai_blocks, direct_cards)
    if not content or content.endswith(query):
        return None

    icon_sources = []
    for source in enriched:
        url = source.get("url", "")
        if not url:
            continue
        item = {
            "title": source.get("title", "Website"),
            "domain": source.get("domain", ""),
            "url": url,
            "favicon_url": source.get("favicon_url") or fallback_favicon_url(url),
            "scraped": bool(source.get("scraped")),
            "image_urls": source.get("image_urls", [])[:8],
        }
        icon_sources.append(item)

    return {
        "title": enriched[0].get("title") if enriched else f"Google results for {query}",
        "domain": enriched[0].get("domain") if enriched else "google.com",
        "content": content,
        "sources": icon_sources[:MAX_SOURCES],
        "scraped_pages": sum(1 for source in enriched if source.get("scraped")),
        "result_count": len(enriched),
    }


def search_google_news_rss(query: str):
    rss_url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"
    fetched = fetch_html(rss_url, timeout=6.0, allow_xml=True)
    if not fetched:
        return None
    rss_text, _ = fetched
    try:
        root = ET.fromstring(rss_text)
    except ET.ParseError:
        return None

    sources = []
    for item in root.findall(".//item"):
        title = clean_text(item.findtext("title", default=""))
        link = clean_text(item.findtext("link", default=""))
        source_node = item.find("source")
        publisher = clean_text(source_node.text if source_node is not None else "")
        if title and link.startswith(("http://", "https://")):
            from urllib.parse import urlparse
            domain = (urlparse(link).hostname or publisher or "news.google.com").removeprefix("www.")
            sources.append({"title": title[:120], "domain": domain, "url": link, "snippet": ""})

    sources = _deduplicate_sources(sources)[:MAX_SOURCES]
    if not sources:
        return None
    enriched = _enrich_sources(sources)
    content = _build_page_content(query, enriched, [], [], [])
    return {
        "title": f"Google News results for {query}",
        "domain": "news.google.com",
        "content": content,
        "sources": [
            {
                "title": item.get("title", "News article"),
                "domain": item.get("domain", ""),
                "url": item.get("url", ""),
                "favicon_url": item.get("favicon_url") or fallback_favicon_url(item.get("url", "")),
                "scraped": bool(item.get("scraped")),
                "image_urls": item.get("image_urls", [])[:8],
            }
            for item in enriched if item.get("url")
        ],
        "scraped_pages": sum(1 for item in enriched if item.get("scraped")),
        "result_count": len(enriched),
    }


def web_scavenge(query: str):
    clean_query = (query or "").strip()[:400]
    if not clean_query:
        return {"title": "Empty Query", "content": "", "sources": [], "scraped_pages": 0, "result_count": 0}

    result = search_google_web(clean_query)
    if result and result.get("content"):
        return result

    if _is_news_query(clean_query):
        news_result = search_google_news_rss(clean_query)
        if news_result and news_result.get("content"):
            return news_result

    fallback_query = clean_query if _is_news_query(clean_query) else f"{clean_query} -site:news.google.com"
    search_url = f"https://www.google.com/search?q={quote_plus(fallback_query)}&udm=14&hl=en&gl=us"
    return {
        "title": "No Matching Results",
        "domain": "google.com",
        "content": f'No readable Google result pages could be retrieved for "{clean_query}". You can still open the Google search directly.',
        "sources": [{
            "title": f"Search Google for {clean_query}",
            "domain": "google.com",
            "url": search_url,
            "favicon_url": "https://www.google.com/favicon.ico",
            "scraped": False,
        }],
        "scraped_pages": 0,
        "result_count": 0,
    }
