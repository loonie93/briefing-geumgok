// 부리핑 푸시 알림 발송 (Supabase Edge Function, 외부 라이브러리 없음)
// DB의 push_outbox 에 쌓인 알림을 관리자 기기(push_subs) 또는 매물 등록 고객 기기(listing_private.push_sub)로 보냅니다.
// 서명 열쇠(VAPID)는 처음 실행될 때 이 함수가 만들어 push_keys 표에 보관합니다(관리자 권한으로만 읽힘).
const te = new TextEncoder();
const b64u = (b: ArrayBuffer | Uint8Array) => btoa(String.fromCharCode(...new Uint8Array(b as ArrayBuffer))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const ub64 = (s: string) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(s.length / 4) * 4, "=")), (c) => c.charCodeAt(0));
const cat = (...a: Uint8Array[]) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let i = 0; for (const x of a) { o.set(x, i); i += x.length; } return o; };
async function hkdf(salt: Uint8Array, ikm: Uint8Array, info: Uint8Array, len: number) {
  const k = await crypto.subtle.importKey("raw", ikm, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt, info }, k, len * 8));
}
export async function makeKeys() {
  const kp = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
  return { pub: b64u(await crypto.subtle.exportKey("raw", kp.publicKey)), priv: await crypto.subtle.exportKey("jwk", kp.privateKey) };
}
// RFC 8291 (aes128gcm) 본문 암호화
export async function encrypt(sub: { keys: { p256dh: string; auth: string } }, text: string) {
  const ua = ub64(sub.keys.p256dh), auth = ub64(sub.keys.auth);
  const kp = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]);
  const as = new Uint8Array(await crypto.subtle.exportKey("raw", kp.publicKey));
  const uaKey = await crypto.subtle.importKey("raw", ua, { name: "ECDH", namedCurve: "P-256" }, false, []);
  const shared = new Uint8Array(await crypto.subtle.deriveBits({ name: "ECDH", public: uaKey }, kp.privateKey, 256));
  const ikm = await hkdf(auth, shared, cat(te.encode("WebPush: info\0"), ua, as), 32);
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const cek = await hkdf(salt, ikm, te.encode("Content-Encoding: aes128gcm\0"), 16);
  const nonce = await hkdf(salt, ikm, te.encode("Content-Encoding: nonce\0"), 12);
  const key = await crypto.subtle.importKey("raw", cek, "AES-GCM", false, ["encrypt"]);
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce }, key, cat(te.encode(text), new Uint8Array([2]))));
  return cat(salt, new Uint8Array([0, 0, 16, 0, as.length]), as, ct);
}
export async function vapid(endpoint: string, pub: string, priv: JsonWebKey, subject: string) {
  const key = await crypto.subtle.importKey("jwk", priv, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const head = b64u(te.encode(JSON.stringify({ typ: "JWT", alg: "ES256" })));
  const body = b64u(te.encode(JSON.stringify({ aud: new URL(endpoint).origin, exp: Math.floor(Date.now() / 1000) + 12 * 3600, sub: subject })));
  const sig = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, te.encode(head + "." + body));
  return `vapid t=${head}.${body}.${b64u(sig)}, k=${pub}`;
}
export async function send(sub: any, payload: unknown, pub: string, priv: JsonWebKey) {
  const r = await fetch(sub.endpoint, {
    method: "POST",
    headers: { "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", TTL: "86400", Urgency: "high", Authorization: await vapid(sub.endpoint, pub, priv, "https://buriping.com") },
    body: await encrypt(sub, JSON.stringify(payload)),
  });
  await r.body?.cancel();
  return r.status;
}

// 매물 호가 알림: 사이트가 공개하는 market.json(주간 매물, 추천 매수가)과 승인된 소유자 매물을 조건과 대조
const eokT = (p: number) => String(Math.round(p * 100) / 100) + "억";
export function alertHits(a: any, m: any, own: any[], week: string) {
  const items = [
    ...((m && m.ls) || []).map((l: any[]) => ({ p: +l[0], sig: [l[3] || week, l[0], l[1] || "", l[2] || ""].join("|") })),
    ...own.filter((o) => o.complex_id + "|" + o.size_key === a.key).map((o) => ({ p: +o.price, sig: "o:" + o.id })),
  ];
  const rg = Array.isArray(a.rg) ? a.rg : [], seen = Array.isArray(a.seen) ? a.seen : [];
  return items.filter((i) => ((a.rec && m && m.rec && i.p <= m.rec) || rg.some((r: any[]) => i.p >= +r[0] && i.p <= +r[1])) && !seen.includes(i.sig)).sort((x, y) => x.p - y.p);
}
async function runAlerts(db: any, k: any) {
  const alerts = await db("GET", "ask_alerts?select=*&limit=3000");
  if (!alerts.length) return { alerts: 0, sent: 0 };
  const r = await fetch("https://buriping.com/market.json?t=" + Date.now());
  if (!r.ok) throw new Error("market.json " + r.status);
  const mk = await r.json();
  const own = await db("GET", `listings?select=id,complex_id,size_key,price&status=eq.approved&expires_at=gt.${new Date().toISOString()}`);
  let sent = 0; const dead = new Set<string>();
  for (const a of alerts) {
    if (dead.has(a.endpoint)) continue;
    const m = mk.keys && mk.keys[a.key], hits = alertHits(a, m, own, mk.week);
    if (!hits.length) continue;
    const nm = (m && m.nm) || "관심 평형";
    let code = 0;
    try {
      code = await send(a.sub, { title: "조건에 맞는 매물이 있어요", body: `${nm} ${eokT(hits[0].p)}${hits.length > 1 ? ` 외 ${hits.length - 1}건` : ""} · 눌러서 확인해 보세요`, url: "/?d=" + a.key.replace("|", "-"), tag: "bp-ask-" + a.key }, k.pub, k.priv);
    } catch (_) { code = 0; }
    const q = `ask_alerts?endpoint=eq.${encodeURIComponent(a.endpoint)}`;
    if (code === 404 || code === 410) { dead.add(a.endpoint); await db("DELETE", q); }
    else if (code >= 200 && code < 300) {
      sent++;
      await db("PATCH", `${q}&key=eq.${encodeURIComponent(a.key)}`, { seen: [...(Array.isArray(a.seen) ? a.seen : []), ...hits.map((h: any) => h.sig)].slice(-300) });
    }
  }
  return { alerts: alerts.length, sent };
}

// 관심 단지 소식 · 우리 집 주간 리포트: 사이트가 공개하는 watch.json(단지별 평형의 적정 거래가 이번 주·지난주, 최근 실거래)과 대조
const manT = (m: number) => (m >= 10000 ? eokT(m / 10000) : m.toLocaleString("en-US") + "만 원");
export function watchMsg(s: any, W: any) {
  const seen = s.seen && typeof s.seen === "object" && !Array.isArray(s.seen) ? s.seen : {};
  if (s.kind === "own") {   // 매주 한 번, 그 평형의 적정 거래가
    const [id, k] = String(s.key).split("|"), c = W.c && W.c[id], t = c && c.t && c.t[k];
    if (!t || seen.w === W.week) return null;
    const d = t.pb ? Math.round((t.b - t.pb) * 1e4) : 0;
    const chg = Math.abs(d) < 50 ? "지난주와 거의 같아요" : `지난주보다 ${d > 0 ? "+" : "-"}${manT(Math.abs(d))}`;
    return { seen: { w: W.week }, msg: { title: `우리 집 적정가 ${eokT(t.b)}`, body: `${c.nm} ${t.py}평 · ${chg} · 눌러서 매도 리포트 보기`, url: `/?d=${id}-${k}&srpt=1`, tag: "bp-own-" + s.key } };
  }
  const c = W.c && W.c[s.key];   // 관심 단지: 새 실거래 또는 적정 거래가 1% 이상 변동
  if (!c || !c.t) return null;
  const tr0 = seen.tr || {}, tr: any = {}, news: string[] = []; let big: any = null, k1 = "";
  for (const k of Object.keys(c.t)) {
    const t = c.t[k];
    if (t.tr) {
      const sig = t.tr.join("|"); tr[k] = sig;
      if (seen.w && tr0[k] !== sig && (!tr0[k] || String(t.tr[0]) >= String(tr0[k]).split("|")[0])) { news.push(`${t.py}평 ${eokT(+t.tr[1])}${t.tr[2] != null ? `(${t.tr[2]}층)` : ""}`); k1 = k1 || k; }
    }
    if (t.pb && seen.w && seen.w !== W.week) { const p = (t.b / t.pb - 1) * 100; if (Math.abs(p) >= 1 && (!big || Math.abs(p) > Math.abs(big.p))) big = { p, t, k }; }
  }
  const ns = { w: W.week, tr };
  if (!news.length && !big) return JSON.stringify(ns) === JSON.stringify({ w: seen.w, tr: tr0 }) ? null : { seen: ns, msg: null };   // 처음 켠 주는 기준만 잡아 둔다
  const body = [news.length ? news.slice(0, 2).join(", ") + (news.length > 2 ? ` 외 ${news.length - 2}건` : "") : "", big ? `${big.t.py}평 적정 거래가 ${eokT(big.t.b)} (${big.p > 0 ? "▲" : "▼"}${Math.abs(big.p).toFixed(1)}%)` : ""].filter(Boolean).join(" · ");
  return { seen: ns, msg: { title: news.length ? `${c.nm} 새 실거래` : `${c.nm} 적정 거래가 변동`, body, url: `/?d=${s.key}-${k1 || big.k}`, tag: "bp-fav-" + s.key } };
}
// 알림 조건: 가격이나 적정 거래가를 모르면 보내는 쪽으로 둔다. BAND 5%는 사이트의 적정 구간 폭과 같아야 한다
export function watchOpt(kind: string, opt: string, p: number, b: number, price = 0) {
  if (opt === "p") return !p || !price ? true : kind === "lst" ? p <= price : p >= price;   // 직접 정한 가격
  if (opt === "all" || !p || !b) return true;
  return kind === "lst" ? p <= b * (opt === "lo" ? 0.95 : 1) : p >= b * (opt === "hi" ? 1.05 : 1);
}
async function runWatch(db: any, k: any) {
  let subs: any[] = [];
  try { subs = await db("GET", "watch_subs?select=*&limit=5000"); } catch (_) { return { subs: 0, sent: 0, note: "watch_subs 표 없음" }; }
  if (!subs.length) return { subs: 0, sent: 0 };
  const r = await fetch("https://buriping.com/watch.json?t=" + Date.now());
  if (!r.ok) return { subs: subs.length, sent: 0, note: "watch.json " + r.status };
  const W = await r.json();
  let sent = 0; const dead = new Set<string>();
  for (const s of subs) {
    if (dead.has(s.endpoint)) continue;
    const x = watchMsg(s, W);
    if (!x) continue;
    const q = `watch_subs?endpoint=eq.${encodeURIComponent(s.endpoint)}`, one = `${q}&kind=eq.${s.kind}&key=eq.${encodeURIComponent(s.key)}`;
    if (!x.msg) { await db("PATCH", one, { seen: x.seen }); continue; }
    let code = 0;
    try { code = await send(s.sub, x.msg, k.pub, k.priv); } catch (_) { code = 0; }
    if (code === 404 || code === 410) { dead.add(s.endpoint); await db("DELETE", q); }
    else if (code >= 200 && code < 300) { sent++; await db("PATCH", one, { seen: x.seen }); }
  }
  return { subs: subs.length, sent };
}

// @ts-ignore Deno 전역
const D = (globalThis as any).Deno;
if (D) {
  const URL0 = D.env.get("SUPABASE_URL"), SR = D.env.get("SUPABASE_SERVICE_ROLE_KEY");
  const db = async (method: string, path: string, body?: unknown) => {
    const r = await fetch(`${URL0}/rest/v1/${path}`, { method, headers: { apikey: SR, Authorization: `Bearer ${SR}`, "Content-Type": "application/json", Prefer: "return=representation" }, body: body === undefined ? undefined : JSON.stringify(body) });
    const t = await r.text();
    if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${t.slice(0, 200)}`);
    return t ? JSON.parse(t) : null;
  };
  const okSub = (s: any) => s && typeof s.endpoint === "string" && /^https:\/\//.test(s.endpoint) && s.keys && s.keys.p256dh && s.keys.auth;
  D.serve(async (req: Request) => {
    try {
      let k = (await db("GET", "push_keys?select=*&id=eq.1"))[0];
      if (!k) return Response.json({ error: "push_keys 표가 비어 있습니다" }, { status: 500 });
      if (!k.pub) {
        const n = await makeKeys();
        await db("PATCH", "push_keys?id=eq.1&pub=is.null", n);
        k = (await db("GET", "push_keys?select=*&id=eq.1"))[0];
      }
      if (req.headers.get("x-hook") !== k.hook) return Response.json({ ok: true, ready: !!k.pub });   // 열쇠 준비만 하고 끝
      let body: any = {};
      try { body = await req.json(); } catch (_) { body = {}; }
      if (body && body.alerts) {   // 호가 알림과 관심 단지·우리 집 알림 대조만 하고 끝
        let alerts: unknown = null, watch: unknown = null;
        try { alerts = await runAlerts(db, k); } catch (e) { alerts = { error: String((e as Error).message || e) }; }
        try { watch = await runWatch(db, k); } catch (e) { watch = { error: String((e as Error).message || e) }; }
        return Response.json({ ok: true, alerts, watch });
      }
      const rows = await db("GET", "push_outbox?select=*&sent_at=is.null&tries=lt.5&order=id&limit=50");
      const out: unknown[] = [];
      for (const row of rows) {
        let subs: any[] = [];
        if (row.target === "admin") subs = (await db("GET", "push_subs?select=endpoint,sub")).map((x: any) => x.sub);
        else if (row.target === "buyer") subs = row.buyer_id ? (await db("GET", `buyer_private?select=push_sub&buyer_id=eq.${row.buyer_id}`)).map((x: any) => x.push_sub) : [];
        else if (row.target === "watch") {   // 평형별 매물 알림(lst)·매수 알림(buy): 조건(opt)에 맞는 기기에만
          const ws = await db("GET", `watch_subs?select=sub,opt,price&kind=eq.${row.wkind}&key=eq.${encodeURIComponent(row.wkey)}`);
          let b = 0;
          try { const W = await (await fetch("https://buriping.com/watch.json?t=" + Date.now())).json(); const [id, kk] = String(row.wkey).split("|"); b = +(W.c?.[id]?.t?.[kk]?.b) || 0; } catch (_) { b = 0; }
          subs = ws.filter((w: any) => watchOpt(row.wkind, w.opt, +row.wprice || 0, b, +w.price || 0)).map((w: any) => w.sub);
        }
        else if (row.listing_id) subs = (await db("GET", `listing_private?select=push_sub&listing_id=eq.${row.listing_id}`)).map((x: any) => x.push_sub);
        subs = subs.filter(okSub);
        let fail = 0; const st: number[] = [];
        for (const s of subs) {
          let code = 0;
          try { code = await send(s, { title: row.title, body: row.body, url: row.url, tag: `bp-${row.id}`, actions: row.actions || undefined }, k.pub, k.priv); } catch (_) { code = 0; }
          st.push(code);
          if (code === 404 || code === 410) {   // 더 이상 쓰지 않는 기기
            if (row.target === "admin") await db("DELETE", `push_subs?endpoint=eq.${encodeURIComponent(s.endpoint)}`);
            else if (row.target === "buyer") await db("PATCH", `buyer_private?buyer_id=eq.${row.buyer_id}`, { push_sub: null });
            else if (row.target === "watch") await db("DELETE", `watch_subs?endpoint=eq.${encodeURIComponent(s.endpoint)}`);
            else await db("PATCH", `listing_private?listing_id=eq.${row.listing_id}`, { push_sub: null });
          } else if (code < 200 || code >= 300) fail++;
        }
        await db("PATCH", `push_outbox?id=eq.${row.id}`, fail ? { tries: row.tries + 1, last: st.join(",") } : { sent_at: new Date().toISOString(), tries: row.tries + 1, last: st.join(",") || "기기 없음" });
        out.push({ id: row.id, st });
      }
      // 보유 기간: 게시가 끝난 지 30일 지난 매물은 사진 파일을 지운 뒤 행을 지움(비공개 정보·알림 기록은 함께 지워짐)
      const purged: string[] = [];
      try {
        const cut = new Date(Date.now() - 30 * 86400000).toISOString();
        const old = await db("GET", `listings?select=id,photos,listing_private(deed_path)&closed_at=lt.${cut}&status=in.(rejected,withdrawn,expired)&limit=20`);
        for (const l of old) {
          const del = async (bucket: string, paths: string[]) => {
            if (!paths.length) return true;
            const r = await fetch(`${URL0}/storage/v1/object/${bucket}`, { method: "DELETE", headers: { apikey: SR, Authorization: `Bearer ${SR}`, "Content-Type": "application/json" }, body: JSON.stringify({ prefixes: paths }) });
            await r.body?.cancel();
            return r.ok;
          };
          const lp = Array.isArray(l.listing_private) ? l.listing_private[0] : l.listing_private;
          const okP = await del("listing-photos", Object.values(l.photos || {}).filter((x) => typeof x === "string") as string[]);
          const okD = await del("deeds", lp && lp.deed_path ? [lp.deed_path] : []);
          if (okP && okD) { await db("DELETE", `listings?id=eq.${l.id}`); purged.push(l.id); }
        }
      } catch (_) { /* 다음 실행 때 다시 시도 */ }
      return Response.json({ ok: true, sent: out, purged });
    } catch (e) {
      return Response.json({ error: String((e as Error).message || e) }, { status: 500 });
    }
  });
}
