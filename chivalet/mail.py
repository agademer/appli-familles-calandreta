"""Envoi des mails.

Les mails sont d'abord rangés dans la table « mails » (file d'attente), puis envoyés par
un petit travail de fond qui tourne avec l'appli. Si l'envoi échoue (boîte mail
indisponible), il est réessayé plusieurs fois. Sans réglages SMTP (sur un ordinateur de
test), les mails sont seulement affichés dans la fenêtre de l'appli et dans le journal.
"""
from __future__ import annotations

import logging
import re
import smtplib
import ssl
import threading
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from sqlalchemy import select

from .config import reglages
from .db import nouvelle_session
from .models import Mail, Notification, maintenant

log = logging.getLogger("chivalet.mail")
ESSAIS_MAX = 5
_LIEN = re.compile(r"https?://\S+")


def mettre_en_file(db, destinataire: str, sujet: str, corps: str, lien_secret: bool = False) -> Mail:
    """Prépare un mail ; il part quelques secondes après la fin de la requête (commit fait par l'appelant)."""
    m = Mail(destinataire=destinataire, sujet=sujet[:200], corps=corps, statut="a_envoyer",
             contient_lien_secret=lien_secret)
    db.add(m)
    return m


def _masquer(corps: str) -> str:
    return _LIEN.sub("[lien personnel masqué]", corps)


def _envoyer_smtp(m: Mail) -> None:
    r = reglages()
    msg = EmailMessage()
    msg["From"] = formataddr((r.nom_appli, r.mail_expediteur))
    msg["To"] = m.destinataire
    msg["Subject"] = " ".join(m.sujet.split())  # une seule ligne : jamais d'en-tête supplémentaire
    msg["Message-ID"] = make_msgid(domain=r.mail_expediteur.split("@")[-1])
    msg.set_content(m.corps + "\n\n-- \n" + r.nom_appli + " · " + r.url_publique + "\n")
    contexte = ssl.create_default_context()
    if r.smtp_securite == "ssl":
        serveur = smtplib.SMTP_SSL(r.smtp_hote, r.smtp_port, timeout=20, context=contexte)
    else:
        serveur = smtplib.SMTP(r.smtp_hote, r.smtp_port, timeout=20)
    with serveur:
        if r.smtp_securite == "starttls":
            serveur.starttls(context=contexte)
        if r.smtp_utilisateur:
            serveur.login(r.smtp_utilisateur, r.smtp_mot_de_passe)
        serveur.send_message(msg)


def traiter_file() -> int:
    """Envoie les mails en attente. Renvoie le nombre de mails traités."""
    r = reglages()
    n = 0
    with nouvelle_session() as db:
        attente = db.scalars(select(Mail).where(Mail.statut.in_(["a_envoyer", "a_reessayer"])).order_by(Mail.id).limit(50)).all()
        for m in attente:
            n += 1
            if not r.mail_configure:
                log.warning("Mail non envoyé (pas de serveur mail réglé) à %s : %s\n%s", m.destinataire, m.sujet, m.corps)
                m.statut = "non_configure"
            else:
                try:
                    _envoyer_smtp(m)
                    m.statut = "envoye"
                    m.erreur = ""
                except (smtplib.SMTPException, OSError) as e:
                    essais = int(m.erreur.split("|")[0]) + 1 if m.erreur[:1].isdigit() else 1
                    m.erreur = f"{essais}|{str(e)[:250]}"
                    m.statut = "a_reessayer" if essais < ESSAIS_MAX else "echec"
                    log.error("Échec d'envoi à %s : %s", m.destinataire, e)
            if m.statut in ("envoye", "echec", "non_configure") and m.contient_lien_secret and r.production:
                m.corps = _masquer(m.corps)
            m.le = maintenant() if m.statut != "a_reessayer" else m.le
        # le journal des mails est gardé un an
        for vieux in db.scalars(select(Mail).where(Mail.le < maintenant() - timedelta(days=365)).limit(500)):
            db.delete(vieux)
        # et les notifications de la cloche aussi
        for vieille in db.scalars(select(Notification).where(Notification.le < maintenant() - timedelta(days=365)).limit(500)):
            db.delete(vieille)
        db.commit()
    return n


class TravailMails:
    def __init__(self, intervalle: float = 5.0) -> None:
        self.intervalle = intervalle
        self._dernier_jour_rappels = None
        self._stop = threading.Event()
        self._fil: threading.Thread | None = None

    def demarrer(self) -> None:
        self._fil = threading.Thread(target=self._boucle, name="mails", daemon=True)
        self._fil.start()

    def arreter(self) -> None:
        self._stop.set()
        if self._fil:
            self._fil.join(timeout=10)

    def _boucle(self) -> None:
        while not self._stop.wait(self.intervalle):
            try:
                self._rappels()
            except Exception:  # noqa: BLE001
                log.exception("Erreur dans les rappels automatiques")
            try:
                traiter_file()
            except Exception:  # noqa: BLE001 - le travail de fond ne doit jamais s'arrêter
                log.exception("Erreur dans l'envoi des mails")

    def _rappels(self) -> None:
        """Une fois par jour, à partir de 7 h (heure de Paris) : rappels avant les dates limites, et effacement des
        fichiers de santé des années scolaires passées."""
        from datetime import datetime
        from zoneinfo import ZoneInfo

        maintenant_paris = datetime.now(ZoneInfo("Europe/Paris"))
        jour = maintenant_paris.date()
        if maintenant_paris.hour < 7 or self._dernier_jour_rappels == jour:
            return
        from . import fichiers
        from .documents import effacer_sante_annees_passees, rappels_du_jour

        with nouvelle_session() as db:
            n = rappels_du_jour(db, jour)
            db.commit()
            sante = effacer_sante_annees_passees(db, jour)
            db.commit()
        for nom in sante:
            fichiers.supprimer("depots", nom)
        self._dernier_jour_rappels = jour
        log.info("Rappels automatiques du %s : %s famille(s) prévenue(s) ; %s fichier(s) de santé effacé(s)", jour, n, len(sante))
