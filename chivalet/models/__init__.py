"""Tables de la base de données (SQLAlchemy). Un sous-module par partie de l'appli ; tout est réexporté ici.

Les migrations (dossier migrations/) suivent ces tables : après un changement, `python -m chivalet nouvelle-migration`.
"""
from __future__ import annotations

from .documents import (  # noqa: F401
    STATUTS,
    STATUTS_OK,
    Demande,
    Depot,
    FichierDepot,
    Paiement,
    Parametre,
    Relance,
    annee_scolaire,
    demandes_familles,
)
from .heures import (  # noqa: F401
    CATEGORIES_DEFAUT,
    ETATS_CAUTION,
    STATUTS_HEURES,
    Caution,
    Commission,
    Declaration,
    Envoi,
    EvenementHeures,
    Inscription,
    MembreCommission,
    ReglageHeures,
    SituationHeures,
    Tache,
    evenements_porteurs,
)
from .informations import REPONSES, TYPES_PUBLICATION, Notification, Photo, Publication, Reponse  # noqa: F401
from .socle import (  # noqa: F401
    NIVEAUX,
    NOMS_ROLES,
    ROLES,
    TYPES_INVITATION,
    Classe,
    DemandeEnseignant,
    Enfant,
    EnseignantClasse,
    Famille,
    Invitation,
    JetonMotDePasse,
    Journal,
    Mail,
    RoleUtilisateur,
    SessionConnexion,
    TentativeConnexion,
    Utilisateur,
    maintenant,
)
from .telephone import AbonnementPush, EnvoiPush  # noqa: F401
