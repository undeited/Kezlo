import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class KezloRebrandTests(unittest.TestCase):
    def test_source_tree_uses_kezlo_identity_outside_upgrade_migration(self):
        legacy_identity = "as" + "pen"
        forbidden = re.compile(legacy_identity, re.I)
        allowed = {"supabase/migrations/20261215_rebrand_kezlo.sql"}
        text_suffixes = {".py", ".js", ".css", ".html", ".md", ".sql", ".json", ".jsonl", ".txt", ".yaml", ".yml"}
        found = []
        for path in ROOT.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in text_suffixes:
                continue
            rel = path.relative_to(ROOT).as_posix()
            if rel in allowed:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if forbidden.search(text) or forbidden.search(rel):
                found.append(rel)
        self.assertEqual(found, [])

    def test_training_prompts_use_kezlo_assistant_label(self):
        prompts = (ROOT / "data/dataset.jsonl").read_text(encoding="utf-8")
        pretrain = (ROOT / "data/pretrain.txt").read_text(encoding="utf-8")
        self.assertNotIn("As" + "pen", prompts)
        self.assertNotIn("As" + "pen:", pretrain)
        self.assertIn("Kezlo", prompts)

    def test_runtime_architecture_matches_renamed_model(self):
        brain = json.loads((ROOT / "data/brain.json").read_text(encoding="utf-8"))
        card = json.loads((ROOT / "data/model_card.json").read_text(encoding="utf-8"))
        self.assertEqual(brain["architecture"], "kezlo-v2-rope-swiglu")
        self.assertEqual(card["architecture"], "kezlo-v2-rope-swiglu")

    def test_supabase_migration_preserves_existing_identity_data(self):
        migration = (ROOT / "supabase/migrations/20261215_rebrand_kezlo.sql").read_text(encoding="utf-8")
        self.assertIn("alter table public." + ("as" + "pen") + "_profiles rename to kezlo_profiles", migration)
        self.assertIn("alter table public." + ("as" + "pen") + "_chat_sessions rename to kezlo_chat_sessions", migration)
        self.assertIn("update auth.users", migration)
        self.assertIn("update auth.identities", migration)
        self.assertIn("commit;", migration.lower())

    def test_frontend_migrates_previous_browser_storage(self):
        script = (ROOT / "js/script.js").read_text(encoding="utf-8")
        self.assertIn("LEGACY_STORAGE_KEY_MIGRATIONS", script)
        self.assertIn("kezlo-supabase-auth", script)
        self.assertIn("kezlo_local_sessions", script)


if __name__ == "__main__":
    unittest.main()
