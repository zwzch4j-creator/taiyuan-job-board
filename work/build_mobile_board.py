#!/usr/bin/env python3
"""Build a BOSS直聘-style mobile job board with a resume drawer and PWA support."""
from __future__ import annotations

import html as htmllib
import json
import os
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "work" / "job_board_data.json"
OUT = ROOT / "output"

# 云端投递记录 API（Cloudflare Pages Functions + D1）；设空字符串可隐藏登录同步入口
CLOUD_API = os.environ.get("TY_CLOUD_API", "https://ty-job-board-api.pages.dev").rstrip("/")

RESUMES = [
    ("英语教师版", "初中英语教学 / 试听授课 / 家校沟通", "english-teacher"),
    ("英语督导学管师版", "督学 / 助教带训 / 学情台账", "supervisor"),
    ("人事专员版", "招聘 / 合同档案 / 考勤社保", "hr"),
    ("电商运营版", "用户跟进 / 打卡促活 / 数据台账", "ecommerce"),
]
HANDBOOK = ("职业定位与面试备考手册", "8 页 · 职业分析 / 话术逐字稿 / 7 天计划", "handbook")

# BOSS 风格打招呼语：按投递简历版本切换，附带通勤信息
GREET_TPL = {
    "英语教师": "您好，我是张小林，商务英语本科，有初中教师资格证和英语专四，做过初中英语1对1教学，帮多名基础薄弱学生从二三十分提到及格线。看到贵司「{title}」很感兴趣，方便聊一下吗？",
    "英语督导学管师": "您好，我是张小林，有初中英语教学和英语督导经验，做过试听授课、课堂督查、助教培训和学情台账。看到「{title}」很感兴趣，方便聊一下吗？",
    "人事专员": "您好，我是张小林，在朗阁培训中心做过一年多人事专员，负责招聘、入转调离、合同档案、考勤社保和新员工培训。看到「{title}」很感兴趣，方便聊一下吗？",
    "电商运营": "您好，我是张小林，做过学员回访、打卡督促和学情台账，沟通跟进和数据记录比较扎实。看到「{title}」很感兴趣，方便聊一下吗？",
}

# 简历关键词覆盖度：标签 -> (状态, 说明)
TAG_STATUS = {
    "教师资格证书": ("✓ 已具备", "初中教师资格证"),
    "教师资格证": ("✓ 已具备", "初中教师资格证"),
    "英语专业四级": ("✓ 已具备", "TEM-4"),
    "本科": ("✓ 已具备", "本科学历"),
    "普通话水平测试二级甲等证书": ("✓ 已具备", "普通话二甲"),
    "一对一授课": ("✓ 已具备", "1对1 教学经验"),
    "初中教育": ("✓ 已具备", "初中英语教学"),
    "家校沟通": ("✓ 已具备", "家长回访 / 学情反馈"),
    "学员服务": ("✓ 已具备", "学员回访与跟进"),
    "助教": ("✓ 已具备", "单词助教培训"),
    "英语": ("✓ 已具备", "商务英语本科"),
    "线下授课": ("△ 部分具备", "1对1 为线上，线下班课需试讲证明"),
    "集体授课": ("✗ 待补", "缺班课经验，可突出试听课与助教带训"),
    "少儿英语": ("△ 部分具备", "有少儿英语教学经历"),
    "小学教育": ("△ 部分具备", "有少儿英语教学经历"),
    "教研": ("✗ 待补", "建议整理 1 份学情分析或单词带学 SOP"),
    "英语专业八级": ("✗ 待补", "专八未考，优先投要求专四的岗位"),
    "高中教育": ("✗ 待补", "需核实教资学段要求"),
    "雅思": ("✗ 待补", "非主投方向，可暂缓"),
    "托福": ("✗ 待补", "非主投方向，可暂缓"),
    "KET": ("✗ 待补", "少儿方向可考虑"),
    "PET": ("✗ 待补", "少儿方向可考虑"),
    "销售": ("✗ 待补", "偏销售岗，谨慎投递"),
    "课程顾问": ("✗ 待补", "偏销售岗，谨慎投递"),
    "续费": ("✗ 待补", "需准备转化话术"),
    "经验不限": ("✓ 已具备", "1-3 年教学 / 督导经验"),
    "1-3年": ("✓ 已具备", "教学与督导经历符合"),
    "3-5年": ("✗ 待补", "经验年限偏高，面试需说明稳定性"),
}

GAP_RULES = [
    ("高中/高考岗位", r"高中|高考", "你只有初中教资，投前先问清是否接受初中教资；长期想拓宽可考虑增考高中教资"),
    ("要求更高语言成绩", r"专八|英语专业八级|TEM-8|雅思|托福|KET|PET", "这类岗位占比不低，优先投要求专四的；若想进国际教育方向再评估雅思"),
    ("可能含销售/续费 KPI", r"续费|转介绍|销售|业绩|课程顾问|邀约到店", "面试必问考核方式，准备 1 个你做学员留存/回访的具体案例"),
    ("经验年限偏高", r"3-5年|5-10年|5年以上", "年限不足时用成果说话：提分案例、带训人数、流程沉淀"),
    ("学历要求偏高", r"硕士|研究生", "可主动说明教学成果，优先投本科即可的岗位"),
    ("兼职/非全职", r"兼职|实习|元/时|元/天|元/小时", "时薪普遍偏低，仅作过渡备选"),
    ("远郊或外市", r"阳曲|清徐|娄烦|古交|榆次|晋中", "通勤成本高，建议先算清往返时间再决定"),
]


def _info_unpublished(j: dict) -> bool:
    """BOSS 公开推荐位岗位：平台页面不公开薪资/学历/经验。"""
    if j.get("infoUnpublished"):
        return True
    return (
        j.get("source") == "BOSS直聘"
        and not j.get("browser")
        and not j.get("manual")
        and "面议" in str(j.get("salary") or "")
    )


def build():
    d = json.loads(DATA.read_text(encoding="utf-8"))
    meta, jobs = d["meta"], sorted(d["jobs"], key=lambda x: (x["score"], x["publishTime"]), reverse=True)
    today_jobs = [j for j in jobs if j.get("live", True)] or jobs
    esc = htmllib.escape

    high = sum(1 for j in today_jobs if j["score"] >= 85)
    new = sum(1 for j in today_jobs if j["first_seen"] == meta["date"])
    near = sum(1 for j in today_jobs if j.get("near"))
    boss = sum(1 for j in today_jobs if j.get("source") == "BOSS直聘")

    alerts = meta.get("alerts") or []
    alert_html = "".join(
        f'<div class="alertbar {esc(a.get("level") or "warn")}">'
        f'<b>⚠ {esc(a.get("title") or "")}</b>'
        f'<span>{esc(a.get("detail") or "")}</span>'
        + (f'<i>{esc(a.get("time") or "")}</i>' if a.get("time") else "")
        + "</div>"
        for a in alerts
    )

    # ---- 打招呼语（按简历版本 + 通勤）----
    greet_map = {}
    for j in today_jobs:
        ver = j.get("resume") or ("英语督导学管师" if j.get("role") == "督导/学管" else "英语教师")
        tpl = GREET_TPL.get(ver, GREET_TPL["英语教师"])
        text = tpl.format(title=(j.get("title") or "该岗位").strip())
        if j.get("near"):
            text += "我住在长风住宅小区，通勤方便。"
        greet_map[str(j.get("jobId") or "")] = text

    # ---- 提升建议：按风险类别聚合 ----
    gap_items = []
    for name, pattern, action in GAP_RULES:
        hit = [j for j in today_jobs
               if re.search(pattern, " ".join([j.get("title") or "", " ".join(j.get("tags") or []),
                                               " ".join(j.get("risks") or []), str(j.get("salary") or "")]))]
        if hit:
            gap_items.append((len(hit), name, action))
    gap_items.sort(key=lambda x: -x[0])
    gap_html = "".join(
        f'<li><b>{cnt} 个岗位 · {esc(name)}</b><span>{esc(action)}</span></li>'
        for cnt, name, action in gap_items[:6]
    ) or '<li><b>暂无明显短板</b><span>当前在招岗位与你的资质基本匹配</span></li>'

    # ---- 简历关键词覆盖度 ----
    tag_counter = Counter()
    for j in today_jobs:
        for t in (j.get("tags") or []):
            tag_counter[str(t).strip()] += 1
    kw_html = ""
    for tag, cnt in tag_counter.most_common(12):
        status, note = TAG_STATUS.get(tag, ("△ 待核实", ""))
        cls = "ok" if status.startswith("✓") else ("warn" if status.startswith("△") else "miss")
        kw_html += (f'<div class="kw {cls}"><b>{esc(tag)}</b><i>{cnt} 个岗位</i>'
                    f'<span>{esc(status)}{" · " + esc(note) if note else ""}</span></div>')

    cards = []
    for order, j in enumerate(today_jobs, 1):
        is_new = j["first_seen"] == meta["date"]
        cls = "hi" if j["score"] >= 85 else ("mid" if j["score"] >= 80 else "lo")
        src = j.get("source") or "智联招聘"
        pill_src = f'<span class="pill {"boss" if src=="BOSS直聘" else "zl"}">{esc(src)}</span>'
        browser_pill = '<span class="pill browser">浏览器</span>' if j.get("browser") else ""
        tags = "".join(f'<span class="t">{esc(t)}</span>' for t in (j.get("tags") or [])[:5])
        pub = (j.get("publishTime") or "")[:10]
        pub_txt = f"发布 {pub}" if pub else "发布日期未提供"
        unpub = _info_unpublished(j)
        sal_txt = "薪资未公开" if unpub else (j.get("salary") or "面议")
        unpub_pill = '<span class="pill unpub">平台未公开</span>' if unpub else ""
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
        jid = esc(str(j.get("jobId") or ""))
        req_txt = "学历/经验未公开" if unpub else (" / ".join(x for x in ((j.get("education") or "").strip(), (j.get("experience") or "").strip()) if x) or "要求详见原职位")
        cards.append(
            f'<article class="card" data-id="{jid}" data-role="{esc(j.get("role") or "")}" data-high="{1 if j["score"]>=85 else 0}" '
            f'data-new="{1 if is_new else 0}" data-near="{1 if j.get("near") else 0}" '
            f'data-source="{esc(src)}" data-s="{esc(blob)}">'
            f'<div class="card-top"><div class="ttl">{esc(j.get("title") or "")}'
            + ('<span class="new">NEW</span>' if is_new else '')
            + f'<span class="st-badge" data-st></span></div><div class="sc {cls}">{j["score"]}<small>分</small></div></div>'
            f'<div class="sal-row"><span class="sal{" unpub" if unpub else ""}">{esc(sal_txt)}</span>'
            f'<span class="pill role">{esc(j.get("role") or "")}</span>{pill_src}{browser_pill}{unpub_pill}'
            f'<span class="pill resume">投 {esc(j.get("resume") or "")}版</span></div>'
            f'<div class="co">{esc(j.get("company") or "")}<span class="dot">·</span>{esc(j.get("district") or "")} {commute_txt}</div>'
            f'<div class="req">{esc(req_txt)}　·　{esc(pub_txt)}</div>'
            f'{advice_txt}{note_txt}{plus}{risk}'
            + (f'<div class="tags">{tags}</div>' if tags else "")
            + (f'<a class="go" href="{url}" data-src="{esc(src)}" target="_blank" rel="noopener">查看原职位 <span>↗</span></a>' if url else "")
            + f'<div class="act-row"><button class="act-btn" onclick="copyGreet(\'{jid}\')">💬 复制打招呼语</button>'
              f'<button class="act-btn mark" data-mk="{jid}" onclick="openSheet(\'{jid}\')">📌 标记投递</button></div>'
            + "</article>"
        )

    drawer_items = "".join(
        f'<div class="dr-item"><div class="dr-ico">{"📄" if i==0 else "📑" if i==1 else "🗂" if i==2 else "🛒"}</div>'
        f'<div class="dr-main"><div class="dr-name">{esc(name)}</div><div class="dr-desc">{esc(desc)}</div>'
        f'<div class="dr-btns"><a href="resumes/{slug}.pdf" download>下载 PDF</a>'
        f'<a class="ghost" href="resumes/{slug}.docx" download>下载 Word</a></div></div></div>'
        for i, (name, desc, slug) in enumerate(RESUMES)
    )
    drawer_items += (
        f'<div class="dr-item"><div class="dr-ico">📘</div><div class="dr-main">'
        f'<div class="dr-name">{esc(HANDBOOK[0])}</div><div class="dr-desc">{esc(HANDBOOK[1])}</div>'
        f'<div class="dr-btns"><a href="resumes/{HANDBOOK[2]}.pdf" download>下载 PDF</a>'
        f'<a class="ghost" href="resumes/{HANDBOOK[2]}.docx" download>下载 Word</a></div></div></div>'
    )

    greet_json = json.dumps(greet_map, ensure_ascii=False).replace("</", "<\\/")
    cloud_row_html = """
<div class="cloud-row" id="cloudRow">
  <span class="cloud-status" id="cloudStatus" onclick="cloudTap()">☁ 未登录 · 记录仅保存在本机</span>
  <button class="cloud-btn" id="cloudBtn" data-act="login" onclick="cloudBtnTap()">登录同步</button>
</div>"""
    auth_html = """
<div class="guide-mask" id="authMask" onclick="if(event.target===this)closeAuth()">
 <div class="guide-box">
  <div class="sh-title" id="authTitle">登录云端同步</div>
  <div class="sh-sub">单用户账号：登录同一账号即可在多台设备看到投递记录，记录仅自己可见。</div>
  <form onsubmit="submitAuth(event)">
   <input class="sh-note" id="authEmail" type="email" inputmode="email" autocomplete="username" placeholder="邮箱" style="margin-bottom:8px">
   <input class="sh-note" id="authPwd" type="password" autocomplete="current-password" placeholder="密码（至少 8 位）" style="margin-bottom:8px">
   <div class="auth-msg" id="authMsg"></div>
   <button class="sh-opt auth-primary" id="authSubmit" type="submit">登录并同步</button>
  </form>
  <button class="sh-opt auth-link" id="authSwitch" type="button" onclick="switchAuth(window.authMode==='login'?'register':'login')">首次使用？创建账号</button>
  <button class="sh-opt" type="button" onclick="closeAuth()">取消</button>
 </div>
</div>"""
    cloud_css = """
.cloud-row{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:8px}
.cloud-status{flex:1;font-size:11.5px;color:#5B7075;background:#F5F8F8;border:1px solid var(--line);border-radius:8px;padding:7px 9px;line-height:1.35;cursor:pointer}
.cloud-status.ok{color:#0F8A6E;background:#F0FBF7;border-color:#CDEEE3}
.cloud-status.err{color:#B45309;background:#FFF7ED;border-color:#F5C2A0}
.cloud-btn{border:1px solid var(--brand);background:#fff;color:var(--brand-d);border-radius:8px;padding:8px 11px;font-size:12px;font-weight:700;cursor:pointer;white-space:nowrap;min-height:34px}
.auth-msg{font-size:11.5px;color:#C2410C;min-height:16px;margin:2px 0 6px}
.auth-primary{background:var(--brand);color:#fff;border-color:var(--brand)}
.auth-link{text-align:center;color:var(--brand-d);font-size:12px}
"""
    cloud_js = """
(function(){
  var API = __CLOUD_API__;
  var AUTH_KEY = 'ty_auth_v1';
  var auth = null;
  try { auth = JSON.parse(localStorage.getItem(AUTH_KEY) || 'null'); } catch(e) { auth = null; }
  var busy = false, queued = false, timer = null, lastSync = 0;
  function $(id){ return document.getElementById(id); }
  function saveAuth(){ try { if (auth) localStorage.setItem(AUTH_KEY, JSON.stringify(auth)); else localStorage.removeItem(AUTH_KEY); } catch(e) {} }
  function activeCount(){ var n=0; Object.keys(APPLY).forEach(function(k){ var r=APPLY[k]; if (r && ST[r.status] && !r.deleted) n++; }); return n; }
  function fmtTime(ms){ var d=new Date(ms); var p=function(n){return String(n).padStart(2,'0');}; return p(d.getHours())+':'+p(d.getMinutes()); }
  function setStatus(text, cls){ var el=$('cloudStatus'); if(!el) return; el.textContent=text; el.className='cloud-status'+(cls?' '+cls:''); }
  function renderCloud(){
    var btn=$('cloudBtn'); if(!btn) return;
    if(!auth || !auth.token){ setStatus('☁ 未登录 · 记录仅保存在本机',''); btn.textContent='登录同步'; btn.setAttribute('data-act','login'); return; }
    btn.textContent='退出'; btn.setAttribute('data-act','logout');
    if(busy) setStatus('☁ 同步中…','');
    else if(lastSync) setStatus('☁ '+auth.email+' · 已同步 '+fmtTime(lastSync),'ok');
    else setStatus('☁ '+auth.email+' · 点击立即同步','');
  }
  function normalizeLocal(){
    var changed=false, now=Date.now();
    Object.keys(APPLY).forEach(function(k){
      var r=APPLY[k];
      if(!r || typeof r!=='object'){ delete APPLY[k]; changed=true; return; }
      if(!r.u){
        var t=0;
        if(r.at){ var p=String(r.at).split('-'); if(p.length===2){ var d=new Date(new Date().getFullYear()+'-'+p[0]+'-'+p[1]); t=d.getTime(); } }
        r.u=(t>0 && t<=now)?t:now; changed=true;
      }
      if(r.deleted){ r.status=''; }
      if(!ST[r.status]){ r.status=''; r.deleted=1; changed=true; }
    });
    return changed;
  }
  function payload(){
    var out=[];
    Object.keys(APPLY).forEach(function(k){
      var r=APPLY[k]; if(!r || (!ST[r.status] && !r.deleted)) return;
      out.push({jobId:k,status:r.status||'',at:r.at||'',note:r.note||'',updated:Number(r.u)||0,deleted:r.deleted?1:0});
    });
    return out;
  }
  async function api(path, opts){
    opts=opts||{};
    var headers={'Content-Type':'application/json'};
    if(auth && auth.token) headers['Authorization']='Bearer '+auth.token;
    var res=await fetch(API+path,{method:opts.method||'POST',headers:headers,body:opts.body?JSON.stringify(opts.body):undefined});
    var data=null; try { data=await res.json(); } catch(e) {}
    if(!res.ok){ var err=new Error((data&&data.error)||('请求失败（'+res.status+'）')); err.status=res.status; throw err; }
    return data||{};
  }
  function mergeFromServer(records){
    var changed=false;
    (records||[]).forEach(function(r){
      var local=APPLY[r.jobId], u=Number(r.updated)||0;
      if(!local || u>(Number(local.u)||0)){
        APPLY[r.jobId]={status:r.status||'',at:r.at||'',note:r.note||'',u:u,deleted:r.deleted?1:0};
        changed=true;
      }
    });
    if(changed){ saveApply(); applyState(); render(); }
  }
  async function syncNow(manual){
    if(!API){ if(manual) toast('云端同步尚未配置'); return; }
    if(!auth || !auth.token){ if(manual) openAuth(); return; }
    if(busy){ queued=true; return; }
    busy=true; renderCloud();
    try{
      var data=await api('/api/sync',{body:{records:payload()}});
      mergeFromServer(data.records||[]);
      lastSync=Date.now();
      if(manual) toast('云端同步完成，共 '+activeCount()+' 条投递记录');
    }catch(err){
      if(err.status===401){ auth=null; saveAuth(); lastSync=0; setStatus('⚠ 登录已过期，请重新登录','err'); if(manual) openAuth(); }
      else setStatus('⚠ 同步失败：'+(err.message||'网络异常')+'，点此重试','err');
    }finally{
      busy=false; renderCloud();
      if(auth && lastSync) setStatus('☁ '+auth.email+' · 已同步 '+fmtTime(lastSync),'ok');
      if(queued){ queued=false; syncNow(false); }
    }
  }
  window.cloudOnChange=function(){
    if(!auth || !auth.token) return;
    clearTimeout(timer);
    timer=setTimeout(function(){ syncNow(false); }, 700);
  };
  window.cloudTap=function(){ if(!auth || !auth.token){ openAuth(); return; } if(busy) return; syncNow(true); };
  window.openAuth=function(){
    $('authMask').classList.add('show');
    $('authEmail').value=(auth && auth.email)||'';
    $('authMsg').textContent=''; $('authPwd').value='';
    setTimeout(function(){ try{ $('authEmail').focus(); }catch(e){} },60);
  };
  window.closeAuth=function(){ $('authMask').classList.remove('show'); };
  window.authMode='login';
  window.switchAuth=function(mode){
    window.authMode=mode;
    $('authTitle').textContent=mode==='register'?'首次使用：创建账号':'登录云端同步';
    $('authSubmit').textContent=mode==='register'?'创建账号并同步':'登录并同步';
    $('authSwitch').textContent=mode==='register'?'已有账号？直接登录':'首次使用？创建账号';
    $('authMsg').textContent='';
  };
  window.submitAuth=async function(ev){
    if(ev) ev.preventDefault();
    var email=($('authEmail').value||'').trim(), pwd=$('authPwd').value||'', mode=window.authMode;
    if(!email || !pwd){ $('authMsg').textContent='请输入邮箱和密码'; return; }
    if(pwd.length<8){ $('authMsg').textContent='密码至少 8 位'; return; }
    $('authSubmit').disabled=true; $('authMsg').textContent='处理中…';
    try{
      var data=await api(mode==='register'?'/api/register':'/api/login',{body:{email:email,password:pwd}});
      auth={token:data.token,email:data.email}; saveAuth(); closeAuth();
      toast(mode==='register'?'账号已创建，正在同步…':'登录成功，正在同步…');
      await syncNow(true);
    }catch(err){ $('authMsg').textContent=err.message||'操作失败，请重试'; }
    finally{ $('authSubmit').disabled=false; }
  };
  window.logoutCloud=async function(){
    var cur=auth;
    if(cur && cur.token){ try{ await api('/api/logout',{body:{}}); }catch(e){} }
    auth=null; lastSync=0; saveAuth(); renderCloud(); window.authMode='login'; toast('已退出登录，本机记录仍保留');
  };
  window.cloudBtnTap=function(){ if($('cloudBtn').getAttribute('data-act')==='logout') logoutCloud(); else openAuth(); };
  if(!API){ var row=$('cloudRow'); if(row) row.style.display='none'; return; }
  if(normalizeLocal()) saveApply();
  renderCloud();
  if(auth && auth.token) syncNow(false);
  document.addEventListener('visibilitychange',function(){ if(!document.hidden && auth && auth.token) syncNow(false); });
})();
""".replace("__CLOUD_API__", json.dumps(CLOUD_API))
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
.alertbar{{margin:12px 12px 0;border:1px solid #F5C2A0;background:#FFF7ED;border-left:4px solid #EA580C;border-radius:11px;padding:10px 12px;box-shadow:var(--shadow)}}
.alertbar.warn{{border-color:#F2D08A;background:#FFFBEB;border-left-color:#D97706}}
.alertbar b{{display:block;font-size:13px;color:#9A3412;line-height:1.45}}
.alertbar.warn b{{color:#92400E}}
.alertbar span{{display:block;font-size:11.5px;color:#7C4A22;margin-top:3px;line-height:1.5}}
.alertbar i{{display:block;font-style:normal;font-size:10.5px;color:#A58A6E;margin-top:4px}}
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
.pill.unpub{{background:#F1F4F5;color:#6B7E83;border:1px dashed #C7D0D3}}
.sal.unpub{{color:#7A8A90}}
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
.tabbar{{position:fixed;bottom:0;left:0;right:0;z-index:10;background:#fff;border-top:1px solid var(--line);display:grid;grid-template-columns:repeat(5,1fr);padding-bottom:env(safe-area-inset-bottom);box-shadow:0 -2px 12px rgba(20,70,75,.04)}}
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
.st-badge{{display:none;font-size:10px;font-weight:700;padding:2px 7px;border-radius:5px;margin-left:6px;vertical-align:2px}}
.st-badge.on{{display:inline-block}}
.st-applied{{background:#E6FAF9;color:#00857F}}
.st-talked{{background:#EDF3FF;color:#2E5BA8}}
.st-interview{{background:#FFF0E8;color:#D9480F}}
.st-closed{{background:#F1F4F5;color:#7A8A90}}
.card.done{{background:#FAFCFC}}
.card.done .ttl{{color:#6B7E83}}
.act-row{{display:flex;gap:8px;margin-top:9px}}
.act-btn{{flex:1;border:1px solid var(--brand);background:#fff;color:var(--brand-d);border-radius:9px;padding:9px 6px;font-size:12.5px;font-weight:700;min-height:40px;cursor:pointer}}
.act-btn:active{{background:var(--brand-l)}}
.act-btn.mark{{border-color:var(--line);color:var(--body);background:#FAFDFD}}
.act-btn.marked{{background:#E6FAF9;border-color:#B8EBE9;color:#00857F}}
.funnel{{background:#fff;border:1px solid var(--line);border-radius:14px;margin:10px 12px 0;padding:13px 14px;box-shadow:var(--shadow)}}
.fn-title{{display:flex;justify-content:space-between;align-items:baseline;font-size:13px;font-weight:800;color:var(--ink)}}
.fn-title span{{font-size:10.5px;color:var(--muted);font-weight:400}}
.fn-grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:10px;text-align:center}}
.fn-grid b{{display:block;font-size:19px;font-weight:800;color:var(--brand-d);font-variant-numeric:tabular-nums}}
.fn-grid i{{font-style:normal;font-size:10.5px;color:var(--muted)}}
.fn-btns{{display:flex;gap:8px;margin-top:11px}}
.fn-btns button{{flex:1;border:1px solid var(--line);background:#FAFDFD;color:var(--body);border-radius:8px;padding:8px;font-size:12px;font-weight:600;min-height:36px;cursor:pointer}}
.gap-list{{list-style:none;padding:0;margin:0}}
.gap-list li{{padding:9px 0;border-bottom:1px dashed var(--line)}}
.gap-list li:last-child{{border-bottom:0}}
.gap-list b{{display:block;font-size:13px;color:var(--ink)}}
.gap-list span{{display:block;font-size:11.5px;color:var(--muted);margin-top:2px}}
.kw{{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px;padding:7px 0;border-bottom:1px dashed var(--line);font-size:12px}}
.kw:last-child{{border-bottom:0}}
.kw b{{color:var(--ink);font-weight:700}}
.kw i{{font-style:normal;color:var(--muted);font-size:11px}}
.kw span{{width:100%;font-size:11px;color:var(--muted)}}
.kw.ok span{{color:#0F8A6E}}.kw.warn span{{color:#B45309}}.kw.miss span{{color:#C2410C}}
.sheet{{position:fixed;left:0;right:0;bottom:0;z-index:31;background:#fff;border-radius:16px 16px 0 0;padding:16px 16px calc(18px + env(safe-area-inset-bottom));transform:translateY(105%);transition:transform .26s cubic-bezier(.22,.8,.3,1);box-shadow:0 -8px 30px rgba(16,36,40,.2)}}
.sheet.show{{transform:translateY(0)}}
.sh-title{{font-size:14px;font-weight:800;color:var(--ink);margin-bottom:4px}}
.sh-sub{{font-size:11.5px;color:var(--muted);margin-bottom:12px}}
.sh-opt{{display:block;width:100%;text-align:left;border:1px solid var(--line);background:#fff;border-radius:10px;padding:12px 14px;font-size:13.5px;color:var(--body);margin-bottom:8px;cursor:pointer;font-weight:600}}
.sh-opt.cur{{border-color:var(--brand);background:var(--brand-l);color:#00857F}}
.sh-opt.danger{{color:#C2410C}}
.sh-note{{width:100%;border:1px solid var(--line);border-radius:10px;padding:9px 12px;font-size:13px;margin-bottom:10px;outline:none;font-family:inherit}}
.toast{{position:fixed;left:50%;bottom:86px;transform:translateX(-50%) translateY(20px);z-index:40;background:rgba(26,43,48,.94);color:#fff;padding:10px 18px;border-radius:22px;font-size:13px;font-weight:600;opacity:0;pointer-events:none;transition:all .25s;max-width:86%;text-align:center}}
.toast.show{{opacity:1;transform:translateX(-50%) translateY(0)}}
.guide-mask{{position:fixed;inset:0;background:rgba(16,36,40,.45);z-index:35;display:none;align-items:center;justify-content:center;padding:20px;backdrop-filter:blur(2px)}}
.guide-mask.show{{display:flex}}
.guide-box{{background:#fff;border-radius:16px;padding:16px;width:100%;max-width:340px;box-shadow:0 12px 40px rgba(16,36,40,.25);box-sizing:border-box}}
.guide-box .sh-opt{{text-decoration:none;box-sizing:border-box}}
{cloud_css}
</style></head><body>
<div class="appbar">
<div class="ab-row"><div class="brand"><div class="logo">职</div><div><div class="ab-title">太原职位看板</div><div class="ab-sub">ENGLISH TEACHING · TAIYUAN</div></div></div>
<div class="ab-actions"><button class="ab-btn" id="installBtn" style="display:none">⬇ 安装</button><button class="ab-btn" onclick="openDrawer()">📄 简历</button></div></div>
<div class="ab-meta"><span>🕒 更新 {esc(meta.get('generated_at',''))}</span><span>📍 {esc(meta.get('home','太原理工大学长风住宅小区'))}</span></div>
</div>
{alert_html}
<div class="kpis">
<div class="k"><div class="kv">{len(today_jobs)}</div><div class="kl">在招岗位</div></div>
<div class="k"><div class="kv">{high}</div><div class="kl">高匹配≥85</div></div>
<div class="k"><div class="kv">{near}</div><div class="kl">近区通勤</div></div>
<div class="k"><div class="kv">{boss}</div><div class="kl">BOSS岗位</div></div>
</div>
<div class="funnel" id="funnel">
<div class="fn-title">我的投递 <span id="fnTip">本机保存，登录后可跨设备同步</span></div>
{cloud_row_html}
<div class="fn-grid">
<div><b id="fnApplied">0</b><i>已投递</i></div>
<div><b id="fnTalked">0</b><i>已沟通</i></div>
<div><b id="fnInterview">0</b><i>面试中</i></div>
<div><b id="fnRate">–</b><i>回复率</i></div>
</div>
<div class="fn-btns"><button onclick="exportApply()">⬇ 导出备份</button><button onclick="document.getElementById('impFile').click()">⬆ 导入备份</button><input type="file" id="impFile" accept="application/json,.json" style="display:none" onchange="importApply(this)"></div>
</div>
<div class="sticky"><div class="chips">
<button class="c on" onclick="set('all',this)">全部 <b id="cntAll">{len(today_jobs)}</b></button>
<button class="c" onclick="set('high',this)">高匹配</button>
<button class="c" onclick="set('督导/学管',this)">督导/学管</button>
<button class="c" onclick="set('英语教师',this)">英语教师</button>
<button class="c" onclick="set('new',this)">今日新增 {new}</button>
<button class="c" onclick="set('near',this)">近区通勤</button>
<button class="c" onclick="set('BOSS直聘',this)">BOSS直聘</button>
<button class="c" onclick="set('智联招聘',this)">智联招聘</button>
<button class="c" onclick="set('todo',this)">未投递 <b id="cntTodo">0</b></button>
<button class="c" onclick="set('done',this)">已投递 <b id="cntDone">0</b></button>
</div><div class="search-wrap"><input id="q" type="search" placeholder="搜公司 / 岗位 / 区域 / AI建议…" oninput="render()"></div></div>
<div class="list" id="list">{''.join(cards)}</div>
<div class="empty" id="empty" style="display:none">没有符合条件的职位</div>
<div class="sec"><div class="box" style="margin-bottom:12px"><h2>本周提升建议（基于 {len(today_jobs)} 个在招岗位）</h2>
<ul class="gap-list">{gap_html}</ul>
<h2 style="margin-top:16px">简历关键词覆盖度</h2>
<div class="kw-wrap">{kw_html}</div>
<p class="note">✓ 已在简历中体现　△ 部分具备需补充说明　✗ 缺口，可评估学习或直接避开这类岗位</p>
</div>
<div class="box"><h2>其他平台一键补查（需登录）</h2>
<div class="portals">
<a class="pt" href="https://www.zhipin.com/web/geek/jobs?query=%E5%A4%AA%E5%8E%9F%20%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">BOSS直聘 ↗</a>
<a class="pt" href="https://m.zhaopin.com/jobs/?jl=576&kw=%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">智联招聘 ↗</a>
<a class="pt" href="https://we.51job.com/pc/search?jobArea=%E5%A4%AA%E5%8E%9F&keyword=%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">51job ↗</a>
<a class="pt" href="https://www.liepin.com/zhaopin/?city=%E5%A4%AA%E5%8E%9F&key=%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88" target="_blank" rel="noopener">猎聘 ↗</a>
</div>
<p class="note">来源：智联招聘公开移动端 + BOSS直聘公开推荐位及登录态浏览器搜索（登录态抓取的薪资、学历、经验取页面明文；BOSS 公开推荐位岗位平台不公开薪资/学历/经验，已标注「平台未公开」，请点原链接核实；遇登录失效/验证码会停止并提示重新扫码，不绕过）。通勤分以「{esc(meta.get('home','太原理工大学长风住宅小区'))}」为锚点：万柏林 +10、晋源/小店 +5、迎泽/杏花岭 +1、尖草坪 -3、远郊 -8。匹配分与 AI 建议仅供排序参考，投递前请核实岗位详情与机构资质。</p>
</div></div>
<footer>建议投递：督导/学管师版 → 英语教师版 → 人事专员版<br>职位以招聘平台实时页面为准</footer>
<div class="tabbar">
<button class="tab on" id="tabJobs" onclick="window.scrollTo({{top:0,behavior:'smooth'}})"><span class="ic">💼</span>职位</button>
<button class="tab" onclick="document.getElementById('funnel').scrollIntoView({{behavior:'smooth'}})"><span class="ic">📌</span>投递</button>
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
<div class="sheet" id="sheet" aria-hidden="true">
<div class="sh-title">标记投递状态</div>
<div class="sh-sub" id="shJob"></div>
<input class="sh-note" id="shNote" placeholder="备注（选填）：如已加微信、约了周三面试">
<button class="sh-opt" data-opt="applied" onclick="setSt('applied')">✅ 已投递</button>
<button class="sh-opt" data-opt="talked" onclick="setSt('talked')">💬 已沟通 / 已加微信</button>
<button class="sh-opt" data-opt="interview" onclick="setSt('interview')">🎯 面试中</button>
<button class="sh-opt" data-opt="closed" onclick="setSt('closed')">🚫 不合适 / 已结束</button>
<button class="sh-opt danger" onclick="clearSt()">↩️ 取消标记</button>
<button class="sh-opt" onclick="closeSheet()">关闭</button>
</div>
<div class="guide-mask" id="openGuide" onclick="closeOpenGuide()">
<div class="guide-box" onclick="event.stopPropagation()">
<div class="sh-title">在手机浏览器中打开可唤起 App</div>
<div class="sh-sub">微信内会拦截直接跳转。请点右上角「···」→「在浏览器打开」，再点“查看原职位”。</div>
<button class="sh-opt" onclick="copyOpenUrl()">📋 复制岗位链接</button>
<a class="sh-opt" id="guideWeb" href="#" target="_blank" rel="noopener" onclick="closeOpenGuide()">🌐 先打开原网页</a>
<button class="sh-opt" onclick="closeOpenGuide()">关闭</button>
</div>
</div>
<div class="toast" id="toast"></div>
{auth_html}
<script>
const GREET={greet_json};
const KEY='ty_apply_v1';
let APPLY={{}};
try{{APPLY=JSON.parse(localStorage.getItem(KEY)||'{{}}')||{{}};}}catch(e){{APPLY={{}};}}
function saveApply(){{try{{localStorage.setItem(KEY,JSON.stringify(APPLY));}}catch(e){{}}if(typeof cloudOnChange==='function')cloudOnChange();}}
const ST={{applied:{{t:'已投递',c:'st-applied'}},talked:{{t:'已沟通',c:'st-talked'}},interview:{{t:'面试中',c:'st-interview'}},closed:{{t:'不合适',c:'st-closed'}}}};
function hasApply(id){{const r=APPLY[id];return !!(r&&ST[r.status]);}}
let curId=null;
function toast(msg){{const t=document.getElementById('toast');t.textContent=msg;t.classList.add('show');clearTimeout(t._t);t._t=setTimeout(()=>t.classList.remove('show'),2200);}}
function applyState(){{
 let applied=0,talked=0,interview=0;
 document.querySelectorAll('.card').forEach(c=>{{
  const id=c.dataset.id,rec=hasApply(id)?APPLY[id]:null,badge=c.querySelector('.st-badge'),btn=c.querySelector('.act-btn.mark');
  if(rec){{
   badge.textContent=ST[rec.status].t+(rec.at?' '+rec.at:'');badge.className='st-badge on '+ST[rec.status].c;
   c.classList.add('done');btn.classList.add('marked');btn.textContent='✓ '+ST[rec.status].t;
   applied++;if(rec.status==='talked'||rec.status==='interview')talked++;if(rec.status==='interview')interview++;
  }}else{{
   badge.className='st-badge';badge.textContent='';c.classList.remove('done');btn.classList.remove('marked');btn.textContent='📌 标记投递';
  }}
 }});
 const total=document.querySelectorAll('.card').length;
 document.getElementById('fnApplied').textContent=applied;
 document.getElementById('fnTalked').textContent=talked;
 document.getElementById('fnInterview').textContent=interview;
 document.getElementById('fnRate').textContent=applied?Math.round(talked/applied*100)+'%':'–';
 document.getElementById('cntAll').textContent=total-applied;
 document.getElementById('cntDone').textContent=applied;
 document.getElementById('cntTodo').textContent=total-applied;
}}
function openSheet(id){{
 curId=id;const c=document.querySelector('.card[data-id="'+id+'"]');
 document.getElementById('shJob').textContent=c?c.querySelector('.ttl').textContent.replace(/NEW$/,''):'';
 const rec=APPLY[id]||{{}};
 document.getElementById('shNote').value=rec.note||'';
 document.querySelectorAll('.sh-opt[data-opt]').forEach(b=>b.classList.toggle('cur',b.dataset.opt===rec.status));
 document.getElementById('sheet').classList.add('show');document.getElementById('overlay').classList.add('show');document.body.style.overflow='hidden';
}}
function closeSheet(){{document.getElementById('sheet').classList.remove('show');if(!document.getElementById('drawer').classList.contains('show'))document.getElementById('overlay').classList.remove('show');document.body.style.overflow='';curId=null;}}
function setSt(st){{
 if(!curId)return;
 const note=document.getElementById('shNote').value.trim();
 const d=new Date();const pad=n=>String(n).padStart(2,'0');
 APPLY[curId]={{status:st,at:(d.getMonth()+1)+'-'+pad(d.getDate()),note:note,u:Date.now(),deleted:0}};
 saveApply();applyState();render();closeSheet();toast('已标记为「'+ST[st].t+'」，刷新不会丢');
}}
function clearSt(){{if(!curId)return;APPLY[curId]={{status:'',at:'',note:'',u:Date.now(),deleted:1}};saveApply();applyState();render();closeSheet();toast('已取消标记');}}
function copyGreet(id){{
 const text=GREET[id]||'';
 if(!text){{toast('该岗位暂无打招呼语');return;}}
 const done=()=>{{toast('已复制，去 BOSS / 智联粘贴发送');}};
 if(navigator.clipboard&&window.isSecureContext){{navigator.clipboard.writeText(text).then(done,()=>fallbackCopy(text,done));}}
 else fallbackCopy(text,done);
}}
function fallbackCopy(text,cb){{
 const ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.opacity='0';
 document.body.appendChild(ta);ta.select();try{{document.execCommand('copy');cb();}}catch(e){{toast('复制失败，请长按手动复制');}}
 document.body.removeChild(ta);
}}
const IS_ANDROID=/Android/i.test(navigator.userAgent);
const IS_IOS=/iPad|iPhone|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
const IS_MOBILE=IS_ANDROID||IS_IOS||/Mobile/i.test(navigator.userAgent);
const IN_WECHAT=/MicroMessenger/i.test(navigator.userAgent);
let openGuideUrl='';
function closeOpenGuide(){{document.getElementById('openGuide').classList.remove('show');}}
function copyOpenUrl(){{
 if(!openGuideUrl)return;
 const done=()=>toast('已复制岗位链接，请到手机浏览器粘贴打开');
 if(navigator.clipboard&&window.isSecureContext){{navigator.clipboard.writeText(openGuideUrl).then(done,()=>fallbackCopy(openGuideUrl,done));}}
 else fallbackCopy(openGuideUrl,done);
}}
function buildAppLink(src,href){{
 let u;try{{u=new URL(href,location.href);}}catch(e){{return '';}}
 if(u.protocol!=='https:')return '';
 const host=u.hostname.toLowerCase();
 if(src==='BOSS直聘'){{
  if((host!=='zhipin.com'&&!host.endsWith('.zhipin.com'))||!u.pathname.startsWith('/job_detail/'))return '';
  const page=u.href;
  if(IS_ANDROID)return 'intent://bosszhipin.app/openwith?type=newwebview&fullScreen=1&url='+encodeURIComponent(page)+'#Intent;scheme=bosszp;package=com.hpbr.bosszhipin;S.browser_fallback_url='+encodeURIComponent(page)+';end';
  return 'bosszp://bosszhipin.app/openwith?type=newwebview&fullScreen=1&url='+encodeURIComponent(page);
 }}
 if(src==='智联招聘'){{
  if(host!=='zhaopin.com'&&!host.endsWith('.zhaopin.com'))return '';
  const parts=u.pathname.split('/');
  const file=(parts[1]==='jobdetail'||parts[1]==='jobs')?parts[2]:'';
  if(!file.endsWith('.htm'))return '';
  const number=file.slice(0,-4);
  if(!number||!/^[A-Za-z0-9]+$/.test(number))return '';
  const applink='/position/native/positiondetail?number='+number;
  if(IS_ANDROID)return 'intent://app-cfg.zhaopin.com?applink='+encodeURIComponent(applink)+'#Intent;scheme=zpm;package=com.zhaopin.social;S.browser_fallback_url='+encodeURIComponent(u.href)+';end';
  return 'zpm://app-cfg.zhaopin.com?applink='+encodeURIComponent(applink);
 }}
 return '';
}}
function openJobApp(e){{
 const t=e.target;
 if(!t||!t.closest)return;
 const a=t.closest('a.go');
 if(!a||!IS_MOBILE)return;
 e.preventDefault();
 const href=a.href;
 if(IN_WECHAT){{
  openGuideUrl=href;
  document.getElementById('guideWeb').href=href;
  document.getElementById('openGuide').classList.add('show');
  return;
 }}
 const deep=buildAppLink(a.dataset.src||'',href);
 if(!deep){{window.location.href=href;return;}}
 let done=false,timer=0;
 function cleanup(){{done=true;clearTimeout(timer);document.removeEventListener('visibilitychange',onHide);window.removeEventListener('pagehide',onHide);}}
 function onHide(){{if(document.hidden||document.visibilityState==='hidden')cleanup();}}
 document.addEventListener('visibilitychange',onHide);
 window.addEventListener('pagehide',onHide);
 timer=setTimeout(function(){{
  if(done||document.hidden)return;
  cleanup();
  window.location.href=href;
 }},1800);
 try{{window.location.href=deep;}}catch(err){{cleanup();window.location.href=href;}}
}}
document.addEventListener('click',openJobApp);
function exportApply(){{
 const clean={{}};Object.keys(APPLY).forEach(k=>{{const r=APPLY[k];if(r&&ST[r.status]&&!r.deleted)clean[k]=r;}});
 const data=JSON.stringify({{version:1,exported_at:new Date().toISOString(),records:clean}},null,2);
 const blob=new Blob([data],{{type:'application/json'}});
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);
 const d=new Date();a.download='投递记录-'+d.getFullYear()+String(d.getMonth()+1).padStart(2,'0')+String(d.getDate()).padStart(2,'0')+'.json';
 document.body.appendChild(a);a.click();document.body.removeChild(a);toast('已导出备份文件');
}}
function importApply(input){{
 const f=input.files&&input.files[0];if(!f)return;
 const r=new FileReader();
 r.onload=()=>{{
  try{{
   const obj=JSON.parse(r.result);const recs=obj.records||obj;
   let n=0;
   Object.keys(recs).forEach(k=>{{if(recs[k]&&ST[recs[k].status]){{APPLY[k]=Object.assign({{}},recs[k],{{u:recs[k].u||Date.now(),deleted:0}});n++;}}}});
   saveApply();applyState();render();toast('已导入 '+n+' 条投递记录');
  }}catch(e){{toast('备份文件格式不对');}}
  input.value='';
 }};
 r.readAsText(f);
}}
let mode='all';
function set(m,b){{mode=m;document.querySelectorAll('.chips .c').forEach(x=>x.classList.remove('on'));b.classList.add('on');render();}}
function render(){{
 const q=(document.getElementById('q').value||'').trim().toLowerCase();
 let n=0;
 document.querySelectorAll('.card').forEach(c=>{{
  let ok=true;
  const marked=hasApply(c.dataset.id);
  if(mode==='all')ok=!marked;
  else if(mode==='high')ok=c.dataset.high==='1';
  else if(mode==='new')ok=c.dataset.new==='1';
  else if(mode==='near')ok=c.dataset.near==='1';
  else if(mode==='todo')ok=!marked;
  else if(mode==='done')ok=marked;
  else if(mode==='BOSS直聘'||mode==='智联招聘')ok=c.dataset.source===mode;
  else if(mode!=='all')ok=c.dataset.role===mode;
  if(ok&&q)ok=(c.dataset.s||'').includes(q);
  c.style.display=ok?'':'none';if(ok)n++;
 }});
 document.getElementById('empty').style.display=n?'none':'block';
}}
applyState();render();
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
<script>
{cloud_js}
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
