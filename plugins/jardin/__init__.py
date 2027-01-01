"""Plugin Jardin intégré au shell (plans d'entretien du foyer).

La logique vit dans ``plans_entretien.py`` (noyau racine partagé par
les quatre plugins d'entretien : maison, véhicule, jardin,
appareils), ce plugin porte l'écran intégré et ses routes.
Activable par foyer, désactivé par défaut, démo fictive en lecture
seule, échéances déclarées vers le Pilotage (famille « jardin »,
adoption opt-in, dédupliquées contre le Lot 5), Milow répond en
lecture seule avec sources quand le plugin est actif. Désactivé,
l'écran disparaît, les données restent.
"""

from __future__ import annotations

MANIFEST = {
    "id": "jardin",
    "label": "Jardin",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Plans de jardin saisonniers ou récurrents (tonte, taille, plantation, arrosage, potager, hivernage…), prochaine échéance calculée depuis la saison encodée ou la dernière réalisation et explicable au clic, historique daté et coûts. Échéances vers le Pilotage, démo fictive en lecture seule."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Jardin", "href": "#module/jardin",
             "group": "foyer"},
    "integration": {
        "mode": "integrated",
        "route": "module/jardin",
        "group": "foyer",
        "label": "Jardin",
        "icon": "leaf",
        "fragment": "/api/modules/jardin/view",
        "script": "/modules/jardin/static/jardin.js",
    },
    "echeances": {"fournisseur": True,
                  "description": "Tonte, taille, plantation, hivernage (famille jardin du Pilotage)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées jardin_, déclarées ici pour le contrat."""
    import plans_entretien

    plans_entretien.init_schema(db)


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : famille « jardin »."""
    import plans_entretien

    return plans_entretien.deadlines(db, household_id, "jardin",
                                     start, end)


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
