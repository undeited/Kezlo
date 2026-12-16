# Browser-rendered website exports

Kezlo supports two website-export modes:

- Hosted Vercel mode: the lightweight static crawler in `website_cloner.py`. This is intentionally bounded for serverless execution.
- Full browser mode: `browser_website_cloner.py`, which launches Chromium, renders pages, executes page JavaScript, captures public GET/HEAD network responses, scrolls pages to trigger lazy-loaded assets, and visits same-origin links.

## Install full browser mode

```bash
python -m pip install -r requirements-browser-clone.txt
python -m playwright install chromium
python browser_website_cloner.py https://example.com --max-pages 80
```

The resulting ZIP includes captured response files and `KEZLO-CLONE-REPORT.json`.

## Hosted deployment

Vercel Hobby functions are not a reliable place to run a full Chromium crawl: browser binaries, cold starts, memory, execution duration, response-size limits, and serverless request limits make this unsuitable. Keep the existing bounded hosted crawler on Vercel. Run full browser mode on a local machine or a separately provisioned browser worker and download the resulting ZIP.

## Scope and safety

Only clone websites you own or are authorized to reproduce. The crawler blocks non-public IP addresses, credentials embedded in URLs, non-HTTP schemes, external top-level navigation, and state-changing HTTP methods. It does not export server-side source code, databases, secrets, private/authenticated pages, WebSocket streams, or inaccessible resources. A ZIP is a static export, not a guaranteed runnable copy of the original service.
