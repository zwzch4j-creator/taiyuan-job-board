#!/usr/bin/env python3
"""Manual BOSS job entry helpers shared by CLI and GitHub Issue workflow."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import job_board as jb

ROOT = Path(__file__).resolve().parents[1]
MANUAL_FILE = jb.MANUAL_FILE
DATA_FILE = jb.DATA_FILE
TZ = ZoneInfo("Asia/Shanghai")


def now_str() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d")


def _clean(value) -> str:
    text = str(value or "").strip()
    if text in {"_No response_", "No response", "无", "暂无"}:
        return ""
    return text


def parse_issue_body(body: str) -> dict[str, str]:
    """Parse GitHub issue form markdown (### Label -> value)."""
    fields: dict[str, str] = {}
    current: str | None = None
    buf: list[str] = []
    for line in (body or "").splitlines():
        if line.startswith("### "):
            if current is not None:
                fields[current] = _clean("\n".join(buf))
            current = line[4:].strip()
            buf = []
        elif current is not None:
            if line.strip():
                buf.append(line.rstrip())
    if current is not None:
        fields[current] = _clean("\n".join(buf))
    return {k: v for k, v in fields.items() if v}


def raw_from_issue(title: str, body: str) -> dict:
    fields = parse_issue_body(body)

    def get(*names: str) -> str:
        for name in names:
            if fields.get(name):
                return fields[name]
        return ""

    job_title = get("岗位名称", "职位名称", "岗位")
    if not job_title:
        job_title = re.sub(r"^【手动录入】\s*", "", title or "").strip()
    url = get("BOSS链接", "职位链接", "链接", "网址")
    if not url:
        m = re.search(r"https?://[^\s<>)]+", body or "")
        url = m.group(0) if m else ""
    tags_raw = get("标签", "关键词")
    tags = [t.strip() for t in re.split(r"[,，、/|]+", tags_raw) if t.strip()]
    return {
        "title": job_title,
        "company": get("公司名称", "公司"),
        "salary": get("薪资", "月薪"),
        "district": get("工作地点", "地点", "区域", "地址"),
        "url": url,
        "experience": get("经验要求", "经验"),
        "education": get("学历要求", "学历"),
        "tags": tags,
        "note": get("备注", "补充说明", "说明"),
        "role": get("方向", "岗位方向"),
    }


def load_manual_raw() -> list[dict]:
    return jb.load_manual_raw()


def save_manual_raw(records: list[dict]) -> None:
    MANUAL_FILE.parent.mkdir(parents=True, exist_ok=True)
    MANUAL_FILE.write_text(
        json.dumps({"jobs": records}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def normalize_raw(raw: dict) -> dict:
    raw = dict(raw)
    raw["title"] = _clean(raw.get("title"))
    raw["company"] = _clean(raw.get("company"))
    raw["salary"] = _clean(raw.get("salary")) or "面议"
    raw["district"] = _clean(raw.get("district")) or "太原"
    raw["url"] = _clean(raw.get("url"))
    raw["experience"] = _clean(raw.get("experience"))
    raw["education"] = _clean(raw.get("education"))
    tags = raw.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in re.split(r"[,，、/|]+", tags) if t.strip()]
    raw["tags"] = [str(t).strip() for t in tags if str(t).strip()]
    raw["note"] = _clean(raw.get("note"))
    raw["role"] = _clean(raw.get("role"))
    issue = _clean(raw.get("issue"))
    if issue:
        raw["issue"] = issue
    return raw


def upsert_manual(raw: dict) -> dict:
    raw = normalize_raw(raw)
    if not raw["title"]:
        raise ValueError("岗位名称不能为空")
    if not raw["url"]:
        raise ValueError("BOSS岗位链接不能为空")
    if not re.match(r"^https?://", raw["url"]):
        raw["url"] = "https://" + raw["url"]
    jid = str(raw.get("jobId") or jb.manual_job_id(raw))
    raw["jobId"] = jid
    raw.setdefault("added", today_str())
    records = [r for r in load_manual_raw() if str(r.get("jobId")) != jid]
    # 同一个 BOSS 链接只保留一条，重复提交视为更新
    records = [r for r in records if str(r.get("url") or "").strip() != raw["url"]]
    # 同一条 GitHub Issue 编辑后重新提交：用 issue 编号替换旧记录
    if raw.get("issue"):
        records = [r for r in records if str(r.get("issue") or "") != str(raw["issue"])]
    records.append(raw)
    save_manual_raw(records)
    return raw


def apply_all() -> dict:
    """Merge manual jobs into current data and rebuild both boards (no crawling)."""
    now = now_str()
    today = today_str()
    data: dict = {"meta": {}, "jobs": []}
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    meta = dict(data.get("meta") or {})
    jobs_map = {str(j.get("jobId")): j for j in data.get("jobs", []) if isinstance(j, dict)}
    raw_records = load_manual_raw()
    manual_ids = {str(raw.get("jobId") or jb.manual_job_id(raw)) for raw in raw_records}
    browser_records = jb.load_browser_raw(today)
    browser_ids = {str(raw.get("jobId") or jb.manual_job_id(raw)) for raw in browser_records}
    # 清理已删除/改链接/过期的旧记录
    jobs_map = {
        jid: j for jid, j in jobs_map.items()
        if not (j.get("manual") and jid not in manual_ids)
        and not (j.get("browser") and jid not in browser_ids)
    }
    # 浏览器当天抓取的 BOSS 岗位
    for raw in browser_records:
        jid = str(raw.get("jobId") or jb.manual_job_id(raw))
        rec = jb.materialize_manual_job(raw, jobs_map.get(jid), today, keyword="BOSS浏览器", manual=False)
        if rec:
            rec["browser"] = True
            rec["live"] = True
            jobs_map[jid] = rec
    # 手动录入（优先级最高，覆盖同名 URL 的自动/浏览器记录）
    for raw in raw_records:
        jid = str(raw.get("jobId") or jb.manual_job_id(raw))
        rec = jb.materialize_manual_job(raw, jobs_map.get(jid), today)
        if rec:
            rec["live"] = True
            jobs_map[jid] = rec
    all_jobs = list(jobs_map.values())
    live_jobs = [j for j in all_jobs if j.get("live", True)]
    jb.attach_advice(all_jobs)
    meta["date"] = today
    meta["generated_at"] = now
    meta.setdefault("source", "智联招聘移动端（太原全量关键词）+ BOSS直聘（公开推荐位 + 浏览器登录态）")
    meta["home"] = jb.HOME_ANCHOR
    meta.setdefault("keywords", [k for k, _ in jb.KEYWORDS])
    meta["today_count"] = len(live_jobs)
    meta["new_count"] = sum(1 for j in live_jobs if j.get("first_seen") == today)
    meta["history_count"] = len(all_jobs)
    meta["source_counts"] = {
        "智联招聘": sum(1 for j in live_jobs if j.get("source") == "智联招聘"),
        "BOSS直聘": sum(1 for j in live_jobs if j.get("source") == "BOSS直聘"),
    }
    meta["near_count"] = sum(1 for j in live_jobs if j.get("near"))
    meta["manual_count"] = sum(1 for j in live_jobs if j.get("manual"))
    meta["browser_count"] = sum(1 for j in live_jobs if j.get("browser"))
    meta["advice_count"] = sum(1 for j in live_jobs if j.get("advice"))
    if meta["browser_count"]:
        meta["source"] = "智联招聘移动端（太原全量关键词）+ BOSS直聘（公开推荐位 + 浏览器登录态）"
    meta["alerts"] = jb.build_alerts(int(meta.get("fetch_errors") or 0))
    sorted_live = sorted(live_jobs, key=lambda x: (x.get("score", 0), x.get("publishTime", "")), reverse=True)
    DATA_FILE.write_text(json.dumps({"meta": meta, "jobs": all_jobs}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    jb.BOARD_FILE.write_text(jb.render_html(sorted_live, meta), encoding="utf-8")
    jb.ARCHIVE.mkdir(parents=True, exist_ok=True)
    (jb.ARCHIVE / f"看板-{today}.html").write_text(jb.BOARD_FILE.read_text(encoding="utf-8"), encoding="utf-8")
    # mobile builder reads job_board_data.json
    import build_mobile_board
    build_mobile_board.build()
    return meta


def apply_alerts() -> dict:
    """Re-render both boards with current alerts only; never touches jobs or crawls."""
    if not DATA_FILE.exists():
        return {}
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    meta = dict(data.get("meta") or {})
    all_jobs = list(data.get("jobs") or [])
    live_jobs = [j for j in all_jobs if j.get("live", True)]
    meta["alerts"] = jb.build_alerts(int(meta.get("fetch_errors") or 0))
    meta["generated_at"] = now_str()
    data["meta"] = meta
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sorted_live = sorted(live_jobs, key=lambda x: (x.get("score", 0), x.get("publishTime", "")), reverse=True)
    jb.BOARD_FILE.write_text(jb.render_html(sorted_live, meta), encoding="utf-8")
    jb.ARCHIVE.mkdir(parents=True, exist_ok=True)
    (jb.ARCHIVE / f"看板-{meta.get('date', today_str())}.html").write_text(
        jb.BOARD_FILE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    import build_mobile_board
    build_mobile_board.build()
    return meta


def push_cloud() -> bool:
    script = ROOT / "work" / "push_via_deploy_key.sh"
    if not script.exists():
        print("未找到推送脚本，跳过云端同步", file=sys.stderr)
        return False
    print("正在同步到 GitHub Pages …")
    result = subprocess.run(["bash", str(script)])
    return result.returncode == 0
