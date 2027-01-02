#!/usr/bin/env python3
"""Build a BOSS直聘-style mobile job board with a resume drawer and PWA support."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import os
import re
from collections import Counter
from datetime import date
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

# 打招呼 / 跟进话术数据层：逐字搬自设计稿 greeting-scripts-design.html（只读数据 + 推荐规则）
greet_js = r"""
var TPL = {
  steady: {
    teacher: '您好，我是张小林，商务英语本科，持初中教师资格证、英语专四和普通话二甲。做过初中英语1对1老师，也在培训学校做过一年多英语督导。看到{公司}在招「{岗位名}」，想应聘试试，方便的话我把简历发您看看？',
    sup: '您好，我是张小林，商务英语本科，持初中教师资格证、英语专四和普通话二甲。在世纪启航做过一年多英语督导，管试听授课、课堂督查、学员打卡和家长回访；此前做过一年多人事。看到{公司}在招「{岗位名}」，想应聘试试，简历发您看看？'
  },
  warm: {
    teacher: '您好，我是张小林，商务英语本科，有初中教资。做过初中英语1对1老师，也在培训学校做过一年多的英语督导。看到「{岗位名}」觉得挺对口，方便聊聊吗？',
    sup: '您好，我是张小林，有初中教资。做过一年多的英语督导，打卡督促、家长回访、学情台账都是日常；也做过一年多人事，沟通和档案这块比较细。看到「{岗位名}」觉得挺合适，方便聊聊吗？'
  },
  score: {
    teacher: '您好，我是张小林。之前在上海做初中英语1对1老师，带的多是基础薄弱的学生，从单词、句型一点点补起，帮他们把成绩从二三十分带到及格线。看到{公司}在招「{岗位名}」，1对1教学和学情诊断我有实际案例，可以说给您听。',
    sup: '您好，我是张小林。之前做过初中英语1对1老师，专门带基础薄弱的学生，从二三十分一点点补到及格线，所以对学员的薄弱点和学习习惯比较敏感。看到{公司}在招「{岗位名}」，督学、回访时也更能抓到点上，想跟您聊聊。'
  },
  study: {
    both: '您好，我是张小林。在世纪启航做过一年多英语督导：试听授课、课堂督查、单词助教培训、学员打卡监督、家长回访和学情台账；也做过一年多人事，招聘、档案、考勤都经手过。看到{公司}在招「{岗位名}」，这些我上手就能做，方便聊聊吗？'
  },
  short: {
    teacher: '您好，张小林，初中英语1对1老师，持初中教资，想应聘该岗位。',
    sup: '您好，张小林，做过英语督导和人事，想应聘「{岗位名}」。',
    wechat: '您好，我是张小林，应聘「{岗位名}」，简历发您看看？'
  }
};

var VERSIONS = [
  { k: 'steady', no: 'A', name: '稳妥专业版', color: '#0E9B98',
    one: '证书 + 对口经历，把“我是谁、做过什么、为什么投”一次说清',
    fit: '英语教师岗（尤其写明教资 / 专四的）、学校与正规机构；拿不准 HR 偏好时的默认款',
    len: '102–112 字', def: '英语教师岗，标题 / 标签没有明显的“提分 / 少儿”指向',
    tip: '证书只挑和岗位最相关的三个；不写“精通”“多年经验”，事实自己会说话。教师岗、学管岗各一套模板，学管岗把篇幅让给督导与人事经历。',
    tpls: [['teacher', '教师方向（英语教师岗）'], ['sup', '学管方向（督导 / 学管 / 班主任岗）']] },
  { k: 'warm', no: 'B', name: '亲和简短版', color: '#E07A2E',
    one: '3 句话、口语化，像真人打招呼，而不是投简历',
    fit: '少儿英语、督导 / 学管岗；也适合加微信后的第一句',
    len: '75–86 字', def: '少儿 / 小学 / 幼儿 / 启蒙方向；学管岗未命中“学情督学”关键词时',
    tip: '每句都短，不用“贵司”“本人”；emoji 最多 1 个，可以不用。目标是在手机一屏内读完，不折叠。',
    tpls: [['teacher', '教师方向（英语教师岗）'], ['sup', '学管方向（督导 / 学管 / 班主任岗）']] },
  { k: 'score', no: 'C', name: '提分成果版', color: '#2E6BC4',
    one: '用真实的 1 对 1 提分案例开头，先给证据再提问',
    fit: '初中英语教师、1 对 1 / 精品班、看重提分与学情的教培机构',
    len: '103–119 字', def: '标题 / 标签命中 初中、中考、提分、1对1、学情 任一词',
    tip: '只说“帮多名基础薄弱的学生从二三十分带到及格线”，不写人数、不写提分率、不说“保证提分”；学管岗换“对学员薄弱点敏感”的角度衔接。',
    tpls: [['teacher', '教师方向（英语教师岗）'], ['sup', '学管方向（督导 / 学管 / 班主任岗）']], polish: true },
  { k: 'study', no: 'D', name: '学情督学版', color: '#6A4BC7',
    one: '把督学、回访、台账、助教带训和人事经历一次摆出来',
    fit: '班主任、学管师、督导、教务、助教',
    len: '111–120 字', def: '督导 / 学管岗，且标题含 班主任、学管、督导、教务、助教、教学管理、学习管理',
    tip: '职责名词照实写：试听授课、课堂督查、单词助教培训、学员打卡监督、家长回访、学情台账——HR 对着 JD 一眼能对上；人事经历放最后一句，用来补“沟通细、档案齐”。',
    tpls: [['both', '通用（教师岗 / 学管岗都可）']] },
  { k: 'short', no: 'S', name: '短版（≤30 字）', color: '#5A747B',
    one: '一句话报名字、方向和来意，不占屏幕',
    fit: '已在微信聊过、换平台补发、只想快速冒个泡',
    len: '27–30 字', def: '不自动推荐，手动切换',
    tip: '岗位名超过 6 个字时可只写主干（如「教务班主任」）；不要为了压字数删掉“我是谁”。',
    tpls: [['teacher', '教师岗'], ['sup', '学管岗'], ['wechat', '加微信 / 换平台第一句']] }
];

var NODES = [
  { k: 'f1', no: '①', chip: '2–3 天无回复', name: '投递后 2–3 天无回复',
    when: '已投递满 2–3 个工作日、还没有任何回复。工作日上午 10:00–11:30 或下午 15:00–17:00 发；同一岗位只发这一次，之后等对方或把精力放到别的岗位。',
    forbid: '不写“在吗”“怎么不回”；不连发两条；刚投递当天不催；不把打招呼语原样再粘一遍。',
    simple: '您好，我是前几天投递「{岗位名}」的张小林。想确认下简历您是否方便看到？如果岗位还在招，我可以补充一段初中英语1对1的教学案例，或按您方便的时间到校区面谈。',
    active: '您好，打扰了。前几天我投了{公司}的「{岗位名}」，暂时还没收到回复，想跟进一下。我住长风住宅小区，到{区域}通勤方便；初中英语1对1和英语督导都做过，随时可以到校区面谈或试讲。您看这周哪天方便？' },
  { k: 'f2', no: '②', chip: '已读不回', name: '已读不回 · 换一条新信息',
    when: 'BOSS / 智联显示“已读”但 24–48 小时没有回复。只补发 1 次，而且必须带一条新信息（案例、到岗时间、可试讲），不是把打招呼语再发一遍。',
    forbid: '不质问“为什么已读不回”；不换小号、换平台重复发；对方回了“不合适”就到此为止。',
    simple: '您好，看到您已读了，估计最近比较忙。补充一句：我带过基础薄弱学生从二三十分到及格线，也有初中教资和专四。如果「{岗位名}」还在招，我随时可以过来面谈；不合适也没关系，麻烦您告知一声，谢谢。',
    active: '您好，不占用您太多时间。针对「{岗位名}」，我再补充一段经历：在世纪启航做过一年多英语督导，试听授课、课堂督查、家长回访、学情台账都独立负责过。需要的话我可以具体说说怎么做台账、做回访；如果已经招到人，也麻烦说一声，我好调整投递安排。' },
  { k: 'f3', no: '③', chip: '再看看 / 等通知', name: 'HR 说“再看看 / 等通知”后的回应',
    when: 'HR 回了“再看看”“等通知”“再考虑一下”。当天或次日回复 1 次即可：先接住（理解），再补一句价值，最后给一个下次联系的时间点。',
    forbid: '不追问“大概几天出结果”“是不是没戏了”；不当天连发；没到约定时间不提前再问；不表现出失望或情绪。',
    simple: '好的，谢谢您告诉我。那我先不打扰，后面需要补充材料随时联系我。我这边可随时到岗，期待有机会加入{公司}。',
    active: '好的，理解，您先综合比较。我这边可随时到岗，也可以先到校区试讲一次，您听完再决定。如果下周有进一步安排，我下周二再跟您确认一次进度，可以吗？' },
  { k: 'f4', no: '④', chip: '约面试确认', name: '约面试后的确认回复',
    when: '收到面试 / 试讲邀约后 30 分钟–2 小时内回复，把时间、地点、联系人、带什么材料一次确认清；面试前一天下午再发一条「临行提醒」。',
    forbid: '不只回“好的”两个字就结束（容易漏材料、走错校区）；不临时改期；改时间要重新确认一遍。',
    simple: '好的，谢谢您！我再确认一下：{时间}到{地点}，联系{联系人}，对吗？我会带上纸质简历、教资和专四证书复印件，提前 10 分钟到。',
    active: '收到，谢谢您给我这次机会。想再确认三点：1）面试是面谈还是需要试讲？如需试讲，能否提前告知学段和教材版本；2）需要带哪些材料（简历、教资、专四证书原件）；3）到校区后联系哪位老师。我会提前 10 分钟到，时间有变动请随时告诉我。',
    extraLabel: '附 · 面试前一天下午的临行提醒（短句）',
    extra: '您好，提醒您一下：我明天{时间}到{地点}参加「{岗位名}」的面试，材料已备好，明天见。' },
  { k: 'f5', no: '⑤', chip: '面试后感谢', name: '面试后感谢 + 补充',
    when: '面试当天 2–6 小时内发，最晚不超过 21:00；只发 1 次，不催结果。HR 说了“几天内给答复”，就等到期限过后再问。',
    forbid: '不发长篇感谢信；不重复简历内容；不在深夜发；不问“我表现怎么样”。',
    simple: '您好，我是今天面试「{岗位名}」的张小林，谢谢您的时间。今天聊到{面试话题}，我回来又整理了一下思路，后续需要补充随时联系我。期待有机会加入{公司}。',
    active: '您好，我是今天面试的张小林，谢谢您今天的介绍。您提到{岗位关注点}，我在世纪启航做家长回访和学情台账时，习惯把学员情况整理成反馈发给家长，入职后这块能很快接上。我住长风住宅小区，到校区通勤方便，排班和晚辅都能配合。期待您的消息。' },
  { k: 'f6', no: '⑥', chip: '待投 / 收藏激活', name: '待投 / 收藏岗位的二次激活',
    when: '收藏 / 待投 3–7 天后、岗位还在招时发；也适用于之前没投、现在材料（简历、试讲）准备好了的岗位。',
    forbid: '不一次群发多个收藏岗位；同一岗位超过 2 次没回复就放下；不写“之前忘了投”。',
    simple: '您好，之前看到{公司}的「{岗位名}」一直有关注，想确认下现在还在招吗？',
    active: '您好，前几天看到「{岗位名}」，当时在准备材料就先收藏了。现在简历和材料都准备好了，我住长风住宅小区，到{区域}通勤方便，随时可以到岗。如果岗位还在招，想投递试试；已经招满的话也麻烦您说一声，谢谢。' },
  { k: 'f7', no: '⑦', chip: '发简历 / 荐版本', name: '发简历 · 简历版本推荐',
    when: 'HR 说“发份简历”或“加微信发简历”时，随简历附一句，告诉对方这份该看哪里；HR 问“有没有教学经验 / 做过学管吗”时也能用。',
    forbid: '不一次甩 4 个版本让对方挑；不只丢一个 PDF 不说话；PDF 命名统一「张小林-岗位方向-简历」。',
    simple: '好的，我先发您「{版本名}」这份，重点在{关键词1}和{关键词2}。如果您也想了解{另一方向}，我再把「{另一版本名}」发您。',
    active: '好的，发您之前说明一下：我准备了两个版本——「英语教师版」突出初中英语1对1提分和试听授课，「英语督导学管师版」突出打卡督促、家长回访和学情台账。应聘「{岗位名}」我先发您{版本名}，后续想看另一块我随时补发。' }
];

var VKEYS = ['steady', 'warm', 'score', 'study', 'short'];
function verName(k) { for (var i = 0; i < VERSIONS.length; i++) { if (VERSIONS[i].k === k) return VERSIONS[i].name; } return k; }
function nodeOf(k) { for (var i = 0; i < NODES.length; i++) { if (NODES[i].k === k) return NODES[i]; } return NODES[0]; }

function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
function cnt(s) { return String(s || '').replace(/\s/g, '').length; }
function plainOf(s) { return String(s || '').replace(/[\u0001\u0002]/g, ''); }

function fill(text, map) {
  return String(text || '').replace(/\{([^{}]+)\}/g, function (m, k) {
    return (map && Object.prototype.hasOwnProperty.call(map, k)) ? ('\u0001' + map[k] + '\u0002') : m;
  });
}
function marked(text) {
  var s = esc(text);
  s = s.replace(/\u0001([\s\S]*?)\u0002/g, '<mark class="fx">$1</mark>');
  s = s.replace(/\{([^{}]+)\}/g, '<span class="var">{$1}</span>');
  return s;
}
function storeGet(k, d) { try { var v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } }
function storeSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { } }

function pickRec(job) {
  var t = job.title + ' ' + (job.tags || []).join(' ');
  if (job.role === '督导/学管') {
    if (/班主任|学管|督导|教务|助教|教学管理|学习管理/.test(t)) return { v: 'study', why: '学管 / 督导类岗位，职责和督学、回访、台账经历直接对应' };
    return { v: 'warm', why: '学管类岗位以沟通为主，简短开场更好读' };
  }
  if (/初中|中考|提分|1对1|一对一|学情/.test(t)) return { v: 'score', why: '初中授课岗，岗位里看重学情诊断 / 提分' };
  if (/少儿|小学|幼儿|启蒙|学前/.test(t)) return { v: 'warm', why: '少儿方向更看重亲和力和耐心，短一点更像真人' };
  return { v: 'steady', why: '常规英语教师岗，证书 + 对口经历最稳妥' };
}
function templateOf(ver, dir) {
  if (dir === 'both') return TPL[ver].both;
  return TPL[ver][dir] || TPL[ver].teacher || TPL[ver].both;
}

function greetFor(job, ver) {
  var dir;
  if (ver === 'short') dir = (job.role === '督导/学管') ? 'sup' : 'teacher';
  else if (ver === 'study') dir = 'both';
  else dir = (job.role === '督导/学管') ? 'sup' : 'teacher';
  var tpl = templateOf(ver, dir);
  var filled = fill(tpl, { '岗位名': job.title, '公司': job.co });
  return { marked: marked(filled), plain: plainOf(filled), dir: dir, tpl: tpl };
}
function countBadge(n, mode) {
  if (mode === 'short') return n <= 30 ? { cls: 'short', txt: n + ' 字 · 短版' } : { cls: 'warn', txt: n + ' 字 · 超 30 字' };
  if (n > 120) return { cls: 'warn', txt: n + ' 字 · 偏长' };
  if (n < 60) return { cls: 'warn', txt: n + ' 字 · 偏短' };
  return { cls: 'ok', txt: n + ' 字 · 适中' };
}
"""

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


def parse_advice(text: str) -> dict:
    """把 AI 建议拆成 结论 / 匹配 / 风险 / 投递版本 四段。"""
    parts = {"结论": "", "匹配": "", "风险": "", "投": ""}
    for seg in str(text or "").split("。"):
        seg = seg.strip()
        if not seg:
            continue
        key, sep, val = seg.partition("：")
        if sep and key in parts:
            parts[key] = val.strip()
        elif not parts["结论"]:
            parts["结论"] = seg
    return parts


def parse_salary_monthly(salary: str) -> int | None:
    """把薪资文案折算成月薪中位数（元），用于排序；面议/无法解析返回 None。"""
    t = re.sub(r"\s+", "", str(salary or ""))
    if not t or "面议" in t or "未公开" in t:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)(?:[-~至](\d+(?:\.\d+)?))?", t)
    if not m:
        return None
    lo = float(m.group(1))
    hi = float(m.group(2)) if m.group(2) else lo
    mid = (lo + hi) / 2
    if "万" in t:
        mid *= 10000
        if mid >= 50000:  # 如「7-12万」按年薪折算
            mid /= 12
    elif "k" in t.lower():
        mid *= 1000
    if "元/时" in t or "/时" in t:
        mid *= 8 * 21.75
    elif "元/天" in t or "/天" in t:
        mid *= 21.75
    if "13薪" in t:
        mid *= 13 / 12
    return int(round(mid))


def is_hourly_daily(salary: str) -> bool:
    """时薪/日薪岗位：薪资排序时整体置底（不与月薪混排）。"""
    t = re.sub(r"\s+", "", str(salary or ""))
    if not t or "面议" in t or "未公开" in t:
        return False
    return bool(re.search(r"元?/(时|小时|天)", t))


def salary_group(salary: str) -> int:
    """薪资排序分组：0=月薪/年薪，1=面议/未公开，2=时薪/日薪（置底）。"""
    if is_hourly_daily(salary):
        return 2
    if parse_salary_monthly(salary) is None:
        return 1
    return 0


def commute_rank(job: dict) -> int:
    """通勤排序权重：越近越大；无法判断为 0（排序时置后）。"""
    c = str(job.get("commute") or "")
    if "同区" in c:
        return 5
    if "邻近区" in c:
        return 4
    if "市中心" in c:
        return 3
    if "较远" in c:
        return 2
    if "远郊" in c or "外市" in c:
        return 1
    return 0


def publish_rank(value) -> int:
    digits = re.sub(r"\D", "", str(value or ""))[:14]
    if len(digits) < 8:
        return 0
    return int(digits.ljust(14, "0"))


def rel_publish(pub: str, today: str) -> str:
    """发布日期显示为相对时间：今天 / 昨天 / N 天前；超过 30 天回退为 M-D。"""
    d = (pub or "")[:10]
    if not d:
        return ""
    try:
        dd = date.fromisoformat(d)
        td = date.fromisoformat((today or "")[:10])
    except ValueError:
        return f"发布 {d}"
    diff = (td - dd).days
    if diff <= 0:
        return "今天发布"
    if diff == 1:
        return "昨天发布"
    if diff < 30:
        return f"{diff} 天前发布"
    return f"发布 {dd.month}-{dd.day}" if dd.year == td.year else f"发布 {d}"


def file_ver(path: Path) -> str:
    """静态文件短版本（md5 前 8 位），用于简历 PDF 链接 ?v=，避免 SW 命中旧缓存。"""
    try:
        return hashlib.md5(path.read_bytes()).hexdigest()[:8]
    except OSError:
        return ""


def advice_block(job: dict, esc) -> str:
    """默认只显示结论 + 风险标签，点击展开全文。"""
    raw = str(job.get("advice") or "").strip()
    if not raw:
        return ('<div class="adv pending"><div class="adv-head" style="cursor:default">'
                '<span class="concl gray">待生成</span>'
                '<span class="rtags"><span class="rtag more" style="color:#8A94A6">AI 建议生成中</span></span></div></div>')
    parts = parse_advice(raw)
    concl = parts.get("结论") or "查看建议"
    if "建议投递" in concl:
        ccls = "go"
    elif "谨慎" in concl:
        ccls = "careful"
    else:
        ccls = "try"
    risks = [x.strip() for x in re.split(r"[；;]", parts.get("风险") or "") if x.strip()]
    rtags = "".join(f'<span class="rtag">{esc(r)}</span>' for r in risks[:2])
    if len(risks) > 2:
        rtags += f'<span class="rtag more">+{len(risks) - 2}</span>'
    if not rtags:
        rtags = '<span class="rtag more">暂无风险提示</span>'
    plus = job.get("plus") or []
    plus_line = f'<p><b>加分项</b> {esc("、".join(plus))}</p>' if plus else ""
    return (
        f'<div class="adv">'
        f'<div class="adv-head" role="button" tabindex="0" aria-expanded="false" onclick="toggleAdv(this)">'
        f'<span class="concl {ccls}">{esc(concl)}</span>'
        f'<span class="rtags">{rtags}</span>'
        f'<span class="adv-tg">全文</span></div>'
        f'<div class="adv-full"><p>{esc(raw)}</p>{plus_line}</div></div>'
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
        pub_full = (j.get("publishTime") or "").strip()
        pub_html = (
            f'<span class="pub" title="{esc(pub_full)}">{esc(rel_publish(pub_full, meta.get("date") or ""))}</span>'
            if pub_full else "发布日期未提供"
        )
        unpub = _info_unpublished(j)
        sal_txt = "薪资未公开" if unpub else (j.get("salary") or "面议")
        unpub_pill = '<span class="pill unpub">平台未公开</span>' if unpub else ""
        url = esc(j.get("url") or "")
        advice = j.get("advice") or "AI 建议待生成"
        advice_txt = advice_block(j, esc)
        commute = j.get("commute") or ""
        commute_txt = f'<span class="commute">📍 {esc(commute)}</span>' if commute else ""
        note = j.get("note") or ""
        note_txt = f'<div class="mnote">📝 {esc(note)}</div>' if note else ""
        blob = " ".join([j.get("title", ""), j.get("company", ""), j.get("district", ""),
                         " ".join(j.get("tags") or []), note, advice]).lower()
        jid = esc(str(j.get("jobId") or ""))
        title_txt = j.get("title") or ""
        company_txt = j.get("company") or ""
        req_txt = "学历/经验未公开" if unpub else (" / ".join(x for x in ((j.get("education") or "").strip(), (j.get("experience") or "").strip()) if x) or "要求详见原职位")
        sal_num = parse_salary_monthly(sal_txt)
        cards.append(
            f'<article class="card" data-id="{jid}" data-title="{esc(title_txt)}" data-company="{esc(company_txt)}" data-url="{url}" '
            f'data-role="{esc(j.get("role") or "")}" data-high="{1 if j["score"]>=85 else 0}" '
            f'data-new="{1 if is_new else 0}" data-near="{1 if j.get("near") else 0}" '
            f'data-source="{esc(src)}" data-s="{esc(blob)}" '
            f'data-tags="{esc(",".join(str(t) for t in (j.get("tags") or [])))}" '
            f'data-district="{esc(j.get("district") or "")}" data-commute="{esc(commute)}" '
            f'data-resume="{esc(j.get("resume") or "")}" '
            f'data-score="{j["score"]}" data-sal="{-1 if sal_num is None else sal_num}" data-salg="{salary_group(sal_txt)}" '
            f'data-pub="{publish_rank(j.get("publishTime"))}" data-cm="{commute_rank(j)}" data-ord="{order}">'
            f'<div class="card-top"><div class="ttl">{esc(title_txt)}'
            + ('<span class="new">NEW</span>' if is_new else '')
            + f'<span class="st-badge" data-st></span></div><div class="sc {cls}">{j["score"]}<small>分</small></div></div>'
            f'<div class="sal-row"><span class="sal{" unpub" if unpub else ""}">{esc(sal_txt)}</span>'
            f'<span class="pill role">{esc(j.get("role") or "")}</span>{pill_src}{browser_pill}{unpub_pill}'
            f'<span class="pill resume">投 {esc(j.get("resume") or "")}版</span></div>'
            f'<div class="co">{esc(company_txt)}<span class="dot">·</span>{esc(j.get("district") or "")} {commute_txt}</div>'
            f'<div class="req">{esc(req_txt)}　·　{pub_html}</div>'
            f'{advice_txt}{note_txt}'
            + (f'<div class="tags">{tags}</div>' if tags else "")
            + (f'<a class="go" href="{url}" data-src="{esc(src)}" target="_blank" rel="noopener">查看原职位 <span>↗</span></a>' if url else "")
            + f'<div class="act-row"><button class="act-btn greet" type="button" onclick="openGreet(\'{jid}\')">💬 复制打招呼语</button>'
              f'<button class="act-btn mark" data-mk="{jid}" onclick="openSheet(\'{jid}\')">📌 标记投递</button>'
              f'<button class="act-btn sv" type="button" data-sv="{jid}" aria-pressed="false" onclick="toggleSaved(\'{jid}\')">☆ 收藏</button></div>'
            + "</article>"
        )

    res_href = {}
    for _, _, slug in RESUMES + [HANDBOOK]:
        ver = file_ver(OUT / "resumes" / f"{slug}.pdf")
        res_href[slug] = f"resumes/{slug}.pdf" + (f"?v={ver}" if ver else "")

    drawer_items = "".join(
        f'<div class="dr-item"><div class="dr-ico">{"📄" if i==0 else "📑" if i==1 else "🗂" if i==2 else "🛒"}</div>'
        f'<div class="dr-main"><div class="dr-name">{esc(name)}</div><div class="dr-desc">{esc(desc)}</div>'
        f'<div class="dr-btns"><a href="{res_href[slug]}" target="_blank" rel="noopener">在线预览</a>'
        f'<a class="ghost" href="{res_href[slug]}" download="张小林-{esc(name)}-简历.pdf">立即下载</a></div></div></div>'
        for i, (name, desc, slug) in enumerate(RESUMES)
    )
    drawer_items += (
        f'<div class="dr-item"><div class="dr-ico">📘</div><div class="dr-main">'
        f'<div class="dr-name">{esc(HANDBOOK[0])}</div><div class="dr-desc">{esc(HANDBOOK[1])}</div>'
        f'<div class="dr-btns"><a href="{res_href[HANDBOOK[2]]}" target="_blank" rel="noopener">在线预览</a>'
        f'<a class="ghost" href="{res_href[HANDBOOK[2]]}" download="张小林-{esc(HANDBOOK[0])}.pdf">立即下载</a></div></div></div>'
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
  function renderCloud(keepStatus){
    var btn=$('cloudBtn'); if(!btn) return;
    if(!auth || !auth.token){
      btn.textContent='登录同步'; btn.setAttribute('data-act','login');
      if(!keepStatus) setStatus('☁ 未登录 · 记录仅保存在本机','');
      return;
    }
    btn.textContent='退出'; btn.setAttribute('data-act','logout');
    if(keepStatus) return;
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
        if(r.at){
          var p=String(r.at).split('-');
          if(p.length===3){ var d3=new Date(+p[0],+p[1]-1,+p[2]); t=d3.getTime(); }
          else if(p.length===2){ var d2=new Date(new Date().getFullYear()+'-'+p[0]+'-'+p[1]); t=d2.getTime(); }
        }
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
        var merged={status:r.status||'',at:r.at||'',note:r.note||'',u:u,deleted:r.deleted?1:0};
        // 快照仅存本机：服务端记录更新时保留本地已有的 t/c/u2/src
        if(local){ ['t','c','u2','src'].forEach(function(k){ if(local[k]) merged[k]=local[k]; }); }
        APPLY[r.jobId]=merged;
        changed=true;
      }
    });
    // 静默落盘：合并结果不再触发 cloudOnChange，避免二次同步循环
    if(changed){ saveApply(true); applyState(); render(); }
  }
  async function syncNow(manual){
    if(!API){ if(manual) toast('云端同步尚未配置'); return; }
    if(!auth || !auth.token){ if(manual) openAuth(); return; }
    if(busy){ queued=true; return; }
    busy=true; renderCloud();
    var ok=false;
    try{
      var data=await api('/api/sync',{body:{records:payload()}});
      mergeFromServer(data.records||[]);
      lastSync=Date.now();
      ok=true;
      if(manual) toast('云端同步完成，共 '+activeCount()+' 条投递记录');
    }catch(err){
      ok=false;
      if(err.status===401){ auth=null; saveAuth(); lastSync=0; setStatus('⚠ 登录已过期，请重新登录','err'); if(manual) openAuth(); }
      else setStatus('⚠ 同步失败：'+(err.message||'网络异常')+'，点此重试','err');
    }finally{
      busy=false;
      // 成功才写“已同步”状态；失败/过期保持错误提示，仅校正按钮文案
      renderCloud(!ok);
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
  if(normalizeLocal()) saveApply(true);
  renderCloud();
  if(auth && auth.token) syncNow(false);
  document.addEventListener('visibilitychange',function(){ if(!document.hidden && auth && auth.token) syncNow(false); });
})();
""".replace("__CLOUD_API__", json.dumps(CLOUD_API))
    ios_css = """
/* ===== iOS 26 风格视觉刷新 ===== */
:root{
 --brand:#0FB5B2;--brand-d:#088F8E;--brand-l:#E6F7F6;
 --ink:#0F172A;--body:#39424F;--muted:#8A94A6;
 --line:rgba(15,23,42,.07);--bg:#F2F4F7;
 --sal:#FF6A2B;--warn:#B45309;--wb:#FFF6E5;
 --blue:#F1F7FF;--blue-d:#1F3A5F;
 --shadow:0 1px 2px rgba(16,24,40,.04),0 8px 24px rgba(16,24,40,.06);
 --glass:rgba(255,255,255,.78);
}
html{background:#F2F4F7}
body{
 font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","SF Pro Display","PingFang SC","Hiragino Sans GB","Helvetica Neue",Arial,sans-serif;
 background:radial-gradient(130% 48% at 50% 0%,#E4F7F6 0%,rgba(242,244,247,0) 62%),#F2F4F7;
 color:var(--body);font-size:15px;line-height:1.5;letter-spacing:-.01em;
 padding-bottom:calc(98px + env(safe-area-inset-bottom));
 -webkit-font-smoothing:antialiased;
}
input{-webkit-appearance:none;appearance:none}
.appbar{margin:10px 10px 0;border-radius:28px;background:linear-gradient(152deg,#17C4BF 0%,#05ADAB 46%,#008E93 100%);padding:calc(16px + env(safe-area-inset-top)) 16px 20px;box-shadow:0 14px 34px rgba(0,146,146,.26);overflow:hidden;position:relative}
.appbar::before{content:"";position:absolute;width:220px;height:220px;right:-70px;top:-100px;border-radius:50%;background:radial-gradient(circle,rgba(255,255,255,.34),rgba(255,255,255,0) 68%);pointer-events:none}
.ab-row{position:relative;z-index:1;gap:8px}
.brand{gap:10px;min-width:0;flex:1}
.logo{width:38px;height:38px;border-radius:12px;background:rgba(255,255,255,.2);border:1px solid rgba(255,255,255,.35);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);box-shadow:inset 0 1px 0 rgba(255,255,255,.35);flex:0 0 auto;overflow:hidden;padding:0;display:flex;align-items:center;justify-content:center}
.logo img{width:100%;height:100%;display:block}
.ab-title{font-size:21px;font-weight:800;letter-spacing:-.4px;line-height:1.2;white-space:nowrap}
.ab-sub{font-size:8.5px;letter-spacing:1px;font-weight:600;opacity:.72;margin-top:2px;white-space:nowrap}
.ab-actions{gap:7px;flex:0 0 auto}
.ab-btn{background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.3);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);border-radius:999px;padding:8px 12px;font-size:12.5px;font-weight:600;min-height:38px;gap:5px;white-space:nowrap;flex:0 0 auto;transition:transform .15s ease,background .15s ease}
.ab-btn svg{width:15px;height:15px;stroke:currentColor;fill:none;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}
.ab-btn:active{transform:scale(.96);background:rgba(255,255,255,.3)}
.ab-meta{margin-top:14px;font-size:11.5px;font-weight:500;opacity:.88;gap:5px 12px;position:relative;z-index:1}
.alertbar{margin:12px 12px 0;border-radius:18px;border:1px solid rgba(234,88,12,.16);background:rgba(255,247,237,.92);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);padding:11px 13px;box-shadow:var(--shadow);border-left-width:1px}
.alertbar.warn{border-color:rgba(217,119,6,.16);background:rgba(255,251,235,.94)}
.kpis{margin:12px 12px 0;gap:8px}
.k{background:var(--glass);border:1px solid rgba(255,255,255,.9);border-radius:18px;padding:12px 2px 11px;box-shadow:var(--shadow);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px)}
.kv{font-size:21px;font-weight:800;color:var(--brand-d);letter-spacing:-.6px}
.kl{font-size:10px;font-weight:500;letter-spacing:.1px;margin-top:1px}
.funnel{margin:10px 12px 0;border-radius:22px;background:var(--glass);border:1px solid rgba(255,255,255,.9);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);padding:14px 15px;box-shadow:var(--shadow)}
.fn-title{font-size:13.5px;font-weight:700;letter-spacing:-.2px;color:var(--ink)}
.fn-grid b{font-size:20px;letter-spacing:-.5px}
.fn-btns button{border-radius:12px;background:rgba(120,128,140,.08);border:1px solid transparent;min-height:38px;font-weight:600;color:#46505D}
.cloud-status{border-radius:12px;background:rgba(120,128,140,.07);border:1px solid transparent;padding:8px 10px;font-size:11.5px}
.cloud-status.ok{background:rgba(15,181,178,.09);color:#078A88;border-color:rgba(15,181,178,.18)}
.cloud-status.err{background:rgba(255,159,10,.1);color:#A65A00;border-color:rgba(255,159,10,.2)}
.cloud-btn{border-radius:999px;border:1px solid rgba(15,181,178,.35);background:rgba(255,255,255,.72);min-height:36px;font-weight:600}
.sticky{background:rgba(242,244,247,.82);backdrop-filter:blur(22px) saturate(180%);-webkit-backdrop-filter:blur(22px) saturate(180%);border-bottom:1px solid rgba(15,23,42,.05);padding:10px 12px 9px}
.search-wrap::before{left:14px;font-size:13px;opacity:.55}
input#q{height:40px;border-radius:14px;background:rgba(255,255,255,.9);border:1px solid rgba(15,23,42,.06);box-shadow:0 1px 2px rgba(16,24,40,.04);padding:9px 14px 9px 38px;font-size:14.5px;font-weight:500}
input#q:focus{border-color:rgba(15,181,178,.55);box-shadow:0 0 0 3px rgba(15,181,178,.12)}
.chips{margin-top:8px;gap:7px;padding:1px 0 8px}
.c{border-radius:999px;border:1px solid rgba(15,23,42,.07);background:rgba(255,255,255,.82);padding:7px 13px;font-size:12.5px;font-weight:600;color:#46505D;min-height:34px;box-shadow:0 1px 1px rgba(16,24,40,.03);transition:transform .15s ease,background .15s ease,color .15s ease,box-shadow .15s ease}
.c b{font-size:11px;font-weight:700;opacity:.75;margin-left:1px}
.c:active{transform:scale(.96)}
.c.on{background:linear-gradient(180deg,#1AC4C0,#05A8A6);color:#fff;border-color:transparent;box-shadow:0 4px 12px rgba(5,168,166,.3)}
.c.on b{opacity:.9}
.sortbar{display:flex;align-items:center;gap:8px}
.sortlab{flex:0 0 auto;font-size:10.5px;font-weight:600;color:var(--muted);letter-spacing:.5px}
.seg{flex:1;display:flex;gap:2px;background:rgba(118,128,140,.12);border-radius:11px;padding:2px}
.seg-btn{flex:1;border:0;background:transparent;color:#5B6573;font-size:11.5px;font-weight:600;padding:7px 0;min-height:32px;border-radius:9px;cursor:pointer;white-space:nowrap;transition:background .18s ease,color .18s ease,box-shadow .18s ease}
.seg-btn.on{background:#fff;color:var(--ink);box-shadow:0 1px 4px rgba(16,24,40,.16)}
.seg-btn .ar{font-size:9px;margin-left:2px;opacity:.8}
.list{padding:12px;gap:12px}
.card{position:relative;background:var(--glass);border:1px solid rgba(255,255,255,.92);border-radius:22px;padding:15px 15px 14px;box-shadow:var(--shadow);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px)}
.card.done{background:rgba(248,250,251,.8)}
.card-top{gap:10px;align-items:flex-start}
.ttl{font-size:16px;font-weight:700;color:var(--ink);letter-spacing:-.25px;line-height:1.35}
.new{border-radius:999px;padding:2px 6px;font-size:9px;letter-spacing:.3px;vertical-align:2px;margin-left:6px}
.sc{border-radius:999px;padding:4px 10px;font-size:13.5px;letter-spacing:-.2px}
.sc small{font-size:9.5px;font-weight:600;margin-left:1px}
.sc.hi{background:rgba(15,181,178,.13);color:#078A88}.sc.mid{background:rgba(0,122,255,.1);color:#0A6BD8}.sc.lo{background:rgba(118,118,128,.12);color:#6E7480}
.sal-row{margin-top:9px;gap:6px}
.sal{font-size:17.5px;font-weight:800;letter-spacing:-.4px;color:var(--sal)}
.sal.unpub{color:#7A8794}
.pill{border-radius:999px;padding:3px 9px;font-size:10.5px;font-weight:600;letter-spacing:0}
.pill.role{background:rgba(15,181,178,.1);color:#078A88}
.pill.resume{background:rgba(255,159,10,.12);color:#A65A00}
.pill.boss{background:rgba(15,181,178,.12);color:#067C7A}.pill.zl{background:rgba(0,122,255,.1);color:#215FA8}
.pill.browser{background:rgba(120,80,220,.1);color:#6036C4}
.pill.unpub{background:rgba(120,128,140,.1);color:#667085;border:1px dashed rgba(120,128,140,.3)}
.co{font-size:12.5px;font-weight:500;color:#4A5563;margin-top:8px;line-height:1.45}
.commute{color:#088F8E;font-weight:600}
.req{font-size:11.5px;color:var(--muted);margin-top:3px}
.mnote{font-size:11.5px;color:#6B7E83;margin-top:7px;background:rgba(120,128,140,.06);padding:5px 8px;border-radius:8px;white-space:pre-wrap}
.adv{margin-top:10px;background:linear-gradient(180deg,rgba(241,247,255,.95),rgba(233,243,255,.92));border:1px solid rgba(0,122,255,.07);border-radius:14px;padding:6px 10px 6px}
.adv.pending{background:rgba(120,128,140,.08);border-color:transparent}
.adv-head{display:flex;align-items:center;gap:6px;cursor:pointer;min-height:36px;padding:3px 0;-webkit-tap-highlight-color:transparent}
.concl{flex:0 0 auto;font-size:11px;font-weight:800;line-height:1.2;padding:4px 8px;border-radius:999px;color:#fff;background:#0B9E9B;letter-spacing:.1px;white-space:nowrap}
.concl.try{background:#2F7CF6}.concl.careful{background:#E88A0C}.concl.gray{background:#98A1AE}
.rtags{display:flex;align-items:center;gap:4px;flex:1;min-width:0;overflow:hidden}
.rtag{flex:0 1 auto;min-width:0;max-width:10.5em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:10.5px;font-weight:600;color:#9A5B00;background:rgba(255,159,10,.13);border:1px solid rgba(255,159,10,.18);padding:3px 8px;border-radius:999px;line-height:1.2}
.rtag.more{flex:0 0 auto;max-width:none;background:transparent;border:0;padding:0 1px;color:#96702C}
.adv-tg{flex:0 0 auto;font-size:10.5px;font-weight:600;color:#3A6EA5;display:inline-flex;align-items:center;gap:3px;white-space:nowrap}
.adv-tg::after{content:"▾";font-size:8px;transition:transform .2s ease}
.adv.open .adv-tg::after{transform:rotate(180deg)}
.adv-full{display:none;margin-top:8px;padding-top:8px;border-top:1px dashed rgba(58,110,165,.18);font-size:12px;color:#274C77;line-height:1.65}
.adv.open .adv-full{display:block}
.adv-full p{margin:0 0 4px}
.adv-full p:last-child{margin-bottom:0}
.adv-full b{font-weight:700;color:#1E426D}
.tags{gap:5px;margin-top:9px}
.t{font-size:10.5px;background:rgba(118,128,140,.09);color:#566171;padding:3px 8px;border-radius:8px;font-weight:500}
.go{margin-top:12px;border-radius:14px;padding:11px 10px;min-height:46px;line-height:24px;font-size:14px;font-weight:700;letter-spacing:.1px;background:linear-gradient(180deg,#1AC4C0,#05A8A6);box-shadow:0 6px 16px rgba(5,168,166,.24);transition:transform .15s ease}
.go:active{transform:scale(.985);background:linear-gradient(180deg,#16B5B1,#049290)}
.act-row{gap:8px;margin-top:9px}
.act-btn{border-radius:14px;border:1px solid rgba(15,181,178,.25);background:rgba(255,255,255,.64);min-height:42px;padding:9px 6px;font-size:12.5px;font-weight:600;color:#087F7E;transition:transform .15s ease}
.act-btn:active{transform:scale(.97);background:rgba(15,181,178,.08)}
.act-btn.mark{border-color:rgba(15,23,42,.07);color:#46505D;background:rgba(255,255,255,.64)}
.act-btn.marked{background:rgba(15,181,178,.12);border-color:rgba(15,181,178,.2);color:#078A88}
.st-badge{border-radius:999px;padding:2px 8px;font-size:10px;font-weight:700}
.sec{padding:2px 12px 18px}
.box{border-radius:22px;background:var(--glass);border:1px solid rgba(255,255,255,.9);box-shadow:var(--shadow);padding:15px;backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px)}
.box h2{font-size:14.5px;font-weight:700;letter-spacing:-.2px;margin-bottom:10px}
.pt{border-radius:14px;background:rgba(255,255,255,.7);border:1px solid rgba(15,23,42,.06);min-height:44px;font-weight:600}
.note{font-size:11.5px;line-height:1.6;color:var(--muted)}
.empty{padding:36px 20px;font-size:13px}
footer{padding:0 16px calc(20px + env(safe-area-inset-bottom));font-size:10.5px;color:#98A1AC}
.tabbar{left:12px;right:12px;bottom:calc(8px + env(safe-area-inset-bottom));z-index:12;border-radius:26px;background:rgba(255,255,255,.76);backdrop-filter:blur(24px) saturate(180%);-webkit-backdrop-filter:blur(24px) saturate(180%);border:1px solid rgba(255,255,255,.9);box-shadow:0 10px 30px rgba(16,24,40,.16);padding:6px;padding-bottom:6px;grid-template-columns:repeat(5,1fr);gap:2px}
.tab{border-radius:19px;padding:6px 0 5px;font-size:10px;font-weight:500;color:#8A94A6;gap:2px}
.tab .ic{font-size:0;line-height:0;height:22px;display:flex;align-items:center;justify-content:center}
.tab .ic svg{width:21px;height:21px;stroke:currentColor;fill:none;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.tab.on{color:var(--brand-d);font-weight:700;background:rgba(15,181,178,.1)}
.overlay{background:rgba(15,23,42,.38);backdrop-filter:blur(5px);-webkit-backdrop-filter:blur(5px)}
.drawer{width:88%;max-width:390px;border-radius:28px 0 0 28px;box-shadow:-12px 0 40px rgba(16,24,40,.22);background:#F5F7F9}
.dr-head{background:linear-gradient(152deg,#17C4BF 0%,#05ADAB 46%,#008E93 100%);padding:calc(24px + env(safe-area-inset-top)) 20px 20px;border-radius:28px 0 0 0}
.dr-head h2{font-size:22px;font-weight:800;letter-spacing:-.3px}
.dr-head p{font-size:11.5px;opacity:.82;margin-top:5px}
.dr-close{top:calc(18px + env(safe-area-inset-top));right:16px;width:34px;height:34px;background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.28);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px)}
.dr-body{padding:14px 14px 6px}
.dr-item{display:flex;gap:12px;background:rgba(255,255,255,.88);border:1px solid rgba(255,255,255,.9);border-radius:20px;padding:13px;margin-bottom:10px;border-bottom:0;box-shadow:0 1px 2px rgba(16,24,40,.03),0 6px 18px rgba(16,24,40,.05)}
.dr-item:last-child{margin-bottom:0}
.dr-ico{width:42px;height:42px;border-radius:13px;background:rgba(15,181,178,.1);font-size:20px}
.dr-name{font-size:14.5px;font-weight:700;color:var(--ink);letter-spacing:-.2px}
.dr-desc{font-size:11px;color:var(--muted);margin-top:3px}
.dr-btns{gap:8px;margin-top:10px}
.dr-btns a{flex:1;border-radius:12px;padding:10px 4px;font-size:12.5px;font-weight:700;min-height:40px;line-height:20px;background:linear-gradient(180deg,#1AC4C0,#05A8A6);box-shadow:0 4px 10px rgba(5,168,166,.2)}
.dr-btns a.ghost{background:rgba(15,181,178,.08);color:#087F7E;border:1px solid rgba(15,181,178,.2);box-shadow:none}
.dr-foot{background:rgba(255,255,255,.7);border-top:1px solid rgba(15,23,42,.05);padding:12px 16px calc(14px + env(safe-area-inset-bottom));font-size:10.5px;border-radius:0 0 0 28px}
.sheet{border-radius:28px 28px 0 0;background:rgba(255,255,255,.96);backdrop-filter:blur(24px);-webkit-backdrop-filter:blur(24px);padding:18px 16px calc(18px + env(safe-area-inset-bottom));box-shadow:0 -12px 40px rgba(16,24,40,.22)}
.sheet::before{content:"";display:block;width:36px;height:5px;border-radius:999px;background:rgba(120,128,140,.28);margin:0 auto 12px}
.sh-title{font-size:16px;font-weight:800;letter-spacing:-.2px;color:var(--ink)}
.sh-sub{font-size:12px;color:var(--muted);margin-bottom:12px;line-height:1.5}
.sh-opt{border-radius:14px;border:1px solid rgba(15,23,42,.07);background:rgba(255,255,255,.85);padding:13px 14px;font-size:14px;font-weight:600;color:#2F3A47;margin-bottom:8px;transition:transform .15s ease}
.sh-opt:active{transform:scale(.98)}
.sh-opt.cur{border-color:rgba(15,181,178,.4);background:rgba(15,181,178,.08);color:#078A88}
.sh-opt.danger{color:#D9480F}
.sh-note{border-radius:13px;border:1px solid rgba(15,23,42,.08);background:rgba(120,128,140,.06);padding:11px 13px;font-size:13.5px}
.toast{border-radius:999px;background:rgba(20,26,36,.9);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);padding:10px 18px;font-size:13px;font-weight:600;box-shadow:0 8px 24px rgba(0,0,0,.2)}
.guide-mask{background:rgba(15,23,42,.4);backdrop-filter:blur(5px);-webkit-backdrop-filter:blur(5px)}
.guide-box{border-radius:24px;padding:18px;box-shadow:0 20px 60px rgba(16,24,40,.28)}
.auth-msg{font-size:12px}
.auth-primary{background:linear-gradient(180deg,#1AC4C0,#05A8A6);border:0;color:#fff}
.auth-link{color:#087F7E;border:0;background:transparent}
@media(max-width:390px){
 .ab-sub{display:none}
 .ab-title{font-size:19px}
 .ab-btn{padding:7px 10px;font-size:12px;min-height:36px}
 .ab-btn svg{width:14px;height:14px}
 .logo{width:34px;height:34px;border-radius:10px;font-size:16px}
}
@media(max-width:340px){
 .appbar{margin:8px 8px 0;padding-left:12px;padding-right:12px}
 .brand{gap:6px}
 .logo{width:30px;height:30px;border-radius:9px;font-size:14px}
 .ab-title{font-size:16px;letter-spacing:-.5px}
 .ab-btn{padding:6px 8px;font-size:11px;gap:3px;min-height:34px}
 .ab-btn svg{width:13px;height:13px}
 .kv{font-size:19px}
 .kl{font-size:9px}
 .c{padding:6px 11px;font-size:12px}
}
"""
    apply_css = """/* ===== 我的投递面板 / 结果计数 / KPI 联动 / 相对发布 ===== */
.pub{font-variant-numeric:tabular-nums}
.kpis .k{font:inherit;color:inherit;cursor:pointer;display:block;width:100%;-webkit-appearance:none;appearance:none;transition:transform .12s ease,box-shadow .15s ease}
.kpis .k:active{transform:scale(.96)}
.kpis .k.on{box-shadow:0 0 0 2px rgba(15,181,178,.42),var(--shadow)}
.fn-title{gap:6px;align-items:center}
.fn-title .fn-h{flex:0 0 auto;font-size:13.5px;font-weight:700;letter-spacing:-.2px;color:var(--ink)}
.fn-title .fn-tip{flex:1;min-width:0;font-size:10.5px;font-weight:400;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fn-more{flex:0 0 auto;border:1px solid rgba(15,181,178,.25);background:rgba(15,181,178,.1);color:#078A88;border-radius:999px;padding:6px 11px;min-height:34px;font-size:12px;font-weight:700;white-space:nowrap;cursor:pointer;line-height:1.2;font-family:inherit;transition:transform .15s ease,background .15s ease}
.fn-more:active{transform:scale(.96);background:rgba(15,181,178,.18)}
.resbar{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:7px;min-height:18px}
.res-count{font-size:10.5px;color:var(--muted);font-weight:600;letter-spacing:.1px;font-variant-numeric:tabular-nums}
.res-clear{border:0;background:rgba(15,181,178,.1);color:#078A88;font-size:11px;font-weight:700;padding:6px 11px;border-radius:999px;min-height:30px;cursor:pointer;white-space:nowrap;font-family:inherit}
.res-clear:active{transform:scale(.96)}
.empty .empty-clear{margin-top:10px;border:1px solid rgba(15,181,178,.35);background:rgba(15,181,178,.08);color:#078A88;border-radius:999px;padding:9px 18px;font-size:12.5px;font-weight:700;min-height:38px;cursor:pointer;font-family:inherit}
.empty .empty-clear:active{transform:scale(.96)}
.sh-hint{font-size:11px;color:#B45309;margin:-6px 0 8px;line-height:1.45}
.sh-hint:empty{display:none}
.ap-mask{z-index:24}
.ap-drawer{z-index:25;width:92%;max-width:420px;border-radius:26px 0 0 26px}
.ap-head{border-radius:26px 0 0 0}
.ap-head h2{font-size:21px}
.ap-head p{font-size:11.5px}
.ap-body{padding:12px 12px 8px;-webkit-overflow-scrolling:touch;overscroll-behavior:contain}
.ap-foot{border-radius:0 0 0 26px;line-height:1.55}
.ap-item{background:rgba(255,255,255,.92);border:1px solid rgba(255,255,255,.96);border-radius:18px;padding:12px 12px 11px;margin-bottom:10px;box-shadow:0 1px 2px rgba(16,24,40,.03),0 6px 18px rgba(16,24,40,.05)}
.ap-item:last-child{margin-bottom:0}
.ap-top{display:flex;align-items:flex-start;gap:8px}
.ap-ttl{flex:1;min-width:0;font-size:14px;font-weight:700;color:var(--ink);line-height:1.4;letter-spacing:-.15px;word-break:break-word}
.ap-badge{flex:0 0 auto;border-radius:999px;padding:3px 9px;font-size:10.5px;font-weight:700;white-space:nowrap;line-height:1.3}
.ap-co{font-size:11.5px;color:#4A5563;margin-top:4px;line-height:1.45;word-break:break-word}
.ap-meta{display:flex;flex-wrap:wrap;align-items:center;gap:4px 9px;margin-top:6px;font-size:11px;color:var(--muted)}
.ap-due{color:#B45309;background:rgba(255,159,10,.15);border:1px solid rgba(255,159,10,.22);padding:1px 7px;border-radius:999px;font-weight:700;white-space:nowrap}
.ap-note{font-size:11.5px;color:#6B7E83;margin-top:6px;background:rgba(120,128,140,.07);padding:5px 8px;border-radius:8px;white-space:pre-wrap;word-break:break-word}
.ap-btns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;margin-top:10px}
.ap-btn{display:flex;align-items:center;justify-content:center;min-height:38px;padding:6px 4px;border-radius:11px;border:1px solid rgba(15,181,178,.25);background:rgba(255,255,255,.82);color:#087F7E;font-size:12px;font-weight:700;text-decoration:none;cursor:pointer;text-align:center;line-height:1.25;font-family:inherit;transition:transform .15s ease,background .15s ease}
.ap-btn:active{transform:scale(.97);background:rgba(15,181,178,.08)}
.ap-btn.link{background:linear-gradient(180deg,#1AC4C0,#05A8A6);color:#fff;border-color:transparent;box-shadow:0 4px 10px rgba(5,168,166,.2)}
.ap-btn.danger{color:#C2410C;border-color:rgba(234,88,12,.22)}
.ap-btn.dis{color:#98A1AE;border-color:rgba(15,23,42,.07);background:rgba(120,128,140,.06);pointer-events:none}
.ap-empty{padding:38px 16px;text-align:center;color:var(--muted);font-size:12.5px;line-height:1.8}
@media(max-width:340px){
 .ap-btn{font-size:11.5px}
 .fn-more{padding:5px 9px;font-size:11.5px;min-height:32px}
}
"""
    saved_css = """/* ===== 收藏 / 待投清单（仅本机） ===== */
.act-btn{white-space:nowrap}
.act-btn.sv{flex:.92;border-color:rgba(217,154,11,.34);color:#8A6208;background:rgba(255,255,255,.7)}
.act-btn.sv.on{background:#FFF6DE;border-color:rgba(217,154,11,.55);color:#845600;box-shadow:inset 0 0 0 1px rgba(217,154,11,.12)}
.act-btn.sv:active{background:#FFF1CC}
.card.saved{background:linear-gradient(180deg,rgba(255,253,246,.97),rgba(255,250,236,.93));border-color:rgba(226,176,58,.46)}
.card.saved .ttl::before{content:"★";color:#E0A100;font-size:12.5px;margin-right:4px;vertical-align:1px}
.card.saved .act-btn.sv{font-weight:700}
@media(max-width:430px){
 .act-row{gap:6px}
 .act-btn{font-size:12px;padding:9px 4px}
}
@media(max-width:374px){
 .act-row{flex-wrap:wrap;gap:6px}
 .act-btn.greet{flex:1 0 100%}
 .act-btn{flex:1 1 40%}
}
.ap-tabs{display:flex;gap:4px;padding:10px 12px 0;flex:0 0 auto}
.ap-tab{flex:1;min-width:0;border:0;border-radius:12px;padding:9px 4px;min-height:40px;font-size:12.5px;font-weight:700;color:#5B6573;background:rgba(118,128,140,.13);cursor:pointer;font-family:inherit;white-space:nowrap;line-height:1.3;transition:background .18s ease,color .18s ease,box-shadow .18s ease}
.ap-tab.on{background:#fff;color:var(--ink);box-shadow:0 1px 4px rgba(16,24,40,.16)}
.ap-tab b{font-size:11px;font-weight:800;opacity:.75;margin-left:2px}
.ap-tab.on b{color:var(--brand-d);opacity:1}
.ap-body{padding:10px 12px 8px}
.ap-badge.sv{background:#FFF6DE;color:#8A5A00;border:1px solid rgba(217,154,11,.28)}
.ap-sal{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 8px;margin-top:6px;font-size:15px;font-weight:800;color:var(--sal);letter-spacing:-.2px}
.ap-sc{font-size:11px;font-weight:700;color:#078A88;background:rgba(15,181,178,.1);border-radius:999px;padding:2px 8px;letter-spacing:0}
.ap-tagrow{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px}
.ap-tag{font-size:10.5px;font-weight:600;border-radius:999px;padding:2px 8px;background:rgba(15,181,178,.1);color:#078A88}
.ap-tag.cm{background:#F0FBF7;color:#0F8A6E}
.ap-btn.svapply{grid-column:1/-1;background:linear-gradient(180deg,#1AC4C0,#05A8A6);color:#fff;border-color:transparent;box-shadow:0 4px 10px rgba(5,168,166,.2)}
@media(max-width:340px){
 .ap-tab{font-size:11.5px;padding:8px 2px}
}
"""
    main_js = r"""const GREET=__GREET__;
const KEY='ty_apply_v1';
let APPLY={};
try{APPLY=JSON.parse(localStorage.getItem(KEY)||'{}')||{};}catch(e){APPLY={};}
function saveApply(silent){try{localStorage.setItem(KEY,JSON.stringify(APPLY));}catch(e){}if(!silent&&typeof cloudOnChange==='function')cloudOnChange();}
const ST={applied:{t:'已投递',c:'st-applied'},talked:{t:'已沟通',c:'st-talked'},interview:{t:'面试中',c:'st-interview'},closed:{t:'不合适',c:'st-closed'}};
function hasApply(id){const r=APPLY[id];return !!(r&&ST[r.status]&&!r.deleted);}
/* ---- 收藏 / 待投清单：仅保存本机，不同步云端 ---- */
const SKEY='ty_saved_v1';
function savedMap(){
 let o=null;try{o=JSON.parse(localStorage.getItem(SKEY)||'{}');}catch(e){o=null;}
 const out={};if(!o||typeof o!=='object'||Array.isArray(o))return out;
 Object.keys(o).forEach(k=>{const r=o[k];if(r&&typeof r==='object'&&!Array.isArray(r))out[k]=r;});
 return out;
}
var SAVED=savedMap();
function saveSaved(){try{localStorage.setItem(SKEY,JSON.stringify(SAVED));}catch(e){}}
function isSaved(id){return !!(id&&SAVED[id]&&typeof SAVED[id]==='object');}
function savedPendingCount(){let n=0;Object.keys(SAVED).forEach(k=>{if(isSaved(k)&&!hasApply(k))n++;});return n;}
function savedSnap(id){
 const c=cardOf(id),old=SAVED[id]||{},base=jobSnap(id);
 let sal='',score='',role='';
 if(c){const se=c.querySelector('.sal');sal=se?(se.textContent||'').trim():'';score=c.dataset.score||'';role=c.dataset.role||'';}
 return {t:base.t||old.t||'',c:base.c||old.c||'',u2:base.u2||old.u2||'',src:base.src||old.src||'',sal:sal||old.sal||'',score:score||old.score||'',role:role||old.role||''};
}
function toggleSaved(id){
 if(!id)return false;
 if(hasApply(id)){toast('该岗位已标记投递，无需加入待投清单');return false;}
 if(isSaved(id)){delete SAVED[id];saveSaved();toast('已移出待投清单');}
 else{SAVED[id]=Object.assign(savedSnap(id),{at:ymd(new Date())});saveSaved();toast('已加入待投清单');}
 applyState();render();
 return isSaved(id);
}
function removeSaved(id){
 if(!isSaved(id))return;
 delete SAVED[id];saveSaved();toast('已移出待投清单');applyState();render();
}
function markSavedApplied(id){
 if(!isSaved(id)&&!hasApply(id))return;
 const s=SAVED[id]||{},rec=APPLY[id]||{},snap=savedSnap(id),now=Date.now();
 APPLY[id]=Object.assign({},rec,{status:'applied',at:ymd(new Date()),note:'',u:now,upd:now,deleted:0,t:snap.t||s.t||'',c:snap.c||s.c||'',u2:snap.u2||s.u2||'',src:snap.src||s.src||''});
 delete SAVED[id];saveSaved();saveApply();applyState();render();
 toast('已标记为「已投递」，并移出待投清单');
}
let curId=null;
function toast(msg){const t=document.getElementById('toast');t.textContent=msg;t.classList.add('show');clearTimeout(t._t);t._t=setTimeout(()=>t.classList.remove('show'),2200);}
function pad2(n){return String(n).padStart(2,'0');}
function ymd(d){return d.getFullYear()+'-'+pad2(d.getMonth()+1)+'-'+pad2(d.getDate());}
function cardOf(id){return document.querySelector('.card[data-id="'+String(id).replace(/["\\]/g,'\\$&')+'"]');}
/* ---- 投递日期：新格式存 YYYY-MM-DD，展示 M-D；兼容旧格式 M-D ---- */
function parseAt(at){
 const s=String(at||'').trim();if(!s)return null;
 let m=/^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(s);
 if(m)return new Date(+m[1],+m[2]-1,+m[3]);
 m=/^(\d{1,2})-(\d{1,2})$/.exec(s);
 if(m){const now=new Date();let d=new Date(now.getFullYear(),+m[1]-1,+m[2]);if(d-now>172800000)d=new Date(now.getFullYear()-1,+m[1]-1,+m[2]);return d;}
 return null;
}
function shortAt(at){
 const s=String(at||'').trim();
 let m=/^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(s);if(m)return (+m[2])+'-'+(+m[3]);
 m=/^(\d{1,2})-(\d{1,2})$/.exec(s);if(m)return (+m[1])+'-'+(+m[2]);
 return s;
}
function daysSince(at){
 const d=parseAt(at);if(!d)return null;
 const now=new Date();const t0=new Date(now.getFullYear(),now.getMonth(),now.getDate());
 return Math.max(0,Math.round((t0-d)/86400000));
}
function jobSnap(id){
 const c=cardOf(id),old=APPLY[id]||{},snap={t:'',c:'',u2:'',src:''};
 if(c){snap.t=c.dataset.title||'';snap.c=c.dataset.company||'';snap.u2=c.dataset.url||'';snap.src=c.dataset.source||'';}
 ['t','c','u2','src'].forEach(k=>{if(!snap[k]&&old[k])snap[k]=old[k];});
 if(!snap.t&&GREET[id]){const m=/「([^」]+)」/.exec(GREET[id]);if(m)snap.t=m[1];}
 return snap;
}
function applyState(){
 /* 已标记投递的岗位不再留在待投清单（含收藏后经由其它入口/云端变成已投递的情况） */
 let purged=false;
 Object.keys(SAVED).forEach(k=>{if(!isSaved(k)||hasApply(k)){delete SAVED[k];purged=true;}});
 if(purged)saveSaved();
 let markedOnPage=0,applied=0,talked=0,interview=0;
 Object.keys(APPLY).forEach(k=>{const r=APPLY[k];if(r&&ST[r.status]&&!r.deleted){applied++;if(r.status==='talked'||r.status==='interview')talked++;if(r.status==='interview')interview++;}});
 document.querySelectorAll('.card').forEach(c=>{
  const id=c.dataset.id,rec=hasApply(id)?APPLY[id]:null,badge=c.querySelector('.st-badge'),btn=c.querySelector('.act-btn.mark');
  const svd=isSaved(id),sb=c.querySelector('.act-btn.sv');
  c.classList.toggle('saved',svd);
  if(sb){sb.classList.toggle('on',svd);sb.setAttribute('aria-pressed',svd?'true':'false');sb.textContent=svd?'★ 已收藏':'☆ 收藏';}
  if(rec){
   badge.textContent=ST[rec.status].t+(rec.at?' '+shortAt(rec.at):'');badge.className='st-badge on '+ST[rec.status].c;
   c.classList.add('done');btn.classList.add('marked');btn.textContent='✓ '+ST[rec.status].t;
   markedOnPage++;
  }else{
   badge.className='st-badge';badge.textContent='';c.classList.remove('done');btn.classList.remove('marked');btn.textContent='📌 标记投递';
  }
 });
 const total=document.querySelectorAll('.card').length;
 document.getElementById('fnApplied').textContent=applied;
 document.getElementById('fnTalked').textContent=talked;
 document.getElementById('fnInterview').textContent=interview;
 document.getElementById('fnRate').textContent=applied?Math.round(talked/applied*100)+'%':'–';
 document.getElementById('cntAll').textContent=total-markedOnPage;
 document.getElementById('cntDone').textContent=markedOnPage;
 document.getElementById('cntTodo').textContent=total-markedOnPage;
 const pend=savedPendingCount();
 const cs=document.getElementById('cntSaved');if(cs)cs.textContent=pend;
 const sn=document.getElementById('apSavedN');if(sn)sn.textContent=pend;
 if(typeof renderApplyList==='function'&&typeof applyPanelOpen==='function'&&applyPanelOpen())renderApplyList();
}
function sheetTitle(id){
 const c=cardOf(id);
 let t=(c&&c.dataset.title)||'';
 if(!t){const r=APPLY[id];if(r&&r.t)t=r.t;}
 if(!t&&GREET[id]){const m=/「([^」]+)」/.exec(GREET[id]);if(m)t=m[1];}
 return t||'岗位信息未缓存';
}
function openSheet(id){
 if(typeof closeGreetTop==='function')closeGreetTop();
 curId=id;
 const c=cardOf(id);
 document.getElementById('shJob').textContent=sheetTitle(id);
 const hint=document.getElementById('shHint');
 if(hint)hint.textContent=c?'':'该岗位不在今日在招列表，仅显示本机记录；仍可改状态或取消标记。';
 const rec=APPLY[id]||{};
 document.getElementById('shNote').value=rec.note||'';
 document.querySelectorAll('.sh-opt[data-opt]').forEach(b=>b.classList.toggle('cur',b.dataset.opt===rec.status&&!rec.deleted));
 const sh=document.getElementById('sheet');sh.classList.add('show');sh.setAttribute('aria-hidden','false');
 document.getElementById('overlay').classList.add('show');document.body.style.overflow='hidden';
}
function closeSheet(){
 const sh=document.getElementById('sheet');sh.classList.remove('show');sh.setAttribute('aria-hidden','true');
 if(!document.getElementById('drawer').classList.contains('show')){
  document.getElementById('overlay').classList.remove('show');
 }
 curId=null;
 if(typeof syncLock==='function')syncLock();
 else if(!(typeof applyPanelOpen==='function'&&applyPanelOpen()))document.body.style.overflow='';
}
function setSt(st){
 if(!curId)return;
 const note=document.getElementById('shNote').value.trim();
 const old=APPLY[curId]||{};
 const snap=jobSnap(curId);
 const now=Date.now();
 const had=!!(old.status&&ST[old.status]&&old.at);
 const at=had?old.at:ymd(new Date());   // 首次标记才写 at，之后改状态保留原投递日期
 const rec=Object.assign({},old,snap,{status:st,at:at,note:note,u:now,upd:now,deleted:0});
 APPLY[curId]=rec;
 if((st==='talked'||st==='interview')&&typeof greetReplyBump==='function')greetReplyBump(curId);
 if(SAVED[curId]){delete SAVED[curId];saveSaved();}   // 已收藏岗位标记投递后自动移出待投清单
 saveApply();applyState();render();closeSheet();
 toast((old.status&&ST[old.status]?'已更新为「':'已标记为「')+ST[st].t+'」');
}
function clearSt(){
 if(!curId)return;
 const old=APPLY[curId]||{};
 const keep={};['t','c','u2','src'].forEach(k=>{if(old[k])keep[k]=old[k];});
 APPLY[curId]=Object.assign(keep,{status:'',at:'',note:'',u:Date.now(),upd:Date.now(),deleted:1});
 saveApply();applyState();render();closeSheet();toast('已取消标记');
}
function copyText(text,okMsg,cb){
 const done=()=>{if(okMsg)toast(okMsg);if(cb)cb();};
 if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(text).then(done,()=>fallbackCopy(text,done));}
 else fallbackCopy(text,done);
}
function copyGreet(id){
 const text=GREET[id]||'';
 if(!text){toast('该岗位暂无打招呼语');return;}
 copyText(text,'已复制，去 BOSS / 智联粘贴发送');
}
function fallbackCopy(text,cb){
 const ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.opacity='0';
 document.body.appendChild(ta);ta.select();try{document.execCommand('copy');cb();}catch(e){toast('复制失败，请长按手动复制');}
 document.body.removeChild(ta);
}
const IS_ANDROID=/Android/i.test(navigator.userAgent);
const IS_IOS=/iPad|iPhone|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
const IS_MOBILE=IS_ANDROID||IS_IOS||/Mobile/i.test(navigator.userAgent);
const IN_WECHAT=/MicroMessenger/i.test(navigator.userAgent);
function isStandaloneMode(){try{return window.matchMedia('(display-mode: standalone)').matches||window.navigator.standalone===true;}catch(e){return false;}}
let openGuideUrl='';
function closeOpenGuide(){document.getElementById('openGuide').classList.remove('show');}
function copyOpenUrl(){
 if(!openGuideUrl)return;
 const done=()=>toast('已复制岗位链接，请到手机浏览器粘贴打开');
 if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(openGuideUrl).then(done,()=>fallbackCopy(openGuideUrl,done));}
 else fallbackCopy(openGuideUrl,done);
}
function buildAppLink(src,href){
 let u;try{u=new URL(href,location.href);}catch(e){return '';}
 if(u.protocol!=='https:')return '';
 const host=u.hostname.toLowerCase();
 if(src==='BOSS直聘'){
  if((host!=='zhipin.com'&&!host.endsWith('.zhipin.com'))||!u.pathname.startsWith('/job_detail/'))return '';
  const page=u.href;
  if(IS_ANDROID)return 'intent://bosszhipin.app/openwith?type=newwebview&fullScreen=1&url='+encodeURIComponent(page)+'#Intent;scheme=bosszp;package=com.hpbr.bosszhipin;S.browser_fallback_url='+encodeURIComponent(page)+';end';
  return 'bosszp://bosszhipin.app/openwith?type=newwebview&fullScreen=1&url='+encodeURIComponent(page);
 }
 if(src==='智联招聘'){
  if(host!=='zhaopin.com'&&!host.endsWith('.zhaopin.com'))return '';
  const parts=u.pathname.split('/');
  const file=(parts[1]==='jobdetail'||parts[1]==='jobs')?parts[2]:'';
  if(!file.endsWith('.htm'))return '';
  const number=file.slice(0,-4);
  if(!number||!/^[A-Za-z0-9]+$/.test(number))return '';
  const applink='/position/native/positiondetail?number='+number;
  if(IS_ANDROID)return 'intent://app-cfg.zhaopin.com?applink='+encodeURIComponent(applink)+'#Intent;scheme=zpm;package=com.zhaopin.social;S.browser_fallback_url='+encodeURIComponent(u.href)+';end';
  return 'zpm://app-cfg.zhaopin.com?applink='+encodeURIComponent(applink);
 }
 return '';
}
function openExtLink(href,src){
 if(!href)return;
 if(IN_WECHAT){
  openGuideUrl=href;
  document.getElementById('guideWeb').href=href;
  document.getElementById('openGuide').classList.add('show');
  return;
 }
 const deep=buildAppLink(src||'',href);
 if(!deep){
  // 无法深链（桌面 / 非 BOSS 智联 / 链接未匹配）：独立 PWA 模式下用新窗口打开，避免当前窗口被带走回不来
  if(isStandaloneMode()){window.open(href,'_blank','noopener');}
  else window.location.href=href;
  return;
 }
 let done=false,timer=0;
 function cleanup(){done=true;clearTimeout(timer);document.removeEventListener('visibilitychange',onHide);window.removeEventListener('pagehide',onHide);}
 function onHide(){if(document.hidden||document.visibilityState==='hidden')cleanup();}
 document.addEventListener('visibilitychange',onHide);
 window.addEventListener('pagehide',onHide);
 timer=setTimeout(function(){
  if(done||document.hidden)return;
  cleanup();
  window.location.href=href;
 },1800);
 try{window.location.href=deep;}catch(err){cleanup();window.location.href=href;}
}
function openJobUrl(href,src){
 if(!href)return;
 if(!IS_MOBILE){try{window.open(href,'_blank','noopener');}catch(e){}return;}
 openExtLink(href,src||'');
}
function openJobApp(e){
 const t=e.target;
 if(!t||!t.closest)return;
 const a=t.closest('a.go, a.ap-link');
 if(!a||!IS_MOBILE)return;
 e.preventDefault();
 openJobUrl(a.href,a.dataset.src||'');
}
document.addEventListener('click',openJobApp);
function exportApply(){
 const clean={};Object.keys(APPLY).forEach(k=>{const r=APPLY[k];if(r&&ST[r.status]&&!r.deleted)clean[k]=r;});
 const sv={};Object.keys(SAVED).forEach(k=>{const r=SAVED[k];if(r&&typeof r==='object'&&!hasApply(k))sv[k]=r;});
 const data=JSON.stringify({version:2,exported_at:new Date().toISOString(),records:clean,saved:sv},null,2);
 const blob=new Blob([data],{type:'application/json'});
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);
 const d=new Date();a.download='投递记录-'+d.getFullYear()+String(d.getMonth()+1).padStart(2,'0')+String(d.getDate()).padStart(2,'0')+'.json';
 document.body.appendChild(a);a.click();document.body.removeChild(a);
 toast('已导出备份：'+Object.keys(clean).length+' 条投递 · '+Object.keys(sv).length+' 个待投');
}
function importApply(input){
 const f=input.files&&input.files[0];if(!f)return;
 const r=new FileReader();
 r.onload=()=>{
  try{
   const obj=JSON.parse(r.result)||{};const recs=obj.records||obj;
   let n=0,m=0;
   Object.keys(recs).forEach(k=>{if(recs[k]&&ST[recs[k].status]){APPLY[k]=Object.assign({},recs[k],{u:recs[k].u||Date.now(),deleted:0});n++;}});
   const sv=(obj.saved&&typeof obj.saved==='object'&&!Array.isArray(obj.saved))?obj.saved:{};
   Object.keys(sv).forEach(k=>{
    const s=sv[k];if(!s||typeof s!=='object')return;
    if(hasApply(k))return;   // 已有有效投递记录的岗位不进入待投清单
    const old=SAVED[k]||{};
    SAVED[k]={t:s.t||old.t||'',c:s.c||old.c||'',u2:s.u2||old.u2||'',src:s.src||old.src||'',sal:s.sal||old.sal||'',score:s.score||old.score||'',role:s.role||old.role||'',at:s.at||old.at||ymd(new Date())};
    m++;
   });
   saveSaved();saveApply();applyState();render();
   toast('已导入 '+n+' 条投递'+(m?' · '+m+' 个待投':''));
  }catch(e){toast('备份文件格式不对');}
  input.value='';
 };
 r.readAsText(f);
}
const FKEY='ty_filter_v1';
const FILTER={chips:new Set(),sort:'score',dir:-1};
let qTimer=0,qComposing=false;
function loadFilter(){
 try{
  const o=JSON.parse(localStorage.getItem(FKEY)||'null');if(!o||typeof o!=='object')return;
  const valid={};document.querySelectorAll('.chips .c[data-key]').forEach(b=>{valid[b.dataset.key]=1;});
  if(Array.isArray(o.chips))o.chips.forEach(k=>{if(valid[k])FILTER.chips.add(k);});
  if(['score','salary','pub','commute'].indexOf(o.sort)>=0){FILTER.sort=o.sort;FILTER.dir=(o.dir===1?1:-1);}
  if(typeof o.q==='string'&&o.q.trim()){const q=document.getElementById('q');if(q)q.value=o.q;}
 }catch(e){}
}
function saveFilter(){
 try{localStorage.setItem(FKEY,JSON.stringify({chips:Array.from(FILTER.chips),sort:FILTER.sort,dir:FILTER.dir,q:(document.getElementById('q').value||'')}));}catch(e){}
}
function chipTap(btn){
 if(btn.dataset.chip==='all'){FILTER.chips.clear();}
 else{
  const key=btn.dataset.key,facet=btn.dataset.facet;
  if(FILTER.chips.has(key))FILTER.chips.delete(key);
  else{
   if(facet==='applied'){Array.from(FILTER.chips).forEach(k=>{if(k.indexOf('applied:')===0)FILTER.chips.delete(k);});}
   FILTER.chips.add(key);
  }
 }
 syncChips();render();
}
function syncChips(){
 const none=FILTER.chips.size===0;
 document.querySelectorAll('.chips .c').forEach(b=>{
  if(b.dataset.chip==='all')b.classList.toggle('on',none);
  else b.classList.toggle('on',FILTER.chips.has(b.dataset.key));
 });
 document.querySelectorAll('.kpis .k[data-kpi]').forEach(b=>{
  if(b.dataset.kpi==='all')b.classList.remove('on');
  else b.classList.toggle('on',FILTER.chips.has(b.dataset.kpi));
 });
}
function kpiTap(el){
 const key=el.dataset.kpi;
 if(key==='all'){FILTER.chips.clear();const q=document.getElementById('q');if(q)q.value='';clearTimeout(qTimer);}
 else if(FILTER.chips.has(key))FILTER.chips.delete(key);
 else FILTER.chips.add(key);
 syncChips();render();
 try{document.querySelector('.sticky').scrollIntoView({behavior:'smooth',block:'start'});}catch(e){}
}
function clearAllFilter(){
 FILTER.chips.clear();
 const q=document.getElementById('q');if(q)q.value='';
 clearTimeout(qTimer);
 syncChips();render();
}
function sortTap(btn){
 const key=btn.dataset.sort;
 if(FILTER.sort===key)FILTER.dir=-FILTER.dir;
 else{FILTER.sort=key;FILTER.dir=-1;}
 syncSort();render();
}
function syncSort(){
 document.querySelectorAll('.seg-btn').forEach(b=>{
  const on=b.dataset.sort===FILTER.sort;
  b.classList.toggle('on',on);
  const ar=b.querySelector('.ar');
  if(ar)ar.textContent=on?(FILTER.dir<0?'↓':'↑'):'';
 });
}
function sortVal(c,k){
 if(k==='score')return +c.dataset.score;
 if(k==='salary')return +c.dataset.sal;
 if(k==='pub')return +c.dataset.pub;
 return +c.dataset.cm;
}
function matchCard(c){
 const id=c.dataset.id,marked=hasApply(id),s=FILTER.chips;
 if(!s.size)return !marked;
 if(s.has('saved:1')&&(marked||!isSaved(id)))return false;
 let applied=null,roles=[],srcs=[];
 s.forEach(k=>{
  if(k.indexOf('applied:')===0)applied=k.slice(8);
  else if(k.indexOf('role:')===0)roles.push(k.slice(5));
  else if(k.indexOf('source:')===0)srcs.push(k.slice(7));
 });
 if(applied==='todo'&&marked)return false;
 if(applied==='done'&&!marked)return false;
 if(roles.length&&roles.indexOf(c.dataset.role)<0)return false;
 if(srcs.length&&srcs.indexOf(c.dataset.source)<0)return false;
 if(s.has('flag:high')&&c.dataset.high!=='1')return false;
 if(s.has('flag:new')&&c.dataset.new!=='1')return false;
 if(s.has('flag:near')&&c.dataset.near!=='1')return false;
 return true;
}
function render(){
 const q=(document.getElementById('q').value||'').trim().toLowerCase();
 const list=document.getElementById('list');
 const cards=Array.prototype.slice.call(list.querySelectorAll('.card'));
 const shown=[];
 cards.forEach(c=>{
  let ok=matchCard(c);
  if(ok&&q)ok=(c.dataset.s||'').includes(q);
  c.style.display=ok?'':'none';
  if(ok)shown.push(c);
 });
 const key=FILTER.sort,dir=FILTER.dir;
 shown.sort((a,b)=>{
  if(key==='salary'){
   const ag=+a.dataset.salg,bg=+b.dataset.salg;
   if(ag!==bg)return ag-bg;
   if(ag===1)return +a.dataset.ord - +b.dataset.ord;
  }
  const av=sortVal(a,key),bv=sortVal(b,key);
  const aMiss=av<0||isNaN(av),bMiss=bv<0||isNaN(bv);
  if(aMiss&&bMiss)return +a.dataset.ord - +b.dataset.ord;
  if(aMiss)return 1;
  if(bMiss)return -1;
  if(av===bv)return +a.dataset.ord - +b.dataset.ord;
  return (av-bv)*dir;
 });
 shown.forEach(c=>list.appendChild(c));
 const total=cards.length;
 const rc=document.getElementById('resCount');if(rc)rc.textContent='显示 '+shown.length+' / '+total;
 const rcl=document.getElementById('resClear');if(rcl)rcl.style.display=shown.length<total?'':'none';
 document.getElementById('empty').style.display=shown.length?'none':'block';
 saveFilter();
}
function toggleAdv(el){
 const box=el.parentNode;
 const open=box.classList.toggle('open');
 el.setAttribute('aria-expanded',open?'true':'false');
 const tg=el.querySelector('.adv-tg');
 if(tg)tg.textContent=open?'收起':'全文';
}
(function(){
 const q=document.getElementById('q');if(!q)return;
 q.addEventListener('compositionstart',()=>{qComposing=true;});
 q.addEventListener('compositionend',()=>{qComposing=false;clearTimeout(qTimer);qTimer=setTimeout(render,150);});
 q.addEventListener('input',()=>{if(qComposing)return;clearTimeout(qTimer);qTimer=setTimeout(render,150);});
 q.addEventListener('keydown',e=>{if(e.key==='Enter'){clearTimeout(qTimer);render();q.blur();}});
})();
loadFilter();syncChips();syncSort();applyState();render();
function openDrawer(){document.getElementById('drawer').classList.add('show');document.getElementById('overlay').classList.add('show');document.getElementById('drawer').setAttribute('aria-hidden','false');document.body.style.overflow='hidden';}
function closeDrawer(){document.getElementById('drawer').classList.remove('show');document.getElementById('overlay').classList.remove('show');document.getElementById('drawer').setAttribute('aria-hidden','true');if(typeof syncLock==='function')syncLock();else if(!(typeof applyPanelOpen==='function'&&applyPanelOpen()))document.body.style.overflow='';}
function overlayTap(){
 if(document.getElementById('sheet').classList.contains('show')){closeSheet();return;}
 closeDrawer();
}
document.addEventListener('keydown',e=>{
 if(e.key!=='Escape')return;
 if(document.getElementById('followSheet').classList.contains('show')){closeFollow();return;}
 if(document.getElementById('greetSheet').classList.contains('show')){closeGreet();return;}
 if(document.getElementById('sheet').classList.contains('show')){closeSheet();return;}
 if(document.getElementById('openGuide').classList.contains('show')){closeOpenGuide();return;}
 if(typeof closeAuth==='function'&&document.getElementById('authMask').classList.contains('show')){closeAuth();return;}
 if(typeof applyPanelOpen==='function'&&applyPanelOpen()){closeApplyPanel();return;}
 if(document.getElementById('drawer').classList.contains('show'))closeDrawer();
});
let deferred=null;
const isStandalone=isStandaloneMode();
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();deferred=e;if(!isStandalone)document.getElementById('installBtn').style.display='inline-flex';});
function doInstall(){
 if(deferred){deferred.prompt();deferred.userChoice.then(()=>{deferred=null;document.getElementById('installBtn').style.display='none';});return;}
 if(isStandalone){alert('已作为 APP 安装，看板每天自动更新');return;}
 if(/iPad|iPhone|iPod/.test(navigator.userAgent)){alert('iPhone 安装方法：点 Safari 底部「分享」→「添加到主屏幕」');return;}
 alert('在 Chrome / Edge 菜单中选「安装应用」或「添加到主屏幕」即可');
}
document.getElementById('installBtn').onclick=doInstall;
if('serviceWorker' in navigator){window.addEventListener('load',()=>navigator.serviceWorker.register('sw.js').catch(()=>{}));}
""".replace("__GREET__", greet_json)
    apply_js = r"""/* ===== 我的投递面板：列出 APPLY 中所有有效记录，支持改状态 / 复制跟进话术 / 打开原职位 / 删除 ===== */
(function(){
 function escHtml(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
 var ORDER={interview:3,talked:2,applied:1,closed:0};
 var curTab='records';
 function savedList(){
  var out=[],idx={},i=0;
  Object.keys(SAVED||{}).forEach(function(id){idx[id]=i++;});
  Object.keys(SAVED||{}).forEach(function(id){
   var s=SAVED[id];if(!s||typeof s!=='object')return;
   if(typeof hasApply==='function'&&hasApply(id))return;
   var c=cardOf(id),t=s.t||(c&&c.dataset.title)||'';
   if(!t&&typeof GREET!=='undefined'&&GREET[id]){var m=/「([^」]+)」/.exec(GREET[id]);if(m)t=m[1];}
   out.push({id:id,t:t,c:s.c||(c&&c.dataset.company)||'',u2:s.u2||(c&&c.dataset.url)||'',src:s.src||(c&&c.dataset.source)||'',sal:s.sal||'',score:s.score||(c&&c.dataset.score)||'',role:s.role||(c&&c.dataset.role)||'',at:s.at||'',_i:idx[id]});
  });
  out.sort(function(a,b){return String(b.at||'').localeCompare(String(a.at||''))||(b._i-a._i);});
  return out;
 }
 function savedHtml(s){
  var id=escHtml(s.id),title=s.t||'岗位信息未缓存';
  var co=[s.c,s.src].filter(Boolean).join(' · ');
  var salTxt=String(s.sal||'').trim(),sc=String(s.score||'').trim();
  var c=cardOf(s.id),cm='';
  if(c){var ce=c.querySelector('.commute');if(ce)cm=(ce.textContent||'').replace('📍','').trim();}
  var tags='';
  if(s.role)tags+='<span class="ap-tag">'+escHtml(s.role)+'</span>';
  if(cm)tags+='<span class="ap-tag cm">📍 '+escHtml(cm)+'</span>';
  var salRow='';
  if(salTxt||sc)salRow='<div class="ap-sal">'+(salTxt?'<span>'+escHtml(salTxt)+'</span>':'')+(sc?'<span class="ap-sc">匹配 '+escHtml(sc)+'</span>':'')+'</div>';
  return '<div class="ap-item sv-item" data-id="'+id+'">'
   +'<div class="ap-top"><div class="ap-ttl">'+escHtml(title)+'</div><span class="ap-badge sv">待投</span></div>'
   +(co?'<div class="ap-co">'+escHtml(co)+'</div>':'')
   +salRow
   +'<div class="ap-meta"><span>收藏于 '+escHtml(s.at||'日期未知')+'</span></div>'
   +(tags?'<div class="ap-tagrow">'+tags+'</div>':'')
   +'<div class="ap-btns">'
    +'<button type="button" class="ap-btn" data-act="follow" data-id="'+id+'">🔁 跟进话术</button>'
    +(s.u2?'<a class="ap-btn link ap-link" href="'+escHtml(s.u2)+'" target="_blank" rel="noopener" data-src="'+escHtml(s.src||'')+'">查看原职位 ↗</a>':'<span class="ap-btn dis">原职位未缓存</span>')
    +'<button type="button" class="ap-btn svapply" data-act="savedApply" data-id="'+id+'">✅ 标记已投递</button>'
    +'<button type="button" class="ap-btn danger" style="grid-column:1/-1" data-act="savedDel" data-id="'+id+'">移除</button>'
   +'</div></div>';
 }
 function syncTabs(){
  var saved=savedList();
  document.querySelectorAll('.ap-tab').forEach(function(b){var on=b.dataset.tab===curTab;b.classList.toggle('on',on);b.setAttribute('aria-selected',on?'true':'false');});
  var sn=document.getElementById('apSavedN');if(sn)sn.textContent=saved.length;
  return saved;
 }
 window.applyTabTap=function(tab){
  curTab=tab==='saved'?'saved':'records';
  renderApplyList();
  var b=document.getElementById('applyBody');if(b)b.scrollTop=0;
 };
 function recTitle(id,r,c){
  var t=(r&&r.t)||(c&&c.dataset.title)||'';
  if(!t&&typeof GREET!=='undefined'&&GREET[id]){var m=/「([^」]+)」/.exec(GREET[id]);if(m)t=m[1];}
  return t;
 }
 function recordList(){
  var out=[];
  Object.keys(APPLY).forEach(function(id){
   var r=APPLY[id];if(!r||!ST[r.status]||r.deleted)return;
   var c=cardOf(id);
   out.push({
    id:id,status:r.status,at:r.at||'',note:r.note||'',u:Number(r.u)||Number(r.upd)||0,
    title:recTitle(id,r,c),
    company:(r.c)||(c&&c.dataset.company)||'',
    url:(r.u2)||(c&&c.dataset.url)||'',
    src:(r.src)||(c&&c.dataset.source)||''
   });
  });
  out.sort(function(a,b){return (ORDER[b.status]-ORDER[a.status])||(b.u-a.u)||String(b.at).localeCompare(String(a.at));});
  return out;
 }
 function isDue(it){
  if(it.status!=='applied'&&it.status!=='talked')return false;
  var d=daysSince(it.at);
  return d!==null&&d>=3;
 }
 function itemHtml(it){
  var st=ST[it.status],days=daysSince(it.at),id=escHtml(it.id);
  var title=it.title||'岗位已下线/信息未缓存';
  var dayTxt=days===null?'':(days<=0?'今天投递':'已投 '+days+' 天');
  var co=[it.company,it.src].filter(Boolean).join(' · ');
  return '<div class="ap-item" data-id="'+id+'">'
   +'<div class="ap-top"><div class="ap-ttl">'+escHtml(title)+'</div><span class="ap-badge '+st.c+'">'+escHtml(st.t)+'</span></div>'
   +(co?'<div class="ap-co">'+escHtml(co)+'</div>':'')
   +'<div class="ap-meta">'
    +(it.at?'<span>投于 '+escHtml(shortAt(it.at))+'</span>':'<span>投递日期未知</span>')
    +(dayTxt?'<span>'+dayTxt+'</span>':'')
    +(isDue(it)?'<span class="ap-due">⏰ 该跟进了</span>':'')
   +'</div>'
   +(it.note?'<div class="ap-note">📝 '+escHtml(it.note)+'</div>':'')
   +'<div class="ap-btns">'
    +'<button type="button" class="ap-btn" data-act="edit" data-id="'+id+'">改状态</button>'
    +(it.status==='closed'?'':('<button type="button" class="ap-btn" data-act="copy" data-id="'+id+'">🔁 跟进话术</button>'))
    +(it.url?'<a class="ap-btn link ap-link" href="'+escHtml(it.url)+'" target="_blank" rel="noopener" data-src="'+escHtml(it.src)+'">打开原职位 ↗</a>':'<span class="ap-btn dis">原职位未缓存</span>')
    +'<button type="button" class="ap-btn danger" data-act="del" data-id="'+id+'">删除标记</button>'
   +'</div></div>';
 }
 window.renderApplyList=function(){
  var body=document.getElementById('applyBody');if(!body)return;
  var items=recordList();
  var saved=syncTabs();
  var due=items.filter(isDue).length;
  var sub=document.getElementById('apSub');
  if(sub)sub.textContent='共 '+items.length+' 条投递'+((curTab==='records'&&due)?' · '+due+' 条该跟进':'')+' · '+saved.length+' 个待投';
  var rn=document.getElementById('apRecN');if(rn)rn.textContent=items.length;
  var cs=document.getElementById('cntSaved');if(cs)cs.textContent=saved.length;
  if(curTab==='saved'){
   if(!saved.length){body.innerHTML='<div class="ap-empty">待投清单是空的<br>在职位卡片上点「☆ 收藏」，想投但还没投的岗位会先收在这里<br>已收藏岗位标记投递后会自动移出</div>';return;}
   body.innerHTML=saved.map(savedHtml).join('');return;
  }
  if(!items.length){body.innerHTML='<div class="ap-empty">还没有投递记录<br>在职位卡片上点「📌 标记投递」，标记过的岗位都会汇总到这里</div>';return;}
  body.innerHTML=items.map(itemHtml).join('');
 };
 window.applyPanelOpen=function(){var d=document.getElementById('applyDrawer');return !!(d&&d.classList.contains('show'));};
 window.openApplyPanel=function(){
  renderApplyList();
  var d=document.getElementById('applyDrawer'),m=document.getElementById('applyMask');
  d.classList.add('show');d.setAttribute('aria-hidden','false');m.classList.add('show');
  document.body.style.overflow='hidden';
  var b=document.getElementById('applyBody');if(b)b.scrollTop=0;
 };
 window.closeApplyPanel=function(){
  var d=document.getElementById('applyDrawer'),m=document.getElementById('applyMask');
  d.classList.remove('show');d.setAttribute('aria-hidden','true');m.classList.remove('show');
  var drawerOpen=document.getElementById('drawer').classList.contains('show');
  var sheetOpen=document.getElementById('sheet').classList.contains('show');
  if(!drawerOpen&&!sheetOpen)document.getElementById('overlay').classList.remove('show');
  if(typeof syncLock==='function')syncLock();
  else if(!drawerOpen&&!sheetOpen)document.body.style.overflow='';
 };
 window.applyMaskTap=function(){
  if(document.getElementById('sheet').classList.contains('show')){closeSheet();return;}
  closeApplyPanel();
 };
 function followText(id){
  var it=null;recordList().forEach(function(x){if(x.id===id)it=x;});
  var title=(it&&it.title)||'该岗位';
  return '您好，之前和您沟通过「'+title+'」这个岗位，想再确认下是否还在招，期待您的回复～';
 }
 window.applyCopyFollow=function(id){
  if(typeof openFollow==='function')openFollow(id);
 };
 window.applyDelete=function(id){
  var r=APPLY[id];if(!r)return;
  var keep={};['t','c','u2','src'].forEach(function(k){if(r[k])keep[k]=r[k];});
  APPLY[id]=Object.assign(keep,{status:'',at:'',note:'',u:Date.now(),upd:Date.now(),deleted:1});
  saveApply();applyState();render();
  toast('已删除该投递标记');
 };
 var bodyEl=document.getElementById('applyBody');
 if(bodyEl)bodyEl.addEventListener('click',function(e){
  var b=e.target&&e.target.closest?e.target.closest('[data-act]'):null;if(!b)return;
  var id=b.dataset.id,act=b.dataset.act;
  if(act==='edit')openSheet(id);
  else if(act==='copy'||act==='follow'){if(typeof openFollow==='function')openFollow(id,!!SAVED[id]);}
  else if(act==='del')applyDelete(id);
  else if(act==='savedApply'){if(typeof markSavedApplied==='function')markSavedApplied(id);}
  else if(act==='savedDel'){if(typeof removeSaved==='function')removeSaved(id);}
 });
})();
"""
    script_css = r"""/* ===== 打招呼语 / 跟进话术 Sheet（iOS 风格，层级高于抽屉） ===== */
.gs-mask{z-index:40}.fs-mask{z-index:42}.gs-sheet{z-index:41}.fs-sheet{z-index:43}
.toast{z-index:60}.guide-mask{z-index:55}
.gs-sheet,.fs-sheet{max-height:88vh;overflow-y:auto;-webkit-overflow-scrolling:touch;overscroll-behavior:contain}
.gs-head{display:flex;align-items:center;justify-content:space-between;gap:8px}
.gs-x{border:1px solid var(--line);background:#F4F8F8;color:#5B7075;border-radius:50%;width:36px;height:36px;font-size:15px;line-height:1;cursor:pointer;flex:0 0 auto;font-family:inherit}
.gs-job,.fs-job{background:linear-gradient(180deg,#F7FBFC,#F1F8F9);border:1px solid #E2EFF0;border-radius:14px;padding:10px 12px;margin-top:8px}
.js-top{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.js-top b{min-width:0;font-size:13.5px;font-weight:800;color:var(--ink);line-height:1.45;word-break:break-word}
.js-sal{font-size:14px;font-weight:800;color:var(--sal);white-space:nowrap;flex:0 0 auto}
.js-meta{font-size:11px;color:#5F7479;margin-top:3px;line-height:1.55;word-break:break-word}
.js-pills{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px}
.js-pills .pill{font-size:10px;padding:2px 8px}
.gs-rec,.fs-rec{font-size:11.5px;line-height:1.6;color:#4A656B;background:rgba(15,181,178,.07);border-radius:10px;padding:7px 10px;margin-top:8px}
.lnk{border:0;background:none;color:#008E8C;font-weight:800;font-size:11.5px;cursor:pointer;padding:0 2px;text-decoration:underline;text-underline-offset:2px;min-height:36px;line-height:1.4;font-family:inherit}
.gs-chips,.fs-nodes{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.vchip{flex:0 0 auto;border:1px solid #DDE8EA;background:#F8FBFC;color:#33505A;border-radius:999px;padding:7px 11px;font-size:12px;font-weight:700;cursor:pointer;line-height:1.35;white-space:nowrap;display:inline-flex;align-items:center;gap:4px;min-height:36px;font-family:inherit}
.vchip i{font-style:normal;font-size:9.5px;font-weight:800;color:#C88A12}
.vchip.on{background:linear-gradient(180deg,#0BC3C0,#04A9A6);border-color:transparent;color:#fff;box-shadow:0 6px 12px -7px rgba(4,169,166,.85)}
.vchip.on i{color:#FFE28A}
.vchip.dash{border-style:dashed}
.gs-tools{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.gs-mini{border:1px solid rgba(15,181,178,.28);background:rgba(255,255,255,.8);color:#087F7E;border-radius:10px;padding:7px 11px;font-size:12px;font-weight:700;min-height:36px;cursor:pointer;font-family:inherit}
.gs-mini:active{background:rgba(15,181,178,.12)}
.pv-head{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:10.5px;font-weight:800;color:#6A7E83;letter-spacing:.04em;margin-top:10px}
.badge-cnt{font-size:11.5px;font-weight:800;border-radius:999px;padding:2px 9px;white-space:nowrap;line-height:1.6}
.badge-cnt.ok{background:#E4F7EF;color:#0D7659}
.badge-cnt.warn{background:#FFF0D9;color:#A65205}
.badge-cnt.short{background:#EAF1FB;color:#2B57A3}
.pv-text{margin-top:6px;font-size:14px;line-height:1.8;color:#1D3339;word-break:break-word;background:#FAFEFE;border:1px solid #E6F0F1;border-radius:12px;padding:10px 12px;max-height:210px;overflow-y:auto}
mark.fx{background:transparent;color:#00716F;font-weight:800;border-bottom:2px solid #8CE0DE;padding:0 1px}
.var{background:#FFF1CF;color:#8E5203;border-radius:5px;padding:0 3px;font-weight:800;font-size:.92em;white-space:nowrap}
.pv-edit{width:100%;margin-top:6px;border:1px solid #BFE3E2;border-radius:12px;padding:10px 12px;font-size:14px;line-height:1.8;color:#1D3339;font-family:inherit;outline:none;resize:vertical;min-height:150px;background:#FAFEFE}
.pv-edit:focus{border-color:var(--brand)}
.gs-note{font-size:11px;color:#B45309;margin-top:6px;line-height:1.5}
.gs-note:empty{display:none}
.pv-foot{display:flex;justify-content:space-between;align-items:center;gap:6px 10px;flex-wrap:wrap;margin-top:8px;padding-top:7px;border-top:1px dashed #E3EDEE;font-size:10.5px;color:#84969A;line-height:1.55}
.gs-actions{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px}
.gs-primary,.gs-second{min-height:44px;border-radius:12px;font-size:13px;font-weight:800;cursor:pointer;font-family:inherit;padding:9px 6px;line-height:1.3}
.gs-primary{background:linear-gradient(180deg,#1AC4C0,#05A8A6);color:#fff;border:0;box-shadow:0 4px 12px rgba(5,168,166,.22)}
.gs-second{background:rgba(15,181,178,.08);color:#087F7E;border:1px solid rgba(15,181,178,.28)}
.gs-primary:active,.gs-second:active{transform:scale(.98)}
.gs-stats{font-size:10.5px;color:#84969A;margin-top:8px;text-align:center}
.fs-seg{display:grid;grid-template-columns:1fr 1fr;gap:4px;background:#EEF4F5;border-radius:11px;padding:3px;margin-top:10px}
.fs-seg button{border:0;background:transparent;border-radius:9px;padding:8px 4px;font-size:12.5px;font-weight:700;color:#5A7076;cursor:pointer;min-height:36px;line-height:1.3;font-family:inherit}
.fs-seg button.on{background:#fff;color:#077C79;box-shadow:0 2px 8px rgba(20,70,75,.12)}
.fs-tips{margin-top:8px;display:flex;flex-direction:column;gap:5px}
.t-when,.t-no{font-size:10.5px;line-height:1.55;border-radius:9px;padding:6px 9px;color:#4F6A6E}
.t-when{background:#EFFAF9;border:1px solid #D5EFEE}
.t-no{background:#FFF5EF;border:1px solid #F8DDD0}
.t-when b{color:#077C79}.t-no b{color:#B5410C}
.fs-fills-box{margin-top:8px;border:1px solid var(--line);border-radius:10px;background:#FAFEFE;padding:0 10px}
.fs-fills-box summary{font-size:11.5px;font-weight:700;color:#087F7E;min-height:36px;display:flex;align-items:center;cursor:pointer;list-style:none}
.fs-fills-box summary::-webkit-details-marker{display:none}
.fs-fills-box summary::before{content:"▸";margin-right:6px;font-size:11px}
.fs-fills-box[open] summary::before{content:"▾"}
.fs-fills{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;padding-bottom:8px}
.fs-fill label{display:block;font-size:10.5px;font-weight:700;color:#5F7479;margin-bottom:2px}
.fs-fill input{width:100%;border:1px solid var(--line);border-radius:9px;padding:7px 9px;font-size:12px;min-height:36px;background:#FAFEFE;outline:none;font-family:inherit}
.fs-fill input:focus{border-color:var(--brand)}
.fs-extra{margin-top:8px;background:#F0FBF7;border:1px solid #CDEEE3;border-radius:11px;padding:8px 10px}
.fs-extra .fs-extra-h{font-size:11px;font-weight:800;color:#077C79;margin-bottom:4px}
.fs-extra .fs-extra-t{font-size:12px;line-height:1.7;color:#1D3339;word-break:break-word}
.fs-extra button{margin-top:6px}
.ap-foot-stats{font-size:10.5px;color:#7A8A90;margin-top:5px;line-height:1.5}
@media(max-width:340px){
 .gs-actions{grid-template-columns:1fr}
 .vchip{padding:6px 9px;font-size:11.5px}
 .fs-fills{grid-template-columns:1fr}
}
"""
    script_js = r"""/* ===== 打招呼语 / 跟进话术多版本 Sheet（本机偏好与统计，不进云端） ===== */
(function(){
 var PREF_KEY='ty_greet_pref_v1',USED_KEY='ty_greet_used_v1',STAT_KEY='ty_greet_stats_v1';
 function mapGet(k){var o=null;try{o=JSON.parse(localStorage.getItem(k)||'null');}catch(e){o=null;}return (o&&typeof o==='object'&&!Array.isArray(o))?o:{};}
 function mapSet(k,o){try{localStorage.setItem(k,JSON.stringify(o));}catch(e){}}
 function prefGet(){var v='';try{v=localStorage.getItem(PREF_KEY)||'';}catch(e){return '';}
  if(v.charAt(0)==='"'){try{v=JSON.parse(v)||'';}catch(e){v=v.replace(/^"|"$/g,'');}}
  return VKEYS.indexOf(v)>=0?v:'';}
 function prefSet(v){try{localStorage.setItem(PREF_KEY,v);}catch(e){}}
 var USED=mapGet(USED_KEY),STATS=mapGet(STAT_KEY),REPLIED=mapGet('ty_greet_reply_v1');
 function statOf(v){var s=STATS[v];if(!s||typeof s!=='object')s={用过:0,收到回复:0,u:0,r:0};
  s.用过=Number(s.用过)||0;s.收到回复=Number(s.收到回复)||0;s.u=s.用过;s.r=s.收到回复;STATS[v]=s;return s;}
 function statLine(v){var s=statOf(v);return '本机：'+verName(v)+' 用过 '+s.用过+' 次 · 收到回复 '+s.收到回复+' 次';}
 function bumpUse(id,v){var s=statOf(v);s.用过++;s.u=s.用过;USED[id]=v;mapSet(USED_KEY,USED);mapSet(STAT_KEY,STATS);renderStatLines();}
 window.greetReplyBump=function(id){
  var v=USED[id];if(!v||VKEYS.indexOf(v)<0||REPLIED[id])return;
  REPLIED[id]=1;mapSet('ty_greet_reply_v1',REPLIED);
  var s=statOf(v);s.收到回复++;s.r=s.收到回复;mapSet(STAT_KEY,STATS);renderStatLines();
 };
 function shortCo(s){
  var raw=String(s||'').trim();
  var t=raw.replace(/^(太原市|太原|山西)/,'').replace(/^(小店区|万柏林区|迎泽区|杏花岭区|尖草坪区|晋源区|清徐县|阳曲县|娄烦县|古交市|小店|万柏林|迎泽|杏花岭|尖草坪|晋源)/,'');
  t=t.replace(/(教育科技有限公司|科技有限公司|文化传播有限公司|有限责任公司|有限公司)$/,'').replace(/(教育科技|文化传播)$/,'').trim();
  return t||raw||'贵司';
 }
 function snapTitle(id){
  var c=cardOf(id),r=APPLY[id]||{},s=SAVED[id]||{};
  var t=(c&&c.dataset.title)||r.t||s.t||'';
  if(!t&&GREET[id]){var m=/「([^」]+)」/.exec(GREET[id]);if(m)t=m[1];}
  return t||'该岗位';
 }
 function greetJobOf(id){
  var c=cardOf(id),r=APPLY[id]||{},s=SAVED[id]||{};
  var tags=[];if(c&&c.dataset.tags)tags=c.dataset.tags.split(',').filter(Boolean);
  var se=c&&c.querySelector('.sal');
  var company=(c&&c.dataset.company)||r.c||s.c||'';
  return {id:id,title:snapTitle(id),company:company,co:shortCo(company),
   url:(c&&c.dataset.url)||r.u2||s.u2||'',src:(c&&c.dataset.source)||r.src||s.src||'',
   tags:tags,role:(c&&c.dataset.role)||s.role||(/班主任|学管|督导|教务|助教|教学管理|学习管理/.test(snapTitle(id))?'督导/学管':'英语教师'),
   salary:se?se.textContent.trim():(s.sal||''),score:(c&&c.dataset.score)||s.score||'',
   district:(c&&c.dataset.district)||'',commute:(c&&c.dataset.commute)||'',resume:(c&&c.dataset.resume)||''};
 }
 function followRecOf(id,isSaved){
  var c=cardOf(id),r=APPLY[id]||{},s=SAVED[id]||{};
  var tags=[];if(c&&c.dataset.tags)tags=c.dataset.tags.split(',').filter(Boolean);
  var title=snapTitle(id);
  return {id:id,status:isSaved?'saved':(r.status||''),at:isSaved?(s.at||''):(r.at||''),note:isSaved?'':(r.note||''),
   title:title,company:(c&&c.dataset.company)||r.c||s.c||'',url:(c&&c.dataset.url)||r.u2||s.u2||'',
   src:(c&&c.dataset.source)||r.src||s.src||'',district:(c&&c.dataset.district)||'',commute:(c&&c.dataset.commute)||'',
   role:(c&&c.dataset.role)||s.role||(/班主任|学管|督导|教务|助教|教学管理|学习管理/.test(title)?'督导/学管':'英语教师'),
   tags:tags,score:(c&&c.dataset.score)||s.score||''};
 }
 function syncLock(){
  var ids=['overlay','applyMask','greetMask','followMask'];
  var open=ids.some(function(id){var e=document.getElementById(id);return e&&e.classList.contains('show');});
  document.body.style.overflow=open?'hidden':'';
 }
 window.syncLock=syncLock;
 function renderStatLines(){
  var g=document.getElementById('gsStats');if(g)g.textContent=statLine(G.ver||prefGet()||'steady');
  var a=document.getElementById('apFootStats');if(a)a.textContent=statLine(prefGet()||'steady');
 }
 var G={open:false,id:null,ver:'steady',rec:'steady',custom:false,edited:null};
 var F={open:false,id:null,node:'f1',recNode:null,variant:'simple',fills:{},isSaved:false};
 function greetText(){
  var job=greetJobOf(G.id),g=greetFor(job,G.ver);
  if(G.edited!==null)return {plain:G.edited,marked:marked(G.edited),dir:g.dir,job:job};
  return {plain:g.plain,marked:g.marked,dir:g.dir,job:job};
 }
 function renderGreet(){
  var job=greetJobOf(G.id),rec=pickRec(job),cur=greetText(),n=cnt(cur.plain),b=countBadge(n,G.ver==='short'?'short':'main');
  document.getElementById('gsJob').innerHTML=
   '<div class="js-top"><b>'+esc(job.title)+'</b><span class="js-sal">'+esc(job.salary||'薪资未公开')+'</span></div>'+
   '<div class="js-meta">'+esc(job.company||'公司未缓存')+' · '+esc([job.district,job.commute].filter(Boolean).join(' · ')||'区域详见原职位')+'</div>'+
   '<div class="js-pills"><span class="pill role">投 '+esc(job.resume||'英语教师')+'版</span><span class="pill resume">匹配 '+esc(job.score)+' 分</span>'+(job.src?'<span class="pill zl">'+esc(job.src)+'</span>':'')+'</div>';
  document.getElementById('gsRec').innerHTML=(G.ver===rec.v
   ? '🌟 <b>本岗位推荐「'+esc(verName(rec.v))+'」</b>：'+esc(rec.why)
   : '🧠 已记住你选的「'+esc(verName(G.ver))+'」 · 本岗位推荐「'+esc(verName(rec.v))+'」 <button type="button" class="lnk" onclick="useGreetRec()">改用推荐版</button>');
  document.getElementById('gsChips').innerHTML=VKEYS.map(function(k){
   var tag=k===rec.v?'★ 推荐':(k==='short'?'≤30字':'');
   return '<button type="button" class="vchip'+(k===G.ver?' on':'')+(k==='short'?' dash':'')+'" onclick="chooseGreetVer(\''+k+'\')">'+esc(verName(k))+(tag?'<i>'+tag+'</i>':'')+'</button>';
  }).join('');
  document.getElementById('gsCustomBtn').textContent=G.custom?'✓ 完成编辑':'✎ 自定义';
  var rs=document.getElementById('gsRestoreBtn');rs.hidden=(G.edited===null);rs.style.display=(G.edited===null?'none':'inline-flex');
  document.getElementById('gsPvLabel').textContent='话术预览 · '+verName(G.ver);
  var c=document.getElementById('gsCount');c.className='badge-cnt '+b.cls;c.textContent=b.txt;
  var textEl=document.getElementById('gsText'),ed=document.getElementById('gsEdit');
  if(G.custom){textEl.style.display='none';ed.hidden=false;ed.style.display='block';if(ed.value!==cur.plain&&document.activeElement!==ed)ed.value=cur.plain;}
  else{textEl.style.display='block';textEl.innerHTML=cur.marked;ed.hidden=true;ed.style.display='none';}
  var note='';
  if(G.custom)note='✎ 编辑中：仅本次生效，不保存、不进统计；关闭即弃。';
  else if(G.ver==='short'&&n>30)note='当前 '+n+' 字，超过短版 30 字——可只写岗位名主干（如「教务班主任」）。';
  else if(n>120)note='当前 '+n+' 字，超过 120 字，建议删掉括号备注或一句修饰；也可点「✎ 自定义」自行精简。';
  else if(/\{[^{}]+\}/.test(cur.plain))note='还有 {…} 占位符未替换，发送前请确认。';
  document.getElementById('gsNote').textContent=note;
  var dirTxt=cur.dir==='both'?'通用':(cur.dir==='sup'?'学管方向':(cur.dir==='wechat'?'微信第一句':'教师方向'));
  document.getElementById('gsFoot').textContent=G.custom?'✎ 自定义中 · 仅本次生效，关闭即弃，不保存、不进统计':'模板：'+verName(G.ver)+'（'+dirTxt+'）· 已替换：岗位名、公司简称';
  document.getElementById('gsCopyOpen').textContent=job.url?'📋 复制并打开原职位':'📋 复制话术（原职位未缓存）';
  renderStatLines();
 }
 window.openGreet=function(id){
  if(!id)return;
  var job=greetJobOf(id),rec=pickRec(job),p=prefGet();
  G.open=true;G.id=id;G.rec=rec.v;G.ver=p||rec.v;G.custom=false;G.edited=null;
  renderGreet();
  var sh=document.getElementById('greetSheet'),m=document.getElementById('greetMask');
  sh.classList.add('show');sh.setAttribute('aria-hidden','false');m.classList.add('show');syncLock();
 };
 window.closeGreet=function(){
  G.open=false;G.custom=false;G.edited=null;
  var sh=document.getElementById('greetSheet'),m=document.getElementById('greetMask');
  sh.classList.remove('show');sh.setAttribute('aria-hidden','true');m.classList.remove('show');syncLock();
 };
 window.greetMaskTap=function(){closeGreet();};
 window.closeGreetTop=function(){if(G.open)closeGreet();if(F.open)closeFollow();};
 window.chooseGreetVer=function(k){
  if(VKEYS.indexOf(k)<0)return;
  G.ver=k;G.custom=false;G.edited=null;prefSet(k);renderGreet();
 };
 window.useGreetRec=function(){chooseGreetVer(G.rec);toast('已切到本岗位推荐：'+verName(G.rec));};
 window.nextGreetVer=function(){chooseGreetVer(VKEYS[(VKEYS.indexOf(G.ver)+1)%VKEYS.length]);};
 window.toggleGreetCustom=function(){
  G.custom=!G.custom;
  renderGreet();
  if(G.custom){var ed=document.getElementById('gsEdit');setTimeout(function(){try{ed.focus();ed.setSelectionRange(ed.value.length,ed.value.length);}catch(e){}},30);}
 };
 window.onEditGreet=function(val){
  G.edited=val;
  var b=countBadge(cnt(val),G.ver==='short'?'short':'main'),c=document.getElementById('gsCount');
  c.className='badge-cnt '+b.cls;c.textContent=b.txt;
  var rs=document.getElementById('gsRestoreBtn');rs.hidden=false;rs.style.display='inline-flex';
  var note=document.getElementById('gsNote');note.textContent='✎ 编辑中：仅本次生效，不保存、不进统计；关闭即弃。';
 };
 window.restoreGreet=function(){G.edited=null;G.custom=false;renderGreet();toast('已恢复模板成稿');};
 window.greetCopyOnly=function(){
  var cur=greetText(),job=cur.job;
  copyText(cur.plain,'已复制「'+verName(G.ver)+'」，去 BOSS / 智联粘贴发送',function(){bumpUse(job.id,G.ver);});
 };
 window.greetCopyOpen=function(){
  var cur=greetText(),job=cur.job;
  copyText(cur.plain,'已复制「'+verName(G.ver)+'」，'+(job.url?'正在打开原职位…':'去招聘平台粘贴发送'),function(){
   bumpUse(job.id,G.ver);
   if(job.url)openJobUrl(job.url,job.src);
  });
 };
 function pickFollowNode(rec){
  var note=String(rec.note||'');
  if(/发简历/.test(note))return 'f7';
  if(rec.status==='saved')return 'f6';
  if(rec.status==='applied'){var d=daysSince(rec.at);return (d!==null&&d>=3)?'f1':null;}
  if(rec.status==='talked')return /再看看|等通知|考虑/.test(note)?'f3':'f2';
  if(rec.status==='interview')return /面完|面试完|等通知/.test(note)?'f5':'f4';
  return null;
 }
 function followFills(rec){
  var m={'岗位名':rec.title,'公司':shortCo(rec.company),'区域':rec.district||((rec.commute||'').match(/（([^）]+)）/)?RegExp.$1:'')||'',
   '版本名':'','关键词1':'','关键词2':'','另一方向':'','另一版本名':''};
  if(rec.role==='督导/学管'){
   m['版本名']='英语督导学管师版';m['关键词1']='打卡督促与家长回访';m['关键词2']='学情台账';m['另一方向']='教学';m['另一版本名']='英语教师版';
  }else{
   m['版本名']='英语教师版';m['关键词1']='初中英语1对1提分';m['关键词2']='试听授课';m['另一方向']='督学 / 学管';m['另一版本名']='英语督导学管师版';
  }
  Object.keys(F.fills).forEach(function(k){if(F.fills[k])m[k]=F.fills[k];});
  return m;
 }
 function currentFollow(){
  var rec=followRecOf(F.id,F.isSaved),n=nodeOf(F.node),tpl=n[F.variant]||n.simple,filled=fill(tpl,followFills(rec));
  return {plain:plainOf(filled),marked:marked(filled),node:n,rec:rec};
 }
 function extraPlain(){
  var n=nodeOf(F.node);if(!n.extra)return '';
  return plainOf(fill(n.extra,followFills(followRecOf(F.id,F.isSaved))));
 }
 function renderFollow(){
  var rec=followRecOf(F.id,F.isSaved),n=nodeOf(F.node),cur=currentFollow(),c=countBadge(cnt(cur.plain),'main');
  if(F.node==='f6'&&cnt(cur.plain)<60)c={cls:'short',txt:cnt(cur.plain)+' 字 · 短句'};
  if(F.node==='f4'&&F.variant==='extra')c={cls:'ok',txt:cnt(cur.plain)+' 字 · 短句'};
  var st=rec.status==='saved'?'待投 · 收藏':(ST[rec.status]?ST[rec.status].t:'已投递');
  var days=daysSince(rec.at);
  document.getElementById('fsJob').innerHTML=
   '<div class="js-top"><b>'+esc(rec.title)+'</b><span class="js-sal">'+esc(rec.score?'匹配 '+rec.score+' 分':'')+'</span></div>'+
   '<div class="js-meta">'+esc(rec.company||'公司未缓存')+' · '+esc([rec.district,rec.src].filter(Boolean).join(' · '))+'</div>'+
   '<div class="js-pills"><span class="pill role">'+esc(st)+'</span>'+
   (rec.at?'<span class="pill resume">'+(rec.status==='saved'?'收藏于 ':'投于 ')+esc(shortAt(rec.at))+(days!==null?' · 已 '+days+' 天':'')+'</span>':'')+
   (rec.note?'<span class="pill zl">📝 '+esc(rec.note)+'</span>':'')+'</div>';
  var rEl=document.getElementById('fsRec');
  if(F.recNode){var rn=nodeOf(F.recNode);
   rEl.innerHTML='🌟 按状态与备注推荐：'+esc(rn.no+' '+rn.name)+' <button type="button" class="lnk" onclick="chooseFollowNode(\''+F.recNode+'\')">回到推荐节点</button>';
  }else if(rec.status==='applied'){
   rEl.innerHTML='⏳ 先等 2–3 个工作日，暂不推荐跟进；仍可在下方手动选节点。';
  }else{rEl.innerHTML='可手动选择跟进节点。';}
  document.getElementById('fsNodes').innerHTML=NODES.map(function(x){
   return '<button type="button" class="vchip'+(x.k===F.node?' on':'')+'" onclick="chooseFollowNode(\''+x.k+'\')">'+x.no+' '+esc(x.chip)+(x.k===F.recNode?'<i>★</i>':'')+'</button>';
  }).join('');
  document.getElementById('fsSegS').classList.toggle('on',F.variant==='simple');
  document.getElementById('fsSegA').classList.toggle('on',F.variant==='active');
  var tips='<div class="t-when"><b>⏱ 时机：</b>'+esc(n.when)+'</div><div class="t-no"><b>🚫 禁忌：</b>'+esc(n.forbid)+'</div>';
  if(n.extra)tips+='<div class="t-when"><b>📎 附 · 临行提醒（面试前一天下午）：</b>可在下方一键复制</div>';
  document.getElementById('fsTips').innerHTML=tips;
  var keys=['时间','地点','联系人','面试话题','岗位关注点'];
  document.getElementById('fsFills').innerHTML=keys.map(function(k){
   return '<div class="fs-fill"><label>{'+k+'} 填写后自动替换（仅本次）</label><input type="text" value="'+esc(F.fills[k]||'')+'" placeholder="'+esc(k)+'" oninput="followFillSet(\''+k+'\',this.value)"></div>';
  }).join('');
  var ex=document.getElementById('fsExtra');
  if(F.node==='f4'&&n.extra){
   ex.hidden=false;ex.style.display='block';
   ex.innerHTML='<div class="fs-extra-h">📎 '+esc(n.extraLabel)+'</div><div class="fs-extra-t">'+marked(fill(n.extra,followFills(rec)))+'</div><button type="button" class="gs-mini" onclick="followCopyExtra()">📋 复制临行提醒</button>';
  }else{ex.hidden=true;ex.style.display='none';ex.innerHTML='';}
  var bc=document.getElementById('fsCount');bc.className='badge-cnt '+c.cls;bc.textContent=c.txt;
  document.getElementById('fsText').innerHTML=cur.marked;
  var left=[(F.variant==='simple'?'简洁版':'更主动版')+(F.variant==='extra'?' · 临行提醒':''),'节点 '+n.no+' '+n.name];
  if(/\{[^{}]+\}/.test(cur.plain))left.push('含未填占位符（已标黄）');
  document.getElementById('fsFoot').textContent=left.join(' · ');
 }
 window.openFollow=function(id,isSaved){
  if(!id)return;
  var rec=followRecOf(id,!!isSaved);
  if(rec.status==='closed'){toast('已结束岗位不建议跟进');return;}
  var node=pickFollowNode(rec);
  F.open=true;F.id=id;F.isSaved=(!!isSaved||rec.status==='saved');F.recNode=node;F.node=node||'f1';F.variant='simple';F.fills={};
  renderFollow();
  var sh=document.getElementById('followSheet'),m=document.getElementById('followMask');
  sh.classList.add('show');sh.setAttribute('aria-hidden','false');m.classList.add('show');syncLock();
 };
 window.closeFollow=function(){
  F.open=false;F.fills={};
  var sh=document.getElementById('followSheet'),m=document.getElementById('followMask');
  sh.classList.remove('show');sh.setAttribute('aria-hidden','true');m.classList.remove('show');syncLock();
 };
 window.followMaskTap=function(){closeFollow();};
 window.chooseFollowNode=function(k){
  if(!nodeOf(k))return;
  F.node=k;F.variant='simple';renderFollow();
  toast('已切到节点 '+nodeOf(k).no+'（'+nodeOf(k).chip+'）');
 };
 window.setFollowVar=function(v){
  if(v==='extra'&&!nodeOf(F.node).extra)v='active';
  F.variant=v||'simple';renderFollow();
 };
 window.followFillSet=function(k,v){F.fills[k]=v;renderFollow();};
 window.followCopy=function(){
  var cur=currentFollow();
  copyText(cur.plain,/\{[^{}]+\}/.test(cur.plain)?'已复制，但还有 {…} 没填（已标黄），发送前请替换':'已复制「'+cur.node.name+'」，去招聘平台粘贴发送');
 };
 window.followCopyExtra=function(){
  var t=extraPlain();if(!t)return;
  copyText(t,'已复制临行提醒，面试前一天下午发送');
 };
 renderStatLines();
})();
"""
    page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#04AAA9">
<meta name="description" content="太原英语教师、督导/学管师每日职位看板">
<link rel="manifest" href="manifest.json">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="职位看板">
<link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon-v2.png">
<link rel="apple-touch-icon" href="icon-192-v2.png">
<link rel="icon" type="image/svg+xml" href="logo-mark.svg">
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
{ios_css}
{apply_css}
{saved_css}
{script_css}
</style></head><body>
<div class="appbar">
<div class="ab-row"><div class="brand"><div class="logo"><img src="logo-mark.svg" alt=""></div><div><div class="ab-title">太原职位看板</div><div class="ab-sub">TAIYUAN · ENGLISH</div></div></div>
<div class="ab-actions"><button class="ab-btn" id="installBtn" style="display:none">⬇ 安装</button><button class="ab-btn" onclick="openDrawer()"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3h7l4 4v14H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v4h4"/><path d="M9 12h6M9 16h6"/></svg>简历</button></div></div>
<div class="ab-meta"><span>🕒 更新 {esc(meta.get('generated_at',''))}</span><span>📍 {esc(meta.get('home','太原理工大学长风住宅小区'))}</span></div>
</div>
{alert_html}
<div class="kpis" id="kpis">
<button type="button" class="k" data-kpi="all" onclick="kpiTap(this)" aria-label="查看全部在招岗位"><div class="kv">{len(today_jobs)}</div><div class="kl">在招岗位</div></button>
<button type="button" class="k" data-kpi="flag:high" onclick="kpiTap(this)" aria-label="筛选高匹配岗位"><div class="kv">{high}</div><div class="kl">高匹配≥85</div></button>
<button type="button" class="k" data-kpi="flag:near" onclick="kpiTap(this)" aria-label="筛选近区通勤岗位"><div class="kv">{near}</div><div class="kl">近区通勤</div></button>
<button type="button" class="k" data-kpi="source:BOSS直聘" onclick="kpiTap(this)" aria-label="筛选BOSS直聘岗位"><div class="kv">{boss}</div><div class="kl">BOSS岗位</div></button>
</div>
<div class="funnel" id="funnel">
<div class="fn-title"><b class="fn-h">我的投递</b><span class="fn-tip" id="fnTip">本机保存，登录可同步</span><button type="button" class="fn-more" id="fnMore" onclick="openApplyPanel()">查看全部 ›</button></div>
{cloud_row_html}
<div class="fn-grid">
<div><b id="fnApplied">0</b><i>已投递</i></div>
<div><b id="fnTalked">0</b><i>已沟通</i></div>
<div><b id="fnInterview">0</b><i>面试中</i></div>
<div><b id="fnRate">–</b><i>回复率</i></div>
</div>
<div class="fn-btns"><button onclick="exportApply()">⬇ 导出备份</button><button onclick="document.getElementById('impFile').click()">⬆ 导入备份</button><input type="file" id="impFile" accept="application/json,.json" style="display:none" onchange="importApply(this)"></div>
</div>
<div class="sticky">
<div class="search-wrap"><input id="q" type="search" enterkeyhint="search" autocomplete="off" placeholder="搜公司 / 岗位 / 区域 / AI建议…"></div>
<div class="chips" id="chips">
<button class="c on" data-chip="all" onclick="chipTap(this)">全部 <b id="cntAll">{len(today_jobs)}</b></button>
<button class="c" data-key="flag:high" data-facet="flag" data-val="high" onclick="chipTap(this)">高匹配</button>
<button class="c" data-key="flag:new" data-facet="flag" data-val="new" onclick="chipTap(this)">今日新增 {new}</button>
<button class="c" data-key="flag:near" data-facet="flag" data-val="near" onclick="chipTap(this)">近区通勤</button>
<button class="c" data-key="role:督导/学管" data-facet="role" data-val="督导/学管" onclick="chipTap(this)">督导/学管</button>
<button class="c" data-key="role:英语教师" data-facet="role" data-val="英语教师" onclick="chipTap(this)">英语教师</button>
<button class="c" data-key="source:BOSS直聘" data-facet="source" data-val="BOSS直聘" onclick="chipTap(this)">BOSS直聘</button>
<button class="c" data-key="source:智联招聘" data-facet="source" data-val="智联招聘" onclick="chipTap(this)">智联招聘</button>
<button class="c" data-key="applied:todo" data-facet="applied" data-val="todo" onclick="chipTap(this)">未投递 <b id="cntTodo">0</b></button>
<button class="c" data-key="applied:done" data-facet="applied" data-val="done" onclick="chipTap(this)">已投递 <b id="cntDone">0</b></button>
<button class="c" data-key="saved:1" data-facet="saved" data-val="1" onclick="chipTap(this)">待投 <b id="cntSaved">0</b></button>
</div>
<div class="sortbar"><span class="sortlab">排序</span>
<div class="seg" id="seg">
<button class="seg-btn on" data-sort="score" onclick="sortTap(this)">匹配分<span class="ar">↓</span></button>
<button class="seg-btn" data-sort="salary" onclick="sortTap(this)">薪资<span class="ar"></span></button>
<button class="seg-btn" data-sort="pub" onclick="sortTap(this)">发布<span class="ar"></span></button>
<button class="seg-btn" data-sort="commute" onclick="sortTap(this)">通勤<span class="ar"></span></button>
</div></div>
<div class="resbar"><span class="res-count" id="resCount">显示 {len(today_jobs)} / {len(today_jobs)}</span><button type="button" class="res-clear" id="resClear" onclick="clearAllFilter()" style="display:none">清除筛选/搜索</button></div>
</div>
<div class="list" id="list">{''.join(cards)}</div>
<div class="empty" id="empty" style="display:none">没有符合条件的职位<br><button type="button" class="empty-clear" onclick="clearAllFilter()">清除筛选/搜索</button></div>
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
<button class="tab on" id="tabJobs" onclick="window.scrollTo({{top:0,behavior:'smooth'}})"><span class="ic"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="7" width="18" height="13" rx="3"/><path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7"/><path d="M3 12.5h18"/></svg></span>职位</button>
<button class="tab" onclick="document.getElementById('funnel').scrollIntoView({{behavior:'smooth'}})"><span class="ic"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 4h12a1 1 0 0 1 1 1v15l-7-4-7 4V5a1 1 0 0 1 1-1z"/></svg></span>投递</button>
<button class="tab" onclick="openDrawer()"><span class="ic"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3h7l4 4v14H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v4h4"/><path d="M9 12h6M9 16h6"/></svg></span>简历</button>
<button class="tab" onclick="document.querySelector('.sec').scrollIntoView({{behavior:'smooth'}})"><span class="ic"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 7.5h.01"/></svg></span>说明</button>
<button class="tab" id="tabInstall" onclick="doInstall()"><span class="ic"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11"/><path d="M8 11l4 4 4-4"/><path d="M5 19h14"/></svg></span>安装</button>
</div>
<div class="overlay" id="overlay" onclick="overlayTap()"></div>
<aside class="drawer" id="drawer" aria-hidden="true">
<div class="dr-head"><button class="dr-close" onclick="closeDrawer()" aria-label="关闭">✕</button><h2>我的简历</h2><p>4 个版本 · 在线预览或下载发送给 HR</p></div>
<div class="dr-body">{drawer_items}</div>
<div class="dr-foot">⚠️ 简历含手机号、微信与邮箱，请勿公开转发。在线预览在新页面打开 PDF。</div>
</aside>
<div class="overlay ap-mask" id="applyMask" onclick="applyMaskTap()"></div>
<aside class="drawer ap-drawer" id="applyDrawer" aria-hidden="true" aria-label="我的投递">
<div class="dr-head ap-head"><button class="dr-close" onclick="closeApplyPanel()" aria-label="关闭">✕</button><h2>我的投递</h2><p id="apSub">共 0 条投递 · 0 个待投</p></div>
<div class="ap-tabs" id="apTabs" role="tablist" aria-label="我的投递分类">
<button type="button" class="ap-tab on" data-tab="records" role="tab" aria-selected="true" onclick="applyTabTap('records')">投递记录 <b id="apRecN">0</b></button>
<button type="button" class="ap-tab" data-tab="saved" role="tab" aria-selected="false" onclick="applyTabTap('saved')">待投清单 <b id="apSavedN">0</b></button>
</div>
<div class="dr-body ap-body" id="applyBody"></div>
<div class="dr-foot ap-foot">按状态与最近更新排序 · 「该跟进了」= 已投递/已沟通满 3 天未更新状态<br>待投清单与岗位快照仅保存在本机，投递记录可登录同步<div class="ap-foot-stats" id="apFootStats"></div></div>
</aside>
<div class="sheet" id="sheet" aria-hidden="true">
<div class="sh-title">标记投递状态</div>
<div class="sh-sub" id="shJob"></div>
<div class="sh-hint" id="shHint"></div>
<input class="sh-note" id="shNote" placeholder="备注（选填）：如已加微信、约了周三面试">
<button class="sh-opt" data-opt="applied" onclick="setSt('applied')">✅ 已投递</button>
<button class="sh-opt" data-opt="talked" onclick="setSt('talked')">💬 已沟通 / 已加微信</button>
<button class="sh-opt" data-opt="interview" onclick="setSt('interview')">🎯 面试中</button>
<button class="sh-opt" data-opt="closed" onclick="setSt('closed')">🚫 不合适 / 已结束</button>
<button class="sh-opt danger" onclick="clearSt()">↩️ 取消标记</button>
<button class="sh-opt" onclick="closeSheet()">关闭</button>
</div>
<div class="overlay gs-mask" id="greetMask" onclick="greetMaskTap()"></div>
<section class="sheet gs-sheet" id="greetSheet" aria-hidden="true" aria-label="打招呼语" role="dialog">
<div class="gs-head"><div class="sh-title">打招呼语 · 选版本</div><button class="gs-x" type="button" onclick="closeGreet()" aria-label="关闭">✕</button></div>
<div class="gs-job" id="gsJob"></div>
<div class="gs-rec" id="gsRec"></div>
<div class="gs-chips" id="gsChips"></div>
<div class="gs-tools">
<button type="button" class="gs-mini" onclick="nextGreetVer()">🔀 换一批</button>
<button type="button" class="gs-mini" id="gsCustomBtn" onclick="toggleGreetCustom()">✎ 自定义</button>
<button type="button" class="gs-mini" id="gsRestoreBtn" onclick="restoreGreet()" hidden>恢复默认</button>
</div>
<div class="pv-head"><span id="gsPvLabel">话术预览</span><span class="badge-cnt ok" id="gsCount"></span></div>
<div class="pv-text" id="gsText"></div>
<textarea class="pv-edit" id="gsEdit" hidden oninput="onEditGreet(this.value)" aria-label="自定义打招呼语"></textarea>
<div class="gs-note" id="gsNote"></div>
<div class="pv-foot"><span id="gsFoot"></span></div>
<div class="gs-actions">
<button type="button" class="gs-primary" id="gsCopyOpen" onclick="greetCopyOpen()">📋 复制并打开原职位</button>
<button type="button" class="gs-second" onclick="greetCopyOnly()">📋 只复制</button>
</div>
<div class="gs-stats" id="gsStats"></div>
</section>
<div class="overlay fs-mask" id="followMask" onclick="followMaskTap()"></div>
<section class="sheet fs-sheet" id="followSheet" aria-hidden="true" aria-label="跟进话术" role="dialog">
<div class="gs-head"><div class="sh-title">跟进话术 · 选节点</div><button class="gs-x" type="button" onclick="closeFollow()" aria-label="关闭">✕</button></div>
<div class="fs-job" id="fsJob"></div>
<div class="fs-rec" id="fsRec"></div>
<div class="fs-nodes" id="fsNodes"></div>
<div class="fs-seg"><button type="button" class="on" id="fsSegS" onclick="setFollowVar('simple')">简洁版</button><button type="button" id="fsSegA" onclick="setFollowVar('active')">更主动</button></div>
<div class="fs-tips" id="fsTips"></div>
<details class="fs-fills-box"><summary>填入时间 / 地点 / 联系人等占位符（仅本次生效）</summary><div class="fs-fills" id="fsFills"></div></details>
<div class="fs-extra" id="fsExtra" hidden></div>
<div class="pv-head"><span>话术预览</span><span class="badge-cnt ok" id="fsCount"></span></div>
<div class="pv-text" id="fsText"></div>
<div class="pv-foot"><span id="fsFoot"></span></div>
<div class="gs-actions"><button type="button" class="gs-primary" style="grid-column:1/-1" onclick="followCopy()">📋 复制跟进话术</button></div>
</section>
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
{greet_js}
</script>
<script>
{main_js}
</script>
<script>
{apply_js}
</script>
<script>
{script_js}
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
