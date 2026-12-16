                      
"""Build, inspect, validate, and export Kezlo's offline knowledge index."""
from pathlib import Path
import argparse
import json
import sys

from knowledge_base import KnowledgeBase

BASE_DIR = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and audit Kezlo's local knowledge index")
    parser.add_argument("--stats", action="store_true", help="Print index statistics")
    parser.add_argument("--audit", action="store_true", help="Print file-level knowledge audit")
    parser.add_argument("--query", help="Search the local library")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--export", help="Write a portable JSON index snapshot to this path")
    parser.add_argument("--strict", action="store_true", help="Exit nonzero if the knowledge index is empty or has skipped files")
    args = parser.parse_args()

    kb = KnowledgeBase(BASE_DIR / "knowledge", BASE_DIR / "custom_texts")
    output = {"stats": kb.stats()}
    if args.audit:
        output["audit"] = kb.audit()
    if args.query:
        output["results"] = kb.search(args.query, args.top_k)
    if args.export:
        output["export"] = kb.export_index(Path(args.export))
    print(json.dumps(output, indent=2, ensure_ascii=False))
    if args.strict and (not kb.chunks or kb.skipped_files):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
