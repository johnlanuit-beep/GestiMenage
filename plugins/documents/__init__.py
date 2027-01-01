"""Plugin Documents intégré au shell (audit §3.8/§5.7/§8.7).

Registre transversal du foyer (type, lieu, expiration, personne
informée, rattachements aux biens, véhicules, équipements,
contrats, garanties, factures et au registre documents des biens)
et, quand le foyer le décide, hébergement du fichier **chiffré au
repos** (AES-256-GCM, clé de données par document enveloppée par
la clé du foyer, hors base — voir ``documents_chiffres.py`` et
``docs/DOCUMENTS-CHIFFRES.md`` pour la décision de clé).

Activable par foyer, désactivé par défaut, démo fictive en lecture
seule (métadonnées inventées, aucun fichier, aucun téléchargement),
échéances d'expiration déclarées vers le Pilotage (famille
« documents », adoption opt-in). Désactivé, l'écran disparaît, les
données et les fichiers chiffrés restent.
"""

from __future__ import annotations

MANIFEST = {
    "id": "documents",
    "label": "Documents",
    "version": "0.1.0",
    "core_requires": ">=1.6.0,<2.0.0",
    "description": (
        "Registre des documents du foyer (actes, baux, polices, "
        "garanties, factures, certificats…) rattachés aux biens, "
        "véhicules, équipements, contrats et opérations, avec lieu "
        "de conservation, expiration et personne informée ; fichier "
        "hébergé en option, chiffré au repos (AES-256-GCM, clé du "
        "foyer hors base), limites de taille/type, journal d'audit, "
        "export confirmé et effacement tracé. Démo fictive en "
        "lecture seule, sans aucun fichier."
    ),
    "default_enabled": False,
    "demo_enabled": True,
    "menu": {"label": "Documents", "href": "#module/documents",
             "group": "foyer"},
    "integration": {
        "mode": "integrated",
        "route": "module/documents",
        "group": "foyer",
        "label": "Documents",
        "icon": "folder",
        "fragment": "/api/modules/documents/view",
        "script": "/modules/documents/static/documents.js",
    },
    "echeances": {"fournisseur": True,
                  "description": "Expirations de documents consignées au registre (famille documents du Pilotage, adoption opt-in)."},
    "settings": {"activation": "par foyer, dans Paramètres > Plugins"},
}


def init_schema(db) -> None:
    """Tables préfixées documents_, déclarées ici pour le contrat."""
    import documents_chiffres

    documents_chiffres.init_schema(db)


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances déclaré : expirations de documents."""
    import documents_chiffres

    return documents_chiffres.deadlines(db, household_id, start, end)


def create_blueprint(context):
    from .routes import create_blueprint as _create

    return _create(context)
