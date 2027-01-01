# -*- coding: utf-8 -*-
"""Foyer réel (Lot 4, audit expert §3.5/§4.6/§4.7/§9) : logique du noyau.

Le foyer tel qu'il vit, pas seulement tel qu'il dépense :

- **Membres et droits par rôle** : rôle déclaré par membre
  (gestionnaire, contributeur, lecture seule, enfant, invité
  temporaire), statut de présence (résident, hébergé temporaire,
  rattaché vivant ailleurs, garde alternée, parti) avec période, et
  convention de participation (montant fixe, pourcentage, au réel,
  parts égales, aucune). Le modèle de droits est décidé et affiché
  (matrice) ; son application aux comptes de connexion reste une
  étape ultérieure (audit §8.9) — sauf dans ce module, où un membre
  identifié par son e-mail en « lecture seule » ou « enfant » ne
  peut pas écrire (le gestionnaire du compte garde la main sur les
  rôles eux-mêmes, pour ne jamais se verrouiller dehors).
- **Dépenses partagées et remboursements** : qui a avancé, qui doit
  quelle part (parts égales, parts pondérées, pourcentages ou
  montants libres), remboursements entre membres et tiers (autre
  parent, fratrie…), soldes « qui doit quoi » explicables ligne par
  ligne et proposition de règlement en un minimum de virements.
  Comptage unique : ces montants vivent ici ; le lien facultatif
  vers une opération du budget est informatif et n'est jamais
  additionné au budget ni aux soldes.
- **Enfants et garde** : mode et rythme de garde informatifs
  (semaines paires/impaires…), autre parent comme tiers, pension
  alimentaire typée (reçue/versée, montant, jour) alimentant les
  échéances du Pilotage. Constater, jamais arbitrer : aucune
  conclusion juridique.
- **Animaux** : les animaux vivent dans le cœur
  (``household_pets``, écran Mon ménage) ; ce module ajoute le
  suivi de soins (vétérinaire, puce, vaccins, prochain rendez-vous,
  assurance) sans dupliquer la fiche animal.
- **Inventaire du foyer** : objets de valeur ou à garantie
  (catégorie, pièce, propriétaire, achat, valeur actuelle estimée,
  numéro de série, garantie jusqu'à, assuré ou non), totaux
  explicables, échéances de garantie vers le Pilotage.

Répartition noyau / plugin, comme Entretien et Pilotage : la logique
vit ici (fichier racine, copié dans l'image Docker), le plugin
``foyer`` activable par foyer porte l'écran intégré. Tables
préfixées ``foyer_``, isolées par ``household_id``, archivage
distinct de la suppression, démo fictive en lecture seule.
Aucune donnée réelle n'est requise : tout est optionnel et
progressif, « inconnu » reste un vide assumé, jamais inventé.
"""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date

# ---------------------------------------------------------------------------
# Listes fermées et modèle de droits
# ---------------------------------------------------------------------------

ROLES = {
    "gestionnaire": {
        "label": "Gestionnaire",
        "description": "Pilote le foyer : réglages, rôles, plugins, "
                       "toutes les écritures.",
        "droits": {"lecture": True, "ecriture": True,
                   "reglages": True, "roles": True, "export": True},
    },
    "contributeur": {
        "label": "Contributeur",
        "description": "Encode et modifie les données du foyer, "
                       "sans toucher aux réglages ni aux rôles.",
        "droits": {"lecture": True, "ecriture": True,
                   "reglages": False, "roles": False, "export": False},
    },
    "lecture": {
        "label": "Lecture seule",
        "description": "Consulte tout, ne modifie rien.",
        "droits": {"lecture": True, "ecriture": False,
                   "reglages": False, "roles": False, "export": False},
    },
    "enfant": {
        "label": "Enfant",
        "description": "Lecture adaptée : voit le foyer, n'écrit pas "
                       "dans la gestion.",
        "droits": {"lecture": True, "ecriture": False,
                   "reglages": False, "roles": False, "export": False},
    },
    "invite": {
        "label": "Invité temporaire",
        "description": "Présence limitée dans le temps (hébergement, "
                       "aidant) : lecture, écriture sur accord du "
                       "gestionnaire.",
        "droits": {"lecture": True, "ecriture": False,
                   "reglages": False, "roles": False, "export": False},
    },
}
DROITS_LABELS = {
    "lecture": "Consulter",
    "ecriture": "Encoder / modifier",
    "reglages": "Réglages et plugins",
    "roles": "Gérer les rôles",
    "export": "Export complet",
}
# Rôles qui ne peuvent pas écrire dans ce module quand le membre est
# identifié par son e-mail de connexion.
ROLES_SANS_ECRITURE = ("lecture", "enfant", "invite")

PRESENCES = {
    "resident": "Résident",
    "heberge": "Hébergé temporaire",
    "rattache": "Rattaché, vit ailleurs",
    "garde_alternee": "Garde alternée",
    "parti": "Parti du foyer",
}
PARTICIPATIONS = {
    "aucune": "Aucune participation convenue",
    "fixe": "Montant fixe mensuel",
    "pourcentage": "Pourcentage des charges",
    "reel": "Au réel (dépenses partagées)",
    "parts_egales": "Parts égales entre adultes",
}
SPLIT_MODES = {
    "egal": "Parts égales",
    "parts": "Parts pondérées",
    "pourcentage": "Pourcentages",
    "montants": "Montants libres",
}
GARDE_MODES = {
    "principale": "Garde principale au foyer",
    "alternee": "Garde alternée",
    "partagee": "Garde partagée",
    "visite": "Droit de visite / hébergement secondaire",
    "autre": "Autre arrangement",
}
GARDE_RYTHMES = {
    "": "Rythme non précisé",
    "semaines_paires": "Semaines paires au foyer",
    "semaines_impaires": "Semaines impaires au foyer",
    "semaine_sur_deux": "Une semaine sur deux",
    "2-2-3": "Rythme 2-2-3",
    "weekends": "Week-ends et vacances",
    "libre": "Libre / au cas par cas",
}
PENSION_DIRECTIONS = {
    "aucune": "Aucune pension alimentaire",
    "recue": "Pension reçue",
    "versee": "Pension versée",
}
INVENTORY_CATEGORIES = (
    "Mobilier", "Électroménager", "Informatique & hi-fi", "Outil & jardin",
    "Bijou & valeur", "Instrument", "Sport & loisirs", "Autre",
)
INVENTORY_CONDITIONS = ("Neuf", "Bon état", "Usagé", "À réparer", "Hors service")
REIMBURSEMENT_METHODS = ("Virement", "Espèces", "Compensation", "Autre")


# ---------------------------------------------------------------------------
# Schéma
# ---------------------------------------------------------------------------

def init_schema(db: sqlite3.Connection) -> None:
    """Tables préfixées du foyer réel, isolées par foyer, idempotent."""
    db.executescript("""
        CREATE TABLE IF NOT EXISTS foyer_member_roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            member_id INTEGER NOT NULL,
            role TEXT NOT NULL DEFAULT 'contributeur',
            presence TEXT NOT NULL DEFAULT 'resident',
            presence_start TEXT NOT NULL DEFAULT '',
            presence_end TEXT NOT NULL DEFAULT '',
            participation_mode TEXT NOT NULL DEFAULT 'aucune',
            participation_amount REAL NOT NULL DEFAULT 0,
            participation_percent REAL NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (household_id, member_id)
        );
        CREATE TABLE IF NOT EXISTS foyer_shared_expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            label TEXT NOT NULL,
            date TEXT NOT NULL DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            payer_member_id INTEGER,
            payer_name TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT '',
            split_mode TEXT NOT NULL DEFAULT 'egal',
            transaction_id INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_foyer_expenses
            ON foyer_shared_expenses(household_id, archived_at, date);
        CREATE TABLE IF NOT EXISTS foyer_shared_shares (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            expense_id INTEGER NOT NULL
                REFERENCES foyer_shared_expenses(id) ON DELETE CASCADE,
            member_id INTEGER,
            person_name TEXT NOT NULL DEFAULT '',
            weight REAL NOT NULL DEFAULT 1,
            percent REAL NOT NULL DEFAULT 0,
            share_amount REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_foyer_shares
            ON foyer_shared_shares(household_id, expense_id);
        CREATE TABLE IF NOT EXISTS foyer_reimbursements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            date TEXT NOT NULL DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            from_member_id INTEGER,
            from_name TEXT NOT NULL DEFAULT '',
            to_member_id INTEGER,
            to_name TEXT NOT NULL DEFAULT '',
            method TEXT NOT NULL DEFAULT 'Virement',
            expense_id INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_foyer_reimbursements
            ON foyer_reimbursements(household_id, archived_at, date);
        CREATE TABLE IF NOT EXISTS foyer_children (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            member_id INTEGER,
            name TEXT NOT NULL,
            birth_date TEXT NOT NULL DEFAULT '',
            school TEXT NOT NULL DEFAULT '',
            garde_mode TEXT NOT NULL DEFAULT 'principale',
            garde_rythme TEXT NOT NULL DEFAULT '',
            other_parent_name TEXT NOT NULL DEFAULT '',
            pension_direction TEXT NOT NULL DEFAULT 'aucune',
            pension_amount REAL NOT NULL DEFAULT 0,
            pension_day INTEGER NOT NULL DEFAULT 1,
            frais_partages TEXT NOT NULL DEFAULT '',
            next_review_date TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_foyer_children
            ON foyer_children(household_id, archived_at, name);
        CREATE TABLE IF NOT EXISTS foyer_pet_care (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            pet_id INTEGER NOT NULL,
            vet_name TEXT NOT NULL DEFAULT '',
            chip_number TEXT NOT NULL DEFAULT '',
            sterilized INTEGER NOT NULL DEFAULT 0,
            next_vaccine_date TEXT NOT NULL DEFAULT '',
            next_vet_date TEXT NOT NULL DEFAULT '',
            insurance_ref TEXT NOT NULL DEFAULT '',
            food_notes TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (household_id, pet_id)
        );
        CREATE TABLE IF NOT EXISTS foyer_inventory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            label TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Autre',
            room TEXT NOT NULL DEFAULT '',
            owner_member_id INTEGER,
            owner_name TEXT NOT NULL DEFAULT '',
            purchase_date TEXT NOT NULL DEFAULT '',
            purchase_value REAL NOT NULL DEFAULT 0,
            current_value REAL NOT NULL DEFAULT 0,
            serial_number TEXT NOT NULL DEFAULT '',
            warranty_until TEXT NOT NULL DEFAULT '',
            insured INTEGER NOT NULL DEFAULT 0,
            condition TEXT NOT NULL DEFAULT 'Bon état',
            notes TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_foyer_inventory
            ON foyer_inventory(household_id, archived_at, category, label);
    """)


# ---------------------------------------------------------------------------
# Petits utilitaires
# ---------------------------------------------------------------------------

def _table_exists(db, name: str) -> bool:
    try:
        return db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (name,)).fetchone() is not None
    except sqlite3.Error:
        return False


def _rows(db, sql, params=()):
    try:
        return [dict(row) for row in db.execute(sql, params).fetchall()]
    except sqlite3.Error:
        return []


def _clean(value, limit=240) -> str:
    return str(value or "").strip()[:limit]


def parse_date(value, label="La date") -> str:
    text = str(value or "").strip()[:10]
    if not text:
        return ""
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{label} n'est pas valide.")
    if not 1900 <= parsed.year <= 2200:
        raise ValueError(f"{label} n'est pas valide.")
    return parsed.isoformat()


def money(value) -> float:
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        raise ValueError("Un montant n'est pas valide.")


def _cents(value) -> int:
    return int(round(money(value) * 100))


def _optional_id(value, label="Identifiant invalide."):
    if value in (None, "", 0, "0"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(label)


def person_key(member_id, name) -> str:
    """Clé stable d'une personne : membre du foyer ou tiers nommé."""
    if member_id:
        return f"m:{int(member_id)}"
    return "t:" + " ".join(_clean(name, 120).lower().split())


def _member_names(db) -> dict:
    return {row["id"]: row["name"] for row in _rows(
        db, "SELECT id, name FROM members")}


def _resolve_person(db, member_id, name, label):
    """Valide un membre ou un tiers ; retourne (member_id, nom affiché)."""
    member_id = _optional_id(member_id, f"{label} : membre invalide.")
    name = _clean(name, 120)
    if member_id:
        row = _rows(db, "SELECT id, name FROM members WHERE id=?",
                    (member_id,))
        if not row:
            raise ValueError(f"{label} : membre introuvable dans le foyer.")
        return member_id, row[0]["name"]
    if not name:
        raise ValueError(f"{label} : choisissez un membre ou nommez le tiers.")
    return None, name


# ---------------------------------------------------------------------------
# Membres, rôles, présence, participation
# ---------------------------------------------------------------------------

def list_members(db, household_id) -> list[dict]:
    """Membres actifs du cœur, enrichis du rôle/presence déclarés.

    Sans déclaration, un rôle proposé est affiché comme tel
    (``declared=False``) : enfant si à charge, contributeur sinon,
    présence résident. Rien n'est écrit tant que le gestionnaire
    n'a pas tranché.
    """
    roles = {}
    if _table_exists(db, "foyer_member_roles"):
        roles = {row["member_id"]: row for row in _rows(
            db, "SELECT * FROM foyer_member_roles WHERE household_id=?",
            (household_id,))}
    members = []
    for row in _rows(
            db, "SELECT id, name, relationship, dependent, birth_date, "
                "email FROM members WHERE active=1 "
                "ORDER BY position, name"):
        declared = roles.get(row["id"])
        item = dict(row)
        item["dependent"] = bool(item.get("dependent"))
        if declared:
            item.update({
                "declared": True,
                "role": declared["role"],
                "presence": declared["presence"],
                "presence_start": declared["presence_start"],
                "presence_end": declared["presence_end"],
                "participation_mode": declared["participation_mode"],
                "participation_amount": money(
                    declared["participation_amount"]),
                "participation_percent": money(
                    declared["participation_percent"]),
                "role_notes": declared["notes"],
            })
        else:
            item.update({
                "declared": False,
                "role": "enfant" if item["dependent"] else "contributeur",
                "presence": "resident",
                "presence_start": "", "presence_end": "",
                "participation_mode": "aucune",
                "participation_amount": 0.0,
                "participation_percent": 0.0,
                "role_notes": "",
            })
        item["role_label"] = ROLES.get(item["role"], {}).get(
            "label", item["role"])
        item["presence_label"] = PRESENCES.get(
            item["presence"], item["presence"])
        item["participation_label"] = PARTICIPATIONS.get(
            item["participation_mode"], item["participation_mode"])
        members.append(item)
    return members


def rights_matrix() -> list[dict]:
    return [{
        "role": key,
        "label": meta["label"],
        "description": meta["description"],
        "droits": dict(meta["droits"]),
    } for key, meta in ROLES.items()]


def upsert_role(db, household_id, data: dict) -> dict:
    member_id = _optional_id(data.get("member_id"), "Membre invalide.")
    if not member_id or not _rows(
            db, "SELECT id FROM members WHERE id=? AND active=1",
            (member_id,)):
        raise ValueError("Membre introuvable dans le foyer.")
    role = _clean(data.get("role"), 40)
    if role not in ROLES:
        raise ValueError("Choisissez un rôle dans la liste.")
    presence = _clean(data.get("presence"), 40) or "resident"
    if presence not in PRESENCES:
        raise ValueError("Choisissez un statut de présence dans la liste.")
    participation = _clean(data.get("participation_mode"), 40) or "aucune"
    if participation not in PARTICIPATIONS:
        raise ValueError("Choisissez un mode de participation dans la liste.")
    start = parse_date(data.get("presence_start"), "Le début de présence")
    end = parse_date(data.get("presence_end"), "La fin de présence")
    if start and end and end < start:
        raise ValueError("La fin de présence précède son début.")
    amount = money(data.get("participation_amount"))
    percent = money(data.get("participation_percent"))
    if amount < 0 or not 0 <= percent <= 100:
        raise ValueError("Participation invalide (montant ≥ 0, "
                         "pourcentage entre 0 et 100).")
    db.execute(
        "INSERT INTO foyer_member_roles(household_id, member_id, role, "
        "presence, presence_start, presence_end, participation_mode, "
        "participation_amount, participation_percent, notes, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP) "
        "ON CONFLICT(household_id, member_id) DO UPDATE SET "
        "role=excluded.role, presence=excluded.presence, "
        "presence_start=excluded.presence_start, "
        "presence_end=excluded.presence_end, "
        "participation_mode=excluded.participation_mode, "
        "participation_amount=excluded.participation_amount, "
        "participation_percent=excluded.participation_percent, "
        "notes=excluded.notes, updated_at=CURRENT_TIMESTAMP",
        (household_id, member_id, role, presence, start, end,
         participation, amount, percent, _clean(data.get("notes"), 1000)))
    return next(m for m in list_members(db, household_id)
                if m["id"] == member_id)


def write_block_reason(db, household_id, email, account_role="") -> str:
    """Raison de blocage d'écriture dans ce module, ou chaîne vide.

    Application honnête et limitée du modèle de droits : si le
    compte connecté correspond à l'e-mail d'un membre déclaré
    « lecture seule », « enfant » ou « invité temporaire », les
    écritures du module sont refusées. Le super-admin n'est jamais
    bloqué. L'application aux autres écrans viendra avec les droits
    par membre complets (audit §8.9).
    """
    email = _clean(email, 200).lower()
    if not email or account_role == "super-admin":
        return ""
    if not _table_exists(db, "foyer_member_roles"):
        return ""
    rows = _rows(
        db, "SELECT r.role, m.name FROM foyer_member_roles r "
            "JOIN members m ON m.id = r.member_id "
            "WHERE r.household_id=? AND lower(m.email)=?",
        (household_id, email))
    if rows and rows[0]["role"] in ROLES_SANS_ECRITURE:
        label = ROLES[rows[0]["role"]]["label"]
        return (f"Votre rôle déclaré dans le foyer est « {label} » : "
                "ce module est en lecture seule pour vous. "
                "Le gestionnaire peut ajuster les rôles.")
    return ""


# ---------------------------------------------------------------------------
# Dépenses partagées : répartition au centime
# ---------------------------------------------------------------------------

def compute_shares(amount, split_mode, participants) -> list[dict]:
    """Répartit un montant entre participants, au centime près.

    ``participants`` : liste de dicts (member_id, name, weight,
    percent, amount selon le mode). La somme des parts vaut
    exactement le montant : le reste de division va aux premiers
    participants (plus forts restes), jamais perdu ni inventé.
    """
    total_cents = _cents(amount)
    if total_cents <= 0:
        raise ValueError("Le montant partagé doit être positif.")
    if split_mode not in SPLIT_MODES:
        raise ValueError("Choisissez un mode de répartition dans la liste.")
    if not participants:
        raise ValueError("Ajoutez au moins un participant à la dépense.")
    seen = set()
    prepared = []
    for raw in participants:
        member_id = _optional_id(raw.get("member_id"),
                                 "Participant invalide.")
        name = _clean(raw.get("name") or raw.get("person_name"), 120)
        if not member_id and not name:
            raise ValueError("Chaque participant est un membre ou un "
                             "tiers nommé.")
        key = person_key(member_id, name)
        if key in seen:
            raise ValueError("Un participant apparaît deux fois.")
        seen.add(key)
        prepared.append({
            "member_id": member_id, "person_name": name,
            "weight": float(raw.get("weight") or 0),
            "percent": float(raw.get("percent") or 0),
            "amount": money(raw.get("amount")),
        })
    if split_mode == "montants":
        shares = [_cents(p["amount"]) for p in prepared]
        if any(s < 0 for s in shares):
            raise ValueError("Une part ne peut pas être négative.")
        if sum(shares) != total_cents:
            raise ValueError(
                "La somme des parts libres doit valoir exactement le "
                f"montant ({total_cents / 100:.2f} €), elle vaut "
                f"{sum(shares) / 100:.2f} €.")
    else:
        if split_mode == "egal":
            weights = [1.0] * len(prepared)
        elif split_mode == "parts":
            weights = [p["weight"] for p in prepared]
            if any(w <= 0 for w in weights):
                raise ValueError("Chaque part pondérée doit être "
                                 "strictement positive.")
        else:  # pourcentage
            weights = [p["percent"] for p in prepared]
            if any(w < 0 for w in weights) or abs(sum(weights) - 100) > 0.01:
                raise ValueError("Les pourcentages doivent totaliser "
                                 "exactement 100 %.")
        total_weight = sum(weights)
        exact = [total_cents * w / total_weight for w in weights]
        shares = [int(value) for value in exact]
        remainder = total_cents - sum(shares)
        order = sorted(range(len(prepared)),
                       key=lambda i: exact[i] - shares[i], reverse=True)
        for index in order[:remainder]:
            shares[index] += 1
    for participant, share in zip(prepared, shares):
        participant["share_amount"] = share / 100
        if split_mode == "egal":
            participant["weight"] = 1
    return prepared


def _expense_payload(db, row, shares=None):
    item = dict(row)
    item["amount"] = money(item["amount"])
    item["archived"] = bool(item.get("archived_at"))
    item["split_label"] = SPLIT_MODES.get(item["split_mode"],
                                          item["split_mode"])
    if shares is None:
        shares = _rows(
            db, "SELECT * FROM foyer_shared_shares WHERE expense_id=? "
                "ORDER BY id", (item["id"],))
    item["shares"] = [{
        "member_id": s["member_id"],
        "person_name": s["person_name"],
        "weight": s["weight"], "percent": s["percent"],
        "share_amount": money(s["share_amount"]),
    } for s in shares]
    return item


def list_expenses(db, household_id, include_archived=False) -> list[dict]:
    sql = ("SELECT * FROM foyer_shared_expenses WHERE household_id=?")
    if not include_archived:
        sql += " AND archived_at=''"
    sql += " ORDER BY date DESC, id DESC"
    return [_expense_payload(db, row)
            for row in _rows(db, sql, (household_id,))]


def save_expense(db, household_id, data: dict, expense_id=None) -> dict:
    label = _clean(data.get("label"), 200)
    if not label:
        raise ValueError("Indiquez l'intitulé de la dépense partagée.")
    amount = money(data.get("amount"))
    if amount <= 0:
        raise ValueError("Le montant partagé doit être positif.")
    payer_id, payer_name = _resolve_person(
        db, data.get("payer_member_id"), data.get("payer_name"),
        "Qui a avancé")
    participants = []
    for raw in data.get("participants") or []:
        member_id, name = _resolve_person(
            db, raw.get("member_id"), raw.get("name"), "Participant")
        participants.append({**raw, "member_id": member_id, "name": name})
    split_mode = _clean(data.get("split_mode"), 40) or "egal"
    shares = compute_shares(amount, split_mode, participants)
    transaction_id = _optional_id(data.get("transaction_id"),
                                  "Opération liée invalide.")
    if transaction_id and not _rows(
            db, "SELECT id FROM transactions WHERE id=?",
            (transaction_id,)):
        raise ValueError("L'opération liée est introuvable.")
    values = (label, parse_date(data.get("date"), "La date"), amount,
              payer_id, payer_name, _clean(data.get("category"), 80),
              split_mode, transaction_id, _clean(data.get("notes"), 1000))
    if expense_id:
        existing = _rows(
            db, "SELECT id FROM foyer_shared_expenses "
                "WHERE id=? AND household_id=?", (expense_id, household_id))
        if not existing:
            raise ValueError("Dépense partagée introuvable.")
        db.execute(
            "UPDATE foyer_shared_expenses SET label=?, date=?, amount=?, "
            "payer_member_id=?, payer_name=?, category=?, split_mode=?, "
            "transaction_id=?, notes=?, updated_at=CURRENT_TIMESTAMP "
            "WHERE id=? AND household_id=?",
            (*values, expense_id, household_id))
        db.execute("DELETE FROM foyer_shared_shares WHERE expense_id=? "
                   "AND household_id=?", (expense_id, household_id))
    else:
        cursor = db.execute(
            "INSERT INTO foyer_shared_expenses(household_id, label, date, "
            "amount, payer_member_id, payer_name, category, split_mode, "
            "transaction_id, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (household_id, *values))
        expense_id = cursor.lastrowid
    for share in shares:
        db.execute(
            "INSERT INTO foyer_shared_shares(household_id, expense_id, "
            "member_id, person_name, weight, percent, share_amount) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (household_id, expense_id, share["member_id"],
             share["person_name"], share["weight"], share["percent"],
             share["share_amount"]))
    row = _rows(db, "SELECT * FROM foyer_shared_expenses WHERE id=?",
                (expense_id,))[0]
    return _expense_payload(db, row)


def archive_expense(db, household_id, expense_id, archived=True) -> bool:
    cursor = db.execute(
        "UPDATE foyer_shared_expenses SET archived_at=?, "
        "updated_at=CURRENT_TIMESTAMP WHERE id=? AND household_id=?",
        (date.today().isoformat() if archived else "",
         expense_id, household_id))
    return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Remboursements, soldes « qui doit quoi », règlement proposé
# ---------------------------------------------------------------------------

def list_reimbursements(db, household_id, include_archived=False):
    sql = "SELECT * FROM foyer_reimbursements WHERE household_id=?"
    if not include_archived:
        sql += " AND archived_at=''"
    sql += " ORDER BY date DESC, id DESC"
    items = []
    for row in _rows(db, sql, (household_id,)):
        item = dict(row)
        item["amount"] = money(item["amount"])
        item["archived"] = bool(item.get("archived_at"))
        items.append(item)
    return items


def save_reimbursement(db, household_id, data: dict,
                       reimbursement_id=None) -> dict:
    amount = money(data.get("amount"))
    if amount <= 0:
        raise ValueError("Le remboursement doit être positif.")
    from_id, from_name = _resolve_person(
        db, data.get("from_member_id"), data.get("from_name"), "De")
    to_id, to_name = _resolve_person(
        db, data.get("to_member_id"), data.get("to_name"), "Vers")
    if person_key(from_id, from_name) == person_key(to_id, to_name):
        raise ValueError("Un remboursement va d'une personne à une autre.")
    method = _clean(data.get("method"), 40) or "Virement"
    if method not in REIMBURSEMENT_METHODS:
        raise ValueError("Choisissez un moyen de remboursement dans la liste.")
    expense_id = _optional_id(data.get("expense_id"), "Dépense liée invalide.")
    if expense_id and not _rows(
            db, "SELECT id FROM foyer_shared_expenses "
                "WHERE id=? AND household_id=?", (expense_id, household_id)):
        raise ValueError("La dépense liée est introuvable.")
    values = (parse_date(data.get("date"), "La date"), amount,
              from_id, from_name, to_id, to_name, method, expense_id,
              _clean(data.get("notes"), 1000))
    if reimbursement_id:
        if not _rows(db, "SELECT id FROM foyer_reimbursements "
                         "WHERE id=? AND household_id=?",
                     (reimbursement_id, household_id)):
            raise ValueError("Remboursement introuvable.")
        db.execute(
            "UPDATE foyer_reimbursements SET date=?, amount=?, "
            "from_member_id=?, from_name=?, to_member_id=?, to_name=?, "
            "method=?, expense_id=?, notes=?, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=? AND household_id=?",
            (*values, reimbursement_id, household_id))
    else:
        cursor = db.execute(
            "INSERT INTO foyer_reimbursements(household_id, date, amount, "
            "from_member_id, from_name, to_member_id, to_name, method, "
            "expense_id, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (household_id, *values))
        reimbursement_id = cursor.lastrowid
    row = _rows(db, "SELECT * FROM foyer_reimbursements WHERE id=?",
                (reimbursement_id,))[0]
    item = dict(row)
    item["amount"] = money(item["amount"])
    item["archived"] = bool(item.get("archived_at"))
    return item


def archive_reimbursement(db, household_id, reimbursement_id,
                          archived=True) -> bool:
    cursor = db.execute(
        "UPDATE foyer_reimbursements SET archived_at=?, "
        "updated_at=CURRENT_TIMESTAMP WHERE id=? AND household_id=?",
        (date.today().isoformat() if archived else "",
         reimbursement_id, household_id))
    return cursor.rowcount > 0


def balances(db, household_id) -> dict:
    """Soldes « qui doit quoi », explicables ligne par ligne.

    Solde d'une personne = avancé − parts dues + remboursements
    versés − remboursements reçus. Positif : on lui doit. La somme
    de tous les soldes (tiers compris) vaut zéro par construction :
    chaque euro avancé est une part due par quelqu'un, chaque
    remboursement déplace le solde sans le créer. Les dépenses et
    remboursements archivés sont exclus.
    """
    persons = {}

    def person(member_id, name):
        key = person_key(member_id, name)
        if key not in persons:
            persons[key] = {
                "key": key, "member_id": member_id,
                "name": name, "is_tiers": not member_id,
                "advanced": 0.0, "owed": 0.0,
                "reimbursed_out": 0.0, "reimbursed_in": 0.0,
                "lines": [],
            }
        return persons[key]

    for expense in list_expenses(db, household_id):
        payer = person(expense["payer_member_id"], expense["payer_name"])
        payer["advanced"] = money(payer["advanced"] + expense["amount"])
        payer["lines"].append({
            "kind": "avance", "date": expense["date"],
            "label": expense["label"], "amount": expense["amount"],
            "detail": "A avancé la totalité de la dépense partagée."})
        for share in expense["shares"]:
            debtor = person(share["member_id"], share["person_name"])
            debtor["owed"] = money(debtor["owed"] + share["share_amount"])
            debtor["lines"].append({
                "kind": "part", "date": expense["date"],
                "label": expense["label"],
                "amount": -share["share_amount"],
                "detail": f"Part due ({expense['split_label'].lower()}), "
                          f"avancée par {expense['payer_name']}."})
    for item in list_reimbursements(db, household_id):
        giver = person(item["from_member_id"], item["from_name"])
        receiver = person(item["to_member_id"], item["to_name"])
        giver["reimbursed_out"] = money(
            giver["reimbursed_out"] + item["amount"])
        giver["lines"].append({
            "kind": "remboursement_verse", "date": item["date"],
            "label": f"Remboursement à {item['to_name']}",
            "amount": item["amount"],
            "detail": f"{item['method']} — réduit ce qu'il/elle doit."})
        receiver["reimbursed_in"] = money(
            receiver["reimbursed_in"] + item["amount"])
        receiver["lines"].append({
            "kind": "remboursement_recu", "date": item["date"],
            "label": f"Remboursement de {item['from_name']}",
            "amount": -item["amount"],
            "detail": f"{item['method']} — réduit ce qu'on lui doit."})
    result = []
    for item in persons.values():
        item["balance"] = money(
            item["advanced"] - item["owed"]
            + item["reimbursed_out"] - item["reimbursed_in"])
        item["lines"].sort(key=lambda line: (line["date"], line["label"]))
        item["formula"] = (
            "Solde = avancé − parts dues + remboursements versés "
            "− remboursements reçus. Positif : on lui doit ; "
            "négatif : il/elle doit.")
        result.append(item)
    result.sort(key=lambda item: (-abs(item["balance"]), item["name"]))
    return {
        "persons": result,
        "settlements": settlements(result),
        "total_check": money(sum(p["balance"] for p in result)),
        "formula": "Solde = avancé − parts dues + remboursements versés "
                   "− remboursements reçus. La somme de tous les soldes, "
                   "tiers compris, vaut 0 € : aucun euro n'est créé ni "
                   "perdu, et rien n'est additionné au budget du foyer.",
    }


def settlements(persons) -> list[dict]:
    """Proposition de règlement en un minimum de virements (glouton).

    Les plus gros débiteurs règlent les plus gros créanciers ;
    chaque virement solde au moins une personne, donc au plus
    n−1 virements. Proposition seulement : rien n'est encodé
    automatiquement, le remboursement réel s'encode à la main.
    """
    debtors = sorted(
        ([p["name"], -_cents(p["balance"])] for p in persons
         if _cents(p["balance"]) < 0),
        key=lambda item: -item[1])
    creditors = sorted(
        ([p["name"], _cents(p["balance"])] for p in persons
         if _cents(p["balance"]) > 0),
        key=lambda item: -item[1])
    result = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        amount = min(debtors[i][1], creditors[j][1])
        if amount > 0:
            result.append({"from_name": debtors[i][0],
                           "to_name": creditors[j][0],
                           "amount": amount / 100})
        debtors[i][1] -= amount
        creditors[j][1] -= amount
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1
    return result


# ---------------------------------------------------------------------------
# Enfants et garde
# ---------------------------------------------------------------------------

def _child_payload(row):
    item = dict(row)
    item["pension_amount"] = money(item["pension_amount"])
    item["archived"] = bool(item.get("archived_at"))
    item["garde_label"] = GARDE_MODES.get(item["garde_mode"],
                                          item["garde_mode"])
    item["rythme_label"] = GARDE_RYTHMES.get(item["garde_rythme"], "")
    item["pension_label"] = PENSION_DIRECTIONS.get(
        item["pension_direction"], item["pension_direction"])
    return item


def list_children(db, household_id, include_archived=False):
    sql = "SELECT * FROM foyer_children WHERE household_id=?"
    if not include_archived:
        sql += " AND archived_at=''"
    sql += " ORDER BY name"
    return [_child_payload(row) for row in _rows(db, sql, (household_id,))]


def save_child(db, household_id, data: dict, child_id=None) -> dict:
    member_id = _optional_id(data.get("member_id"), "Membre invalide.")
    name = _clean(data.get("name"), 120)
    if member_id:
        rows = _rows(db, "SELECT name FROM members WHERE id=?",
                     (member_id,))
        if not rows:
            raise ValueError("Membre introuvable dans le foyer.")
        name = name or rows[0]["name"]
    if not name:
        raise ValueError("Indiquez le prénom de l'enfant.")
    garde = _clean(data.get("garde_mode"), 40) or "principale"
    if garde not in GARDE_MODES:
        raise ValueError("Choisissez un mode de garde dans la liste.")
    rythme = _clean(data.get("garde_rythme"), 40)
    if rythme not in GARDE_RYTHMES:
        raise ValueError("Choisissez un rythme de garde dans la liste.")
    direction = _clean(data.get("pension_direction"), 40) or "aucune"
    if direction not in PENSION_DIRECTIONS:
        raise ValueError("Choisissez le sens de la pension alimentaire.")
    pension_amount = money(data.get("pension_amount"))
    if pension_amount < 0:
        raise ValueError("La pension alimentaire ne peut pas être négative.")
    if direction != "aucune" and pension_amount <= 0:
        raise ValueError("Indiquez le montant mensuel de la pension "
                         "alimentaire, ou choisissez « aucune ».")
    try:
        pension_day = int(data.get("pension_day") or 1)
    except (TypeError, ValueError):
        raise ValueError("Jour de pension invalide.")
    if not 1 <= pension_day <= 28:
        raise ValueError("Le jour de pension va de 1 à 28 "
                         "(tous les mois existent).")
    values = (member_id, name,
              parse_date(data.get("birth_date"), "La naissance"),
              _clean(data.get("school"), 160), garde, rythme,
              _clean(data.get("other_parent_name"), 120), direction,
              pension_amount, pension_day,
              _clean(data.get("frais_partages"), 1000),
              parse_date(data.get("next_review_date"),
                         "La prochaine révision"),
              _clean(data.get("notes"), 1000))
    if child_id:
        if not _rows(db, "SELECT id FROM foyer_children "
                         "WHERE id=? AND household_id=?",
                     (child_id, household_id)):
            raise ValueError("Fiche enfant introuvable.")
        db.execute(
            "UPDATE foyer_children SET member_id=?, name=?, birth_date=?, "
            "school=?, garde_mode=?, garde_rythme=?, other_parent_name=?, "
            "pension_direction=?, pension_amount=?, pension_day=?, "
            "frais_partages=?, next_review_date=?, notes=?, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=? AND household_id=?",
            (*values, child_id, household_id))
    else:
        cursor = db.execute(
            "INSERT INTO foyer_children(household_id, member_id, name, "
            "birth_date, school, garde_mode, garde_rythme, "
            "other_parent_name, pension_direction, pension_amount, "
            "pension_day, frais_partages, next_review_date, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (household_id, *values))
        child_id = cursor.lastrowid
    return _child_payload(_rows(
        db, "SELECT * FROM foyer_children WHERE id=?", (child_id,))[0])


def archive_child(db, household_id, child_id, archived=True) -> bool:
    cursor = db.execute(
        "UPDATE foyer_children SET archived_at=?, "
        "updated_at=CURRENT_TIMESTAMP WHERE id=? AND household_id=?",
        (date.today().isoformat() if archived else "",
         child_id, household_id))
    return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Animaux : fiche du cœur + suivi de soins du module
# ---------------------------------------------------------------------------

def list_pets(db, household_id) -> list[dict]:
    """Animaux du cœur (lecture seule) enrichis du suivi de soins."""
    if not _table_exists(db, "household_pets"):
        return []
    care = {}
    if _table_exists(db, "foyer_pet_care"):
        care = {row["pet_id"]: row for row in _rows(
            db, "SELECT * FROM foyer_pet_care WHERE household_id=?",
            (household_id,))}
    names = _member_names(db)
    pets = []
    for row in _rows(
            db, "SELECT id, name, species, breed, birth_date, sex, "
                "member_id, notes FROM household_pets WHERE active=1 "
                "ORDER BY name"):
        item = dict(row)
        item["member_name"] = names.get(item.get("member_id"), "")
        suivi = care.get(item["id"]) or {}
        item["care"] = {
            "vet_name": suivi.get("vet_name", ""),
            "chip_number": suivi.get("chip_number", ""),
            "sterilized": bool(suivi.get("sterilized")),
            "next_vaccine_date": suivi.get("next_vaccine_date", ""),
            "next_vet_date": suivi.get("next_vet_date", ""),
            "insurance_ref": suivi.get("insurance_ref", ""),
            "food_notes": suivi.get("food_notes", ""),
            "notes": suivi.get("notes", ""),
            "declared": bool(suivi),
        }
        pets.append(item)
    return pets


def save_pet_care(db, household_id, pet_id, data: dict) -> dict:
    pet_id = _optional_id(pet_id, "Animal invalide.")
    if not pet_id or not _rows(
            db, "SELECT id FROM household_pets WHERE id=? AND active=1",
            (pet_id,)):
        raise ValueError("Animal introuvable dans le foyer "
                         "(fiche à créer dans Mon ménage).")
    values = (_clean(data.get("vet_name"), 160),
              _clean(data.get("chip_number"), 60),
              1 if data.get("sterilized") else 0,
              parse_date(data.get("next_vaccine_date"),
                         "Le prochain vaccin"),
              parse_date(data.get("next_vet_date"),
                         "Le prochain rendez-vous vétérinaire"),
              _clean(data.get("insurance_ref"), 120),
              _clean(data.get("food_notes"), 1000),
              _clean(data.get("notes"), 1000))
    db.execute(
        "INSERT INTO foyer_pet_care(household_id, pet_id, vet_name, "
        "chip_number, sterilized, next_vaccine_date, next_vet_date, "
        "insurance_ref, food_notes, notes, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP) "
        "ON CONFLICT(household_id, pet_id) DO UPDATE SET "
        "vet_name=excluded.vet_name, chip_number=excluded.chip_number, "
        "sterilized=excluded.sterilized, "
        "next_vaccine_date=excluded.next_vaccine_date, "
        "next_vet_date=excluded.next_vet_date, "
        "insurance_ref=excluded.insurance_ref, "
        "food_notes=excluded.food_notes, notes=excluded.notes, "
        "updated_at=CURRENT_TIMESTAMP",
        (household_id, pet_id, *values))
    return next(p for p in list_pets(db, household_id)
                if p["id"] == pet_id)


# ---------------------------------------------------------------------------
# Inventaire du foyer
# ---------------------------------------------------------------------------

def _inventory_payload(row):
    item = dict(row)
    item["purchase_value"] = money(item["purchase_value"])
    item["current_value"] = money(item["current_value"])
    item["insured"] = bool(item.get("insured"))
    item["archived"] = bool(item.get("archived_at"))
    return item


def list_inventory(db, household_id, include_archived=False):
    sql = "SELECT * FROM foyer_inventory WHERE household_id=?"
    if not include_archived:
        sql += " AND archived_at=''"
    sql += " ORDER BY category, label"
    return [_inventory_payload(row)
            for row in _rows(db, sql, (household_id,))]


def save_inventory(db, household_id, data: dict, item_id=None) -> dict:
    label = _clean(data.get("label"), 200)
    if not label:
        raise ValueError("Indiquez l'objet à inventorier.")
    category = _clean(data.get("category"), 60) or "Autre"
    if category not in INVENTORY_CATEGORIES:
        raise ValueError("Choisissez une catégorie dans la liste.")
    condition = _clean(data.get("condition"), 40) or "Bon état"
    if condition not in INVENTORY_CONDITIONS:
        raise ValueError("Choisissez un état dans la liste.")
    owner_id = _optional_id(data.get("owner_member_id"),
                            "Propriétaire invalide.")
    owner_name = _clean(data.get("owner_name"), 120)
    if owner_id:
        rows = _rows(db, "SELECT name FROM members WHERE id=?",
                     (owner_id,))
        if not rows:
            raise ValueError("Propriétaire introuvable dans le foyer.")
        owner_name = rows[0]["name"]
    purchase_value = money(data.get("purchase_value"))
    current_value = money(data.get("current_value"))
    if purchase_value < 0 or current_value < 0:
        raise ValueError("Les valeurs de l'inventaire sont positives.")
    values = (label, category, _clean(data.get("room"), 80), owner_id,
              owner_name,
              parse_date(data.get("purchase_date"), "La date d'achat"),
              purchase_value, current_value,
              _clean(data.get("serial_number"), 120),
              parse_date(data.get("warranty_until"), "La fin de garantie"),
              1 if data.get("insured") else 0, condition,
              _clean(data.get("notes"), 1000))
    if item_id:
        if not _rows(db, "SELECT id FROM foyer_inventory "
                         "WHERE id=? AND household_id=?",
                     (item_id, household_id)):
            raise ValueError("Objet d'inventaire introuvable.")
        db.execute(
            "UPDATE foyer_inventory SET label=?, category=?, room=?, "
            "owner_member_id=?, owner_name=?, purchase_date=?, "
            "purchase_value=?, current_value=?, serial_number=?, "
            "warranty_until=?, insured=?, condition=?, notes=?, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=? AND household_id=?",
            (*values, item_id, household_id))
    else:
        cursor = db.execute(
            "INSERT INTO foyer_inventory(household_id, label, category, "
            "room, owner_member_id, owner_name, purchase_date, "
            "purchase_value, current_value, serial_number, "
            "warranty_until, insured, condition, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (household_id, *values))
        item_id = cursor.lastrowid
    return _inventory_payload(_rows(
        db, "SELECT * FROM foyer_inventory WHERE id=?", (item_id,))[0])


def archive_inventory(db, household_id, item_id, archived=True) -> bool:
    cursor = db.execute(
        "UPDATE foyer_inventory SET archived_at=?, "
        "updated_at=CURRENT_TIMESTAMP WHERE id=? AND household_id=?",
        (date.today().isoformat() if archived else "",
         item_id, household_id))
    return cursor.rowcount > 0


def inventory_totals(items) -> dict:
    """Totaux explicables de l'inventaire (archivés exclus en amont)."""
    by_category = {}
    for item in items:
        bucket = by_category.setdefault(
            item["category"], {"category": item["category"], "count": 0,
                               "current_value": 0.0})
        bucket["count"] += 1
        bucket["current_value"] = money(
            bucket["current_value"] + item["current_value"])
    return {
        "count": len(items),
        "purchase_total": money(sum(i["purchase_value"] for i in items)),
        "current_total": money(sum(i["current_value"] for i in items)),
        "insured_count": sum(1 for i in items if i["insured"]),
        "by_category": sorted(by_category.values(),
                              key=lambda b: -b["current_value"]),
        "formula": "Valeur actuelle totale = somme des valeurs actuelles "
                   "estimées encodées objet par objet (archivés exclus). "
                   "Estimation du foyer, pas une expertise : elle sert "
                   "à l'assurance et à la transmission, pas au budget.",
    }


# ---------------------------------------------------------------------------
# Synthèse et échéances vers le Pilotage
# ---------------------------------------------------------------------------

def summary(db, household_id, today=None) -> dict:
    today = today or date.today()
    members = list_members(db, household_id)
    soldes = balances(db, household_id)
    children = list_children(db, household_id)
    pets = list_pets(db, household_id)
    inventory = list_inventory(db, household_id)
    care_due = []
    for pet in pets:
        for field, label in (("next_vaccine_date", "Vaccin"),
                             ("next_vet_date", "Vétérinaire")):
            due = pet["care"].get(field)
            if due:
                care_due.append({"pet": pet["name"], "kind": label,
                                 "date": due})
    care_due.sort(key=lambda item: item["date"])
    warranties = sorted(
        ({"label": i["label"], "date": i["warranty_until"]}
         for i in inventory if i["warranty_until"]),
        key=lambda item: item["date"])
    return {
        "members_count": len(members),
        "declared_roles": sum(1 for m in members if m["declared"]),
        "open_balances": [p for p in soldes["persons"]
                          if abs(p["balance"]) >= 0.01],
        "settlements": soldes["settlements"],
        "children_count": len(children),
        "pets_count": len(pets),
        "next_care": care_due[:3],
        "inventory": inventory_totals(inventory),
        "next_warranties": [w for w in warranties
                            if w["date"] >= today.isoformat()][:3],
    }


def _monthly_occurrences(day_number, start, end):
    """Occurrences mensuelles d'un jour (1-28) dans la fenêtre."""
    result = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        candidate = date(year, month,
                         min(day_number, calendar.monthrange(year, month)[1]))
        if start <= candidate <= end:
            result.append(candidate)
        month += 1
        if month > 12:
            month = 1
            year += 1
    return result


def deadlines(db, household_id, start, end) -> list[dict]:
    """Fournisseur d'échéances déclaré (Lot 2) : famille « foyer ».

    Pension alimentaire mensuelle (reçue = entrée, versée = sortie),
    révision de garde, vaccins et rendez-vous vétérinaires, fins de
    garantie de l'inventaire, fins de présence temporaire. Lecture
    seule, isolé par foyer ; le Pilotage n'interroge que les plugins
    actifs et n'affiche que les familles adoptées.
    """
    items = []
    if not _table_exists(db, "foyer_children"):
        return items
    start_iso, end_iso = start.isoformat(), end.isoformat()

    def add(key, due, title, detail, amount=None, direction="neutre"):
        items.append({
            "key": key, "date": due, "title": title, "detail": detail,
            "amount": amount, "direction": direction, "family": "foyer",
            "view": "module/foyer", "action": "Ouvrir Foyer réel",
        })

    for child in list_children(db, household_id):
        if child["pension_direction"] in ("recue", "versee") \
                and child["pension_amount"] > 0:
            recue = child["pension_direction"] == "recue"
            for due in _monthly_occurrences(child["pension_day"],
                                            start, end):
                add(f"foyer:pension:{child['id']}:{due.isoformat()}",
                    due.isoformat(),
                    f"Pension alimentaire — {child['name']}",
                    ("À recevoir" if recue else "À verser")
                    + (f" (autre parent : {child['other_parent_name']})"
                       if child["other_parent_name"] else "")
                    + ". Échéance informative du module Foyer réel.",
                    amount=child["pension_amount"],
                    direction="entree" if recue else "sortie")
        review = child["next_review_date"]
        if review and start_iso <= review <= end_iso:
            add(f"foyer:garde:{child['id']}", review,
                f"Révision de garde — {child['name']}",
                f"{child['garde_label']}"
                + (f", {child['rythme_label'].lower()}"
                   if child["rythme_label"] else "")
                + ". Date encodée dans Foyer réel.")
    for pet in list_pets(db, household_id):
        for field, label in (("next_vaccine_date", "Vaccin"),
                             ("next_vet_date", "Rendez-vous vétérinaire")):
            due = pet["care"].get(field)
            if due and start_iso <= due <= end_iso:
                add(f"foyer:animal:{pet['id']}:{field}", due,
                    f"{label} — {pet['name']}",
                    f"{pet['species']}"
                    + (f", {pet['care']['vet_name']}"
                       if pet["care"].get("vet_name") else "")
                    + ". Suivi encodé dans Foyer réel.")
    for item in list_inventory(db, household_id):
        due = item["warranty_until"]
        if due and start_iso <= due <= end_iso:
            add(f"foyer:garantie:{item['id']}", due,
                f"Fin de garantie — {item['label']}",
                f"{item['category']}"
                + (f", {item['room']}" if item["room"] else "")
                + ". Inventaire du foyer.")
    for member in list_members(db, household_id):
        due = member.get("presence_end") or ""
        if due and member["presence"] == "heberge" \
                and start_iso <= due <= end_iso:
            add(f"foyer:presence:{member['id']}", due,
                f"Fin de présence — {member['name']}",
                f"{member['presence_label']} : période encodée dans "
                "Foyer réel, à confirmer ou prolonger.")
    items.sort(key=lambda item: (item["date"], item["title"]))
    return items
