from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from supabase_storage import SupabaseStorageError, upload_asset_bundle


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload Kezlo knowledge and data files to private Supabase Storage.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        result = upload_asset_bundle(ROOT, dry_run=args.dry_run)
    except SupabaseStorageError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    size_mb = result["bytes"] / (1024 * 1024)
    action = "Would upload" if args.dry_run else "Uploaded"
    print(f"{action} {result['files']} files ({size_mb:.2f} MB) to Supabase Storage bucket 'kezlo-app-data'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
