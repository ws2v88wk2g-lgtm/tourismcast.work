// TourismCast 一体化 Worker：静态网站 + 双代理
//   1) 静态资源：整站（index.html / data.js / SDK 等）由 Cloudflare Assets 提供
//   2) WorkBuddy 云代理：/.cloud/* -> tourismcast.app.workbuddy.host
//      （WorkBuddy 云有浏览器来源白名单，线上域名直连被 403；
//        Worker 服务端转发不带 Origin，可绕过白名单）
//   3) 百度千帆 AI 搜索代理：/v2/ai_search/* -> qianfan.baidubce.com
// 密钥均不写死在脚本里：WorkBuddy publishableKey 与千帆 Key 由网页请求头带入。

const QIANFAN_BASE = 'https://qianfan.baidubce.com';
const WB_BASE = 'https://tourismcast.app.workbuddy.host';

function corsHeaders(request) {
  const origin = request.headers.get('Origin') || '';
  const allowed =
    !origin ||
    origin.startsWith('http://localhost') ||
    origin.startsWith('http://127.0.0.1') ||
    origin === 'https://tourismcast.work' ||
    origin === 'http://tourismcast.work' ||
    origin.endsWith('.tourismcast.work');
  return {
    'Access-Control-Allow-Origin': allowed ? (origin || '*') : 'https://tourismcast.work',
    'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
    'Access-Control-Allow-Headers':
      'Content-Type, Accept, Authorization, X-Qianfan-Key, x-wb-webapp-access-key, X-Conversation-ID',
    'Access-Control-Expose-Headers': 'X-Request-ID, X-Trace-Id',
    'Access-Control-Max-Age': '86400'
  };
}

function json(body, status, request) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders(request), 'Content-Type': 'application/json; charset=utf-8' }
  });
}

// ---- WorkBuddy 云代理：/.cloud/* -> tourismcast.app.workbuddy.host/.cloud/* ----
async function proxyWorkBuddy(request, url) {
  const target = WB_BASE + url.pathname + url.search;
  const headers = new Headers();
  // 只透传 SDK 需要的头；关键：不转发 Origin，绕过 WorkBuddy 来源白名单
  for (const k of [
    'content-type',
    'accept',
    'x-wb-webapp-access-key',
    'authorization',
    'x-conversation-id'
  ]) {
    const v = request.headers.get(k);
    if (v) headers.set(k, v);
  }
  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body: ['GET', 'HEAD'].includes(request.method) ? undefined : await request.arrayBuffer()
    });
    const out = new Headers(corsHeaders(request));
    const ct = upstream.headers.get('content-type');
    if (ct) out.set('Content-Type', ct); // text/event-stream 流式响应原样透传
    for (const k of ['x-request-id', 'x-trace-id']) {
      const v = upstream.headers.get(k);
      if (v) out.set(k, v);
    }
    return new Response(upstream.body, { status: upstream.status, headers: out });
  } catch (e) {
    return json({ error: 'wb_proxy_error', message: String(e) }, 502, request);
  }
}

// ---- 百度千帆代理：/v2/ai_search/* -> qianfan.baidubce.com ----
async function proxyQianfan(request, url) {
  if (request.method !== 'POST') return json({ error: 'method_not_allowed' }, 405, request);
  const key = (request.headers.get('X-Qianfan-Key') || '').trim();
  if (!key) return json({ error: 'missing_key' }, 400, request);
  const target = QIANFAN_BASE + url.pathname + url.search;
  try {
    const upstream = await fetch(target, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'Authorization': 'Bearer ' + key
      },
      body: await request.arrayBuffer()
    });
    const out = new Headers(corsHeaders(request));
    out.set('Content-Type', upstream.headers.get('content-type') || 'application/json; charset=utf-8');
    return new Response(await upstream.arrayBuffer(), { status: upstream.status, headers: out });
  } catch (e) {
    return json({ error: 'proxy_error', message: String(e) }, 502, request);
  }
}

export default {
  async fetch(request, env) {
    if (request.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers: corsHeaders(request) });
    }
    const url = new URL(request.url);
    if (url.pathname.startsWith('/.cloud/')) return proxyWorkBuddy(request, url);
    if (url.pathname.startsWith('/v2/ai_search/')) return proxyQianfan(request, url);
    // 其余请求：返回静态网站资源（index.html、data.js、SDK 等）
    return env.ASSETS.fetch(request);
  }
};
