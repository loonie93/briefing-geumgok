/* 단지별 정적 페이지(/apt/…)의 유입 기록. 블로그 등 꼬리표(?src=blog-글이름)가 붙은 링크나 네이버 블로그에서 온 방문만 센다.
   보내는 것은 앱(index.html)의 방문 통계와 같다: 기기에서 만든 무작위 방문 번호, 기기 종류, 들어온 경로 이름, 본 화면의 종류.
   꼬리표 읽는 규칙은 index.html 의 bpTag 와 같아야 한다. */
(function(){try{
 var S=sessionStorage,L=localStorage,q=new URLSearchParams(location.search),c=function(s){return (s||'').toLowerCase().replace(/[^a-z0-9_-]/g,'')},
  t=c(q.get('src')),u=c(q.get('utm_source')),g=c(q.get('utm_campaign'));
 if(!t&&u)t=(/^naver-?_?blog$/.test(u)?'blog':u)+(g?'-'+g:'');
 t=t.slice(0,40);
 if(!t&&!S.getItem('bp-src')&&/^https?:\/\/([a-z0-9-]+\.)*blog\.naver\.com(\/|$)/.test(document.referrer||''))t='naver-blog';
 if(!t)return;
 if(S.getItem('bp-src')!==t){S.setItem('bp-src',t);S.removeItem('bp-ts')}
 if(S.getItem('bp-ts')||!/^(www\.)?buriping\.com$/.test(location.hostname)||L.getItem('bp-adm')||L.getItem('bp-notk')||navigator.webdriver||/bot|crawl|spider|headless|lighthouse|preview/i.test(navigator.userAgent))return;
 var v=L.getItem('bp-vid');
 if(!v){v=Array.from(crypto.getRandomValues(new Uint8Array(12)),function(b){return (b%36).toString(36)}).join('')+Date.now().toString(36).slice(-4);L.setItem('bp-vid',v)}
 var d=matchMedia('(pointer:coarse)').matches||/Mobi|Android|iPhone|iPad/i.test(navigator.userAgent)?'m':'p';
 S.setItem('bp-ts','1');
 fetch('https://hwkckiakaxzcomukuahx.supabase.co/rest/v1/rpc/track',{method:'POST',keepalive:true,headers:{apikey:'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Imh3a2NraWFrYXh6Y29tdWt1YWh4Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTY3MjQzNTgsImV4cCI6MjExMjMwMDM1OH0.REePelvpIb947Qit3Mc6KGYIfZv68JSTKh9nrq_AtAo','Content-Type':'application/json'},
  body:JSON.stringify({p_vid:v,p_ev:[{e:'v',k:'dv:'+d,d:d},{e:'v',k:'r:'+t,d:d},{e:'v',k:'apt',d:d}]})}).catch(function(){})
}catch(e){}})();
