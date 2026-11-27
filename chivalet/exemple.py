"""Familles inventées pour essayer l'appli sur un ordinateur (commande « donnees-exemple »).

Refusé si la base contient déjà des comptes, et refusé en production.
"""
from __future__ import annotations

import sys
from datetime import date

from sqlalchemy import func, select

from .db import nouvelle_session
from .models import Classe, EnseignantClasse, Enfant, Famille, RoleUtilisateur, Utilisateur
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
        db.commit()
    print(f"Données d'exemple créées. Mot de passe de tous les comptes : {MOT_DE_PASSE}")
    print("  claire.martin@exemple.fr (parent) · sofia.roux@exemple.fr (parent et bureau) · mirelha@exemple.fr (direction)")
    print("  joan@exemple.fr (enseignant GS-CP) · karim.benali@exemple.fr (parent et bureau)")
