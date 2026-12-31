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

  // Info-bulles : <span data-aide title="explication"> (au survol, au toucher et au clavier)
  if (window.bootstrap && window.bootstrap.Tooltip) {
    document.querySelectorAll("[data-aide]").forEach(function (el) {
      new window.bootstrap.Tooltip(el, { trigger: "hover focus", placement: "top" });
    });
  }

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
  // Contacts d'urgence : ajouter (6 au plus) ou retirer une ligne ; la dernière ligne est seulement vidée
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-ajouter-contact]");
    if (!b) return;
    var modele = document.getElementById(b.getAttribute("data-ajouter-contact"));
    var dans = document.getElementById(b.getAttribute("data-dans"));
    if (modele && dans && dans.children.length < 6) dans.appendChild(modele.content.cloneNode(true));
  });
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-retirer-contact]");
    if (!b) return;
    var l = b.closest(".ligne-contact");
    if (!l) return;
    if (l.parentElement.children.length > 1) l.remove();
    else l.querySelectorAll("input").forEach(function (i) { i.value = ""; });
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
    '<tr><td style="border: 1px solid #999; padding: 4px;"><br></td><td style="border: 1px solid #999; padding: 4px;"><br></td></tr>' +
    '<tr><td style="border: 1px solid #999; padding: 4px;"><br></td><td style="border: 1px solid #999; padding: 4px;"><br></td></tr>' +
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
  // Palettes courtes de couleurs bien lisibles (texte foncé, fonds clairs + l'orange de la bannière).
  var PALETTES = {
    foreColor: [["Noir", "#212529"], ["Rouge", "#c0392b"], ["Orange", "#b9560b"], ["Vert", "#1e7b34"],
      ["Bleu", "#1f5fa8"], ["Violet", "#6f42c1"], ["Gris", "#6c757d"]],
    hiliteColor: [["Jaune", "#fff3bf"], ["Orange", "#ffd8a8"], ["Vert", "#d3f9d8"], ["Bleu", "#d0ebff"],
      ["Rose", "#ffdeeb"], ["Gris", "#e9ecef"]],
    fond: [["Orange bannière", "#ffaa33"], ["Jaune", "#fff3bf"], ["Vert", "#d3f9d8"], ["Bleu", "#d0ebff"],
      ["Rose", "#ffdeeb"], ["Gris", "#e9ecef"], ["Aucune", ""]]
  };
  var palette = editeur.querySelector(".editeur-palette");
  var outilsTableau = editeur.querySelector(".editeur-outils-tableau");
  var paletteOuverte = null, caseMemo = null;
  function caseCourante() {
    var sel = window.getSelection();
    if (!sel.rangeCount) return null;
    var n = sel.getRangeAt(0).startContainer;
    if (!zone.contains(n)) return null;
    while (n && n !== zone) { if (n.nodeName === "TD" || n.nodeName === "TH") return n; n = n.parentNode; }
    return null;
  }
  function fermerPalette() {
    palette.hidden = true; palette.textContent = "";
    if (paletteOuverte) paletteOuverte.setAttribute("aria-expanded", "false");
    paletteOuverte = null;
  }
  function colorerFond(cellule, couleur) {
    var table = cellule.closest("table");
    // Bannière : le fond est sur tout le tableau (coins arrondis) ; tableau ordinaire : seulement la case.
    var cible = table && table.style.backgroundColor ? table : cellule;
    cible.style.backgroundColor = couleur;
  }
  editeur.querySelectorAll("[data-palette]").forEach(function (bouton) {
    bouton.addEventListener("mousedown", function (e) { e.preventDefault(); });
    bouton.addEventListener("click", function () {
      var ouvrir = paletteOuverte !== bouton;
      fermerPalette();
      if (!ouvrir) return;
      var type = bouton.dataset.palette;
      caseMemo = type === "fond" ? caseCourante() : null;
      PALETTES[type].forEach(function (c) {
        var pastille = document.createElement("button");
        pastille.type = "button";
        pastille.className = "editeur-pastille" + (c[1] ? "" : " editeur-pastille-aucune");
        if (c[1]) pastille.style.backgroundColor = c[1];
        pastille.title = c[0];
        pastille.setAttribute("aria-label", c[0]);
        pastille.addEventListener("mousedown", function (e) { e.preventDefault(); });
        pastille.addEventListener("click", function () {
          if (type === "fond") { if (caseMemo) colorerFond(caseMemo, c[1]); }
          else agir(type, c[1]);
          fermerPalette();
          zone.focus();
        });
        palette.appendChild(pastille);
      });
      palette.hidden = false;
      paletteOuverte = bouton;
      bouton.setAttribute("aria-expanded", "true");
    });
  });
  // Lignes et colonnes : les nouvelles cases reprennent le style de leur voisine (bordures, fond).
  function nouvelleCase(modele) {
    var c = document.createElement(modele.nodeName === "TH" ? "th" : "td");
    var style = modele.getAttribute("style");
    if (style) c.setAttribute("style", style);
    c.innerHTML = "<br>";
    return c;
  }
  function placer(cellule) {
    var r = document.createRange(); r.selectNodeContents(cellule); r.collapse(true);
    var sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
  }
  editeur.querySelectorAll("[data-tableau]").forEach(function (bouton) {
    bouton.addEventListener("mousedown", function (e) { e.preventDefault(); });
    bouton.addEventListener("click", function () {
      var cellule = caseCourante();
      if (!cellule) return;
      var ligne = cellule.parentNode, table = cellule.closest("table"), i = cellule.cellIndex;
      var lignes = Array.prototype.slice.call(table.rows);
      var action = bouton.dataset.tableau;
      if (action === "ligne+") {
        var nl = document.createElement("tr");
        Array.prototype.forEach.call(ligne.cells, function (c) { nl.appendChild(nouvelleCase(c)); });
        ligne.parentNode.insertBefore(nl, ligne.nextSibling);
        placer(nl.cells[Math.min(i, nl.cells.length - 1)]);
      } else if (action === "colonne+") {
        lignes.forEach(function (l) {
          var ref = l.cells[Math.min(i, l.cells.length - 1)];
          if (ref) l.insertBefore(nouvelleCase(ref), ref.nextSibling);
        });
        placer(ligne.cells[i + 1]);
      } else if (action === "ligne-") {
        if (lignes.length <= 1) { table.remove(); }
        else { var autre = lignes[lignes.indexOf(ligne) + 1] || lignes[lignes.indexOf(ligne) - 1]; ligne.remove(); placer(autre.cells[0]); }
      } else if (action === "colonne-") {
        if (ligne.cells.length <= 1) { table.remove(); }
        else { lignes.forEach(function (l) { if (l.cells[i]) l.cells[i].remove(); }); placer(ligne.cells[Math.max(0, i - 1)]); }
      }
      majOutilsTableau();
    });
  });
  function majOutilsTableau() { if (outilsTableau) outilsTableau.hidden = !caseCourante(); }
  document.addEventListener("selectionchange", majOutilsTableau);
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
    fermerPalette();
    editeur.querySelectorAll(".editeur-outils button:not([data-source]), .editeur-outils select")
      .forEach(function (el) { el.disabled = versSource; });
    (versSource ? source : zone).focus();
  });
  form.addEventListener("submit", function () { champ.value = source.hidden ? zone.innerHTML : source.value; });
});
