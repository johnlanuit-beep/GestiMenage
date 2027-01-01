"""Option Entretien du foyer : maintenance visible dans l'app (§8).

Dernier volet du Lot 1 « Confiance dans les chiffres » : journal
d'audit des changements (§8.3), export complet du foyer et
restauration de test (§8.2), qualité des données v1 (§8.4).

Répartition noyau / plugin, comme le demande l'audit : la
journalisation et l'export sont du noyau, toujours actifs — un foyer
qui désactive ce plugin continue d'être journalisé et peut toujours
exporter via l'API du cœur. Le plugin, activable par foyer et actif
par défaut, porte l'écran intégré de consultation (journal filtré,
manifeste d'export, restauration de test, constats qualité avec
mémoire des ignorés). Désactivé, l'écran disparaît, les données
(journal, constats ignorés) restent en base.

En démo : journal fictif consultable, manifeste et restauration de
test sur données fictives, aucun téléchargement d'export, aucune
écriture (lecture seule).
"""

from __future__ import annotations

MANIFEST = {
    "id": "entretien",
    "label": "Entretien du foyer",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Maintenance du foyer intégrée au shell : journal d'audit des "
        "changements (qui, quand, quoi, avant/après, jamais modifiable "
        "depuis l'interface), export complet du foyer en formats "
        "ouverts avec manifeste et restauration de test sans écraser "
        "la production, qualité des données v1 (doublons probables, "
        "opérations orphelines, comptes sans jalon depuis 60 jours, "
        "écarts de rapprochement, épargne négative, fiches "
        "incomplètes) avec constats ignorables avec mémoire et aucune "
        "correction automatique. Journalisation et export restent "
        "actifs même plugin désactivé ; seul l'écran disparaît."
    ),
    "default_enabled": True,
    "demo_enabled": True,
    "menu": {"label": "Entretien du foyer", "href": "#module/entretien",
             "group": "foyer"},
    "integration": {
        "mode": "integrated",
        "route": "module/entretien",
        "group": "foyer",
        "label": "Entretien du foyer",
        "icon": "wrench",
        "fragment": "/api/modules/entretien/view",
        "script": "/modules/entretien/static/entretien.js",
    },
    "echeances": {"fournisseur": False, "description": "Fournisseur d'échéances déclaré pour le centre transversal (Lot 2)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables du noyau maintenance (journal, ignorés), idempotent.

    Elles vivent dans ``maintenance.py`` car la journalisation est du
    noyau ; le plugin les déclare ici pour le contrat des modules.
    """
    import maintenance

    maintenance.init_schema(db)


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)

def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : l'entretien n'a pas d'échéance datée propre."""
    return []
