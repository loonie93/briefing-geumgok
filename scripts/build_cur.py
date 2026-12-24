#!/usr/bin/env python3
"""처음 넣은 100곳(index.html 의 const D)을 지역 파일(data/rt/{시군구}.json)로 합치기 위한 덧입힘 파일을 만든다.

  python3 scripts/build_cur.py            # data/cur.json 을 만들고 대조 결과를 출력

덧입힘 파일에는 거래 내역이 없다. 예전 단지 번호(hr3 등)·이름·주소·세대수와,
예전 평형 키(59, 84 …)가 지역 파일의 어느 전용면적들에 해당하는지만 담는다.
  {시군구: [{id,name,road,hh,yr,x,y, src:[지역 파일 단지 번호…], ka:{평형키:[전용면적…]}}]}
지역 파일에 짝이 없는 단지는 none 에 따로 적는다(거래 내역 t 를 그대로 보관).
"""
import json, re, sys, pathlib, collections

ROOT = pathlib.Path(__file__).resolve().parent.parent
REGS = ('41135', '41463', '41465')


def rng(lab, key):
    p = [float(x) for x in re.split(r'[~·,/ ]+', (lab or '').replace('㎡', '')) if re.match(r'^[0-9.]+$', x)]
    return (min(p), max(p)) if p else (float(key) - 0.6, float(key) + 0.6)


def main():
    s = (ROOT / 'index.html').read_text(encoding='utf-8')
    m = re.search(r"const D=(\[.*?\]);\n", s, re.S)
    if not m:
        sys.exit('index.html 에 const D 가 없어요(이미 합쳤다면 이 스크립트는 더 돌릴 필요가 없어요)')
    D = json.loads(m.group(1))
    AR = dict(re.findall(r"'([^']+)':'([^']*)'", re.search(r"const AR=\{(.*?)\};", s).group(1)))
    rm = json.loads((ROOT / 'data/rt_map.json').read_text(encoding='utf-8'))
    idx = {}
    for k in REGS:
        for c in json.loads((ROOT / f'data/rt/{k}.json').read_text(encoding='utf-8'))['c']:
            idx[c['u'].split(' ')[0] + '|' + c['n']] = (k, c)
    out = {k: [] for k in REGS}; none = []; rep = collections.Counter(); notes = []
    for c in D:
        hit = [idx[n] for n in rm.get(c['id'], []) if n in idx]
        base = {x: c.get(x) for x in ('id', 'name', 'road', 'hh', 'yr', 'x', 'y')}
        if not hit:
            none.append({**base, 't': c['t']}); continue
        L = hit[0][0]
        R = {k: rng(AR.get(c['id'] + '|' + k), k) for k in c['t']}
        ka = {k: [] for k in c['t']}; extra = []
        for a in sorted({float(a) for _, rc in hit for a in rc['t']}):
            best = min(((0 if lo - 0.011 <= a <= hi + 0.011 else min(abs(a - lo), abs(a - hi)), k) for k, (lo, hi) in R.items()), default=None)
            (ka[best[1]] if best and best[0] <= 1.0 else extra).append(a)
        for k in c['t']:
            n1 = sum(1 for t in c['t'][k] if t[0] >= '2022-01-01')
            n2 = sum(len(ts) for _, rc in hit for x, ts in rc['t'].items() if float(x) in ka[k])
            rep['거래 수 같음' if n1 == n2 else '거래 수 다름'] += 1
            if n1 != n2:
                notes.append(f"{c['id']} {c['name']} {k}: 지금 {n1}건 → 지역 파일 {n2}건 (전용 {ka[k]})")
        if extra:
            rep['지금은 없는 평형이 생기는 단지'] += 1; notes.append(f"{c['id']} {c['name']}: 새로 생기는 전용면적 {extra}")
        out[L].append({**base, 'src': [rc['i'] for _, rc in hit], 'ka': ka})
    (ROOT / 'data/cur.json').write_text(json.dumps({'c': out, 'none': none}, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f"덧입힘: {sum(len(v) for v in out.values())}곳 ({', '.join(f'{k} {len(v)}' for k, v in out.items())}) · 짝 없음 {len(none)}곳")
    print(dict(rep))
    for n in notes:
        print(' ', n)
    print('짝 없음:', [(c['id'], c['name'], sum(len(t) for t in c['t'].values())) for c in none])


if __name__ == '__main__':
    main()
