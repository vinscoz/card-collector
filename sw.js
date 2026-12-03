/* Service worker : appli utilisable hors ligne.
   Changer VERSION à chaque mise à jour des fichiers pour renouveler le cache. */
const VERSION = 'v54';
const CACHE = 'collection-pokemon-' + VERSION;
const SHELL = ['./', 'index.html', 'manifest.webmanifest', 'icons/icon-180.png', 'icons/icon-192.png', 'icons/icon-512.png',
  'icons/icon-maskable-512.png', 'vendor/fonts/barlow-latin-500-normal.woff2', 'vendor/fonts/barlow-latin-600-normal.woff2',
  'vendor/fonts/barlow-latin-700-normal.woff2', 'vendor/fonts/barlow-latin-800-normal.woff2'];
// Gros fichiers : mis en cache sans bloquer l'installation s'ils échouent (rechargés à l'usage)
const HEAVY = ['vendor/xlsx.full.min.js', 'vendor/tesseract/tesseract.min.js', 'vendor/tesseract/worker.min.js',
  'vendor/tesseract/tesseract-core-simd-lstm.wasm.js', 'vendor/tesseract/tesseract-core-lstm.wasm.js',
  'vendor/tesseract/lang/eng.traineddata.gz', 'vendor/opencv.js', 'vendor/hashes.json'];
const url = p => new URL(p, self.registration.scope).href;

self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    await c.addAll(SHELL.map(url));
    // Gros fichiers : repris de l'ancienne version s'ils y sont (pas de nouveau téléchargement de ≈ 15 Mo à chaque mise à jour)
    await Promise.allSettled(HEAVY.map(async p => {
      const old = await caches.match(url(p), { ignoreSearch: true });
      return old ? c.put(url(p), old) : c.add(url(p));
    }));
    await self.skipWaiting();
  })());
});
self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith('collection-pokemon-') && k !== CACHE) await caches.delete(k);
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', e => {
  const req = e.request, u = new URL(req.url);
  if (req.method !== 'GET' || u.origin !== location.origin) return;   // API de cartes, Cardmarket… : réseau direct
  e.respondWith((async () => {
    const c = await caches.open(CACHE);
    const hit = await c.match(req, { ignoreSearch: true }) || (req.mode === 'navigate' ? await c.match(url('index.html')) : null);
    if (u.pathname.includes('/vendor/') && !u.pathname.endsWith('/hashes.json')) {        // librairies : cache d'abord (empreintes : mises à jour en arrière-plan)
      if (hit) return hit;
      const r = await fetch(req); if (r.ok) c.put(req, r.clone()); return r;
    }
    const net = fetch(req).then(r => { if (r.ok) c.put(req, r.clone()); return r; });
    // page de l'appli : réseau d'abord (nouvelle version tout de suite), cache si hors ligne ou trop lent
    if (req.mode === 'navigate' || /\/(index\.html)?$/.test(u.pathname)) {
      const slow = new Promise(res => setTimeout(() => res(null), 4000));
      const r = await Promise.race([net.catch(() => null), slow]);
      if (r && r.ok) return r;
      if (hit) { net.catch(() => {}); return hit; }
      return net;
    }
    // autres fichiers : réponse immédiate depuis le cache, mise à jour en arrière-plan
    if (hit) { net.catch(() => {}); return hit; }
    return net;
  })());
});
