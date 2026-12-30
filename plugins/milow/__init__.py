"""Plugin Milow : assistant du ménage, en lecture seule (MVP).

Milow répond aux questions du gestionnaire à partir des données du
foyer actif uniquement : composition, comptes, opérations, emprunts,
projets et, s'ils sont activés, les autres modules (pension, fiscal,
voyages, loisirs, protection, santé). Le moteur du MVP est local et
déterministe : aucun appel réseau, aucune clé API, aucune écriture
dans les données du ménage. L'interface fournisseur est prévue pour
brancher plus tard un moteur IA externe, désactivé par défaut et
sans stockage de secret tant qu'un stockage sûr n'est pas en place.
Activable par foyer, intégré au shell (avatar flottant + vue) ;
désactivé, Milow disparaît sans perte.
"""

from __future__ import annotations

MANIFEST = {
    "id": "milow",
    "label": "Milow — Assistant",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Assistant du ménage en lecture seule : avatar flottant et "
        "chat intégré au shell, réponses chiffrées et sourcées sur "
        "la composition du foyer, les soldes, les opérations, les "
        "emprunts, les projets et les modules activés, avec "
        "tableaux, graphique et export PDF. Moteur local "
        "déterministe dans le MVP : aucun appel externe, aucune "
        "écriture. Désactivé, l'option disparaît sans perte."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Milow — Assistant", "href": "#module/milow", "group": "budget"},
    "integration": {
        "mode": "integrated",
        "route": "module/milow",
        "group": "budget",
        "label": "Milow — Assistant",
        "icon": "sparkle",
        "fragment": "/api/modules/milow/view",
        "script": "/modules/milow/static/milow.js",
    },
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées du module, isolées par foyer (household_id).

    Seul l'historique de conversation et les réglages du module y
    vivent : Milow n'écrit jamais dans les tables du ménage.
    """
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS milow_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            role TEXT NOT NULL DEFAULT 'user',
            text TEXT NOT NULL DEFAULT '',
            intent TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_milow_messages_household
            ON milow_messages(household_id, id);
        CREATE TABLE IF NOT EXISTS milow_settings (
            household_id TEXT PRIMARY KEY,
            provider TEXT NOT NULL DEFAULT 'local',
            model TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
