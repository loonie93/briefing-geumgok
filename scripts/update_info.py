#!/usr/bin/env python3
"""서울·경기 실거래 단지에 세대수와 평형별 공급면적을 채운다.

자료 (공공데이터포털, 실거래와 같은 인증키 · 각각 활용신청 필요)
  A. 국토교통부_공동주택 단지 목록제공 서비스      AptListService4/getSigunguAptList4      → 단지코드·법정동코드
  B. 국토교통부_공동주택 기본 정보제공 서비스      AptBasisInfoServiceV5/getAphusBassInfoV5 → 세대수·주소
  C. 국토교통부_건축HUB_건축물대장정보 서비스      BldRgstHubService/getBrExposPubuseAreaInfo → 호별 전유·공용 면적
                                                   BldRgstHubService/getBrRecapTitleInfo·getBrTitleInfo → 세대수(보완)

  MOLIT_KEY=... python3 scripts/update_info.py [--kapt 4500] [--hub 6000] [--only 41135] [--probe]

하루 호출 한도가 있어 여러 날에 걸쳐 이어 받는다. 받은 것은 data/info 에 쌓이고 다시 받지 않는다.
  data/info/_kapt/<시군구>.json   K-apt 단지 원자료 캐시 {단지코드: {n,b,d,h,a,r}}
  data/info/<시군구>.json         화면이 읽는 결과 {"c": {단지id: {"h": 세대수, "s": {전용: 공급㎡}, "x": 시도 표시}}}
"""
import argparse
import concurrent.futures as cf
import json
import os
import pathlib
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
RT = ROOT / 'data/rt'
OUT = ROOT / 'data/info'
BASE = 'https://apis.data.go.kr/1613000/'
ETC = re.compile(r'주차|기계|전기|관리|경비|노인|경로|주민|보육|어린이|유치원|복리|근린|펌프|저수|물탱크|발전|변전|통신|방재|MDF|창고|대피|공동시설|운동|독서|도서|커뮤니티|휘트니스|피트니스|체육|사무|상가|판매|부속')


class Stop(Exception):
    """활용신청 전이거나 하루 한도를 넘음: 이 자료는 오늘 더 받지 않는다."""


PROBE = [False]
KTHREADS = [2]  # 6개로 늘렸더니 서버가 한꺼번에 못 받아 전부 시간 초과가 났다(2026-12-24). 2개가 한계
DEADLINE = [0.0]  # 이 시각을 넘으면 그만 받고 저장한다 (작업 제한 시간 안에 커밋까지 끝내려고)


class Api:
    def __init__(self, key, limit, name):
        self.key, self.limit, self.name, self.n, self.lock, self.dead = key, limit, name, 0, threading.Lock(), None
        self.empty, self.gap, self.t = [], 0.12, 0.0

    def get(self, path, **q):
        if self.dead:
            raise Stop(self.dead)
        if DEADLINE[0] and time.time() > DEADLINE[0]:
            raise Stop('이번 실행 시간을 다 썼습니다. 다음 실행에서 이어 받습니다')
        with self.lock:
            if self.n >= self.limit:
                self.dead = f'{self.name}: 이번 실행 한도 {self.limit}번을 다 썼습니다'
                raise Stop(self.dead)
            self.n += 1
            w = self.t + self.gap - time.time()  # 호출 사이를 조금 띄운다 (너무 빠르면 빈 응답이 온다)
            if w > 0:
                time.sleep(w)
            self.t = time.time()
        url = BASE + path + '?serviceKey=' + urllib.parse.quote(self.key, safe='%') + '&' + urllib.parse.urlencode(q)
        txt, last = None, None
        for i in range(3):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'buriping-info'}), timeout=40) as r:
                    txt = r.read().decode('utf-8', 'replace')
                break
            except urllib.error.HTTPError as e:
                txt = e.read().decode('utf-8', 'replace')
                last = f'HTTP {e.code}'
                if e.code in (401, 403, 429) or 'SERVICE' in txt or 'LIMITED' in txt:
                    break
                time.sleep(2 + i * 3)
            except Exception as e:  # 시간 초과 등
                last = str(e)
                time.sleep(2 + i * 3)
        if txt is None:
            raise RuntimeError(f'{path} 호출 실패: {last}')
        res = parse(txt, self, last)
        if not res[0] and len(self.empty) < 4:
            self.empty.append(f'{path} {q} → {(last or "")} {txt[:400]!r}')
        return res


def parse(txt, api, http=None):
    """(items, totalCount). JSON·XML 둘 다 받는다. 인증·한도 오류면 Stop."""
    t = txt.lstrip()
    code = msg = None
    items, total = [], 0
    if t.startswith('{'):
        j = json.loads(t)
        r = j.get('response', j)
        h = r.get('header', {})
        code, msg = str(h.get('resultCode', '')), str(h.get('resultMsg', ''))
        b = r.get('body') or {}
        it = b.get('items', b.get('item'))
        if isinstance(it, dict) and 'item' in it:
            it = it['item']
        if isinstance(it, dict):
            it = [it]
        items = it if isinstance(it, list) else []
        total = int(b.get('totalCount') or len(items) or 0)
    elif t.startswith('<'):
        try:
            x = ET.fromstring(t)
        except ET.ParseError:
            raise RuntimeError('응답을 읽지 못했습니다: ' + t[:200])
        f = lambda *n: next((e.text for k in n for e in x.iter(k) if e.text), '')
        code, msg = f('resultCode', 'returnReasonCode'), f('resultMsg', 'returnAuthMsg', 'errMsg')
        items = [{c.tag: (c.text or '') for c in e} for e in x.iter('item')]
        total = int(f('totalCount') or len(items) or 0)
    else:
        code, msg = 'ERR', t[:200]
    bad = (msg or '') + ' ' + (http or '') + ' ' + t[:300]
    if re.search(r'SERVICE_KEY_IS_NOT_REGISTERED|SERVICE_ACCESS_DENIED|PERMISSION_DENIED|LIMITED_NUMBER|DEADLINE_HAS_EXPIRED|UNREGISTERED|Unauthorized|Forbidden|HTTP 40[13]|HTTP 429', bad):
        api.dead = f'{api.name}: 활용신청이 안 됐거나 하루 한도를 넘었습니다 ({(msg or http or t[:80]).strip()})'
        raise Stop(api.dead)
    if code and code not in ('00', '000', '0', '200', 'INFO-000', '03', 'INFO-200'):
        raise RuntimeError(f'오류 {code}: {msg}')
    return items, total


def norm(s):
    return re.sub(r'[\s()\-·.,]|아파트|단지', '', s or '')


def jibun(j):
    """'77' → ('0','0077','0000'), '산12-3' → ('1','0012','0003')"""
    m = re.match(r'^\s*(산)?\s*(\d+)(?:-(\d+))?', j or '')
    if not m:
        return None
    return ('1' if m.group(1) else '0', m.group(2).zfill(4), (m.group(3) or '0').zfill(4))


def load(p, d):
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return d


def save(p, o):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(o, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


# ---------- A·B. K-apt: 세대수 ----------
def kapt_region(k, la, ba):
    p = OUT / '_kapt' / f'{k}.json'
    c = load(p, {})
    if not c.get('_list'):
        rows, page = [], 1
        while True:
            it, total = [], 0
            for i in range(3):
                it, total = la.get('AptListService4/getSigunguAptList4', sigunguCode=k, pageNo=page, numOfRows=1000)
                if it:
                    break
                time.sleep(2 + 3 * i)
            rows += it
            if not it or len(rows) >= total:
                break
            page += 1
        for r in rows:
            code = r.get('kaptCode')
            if code:
                c.setdefault(code, {}).update({'n': r.get('kaptName', ''), 'b': str(r.get('bjdCode', '')), 'd': r.get('as3') or r.get('as4') or ''})
        if rows:
            c['_list'] = time.strftime('%Y-%m-%d')
        save(p, c)
    todo = [code for code, v in c.items() if code != '_list' and v.get('v') != 3]  # v3: 세대수를 hoCnt 로 읽음 (kaptdaCnt 는 실제 세대수와 다른 단지가 많다)

    def one(code):
        v = {}
        for i in range(2):
            it, _ = ba.get('AptBasisInfoServiceV5/getAphusBassInfoV5', kaptCode=code)
            v = it[0] if it else {}
            if v.get('kaptAddr') or v.get('doroJuso') or v.get('kaptdaCnt'):
                break
            time.sleep(1)
        else:
            return code, None
        try:
            h = int(float(v.get('hoCnt') or 0)) or int(float(v.get('kaptdaCnt') or 0))
        except (TypeError, ValueError):
            h = 0
        o = {'h': h, 'a': v.get('kaptAddr') or '', 'r': v.get('doroJuso') or '', 'v': 3}
        # 단지 정보: 사용승인일·현관구조·난방·관리사무소 전화·건설사
        for key, src in (('u', 'kaptUsedate'), ('hall', 'codeHallNm'), ('heat', 'codeHeatNm'), ('tel', 'kaptTel'), ('bc', 'kaptBcompany')):
            t = str(v.get(src) or '').strip()
            if t and t not in ('-', '0', 'null', 'None'):
                o[key] = t
        if c.get(code, {}).get('v') == 2:  # 세대수만 다시 받는 단지: 주차 등 나머지는 이미 있으므로 상세정보를 또 부르지 않는다
            return code, o
        try:  # 주차 대수(지상 + 지하): 상세정보
            it, _ = ba.get('AptBasisInfoServiceV5/getAphusDtlInfoV5', kaptCode=code)
            d = it[0] if it else {}
            if PROBE[0] and len(PROBE) < 3:
                PROBE.append(1)
                print('  [probe] K-apt 기본정보:', json.dumps(v, ensure_ascii=False)[:900])
                print('  [probe] K-apt 상세정보:', json.dumps(d, ensure_ascii=False)[:900])
            pk = sum(int(float(d.get(x) or 0)) for x in ('kaptdPcnt', 'kaptdPcntu'))
            if pk:
                o['pk'] = pk
        except Stop:
            raise
        except Exception as e:
            print(f'  K-apt 상세 {code}: {e}')
        return code, o

    stop = None
    with cf.ThreadPoolExecutor(KTHREADS[0]) as ex:  # 서버 응답이 한 건에 몇 초씩 걸려서 여러 개를 함께 기다린다
        for f in [ex.submit(one, code) for code in todo]:
            try:
                code, v = f.result()
                if v:
                    c[code].update(v)
            except Stop as e:
                stop = e
            except Exception as e:
                print(f'  K-apt {k}: {e}')
    save(p, c)
    if stop:
        raise stop
    return c


def kapt_match(reg, kc):
    """실거래 단지 ↔ K-apt 단지. 도로명 주소 → 동+지번 → 동+이름 순."""
    by_road, by_jb, by_nm, dong = {}, {}, {}, {}
    for code, v in kc.items():
        if code == '_list' or not v.get('h') or v.get('v') != 3:  # 예전 방식으로 받은 세대수는 쓰지 않는다
            if code != '_list' and v.get('d') and v.get('b'):
                dong.setdefault(v['d'], v['b'])
            continue
        if v.get('d') and v.get('b'):
            dong.setdefault(v['d'], v['b'])
        m = re.search(r'([가-힣0-9]+(?:로|길)(?:\s?\d+번?길)?)\s*(\d+(?:-\d+)?)\s*$', v.get('r', '').strip())
        if m:
            by_road.setdefault(re.sub(r'\s', '', m.group(1)) + ' ' + m.group(2), []).append(v)
        m = re.search(r'([가-힣0-9]+(?:동|리|가))\s+(산?\s?\d+(?:-\d+)?)', v.get('a', ''))
        if m:
            by_jb.setdefault(m.group(1) + ' ' + m.group(2).replace(' ', ''), []).append(v)
        by_nm.setdefault((v.get('d', ''), norm(v.get('n'))), []).append(v)
    out = {}
    for c in reg['c']:
        d = c['u'].split(' ')[-1]
        v = None
        m = re.match(r'^(.*\S)\s+(\d+(?:-\d+)?)$', c.get('r') or '')
        if m:
            v = by_road.get(re.sub(r'\s', '', m.group(1)) + ' ' + m.group(2))
        v = v or by_jb.get(d + ' ' + (c.get('j') or '').replace(' ', '')) or by_nm.get((d, norm(c['n'])))
        if v:
            out[c['i']] = v[0]
    return out, dong


# ---------- C. 건축물대장: 평형별 공급면적 · 세대수 보완 ----------
def dong_key(x):
    """건축물대장의 동 이름을 실거래의 동 표기와 맞춘다: '제405동' '405 동' → '405', '가동' → '가'"""
    x = re.sub(r'\s', '', str(x or ''))
    x = re.sub(r'^제', '', x)
    return re.sub(r'동$', '', x)[:8]


def floors_of(ha, q, probe=False):
    """표제부(동마다 한 줄)에서 아파트 동의 지상 층수. {동: 층수}. 동 이름이 없으면 ''."""
    out, page = {}, 1
    while page <= 3:
        it, total = ha.get('BldRgstHubService/getBrTitleInfo', numOfRows=100, pageNo=page, **q)
        if probe and page == 1:
            print('  [probe] 표제부(동별):', json.dumps([{x: r.get(x) for x in ('dongNm', 'bldNm', 'grndFlrCnt', 'mainPurpsCdNm', 'etcPurps', 'hhldCnt')} for r in it[:8]], ensure_ascii=False), '총', total)
        if not it:
            break
        for r in it:
            try:
                fl = int(float(r.get('grndFlrCnt') or 0)); hh = int(float(r.get('hhldCnt') or 0))
            except (TypeError, ValueError):
                continue
            nm = f"{r.get('mainPurpsCdNm') or ''}{r.get('etcPurps') or ''}"
            if fl < 3 or not ('아파트' in nm or '공동주택' in nm or hh > 0):
                continue   # 상가·관리동·주차장 등
            d = dong_key(r.get('dongNm'))
            out[d] = max(out.get(d, 0), fl)
        if page * 100 >= (total or 0):
            break
        page += 1
    return out


def hub_one(k, c, bjd, ha, need_h, probe=False, area=True, title=True, floors=True):
    jb = jibun(c.get('j'))
    if not jb:
        return {'x': 1, 'rc': 1, 'fc': 1}
    if not bjd:
        return {}  # 법정동코드를 아직 모름: 다음 실행에서 다시
    q = dict(sigunguCd=k, bjdongCd=bjd[-5:], platGbCd=jb[0], bun=jb[1], ji=jb[2], _type='json')
    want = sorted(float(a) for a in c['t'])
    units, page, total, seen = {}, 1, None, 0
    while area and page <= 12:
        it, total = ha.get('BldRgstHubService/getBrExposPubuseAreaInfo', numOfRows=100, pageNo=page, **q)
        if probe and page == 1:
            print('  [probe] 전유공용면적 첫 줄들:', json.dumps(it[:6], ensure_ascii=False)[:1500], '총', total)
        if not it:
            break
        seen += len(it)
        for r in it:
            try:
                a = float(r.get('area') or 0)
            except (TypeError, ValueError):
                continue
            u = units.setdefault((str(r.get('dongNm') or r.get('bldNm') or ''), str(r.get('hoNm') or '')), {'e': 0.0, 'p': 0.0})
            nm = f"{r.get('mainPurpsCdNm') or ''} {r.get('etcPurps') or ''}"
            if str(r.get('exposPubuseGbCd')) == '1' or r.get('exposPubuseGbCdNm') == '전유':
                if '아파트' in nm or '공동주택' in nm or '주택' in nm or not nm.strip():
                    u['e'] += a
            elif not ETC.search(nm):  # 주거공용(계단실·복도·승강기홀 등). 지하에 있는 것도 포함
                u['p'] += a
        got = by_type(units, want)
        if seen >= (total or 0) or all(len(got.get(w, [])) >= 3 for w in want):
            break
        page += 1
    res = {}
    if floors:   # 동별 지상 층수(탑층 판단용). 못 찾아도 다시 묻지 않게 표시해 둔다
        try:
            fl = floors_of(ha, q, probe)
            res['fc'] = 1
            if fl:
                res['fl'] = fl
        except Stop:
            raise
        except Exception as e:
            print(f"  층수 {c['n']}: {e}")
    if not title:
        return res
    if area:
        got = by_type(units, want)
        res = {'s': {f'{w:g}': round(statistics.median(v), 2) for w, v in got.items() if v}}
        if res['s']:  # 읽은 범위에 없던 타입은 같은 단지의 공급/전용 비율로 채운다
            rt = statistics.median(v / float(w) for w, v in res['s'].items())
            for w in want:
                res['s'].setdefault(f'{w:g}', round(w * rt, 2))
        if not res['s']:
            res = {'x': 1}
    try:
        num = lambda r, x: float(r.get(x) or 0)
        it, _ = ha.get('BldRgstHubService/getBrRecapTitleInfo', numOfRows=10, pageNo=1, **q)
        if not it:  # 한 동짜리는 총괄표제부가 없다
            it, _ = ha.get('BldRgstHubService/getBrTitleInfo', numOfRows=100, pageNo=1, **q)
            it = [r for r in it if '아파트' in f"{r.get('mainPurpsCdNm') or ''}{r.get('etcPurps') or ''}" or len(it) == 1]
        if probe:
            print('  [probe] 표제부:', json.dumps(it[:1], ensure_ascii=False)[:1200])
        res['rc'] = 1
        if it:
            h = sum(int(num(r, 'hhldCnt')) for r in it)
            if h and need_h:
                res['h'] = h
            r0 = max(it, key=lambda r: num(r, 'totArea'))
            f = {}
            if num(r0, 'vlRat') > 0:
                f['vl'] = round(num(r0, 'vlRat'), 1)
            if num(r0, 'bcRat') > 0:
                f['bcr'] = round(num(r0, 'bcRat'), 1)
            ua = str(r0.get('useAprDay') or '').strip()
            if len(ua) == 8 and ua.isdigit():
                f['ua'] = ua
            pk = sum(int(num(r, x)) for r in it for x in ('indrMechUtcnt', 'oudrMechUtcnt', 'indrAutoUtcnt', 'oudrAutoUtcnt'))
            pk = pk or int(num(r0, 'totPkngCnt'))
            if pk:
                f['pkb'] = pk
            if f:
                res['f'] = f
    except Stop:
        raise
    except Exception as e:
        print(f"  표제부 {c['n']}: {e}")
    return res


def by_type(units, want):
    """전용면적별 공급면적 후보. 공급/전용이 1.1~1.7 인 호만 쓴다."""
    got = {}
    for u in units.values():
        if u['e'] <= 0 or u['p'] <= 0:
            continue
        ratio = (u['e'] + u['p']) / u['e']
        if not 1.1 <= ratio <= 1.7:
            continue
        w = min(want, key=lambda x: abs(x - u['e'])) if want else None
        if w is not None and abs(w - u['e']) <= 0.06:
            got.setdefault(w, []).append(u['e'] + u['p'])
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--kapt', type=int, default=4500)
    ap.add_argument('--hub', type=int, default=9000)
    ap.add_argument('--only', default='')
    ap.add_argument('--probe', action='store_true')
    ap.add_argument('--probe-kapt', default='', help='K-apt 단지 코드(쉼표). 기본정보 응답 원본만 출력하고 끝낸다')
    ap.add_argument('--minutes', type=float, default=80)
    ap.add_argument('--kshare', type=float, default=0.4, help='전체 시간 가운데 K-apt 에 쓸 몫')
    a = ap.parse_args()
    DEADLINE[0] = time.time() + a.minutes * 60
    PROBE[0] = a.probe
    key = os.environ.get('MOLIT_KEY', '').strip()
    if not key:
        print('MOLIT_KEY 가 없어 건너뜁니다.')
        return 0
    idx = load(RT / 'index.json', {'regions': []})
    ks = [r['k'] for r in idx['regions'] if not a.only or r['k'] in a.only.split(',')]
    if a.probe:
        ks = ks[:1] if a.only else ['41135']
        a.kapt = min(a.kapt, 40)
    la, ba, ha = Api(key, 400, '단지 목록'), Api(key, a.kapt, '단지 기본정보'), Api(key, a.hub, '건축물대장')
    if a.probe_kapt:  # 세대수 항목 점검용: 저장하지 않고 응답만 보여 준다
        for code in a.probe_kapt.split(','):
            it, _ = ba.get('AptBasisInfoServiceV5/getAphusBassInfoV5', kaptCode=code.strip())
            print('[probe-kapt]', code, json.dumps(it[0] if it else None, ensure_ascii=False))
        return 0
    regs = {k: load(RT / f'{k}.json', None) for k in ks}
    regs = {k: v for k, v in regs.items() if v}
    info = {k: load(OUT / f'{k}.json', {'c': {}}) for k in regs}
    dongs = {}
    # A·B
    kstop = None
    kfail = 0
    hub_deadline = DEADLINE[0]
    DEADLINE[0] = time.time() + a.minutes * 60 * a.kshare
    for k, reg in regs.items():
        try:
            kc = kapt_region(k, la, ba) if not kstop else load(OUT / '_kapt' / f'{k}.json', {})
            kfail = 0
        except Stop as e:
            kstop = e
            print(e)
            kc = load(OUT / '_kapt' / f'{k}.json', {})
        except Exception as e:
            # 공공데이터포털의 단지 목록 조회가 시간 초과되는 날이 잦다. 전에는 여기서 작업 전체가 멈춰 그날 건축물대장 몫까지 버렸다.
            # 그 지역만 건너뛰고(받아 둔 자료로 진행, 다음 날 다시 시도) 계속한다. 세 지역이 잇달아 막히면 오늘 K-apt 는 그만두고 건축물대장으로 넘어간다.
            kfail += 1
            print(f'  K-apt {k} 건너뜀: {e}')
            kc = load(OUT / '_kapt' / f'{k}.json', {})
            if kfail >= 3:
                kstop = e
                print('K-apt 가 잇달아 응답하지 않아 오늘은 K-apt 를 건너뛰고 건축물대장으로 넘어갑니다')
        hh, dongs[k] = kapt_match(reg, kc)
        for cid, v in hh.items():
            e = info[k]['c'].setdefault(cid, {})
            e['h'] = v['h']
            ki = {x: v[x] for x in ('u', 'hall', 'heat', 'tel', 'bc', 'pk') if v.get(x)}
            if ki:
                e.setdefault('i', {}).update(ki)
        save(OUT / f'{k}.json', info[k])
    DEADLINE[0] = hub_deadline
    nh = sum(1 for k in info for v in info[k]['c'].values() if v.get('h'))
    print(f'K-apt 세대수: {nh}곳 연결 (기본정보 호출 {ba.n}번)')
    # C: 거래 많은 단지부터
    jobs = []
    for k, reg in regs.items():
        for c in reg['c']:
            v = info[k]['c'].get(c['i'], {})
            if ('s' in v or v.get('x')) and v.get('rc') and v.get('fc'):
                continue
            jobs.append((sum(len(t) for t in c['t'].values()), k, c))
    jobs.sort(key=lambda x: -x[0])
    if a.probe:
        jobs = jobs[:3]
    done = 0
    lock = threading.Lock()

    def work(job):
        _, k, c = job
        bjd = dongs[k].get(c['u'].split(' ')[-1])
        v = info[k]['c'].get(c['i'], {})
        return k, c, hub_one(k, c, bjd, ha, not v.get('h'), a.probe, area=not ('s' in v or v.get('x')), title=not v.get('rc'), floors=not v.get('fc'))

    try:
        with cf.ThreadPoolExecutor(1 if a.probe else 4) as ex:
            futs = [ex.submit(work, j) for j in jobs]
            for i, f in enumerate(futs):
                try:
                    k, c, res = f.result()
                except Stop as e:
                    print(e)
                    for g in futs[i:]:
                        g.cancel()
                    break
                except Exception as e:
                    print(f'  건축물대장: {e}')
                    continue
                with lock:
                    info[k]['c'].setdefault(c['i'], {}).update(res)
                    done += 1
                if done % 100 == 0:
                    for k2 in info:
                        save(OUT / f'{k2}.json', info[k2])
    finally:
        for k in info:
            save(OUT / f'{k}.json', info[k])
    tot = sum(len(r['c']) for r in regs.values())
    ns = sum(1 for k in info for v in info[k]['c'].values() if v.get('s'))
    nh = sum(1 for k in info for v in info[k]['c'].values() if v.get('h'))
    nx = sum(1 for k in info for v in info[k]['c'].values() if v.get('x') and not v.get('s'))
    nf = sum(1 for k in info for v in info[k]['c'].values() if v.get('fl'))
    for api in (la, ba, ha):
        for e in api.empty:
            print(f'  [빈 응답] {api.name}: {e}')
    if a.probe:
        for k in regs:
            kc = load(OUT / '_kapt' / f'{k}.json', {})
            print('  [probe] K-apt 예시:', json.dumps([v for c, v in kc.items() if c != '_list'][:4], ensure_ascii=False))
    print(f'전체 {tot}곳 · 세대수 {nh}곳 · 공급면적 {ns}곳 · 층수 {nf}곳 · 대장에서 못 찾음 {nx}곳 · 남은 곳 {max(0, len(jobs) - done)}곳 (건축물대장 호출 {ha.n}번)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
