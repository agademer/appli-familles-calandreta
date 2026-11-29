# Appli Chivalet – version Python (livrables 1 à 6)

L'appli des familles de la Calandreta Dau Chivalet, réécrite en Python (FastAPI, Jinja2 + Bootstrap, SQLAlchemy + SQLite).
Elle reprend le cahier des charges de la version PocketBase. Elle contient le **socle** (livrable 1 : comptes, familles,
classes, rôles, invitations et validations) les **informations** (livrable 2 : annonces, événements, agenda, vie de
classe avec photos, réponses des familles, cloche des notifications) et les **documents** (livrable 3 : demandes,
dépôts, validation, fiches de santé, suivi, relances, impression et ZIP) et les **paiements et l'année** (livrable 4 :
HelloAsso, passage d'année, exports Excel). Il est prêt à être mis en ligne sur Alwaysdata. Le reste arrive par livrables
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
On peut aussi installer l'appli comme un paquet : `pip install appli-chivalet-1.5.1.zip`, puis commande `chivalet`.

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

## Livrable 4 : paiements, année, exports

- **Paiements HelloAsso** (bureau) : « Demander un paiement » avec le montant et le lien du formulaire HelloAsso ; les
  familles ont un bouton « Payer sur HelloAsso ». Une fois l'adresse de notification collée dans HelloAsso (Mon compte →
  Intégrations et API → « Mon URL de callback », adresse donnée dans Familhas → Paiements HelloAsso), chaque paiement
  est reconnu tout seul (mail du payeur + formulaire). Sinon il arrive dans « Paiements à rattacher ». Chèques et
  espèces : « Marquer comme payée ». La direction et les enseignants ne voient pas les paiements.
- **Année scolaire** : Familhas → Année et passage d'année. L'appli propose le niveau suivant de chaque enfant ; le
  bureau corrige (redoublement, départ) et valide en tapant la nouvelle année. Les enfants changent de classe quand une
  seule classe accueille leur niveau (sinon : « Inscriptions à valider »). Les fichiers de santé de l'année terminée
  sont supprimés (l'appli rappelle de les imprimer avant).
- **Exports Excel** : familles (enfants, classes, parents, contacts, droit à l'image), chaque demande (statuts), paiements.

## Livrable 5 : heures associatives (onglet « Oras »)

Construit en convergence avec l'outil **heures-asso** d'Antoine (commissions et catégories, heures à faire et
catégories à couvrir chaque année, préparation / participation, validation par les référents) et avec le cahier des
charges des heures (tâches avec places, inscriptions, porteurs de projet, cession des heures, forfaits, cautions,
relances, bilan pour l'AG).

- **Parents** : jauge des heures (validées, en attente, catégories à couvrir), événements à venir avec leurs tâches,
  « Je m'inscris » (noms des inscrits visibles), « Déclarer mes heures » après l'événement (ou pour un travail en
  commission), heures données à un autre parent, « Corriger et renvoyer » après un refus, rejoindre une commission,
  poser une question au porteur ou au responsable.
- **Porteurs de projet et responsables de commission** : chacun a son espace, dans le choix d'espace en haut
  (« Espace commission », « Espace porteur »). L'espace commission montre les événements et les heures de SA
  commission, avec ses membres ; l'espace porteur montre SES projets et les heures déclarées dessus. Créer un
  événement (les responsables, dans leur commission), tâches avec horaires et places, présents cochés (heures validées
  d'un coup), validation ou refus avec motif, « Écrire aux inscrits » ou aux membres. **Personne ne valide ses propres
  heures.** Le bureau nomme les responsables depuis la fiche de la personne (Équipe), où tous ses rôles sont visibles.
- **Bureau** (menu Oras) : tableau de tous les parents avec filtres, fiche d'un parent (forfait, heures dues
  particulières, heures ajoutées ou retirées avec motif), commissions et responsables, cautions, réglages de l'année
  (heures dues, catégories, commissions comptées ou non, relances), bilan pour l'AG sans aucun nom (imprimable),
  export Excel.
- **Automatique** : rappel la veille aux inscrits ; relance des parents pas à jour le 1er février et le 1er mai.
- **Reprise de heures-asso** : `python -m chivalet importer-heures chemin/vers/seeds` (ou le fichier `.db` de
  heures-asso). Commissions, années, événements, responsables et heures sont repris ; les personnes sont reconnues par
  leur mail (celles sans compte sont listées : invitez-les puis relancez, rien n'est doublé).

## Livrable 6 : finitions

- **Mode sortie** (enseignants, direction : menu « Sortie ») : la liste de la classe avec l'autorisation de sortie de
  chaque élève, les téléphones des parents, le contact d'urgence et le droit à l'image ; présents à cocher.
  « Garder sur le téléphone » : la liste reste lisible **sans réseau** toute la journée. Aucune donnée de santé.
  La copie s'efface le lendemain et à la déconnexion.
- **Notifications sur le téléphone** : Mon compte → « Activer sur ce téléphone » ; chacun choisit mail, téléphone,
  les deux, ou seulement la cloche. Sans téléphone activé, le mail part quand même. Sur iPhone, il faut d'abord
  ajouter l'appli à l'écran d'accueil. Fonctionne seulement en https (donc sur le vrai serveur).
- **Rattachement par l'enfant** (voie de secours du deuxième parent) : à l'inscription, « L'autre parent a déjà
  inscrit nos enfants » + prénom et date de naissance d'un enfant ; un parent de la famille confirme. Si rien ne
  correspond, le bureau est prévenu (sans que la personne le sache, pour ne rien dévoiler).
- **Doublons** : fiche famille → « Réunir une fiche en double avec celle-ci » (bureau).
- **Occitan** : Mon compte → Langue, ou le lien en bas de la page de connexion. Première version : menu, statuts,
  accueil des parents, connexion, compte, heures. **Traductions à faire relire** (fichier `chivalet/langues.py`).
- **Mémo par rôle** : bouton « ? » en haut de chaque page (imprimable).
- **Relecture de sécurité extérieure** : fiche pour le relecteur dans `docs/relecture-securite.md`.

## Sécurité, en bref

Contrôles faits par le serveur (pas seulement par les écrans) ; mots de passe chiffrés (scrypt) ; sessions côté serveur
(déconnexion réelle, fermées au changement de mot de passe ou à la désactivation du compte) ; jeton anti-falsification
sur chaque formulaire ; politique de contenu stricte (aucun script ni style externe, aucun code dans les pages) ;
liens secrets jamais gardés en base (seulement leur empreinte) et masqués dans le journal des mails en production.
Détails et tests : `docs/notice-developpeur.md`.

## Dossiers

| Dossier ou fichier | Contenu |
| --- | --- |
| `chivalet/` | L'appli : `models/` (tables), `services/`, `documents/`, `heures/` (règles et contrôles), `routes/` (pages), `templates/` (écrans), `static/` (styles, icônes, polices, Bootstrap) |
| `chivalet/migrations/` | Évolutions de la base (Alembic), appliquées toutes seules au démarrage |
| `tests/` | Tests automatiques : `python -m pytest` |
| `docs/` | Plan des livrables, mise en ligne sur Alwaysdata, notice développeur |
| `exemple.env` | Modèle des réglages (mail, adresse publique) à copier en `.env` dans le dossier de données |
| `requirements.txt` | Versions exactes testées des bibliothèques |
