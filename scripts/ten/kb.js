/* KB시세 수집 (ten.co.kr 시세조회). 브라우저에서 https://sub2.tencom.co.kr/etc/index.aspx?mgbn=0302 를 연 뒤
   make_js.py 가 만들어 준 전체 코드를 그 페이지에서 실행한다. 끝나면 window.KBOUT 에 결과가 담긴다.
   KBOUT = {end:1, date:'YYYY.MM.DD', lines:['단지ID|평형키=하한,평균,상한', ...], miss:[...], err:[...]}  (단위: 억 원) */
(() => {
  const SPEC = `__SPEC__`;
  const CITY = { 동천동: '12', 마북동: '12', 보정동: '12', 죽전동: '12' }; // 나머지는 성남시(06)
  const SKIP = new Set(['hdht|179']); // 같은 면적대에 다른 타입이 섞여 값이 어긋나는 평형
  const T = SPEC.trim().split('\n').filter(l => l && !l.startsWith('#')).map(l => {
    const [id, dong, kb, , ks] = l.split('\t');
    return { id, dong, kb, keys: ks.split(',').map(x => { const [k, a] = x.split('@'); return [k, +a]; }) };
  });
  const N = 'Contentcontainer1$ctl00$Contents$ctl00$';
  const dec = async (r, cs) => new TextDecoder(cs || ((r.headers.get('content-type') || '').match(/charset=([\w-]+)/i) || [])[1] || 'utf-8').decode(await r.arrayBuffer());
  const gd = async (chk, t) => { const s = await dec(await fetch('//sub2.tencom.co.kr//Modules/GetData3.aspx?chk=' + chk + '&Tcode=' + t, { credentials: 'include' })); const c = [...s.matchAll(/code\[\d+\]='([^']*)'/g)].map(m => m[1]), v = [...s.matchAll(/val\[\d+\]='([^']*)'/g)].map(m => m[1]); return c.map((x, i) => [x, v[i]]); };
  const query = async (s1, s2, s3, s4) => {
    const f = document.forms[0], p = new URLSearchParams();
    p.set('__VIEWSTATE', f.__VIEWSTATE.value); p.set('__VIEWSTATEGENERATOR', f.__VIEWSTATEGENERATOR.value);
    [s1, s2, s3, s4, '', ''].forEach((v, i) => p.set(N + 'comTcode$S' + (i + 1), v)); p.set(N + 'btnSubmit', '조 회');
    const html = await dec(await fetch(location.href, { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: p.toString(), credentials: 'include' }), 'euc-kr');
    const d = new DOMParser().parseFromString(html, 'text/html'), date = (d.body.textContent.match(/시세기준일\s*:\s*([\d.]+)/) || [])[1], rows = []; let cur = '';
    d.querySelectorAll('table tr').forEach(tr => { const c = [...tr.querySelectorAll('td')].map(td => td.textContent.trim()); if (c.length === 11) { cur = c[0]; rows.push([cur, ...c.slice(1)]); } else if (c.length === 10) rows.push([cur, ...c]); });
    return { date, rows };
  };
  const num = s => parseFloat(String(s).replace(/,/g, '')), eok = v => Math.round(v / 100) / 100;
  const O = window.KBOUT = { end: 0, date: null, lines: [], miss: [], err: [], done: [] };
  (async () => {
    const dongs = [...new Set(T.map(t => t.dong))];
    for (const dong of dongs) {
      try {
        const s2 = CITY[dong] || '06', dl = await gd('SS2', '02' + s2), dc = (dl.find(x => x[1] === dong) || [])[0];
        if (!dc) { O.err.push(dong + ': 동 코드 없음'); continue; }
        const all = [];
        for (const v of await gd('SS3', '02' + s2 + dc)) { const q = await query('02', s2, dc, v[0]); if (q.date) O.date = q.date; all.push(...q.rows); }
        for (const t of T.filter(t => t.dong === dong)) {
          if (t.kb === '-') continue;
          const rows = all.filter(r => t.kb[0] === '^' ? r[0].startsWith(t.kb.slice(1)) : r[0] === t.kb);
          if (!rows.length) { O.miss.push(t.id + ': KB 단지명 "' + t.kb + '" 없음'); continue; }
          for (const [k, a] of t.keys) {
            const key = t.id + '|' + k; if (SKIP.has(key)) continue;
            const c = rows.filter(r => Math.abs(parseFloat(r[1]) - a) <= 0.8); if (!c.length) continue;
            let v;
            if (t.kb[0] === '^') v = [eok(Math.min(...c.map(r => num(r[2])))), eok(c.reduce((s, r) => s + num(r[3]), 0) / c.length), eok(Math.max(...c.map(r => num(r[4]))))];
            else { const b = c.sort((x, y) => Math.abs(parseFloat(x[1]) - a) - Math.abs(parseFloat(y[1]) - a))[0]; v = [eok(num(b[2])), eok(num(b[3])), eok(num(b[4]))]; }
            O.lines.push(key + '=' + v.join(','));
          }
        }
        O.done.push(dong);
      } catch (e) { O.err.push(dong + ': ' + e); }
    }
    O.end = 1;
  })();
  return 'started';
})();
