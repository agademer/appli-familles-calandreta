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
| **4. Paiements et année** | HelloAsso (paiements reconnus, à rattacher, saisie à la main), organisation par année scolaire, passage d'année, exports Excel et PDF, suppression des fiches de santé en fin d'année | **Livré le 27 nov. 2026** (v1.3.0) |
| **5. Heures associatives** | Commissions, événements et tâches, inscriptions, porteurs de projet et responsables, validation, caution, cession des heures, relances (2 par an), bilan pour l'AG, contacter le porteur, écrire aux inscrits — **en convergence avec l'outil heures-asso** (voir plus bas) | **Livré le 27 nov. 2026** (v1.4.0) |
| **6. Finitions** | Mode sortie hors connexion (enseignant), notifications sur le téléphone, interface occitan-français, rattachement par l'enfant (voie de secours), fusion des doublons, mémo par rôle, relecture de sécurité extérieure | **Livré le 27 nov. 2026** (v1.5.0) ; restent la relecture extérieure et la relecture des traductions |

## Reprise de la version PocketBase

La version PocketBase n'a jamais servi en production (seulement des familles inventées) : **pas de reprise de données**.
Elle reste dans le dossier « apli ecole » comme référence (comportements détaillés, textes, tests de sécurité).

## Convergence avec heures-asso

Antoine et d'autres parents ont commencé de leur côté un outil « heures-asso » (FastAPI, connexion par code reçu par
mail). Son code a été étudié le 27 nov. 2026. Le livrable 5 en reprend :

- **de heures-asso** : les commissions et leur catégorie (Lucratif, Culturel, Vie de l'école ; les 12 commissions
  réelles servent de données d'exemple), les heures à faire et les catégories à couvrir **par année**, l'option
  « l'événement ne compte pas d'heures » (ex. CA : la présence compte pour la catégorie), la séparation
  **préparation / participation**, la validation par les référents de la commission et l'organisateur, les présents
  notés en une fois, « Corriger et renvoyer » après un refus ;
- **du cahier des charges** : les tâches avec horaires et places, les inscriptions et les noms des inscrits, le porteur
  de projet, la cession des heures à un autre parent, les forfaits, les cautions, les relances de février et mai, le
  bilan anonyme pour l'AG, « Contacter le porteur » et « Écrire aux inscrits ».

Laissé de côté : la connexion par code (l'appli a déjà ses comptes) et Docker (inutile sur Alwaysdata).
Validation : le bureau, les responsables de la commission et les porteurs de l'événement ; personne ne valide ses
propres heures. **Reprise des données** : commande `importer-heures` (dossier `seeds` ou base SQLite de heures-asso).

## Journal

- 26 nov. 2026 : livrable 1 (socle), 31 tests automatiques, écrans vérifiés dans le navigateur (téléphone et
  ordinateur, thème clair et sombre).
- 26 nov. 2026 : v1.0.1, script d'essai Windows testé sur l'ordinateur de Paul (Python 3.13) ; message clair quand Python manque.
- 27 nov. 2026 : Paul décide de garder l'interface Bootstrap actuelle (l'étape « interface » envisagée est abandonnée).
- 27 nov. 2026 : livrable 2 (informations), v1.1.0 : publications (annonce, événement, vie de classe) pour l'école ou une
  classe, photos réduites et sans métadonnées visibles des seules familles concernées, rappel du droit à l'image à
  l'auteur, « J'ai lu » / « Je participe » avec la liste de qui a répondu, agenda, cloche des notifications (mail selon
  la préférence de chacun), accueil des parents avec « À faire » et « À venir ». 42 tests.
- 27 nov. 2026 : livrable 3 (documents), v1.2.0 : demandes (école, classe ou quelques familles ; par famille ou par
  enfant ; à vérifier ou non ; santé ; document à remplir joint ; rappel J-3 ou J-7), dépôt par les familles (PDF ou
  photos, 5 fichiers, photos redressées et réduites) ou par le bureau pour une famille, validation et « À refaire »
  avec motif, suivi avec filtres, relances groupées ou individuelles, rappels automatiques chaque matin à 7 h,
  « Tout imprimer » (un PDF avec page de garde et manquants, bandeau sur chaque document), « Tous les fichiers » (ZIP
  par classe), archive papier avec les arrivées depuis, tableau familles × demandes, documents dans la fiche famille et
  dans « À faire » des parents. Fiches de santé : ni ouvertes ni validées par le bureau, ouvertures enregistrées dans le
  journal, enseignant limité aux élèves de ses classes. 56 tests.
- 27 nov. 2026 : livrable 4 (paiements et année), v1.3.0 : demandes de paiement (bureau seulement ; montant et lien
  du formulaire HelloAsso), bouton « Payer sur HelloAsso » pour les familles, notification HelloAsso à une adresse secrète
  (« Mon URL de callback »), paiement rattaché tout seul par le mail du payeur et le formulaire, sinon « Paiements à
  rattacher », chèque ou espèces notés à la main ; paiements invisibles pour la direction et les enseignants ; année
  scolaire en cours et passage d'année (niveaux proposés, redoublements, départs, classes, suppression des fichiers de
  santé, rappel de les imprimer avant) ; exports Excel (familles, chaque demande, paiements). 63 tests.
- 27 nov. 2026 : livrable 5 (heures associatives), v1.4.0, en convergence avec heures-asso : onglet « Oras » des
  parents (jauge, catégories à couvrir, événements et tâches, inscriptions, déclarations préparation / participation,
  cession, corriger et renvoyer, commissions, questions au porteur), « Événements et validations » pour les porteurs et
  responsables (tâches, présents, validation, écrire aux inscrits), menu Oras du bureau (tableau des parents, fiche,
  forfaits et ajustements, commissions, cautions, réglages de l'année, bilan AG imprimable sans noms, export Excel),
  rappel la veille, relances du 1er février et du 1er mai, commande `importer-heures`. 74 tests.
- 27 nov. 2026 : livrable 6 (finitions), v1.5.0 : mode sortie (liste de classe avec autorisations, parents, urgence,
  droit à l'image, présents ; copie du jour sur le téléphone, lisible sans réseau, effacée le lendemain et à la
  déconnexion ; aucune donnée de santé), notifications sur le téléphone (Web Push chiffré, clé VAPID propre à l'appli,
  choix mail / téléphone / les deux / cloche, mail de secours sans téléphone activé, envoi limité aux services des
  navigateurs), rattachement du deuxième parent par l'enfant (sans dévoiler si l'enfant existe ; 3 essais par jour),
  fusion de deux fiches famille, interface en occitan (première version, à faire relire), mémo par rôle, fiche pour la
  relecture de sécurité extérieure (`relecture-securite.md`). 86 tests.
- 27 nov. 2026 : v1.5.1, rangement du code demandé par Paul, sans rien changer à l'appli : règles découpées par sujet
  (`services/`, `documents/`, `heures/`, `models/`), pages des heures et du bureau en plusieurs fichiers, aucun fichier
  de plus de 310 lignes (avant : jusqu'à 780), longues fonctions découpées en étapes nommées, refus des règles traités une seule fois pour
  toute l'appli (`retour_si_refus`), test qui ouvre toutes les pages de chaque rôle. 91 tests. Prochaine étape :
  l'habillage « vraie appli » (onglets en bas, cartes, panneaux, charte), sans toucher au moteur.
- 27 nov. 2026 : v1.5.2, sur l'interface d'origine : espaces Commission et Porteur dans le choix d'espace, chacun avec
  son contenu (événements et heures de sa commission / de ses projets), page « Heures à valider », page « Mes
  commissions », rôles d'heures visibles et réglables sur la fiche d'une personne, personne ne se nomme lui-même
  responsable, heures à valider sur le tableau de bord du bureau. 93 tests. L'habillage « vraie appli » (1.6) est
  gardé de côté : l'ergonomie sera revue à la fin, une fois les services testés, avec Chloé.

## Ce qu'il reste avant d'ouvrir aux familles

1. Relecture de sécurité par un développeur extérieur (fiche `relecture-securite.md`).
2. Relecture des traductions occitanes par l'équipe de la Calandreta (`chivalet/langues.py`).
3. Mise en ligne sur Alwaysdata (`mise-en-ligne-alwaysdata.md`), puis essai des notifications sur un vrai téléphone
   (Android et iPhone) et d'un paiement HelloAsso à 1 €.
4. Reprise des données de heures-asso (`importer-heures`) après l'invitation des parents.
