"""Interface en occitan (livrable 6).

Principe : les gabarits écrivent le texte français dans ``t("…")`` ; si la personne a choisi l'occitan (Mon compte,
ou le lien en bas de la page de connexion), la traduction ci-dessous est affichée. Un texte sans traduction reste en
français : on peut donc traduire petit à petit.

Première version (27 nov. 2026) : occitan languedocien, graphie classique, **à faire relire par l'équipe de la
Calandreta** avant l'ouverture aux familles. Pour corriger une traduction : changer la valeur à droite, rien d'autre.
"""
from __future__ import annotations

from contextvars import ContextVar

LANGUES = {"fr": "Français", "oc": "Occitan"}
langue_courante: ContextVar[str] = ContextVar("langue_courante", default="fr")

OC: dict[str, str] = {
    # cadre commun : menu, pied de page
    "Accueil": "Accuèlh",
    "Documents": "Documents",
    "Las novèlas": "Las novèlas",
    "Novèlas": "Novèlas",
    "Agenda": "Agenda",
    "Oras": "Oras",
    "Ma famille": "Ma familha",
    "Tableau de bord": "Tablèu de bòrd",
    "Familhas": "Familhas",
    "Familles": "Familhas",
    "Inscriptions à valider": "Inscripcions de validar",
    "Invitations": "Invitacions",
    "Classes": "Classas",
    "Paiements HelloAsso": "Pagaments HelloAsso",
    "Année et passage d'année": "Annada e passatge d'annada",
    "Export Excel des familles": "Exportacion Excel de las familhas",
    "Équipe": "Còla",
    "Direction": "Direccion",
    "Escolans": "Escolans",
    "Sortie": "Sortida",
    "Heures des parents": "Oras dels parents",
    "Événements et validations": "Eveniments e validacions",
    "Commissions": "Comissions",
    "Cautions": "Caucions",
    "Réglages de l'année": "Reglatges de l'annada",
    "Bilan pour l'AG": "Bilanç per l'AG",
    "Export Excel des heures": "Exportacion Excel de las oras",
    "Mes heures": "Mas oras",
    "Se déconnecter": "Se desconnectar",
    "Notifications": "Notificacions",
    "Espace": "Espaci",
    "Parent": "Parent",
    "Bureau": "Burèu",
    "Enseignant": "Regent",
    "Vos données": "Vòstras donadas",
    "Aide": "Ajuda",
    "Menu": "Menut",
    # statuts des documents
    "En attente": "En espèra",
    "En retard": "En retard",
    "À vérifier": "De verificar",
    "Validé": "Validat",
    "Rendu": "Rendut",
    "À refaire": "De tornar far",
    "Payée": "Pagada",
    # connexion
    "L'appli des familles de la Calandreta Dau Chivalet": "L'aplicacion de las familhas de la Calandreta Dau Chivalet",
    "Mail": "Corrièl",
    "Mot de passe": "Senhal",
    "Se connecter": "Se connectar",
    "Mot de passe oublié ?": "Senhal doblidat ?",
    "Pas encore de compte ? Les comptes se créent avec le lien d'invitation envoyé par le bureau de l'association.":
        "Pas encara de compte ? Los comptes se crèan amb lo ligam d'invitacion mandat pel burèu de l'associacion.",
    # accueil des parents
    "À faire": "De far",
    "À venir": "A venir",
    "Tout l'agenda": "Tot l'agenda",
    "Tout voir": "Tot veire",
    "Déposer": "Depausar",
    "Payer": "Pagar",
    "Répondre": "Respondre",
    "J'ai lu": "Ai legit",
    "Je participe": "I participi",
    "Vous participez": "I participatz",
    "Merci de confirmer la lecture": "Mercé de confirmar la lectura",
    "Participez-vous ?": "I participatz ?",
    "Tout est à jour. Mercé !": "Tot es a jorn. Mercé !",
    "Rien à déposer ni à répondre pour l'instant.": "Res a depausar ni a respondre pel moment.",
    "Rien de publié pour l'instant.": "Res de publicat pel moment.",
    "Avant le": "Abans lo",
    "En retard depuis le": "En retard dempuèi lo",
    "classe en cours de choix": "classa en cors de causida",
    "en": "en",
    # mon compte
    "Mon compte": "Mon compte",
    "Téléphone": "Telefòn",
    "Je veux être prévenu": "Vòli èsser avisat",
    "par mail": "per corrièl",
    "sur le téléphone": "sul telefòn",
    "sur le téléphone et par mail": "sul telefòn e per corrièl",
    "seulement dans l'appli (cloche)": "sonque dins l'aplicacion (campana)",
    "Langue de l'appli": "Lenga de l'aplicacion",
    "Enregistrer": "Enregistrar",
    "Changer mon mot de passe": "Cambiar mon senhal",
    "Notifications sur ce téléphone": "Notificacions sus aqueste telefòn",
    "Activer sur ce téléphone": "Activar sus aqueste telefòn",
    "Désactiver sur ce téléphone": "Desactivar sus aqueste telefòn",
    "Envoyer un essai": "Mandar un ensag",
    # heures associatives
    "heures associatives": "oras associativas",
    "Déclarer des heures": "Declarar d'oras",
    "Mes événements et validations": "Mos eveniments e validacions",
    "validées sur": "validadas sus",
    "en attente": "en espèra",
    "À jour, merci !": "A jorn, mercé !",
    "Il reste": "Demòra",
    "Les commissions": "Las comissions",
    "Rejoindre": "Rejónher",
    "Quitter": "Quitar",
    "Poser une question": "Pausar una question",
    "Je m'inscris": "M'inscrivi",
    "Me désinscrire": "Me desinscriure",
    "Vous êtes inscrit": "Sètz inscrich",
    "Tâches": "Prètzfaches",
    "Modifier": "Modificar",
    "Supprimer": "Suprimir",
    "Corriger et renvoyer": "Corregir e tornar mandar",
    "Retour": "Tornar",
    "Validée": "Validada",
    "Refusée": "Refusada",
    "fait": "fach",
    "à faire": "de far",
}


def t(texte: str) -> str:
    """Traduction du texte français dans la langue de la personne (sinon le texte tel quel)."""
    if langue_courante.get() == "oc":
        return OC.get(texte, texte)
    return texte
