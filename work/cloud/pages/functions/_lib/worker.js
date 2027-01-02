/**
 * 太原职位看板 — 投递记录云端同步 API（Cloudflare Worker + D1）
 *
 * 单用户模式：只允许创建第一个账号，之后仅该账号可登录读写。
 * 认证：邮箱 + 密码；密码用 PBKDF2-SHA256 加盐哈希；会话令牌只以 SHA-256 摘要入库，
 *       客户端用 Authorization: Bearer <token> 访问。
 * 同步：按 jobId 合并，updated 时间戳大者胜（last-write-wins），支持删除墓碑。
 */

const DEFAULT_ORIGINS = [
  'https://zwzch4j-creator.github.io',
  'http://127.0.0.1:8765',
  'http://localhost:8765',
];
const STATUSES = new Set(['', 'applied', 'talked', 'interview', 'closed']);
const SESSION_DAYS = 90;
const PBKDF2_ITERATIONS = 10000;

const enc = new TextEncoder();

function allowedOrigins(env) {
  const set = new Set(DEFAULT_ORIGINS);
  if (env && env.ALLOWED_ORIGINS) {
    for (const o of String(env.ALLOWED_ORIGINS).split(',')) {
      const v = o.trim();
      if (v) set.add(v);
    }
  }
  return set;
}

function corsHeaders(request, env) {
  const origin = request.headers.get('Origin') || '';
  const h = {
    'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type,Authorization',
    'Access-Control-Max-Age': '86400',
    'Vary': 'Origin',
  };
  if (origin && allowedOrigins(env).has(origin)) h['Access-Control-Allow-Origin'] = origin;
  return h;
}

function json(data, status, request, env) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      ...corsHeaders(request, env),
    },
  });
}

function hex(buf) {
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

function randomHex(bytes) {
  const arr = new Uint8Array(bytes);
  crypto.getRandomValues(arr);
  return hex(arr);
}

async function sha256Hex(text) {
  const digest = await crypto.subtle.digest('SHA-256', enc.encode(text));
  return hex(digest);
}

async function hashPassword(password, saltHex) {
  const salt = Uint8Array.from(saltHex.match(/.{2}/g).map((h) => parseInt(h, 16)));
  const key = await crypto.subtle.importKey('raw', enc.encode(password), 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits(
    { name: 'PBKDF2', salt, iterations: PBKDF2_ITERATIONS, hash: 'SHA-256' },
    key,
    256,
  );
  return hex(bits);
}

function normalizeEmail(v) {
  return String(v || '').trim().toLowerCase();
}

function validEmail(v) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v) && v.length <= 120;
}

async function createSession(env, userId) {
  const token = randomHex(32);
  const tokenHash = await sha256Hex(token);
  const expiresAt = Date.now() + SESSION_DAYS * 86400 * 1000;
  await env.DB.prepare('INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)')
    .bind(tokenHash, userId, expiresAt, new Date().toISOString())
    .run();
  return token;
}

async function currentUser(request, env) {
  const auth = request.headers.get('Authorization') || '';
  const m = auth.match(/^Bearer\s+([A-Za-z0-9_-]{20,})$/i);
  if (!m) return null;
  const tokenHash = await sha256Hex(m[1]);
  const row = await env.DB.prepare(
    'SELECT u.id AS id, u.email AS email, s.expires_at AS expires_at FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?',
  )
    .bind(tokenHash)
    .first();
  if (!row) return null;
  if (Number(row.expires_at) < Date.now()) {
    await env.DB.prepare('DELETE FROM sessions WHERE token_hash = ?').bind(tokenHash).run();
    return null;
  }
  return { id: row.id, email: row.email, tokenHash };
}

async function readJson(request) {
  try {
    return await request.json();
  } catch (e) {
    return null;
  }
}

function cleanRecord(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const jobId = String(raw.jobId || '').trim().slice(0, 120);
  if (!jobId) return null;
  const status = String(raw.status || '');
  if (!STATUSES.has(status)) return null;
  const deleted = raw.deleted ? 1 : 0;
  if (!status && !deleted) return null;
  const updated = Math.max(0, Math.floor(Number(raw.updated) || 0));
  return {
    jobId,
    status: deleted ? '' : status,
    at: String(raw.at || '').slice(0, 32),
    note: String(raw.note || '').slice(0, 500),
    updated,
    deleted,
  };
}

async function rowsToRecords(env, userId) {
  const { results } = await env.DB.prepare(
    'SELECT job_id, status, at, note, updated, deleted FROM apply_records WHERE user_id = ?',
  )
    .bind(userId)
    .all();
  return (results || []).map((r) => ({
    jobId: r.job_id,
    status: r.status || '',
    at: r.at || '',
    note: r.note || '',
    updated: Number(r.updated || 0),
    deleted: Number(r.deleted || 0),
  }));
}

async function handleRegister(request, env) {
  const body = await readJson(request);
  if (!body) return json({ error: '请求格式错误' }, 400, request, env);
  const email = normalizeEmail(body.email);
  const password = String(body.password || '');
  if (!validEmail(email)) return json({ error: '邮箱格式不正确' }, 400, request, env);
  if (password.length < 8 || password.length > 128) return json({ error: '密码长度需为 8–128 位' }, 400, request, env);
  const countRow = await env.DB.prepare('SELECT COUNT(*) AS n FROM users').first();
  if (Number(countRow && countRow.n) > 0) {
    return json({ error: '账号已存在，请直接登录' }, 403, request, env);
  }
  const salt = randomHex(16);
  const pwHash = await hashPassword(password, salt);
  let result;
  try {
    result = await env.DB.prepare('INSERT INTO users (email, pw_hash, salt, created_at) VALUES (?, ?, ?, ?)')
      .bind(email, pwHash, salt, new Date().toISOString())
      .run();
  } catch (e) {
    return json({ error: '账号已存在，请直接登录' }, 409, request, env);
  }
  const userId = result.meta && result.meta.last_row_id;
  const token = await createSession(env, userId);
  return json({ token, email }, 200, request, env);
}

async function handleLogin(request, env) {
  const body = await readJson(request);
  if (!body) return json({ error: '请求格式错误' }, 400, request, env);
  const email = normalizeEmail(body.email);
  const password = String(body.password || '');
  if (!email || !password) return json({ error: '请输入邮箱和密码' }, 400, request, env);
  const user = await env.DB.prepare('SELECT id, email, pw_hash, salt FROM users WHERE email = ?').bind(email).first();
  if (!user) return json({ error: '邮箱或密码不正确' }, 401, request, env);
  const hash = await hashPassword(password, user.salt);
  if (hash !== user.pw_hash) return json({ error: '邮箱或密码不正确' }, 401, request, env);
  const token = await createSession(env, user.id);
  return json({ token, email: user.email }, 200, request, env);
}

async function handleSync(request, env, user) {
  const body = await readJson(request);
  if (!body || !Array.isArray(body.records)) return json({ error: '请求格式错误' }, 400, request, env);
  if (body.records.length > 3000) return json({ error: '记录数量超出上限' }, 413, request, env);
  const statements = [];
  const seen = new Set();
  for (const raw of body.records) {
    const rec = cleanRecord(raw);
    if (!rec || seen.has(rec.jobId)) continue;
    seen.add(rec.jobId);
    statements.push(
      env.DB.prepare(
        `INSERT INTO apply_records (user_id, job_id, status, at, note, updated, deleted)
         VALUES (?, ?, ?, ?, ?, ?, ?)
         ON CONFLICT(user_id, job_id) DO UPDATE SET
           status = excluded.status, at = excluded.at, note = excluded.note,
           updated = excluded.updated, deleted = excluded.deleted
         WHERE excluded.updated >= apply_records.updated`,
      ).bind(user.id, rec.jobId, rec.status, rec.at, rec.note, rec.updated, rec.deleted),
    );
  }
  if (statements.length) await env.DB.batch(statements);
  const records = await rowsToRecords(env, user.id);
  return json({ records, synced_at: new Date().toISOString() }, 200, request, env);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;
    if (request.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers: corsHeaders(request, env) });
    }
    try {
      if (path === '/api/health' && request.method === 'GET') {
        return json({ ok: true }, 200, request, env);
      }
      if (path === '/api/register' && request.method === 'POST') {
        return await handleRegister(request, env);
      }
      if (path === '/api/login' && request.method === 'POST') {
        return await handleLogin(request, env);
      }
      if (path === '/api/logout' && request.method === 'POST') {
        const user = await currentUser(request, env);
        if (user) await env.DB.prepare('DELETE FROM sessions WHERE token_hash = ?').bind(user.tokenHash).run();
        return json({ ok: true }, 200, request, env);
      }
      if (path === '/api/me' && request.method === 'GET') {
        const user = await currentUser(request, env);
        if (!user) return json({ error: '未登录或登录已过期' }, 401, request, env);
        return json({ email: user.email }, 200, request, env);
      }
      if (path === '/api/records' && request.method === 'GET') {
        const user = await currentUser(request, env);
        if (!user) return json({ error: '未登录或登录已过期' }, 401, request, env);
        return json({ records: await rowsToRecords(env, user.id) }, 200, request, env);
      }
      if (path === '/api/sync' && request.method === 'POST') {
        const user = await currentUser(request, env);
        if (!user) return json({ error: '未登录或登录已过期' }, 401, request, env);
        return await handleSync(request, env, user);
      }
      return json({ error: 'Not found' }, 404, request, env);
    } catch (err) {
      return json({ error: '服务器内部错误，请稍后重试' }, 500, request, env);
    }
  },
};
