#!/usr/bin/env python3
"""Generate per-job application advice with the local Ollama LLM and merge it into the board."""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import job_board as jb  # noqa: E402
from manual_entry import apply_all  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = jb.DATA_FILE
ADVICE_FILE = jb.ADVICE_FILE
OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
MODEL = "qwen2.5:7b"
TZ = ZoneInfo("Asia/Shanghai")
CANDIDATE = (
    "张小林，28岁，太原，商务英语本科；持初中教师资格证、普通话二级甲等、英语专业四级、"
    "大学英语六级、计算机二级。经历：上海掌小门初中英语1对1老师（2021.08-2023.06），"
    "帮多名基础薄弱学生从二三十分提升到及格线；朗阁培训中心人事专员（2023.08-2025.03），"
    "负责招聘、入转调离、合同档案、考勤、社保公积金、新员工培训、人力报表；"
    "世纪启航英语督导（2025.08-2026.12），负责试听授课、课堂督查、单词助教培训、"
    "学员打卡监督、家长回访、学情台账。住在太原理工大学长风住宅小区。"
    "主投英语教师、英语督导、学管师，人事专员作为备选。"
)


def ollama_generate(prompt: str) -> str:
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.15, "num_ctx": 8192, "num_predict": 1400},
    }
    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=240) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data.get("response", "")


def compact_job(job: dict) -> dict:
    keys = ["jobId", "title", "company", "salary", "district", "role", "score",
            "experience", "education", "tags", "plus", "risks", "commute", "note"]
    return {k: job.get(k) for k in keys if job.get(k) not in (None, "", [])}


def build_prompt(jobs: list[dict]) -> str:
    jobs_json = json.dumps([compact_job(j) for j in jobs], ensure_ascii=False, indent=2)
    return f"""你是求职顾问，请依据下面的候选人信息和岗位数据，为每个岗位分别给出一条中文求职建议。

候选人：{CANDIDATE}

判断规则（很重要）：
- 候选人本科、有初中教师资格证、普通话二甲、专四、六级、计算机二级。岗位要求“大专”或“本科”不是学历风险；只有要求“硕士/研究生”才是学历风险。
- 岗位要求“初中教师资格证”不是风险；岗位是“高中/高中教育”时才提醒核实教资学段。
- 候选人没有电商实操；如果岗位不是英语教师/督导/学管/人事，要提醒能力迁移有限。
- 风险优先使用岗位数据里的 risks；如果 risks 为空，不要硬编风险，可写“需面试核实薪资、排课和销售KPI”。
- 薪资显示“面议（详见BOSS）”时，提醒点开原链接确认薪资。
- 结论根据 score 与 risks：score>=85且无重大风险写“建议投递”；score 75-84或风险中等写“可尝试”；score<75或兼职/非全职/明显不匹配写“谨慎”。
- 只依据提供的岗位数据，不编造薪资数字、公司背景、平台或经历。

每条建议 50–85 个汉字，严格用这个格式：
“结论：建议投递/可尝试/谨慎。匹配：……。风险：……。投：英语教师/英语督导学管师/人事专员/电商运营。”
每个岗位一条，jobId 原样返回，顺序不变。只输出 JSON：{{"items":[{{"jobId":"...","advice":"..."}}]}}。

岗位数据：
{jobs_json}
"""


def parse_items(response: str) -> dict[str, str]:
    try:
        data = json.loads(response)
    except Exception:
        return {}
    if isinstance(data, dict):
        items = data.get("items") or data.get("jobs") or []
    elif isinstance(data, list):
        items = data
    else:
        items = []
    out = {}
    for item in items:
        if isinstance(item, dict) and item.get("jobId") and item.get("advice"):
            out[str(item["jobId"])] = str(item["advice"]).strip()
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 个需要生成的岗位，用于测试")
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--force", action="store_true", help="忽略缓存，全部重新生成")
    parser.add_argument("--no-rebuild", action="store_true")
    parser.add_argument("--list-missing", action="store_true", help="只输出待分析的岗位列表")
    parser.add_argument("--import-file", help="导入外部 LLM 生成的 {jobId: advice} JSON")
    args = parser.parse_args()

    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    jobs = [j for j in data.get("jobs", []) if j.get("live", True)]
    cache = {}
    if ADVICE_FILE.exists() and not args.force:
        try:
            cache = json.loads(ADVICE_FILE.read_text(encoding="utf-8"))
            if not isinstance(cache, dict):
                cache = {}
        except Exception:
            cache = {}
    todo = []
    for job in jobs:
        jid = str(job.get("jobId") or "")
        h = jb.job_advice_hash(job)
        entry = cache.get(jid) or {}
        if (
            args.force
            or entry.get("hash") != h
            or not entry.get("advice")
            or entry.get("model") == "rule-fallback"
        ):
            todo.append(job)
    print(f"live={len(jobs)} need_advice={len(todo)} cached={len(cache)}")
    if args.limit:
        todo = todo[:args.limit]
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")
    if args.list_missing:
        out = ROOT / "work" / "live_jobs_for_llm.json"
        out.write_text(json.dumps([compact_job(j) for j in todo], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"pending jobs written to {out} ({len(todo)} jobs)")
        return 0
    if args.import_file:
        raw = json.loads(Path(args.import_file).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise SystemExit("import file must be a JSON object {jobId: advice}")
        imported = 0
        for job in jobs:
            jid = str(job.get("jobId") or "")
            advice = str(raw.get(jid) or "").strip()
            if advice:
                cache[jid] = {
                    "advice": advice,
                    "hash": jb.job_advice_hash(job),
                    "model": "workbuddy-llm",
                    "generated_at": now,
                }
                imported += 1
        ADVICE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"imported={imported} total_cached={len(cache)}")
        if not args.no_rebuild:
            meta = apply_all()
            print(f"board rebuilt: live={meta.get('today_count')} advice={meta.get('advice_count')}")
        return 0
    generated = 0
    batch_size = max(1, args.batch)
    for start in range(0, len(todo), batch_size):
        batch = todo[start:start + batch_size]
        prompt = build_prompt(batch)
        print(f"生成 {start + 1}-{start + len(batch)} / {len(todo)} ...", flush=True)
        try:
            response = ollama_generate(prompt)
            items = parse_items(response)
        except Exception as exc:
            print(f"  ! batch failed: {exc}", file=sys.stderr)
            items = {}
        for job in batch:
            jid = str(job["jobId"])
            advice = items.get(jid)
            if advice:
                cache[jid] = {
                    "advice": advice,
                    "hash": jb.job_advice_hash(job),
                    "model": MODEL,
                    "generated_at": now,
                }
                generated += 1
            else:
                print(f"  ! missing advice: {jid} {job.get('title')}", file=sys.stderr)
        # 每批保存一次，避免中途失败全部丢失
        ADVICE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"generated={generated} total_cached={len(cache)}")
    if not args.no_rebuild:
        meta = apply_all()
        print(f"board rebuilt: live={meta.get('today_count')} advice={meta.get('advice_count')}")
    return 0 if generated or not todo else 1


if __name__ == "__main__":
    raise SystemExit(main())
