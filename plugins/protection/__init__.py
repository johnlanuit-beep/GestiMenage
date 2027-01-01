"""Option Protection : assurances du foyer et des membres.

Même approche que Voyages, Loisirs et Projets : plugin interne
activable par foyer, intégré au shell, refondu avec l'ancien
développement Assurances en une seule entrée. Activé, il affiche les
compagnies, courtiers, polices, primes, échéances, renouvellements et
historique déjà en base ; désactivé, toute l'option disparaît, données
conservées.
"""

from __future__ import annotations

MANIFEST = {
    "id": "protection",
    "label": "Protection",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Option Protection activable par foyer : compagnies, courtiers, "
        "polices d'assurance, primes, échéances, renouvellements, "
        "historique des contrats et documents. Reprend les assurances "
        "déjà en base ; désactivée, l'option disparaît sans perte."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Protection", "href": "#module/protection", "group": "protection"},
    "integration": {
        "mode": "integrated",
        "route": "module/protection",
        "group": "protection",
        "label": "Protection",
        "icon": "shield",
        "fragment": "/api/modules/protection/view",
        "script": "/modules/protection/static/protection.js",
    },
    "echeances": {"fournisseur": True, "description": "Fournisseur d'échéances déclaré pour le centre transversal (Lot 2)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées du module, isolées par foyer (household_id)."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS protection_compagnies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            name TEXT NOT NULL,
            company_type TEXT NOT NULL DEFAULT 'Assureur',
            contact_name TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL DEFAULT '',
            website TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            core_company_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ix_protection_compagnies_core
            ON protection_compagnies(core_company_id)
            WHERE core_company_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS protection_polices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            label TEXT NOT NULL,
            policy_type TEXT NOT NULL DEFAULT 'Autre',
            policy_number TEXT NOT NULL DEFAULT '',
            member_id INTEGER,
            member_name TEXT NOT NULL DEFAULT '',
            compagnie_id INTEGER REFERENCES protection_compagnies(id) ON DELETE SET NULL,
            courtier_id INTEGER REFERENCES protection_compagnies(id) ON DELETE SET NULL,
            holder_name TEXT NOT NULL DEFAULT '',
            start_date TEXT NOT NULL DEFAULT '',
            end_date TEXT NOT NULL DEFAULT '',
            renewal_date TEXT NOT NULL DEFAULT '',
            premium REAL NOT NULL DEFAULT 0,
            frequency TEXT NOT NULL DEFAULT 'Mensuel',
            payment_day INTEGER NOT NULL DEFAULT 1,
            coverage TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Active',
            notes TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            core_policy_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_protection_polices_household
            ON protection_polices(household_id, status, renewal_date);
        CREATE UNIQUE INDEX IF NOT EXISTS ix_protection_polices_core
            ON protection_polices(core_policy_id)
            WHERE core_policy_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS protection_historique (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            police_id INTEGER NOT NULL REFERENCES protection_polices(id) ON DELETE CASCADE,
            date TEXT NOT NULL DEFAULT '',
            event TEXT NOT NULL DEFAULT 'Avenant',
            premium REAL NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT '',
            core_history_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ix_protection_historique_core
            ON protection_historique(core_history_id)
            WHERE core_history_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS protection_depenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            police_id INTEGER NOT NULL REFERENCES protection_polices(id) ON DELETE CASCADE,
            transaction_id INTEGER NOT NULL UNIQUE
                REFERENCES transactions(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS protection_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            police_id INTEGER NOT NULL REFERENCES protection_polices(id) ON DELETE CASCADE,
            label TEXT NOT NULL DEFAULT '',
            reference TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS protection_suppressions (
            household_id TEXT NOT NULL DEFAULT 'default',
            kind TEXT NOT NULL,
            core_id INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (household_id, kind, core_id)
        );
        """
    )


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)

def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : renouvellements et fins de polices."""
    items = []
    for row in db.execute(
            "SELECT id, label, renewal_date, end_date, premium FROM protection_polices "
            "WHERE household_id=? AND archived_at='' AND status='Active' ORDER BY label",
            (household_id,)):
        due = row["renewal_date"] or row["end_date"]
        if due and start.isoformat() <= due <= end.isoformat():
            items.append({"key": f"protection:police:{row['id']}", "date": due,
                          "title": row["label"],
                          "detail": "Renouvellement ou fin de police : comparer avant de reconduire.",
                          "amount": row["premium"] or None, "direction": "sortie",
                          "family": "protection", "view": "module/protection",
                          "action": "Ouvrir Protection"})
    return items
