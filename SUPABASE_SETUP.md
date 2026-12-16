# Connect Kezlo accounts to Supabase (username + password only)

Kezlo presents a username and password form. It does not ask users for an email address or phone number.

## 1. Create a Supabase project

Create a project in Supabase and wait for its database and Auth service to finish provisioning.

## 2. Create the Kezlo tables and policies

For an existing project created by an earlier build, first run `supabase/migrations/20261215_rebrand_kezlo.sql` in the Supabase SQL Editor. This renames the existing profile and chat tables and updates the reserved username-login identifiers without changing user IDs or password hashes. Then run `supabase/schema.sql`. For a brand-new Supabase project, run only `supabase/schema.sql`. The schema creates:

- `kezlo_profiles` for usernames and profile pictures.
- `kezlo_chat_sessions` for saved conversations.
- A signup trigger that creates a profile from the username supplied by Kezlo and rejects reserved administrator, service, and Kezlo-owned names.
- Row Level Security policies so each account can access only its own profile and conversations.
- A private `kezlo-app-data` Storage bucket for the shared `knowledge/`, `data/`, and `custom_texts/` asset bundle. It has no browser access policies; only the server-side secret can read or write it.
- A private `kezlo-workspaces` Storage bucket for generated project files. Storage policies restrict list, read, upload, update, and delete operations to the signed-in user's own UUID folder.

The schema is safe to run again: table/index creation is idempotent and existing Kezlo policies/triggers are replaced by the same named definitions. The upgrade script is also safe to rerun after a successful migration.

## 3. Turn off email confirmation

In Supabase Dashboard, open **Authentication → Providers → Email** and turn **Confirm email** OFF. Keep the Email provider enabled because Supabase's password sign-in API uses an internal email-shaped identifier for this implementation. With confirmation disabled, sign-up can return a session immediately; Kezlo never asks for a real email and never sends an email.

This is required. If email confirmation is enabled, Supabase will wait for a confirmation message sent to an address that Kezlo intentionally does not collect, so username-only signup cannot finish.

## 4. Add the public project configuration to Kezlo

Open `js/supabase-config.js` and replace the two placeholders:

```js
window.KEZLO_SUPABASE_CONFIG = Object.freeze({
    url: "https://YOUR_PROJECT_REF.supabase.co",
    anonKey: "YOUR_SUPABASE_PUBLISHABLE_OR_ANON_KEY"
});
```

Use the Project URL and the **publishable key** (or legacy `anon` key) from the Supabase project's API settings. These are designed for browser use; RLS is what protects the data. Never put a `service_role` key or secret key in this file, HTML, JavaScript, or a Git repository.

## 5. Configure private server-side asset storage

In Vercel, open **Project → Settings → Environment Variables** and add these server-only variables:

- `SUPABASE_URL` — the same Project URL used in `js/supabase-config.js`.
- `SUPABASE_SERVICE_ROLE_KEY` — the legacy service-role secret from Supabase API settings. A current Supabase secret key can be supplied as `SUPABASE_SECRET_KEY` instead.
- `KEZLO_REQUIRE_SUPABASE_ASSETS` — set to `1` so the hosted API fails clearly instead of silently using the bundled fallback if its private asset bundle cannot be read.

Apply the variables to the Vercel environments you deploy. Do not prefix the secret with `NEXT_PUBLIC_` or `VITE_`, and never put it in browser files or Git. The service-role/secret key bypasses Storage RLS, so it must only exist in the server environment.

After running `supabase/schema.sql`, upload the current project knowledge and data bundle from the project directory:

```bash
python scripts/sync_supabase_assets.py
```

To check the file count and size without uploading:

```bash
python scripts/sync_supabase_assets.py --dry-run
```

For a Windows PowerShell upload from your computer, set the values in the current terminal session and run the script:

```powershell
$env:SUPABASE_URL = "https://YOUR_PROJECT_REF.supabase.co"
$env:SUPABASE_SERVICE_ROLE_KEY = "YOUR_SERVER_ONLY_SERVICE_ROLE_KEY"
python scripts/sync_supabase_assets.py
```

Do not save the secret in a source file or paste it into chat. These environment variables disappear when that PowerShell session closes.

The uploader copies files under `knowledge/`, `data/`, and `custom_texts/` into the private `kezlo-app-data` bucket and writes a checksum manifest last. It excludes hidden files, Python caches, and temporary workspaces. Each file must be at most 50 MB and the bundle must be under 900 MB. The current project's knowledge/data bundle is about 12 MB. When those source files change, rerun the upload script; the hosted API reads the private manifest and downloads the verified bundle into its temporary instance cache on startup. The bundled repository copy remains a fallback for local development unless `KEZLO_REQUIRE_SUPABASE_ASSETS=1` is set.

## 6. Persistent generated project files

When a user is signed in, generated files saved with Kezlo's **Save file** action are uploaded to `kezlo-workspaces` under that user's authenticated UUID and workspace UUID. Storage RLS prevents other users from listing, reading, or changing those files. Each workspace is limited to 50 files and 2 MB total, with a 100 KB per-file application limit. A guest session still uses a temporary local/server workspace and should download files to the device for durable storage.

The Supabase JavaScript client is loaded from jsDelivr in `index.html`. The app needs an internet connection for account sign-in, signup, and cloud sync. Kezlo's local chat and offline knowledge remain separate.

## 7. Deploy

Push the configured project to your Git repository and deploy using the existing `render.yaml` or `vercel.json`. Both hosts serve the same static `js/supabase-config.js`, and account data is stored in Supabase, not on the Render/Vercel filesystem. Add your deployed site origin to the Supabase project's **Authentication → URL Configuration** site/redirect URL settings as appropriate for your domain.

For local development, run `python server.py` and visit `http://127.0.0.1:8000`.

## How the username-only mapping works

Supabase's built-in password sign-in methods accept an email or phone identifier, not a username. Kezlo converts a username to a deterministic reserved address such as `kezlo-bW9yZ2Fu@users.kezlo.invalid` internally, then calls Supabase Auth with that value and the password. It is not a real mailbox, is never shown in Kezlo, and is never used to send messages. The actual username is stored in `kezlo_profiles` and protected by a case-insensitive unique index.

## Important account limitation

Because no real email address or phone number is collected, there is no email/phone-based password reset. A user who forgets their password can be locked out of that account. Choose a strong password and keep it in a trusted password manager. Supabase Auth still handles password hashing, verification, sessions, and token refresh; Kezlo does not store raw passwords.

## Existing local accounts

Accounts created by the previous SQLite-based Kezlo build are not automatically migrated. Create a new username-only account after configuring Supabase. Old local SQLite accounts are no longer used by the app.
