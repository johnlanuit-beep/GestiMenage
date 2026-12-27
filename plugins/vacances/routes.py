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


STATUSES = {
    "idee": "Idée",
    "planifie": "Planifié",
    "reserve": "Réservé",
    "en_cours": "En cours",
    "termine": "Terminé",
    "annule": "Annulé",
}
# Statuts de l'ancien développement repris à l'import.
HISTORY_STATUS_MAP = {
    "idée": "idee", "idee": "idee", "projet": "planifie",
    "planifié": "planifie", "planifie": "planifie",
    "réservé": "reserve", "reserve": "reserve",
    "en cours": "en_cours", "terminé": "termine", "termine": "termine",
    "annulé": "annule", "annule": "annule",
}
FUNDING_TYPES = {
    "compte_courant": "Compte courant",
    "epargne": "Épargne ou fonds propres",
    "compte_commun": "Compte commun",
    "emprunt": "Emprunt ou crédit",
    "gagne": "Voyage gagné ou offert",
    "participation": "Remboursement ou participation",
    "autre": "Autre",
}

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
        funding_row = db.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS total_count "
            "FROM vacances_financements WHERE voyage_id = ? AND household_id = ?",
            (voyage["id"], voyage["household_id"]),
        ).fetchone()
        voyage["funding_total"] = _money(funding_row["total"])
        voyage["funding_count"] = int(funding_row["total_count"] or 0)
        voyage["force_balance"] = bool(voyage.get("force_balance"))
        voyage["archived_at"] = str(voyage.get("archived_at") or "")
        voyage["archived"] = bool(voyage["archived_at"])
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
        status = str(voyage.get("status") or "")
        if status not in STATUSES:
            linked_status = (linked or {}).get("status") if linked else ""
            status = HISTORY_STATUS_MAP.get(str(linked_status or "").strip().casefold(), "")
        if status not in STATUSES:
            status = {
                "past": "termine", "current": "en_cours",
                "upcoming": "planifie", "undated": "idee",
            }[period]
        voyage["status"] = status
        voyage["status_label"] = STATUSES[status]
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
        voyage["spent_real"] = voyage["spent"]
        if voyage["force_balance"]:
            # Équilibre forcé, pur indicatif : le dépensé affiché égale le
            # budget estimé, les dépenses rattachées restent visibles.
            voyage["spent"] = voyage["budget"]
            voyage["spent_source"] = "equilibre"
            voyage["remaining"] = 0
            voyage["progress"] = 100 if voyage["budget"] > 0 else 0
        voyage["funding_gap"] = _money(voyage["funding_total"] - voyage["spent"])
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

    def _trip_fields(data, current=None):
        """Valide et normalise les champs éditables d'un voyage."""
        current = dict(current) if current is not None else {}
        def pick(key, default=""):
            return data[key] if key in data else current.get(key, default)
        title = context.clean_text(pick("title"), 160)
        if not title:
            raise ValueError("Indiquez le nom du voyage.")
        start_date = _parse_date(pick("start_date"), "La date de départ")
        end_date = _parse_date(pick("end_date"), "La date de retour")
        if start_date and end_date and end_date < start_date:
            raise ValueError("La date de retour précède la date de départ.")
        budget = _money(pick("budget", 0))
        if not 0 <= budget < 100_000_000:
            raise ValueError("Le budget doit être un montant positif.")
        status = str(pick("status") or "").strip()
        if status and status not in STATUSES:
            raise ValueError("Choisissez un statut de voyage valide.")
        if not status:
            period = _period(start_date, end_date, date.today().isoformat())
            status = {"past": "termine", "current": "en_cours",
                      "upcoming": "planifie", "undated": "idee"}[period]
        force = pick("force_balance", 0)
        return {
            "title": title,
            "destination": context.clean_text(pick("destination"), 160),
            "start_date": start_date,
            "end_date": end_date,
            "participants": context.clean_text(pick("participants"), 300),
            "budget": budget,
            "notes": context.clean_text(pick("notes"), 1000),
            "status": status,
            "force_balance": 1 if force in (1, True, "1", "true", "on") else 0,
            "agency": context.clean_text(pick("agency"), 160),
            "company": context.clean_text(pick("company"), 160),
            "departure_airport": context.clean_text(pick("departure_airport"), 80),
            "arrival_airport": context.clean_text(pick("arrival_airport"), 80),
            "booking_reference": context.clean_text(pick("booking_reference"), 120),
            "comments": context.clean_text(pick("comments"), 2000),
        }

    def _optional_id(value, label):
        if value in (None, "", 0, "0"):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ValueError(label)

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
        transaction_id = _optional_id(
            pick("transaction_id"), "Choisissez une opération valide.")
        if transaction_id is not None:
            known = {int(item["id"]) for item in context.list_transactions(db)}
            if transaction_id not in known:
                raise ValueError("Cette opération est introuvable.")
        account_id = _optional_id(pick("account_id"), "Choisissez un compte valide.")
        account_label = context.clean_text(pick("account_label"), 160)
        if account_id is not None:
            accounts = {int(item["id"]): item for item in context.list_accounts(db)}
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

    def _etape_fields(data, current=None):
        current = dict(current) if current is not None else {}
        def pick(key, default=""):
            return data[key] if key in data else current.get(key, default)
        name = context.clean_text(pick("name"), 160)
        if not name:
            raise ValueError("Indiquez le nom de l'étape.")
        start_date = _parse_date(pick("start_date"), "La date de début d'étape")
        end_date = _parse_date(pick("end_date"), "La date de fin d'étape")
        if start_date and end_date and end_date < start_date:
            raise ValueError("La fin de l'étape précède son début.")
        budget = _money(pick("budget", 0))
        if not 0 <= budget < 100_000_000:
            raise ValueError("Le budget d'étape doit être un montant positif.")
        return {
            "name": name,
            "place": context.clean_text(pick("place"), 160),
            "start_date": start_date,
            "end_date": end_date,
            "budget": budget,
            "notes": context.clean_text(pick("notes"), 1000),
        }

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
                    status = HISTORY_STATUS_MAP.get(
                        str(item.get("status") or "").strip().casefold(), ""
                    )
                    db.execute(
                        "INSERT INTO vacances_voyages(household_id, title, "
                        "destination, start_date, end_date, participants, "
                        "budget, notes, status, core_trip_id) "
                        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            household, values["title"], values["destination"],
                            values["start_date"], values["end_date"],
                            participants, values["budget"], values["notes"],
                            status, core_id,
                        ),
                    )
                    continue
            # Une fiche déjà reprise appartient au module : statut,
            # budget, notes et infos du dossier modifiés par le
            # gestionnaire ne sont jamais écrasés par la resynchronisation.
            if not str(existing["status"] or ""):
                status = HISTORY_STATUS_MAP.get(
                    str(item.get("status") or "").strip().casefold(), ""
                )
                if status:
                    db.execute(
                        "UPDATE vacances_voyages SET status = ? WHERE id = ?",
                        (status, existing["id"]),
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
            "status": HISTORY_STATUS_MAP.get(
                str(item.get("status") or "").strip().casefold(),
                {"past": "termine", "current": "en_cours",
                 "upcoming": "planifie", "undated": "idee"}[period],
            ),
            "force_balance": False,
            "funding_total": 0,
            "funding_count": 0,
            "funding_gap": _money(0 - spent),
            "spent_real": spent,
            "spent_source": "historique",
            "status_label": STATUSES[HISTORY_STATUS_MAP.get(
                str(item.get("status") or "").strip().casefold(),
                {"past": "termine", "current": "en_cours",
                 "upcoming": "planifie", "undated": "idee"}[period],
            )],
            "archived": False, "archived_at": "",
            "agency": "", "company": "", "departure_airport": "",
            "arrival_airport": "", "booking_reference": "", "comments": "",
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
            all_trips = [_voyage_payload(db, row, history) for row in rows]
            trips = [trip for trip in all_trips if not trip["archived"]]
            archived_trips = [trip for trip in all_trips if trip["archived"]]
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
                trip["core_trip_id"]
                for trip in trips + archived_trips if trip["core_trip_id"]
            }
            return jsonify({
                "trips": trips,
                "archived_trips": archived_trips,
                "summary": _summary(trips),
                "archived_summary": _summary(archived_trips),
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
        try:
            fields = _trip_fields(data)
        except (TypeError, ValueError) as exc:
            return jsonify(error=str(exc) or "Le voyage n'est pas valide."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            try:
                core_trip_id = _validate_core_trip(db, data.get("core_trip_id"))
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            if core_trip_id is None and context.create_trip_history is not None:
                created = context.create_trip_history(db, {
                    "title": fields["title"],
                    "destination": fields["destination"],
                    "start_date": fields["start_date"],
                    "end_date": fields["end_date"],
                    "participants": fields["participants"],
                    "budget": fields["budget"],
                    "notes": fields["notes"],
                })
                core_trip_id = int(created["id"])
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO vacances_voyages(household_id, {', '.join(columns)}, core_trip_id) "
                f"VALUES(?, {', '.join('?' for _ in columns)}, ?)",
                (context.household_id(), *[fields[c] for c in columns], core_trip_id),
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
                SELECT d.id AS link_id, d.etape_id, t.id AS transaction_id, t.date, t.label,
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
            # Pas de double comptage avec les autres modules.
            for table in ("loisirs_depenses", "projets_depenses", "protection_depenses", "sante_depenses", "fiscal_depenses"):
                try:
                    linked_ids.update(
                        item["transaction_id"]
                        for item in db.execute(
                            f"SELECT transaction_id FROM {table}").fetchall()
                    )
                except Exception:
                    pass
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
            financements = []
            for item in db.execute(
                "SELECT * FROM vacances_financements "
                "WHERE voyage_id = ? AND household_id = ? ORDER BY id",
                (voyage_id, context.household_id()),
            ).fetchall():
                entry = dict(item)
                entry["source_label"] = FUNDING_TYPES.get(
                    entry["source_type"], entry["source_type"])
                entry["amount"] = _money(entry["amount"])
                financements.append(entry)
            etapes = []
            for item in db.execute(
                "SELECT e.*, COALESCE(SUM(ABS(t.amount)), 0) AS spent, "
                "COUNT(t.id) AS expenses_count FROM vacances_etapes e "
                "LEFT JOIN vacances_depenses d ON d.etape_id = e.id "
                "LEFT JOIN transactions t ON t.id = d.transaction_id "
                "WHERE e.voyage_id = ? AND e.household_id = ? "
                "GROUP BY e.id ORDER BY e.position, e.start_date, e.id",
                (voyage_id, context.household_id()),
            ).fetchall():
                entry = dict(item)
                entry["budget"] = _money(entry["budget"])
                entry["spent"] = _money(entry["spent"])
                entry["remaining"] = _money(entry["budget"] - entry["spent"])
                etapes.append(entry)
            souvenirs = [dict(item) for item in db.execute(
                "SELECT * FROM vacances_souvenirs "
                "WHERE voyage_id = ? AND household_id = ? ORDER BY id",
                (voyage_id, context.household_id()),
            ).fetchall()]
            return jsonify({
                "trip": trip,
                "expenses": [dict(item) for item in expenses],
                "candidates": candidates,
                "financements": financements,
                "funding_types": FUNDING_TYPES,
                "statuses": STATUSES,
                "etapes": etapes,
                "souvenirs": souvenirs,
                "accounts": context.list_accounts(db),
                "funding_candidates": context.list_transactions(db),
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
            for table, label in (("loisirs_depenses", "une activité"),
                                 ("projets_depenses", "un projet"),
                                 ("protection_depenses", "une police Protection"),
                                 ("sante_depenses", "une entrée Santé"),
                                 ("fiscal_depenses", "un dossier Fiscal")):
                try:
                    elsewhere = db.execute(
                        f"SELECT 1 FROM {table} WHERE transaction_id = ?",
                        (transaction_id,),
                    ).fetchone()
                except Exception:
                    elsewhere = None
                if elsewhere is not None:
                    return jsonify(
                        error=f"Cette opération est déjà rattachée à {label}."
                    ), 409
            try:
                etape_id = _optional_id(data.get("etape_id"), "Choisissez une étape valide.")
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            if etape_id is not None and db.execute(
                "SELECT id FROM vacances_etapes WHERE id = ? AND voyage_id = ? AND household_id = ?",
                (etape_id, voyage_id, context.household_id()),
            ).fetchone() is None:
                return jsonify(error="Étape introuvable pour ce voyage."), 404
            db.execute(
                "INSERT INTO vacances_depenses(household_id, voyage_id, transaction_id, etape_id) "
                "VALUES(?, ?, ?, ?)",
                (context.household_id(), voyage_id, transaction_id, etape_id),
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


    @blueprint.put("/api/modules/vacances/trips/<int:voyage_id>")
    def update_voyage(voyage_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_voyage(db, voyage_id)
            if current is None:
                return jsonify(error="Voyage introuvable."), 404
            try:
                fields = _trip_fields(data, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE vacances_voyages SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND household_id = ?",
                (*fields.values(), voyage_id, context.household_id()),
            )
            return jsonify({"trip": _voyage_payload(db, _get_voyage(db, voyage_id))})

    @blueprint.patch("/api/modules/vacances/trips/<int:voyage_id>")
    def patch_voyage(voyage_id):
        """Changement rapide : statut, équilibre forcé, archivage."""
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
            current = _get_voyage(db, voyage_id)
            if current is None:
                return jsonify(error="Voyage introuvable."), 404
            try:
                fields = _trip_fields(allowed, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            archived_at = str(current["archived_at"] or "") \
                if "archived_at" in current.keys() else ""
            if "archived" in allowed:
                want_archived = allowed["archived"] in (1, True, "1", "true", "on")
                archived_at = (
                    archived_at or datetime.now().isoformat(timespec="seconds")
                    if want_archived else ""
                )
            db.execute(
                "UPDATE vacances_voyages SET status = ?, force_balance = ?, "
                "archived_at = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND household_id = ?",
                (fields["status"], fields["force_balance"], archived_at,
                 voyage_id, context.household_id()),
            )
            return jsonify({"trip": _voyage_payload(db, _get_voyage(db, voyage_id))})

    @blueprint.delete("/api/modules/vacances/trips/<int:voyage_id>")
    def delete_voyage(voyage_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_voyage(db, voyage_id) is None:
                return jsonify(error="Voyage introuvable."), 404
            household = context.household_id()
            for table in ("vacances_depenses", "vacances_financements",
                          "vacances_souvenirs", "vacances_etapes"):
                db.execute(
                    f"DELETE FROM {table} WHERE voyage_id = ? AND household_id = ?",
                    (voyage_id, household),
                )
            db.execute(
                "DELETE FROM vacances_voyages WHERE id = ? AND household_id = ?",
                (voyage_id, household),
            )
            return jsonify({"deleted": True})

    @blueprint.put("/api/modules/vacances/trips/<int:voyage_id>/expenses/<int:link_id>")
    def assign_expense_etape(voyage_id, link_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_voyage(db, voyage_id) is None:
                return jsonify(error="Voyage introuvable."), 404
            try:
                etape_id = _optional_id(data.get("etape_id"), "Choisissez une étape valide.")
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            if etape_id is not None and db.execute(
                "SELECT id FROM vacances_etapes WHERE id = ? AND voyage_id = ? AND household_id = ?",
                (etape_id, voyage_id, context.household_id()),
            ).fetchone() is None:
                return jsonify(error="Étape introuvable pour ce voyage."), 404
            cursor = db.execute(
                "UPDATE vacances_depenses SET etape_id = ? "
                "WHERE id = ? AND voyage_id = ? AND household_id = ?",
                (etape_id, link_id, voyage_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Rattachement introuvable."), 404
            return jsonify({"trip": _voyage_payload(db, _get_voyage(db, voyage_id))})

    def _child(db, table, voyage_id, child_id):
        return db.execute(
            f"SELECT * FROM {table} WHERE id = ? AND voyage_id = ? AND household_id = ?",
            (child_id, voyage_id, context.household_id()),
        ).fetchone()

    @blueprint.post("/api/modules/vacances/trips/<int:voyage_id>/financements")
    def create_financement(voyage_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_voyage(db, voyage_id) is None:
                return jsonify(error="Voyage introuvable."), 404
            try:
                fields = _funding_fields(db, data)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO vacances_financements(household_id, voyage_id, {', '.join(columns)}) "
                f"VALUES(?, ?, {', '.join('?' for _ in columns)})",
                (context.household_id(), voyage_id, *fields.values()),
            )
            return jsonify({"id": cursor.lastrowid,
                            "trip": _voyage_payload(db, _get_voyage(db, voyage_id))}), 201

    @blueprint.put("/api/modules/vacances/trips/<int:voyage_id>/financements/<int:child_id>")
    def update_financement(voyage_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "vacances_financements", voyage_id, child_id)
            if current is None:
                return jsonify(error="Financement introuvable."), 404
            try:
                fields = _funding_fields(db, data, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE vacances_financements SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND voyage_id = ? AND household_id = ?",
                (*fields.values(), child_id, voyage_id, context.household_id()),
            )
            return jsonify({"trip": _voyage_payload(db, _get_voyage(db, voyage_id))})

    @blueprint.delete("/api/modules/vacances/trips/<int:voyage_id>/financements/<int:child_id>")
    def delete_financement(voyage_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM vacances_financements WHERE id = ? AND voyage_id = ? AND household_id = ?",
                (child_id, voyage_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Financement introuvable."), 404
            return jsonify({"trip": _voyage_payload(db, _get_voyage(db, voyage_id))})

    @blueprint.post("/api/modules/vacances/trips/<int:voyage_id>/etapes")
    def create_etape(voyage_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_voyage(db, voyage_id) is None:
                return jsonify(error="Voyage introuvable."), 404
            try:
                fields = _etape_fields(data)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            position = db.execute(
                "SELECT COALESCE(MAX(position), 0) + 1 AS next FROM vacances_etapes "
                "WHERE voyage_id = ? AND household_id = ?",
                (voyage_id, context.household_id()),
            ).fetchone()["next"]
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO vacances_etapes(household_id, voyage_id, {', '.join(columns)}, position) "
                f"VALUES(?, ?, {', '.join('?' for _ in columns)}, ?)",
                (context.household_id(), voyage_id, *fields.values(), position),
            )
            return jsonify({"id": cursor.lastrowid,
                            "trip": _voyage_payload(db, _get_voyage(db, voyage_id))}), 201

    @blueprint.put("/api/modules/vacances/trips/<int:voyage_id>/etapes/<int:child_id>")
    def update_etape(voyage_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "vacances_etapes", voyage_id, child_id)
            if current is None:
                return jsonify(error="Étape introuvable."), 404
            try:
                fields = _etape_fields(data, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE vacances_etapes SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND voyage_id = ? AND household_id = ?",
                (*fields.values(), child_id, voyage_id, context.household_id()),
            )
            return jsonify({"trip": _voyage_payload(db, _get_voyage(db, voyage_id))})

    @blueprint.delete("/api/modules/vacances/trips/<int:voyage_id>/etapes/<int:child_id>")
    def delete_etape(voyage_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _child(db, "vacances_etapes", voyage_id, child_id) is None:
                return jsonify(error="Étape introuvable."), 404
            # Les dépenses restent rattachées au voyage, sans étape.
            db.execute(
                "UPDATE vacances_depenses SET etape_id = NULL "
                "WHERE etape_id = ? AND voyage_id = ? AND household_id = ?",
                (child_id, voyage_id, context.household_id()),
            )
            db.execute(
                "DELETE FROM vacances_etapes WHERE id = ? AND voyage_id = ? AND household_id = ?",
                (child_id, voyage_id, context.household_id()),
            )
            return jsonify({"trip": _voyage_payload(db, _get_voyage(db, voyage_id))})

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

    @blueprint.post("/api/modules/vacances/trips/<int:voyage_id>/souvenirs")
    def create_souvenir(voyage_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_voyage(db, voyage_id) is None:
                return jsonify(error="Voyage introuvable."), 404
            try:
                fields = _souvenir_fields(data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            cursor = db.execute(
                "INSERT INTO vacances_souvenirs(household_id, voyage_id, label, reference) "
                "VALUES(?, ?, ?, ?)",
                (context.household_id(), voyage_id, fields["label"], fields["reference"]),
            )
            return jsonify({"id": cursor.lastrowid,
                            "trip": _voyage_payload(db, _get_voyage(db, voyage_id))}), 201

    @blueprint.put("/api/modules/vacances/trips/<int:voyage_id>/souvenirs/<int:child_id>")
    def update_souvenir(voyage_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "vacances_souvenirs", voyage_id, child_id)
            if current is None:
                return jsonify(error="Souvenir introuvable."), 404
            try:
                fields = _souvenir_fields(data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            db.execute(
                "UPDATE vacances_souvenirs SET label = ?, reference = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND voyage_id = ? AND household_id = ?",
                (fields["label"], fields["reference"], child_id, voyage_id,
                 context.household_id()),
            )
            return jsonify({"trip": _voyage_payload(db, _get_voyage(db, voyage_id))})

    @blueprint.delete("/api/modules/vacances/trips/<int:voyage_id>/souvenirs/<int:child_id>")
    def delete_souvenir(voyage_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM vacances_souvenirs WHERE id = ? AND voyage_id = ? AND household_id = ?",
                (child_id, voyage_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Souvenir introuvable."), 404
            return jsonify({"trip": _voyage_payload(db, _get_voyage(db, voyage_id))})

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
                "AND archived_at = '' "
                "AND (end_date = '' OR end_date >= ?) "
                "ORDER BY CASE WHEN start_date = '' THEN 1 ELSE 0 END, start_date, id",
                (context.household_id(), today),
            ).fetchone()
            rows = db.execute(
                "SELECT * FROM vacances_voyages WHERE household_id = ? "
                "AND archived_at = ''",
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
