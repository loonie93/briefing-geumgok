#!/usr/bin/env python3
"""수집한 매물 상세(평형마다 낮은 호가 8건: 호가·동·층)를 관리자만 볼 수 있는 Supabase 표(ten_items)에 올린다.

사용: TEN_INGEST_TOKEN=... python3 scripts/ten/push_items.py --week 2026-12-28 --listings w.txt
확인 코드(TEN_INGEST_TOKEN)는 scripts/supabase/25_ten_items.sql 을 실행하면 나오는 값이고 GitHub 시크릿에 둔다.
코드가 없으면 아무것도 하지 않고 끝낸다. 공개 파일(index.html)에는 상세를 넣지 않는다.
"""
import argparse, json, os, re, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--week', required=True); ap.add_argument('--listings', required=True); a = ap.parse_args()
    assert re.fullmatch(r'\d{4}-\d\d-\d\d', a.week)
    tok = (os.environ.get('TEN_INGEST_TOKEN') or '').strip()
    if not tok:
        print('TEN_INGEST_TOKEN 이 없어 매물 상세를 올리지 않음'); return
    s = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    sb = re.search(r'https://[a-z0-9]+\.supabase\.co', s).group(0); key = re.search(r"SBK='([^']+)'", s).group(1)  # 공개용(anon) 키
    rows = []
    for l in open(a.listings, encoding='utf-8'):
        l = l.strip()
        if not l: continue
        k, rest = l.split('=', 1); parts = rest.split(';'); n = int(parts[0].split(',')[2])
        items = [[float(p), d, f] for p, d, f in (x.split(',') for x in parts[1:])][:8]
        rows.append({'key': k, 'n': n, 'items': items})
    req = urllib.request.Request(sb + '/rest/v1/rpc/ten_ingest', data=json.dumps({'p_token': tok, 'p_week': a.week, 'p_rows': rows}).encode(),
                                 headers={'apikey': key, 'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=60) as r: print('매물 상세', r.read().decode()[:40], '개 평형 올림 /', len(rows))
    except urllib.error.HTTPError as e:
        sys.exit('매물 상세를 올리지 못함: %s %s' % (e.code, e.read().decode()[:200].replace(tok, '***')))


if __name__ == '__main__':
    main()
