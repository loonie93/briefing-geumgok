#!/usr/bin/env python3
"""금융감독원 「금융상품한눈에」 오픈 API에서 주택담보대출 공시 금리를 받아
data/loan/mortgage.json 으로 저장한다. (아파트 · 분할상환 기준, 금융회사별 변동/고정 최저 상품)

  FSS_KEY=발급받은_인증키 python3 scripts/update_loan.py

출력: {"asof":"YYYY-MM-DD","src":..,"list":[{"n":회사명,"g":"bank|ins","v":[최저,최고,전월평균,상품명]|null,"f":[..]|null,"d":"공시 제출일"}]}
"""
import collections
import datetime as dt
import json
import os
import pathlib
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
APIS = ('https://finlife.fss.or.kr/finlifeapi/mortgageLoanProductsSearch.json',
        'http://finlife.fss.or.kr/finlifeapi/mortgageLoanProductsSearch.json')
GROUPS = (('020000', 'bank'), ('050000', 'ins'))  # 은행, 보험


def call(key, grp, page):
    q = urllib.parse.urlencode({'auth': key, 'topFinGrpNo': grp, 'pageNo': page})
    last = None
    for i in range(4):
        for api in APIS:
            try:
                with urllib.request.urlopen(urllib.request.Request(api + '?' + q, headers={'User-Agent': 'buriping-loan'}), timeout=60) as r:
                    return json.loads(r.read().decode('utf-8'))['result']
            except Exception as e:
                last = type(e).__name__  # 주소에 키가 들어 있어 예외 문구는 남기지 않는다
        time.sleep(3 + i * 4)
    raise RuntimeError(f'금융상품한눈에 호출 실패: {last}')


NICK = {'중소기업은행': '기업은행', '한국스탠다드차타드은행': 'SC제일은행', '한국산업은행': '산업은행', '한국씨티은행': '씨티은행'}


def nick(n):
    n = (n or '').replace('주식회사', '').replace('(주)', '').strip()
    return NICK.get(n, n)


def num(x):
    try:
        v = float(x)
        return round(v, 2) if 0 < v < 30 else None
    except (TypeError, ValueError):
        return None


def main():
    key = os.environ.get('FSS_KEY', '').strip()
    if not key:
        print('FSS_KEY 없음: 건너뜀')
        return 0
    out, seen_types, months = [], collections.Counter(), []
    for grp, tag in GROUPS:
        base, opts, page = {}, [], 1
        while True:
            r = call(key, grp, page)
            if str(r.get('err_cd')) != '000':
                print(f'[{grp}] 오류 {r.get("err_cd")} {r.get("err_msg")}')
                break
            for b in r.get('baseList') or []:
                base[(b.get('fin_co_no'), b.get('fin_prdt_cd'))] = b
            opts += r.get('optionList') or []
            if page == 1:
                print(f'[{grp}] 총 {r.get("total_count")}건, {r.get("max_page_no")}쪽')
                if r.get('baseList'):
                    print('  base 예:', json.dumps({k: str(v)[:40] for k, v in r['baseList'][0].items()}, ensure_ascii=False))
                if r.get('optionList'):
                    print('  option 예:', json.dumps(r['optionList'][0], ensure_ascii=False))
            if page >= int(r.get('max_page_no') or 1):
                break
            page += 1
        co = {}
        for o in opts:
            months.append(str(o.get('dcls_month') or ''))
            seen_types[(o.get('mrtg_type_nm'), o.get('rpay_type_nm'), o.get('lend_rate_type_nm'))] += 1
            if o.get('mrtg_type_nm') != '아파트' or '분할' not in str(o.get('rpay_type_nm')):
                continue
            lo, hi, av = num(o.get('lend_rate_min')), num(o.get('lend_rate_max')), num(o.get('lend_rate_avg'))
            if lo is None:
                continue
            b = base.get((o.get('fin_co_no'), o.get('fin_prdt_cd'))) or {}
            t = 'f' if '고정' in str(o.get('lend_rate_type_nm')) else 'v'
            c = co.setdefault(o.get('fin_co_no'), {'n': nick(b.get('kor_co_nm')), 'g': tag, 'v': None, 'f': None, 'd': ''})
            c['n'] = c['n'] or nick(b.get('kor_co_nm'))
            c['d'] = max(c['d'], str(b.get('fin_co_subm_day') or '')[:8])
            if c[t] is None or lo < c[t][0]:
                c[t] = [lo, hi if hi and hi >= lo else lo, av, (b.get('fin_prdt_nm') or '').strip()]
        got = [c for c in co.values() if c['n'] and (c['v'] or c['f'])]
        print(f'[{grp}] 회사 {len(got)}곳')
        out += got
    print('구분 조합:', dict(seen_types))
    for c in out:
        print(' ', c['n'], '변동', c['v'] and c['v'][:3], '고정', c['f'] and c['f'][:3], c['d'])
    if len([c for c in out if c['g'] == 'bank']) < 5:
        print('은행 자료가 5곳 미만: 저장하지 않음')
        return 0
    out.sort(key=lambda c: (c['g'] != 'bank', min(x[0] for x in (c['v'], c['f']) if x)))
    p = ROOT / 'data' / 'loan' / 'mortgage.json'
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {'src': '금융감독원 금융상품한눈에', 'm': max(months) if months else '', 'list': out}
    old = None
    if p.exists():
        try:
            old = json.loads(p.read_text(encoding='utf-8'))
        except ValueError:
            old = None
    # 금리가 그대로면 갱신일만 바꾸고, 바뀌었으면 바뀐 날을 따로 적는다
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)).strftime('%Y-%m-%d')
    body['asof'] = today
    body['chg'] = today if not old or old.get('list') != out else old.get('chg', old.get('asof', today))
    p.write_text(json.dumps(body, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'저장: {p} ({len(out)}곳)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
