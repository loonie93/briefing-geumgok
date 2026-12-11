#!/usr/bin/env python3
"""한국부동산원 R-ONE Open API에서 (주) 매매가격지수(주간 아파트 매매가격지수)를 받아
data/idx/weekly.json 으로 저장한다. 서울·경기 시군구와 전국·수도권·서울·경기만 남긴다.

  REB_KEY=발급받은_인증키 python3 scripts/update_idx.py [주 수, 기본 105]

출력: {"asof":"YYYY-MM-DD","src":..., "w":[조사기준일...], "s":{지역명:[지수...]}, "m":{시군구코드:지역명}}
"""
import datetime as dt
import json
import os
import pathlib
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
API = 'https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do'
STATBL = 'T244183132827305'  # (주) 매매가격지수 · 주간아파트가격동향
TOPS = ('전국', '수도권', '서울', '경기', '인천')


def call(key, **q):
    q = {'KEY': key, 'Type': 'json', 'STATBL_ID': STATBL, 'DTACYCLE_CD': 'WK', 'pSize': 1000, **q}
    url = API + '?' + urllib.parse.urlencode(q)
    last = None
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'buriping-idx'}), timeout=60) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:  # 서버가 가끔 끊는다: 잠깐 쉬고 다시
            last = e
            time.sleep(3 + i * 5)
    raise RuntimeError(f'R-ONE 호출 실패: {last}')


def parse(j):
    """(전체 건수, rows). 형식: {"SttsApiTblData":[{"head":[{"list_total_count":N},{"RESULT":..}]},{"row":[..]}]}"""
    total, rows = 0, []

    def walk(o):
        nonlocal total, rows
        if isinstance(o, dict):
            if 'list_total_count' in o:
                total = int(o['list_total_count'])
            if isinstance(o.get('row'), list):
                rows = o['row']
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(j)
    return total, rows


def region_name(full):
    """'서울>동남권>서초구' → '서울 서초구', '경기>경부1권>성남시>분당구' → '경기 성남시 분당구'. 권역 묶음은 버린다."""
    p = [x.strip() for x in (full or '').split('>') if x.strip()]
    if not p or p[0] not in TOPS:
        return None
    if len(p) == 1:
        return p[0]
    if p[0] not in ('서울', '경기', '인천'):
        return None
    leaf = p[-1]
    if not leaf.endswith(('구', '시', '군')):
        return None
    if leaf.endswith('구') and len(p) >= 3 and p[-2].endswith('시'):
        return f'{p[0]} {p[-2]} {leaf}'
    return f'{p[0]} {leaf}'


def build(rows, weeks):
    by = {}
    for r in rows:
        nm = region_name(r.get('CLS_FULLNM') or r.get('CLS_NM'))
        d = (r.get('WRTTIME_DESC') or '')[:10]
        try:
            v = float(r.get('DTA_VAL'))
        except (TypeError, ValueError):
            continue
        if nm and len(d) == 10:
            by.setdefault(nm, {})[d] = round(v, 3)
    ws = sorted({d for m in by.values() for d in m})[-weeks:]
    s = {nm: [m.get(d) for d in ws] for nm, m in by.items() if sum(1 for d in ws if d in m) >= max(5, len(ws) // 2)}
    return ws, s


def lawd_map(s):
    idx = json.loads((ROOT / 'data/rt/index.json').read_text(encoding='utf-8'))
    m, miss = {}, []
    for r in idx['regions']:
        full = f"{r['sido']} {r['name']}"
        city = f"{r['sido']} {r['name'].split()[0]}"
        nm = full if full in s else city if city in s else r['sido'] if r['sido'] in s else None  # 주간 조사에 없는 군 지역은 시·도 지수로
        if nm:
            m[r['k']] = nm
        else:
            miss.append(full)
    return m, miss


def main():
    key = os.environ.get('REB_KEY', '').strip()
    if not key:
        print('REB_KEY 가 없어 건너뜁니다.')
        return 0
    weeks = int(sys.argv[1]) if len(sys.argv) > 1 else 105
    cut = dt.date.today() - dt.timedelta(weeks=weeks + 2)
    iso = cut.isocalendar()
    rows = []
    # 1) 필요한 주만 요청 (시점 형식 YYYYWW)
    total, first = parse(call(key, pIndex=1, START_WRTTIME=f'{iso[0]}{iso[1]:02d}'))
    full_total, _ = parse(call(key, pIndex=1, pSize=1))
    if first and total and total < full_total:
        rows = list(first)
        for p in range(2, (total + 999) // 1000 + 1):
            rows += parse(call(key, pIndex=p, START_WRTTIME=f'{iso[0]}{iso[1]:02d}'))[1]
            time.sleep(.3)
    else:
        # 2) 기간 조건이 듣지 않으면 뒤쪽 페이지부터 거꾸로 받는다 (자료는 시점 오름차순)
        p = (full_total + 999) // 1000
        while p >= 1:
            part = parse(call(key, pIndex=p))[1]
            rows += part
            ds = [(r.get('WRTTIME_DESC') or '')[:10] for r in part]
            if not part or min(ds) < cut.isoformat():
                break
            p -= 1
            time.sleep(.3)
    ws, s = build(rows, weeks)
    if len(ws) < 6 or '서울 서초구' not in s:
        print(f'자료가 부족해 저장하지 않습니다: 주 {len(ws)}개, 지역 {len(s)}개, 받은 줄 {len(rows)}')
        return 1
    m, miss = lawd_map(s)
    out = ROOT / 'data/idx'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'weekly.json').write_text(json.dumps({
        'asof': ws[-1], 'src': '한국부동산원 주간아파트가격동향 (주) 매매가격지수', 'w': ws, 's': s, 'm': m,
    }, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'주간 매매가격지수 저장: {ws[0]}~{ws[-1]} {len(ws)}주, 지역 {len(s)}개, 시군구 연결 {len(m)}/{len(m) + len(miss)}')
    if miss:
        print('지수를 찾지 못한 지역:', ', '.join(miss))
    return 0


if __name__ == '__main__':
    sys.exit(main())
