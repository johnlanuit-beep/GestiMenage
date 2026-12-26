# -*- coding: utf-8 -*-
"""Multi-clients : annuaire des accès, registre des espaces (clients), sessions,
demandes d’accès et facturation.

POURQUOI CE MODULE EXISTE
-------------------------
GestiMénage gère aujourd’hui UN ménage : une seule base, un seul mot de passe
rangé dans cette base. Pour vendre l’accès à plusieurs clients, chacun avec son
propre espace et sa propre base de données, il faut un endroit qui réponde à la
question « qui es-tu, et quelle base ouvrir ? » AVANT d’avoir ouvert la moindre
base de client.

Cet annuaire est ce lieu. Il est SÉPARÉ des bases des ménages, et c’est
délibéré :

  * il doit être lisible sans savoir quel espace ouvrir — sinon la question est
    circulaire (pour savoir qui est l’utilisateur, il faudrait déjà avoir ouvert
    sa base) ;
  * il survit à la suppression d’un espace client ;
  * le super-administrateur (l’éditeur) y vit, et NULLE PART ailleurs.

POURQUOI DU SQLITE DIRECT, ET NON L’ORM DE L’APPLICATION
--------------------------------------------------------
L’application ouvre la base de l’espace actif. Lire l’annuaire par ce même
chemin reproduirait le problème qu’on résout : on ne saurait pas quelle base
ouvrir. Ce module parle donc `sqlite3` directement, sans contexte applicatif.

LES TROIS FICHIERS PARTAGÉS DE L’INSTANCE
-----------------------------------------
    instance/annuaire.db          ce module : comptes, espaces, demandes, sessions, facturation
    instance/tickets.db           tickets.py : échanges client ↔ éditeur
    instance/clients/<cle>.sqlite3  la base de chaque ménage (le « tenant »)
    instance/backups/<cle>/       les sauvegardes de chaque ménage
"""
from __future__ import annotations

import os
import re
import secrets
import sqlite3
from datetime import datetime

from werkzeug.security import check_password_hash, generate_password_hash

# Dossier de l’instance : réglé par app.py au démarrage.
# La variable GESTIMENAGE_ANNUAIRE permet de désigner un annuaire ailleurs
# (tests, dépannage) ; c’est le seul réglage utile ici.
_DOSSIER: dict = {"db_dir": None}

# Clé d’espace : sert à construire un NOM DE FICHIER. Un motif strict est la
# première défense contre une traversée de répertoire (« ../../clients ») ; il
# s’applique AUSSI à la lecture, pas seulement à la création.
CLE_VALIDE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,32}$")

EMAIL_VALIDE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")

ROLE_SUPER_ADMIN = "super-admin"
ROLE_GESTIONNAIRE = "gestionnaire"
ROLES = (ROLE_SUPER_ADMIN, ROLE_GESTIONNAIRE)

STATUT_ESPACE_ACTIF = "actif"
STATUT_ESPACE_SUSPENDU = "suspendu"
STATUTS_ESPACE = {
    STATUT_ESPACE_ACTIF: "Actif",
    STATUT_ESPACE_SUSPENDU: "Suspendu",
}

STATUT_DEMANDE_ATTENTE = "attente"
STATUT_DEMANDE_VALIDEE = "validee"
STATUT_DEMANDE_REFUSEE = "refusee"
STATUTS_DEMANDE = {
    STATUT_DEMANDE_ATTENTE: "En attente",
    STATUT_DEMANDE_VALIDEE: "Acceptée",
    STATUT_DEMANDE_REFUSEE: "Refusée",
}

CYCLES_FACTURATION = {"mensuel": "Mensuel", "annuel": "Annuel"}


class ErreurAnnuaire(Exception):
    """Refus métier : clé invalide, e-mail déjà pris, valeur hors bornes."""


def configure(db_dir) -> None:
    """Indique le dossier qui contient l’annuaire (le dossier de la base)."""
    _DOSSIER["db_dir"] = str(db_dir)


def _dossier() -> str:
    override = os.environ.get("GESTIMENAGE_ANNUAIRE", "").strip()
    if override:
        return os.path.dirname(os.path.abspath(override))
    return _DOSSIER["db_dir"] or os.path.dirname(os.path.abspath(__file__))


def chemin() -> str:
    """Chemin absolu de l’annuaire (fichier `annuaire.db`)."""
    override = os.environ.get("GESTIMENAGE_ANNUAIRE", "").strip()
    if override:
        return os.path.abspath(override)
    return os.path.join(_dossier(), "annuaire.db")


def existe() -> bool:
    """L’annuaire existe-t-il ? (lecture pure : ne crée rien)

    C’est ce qui active le multi-clients : tant qu’aucun annuaire n’existe,
    l’application reste dans son fonctionnement historique (un seul ménage).
    """
    return os.path.isfile(chemin())


def dossier_clients() -> str:
    return os.path.join(_dossier(), "clients")


def chemin_base(cle: str) -> str:
    """Fichier de la base d’un espace. La clé est validée AVANT de bâtir le chemin."""
    if not cle_valide(cle):
        raise ErreurAnnuaire("Clé d’espace invalide.")
    return os.path.join(dossier_clients(), "%s.sqlite3" % cle)


def dossier_sauvegardes(cle: str) -> str:
    if not cle_valide(cle):
        raise ErreurAnnuaire("Clé d’espace invalide.")
    return os.path.join(_dossier(), "backups", cle)


# ======================================================================
# CONNEXION
# ======================================================================

SCHEMA = """
CREATE TABLE IF NOT EXISTS societes (
    cle      TEXT PRIMARY KEY,
    nom      TEXT NOT NULL,
    statut   TEXT NOT NULL DEFAULT 'actif',
    notes    TEXT NOT NULL DEFAULT '',
    cree_le  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS comptes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    societe_cle     TEXT NOT NULL DEFAULT '',
    email           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash   TEXT NOT NULL DEFAULT '',
    role            TEXT NOT NULL DEFAULT 'gestionnaire',
    actif           INTEGER NOT NULL DEFAULT 1,
    cree_le         TEXT NOT NULL,
    dernier_acces_le TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS demandes (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    email     TEXT NOT NULL,
    nom       TEXT NOT NULL DEFAULT '',
    foyer     TEXT NOT NULL DEFAULT '',
    message   TEXT NOT NULL DEFAULT '',
    statut    TEXT NOT NULL DEFAULT 'attente',
    cree_le   TEXT NOT NULL,
    traite_le TEXT NOT NULL DEFAULT '',
    note      TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sessions (
    jeton       TEXT PRIMARY KEY,
    compte_id   INTEGER NOT NULL,
    cree_le     TEXT NOT NULL,
    revoque_le  TEXT NOT NULL DEFAULT '',
    user_agent  TEXT NOT NULL DEFAULT '',
    ip          TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS abonnements (
    societe_cle        TEXT PRIMARY KEY,
    formule            TEXT NOT NULL DEFAULT '',
    montant            REAL NOT NULL DEFAULT 0,
    cycle              TEXT NOT NULL DEFAULT 'mensuel',
    debut              TEXT NOT NULL DEFAULT '',
    prochaine_echeance TEXT NOT NULL DEFAULT '',
    statut             TEXT NOT NULL DEFAULT 'actif',
    notes              TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS versements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    societe_cle TEXT NOT NULL,
    date        TEXT NOT NULL,
    montant     REAL NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    cree_le     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_comptes_societe ON comptes(societe_cle);
CREATE INDEX IF NOT EXISTS idx_sessions_compte ON sessions(compte_id);
CREATE INDEX IF NOT EXISTS idx_versements_societe ON versements(societe_cle);
"""


def _maintenant() -> str:
    """Horodatage à la seconde, lisible. Les tris de tickets utilisent la microseconde (tickets.py)."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def connexion() -> sqlite3.Connection:
    """Ouvre l’annuaire, en créant le schéma s’il manque.

    ⚠️ Le schéma est créé À L’OUVERTURE et pas seulement au démarrage : la
    première demande d’accès ne doit pas tomber sur « no such table ».
    """
    dossier = _dossier()
    os.makedirs(dossier, exist_ok=True)
    base = sqlite3.connect(chemin(), timeout=10)
    base.row_factory = sqlite3.Row
    base.execute("PRAGMA journal_mode=WAL")
    base.execute("PRAGMA busy_timeout=5000")
    base.executescript(SCHEMA)
    return base


# ======================================================================
# VALIDATION & NORMALISATION
# ======================================================================

def cle_valide(cle) -> bool:
    return bool(CLE_VALIDE.match(str(cle or "")))


def cle_depuis_nom(nom: str) -> str:
    """Clé technique déduite d’un nom : « Famille Dupont » → « famille-dupont »."""
    import unicodedata

    texte = unicodedata.normalize("NFD", str(nom or "")).encode("ascii", "ignore").decode()
    texte = re.sub(r"[^a-zA-Z0-9]+", "-", texte).strip("-").lower()
    texte = texte[:32].strip("-")
    return texte or "espace"


def normaliser_email(email) -> str:
    return str(email or "").strip().lower()


def email_valide(email) -> bool:
    return bool(EMAIL_VALIDE.match(normaliser_email(email)))


def mot_de_passe_valide(password: str) -> bool:
    return isinstance(password, str) and len(password) >= 12


def empreinte(password: str) -> str:
    return generate_password_hash(password, method="scrypt")


# ======================================================================
# ESPACES (CLIENTS)
# ======================================================================

def societes_lister() -> list[dict]:
    if not existe():
        return []
    base = connexion()
    try:
        lignes = base.execute("SELECT * FROM societes ORDER BY nom COLLATE NOCASE").fetchall()
        return [dict(ligne) for ligne in lignes]
    finally:
        base.close()


def societe(cle) -> dict | None:
    if not existe() or not cle_valide(cle):
        return None
    base = connexion()
    try:
        ligne = base.execute("SELECT * FROM societes WHERE cle = ?", (cle,)).fetchone()
        return dict(ligne) if ligne else None
    finally:
        base.close()


def societe_creer(cle: str, nom: str, notes: str = "") -> dict:
    cle = str(cle or "").strip().lower()
    if not cle_valide(cle):
        raise ErreurAnnuaire(
            "Clé d’espace invalide : lettres minuscules, chiffres, tiret et souligné uniquement (32 caractères maximum).")
    nom = str(nom or "").strip()[:120]
    if not nom:
        raise ErreurAnnuaire("Donnez un nom à l’espace (le nom du ménage ou du client).")
    base = connexion()
    try:
        if base.execute("SELECT 1 FROM societes WHERE cle = ?", (cle,)).fetchone():
            raise ErreurAnnuaire("Cette clé d’espace est déjà utilisée.")
        base.execute("INSERT INTO societes(cle, nom, statut, notes, cree_le) VALUES (?, ?, ?, ?, ?)",
                     (cle, nom, STATUT_ESPACE_ACTIF, str(notes or "")[:400], _maintenant()))
        base.commit()
    finally:
        base.close()
    os.makedirs(dossier_clients(), exist_ok=True)
    os.makedirs(dossier_sauvegardes(cle), exist_ok=True)
    return societe(cle)


def societe_statut(cle: str, statut: str) -> dict:
    if statut not in STATUTS_ESPACE:
        raise ErreurAnnuaire("Statut d’espace inconnu.")
    base = connexion()
    try:
        if not base.execute("SELECT 1 FROM societes WHERE cle = ?", (cle,)).fetchone():
            raise ErreurAnnuaire("Espace introuvable.")
        base.execute("UPDATE societes SET statut = ? WHERE cle = ?", (statut, cle))
        base.commit()
    finally:
        base.close()
    return societe(cle)


def societe_renommer(cle: str, nom: str, notes: str | None = None) -> dict:
    nom = str(nom or "").strip()[:120]
    if not nom:
        raise ErreurAnnuaire("Donnez un nom à l’espace.")
    base = connexion()
    try:
        if not base.execute("SELECT 1 FROM societes WHERE cle = ?", (cle,)).fetchone():
            raise ErreurAnnuaire("Espace introuvable.")
        if notes is None:
            base.execute("UPDATE societes SET nom = ? WHERE cle = ?", (nom, cle))
        else:
            base.execute("UPDATE societes SET nom = ?, notes = ? WHERE cle = ?",
                         (nom, str(notes)[:400], cle))
        base.commit()
    finally:
        base.close()
    return societe(cle)


def societe_supprimer(cle: str) -> None:
    """Retire l’espace de l’annuaire ET ses comptes. Les fichiers restent sur disque.

    ⚠️ LES FICHIERS DE DONNÉES NE SONT PAS SUPPRIMÉS ICI. Supprimer une base
    cliente est irréversible : le fichier doit d’abord être exporté (copie),
    et c’est l’appelant (écran d’administration) qui décide ensuite quoi faire
    des fichiers. Cette fonction ne retire que ce qui empêcherait de recréer
    la même clé.
    """
    base = connexion()
    try:
        base.execute("DELETE FROM comptes WHERE societe_cle = ?", (cle,))
        base.execute("DELETE FROM sessions WHERE compte_id NOT IN (SELECT id FROM comptes)")
        base.execute("DELETE FROM societes WHERE cle = ?", (cle,))
        base.commit()
    finally:
        base.close()


# ======================================================================
# COMPTES
# ======================================================================

def _compte_public(ligne) -> dict | None:
    if ligne is None:
        return None
    compte = dict(ligne)
    compte.pop("password_hash", None)
    return compte


def comptes_lister(societe_cle: str | None = None) -> list[dict]:
    if not existe():
        return []
    base = connexion()
    try:
        if societe_cle is None:
            lignes = base.execute(
                "SELECT * FROM comptes ORDER BY societe_cle, email COLLATE NOCASE").fetchall()
        else:
            lignes = base.execute(
                "SELECT * FROM comptes WHERE societe_cle = ? ORDER BY email COLLATE NOCASE",
                (societe_cle,)).fetchall()
        return [_compte_public(ligne) for ligne in lignes]
    finally:
        base.close()


def compte_par_email(email) -> dict | None:
    """Compte complet (empreinte comprise), pour vérifier un mot de passe."""
    if not existe():
        return None
    base = connexion()
    try:
        ligne = base.execute("SELECT * FROM comptes WHERE email = ?",
                             (normaliser_email(email),)).fetchone()
        return dict(ligne) if ligne else None
    finally:
        base.close()


def compte(compte_id: int) -> dict | None:
    if not existe():
        return None
    base = connexion()
    try:
        ligne = base.execute("SELECT * FROM comptes WHERE id = ?", (compte_id,)).fetchone()
        return _compte_public(ligne)
    finally:
        base.close()


def compte_creer(societe_cle: str, email: str, password: str,
                 role: str = ROLE_GESTIONNAIRE) -> dict:
    """Crée un compte. Un super-admin n’est rattaché à aucun espace (societe_cle vide)."""
    if not mot_de_passe_valide(password):
        raise ErreurAnnuaire("Le mot de passe doit contenir au moins 12 caractères.")
    return compte_creer_empreinte(societe_cle, email, empreinte(password), role)


def compte_creer_empreinte(societe_cle: str, email: str, password_hash: str,
                           role: str = ROLE_GESTIONNAIRE) -> dict:
    """Crée un compte à partir d’une empreinte DÉJÀ calculée.

    Sert à la migration depuis l’installation mono-ménage : son mot de passe
    existant est repris tel quel (même format scrypt), sans jamais le connaître
    ni le redemander. Le mot de passe n’est pas validé ici (on ne l’a pas) ;
    seule la présence d’une empreinte est exigée.
    """
    email = normaliser_email(email)
    if not email_valide(email):
        raise ErreurAnnuaire("L’adresse e-mail n’est pas valide.")
    if role not in ROLES:
        raise ErreurAnnuaire("Rôle inconnu.")
    if role == ROLE_GESTIONNAIRE and not cle_valide(societe_cle):
        raise ErreurAnnuaire("Un gestionnaire doit être rattaché à un espace.")
    if not str(password_hash or "").strip():
        raise ErreurAnnuaire("L’empreinte du mot de passe est manquante.")
    if societe_cle and not societe(societe_cle):
        raise ErreurAnnuaire("L’espace indiqué est introuvable.")
    base = connexion()
    try:
        if base.execute("SELECT 1 FROM comptes WHERE email = ?", (email,)).fetchone():
            raise ErreurAnnuaire("Cette adresse e-mail est déjà utilisée par un autre compte.")
        base.execute(
            "INSERT INTO comptes(societe_cle, email, password_hash, role, actif, cree_le) "
            "VALUES (?, ?, ?, ?, 1, ?)",
            (societe_cle or "", email, str(password_hash).strip(), role, _maintenant()))
        base.commit()
    finally:
        base.close()
    return compte_par_email(email)


def compte_verifier_mot_de_passe(compte_dict: dict, password: str) -> bool:
    if not compte_dict or not compte_dict.get("password_hash"):
        return False
    try:
        return check_password_hash(compte_dict["password_hash"], password)
    except Exception:
        return False


def compte_maj_mot_de_passe(compte_id: int, password: str) -> None:
    if not mot_de_passe_valide(password):
        raise ErreurAnnuaire("Le mot de passe doit contenir au moins 12 caractères.")
    base = connexion()
    try:
        base.execute("UPDATE comptes SET password_hash = ? WHERE id = ?",
                     (empreinte(password), compte_id))
        base.commit()
    finally:
        base.close()


def compte_actif(compte_id: int, actif: bool) -> None:
    base = connexion()
    try:
        base.execute("UPDATE comptes SET actif = ? WHERE id = ?", (1 if actif else 0, compte_id))
        if not actif:
            base.execute(
                "UPDATE sessions SET revoque_le = ? WHERE compte_id = ? AND revoque_le = ''",
                (_maintenant(), compte_id))
            base.execute("UPDATE comptes SET dernier_acces_le = dernier_acces_le WHERE id = ?", (compte_id,))
        base.commit()
    finally:
        base.close()


def compte_supprimer(compte_id: int) -> None:
    base = connexion()
    try:
        base.execute("DELETE FROM sessions WHERE compte_id = ?", (compte_id,))
        base.execute("DELETE FROM comptes WHERE id = ?", (compte_id,))
        base.commit()
    finally:
        base.close()


def compte_toucher_acces(compte_id: int) -> None:
    base = connexion()
    try:
        base.execute("UPDATE comptes SET dernier_acces_le = ? WHERE id = ?",
                     (_maintenant(), compte_id))
        base.commit()
    finally:
        base.close()


def compte_par_societe(cle: str) -> list[dict]:
    return comptes_lister(cle)


# ======================================================================
# SESSIONS (registre : révocation possible)
# ======================================================================

def session_creer(compte_id: int, user_agent: str = "", ip: str = "") -> str:
    jeton = secrets.token_urlsafe(32)
    base = connexion()
    try:
        base.execute(
            "INSERT INTO sessions(jeton, compte_id, cree_le, user_agent, ip) VALUES (?, ?, ?, ?, ?)",
            (jeton, compte_id, _maintenant(), str(user_agent or "")[:200], str(ip or "")[:60]))
        base.commit()
    finally:
        base.close()
    return jeton


def session_compte(jeton: str) -> dict | None:
    """Compte associé à un jeton de session encore valide, sinon None."""
    if not existe() or not jeton:
        return None
    base = connexion()
    try:
        ligne = base.execute(
            "SELECT c.*, s.jeton AS session_jeton, s.revoque_le AS session_revoquee "
            "FROM sessions s JOIN comptes c ON c.id = s.compte_id WHERE s.jeton = ?",
            (str(jeton),)).fetchone()
        if not ligne:
            return None
        if str(ligne["session_revoquee"] or ""):
            return None
        if not int(ligne["actif"] or 0):
            return None
        compte_dict = dict(ligne)
        compte_dict.pop("password_hash", None)
        compte_dict["session_jeton"] = ligne["session_jeton"]
        return compte_dict
    finally:
        base.close()


def session_revoquer(jeton: str) -> None:
    if not existe() or not jeton:
        return
    base = connexion()
    try:
        base.execute("UPDATE sessions SET revoque_le = ? WHERE jeton = ? AND revoque_le = ''",
                     (_maintenant(), str(jeton)))
        base.commit()
    finally:
        base.close()


def sessions_revoquer_compte(compte_id: int, sauf_jeton: str = "") -> int:
    base = connexion()
    try:
        requete = "UPDATE sessions SET revoque_le = ? WHERE compte_id = ? AND revoque_le = ''"
        valeurs: list = [_maintenant(), compte_id]
        if sauf_jeton:
            requete += " AND jeton <> ?"
            valeurs.append(sauf_jeton)
        base.execute(requete, valeurs)
        base.commit()
        return base.total_changes
    finally:
        base.close()


def sessions_revoquer_societe(cle: str) -> int:
    base = connexion()
    try:
        base.execute(
            "UPDATE sessions SET revoque_le = ? WHERE revoque_le = '' AND compte_id IN "
            "(SELECT id FROM comptes WHERE societe_cle = ?)", (_maintenant(), cle))
        base.commit()
        return base.total_changes
    finally:
        base.close()


def sessions_actives() -> int:
    if not existe():
        return 0
    base = connexion()
    try:
        return int(base.execute(
            "SELECT COUNT(*) FROM sessions s JOIN comptes c ON c.id = s.compte_id "
            "WHERE s.revoque_le = '' AND c.actif = 1").fetchone()[0])
    finally:
        base.close()


# ======================================================================
# DEMANDES D’ACCÈS (« je voudrais un espace »)
# ======================================================================

def demande_creer(email: str, nom: str = "", foyer: str = "", message: str = "") -> dict:
    """Enregistre une demande d’espace, déposée depuis l’écran de connexion.

    ⚠️ Elle n’ouvre AUCUN accès : c’est l’éditeur qui décide, en acceptant ou
    en refusant. Une demande n’est pas un compte.
    """
    email = normaliser_email(email)
    if not email_valide(email):
        raise ErreurAnnuaire("Indiquez une adresse e-mail valide : c’est elle qui recevra les accès.")
    nom = str(nom or "").strip()[:120]
    foyer = str(foyer or "").strip()[:120]
    message = str(message or "").strip()[:2000]
    base = connexion()
    try:
        if base.execute("SELECT 1 FROM demandes WHERE email = ? AND statut = 'attente'",
                        (email,)).fetchone():
            raise ErreurAnnuaire("Une demande est déjà en attente pour cette adresse e-mail.")
        curseur = base.execute(
            "INSERT INTO demandes(email, nom, foyer, message, statut, cree_le) "
            "VALUES (?, ?, ?, ?, 'attente', ?)", (email, nom, foyer, message, _maintenant()))
        base.commit()
        identifiant = curseur.lastrowid
    finally:
        base.close()
    return demande(identifiant)


def demande(identifiant: int) -> dict | None:
    if not existe():
        return None
    base = connexion()
    try:
        ligne = base.execute("SELECT * FROM demandes WHERE id = ?", (identifiant,)).fetchone()
        return dict(ligne) if ligne else None
    finally:
        base.close()


def demandes_lister(statut: str | None = None) -> list[dict]:
    if not existe():
        return []
    base = connexion()
    try:
        if statut:
            lignes = base.execute(
                "SELECT * FROM demandes WHERE statut = ? ORDER BY cree_le DESC, id DESC",
                (statut,)).fetchall()
        else:
            lignes = base.execute(
                "SELECT * FROM demandes ORDER BY CASE statut WHEN 'attente' THEN 0 WHEN 'validee' THEN 1 "
                "ELSE 2 END, cree_le DESC, id DESC").fetchall()
        return [dict(ligne) for ligne in lignes]
    finally:
        base.close()


def demande_statut(identifiant: int, statut: str, note: str = "") -> dict:
    if statut not in STATUTS_DEMANDE:
        raise ErreurAnnuaire("Statut de demande inconnu.")
    base = connexion()
    try:
        if not base.execute("SELECT 1 FROM demandes WHERE id = ?", (identifiant,)).fetchone():
            raise ErreurAnnuaire("Demande introuvable.")
        base.execute("UPDATE demandes SET statut = ?, traite_le = ?, note = ? WHERE id = ?",
                     (statut, _maintenant(), str(note or "")[:400], identifiant))
        base.commit()
    finally:
        base.close()
    return demande(identifiant)


# ======================================================================
# FACTURATION (abonnement par espace + versements)
# ======================================================================

def abonnements_lister() -> list[dict]:
    if not existe():
        return []
    base = connexion()
    try:
        lignes = base.execute("SELECT * FROM abonnements").fetchall()
        return [dict(ligne) for ligne in lignes]
    finally:
        base.close()


def abonnement(cle: str) -> dict:
    """Abonnement d’un espace, ou valeurs par défaut « non défini »."""
    if existe():
        base = connexion()
        try:
            ligne = base.execute("SELECT * FROM abonnements WHERE societe_cle = ?", (cle,)).fetchone()
            if ligne:
                return dict(ligne)
        finally:
            base.close()
    return {"societe_cle": cle, "formule": "", "montant": 0.0, "cycle": "mensuel",
            "debut": "", "prochaine_echeance": "", "statut": "actif", "notes": ""}


def abonnement_enregistrer(cle: str, *, formule: str, montant: float, cycle: str,
                           debut: str = "", prochaine_echeance: str = "", statut: str = "actif",
                           notes: str = "") -> dict:
    if not societe(cle):
        raise ErreurAnnuaire("Espace introuvable.")
    if cycle not in CYCLES_FACTURATION:
        raise ErreurAnnuaire("Choisissez un cycle de facturation mensuel ou annuel.")
    try:
        montant = round(float(montant), 2)
    except (TypeError, ValueError):
        raise ErreurAnnuaire("Le montant de l’abonnement doit être un nombre.")
    if montant < 0:
        raise ErreurAnnuaire("Le montant de l’abonnement ne peut pas être négatif.")
    if statut not in ("actif", "impaye", "suspendu"):
        raise ErreurAnnuaire("Statut d’abonnement inconnu.")
    base = connexion()
    try:
        base.execute(
            "INSERT INTO abonnements(societe_cle, formule, montant, cycle, debut, prochaine_echeance, statut, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(societe_cle) DO UPDATE SET formule=excluded.formule, montant=excluded.montant, "
            "cycle=excluded.cycle, debut=excluded.debut, prochaine_echeance=excluded.prochaine_echeance, "
            "statut=excluded.statut, notes=excluded.notes",
            (cle, str(formule or "")[:120], montant, cycle, str(debut or "")[:10],
             str(prochaine_echeance or "")[:10], statut, str(notes or "")[:400]))
        base.commit()
    finally:
        base.close()
    return abonnement(cle)


def versement_ajouter(cle: str, date: str, montant: float, note: str = "") -> dict:
    if not societe(cle):
        raise ErreurAnnuaire("Espace introuvable.")
    try:
        montant = round(float(montant), 2)
    except (TypeError, ValueError):
        raise ErreurAnnuaire("Le montant du versement doit être un nombre.")
    if montant <= 0:
        raise ErreurAnnuaire("Le montant du versement doit être positif.")
    date = str(date or "").strip()[:10] or _maintenant()[:10]
    base = connexion()
    try:
        curseur = base.execute(
            "INSERT INTO versements(societe_cle, date, montant, note, cree_le) VALUES (?, ?, ?, ?, ?)",
            (cle, date, montant, str(note or "")[:300], _maintenant()))
        base.commit()
        identifiant = curseur.lastrowid
    finally:
        base.close()
    return versement(identifiant)


def versement(identifiant: int) -> dict | None:
    base = connexion()
    try:
        ligne = base.execute("SELECT * FROM versements WHERE id = ?", (identifiant,)).fetchone()
        return dict(ligne) if ligne else None
    finally:
        base.close()


def versements(cle: str | None = None) -> list[dict]:
    if not existe():
        return []
    base = connexion()
    try:
        if cle:
            lignes = base.execute(
                "SELECT * FROM versements WHERE societe_cle = ? ORDER BY date DESC, id DESC",
                (cle,)).fetchall()
        else:
            lignes = base.execute(
                "SELECT * FROM versements ORDER BY date DESC, id DESC").fetchall()
        return [dict(ligne) for ligne in lignes]
    finally:
        base.close()


def versement_supprimer(identifiant: int) -> None:
    base = connexion()
    try:
        base.execute("DELETE FROM versements WHERE id = ?", (identifiant,))
        base.commit()
    finally:
        base.close()


def facturation_resume() -> dict:
    """Vue d’ensemble pour l’écran d’administration : MRR, encaissé, impayés."""
    abonnements = abonnements_lister()
    versements_total = 0.0
    if existe():
        base = connexion()
        try:
            versements_total = round(float(
                base.execute("SELECT COALESCE(SUM(montant), 0) FROM versements").fetchone()[0]), 2)
        finally:
            base.close()
    mrr = 0.0
    for item in abonnements:
        if item.get("statut") == "actif":
            montant = float(item.get("montant") or 0)
            mrr += montant if item.get("cycle") == "mensuel" else montant / 12.0
    return {"abonnements": len(abonnements), "mrr": round(mrr, 2),
            "encaisse": versements_total}


# ======================================================================
# STATISTIQUES (tableau de bord d’administration)
# ======================================================================

def _taille_fichier(chemin_fichier: str) -> int:
    try:
        return os.path.getsize(chemin_fichier)
    except OSError:
        return 0


def taille_base(cle: str) -> int:
    try:
        return _taille_fichier(chemin_base(cle))
    except ErreurAnnuaire:
        return 0


def resume_espace(cle: str) -> dict:
    """Fiche résumée d’un espace pour la liste d’administration."""
    societe_dict = societe(cle)
    if not societe_dict:
        return {}
    # Un espace peut n’avoir qu’un compte super-admin (cas d’une installation
    # migrée depuis le mono-ménage) : on liste TOUS les comptes rattachés, sinon
    # l’administration annoncerait « aucun compte » pour un espace bien vivant.
    tous = comptes_lister(cle)
    gestionnaires = [item for item in tous if item.get("role") == ROLE_GESTIONNAIRE]
    abonnement_dict = abonnement(cle)
    base_chemin = chemin_base(cle)
    return {
        **societe_dict,
        "comptes": [item["email"] for item in tous],
        "compte_principal": (gestionnaires[0]["email"] if gestionnaires
                             else (tous[0]["email"] if tous else "")),
        "dernier_acces": max([item.get("dernier_acces_le") or "" for item in tous] or [""]),
        "taille": _taille_fichier(base_chemin),
        "base_existe": os.path.isfile(base_chemin),
        "abonnement": abonnement_dict,
    }


def stats() -> dict:
    """Chiffres du tableau de bord d’administration."""
    societes = societes_lister()
    actifs = [item for item in societes if item.get("statut") == STATUT_ESPACE_ACTIF]
    demandes_attente = [item for item in demandes_lister(STATUT_DEMANDE_ATTENTE)]
    facturation = facturation_resume()
    return {
        "espaces": len(societes),
        "espaces_actifs": len(actifs),
        "espaces_suspendus": len(societes) - len(actifs),
        "comptes": len([item for item in comptes_lister() if item.get("actif")]),
        "demandes_attente": len(demandes_attente),
        "sessions_actives": sessions_actives(),
        "mrr": facturation["mrr"],
        "encaisse": facturation["encaisse"],
    }
