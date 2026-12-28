#!/usr/bin/env python3
"""수집 범위를 넓힐 지역의 단지·평형 표를 앱에서 읽어 map.json 으로 저장한다.

앱(index.html)이 지역 실거래 파일로 만든 단지 번호·평형 키를 그대로 써야 관리 화면과 맞는다.
그래서 build_seo.py 와 같은 방법(헤드리스 브라우저)으로 window.__seoRg(지역코드) 를 읽는다.
사용: python3 scripts/ten/make_map.py <출력 파일> [지역코드 ...]   (지역코드를 안 주면 STAGE)
"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from build_seo import app_page  # noqa: E402

STAGE = ['41135', '41463', '41465',  # 1단계(2026-12-28): 성남 분당구, 용인 기흥구·수지구
         '41131', '41133', '41461']  # 2단계(2027-01-04 수집부터): 성남 수정구·중원구, 용인 처인구


def resolve(words):
    """지역 코드(5자리)나 이름('송파구', '서울 송파구', '수원시 영통구')을 지역 코드로 바꾼다. 여러 곳은 쉼표로 나눈다."""
    R = json.load(open(os.path.join(ROOT, 'data', 'rt', 'index.json'), encoding='utf-8'))['regions']; out = []
    for w in [x.strip() for x in ' '.join(words).split(',') if x.strip()]:
        z = w.replace(' ', '')
        hit = [g for g in R if g['k'] == z] or [g for g in R if g['name'].replace(' ', '') == z or (g['sido'] + g['name']).replace(' ', '') == z]
        hit = hit or [g for g in R if z in (g['sido'] + g['name']).replace(' ', '')]
        if len(hit) != 1:
            sys.exit("'%s' 지역을 하나로 정하지 못했어요. 후보: %s" % (w, ', '.join(g['sido'] + ' ' + g['name'] for g in hit) or '없음 (수도권 시·구 이름으로 적어 주세요)'))
        print('지역:', hit[0]['sido'], hit[0]['name'], hit[0]['k']); out.append(hit[0]['k'])
    return out


def main():
    out = sys.argv[1]; regs = resolve(sys.argv[2:]) if sys.argv[2:] else STAGE; M = []
    with app_page() as pg:
        for k in regs:
            rows = pg.evaluate('k=>window.__seoRg(k)', k)
            for c in rows:
                if c.get('cur'): continue  # 처음 넣은 100곳은 spec.tsv 로 맞춘다
                keys = []
                for z in c['sizes']:
                    a = [float(x) for x in str(z['ar']).split('~')]
                    keys.append([z['k'], min(a), max(a)])
                M.append({'id': c['id'], 'rk': k, 'dong': c['dg'], 'name': c['name'], 'keys': keys})
            print(k, '단지', sum(1 for m in M if m['rk'] == k))
    json.dump(M, open(out, 'w', encoding='utf-8'), ensure_ascii=False)
    print('단지·평형 표', len(M), '단지')


if __name__ == '__main__':
    main()
