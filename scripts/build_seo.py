#!/usr/bin/env python3
"""단지별 정적 페이지(/apt/<id>/)와 sitemap.xml 생성.
index.html 을 헤드리스 브라우저로 열어 앱과 같은 계산 결과(window.__seo())를 읽어 옵니다.
사용: pip install playwright && playwright install chromium && python3 scripts/build_seo.py
"""
import html, json, pathlib, shutil, sys
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = 'https://buriping.com'
esc = lambda s: html.escape(str(s), quote=True)

def eok(v):
    if v is None: return '-'
    s = f'{round(v*100)/100:.2f}'.rstrip('0').rstrip('.')
    return s + '억'

import contextlib, functools, http.server, threading

@contextlib.contextmanager
def app_page():
    """index.html 을 작은 로컬 서버로 열어 실제 앱과 같은 자료(지수·지역 파일)를 읽게 한다."""
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT)); h.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), h); threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(); pg = b.new_page(); pg.set_default_timeout(180000)
            pg.route(lambda u: not u.startswith('http://127.0.0.1'), lambda r: r.abort())  # 바깥 서버(접수·지도)는 부르지 않는다
            pg.goto(f'http://127.0.0.1:{srv.server_address[1]}/index.html', wait_until='domcontentloaded')
            pg.wait_for_function('typeof window.__seoRg==="function"', timeout=30000)
            pg.wait_for_timeout(2500)  # 주간 지수 등이 읽힐 시간
            yield pg; b.close()
    finally: srv.shutdown()

SIDO = {'서울': '서울특별시', '경기': '경기도', '인천': '인천광역시'}

def load():
    """추천 단지 + 수도권 지역 파일의 모든 단지. 각 단지에 gu(시·구), dong(동), rk(지역 코드), sido 를 붙인다."""
    with app_page() as pg:
        d = pg.evaluate('window.__seo()')
        mk = pg.evaluate('window.__market ? window.__market() : null')
        if mk: (ROOT / 'market.json').write_text(json.dumps(mk, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        regs = pg.evaluate('window.__seoIdx()')
        rn = {k: (sd, nm) for k, sd, nm in regs}
        for c in d['list']:
            c['rk'] = c['L']; c['sido'] = rn.get(c['L'], ('경기', ''))[0]; c['gu'] = rn.get(c['L'], ('', gu(c)))[1]; c['dong'] = dong(c); c['cur'] = 1
        for k, sd, nm in regs:
            try: rows = pg.evaluate('k=>window.__seoRg(k)', k)
            except Exception as e: print(f'  {k} {nm}: 읽지 못함 ({str(e)[:80]})'); continue
            for c in rows:
                c['rk'] = k; c['sido'] = sd; c['gu'] = nm; c['dong'] = c['dg']
                for z in c['sizes']: z['tr'] = [[f"20{str(t[0])[:2]}-{str(t[0])[2:4]}-{str(t[0])[4:6]}" if isinstance(t[0], int) else t[0], t[1], t[2]] for t in z['tr']]
            d['list'] += rows
        d['regs'] = regs
        return d

CSS = """*{box-sizing:border-box}body{margin:0;font-family:Pretendard,-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;color:#141614;background:#fff;line-height:1.55;word-break:keep-all}
a{color:inherit}.w{max-width:760px;margin:0 auto;padding:0 18px 56px}header{display:flex;justify-content:space-between;align-items:center;padding:14px 0;border-bottom:1px solid #e6e8e6}
header a{font-weight:800;font-size:19px;text-decoration:none}header a.b{font-size:14px;font-weight:700;border:1px solid #d5d8d5;border-radius:99px;padding:8px 14px}
.bc{font-size:13px;color:#6b716c;margin:16px 0 4px}.bc a{text-decoration:none}h1{font-size:27px;line-height:1.3;margin:4px 0 6px;letter-spacing:-.02em}h2{font-size:19px;margin:34px 0 10px}
.meta{color:#6b716c;font-size:15px;margin:0 0 6px}.lead{font-size:16px;margin:14px 0 0}
.card{border:1px solid #e6e8e6;border-radius:16px;padding:16px;margin:12px 0}.card h3{margin:0 0 10px;font-size:18px;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}.card h3 small{font-size:13px;color:#6b716c;font-weight:500}
.vp{font-size:13px;font-weight:800;border-radius:99px;padding:4px 10px;background:#eef1ee}.g{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.g div{background:#f5f6f5;border-radius:12px;padding:10px}.g span{display:block;font-size:12.5px;color:#6b716c}.g b{font-size:18px;font-variant-numeric:tabular-nums}.g .m b{color:#1d4ed8}
dl{display:grid;grid-template-columns:auto 1fr;gap:6px 14px;margin:12px 0 0;font-size:14.5px}dt{color:#6b716c}dd{margin:0;text-align:right;font-variant-numeric:tabular-nums}
.b2{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:12px}.b2 a{display:block;border-radius:14px;padding:11px 12px;color:#fff;font-weight:800;font-size:14.5px;text-decoration:none}.b2 small{display:block;font-size:11.5px;font-weight:700;opacity:.9;margin-bottom:1px}.b2 .bb{background:#0f9f7a}.b2 .bs{background:#2f6fed}
.btn{display:block;text-align:center;background:#141614;color:#fff;font-weight:800;border-radius:14px;padding:14px;text-decoration:none;margin-top:12px}
table{width:100%;border-collapse:collapse;font-size:14.5px}th,td{padding:9px 6px;border-bottom:1px solid #e6e8e6;text-align:right;font-variant-numeric:tabular-nums}th:first-child,td:first-child{text-align:left}th{font-size:12.5px;color:#6b716c;font-weight:600}
ul.l{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px}ul.l a{display:block;border:1px solid #e6e8e6;border-radius:12px;padding:10px 12px;text-decoration:none;font-weight:700;font-size:15px}ul.l small{display:block;font-weight:500;color:#6b716c;font-size:12.5px}
.note{font-size:13px;color:#6b716c;margin-top:28px}@media(max-width:480px){h1{font-size:23px}.g b{font-size:16px}}
@media(prefers-color-scheme:dark){body{background:#0e0f0e;color:#f1f3f1}header,.card,th,td,ul.l a{border-color:#2a2d2a}.g div{background:#1a1c1a}.vp{background:#232623}.btn{background:#f1f3f1;color:#0e0f0e}.g .m b{color:#8fb4ff}header a.b{border-color:#3a3d3a}}"""

def gu(c):
    if c['city'] == '성남': return '성남시 분당구'
    return '용인시 기흥구' if c['rg'] in ('마북', '보정') else '용인시 수지구'
def dong(c): return c['rg'] if c['rg'].endswith('동') else c['rg'] + '동'

def page(title, desc, path, body, ld=None):
    url = f'{SITE}{path}'
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><meta name="description" content="{esc(desc)}"><link rel="canonical" href="{url}">
<meta property="og:type" content="article"><meta property="og:site_name" content="부리핑"><meta property="og:url" content="{url}"><meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}"><meta property="og:image" content="{SITE}/og-image.png?v=5"><meta property="og:locale" content="ko_KR"><meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/icon-180.png">
<link rel="stylesheet" href="/apt/a.css"><script src="/apt.js" defer></script>{'<script type="application/ld+json">'+json.dumps(ld,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')+'</script>' if ld else ''}
</head><body><div class="w"><header><a href="/">부리핑</a><a class="b" href="/">앱 열기</a></header>
{body}
<p class="note">부리핑의 적정 거래가는 국토교통부 실거래가를 바탕으로 한 참고용 추정치이며, 투자 권유나 감정평가가 아닙니다. 실제 거래 전에는 현장과 등기, 대출 조건을 직접 확인하세요.</p>
<p class="note" style="margin-top:14px;padding-top:12px;border-top:1px solid #e6e8e6"><b style="color:#111412">부리핑공인중개사사무소</b><br>대표 황효석<br>개설등록번호 제41135-2026-00091호<br>사업자등록번호 490-04-04037<br>경기도 성남시 분당구 돌마로68, 705호 A122<br>전화 <a href="tel:01073558862" style="color:inherit">010-7355-8862</a> · 이메일 <a href="mailto:spaceandco@naver.com" style="color:inherit">spaceandco@naver.com</a> · <a href="/terms.html" style="color:inherit">이용약관</a> · <a href="/privacy.html" style="color:inherit">개인정보처리방침</a></p></div></body></html>"""

def build():
    d = load(); L = d['list']; y, m, dd = d['today']; asof = f'{y}년 {m}월 {dd}일'; iso = f'{y:04d}-{m:02d}-{dd:02d}'
    out = ROOT / 'apt'
    if out.exists(): shutil.rmtree(out)
    out.mkdir()
    (out / 'a.css').write_text(CSS, encoding='utf-8')
    urls = ['/', '/apt/']
    byd = {}
    for c in L: byd.setdefault((c['rk'], c['dong']), []).append(c)
    for v in byd.values(): v.sort(key=lambda x: (-(x.get('cur') or 0), -(x.get('hh') or 0), x['name']))
    for c in L:
        sz = [s for s in c['sizes'] if s['e']]
        main = max(sz, key=lambda s: s['e']['n1']) if sz else None
        loc = f"{c['gu']} {c['dong']}"
        info = ' · '.join(x for x in [loc, f"{c['yr']}년 준공" if c.get('yr') else '', f"{c['hh']:,}세대" if c.get('hh') else ''] if x)
        title = f"{c['name']} 적정 거래가·실거래가 - {loc} | 부리핑"
        if main:
            e = main['e']
            desc = f"{loc} {c['name']} {main['py']}평 적정 거래가 {eok(e['base'])}(적정 구간 {eok(e['lo'])}~{eok(e['hi'])}). {asof} 기준 실거래가 확인."
            lead = f"{asof} 기준 {c['name']} {main['py']}평(전용 {main['ar']}㎡)의 적정 거래가는 <b>{eok(e['base'])}</b>, 적정 구간은 {eok(e['lo'])}~{eok(e['hi'])}입니다."
        else:
            desc = f"{c['name']} 실거래가. {info}. {asof} 기준."
            lead = f"{c['name']}은 최근 실거래가 적어 적정 거래가를 계산하지 못했습니다. 실거래는 앱에서 확인할 수 있습니다."
        cards = ''
        skip = 0 if not sz else len(c['sizes']) - len(sz)  # 계산된 평형이 하나라도 있으면 계산 안 된 평형은 줄인다
        for s in (sz or c['sizes']):
            e = s['e']; app = f"/#d-{c['id']}-{s['k']}"
            head = f"<h3><span>{s['py']}평 <small>전용 {esc(s['ar'])}㎡</small></span></h3>"
            if e:
                grid = f"<div class=\"g\"><div><span>적정 하한가</span><b>{eok(e['lo'])}</b></div><div class=\"m\"><span>적정 거래가</span><b>{eok(e['base'])}</b></div><div><span>적정 상한가</span><b>{eok(e['hi'])}</b></div></div>"
                rows = f"<dt>역대 최고가</dt><dd>{eok(e['max'])} ({esc(e['maxD'])})</dd><dt>최근 1년 거래</dt><dd>{e['n1']}건 · 신뢰도 {esc(e['conf'])}</dd>"
            else:
                grid = ''; rows = '<dt>적정 거래가</dt><dd>실거래 부족으로 계산 안 됨</dd>'
            q = f"/?d={c['id']}-{s['k']}"
            btn = (f"<div class=\"b2\"><a class=\"bb\" href=\"{q}&side=b\"><small>살 때</small>적정가·매수 조언 ›</a><a class=\"bs\" href=\"{q}&srpt=1\"><small>팔 때</small>매도 리포트 ›</a></div>" if e else f"<a class=\"btn\" href=\"{app}\">{s['py']}평 실거래 보기</a>")
            cards += f"<div class=\"card\">{head}{grid}<dl>{rows}</dl>{btn}</div>"
        tr = sorted([(t[0], s['py'], t[1], t[2]) for s in c['sizes'] for t in s['tr']], reverse=True)[:10]
        trh = ('<h2>최근 실거래가</h2><table><tr><th>계약일</th><th>평형</th><th>층</th><th>거래가</th></tr>' + ''.join(f"<tr><td>{esc(a)}</td><td>{b}평</td><td>{f}층</td><td><b>{eok(p)}</b></td></tr>" for a, b, f, p in tr) + '</table>') if tr else ''
        near = [x for x in byd[(c['rk'], c['dong'])] if x['id'] != c['id']][:12]
        nh = ('<h2>' + esc(c['dong']) + ' 다른 단지</h2><ul class="l">' + ''.join(f"<li><a href=\"/apt/{x['id']}/\">{esc(x['name'])}<small>{x['yr'] or ''}{'년' if x['yr'] else ''}{' · '+format(x['hh'],',')+'세대' if x.get('hh') else ''}</small></a></li>" for x in near) + '</ul>') if near else ''
        body = f"""<p class="bc"><a href="/">부리핑</a> › <a href="/apt/">단지 목록</a> › <a href="/apt/g/{c['rk']}/">{esc(c['gu'])}</a> › {esc(c['dong'])}</p>
<h1>{esc(c['name'])} 적정 거래가</h1><p class="meta">{esc(info)}</p><p class="meta">{esc(c['road'])} · {asof} 기준</p><p class="lead">{lead}</p>
<h2>평형별 적정 거래가</h2>{cards}{f'<p class="meta">그 밖의 평형 {skip}개는 최근 실거래가 적어 계산하지 않았습니다.</p>' if skip else ''}{trh}
<h2>적정 거래가란</h2><p>국토교통부 실거래와 한국부동산원 주간 아파트 매매가격지수를 바탕으로 부리핑이 매주 산출하는 값입니다. 당사자끼리 신고한 직거래와 시세에서 크게 벗어난 거래는 계산에서 제외합니다.</p>{nh}"""
        ld = {'@context': 'https://schema.org', '@graph': [
            {'@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': 1, 'name': '부리핑', 'item': SITE + '/'}, {'@type': 'ListItem', 'position': 2, 'name': '단지 목록', 'item': SITE + '/apt/'}, {'@type': 'ListItem', 'position': 3, 'name': c['gu'], 'item': f"{SITE}/apt/g/{c['rk']}/"}, {'@type': 'ListItem', 'position': 4, 'name': c['name'], 'item': f"{SITE}/apt/{c['id']}/"}]},
            {'@type': 'ApartmentComplex', 'name': c['name'], 'url': f"{SITE}/apt/{c['id']}/", 'address': {'@type': 'PostalAddress', 'addressCountry': 'KR', 'addressRegion': SIDO.get(c['sido'], c['sido']), 'addressLocality': c['gu'], 'streetAddress': c['road']}, **({'numberOfAccommodationUnits': c['hh']} if c.get('hh') else {})}]}
        p = out / c['id']; p.mkdir()
        (p / 'index.html').write_text(page(title, desc, f"/apt/{c['id']}/", body, ld), encoding='utf-8')
        urls.append(f"/apt/{c['id']}/")
    # 시·구별 목록(/apt/g/<지역 코드>/)과 전체 목록(/apt/)
    (out / 'g').mkdir()
    cnt = {}
    for k, sd, nm in d['regs']:
        ds = sorted((dn, cs) for (rk, dn), cs in byd.items() if rk == k)
        n = sum(len(cs) for _, cs in ds)
        if not n: continue
        cnt[k] = n
        gb = ''.join(f"<h2>{esc(dn)}</h2><ul class=\"l\">" + ''.join(f"<li><a href=\"/apt/{x['id']}/\">{esc(x['name'])}<small>{' · '.join(str(s['py'])+'평' for s in x['sizes'][:5])}</small></a></li>" for x in cs) + '</ul>' for dn, cs in ds)
        (out / 'g' / k).mkdir()
        (out / 'g' / k / 'index.html').write_text(page(f'{nm} 아파트 적정 거래가 단지 목록 | 부리핑', f'{nm} {n}개 아파트 단지의 적정 거래가와 실거래가를 단지별로 확인하세요. {asof} 기준.', f'/apt/g/{k}/', f"<p class=\"bc\"><a href=\"/\">부리핑</a> › <a href=\"/apt/\">단지 목록</a> › {esc(nm)}</p><h1>{esc(nm)} 아파트 적정 거래가</h1><p class=\"meta\">{n}개 단지 · {asof} 기준</p>{gb}"), encoding='utf-8')
        urls.append(f'/apt/g/{k}/')
    ib = ''
    for sd in ('서울', '경기', '인천'):
        rs = [(k, nm) for k, s2, nm in d['regs'] if s2 == sd and k in cnt]
        if rs: ib += f"<h2>{SIDO[sd]}</h2><ul class=\"l\">" + ''.join(f"<li><a href=\"/apt/g/{k}/\">{esc(nm)}<small>{cnt[k]:,}개 단지</small></a></li>" for k, nm in rs) + '</ul>'
    (out / 'index.html').write_text(page('수도권 아파트 적정 거래가 단지 목록 | 부리핑', f'서울·경기·인천 {len(L):,}개 아파트 단지의 적정 거래가와 실거래가를 단지별로 확인하세요. {asof} 기준.', '/apt/', f"<h1>수도권 아파트 적정 거래가</h1><p class=\"meta\">{len(L):,}개 단지 · {asof} 기준</p>{ib}"), encoding='utf-8')
    sm = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + ''.join(f"  <url><loc>{SITE}{u}</loc><lastmod>{iso}</lastmod><changefreq>weekly</changefreq></url>\n" for u in urls) + '</urlset>\n'
    (ROOT / 'sitemap.xml').write_text(sm, encoding='utf-8')
    print(f'{len(L)}개 단지 페이지 생성, sitemap {len(urls)}개 URL')

def watch():
    """관심 단지·우리 집 알림용 watch.json: 누군가 알림을 켜 둔 단지만 계산해 공개 파일로 둔다(가격 정보뿐, 누가 켰는지는 없음).
    발송 함수(supabase/functions/push)가 매일 이 파일과 기기별 '마지막으로 알린 값'을 대조한다."""
    import functools, http.server, re, threading, urllib.request
    src = (ROOT / 'index.html').read_text(encoding='utf-8')
    sb = re.search(r"const SB='([^']+)',SBK='([^']+)'", src)
    if not sb: print('watch: Supabase 주소를 찾지 못함'); return
    req = urllib.request.Request(sb.group(1) + '/rest/v1/rpc/watch_keys', data=b'{}', method='POST',
                                 headers={'apikey': sb.group(2), 'Authorization': 'Bearer ' + sb.group(2), 'Content-Type': 'application/json'})
    ids = [i for i in json.loads(urllib.request.urlopen(req, timeout=30).read()) if isinstance(i, str) and re.fullmatch(r'[A-Za-z0-9_]{1,40}', i)]
    out = {'week': None, 'c': {}}
    if ids:
        h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT)); h.log_message = lambda *a: None
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), h); threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as p:
                b = p.chromium.launch(); pg = b.new_page()
                pg.goto(f'http://127.0.0.1:{srv.server_address[1]}/index.html', wait_until='domcontentloaded')
                pg.wait_for_function('typeof window.__watch==="function"', timeout=30000)
                out = pg.evaluate('ids=>window.__watch(ids)', ids); b.close()
        finally: srv.shutdown()
    else:
        try: out['week'] = json.loads((ROOT / 'market.json').read_text(encoding='utf-8')).get('week')
        except Exception: pass
    (ROOT / 'watch.json').write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f"watch.json: 알림 대상 {len(ids)}개 단지 중 {len(out.get('c', {}))}개 계산")

def hit_all():
    """적정 거래가 적중 기록(수도권 전체, 최근 3개월): 안내 탭에 보여 줄 건수만 data/hit.json에 담는다.
    지역 파일을 fetch로 읽어야 해서 잠깐 로컬 서버를 띄운다."""
    import functools, http.server, threading
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(H, directory=str(ROOT))); threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(); pg = b.new_page(); pg.set_default_timeout(900000)
            pg.goto(f'http://127.0.0.1:{srv.server_address[1]}/index.html', wait_until='domcontentloaded')
            pg.wait_for_function('typeof window.__hitAll==="function"', timeout=30000)
            ht = pg.evaluate('window.__hitAll()'); b.close()
    finally: srv.shutdown()
    if ht and ht.get('n3', 0) >= 1000 and ht.get('rg', 0) >= 70:   # 지역을 거의 다 읽었을 때만 바꾼다
        (ROOT / 'data' / 'hit.json').write_text(json.dumps(ht, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        print(f"hit.json: 수도권 {ht['cx']}개 단지 · 최근 3개월 {ht['n3']}건 중 {ht['k3']}건")
    else: print('hit.json 건너뜀:', ht)

if __name__ == '__main__':
    if '--watch' not in sys.argv: build()   # --watch: 알림용 watch.json만 다시 만든다
    try: watch()
    except Exception as e: print('watch.json 건너뜀:', e)
    if '--watch' not in sys.argv:
        try: hit_all()
        except Exception as e: print('hit.json 건너뜀:', e)
