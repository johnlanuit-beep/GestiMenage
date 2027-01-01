"""Plugin Milow : assistant du ménage, lecture + écriture confirmée.

Milow répond aux questions du gestionnaire à partir des données du
foyer actif uniquement : composition, comptes, opérations, emprunts,
projets et, s'ils sont activés, les autres modules (pension, fiscal,
voyages, loisirs, protection, santé). Le moteur du MVP est local et
déterministe : aucun appel réseau, aucune clé API, aucune écriture
dans les données du ménage. L'interface fournisseur est prévue pour
brancher plus tard un moteur IA externe, désactivé par défaut et
sans stockage de secret tant qu'un stockage sûr n'est pas en place.
Écriture confirmée (§7.7) : propositions structurées du périmètre
sûr (opération simple, plan d'entretien fait, note ou échéance)
affichées sur une carte de validation ; rien n'est écrit sans
confirmation explicite, l'écriture passe par les services du cœur,
est journalisée (journal d'audit, origine « milow ») et annulable,
annulation tracée. Jamais de suppression, de modification de solde
ni de transfert. En démo, la carte est fictive et rien n'est écrit.
Activable par foyer, intégré au shell (avatar flottant + vue) ;
désactivé, Milow disparaît sans perte. Milow connaît le compte
connecté et peut retenir, uniquement avec accord explicite, des
souvenirs de dialogue isolés par foyer et par utilisateur.
"""

from __future__ import annotations

MANIFEST = {
    "id": "milow",
    "label": "Milow — Assistant",
    "version": "0.4.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Assistant du ménage : avatar flottant animé "
        "selon l'échange et chat intégré au shell, réponses "
        "chiffrées et sourcées sur les liens du foyer (conjoint, "
        "enfants, qui vit ici, qui paie quoi : fait encodé, "
        "déduction à confirmer ou aveu de ce qui manque), la "
        "composition du foyer, les soldes, les opérations, les "
        "emprunts, les projets et les modules activés, avec "
        "tableaux, graphique et export PDF. Écriture confirmée : "
        "Milow prépare une opération simple, un plan d'entretien "
        "fait, une note ou une échéance sur une carte de "
        "validation ; rien n'est écrit sans confirmation "
        "explicite, tout est journalisé et annulable. Moteur local "
        "déterministe : aucun appel externe. Désactivé, l'option "
        "disparaît sans perte."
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
    "echeances": {"fournisseur": False, "description": "Fournisseur d'échéances déclaré pour le centre transversal (Lot 2)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées du module, isolées par foyer ET par utilisateur.

    Historique, souvenirs explicitement confiés à Milow et
    préférences de dialogue vivent ici : Milow n'écrit jamais dans
    les tables du ménage. Migration douce : les bases existantes
    (MVP 0.1.0) gagnent les nouvelles tables et la colonne
    ``user_key`` sans perte d'historique.
    """
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS milow_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            user_key TEXT NOT NULL DEFAULT '',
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
        CREATE TABLE IF NOT EXISTS milow_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            user_key TEXT NOT NULL DEFAULT '',
            text TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'explicite',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_milow_memories_owner
            ON milow_memories(household_id, user_key, id);
        CREATE TABLE IF NOT EXISTS milow_write_proposals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            user_key TEXT NOT NULL DEFAULT '',
            write_type TEXT NOT NULL DEFAULT '',
            payload_json TEXT NOT NULL DEFAULT '{}',
            result_json TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expires_at TEXT NOT NULL DEFAULT '',
            decided_at TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS ix_milow_write_proposals_owner
            ON milow_write_proposals(household_id, user_key, status, id);
        CREATE TABLE IF NOT EXISTS milow_user_prefs (
            household_id TEXT NOT NULL DEFAULT 'default',
            user_key TEXT NOT NULL DEFAULT '',
            discovery_enabled INTEGER NOT NULL DEFAULT 1,
            linked_member_id INTEGER,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (household_id, user_key)
        );
        """
    )
    columns = {row[1] for row in db.execute(
        "PRAGMA table_info(milow_messages)").fetchall()}
    if "user_key" not in columns:
        db.execute(
            "ALTER TABLE milow_messages "
            "ADD COLUMN user_key TEXT NOT NULL DEFAULT ''")


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)

def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : Milow n'a aucune échéance métier."""
    return []
