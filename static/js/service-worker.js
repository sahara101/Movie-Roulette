// Signed-in pages, media requests and API responses always stay on the network.
const cacheName = 'movie-roulette-static-v5-themes-9';
const offline = '/static/offline.html';
const isLegacy = new URL(self.registration.scope).pathname === '/static/js/';

self.addEventListener('install', event => {
    event.waitUntil((async () => {
        if (!isLegacy) {
            const cache = await caches.open(cacheName);
            await cache.addAll([offline, '/static/icons/icon-mark.svg', '/static/icons/icon.svg', '/static/icons/icon-192x192.png',
                '/static/style/appearance.css', '/static/style/duo.css', '/static/js/duo.js',
                '/static/vendor/dm-sans/dm-sans-latin-wght-normal.woff2']);
        }
        await self.skipWaiting();
    })());
});

self.addEventListener('activate', event => {
    event.waitUntil((async () => {
        for (const key of await caches.keys()) {
            if (key.startsWith('movie-roulette-static-') && key !== cacheName) await caches.delete(key);
            // Old releases cached the signed-in homepage under a generic name.
            if (key === 'static-cache-v6') {
                const previous = await caches.open(key);
                if (await previous.match('/static/js/script.js') && await previous.match('/static/manifest.json')) {
                    await caches.delete(key);
                }
            }
        }
        if (isLegacy) await self.registration.unregister();
        else await self.clients.claim();
    })());
});

self.addEventListener('fetch', event => {
    const {request} = event;
    const url = new URL(request.url);
    if (request.method !== 'GET' || url.origin !== self.location.origin) return;
    if (request.mode === 'navigate') {
        event.respondWith(fetch(request).catch(() => caches.match(offline, {cacheName})));
        return;
    }
    if (url.search || !/^\/static\/(icons|vendor|style|js|logos)\//.test(url.pathname)) return;
    event.respondWith((async () => {
        const cache = await caches.open(cacheName);
        try {
            const response = await fetch(request);
            if (response.ok && response.status === 200 && !response.redirected &&
                !/no-store|private/.test(response.headers.get('Cache-Control') || '') &&
                !response.headers.get('Content-Type')?.includes('text/html')) {
                await cache.put(request, response.clone()).catch(() => {});
            }
            return response;
        } catch (error) {
            const previous = await cache.match(request);
            if (previous) return previous;
            throw error;
        }
    })());
});
