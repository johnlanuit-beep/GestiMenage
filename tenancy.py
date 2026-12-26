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

import calendar
import json
import os
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta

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

CYCLES_FACTURATION = {"mensuel": "Mensuel", "trimestriel": "Trimestriel", "semestriel": "Semestriel",
                      "annuel": "Annuel"}
# Nombre de mois entre deux échéances, pour chaque cycle.
MOIS_CYCLE = {"mensuel": 1, "trimestriel": 3, "semestriel": 6, "annuel": 12}

STATUTS_ABONNEMENT = {"actif": "Actif", "impaye": "Impayé", "suspendu": "Suspendu"}
MOYENS_PAIEMENT = {"virement": "Virement", "prelevement": "Prélèvement", "especes": "Espèces / remise",
                   "autre": "Autre"}

# Niveaux de relance, du plus doux au plus formel.
NIVEAUX_RELANCE = {1: "Relance amiable", 2: "Rappel ferme", 3: "Mise en demeure"}
# Délai laissé au client pour régler, en jours (sert au texte et à la date limite).
DELAI_RELANCE_JOURS = {1: 15, 2: 10, 3: 8}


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
    notes              TEXT NOT NULL DEFAULT '',
    mode_paiement      TEXT NOT NULL DEFAULT '',
    communication      TEXT NOT NULL DEFAULT ''
);

-- Historique des tarifs : un changement de montant (ou de cycle) n’écrase pas
-- les échéances passées, il ouvre une nouvelle période à partir de `date_effet`.
CREATE TABLE IF NOT EXISTS abonnement_tarifs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    societe_cle TEXT NOT NULL,
    date_effet  TEXT NOT NULL,
    formule     TEXT NOT NULL DEFAULT '',
    montant     REAL NOT NULL DEFAULT 0,
    cycle       TEXT NOT NULL DEFAULT 'mensuel',
    note        TEXT NOT NULL DEFAULT '',
    cree_le     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS versements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    societe_cle TEXT NOT NULL,
    date        TEXT NOT NULL,
    montant     REAL NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    cree_le     TEXT NOT NULL,
    moyen       TEXT NOT NULL DEFAULT '',
    reference   TEXT NOT NULL DEFAULT ''
);

-- Journal des relances : ce qui a été rédigé, quand, pour quel montant.
CREATE TABLE IF NOT EXISTS relances (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    societe_cle  TEXT NOT NULL,
    date         TEXT NOT NULL,
    niveau       INTEGER NOT NULL DEFAULT 1,
    support      TEXT NOT NULL DEFAULT 'email',
    destinataire TEXT NOT NULL DEFAULT '',
    objet        TEXT NOT NULL DEFAULT '',
    texte        TEXT NOT NULL DEFAULT '',
    montant_du   REAL NOT NULL DEFAULT 0,
    envoye       INTEGER NOT NULL DEFAULT 0,
    cree_le      TEXT NOT NULL
);

-- Réglages de l’éditeur (expéditeur des relances, SMTP d’envoi) : ils ne
-- dépendent d’aucun espace et vivent donc dans l’annuaire.
CREATE TABLE IF NOT EXISTS parametres (
    cle    TEXT PRIMARY KEY,
    valeur TEXT NOT NULL DEFAULT '',
    maj_le TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_comptes_societe ON comptes(societe_cle);
CREATE INDEX IF NOT EXISTS idx_sessions_compte ON sessions(compte_id);
CREATE INDEX IF NOT EXISTS idx_versements_societe ON versements(societe_cle);
CREATE INDEX IF NOT EXISTS idx_tarifs_societe ON abonnement_tarifs(societe_cle, date_effet);
CREATE INDEX IF NOT EXISTS idx_relances_societe ON relances(societe_cle, date);
"""

# Colonnes ajoutées après coup : `CREATE TABLE IF NOT EXISTS` ne touche pas une
# table déjà en place, il faut donc les ajouter explicitement (bases existantes).
COLONNES_AJOUTEES = (
    ("abonnements", "mode_paiement", "TEXT NOT NULL DEFAULT ''"),
    ("abonnements", "communication", "TEXT NOT NULL DEFAULT ''"),
    ("versements", "moyen", "TEXT NOT NULL DEFAULT ''"),
    ("versements", "reference", "TEXT NOT NULL DEFAULT ''"),
)


def _migrer(base: sqlite3.Connection) -> None:
    """Ajoute les colonnes manquantes aux tables déjà existantes (idempotent)."""
    for table, colonne, definition in COLONNES_AJOUTEES:
        try:
            existantes = {ligne[1] for ligne in base.execute("PRAGMA table_info(%s)" % table).fetchall()}
            if colonne not in existantes:
                base.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, colonne, definition))
        except sqlite3.Error:
            # Une table absente ou un verrou : le schéma complet est déjà créé
            # par executescript, on n’interrompt pas l’ouverture de l’annuaire.
            continue
    base.commit()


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
    _migrer(base)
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
# FACTURATION : abonnement, tarifs, échéancier, paiements, relances
# ======================================================================

def _aujourdhui() -> str:
    return date.today().isoformat()


STATUTS_ECHEANCE = {
    "paye": "Payée",
    "partiel": "Partiellement payée",
    "retard": "En retard",
    "attente": "À échoir",
    "aucun": "Sans montant",
}


def _date_iso(valeur, libelle: str = "La date") -> str:
    """Normalise une date AAAA-MM-JJ (vide accepté) et refuse le reste."""
    texte_date = str(valeur or "").strip()[:10]
    if not texte_date:
        return ""
    try:
        return datetime.strptime(texte_date, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ErreurAnnuaire(f"{libelle} doit être au format AAAA-MM-JJ.")


def _ajouter_mois(date_iso: str, mois: int) -> str:
    """Date + N mois, le jour étant ramené au dernier jour du mois si besoin (31 → 30)."""
    base = datetime.strptime(date_iso[:10], "%Y-%m-%d").date()
    total = base.month - 1 + mois
    annee = base.year + total // 12
    mois_cible = total % 12 + 1
    jour = min(base.day, calendar.monthrange(annee, mois_cible)[1])
    return date(annee, mois_cible, jour).isoformat()


def _jours_entre(debut_iso: str, fin_iso: str) -> int:
    try:
        return (datetime.strptime(fin_iso[:10], "%Y-%m-%d").date()
                - datetime.strptime(debut_iso[:10], "%Y-%m-%d").date()).days
    except ValueError:
        return 0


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
    return {"societe_cle": cle, "formule": "", "montant": 0.0, "cycle": "mensuel", "debut": "",
            "prochaine_echeance": "", "statut": "actif", "notes": "", "mode_paiement": "",
            "communication": ""}


def tarifs(cle: str) -> list[dict]:
    """Historique des tarifs d’un espace, du plus ancien au plus récent.

    Chaque ligne est une PÉRIODE tarifaire : elle prend effet à `date_effet` et
    court jusqu’à la ligne suivante. C’est ce qui permet de changer le montant
    d’un abonnement en cours sans réécrire les échéances déjà passées.
    """
    if not existe():
        return []
    base = connexion()
    try:
        lignes = base.execute(
            "SELECT * FROM abonnement_tarifs WHERE societe_cle = ? ORDER BY date_effet ASC, id ASC",
            (cle,)).fetchall()
        return [dict(ligne) for ligne in lignes]
    finally:
        base.close()


def tarifs_effectifs(cle: str, abo: dict | None = None) -> list[dict]:
    """Tarifs utilisables pour les calculs, même sans période historisée.

    Un abonnement enregistré AVANT l’historique des tarifs (ou repris d’une
    version antérieure) n’a aucune ligne dans `abonnement_tarifs`. Sans ce
    repli, son échéancier serait vide et la tuile annoncerait « à jour » à
    tort. On synthétise donc sa période courante à partir de l’abonnement
    lui-même — sans rien écrire en base.
    """
    liste = tarifs(cle)
    if liste:
        return liste
    abo = abo if abo is not None else abonnement(cle)
    montant = round(float(abo.get("montant") or 0), 2)
    if montant <= 0:
        return []
    date_effet = (str(abo.get("debut") or "")[:10]
                  or str(abo.get("prochaine_echeance") or "")[:10]
                  or _aujourdhui())
    return [{
        "id": 0, "societe_cle": cle, "date_effet": date_effet,
        "formule": abo.get("formule") or "", "montant": montant,
        "cycle": abo.get("cycle") or "mensuel", "note": "", "cree_le": "",
        "implicite": True,
    }]


def tarif_a(cle: str, date_iso: str, liste: list[dict] | None = None) -> dict:
    """Tarif en vigueur à une date donnée (dernier tarif pris effet avant elle)."""
    lignes = liste if liste is not None else tarifs_effectifs(cle)
    if not lignes:
        return {}
    choisi = lignes[0]
    for ligne in lignes:
        if str(ligne.get("date_effet") or "") <= str(date_iso or "")[:10]:
            choisi = ligne
        else:
            break
    return choisi


def _enregistrer_tarif(cle: str, formule: str, montant: float, cycle: str, date_effet: str) -> bool:
    """Ajoute une période tarifaire SI le tarif a changé (ou s’il n’en existe aucune).

    Rend True quand une ligne a été ajoutée. Un enregistrement sans changement
    de montant, de cycle ni de formule ne crée aucun bruit dans l’historique.
    """
    effet = _date_iso(date_effet, "La date d’effet") or _aujourdhui()
    base = connexion()
    try:
        lignes = base.execute(
            "SELECT * FROM abonnement_tarifs WHERE societe_cle = ? ORDER BY date_effet ASC, id ASC",
            (cle,)).fetchall()
        if lignes:
            derniere = dict(lignes[-1])
            inchange = (round(float(derniere.get("montant") or 0), 2) == round(float(montant), 2)
                        and str(derniere.get("cycle") or "") == cycle
                        and str(derniere.get("formule") or "") == (formule or ""))
            if inchange:
                return False
            # Un tarif ne peut pas prendre effet avant celui qu’il remplace : on le
            # date du même jour (l’identifiant départage, le plus récent gagne).
            if effet < str(derniere.get("date_effet") or ""):
                effet = str(derniere.get("date_effet") or "")
        base.execute(
            "INSERT INTO abonnement_tarifs(societe_cle, date_effet, formule, montant, cycle, note, cree_le) "
            "VALUES (?, ?, ?, ?, ?, '', ?)",
            (cle, effet, str(formule or "")[:120], round(float(montant), 2), cycle, _maintenant()))
        base.commit()
        return True
    finally:
        base.close()


def abonnement_enregistrer(cle: str, *, formule: str, montant: float, cycle: str,
                           debut: str = "", prochaine_echeance: str = "", statut: str = "actif",
                           mode_paiement: str = "", communication: str = "", notes: str = "",
                           date_effet: str = "") -> dict:
    """Enregistre l’abonnement en une fois (tous les champs) et historise le tarif."""
    if not societe(cle):
        raise ErreurAnnuaire("Espace introuvable.")
    if cycle not in CYCLES_FACTURATION:
        raise ErreurAnnuaire("Choisissez un cycle de facturation : mensuel, trimestriel, semestriel ou annuel.")
    try:
        montant = round(float(montant), 2)
    except (TypeError, ValueError):
        raise ErreurAnnuaire("Le montant de l’abonnement doit être un nombre.")
    if montant < 0:
        raise ErreurAnnuaire("Le montant de l’abonnement ne peut pas être négatif.")
    if statut not in STATUTS_ABONNEMENT:
        raise ErreurAnnuaire("Statut d’abonnement inconnu.")
    if mode_paiement and mode_paiement not in MOYENS_PAIEMENT:
        raise ErreurAnnuaire("Mode de paiement inconnu.")
    debut = _date_iso(debut, "La date de début")
    prochaine_echeance = _date_iso(prochaine_echeance, "La prochaine échéance")
    if debut and prochaine_echeance and prochaine_echeance < debut:
        raise ErreurAnnuaire("La prochaine échéance ne peut pas précéder le début de l’abonnement.")
    base = connexion()
    try:
        base.execute(
            "INSERT INTO abonnements(societe_cle, formule, montant, cycle, debut, prochaine_echeance, statut, "
            "notes, mode_paiement, communication) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(societe_cle) DO UPDATE SET formule=excluded.formule, montant=excluded.montant, "
            "cycle=excluded.cycle, debut=excluded.debut, prochaine_echeance=excluded.prochaine_echeance, "
            "statut=excluded.statut, notes=excluded.notes, mode_paiement=excluded.mode_paiement, "
            "communication=excluded.communication",
            (cle, str(formule or "")[:120], montant, cycle, debut, prochaine_echeance, statut,
             str(notes or "")[:400], mode_paiement, str(communication or "")[:120]))
        base.commit()
    finally:
        base.close()
    # Première période tarifaire datée du début de l’abonnement ; les suivantes
    # prennent effet à la date demandée (par défaut aujourd’hui).
    effet = date_effet or (debut if not tarifs(cle) else "")
    _enregistrer_tarif(cle, formule, montant, cycle, effet)
    return abonnement(cle)


def versement_ajouter(cle: str, date_versement: str, montant: float, note: str = "",
                      moyen: str = "", reference: str = "") -> dict:
    if not societe(cle):
        raise ErreurAnnuaire("Espace introuvable.")
    try:
        montant = round(float(montant), 2)
    except (TypeError, ValueError):
        raise ErreurAnnuaire("Le montant du versement doit être un nombre.")
    if montant <= 0:
        raise ErreurAnnuaire("Le montant du versement doit être positif.")
    if moyen and moyen not in MOYENS_PAIEMENT:
        raise ErreurAnnuaire("Mode de paiement inconnu.")
    date_versement = _date_iso(date_versement, "La date du versement") or _aujourdhui()
    if date_versement > _aujourdhui():
        raise ErreurAnnuaire("Un versement ne peut pas être daté dans le futur.")
    base = connexion()
    try:
        curseur = base.execute(
            "INSERT INTO versements(societe_cle, date, montant, note, cree_le, moyen, reference) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (cle, date_versement, montant, str(note or "")[:300], _maintenant(), moyen,
             str(reference or "")[:120]))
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


def echeancier(cle: str, jusqu_a: str = "", limite: int = 240) -> list[dict]:
    """Échéances attendues de l’abonnement, de son début jusqu’à `jusqu_a` (aujourd’hui).

    Chaque ligne porte le montant attendu (tarif en vigueur à SA date), la part
    des paiements qui lui est affectée (du plus ancien au plus récent) et son
    état. L’affectation est volontairement simple : un paiement solde d’abord la
    dette la plus ancienne, ce qui rend le retard lisible sans comptabilité.
    """
    abo = abonnement(cle)
    liste_tarifs = tarifs_effectifs(cle, abo)
    if not liste_tarifs:
        return []
    # La date de DÉBUT est la seule origine possible: sans elle, aucune échéance
    # n’est calculable — on ne l’invente pas (cela créerait un faux retard).
    depart = str(abo.get("debut") or "")[:10]
    if not depart:
        return []
    aujourd_hui = _aujourdhui()
    prochaine = str(abo.get("prochaine_echeance") or "")[:10]
    if prochaine and prochaine > aujourd_hui:
        fin, inclusif = prochaine, False
    else:
        fin, inclusif = (jusqu_a[:10] if jusqu_a else aujourd_hui), True

    dates: list[tuple[str, float, str]] = []
    courante = depart
    for _ in range(limite):
        if (courante > fin) if inclusif else (courante >= fin):
            break
        tarif = tarif_a(cle, courante, liste_tarifs)
        cycle_ligne = str(tarif.get("cycle") or abo.get("cycle") or "mensuel")
        dates.append((courante, round(float(tarif.get("montant") or 0), 2), cycle_ligne))
        suivante = _ajouter_mois(courante, MOIS_CYCLE.get(cycle_ligne, 1))
        if suivante <= courante:
            break
        courante = suivante

    reste = round(sum(float(v.get("montant") or 0) for v in versements(cle)), 2)
    lignes: list[dict] = []
    for date_echeance, montant, cycle_ligne in dates:
        paye = round(min(montant, reste), 2) if reste > 0 and montant > 0 else 0.0
        reste = round(reste - paye, 2)
        echue = date_echeance < aujourd_hui
        if montant <= 0:
            statut = "aucun"
        elif paye >= montant:
            statut = "paye"
        elif paye > 0:
            statut = "partiel"
        elif echue:
            statut = "retard"
        else:
            statut = "attente"
        lignes.append({
            "date": date_echeance,
            "montant": montant,
            "paye": paye,
            "reste": round(montant - paye, 2),
            "cycle": cycle_ligne,
            "cycle_libelle": CYCLES_FACTURATION.get(cycle_ligne, cycle_ligne),
            "statut": statut,
            "libelle": STATUTS_ECHEANCE.get(statut, statut),
            "jours_retard": (_jours_entre(date_echeance, aujourd_hui)
                             if (echue and montant > 0 and paye < montant) else 0),
        })
    return lignes


def situation(cle: str) -> dict:
    """Tout ce qu’il faut savoir d’un espace : abonnement, échéancier, soldes, relances."""
    abo = abonnement(cle)
    liste_echeances = echeancier(cle)
    liste_paiements = versements(cle)
    liste_relances = relances(cle)
    aujourd_hui = _aujourdhui()

    retard = [ligne for ligne in liste_echeances if ligne["statut"] == "retard"
              or (ligne["reste"] > 0 and ligne["date"] < aujourd_hui and ligne["montant"] > 0)]
    a_echoir = [ligne for ligne in liste_echeances if ligne["reste"] > 0]
    prochaine = a_echoir[0] if a_echoir else None
    if prochaine:
        date_prochaine = prochaine["date"]
    elif liste_echeances:
        # Tout est payé : la suivante se déduit de la cadence.
        candidate = _ajouter_mois(liste_echeances[-1]["date"],
                                  MOIS_CYCLE.get(liste_echeances[-1]["cycle"], 1))
        while candidate <= aujourd_hui:
            candidate = _ajouter_mois(candidate, MOIS_CYCLE.get(liste_echeances[-1]["cycle"], 1))
        date_prochaine = candidate
    else:
        date_prochaine = str(abo.get("prochaine_echeance") or "")

    total_paye = round(sum(float(v.get("montant") or 0) for v in liste_paiements), 2)
    total_attendu = round(sum(ligne["montant"] for ligne in liste_echeances), 2)
    total_du = round(sum(ligne["reste"] for ligne in liste_echeances
                         if ligne["date"] <= aujourd_hui and ligne["montant"] > 0), 2)
    total_retard = round(sum(ligne["reste"] for ligne in retard), 2)
    jours_retard = max([ligne["jours_retard"] for ligne in retard] or [0])
    credit = round(total_paye - total_attendu, 2) if liste_echeances and total_paye > total_attendu else 0.0

    # Relances déjà faites depuis la première échéance impayée : elles donnent le
    # niveau suivant (amiable → ferme → mise en demeure), sans jamais dépasser 3.
    premiere_retard = retard[0]["date"] if retard else ""
    relances_depuis = len([r for r in liste_relances
                           if premiere_retard and str(r.get("date") or "") >= premiere_retard])
    niveau_suggere = min(3, 1 + relances_depuis) if retard else 1

    return {
        "abonnement": abo,
        "tarifs": tarifs_effectifs(cle, abo),
        "echeancier": liste_echeances,
        "versements": liste_paiements,
        "relances": liste_relances,
        "echeances_retard": retard,
        "totaux": {
            "attendu": total_attendu,
            "paye": total_paye,
            "du": total_du,
            "retard": total_retard,
            "credit": credit,
            "jours_retard": jours_retard,
            "nb_retard": len(retard),
            "prochaine": date_prochaine,
            "niveau_suggere": niveau_suggere,
            "a_jour": not retard and total_du <= 0,
            # Abonnement décrit mais sans échéancier calculable (date de début
            # manquante, ou montant à zéro) : la tuile doit le DIRE au lieu
            # d’annoncer « à jour », ce qui laisserait croire que tout est payé.
            "defini": bool(abo.get("formule") or float(abo.get("montant") or 0) > 0),
            "complet": bool(liste_echeances),
        },
    }


def niveau_relance_suggere(cle: str) -> int:
    """Niveau de relance à proposer pour un espace (1 amiable, 2 ferme, 3 mise en demeure)."""
    return int(situation(cle)["totaux"]["niveau_suggere"])


# ---- Relances ----

def relances(cle: str | None = None) -> list[dict]:
    if not existe():
        return []
    base = connexion()
    try:
        if cle:
            lignes = base.execute(
                "SELECT * FROM relances WHERE societe_cle = ? ORDER BY date DESC, id DESC",
                (cle,)).fetchall()
        else:
            lignes = base.execute("SELECT * FROM relances ORDER BY date DESC, id DESC").fetchall()
        return [dict(ligne) for ligne in lignes]
    finally:
        base.close()


def _format_date_fr(date_iso: str) -> str:
    try:
        jour = datetime.strptime(str(date_iso)[:10], "%Y-%m-%d").date()
        return jour.strftime("%d/%m/%Y")
    except ValueError:
        return str(date_iso or "")


def _montant_fr(montant) -> str:
    """Montant en euros, à la française : 12,50 €."""
    try:
        valeur = float(montant or 0)
    except (TypeError, ValueError):
        valeur = 0.0
    return ("%.2f €" % valeur).replace(".", ",")


def relance_texte(cle: str, niveau: int = 1) -> dict:
    """Rédige la relance d’un espace : objet, e-mail, lettre et chiffres.

    Le texte est calculé à partir de l’échéancier réel : le montant réclamé ne
    peut donc pas contredire les paiements enregistrés.
    """
    societe_dict = societe(cle)
    if not societe_dict:
        raise ErreurAnnuaire("Espace introuvable.")
    try:
        niveau = int(niveau)
    except (TypeError, ValueError):
        niveau = 1
    niveau = min(3, max(1, niveau))
    etat = situation(cle)
    retard = etat["echeances_retard"]
    if not retard:
        raise ErreurAnnuaire("Aucune échéance en retard : il n’y a rien à relancer.")
    abo = etat["abonnement"]
    totaux = etat["totaux"]
    emetteur = parametre("emetteur", {}) or {}
    comptes = [item for item in comptes_lister(cle)]
    destinataire = (comptes[0]["email"] if comptes else "")
    delai = DELAI_RELANCE_JOURS[niveau]
    date_limite = (date.fromisoformat(_aujourdhui()) + timedelta(days=delai)).isoformat()
    montant_txt = _montant_fr(totaux["retard"])
    formule = abo.get("formule") or "GestiMénage"
    cycle_libelle = CYCLES_FACTURATION.get(abo.get("cycle") or "mensuel", "Mensuel").lower()
    moyen = MOYENS_PAIEMENT.get(abo.get("mode_paiement") or "", "") or "le moyen convenu"
    communication = abo.get("communication") or ""
    lignes_echeances = [
        "  - %s : %s (%d jour%s de retard)" % (
            _format_date_fr(ligne["date"]), _montant_fr(ligne["reste"]), ligne["jours_retard"],
            "" if ligne["jours_retard"] < 2 else "s")
        for ligne in retard
    ]
    signature = emetteur.get("nom") or "L’éditeur de GestiMénage"
    coordonnees = " · ".join(
        element for element in (emetteur.get("email") or "", emetteur.get("telephone") or "",
                                emetteur.get("mention") or "") if element)
    reglement = [f"Montant à régler : {montant_txt}",
                 f"Mode de paiement : {moyen}" + (f" (référence : {communication})" if communication else "")]
    if emetteur.get("iban"):
        reglement.append(f"Compte : {emetteur['iban']}")

    if niveau == 1:
        ouverture = ("Sauf erreur de notre part, nous n’avons pas encore reçu le paiement de "
                     f"votre abonnement « {formule} ».")
        demande = (f"Merci de régulariser avant le {_format_date_fr(date_limite)}. "
                   "Si votre paiement vient d’être effectué, il suffit d’ignorer ce message : "
                   "le temps de traitement bancaire peut dépasser quelques jours.")
        objet = f"Rappel de paiement — {formule} ({montant_txt})"
    elif niveau == 2:
        ouverture = ("Malgré notre précédent rappel, votre abonnement reste impayé à ce jour.")
        demande = (f"Merci de régulariser avant le {_format_date_fr(date_limite)} (délai de {delai} jours). "
                   "À défaut, l’accès à votre espace sera suspendu jusqu’à réception du paiement : "
                   "vos données ne sont pas effacées et sont restituées dès régularisation.")
        objet = f"Rappel ferme — {formule} impayé ({montant_txt})"
    else:
        ouverture = ("Par la présente, nous vous mettons en demeure de régler les sommes "
                     "restant dues au titre de votre abonnement.")
        demande = (f"À défaut de règlement dans un délai de {delai} jours, soit au plus tard le "
                   f"{_format_date_fr(date_limite)}, l’accès à votre espace sera suspendu jusqu’à "
                   "régularisation complète. Vos données restent conservées.")
        objet = f"Mise en demeure — {formule} impayé ({montant_txt})"

    corps = [
        f"Abonnement : {formule} — {_montant_fr(abo.get('montant'))} / {cycle_libelle}",
        "Échéance%s en retard :" % ("" if len(retard) < 2 else "s"),
        *lignes_echeances,
        f"Total restant dû : {montant_txt}.",
        "",
        *reglement,
        "",
        demande,
        "",
        "Bien à vous,",
        signature,
    ]
    if coordonnees:
        corps.append(coordonnees)
    texte_email = "\n".join(["Bonjour,", "", ouverture, "", *corps])

    lettre = [
        societe_dict.get("nom") or cle,
        "",
        f"Objet : {objet}",
        f"Date : {_format_date_fr(_aujourdhui())}",
        "",
        "Madame, Monsieur,",
        "",
        ouverture,
        "",
        *corps,
    ]
    return {
        "niveau": niveau,
        "niveau_libelle": NIVEAUX_RELANCE[niveau],
        "niveau_suggere": int(totaux["niveau_suggere"]),
        "espace": societe_dict.get("nom") or cle,
        "cle": cle,
        "destinataire": destinataire,
        "objet": objet,
        "texte": texte_email,
        "lettre": "\n".join(lettre),
        "formule": formule,
        "montant_du": totaux["retard"],
        "jours_retard": totaux["jours_retard"],
        "delai": delai,
        "date_limite": date_limite,
        "echeances": [{"date": ligne["date"], "montant": ligne["reste"],
                       "jours_retard": ligne["jours_retard"]} for ligne in retard],
        "emetteur": emetteur,
        "fichier": "relance-%s-%s-%s.pdf" % (cle, niveau, _aujourdhui()),
    }


def relance_enregistrer(cle: str, *, niveau: int, support: str = "email", destinataire: str = "",
                        objet: str = "", texte: str = "", montant_du: float = 0,
                        envoye: bool = False) -> dict:
    """Note la relance dans le journal de l’espace (ce qui a été écrit et quand)."""
    if not societe(cle):
        raise ErreurAnnuaire("Espace introuvable.")
    try:
        niveau = int(niveau)
    except (TypeError, ValueError):
        niveau = 1
    if niveau not in NIVEAUX_RELANCE:
        raise ErreurAnnuaire("Niveau de relance inconnu.")
    support = "courrier" if str(support) == "courrier" else "email"
    base = connexion()
    try:
        curseur = base.execute(
            "INSERT INTO relances(societe_cle, date, niveau, support, destinataire, objet, texte, "
            "montant_du, envoye, cree_le) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (cle, _aujourdhui(), niveau, support, str(destinataire or "")[:160], str(objet or "")[:200],
             str(texte or "")[:8000], round(float(montant_du or 0), 2), 1 if envoye else 0, _maintenant()))
        base.commit()
        identifiant = curseur.lastrowid
    finally:
        base.close()
    base = connexion()
    try:
        ligne = base.execute("SELECT * FROM relances WHERE id = ?", (identifiant,)).fetchone()
        return dict(ligne) if ligne else {}
    finally:
        base.close()


# ---- Réglages de l’éditeur (expéditeur, SMTP) ----

def parametre(nom: str, defaut=None):
    """Réglage global de l’installation, rangé dans l’annuaire (JSON)."""
    if not existe():
        return defaut
    base = connexion()
    try:
        ligne = base.execute("SELECT valeur FROM parametres WHERE cle = ?", (nom,)).fetchone()
    finally:
        base.close()
    if not ligne:
        return defaut
    try:
        return json.loads(ligne["valeur"])
    except (TypeError, ValueError):
        return defaut


def parametre_enregistrer(nom: str, valeur) -> None:
    base = connexion()
    try:
        base.execute(
            "INSERT INTO parametres(cle, valeur, maj_le) VALUES (?, ?, ?) "
            "ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur, maj_le=excluded.maj_le",
            (nom, json.dumps(valeur, ensure_ascii=False), _maintenant()))
        base.commit()
    finally:
        base.close()


def facturation_resume() -> dict:
    """Vue d’ensemble pour l’écran d’administration : abonnements, MRR, encaissé, retard."""
    liste_abonnements = abonnements_lister()
    encaisse = 0.0
    en_retard = 0.0
    if existe():
        base = connexion()
        try:
            encaisse = round(float(
                base.execute("SELECT COALESCE(SUM(montant), 0) FROM versements").fetchone()[0]), 2)
        finally:
            base.close()
        for societe_dict in societes_lister():
            try:
                en_retard += situation(societe_dict["cle"])["totaux"]["retard"]
            except Exception:
                # Un espace illisible ne doit pas casser la vue d’ensemble.
                continue
    mrr = 0.0
    for item in liste_abonnements:
        if item.get("statut") == "actif":
            montant = float(item.get("montant") or 0)
            # Ramené au mois, quel que soit le cycle.
            mrr += montant / MOIS_CYCLE.get(item.get("cycle"), 1)
    return {"abonnements": len(liste_abonnements), "mrr": round(mrr, 2),
            "encaisse": encaisse, "en_retard": round(en_retard, 2)}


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
