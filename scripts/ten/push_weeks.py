#!/usr/bin/env python3
"""index.html 의 SNAP(평형별 주간 매물 요약)을 관리자만 읽는 Supabase 표(ten_weeks)로 옮긴다.

1) index.html 의 SNAP 블록에 적힌 주별 요약을 모두 읽어 올린다(같은 주·평형은 덮어쓴다).
2) 올리는 데 성공하면 index.html 의 SNAP 블록을 비운다. 공개 파일에는 매물 숫자가 남지 않는다.
   실패하거나 확인 코드(TEN_INGEST_TOKEN)가 없으면 아무것도 바꾸지 않는다(관리 화면은 파일의 값으로 계속 동작한다).
표와 함수는 scripts/supabase/26_ten_weeks.sql. 사용: TEN_INGEST_TOKEN=... python3 scripts/ten/push_weeks.py
"""
import json, os, re, sys, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HTML = os.path.join(ROOT, 'index.html')
NUMS = ('lo', 'hi', 'n', 'm', 'tl', 'th', 'r1', 'r2')


def parse(block):
    rows = []
    for ln in block.split('\n'):
        m = re.match(r"\s*'([a-z0-9]+\|\d+)':\[(.*)\],?\s*$", ln)
        if not m: continue
        for obj in re.findall(r'\{([^{}]*)\}', m.group(2)):
            d = dict(re.findall(r"(\w+):'?([^,']+)'?", obj))
            if 'sup' in d or 'w' not in d: continue  # 'sup' 이 있는 줄은 예전에 적어 둔 네이버 대표 호가라 옮기지 않는다
            r = {'key': m.group(1), 'w': d['w']}
            for k in NUMS:
                if k in d: r[k] = float(d[k]) if k != 'n' else int(float(d[k]))
            rows.append(r)
    return rows


def main():
    s = open(HTML, encoding='utf-8').read()
    i0 = s.index('const SNAP={'); i1 = s.index('\n};', i0)
    rows = parse(s[i0:i1]); nfile = len(rows)
    if len(sys.argv) > 2 and sys.argv[1] == '--rows': rows += json.load(open(sys.argv[2], encoding='utf-8'))  # 이번 주 수집분(apply_week.py --rows-out)
    if not rows:
        print('올릴 요약이 없음'); return
    tok = (os.environ.get('TEN_INGEST_TOKEN') or '').strip()
    if not tok:
        if nfile: print('TEN_INGEST_TOKEN 이 없어 요약을 옮기지 않음(파일에 그대로 둠)'); return
        sys.exit('TEN_INGEST_TOKEN 이 없어 이번 주 요약을 올리지 못함')
    sb = re.search(r'https://[a-z0-9]+\.supabase\.co', s).group(0); key = re.search(r"SBK='([^']+)'", s).group(1)  # 공개용(anon) 키
    req = urllib.request.Request(sb + '/rest/v1/rpc/ten_weeks_ingest', data=json.dumps({'p_token': tok, 'p_rows': rows}).encode(),
                                 headers={'apikey': key, 'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=90) as r: got = r.read().decode().strip()
    except urllib.error.HTTPError as e:
        sys.exit('요약을 올리지 못함: %s %s' % (e.code, e.read().decode()[:200].replace(tok, '***')))
    except Exception as e:
        sys.exit('요약을 올리지 못함: ' + str(e)[:200].replace(tok, '***'))
    if not got.isdigit() or int(got) < len(rows):
        sys.exit('올린 건수가 맞지 않음: %s / %d' % (got[:40], len(rows)))
    weeks = sorted({r['w'] for r in rows})
    if nfile: open(HTML, 'w', encoding='utf-8').write(s[:i0] + 'const SNAP={' + s[i1:])
    print('요약 %d줄(%s ~ %s, 평형 %d개)을 비공개 표에 올림' % (len(rows), weeks[0], weeks[-1], len({r['key'] for r in rows})))


if __name__ == '__main__':
    main()
