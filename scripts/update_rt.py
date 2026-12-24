#!/usr/bin/env python3
"""국토교통부 아파트 매매 실거래가 API → 실거래 데이터 갱신.

1) 서울·경기 시군구별 실거래 파일  data/rt/<지역코드>.json  (+ 목록 data/rt/index.json)
   - 파일이 없는 지역은 최근 36개월을 통째로 받고, 있는 지역은 최근 N개월만 다시 받아 그 기간을 교체합니다.
2) index.html 의 추천 단지 실거래 데이터(D)  (분당·수지·기흥, data/rt_map.json 으로 단지 연결)

환경변수 MOLIT_KEY : 공공데이터포털 '국토교통부_아파트 매매 실거래가 상세 자료' 인증키
         KAKAO_REST_KEY : (선택) 카카오 REST API 키. 있으면 단지 주소를 좌표로 바꿔 지도에 쓸 수 있게 저장합니다.
           좌표는 data/rt/geo/<지역코드>.json 에 모아 두고, 새로 생긴 단지만 추가로 조회합니다.
사용법  python3 scripts/update_rt.py [개월수=3] [--rebuild]
        --rebuild       지역 파일을 무시하고 36개월을 전부 다시 받음
        --fixture dir   테스트: dir/<LAWD>_<YYYYMM>.xml 사용 (없는 파일은 거래 0건으로 봄)
"""
import os, re, sys, json, time, zlib, datetime, threading, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(ROOT, 'index.html')
MAP = os.path.join(ROOT, 'data', 'rt_map.json')
RT = os.path.join(ROOT, 'data', 'rt')
LAWD = ['41135', '41465', '41463']          # 추천 단지: 성남 분당구, 용인 수지구, 용인 기흥구
HIST = 60                                   # 지역 파일에 담는 기간(개월)
WORKERS = 4
URL = 'https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev'
KST = datetime.timezone(datetime.timedelta(hours=9))
ALT = {'aptNm': '아파트', 'umdNm': '법정동', 'excluUseAr': '전용면적', 'dealYear': '년', 'dealMonth': '월',
       'dealDay': '일', 'dealAmount': '거래금액', 'floor': '층', 'cdealType': '해제여부', 'aptSeq': '일련번호',
       'jibun': '지번', 'roadNm': '도로명', 'roadNmBonbun': '도로명건물본번호코드',
       'roadNmBubun': '도로명건물부번호코드', 'buildYear': '건축년도'}

# (지역코드, 시도, 이름, 조회할 법정동 앞 5자리 목록)
# 구가 새로 생기거나 없어진 시는 옛 코드와 새 코드를 함께 조회해 한 지역으로 묶습니다.
_SEOUL = [('11110', '종로구'), ('11140', '중구'), ('11170', '용산구'), ('11200', '성동구'), ('11215', '광진구'),
          ('11230', '동대문구'), ('11260', '중랑구'), ('11290', '성북구'), ('11305', '강북구'), ('11320', '도봉구'),
          ('11350', '노원구'), ('11380', '은평구'), ('11410', '서대문구'), ('11440', '마포구'), ('11470', '양천구'),
          ('11500', '강서구'), ('11530', '구로구'), ('11545', '금천구'), ('11560', '영등포구'), ('11590', '동작구'),
          ('11620', '관악구'), ('11650', '서초구'), ('11680', '강남구'), ('11710', '송파구'), ('11740', '강동구')]
_GG = [('41111', '수원시 장안구'), ('41113', '수원시 권선구'), ('41115', '수원시 팔달구'), ('41117', '수원시 영통구'),
       ('41131', '성남시 수정구'), ('41133', '성남시 중원구'), ('41135', '성남시 분당구'), ('41150', '의정부시'),
       ('41171', '안양시 만안구'), ('41173', '안양시 동안구'),
       ('41190', '부천시', ['41190', '41192', '41194', '41196']),
       ('41210', '광명시'), ('41220', '평택시'), ('41250', '동두천시'), ('41271', '안산시 상록구'),
       ('41273', '안산시 단원구'), ('41281', '고양시 덕양구'), ('41285', '고양시 일산동구'),
       ('41287', '고양시 일산서구'), ('41290', '과천시'), ('41310', '구리시'), ('41360', '남양주시'),
       ('41370', '오산시'), ('41390', '시흥시'), ('41410', '군포시'), ('41430', '의왕시'), ('41450', '하남시'),
       ('41461', '용인시 처인구'), ('41463', '용인시 기흥구'), ('41465', '용인시 수지구'), ('41480', '파주시'),
       ('41500', '이천시'), ('41550', '안성시'), ('41570', '김포시'),
       ('41590', '화성시', ['41590', '41591', '41593', '41595', '41597']),   # 2026년 4개 구 신설
       ('41610', '광주시'), ('41630', '양주시'), ('41650', '포천시'), ('41670', '여주시'), ('41800', '연천군'),
       ('41820', '가평군'), ('41830', '양평군')]
# 인천: 2026-07-01 개편 뒤 코드 (중구·동구 → 제물포구·영종구, 서구 → 서해구·검단구). 국토부는 과거 거래도 새 코드로 준다.
_IC = [('28125', '제물포구'), ('28155', '영종구'), ('28177', '미추홀구'), ('28185', '연수구'), ('28200', '남동구'),
       ('28237', '부평구'), ('28245', '계양구'), ('28275', '서해구'), ('28290', '검단구'), ('28710', '강화군'),
       ('28720', '옹진군')]
REGIONS = [(r[0], '서울', r[1], [r[0]]) for r in _SEOUL] + \
          [(r[0], '경기', r[1], r[2] if len(r) > 2 else [r[0]]) for r in _GG] + \
          [(r[0], '인천', r[1], [r[0]]) for r in _IC]


GEO = os.path.join(RT, 'geo')
GEO_URL = 'https://dapi.kakao.com/v2/local/search/address.json?analyze_type=similar&size=1&query='


def geo_key(c):
    return f"{c['u']} {c['j']}".strip()


def geocode(q, key):
    """주소 → [위도, 경도]. 못 찾으면 0, 일시 오류면 None(다음에 다시 시도)."""
    req = urllib.request.Request(GEO_URL + urllib.parse.quote(q), headers={'Authorization': 'KakaoAK ' + key})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read().decode('utf-8')).get('documents') or []
            return [round(float(d[0]['y']), 5), round(float(d[0]['x']), 5)] if d else 0
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise Quota(f'카카오 좌표 조회 거부 (HTTP {e.code}): 키 또는 카카오맵 사용 설정을 확인하세요')
            if e.code == 429:
                raise Quota('카카오 좌표 조회 한도 초과')
            time.sleep(2 * (attempt + 1))
        except Exception:
            time.sleep(2 * (attempt + 1))
    return None


def update_geo(kakao):
    """지역 파일의 단지마다 좌표(g)를 붙입니다. 좌표 캐시에 없는 단지만 카카오에 물어봅니다."""
    os.makedirs(GEO, exist_ok=True)
    asked = found = 0
    halt = threading.Event()
    for rk, sido, name, codes in REGIONS:
        path = os.path.join(RT, rk + '.json')
        if not os.path.exists(path):
            continue
        j = json.load(open(path, encoding='utf-8'))
        gp = os.path.join(GEO, rk + '.json')
        cache = json.load(open(gp, encoding='utf-8')) if os.path.exists(gp) else {}
        need = sorted({geo_key(c) for c in j['c'] if c['j'] and geo_key(c) not in cache})
        if need and kakao and not halt.is_set():
            def work(q):
                if halt.is_set():
                    return q, None
                try:
                    return q, geocode(f'{sido} {name} {q}', kakao)
                except Quota as e:
                    if not halt.is_set():
                        print(f'::warning::{e}')
                    halt.set()
                    return q, None
            with ThreadPoolExecutor(6) as ex:
                for q, g in ex.map(work, need):
                    if g is not None:
                        cache[q] = g
                        asked += 1
                        found += bool(g)
            json.dump(cache, open(gp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'), sort_keys=True)
        ch = False
        for c in j['c']:
            g = cache.get(geo_key(c)) or None
            if c.get('g') != g:
                ch = True
                if g:
                    c['g'] = g
                else:
                    c.pop('g', None)
        if ch:
            json.dump(j, open(path, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    if kakao:
        print(f'좌표: 새로 조회 {asked}건 중 {found}건 찾음' + (' (중간에 중단됨, 다음 실행에서 이어서)' if halt.is_set() else ''))
    else:
        print('좌표: KAKAO_REST_KEY 가 없어 새 단지 좌표 조회는 건너뜀')


class Quota(Exception):
    """하루 호출 한도 초과 등, 더 불러도 소용없는 오류."""


STOP = threading.Event()
FAILS = [0]   # 연속 실패 횟수(스레드 사이 대략값이면 충분)
FATAL = ('20', '21', '22', '30', '31', '32', '33')   # 접근 거부, 키 정지, 한도 초과, 미등록 키, 기한 만료, 미등록 IP, 서명 없음


def fetch(lawd, ym, key, fixture=None):
    """한 시군구·한 달의 응답 XML 목록(페이지별)."""
    if fixture:
        p = os.path.join(fixture, f'{lawd}_{ym}.xml')
        return [open(p, encoding='utf-8').read()] if os.path.exists(p) else []
    k = key if '%' in key else urllib.parse.quote(key, safe='')
    out, page = [], 1
    while True:
        if STOP.is_set():
            raise Quota('중단됨')
        u = f'{URL}?serviceKey={k}&LAWD_CD={lawd}&DEAL_YMD={ym}&pageNo={page}&numOfRows=1000'
        for attempt in range(6):
            try:
                with urllib.request.urlopen(u, timeout=40) as r:
                    txt = r.read().decode('utf-8')
                check(txt)
                FAILS[0] = 0
                break
            except Quota:
                raise
            except Exception as e:
                # 하루 호출 한도를 넘기면 오류 XML 대신 HTTP 429 같은 응답이 오기도 한다. 그때 계속 다시 시도하면
                # 몇 시간을 허비하고 받은 것도 저장하지 못하므로, 바로 멈추고 받은 데까지만 반영한다.
                if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 429):
                    raise Quota(f'HTTP {e.code} (호출 한도 초과 또는 접근 거부)')
                FAILS[0] += 1
                if FAILS[0] >= 40:
                    raise Quota(f'연속 {FAILS[0]}번 실패: {type(e).__name__} (호출 한도 초과로 보임)')
                if attempt == 5:
                    raise
                time.sleep(4 * (attempt + 1))
        out.append(txt)
        m = re.search(r'<totalCount>(\d+)</totalCount>', txt)
        if not m or page * 1000 >= int(m.group(1)):
            return out
        page += 1


def check(txt):
    """오류 응답이면 예외. 공공데이터포털 공통 오류(한도 초과·미등록 키)는 Quota 로 올립니다."""
    m = re.search(r'<returnReasonCode>(\d+)</returnReasonCode>', txt)
    msg = re.search(r'<returnAuthMsg>([^<]*)</returnAuthMsg>', txt)
    if not m:
        m = re.search(r'<resultCode>([^<]*)</resultCode>', txt)
        msg = re.search(r'<resultMsg>([^<]*)</resultMsg>', txt)
    code = m.group(1).strip() if m else '00'
    if code in ('00', '000', '03', '003'):     # 03 = 자료 없음
        return
    err = f"API 오류 {code}: {msg.group(1) if msg else ''}"
    if code in FATAL:
        raise Quota(err)
    raise RuntimeError(err)


def parse_full(txt):
    """거래 한 건 = dict(u 법정동, n 단지명, a 전용면적, d 계약일, f 층, p 억, s 단지 일련번호, j 지번, r 도로명주소, y 준공연도)"""
    check(txt)
    root = ET.fromstring(txt)
    rows = []
    for it in root.iter('item'):
        g = lambda t: (it.findtext(t) or it.findtext(ALT[t]) or '').strip()
        if g('cdealType'):                    # 해제된 거래 제외
            continue
        try:
            d = f"{int(g('dealYear')):04d}-{int(g('dealMonth')):02d}-{int(g('dealDay')):02d}"
            row = {'u': g('umdNm'), 'n': g('aptNm'), 'a': float(g('excluUseAr')), 'd': d, 'f': int(g('floor')),
                   'p': round(int(g('dealAmount').replace(',', '')) / 1e4, 4)}
        except ValueError:
            continue
        if not row['u'] or not row['n'] or row['a'] <= 0 or row['p'] <= 0:
            continue
        row['s'] = g('aptSeq')
        row['j'] = g('jibun')
        # 동: 소유권 이전등기가 끝난 거래만 공개된다. '101동' → '101'
        row['b'] = re.sub(r'\s*동$', '', (it.findtext('aptDong') or '').strip())[:8]
        # 거래 유형: 중개사 없이 당사자끼리 한 '직거래'만 표시해 둔다
        row['x'] = 1 if '직' in (it.findtext('dealingGbn') or '') else 0
        rn = g('roadNm')
        try:
            b1, b2 = int(g('roadNmBonbun') or 0), int(g('roadNmBubun') or 0)
        except ValueError:
            b1 = b2 = 0
        row['r'] = (rn + (f' {b1}' + (f'-{b2}' if b2 else '') if b1 else '')).strip()
        try:
            row['y'] = int(g('buildYear'))
        except ValueError:
            row['y'] = None
        rows.append(row)
    return rows


def months(n, today):
    y, m, out = today.year, today.month, []
    for _ in range(n):
        out.append(f'{y}{m:02d}')
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


def akey(a):
    """전용면적 → 파일에 쓰는 글자. 소수 넷째 자리까지 그대로 남긴다.
    예전에는 format(a, 'g')(유효숫자 6자리)로 써서 134.5325 가 '134.532' 로 줄었고, 다음 갱신 때 새로 받은 134.5325 와
    같은 글자가 되어 예전 거래를 덮어썼다(100㎡ 이상·소수 넷째 자리 평형의 지난 거래가 사라지던 원인)."""
    return ('%.4f' % a).rstrip('0').rstrip('.')


def tkey(r):
    return (r['u'], r['j'], r['n'], r['a'], r['d'], r['f'], r['p'])


def load_region(path):
    """저장된 지역 파일 → 거래 dict 목록."""
    j = json.load(open(path, encoding='utf-8'))
    rows = []
    for c in j['c']:
        for a, ts in c['t'].items():
            for tt in ts:
                d, f, p = tt[:3]
                rows.append({'u': c['u'], 'n': c['n'], 'a': float(a), 'f': f, 'p': p, 'b': tt[3] if len(tt) > 3 else '', 'x': tt[4] if len(tt) > 4 else 0, 's': c.get('s', ''),
                             'j': c.get('j', ''), 'r': c.get('r', ''), 'y': c.get('y'),
                             'd': f'20{d // 10000:02d}-{d // 100 % 100:02d}-{d % 100:02d}'})
    return rows


def build_region(rows):
    """거래 목록 → 단지 목록. 단지 일련번호가 같거나 (법정동, 지번, 단지명)이 같으면 한 단지로 묶습니다."""
    par = {}

    def find(x):
        while par.setdefault(x, x) != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for r in rows:
        a = ('j', r['u'], r['j'], r['n'])
        if r['s']:
            par[find(('s', r['s']))] = find(a)
    grp = {}
    for r in rows:
        grp.setdefault(find(('j', r['u'], r['j'], r['n'])), []).append(r)
    out, used = [], set()
    for rs in grp.values():
        last = max(rs, key=lambda r: (r['d'], r['s']))
        seq = last['s'] or max((r['s'] for r in rs), default='')
        cid = re.sub(r'[^0-9a-z]', 'n', seq.lower()) if seq else \
            'h' + format(zlib.crc32('|'.join((last['u'], last['j'], last['n'])).encode()), 'x')
        while cid in used:
            cid += 'b'
        used.add(cid)
        t = {}
        for r in rs:
            t.setdefault(r['a'], []).append((r['d'], r['f'], r['p'], r.get('b') or '', 1 if r.get('x') else 0))
        c = {'i': cid, 's': seq, 'n': last['n'], 'u': last['u'], 'j': last['j'],
             'r': next((r['r'] for r in sorted(rs, key=lambda r: r['d'], reverse=True) if r['r']), ''),
             'y': next((r['y'] for r in sorted(rs, key=lambda r: r['d'], reverse=True) if r['y']), None),
             't': {akey(a): [[int(d[2:4] + d[5:7] + d[8:10]), f, p] + ([b, 1] if x else [b] if b else [])
                                    for d, f, p, b, x in sorted(ts, reverse=True)] for a, ts in sorted(t.items())}}
        out.append(c)
    out.sort(key=lambda c: (c['u'], c['n'], c['i']))
    return out


def write_names():
    """검색용 단지 이름 목록 data/rt/names.json (지역을 열지 않아도 검색되도록)."""
    out = []
    for rk, sido, name, codes in REGIONS:
        path = os.path.join(RT, rk + '.json')
        if os.path.exists(path):
            j = json.load(open(path, encoding='utf-8'))
            out.append({'k': rk, 's': sido, 'm': name, 'c': [[c['i'], c['n'], c['u'].split(' ')[0], sum(len(v) for v in c['t'].values())] for c in j['c']]})  # 넷째 값: 실거래 건수(검색 결과 순서에 쓴다)
    json.dump({'r': out}, open(os.path.join(RT, 'names.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    return sum(len(g['c']) for g in out)


def update_regions(key, n, today, fixture, rebuild, cache, only=None):
    """지역 파일 갱신. cache[(코드, 년월)] 에 받은 거래를 남겨 추천 단지 갱신에서 다시 씁니다."""
    os.makedirs(RT, exist_ok=True)
    cut_ym = months(HIST, today)[-1]
    cut = f'{cut_ym[:4]}-{cut_ym[4:]}-01'
    regs = [r for r in REGIONS if not only or r[0] in only]   # --only 로 일부 지역만 다시 받을 수 있다
    jobs, plan = [], {}
    for rk, sido, name, codes in regs:
        path = os.path.join(RT, rk + '.json')
        full = rebuild or not os.path.exists(path)
        yms = months(HIST if full else n, today)
        plan[rk] = (path, full, yms)
        jobs += [(rk, c, ym) for c in codes for ym in yms]
    print(f'지역 {len(regs)}곳, 호출 {len(jobs)}건 이상 예정')

    got, bad, skipped, per = {}, {}, {}, Counter()
    holes = set()
    codes_of = {r[0]: r[3] for r in REGIONS}

    def work(job):
        rk, code, ym = job
        if STOP.is_set():
            return job, None, 'stop'
        try:
            rows = [r for txt in fetch(code, ym, key, fixture) for r in parse_full(txt)]
            return job, rows, None
        except Quota as e:
            STOP.set()
            return job, None, str(e)
        except Exception as e:
            if len(codes_of[rk]) > 1:          # 여러 코드를 묶은 지역: 없는 코드는 빈 결과로 봄
                skipped[code] = f'{type(e).__name__}: {e}'
                holes.add((rk, ym))
                return job, [], None
            return job, None, f'{type(e).__name__}: {e}'

    with ThreadPoolExecutor(WORKERS) as ex:
        for (rk, code, ym), rows, err in ex.map(work, jobs):
            if err:
                bad.setdefault(rk, err)
            else:
                got.setdefault(rk, {}).setdefault(ym, []).append(rows)
                cache[(code, ym)] = rows
                if len(codes_of[rk]) > 1:
                    per[code] += len(rows)

    for rk, ym in holes:                       # 오류가 난 달에 다른 코드로도 받은 게 없으면 그 지역은 이번에 건드리지 않음
        if not any(got.get(rk, {}).get(ym, [])):
            bad.setdefault(rk, f'{ym} 조회 오류')
    done, total = [], 0
    for rk, sido, name, codes in regs:
        path, full, yms = plan[rk]
        if rk in bad:
            continue
        new = []
        for ym in yms:                         # 코드가 여럿인 지역은 같은 거래가 겹칠 수 있어 최대 건수로 합침
            cnt, rep = Counter(), {}
            for rows in got.get(rk, {}).get(ym, []):
                c2 = Counter()
                for r in rows:
                    c2[tkey(r)] += 1
                    rep[tkey(r)] = r
                cnt |= c2
            for k2, v in cnt.items():
                new += [rep[k2]] * v
        lo = f'{yms[-1][:4]}-{yms[-1][4:]}-01'
        old = [] if full else [r for r in load_region(path) if r['d'] < lo]
        rows = [r for r in old + new if r['d'] >= cut]
        if not new and full:
            print(f'  {sido} {name}({rk}): 받은 거래가 없어 건너뜀')
            continue
        cs = build_region(rows)
        json.dump({'k': rk, 'sido': sido, 'name': name, 'asof': str(today), 'from': cut, 'c': cs},
                  open(path, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        done.append(rk)
        total += len(new)
        print(f'  {sido} {name}({rk}): {"전체 " + str(len(yms)) + "개월" if full else "최근 " + str(len(yms)) + "개월"} '
              f'{len(new)}건 받음 → 단지 {len(cs)}개, 거래 {len(rows)}건')
    for rk, sido, name, codes in regs:
        if len(codes) > 1 and rk not in bad:
            print(f'  {name} 코드별 받은 건수: ' + ', '.join(f'{c}={per[c]}' for c in codes if per[c]) +
                  (f' / 오류로 건너뛴 코드 {len([c for c in codes if c in skipped])}개' if any(c in skipped for c in codes) else ''))
    for c, e in skipped.items():
        print(f'  (코드 {c} 건너뜀: {e})')
    for rk, err in bad.items():
        print(f'::warning::지역 {rk} 갱신 실패 (기존 파일 유지): {err}')

    idx = []
    for rk, sido, name, codes in REGIONS:
        path = os.path.join(RT, rk + '.json')
        if os.path.exists(path):
            j = json.load(open(path, encoding='utf-8'))
            ent = {'k': rk, 'sido': sido, 'name': name, 'n': len(j['c']),
                   'nt': sum(len(ts) for c in j['c'] for ts in c['t'].values()), 'asof': j['asof']}
            gs = [c['g'] for c in j['c'] if c.get('g')]
            if gs:   # 지도에서 화면에 들어온 지역을 찾는 데 쓰는 좌표 범위
                ent['bb'] = [round(min(x[0] for x in gs), 4), round(min(x[1] for x in gs), 4),
                             round(max(x[0] for x in gs), 4), round(max(x[1] for x in gs), 4)]
            idx.append(ent)
    json.dump({'asof': str(today), 'hist': min_hist(idx, today), 'regions': idx}, open(os.path.join(RT, 'index.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))
    write_names()
    print(f'지역 파일 {len(done)}곳 갱신 (받은 거래 {total}건), 실패 {len(bad)}곳, 목록 {len(idx)}곳')
    return len(done), len(bad)


def min_hist(idx, today):
    """모든 지역 파일이 실제로 담고 있는 기간(개월) 중 가장 짧은 값. 화면의 '5년' 단추는 이 값이 60일 때만 나온다."""
    out = HIST
    for ent in idx:
        j = json.load(open(os.path.join(RT, ent['k'] + '.json'), encoding='utf-8'))
        try:
            y, m = int(j['from'][:4]), int(j['from'][5:7])
            out = min(out, (today.year - y) * 12 + today.month - m + 1)
        except (KeyError, ValueError):
            out = min(out, 36)
    return out


def update_curated(key, n, today, fixture, cache):
    """index.html 의 추천 단지 실거래(D) 갱신."""
    yms = months(n, today)
    s = open(HTML, encoding='utf-8').read()
    if 'const D=[{' not in s:
        # 처음 넣은 100곳의 거래 내역은 이제 지역 파일에서 읽는다(index.html 에는 번호·이름 대응만 남음). 기준일과 판 번호만 올린다.
        s, n1 = re.subn(r'const TODAY=new Date\(\d+,\d+,\d+\);', f'const TODAY=new Date({today.year},{today.month - 1},{today.day});', s, count=1)
        v = str(int(time.time()))
        s, n2 = re.subn(r"const VER='\d+';", f"const VER='{v}';", s, count=1)
        assert n1 == 1 and n2 == 1
        open(HTML, 'w', encoding='utf-8').write(s)
        open(os.path.join(ROOT, 'version.txt'), 'w').write(v)
        print('index.html 기준일 갱신', today)
        return
    a = s.index('const D=[') + 8; b = s.index('\n', a)
    D = json.loads(s[a:b].rstrip().rstrip(';'))
    a2 = s.index('const AR={') + 9; b2 = s.index('\n', a2)
    AR = dict(re.findall(r"'([^']+)':'([^']*)'", s[a2:b2]))
    grp = json.load(open(MAP, encoding='utf-8'))

    by = {}
    total = 0
    for lawd in LAWD:
        for ym in yms:
            rows = cache.get((lawd, ym))
            if rows is None:
                rows = [r for txt in fetch(lawd, ym, key, fixture) for r in parse_full(txt)]
            for r in rows:
                t = (r['u'].split()[-1], r['n'], r['a'], r['d'], r['f'], round(r['p'], 3), r.get('b') or '', 1 if r.get('x') else 0)
                by.setdefault(t[0] + '|' + t[1], []).append(t); total += 1
    print(f'추천 단지: 받은 거래 {total}건 ({", ".join(yms)})')
    if not total:
        sys.exit('받은 거래가 없어 중단합니다.')

    lo_d = f'{yms[-1][:4]}-{yms[-1][4:]}-01'
    hit = changed = 0
    for c in D:
        gs = grp.get(c['id'])
        if not gs:
            continue
        ks = []
        for k in c['t']:
            nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', AR.get(c['id'] + '|' + k, k))] or [float(k)]
            ks.append((k, min(nums), max(nums)))
        new = {k: [] for k in c['t']}
        got = False
        for g in gs:
            for r in by.get(g, []):
                got = True
                best = min(ks, key=lambda x: (x[1] - r[2]) if r[2] < x[1] else (r[2] - x[2]) if r[2] > x[2] else 0)
                dist = (best[1] - r[2]) if r[2] < best[1] else (r[2] - best[2]) if r[2] > best[2] else 0
                if dist <= 2.0:
                    new[best[0]].append([r[3], r[4], r[5]] + ([r[6], 1] if r[7] else [r[6]] if r[6] else []))
        if not got:
            continue                           # 이 단지는 이번에 받은 거래가 없음 → 기존 그대로
        hit += 1
        for k in c['t']:
            keep = [t for t in c['t'][k] if t[0] < lo_d]
            merged = sorted(new[k] + keep, key=lambda t: (t[0], t[1], t[2]), reverse=True)
            if merged != c['t'][k]:
                changed += 1
            c['t'][k] = merged
    print(f'거래가 잡힌 단지 {hit}/{len(grp)}개, 바뀐 평형 {changed}개')
    if hit < len(grp) * 0.5:
        sys.exit('매칭된 단지가 절반 미만입니다. 단지명 형식이 바뀌었을 수 있어 저장하지 않고 중단합니다.')

    s = s[:a] + json.dumps(D, ensure_ascii=False, separators=(',', ':')) + ';' + s[b:]
    s, n1 = re.subn(r'const TODAY=new Date\(\d+,\d+,\d+\);', f'const TODAY=new Date({today.year},{today.month - 1},{today.day});', s, count=1)
    v = str(int(time.time()))
    s, n2 = re.subn(r"const VER='\d+';", f"const VER='{v}';", s, count=1)
    assert n1 == 1 and n2 == 1
    open(HTML, 'w', encoding='utf-8').write(s)
    open(os.path.join(ROOT, 'version.txt'), 'w').write(v)
    print('index.html 갱신 완료, 기준일', today)


def index_bb():
    """좌표를 붙인 뒤 목록(index.json)에 지역별 좌표 범위를 다시 적는다. (목록은 좌표를 붙이기 전에 쓰이므로)"""
    p = os.path.join(RT, 'index.json')
    if not os.path.exists(p):
        return
    d = json.load(open(p, encoding='utf-8'))
    for ent in d['regions']:
        path = os.path.join(RT, ent['k'] + '.json')
        if not os.path.exists(path):
            continue
        gs = [c['g'] for c in json.load(open(path, encoding='utf-8'))['c'] if c.get('g')]
        if gs:
            ent['bb'] = [round(min(x[0] for x in gs), 4), round(min(x[1] for x in gs), 4),
                         round(max(x[0] for x in gs), 4), round(max(x[1] for x in gs), 4)]
    json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))


def main():
    args = sys.argv[1:]
    fixture = None
    if '--fixture' in args:
        i = args.index('--fixture'); fixture = args[i + 1]; del args[i:i + 2]
    rebuild = '--rebuild' in args
    only = None
    if '--only' in args:
        i = args.index('--only'); only = {x.strip() for x in args[i + 1].split(',') if x.strip()}; del args[i:i + 2]
    args = [x for x in args if x != '--rebuild']
    n = int(args[0]) if args else 3
    key = os.environ.get('MOLIT_KEY', '').strip()
    if not key and not fixture:
        sys.exit('MOLIT_KEY 가 없습니다. 저장소 Settings → Secrets → Actions 에 MOLIT_KEY 를 등록하세요.')
    today = datetime.datetime.now(KST).date()
    if os.environ.get('RT_TODAY'):
        today = datetime.date.fromisoformat(os.environ['RT_TODAY'])

    cache = {}
    done, bad = update_regions(key, n, today, fixture, rebuild, cache, only)
    update_geo('' if fixture else os.environ.get('KAKAO_REST_KEY', '').strip())
    index_bb()
    if STOP.is_set():
        print('::warning::API 호출이 중단되어(한도 초과 등) 일부 지역만 갱신했습니다. 다음 실행에서 이어서 받습니다.')
        STOP.clear()
    if only:
        print('일부 지역만 다시 받았으므로 추천 단지 갱신은 건너뜁니다.')
        return
    try:
        update_curated(key, n, today, fixture, cache)
    except Quota as e:
        sys.exit(f'추천 단지 갱신 실패: {e}')
    if bad > len(REGIONS) * 0.25:
        sys.exit(f'지역 {bad}곳이 실패했습니다. 로그의 경고를 확인하세요.')


if __name__ == '__main__':
    main()
