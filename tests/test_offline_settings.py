import json
import unittest
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class IdParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []

    def handle_starttag(self, tag, attrs):
        self.ids.extend(value for key, value in attrs if key == "id" and value)


class OfflineSettingsTests(unittest.TestCase):
    def test_max_local_training_profile_is_the_default_size(self):
        import train_all
        self.assertEqual(train_all.PROFILES["max-local"]["n_embd"], 256)
        self.assertEqual(train_all.PROFILES["max-local"]["n_layer"], 8)
        self.assertEqual(train_all.PROFILES["max-local"]["n_head"], 8)
        self.assertEqual(train_all.PROFILES["max-local"]["block_size"], 256)

    def test_settings_menu_has_general_and_connection_only(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="settingsOverlay"', html)
        for section in ("general", "connection"):
            self.assertIn(f'data-settings-section="{section}"', html)
            self.assertIn(f'data-settings-panel="{section}"', html)
        self.assertNotIn('data-settings-section="tools"', html)
        self.assertNotIn('data-settings-section="about"', html)
        self.assertNotIn('data-settings-section="data"', html)
        self.assertNotIn('Developer Tools', html)
        self.assertNotIn('About Kezlo', html)
        self.assertIn('id="themeSelect"', html)
        self.assertIn('<option value="system">System</option>', html)
        self.assertIn('<option value="dark">Dark</option>', html)
        self.assertIn('<option value="light">Light</option>', html)

    def test_html_ids_are_unique(self):
        parser = IdParser()
        parser.feed((ROOT / "index.html").read_text(encoding="utf-8"))
        counts = Counter(parser.ids)
        self.assertEqual([key for key, count in counts.items() if count > 1], [])

    def test_hosted_code_runner_uses_isolated_workers_and_standard_conversation_uuids(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        script = (ROOT / "js/script.js").read_text(encoding="utf-8")
        runner = (ROOT / "js/code-runner.js").read_text(encoding="utf-8")
        python_worker = (ROOT / "js/python-worker.js").read_text(encoding="utf-8")
        javascript_worker = (ROOT / "js/javascript-worker.js").read_text(encoding="utf-8")
        self.assertIn('src="js/code-runner.js"', html)
        self.assertIn("crypto.randomUUID()", script)
        self.assertIn("createUuidV4()", script)
        self.assertIn("new Worker", runner)
        self.assertIn("pyodide.mjs", python_worker)
        self.assertIn("new AsyncFunction", javascript_worker)
        self.assertIn("microphone=()", (ROOT / "vercel.json").read_text(encoding="utf-8"))

    def test_frontend_detects_offline_and_reconnect_events(self):
        script = (ROOT / "js" / "script.js").read_text(encoding="utf-8")
        self.assertIn("window.addEventListener('offline'", script)
        self.assertIn("window.addEventListener('online'", script)
        self.assertIn("internetUnavailable", script)
        self.assertIn("checkInternetConnectivity", script)

    def test_local_server_exposes_connectivity_endpoint(self):
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('/kezloapi/v1/connectivity', server)
        self.assertIn('def check_internet_connectivity', server)

    def test_bundled_model_card_matches_large_architecture(self):
        card = json.loads((ROOT / "data" / "model_card.json").read_text(encoding="utf-8"))
        self.assertEqual(card["parameters"], 6452736)
        self.assertEqual(card["n_embd"], 256)
        self.assertEqual(card["n_layer"], 8)
        self.assertEqual(card["n_head"], 8)
        self.assertFalse(card["training"]["external_ai_apis"])


if __name__ == "__main__":
    unittest.main()
