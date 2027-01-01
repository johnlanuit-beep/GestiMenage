"""Routes du plugin Pilotage du foyer intégré au shell.

Le plugin ne porte que le fragment HTML et la redirection de
l'ancienne adresse : les données viennent des routes du noyau
``/api/pilotage/...`` (logique dans ``transversal.py``), gardées par
l'activation du plugin — sauf la mémoire d'alerte de la cloche, qui
reste du noyau. Aucune page autonome, aucun style propre.
"""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template

MODULE_ID = "pilotage"


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "pilotage", __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/pilotage/static",
    )

    @blueprint.get("/api/modules/pilotage/view")
    def pilotage_fragment():
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return jsonify(
                    error="L'option Pilotage du foyer n'est pas activée "
                          "pour ce foyer. Activez-la dans "
                          "Paramètres > Plugins.",
                    module_disabled=True,
                ), 403
        return render_template("pilotage/fragment.html",
                               demo_mode=context.demo_mode())

    @blueprint.get("/pilotage")
    def pilotage_page():
        return redirect("/#module/pilotage", code=302)

    return blueprint
