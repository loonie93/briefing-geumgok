#!/usr/bin/env python3
"""텐(ten.co.kr) 매매 확인매물과 KB시세를 브라우저 없이 받아 kb.txt, w.txt, meta.json 으로 저장한다.
kb.js / listings.js 와 같은 규칙이다(서버에서 돌릴 때 쓴다).

사용: pip install requests beautifulsoup4 && python3 scripts/ten/fetch_ten.py <출력 폴더>
"""
import concurrent.futures as cf, json, os, re, statistics, sys, time
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36',
      'Accept-Language': 'ko-KR,ko;q=0.9'}
KB_URL = 'https://sub2.tencom.co.kr/etc/index.aspx?mgbn=0302'
GD_URL = 'https://sub2.tencom.co.kr//Modules/GetData3.aspx'
LIST_URL = 'https://nhp.ten.co.kr/Pages/maemul/maemul_List.aspx?rletTypeNm=' + quote('아파트') + '&cortarNo='
CITY = {'동천동': '12', '마북동': '12', '보정동': '12', '죽전동': '12'}  # 나머지는 성남시(06)
SKIP = {'hdht|179'}
WIDE = {'hy5'}
DG = {'구미동': '4113511400', '금곡동': '4113511100', '백현동': '4113511000', '분당동': '4113510100', '삼평동': '4113510900',
      '서현동': '4113510500', '수내동': '4113510200', '야탑동': '4113510700', '이매동': '4113510600', '정자동': '4113510300',
      '동천동': '4146510300', '죽전동': '4146510200', '마북동': '4146311300', '보정동': '4146311800'}
N = 'Contentcontainer1$ctl00$Contents$ctl00$'


def spec():
    T = []
    for l in open(os.path.join(HERE, 'spec.tsv'), encoding='utf-8'):
        l = l.rstrip('\n')
        if not l or l.startswith('#'): continue
        i, dong, kb, nm, ks = l.split('\t')
        T.append({'id': i, 'dong': dong, 'kb': kb, 'nm': nm, 'keys': [(k, float(a)) for k, a in (x.split('@') for x in ks.split(','))]})
    return T


class Blocked(Exception):
    """접속을 막았거나 그만 오라는 응답. 다시 시도하지 않고 수집 전체를 멈춘다."""


BLOCK_WORDS = ('접근이 차단', '접속이 차단', '비정상적인 접근', '자동화된 접근', '크롤링', 'captcha', 'Access Denied')


def req(s, method, url, **kw):
    for n in range(2):
        try:
            r = s.request(method, url, timeout=(10, 40), **kw)
            if r.status_code in (401, 403, 429): raise Blocked(f'HTTP {r.status_code}')
            if r.status_code == 200:
                head = r.content[:3000].decode('utf-8', 'replace') + r.content[:3000].decode('euc-kr', 'replace')
                if len(r.content) < 3000 and any(w.lower() in head.lower() for w in BLOCK_WORDS): raise Blocked('차단·경고 안내로 보이는 화면')
                time.sleep(.4)  # 천천히 받는다
                return r
            err = f'HTTP {r.status_code}'
        except requests.RequestException as e:
            err = str(e)
        time.sleep(2 + 3 * n)
    raise RuntimeError(f'{url[:80]} 실패: {err}')


def text(r, enc=None):
    m = re.search(r'charset=([\w-]+)', r.headers.get('content-type', ''), re.I)
    return r.content.decode(enc or (m.group(1) if m else 'utf-8'), 'replace')


num = lambda x: float(str(x).replace(',', ''))
eok = lambda v: round(v / 100 + 1e-9) / 100
g = lambda v: ('%.3f' % v).rstrip('0').rstrip('.')


def fetch_kb(T):
    s = requests.Session(); s.headers.update(UA)
    d = BeautifulSoup(text(req(s, 'GET', KB_URL)), 'html.parser')
    vs = d.find('input', {'name': '__VIEWSTATE'})['value']; vg = d.find('input', {'name': '__VIEWSTATEGENERATOR'})['value']

    def gd(chk, t):
        x = text(req(s, 'GET', GD_URL, params={'chk': chk, 'Tcode': t}))
        return list(zip(re.findall(r"code\[\d+\]='([^']*)'", x), re.findall(r"val\[\d+\]='([^']*)'", x)))

    def query(s2, s3, s4):
        data = {'__VIEWSTATE': vs, '__VIEWSTATEGENERATOR': vg, N + 'btnSubmit': '조 회'}
        for i, v in enumerate(['02', s2, s3, s4, '', '']): data[N + 'comTcode$S%d' % (i + 1)] = v
        h = text(req(s, 'POST', KB_URL, data=data), 'euc-kr')
        dd = BeautifulSoup(h, 'html.parser'); m = re.search(r'시세기준일\s*:\s*([\d.]+)', dd.get_text()); rows = []; cur = ''
        for tr in dd.find_all('tr'):
            c = [td.get_text().strip() for td in tr.find_all('td')]
            if len(c) == 11: cur = c[0]; rows.append([cur] + c[1:])
            elif len(c) == 10: rows.append([cur] + c)
        return (m.group(1) if m else None), rows

    lines, miss, date = [], [], None
    for dong in dict.fromkeys(t['dong'] for t in T):
        s2 = CITY.get(dong, '06'); dc = next((c for c, v in gd('SS2', '02' + s2) if v == dong), None)
        if not dc: raise RuntimeError(dong + ': 동 코드 없음')
        allrows = []
        for vc, _ in gd('SS3', '02' + s2 + dc):
            dt, rows = query(s2, dc, vc); date = dt or date; allrows += rows
        for t in (t for t in T if t['dong'] == dong):
            if t['kb'] == '-': continue
            rows = [r for r in allrows if (r[0].startswith(t['kb'][1:]) if t['kb'][0] == '^' else r[0] == t['kb'])]
            if not rows: miss.append(f"{t['id']}: KB 단지명 \"{t['kb']}\" 없음"); continue
            for k, a in t['keys']:
                key = t['id'] + '|' + k
                if key in SKIP: continue
                c = [r for r in rows if abs(float(r[1]) - a) <= 0.8]
                if not c: continue
                if t['kb'][0] == '^': v = [eok(min(num(r[2]) for r in c)), eok(sum(num(r[3]) for r in c) / len(c)), eok(max(num(r[4]) for r in c))]
                else: b = min(c, key=lambda r: abs(float(r[1]) - a)); v = [eok(num(b[2])), eok(num(b[3])), eok(num(b[4]))]
                lines.append(key + '=' + ','.join(g(x) for x in v))
    return date, lines, miss


def form(d, extra):
    p = {}
    for e in d.select('form input, form select'):
        nm = e.get('name')
        if not nm: continue
        t = (e.get('type') or '').lower()
        if t in ('submit', 'button', 'image'): continue
        if t in ('radio', 'checkbox') and not e.has_attr('checked'): continue
        p[nm] = (e.get('value') or '') if e.name == 'input' else ''
    p.update(extra); return p


def crawl_dong(code):
    s = requests.Session(); s.headers.update(UA); u = LIST_URL + code
    d = BeautifulSoup(text(req(s, 'GET', u)), 'html.parser')
    d = BeautifulSoup(text(req(s, 'POST', u, data=form(d, {'ctl00$Content$rbtlTradeTypeCode2': 'A1', 'ctl00$Content$btnSearch': '조 회'}))), 'html.parser')
    acc = []; prev = None
    for n in range(1, 301):
        rs = [[re.sub(r'\s+', ' ', td.get_text()).strip() for td in tr.find_all('td')] for tr in d.find_all('tr') if tr.find('td', class_='SaleType')]
        sig = (rs[0], len(rs), rs[-1]) if rs else None
        if not rs or sig == prev: break
        prev = sig
        for r in rs:
            m = re.search(r'전용면적\s*([\d.]+)', r[4])
            acc.append((r[3].strip(), float(m.group(1)) if m else 0.0, r[5], r[6], num(r[7].split(' ')[0])))
        pages = [int(m.group(1)) for a in d.select('a.page-link') for m in [re.search(r",'(\d+)'\)", a.get('href') or '')] if m]
        if n + 1 not in pages: break
        d = BeautifulSoup(text(req(s, 'POST', u, data=form(d, {'__EVENTTARGET': 'ctl00$Content$ctl00', '__EVENTARGUMENT': str(n + 1)}))), 'html.parser')
    return acc


def fetch_listings(T):
    NM = {}; K = {t['id']: t['keys'] for t in T}
    for t in T:
        if t['nm'] != '-': NM.setdefault(t['dong'], {})[t['nm']] = t['id']
    with cf.ThreadPoolExecutor(3) as ex:
        RAW = dict(zip(DG, ex.map(crawl_dong, DG.values())))
    G = {}
    for dong, rows in RAW.items():
        for name, area, dg, fl, price in rows:
            i = NM.get(dong, {}).get(name)
            if not i: continue
            best, bd = min(((k, abs(a - area)) for k, a in K[i]), key=lambda x: x[1])
            if i not in WIDE and bd > 2.6: continue
            p = round(price / 100 + 1e-9) / 100; fl = re.sub(r'\s+', '', fl); dg = re.sub(r'[;,=\s]', '', dg)
            sig = (dg, fl.split('/')[0], p); m = G.setdefault(i + '|' + best, {}); old = m.get(sig)
            if not old or (old[2].endswith('-') and not fl.endswith('-')): m[sig] = (p, dg, fl)
    lines = []; cs = ni = nt = 0
    for key in sorted(G):
        it = sorted(G[key].values(), key=lambda x: x[0]); ps = [x[0] for x in it]; top = it[:8]; nt += len(it)
        for x in top: cs += round(x[0] * 100); ni += 1
        cs += round(ps[0] * 100) + round(ps[-1] * 100) + len(it)
        md = statistics.median(ps); kept = ps if md <= 5 else [p for p in ps if md * .8 <= p <= md * 1.2]  # 중앙값에서 20% 넘게 벗어난 호가 제외(중앙값 5억 이하는 그대로)
        lines.append('%s=%s,%s,%d,%s,%s,%s;%s' % (key, g(ps[0]), g(ps[-1]), len(it), g(round(md * 1000) / 1000), g(kept[0]), g(kept[-1]), ';'.join('%s,%s,%s' % (g(x[0]), x[1], x[2]) for x in top)))
    return lines, {'keys': len(lines), 'cs': cs, 'ni': ni, 'nt': nt, 'raw': {k: len(v) for k, v in RAW.items()}}


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else '.'; os.makedirs(out, exist_ok=True); T = spec()
    try:
        date, kb, miss = fetch_kb(T)
    except Blocked as e:
        print(f'::warning title=KB시세 접속 거절::{e}'); date, kb, miss = None, [], ['KB시세 접속 거절(' + str(e) + ')']
    except Exception as e:  # 시세조회 서버는 해외에서 접속이 막혀 있을 수 있다. 그때는 매물만 받는다.
        print('KB시세를 받지 못함:', str(e)[:200]); date, kb, miss = None, [], ['KB시세 접속 실패']
    print('KB시세', len(kb), '개 평형, 시세기준일', date, '· 못 찾은 단지', miss)
    try:
        lines, meta = fetch_listings(T)
    except Blocked as e:
        print(f'::error title=텐 수집 중단::텐이 접속을 막았거나 경고를 보낸 것 같아요({e}). 다시 시도하지 않고 멈췄어요. 이번 주 매물은 반영하지 않아요.')
        sys.exit(3)
    print('매물', meta)
    open(os.path.join(out, 'kb.txt'), 'w', encoding='utf-8').write('\n'.join(kb) + '\n')
    open(os.path.join(out, 'w.txt'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    meta.update(kbdate=(date or '').replace('.', '-'), kb=len(kb), miss=miss)
    json.dump(meta, open(os.path.join(out, 'meta.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    if len(kb) < 200: meta['kbdate'] = ''; json.dump(meta, open(os.path.join(out, 'meta.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    if meta['keys'] < 100: sys.exit('수집된 매물이 너무 적습니다. 반영하지 않습니다.')


if __name__ == '__main__':
    main()
