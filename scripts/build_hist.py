#!/usr/bin/env python3
"""2006년부터의 옛 실거래를 단지·면적·연도별 요약으로 만들어 data/hist/<지역코드>.json 에 둔다.

지역 실거래 파일(data/rt)은 최근 60개월만 담는다. 그 앞 기간은 거래를 낱낱이 두지 않고 연도별로
[연도(두 자리), 거래 수, 중앙값(억), 최고가(억), 최고가 계약일(yymmdd), 최고가 층] 만 남긴다(전고점·장기 상승률용).

- 지역 하나를 다 받아야 파일을 쓴다. 하루 호출 한도에 걸리면 거기서 멈추고, 다음 실행 때 남은 지역부터 이어 받는다.
- 이미 만든 지역은, 지역 실거래 파일의 시작 달이 뒤로 밀려 빠지게 된 달만 더 받아 붙인다.
- 지금 지역 파일에 있는 단지(일련번호 또는 법정동·지번·단지명이 같은 단지)의 거래만 쓴다.

환경변수 MOLIT_KEY. 사용법: python3 scripts/build_hist.py [--max N] [--only 코드,코드] [--fixture dir] [--from 200601]
"""
import os, sys, json, statistics, datetime
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import update_rt as U  # noqa: E402

OUT = os.path.join(U.ROOT, 'data', 'hist')
START = '200601'


def ym_range(a, b):
    """a ≤ ym ≤ b (YYYYMM 글자)"""
    y, m, out = int(a[:4]), int(a[4:]), []
    while f'{y}{m:02d}' <= b:
        out.append(f'{y}{m:02d}')
        m += 1
        if m == 13: y, m = y + 1, 1
    return out


def prev_ym(ym):
    y, m = int(ym[:4]), int(ym[4:])
    return f'{y - 1}12' if m == 1 else f'{y}{m - 1:02d}'


def ids_of(j):
    """지역 파일 → (일련번호 → 단지 번호, (법정동, 지번, 단지명) → 단지 번호)"""
    by_s, by_j = {}, {}
    for c in j['c']:
        if c.get('s'): by_s[c['s']] = c['i']
        by_j[(c['u'], c.get('j', ''), c['n'])] = c['i']
    return by_s, by_j


def summarize(rows, by_s, by_j, acc):
    """acc[단지][면적][연도] = 가격 목록(계약일·층 포함)"""
    miss = 0
    for r in rows:
        i = by_s.get(r['s']) or by_j.get((r['u'], r['j'], r['n']))
        if not i:
            miss += 1
            continue
        acc.setdefault(i, {}).setdefault(U.akey(r['a']), {}).setdefault(r['d'][2:4], []).append((r['p'], r['d'], r['f']))
    return miss


def pack(acc, old=None):
    """acc → {단지: {면적: [[yy, n, 중앙값, 최고가, yymmdd, 층], ...]}}. old 가 있으면 같은 연도는 합친다(달이 더 붙을 때)."""
    out = {}
    for i, areas in acc.items():
        for a, years in areas.items():
            rows = []
            for yy, ts in sorted(years.items()):
                mx = max(ts)
                rows.append([int(yy), len(ts), round(statistics.median(t[0] for t in ts), 4), mx[0], int(mx[1][2:4] + mx[1][5:7] + mx[1][8:10]), mx[2]])
            out.setdefault(i, {})[a] = rows
    if old:
        for i, areas in old.items():
            for a, rows in areas.items():
                cur = {r[0]: r for r in out.setdefault(i, {}).get(a, [])}
                for r in rows:
                    if r[0] in cur:   # 같은 연도에 달이 더 붙음: 건수는 더하고 중앙값은 건수로 가중, 최고가는 큰 쪽
                        c = cur[r[0]]; n = c[1] + r[1]; hi = c if c[3] >= r[3] else r
                        cur[r[0]] = [r[0], n, round((c[2] * c[1] + r[2] * r[1]) / n, 4), hi[3], hi[4], hi[5]]
                    else:
                        cur[r[0]] = r
                out[i][a] = [cur[y] for y in sorted(cur)]
    return out


def main():
    args = sys.argv[1:]
    opt = lambda k, d=None: args[args.index(k) + 1] if k in args else d
    mx = int(opt('--max', '999')); only = set((opt('--only') or '').split(',')) - {''}; fixture = opt('--fixture'); start = opt('--from', START)
    key = os.environ.get('MOLIT_KEY', '')
    if not key and not fixture: sys.exit('MOLIT_KEY 가 없습니다')
    os.makedirs(OUT, exist_ok=True)
    done = todo = 0
    for rk, sido, name, codes in U.REGIONS:
        if only and rk not in only: continue
        rp = os.path.join(U.RT, rk + '.json')
        if not os.path.exists(rp): continue
        j = json.load(open(rp, encoding='utf-8')); to = prev_ym(j['from'][:4] + j['from'][5:7])
        hp = os.path.join(OUT, rk + '.json'); old = json.load(open(hp, encoding='utf-8')) if os.path.exists(hp) else None
        yms = ym_range(start, to) if not old else ym_range(ym_range(old['to'], to)[1] if old['to'] < to else '999999', to)
        if not yms: continue
        if done >= mx:
            todo += 1
            continue
        by_s, by_j = ids_of(j); acc = {}; miss = [0]; n = [0]

        def work(job):
            c, ym = job
            rows = [r for x in U.fetch(c, ym, key, fixture) for r in U.parse_full(x)]
            return rows

        try:
            with ThreadPoolExecutor(U.WORKERS) as ex:
                for rows in ex.map(work, [(c, ym) for c in codes for ym in yms]):
                    n[0] += len(rows); miss[0] += summarize(rows, by_s, by_j, acc)
        except U.Quota as e:
            U.STOP.set()
            print(f'{sido} {name}: 호출 한도에 걸려 멈춤({e}). 이 지역은 다음에 처음부터 다시 받습니다.')
            todo += 1
            break
        except Exception as e:   # 접속이 잠깐 끊긴 경우: 이 지역만 건너뛰고(다음 실행에서 다시) 다음 지역으로
            print(f'{sido} {name}: 받다가 실패({type(e).__name__}: {str(e)[:80]}). 다음 실행에서 다시 받습니다.')
            todo += 1; U.FAILS[0] = 0
            continue
        c = pack(acc, old and old['c'])
        json.dump({'k': rk, 'from': (old or {}).get('from', start[:4] + '-' + start[4:]), 'to': to, 'c': c}, open(hp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        done += 1
        print(f'{sido} {name}: {yms[0]}~{yms[-1]} 거래 {n[0]}건, 지금 단지에 못 맞춘 거래 {miss[0]}건, 단지 {len(c)}곳, {os.path.getsize(hp) // 1024}KB')
    left = sum(1 for r in U.REGIONS if (not only or r[0] in only) and os.path.exists(os.path.join(U.RT, r[0] + '.json')) and not os.path.exists(os.path.join(OUT, r[0] + '.json')))
    print(f'이번에 만든 지역 {done}곳' + (f', 아직 없는 지역 {left}곳 (다음 실행에서 이어 받음)' if left else ', 모든 지역 완료'))


if __name__ == '__main__':
    main()
