"""Plugin Fiscal : imposition belge du ménage, de manière générale.

Pensé pour n'importe quel foyer belge, pas pour une situation
particulière : salarié, indépendant, pensionné, revenus locatifs ou
autres, enfants à charge, déclaration commune ou séparée. La
fiscalité lit le ménage (membres, opérations, comptes) au lieu de
vivre à côté. Activable par foyer, intégré au shell ; désactivé,
l'entrée disparaît sans perte.
"""

from __future__ import annotations

MANIFEST = {
    "id": "fiscal",
    "label": "Fiscal",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Fiscalité belge du ménage, générale : dossier par année "
        "d'imposition, préparation de la déclaration, import du "
        "document officiel à valider, historique et comparaison "
        "d'une année à l'autre, avis d'optimisation indicatifs et "
        "estimateur. Liens avec les membres, les opérations et les "
        "comptes du foyer ; désactivée, l'option disparaît sans perte."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Fiscal", "href": "#module/fiscal", "group": "fiscal"},
    "integration": {
        "mode": "integrated",
        "route": "module/fiscal",
        "group": "fiscal",
        "label": "Fiscal",
        "icon": "percent",
        "fragment": "/api/modules/fiscal/view",
        "script": "/modules/fiscal/static/fiscal.js",
    },
    "echeances": {"fournisseur": True, "description": "Fournisseur d'échéances déclaré pour le centre transversal (Lot 2)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées du module, isolées par foyer (household_id)."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS fiscal_annees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            income_year INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'À préparer',
            situations TEXT NOT NULL DEFAULT '[]',
            joint_declaration INTEGER NOT NULL DEFAULT 0,
            children_dependent INTEGER NOT NULL DEFAULT 0,
            taxable_income REAL NOT NULL DEFAULT 0,
            tax_before_reductions REAL NOT NULL DEFAULT 0,
            reductions_total REAL NOT NULL DEFAULT 0,
            tax_total REAL NOT NULL DEFAULT 0,
            withholding REAL NOT NULL DEFAULT 0,
            advance_payments REAL NOT NULL DEFAULT 0,
            other_credits REAL NOT NULL DEFAULT 0,
            result_amount REAL NOT NULL DEFAULT 0,
            filing_deadline TEXT NOT NULL DEFAULT '',
            filing_date TEXT NOT NULL DEFAULT '',
            payment_deadline TEXT NOT NULL DEFAULT '',
            refund_date TEXT NOT NULL DEFAULT '',
            account_label TEXT NOT NULL DEFAULT '',
            forced_balance INTEGER NOT NULL DEFAULT 0,
            document_name TEXT NOT NULL DEFAULT '',
            document_reference TEXT NOT NULL DEFAULT '',
            import_validated INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            archived_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(household_id, income_year)
        );
        CREATE TABLE IF NOT EXISTS fiscal_revenus (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            annee_id INTEGER NOT NULL REFERENCES fiscal_annees(id) ON DELETE CASCADE,
            member_id INTEGER,
            member_name TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL DEFAULT 'Salarié',
            label TEXT NOT NULL DEFAULT '',
            gross_amount REAL NOT NULL DEFAULT 0,
            taxable_amount REAL NOT NULL DEFAULT 0,
            withholding REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS fiscal_reductions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            annee_id INTEGER NOT NULL REFERENCES fiscal_annees(id) ON DELETE CASCADE,
            kind TEXT NOT NULL DEFAULT 'Autre',
            label TEXT NOT NULL DEFAULT '',
            member_name TEXT NOT NULL DEFAULT '',
            amount_spent REAL NOT NULL DEFAULT 0,
            reduction_amount REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS fiscal_checklist (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            annee_id INTEGER NOT NULL REFERENCES fiscal_annees(id) ON DELETE CASCADE,
            label TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Document',
            status TEXT NOT NULL DEFAULT 'Manquant',
            due_date TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS fiscal_depenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            annee_id INTEGER NOT NULL REFERENCES fiscal_annees(id) ON DELETE CASCADE,
            transaction_id INTEGER NOT NULL UNIQUE
                REFERENCES transactions(id) ON DELETE CASCADE,
            purpose TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS fiscal_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            annee_id INTEGER NOT NULL REFERENCES fiscal_annees(id) ON DELETE CASCADE,
            label TEXT NOT NULL DEFAULT '',
            reference TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL DEFAULT 'Document officiel',
            extracted_summary TEXT NOT NULL DEFAULT '',
            validated INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)

def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : dépôt, paiement, remboursement, checklist."""
    items = []
    for row in db.execute(
            "SELECT * FROM fiscal_annees WHERE household_id=? AND archived_at=''",
            (household_id,)):
        for field, label, direction in (
                ("filing_deadline", "Dépôt de la déclaration", "neutre"),
                ("payment_deadline", "Paiement de l'impôt", "sortie"),
                ("refund_date", "Remboursement attendu", "entree")):
            due = row[field]
            if due and start.isoformat() <= due <= end.isoformat():
                items.append({"key": f"fiscal:{field}:{row['id']}", "date": due,
                              "title": f"{label} {row['income_year']}",
                              "detail": "Échéance fiscale encodée dans le plugin Fiscal.",
                              "amount": abs(row["result_amount"]) if field != "filing_deadline" and row["result_amount"] else None,
                              "direction": direction, "family": "fiscal",
                              "view": "module/fiscal", "action": "Ouvrir Fiscal"})
    for row in db.execute(
            "SELECT c.id, c.label, c.due_date FROM fiscal_checklist c "
            "JOIN fiscal_annees a ON a.id=c.annee_id WHERE c.household_id=? "
            "AND a.archived_at='' AND c.status='Manquant' AND c.due_date BETWEEN ? AND ? "
            "ORDER BY c.due_date", (household_id, start.isoformat(), end.isoformat())):
        items.append({"key": f"fiscal:checklist:{row['id']}", "date": row["due_date"],
                      "title": row["label"], "detail": "Élément de la checklist fiscale.",
                      "amount": None, "direction": "neutre", "family": "fiscal",
                      "view": "module/fiscal", "action": "Ouvrir Fiscal"})
    return items
