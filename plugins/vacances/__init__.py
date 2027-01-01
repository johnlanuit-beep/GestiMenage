"""Option Voyages : voyages passés et à venir, budget et dépenses réelles.

Premier module interne de GestiMénage (voir docs/MODULES.md et l'issue
GitHub n°2). Nom technique historique : ``vacances`` (identifiant, routes
et tables inchangés) ; libellé utilisateur : « Voyages », comme l'option
que le gestionnaire active ou non pour son foyer.

Refonte en une seule option : activé, le plugin affiche l'option
Voyages et les données de l'ancien développement (historique, statuts,
projet lié) y sont reprises et restent visibles ; désactivé, toute
l'option disparaît, données conservées en base. On contrôle les voyages
passés, en cours et à venir comme des budgets, en rattachant de vraies
opérations du foyer, sans double comptage.
"""

from __future__ import annotations

MANIFEST = {
    "id": "vacances",
    "label": "Voyages",
    "version": "0.5.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Option Voyages activable par foyer : contrôler et gérer les "
        "voyages passés, en cours et à venir, budget prévisionnel et "
        "dépenses réelles rattachées aux opérations. Reprend les "
        "données Voyages déjà en base ; désactivée, l'option disparaît "
        "sans perte de données."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Voyages", "href": "#module/vacances", "group": "projets"},
    # Vue intégrée au shell GestiMénage : le cœur insère le fragment du
    # module dans sa zone de contenu et charge son script à la demande.
    # Aucune page autonome, aucun en-tête propre au module.
    "integration": {
        "mode": "integrated",
        "route": "module/vacances",
        "group": "projets",
        "label": "Voyages",
        "icon": "globe",
        "fragment": "/api/modules/vacances/view",
        "script": "/modules/vacances/static/vacances.js",
    },
    "echeances": {"fournisseur": True, "description": "Fournisseur d'échéances déclaré pour le centre transversal (Lot 2)."},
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
            status TEXT NOT NULL DEFAULT '',
            force_balance INTEGER NOT NULL DEFAULT 0,
            agency TEXT NOT NULL DEFAULT '',
            company TEXT NOT NULL DEFAULT '',
            departure_airport TEXT NOT NULL DEFAULT '',
            arrival_airport TEXT NOT NULL DEFAULT '',
            booking_reference TEXT NOT NULL DEFAULT '',
            comments TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            core_trip_id INTEGER,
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
        CREATE TABLE IF NOT EXISTS vacances_financements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            voyage_id INTEGER NOT NULL REFERENCES vacances_voyages(id) ON DELETE CASCADE,
            source_type TEXT NOT NULL DEFAULT 'autre',
            label TEXT NOT NULL DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            transaction_id INTEGER,
            account_id INTEGER,
            account_label TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_vacances_financements_voyage
            ON vacances_financements(household_id, voyage_id);
        CREATE TABLE IF NOT EXISTS vacances_etapes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            voyage_id INTEGER NOT NULL REFERENCES vacances_voyages(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            place TEXT NOT NULL DEFAULT '',
            start_date TEXT NOT NULL DEFAULT '',
            end_date TEXT NOT NULL DEFAULT '',
            budget REAL NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            position INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_vacances_etapes_voyage
            ON vacances_etapes(household_id, voyage_id, position, start_date);
        CREATE TABLE IF NOT EXISTS vacances_souvenirs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            voyage_id INTEGER NOT NULL REFERENCES vacances_voyages(id) ON DELETE CASCADE,
            label TEXT NOT NULL DEFAULT '',
            reference TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_vacances_souvenirs_voyage
            ON vacances_souvenirs(household_id, voyage_id);
        """
    )
    # Migration douce des bases créées par le prototype 0.1.0 : association
    # facultative, un-à-un, à une fiche de l'historique Voyages du cœur.
    # Pas de clé étrangère vers la table du cœur : le module reste découplé
    # et une fiche historique supprimée laisse simplement un lien orphelin
    # ignoré à l'affichage.
    columns = {
        row[1] for row in db.execute("PRAGMA table_info(vacances_voyages)")
    }
    if "core_trip_id" not in columns:
        db.execute(
            "ALTER TABLE vacances_voyages ADD COLUMN core_trip_id INTEGER"
        )
    voyage_columns = {
        row[1] for row in db.execute("PRAGMA table_info(vacances_voyages)")
    }
    # Migration douce de l'archivage (0.5.0) : distinct du statut,
    # un voyage archivé sort de la liste principale sans perte.
    if "archived_at" not in voyage_columns:
        db.execute(
            "ALTER TABLE vacances_voyages ADD COLUMN archived_at "
            "TEXT NOT NULL DEFAULT ''"
        )
    # Migration douce du dossier voyage (0.4.0) pour les bases déjà
    # déployées : colonnes ajoutées sans perte, valeurs par défaut neutres.
    for column, definition in {
        "status": "TEXT NOT NULL DEFAULT ''",
        "force_balance": "INTEGER NOT NULL DEFAULT 0",
        "agency": "TEXT NOT NULL DEFAULT ''",
        "company": "TEXT NOT NULL DEFAULT ''",
        "departure_airport": "TEXT NOT NULL DEFAULT ''",
        "arrival_airport": "TEXT NOT NULL DEFAULT ''",
        "booking_reference": "TEXT NOT NULL DEFAULT ''",
        "comments": "TEXT NOT NULL DEFAULT ''",
    }.items():
        if column not in voyage_columns:
            db.execute(
                f"ALTER TABLE vacances_voyages ADD COLUMN {column} {definition}"
            )
    depense_columns = {
        row[1] for row in db.execute("PRAGMA table_info(vacances_depenses)")
    }
    if "etape_id" not in depense_columns:
        db.execute(
            "ALTER TABLE vacances_depenses ADD COLUMN etape_id INTEGER "
            "REFERENCES vacances_etapes(id) ON DELETE SET NULL"
        )
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_vacances_voyages_core_trip "
        "ON vacances_voyages(core_trip_id) WHERE core_trip_id IS NOT NULL"
    )


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)

def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : départs et étapes de voyages."""
    items = []
    for row in db.execute(
            "SELECT id, title, destination, start_date, budget FROM vacances_voyages "
            "WHERE household_id=? AND archived_at='' AND start_date BETWEEN ? AND ? "
            "ORDER BY start_date", (household_id, start.isoformat(), end.isoformat())):
        items.append({"key": f"vacances:depart:{row['id']}", "date": row["start_date"],
                      "title": f"Départ — {row['title']}",
                      "detail": row["destination"] or "Voyage à venir.",
                      "amount": None, "direction": "neutre", "family": "vacances",
                      "view": "module/vacances", "action": "Ouvrir Voyages"})
    for row in db.execute(
            "SELECT e.id, e.name, e.start_date, v.title FROM vacances_etapes e "
            "JOIN vacances_voyages v ON v.id=e.voyage_id WHERE e.household_id=? "
            "AND v.archived_at='' AND e.start_date BETWEEN ? AND ? ORDER BY e.start_date",
            (household_id, start.isoformat(), end.isoformat())):
        items.append({"key": f"vacances:etape:{row['id']}", "date": row["start_date"],
                      "title": f"{row['title']} — {row['name']}",
                      "detail": "Étape de voyage.", "amount": None,
                      "direction": "neutre", "family": "vacances",
                      "view": "module/vacances", "action": "Ouvrir Voyages"})
    return items
