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

// Éditeur des publications : gras, italique, souligné, listes, liens, titres, couleurs, tableaux, bannières, et un
// mode « code HTML » pour coller une mise en forme toute faite. Sans JavaScript, le champ texte simple reste affiché
// (le serveur transforme alors le texte brut en paragraphes). Le serveur nettoie toujours le HTML reçu.
var GABARITS = {
  tableau: '<table style="width: 100%; border-collapse: collapse;"><tbody>' +
    '<tr><td style="border: 1px solid #999; padding: 4px;">&nbsp;</td><td style="border: 1px solid #999; padding: 4px;">&nbsp;</td></tr>' +
    '<tr><td style="border: 1px solid #999; padding: 4px;">&nbsp;</td><td style="border: 1px solid #999; padding: 4px;">&nbsp;</td></tr>' +
    '</tbody></table><p><br></p>',
  banniere: '<table style="background-color: #ffaa33; width: 100%; border-radius: 10px;"><tbody><tr>' +
    '<th style="text-align: center; padding: 8px;"><h4><strong>Attention. Beaucoup d\'infos importantes !</strong></h4></th>' +
    '</tr></tbody></table><p><br></p>'
};
document.querySelectorAll("[data-editeur]").forEach(function (editeur) {
  var form = editeur.closest("form");
  var champ = form.querySelector("textarea[name=" + editeur.dataset.editeur + "]");
  var format = form.querySelector("input[name=format]");
  var zone = editeur.querySelector(".editeur-zone");
  var source = editeur.querySelector(".editeur-source");
  var boutonSource = editeur.querySelector("[data-source]");
  editeur.hidden = false;
  champ.hidden = true;
  format.value = "html";
  document.execCommand("defaultParagraphSeparator", false, "p");  // Entrée = nouveau paragraphe (pas de <div>)
  function agir(cmd, valeur) {
    zone.focus();
    document.execCommand("styleWithCSS", false, cmd === "foreColor" || cmd === "hiliteColor");
    document.execCommand(cmd, false, valeur);
  }
  editeur.querySelectorAll("[data-cmd]").forEach(function (bouton) {
    bouton.addEventListener("mousedown", function (e) { e.preventDefault(); });  // garde la sélection
    bouton.addEventListener("click", function () {
      var cmd = bouton.dataset.cmd, valeur = null;
      if (cmd === "createLink") {
        valeur = window.prompt("Adresse du lien (https://…)", "https://");
        if (!valeur || !/^(https?:\/\/|mailto:)\S+$/i.test(valeur.trim())) return;
        valeur = valeur.trim();
      }
      agir(cmd, valeur);
    });
  });
  // Insertion directe dans la page (insertHTML réécrirait les styles du gabarit, bordures comprises).
  function inserer(html) {
    zone.focus();
    var sel = window.getSelection();
    var r = sel.rangeCount && zone.contains(sel.getRangeAt(0).commonAncestorContainer) ? sel.getRangeAt(0) : null;
    if (!r) { r = document.createRange(); r.selectNodeContents(zone); r.collapse(false); }
    r.deleteContents();
    var bout = r.createContextualFragment(html), dernier = bout.lastChild;
    r.insertNode(bout);
    if (dernier) { r.setStartAfter(dernier); r.collapse(true); sel.removeAllRanges(); sel.addRange(r); }
  }
  var bloc = editeur.querySelector("[data-bloc]");
  if (bloc) bloc.addEventListener("change", function () { agir("formatBlock", "<" + bloc.value + ">"); bloc.value = "p"; });
  editeur.querySelectorAll("[data-couleur]").forEach(function (entree) {
    entree.addEventListener("input", function () { agir(entree.dataset.couleur, entree.value); });
  });
  editeur.querySelectorAll("[data-insere]").forEach(function (bouton) {
    bouton.addEventListener("mousedown", function (e) { e.preventDefault(); });
    bouton.addEventListener("click", function () { inserer(GABARITS[bouton.dataset.insere]); });
  });
  if (boutonSource) boutonSource.addEventListener("click", function () {
    var versSource = source.hidden;
    if (versSource) source.value = zone.innerHTML; else zone.innerHTML = source.value;
    source.hidden = !versSource;
    zone.hidden = versSource;
    boutonSource.setAttribute("aria-pressed", versSource ? "true" : "false");
    editeur.querySelectorAll(".editeur-outils [data-cmd], .editeur-outils [data-insere], .editeur-outils select, .editeur-outils input")
      .forEach(function (el) { el.disabled = versSource; });
    (versSource ? source : zone).focus();
  });
  form.addEventListener("submit", function () { champ.value = source.hidden ? zone.innerHTML : source.value; });
});
