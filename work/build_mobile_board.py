#!/usr/bin/env python3
"""Build a mobile-first card dashboard from job_board_data.json."""
from __future__ import annotations

import html as htmllib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "work" / "job_board_data.json"
OUT = ROOT / "output"


def build():
    d = json.loads(DATA.read_text(encoding="utf-8"))
    meta, jobs = d["meta"], sorted(d["jobs"], key=lambda x: (x["score"], x["publishTime"]), reverse=True)
    # Only current live jobs from the latest crawl (jobs seen today); fallback to all
    today_jobs = [j for j in jobs if j.get("live", True)] or jobs
    esc = htmllib.escape

    high = sum(1 for j in today_jobs if j["score"] >= 85)
    sup = sum(1 for j in today_jobs if j["role"] == "督导/学管")
    new = sum(1 for j in today_jobs if j["first_seen"] == meta["date"])
    near = sum(1 for j in today_jobs if j.get("near"))
    src_counts = {
        "BOSS": sum(1 for j in today_jobs if j.get("source") == "BOSS直聘"),
        "智联": sum(1 for j in today_jobs if j.get("source", "智联招聘") == "智联招聘"),
    }

    cards = []
    order = 0
    for j in today_jobs:
        order += 1
        is_new = j["first_seen"] == meta["date"]
        cls = "hi" if j["score"] >= 85 else ("mid" if j["score"] >= 80 else "lo")
        plus = f'<div class="plus">✓ {esc("、".join(j["plus"]))}</div>' if j["plus"] else ""
        risk = f'<div class="risk">⚠ {esc("；".join(j["risks"]))}</div>' if j["risks"] else ""
        tags = "".join(f'<span class="t">{esc(t)}</span>' for t in j["tags"][:5])
        pub = j["publishTime"][:10] if j["publishTime"] else "—"
        url = esc(j["url"])
        src = j.get("source") or "智联招聘"
        src_pill = f'<span class="pill {"boss" if src=="BOSS直聘" else "zl"}">{esc(src)}</span>'
        browser_pill = '<span class="pill browser">浏览器</span>' if j.get("browser") else ""
        note_txt = f'<div class="mnote">📝 {esc(j["note"])}</div>' if j.get("note") else ""
        advice = j.get("advice") or "AI建议待生成"
        advice_txt = f'<div class="advice{" pending" if not j.get("advice") else ""}">🤖 {esc(advice)}</div>'
        commute = j.get("commute") or ""
        commute_txt = f'<div class="commute">📍 {esc(commute)}</div>' if commute else ""
        cards.append(
            f'<article class="card" data-role="{esc(j["role"])}" data-high="{1 if j["score"]>=85 else 0}" '
            f'data-new="{1 if is_new else 0}" data-near="{1 if j.get("near") else 0}" '
            f'data-source="{esc(src)}" data-s="{esc((j["title"]+" "+j["company"]+" "+j["district"]+" "+" ".join(j["tags"])+" "+str(j.get("note") or "")+" "+str(j.get("advice") or "")).lower())}">'
            f'<div class="row1"><div class="ttl">{order}. {esc(j["title"])}'
            + ('<span class="new">NEW</span>' if is_new else '')
            + f'</div><div class="sc {cls}">{j["score"]}</div></div>'
            f'<div class="row2"><span class="sal">{esc(j["salary"])}</span>'
            f'<span class="pill">{esc(j["role"])}</span>'
            f'{src_pill}{browser_pill}'
            f'<span class="pill resume">投 {esc(j["resume"])}版</span></div>'
            f'<div class="co">{esc(j["company"])}　·　{esc(j["district"])}</div>'
            f'<div class="req">{esc(j["education"])} / {esc(j["experience"])}　·　发布 {esc(pub)}</div>'
            f'{advice_txt}{note_txt}{commute_txt}{plus}{risk}'
            + (f'<div class="tags">{tags}</div>' if tags else "")
            + (f'<a class="go" href="{url}" target="_blank" rel="noopener">打开原职位查看详情 ↗</a>' if url else "")
            + "</article>"
        )

    page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0F5C63">
<title>太原英语教师·学管师每日职位看板</title>
<style>
:root{{--a:#0F5C63;--g:#B48A4A;--d:#1A2B30;--b:#33454B;--m:#6B7E83;--l:#DDE7E8;--bg:#F4F7F7;--w:#B45309;--wb:#FEF3C7}}
*{{box-sizing:border-box}}body{{margin:0;font-family:-apple-system,"PingFang SC","Hiragino Sans GB",sans-serif;background:var(--bg);color:var(--b);font-size:15px;line-height:1.5;-webkit-text-size-adjust:100%;width:100%;max-width:100%;overflow-x:hidden}}
.top{{background:linear-gradient(135deg,#0F5C63,#17767D);color:#fff;padding:18px 16px 14px}}
.tk{{font-size:10px;letter-spacing:1.5px;opacity:.75;font-weight:700}}
h1{{margin:4px 0 4px;font-size:19px;line-height:1.3}}
.tm{{font-size:11.5px;opacity:.85}}
.kpis{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;margin:12px 12px 0;width:calc(100% - 24px)}}
.k{{min-width:0;padding-left:2px;padding-right:2px;background:#fff;border:1px solid var(--l);border-radius:10px;padding:9px 4px;text-align:center}}
.kv{{font-size:18px;font-weight:800;color:var(--a);line-height:1.2}}.kl{{font-size:10.5px;color:var(--m)}}
.sticky{{position:sticky;top:0;z-index:9;background:var(--bg);padding:10px 12px;border-bottom:1px solid var(--l);width:100%}}
.chips{{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;padding-bottom:8px}}.chips::-webkit-scrollbar{{display:none}}
.c{{flex:0 0 auto;border:1px solid var(--l);background:#fff;border-radius:18px;padding:6px 12px;font-size:12.5px;color:var(--b)}}
.c.on{{background:var(--a);color:#fff;border-color:var(--a);font-weight:700}}
input{{width:100%;border:1px solid var(--l);border-radius:18px;padding:9px 14px;font-size:14px;outline:none;background:#fff}}
input:focus{{border-color:var(--a)}}
.list{{width:100%;padding:12px;margin:0;display:flex;flex-direction:column;gap:10px}}
.card{{background:#fff;border:1px solid var(--l);border-radius:12px;padding:13px 14px;box-shadow:0 1px 3px rgba(15,92,99,.04)}}
.row1{{display:flex;gap:8px;align-items:flex-start}}.ttl{{flex:1;font-weight:700;font-size:15px;color:var(--d)}}
.new{{display:inline-block;background:#DC2626;color:#fff;font-size:9px;padding:1px 5px;border-radius:3px;margin-left:5px;vertical-align:middle}}
.sc{{font-size:13px;font-weight:800;padding:3px 8px;border-radius:6px;white-space:nowrap}}
.sc.hi{{background:#DCFCE7;color:#166534}}.sc.mid{{background:#DBEAFE;color:#1E40AF}}.sc.lo{{background:#EEF2F3;color:#64748B}}
.row2{{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:7px}}
.sal{{color:#C2410C;font-weight:800;font-size:16px}}
.pill{{font-size:11px;background:#E6F2F0;color:var(--a);padding:2px 8px;border-radius:10px;font-weight:600}}
.pill.resume{{background:#F5EEE4;color:#9A6B2F}}
.pill.boss{{background:#D8F7F5;color:#007A78}}.pill.zl{{background:#E9EFF8;color:#3E5C8A}}
.pill.browser{{background:#EDE9FE;color:#6D28D9}}
.mnote{{font-size:11.5px;color:#6B7E83;margin-top:4px;white-space:pre-wrap}}
.advice{{font-size:12px;color:#1F3A5F;background:#EEF4FB;border-left:3px solid #5B7BA8;padding:5px 8px;margin-top:5px;line-height:1.5;border-radius:3px}}
.advice.pending{{color:#8A9499;background:#F5F7F8;border-left-color:#C7D0D3}}
.commute{{font-size:11.5px;color:#0F6E52;margin-top:4px}}
.co{{font-size:13px;color:var(--b);margin-top:6px;font-weight:600}}
.req{{font-size:11.5px;color:var(--m);margin-top:2px}}
.plus{{font-size:12px;color:#0F6E52;margin-top:6px}}
.risk{{font-size:11.5px;color:var(--w);background:var(--wb);padding:4px 8px;border-radius:5px;margin-top:6px;display:inline-block}}
.tags{{display:flex;flex-wrap:wrap;gap:4px;margin-top:7px}}
.t{{font-size:10.5px;background:#F1F7F7;color:#4B666B;padding:2px 6px;border-radius:4px}}
.go{{max-width:100%;display:block;margin-top:10px;background:var(--a);color:#fff;text-decoration:none;text-align:center;padding:10px;border-radius:8px;font-size:14px;font-weight:700;min-height:44px;line-height:24px}}
.go:active{{opacity:.8}}
.sec{{padding:0 12px 24px}}
.box{{background:#fff;border:1px solid var(--l);border-radius:12px;padding:14px}}
.box h2{{margin:0 0 10px;font-size:14px;color:var(--d)}}
.portals{{display:grid;grid-template-columns:1fr 1fr;gap:8px}}
.pt{{display:block;text-align:center;border:1px solid var(--l);border-radius:8px;padding:10px 6px;color:var(--a);text-decoration:none;font-size:13px;font-weight:700;min-height:44px;line-height:24px}}
.note{{font-size:11.5px;color:var(--m);margin-top:10px}}
.resume-top{{background:#fff;border:1px solid var(--l);border-radius:12px;margin:12px 12px 0;padding:12px 14px}}
.rt-title{{display:flex;justify-content:space-between;align-items:center;font-size:13px;font-weight:700;color:var(--d);margin-bottom:8px}}
.rt-title span{{font-size:10px;color:var(--m);font-weight:400}}
.resume-grid{{display:flex;flex-direction:column;gap:8px}}
.resume-row{{display:flex;align-items:center;justify-content:space-between;gap:8px;border-bottom:1px dashed var(--l);padding-bottom:8px;font-size:13px}}
.resume-row:last-child{{border-bottom:0;padding-bottom:0}}
.resume-row b{{color:var(--d);font-weight:700}}
.resume-row span{{display:flex;gap:6px}}
.resume-row a{{display:inline-block;border:1px solid var(--a);color:var(--a);text-decoration:none;border-radius:6px;padding:4px 9px;font-size:11.5px;font-weight:600}}
.empty{{text-align:center;color:var(--m);padding:30px}}
footer{{text-align:center;font-size:11px;color:var(--m);padding:0 16px 30px}}
</style></head><body>
<div class="top"><div class="tk">DAILY JOB BOARD · 太原</div>
<h1>英语教师 · 督导 / 学管师<br>每日职位看板</h1>
<div class="tm">更新：{esc(meta['generated_at'])}（北京时间）｜ BOSS直聘 + 智联招聘<br>📍 通勤锚点：{esc(meta.get('home', '太原理工大学长风住宅小区'))}</div></div>
<div class="resume-top">
<div class="rt-title">我的简历 / 下载 <span>含联系方式，请勿转发</span></div>
<div class="resume-row"><b>英语教师版</b><span><a href="resumes/english-teacher.pdf" download="张小林-英语教师-简历.pdf">PDF</a><a href="resumes/english-teacher.docx" download="张小林-英语教师-简历.docx">Word</a></span></div>
<div class="resume-row"><b>英语督导学管师版</b><span><a href="resumes/supervisor.pdf" download="张小林-英语督导学管师-简历.pdf">PDF</a><a href="resumes/supervisor.docx" download="张小林-英语督导学管师-简历.docx">Word</a></span></div>
<div class="resume-row"><b>人事专员版</b><span><a href="resumes/hr.pdf" download="张小林-人事专员-简历.pdf">PDF</a><a href="resumes/hr.docx" download="张小林-人事专员-简历.docx">Word</a></span></div>
<div class="resume-row"><b>电商运营版</b><span><a href="resumes/ecommerce.pdf" download="张小林-电商运营-简历.pdf">PDF</a><a href="resumes/ecommerce.docx" download="张小林-电商运营-简历.docx">Word</a></span></div>
</div>
<div class="kpis">
<div class="k"><div class="kv">{len(today_jobs)}</div><div class="kl">今日在招</div></div>
<div class="k"><div class="kv">{near}</div><div class="kl">近区通勤</div></div>
<div class="k"><div class="kv">{high}</div><div class="kl">高匹配≥85</div></div>
<div class="k"><div class="kv">{src_counts['BOSS']}</div><div class="kl">BOSS岗位</div></div>
</div>
<div class="sticky"><div class="chips">
<button class="c on" onclick="set('all',this)">全部 {len(today_jobs)}</button>
<button class="c" onclick="set('high',this)">高匹配</button>
<button class="c" onclick="set('督导/学管',this)">督导/学管</button>
<button class="c" onclick="set('英语教师',this)">英语教师</button>
<button class="c" onclick="set('new',this)">今日新增</button>
<button class="c" onclick="set('near',this)">近区通勤</button>
<button class="c" onclick="set('BOSS直聘',this)">BOSS直聘</button>
<button class="c" onclick="set('智联招聘',this)">智联招聘</button>
</div><input id="q" type="search" placeholder="搜公司 / 岗位 / 区域…" oninput="render()"></div>
<div class="list" id="list">{''.join(cards)}</div>
<div class="sec"><div class="box"><h2>其他平台一键补查（需登录）</h2>
<div class="portals">
<a class="pt" href="https://www.zhipin.com/web/geek/jobs?query=%E5%A4%AA%E5%8E%9F%20%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">BOSS直聘 ↗</a>
<a class="pt" href="https://m.zhaopin.com/jobs/?jl=576&kw=%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">智联招聘 ↗</a>
<a class="pt" href="https://we.51job.com/pc/search?jobArea=%E5%A4%AA%E5%8E%9F&keyword=%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">51job ↗</a>
<a class="pt" href="https://www.liepin.com/zhaopin/?city=%E5%A4%AA%E5%8E%9F&key=%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">猎聘 ↗</a>
</div>
<p class="note">来源说明：BOSS直聘抓取太原公开城市页的推荐岗位，以及登录态专用浏览器搜索到的岗位（薪资/具体地点需点开原链接看；关键词搜索与详情需登录验证，未绕过反爬）；智联招聘抓取太原全量关键词结果。通勤分以「{esc(meta.get('home', '太原理工大学长风住宅小区'))}」为锚点：万柏林同区 +10、晋源/小店 +5、迎泽/杏花岭 +1、尖草坪 -3、远郊 -8。匹配分仅供排序参考，黄色提醒请点开原链接核实。浏览器抓取的 BOSS 岗位薪资因平台字体加密未解码，统一显示「面议（详见BOSS）」，请点开原链接核实；遇到验证码/登录失效会停止，不绕过。</p>
</div></div>
<footer>建议投递：督导/学管师版 → 英语教师版 → 人事专员版<br>职位以招聘平台实时页面为准</footer>
<script>
let mode='all';
function set(m,b){{mode=m;document.querySelectorAll('.chips .c').forEach(x=>x.classList.remove('on'));b.classList.add('on');render();}}
function render(){{
 const q=(document.getElementById('q').value||'').trim().toLowerCase();
 let n=0;
 document.querySelectorAll('.card').forEach(c=>{{
  let ok=true;
  if(mode==='high')ok=c.dataset.high==='1';
  else if(mode==='new')ok=c.dataset.new==='1';
  else if(mode==='near')ok=c.dataset.near==='1';
  else if(mode==='BOSS直聘'||mode==='智联招聘')ok=c.dataset.source===mode;
  else if(mode!=='all')ok=c.dataset.role===mode;
  if(ok&&q)ok=(c.dataset.s||'').includes(q);
  c.style.display=ok?'':'none';if(ok)n++;
 }});
 document.getElementById('empty').style.display=n?'none':'block';
}}
</script><div class="empty" id="empty" style="display:none">没有符合条件的职位</div>
</body></html>
"""
    (OUT / "mobile-board.html").write_text(page, encoding="utf-8")
    (OUT / "index.html").write_text(
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta http-equiv="refresh" content="0;url=mobile-board.html"></head>'
        '<body>正在打开看板…<a href="mobile-board.html">点此进入</a></body></html>',
        encoding="utf-8",
    )
    print("mobile-board.html", len(page), "bytes; cards=", len(cards))


if __name__ == "__main__":
    build()
