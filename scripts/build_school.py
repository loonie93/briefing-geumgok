#!/usr/bin/env python3
"""배정 초등학교(통학구역) 만들기 — 반기(3월·9월)에 한 번 손으로 돌린다.

자료: 공공데이터포털 '한국교육시설안전원_초등학교통학구역'(SHP, zip 을 푼 폴더)
      + '한국교육시설안전원_학교학구도연계정보'(CSV). 이용허락범위 제한 없음.
쓰기: data/school/{시군구코드}.json  {asof, c:{단지번호: 학교명 | [학교명...]}}
      data/school/cur.json           추천 단지(rt_map.json)용, 같은 모양
단지 좌표(data/rt/*.json 의 g) 한 점이 들어가는 통학구역으로 판정한다.

  pip install pyshp shapely pyproj
  python3 scripts/build_school.py <shp 폴더> <연계정보.csv> [기준 YYYY-MM]
"""
import csv, glob, json, os, sys, collections
import shapefile
from shapely.geometry import shape, Point
from shapely.strtree import STRtree
from pyproj import Transformer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    shp_dir, link_csv = sys.argv[1], sys.argv[2]
    asof = sys.argv[3] if len(sys.argv) > 3 else ''
    shp = glob.glob(os.path.join(shp_dir, '*.shp'))[0]
    link = collections.defaultdict(list)
    for row in csv.DictReader(open(link_csv, encoding='cp949')):
        if row['학교급구분'] == '초등학교':
            link[row['학구ID']].append(row['학교명'])
            asof = asof or row['데이터기준일자'][:7]
    geoms, ids = [], []
    for sr in shapefile.Reader(shp[:-4], encoding='cp949').iterShapeRecords():
        try:
            g = shape(sr.shape.__geo_interface__)
        except Exception:
            continue
        geoms.append(g if g.is_valid else g.buffer(0))
        ids.append(sr.record['HAKGUDO_ID'])
    tree = STRtree(geoms)
    tf = Transformer.from_crs(4326, 5186, always_xy=True)  # 파일 좌표계: Korea 2000 중부원점

    def find(g):
        x, y = tf.transform(g[1], g[0])
        p = Point(x, y)
        names = []
        for i in tree.query(p):
            if geoms[i].covers(p):
                for n in link.get(ids[i], []):
                    if n not in names:
                        names.append(n)
        return names

    out_dir = os.path.join(ROOT, 'data', 'school')
    os.makedirs(out_dir, exist_ok=True)
    byname, st = {}, collections.Counter()
    for f in sorted(glob.glob(os.path.join(ROOT, 'data', 'rt', '[0-9]*.json'))):
        d = json.load(open(f, encoding='utf-8'))
        o = {}
        for c in d['c']:
            if not c.get('g'):
                st['좌표 없음'] += 1
                continue
            names = find(c['g'])
            if not names:
                st['구역 없음'] += 1
                continue
            st['판정'] += 1
            o[c['i']] = names[0] if len(names) == 1 else names
            byname[(d['k'], c['u'].split(' ')[0], c['n'])] = names
        json.dump({'asof': asof, 'c': o}, open(os.path.join(out_dir, d['k'] + '.json'), 'w', encoding='utf-8'),
                  ensure_ascii=False, separators=(',', ':'))
    # 추천 단지: 분당·수지·기흥 안에서 '동|단지명'으로 찾는다
    cur = {}
    m = json.load(open(os.path.join(ROOT, 'data', 'rt_map.json'), encoding='utf-8'))
    for cid, lst in m.items():
        names = []
        for x in lst:
            u, nm = x.split('|')
            for k in ('41135', '41465', '41463'):
                for n in byname.get((k, u, nm), []):
                    if n not in names:
                        names.append(n)
        if names:
            cur[cid] = names[0] if len(names) == 1 else names
    json.dump({'asof': asof, 'c': cur}, open(os.path.join(out_dir, 'cur.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))
    print(dict(st), '추천 단지', len(cur), '/', len(m), '기준', asof)


if __name__ == '__main__':
    main()
