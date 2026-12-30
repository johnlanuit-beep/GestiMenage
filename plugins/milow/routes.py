"""Routes du plugin Milow intégré au shell.

Lecture seule stricte côté ménage : ``ask`` calcule une réponse à
partir d'un instantané structuré (services du cœur + modules
activés uniquement), ``export-pdf`` fabrique un rapport téléchargeable
avec le générateur PDF sans dépendance du repo. Seuls l'historique de
conversation et les réglages du module sont écrits, dans ses tables
préfixées, isolées par foyer ; en démo, rien n'est persisté et les
réponses portent sur les données fictives. Aucun appel réseau.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from flask import Blueprint, Response, abort, jsonify, render_template, request

from . import assets, engine

MODULE_ID = "milow"

# Modules que Milow peut résumer s'ils sont activés pour le foyer.
SUMMARY_MODULES = ("pension", "fiscal", "vacances", "loisirs",
                   "protection", "sante")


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

    def _snapshot(db):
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
            history = _rows(
                db,
                "SELECT role, text, intent, created_at FROM milow_messages "
                "WHERE household_id = ? ORDER BY id DESC LIMIT 50",
                (context.household_id(),),
            )
        return jsonify(
            module=MODULE_ID,
            read_only=True,
            demo_mode=context.demo_mode(),
            settings=settings,
            suggestions=engine.SUGGESTIONS,
            history=list(reversed(history)),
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
            data = _snapshot(db)
            provider = engine.get_provider(settings)
            answer = provider.answer(question, data, today=date.today())
            answer["demo_mode"] = context.demo_mode()
            if not context.demo_mode():
                # Historique du module uniquement, jamais les données
                # du ménage. En démo, rien n'est persisté.
                db.execute(
                    "INSERT INTO milow_messages(household_id, role, text, intent) "
                    "VALUES (?, 'user', ?, ?)",
                    (context.household_id(), question, answer.get("intent", "")),
                )
                db.execute(
                    "INSERT INTO milow_messages(household_id, role, text, intent) "
                    "VALUES (?, 'milow', ?, ?)",
                    (context.household_id(),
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
                "DELETE FROM milow_messages WHERE household_id = ?",
                (context.household_id(),),
            )
            db.commit()
        return jsonify(ok=True)

    return blueprint
