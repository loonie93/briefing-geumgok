#!/usr/bin/env python3
"""지역 파일(data/rt/{코드}.json)의 실거래를 계약월별로 세어 data/rt/vol.json 으로 저장한다.
홈의 '월별 거래량' 그래프가 지역 파일을 전부 열지 않고도 그릴 수 있게 하는 요약 파일이다.

출력: {"asof":"YYYY-MM-DD","m":["YYYY-MM",...],"r":{시군구코드|서울|경기|인천|수도권:[건수...]}}
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RT = os.path.join(ROOT, 'data', 'rt')


def main():
    idx = json.load(open(os.path.join(RT, 'index.json'), encoding='utf-8'))
    cnt, months = {}, set()
    for ent in idx['regions']:
        j = json.load(open(os.path.join(RT, ent['k'] + '.json'), encoding='utf-8'))
        c = cnt.setdefault(ent['k'], {})
        for cx in j['c']:
            for ts in cx['t'].values():
                for t in ts:
                    ym = f'20{t[0] // 10000:02d}-{t[0] // 100 % 100:02d}'
                    c[ym] = c.get(ym, 0) + 1
                    months.add(ym)
    if not months:
        print('거래가 없어 건너뜁니다.')
        return 0
    lo, hi = min(months), max(months)
    ms, (y, m) = [], (int(lo[:4]), int(lo[5:]))
    while f'{y}-{m:02d}' <= hi:
        ms.append(f'{y}-{m:02d}')
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    r = {k: [c.get(x, 0) for x in ms] for k, c in cnt.items()}
    for sd in ('서울', '경기', '인천'):
        ks = [e['k'] for e in idx['regions'] if e['sido'] == sd]
        r[sd] = [sum(r[k][i] for k in ks) for i in range(len(ms))]
    r['수도권'] = [r['서울'][i] + r['경기'][i] + r['인천'][i] for i in range(len(ms))]
    json.dump({'asof': idx.get('asof', ''), 'm': ms, 'r': r}, open(os.path.join(RT, 'vol.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))
    print(f'월별 거래량 저장: {ms[0]}~{ms[-1]} {len(ms)}개월, 지역 {len(r)}개, 수도권 최근 6개월 {r["수도권"][-6:]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
