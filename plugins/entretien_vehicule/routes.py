"""Routes du plugin Entretien véhicule intégré au shell.

Fragment + API JSON ; la logique vit dans ``plans_entretien.py``
(noyau partagé des quatre plugins d'entretien). Aucune écriture
directe dans les tables du cœur. Écritures journalisées dans le
journal d'audit du noyau ; en démo, la garde globale refuse les
écritures et l'écran les désactive visiblement.
"""

from __future__ import annotations

from pathlib import Path

import plans_entretien

MODULE_ID = "entretien_vehicule"


def create_blueprint(context):
    return plans_entretien.create_blueprint(
        context, MODULE_ID, Path(__file__).resolve().parent)
