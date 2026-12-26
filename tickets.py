# -*- coding: utf-8 -*-
"""Tickets d’assistance : échanges entre un client (le ménage) et l’éditeur.

POURQUOI UN FICHIER À PART, ET PAS LA BASE DU MÉNAGE
-----------------------------------------------------
Un ticket est créé par un gestionnaire CLIENT et lu par le SUPER-ADMINISTRATEUR.
Celui-ci n’appartient à aucun ménage : il n’y a donc aucune base de ménage où
écrire la ligne, sinon celle d’un client réel. Comme l’annuaire, les tickets
vivent dans un fichier commun à l’instance (`instance/tickets.db`) : c’est ce
qui est, par nature, partagé entre le client et son fournisseur.

⚠️ LA LECTURE EST FILTRÉE PAR ESPACE, CÔTÉ SERVEUR.
Le fichier est commun, mais un client ne doit voir QUE ses tickets. La clé
d’espace ne vient JAMAIS de la requête : elle vient de la session. Une clé
acceptée depuis l’URL permettrait à un client de lire les tickets d’un autre.

⚠️ L’ÉCRITURE SE FAIT EN SQLITE BRUT : la base de l’application est celle du
ménage routé, pas celle des tickets.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime

_DOSSIER: dict = {"dir": None}

FICHIER = "tickets.db"
FORMAT_DATE = "%Y-%m-%d %H:%M:%S"
# Format d’écriture plus précis que FORMAT_DATE : la seconde ne départage pas
# deux écritures rapprochées, et c’est ce départage qui rend « non lu » et le
# tri fiables (deux messages écrits dans la même seconde).
FORMAT_STOCKAGE = "%Y-%m-%d %H:%M:%S.%f"

# ======================================================================
# LISTES FERMÉES
# ======================================================================
# Tout est une liste fermée : saisis librement, la nature et l’impact
# deviendraient « bug », « Bug », « problème »… et aucune priorité ne serait
# calculable. On stocke la clé ; le libellé ne sert qu’à l’écran.

NATURES = {
    "incident": "Bug / erreur",
    "evolution": "Nouvelle fonctionnalité",
    "question": "Question / aide",
    "facturation": "Facturation / abonnement",
    "acces": "Accès / connexion",
}

# « Qui est touché ? » — question concrète, pas une note abstraite : demander
# « quelle est la criticité ? » obtient toujours « critique ».
IMPACTS = {
    "menage": "Tout le ménage est bloqué",
    "plusieurs": "Plusieurs écrans ou calculs",
    "moi": "Moi seul, sur un écran",
    "aucun": "Personne — c’est une demande",
}

# « Pouvez-vous faire autrement ? » — le contournement décide de tout.
URGENCES = {
    "bloquant": "Non, je ne peux pas utiliser l’application",
    "contournable": "Oui, mais avec une gêne",
    "confort": "Oui, sans gêne",
}

PRIORITES = {"P1": "Critique", "P2": "Élevée", "P3": "Moyenne", "P4": "Faible"}

# La priorité n’est PAS demandée : elle est CALCULÉE par cette table.
MATRICE_PRIORITE = {
    ("menage", "bloquant"): "P1",
    ("menage", "contournable"): "P2",
    ("menage", "confort"): "P4",
    ("plusieurs", "bloquant"): "P2",
    ("plusieurs", "contournable"): "P3",
    ("plusieurs", "confort"): "P4",
    ("moi", "bloquant"): "P3",
    ("moi", "contournable"): "P4",
    ("moi", "confort"): "P4",
    ("aucun", "bloquant"): "P3",
    ("aucun", "contournable"): "P4",
    ("aucun", "confort"): "P4",
}

# Plafond de priorité par nature : une évolution ou une question ne peut pas
# être critique — sinon elle passerait devant un vrai incident.
PLAFOND_NATURE = {"evolution": "P4", "question": "P3", "facturation": "P3"}

STATUTS = {
    "nouveau": "Nouveau",
    "pris_en_compte": "Pris en compte",
    "en_cours": "En cours",
    "en_attente_client": "En attente de vous",
    "resolu": "Résolu",
    "clos": "Clos",
}

# Statuts qui demandent une action de l’ÉDITEUR (support).
STATUTS_A_TRAITER = ("nouveau", "pris_en_compte", "en_cours")
# Statuts qui demandent une action du CLIENT.
STATUTS_ATTENTE_CLIENT = ("en_attente_client",)

# Le client ne peut PAS passer un ticket en « résolu » (ce serait déclarer son
# propre problème réglé). Il peut CONFIRMER une résolution (resolu → clos) ou la
# CONTESTER (resolu → en_cours), ce qui évite un ticket fermé alors que le
# problème est toujours là.
TRANSITIONS_CLIENT = {
    "resolu": ("clos", "en_cours"),
    "clos": ("en_cours",),
}

TRANSITIONS_SUPPORT = {
    "nouveau": ("pris_en_compte", "en_cours", "en_attente_client", "resolu", "clos"),
    "pris_en_compte": ("en_cours", "en_attente_client", "resolu", "clos"),
    "en_cours": ("en_attente_client", "resolu", "clos"),
    "en_attente_client": ("en_cours", "resolu", "clos"),
    "resolu": ("clos", "en_cours"),
    "clos": ("en_cours",),
}

ROLE_CLIENT = "client"
ROLE_SUPPORT = "support"

# Un ticket ouvert puis oublié est le défaut le plus courant d’un système de
# tickets, et le plus invisible : au-delà de ce délai sans mouvement, il est signalé.
INACTIVITE_JOURS = 7


class ErreurTicket(Exception):
    """Refus métier : statut inconnu, transition interdite, champ manquant."""


def configure(dossier) -> None:
    _DOSSIER["dir"] = str(dossier)


def chemin() -> str:
    override = os.environ.get("GESTIMENAGE_TICKETS", "").strip()
    if override:
        return os.path.abspath(override)
    return os.path.join(_DOSSIER["dir"] or ".", FICHIER)


def existe() -> bool:
    return os.path.isfile(chemin())


SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    reference    TEXT NOT NULL UNIQUE,
    societe      TEXT NOT NULL,
    ouvert_par   TEXT NOT NULL,
    nature       TEXT NOT NULL,
    sujet        TEXT NOT NULL,
    description  TEXT NOT NULL,
    impact       TEXT NOT NULL,
    urgence      TEXT NOT NULL,
    priorite     TEXT NOT NULL,
    statut       TEXT NOT NULL DEFAULT 'nouveau',
    contexte     TEXT NOT NULL DEFAULT '{}',
    vu_client_le TEXT NOT NULL DEFAULT '',
    vu_support_le TEXT NOT NULL DEFAULT '',
    cree_le      TEXT NOT NULL,
    maj_le       TEXT NOT NULL,
    resolu_le    TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_tickets_societe ON tickets(societe);
CREATE INDEX IF NOT EXISTS idx_tickets_statut ON tickets(statut);

CREATE TABLE IF NOT EXISTS ticket_messages (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL,
    auteur    TEXT NOT NULL,
    role      TEXT NOT NULL,
    texte     TEXT NOT NULL,
    interne   INTEGER NOT NULL DEFAULT 0,
    cree_le   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_ticket ON ticket_messages(ticket_id);

CREATE TABLE IF NOT EXISTS ticket_evenements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id   INTEGER NOT NULL,
    auteur      TEXT NOT NULL,
    role        TEXT NOT NULL,
    de_statut   TEXT NOT NULL DEFAULT '',
    vers_statut TEXT NOT NULL,
    cree_le     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evenements_ticket ON ticket_evenements(ticket_id);

CREATE TABLE IF NOT EXISTS ticket_compteurs (
    annee   INTEGER PRIMARY KEY,
    dernier INTEGER NOT NULL DEFAULT 0
);
"""


def _maintenant() -> str:
    """Horodatage à la microseconde (voir la note en tête de module)."""
    return datetime.now().strftime(FORMAT_STOCKAGE)


def _connexion() -> sqlite3.Connection:
    dossier = os.path.dirname(chemin()) or "."
    os.makedirs(dossier, exist_ok=True)
    base = sqlite3.connect(chemin(), timeout=10)
    base.row_factory = sqlite3.Row
    base.execute("PRAGMA journal_mode=WAL")
    base.execute("PRAGMA busy_timeout=5000")
    base.executescript(SCHEMA)
    return base


def priorite(impact: str, urgence: str, nature: str = "incident") -> str:
    """Priorité calculée. Lève sur une valeur inconnue, ne devine pas."""
    if impact not in IMPACTS:
        raise ErreurTicket("Impact inconnu : « %s »." % impact)
    if urgence not in URGENCES:
        raise ErreurTicket("Urgence inconnue : « %s »." % urgence)
    if nature not in NATURES:
        raise ErreurTicket("Nature inconnue : « %s »." % nature)
    calculee = MATRICE_PRIORITE.get((impact, urgence), "P3")
    plafond = PLAFOND_NATURE.get(nature)
    if plafond and _rang(calculee) < _rang(plafond):
        return plafond
    return calculee


def _rang(priorite_: str) -> int:
    try:
        return int(priorite_[1])
    except (TypeError, ValueError, IndexError):
        return 9


def libelle(valeur, table) -> str:
    """Libellé d’une clé, ou la clé elle-même si elle a disparu (anciens tickets)."""
    return table.get(valeur, valeur or "—")


def _reference(base: sqlite3.Connection, annee: int) -> str:
    """Référence suivante pour l’année, dans la transaction courante.

    Le compteur est incrémenté en une seule instruction, puis relu : un SELECT
    suivi d’un UPDATE laisserait une fenêtre où deux créations simultanées
    obtiendraient le même numéro.
    """
    base.execute(
        "INSERT INTO ticket_compteurs (annee, dernier) VALUES (?, 1) "
        "ON CONFLICT(annee) DO UPDATE SET dernier = dernier + 1", (annee,))
    numero = base.execute("SELECT dernier FROM ticket_compteurs WHERE annee = ?",
                          (annee,)).fetchone()[0]
    return "%s-%d-%04d" % (_PREFIXE, annee, numero)


_PREFIXE = "GM"


def creer(societe: str, ouvert_par: str, nature: str, sujet: str, description: str,
          impact: str, urgence: str, contexte: dict | None = None) -> dict:
    """Ouvre un ticket. La validation est ici, pas seulement dans la route."""
    societe = str(societe or "").strip().lower()
    if not societe:
        raise ErreurTicket("Espace invalide ou manquant.")
    ouvert_par = str(ouvert_par or "").strip().lower()
    if not ouvert_par:
        raise ErreurTicket("Auteur manquant.")
    sujet = str(sujet or "").strip()
    if len(sujet) < 5:
        raise ErreurTicket("Le sujet doit faire au moins 5 caractères : c’est lui qu’on lit en premier.")
    if len(sujet) > 160:
        raise ErreurTicket("Le sujet ne peut pas dépasser 160 caractères.")
    description = str(description or "").strip()
    if len(description) < 10:
        raise ErreurTicket(
            "Décrivez le problème en quelques mots (10 caractères minimum) : un ticket vide oblige à redemander l’information.")
    priorite_ = priorite(impact, urgence, nature)
    maintenant = _maintenant()
    annee = datetime.now().year
    base = _connexion()
    try:
        reference = _reference(base, annee)
        curseur = base.execute(
            "INSERT INTO tickets (reference, societe, ouvert_par, nature, sujet, description, "
            "impact, urgence, priorite, statut, contexte, cree_le, maj_le) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'nouveau', ?, ?, ?)",
            (reference, societe, ouvert_par, nature, sujet, description, impact, urgence,
             priorite_, json.dumps(contexte or {}, ensure_ascii=False), maintenant, maintenant))
        identifiant = curseur.lastrowid
        # Le ticket est aussi son premier message : sans cette ligne, la
        # conversation s’ouvrirait sur la première réponse du support.
        base.execute(
            "INSERT INTO ticket_messages (ticket_id, auteur, role, texte, interne, cree_le) "
            "VALUES (?, ?, ?, ?, 0, ?)", (identifiant, ouvert_par, ROLE_CLIENT, description, maintenant))
        base.execute(
            "INSERT INTO ticket_evenements (ticket_id, auteur, role, de_statut, vers_statut, cree_le) "
            "VALUES (?, ?, ?, '', 'nouveau', ?)", (identifiant, ouvert_par, ROLE_CLIENT, maintenant))
        base.commit()
    except Exception:
        try:
            base.rollback()
        except sqlite3.Error:
            pass
        raise
    finally:
        base.close()
    return lire(identifiant)


def _ligne_vers_ticket(ligne) -> dict | None:
    if ligne is None:
        return None
    ticket = dict(ligne)
    ticket["nature_libelle"] = libelle(ticket.get("nature"), NATURES)
    ticket["statut_libelle"] = libelle(ticket.get("statut"), STATUTS)
    ticket["priorite_libelle"] = libelle(ticket.get("priorite"), PRIORITES)
    ticket["impact_libelle"] = libelle(ticket.get("impact"), IMPACTS)
    ticket["urgence_libelle"] = libelle(ticket.get("urgence"), URGENCES)
    try:
        ticket["contexte"] = json.loads(ticket.get("contexte") or "{}")
    except (ValueError, TypeError):
        ticket["contexte"] = {}
    return ticket


def lire(identifiant: int) -> dict | None:
    if not existe():
        return None
    base = _connexion()
    try:
        ligne = base.execute("SELECT * FROM tickets WHERE id = ?", (identifiant,)).fetchone()
        return _ligne_vers_ticket(ligne)
    finally:
        base.close()


def lire_par_reference(reference: str, societe: str | None = None) -> dict | None:
    """Un ticket par sa référence lisible.

    Le filtre par espace est ce qui empêche la lecture croisée : la référence
    est courte et devinable (« GM-2026-0001 »).
    """
    if not existe():
        return None
    base = _connexion()
    try:
        if societe:
            ligne = base.execute("SELECT * FROM tickets WHERE reference = ? AND societe = ?",
                                 (reference, societe)).fetchone()
        else:
            ligne = base.execute("SELECT * FROM tickets WHERE reference = ?", (reference,)).fetchone()
        return _ligne_vers_ticket(ligne)
    finally:
        base.close()


def lister(societe: str | None = None, statuts=None, recherche: str | None = None,
           tri: str = "activite") -> list[dict]:
    """Tickets, éventuellement filtrés.

    Deux ordres, parce qu’il y a deux publics :
      * `tri='activite'` (défaut) : le plus récemment mouvementé d’abord — ce
        qu’attend un client (sa conversation vivante en haut) ;
      * `tri='priorite'` : ce qui demande une action d’abord — ce qu’attend
        l’éditeur ; le statut passe avant la priorité (un P1 résolu ne doit pas
        précéder un P2 qui attend une réponse).
    """
    if not existe():
        return []
    conditions, valeurs = [], []
    if societe:
        conditions.append("societe = ?")
        valeurs.append(societe)
    if statuts:
        conditions.append("statut IN (%s)" % ",".join("?" * len(statuts)))
        valeurs.extend(statuts)
    if recherche:
        conditions.append("(sujet LIKE ? OR reference LIKE ? OR ouvert_par LIKE ?)")
        motif = "%%%s%%" % recherche
        valeurs.extend([motif, motif, motif])
    requete = "SELECT * FROM tickets"
    if conditions:
        requete += " WHERE " + " AND ".join(conditions)
    if tri == "priorite":
        requete += (
            " ORDER BY CASE statut"
            " WHEN 'nouveau' THEN 0 WHEN 'en_cours' THEN 1 WHEN 'pris_en_compte' THEN 2"
            " WHEN 'en_attente_client' THEN 3 WHEN 'resolu' THEN 4 ELSE 5 END,"
            " priorite, maj_le DESC, id DESC")
    else:
        requete += " ORDER BY maj_le DESC, id DESC"
    base = _connexion()
    try:
        return [_ligne_vers_ticket(ligne) for ligne in base.execute(requete, valeurs).fetchall()]
    finally:
        base.close()


def messages(ticket_id: int, role: str) -> list[dict]:
    """Messages d’un ticket ; les notes internes ne sont visibles que du support."""
    base = _connexion()
    try:
        if role == ROLE_SUPPORT:
            lignes = base.execute(
                "SELECT * FROM ticket_messages WHERE ticket_id = ? ORDER BY cree_le, id",
                (ticket_id,)).fetchall()
        else:
            lignes = base.execute(
                "SELECT * FROM ticket_messages WHERE ticket_id = ? AND interne = 0 "
                "ORDER BY cree_le, id", (ticket_id,)).fetchall()
        return [dict(ligne) for ligne in lignes]
    finally:
        base.close()


def evenements(ticket_id: int) -> list[dict]:
    base = _connexion()
    try:
        lignes = base.execute(
            "SELECT * FROM ticket_evenements WHERE ticket_id = ? ORDER BY cree_le, id",
            (ticket_id,)).fetchall()
        return [dict(ligne) for ligne in lignes]
    finally:
        base.close()


def ajouter_message(ticket_id: int, auteur: str, role: str, texte: str,
                    interne: bool = False) -> dict:
    """Ajoute un message. Le changement de statut reste une opération distincte."""
    if role not in (ROLE_CLIENT, ROLE_SUPPORT):
        raise ErreurTicket("Rôle inconnu.")
    if interne and role != ROLE_SUPPORT:
        raise ErreurTicket("Seul le support peut rédiger une note interne.")
    texte = str(texte or "").strip()
    if len(texte) < 2:
        raise ErreurTicket("Le message est vide.")
    if len(texte) > 6000:
        raise ErreurTicket("Le message est trop long (6000 caractères maximum).")
    ticket = lire(ticket_id)
    if not ticket:
        raise ErreurTicket("Ticket introuvable.")
    maintenant = _maintenant()
    base = _connexion()
    try:
        curseur = base.execute(
            "INSERT INTO ticket_messages (ticket_id, auteur, role, texte, interne, cree_le) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (ticket_id, str(auteur or "").strip().lower(), role, texte, 1 if interne else 0, maintenant))
        base.execute("UPDATE tickets SET maj_le = ? WHERE id = ?", (maintenant, ticket_id))
        base.commit()
        identifiant = curseur.lastrowid
    finally:
        base.close()
    return {"id": identifiant, "ticket_id": ticket_id, "auteur": auteur, "role": role,
            "texte": texte, "interne": 1 if interne else 0, "cree_le": maintenant}


def changer_statut(ticket_id: int, statut: str, role: str, auteur: str) -> dict:
    """Change le statut d’un ticket, en respectant les transitions autorisées par rôle."""
    if statut not in STATUTS:
        raise ErreurTicket("Statut inconnu : « %s »." % statut)
    ticket = lire(ticket_id)
    if not ticket:
        raise ErreurTicket("Ticket introuvable.")
    actuel = ticket["statut"]
    if statut == actuel:
        return ticket
    if role == ROLE_CLIENT:
        autorisees = TRANSITIONS_CLIENT.get(actuel, ())
    else:
        autorisees = TRANSITIONS_SUPPORT.get(actuel, ())
    if statut not in autorisees:
        raise ErreurTicket(
            "Transition impossible : de « %s » vers « %s »." % (libelle(actuel, STATUTS), libelle(statut, STATUTS)))
    maintenant = _maintenant()
    base = _connexion()
    try:
        base.execute(
            "UPDATE tickets SET statut = ?, maj_le = ?, resolu_le = CASE WHEN ? = 'resolu' THEN ? ELSE resolu_le END "
            "WHERE id = ?", (statut, maintenant, statut, maintenant, ticket_id))
        base.execute(
            "INSERT INTO ticket_evenements (ticket_id, auteur, role, de_statut, vers_statut, cree_le) "
            "VALUES (?, ?, ?, ?, ?, ?)", (ticket_id, str(auteur or "").strip().lower(), role, actuel, statut, maintenant))
        base.commit()
    finally:
        base.close()
    return lire(ticket_id)


def marquer_vu(ticket_id: int, role: str) -> None:
    """Note que le lecteur (client ou support) vient d’ouvrir le ticket."""
    if role not in (ROLE_CLIENT, ROLE_SUPPORT):
        return
    colonne = "vu_client_le" if role == ROLE_CLIENT else "vu_support_le"
    base = _connexion()
    try:
        base.execute("UPDATE tickets SET %s = ? WHERE id = ?" % colonne, (_maintenant(), ticket_id))
        base.commit()
    finally:
        base.close()


def non_lus(societe: str | None, role: str) -> int:
    """Nombre de tickets portant un message de l’autre partie plus récent que ma dernière visite."""
    if not existe():
        return 0
    colonne = "vu_client_le" if role == ROLE_CLIENT else "vu_support_le"
    conditions = ["statut NOT IN ('clos')"]
    valeurs: list = []
    if societe:
        conditions.append("societe = ?")
        valeurs.append(societe)
    base = _connexion()
    try:
        lignes = base.execute(
            "SELECT id, %s AS vu FROM tickets WHERE %s" % (colonne, " AND ".join(conditions)),
            valeurs).fetchall()
        total = 0
        for ligne in lignes:
            vu = ligne["vu"] or ""
            if role == ROLE_CLIENT:
                dernier = base.execute(
                    "SELECT MAX(cree_le) FROM ticket_messages WHERE ticket_id = ? AND role = ? AND interne = 0",
                    (ligne["id"], ROLE_SUPPORT)).fetchone()[0]
            else:
                dernier = base.execute(
                    "SELECT MAX(cree_le) FROM ticket_messages WHERE ticket_id = ? AND role = ?",
                    (ligne["id"], ROLE_CLIENT)).fetchone()[0]
            if dernier and (not vu or str(dernier) > str(vu)):
                total += 1
        return total
    finally:
        base.close()


def a_traiter() -> int:
    """Tickets qui attendent une action de l’éditeur."""
    if not existe():
        return 0
    base = _connexion()
    try:
        return int(base.execute(
            "SELECT COUNT(*) FROM tickets WHERE statut IN (%s)"
            % ",".join("?" * len(STATUTS_A_TRAITER)), STATUTS_A_TRAITER).fetchone()[0])
    finally:
        base.close()


def stats() -> dict:
    """Chiffres pour l’écran d’administration."""
    if not existe():
        return {"total": 0, "a_traiter": 0, "attente_client": 0, "resolus": 0, "clos": 0}
    base = _connexion()
    try:
        total = int(base.execute("SELECT COUNT(*) FROM tickets").fetchone()[0])
        repartition = {ligne[0]: int(ligne[1]) for ligne in base.execute(
            "SELECT statut, COUNT(*) FROM tickets GROUP BY statut").fetchall()}
    finally:
        base.close()
    return {
        "total": total,
        "a_traiter": sum(repartition.get(statut, 0) for statut in STATUTS_A_TRAITER),
        "attente_client": sum(repartition.get(statut, 0) for statut in STATUTS_ATTENTE_CLIENT),
        "resolus": repartition.get("resolu", 0),
        "clos": repartition.get("clos", 0),
    }
