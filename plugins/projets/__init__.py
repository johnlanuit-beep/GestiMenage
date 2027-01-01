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

Suivi d'argent sans double comptage : les dépenses réelles sont la
somme de trois entrées distinctes, chacune comptée une seule fois —
opérations existantes rattachées (une opération ne peut être
rattachée qu'à un seul projet, voyage ou activité), opérations
« extra » hors opération courante (achat carte Visa ou Mastercard,
espèces…), et paiements de jalons (acompte ou totalité). Un jalon
porte deux statuts : la tâche (à faire, en cours, fait) et le
montant (devis proposé, devis validé, payé en acompte ou en
totalité). Les devis validés alimentent une tuile « Budget sur base
des devis » distincte du budget estimé d'origine, pour voir la
déviance sans le réécrire.

Clôture définitive d'un jalon : tâche « Fait » et devis payé en
totalité (payé >= devis > 0) verrouillent le jalon — libellé
« Clôturé définitivement », modification, suppression, déplacement
et retrait de paiement bloqués côté interface et serveur. Seule une
réouverture explicite du gestionnaire (confirmation, note
facultative, trace qui/quand journalisée dans
``projets_jalons_journal`` et visible sur la fiche) le rend à
nouveau modifiable ; il se reclôture alors explicitement, ou
automatiquement si les conditions cessent puis redeviennent vraies.
Un acompte ne verrouille rien. La migration douce clôture les
jalons déjà fait et payés en totalité, sans perte et de façon
idempotente, sans jamais rouvrir un jalon rouvert par le
gestionnaire.
"""

from __future__ import annotations

MANIFEST = {
    "id": "projets",
    "label": "Projets",
    "version": "0.3.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Option Projets activable par foyer : objectifs concrets du "
        "ménage et des membres, jalons attribués déplaçables avec "
        "statuts tâche et montant (devis proposé, validé, payé), "
        "budget estimé et budget sur base des devis, dépenses "
        "réelles sans double comptage (opérations rattachées, "
        "opérations extra carte ou espèces, paiements de jalons), "
        "clôture définitive des jalons faits et payés en totalité "
        "avec réouverture explicite tracée, "
        "financement ouvert, retour sur investissement indicatif et "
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
    "echeances": {"fournisseur": True, "description": "Fournisseur d'échéances déclaré pour le centre transversal (Lot 2)."},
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
            quote_state TEXT NOT NULL DEFAULT 'propose',
            validated INTEGER NOT NULL DEFAULT 0,
            closed INTEGER NOT NULL DEFAULT 0,
            closed_at TEXT NOT NULL DEFAULT '',
            closed_by TEXT NOT NULL DEFAULT '',
            closure_reopened INTEGER NOT NULL DEFAULT 0,
            reopened_at TEXT NOT NULL DEFAULT '',
            reopened_by TEXT NOT NULL DEFAULT '',
            reopen_note TEXT NOT NULL DEFAULT '',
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
        CREATE TABLE IF NOT EXISTS projets_operations_extra (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            projet_id INTEGER NOT NULL
                REFERENCES projets_projets(id) ON DELETE CASCADE,
            source TEXT NOT NULL DEFAULT 'autre',
            label TEXT NOT NULL DEFAULT '',
            date TEXT NOT NULL DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_projets_extra_projet
            ON projets_operations_extra(household_id, projet_id, date);
        CREATE TABLE IF NOT EXISTS projets_paiements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            projet_id INTEGER NOT NULL
                REFERENCES projets_projets(id) ON DELETE CASCADE,
            jalon_id INTEGER NOT NULL
                REFERENCES projets_jalons(id) ON DELETE CASCADE,
            source TEXT NOT NULL DEFAULT 'autre',
            label TEXT NOT NULL DEFAULT '',
            date TEXT NOT NULL DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT '',
            transaction_id INTEGER UNIQUE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_projets_paiements_projet
            ON projets_paiements(household_id, projet_id, jalon_id);
        CREATE TABLE IF NOT EXISTS projets_jalons_journal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            projet_id INTEGER NOT NULL
                REFERENCES projets_projets(id) ON DELETE CASCADE,
            jalon_id INTEGER NOT NULL
                REFERENCES projets_jalons(id) ON DELETE CASCADE,
            action TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_projets_jalons_journal
            ON projets_jalons_journal(household_id, projet_id, jalon_id, id);
        """
    )
    # Migration douce des bases existantes : statut du montant,
    # validation et clôture des jalons, sans perte. Les jalons déjà
    # « fait » restent en devis proposé tant que le gestionnaire ne
    # les valide pas : rien n'entre tout seul dans la tuile devis.
    additions = {
        "projets_jalons": {
            "quote_state": "TEXT NOT NULL DEFAULT 'propose'",
            "validated": "INTEGER NOT NULL DEFAULT 0",
            "closed": "INTEGER NOT NULL DEFAULT 0",
            "closed_at": "TEXT NOT NULL DEFAULT ''",
            "closed_by": "TEXT NOT NULL DEFAULT ''",
            "closure_reopened": "INTEGER NOT NULL DEFAULT 0",
            "reopened_at": "TEXT NOT NULL DEFAULT ''",
            "reopened_by": "TEXT NOT NULL DEFAULT ''",
            "reopen_note": "TEXT NOT NULL DEFAULT ''",
        },
    }
    for table, columns in additions.items():
        existing = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        for column, definition in columns.items():
            if column not in existing:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    # Migration douce de la clôture définitive : un jalon déjà
    # « Fait » et payé en totalité (payé >= devis > 0) apparaît
    # clôturé définitivement, sans perte de données. Idempotente :
    # ne touche ni les jalons déjà clôturés, ni ceux que le
    # gestionnaire a explicitement rouverts (closure_reopened), ni
    # les acomptes. La trace journalisée n'est créée qu'une fois.
    db.execute(
        """
        UPDATE projets_jalons
        SET closed = 1,
            closed_at = CASE WHEN closed_at = ''
                             THEN CURRENT_TIMESTAMP ELSE closed_at END,
            closed_by = CASE WHEN closed_by = ''
                             THEN 'Clôture automatique' ELSE closed_by END
        WHERE closed = 0 AND closure_reopened = 0
          AND state = 'fait' AND amount > 0
          AND COALESCE((
                SELECT SUM(p.amount) FROM projets_paiements p
                WHERE p.jalon_id = projets_jalons.id
                  AND p.household_id = projets_jalons.household_id
              ), 0) >= amount - 0.005
        """
    )
    db.execute(
        """
        INSERT INTO projets_jalons_journal(
            household_id, projet_id, jalon_id, action, actor, note, created_at)
        SELECT j.household_id, j.projet_id, j.id, 'cloture',
               CASE WHEN j.closed_by = '' THEN 'Clôture automatique'
                    ELSE j.closed_by END,
               'Jalon fait et payé en totalité : clôturé définitivement.',
               CASE WHEN j.closed_at = '' THEN CURRENT_TIMESTAMP
                    ELSE j.closed_at END
        FROM projets_jalons j
        WHERE j.closed = 1 AND j.closure_reopened = 0
          AND NOT EXISTS (
                SELECT 1 FROM projets_jalons_journal journal
                WHERE journal.jalon_id = j.id
                  AND journal.household_id = j.household_id
                  AND journal.action = 'cloture'
              )
        """
    )


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)

def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : jalons ouverts et dates cibles."""
    items = []
    for row in db.execute(
            "SELECT j.id, j.label, j.due_date, j.amount, p.title FROM projets_jalons j "
            "JOIN projets_projets p ON p.id=j.projet_id WHERE j.household_id=? "
            "AND p.archived_at='' AND j.closed=0 AND j.state<>'fait' "
            "AND j.due_date BETWEEN ? AND ? ORDER BY j.due_date",
            (household_id, start.isoformat(), end.isoformat())):
        items.append({"key": f"projets:jalon:{row['id']}", "date": row["due_date"],
                      "title": f"{row['title']} — {row['label']}",
                      "detail": "Jalon de projet pas encore fait.",
                      "amount": row["amount"] or None, "direction": "sortie",
                      "family": "projets", "view": "module/projets",
                      "action": "Ouvrir Projets"})
    for row in db.execute(
            "SELECT id, title, target_date, budget FROM projets_projets "
            "WHERE household_id=? AND archived_at='' AND target_date BETWEEN ? AND ? "
            "ORDER BY target_date", (household_id, start.isoformat(), end.isoformat())):
        items.append({"key": f"projets:cible:{row['id']}", "date": row["target_date"],
                      "title": f"Date cible — {row['title']}",
                      "detail": "Date cible du projet.", "amount": None,
                      "direction": "neutre", "family": "projets",
                      "view": "module/projets", "action": "Ouvrir Projets"})
    return items
