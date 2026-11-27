# Cahier des charges – Appli parents Calandreta Dau Chivalet

Version 2, 10 novembre 2026. Version modifiable en ligne : https://claude.ai/artifact/36kiX3j5u2ahhbsvXWpTYr

## Objectif
Simplifier la relation entre les familles, l'équipe pédagogique et le bureau de l'association : diffuser les informations, collecter les documents et les paiements, et savoir à tout moment qui a rendu quoi.

## Les rôles
| Rôle | Ce qu'il voit | Ce qu'il peut faire |
| --- | --- | --- |
| Parent | Sa famille, ses enfants, les infos de l'école et de leurs classes | Lire, répondre « Je participe », déposer des documents, payer sur HelloAsso, inviter l'autre parent |
| Enseignant | Sa classe et les documents de santé de ses élèves | Publier pour sa classe, demander des documents à sa classe, valider ou faire refaire |
| Direction pédagogique | Toutes les classes, y compris les documents de santé ; pas les paiements | Publier, demander des documents, valider les documents de santé |
| Bureau | Toute l'école, sauf le contenu des documents de santé | Publier, demander documents et paiements, suivre, relancer, exporter, gérer familles, rôles et passage d'année |

- Tout le monde est parent par défaut. Le bureau donne les autres rôles depuis la fiche famille, ou avec « Ajouter un enseignant ».
- Une personne peut cumuler plusieurs rôles ; elle passe d'un espace à l'autre avec un sélecteur.
- Les droits sont contrôlés par le serveur, pas seulement par l'affichage.

## Comptes et familles
- Nouvelle famille : invitation par mail du bureau, le parent inscrit ses enfants (prénom, date de naissance), le bureau valide et choisit la classe.
- Deuxième parent : invité par le premier parent (voie normale), ou rattachement par l'enfant avec confirmation du premier parent (secours) ; sans réponse sous une semaine, la demande passe au bureau.
- Les deux parents ont les mêmes droits ; le bureau peut retirer l'accès d'un compte dans les situations particulières.
- Doublons : même prénom et même date de naissance → alerte au bureau, qui peut fusionner.

## Informations publiées
Annonces (école ou classe), événements datés dans l'agenda, nouvelles et photos de classe, réponse « J'ai lu » ou « Je participe ».

## Demandes de documents
- Nom, explication, date limite, modèle, destinataires (école, classe, quelques familles).
- Un document par famille ou un par enfant.
- Validation nécessaire ou non (sinon : « Rendu » dès le dépôt).
- Rappel automatique 7 ou 3 jours avant la date limite, ou aucun.
- Case « Contient des données de santé ».
- Statuts : En attente, En retard, À vérifier, Validé, Rendu, À refaire (avec motif).

## Paiements HelloAsso
Demande de type « Paiement » choisie dans la liste des formulaires HelloAsso de l'association ; le parent paie sur HelloAsso ; le paiement est reconnu automatiquement ; paiements non rattachés reliés par le bureau ; chèque ou espèces saisis à la main.

## Suivi pour le bureau
Tableau familles × demandes, filtres par statut, détail par enfant (« 1 à vérifier · 1 manquant »), fiche famille, recherche, relances (groupées, individuelles, « tout ce qui manque »), rappels automatiques à venir, exports (Excel, ZIP hors santé, PDF de sortie).

## Données de santé et RGPD
Fiches sanitaires visibles et validables seulement par l'enseignant de la classe et la direction ; supprimées en fin d'année ; exclues des exports ; hébergement HDS en France ; données minimales, page d'information, registre des traitements, téléchargements enregistrés, droit à l'image, signalement CNIL sous 72 h. Option à trancher : fiche sanitaire sur papier.

## Organisation par année
Demandes, paiements et archives par année ; niveaux PS à CM2, classes multi-niveaux ; passage d'année préparé par l'appli, vérifié par le bureau.

## Notifications
Annonce, document ou paiement demandé, rappel, document à refaire, demande de rattachement ; téléphone, mail ou les deux ; plan B par mail et dépôt par le bureau pour les familles sans appli.

## Points techniques
Application web installable ; hébergement en France au nom de l'association, avec disque permanent (Clever Cloud écarté le 11 nov. 2026 car incompatible avec PocketBase ; piste : Alwaysdata ou petit serveur Scaleway, voir docs/mise-en-ligne.md) ; sauvegardes quotidiennes, deux administrateurs ; API HelloAsso ; charte reprise du site ; interface bilingue occitan-français ; notice de reprise pour un parent non spécialiste.

## Questions ouvertes
Fiche sanitaire dans l'appli ou sur papier ? Qui sont les deux administrateurs ? Qui reprend l'appli après Paul ? Nom de l'appli et fichier original du logo de Pégase.
