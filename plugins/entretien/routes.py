"""Routes du plugin Entretien du foyer intégré au shell.

Le plugin ne porte que le fragment HTML et la redirection de
l'ancienne adresse : les données viennent des routes du noyau
``/api/entretien/...`` (journal et export toujours actifs, qualité
des données gardée par l'activation du plugin). Aucune page
autonome, aucun style propre.
"""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template

MODULE_ID = "entretien"


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "entretien", __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/entretien/static",
    )

    @blueprint.get("/api/modules/entretien/view")
    def entretien_fragment():
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return jsonify(
                    error="L'option Entretien du foyer n'est pas activée "
                          "pour ce foyer. Activez-la dans "
                          "Paramètres > Plugins.",
                    module_disabled=True,
                ), 403
        return render_template("entretien/fragment.html",
                               demo_mode=context.demo_mode())

    @blueprint.get("/entretien")
    def entretien_page():
        return redirect("/#module/entretien", code=302)

    return blueprint
