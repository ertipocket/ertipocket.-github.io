const root = new URL(self.registration.scope);
const prefix = `erti-trip:${root.pathname}:`;
const metadataName = `${prefix}metadata`;
const pointer = new URL('./__offline_snapshot__', root).href;
const shell = [
  './', './app.js', './styles.css', './manifest.webmanifest', './assets/icon-192.png',
  './assets/icon-512.png', './assets/hero.webp', './vendor/leaflet.js', './vendor/leaflet.css',
];
const known = new Set(shell.map(path => new URL(path, root).href));
const guideUrl = new URL('./guide.json', root).href;
known.add(guideUrl);
const filePattern = /^\.\/files\/[a-f0-9]{32}\.(jpg|png|webp|mp3|wav|ogg|m4a)$/;
let activeSave;

self.addEventListener('install', event => event.waitUntil(self.skipWaiting()));
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

async function snapshotName() {
  const match = await caches.match(pointer, { cacheName: metadataName });
  return match ? match.text() : null;
}

async function download() {
  const response = await fetch(guideUrl, { cache: 'no-store' });
  if (!response.ok) throw new Error('Nie można pobrać programu.');
  const guide = await response.clone().json();
  const media = new Set(Object.values(guide.places).flatMap(place => place.media.map(item => item.path)));
  if ([...media].some(path => !filePattern.test(path))) throw new Error('Nieprawidłowy adres materiału.');

  const name = `${prefix}snapshot:${crypto.randomUUID()}`;
  const target = await caches.open(name);
  try {
    await target.put(guideUrl, response);
    // Limit simultaneous large transfers and leave the previous copy intact until all files arrive.
    const entries = [...shell, ...media];
    for (let index = 0; index < entries.length; index += 3) {
      const transfer = await Promise.allSettled(entries.slice(index, index + 3).map(async path => {
        const url = new URL(path, root).href;
        const resource = await fetch(url, { cache: 'no-store' });
        if (!resource.ok) throw new Error(`HTTP ${resource.status}`);
        await target.put(url, resource);
      }));
      if (transfer.some(result => result.status === 'rejected')) throw new Error('Nie pobrano wszystkich plików.');
    }
    const meta = await caches.open(metadataName);
    await meta.put(pointer, new Response(name));
  } catch (error) {
    await caches.delete(name);
    throw error;
  }
  try {
    const cacheNames = await caches.keys();
    await Promise.all(cacheNames.filter(key => key.startsWith(`${prefix}snapshot:`) && key !== name)
      .map(key => caches.delete(key)));
  } catch {
    // Cleanup can be retried at the next successful save.
  }
  return guide;
}

self.addEventListener('message', event => {
  const port = event.ports[0];
  if (!port) return;
  if (event.data === 'status') {
    event.waitUntil(snapshotName().then(name => port.postMessage(Boolean(name)))
      .catch(() => port.postMessage(false)));
  }
  if (event.data === 'save') {
    activeSave ??= download().finally(() => { activeSave = undefined; });
    event.waitUntil(activeSave.then(guide => port.postMessage({ guide }))
      .catch(() => port.postMessage({ error: true })));
  }
});

async function cachedResponse(key, range) {
  const name = await snapshotName();
  const response = name && await caches.match(key, { cacheName: name });
  if (!response) return new Response('Ten materiał nie jest zapisany offline.', { status: 503 });
  if (!range) return response;
  const bytes = await response.arrayBuffer();
  const match = /^bytes=(\d{0,16})-(\d{0,16})$/.exec(range);
  const first = match?.[1];
  const last = match?.[2];
  const start = first ? Number(first) : Math.max(0, bytes.byteLength - Number(last));
  const end = first && last ? Math.min(Number(last), bytes.byteLength - 1) : bytes.byteLength - 1;
  if (!(first || last) || start > end) {
    return new Response(null, { status: 416, headers: { 'Content-Range': `bytes */${bytes.byteLength}` } });
  }
  return new Response(bytes.slice(start, end + 1), {
    status: 206,
    headers: {
      'Content-Range': `bytes ${start}-${end}/${bytes.byteLength}`,
      'Content-Length': String(end - start + 1),
      'Accept-Ranges': 'bytes',
      'Content-Type': response.headers.get('Content-Type') || 'application/octet-stream',
    },
  });
}

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || !request.url.startsWith(root.href)) return;
  const url = new URL(request.url);
  const key = request.mode === 'navigate' && url.pathname === root.pathname ? root.href : request.url;
  if (!known.has(key) && !filePattern.test(`./${key.slice(root.href.length)}`)) return;
  event.respondWith(fetch(request).catch(() => cachedResponse(key, request.headers.get('Range'))));
});
