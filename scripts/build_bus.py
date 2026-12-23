#!/usr/bin/env python3
"""단지 주변 버스정류장 만들기 — 정류장 파일이 새로 나올 때 손으로 돌린다.

자료: 공공데이터포털 '국토교통부_전국 버스정류장 위치정보'(CSV, cp949)
      https://www.data.go.kr/data/15067528/fileData.do
쓰기: data/bus/{시군구코드}.json  {asof, c:{단지번호: [300m 안 정류장 수, 가장 가까운 정류장 이름, 거리m]}}
      data/bus/cur.json           추천 단지용(좌표는 index.html 의 GEOFIX)
      data/bus/_stops.json        정리한 수도권 정류장 목록(파일 없이 다시 계산할 때 씀. 사이트에는 올라가지 않음)
단지 좌표에서 직선거리로 계산한다. 1km 안에 정류장이 없으면 넣지 않는다.
20m 안에 겹쳐 올라온 정류장(여러 관리기관이 같은 정류장을 따로 올린 것)은 하나로 센다. 길 양쪽 정류장은 따로 센다.

  python3 scripts/build_bus.py <정류장.csv> [기준 YYYY-MM]   # 새 파일로 다시 만들기
  python3 scripts/build_bus.py                              # 저장해 둔 목록으로 단지만 다시 계산(매주 자동)
"""
import collections, csv, glob, json, math, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEAR, MAXD, CELL = 300, 1000, .01


def dist(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(h))


def stops(path):
    for enc in ('utf-8-sig', 'cp949'):
        try:
            rows = list(csv.reader(open(path, encoding=enc))); break
        except UnicodeDecodeError:
            continue
    h = {n: i for i, n in enumerate(rows[0])}
    cell, out = collections.defaultdict(list), []
    for r in rows[1:]:
        try:
            la, lo = float(r[h['위도']]), float(r[h['경도']])
        except (ValueError, IndexError):
            continue
        if not (36.8 < la < 38.4 and 126.3 < lo < 127.95):
            continue
        nm = r[h['정류장명']].strip()
        if not nm:
            continue
        # 20m 안에 이미 넣은 정류장이 있으면 같은 정류장으로 본다(서울·경기 등 여러 관리기관이 같은 정류장을 따로 올린다)
        cx, cy = int(la / .0003), int(lo / .0003)
        if any(dist((la, lo), p) < 20 for dx in (-1, 0, 1) for dy in (-1, 0, 1) for p in cell.get((cx + dx, cy + dy), ())):
            continue
        cell[(cx, cy)].append((la, lo)); out.append([nm, round(la, 6), round(lo, 6)])
    return out


def main():
    out_dir = os.path.join(ROOT, 'data', 'bus'); os.makedirs(out_dir, exist_ok=True)
    keep = os.path.join(out_dir, '_stops.json')
    if len(sys.argv) > 1:
        S = stops(sys.argv[1]); asof = sys.argv[2] if len(sys.argv) > 2 else ''
        json.dump({'asof': asof, 's': S}, open(keep, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    else:
        j = json.load(open(keep, encoding='utf-8')); S, asof = j['s'], j['asof']
    grid = collections.defaultdict(list)
    for s in S:
        grid[(int(s[1] / CELL), int(s[2] / CELL))].append(s)

    def near(g):
        gx, gy = int(g[0] / CELL), int(g[1] / CELL); n = 0; best = None
        for dx in (-1, 0, 1):
            for dy in (-2, -1, 0, 1, 2):
                for s in grid.get((gx + dx, gy + dy), ()):
                    d = dist(g, (s[1], s[2]))
                    if d <= NEAR: n += 1
                    if d <= MAXD and (best is None or d < best[0]): best = (d, s[0])
        return [n, best[1], int(round(best[0] / 10) * 10)] if best else None

    st = collections.Counter()
    for f in sorted(glob.glob(os.path.join(ROOT, 'data', 'rt', '[0-9]*.json'))):
        d = json.load(open(f, encoding='utf-8')); o = {}
        for c in d['c']:
            if not c.get('g'):
                st['좌표 없음'] += 1; continue
            v = near(c['g']); st['정류장 있음' if v else '1km 안에 없음'] += 1
            if v: o[c['i']] = v
        json.dump({'asof': asof, 'c': o}, open(os.path.join(out_dir, d['k'] + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    html = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    m = re.search(r'const GEOFIX=(\{.*?\});', html, re.S); cur = {}
    for cid, g in (json.loads(m.group(1)) if m else {}).items():
        v = near(g)
        if v: cur[cid] = v
    json.dump({'asof': asof, 'c': cur}, open(os.path.join(out_dir, 'cur.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'수도권 정류장 {len(S)}곳 · 단지 {dict(st)} · 추천 단지 {len(cur)}곳')


if __name__ == '__main__':
    main()
