"""Couche transversale de GestiMénage (Lot 2, audit §3.7/§7/§9).

Centre d'alertes unifié avec mémoire, seuils réglables et niveaux,
adoption par familles de règles (anti-fatigue d'alerte), fournisseurs
d'échéances déclarés par chaque plugin actif, checklist vivante
adoptable avec éléments manuels et revue mensuelle au jour pivot,
calendrier des 60 prochains jours, prévision de trésorerie 30/60/90
jours par compte explicable au clic, recherche globale v1 et
engagements récurrents unifiés en lecture seule.

Répartition noyau / plugin, comme Entretien (Lot 1) : la logique et
les tables vivent ici, dans le noyau — la cloche d'alertes du cœur
respecte mémoire, seuils et adoption même si l'écran est désactivé.
L'écran intégré « Pilotage du foyer » est le plugin ``pilotage``,
activable par foyer ; désactivé, l'écran disparaît, les données
(mémoire, seuils, checklist) restent.

Règle de comptage unique (trésorerie) : la prévision part du solde
encodé de chaque compte, supposé actuel, et n'ajoute que des flux
datés futurs non encore dans ce solde — opérations à valider datées
et occurrences de récurrences pas encore générées. Emprunts, loyers,
primes et échéances de plugins sont affichés au calendrier mais
jamais additionnés à la prévision : s'ils sont aussi encodés en
récurrence ou en opération à valider, les compter deux fois serait
une erreur. Le prévisionnel mensuel existant (solde d'ouverture du
mois budgétaire + validées imputées + à-valider imputées) reste une
autre lecture : les deux se recoupent sur les à-valider et ne
s'additionnent jamais.
"""

from __future__ import annotations

import calendar as _calendar
import hashlib
import json
import re
import sqlite3
import unicodedata
from datetime import date, timedelta

# ---------------------------------------------------------------------------
# Familles de règles : adoption séparée pour les alertes et la checklist.
# Par défaut, seules les familles historiques du cœur alertent (continuité
# de la cloche) et seules trois familles alimentent la checklist : le reste
# s'adopte en un geste, pour ne pas créer de fatigue d'alerte.
# ---------------------------------------------------------------------------
FAMILIES = {
    "revue_mensuelle": {
        "label": "Revue mensuelle au pivot",
        "description": "Le rendez-vous mensuel aligné sur le jour pivot : soldes, échéances, trésorerie, classement.",
        "alert_default": False, "checklist_default": True, "source": "noyau",
    },
    "operations": {
        "label": "Opérations",
        "description": "Opérations à valider et dépenses encore « À classer ».",
        "alert_default": True, "checklist_default": True, "source": "noyau",
    },
    "comptes": {
        "label": "Comptes et liquidités",
        "description": "Compte des opérations désigné, liquidités d'avance, jalons de solde anciens.",
        "alert_default": True, "checklist_default": True, "source": "noyau",
    },
    "budget": {
        "label": "Budget du mois",
        "description": "Dernier mois renseigné déficitaire, montant sur compte non saisi.",
        "alert_default": True, "checklist_default": False, "source": "noyau",
    },
    "locations": {
        "label": "Locations & rentes",
        "description": "Loyers non enregistrés et prochaines échéances de loyer.",
        "alert_default": True, "checklist_default": False, "source": "noyau",
    },
    "emprunts": {
        "label": "Emprunts",
        "description": "Endettement, échéances d'emprunt non enregistrées ou à venir.",
        "alert_default": True, "checklist_default": False, "source": "noyau",
    },
    "assurances": {
        "label": "Assurances du cœur",
        "description": "Polices du cœur arrivées à échéance encore « Active ».",
        "alert_default": True, "checklist_default": False, "source": "noyau",
    },
    "sauvegarde": {
        "label": "Sauvegarde",
        "description": "Sauvegarde de la base en échec, en retard ou absente.",
        "alert_default": True, "checklist_default": False, "source": "noyau",
    },
    "projets": {
        "label": "Projets",
        "description": "Jalons et dates cibles du plugin Projets.",
        "alert_default": False, "checklist_default": False, "source": "projets",
    },
    "vacances": {
        "label": "Voyages",
        "description": "Départs et étapes du plugin Voyages.",
        "alert_default": False, "checklist_default": False, "source": "vacances",
    },
    "loisirs": {
        "label": "Loisirs & activités",
        "description": "Fins d'activité ou d'abonnement du plugin Loisirs.",
        "alert_default": False, "checklist_default": False, "source": "loisirs",
    },
    "protection": {
        "label": "Protection",
        "description": "Renouvellements et fins de polices du plugin Protection.",
        "alert_default": False, "checklist_default": False, "source": "protection",
    },
    "sante": {
        "label": "Santé",
        "description": "Prochains suivis et fins de prise en charge du plugin Santé.",
        "alert_default": False, "checklist_default": False, "source": "sante",
    },
    "fiscal": {
        "label": "Fiscal",
        "description": "Dépôt, paiement et remboursements du plugin Fiscal.",
        "alert_default": False, "checklist_default": False, "source": "fiscal",
    },
    "pension": {
        "label": "Pension",
        "description": "Dates de pension et fins de piliers du plugin Pension.",
        "alert_default": False, "checklist_default": False, "source": "pension",
    },
    "foyer": {
        "label": "Foyer réel",
        "description": "Pension alimentaire, révision de garde, soins "
                       "animaux, fins de garantie et de présence du "
                       "plugin Foyer réel.",
        "alert_default": False, "checklist_default": False, "source": "foyer",
    },
    "vehicule": {
        "label": "Véhicule",
        "description": "Contrôle technique, renouvellement "
                       "d'assurance, entretiens et permutation des "
                       "pneus du plugin Véhicule.",
        "alert_default": False, "checklist_default": False,
        "source": "vehicule",
    },
    "maison": {
        "label": "Maison",
        "description": "Fins de garantie et entretiens de la maison "
                       "(chaudière, ramonage, VMC…) du plugin Maison.",
        "alert_default": False, "checklist_default": False,
        "source": "maison",
    },
    "energie": {
        "label": "Énergie",
        "description": "Fins de contrat et relevés à faire des "
                       "compteurs du plugin Énergie.",
        "alert_default": False, "checklist_default": False,
        "source": "energie",
    },
    "entretien_maison": {
        "label": "Entretien maison",
        "description": "Plans d'entretien du logement (chaudière, "
                       "ramonage, VMC, gouttières…) du plugin "
                       "Entretien maison, dédupliqués contre Maison.",
        "alert_default": False, "checklist_default": False,
        "source": "entretien_maison",
    },
    "entretien_vehicule": {
        "label": "Entretien véhicule",
        "description": "Plans d'entretien des véhicules (révision, "
                       "vidange, pneus, freins…) du plugin "
                       "Entretien véhicule, dédupliqués contre "
                       "Véhicule.",
        "alert_default": False, "checklist_default": False,
        "source": "entretien_vehicule",
    },
    "jardin": {
        "label": "Jardin",
        "description": "Plans de jardin saisonniers ou récurrents "
                       "(tonte, taille, plantation, hivernage…) "
                       "du plugin Jardin.",
        "alert_default": False, "checklist_default": False,
        "source": "jardin",
    },
    "documents": {
        "label": "Documents",
        "description": "Expirations de documents consignées au registre "
                       "Documents (actes, certificats, garanties…).",
        "alert_default": False, "checklist_default": False,
        "source": "documents",
    },
    "appareils": {
        "label": "Appareils",
        "description": "Plans d'entretien des appareils "
                       "(détartrage, filtres, nettoyage…) du plugin "
                       "Appareils, dédupliqués contre Maison.",
        "alert_default": False, "checklist_default": False,
        "source": "appareils",
    },
}

# Types d'alerte historiques du cœur -> famille d'adoption.
ALERT_TYPE_FAMILY = {
    "loyers": "locations",
    "liquidite": "comptes",
    "comptes": "comptes",
    "dette": "emprunts",
    "echeance_emprunt": "emprunts",
    "deficit": "budget",
    "releve": "budget",
    "a_valider": "operations",
    "a_classer": "operations",
    "assurance_echeance": "assurances",
    "sauvegarde": "sauvegarde",
}

LEVELS = {"info": 0, "attention": 1, "urgent": 2}
LEVEL_LABELS = {"info": "Information", "attention": "Attention", "urgent": "Urgent"}

THRESHOLD_DEFAULTS = {
    "deadline_alert_days": 14,      # échéance signalée à J-14 par défaut
    "liquidity_months": 0.5,        # liquidités < ½ mois de dépenses moyennes
    "debt_ratio_attention": 4.0,    # capital restant dû > 4 × recettes annuelles
    "debt_ratio_urgent": 8.0,
    "loan_grace_days": 7,           # échéance d'emprunt dépassée de plus de 7 jours
    "snooze_days": 7,               # report par défaut d'une alerte
    "min_level": "info",            # niveau minimal affiché dans la cloche
}
THRESHOLD_BOUNDS = {
    "deadline_alert_days": (1, 60),
    "liquidity_months": (0, 6),
    "debt_ratio_attention": (0.5, 50),
    "debt_ratio_urgent": (0.5, 100),
    "loan_grace_days": (0, 60),
    "snooze_days": (1, 90),
}

MEMORY_STATES = ("seen", "snoozed", "dismissed", "muted")
CHECKLIST_STATUSES = ("todo", "done", "skipped")


def init_schema(db: sqlite3.Connection) -> None:
    """Tables transversales, isolées par foyer, idempotent."""
    db.executescript("""
        CREATE TABLE IF NOT EXISTS transversal_settings (
            household_id TEXT PRIMARY KEY,
            settings_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS transversal_alert_memory (
            household_id TEXT NOT NULL DEFAULT 'default',
            alert_key TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'seen',
            fingerprint TEXT NOT NULL DEFAULT '',
            snooze_until TEXT NOT NULL DEFAULT '',
            seen_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (household_id, alert_key)
        );
        CREATE TABLE IF NOT EXISTS transversal_checklist_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            family TEXT NOT NULL DEFAULT 'manuel',
            rule_key TEXT NOT NULL DEFAULT '',
            period_key TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            due_date TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'todo',
            manual INTEGER NOT NULL DEFAULT 0,
            link TEXT NOT NULL DEFAULT '',
            done_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (household_id, rule_key, period_key)
        );
        CREATE INDEX IF NOT EXISTS ix_transversal_checklist
            ON transversal_checklist_items(household_id, period_key, status);
    """)


# ---------------------------------------------------------------------------
# Petits utilitaires
# ---------------------------------------------------------------------------

def _parse_date(value) -> date | None:
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def _money(value) -> float:
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _normalise(text) -> str:
    raw = unicodedata.normalize("NFKD", str(text or "").lower())
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", raw).strip()


def _table_exists(db, name: str) -> bool:
    try:
        return db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (name,)).fetchone() is not None
    except sqlite3.Error:
        return False


def _rows(db, sql, params=()):
    try:
        return db.execute(sql, params).fetchall()
    except sqlite3.Error:
        return []


def fingerprint(alert: dict) -> str:
    """Empreinte de l'état signalé : si la situation change, l'alerte écartée revient."""
    basis = f"{alert.get('title', '')}|{alert.get('message', '')}|{alert.get('gravite', '')}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Réglages : seuils, niveaux, adoption par familles
# ---------------------------------------------------------------------------

def default_settings() -> dict:
    return {
        "thresholds": dict(THRESHOLD_DEFAULTS),
        "alert_families": {key: bool(meta["alert_default"])
                           for key, meta in FAMILIES.items()},
        "checklist_families": {key: bool(meta["checklist_default"])
                               for key, meta in FAMILIES.items()},
    }


def get_settings(db, household_id: str) -> dict:
    settings = default_settings()
    if not _table_exists(db, "transversal_settings"):
        return settings
    row = db.execute(
        "SELECT settings_json FROM transversal_settings WHERE household_id=?",
        (household_id,)).fetchone()
    if not row:
        return settings
    try:
        stored = json.loads(row["settings_json"] or "{}")
    except (TypeError, ValueError):
        return settings
    if not isinstance(stored, dict):
        return settings
    for key, value in (stored.get("thresholds") or {}).items():
        if key in settings["thresholds"]:
            settings["thresholds"][key] = value
    for section in ("alert_families", "checklist_families"):
        for key, value in (stored.get(section) or {}).items():
            if key in settings[section]:
                settings[section][key] = bool(value)
    return settings


def validate_settings(payload: dict, current: dict) -> dict:
    """Fusionne et borne les réglages reçus ; lève ValueError si invalide."""
    if not isinstance(payload, dict):
        raise ValueError("Réglages illisibles.")
    settings = json.loads(json.dumps(current))
    thresholds = payload.get("thresholds")
    if thresholds is not None:
        if not isinstance(thresholds, dict):
            raise ValueError("Seuils illisibles.")
        for key, value in thresholds.items():
            if key == "min_level":
                if value not in LEVELS:
                    raise ValueError("Niveau minimal invalide (info, attention ou urgent).")
                settings["thresholds"][key] = value
            elif key in THRESHOLD_BOUNDS:
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    raise ValueError(f"Seuil « {key} » non numérique.")
                low, high = THRESHOLD_BOUNDS[key]
                if not low <= number <= high:
                    raise ValueError(
                        f"Seuil « {key} » hors limites ({low} à {high}).")
                settings["thresholds"][key] = (
                    int(number) if float(number).is_integer()
                    and key != "liquidity_months" else number)
            else:
                raise ValueError(f"Seuil inconnu : {key}.")
        if (settings["thresholds"]["debt_ratio_urgent"]
                < settings["thresholds"]["debt_ratio_attention"]):
            raise ValueError(
                "Le seuil d'endettement urgent doit être au moins égal au seuil d'attention.")
    for section in ("alert_families", "checklist_families"):
        values = payload.get(section)
        if values is None:
            continue
        if not isinstance(values, dict):
            raise ValueError("Adoption par familles illisible.")
        for key, value in values.items():
            if key not in FAMILIES:
                raise ValueError(f"Famille de règles inconnue : {key}.")
            settings[section][key] = bool(value)
    return settings


def save_settings(db, household_id: str, settings: dict) -> dict:
    init_schema(db)
    db.execute(
        "INSERT INTO transversal_settings(household_id, settings_json, updated_at) "
        "VALUES(?, ?, CURRENT_TIMESTAMP) ON CONFLICT(household_id) DO UPDATE SET "
        "settings_json=excluded.settings_json, updated_at=CURRENT_TIMESTAMP",
        (household_id, json.dumps(settings, ensure_ascii=False)))
    return settings


def families_payload(settings: dict) -> list[dict]:
    return [{
        "id": key, "label": meta["label"], "description": meta["description"],
        "source": meta["source"],
        "alert_adopted": bool(settings["alert_families"].get(key)),
        "checklist_adopted": bool(settings["checklist_families"].get(key)),
    } for key, meta in FAMILIES.items()]


# ---------------------------------------------------------------------------
# Mémoire des alertes : vu / reporter / écarter / ne plus signaler
# ---------------------------------------------------------------------------

def get_memory(db, household_id: str) -> dict:
    if not _table_exists(db, "transversal_alert_memory"):
        return {}
    return {row["alert_key"]: dict(row) for row in db.execute(
        "SELECT * FROM transversal_alert_memory WHERE household_id=?",
        (household_id,)).fetchall()}


def set_memory(db, household_id: str, alert_key: str, state: str,
               alert_fingerprint: str = "", snooze_days: int = 7,
               today: date | None = None) -> dict:
    if state not in (*MEMORY_STATES, "clear"):
        raise ValueError("État d'alerte invalide (vu, reporter, écarter, ne plus signaler).")
    if not str(alert_key or "").strip():
        raise ValueError("Alerte introuvable.")
    init_schema(db)
    today = today or date.today()
    if state == "clear":
        db.execute(
            "DELETE FROM transversal_alert_memory WHERE household_id=? AND alert_key=?",
            (household_id, alert_key))
        return {"alert_key": alert_key, "state": "clear"}
    snooze_until = ""
    if state == "snoozed":
        days = max(1, min(90, int(snooze_days or 7)))
        snooze_until = (today + timedelta(days=days)).isoformat()
    db.execute(
        "INSERT INTO transversal_alert_memory"
        "(household_id, alert_key, state, fingerprint, snooze_until, seen_at, updated_at) "
        "VALUES(?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP) "
        "ON CONFLICT(household_id, alert_key) DO UPDATE SET state=excluded.state, "
        "fingerprint=excluded.fingerprint, snooze_until=excluded.snooze_until, "
        "seen_at=excluded.seen_at, updated_at=CURRENT_TIMESTAMP",
        (household_id, alert_key, state, alert_fingerprint, snooze_until,
         today.isoformat()))
    return {"alert_key": alert_key, "state": state, "snooze_until": snooze_until}


def apply_memory(alerts: list[dict], memory: dict, settings: dict,
                 today: date | None = None) -> tuple[list[dict], list[dict]]:
    """Sépare les alertes visibles des masquées (mémoire, adoption, niveau).

    Une alerte « vue » reste visible mais marquée ; reportée, écartée
    (à empreinte inchangée), tue, d'une famille non adoptée ou sous le
    niveau minimal, elle est masquée et comptée à part, jamais perdue.
    """
    today = today or date.today()
    min_level = LEVELS.get(settings["thresholds"].get("min_level", "info"), 0)
    visible, hidden = [], []
    for alert in alerts:
        item = dict(alert)
        item["family"] = item.get("family") or ALERT_TYPE_FAMILY.get(
            item.get("type", ""), "operations")
        item["level"] = item.get("gravite", "info")
        item["level_label"] = LEVEL_LABELS.get(item["level"], item["level"])
        item["fingerprint"] = fingerprint(item)
        record = memory.get(item["id"]) or {}
        state = record.get("state", "")
        reason = ""
        if not settings["alert_families"].get(item["family"], False):
            reason = "famille_non_adoptee"
        elif LEVELS.get(item["level"], 0) < min_level:
            reason = "sous_niveau_minimal"
        elif state == "muted":
            reason = "ne_plus_signaler"
        elif state == "snoozed" and str(record.get("snooze_until") or "") > today.isoformat():
            reason = "reportee"
        elif state == "dismissed" and record.get("fingerprint") == item["fingerprint"]:
            reason = "ecartee"
        item["memory_state"] = state if state in MEMORY_STATES else ""
        item["seen"] = state == "seen"
        item["snooze_until"] = record.get("snooze_until", "") if state == "snoozed" else ""
        if reason:
            item["hidden_reason"] = reason
            hidden.append(item)
        else:
            visible.append(item)
    visible.sort(key=lambda a: (LEVELS.get(a["level"], 0) * -1, a["id"]))
    return visible, hidden


def deadline_alerts(deadlines: list[dict], settings: dict,
                    today: date | None = None) -> list[dict]:
    """Transforme les échéances proches des familles adoptées en alertes."""
    today = today or date.today()
    window = int(settings["thresholds"].get("deadline_alert_days", 14))
    alerts = []
    for item in deadlines:
        due = _parse_date(item.get("date"))
        if due is None:
            continue
        days = (due - today).days
        if days > window:
            continue
        family = item.get("family", "operations")
        if not settings["alert_families"].get(family, False):
            continue
        if days < 0:
            level, when = "attention", f"en retard de {-days} jour(s)"
        elif days == 0:
            level, when = "attention", "aujourd'hui"
        elif days <= 3:
            level, when = "attention", f"dans {days} jour(s)"
        else:
            level, when = "info", f"dans {days} jour(s)"
        amount = item.get("amount")
        amount_text = ""
        if amount is not None:
            amount_text = f" Montant : {abs(_money(amount)):,.2f} €.".replace(",", " ")
        alerts.append({
            "id": f"echeance:{item['key']}",
            "gravite": level, "type": "echeance", "family": family,
            "type_label": FAMILIES.get(family, {}).get("label", family),
            "title": f"Échéance {when} : {item['title']}",
            "message": (item.get("detail") or "") + amount_text,
            "view": item.get("view", "overview"),
            "action": item.get("action", "Ouvrir"),
            "due_date": item["date"], "days": days,
        })
    return alerts


# ---------------------------------------------------------------------------
# Échéances : fournisseurs du noyau + fournisseurs déclarés par les plugins
# ---------------------------------------------------------------------------

def _deadline(key, due, title, detail="", amount=None, direction="neutre",
              family="operations", source="noyau", view="overview",
              action="Ouvrir"):
    return {
        "key": key, "date": due.isoformat() if isinstance(due, date) else str(due),
        "title": title, "detail": detail,
        "amount": None if amount is None else _money(amount),
        "direction": direction, "family": family, "source": source,
        "view": view, "action": action,
    }


def _month_occurrence(day: int, year: int, month: int) -> date:
    return date(year, month, min(max(1, day), _calendar.monthrange(year, month)[1]))


def _months_between(start: date, end: date):
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        yield year, month
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def recurring_occurrences(db, start: date, end: date) -> list[dict]:
    """Occurrences de récurrences dans la fenêtre, générées ou non."""
    items = []
    for row in _rows(db, "SELECT * FROM recurring WHERE active=1 ORDER BY label"):
        cadence = str(row["cadence"] or "monthly") if "cadence" in row.keys() else "monthly"
        dates = []
        if cadence == "once":
            once = _parse_date(row["once_date"]) if "once_date" in row.keys() else None
            if once and start <= once <= end:
                dates = [once]
        else:
            for year, month in _months_between(start, end):
                due = _month_occurrence(int(row["day"] or 1), year, month)
                if start <= due <= end:
                    dates.append(due)
        for due in dates:
            generated = db.execute(
                "SELECT id, validated FROM transactions WHERE source_key=? "
                "OR (recurring_id=? AND substr(date,1,7)=?) LIMIT 1",
                (f"recurring:{row['id']}:{due:%Y-%m}", row["id"],
                 f"{due:%Y-%m}")).fetchone()
            items.append({
                "recurring_id": row["id"], "date": due, "kind": row["kind"],
                "label": row["label"], "category": row["category"],
                "amount": _money(row["amount"]), "account_id": row["account_id"],
                "generated_transaction_id": generated["id"] if generated else None,
                "generated_validated": bool(generated["validated"]) if generated else False,
            })
    return items


def core_deadlines(db, start: date, end: date) -> list[dict]:
    """Échéances du noyau : récurrences, emprunts, loyers, polices, à-valider."""
    items = []
    for occ in recurring_occurrences(db, start, end):
        if occ["generated_transaction_id"]:
            continue  # déjà une opération : elle apparaît via les à-valider si besoin
        items.append(_deadline(
            f"recurring:{occ['recurring_id']}:{occ['date']:%Y-%m}", occ["date"],
            occ["label"],
            f"Récurrence {occ['category']} pas encore générée.",
            occ["amount"], "entree" if occ["kind"] == "income" else "sortie",
            "operations", "noyau", "recurring", "Ouvrir Récurrences"))
    for row in _rows(db, "SELECT * FROM transactions WHERE validated=0 "
                         "AND date BETWEEN ? AND ? ORDER BY date",
                     (start.isoformat(), end.isoformat())):
        direction = {"income": "entree", "expense": "sortie"}.get(row["kind"], "neutre")
        items.append(_deadline(
            f"transaction:{row['id']}", row["date"], row["label"],
            "Opération à valider : elle n'entre dans les totaux qu'après confirmation.",
            row["amount"], direction, "operations", "noyau",
            "transactions", "Ouvrir Opérations"))
    for row in _rows(db, "SELECT * FROM loans WHERE active=1 ORDER BY label"):
        monthly = _money(row["monthly_payment"]) + _money(row["insurance_monthly"])
        if monthly <= 0:
            continue
        first = _parse_date(row["first_payment_date"]) or _parse_date(row["start_date"])
        duration = int(row["duration_months"] or 0)
        for year, month in _months_between(start, end):
            due = _month_occurrence(int(row["payment_day"] or 1), year, month)
            if not start <= due <= end:
                continue
            if first and due < first:
                continue
            if first and duration:
                elapsed = (due.year - first.year) * 12 + due.month - first.month
                if elapsed >= duration:
                    continue
            items.append(_deadline(
                f"loan:{row['id']}:{due:%Y-%m}", due, row["label"],
                "Mensualité d'emprunt (assurance comprise), à titre d'échéance : "
                "non additionnée à la prévision de trésorerie.",
                monthly, "sortie", "emprunts", "noyau", "emprunts", "Ouvrir Emprunts"))
    for row in _rows(
            db, "SELECT p.id, p.name, p.rent_amount, p.rent_charges, "
                "t.rent_due_day, t.rent_payable, t.end_date FROM properties p "
                "JOIN property_tenancies t ON t.property_id=p.id AND t.status='current' "
                "WHERE p.active=1 AND p.occupancy='En location'"):
        amount = _money(row["rent_payable"]) or (
            _money(row["rent_amount"]) + _money(row["rent_charges"]))
        for year, month in _months_between(start, end):
            due = _month_occurrence(int(row["rent_due_day"] or 1), year, month)
            if not start <= due <= end:
                continue
            paid = db.execute(
                "SELECT 1 FROM rent_payments WHERE property_id=? AND period=? "
                "AND paid_date <> '' LIMIT 1",
                (row["id"], f"{due:%Y-%m}")).fetchone()
            if paid:
                continue
            items.append(_deadline(
                f"rent:{row['id']}:{due:%Y-%m}", due, f"Loyer — {row['name']}",
                "Loyer attendu au bail, non encore enregistré comme payé.",
                amount or None, "entree", "locations", "noyau",
                "locations", "Ouvrir Locations & rentes"))
        end_date = _parse_date(row["end_date"])
        if end_date and start <= end_date <= end:
            items.append(_deadline(
                f"tenancy-end:{row['id']}", end_date, f"Fin de bail — {row['name']}",
                "Date de fin du bail en cours.", None, "neutre", "locations",
                "noyau", "locations", "Ouvrir Locations & rentes"))
    for row in _rows(db, "SELECT * FROM insurance_policies WHERE active=1 "
                         "AND status='Active' AND end_date BETWEEN ? AND ?",
                     (start.isoformat(), end.isoformat())):
        items.append(_deadline(
            f"policy:{row['id']}", row["end_date"], row["label"],
            "Fin de police d'assurance du cœur : vérifier le renouvellement.",
            row["premium"] or None, "sortie", "assurances", "noyau",
            "protection", "Ouvrir Protection"))
    return items


def collect_deadlines(db, household_id: str, providers: dict,
                      start: date, end: date) -> tuple[list[dict], list[dict]]:
    """Échéances du noyau + de chaque plugin actif ayant déclaré un fournisseur.

    ``providers`` : {plugin_id: callable(db, household_id, start, end)}.
    Un fournisseur en échec n'empêche jamais l'écran : il est signalé.
    """
    items = core_deadlines(db, start, end)
    provider_states = [{"id": "noyau", "label": "Noyau (récurrences, emprunts, loyers, polices, à-valider)",
                        "count": len(items), "error": ""}]
    for plugin_id, provider in providers.items():
        try:
            provided = provider(db, household_id, start, end) or []
            clean = []
            for item in provided:
                due = _parse_date(item.get("date"))
                if due is None or not start <= due <= end:
                    continue
                clean.append(_deadline(
                    item["key"], due, item["title"], item.get("detail", ""),
                    item.get("amount"), item.get("direction", "neutre"),
                    item.get("family", plugin_id), plugin_id,
                    item.get("view", f"module/{plugin_id}"),
                    item.get("action", "Ouvrir")))
            items.extend(clean)
            provider_states.append({
                "id": plugin_id,
                "label": FAMILIES.get(plugin_id, {}).get("label", plugin_id),
                "count": len(clean), "error": ""})
        except Exception as exc:  # un plugin cassé ne casse pas le centre
            provider_states.append({
                "id": plugin_id,
                "label": FAMILIES.get(plugin_id, {}).get("label", plugin_id),
                "count": 0, "error": str(exc)})
    items.sort(key=lambda item: (item["date"], item["title"].lower()))
    return items, provider_states


def calendar_payload(deadlines: list[dict], checklist_items: list[dict],
                     today: date, days: int = 60) -> dict:
    """Calendrier des prochains jours, groupé par date, montants connus seulement."""
    end = today + timedelta(days=days)
    entries = [dict(item, kind="echeance") for item in deadlines]
    for item in checklist_items:
        due = _parse_date(item.get("due_date"))
        if due and today <= due <= end and item.get("status") == "todo":
            entries.append({
                "key": f"checklist:{item['id']}", "date": item["due_date"],
                "title": item["title"], "detail": item.get("detail", ""),
                "amount": None, "direction": "neutre",
                "family": item.get("family", "manuel"), "source": "checklist",
                "view": "module/pilotage", "action": "Ouvrir la checklist",
                "kind": "checklist"})
    entries.sort(key=lambda item: (item["date"], item["title"].lower()))
    by_date: dict[str, dict] = {}
    for entry in entries:
        bucket = by_date.setdefault(entry["date"], {
            "date": entry["date"], "entries": [], "entrees": 0.0, "sorties": 0.0})
        bucket["entries"].append(entry)
        if entry.get("amount") is not None:
            if entry["direction"] == "entree":
                bucket["entrees"] = round(bucket["entrees"] + abs(entry["amount"]), 2)
            elif entry["direction"] == "sortie":
                bucket["sorties"] = round(bucket["sorties"] + abs(entry["amount"]), 2)
    return {
        "from": today.isoformat(), "to": end.isoformat(), "days": days,
        "total": len(entries),
        "entrees": round(sum(b["entrees"] for b in by_date.values()), 2),
        "sorties": round(sum(b["sorties"] for b in by_date.values()), 2),
        "note": ("Totaux indicatifs des montants connus affichés : une échéance "
                 "d'emprunt ou de prime déjà encodée en récurrence peut y figurer "
                 "deux fois à titre d'information. La prévision de trésorerie, "
                 "elle, compte chaque flux une seule fois."),
        "by_date": [by_date[key] for key in sorted(by_date)],
    }


# ---------------------------------------------------------------------------
# Checklist vivante : règles adoptées, éléments manuels, revue au pivot
# ---------------------------------------------------------------------------

def period_start(period_key: str, pivot_day: int) -> date:
    """Début du mois budgétaire : le jour pivot du mois calendaire précédent."""
    year, month = int(period_key[:4]), int(period_key[5:7])
    prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
    pivot = min(max(1, pivot_day), _calendar.monthrange(prev_year, prev_month)[1])
    if pivot_day <= 1:
        return date(year, month, 1)
    return date(prev_year, prev_month, pivot)


def next_review_date(today: date, pivot_day: int) -> date:
    """Prochaine revue mensuelle : le prochain jour pivot."""
    pivot = min(max(1, pivot_day), _calendar.monthrange(today.year, today.month)[1])
    if today.day < pivot:
        return date(today.year, today.month, pivot)
    year, month = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return date(year, month, min(pivot_day, _calendar.monthrange(year, month)[1]))


def _desired_checklist(db, settings: dict, period_key: str, pivot_day: int,
                       deadlines: list[dict], today: date) -> list[dict]:
    adopted = settings["checklist_families"]
    start = period_start(period_key, pivot_day)
    review_due = (start + timedelta(days=7)).isoformat()
    desired = []

    def add(family, rule_key, title, detail="", due="", link=""):
        if adopted.get(family):
            desired.append({
                "family": family, "rule_key": rule_key, "title": title,
                "detail": detail, "due_date": due, "link": link})

    add("revue_mensuelle", "revue:soldes", "Revue du pivot : vérifier les soldes des comptes",
        "Comparer chaque solde encodé au dernier extrait ou jalon de solde.",
        review_due, "#comptes")
    add("revue_mensuelle", "revue:echeances", "Revue du pivot : regarder les échéances des 60 prochains jours",
        "Calendrier unifié, tous domaines confondus.", review_due, "#module/pilotage/calendrier")
    add("revue_mensuelle", "revue:tresorerie", "Revue du pivot : contrôler la prévision de trésorerie 30/60/90 jours",
        "Par compte, avec le détail au clic si un chiffre surprend.",
        review_due, "#module/pilotage/tresorerie")
    add("revue_mensuelle", "revue:classement", "Revue du pivot : classer ce qui reste « À classer »",
        "Donner une nature aux dépenses en attente de classement.",
        review_due, "#transactions")

    pending = db.execute(
        "SELECT COUNT(*) FROM transactions WHERE validated=0").fetchone()[0]
    if pending:
        add("operations", "operations:a_valider",
            f"Valider {pending} opération(s) en attente",
            "Elles n'entrent dans les totaux qu'après confirmation.",
            today.isoformat(), "#transactions")
    unclassified = db.execute(
        "SELECT COUNT(*) FROM allocations a JOIN transactions t ON t.id=a.transaction_id "
        "WHERE t.kind='expense' AND t.validated=1 AND trim(a.category)='À classer'"
    ).fetchone()[0]
    if unclassified:
        add("operations", "operations:a_classer",
            f"Classer {unclassified} dépense(s) « À classer »", "",
            review_due, "#transactions")

    for row in _rows(db, "SELECT id, name, balance FROM savings_accounts WHERE active=1"):
        milestone = db.execute(
            "SELECT MAX(date) AS last FROM account_balance_milestones WHERE account_id=?",
            (row["id"],)).fetchone()
        last = _parse_date(milestone["last"]) if milestone else None
        if last is None or (today - last).days > 60:
            add("comptes", f"comptes:jalon:{row['id']}",
                f"Jalon de solde à rafraîchir : {row['name']}",
                "Aucun solde bancaire daté depuis plus de 60 jours."
                if last else "Aucun jalon de solde bancaire pour ce compte.",
                review_due, "#comptes")
        if _money(row["balance"]) < 0:
            add("comptes", f"comptes:negatif:{row['id']}",
                f"Solde négatif à expliquer : {row['name']}",
                f"Solde encodé : {_money(row['balance']):,.2f} €.".replace(",", " "),
                today.isoformat(), "#comptes")

    for item in deadlines:
        family = item.get("family", "")
        if family in ("operations",) or not adopted.get(family):
            continue
        due = _parse_date(item["date"])
        if due and due <= today + timedelta(days=60):
            add(family, f"echeance:{item['key']}",
                f"Préparer : {item['title']}", item.get("detail", ""),
                item["date"], f"#{item.get('view', 'overview')}")
    return desired


def sync_checklist(db, household_id: str, settings: dict, period_key: str,
                   pivot_day: int, deadlines: list[dict],
                   today: date | None = None) -> list[dict]:
    """Synchronise les éléments automatiques du mois budgétaire.

    Idempotent : un élément fait ou écarté garde son statut, un élément
    automatique « à faire » dont la condition a disparu est retiré
    (checklist vivante), les éléments manuels ne sont jamais touchés.
    """
    today = today or date.today()
    init_schema(db)
    desired = _desired_checklist(db, settings, period_key, pivot_day, deadlines, today)
    desired_keys = {item["rule_key"] for item in desired}
    for item in desired:
        db.execute(
            "INSERT INTO transversal_checklist_items"
            "(household_id, family, rule_key, period_key, title, detail, due_date, link) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(household_id, rule_key, period_key) DO UPDATE SET "
            "family=excluded.family, title=excluded.title, detail=excluded.detail, "
            "due_date=excluded.due_date, link=excluded.link, "
            "updated_at=CURRENT_TIMESTAMP WHERE transversal_checklist_items.manual=0",
            (household_id, item["family"], item["rule_key"], period_key,
             item["title"], item["detail"], item["due_date"], item["link"]))
    stale = db.execute(
        "SELECT id, rule_key FROM transversal_checklist_items WHERE household_id=? "
        "AND period_key=? AND manual=0 AND status='todo'",
        (household_id, period_key)).fetchall()
    for row in stale:
        if row["rule_key"] not in desired_keys:
            db.execute("DELETE FROM transversal_checklist_items WHERE id=?", (row["id"],))
    return list_checklist(db, household_id, settings, period_key)


def list_checklist(db, household_id: str, settings: dict, period_key: str) -> list[dict]:
    if not _table_exists(db, "transversal_checklist_items"):
        return []
    rows = db.execute(
        "SELECT * FROM transversal_checklist_items WHERE household_id=? "
        "AND (period_key=? OR manual=1) ORDER BY status='done', status='skipped', "
        "due_date='', due_date, id",
        (household_id, period_key)).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        if not item["manual"] and not settings["checklist_families"].get(item["family"]):
            continue  # famille désadoptée : masquée, données conservées
        item["family_label"] = FAMILIES.get(item["family"], {}).get(
            "label", "Éléments manuels" if item["family"] == "manuel" else item["family"])
        items.append(item)
    return items


def add_manual_item(db, household_id: str, title: str, detail: str = "",
                    due_date: str = "", period_key: str = "") -> dict:
    title = str(title or "").strip()[:200]
    if not title:
        raise ValueError("Donnez un titre à l'élément de checklist.")
    if due_date and _parse_date(due_date) is None:
        raise ValueError("Date d'échéance invalide.")
    init_schema(db)
    rule_key = "manuel:" + hashlib.sha256(
        f"{household_id}|{title}|{due_date}|{date.today().isoformat()}|"
        f"{db.execute('SELECT COUNT(*) FROM transversal_checklist_items').fetchone()[0]}"
        .encode("utf-8")).hexdigest()[:16]
    cursor = db.execute(
        "INSERT INTO transversal_checklist_items"
        "(household_id, family, rule_key, period_key, title, detail, due_date, manual) "
        "VALUES(?, 'manuel', ?, ?, ?, ?, ?, 1)",
        (household_id, rule_key, period_key, title, str(detail or "")[:500], due_date))
    row = db.execute("SELECT * FROM transversal_checklist_items WHERE id=?",
                     (cursor.lastrowid,)).fetchone()
    return dict(row)


def update_checklist_item(db, household_id: str, item_id: int, payload: dict) -> dict:
    row = db.execute(
        "SELECT * FROM transversal_checklist_items WHERE id=? AND household_id=?",
        (item_id, household_id)).fetchone()
    if row is None:
        raise LookupError("Élément de checklist introuvable pour ce foyer.")
    updates = {}
    if "status" in payload:
        if payload["status"] not in CHECKLIST_STATUSES:
            raise ValueError("Statut invalide (à faire, fait ou écarté).")
        updates["status"] = payload["status"]
        updates["done_at"] = (date.today().isoformat()
                              if payload["status"] == "done" else "")
    if row["manual"]:
        if "title" in payload:
            title = str(payload["title"] or "").strip()[:200]
            if not title:
                raise ValueError("Donnez un titre à l'élément de checklist.")
            updates["title"] = title
        if "detail" in payload:
            updates["detail"] = str(payload["detail"] or "")[:500]
        if "due_date" in payload:
            due = str(payload["due_date"] or "")
            if due and _parse_date(due) is None:
                raise ValueError("Date d'échéance invalide.")
            updates["due_date"] = due
    if not updates:
        return dict(row)
    assignments = ", ".join(f"{key}=?" for key in updates)
    db.execute(
        f"UPDATE transversal_checklist_items SET {assignments}, "
        "updated_at=CURRENT_TIMESTAMP WHERE id=? AND household_id=?",
        (*updates.values(), item_id, household_id))
    return dict(db.execute(
        "SELECT * FROM transversal_checklist_items WHERE id=?", (item_id,)).fetchone())


def delete_manual_item(db, household_id: str, item_id: int) -> None:
    row = db.execute(
        "SELECT manual FROM transversal_checklist_items WHERE id=? AND household_id=?",
        (item_id, household_id)).fetchone()
    if row is None:
        raise LookupError("Élément de checklist introuvable pour ce foyer.")
    if not row["manual"]:
        raise ValueError(
            "Un élément automatique ne se supprime pas : marquez-le fait ou écarté, "
            "ou désadoptez sa famille.")
    db.execute("DELETE FROM transversal_checklist_items WHERE id=? AND household_id=?",
               (item_id, household_id))


# ---------------------------------------------------------------------------
# Prévision de trésorerie 30/60/90 jours par compte, explicable
# ---------------------------------------------------------------------------

def _default_account_id(db):
    row = db.execute(
        "SELECT id FROM savings_accounts WHERE active=1 AND operations_account=1 "
        "ORDER BY default_operations_account DESC, position, id LIMIT 1").fetchone()
    return row["id"] if row else None


def forecast_flows(db, today: date, horizon_days: int = 90) -> list[dict]:
    """Flux futurs comptés une seule fois : à-valider datées + récurrences non générées."""
    end = today + timedelta(days=horizon_days)
    flows = []
    for row in _rows(db, "SELECT * FROM transactions WHERE validated=0 AND date<=? "
                         "ORDER BY date, id", (end.isoformat(),)):
        due = _parse_date(row["date"])
        if due is None:
            continue
        overdue = due <= today
        effective = today if overdue else due
        amount = abs(_money(row["amount"]))
        base = {
            "date": effective.isoformat(), "real_date": row["date"],
            "label": row["label"], "source": "operation_a_valider",
            "source_label": "Opération à valider" + (" (en retard)" if overdue else ""),
            "overdue": overdue,
        }
        if row["kind"] == "transfer":
            flows.append({**base, "account_id": row["account_id"], "amount": -amount})
            flows.append({**base, "account_id": row["transfer_account_id"], "amount": amount})
        elif row["kind"] == "income":
            flows.append({**base, "account_id": row["account_id"], "amount": amount})
        else:
            flows.append({**base, "account_id": row["account_id"], "amount": -amount})
    default_account = _default_account_id(db)
    for occ in recurring_occurrences(db, today + timedelta(days=1), end):
        if occ["generated_transaction_id"]:
            continue  # déjà une opération : comptée ci-dessus si à valider, sinon déjà validée
        amount = abs(occ["amount"])
        flows.append({
            "date": occ["date"].isoformat(), "real_date": occ["date"].isoformat(),
            "label": occ["label"], "source": "recurrence_non_generee",
            "source_label": "Récurrence pas encore générée",
            "overdue": False,
            "account_id": occ["account_id"] if occ["account_id"] is not None else default_account,
            "amount": amount if occ["kind"] == "income" else -amount,
        })
    flows.sort(key=lambda flow: (flow["date"], flow["label"].lower()))
    return flows


def cash_forecast(db, today: date | None = None) -> dict:
    """Prévision par compte à 30/60/90 jours, avec formule, entrées et limites."""
    today = today or date.today()
    flows = forecast_flows(db, today, 90)
    accounts = []
    for row in _rows(db, "SELECT * FROM savings_accounts WHERE active=1 "
                         "ORDER BY operations_account DESC, position, id"):
        account_flows = [f for f in flows if f["account_id"] == row["id"]]
        horizons = {}
        for days in (30, 60, 90):
            limit = (today + timedelta(days=days)).isoformat()
            selected = [f for f in account_flows if f["date"] <= limit]
            entrees = round(sum(f["amount"] for f in selected if f["amount"] > 0), 2)
            sorties = round(sum(-f["amount"] for f in selected if f["amount"] < 0), 2)
            running = _money(row["balance"])
            minimum, minimum_date = running, today.isoformat()
            for flow in selected:
                running = round(running + flow["amount"], 2)
                if running < minimum:
                    minimum, minimum_date = running, flow["date"]
            horizons[str(days)] = {
                "days": days, "until": limit, "entrees": entrees,
                "sorties": sorties, "net": round(entrees - sorties, 2),
                "projected_balance": round(_money(row["balance"]) + entrees - sorties, 2),
                "minimum_balance": minimum, "minimum_date": minimum_date,
                "flows": selected,
            }
        accounts.append({
            "id": row["id"], "name": row["name"], "bank": row["bank"],
            "account_type": row["account_type"],
            "operations_account": bool(row["operations_account"]),
            "current_balance": _money(row["balance"]),
            "horizons": horizons,
        })
    unassigned = [f for f in flows if f["account_id"] is None]
    return {
        "generated_at": today.isoformat(),
        "accounts": accounts,
        "unassigned_flows": unassigned,
        "formula": ("Solde projeté = solde encodé du compte (supposé actuel) "
                    "+ entrées datées à valider et récurrences non générées "
                    "− sorties datées à valider et récurrences non générées, "
                    "sur l'horizon choisi."),
        "inputs": [
            "Solde encodé de chaque compte actif, tel qu'il figure dans Comptes.",
            "Opérations à valider (validated=0) datées dans l'horizon ; celles en retard comptent à aujourd'hui.",
            "Occurrences de récurrences actives pas encore générées en opérations.",
            "Transferts à valider : débités et crédités sur leurs deux comptes.",
        ],
        "limits": [
            "Emprunts, loyers, primes d'assurance et échéances de plugins ne sont pas additionnés : ils n'entrent que s'ils sont encodés en récurrence ou en opération à valider, pour ne jamais compter deux fois.",
            "Les opérations déjà validées sont supposées déjà reflétées dans le solde encodé ; une validée datée dans le futur n'est pas rajoutée.",
            "Aucune dépense variable future n'est inventée : sans récurrence ni opération à valider, la prévision reste plate.",
            "Le prévisionnel mensuel existant (mois budgétaire, imputation au pivot) est une autre lecture : les deux se recoupent sur les à-valider et ne s'additionnent jamais.",
            "Si le solde encodé n'est pas à jour, toute la projection est décalée d'autant : vérifier avec un jalon de solde.",
        ],
    }


# ---------------------------------------------------------------------------
# Recherche globale v1 : opérations, membres, biens, projets, documents
# ---------------------------------------------------------------------------

def _matches(query_tokens: list[str], *fields) -> bool:
    haystack = _normalise(" ".join(str(field or "") for field in fields))
    return all(token in haystack for token in query_tokens)


def global_search(db, household_id: str, query: str, active_plugins: set,
                  limit: int = 20) -> dict:
    tokens = _normalise(query).split()
    groups = {"operations": [], "membres": [], "biens": [], "projets": [], "documents": []}
    if not tokens:
        return {"query": query, "groups": groups, "total": 0,
                "note": "Tapez au moins un mot : la recherche est insensible aux accents."}
    for row in _rows(
            db, "SELECT t.*, GROUP_CONCAT(a.category, ', ') AS categories "
                "FROM transactions t LEFT JOIN allocations a ON a.transaction_id=t.id "
                "GROUP BY t.id ORDER BY t.date DESC LIMIT 2000"):
        if _matches(tokens, row["label"], row["origin"], row["member"],
                    row["notes"], row["categories"]):
            groups["operations"].append({
                "id": row["id"], "title": row["label"],
                "detail": f"{row['date']} · {row['kind']} · {abs(_money(row['amount'])):,.2f} €"
                          .replace(",", " ")
                          + (f" · {row['member']}" if row["member"] else "")
                          + ("" if row["validated"] else " · à valider"),
                "link": "#transactions"})
            if len(groups["operations"]) >= limit:
                break
    for row in _rows(db, "SELECT * FROM members ORDER BY name"):
        if _matches(tokens, row["name"], row["relationship"], row["marital_status"]):
            groups["membres"].append({
                "id": row["id"], "title": row["name"],
                "detail": row["relationship"] or "Membre du foyer", "link": "#household"})
    for row in _rows(db, "SELECT * FROM properties WHERE active=1 ORDER BY name"):
        if _matches(tokens, row["name"], row["address"], row["commune_name"],
                    row["property_type"], row["notes"]):
            groups["biens"].append({
                "id": row["id"], "title": row["name"],
                "detail": " · ".join(part for part in (
                    row["property_type"], row["address"], row["commune_name"]) if part),
                "link": "#patrimoine"})
    for row in _rows(db, "SELECT * FROM household_projects ORDER BY label"):
        if _matches(tokens, row["label"], row["category"]):
            groups["projets"].append({
                "id": row["id"], "title": row["label"],
                "detail": "Projet du cœur", "link": "#module/projets"})
    if "projets" in active_plugins and _table_exists(db, "projets_projets"):
        for row in _rows(db, "SELECT * FROM projets_projets WHERE household_id=? "
                             "AND archived_at='' ORDER BY title", (household_id,)):
            if _matches(tokens, row["title"], row["objective"], row["category"],
                        row["member_name"], row["reference"]):
                groups["projets"].append({
                    "id": row["id"], "title": row["title"],
                    "detail": " · ".join(part for part in (
                        row["category"], row["status"], row["target_date"]) if part),
                    "link": "#module/projets"})
    document_sources = [
        ("fiscal", "fiscal_documents", "Fiscal", "#module/fiscal"),
        ("protection", "protection_documents", "Protection", "#module/protection"),
        ("sante", "sante_documents", "Santé", "#module/sante"),
        ("projets", "projets_souvenirs", "Projets", "#module/projets"),
        ("vacances", "vacances_souvenirs", "Voyages", "#module/vacances"),
        ("loisirs", "loisirs_souvenirs", "Loisirs", "#module/loisirs"),
    ]
    for plugin_id, table, label, link in document_sources:
        if plugin_id not in active_plugins or not _table_exists(db, table):
            continue
        for row in _rows(db, f"SELECT * FROM {table} WHERE household_id=? ORDER BY id DESC",
                         (household_id,)):
            fields = [row[key] for key in row.keys()
                      if key in ("label", "reference", "kind", "extracted_summary")]
            if _matches(tokens, *fields):
                groups["documents"].append({
                    "id": row["id"],
                    "title": row["label"] if "label" in row.keys() else "Document",
                    "detail": " · ".join(part for part in (
                        label, row["reference"] if "reference" in row.keys() else "") if part),
                    "link": link})
    for key in groups:
        groups[key] = groups[key][:limit]
    return {
        "query": query, "groups": groups,
        "total": sum(len(items) for items in groups.values()),
        "note": ("Recherche v1 en lecture seule, insensible aux accents, sur "
                 "opérations, membres, biens, projets et documents référencés "
                 "des plugins actifs. Aucun contenu de fichier n'est lu."),
    }


# ---------------------------------------------------------------------------
# Engagements récurrents unifiés, lecture seule
# ---------------------------------------------------------------------------

FREQUENCY_PER_YEAR = {
    "hebdomadaire": 52, "mensuel": 12, "trimestriel": 4,
    "semestriel": 2, "annuel": 1, "unique": 0,
}


def _per_year(frequency: str) -> float:
    text = _normalise(frequency)
    for key, value in FREQUENCY_PER_YEAR.items():
        if key in text:
            return float(value)
    return 12.0


def commitments(db, household_id: str, active_plugins: set,
                today: date | None = None) -> dict:
    """Tous les engagements récurrents connus, annualisés, sans écriture.

    Un engagement dont le libellé recoupe une récurrence du cœur est
    signalé « doublon probable » et exclu du total : le même argent ne
    doit pas être compté deux fois.
    """
    today = today or date.today()
    items = []

    def add(source, source_label, label, amount, per_year, direction,
            next_date="", link="", member=""):
        annual = round(abs(_money(amount)) * per_year, 2)
        items.append({
            "source": source, "source_label": source_label, "label": label,
            "amount": abs(_money(amount)), "per_year": per_year,
            "annual": annual, "monthly_equivalent": round(annual / 12, 2),
            "direction": direction, "next_date": next_date, "link": link,
            "member": member, "possible_duplicate": False,
        })

    recurring_labels = []
    for row in _rows(db, "SELECT * FROM recurring WHERE active=1 ORDER BY label"):
        cadence = str(row["cadence"] or "monthly") if "cadence" in row.keys() else "monthly"
        recurring_labels.append(_normalise(row["label"]))
        next_occ = recurring_occurrences(db, today, today + timedelta(days=62))
        upcoming = [occ for occ in next_occ if occ["recurring_id"] == row["id"]]
        add("recurrences", "Récurrences du cœur", row["label"], row["amount"],
            12 if cadence == "monthly" else 0,
            "entree" if row["kind"] == "income" else "sortie",
            upcoming[0]["date"].isoformat() if upcoming else "",
            "#recurring", row["member"])
    for row in _rows(db, "SELECT * FROM loans WHERE active=1 ORDER BY label"):
        monthly = _money(row["monthly_payment"]) + _money(row["insurance_monthly"])
        if monthly > 0:
            add("emprunts", "Emprunts", row["label"], monthly, 12, "sortie",
                "", "#emprunts")
    for row in _rows(db, "SELECT * FROM insurance_policies WHERE active=1 "
                         "AND status='Active' ORDER BY label"):
        if _money(row["premium"]) > 0:
            add("assurances", "Assurances du cœur", row["label"], row["premium"],
                _per_year(row["frequency"]), "sortie", row["end_date"], "#protection")
    for row in _rows(db, "SELECT * FROM leisure_activities WHERE active=1 "
                         "AND status='Actif' ORDER BY label"):
        if _money(row["cost"]) > 0:
            add("loisirs_coeur", "Loisirs du cœur", row["label"], row["cost"],
                _per_year(row["frequency"]), "sortie", row["end_date"], "#household")
    if "protection" in active_plugins and _table_exists(db, "protection_polices"):
        for row in _rows(db, "SELECT * FROM protection_polices WHERE household_id=? "
                             "AND archived_at='' AND status='Active' ORDER BY label",
                         (household_id,)):
            if _money(row["premium"]) > 0:
                add("protection", "Plugin Protection", row["label"], row["premium"],
                    _per_year(row["frequency"]), "sortie",
                    row["renewal_date"] or row["end_date"],
                    "#module/protection", row["member_name"])
    if "loisirs" in active_plugins and _table_exists(db, "loisirs_activites"):
        for row in _rows(db, "SELECT * FROM loisirs_activites WHERE household_id=? "
                             "AND archived_at='' ORDER BY title", (household_id,)):
            if _money(row["cost"]) > 0:
                add("loisirs", "Plugin Loisirs", row["title"], row["cost"],
                    _per_year(row["frequency"]), "sortie", row["end_date"],
                    "#module/loisirs", row["member_name"])
    if "pension" in active_plugins and _table_exists(db, "pension_piliers"):
        for row in _rows(db, "SELECT * FROM pension_piliers WHERE household_id=? "
                             "ORDER BY label", (household_id,)):
            if _money(row["monthly_contribution"]) > 0:
                add("pension", "Plugin Pension (cotisations)", row["label"],
                    row["monthly_contribution"], 12, "sortie", row["end_date"],
                    "#module/pension")
    for row in _rows(
            db, "SELECT p.name, p.rent_amount, p.rent_charges, t.rent_payable "
                "FROM properties p JOIN property_tenancies t "
                "ON t.property_id=p.id AND t.status='current' "
                "WHERE p.active=1 AND p.occupancy='En location'"):
        amount = _money(row["rent_payable"]) or (
            _money(row["rent_amount"]) + _money(row["rent_charges"]))
        if amount > 0:
            add("locations", "Loyers attendus", f"Loyer — {row['name']}",
                amount, 12, "entree", "", "#locations")

    for item in items:
        if item["source"] == "recurrences":
            continue
        label = _normalise(item["label"])
        if any(label and (label in rec or rec in label)
               for rec in recurring_labels if rec):
            item["possible_duplicate"] = True
    counted = [item for item in items if not item["possible_duplicate"]]
    sorties = [item for item in counted if item["direction"] == "sortie"]
    entrees = [item for item in counted if item["direction"] == "entree"]
    items.sort(key=lambda item: (-item["annual"], item["label"].lower()))
    return {
        "items": items,
        "total_annual_sorties": round(sum(i["annual"] for i in sorties), 2),
        "total_monthly_sorties": round(sum(i["annual"] for i in sorties) / 12, 2),
        "total_annual_entrees": round(sum(i["annual"] for i in entrees), 2),
        "duplicates_excluded": sum(1 for i in items if i["possible_duplicate"]),
        "note": ("Lecture seule : modifier un engagement se fait dans son écran "
                 "d'origine. Les doublons probables avec une récurrence du cœur "
                 "sont signalés et exclus des totaux. Une récurrence ponctuelle "
                 "compte pour 0 €/an."),
    }
