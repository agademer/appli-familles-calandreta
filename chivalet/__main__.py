"""Commandes de l'appli : python -m chivalet <commande>

    demarrer            met la base à jour puis lance l'appli
    initialiser         met la base à jour et crée le premier compte (bureau)
    creer-compte        crée un compte de l'équipe (bureau, direction) sans invitation
    sauvegarder         copie la base et les fichiers dans donnees/sauvegardes
    verifier            vérifie les réglages et envoie un mail d'essai
    donnees-exemple     remplit une base VIDE avec des familles inventées (jamais en production)
    nouvelle-migration  (développeurs) prépare la migration après un changement de models.py
"""
from __future__ import annotations

import argparse
import getpass
import logging
import sqlite3
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config

from . import __version__
from .config import reglages

DOSSIER = Path(__file__).parent


def _config_alembic() -> Config:
    c = Config()
    c.set_main_option("script_location", str(DOSSIER / "migrations"))
    c.set_main_option("sqlalchemy.url", reglages().url_base)
    return c


def mettre_a_jour_base() -> None:
    """Applique les migrations manquantes (sans effet si la base est déjà à jour)."""
    command.upgrade(_config_alembic(), "head")


def _demarrer(args: argparse.Namespace) -> None:
    import uvicorn

    r = reglages()
    mettre_a_jour_base()
    from sqlalchemy import select

    from .db import nouvelle_session
    from .models import RoleUtilisateur

    with nouvelle_session() as db:
        if not db.scalar(select(RoleUtilisateur).limit(1)):
            print("\n  Aucun compte de l'équipe : lancez d'abord « python -m chivalet initialiser ».\n")
    hote = args.hote or r.hote
    port = args.port or r.port
    print(f"\n  Appli {r.nom_appli} {__version__} : {r.url_publique}  (données : {r.dossier_donnees})\n")
    uvicorn.run(
        "chivalet.app:creer_app",
        factory=True,
        host=hote,
        port=port,
        proxy_headers=True,
        forwarded_allow_ips="*" if r.production else "127.0.0.1",
        log_level="info",
        access_log=not r.production,
    )


def _demander(question: str, defaut: str = "") -> str:
    v = input(f"{question}{f' [{defaut}]' if defaut else ''} : ").strip()
    return v or defaut


def _creer_compte(email: str, nom: str, roles: list[str], mot_de_passe: str | None) -> None:
    from sqlalchemy import select

    from .db import nouvelle_session
    from .models import RoleUtilisateur, Utilisateur
    from .securite import email_valide, hacher_mot_de_passe, normaliser_email, probleme_mot_de_passe
    from .services import journaliser

    email = normaliser_email(email)
    if not email_valide(email):
        sys.exit("Adresse mail incorrecte.")
    roles = [r for r in roles if r in ("bureau", "direction")]
    if not roles:
        sys.exit("Indiquez au moins un rôle : bureau ou direction.")
    if mot_de_passe is None:
        mot_de_passe = getpass.getpass("Mot de passe (10 caractères au moins, rien ne s'affiche) : ")
        if mot_de_passe != getpass.getpass("Encore une fois : "):
            sys.exit("Les deux mots de passe ne sont pas identiques.")
    pb = probleme_mot_de_passe(mot_de_passe, email)
    if pb:
        sys.exit(pb)
    with nouvelle_session() as db:
        if db.scalar(select(Utilisateur).where(Utilisateur.email == email)):
            sys.exit("Un compte existe déjà avec ce mail.")
        u = Utilisateur(email=email, nom=nom, mot_de_passe=hacher_mot_de_passe(mot_de_passe))
        db.add(u)
        db.flush()
        for r in roles:
            db.add(RoleUtilisateur(utilisateur_id=u.id, role=r))
        journaliser(db, None, "compte créé en ligne de commande", f"{email} · {', '.join(roles)}")
        db.commit()
    print(f"Compte créé : {nom} <{email}> ({', '.join(roles)}).")


def _initialiser(args: argparse.Namespace) -> None:
    from sqlalchemy import func, select

    from .db import nouvelle_session
    from .models import Utilisateur

    mettre_a_jour_base()
    print(f"Base de données à jour : {reglages().fichier_base}")
    with nouvelle_session() as db:
        if db.scalar(select(func.count()).select_from(Utilisateur)):
            print("Des comptes existent déjà : rien d'autre à faire. (Pour un compte de plus : creer-compte.)")
            return
    print("\nCréation du premier compte (un membre du bureau ; il pourra inviter tous les autres).")
    email = _demander("Mail")
    nom = _demander("Prénom et nom")
    direction = _demander("Cette personne fait-elle aussi partie de la direction ? (oui/non)", "non").lower().startswith("o")
    _creer_compte(email, nom, ["bureau"] + (["direction"] if direction else []), None)
    if not direction:
        print("Pensez à créer aussi un compte direction : python -m chivalet creer-compte --role direction")


def _creer_compte_cmd(args: argparse.Namespace) -> None:
    mettre_a_jour_base()
    _creer_compte(args.email or _demander("Mail"), args.nom or _demander("Prénom et nom"), args.role or ["bureau"], None)


def _sauvegarder(args: argparse.Namespace) -> None:
    r = reglages()
    r.dossier_sauvegardes.mkdir(parents=True, exist_ok=True)
    horodatage = datetime.now().strftime("%Y-%m-%d_%H%M")
    cible = r.dossier_sauvegardes / f"chivalet_{horodatage}.zip"
    copie = r.dossier_sauvegardes / f"chivalet_{horodatage}.db"
    # copie cohérente de la base, même si l'appli tourne
    with sqlite3.connect(r.fichier_base) as source, sqlite3.connect(copie) as dest:
        source.backup(dest)
    with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(copie, "chivalet.db")
        if r.dossier_fichiers.is_dir():
            for f in r.dossier_fichiers.rglob("*"):
                if f.is_file():
                    z.write(f, Path("fichiers") / f.relative_to(r.dossier_fichiers))
    copie.unlink()
    anciennes = sorted(r.dossier_sauvegardes.glob("chivalet_*.zip"))
    for vieille in anciennes[: max(0, len(anciennes) - args.garder)]:
        vieille.unlink()
    print(f"Sauvegarde : {cible}")


def _verifier(args: argparse.Namespace) -> None:
    from .db import nouvelle_session
    from .mail import mettre_en_file, traiter_file

    r = reglages()
    print(f"Version          : {__version__}")
    print(f"Données          : {r.dossier_donnees}")
    print(f"Adresse publique : {r.url_publique}")
    print(f"Production       : {'oui' if r.production else 'non'}")
    print(f"Serveur mail     : {r.smtp_hote or '(non réglé : les mails ne partent pas)'}")
    if r.production and not r.cookies_securises:
        print("ATTENTION : en production, l'adresse publique doit commencer par https://")
    if args.mail:
        mettre_a_jour_base()
        with nouvelle_session() as db:
            mettre_en_file(db, args.mail, f"Mail d'essai ({r.nom_appli})", "Si vous lisez ce mail, l'envoi fonctionne.")
            db.commit()
        traiter_file()
        from sqlalchemy import select

        from .models import Mail

        with nouvelle_session() as db:
            m = db.scalars(select(Mail).order_by(Mail.id.desc()).limit(1)).first()
            print(f"Mail d'essai     : {m.statut if m else '?'} {m.erreur if m else ''}")


def _exemple(args: argparse.Namespace) -> None:
    from .exemple import remplir

    if reglages().production:
        sys.exit("Refusé : CHIVALET_PRODUCTION est activé. Les données d'exemple ne vont jamais sur le vrai serveur.")
    mettre_a_jour_base()
    remplir()


def _importer_heures(args: argparse.Namespace) -> None:
    from pathlib import Path

    from .db import nouvelle_session
    from .import_heures import importer
    from .services import journaliser

    mettre_a_jour_base()
    source = Path(args.source).expanduser()
    if not source.exists():
        sys.exit(f"Introuvable : {source}")
    with nouvelle_session() as db:
        rapport = importer(db, source)
        journaliser(db, None, "import heures-asso", rapport.texte()[:500])
        db.commit()
    print(rapport.texte())


def _nouvelle_migration(args: argparse.Namespace) -> None:
    command.revision(_config_alembic(), message=args.message, autogenerate=True)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    p = argparse.ArgumentParser(prog="python -m chivalet", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=__version__)
    sous = p.add_subparsers(dest="commande", required=True)
    d = sous.add_parser("demarrer", help="lance l'appli")
    d.add_argument("--hote", default="")
    d.add_argument("--port", type=int, default=0)
    d.set_defaults(f=_demarrer)
    sous.add_parser("initialiser", help="prépare la base et crée le premier compte").set_defaults(f=_initialiser)
    c = sous.add_parser("creer-compte", help="crée un compte bureau ou direction")
    c.add_argument("--email", default="")
    c.add_argument("--nom", default="")
    c.add_argument("--role", action="append", choices=["bureau", "direction"])
    c.set_defaults(f=_creer_compte_cmd)
    s = sous.add_parser("sauvegarder", help="sauvegarde la base et les fichiers")
    s.add_argument("--garder", type=int, default=30, help="nombre de sauvegardes gardées (30 par défaut)")
    s.set_defaults(f=_sauvegarder)
    v = sous.add_parser("verifier", help="vérifie les réglages")
    v.add_argument("--mail", default="", help="adresse à qui envoyer un mail d'essai")
    v.set_defaults(f=_verifier)
    sous.add_parser("donnees-exemple", help="familles inventées pour essayer (base vide, jamais en production)").set_defaults(f=_exemple)
    ih = sous.add_parser("importer-heures", help="reprend les données de heures-asso (dossier seeds ou base SQLite)")
    ih.add_argument("source", help="dossier seeds/ de heures-asso, ou son fichier .db")
    ih.set_defaults(f=_importer_heures)
    m = sous.add_parser("nouvelle-migration", help="(développeurs) prépare une migration")
    m.add_argument("message")
    m.set_defaults(f=_nouvelle_migration)
    args = p.parse_args(argv)
    args.f(args)


if __name__ == "__main__":
    main()
