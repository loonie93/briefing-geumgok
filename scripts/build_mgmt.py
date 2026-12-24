#!/usr/bin/env python3
"""단지 관리비(K-apt 공개 파일) → 단지 정보에 ㎡당 월 평균 관리비를 넣는다.

  python3 scripts/build_mgmt.py 20261218_단지_관리비정보.xlsx   # 공공데이터포털 '국토교통부_공동주택 단지 관리비 정보' 파일
  python3 scripts/build_mgmt.py                                  # 지난번에 읽어 둔 값(data/info/_mgmt.json)으로 다시 연결

파일에는 단지 전체의 월별 금액(원)만 있어서 이렇게 나눈다.
  세대당 평균 = 단지 합계 ÷ 세대수(K-apt)        ㎡당 = 세대당 평균 ÷ 단지 평균 전용면적(실거래 건수로 가중)
화면에서는 ㎡당 값에 그 평형의 전용면적을 곱해 '월 평균 약 ○만원'으로 보여 준다. 세대별 실제 금액과는 다르다.
저장: data/info/{시군구}.json 의 c[단지].mf = [공용관리비, 개별사용료, 장기수선충당금] (원/㎡·월), 최상위 mfa = 기준 기간
     data/info/mgmt_cur.json = 추천 단지용 {단지ID: [..]}
"""
import json, re, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import update_info as U

ROOT = U.ROOT; OUT = U.OUT; RT = U.RT
CACHE = OUT / '_mgmt.json'


def read_xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True); ws = wb.worksheets[0]; ws.reset_dimensions()
    acc = {}; hdr = None
    num = lambda x: float(x) if x not in (None, '') else 0.0
    for r in ws.iter_rows(values_only=True):
        if hdr is None:
            if r and '단지코드' in r:
                hdr = {n: i for i, n in enumerate(r)}
            continue
        if r[hdr['시도']] not in ('서울특별시', '경기도', '인천광역시'):
            continue
        c, i, j = num(r[hdr['공용관리비(합계)']]), num(r[hdr['개별사용료계']]), num(r[hdr['장충금 월부과액']])
        if c <= 0:
            continue
        a = acc.setdefault(r[hdr['단지코드']], [0, 0, 0, 0, '', ''])
        ym = str(r[hdr['발생년월(YYYYMM)']])
        a[0] += c; a[1] += i; a[2] += j; a[3] += 1
        a[4] = min(a[4] or ym, ym); a[5] = max(a[5], ym)
    return {k: [round(v[0] / v[3]), round(v[1] / v[3]), round(v[2] / v[3]), v[3], v[4], v[5]] for k, v in acc.items()}


def main():
    if len(sys.argv) > 1:
        M = read_xlsx(sys.argv[1]); U.save(CACHE, M); print(f'파일에서 수도권 단지 {len(M)}곳 읽음')
    else:
        M = U.load(CACHE, {})
    if not M:
        sys.exit('관리비 파일을 먼저 넣어 주세요')
    lo = min(v[4] for v in M.values()); hi = max(v[5] for v in M.values())
    asof = f'{lo[:4]}.{int(lo[4:])}~{hi[:4]}.{int(hi[4:])}' if lo[:4] != hi[:4] else f'{lo[:4]}년 {int(lo[4:])}~{int(hi[4:])}월'
    n = tot = 0; byname = {}
    for p in sorted(RT.glob('[0-9]*.json')):
        k = p.stem; reg = U.load(p, None)
        if not reg or not isinstance(reg.get('c'), list):
            continue
        kc = U.load(OUT / '_kapt' / f'{k}.json', {})
        for code, v in kc.items():
            if isinstance(v, dict):
                v['_code'] = code
        hh, _ = U.kapt_match(reg, kc)
        info = U.load(OUT / f'{k}.json', {'c': {}}); info.setdefault('c', {})
        for e in info['c'].values():
            e.pop('mf', None)
        for c in reg['c']:
            tot += 1
            v = hh.get(c['i']); m = v and M.get(v.get('_code'))
            if not m or not v.get('h') or m[3] < 3:
                continue
            w = sum(len(t) for t in c['t'].values()); ar = sum(float(a) * len(t) for a, t in c['t'].items()) / w if w else 0
            if ar < 15:
                continue
            per = [round(x / v['h'] / ar) for x in m[:3]]           # 원/㎡·월
            if not (300 <= sum(per) <= 20000):                      # 세대수·금액이 어긋난 단지는 뺀다
                continue
            info['c'].setdefault(c['i'], {})['mf'] = per; n += 1
            byname[c['u'] + '|' + c['n']] = per
        info['mfa'] = asof
        U.save(OUT / f'{k}.json', info)
    rm = U.load(ROOT / 'data/rt_map.json', {})
    cur = {cid: byname[names[0]] for cid, names in rm.items() if len(names) == 1 and names[0] in byname}
    U.save(OUT / 'mgmt_cur.json', {'asof': asof, 'c': cur})
    print(f'관리비 연결: 수도권 {tot}곳 중 {n}곳 · 추천 단지 {len(cur)}곳 · 기준 {asof}')


if __name__ == '__main__':
    main()
