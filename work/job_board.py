#!/usr/bin/env python3
"""Daily Taiyuan English-teacher / supervisor job board generator.

Public data source: Zhaopin mobile SSR search pages (city 576 = Taiyuan).
BOSS Zhipin / 51job / Liepin require login or JS rendering, so they are provided
as one-click manual check links in the dashboard rather than scraped.
"""
from __future__ import annotations

import html as htmllib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
ARCHIVE = OUT / "看板存档"
WORK = ROOT / "work"
DATA_FILE = WORK / "job_board_data.json"
BOARD_FILE = OUT / "太原英语教师学管师-每日职位看板.html"
FETCH_ERRORS: list[str] = []
UA = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
        "Mobile/15E148 Safari/604.1"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}
TZ = ZoneInfo("Asia/Shanghai")

KEYWORDS = [
    ("英语老师", 2),
    ("英语教师", 2),
    ("初中英语", 2),
    ("英语督导", 2),
    ("学习管理师", 2),
    ("学管师", 1),
    ("教务管理", 2),
    ("英语助教", 1),
    ("少儿英语", 1),
]

TITLE_INCLUDE = re.compile(
    r"英语|学管|学习管理|学习督导|教务|班主任|教学主管|教学管理|助教|教研|双语|英语督导"
)
TITLE_EXCLUDE = re.compile(
    r"健康管理|营养师|销售|课程顾问|招生|客服|保安|保洁|司机|会计|出纳|人事|行政助理|"
    r"摄影师|幼师|保育|外教|外籍|翻译|外贸|导游|主播|运营专员|地推|市场专员"
)

ROLE_RULES = [
    ("督导/学管", re.compile(r"督导|学管|学习管理|教务|班主任|教学主管|教学管理|助教")),
    ("英语教师", re.compile(r"英语老师|英语教师|英语教学|初中英语|少儿英语|双语")),
]


def fetch_page(keyword: str, page: int) -> list[dict]:
    url = (
        "https://m.zhaopin.com/jobs/?jl=576&kw="
        + urllib.parse.quote(keyword)
        + (f"&p={page}" if page > 1 else "")
    )
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as resp:
                text = resp.read().decode("utf-8", "ignore")
            m = re.search(r"__INITIAL_STATE__=(\{.*?\});?\s*</script>", text, re.S)
            if not m:
                return []
            state = json.loads(m.group(1))
            items = state.get("positionList") or []
            return [x for x in items if isinstance(x, dict) and x.get("jobId")]
        except Exception as exc:
            if attempt == 1:
                FETCH_ERRORS.append(f"{keyword} p{page}: {exc}")
                print(f"  ! fetch failed {keyword} p{page}: {exc}", file=sys.stderr)
            time.sleep(0.6)
    return []


def tags_of(item: dict) -> list[str]:
    tags = []
    for t in item.get("skillLabel") or []:
        v = t.get("value") if isinstance(t, dict) else None
        if v and v not in tags:
            tags.append(str(v))
    return tags


def score_job(item: dict, role: str) -> tuple[int, list[str], list[str], str]:
    """Score fit for 张小林 and return (score, plus_reasons, risk_flags, resume_version)."""
    title = str(item.get("name") or "")
    tags = tags_of(item)
    blob = title + " " + " ".join(tags)
    score = 74 if role == "督导/学管" else 68
    plus: list[str] = []
    risks: list[str] = []
    bonus = 0

    def add(pts: int, label: str) -> None:
        nonlocal bonus
        bonus += pts
        plus.append(label)

    if re.search(r"教师资格证书|教资", blob):
        add(5, "要求教师资格证（已持有）")
    if re.search(r"英语专业四级|专四|TEM-4", blob):
        add(4, "要求专四（已持有）")
    if re.search(r"普通话", blob):
        add(2, "普通话二甲匹配")
    if re.search(r"本科", blob):
        add(2, "本科匹配")
    if re.search(r"初中教育|初中英语|初中生", blob):
        add(6, "初中英语教学经验对口")
    if re.search(r"一对一授课|1对1|一对一", blob):
        add(4, "1对1教学经验对口")
    if re.search(r"家校沟通|家长|学员服务|回访", blob):
        add(5, "家校沟通/回访经验对口")
    if re.search(r"打卡|督学|台账|学情|档案", blob):
        add(5, "督学与台账经验对口")
    if re.search(r"培训|带教|助教", blob):
        add(4, "助教带训经验对口")
    if re.search(r"经验不限|1-3年|1年以下", blob):
        add(2, "经验年限匹配")
    score += min(24, bonus)

    if re.search(r"3-5年|5-10年|5年以上", blob):
        risks.append("经验年限要求偏高")
        score -= 6
    if re.search(r"专八|英语专业八级|TEM-8|雅思|托福|KET|PET", blob):
        risks.append("附加语言证书/成绩要求需核实")
        score -= 4
    if re.search(r"硕士|研究生", blob):
        risks.append("学历要求偏高")
        score -= 12
    if re.search(r"续费|转介绍|销售|业绩|课程顾问|邀约到店", blob):
        risks.append("可能附销售/续费KPI，面试须问清")
        score -= 8
    if re.search(r"兼职|实习|小时|日结|周末兼职|元/时|元/天|元/小时", title + str(item.get("workType") or "") + str(item.get("salary60") or "")):
        risks.append("兼职/非全职，需核实")
        score -= 28
    if re.search(r"外教|全英文授课|母语", blob):
        risks.append("可能要求全英文/母语授课")
        score -= 8

    resume = "英语督导学管师" if role == "督导/学管" else "英语教师"
    return max(20, min(99, score)), plus[:4], risks, resume


def collect() -> tuple[list[dict], dict]:
    existing: dict[str, dict] = {}
    if DATA_FILE.exists():
        try:
            for rec in json.loads(DATA_FILE.read_text(encoding="utf-8")).get("jobs", []):
                existing[str(rec["jobId"])] = rec
        except Exception:
            pass

    today = datetime.now(TZ).strftime("%Y-%m-%d")
    seen_today: dict[str, dict] = {}
    FETCH_ERRORS.clear()
    for kw, pages in KEYWORDS:
        for page in range(1, pages + 1):
            items = fetch_page(kw, page)
            for it in items:
                if it.get("workCity") != "太原":
                    continue
                title = str(it.get("name") or "").strip()
                if not TITLE_INCLUDE.search(title) or TITLE_EXCLUDE.search(title):
                    continue
                jid = str(it["jobId"])
                role = "督导/学管" if ROLE_RULES[0][1].search(title) else (
                    "英语教师" if ROLE_RULES[1][1].search(title) else "教育相关"
                )
                if role == "教育相关":
                    continue
                score, plus, risks, resume = score_job(it, role)
                rec = {
                    "jobId": jid,
                    "title": title,
                    "company": str(it.get("companyName") or ""),
                    "salary": str(it.get("salary60") or "面议").strip(),
                    "district": " ".join(
                        x for x in (it.get("cityDistrict"), it.get("streetName")) if x
                    ).strip() or "太原",
                    "education": str(it.get("education") or ""),
                    "experience": str(it.get("workingExp") or ""),
                    "industry": str(it.get("industryName") or ""),
                    "companySize": str(it.get("companySize") or ""),
                    "tags": tags_of(it),
                    "publishTime": str(it.get("publishTime") or ""),
                    "url": str(it.get("positionUrl") or it.get("positionURL") or ""),
                    "role": role,
                    "score": score,
                    "plus": plus,
                    "risks": risks,
                    "resume": resume,
                    "keyword": kw,
                    "first_seen": existing.get(jid, {}).get("first_seen", today),
                    "last_seen": today,
                    "live": True,
                }
                seen_today[jid] = rec
            time.sleep(0.35)

    all_jobs = dict(existing)
    all_jobs.update(seen_today)
    for jid, rec in all_jobs.items():
        rec["live"] = jid in seen_today
    jobs = sorted(
        seen_today.values(),
        key=lambda x: (x["score"], x["publishTime"]),
        reverse=True,
    )
    meta = {
        "date": today,
        "generated_at": datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "source": "智联招聘移动端公开搜索（jl=576 太原）",
        "keywords": [k for k, _ in KEYWORDS],
        "today_count": len(jobs),
        "new_count": sum(1 for j in jobs if j["first_seen"] == today),
        "history_count": len(all_jobs),
        "fetch_errors": len(FETCH_ERRORS),
    }
    DATA_FILE.write_text(
        json.dumps({"meta": meta, "jobs": list(all_jobs.values())}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return jobs, meta


PORTAL_LINKS = [
    ("BOSS直聘", "https://www.zhipin.com/web/geek/jobs?query=" + urllib.parse.quote("太原 英语老师")),
    ("智联招聘", "https://m.zhaopin.com/jobs/?jl=576&kw=" + urllib.parse.quote("英语老师")),
    ("51job", "https://we.51job.com/pc/search?jobArea=" + urllib.parse.quote("太原") + "&keyword=" + urllib.parse.quote("英语老师")),
    ("猎聘", "https://www.liepin.com/zhaopin/?city=" + urllib.parse.quote("太原") + "&key=" + urllib.parse.quote("英语老师")),
]


def render_html(jobs: list[dict], meta: dict) -> str:
    esc = htmllib.escape
    high = [j for j in jobs if j["score"] >= 85]
    sup = [j for j in jobs if j["role"] == "督导/学管"]
    teacher = [j for j in jobs if j["role"] == "英语教师"]
    new = [j for j in jobs if j["first_seen"] == meta["date"]]
    top = jobs[:5]

    def card(label, value, sub=""):
        return (
            '<div class="kpi"><div class="kpi-label">' + esc(label) + '</div>'
            '<div class="kpi-value">' + esc(str(value)) + '</div>'
            '<div class="kpi-sub">' + esc(sub) + '</div></div>'
        )

    rows = []
    for idx, j in enumerate(jobs, 1):
        cls = "high" if j["score"] >= 85 else ("mid" if j["score"] >= 80 else "low")
        is_new = j["first_seen"] == meta["date"]
        chip = '<span class="chip new">NEW</span>' if is_new else ""
        risk = (
            '<div class="risk">⚠ ' + esc("；".join(j["risks"])) + "</div>"
            if j["risks"] else ""
        )
        plus = (
            '<div class="plus">✓ ' + esc("、".join(j["plus"])) + "</div>"
            if j["plus"] else ""
        )
        tags = "".join(f'<span class="tag">{esc(t)}</span>' for t in j["tags"][:6])
        pub = j["publishTime"][:16].replace("T", " ") if j["publishTime"] else "—"
        link = (
            f'<a href="{esc(j["url"])}" target="_blank" rel="noopener">查看详情 ↗</a>'
            if j["url"] else "—"
        )
        rows.append(
            f'<tr data-role="{esc(j["role"])}" data-score="{j["score"]}" '
            f'data-high="{1 if j["score"]>=85 else 0}" data-new="{1 if is_new else 0}" '
            f'data-search="{esc((j["title"]+" "+j["company"]+" "+j["district"]+" "+" ".join(j["tags"])).lower())}">'
            f'<td class="num">{idx}</td>'
            f'<td><div class="title">{esc(j["title"])} {chip}</div>'
            f'<div class="meta-line">{esc(j["company"])} · {esc(j["district"])}</div>'
            f'{plus}{risk}<div class="tags">{tags}</div></td>'
            f'<td><span class="role {esc("sup" if j["role"]=="督导/学管" else "teacher")}">{esc(j["role"])}</span></td>'
            f'<td class="salary">{esc(j["salary"])}</td>'
            f'<td><span class="score {cls}">{j["score"]}</span><div class="resume">投：{esc(j["resume"])}版</div></td>'
            f'<td class="pub">{esc(pub)}<div class="req">{esc(j["education"])} / {esc(j["experience"])}</div></td>'
            f'<td class="act">{link}</td></tr>'
        )

    portal_html = "".join(
        f'<a class="portal" href="{esc(u)}" target="_blank" rel="noopener">{esc(n)} ↗</a>'
        for n, u in PORTAL_LINKS
    )
    top_html = "".join(
        f'<li><span class="top-score">{j["score"]}</span>'
        f'<div><b>{esc(j["title"])}</b><br><span>{esc(j["company"])} · {esc(j["salary"])} · {esc(j["district"])}</span></div>'
        + (f'<a href="{esc(j["url"])}" target="_blank" rel="noopener">查看 ↗</a>' if j["url"] else "")
        + "</li>"
        for j in top
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>太原英语教师·督导学管师 每日职位看板｜{esc(meta['date'])}</title>
<style>
:root{{--accent:#0F5C63;--gold:#B48A4A;--dark:#1A2B30;--body:#33454B;--muted:#687B80;--line:#DCE6E7;--tint:#F2F8F7;--bg:#F7F9F9;--warn:#B45309;--warnbg:#FEF3C7}}
*{{box-sizing:border-box}}body{{margin:0;font-family:"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--body);font-size:14px;line-height:1.55}}
.wrap{{max-width:1380px;margin:0 auto;padding:28px 24px 60px}}
header{{border-top:5px solid var(--accent);padding-top:18px;margin-bottom:20px}}
.kicker{{color:var(--gold);font-size:11px;letter-spacing:2px;font-weight:700}}
h1{{font-size:26px;color:var(--dark);margin:4px 0 6px;font-weight:700}}
.sub{{color:var(--muted);font-size:13px}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:18px 0}}
.kpi{{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px 16px}}
.kpi-label{{color:var(--muted);font-size:12px}}.kpi-value{{font-size:26px;font-weight:700;color:var(--accent);line-height:1.25}}
.kpi-sub{{font-size:11px;color:var(--muted)}}
.bar{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:14px 0}}
button{{border:1px solid var(--line);background:#fff;color:var(--body);padding:7px 14px;border-radius:20px;cursor:pointer;font-size:13px}}
button.active{{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}}
input[type=search]{{border:1px solid var(--line);border-radius:20px;padding:7px 14px;font-size:13px;min-width:220px;outline:none}}
input[type=search]:focus{{border-color:var(--accent)}}
.panel{{background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden}}
table{{width:100%;border-collapse:collapse}}
th{{background:var(--accent);color:#fff;text-align:left;font-size:12px;font-weight:600;padding:10px 12px;white-space:nowrap}}
td{{padding:12px;border-bottom:1px solid var(--line);vertical-align:top}}
tr:hover td{{background:#FAFDFD}}
.num{{color:var(--muted);width:38px;font-size:12px}}
.title{{font-weight:700;color:var(--dark);font-size:14px}}
.meta-line{{font-size:12px;color:var(--muted);margin-top:2px}}
.plus{{font-size:11.5px;color:#0F6E52;margin-top:4px}}
.risk{{font-size:11.5px;color:var(--warn);background:var(--warnbg);display:inline-block;padding:1px 7px;border-radius:4px;margin-top:4px}}
.tags{{margin-top:5px;display:flex;flex-wrap:wrap;gap:4px}}
.tag{{font-size:10.5px;background:var(--tint);color:#4B666B;padding:1px 6px;border-radius:3px;border:1px solid #E3EEEE}}
.role{{font-size:11px;padding:2px 8px;border-radius:12px;white-space:nowrap}}
.role.sup{{background:#E6F2F0;color:var(--accent);font-weight:600}}
.role.teacher{{background:#EEF1FA;color:#2E4A82}}
.salary{{font-weight:700;color:#B45309;white-space:nowrap;font-size:13px}}
.score{{display:inline-block;font-size:16px;font-weight:700;padding:2px 9px;border-radius:6px}}
.score.high{{background:#DCFCE7;color:#166534}}.score.mid{{background:#DBEAFE;color:#1E40AF}}.score.low{{background:#F1F5F9;color:#475569}}
.resume{{font-size:11px;color:var(--muted);margin-top:3px;white-space:nowrap}}
.pub{{font-size:11.5px;color:var(--muted);white-space:nowrap}}.req{{font-size:10.5px;color:#98A6AA;margin-top:2px}}
.act a{{color:var(--accent);text-decoration:none;font-size:12.5px;white-space:nowrap;font-weight:600}}.act a:hover{{text-decoration:underline}}
.chip.new{{background:#DC2626;color:#fff;font-size:9px;padding:1px 5px;border-radius:3px;vertical-align:middle;letter-spacing:.5px}}
.grid2{{display:grid;grid-template-columns:1.4fr 1fr;gap:16px;margin-top:22px}}
.box{{background:#fff;border:1px solid var(--line);border-radius:10px;padding:16px 18px}}
.box h2{{font-size:15px;color:var(--dark);margin:0 0 10px;border-bottom:2px solid var(--tint);padding-bottom:8px}}
.portals{{display:flex;flex-wrap:wrap;gap:8px}}
.portal{{display:inline-block;border:1px solid var(--line);border-radius:6px;padding:6px 11px;text-decoration:none;color:var(--accent);font-size:12.5px;font-weight:600}}
.portal:hover{{background:var(--tint)}}
.box p{{font-size:12px;color:var(--muted);margin:8px 0 0}}
.top-list{{list-style:none;padding:0;margin:0}}
.top-list li{{display:flex;align-items:center;gap:10px;padding:8px 0;border-bottom:1px dashed var(--line);font-size:12.5px}}
.top-list li:last-child{{border-bottom:0}}
.top-list b{{color:var(--dark)}}.top-list span{{color:var(--muted);font-size:11.5px}}
.top-list a{{margin-left:auto;color:var(--accent);text-decoration:none;white-space:nowrap;font-weight:600}}
.top-score{{background:var(--accent);color:#fff;border-radius:5px;padding:2px 7px;font-weight:700}}
footer{{margin-top:24px;color:var(--muted);font-size:11.5px;border-top:1px solid var(--line);padding-top:12px}}
@media(max-width:860px){{.grid2{{grid-template-columns:1fr}}th:nth-child(6),td:nth-child(6){{display:none}}}}
</style></head><body><div class="wrap">
<header><div class="kicker">DAILY JOB BOARD / 太原 · 教育服务方向</div>
<h1>英语教师 · 英语督导 / 学管师 每日职位看板</h1>
<div class="sub">生成时间：{esc(meta['generated_at'])}（北京时间）　｜　数据来源：{esc(meta['source'])}　｜　覆盖关键词：{esc('、'.join(meta['keywords']))}</div></header>
<div class="kpis">
{card('今日在招岗位', meta['today_count'], '已按太原+岗位相关性去重过滤')}
{card('今日新增', meta['new_count'], '首次出现在看板中的职位')}
{card('高匹配（≥85分）', len(high), '按证书/经验/职责逐项匹配')}
{card('督导 / 学管方向', len(sup), '适配度最高，主攻')}
{card('英语教师方向', len(teacher), '次选')}
</div>
<div class="bar">
<button class="active" onclick="f('all',this)">全部 {meta['today_count']}</button>
<button onclick="f('high',this)">高匹配 ≥85</button>
<button onclick="f('督导/学管',this)">督导/学管</button>
<button onclick="f('英语教师',this)">英语教师</button>
<button onclick="f('new',this)">今日新增</button>
<input type="search" id="q" placeholder="搜索公司 / 岗位 / 关键词…" oninput="render()">
</div>
<div class="panel"><table><thead><tr><th>#</th><th>职位 / 公司 / 匹配依据</th><th>方向</th><th>薪资</th><th>匹配分</th><th>发布 / 要求</th><th>直达</th></tr></thead>
<tbody id="tb">{''.join(rows)}</tbody></table></div>
<div class="grid2">
<div class="box"><h2>今日优先看这 5 个</h2><ul class="top-list">{top_html}</ul></div>
<div class="box"><h2>其他平台一键补查（需登录）</h2><div class="portals">{portal_html}</div>
<p><b>数据说明</b>：BOSS直聘、51job、猎聘的职位列表需登录或前端动态渲染，无法稳定自动抓取；本看板自动抓取智联招聘公开移动端太原页面（jl=576），以上入口供你每天手动补查。匹配分为基于简历真实经历的辅助排序，不代表用人单位实际要求；投递前请点开原链接核对岗位职责、薪资与机构资质，凡涉及续费/销售 KPI 的岗位已标黄提醒。</p></div>
</div>
<footer>张小林 · 太原求职看板 ｜ 匹配依据：初中教师资格证、TEM-4/CET-6、普通话二甲、计算机二级、初中英语1对1教学、英语督导（试听/督查/助教培训/打卡/回访/台账）、朗阁人事专员 ｜ 历史累计收录 {meta['history_count']} 个职位</footer>
</div>
<script>
let mode='all';
function f(m,btn){{mode=m;document.querySelectorAll('.bar button').forEach(b=>b.classList.remove('active'));btn.classList.add('active');render();}}
function render(){{
 const q=(document.getElementById('q').value||'').toLowerCase().trim();
 document.querySelectorAll('#tb tr').forEach(tr=>{{
  let ok=true;
  if(mode==='high') ok=tr.dataset.high==='1';
  else if(mode==='new') ok=tr.dataset.new==='1';
  else if(mode!=='all') ok=tr.dataset.role===mode;
  if(ok&&q) ok=(tr.dataset.search||'').includes(q);
  tr.style.display=ok?'':'none';
 }});
}}
</script></body></html>
"""


def main():
    jobs, meta = collect()
    BOARD_FILE.write_text(render_html(jobs, meta), encoding="utf-8")
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    (ARCHIVE / f"看板-{meta['date']}.html").write_text(
        BOARD_FILE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    try:
        import build_mobile_board
        build_mobile_board.build()
    except Exception as exc:
        print(f"  ! mobile board build failed: {exc}", file=sys.stderr)
    print(json.dumps(meta, ensure_ascii=False))
    for j in jobs[:12]:
        print(f"[{j['score']}] {j['role']} | {j['title']} | {j['company']} | {j['salary']} | {j['district']}")


if __name__ == "__main__":
    main()
