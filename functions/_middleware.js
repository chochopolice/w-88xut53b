/*
 * ログインの関所（Cloudflare Pages Functions）
 *
 *  ・ID とパスワードが合っている人にだけ、ページ本体（index.html）・設定（config.json）・写真の一覧（media/manifest.json）を返す
 *  ・写真と動画は m/<合言葉>/ の下に置いて、ここを通さずに配信する（Cloudflare の無料枠を節約するため）。
 *    合言葉はログインした人だけが受け取る一覧に書かれていて、外からは推測できない
 *  ・ログインは 30 日保持（パスワードを変えると、全員ログインし直し）
 *  ・認証情報（_auth.js）は公開時に設定シートから作られ、リポジトリには入らない
 */
import AUTH from './_auth.js';

const COOKIE = 'wl';
const DAYS = 30;
const enc = new TextEncoder();

const hex = buf => [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, '0')).join('');
const sha256 = async s => hex(await crypto.subtle.digest('SHA-256', enc.encode(s)));
const same = (a, b) => {  // 文字の比較にかかる時間から推測されないように
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
};
let keyP;
const hmac = async msg => {
  keyP ||= crypto.subtle.importKey('raw', enc.encode(AUTH.sessionKey), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return hex(await crypto.subtle.sign('HMAC', await keyP, enc.encode(msg)));
};

async function makeCookie() {
  const exp = Math.floor(Date.now() / 1000) + DAYS * 86400;
  return `${COOKIE}=${exp}.${await hmac(String(exp))}; Path=/; Max-Age=${DAYS * 86400}; HttpOnly; Secure; SameSite=Lax`;
}

async function loggedIn(request) {
  const m = (request.headers.get('Cookie') || '').match(new RegExp(`(?:^|;\\s*)${COOKIE}=(\\d+)\\.([0-9a-f]{64})`));
  if (!m || Number(m[1]) < Date.now() / 1000) return false;
  return same(m[2], await hmac(m[1]));
}

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const safeNext = n => (typeof n === 'string' && n.startsWith('/') && !n.startsWith('//') && !n.startsWith('/__') ? n : '/');

function loginPage(url, { error = '', next = '/', status = 200 } = {}) {
  const origin = url.origin;
  const title = AUTH.title || 'Our Wedding';
  const og = AUTH.ogp ? `<meta property="og:image" content="${esc(origin)}/media/ogp.jpg"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">` : '';
  const msg = AUTH.locked
    ? '<p class="err">ただいま準備中です。もうしばらくお待ちください。</p>'
    : error ? `<p class="err" role="alert">${esc(error)}</p>` : '';
  const html = `<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>${esc(title)}</title><meta name="description" content="${esc(AUTH.description || '')}">
<meta property="og:type" content="website"><meta property="og:title" content="${esc(title)}"><meta property="og:description" content="${esc(AUTH.description || '')}"><meta property="og:url" content="${esc(origin)}/">${og}
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,400;0,500;1,400&family=Shippori+Mincho:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{--pearl:#fbf8f3;--ink:#3b3631;--soft:#8a8178;--gold:#b89a5e;--line:#e7dfd2;--err:#a5433a}
@media (prefers-color-scheme:dark){:root{--pearl:#1c1a18;--ink:#efe9df;--soft:#a79e93;--gold:#d2b77d;--line:#3a352f;--err:#e58a7f}}
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;display:grid;place-items:center;padding:24px 16px;background:radial-gradient(120% 80% at 50% 0%,color-mix(in srgb,var(--gold) 14%,var(--pearl)),var(--pearl) 60%);color:var(--ink);font-family:"Shippori Mincho","Hiragino Mincho ProN","Yu Mincho",serif}
main{width:min(380px,100%);text-align:center}
.mono{font-family:"Cormorant Garamond",serif;font-style:italic;font-size:44px;letter-spacing:.04em;color:var(--gold);margin:0}
h1{font-family:"Cormorant Garamond",serif;font-weight:500;font-size:22px;letter-spacing:.18em;text-transform:uppercase;margin:6px 0 4px}
.lead{color:var(--soft);font-size:13px;margin:0 0 28px;line-height:1.8}
form{display:grid;gap:14px;text-align:left}
label{font-size:12px;letter-spacing:.12em;color:var(--soft)}
input{width:100%;margin-top:6px;padding:13px 14px;border:1px solid var(--line);border-radius:10px;background:color-mix(in srgb,var(--pearl) 85%,#fff);color:var(--ink);font:16px/1.2 system-ui,sans-serif}
input:focus{outline:2px solid color-mix(in srgb,var(--gold) 55%,transparent);border-color:var(--gold)}
button{margin-top:8px;padding:14px;border:0;border-radius:999px;background:var(--gold);color:#fff;font:500 15px/1 "Shippori Mincho",serif;letter-spacing:.2em;cursor:pointer}
button:hover{filter:brightness(1.05)}
.err{color:var(--err);font-size:13px;margin:0 0 6px;text-align:center}
.note{color:var(--soft);font-size:11.5px;margin-top:22px;line-height:1.8}
.rule{width:56px;height:1px;background:var(--gold);margin:18px auto 22px;opacity:.7}
</style></head><body><main>
<p class="mono">${esc(AUTH.monogram || '♡')}</p><h1>${esc(AUTH.heading || 'Our Wedding')}</h1>
<div class="rule"></div>
<p class="lead">このページは招待した方だけがご覧いただけます。<br>お知らせした ID とパスワードを入力してください。</p>
${msg}
<form method="post" action="/__login" autocomplete="on">
<input type="hidden" name="next" value="${esc(next)}">
<label>ID<input name="id" autocomplete="username" autocapitalize="off" spellcheck="false" required></label>
<label>パスワード<input name="pw" type="password" autocomplete="current-password" required></label>
<button type="submit">ENTER</button>
</form>
<p class="note">一度入ると、この端末では 30 日間そのままご覧いただけます。</p>
</main></body></html>`;
  return new Response(html, { status, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow' } });
}

export async function onRequest(ctx) {
  const { request } = ctx;
  const url = new URL(request.url);
  const path = url.pathname;

  // 公開してよいもの：差分チェック用のハッシュ、LINE のサムネイル（設定で許可したときだけ）
  if (path === '/build.txt' || (AUTH.ogp && path === '/media/ogp.jpg') || path === '/robots.txt') return ctx.next();

  if (path === '/__login' && request.method === 'POST') {
    const form = await request.formData().catch(() => null);
    const next = safeNext(form?.get('next'));
    if (AUTH.locked || !form) return loginPage(url, { next, status: 503 });
    const id = String(form.get('id') || '').trim();
    const pw = String(form.get('pw') || '');
    const ok = same(await sha256(`${AUTH.salt}\n${id.normalize('NFKC').toLowerCase()}\n${pw}`), AUTH.hash);
    if (!ok) {
      await new Promise(r => setTimeout(r, 700));  // 総当たりをしにくくする
      return loginPage(url, { error: 'ID かパスワードが違います', next, status: 401 });
    }
    return new Response(null, { status: 303, headers: { Location: next, 'Set-Cookie': await makeCookie(), 'Cache-Control': 'no-store' } });
  }
  if (path === '/__logout') {
    return new Response(null, { status: 303, headers: { Location: '/', 'Set-Cookie': `${COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax` } });
  }

  if (!AUTH.locked && await loggedIn(request)) {
    const res = await ctx.next();
    const out = new Response(res.body, res);
    out.headers.set('X-Robots-Tag', 'noindex, nofollow');
    if (/\.(json|html)$|\/$/.test(path)) out.headers.set('Cache-Control', 'private, no-cache');
    return out;
  }

  // 未ログイン：ページを開こうとしたらログイン画面、それ以外は 401
  const wantsPage = request.method === 'GET' && ((request.headers.get('Accept') || '').includes('text/html') || path === '/' || path.endsWith('.html'));
  if (wantsPage) return loginPage(url, { next: safeNext(path + url.search) });
  return new Response('Unauthorized', { status: 401, headers: { 'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex' } });
}
