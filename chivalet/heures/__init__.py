"""Heures associatives (livrable 5) : règles de l'année, commissions, événements et tâches, déclarations, validation.

Convergence entre le cahier des charges de l'appli (version PocketBase, décisions de Paul des 12-15 nov. 2026) et
l'outil heures-asso d'Antoine (commissions par catégorie, heures de préparation et de participation, validation par
les référents et l'organisateur, saisie groupée des présents, « corriger et renvoyer »).

Qui valide : le bureau, les responsables (référents) de la commission, les porteurs de l'événement. Jamais ses propres heures.
Une catégorie (Culturel, Lucratif, Vie de l'école…) est couverte par une participation validée le jour J
(ou une présence à un événement « sans heures », comme le CA).

Un sous-module par sujet (roles, bilan, evenements, declarations, messages) ; tout est réexporté ici.
"""
from __future__ import annotations

from .bilan import Bilan, BilanAG, _categorie, _compte, bilan, bilan_ag, bilans_de_tous, parents  # noqa: F401
from .declarations import (  # noqa: F401
    _validateurs,
    a_valider,
    ajuster,
    beneficiaire,
    declarer,
    noter_presents,
    regler_caution,
    regler_situation,
    supprimer_declaration,
    traiter,
)
from .evenements import (  # noqa: F401
    _heure,
    duree,
    enregistrer_evenement,
    enregistrer_tache,
    inscrire,
    nommer_responsable,
    rejoindre,
    supprimer_evenement,
    supprimer_tache,
)
from .messages import ENVOIS_PAR_JOUR, QUESTIONS_PAR_HEURE, contacter, destinataires_ecrire, ecrire, rappels_veille, relances  # noqa: F401
from .roles import (  # noqa: F401
    HEURES_MAX,
    _heures,
    _membres,
    a_un_role_heures,
    categories_connues,
    commissions_membre,
    commissions_responsable,
    dans_perimetre,
    espaces_heures,
    est_parent,
    est_porteur,
    peut_gerer_evenement,
    peut_organiser_evenement,
    peut_valider,
    reglage,
    responsable_de,
)
