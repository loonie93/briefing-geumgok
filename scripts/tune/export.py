#!/usr/bin/env python3
"""적정 거래가 공식 점검용 자료 뽑기.
수도권 최근 3개월 실거래(직거래 제외)마다 '그 거래 하루 전 기준'의 현재 공식 값과, 그 시점까지의 이전 거래 목록(시점 환산가)을 뽑아 JSON으로 저장한다.
  python3 scripts/tune/export.py /tmp/ex.json     (1~2분, playwright 필요)
  python3 scripts/tune/research.py /tmp/ex.json   (층 계수·가중 방식 후보를 지역 절반으로 맞추고 나머지 절반으로 채점)
index.html 을 고치지 않고 임시 사본(_tune.html)에 내보내기 코드를 끼워 넣어 쓴다."""
import functools, http.server, json, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[2]
def main(out):
    s = (ROOT / 'index.html').read_text(encoding='utf-8')
    a = " const lo=base*(1-err),hi=base*(1+err);\n"
    assert s.count(a) == 1, 'engine 구조가 바뀌었어요: 끼워 넣을 자리를 다시 찾아야 합니다'
    s = s.replace(a, a + " engine.__pr=raw.filter(r=>!r.dr&&r.age<=730).slice(0,40).map(r=>[r.age,r.f,+(r.p*r.fx).toFixed(3),r.b,r.out?1:0]);engine.__g=X.g;\n")
    b = "window.__hitAll=async()=>{"
    assert s.count(b) == 1
    s = s.replace(b, """window.__rg=async()=>(await loadIdx()).regions.map(g=>g.k);
window.__ex=async gk=>{const out=[];let R=null;try{R=await loadRg(gk)}catch(e){return out}
  R.list.forEach(c=>{Object.keys(c.t).forEach(k=>{const e=E[c.id+'|'+k];if(!e)return;e.raw.forEach(r=>{if(r.dr||r.age>92)return;let x=null;try{x=engine(c,k,r.t-DAY)}catch(_){}if(!x)return;out.push([r.p,r.f,r.b,gk,+x.base.toFixed(3),c.id+'|'+k,r.age,+engine.__g.toFixed(4),engine.__pr])})})});
 return out};
""" + b)
    tmp = ROOT / '_tune.html'; tmp.write_text(s, encoding='utf-8')
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(H, directory=str(ROOT))); threading.Thread(target=srv.serve_forever, daemon=True).start()
    D = []
    try:
        with sync_playwright() as p:
            br = p.chromium.launch(); pg = br.new_page(); pg.set_default_timeout(300000)
            pg.route('**/rest/v1/**', lambda r: r.fulfill(status=200, content_type='application/json', body='[]'))
            pg.route('**/version.txt*', lambda r: r.abort())
            pg.goto(f'http://127.0.0.1:{srv.server_address[1]}/_tune.html', wait_until='domcontentloaded')
            pg.wait_for_function('typeof window.__ex==="function"'); pg.wait_for_timeout(1500)
            for k in pg.evaluate('window.__rg()'): D += pg.evaluate('k=>window.__ex(k)', k)
            br.close()
    finally:
        srv.shutdown(); tmp.unlink(missing_ok=True)
    Path(out).write_text(json.dumps(D), encoding='utf-8')
    cur = [abs((r[0] / r[4]) - 1) for r in D]   # 층 환산 전 단순 비교(참고)
    print(f'{len(D)}건 저장 → {out}')
if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '/tmp/ex.json')
