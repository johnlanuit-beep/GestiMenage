"""Modules internes enfichables de GestiMénage.

Le cœur ne charge que les modules présents dans la liste blanche
``ALLOWED_MODULES``. Un module est un paquet Python livré avec
l'application, jamais du code téléchargé ou fourni par un tiers.

Contrat minimal d'un module :
- ``MANIFEST`` : dict avec id, label, version, core_requires,
  description, default_enabled, menu et settings ;
- ``init_schema(db)`` : crée ses tables préfixées (idempotent) ;
- ``create_blueprint(context)`` : retourne un Blueprint Flask ;
- ``deadlines(db, household_id, start, end)`` (Lot 2) : fournisseur
  d'échéances déclaré pour le centre transversal — retourne les
  échéances du module dans la fenêtre, en lecture seule, isolées par
  foyer. Un module sans échéance métier le déclare dans son
  manifeste (``echeances.fournisseur = False``) et retourne ``[]``.
  Seuls les plugins actifs pour le foyer sont interrogés ;
- ``integration`` dans le manifeste : décrit la vue intégrée au shell
  (route ``#module/<id>``, groupe de menu, fragment HTML et script du
  module). Un module ne fournit jamais de page autonome : le cœur
  l'insère dans la zone de contenu, avec barre latérale, en-tête et
  patterns graphiques de l'application.

Le ``context`` expose uniquement les services du cœur dont le module a
besoin (connexion à la base du foyer actif, activation, opérations en
lecture). Un module n'écrit jamais directement dans les tables du cœur.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Callable

CORE_VERSION = "1.6.0"

# Liste blanche : seuls ces modules peuvent être chargés, dans cet ordre.
ALLOWED_MODULES = {
    "projets": "plugins.projets",
    "vacances": "plugins.vacances",
    "loisirs": "plugins.loisirs",
    "protection": "plugins.protection",
    "sante": "plugins.sante",
    "fiscal": "plugins.fiscal",
    "pension": "plugins.pension",
    "milow": "plugins.milow",
    "entretien": "plugins.entretien",
    "pilotage": "plugins.pilotage",
    "foyer": "plugins.foyer",
    "vehicule": "plugins.vehicule",
    "maison": "plugins.maison",
    "energie": "plugins.energie",
    "entretien_maison": "plugins.entretien_maison",
    "entretien_vehicule": "plugins.entretien_vehicule",
    "jardin": "plugins.jardin",
    "appareils": "plugins.appareils",
    "documents": "plugins.documents",
}


@dataclass
class ModuleContext:
    """Services du cœur mis à disposition des modules."""

    connect_db: Callable
    clean_text: Callable
    module_enabled: Callable
    household_id: Callable
    demo_mode: Callable
    csrf_token: Callable
    list_expense_transactions: Callable
    get_expense_transaction: Callable
    # Historique Voyages du cœur, en lecture seule, pour les modules qui
    # complètent une section existante sans écrire dans ses tables.
    list_trip_history: Callable = lambda db: {"section_enabled": False, "trips": []}
    create_trip_history: Callable = None
    # Lecture seule facultative pour rattacher un financement à une
    # opération ou un compte existant, jamais obligatoire.
    list_transactions: Callable = lambda db: []
    list_accounts: Callable = lambda db: []
    # Historique Loisirs & activités du cœur, en lecture seule, et
    # membres du foyer pour rattacher une activité à un membre.
    list_leisure_history: Callable = lambda db: {"section_enabled": False, "activities": []}
    create_leisure_history: Callable = None
    list_members: Callable = lambda db: []
    # Historique Projets du cœur, en lecture seule, étapes, suivi et
    # liens (dont voyage lié) compris.
    list_project_history: Callable = lambda db: {"section_enabled": False, "projects": []}
    create_project_history: Callable = None
    # Historiques Protection (assurances) et Santé du cœur, en lecture
    # seule ; création unifiée par le cœur, jamais d'écriture directe.
    list_protection_history: Callable = lambda db: {
        "section_enabled": False, "companies": [], "policies": []}
    create_protection_history: Callable = None
    list_sante_history: Callable = lambda db: {
        "section_enabled": False, "practitioners": [], "records": []}
    create_sante_history: Callable = None
    # Contexte Pension (lecture seule) : membres enrichis, train de
    # vie mensuel du foyer, emprunts et comptes.
    list_pension_context: Callable = lambda db: {}
    # Instantané lecture seule pour l'assistant Milow : membres,
    # comptes avec soldes, opérations ventilées, emprunts, pivot.
    list_assistant_context: Callable = lambda db: {}
    # Écriture confirmée Milow (§7.7) : options de proposition,
    # application après confirmation explicite et annulation tracée,
    # par les services du cœur (mêmes validations que l'interface,
    # journal d'audit origine « milow »). Périmètre sûr uniquement :
    # opération simple, plan d'entretien fait, note ou échéance.
    assistant_write_options: Callable = lambda db: {}
    assistant_apply_write: Callable = None
    assistant_undo_write: Callable = None
    # Utilisateur connecté (compte, méthode, rôle, libellé du foyer),
    # pour que l'assistant sache à qui il parle. Aucun secret exposé.
    current_user: Callable = lambda: {}
    # Journal d'audit du noyau (§8.3) : un module journalise ses
    # écritures sensibles (projets et jalons, réouvertures) dans la
    # même transaction, sans écrire directement dans audit_log.
    audit_log: Callable = lambda *args, **kwargs: None
    # Dossier de la base du foyer actif : le plugin Documents y range
    # le fichier de clé du foyer (hors base, 0600), jamais la clé en
    # base ni dans le dépôt. None = variable d'environnement requise.
    documents_key_dir: Callable = lambda: None


def _version_tuple(value: str) -> tuple[int, ...]:
    parts = []
    for chunk in str(value or "").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def _core_compatible(requires: str) -> bool:
    """Vérifie une exigence simple du type « >=1.6.0,<2.0.0 »."""
    core = _version_tuple(CORE_VERSION)
    for clause in str(requires or "").split(","):
        clause = clause.strip()
        if not clause:
            continue
        for operator in (">=", "<=", "==", ">", "<"):
            if clause.startswith(operator):
                wanted = _version_tuple(clause[len(operator):])
                if operator == ">=" and not core >= wanted:
                    return False
                if operator == "<=" and not core <= wanted:
                    return False
                if operator == "==" and not core == wanted:
                    return False
                if operator == ">" and not core > wanted:
                    return False
                if operator == "<" and not core < wanted:
                    return False
                break
        else:
            return False
    return True


def _load_module(module_id: str):
    path = ALLOWED_MODULES[module_id]
    return importlib.import_module(path)


def manifests() -> list[dict]:
    """Manifestes des modules autorisés, sans les charger dans Flask."""
    result = []
    for module_id in ALLOWED_MODULES:
        try:
            module = _load_module(module_id)
            manifest = dict(module.MANIFEST)
            manifest["loaded"] = True
            manifest["error"] = ""
        except Exception as exc:  # un module cassé ne casse pas le cœur
            manifest = {
                "id": module_id,
                "label": module_id,
                "version": "",
                "core_requires": "",
                "description": "",
                "default_enabled": False,
                "menu": {},
                "integration": {},
                "settings": {},
                "loaded": False,
                "error": str(exc),
            }
        result.append(manifest)
    return result


def deadline_providers(enabled_ids) -> dict:
    """Fournisseurs d'échéances des plugins actifs pour le foyer (Lot 2).

    Retourne {plugin_id: callable(db, household_id, start, end)} pour
    les seuls modules activés qui déclarent un fournisseur dans leur
    manifeste et exposent ``deadlines``. Un module en échec d'import
    est simplement absent : le centre transversal le signale.
    """
    providers = {}
    for module_id in ALLOWED_MODULES:
        if module_id not in enabled_ids:
            continue
        try:
            module = _load_module(module_id)
            declared = (module.MANIFEST.get("echeances") or {}).get("fournisseur")
            provider = getattr(module, "deadlines", None)
            if declared and callable(provider):
                providers[module_id] = provider
        except Exception:
            continue
    return providers


def init_schemas(db) -> list[str]:
    """Crée les tables de chaque module autorisé ; retourne les erreurs."""
    errors = []
    for module_id in ALLOWED_MODULES:
        try:
            module = _load_module(module_id)
            if not _core_compatible(module.MANIFEST.get("core_requires", "")):
                errors.append(f"{module_id}: version du cœur incompatible")
                continue
            module.init_schema(db)
        except Exception as exc:
            errors.append(f"{module_id}: {exc}")
    return errors


def register_modules(app, context: ModuleContext) -> list[dict]:
    """Charge les modules autorisés et enregistre leurs Blueprints.

    Un échec d'import, de compatibilité ou d'enregistrement est consigné
    dans ``app.extensions['gestimenage_modules']`` et n'empêche jamais
    le cœur de démarrer.
    """
    registry = []
    for module_id in ALLOWED_MODULES:
        entry = {"id": module_id, "loaded": False, "error": ""}
        try:
            module = _load_module(module_id)
            manifest = dict(module.MANIFEST)
            entry.update(manifest)
            if manifest.get("id") != module_id:
                raise ValueError("Identifiant du manifeste différent de la liste blanche.")
            integration = manifest.get("integration") or {}
            if integration:
                if integration.get("mode") != "integrated":
                    raise ValueError("Seule l'intégration au shell est autorisée pour un module.")
                if integration.get("route") != f"module/{module_id}":
                    raise ValueError("Route intégrée du module incohérente.")
                for key in ("fragment", "script"):
                    value = str(integration.get(key) or "")
                    if not value.startswith("/") or value.startswith("//"):
                        raise ValueError(f"Ressource intégrée {key} invalide.")
            if not _core_compatible(manifest.get("core_requires", "")):
                raise ValueError(
                    f"Module {module_id} incompatible avec le cœur {CORE_VERSION} "
                    f"(requis : {manifest.get('core_requires')})."
                )
            blueprint = module.create_blueprint(context)
            app.register_blueprint(blueprint)
            entry["loaded"] = True
        except Exception as exc:
            entry["error"] = str(exc)
            print(f"[GestiMénage] Module « {module_id} » non chargé : {exc}", flush=True)
        registry.append(entry)
    app.extensions["gestimenage_modules"] = registry
    return registry
