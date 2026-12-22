// Service worker du tableau de bord : la page reste lisible hors connexion, avec le dernier
// état connu (marqué X-Hors-Ligne pour que la page le dise). Changer CACHE à chaque
// modification des fichiers mis en cache ci-dessous.
const CACHE = 'tableau-3';
const FICHIERS = ['/', '/police.woff2', '/manifest.webmanifest', '/icones/icone.svg', '/icones/icone-192.png'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FICHIERS)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys()
    .then((cles) => Promise.all(cles.filter((c) => c !== CACHE).map((c) => caches.delete(c))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.startsWith('/oauth2/') || url.pathname.startsWith('/claude/')) return;
  if (e.request.mode === 'navigate' || url.pathname === '/etat.json') {
    const cle = url.pathname === '/etat.json' ? '/etat.json' : '/';
    e.respondWith(fetch(e.request).then((rep) => {
      // Seules les vraies réponses sont gardées : jamais une redirection vers la connexion.
      if (rep.ok && rep.type === 'basic') {
        const copie = rep.clone();
        caches.open(CACHE).then((c) => c.put(cle, copie));
      }
      return rep;
    }).catch(async () => {
      const copie = await caches.match(cle);
      if (!copie) return Response.error();
      if (cle !== '/etat.json') return copie;
      return new Response(await copie.blob(), { headers: { 'Content-Type': 'application/json', 'X-Hors-Ligne': '1' } });
    }));
    return;
  }
  e.respondWith(caches.match(url.pathname).then((r) => r || fetch(e.request)));
});
