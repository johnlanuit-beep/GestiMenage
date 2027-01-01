"""Plans d'entretien du foyer : maison, véhicule, jardin, appareils.

Quatre plugins minces intégrés au shell, chacun activable par foyer
et désactivé par défaut, partageant ce noyau racine :

- **Entretien maison** : plans récurrents ou saisonniers du logement
  (chaudière, ramonage, VMC et filtres, gouttières, toiture…) ;
- **Entretien véhicule** : plans par véhicule (révision, vidange,
  pneus, freins, batterie…), en temps et/ou en kilomètres ;
- **Jardin** : plans saisonniers et récurrents (tonte, taille,
  plantation, arrosage, hivernage…) ;
- **Appareils** : plans d'entretien des appareils du foyer
  (électroménager, informatique, outillage…) : détartrage, filtres,
  nettoyage, contrôle.

Chaque plugin porte des **plans** (quoi, sur quoi, à quel rythme :
intervalle en jours/semaines/mois/années, saison annuelle à mois et
jour encodés, ou intervalle kilométrique pour le véhicule) et un
**historique de réalisations** datées avec coût et prestataire. La
prochaine échéance est calculée et explicable au clic : dernière
réalisation « faite » + intervalle, ou prochaine occurrence de la
saison encodée. Un plan sans réalisation ni date de départ n'invente
aucune échéance : il le dit.

Général pour tous les foyers, jamais taillé pour un ménage
particulier. Aucun montant n'entre dans le budget : ce sont des
registres de suivi, les opérations du foyer restent la source des
flux (pas de double comptage). Les échéances alimentent le Pilotage
(familles « entretien_maison », « entretien_vehicule », « jardin »,
« appareils », adoption opt-in) **dédupliquées contre le Lot 5** :
une échéance déjà portée par les plugins Véhicule / Maison
(quotidien.py) à la même date pour le même objet n'est pas répétée.
Milow répond en lecture seule avec sources quand le plugin concerné
est actif, et le dit sans inventer quand il ne l'est pas.

Répartition noyau / plugins, comme le Lot 5 : la logique vit ici
(fichier racine, copié dans l'image Docker), chaque plugin porte son
écran intégré et ses routes. Désactivé, l'écran disparaît, les
données restent.
"""

from __future__ import annotations

import calendar
import re
import sqlite3
import unicodedata
from datetime import date, timedelta

MODULES = ("entretien_maison", "entretien_vehicule", "jardin",
           "appareils")

LABELS = {"entretien_maison": "Entretien maison",
          "entretien_vehicule": "Entretien véhicule",
          "jardin": "Jardin",
          "appareils": "Appareils"}

# ---------------------------------------------------------------------------
# Définitions par domaine : catégories fermées, exemples, cible.
# ---------------------------------------------------------------------------

DOMAINS = {
    "entretien_maison": {
        "target_label": "Élément concerné",
        "target_placeholder": "Ex. Chaudière, cheminée, VMC, toiture…",
        "categories": {
            "chauffage": "Chauffage / eau chaude",
            "ramonage": "Ramonage",
            "ventilation": "Ventilation / VMC",
            "toiture_gouttieres": "Toiture / gouttières",
            "plomberie": "Plomberie / assainissement",
            "electricite": "Électricité",
            "menuiseries": "Châssis / menuiseries",
            "exterieur": "Extérieur / abords",
            "securite": "Sécurité (détecteurs, extincteur…)",
            "autre": "Autre entretien maison",
        },
        "default_category": "autre",
        "note": ("Les équipements et leurs garanties restent dans le "
                 "plugin Maison (Lot 5) ; ici, ce sont les plans "
                 "d'entretien récurrents ou saisonniers et leur "
                 "historique. Une échéance déjà portée par Maison à "
                 "la même date pour le même élément n'est pas "
                 "répétée au Pilotage."),
    },
    "entretien_vehicule": {
        "target_label": "Véhicule concerné",
        "target_placeholder": "Ex. Voiture familiale, moto, vélo électrique…",
        "categories": {
            "revision": "Révision / entretien périodique",
            "vidange": "Vidange / fluides",
            "pneus": "Pneus",
            "freins": "Freins",
            "batterie": "Batterie",
            "climatisation": "Climatisation",
            "controle": "Contrôle / vérification",
            "nettoyage": "Nettoyage / protection",
            "autre": "Autre entretien véhicule",
        },
        "default_category": "revision",
        "note": ("La fiche véhicule, le contrôle technique, "
                 "l'assurance et les pleins restent dans le plugin "
                 "Véhicule (Lot 5) ; ici, ce sont les plans "
                 "d'entretien récurrents (temps et/ou kilomètres) "
                 "et leur historique. Une échéance déjà portée par "
                 "Véhicule à la même date pour le même véhicule "
                 "n'est pas répétée au Pilotage."),
    },
    "jardin": {
        "target_label": "Zone / élément concerné",
        "target_placeholder": "Ex. Pelouse avant, haie du fond, potager…",
        "categories": {
            "tonte": "Tonte / pelouse",
            "taille": "Taille (haies, arbustes, fruitiers)",
            "plantation": "Plantation / semis",
            "arrosage": "Arrosage",
            "desherbage": "Désherbage",
            "fertilisation": "Fertilisation / amendement",
            "potager": "Potager",
            "arbres": "Arbres / élagage",
            "hivernage": "Hivernage / remise en route",
            "autre": "Autre tâche de jardin",
        },
        "default_category": "autre",
        "note": ("Plans saisonniers (mois et jour encodés, par "
                 "exemple taille en mars) ou récurrents (tonte "
                 "toutes les deux semaines). Aucune météo ni aucun "
                 "conseil de jardinage n'est inventé : seuls vos "
                 "plans et vos réalisations comptent."),
    },
    "appareils": {
        "target_label": "Appareil concerné",
        "target_placeholder": "Ex. Lave-linge, four, ordinateur, tondeuse…",
        "categories": {
            "electromenager": "Électroménager",
            "informatique": "Informatique / hi-fi",
            "petit_electro": "Petit électroménager",
            "outillage": "Outillage / machines",
            "chauffage_appoint": "Chauffage d'appoint / climatisation",
            "autre": "Autre appareil",
        },
        "default_category": "electromenager",
        "note": ("Les garanties et manuels des équipements restent "
                 "dans le plugin Maison (Lot 5) et l'inventaire du "
                 "Foyer réel ; ici, ce sont les plans d'entretien "
                 "des appareils (détartrage, filtres, nettoyage, "
                 "contrôle) et leur historique. Une échéance déjà "
                 "portée par Maison à la même date pour le même "
                 "appareil n'est pas répétée au Pilotage."),
    },
}

MODES = {
    "intervalle": "Intervalle régulier (depuis la dernière fois)",
    "saisonnier": "Saisonnier (même mois chaque année)",
    "manuel": "Manuel (date de départ seule, sans rythme)",
}
INTERVAL_UNITS = {"jours": "jours", "semaines": "semaines",
                  "mois": "mois", "annees": "années"}
PRIORITIES = {"basse": "Basse", "normale": "Normale", "haute": "Haute"}
RESULTS = {"fait": "Fait", "partiel": "Fait partiellement",
           "reporte": "Reporté / non fait"}
MONTHS = {str(m): name for m, name in enumerate(
    ("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
     "août", "septembre", "octobre", "novembre", "décembre"), start=1)}


def _f(name, label, type_="text", **kw):
    field = {"name": name, "label": label, "type": type_}
    field.update(kw)
    return field


def _entities(module_id):
    domain = DOMAINS[module_id]
    return {
        "plans": {
            "table": f"{module_id}_plans", "label": "Plan d'entretien",
            "plural": "Plans d'entretien", "order": "label",
            "columns": ["label", "target", "category",
                        "prochaine_echeance", "statut_echeance",
                        "estimated_cost"],
            "fields": [
                _f("label", "Intitulé du plan", required=True,
                   placeholder="Ex. Entretien annuel, taille de printemps…"),
                _f("target", domain["target_label"], required=True,
                   placeholder=domain["target_placeholder"]),
                _f("category", "Catégorie", "select",
                   options=domain["categories"],
                   default=domain["default_category"]),
                _f("reference", "Marque / modèle / référence (si utile)"),
                _f("mode", "Rythme", "select", options=MODES,
                   default="intervalle"),
                _f("interval_value", "Intervalle (nombre)", "int",
                   placeholder="Ex. 12 pour tous les 12 mois"),
                _f("interval_unit", "Unité de l'intervalle", "select",
                   options=INTERVAL_UNITS, default="mois"),
                _f("interval_km",
                   "Ou intervalle en kilomètres (véhicule, 0 = non)",
                   "int"),
                _f("season_month", "Mois de la saison (si saisonnier)",
                   "select", options={"": "—", **MONTHS}, default=""),
                _f("season_day", "Jour du mois de la saison", "int"),
                _f("start_date",
                   "Première échéance / date de départ", "date"),
                _f("estimated_cost", "Coût estimé par fois (€)",
                   "number"),
                _f("provider", "Prestataire habituel (ou « soi-même »)"),
                _f("priority", "Priorité", "select",
                   options=PRIORITIES, default="normale"),
                _f("active", "Plan actif", "bool", default=1),
                _f("notes", "Notes / consignes", "textarea", wide=True),
            ],
        },
        "realisations": {
            "table": f"{module_id}_realisations",
            "label": "Réalisation", "plural": "Historique",
            "order": "date DESC, id DESC",
            "columns": ["date", "plan_label", "result", "cost",
                        "provider"],
            "fields": [
                _f("plan_id", "Plan concerné", "parent",
                   entity="plans", required=True),
                _f("date", "Date", "date", required=True),
                _f("result", "Résultat", "select", options=RESULTS,
                   default="fait"),
                _f("cost", "Coût (€)", "number"),
                _f("provider", "Prestataire / fait par"),
                _f("km", "Kilométrage relevé (si pertinent)", "int"),
                _f("duration_minutes", "Durée (minutes)", "int"),
                _f("notes", "Résultat / notes", "textarea", wide=True),
            ],
        },
    }


ENTITIES = {module_id: _entities(module_id) for module_id in MODULES}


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


def _decorate(row, entity, plan_labels):
    item = dict(row)
    item["archived"] = bool(item.get("archived"))
    for field in entity["fields"]:
        name = field["name"]
        if field["type"] == "select":
            item[name + "_label"] = field["options"].get(
                str(item.get(name)), item.get(name) or "")
        elif field["type"] == "bool":
            item[name] = bool(item.get(name))
        elif field["type"] == "parent":
            item["plan_label"] = plan_labels.get(item.get(name), "")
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
    plan_labels = {}
    plans_table = ENTITIES[module_id]["plans"]["table"]
    if _table_exists(db, plans_table):
        plan_labels = {
            row["id"]: row.get("label") or f"#{row['id']}"
            for row in _rows(
                db, f"SELECT id, label FROM {plans_table} "
                    "WHERE household_id = ?", (household_id,))}
    return [_decorate(row, entity, plan_labels)
            for row in _rows(db, sql, (household_id,))]


def _validate(db, household_id, module_id, entity_key, data,
              item_id=None):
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
    # Cohérences métier sobres : on refuse l'incomplet, on n'invente rien.
    if entity_key == "plans":
        if values["mode"] == "intervalle" \
                and not values["interval_value"] \
                and not values["interval_km"]:
            raise ValueError(
                "Rythme « intervalle » : indiquez l'intervalle "
                "(nombre et unité, ou kilomètres).")
        if values["mode"] == "saisonnier":
            if not values["season_month"]:
                raise ValueError(
                    "Rythme « saisonnier » : indiquez le mois de la "
                    "saison.")
            if not 1 <= values["season_day"] <= 31:
                raise ValueError(
                    "Rythme « saisonnier » : jour du mois entre 1 "
                    "et 31.")
        if values["mode"] == "manuel" and not values["start_date"]:
            raise ValueError(
                "Rythme « manuel » : indiquez la date de départ "
                "(première échéance).")
    return values


def save_item(db, household_id, module_id, entity_key, data,
              item_id=None):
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


def mark_done(db, household_id, module_id, plan_id, data=None):
    """« Fait » en un geste : crée la réalisation datée du plan."""
    data = data or {}
    plan = next((p for p in list_items(
        db, household_id, module_id, "plans", include_archived=True)
        if p["id"] == plan_id), None)
    if plan is None:
        raise ValueError("Plan introuvable dans ce foyer.")
    return save_item(db, household_id, module_id, "realisations", {
        "plan_id": plan_id,
        "date": data.get("date") or date.today().isoformat(),
        "result": "fait",
        "cost": data.get("cost", plan.get("estimated_cost") or ""),
        "provider": data.get("provider") or plan.get("provider") or "",
        "km": data.get("km", ""),
        "notes": data.get("notes", ""),
    })


# ---------------------------------------------------------------------------
# Prochaine échéance calculée et explicable
# ---------------------------------------------------------------------------

def _add_interval(base, value, unit):
    if unit == "jours":
        return base + timedelta(days=value)
    if unit == "semaines":
        return base + timedelta(weeks=value)
    months = value * (12 if unit == "annees" else 1)
    month_index = base.year * 12 + (base.month - 1) + months
    year, month = divmod(month_index, 12)
    month += 1
    day = min(base.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _season_date(year, month, day):
    return date(year, month,
                min(day, calendar.monthrange(year, month)[1]))


def _fmt(value, digits=2):
    return f"{float(value or 0):,.{digits}f}".replace(",", " ") \
        .replace(".", ",")


def _eur(value):
    return _fmt(value) + " €"


def plan_state(plan, history, today=None):
    """État calculé d'un plan : prochaine échéance + explication.

    ``history`` : réalisations du plan (toutes, triées ou non).
    Seules les réalisations « fait » relancent le rythme ; un
    « partiel » ou un « reporté » est consigné sans décaler
    l'échéance — c'est dit dans l'explication.
    """
    today = today or date.today()
    done = sorted([h for h in history if h.get("result") == "fait"],
                  key=lambda h: (h["date"], h["id"]))
    last = done[-1] if done else None
    last_date = date.fromisoformat(last["date"]) if last else None
    start = date.fromisoformat(plan["start_date"]) \
        if plan.get("start_date") else None
    explain = []
    due = None
    next_km = None
    if not plan.get("active", True) or plan.get("archived"):
        return {"due": "", "next_km": None, "status": "inactif",
                "status_label": "Plan inactif", "days_until": None,
                "last_done": last["date"] if last else "",
                "explain": ["Plan inactif ou archivé : aucune "
                            "échéance n'est calculée ni signalée."]}
    mode = plan.get("mode") or "intervalle"
    if mode == "intervalle":
        if plan.get("interval_value"):
            unit = plan.get("interval_unit") or "mois"
            if last_date:
                due = _add_interval(last_date, plan["interval_value"],
                                    unit)
                explain.append(
                    f"Dernière réalisation « faite » le "
                    f"{last['date']} + intervalle encodé "
                    f"{plan['interval_value']} {unit} = "
                    f"{due.isoformat()}.")
            elif start:
                due = start
                explain.append(
                    f"Aucune réalisation « faite » encodée : la "
                    f"première échéance est la date de départ "
                    f"encodée, {start.isoformat()}. Ensuite, "
                    f"chaque réalisation relancera l'intervalle de "
                    f"{plan['interval_value']} {unit}.")
            else:
                explain.append(
                    "Échéance non calculable : encodez une date de "
                    "départ ou une première réalisation « faite » ; "
                    "rien n'est inventé.")
        if plan.get("interval_km"):
            km_done = [h for h in done if h.get("km")]
            if km_done:
                base_km = km_done[-1]["km"]
                next_km = base_km + plan["interval_km"]
                explain.append(
                    f"Kilométrage : dernière réalisation à "
                    f"{base_km} km + intervalle encodé "
                    f"{plan['interval_km']} km = {next_km} km. "
                    "Sans relevé kilométrique actuel encodé, aucune "
                    "date n'en est déduite.")
            else:
                explain.append(
                    f"Intervalle kilométrique encodé : "
                    f"{plan['interval_km']} km, mais aucune "
                    "réalisation avec kilométrage : le prochain "
                    "seuil n'est pas calculable.")
    elif mode == "saisonnier":
        month = int(plan.get("season_month") or 0)
        day = int(plan.get("season_day") or 1)
        if month:
            explain.append(
                f"Saison encodée : le {day} "
                f"{MONTHS[str(month)]} chaque année"
                + (" (jour ramené au dernier jour du mois les "
                   "années où il n'existe pas)." if day > 28 else "."))
            if last_date:
                candidate = _season_date(last_date.year, month, day)
                # Une réalisation dans les 90 jours précédant
                # l'occurrence la couvre (tailler le 7 mars pour
                # la saison du 10 mars ne laisse pas l'échéance
                # en retard trois jours plus tard).
                if candidate <= last_date + timedelta(days=90):
                    candidate = _season_date(last_date.year + 1,
                                             month, day)
                    if candidate <= last_date + timedelta(days=90):
                        candidate = _season_date(last_date.year + 2,
                                                 month, day)
                due = candidate
                explain.append(
                    f"Dernière réalisation « faite » le "
                    f"{last['date']} : prochaine occurrence de la "
                    f"saison non couverte par cette réalisation "
                    f"(une réalisation dans les 90 jours précédant "
                    f"l'occurrence la couvre) = {due.isoformat()}.")
            elif start:
                candidate = _season_date(start.year, month, day)
                if candidate < start:
                    candidate = _season_date(start.year + 1, month,
                                             day)
                due = candidate
                explain.append(
                    f"Aucune réalisation encodée : première "
                    f"occurrence de la saison à partir de la date "
                    f"de départ {start.isoformat()} = "
                    f"{due.isoformat()}.")
            else:
                due = _season_date(today.year, month, day)
                explain.append(
                    f"Aucune réalisation ni date de départ "
                    f"encodée : échéance = occurrence de cette "
                    f"année, {due.isoformat()}"
                    + (" (déjà passée : en retard, ou encodez une "
                       "date de départ si le plan commence plus "
                       "tard)." if due < today else "."))
    else:  # manuel
        if last_date:
            explain.append(
                f"Rythme manuel : dernière réalisation « faite » "
                f"le {last['date']}, aucune échéance automatique "
                "ensuite. Modifiez la date de départ pour en "
                "programmer une autre.")
        elif start:
            due = start
            explain.append(
                f"Rythme manuel : échéance = date de départ "
                f"encodée, {start.isoformat()}.")
    partials = [h for h in history if h.get("result") != "fait"]
    if partials:
        explain.append(
            f"{len(partials)} réalisation(s) « partiel/reporté » "
            "consignée(s) sans décaler l'échéance : seule une "
            "réalisation « faite » relance le rythme.")
    if due is None:
        status, label, days = "sans_echeance", "Sans échéance calculée", None
    else:
        days = (due - today).days
        if days < 0:
            status = "en_retard"
            label = f"En retard de {-days} jour(s)"
        elif days == 0:
            status, label = "aujourdhui", "Aujourd'hui"
        elif days <= 30:
            status, label = "bientot", f"Dans {days} jour(s)"
        else:
            status, label = "a_venir", f"Dans {days} jours"
    return {"due": due.isoformat() if due else "",
            "next_km": next_km, "status": status,
            "status_label": label, "days_until": days,
            "last_done": last["date"] if last else "",
            "explain": explain}


def _occurrences_per_year(plan):
    mode = plan.get("mode") or "intervalle"
    if mode == "saisonnier":
        return 1.0
    if mode == "intervalle" and plan.get("interval_value"):
        unit = plan.get("interval_unit") or "mois"
        per_year = {"jours": 365.0, "semaines": 52.0,
                    "mois": 12.0, "annees": 1.0}[unit]
        return per_year / plan["interval_value"]
    return 0.0


def plans_with_state(db, household_id, module_id, today=None):
    today = today or date.today()
    plans = list_items(db, household_id, module_id, "plans",
                       include_archived=True)
    history = list_items(db, household_id, module_id, "realisations",
                         include_archived=True)
    by_plan = {}
    for row in history:
        if not row.get("archived"):
            by_plan.setdefault(row["plan_id"], []).append(row)
    for plan in plans:
        state = plan_state(plan, by_plan.get(plan["id"], []), today)
        plan["prochaine_echeance"] = state["due"]
        plan["statut_echeance"] = state["status_label"]
        plan["echeance_detail"] = state
        plan["realisations_count"] = len(by_plan.get(plan["id"], []))
    return plans, history


def summary(db, household_id, module_id, today=None):
    """Cartes chiffrées explicables + prochaines échéances du module."""
    today = today or date.today()
    plans, history = plans_with_state(db, household_id, module_id,
                                      today)
    active = [p for p in plans if p.get("active")
              and not p.get("archived")]
    overdue = [p for p in active
               if p["echeance_detail"]["status"] == "en_retard"]
    soon = [p for p in active
            if p["echeance_detail"]["status"]
            in ("aujourdhui", "bientot")]
    since = (today - timedelta(days=365)).isoformat()
    done_12m = [h for h in history if not h.get("archived")
                and h.get("result") == "fait" and h["date"] >= since]
    cost_12m = money(sum(h["cost"] for h in done_12m))
    annual_estimate = money(sum(
        (p.get("estimated_cost") or 0) * _occurrences_per_year(p)
        for p in active))
    label = LABELS[module_id]
    cards = [{
        "key": f"{module_id}-plans",
        "label": f"Plans actifs — {label}",
        "value": str(len(active)),
        "sub": (f"{len(overdue)} en retard · {len(soon)} sous "
                "30 jours"),
        "explain": [
            f"{len(active)} plan(s) actif(s) non archivé(s), "
            f"{len(overdue)} en retard, {len(soon)} à échéance "
            "aujourd'hui ou sous 30 jours.",
            * [f"En retard : {p['label']} ({p['target']}) — "
               f"échéance {p['prochaine_echeance']}, "
               f"{p['statut_echeance'].lower()}."
               for p in overdue[:12]],
            "Chaque échéance est calculée depuis la dernière "
            "réalisation « faite » ou la saison encodée ; le détail "
            "du calcul est sur chaque plan (bouton « Détail »).",
        ]}, {
        "key": f"{module_id}-couts",
        "label": "Coûts d'entretien",
        "value": _eur(cost_12m),
        "sub": (f"12 derniers mois · estimation annuelle des plans "
                f"{_eur(annual_estimate)}"),
        "explain": [
            f"Réalisé (12 derniers mois) : somme des coûts des "
            f"{len(done_12m)} réalisation(s) « faite(s) » datées "
            f"depuis le {since} = {_eur(cost_12m)}.",
            f"Estimation annuelle : pour chaque plan actif, coût "
            f"estimé par fois × occurrences par an selon le rythme "
            f"encodé (saisonnier = 1/an ; intervalle converti), "
            f"total {_eur(annual_estimate)}. Les plans sans coût "
            "estimé ou sans rythme comptent pour 0 : l'estimation "
            "est un plancher, pas un budget.",
            * [f"{p['label']} ({p['target']}) : "
               f"{_eur(p.get('estimated_cost'))} × "
               f"{_fmt(_occurrences_per_year(p))}/an"
               for p in active
               if p.get("estimated_cost")
               and _occurrences_per_year(p)][:12],
            "Registre de suivi seulement : les opérations du foyer "
            "restent la source des flux, rien n'est additionné au "
            "budget.",
        ]}]
    notes = [DOMAINS[module_id]["note"]]
    if not active:
        notes.append(
            "Aucun plan actif : ajoutez un plan (quoi, sur quoi, à "
            "quel rythme), puis consignez chaque réalisation ; la "
            "prochaine échéance se calcule toute seule.")
    # Aperçu : retards inclus (fenêtre passée d'un an) + 90 jours.
    upcoming = deadlines(db, household_id, module_id,
                         today - timedelta(days=365),
                         today + timedelta(days=90), today=today)
    return {"cards": cards, "notes": notes, "upcoming": upcoming[:12]}


# ---------------------------------------------------------------------------
# Déduplication contre le Lot 5 (Véhicule / Maison, quotidien.py)
# ---------------------------------------------------------------------------

def _normalise(text):
    raw = unicodedata.normalize("NFKD", str(text or "").lower())
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", raw).strip()


# Jetons trop génériques pour identifier un objet : « entretien
# annuel fictif » ne doit pas rapprocher deux objets différents.
_TOKEN_STOPWORDS = {"fictif", "fictive", "entretien", "entretiens",
                    "annuel", "annuelle", "plan", "plans"}


def _tokens(text):
    return {word for word in _normalise(text).split()
            if len(word) > 3 and word not in _TOKEN_STOPWORDS}


def _lot5_deadlines(db, household_id, module_id):
    """Échéances Lot 5 déjà portées : [(date, jetons du libellé)].

    Lecture seule des tables de quotidien.py si elles existent ;
    le plugin concerné n'a pas besoin d'être actif pour dédupliquer
    (la donnée encodée suffit à dire que l'échéance existe déjà).
    """
    found = []
    if module_id == "entretien_vehicule":
        for row in _rows(
                db, "SELECT label, technical_inspection_until, "
                    "next_service_date, tires_next_swap "
                    "FROM vehicule_vehicules WHERE household_id = ? "
                    "AND archived = 0", (household_id,)) \
                if _table_exists(db, "vehicule_vehicules") else []:
            for due in (row["technical_inspection_until"],
                        row["next_service_date"],
                        row["tires_next_swap"]):
                if due:
                    found.append((due, _tokens(row["label"])))
        if _table_exists(db, "vehicule_entretiens"):
            for row in _rows(
                    db, "SELECT e.label, e.next_date, "
                        "v.label AS vehicle_label "
                        "FROM vehicule_entretiens e LEFT JOIN "
                        "vehicule_vehicules v ON v.id = e.vehicle_id "
                        "WHERE e.household_id = ? AND e.archived = 0",
                    (household_id,)):
                if row["next_date"]:
                    found.append((row["next_date"], _tokens(
                        f"{row['label']} {row['vehicle_label'] or ''}")))
    elif module_id in ("entretien_maison", "appareils"):
        if _table_exists(db, "maison_equipements"):
            for row in _rows(
                    db, "SELECT label, warranty_until, "
                        "next_maintenance_date FROM maison_equipements "
                        "WHERE household_id = ? AND archived = 0",
                    (household_id,)):
                for due in (row["warranty_until"],
                            row["next_maintenance_date"]):
                    if due:
                        found.append((due, _tokens(row["label"])))
        if _table_exists(db, "maison_entretiens"):
            for row in _rows(
                    db, "SELECT label, next_date FROM maison_entretiens "
                        "WHERE household_id = ? AND archived = 0",
                    (household_id,)):
                if row["next_date"]:
                    found.append((row["next_date"],
                                  _tokens(row["label"])))
    return found


def _is_lot5_duplicate(plan, due, lot5):
    """Même date + même objet (jeton commun) déjà au Lot 5."""
    plan_tokens = _tokens(f"{plan.get('label', '')} "
                          f"{plan.get('target', '')} "
                          f"{plan.get('category_label', '')}")
    return any(date_ == due and plan_tokens & tokens
               for date_, tokens in lot5)


def deadlines(db, household_id, module_id, start, end, today=None):
    """Fournisseur d'échéances déclaré (Lot 2) : famille du plugin.

    Lecture seule, isolé par foyer ; le Pilotage n'interroge que les
    plugins actifs et n'affiche que les familles adoptées (opt-in).
    Les échéances en retard sont incluses si elles tombent dans la
    fenêtre demandée ; dédupliquées contre le Lot 5.
    """
    today = today or date.today()
    items = []
    start_iso, end_iso = start.isoformat(), end.isoformat()
    plans, _history = plans_with_state(db, household_id, module_id,
                                       today)
    lot5 = _lot5_deadlines(db, household_id, module_id)
    for plan in plans:
        if not plan.get("active") or plan.get("archived"):
            continue
        due = plan["prochaine_echeance"]
        if not due or not start_iso <= due <= end_iso:
            continue
        if _is_lot5_duplicate(plan, due, lot5):
            continue
        state = plan["echeance_detail"]
        detail = " ".join(state["explain"][:2])
        if state["status"] == "en_retard":
            detail = (f"{state['status_label']}. " + detail)
        items.append({
            "key": f"{module_id}:plan:{plan['id']}:{due}",
            "date": due,
            "title": f"{plan['label']} — {plan['target']}",
            "detail": detail,
            "amount": plan.get("estimated_cost") or None,
            "direction": "sortie" if plan.get("estimated_cost")
            else "neutre",
            "family": module_id,
            "view": f"module/{module_id}",
            "action": f"Ouvrir {LABELS[module_id]}",
        })
    items.sort(key=lambda item: (item["date"], item["title"]))
    return items


def milow_summary(db, household_id, module_id, today=None):
    """Résumé lecture seule pour Milow, sources citées par l'assistant."""
    today = today or date.today()
    plans, history = plans_with_state(db, household_id, module_id,
                                      today)
    active = [p for p in plans if p.get("active")
              and not p.get("archived")]
    result = {"lines": [], "table": None}
    if not active:
        return result
    overdue = [p for p in active
               if p["echeance_detail"]["status"] == "en_retard"]
    since = (today - timedelta(days=365)).isoformat()
    cost_12m = money(sum(
        h["cost"] for h in history
        if not h.get("archived") and h.get("result") == "fait"
        and h["date"] >= since))
    result["lines"].append(
        f"{LABELS[module_id]} : {len(active)} plan(s) actif(s), "
        f"{len(overdue)} en retard ; coûts des réalisations "
        f"« faites » des 12 derniers mois : {_eur(cost_12m)}.")
    upcoming = sorted(
        [p for p in active if p["prochaine_echeance"]],
        key=lambda p: p["prochaine_echeance"])
    for plan in upcoming[:6]:
        result["lines"].append(
            f"{plan['label']} ({plan['target']}) : prochaine "
            f"échéance le {plan['prochaine_echeance']} "
            f"({plan['statut_echeance'].lower()})"
            + (f", coût estimé {_eur(plan['estimated_cost'])}"
               if plan.get("estimated_cost") else "")
            + (f", ou à {plan['echeance_detail']['next_km']} km"
               if plan["echeance_detail"].get("next_km") else "")
            + ".")
    result["table"] = {
        "columns": ["Plan", "Concerné", "Prochaine échéance",
                    "État", "Coût estimé"],
        "rows": [[p["label"], p["target"],
                  p["prochaine_echeance"] or "—",
                  p["statut_echeance"],
                  _eur(p["estimated_cost"])
                  if p.get("estimated_cost") else "—"]
                 for p in upcoming[:12]]}
    return result


def payload(db, household_id, module_id, demo_mode=False):
    """Charge utile de l'écran intégré : schéma + lignes + synthèse."""
    plans, history = plans_with_state(db, household_id, module_id)
    rows_by_entity = {"plans": plans, "realisations": history}
    entities = {}
    for key, entity in ENTITIES[module_id].items():
        entities[key] = {
            "label": entity["label"], "plural": entity["plural"],
            "columns": entity["columns"],
            "fields": [dict(field) for field in entity["fields"]],
            "rows": rows_by_entity[key],
        }
    return {
        "demo_mode": bool(demo_mode), "module": module_id,
        "label": LABELS[module_id], "entities": entities,
        "entities_order": list(ENTITIES[module_id].keys()),
        "summary": summary(db, household_id, module_id),
    }


def create_blueprint(context, module_id, base_dir):
    """Routes d'un des quatre plugins : fragment intégré + API JSON.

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
            return jsonify(payload(db, context.household_id(),
                                   module_id,
                                   demo_mode=context.demo_mode()))

    @blueprint.post(f"/api/modules/{module_id}/<entity_key>")
    def create(entity_key):
        return _save(entity_key)

    @blueprint.put(f"/api/modules/{module_id}/<entity_key>/<int:item_id>")
    def update(entity_key, item_id):
        return _save(entity_key, item_id)

    @blueprint.post(
        f"/api/modules/{module_id}/plans/<int:plan_id>/fait")
    def done(plan_id):
        body = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _write_guard(db)
            if blocked:
                return blocked
            try:
                item = mark_done(db, context.household_id(), module_id,
                                 plan_id, body)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            _audit(db, "creation", "realisations", item["id"],
                   item.get("plan_label") or "")
            db.commit()
            return jsonify({"item": item}), 201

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
                if not archive_item(db, context.household_id(),
                                    module_id, entity_key, item_id,
                                    archived):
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
