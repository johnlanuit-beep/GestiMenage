"""Véhicule, Maison, Énergie : le quotidien du foyer (Lot 5, audit §3.6/§9).

Trois plugins intégrés au shell, chacun activable par foyer et
désactivé par défaut, partageant ce noyau :

- **Véhicule** : fiches véhicules (assurance, contrôle technique,
  prochain entretien, pneus montés), entretiens et contrôles
  techniques datés au kilométrage, pleins de carburant ou recharges
  avec consommation de plein à plein explicable au clic, coût au
  kilomètre et coût annuel de roulement ;
- **Maison** : équipements et installations (chauffage, toiture,
  électroménager…), garanties et manuels (référence ou lien),
  entretiens récurrents (chaudière, ramonage, VMC et filtres,
  gouttières…) avec prochaine échéance ;
- **Énergie** : compteurs et contrats (électricité, gaz, eau,
  mazout, pellets), relevés d'index ou livraisons, consommation et
  coût estimé explicables au clic (différence d'index, jours,
  prix unitaire encodé, redevance fixe proratisée).

Général pour tous les foyers, jamais taillé pour un ménage
particulier. Aucun montant n'entre dans le budget : ce sont des
registres de suivi, les opérations du foyer restent la source des
flux (pas de double comptage). Les échéances alimentent le Pilotage
(familles « vehicule », « maison », « energie », adoption opt-in) ;
Milow répond en lecture seule avec sources quand le plugin concerné
est actif, et le dit sans inventer quand il ne l'est pas.

Répartition noyau / plugins, comme Foyer réel : la logique vit ici
(fichier racine, copié dans l'image Docker), chaque plugin porte son
écran intégré et ses routes. Désactivé, l'écran disparaît, les
données restent.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

MODULES = ("vehicule", "maison", "energie")

LABELS = {"vehicule": "Véhicule", "maison": "Maison", "energie": "Énergie"}

# ---------------------------------------------------------------------------
# Définitions des entités : champs, types, listes fermées.
# type : text, date, number, int, select, bool, textarea, parent
# ---------------------------------------------------------------------------

def _f(name, label, type_="text", **kw):
    field = {"name": name, "label": label, "type": type_}
    field.update(kw)
    return field


VEHICLE_KINDS = {"voiture": "Voiture", "moto": "Moto / scooter",
                 "velo_electrique": "Vélo électrique",
                 "camping_car": "Camping-car / van",
                 "remorque": "Remorque", "autre": "Autre véhicule"}
FUEL_TYPES = {"essence": "Essence", "diesel": "Diesel",
              "hybride": "Hybride", "electrique": "Électrique",
              "lpg": "LPG", "aucun": "Sans carburant", "autre": "Autre"}
TIRE_TYPES = {"ete": "Été", "hiver": "Hiver",
              "quatre_saisons": "4 saisons", "inconnu": "Non précisé"}
VEHICLE_SERVICE_KINDS = {
    "entretien": "Entretien / révision",
    "controle_technique": "Contrôle technique",
    "reparation": "Réparation", "pneus": "Pneus",
    "freins": "Freins", "batterie": "Batterie",
    "climatisation": "Climatisation", "autre": "Autre intervention"}
CT_RESULTS = {"": "—", "conforme": "Conforme",
              "remarques": "Conforme avec remarques",
              "refuse": "Refusé / à représenter"}

EQUIPMENT_CATEGORIES = {
    "chauffage": "Chauffage", "eau_chaude": "Eau chaude sanitaire",
    "toiture": "Toiture / isolation", "menuiseries": "Châssis / menuiseries",
    "electromenager": "Électroménager", "sanitaire": "Sanitaire / plomberie",
    "electricite": "Électricité", "ventilation": "Ventilation / VMC",
    "exterieur": "Extérieur / jardin", "securite": "Sécurité",
    "autre": "Autre équipement"}
EQUIPMENT_CONDITIONS = {"neuf": "Neuf", "bon": "Bon état",
                        "usage": "Usagé", "a_reparer": "À réparer",
                        "hors_service": "Hors service",
                        "inconnu": "Non précisé"}
HOME_SERVICE_KINDS = {
    "chaudiere": "Entretien chaudière", "ramonage": "Ramonage",
    "vmc": "VMC / filtres", "gouttieres": "Gouttières",
    "toiture": "Toiture", "fosse": "Fosse septique / assainissement",
    "adoucisseur": "Adoucisseur d'eau", "cuve_mazout": "Cuve à mazout",
    "controle": "Contrôle / certificat", "autre": "Autre entretien"}

ENERGY_TYPES = {"electricite": "Électricité", "gaz": "Gaz",
                "eau": "Eau", "mazout": "Mazout",
                "pellets": "Pellets / bois", "autre": "Autre énergie"}
# Types suivis par index de compteur (différence de relevés) ; les
# autres sont suivis par livraisons (quantité livrée, coût).
INDEX_TYPES = ("electricite", "gaz", "eau")
DEFAULT_UNITS = {"electricite": "kWh", "gaz": "m³", "eau": "m³",
                 "mazout": "L", "pellets": "kg", "autre": "unité"}

ENTITIES = {
    "vehicule": {
        "vehicules": {
            "table": "vehicule_vehicules", "label": "Véhicule",
            "plural": "Véhicules", "order": "label",
            "columns": ["label", "kind", "plate", "odometer_km",
                        "technical_inspection_until", "next_service_date"],
            "fields": [
                _f("label", "Nom du véhicule", required=True,
                   placeholder="Ex. Voiture familiale, moto de Thomas…"),
                _f("kind", "Type", "select", options=VEHICLE_KINDS,
                   default="voiture"),
                _f("brand", "Marque"), _f("model", "Modèle"),
                _f("plate", "Immatriculation"),
                _f("first_registration", "Première immatriculation", "date"),
                _f("purchase_date", "Date d'achat", "date"),
                _f("purchase_price", "Prix d'achat (€)", "number"),
                _f("current_value", "Valeur actuelle estimée (€)", "number"),
                _f("owner_name", "Conducteur / propriétaire habituel"),
                _f("fuel_type", "Carburant / énergie", "select",
                   options=FUEL_TYPES, default="essence"),
                _f("odometer_km", "Kilométrage relevé (km)", "int"),
                _f("odometer_date", "Date du relevé kilométrique", "date"),
                _f("insurance_company", "Assureur"),
                _f("insurance_policy_ref", "Référence de police"),
                _f("insurance_renewal_date", "Renouvellement assurance",
                   "date"),
                _f("insurance_annual_cost", "Prime annuelle (€)", "number"),
                _f("technical_inspection_until",
                   "Contrôle technique valable jusqu'au", "date"),
                _f("next_service_date", "Prochain entretien (date)", "date"),
                _f("next_service_km", "Prochain entretien (km)", "int"),
                _f("tires_current", "Pneus montés", "select",
                   options=TIRE_TYPES, default="inconnu"),
                _f("tires_since", "Pneus montés depuis", "date"),
                _f("tires_next_swap", "Prochaine permutation pneus", "date"),
                _f("notes", "Notes", "textarea", wide=True),
            ],
        },
        "entretiens": {
            "table": "vehicule_entretiens", "label": "Intervention",
            "plural": "Entretiens & contrôles", "order": "date DESC, id DESC",
            "columns": ["date", "vehicle_label", "kind", "label", "km",
                        "cost", "next_date"],
            "fields": [
                _f("vehicle_id", "Véhicule", "parent", entity="vehicules",
                   required=True),
                _f("kind", "Type d'intervention", "select",
                   options=VEHICLE_SERVICE_KINDS, default="entretien"),
                _f("label", "Intitulé", required=True,
                   placeholder="Ex. Révision 60 000 km, plaquettes avant…"),
                _f("date", "Date", "date", required=True),
                _f("km", "Kilométrage (km)", "int"),
                _f("cost", "Coût (€)", "number"),
                _f("provider", "Garage / prestataire"),
                _f("result", "Résultat (contrôle technique)", "select",
                   options=CT_RESULTS, default=""),
                _f("next_date", "Prochaine échéance (date)", "date"),
                _f("next_km", "Prochaine échéance (km)", "int"),
                _f("notes", "Notes", "textarea", wide=True),
            ],
        },
        "pleins": {
            "table": "vehicule_pleins", "label": "Plein / recharge",
            "plural": "Carburant & recharges", "order": "date DESC, id DESC",
            "columns": ["date", "vehicle_label", "km", "quantity",
                        "total_cost", "full_tank"],
            "fields": [
                _f("vehicle_id", "Véhicule", "parent", entity="vehicules",
                   required=True),
                _f("date", "Date", "date", required=True),
                _f("km", "Kilométrage au plein (km)", "int", required=True),
                _f("quantity", "Quantité (litres ou kWh)", "number",
                   required=True),
                _f("total_cost", "Coût total (€)", "number"),
                _f("full_tank", "Plein complet / charge complète", "bool",
                   default=1),
                _f("station", "Station / borne"),
                _f("notes", "Notes", "textarea", wide=True),
            ],
        },
    },
    "maison": {
        "equipements": {
            "table": "maison_equipements", "label": "Équipement",
            "plural": "Équipements & garanties", "order": "label",
            "columns": ["label", "category", "location", "warranty_until",
                        "next_maintenance_date", "condition"],
            "fields": [
                _f("label", "Équipement / installation", required=True,
                   placeholder="Ex. Chaudière gaz, lave-linge, toiture…"),
                _f("category", "Catégorie", "select",
                   options=EQUIPMENT_CATEGORIES, default="autre"),
                _f("location", "Pièce / emplacement"),
                _f("brand", "Marque"), _f("model", "Modèle"),
                _f("serial_number", "Numéro de série"),
                _f("installed_date", "Installation / achat", "date"),
                _f("purchase_price", "Prix (€)", "number"),
                _f("installer", "Installateur / vendeur"),
                _f("warranty_until", "Garantie jusqu'au", "date"),
                _f("manual_ref", "Manuel (lien ou lieu de rangement)",
                   wide=True,
                   placeholder="Ex. https://… ou classeur Maison, onglet 3"),
                _f("condition", "État", "select",
                   options=EQUIPMENT_CONDITIONS, default="inconnu"),
                _f("next_maintenance_date", "Prochain entretien", "date"),
                _f("maintenance_interval_months",
                   "Intervalle d'entretien (mois)", "int"),
                _f("notes", "Notes", "textarea", wide=True),
            ],
        },
        "entretiens": {
            "table": "maison_entretiens", "label": "Entretien",
            "plural": "Entretiens de la maison",
            "order": "date DESC, id DESC",
            "columns": ["date", "kind", "label", "equipment_label", "cost",
                        "next_date"],
            "fields": [
                _f("kind", "Type d'entretien", "select",
                   options=HOME_SERVICE_KINDS, default="autre"),
                _f("label", "Intitulé", required=True,
                   placeholder="Ex. Entretien annuel chaudière, ramonage…"),
                _f("equipment_id", "Équipement concerné", "parent",
                   entity="equipements"),
                _f("date", "Date", "date", required=True),
                _f("cost", "Coût (€)", "number"),
                _f("provider", "Prestataire"),
                _f("next_date", "Prochaine échéance", "date"),
                _f("notes", "Résultat / notes", "textarea", wide=True),
            ],
        },
    },
    "energie": {
        "compteurs": {
            "table": "energie_compteurs", "label": "Compteur / contrat",
            "plural": "Compteurs & contrats", "order": "label",
            "columns": ["label", "energy_type", "supplier",
                        "contract_end_date", "unit_price",
                        "next_reading_date"],
            "fields": [
                _f("label", "Nom du compteur / contrat", required=True,
                   placeholder="Ex. Électricité maison, cuve mazout…"),
                _f("energy_type", "Énergie", "select", options=ENERGY_TYPES,
                   default="electricite"),
                _f("meter_number", "Numéro de compteur / EAN"),
                _f("supplier", "Fournisseur"),
                _f("contract_ref", "Référence du contrat"),
                _f("contract_end_date", "Fin de contrat / renouvellement",
                   "date"),
                _f("unit", "Unité (kWh, m³, L, kg…)",
                   placeholder="Laisser vide : unité habituelle du type"),
                _f("unit_price", "Prix unitaire actuel (€/unité)", "number"),
                _f("fixed_annual_fee", "Redevance fixe annuelle (€)",
                   "number"),
                _f("capacity", "Capacité (cuve, en unités)", "number"),
                _f("next_reading_date", "Prochain relevé à faire", "date"),
                _f("notes", "Notes", "textarea", wide=True),
            ],
        },
        "releves": {
            "table": "energie_releves", "label": "Relevé / livraison",
            "plural": "Relevés & livraisons", "order": "date DESC, id DESC",
            "columns": ["date", "meter_label", "reading",
                        "delivered_quantity", "cost", "estimated"],
            "fields": [
                _f("meter_id", "Compteur / contrat", "parent",
                   entity="compteurs", required=True),
                _f("date", "Date", "date", required=True),
                _f("reading", "Index relevé (électricité, gaz, eau)",
                   "number"),
                _f("delivered_quantity",
                   "Quantité livrée (mazout, pellets…)", "number"),
                _f("cost", "Coût / facture (€)", "number"),
                _f("estimated", "Relevé estimé (pas lu sur le compteur)",
                   "bool", default=0),
                _f("notes", "Notes", "textarea", wide=True),
            ],
        },
    },
}

# Libellés d'affichage des listes fermées, pour les lignes.
_SELECT_LABELS = {}
for _module in ENTITIES.values():
    for _entity in _module.values():
        for _field in _entity["fields"]:
            if _field["type"] == "select":
                _SELECT_LABELS[_field["name"]] = _field["options"]


def _sql_type(field):
    if field["type"] in ("number",):
        return "REAL NOT NULL DEFAULT 0"
    if field["type"] in ("int", "bool", "parent"):
        return "INTEGER NOT NULL DEFAULT 0"
    return "TEXT NOT NULL DEFAULT ''"


def init_schema(db: sqlite3.Connection) -> None:
    """Tables préfixées par plugin, isolées par foyer, idempotent."""
    for module in ENTITIES.values():
        for entity in module.values():
            columns = ", ".join(
                f"{field['name']} {_sql_type(field)}"
                for field in entity["fields"])
            db.execute(
                f"CREATE TABLE IF NOT EXISTS {entity['table']} ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "household_id TEXT NOT NULL DEFAULT '', "
                f"{columns}, "
                "archived INTEGER NOT NULL DEFAULT 0, "
                "created_at TEXT NOT NULL DEFAULT '')")
            db.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{entity['table']}_household "
                f"ON {entity['table']} (household_id, archived)")


def _table_exists(db, name):
    try:
        return db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (name,)).fetchone() is not None
    except Exception:
        return False


def _rows(db, sql, params=()):
    try:
        return [dict(row) for row in db.execute(sql, params).fetchall()]
    except Exception:
        return []


def _clean(value, limit=400):
    return str(value or "").strip()[:limit]


def _parse_date(value, label):
    text = _clean(value, 10)
    if not text:
        return ""
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValueError(f"{label} : date invalide (format AAAA-MM-JJ).")


def _number(value, label):
    if value in (None, ""):
        return 0.0
    try:
        result = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"{label} : nombre invalide.")
    if result < 0:
        raise ValueError(f"{label} : la valeur ne peut pas être négative.")
    return round(result, 4)


def money(value):
    return round(float(value or 0), 2)


def _entity(module_id, entity_key):
    try:
        return ENTITIES[module_id][entity_key]
    except KeyError:
        raise ValueError("Élément inconnu pour ce module.")


def _parent_labels(db, household_id, module_id):
    """{entity_key: {id: label}} pour afficher les rattachements."""
    labels = {}
    for key, entity in ENTITIES[module_id].items():
        if _table_exists(db, entity["table"]):
            labels[key] = {
                row["id"]: row.get("label") or f"#{row['id']}"
                for row in _rows(
                    db, f"SELECT id, label FROM {entity['table']} "
                        "WHERE household_id = ?", (household_id,))}
        else:
            labels[key] = {}
    return labels


_PARENT_LABEL_FIELD = {"vehicle_id": "vehicle_label",
                       "equipment_id": "equipment_label",
                       "meter_id": "meter_label"}


def _decorate(row, entity, parent_labels):
    item = dict(row)
    item["archived"] = bool(item.get("archived"))
    for field in entity["fields"]:
        name = field["name"]
        if field["type"] == "select":
            item[name + "_label"] = field["options"].get(
                item.get(name), item.get(name) or "")
        elif field["type"] == "bool":
            item[name] = bool(item.get(name))
        elif field["type"] == "parent":
            label_field = _PARENT_LABEL_FIELD.get(name, name + "_label")
            item[label_field] = parent_labels.get(
                field["entity"], {}).get(item.get(name), "")
    return item


def list_items(db, household_id, module_id, entity_key,
               include_archived=False):
    entity = _entity(module_id, entity_key)
    if not _table_exists(db, entity["table"]):
        return []
    sql = f"SELECT * FROM {entity['table']} WHERE household_id = ?"
    if not include_archived:
        sql += " AND archived = 0"
    sql += f" ORDER BY {entity['order']}"
    parents = _parent_labels(db, household_id, module_id)
    return [_decorate(row, entity, parents)
            for row in _rows(db, sql, (household_id,))]


def _validate(db, household_id, module_id, entity_key, data, item_id=None):
    entity = _entity(module_id, entity_key)
    values = {}
    for field in entity["fields"]:
        name, label, type_ = field["name"], field["label"], field["type"]
        raw = data.get(name, field.get("default", ""))
        if type_ == "date":
            values[name] = _parse_date(raw, label)
        elif type_ == "number":
            values[name] = _number(raw, label)
        elif type_ in ("int", "bool", "parent"):
            try:
                values[name] = int(float(str(raw).replace(",", "."))) \
                    if str(raw or "").strip() else 0
            except (TypeError, ValueError):
                raise ValueError(f"{label} : nombre entier invalide.")
            if values[name] < 0:
                raise ValueError(
                    f"{label} : la valeur ne peut pas être négative.")
            if type_ == "bool":
                values[name] = 1 if values[name] else 0
        elif type_ == "select":
            values[name] = _clean(raw, 60) or field.get("default", "")
            if values[name] not in field["options"]:
                raise ValueError(f"{label} : choix inconnu.")
        else:
            values[name] = _clean(raw, 1000 if type_ == "textarea" else 300)
        if field.get("required"):
            if type_ in ("number", "int", "parent") and not values[name]:
                raise ValueError(f"{label} : champ requis.")
            if type_ not in ("number", "int", "parent") \
                    and not str(values[name]).strip():
                raise ValueError(f"{label} : champ requis.")
        if type_ == "parent" and values[name]:
            parent = _entity(module_id, field["entity"])
            found = db.execute(
                f"SELECT id FROM {parent['table']} "
                "WHERE id = ? AND household_id = ?",
                (values[name], household_id)).fetchone()
            if found is None:
                raise ValueError(f"{label} : élément introuvable "
                                 "dans ce foyer.")
    # Cohérences métier sobres : on refuse l'impossible, on n'invente rien.
    if module_id == "energie" and entity_key == "releves":
        meter = next((m for m in list_items(db, household_id, "energie",
                                            "compteurs",
                                            include_archived=True)
                      if m["id"] == values["meter_id"]), None)
        if meter and meter["energy_type"] in INDEX_TYPES:
            if not values["reading"] and not values["delivered_quantity"]:
                raise ValueError(
                    "Indiquez l'index relevé sur le compteur "
                    "(ou une quantité livrée).")
            if values["reading"]:
                others = [r for r in list_items(
                    db, household_id, "energie", "releves")
                    if r["meter_id"] == values["meter_id"]
                    and r["reading"] and r["id"] != item_id]
                before = [r for r in others if r["date"] < values["date"]]
                after = [r for r in others if r["date"] > values["date"]]
                if before and values["reading"] < max(
                        r["reading"] for r in before):
                    raise ValueError(
                        "Index inférieur au relevé précédent : vérifiez "
                        "la lecture (un compteur remplacé se note dans "
                        "les notes, avec un nouveau compteur).")
                if after and values["reading"] > min(
                        r["reading"] for r in after):
                    raise ValueError(
                        "Index supérieur au relevé suivant déjà encodé : "
                        "vérifiez la date ou la lecture.")
        elif meter and not values["delivered_quantity"] \
                and not values["reading"]:
            raise ValueError(
                "Indiquez la quantité livrée (ou le niveau relevé).")
    if module_id == "energie" and entity_key == "compteurs" \
            and not values["unit"]:
        values["unit"] = DEFAULT_UNITS.get(values["energy_type"], "unité")
    return values


def save_item(db, household_id, module_id, entity_key, data, item_id=None):
    """Crée ou modifie un élément ; retourne la ligne décorée."""
    init_schema(db)
    entity = _entity(module_id, entity_key)
    values = _validate(db, household_id, module_id, entity_key, data,
                       item_id)
    names = [field["name"] for field in entity["fields"]]
    if item_id is None:
        cursor = db.execute(
            f"INSERT INTO {entity['table']} (household_id, "
            + ", ".join(names) + ", created_at) VALUES (?, "
            + ", ".join("?" for _ in names) + ", ?)",
            (household_id, *[values[n] for n in names],
             date.today().isoformat()))
        item_id = cursor.lastrowid
    else:
        cursor = db.execute(
            f"UPDATE {entity['table']} SET "
            + ", ".join(f"{n} = ?" for n in names)
            + " WHERE id = ? AND household_id = ?",
            (*[values[n] for n in names], item_id, household_id))
        if cursor.rowcount == 0:
            raise ValueError("Élément introuvable dans ce foyer.")
    rows = list_items(db, household_id, module_id, entity_key,
                      include_archived=True)
    return next(row for row in rows if row["id"] == item_id)


def archive_item(db, household_id, module_id, entity_key, item_id,
                 archived=True):
    init_schema(db)
    entity = _entity(module_id, entity_key)
    cursor = db.execute(
        f"UPDATE {entity['table']} SET archived = ? "
        "WHERE id = ? AND household_id = ?",
        (1 if archived else 0, item_id, household_id))
    return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Calculs explicables
# ---------------------------------------------------------------------------

def _fmt(value, digits=2):
    text = f"{float(value or 0):,.{digits}f}".replace(",", " ") \
        .replace(".", ",")
    return text


def _qty(value):
    """Quantité lisible : 1 300 kWh, 25,5 m³ — pas de zéros inutiles."""
    text = _fmt(value, 3)
    if "," in text:
        text = text.rstrip("0").rstrip(",")
    return text


def _eur(value):
    return _fmt(value) + " €"


def vehicle_stats(db, household_id, vehicle, today=None):
    """Consommation de plein à plein, coût/km, coût annuel de roulement."""
    today = today or date.today()
    fills = sorted(
        [f for f in list_items(db, household_id, "vehicule", "pleins")
         if f["vehicle_id"] == vehicle["id"]],
        key=lambda f: (f["date"], f["km"], f["id"]))
    services = [s for s in list_items(db, household_id, "vehicule",
                                      "entretiens")
                if s["vehicle_id"] == vehicle["id"]]
    unit = "kWh" if vehicle["fuel_type"] == "electrique" else "L"
    # Segments de plein complet à plein complet : la quantité
    # consommée est la somme des pleins après le plein de départ,
    # plein d'arrivée compris.
    segments = []
    start = None
    pending_qty = 0.0
    pending_cost = 0.0
    for fill in fills:
        if start is None:
            if fill["full_tank"]:
                start = fill
            continue
        pending_qty += fill["quantity"]
        pending_cost += fill["total_cost"]
        if fill["full_tank"] and fill["km"] > start["km"]:
            distance = fill["km"] - start["km"]
            segments.append({
                "from_date": start["date"], "to_date": fill["date"],
                "from_km": start["km"], "to_km": fill["km"],
                "distance_km": distance,
                "quantity": round(pending_qty, 3),
                "cost": money(pending_cost),
                "per_100km": round(pending_qty / distance * 100, 2),
            })
            start = fill
            pending_qty = pending_cost = 0.0
    total_qty = sum(s["quantity"] for s in segments)
    total_distance = sum(s["distance_km"] for s in segments)
    average = round(total_qty / total_distance * 100, 2) \
        if total_distance else None
    fuel_cost_total = money(sum(f["total_cost"] for f in fills))
    since = (today - timedelta(days=365)).isoformat()
    fuel_12m = money(sum(f["total_cost"] for f in fills
                         if f["date"] >= since))
    service_12m = money(sum(s["cost"] for s in services
                            if s["date"] >= since))
    service_total = money(sum(s["cost"] for s in services))
    insurance = money(vehicle.get("insurance_annual_cost"))
    annual = money(fuel_12m + service_12m + insurance)
    km_span = (max(f["km"] for f in fills) - min(f["km"] for f in fills)) \
        if len(fills) >= 2 else 0
    cost_per_km = round(fuel_cost_total / km_span, 4) if km_span else None
    lines = []
    if segments:
        last = segments[-1]
        lines.append(
            f"Dernier segment plein à plein : {_fmt(last['quantity'])} {unit} "
            f"pour {last['distance_km']} km ({last['from_km']} → "
            f"{last['to_km']} km, {last['from_date']} → {last['to_date']}) "
            f"= {_fmt(last['per_100km'])} {unit}/100 km.")
        lines.append(
            f"Moyenne sur {len(segments)} segment(s) : "
            f"{_fmt(total_qty)} {unit} / {total_distance} km = "
            f"{_fmt(average)} {unit}/100 km. Seuls les pleins complets "
            "bornent un segment ; les pleins partiels intermédiaires "
            "sont additionnés.")
    else:
        lines.append(
            "Consommation non calculable pour l'instant : il faut au "
            "moins deux pleins complets encodés avec leur kilométrage.")
    lines.append(
        f"Coût annuel de roulement (12 derniers mois) : carburant "
        f"{_eur(fuel_12m)} + entretiens et contrôles {_eur(service_12m)} "
        f"+ prime d'assurance annuelle encodée {_eur(insurance)} = "
        f"{_eur(annual)}. Hors remboursement de crédit ou renting, "
        "déjà suivi dans les emprunts du foyer.")
    if cost_per_km is not None:
        lines.append(
            f"Carburant au kilomètre : {_eur(fuel_cost_total)} de pleins "
            f"encodés / {km_span} km entre premier et dernier plein = "
            f"{_fmt(cost_per_km, 4)} €/km.")
    return {
        "vehicle_id": vehicle["id"], "label": vehicle["label"],
        "unit": unit, "segments": segments,
        "average_per_100km": average,
        "last_per_100km": segments[-1]["per_100km"] if segments else None,
        "fuel_cost_total": fuel_cost_total, "fuel_12m": fuel_12m,
        "service_12m": service_12m, "service_total": service_total,
        "insurance_annual": insurance, "annual_running_cost": annual,
        "cost_per_km": cost_per_km, "fills_count": len(fills),
        "services_count": len(services), "explain": lines,
        "formula": ("Consommation = quantité entre deux pleins complets "
                    "/ distance parcourue × 100."),
    }


def meter_stats(db, household_id, meter, today=None):
    """Consommation entre relevés (index) ou livraisons, coût estimé."""
    today = today or date.today()
    readings = sorted(
        [r for r in list_items(db, household_id, "energie", "releves")
         if r["meter_id"] == meter["id"]],
        key=lambda r: (r["date"], r["id"]))
    unit = meter.get("unit") or DEFAULT_UNITS.get(
        meter["energy_type"], "unité")
    periods = []
    indexed = [r for r in readings if r["reading"]]
    if meter["energy_type"] in INDEX_TYPES:
        for prev, cur in zip(indexed, indexed[1:]):
            days = (date.fromisoformat(cur["date"])
                    - date.fromisoformat(prev["date"])).days
            consumption = round(cur["reading"] - prev["reading"], 3)
            if days <= 0 or consumption < 0:
                continue
            energy_cost = consumption * meter["unit_price"]
            fixed = meter["fixed_annual_fee"] * days / 365
            periods.append({
                "from_date": prev["date"], "to_date": cur["date"],
                "from_reading": prev["reading"],
                "to_reading": cur["reading"], "days": days,
                "consumption": consumption,
                "per_day": round(consumption / days, 3),
                "annualized": round(consumption / days * 365, 1),
                "estimated_cost": money(energy_cost + fixed),
                "energy_cost": money(energy_cost),
                "fixed_cost": money(fixed),
                "estimated_reading": bool(prev["estimated"]
                                          or cur["estimated"]),
            })
    deliveries = [r for r in readings if r["delivered_quantity"]]
    delivered_total = round(sum(r["delivered_quantity"]
                                for r in deliveries), 3)
    delivered_cost = money(sum(r["cost"] for r in deliveries))
    avg_price = round(delivered_cost / delivered_total, 4) \
        if delivered_total else None
    lines = []
    if periods:
        last = periods[-1]
        lines.append(
            f"Dernière période : index {_qty(last['from_reading'])} → "
            f"{_qty(last['to_reading'])} {unit} = "
            f"{_qty(last['consumption'])} {unit} en {last['days']} "
            f"jours ({last['from_date']} → {last['to_date']}), soit "
            f"{_qty(last['per_day'])} {unit}/jour et "
            f"{_fmt(last['annualized'], 1)} {unit} annualisés.")
        lines.append(
            f"Coût estimé de la période : {_qty(last['consumption'])} "
            f"{unit} × {_fmt(meter['unit_price'], 4)} €/{unit} (prix "
            f"unitaire encodé sur le contrat) = {_eur(last['energy_cost'])}"
            f" + redevance fixe proratisée {_eur(meter['fixed_annual_fee'])}"
            f" × {last['days']}/365 = {_eur(last['fixed_cost'])}, total "
            f"{_eur(last['estimated_cost'])}. Estimation : la facture du "
            "fournisseur fait foi (taxes, tarifs jour/nuit et régularisation"
            " ne sont pas modélisés).")
        if last["estimated_reading"]:
            lines.append(
                "Un des deux relevés est marqué « estimé » : la "
                "consommation de la période est donc indicative.")
    elif meter["energy_type"] in INDEX_TYPES:
        lines.append(
            "Consommation non calculable pour l'instant : il faut au "
            "moins deux relevés d'index datés.")
    if deliveries:
        lines.append(
            f"Livraisons encodées : {_qty(delivered_total)} {unit} "
            f"pour {_eur(delivered_cost)}"
            + (f", soit {_fmt(avg_price, 4)} €/{unit} en moyenne."
               if avg_price is not None else ".")
            + " Pour le mazout ou les pellets, la livraison n'est pas "
              "la consommation : le niveau de cuve décide du rythme réel.")
    return {
        "meter_id": meter["id"], "label": meter["label"],
        "energy_type": meter["energy_type"],
        "energy_label": ENERGY_TYPES.get(meter["energy_type"], ""),
        "unit": unit, "periods": periods,
        "last_period": periods[-1] if periods else None,
        "delivered_total": delivered_total,
        "delivered_cost": delivered_cost, "avg_delivery_price": avg_price,
        "readings_count": len(readings), "explain": lines,
        "formula": ("Consommation = index final − index initial ; coût "
                    "estimé = consommation × prix unitaire encodé + "
                    "redevance fixe × jours/365."),
    }


def summary(db, household_id, module_id, today=None):
    """Cartes chiffrées explicables + prochaines échéances du module."""
    today = today or date.today()
    cards = []
    notes = []
    if module_id == "vehicule":
        vehicles = list_items(db, household_id, "vehicule", "vehicules")
        stats = [vehicle_stats(db, household_id, v, today)
                 for v in vehicles]
        for vehicle, stat in zip(vehicles, stats):
            value = (f"{_fmt(stat['average_per_100km'])} "
                     f"{stat['unit']}/100 km"
                     if stat["average_per_100km"] is not None
                     else "Consommation à établir")
            cards.append({
                "key": f"vehicule-{vehicle['id']}",
                "label": f"{vehicle['label']} — consommation moyenne",
                "value": value,
                "sub": (f"Coût annuel de roulement "
                        f"{_eur(stat['annual_running_cost'])} · "
                        f"{stat['fills_count']} plein(s), "
                        f"{stat['services_count']} intervention(s)"),
                "explain": stat["explain"]})
        if not vehicles:
            notes.append("Aucun véhicule encodé : ajoutez-en un, puis ses "
                         "pleins complets pour établir la consommation.")
        notes.append("Assurance et renting éventuels restent suivis dans "
                     "Protection et les emprunts : ici, le véhicule est "
                     "au centre, sans double comptage dans le budget.")
    elif module_id == "maison":
        equipment = list_items(db, household_id, "maison", "equipements")
        services = list_items(db, household_id, "maison", "entretiens")
        since = (today - timedelta(days=365)).isoformat()
        cost_12m = money(sum(s["cost"] for s in services
                             if s["date"] >= since))
        horizon = (today + timedelta(days=90)).isoformat()
        warranties = sorted(
            [e for e in equipment if e["warranty_until"]
             and e["warranty_until"] <= horizon],
            key=lambda e: e["warranty_until"])
        cards.append({
            "key": "maison-equipements", "label": "Équipements suivis",
            "value": str(len(equipment)),
            "sub": (f"{len(warranties)} garantie(s) expirée(s) ou "
                    "expirant sous 90 jours"),
            "explain": [
                f"{len(equipment)} équipement(s) non archivé(s) encodé(s).",
                * [f"Garantie {e['label']} : jusqu'au "
                   f"{e['warranty_until']}"
                   + (" (expirée)" if e["warranty_until"]
                      < today.isoformat() else "") + "."
                   for e in warranties],
                "Le manuel de chaque équipement est référencé sur sa "
                "fiche (lien ou lieu de rangement), jamais hébergé ici.",
            ]})
        cards.append({
            "key": "maison-entretiens-12m",
            "label": "Entretiens de la maison (12 derniers mois)",
            "value": _eur(cost_12m),
            "sub": f"{len(services)} entretien(s) encodé(s) au total",
            "explain": [
                "Somme des coûts des entretiens datés des 12 derniers "
                f"mois : {_eur(cost_12m)}. Registre de suivi seulement : "
                "les opérations du foyer restent la source des flux, "
                "rien n'est additionné au budget.",
                * [f"{s['date']} — {s['label']} : {_eur(s['cost'])}"
                   for s in services if s["date"] >= since][:12],
            ]})
        if not equipment and not services:
            notes.append("Commencez par les équipements à garantie ou à "
                         "entretien récurrent : chaudière, VMC, "
                         "électroménager, toiture…")
    elif module_id == "energie":
        meters = list_items(db, household_id, "energie", "compteurs")
        for meter in meters:
            stat = meter_stats(db, household_id, meter, today)
            last = stat["last_period"]
            if last:
                value = (f"{_qty(last['consumption'])} {stat['unit']} "
                         f"/ {last['days']} j")
                sub = (f"Coût estimé {_eur(last['estimated_cost'])} · "
                       f"{_fmt(last['annualized'], 1)} {stat['unit']} "
                       "annualisés")
            elif stat["delivered_total"]:
                value = (f"{_qty(stat['delivered_total'])} "
                         f"{stat['unit']} livrés")
                sub = f"Coût des livraisons {_eur(stat['delivered_cost'])}"
            else:
                value = "Relevés à encoder"
                sub = f"{stat['readings_count']} relevé(s) encodé(s)"
            cards.append({
                "key": f"energie-{meter['id']}",
                "label": f"{meter['label']} — {stat['energy_label']}",
                "value": value, "sub": sub, "explain": stat["explain"]})
        if not meters:
            notes.append("Ajoutez un compteur ou un contrat (électricité, "
                         "gaz, eau, mazout…), puis ses relevés datés.")
        notes.append("Le coût affiché est une estimation explicable à "
                     "partir du prix unitaire encodé : la facture du "
                     "fournisseur fait foi.")
    upcoming = deadlines(db, household_id, module_id, today,
                         today + timedelta(days=90))
    return {"cards": cards, "notes": notes, "upcoming": upcoming[:12]}


def deadlines(db, household_id, module_id, start, end):
    """Fournisseur d'échéances déclaré (Lot 2) : famille du plugin.

    Lecture seule, isolé par foyer ; le Pilotage n'interroge que les
    plugins actifs et n'affiche que les familles adoptées (opt-in).
    """
    items = []
    start_iso, end_iso = start.isoformat(), end.isoformat()

    def add(key, due, title, detail, amount=None, direction="neutre"):
        if due and start_iso <= due <= end_iso:
            items.append({
                "key": key, "date": due, "title": title,
                "detail": detail, "amount": amount,
                "direction": direction, "family": module_id,
                "view": f"module/{module_id}",
                "action": f"Ouvrir {LABELS[module_id]}",
            })

    if module_id == "vehicule":
        for v in list_items(db, household_id, "vehicule", "vehicules"):
            add(f"vehicule:ct:{v['id']}", v["technical_inspection_until"],
                f"Contrôle technique — {v['label']}",
                "Validité du contrôle technique encodée sur la fiche "
                "véhicule : prendre rendez-vous avant l'échéance.")
            add(f"vehicule:assurance:{v['id']}",
                v["insurance_renewal_date"],
                f"Renouvellement assurance — {v['label']}",
                (f"Assureur encodé : {v['insurance_company']}. "
                 if v["insurance_company"] else "")
                + "Comparer avant de renouveler.",
                amount=v["insurance_annual_cost"] or None,
                direction="sortie")
            add(f"vehicule:entretien:{v['id']}", v["next_service_date"],
                f"Entretien à prévoir — {v['label']}",
                (f"Ou à {v['next_service_km']} km. "
                 if v["next_service_km"] else "")
                + "Échéance encodée sur la fiche véhicule.")
            add(f"vehicule:pneus:{v['id']}", v["tires_next_swap"],
                f"Permutation pneus — {v['label']}",
                f"Pneus montés : {v['tires_current_label'].lower()}.")
        vehicle_fields = {}
        for v in list_items(db, household_id, "vehicule", "vehicules"):
            vehicle_fields[v["id"]] = {
                ("controle_technique", v["technical_inspection_until"]),
                ("entretien", v["next_service_date"]),
                ("pneus", v["tires_next_swap"])}
        for s in list_items(db, household_id, "vehicule", "entretiens"):
            # Même échéance déjà portée par la fiche véhicule : une seule.
            if (s["kind"], s["next_date"]) in vehicle_fields.get(
                    s["vehicle_id"], set()):
                continue
            add(f"vehicule:intervention:{s['id']}", s["next_date"],
                f"{s['kind_label']} — {s['vehicle_label']}",
                f"Suite de « {s['label']} » du {s['date']}"
                + (f", ou à {s['next_km']} km" if s["next_km"] else "")
                + ".")
    elif module_id == "maison":
        home_services = list_items(db, household_id, "maison",
                                   "entretiens")
        for e in list_items(db, household_id, "maison", "equipements"):
            add(f"maison:garantie:{e['id']}", e["warranty_until"],
                f"Fin de garantie — {e['label']}",
                f"{e['category_label']}"
                + (f", {e['location']}" if e["location"] else "")
                + ". Vérifier l'état avant expiration.")
            # Même échéance déjà portée par un entretien encodé
            # (rattaché, ou même type nommé dans l'équipement) : une seule.
            duplicate = any(
                s["next_date"] == e["next_maintenance_date"]
                and (s["equipment_id"] == e["id"]
                     or s["kind"] in e["label"].lower())
                for s in home_services)
            if not duplicate:
                add(f"maison:entretien-equipement:{e['id']}",
                    e["next_maintenance_date"],
                    f"Entretien — {e['label']}",
                    (f"Intervalle encodé : tous les "
                     f"{e['maintenance_interval_months']} mois. "
                     if e["maintenance_interval_months"] else "")
                    + "Échéance encodée sur la fiche équipement.")
        for s in home_services:
            add(f"maison:entretien:{s['id']}", s["next_date"],
                f"{s['kind_label']} — {s['label']}",
                f"Suite de l'entretien du {s['date']}"
                + (f" ({s['provider']})" if s["provider"] else "") + ".")
    elif module_id == "energie":
        for m in list_items(db, household_id, "energie", "compteurs"):
            add(f"energie:contrat:{m['id']}", m["contract_end_date"],
                f"Fin de contrat {m['energy_type_label'].lower()} — "
                f"{m['label']}",
                (f"Fournisseur encodé : {m['supplier']}. "
                 if m["supplier"] else "")
                + "Comparer les offres avant renouvellement.")
            add(f"energie:releve:{m['id']}", m["next_reading_date"],
                f"Relevé à faire — {m['label']}",
                "Relever l'index et l'encoder pour suivre la "
                "consommation réelle.")
    items.sort(key=lambda item: (item["date"], item["title"]))
    return items


def milow_summary(db, household_id, module_id, today=None):
    """Résumé lecture seule pour Milow, sources citées par l'assistant."""
    today = today or date.today()
    result = {"lines": [], "table": None}
    if module_id == "vehicule":
        vehicles = list_items(db, household_id, "vehicule", "vehicules")
        rows = []
        for v in vehicles:
            stat = vehicle_stats(db, household_id, v, today)
            conso = (f"{_fmt(stat['average_per_100km'])} "
                     f"{stat['unit']}/100 km en moyenne"
                     if stat["average_per_100km"] is not None
                     else "consommation non encore établie "
                          "(deux pleins complets requis)")
            result["lines"].append(
                f"{v['label']} : {conso} ; coût annuel de roulement "
                f"{_eur(stat['annual_running_cost'])} (carburant 12 mois "
                f"{_eur(stat['fuel_12m'])} + entretiens 12 mois "
                f"{_eur(stat['service_12m'])} + assurance annuelle "
                f"{_eur(stat['insurance_annual'])})."
                + (f" Contrôle technique valable jusqu'au "
                   f"{v['technical_inspection_until']}."
                   if v["technical_inspection_until"] else "")
                + (f" Renouvellement assurance le "
                   f"{v['insurance_renewal_date']}."
                   if v["insurance_renewal_date"] else ""))
            rows.append([v["label"], conso,
                         _eur(stat["annual_running_cost"]),
                         v["technical_inspection_until"] or "—"])
        if rows:
            result["table"] = {
                "columns": ["Véhicule", "Consommation",
                            "Coût annuel de roulement",
                            "Contrôle technique jusqu'au"],
                "rows": rows}
    elif module_id == "maison":
        equipment = list_items(db, household_id, "maison", "equipements")
        services = list_items(db, household_id, "maison", "entretiens")
        horizon = (today + timedelta(days=90)).isoformat()
        warranties = sorted(
            [e for e in equipment if e["warranty_until"]
             and e["warranty_until"] <= horizon],
            key=lambda e: e["warranty_until"])
        result["lines"].append(
            f"{len(equipment)} équipement(s) suivi(s), "
            f"{len(services)} entretien(s) encodé(s).")
        for e in warranties:
            result["lines"].append(
                f"Garantie {e['label']} : jusqu'au {e['warranty_until']}"
                + (" (expirée)." if e["warranty_until"]
                   < today.isoformat() else "."))
        upcoming = deadlines(db, household_id, "maison", today,
                             today + timedelta(days=60))
        for item in upcoming[:6]:
            result["lines"].append(
                f"À venir : {item['title']} le {item['date']}.")
        if equipment:
            result["table"] = {
                "columns": ["Équipement", "Catégorie",
                            "Garantie jusqu'au", "Prochain entretien"],
                "rows": [[e["label"], e["category_label"],
                          e["warranty_until"] or "—",
                          e["next_maintenance_date"] or "—"]
                         for e in equipment]}
    elif module_id == "energie":
        meters = list_items(db, household_id, "energie", "compteurs")
        rows = []
        for m in meters:
            stat = meter_stats(db, household_id, m, today)
            last = stat["last_period"]
            if last:
                detail = (f"{_qty(last['consumption'])} {stat['unit']} "
                          f"en {last['days']} jours "
                          f"({last['from_date']} → {last['to_date']}), "
                          f"coût estimé {_eur(last['estimated_cost'])} "
                          f"au prix unitaire encodé")
            elif stat["delivered_total"]:
                detail = (f"{_qty(stat['delivered_total'])} "
                          f"{stat['unit']} livrés pour "
                          f"{_eur(stat['delivered_cost'])}")
            else:
                detail = "pas encore deux relevés pour calculer"
            result["lines"].append(
                f"{m['label']} ({stat['energy_label']}) : {detail}."
                + (f" Contrat jusqu'au {m['contract_end_date']}."
                   if m["contract_end_date"] else ""))
            rows.append([m["label"], stat["energy_label"], detail,
                         m["contract_end_date"] or "—"])
        if rows:
            result["table"] = {
                "columns": ["Compteur / contrat", "Énergie",
                            "Dernière période connue", "Contrat jusqu'au"],
                "rows": rows}
    return result


def payload(db, household_id, module_id, demo_mode=False):
    """Charge utile de l'écran intégré : schéma + lignes + synthèse."""
    entities = {}
    for key, entity in ENTITIES[module_id].items():
        fields = []
        for field in entity["fields"]:
            public = {k: v for k, v in field.items()}
            fields.append(public)
        entities[key] = {
            "label": entity["label"], "plural": entity["plural"],
            "columns": entity["columns"], "fields": fields,
            "rows": list_items(db, household_id, module_id, key,
                               include_archived=True),
        }
    return {
        "demo_mode": bool(demo_mode), "module": module_id,
        "label": LABELS[module_id], "entities": entities,
        "entities_order": list(ENTITIES[module_id].keys()),
        "summary": summary(db, household_id, module_id),
    }


def create_blueprint(context, module_id, base_dir):
    """Routes d'un des trois plugins : fragment intégré + API JSON.

    Écritures journalisées dans le journal d'audit du noyau, dans la
    même transaction. En démo, la garde globale refuse les écritures
    et l'écran les désactive visiblement.
    """
    from flask import Blueprint, jsonify, redirect, render_template, request

    blueprint = Blueprint(
        module_id, __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path=f"/modules/{module_id}/static",
    )
    label = LABELS[module_id]

    def _guard(db):
        if context.module_enabled(db, module_id):
            return None
        return jsonify(
            error=f"L'option {label} n'est pas activée pour ce foyer. "
                  "Activez-la dans Paramètres > Plugins.",
            module_disabled=True), 403

    def _write_guard(db):
        blocked = _guard(db)
        if blocked:
            return blocked
        if context.demo_mode():
            return jsonify(
                error="Mode démo — lecture seule : aucune modification "
                      "n'est enregistrée.",
                demo_readonly=True), 403
        return None

    def _audit(db, action, object_type, object_id, name):
        try:
            context.audit_log(db, module_id, action, object_type,
                              object_id, name)
        except Exception:
            pass

    @blueprint.get(f"/api/modules/{module_id}/view")
    def fragment():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template(f"{module_id}/fragment.html",
                               demo_mode=context.demo_mode())

    @blueprint.get(f"/{module_id}")
    def legacy_page():
        return redirect(f"/#module/{module_id}", code=302)

    @blueprint.get(f"/api/modules/{module_id}")
    def data():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            init_schema(db)
            return jsonify(payload(db, context.household_id(), module_id,
                                   demo_mode=context.demo_mode()))

    @blueprint.post(f"/api/modules/{module_id}/<entity_key>")
    def create(entity_key):
        return _save(entity_key)

    @blueprint.put(f"/api/modules/{module_id}/<entity_key>/<int:item_id>")
    def update(entity_key, item_id):
        return _save(entity_key, item_id)

    @blueprint.post(
        f"/api/modules/{module_id}/<entity_key>/<int:item_id>/archive")
    def archive(entity_key, item_id):
        body = request.get_json(silent=True) or {}
        archived = bool(body.get("archived", True))
        with context.connect_db() as db:
            blocked = _write_guard(db)
            if blocked:
                return blocked
            try:
                if not archive_item(db, context.household_id(), module_id,
                                    entity_key, item_id, archived):
                    raise ValueError("Élément introuvable dans ce foyer.")
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            _audit(db, "archivage" if archived else "desarchivage",
                   entity_key, item_id, "")
            db.commit()
            return jsonify({"id": item_id, "archived": archived})

    def _save(entity_key, item_id=None):
        body = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _write_guard(db)
            if blocked:
                return blocked
            try:
                item = save_item(db, context.household_id(), module_id,
                                 entity_key, body, item_id)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            _audit(db, "creation" if item_id is None else "modification",
                   entity_key, item["id"], item.get("label") or "")
            db.commit()
            return jsonify({"item": item}), 201 if item_id is None else 200

    return blueprint
