"""Small offline regression tests for Kezlo's web-search helpers."""

import unittest
from unittest.mock import patch

from web_search.crawler import PageParser
from web_search.engine import search_google_web
from web_search.google import extract_destination_url, extract_google_links_and_results
from web_search.utils import is_public_http_url


class WebSearchParserTests(unittest.TestCase):
    def test_page_parser_reads_article_text_and_favicon(self):
        html = """<!doctype html>
        <html><head><title>Example Article</title>
        <meta name="description" content="A short page summary">
        <link rel="icon" href="/assets/site-icon.png"></head>
        <body><nav>Do not include navigation</nav>
        <main><h1>Example Article</h1><p>This is the useful article text.</p>
        <p>A second paragraph with more context.</p></main>
        <footer>Do not include footer content</footer></body></html>"""
        parser = PageParser("https://example.com/story")
        parser.feed(html)
        result = parser.result()
        self.assertEqual(result["title"], "Example Article")
        self.assertEqual(result["description"], "A short page summary")
        self.assertEqual(result["favicon_url"], "https://example.com/assets/site-icon.png")
        self.assertIn("useful article text", result["text"])
        self.assertNotIn("navigation", result["text"])
        self.assertNotIn("footer content", result["text"])

    def test_page_parser_extracts_public_image_links_for_local_ocr(self):
        html = """<html><head><meta property="og:image" content="/assets/page.png"></head>
        <body><main><p>Text before an image.</p><img src="/assets/chart.jpg" alt="chart"></main></body></html>"""
        parser = PageParser("https://example.com/article")
        parser.feed(html)
        images = parser.result()["image_urls"]
        self.assertIn("https://example.com/assets/page.png", images)
        self.assertIn("https://example.com/assets/chart.jpg", images)

    def test_google_redirect_url_is_unwrapped(self):
        destination = extract_destination_url("/url?q=https%3A%2F%2Fexample.com%2Fnews")
        self.assertEqual(destination, "https://example.com/news")

    def test_google_parser_finds_h3_result_links(self):
        page = """<div class="MjjYud"><a href="https://example.com/story">
        <h3>Example story</h3></a><div class="VwiC3b">A useful result summary.</div></div>"""
        sources, snippets = extract_google_links_and_results(page)
        self.assertTrue(any(source["url"] == "https://example.com/story" for source in sources))
        self.assertTrue(any("useful result summary" in item for item in snippets))


    @patch("web_search.engine.scrape_page")
    @patch("web_search.engine.fetch_html")
    def test_search_opens_google_results_and_returns_scraped_content(self, mock_fetch, mock_scrape):
        google_html = """<div class="MjjYud"><a href="https://example.com/story">
        <h3>Example story</h3></a><div class="VwiC3b">Google result summary with enough words.</div></div>"""
        mock_fetch.return_value = (google_html, "https://www.google.com/search?q=sample")

        def fake_scrape(source):
            return {
                **source,
                "search_url": source["url"],
                "title": "Example story page",
                "domain": "example.com",
                "favicon_url": "https://example.com/favicon.ico",
                "scraped": True,
                "page_text": "This is the complete page text gathered by the crawler.",
                "description": "The source page description.",
            }

        mock_scrape.side_effect = fake_scrape
        result = search_google_web("sample query")
        self.assertEqual(result["scraped_pages"], 1)
        self.assertIn("complete page text gathered by the crawler", result["content"])
        self.assertEqual(result["sources"][0]["favicon_url"], "https://example.com/favicon.ico")
        mock_scrape.assert_called_once()

    def test_local_and_non_http_urls_are_rejected(self):
        self.assertFalse(is_public_http_url("http://127.0.0.1/"))
        self.assertFalse(is_public_http_url("http://localhost/"))
        self.assertFalse(is_public_http_url("file:///etc/passwd"))
        self.assertFalse(is_public_http_url("http://192.168.1.10/"))


if __name__ == "__main__":
    unittest.main()
