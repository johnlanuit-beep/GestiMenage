"""Option Loisirs & activités : activités du foyer et des membres.

Deuxième module interne de GestiMénage, même approche que Voyages
(voir docs/MODULES.md) : activable par foyer, intégré au shell,
refondu avec l'ancien développement « Loisirs & activités » en une
seule entrée. Activé, le plugin affiche l'option et les activités
déjà en base (abonnements, cartes, cours, historique) y sont reprises
et restent visibles ; désactivé, toute l'option disparaît, données
conservées en base.

Chaque activité est un dossier : type, membre concerné ou famille
entière, statut, rythme ponctuel ou récurrent, budget par saison ou
par an, dépenses réelles rattachées de façon facultative, sources de
financement ouvertes, équilibre forcé indicatif, souvenirs et
archivage distinct du statut.
"""

from __future__ import annotations

MANIFEST = {
    "id": "loisirs",
    "label": "Loisirs & activités",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Option Loisirs & activités activable par foyer : gérer les "
        "activités en cours, à venir et passées du foyer et des "
        "membres, budget par saison ou par an, dépenses réelles "
        "rattachées aux opérations et financement ouvert. Reprend "
        "les activités déjà en base ; désactivée, l'option disparaît "
        "sans perte de données."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Loisirs & activités", "href": "#module/loisirs", "group": "projets"},
    "integration": {
        "mode": "integrated",
        "route": "module/loisirs",
        "group": "projets",
        "label": "Loisirs & activités",
        "icon": "play",
        "fragment": "/api/modules/loisirs/view",
        "script": "/modules/loisirs/static/loisirs.js",
    },
    "echeances": {"fournisseur": True, "description": "Fournisseur d'échéances déclaré pour le centre transversal (Lot 2)."},
    "settings": {"activation": "par foyer, dans Paramètres > Modules"},
}


def init_schema(db) -> None:
    """Tables préfixées du module, isolées par foyer (household_id)."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS loisirs_activites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            title TEXT NOT NULL,
            activity_type TEXT NOT NULL DEFAULT 'autre',
            member_id INTEGER,
            member_name TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT '',
            rhythm TEXT NOT NULL DEFAULT 'recurrent',
            weekday TEXT NOT NULL DEFAULT '',
            schedule TEXT NOT NULL DEFAULT '',
            place TEXT NOT NULL DEFAULT '',
            season TEXT NOT NULL DEFAULT '',
            start_date TEXT NOT NULL DEFAULT '',
            end_date TEXT NOT NULL DEFAULT '',
            provider TEXT NOT NULL DEFAULT '',
            contact TEXT NOT NULL DEFAULT '',
            membership_number TEXT NOT NULL DEFAULT '',
            comments TEXT NOT NULL DEFAULT '',
            budget REAL NOT NULL DEFAULT 0,
            budget_period TEXT NOT NULL DEFAULT 'annee',
            cost REAL NOT NULL DEFAULT 0,
            frequency TEXT NOT NULL DEFAULT '',
            legacy_annual REAL NOT NULL DEFAULT 0,
            force_balance INTEGER NOT NULL DEFAULT 0,
            archived_at TEXT NOT NULL DEFAULT '',
            core_leisure_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_loisirs_activites_household
            ON loisirs_activites(household_id, start_date);
        CREATE UNIQUE INDEX IF NOT EXISTS ix_loisirs_activites_core
            ON loisirs_activites(core_leisure_id)
            WHERE core_leisure_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS loisirs_depenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            activite_id INTEGER NOT NULL
                REFERENCES loisirs_activites(id) ON DELETE CASCADE,
            transaction_id INTEGER NOT NULL UNIQUE
                REFERENCES transactions(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_loisirs_depenses_activite
            ON loisirs_depenses(household_id, activite_id);
        CREATE TABLE IF NOT EXISTS loisirs_financements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            activite_id INTEGER NOT NULL
                REFERENCES loisirs_activites(id) ON DELETE CASCADE,
            source_type TEXT NOT NULL DEFAULT 'autre',
            label TEXT NOT NULL DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            transaction_id INTEGER,
            account_id INTEGER,
            account_label TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_loisirs_financements_activite
            ON loisirs_financements(household_id, activite_id);
        CREATE TABLE IF NOT EXISTS loisirs_souvenirs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            activite_id INTEGER NOT NULL
                REFERENCES loisirs_activites(id) ON DELETE CASCADE,
            label TEXT NOT NULL DEFAULT '',
            reference TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_loisirs_souvenirs_activite
            ON loisirs_souvenirs(household_id, activite_id);
        """
    )


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)

def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : fins d'activité/abonnement."""
    return [{"key": f"loisirs:fin:{row['id']}", "date": row["end_date"],
             "title": f"Fin — {row['title']}",
             "detail": "Fin d'activité ou d'abonnement : renouveler ou arrêter.",
             "amount": row["cost"] or None, "direction": "sortie",
             "family": "loisirs", "view": "module/loisirs",
             "action": "Ouvrir Loisirs & activités"}
            for row in db.execute(
                "SELECT id, title, end_date, cost FROM loisirs_activites "
                "WHERE household_id=? AND archived_at='' AND end_date BETWEEN ? AND ? "
                "ORDER BY end_date", (household_id, start.isoformat(), end.isoformat()))]
