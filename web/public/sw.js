// The service worker. It keeps the app's own files so the app opens when the service
// cannot be reached, and it never keeps an answer from /api: those are real league data,
// and a stale lineup call is worse than none.

// The number goes up when a kept file changes, here the manifest, so that a browser
// holding the last copy fetches the new one.
const CACHE = "sports-tools-shell-v2";
const SHELL = ["/", "/manifest.webmanifest", "/icon.svg", "/icon-192.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name))),
      )
      .then(() => self.clients.claim()),
  );
});

async function keep(request, response) {
  if (response.ok) {
    const cache = await caches.open(CACHE);
    await cache.put(request, response.clone());
  }
  return response;
}

// The page itself: the newest copy when the service answers, the kept one when it does not.
// Only the app's own page is kept as "/", so opening a file such as the icon in a tab
// cannot take its place.
async function page(request) {
  try {
    const response = await fetch(request);
    const { pathname } = new URL(request.url);
    return pathname === "/" || pathname === "/index.html" ? keep("/", response) : response;
  } catch {
    const kept = await caches.match("/");
    if (kept) return kept;
    throw new Error("The service cannot be reached and no copy of the app is kept.");
  }
}

// Scripts and styles carry a hash of their contents in their names, so a kept copy is
// never out of date.
async function asset(request) {
  const kept = await caches.match(request);
  return kept ?? keep(request, await fetch(request));
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  event.respondWith(request.mode === "navigate" ? page(request) : asset(request));
});
