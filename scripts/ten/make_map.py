#!/usr/bin/env python3
"""수집 범위를 넓힐 지역의 단지·평형 표를 앱에서 읽어 map.json 으로 저장한다.

앱(index.html)이 지역 실거래 파일로 만든 단지 번호·평형 키를 그대로 써야 관리 화면과 맞는다.
그래서 build_seo.py 와 같은 방법(헤드리스 브라우저)으로 window.__seoRg(지역코드) 를 읽는다.
사용: python3 scripts/ten/make_map.py <출력 파일> [지역코드 ...]   (지역코드를 안 주면 STAGE)
"""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from build_seo import app_page  # noqa: E402

STAGE = ['41135', '41463', '41465',  # 1단계(2026-12-28): 성남 분당구, 용인 기흥구·수지구
         '41131', '41133', '41461']  # 2단계(2027-01-04 수집부터): 성남 수정구·중원구, 용인 처인구


def main():
    out = sys.argv[1]; regs = sys.argv[2:] or STAGE; M = []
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
