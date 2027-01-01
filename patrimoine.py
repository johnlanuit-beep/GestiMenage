# -*- coding: utf-8 -*-
"""Patrimoine bien approfondi (Lot 3, audit §5).

Principes tenus par ce module :
- progressif : un bien se crée avec nom, type et adresse ; tout le reste
  est optionnel, groupé en volets, avec un score de complétude sobre ;
- « inconnu » est une valeur explicite (listes fermées oui/non/inconnu,
  raccordements possibles/non/inconnu…), jamais un vide ambigu ;
- source et date par bloc urbanistique : l'outil consigne, il ne conclut
  pas. Aucune conclusion juridique (« constructible », droits…) n'est
  produite : les champs portent la mention « à confirmer auprès de la
  commune / du notaire » côté interface ;
- documents en registre seul : type, référence, lieu de conservation,
  dates. Aucun fichier n'est hébergé ;
- actif net historisé : instantanés datés (biens + comptes − emprunts),
  formule et entrées explicables, jamais écrasés silencieusement.

Le schéma est une migration douce (``ensure_column`` + tables nouvelles) :
aucune donnée existante n'est modifiée, les quotes-parts absentes restent
« non précisées » plutôt qu'inventées à parts égales.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date

import geo

# ---------------------------------------------------------------------------
# Listes fermées
# ---------------------------------------------------------------------------

RIGHT_TYPES = ["Pleine propriété", "Usufruit", "Nue-propriété", "Indivision",
               "Superficie", "Emphytéose", "Autre", "Inconnu"]
ORIGINS = ["Achat", "Héritage/Succession", "Donation", "Construction", "Autre"]
VALUE_SOURCES = ["Estimation propre", "Statbel (indicatif)", "Expertise",
                 "Notaire", "Agent immobilier", "Prix d'achat indexé",
                 "Valeur de succession", "Autre", "Inconnue"]
TRISTATE = ["oui", "non", "inconnu"]
TRISTATE_LABELS = {"oui": "Oui", "non": "Non", "inconnu": "Inconnu"}
# Raccordements : liste fermée demandée (possibles / non / inconnu),
# précisée par l'état réel du raccordement.
CONNECTION_STATES = ["raccorde", "raccordable_rue", "raccordable_extension",
                     "non_raccordable", "inconnu", "non_applicable"]
CONNECTION_LABELS = {
    "raccorde": "Raccordé",
    "raccordable_rue": "Raccordable à rue",
    "raccordable_extension": "Raccordable avec extension",
    "non_raccordable": "Non raccordable",
    "inconnu": "Inconnu",
    "non_applicable": "Non applicable",
}
CONNECTION_KINDS = {
    "eau": "Eau de distribution",
    "egouttage": "Égouttage / assainissement",
    "electricite": "Électricité",
    "gaz": "Gaz naturel",
    "telecom": "Télécom / fibre",
    "voirie": "Accès voirie",
}
SEWER_KINDS = ["Égout public", "Fosse septique", "Micro-station",
               "Zone d'assainissement collectif", "Zone d'assainissement autonome",
               "Inconnu"]
ZONE_KINDS = ["Habitat", "Habitat à caractère rural", "Agricole", "Forestière",
              "Espaces verts", "Loisirs", "Services publics", "Zone de réservation",
              "Autre", "Inconnue"]
FLOOD_LEVELS = ["aucun", "faible", "moyen", "eleve", "inconnu"]
FLOOD_LABELS = {"aucun": "Hors zone inondable (consigné)", "faible": "Aléa faible",
                "moyen": "Aléa moyen", "eleve": "Aléa élevé", "inconnu": "Inconnu"}
CADASTRAL_NATURES = ["Terrain à bâtir", "Terre", "Pré / prairie", "Bois",
                     "Jardin", "Bâti", "Autre", "Inconnue"]
HEATING_TYPES = ["Chaudière gaz", "Chaudière mazout", "Pompe à chaleur",
                 "Électrique", "Poêle bois/pellets", "Collectif (copropriété)",
                 "Autre", "Inconnu"]
ROOF_MATERIALS = ["Tuiles", "Ardoises", "Zinc", "Toit plat (membrane)",
                  "Autre", "Inconnu"]
ELECTRICAL_STATES = ["Conforme", "Non conforme", "Inconnu"]
DOCUMENT_TYPES = ["Acte d'achat", "Acte de succession/donation", "Titre de propriété",
                  "Plan de géomètre / bornage", "Plan parcellaire cadastral",
                  "Certificat d'urbanisme", "Permis d'urbanisme",
                  "Avis commune / fonctionnaire délégué", "Certificat PEB",
                  "Certificat électrique", "Contrôle cuve mazout",
                  "Bail signé", "État des lieux", "Acte de base / règlement de copropriété",
                  "Procès-verbal d'assemblée générale", "Facture de travaux / garantie",
                  "Estimation / expertise", "Servitude (acte)", "Bail à ferme",
                  "Assurance du bien", "Autre"]
SERVITUDE_KINDS = ["Passage", "Vue / jour", "Écoulement des eaux", "Canalisation",
                   "Plantation / distance", "Autre", "Inconnue"]
WORK_KINDS = ["Toiture", "Isolation", "Châssis", "Chauffage", "Électricité",
              "Plomberie / sanitaire", "Extension / annexe", "Rénovation générale",
              "Autre"]

DISCLAIMER = ("Données consignées par le foyer, avec source et date quand elles "
              "sont connues. GestiMénage ne conclut ni sur la constructibilité, "
              "ni sur les droits : à confirmer auprès de la commune, du "
              "Géoportail et du notaire.")

# Colonnes ajoutées à ``properties`` (socle + déclinaisons maison/appartement).
PROPERTY_EXTRA_COLUMNS = {
    # Adresse structurée + géolocalisation sourcée.
    "street": "TEXT NOT NULL DEFAULT ''",
    "house_number": "TEXT NOT NULL DEFAULT ''",
    "postal_code": "TEXT NOT NULL DEFAULT ''",
    "locality": "TEXT NOT NULL DEFAULT ''",
    "country": "TEXT NOT NULL DEFAULT 'Belgique'",
    "geo_source": "TEXT NOT NULL DEFAULT ''",
    "geo_precision": "TEXT NOT NULL DEFAULT ''",
    "geo_checked_at": "TEXT NOT NULL DEFAULT ''",
    "geo_provider": "TEXT NOT NULL DEFAULT ''",
    # Origine et valeurs sourcées/datées.
    "origin_date": "TEXT NOT NULL DEFAULT ''",
    "succession_value": "REAL",
    "current_value_date": "TEXT NOT NULL DEFAULT ''",
    "current_value_source": "TEXT NOT NULL DEFAULT ''",
    # Revenu cadastral daté.
    "cadastral_notified_at": "TEXT NOT NULL DEFAULT ''",
    "cadastral_indexed": "TEXT NOT NULL DEFAULT 'inconnu'",
    # Technique maison/appartement.
    "construction_year": "INTEGER",
    "peb_value_kwh": "REAL",
    "peb_date": "TEXT NOT NULL DEFAULT ''",
    "peb_expiry": "TEXT NOT NULL DEFAULT ''",
    "peb_certifier": "TEXT NOT NULL DEFAULT ''",
    "heating_type": "TEXT NOT NULL DEFAULT ''",
    "heating_year": "INTEGER",
    "roof_year": "INTEGER",
    "roof_material": "TEXT NOT NULL DEFAULT ''",
    "electrical_date": "TEXT NOT NULL DEFAULT ''",
    "electrical_expiry": "TEXT NOT NULL DEFAULT ''",
    "electrical_state": "TEXT NOT NULL DEFAULT ''",
    "oil_tank_check_date": "TEXT NOT NULL DEFAULT ''",
    "oil_tank_expiry": "TEXT NOT NULL DEFAULT ''",
    # Copropriété (appartement / immeuble).
    "copro_name": "TEXT NOT NULL DEFAULT ''",
    "copro_shares_num": "REAL",
    "copro_shares_den": "REAL",
    "copro_lots": "TEXT NOT NULL DEFAULT ''",
    "syndic_name": "TEXT NOT NULL DEFAULT ''",
    "syndic_contact": "TEXT NOT NULL DEFAULT ''",
    "syndic_email": "TEXT NOT NULL DEFAULT ''",
    "syndic_phone": "TEXT NOT NULL DEFAULT ''",
    "syndic_contract_end": "TEXT NOT NULL DEFAULT ''",
    "copro_reserve_fund": "REAL",
    "copro_working_fund": "REAL",
    "copro_monthly_provision": "REAL",
    "copro_last_ag_date": "TEXT NOT NULL DEFAULT ''",
    "copro_planned_works": "TEXT NOT NULL DEFAULT ''",
    "copro_notes": "TEXT NOT NULL DEFAULT ''",
    # Détail structuré validé : cadastre, urbanisme, zones, raccordements,
    # actes/servitudes/bail à ferme, travaux, propriétaires externes.
    "detail_json": "TEXT NOT NULL DEFAULT ''",
}
OWNER_EXTRA_COLUMNS = {
    "share_pct": "REAL",
    "right_type": "TEXT NOT NULL DEFAULT ''",
}


def _ensure_column(db: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
    if columns and column not in columns:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_schema(db: sqlite3.Connection) -> None:
    """Migration douce Lot 3 : colonnes + tables nouvelles, rien d'écrasé."""
    for column, definition in PROPERTY_EXTRA_COLUMNS.items():
        _ensure_column(db, "properties", column, definition)
    for column, definition in OWNER_EXTRA_COLUMNS.items():
        _ensure_column(db, "property_owners", column, definition)
    # Adresse du membre et lieu du projet (composant adresse réutilisable).
    _ensure_column(db, "members", "address", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(db, "household_projects", "address", "TEXT NOT NULL DEFAULT ''")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS property_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
            doc_type TEXT NOT NULL DEFAULT 'Autre',
            title TEXT NOT NULL DEFAULT '',
            reference TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            doc_date TEXT NOT NULL DEFAULT '',
            expiry_date TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            informed_person TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_property_documents_property
            ON property_documents(property_id, doc_type);
        CREATE TABLE IF NOT EXISTS property_valuations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
            value REAL NOT NULL DEFAULT 0,
            value_date TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS ix_property_valuations_property
            ON property_valuations(property_id, value_date);
        CREATE TABLE IF NOT EXISTS net_worth_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            snapshot_date TEXT NOT NULL,
            properties_value REAL NOT NULL DEFAULT 0,
            accounts_value REAL NOT NULL DEFAULT 0,
            loans_remaining REAL NOT NULL DEFAULT 0,
            net_worth REAL NOT NULL DEFAULT 0,
            detail_json TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(snapshot_date)
        );
        CREATE TABLE IF NOT EXISTS geo_locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_type TEXT NOT NULL,
            entity_id INTEGER NOT NULL,
            label TEXT NOT NULL DEFAULT '',
            street TEXT NOT NULL DEFAULT '',
            house_number TEXT NOT NULL DEFAULT '',
            postal_code TEXT NOT NULL DEFAULT '',
            locality TEXT NOT NULL DEFAULT '',
            country TEXT NOT NULL DEFAULT 'Belgique',
            latitude REAL,
            longitude REAL,
            geo_source TEXT NOT NULL DEFAULT '',
            geo_precision TEXT NOT NULL DEFAULT '',
            geo_checked_at TEXT NOT NULL DEFAULT '',
            geo_provider TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(entity_type, entity_id)
        );
        CREATE INDEX IF NOT EXISTS ix_geo_locations_entity
            ON geo_locations(entity_type, entity_id);
    """)


# ---------------------------------------------------------------------------
# Validation des payloads
# ---------------------------------------------------------------------------

def _text(value, limit=200):
    return str(value or "").strip()[:limit]


def _number(value, label, maximum=100_000_000, allow_zero=True):
    if value in (None, ""):
        return None
    try:
        number = round(float(str(value).replace(",", ".")), 2)
    except (TypeError, ValueError):
        raise ValueError(f"{label} doit être un nombre.")
    if number < 0 or (number == 0 and not allow_zero) or number > maximum:
        raise ValueError(f"{label} est hors limites.")
    return number


def _year(value, label):
    if value in (None, ""):
        return None
    try:
        year = int(float(value))
    except (TypeError, ValueError):
        raise ValueError(f"{label} doit être une année valide.")
    if year < 1500 or year > date.today().year + 5:
        raise ValueError(f"{label} doit être comprise entre 1500 et {date.today().year + 5}.")
    return year


def _iso_date(value, label):
    text = _text(value, 10)
    if not text:
        return ""
    try:
        date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{label} n'est pas une date valide.")
    return text


def _choice(value, choices, label, default=""):
    text = _text(value, 80) or default
    if text and text not in choices:
        raise ValueError(f"Choisissez une valeur valide pour {label}.")
    return text


def _tristate(value, label):
    text = _text(value, 20).lower() or "inconnu"
    if text not in TRISTATE:
        raise ValueError(f"{label} : oui, non ou inconnu.")
    return text


def parse_owners(data: dict) -> list[dict]:
    """Propriétaires membres avec quote-part % et nature du droit.

    Rétrocompatible : ``member_ids`` simple reste accepté (quote-part non
    précisée). La somme des quotes-parts connues est contrôlée à
    l'affichage (avertissement), jamais bloquante : une indivision
    partielle ou un usufruit ne totalisent pas forcément 100 %.
    """
    raw = data.get("owners")
    owners: list[dict] = []
    if isinstance(raw, list) and raw:
        for item in raw:
            if not isinstance(item, dict):
                raise ValueError("Les propriétaires ne sont pas valides.")
            try:
                member_id = int(item.get("member_id") or item.get("id"))
            except (TypeError, ValueError):
                raise ValueError("Les propriétaires ne sont pas valides.")
            share = _number(item.get("share_pct"), "La quote-part (%)", maximum=100)
            right = _choice(item.get("right_type"), RIGHT_TYPES, "la nature du droit")
            if member_id not in [o["member_id"] for o in owners]:
                owners.append({"member_id": member_id, "share_pct": share,
                               "right_type": right})
        if owners:
            return owners
    raw_ids = data.get("member_ids")
    if raw_ids in (None, ""):
        raw_ids = data.get("member_id")
    if isinstance(raw_ids, (int, float, str)):
        raw_ids = [raw_ids]
    if not isinstance(raw_ids, (list, tuple)):
        raw_ids = []
    for raw_id in raw_ids:
        if raw_id in (None, "", "common"):
            continue
        try:
            member_id = int(raw_id)
        except (TypeError, ValueError):
            raise ValueError("Les membres propriétaires ne sont pas valides.")
        if member_id not in [o["member_id"] for o in owners]:
            owners.append({"member_id": member_id, "share_pct": None, "right_type": ""})
    if not owners:
        raise ValueError("Choisissez au moins un membre propriétaire du bien.")
    return owners


def owners_share_summary(owners: list[dict], external: list[dict] | None = None) -> dict:
    known = [o for o in owners if o.get("share_pct") is not None]
    known += [o for o in (external or []) if o.get("share_pct") is not None]
    total_known = round(sum(float(o["share_pct"]) for o in known), 2)
    total_people = len(owners) + len(external or [])
    complete = len(known) == total_people and total_people > 0
    warning = ""
    if complete and abs(total_known - 100) > 0.01:
        warning = (f"Les quotes-parts totalisent {total_known:g} % au lieu de 100 % "
                   "(indivision partielle, usufruit… ou saisie à vérifier).")
    elif known and not complete:
        warning = "Quotes-parts partiellement précisées."
    return {"total_known_pct": total_known, "complete": complete, "warning": warning}


def _validate_zones(raw, total_m2) -> list[dict]:
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise ValueError("Les zones du plan de secteur ne sont pas valides.")
    zones = []
    for item in raw[:12]:
        if not isinstance(item, dict):
            raise ValueError("Les zones du plan de secteur ne sont pas valides.")
        kind = _choice(item.get("kind"), ZONE_KINDS, "la zone du plan de secteur",
                       default="Inconnue")
        area = _number(item.get("area_m2"), "La surface de zone (m²)", maximum=5_000_000)
        pct = _number(item.get("pct"), "La part de zone (%)", maximum=100)
        # % et m² se déduisent l'un de l'autre quand la surface totale est
        # connue : les deux lectures restent affichées et traçables.
        if total_m2:
            if area is not None and pct is None:
                pct = round(area / total_m2 * 100, 2)
            elif pct is not None and area is None:
                area = round(total_m2 * pct / 100, 2)
        if kind == "Inconnue" and area is None and pct is None and not _text(item.get("note")):
            continue
        zones.append({"kind": kind, "area_m2": area, "pct": pct,
                      "note": _text(item.get("note"), 300)})
    return zones


def _validate_connections(raw) -> dict:
    connections = {}
    raw = raw if isinstance(raw, dict) else {}
    for kind in CONNECTION_KINDS:
        item = raw.get(kind) if isinstance(raw.get(kind), dict) else {}
        state = _text(item.get("state"), 30) or "inconnu"
        if state not in CONNECTION_STATES:
            raise ValueError(
                f"Raccordement {CONNECTION_KINDS[kind]} : choisissez un état "
                "dans la liste (raccordé, raccordable, non raccordable, inconnu…).")
        connections[kind] = {
            "state": state,
            "distance_m": _number(item.get("distance_m"), "La distance au réseau (m)",
                                  maximum=1_000_000),
            "operator": _text(item.get("operator"), 120),
            "estimated_cost": _number(item.get("estimated_cost"),
                                      "Le coût estimé de raccordement", maximum=10_000_000),
            "sewer_kind": _choice(item.get("sewer_kind"), SEWER_KINDS,
                                  "le type d'assainissement") if kind == "egouttage" else "",
            "note": _text(item.get("note"), 300),
        }
    return connections


def _validate_list(raw, fields, label, limit=20):
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise ValueError(f"{label} n'est pas valide.")
    items = []
    for item in raw[:limit]:
        if not isinstance(item, dict):
            raise ValueError(f"{label} n'est pas valide.")
        cleaned = {}
        for key, (kind, arg) in fields.items():
            if kind == "text":
                cleaned[key] = _text(item.get(key), arg)
            elif kind == "choice":
                cleaned[key] = _choice(item.get(key), arg, label)
            elif kind == "tristate":
                cleaned[key] = _tristate(item.get(key), label)
            elif kind == "date":
                cleaned[key] = _iso_date(item.get(key), label)
            elif kind == "number":
                cleaned[key] = _number(item.get(key), label, maximum=arg)
            elif kind == "year":
                cleaned[key] = _year(item.get(key), label)
        if any(v not in (None, "", "inconnu") for v in cleaned.values()):
            items.append(cleaned)
    return items


def validate_detail(data: dict, property_type: str, total_m2=None) -> dict:
    """Volet détaillé : cadastre, urbanisme, terrain, actes, travaux.

    Chaque bloc porte source + date de vérification. Aucun champ ne
    produit de conclusion : ce sont des faits consignés.
    """
    raw = data.get("detail")
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except ValueError:
            raise ValueError("Le détail du bien n'est pas valide.")
    raw = raw if isinstance(raw, dict) else {}

    def block(name):
        value = raw.get(name)
        return value if isinstance(value, dict) else {}

    cad = block("cadastre")
    capakey = _text(cad.get("capakey"), 40).upper()
    if capakey and not re.fullmatch(r"[0-9A-Z/_.\- ]{4,40}", capakey):
        raise ValueError("La CAPAKey contient des caractères inattendus.")
    cadastre = {
        "division": _text(cad.get("division"), 80),
        "section": _text(cad.get("section"), 10).upper(),
        "parcel_number": _text(cad.get("parcel_number"), 30),
        "exponent": _text(cad.get("exponent"), 20),
        "capakey": capakey,
        "cadastral_area_m2": _number(cad.get("cadastral_area_m2"),
                                     "La contenance cadastrale (m²)", maximum=5_000_000),
        "nature": _choice(cad.get("nature"), CADASTRAL_NATURES, "la nature cadastrale"),
        "surveyor": _text(cad.get("surveyor"), 120),
        "survey_date": _iso_date(cad.get("survey_date"), "La date de bornage"),
        "division_project": _tristate(cad.get("division_project"),
                                      "Division envisagée ou réalisée"),
        "source": _text(cad.get("source"), 160),
        "checked_at": _iso_date(cad.get("checked_at"), "La date de vérification cadastre"),
        "note": _text(cad.get("note"), 500),
    }

    urb = block("urbanisme")
    flood = _text(urb.get("flood_level"), 20) or "inconnu"
    if flood not in FLOOD_LEVELS:
        raise ValueError("Zone inondable : aucun, faible, moyen, élevé ou inconnu.")
    urbanisme = {
        "zones": _validate_zones(urb.get("zones"), total_m2),
        "flood_level": flood,
        "flood_source": _text(urb.get("flood_source"), 160),
        "flood_checked_at": _iso_date(urb.get("flood_checked_at"),
                                      "La date de vérification inondation"),
        "landscape_interest": _tristate(urb.get("landscape_interest"),
                                        "Périmètre d'intérêt paysager/culturel"),
        "reservation_zone": _tristate(urb.get("reservation_zone"), "Zone de réservation"),
        "redevelopment_site": _tristate(urb.get("redevelopment_site"), "Site à réaménager"),
        "natura2000": _tristate(urb.get("natura2000"), "Natura 2000"),
        "water_protection": _tristate(urb.get("water_protection"),
                                      "Zone de protection de captage"),
        "classified_nearby": _tristate(urb.get("classified_nearby"),
                                       "Site classé ou à proximité"),
        "preemption_right": _tristate(urb.get("preemption_right"), "Droit de préemption"),
        "polluted_soil": _tristate(urb.get("polluted_soil"), "Sol pollué ou suspecté"),
        "remarkable_trees": _tristate(urb.get("remarkable_trees"), "Arbres remarquables"),
        "power_line": _text(urb.get("power_line"), 200),
        "communal_rules": _text(urb.get("communal_rules"), 1000),
        "communal_scheme": _text(urb.get("communal_scheme"), 300),
        "permit_number": _text(urb.get("permit_number"), 80),
        "permit_date": _iso_date(urb.get("permit_date"), "La date du permis"),
        "permit_object": _text(urb.get("permit_object"), 300),
        "permit_expiry": _iso_date(urb.get("permit_expiry"), "La péremption du permis"),
        "certificate_kind": _choice(urb.get("certificate_kind"),
                                    ["Certificat d'urbanisme n°1",
                                     "Certificat d'urbanisme n°2", "Aucun", "Inconnu"],
                                    "le certificat d'urbanisme"),
        "certificate_date": _iso_date(urb.get("certificate_date"),
                                      "La date du certificat d'urbanisme"),
        "certificate_summary": _text(urb.get("certificate_summary"), 600),
        "official_opinion": _text(urb.get("official_opinion"), 600),
        "official_opinion_date": _iso_date(urb.get("official_opinion_date"),
                                           "La date de l'avis officiel"),
        "source": _text(urb.get("source"), 160),
        "checked_at": _iso_date(urb.get("checked_at"),
                                "La date de vérification urbanisme"),
        "note": _text(urb.get("note"), 500),
    }

    ter = block("terrain")
    buildable_area = _number(ter.get("buildable_area_m2"),
                             "La surface constructible estimée (m²)", maximum=5_000_000)
    buildable_pct = _number(ter.get("buildable_pct"),
                            "La part constructible estimée (%)", maximum=100)
    if total_m2:
        if buildable_area is not None and buildable_pct is None:
            buildable_pct = round(buildable_area / total_m2 * 100, 2)
        elif buildable_pct is not None and buildable_area is None:
            buildable_area = round(total_m2 * buildable_pct / 100, 2)
    green_area = _number(ter.get("green_area_m2"),
                         "La surface verte/agricole restante (m²)", maximum=5_000_000)
    green_pct = _number(ter.get("green_pct"), "La part verte/agricole (%)", maximum=100)
    if total_m2:
        if green_area is not None and green_pct is None:
            green_pct = round(green_area / total_m2 * 100, 2)
        elif green_pct is not None and green_area is None:
            green_area = round(total_m2 * green_pct / 100, 2)
    dwellings = ter.get("dwellings_possible")
    if dwellings in (None, "", "inconnu"):
        dwellings = "inconnu"
    else:
        try:
            dwellings = int(float(dwellings))
        except (TypeError, ValueError):
            raise ValueError("Le nombre de logements envisageables doit être un nombre ou « inconnu ».")
        if dwellings < 0 or dwellings > 100:
            raise ValueError("Le nombre de logements envisageables est hors limites.")
    terrain = {
        "buildable_area_m2": buildable_area,
        "buildable_pct": buildable_pct,
        "reserved_parcel": _text(ter.get("reserved_parcel"), 600),
        "reserved_depth_m": _number(ter.get("reserved_depth_m"),
                                    "La profondeur réservée à la construction (m)",
                                    maximum=100_000),
        "reserved_width_m": _number(ter.get("reserved_width_m"),
                                    "La largeur à rue réservée (m)", maximum=100_000),
        "green_area_m2": green_area,
        "green_pct": green_pct,
        "green_use": _text(ter.get("green_use"), 300),
        "dwellings_possible": dwellings,
        "division_possible": _tristate(ter.get("division_possible"), "Division possible"),
        "price_per_m2_buildable": _number(ter.get("price_per_m2_buildable"),
                                          "Le prix au m² constructible", maximum=1_000_000),
        "price_per_m2_green": _number(ter.get("price_per_m2_green"),
                                      "Le prix au m² vert/agricole", maximum=1_000_000),
        "value_source": _text(ter.get("value_source"), 160),
        "value_date": _iso_date(ter.get("value_date"), "La date de valorisation du terrain"),
        "source": _text(ter.get("source"), 160),
        "checked_at": _iso_date(ter.get("checked_at"), "La date de vérification terrain"),
        "note": _text(ter.get("note"), 500),
    }
    # Valorisation par partie (deux zones, pas un prix unique trompeur).
    terrain["value_buildable"] = (
        round(buildable_area * terrain["price_per_m2_buildable"], 2)
        if buildable_area is not None and terrain["price_per_m2_buildable"] is not None else None)
    terrain["value_green"] = (
        round(green_area * terrain["price_per_m2_green"], 2)
        if green_area is not None and terrain["price_per_m2_green"] is not None else None)

    act = block("actes")
    actes = {
        "deed_notary": _text(act.get("deed_notary"), 160),
        "deed_date": _iso_date(act.get("deed_date"), "La date de l'acte"),
        "deed_reference": _text(act.get("deed_reference"), 160),
        "servitudes": _validate_list(act.get("servitudes"), {
            "kind": ("choice", SERVITUDE_KINDS),
            "direction": ("choice", ["Active (au profit du bien)",
                                     "Passive (à charge du bien)", "Inconnue"]),
            "other_fund": ("text", 200),
            "deed_source": ("text", 200),
            "note": ("text", 300),
        }, "Les servitudes"),
        "indivision": _tristate(act.get("indivision"), "Indivision"),
        "indivision_note": _text(act.get("indivision_note"), 500),
        "mortgage": _tristate(act.get("mortgage"), "Hypothèque ou privilège"),
        "mortgage_note": _text(act.get("mortgage_note"), 300),
        "farm_lease": _tristate(act.get("farm_lease"), "Bail à ferme / occupation agricole"),
        "farm_lease_occupant": _text(act.get("farm_lease_occupant"), 160),
        "farm_lease_end": _iso_date(act.get("farm_lease_end"), "L'échéance du bail à ferme"),
        "land_rental": _text(act.get("land_rental"), 300),
        "source": _text(act.get("source"), 160),
        "checked_at": _iso_date(act.get("checked_at"), "La date de vérification des actes"),
        "note": _text(act.get("note"), 500),
    }

    detail = {
        "cadastre": cadastre,
        "urbanisme": urbanisme,
        "terrain": terrain,
        "raccordements": _validate_connections(raw.get("raccordements")),
        "actes": actes,
        "travaux": _validate_list(raw.get("travaux"), {
            "kind": ("choice", WORK_KINDS),
            "year": ("year", None),
            "company": ("text", 160),
            "amount": ("number", 10_000_000),
            "warranty_until": ("date", None),
            "note": ("text", 300),
        }, "Les travaux"),
        "external_owners": _validate_list(raw.get("external_owners"), {
            "name": ("text", 160),
            "share_pct": ("number", 100),
            "right_type": ("choice", RIGHT_TYPES),
            "note": ("text", 200),
        }, "Les coïndivisaires hors foyer"),
        "notes_by_section": {
            key: _text((raw.get("notes_by_section") or {}).get(key), 500)
            for key in ("socle", "cadastre", "urbanisme", "raccordements",
                        "actes", "technique", "copropriete")
        } if isinstance(raw.get("notes_by_section"), dict) else {},
        "disclaimer": DISCLAIMER,
    }
    return detail


def empty_detail() -> dict:
    return validate_detail({}, "", None)


def parse_detail(raw_json: str) -> dict:
    if not raw_json:
        return empty_detail()
    try:
        raw = json.loads(raw_json)
    except ValueError:
        return empty_detail()
    try:
        return validate_detail({"detail": raw}, "", None)
    except ValueError:
        return empty_detail()


def extra_fields(data: dict, property_type: str, total_m2=None) -> dict:
    """Colonnes Lot 3 du socle/déclinaisons, validées (listes fermées)."""
    structured = geo.normalize_structured({
        "street": data.get("street"), "house_number": data.get("house_number"),
        "postal_code": data.get("postal_code"), "locality": data.get("locality"),
        "country": data.get("country"),
    })
    if not structured["street"] and not structured["locality"] and data.get("address"):
        structured = geo.parse_free_address(str(data.get("address")))
    geo_fields = geo.validate_geo_fields(data)
    is_home = property_type in ("Maison", "Villa", "Appartement", "Immeuble")
    is_copro = property_type in ("Appartement", "Immeuble")
    fields = {
        "street": structured["street"],
        "house_number": structured["house_number"],
        "postal_code": structured["postal_code"],
        "locality": structured["locality"],
        "country": structured["country"],
        **geo_fields,
        "origin_date": _iso_date(data.get("origin_date"), "La date d'origine du bien"),
        "succession_value": _number(data.get("succession_value"),
                                    "La valeur de succession", maximum=100_000_000),
        "current_value_date": _iso_date(data.get("current_value_date"),
                                        "La date de la valeur actuelle"),
        "current_value_source": _choice(data.get("current_value_source"), VALUE_SOURCES,
                                        "la source de la valeur actuelle"),
        "cadastral_notified_at": _iso_date(data.get("cadastral_notified_at"),
                                           "La date de notification du revenu cadastral"),
        "cadastral_indexed": _tristate(data.get("cadastral_indexed"),
                                       "Revenu cadastral indexé"),
        "construction_year": _year(data.get("construction_year"),
                                   "L'année de construction") if is_home else None,
        "peb_value_kwh": _number(data.get("peb_value_kwh"),
                                 "La valeur PEB (kWh/m²/an)", maximum=2000) if is_home else None,
        "peb_date": _iso_date(data.get("peb_date"), "La date du certificat PEB") if is_home else "",
        "peb_expiry": _iso_date(data.get("peb_expiry"), "L'échéance du certificat PEB") if is_home else "",
        "peb_certifier": _text(data.get("peb_certifier"), 160) if is_home else "",
        "heating_type": _choice(data.get("heating_type"), HEATING_TYPES,
                                "le type de chauffage") if is_home else "",
        "heating_year": _year(data.get("heating_year"),
                              "L'année du chauffage / de la chaudière") if is_home else None,
        "roof_year": _year(data.get("roof_year"), "L'année de la toiture") if is_home else None,
        "roof_material": _choice(data.get("roof_material"), ROOF_MATERIALS,
                                 "le matériau de toiture") if is_home else "",
        "electrical_date": _iso_date(data.get("electrical_date"),
                                     "La date du certificat électrique") if is_home else "",
        "electrical_expiry": _iso_date(data.get("electrical_expiry"),
                                       "L'échéance du certificat électrique") if is_home else "",
        "electrical_state": _choice(data.get("electrical_state"), ELECTRICAL_STATES,
                                    "la conformité électrique") if is_home else "",
        "oil_tank_check_date": _iso_date(data.get("oil_tank_check_date"),
                                         "La date de contrôle de la cuve à mazout") if is_home else "",
        "oil_tank_expiry": _iso_date(data.get("oil_tank_expiry"),
                                     "L'échéance du contrôle de la cuve") if is_home else "",
        "copro_name": _text(data.get("copro_name"), 160) if is_copro else "",
        "copro_shares_num": _number(data.get("copro_shares_num"),
                                    "Les quotes-parts de copropriété (numérateur)",
                                    maximum=10_000_000) if is_copro else None,
        "copro_shares_den": _number(data.get("copro_shares_den"),
                                    "Les quotes-parts de copropriété (dénominateur)",
                                    maximum=10_000_000, allow_zero=False) if is_copro else None,
        "copro_lots": _text(data.get("copro_lots"), 300) if is_copro else "",
        "syndic_name": _text(data.get("syndic_name"), 160) if is_copro else "",
        "syndic_contact": _text(data.get("syndic_contact"), 160) if is_copro else "",
        "syndic_email": _text(data.get("syndic_email"), 160) if is_copro else "",
        "syndic_phone": _text(data.get("syndic_phone"), 60) if is_copro else "",
        "syndic_contract_end": _iso_date(data.get("syndic_contract_end"),
                                         "La fin du contrat du syndic") if is_copro else "",
        "copro_reserve_fund": _number(data.get("copro_reserve_fund"),
                                      "Le fonds de réserve", maximum=100_000_000) if is_copro else None,
        "copro_working_fund": _number(data.get("copro_working_fund"),
                                      "Le fonds de roulement", maximum=100_000_000) if is_copro else None,
        "copro_monthly_provision": _number(data.get("copro_monthly_provision"),
                                           "La provision mensuelle de charges",
                                           maximum=1_000_000) if is_copro else None,
        "copro_last_ag_date": _iso_date(data.get("copro_last_ag_date"),
                                        "La date de la dernière assemblée générale") if is_copro else "",
        "copro_planned_works": _text(data.get("copro_planned_works"), 600) if is_copro else "",
        "copro_notes": _text(data.get("copro_notes"), 600) if is_copro else "",
    }
    if fields["syndic_email"] and not re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+", fields["syndic_email"]):
        raise ValueError("L'adresse e-mail du syndic n'est pas valide.")
    detail = validate_detail(data, property_type, total_m2)
    fields["detail_json"] = json.dumps(detail, ensure_ascii=False)
    fields["_detail"] = detail
    fields["_structured_address"] = structured
    return fields


# ---------------------------------------------------------------------------
# Score de complétude + explicabilité
# ---------------------------------------------------------------------------

def completeness(item: dict) -> dict:
    """Fiche complétée à x % — manquent : … (sobre, jamais bloquant).

    « Inconnu » explicite compte comme une réponse consignée (on a cherché),
    pas comme un trou : c'est la distinction centrale de l'audit §5.1.
    """
    detail = item.get("detail") or parse_detail(item.get("detail_json") or "")
    ptype = item.get("property_type") or ""
    checks: list[tuple[str, bool]] = []

    def add(label, ok):
        checks.append((label, bool(ok)))

    add("adresse structurée", item.get("street") or item.get("address"))
    add("géolocalisation sourcée", item.get("latitude") is not None and item.get("geo_source"))
    owners = item.get("owners") or []
    add("quotes-parts de propriété",
        owners and all(o.get("share_pct") is not None for o in owners))
    add("valeur actuelle datée et sourcée",
        item.get("current_value") and item.get("current_value_date")
        and item.get("current_value_source"))
    add("revenu cadastral", item.get("cadastral_income") is not None)
    cad = detail["cadastre"]
    add("parcelle cadastrale (division/section/numéro ou CAPAKey)",
        cad["capakey"] or (cad["section"] and cad["parcel_number"]))
    add("acte consigné (notaire/date ou document)",
        detail["actes"]["deed_notary"] or detail["actes"]["deed_date"]
        or (item.get("documents_count") or 0) > 0)
    add("bail à ferme tranché (oui/non/inconnu consigné avec source)",
        detail["actes"]["farm_lease"] in ("oui", "non")
        or detail["actes"]["checked_at"])
    if ptype == "Terrain":
        urb, ter = detail["urbanisme"], detail["terrain"]
        add("plan de secteur (zones en % et m²)", bool(urb["zones"]))
        add("part constructible estimée (% et m²)",
            ter["buildable_pct"] is not None and ter["buildable_area_m2"] is not None)
        add("parcelle exacte réservée à la construction", ter["reserved_parcel"])
        add("surface verte/agricole restante", ter["green_area_m2"] is not None)
        add("zone inondable vérifiée (source et date)",
            urb["flood_level"] != "inconnu" or urb["flood_checked_at"])
        add("règles communales consignées", urb["communal_rules"] or urb["checked_at"])
        connections = detail["raccordements"]
        add("raccordements tranchés (possibles/non/inconnu)",
            all(c["state"] != "inconnu" for c in connections.values())
            or any(c["state"] != "inconnu" for c in connections.values()))
    if ptype in ("Maison", "Villa", "Appartement", "Immeuble"):
        add("PEB daté", item.get("peb") and item.get("peb_date"))
        add("chauffage (type et année)", item.get("heating_type")
            and item.get("heating_type") != "Inconnu" and item.get("heating_year"))
        add("toiture datée", item.get("roof_year"))
        add("certificat électrique", item.get("electrical_date")
            or item.get("electrical_state"))
    if ptype in ("Appartement", "Immeuble"):
        add("quotes-parts de copropriété (millièmes)",
            item.get("copro_shares_num") is not None and item.get("copro_shares_den"))
        add("syndic identifié", item.get("syndic_name"))
        add("fonds de réserve / provision de charges",
            item.get("copro_reserve_fund") is not None
            or item.get("copro_monthly_provision") is not None)
    if item.get("occupancy") == "En location":
        add("bail au registre documents ou locataire consigné",
            bool(item.get("current_tenant")) or (item.get("documents_count") or 0) > 0)
    done = [label for label, ok in checks if ok]
    missing = [label for label, ok in checks if not ok]
    pct = round(len(done) / len(checks) * 100) if checks else 100
    return {
        "pct": pct, "done": done, "missing": missing,
        "label": f"Fiche complétée à {pct} %"
                 + (f" — manquent : {', '.join(missing[:4])}" if missing else " — fiche complète"),
        "formula": f"{len(done)} éléments consignés sur {len(checks)} attendus pour un bien de type {ptype or '—'}",
        "note": "« Inconnu » explicite avec source/date compte comme consigné ; un vide, non.",
    }


def explain_value(item: dict) -> dict:
    """D'où vient la valeur du bien : entrées, source, date, limites."""
    detail = item.get("detail") or parse_detail(item.get("detail_json") or "")
    ter = detail["terrain"]
    parts = []
    if ter.get("value_buildable") is not None:
        parts.append({
            "label": "Partie constructible estimée",
            "formula": f"{ter['buildable_area_m2']:g} m² × {ter['price_per_m2_buildable']:g} €/m²",
            "amount": ter["value_buildable"]})
    if ter.get("value_green") is not None:
        parts.append({
            "label": "Partie verte/agricole estimée",
            "formula": f"{ter['green_area_m2']:g} m² × {ter['price_per_m2_green']:g} €/m²",
            "amount": ter["value_green"]})
    return {
        "current_value": item.get("current_value"),
        "current_value_date": item.get("current_value_date") or "",
        "current_value_source": item.get("current_value_source") or "non précisée",
        "purchase_value": item.get("purchase_value"),
        "purchase_year": item.get("purchase_year"),
        "origin": item.get("origin") or "",
        "succession_value": item.get("succession_value"),
        "terrain_parts": parts,
        "terrain_value_source": ter.get("value_source") or "",
        "terrain_value_date": ter.get("value_date") or "",
        "market_estimate": (item.get("market") or {}).get("estimate_value"),
        "limits": DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Registre documents, valorisations, actif net
# ---------------------------------------------------------------------------

def document_payload(data: dict) -> dict:
    doc_type = _choice(data.get("doc_type"), DOCUMENT_TYPES, "le type de document",
                       default="Autre")
    title = _text(data.get("title"), 200)
    if not title and not _text(data.get("reference"), 160):
        raise ValueError("Indiquez au moins un intitulé ou une référence du document.")
    return {
        "doc_type": doc_type,
        "title": title,
        "reference": _text(data.get("reference"), 160),
        "location": _text(data.get("location"), 240),
        "doc_date": _iso_date(data.get("doc_date"), "La date du document"),
        "expiry_date": _iso_date(data.get("expiry_date"), "L'échéance du document"),
        "summary": _text(data.get("summary"), 400),
        "informed_person": _text(data.get("informed_person"), 160),
    }


def valuation_payload(data: dict) -> dict:
    value = _number(data.get("value"), "La valeur estimée", maximum=100_000_000)
    if value is None:
        raise ValueError("Indiquez la valeur estimée.")
    return {
        "value": value,
        "value_date": _iso_date(data.get("value_date"), "La date de valorisation")
                      or date.today().isoformat(),
        "source": _choice(data.get("source"), VALUE_SOURCES, "la source de valorisation"),
        "note": _text(data.get("note"), 400),
    }


def net_worth(db: sqlite3.Connection, loans_remaining: float,
              loans_detail: list[dict] | None = None) -> dict:
    """Actif net du foyer : biens + comptes − capital restant dû.

    Chaque entrée est listée (explicabilité) ; les valeurs de biens sans
    date/source sont signalées, pas masquées. Les droits pension/assurance
    ne sont pas consolidés ici (ils vivent dans leurs plugins) : la limite
    est dite, pas devinée.
    """
    properties = [dict(row) for row in db.execute(
        "SELECT id, name, property_type, current_value, current_value_date, "
        "current_value_source FROM properties WHERE active=1 ORDER BY name")]
    accounts = [dict(row) for row in db.execute(
        "SELECT id, name, account_type, balance, status FROM savings_accounts "
        "WHERE active=1 ORDER BY name")]
    properties_value = round(sum(float(p["current_value"] or 0) for p in properties), 2)
    accounts_value = round(sum(float(a["balance"] or 0) for a in accounts), 2)
    loans_remaining = round(float(loans_remaining or 0), 2)
    return {
        "date": date.today().isoformat(),
        "properties_value": properties_value,
        "accounts_value": accounts_value,
        "loans_remaining": loans_remaining,
        "net_worth": round(properties_value + accounts_value - loans_remaining, 2),
        "formula": "valeur actuelle des biens + soldes des comptes actifs "
                   "− capital restant dû des emprunts",
        "properties": properties,
        "accounts": accounts,
        "loans": loans_detail or [],
        "undated_properties": [p["name"] for p in properties
                               if not p["current_value_date"]],
        "limits": ("Hors droits pension complémentaire et assurance-vie "
                   "(suivis dans leurs plugins), hors mobilier. Valeurs de "
                   "biens telles que consignées, avec leur date et source."),
    }


def geo_location_payload(data: dict) -> dict:
    entity_type = _text(data.get("entity_type"), 40)
    if not re.fullmatch(r"[a-z_]{2,40}", entity_type):
        raise ValueError("Type d'entité de localisation invalide.")
    try:
        entity_id = int(data.get("entity_id"))
    except (TypeError, ValueError):
        raise ValueError("Entité de localisation invalide.")
    structured = geo.normalize_structured(data.get("address") if isinstance(
        data.get("address"), dict) else data)
    fields = geo.validate_geo_fields(data)
    return {
        "entity_type": entity_type, "entity_id": entity_id,
        "label": _text(data.get("label") or structured["label"], 300),
        **{key: structured[key] for key in
           ("street", "house_number", "postal_code", "locality", "country")},
        **fields,
        "itinerary_url": geo.itinerary_url(fields["latitude"], fields["longitude"],
                                           structured["label"]),
    }
