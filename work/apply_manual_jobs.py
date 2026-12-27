#!/usr/bin/env python3
"""Rebuild the board with manual BOSS jobs only (no network crawl)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from manual_entry import apply_all  # noqa: E402


if __name__ == "__main__":
    meta = apply_all()
    print("manual board rebuilt:", meta.get("manual_count", 0), "manual jobs,", meta.get("today_count", 0), "live jobs")
