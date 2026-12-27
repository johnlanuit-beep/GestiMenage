"""Option Projets : objectifs concrets du ménage et des membres.

Troisième module interne de GestiMénage, même approche que Voyages
et Loisirs & activités (voir docs/MODULES.md) : activable par foyer,
intégré au shell, refondu avec l'ancien développement « Projets » en
une seule entrée. Activé, le plugin affiche l'option et les projets
déjà en base y sont repris et restent visibles, y compris les
projets liés à un voyage ; désactivé, toute l'option disparaît,
données conservées en base.

Cadre ménage, pas chantier complexe : chaque projet est un objectif
concret à atteindre, avec jalons attribués, budget et financement
ouverts, retour sur investissement indicatif si nécessaire,
baromètre graphique de santé (avancement, délais, budget) et
archivage distinct du statut. Les anciens projets peuvent être
créés sans spécifier tous les détails budgétaires : tout reste
modulable.
"""

from __future__ import annotations

MANIFEST = {
    "id": "projets",
    "label": "Projets",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Option Projets activable par foyer : objectifs concrets du "
        "ménage et des membres, jalons attribués, budget et "
        "financement ouverts, retour sur investissement indicatif et "
        "baromètre de santé du projet. Reprend les projets déjà en "
        "base ; désactivée, l'option disparaît sans perte de données."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Projets", "href": "#module/projets", "group": "projets"},
    "integration": {
        "mode": "integrated",
        "route": "module/projets",
        "group": "projets",
        "label": "Projets",
        "icon": "checklist",
        "fragment": "/api/modules/projets/view",
        "script": "/modules/projets/static/projets.js",
    },
    "settings": {"activation": "par foyer, dans Paramètres > Modules"},
}


def init_schema(db) -> None:
    """Tables préfixées du module, isolées par foyer (household_id)."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS projets_projets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            title TEXT NOT NULL,
            objective TEXT NOT NULL DEFAULT '',
            project_type TEXT NOT NULL DEFAULT 'autre',
            category TEXT NOT NULL DEFAULT '',
            member_id INTEGER,
            member_name TEXT NOT NULL DEFAULT '',
            members_text TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT '',
            priority TEXT NOT NULL DEFAULT 'Moyenne',
            start_date TEXT NOT NULL DEFAULT '',
            target_date TEXT NOT NULL DEFAULT '',
            budget REAL NOT NULL DEFAULT 0,
            legacy_spent REAL NOT NULL DEFAULT 0,
            annual_gain REAL NOT NULL DEFAULT 0,
            roi_notes TEXT NOT NULL DEFAULT '',
            contact TEXT NOT NULL DEFAULT '',
            reference TEXT NOT NULL DEFAULT '',
            comments TEXT NOT NULL DEFAULT '',
            force_balance INTEGER NOT NULL DEFAULT 0,
            archived_at TEXT NOT NULL DEFAULT '',
            edited INTEGER NOT NULL DEFAULT 0,
            core_project_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_projets_projets_household
            ON projets_projets(household_id, target_date);
        CREATE UNIQUE INDEX IF NOT EXISTS ix_projets_projets_core
            ON projets_projets(core_project_id)
            WHERE core_project_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS projets_jalons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            projet_id INTEGER NOT NULL
                REFERENCES projets_projets(id) ON DELETE CASCADE,
            label TEXT NOT NULL DEFAULT '',
            due_date TEXT NOT NULL DEFAULT '',
            member_id INTEGER,
            member_name TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL DEFAULT 'a_faire',
            amount REAL NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT '',
            position INTEGER NOT NULL DEFAULT 0,
            edited INTEGER NOT NULL DEFAULT 0,
            core_step_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_projets_jalons_projet
            ON projets_jalons(household_id, projet_id, position);
        CREATE UNIQUE INDEX IF NOT EXISTS ix_projets_jalons_core
            ON projets_jalons(core_step_id)
            WHERE core_step_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS projets_depenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            projet_id INTEGER NOT NULL
                REFERENCES projets_projets(id) ON DELETE CASCADE,
            transaction_id INTEGER NOT NULL UNIQUE
                REFERENCES transactions(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_projets_depenses_projet
            ON projets_depenses(household_id, projet_id);
        CREATE TABLE IF NOT EXISTS projets_financements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            projet_id INTEGER NOT NULL
                REFERENCES projets_projets(id) ON DELETE CASCADE,
            source_type TEXT NOT NULL DEFAULT 'autre',
            label TEXT NOT NULL DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            transaction_id INTEGER,
            account_id INTEGER,
            account_label TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_projets_financements_projet
            ON projets_financements(household_id, projet_id);
        CREATE TABLE IF NOT EXISTS projets_souvenirs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            projet_id INTEGER NOT NULL
                REFERENCES projets_projets(id) ON DELETE CASCADE,
            label TEXT NOT NULL DEFAULT '',
            reference TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_projets_souvenirs_projet
            ON projets_souvenirs(household_id, projet_id);
        """
    )


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
