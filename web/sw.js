// The app shell for offline start: the page's own files, fetched from the network first (so a new version shows up
// at once) and from the cache when the box cannot be reached. The API and the event stream are never cached.
// A service worker runs only on HTTPS or on localhost (docs/web.md).
const CACHE = 'spadweb-v2';
const SHELL = ['./', 'index.html', 'app.js', 'demo.js', 'demo-feed.js', 'style.css', 'manifest.webmanifest', 'icons/icon-180.png',
  'icons/icon-192.png', 'icons/icon-512.png'];
self.addEventListener('install', (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener('activate', (e) => e.waitUntil(caches.keys().then((ks) =>
  Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.includes('/api/') || u.pathname.endsWith('/events')) return;
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request, { ignoreSearch: true }).then((r) => r || caches.match('index.html'))));
});
