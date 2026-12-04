const QIANFAN_BASE = 'https://qianfan.baidubce.com';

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
    'Access-Control-Allow-Methods': 'POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type, X-Qianfan-Key',
    'Access-Control-Max-Age': '86400'
  };
}

function json(body, status, request) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders(request), 'Content-Type': 'application/json; charset=utf-8' }
  });
}

export default {
  async fetch(request) {
    if (request.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers: corsHeaders(request) });
    }
    if (request.method !== 'POST') {
      return json({ error: 'method_not_allowed' }, 405, request);
    }

    const key = (request.headers.get('X-Qianfan-Key') || '').trim();
    if (!key) return json({ error: 'missing_key' }, 400, request);

    const url = new URL(request.url);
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
      const headers = new Headers(corsHeaders(request));
      headers.set('Content-Type', upstream.headers.get('content-type') || 'application/json; charset=utf-8');
      return new Response(await upstream.arrayBuffer(), { status: upstream.status, headers });
    } catch (e) {
      return json({ error: 'proxy_error', message: String(e) }, 502, request);
    }
  }
};
