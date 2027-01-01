"""Option Santé : suivi médical des membres du foyer.

Même approche que Voyages, Loisirs et Projets : plugin interne
activable par foyer, intégré au shell, refondu avec l'ancien
développement Santé en une seule entrée. Activé, il affiche les
praticiens et la ligne du temps médicale déjà en base ; désactivé,
toute l'option disparaît, données conservées.
"""

from __future__ import annotations

MANIFEST = {
    "id": "sante",
    "label": "Santé",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Option Santé activable par foyer : praticiens de la famille, "
        "ligne du temps médicale par membre, pathologies, traitements, "
        "hospitalisations, vaccinations, suivis et documents. Reprend "
        "les données déjà en base ; désactivée, l'option disparaît "
        "sans perte."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Santé", "href": "#module/sante", "group": "protection"},
    "integration": {
        "mode": "integrated",
        "route": "module/sante",
        "group": "protection",
        "label": "Santé",
        "icon": "heart",
        "fragment": "/api/modules/sante/view",
        "script": "/modules/sante/static/sante.js",
    },
    "echeances": {"fournisseur": True, "description": "Fournisseur d'échéances déclaré pour le centre transversal (Lot 2)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées du module, isolées par foyer (household_id)."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS sante_praticiens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            name TEXT NOT NULL,
            specialty TEXT NOT NULL DEFAULT 'Médecin généraliste',
            practice TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            core_practitioner_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ix_sante_praticiens_core
            ON sante_praticiens(core_practitioner_id)
            WHERE core_practitioner_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS sante_entrees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            member_id INTEGER NOT NULL,
            member_name TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL DEFAULT 'Pathologie',
            title TEXT NOT NULL,
            start_date TEXT NOT NULL DEFAULT '',
            end_date TEXT NOT NULL DEFAULT '',
            next_review_date TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'En cours',
            praticien_id INTEGER REFERENCES sante_praticiens(id) ON DELETE SET NULL,
            diagnosis TEXT NOT NULL DEFAULT '',
            treatment TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            core_record_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_sante_entrees_household
            ON sante_entrees(household_id, member_id, start_date);
        CREATE UNIQUE INDEX IF NOT EXISTS ix_sante_entrees_core
            ON sante_entrees(core_record_id)
            WHERE core_record_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS sante_depenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            entree_id INTEGER NOT NULL REFERENCES sante_entrees(id) ON DELETE CASCADE,
            transaction_id INTEGER NOT NULL UNIQUE
                REFERENCES transactions(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS sante_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            entree_id INTEGER NOT NULL REFERENCES sante_entrees(id) ON DELETE CASCADE,
            label TEXT NOT NULL DEFAULT '',
            reference TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS sante_suppressions (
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
    """Fournisseur d'échéances déclaré (Lot 2) : prochains suivis santé."""
    items = []
    for row in db.execute(
            "SELECT id, title, member_name, next_review_date, end_date FROM sante_entrees "
            "WHERE household_id=? AND archived_at='' ORDER BY title", (household_id,)):
        due = row["next_review_date"] or row["end_date"]
        if due and start.isoformat() <= due <= end.isoformat():
            items.append({"key": f"sante:suivi:{row['id']}", "date": due,
                          "title": row["title"],
                          "detail": ("Prochain suivi" + (f" — {row['member_name']}" if row["member_name"] else "") + "."),
                          "amount": None, "direction": "neutre", "family": "sante",
                          "view": "module/sante", "action": "Ouvrir Santé"})
    return items
