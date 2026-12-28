#!/usr/bin/env python3
"""텐(ten.co.kr)에서 받은 주간 자료를 index.html 에 반영한다.

사용:
  python3 scripts/ten/make_js.py kb        # KB시세 수집용 브라우저 코드 출력
  python3 scripts/ten/make_js.py listings  # 매물 수집용 브라우저 코드 출력
  python3 scripts/ten/apply_week.py --week 2026-12-14 --listings w.txt [--kb kb.txt --kbdate 2026-12-07]

w.txt : listings.js 의 LOUT.lines 를 한 줄에 하나씩 ('단지ID|평형키=최저,최고,건수,중앙값,걸러낸 최저,걸러낸 최고;호가,동,층;...')
kb.txt: kb.js 의 KBOUT.lines 를 한 줄에 하나씩 ('단지ID|평형키=하한,평균,상한')
--check 로 LOUT.meta 값(keys,cs,ni,nt)을 넘기면 옮겨 적은 내용이 맞는지 검산한다. 예: --check 192,2422481,795,1063
"""
import argparse, os, re, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HTML = os.path.join(ROOT, 'index.html')


def read_lines(p):
    return [l.strip() for l in open(p, encoding='utf-8') if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--week', required=True, help='매물 기준일 YYYY-MM-DD (월요일)')
    ap.add_argument('--listings', required=True)
    ap.add_argument('--check')
    ap.add_argument('--rows-out', help='주별 요약을 index.html 에 적지 않고 이 파일(JSON)로 낸다. 비공개 표에 올릴 때 쓴다')
    ap.add_argument('--kb')
    ap.add_argument('--kbdate', help='KB 시세기준일 YYYY-MM-DD')
    a = ap.parse_args()
    assert re.fullmatch(r'\d{4}-\d\d-\d\d', a.week)
    s = open(HTML, encoding='utf-8').read()

    # 1) 주별 매물 구간
    W = {}; ROWS = []; cs = ni = nt = 0
    for l in read_lines(a.listings):
        key, rest = l.split('=', 1); parts = rest.split(';'); h = parts[0].split(','); lo, hi, n, m = h[:4]
        trim = ',tl:%s,th:%s' % (h[4], h[5]) if len(h) == 6 else ''
        it = [p.split(',') for p in parts[1:]]
        assert all(len(x) == 3 for x in it) and len(it) == min(8, int(n)) and float(lo) == float(it[0][0]), l
        cs += round(float(lo) * 100) + round(float(hi) * 100) + int(n); nt += int(n)
        for x in it: cs += round(float(x[0]) * 100); ni += 1
        # 매물 상세(동·층·호가 목록)는 사이트 파일에 남기지 않는다. 적정 기준가 보정에 쓰는 두 숫자만 적는다:
        # r1 = 가장 낮은 호가, r2 = 두 번째로 낮은 호가. 저층(1~3층·'저')은 ÷0.96 으로 일반층 값으로 환산하고, 걸러낸 최저(tl)보다 싼 이상치는 뺀다
        fl0 = lambda f: f.split('/')[0]
        lowf = lambda f: fl0(f) == '저' or (fl0(f).isdigit() and int(fl0(f)) <= 3)
        base = float(h[4]) if len(h) == 6 else float(lo)
        refs = sorted((float(x[0]) / 0.96 if lowf(x[2]) else float(x[0])) for x in it if float(x[0]) >= base - 1e-9) or [base]
        fmt = lambda v: ('%.3f' % v).rstrip('0').rstrip('.')
        ROWS.append({'key': key, 'w': a.week, 'lo': float(lo), 'hi': float(hi), 'n': int(n), 'm': float(m), **({'tl': float(h[4]), 'th': float(h[5])} if len(h) == 6 else {}), 'r1': float(fmt(refs[0])), **({'r2': float(fmt(refs[1]))} if len(refs) > 1 else {})})
        W[key] = "{w:'%s',lo:%s,hi:%s,n:%s,m:%s%s,r1:%s%s}" % (a.week, lo, hi, n, m, trim, fmt(refs[0]), ',r2:' + fmt(refs[1]) if len(refs) > 1 else '')
    got = (len(W), cs, ni, nt); print('매물', got)
    if a.check:
        want = tuple(int(x) for x in a.check.split(','))
        if got != want: sys.exit(f'검산 불일치: 받은 값 {got}, 기대 값 {want}. 옮겨 적은 내용을 다시 확인하세요.')
    i0 = s.index('const SNAP={'); i1 = s.index('\n};', i0)
    valid = set(re.findall(r"'([a-z0-9]+\|\d+)'", s[i0:i1])) | set(f"{c}|{k}" for c, t in re.findall(r'"id":"([a-z0-9]+)".*?"t":\{(.*?)\}\}', s[:i0]) for k in re.findall(r'"(\d+)":\[', t))
    # SNAP 은 비공개 표로 옮긴 뒤 비워 두므로(push_weeks.py), 평형키는 spec.tsv 에서도 확인한다
    for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'spec.tsv'), encoding='utf-8'):
        f = l.rstrip('\n').split('\t')
        if len(f) == 5 and not l.startswith('#'): valid |= {f[0] + '|' + x.split('@')[0] for x in f[4].split(',')}
    bad = [k for k in W if k not in valid and not re.match(r'r\d{5}a[a-z0-9]+\|\d+$', k)]  # r지역코드a… 는 넓힌 지역의 단지(make_map.py)
    if bad: sys.exit(f'사이트에 없는 평형키: {bad[:10]}')
    if a.rows_out:
        import json
        json.dump(ROWS, open(a.rows_out, 'w', encoding='utf-8')); print('주별 요약', len(ROWS), '줄을 파일로 냄(index.html 에는 적지 않음)')
        W = {}
    ask = {k: (p, sup) for k, p, sup in re.findall(r"'([^']+)':\{p:([\d.]+),sup:(\d+)\}", s[s.index('ASK={'):i0])}
    askdate = re.search(r"const ASK_DATE='([\d-]+)'", s).group(1)
    out = []; done = set(); dup = 0
    for ln in s[i0:i1].split('\n'):
        m = re.match(r"\s*'([^']+)':\[(.*)\],?\s*$", ln)
        if m and m.group(1) in W:
            k = m.group(1); done.add(k)
            old = re.sub(r",?\{w:'%s',[^{}]*\}" % a.week, '', m.group(2)).lstrip(',')  # 같은 주 기록이 있으면 새로 받은 것으로 바꾼다
            if old != m.group(2): dup += 1
            ln = " '%s':[%s]," % (k, ','.join(x for x in (old, W[k]) if x))
        out.append(ln)
    if len(out) > 1 and not out[-1].rstrip().endswith(','): out[-1] = out[-1].rstrip() + ','
    for k in W:
        if k in done: continue
        pre = "{w:'%s',lo:%s,hi:%s,n:0,sup:%s}," % (askdate, ask[k][0], ask[k][0], ask[k][1]) if k in ask else ''
        out.append(" '%s':[%s%s]," % (k, pre, W[k]))
    out[-1] = out[-1].rstrip(',')
    s = s[:i0] + '\n'.join(out) + s[i1:]
    if not a.rows_out: print(f'주차 {a.week}: 새로 추가 {len(W) - dup}개 평형, 같은 주 기록을 바꿈 {dup}개')

    # 2) KB시세 기본값
    if a.kb:
        assert a.kbdate and re.fullmatch(r'\d{4}-\d\d-\d\d', a.kbdate)
        ent = []
        for l in read_lines(a.kb):
            key, v = l.split('='); lo, mid, hi = v.split(',')
            float(lo); float(mid); float(hi)
            if key not in valid: sys.exit(f'사이트에 없는 평형키: {key}')
            ent.append("'%s':{mid:%s,lo:%s,hi:%s,d:'%s'}" % (key, mid, lo, hi, a.kbdate))
        if len(ent) < 200: sys.exit(f'KB시세가 {len(ent)}개뿐입니다. 수집이 덜 된 것 같아 반영하지 않습니다.')
        s, n = re.subn(r"const KB0=\{.*?\};", lambda _: 'const KB0={' + ','.join(ent) + '};', s, count=1); assert n == 1
        y, mo, d = a.kbdate.split('-')
        s = re.sub(r"KB시세 일반거래가\(매매 평균가\)·하한·상한, 억 원\. ten\.co\.kr 시세조회\(KB시세 참조\) [\d-]+ 기준", f"KB시세 일반거래가(매매 평균가)·하한·상한, 억 원. ten.co.kr 시세조회(KB시세 참조) {a.kbdate} 기준", s)
        s = re.sub(r"KB시세 일반거래가는 \d+년 \d+월 \d+일 기준", f"KB시세 일반거래가는 {y}년 {int(mo)}월 {int(d)}일 기준", s)
        print(f'KB시세 {len(ent)}개 평형, 기준일 {a.kbdate}')

    # 3) 계산 기준일(TODAY)이 이번 주 기준일보다 앞서 있으면 맞춘다. 앞서 있으면 이번 주 매물이 계산에서 빠진다.
    m = re.search(r'const TODAY=new Date\((\d+),(\d+),(\d+)\);', s)
    y, mo, d = (int(x) for x in a.week.split('-'))
    if (int(m.group(1)), int(m.group(2)) + 1, int(m.group(3))) < (y, mo, d):
        s = s.replace(m.group(0), f'const TODAY=new Date({y},{mo - 1},{d});', 1); print('계산 기준일을', a.week, '로 맞춤')

    v = str(int(time.time()))
    s, n = re.subn(r"const VER='\d+';", f"const VER='{v}';", s, count=1); assert n == 1
    open(HTML, 'w', encoding='utf-8').write(s)
    open(os.path.join(ROOT, 'version.txt'), 'w').write(v)
    print('index.html 갱신 완료')


if __name__ == '__main__':
    main()
