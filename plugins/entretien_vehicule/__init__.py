"""Plugin Entretien véhicule intégré au shell (plans d'entretien du foyer).

La logique vit dans ``plans_entretien.py`` (noyau racine partagé par
les quatre plugins d'entretien : maison, véhicule, jardin,
appareils), ce plugin porte l'écran intégré et ses routes.
Activable par foyer, désactivé par défaut, démo fictive en lecture
seule, échéances déclarées vers le Pilotage (famille « entretien_vehicule »,
adoption opt-in, dédupliquées contre le Lot 5), Milow répond en
lecture seule avec sources quand le plugin est actif. Désactivé,
l'écran disparaît, les données restent.
"""

from __future__ import annotations

MANIFEST = {
    "id": "entretien_vehicule",
    "label": "Entretien véhicule",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Plans d'entretien récurrents par véhicule (révision, vidange, pneus, freins, batterie…), en temps et/ou en kilomètres, prochaine échéance calculée et explicable au clic, historique daté au kilométrage et coûts. Fiche véhicule, contrôle technique et pleins restent dans Véhicule (Lot 5), échéances Pilotage dédupliquées contre lui, démo fictive en lecture seule."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Entretien véhicule", "href": "#module/entretien_vehicule",
             "group": "foyer"},
    "integration": {
        "mode": "integrated",
        "route": "module/entretien_vehicule",
        "group": "foyer",
        "label": "Entretien véhicule",
        "icon": "car",
        "fragment": "/api/modules/entretien_vehicule/view",
        "script": "/modules/entretien_vehicule/static/entretien_vehicule.js",
    },
    "echeances": {"fournisseur": True,
                  "description": "Révision, vidange, pneus, freins (famille entretien_vehicule du Pilotage, dédupliquée contre Véhicule)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées entretien_vehicule_, déclarées ici pour le contrat."""
    import plans_entretien

    plans_entretien.init_schema(db)


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : famille « entretien_vehicule »."""
    import plans_entretien

    return plans_entretien.deadlines(db, household_id, "entretien_vehicule",
                                     start, end)


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
