# Mettre l'appli en ligne sur Alwaysdata

Pour la personne qui installe l'appli (une fois), puis pour les mises à jour. Compter une heure la première fois.
Les noms entre chevrons sont à remplacer : `<compte>` est le nom du compte Alwaysdata (par exemple `chivalet`).

## Principe

- Le **code** va dans `~/chivalet/` : on le remplace à chaque mise à jour.
- Les **données** vont dans `~/chivalet-donnees/` : base (`chivalet.db`), réglages (`.env`), clé secrète, sauvegardes.
  On n'y touche jamais lors d'une mise à jour.
- Alwaysdata lance l'appli comme un « Programme utilisateur » (c'est ce qu'Alwaysdata recommande pour FastAPI) et
  s'occupe du https.

## 1. Comptes (au nom de l'association)

Compte Alwaysdata, boîte mail d'envoi (par exemple `appli@...` créée chez Alwaysdata, menu Emails), coffre de mots de
passe partagé du bureau. Rien de tout cela ne va dans le dossier de l'appli.

## 2. Version de Python

Administration Alwaysdata, **Environnement → Python** : choisir une version récente (3.12 ou plus).

## 3. Déposer le code

Envoyer le zip `appli-chivalet-1.5.0.zip` sur le compte (onglet Fichiers de l'administration, ou SFTP), puis dans un
terminal SSH (administration → Accès distant → SSH, ou `ssh <compte>@ssh-<compte>.alwaysdata.net`) :

```
cd ~
unzip appli-chivalet-1.5.0.zip            # crée le dossier appli-chivalet-1.5.0
mv appli-chivalet-1.5.0 chivalet
cd chivalet
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
mkdir -p ~/chivalet-donnees
cp exemple.env ~/chivalet-donnees/.env
nano ~/chivalet-donnees/.env              # adresse publique, mail du bureau, réglages de la boîte mail
chmod 600 ~/chivalet-donnees/.env
```

Dans `.env` : `CHIVALET_URL=https://<adresse de l'appli>`, `CHIVALET_PRODUCTION=oui`, et les réglages SMTP de la boîte
d'envoi (chez Alwaysdata : `SMTP_HOTE=smtp-<compte>.alwaysdata.net`, `SMTP_PORT=587`, `SMTP_SECURITE=starttls`,
utilisateur et mot de passe de la boîte, `MAIL_EXPEDITEUR` = adresse de la boîte).

## 4. Créer la base et le premier compte

```
cd ~/chivalet
export CHIVALET_DONNEES=~/chivalet-donnees
.venv/bin/python -m chivalet initialiser             # premier membre du bureau (mot de passe demandé, rien ne s'affiche)
.venv/bin/python -m chivalet creer-compte --role direction   # la direction, si ce n'est pas la même personne
.venv/bin/python -m chivalet verifier --mail <votre adresse> # envoie un mail d'essai
```

Les autres comptes (bureau, enseignants, familles) se créent ensuite **dans l'appli**, par invitation.

## 5. Le site

Administration → **Web → Sites → Ajouter un site** :

| Champ | Valeur |
| --- | --- |
| Adresses | l'adresse de l'appli (sous-domaine `<compte>.alwaysdata.net` ou domaine de l'association) |
| Type | **Programme utilisateur** |
| Commande | `/home/<compte>/chivalet/.venv/bin/python -m chivalet demarrer` |
| Répertoire de travail | `chivalet` (le champ commence déjà par `/home/<compte>/`) |
| Variables d'environnement | `CHIVALET_DONNEES=/home/<compte>/chivalet-donnees` |

L'appli lit d'elle-même l'adresse et le port fournis par Alwaysdata (variables `IP` et `PORT`). Une seule copie de
l'appli doit tourner (SQLite et l'envoi des mails le supposent) : ne pas augmenter le nombre de processus.

Onglet **SSL** du site : activer le certificat (Let's Encrypt) et **forcer le https**.

Vérifier : `https://<adresse>/sante` doit afficher `{"etat":"ok"}`, puis se connecter avec le premier compte.

## 6. HelloAsso

Dans l'appli, espace bureau → Familhas → Paiements HelloAsso : copiez l'adresse de notification. Dans l'espace
HelloAsso de l'association : Mon compte → Intégrations et API → collez-la dans « Mon URL de callback » et enregistrez.
Faites un paiement d'essai (1 €) avec le mail d'un compte parent pour vérifier qu'il apparaît « Payée ».

**Reprendre les données de heures-asso** (une fois, après avoir invité les parents) : déposez son dossier `seeds`
(ou son fichier `.db`) sur le compte, puis en SSH, dans le dossier de l'appli :

```
python -m chivalet importer-heures ~/heures-asso/seeds
```

L'appli affiche ce qui a été repris et les mails sans compte. On peut relancer la commande : rien n'est doublé.

**Notifications sur le téléphone** : rien à régler. Elles ne marchent qu'en https (l'adresse publique doit commencer
par `https://`). La clé de l'appli est créée toute seule dans `donnees/vapid-prive.pem` : elle est dans les
sauvegardes ; si elle est perdue, chacun devra réactiver les notifications sur son téléphone.

## 7. Sauvegardes

Administration → **Avancé → Tâches planifiées → Ajouter** : chaque nuit (par exemple 3 h), commande

```
cd /home/<compte>/chivalet && CHIVALET_DONNEES=/home/<compte>/chivalet-donnees .venv/bin/python -m chivalet sauvegarder
```

Elle range dans `~/chivalet-donnees/sauvegardes/` un zip (base et fichiers déposés) et garde les 30 derniers.
Alwaysdata fait aussi ses propres copies du compte. Une fois par mois, télécharger la dernière sauvegarde sur un
ordinateur de l'association (voir aussi `notice-sauvegardes.md` de la version PocketBase : même calendrier).

**Restaurer** : arrêter le site, dézipper la sauvegarde, remettre `chivalet.db` (et `fichiers/`) dans
`~/chivalet-donnees/`, relancer le site.

## 8. Mettre à jour l'appli (nouveau livrable)

```
cd ~/chivalet && CHIVALET_DONNEES=~/chivalet-donnees .venv/bin/python -m chivalet sauvegarder
cd ~ && unzip appli-chivalet-<version>.zip
mv chivalet chivalet-ancien && mv appli-chivalet-<version> chivalet
cd chivalet && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Puis **redémarrer le site** (Web → Sites → bouton de redémarrage). La base est mise à jour toute seule au démarrage.
Si quelque chose ne va pas : remettre `chivalet-ancien` à la place de `chivalet` et restaurer la sauvegarde.

## En cas de souci

- Journal de l'appli : administration → Web → Sites → (le site) → Journaux, ou `~/admin/logs/sites/`.
- Mails qui ne partent pas : espace bureau → Équipe → « Mails envoyés » (message d'erreur), puis `python -m chivalet verifier --mail ...`.
- Tout le monde bloqué à la connexion : vérifier que la commande du site n'a pas été modifiée (l'appli doit voir la
  vraie adresse des visiteurs ; c'est réglé quand `CHIVALET_PRODUCTION=oui`).
