"""Plugin Véhicule intégré au shell (Lot 5, audit §3.6/§9).

La logique vit dans ``quotidien.py`` (noyau partagé par les trois
plugins du Lot 5), ce plugin porte l'écran intégré et ses routes.
Activable par foyer, désactivé par défaut, démo fictive en lecture
seule, échéances déclarées vers le Pilotage (famille « vehicule »,
adoption opt-in), Milow répond en lecture seule avec sources quand
le plugin est actif. Désactivé, l'écran disparaît, les données
restent.
"""

from __future__ import annotations

MANIFEST = {
    "id": "vehicule",
    "label": "Véhicule",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Véhicules du foyer, intégré au shell : fiches (assurance, contrôle technique, prochain entretien, pneus montés et permutation), entretiens et contrôles techniques datés au kilométrage, pleins de carburant ou recharges avec consommation de plein à plein explicable au clic, coût au kilomètre et coût annuel de roulement. Échéances vers le Pilotage, démo fictive en lecture seule."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Véhicule", "href": "#module/vehicule",
             "group": "foyer"},
    "integration": {
        "mode": "integrated",
        "route": "module/vehicule",
        "group": "foyer",
        "label": "Véhicule",
        "icon": "car",
        "fragment": "/api/modules/vehicule/view",
        "script": "/modules/vehicule/static/vehicule.js",
    },
    "echeances": {"fournisseur": True,
                  "description": "Contrôle technique, renouvellement d'assurance, entretiens et permutation des pneus (famille vehicule du Pilotage)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées vehicule_, déclarées ici pour le contrat."""
    import quotidien

    quotidien.init_schema(db)


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : famille « vehicule »."""
    import quotidien

    return quotidien.deadlines(db, household_id, "vehicule", start, end)


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
