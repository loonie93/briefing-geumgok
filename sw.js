/* 부리핑 service worker: 항상 네트워크 먼저, 끊겼을 때만 저장본으로 엽니다. */
const CACHE = 'buriping-v1';
const DATA = 'buriping-data-v1';
const CORE = ['./', 'index.html', 'manifest.webmanifest', 'icon-180.png', 'icon-192.png', 'icon-512.png', 'favicon.svg'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(CORE)).catch(() => {}).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE && k !== DATA).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;      // 지도·폰트 등 외부 요청은 건드리지 않음
  if (url.pathname.startsWith('/apt/')) return;          // 단지별 정적 페이지는 그대로 네트워크로
  if (url.pathname.endsWith('/version.txt')) return;    // 새 버전 확인은 항상 네트워크로

  /* 자료 파일(data/…?v=버전): 한 번 받은 것은 저장본을 바로 보여 주고, 뒤에서 조용히 다시 받아 저장본을 새로 한다.
     (버전이 바뀌면 새 주소라 그때는 새로 받는다. 버전 없이 자료만 바뀐 경우에는 다음에 열 때 새 자료가 보인다.)
     같은 파일의 예전 버전 저장본은 지운다. */
  if (url.pathname.includes('/data/') && url.searchParams.has('v')) {
    e.respondWith(
      caches.open(DATA).then(c => {
        const fresh = () => fetch(req).then(res => {
          if (res.ok) {
            const copy = res.clone();
            c.keys().then(ks => Promise.all(ks.filter(k => new URL(k.url).pathname === url.pathname && k.url !== req.url).map(k => c.delete(k))))
              .then(() => c.put(req, copy)).catch(() => {});
          }
          return res;
        });
        return c.match(req).then(hit => {
          if (hit) { e.waitUntil(fresh().catch(() => {})); return hit; }
          return fresh().catch(() => c.match(req, { ignoreSearch: true }).then(old => old || Response.error()));
        });
      })
    );
    return;
  }

  e.respondWith(
    fetch(req)
      .then(res => {
        if (res.ok) {
          const copy = res.clone();
          const key = req.mode === 'navigate' ? 'index.html' : req;
          caches.open(CACHE).then(c => c.put(key, copy)).catch(() => {});
        }
        return res;
      })
      .catch(() =>
        caches.match(req, { ignoreSearch: true })
          .then(hit => hit || (req.mode === 'navigate' ? caches.match('index.html') : undefined))
          .then(hit => hit || Response.error())
      )
  );
});

/* 푸시 알림: 서버가 보낸 내용을 띄우고, 누르면 해당 화면을 엽니다. */
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (_) { d = { body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || '부리핑', {
    body: d.body || '', icon: 'icon-192.png', badge: 'icon-192.png', tag: d.tag || undefined, data: { url: d.url || './' }
  }));
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || './', self.registration.scope).href;
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
    const c = list.find(x => x.url.startsWith(self.registration.scope));
    if (c) { c.postMessage({ bpUrl: url }); return c.focus().catch(() => self.clients.openWindow(url)); }
    return self.clients.openWindow(url);
  }));
});
