#!/usr/bin/env python3
"""Build a BOSS直聘-style mobile job board with a resume drawer and PWA support."""
from __future__ import annotations

import html as htmllib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "work" / "job_board_data.json"
OUT = ROOT / "output"

RESUMES = [
    ("英语教师版", "初中英语教学 / 试听授课 / 家校沟通", "english-teacher"),
    ("英语督导学管师版", "督学 / 助教带训 / 学情台账", "supervisor"),
    ("人事专员版", "招聘 / 合同档案 / 考勤社保", "hr"),
    ("电商运营版", "用户跟进 / 打卡促活 / 数据台账", "ecommerce"),
]


def build():
    d = json.loads(DATA.read_text(encoding="utf-8"))
    meta, jobs = d["meta"], sorted(d["jobs"], key=lambda x: (x["score"], x["publishTime"]), reverse=True)
    today_jobs = [j for j in jobs if j.get("live", True)] or jobs
    esc = htmllib.escape

    high = sum(1 for j in today_jobs if j["score"] >= 85)
    new = sum(1 for j in today_jobs if j["first_seen"] == meta["date"])
    near = sum(1 for j in today_jobs if j.get("near"))
    boss = sum(1 for j in today_jobs if j.get("source") == "BOSS直聘")

    cards = []
    for order, j in enumerate(today_jobs, 1):
        is_new = j["first_seen"] == meta["date"]
        cls = "hi" if j["score"] >= 85 else ("mid" if j["score"] >= 80 else "lo")
        src = j.get("source") or "智联招聘"
        pill_src = f'<span class="pill {"boss" if src=="BOSS直聘" else "zl"}">{esc(src)}</span>'
        browser_pill = '<span class="pill browser">浏览器</span>' if j.get("browser") else ""
        tags = "".join(f'<span class="t">{esc(t)}</span>' for t in (j.get("tags") or [])[:5])
        pub = (j.get("publishTime") or "")[:10] or "—"
        url = esc(j.get("url") or "")
        advice = j.get("advice") or "AI 建议待生成"
        advice_txt = (
            f'<div class="advice{" pending" if not j.get("advice") else ""}">'
            f'<span class="advice-label">AI 建议</span>{esc(advice)}</div>'
        )
        plus = f'<div class="plus">✓ {esc("、".join(j.get("plus") or []))}</div>' if j.get("plus") else ""
        risk = f'<div class="risk">⚠ {esc("；".join(j.get("risks") or []))}</div>' if j.get("risks") else ""
        commute = j.get("commute") or ""
        commute_txt = f'<span class="commute">📍 {esc(commute)}</span>' if commute else ""
        note = j.get("note") or ""
        note_txt = f'<div class="mnote">📝 {esc(note)}</div>' if note else ""
        blob = " ".join([j.get("title", ""), j.get("company", ""), j.get("district", ""),
                         " ".join(j.get("tags") or []), note, advice]).lower()
        cards.append(
            f'<article class="card" data-role="{esc(j.get("role") or "")}" data-high="{1 if j["score"]>=85 else 0}" '
            f'data-new="{1 if is_new else 0}" data-near="{1 if j.get("near") else 0}" '
            f'data-source="{esc(src)}" data-s="{esc(blob)}">'
            f'<div class="card-top"><div class="ttl">{esc(j.get("title") or "")}'
            + ('<span class="new">NEW</span>' if is_new else '')
            + f'</div><div class="sc {cls}">{j["score"]}<small>分</small></div></div>'
            f'<div class="sal-row"><span class="sal">{esc(j.get("salary") or "面议")}</span>'
            f'<span class="pill role">{esc(j.get("role") or "")}</span>{pill_src}{browser_pill}'
            f'<span class="pill resume">投 {esc(j.get("resume") or "")}版</span></div>'
            f'<div class="co">{esc(j.get("company") or "")}<span class="dot">·</span>{esc(j.get("district") or "")} {commute_txt}</div>'
            f'<div class="req">{esc(j.get("education") or "")} / {esc(j.get("experience") or "")}　·　发布 {esc(pub)}</div>'
            f'{advice_txt}{note_txt}{plus}{risk}'
            + (f'<div class="tags">{tags}</div>' if tags else "")
            + (f'<a class="go" href="{url}" target="_blank" rel="noopener">查看原职位 <span>↗</span></a>' if url else "")
            + "</article>"
        )

    drawer_items = "".join(
        f'<div class="dr-item"><div class="dr-ico">{"📄" if i==0 else "📑" if i==1 else "🗂" if i==2 else "🛒"}</div>'
        f'<div class="dr-main"><div class="dr-name">{esc(name)}</div><div class="dr-desc">{esc(desc)}</div>'
        f'<div class="dr-btns"><a href="resumes/{slug}.pdf" download>下载 PDF</a>'
        f'<a class="ghost" href="resumes/{slug}.docx" download>下载 Word</a></div></div></div>'
        for i, (name, desc, slug) in enumerate(RESUMES)
    )

    page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#00BEBD">
<meta name="description" content="太原英语教师、督导/学管师每日职位看板">
<link rel="manifest" href="manifest.json">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="职位看板">
<link rel="apple-touch-icon" href="icon-192.png">
<title>太原职位看板</title>
<style>
:root{{--brand:#00BEBD;--brand-d:#009E9E;--brand-l:#E6FAF9;--ink:#1A2B30;--body:#33454B;--muted:#8A9A9D;--line:#EBF0F1;--bg:#F5F7F8;--sal:#FF6A2B;--warn:#B45309;--wb:#FFF6E5;--blue:#EEF4FB;--blue-d:#1F3A5F;--shadow:0 2px 10px rgba(20,70,75,.05)}}
*{{box-sizing:border-box;-webkit-tap-highlight-color:transparent}}
body{{margin:0;font-family:-apple-system,"PingFang SC","Hiragino Sans GB",sans-serif;background:var(--bg);color:var(--body);font-size:15px;line-height:1.5;-webkit-text-size-adjust:100%;width:100%;max-width:100%;overflow-x:hidden;padding-bottom:calc(66px + env(safe-area-inset-bottom))}}
.appbar{{background:var(--brand);color:#fff;padding:calc(14px + env(safe-area-inset-top)) 16px 16px}}
.ab-row{{display:flex;align-items:center;justify-content:space-between;gap:10px}}
.brand{{display:flex;align-items:center;gap:9px}}
.logo{{width:32px;height:32px;border-radius:9px;background:rgba(255,255,255,.18);display:flex;align-items:center;justify-content:center;font-size:17px;font-weight:800}}
.ab-title{{font-size:17px;font-weight:800;letter-spacing:.5px;line-height:1.2}}
.ab-sub{{font-size:10.5px;opacity:.85;letter-spacing:1px}}
.ab-actions{{display:flex;gap:8px}}
.ab-btn{{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.35);color:#fff;border-radius:20px;padding:7px 12px;font-size:12.5px;font-weight:700;min-height:36px;text-decoration:none;display:inline-flex;align-items:center;gap:4px;cursor:pointer}}
.ab-btn:active{{background:rgba(255,255,255,.3)}}
.ab-meta{{margin-top:10px;font-size:11.5px;opacity:.92;display:flex;flex-wrap:wrap;gap:4px 10px}}
.kpis{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:12px 12px 0}}
.k{{background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 4px;text-align:center;box-shadow:var(--shadow)}}
.kv{{font-size:20px;font-weight:800;color:var(--brand-d);line-height:1.2;font-variant-numeric:tabular-nums}}
.kl{{font-size:10.5px;color:var(--muted);margin-top:2px;white-space:nowrap}}
.sticky{{position:sticky;top:0;z-index:9;background:rgba(245,247,248,.96);backdrop-filter:blur(8px);padding:10px 12px 8px;border-bottom:1px solid var(--line);width:100%}}
.chips{{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;padding-bottom:8px}}.chips::-webkit-scrollbar{{display:none}}
.c{{flex:0 0 auto;border:1px solid var(--line);background:#fff;border-radius:18px;padding:6px 13px;font-size:12.5px;color:var(--body);cursor:pointer}}
.c.on{{background:var(--brand);color:#fff;border-color:var(--brand);font-weight:700}}
.search-wrap{{position:relative}}
.search-wrap::before{{content:"🔍";position:absolute;left:13px;top:50%;transform:translateY(-50%);font-size:13px;opacity:.6}}
input{{width:100%;border:1px solid var(--line);border-radius:20px;padding:9px 14px 9px 36px;font-size:14px;outline:none;background:#fff;box-shadow:var(--shadow)}}
input:focus{{border-color:var(--brand)}}
.list{{width:100%;padding:12px;margin:0;display:flex;flex-direction:column;gap:10px}}
.card{{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px;box-shadow:var(--shadow)}}
.card-top{{display:flex;gap:8px;align-items:flex-start}}
.ttl{{flex:1;font-weight:700;font-size:15.5px;color:var(--ink);line-height:1.4}}
.new{{display:inline-block;background:#FF4D4F;color:#fff;font-size:9px;padding:1px 5px;border-radius:4px;margin-left:5px;vertical-align:2px;letter-spacing:.5px}}
.sc{{flex:0 0 auto;font-size:15px;font-weight:800;padding:2px 9px;border-radius:8px;white-space:nowrap;font-variant-numeric:tabular-nums}}
.sc small{{font-size:9px;font-weight:600;margin-left:1px}}
.sc.hi{{background:var(--brand-l);color:#00857F}}.sc.mid{{background:#EDF3FF;color:#2E5BA8}}.sc.lo{{background:#F1F4F5;color:#7A8A90}}
.sal-row{{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:8px}}
.sal{{color:var(--sal);font-weight:800;font-size:16px}}
.pill{{font-size:10.5px;background:#F0F6F6;color:#4B7075;padding:2px 8px;border-radius:6px;font-weight:600;white-space:nowrap}}
.pill.role{{background:var(--brand-l);color:#00857F}}
.pill.resume{{background:#FFF3E8;color:#B06A25}}
.pill.boss{{background:#D8F7F5;color:#007A78}}.pill.zl{{background:#E9EFF8;color:#3E5C8A}}
.pill.browser{{background:#EDE9FE;color:#6D28D9}}
.co{{font-size:12.5px;color:var(--body);margin-top:7px;font-weight:600}}
.dot{{margin:0 5px;color:var(--muted)}}
.commute{{font-size:11px;color:#0F8A6E;font-weight:600;margin-left:4px}}
.req{{font-size:11.5px;color:var(--muted);margin-top:2px}}
.advice{{font-size:12px;color:var(--blue-d);background:var(--blue);border-left:3px solid #7BA4D0;padding:6px 9px;margin-top:8px;line-height:1.55;border-radius:0 6px 6px 0}}
.advice-label{{display:inline-block;background:#DCEAF8;color:#2B5D91;font-size:10px;font-weight:800;padding:1px 6px;border-radius:4px;margin-right:6px;vertical-align:1px}}
.advice.pending{{color:#8A9499;background:#F5F7F8;border-left-color:#C7D0D3}}
.mnote{{font-size:11.5px;color:#6B7E83;margin-top:6px;white-space:pre-wrap}}
.plus{{font-size:11.5px;color:#0F8A6E;margin-top:6px}}
.risk{{font-size:11.5px;color:var(--warn);background:var(--wb);padding:4px 8px;border-radius:6px;margin-top:6px;display:inline-block}}
.tags{{display:flex;flex-wrap:wrap;gap:4px;margin-top:8px}}
.t{{font-size:10.5px;background:#F4F8F8;color:#4B666B;padding:2px 7px;border-radius:4px}}
.go{{display:block;margin-top:11px;background:var(--brand);color:#fff;text-decoration:none;text-align:center;padding:10px;border-radius:9px;font-size:13.5px;font-weight:700;min-height:44px;line-height:24px}}
.go:active{{background:var(--brand-d)}}
.go span{{font-size:12px}}
.sec{{padding:0 12px 16px}}
.box{{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px;box-shadow:var(--shadow)}}
.box h2{{margin:0 0 10px;font-size:14px;color:var(--ink)}}
.portals{{display:grid;grid-template-columns:1fr 1fr;gap:8px}}
.pt{{display:block;text-align:center;border:1px solid var(--line);border-radius:9px;padding:10px 6px;color:var(--brand-d);text-decoration:none;font-size:12.5px;font-weight:700;min-height:42px;line-height:22px;background:#FAFDFD}}
.note{{font-size:11.5px;color:var(--muted);margin-top:10px}}
footer{{text-align:center;font-size:11px;color:var(--muted);padding:0 16px 24px}}
.empty{{text-align:center;color:var(--muted);padding:30px}}
.tabbar{{position:fixed;bottom:0;left:0;right:0;z-index:10;background:#fff;border-top:1px solid var(--line);display:grid;grid-template-columns:repeat(4,1fr);padding-bottom:env(safe-area-inset-bottom);box-shadow:0 -2px 12px rgba(20,70,75,.04)}}
.tab{{border:0;background:none;padding:9px 0 7px;font-size:10.5px;color:var(--muted);display:flex;flex-direction:column;align-items:center;gap:2px;cursor:pointer}}
.tab .ic{{font-size:19px;line-height:1}}
.tab.on{{color:var(--brand-d);font-weight:700}}
.overlay{{position:fixed;inset:0;background:rgba(16,36,40,.45);z-index:20;opacity:0;visibility:hidden;transition:opacity .25s;backdrop-filter:blur(2px)}}
.overlay.show{{opacity:1;visibility:visible}}
.drawer{{position:fixed;top:0;right:0;bottom:0;width:86%;max-width:380px;background:#fff;z-index:21;transform:translateX(102%);transition:transform .28s cubic-bezier(.22,.8,.3,1);display:flex;flex-direction:column;box-shadow:-8px 0 30px rgba(16,36,40,.18)}}
.drawer.show{{transform:translateX(0)}}
.dr-head{{background:var(--brand);color:#fff;padding:calc(20px + env(safe-area-inset-top)) 18px 18px;position:relative}}
.dr-head h2{{margin:0;font-size:18px;font-weight:800}}
.dr-head p{{margin:4px 0 0;font-size:11.5px;opacity:.9}}
.dr-close{{position:absolute;top:calc(16px + env(safe-area-inset-top));right:14px;width:32px;height:32px;border-radius:50%;border:1px solid rgba(255,255,255,.4);background:rgba(255,255,255,.15);color:#fff;font-size:17px;line-height:1;cursor:pointer}}
.dr-body{{flex:1;overflow-y:auto;padding:14px}}
.dr-item{{display:flex;gap:11px;padding:13px 0;border-bottom:1px solid var(--line)}}
.dr-item:last-child{{border-bottom:0}}
.dr-ico{{flex:0 0 auto;width:40px;height:40px;border-radius:11px;background:var(--brand-l);display:flex;align-items:center;justify-content:center;font-size:19px}}
.dr-main{{flex:1;min-width:0}}
.dr-name{{font-size:14px;font-weight:700;color:var(--ink)}}
.dr-desc{{font-size:11px;color:var(--muted);margin-top:2px}}
.dr-btns{{display:flex;gap:7px;margin-top:9px}}
.dr-btns a{{flex:1;text-align:center;background:var(--brand);color:#fff;text-decoration:none;border-radius:8px;padding:8px 4px;font-size:12px;font-weight:700;min-height:36px;line-height:20px}}
.dr-btns a.ghost{{background:#fff;color:var(--brand-d);border:1px solid var(--brand)}}
.dr-foot{{padding:12px 16px calc(16px + env(safe-area-inset-bottom));border-top:1px solid var(--line);font-size:11px;color:var(--muted);background:#FAFDFD}}
</style></head><body>
<div class="appbar">
<div class="ab-row"><div class="brand"><div class="logo">职</div><div><div class="ab-title">太原职位看板</div><div class="ab-sub">ENGLISH TEACHING · TAIYUAN</div></div></div>
<div class="ab-actions"><button class="ab-btn" id="installBtn" style="display:none">⬇ 安装</button><button class="ab-btn" onclick="openDrawer()">📄 简历</button></div></div>
<div class="ab-meta"><span>🕒 更新 {esc(meta.get('generated_at',''))}</span><span>📍 {esc(meta.get('home','太原理工大学长风住宅小区'))}</span></div>
</div>
<div class="kpis">
<div class="k"><div class="kv">{len(today_jobs)}</div><div class="kl">在招岗位</div></div>
<div class="k"><div class="kv">{high}</div><div class="kl">高匹配≥85</div></div>
<div class="k"><div class="kv">{near}</div><div class="kl">近区通勤</div></div>
<div class="k"><div class="kv">{boss}</div><div class="kl">BOSS岗位</div></div>
</div>
<div class="sticky"><div class="chips">
<button class="c on" onclick="set('all',this)">全部 {len(today_jobs)}</button>
<button class="c" onclick="set('high',this)">高匹配</button>
<button class="c" onclick="set('督导/学管',this)">督导/学管</button>
<button class="c" onclick="set('英语教师',this)">英语教师</button>
<button class="c" onclick="set('new',this)">今日新增 {new}</button>
<button class="c" onclick="set('near',this)">近区通勤</button>
<button class="c" onclick="set('BOSS直聘',this)">BOSS直聘</button>
<button class="c" onclick="set('智联招聘',this)">智联招聘</button>
</div><div class="search-wrap"><input id="q" type="search" placeholder="搜公司 / 岗位 / 区域 / AI建议…" oninput="render()"></div></div>
<div class="list" id="list">{''.join(cards)}</div>
<div class="empty" id="empty" style="display:none">没有符合条件的职位</div>
<div class="sec"><div class="box"><h2>其他平台一键补查（需登录）</h2>
<div class="portals">
<a class="pt" href="https://www.zhipin.com/web/geek/jobs?query=%E5%A4%AA%E5%8E%9F%20%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">BOSS直聘 ↗</a>
<a class="pt" href="https://m.zhaopin.com/jobs/?jl=576&kw=%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">智联招聘 ↗</a>
<a class="pt" href="https://we.51job.com/pc/search?jobArea=%E5%A4%AA%E5%8E%9F&keyword=%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">51job ↗</a>
<a class="pt" href="https://www.liepin.com/zhaopin/?city=%E5%A4%AA%E5%8E%9F&key=%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">猎聘 ↗</a>
</div>
<p class="note">来源：智联招聘公开移动端 + BOSS直聘公开推荐位及登录态浏览器搜索（薪资因字体加密未解码，显示「面议（详见BOSS）」，请点原链接确认；遇验证码/登录失效会停止，不绕过）。通勤分以「{esc(meta.get('home','太原理工大学长风住宅小区'))}」为锚点：万柏林 +10、晋源/小店 +5、迎泽/杏花岭 +1、尖草坪 -3、远郊 -8。匹配分与 AI 建议仅供排序参考，投递前请核实岗位详情与机构资质。</p>
</div></div>
<footer>建议投递：督导/学管师版 → 英语教师版 → 人事专员版<br>职位以招聘平台实时页面为准</footer>
<div class="tabbar">
<button class="tab on" id="tabJobs" onclick="window.scrollTo({{top:0,behavior:'smooth'}})"><span class="ic">💼</span>职位</button>
<button class="tab" onclick="openDrawer()"><span class="ic">📄</span>简历</button>
<button class="tab" onclick="document.querySelector('.sec').scrollIntoView({{behavior:'smooth'}})"><span class="ic">ℹ️</span>说明</button>
<button class="tab" id="tabInstall" onclick="doInstall()"><span class="ic">⬇️</span>安装</button>
</div>
<div class="overlay" id="overlay" onclick="closeDrawer()"></div>
<aside class="drawer" id="drawer" aria-hidden="true">
<div class="dr-head"><button class="dr-close" onclick="closeDrawer()" aria-label="关闭">✕</button><h2>我的简历</h2><p>4 个版本 · 可直接下载或转发给 HR</p></div>
<div class="dr-body">{drawer_items}</div>
<div class="dr-foot">⚠️ 简历含手机号、微信与邮箱，请勿公开转发。</div>
</aside>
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
function openDrawer(){{document.getElementById('drawer').classList.add('show');document.getElementById('overlay').classList.add('show');document.getElementById('drawer').setAttribute('aria-hidden','false');document.body.style.overflow='hidden';}}
function closeDrawer(){{document.getElementById('drawer').classList.remove('show');document.getElementById('overlay').classList.remove('show');document.getElementById('drawer').setAttribute('aria-hidden','true');document.body.style.overflow='';}}
document.addEventListener('keydown',e=>{{if(e.key==='Escape')closeDrawer();}});
let deferred=null;
const isStandalone=window.matchMedia('(display-mode: standalone)').matches||window.navigator.standalone===true;
window.addEventListener('beforeinstallprompt',e=>{{e.preventDefault();deferred=e;if(!isStandalone)document.getElementById('installBtn').style.display='inline-flex';}});
function doInstall(){{
 if(deferred){{deferred.prompt();deferred.userChoice.then(()=>{{deferred=null;document.getElementById('installBtn').style.display='none';}});return;}}
 if(isStandalone){{alert('已作为 APP 安装，看板每天自动更新');return;}}
 if(/iPad|iPhone|iPod/.test(navigator.userAgent)){{alert('iPhone 安装方法：点 Safari 底部「分享」→「添加到主屏幕」');return;}}
 alert('在 Chrome / Edge 菜单中选「安装应用」或「添加到主屏幕」即可');
}}
document.getElementById('installBtn').onclick=doInstall;
if('serviceWorker' in navigator){{window.addEventListener('load',()=>navigator.serviceWorker.register('sw.js').catch(()=>{{}}));}}
</script>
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
