/* Mode sortie : liste de la classe, présents cochés, copie du jour sur le téléphone.
   Aucune donnée de santé. La copie s'efface le lendemain (voir appli.js) et à la déconnexion. */
(function () {
  "use strict";
  var CLE = "chivalet_sortie";
  var aujourdhui = function () { var d = new Date(); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); };
  function lire(cle) { try { return JSON.parse(localStorage.getItem(cle) || "null"); } catch (e) { return null; } }
  function ecrire(cle, v) { try { localStorage.setItem(cle, JSON.stringify(v)); return true; } catch (e) { return false; } }
  function el(tag, cls, texte) { var x = document.createElement(tag); if (cls) x.className = cls; if (texte != null) x.textContent = texte; return x; }

  var source = document.getElementById("donnees-sortie");
  var enLigne = !!source;
  var s = enLigne ? JSON.parse(source.textContent) : lire(CLE);
  var zone = document.getElementById("liste-sortie");
  var etat = document.getElementById("etat-copie");
  if (!zone) return;
  if (!s || (!enLigne && s.jour !== aujourdhui())) {
    if (!enLigne) { localStorage.removeItem(CLE); if (etat) etat.textContent = "L'appli s'ouvrira quand le réseau reviendra."; }
    return;
  }
  var titre = document.getElementById("titre-hors-ligne");
  if (titre) titre.textContent = "Mode sortie";
  var clePresents = "chivalet_presents_" + s.classe_id + "_" + aujourdhui();
  var presents = lire(clePresents) || [];

  function dessiner() {
    zone.textContent = "";
    var tete = el("div", "card mb-2");
    var corps = el("div", "card-body py-2");
    corps.appendChild(el("strong", null, s.classe + (s.demande ? " · " + s.demande : "")));
    var manquantes = s.eleves.filter(function (e) { return e.ok === false; }).length;
    corps.appendChild(el("div", "petit doux", presents.length + " / " + s.eleves.length + " présent(s)" + (s.demande ? " · " + manquantes + " autorisation(s) manquante(s)" : "")));
    tete.appendChild(corps);
    zone.appendChild(tete);
    var liste = el("div", "card");
    var groupe = el("div", "list-group list-group-flush");
    s.eleves.forEach(function (e, i) {
      var li = el("div", "list-group-item");
      var haut = el("div", "d-flex gap-2 align-items-center");
      var id = "pr" + i;
      var cb = el("input", "form-check-input mt-0");
      cb.type = "checkbox"; cb.id = id; cb.checked = presents.indexOf(e.nom) >= 0;
      cb.addEventListener("change", function () {
        presents = presents.filter(function (n) { return n !== e.nom; });
        if (cb.checked) presents.push(e.nom);
        ecrire(clePresents, presents);
        dessiner();
      });
      var lab = el("label", "flex-grow-1 fw-semibold", e.nom); lab.htmlFor = id;
      lab.appendChild(el("span", "doux petit fw-normal", " " + (e.niveau || "")));
      haut.appendChild(cb); haut.appendChild(lab);
      if (s.demande) haut.appendChild(el("span", "pastille " + (e.ok ? "p-valide" : "p-refaire"), e.ok ? "autorisé" : (e.autorisation || "manquante")));
      haut.appendChild(el("span", "pastille " + (e.photos === "oui" ? "p-valide" : e.photos === "non" ? "p-refaire" : "p-attente"), "photos : " + e.photos));
      li.appendChild(haut);
      var bas = el("div", "petit mt-1");
      e.parents.forEach(function (p) {
        var ligne = el("div", null, p.nom);
        if (p.tel) {
          ligne.appendChild(document.createTextNode(" · "));
          var a = el("a", null, p.tel); a.href = "tel:" + p.tel.replace(/[^0-9+]/g, ""); ligne.appendChild(a);
        }
        bas.appendChild(ligne);
      });
      if (e.urgence) bas.appendChild(el("div", "doux", "Urgence : " + e.urgence));
      li.appendChild(bas);
      groupe.appendChild(li);
    });
    liste.appendChild(groupe);
    zone.appendChild(liste);
  }
  dessiner();

  var garder = document.querySelector("[data-sortie-garder]");
  var oublier = document.querySelector("[data-sortie-oublier]");
  function montrerEtat() {
    var copie = lire(CLE);
    var ok = copie && copie.jour === aujourdhui();
    if (oublier) oublier.hidden = !ok;
    if (etat && enLigne) { etat.hidden = !ok; if (ok) etat.textContent = "Copie gardée sur ce téléphone (" + copie.classe + ", " + copie.heure + "). Sans réseau, ouvrez l'appli : la liste s'affiche quand même."; }
  }
  if (garder) garder.addEventListener("click", function () {
    s.jour = aujourdhui();
    if (!ecrire(CLE, s)) { alert("Ce téléphone refuse de garder la liste (navigation privée ?)."); return; }
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(function () {});
    montrerEtat();
  });
  if (oublier) oublier.addEventListener("click", function () { localStorage.removeItem(CLE); montrerEtat(); });
  if (enLigne) montrerEtat();
})();
