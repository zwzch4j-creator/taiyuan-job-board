#!/usr/bin/env python3
"""Rebuild the board with manual BOSS jobs only (no network crawl)."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from manual_entry import apply_alerts, apply_all  # noqa: E402


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--alerts-only", action="store_true", help="只刷新数据异常横幅，不改岗位")
    args = parser.parse_args()
    if args.alerts_only:
        meta = apply_alerts()
        print("alert banner refreshed:", len(meta.get("alerts") or []), "alerts")
    else:
        meta = apply_all()
        print("manual board rebuilt:", meta.get("manual_count", 0), "manual jobs,", meta.get("today_count", 0), "live jobs")
