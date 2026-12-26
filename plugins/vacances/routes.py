"""Routes du module Vacances (pages + API JSON).

Le module lit les opérations du foyer via le service du cœur
(``context.list_expense_transactions``) et ne fait que rattacher des
opérations existantes à un voyage : aucune écriture dans les tables du
cœur, aucun double comptage. Le montant dépensé est toujours calculé
depuis les opérations rattachées.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from flask import Blueprint, jsonify, render_template, request

MODULE_ID = "vacances"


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


def create_blueprint(context):
    blueprint = Blueprint(
        "vacances",
        __name__,
        template_folder=str(Path(__file__).resolve().parent / "templates"),
    )

    def _guard(db):
        """None si le module est actif pour ce foyer, sinon réponse 403."""
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="Le module Vacances n'est pas activé pour ce foyer. "
                  "Activez-le dans Paramètres > Modules.",
            module_disabled=True,
        ), 403

    def _voyage_payload(db, row) -> dict:
        voyage = dict(row)
        spent_row = db.execute(
            """
            SELECT COALESCE(SUM(ABS(t.amount)), 0) AS spent, COUNT(*) AS total
            FROM vacances_depenses d
            JOIN transactions t ON t.id = d.transaction_id
            WHERE d.voyage_id = ? AND d.household_id = ?
            """,
            (voyage["id"], voyage["household_id"]),
        ).fetchone()
        voyage["budget"] = _money(voyage.get("budget"))
        voyage["spent"] = _money(spent_row["spent"])
        voyage["remaining"] = _money(voyage["budget"] - voyage["spent"])
        voyage["expenses_count"] = int(spent_row["total"] or 0)
        voyage["progress"] = (
            round(min(100, voyage["spent"] / voyage["budget"] * 100), 1)
            if voyage["budget"] > 0 else 0
        )
        return voyage

    def _get_voyage(db, voyage_id):
        return db.execute(
            "SELECT * FROM vacances_voyages WHERE id = ? AND household_id = ?",
            (voyage_id, context.household_id()),
        ).fetchone()

    @blueprint.get("/vacances")
    def vacances_page():
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return render_template(
                    "vacances/disabled.html", csrf_token=context.csrf_token()
                ), 403
        return render_template(
            "vacances/list.html",
            csrf_token=context.csrf_token(),
            demo_mode=context.demo_mode(),
        )

    @blueprint.get("/vacances/<int:voyage_id>")
    def vacances_detail_page(voyage_id):
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return render_template(
                    "vacances/disabled.html", csrf_token=context.csrf_token()
                ), 403
            if _get_voyage(db, voyage_id) is None:
                return render_template(
                    "vacances/disabled.html", csrf_token=context.csrf_token(),
                    not_found=True,
                ), 404
        return render_template(
            "vacances/detail.html",
            csrf_token=context.csrf_token(),
            demo_mode=context.demo_mode(),
            voyage_id=voyage_id,
        )

    @blueprint.get("/api/modules/vacances/trips")
    def list_voyages():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            rows = db.execute(
                "SELECT * FROM vacances_voyages WHERE household_id = ? "
                "ORDER BY CASE WHEN start_date = '' THEN 1 ELSE 0 END, start_date, id DESC",
                (context.household_id(),),
            ).fetchall()
            return jsonify({"trips": [_voyage_payload(db, row) for row in rows]})

    @blueprint.post("/api/modules/vacances/trips")
    def create_voyage():
        data = request.get_json(silent=True) or {}
        title = context.clean_text(data.get("title"), 160)
        if not title:
            return jsonify(error="Indiquez le nom du voyage."), 400
        try:
            start_date = _parse_date(data.get("start_date"), "La date de départ")
            end_date = _parse_date(data.get("end_date"), "La date de retour")
            budget = _money(data.get("budget"))
        except (TypeError, ValueError) as exc:
            return jsonify(error=str(exc) or "Le budget n'est pas valide."), 400
        if start_date and end_date and end_date < start_date:
            return jsonify(error="La date de retour précède la date de départ."), 400
        if not 0 <= budget < 100_000_000:
            return jsonify(error="Le budget doit être un montant positif."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "INSERT INTO vacances_voyages(household_id, title, destination, "
                "start_date, end_date, participants, budget, notes) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    context.household_id(), title,
                    context.clean_text(data.get("destination"), 160),
                    start_date, end_date,
                    context.clean_text(data.get("participants"), 300),
                    budget, context.clean_text(data.get("notes"), 500),
                ),
            )
            saved = _get_voyage(db, cursor.lastrowid)
            return jsonify({"trip": _voyage_payload(db, saved)}), 201

    @blueprint.get("/api/modules/vacances/trips/<int:voyage_id>")
    def voyage_detail(voyage_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            row = _get_voyage(db, voyage_id)
            if row is None:
                return jsonify(error="Voyage introuvable."), 404
            expenses = db.execute(
                """
                SELECT d.id AS link_id, t.id AS transaction_id, t.date, t.label,
                       t.origin, t.member, ABS(t.amount) AS amount
                FROM vacances_depenses d
                JOIN transactions t ON t.id = d.transaction_id
                WHERE d.voyage_id = ? AND d.household_id = ?
                ORDER BY t.date, t.id
                """,
                (voyage_id, context.household_id()),
            ).fetchall()
            linked_ids = {item["transaction_id"] for item in expenses}
            candidates = [
                item for item in context.list_expense_transactions(db)
                if item["id"] not in linked_ids
            ]
            return jsonify({
                "trip": _voyage_payload(db, row),
                "expenses": [dict(item) for item in expenses],
                "candidates": candidates,
            })

    @blueprint.post("/api/modules/vacances/trips/<int:voyage_id>/expenses")
    def link_expense(voyage_id):
        data = request.get_json(silent=True) or {}
        try:
            transaction_id = int(data.get("transaction_id"))
        except (TypeError, ValueError):
            return jsonify(error="Choisissez une opération à rattacher."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_voyage(db, voyage_id) is None:
                return jsonify(error="Voyage introuvable."), 404
            transaction = context.get_expense_transaction(db, transaction_id)
            if transaction is None:
                return jsonify(error="Opération introuvable ou non rattachable."), 404
            existing = db.execute(
                "SELECT voyage_id FROM vacances_depenses WHERE transaction_id = ?",
                (transaction_id,),
            ).fetchone()
            if existing is not None:
                return jsonify(
                    error="Cette opération est déjà rattachée à un voyage."
                ), 409
            db.execute(
                "INSERT INTO vacances_depenses(household_id, voyage_id, transaction_id) "
                "VALUES(?, ?, ?)",
                (context.household_id(), voyage_id, transaction_id),
            )
            saved = _get_voyage(db, voyage_id)
            return jsonify({"trip": _voyage_payload(db, saved)}), 201

    @blueprint.delete("/api/modules/vacances/trips/<int:voyage_id>/expenses/<int:link_id>")
    def unlink_expense(voyage_id, link_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_voyage(db, voyage_id) is None:
                return jsonify(error="Voyage introuvable."), 404
            cursor = db.execute(
                "DELETE FROM vacances_depenses "
                "WHERE id = ? AND voyage_id = ? AND household_id = ?",
                (link_id, voyage_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Rattachement introuvable."), 404
            saved = _get_voyage(db, voyage_id)
            return jsonify({"trip": _voyage_payload(db, saved)})

    @blueprint.get("/api/modules/vacances/summary")
    def vacances_summary():
        """Tuile tableau de bord : prochain voyage du foyer, si module actif."""
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return jsonify({"enabled": False, "next_trip": None})
            today = date.today().isoformat()
            row = db.execute(
                "SELECT * FROM vacances_voyages WHERE household_id = ? "
                "AND (end_date = '' OR end_date >= ?) "
                "ORDER BY CASE WHEN start_date = '' THEN 1 ELSE 0 END, start_date, id",
                (context.household_id(), today),
            ).fetchone()
            return jsonify({
                "enabled": True,
                "next_trip": _voyage_payload(db, row) if row else None,
            })

    return blueprint
