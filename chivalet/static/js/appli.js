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

  // Formulaire « Publier » : date, heure et lieu seulement pour un événement
  document.addEventListener("change", function (ev) {
    if (!ev.target.matches("[data-type-publication]")) return;
    var z = document.getElementById("zone-evenement");
    if (z) z.hidden = ev.target.value !== "evenement";
  });
})();

// Éditeur des publications : gras, italique, souligné, listes, liens. Sans JavaScript, le champ texte simple reste
// affiché (le serveur transforme alors le texte brut en paragraphes). Le serveur nettoie toujours le HTML reçu.
document.querySelectorAll("[data-editeur]").forEach(function (editeur) {
  var form = editeur.closest("form");
  var champ = form.querySelector("textarea[name=" + editeur.dataset.editeur + "]");
  var format = form.querySelector("input[name=format]");
  var zone = editeur.querySelector(".editeur-zone");
  editeur.hidden = false;
  champ.hidden = true;
  format.value = "html";
  document.execCommand("defaultParagraphSeparator", false, "p");  // Entrée = nouveau paragraphe (pas de <div>)
  editeur.querySelectorAll("[data-cmd]").forEach(function (bouton) {
    bouton.addEventListener("mousedown", function (e) { e.preventDefault(); });  // garde la sélection
    bouton.addEventListener("click", function () {
      var cmd = bouton.dataset.cmd, valeur = null;
      if (cmd === "createLink") {
        valeur = window.prompt("Adresse du lien (https://…)", "https://");
        if (!valeur || !/^(https?:\/\/|mailto:)\S+$/i.test(valeur.trim())) return;
        valeur = valeur.trim();
      }
      zone.focus();
      document.execCommand(cmd, false, valeur);
    });
  });
  form.addEventListener("submit", function () { champ.value = zone.innerHTML; });
});
