"""Familles inventées pour essayer l'appli sur un ordinateur (commande « donnees-exemple »).

Refusé si la base contient déjà des comptes, et refusé en production.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

from sqlalchemy import func, select

from .db import nouvelle_session
from .models import Classe, EnseignantClasse, Enfant, Famille, Publication, Reponse, RoleUtilisateur, Utilisateur
from .securite import hacher_mot_de_passe

MOT_DE_PASSE = "essai-chivalet"


def remplir() -> None:
    with nouvelle_session() as db:
        if db.scalar(select(func.count()).select_from(Utilisateur)):
            sys.exit("La base contient déjà des comptes : les données d'exemple ne vont que dans une base vide.")
        mdp = hacher_mot_de_passe(MOT_DE_PASSE)
        classes = {}
        for ordre, (nom, niv) in enumerate([("PS-MS", "PS,MS"), ("GS-CP", "GS,CP"), ("CE1-CE2", "CE1,CE2"), ("CM1-CM2", "CM1,CM2")]):
            c = Classe(nom=nom, niveaux=niv, ordre=ordre)
            db.add(c)
            classes[nom] = c
        db.flush()

        def compte(email: str, nom: str, famille: Famille | None = None, roles: tuple[str, ...] = (), fonction: str = "") -> Utilisateur:
            u = Utilisateur(email=email, nom=nom, mot_de_passe=mdp, famille_id=famille.id if famille else None,
                            fonction=fonction, telephone="06 00 00 00 00")
            db.add(u)
            db.flush()
            for r in roles:
                db.add(RoleUtilisateur(utilisateur_id=u.id, role=r))
            return u

        def famille(nom: str, enfants: list[tuple[str, str, str | None, date]]) -> Famille:
            f = Famille(nom=nom, contact_urgence="Grand-mère : 06 11 11 11 11", droit_image="autorise")
            db.add(f)
            db.flush()
            for prenom, niveau, classe, naissance in enfants:
                db.add(Enfant(prenom=prenom, niveau=niveau, classe_id=classes[classe].id if classe else None,
                              famille_id=f.id, date_naissance=naissance))
            return f

        martin = famille("Martin", [("Lina", "CP", "GS-CP", date(2020, 3, 14)), ("Tom", "MS", "PS-MS", date(2022, 6, 2))])
        roux = famille("Roux", [("Matèu", "CE2", "CE1-CE2", date(2018, 9, 30))])
        benali = famille("Benali", [("Nour", "CM1", "CM1-CM2", date(2017, 1, 22))])
        garcia = famille("Garcia", [("Iris", "GS", "GS-CP", date(2021, 4, 8))])
        lopez = famille("Lopez", [("Inès", "PS", None, date(2023, 2, 11))])  # inscription à valider

        compte("claire.martin@exemple.fr", "Claire Martin", martin)
        compte("sofia.roux@exemple.fr", "Sofia Roux", roux, ("bureau",), "présidente")
        compte("karim.benali@exemple.fr", "Karim Benali", benali, ("bureau",), "trésorier")
        compte("ana.garcia@exemple.fr", "Ana Garcia", garcia)
        compte("lucia.lopez@exemple.fr", "Lucia Lopez", lopez)
        compte("mirelha@exemple.fr", "Mirelha Fabre", None, ("direction",), "directrice")
        joan = compte("joan@exemple.fr", "Joan Vidal", None, ("enseignant",))
        db.add(EnseignantClasse(utilisateur_id=joan.id, classe_id=classes["GS-CP"].id))
        marie = compte("marie@exemple.fr", "Marie Py", None, ("enseignant",))
        db.add(EnseignantClasse(utilisateur_id=marie.id, classe_id=classes["CE1-CE2"].id))
        db.flush()
        # quelques publications (livrable 2)
        sofia = db.query(Utilisateur).filter_by(email="sofia.roux@exemple.fr").one()
        j = date.today()
        ag = Publication(type="evenement", titre="Assemblée générale de l'association", reponse="participe",
                         texte="Au programme : bilan de l'année, budget et soirée de soutien.\nUn goûter est prévu pour les enfants.",
                         date_evenement=j + timedelta(days=12), heure="18 h 30", lieu="Salle de motricité",
                         auteur_id=sofia.id, auteur_nom="Sofia Roux (bureau)")
        db.add(ag)
        db.add(Publication(type="annonce", titre="École fermée le lundi 1er décembre", reponse="lu",
                           texte="Journée pédagogique : pas de classe ni de cantine. Reprise mardi matin.",
                           auteur_id=sofia.id, auteur_nom="Sofia Roux (bureau)"))
        db.add(Publication(type="classe", titre="Atelier castanhas", classe_id=classes["GS-CP"].id,
                           texte="Cette semaine, nous avons fait griller des châtaignes et appris la chanson de la castanhada.",
                           auteur_id=joan.id, auteur_nom="Joan Vidal"))
        db.add(Publication(type="evenement", titre="Sortie au Pont du Gard", classe_id=classes["GS-CP"].id, reponse="participe",
                           texte="Prévoir un pique-nique et de bonnes chaussures.", date_evenement=j + timedelta(days=20),
                           heure="8 h 30 - 17 h", auteur_id=joan.id, auteur_nom="Joan Vidal"))
        db.flush()
        db.add(Reponse(publication_id=ag.id, famille_id=roux.id, auteur_id=sofia.id))
        db.flush()
        _documents(db, j, sofia, joan, classes, martin, roux, benali, garcia)
        db.commit()
    print(f"Données d'exemple créées. Mot de passe de tous les comptes : {MOT_DE_PASSE}")
    print("  claire.martin@exemple.fr (parent) · sofia.roux@exemple.fr (parent et bureau) · mirelha@exemple.fr (direction)")
    print("  joan@exemple.fr (enseignant GS-CP) · karim.benali@exemple.fr (parent et bureau)")


def _faux_pdf(titre: str) -> bytes:
    from fpdf import FPDF

    p = FPDF()
    p.add_page()
    p.set_font("Helvetica", "B", 16)
    p.cell(0, 12, "Document d'exemple (faux)", new_x="LMARGIN", new_y="NEXT")
    p.set_font("Helvetica", "", 12)
    p.multi_cell(0, 8, titre.encode("latin-1", "replace").decode("latin-1"))
    return bytes(p.output())


def _fausse_photo() -> bytes:
    import io

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (900, 1200), (250, 250, 245))
    d = ImageDraw.Draw(img)
    for y in range(120, 1100, 60):
        d.line((80, y, 820, y), fill=(160, 160, 170), width=3)
    b = io.BytesIO()
    img.save(b, "JPEG")
    return b.getvalue()


def _documents(db, j, sofia, joan, classes, martin, roux, benali, garcia) -> None:
    """Demandes de documents d'exemple, avec quelques dépôts (faux fichiers)."""
    from . import fichiers
    from .models import Demande, Depot, FichierDepot

    def deposer(dem, fam, enfant, statut, contenu, nom, motif=""):
        e = fichiers.enregistrer_depot(nom, contenu)
        dep = Depot(demande_id=dem.id, famille_id=fam.id, enfant_id=enfant.id if enfant else None, statut=statut,
                    motif=motif, depose_par=fam.parents[0].nom if fam.parents else fam.nom)
        dep.fichiers.append(FichierDepot(fichier=e.fichier, nom=e.nom, type=e.type, taille=e.taille))
        db.add(dep)

    assurance = Demande(titre="Attestation d'assurance scolaire", explication="Responsabilité civile et individuelle accident.",
                        date_limite=j + timedelta(days=10), destinataires="ecole", validation=True, rappel_jours=3,
                        auteur_id=sofia.id, auteur_nom=sofia.nom)
    sante = Demande(titre="Fiche sanitaire", explication="Une fiche par enfant, signée.", date_limite=j + timedelta(days=15),
                    destinataires="ecole", par_enfant=True, validation=True, sante=True, rappel_jours=7,
                    auteur_id=sofia.id, auteur_nom=sofia.nom)
    sortie = Demande(titre="Autorisation de sortie au Pont du Gard", date_limite=j - timedelta(days=2), destinataires="classe",
                     classe_id=classes["GS-CP"].id, par_enfant=True, validation=False, rappel_jours=0,
                     auteur_id=joan.id, auteur_nom=joan.nom)
    db.add_all([assurance, sante, sortie])
    db.flush()
    deposer(assurance, roux, None, "valide", _faux_pdf("Attestation d'assurance - famille Roux"), "assurance-roux.pdf")
    deposer(assurance, benali, None, "recu", _fausse_photo(), "IMG_2041.jpg")
    deposer(assurance, garcia, None, "refaire", _faux_pdf("Attestation de l'an dernier"), "assurance-garcia.pdf",
            "C'est l'attestation de l'année dernière.")
    lina = next(x for x in martin.enfants if x.prenom == "Lina")
    deposer(sante, martin, lina, "recu", _faux_pdf("Fiche sanitaire de Lina"), "fiche-sanitaire-lina.pdf")
    iris = garcia.enfants[0]
    deposer(sortie, garcia, iris, "rendu", _fausse_photo(), "autorisation-iris.jpg")
    # paiement (livrable 4)
    adhesion = Demande(type="paiement", titre="Adhésion à l'association", montant="30 €",
                       lien_paiement="https://www.helloasso.com/associations/calandreta-dau-chivalet/adhesions/adhesion-annuelle",
                       explication="Adhésion annuelle des familles.", date_limite=j + timedelta(days=25), destinataires="ecole",
                       validation=False, rappel_jours=7, auteur_id=sofia.id, auteur_nom=sofia.nom)
    db.add(adhesion)
    db.flush()
    db.add(Depot(demande_id=adhesion.id, famille_id=roux.id, statut="paye", moyen_paiement="HelloAsso",
                 depose_par="HelloAsso", traite_par="HelloAsso"))
    db.add(Depot(demande_id=adhesion.id, famille_id=benali.id, statut="paye", moyen_paiement="Chèque",
                 depose_par="Karim Benali", traite_par="Karim Benali"))
