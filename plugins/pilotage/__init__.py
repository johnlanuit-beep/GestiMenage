"""Plugin Pilotage du foyer : couche transversale (Lot 2, audit §3.7/§7/§9).

Centre d'alertes unifié avec mémoire, seuils et niveaux, adoption par
familles de règles, checklist vivante adoptable avec revue mensuelle
au pivot, calendrier des 60 prochains jours alimenté par les
fournisseurs d'échéances déclarés par chaque plugin actif, prévision
de trésorerie 30/60/90 jours par compte explicable au clic,
recherche globale v1 et engagements récurrents unifiés en lecture
seule.

Répartition noyau / plugin, comme Entretien : la logique vit dans
``transversal.py`` (noyau) — la cloche d'alertes respecte mémoire,
seuils et adoption même plugin désactivé. Le plugin, activable par
foyer et actif par défaut, porte l'écran intégré. Désactivé, l'écran
disparaît, les données restent. En démo : données fictives, lecture
seule, écritures visiblement désactivées.
"""

from __future__ import annotations

MANIFEST = {
    "id": "pilotage",
    "label": "Pilotage du foyer",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Couche transversale intégrée au shell : centre d'alertes "
        "unifié avec mémoire (vu, reporter, écarter, ne plus "
        "signaler), seuils réglables, niveaux et adoption par "
        "familles de règles pour éviter la fatigue d'alerte ; "
        "checklist vivante adoptable, éléments manuels et revue "
        "mensuelle au jour pivot ; calendrier des 60 prochains jours "
        "alimenté par les fournisseurs d'échéances déclarés par "
        "chaque plugin actif ; prévision de trésorerie 30/60/90 "
        "jours par compte, explicable au clic, sans double comptage "
        "avec le prévisionnel mensuel ; recherche globale v1 ; "
        "engagements récurrents unifiés en lecture seule."
    ),
    "default_enabled": True,
    "demo_enabled": True,
    "menu": {"label": "Pilotage du foyer", "href": "#module/pilotage",
             "group": "budget"},
    "integration": {
        "mode": "integrated",
        "route": "module/pilotage",
        "group": "budget",
        "label": "Pilotage du foyer",
        "icon": "compass",
        "fragment": "/api/modules/pilotage/view",
        "script": "/modules/pilotage/static/pilotage.js",
    },
    "echeances": {"fournisseur": False,
                  "description": "Le pilotage consomme les échéances des autres plugins, il n'en produit pas."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables transversales du noyau, déclarées ici pour le contrat."""
    import transversal

    transversal.init_schema(db)


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : aucun, le pilotage consomme."""
    return []


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
