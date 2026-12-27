"""Routes de l'option Santé intégrée au shell.

Fragment + API JSON, praticiens et ligne du temps médicale repris
idempotemment via le service lecture seule du cœur, aucune écriture
directe dans les tables du cœur.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template, request

MODULE_ID = "sante"
SPECIALTIES = [
    "Médecin traitant", "Médecin généraliste", "Spécialiste", "Pédiatre", "Gynécologue",
    "Kinésithérapeute", "Dentiste", "Ophtalmologue", "Dermatologue", "ORL", "Psychologue",
    "Diététicien", "Infirmier", "Ostéopathe", "Autre",
]
KINDS = [
    "Pathologie", "Maladie", "Traitement", "Hospitalisation", "Chirurgie", "Vaccination",
    "Allergie", "Suivi", "Autre",
]
STATUSES = ["En cours", "Terminé"]
LINK_TABLES = (
    "sante_depenses", "fiscal_depenses", "protection_depenses", "vacances_depenses",
    "loisirs_depenses", "projets_depenses",
)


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


def _money(value):
    return round(float(value or 0), 2)


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "sante", __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/sante/static",
    )

    def _guard(db):
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="L'option Santé n'est pas activée pour ce foyer. "
                  "Activez-la dans Paramètres > Plugins.",
            module_disabled=True,
        ), 403

    def _history(db):
        try:
            history = context.list_sante_history(db) or {}
        except Exception:
            history = {}
        return {
            "section_enabled": bool(history.get("section_enabled")),
            "practitioners": history.get("practitioners") or [],
            "records": history.get("records") or [],
        }

    def _members(db):
        try:
            return context.list_members(db) or []
        except Exception:
            return []

    def _optional_id(value, label):
        if value in (None, "", 0, "0"):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ValueError(label)

    def _practitioner_payload(row, records=None):
        item = dict(row)
        item["archived"] = bool(item.get("archived_at"))
        item["virtual"] = bool(item.get("virtual"))
        if records is not None:
            item["records_total"] = sum(
                1 for record in records if record.get("praticien_id") == item["id"]
            )
        return item

    def _record_payload(db, row, practitioners=None):
        item = dict(row)
        if practitioners is None:
            practitioners = {
                row["id"]: dict(row) for row in db.execute(
                    "SELECT * FROM sante_praticiens WHERE household_id = ?",
                    (context.household_id(),),
                ).fetchall()
            }
        practitioner = practitioners.get(item.get("praticien_id")) or {}
        item["practitioner_name"] = practitioner.get("name") or item.get("practitioner_name") or ""
        item["practitioner_specialty"] = (
            practitioner.get("specialty") or item.get("practitioner_specialty") or ""
        )
        item["member_label"] = item.get("member_name") or "Membre"
        item["is_active"] = item.get("status") == "En cours"
        item["archived"] = bool(item.get("archived_at"))
        item["virtual"] = bool(item.get("virtual"))
        review = str(item.get("next_review_date") or "")
        item["review_soon"] = bool(
            review and item["is_active"]
            and 0 <= (date.fromisoformat(review) - date.today()).days <= 60
        )
        if item["virtual"]:
            item["expenses_count"] = 0
            item["expenses_total"] = 0
        else:
            spent = db.execute(
                "SELECT COUNT(*) AS total, COALESCE(SUM(ABS(t.amount)), 0) AS amount "
                "FROM sante_depenses d JOIN transactions t ON t.id = d.transaction_id "
                "WHERE d.entree_id = ? AND d.household_id = ?",
                (item["id"], context.household_id()),
            ).fetchone()
            item["expenses_count"] = int(spent["total"] or 0)
            item["expenses_total"] = _money(spent["amount"])
        return item

    def _deleted(db, kind):
        return {
            int(row["core_id"]) for row in db.execute(
                "SELECT core_id FROM sante_suppressions WHERE household_id = ? AND kind = ?",
                (context.household_id(), kind),
            ).fetchall()
        }

    def _sync_history(db):
        history = _history(db)
        if context.demo_mode():
            return history
        household = context.household_id()
        deleted_practitioners = _deleted(db, "practitioner")
        deleted_records = _deleted(db, "record")
        practitioners = db.execute(
            "SELECT * FROM sante_praticiens WHERE household_id = ?", (household,)
        ).fetchall()
        by_core = {
            int(r["core_practitioner_id"]): r
            for r in practitioners if r["core_practitioner_id"]
        }
        unlinked = [r for r in practitioners if not r["core_practitioner_id"]]

        def norm(value):
            return " ".join(str(value or "").strip().casefold().split())

        for item in history["practitioners"]:
            core_id = int(item["id"])
            if core_id in by_core or core_id in deleted_practitioners:
                continue
            match = next(
                (r for r in unlinked
                 if norm(r["name"]) == norm(item.get("name"))
                 and norm(r["specialty"]) == norm(item.get("specialty"))),
                None,
            )
            if match is not None:
                db.execute(
                    "UPDATE sante_praticiens SET core_practitioner_id = ?, "
                    "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (core_id, match["id"]),
                )
                unlinked.remove(match)
                by_core[core_id] = match
                continue
            cursor = db.execute(
                "INSERT INTO sante_praticiens(household_id, name, specialty, practice, "
                "phone, email, address, notes, core_practitioner_id) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (household, item.get("name") or "Praticien",
                 item.get("specialty") or "Médecin généraliste", item.get("practice") or "",
                 item.get("phone") or "", item.get("email") or "", item.get("address") or "",
                 item.get("notes") or "", core_id),
            )
            by_core[core_id] = db.execute(
                "SELECT * FROM sante_praticiens WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()

        def module_practitioner(core_id):
            row = by_core.get(int(core_id)) if core_id else None
            return int(row["id"]) if row is not None else None

        records = db.execute(
            "SELECT * FROM sante_entrees WHERE household_id = ?", (household,)
        ).fetchall()
        known = {int(r["core_record_id"]) for r in records if r["core_record_id"]}
        unlinked_records = [r for r in records if not r["core_record_id"]]
        for item in history["records"]:
            core_id = int(item["id"])
            if core_id in known or core_id in deleted_records:
                continue
            match = next(
                (r for r in unlinked_records
                 if r["member_id"] == item.get("member_id")
                 and norm(r["title"]) == norm(item.get("title"))
                 and r["start_date"] == (item.get("start_date") or "")),
                None,
            )
            if match is not None:
                db.execute(
                    "UPDATE sante_entrees SET core_record_id = ?, "
                    "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (core_id, match["id"]),
                )
                unlinked_records.remove(match)
                continue
            db.execute(
                "INSERT INTO sante_entrees(household_id, member_id, member_name, kind, "
                "title, start_date, end_date, status, praticien_id, diagnosis, treatment, "
                "notes, core_record_id) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (household, item.get("member_id"), item.get("member_name") or "",
                 item.get("kind") or "Pathologie", item.get("title") or "Entrée médicale",
                 item.get("start_date") or "", item.get("end_date") or "",
                 item.get("status") or "En cours",
                 module_practitioner(item.get("practitioner_id")),
                 item.get("diagnosis") or "", item.get("treatment") or "",
                 item.get("notes") or "", core_id),
            )
        return history

    def _virtual_practitioner(item):
        return _practitioner_payload({
            **item, "id": -int(item["id"]),
            "core_practitioner_id": int(item["id"]),
            "archived_at": "", "virtual": True,
        })

    def _virtual_record(item):
        return _record_payload(None, {
            **item, "id": -int(item["id"]), "core_record_id": int(item["id"]),
            "praticien_id": -int(item["practitioner_id"]) if item.get("practitioner_id") else None,
            "next_review_date": "", "archived_at": "", "virtual": True,
        }, practitioners={})

    def _all(db):
        history = _sync_history(db)
        practitioner_rows = db.execute(
            "SELECT * FROM sante_praticiens WHERE household_id = ? "
            "ORDER BY name COLLATE NOCASE, id", (context.household_id(),)
        ).fetchall()
        practitioners_by_id = {row["id"]: dict(row) for row in practitioner_rows}
        record_rows = db.execute(
            "SELECT * FROM sante_entrees WHERE household_id = ? "
            "ORDER BY CASE WHEN status = 'En cours' THEN 0 ELSE 1 END, start_date DESC, id DESC",
            (context.household_id(),),
        ).fetchall()
        records = [_record_payload(db, row, practitioners_by_id) for row in record_rows]
        practitioners = [_practitioner_payload(row, records) for row in practitioner_rows]
        if context.demo_mode():
            linked_practitioners = {
                p["core_practitioner_id"] for p in practitioners if p.get("core_practitioner_id")
            }
            practitioners.extend(
                _virtual_practitioner(item) for item in history["practitioners"]
                if int(item["id"]) not in linked_practitioners
            )
            linked_records = {r["core_record_id"] for r in records if r.get("core_record_id")}
            records.extend(
                _virtual_record(item) for item in history["records"]
                if int(item["id"]) not in linked_records
            )
            for practitioner in practitioners:
                practitioner["records_total"] = sum(
                    1 for record in records
                    if record.get("praticien_id") == practitioner["id"]
                )
        return history, practitioners, records

    def _summary(practitioners, records):
        current = [r for r in records if not r["archived"]]
        active = [r for r in current if r["status"] == "En cours"]
        reviews = sorted(
            (r for r in active if r.get("next_review_date")),
            key=lambda r: r["next_review_date"],
        )
        finished = len([r for r in current if r["status"] == "Terminé"])
        review_soon = len([r for r in active if r["review_soon"]])
        return {
            "records": len(current), "current_records": len(current),
            "active": len(active), "active_records": len(active),
            "finished": finished, "finished_records": finished,
            "practitioners": len([p for p in practitioners if not p["archived"]]),
            "members": len({r["member_id"] for r in current if r.get("member_id")}),
            "expenses_total": _money(sum(r["expenses_total"] for r in current)),
            "review_soon": review_soon, "review_soon_count": review_soon,
            "next_reviews": [
                {"id": r["id"], "title": r["title"], "date": r["next_review_date"],
                 "next_review_date": r["next_review_date"],
                 "member_label": r["member_label"]}
                for r in reviews[:5]
            ],
        }

    def _get_practitioner(db, practitioner_id):
        return db.execute(
            "SELECT * FROM sante_praticiens WHERE id = ? AND household_id = ?",
            (practitioner_id, context.household_id()),
        ).fetchone()

    def _get_record(db, record_id):
        return db.execute(
            "SELECT * FROM sante_entrees WHERE id = ? AND household_id = ?",
            (record_id, context.household_id()),
        ).fetchone()

    def _practitioner_fields(data, current=None):
        current = dict(current) if current is not None else {}
        pick = lambda key, default="": data[key] if key in data else current.get(key, default)
        name = context.clean_text(pick("name"), 120)
        if not name:
            raise ValueError("Indiquez le nom du praticien ou du cabinet.")
        specialty = context.clean_text(pick("specialty", "Médecin généraliste"), 60) or "Médecin généraliste"
        if specialty not in SPECIALTIES:
            raise ValueError("Choisissez une spécialité parmi la liste proposée.")
        email = context.clean_text(pick("email"), 120)
        if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            raise ValueError("L'adresse e-mail du praticien n'est pas valide.")
        return {
            "name": name, "specialty": specialty,
            "practice": context.clean_text(pick("practice"), 160),
            "phone": context.clean_text(pick("phone"), 40), "email": email,
            "address": context.clean_text(pick("address"), 240),
            "notes": context.clean_text(pick("notes"), 1000),
        }

    def _record_fields(db, data, current=None):
        current = dict(current) if current is not None else {}
        pick = lambda key, default="": data[key] if key in data else current.get(key, default)
        member_id = _optional_id(pick("member_id"), "Choisissez un membre valide.")
        if member_id is None:
            raise ValueError("Choisissez le membre concerné par cette entrée médicale.")
        members = {int(m["id"]): m for m in _members(db)}
        if member_id not in members:
            raise ValueError("Ce membre est introuvable.")
        kind = context.clean_text(pick("kind", "Pathologie"), 40) or "Pathologie"
        if kind not in KINDS:
            raise ValueError("Choisissez un type d'entrée médicale valide.")
        title = context.clean_text(pick("title"), 160)
        if not title:
            raise ValueError("Indiquez l'intitulé (pathologie, maladie, traitement, examen…).")
        start_date = _parse_date(pick("start_date"), "La date de début")
        end_date = _parse_date(pick("end_date"), "La date de fin")
        next_review_date = _parse_date(pick("next_review_date"), "La date du prochain suivi")
        if end_date and not start_date:
            raise ValueError("Indiquez la date de début avant la date de fin.")
        if start_date and end_date and end_date < start_date:
            raise ValueError("La date de fin ne peut pas précéder la date de début.")
        status = context.clean_text(pick("status", "En cours"), 20) or "En cours"
        if status not in STATUSES:
            raise ValueError("Choisissez le statut du suivi (en cours ou terminé).")
        praticien_id = _optional_id(pick("praticien_id"), "Choisissez un praticien valide.")
        if praticien_id is not None and _get_practitioner(db, praticien_id) is None:
            raise ValueError("Ce praticien est introuvable.")
        return {
            "member_id": member_id,
            "member_name": members[member_id].get("name") or "",
            "kind": kind, "title": title, "start_date": start_date,
            "end_date": end_date, "next_review_date": next_review_date,
            "status": status, "praticien_id": praticien_id,
            "diagnosis": context.clean_text(pick("diagnosis"), 2000),
            "treatment": context.clean_text(pick("treatment"), 2000),
            "notes": context.clean_text(pick("notes"), 1600),
        }

    def _linked_transaction_ids(db):
        ids = set()
        for table in LINK_TABLES:
            try:
                ids.update(
                    row["transaction_id"] for row in db.execute(
                        f"SELECT transaction_id FROM {table}"
                    ).fetchall()
                )
            except Exception:
                pass
        return ids

    def _tombstone(db, kind, core_id):
        if core_id:
            db.execute(
                "INSERT OR IGNORE INTO sante_suppressions(household_id, kind, core_id) "
                "VALUES(?, ?, ?)", (context.household_id(), kind, int(core_id)),
            )

    @blueprint.get("/api/modules/sante/view")
    def sante_fragment():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template("sante/fragment.html", demo_mode=context.demo_mode())

    @blueprint.get("/sante")
    def sante_page():
        return redirect("/#module/sante", code=302)

    @blueprint.get("/sante/<int:record_id>")
    def sante_detail_page(record_id):
        return redirect(f"/#module/sante/record/{record_id}", code=302)

    @blueprint.get("/api/modules/sante")
    @blueprint.get("/api/modules/sante/records")
    def list_sante():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            history, practitioners, records = _all(db)
            return jsonify({
                "practitioners": [p for p in practitioners if not p["archived"]],
                "archived_practitioners": [p for p in practitioners if p["archived"]],
                "records": [r for r in records if not r["archived"]],
                "archived_records": [r for r in records if r["archived"]],
                "summary": _summary(practitioners, records),
                "members": _members(db),
                "specialties": SPECIALTIES,
                "kinds": KINDS, "record_kinds": KINDS,
                "statuses": STATUSES,
                "history": {
                    "section_enabled": history["section_enabled"],
                    "practitioners": len(history["practitioners"]),
                    "records": len(history["records"]),
                },
            })

    @blueprint.post("/api/modules/sante/practitioners")
    def create_practitioner():
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            try:
                fields = _practitioner_fields(data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            core_id = None
            if context.create_sante_history is not None:
                core_id = int(context.create_sante_history(db, "practitioner", fields)["id"])
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO sante_praticiens(household_id, {', '.join(columns)}, core_practitioner_id) "
                f"VALUES(?, {', '.join('?' for _ in columns)}, ?)",
                (context.household_id(), *fields.values(), core_id),
            )
            return jsonify({
                "practitioner": _practitioner_payload(_get_practitioner(db, cursor.lastrowid))
            }), 201

    @blueprint.put("/api/modules/sante/practitioners/<int:practitioner_id>")
    def update_practitioner(practitioner_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_practitioner(db, practitioner_id)
            if current is None:
                return jsonify(error="Praticien introuvable."), 404
            try:
                fields = _practitioner_fields(data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE sante_praticiens SET {assignments}, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND household_id = ?",
                (*fields.values(), practitioner_id, context.household_id()),
            )
            return jsonify({
                "practitioner": _practitioner_payload(_get_practitioner(db, practitioner_id))
            })

    @blueprint.patch("/api/modules/sante/practitioners/<int:practitioner_id>")
    def patch_practitioner(practitioner_id):
        data = request.get_json(silent=True) or {}
        if "archived" not in data:
            return jsonify(error="Rien à modifier."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_practitioner(db, practitioner_id)
            if current is None:
                return jsonify(error="Praticien introuvable."), 404
            archived_at = (
                str(current["archived_at"] or "") or datetime.now().isoformat(timespec="seconds")
                if data["archived"] in (1, True, "1", "true", "on") else ""
            )
            db.execute(
                "UPDATE sante_praticiens SET archived_at = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND household_id = ?",
                (archived_at, practitioner_id, context.household_id()),
            )
            return jsonify({
                "practitioner": _practitioner_payload(_get_practitioner(db, practitioner_id))
            })

    @blueprint.delete("/api/modules/sante/practitioners/<int:practitioner_id>")
    def delete_practitioner(practitioner_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_practitioner(db, practitioner_id)
            if current is None:
                return jsonify(error="Praticien introuvable."), 404
            db.execute(
                "UPDATE sante_entrees SET praticien_id = NULL WHERE praticien_id = ?",
                (practitioner_id,),
            )
            _tombstone(db, "practitioner", current["core_practitioner_id"])
            db.execute(
                "DELETE FROM sante_praticiens WHERE id = ? AND household_id = ?",
                (practitioner_id, context.household_id()),
            )
            return jsonify({"deleted": True})

    @blueprint.post("/api/modules/sante/records")
    def create_record():
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            _sync_history(db)
            try:
                fields = _record_fields(db, data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            core_id = None
            if context.create_sante_history is not None:
                practitioner = (
                    _get_practitioner(db, fields["praticien_id"])
                    if fields["praticien_id"] else None
                )
                core_fields = {
                    **fields,
                    "practitioner_id": (
                        int(practitioner["core_practitioner_id"])
                        if practitioner is not None and practitioner["core_practitioner_id"]
                        else None
                    ),
                }
                core_id = int(context.create_sante_history(db, "record", core_fields)["id"])
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO sante_entrees(household_id, {', '.join(columns)}, core_record_id) "
                f"VALUES(?, {', '.join('?' for _ in columns)}, ?)",
                (context.household_id(), *fields.values(), core_id),
            )
            return jsonify({"record": _record_payload(db, _get_record(db, cursor.lastrowid))}), 201

    @blueprint.get("/api/modules/sante/records/<int(signed=True):record_id>")
    def record_detail(record_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            _sync_history(db)
            if record_id < 0:
                # Fiche virtuelle de démonstration : lecture seule.
                _, practitioners, records = _all(db)
                record = next((r for r in records if r["id"] == record_id), None)
                if record is None:
                    return jsonify(error="Entrée médicale introuvable."), 404
                return jsonify({
                    "record": record, "documents": [], "expenses": [],
                    "candidates": [],
                    "practitioners": [p for p in practitioners if not p["archived"]],
                    "members": _members(db), "specialties": SPECIALTIES,
                    "kinds": KINDS, "record_kinds": KINDS, "record_kinds": KINDS, "statuses": STATUSES,
                })
            row = _get_record(db, record_id)
            if row is None:
                return jsonify(error="Entrée médicale introuvable."), 404
            record = _record_payload(db, row)
            documents = [dict(item) for item in db.execute(
                "SELECT * FROM sante_documents WHERE entree_id = ? AND household_id = ? ORDER BY id",
                (record_id, context.household_id())
            ).fetchall()]
            expenses = [dict(item) for item in db.execute(
                "SELECT d.id AS link_id, t.id AS transaction_id, t.date, t.label, t.origin, "
                "t.member, ABS(t.amount) AS amount FROM sante_depenses d "
                "JOIN transactions t ON t.id = d.transaction_id "
                "WHERE d.entree_id = ? AND d.household_id = ? ORDER BY t.date, t.id",
                (record_id, context.household_id())
            ).fetchall()]
            linked = _linked_transaction_ids(db)
            candidates = [
                item for item in context.list_expense_transactions(db)
                if item["id"] not in linked
            ]
            _, practitioners, _ = _all(db)
            return jsonify({
                "record": record, "documents": documents, "expenses": expenses,
                "candidates": candidates,
                "practitioners": [p for p in practitioners if not p["archived"]],
                "members": _members(db), "specialties": SPECIALTIES,
                "kinds": KINDS, "record_kinds": KINDS, "statuses": STATUSES,
            })

    @blueprint.put("/api/modules/sante/records/<int:record_id>")
    def update_record(record_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_record(db, record_id)
            if current is None:
                return jsonify(error="Entrée médicale introuvable."), 404
            try:
                fields = _record_fields(db, data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE sante_entrees SET {assignments}, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND household_id = ?",
                (*fields.values(), record_id, context.household_id()),
            )
            return jsonify({"record": _record_payload(db, _get_record(db, record_id))})

    @blueprint.patch("/api/modules/sante/records/<int:record_id>")
    def patch_record(record_id):
        data = request.get_json(silent=True) or {}
        allowed = {key: data[key] for key in ("status", "archived") if key in data}
        if not allowed:
            return jsonify(error="Rien à modifier."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_record(db, record_id)
            if current is None:
                return jsonify(error="Entrée médicale introuvable."), 404
            try:
                fields = _record_fields(db, allowed, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            archived_at = str(current["archived_at"] or "")
            if "archived" in allowed:
                archived_at = (
                    archived_at or datetime.now().isoformat(timespec="seconds")
                    if allowed["archived"] in (1, True, "1", "true", "on") else ""
                )
            db.execute(
                "UPDATE sante_entrees SET status = ?, archived_at = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND household_id = ?",
                (fields["status"], archived_at, record_id, context.household_id()),
            )
            return jsonify({"record": _record_payload(db, _get_record(db, record_id))})

    @blueprint.delete("/api/modules/sante/records/<int:record_id>")
    def delete_record(record_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_record(db, record_id)
            if current is None:
                return jsonify(error="Entrée médicale introuvable."), 404
            _tombstone(db, "record", current["core_record_id"])
            for table in ("sante_depenses", "sante_documents"):
                db.execute(
                    f"DELETE FROM {table} WHERE entree_id = ? AND household_id = ?",
                    (record_id, context.household_id()),
                )
            db.execute(
                "DELETE FROM sante_entrees WHERE id = ? AND household_id = ?",
                (record_id, context.household_id()),
            )
            return jsonify({"deleted": True})

    def _document_fields(data, current=None):
        current = dict(current) if current is not None else {}
        pick = lambda key: data[key] if key in data else current.get(key, "")
        label = context.clean_text(pick("label"), 200)
        reference = context.clean_text(pick("reference"), 1000)
        if not label and not reference:
            raise ValueError("Indiquez un libellé ou une référence de document.")
        if re.match(r"^[a-z][a-z0-9+.-]*:", reference, re.I) and not reference.lower().startswith(("http://", "https://")):
            raise ValueError("Le lien document doit commencer par http:// ou https://.")
        return {"label": label or reference, "reference": reference}

    @blueprint.post("/api/modules/sante/records/<int:record_id>/documents")
    def create_document(record_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_record(db, record_id) is None:
                return jsonify(error="Entrée médicale introuvable."), 404
            try:
                fields = _document_fields(data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            cursor = db.execute(
                "INSERT INTO sante_documents(household_id, entree_id, label, reference) "
                "VALUES(?, ?, ?, ?)",
                (context.household_id(), record_id, fields["label"], fields["reference"]),
            )
            return jsonify({"id": cursor.lastrowid}), 201

    @blueprint.put("/api/modules/sante/records/<int:record_id>/documents/<int:child_id>")
    def update_document(record_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = db.execute(
                "SELECT * FROM sante_documents WHERE id = ? AND entree_id = ? AND household_id = ?",
                (child_id, record_id, context.household_id()),
            ).fetchone()
            if current is None:
                return jsonify(error="Document introuvable."), 404
            try:
                fields = _document_fields(data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            db.execute(
                "UPDATE sante_documents SET label = ?, reference = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (fields["label"], fields["reference"], child_id),
            )
            return jsonify({"ok": True})

    @blueprint.delete("/api/modules/sante/records/<int:record_id>/documents/<int:child_id>")
    def delete_document(record_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM sante_documents WHERE id = ? AND entree_id = ? AND household_id = ?",
                (child_id, record_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Document introuvable."), 404
            return jsonify({"deleted": True})

    @blueprint.post("/api/modules/sante/records/<int:record_id>/expenses")
    def link_expense(record_id):
        data = request.get_json(silent=True) or {}
        try:
            transaction_id = int(data.get("transaction_id"))
        except (TypeError, ValueError):
            return jsonify(error="Choisissez une opération à rattacher."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_record(db, record_id) is None:
                return jsonify(error="Entrée médicale introuvable."), 404
            if context.get_expense_transaction(db, transaction_id) is None:
                return jsonify(error="Opération introuvable ou non rattachable."), 404
            if transaction_id in _linked_transaction_ids(db):
                return jsonify(
                    error="Cette opération est déjà rattachée à un dossier d'un module."
                ), 409
            db.execute(
                "INSERT INTO sante_depenses(household_id, entree_id, transaction_id) "
                "VALUES(?, ?, ?)", (context.household_id(), record_id, transaction_id),
            )
            return jsonify({"record": _record_payload(db, _get_record(db, record_id))}), 201

    @blueprint.delete("/api/modules/sante/records/<int:record_id>/expenses/<int:link_id>")
    def unlink_expense(record_id, link_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM sante_depenses WHERE id = ? AND entree_id = ? AND household_id = ?",
                (link_id, record_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Rattachement introuvable."), 404
            return jsonify({"record": _record_payload(db, _get_record(db, record_id))})

    @blueprint.get("/api/modules/sante/summary")
    def sante_summary():
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return jsonify({"enabled": False})
            _, practitioners, records = _all(db)
            summary = _summary(practitioners, records)
            return jsonify({"enabled": True, "summary": summary, **summary})

    return blueprint
