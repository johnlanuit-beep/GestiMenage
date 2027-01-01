"""Plugin Foyer réel : le foyer tel qu'il vit (Lot 4, audit §3.5/§9).

Membres et droits par rôle (modèle décidé et affiché, présence et
périodes, convention de participation), dépenses partagées et
remboursements entre membres et tiers avec soldes « qui doit quoi »
explicables, enfants et garde (rythme informatif, pension
alimentaire typée), suivi de soins des animaux du cœur, inventaire
du foyer avec garanties. Général pour tous les foyers, intégré au
shell, activable par foyer (désactivé par défaut), démo fictive en
lecture seule, échéances déclarées vers le Pilotage (famille
« foyer », adoption opt-in), Milow répond en lecture seule avec
sources quand le plugin est actif.

Répartition noyau / plugin, comme Entretien et Pilotage : la logique
vit dans ``foyer.py`` (fichier racine, copié dans l'image Docker),
le plugin porte l'écran intégré et ses routes. Désactivé, l'écran
disparaît, les données restent.
"""

from __future__ import annotations

MANIFEST = {
    "id": "foyer",
    "label": "Foyer réel",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Le foyer tel qu'il vit, intégré au shell : membres et droits "
        "par rôle (gestionnaire, contributeur, lecture seule, enfant, "
        "invité temporaire) avec statut de présence, périodes et "
        "convention de participation ; dépenses partagées et "
        "remboursements entre membres et tiers, soldes « qui doit "
        "quoi » explicables au clic et règlement proposé en un "
        "minimum de virements, sans double comptage avec le budget ; "
        "enfants et garde (mode et rythme informatifs, autre parent, "
        "pension alimentaire reçue ou versée) ; suivi de soins des "
        "animaux (vétérinaire, puce, vaccins) ; inventaire du foyer "
        "(valeurs, numéros de série, garanties, assurance). "
        "Échéances vers le Pilotage, démo fictive en lecture seule."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Foyer réel", "href": "#module/foyer",
             "group": "foyer"},
    "integration": {
        "mode": "integrated",
        "route": "module/foyer",
        "group": "foyer",
        "label": "Foyer réel",
        "icon": "home",
        "fragment": "/api/modules/foyer/view",
        "script": "/modules/foyer/static/foyer.js",
    },
    "echeances": {"fournisseur": True,
                  "description": "Pension alimentaire, révision de garde, "
                                 "soins animaux, fins de garantie et de "
                                 "présence (famille foyer du Pilotage)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées foyer_, déclarées ici pour le contrat."""
    import foyer

    foyer.init_schema(db)


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : famille « foyer »."""
    import foyer

    return foyer.deadlines(db, household_id, start, end)


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
