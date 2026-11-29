/* Travailleur de l'appli : notifications sur le téléphone, et mode sortie hors connexion.
   Mode sortie : Il ne garde QUE la page vide /hors-ligne et les fichiers de mise en forme :
   aucune page personnelle n'est mise en cache. Sans réseau, toute page de l'appli affiche /hors-ligne,
   qui lit la copie du jour gardée dans le téléphone. */
var CACHE = "chivalet-hors-ligne-v1";
var FICHIERS = ["/hors-ligne", "/static/vendor/bootstrap.min.css", "/static/vendor/bootstrap-icons.min.css",
  "/static/css/appli.css", "/static/js/sortie.js"];

self.addEventListener("install", function (ev) {
  ev.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(FICHIERS); }).then(function () { return self.skipWaiting(); }));
});
self.addEventListener("activate", function (ev) {
  ev.waitUntil(caches.keys().then(function (cles) {
    return Promise.all(cles.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});
self.addEventListener("fetch", function (ev) {
  var r = ev.request;
  if (r.method !== "GET") return;
  var url = new URL(r.url);
  if (url.origin !== location.origin) return;
  if (r.mode === "navigate") {
    ev.respondWith(fetch(r).catch(function () { return caches.match("/hors-ligne"); }));
    return;
  }
  if (FICHIERS.indexOf(url.pathname) >= 0) {
    ev.respondWith(fetch(r).catch(function () { return caches.match(url.pathname); }));
  }
});

// Notifications sur le téléphone : le contenu arrive chiffré, le navigateur le déchiffre pour nous.
self.addEventListener("push", function (ev) {
  var d = {};
  try { d = ev.data ? ev.data.json() : {}; } catch (e) { d = { titre: "Chivalet", texte: ev.data ? ev.data.text() : "" }; }
  ev.waitUntil(self.registration.showNotification(d.titre || "Chivalet", {
    body: d.texte || "", icon: "/static/icones/icone-192.png", badge: "/static/icones/icone-192.png",
    data: { lien: d.lien && d.lien.charAt(0) === "/" ? d.lien : "/notifications" }
  }));
});
self.addEventListener("notificationclick", function (ev) {
  ev.notification.close();
  var lien = (ev.notification.data && ev.notification.data.lien) || "/";
  ev.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (fen) {
    for (var i = 0; i < fen.length; i++) {
      if ("focus" in fen[i]) { fen[i].navigate(lien); return fen[i].focus(); }
    }
    return self.clients.openWindow(lien);
  }));
});
