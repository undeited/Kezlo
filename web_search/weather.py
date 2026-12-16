from __future__ import annotations

from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlparse

from .crawler import fetch_html
from .utils import clean_text
from .engine import _google_search_html


class WeatherPageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.active = []
        self.values = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = attributes.get("class", "")
        test_id = attributes.get("data-testid", "")
        candidates = {
            "temperature": test_id == "TemperatureValue" or "CurrentConditions--tempValue" in classes,
            "condition": test_id in {"wxPhrase", "CurrentConditions--phraseValue"} or "CurrentConditions--phraseValue" in classes,
            "location": tag == "h1" and ("CurrentConditions" in classes or "location" in test_id.lower()),
            "feels_like": test_id in {"FeelsLikeSection", "feelsLikeValue"},
            "humidity": test_id in {"HumidityValue", "humidity"},
            "wind": test_id in {"Wind", "WindValue", "wind"},
        }
        for key, matched in candidates.items():
            if matched and key not in self.values and not any(item["key"] == key for item in self.active):
                self.active.append({"key": key, "tag": tag, "depth": self.depth, "parts": []})
        self.depth += 1

    def handle_data(self, data):
        for item in self.active:
            item["parts"].append(data)

    def handle_endtag(self, tag):
        self.depth = max(0, self.depth - 1)
        completed = [item for item in self.active if item["tag"] == tag and item["depth"] == self.depth]
        for item in completed:
            value = clean_text(" ".join(item["parts"]))
            if value:
                self.values[item["key"]] = value[:160]
            self.active.remove(item)


def _weather_result_url(query: str) -> str:
    try:
        sources, _, _, _ = _google_search_html(f"{query} weather site:weather.com/weather/today")
    except Exception:
        return ""
    for source in sources:
        url = str(source.get("url", ""))
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if host in {"weather.com", "www.weather.com"} and parsed.path.startswith("/weather/"):
            return url
    return ""


def scrape_weather(location: str) -> dict:
    clean_location = clean_text(location)[:120]
    if not clean_location:
        return {"ok": False, "error": "A city or ZIP code is required."}
    url = _weather_result_url(clean_location)
    if not url:
        return {
            "ok": False,
            "location": clean_location,
            "error": "Google did not return a Weather.com current-conditions page for that location.",
        }
    fetched = fetch_html(url, timeout=8.0)
    if not fetched:
        return {
            "ok": False,
            "location": clean_location,
            "url": url,
            "error": "Weather.com blocked the request or did not return a readable page.",
        }
    page_html, final_url = fetched
    parsed = WeatherPageParser()
    try:
        parsed.feed(page_html)
        parsed.close()
    except Exception:
        pass
    values = parsed.values
    if not values.get("temperature"):
        return {
            "ok": False,
            "location": values.get("location") or clean_location,
            "url": final_url or url,
            "error": "Weather.com returned a page, but its live temperature was not present in the HTML. The site may require JavaScript rendering.",
        }
    return {
        "ok": True,
        "location": values.get("location") or clean_location,
        "temperature": values.get("temperature", ""),
        "condition": values.get("condition", ""),
        "feels_like": values.get("feels_like", ""),
        "humidity": values.get("humidity", ""),
        "wind": values.get("wind", ""),
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "url": final_url or url,
        "source": "Weather.com",
    }
