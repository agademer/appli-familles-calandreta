// Petits comportements des pages (aucun script externe, aucun code dans les pages elles-mêmes).
(function () {
  "use strict";

  // Bouton « Copier » : data-copier="texte à copier"
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-copier]");
    if (!b) return;
    var t = b.getAttribute("data-copier");
    var fini = function () { var avant = b.textContent; b.textContent = "Copié ✓"; setTimeout(function () { b.textContent = avant; }, 1800); };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(t).then(fini);
    else { var z = document.createElement("textarea"); z.value = t; document.body.appendChild(z); z.select(); document.execCommand("copy"); z.remove(); fini(); }
  });

  // Confirmation avant envoi : <form data-confirmer="Message">
  document.addEventListener("submit", function (ev) {
    var f = ev.target;
    var bouton = ev.submitter;
    var msg = (bouton && bouton.getAttribute("data-confirmer")) || f.getAttribute("data-confirmer");
    if (msg && !window.confirm(msg)) { ev.preventDefault(); return; }
    // évite le double envoi
    if (bouton && !f.hasAttribute("data-multi")) setTimeout(function () { bouton.disabled = true; }, 0);
  });

  // Ajouter une ligne enfant : bouton data-ajouter="id du <template>" data-dans="id du conteneur"
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-ajouter]");
    if (!b) return;
    var modele = document.getElementById(b.getAttribute("data-ajouter"));
    var dans = document.getElementById(b.getAttribute("data-dans"));
    if (modele && dans && dans.children.length < 10) dans.appendChild(modele.content.cloneNode(true));
  });
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-retirer-ligne]");
    if (!b) return;
    var l = b.closest(".ligne-enfant");
    if (l && l.parentElement.children.length > 1) l.remove();
  });

  // Liste déroulante qui envoie le formulaire dès qu'on choisit : data-envoi-auto
  document.addEventListener("change", function (ev) {
    if (ev.target.matches("[data-envoi-auto]")) ev.target.form.submit();
  });

  // Cases « enseignant » : afficher ou cacher le choix des classes
  function majClasses() {
    var c = document.getElementById("role-enseignant");
    var z = document.getElementById("zone-classes");
    if (c && z) z.hidden = !c.checked;
  }
  document.addEventListener("change", function (ev) { if (ev.target.id === "role-enseignant") majClasses(); });
  majClasses();

  // Nouvelle demande de document : liste des familles seulement pour « Quelques familles »
  document.addEventListener("change", function (ev) {
    if (!ev.target.matches("[data-choix-familles]")) return;
    var z = document.getElementById("zone-familles");
    if (z) z.hidden = ev.target.value !== "familles";
  });

  // Nouvelle demande : document ou paiement
  document.addEventListener("change", function (ev) {
    if (!ev.target.matches("[data-type-demande]")) return;
    var p = ev.target.value === "paiement";
    document.querySelectorAll("[data-zone=paiement]").forEach(function (z) { z.hidden = !p; });
    document.querySelectorAll("[data-zone=document]").forEach(function (z) { z.hidden = p; });
  });

  // Formulaire « Publier » : date, heure et lieu seulement pour un événement
  document.addEventListener("change", function (ev) {
    if (!ev.target.matches("[data-type-publication]")) return;
    var z = document.getElementById("zone-evenement");
    if (z) z.hidden = ev.target.value !== "evenement";
  });

  // Mode sortie : la copie du téléphone ne vit qu'une journée, et disparaît à la déconnexion
  (function () {
    try {
      var c = JSON.parse(localStorage.getItem("chivalet_sortie") || "null");
      var d = new Date(), j = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
      if (c && c.jour !== j) localStorage.removeItem("chivalet_sortie");
      Object.keys(localStorage).forEach(function (k) { if (k.indexOf("chivalet_presents_") === 0 && k.slice(-10) !== j) localStorage.removeItem(k); });
    } catch (e) { /* stockage indisponible */ }
  })();
  document.addEventListener("submit", function (ev) {
    if (ev.target.getAttribute("action") !== "/deconnexion") return;
    try {
      Object.keys(localStorage).forEach(function (k) { if (k.indexOf("chivalet_") === 0) localStorage.removeItem(k); });
    } catch (e) { /* rien */ }
  });

  // Inscription : créer sa famille ou rejoindre celle de son enfant (les champs cachés sont désactivés)
  function majDejaInscrit() {
    var choix = document.querySelector("[data-deja-inscrit]:checked");
    if (!choix) return;
    document.querySelectorAll("[data-zone-deja]").forEach(function (z) {
      var visible = z.dataset.zoneDeja === choix.value;
      z.hidden = !visible;
      z.querySelectorAll("input, select, textarea, button").forEach(function (c) { c.disabled = !visible; });
      if (z.dataset.zoneDeja === "oui") z.querySelectorAll("input").forEach(function (c) { c.required = visible; });
    });
  }
  document.addEventListener("change", function (ev) { if (ev.target.matches("[data-deja-inscrit]")) majDejaInscrit(); });
  majDejaInscrit();

  // Bouton Imprimer (le CSP interdit onclick)
  document.addEventListener("click", function (ev) {
    if (ev.target.closest("[data-imprimer]")) window.print();
  });

  // Déclarer des heures : la durée de la tâche choisie remplit « Participation » si elle est vide
  function heuresTache() {
    var s = document.getElementById("tache"), p = document.getElementById("participation");
    if (!s || !p || !s.selectedOptions.length || p.value) return;
    var h = s.selectedOptions[0].getAttribute("data-heures");
    if (h && h !== "0") p.value = h;
  }
  document.addEventListener("change", function (ev) { if (ev.target.id === "tache") heuresTache(); });
  heuresTache();

  // Déclarer des heures : événement ou commission
  document.addEventListener("change", function (ev) {
    if (ev.target.name !== "quoi") return;
    document.querySelectorAll("[data-zone-quoi]").forEach(function (z) { z.hidden = z.dataset.zoneQuoi !== ev.target.value; });
  });
})();
