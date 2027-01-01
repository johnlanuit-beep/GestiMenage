"""Routes du plugin Foyer réel intégré au shell (Lot 4).

Fragment + API JSON ; la logique vit dans ``foyer.py`` (noyau).
Aucune écriture directe dans les tables du cœur : les membres et les
animaux sont lus, jamais modifiés ici. Écritures journalisées dans
le journal d'audit du noyau, dans la même transaction. En démo, la
garde globale refuse les écritures et l'écran les désactive
visiblement ; un membre déclaré « lecture seule / enfant / invité »
identifié par son e-mail ne peut pas écrire dans ce module.
"""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template, request

import foyer

MODULE_ID = "foyer"


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "foyer", __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/foyer/static",
    )

    def _guard(db):
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="L'option Foyer réel n'est pas activée pour ce foyer. "
                  "Activez-la dans Paramètres > Plugins.",
            module_disabled=True,
        ), 403

    def _write_guard(db, roles_endpoint=False):
        blocked = _guard(db)
        if blocked:
            return blocked
        if context.demo_mode():
            return jsonify(
                error="Mode démo — lecture seule : aucune modification "
                      "n'est enregistrée.",
                demo_readonly=True), 403
        # Le gestionnaire du compte garde la main sur les rôles
        # eux-mêmes : jamais de verrouillage dehors.
        if roles_endpoint:
            return None
        try:
            user = context.current_user() or {}
        except Exception:
            user = {}
        reason = foyer.write_block_reason(
            db, context.household_id(), user.get("email"),
            user.get("role") or "")
        if reason:
            return jsonify(error=reason, role_readonly=True), 403
        return None

    def _payload(db):
        household_id = context.household_id()
        inventory = foyer.list_inventory(db, household_id,
                                         include_archived=True)
        active_inventory = [i for i in inventory if not i["archived"]]
        return {
            "demo_mode": context.demo_mode(),
            "members": foyer.list_members(db, household_id),
            "rights_matrix": foyer.rights_matrix(),
            "droits_labels": foyer.DROITS_LABELS,
            "roles": {k: v["label"] for k, v in foyer.ROLES.items()},
            "presences": foyer.PRESENCES,
            "participations": foyer.PARTICIPATIONS,
            "split_modes": foyer.SPLIT_MODES,
            "garde_modes": foyer.GARDE_MODES,
            "garde_rythmes": foyer.GARDE_RYTHMES,
            "pension_directions": foyer.PENSION_DIRECTIONS,
            "inventory_categories": list(foyer.INVENTORY_CATEGORIES),
            "inventory_conditions": list(foyer.INVENTORY_CONDITIONS),
            "reimbursement_methods": list(foyer.REIMBURSEMENT_METHODS),
            "expenses": foyer.list_expenses(db, household_id,
                                            include_archived=True),
            "reimbursements": foyer.list_reimbursements(
                db, household_id, include_archived=True),
            "balances": foyer.balances(db, household_id),
            "children": foyer.list_children(db, household_id,
                                            include_archived=True),
            "pets": foyer.list_pets(db, household_id),
            "inventory": inventory,
            "inventory_totals": foyer.inventory_totals(active_inventory),
            "summary": foyer.summary(db, household_id),
        }

    def _audit(db, action, object_type, object_id, label, after=None):
        try:
            context.audit_log(db, "foyer", action, object_type,
                              object_id, label, after=after)
        except Exception:
            pass

    def _handle(fn, status=200):
        with context.connect_db() as db:
            blocked = _write_guard(
                db, roles_endpoint=request.path.endswith("/roles"))
            if blocked:
                return blocked
            try:
                result, audit = fn(db)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            if audit:
                _audit(db, *audit)
            db.commit()
            return jsonify(result), status

    @blueprint.get("/api/modules/foyer/view")
    def foyer_fragment():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template("foyer/fragment.html",
                               demo_mode=context.demo_mode())

    @blueprint.get("/foyer-reel")
    def foyer_page():
        return redirect("/#module/foyer", code=302)

    @blueprint.get("/api/modules/foyer")
    def foyer_data():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            foyer.init_schema(db)
            return jsonify(_payload(db))

    @blueprint.post("/api/modules/foyer/roles")
    def foyer_role_save():
        data = request.get_json(silent=True) or {}

        def fn(db):
            foyer.init_schema(db)
            member = foyer.upsert_role(db, context.household_id(), data)
            return {"member": member}, (
                "modification", "role_membre", member["id"],
                member["name"],
                {"role": member["role"], "presence": member["presence"],
                 "participation": member["participation_mode"]})
        return _handle(fn)

    def _save(kind, saver, label_key, object_type, item_id=None):
        data = request.get_json(silent=True) or {}

        def fn(db):
            foyer.init_schema(db)
            if item_id is None:
                item = saver(db, context.household_id(), data)
                action = "creation"
            else:
                item = saver(db, context.household_id(), data, item_id)
                action = "modification"
            return {kind: item}, (action, object_type, item["id"],
                                  item.get(label_key) or "", None)
        return _handle(fn, 201 if item_id is None else 200)

    def _archive(kind, archiver, object_type, item_id):
        data = request.get_json(silent=True) or {}
        archived = bool(data.get("archived", True))

        def fn(db):
            foyer.init_schema(db)
            if not archiver(db, context.household_id(), item_id, archived):
                raise ValueError("Élément introuvable dans le foyer.")
            return {"id": item_id, "archived": archived}, (
                "archivage" if archived else "desarchivage",
                object_type, item_id, "", {"archived": archived})
        return _handle(fn)

    @blueprint.post("/api/modules/foyer/expenses")
    def foyer_expense_create():
        return _save("expense", foyer.save_expense, "label",
                     "depense_partagee")

    @blueprint.put("/api/modules/foyer/expenses/<int:item_id>")
    def foyer_expense_update(item_id):
        return _save("expense", foyer.save_expense, "label",
                     "depense_partagee", item_id)

    @blueprint.post("/api/modules/foyer/expenses/<int:item_id>/archive")
    def foyer_expense_archive(item_id):
        return _archive("expense", foyer.archive_expense,
                        "depense_partagee", item_id)

    @blueprint.post("/api/modules/foyer/reimbursements")
    def foyer_reimbursement_create():
        return _save("reimbursement", foyer.save_reimbursement,
                     "from_name", "remboursement")

    @blueprint.put("/api/modules/foyer/reimbursements/<int:item_id>")
    def foyer_reimbursement_update(item_id):
        return _save("reimbursement", foyer.save_reimbursement,
                     "from_name", "remboursement", item_id)

    @blueprint.post(
        "/api/modules/foyer/reimbursements/<int:item_id>/archive")
    def foyer_reimbursement_archive(item_id):
        return _archive("reimbursement", foyer.archive_reimbursement,
                        "remboursement", item_id)

    @blueprint.post("/api/modules/foyer/children")
    def foyer_child_create():
        return _save("child", foyer.save_child, "name", "enfant_garde")

    @blueprint.put("/api/modules/foyer/children/<int:item_id>")
    def foyer_child_update(item_id):
        return _save("child", foyer.save_child, "name", "enfant_garde",
                     item_id)

    @blueprint.post("/api/modules/foyer/children/<int:item_id>/archive")
    def foyer_child_archive(item_id):
        return _archive("child", foyer.archive_child, "enfant_garde",
                        item_id)

    @blueprint.put("/api/modules/foyer/pets/<int:pet_id>/care")
    def foyer_pet_care_save(pet_id):
        data = request.get_json(silent=True) or {}

        def fn(db):
            foyer.init_schema(db)
            pet = foyer.save_pet_care(db, context.household_id(),
                                      pet_id, data)
            return {"pet": pet}, ("modification", "soins_animal",
                                  pet["id"], pet["name"], None)
        return _handle(fn)

    @blueprint.post("/api/modules/foyer/inventory")
    def foyer_inventory_create():
        return _save("item", foyer.save_inventory, "label", "inventaire")

    @blueprint.put("/api/modules/foyer/inventory/<int:item_id>")
    def foyer_inventory_update(item_id):
        return _save("item", foyer.save_inventory, "label", "inventaire",
                     item_id)

    @blueprint.post("/api/modules/foyer/inventory/<int:item_id>/archive")
    def foyer_inventory_archive(item_id):
        return _archive("item", foyer.archive_inventory, "inventaire",
                        item_id)

    return blueprint
