# Relecture de sécurité extérieure – fiche pour la personne qui relit

Version 1.5.1, 27 nov. 2026. L'appli a été écrite et relue par la même personne (Paul, avec Claude) : il faut un
regard extérieur **avant d'ouvrir l'appli aux familles**. Cette fiche dit quoi regarder en priorité. Comptez une
journée pour un développeur web habitué à Python.

## Ce qu'il faut savoir en deux minutes

- Python 3.11+ : FastAPI, Jinja2 (rendu côté serveur), SQLAlchemy + SQLite, Alembic. Pas de framework JavaScript :
  quelques scripts dans `chivalet/static/js/`.
- Données sensibles : **fiches sanitaires d'enfants** (données de santé), coordonnées des familles, droit à l'image,
  paiements (sans données bancaires).
- Hébergement prévu : Alwaysdata (programme utilisateur derrière leur proxy https), un seul processus.
- Les règles de droits sont dans `services/`, `documents/` (surtout `droits.py`), `informations.py`, `heures/` ; les pages
  (`routes/*.py`) appellent ces fonctions. Les droits sont vérifiés **deux fois** : dépendance de la page
  (`exige(...)`) et fonction métier (qui lève `Refus`, attrapée une seule fois dans `app.py` : rien n'est
  enregistré, retour à la page prévue par `retour_si_refus`).
- 91 tests (dont un qui ouvre toutes les pages de chaque rôle) : `python -m pytest` (une minute). Les tests de droits sont nommés d'après ce qu'ils empêchent.

Installer et essayer : `README.md` (familles inventées : `python -m chivalet donnees-exemple`, mot de passe
`essai-chivalet` pour tous les comptes).

## Priorité 1 : données de santé

- Qui peut ouvrir un document de santé : `documents.peut_ouvrir`, `peut_traiter`, `ligne_visible`. Attendu :
  la direction (tout), l'enseignant (seulement ses élèves, classes validées par la direction), la famille (les siens).
  **Le bureau ne doit jamais pouvoir les ouvrir**, ni par la page, ni par « Tous les fichiers » (ZIP), « Tout imprimer »
  (PDF), l'export Excel, la fusion de familles ou le mode sortie.
- Peut-on devenir enseignant ou direction sans la direction ? (`changer_roles`, `valider_enseignant`, invitations
  enseignant, `DemandeEnseignant`, `EnseignantClasse.en_attente`).
- Peut-on rejoindre une famille sans l'accord d'un parent de cette famille ? (invitation « parent » du bureau,
  `repondre_accueil`, **nouveau** : `demander_rattachement`, **nouveau** : `fusionner_familles`).
- La case « santé » d'une demande ne peut être changée que par la direction.
- Passage d'année : suppression des fichiers de santé (`annees.effacer`), vérifier qu'il ne reste rien sur le disque.

## Priorité 2 : comptes et sessions

- Connexion, limitation des essais (`web.py`, `routes/public.py`), mot de passe oublié (jeton à usage unique, empreinte
  seulement), invitations (empreinte seulement), sessions côté serveur (`SessionConnexion`).
- CSRF : jeton par session ou cookie anonyme + contrôle de `Origin` (`web.formulaire`). Les requêtes `fetch` de
  `push.js` passent aussi par `formulaire()`.
- En-têtes (`app.py`) : CSP stricte, `frame-ancestors 'none'`, HSTS en https, `no-store` par défaut.
- Déconnexion : `Clear-Site-Data: "storage"` (efface la copie du mode sortie et le travailleur hors connexion).

## Priorité 3 : ajouts du livrable 6 (les plus récents, donc les moins éprouvés)

| Ajout | Ce qu'il faut vérifier |
| --- | --- |
| **Mode sortie** (`routes/sortie.py`, `static/js/sortie.js`, `static/js/sw.js`) | Seuls l'enseignant (ses classes) et la direction ; aucune donnée de santé dans la liste ; données insérées dans la page en JSON avec « < » échappé ; `/hors-ligne` et `/sw.js` ne contiennent aucune donnée ; le travailleur ne met en cache que des fichiers statiques. La copie dans le téléphone (localStorage) s'efface le lendemain et à la déconnexion : c'est un risque accepté (téléphone perdu le jour d'une sortie). |
| **Notifications sur le téléphone** (`push.py`, `routes/compte.py`, `static/js/push.js`) | Le serveur n'envoie qu'aux services d'envoi des navigateurs (`SERVICES_PUSH`, contre la falsification de requêtes vers des machines internes) ; un compte ne peut désabonner que ses propres appareils ; 5 appareils au plus ; clé VAPID privée dans `donnees/vapid-prive.pem` (droits 600) ; contenu chiffré (RFC 8291). |
| **Rattachement par l'enfant** (`services.demander_rattachement`) | Même réponse que l'enfant existe ou non (pas d'énumération des enfants inscrits) ; 3 demandes par jour et par compte ; un parent de la famille doit accepter ; sinon le bureau est prévenu mais **ne peut pas accepter à sa place**. |
| **Fusion de deux familles** (`services.fusionner_familles`) | Bureau seulement, confirmation par le nom ; tout est déplacé (enfants, dépôts, réponses, paiements, cautions, demandes « quelques familles ») ; en cas de désaccord sur le droit à l'image, le refus l'emporte. |
| **Langue** (`langues.py`, `/langue/<code>`) | Redirection seulement vers une adresse de l'appli (`//` et `/\` refusés). |

## Priorité 4 : le reste

- Fichiers déposés et photos : Pillow / pypdf, noms aléatoires, servis par des routes qui vérifient les droits.
- HelloAsso : clé secrète dans l'adresse de notification (comparée en temps constant), doublons ignorés.
- Exports Excel : formules neutralisées.
- Heures associatives : personne ne valide ses propres heures (`heures.peut_valider`, `traiter`, `noter_presents`).
- Messages groupés : 5 par jour ; questions aux porteurs : 5 par heure.

## Ce que l'appli ne fait pas (choix assumés)

- Pas de double authentification pour l'instant (proposée pour le bureau et la direction si la relecture le juge utile).
- Pas d'antivirus sur les fichiers déposés : ils sont relus et réenregistrés (images) ou analysés (PDF), jamais exécutés.
- SQLite et un seul processus : suffisant pour une école ; sauvegardes quotidiennes (`python -m chivalet sauvegarder`).

## Retour attendu

Une liste : problème, gravité (critique, importante, moyenne, faible), comment le reproduire. Les corrections seront
faites et testées, puis la liste ajoutée en bas de ce document.
