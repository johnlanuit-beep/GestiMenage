"""Plugin Maison intégré au shell (Lot 5, audit §3.6/§9).

La logique vit dans ``quotidien.py`` (noyau partagé par les trois
plugins du Lot 5), ce plugin porte l'écran intégré et ses routes.
Activable par foyer, désactivé par défaut, démo fictive en lecture
seule, échéances déclarées vers le Pilotage (famille « maison »,
adoption opt-in), Milow répond en lecture seule avec sources quand
le plugin est actif. Désactivé, l'écran disparaît, les données
restent.
"""

from __future__ import annotations

MANIFEST = {
    "id": "maison",
    "label": "Maison",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Maison et équipements, intégré au shell : équipements et installations (chauffage, toiture, électroménager, ventilation…), garanties et manuels référencés (lien ou lieu de rangement, jamais hébergés), entretiens récurrents (chaudière, ramonage, VMC et filtres, gouttières…) avec prochaine échéance et coût des 12 derniers mois explicable au clic. Échéances vers le Pilotage, démo fictive en lecture seule."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Maison", "href": "#module/maison",
             "group": "foyer"},
    "integration": {
        "mode": "integrated",
        "route": "module/maison",
        "group": "foyer",
        "label": "Maison",
        "icon": "home",
        "fragment": "/api/modules/maison/view",
        "script": "/modules/maison/static/maison.js",
    },
    "echeances": {"fournisseur": True,
                  "description": "Fins de garantie et entretiens de la maison (famille maison du Pilotage)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées maison_, déclarées ici pour le contrat."""
    import quotidien

    quotidien.init_schema(db)


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : famille « maison »."""
    import quotidien

    return quotidien.deadlines(db, household_id, "maison", start, end)


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
