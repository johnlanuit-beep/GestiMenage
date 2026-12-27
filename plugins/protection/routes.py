"""Routes de l'option Protection intégrée au shell.

Fragment + API JSON, données Assurances reprises idempotemment via le
service lecture seule du cœur, aucune écriture directe dans les tables
du cœur. Les primes théoriques et les dépenses rattachées restent deux
lectures distinctes, jamais additionnées.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template, request

MODULE_ID = "protection"
COMPANY_TYPES = ["Assureur", "Courtier", "Agence", "Banque / bancassurance", "Comparateur", "Autre"]
POLICY_TYPES = [
    "Assurance vie", "Assurance décès", "Incendie", "Habitation / Maison",
    "Perte de salaire", "Garantie de revenu", "Assurance groupe",
    "Assurance complémentaire (hospitalisation)", "Voiture / Véhicule",
    "Assistance mobilité", "Assistance juridique", "Protection juridique",
    "Assurance voyage", "Assurance animaux", "Assurance scolaire",
    "Épargne-pension", "Autre",
]
FREQUENCIES = ["Mensuel", "Trimestriel", "Semestriel", "Annuel", "Unique"]
FREQUENCY_MONTHS = {"Mensuel": 1.0, "Trimestriel": 3.0, "Semestriel": 6.0, "Annuel": 12.0, "Unique": 0.0}
STATUSES = ["Active", "Suspendue", "Résiliée", "Échue"]
HISTORY_KINDS = [
    "Souscription", "Avenant", "Renouvellement", "Revalorisation",
    "Changement de bénéficiaire", "Résiliation", "Sinistre", "Autre",
]
LINK_TABLES = (
    "protection_depenses", "sante_depenses", "fiscal_depenses", "vacances_depenses",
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
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        raise ValueError("Le montant n'est pas valide.")


def _next_renewal(item):
    explicit = str(item.get("renewal_date") or "")
    if explicit:
        return explicit
    start = str(item.get("start_date") or "")
    if not start or item.get("status") in ("Résiliée", "Échue"):
        return str(item.get("end_date") or "")
    try:
        start_date = date.fromisoformat(start)
    except ValueError:
        return ""
    today = date.today()
    candidate = start_date.replace(year=today.year)
    if candidate < today:
        candidate = candidate.replace(year=today.year + 1)
    end = str(item.get("end_date") or "")
    if end and candidate.isoformat() > end:
        return end
    return candidate.isoformat()


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "protection", __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/protection/static",
    )

    def _guard(db):
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="L'option Protection n'est pas activée pour ce foyer. "
                  "Activez-la dans Paramètres > Plugins.",
            module_disabled=True,
        ), 403

    def _history(db):
        try:
            history = context.list_protection_history(db) or {}
        except Exception:
            history = {}
        return {
            "section_enabled": bool(history.get("section_enabled")),
            "companies": history.get("companies") or [],
            "policies": history.get("policies") or [],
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

    def _company_payload(row, policies=None):
        item = dict(row)
        item["archived"] = bool(item.get("archived_at"))
        item["virtual"] = bool(item.get("virtual"))
        if policies is not None:
            item["policies_total"] = sum(
                1 for policy in policies
                if item["id"] in (policy.get("compagnie_id"), policy.get("courtier_id"))
            )
        return item

    def _policy_payload(db, row, companies=None):
        item = dict(row)
        if companies is None:
            companies = {
                row["id"]: dict(row) for row in db.execute(
                    "SELECT * FROM protection_compagnies WHERE household_id = ?",
                    (context.household_id(),),
                ).fetchall()
            }
        insurer = companies.get(item.get("compagnie_id")) or {}
        broker = companies.get(item.get("courtier_id")) or {}
        item["insurer_name"] = insurer.get("name") or item.get("insurer_name") or ""
        item["broker_name"] = broker.get("name") or item.get("broker_name") or ""
        item["member_label"] = item.get("member_name") or "Ménage"
        item["premium"] = _money(item.get("premium"))
        months = FREQUENCY_MONTHS.get(item.get("frequency") or "", 0)
        item["monthly_equivalent"] = _money(item["premium"] / months) if months else 0
        item["annual_equivalent"] = _money(item["monthly_equivalent"] * 12)
        item["next_renewal"] = _next_renewal(item)
        item["renewal_soon"] = bool(
            item["next_renewal"] and item.get("status") == "Active"
            and 0 <= (date.fromisoformat(item["next_renewal"]) - date.today()).days <= 60
        )
        item["archived"] = bool(item.get("archived_at"))
        item["virtual"] = bool(item.get("virtual"))
        if item["virtual"]:
            item["expenses_count"] = 0
            item["expenses_total"] = 0
        else:
            spent = db.execute(
                "SELECT COUNT(*) AS total, COALESCE(SUM(ABS(t.amount)), 0) AS amount "
                "FROM protection_depenses d JOIN transactions t ON t.id = d.transaction_id "
                "WHERE d.police_id = ? AND d.household_id = ?",
                (item["id"], context.household_id()),
            ).fetchone()
            item["expenses_count"] = int(spent["total"] or 0)
            item["expenses_total"] = _money(spent["amount"])
        return item

    def _deleted(db, kind):
        return {
            int(row["core_id"]) for row in db.execute(
                "SELECT core_id FROM protection_suppressions "
                "WHERE household_id = ? AND kind = ?",
                (context.household_id(), kind),
            ).fetchall()
        }

    def _sync_history(db):
        history = _history(db)
        if context.demo_mode():
            return history
        household = context.household_id()
        deleted_companies = _deleted(db, "company")
        deleted_policies = _deleted(db, "policy")
        deleted_history = _deleted(db, "history")
        companies = db.execute(
            "SELECT * FROM protection_compagnies WHERE household_id = ?", (household,)
        ).fetchall()
        by_core_company = {int(r["core_company_id"]): r for r in companies if r["core_company_id"]}
        unlinked_companies = [r for r in companies if not r["core_company_id"]]

        def norm(value):
            return " ".join(str(value or "").strip().casefold().split())

        for item in history["companies"]:
            core_id = int(item["id"])
            if core_id in by_core_company or core_id in deleted_companies:
                continue
            match = next(
                (r for r in unlinked_companies
                 if norm(r["name"]) == norm(item.get("name"))
                 and norm(r["company_type"]) == norm(item.get("company_type"))),
                None,
            )
            if match is not None:
                db.execute(
                    "UPDATE protection_compagnies SET core_company_id = ?, "
                    "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (core_id, match["id"]),
                )
                unlinked_companies.remove(match)
                by_core_company[core_id] = match
                continue
            cursor = db.execute(
                "INSERT INTO protection_compagnies(household_id, name, company_type, "
                "contact_name, phone, email, address, website, notes, core_company_id) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (household, item.get("name") or "Compagnie", item.get("company_type") or "Assureur",
                 item.get("contact_name") or "", item.get("phone") or "", item.get("email") or "",
                 item.get("address") or "", item.get("website") or "", item.get("notes") or "", core_id),
            )
            by_core_company[core_id] = db.execute(
                "SELECT * FROM protection_compagnies WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()

        def module_company(core_id):
            row = by_core_company.get(int(core_id)) if core_id else None
            return int(row["id"]) if row is not None else None

        policies = db.execute(
            "SELECT * FROM protection_polices WHERE household_id = ?", (household,)
        ).fetchall()
        by_core_policy = {int(r["core_policy_id"]): r for r in policies if r["core_policy_id"]}
        unlinked_policies = [r for r in policies if not r["core_policy_id"]]
        for item in history["policies"]:
            core_id = int(item["id"])
            if core_id in deleted_policies:
                continue
            row = by_core_policy.get(core_id)
            if row is None:
                match = next(
                    (r for r in unlinked_policies
                     if norm(r["label"]) == norm(item.get("label"))
                     and ((item.get("policy_number") and r["policy_number"] == item["policy_number"])
                          or (item.get("start_date") and r["start_date"] == item["start_date"]))),
                    None,
                )
                if match is not None:
                    db.execute(
                        "UPDATE protection_polices SET core_policy_id = ?, "
                        "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (core_id, match["id"]),
                    )
                    unlinked_policies.remove(match)
                    row = match
                else:
                    cursor = db.execute(
                        "INSERT INTO protection_polices(household_id, label, policy_type, "
                        "policy_number, member_id, member_name, compagnie_id, courtier_id, "
                        "holder_name, start_date, end_date, premium, frequency, payment_day, "
                        "coverage, category, status, notes, core_policy_id) "
                        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (household, item.get("label") or "Police", item.get("policy_type") or "Autre",
                         item.get("policy_number") or "", item.get("member_id"),
                         item.get("member_name") or "", module_company(item.get("insurer_id")),
                         module_company(item.get("broker_id")), item.get("holder_name") or "",
                         item.get("start_date") or "", item.get("end_date") or "",
                         _money(item.get("premium")), item.get("frequency") or "Mensuel",
                         int(item.get("payment_day") or 1), item.get("coverage") or "",
                         item.get("category") or "", item.get("status") or "Active",
                         item.get("notes") or "", core_id),
                    )
                    row = db.execute(
                        "SELECT * FROM protection_polices WHERE id = ?", (cursor.lastrowid,)
                    ).fetchone()
                by_core_policy[core_id] = row
            for entry in item.get("history") or []:
                history_id = int(entry["id"])
                if history_id in deleted_history:
                    continue
                exists = db.execute(
                    "SELECT 1 FROM protection_historique WHERE core_history_id = ?",
                    (history_id,),
                ).fetchone()
                if exists is None:
                    db.execute(
                        "INSERT INTO protection_historique(household_id, police_id, date, "
                        "event, premium, note, core_history_id) VALUES(?, ?, ?, ?, ?, ?, ?)",
                        (household, row["id"], entry.get("date") or "",
                         entry.get("event") or "Avenant", _money(entry.get("premium")),
                         entry.get("note") or "", history_id),
                    )
        return history

    def _virtual_company(item):
        return _company_payload({
            **item, "id": -int(item["id"]), "core_company_id": int(item["id"]),
            "archived_at": "", "virtual": True,
        })

    def _virtual_policy(item):
        return _policy_payload(None, {
            **item, "id": -int(item["id"]), "core_policy_id": int(item["id"]),
            "compagnie_id": -int(item["insurer_id"]) if item.get("insurer_id") else None,
            "courtier_id": -int(item["broker_id"]) if item.get("broker_id") else None,
            "renewal_date": "", "archived_at": "", "virtual": True,
        }, companies={})

    def _all(db):
        history = _sync_history(db)
        company_rows = db.execute(
            "SELECT * FROM protection_compagnies WHERE household_id = ? "
            "ORDER BY name COLLATE NOCASE, id", (context.household_id(),)
        ).fetchall()
        companies_by_id = {row["id"]: dict(row) for row in company_rows}
        policy_rows = db.execute(
            "SELECT * FROM protection_polices WHERE household_id = ? "
            "ORDER BY CASE WHEN status = 'Active' THEN 0 ELSE 1 END, label COLLATE NOCASE, id",
            (context.household_id(),),
        ).fetchall()
        policies = [_policy_payload(db, row, companies_by_id) for row in policy_rows]
        companies = [_company_payload(row, policies) for row in company_rows]
        if context.demo_mode():
            linked_companies = {c["core_company_id"] for c in companies if c.get("core_company_id")}
            companies.extend(
                _virtual_company(item) for item in history["companies"]
                if int(item["id"]) not in linked_companies
            )
            linked_policies = {p["core_policy_id"] for p in policies if p.get("core_policy_id")}
            policies.extend(
                _virtual_policy(item) for item in history["policies"]
                if int(item["id"]) not in linked_policies
            )
            for company in companies:
                company["policies_total"] = sum(
                    1 for policy in policies
                    if company["id"] in (policy.get("compagnie_id"), policy.get("courtier_id"))
                )
        return history, companies, policies

    def _summary(policies, companies):
        current = [p for p in policies if not p["archived"]]
        active = [p for p in current if p["status"] == "Active"]
        renewals = sorted(
            (p for p in active if p["next_renewal"]),
            key=lambda p: p["next_renewal"],
        )
        monthly = _money(sum(p["monthly_equivalent"] for p in active))
        annual = _money(sum(p["annual_equivalent"] for p in active))
        renewal_soon = len([p for p in active if p["renewal_soon"]])
        return {
            "policies": len(current), "current_policies": len(current),
            "active": len(active), "active_policies": len(active),
            "companies": len([c for c in companies if not c["archived"]]),
            "monthly_total": monthly, "monthly_premiums": monthly,
            "annual_total": annual, "annual_premiums": annual,
            "expenses_total": _money(sum(p["expenses_total"] for p in current)),
            "renewal_soon": renewal_soon, "renewal_soon_count": renewal_soon,
            "next_renewals": [
                {"id": p["id"], "label": p["label"], "date": p["next_renewal"],
                 "next_renewal": p["next_renewal"]}
                for p in renewals[:5]
            ],
        }

    def _get_company(db, company_id):
        return db.execute(
            "SELECT * FROM protection_compagnies WHERE id = ? AND household_id = ?",
            (company_id, context.household_id()),
        ).fetchone()

    def _get_policy(db, policy_id):
        return db.execute(
            "SELECT * FROM protection_polices WHERE id = ? AND household_id = ?",
            (policy_id, context.household_id()),
        ).fetchone()

    def _company_fields(data, current=None):
        current = dict(current) if current is not None else {}
        pick = lambda key, default="": data[key] if key in data else current.get(key, default)
        name = context.clean_text(pick("name"), 120)
        if not name:
            raise ValueError("Indiquez le nom de la compagnie, du courtier ou de l'agence.")
        company_type = context.clean_text(pick("company_type", "Assureur"), 40) or "Assureur"
        if company_type not in COMPANY_TYPES:
            raise ValueError("Choisissez le type de société (assureur, courtier, agence…).")
        email = context.clean_text(pick("email"), 120)
        if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            raise ValueError("L'adresse e-mail de la société n'est pas valide.")
        return {
            "name": name, "company_type": company_type,
            "contact_name": context.clean_text(pick("contact_name"), 120),
            "phone": context.clean_text(pick("phone"), 40), "email": email,
            "address": context.clean_text(pick("address"), 240),
            "website": context.clean_text(pick("website"), 200),
            "notes": context.clean_text(pick("notes"), 1000),
        }

    def _policy_fields(db, data, current=None):
        current = dict(current) if current is not None else {}
        pick = lambda key, default="": data[key] if key in data else current.get(key, default)
        label = context.clean_text(pick("label"), 140)
        if not label:
            raise ValueError("Indiquez l'intitulé de la police.")
        policy_type = context.clean_text(pick("policy_type", "Autre"), 60) or "Autre"
        if policy_type not in POLICY_TYPES:
            raise ValueError("Choisissez un type de police dans la liste proposée.")
        frequency = context.clean_text(pick("frequency", "Mensuel"), 20) or "Mensuel"
        if frequency not in FREQUENCIES:
            raise ValueError("Choisissez la fréquence de paiement de la prime.")
        status = context.clean_text(pick("status", "Active"), 20) or "Active"
        if status not in STATUSES:
            raise ValueError("Choisissez un statut valide.")
        start_date = _parse_date(pick("start_date"), "La date de souscription")
        end_date = _parse_date(pick("end_date"), "La date de fin")
        renewal_date = _parse_date(pick("renewal_date"), "La date de renouvellement")
        if start_date and end_date and end_date < start_date:
            raise ValueError("La date de fin ne peut pas précéder la date de début.")
        try:
            payment_day = int(pick("payment_day", 1) or 1)
        except (TypeError, ValueError):
            raise ValueError("Le jour de paiement doit être compris entre 1 et 31.")
        if not 1 <= payment_day <= 31:
            raise ValueError("Le jour de paiement doit être compris entre 1 et 31.")
        premium = _money(pick("premium", 0))
        if not 0 <= premium < 100_000_000:
            raise ValueError("La prime doit être positive.")
        member_id = _optional_id(pick("member_id"), "Choisissez un membre valide.")
        member_name = context.clean_text(pick("member_name"), 120)
        if member_id is not None:
            members = {int(m["id"]): m for m in _members(db)}
            if member_id not in members:
                raise ValueError("Ce membre est introuvable.")
            member_name = members[member_id].get("name") or member_name
        else:
            member_name = ""
        compagnie_id = _optional_id(pick("compagnie_id"), "Choisissez une compagnie valide.")
        courtier_id = _optional_id(pick("courtier_id"), "Choisissez un courtier valide.")
        for company_id in (compagnie_id, courtier_id):
            if company_id is not None and _get_company(db, company_id) is None:
                raise ValueError("Cette société d'assurance est introuvable.")
        return {
            "label": label, "policy_type": policy_type,
            "policy_number": context.clean_text(pick("policy_number"), 80),
            "member_id": member_id, "member_name": member_name,
            "compagnie_id": compagnie_id, "courtier_id": courtier_id,
            "holder_name": context.clean_text(pick("holder_name"), 140),
            "start_date": start_date, "end_date": end_date,
            "renewal_date": renewal_date, "premium": premium,
            "frequency": frequency, "payment_day": payment_day,
            "coverage": context.clean_text(pick("coverage"), 1600),
            "category": context.clean_text(pick("category"), 60),
            "status": status, "notes": context.clean_text(pick("notes"), 1200),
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
                "INSERT OR IGNORE INTO protection_suppressions(household_id, kind, core_id) "
                "VALUES(?, ?, ?)", (context.household_id(), kind, int(core_id)),
            )

    @blueprint.get("/api/modules/protection/view")
    def protection_fragment():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template("protection/fragment.html", demo_mode=context.demo_mode())

    @blueprint.get("/protection")
    @blueprint.get("/assurances")
    def protection_page():
        return redirect("/#module/protection", code=302)

    @blueprint.get("/assurances/<int:policy_id>")
    @blueprint.get("/protection/<int:policy_id>")
    def protection_detail_page(policy_id):
        return redirect(f"/#module/protection/policy/{policy_id}", code=302)

    @blueprint.get("/api/modules/protection")
    @blueprint.get("/api/modules/protection/policies")
    def list_protection():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            history, companies, policies = _all(db)
            return jsonify({
                "companies": [c for c in companies if not c["archived"]],
                "archived_companies": [c for c in companies if c["archived"]],
                "policies": [p for p in policies if not p["archived"]],
                "archived_policies": [p for p in policies if p["archived"]],
                "summary": _summary(policies, companies),
                "members": _members(db),
                "company_types": COMPANY_TYPES,
                "policy_types": POLICY_TYPES,
                "frequencies": FREQUENCIES,
                "statuses": STATUSES,
                "history_kinds": HISTORY_KINDS,
                "history": {
                    "section_enabled": history["section_enabled"],
                    "companies": len(history["companies"]),
                    "policies": len(history["policies"]),
                },
            })

    @blueprint.post("/api/modules/protection/companies")
    def create_company():
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            try:
                fields = _company_fields(data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            core_id = None
            if context.create_protection_history is not None:
                core_id = int(context.create_protection_history(db, "company", fields)["id"])
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO protection_compagnies(household_id, {', '.join(columns)}, core_company_id) "
                f"VALUES(?, {', '.join('?' for _ in columns)}, ?)",
                (context.household_id(), *fields.values(), core_id),
            )
            return jsonify({"company": _company_payload(_get_company(db, cursor.lastrowid))}), 201

    @blueprint.put("/api/modules/protection/companies/<int:company_id>")
    def update_company(company_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_company(db, company_id)
            if current is None:
                return jsonify(error="Société d'assurance introuvable."), 404
            try:
                fields = _company_fields(data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE protection_compagnies SET {assignments}, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND household_id = ?",
                (*fields.values(), company_id, context.household_id()),
            )
            return jsonify({"company": _company_payload(_get_company(db, company_id))})

    @blueprint.patch("/api/modules/protection/companies/<int:company_id>")
    def patch_company(company_id):
        data = request.get_json(silent=True) or {}
        if "archived" not in data:
            return jsonify(error="Rien à modifier."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_company(db, company_id)
            if current is None:
                return jsonify(error="Société d'assurance introuvable."), 404
            archived_at = (
                str(current["archived_at"] or "") or datetime.now().isoformat(timespec="seconds")
                if data["archived"] in (1, True, "1", "true", "on") else ""
            )
            db.execute(
                "UPDATE protection_compagnies SET archived_at = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND household_id = ?",
                (archived_at, company_id, context.household_id()),
            )
            return jsonify({"company": _company_payload(_get_company(db, company_id))})

    @blueprint.delete("/api/modules/protection/companies/<int:company_id>")
    def delete_company(company_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_company(db, company_id)
            if current is None:
                return jsonify(error="Société d'assurance introuvable."), 404
            db.execute(
                "UPDATE protection_polices SET compagnie_id = NULL WHERE compagnie_id = ?",
                (company_id,),
            )
            db.execute(
                "UPDATE protection_polices SET courtier_id = NULL WHERE courtier_id = ?",
                (company_id,),
            )
            _tombstone(db, "company", current["core_company_id"])
            db.execute(
                "DELETE FROM protection_compagnies WHERE id = ? AND household_id = ?",
                (company_id, context.household_id()),
            )
            return jsonify({"deleted": True})

    @blueprint.post("/api/modules/protection/policies")
    def create_policy():
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            _sync_history(db)
            try:
                fields = _policy_fields(db, data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            core_id = None
            if context.create_protection_history is not None:
                def core_company(module_id):
                    row = _get_company(db, module_id) if module_id else None
                    return int(row["core_company_id"]) if row is not None and row["core_company_id"] else None
                core_fields = {
                    **fields,
                    "insurer_id": core_company(fields["compagnie_id"]),
                    "broker_id": core_company(fields["courtier_id"]),
                }
                core_id = int(context.create_protection_history(db, "policy", core_fields)["id"])
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO protection_polices(household_id, {', '.join(columns)}, core_policy_id) "
                f"VALUES(?, {', '.join('?' for _ in columns)}, ?)",
                (context.household_id(), *fields.values(), core_id),
            )
            return jsonify({"policy": _policy_payload(db, _get_policy(db, cursor.lastrowid))}), 201

    @blueprint.get("/api/modules/protection/policies/<int(signed=True):policy_id>")
    def policy_detail(policy_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            _sync_history(db)
            if policy_id < 0:
                # Fiche virtuelle de démonstration : lecture seule.
                _, companies, policies = _all(db)
                policy = next((p for p in policies if p["id"] == policy_id), None)
                if policy is None:
                    return jsonify(error="Police introuvable."), 404
                legacy = next(
                    (item for item in _history(db)["policies"]
                     if int(item["id"]) == -policy_id), {})
                return jsonify({
                    "policy": policy, "history": legacy.get("history") or [],
                    "documents": [], "expenses": [], "candidates": [],
                    "companies": [c for c in companies if not c["archived"]],
                    "members": _members(db), "policy_types": POLICY_TYPES,
                    "frequencies": FREQUENCIES, "statuses": STATUSES,
                    "history_kinds": HISTORY_KINDS,
                })
            row = _get_policy(db, policy_id)
            if row is None:
                return jsonify(error="Police introuvable."), 404
            policy = _policy_payload(db, row)
            history = [dict(item) for item in db.execute(
                "SELECT * FROM protection_historique WHERE police_id = ? AND household_id = ? "
                "ORDER BY date DESC, id DESC", (policy_id, context.household_id())
            ).fetchall()]
            documents = [dict(item) for item in db.execute(
                "SELECT * FROM protection_documents WHERE police_id = ? AND household_id = ? ORDER BY id",
                (policy_id, context.household_id())
            ).fetchall()]
            expenses = [dict(item) for item in db.execute(
                "SELECT d.id AS link_id, t.id AS transaction_id, t.date, t.label, t.origin, "
                "t.member, ABS(t.amount) AS amount FROM protection_depenses d "
                "JOIN transactions t ON t.id = d.transaction_id "
                "WHERE d.police_id = ? AND d.household_id = ? ORDER BY t.date, t.id",
                (policy_id, context.household_id())
            ).fetchall()]
            linked = _linked_transaction_ids(db)
            candidates = [
                item for item in context.list_expense_transactions(db)
                if item["id"] not in linked
            ]
            _, companies, _ = _all(db)
            return jsonify({
                "policy": policy, "history": history, "documents": documents,
                "expenses": expenses, "candidates": candidates,
                "companies": [c for c in companies if not c["archived"]],
                "members": _members(db), "policy_types": POLICY_TYPES,
                "frequencies": FREQUENCIES, "statuses": STATUSES,
                "history_kinds": HISTORY_KINDS,
            })

    @blueprint.put("/api/modules/protection/policies/<int:policy_id>")
    def update_policy(policy_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_policy(db, policy_id)
            if current is None:
                return jsonify(error="Police introuvable."), 404
            try:
                fields = _policy_fields(db, data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE protection_polices SET {assignments}, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND household_id = ?",
                (*fields.values(), policy_id, context.household_id()),
            )
            return jsonify({"policy": _policy_payload(db, _get_policy(db, policy_id))})

    @blueprint.patch("/api/modules/protection/policies/<int:policy_id>")
    def patch_policy(policy_id):
        data = request.get_json(silent=True) or {}
        allowed = {key: data[key] for key in ("status", "archived") if key in data}
        if not allowed:
            return jsonify(error="Rien à modifier."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_policy(db, policy_id)
            if current is None:
                return jsonify(error="Police introuvable."), 404
            try:
                fields = _policy_fields(db, allowed, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            archived_at = str(current["archived_at"] or "")
            if "archived" in allowed:
                archived_at = (
                    archived_at or datetime.now().isoformat(timespec="seconds")
                    if allowed["archived"] in (1, True, "1", "true", "on") else ""
                )
            db.execute(
                "UPDATE protection_polices SET status = ?, archived_at = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND household_id = ?",
                (fields["status"], archived_at, policy_id, context.household_id()),
            )
            return jsonify({"policy": _policy_payload(db, _get_policy(db, policy_id))})

    @blueprint.delete("/api/modules/protection/policies/<int:policy_id>")
    def delete_policy(policy_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_policy(db, policy_id)
            if current is None:
                return jsonify(error="Police introuvable."), 404
            for entry in db.execute(
                "SELECT core_history_id FROM protection_historique WHERE police_id = ?",
                (policy_id,),
            ).fetchall():
                _tombstone(db, "history", entry["core_history_id"])
            _tombstone(db, "policy", current["core_policy_id"])
            for table in ("protection_depenses", "protection_documents", "protection_historique"):
                db.execute(
                    f"DELETE FROM {table} WHERE police_id = ? AND household_id = ?",
                    (policy_id, context.household_id()),
                )
            db.execute(
                "DELETE FROM protection_polices WHERE id = ? AND household_id = ?",
                (policy_id, context.household_id()),
            )
            return jsonify({"deleted": True})

    def _history_fields(data, current=None):
        current = dict(current) if current is not None else {}
        pick = lambda key, default="": data[key] if key in data else current.get(key, default)
        date_value = _parse_date(pick("date"), "La date de l'évènement")
        if not date_value:
            raise ValueError("Indiquez la date de l'évènement du contrat.")
        event = context.clean_text(pick("event", "Avenant"), 40) or "Avenant"
        if event not in HISTORY_KINDS:
            raise ValueError("Choisissez un type d'évènement valide.")
        premium = _money(pick("premium", 0))
        if premium < 0:
            raise ValueError("La prime doit être positive.")
        return {
            "date": date_value, "event": event, "premium": premium,
            "note": context.clean_text(pick("note"), 1200),
        }

    @blueprint.post("/api/modules/protection/policies/<int:policy_id>/history")
    def create_history(policy_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_policy(db, policy_id) is None:
                return jsonify(error="Police introuvable."), 404
            try:
                fields = _history_fields(data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            cursor = db.execute(
                "INSERT INTO protection_historique(household_id, police_id, date, event, premium, note) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (context.household_id(), policy_id, fields["date"], fields["event"],
                 fields["premium"], fields["note"]),
            )
            return jsonify({"id": cursor.lastrowid}), 201

    @blueprint.put("/api/modules/protection/policies/<int:policy_id>/history/<int:child_id>")
    def update_history(policy_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = db.execute(
                "SELECT * FROM protection_historique WHERE id = ? AND police_id = ? AND household_id = ?",
                (child_id, policy_id, context.household_id()),
            ).fetchone()
            if current is None:
                return jsonify(error="Évènement introuvable."), 404
            try:
                fields = _history_fields(data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            db.execute(
                "UPDATE protection_historique SET date = ?, event = ?, premium = ?, note = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (fields["date"], fields["event"], fields["premium"], fields["note"], child_id),
            )
            return jsonify({"ok": True})

    @blueprint.delete("/api/modules/protection/policies/<int:policy_id>/history/<int:child_id>")
    def delete_history(policy_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = db.execute(
                "SELECT * FROM protection_historique WHERE id = ? AND police_id = ? AND household_id = ?",
                (child_id, policy_id, context.household_id()),
            ).fetchone()
            if current is None:
                return jsonify(error="Évènement introuvable."), 404
            _tombstone(db, "history", current["core_history_id"])
            db.execute("DELETE FROM protection_historique WHERE id = ?", (child_id,))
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

    @blueprint.post("/api/modules/protection/policies/<int:policy_id>/documents")
    def create_document(policy_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_policy(db, policy_id) is None:
                return jsonify(error="Police introuvable."), 404
            try:
                fields = _document_fields(data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            cursor = db.execute(
                "INSERT INTO protection_documents(household_id, police_id, label, reference) "
                "VALUES(?, ?, ?, ?)",
                (context.household_id(), policy_id, fields["label"], fields["reference"]),
            )
            return jsonify({"id": cursor.lastrowid}), 201

    @blueprint.put("/api/modules/protection/policies/<int:policy_id>/documents/<int:child_id>")
    def update_document(policy_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = db.execute(
                "SELECT * FROM protection_documents WHERE id = ? AND police_id = ? AND household_id = ?",
                (child_id, policy_id, context.household_id()),
            ).fetchone()
            if current is None:
                return jsonify(error="Document introuvable."), 404
            try:
                fields = _document_fields(data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            db.execute(
                "UPDATE protection_documents SET label = ?, reference = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (fields["label"], fields["reference"], child_id),
            )
            return jsonify({"ok": True})

    @blueprint.delete("/api/modules/protection/policies/<int:policy_id>/documents/<int:child_id>")
    def delete_document(policy_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM protection_documents WHERE id = ? AND police_id = ? AND household_id = ?",
                (child_id, policy_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Document introuvable."), 404
            return jsonify({"deleted": True})

    @blueprint.post("/api/modules/protection/policies/<int:policy_id>/expenses")
    def link_expense(policy_id):
        data = request.get_json(silent=True) or {}
        try:
            transaction_id = int(data.get("transaction_id"))
        except (TypeError, ValueError):
            return jsonify(error="Choisissez une opération à rattacher."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_policy(db, policy_id) is None:
                return jsonify(error="Police introuvable."), 404
            if context.get_expense_transaction(db, transaction_id) is None:
                return jsonify(error="Opération introuvable ou non rattachable."), 404
            if transaction_id in _linked_transaction_ids(db):
                return jsonify(
                    error="Cette opération est déjà rattachée à un dossier d'un module."
                ), 409
            db.execute(
                "INSERT INTO protection_depenses(household_id, police_id, transaction_id) "
                "VALUES(?, ?, ?)", (context.household_id(), policy_id, transaction_id),
            )
            return jsonify({"policy": _policy_payload(db, _get_policy(db, policy_id))}), 201

    @blueprint.delete("/api/modules/protection/policies/<int:policy_id>/expenses/<int:link_id>")
    def unlink_expense(policy_id, link_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM protection_depenses WHERE id = ? AND police_id = ? AND household_id = ?",
                (link_id, policy_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Rattachement introuvable."), 404
            return jsonify({"policy": _policy_payload(db, _get_policy(db, policy_id))})

    @blueprint.get("/api/modules/protection/summary")
    def protection_summary():
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return jsonify({"enabled": False})
            _, companies, policies = _all(db)
            summary = _summary(policies, companies)
            return jsonify({"enabled": True, "summary": summary, **summary})

    return blueprint
