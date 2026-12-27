#!/usr/bin/env python3
"""Add a BOSS Zhipin job manually.

Interactive:
    python work/add_manual_job.py

From a GitHub Issue (used by Actions):
    python work/add_manual_job.py --from-issue

Non-interactive:
    python work/add_manual_job.py --title 初中英语教师 --company 某机构 --district "万柏林 长风西街" --url "https://www.zhipin.com/job_detail/xxx.html" --salary 6000-10000元 --no-push
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from manual_entry import apply_all, push_cloud, raw_from_issue, upsert_manual  # noqa: E402


def ask(label: str, default: str = "", required: bool = False) -> str:
    suffix = f" [{default}]" if default else ""
    while True:
        value = input(f"{label}{suffix}: ").strip() or default
        if value or not required:
            return value
        print("  必填，请重新输入")


def main() -> int:
    parser = argparse.ArgumentParser(description="手动录入 BOSS 直聘岗位")
    parser.add_argument("--from-issue", action="store_true", help="读取 ISSUE_TITLE / ISSUE_BODY 环境变量")
    parser.add_argument("--no-push", action="store_true", help="只更新本地文件，不推送 GitHub")
    parser.add_argument("--title")
    parser.add_argument("--company")
    parser.add_argument("--salary")
    parser.add_argument("--district")
    parser.add_argument("--url")
    parser.add_argument("--experience")
    parser.add_argument("--education")
    parser.add_argument("--tags")
    parser.add_argument("--note")
    parser.add_argument("--role")
    args = parser.parse_args()

    if args.from_issue:
        raw = raw_from_issue(os.environ.get("ISSUE_TITLE", ""), os.environ.get("ISSUE_BODY", ""))
        issue_number = os.environ.get("ISSUE_NUMBER", "").strip()
        if issue_number:
            raw["issue"] = issue_number
    elif args.title or args.url:
        raw = {
            "title": args.title or "",
            "company": args.company or "",
            "salary": args.salary or "",
            "district": args.district or "",
            "url": args.url or "",
            "experience": args.experience or "",
            "education": args.education or "",
            "tags": args.tags or "",
            "note": args.note or "",
            "role": args.role or "",
        }
    else:
        print("请输入 BOSS 直聘岗位信息（可直接从 BOSS 页面复制）")
        raw = {
            "title": ask("岗位名称", required=True),
            "company": ask("公司名称", required=True),
            "salary": ask("薪资", "面议"),
            "district": ask("工作地点（区 + 街道，如 万柏林 长风西街）", "太原"),
            "url": ask("BOSS 岗位链接", required=True),
            "experience": ask("经验要求", ""),
            "education": ask("学历要求", ""),
            "tags": ask("标签（逗号分隔，如 教师资格证书,初中英语,一对一授课）", ""),
            "note": ask("备注（可选，如 周末上课/面试问清销售KPI）", ""),
        }

    try:
        raw = upsert_manual(raw)
    except ValueError as exc:
        print(f"❌ 录入失败：{exc}", file=sys.stderr)
        return 1
    meta = apply_all()
    print(f"✅ 已加入看板：{raw['title']} | {raw.get('company') or '公司待补充'} | {raw.get('salary')} | {raw.get('district')}")
    print(f"看板现有 {meta.get('today_count')} 个在招岗位，其中手动录入 {meta.get('manual_count')} 个")
    if not args.no_push and not args.from_issue:
        push_cloud()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
