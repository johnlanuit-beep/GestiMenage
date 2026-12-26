#!/usr/bin/env python3
"""Génère l’analyse fonctionnelle de GestiMénage (Markdown + PDF).

Le script :

1. lit le code source (`app.py`, `templates/index.html`, `static/js/app.js`,
   `tests/test_app.py`, `tests/test_docs.py`, `tests/test_demo.py`) ;
2. met à jour les blocs automatiques du document
   `docs/ANALYSE-FONCTIONNELLE.md` (constats, écrans, tables SQL, catégories,
   variables de courriers, routes API, catalogue des tests) ;
3. fabrique le PDF `docs/ANALYSE-FONCTIONNELLE.pdf` avec sommaire et signets.

Utilisation :

    python tools/generer_analyse.py          # met à jour le Markdown et le PDF
    python tools/generer_analyse.py --check  # vérifie la synchronisation (code retour 1 sinon)

Dépendance PDF : `reportlab` (voir `requirements-docs.txt`).
"""

from __future__ import annotations

import argparse
import ast
import html
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_FILE = ROOT / "app.py"
INDEX_FILE = ROOT / "templates" / "index.html"
APP_JS_FILE = ROOT / "static" / "js" / "app.js"
APP_CSS_FILE = ROOT / "static" / "css" / "app.css"
TESTS_FILE = ROOT / "tests" / "test_app.py"
DOCS_TESTS_FILE = ROOT / "tests" / "test_docs.py"
DEMO_TESTS_FILE = ROOT / "tests" / "test_demo.py"
OUTILS_TESTS_FILE = ROOT / "tests" / "test_outils.py"
MULTI_TESTS_FILE = ROOT / "tests" / "test_multiclient.py"
MD_PATH = ROOT / "docs" / "ANALYSE-FONCTIONNELLE.md"
PDF_PATH = ROOT / "docs" / "ANALYSE-FONCTIONNELLE.pdf"


# ---------------------------------------------------------------------------
# Lecture du code source
# ---------------------------------------------------------------------------

def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _constants(source: str) -> dict:
    """Constantes littérales de niveau module (listes, dicts, chaînes, entiers).

    Les valeurs qui référencent une autre constante déjà lue (ex. un modèle de
    courrier qui utilise `_RENON_LETTER_BODY`) sont résolues en substituant les
    noms connus avant l’évaluation.
    """
    try:
        tree = ast.parse(source, filename=str(APP_FILE))
    except SyntaxError:
        return {}
    result: dict = {}

    class _SubstituteNames(ast.NodeTransformer):
        def visit_Name(self, node: ast.Name):
            if node.id in result:
                return ast.Constant(value=result[node.id])
            return node

    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
            continue
        name = node.targets[0].id
        try:
            result[name] = ast.literal_eval(node.value)
            continue
        except (ValueError, SyntaxError):
            pass
        try:
            resolved = _SubstituteNames().visit(ast.parse(ast.unparse(node.value), mode="eval")).body
            result[name] = ast.literal_eval(resolved)
        except (ValueError, SyntaxError, TypeError, KeyError):
            continue
    return result


def _routes(source: str) -> list[dict]:
    """Routes Flask dans l’ordre du fichier : méthode, chemin, fonction, docstring."""
    tree = ast.parse(source, filename=str(APP_FILE))
    found: list[tuple[int, dict]] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                continue
            if not (isinstance(decorator.func.value, ast.Name) and decorator.func.value.id == "app"):
                continue
            attr = decorator.func.attr
            if attr not in ("get", "post", "put", "patch", "delete", "route"):
                continue
            if not decorator.args or not isinstance(decorator.args[0], ast.Constant) or not isinstance(decorator.args[0].value, str):
                continue
            path = decorator.args[0].value
            methods = [attr.upper()]
            if attr == "route":
                methods = []
                for keyword in decorator.keywords:
                    if keyword.arg == "methods" and isinstance(keyword.value, (ast.List, ast.Tuple)):
                        methods = [str(item.value).upper() for item in keyword.value.elts if isinstance(item, ast.Constant)]
                methods = methods or ["GET"]
            doc = ast.get_docstring(node) or ""
            first_line = doc.strip().splitlines()[0].strip() if doc.strip() else ""
            for method in methods:
                found.append((node.lineno, {
                    "method": method, "path": path, "handler": node.name,
                    "doc": first_line, "line": node.lineno,
                }))
    found.sort(key=lambda item: item[0])
    return [item[1] for item in found]


def _tables(source: str) -> list[dict]:
    """Tables SQL et colonnes déclarées dans `init_db`."""
    tables: list[dict] = []
    for match in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\s*\);", source, re.S):
        name, body = match.group(1), match.group(2)
        columns: list[str] = []
        relations: list[str] = []
        constraints: list[str] = []
        for raw_line in body.splitlines():
            line = raw_line.strip().rstrip(",")
            if not line:
                continue
            upper = line.upper()
            if upper.startswith("UNIQUE"):
                constraints.append("unicité " + line[line.find("("):] if "(" in line else "contrainte d’unicité")
                continue
            if upper.startswith(("PRIMARY KEY", "CHECK", "FOREIGN KEY", "CONSTRAINT")):
                continue
            column = line.split()[0]
            columns.append(column)
            if "PRIMARY KEY" in upper:
                constraints.insert(0, f"{column} : clé primaire")
            reference = re.search(r"REFERENCES\s+(\w+)", line)
            if reference:
                relations.append(f"{column} → {reference.group(1)}")
            if "UNIQUE" in upper:
                constraints.append(f"{column} unique")
        tables.append({
            "name": name,
            "columns": columns,
            "relations": relations,
            "constraints": constraints,
        })
    # Colonnes ajoutées aux tables existantes par migration (`ensure_column`).
    ensured: dict[str, list[str]] = {}
    for match in re.finditer(r'ensure_column\(\s*db\s*,\s*"(\w+)"\s*,\s*"(\w+)"', source):
        table_name, column = match.group(1), match.group(2)
        ensured.setdefault(table_name, [])
        if column not in ensured[table_name]:
            ensured[table_name].append(column)
    for table in tables:
        for column in ensured.get(table["name"], []):
            if column not in table["columns"]:
                table["columns"].append(column)
    return tables


def _views(template: str, app_js: str) -> list[dict]:
    """Vues de la page unique : identifiant, en-tête et libellé de navigation."""
    labels: dict[str, str] = {}
    labels_match = re.search(r"const labels = \{([^}]*)\}", app_js)
    if labels_match:
        for key, value in re.findall(r"(\w+):'((?:[^'\\]|\\.)*)'", labels_match.group(1)):
            labels[key] = value.replace("\\'", "'")
    views: list[dict] = []
    for match in re.finditer(r'id="view-([\w-]+)"', template):
        slug = match.group(1)
        window = template[match.start():match.start() + 1600]
        eyebrow = re.search(r'<p class="eyebrow">(.*?)</p>', window)
        title = re.search(r"<h1>(.*?)</h1>", window)
        subtitle = re.search(r'<p class="page-subtitle">(.*?)</p>', window)
        views.append({
            "slug": slug,
            "label": html.unescape(labels.get(slug, "—")),
            "eyebrow": html.unescape(eyebrow.group(1).strip()) if eyebrow else "",
            "title": html.unescape(title.group(1).strip()) if title else "",
            "subtitle": html.unescape(subtitle.group(1).strip()) if subtitle else "",
        })
    return views


def _tests(source: str) -> list[dict]:
    """Tests unitaires déclarés dans `tests/test_app.py`."""
    tests: list[dict] = []
    current_class = ""
    for line in source.splitlines():
        class_match = re.match(r"^class (\w+)\(", line)
        if class_match:
            current_class = class_match.group(1)
            continue
        method_match = re.match(r"^\s+def (test_\w+)\(", line)
        if method_match:
            tests.append({"class": current_class, "name": method_match.group(1)})
    return tests


def _letter_variables(constants: dict) -> list[dict]:
    """Variables {token} utilisées dans les modèles de courriers, avec leurs usages."""
    labels: dict[str, str] = {}
    for entry in constants.get("RENTAL_LETTER_PLACEHOLDERS", []) or []:
        if isinstance(entry, dict) and "token" in entry:
            labels[str(entry["token"]).strip("{}")] = str(entry.get("label") or "")
    templates = constants.get("DEFAULT_RENTAL_LETTER_TEMPLATES", {}) or {}
    usage: dict[str, list[str]] = {}
    for key, model in templates.items():
        if not isinstance(model, dict):
            continue
        text = f"{model.get('subject', '')}\n{model.get('body', '')}"
        for token in re.findall(r"\{([a-z_]+)\}", text):
            usage.setdefault(token, [])
            if key not in usage[token]:
                usage[token].append(key)
    names = list(labels.keys()) + sorted(name for name in usage if name not in labels)
    title_by_key = {
        "relance": "Relance",
        "mise_en_demeure": "Mise en demeure",
        "renon_vente": "Congé — Vente",
        "renon_travaux": "Congé — Travaux",
    }
    result: list[dict] = []
    for name in names:
        used = ", ".join(title_by_key.get(key, key) for key in usage.get(name, [])) or "—"
        result.append({"token": "{" + name + "}", "label": labels.get(name, "—"), "used": used})
    return result


def _route_role(route: dict) -> str:
    """Rôle fonctionnel d’une route : docstring, table de correspondance, sinon heuristique."""
    if route["doc"]:
        return route["doc"]
    key = (route["method"], route["path"])
    if key in ROUTE_ROLES:
        return ROUTE_ROLES[key]
    handler = route["handler"]
    for prefix, label in (
        ("list_", "Liste les éléments"), ("create_", "Crée un élément"), ("update_", "Met à jour un élément"),
        ("delete_", "Supprime un élément"), ("get_", "Consulte un élément"), ("set_", "Définit un réglage"),
        ("reorder_", "Réordonne les éléments"), ("save_", "Enregistre un élément"),
    ):
        if handler.startswith(prefix):
            return label
    return "Point d’entrée API"


def collect_info() -> dict:
    app_source = _read(APP_FILE)
    template = _read(INDEX_FILE)
    app_js = _read(APP_JS_FILE)
    tests_source = _read(TESTS_FILE)
    docs_tests_source = _read(DOCS_TESTS_FILE)
    demo_tests_source = _read(DEMO_TESTS_FILE)
    outils_tests_source = _read(OUTILS_TESTS_FILE)
    multi_tests_source = _read(MULTI_TESTS_FILE)
    constants = _constants(app_source)
    routes = _routes(app_source)
    tables = _tables(app_source)
    views = _views(template, app_js)
    tests = (_tests(tests_source) + _tests(docs_tests_source) + _tests(demo_tests_source)
             + _tests(outils_tests_source) + _tests(multi_tests_source))
    return {
        "constants": constants,
        "routes": routes,
        "tables": tables,
        "views": views,
        "tests": tests,
        "lines": {
            "app.py": len(app_source.splitlines()),
            "static/js/app.js": len(app_js.splitlines()),
            "templates/index.html": len(template.splitlines()),
            "static/css/app.css": len(_read(APP_CSS_FILE).splitlines()),
            "tests/": (len(tests_source.splitlines()) + len(docs_tests_source.splitlines())
                      + len(demo_tests_source.splitlines()) + len(outils_tests_source.splitlines())
                      + len(multi_tests_source.splitlines())),
        },
    }


# ---------------------------------------------------------------------------
# Rendu des blocs automatiques (Markdown)
# ---------------------------------------------------------------------------

def render_constats(info: dict) -> str:
    tables = info["tables"]
    columns = sum(len(table["columns"]) for table in tables)
    categories = info["constants"].get("DEFAULT_CATEGORIES", {}) or {}
    leave = sum(len(values) for values in categories.values())
    routes = info["routes"]
    lines = info["lines"]
    letters = info["constants"].get("DEFAULT_RENTAL_LETTER_TEMPLATES", {}) or {}
    variables = info["constants"].get("RENTAL_LETTER_PLACEHOLDERS", []) or []
    rows = [
        ("Écrans de l’application", len(info["views"])),
        ("Routes HTTP / API", len(routes)),
        ("Tables SQL", len(tables)),
        ("Colonnes SQL", columns),
        ("Natures par défaut", f"{leave} ({len(categories.get('income', []))} recettes, {len(categories.get('expense', []))} dépenses)"),
        ("Modèles de courriers de location", len(letters)),
        ("Variables de courriers", len(variables)),
        ("Tests automatisés", len(info["tests"])),
        ("Tolérance de retard de loyer", f"{info['constants'].get('RENT_REMINDER_GRACE_BUSINESS_DAYS', 5)} jours ouvrables"),
        ("Ligne de paiement proposée avant l’échéance", f"{info['constants'].get('RENT_PAYMENT_LINE_BUSINESS_DAYS_BEFORE', 3)} jours ouvrables"),
        ("Base par défaut de l’indice santé", str(info["constants"].get("HEALTH_INDEX_BASE_DEFAULT", 2013))),
        ("Durée maximale d’un renting", f"{info['constants'].get('LOAN_RENTING_MAX_MONTHS', 60)} mois"),
        ("Lignes de code", " · ".join(f"`{name}` : {count}" for name, count in lines.items())),
    ]
    out = ["| Indicateur | Valeur |", "| --- | --- |"]
    out += [f"| {label} | {value} |" for label, value in rows]
    return "\n".join(out)


def render_views(info: dict) -> str:
    out = ["| Écran | Identifiant | En-tête |", "| --- | --- | --- |"]
    for view in info["views"]:
        header = " · ".join(part for part in (view["eyebrow"], view["title"], view["subtitle"]) if part)
        if len(header) > 190:
            header = header[:187].rstrip() + "…"
        out.append(f"| **{view['label']}** | `view-{view['slug']}` | {header} |")
    return "\n".join(out)


def render_categories(info: dict) -> str:
    categories = info["constants"].get("DEFAULT_CATEGORIES", {}) or {}
    out = []
    out.append("**Recettes** : " + ", ".join(f"`{name}`" for name in categories.get("income", [])) + ".")
    out.append("")
    out.append("**Dépenses** : " + ", ".join(f"`{name}`" for name in categories.get("expense", [])) + ".")
    return "\n".join(out)


TABLE_ROLES = {
    "members": "Membres du foyer (identité, situation sociale, revenus)",
    "member_social_events": "Parcours de vie des membres (scolarité, professionnel, projets)",
    "member_languages": "Langues des membres et niveau CECRL",
    "savings_accounts": "Comptes courants, épargne et placements",
    "properties": "Biens immobiliers",
    "property_owners": "Copropriétaires d’un bien (N—N membres / biens)",
    "property_tenancies": "Baux et locataires (actuels et historique)",
    "recurring": "Modèles de récurrences (mensuelles ou ponctuelles)",
    "transactions": "Opérations (recettes, dépenses, transferts internes)",
    "allocations": "Ventilation des opérations par nature",
    "month_balances": "Montant sur compte au 1er de chaque mois",
    "app_settings": "Réglages clé/valeur de l’application",
    "rent_payments": "Paiements de loyer par bien, bail et mois",
    "rent_year_archives": "Archives annuelles des loyers",
    "loans": "Emprunts et rentings financiers",
    "loan_payments": "Versements et loyers de leasing",
    "household_projects": "Projets du ménage et des membres (budget, priorité, date cible, seuil de dépassement)",
    "project_steps": "Étapes et phases ordonnées d’un projet",
    "project_events": "Journal de suivi d’un projet (lancement, gel, reprise, réalisation, arrêt, réouverture)",
    "project_links": "Éléments créés depuis un projet par l’automatisation (bien, emprunt, voyage, compte)",
    "trips": "Voyages du ménage et des membres (destination, dates, budget, statut)",
    "household_pets": "Animaux domestiques du foyer (espèce, nom, âge, photo, rattachement)",
    "health_practitioners": "Praticiens de la famille (médecin traitant, spécialistes, kinésithérapeute…)",
    "health_records": "Ligne du temps médicale par membre (pathologies, traitements, hospitalisations, suivis)",
    "insurance_companies": "Compagnies d’assurance, courtiers et agences du ménage",
    "insurance_policies": "Polices d’assurance du ménage ou d’un membre (prime, fréquence, couverture, statut)",
    "insurance_policy_history": "Historique d’une police (avenants, renouvellements, sinistres, résiliation)",
    "leisure_activities": "Loisirs, abonnements et activités du ménage ou d’un membre (coût, lieu, budget)",
    "leisure_history": "Historique d’une activité (inscription, renouvellement, changement de tarif, fin)",
    "household_events": "Évènements de vie du foyer (arrivées, naissances, mariages, départs, décès…)",
}


def render_tables(info: dict) -> str:
    out = ["| Table | Rôle | Colonnes | Relations et contraintes |", "| --- | --- | --- | --- |"]
    for table in info["tables"]:
        role = TABLE_ROLES.get(table["name"], "Table du modèle (à documenter)")
        columns = ", ".join(f"`{name}`" for name in table["columns"])
        constraints = table["relations"] + table["constraints"]
        constraint_text = "; ".join(constraints) if constraints else "—"
        out.append(f"| `{table['name']}` | {role} | {columns} | {constraint_text} |")
    return "\n".join(out)


ROUTE_GROUPS = [
    ("Application et amorçage", lambda path: path in ("/", "/api/bootstrap")),
    ("Authentification et session", lambda path: path.startswith(("/login", "/auth/", "/api/auth/"))),
    ("Tableau de bord et bilan", lambda path: path in ("/api/dashboard", "/api/month-summary", "/api/month-opening")),
    ("Opérations", lambda path: path.startswith("/api/transactions") or path == "/api/transaction-options"),
    ("Récurrences", lambda path: path.startswith("/api/recurring")),
    ("Membres et comptes", lambda path: path.startswith(("/api/members", "/api/member-social-events", "/api/member-languages", "/api/savings", "/api/pets")) or path.startswith("/api/social")),
    ("Locations et rentes", lambda path: any(
        marker in path for marker in ("/tenancy", "/tenancies", "/rentals", "/rent-payments", "/rent-archives", "/letter")
    ) and path.startswith("/api/properties") or path.startswith("/api/rentals") or path.startswith("/api/rent-payments")),
    ("Patrimoine et marché", lambda path: path.startswith(("/api/properties", "/api/geocode", "/api/market"))),
    ("Emprunts", lambda path: path.startswith(("/api/loans", "/api/loan-payments"))),
    ("Projets du ménage et des membres", lambda path: path.startswith(("/api/projects", "/api/project-steps"))),
    ("Voyages", lambda path: path.startswith("/api/trips")),
    ("Santé", lambda path: path.startswith("/api/health/")),
    ("Assurances", lambda path: path.startswith("/api/insurance")),
    ("Loisirs et activités", lambda path: path.startswith(("/api/leisures", "/api/leisure-history"))),
    ("Vie du foyer", lambda path: path.startswith("/api/household-events")),
    ("Alertes système", lambda path: path == "/api/alerts"),
    ("Import Excel", lambda path: path.startswith("/api/import")),
    ("Indice santé", lambda path: path.startswith("/api/health-index")),
    ("Paramètres et e-mail", lambda path: path.startswith("/api/settings")),
    ("Sauvegarde et restauration", lambda path: path.startswith("/api/backup")),
    ("Support et tickets", lambda path: path.startswith("/api/support")),
    ("Centre d’aide et journal des versions", lambda path: path in ("/api/aide", "/api/nouveautes")),
    ("Administration des espaces", lambda path: path == "/admin" or path.startswith("/api/admin")),
]

ROUTE_ROLES = {
    ("GET", "/"): "Page unique de l’application (HTML)",
    ("GET", "/api/bootstrap"): "Données initiales : années, membres, comptes, natures, mois en cours (selon le jour pivot), mois préparé, session",
    ("GET", "/api/dashboard"): "Vue d’ensemble par période (année, semestre, trimestre, mois), avec l’avis et les conseils de l’assistant budget",
    ("GET", "/api/alerts"): "Alertes système calculées à la demande (gravité, type, détail, écran concerné)",
    ("GET", "/api/month-summary"): "Bilan du mois (entrées, dépenses, solde, comparaison, transferts, série annuelle)",
    ("PUT", "/api/month-opening"): "Définit ou modifie le montant sur compte d’un mois",
    ("GET", "/api/transactions"): "Liste les opérations (filtres année, mois, type, nature, origine)",
    ("POST", "/api/transactions"): "Crée une opération ou un transfert interne",
    ("PUT", "/api/transactions/<int:transaction_id>/account"): "Réaffecte le compte d’une opération",
    ("DELETE", "/api/transactions/<int:transaction_id>"): "Supprime une opération et sa ventilation",
    ("POST", "/api/transactions/<int:transaction_id>/to-recurring"): "Transforme une opération en récurrence mensuelle automatique",
    ("GET", "/api/recurring"): "Liste les modèles récurrents",
    ("POST", "/api/recurring"): "Crée un modèle récurrent",
    ("PUT", "/api/recurring/<int:recurring_id>"): "Modifie un modèle récurrent (les occurrences existantes ne changent pas)",
    ("DELETE", "/api/recurring/<int:recurring_id>"): "Supprime un modèle récurrent (les occurrences restent)",
    ("POST", "/api/recurring/generate"): "Génère les occurrences d’un mois, d’un trimestre ou d’une année (confirmation des conflits)",
    ("POST", "/api/recurring/auto-run"): "Crée les occurrences « Auto » du mois demandé (idempotent)",
    ("GET", "/api/members"): "Liste les membres actifs avec leur situation sociale et leur parcours",
    ("PUT", "/api/members/order"): "Enregistre l’ordre des membres",
    ("POST", "/api/members"): "Crée un membre (identité et situation sociale)",
    ("PUT", "/api/members/<int:member_id>"): "Modifie un membre (identité et situation sociale)",
    ("DELETE", "/api/members/<int:member_id>"): "Archive un membre (et ses comptes, copropriétés) et laisse une trace dans les évènements du foyer",
    ("POST", "/api/members/<int:member_id>/social-events"): "Ajoute une étape de parcours (formation, poste, projet)",
    ("PUT", "/api/member-social-events/<int:event_id>"): "Modifie une étape de parcours",
    ("DELETE", "/api/member-social-events/<int:event_id>"): "Supprime une étape de parcours",
    ("GET", "/api/members/<int:member_id>/cv"): "Génère le CV du membre (sections classiques + Markdown)",
    ("POST", "/api/members/<int:member_id>/languages"): "Ajoute une langue au membre (niveau CECRL)",
    ("PUT", "/api/member-languages/<int:language_id>"): "Modifie une langue du membre",
    ("DELETE", "/api/member-languages/<int:language_id>"): "Supprime une langue du membre",
    ("GET", "/api/social/reference"): "Salaires médians de référence (Belgique et Union européenne, Eurostat)",
    ("POST", "/api/social/reference/refresh"): "Actualise les salaires médians de référence depuis Eurostat",
    ("POST", "/api/social/salary-conversion"): "Assistant de calcul brut ↔ net (modèle belge simplifié)",
    ("GET", "/api/savings"): "Liste les comptes actifs",
    ("PUT", "/api/savings/operations"): "Désigne les comptes des opérations du ménage et le compte par défaut",
    ("PUT", "/api/savings/order"): "Enregistre l’ordre des comptes d’un propriétaire",
    ("POST", "/api/savings"): "Crée un compte",
    ("PUT", "/api/savings/<int:savings_id>"): "Modifie un compte",
    ("DELETE", "/api/savings/<int:savings_id>"): "Archive un compte",
    ("GET", "/api/properties/<int:property_id>/tenancies"): "Liste les baux d’un bien (locataire actuel et historique)",
    ("PUT", "/api/properties/<int:property_id>/tenancy"): "Enregistre ou modifie le locataire actuel et le bail",
    ("POST", "/api/properties/<int:property_id>/tenancy/exit"): "Enregistre la sortie du locataire (passage à l’historique)",
    ("GET", "/api/rentals"): "Liste les biens en location avec alertes et échéances",
    ("GET", "/api/properties/<int:property_id>/rent-payments"): "Historique des paiements de loyer d’un bien",
    ("POST", "/api/properties/<int:property_id>/rent-payments"): "Enregistre le paiement de loyer d’un mois",
    ("PUT", "/api/rent-payments/<int:payment_id>"): "Modifie un paiement de loyer",
    ("DELETE", "/api/rent-payments/<int:payment_id>"): "Supprime un paiement de loyer",
    ("GET", "/api/properties/<int:property_id>/letter"): "Prépare un courrier de location (relance, mise en demeure, congé)",
    ("POST", "/api/properties/<int:property_id>/letter/send"): "Envoie un courrier de location par e-mail au locataire",
    ("GET", "/api/properties"): "Liste les biens actifs avec leurs estimations",
    ("POST", "/api/properties"): "Crée un bien",
    ("PUT", "/api/properties/<int:property_id>"): "Modifie un bien",
    ("DELETE", "/api/properties/<int:property_id>"): "Archive un bien",
    ("POST", "/api/geocode"): "Géocode une adresse (OpenStreetMap / Nominatim)",
    ("POST", "/api/properties/market-estimate"): "Calcule une estimation de marché indicative pour un bien",
    ("GET", "/api/market/status"): "État et fraîcheur des données de marché Statbel",
    ("POST", "/api/import/preview"): "Analyse un classeur Excel et produit l’aperçu d’import",
    ("POST", "/api/import/commit"): "Confirme l’import Excel (création des opérations)",
    ("GET", "/api/health-index/latest"): "Dernier indice santé Statbel (cache 7 jours)",
    ("GET", "/api/settings"): "Lit les réglages (thème, palette, e-mail sans mot de passe, courriers, jour pivot, natures, connexion, sauvegarde)",
    ("PUT", "/api/settings"): "Met à jour les réglages (thème, palette, e-mail, courriers, jour pivot, natures, sauvegarde automatique)",
    ("POST", "/api/settings/email/test"): "Envoie un e-mail de test avec la configuration SMTP",
    ("GET", "/api/loans"): "Liste les emprunts avec leur suivi (capital restant, progression)",
    ("GET", "/api/loans/<int:loan_id>"): "Détail d’un emprunt, échéancier et versements",
    ("POST", "/api/loans"): "Crée un emprunt (crédit ou renting financier)",
    ("PUT", "/api/loans/<int:loan_id>"): "Modifie un emprunt",
    ("DELETE", "/api/loans/<int:loan_id>"): "Supprime un emprunt et ses versements",
    ("POST", "/api/loans/<int:loan_id>/payments"): "Enregistre un versement ou un loyer de renting",
    ("PUT", "/api/loan-payments/<int:payment_id>"): "Modifie un versement",
    ("DELETE", "/api/loan-payments/<int:payment_id>"): "Supprime un versement",
    ("GET", "/api/projects"): "Liste les projets du ménage et des membres (budget consommé, seuil de dépassement, adéquation)",
    ("GET", "/api/projects/<int:project_id>"): "Détail d’un projet avec ses étapes et l’assistant d’adéquation",
    ("POST", "/api/projects"): "Crée un projet (commun au foyer ou individuel), avec son budget et sa date cible",
    ("PUT", "/api/projects/<int:project_id>"): "Modifie un projet",
    ("DELETE", "/api/projects/<int:project_id>"): "Supprime un projet et ses étapes",
    ("POST", "/api/projects/<int:project_id>/steps"): "Ajoute une étape ou une phase au projet",
    ("PUT", "/api/project-steps/<int:step_id>"): "Modifie une étape de projet (avancement, date, montant)",
    ("DELETE", "/api/project-steps/<int:step_id>"): "Supprime une étape de projet",
    ("POST", "/api/projects/<int:project_id>/status"): "Fait avancer le suivi d’un projet : lancer, geler, reprendre, réaliser, arrêter (motif facultatif) ou rouvrir",
    ("POST", "/api/projects/<int:project_id>/automate"): "Crée préremplis l’élément lié au projet (bien, emprunt, voyage, compte d’épargne) et le rattache au projet",
    ("GET", "/api/trips"): "Liste les voyages du ménage et des membres (durée, budget, périmètre)",
    ("POST", "/api/trips"): "Crée un voyage",
    ("PUT", "/api/trips/<int:trip_id>"): "Modifie un voyage",
    ("DELETE", "/api/trips/<int:trip_id>"): "Supprime un voyage",
    ("GET", "/api/pets"): "Liste les animaux domestiques du foyer (espèce, âge, photo, membre)",
    ("POST", "/api/pets"): "Ajoute un animal du foyer (espèce parmi la liste fermée)",
    ("PUT", "/api/pets/<int:pet_id>"): "Modifie un animal (identité, photo, rattachement)",
    ("DELETE", "/api/pets/<int:pet_id>"): "Supprime un animal du foyer",
    ("GET", "/api/health/practitioners"): "Liste les praticiens de la famille (spécialité, coordonnées, nombre d’entrées)",
    ("POST", "/api/health/practitioners"): "Ajoute un praticien à l’annuaire médical",
    ("PUT", "/api/health/practitioners/<int:practitioner_id>"): "Modifie un praticien",
    ("DELETE", "/api/health/practitioners/<int:practitioner_id>"): "Retire un praticien (les entrées du suivi sont conservées)",
    ("GET", "/api/health/records"): "Ligne du temps médicale (filtre facultatif par membre), suivis en cours d’abord",
    ("POST", "/api/health/records"): "Ajoute une entrée médicale (pathologie, maladie, traitement, hospitalisation, vaccination…)",
    ("PUT", "/api/health/records/<int:record_id>"): "Modifie une entrée médicale",
    ("DELETE", "/api/health/records/<int:record_id>"): "Supprime une entrée médicale",
    ("GET", "/api/insurance/companies"): "Liste les compagnies, courtiers et agences du ménage",
    ("POST", "/api/insurance/companies"): "Ajoute une société d’assurance",
    ("PUT", "/api/insurance/companies/<int:company_id>"): "Modifie une société d’assurance",
    ("DELETE", "/api/insurance/companies/<int:company_id>"): "Retire une société de l’annuaire (les polices sont conservées)",
    ("GET", "/api/insurance/policies"): "Liste les polices avec équivalent mensuel, annuel et historique",
    ("POST", "/api/insurance/policies"): "Crée une police d’assurance (ménage ou membre)",
    ("PUT", "/api/insurance/policies/<int:policy_id>"): "Modifie une police d’assurance",
    ("DELETE", "/api/insurance/policies/<int:policy_id>"): "Supprime une police et son historique",
    ("POST", "/api/insurance/policies/<int:policy_id>/history"): "Ajoute un évènement à l’historique d’une police (avenant, renouvellement, sinistre…)",
    ("PUT", "/api/insurance/policy-history/<int:history_id>"): "Modifie un évènement de l’historique d’une police",
    ("DELETE", "/api/insurance/policy-history/<int:history_id>"): "Supprime un évènement de l’historique d’une police",
    ("GET", "/api/insurance/overview"): "Vue d’ensemble des assurances : primes par type et par membre, dépenses enregistrées",
    ("GET", "/api/leisures"): "Liste les activités et abonnements du ménage et des membres",
    ("POST", "/api/leisures"): "Crée une activité ou un abonnement",
    ("PUT", "/api/leisures/<int:activity_id>"): "Modifie une activité ou un abonnement",
    ("DELETE", "/api/leisures/<int:activity_id>"): "Supprime une activité et son historique",
    ("POST", "/api/leisures/<int:activity_id>/history"): "Ajoute un évènement à l’historique d’une activité",
    ("PUT", "/api/leisure-history/<int:history_id>"): "Modifie un évènement de l’historique d’une activité",
    ("DELETE", "/api/leisure-history/<int:history_id>"): "Supprime un évènement de l’historique d’une activité",
    ("GET", "/api/leisures/overview"): "Vue d’ensemble des loisirs : coût mensuel, budget, dépenses enregistrées",
    ("GET", "/api/household-events"): "Liste les évènements de vie du foyer (heureux, neutres, tristes)",
    ("POST", "/api/household-events"): "Ajoute un évènement de vie du ménage",
    ("PUT", "/api/household-events/<int:event_id>"): "Modifie un évènement de vie du ménage",
    ("DELETE", "/api/household-events/<int:event_id>"): "Supprime un évènement de vie du ménage",
    ("POST", "/api/members/<int:member_id>/departure"): "Fait quitter un membre (études, séparation, décès…) : archive ses comptes et consigne l’évènement",
    ("GET", "/login"): "Écran de connexion, de première configuration ou d’entrée en démo",
    ("POST", "/auth/setup"): "Première configuration : code serveur + mot de passe",
    ("POST", "/auth/login"): "Connexion par mot de passe",
    ("POST", "/auth/demo"): "Connexion de démonstration (login « Ghest ») : consultation seule de la base fictive, sans mot de passe",
    ("POST", "/auth/logout"): "Déconnexion",
    ("GET", "/auth/google/start"): "Départ du flux Google (état + PKCE)",
    ("GET", "/auth/google/callback"): "Retour de Google : vérification et ouverture de session",
    ("PUT", "/api/auth/google"): "Configure ou désactive la connexion Google",
    ("PUT", "/api/auth/password"): "Définit ou change le mot de passe de secours",
    ("POST", "/auth/demande"): "Demande d’ouverture d’un espace depuis l’écran de connexion (aucun accès créé)",
    ("GET", "/api/support/tickets"): "Liste les tickets de l’espace courant, avec compteurs et métadonnées (natures, impacts, urgences, transitions)",
    ("POST", "/api/support/tickets"): "Ouvre un ticket d’assistance (priorité calculée selon nature, impact et urgence)",
    ("GET", "/api/support/tickets/<int:ticket_id>"): "Fil d’un ticket de l’espace courant (les notes internes sont masquées)",
    ("POST", "/api/support/tickets/<int:ticket_id>/messages"): "Ajoute une réponse du client au ticket",
    ("POST", "/api/support/tickets/<int:ticket_id>/statut"): "Fait évoluer le ticket selon les transitions autorisées au client (confirmer, rouvrir)",
    ("GET", "/api/nouveautes"): "Journal des versions livré avec l’application (nouveautés, améliorations, correctifs)",
    ("GET", "/api/aide"): "Centre d’aide client (sections, sommaire et contenu HTML)",
    ("GET", "/admin"): "Console d’administration de l’installation (super-admin uniquement)",
    ("POST", "/api/admin/entrer-espace"): "Ouvre l’espace ménage du super-admin ou son espace d’origine",
    ("GET", "/api/admin/overview"): "Tableau de bord de l’installation : espaces, comptes, demandes, tickets, facturation",
    ("GET", "/api/admin/espaces"): "Liste les espaces clients avec abonnement, facturation et statistiques d’usage",
    ("POST", "/api/admin/espaces"): "Crée un espace client : base SQLite dédiée, sauvegardes et compte gestionnaire",
    ("POST", "/api/admin/espaces/<cle>/statut"): "Active ou suspend un espace (la suspension ferme toutes ses sessions)",
    ("GET", "/api/admin/espaces/<cle>/facturation"): "Tuile d’abonnement d’un espace : abonnement, historique des tarifs, échéancier, paiements et relances",
    ("POST", "/api/admin/espaces/<cle>/abonnement"): "Enregistre l’abonnement en une fois (formule, montant, cycle, début, échéance, statut, mode de paiement, communication, notes) ; un montant modifié crée une période tarifaire",
    ("POST", "/api/admin/espaces/<cle>/versements"): "Enregistre un paiement (date, montant, moyen, référence, note) et renvoie la facturation à jour",
    ("DELETE", "/api/admin/espaces/<cle>/versements/<int:versement_id>"): "Supprime un paiement enregistré",
    ("GET", "/api/admin/espaces/<cle>/relance"): "Rédige la relance d’un espace (amiable, ferme ou mise en demeure) : aperçu JSON, ou lettre PDF avec le paramètre format=pdf",
    ("POST", "/api/admin/espaces/<cle>/relances"): "Note la relance au journal de l’espace et, si demandé, l’envoie par e-mail via le serveur SMTP configuré",
    ("GET", "/api/admin/parametres"): "Réglages de l’éditeur : coordonnées de l’expéditeur des relances et serveur SMTP d’envoi (mot de passe masqué)",
    ("PUT", "/api/admin/parametres"): "Enregistre les coordonnées de l’expéditeur et le serveur SMTP des relances",
    ("POST", "/api/admin/parametres/email/test"): "Envoie un e-mail de test avec le serveur SMTP des relances",
    ("POST", "/api/admin/espaces/<cle>/versements"): "Enregistre un versement reçu pour un espace",
    ("DELETE", "/api/admin/espaces/<cle>/versements/<int:versement_id>"): "Supprime un versement enregistré",
    ("GET", "/api/admin/espaces/<cle>/exporter"): "Télécharge une copie cohérente de la base d’un espace",
    ("POST", "/api/admin/espaces/<cle>/supprimer"): "Supprime un espace après confirmation par sa clé (base et sauvegardes archivées)",
    ("GET", "/api/admin/demandes"): "Liste les demandes d’espace reçues depuis l’écran de connexion",
    ("POST", "/api/admin/demandes/<int:demande_id>/decision"): "Accepte (création de l’espace et du compte) ou refuse une demande",
    ("GET", "/api/admin/comptes"): "Liste les comptes de l’annuaire (sans empreinte de mot de passe)",
    ("POST", "/api/admin/comptes"): "Crée un compte (gestionnaire rattaché à un espace ou super-admin)",
    ("POST", "/api/admin/comptes/<int:compte_id>/mot-de-passe"): "Réinitialise un mot de passe et ferme les sessions du compte",
    ("POST", "/api/admin/comptes/<int:compte_id>/actif"): "Active ou désactive un compte",
    ("POST", "/api/admin/comptes/<int:compte_id>/sessions/revoquer"): "Révoque toutes les sessions d’un compte",
    ("DELETE", "/api/admin/comptes/<int:compte_id>"): "Supprime un compte (le super-admin connecté ne peut pas se supprimer)",
    ("GET", "/api/admin/tickets"): "File d’assistance de l’éditeur (filtres à traiter, statut, espace ; tri par priorité)",
    ("GET", "/api/admin/tickets/<int:ticket_id>"): "Détail d’un ticket, avec le contexte technique et les notes internes",
    ("POST", "/api/admin/tickets/<int:ticket_id>/messages"): "Répond au client ou ajoute une note interne (invisible du client)",
    ("POST", "/api/admin/tickets/<int:ticket_id>/statut"): "Fait évoluer le ticket selon les transitions du support",
}


def render_routes(info: dict) -> str:
    routes = info["routes"]
    used: set[int] = set()
    sections: list[str] = []
    for title, predicate in ROUTE_GROUPS:
        group = [(index, route) for index, route in enumerate(routes) if index not in used and predicate(route["path"])]
        if not group:
            continue
        for index, _ in group:
            used.add(index)
        sections.append(f"#### {title}\n")
        sections.append("| Méthode | Chemin | Fonction | Rôle |")
        sections.append("| --- | --- | --- | --- |")
        for _, route in group:
            sections.append(
                f"| `{route['method']}` | `{route['path']}` | `{route['handler']}` | {_route_role(route)} |"
            )
        sections.append("")
    leftover = [(index, route) for index, route in enumerate(routes) if index not in used]
    if leftover:
        sections.append("#### Autres routes\n")
        sections.append("| Méthode | Chemin | Fonction | Rôle |")
        sections.append("| --- | --- | --- | --- |")
        for _, route in leftover:
            sections.append(
                f"| `{route['method']}` | `{route['path']}` | `{route['handler']}` | {_route_role(route)} |"
            )
        sections.append("")
    return "\n".join(sections).strip()


def render_variables(info: dict) -> str:
    variables = _letter_variables(info["constants"])
    if not variables:
        return "Aucune variable détectée."
    out = ["| Variable | Signification | Utilisée dans |", "| --- | --- | --- |"]
    for item in variables:
        out.append(f"| `{item['token']}` | {html.escape(item['label'])} | {item['used']} |")
    return "\n".join(out)


def render_tests(info: dict) -> str:
    tests = info["tests"]
    classes = " · ".join(f"`{name}`" for name in dict.fromkeys(test["class"] for test in tests))
    out = [f"Total : **{len(tests)} tests** ({classes}).", ""]
    out.append("| Classe | Test |")
    out.append("| --- | --- |")
    for test in tests:
        out.append(f"| `{test['class']}` | `{test['name']}` |")
    return "\n".join(out)


AUTO_RENDERERS = {
    "CONSTATS": render_constats,
    "VIEWS": render_views,
    "CATEGORIES": render_categories,
    "TABLES": render_tables,
    "ROUTES": render_routes,
    "VARIABLES": render_variables,
    "TESTS": render_tests,
}


def update_markdown(text: str, info: dict) -> str:
    for name, renderer in AUTO_RENDERERS.items():
        pattern = re.compile(
            rf"(<!-- AUTO:{name}:START -->\r?\n).*?(\r?\n<!-- AUTO:{name}:END -->)", re.S
        )
        if not pattern.search(text):
            raise RuntimeError(f"Bloc AUTO:{name} introuvable dans {MD_PATH}.")
        content = renderer(info).strip()
        text = pattern.sub(lambda match: match.group(1) + content + match.group(2), text, count=1)
    return text


# ---------------------------------------------------------------------------
# Rendu PDF (Markdown -> ReportLab)
# ---------------------------------------------------------------------------

PAGE_WIDTH = 595.27  # A4 en points
PAGE_HEIGHT = 841.89
MARGIN_X = 46
MARGIN_TOP = 54
MARGIN_BOTTOM = 44
AVAILABLE_WIDTH = PAGE_WIDTH - MARGIN_X * 2

INK = "#18332e"
PRIMARY = "#0e705b"
MUTED = "#5f6f66"
BORDER = "#cfdcd3"
LIGHT = "#e6f4ec"
SOFT = "#f6faf7"


class PdfStyles:
    """Polices et styles du PDF ; polices système retirées proprement si absentes."""

    def __init__(self):
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        fonts_dir = Path("C:/Windows/Fonts")
        candidates = {
            "regular": fonts_dir / "segoeui.ttf",
            "bold": fonts_dir / "segoeuib.ttf",
            "italic": fonts_dir / "segoeuii.ttf",
            "boldItalic": fonts_dir / "segoeuiz.ttf",
            "mono": fonts_dir / "consola.ttf",
            "monoBold": fonts_dir / "consolab.ttf",
        }
        if candidates["regular"].exists() and candidates["bold"].exists():
            pdfmetrics.registerFont(TTFont("DocRegular", str(candidates["regular"])))
            pdfmetrics.registerFont(TTFont("DocBold", str(candidates["bold"])))
            italic = candidates["italic"] if candidates["italic"].exists() else candidates["regular"]
            bold_italic = candidates["boldItalic"] if candidates["boldItalic"].exists() else candidates["bold"]
            pdfmetrics.registerFont(TTFont("DocItalic", str(italic)))
            pdfmetrics.registerFont(TTFont("DocBoldItalic", str(bold_italic)))
            pdfmetrics.registerFontFamily(
                "DocRegular", normal="DocRegular", bold="DocBold", italic="DocItalic", boldItalic="DocBoldItalic"
            )
            self.regular, self.bold, self.italic, self.bold_italic = (
                "DocRegular", "DocBold", "DocItalic", "DocBoldItalic"
            )
            if candidates["mono"].exists():
                pdfmetrics.registerFont(TTFont("DocMono", str(candidates["mono"])))
                self.mono = "DocMono"
            else:
                self.mono = "Courier"
        else:
            self.regular, self.bold, self.italic, self.bold_italic, self.mono = (
                "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique", "Courier"
            )

        self.styles = {
            "kicker": ParagraphStyle("Kicker", fontName=self.bold, fontSize=9, leading=13, textColor=PRIMARY,
                                     spaceAfter=6),
            "title": ParagraphStyle("CoverTitle", fontName=self.bold, fontSize=27, leading=33, textColor=INK,
                                    spaceAfter=10),
            "subtitle": ParagraphStyle("CoverSubtitle", fontName=self.regular, fontSize=12, leading=18,
                                       textColor=MUTED),
            "coverNote": ParagraphStyle("CoverNote", fontName=self.regular, fontSize=9, leading=13, textColor=MUTED),
            "tocTitle": ParagraphStyle("TocTitle", fontName=self.bold, fontSize=18, leading=24, textColor=INK,
                                       spaceAfter=10),
            "H1": ParagraphStyle("H1", fontName=self.bold, fontSize=16, leading=21, textColor=PRIMARY,
                                 spaceBefore=16, spaceAfter=7),
            "H2": ParagraphStyle("H2", fontName=self.bold, fontSize=12.5, leading=17, textColor=INK,
                                 spaceBefore=13, spaceAfter=5),
            "H3": ParagraphStyle("H3", fontName=self.bold, fontSize=10.5, leading=15, textColor=PRIMARY,
                                 spaceBefore=10, spaceAfter=4),
            "H4": ParagraphStyle("H4", fontName=self.bold, fontSize=9.6, leading=14, textColor=INK,
                                 spaceBefore=8, spaceAfter=3),
            "body": ParagraphStyle("Body", fontName=self.regular, fontSize=9.3, leading=14, textColor="#26332e",
                                   spaceAfter=6),
            "bullet": ParagraphStyle("Bullet", fontName=self.regular, fontSize=9.3, leading=13.5,
                                     textColor="#26332e", leftIndent=12, bulletIndent=2, spaceAfter=2),
            "quote": ParagraphStyle("Quote", fontName=self.italic, fontSize=9.2, leading=13.5, textColor="#2f463d"),
            "code": ParagraphStyle("Code", fontName=self.mono, fontSize=7.8, leading=10.5, textColor="#234036"),
            "cell": ParagraphStyle("Cell", fontName=self.regular, fontSize=8.1, leading=10.8, textColor="#26332e",
                                   splitLongWords=1),
            "cellBreak": ParagraphStyle("CellBreak", fontName=self.regular, fontSize=7.5, leading=10.2,
                                        textColor="#26332e", splitLongWords=1, wordWrap="CJK"),
            "cellHeader": ParagraphStyle("CellHeader", fontName=self.bold, fontSize=8.1, leading=10.8,
                                         textColor="#0e5c4a", splitLongWords=1),
            "cellHeaderBreak": ParagraphStyle("CellHeaderBreak", fontName=self.bold, fontSize=7.5, leading=10.2,
                                              textColor="#0e5c4a", splitLongWords=1, wordWrap="CJK"),
        }

    def inline(self, text: str) -> str:
        text = html.escape(text, quote=False)
        text = re.sub(
            r"`([^`]+)`",
            lambda match: f'<font face="{self.mono}" size="8.1" color="#0b5c4a">{match.group(1)}</font>',
            text,
        )
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
        text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
        text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", text)
        return text

    def style(self, name: str):
        from reportlab.lib.styles import ParagraphStyle

        return self.styles[name]

    def bullet_style(self, level: int):
        from reportlab.lib.styles import ParagraphStyle

        base = self.styles["bullet"]
        if level <= 0:
            return base
        return ParagraphStyle(
            name=f"Bullet{level}", parent=base, leftIndent=12 + 14 * level, bulletIndent=2 + 14 * level,
            fontSize=max(8.4, 9.3 - 0.4 * level), leading=max(12.5, 13.5 - 0.4 * level),
        )


def _table_cells(line: str) -> list[str]:
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [cell.strip() for cell in row.split("|")]


def _strip_markup(text: str) -> str:
    return re.sub(r"[`*]", "", text)


def _has_long_token(text: str, limit: int = 24) -> bool:
    return any(len(token) > limit for token in re.split(r"\s+", _strip_markup(text)))


def _column_widths(rows: list[list[str]], available: float) -> list[float]:
    columns = max(len(row) for row in rows)
    longest = [
        max((len(_strip_markup(rows[row][index])) if index < len(rows[row]) else 0) for row in range(len(rows)))
        for index in range(columns)
    ]
    weights = [max(8.0, min(float(length), 58.0)) for length in longest]
    total = sum(weights)
    preferred = [available * weight / total for weight in weights]
    # Largeur minimale : l’en-tête doit tenir sans casser un mot court.
    minimum = [
        max(26.0, len(_strip_markup(rows[0][index] if index < len(rows[0]) else "")) * 5.0 + 10.0)
        for index in range(columns)
    ]
    if sum(minimum) > available:
        scale = available / sum(minimum)
        minimum = [value * scale for value in minimum]
    widths = [max(preferred[index], minimum[index]) for index in range(columns)]
    surplus = sum(widths) - available
    if surplus > 0:
        reducible = [index for index in range(columns) if widths[index] > minimum[index]]
        pool = sum(widths[index] - minimum[index] for index in reducible)
        if pool > 0:
            for index in reducible:
                widths[index] -= (widths[index] - minimum[index]) * surplus / pool
    elif surplus < 0:
        flexible = [index for index in range(columns) if longest[index] >= 20] or list(range(columns))
        pool = sum(weights[index] for index in flexible) or 1.0
        for index in flexible:
            widths[index] += (-surplus) * weights[index] / pool
    return widths


def _build_table(rows: list[list[str]], styles: PdfStyles):
    from reportlab.lib import colors
    from reportlab.platypus import LongTable, Paragraph, Table, TableStyle

    if not rows:
        return None
    columns = max(len(row) for row in rows)
    normalized = [row + [""] * (columns - len(row)) for row in rows]
    header, body = normalized[0], normalized[1:]
    widths = _column_widths(normalized, AVAILABLE_WIDTH)

    def cell_style(cell: str, header_row: bool):
        if _has_long_token(cell):
            return styles.style("cellHeaderBreak" if header_row else "cellBreak")
        return styles.style("cellHeader" if header_row else "cell")

    data = [
        [Paragraph(styles.inline(cell), cell_style(cell, True)) for cell in header]
    ]
    for row in body:
        data.append([Paragraph(styles.inline(cell), cell_style(cell, False)) for cell in row])
    table = LongTable(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(LIGHT)),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor(BORDER)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor(SOFT)]),
    ]))
    return table


def _build_code(text: str, styles: PdfStyles):
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Preformatted, Table, TableStyle

    block = Table([[Preformatted(text, styles.style("code"))]], colWidths=[AVAILABLE_WIDTH], hAlign="LEFT")
    block.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(SOFT)),
        ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor(BORDER)),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return block


def _build_quote(text: str, styles: PdfStyles):
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    block = Table([[Paragraph(styles.inline(text), styles.style("quote"))]], colWidths=[AVAILABLE_WIDTH], hAlign="LEFT")
    block.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eff7f1")),
        ("LINEBEFORE", (0, 0), (0, -1), 2.2, colors.HexColor("#3a9a7b")),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return block


def _parse_blocks(markdown: str):
    """Découpe le Markdown en blocs simples : titre, paragraphe, liste, table, code, citation."""
    lines = markdown.splitlines()
    blocks: list[tuple[str, object]] = []
    index = 0
    total = len(lines)

    def special_start(line: str) -> bool:
        stripped = line.lstrip()
        return bool(
            stripped.startswith(("```", "|", ">"))
            or re.match(r"^#{1,4}\s+", stripped)
            or re.match(r"^(\s*)([-*])\s+", line)
            or re.match(r"^(\s*)\d+\.\s+", line)
            or re.match(r"^-{3,}\s*$", stripped)
        )

    while index < total:
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue
        if stripped.startswith("```"):
            index += 1
            code_lines: list[str] = []
            while index < total and not lines[index].strip().startswith("```"):
                code_lines.append(lines[index])
                index += 1
            index += 1
            blocks.append(("code", "\n".join(code_lines)))
            continue
        heading = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if heading:
            level = len(heading.group(1))
            blocks.append((f"h{level}", heading.group(2).strip()))
            index += 1
            continue
        if stripped.startswith("|") and index + 1 < total and re.match(r"^\|[\s:|-]+\|?$", lines[index + 1].strip()):
            rows = [_table_cells(line)]
            index += 2  # ligne d’en-tête + séparateur
            while index < total and lines[index].strip().startswith("|"):
                rows.append(_table_cells(lines[index]))
                index += 1
            blocks.append(("table", rows))
            continue
        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while index < total and lines[index].strip().startswith(">"):
                quote_lines.append(lines[index].strip().lstrip(">").strip())
                index += 1
            blocks.append(("quote", " ".join(part for part in quote_lines if part)))
            continue
        if re.match(r"^-{3,}\s*$", stripped):
            blocks.append(("hr", ""))
            index += 1
            continue
        bullet = re.match(r"^(\s*)([-*])\s+(.*)$", line)
        if bullet:
            level = min(2, len(bullet.group(1)) // 2)
            blocks.append(("bullet", (level, bullet.group(3).strip())))
            index += 1
            continue
        numbered = re.match(r"^(\s*)(\d+)\.\s+(.*)$", line)
        if numbered:
            level = min(2, len(numbered.group(1)) // 2)
            blocks.append(("number", (level, numbered.group(2), numbered.group(3).strip())))
            index += 1
            continue
        paragraph_lines = [stripped]
        index += 1
        while index < total and lines[index].strip() and not special_start(lines[index]):
            paragraph_lines.append(lines[index].strip())
            index += 1
        blocks.append(("paragraph", " ".join(paragraph_lines)))
    return blocks


class _DocTemplateMixin:
    """Document ReportLab avec sommaire à deux passes, signets et pied de page."""

    def afterFlowable(self, flowable):
        from reportlab.platypus import Paragraph

        if not isinstance(flowable, Paragraph):
            return
        style_name = flowable.style.name
        level = {"H1": 0, "H2": 1, "H3": 2}.get(style_name)
        if level is None:
            return
        text = flowable.getPlainText()
        key = f"section-{id(flowable)}"
        self.canv.bookmarkPage(key)
        # Un signet ne peut pas sauter un niveau : on le rattache au niveau précédent.
        last_level = getattr(self, "_last_outline_level", -1)
        outline_level = min(level, last_level + 1)
        self._last_outline_level = outline_level
        self.canv.addOutlineEntry(text, key, level=outline_level, closed=outline_level > 0)
        self.notify("TOCEntry", (level, text, self.page, key))


def build_pdf(markdown: str, pdf_path: Path, generated_at: datetime) -> None:
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        BaseDocTemplate, Frame, HRFlowable, PageBreak, PageTemplate, Paragraph, Spacer,
    )
    from reportlab.platypus.tableofcontents import TableOfContents

    styles = PdfStyles()

    class DocTemplate(_DocTemplateMixin, BaseDocTemplate):
        def __init__(self, filename):
            BaseDocTemplate.__init__(
                self, str(filename), pagesize=(PAGE_WIDTH, PAGE_HEIGHT),
                leftMargin=MARGIN_X, rightMargin=MARGIN_X, topMargin=MARGIN_TOP, bottomMargin=MARGIN_BOTTOM,
                title="GestiMénage — Analyse fonctionnelle", author="GestiMénage",
                subject="Analyse fonctionnelle, glossaire et aide en ligne",
            )
            frame = Frame(MARGIN_X, MARGIN_BOTTOM, AVAILABLE_WIDTH, PAGE_HEIGHT - MARGIN_TOP - MARGIN_BOTTOM,
                          id="content", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
            self.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=self._decorate)])

        def _decorate(self, canvas, doc):
            if doc.page == 1:
                # Nouveau passage de multiBuild : le plan du PDF repart du niveau racine.
                self._last_outline_level = -1
                return
            canvas.saveState()
            canvas.setTitle("GestiMénage — Analyse fonctionnelle")
            canvas.setAuthor("GestiMénage")
            canvas.setStrokeColor(colors.HexColor(BORDER))
            canvas.setLineWidth(0.5)
            canvas.line(MARGIN_X, PAGE_HEIGHT - 34, PAGE_WIDTH - MARGIN_X, PAGE_HEIGHT - 34)
            canvas.setFont(styles.regular, 7.5)
            canvas.setFillColor(colors.HexColor(MUTED))
            canvas.drawString(MARGIN_X, PAGE_HEIGHT - 28, "GestiMénage · Analyse fonctionnelle · Glossaire · Aide en ligne")
            canvas.drawRightString(PAGE_WIDTH - MARGIN_X, 26, f"Page {doc.page}")
            canvas.drawString(MARGIN_X, 26, f"Généré le {generated_at.strftime('%d/%m/%Y à %H:%M')}")
            canvas.restoreState()

    blocks = _parse_blocks(markdown)
    # Le premier titre H1 et le premier paragraphe forment la page de couverture.
    cover_title = "Analyse fonctionnelle"
    cover_subtitle = ""
    body_blocks: list[tuple[str, object]] = []
    skipped_title = False
    skipped_subtitle = False
    for kind, value in blocks:
        if kind == "h1" and not skipped_title:
            cover_title = str(value)
            skipped_title = True
            continue
        if kind == "paragraph" and skipped_title and not skipped_subtitle and not body_blocks:
            cover_subtitle = str(value)
            skipped_subtitle = True
            continue
        if kind == "hr" and skipped_title and not body_blocks:
            continue
        body_blocks.append((kind, value))

    story: list = []
    # ---- couverture ----
    story.append(Spacer(1, 38 * mm))
    story.append(Paragraph("GESTIMÉNAGE · DOCUMENTATION FONCTIONNELLE", styles.style("kicker")))
    story.append(Paragraph(html.escape(cover_title), styles.style("title")))
    story.append(HRFlowable(width="38%", thickness=2, color=colors.HexColor("#3a9a7b"), spaceBefore=2, spaceAfter=12))
    if cover_subtitle:
        story.append(Paragraph(styles.inline(cover_subtitle), styles.style("subtitle")))
    story.append(Spacer(1, 16 * mm))
    meta_rows = [
        ["Document", "Analyse fonctionnelle, glossaire et base d’aide en ligne"],
        ["Périmètre", "Application GestiMénage (budget du foyer, patrimoine, locations, emprunts)"],
        ["Sources", "`app.py`, `templates/index.html`, `static/js/app.js`, `tests/test_app.py`"],
        ["Mise à jour", "Automatique : `python tools/generer_analyse.py` (contrôlée par `tests/test_docs.py`)"],
        ["Date de génération", generated_at.strftime("%d/%m/%Y à %H:%M")],
    ]
    meta = _build_table(meta_rows, styles)
    story.append(meta)
    story.append(Spacer(1, 10 * mm))
    story.append(Paragraph(
        "Ce document décrit les écrans, les règles de gestion, le modèle de données, les API et la sécurité de "
        "l’application. Les blocs « générés automatiquement » sont recalculés depuis le code : ils ne doivent pas "
        "être modifiés à la main.", styles.style("coverNote")))
    story.append(PageBreak())

    # ---- sommaire ----
    story.append(Paragraph("Sommaire", styles.style("tocTitle")))
    toc = TableOfContents()
    toc.levelStyles = [
        ParagraphStyle(name="TOC0", fontName=styles.bold, fontSize=10.5, leading=17, textColor=colors.HexColor(INK),
                       spaceBefore=5, firstLineIndent=0, leftIndent=0, rightIndent=20),
        ParagraphStyle(name="TOC1", fontName=styles.regular, fontSize=9.2, leading=13.5, leftIndent=14, rightIndent=20,
                       textColor=colors.HexColor("#2b3a33")),
        ParagraphStyle(name="TOC2", fontName=styles.regular, fontSize=8.3, leading=11.5, leftIndent=28, rightIndent=20,
                       textColor=colors.HexColor(MUTED)),
    ]
    story.append(toc)
    story.append(PageBreak())

    # ---- corps ----
    for kind, value in body_blocks:
        if kind == "h1":
            story.append(Paragraph(styles.inline(str(value)), styles.style("H1")))
        elif kind == "h2":
            story.append(Paragraph(styles.inline(str(value)), styles.style("H2")))
        elif kind == "h3":
            story.append(Paragraph(styles.inline(str(value)), styles.style("H3")))
        elif kind == "h4":
            story.append(Paragraph(styles.inline(str(value)), styles.style("H4")))
        elif kind == "paragraph":
            story.append(Paragraph(styles.inline(str(value)), styles.style("body")))
        elif kind == "quote":
            story.append(Spacer(1, 2))
            story.append(_build_quote(str(value), styles))
            story.append(Spacer(1, 6))
        elif kind == "code":
            story.append(Spacer(1, 2))
            story.append(_build_code(str(value), styles))
            story.append(Spacer(1, 7))
        elif kind == "hr":
            story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor(BORDER),
                                    spaceBefore=4, spaceAfter=8))
        elif kind == "bullet":
            level, text = value
            story.append(Paragraph(styles.inline(text), styles.bullet_style(level), bulletText="•"))
        elif kind == "number":
            level, number, text = value
            story.append(Paragraph(styles.inline(text), styles.bullet_style(level), bulletText=f"{number}."))
        elif kind == "table":
            table = _build_table(value, styles)
            if table is not None:
                story.append(Spacer(1, 2))
                story.append(table)
                story.append(Spacer(1, 8))

    doc = DocTemplate(pdf_path)
    doc.multiBuild(story)


# ---------------------------------------------------------------------------
# Point d’entrée
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Met à jour l’analyse fonctionnelle Markdown et PDF.")
    parser.add_argument("--check", action="store_true",
                        help="Vérifie seulement que le Markdown est à jour et que le PDF existe.")
    parser.add_argument("--md-only", action="store_true", help="N’écrit pas le PDF.")
    args = parser.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    info = collect_info()
    current = _read(MD_PATH)
    expected = update_markdown(current, info)

    if args.check:
        stale = expected != current
        if stale:
            print("Document désynchronisé avec le code.")
            print("Lancer : python tools/generer_analyse.py")
        if not PDF_PATH.exists():
            print(f"PDF absent : {PDF_PATH}")
            stale = True
        if not stale:
            print("Analyse fonctionnelle à jour (Markdown et PDF présents).")
        return 1 if stale else 0

    if expected != current:
        MD_PATH.write_text(expected, encoding="utf-8", newline="\n")
        print(f"Markdown mis à jour : {MD_PATH.relative_to(ROOT)}")
    else:
        print(f"Markdown déjà à jour : {MD_PATH.relative_to(ROOT)}")

    if not args.md_only:
        build_pdf(expected, PDF_PATH, datetime.now())
        print(f"PDF généré : {PDF_PATH.relative_to(ROOT)} ({PDF_PATH.stat().st_size} octets)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
