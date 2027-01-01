/* Minimal, safe Service Worker for ChessCoach AI PWA / Play Store TWA.
 * - Caches static shell assets for fast launch and basic offline shell.
 * - NEVER caches /api/*, /auth/*, or SSE event streams so live chess stays fresh.
 */

const CACHE_NAME = 'chesscoach-ai-shell-v1';
const SHELL_ASSETS = [
  '/',
  '/static/manifest.json',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Never intercept API, OAuth, SSE streams, or assetlinks
  if (
    url.pathname.startsWith('/api/') ||
    url.pathname.startsWith('/auth/') ||
    url.pathname.startsWith('/.well-known/')
  ) {
    return;
  }

  // Network-first for HTML & versioned JS/CSS so updates appear immediately
  event.respondWith(
    fetch(req)
      .then((resp) => {
        if (resp && resp.ok && (url.pathname === '/' || url.pathname.startsWith('/static/'))) {
          const copy = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, copy)).catch(() => {});
        }
        return resp;
      })
      .catch(() => caches.match(req).then((cached) => cached || caches.match('/')))
  );
});
