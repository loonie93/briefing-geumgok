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

def load():
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page()
        pg.goto((ROOT / 'index.html').as_uri(), wait_until='domcontentloaded')
        pg.wait_for_function('typeof window.__seo==="function"', timeout=30000)
        d = pg.evaluate('window.__seo()')
        # 매물 호가 알림용 공개 자료: 평형별 적정 거래가격와 이번 주 매물 가격 (서버가 알림 조건과 대조)
        mk = pg.evaluate('window.__market ? window.__market() : null')
        if mk: (ROOT / 'market.json').write_text(json.dumps(mk, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        b.close(); return d

CSS = """*{box-sizing:border-box}body{margin:0;font-family:Pretendard,-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;color:#141614;background:#fff;line-height:1.55;word-break:keep-all}
a{color:inherit}.w{max-width:760px;margin:0 auto;padding:0 18px 56px}header{display:flex;justify-content:space-between;align-items:center;padding:14px 0;border-bottom:1px solid #e6e8e6}
header a{font-weight:800;font-size:19px;text-decoration:none}header a.b{font-size:14px;font-weight:700;border:1px solid #d5d8d5;border-radius:99px;padding:8px 14px}
.bc{font-size:13px;color:#6b716c;margin:16px 0 4px}.bc a{text-decoration:none}h1{font-size:27px;line-height:1.3;margin:4px 0 6px;letter-spacing:-.02em}h2{font-size:19px;margin:34px 0 10px}
.meta{color:#6b716c;font-size:15px;margin:0 0 6px}.lead{font-size:16px;margin:14px 0 0}
.card{border:1px solid #e6e8e6;border-radius:16px;padding:16px;margin:12px 0}.card h3{margin:0 0 10px;font-size:18px;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}.card h3 small{font-size:13px;color:#6b716c;font-weight:500}
.vp{font-size:13px;font-weight:800;border-radius:99px;padding:4px 10px;background:#eef1ee}.g{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.g div{background:#f5f6f5;border-radius:12px;padding:10px}.g span{display:block;font-size:12.5px;color:#6b716c}.g b{font-size:18px;font-variant-numeric:tabular-nums}.g .m b{color:#1d4ed8}
dl{display:grid;grid-template-columns:auto 1fr;gap:6px 14px;margin:12px 0 0;font-size:14.5px}dt{color:#6b716c}dd{margin:0;text-align:right;font-variant-numeric:tabular-nums}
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
<meta property="og:type" content="article"><meta property="og:site_name" content="부리핑"><meta property="og:url" content="{url}"><meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}"><meta property="og:image" content="{SITE}/og-image.png"><meta property="og:locale" content="ko_KR"><meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/icon-180.png">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<style>{CSS}</style>{'<script type="application/ld+json">'+json.dumps(ld,ensure_ascii=False).replace('</','<\\/')+'</script>' if ld else ''}
</head><body><div class="w"><header><a href="/">부리핑</a><a class="b" href="/">앱 열기</a></header>
{body}
<p class="note">부리핑의 적정 거래가는 국토교통부 실거래가를 바탕으로 한 참고용 추정치이며, 투자 권유나 감정평가가 아닙니다. 실제 거래 전에는 현장과 등기, 대출 조건을 직접 확인하세요.</p></div></body></html>"""

def build():
    d = load(); L = d['list']; y, m, dd = d['today']; asof = f'{y}년 {m}월 {dd}일'; iso = f'{y:04d}-{m:02d}-{dd:02d}'
    out = ROOT / 'apt'
    if out.exists(): shutil.rmtree(out)
    out.mkdir()
    urls = ['/', '/apt/']
    for c in L:
        sz = [s for s in c['sizes'] if s['e']]
        main = max(sz, key=lambda s: s['e']['n1']) if sz else None
        info = ' · '.join(x for x in [f"{gu(c)} {dong(c)}", f"{c['yr']}년 준공" if c.get('yr') else '', f"{c['hh']:,}세대" if c.get('hh') else ''] if x)
        title = f"{c['name']} 적정 거래가·실거래가 | 부리핑"
        if main:
            e = main['e']
            desc = f"{c['name']} {main['py']}평 적정 거래가 {eok(e['base'])}(구간 {eok(e['lo'])}~{eok(e['hi'])}), 적정 거래가격 {eok(e['rec'])}" + (f", 최저 호가 {eok(main['ask'][0])}" if main['ask'] else '') + f". {asof} 기준 실거래가 확인."
            lead = f"{asof} 기준 {c['name']} {main['py']}평(전용 {main['ar']}㎡)의 적정 거래가는 <b>{eok(e['base'])}</b>, 적정 구간은 {eok(e['lo'])}~{eok(e['hi'])}입니다." + (f" 현재 가장 싼 매물 호가는 {eok(main['ask'][0])}로, 부리핑 판정은 <b>{esc(main['v'])}</b>입니다." if main['ask'] and main['v'] else '')
        else:
            desc = f"{c['name']} 실거래가. {info}. {asof} 기준."
            lead = f"{c['name']}은 최근 실거래가 적어 적정 거래가를 계산하지 못했습니다. 실거래는 앱에서 확인할 수 있습니다."
        cards = ''
        for s in c['sizes']:
            e = s['e']; app = f"/#d-{c['id']}-{s['k']}"
            head = f"<h3><span>{s['py']}평 <small>전용 {esc(s['ar'])}㎡</small></span>{f'''<span class=\"vp\">{esc(s['v'])}</span>''' if s['v'] else ''}</h3>"
            if e:
                grid = f"<div class=\"g\"><div class=\"m\"><span>적정 거래가</span><b>{eok(e['base'])}</b></div><div class=\"m\"><span>적정 거래가격</span><b>{eok(e['rec'])}</b></div><div><span>적정 구간</span><b>{eok(e['lo'])}~{eok(e['hi'])}</b></div></div>"
                rows = f"<dt>적정 구간</dt><dd>{eok(e['lo'])} ~ {eok(e['hi'])}</dd><dt>최대 매수가격</dt><dd>{eok(e['maxb'])}</dd>"
                if s['ask']: rows += f"<dt>매물 호가</dt><dd>{eok(s['ask'][0])} ~ {eok(s['ask'][1])} ({s['ask'][2]}건)</dd>"
                rows += f"<dt>역대 최고가</dt><dd>{eok(e['max'])} ({esc(e['maxD'])})</dd><dt>최근 1년 거래</dt><dd>{e['n1']}건 · 신뢰도 {esc(e['conf'])}</dd>"
            else:
                grid = ''; rows = (f"<dt>매물 호가</dt><dd>{eok(s['ask'][0])} ~ {eok(s['ask'][1])}</dd>" if s['ask'] else '') + '<dt>적정 거래가</dt><dd>실거래 부족으로 계산 안 됨</dd>'
            cards += f"<div class=\"card\">{head}{grid}<dl>{rows}</dl><a class=\"btn\" href=\"{app}\">{s['py']}평 차트·실거래 보기</a></div>"
        tr = sorted([(t[0], s['py'], t[1], t[2]) for s in c['sizes'] for t in s['tr']], reverse=True)[:12]
        trh = ('<h2>최근 실거래가</h2><table><tr><th>계약일</th><th>평형</th><th>층</th><th>거래가</th></tr>' + ''.join(f"<tr><td>{esc(a)}</td><td>{b}평</td><td>{f}층</td><td><b>{eok(p)}</b></td></tr>" for a, b, f, p in tr) + '</table>') if tr else ''
        near = [x for x in L if x['rg'] == c['rg'] and x['id'] != c['id']][:12]
        nh = ('<h2>' + esc(dong(c)) + ' 다른 단지</h2><ul class="l">' + ''.join(f"<li><a href=\"/apt/{x['id']}/\">{esc(x['name'])}<small>{x['yr'] or ''}{'년' if x['yr'] else ''}{' · '+format(x['hh'],',')+'세대' if x.get('hh') else ''}</small></a></li>" for x in near) + '</ul>') if near else ''
        body = f"""<p class="bc"><a href="/">부리핑</a> › <a href="/apt/">단지 목록</a> › {esc(dong(c))}</p>
<h1>{esc(c['name'])} 적정 거래가</h1><p class="meta">{esc(info)}</p><p class="meta">{esc(c['road'])} · {asof} 기준</p><p class="lead">{lead}</p>
<h2>평형별 적정 거래가</h2>{cards}{trh}
<h2>적정 거래가란</h2><p>국토교통부 실거래와 한국부동산원 주간 아파트 매매가격지수를 바탕으로 부리핑이 매주 산출하는 값입니다. 당사자끼리 신고한 직거래와 시세에서 크게 벗어난 거래는 계산에서 제외합니다.</p>{nh}"""
        ld = {'@context': 'https://schema.org', '@graph': [
            {'@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': 1, 'name': '부리핑', 'item': SITE + '/'}, {'@type': 'ListItem', 'position': 2, 'name': '단지 목록', 'item': SITE + '/apt/'}, {'@type': 'ListItem', 'position': 3, 'name': c['name'], 'item': f"{SITE}/apt/{c['id']}/"}]},
            {'@type': 'ApartmentComplex', 'name': c['name'], 'url': f"{SITE}/apt/{c['id']}/", 'address': {'@type': 'PostalAddress', 'addressCountry': 'KR', 'addressRegion': '경기도', 'addressLocality': gu(c), 'streetAddress': c['road']}, **({'numberOfAccommodationUnits': c['hh']} if c.get('hh') else {})}]}
        p = out / c['id']; p.mkdir()
        (p / 'index.html').write_text(page(title, desc, f"/apt/{c['id']}/", body, ld), encoding='utf-8')
        urls.append(f"/apt/{c['id']}/")
    groups = {}
    for c in L: groups.setdefault((gu(c), dong(c)), []).append(c)
    gb = ''.join(f"<h2>{esc(g)} {esc(dn)}</h2><ul class=\"l\">" + ''.join(f"<li><a href=\"/apt/{x['id']}/\">{esc(x['name'])}<small>{' · '.join(str(s['py'])+'평' for s in x['sizes'][:5])}</small></a></li>" for x in cs) + '</ul>' for (g, dn), cs in sorted(groups.items()))
    (out / 'index.html').write_text(page('분당·수지·기흥 아파트 적정 거래가 단지 목록 | 부리핑', f'분당구와 용인 수지·기흥 {len(L)}개 아파트 단지의 적정 거래가, 실거래가를 단지별로 확인하세요. {asof} 기준.', '/apt/', f"<h1>단지별 적정 거래가</h1><p class=\"meta\">{len(L)}개 단지 · {asof} 기준</p>{gb}"), encoding='utf-8')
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
