"""Plugin Appareils intégré au shell (plans d'entretien du foyer).

La logique vit dans ``plans_entretien.py`` (noyau racine partagé par
les quatre plugins d'entretien : maison, véhicule, jardin,
appareils), ce plugin porte l'écran intégré et ses routes.
Activable par foyer, désactivé par défaut, démo fictive en lecture
seule, échéances déclarées vers le Pilotage (famille « appareils »,
adoption opt-in, dédupliquées contre le Lot 5), Milow répond en
lecture seule avec sources quand le plugin est actif. Désactivé,
l'écran disparaît, les données restent.
"""

from __future__ import annotations

MANIFEST = {
    "id": "appareils",
    "label": "Appareils",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Plans d'entretien des appareils du foyer (électroménager, informatique, outillage… : détartrage, filtres, nettoyage, contrôle), prochaine échéance calculée et explicable au clic, historique daté et coûts. Garanties et manuels restent dans Maison (Lot 5), échéances Pilotage dédupliquées contre lui, démo fictive en lecture seule."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Appareils", "href": "#module/appareils",
             "group": "foyer"},
    "integration": {
        "mode": "integrated",
        "route": "module/appareils",
        "group": "foyer",
        "label": "Appareils",
        "icon": "plug",
        "fragment": "/api/modules/appareils/view",
        "script": "/modules/appareils/static/appareils.js",
    },
    "echeances": {"fournisseur": True,
                  "description": "Détartrage, filtres, nettoyage des appareils (famille appareils du Pilotage, dédupliquée contre Maison)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées appareils_, déclarées ici pour le contrat."""
    import plans_entretien

    plans_entretien.init_schema(db)


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : famille « appareils »."""
    import plans_entretien

    return plans_entretien.deadlines(db, household_id, "appareils",
                                     start, end)


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
