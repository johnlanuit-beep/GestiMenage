"""Routes du plugin Véhicule intégré au shell (Lot 5).

Fragment + API JSON ; la logique vit dans ``quotidien.py`` (noyau
partagé Véhicule / Maison / Énergie). Aucune écriture directe dans
les tables du cœur. Écritures journalisées dans le journal d'audit
du noyau ; en démo, la garde globale refuse les écritures et l'écran
les désactive visiblement.
"""

from __future__ import annotations

from pathlib import Path

import quotidien

MODULE_ID = "vehicule"


def create_blueprint(context):
    return quotidien.create_blueprint(
        context, MODULE_ID, Path(__file__).resolve().parent)
