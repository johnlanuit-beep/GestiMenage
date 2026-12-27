"""Routes de l'option Loisirs & activités intégrée au shell.

Même approche que Voyages : fragment + API JSON, données de l'ancien
développement reprises de façon idempotente via le service lecture
seule du cœur (``context.list_leisure_history``), aucune écriture
directe dans les tables du cœur, aucun double comptage. Le dépensé
vient des opérations rattachées ; à défaut, l'équivalent annuel du
coût historique reste affiché comme indicatif, jamais additionné.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template, request

MODULE_ID = "loisirs"

TYPES = {
    "sport": "Sport",
    "culture": "Culture",
    "musique": "Musique",
    "cours": "Cours",
    "club": "Club",
    "sortie": "Sortie",
    "autre": "Autre",
}
STATUSES = {
    "idee": "Idée",
    "inscrit": "Inscrit",
    "en_cours": "En cours",
    "en_pause": "En pause",
    "termine": "Terminé",
    "annule": "Annulé",
}
HISTORY_STATUS_MAP = {
    "actif": "en_cours", "en pause": "en_pause",
    "terminé": "termine", "termine": "termine",
    "résilié": "annule", "resilie": "annule",
    "idée": "idee", "idee": "idee", "inscrit": "inscrit",
    "en cours": "en_cours", "annulé": "annule", "annule": "annule",
}
FUNDING_TYPES = {
    "compte_courant": "Compte courant",
    "epargne": "Épargne ou fonds propres",
    "compte_commun": "Compte commun",
    "participation": "Participation",
    "remboursement": "Remboursement mutuelle ou employeur",
    "offerte": "Activité offerte",
    "autre": "Autre",
}
RHYTHMS = {"ponctuel": "Ponctuel", "recurrent": "Récurrent"}
BUDGET_PERIODS = {"saison": "par saison", "annee": "par an"}
WEEKDAYS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
PERIOD_LABELS = {
    "upcoming": "À venir",
    "current": "En cours",
    "past": "Passée",
}
FREQUENCY_MONTHS = {
    "Mensuel": 1.0, "Trimestriel": 3.0, "Semestriel": 6.0,
    "Annuel": 12.0, "Par séance": 0.0, "Unique": 0.0,
}


def _parse_date(value, label):
    text = str(value or "").strip()[:10]
    if not text:
        return ""
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"{label} n'est pas valide.")
    if not 1900 <= parsed.year <= 2200:
        raise ValueError(f"{label} n'est pas valide.")
    return parsed.isoformat()


def _money(value) -> float:
    return round(float(value or 0), 2)


def _period(item, today: str) -> str:
    status = str(item.get("status") or "")
    start = str(item.get("start_date") or "")
    end = str(item.get("end_date") or "")
    if status in ("termine", "annule") or (end and end < today):
        return "past"
    if status == "idee" or (start and start > today):
        return "upcoming"
    if status == "inscrit" and not start:
        return "upcoming"
    return "current"


def _legacy_type(item) -> str:
    label = str(item.get("label") or "").casefold()
    category = str(item.get("category") or "")
    kind = str(item.get("kind") or "")
    if any(word in label for word in ("musique", "piano", "guitare", "violon", "chant", "chorale")):
        return "musique"
    mapping = {
        "Sport": "sport", "Arts": "culture", "Cinéma": "sortie",
        "Danse": "cours", "Activité extra-scolaire": "cours",
        "Abonnement": "autre", "Autre": "autre",
    }
    if kind == "Cours" and category not in ("Sport", "Danse"):
        return mapping.get(category, "cours")
    return mapping.get(category, "autre")


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "loisirs",
        __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/loisirs/static",
    )

    def _guard(db):
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="L'option Loisirs & activités n'est pas activée pour ce foyer. "
                  "Activez-la dans Paramètres > Modules.",
            module_disabled=True,
        ), 403

    def _history(db) -> dict:
        try:
            history = context.list_leisure_history(db) or {}
        except Exception:
            history = {}
        activities = history.get("activities") or []
        return {
            "section_enabled": bool(history.get("section_enabled")),
            "activities": activities,
            "by_id": {int(i["id"]): i for i in activities if i.get("id") is not None},
        }

    def _members(db):
        try:
            return context.list_members(db) or []
        except Exception:
            return []

    def _payload(db, row, history=None) -> dict:
        item = dict(row)
        spent_row = db.execute(
            """
            SELECT COALESCE(SUM(ABS(t.amount)), 0) AS spent, COUNT(*) AS total
            FROM loisirs_depenses d
            JOIN transactions t ON t.id = d.transaction_id
            WHERE d.activite_id = ? AND d.household_id = ?
            """,
            (item["id"], item["household_id"]),
        ).fetchone()
        funding_row = db.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS total_count "
            "FROM loisirs_financements WHERE activite_id = ? AND household_id = ?",
            (item["id"], item["household_id"]),
        ).fetchone()
        item["budget"] = _money(item.get("budget"))
        item["cost"] = _money(item.get("cost"))
        months = FREQUENCY_MONTHS.get(item.get("frequency") or "", 0)
        item["monthly_equivalent"] = (
            _money(item["cost"] / months) if months else 0
        )
        item["funding_total"] = _money(funding_row["total"])
        item["funding_count"] = int(funding_row["total_count"] or 0)
        item["force_balance"] = bool(item.get("force_balance"))
        item["archived_at"] = str(item.get("archived_at") or "")
        item["archived"] = bool(item["archived_at"])
        item["expenses_count"] = int(spent_row["total"] or 0)
        item["spent"] = _money(spent_row["spent"])
        item["spent_source"] = "operations"
        if item["expenses_count"] == 0 and _money(item.get("legacy_annual")) > 0:
            item["spent"] = _money(item.get("legacy_annual"))
            item["spent_source"] = "historique"
        item["spent_real"] = item["spent"]
        if item["force_balance"]:
            item["spent"] = item["budget"]
            item["spent_source"] = "equilibre"
        item["remaining"] = _money(item["budget"] - item["spent"])
        item["progress"] = (
            round(min(100, item["spent"] / item["budget"] * 100), 1)
            if item["budget"] > 0 else 0
        )
        item["funding_gap"] = _money(item["funding_total"] - item["spent"])
        core_id = item.get("core_leisure_id")
        item["core_leisure_id"] = int(core_id) if core_id else None
        linked = None
        if item["core_leisure_id"]:
            if history is None:
                history = _history(db)
            linked = history["by_id"].get(item["core_leisure_id"])
        item["history_activity"] = linked
        item["virtual"] = False
        status = str(item.get("status") or "")
        if status not in STATUSES:
            status = HISTORY_STATUS_MAP.get(
                str((linked or {}).get("status") or "").strip().casefold(), "en_cours")
        item["status"] = status
        item["status_label"] = STATUSES[status]
        item["type_label"] = TYPES.get(item.get("activity_type"), "Autre")
        item["rhythm_label"] = RHYTHMS.get(item.get("rhythm"), "Récurrent")
        item["budget_period_label"] = BUDGET_PERIODS.get(
            item.get("budget_period"), "par an")
        item["member_label"] = item.get("member_name") or "Famille entière"
        period = _period(item, date.today().isoformat())
        item["period"] = period
        item["period_label"] = PERIOD_LABELS[period]
        return item

    def _summary(items) -> dict:
        summary = {}
        for period in ("upcoming", "current", "past"):
            subset = [i for i in items if i["period"] == period]
            summary[period] = {
                "label": PERIOD_LABELS[period],
                "count": len(subset),
                "budget": _money(sum(i["budget"] for i in subset)),
                "spent": _money(sum(i["spent"] for i in subset)),
                "remaining": _money(sum(i["remaining"] for i in subset)),
            }
        summary["all"] = {
            "label": "Toutes",
            "count": len(items),
            "budget": _money(sum(i["budget"] for i in items)),
            "spent": _money(sum(i["spent"] for i in items)),
            "remaining": _money(sum(i["remaining"] for i in items)),
            "monthly": _money(sum(
                i["monthly_equivalent"] for i in items
                if i["status"] in ("en_cours", "inscrit"))),
        }
        return summary

    def _get(db, activite_id):
        return db.execute(
            "SELECT * FROM loisirs_activites WHERE id = ? AND household_id = ?",
            (activite_id, context.household_id()),
        ).fetchone()

    def _optional_id(value, label):
        if value in (None, "", 0, "0"):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ValueError(label)

    def _fields(db, data, current=None):
        current = dict(current) if current is not None else {}

        def pick(key, default=""):
            return data[key] if key in data else current.get(key, default)

        title = context.clean_text(pick("title"), 160)
        if not title:
            raise ValueError("Indiquez le nom de l'activité.")
        activity_type = str(pick("activity_type", "autre") or "autre")
        if activity_type not in TYPES:
            raise ValueError("Choisissez un type d'activité valide.")
        status = str(pick("status") or "").strip()
        if status and status not in STATUSES:
            raise ValueError("Choisissez un statut valide.")
        if not status:
            status = "en_cours"
        rhythm = str(pick("rhythm", "recurrent") or "recurrent")
        if rhythm not in RHYTHMS:
            raise ValueError("Choisissez un rythme ponctuel ou récurrent.")
        budget_period = str(pick("budget_period", "annee") or "annee")
        if budget_period not in BUDGET_PERIODS:
            raise ValueError("Choisissez un budget par saison ou par an.")
        weekday = context.clean_text(pick("weekday"), 20)
        if weekday and weekday not in WEEKDAYS:
            raise ValueError("Choisissez un jour de la semaine valide.")
        start_date = _parse_date(pick("start_date"), "La date de début")
        end_date = _parse_date(pick("end_date"), "La date de fin")
        if start_date and end_date and end_date < start_date:
            raise ValueError("La date de fin précède la date de début.")
        budget = _money(pick("budget", 0))
        cost = _money(pick("cost", 0))
        if not 0 <= budget < 100_000_000 or not 0 <= cost < 100_000_000:
            raise ValueError("Les montants doivent être positifs.")
        member_id = _optional_id(pick("member_id"), "Choisissez un membre valide.")
        member_name = context.clean_text(pick("member_name"), 120)
        if member_id is not None:
            members = {int(m["id"]): m for m in _members(db)}
            if member_id not in members:
                raise ValueError("Ce membre est introuvable.")
            member_name = members[member_id].get("name") or member_name
        else:
            member_name = ""
        force = pick("force_balance", 0)
        return {
            "title": title,
            "activity_type": activity_type,
            "member_id": member_id,
            "member_name": member_name,
            "status": status,
            "rhythm": rhythm,
            "weekday": weekday,
            "schedule": context.clean_text(pick("schedule"), 80),
            "place": context.clean_text(pick("place"), 160),
            "season": context.clean_text(pick("season"), 80),
            "start_date": start_date,
            "end_date": end_date,
            "provider": context.clean_text(pick("provider"), 160),
            "contact": context.clean_text(pick("contact"), 300),
            "membership_number": context.clean_text(pick("membership_number"), 120),
            "comments": context.clean_text(pick("comments"), 2000),
            "budget": budget,
            "budget_period": budget_period,
            "cost": cost,
            "frequency": context.clean_text(pick("frequency"), 30),
            "force_balance": 1 if force in (1, True, "1", "true", "on") else 0,
        }

    def _funding_fields(db, data, current=None):
        current = dict(current) if current is not None else {}

        def pick(key, default=""):
            return data[key] if key in data else current.get(key, default)

        source_type = str(pick("source_type", "autre") or "autre")
        if source_type not in FUNDING_TYPES:
            raise ValueError("Choisissez un type de financement valide.")
        amount = _money(pick("amount", 0))
        if not 0 <= amount < 100_000_000:
            raise ValueError("Le montant apporté doit être positif.")
        transaction_id = _optional_id(pick("transaction_id"), "Choisissez une opération valide.")
        if transaction_id is not None:
            known = {int(i["id"]) for i in context.list_transactions(db)}
            if transaction_id not in known:
                raise ValueError("Cette opération est introuvable.")
        account_id = _optional_id(pick("account_id"), "Choisissez un compte valide.")
        account_label = context.clean_text(pick("account_label"), 160)
        if account_id is not None:
            accounts = {int(a["id"]): a for a in context.list_accounts(db)}
            if account_id not in accounts:
                raise ValueError("Ce compte est introuvable.")
            if not account_label:
                account = accounts[account_id]
                account_label = " · ".join(
                    part for part in (account.get("name"), account.get("bank")) if part)
        return {
            "source_type": source_type,
            "label": context.clean_text(pick("label"), 200),
            "amount": amount,
            "transaction_id": transaction_id,
            "account_id": account_id,
            "account_label": account_label,
        }

    def _sync_history(db) -> dict:
        """Reprend l'ancien développement Loisirs, idempotent.

        Import des fiches inconnues, rapprochement d'une activité du
        module manifestement identique, et une fiche déjà reprise
        appartient au module : ses champs édités ne sont jamais écrasés.
        En démo, aucune écriture : affichage virtuel par l'appelant.
        """
        history = _history(db)
        if context.demo_mode():
            return history
        household = context.household_id()
        rows = db.execute(
            "SELECT * FROM loisirs_activites WHERE household_id = ?", (household,)
        ).fetchall()
        by_core = {int(r["core_leisure_id"]): r for r in rows if r["core_leisure_id"]}
        unlinked = [r for r in rows if not r["core_leisure_id"]]

        def _norm(value):
            return " ".join(str(value or "").strip().casefold().split())

        for item in history["activities"]:
            core_id = int(item["id"])
            if core_id in by_core:
                continue
            title = item.get("label") or "Activité"
            match = next(
                (r for r in unlinked
                 if _norm(r["title"]) == _norm(title)
                 and ((item.get("start_date") and r["start_date"] == item["start_date"])
                      or (item.get("place") and _norm(r["place"]) == _norm(item["place"])))),
                None,
            )
            if match is not None:
                db.execute(
                    "UPDATE loisirs_activites SET core_leisure_id = ?, "
                    "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (core_id, match["id"]),
                )
                unlinked.remove(match)
                continue
            months = FREQUENCY_MONTHS.get(item.get("frequency") or "", 0)
            cost = _money(item.get("cost"))
            legacy_annual = _money(cost / months * 12) if months else cost
            contact = " · ".join(
                part for part in (item.get("address"), item.get("phone"),
                                  item.get("website")) if part)
            db.execute(
                """
                INSERT INTO loisirs_activites(
                    household_id, title, activity_type, member_id, member_name,
                    status, rhythm, place, start_date, end_date, provider,
                    contact, comments, budget, budget_period, cost, frequency,
                    legacy_annual, core_leisure_id)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'annee', ?, ?, ?, ?)
                """,
                (
                    household, title, _legacy_type(item), item.get("member_id"),
                    item.get("member_name") or "",
                    HISTORY_STATUS_MAP.get(
                        str(item.get("status") or "").strip().casefold(), "en_cours"),
                    "ponctuel" if item.get("frequency") in ("Par séance", "Unique")
                    else "recurrent",
                    item.get("place") or "", item.get("start_date") or "",
                    item.get("end_date") or "", item.get("provider") or "",
                    contact, item.get("notes") or "", _money(item.get("budget")),
                    cost, item.get("frequency") or "", legacy_annual, core_id,
                ),
            )
        return history

    def _virtual(item) -> dict:
        months = FREQUENCY_MONTHS.get(item.get("frequency") or "", 0)
        cost = _money(item.get("cost"))
        spent = _money(cost / months * 12) if months else cost
        budget = _money(item.get("budget"))
        status = HISTORY_STATUS_MAP.get(
            str(item.get("status") or "").strip().casefold(), "en_cours")
        base = {
            "id": -int(item["id"]), "household_id": context.household_id(),
            "title": item.get("label") or "Activité",
            "activity_type": _legacy_type(item),
            "member_id": item.get("member_id"),
            "member_name": item.get("member_name") or "",
            "status": status,
            "rhythm": "ponctuel" if item.get("frequency") in ("Par séance", "Unique") else "recurrent",
            "weekday": "", "schedule": "", "place": item.get("place") or "",
            "season": "", "start_date": item.get("start_date") or "",
            "end_date": item.get("end_date") or "",
            "provider": item.get("provider") or "",
            "contact": " · ".join(p for p in (item.get("address"), item.get("phone"),
                                              item.get("website")) if p),
            "membership_number": "", "comments": item.get("notes") or "",
            "budget": budget, "budget_period": "annee", "cost": cost,
            "frequency": item.get("frequency") or "",
            "legacy_annual": spent, "force_balance": False,
            "archived": False, "archived_at": "",
            "core_leisure_id": int(item["id"]), "history_activity": item,
            "virtual": True, "expenses_count": 0,
            "spent": spent, "spent_real": spent, "spent_source": "historique",
            "remaining": _money(budget - spent),
            "progress": round(min(100, spent / budget * 100), 1) if budget > 0 else 0,
            "funding_total": 0, "funding_count": 0,
            "funding_gap": _money(0 - spent),
            "monthly_equivalent": _money(cost / months) if months else 0,
            "status_label": STATUSES[status],
            "type_label": TYPES[_legacy_type(item)],
            "rhythm_label": "Ponctuel" if item.get("frequency") in ("Par séance", "Unique") else "Récurrent",
            "budget_period_label": "par an",
            "member_label": item.get("member_name") or "Famille entière",
        }
        period = _period(base, date.today().isoformat())
        base["period"] = period
        base["period_label"] = PERIOD_LABELS[period]
        return base

    def _linked_transaction_ids(db):
        ids = {
            item["transaction_id"]
            for item in db.execute("SELECT transaction_id FROM loisirs_depenses").fetchall()
        }
        # Une opération déjà rattachée à un voyage ou un projet n'est
        # pas re-proposée : pas de double comptage entre modules.
        for table in ("vacances_depenses", "projets_depenses", "protection_depenses", "sante_depenses", "fiscal_depenses"):
            try:
                ids.update(
                    item["transaction_id"]
                    for item in db.execute(
                        f"SELECT transaction_id FROM {table}").fetchall()
                )
            except Exception:
                pass
        return ids

    @blueprint.get("/api/modules/loisirs/view")
    def loisirs_fragment():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template("loisirs/fragment.html", demo_mode=context.demo_mode())

    @blueprint.get("/loisirs")
    def loisirs_page():
        return redirect("/#module/loisirs", code=302)

    @blueprint.get("/loisirs/<int:activite_id>")
    def loisirs_detail_page(activite_id):
        return redirect(f"/#module/loisirs/activity/{activite_id}", code=302)

    @blueprint.get("/api/modules/loisirs/activities")
    def list_activities():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            history = _sync_history(db)
            rows = db.execute(
                "SELECT * FROM loisirs_activites WHERE household_id = ? "
                "ORDER BY CASE WHEN status IN ('en_cours','inscrit') THEN 0 ELSE 1 END, "
                "title COLLATE NOCASE, id",
                (context.household_id(),),
            ).fetchall()
            all_items = [_payload(db, row, history) for row in rows]
            items = [i for i in all_items if not i["archived"]]
            archived = [i for i in all_items if i["archived"]]
            if context.demo_mode():
                linked = {i["core_leisure_id"] for i in items if i["core_leisure_id"]}
                items.extend(
                    _virtual(item) for item in history["activities"]
                    if int(item["id"]) not in linked
                )
            return jsonify({
                "activities": items,
                "archived_activities": archived,
                "summary": _summary(items),
                "archived_summary": _summary(archived),
                "members": _members(db),
                "types": TYPES,
                "statuses": STATUSES,
                "history": {
                    "section_enabled": history["section_enabled"],
                    "count": len(history["activities"]),
                },
            })

    @blueprint.post("/api/modules/loisirs/activities")
    def create_activity():
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            try:
                fields = _fields(db, data)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc) or "L'activité n'est pas valide."), 400
            core_id = None
            if context.create_leisure_history is not None:
                created = context.create_leisure_history(db, fields)
                core_id = int(created["id"])
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO loisirs_activites(household_id, {', '.join(columns)}, core_leisure_id) "
                f"VALUES(?, {', '.join('?' for _ in columns)}, ?)",
                (context.household_id(), *fields.values(), core_id),
            )
            return jsonify({"activity": _payload(db, _get(db, cursor.lastrowid))}), 201

    @blueprint.get("/api/modules/loisirs/activities/<int:activite_id>")
    def activity_detail(activite_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            row = _get(db, activite_id)
            if row is None:
                return jsonify(error="Activité introuvable."), 404
            history = _history(db)
            activity = _payload(db, row, history)
            expenses = db.execute(
                """
                SELECT d.id AS link_id, t.id AS transaction_id, t.date, t.label,
                       t.origin, t.member, ABS(t.amount) AS amount
                FROM loisirs_depenses d
                JOIN transactions t ON t.id = d.transaction_id
                WHERE d.activite_id = ? AND d.household_id = ?
                ORDER BY t.date, t.id
                """,
                (activite_id, context.household_id()),
            ).fetchall()
            linked_ids = _linked_transaction_ids(db)
            candidates = [
                item for item in context.list_expense_transactions(db)
                if item["id"] not in linked_ids
            ]
            financements = []
            for item in db.execute(
                "SELECT * FROM loisirs_financements "
                "WHERE activite_id = ? AND household_id = ? ORDER BY id",
                (activite_id, context.household_id()),
            ).fetchall():
                entry = dict(item)
                entry["source_label"] = FUNDING_TYPES.get(
                    entry["source_type"], entry["source_type"])
                entry["amount"] = _money(entry["amount"])
                financements.append(entry)
            souvenirs = [dict(item) for item in db.execute(
                "SELECT * FROM loisirs_souvenirs "
                "WHERE activite_id = ? AND household_id = ? ORDER BY id",
                (activite_id, context.household_id()),
            ).fetchall()]
            return jsonify({
                "activity": activity,
                "expenses": [dict(item) for item in expenses],
                "candidates": candidates,
                "financements": financements,
                "funding_types": FUNDING_TYPES,
                "statuses": STATUSES,
                "types": TYPES,
                "souvenirs": souvenirs,
                "accounts": context.list_accounts(db),
                "funding_candidates": context.list_transactions(db),
                "members": _members(db),
                "history_entries": (activity.get("history_activity") or {}).get("history", []),
            })

    @blueprint.put("/api/modules/loisirs/activities/<int:activite_id>")
    def update_activity(activite_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get(db, activite_id)
            if current is None:
                return jsonify(error="Activité introuvable."), 404
            try:
                fields = _fields(db, data, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE loisirs_activites SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND household_id = ?",
                (*fields.values(), activite_id, context.household_id()),
            )
            return jsonify({"activity": _payload(db, _get(db, activite_id))})

    @blueprint.patch("/api/modules/loisirs/activities/<int:activite_id>")
    def patch_activity(activite_id):
        data = request.get_json(silent=True) or {}
        allowed = {
            key: data[key]
            for key in ("status", "force_balance", "archived") if key in data
        }
        if not allowed:
            return jsonify(error="Rien à modifier."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get(db, activite_id)
            if current is None:
                return jsonify(error="Activité introuvable."), 404
            try:
                fields = _fields(db, allowed, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            archived_at = str(current["archived_at"] or "")
            if "archived" in allowed:
                want = allowed["archived"] in (1, True, "1", "true", "on")
                archived_at = (
                    archived_at or datetime.now().isoformat(timespec="seconds")
                    if want else ""
                )
            db.execute(
                "UPDATE loisirs_activites SET status = ?, force_balance = ?, "
                "archived_at = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND household_id = ?",
                (fields["status"], fields["force_balance"], archived_at,
                 activite_id, context.household_id()),
            )
            return jsonify({"activity": _payload(db, _get(db, activite_id))})

    @blueprint.delete("/api/modules/loisirs/activities/<int:activite_id>")
    def delete_activity(activite_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, activite_id) is None:
                return jsonify(error="Activité introuvable."), 404
            household = context.household_id()
            for table in ("loisirs_depenses", "loisirs_financements", "loisirs_souvenirs"):
                db.execute(
                    f"DELETE FROM {table} WHERE activite_id = ? AND household_id = ?",
                    (activite_id, household),
                )
            db.execute(
                "DELETE FROM loisirs_activites WHERE id = ? AND household_id = ?",
                (activite_id, household),
            )
            return jsonify({"deleted": True})

    @blueprint.post("/api/modules/loisirs/activities/<int:activite_id>/expenses")
    def link_expense(activite_id):
        data = request.get_json(silent=True) or {}
        try:
            transaction_id = int(data.get("transaction_id"))
        except (TypeError, ValueError):
            return jsonify(error="Choisissez une opération à rattacher."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, activite_id) is None:
                return jsonify(error="Activité introuvable."), 404
            if context.get_expense_transaction(db, transaction_id) is None:
                return jsonify(error="Opération introuvable ou non rattachable."), 404
            if transaction_id in _linked_transaction_ids(db):
                return jsonify(
                    error="Cette opération est déjà rattachée à un dossier d'un module."
                ), 409
            db.execute(
                "INSERT INTO loisirs_depenses(household_id, activite_id, transaction_id) "
                "VALUES(?, ?, ?)",
                (context.household_id(), activite_id, transaction_id),
            )
            return jsonify({"activity": _payload(db, _get(db, activite_id))}), 201

    @blueprint.delete("/api/modules/loisirs/activities/<int:activite_id>/expenses/<int:link_id>")
    def unlink_expense(activite_id, link_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, activite_id) is None:
                return jsonify(error="Activité introuvable."), 404
            cursor = db.execute(
                "DELETE FROM loisirs_depenses "
                "WHERE id = ? AND activite_id = ? AND household_id = ?",
                (link_id, activite_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Rattachement introuvable."), 404
            return jsonify({"activity": _payload(db, _get(db, activite_id))})

    def _child(db, table, activite_id, child_id):
        return db.execute(
            f"SELECT * FROM {table} WHERE id = ? AND activite_id = ? AND household_id = ?",
            (child_id, activite_id, context.household_id()),
        ).fetchone()

    @blueprint.post("/api/modules/loisirs/activities/<int:activite_id>/financements")
    def create_financement(activite_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, activite_id) is None:
                return jsonify(error="Activité introuvable."), 404
            try:
                fields = _funding_fields(db, data)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO loisirs_financements(household_id, activite_id, {', '.join(columns)}) "
                f"VALUES(?, ?, {', '.join('?' for _ in columns)})",
                (context.household_id(), activite_id, *fields.values()),
            )
            return jsonify({"id": cursor.lastrowid,
                            "activity": _payload(db, _get(db, activite_id))}), 201

    @blueprint.put("/api/modules/loisirs/activities/<int:activite_id>/financements/<int:child_id>")
    def update_financement(activite_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "loisirs_financements", activite_id, child_id)
            if current is None:
                return jsonify(error="Financement introuvable."), 404
            try:
                fields = _funding_fields(db, data, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE loisirs_financements SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND activite_id = ? AND household_id = ?",
                (*fields.values(), child_id, activite_id, context.household_id()),
            )
            return jsonify({"activity": _payload(db, _get(db, activite_id))})

    @blueprint.delete("/api/modules/loisirs/activities/<int:activite_id>/financements/<int:child_id>")
    def delete_financement(activite_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM loisirs_financements "
                "WHERE id = ? AND activite_id = ? AND household_id = ?",
                (child_id, activite_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Financement introuvable."), 404
            return jsonify({"activity": _payload(db, _get(db, activite_id))})

    def _souvenir_fields(data, current=None):
        current = dict(current) if current is not None else {}

        def pick(key):
            return data[key] if key in data else current.get(key, "")

        label = context.clean_text(pick("label"), 200)
        reference = context.clean_text(pick("reference"), 1000)
        if not label and not reference:
            raise ValueError("Indiquez un libellé ou une référence de souvenir.")
        if "://" in reference and not reference.lower().startswith(("http://", "https://")):
            raise ValueError("Le lien souvenir doit commencer par http:// ou https://.")
        return {"label": label or reference, "reference": reference}

    @blueprint.post("/api/modules/loisirs/activities/<int:activite_id>/souvenirs")
    def create_souvenir(activite_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, activite_id) is None:
                return jsonify(error="Activité introuvable."), 404
            try:
                fields = _souvenir_fields(data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            cursor = db.execute(
                "INSERT INTO loisirs_souvenirs(household_id, activite_id, label, reference) "
                "VALUES(?, ?, ?, ?)",
                (context.household_id(), activite_id, fields["label"], fields["reference"]),
            )
            return jsonify({"id": cursor.lastrowid,
                            "activity": _payload(db, _get(db, activite_id))}), 201

    @blueprint.put("/api/modules/loisirs/activities/<int:activite_id>/souvenirs/<int:child_id>")
    def update_souvenir(activite_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "loisirs_souvenirs", activite_id, child_id)
            if current is None:
                return jsonify(error="Souvenir introuvable."), 404
            try:
                fields = _souvenir_fields(data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            db.execute(
                "UPDATE loisirs_souvenirs SET label = ?, reference = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND activite_id = ? AND household_id = ?",
                (fields["label"], fields["reference"], child_id, activite_id,
                 context.household_id()),
            )
            return jsonify({"activity": _payload(db, _get(db, activite_id))})

    @blueprint.delete("/api/modules/loisirs/activities/<int:activite_id>/souvenirs/<int:child_id>")
    def delete_souvenir(activite_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM loisirs_souvenirs "
                "WHERE id = ? AND activite_id = ? AND household_id = ?",
                (child_id, activite_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Souvenir introuvable."), 404
            return jsonify({"activity": _payload(db, _get(db, activite_id))})

    @blueprint.get("/api/modules/loisirs/summary")
    def loisirs_summary():
        """Tuile tableau de bord : activités en cours du foyer."""
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return jsonify({"enabled": False, "current": [], "monthly": 0})
            history = _sync_history(db)
            rows = db.execute(
                "SELECT * FROM loisirs_activites WHERE household_id = ? AND archived_at = ''",
                (context.household_id(),),
            ).fetchall()
            items = [_payload(db, row, history) for row in rows]
            if context.demo_mode():
                linked = {i["core_leisure_id"] for i in items if i["core_leisure_id"]}
                items.extend(
                    _virtual(item) for item in history["activities"]
                    if int(item["id"]) not in linked
                )
            current = [i for i in items if i["period"] == "current"
                       and i["status"] in ("en_cours", "inscrit", "en_pause")]
            upcoming = [i for i in items if i["period"] == "upcoming"]
            return jsonify({
                "enabled": True,
                "current_count": len(current),
                "upcoming_count": len(upcoming),
                "monthly": _money(sum(i["monthly_equivalent"] for i in current)),
                "current": [
                    {"id": i["id"], "title": i["title"],
                     "member_label": i["member_label"],
                     "weekday": i["weekday"], "schedule": i["schedule"]}
                    for i in current[:5]
                ],
            })

    return blueprint
