/* 매매 확인매물 수집 (텐 매물광장). 브라우저에서
   https://nhp.ten.co.kr/Pages/maemul/maemul_List.aspx?rletTypeNm=아파트&cortarNo=4113500000 을 연 뒤
   make_js.py 가 만들어 준 전체 코드를 그 페이지에서 실행한다. 끝나면 window.LOUT 에 결과가 담긴다.
   LOUT = {end:1, lines:['단지ID|평형키=최저,최고,건수,중앙값,걸러낸 최저,걸러낸 최고;호가,동,층;...'], meta:{keys,cs,ni,nt}, names:{동:'단지명건수,...'}, err:[]}
   같은 동·같은 층·같은 가격은 한 건으로 센다. 목록(it)은 낮은 호가부터 8건, 중앙값은 전체로 계산. (단위: 억 원) */
(() => {
  const SPEC = `__SPEC__`;
  const DG = { 구미동: '4113511400', 금곡동: '4113511100', 백현동: '4113511000', 분당동: '4113510100', 삼평동: '4113510900', 서현동: '4113510500', 수내동: '4113510200', 야탑동: '4113510700', 이매동: '4113510600', 정자동: '4113510300', 동천동: '4146510300', 죽전동: '4146510200', 마북동: '4146311300', 보정동: '4146311800' };
  const WIDE = new Set(['hy5']); // 평형키 하나가 여러 면적을 묶는 단지
  const NM = {}, K = {};
  SPEC.trim().split('\n').filter(l => l && !l.startsWith('#')).forEach(l => {
    const [id, dong, , nm, ks] = l.split('\t');
    K[id] = ks.split(',').map(x => { const [k, a] = x.split('@'); return [k, +a]; });
    if (nm !== '-') (NM[dong] = NM[dong] || {})[nm] = id;
  });
  const BASE = 'https://nhp.ten.co.kr/Pages/maemul/maemul_List.aspx?rletTypeNm=' + encodeURIComponent('아파트') + '&cortarNo=';
  const dec = async r => new TextDecoder(((r.headers.get('content-type') || '').match(/charset=([\w-]+)/i) || [])[1] || 'utf-8').decode(await r.arrayBuffer());
  const doc = h => new DOMParser().parseFromString(h, 'text/html');
  const rowsOf = d => [...d.querySelectorAll('tr')].filter(tr => tr.querySelector('td.SaleType')).map(tr => [...tr.querySelectorAll('td')].map(td => td.textContent.replace(/\s+/g, ' ').trim()));
  const params = (d, extra) => { const p = new URLSearchParams(); d.querySelectorAll('form input, form select').forEach(e => { if (!e.name) return; const t = (e.getAttribute('type') || '').toLowerCase(); if (t === 'submit' || t === 'button' || t === 'image') return; if ((t === 'radio' || t === 'checkbox') && !e.hasAttribute('checked')) return; p.set(e.name, e.getAttribute('value') || ''); }); for (const k in extra) p.set(k, extra[k]); return p; };
  const post = async (u, p) => doc(await dec(await fetch(u, { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: p.toString(), credentials: 'include' })));
  const O = window.LOUT = { end: 0, lines: [], meta: null, names: {}, err: [], pg: {} }, RAW = {};
  const one = async (nm, code) => {
    const u = BASE + code;
    try {
      let d = doc(await dec(await fetch(u, { credentials: 'include' })));
      d = await post(u, params(d, { 'ctl00$Content$rbtlTradeTypeCode2': 'A1', 'ctl00$Content$btnSearch': '조 회' })); // A1 = 매매
      const acc = []; let prev = '';
      for (let n = 1; n <= 300; n++) {
        const rs = rowsOf(d), sig = JSON.stringify(rs[0] || '') + rs.length + JSON.stringify(rs[rs.length - 1] || '');
        if (!rs.length || sig === prev) break; prev = sig;
        rs.forEach(r => acc.push([r[3], +((r[4].match(/전용면적\s*([\d.]+)/) || [])[1]), r[5], r[6], +(r[7].split(' ')[0].replace(/,/g, ''))]));
        O.pg[nm] = n;
        const pages = [...d.querySelectorAll('a.page-link')].map(a => (a.getAttribute('href') || '').match(/,'(\d+)'\)/)).filter(Boolean).map(m => +m[1]);
        if (!pages.includes(n + 1)) break;
        d = await post(u, params(d, { '__EVENTTARGET': 'ctl00$Content$ctl00', '__EVENTARGUMENT': String(n + 1) }));
      }
      RAW[nm] = acc;
    } catch (e) { O.err.push(nm + ': ' + e); }
  };
  const med = a => { const b = [...a].sort((x, y) => x - y), m = b.length >> 1; return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2; };
  (async () => {
    const q = Object.entries(DG), w = async () => { while (q.length) { const [n, c] = q.shift(); await one(n, c); } };
    await Promise.all([w(), w(), w()]);
    const G = {};
    for (const dong in RAW) {
      const cnt = {}; RAW[dong].forEach(r => { cnt[r[0]] = (cnt[r[0]] || 0) + 1; });
      O.names[dong] = Object.entries(cnt).sort((a, b) => b[1] - a[1]).map(([n, c]) => n + c).join(',');
      for (const r of RAW[dong]) {
        const id = (NM[dong] || {})[r[0].trim()]; if (!id) continue;
        let best = null, bd = 9; for (const [k, a] of K[id]) { const dd = Math.abs(a - r[1]); if (dd < bd) { bd = dd; best = k; } }
        if (!WIDE.has(id) && bd > 2.6) continue;
        const key = id + '|' + best, p = Math.round(r[4] / 100) / 100, fl = r[3].replace(/\s+/g, ''), dg = r[2].replace(/[;,=\s]/g, ''), sig = dg + '|' + fl.split('/')[0] + '|' + p;
        const g = G[key] = G[key] || new Map(), old = g.get(sig);
        if (!old || (/-$/.test(old[2]) && !/-$/.test(fl))) g.set(sig, [p, dg, fl]);
      }
    }
    let cs = 0, ni = 0, nt = 0;
    O.lines = Object.keys(G).sort().map(key => {
      const it = [...G[key].values()].sort((a, b) => a[0] - b[0]), ps = it.map(x => x[0]), top = it.slice(0, 8);
      nt += it.length; top.forEach(x => { cs += Math.round(x[0] * 100); ni++; }); cs += Math.round(ps[0] * 100) + Math.round(ps[ps.length - 1] * 100) + it.length;
      const md = med(ps), kept = md <= 5 ? ps : ps.filter(p => p >= md * .8 && p <= md * 1.2); // 중앙값에서 20% 넘게 벗어난 호가 제외(중앙값 5억 이하는 그대로)
      return key + '=' + ps[0] + ',' + ps[ps.length - 1] + ',' + it.length + ',' + Math.round(md * 1000) / 1000 + ',' + kept[0] + ',' + kept[kept.length - 1] + ';' + top.map(x => x.join(',')).join(';');
    });
    O.meta = { keys: O.lines.length, cs, ni, nt }; O.end = 1;
  })();
  return 'started';
})();
