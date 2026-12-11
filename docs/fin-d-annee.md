# Fin d'année scolaire : ce qui est effacé, quand, et ce qui reste

Réponse à la demande 8 de l'issue #3. L'année scolaire de l'appli commence le **1er août** (`annee_scolaire()`) :
toute demande de document porte l'année où elle a été créée (« 2026-2027 »).

## 1. Automatique, sans rien faire : les fichiers de santé (cette branche)

| Quoi | Quand | Par quoi |
| --- | --- | --- |
| Les **fichiers déposés** (PDF, photos) pour toutes les demandes cochées « données de santé » d'une année scolaire **passée** | Chaque jour, au premier passage après 7 h (heure de Paris) ; en pratique le **1er août**, puis plus rien | Travail de fond (`mail.py`, `Travail._rappels`) → `documents.effacer_sante_annees_passees` |

Ce qui est effacé :
- le fichier sur le disque (`donnees/fichiers/depots/…`) ;
- sa ligne `fichiers_depots` (nom d'origine, type, taille).

Ce qui reste, pour l'historique et le suivi :
- la demande (titre, explication, date limite, auteur) ;
- l'état de chaque dépôt (« Validé », « Rendu », « À refaire »…), qui l'a déposé et validé, et quand ;
- une ligne au journal : « santé effacée (fin d'année) », avec le nombre de fichiers et de demandes.

Ce qui n'est **pas** effacé automatiquement : les documents sans données de santé (assurance, autorisations…), les
comptes, les familles, les enfants, les publications.

Si l'appli est arrêtée le 1er août, l'effacement se fait au premier jour où elle tourne de nouveau.

## 2. Au passage d'année, par le bureau (livrable 4)

Le livrable 4 ajoute « Familhas → Année et passage d'année » (`annees.passer`). Le bureau le lance quand il veut
(en général fin juin ou début juillet) ; il doit taper la nouvelle année pour confirmer. Ce jour-là :
- les **fichiers de santé de l'année qui se termine** sont effacés tout de suite (même règle qu'au § 1, plus tôt) ;
  l'appli rappelle avant de **les imprimer** si l'école veut une copie papier ;
- chaque enfant passe au niveau suivant (ou redouble, ou part : il devient « ancien élève », sans classe) ;
- les classes sont proposées d'après le nouveau niveau ;
- l'année en cours de l'appli change.

Le § 1 est le filet de sécurité : si le passage d'année n'a pas été fait, les fichiers de santé sont tout de même
effacés au 1er août.

## 3. À trancher plus tard

- Durée de conservation des **autres** documents (assurances, autorisations) : aujourd'hui gardés ; à fixer avec le
  bureau et à inscrire au registre des traitements.
- Comptes des familles parties : gardés (anciens élèves) ; à décider (effacement après N années ?).
