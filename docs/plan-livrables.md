# Version Python – plan des livrables

Décidé le 26 novembre 2026, à la demande d'Antoine : on garde le cahier des charges de la version PocketBase
(`cahier-des-charges.md`, `cahier-des-charges-heures.md`) et on change d'outils :
**FastAPI** (serveur), **Jinja2 + Bootstrap** (écrans en HTML), **SQLAlchemy + SQLite** (données).
Chaque livrable est **utilisable en production** sur Alwaysdata et distribué sous forme de **zip** qui s'installe dans
n'importe quel environnement Python (Windows, Mac, Linux). Pas de Docker.

| Livrable | Contenu | État |
| --- | --- | --- |
| **1. Socle** | Comptes, connexion, mot de passe oublié ; invitations (familles, autre parent, enseignants) ; inscriptions validées par le bureau ; accord d'un parent pour rejoindre une famille ; validation des enseignants par la direction ; rôles ; familles, classes ; mails (file d'attente) ; journaux ; mise en ligne Alwaysdata ; sauvegardes | **Livré le 26 nov. 2026** (v1.0.1) |
| **2. Informations** | Annonces (école, classe), événements et agenda, vie de classe avec photos (protégées, respect du droit à l'image), réponses « J'ai lu » / « Je participe », cloche des notifications et préférences | **Livré le 27 nov. 2026** (v1.1.0) |
| **3. Documents** | Demandes (par famille ou par enfant, modèle à remplir, validation ou non, données de santé), dépôt depuis le téléphone (photos réduites et redressées), statuts, suivi familles × demandes, relances, rappels automatiques, « Tout imprimer » (PDF), « Tous les fichiers » (ZIP), archive papier ; fiches de santé visibles seulement de l'enseignant de la classe et de la direction | **Livré le 27 nov. 2026** (v1.2.0) |
| 4. Paiements et année | HelloAsso (paiements reconnus, à rattacher, saisie à la main), organisation par année scolaire, passage d'année, exports Excel et PDF, suppression des fiches de santé en fin d'année | À faire |
| 5. Heures associatives | Commissions, événements et tâches, inscriptions, porteurs de projet et responsables, validation, caution, cession des heures, relances (2 par an), bilan pour l'AG, contacter le porteur, écrire aux inscrits — **en convergence avec l'outil heures-asso** (voir plus bas) | À faire |
| 6. Finitions | Mode sortie hors connexion (enseignant), notifications sur le téléphone, interface occitan-français, rattachement par l'enfant (voie de secours), fusion des doublons, mémo par rôle, relecture de sécurité extérieure | À faire |

## Reprise de la version PocketBase

La version PocketBase n'a jamais servi en production (seulement des familles inventées) : **pas de reprise de données**.
Elle reste dans le dossier « apli ecole » comme référence (comportements détaillés, textes, tests de sécurité).

## Convergence avec heures-asso

Antoine et d'autres parents ont commencé de leur côté un outil « heures-asso ». Le livrable 5 doit en tirer parti
plutôt que repartir de zéro. **En attente de l'archive du code d'heures-asso** pour :

1. comparer ses tables et ses écrans avec `cahier-des-charges-heures.md` ;
2. reprendre ce qui est commun (modèle des événements et tâches, écrans déjà validés par les parents) dans le
   paquet `chivalet`, avec les mêmes outils (FastAPI, Jinja2, SQLAlchemy) ;
3. prévoir, si heures-asso a déjà des données réelles, une commande d'import vers l'appli ;
4. laisser de côté la partie Docker (inutile sur Alwaysdata).

## Journal

- 26 nov. 2026 : livrable 1 (socle), 31 tests automatiques, écrans vérifiés dans le navigateur (téléphone et
  ordinateur, thème clair et sombre).
- 26 nov. 2026 : v1.0.1, script d'essai Windows testé sur l'ordinateur de Paul (Python 3.13) ; message clair quand Python manque.
- 27 nov. 2026 : Paul décide de garder l'interface Bootstrap actuelle (l'étape « interface » envisagée est abandonnée).
- 27 nov. 2026 : livrable 2 (informations), v1.1.0 : publications (annonce, événement, vie de classe) pour l'école ou une
  classe, photos réduites et sans métadonnées visibles des seules familles concernées, rappel du droit à l'image à
  l'auteur, « J'ai lu » / « Je participe » avec la liste de qui a répondu, agenda, cloche des notifications (mail selon
  la préférence de chacun), accueil des parents avec « À faire » et « À venir ». 42 tests.
- 30 nov. 2026 : Antoine ajoute la possibilité de demander "Je suis Ok/Dispo" dans les réponses possibles (annulable comme "Je participe"). (TODO à court terme: Rajouter des tests correspondants. TODO dans le futur --> Permettre à celle qui a publier le message de "Sélectionner" une ou plusieurs personnes disponible ce qui les informes et les "verrouille", il ne peuvent plus annuler leur dispo une fois sélectionné.)
- 27 nov. 2026 : livrable 3 (documents), v1.2.0 : demandes (école, classe ou quelques familles ; par famille ou par
  enfant ; à vérifier ou non ; santé ; document à remplir joint ; rappel J-3 ou J-7), dépôt par les familles (PDF ou
  photos, 5 fichiers, photos redressées et réduites) ou par le bureau pour une famille, validation et « À refaire »
  avec motif, suivi avec filtres, relances groupées ou individuelles, rappels automatiques chaque matin à 7 h,
  « Tout imprimer » (un PDF avec page de garde et manquants, bandeau sur chaque document), « Tous les fichiers » (ZIP
  par classe), archive papier avec les arrivées depuis, tableau familles × demandes, documents dans la fiche famille et
  dans « À faire » des parents. Fiches de santé : ni ouvertes ni validées par le bureau, ouvertures enregistrées dans le
  journal, enseignant limité aux élèves de ses classes. 56 tests.
- 11 déc. 2026 : v1.2.1, demandes d'Antoine (issue #3) avant le livrable 4 : tests de « Je suis ok/disponible »,
  téléphone obligatoire, publications mises en forme (éditeur léger, HTML nettoyé par nh3), validation d'un enfant à la
  fois, liens cliquables dans les notifications, documents « un par parent », effacement automatique des fichiers de
  santé des années passées (`docs/fin-d-annee.md`). Demande 6 (niveau des anciens élèves) : proposition en attente de
  choix. 68 tests.
- 12 déc. 2026 : v1.2.2, suite de la demande 3 (commentaire d'Antoine) : titres, couleurs du texte et du fond,
  tableaux, bannières et mode « code HTML » dans l'éditeur des publications ; styles filtrés (liste de propriétés,
  pas d'url()) ; CSP : `style-src-attr 'unsafe-inline'`. Antoine : pas d'heures associatives dans l'appli cette année
  (son outil heures-asso s'en charge) ; au passage d'année, les CM2 deviennent anciens élèves. 70 tests.
- 18 déc. 2026 : v1.3.0, améliorations d'usage demandées après un tour de l'appli : accueil des familles par enfant et par
  priorité (informations très importantes en haut), espace « Se repérer » (guides d'accueil), réponse « Je ne participe
  pas », contacts d'urgence multiples, mot facultatif au dépôt d'un document, document affiché directement dans le suivi,
  statuts de documents en couleurs avec info-bulle (légende fixe au choix dans « Mon compte »), menu et tableau de bord du
  bureau (« À traiter »), pages d'erreur explicites, nom « Ma calandreta » et logo d'heures_asso. Durcissements : retour
  après action limité à l'appli, téléphones vérifiés, mot de santé caché au bureau. 90 tests.
