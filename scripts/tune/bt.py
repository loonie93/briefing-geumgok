"""사이트 계산 그대로(index.html 의 engine)로 과거 자료 시험을 돌린다. 설정마다 수도권 최근 1년 실거래를
그 거래 하루 전까지의 자료로 다시 계산해 ±5% 적중을 센다(1년·3개월·반기별·지역별·평균 오차·15% 넘는 오차)와
지금 보이는 평형별 적정 거래가(rows)를 /tmp/bt_<이름>.json 에 쓴다. 설정 하나에 4분쯤. 분석: bta.py
필요: pip install playwright && playwright install chromium"""
import functools, http.server, json, threading, time, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[2]
s=(ROOT/'index.html').read_text(encoding='utf-8')
def rep(a,b,n=1):
    global s
    assert s.count(a)==n,(a[:50],s.count(a));s=s.replace(a,b)
# ↓ 시험할 변경은 여기서 rep("원래 코드","window.__X 로 켜고 끄는 코드") 로 끼워 넣는다. 사이트 파일은 건드리지 않는다(임시 사본 _tune_bt.html 에만 적용).
rep("window.__hitAll=async()=>{","""window.__qw=async()=>{const j=await loadIdx(),RG={},rows=[];
 for(const g of j.regions){let R=null;try{R=await loadRg(g.k)}catch(e){continue}const q=RG[g.k]={nm:g.sido+' '+g.name,n3:0,k3:0,n:0,k:0,ab:0,h:[0,0,0,0],b15:0,nod:0};
  R.list.forEach(c=>{if(!c.dg)q.nod++;Object.keys(c.t).forEach(k=>{const e=engine(c,k);if(!e)return;rows.push([c.id+'|'+k,+e.base.toFixed(3)]);
    e.raw.forEach(r=>{if(r.dr||r.age>365)return;let x=null;try{x=engine(c,k,r.t-DAY)}catch(_){}if(!x)return;const d=Math.abs(r.adj/x.base-1),in5=d<=x.err;q.n++;q.ab+=d;if(in5)q.k++;if(d>.15)q.b15++;const hf=r.age<=182?0:2;q.h[hf]++;if(in5)q.h[hf+1]++;if(r.age<=92){q.n3++;if(in5)q.k3++}})})})}
 return {RG,rows}};
window.__hitAll=async()=>{""")
(ROOT/'_tune_bt.html').write_text(s,encoding='utf-8')
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*a): pass
srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(H,directory=str(ROOT)));threading.Thread(target=srv.serve_forever,daemon=True).start()
CF={'base':{}}  # 이름: {window 변수: 값}. 예) 'x1':{'__X':1}
try:
    with sync_playwright() as p:
        br=p.chromium.launch()
        for nm,cf in CF.items():
            t=time.time();pg=br.new_page();pg.set_default_timeout(3000000);errs=[];pg.on('pageerror',lambda e:errs.append(str(e)))
            pg.add_init_script('Object.assign(window,'+json.dumps(cf)+')')
            pg.route('**/rest/v1/**',lambda r:r.fulfill(status=200,content_type='application/json',body='[]'));pg.route('**/version.txt*',lambda r:r.abort())
            pg.goto(f'http://127.0.0.1:{srv.server_address[1]}/_tune_bt.html',wait_until='domcontentloaded')
            pg.wait_for_function('typeof window.__qw==="function"');pg.wait_for_timeout(2500)
            r=pg.evaluate('()=>window.__qw()');json.dump(r,open(f'/tmp/bt_{nm}.json','w'))
            n=sum(v['n'] for v in r['RG'].values());k=sum(v['k'] for v in r['RG'].values());print(nm,n,round(k/n*100,2),errs[:2],round(time.time()-t),flush=True);pg.close()
finally:
    srv.shutdown();(ROOT/'_tune_bt.html').unlink(missing_ok=True)
