"""Plugin Énergie intégré au shell (Lot 5, audit §3.6/§9).

La logique vit dans ``quotidien.py`` (noyau partagé par les trois
plugins du Lot 5), ce plugin porte l'écran intégré et ses routes.
Activable par foyer, désactivé par défaut, démo fictive en lecture
seule, échéances déclarées vers le Pilotage (famille « energie »,
adoption opt-in), Milow répond en lecture seule avec sources quand
le plugin est actif. Désactivé, l'écran disparaît, les données
restent.
"""

from __future__ import annotations

MANIFEST = {
    "id": "energie",
    "label": "Énergie",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Énergie et eau, intégré au shell : compteurs et contrats (électricité, gaz, eau, mazout, pellets), relevés d'index ou livraisons datés, consommation entre relevés et coût estimé explicables au clic (différence d'index, jours, prix unitaire encodé, redevance fixe proratisée ; la facture du fournisseur fait foi). Échéances de contrat et de relevé vers le Pilotage, démo fictive en lecture seule."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Énergie", "href": "#module/energie",
             "group": "foyer"},
    "integration": {
        "mode": "integrated",
        "route": "module/energie",
        "group": "foyer",
        "label": "Énergie",
        "icon": "bolt",
        "fragment": "/api/modules/energie/view",
        "script": "/modules/energie/static/energie.js",
    },
    "echeances": {"fournisseur": True,
                  "description": "Fins de contrat et relevés à faire (famille energie du Pilotage)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées energie_, déclarées ici pour le contrat."""
    import quotidien

    quotidien.init_schema(db)


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : famille « energie »."""
    import quotidien

    return quotidien.deadlines(db, household_id, "energie", start, end)


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
