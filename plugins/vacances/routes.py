"""Routes de l'option Voyages intégrée au shell (fragment + API JSON).

Nom technique du module : ``vacances`` ; libellé utilisateur : Voyages.
Le module lit les opérations et l'historique Voyages du foyer via les
services du cœur (``context.list_expense_transactions`` et
``context.list_trip_history``). L'option refondue est l'écran Voyages unique : quand le plugin est
activé, les fiches de l'ancien développement sont reprises de façon
idempotente dans les tables du module et restent visibles ; quand il est
désactivé, toute l'option disparaît sans perte de données. Aucune
écriture directe dans les tables du cœur, aucun double comptage. Le montant dépensé est toujours calculé depuis les
opérations rattachées, jamais additionné au dépensé historique.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template, request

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


PERIOD_LABELS = {
    "upcoming": "À venir",
    "current": "En cours",
    "past": "Passé",
    "undated": "Sans date",
}


def _period(start_date: str, end_date: str, today: str) -> str:
    """Classe un voyage passé / en cours / à venir selon ses dates."""
    start = str(start_date or "")
    end = str(end_date or "")
    if not start and not end:
        return "undated"
    if start and start > today:
        return "upcoming"
    if end and end < today:
        return "past"
    if start and not end and start < today:
        return "past"
    return "current"


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "vacances",
        __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/vacances/static",
    )

    def _guard(db):
        """None si le module est actif pour ce foyer, sinon réponse 403."""
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="L'option Voyages n'est pas activée pour ce foyer. "
                  "Activez-la dans Paramètres > Modules.",
            module_disabled=True,
        ), 403

    def _history(db) -> dict:
        try:
            history = context.list_trip_history(db) or {}
        except Exception:
            history = {}
        trips = history.get("trips") or []
        return {
            "section_enabled": bool(history.get("section_enabled")),
            "trips": trips,
            "by_id": {int(item["id"]): item for item in trips if item.get("id") is not None},
        }

    def _voyage_payload(db, row, history=None) -> dict:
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
        period = _period(
            voyage.get("start_date"), voyage.get("end_date"), date.today().isoformat()
        )
        voyage["period"] = period
        voyage["period_label"] = PERIOD_LABELS[period]
        core_trip_id = voyage.get("core_trip_id")
        voyage["core_trip_id"] = int(core_trip_id) if core_trip_id else None
        linked = None
        if voyage["core_trip_id"]:
            if history is None:
                history = _history(db)
            linked = history["by_id"].get(voyage["core_trip_id"])
        voyage["history_trip"] = linked
        voyage["virtual"] = False
        # Dépensé historique conservé tant qu'aucune opération n'est
        # rattachée ; dès qu'il y en a, seules les opérations comptent,
        # jamais les deux additionnés.
        voyage["spent_source"] = "operations"
        if voyage["expenses_count"] == 0 and linked and _money(linked.get("spent")) > 0:
            voyage["spent"] = _money(linked.get("spent"))
            voyage["spent_source"] = "historique"
            voyage["remaining"] = _money(voyage["budget"] - voyage["spent"])
            voyage["progress"] = (
                round(min(100, voyage["spent"] / voyage["budget"] * 100), 1)
                if voyage["budget"] > 0 else 0
            )
        return voyage

    def _summary(trips) -> dict:
        summary = {}
        for period in ("upcoming", "current", "past", "undated"):
            items = [trip for trip in trips if trip["period"] == period]
            summary[period] = {
                "label": PERIOD_LABELS[period],
                "count": len(items),
                "budget": _money(sum(trip["budget"] for trip in items)),
                "spent": _money(sum(trip["spent"] for trip in items)),
                "remaining": _money(sum(trip["remaining"] for trip in items)),
            }
        summary["all"] = {
            "label": "Tous",
            "count": len(trips),
            "budget": _money(sum(trip["budget"] for trip in trips)),
            "spent": _money(sum(trip["spent"] for trip in trips)),
            "remaining": _money(sum(trip["remaining"] for trip in trips)),
        }
        return summary

    def _validate_core_trip(db, raw, voyage_id=None):
        """Valide l'association facultative à l'historique ; None si absente."""
        if raw in (None, "", 0, "0"):
            return None
        try:
            core_trip_id = int(raw)
        except (TypeError, ValueError):
            raise ValueError("Choisissez un voyage de l'historique valide.")
        if core_trip_id not in _history(db)["by_id"]:
            raise ValueError("Ce voyage de l'historique est introuvable.")
        existing = db.execute(
            "SELECT id FROM vacances_voyages WHERE core_trip_id = ?",
            (core_trip_id,),
        ).fetchone()
        if existing is not None and int(existing["id"]) != int(voyage_id or 0):
            raise ValueError(
                "Ce voyage de l'historique est déjà associé à un voyage de l'option."
            )
        return core_trip_id

    def _get_voyage(db, voyage_id):
        return db.execute(
            "SELECT * FROM vacances_voyages WHERE id = ? AND household_id = ?",
            (voyage_id, context.household_id()),
        ).fetchone()

    def _sync_history(db) -> dict:
        """Reprend l'ancien développement Voyages dans l'option refondue.

        Idempotent : une fiche historique déjà associée est mise à jour
        depuis le cœur (titre, destination, dates, budget, notes), une
        fiche inconnue est importée, et un voyage du module non associé
        qui correspond manifestement à la fiche (même titre et même date
        de départ ou même destination) est rapproché au lieu d'être
        dupliqué. En démo, aucune écriture : l'appelant affiche les
        fiches historiques en virtuel.
        """
        history = _history(db)
        if context.demo_mode():
            return history
        household = context.household_id()
        module_rows = db.execute(
            "SELECT * FROM vacances_voyages WHERE household_id = ?",
            (household,),
        ).fetchall()
        by_core = {
            int(row["core_trip_id"]): row
            for row in module_rows if row["core_trip_id"]
        }
        unlinked = [row for row in module_rows if not row["core_trip_id"]]

        def _norm(value):
            return " ".join(str(value or "").strip().casefold().split())

        for item in history["trips"]:
            core_id = int(item["id"])
            destination = item.get("destination") or ""
            if item.get("country"):
                destination = (
                    f"{destination} ({item['country']})" if destination
                    else item["country"]
                )
            values = {
                "title": item.get("label") or "Voyage",
                "destination": destination,
                "start_date": item.get("start_date") or "",
                "end_date": item.get("end_date") or "",
                "budget": _money(item.get("budget")),
                "notes": item.get("notes") or "",
            }
            existing = by_core.get(core_id)
            if existing is None:
                match = next(
                    (
                        row for row in unlinked
                        if _norm(row["title"]) == _norm(values["title"])
                        and (
                            (values["start_date"] and row["start_date"] == values["start_date"])
                            or (values["destination"] and _norm(row["destination"]) == _norm(values["destination"]))
                        )
                    ),
                    None,
                )
                if match is not None:
                    db.execute(
                        "UPDATE vacances_voyages SET core_trip_id = ?, "
                        "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (core_id, match["id"]),
                    )
                    unlinked.remove(match)
                    existing = db.execute(
                        "SELECT * FROM vacances_voyages WHERE id = ?",
                        (match["id"],),
                    ).fetchone()
                else:
                    travelers = int(item.get("travelers") or 1)
                    participants = (
                        f"{travelers} voyageurs" if travelers > 1 else ""
                    )
                    db.execute(
                        "INSERT INTO vacances_voyages(household_id, title, "
                        "destination, start_date, end_date, participants, "
                        "budget, notes, core_trip_id) "
                        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            household, values["title"], values["destination"],
                            values["start_date"], values["end_date"],
                            participants, values["budget"], values["notes"],
                            core_id,
                        ),
                    )
                    continue
            changed = any(
                (
                    _money(existing[key]) != values[key]
                    if key == "budget"
                    else str(existing[key] or "") != str(values[key] or "")
                )
                for key in values
            )
            if changed:
                db.execute(
                    "UPDATE vacances_voyages SET title = ?, destination = ?, "
                    "start_date = ?, end_date = ?, budget = ?, notes = ?, "
                    "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (
                        values["title"], values["destination"],
                        values["start_date"], values["end_date"],
                        values["budget"], values["notes"], existing["id"],
                    ),
                )
        return history

    def _virtual_history_trip(item) -> dict:
        """Fiche historique affichée sans écriture (mode démo)."""
        budget = _money(item.get("budget"))
        spent = _money(item.get("spent"))
        period = _period(
            item.get("start_date"), item.get("end_date"), date.today().isoformat()
        )
        destination = item.get("destination") or ""
        if item.get("country"):
            destination = (
                f"{destination} ({item['country']})" if destination
                else item["country"]
            )
        return {
            "id": -int(item["id"]),
            "household_id": context.household_id(),
            "title": item.get("label") or "Voyage",
            "destination": destination,
            "start_date": item.get("start_date") or "",
            "end_date": item.get("end_date") or "",
            "participants": (
                f"{int(item['travelers'])} voyageurs"
                if int(item.get("travelers") or 1) > 1 else ""
            ),
            "budget": budget,
            "notes": item.get("notes") or "",
            "spent": spent,
            "remaining": _money(budget - spent),
            "expenses_count": 0,
            "progress": round(min(100, spent / budget * 100), 1) if budget > 0 else 0,
            "period": period,
            "period_label": PERIOD_LABELS[period],
            "core_trip_id": int(item["id"]),
            "history_trip": item,
            "virtual": True,
        }

    @blueprint.get("/api/modules/vacances/view")
    def vacances_fragment():
        """Fragment HTML inséré par le cœur dans le shell GestiMénage.

        Ce n'est pas une page : ni <html>, ni en-tête, ni styles propres.
        Le cœur fournit barre latérale, barre supérieure, thème, palettes
        et patterns graphiques ; le script du module monte ensuite la vue
        dans ce fragment.
        """
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template(
            "vacances/fragment.html",
            demo_mode=context.demo_mode(),
        )

    @blueprint.get("/vacances")
    def vacances_page():
        """Ancienne URL de la page autonome : redirection vers la vue intégrée."""
        return redirect("/#module/vacances", code=302)

    @blueprint.get("/vacances/<int:voyage_id>")
    def vacances_detail_page(voyage_id):
        """Ancienne URL de fiche : redirection vers le lien profond intégré."""
        return redirect(f"/#module/vacances/trip/{voyage_id}", code=302)

    @blueprint.get("/api/modules/vacances/trips")
    def list_voyages():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            history = _sync_history(db)
            rows = db.execute(
                "SELECT * FROM vacances_voyages WHERE household_id = ? "
                "ORDER BY CASE WHEN start_date = '' THEN 1 ELSE 0 END, start_date, id DESC",
                (context.household_id(),),
            ).fetchall()
            trips = [_voyage_payload(db, row, history) for row in rows]
            if context.demo_mode():
                linked_ids = {
                    trip["core_trip_id"] for trip in trips if trip["core_trip_id"]
                }
                trips.extend(
                    _virtual_history_trip(item)
                    for item in history["trips"]
                    if int(item["id"]) not in linked_ids
                )
                trips.sort(key=lambda trip: (trip["start_date"] or "9999-12-31", trip["id"]))
            linked_ids = {
                trip["core_trip_id"] for trip in trips if trip["core_trip_id"]
            }
            return jsonify({
                "trips": trips,
                "summary": _summary(trips),
                "history": {
                    "section_enabled": history["section_enabled"],
                    "count": len(history["trips"]),
                    "trips": [
                        item for item in history["trips"]
                        if int(item["id"]) not in linked_ids
                    ],
                },
            })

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
            try:
                core_trip_id = _validate_core_trip(db, data.get("core_trip_id"))
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            if core_trip_id is None and context.create_trip_history is not None:
                # Option refondue : le nouveau voyage existe aussi comme
                # fiche historique et projet, créés par le service du cœur.
                created = context.create_trip_history(db, {
                    "title": title,
                    "destination": context.clean_text(data.get("destination"), 160),
                    "start_date": start_date,
                    "end_date": end_date,
                    "participants": context.clean_text(data.get("participants"), 300),
                    "budget": budget,
                    "notes": context.clean_text(data.get("notes"), 500),
                })
                core_trip_id = int(created["id"])
            cursor = db.execute(
                "INSERT INTO vacances_voyages(household_id, title, destination, "
                "start_date, end_date, participants, budget, notes, core_trip_id) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    context.household_id(), title,
                    context.clean_text(data.get("destination"), 160),
                    start_date, end_date,
                    context.clean_text(data.get("participants"), 300),
                    budget, context.clean_text(data.get("notes"), 500),
                    core_trip_id,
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
            linked_ids = {
                item["transaction_id"]
                for item in db.execute(
                    "SELECT transaction_id FROM vacances_depenses"
                ).fetchall()
            }
            candidates = [
                item for item in context.list_expense_transactions(db)
                if item["id"] not in linked_ids
            ]
            history = _history(db)
            trip = _voyage_payload(db, row, history)
            linked_elsewhere = {
                int(item["core_trip_id"])
                for item in db.execute(
                    "SELECT core_trip_id FROM vacances_voyages "
                    "WHERE core_trip_id IS NOT NULL AND id != ?",
                    (voyage_id,),
                ).fetchall()
            }
            return jsonify({
                "trip": trip,
                "expenses": [dict(item) for item in expenses],
                "candidates": candidates,
                "history": {
                    "section_enabled": history["section_enabled"],
                    "count": len(history["trips"]),
                    "trips": [
                        item for item in history["trips"]
                        if int(item["id"]) not in linked_elsewhere
                    ],
                },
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

    @blueprint.put("/api/modules/vacances/trips/<int:voyage_id>/history")
    def link_history(voyage_id):
        """Associe ou dissocie la fiche historique, sans toucher au cœur."""
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_voyage(db, voyage_id) is None:
                return jsonify(error="Voyage introuvable."), 404
            try:
                core_trip_id = _validate_core_trip(
                    db, data.get("core_trip_id"), voyage_id=voyage_id
                )
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            db.execute(
                "UPDATE vacances_voyages SET core_trip_id = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND household_id = ?",
                (core_trip_id, voyage_id, context.household_id()),
            )
            saved = _get_voyage(db, voyage_id)
            return jsonify({"trip": _voyage_payload(db, saved)})

    @blueprint.get("/api/modules/vacances/summary")
    def vacances_summary():
        """Tuile tableau de bord : prochain voyage du foyer, si module actif."""
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return jsonify({"enabled": False, "next_trip": None})
            _sync_history(db)
            today = date.today().isoformat()
            row = db.execute(
                "SELECT * FROM vacances_voyages WHERE household_id = ? "
                "AND (end_date = '' OR end_date >= ?) "
                "ORDER BY CASE WHEN start_date = '' THEN 1 ELSE 0 END, start_date, id",
                (context.household_id(), today),
            ).fetchone()
            rows = db.execute(
                "SELECT * FROM vacances_voyages WHERE household_id = ?",
                (context.household_id(),),
            ).fetchall()
            trips = [_voyage_payload(db, item) for item in rows]
            if context.demo_mode():
                history = _history(db)
                linked_ids = {
                    trip["core_trip_id"] for trip in trips if trip["core_trip_id"]
                }
                trips.extend(
                    _virtual_history_trip(item)
                    for item in history["trips"]
                    if int(item["id"]) not in linked_ids
                )
            return jsonify({
                "enabled": True,
                "next_trip": _voyage_payload(db, row) if row else None,
                "summary": _summary(trips),
            })

    return blueprint
