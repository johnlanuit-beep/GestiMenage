"""Routes du plugin Milow intégré au shell.

Lecture sourcée et écriture confirmée (§7.7) : ``ask`` calcule une réponse à
partir d'un instantané structuré (services du cœur + modules
activés uniquement), ``export-pdf`` fabrique un rapport téléchargeable
avec le générateur PDF sans dépendance du repo. Seuls l'historique de
conversation, les souvenirs explicitement confiés ou confirmés dans
le chat et les préférences de dialogue sont écrits, dans les tables
préfixées du module, isolées par foyer ET par utilisateur. Une
demande d'écriture du périmètre sûr (opération simple, plan
d'entretien fait, note ou échéance) devient une proposition
persistée affichée sur une carte de validation : rien n'est écrit
dans le ménage sans confirmation explicite, l'écriture passe par
les services du cœur, est journalisée (origine « milow ») et
annulable, annulation tracée. En démo, la carte est fictive,
simulée côté client, rien n'est persisté ni écrit. Aucun appel
réseau, aucun fournisseur IA externe.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from flask import Blueprint, Response, abort, jsonify, render_template, request

from . import assets, engine, writes

MODULE_ID = "milow"

# Modules que Milow peut résumer s'ils sont activés pour le foyer.
SUMMARY_MODULES = ("pension", "fiscal", "vacances", "loisirs",
                   "protection", "sante", "foyer", "vehicule",
                   "maison", "energie", "entretien_maison",
                   "entretien_vehicule", "jardin", "appareils")

DEMO_MEMORIES = [
    {"id": 0, "text": "je préfère les tableaux (souvenir fictif de démonstration)",
     "source": "explicite", "created_at": "2026-12-30 10:00:00"},
]


def _user_key(context) -> str:
    """Clé d'isolation par utilisateur : compte connecté normalisé."""
    if context.demo_mode():
        return "demo"
    try:
        identity = context.current_user() or {}
    except Exception:
        identity = {}
    email = str(identity.get("email") or "").strip().lower()
    return email or "gestionnaire"


def _rows(db, query, params=()):
    try:
        return [dict(row) for row in db.execute(query, params).fetchall()]
    except Exception:
        return []


def _projects_data(db, household_id):
    projects = _rows(
        db,
        "SELECT * FROM projets_projets WHERE household_id = ? "
        "ORDER BY target_date, id LIMIT 100",
        (household_id,),
    )
    for project in projects:
        pid = project["id"]
        quotes = _rows(
            db,
            "SELECT COALESCE(SUM(amount), 0) AS total FROM projets_jalons "
            "WHERE household_id = ? AND projet_id = ? "
            "AND (validated = 1 OR quote_state IN ('valide', 'paye_acompte', "
            "'paye_totalite'))",
            (household_id, pid),
        )
        attached = _rows(
            db,
            "SELECT COALESCE(SUM(ABS(t.amount)), 0) AS total "
            "FROM projets_depenses d JOIN transactions t "
            "ON t.id = d.transaction_id "
            "WHERE d.household_id = ? AND d.projet_id = ?",
            (household_id, pid),
        )
        extra = _rows(
            db,
            "SELECT COALESCE(SUM(amount), 0) AS total "
            "FROM projets_operations_extra "
            "WHERE household_id = ? AND projet_id = ?",
            (household_id, pid),
        )
        payments = _rows(
            db,
            "SELECT COALESCE(SUM(amount), 0) AS total "
            "FROM projets_paiements "
            "WHERE household_id = ? AND projet_id = ?",
            (household_id, pid),
        )
        project["quotes_budget"] = round(
            float((quotes[0] or {}).get("total") or 0), 2) if quotes else 0.0
        real = sum(
            float((part[0] or {}).get("total") or 0) if part else 0.0
            for part in (attached, extra, payments)
        )
        if real == 0 and float(project.get("legacy_spent") or 0):
            real = float(project["legacy_spent"])
        project["real_spent"] = round(real, 2)
    # Projets du cœur pas encore repris par le plugin (reprise à
    # l'ouverture de l'écran Projets) : Milow les voit aussi, sans
    # double comptage avec ceux déjà liés.
    linked = {project.get("core_project_id") for project in projects}
    for core in _rows(
        db,
        "SELECT id, label, status, budget, spent FROM household_projects "
        "ORDER BY id LIMIT 100",
    ):
        if core["id"] in linked:
            continue
        projects.append({
            "title": core.get("label") or "",
            "status": core.get("status") or "",
            "budget": round(float(core.get("budget") or 0), 2),
            "quotes_budget": 0.0,
            "real_spent": round(float(core.get("spent") or 0), 2),
            "archived_at": "",
        })
    return projects


def _module_summaries(db, household_id, enabled):
    """Résumés prudents des modules activés, jamais des désactivés."""
    summaries = {}
    if "pension" in enabled:
        dossiers = _rows(
            db,
            "SELECT member_name, status, first_date, legal_date, "
            "pension_monthly_first, pension_monthly_legal "
            "FROM pension_dossiers WHERE household_id = ? "
            "AND archived_at = '' ORDER BY id LIMIT 50",
            (household_id,),
        )
        summaries["pension"] = {
            "lines": [
                f"{d['member_name'] or 'Membre'} : dossier "
                f"{d['status'] or 'à compléter'}"
                + (f", première date {d['first_date']}" if d.get("first_date") else "")
                + (f", âge légal {d['legal_date']}" if d.get("legal_date") else "")
                + "."
                for d in dossiers
            ],
            "table": {
                "columns": ["Membre", "Statut", "1re date", "Âge légal"],
                "rows": [[d.get("member_name") or "", d.get("status") or "",
                          d.get("first_date") or "—",
                          d.get("legal_date") or "—"] for d in dossiers],
            } if dossiers else None,
        }
    if "fiscal" in enabled:
        years = _rows(
            db,
            "SELECT income_year, status, taxable_income, tax_total, "
            "result_amount FROM fiscal_annees WHERE household_id = ? "
            "AND archived_at = '' ORDER BY income_year DESC LIMIT 20",
            (household_id,),
        )
        summaries["fiscal"] = {
            "lines": [
                f"Revenus {y['income_year']} : {y['status'] or 'à préparer'}, "
                f"imposable {engine.money(y.get('taxable_income'))}, "
                f"impôt {engine.money(y.get('tax_total'))}."
                for y in years
            ],
            "table": {
                "columns": ["Année de revenus", "Statut", "Imposable", "Impôt"],
                "rows": [[str(y.get("income_year") or ""),
                          y.get("status") or "",
                          engine.money(y.get("taxable_income")),
                          engine.money(y.get("tax_total"))] for y in years],
            } if years else None,
        }
    if "vacances" in enabled:
        trips = _rows(
            db,
            "SELECT title, destination, start_date, end_date, budget, status "
            "FROM vacances_voyages WHERE household_id = ? "
            "AND archived_at = '' ORDER BY start_date LIMIT 50",
            (household_id,),
        )
        summaries["vacances"] = {
            "lines": [
                f"{t['title'] or 'Voyage'}"
                + (f" ({t['destination']})" if t.get("destination") else "")
                + (f" à partir du {t['start_date']}" if t.get("start_date") else "")
                + f", budget {engine.money(t.get('budget'))}."
                for t in trips
            ],
            "table": {
                "columns": ["Voyage", "Destination", "Départ", "Budget"],
                "rows": [[t.get("title") or "", t.get("destination") or "—",
                          t.get("start_date") or "—",
                          engine.money(t.get("budget"))] for t in trips],
            } if trips else None,
        }
    if "loisirs" in enabled:
        activities = _rows(
            db,
            "SELECT title, activity_type, status, cost, frequency "
            "FROM loisirs_activites WHERE household_id = ? "
            "AND archived_at = '' ORDER BY title LIMIT 50",
            (household_id,),
        ) or _rows(
            db,
            "SELECT * FROM loisirs_activites WHERE household_id = ? LIMIT 50",
            (household_id,),
        )
        summaries["loisirs"] = {
            "lines": [
                f"{a.get('title') or a.get('label') or 'Activité'}"
                + (f" : {a['status']}" if a.get("status") else "") + "."
                for a in activities
            ],
            "table": None,
        }
    if "protection" in enabled:
        policies = _rows(
            db,
            "SELECT * FROM protection_polices WHERE household_id = ? LIMIT 50",
            (household_id,),
        )
        summaries["protection"] = {
            "lines": [
                f"{len(policies)} police(s) encodée(s) dans Protection."
            ] if policies else [],
            "table": None,
        }
    if "sante" in enabled:
        practitioners = _rows(
            db,
            "SELECT * FROM sante_praticiens WHERE household_id = ? LIMIT 50",
            (household_id,),
        )
        summaries["sante"] = {
            "lines": [
                f"{len(practitioners)} praticien(s) encodé(s) dans Santé. "
                "Je ne résume pas le contenu médical en détail."
            ] if practitioners else [],
            "table": None,
        }
    if "foyer" in enabled:
        # Foyer réel (Lot 4) : soldes partagés, garde, soins animaux,
        # inventaire, rôles — lecture seule, sources citées par Milow.
        try:
            import foyer as _foyer
            _foyer.init_schema(db)
            soldes = _foyer.balances(db, household_id)
            summaries["foyer"] = {
                "persons": [
                    {k: p[k] for k in ("name", "is_tiers", "advanced",
                                       "owed", "reimbursed_out",
                                       "reimbursed_in", "balance")}
                    for p in soldes["persons"]],
                "settlements": soldes["settlements"],
                "formula": soldes["formula"],
                "members": [
                    {k: m[k] for k in ("name", "role_label",
                                       "presence_label",
                                       "participation_label", "declared")}
                    for m in _foyer.list_members(db, household_id)],
                "children": [
                    {k: c[k] for k in ("name", "garde_label",
                                       "rythme_label", "other_parent_name",
                                       "pension_direction",
                                       "pension_amount", "pension_day",
                                       "next_review_date")}
                    for c in _foyer.list_children(db, household_id)],
                "pets": [
                    {"name": p["name"], "species": p["species"],
                     "vet_name": p["care"]["vet_name"],
                     "next_vaccine_date": p["care"]["next_vaccine_date"],
                     "next_vet_date": p["care"]["next_vet_date"]}
                    for p in _foyer.list_pets(db, household_id)],
                "inventory": _foyer.inventory_totals(
                    _foyer.list_inventory(db, household_id)),
                "lines": [],
                "table": None,
            }
        except Exception:
            summaries["foyer"] = {"lines": [], "table": None}
    for _module_id in ("vehicule", "maison", "energie"):
        if _module_id in enabled:
            # Véhicule / Maison / Énergie (Lot 5) : lecture seule,
            # chiffres explicables du noyau quotidien.py.
            try:
                import quotidien as _quotidien
                _quotidien.init_schema(db)
                summaries[_module_id] = _quotidien.milow_summary(
                    db, household_id, _module_id)
            except Exception:
                summaries[_module_id] = {"lines": [], "table": None}
    for _module_id in ("entretien_maison", "entretien_vehicule",
                       "jardin", "appareils"):
        if _module_id in enabled:
            # Plans d'entretien : lecture seule, échéances
            # calculées explicables du noyau plans_entretien.py.
            try:
                import plans_entretien as _plans
                _plans.init_schema(db)
                summaries[_module_id] = _plans.milow_summary(
                    db, household_id, _module_id)
            except Exception:
                summaries[_module_id] = {"lines": [], "table": None}
    return summaries


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "milow", __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/milow/static",
    )

    def _guard(db):
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="L'option Milow — Assistant n'est pas activée pour "
                  "ce foyer. Activez-la dans Paramètres > Plugins.",
            module_disabled=True,
        ), 403

    def _settings(db):
        row = db.execute(
            "SELECT provider, model FROM milow_settings WHERE household_id = ?",
            (context.household_id(),),
        ).fetchone()
        if row is None:
            return {"provider": "local", "model": "",
                    "external_available": False, "api_key_stored": False}
        return {"provider": row["provider"] or "local",
                "model": row["model"] or "",
                "external_available": False, "api_key_stored": False}

    def _prefs(db):
        if context.demo_mode():
            return {"discovery_enabled": True, "linked_member_id": None}
        row = db.execute(
            "SELECT discovery_enabled, linked_member_id "
            "FROM milow_user_prefs WHERE household_id = ? AND user_key = ?",
            (context.household_id(), _user_key(context)),
        ).fetchone()
        if row is None:
            return {"discovery_enabled": True, "linked_member_id": None}
        return {"discovery_enabled": bool(row["discovery_enabled"]),
                "linked_member_id": row["linked_member_id"]}

    def _save_prefs(db, discovery_enabled=None, linked_member_id="keep"):
        prefs = _prefs(db)
        if discovery_enabled is not None:
            prefs["discovery_enabled"] = bool(discovery_enabled)
        if linked_member_id != "keep":
            prefs["linked_member_id"] = linked_member_id
        db.execute(
            "INSERT INTO milow_user_prefs(household_id, user_key, "
            "discovery_enabled, linked_member_id) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(household_id, user_key) DO UPDATE SET "
            "discovery_enabled = excluded.discovery_enabled, "
            "linked_member_id = excluded.linked_member_id, "
            "updated_at = CURRENT_TIMESTAMP",
            (context.household_id(), _user_key(context),
             1 if prefs["discovery_enabled"] else 0,
             prefs["linked_member_id"]),
        )
        return prefs

    def _memories(db):
        if context.demo_mode():
            return [dict(m) for m in DEMO_MEMORIES]
        return _rows(
            db,
            "SELECT id, text, source, created_at FROM milow_memories "
            "WHERE household_id = ? AND user_key = ? ORDER BY id LIMIT 100",
            (context.household_id(), _user_key(context)),
        )

    def _identity(db, members):
        try:
            identity = dict(context.current_user() or {})
        except Exception:
            identity = {}
        prefs = _prefs(db)
        linked = None
        if prefs.get("linked_member_id"):
            linked = next(
                (m for m in members
                 if m.get("id") == prefs["linked_member_id"]), None)
        identity["household_id"] = context.household_id()
        identity["linked_member"] = (
            {"id": linked.get("id"), "name": linked.get("name"),
             "relationship": linked.get("relationship") or "",
             "marital_status": linked.get("marital_status") or ""}
            if linked else None)
        identity["memories"] = _memories(db)
        identity["discovery_enabled"] = prefs["discovery_enabled"]
        identity["demo"] = context.demo_mode()
        return identity

    def _execute_action(db, action):
        """Exécute une écriture mémoire validée, jamais le ménage.

        Retourne (ok, message). Isolation stricte : foyer + utilisateur
        de la session, jamais ceux du payload.
        """
        if context.demo_mode():
            return False, "Mode démo : rien n'est retenu."
        action = action or {}
        kind = action.get("type")
        household_id = context.household_id()
        user_key = _user_key(context)
        if kind == "remember":
            text = context.clean_text(action.get("text"), 300)
            if not text:
                return False, "Souvenir vide."
            if engine.is_sensitive(text):
                return False, ("Je ne retiens pas d'information "
                               "sensible dans ma mémoire de dialogue.")
            exists = db.execute(
                "SELECT id FROM milow_memories WHERE household_id = ? "
                "AND user_key = ? AND lower(text) = lower(?)",
                (household_id, user_key, text)).fetchone()
            if not exists:
                db.execute(
                    "INSERT INTO milow_memories(household_id, user_key, "
                    "text, source) VALUES (?, ?, ?, ?)",
                    (household_id, user_key, text,
                     "explicite" if action.get("source") == "explicite"
                     else "propose"))
            db.commit()
            return True, f"C'est retenu : « {text} »."
        if kind == "forget":
            cursor = db.execute(
                "DELETE FROM milow_memories WHERE id = ? "
                "AND household_id = ? AND user_key = ?",
                (action.get("memory_id"), household_id, user_key))
            db.commit()
            if cursor.rowcount:
                return True, "C'est oublié."
            return False, "Souvenir introuvable pour votre compte."
        if kind == "forget_all":
            db.execute(
                "DELETE FROM milow_memories WHERE household_id = ? "
                "AND user_key = ?", (household_id, user_key))
            db.commit()
            return True, "J'ai tout oublié de nos souvenirs."
        if kind == "link_member":
            member = db.execute(
                "SELECT id, name FROM members WHERE id = ? AND active = 1",
                (action.get("member_id"),)).fetchone()
            if member is None:
                return False, "Membre introuvable dans ce foyer."
            _save_prefs(db, linked_member_id=member["id"])
            db.commit()
            return True, (f"Parfait, je sais maintenant que vous êtes "
                          f"{member['name']}.")
        return False, "Action inconnue."


    def _snapshot(db, discovery_asked=False):
        data = {}
        try:
            data = context.list_assistant_context(db) or {}
        except Exception:
            data = {}
        household_id = context.household_id()
        enabled = set()
        for module_id in ("projets",) + SUMMARY_MODULES:
            try:
                if context.module_enabled(db, module_id):
                    enabled.add(module_id)
            except Exception:
                pass
        modules = {}
        if "projets" in enabled:
            modules["projets"] = _projects_data(db, household_id)
        modules.update(_module_summaries(db, household_id, enabled))
        data["modules"] = modules
        data["enabled_modules"] = sorted(enabled)
        data["identity"] = _identity(db, data.get("members") or [])
        data["discovery_asked"] = bool(discovery_asked)
        return data

    @blueprint.get("/modules/milow/assets/<name>")
    def milow_asset(name):
        # Avatar exact de Muse, stocké en base64 texte dans le repo
        # et décodé ici ; liste blanche stricte, cache long, ETag =
        # empreinte du fichier décodé. Public comme une image de
        # l'interface : aucune donnée du ménage.
        if name not in assets.ASSETS:
            abort(404)
        mime, _size, sha256 = assets.ASSETS[name]
        if request.headers.get("If-None-Match") == f'"{sha256}"':
            return Response(status=304)
        return Response(
            assets.load_asset(name),
            mimetype=mime,
            headers={
                "Cache-Control": "public, max-age=31536000, immutable",
                "ETag": f'"{sha256}"',
            },
        )

    @blueprint.get("/api/modules/milow/view")
    def milow_view():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template("milow/fragment.html",
                               demo_mode=context.demo_mode())

    @blueprint.get("/api/modules/milow")
    @blueprint.get("/api/modules/milow/summary")
    def milow_summary():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            settings = _settings(db)
            # Historique de cet utilisateur ; les lignes du MVP sans
            # user_key restent visibles par le gestionnaire.
            history = _rows(
                db,
                "SELECT role, text, intent, created_at FROM milow_messages "
                "WHERE household_id = ? AND user_key IN (?, '') "
                "ORDER BY id DESC LIMIT 50",
                (context.household_id(), _user_key(context)),
            )
            data = _snapshot(db)
        identity = data.get("identity") or {}
        return jsonify(
            module=MODULE_ID,
            read_only=False,
            write_scope=["operation", "plan_fait", "note_echeance"],
            write_requires_confirmation=True,
            demo_mode=context.demo_mode(),
            settings=settings,
            suggestions=engine.SUGGESTIONS,
            history=list(reversed(history)),
            identity={
                "email": identity.get("email") or "",
                "role": identity.get("role") or "",
                "household_label": identity.get("household_label") or "",
                "linked_member": identity.get("linked_member"),
                "discovery_enabled": identity.get(
                    "discovery_enabled", True),
            },
            memories=identity.get("memories") or [],
        )

    @blueprint.post("/api/modules/milow/ask")
    def milow_ask():
        payload = request.get_json(silent=True) or {}
        question = context.clean_text(payload.get("question"), 500)
        if not question:
            return jsonify(error="Posez une question à Milow."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            settings = _settings(db)
            data = _snapshot(
                db, discovery_asked=bool(payload.get("discovery_asked")))
            parsed_write = _parse_write(db, question, data)
            if parsed_write is not None:
                if parsed_write["kind"] == "proposal":
                    if context.demo_mode():
                        # Démo fictive : carte simulée, aucune
                        # proposition persistée, aucune écriture.
                        answer = _write_answer(
                            parsed_write, "demo", demo=True)
                    else:
                        import json as _json
                        cursor = db.execute(
                            "INSERT INTO milow_write_proposals"
                            "(household_id, user_key, write_type, "
                            "payload_json, expires_at) "
                            "VALUES (?, ?, ?, ?, "
                            "datetime('now', '+30 minutes'))",
                            (context.household_id(),
                             _user_key(context),
                             parsed_write["write"]["type"],
                             _json.dumps(parsed_write["write"],
                                         ensure_ascii=False)))
                        answer = _write_answer(
                            parsed_write, cursor.lastrowid)
                else:
                    answer = {
                        "intent": "ecriture_" + parsed_write["kind"],
                        "text": parsed_write["text"],
                        "table": None, "chart": None, "links": [],
                        "sources": [
                            "Écriture confirmée, périmètre sûr : "
                            "opération simple, plan d'entretien "
                            "fait, note ou échéance — toujours "
                            "après validation sur la carte."],
                        "suggestions": engine.SUGGESTIONS,
                        "read_only": True, "provider": "local",
                        "proposal": None, "action": None,
                        "follow_up": None,
                        "avatar_state": "question"
                        if parsed_write["kind"] == "clarification"
                        else "error",
                        "deduction": None, "write_proposal": None,
                    }
            else:
                provider = engine.get_provider(settings)
                answer = provider.answer(question, data,
                                         today=date.today())
            answer["demo_mode"] = context.demo_mode()
            if answer.get("action") and not context.demo_mode():
                # Souvenir explicite uniquement : les propositions
                # attendent le Oui du chat via /confirm.
                ok, _message = _execute_action(db, answer["action"])
                answer["action_applied"] = ok
            if not context.demo_mode():
                # Historique du module uniquement, jamais les données
                # du ménage. En démo, rien n'est persisté.
                db.execute(
                    "INSERT INTO milow_messages(household_id, user_key, "
                    "role, text, intent) VALUES (?, ?, 'user', ?, ?)",
                    (context.household_id(), _user_key(context), question,
                     answer.get("intent", "")),
                )
                db.execute(
                    "INSERT INTO milow_messages(household_id, user_key, "
                    "role, text, intent) VALUES (?, ?, 'milow', ?, ?)",
                    (context.household_id(), _user_key(context),
                     context.clean_text(answer.get("text"), 2000),
                     answer.get("intent", "")),
                )
                db.commit()
        return jsonify(answer=answer)

    @blueprint.post("/api/modules/milow/export-pdf")
    def milow_export_pdf():
        payload = request.get_json(silent=True) or {}
        question = context.clean_text(payload.get("question"), 500)
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            settings = _settings(db)
            data = _snapshot(db)
        # Le rapport est recalculé côté serveur depuis la question :
        # le client ne peut pas injecter de chiffres dans le PDF.
        answer = engine.get_provider(settings).answer(
            question or "Fais-moi un résumé du ménage", data,
            today=date.today())
        lines = [
            "Milow — Assistant du ménage",
            f"Date : {date.today().isoformat()}",
            "",
            f"Question : {question or 'Résumé du ménage'}",
            "",
            answer.get("text") or "",
        ]
        table = answer.get("table")
        if table:
            lines.append("")
            lines.append(" | ".join(table.get("columns") or []))
            for row in table.get("rows") or []:
                lines.append(" | ".join(str(cell) for cell in row))
        if answer.get("sources"):
            lines.append("")
            lines.append("Sources et méthode :")
            lines.extend(f"- {source}" for source in answer["sources"])
        lines.append("")
        lines.append(
            "Rapport en lecture seule, généré localement par Milow "
            "à partir des données encodées du foyer. Aucune donnée "
            "n'a été modifiée ni envoyée à l'extérieur.")
        try:
            from courrier_pdf import lettre_pdf
        except Exception:  # pragma: no cover - repli si import déplacé
            return jsonify(error="Générateur PDF indisponible."), 500
        pdf = lettre_pdf("\n".join(lines),
                         pied="GestiMénage — Milow, assistant en lecture seule")
        return Response(
            pdf,
            mimetype="application/pdf",
            headers={
                "Content-Disposition":
                    'attachment; filename="milow-rapport.pdf"',
            },
        )

    @blueprint.put("/api/modules/milow/settings")
    def milow_settings():
        if context.demo_mode():
            return jsonify(
                error="Mode démo : réglages en lecture seule.",
                demo_readonly=True), 403
        payload = request.get_json(silent=True) or {}
        provider = context.clean_text(payload.get("provider"), 30) or "local"
        model = context.clean_text(payload.get("model"), 80)
        if payload.get("api_key"):
            # Jamais de secret en clair : le champ existe dans l'UI,
            # mais le stockage sûr reste à mettre en place avant tout
            # branchement externe.
            return jsonify(
                error="La clé API n'est pas stockée dans le MVP : le "
                      "stockage sûr reste à mettre en place avant de "
                      "brancher un moteur externe. Milow reste local.",
            ), 400
        if provider not in ("local", "external"):
            return jsonify(error="Fournisseur inconnu."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            db.execute(
                "INSERT INTO milow_settings(household_id, provider, model) "
                "VALUES (?, ?, ?) ON CONFLICT(household_id) DO UPDATE SET "
                "provider = excluded.provider, model = excluded.model, "
                "updated_at = CURRENT_TIMESTAMP",
                (context.household_id(), provider, model),
            )
            db.commit()
            settings = _settings(db)
        return jsonify(settings=settings,
                       note="Le moteur externe n'est pas branché dans le "
                            "MVP : Milow répond localement, sans appel "
                            "réseau.")

    @blueprint.delete("/api/modules/milow/history")
    def milow_clear_history():
        if context.demo_mode():
            return jsonify(
                error="Mode démo : historique en lecture seule.",
                demo_readonly=True), 403
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            db.execute(
                "DELETE FROM milow_messages WHERE household_id = ? "
                "AND user_key IN (?, '')",
                (context.household_id(), _user_key(context)),
            )
            db.commit()
        return jsonify(ok=True)



    # -- Écriture confirmée (§7.7) -----------------------------------
    # Proposition persistée par foyer ET par utilisateur, expirant
    # après 30 minutes ; confirmation explicite obligatoire, double
    # confirmation refusée, annulation de la proposition et
    # annulation de l'écriture tracées au journal d'audit.

    _EDITABLE_FIELDS = {
        "operation": ("kind", "label", "amount", "date", "category",
                      "member", "account_id", "origin", "notes"),
        "plan_fait": ("date", "cost", "provider", "notes"),
        "note_echeance": ("title", "due_date", "detail"),
    }

    def _write_answer(parsed, proposal_id, demo=False):
        write = parsed["write"]
        return {
            "intent": "ecriture_proposition",
            "text": (
                "Je prépare, je n'écris rien sans votre accord. "
                "Vérifiez la carte : c'est exactement ce qui sera "
                "enregistré si vous confirmez"
                + (" (démo fictive : rien ne sera enregistré)."
                   if demo else ".")),
            "table": None, "chart": None, "links": [],
            "sources": [
                "Écriture confirmée : proposition structurée, "
                "confirmation explicite, journal d'audit, "
                "annulation possible. Périmètre sûr uniquement."],
            "suggestions": engine.SUGGESTIONS,
            "read_only": False, "provider": "local",
            "proposal": None, "action": None, "follow_up": None,
            "avatar_state": "question", "deduction": None,
            "write_proposal": {
                "id": proposal_id,
                "type": write["type"],
                "title": parsed["title"],
                "description": writes.describe_write(write),
                "fields": parsed["fields"],
                "warnings": parsed.get("warnings") or [],
                "confirm_label": "Confirmer l'écriture",
                "cancel_label": "Ne rien écrire",
                "demo": demo,
            },
        }

    def _parse_write(db, question, data):
        """Proposition d'écriture ou None (question de lecture)."""
        q = writes.normalize(question)
        if q.startswith(("note que", "retiens", "souviens")):
            return None  # dialogue mémoire, pas une écriture ménage
        try:
            options = context.assistant_write_options(db) or {}
        except Exception:
            options = {}
        linked = ((data.get("identity") or {}).get("linked_member")
                  or {})
        options["linked_member_name"] = linked.get("name") or ""
        return writes.parse_write_request(
            question, options, today=date.today())

    def _load_proposal(db, proposal_id):
        import json as _json
        row = db.execute(
            "SELECT * FROM milow_write_proposals WHERE id = ? "
            "AND household_id = ? AND user_key = ?",
            (proposal_id, context.household_id(),
             _user_key(context))).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["payload"] = _json.loads(item.pop("payload_json") or "{}")
        result_json = item.pop("result_json") or ""
        item["result"] = _json.loads(result_json) if result_json else None
        return item

    def _proposal_expired(db, proposal):
        row = db.execute(
            "SELECT expires_at <= datetime('now') AS expired "
            "FROM milow_write_proposals WHERE id = ?",
            (proposal["id"],)).fetchone()
        return bool(row and row["expired"])

    @blueprint.post("/api/modules/milow/write/<int:proposal_id>/confirm")
    def milow_write_confirm(proposal_id):
        """Confirmation explicite sur la carte : seule porte d'écriture."""
        if context.demo_mode():
            return jsonify(
                error="Mode démo : carte fictive, aucune écriture "
                      "réelle n'est enregistrée.",
                demo_readonly=True), 403
        payload = request.get_json(silent=True) or {}
        edited = payload.get("fields") or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            proposal = _load_proposal(db, proposal_id)
            if proposal is None:
                return jsonify(
                    error="Proposition introuvable pour votre compte."), 404
            if proposal["status"] != "pending":
                return jsonify(
                    error="Cette proposition a déjà été traitée "
                          f"({proposal['status']}) : rien n'est réécrit.",
                    status=proposal["status"]), 409
            if _proposal_expired(db, proposal):
                db.execute(
                    "UPDATE milow_write_proposals SET status='expired', "
                    "decided_at=CURRENT_TIMESTAMP WHERE id=?",
                    (proposal_id,))
                db.commit()
                return jsonify(
                    error="Cette proposition a expiré (30 minutes) : "
                          "redemandez-la à Milow, rien n'a été écrit.",
                    status="expired"), 409
            write = dict(proposal["payload"])
            for name in _EDITABLE_FIELDS.get(write.get("type"), ()):
                if name in edited:
                    write[name] = edited[name]
            write["proposal_id"] = proposal_id
            try:
                result = context.assistant_apply_write(db, write)
            except ValueError as exc:
                db.rollback()
                return jsonify(error=str(exc)), 400
            import json as _json
            db.execute(
                "UPDATE milow_write_proposals SET status='confirmed', "
                "payload_json=?, result_json=?, "
                "decided_at=CURRENT_TIMESTAMP WHERE id=?",
                (_json.dumps(write, ensure_ascii=False),
                 _json.dumps(result, ensure_ascii=False), proposal_id))
            db.commit()
        return jsonify(
            ok=True, status="confirmed", result=result,
            message="C'est écrit : " + writes.describe_write(write)
                    + ". Journalisé, annulable ci-dessous.",
            undo_label="Annuler cette écriture")

    @blueprint.post("/api/modules/milow/write/<int:proposal_id>/cancel")
    def milow_write_cancel(proposal_id):
        """« Ne rien écrire » : annulation de la proposition, tracée."""
        if context.demo_mode():
            return jsonify(
                error="Mode démo : rien n'était enregistré.",
                demo_readonly=True), 403
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            proposal = _load_proposal(db, proposal_id)
            if proposal is None:
                return jsonify(
                    error="Proposition introuvable pour votre compte."), 404
            if proposal["status"] != "pending":
                return jsonify(
                    error="Cette proposition a déjà été traitée "
                          f"({proposal['status']}).",
                    status=proposal["status"]), 409
            db.execute(
                "UPDATE milow_write_proposals SET status='cancelled', "
                "decided_at=CURRENT_TIMESTAMP WHERE id=?",
                (proposal_id,))
            try:
                context.audit_log(
                    db, "milow", "annulation_proposition",
                    "proposition_ecriture", proposal_id,
                    writes.describe_write(proposal["payload"]),
                    after={"via": "milow"}, origin="milow")
            except Exception:
                pass
            db.commit()
        return jsonify(
            ok=True, status="cancelled",
            message="Entendu, je n'écris rien. La proposition est "
                    "annulée et tracée.")

    @blueprint.post("/api/modules/milow/write/<int:proposal_id>/undo")
    def milow_write_undo(proposal_id):
        """Annulation de l'écriture confirmée, tracée au journal."""
        if context.demo_mode():
            return jsonify(
                error="Mode démo : aucune écriture réelle à annuler.",
                demo_readonly=True), 403
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            proposal = _load_proposal(db, proposal_id)
            if proposal is None:
                return jsonify(
                    error="Proposition introuvable pour votre compte."), 404
            if proposal["status"] != "confirmed":
                return jsonify(
                    error="Seule une écriture confirmée peut être "
                          f"annulée (état actuel : {proposal['status']}).",
                    status=proposal["status"]), 409
            write = dict(proposal["payload"])
            write["proposal_id"] = proposal_id
            try:
                undone = context.assistant_undo_write(
                    db, write, proposal["result"] or {})
            except ValueError as exc:
                db.rollback()
                return jsonify(error=str(exc)), 400
            db.execute(
                "UPDATE milow_write_proposals SET status='undone', "
                "decided_at=CURRENT_TIMESTAMP WHERE id=?",
                (proposal_id,))
            db.commit()
        return jsonify(
            ok=True, status="undone", result=undone,
            message="Écriture annulée et tracée au journal d'audit : "
                    + writes.describe_write(write) + ".")

    @blueprint.post("/api/modules/milow/confirm")
    def milow_confirm():
        """Oui du chat sur une proposition de Milow (souvenir, oubli,
        lien membre). Sans ce Oui, rien n'est retenu."""
        if context.demo_mode():
            return jsonify(
                error="Mode démo : rien n'est retenu.",
                demo_readonly=True), 403
        payload = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            ok, message = _execute_action(db, payload.get("action"))
            memories = _memories(db)
        return jsonify(ok=ok, message=message, memories=memories), (
            200 if ok else 400)

    @blueprint.delete("/api/modules/milow/memories/<int:memory_id>")
    def milow_delete_memory(memory_id):
        if context.demo_mode():
            return jsonify(
                error="Mode démo : souvenirs fictifs, lecture seule.",
                demo_readonly=True), 403
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            ok, message = _execute_action(
                db, {"type": "forget", "memory_id": memory_id})
            memories = _memories(db)
        return jsonify(ok=ok, message=message, memories=memories), (
            200 if ok else 404)

    @blueprint.delete("/api/modules/milow/memories")
    def milow_delete_memories():
        if context.demo_mode():
            return jsonify(
                error="Mode démo : souvenirs fictifs, lecture seule.",
                demo_readonly=True), 403
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            ok, message = _execute_action(db, {"type": "forget_all"})
            memories = _memories(db)
        return jsonify(ok=ok, message=message, memories=memories)

    @blueprint.put("/api/modules/milow/prefs")
    def milow_prefs():
        if context.demo_mode():
            return jsonify(
                error="Mode démo : préférences en lecture seule.",
                demo_readonly=True), 403
        payload = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            prefs = _save_prefs(
                db,
                discovery_enabled=payload.get("discovery_enabled"))
            db.commit()
        return jsonify(prefs=prefs)

    return blueprint
