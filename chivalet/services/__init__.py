"""Règles de l'appli : invitations, inscriptions, familles, rôles, mots de passe.

Les pages (dossier routes/) ne font qu'appeler ces fonctions : c'est ici que sont les contrôles qui protègent
les données. Chaque fonction lève `Refus` avec un message compréhensible quand l'action n'est pas permise.
Un sous-module par sujet ; tout est réexporté ici (`from .services import Refus` suffit).
"""
from __future__ import annotations

from .base import (  # noqa: F401
    Refus,
    comptes_avec_role,
    famille_a_des_enfants,
    famille_a_des_parents,
    fermer_sessions,
    journaliser,
    lien,
    notifier,
    prevenir_famille,
    prevenir_role,
)
from .familles import (  # noqa: F401
    DELAI_ACCUEIL,
    RATTACHEMENTS_PAR_JOUR,
    _verifier_rattachement,
    accueils_en_retard,
    demander_rattachement,
    doublons_possibles,
    repondre_accueil,
    retirer_de_la_famille,
    supprimer_famille,
)
from .fusion import fusionner_familles  # noqa: F401
from .invitations import (  # noqa: F401
    DUREE_INVITATION,
    EnfantDeclare,
    InvitationCreee,
    creer_invitation,
    doit_declarer_enfants,
    inscrire,
    invitation_par_code,
    lire_enfants,
)
from .mots_de_passe import DUREE_JETON_MDP, changer_mot_de_passe, demander_nouveau_mot_de_passe, jeton_mot_de_passe  # noqa: F401
from .roles import _noms_classes, activer_compte, changer_roles, demandes_enseignant, valider_enseignant  # noqa: F401
