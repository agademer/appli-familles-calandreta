# Réponse à l'issue #3 : demandes avant le livrable 4

Branche `ameliorations-issue-3`, partie de `livrable-3` (avec le commit « Je suis ok/disponible »), proposée en
demande de fusion **vers `livrable-3`** : une fois fusionnée, la PR #2 contient tout, et on avance dans l'ordre.
Version 1.2.1. 68 tests (56 avant), tous verts. Base existante mise à jour sans perte (essayé sur les données d'exemple
de `livrable-3`).

Effort : estimation pour quelqu'un qui découvre le code ; « petit » = moins d'une demi-journée, « moyen » = environ une
journée.

| # | Demande | État | Effort | Modèle de données | Migration | Tests |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Tests « Je suis ok/disponible » | Fait | Petit | — | — | 2 nouveaux |
| 2 | Téléphone obligatoire | Fait | Petit | — | — (voir plus bas) | 2 nouveaux, 7 modifiés |
| 3 | Publications mises en forme | Fait | Moyen | `Publication.texte` contient du HTML nettoyé | `0003a` (textes existants → HTML) | 4 nouveaux |
| 4 | Valider un enfant à la fois | Fait | Petit | — | — | 1 nouveau |
| 5 | Liens cliquables dans les notifications | Fait | Petit | — | — | 1 nouveau |
| 6 | Niveau des anciens élèves | **Proposition ci-dessous, en attente de ton choix** | Petit | voir plus bas | voir plus bas | — |
| 7 | Documents par parent | Fait | Moyen | `Demande.par_parent`, `Depot.parent_id` | `0003b` | 1 nouveau |
| 8 | Suppression en fin d'année | Fait (filet automatique) + documenté | Petit | — | — | 1 nouveau |

## 1. « Je suis ok/disponible »

Tests : l'option est proposée dans le formulaire ; elle apparaît dans « À faire » de l'accueil avec son libellé ; on
répond, on annule ; l'auteur voit « Sont Ok/Disponibles » avec le nom de la famille. Régression : « J'ai lu » n'a
toujours pas de bouton « Annuler », « Je participe » garde ses libellés.

Pour ton TODO (« sélectionner » des personnes disponibles et les verrouiller) : rien de fait, c'est une vraie
fonctionnalité (statut sur `Reponse`, notification aux personnes choisies) ; à mettre dans un lot suivant si tu veux.

## 2. Téléphone obligatoire

- Formulaire : `required` et `pattern` sur le champ ; texte d'aide (« pour vous joindre en cas de souci »).
- Serveur : `services.verifier_telephone` (9 à 15 chiffres, `+ . - ( )` et espaces permis), à l'inscription et dans
  « Mon compte » (on ne peut plus l'effacer).
- Données existantes : on ne peut pas inventer les numéros, donc **pas de migration**. Un compte sans numéro voit un
  bandeau « Il manque votre numéro de téléphone » avec un bouton « L'ajouter », jusqu'à ce qu'il le fasse.

## 3. Publications mises en forme

- **Éditeur** : maison, environ 40 lignes dans `appli.js`, sans bibliothèque (pas de dépendance JS à suivre) :
  gras, italique, souligné, listes à puces et numérotées, lien, retirer le lien. Entrée = nouveau paragraphe. Sans
  JavaScript, le champ texte simple reste, et le texte est pris comme du **texte brut** (jamais comme du HTML).
- **Sécurité** : `chivalet/mise_en_forme.py`, avec **nh3** (liaison Python d'ammonia, en Rust ; roues pour Windows,
  Mac et Linux). Liste blanche : `p br strong b em i u ul ol li a[href]`, protocoles `http https mailto`, liens avec
  `target="_blank" rel="noopener noreferrer nofollow"`. Tout le reste disparaît (scripts, `style`, images, iframes,
  SVG, attributs `on*`, `javascript:`, `data:`). Nettoyé **à l'enregistrement et à l'affichage**. La CSP
  (`script-src 'self'`) reste en place.
- Mails et cloche : **texte brut** tiré du HTML (un lien devient « texte (adresse) »). Liste des nouvelles : aperçu
  en texte brut.
- Modèle : pas de nouvelle colonne. Migration `0003a` : les textes déjà enregistrés (brut) deviennent du HTML
  équivalent (paragraphes, retours à la ligne, adresses cliquables).
- Tests : 8 attaques XSS classiques, conversions texte ↔ HTML, publication avec l'éditeur, sans JavaScript,
  modification (l'éditeur reçoit bien le HTML), migration.

## 4. Valider un enfant à la fois

Un bouton « Valider » sur chaque ligne de « Inscriptions à valider » ne place que cet enfant ; le bouton du bas
devient « Valider toutes les classes choisies » et fait comme avant.

## 5. Liens des notifications

Filtre Jinja `liens` : le texte est échappé, puis seules les adresses `http(s)://` deviennent des liens
(`target="_blank" rel="noopener noreferrer"`) ; la ponctuation qui suit l'adresse reste hors du lien. Test avec une
tentative d'injection.

## 6. Niveau des anciens élèves : proposition

Je propose l'**option A** : un ancien élève n'a plus de niveau.

- L'école n'a pas besoin de savoir si un ancien élève est au collège ou au lycée, et elle ne pourrait pas le tenir à
  jour (personne ne le lui dira). Une donnée qu'on ne tient pas à jour devient fausse.
- Moins de données sur des enfants qui ne sont plus à l'école : c'est aussi ce que demande le RGPD (minimisation).
- Si on veut une trace utile, je garderais plutôt **l'année de départ** (« ancien élève depuis 2027 ») : elle ne
  change jamais et servira à décider quand effacer les comptes des familles parties.

Mise en œuvre (petit) : au passage d'année ou en cochant « Ancien élève », le niveau est vidé (et l'année de départ
notée si tu es d'accord) ; le niveau n'est plus affiché ni modifiable pour un ancien élève ; migration qui vide le
niveau des anciens élèves existants. L'option B (collège, lycée, vie active) reste possible si l'école y tient.

**À toi de choisir** : A, A + année de départ, ou B.

## 7. Documents par parent

Troisième choix dans « Demander un document » : « par parent ». Une case par responsable légal qui a un compte actif
dans la famille. Un parent peut rendre le document de l'autre parent de sa famille (souvent un seul s'occupe des
papiers) ; le bureau peut déposer pour tout le monde. Refusé avec « données de santé » (la santé se demande par
enfant). Partout où s'affichait le prénom de l'enfant (suivi, tableau familles × demandes, fiche famille, accueil,
relances, « à refaire », ZIP et PDF), c'est le nom du parent. Modèle : `Demande.par_parent`, `Depot.parent_id`
(migration `0003b`).

## 8. Suppression en fin d'année

Vérification : dans `livrable-3`, il n'y a **aucune** suppression ; elle arrive avec le **passage d'année** du
livrable 4 (`annees.passer`, lancé par le bureau : il efface alors les fichiers de santé de l'année qui se termine).
C'est sans doute ce qui t'a manqué en relisant le livrable 3 seul.

Ajouté ici, comme filet de sécurité : **chaque jour** (travail de fond, après 7 h), les fichiers déposés pour les
demandes « santé » des **années scolaires passées** sont effacés (disque et base). L'année commence le 1er août :
c'est donc le 1er août que ça se produit, même si personne n'a fait le passage d'année. La demande et l'état des
dépôts restent (historique), avec une ligne au journal.

Le détail (quoi, quand, ce qui reste, ce qui est encore à trancher) est dans `docs/fin-d-annee.md`.

## Pour la suite

Les branches `livrable-4` à `espaces-commission-porteur` ont été créées avant tes retours : elles n'ont ni ton commit
« Je suis ok/disponible », ni ces changements. Une fois cette demande fusionnée, je les **reconstruis une par une**
sur la nouvelle base (avec les mêmes demandes appliquées à leur code), avant de te proposer la PR du livrable 4. Rien
sur les heures associatives tant que ces points ne sont pas bouclés, comme tu le demandes.
