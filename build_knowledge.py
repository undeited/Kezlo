#!/usr/bin/env python3
"""Inspect or rebuild Kezlo's dependency-free local knowledge index."""
from pathlib import Path
import argparse
import json

from knowledge_base import KnowledgeBase

BASE_DIR = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="Build/inspect Kezlo's offline knowledge index")
    parser.add_argument("--stats", action="store_true", help="Print index statistics")
    parser.add_argument("--query", help="Search the local library")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()

    kb = KnowledgeBase(BASE_DIR / "knowledge", BASE_DIR / "custom_texts")
    print(json.dumps(kb.stats(), indent=2))
    if args.query:
        print(json.dumps(kb.search(args.query, args.top_k), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
