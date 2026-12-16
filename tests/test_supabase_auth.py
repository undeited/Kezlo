import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SupabaseUsernameAuthTests(unittest.TestCase):
    def test_browser_config_uses_public_supabase_credentials_only(self):
        config = (ROOT / "js/supabase-config.js").read_text(encoding="utf-8")
        self.assertIn("window.KEZLO_SUPABASE_CONFIG", config)
        self.assertRegex(config, r'url:\s*"https://[a-z0-9-]+\.supabase\.co"')
        self.assertRegex(config, r'anonKey:\s*"[A-Za-z0-9._-]+"')
        self.assertNotRegex(config, re.compile(r"(?im)^\s*(?:service_role|secret)\s*:"))
        self.assertNotRegex(config, re.compile(r"(?i)=\s*[\"'](?:service_role|secret)[\"']"))

    def test_ui_has_username_and_password_but_no_email_input(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="authUsername"', html)
        self.assertIn('id="authPassword"', html)
        self.assertIn("No email or phone required", html)
        self.assertNotRegex(html, r'<input[^>]+type=["\']email["\']')
        self.assertLess(html.index("@supabase/supabase-js"), html.index('src="js/script.js"'))
        self.assertLess(html.index('src="js/supabase-config.js"'), html.index('src="js/script.js"'))

    def test_frontend_uses_hidden_reserved_identifier_with_supabase_auth(self):
        js = (ROOT / "js/script.js").read_text(encoding="utf-8")
        self.assertIn("@users.kezlo.invalid", js)
        self.assertIn("client.auth.signUp", js)
        self.assertIn("client.auth.signInWithPassword", js)
        self.assertIn("isReservedUsername(cleanUsername)", js)
        self.assertIn("client.auth.signOut", js)
        self.assertIn("client.auth.getSession", js)
        self.assertIn("from('kezlo_chat_sessions')", js)
        self.assertIn("from('kezlo_profiles')", js)
        self.assertNotIn("callLocalBackendRpc", js)
        self.assertNotIn("register_user", js)

    def test_schema_enforces_unique_usernames_and_rls(self):
        sql = (ROOT / "supabase/schema.sql").read_text(encoding="utf-8")
        self.assertIn("create unique index if not exists kezlo_profiles_username_ci_uidx", sql.lower())
        self.assertIn("alter table public.kezlo_profiles enable row level security", sql.lower())
        self.assertIn("alter table public.kezlo_chat_sessions enable row level security", sql.lower())
        self.assertIn("(select auth.uid()) = user_id", sql)
        self.assertIn("(select auth.uid()) = id", sql)
        self.assertIn("create trigger on_auth_user_created_create_kezlo_profile", sql.lower())
        self.assertIn("that kezlo username is reserved", sql.lower())
        self.assertIn("'admin'", sql.lower())
        self.assertNotRegex(sql, re.compile(r"grant\s+all\s+on\s+table", re.I))

    def test_no_server_side_local_password_store_remains(self):
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertNotIn("LocalAccountStore", server)
        self.assertNotIn("password_hash", server)
        self.assertNotIn("handle_local_auth_rpc", server)
        self.assertNotIn("/kezloapi/v1/accounts/", server)

    def test_server_requirements_exclude_local_only_heavy_packages(self):
        requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("Pillow>=10.0", requirements)
        self.assertIn("numpy>=1.24", requirements)
        self.assertIn("sympy>=1.12", requirements)
        self.assertIn("playwright==1.66.0", requirements.lower())
        self.assertNotIn("torch", requirements.lower())
        self.assertNotIn("tokenizers", requirements.lower())

    def test_local_setup_installs_training_dependencies_separately(self):
        setup = (ROOT / "setup_local.py").read_text(encoding="utf-8")
        self.assertIn('"torch>=2.2"', setup)
        self.assertIn('"tokenizers>=0.15"', setup)
        self.assertIn("install_local_training_dependencies(python)", setup)


if __name__ == "__main__":
    unittest.main()
