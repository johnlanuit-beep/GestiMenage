"""Plugin Entretien maison intégré au shell (plans d'entretien du foyer).

La logique vit dans ``plans_entretien.py`` (noyau racine partagé par
les quatre plugins d'entretien : maison, véhicule, jardin,
appareils), ce plugin porte l'écran intégré et ses routes.
Activable par foyer, désactivé par défaut, démo fictive en lecture
seule, échéances déclarées vers le Pilotage (famille « entretien_maison »,
adoption opt-in, dédupliquées contre le Lot 5), Milow répond en
lecture seule avec sources quand le plugin est actif. Désactivé,
l'écran disparaît, les données restent.
"""

from __future__ import annotations

MANIFEST = {
    "id": "entretien_maison",
    "label": "Entretien maison",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Plans d'entretien récurrents ou saisonniers du logement (chaudière, ramonage, VMC et filtres, gouttières, toiture…), prochaine échéance calculée et explicable au clic, historique daté et coûts. Équipements et garanties restent dans Maison (Lot 5), échéances Pilotage dédupliquées contre lui, démo fictive en lecture seule."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Entretien maison", "href": "#module/entretien_maison",
             "group": "foyer"},
    "integration": {
        "mode": "integrated",
        "route": "module/entretien_maison",
        "group": "foyer",
        "label": "Entretien maison",
        "icon": "wrench",
        "fragment": "/api/modules/entretien_maison/view",
        "script": "/modules/entretien_maison/static/entretien_maison.js",
    },
    "echeances": {"fournisseur": True,
                  "description": "Entretien chaudière, ramonage, filtres VMC, gouttières (famille entretien_maison du Pilotage, dédupliquée contre Maison)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées entretien_maison_, déclarées ici pour le contrat."""
    import plans_entretien

    plans_entretien.init_schema(db)


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : famille « entretien_maison »."""
    import plans_entretien

    return plans_entretien.deadlines(db, household_id, "entretien_maison",
                                     start, end)


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
