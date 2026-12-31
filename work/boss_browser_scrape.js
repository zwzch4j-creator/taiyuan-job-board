#!/usr/bin/env node
/**
 * Scrape Taiyuan BOSS jobs from the dedicated, already-logged-in Chrome profile.
 * Requires: Chrome started with --remote-debugging-port=9222 and the profile logged in.
 * Output: work/boss_browser_jobs.json + work/boss_browser_status.json
 *
 * Low-frequency, personal job-search use. Stops if BOSS asks for login/verification.
 */
import fs from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(import.meta.dirname, '..');
const OUT = path.join(ROOT, 'work', 'boss_browser_jobs.json');
const STATUS = path.join(ROOT, 'work', 'boss_browser_status.json');
const PORT = process.env.CDP_PORT || '9222';
const CITY = '101100100'; // Taiyuan
const ALL_KEYWORDS = (process.env.BOSS_KEYWORDS || '英语老师,英语教师,初中英语,英语督导,学习管理师,学管师,教务管理,英语助教,少儿英语')
  .split(',').map(s => s.trim()).filter(Boolean);
// 为避免同一天反复搜索触发 BOSS 风控，默认每天只跑 5 个关键词，两组轮换。
const ROTATE_SETS = [
  ['英语老师', '英语教师', '初中英语', '学习管理师', '学管师'],
  ['英语督导', '教务管理', '英语助教', '少儿英语', '英语老师'],
];
const dayOfYear = Math.floor((Date.parse(new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date()).slice(0,10)) - Date.UTC(new Date().getUTCFullYear(), 0, 1)) / 86400000);
const KEYWORDS = process.env.BOSS_KEYWORDS
  ? ALL_KEYWORDS
  : (process.env.BOSS_ROTATE === '0' ? ALL_KEYWORDS : ROTATE_SETS[Math.abs(dayOfYear) % ROTATE_SETS.length]);
if (process.env.BOSS_DRY_RUN) {
  console.log(JSON.stringify({ dayOfYear, keywords: KEYWORDS }, null, 2));
  process.exit(0);
}
const PAGES = Math.max(1, Number(process.env.BOSS_PAGES || 1));
const DELAY_MS = Number(process.env.BOSS_DELAY_MS || 2500);

function stamp() {
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  }).format(new Date()).replace('T', ' ');
}

function writeStatus(obj) {
  fs.writeFileSync(STATUS, JSON.stringify(obj, null, 2) + '\n', 'utf8');
}

async function main() {
  const tabs = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json();
  const tab = tabs.find(t => t.type === 'page');
  if (!tab) throw new Error('没有找到可控制的 Chrome 页面');
  const ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve);
    ws.addEventListener('error', reject);
  });
  let seq = 0;
  const pending = new Map();
  ws.addEventListener('message', event => {
    const msg = JSON.parse(event.data);
    if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
  });
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, msg => msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result));
    ws.send(JSON.stringify({ id, method, params }));
  });
  async function evaluate(expression) {
    const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.text || 'JS error');
    return r.result?.value;
  }
  async function waitFor(expression, timeoutMs = 18000) {
    const started = Date.now();
    while (Date.now() - started < timeoutMs) {
      try { if (await evaluate(expression)) return true; } catch {}
      await new Promise(r => setTimeout(r, 700));
    }
    return false;
  }
  await send('Page.enable');
  await send('Runtime.enable');

  const all = new Map();
  const errors = [];
  let fatal = false;
  for (const keyword of KEYWORDS) {
    if (fatal) break;
    for (let page = 1; page <= PAGES; page++) {
      const url = `https://www.zhipin.com/web/geek/jobs?city=${CITY}&query=${encodeURIComponent(keyword)}${page > 1 ? `&page=${page}` : ''}`;
      process.stdout.write(`搜索「${keyword}」第 ${page} 页 ... `);
      try {
        await send('Page.navigate', { url });
        const queryNeedle = encodeURIComponent(keyword);
        const pageNeedle = page > 1 ? `&page=${page}` : '';
        await waitFor(`location.href.includes('city=${CITY}') && location.href.includes('query=${queryNeedle}')${pageNeedle ? ` && location.href.includes('${pageNeedle}')` : ''} && document.readyState === 'complete'`, 18000);
        await waitFor('document.querySelectorAll(".job-card-wrap").length > 0', 18000);
        await new Promise(r => setTimeout(r, 1200));
        const state = await evaluate(`JSON.stringify({url:location.href,title:document.title,hasLogin:!!document.querySelector(".login-register-content"),loggedOut:!!(document.querySelector(".login-register-content")||document.querySelector(".guide-login-tip")&&document.querySelector(".guide-login-tip").getClientRects().length||(document.body.innerText||"").slice(0,800).includes("登录/注册")),text:document.body.innerText.slice(0,500),cards:document.querySelectorAll(".job-card-wrap").length})`);
        const st = JSON.parse(state || '{}');
        if (/\/web\/user\//.test(st.url || '') || st.hasLogin || st.loggedOut) {
          throw new Error('BOSS 登录态已失效，请重新扫码登录');
        }
        if (/验证码|安全验证|环境异常|_security_check/.test((st.title || '') + (st.text || '') + (st.url || ''))) {
          throw new Error('BOSS 要求验证或触发了安全跳转，脚本已停止');
        }
        if (!(st.url || '').includes(`city=${CITY}`) || !(st.url || '').includes(`query=${queryNeedle}`)) {
          throw new Error('搜索地点/关键词未生效（可能被重定向）');
        }
        const raw = await evaluate(`JSON.stringify((() => {
          // 优先读取搜索页自身的 Vue 数据：薪资(salaryDesc)、学历/经验为明文，不受列表字体影响
          let vm = document.querySelector('.job-card-wrap')?.__vue__;
          while (vm && !Array.isArray(vm.$data?.jobList)) vm = vm.$parent;
          const list = Array.isArray(vm?.$data?.jobList) ? vm.$data.jobList : [];
          if (list.length) {
            return list.map(j => ({
              title: String(j.jobName || '').trim(),
              url: j.encryptJobId ? 'https://www.zhipin.com/job_detail/' + j.encryptJobId + '.html' : '',
              tags: Array.isArray(j.jobLabels) ? j.jobLabels.map(String).filter(Boolean) : [],
              company: String(j.brandName || '').trim(),
              district: [j.cityName || '太原', j.areaDistrict, j.businessDistrict].filter(Boolean).join('·'),
              salary: String(j.salaryDesc || '').trim(),
              experience: String(j.jobExperience || '').trim(),
              education: String(j.jobDegree || '').trim(),
              industry: String(j.brandIndustry || '').trim(),
              companySize: String(j.brandScaleName || '').trim()
            }));
          }
          // 兜底：Vue 数据不可用时从 DOM 读取
          return [...document.querySelectorAll('.job-card-wrap')].map(card => {
            const a = card.querySelector('a.job-name') || card.querySelector('a[href*="/job_detail"]');
            const tags = [...card.querySelectorAll('.tag-list li')].map(x => x.textContent.trim()).filter(Boolean);
            const company = (card.querySelector('.boss-name')?.textContent || '').trim();
            const district = (card.querySelector('.company-location')?.textContent || '').trim();
            const salary = (card.querySelector('.job-salary')?.textContent || '').trim();
            const experience = tags.find(t => /经验|应届|在校|年/.test(t)) || '';
            const education = tags.find(t => /本科|大专|硕士|博士|中专|高中|学历不限/.test(t)) || '';
            return {title: a?.textContent?.trim() || '', url: a?.href || '', tags, company, district,
                    salary, experience, education};
          });
        })().filter(x => x.title && x.url))`);
        const jobs = JSON.parse(raw || '[]');
        for (const j of jobs) {
          // 只接受含数字或“面议”的明文薪资；星号/字体混淆乱码一律回退为“面议（详见BOSS）”
          const sal = String(j.salary || '').trim();
          const garbled = [...sal].some(ch => { const c = ch.codePointAt(0); return c >= 0xE000 && c <= 0xF8FF; });
          const salary = sal && !garbled && !sal.includes('*') && /[0-9]|面议/.test(sal) ? sal : '面议（详见BOSS）';
          if (!all.has(j.url)) all.set(j.url, { ...j, salary, keyword });
        }
        console.log(`${jobs.length} 个职位（累计 ${all.size}）`);
      } catch (err) {
        errors.push(`${keyword} p${page}: ${err.message}`);
        console.log(`失败：${err.message}`);
        if (/登录|验证|安全跳转|重定向|Inspected target|Target closed|Session closed/.test(err.message)) {
          fatal = true;
          if (/登录|验证|安全跳转/.test(err.message)) {
            writeStatus({ ok: false, time: stamp(), error: err.message, jobs: all.size, keywords: KEYWORDS });
            ws.close();
            process.exit(2);
          }
        }
      }
      await new Promise(r => setTimeout(r, DELAY_MS));
    }
  }
  const jobs = [...all.values()];
  const payload = {
    scraped_at: stamp(),
    source: 'BOSS直聘（浏览器登录态）',
    city: '太原',
    cityCode: CITY,
    keywords: KEYWORDS,
    pages: PAGES,
    jobs,
  };
  fs.writeFileSync(OUT, JSON.stringify(payload, null, 2) + '\n', 'utf8');
  writeStatus({ ok: errors.length === 0, time: stamp(), error: errors.join('; ') || null, jobs: jobs.length, keywords: KEYWORDS });
  console.log(`完成：${jobs.length} 个去重职位，写入 ${OUT}`);
  ws.close();
  if (!jobs.length) process.exit(1);
}

main().catch(err => {
  writeStatus({ ok: false, time: stamp(), error: err.message });
  console.error(err);
  process.exit(1);
});
