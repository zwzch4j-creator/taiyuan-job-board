#!/usr/bin/env python3
"""Daily Taiyuan English-teacher / supervisor job board generator.

Public data sources:
  1) Zhaopin mobile SSR search pages (city 576 = Taiyuan) — full keyword coverage.
  2) BOSS Zhipin Taiyuan public city page — recommended positions (BOSS keyword
     search and detail pages require login / anti-bot verification, not bypassed).
Commute reference: 太原理工大学长风住宅小区.
"""
from __future__ import annotations

import hashlib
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
MANUAL_FILE = WORK / "manual_jobs.json"
BROWSER_BOSS_FILE = WORK / "boss_browser_jobs.json"
BROWSER_STATUS_FILE = WORK / "boss_browser_status.json"
ADVICE_FILE = WORK / "llm_advice.json"
FETCH_ERRORS: list[str] = []
UA = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
        "Mobile/15E148 Safari/604.1"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}
BOSS_UA = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}
HOME_ANCHOR = "太原理工大学长风住宅小区"
TZ = ZoneInfo("Asia/Shanghai")


def commute_eval(district: str, street: str = "", tags: list[str] | None = None):
    """Return (score_delta, short_label, is_near) relative to 太原理工大学长风住宅小区."""
    loc = district + " " + street + " " + " ".join(tags or [])
    if re.search(r"阳曲|清徐|娄烦|古交|榆次|晋中|郊区", loc):
        return -8, "远郊/外市，通勤较久", False
    if "万柏林" in loc:
        bonus = 8
        if re.search(r"长风西街|新晋祠路|千峰|下元|和平|南寒|兴华|义井", loc):
            bonus += 2
        return bonus, "同区·通勤近（万柏林）", True
    if "晋源" in loc or "小店" in loc:
        return 5, "邻近区·通勤较便", True
    if "迎泽" in loc or "杏花岭" in loc:
        return 1, "跨区·市中心通勤", False
    if "尖草坪" in loc:
        return -3, "跨区·距长风较远", False
    return 0, "地点需在原链接核对", False


def fetch_boss_city() -> list[dict]:
    """Fetch BOSS Zhipin Taiyuan public city page (server-rendered recommendations)."""
    url = "https://www.zhipin.com/taiyuan/"
    try:
        req = urllib.request.Request(url, headers=BOSS_UA)
        with urllib.request.urlopen(req, timeout=20) as resp:
            text = resp.read().decode("utf-8", "ignore")
    except Exception as exc:
        FETCH_ERRORS.append(f"BOSS city page: {exc}")
        print(f"  ! BOSS fetch failed: {exc}", file=sys.stderr)
        return []
    clean = lambda x: htmllib.unescape(re.sub(r"<[^>]+>", "", x)).strip()
    blocks = re.findall(r'<a href="(/job_detail/[^"]+)"[^>]*class="job-info"[^>]*>(.*?)</a>', text, re.S)
    out = []
    seen = set()
    for href, body in blocks:
        name_m = re.search(r'<p class="name">(.*?)</p>', body, re.S)
        sal_m = re.search(r'<p class="salary">(.*?)</p>', body, re.S)
        tags = [clean(t) for t in re.findall(r"<span[^>]*>(.*?)</span>", body, re.S)]
        title = clean(name_m.group(1)) if name_m else ""
        link = "https://www.zhipin.com" + href
        if not title or link in seen or not TITLE_INCLUDE.search(title) or TITLE_EXCLUDE.search(title):
            continue
        seen.add(link)
        # 尝试在同一卡片区块内提取公司名
        pos = text.find(href)
        tail = text[pos:pos + 2600]
        cname_m = re.search(r'<div class="sub-li-bottom">.*?<img[^>]*alt="([^"]*)"', tail, re.S)
        if not cname_m:
            cname_m = re.search(r'<div class="sub-li-bottom">.*?<p>(.*?)</p>', tail, re.S)
        company = (clean(cname_m.group(1)) if cname_m else "") or "BOSS直聘企业"
        out.append({
            "jobId": "BOSS-" + hashlib.md5(link.encode()).hexdigest()[:12],
            "name": title,
            "companyName": company,
            "salary60": clean(sal_m.group(1)) if sal_m else "",
            "tags": tags,
            "url": link,
            "source": "BOSS直聘",
        })
    return out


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
    r"摄影师|幼师|保育|外教|外籍|翻译|外贸|导游|主播|运营专员|地推|市场专员|"
    r"篮球|台球|体育|教练|舞蹈|美术|书法|围棋|轮滑|音乐|健身|羽毛球|足球|乒乓球|"
    r"泳|乐器|画画|播音|主持|模特|礼仪|魔术|"
    r"巡店|门店|开店|导购|店长|零售|加盟|招商|渠道督导|业务督导|市场督导|运营督导|"
    r"公考|考公|考编|合伙人|轻创|创业合伙人"
)

ROLE_RULES = [
    ("英语教师", re.compile(r"英语老师|英语教师|英语教学|初中英语|少儿英语|双语")),
    ("督导/学管", re.compile(r"督导|学管|学习管理|教务|班主任|教学主管|教学管理|助教")),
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
    if re.search(r"高中|高中教育|高考", blob):
        risks.append("高中岗位，需核实教资学段要求")
        score -= 4
    if re.search(r"幼儿园|幼教|学前教育", blob):
        risks.append("幼儿园岗位，需核实幼教资格")
        score -= 4
    if re.search(r"续费|转介绍|销售|业绩|课程顾问|邀约到店", blob):
        risks.append("可能附销售/续费KPI，面试须问清")
        score -= 8
    if re.search(r"兼职|实习|小时|日结|周末兼职|元/时|元/天|元/小时", title + str(item.get("workType") or "") + str(item.get("salary60") or "")):
        risks.append("兼职/非全职，需核实")
        score -= 28
    if re.search(r"外教|全英文授课|母语", blob):
        risks.append("可能要求全英文/母语授课")
        score -= 8

    if item.get("source") == "BOSS直聘":
        score += 3  # BOSS 岗位经过企业实时活跃度筛选，作为轻微加权
    resume = "英语督导学管师" if role == "督导/学管" else "英语教师"
    return max(20, min(99, score)), plus[:4], risks, resume


def load_manual_raw() -> list[dict]:
    if not MANUAL_FILE.exists():
        return []
    try:
        data = json.loads(MANUAL_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(data, dict):
        data = data.get("jobs", [])
    return [x for x in data if isinstance(x, dict)]


def detect_role(title: str) -> str:
    for role, pattern in ROLE_RULES:
        if pattern.search(title):
            return role
    if re.search(r"英语|教师", title):
        return "英语教师"
    return ""


def manual_job_id(raw: dict) -> str:
    url = str(raw.get("url") or "").strip()
    if url:
        return "BOSS-" + hashlib.md5(url.encode()).hexdigest()[:12]
    key = str(raw.get("title", "")) + "|" + str(raw.get("company", ""))
    return "MANUAL-" + hashlib.md5(key.encode()).hexdigest()[:12]


def materialize_manual_job(raw: dict, existing: dict | None = None, today: str | None = None, *, keyword: str = "手动录入", manual: bool = True, source: str = "BOSS直聘") -> dict | None:
    """Turn a manually entered raw job into a scored board record."""
    title = str(raw.get("title") or "").strip()
    if not title:
        return None
    role = str(raw.get("role") or "").strip() or detect_role(title)
    if not role:
        return None
    tags = raw.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in re.split(r"[,，、/|]+", tags) if t.strip()]
    experience = str(raw.get("experience") or "").strip()
    education = str(raw.get("education") or "").strip()
    if not experience:
        experience = next((t for t in tags if re.search(r"年|经验|应届|在校", t)), "")
    if not education:
        education = next((t for t in tags if re.search(r"本科|大专|硕士|博士|中专|高中|学历不限", t)), "")
    url = str(raw.get("url") or "").strip()
    company = str(raw.get("company") or "").strip() or "公司待补充"
    salary = str(raw.get("salary") or "").strip() or "面议（详见平台）"
    district = str(raw.get("district") or "").strip() or "太原（地点待补充）"
    jid = str(raw.get("jobId") or manual_job_id(raw))
    pseudo = {"name": title, "skillLabel": [{"value": t} for t in tags],
              "salary60": salary, "source": "BOSS直聘"}
    score, plus, risks, resume = score_job(pseudo, role)
    pts, label, near = commute_eval(district, "", tags)
    score = max(20, min(99, score + pts))
    if pts >= 5:
        plus = [label] + plus[:3]
    elif pts < 0:
        risks = risks + [label]
    today = today or datetime.now(TZ).strftime("%Y-%m-%d")
    existing = existing or {}
    rec = {
        "jobId": jid,
        "title": title,
        "company": company,
        "salary": salary,
        "district": district,
        "education": education,
        "experience": experience,
        "industry": str(raw.get("industry") or "").strip(),
        "companySize": str(raw.get("companySize") or "").strip(),
        "tags": tags,
        "publishTime": str(raw.get("publishTime") or "").strip(),
        "url": url,
        "role": role,
        "score": score,
        "plus": plus[:4],
        "risks": risks,
        "resume": resume,
        "keyword": keyword,
        "source": source,
        "first_seen": existing.get("first_seen", today),
        "last_seen": today,
        "live": True,
        "commute": label,
        "near": near,
    }
    if manual:
        rec["manual"] = True
    note = str(raw.get("note") or "").strip()
    if note:
        rec["note"] = note
    issue = str(raw.get("issue") or "").strip()
    if issue:
        rec["issue"] = issue
    return rec


def load_browser_raw(today: str | None = None) -> list[dict]:
    """Load jobs scraped from the user's logged-in BOSS browser; only use today's snapshot."""
    if not BROWSER_BOSS_FILE.exists():
        return []
    try:
        data = json.loads(BROWSER_BOSS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(data, dict):
        scraped = str(data.get("scraped_at") or "")
        jobs = data.get("jobs") or []
    else:
        scraped, jobs = "", data
    if today and not scraped.startswith(today):
        return []
    out = []
    for x in jobs:
        if not isinstance(x, dict):
            continue
        title = str(x.get("title") or "").strip()
        company = str(x.get("company") or "").strip()
        if not title or not TITLE_INCLUDE.search(title) or TITLE_EXCLUDE.search(title + " " + company):
            continue
        if not detect_role(title):
            continue
        out.append(x)
    return out


def is_info_unpublished(job: dict) -> bool:
    """BOSS 公开推荐位岗位：平台页面不公开薪资/学历/经验，需明确标注。"""
    if job.get("infoUnpublished"):
        return True
    return (
        job.get("source") == "BOSS直聘"
        and not job.get("browser")
        and not job.get("manual")
        and "面议" in str(job.get("salary") or "")
    )


def load_boss_browser_status() -> dict:
    if not BROWSER_STATUS_FILE.exists():
        return {}
    try:
        data = json.loads(BROWSER_STATUS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def build_alerts(fetch_errors: int = 0) -> list[dict]:
    """Visible data-quality alerts for the board banner (never silent failures)."""
    alerts: list[dict] = []
    st = load_boss_browser_status()
    now_txt = datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")
    if st and st.get("ok") is False:
        raw_err = str(st.get("error") or "未知原因")
        login_expired = bool(re.search(r"登录|扫码|验证|安全跳转", raw_err))
        alerts.append({
            "level": "error",
            "type": "boss-login" if login_expired else "boss-scrape",
            "title": "BOSS 登录态已失效，今日 BOSS 岗位未更新" if login_expired else "BOSS 岗位抓取失败",
            "detail": (
                "请在专用 Chrome 重新扫码登录 BOSS 后重跑抓取任务"
                if login_expired else f"原因：{raw_err[:140]}"
            ),
            "time": str(st.get("time") or ""),
        })
    elif st and st.get("time") and now_txt[:10] not in str(st.get("time")):
        alerts.append({
            "level": "warn",
            "type": "boss-stale",
            "title": "今日 BOSS 登录态岗位尚未更新",
            "detail": f"最近一次抓取：{st.get('time')}；若 09:00 后仍未更新，请检查定时任务",
            "time": str(st.get("time") or ""),
        })
    if fetch_errors:
        alerts.append({
            "level": "warn",
            "type": "zl-fetch",
            "title": f"智联招聘有 {fetch_errors} 个关键词抓取失败",
            "detail": "部分岗位可能未刷新，稍后会自动重试",
            "time": now_txt,
        })
    return alerts


def job_advice_hash(job: dict) -> str:
    """Stable hash: only identity fields, so daily score/role/risk refreshes do not invalidate LLM advice."""
    keys = ["title", "company", "district", "salary", "tags"]
    payload = {k: job.get(k) for k in keys}
    return hashlib.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def rule_based_advice(job: dict) -> str:
    """Deterministic fallback so the board never shows 'AI建议待生成' after a cloud refresh."""
    score = int(job.get("score") or 0)
    risks = list(job.get("risks") or [])
    plus = list(job.get("plus") or [])
    salary = str(job.get("salary") or "")
    if score >= 85 and not risks:
        verdict = "建议投递"
    elif score >= 75 or (score >= 85 and not any("兼职|非全职|硕士|远郊" in r for r in risks)):
        verdict = "可尝试"
    else:
        verdict = "谨慎"
    match = plus[0] if plus else ("就近通勤" if job.get("near") else "岗位方向对口")
    risk = risks[0] if risks else "需面试核实薪资、排课和销售KPI"
    if "面议" in salary and "原链接" not in risk:
        risk = "面议薪资需点开原链接确认；" + risk
    resume = job.get("resume") or ("英语督导学管师" if job.get("role") == "督导/学管" else "英语教师")
    return f"结论：{verdict}。匹配：{match}。风险：{risk}。投：{resume}。"


def load_advice() -> dict:
    if not ADVICE_FILE.exists():
        return {}
    try:
        data = json.loads(ADVICE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def attach_advice(jobs) -> None:
    advice_map = load_advice()
    for job in jobs:
        jid = str(job.get("jobId") or "")
        entry = advice_map.get(jid)
        # 身份字段未变且确为 LLM 建议才复用；否则回退规则建议，
        # 但不要覆盖原有 LLM 缓存，等下次任务重新生成。
        if (
            entry
            and entry.get("advice")
            and entry.get("model") != "rule-fallback"
            and (not entry.get("hash") or entry.get("hash") == job_advice_hash(job))
        ):
            job["advice"] = entry["advice"]
            job.pop("advice_source", None)
            continue
        job["advice"] = rule_based_advice(job)
        job["advice_source"] = "rule"
    if ADVICE_FILE.parent.exists():
        ADVICE_FILE.write_text(
            json.dumps(advice_map, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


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
                    "source": "智联招聘",
                    "first_seen": existing.get(jid, {}).get("first_seen", today),
                    "last_seen": today,
                    "live": True,
                }
                seen_today[jid] = rec
            time.sleep(0.35)

    # BOSS 直聘（公开太原首页推荐位）
    for bit in fetch_boss_city():
        jid = bit["jobId"]
        title = bit["name"]
        role = "督导/学管" if ROLE_RULES[0][1].search(title) else (
            "英语教师" if ROLE_RULES[1][1].search(title) else "教育相关"
        )
        if role == "教育相关":
            continue
        pseudo = {"name": title, "skillLabel": [{"value": t} for t in bit["tags"]],
                  "salary60": bit["salary60"], "source": "BOSS直聘"}
        score, plus, risks, resume = score_job(pseudo, role)
        rec = {
            "jobId": jid,
            "title": title,
            "company": bit["companyName"],
            "salary": bit["salary60"] or "面议（详见平台）",
            "infoUnpublished": not bit["salary60"],
            "district": "太原（地点详见平台）",
            "education": "",
            "experience": "",
            "industry": "",
            "companySize": "",
            "tags": bit["tags"],
            "publishTime": "",
            "url": bit["url"],
            "role": role,
            "score": score,
            "plus": plus,
            "risks": risks,
            "resume": resume,
            "keyword": "BOSS太原首页",
            "source": "BOSS直聘",
            "first_seen": existing.get(jid, {}).get("first_seen", today),
            "last_seen": today,
            "live": True,
        }
        seen_today[jid] = rec

    # 通勤评分（以太原理工大学长风住宅小区为锚点）
    for rec in seen_today.values():
        pts, label, near = commute_eval(rec.get("district", ""), "", rec.get("tags", []))
        rec["score"] = max(20, min(99, rec["score"] + pts))
        rec["commute"] = label
        rec["near"] = near
        if pts >= 5:
            rec["plus"] = [label] + rec["plus"][:3]
        elif pts < 0:
            rec["risks"] = rec["risks"] + [label]

    # 浏览器（已登录 BOSS）当天抓取的岗位
    for raw in load_browser_raw(today):
        jid = str(raw.get("jobId") or manual_job_id(raw))
        rec = materialize_manual_job(raw, existing.get(jid), today, keyword="BOSS浏览器", manual=False)
        if rec:
            rec["browser"] = True
            seen_today[rec["jobId"]] = rec

    # 手动录入的 BOSS 岗位：每天保留，并按当前规则重新评分
    for raw in load_manual_raw():
        jid = str(raw.get("jobId") or manual_job_id(raw))
        rec = materialize_manual_job(raw, existing.get(jid), today)
        if rec:
            seen_today[rec["jobId"]] = rec

    all_jobs = dict(existing)
    all_jobs.update(seen_today)
    for jid, rec in all_jobs.items():
        rec["live"] = jid in seen_today
    attach_advice(all_jobs.values())
    jobs = sorted(
        seen_today.values(),
        key=lambda x: (x["score"], x["publishTime"]),
        reverse=True,
    )
    meta = {
        "date": today,
        "generated_at": datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "source": "智联招聘移动端（太原全量关键词）+ BOSS直聘（公开推荐位 + 浏览器登录态）",
        "home": HOME_ANCHOR,
        "source_counts": {
            "智联招聘": sum(1 for j in jobs if j.get("source") == "智联招聘"),
            "BOSS直聘": sum(1 for j in jobs if j.get("source") == "BOSS直聘"),
        },
        "near_count": sum(1 for j in jobs if j.get("near")),
        "manual_count": sum(1 for j in jobs if j.get("manual")),
        "browser_count": sum(1 for j in jobs if j.get("browser")),
        "advice_count": sum(1 for j in jobs if j.get("advice")),
        "keywords": [k for k, _ in KEYWORDS],
        "today_count": len(jobs),
        "new_count": sum(1 for j in jobs if j["first_seen"] == today),
        "history_count": len(all_jobs),
        "fetch_errors": len(FETCH_ERRORS),
        "alerts": build_alerts(len(FETCH_ERRORS)),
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
        src = j.get("source") or "智联招聘"
        src_chip = f'<span class="chip src {"boss" if src=="BOSS直聘" else "zhaopin"}">{esc(src)}</span>'
        browser_chip = '<span class="chip browser">浏览器</span>' if j.get("browser") else ""
        note_txt = f'<div class="mnote">📝 {esc(j["note"])}</div>' if j.get("note") else ""
        advice = j.get("advice") or "AI建议待生成"
        advice_txt = f'<div class="advice{" pending" if not j.get("advice") else ""}">🤖 {esc(advice)}</div>' 
        commute = j.get("commute") or ""
        commute_txt = f'<div class="commute">📍 {esc(commute)}</div>' if commute else ""
        risk = (
            '<div class="risk">⚠ ' + esc("；".join(j["risks"])) + "</div>"
            if j["risks"] else ""
        )
        plus = (
            '<div class="plus">✓ ' + esc("、".join(j["plus"])) + "</div>"
            if j["plus"] else ""
        )
        tags = "".join(f'<span class="tag">{esc(t)}</span>' for t in j["tags"][:6])
        unpub = is_info_unpublished(j)
        unpub_chip = '<span class="tag" style="background:#F1F4F5;color:#7A8A90">平台未公开</span>' if unpub else ""
        pub = j["publishTime"][:16].replace("T", " ") if j["publishTime"] else "未提供"
        sal_txt = "薪资未公开" if unpub else j["salary"]
        req_txt = "学历/经验未公开" if unpub else f'{j["education"]} / {j["experience"]}'
        link = (
            f'<a href="{esc(j["url"])}" target="_blank" rel="noopener">查看详情 ↗</a>'
            if j["url"] else "—"
        )
        rows.append(
            f'<tr data-role="{esc(j["role"])}" data-score="{j["score"]}" '
            f'data-high="{1 if j["score"]>=85 else 0}" data-new="{1 if is_new else 0}" '
            f'data-source="{esc(src)}" data-near="{1 if j.get("near") else 0}" '
            f'data-search="{esc((j["title"]+" "+j["company"]+" "+j["district"]+" "+" ".join(j["tags"])+" "+str(j.get("note") or "")+" "+str(j.get("advice") or "")).lower())}">'
            f'<td class="num">{idx}</td>'
            f'<td><div class="title">{esc(j["title"])} {chip} {src_chip} {browser_chip} {unpub_chip}</div>'
            f'<div class="meta-line">{esc(j["company"])} · {esc(j["district"])}</div>'
            f'{advice_txt}{note_txt}{commute_txt}{plus}{risk}<div class="tags">{tags}</div></td>'
            f'<td><span class="role {esc("sup" if j["role"]=="督导/学管" else "teacher")}">{esc(j["role"])}</span></td>'
            f'<td class="salary">{esc(sal_txt)}</td>'
            f'<td><span class="score {cls}">{j["score"]}</span><div class="resume">投：{esc(j["resume"])}版</div></td>'
            f'<td class="pub">{esc(pub)}<div class="req">{esc(req_txt)}</div></td>'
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

    alert_html = "".join(
        f'<div class="alert {esc(a.get("level") or "warn")}"><b>⚠ {esc(a.get("title") or "")}</b>'
        f'<span>{esc(a.get("detail") or "")}</span>'
        + (f'<time>{esc(a.get("time") or "")}</time>' if a.get("time") else "")
        + "</div>"
        for a in (meta.get("alerts") or [])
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
.alert{{border:1px solid #F5C2A0;background:#FFF7ED;border-left:4px solid #EA580C;border-radius:10px;padding:11px 14px;margin-bottom:14px}}
.alert.warn{{border-color:#F2D08A;background:#FFFBEB;border-left-color:#D97706}}
.alert b{{display:block;color:#9A3412;font-size:14px}}
.alert.warn b{{color:#92400E}}
.alert span{{display:block;color:#7C4A22;font-size:12.5px;margin-top:3px}}
.alert time{{display:block;color:#9A7B5B;font-size:11px;margin-top:4px}}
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
.chip.src{{color:#fff;font-size:9px;padding:1px 5px;border-radius:3px;vertical-align:middle}}
.chip.src.boss{{background:#00BEBD}}.chip.src.zhaopin{{background:#5B7BA8}}
.chip.browser{{background:#7C3AED;color:#fff;font-size:9px;padding:1px 5px;border-radius:3px;vertical-align:middle}}
.mnote{{font-size:11px;color:#6B7E83;margin-top:3px;white-space:pre-wrap}}
.advice{{font-size:11.5px;color:#1F3A5F;background:#EEF4FB;border-left:3px solid #5B7BA8;padding:4px 7px;margin-top:4px;line-height:1.45}}
.advice.pending{{color:#8A9499;background:#F5F7F8;border-left-color:#C7D0D3}}
.commute{{font-size:11px;color:#0F6E52;margin-top:3px}}
.grid2{{display:grid;grid-template-columns:1.4fr 1fr;gap:16px;margin-top:22px}}
.dr-open{{margin-top:10px;background:var(--accent);color:#fff;border:0;border-radius:20px;padding:8px 16px;font-size:12.5px;font-weight:700;cursor:pointer}}
.overlay{{position:fixed;inset:0;background:rgba(16,36,40,.45);z-index:20;opacity:0;visibility:hidden;transition:opacity .25s}}
.overlay.show{{opacity:1;visibility:visible}}
.drawer{{position:fixed;top:0;right:0;bottom:0;width:360px;max-width:88vw;background:#fff;z-index:21;transform:translateX(102%);transition:transform .28s cubic-bezier(.22,.8,.3,1);display:flex;flex-direction:column;box-shadow:-8px 0 30px rgba(16,36,40,.18)}}
.drawer.show{{transform:translateX(0)}}
.dr-head{{background:var(--accent);color:#fff;padding:22px 18px;position:relative}}
.dr-head h2{{margin:0;font-size:18px}}.dr-head p{{margin:4px 0 0;font-size:11.5px;opacity:.9}}
.dr-close{{position:absolute;top:16px;right:14px;width:32px;height:32px;border-radius:50%;border:1px solid rgba(255,255,255,.4);background:rgba(255,255,255,.15);color:#fff;font-size:17px;cursor:pointer}}
.dr-body{{flex:1;overflow-y:auto;padding:14px 18px}}
.dr-item{{padding:13px 0;border-bottom:1px solid var(--line)}}.dr-item:last-child{{border-bottom:0}}
.dr-name{{font-size:14px;font-weight:700;color:var(--dark)}}.dr-desc{{font-size:11px;color:var(--muted);margin-top:2px}}
.dr-btns{{display:flex;gap:8px;margin-top:9px}}
.dr-btns a{{flex:1;text-align:center;background:var(--accent);color:#fff;text-decoration:none;border-radius:8px;padding:8px;font-size:12px;font-weight:700}}
.dr-btns a.ghost{{background:#fff;color:var(--accent);border:1px solid var(--accent)}}
.dr-foot{{padding:14px 18px;border-top:1px solid var(--line);font-size:11px;color:var(--muted)}}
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
<div class="sub">生成时间：{esc(meta['generated_at'])}（北京时间）　｜　数据来源：{esc(meta['source'])}　｜　通勤锚点：{esc(meta['home'])}</div>
<button class="dr-open" onclick="openDrawer()">📄 我的简历（4 版）</button></header>
{alert_html}
<div class="kpis">
{card('今日在招岗位', meta['today_count'], 'BOSS ' + str(meta['source_counts'].get('BOSS直聘',0)) + ' · 智联 ' + str(meta['source_counts'].get('智联招聘',0)))}
{card('今日新增', meta['new_count'], '首次出现在看板中的职位')}
{card('高匹配（≥85分）', len(high), '按证书/经验/职责/通勤匹配')}
{card('近区通勤友好', meta['near_count'], '万柏林/晋源/小店，距长风住宅小区近')}
{card('督导 / 学管方向', len(sup), '适配度最高，主攻')}
</div>
<div class="bar">
<button class="active" onclick="f('all',this)">全部 {meta['today_count']}</button>
<button onclick="f('high',this)">高匹配 ≥85</button>
<button onclick="f('督导/学管',this)">督导/学管</button>
<button onclick="f('英语教师',this)">英语教师</button>
<button onclick="f('new',this)">今日新增</button>
<button onclick="f('near',this)">近区通勤</button>
<button onclick="f('BOSS直聘',this)">BOSS直聘</button>
<button onclick="f('智联招聘',this)">智联招聘</button>
<input type="search" id="q" placeholder="搜索公司 / 岗位 / 关键词…" oninput="render()">
</div>
<div class="panel"><table><thead><tr><th>#</th><th>职位 / 公司 / 匹配依据</th><th>方向</th><th>薪资</th><th>匹配分</th><th>发布 / 要求</th><th>直达</th></tr></thead>
<tbody id="tb">{''.join(rows)}</tbody></table></div>
<div class="grid2">
<div class="box"><h2>今日优先看这 5 个</h2><ul class="top-list">{top_html}</ul></div>
<div class="box"><h2>其他平台一键补查（需登录）</h2><div class="portals">{portal_html}</div>
<p><b>数据说明</b>：① 智联招聘——公开移动端太原关键词检索（jl=576），覆盖较全；② BOSS直聘——抓取太原公开城市页的推荐职位（约 3–5 个相关岗位；平台不公开薪资/学历/经验，已明确标注「平台未公开」，具体需点开原链接看），其关键词搜索/职位详情需登录并通过安全验证，未绕过反爬；③ 51job、猎聘——仍需登录，作手动补查入口。④ 浏览器抓取——使用已登录 BOSS 的专用浏览器读取搜索结果页结构化数据（薪资、学历、经验取页面明文，极少数岗位确实面议才显示「面议（详见BOSS）」）；登录失效或遇到验证码会停止并提示重新扫码，不绕过。通勤分以「{esc(meta['home'])}」为锚点，万柏林区同区 +10、晋源/小店 +5、迎泽/杏花岭 +1、尖草坪 -3、远郊 -8。匹配分仅供排序参考，投递前请核实岗位详情与机构资质。</p></div>
</div>
<footer>太原求职看板 ｜ 匹配依据：初中教师资格证、TEM-4/CET-6、普通话二甲、计算机二级、初中英语1对1教学、英语督导（试听/督查/助教培训/打卡/回访/台账）、朗阁人事专员 ｜ 历史累计收录 {meta['history_count']} 个职位</footer>
</div>
<div class="overlay" id="overlay" onclick="closeDrawer()"></div>
<aside class="drawer" id="drawer" aria-hidden="true">
<div class="dr-head"><button class="dr-close" onclick="closeDrawer()">✕</button><h2>我的简历</h2><p>4 个版本 · 在线预览或下载发送给 HR</p></div>
<div class="dr-body">
<div class="dr-item"><div class="dr-name">英语教师版</div><div class="dr-desc">初中英语教学 / 试听授课 / 家校沟通</div><div class="dr-btns"><a href="resumes/english-teacher.pdf" target="_blank" rel="noopener">在线预览</a><a class="ghost" href="resumes/english-teacher.pdf" download="张小林-英语教师-简历.pdf">立即下载</a></div></div>
<div class="dr-item"><div class="dr-name">英语督导学管师版</div><div class="dr-desc">督学 / 助教带训 / 学情台账</div><div class="dr-btns"><a href="resumes/supervisor.pdf" target="_blank" rel="noopener">在线预览</a><a class="ghost" href="resumes/supervisor.pdf" download="张小林-英语督导学管师-简历.pdf">立即下载</a></div></div>
<div class="dr-item"><div class="dr-name">人事专员版</div><div class="dr-desc">招聘 / 合同档案 / 考勤社保</div><div class="dr-btns"><a href="resumes/hr.pdf" target="_blank" rel="noopener">在线预览</a><a class="ghost" href="resumes/hr.pdf" download="张小林-人事专员-简历.pdf">立即下载</a></div></div>
<div class="dr-item"><div class="dr-name">电商运营版</div><div class="dr-desc">用户跟进 / 打卡促活 / 数据台账</div><div class="dr-btns"><a href="resumes/ecommerce.pdf" target="_blank" rel="noopener">在线预览</a><a class="ghost" href="resumes/ecommerce.pdf" download="张小林-电商运营-简历.pdf">立即下载</a></div></div>
</div>
<div class="dr-foot">⚠️ 简历含手机号、微信与邮箱，请勿公开转发。在线预览在新页面打开 PDF。</div>
</aside>
<script>
function openDrawer(){{document.getElementById('drawer').classList.add('show');document.getElementById('overlay').classList.add('show');document.getElementById('drawer').setAttribute('aria-hidden','false');document.body.style.overflow='hidden';}}
function closeDrawer(){{document.getElementById('drawer').classList.remove('show');document.getElementById('overlay').classList.remove('show');document.getElementById('drawer').setAttribute('aria-hidden','true');document.body.style.overflow='';}}
document.addEventListener('keydown',e=>{{if(e.key==='Escape')closeDrawer();}});
let mode='all';
function f(m,btn){{mode=m;document.querySelectorAll('.bar button').forEach(b=>b.classList.remove('active'));btn.classList.add('active');render();}}
function render(){{
 const q=(document.getElementById('q').value||'').toLowerCase().trim();
 document.querySelectorAll('#tb tr').forEach(tr=>{{
  let ok=true;
  if(mode==='high') ok=tr.dataset.high==='1';
  else if(mode==='new') ok=tr.dataset.new==='1';
  else if(mode==='near') ok=tr.dataset.near==='1';
  else if(mode==='BOSS直聘'||mode==='智联招聘') ok=tr.dataset.source===mode;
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
