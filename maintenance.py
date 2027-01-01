# -*- coding: utf-8 -*-
"""Maintenance applicative du foyer (Lot 1, audit §8.2/§8.3/§8.4).

Trois services du noyau, toujours actifs, indépendants de Flask pour
rester testables seuls :

1. **Journal d'audit des changements** (§8.3) : qui, quand, quoi,
   avant/après résumé, sur les écritures sensibles. Le journal est
   en ajout seul : aucune route de l'interface ne le modifie ni ne le
   supprime. Aucun secret, mot de passe, jeton ni numéro de compte
   complet n'y entre (voir ``sanitize``).
2. **Export complet du foyer + restauration de test** (§8.2) :
   archive ZIP en formats ouverts (manifeste JSON, JSON par domaine,
   CSV par table), sans secrets, et import de cette archive dans une
   base de test isolée (mémoire) avec rapport de contrôle compteurs
   avant/après. La production n'est jamais écrasée par ce parcours :
   il n'existe pas de restauration de production depuis cet écran.
3. **Qualité des données v1** (§8.4, contrôles §6.4) : constats
   calculés (doublons probables, orphelins, jalons anciens, écarts de
   rapprochement, épargne négative, fiches incomplètes), chacun avec
   sévérité, explication et lien vers la correction. Un constat peut
   être ignoré avec mémoire : il ne réapparaît que si les données qui
   le fondent changent (empreinte). Aucune correction automatique.

Isolation par foyer : chaque table porte ``household_id`` et chaque
lecture filtre dessus. En multi-clients, chaque espace a de plus sa
propre base : double isolation.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sqlite3
import unicodedata
import zipfile
from datetime import date, datetime, timedelta, timezone

SCHEMA_VERSION = 1
EXPORT_FORMAT = "gestimenage-export-foyer"
EXPORT_FORMAT_VERSION = 1

# Clés/colonnes qui ne doivent jamais entrer dans le journal ni dans
# l'export : secrets d'authentification, SMTP, jetons, sessions.
_SECRET_KEY_RE = re.compile(
    r"(password|passwd|secret|token|csrf|credential|api[_-]?key|"
    r"private[_-]?key|session|auth[_-]?version|setup[_-]?code)",
    re.IGNORECASE,
)
# Numéro de compte : jamais en clair complet, seulement masqué.
_ACCOUNT_NUMBER_KEYS = {"account_number", "iban", "compte", "numero_compte"}
_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?\d{4}){2,7}(?:[ ]?\d{1,3})?\b")
# Réglages exclus de l'export (authentification, mail sortant, démo).
_SETTINGS_EXCLUDED_PREFIXES = ("auth", "email", "smtp", "demo_", "backup_")
# Documents chiffrés : l'export du foyer n'emporte que les métadonnées.
# Texte chiffré, clé de données enveloppée et nonces restent hors export
# (l'export des fichiers est le ZIP déchiffré confirmé du plugin).
_EXPORT_EXCLUDED_COLUMNS = {"ciphertext", "wrapped_dek", "nonce",
                            "wrap_nonce"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def mask_account_number(value: object) -> str:
    """Masque un numéro de compte : seuls les 4 derniers chiffres restent."""
    text = re.sub(r"[^A-Za-z0-9]", "", str(value or ""))
    if len(text) <= 4:
        return "****" if text else ""
    return f"****{text[-4:]}"


def _mask_ibans(text: str) -> str:
    def _replace(match: re.Match) -> str:
        compact = re.sub(r"[^A-Za-z0-9]", "", match.group(0))
        # Évite de masquer une référence courte qui n'est pas un IBAN.
        if len(compact) < 15:
            return match.group(0)
        return mask_account_number(compact)

    return _IBAN_RE.sub(_replace, text)


def sanitize(value, *, _depth: int = 0):
    """Résumé sûr d'une valeur pour journal/export.

    - clés secrètes (mot de passe, jeton, SMTP…) : retirées ;
    - numéros de compte / IBAN : masqués (4 derniers chiffres) ;
    - chaînes longues (photos, JSON embarqué) : tronquées avec marque ;
    - types non JSON : convertis en texte court.
    """
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        text = _mask_ibans(value)
        if len(text) > 400:
            return text[:400] + f"… [{len(text)} caractères]"
        return text
    if _depth > 4:
        return "…"
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            name = str(key)
            if _SECRET_KEY_RE.search(name):
                continue
            if name.lower() in _ACCOUNT_NUMBER_KEYS:
                result[name] = mask_account_number(item)
                continue
            result[name] = sanitize(item, _depth=_depth + 1)
        return result
    if isinstance(value, (list, tuple)):
        return [sanitize(item, _depth=_depth + 1) for item in value[:50]]
    return sanitize(str(value), _depth=_depth + 1)


def _diff(before, after) -> tuple[object, object]:
    """Ne garde que les champs changés quand avant/après sont des dicts."""
    if isinstance(before, dict) and isinstance(after, dict):
        keys = [k for k in set(before) | set(after) if before.get(k) != after.get(k)]
        if keys:
            return ({k: before.get(k) for k in sorted(keys)},
                    {k: after.get(k) for k in sorted(keys)})
    return before, after


# ---------------------------------------------------------------------------
# Schéma (migration douce, idempotente, aucune donnée existante touchée)
# ---------------------------------------------------------------------------

def init_schema(db: sqlite3.Connection) -> None:
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            actor TEXT NOT NULL DEFAULT '',
            domain TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL DEFAULT '',
            object_type TEXT NOT NULL DEFAULT '',
            object_id TEXT NOT NULL DEFAULT '',
            object_label TEXT NOT NULL DEFAULT '',
            before_json TEXT NOT NULL DEFAULT '',
            after_json TEXT NOT NULL DEFAULT '',
            origin TEXT NOT NULL DEFAULT 'interface',
            created_at TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS ix_audit_log_household
            ON audit_log(household_id, created_at DESC, id DESC);
        CREATE INDEX IF NOT EXISTS ix_audit_log_domain
            ON audit_log(household_id, domain, action);
        CREATE TABLE IF NOT EXISTS quality_ignored (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            finding_key TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            ignored_by TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT '',
            UNIQUE(household_id, finding_key, fingerprint)
        );
        CREATE INDEX IF NOT EXISTS ix_quality_ignored_household
            ON quality_ignored(household_id, finding_key);
        """
    )


# ---------------------------------------------------------------------------
# 1. Journal d'audit (§8.3) — ajout seul
# ---------------------------------------------------------------------------

DOMAIN_LABELS = {
    "operations": "Opérations",
    "comptes": "Comptes",
    "jalons": "Jalons de solde",
    "imports": "Imports bancaires",
    "projets": "Projets",
    "membres": "Membres",
    "parametres": "Paramètres",
    "regles": "Règles de catégorisation",
    "plugins": "Plugins",
    "export": "Export / restauration",
    "qualite": "Qualité des données",
}
ACTION_LABELS = {
    "creation": "Création",
    "modification": "Modification",
    "suppression": "Suppression",
    "validation": "Validation",
    "pointage": "Pointage",
    "confirmation": "Confirmation",
    "reouverture": "Réouverture",
    "annulation": "Annulation",
    "activation": "Activation",
    "desactivation": "Désactivation",
    "export": "Export",
    "restauration_test": "Restauration de test",
    "ignorer": "Constat ignoré",
    "synchronisation": "Synchronisation",
}


def record(db: sqlite3.Connection, *, household_id: str, actor: str,
           domain: str, action: str, object_type: str = "",
           object_id: object = "", object_label: str = "",
           before=None, after=None, origin: str = "interface") -> int:
    """Ajoute une entrée au journal. Ne lève jamais sur un résumé bizarre.

    L'appelant journalise dans la même transaction que l'écriture :
    si l'écriture échoue, l'entrée part avec elle (rollback), et
    inversement une écriture réussie laisse toujours sa trace.
    """
    init_schema(db)
    before_clean, after_clean = _diff(sanitize(before), sanitize(after))
    cursor = db.execute(
        """INSERT INTO audit_log(household_id, actor, domain, action,
               object_type, object_id, object_label, before_json,
               after_json, origin, created_at)
           VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            str(household_id or "default"),
            str(actor or "Gestionnaire")[:160],
            str(domain or "")[:60],
            str(action or "")[:60],
            str(object_type or "")[:80],
            "" if object_id is None else str(object_id)[:80],
            _mask_ibans(str(object_label or ""))[:240],
            "" if before_clean is None else json.dumps(before_clean, ensure_ascii=False),
            "" if after_clean is None else json.dumps(after_clean, ensure_ascii=False),
            str(origin or "interface")[:40],
            _now_iso(),
        ),
    )
    return int(cursor.lastrowid)


def _audit_row(row) -> dict:
    def _load(text):
        if not text:
            return None
        try:
            return json.loads(text)
        except ValueError:
            return text

    item = dict(row)
    item["before"] = _load(item.pop("before_json", ""))
    item["after"] = _load(item.pop("after_json", ""))
    item["domain_label"] = DOMAIN_LABELS.get(item["domain"], item["domain"])
    item["action_label"] = ACTION_LABELS.get(item["action"], item["action"])
    return item


def query_audit(db: sqlite3.Connection, *, household_id: str,
                date_from: str = "", date_to: str = "", domain: str = "",
                action: str = "", actor: str = "", search: str = "",
                limit: int = 200, offset: int = 0) -> dict:
    """Consultation filtrée du journal, isolée par foyer, lecture seule."""
    init_schema(db)
    clauses = ["household_id = ?"]
    params: list = [str(household_id or "default")]
    if date_from:
        clauses.append("substr(created_at, 1, 10) >= ?")
        params.append(date_from[:10])
    if date_to:
        clauses.append("substr(created_at, 1, 10) <= ?")
        params.append(date_to[:10])
    if domain:
        clauses.append("domain = ?")
        params.append(domain)
    if action:
        clauses.append("action = ?")
        params.append(action)
    if actor:
        clauses.append("actor = ?")
        params.append(actor)
    if search:
        clauses.append(
            "(object_label LIKE ? OR actor LIKE ? OR object_type LIKE ?"
            " OR before_json LIKE ? OR after_json LIKE ?)")
        needle = f"%{search}%"
        params.extend([needle] * 5)
    where = " AND ".join(clauses)
    total = db.execute(
        f"SELECT COUNT(*) FROM audit_log WHERE {where}", params).fetchone()[0]
    limit = max(1, min(int(limit or 200), 1000))
    offset = max(0, int(offset or 0))
    rows = db.execute(
        f"""SELECT id, household_id, actor, domain, action, object_type,
                   object_id, object_label, before_json, after_json, origin,
                   created_at
            FROM audit_log WHERE {where}
            ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?""",
        [*params, limit, offset],
    ).fetchall()
    actors = [row[0] for row in db.execute(
        "SELECT DISTINCT actor FROM audit_log WHERE household_id = ?"
        " ORDER BY actor", (str(household_id or "default"),))]
    return {
        "entries": [_audit_row(row) for row in rows],
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "actors": actors,
        "domains": [{"id": key, "label": label}
                    for key, label in DOMAIN_LABELS.items()],
        "actions": [{"id": key, "label": label}
                    for key, label in ACTION_LABELS.items()],
        "immutable": True,
        "note": ("Journal en ajout seul : aucune entrée ne peut être "
                 "modifiée ni supprimée depuis l'interface."),
    }


def audit_csv(db: sqlite3.Connection, *, household_id: str, **filters) -> str:
    """Export CSV du journal (mêmes filtres que la consultation)."""
    filters["limit"] = 1000
    data = query_audit(db, household_id=household_id, **filters)
    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["date_utc", "acteur", "domaine", "action", "objet",
                     "identifiant", "libelle", "avant", "apres", "origine"])
    for entry in data["entries"]:
        writer.writerow([
            entry["created_at"], entry["actor"], entry["domain_label"],
            entry["action_label"], entry["object_type"], entry["object_id"],
            entry["object_label"],
            "" if entry["before"] is None else json.dumps(entry["before"], ensure_ascii=False),
            "" if entry["after"] is None else json.dumps(entry["after"], ensure_ascii=False),
            entry["origin"],
        ])
    return output.getvalue()


# ---------------------------------------------------------------------------
# 2. Export complet du foyer + restauration de test (§8.2)
# ---------------------------------------------------------------------------

# Regroupement des tables par domaine lisible. Toute table non listée
# tombe dans « autres » : l'export reste complet quand un plugin ajoute
# ses tables, sans devoir tenir cette liste à jour pour ne rien perdre.
DOMAIN_TABLES = {
    "membres": ("members", "member_social_events", "member_languages",
                "household_pets", "household_events"),
    "operations": ("transactions", "allocations", "recurring",
                   "month_balances"),
    "comptes": ("savings_accounts", "account_balance_milestones",
                "bank_import_batches", "bank_import_items",
                "bank_import_mappings", "categorization_rules"),
    "patrimoine": ("properties", "property_owners", "property_tenancies",
                   "rent_payments", "rent_year_archives", "property_documents",
                   "property_valuations", "net_worth_snapshots", "geo_locations"),
    "emprunts": ("loans", "loan_payments"),
    "projets": ("household_projects", "project_steps", "project_events",
                "project_links", "projets_projets", "projets_jalons",
                "projets_depenses", "projets_financements",
                "projets_souvenirs", "projets_operations_extra",
                "projets_paiements", "projets_jalons_journal"),
    "voyages_loisirs": ("trips", "vacances_voyages", "vacances_etapes",
                        "vacances_depenses", "vacances_financements",
                        "vacances_souvenirs", "leisure_activities",
                        "leisure_history", "loisirs_activites",
                        "loisirs_depenses", "loisirs_financements",
                        "loisirs_souvenirs"),
    "protection_sante": ("insurance_companies", "insurance_policies",
                         "insurance_policy_history", "health_practitioners",
                         "health_records", "protection_compagnies",
                         "protection_polices", "protection_historique",
                         "protection_documents", "protection_depenses",
                         "protection_suppressions", "sante_praticiens",
                         "sante_entrees", "sante_documents",
                         "sante_depenses", "sante_suppressions"),
    "fiscal_pension": ("fiscal_annees", "fiscal_revenus", "fiscal_depenses",
                       "fiscal_reductions", "fiscal_documents",
                       "fiscal_checklist", "pension_dossiers",
                       "pension_piliers"),
    "assistant": ("milow_settings", "milow_memories", "milow_user_prefs",
                  "milow_messages"),
    "documents": ("documents_registre", "documents_liens"),
    "maintenance": ("audit_log", "quality_ignored"),
    "parametres": ("app_settings",),
}
_TABLE_DOMAIN = {table: domain for domain, tables in DOMAIN_TABLES.items()
                 for table in tables}


# Tables jamais exportées : les fichiers documents chiffrés (texte
# chiffré + enveloppes) ne voyagent que par l'export confirmé du plugin.
_EXPORT_EXCLUDED_TABLES = {"documents_fichiers"}


def _export_tables(db: sqlite3.Connection) -> list[str]:
    rows = db.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
        " AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
    return [row[0] for row in rows
            if row[0] not in _EXPORT_EXCLUDED_TABLES]


def _export_rows(db: sqlite3.Connection, table: str,
                 household_id: str) -> list[dict]:
    """Lignes d'une table pour ce foyer, secrets retirés/masqués.

    Les tables des plugins portent ``household_id`` : filtrées dessus.
    Les tables du cœur vivent dans la base du foyer (une base par
    espace en multi-clients) : elles sont donc déjà isolées.
    ``app_settings`` est filtré par clé (auth/mail/sauvegarde exclus).
    """
    columns = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
    if not columns:
        return []
    where = ""
    params: list = []
    if "household_id" in columns:
        where = " WHERE household_id = ?"
        params.append(str(household_id or "default"))
    rows = db.execute(f"SELECT * FROM {table}{where}", params).fetchall()
    result = []
    for row in rows:
        item = dict(row) if not isinstance(row, dict) else dict(row)
        if table == "app_settings":
            key = str(item.get("key") or "")
            if key.lower().startswith(_SETTINGS_EXCLUDED_PREFIXES) \
                    or _SECRET_KEY_RE.search(key):
                continue
        cleaned = {}
        for column in columns:
            if _SECRET_KEY_RE.search(column):
                continue
            if column in _EXPORT_EXCLUDED_COLUMNS:
                continue
            value = item.get(column)
            if column.lower() in _ACCOUNT_NUMBER_KEYS:
                value = mask_account_number(value)
            elif isinstance(value, str):
                value = _mask_ibans(value)
            elif isinstance(value, (bytes, bytearray)):
                value = f"[binaire {len(value)} octets non exporté]"
            cleaned[column] = value
        result.append(cleaned)
    return result


def collect_export(db: sqlite3.Connection, *, household_id: str) -> dict:
    """Données du foyer par domaine/table, avec compteurs. Lecture seule."""
    init_schema(db)
    domains: dict[str, dict[str, list[dict]]] = {}
    counters: dict[str, dict[str, int]] = {}
    for table in _export_tables(db):
        domain = _TABLE_DOMAIN.get(table, "autres")
        rows = _export_rows(db, table, household_id)
        domains.setdefault(domain, {})[table] = rows
        counters.setdefault(domain, {})[table] = len(rows)
    return {"domains": domains, "counters": counters}


def build_manifest(*, app_version: str, core_version: str,
                   plugins: list[dict], household_label: str,
                   counters: dict, generated_at: str = "") -> dict:
    total = sum(sum(tables.values()) for tables in counters.values())
    return {
        "format": EXPORT_FORMAT,
        "format_version": EXPORT_FORMAT_VERSION,
        "generated_at": generated_at or _now_iso(),
        "app": {"name": "GestiMénage", "version": app_version,
                "core_version": core_version,
                "schema_version": SCHEMA_VERSION},
        "plugins": [{"id": p.get("id", ""), "version": p.get("version", "")}
                    for p in plugins],
        "household": {"label": household_label or "Foyer"},
        "counters": counters,
        "total_rows": total,
        "contents": {
            "manifest": "manifest.json",
            "readme": "LISEZ-MOI.txt",
            "json": "donnees/<domaine>.json — {table: [lignes]}",
            "csv": "csv/<table>.csv — séparateur ;, en-tête = colonnes",
        },
        "excluded": [
            "mots de passe, jetons, clés et réglages d'authentification",
            "configuration d'envoi de mail (SMTP) et sauvegardes",
            "numéros de compte complets (masqués, 4 derniers chiffres)",
            "fichiers documents (texte chiffré et clés enveloppées) : "
            "métadonnées seules ici, fichiers via l'export confirmé "
            "du plugin Documents",
        ],
        "restore": ("Restauration de test dans l'application : import "
                    "dans un foyer isolé avec rapport de compteurs. "
                    "Aucun écrasement silencieux de la production."),
    }


_EXPORT_README = """Export complet du foyer — GestiMénage
====================================

Cette archive contient les données du foyer en formats ouverts :
- manifest.json : versions (application, schéma, plugins), date,
  compteurs par domaine et par table ;
- donnees/<domaine>.json : les lignes, table par table ;
- csv/<table>.csv : les mêmes lignes en CSV (séparateur « ; »).

Sans secrets : aucun mot de passe, jeton, configuration SMTP ni
numéro de compte complet (masqué, 4 derniers chiffres) n'est inclus.
Les documents du foyer n'y figurent qu'en métadonnées (registre et
rattachements) : ni texte chiffré ni clé. Les fichiers s'exportent
séparément, en ZIP déchiffré confirmé, depuis le plugin Documents.

Restauration : dans GestiMénage, Entretien du foyer > Export et
restauration > « Tester la restauration » importe l'archive dans un
foyer de test isolé et compare les compteurs, sans toucher aux
données en service. Il n'y a pas de restauration qui écrase la
production depuis cet écran.
"""


def build_export_zip(db: sqlite3.Connection, *, household_id: str,
                     app_version: str, core_version: str,
                     plugins: list[dict],
                     household_label: str) -> tuple[bytes, dict]:
    """Archive ZIP téléchargeable + manifeste. Lecture seule."""
    collected = collect_export(db, household_id=household_id)
    manifest = build_manifest(
        app_version=app_version, core_version=core_version, plugins=plugins,
        household_label=household_label, counters=collected["counters"])
    buffer = io.BytesIO()
    checksums = {}
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for domain, tables in sorted(collected["domains"].items()):
            payload = json.dumps(tables, ensure_ascii=False, indent=1,
                                 default=str).encode("utf-8")
            name = f"donnees/{domain}.json"
            archive.writestr(name, payload)
            checksums[name] = hashlib.sha256(payload).hexdigest()
            for table, rows in sorted(tables.items()):
                output = io.StringIO()
                columns = list(rows[0].keys()) if rows else [
                    row[1] for row in db.execute(f"PRAGMA table_info({table})")
                    if not _SECRET_KEY_RE.search(row[1])
                    and row[1] not in _EXPORT_EXCLUDED_COLUMNS]
                writer = csv.DictWriter(output, fieldnames=columns,
                                        delimiter=";", extrasaction="ignore")
                writer.writeheader()
                for row in rows:
                    writer.writerow({k: ("" if v is None else v)
                                       for k, v in row.items()})
                payload = output.getvalue().encode("utf-8-sig")
                name = f"csv/{table}.csv"
                archive.writestr(name, payload)
                checksums[name] = hashlib.sha256(payload).hexdigest()
        archive.writestr("LISEZ-MOI.txt", _EXPORT_README)
        manifest["checksums_sha256"] = checksums
        archive.writestr("manifest.json",
                         json.dumps(manifest, ensure_ascii=False, indent=1))
    return buffer.getvalue(), manifest


def parse_export_zip(content: bytes) -> dict:
    """Lit une archive d'export : manifeste + lignes par table.

    Lève ``ValueError`` avec un message clair si l'archive n'est pas
    un export GestiMénage lisible. Aucune écriture n'est faite ici.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise ValueError("Le fichier n'est pas une archive ZIP lisible.") from exc
    names = archive.namelist()
    if "manifest.json" not in names:
        raise ValueError("Archive sans manifest.json : ce n'est pas un "
                         "export complet du foyer GestiMénage.")
    try:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("Manifeste illisible dans l'archive.") from exc
    if manifest.get("format") != EXPORT_FORMAT:
        raise ValueError("Format d'archive inconnu : "
                         f"{manifest.get('format') or 'absent'}.")
    tables: dict[str, list[dict]] = {}
    for name in names:
        if name.startswith("donnees/") and name.endswith(".json"):
            try:
                payload = json.loads(archive.read(name).decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError(f"Fichier de données illisible : {name}.") from exc
            if isinstance(payload, dict):
                for table, rows in payload.items():
                    if isinstance(rows, list):
                        tables[str(table)] = rows
    if not tables:
        raise ValueError("Archive sans données (dossier donnees/ vide).")
    return {"manifest": manifest, "tables": tables}


def restore_test(db: sqlite3.Connection, content: bytes) -> dict:
    """Importe l'archive dans un foyer de test isolé et contrôle.

    La base de test est en mémoire : schéma recopié depuis la base en
    service (mêmes tables), lignes de l'archive insérées, compteurs
    comparés au manifeste, intégrité et clés étrangères vérifiées.
    La base en service n'est jamais modifiée (lecture seule ici).
    """
    parsed = parse_export_zip(content)
    manifest = parsed["manifest"]
    expected: dict[str, int] = {}
    for tables in (manifest.get("counters") or {}).values():
        if isinstance(tables, dict):
            for table, count in tables.items():
                expected[str(table)] = int(count or 0)

    test = sqlite3.connect(":memory:")
    test.row_factory = sqlite3.Row
    try:
        schema_rows = db.execute(
            "SELECT type, name, sql FROM sqlite_master"
            " WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
            " ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, name"
        ).fetchall()
        known_tables = set()
        for row in schema_rows:
            if row[0] == "table":
                known_tables.add(row[1])
            try:
                test.execute(row[2])
            except sqlite3.Error:
                continue  # index d'une table absente, etc. : non bloquant
        test.execute("PRAGMA foreign_keys = OFF")
        inserted: dict[str, int] = {}
        skipped_tables = []
        errors = []
        for table, rows in sorted(parsed["tables"].items()):
            if table in _EXPORT_EXCLUDED_TABLES:
                # Ancien export : métadonnées de fichiers sans contenu,
                # non restaurables et sans objet ici.
                skipped_tables.append(table)
                continue
            if table not in known_tables:
                skipped_tables.append(table)
                continue
            columns = [r[1] for r in test.execute(f"PRAGMA table_info({table})")]
            count = 0
            for row in rows:
                if not isinstance(row, dict):
                    continue
                usable = [c for c in columns if c in row]
                if not usable:
                    continue
                try:
                    test.execute(
                        f"INSERT INTO {table}({', '.join(usable)})"
                        f" VALUES({', '.join('?' for _ in usable)})",
                        [row[c] for c in usable])
                    count += 1
                except sqlite3.Error as exc:
                    errors.append(f"{table} : {exc}")
                    break
            inserted[table] = count
        test.commit()
        integrity = test.execute("PRAGMA integrity_check").fetchone()[0]
        fk_violations = len(test.execute("PRAGMA foreign_key_check").fetchall())
        report_tables = []
        gaps = []
        for table in sorted(set(expected) | set(inserted)):
            want = expected.get(table, 0)
            got = inserted.get(table, 0)
            # Compteur relu dans la base de test, pas seulement inséré.
            if table in known_tables:
                got = test.execute(
                    f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            report_tables.append({"table": table, "expected": want,
                                  "restored": int(got),
                                  "gap": int(got) - want})
            if int(got) != want:
                gaps.append(table)
        return {
            "ok": not gaps and not errors and integrity == "ok",
            "manifest": {
                "generated_at": manifest.get("generated_at", ""),
                "app": manifest.get("app", {}),
                "household": manifest.get("household", {}),
                "total_rows": manifest.get("total_rows", 0),
            },
            "tables": report_tables,
            "gaps": gaps,
            "skipped_tables": skipped_tables,
            "errors": errors[:20],
            "integrity": integrity,
            "foreign_key_violations": fk_violations,
            "production_touched": False,
            "note": ("Restauration de test dans un foyer isolé en mémoire : "
                     "les données en service n'ont pas été modifiées."),
        }
    finally:
        test.close()


# ---------------------------------------------------------------------------
# 3. Qualité des données v1 (§8.4, contrôles §6.4)
# ---------------------------------------------------------------------------

SEVERITY_LABELS = {"haute": "Haute", "moyenne": "Moyenne", "basse": "Basse"}


def _normalise(text: object) -> str:
    value = unicodedata.normalize("NFKD", str(text or "").lower())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def _fingerprint(parts) -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _finding(*, key: str, kind: str, severity: str, title: str,
             explanation: str, object_label: str, link: str,
             link_label: str, fingerprint_parts) -> dict:
    return {
        "key": key,
        "kind": kind,
        "severity": severity,
        "severity_label": SEVERITY_LABELS.get(severity, severity),
        "title": title,
        "explanation": explanation,
        "object_label": object_label,
        "link": link,
        "link_label": link_label,
        "fingerprint": _fingerprint(fingerprint_parts),
    }


def _rows(db: sqlite3.Connection, sql: str, params=()) -> list[dict]:
    try:
        return [dict(row) for row in db.execute(sql, params).fetchall()]
    except sqlite3.Error:
        return []


def compute_findings(db: sqlite3.Connection, *, household_id: str,
                     today: date | None = None,
                     reconciliation: list[dict] | None = None) -> dict:
    """Constats qualité du foyer, ignorés mémorisés exclus par défaut.

    ``reconciliation`` : résumés de rapprochement du cœur (écart par
    compte), pour ne pas recalculer la formule ailleurs. Sans eux,
    le contrôle d'écart est simplement absent, jamais inventé.
    Aucune correction automatique : chaque constat renvoie vers
    l'écran où le gestionnaire corrige lui-même.
    """
    init_schema(db)
    today = today or date.today()
    findings: list[dict] = []

    members = _rows(db, "SELECT id, name, active, relationship, birth_date"
                        " FROM members")
    member_names = {_normalise(m["name"]) for m in members if m.get("name")}
    accounts = _rows(db, "SELECT id, name, bank, account_number,"
                         " account_type, balance, member_id, active,"
                         " operations_account, created_at"
                         " FROM savings_accounts")
    account_ids = {a["id"] for a in accounts}
    operations_accounts = [a for a in accounts
                           if a.get("operations_account") and a.get("active")]
    transactions = _rows(
        db, "SELECT id, date, kind, label, origin, member, amount,"
            " account_id, transfer_account_id, recurring_id"
            " FROM transactions ORDER BY date, id")
    allocations = _rows(db, "SELECT transaction_id, category FROM allocations")
    categories_by_tx: dict[int, list[str]] = {}
    for alloc in allocations:
        if str(alloc.get("category") or "").strip():
            categories_by_tx.setdefault(alloc["transaction_id"], []).append(
                alloc["category"])
    recurring_ids = {r["id"] for r in _rows(db, "SELECT id FROM recurring")}

    # -- Doublons probables : même compte, montant, sens, libellé
    #    normalisé, dates à 3 jours près (empreinte §6.3).
    groups: dict[tuple, list[dict]] = {}
    for tx in transactions:
        key = (tx.get("account_id"), tx.get("kind"),
               round(float(tx.get("amount") or 0), 2),
               _normalise(tx.get("label")) or _normalise(tx.get("origin")))
        if key[3]:
            groups.setdefault(key, []).append(tx)
    for key, items in groups.items():
        if len(items) < 2:
            continue
        clusters: list[list[dict]] = []
        for tx in items:
            try:
                day = date.fromisoformat(str(tx["date"])[:10])
            except ValueError:
                continue
            placed = False
            for cluster in clusters:
                last = date.fromisoformat(str(cluster[-1]["date"])[:10])
                if abs((day - last).days) <= 3:
                    cluster.append(tx)
                    placed = True
                    break
            if not placed:
                clusters.append([tx])
        for cluster in clusters:
            if len(cluster) < 2:
                continue
            ids = sorted(tx["id"] for tx in cluster)
            first = cluster[0]
            findings.append(_finding(
                key=f"doublon:{'-'.join(str(i) for i in ids)}",
                kind="doublon_probable", severity="moyenne",
                title="Doublon probable d'opération",
                explanation=(
                    f"{len(cluster)} opérations de même montant "
                    f"({abs(float(first['amount'] or 0)):.2f} €), même "
                    "libellé et dates à 3 jours près sur le même compte. "
                    "Vérifiez s'il s'agit d'un double encodage ou de "
                    "deux paiements distincts ; rien n'est fusionné "
                    "automatiquement."),
                object_label=f"{first['label']} — {first['date']}",
                link="#transactions", link_label="Ouvrir les opérations",
                fingerprint_parts=[ids, key[1], key[2], key[3],
                                   [tx["date"] for tx in cluster]],
            ))

    # -- Opérations orphelines / incomplètes, regroupées par type de
    #    problème : un constat par signature avec compteur et exemples,
    #    pas des centaines de cartes identiques (fatigue §8.4).
    orphan_groups: dict[tuple, list[dict]] = {}
    for tx in transactions:
        problems = []
        if tx.get("account_id") is None and operations_accounts:
            problems.append("sans compte alors qu'un compte des "
                            "opérations existe")
        elif tx.get("account_id") is not None \
                and tx["account_id"] not in account_ids:
            problems.append("compte introuvable (orpheline)")
        if tx.get("kind") == "transfer" \
                and tx.get("transfer_account_id") is not None \
                and tx["transfer_account_id"] not in account_ids:
            problems.append("compte de destination introuvable")
        if tx.get("kind") in ("income", "expense") \
                and not categories_by_tx.get(tx["id"]):
            problems.append("sans nature (catégorie)")
        member = str(tx.get("member") or "").strip()
        if not member:
            problems.append("sans membre")
        elif member_names and _normalise(member) not in member_names:
            problems.append(f"membre « {member} » absent des fiches")
        if tx.get("recurring_id") is not None and recurring_ids \
                and tx["recurring_id"] not in recurring_ids:
            problems.append("récurrence d'origine introuvable")
        if problems:
            orphan_groups.setdefault(tuple(problems), []).append(tx)
    for problems, items in orphan_groups.items():
        examples = " ; ".join(
            f"{tx['label']} ({tx['date']})" for tx in items[:3])
        findings.append(_finding(
            key="operation_incomplete:" + _fingerprint(list(problems)),
            kind="operation_orpheline",
            severity="haute" if any("introuvable" in p for p in problems)
            else "moyenne",
            title="Opérations à compléter",
            explanation=(
                f"{len(items)} opération(s) " + ", ".join(problems) + ". "
                f"Exemples : {examples}. Complétez-les depuis la liste "
                "des opérations ; aucune valeur n'est devinée à votre "
                "place."),
            object_label=f"{len(items)} opération(s) — {examples}",
            link="#transactions", link_label="Ouvrir les opérations",
            fingerprint_parts=[list(problems),
                               sorted(tx["id"] for tx in items)],
        ))

    # -- Comptes : jalon ancien, épargne négative, fiche incomplète.
    milestones = _rows(db, "SELECT account_id, MAX(date) AS last_date,"
                           " COUNT(*) AS total"
                           " FROM account_balance_milestones"
                           " GROUP BY account_id")
    milestone_by_account = {m["account_id"]: m for m in milestones}
    incomplete_accounts: dict[tuple, list[str]] = {}
    for account in accounts:
        if not account.get("active"):
            continue
        label = str(account.get("name") or f"Compte {account['id']}")
        milestone = milestone_by_account.get(account["id"])
        last_date = str((milestone or {}).get("last_date") or "")
        stale_days = None
        if last_date:
            try:
                stale_days = (today - date.fromisoformat(last_date[:10])).days
            except ValueError:
                stale_days = None
        if not milestone or (stale_days is not None and stale_days > 60):
            findings.append(_finding(
                key=f"compte_sans_jalon:{account['id']}",
                kind="compte_sans_jalon_60_jours", severity="moyenne",
                title="Compte sans jalon de solde récent",
                explanation=(
                    "Aucun jalon de solde pour ce compte : son solde "
                    "n'est prouvé par aucun extrait."
                    if not milestone else
                    f"Dernier jalon il y a {stale_days} jours "
                    f"({last_date}) : au-delà de 60 jours, le solde "
                    "n'est plus prouvé par un extrait récent.")
                + " Posez un jalon depuis Comptes → Rapprochement.",
                object_label=label,
                link="#comptes", link_label="Ouvrir les comptes",
                fingerprint_parts=[account["id"], last_date],
            ))
        balance = float(account.get("balance") or 0)
        account_type = _normalise(account.get("account_type"))
        if balance < -0.005 and "courant" not in account_type:
            findings.append(_finding(
                key=f"epargne_negative:{account['id']}",
                kind="epargne_negative", severity="haute",
                title="Solde négatif hors compte courant",
                explanation=(
                    f"Solde encodé {balance:.2f} € sur un compte "
                    f"« {account.get('account_type') or ''} » : une "
                    "épargne négative signale en général un transfert "
                    "ou un solde à corriger."),
                object_label=label,
                link="#comptes", link_label="Ouvrir les comptes",
                fingerprint_parts=[account["id"], round(balance, 2)],
            ))
        missing = []
        if not str(account.get("bank") or "").strip():
            missing.append("banque")
        if not str(account.get("account_number") or "").strip():
            missing.append("numéro de compte")
        if missing:
            incomplete_accounts.setdefault(tuple(missing), []).append(label)

    for missing, labels in incomplete_accounts.items():
        findings.append(_finding(
            key="compte_incomplet:" + _fingerprint(list(missing)),
            kind="fiche_incomplete", severity="basse",
            title="Fiches comptes incomplètes",
            explanation=(
                f"{len(labels)} compte(s) sans " + " ni ".join(missing)
                + " : " + ", ".join(labels[:5])
                + ". Ces champs aident l'import bancaire et la "
                  "reconnaissance des transferts internes."),
            object_label=f"{len(labels)} compte(s) — "
                         + ", ".join(labels[:3]),
            link="#comptes", link_label="Ouvrir les comptes",
            fingerprint_parts=[list(missing), sorted(labels)],
        ))

    # -- Écarts de rapprochement non nuls (formule du cœur).
    for summary in reconciliation or []:
        gap = summary.get("gap")
        if gap is None or abs(float(gap)) < 0.01:
            continue
        account = summary.get("account") or {}
        account_id = account.get("id") or summary.get("account_id")
        account_name = (account.get("name")
                        or summary.get("account_name") or "")
        findings.append(_finding(
            key=f"ecart_rapprochement:{account_id}",
            kind="ecart_rapprochement", severity="haute",
            title="Écart de rapprochement non nul",
            explanation=(
                f"Écart de {float(gap):.2f} € entre le solde cible et "
                "le solde théorique (dernier jalon confirmé + "
                "opérations pointées depuis). Le détail entrée par "
                "entrée est dans Comptes → Rapprochement."),
            object_label=str(account_name or f"Compte {account_id}"),
            link="#comptes", link_label="Ouvrir le rapprochement",
            fingerprint_parts=[account_id, round(float(gap), 2)],
        ))

    # -- Fiches membres et biens incomplètes.
    for member in members:
        if not member.get("active"):
            continue
        missing = []
        if not str(member.get("birth_date") or "").strip():
            missing.append("date de naissance")
        if not str(member.get("relationship") or "").strip():
            missing.append("lien avec le foyer")
        if missing:
            findings.append(_finding(
                key=f"membre_incomplet:{member['id']}",
                kind="fiche_incomplete", severity="basse",
                title="Fiche membre incomplète",
                explanation="Manque : " + ", ".join(missing) + ". "
                            "Ces champs alimentent pension, fiscal et "
                            "arbre de la famille.",
                object_label=str(member.get("name") or ""),
                link="#household", link_label="Ouvrir Mon ménage",
                fingerprint_parts=[member["id"], missing],
            ))
    properties = _rows(
        db, "SELECT id, name, address, property_type, peb,"
            " cadastral_income, current_value, active FROM properties")
    for prop in properties:
        if not prop.get("active", 1):
            continue
        missing = []
        if not str(prop.get("address") or "").strip():
            missing.append("adresse")
        if _normalise(prop.get("property_type")) in (
                "maison", "villa", "appartement", "immeuble") \
                and not str(prop.get("peb") or "").strip():
            missing.append("PEB")
        if not prop.get("cadastral_income"):
            missing.append("revenu cadastral")
        if not prop.get("current_value"):
            missing.append("valeur actuelle")
        if missing:
            findings.append(_finding(
                key=f"bien_incomplet:{prop['id']}",
                kind="fiche_incomplete", severity="basse",
                title="Fiche bien incomplète",
                explanation="Manque : " + ", ".join(missing) + ". "
                            "Complétez la fiche dans Patrimoine ; "
                            "« inconnu » vaut mieux qu'un vide deviné.",
                object_label=str(prop.get("name") or ""),
                link="#patrimoine", link_label="Ouvrir le patrimoine",
                fingerprint_parts=[prop["id"], missing],
            ))

    # -- Mémoire des constats ignorés : même clé + même empreinte =
    #    masqué ; si les données changent, l'empreinte change et le
    #    constat réapparaît.
    ignored_rows = _rows(
        db, "SELECT finding_key, fingerprint, ignored_by, created_at"
            " FROM quality_ignored WHERE household_id = ?",
        (str(household_id or "default"),))
    ignored = {(r["finding_key"], r["fingerprint"]) for r in ignored_rows}
    visible, hidden = [], []
    for finding in findings:
        if (finding["key"], finding["fingerprint"]) in ignored:
            hidden.append(finding)
        else:
            visible.append(finding)
    order = {"haute": 0, "moyenne": 1, "basse": 2}
    visible.sort(key=lambda f: (order.get(f["severity"], 3), f["title"],
                                f["object_label"]))
    counts = {severity: sum(1 for f in visible if f["severity"] == severity)
              for severity in SEVERITY_LABELS}
    return {
        "findings": visible,
        "ignored_count": len(hidden),
        "counts": counts,
        "total": len(visible),
        "checked_at": today.isoformat(),
        "note": ("Contrôles calculés sur les données du foyer, sans "
                 "correction automatique : chaque constat renvoie vers "
                 "l'écran de correction. Ignorer un constat le masque "
                 "tant que les données qui le fondent ne changent pas."),
    }


def ignore_finding(db: sqlite3.Connection, *, household_id: str,
                   finding_key: str, fingerprint: str, actor: str,
                   note: str = "") -> dict:
    """Mémorise un constat ignoré (clé + empreinte des données)."""
    init_schema(db)
    db.execute(
        """INSERT OR IGNORE INTO quality_ignored(
               household_id, finding_key, fingerprint, ignored_by, note,
               created_at) VALUES(?, ?, ?, ?, ?, ?)""",
        (str(household_id or "default"), str(finding_key)[:200],
         str(fingerprint)[:64], str(actor or "")[:160],
         str(note or "")[:300], _now_iso()))
    return {"ignored": True, "key": finding_key}
