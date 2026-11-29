"""Règles des documents (livrable 3) : demandes, dépôts, validation, santé, relances, rappels.

Qui voit quoi (repris de la version PocketBase, relue les 11, 17 et 23 nov. 2026) :
- une famille : ses propres dépôts ;
- la direction : tout ;
- le bureau : tout, sauf le CONTENU des documents de santé (il voit seulement s'ils sont rendus) ;
- un enseignant : les demandes de ses classes, et les demandes de santé, mais seulement pour les élèves de ses
  classes (pas leurs frères et sœurs d'une autre classe).

Un sous-module par sujet (suivi, droits, demandes, depots) ; tout est réexporté ici (`from . import documents as docs`).
"""
from __future__ import annotations

from .demandes import RAPPELS, SaisieDemande, _prevenir, _verifier, creer, destinataires_texte, modifier, supprimer  # noqa: F401
from .depots import _ligne_de, archiver, deposer, nouveaux_depuis_archive, rappels_du_jour, relancer, traiter  # noqa: F401
from .droits import (  # noqa: F401
    _classes_famille,
    _sans_bureau,
    demandes_de_la_famille,
    demandes_visibles,
    destinations,
    filtrer,
    ligne_visible,
    peut_creer,
    peut_gerer,
    peut_ouvrir,
    peut_suivre,
    peut_traiter,
)
from .suivi import STATUTS_TEXTE, Compte, Ligne, compter, enfants_concernes, familles_concernees, lignes, statut  # noqa: F401
