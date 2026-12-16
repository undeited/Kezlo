import unittest
from pathlib import Path

from supabase_storage import (
    SupabaseStorageError,
    _safe_asset_path,
    collect_asset_files,
    upload_asset_bundle,
)

ROOT = Path(__file__).resolve().parents[1]


class SupabaseStorageTests(unittest.TestCase):
    def test_asset_manifest_paths_are_limited_to_shared_data_roots(self):
        self.assertEqual(_safe_asset_path('knowledge/programming/foundations.txt'), 'knowledge/programming/foundations.txt')
        self.assertEqual(_safe_asset_path('data/worksheet/router_model.json'), 'data/worksheet/router_model.json')
        for value in ('../secret.txt', '/etc/passwd', 'custom_texts/../private.txt', 'api/index.py', '.env'):
            with self.subTest(value=value), self.assertRaises(SupabaseStorageError):
                _safe_asset_path(value)

    def test_asset_collection_includes_knowledge_and_data_but_not_workspaces(self):
        files = collect_asset_files(ROOT)
        paths = {item['path'] for item in files}
        self.assertIn('knowledge/training_examples.jsonl', paths)
        self.assertIn('data/worksheet/router_model.json', paths)
        self.assertNotIn('data/workspaces/README.md', paths)
        self.assertTrue(all(item['size'] >= 0 and len(item['sha256']) == 64 for item in files))

    def test_dry_run_does_not_require_server_credentials(self):
        result = upload_asset_bundle(ROOT, dry_run=True)
        self.assertTrue(result['dry_run'])
        self.assertGreater(result['files'], 0)
        self.assertGreater(result['bytes'], 0)

    def test_schema_creates_private_buckets_and_user_scoped_policies(self):
        sql = (ROOT / 'supabase/schema.sql').read_text(encoding='utf-8')
        self.assertIn("('kezlo-app-data', 'kezlo-app-data', false, 52428800)", sql)
        self.assertIn("('kezlo-workspaces', 'kezlo-workspaces', false, 2097152)", sql)
        self.assertIn("bucket_id = 'kezlo-workspaces'", sql)
        self.assertIn('(storage.foldername(name))[1] = (select auth.uid()::text)', sql)
        self.assertNotIn("bucket_id = 'kezlo-app-data'", sql)

    def test_hosted_server_loads_runtime_assets_from_supabase(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        api = (ROOT / 'kezloapi/__init__.py').read_text(encoding='utf-8')
        vercel = (ROOT / 'vercel.json').read_text(encoding='utf-8')
        self.assertIn('prepare_runtime_assets(BASE_DIR)', server)
        self.assertIn('asset_root=RUNTIME_ASSET_ROOT', server)
        self.assertIn('asset_root / "knowledge"', api)
        self.assertIn('supabase_storage.py', vercel)

    def test_background_training_is_local_only_and_syncs_training_assets(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        worker = (ROOT / 'background_training.py').read_text(encoding='utf-8')
        html = (ROOT / 'index.html').read_text(encoding='utf-8')
        js = (ROOT / 'js/script.js').read_text(encoding='utf-8')
        self.assertIn('/kezloapi/v1/training/start', server)
        self.assertIn('_local_execution_request_allowed()', server)
        self.assertIn('upload_asset_bundle(ROOT)', worker)
        self.assertIn('start_sync_worker()', server)
        self.assertIn('data-settings-panel="training"', html)
        self.assertIn('startBackgroundTraining()', js)
        self.assertIn('load_local_environment()', server)
        self.assertTrue((ROOT / '.env.example').exists())

    def test_browser_workspace_saves_use_authenticated_supabase_storage(self):
        js = (ROOT / 'js/script.js').read_text(encoding='utf-8')
        self.assertIn("client.storage.from('kezlo-workspaces')", js)
        self.assertIn('supabaseSession?.user?.id', js)
        self.assertIn("path === '/kezloapi/v1/tools/files/create' && isAuthenticated()", js)


if __name__ == '__main__':
    unittest.main()
