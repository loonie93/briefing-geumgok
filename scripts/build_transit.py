#!/usr/bin/env python3
"""주변 지하철역 만들기 — 역 자료가 새로 나올 때(1년에 한 번쯤) 손으로 돌린다.

자료: 공공데이터포털 '전국도시철도역사정보표준데이터'(국가철도공단, XLSX)
      https://www.data.go.kr/data/15013205/standard.do
쓰기: data/transit/{시군구코드}.json  {asof, c:{단지번호: [[역이름, [노선...], 직선거리m], ...최대 2곳]}}
      data/transit/cur.json           추천 단지용(좌표는 index.html 의 GEOFIX), 같은 모양
단지 좌표(data/rt/*.json 의 g)에서 직선거리로 가까운 역을 고른다. 2km 안에 역이 없으면 넣지 않는다.
이 자료에 없는 노선(예: GTX-A)은 빠진다.

  pip install openpyxl
  python3 scripts/build_transit.py <역사정보.xlsx> [기준 YYYY-MM]   # 새 역 자료로 다시 만들기
  python3 scripts/build_transit.py                               # 저장해 둔 역 목록으로 단지만 다시 계산(매주 자동)
"""
import glob, json, math, os, re, sys, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAXD = 2000      # 이 거리(m) 안의 역만
# 자료의 노선명 → 사람들이 부르는 이름
LINE = {'분당선': '수인분당선', '수인선': '수인분당선', '경부선': '1호선', '경인선': '1호선', '경원선': '1호선', '장항선': '1호선',
        '안산과천선': '4호선', '진접선': '4호선', '일산선': '3호선', '서울 도시철도 9호선': '9호선', '수도권  도시철도 9호선': '9호선',
        '도시철도 7호선': '7호선', '수도권 광역철도 8호선': '8호선', '의정부': '의정부경전철', '김포도시철도': '김포골드라인',
        '인천지하철 1호선': '인천1호선', '인천지하철 2호선': '인천2호선', '인천국제공항선': '공항철도', '수도권 경량도시철도 신림선': '신림선'}
SKIP = {'자기부상철도'}                                   # 운행하지 않는 노선
KJ = {'용산', '이촌', '서빙고', '한남', '옥수', '응봉', '왕십리'}  # 경원선 가운데 경의중앙선 전동차가 서는 구간
ORDER = ['1호선', '2호선', '3호선', '4호선', '5호선', '6호선', '7호선', '8호선', '9호선', '신분당선', '수인분당선', '경의중앙선', '공항철도']


def dist(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(h))


def stations(path):
    import openpyxl
    rows = list(openpyxl.load_workbook(path, read_only=True, data_only=True).active.iter_rows(values_only=True))
    h = {n: i for i, n in enumerate(rows[0])}
    raw = []
    for r in rows[1:]:
        try:
            la, lo = float(r[h['역위도']]), float(r[h['역경도']])
        except (TypeError, ValueError):
            continue
        if not (36.8 < la < 38.4 and 126.3 < lo < 127.95):   # 수도권 언저리만
            continue
        ln = str(r[h['노선명']] or '').strip()
        if ln in SKIP:
            continue
        nm = re.sub(r'\(.*?\)', '', str(r[h['역사명']] or '')).strip()
        nm = nm[:-1] if nm.endswith('역') and len(nm) > 1 else nm
        if not nm:
            continue
        ln = '경의중앙선' if ln == '경원선' and nm in KJ else LINE.get(ln, ln)
        raw.append((nm, ln, la, lo))
    # 같은 이름이고 600m 안이면 한 역(환승역)으로 합친다
    out = []
    for nm, ln, la, lo in raw:
        for s in out:
            if s['n'] == nm and dist((la, lo), s['p'][0]) < 600:
                s['p'].append((la, lo))
                if ln not in s['l']:
                    s['l'].append(ln)
                break
        else:
            out.append({'n': nm, 'l': [ln], 'p': [(la, lo)]})
    for s in out:
        s['l'].sort(key=lambda x: (ORDER.index(x) if x in ORDER else 99, x))
    return out


def main():
    keep = os.path.join(ROOT, 'data', 'transit', '_stations.json')   # 정리한 역 목록. 파일 없이 돌리면 이걸 다시 쓴다(새 단지 반영용)
    if len(sys.argv) > 1:
        S = stations(sys.argv[1])
        asof = sys.argv[2] if len(sys.argv) > 2 else ''
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        json.dump({'asof': asof, 's': S}, open(keep, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    else:
        j = json.load(open(keep, encoding='utf-8')); S, asof = j['s'], j['asof']
    grid = collections.defaultdict(list)                     # 0.02도(약 2km) 칸으로 나눠 가까운 역만 본다
    for s in S:
        for p in s['p']:
            grid[(int(p[0] / .02), int(p[1] / .02))].append((p, s))

    def near(g):
        gx, gy = int(g[0] / .02), int(g[1] / .02)
        best = {}
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                for p, s in grid.get((gx + dx, gy + dy), ()):
                    d = dist(g, p)
                    if d <= MAXD and d < best.get(id(s), (1e9,))[0]:
                        best[id(s)] = (d, s)
        return [[s['n'], s['l'], int(round(d / 10) * 10)] for d, s in sorted(best.values(), key=lambda x: x[0])[:2]]

    out_dir = os.path.join(ROOT, 'data', 'transit')
    os.makedirs(out_dir, exist_ok=True)
    st = collections.Counter()
    for f in sorted(glob.glob(os.path.join(ROOT, 'data', 'rt', '[0-9]*.json'))):
        d = json.load(open(f, encoding='utf-8'))
        o = {}
        for c in d['c']:
            if not c.get('g'):
                st['좌표 없음'] += 1
                continue
            v = near(c['g'])
            st['역 있음' if v else '2km 안에 역 없음'] += 1
            if v:
                o[c['i']] = v
        json.dump({'asof': asof, 'c': o}, open(os.path.join(out_dir, d['k'] + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    # 추천 단지: index.html 에 고정해 둔 좌표
    html = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    m = re.search(r'const GEOFIX=(\{.*?\});', html, re.S)
    cur = {}
    for cid, g in (json.loads(m.group(1)) if m else {}).items():
        v = near(g)
        if v:
            cur[cid] = v
    json.dump({'asof': asof, 'c': cur}, open(os.path.join(out_dir, 'cur.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'역 {len(S)}곳 · 단지 {dict(st)} · 추천 단지 {len(cur)}곳')


if __name__ == '__main__':
    main()
