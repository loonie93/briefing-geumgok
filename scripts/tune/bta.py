"""bt.py 결과 비교: 설정별 적중률·오차, 지금 값이 얼마나 바뀌는지. 이름을 인자로 주면 지역별 변화도 보여 준다."""
import json,sys,statistics as st,os
B=json.load(open('/tmp/bt_base.json'))
def tot(R,f):return sum(f(v) for v in R['RG'].values())
def line(nm):
    p=f'/tmp/bt_{nm}.json'
    if not os.path.exists(p):return
    R=json.load(open(p));n=tot(R,lambda v:v['n']);k=tot(R,lambda v:v['k']);n3=tot(R,lambda v:v['n3']);k3=tot(R,lambda v:v['k3'])
    h=[tot(R,lambda v,i=i:v['h'][i]) for i in range(4)]
    up=dn=0
    for g,v in R['RG'].items():
        b=B['RG'][g]
        if v['n']<100:continue
        d=v['k']/v['n']-b['k']/b['n'];up+=d>.003;dn+=d<-.003
    bm=dict(B['rows']);ch=[abs(v/bm[k2]-1) for k2,v in R['rows'] if k2 in bm]
    print(f"{nm:8s} 1년 {k/n*100:.2f}% MAE {tot(R,lambda v:v['ab'])/n*100:.2f} 3개월 {k3/n3*100:.2f} 최근6 {h[1]/h[0]*100:.2f} 이전6 {h[3]/h[2]*100:.2f} 15%+ {tot(R,lambda v:v['b15'])} 지역 +{up}/-{dn} | 현재값 변화 중앙 {st.median(ch)*100:.2f}% >2%:{sum(x>.02 for x in ch)} >5%:{sum(x>.05 for x in ch)} >10%:{sum(x>.1 for x in ch)} 최대 {max(ch)*100:.0f}%")
    return R
import glob
for nm in ['base']+sorted(os.path.basename(p)[3:-5] for p in glob.glob('/tmp/bt_*.json') if not p.endswith('bt_base.json')):
    R=line(nm)
    if R and nm in sys.argv:
        rows=sorted([(v['nm'],v['n'],B['RG'][g]['k']/B['RG'][g]['n']*100,v['k']/v['n']*100) for g,v in R['RG'].items() if v['n']>=300],key=lambda x:x[3]-x[2])
        for x in rows[:6]+rows[-6:]: print('    ',x[0],x[1],round(x[2],1),'→',round(x[3],1))
        for key in ('분당','수지','기흥'):
            for g,v in R['RG'].items():
                if key in v['nm']: b=B['RG'][g];print('    *',v['nm'],v['n'],round(b['k']/b['n']*100,1),'→',round(v['k']/v['n']*100,1),'3개월',round(b['k3']/b['n3']*100,1),'→',round(v['k3']/v['n3']*100,1))
print('동 없는 단지',sum(v['nod'] for v in B['RG'].values()),[(v['nm'],v['nod']) for v in B['RG'].values() if v['nod']>5][:12])
