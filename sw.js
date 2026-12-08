/* Service worker : appli utilisable hors ligne.
   Changer VERSION à chaque mise à jour des fichiers pour renouveler le cache. */
const VERSION = 'v85';
const CACHE = 'collection-pokemon-' + VERSION;
const SHELL = ['./', 'index.html', 'manifest.webmanifest', 'icons/icon-180.png', 'icons/icon-192.png', 'icons/icon-512.png',
  'icons/icon-maskable-512.png', 'vendor/fonts/barlow-latin-500-normal.woff2', 'vendor/fonts/barlow-latin-600-normal.woff2',
  'vendor/fonts/barlow-latin-700-normal.woff2', 'vendor/fonts/barlow-latin-800-normal.woff2'];
// Gros fichiers : mis en cache sans bloquer l'installation s'ils échouent (rechargés à l'usage)
const HEAVY = ['vendor/xlsx.full.min.js', 'vendor/tesseract/tesseract.min.js', 'vendor/tesseract/worker.min.js',
  'vendor/tesseract/tesseract-core-simd-lstm.wasm.js', 'vendor/tesseract/tesseract-core-lstm.wasm.js',
  'vendor/tesseract/lang/eng.traineddata.gz', 'vendor/opencv.js', 'vendor/hashes.json',
  'vendor/db/cards.json', 'vendor/db/ja.json', 'vendor/db/species.json'];
// Images des cartes (TCGdex, pokemontcg.io) : gardées sur l'appareil une fois vues, même si leur site tombe
const IMG_CACHE = 'cartes-images-v1';
const IMG_HOSTS = ['assets.tcgdex.net', 'images.pokemontcg.io'];
const url = p => new URL(p, self.registration.scope).href;

self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    await c.addAll(SHELL.map(url));
    await Promise.allSettled(HEAVY.map(p => c.add(url(p))));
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
  if (req.method === 'GET' && IMG_HOSTS.includes(u.hostname)) {   // image de carte : cache d'abord
    e.respondWith((async () => {
      const c = await caches.open(IMG_CACHE), hit = await c.match(req);
      if (hit) return hit;
      // Requête CORS : réponse lisible, donc gardée sans le surcoût des réponses opaques (Safari)
      const r = await fetch(req.url, { mode: 'cors', credentials: 'omit' }).catch(() => null);
      if (r && r.ok) { c.put(req, r.clone()).catch(() => {}); return r; }
      return fetch(req);
    })());
    return;
  }
  if (req.method !== 'GET' || u.origin !== location.origin) return;   // API de cartes, Cardmarket… : réseau direct
  e.respondWith((async () => {
    const c = await caches.open(CACHE);
    const hit = await c.match(req, { ignoreSearch: true }) || (req.mode === 'navigate' ? await c.match(url('index.html')) : null);
    if (u.pathname.includes('/vendor/') && !/\/(hashes|sealed|cards|ja|species)\.json$/.test(u.pathname)) {        // librairies : cache d'abord (empreintes : mises à jour en arrière-plan)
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
