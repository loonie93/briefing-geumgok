#!/usr/bin/env python3
"""단지 주변 버스정류장 — 국토교통부 버스정류소정보(TAGO) '좌표기반 근접 정류소 목록'으로 받아 온다.

키: 환경변수 BUS_KEY (없으면 MOLIT_KEY). 공공데이터포털에서 '국토교통부_(TAGO)_버스정류소정보' 활용신청이 돼 있어야 한다.
쓰기: data/bus/{시군구코드}.json  {asof, c:{단지번호: [300m 안 정류장 수, 가장 가까운 정류장 이름, 거리m]}}
      data/bus/cur.json           추천 단지용(좌표는 index.html 의 GEOFIX)
하루 한도(개발계정 10,000건) 때문에 한 번에 --max 건까지만 받고, 받은 단지는 다시 묻지 않는다(data/bus/_done.json).

  python3 scripts/update_bus.py [--max 9000] [--probe]
"""
import argparse, json, math, os, re, sys, time, urllib.parse, urllib.request, glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = 'https://apis.data.go.kr/1613000/BusSttnInfoInqireService/getCrdntPrxmtSttnList'
NEAR = 300


def dist(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(h))


def call(key, g, raw=False):
    q = urllib.parse.urlencode({'serviceKey': key, 'pageNo': 1, 'numOfRows': 100, '_type': 'json', 'gpsLati': g[0], 'gpsLong': g[1]})
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL + '?' + q, headers={'User-Agent': 'buriping'}), timeout=20) as r:
                txt = r.read().decode('utf-8', 'replace')
            if raw:
                return txt
            j = json.loads(txt)
            hd = j['response']['header']
            if str(hd.get('resultCode')) not in ('00', '0'):
                raise RuntimeError(f"{hd.get('resultCode')} {hd.get('resultMsg')}")
            it = (j['response']['body'].get('items') or {})
            it = it.get('item', []) if isinstance(it, dict) else []
            return it if isinstance(it, list) else [it]
        except RuntimeError:
            raise
        except Exception as e:
            err = e; time.sleep(2 + i * 3)
    raise RuntimeError(f'응답 없음: {str(err)[:100]}')


def summarize(g, items):
    ds = sorted((dist(g, (float(x['gpslati']), float(x['gpslong']))), str(x.get('nodenm') or '')) for x in items if x.get('gpslati') and x.get('gpslong'))
    if not ds:
        return [0, '', 0]
    return [sum(1 for d, _ in ds if d <= NEAR), ds[0][1], int(round(ds[0][0] / 10) * 10)]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--max', type=int, default=9000); ap.add_argument('--probe', action='store_true'); a = ap.parse_args()
    key = (os.environ.get('BUS_KEY') or os.environ.get('MOLIT_KEY') or '').strip()
    if not key:
        print('BUS_KEY(또는 MOLIT_KEY)가 없어요'); return 1
    print('키:', 'BUS_KEY' if os.environ.get('BUS_KEY', '').strip() else 'MOLIT_KEY')
    if a.probe:  # 응답 모양 확인용: 저장하지 않는다
        txt = call(key, (37.355777, 127.107234), raw=True)
        print('[probe]', txt[:1500]); return 0
    out = os.path.join(ROOT, 'data', 'bus'); os.makedirs(out, exist_ok=True)
    donef = os.path.join(out, '_done.json')
    done = json.load(open(donef, encoding='utf-8')) if os.path.exists(donef) else {}
    jobs = []
    html = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    m = re.search(r'const GEOFIX=(\{.*?\});', html, re.S)
    for cid, g in (json.loads(m.group(1)) if m else {}).items():
        jobs.append(('cur', cid, g))
    for f in sorted(glob.glob(os.path.join(ROOT, 'data', 'rt', '[0-9]*.json'))):
        d = json.load(open(f, encoding='utf-8'))
        for c in d['c']:
            if c.get('g'):
                jobs.append((d['k'], c['i'], c['g']))
    todo = [j for j in jobs if f'{j[0]}/{j[1]}' not in done]
    print(f'전체 {len(jobs)} · 남은 {len(todo)} · 이번에 최대 {a.max}')
    n = 0; t0 = time.time(); fail = 0
    try:
        for k, cid, g in todo[:a.max]:
            try:
                done[f'{k}/{cid}'] = summarize(g, call(key, g)); n += 1; fail = 0
            except RuntimeError as e:
                fail += 1; print(f'  {k}/{cid}: {e}')
                if fail >= 5 or re.match(r'^(22|20|30|31|99)\b', str(e)):   # 한도 초과·권한 문제면 멈춘다
                    print('  멈춤: 한도 초과이거나 활용신청이 안 된 키예요'); break
            if time.time() - t0 > 50 * 60:
                print('  시간이 다 돼 멈춤'); break
            time.sleep(0.05)
    finally:
        json.dump(done, open(donef, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        by = {}
        for kk, v in done.items():
            k, cid = kk.split('/', 1); by.setdefault(k, {})[cid] = v
        asof = time.strftime('%Y-%m', time.gmtime(time.time() + 9 * 3600))
        for k, o in by.items():
            json.dump({'asof': asof, 'c': o}, open(os.path.join(out, k + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'이번에 {n}곳 받음 · 남은 {len(todo) - n}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
