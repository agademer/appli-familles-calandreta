# Appli Chivalet – version Python (livrables 1 à 3)

L'appli des familles de la Calandreta Dau Chivalet, réécrite en Python (FastAPI, Jinja2 + Bootstrap, SQLAlchemy + SQLite).
Elle reprend le cahier des charges de la version PocketBase. Elle contient le **socle** (livrable 1 : comptes, familles,
classes, rôles, invitations et validations) les **informations** (livrable 2 : annonces, événements, agenda, vie de
classe avec photos, réponses des familles, cloche des notifications) et les **documents** (livrable 3 : demandes,
dépôts, validation, fiches de santé, suivi, relances, impression et ZIP). Il est prêt à être mis en ligne sur Alwaysdata. Le reste arrive par livrables
(voir `docs/plan-livrables.md`).

## Essayer sur un ordinateur (familles inventées)

Il faut Python 3.10 ou plus récent (https://www.python.org ; sous Windows, cocher « Add python.exe to PATH »).

- **Windows** : double-cliquer sur `lancer-essai-windows.bat`.
- **Mac ou Linux** : lancer `./lancer-essai.sh` dans un terminal.

La première fois, le script crée un environnement Python (`.venv`), installe ce qu'il faut et remplit une base d'essai
(`donnees-essai/`). Le navigateur s'ouvre ensuite sur http://127.0.0.1:8000.

Comptes d'essai (mot de passe pour tous : **essai-chivalet**) :

| Compte | Rôle |
| --- | --- |
| claire.martin@exemple.fr | Parent (Lina en GS-CP, Tom en PS-MS) |
| sofia.roux@exemple.fr | Parent et bureau (présidente) |
| karim.benali@exemple.fr | Parent et bureau (trésorier) |
| ana.garcia@exemple.fr | Parent |
| lucia.lopez@exemple.fr | Parent (Inès attend sa classe) |
| mirelha@exemple.fr | Direction |
| joan@exemple.fr | Enseignant, classe GS-CP |
| marie@exemple.fr | Enseignante, classe CE1-CE2 |

Les mails ne partent pas sur un ordinateur d'essai : on les lit dans l'espace bureau, menu Équipe, lien « Mails envoyés »
(liens d'invitation compris). Pour repartir de zéro, supprimer le dossier `donnees-essai`.

## À la main, dans n'importe quel environnement Python

```
python -m venv .venv
.venv/bin/pip install -r requirements.txt        (Windows : .venv\Scripts\pip ...)
.venv/bin/python -m chivalet initialiser          crée la base et le premier compte du bureau
.venv/bin/python -m chivalet demarrer             lance l'appli
```

Autres commandes : `python -m chivalet --help` (sauvegarder, verifier, creer-compte, donnees-exemple…).
Le dossier de données est `donnees/` à côté de l'appli, ou celui indiqué par la variable `CHIVALET_DONNEES`.
On peut aussi installer l'appli comme un paquet : `pip install appli-chivalet-1.2.0.zip`, puis commande `chivalet`.

## Ce que fait ce livrable

- **Connexion** par mail et mot de passe, « mot de passe oublié » par mail, blocage après 5 essais ratés en 15 minutes.
- **Comptes uniquement sur invitation** (lien personnel valable 30 jours, une seule fois) :
  - le bureau invite des familles (une ou des dizaines d'un coup) ; le parent crée son compte et déclare ses enfants ;
  - le bureau choisit la classe de chaque enfant (« Inscriptions ») ; la famille est prévenue ;
  - un parent invite l'autre parent, qui entre directement dans la famille ;
  - si le bureau invite quelqu'un dans une famille qui a déjà un parent, **un parent de la famille doit accepter** ;
    s'il refuse, le bureau et la direction sont prévenus ; sans réponse au bout d'une semaine, le bureau peut relancer ;
  - le bureau invite les enseignants ; **la direction valide** leur accès à la classe.
- **Rôles** (bureau, direction, enseignant) depuis l'onglet Équipe : personne ne change ses propres rôles, seule la
  direction donne le rôle direction, un rôle enseignant ou une classe donnés par le bureau attendent la direction,
  la direction est prévenue de chaque changement.
- **Familles** (bureau) : recherche, filtre par classe, fiche famille (enfants, parents, contact d'urgence, droit à l'image),
  doublons signalés (même prénom et même date de naissance), retrait d'un parent, suppression définitive (RGPD).
- **Espace parent** : accueil, « Ma famille » (contact d'urgence, droit à l'image, inviter l'autre parent,
  demander une modification au bureau), « Mon compte ».
- **Espace enseignant** : ses classes, avec les parents à appeler, le contact d'urgence et le droit à l'image.
- **Mails** envoyés par une file d'attente (réessais automatiques), journal des mails pour le bureau,
  **journal des actions sensibles** pour le bureau et la direction.
- Thème clair et sombre aux couleurs de la charte, utilisable sur téléphone, installable comme une appli.

## Livrable 2 : les informations

- **Publier** (bureau et direction pour l'école ou une classe, enseignants pour leurs classes) : annonce, événement daté
  (heure, lieu) ou nouvelle de la classe, avec jusqu'à 10 photos. Les familles concernées sont prévenues (cloche, et mail
  selon leur choix dans « Mon compte »).
- **Photos** réduites, redressées, sans informations cachées (lieu de prise de vue…), visibles seulement des familles
  concernées. L'auteur voit la liste des élèves dont la famille refuse les photos ou n'a pas répondu.
- **Réponses** « J'ai lu » ou « Je participe » ; l'auteur, le bureau et la direction voient qui a répondu et qui ne l'a pas fait.
- **Agenda** des événements à venir (et passés), **accueil des parents** avec « À faire » (réponses attendues), « À venir »
  et les dernières nouvelles, **cloche** des notifications.
- Les destinataires d'une publication ne changent plus après coup (supprimer et republier au besoin).

## Livrable 3 : les documents

- **Demander un document** (bureau et direction : toute l'école, une classe ou quelques familles ; enseignants : leurs
  classes) : un par famille ou un par enfant, à vérifier ou non, avec un document à remplir joint, un rappel automatique
  3 ou 7 jours avant la date limite, et la case **« Contient des données de santé »**.
- **Déposer** : la famille envoie un PDF ou des photos (5 fichiers au plus, par exemple recto et verso) depuis « À faire »
  ou « Documents » ; les photos sont redressées et réduites. Le bureau peut déposer pour une famille sans appli.
- **Suivre** : par demande (validés, à vérifier, manquants, filtres), **Valider** ou **À refaire** avec un motif envoyé à
  la famille, **Relancer** tout le monde ou une famille ; **tableau familles × demandes** ; documents dans la fiche famille.
- **Imprimer et archiver** : « Tout imprimer » donne un seul PDF (page de garde avec les manquants, puis chaque document
  avec un bandeau nom, classe, date), « Tous les fichiers » un ZIP rangé par classe, « Marquer comme archivé sur papier »
  signale ensuite les documents arrivés après.
- **Santé** : seuls l'enseignant de la classe (pour ses élèves) et la direction ouvrent et valident ces documents ; le
  bureau voit seulement s'ils sont rendus ; chaque ouverture est notée dans le journal.

Rappels automatiques : ils partent chaque matin à partir de 7 h tant que l'appli tourne (aucune tâche planifiée à régler).

## Version 1.2.1 : demandes d'Antoine (issue #3)

- **« Je suis ok/disponible »** (ajout d'Antoine) : couvert par des tests.
- **Téléphone obligatoire** à l'inscription (vérifié dans le formulaire et sur le serveur) ; un compte déjà créé sans
  numéro voit un rappel jusqu'à ce qu'il l'ajoute.
- **Publications mises en forme** : gras, italique, souligné, listes, liens, avec un petit éditeur ; le HTML est
  nettoyé sur le serveur (nh3, liste blanche) à l'enregistrement et à l'affichage.
- **Inscriptions à valider** : un bouton « Valider » par enfant, en plus de « Valider toutes les classes choisies ».
- **Notifications** : les adresses web sont cliquables (nouvel onglet).
- **Documents par parent** : « un par famille », « un par enfant » ou « un par parent » (fiche d'adhésion…).
- **Fin d'année** : les fichiers de santé des années passées sont effacés automatiquement à partir du 1er août ; ce
  qui est effacé et ce qui reste est décrit dans `docs/fin-d-annee.md`.

## Version 1.2.2 : couleurs, tableaux et titres dans les publications

Suite de la demande 3 (commentaire d'Antoine sur l'issue #3) :
- l'éditeur propose aussi les titres (titre, sous-titre, petit titre), la couleur du texte et du fond, un tableau, une
  **bannière** (texte important sur fond de couleur, coins arrondis), « effacer la mise en forme », et un mode
  **code HTML** pour coller une mise en forme toute faite ;
- tout se fait sans toucher au code : **palettes courtes** de couleurs bien lisibles (texte, surlignage) et, quand le
  curseur est dans un tableau ou une bannière, des boutons pour la **couleur de fond** de la case (ou de toute la
  bannière) et pour **ajouter ou retirer une ligne ou une colonne** ;
- le nettoyeur garde en plus `h1`–`h6`, `table` et ses parties, `span`, `hr`, `colspan`/`rowspan` et l'attribut
  `style`, limité à une liste de propriétés (couleurs, alignement, largeur, bordures, coins arrondis, gras, italique) ;
  une déclaration qui pourrait charger quelque chose (`url(`, `expression`, `@import`…) est retirée ;
- la politique de sécurité du navigateur (CSP) autorise les attributs `style` (`style-src-attr 'unsafe-inline'`) ;
  les feuilles de style et les scripts restent limités au site.

## Version 1.3.0 : « Ma calandreta », accueil par enfant, « Se repérer », menu bureau

L'appli s'affiche maintenant sous le nom **Ma calandreta** (réglage `CHIVALET_NOM` pour le changer) avec le logo de
l'outil heures_asso : la mascotte et le logotype « Calandreta Dau Chivalet ».

- **Accueil des familles par enfant.** Une partie par enfant (documents obligatoires, réponses attendues, événements de sa
  classe) puis une partie « Pour toute la famille et l'école ». Avec plusieurs enfants, des raccourcis en haut
  (« Lina », « Tom », « Toute la famille ») mènent à chaque partie et s'arrêtent sous la barre du haut.
- **Informations très importantes.** Case « Information très importante » à la publication : elle passe en haut de
  l'accueil des familles concernées, avant tout le reste, jusqu'à la réponse demandée (ou 30 jours).
- **« Je ne participe pas ».** Une famille peut répondre non (« Je ne suis pas disponible » pour un « ok/disponible »), ou
  changer d'avis. L'auteur voit trois listes : participent, ne participent pas, pas encore répondu.
- **Se repérer.** Espace de guides et documents d'accueil (livret, plan, règlement…), rangés par rubrique, pour toute
  l'école ou une classe. Le bureau et la direction les ajoutent et les retirent ; les enseignants ajoutent pour leurs
  classes ; les familles voient ceux de l'école et de la classe de leurs enfants.
- **Contacts d'urgence multiples.** Plusieurs contacts par famille (nom, lien, téléphone, 6 au plus), modifiables par la
  famille et par le bureau, visibles des enseignants de la classe avec un lien pour appeler. L'ancien champ texte unique est
  repris automatiquement par la migration.
- **Documents.** Un mot facultatif au dépôt (jamais lisible par le bureau sur un document de santé) ; aperçu des fichiers
  déposés pour la famille et, pour l'équipe, le document s'affiche directement dans le suivi (déplié quand il est « à
  vérifier »). Un bandeau « Voir le suivi » apparaît quand le bureau ouvre une demande depuis l'espace parent.
- **Statuts de documents.** Une couleur par statut ; l'explication apparaît au survol, au toucher ou au clavier. Chacun peut
  réafficher la légende en permanence dans « Mon compte ».
- **Bureau.** Menu visible (Familles, Inscriptions, Documents, Novèlas, Se repérer, Équipe, « Plus »), tableau de bord
  organisé autour d'une liste « À traiter », pages d'erreur qui disent quoi faire.
- **Sécurité.** Le retour après une action ne peut plus renvoyer hors de l'appli (`//`, `\`, adresses complètes refusés) ;
  téléphones vérifiés ; objet des mails sur une seule ligne ; seuls les fichiers déposés peuvent s'afficher dans un cadre
  de l'appli (aperçu).
- **Migrations** `0004` (importance, réponses « non », commentaire de dépôt, guides, contacts d'urgence) et `0005`
  (réglage de la légende), appliquées toutes seules au démarrage.

## Sécurité, en bref

Contrôles faits par le serveur (pas seulement par les écrans) ; mots de passe chiffrés (scrypt) ; sessions côté serveur
(déconnexion réelle, fermées au changement de mot de passe ou à la désactivation du compte) ; jeton anti-falsification
sur chaque formulaire ; politique de contenu stricte (aucun script ni style externe, aucun code dans les pages) ;
liens secrets jamais gardés en base (seulement leur empreinte) et masqués dans le journal des mails en production.
Détails et tests : `docs/notice-developpeur.md`.

## Dossiers

| Dossier ou fichier | Contenu |
| --- | --- |
| `chivalet/` | L'appli : `models.py` (tables), `services.py` (règles et contrôles), `informations.py`, `documents.py`, `reperes.py` (règles par domaine), `routes/` (pages), `templates/` (écrans), `static/` (styles, icônes, polices, Bootstrap) |
| `chivalet/migrations/` | Évolutions de la base (Alembic), appliquées toutes seules au démarrage |
| `tests/` | Tests automatiques : `python -m pytest` |
| `docs/` | Plan des livrables, mise en ligne sur Alwaysdata, notice développeur |
| `exemple.env` | Modèle des réglages (mail, adresse publique) à copier en `.env` dans le dossier de données |
| `requirements.txt` | Versions exactes testées des bibliothèques |
