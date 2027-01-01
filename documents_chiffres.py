# -*- coding: utf-8 -*-
"""Documents du foyer : registre transversal + fichiers chiffrés au repos.

Audit expert §3.8/§5.7/§8.7, temps 1 (registre) et temps 2
(hébergement) livrés ensemble, avec la question de la clé traitée
explicitement plutôt qu'à moitié :

- **Registre sobre transversal** : type, intitulé, référence, lieu de
  conservation papier, date, expiration, personne informée, résumé,
  visibilité, membre concerné, et rattachements multiples validés
  vers les fiches existantes (bien, véhicule, équipement, inventaire/
  garantie, contrat Protection, compteur/contrat Énergie, facture =
  opération, membre, entrée du registre documents d'un bien, projet).
  Une entrée de registre **sans fichier** reste possible : le papier
  chez le notaire se consigne sans être hébergé.
- **Fichier hébergé, chiffré au repos** : AES-256-GCM (bibliothèque
  ``cryptography``, jamais de chiffrement maison pour le coffre du
  foyer), une clé de données (DEK) aléatoire **par document**,
  elle-même chiffrée (« enveloppe ») par la clé du foyer (KEK).
  Le texte chiffré vit en base (la sauvegarde SQLite l'emporte donc),
  la KEK **jamais** : variable d'environnement
  ``GESTIMENAGE_DOCUMENTS_KEY`` ou fichier ``documents_key`` (0600)
  à côté de la base du foyer, hors dépôt, hors journal, hors export.
  Une fuite de la seule base (ou de son export) ne livre aucun
  contenu ; en revanche clé et base sur le même volume ne protègent
  pas d'un vol du NAS entier — c'est la décision à trancher
  (voir ``docs/DOCUMENTS-CHIFFRES.md`` : options, recommandation,
  migration par simple ré-enveloppement des DEK, sans rechiffrer
  les fichiers).
- **Fail-closed** : bibliothèque absente, clé invalide ou clé
  introuvable alors que des fichiers existent = refus clair, jamais
  de régénération silencieuse qui rendrait l'existant illisible,
  jamais de repli en clair.
- **Limites** : 10 Mo par fichier, quota foyer (500 Mo par défaut,
  ``GESTIMENAGE_DOCUMENTS_QUOTA_MB``), types fermés vérifiés par
  extension **et** signature binaire (PDF, JPEG, PNG, WebP, texte,
  DOCX/XLSX/ODT) ; SVG/HTML/exécutables refusés. Pas d'antivirus :
  dit plainement, le téléchargement est toujours en pièce jointe
  (``attachment`` + ``nosniff`` + ``no-store``), aucun aperçu en ligne.
- **Isolation** : chaque table porte ``household_id``, chaque lecture
  filtre dessus ; en multi-clients chaque espace a de plus sa base
  et son fichier de clé. Démo : métadonnées fictives seulement,
  aucun fichier, aucun téléchargement, aucune écriture.
- **Export / effacement** : l'export complet du foyer n'emporte que
  les métadonnées (jamais texte chiffré, DEK enveloppée ni nonce) ;
  l'export des documents eux-mêmes est un ZIP déchiffré séparé,
  confirmé et journalisé par l'appelant. La suppression est
  définitive (métadonnées + texte chiffré), journalisée sans
  contenu ; les sauvegardes antérieures gardent leur copie jusqu'à
  rotation, dit dans l'écran.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

ALGO = "AES-256-GCM/enveloppe-v1"
MAX_FILE_BYTES = 10 * 1024 * 1024
DEFAULT_QUOTA_MB = 500

DOC_TYPES = (
    "Acte", "Bail", "Contrat / police", "Garantie", "Facture",
    "Certificat (PEB, électrique…)", "Identité / état civil",
    "Testament / procuration", "Manuel / notice", "Photo / plan",
    "Courrier officiel", "Autre",
)
VISIBILITIES = {
    "foyer": "Tout le foyer connecté",
    "gestionnaire": "Gestionnaire uniquement",
}

# Rattachements fermés : type -> (libellé, table, champs du libellé).
# La table peut ne pas exister (plugin jamais initialisé) : le type
# est alors indisponible, dit comme tel, jamais inventé.
LINK_TYPES = {
    "bien": ("Bien (patrimoine)", "properties", ("name", "address")),
    "vehicule": ("Véhicule", "vehicule_vehicules", ("label", "plate")),
    "equipement": ("Équipement (maison)", "maison_equipements",
                   ("label", "location")),
    "inventaire": ("Inventaire / garantie (foyer)", "foyer_inventory",
                   ("label", "room")),
    "contrat": ("Contrat / police (protection)", "protection_polices",
                ("label", "policy_number")),
    "compteur": ("Compteur / contrat (énergie)", "energie_compteurs",
                 ("label", "contract_ref")),
    "facture": ("Facture / opération", "transactions",
                ("label", "date")),
    "membre": ("Membre", "members", ("name",)),
    "registre_bien": ("Registre documents d'un bien", "property_documents",
                      ("title", "reference")),
    "projet": ("Projet", "household_projects", ("label",)),
}
# Tables portant household_id : le rattachement doit rester dans le foyer.
_HOUSEHOLD_TABLES = {"vehicule_vehicules", "maison_equipements",
                     "foyer_inventory", "protection_polices",
                     "energie_compteurs"}

# Extension -> (type MIME canonique, signatures binaires acceptées).
# ``None`` = contrôle texte (décodable UTF-8, sans octet nul).
FILE_TYPES = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".webp": ("image/webp", (b"RIFF",)),
    ".txt": ("text/plain; charset=utf-8", None),
    ".docx": ("application/vnd.openxmlformats-officedocument."
              "wordprocessingml.document", (b"PK\x03\x04",)),
    ".xlsx": ("application/vnd.openxmlformats-officedocument."
              "spreadsheetml.sheet", (b"PK\x03\x04",)),
    ".odt": ("application/vnd.oasis.opendocument.text", (b"PK\x03\x04",)),
}


class DocumentsError(ValueError):
    """Refus métier clair (validation, clé, chiffrement)."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(value, limit=240) -> str:
    return str(value or "").strip()[:limit]


def _iso_date(value, label) -> str:
    text = _text(value, 10)
    if not text:
        return ""
    try:
        date.fromisoformat(text)
    except ValueError:
        raise DocumentsError(f"{label} n'est pas une date valide.")
    return text


def quota_bytes() -> int:
    try:
        mb = int(os.environ.get("GESTIMENAGE_DOCUMENTS_QUOTA_MB") or
                 DEFAULT_QUOTA_MB)
    except ValueError:
        mb = DEFAULT_QUOTA_MB
    return max(10, min(mb, 20000)) * 1024 * 1024


# ---------------------------------------------------------------------------
# Schéma (migration douce : tables nouvelles, rien d'existant touché)
# ---------------------------------------------------------------------------

def init_schema(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS documents_registre (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            title TEXT NOT NULL,
            doc_type TEXT NOT NULL DEFAULT 'Autre',
            reference TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            informed_person TEXT NOT NULL DEFAULT '',
            doc_date TEXT NOT NULL DEFAULT '',
            expiry_date TEXT NOT NULL DEFAULT '',
            visibility TEXT NOT NULL DEFAULT 'foyer',
            owner_member_id INTEGER,
            archived_at TEXT NOT NULL DEFAULT '',
            demo_fictif INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_documents_registre_foyer
            ON documents_registre(household_id, archived_at, expiry_date);
        CREATE TABLE IF NOT EXISTS documents_fichiers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            document_id INTEGER NOT NULL UNIQUE
                REFERENCES documents_registre(id) ON DELETE CASCADE,
            filename TEXT NOT NULL,
            mime TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            sha256_plain TEXT NOT NULL,
            ciphertext BLOB NOT NULL,
            nonce BLOB NOT NULL,
            wrapped_dek BLOB NOT NULL,
            wrap_nonce BLOB NOT NULL,
            algo TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            uploaded_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_documents_fichiers_foyer
            ON documents_fichiers(household_id);
        CREATE TABLE IF NOT EXISTS documents_liens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            household_id TEXT NOT NULL DEFAULT 'default',
            document_id INTEGER NOT NULL
                REFERENCES documents_registre(id) ON DELETE CASCADE,
            entity_type TEXT NOT NULL,
            entity_id INTEGER NOT NULL,
            entity_label TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(document_id, entity_type, entity_id)
        );
        CREATE INDEX IF NOT EXISTS ix_documents_liens_cible
            ON documents_liens(household_id, entity_type, entity_id);
    """)


def _table_exists(db, name: str) -> bool:
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,)).fetchone() is not None


# ---------------------------------------------------------------------------
# Clé du foyer (KEK) : hors base, jamais journalisée ni exportée
# ---------------------------------------------------------------------------

def _decode_key(raw: str) -> bytes:
    text = str(raw or "").strip()
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            padded = text + "=" * (-len(text) % 4)
            key = decoder(padded.encode("ascii"))
        except Exception:
            continue
        if len(key) == 32:
            return key
    raise DocumentsError(
        "Clé documents invalide : 32 octets encodés en base64 attendus. "
        "Rien n'a été lu ni écrit ; corrigez la clé puis réessayez.")


def key_fingerprint(kek: bytes) -> str:
    """Empreinte courte pour identifier la clé sans jamais la montrer."""
    return hashlib.sha256(kek).hexdigest()[:8]


def load_or_create_kek(key_dir, *, existing_files: int = 0):
    """Retourne (kek, source). Source : « environnement » ou « fichier ».

    Ordre : ``GESTIMENAGE_DOCUMENTS_KEY`` (base64), sinon
    ``GESTIMENAGE_DOCUMENTS_KEY_FILE``, sinon ``documents_key`` dans
    ``key_dir`` (dossier de la base du foyer). Création seulement si
    aucun fichier chiffré n'existe encore : sinon une clé absente est
    un incident de restauration, pas une occasion d'en générer une
    qui rendrait l'existant définitivement illisible.
    """
    env_key = os.environ.get("GESTIMENAGE_DOCUMENTS_KEY", "").strip()
    if env_key:
        return _decode_key(env_key), "environnement"
    env_file = os.environ.get("GESTIMENAGE_DOCUMENTS_KEY_FILE", "").strip()
    path = Path(env_file) if env_file else (
        Path(key_dir) / "documents_key" if key_dir else None)
    if path is None:
        raise DocumentsError(
            "Aucun emplacement de clé documents connu : définissez "
            "GESTIMENAGE_DOCUMENTS_KEY ou GESTIMENAGE_DOCUMENTS_KEY_FILE.")
    if path.exists():
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise DocumentsError(
                f"Fichier de clé documents illisible ({exc.__class__.__name__}).")
        return _decode_key(raw), "fichier"
    if existing_files:
        raise DocumentsError(
            "Clé documents introuvable alors que des fichiers chiffrés "
            "existent : restaurez le fichier de clé (ou la variable "
            "d'environnement) d'origine. Aucune nouvelle clé n'a été "
            "générée, pour ne pas rendre ces documents illisibles.")
    kek = secrets.token_bytes(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:  # course entre deux processus : relire
        return _decode_key(path.read_text(encoding="utf-8")), "fichier"
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(base64.urlsafe_b64encode(kek).decode("ascii") + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return kek, "fichier"


def kek_status(key_dir, *, existing_files: int = 0) -> dict:
    """État de la clé pour l'écran, sans jamais exposer la clé."""
    try:
        kek, source = load_or_create_kek(
            key_dir, existing_files=existing_files)
        return {"available": True, "source": source,
                "fingerprint": key_fingerprint(kek), "error": ""}
    except DocumentsError as exc:
        return {"available": False, "source": "", "fingerprint": "",
                "error": str(exc)}


# ---------------------------------------------------------------------------
# Chiffrement d'enveloppe AES-256-GCM
# ---------------------------------------------------------------------------

def _aesgcm(key: bytes):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise DocumentsError(
            "Bibliothèque de chiffrement « cryptography » absente de "
            "l'image : dépôt et téléchargement de fichiers refusés "
            "(fail-closed), le registre reste consultable. Reconstruire "
            "l'image avec le requirements.txt de cette version.")
    return AESGCM(key)


def crypto_available() -> bool:
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa
        return True
    except ImportError:
        return False


def _aad(household_id, document_id) -> bytes:
    return f"gestimenage-documents:v1:{household_id}:{document_id}".encode()


def encrypt_file(kek: bytes, household_id, document_id,
                 plaintext: bytes) -> dict:
    dek = secrets.token_bytes(32)
    nonce = secrets.token_bytes(12)
    wrap_nonce = secrets.token_bytes(12)
    aad = _aad(household_id, document_id)
    ciphertext = _aesgcm(dek).encrypt(nonce, plaintext, aad)
    wrapped = _aesgcm(kek).encrypt(wrap_nonce, dek, aad + b":dek")
    return {"ciphertext": ciphertext, "nonce": nonce,
            "wrapped_dek": wrapped, "wrap_nonce": wrap_nonce,
            "algo": ALGO,
            "sha256_plain": hashlib.sha256(plaintext).hexdigest()}


def decrypt_file(kek: bytes, household_id, document_id, row) -> bytes:
    aad = _aad(household_id, document_id)
    try:
        dek = _aesgcm(kek).decrypt(
            bytes(row["wrap_nonce"]), bytes(row["wrapped_dek"]),
            aad + b":dek")
        plaintext = _aesgcm(dek).decrypt(
            bytes(row["nonce"]), bytes(row["ciphertext"]), aad)
    except DocumentsError:
        raise
    except Exception:
        raise DocumentsError(
            "Déchiffrement impossible : clé différente de celle du "
            "dépôt, ou fichier altéré. Rien n'a été livré.")
    if hashlib.sha256(plaintext).hexdigest() != row["sha256_plain"]:
        raise DocumentsError(
            "Empreinte du document déchiffré incohérente : rien n'a "
            "été livré.")
    return plaintext


def rotate_kek(db, household_id, old_kek: bytes, new_kek: bytes) -> int:
    """Ré-enveloppe toutes les DEK du foyer sous une nouvelle KEK.

    C'est le chemin de migration vers l'option « phrase de passe »
    ou une clé externe : les fichiers ne sont pas rechiffrés, seule
    l'enveloppe change. Retourne le nombre de fichiers tournés.
    L'appelant journalise et ne remplace l'ancienne clé qu'après
    succès complet (transaction).
    """
    rows = db.execute(
        "SELECT * FROM documents_fichiers WHERE household_id=?",
        (str(household_id),)).fetchall()
    for row in rows:
        aad = _aad(household_id, row["document_id"])
        try:
            dek = _aesgcm(old_kek).decrypt(
                bytes(row["wrap_nonce"]), bytes(row["wrapped_dek"]),
                aad + b":dek")
        except Exception:
            raise DocumentsError(
                "Rotation interrompue : un document ne se déchiffre "
                "pas avec l'ancienne clé. Aucune enveloppe modifiée "
                "si l'appelant annule la transaction.")
        wrap_nonce = secrets.token_bytes(12)
        wrapped = _aesgcm(new_kek).encrypt(wrap_nonce, dek, aad + b":dek")
        db.execute(
            "UPDATE documents_fichiers SET wrapped_dek=?, wrap_nonce=?, "
            "updated_at=? WHERE id=? AND household_id=?",
            (wrapped, wrap_nonce, _now(), row["id"], str(household_id)))
    return len(rows)


# ---------------------------------------------------------------------------
# Validation fichier : taille, type fermé, signature binaire
# ---------------------------------------------------------------------------

def safe_filename(name: str) -> str:
    base = Path(str(name or "").replace("\\", "/")).name
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip().strip(".")
    return (base or "document")[:180]


def validate_file(filename: str, content: bytes) -> tuple[str, str]:
    """Retourne (nom sûr, MIME canonique) ou lève DocumentsError."""
    name = safe_filename(filename)
    if not content:
        raise DocumentsError("Fichier vide : rien à déposer.")
    if len(content) > MAX_FILE_BYTES:
        raise DocumentsError(
            f"Fichier trop volumineux : {len(content) // (1024 * 1024)} Mo "
            f"pour une limite de {MAX_FILE_BYTES // (1024 * 1024)} Mo.")
    extension = Path(name).suffix.lower()
    if extension not in FILE_TYPES:
        raise DocumentsError(
            "Type de fichier refusé. Acceptés : PDF, JPEG, PNG, WebP, "
            "texte, DOCX, XLSX, ODT. (SVG, HTML et exécutables sont "
            "refusés : risque de contenu actif.)")
    mime, signatures = FILE_TYPES[extension]
    if signatures is None:
        if b"\x00" in content:
            raise DocumentsError("Ce fichier texte contient des octets "
                                 "binaires : dépôt refusé.")
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            raise DocumentsError("Ce fichier texte n'est pas en UTF-8 : "
                                 "dépôt refusé.")
    elif extension == ".webp":
        if not (content[:4] == b"RIFF" and content[8:12] == b"WEBP"):
            raise DocumentsError(
                "Signature binaire incohérente avec l'extension .webp : "
                "dépôt refusé.")
    elif not any(content.startswith(sig) for sig in signatures):
        raise DocumentsError(
            f"Signature binaire incohérente avec l'extension "
            f"{extension} : dépôt refusé (renommer un fichier ne suffit "
            "pas à changer son type).")
    return name, mime


# ---------------------------------------------------------------------------
# Registre : validation, CRUD, rattachements
# ---------------------------------------------------------------------------

def validate_payload(data: dict) -> dict:
    title = _text(data.get("title"), 240)
    if not title:
        raise DocumentsError("Indiquez un intitulé de document.")
    doc_type = _text(data.get("doc_type"), 60) or "Autre"
    if doc_type not in DOC_TYPES:
        raise DocumentsError("Choisissez un type de document valide.")
    visibility = _text(data.get("visibility"), 30) or "foyer"
    if visibility not in VISIBILITIES:
        raise DocumentsError("Choisissez une visibilité valide.")
    owner = data.get("owner_member_id")
    try:
        owner = int(owner) if owner not in (None, "", 0) else None
    except (TypeError, ValueError):
        raise DocumentsError("Membre concerné invalide.")
    doc_date = _iso_date(data.get("doc_date"), "La date du document")
    expiry = _iso_date(data.get("expiry_date"), "L'expiration")
    if doc_date and expiry and expiry < doc_date:
        raise DocumentsError(
            "L'expiration précède la date du document : vérifiez.")
    return {
        "title": title, "doc_type": doc_type,
        "reference": _text(data.get("reference"), 240),
        "location": _text(data.get("location"), 240),
        "summary": _text(data.get("summary"), 1000),
        "informed_person": _text(data.get("informed_person"), 240),
        "doc_date": doc_date, "expiry_date": expiry,
        "visibility": visibility, "owner_member_id": owner,
    }


def can_see(row, *, role: str = "", demo: bool = False) -> bool:
    if demo:
        return bool(row["demo_fictif"]) and row["visibility"] == "foyer"
    if row["visibility"] == "gestionnaire":
        return str(role or "") in ("", "gestionnaire", "super-admin")
    return True


def _entity_label(db, household_id, entity_type: str, entity_id: int):
    """Libellé vivant de la fiche rattachée, ou None si introuvable."""
    _label, table, fields = LINK_TYPES[entity_type]
    if not _table_exists(db, table):
        return None
    sql = f"SELECT * FROM {table} WHERE id=?"
    params = [entity_id]
    if table in _HOUSEHOLD_TABLES:
        columns = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        if "household_id" in columns:
            sql += " AND household_id=?"
            params.append(str(household_id))
    row = db.execute(sql, params).fetchone()
    if row is None:
        return None
    parts = [_text(row[field], 120) for field in fields
             if field in row.keys() and _text(row[field], 120)]
    return " — ".join(parts) or f"#{entity_id}"


def link_options(db, household_id) -> dict:
    """Fiches rattachables par type (lecture seule, bornée)."""
    options = {}
    for entity_type, (label, table, _fields) in LINK_TYPES.items():
        items = []
        if _table_exists(db, table):
            sql = f"SELECT id FROM {table}"
            params = []
            if table in _HOUSEHOLD_TABLES:
                columns = {r[1] for r in
                           db.execute(f"PRAGMA table_info({table})")}
                if "household_id" in columns:
                    sql += " WHERE household_id=?"
                    params.append(str(household_id))
            sql += " ORDER BY id DESC LIMIT 200"
            for row in db.execute(sql, params):
                items.append({
                    "id": row["id"],
                    "label": _entity_label(db, household_id,
                                           entity_type, row["id"]) or "",
                })
        options[entity_type] = {"label": label, "available": bool(items),
                                "items": items}
    return options


def _validate_links(db, household_id, links) -> list[dict]:
    result, seen = [], set()
    for link in links or []:
        if not isinstance(link, dict):
            raise DocumentsError("Rattachement invalide.")
        entity_type = _text(link.get("entity_type"), 40)
        if entity_type not in LINK_TYPES:
            raise DocumentsError(
                f"Type de rattachement inconnu : {entity_type or '—'}.")
        try:
            entity_id = int(link.get("entity_id"))
        except (TypeError, ValueError):
            raise DocumentsError("Rattachement sans fiche choisie.")
        if (entity_type, entity_id) in seen:
            continue
        label = _entity_label(db, household_id, entity_type, entity_id)
        if label is None:
            raise DocumentsError(
                "Fiche rattachée introuvable dans ce foyer "
                f"({LINK_TYPES[entity_type][0]} #{entity_id}).")
        seen.add((entity_type, entity_id))
        result.append({"entity_type": entity_type,
                       "entity_id": entity_id, "entity_label": label})
    return result


def _document_dict(db, household_id, row) -> dict:
    item = dict(row)
    item["demo_fictif"] = bool(item["demo_fictif"])
    file_row = db.execute(
        "SELECT filename, mime, size_bytes, sha256_plain, algo, version, "
        "uploaded_by, updated_at FROM documents_fichiers "
        "WHERE document_id=? AND household_id=?",
        (row["id"], str(household_id))).fetchone()
    item["file"] = dict(file_row) if file_row else None
    item["links"] = []
    for link in db.execute(
            "SELECT entity_type, entity_id, entity_label "
            "FROM documents_liens WHERE document_id=? AND household_id=? "
            "ORDER BY entity_type, entity_id",
            (row["id"], str(household_id))):
        live = _entity_label(db, household_id, link["entity_type"],
                             link["entity_id"])
        item["links"].append({
            "entity_type": link["entity_type"],
            "entity_type_label": LINK_TYPES[link["entity_type"]][0],
            "entity_id": link["entity_id"],
            "entity_label": live or link["entity_label"],
            "entity_missing": live is None,
        })
    return item


def list_documents(db, household_id, *, role="", demo=False, query="",
                   doc_type="", entity_type="", entity_id=None,
                   include_archived=False) -> list[dict]:
    init_schema(db)
    sql = ("SELECT * FROM documents_registre WHERE household_id=?")
    params = [str(household_id)]
    if not include_archived:
        sql += " AND archived_at=''"
    if doc_type:
        sql += " AND doc_type=?"
        params.append(doc_type)
    sql += " ORDER BY (expiry_date=''), expiry_date, title COLLATE NOCASE"
    rows = [row for row in db.execute(sql, params)
            if can_see(row, role=role, demo=demo)]
    items = [_document_dict(db, household_id, row) for row in rows]
    if entity_type:
        items = [item for item in items if any(
            link["entity_type"] == entity_type and
            (entity_id is None or link["entity_id"] == int(entity_id))
            for link in item["links"])]
    needle = _text(query, 120).casefold()
    if needle:
        items = [item for item in items if needle in " ".join(
            str(item.get(field) or "") for field in
            ("title", "reference", "location", "summary", "doc_type")
        ).casefold() or any(needle in link["entity_label"].casefold()
                            for link in item["links"])]
    return items


def get_document(db, household_id, document_id, *, role="", demo=False):
    init_schema(db)
    row = db.execute(
        "SELECT * FROM documents_registre WHERE id=? AND household_id=?",
        (document_id, str(household_id))).fetchone()
    if row is None or not can_see(row, role=role, demo=demo):
        return None
    return _document_dict(db, household_id, row)


def _set_links(db, household_id, document_id, links):
    validated = _validate_links(db, household_id, links)
    db.execute("DELETE FROM documents_liens WHERE document_id=? "
               "AND household_id=?", (document_id, str(household_id)))
    for link in validated:
        db.execute(
            "INSERT INTO documents_liens(household_id, document_id, "
            "entity_type, entity_id, entity_label) VALUES (?,?,?,?,?)",
            (str(household_id), document_id, link["entity_type"],
             link["entity_id"], link["entity_label"]))
    return validated


def create_document(db, household_id, data: dict, *, actor="") -> dict:
    init_schema(db)
    fields = validate_payload(data)
    links = _validate_links(db, household_id, data.get("links"))
    cursor = db.execute(
        "INSERT INTO documents_registre(household_id, title, doc_type, "
        "reference, location, summary, informed_person, doc_date, "
        "expiry_date, visibility, owner_member_id, created_by) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (str(household_id), fields["title"], fields["doc_type"],
         fields["reference"], fields["location"], fields["summary"],
         fields["informed_person"], fields["doc_date"],
         fields["expiry_date"], fields["visibility"],
         fields["owner_member_id"], _text(actor, 160)))
    document_id = cursor.lastrowid
    _set_links(db, household_id, document_id, links)
    return get_document(db, household_id, document_id, role="gestionnaire")


def update_document(db, household_id, document_id, data: dict) -> dict | None:
    init_schema(db)
    row = db.execute(
        "SELECT * FROM documents_registre WHERE id=? AND household_id=?",
        (document_id, str(household_id))).fetchone()
    if row is None:
        return None
    fields = validate_payload(data)
    links = _validate_links(db, household_id, data.get("links"))
    db.execute(
        "UPDATE documents_registre SET title=?, doc_type=?, reference=?, "
        "location=?, summary=?, informed_person=?, doc_date=?, "
        "expiry_date=?, visibility=?, owner_member_id=?, updated_at=? "
        "WHERE id=? AND household_id=?",
        (fields["title"], fields["doc_type"], fields["reference"],
         fields["location"], fields["summary"], fields["informed_person"],
         fields["doc_date"], fields["expiry_date"], fields["visibility"],
         fields["owner_member_id"], _now(), document_id,
         str(household_id)))
    _set_links(db, household_id, document_id, links)
    return get_document(db, household_id, document_id, role="gestionnaire")


def archive_document(db, household_id, document_id, archived=True):
    init_schema(db)
    cursor = db.execute(
        "UPDATE documents_registre SET archived_at=?, updated_at=? "
        "WHERE id=? AND household_id=?",
        (_now() if archived else "", _now(), document_id,
         str(household_id)))
    if not cursor.rowcount:
        return None
    return get_document(db, household_id, document_id, role="gestionnaire")


def delete_document(db, household_id, document_id) -> dict | None:
    """Effacement définitif : métadonnées, liens et texte chiffré."""
    init_schema(db)
    item = get_document(db, household_id, document_id, role="gestionnaire")
    if item is None:
        return None
    db.execute("DELETE FROM documents_liens WHERE document_id=? "
               "AND household_id=?", (document_id, str(household_id)))
    db.execute("DELETE FROM documents_fichiers WHERE document_id=? "
               "AND household_id=?", (document_id, str(household_id)))
    db.execute("DELETE FROM documents_registre WHERE id=? "
               "AND household_id=?", (document_id, str(household_id)))
    return {"id": item["id"], "title": item["title"],
            "doc_type": item["doc_type"],
            "had_file": bool(item["file"])}


# ---------------------------------------------------------------------------
# Fichier : dépôt (quota), lecture déchiffrée, résumé, échéances
# ---------------------------------------------------------------------------

def used_bytes(db, household_id) -> int:
    init_schema(db)
    row = db.execute(
        "SELECT COALESCE(SUM(size_bytes),0) FROM documents_fichiers "
        "WHERE household_id=?", (str(household_id),)).fetchone()
    return int(row[0] or 0)


def file_count(db, household_id) -> int:
    init_schema(db)
    return int(db.execute(
        "SELECT COUNT(*) FROM documents_fichiers WHERE household_id=?",
        (str(household_id),)).fetchone()[0])


def attach_file(db, household_id, document_id, kek: bytes, filename: str,
                content: bytes, *, actor="") -> dict:
    init_schema(db)
    item = get_document(db, household_id, document_id, role="gestionnaire")
    if item is None:
        raise DocumentsError("Document introuvable dans ce foyer.")
    name, mime = validate_file(filename, content)
    previous = item["file"]["size_bytes"] if item["file"] else 0
    if used_bytes(db, household_id) - previous + len(content) > quota_bytes():
        raise DocumentsError(
            "Quota documents du foyer atteint "
            f"({quota_bytes() // (1024 * 1024)} Mo) : archivez ou "
            "effacez d'anciens documents, ou relevez "
            "GESTIMENAGE_DOCUMENTS_QUOTA_MB.")
    sealed = encrypt_file(kek, household_id, document_id, content)
    version = (item["file"]["version"] + 1) if item["file"] else 1
    db.execute(
        "INSERT INTO documents_fichiers(household_id, document_id, "
        "filename, mime, size_bytes, sha256_plain, ciphertext, nonce, "
        "wrapped_dek, wrap_nonce, algo, version, uploaded_by, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(document_id) DO UPDATE SET filename=excluded.filename, "
        "mime=excluded.mime, size_bytes=excluded.size_bytes, "
        "sha256_plain=excluded.sha256_plain, "
        "ciphertext=excluded.ciphertext, nonce=excluded.nonce, "
        "wrapped_dek=excluded.wrapped_dek, "
        "wrap_nonce=excluded.wrap_nonce, algo=excluded.algo, "
        "version=excluded.version, uploaded_by=excluded.uploaded_by, "
        "updated_at=excluded.updated_at",
        (str(household_id), document_id, name, mime, len(content),
         sealed["sha256_plain"], sealed["ciphertext"], sealed["nonce"],
         sealed["wrapped_dek"], sealed["wrap_nonce"], sealed["algo"],
         version, _text(actor, 160), _now()))
    return get_document(db, household_id, document_id, role="gestionnaire")


def read_file(db, household_id, document_id, kek: bytes):
    """Retourne (métadonnées, contenu déchiffré) ou (item, None)."""
    init_schema(db)
    item = get_document(db, household_id, document_id, role="gestionnaire")
    if item is None or not item["file"]:
        return item, None
    row = db.execute(
        "SELECT * FROM documents_fichiers WHERE document_id=? "
        "AND household_id=?",
        (document_id, str(household_id))).fetchone()
    return item, decrypt_file(kek, household_id, document_id, row)


def summary(db, household_id, *, role="", demo=False,
            today: date | None = None) -> dict:
    today = today or date.today()
    items = list_documents(db, household_id, role=role, demo=demo,
                           include_archived=True)
    active = [item for item in items if not item["archived_at"]]
    expiring = [item for item in active if item["expiry_date"] and
                today.isoformat() <= item["expiry_date"] <=
                date.fromordinal(today.toordinal() + 90).isoformat()]
    expired = [item for item in active if item["expiry_date"] and
               item["expiry_date"] < today.isoformat()]
    used = used_bytes(db, household_id) if not demo else 0
    return {
        "total": len(active), "archived": len(items) - len(active),
        "with_file": sum(1 for item in active if item["file"]),
        "register_only": sum(1 for item in active if not item["file"]),
        "expiring_90d": len(expiring), "expired": len(expired),
        "used_bytes": used, "quota_bytes": quota_bytes(),
        "max_file_bytes": MAX_FILE_BYTES,
        "crypto_available": crypto_available(), "algo": ALGO,
    }


def deadlines(db, household_id, start, end):
    """Fournisseur d'échéances Pilotage : expirations de documents."""
    init_schema(db)
    items = []
    for row in db.execute(
            "SELECT id, title, doc_type, expiry_date FROM "
            "documents_registre WHERE household_id=? AND archived_at='' "
            "AND expiry_date<>'' ORDER BY expiry_date",
            (str(household_id),)):
        if start.isoformat() <= row["expiry_date"] <= end.isoformat():
            items.append({
                "key": f"documents:expiration:{row['id']}",
                "date": row["expiry_date"],
                "title": f"Document à renouveler : {row['title']}",
                "detail": f"{row['doc_type']} — expiration consignée "
                          "au registre Documents.",
                "amount": None, "direction": "neutre",
                "family": "documents", "view": "module/documents",
                "action": "Ouvrir Documents"})
    return items


def export_zip(db, household_id, kek: bytes, *, role="gestionnaire"):
    """ZIP déchiffré du foyer + manifeste à empreintes.

    Export sensible : l'appelant exige une confirmation explicite,
    journalise, et refuse en démo. Les noms dans l'archive sont
    préfixés par l'id pour éviter toute collision ou traversée.
    """
    items = list_documents(db, household_id, role=role,
                           include_archived=True)
    buffer = io.BytesIO()
    manifest = {"format": "gestimenage-documents-export", "version": 1,
                "generated_at": _now(), "documents": []}
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for item in items:
            entry = {key: item.get(key) for key in
                     ("id", "title", "doc_type", "reference", "location",
                      "summary", "informed_person", "doc_date",
                      "expiry_date", "visibility", "archived_at")}
            entry["links"] = item["links"]
            entry["file"] = None
            if item["file"]:
                _item, content = read_file(db, household_id, item["id"],
                                           kek)
                name = (f"documents/{item['id']:06d}-"
                        f"{safe_filename(item['file']['filename'])}")
                archive.writestr(name, content)
                entry["file"] = {
                    "archive_name": name,
                    "filename": item["file"]["filename"],
                    "mime": item["file"]["mime"],
                    "size_bytes": item["file"]["size_bytes"],
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            manifest["documents"].append(entry)
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=1))
        archive.writestr(
            "LISEZ-MOI.txt",
            "Export des documents du foyer — GestiMénage\n"
            "============================================\n\n"
            "Archive DÉCHIFFRÉE : à conserver comme les originaux, "
            "hors de tout partage non maîtrisé.\n"
            "manifest.json décrit chaque document, ses rattachements "
            "et l'empreinte SHA-256 de chaque fichier.\n")
    return buffer.getvalue(), manifest
