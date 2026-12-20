import json,math,statistics as st,sys
D=json.load(open(sys.argv[1] if len(sys.argv)>1 else '/tmp/ex.json'))
rgs=sorted({r[3] for r in D});TR={k for i,k in enumerate(rgs) if i%2==0}
tr=[r for r in D if r[3] in TR];va=[r for r in D if r[3] not in TR]
def bucket(f):
    return 'B' if f<=0 else '1' if f==1 else '2' if f==2 else '3' if f==3 else '4-5' if f<=5 else '6-10' if f<=10 else '11-15' if f<=15 else '16-20' if f<=20 else '21-30' if f<=30 else '31+'
def med(a):
    a=sorted(a);n=len(a);return a[n//2] if n%2 else (a[n//2-1]+a[n//2])/2
def wmed(vs,ws):
    z=sorted(zip(vs,ws));t=sum(ws)/2;c=0
    for v,w in z:
        c+=w
        if c>=t:return v
def dong_off(pr,FF,shr=2):
    # 동별 평균 편차(축소)
    v=[p/FF.get(bucket(f),1) for a,f,p,b,o in pr]
    if len(v)<4:return {}
    m=med(v);dv={}
    for (a,f,p,b,o),x in zip(pr,v):
        if b and abs(math.log(x/m))<.25: dv.setdefault(b,[]).append(math.log(x/m))
    return {b:sum(d)/(len(d)+shr) for b,d in dv.items() if len(d)>=2}
def est(r,FF,h=45,K=8,use_dong=True,robust=True,mode='wmean',g_w=0):
    pr=r[8]
    if not pr:return None,None
    off=dong_off(pr,FF) if use_dong else {}
    xs=[(a,p/FF.get(bucket(f),1)/math.exp(off.get(b,0)),o) for a,f,p,b,o in pr]
    if robust:
        m=med([x for a,x,o in xs[:12]]);ys=[t for t in xs if .85*m<=t[1]<=1.2*m] or xs
    else: ys=xs
    ys=ys[:K]
    ws=[2**(-a/h) for a,x,o in ys]
    e=sum(w*x for w,(a,x,o) in zip(ws,ys))/sum(ws) if mode=='wmean' else wmed([x for a,x,o in ys],ws)
    e*=1+g_w*r[7]
    act=r[0]/FF.get(bucket(r[1]),1)/math.exp(off.get(r[2],0))
    return e,act
def score(rows,FF,bias=1,**kw):
    ab=[];sg=[]
    for r in rows:
        e,a=est(r,FF,**kw)
        if e is None:continue
        d=a/(e*bias)-1;ab.append(abs(d));sg.append(d)
    n=len(ab);return dict(n=n,c5=sum(x<=.05 for x in ab)/n*100,c7=sum(x<=.07 for x in ab)/n*100,c10=sum(x<=.10 for x in ab)/n*100,bias=st.mean(sg)*100,medb=med(sg)*100)
def fit_floor(rows,it=4,**kw):
    FF={}
    for _ in range(it):
        res={}
        for r in rows:
            e,a=est(r,FF,**kw)
            if e is None:continue
            # a는 이미 현재 FF로 나눈 값 → 원래 층 버킷 잔차
            res.setdefault(bucket(r[1]),[]).append(math.log(a/e))
        ref=med(res['6-10'])
        for b,v in res.items():
            if len(v)>=200: FF[b]=FF.get(b,1)*math.exp(med(v)-ref)
    return FF
if __name__=='__main__':
    F0={'1':.96,'2':.96,'3':.96}
    print('검증(지역 절반) n=',len(va))
    cur=[abs((r[0]/(0.96 if r[1]<=3 else 1))/r[4]-1) for r in va]
    print('지금 공식           ±5%% %.1f'%(sum(x<=.05 for x in cur)/len(cur)*100))
    print('직전3건 평균(기존층)', score(va,F0,h=1e9,K=3,use_dong=False,robust=False))
    FF=fit_floor(tr,h=45,K=8,use_dong=False)
    print('층 계수',{k:round(v,3) for k,v in sorted(FF.items())})
    for kw in [dict(h=1e9,K=3,use_dong=False,robust=False),dict(h=45,K=8,use_dong=False),dict(h=45,K=8,use_dong=True),dict(h=30,K=6,use_dong=True),dict(h=60,K=10,use_dong=True),dict(h=45,K=8,use_dong=True,mode='wmed'),dict(h=90,K=12,use_dong=True),dict(h=45,K=5,use_dong=True),dict(h=45,K=8,use_dong=True,g_w=1)]:
        s=score(va,FF,**kw);print(kw,{k:round(v,1) for k,v in s.items()})
