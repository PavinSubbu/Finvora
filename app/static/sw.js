/* Safe PWA Service Worker — NEVER caches private financial data or API responses. */
const SHELL_CACHE = "finvora-public-shell-v8";
const PUBLIC_ASSETS = [
  "/offline",
  "/static/vendor/bootstrap/bootstrap.min.css",
  "/static/vendor/bootstrap/bootstrap.bundle.min.js",
  "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
  "/static/vendor/bootstrap-icons/fonts/bootstrap-icons.woff2",
  "/static/vendor/chartjs/chart.umd.min.js",
  "/static/css/style.css",
  "/static/css/aurora.css",
  "/static/js/app.js",
  "/static/js/aurora.js",
  "/static/js/intro.js",
  "/static/js/living_orb.js",
  "/static/icons/icon.svg",
  "/static/icons/icon-maskable.svg",
  "/static/icons/favicon.svg",
  "/static/icons/favicon.ico",
  "/static/icons/favicon-16x16.png",
  "/static/icons/favicon-32x32.png",
  "/static/icons/apple-touch-icon-180x180.png",
  "/static/icons/icon-192x192.png",
  "/static/icons/icon-512x512.png",
  "/static/icons/icon-maskable-192x192.png",
  "/static/icons/icon-maskable-512x512.png",
  "/static/manifest.webmanifest"
];

const PRIVATE_PREFIXES = [
  "/api/",
  "/astra",
  "/finvora",
  "/receipts",
  "/statements",
  "/recurring",
  "/expenses",
  "/income",
  "/budget",
  "/savings",
  "/debts",
  "/reports",
  "/dashboard",
  "/profile",
  "/settings",
  "/calendar",
  "/analytics",
  "/demo",
  "/onboarding",
  "/healthz",
  "/readyz"
];

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(SHELL_CACHE).then(function (cache) {
      return cache.addAll(PUBLIC_ASSETS).catch(function () { return null; });
    })
  );
  self.skipWaiting();
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(
        keys.filter(function (k) { return k !== SHELL_CACHE; }).map(function (k) { return caches.delete(k); })
      );
    })
  );
  self.clients.claim();
});

self.addEventListener("fetch", function (event) {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Never cache private financial pages or authenticated API responses.
  const isPrivate = PRIVATE_PREFIXES.some(function (prefix) {
    return url.pathname === prefix || url.pathname.startsWith(prefix);
  });

  if (isPrivate) {
    if (req.mode === "navigate") {
      event.respondWith(
        fetch(req).catch(function () {
          return caches.match("/offline");
        })
      );
    }
    return;
  }

  // Only public static shell assets are served cache-first.
  if (url.pathname.startsWith("/static/") || url.pathname === "/offline") {
    event.respondWith(
      caches.match(req).then(function (cached) {
        if (cached) {
          return cached;
        }
        return fetch(req).then(function (resp) {
          if (resp && resp.status === 200 && resp.type === "basic") {
            const copy = resp.clone();
            caches.open(SHELL_CACHE)
              .then(function (cache) { return cache.put(req, copy); })
              .catch(function () { return null; });
          }
          return resp;
        }).catch(function () {
          if (req.mode === "navigate" || url.pathname === "/offline") {
            return caches.match("/offline").then(function (off) {
              return off || new Response("Offline", { status: 503, headers: { "Content-Type": "text/plain" } });
            });
          }
          return new Response("", { status: 503, statusText: "Offline" });
        });
      }).catch(function () {
        return new Response("", { status: 503, statusText: "Offline" });
      })
    );
  }
});
