#!/usr/bin/env python3
"""한국부동산원 R-ONE Open API에서 주간 아파트 매매수급동향(매매수급지수)을 받아
data/idx/supply.json 으로 저장한다. 100을 넘으면 사려는 쪽이, 밑돌면 팔려는 쪽이 많다는 뜻.

  REB_KEY=발급받은_인증키 python3 scripts/update_supply.py [주 수, 기본 105]

출력: {"asof","src","w":[조사기준일...],"s":{지역 경로:[지수...]},"m":{시군구코드:지역 경로}}
지역 경로는 '서울', '서울>동남권' 처럼 부동산원 분류를 그대로 쓴다(수급지수는 권역 단위까지만 나올 수 있다).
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
BASE = 'https://www.reb.or.kr/r-one/openapi/'
PRICE = 'T244183132827305'  # (주) 매매가격지수: 시군구가 어느 권역에 속하는지 알아내는 데 쓴다
TOPS = ('전국', '수도권', '서울', '경기', '인천')


def call(api, key, **q):
    q = {'KEY': key, 'Type': 'json', 'pSize': 1000, **q}
    url = BASE + api + '?' + urllib.parse.urlencode(q)
    last = None
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'buriping-idx'}), timeout=60) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:
            last = type(e).__name__
            time.sleep(3 + i * 5)
    raise RuntimeError(f'R-ONE 호출 실패: {last}')


def parse(j):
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


def find_table(key):
    """통계표 목록에서 주간 '매매수급' 표를 찾는다."""
    cands, p = [], 1
    while True:
        total, rows = parse(call('SttsApiTbl.do', key, pIndex=p))
        for r in rows:
            txt = ' '.join(str(v) for v in r.values())
            if '수급' in txt:
                cands.append(r)
        if not rows or p * 1000 >= total:
            break
        p += 1
    for r in cands:
        print('  후보:', json.dumps({k: str(v)[:60] for k, v in r.items()}, ensure_ascii=False))
    wk = [r for r in cands if '매매수급' in str(r.get('STATBL_NM', '')) and ('주' in str(r.get('STATBL_NM', ''))[:4] or str(r.get('DTACYCLE_CD', '')) == 'WK' or 'WK' in ' '.join(str(v) for v in r.values()))]
    wk.sort(key=lambda r: ('아파트' not in ' '.join(str(v) for v in r.values()), len(str(r.get('STATBL_NM', '')))))
    return (wk[0].get('STATBL_ID'), wk[0].get('STATBL_NM')) if wk else (None, None)


def fetch(key, tbl, weeks):
    cut = dt.date.today() - dt.timedelta(weeks=weeks + 2)
    iso = cut.isocalendar()
    start = f'{iso[0]}{iso[1]:02d}'
    total, first = parse(call('SttsApiTblData.do', key, STATBL_ID=tbl, DTACYCLE_CD='WK', pIndex=1, START_WRTTIME=start))
    rows = list(first)
    for p in range(2, (total + 999) // 1000 + 1):
        rows += parse(call('SttsApiTblData.do', key, STATBL_ID=tbl, DTACYCLE_CD='WK', pIndex=p, START_WRTTIME=start))[1]
        time.sleep(.3)
    return rows


def path(full):
    p = [x.strip() for x in (full or '').split('>') if x.strip()]
    return p if p and p[0] in TOPS else None


def main():
    key = os.environ.get('REB_KEY', '').strip()
    if not key:
        print('REB_KEY 가 없어 건너뜁니다.')
        return 0
    weeks = int(sys.argv[1]) if len(sys.argv) > 1 else 105
    tbl, nm = find_table(key)
    if not tbl:
        print('주간 매매수급 통계표를 찾지 못했습니다.')
        return 1
    print(f'통계표: {tbl} {nm}')
    rows = fetch(key, tbl, weeks)
    if rows:
        print('  예:', json.dumps(rows[0], ensure_ascii=False)[:500])
        print('  항목:', sorted({str(r.get('ITM_FULLNM') or r.get('ITM_NM')) for r in rows}))
    by = {}
    for r in rows:
        p = path(r.get('CLS_FULLNM') or r.get('CLS_NM'))
        d = (r.get('WRTTIME_DESC') or '')[:10]
        try:
            v = float(r.get('DTA_VAL'))
        except (TypeError, ValueError):
            continue
        if p and len(d) == 10:
            by.setdefault('>'.join(p), {})[d] = round(v, 1)
    ws = sorted({d for m in by.values() for d in m})[-weeks:]
    s = {k: [m.get(d) for d in ws] for k, m in by.items() if sum(1 for d in ws if d in m) >= max(5, len(ws) // 2)}
    print(f'지역 {len(s)}개:', ', '.join(sorted(s)))
    if len(ws) < 6 or '서울' not in s:
        print(f'자료가 부족해 저장하지 않습니다: 주 {len(ws)}개, 받은 줄 {len(rows)}')
        return 1
    # 시군구 → 수급지수가 있는 가장 가까운 상위 지역 (가격지수 표의 분류 경로로 권역을 알아낸다)
    cut = dt.date.today() - dt.timedelta(weeks=3)
    iso = cut.isocalendar()
    _, prow = parse(call('SttsApiTblData.do', key, STATBL_ID=PRICE, DTACYCLE_CD='WK', pIndex=1, START_WRTTIME=f'{iso[0]}{iso[1]:02d}'))
    paths = {tuple(p) for p in (path(r.get('CLS_FULLNM')) for r in prow) if p}
    idx = json.loads((ROOT / 'data/rt/index.json').read_text(encoding='utf-8'))
    m, miss = {}, []
    for r in idx['regions']:
        parts = r['name'].split()
        hit = [p for p in paths if p[0] == r['sido'] and p[-1] == parts[-1] and (len(parts) == 1 or parts[0] in p)]
        best = None
        for p in (hit or [(r['sido'],)]):
            for n in range(len(p), 0, -1):
                k = '>'.join(p[:n])
                if k in s:
                    best = k if best is None or k.count('>') > best.count('>') else best
                    break
        if best:
            m[r['k']] = best
        else:
            miss.append(r['sido'] + ' ' + r['name'])
    out = ROOT / 'data/idx'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'supply.json').write_text(json.dumps({
        'asof': ws[-1], 'src': f'한국부동산원 주간아파트가격동향 {nm}', 'tbl': tbl, 'w': ws, 's': s, 'm': m,
    }, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'매매수급지수 저장: {ws[0]}~{ws[-1]} {len(ws)}주, 지역 {len(s)}개, 시군구 연결 {len(m)}/{len(m) + len(miss)}')
    from collections import Counter
    print('연결 분포:', dict(Counter(m.values())))
    if miss:
        print('연결하지 못한 지역:', ', '.join(miss))
    return 0


if __name__ == '__main__':
    sys.exit(main())
