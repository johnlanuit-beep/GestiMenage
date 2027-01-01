"""Plugin Pension : préparer la pension du foyer, en préventif.

Dossier par membre actif (salarié, indépendant, fonctionnaire,
chômeur, maladie…), guidance pas à pas pour recopier les chiffres
clés du site officiel mypension.be après connexion itsme par
l'utilisateur lui-même, encodage manuel toujours possible, et
prédictif du foyer : somme nette encore à percevoir, train de vie,
comparaison des dates de départ et avis. Aucune connexion
automatique, aucun code itsme demandé ou stocké, aucun calcul
officiel reproduit. Activable par foyer, intégré au shell ;
désactivé, l'entrée disparaît sans perte.
"""

from __future__ import annotations

MANIFEST = {
    "id": "pension",
    "label": "Pension",
    "version": "0.2.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Préparation de la pension par membre actif : guidance "
        "pas à pas vers mypension.be (itsme par l'utilisateur, "
        "recopie guidée, manuel toujours possible), première date "
        "et âge légal, montant estimé, piliers complémentaires, "
        "prédictif du foyer (somme nette encore à percevoir, train "
        "de vie minima/maxima, comparaison des dates de départ, "
        "emprunts et épargnes) et avis préventifs indicatifs. "
        "Désactivée, l'option disparaît sans perte."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Pension", "href": "#module/pension", "group": "fiscal"},
    "integration": {
        "mode": "integrated",
        "route": "module/pension",
        "group": "fiscal",
        "label": "Pension",
        "icon": "umbrella",
        "fragment": "/api/modules/pension/view",
        "script": "/modules/pension/static/pension.js",
    },
    "echeances": {"fournisseur": True, "description": "Fournisseur d'échéances déclaré pour le centre transversal (Lot 2)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées du module, isolées par foyer (household_id)."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS pension_dossiers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            member_id INTEGER,
            member_name TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'À compléter',
            social_situation TEXT NOT NULL DEFAULT '',
            regime TEXT NOT NULL DEFAULT '',
            career_years REAL NOT NULL DEFAULT 0,
            career_note TEXT NOT NULL DEFAULT '',
            legal_age REAL NOT NULL DEFAULT 0,
            first_date TEXT NOT NULL DEFAULT '',
            legal_date TEXT NOT NULL DEFAULT '',
            chosen_date TEXT NOT NULL DEFAULT '',
            pension_monthly_first REAL NOT NULL DEFAULT 0,
            pension_monthly_legal REAL NOT NULL DEFAULT 0,
            pension_monthly_chosen REAL NOT NULL DEFAULT 0,
            current_net_monthly REAL NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT 'Manuel',
            official_updated_at TEXT NOT NULL DEFAULT '',
            salary_growth_pct REAL NOT NULL DEFAULT 1,
            pension_index_pct REAL NOT NULL DEFAULT 1,
            savings_return_pct REAL NOT NULL DEFAULT 2,
            lifestyle_target_monthly REAL NOT NULL DEFAULT 0,
            drawdown_years INTEGER NOT NULL DEFAULT 25,
            official_equivalent_monthly REAL NOT NULL DEFAULT 0,
            malus_bonus_first TEXT NOT NULL DEFAULT '',
            malus_bonus_first_pct REAL NOT NULL DEFAULT 0,
            malus_bonus_first_monthly REAL NOT NULL DEFAULT 0,
            malus_bonus_chosen TEXT NOT NULL DEFAULT '',
            malus_bonus_chosen_pct REAL NOT NULL DEFAULT 0,
            malus_bonus_chosen_monthly REAL NOT NULL DEFAULT 0,
            malus_bonus_legal TEXT NOT NULL DEFAULT '',
            malus_bonus_legal_pct REAL NOT NULL DEFAULT 0,
            malus_bonus_legal_monthly REAL NOT NULL DEFAULT 0,
            malus_bonus_apply INTEGER NOT NULL DEFAULT 0,
            early_min_age REAL NOT NULL DEFAULT 0,
            early_required_years REAL NOT NULL DEFAULT 0,
            career_counted_years REAL NOT NULL DEFAULT 0,
            career_compatible_years REAL NOT NULL DEFAULT 0,
            career_days_counted REAL NOT NULL DEFAULT 0,
            career_days_expected_per_year REAL NOT NULL DEFAULT 0,
            assimilated_years REAL NOT NULL DEFAULT 0,
            part_time_years REAL NOT NULL DEFAULT 0,
            sickness_years REAL NOT NULL DEFAULT 0,
            unemployment_years REAL NOT NULL DEFAULT 0,
            conditions_note TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS pension_piliers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            dossier_id INTEGER NOT NULL REFERENCES pension_dossiers(id) ON DELETE CASCADE,
            kind TEXT NOT NULL DEFAULT 'Épargne pension',
            label TEXT NOT NULL DEFAULT '',
            capital REAL NOT NULL DEFAULT 0,
            monthly_contribution REAL NOT NULL DEFAULT 0,
            monthly_income REAL NOT NULL DEFAULT 0,
            counting_mode TEXT NOT NULL DEFAULT '',
            official_equivalent_monthly REAL NOT NULL DEFAULT 0,
            start_date TEXT NOT NULL DEFAULT '',
            end_date TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )


    # Migration douce des bases existantes : ajout des colonnes
    # malus/bonus/conditions et du mode de comptage des piliers,
    # sans perdre aucun chiffre déjà encodé.
    additions = {
        "pension_dossiers": {
            "official_equivalent_monthly": "REAL NOT NULL DEFAULT 0",
            "malus_bonus_first": "TEXT NOT NULL DEFAULT ''",
            "malus_bonus_first_pct": "REAL NOT NULL DEFAULT 0",
            "malus_bonus_first_monthly": "REAL NOT NULL DEFAULT 0",
            "malus_bonus_chosen": "TEXT NOT NULL DEFAULT ''",
            "malus_bonus_chosen_pct": "REAL NOT NULL DEFAULT 0",
            "malus_bonus_chosen_monthly": "REAL NOT NULL DEFAULT 0",
            "malus_bonus_legal": "TEXT NOT NULL DEFAULT ''",
            "malus_bonus_legal_pct": "REAL NOT NULL DEFAULT 0",
            "malus_bonus_legal_monthly": "REAL NOT NULL DEFAULT 0",
            "malus_bonus_apply": "INTEGER NOT NULL DEFAULT 0",
            "early_min_age": "REAL NOT NULL DEFAULT 0",
            "early_required_years": "REAL NOT NULL DEFAULT 0",
            "career_counted_years": "REAL NOT NULL DEFAULT 0",
            "career_compatible_years": "REAL NOT NULL DEFAULT 0",
            "career_days_counted": "REAL NOT NULL DEFAULT 0",
            "career_days_expected_per_year": "REAL NOT NULL DEFAULT 0",
            "assimilated_years": "REAL NOT NULL DEFAULT 0",
            "part_time_years": "REAL NOT NULL DEFAULT 0",
            "sickness_years": "REAL NOT NULL DEFAULT 0",
            "unemployment_years": "REAL NOT NULL DEFAULT 0",
            "conditions_note": "TEXT NOT NULL DEFAULT ''",
        },
        "pension_piliers": {
            "counting_mode": "TEXT NOT NULL DEFAULT ''",
            "official_equivalent_monthly": "REAL NOT NULL DEFAULT 0",
        },
    }
    for table, columns in additions.items():
        existing = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        for column, definition in columns.items():
            if column not in existing:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    # Défaut prudent pour les piliers existants : si une rente est
    # encodée, c'est elle qui est comptée (équivalent officiel) et
    # le capital reste informatif ; sinon le capital étalé est compté.
    db.execute(
        """
        UPDATE pension_piliers
        SET counting_mode = CASE
            WHEN monthly_income > 0 THEN 'rente'
            WHEN capital > 0 OR monthly_contribution > 0 THEN 'capital'
            ELSE 'informatif'
        END
        WHERE counting_mode = ''
        """
    )


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)

def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : dates de pension et fins de piliers."""
    items = []
    for row in db.execute(
            "SELECT id, member_name, first_date, chosen_date, legal_date "
            "FROM pension_dossiers WHERE household_id=? AND archived_at=''",
            (household_id,)):
        due = row["chosen_date"] or row["first_date"] or row["legal_date"]
        if due and start.isoformat() <= due <= end.isoformat():
            items.append({"key": f"pension:date:{row['id']}", "date": due,
                          "title": f"Pension — {row['member_name']}",
                          "detail": "Date de pension encodée dans le dossier (indicative).",
                          "amount": None, "direction": "neutre", "family": "pension",
                          "view": "module/pension", "action": "Ouvrir Pension"})
    for row in db.execute(
            "SELECT id, label, end_date FROM pension_piliers WHERE household_id=? "
            "AND end_date BETWEEN ? AND ? ORDER BY end_date",
            (household_id, start.isoformat(), end.isoformat())):
        items.append({"key": f"pension:pilier:{row['id']}", "date": row["end_date"],
                      "title": f"Fin de pilier — {row['label']}",
                      "detail": "Fin d'un pilier de pension complémentaire.",
                      "amount": None, "direction": "neutre", "family": "pension",
                      "view": "module/pension", "action": "Ouvrir Pension"})
    return items
