# Kezlo on Vercel

## Deploy

1. Import this repository into Vercel.
2. Select the Other framework preset and leave the build command empty.
3. Keep the project root at the repository root and deploy with the included `vercel.json`.
4. For an existing database from the previous brand, run `supabase/migrations/20261215_rebrand_kezlo.sql` first to rename the existing profile/chat tables and preserve auth metadata. Then run `supabase/schema.sql` in the Supabase SQL Editor. The schema also provisions the two private Storage buckets and per-user workspace policies. Add the deployed site URL to the Supabase Auth URL configuration so the reserved-username signup trigger is active.

The existing Python Function routes serve Kezlo's Google search, local retrieval, planning, and code-review endpoints. Vercel's Hobby plan has usage and duration limits; it is not an unlimited server. The included function timeout is capped at 60 seconds.

## Browser code execution

On hosted deployments, Python and JavaScript snippets can run after the user approves the run. JavaScript runs in a Web Worker. Python runs in Pyodide loaded from the jsDelivr CDN and then executes in a Web Worker. The worker has no access to the page DOM or the user's local terminal and the runner blocks common network APIs, but that is not a guarantee against every possible network technique. Programs are limited to 100 KB of source, 12 seconds of execution after startup, and 12,000 output characters per stream.

This is a lightweight browser isolation, not a hardened security boundary. A user must only run code they trust. The Python runtime and imported packages are downloaded to the browser when needed; first startup requires an internet connection. Hosted execution currently supports Python and JavaScript only. Other languages can still be reviewed, but the Vercel-hosted site does not execute them.

No Vercel serverless function is used to execute arbitrary user programs, so their CPU time does not consume the function's execution budget. The serverless API remains responsible for bounded search and application tasks.

## Files and persistence

Run `supabase/schema.sql`, then configure these server-side Vercel environment variables:

- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY` (or `SUPABASE_SECRET_KEY` for a current Supabase secret key)
- `KEZLO_REQUIRE_SUPABASE_ASSETS=1`

Never expose the service-role/secret key to browser code or commit it to Git. Then upload the app's persistent knowledge/data files once from the repository root with `python scripts/sync_supabase_assets.py`. Use `--dry-run` to inspect the bundle first. The script uploads `knowledge/`, `data/`, and `custom_texts/` to the private `kezlo-app-data` bucket and records SHA-256 checksums in `manifest.json`. Re-run it after changing the source assets. The Vercel function downloads and verifies the bundle into `/tmp/kezlo-supabase-assets` at startup; the temporary cache can be recreated from Supabase whenever an instance is recycled.

The `kezlo-app-data` bucket is private and has no browser Storage policies. Only the server-side secret can access it. User-generated files saved with **Save file** go to the separate private `kezlo-workspaces` bucket, under the authenticated user's UUID and workspace UUID. Storage RLS prevents one account from reading another account's workspace files. A signed-in user's workspace is limited to 50 files and 2 MB total. Guests can still create temporary workspace files, but those may disappear when Vercel recycles an instance; use the Download icon for a durable device copy.

Chat history and profile data continue to live in Supabase Postgres tables. The shared knowledge/data assets and per-user generated files live in Supabase Storage. Kezlo reads the shared asset bundle server-side and builds its offline BM25 index locally in memory; no hosted AI model API is involved.

## Weather and web search

General web searches use Google organic results and only use Google News RSS for queries that explicitly request news or headlines. Current-weather requests require a city or ZIP code and attempt to read Weather.com's current-conditions page. Weather.com may block automated requests or render conditions only in JavaScript; when its HTML does not include the live values, Kezlo reports that rather than inventing a temperature.

## Browser visibility and security

The browser Network panel is part of the visitor's browser and cannot be hidden from them. Frontend assets, public API requests, request/response payloads, and the Supabase publishable/anon key are visible by design. Never add a Supabase `service_role` key, private API token, or server secret to frontend files. The Vercel configuration adds baseline security headers, but those headers do not make browser traffic invisible.

Kezlo does not call a hosted AI inference API. Its built-in model and retrieval corpus are limited local resources; Google search can retrieve external facts when connected, but that does not make the local model omniscient.


## Website cloning modes

The `Clone Website` tool offers a hosted static scan and a full browser capture mode. Vercel uses the bounded static scan. Full browser capture requires a local Chromium installation; see `BROWSER_CLONING.md` for setup. Do not enable browser capture on a public serverless endpoint.
