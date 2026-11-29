/* « Mon compte » : activer les notifications sur ce téléphone (Web Push). */
(function () {
  "use strict";
  var zone = document.querySelector("[data-cle-push]");
  if (!zone) return;
  var etat = zone.querySelector("[data-push-etat]");
  var bActiver = zone.querySelector("[data-push-activer]");
  var bEssai = zone.querySelector("[data-push-essai]");
  var bDesactiver = zone.querySelector("[data-push-desactiver]");
  var csrf = (document.querySelector("input[name=csrf]") || {}).value || "";
  function dire(t) { etat.textContent = t; }
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    dire("Ce navigateur ne sait pas recevoir de notifications. Sur iPhone : ajoutez l'appli à l'écran d'accueil (Partager → « Sur l'écran d'accueil ») et ouvrez-la depuis l'icône.");
    return;
  }
  function cle(b64) {
    var s = (b64 + "===".slice((b64.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/");
    var bin = atob(s), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  function b64(buf) {
    var s = String.fromCharCode.apply(null, new Uint8Array(buf));
    return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  function envoyer(url, champs) {
    var fd = new FormData();
    fd.append("csrf", csrf);
    Object.keys(champs || {}).forEach(function (k) { fd.append(k, champs[k]); });
    return fetch(url, { method: "POST", body: fd, credentials: "same-origin" }).then(function (r) { return r.json(); });
  }
  function abonnement() {
    return navigator.serviceWorker.register("/sw.js").then(function (reg) { return reg.pushManager.getSubscription().then(function (s) { return [reg, s]; }); });
  }
  function afficher(actif) {
    bActiver.hidden = actif;
    bEssai.hidden = !actif;
    bDesactiver.hidden = !actif;
    if (Notification.permission === "denied") dire("Les notifications sont bloquées pour ce site dans les réglages du navigateur : autorisez-les puis revenez ici.");
    else dire(actif ? "Activé sur ce téléphone." : "Pas encore activé sur ce téléphone.");
  }
  abonnement().then(function (x) { afficher(!!x[1]); }).catch(function () { afficher(false); });

  bActiver.addEventListener("click", function () {
    bActiver.disabled = true;
    Notification.requestPermission().then(function (p) {
      if (p !== "granted") { afficher(false); return null; }
      return abonnement().then(function (x) {
        return x[1] || x[0].pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: cle(zone.getAttribute("data-cle-push")) });
      }).then(function (s) {
        return envoyer("/compte/push", { endpoint: s.endpoint, p256dh: b64(s.getKey("p256dh")), auth: b64(s.getKey("auth")) });
      }).then(function (r) { afficher(!!(r && r.ok)); if (r && !r.ok) dire(r.message); });
    }).catch(function (e) { dire("Ça n'a pas marché : " + e.message); }).finally(function () { bActiver.disabled = false; });
  });
  bEssai.addEventListener("click", function () {
    envoyer("/compte/push/essai").then(function (r) { dire(r.ok ? "Essai envoyé : il arrive dans quelques secondes." : r.message); });
  });
  bDesactiver.addEventListener("click", function () {
    abonnement().then(function (x) {
      if (!x[1]) return afficher(false);
      var fin = x[1].endpoint;
      return x[1].unsubscribe().then(function () { return envoyer("/compte/push/supprimer", { endpoint: fin }); }).then(function () { afficher(false); });
    });
  });
})();
