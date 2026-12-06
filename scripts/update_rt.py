#!/usr/bin/env python3
"""국토교통부 아파트 매매 실거래가 API → index.html 의 실거래 데이터(D) 갱신.

환경변수 MOLIT_KEY : 공공데이터포털 '국토교통부_아파트 매매 실거래가 상세 자료' 인증키
사용법  python3 scripts/update_rt.py [개월수=3]   (최근 N개월을 다시 받아 그 기간 거래를 통째로 교체)
        python3 scripts/update_rt.py --fixture dir  (테스트: dir/<LAWD>_<YYYYMM>.xml 사용)
"""
import os, re, sys, json, time, datetime, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(ROOT, 'index.html')
MAP = os.path.join(ROOT, 'data', 'rt_map.json')
LAWD = ['41135', '41465', '41463']          # 성남 분당구, 용인 수지구, 용인 기흥구
URL = 'https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev'
KST = datetime.timezone(datetime.timedelta(hours=9))
ALT = {'aptNm': '아파트', 'umdNm': '법정동', 'excluUseAr': '전용면적', 'dealYear': '년', 'dealMonth': '월',
       'dealDay': '일', 'dealAmount': '거래금액', 'floor': '층', 'cdealType': '해제여부'}


def fetch(lawd, ym, key, fixture=None):
    if fixture:
        p = os.path.join(fixture, f'{lawd}_{ym}.xml')
        return [open(p, encoding='utf-8').read()] if os.path.exists(p) else []
    k = key if '%' in key else urllib.parse.quote(key, safe='')
    out, page = [], 1
    while True:
        u = f'{URL}?serviceKey={k}&LAWD_CD={lawd}&DEAL_YMD={ym}&pageNo={page}&numOfRows=1000'
        for attempt in range(4):
            try:
                with urllib.request.urlopen(u, timeout=40) as r:
                    txt = r.read().decode('utf-8')
                break
            except Exception as e:
                if attempt == 3:
                    raise
                time.sleep(3 * (attempt + 1))
        out.append(txt)
        m = re.search(r'<totalCount>(\d+)</totalCount>', txt)
        if not m or page * 1000 >= int(m.group(1)):
            return out
        page += 1


def parse(txt):
    root = ET.fromstring(txt)
    code = root.findtext('.//resultCode')
    if code not in (None, '00', '000'):
        raise RuntimeError(f"API 오류 {code}: {root.findtext('.//resultMsg')}")
    rows = []
    for it in root.iter('item'):
        g = lambda t: (it.findtext(t) or it.findtext(ALT[t]) or '').strip()
        if g('cdealType'):                    # 해제된 거래 제외
            continue
        try:
            d = f"{int(g('dealYear')):04d}-{int(g('dealMonth')):02d}-{int(g('dealDay')):02d}"
            rows.append((g('umdNm').split()[-1], g('aptNm'), float(g('excluUseAr')), d, int(g('floor')),
                         round(int(g('dealAmount').replace(',', '')) / 1e4, 3)))
        except ValueError:
            continue
    return rows


def months(n, today):
    y, m, out = today.year, today.month, []
    for _ in range(n):
        out.append(f'{y}{m:02d}')
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


def main():
    args = sys.argv[1:]
    fixture = None
    if '--fixture' in args:
        i = args.index('--fixture'); fixture = args[i + 1]; del args[i:i + 2]
    n = int(args[0]) if args else 3
    key = os.environ.get('MOLIT_KEY', '').strip()
    if not key and not fixture:
        sys.exit('MOLIT_KEY 가 없습니다. 저장소 Settings → Secrets → Actions 에 MOLIT_KEY 를 등록하세요.')
    today = datetime.datetime.now(KST).date()
    if os.environ.get('RT_TODAY'):
        today = datetime.date.fromisoformat(os.environ['RT_TODAY'])
    yms = months(n, today)

    s = open(HTML, encoding='utf-8').read()
    a = s.index('const D=[') + 8; b = s.index('\n', a)
    D = json.loads(s[a:b].rstrip().rstrip(';'))
    a2 = s.index('const AR={') + 9; b2 = s.index('\n', a2)
    AR = dict(re.findall(r"'([^']+)':'([^']*)'", s[a2:b2]))
    grp = json.load(open(MAP, encoding='utf-8'))

    by = {}
    total = 0
    for lawd in LAWD:
        for ym in yms:
            for txt in fetch(lawd, ym, key, fixture):
                for r in parse(txt):
                    by.setdefault(r[0] + '|' + r[1], []).append(r); total += 1
    print(f'받은 거래 {total}건 ({", ".join(yms)})')
    if not total:
        sys.exit('받은 거래가 없어 중단합니다.')

    lo_d = f'{yms[-1][:4]}-{yms[-1][4:]}-01'
    hit = changed = 0
    for c in D:
        gs = grp.get(c['id'])
        if not gs:
            continue
        ks = []
        for k in c['t']:
            nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', AR.get(c['id'] + '|' + k, k))] or [float(k)]
            ks.append((k, min(nums), max(nums)))
        new = {k: [] for k in c['t']}
        got = False
        for g in gs:
            for r in by.get(g, []):
                got = True
                best = min(ks, key=lambda x: (x[1] - r[2]) if r[2] < x[1] else (r[2] - x[2]) if r[2] > x[2] else 0)
                dist = (best[1] - r[2]) if r[2] < best[1] else (r[2] - best[2]) if r[2] > best[2] else 0
                if dist <= 2.0:
                    new[best[0]].append([r[3], r[4], r[5]])
        if not got:
            continue                           # 이 단지는 이번에 받은 거래가 없음 → 기존 그대로
        hit += 1
        for k in c['t']:
            keep = [t for t in c['t'][k] if t[0] < lo_d]
            merged = sorted(new[k] + keep, key=lambda t: (t[0], t[1], t[2]), reverse=True)
            if merged != c['t'][k]:
                changed += 1
            c['t'][k] = merged
    print(f'거래가 잡힌 단지 {hit}/{len(grp)}개, 바뀐 평형 {changed}개')
    if hit < len(grp) * 0.5:
        sys.exit('매칭된 단지가 절반 미만입니다. 단지명 형식이 바뀌었을 수 있어 저장하지 않고 중단합니다.')

    s = s[:a] + json.dumps(D, ensure_ascii=False, separators=(',', ':')) + ';' + s[b:]
    s, n1 = re.subn(r'const TODAY=new Date\(\d+,\d+,\d+\);', f'const TODAY=new Date({today.year},{today.month - 1},{today.day});', s, count=1)
    v = str(int(time.time()))
    s, n2 = re.subn(r"const VER='\d+';", f"const VER='{v}';", s, count=1)
    assert n1 == 1 and n2 == 1
    open(HTML, 'w', encoding='utf-8').write(s)
    open(os.path.join(ROOT, 'version.txt'), 'w').write(v)
    print('index.html 갱신 완료, 기준일', today)


if __name__ == '__main__':
    main()
