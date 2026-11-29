# Notice pour la personne qui reprend le code

## Outils

Python 3.10+, FastAPI (serveur web), Pillow (photos), pypdf et fpdf2 (PDF), openpyxl (Excel), Jinja2 (gabarits HTML), Bootstrap 5.3 et Bootstrap Icons (copiés dans
`chivalet/static/vendor`, aucun appel à un autre site), SQLAlchemy 2 (tables), Alembic (évolutions de la base),
SQLite (un seul fichier), Uvicorn (serveur HTTP). Pas de Node, pas de Docker, rien à compiler.

## Organisation du code

Chaque fichier commence par une phrase qui dit à quoi il sert. Les règles (droits, contrôles) sont dans des
**paquets par sujet** ; les pages (`routes/`) ne font qu'appeler ces règles.

| Dossier ou fichier | Rôle |
| --- | --- |
| `chivalet/models/` | Les tables, une partie par livrable : `socle` (comptes, familles, invitations…), `informations`, `documents` (et paiements), `heures`, `telephone` |
| `chivalet/services/` | **Règles et contrôles de droits** du socle : `base` (refus, journal, notifications), `invitations` (et création des comptes), `familles` (accord d'un parent, rattachement par l'enfant, retrait, suppression), `fusion` (doublons), `roles`, `mots_de_passe` |
| `chivalet/informations.py` | Publications : qui publie, qui voit, réponses, droit à l'image (livrable 2) |
| `chivalet/documents/` | Documents (livrable 3) : `suivi` (qui est concerné, statuts), `droits` (qui voit, ouvre, valide ; santé), `demandes` (créer, modifier), `depots` (déposer, valider, relancer, rappels, archive) |
| `chivalet/paiements.py`, `annees.py` | HelloAsso, année en cours et passage d'année (livrable 4) |
| `chivalet/heures/` | Heures associatives (livrable 5) : `roles`, `bilan` (d'un parent, et pour l'AG), `evenements` (commissions, tâches, inscriptions), `declarations` (et validation), `messages` (écrire, relances) |
| `chivalet/import_heures.py` | Reprise des données de heures-asso |
| `chivalet/push.py`, `langues.py` | Notifications sur le téléphone ; traductions en occitan (livrable 6) |
| `chivalet/fichiers.py`, `photos.py`, `exports.py` | Fichiers déposés, photos, « Tous les fichiers » (ZIP) et « Tout imprimer » (PDF) |
| `chivalet/web.py` | Connexion (sessions), protection des formulaires, messages, rendu des pages, formats de date |
| `chivalet/routes/` | Les pages : `public`, `compte`, `parent`, `bureau` et `bureau_familles`, `equipe`, `direction`, `informations`, `documents`, `gestion` (paiements, année, exports), `heures_parents`, `heures_gestion`, `heures_bureau`, `sortie` |
| `chivalet/templates/` | Les écrans (un dossier par espace) ; `base.html` = cadre commun |
| `chivalet/mail.py` | File des mails et travail de fond (mails, notifications, rappels du matin) |
| `chivalet/app.py` | Assemblage : en-têtes de sécurité, pages d'erreur, fichiers statiques |
| `chivalet/__main__.py` | Commandes (`demarrer`, `initialiser`, `sauvegarder`, `importer-heures`…) |
| `chivalet/exemple.py` | Familles inventées pour les essais |
| `tests/` | Tests automatiques (pytest), dont `test_toutes_les_pages.py` qui ouvre toutes les pages de chaque rôle |

Chaque paquet réexporte ses fonctions : on écrit `from .services import Refus` ou `heures.bilan(...)` sans savoir
dans quel sous-fichier elles sont.

**Règle d'écriture d'une page** :

```python
@routeur.post("/familles/{fid}/inviter")
async def inviter_parent(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)                      # vérifie le jeton anti-falsification
    fam = trouver(ctx, Famille, fid)                        # ou page « introuvable »
    retour_si_refus(request, f"/bureau/familles/{fid}")     # où revenir si une règle refuse
    services.creer_invitation(ctx.db, ctx.utilisateur, texte(f, "email", 254), "parent", famille=fam)
    ctx.db.commit()
    return rediriger(f"/bureau/familles/{fid}", "Invitation envoyée.")
```

Si une règle refuse (exception `Refus`), rien n'est enregistré et la personne revient à la page indiquée avec
l'explication : c'est géré une seule fois pour toute l'appli (`app.py`). Les droits sont vérifiés **deux fois** :
par la dépendance de la page (`exige("bureau")`…) et dans la règle.

## Lancer, tester

```
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest httpx2
CHIVALET_DONNEES=donnees-essai .venv/bin/python -m chivalet donnees-exemple
CHIVALET_DONNEES=donnees-essai .venv/bin/python -m chivalet demarrer
.venv/bin/python -m pytest              # 91 tests, environ une minute
```

## Changer une table

1. Modifier le fichier de `chivalet/models/` qui contient la table.
2. `CHIVALET_DONNEES=donnees-essai python -m chivalet nouvelle-migration "ce qui change"` : crée un fichier dans
   `chivalet/migrations/versions/`. Le relire (Alembic devine, il peut se tromper sur les renommages), le renommer
   `0002_...py` en mettant `revision = "0002"`, `down_revision = "0001"`.
3. Les bases (essai et production) sont mises à jour toutes seules au démarrage.

## Sécurité : ce qui est en place

- Mots de passe : scrypt (bibliothèque standard), 10 caractères minimum, refus des plus courants. Même temps de
  réponse que le compte existe ou non.
- Sessions côté serveur (table `sessions`) : cookie `HttpOnly`, `SameSite=Lax`, `Secure` en https ; 30 jours glissants ;
  toutes fermées au changement de mot de passe (sauf l'appareil en cours), à la désactivation du compte, au retrait
  d'une famille.
- Formulaires : jeton anti-falsification (CSRF) + contrôle de l'origine.
- Limitation : 5 échecs de connexion par compte et 30 par adresse en 15 minutes ; invitations et demandes au bureau
  limitées par famille.
- Liens secrets (invitations, mots de passe) : seule leur empreinte SHA-256 est gardée en base ; masqués dans le
  journal des mails en production ; à usage unique.
- En-têtes : politique de contenu stricte (`script-src 'self'`, pas de code dans les pages), `X-Frame-Options`,
  `Referrer-Policy: same-origin`, HSTS en https, pages non mises en cache.
- Gabarits Jinja2 avec échappement automatique (testé avec du code piégé dans un nom).
- Documents déposés : même principe que les photos (adresse `/documents/fichier/<n°>` qui vérifie les droits à chaque
  ouverture) ; règles « santé » dans `documents/droits.py` (`peut_ouvrir`, `peut_traiter`, `ligne_visible`), ouvertures des
  documents de santé notées dans le journal. Rappels automatiques lancés par le travail de fond (`mail.py`).
- HelloAsso : l'adresse de notification contient une clé secrète de 40 caractères (table `parametres`), comparée en
  temps constant ; notifications en double ignorées (n° de commande) ; aucune donnée bancaire reçue ni gardée.
- Exports Excel : un texte qui commence par « = » est écrit comme du texte (pas de formule piégée).
- Photos : jamais servies comme fichiers publics ; l'adresse `/photos/<n°>` vérifie à chaque fois que la personne voit la
  publication. Fichier relu et réenregistré par Pillow (un faux fichier est refusé), nom aléatoire, envoi limité à 150 Mo.
- Règles reprises de la relecture de la version PocketBase (17 et 23 nov. 2026) : comptes seulement sur invitation ;
  personne ne change ses propres rôles ; seule la direction donne la direction ; rôle enseignant et classes validés
  par la direction ; arrivée dans une famille déjà inscrite acceptée par un parent ; le nom affiché et le nom de
  famille ne sont changés que par le bureau ; un parent ne place pas son enfant dans une classe.
- Journal des actions sensibles (table `journal`), visible du bureau et de la direction.

- Livrable 6 : voir `docs/relecture-securite.md` (mode sortie, notifications, rattachement par l'enfant, fusion,
  langue), écrit pour la relecture extérieure.

Limite connue (comme dans la version PocketBase) : quand le bureau crée une famille sans compte puis invite une
adresse, le premier inscrit entre directement (il n'y a personne à qui demander).

## Différences avec la version PocketBase

- Identifiants numériques (1, 2, 3…) au lieu de codes aléatoires : sans effet sur la sécurité, chaque page vérifie
  les droits.
- Le parent ne peut plus changer son nom affiché lui-même (c'était déjà le cas depuis le 17 nov.) : bureau seulement.
- Plus d'interface d'administration technique (celle de PocketBase) : tout se fait dans l'appli ou en ligne de commande.
- Le compte « administrateur » n'existe plus : les premiers comptes bureau et direction se créent en ligne de commande.

## Traduire en occitan

Dans un gabarit, écrire `{{ t("Texte en français") }}`, puis ajouter la ligne `"Texte en français": "Tèxte en occitan",`
dans `chivalet/langues.py`. Sans traduction, le français s'affiche. Attention : ne jamais appeler une variable `t`
dans un gabarit (`{% for t in ... %}`), cela cacherait la fonction.
