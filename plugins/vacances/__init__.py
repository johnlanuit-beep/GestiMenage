"""Module Vacances : voyages du foyer, budget et dépenses rattachées.

Premier module interne de GestiMénage (voir docs/MODULES.md et l'issue
GitHub n°2). Il complète la section Voyages existante sans la remplacer :
ici, on suit un voyage comme un budget, en rattachant de vraies opérations
du foyer au lieu de ressaisir un montant dépensé.
"""

from __future__ import annotations

MANIFEST = {
    "id": "vacances",
    "label": "Vacances",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Voyages du foyer : budget prévisionnel, participants et dépenses "
        "réelles rattachées aux opérations du ménage."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Vacances", "href": "/vacances", "group": "projets"},
    "settings": {"activation": "par foyer, dans Paramètres > Modules"},
}


def init_schema(db) -> None:
    """Tables préfixées du module, isolées par foyer (household_id)."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS vacances_voyages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            title TEXT NOT NULL,
            destination TEXT NOT NULL DEFAULT '',
            start_date TEXT NOT NULL DEFAULT '',
            end_date TEXT NOT NULL DEFAULT '',
            participants TEXT NOT NULL DEFAULT '',
            budget REAL NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_vacances_voyages_household
            ON vacances_voyages(household_id, start_date);
        CREATE TABLE IF NOT EXISTS vacances_depenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            voyage_id INTEGER NOT NULL REFERENCES vacances_voyages(id) ON DELETE CASCADE,
            transaction_id INTEGER NOT NULL UNIQUE
                REFERENCES transactions(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_vacances_depenses_voyage
            ON vacances_depenses(household_id, voyage_id);
        """
    )


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
