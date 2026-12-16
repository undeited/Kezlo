# Connect Kezlo accounts to Supabase (username + password only)

Kezlo presents a username and password form. It does not ask users for an email address or phone number.

## 1. Create a Supabase project

Create a project in Supabase and wait for its database and Auth service to finish provisioning.

## 2. Create the Kezlo tables and policies

For an existing project created by an earlier build, first run `supabase/migrations/20261215_rebrand_kezlo.sql` in the Supabase SQL Editor. This renames the existing profile and chat tables and updates the reserved username-login identifiers without changing user IDs or password hashes. Then run `supabase/schema.sql`. For a brand-new Supabase project, run only `supabase/schema.sql`. The schema creates:

- `kezlo_profiles` for usernames and profile pictures.
- `kezlo_chat_sessions` for saved conversations.
- A signup trigger that creates a profile from the username supplied by Kezlo.
- Row Level Security policies so each account can access only its own profile and conversations.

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

The Supabase JavaScript client is loaded from jsDelivr in `index.html`. The app needs an internet connection for account sign-in, signup, and cloud sync. Kezlo's local chat and offline knowledge remain separate.

## 5. Deploy

Push the configured project to your Git repository and deploy using the existing `render.yaml` or `vercel.json`. Both hosts serve the same static `js/supabase-config.js`, and account data is stored in Supabase, not on the Render/Vercel filesystem. Add your deployed site origin to the Supabase project's **Authentication → URL Configuration** site/redirect URL settings as appropriate for your domain.

For local development, run `python server.py` and visit `http://127.0.0.1:8000`.

## How the username-only mapping works

Supabase's built-in password sign-in methods accept an email or phone identifier, not a username. Kezlo converts a username to a deterministic reserved address such as `kezlo-bW9yZ2Fu@users.kezlo.invalid` internally, then calls Supabase Auth with that value and the password. It is not a real mailbox, is never shown in Kezlo, and is never used to send messages. The actual username is stored in `kezlo_profiles` and protected by a case-insensitive unique index.

## Important account limitation

Because no real email address or phone number is collected, there is no email/phone-based password reset. A user who forgets their password can be locked out of that account. Choose a strong password and keep it in a trusted password manager. Supabase Auth still handles password hashing, verification, sessions, and token refresh; Kezlo does not store raw passwords.

## Existing local accounts

Accounts created by the previous SQLite-based Kezlo build are not automatically migrated. Create a new username-only account after configuring Supabase. Old local SQLite accounts are no longer used by the app.
