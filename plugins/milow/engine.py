"""Moteur de Milow : outils lecture seule + intentions en français.

Architecture fournisseur : ``LocalDeterministicProvider`` est le seul
moteur actif dans le MVP. Il ne fait aucun appel réseau, ne génère
aucun SQL libre et n'écrit rien : il lit un instantané structuré du
foyer (fourni par les services du cœur et, pour les modules activés,
par les routes du plugin), calcule en Python de façon déterministe
et répond avec sources, période et formule. Un futur fournisseur IA
externe implémentera la même interface ``answer(question, data)`` ;
il est désactivé par défaut et aucune clé n'est stockée dans le MVP.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

MONTHS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]

SUGGESTIONS = [
    "Quel est le solde total de nos comptes ?",
    "Combien avons-nous dépensé ce mois-ci ?",
    "Quelles sont nos dépenses par catégorie ce mois-ci ?",
    "Quelle est notre plus grosse dépense ce mois-ci ?",
    "Qui compose le ménage ?",
    "Où en sont nos projets ?",
    "Quels emprunts sont encore en cours ?",
    "Fais-moi un résumé du ménage",
]


def normalize(text: str) -> str:
    value = unicodedata.normalize("NFD", str(text or "").lower())
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", value).strip()


def money(value) -> str:
    amount = round(float(value or 0), 2)
    sign = "-" if amount < 0 else ""
    whole, cents = f"{abs(amount):.2f}".split(".")
    return f"{sign}{_group(whole)},{cents} €"


def _group(whole: str) -> str:
    parts = []
    while len(whole) > 3:
        parts.append(whole[-3:])
        whole = whole[:-3]
    parts.append(whole)
    return " ".join(reversed(parts))


def _period_label(period: str) -> str:
    try:
        year, month = period.split("-")
        return f"{MONTHS_FR[int(month) - 1]} {year}"
    except Exception:
        return period


def parse_period(question_norm: str, today: date, current_period: str | None = None) -> tuple[str, str]:
    """Retourne (préfixe imputation, libellé) : mois ou année."""
    for index, name in enumerate(MONTHS_FR, start=1):
        if normalize(name) in question_norm:
            year_match = re.search(r"\b(20\d{2})\b", question_norm)
            year = int(year_match.group(1)) if year_match else today.year
            period = f"{year}-{index:02d}"
            return period, _period_label(period)
    year_match = re.search(r"\b(20\d{2})\b", question_norm)
    if "annee" in question_norm or (year_match and "mois" not in question_norm):
        year = int(year_match.group(1)) if year_match else today.year
        if "derniere" in question_norm or "passe" in question_norm:
            year = today.year - 1
        return str(year), f"l'année {year}"
    if "mois dernier" in question_norm or "mois passe" in question_norm:
        if current_period:
            year, month = int(current_period[:4]), int(current_period[5:7]) - 1
        else:
            year, month = today.year, today.month - 1
        if month == 0:
            year, month = year - 1, 12
        period = f"{year}-{month:02d}"
        return period, _period_label(period)
    period = current_period or f"{today.year}-{today.month:02d}"
    return period, _period_label(period)


class HouseholdTools:
    """Outils lecture seule sur l'instantané du foyer actif."""

    def __init__(self, data: dict, today: date | None = None):
        self.data = data or {}
        self.today = today or date.today()

    # -- accès bruts -------------------------------------------------
    @property
    def members(self):
        return self.data.get("members") or []

    @property
    def accounts(self):
        return self.data.get("accounts") or []

    @property
    def transactions(self):
        return self.data.get("transactions") or []

    @property
    def loans(self):
        return self.data.get("loans") or []

    @property
    def modules(self):
        return self.data.get("modules") or {}

    def module_enabled(self, module_id: str) -> bool:
        return module_id in self.modules

    # -- outils ------------------------------------------------------
    def composition(self):
        return [m for m in self.members if m.get("active", 1)]

    def balances(self):
        rows = sorted(self.accounts, key=lambda a: -(a.get("balance") or 0))
        return rows, round(sum(float(a.get("balance") or 0) for a in rows), 2)

    def operations(self, period: str, kind: str | None = None):
        result = []
        for tx in self.transactions:
            imputation = tx.get("imputation_month") or str(tx.get("date") or "")[:7]
            if not str(imputation).startswith(period):
                continue
            if kind and tx.get("kind") != kind:
                continue
            if tx.get("kind") == "transfer":
                continue
            result.append(tx)
        return result

    def totals(self, period: str):
        income = expense = 0.0
        pending = 0
        for tx in self.operations(period):
            amount = abs(float(tx.get("amount") or 0))
            if not tx.get("validated", 1):
                pending += 1
                continue
            if tx.get("kind") == "income":
                income += amount
            elif tx.get("kind") == "expense":
                expense += amount
        return round(income, 2), round(expense, 2), pending

    def expenses_by_category(self, period: str):
        totals: dict[str, float] = {}
        for tx in self.operations(period, "expense"):
            if not tx.get("validated", 1):
                continue
            allocations = tx.get("allocations") or []
            if allocations:
                for alloc in allocations:
                    category = alloc.get("category") or "À classer"
                    totals[category] = totals.get(category, 0.0) + abs(
                        float(alloc.get("amount") or 0))
            else:
                totals["À classer"] = totals.get("À classer", 0.0) + abs(
                    float(tx.get("amount") or 0))
        return sorted(
            ((name, round(total, 2)) for name, total in totals.items()),
            key=lambda item: -item[1],
        )

    def biggest_expense(self, period: str):
        candidates = [
            tx for tx in self.operations(period, "expense")
            if tx.get("validated", 1)
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda tx: abs(float(tx.get("amount") or 0)))

    def search_operations(self, keyword: str, period: str | None = None):
        needle = normalize(keyword)
        result = []
        for tx in self.transactions:
            if tx.get("kind") == "transfer":
                continue
            if period:
                imputation = tx.get("imputation_month") or str(tx.get("date") or "")[:7]
                if not str(imputation).startswith(period):
                    continue
            haystack = normalize(" ".join([
                str(tx.get("label") or ""), str(tx.get("origin") or ""),
                str(tx.get("member") or ""),
                " ".join(a.get("category") or "" for a in tx.get("allocations") or []),
            ]))
            if needle and needle in haystack:
                result.append(tx)
        return sorted(result, key=lambda tx: str(tx.get("date") or ""), reverse=True)


def _answer(intent, text, table=None, chart=None, links=None, sources=None):
    return {
        "intent": intent,
        "text": text,
        "table": table,
        "chart": chart,
        "links": links or [],
        "sources": sources or [],
        "suggestions": SUGGESTIONS,
        "read_only": True,
        "provider": "local",
    }


def _tx_table(transactions, limit=10):
    rows = [[
        str(tx.get("date") or ""),
        str(tx.get("label") or ""),
        str(tx.get("member") or "—"),
        ("+" if tx.get("kind") == "income" else "−")
        + money(abs(float(tx.get("amount") or 0))),
    ] for tx in transactions[:limit]]
    return {"columns": ["Date", "Libellé", "Membre", "Montant"], "rows": rows}


class LocalDeterministicProvider:
    """Moteur MVP : intentions par mots-clés, calculs Python, zéro réseau."""

    name = "local"

    def answer(self, question: str, data: dict, today: date | None = None) -> dict:
        tools = HouseholdTools(data, today=today)
        q = normalize(question)
        period, period_label = parse_period(q, tools.today, (data or {}).get('current_period'))
        pivot = (data or {}).get("pivot_day") or 23
        period_source = (
            f"Période : {period_label}, mois d'imputation "
            f"(pivot le {pivot}), opérations validées, transferts exclus."
        )

        if not q or any(w in q for w in ("bonjour", "salut", "hello", "coucou")) \
                and len(q.split()) <= 3:
            return _answer(
                "accueil",
                "Bonjour, je suis Milow, l'assistant de votre ménage. "
                "Je réponds en lecture seule, chiffres à l'appui, sur "
                "vos comptes, vos opérations, vos emprunts, vos projets "
                "et les modules activés. Posez-moi une question, ou "
                "choisissez-en une ci-dessous.",
                sources=["Milow ne modifie aucune donnée du ménage."],
            )

        if any(w in q for w in ("aide", "que sais tu", "que peux tu",
                                 "tes competences", "fonctionnalite")):
            return _answer(
                "aide",
                "Je peux vous dire qui compose le ménage, le solde de "
                "vos comptes, vos recettes et dépenses d'un mois ou "
                "d'une année, vos dépenses par catégorie, votre plus "
                "grosse dépense, vos emprunts en cours, l'avancement "
                "de vos projets et un résumé d'ensemble. Si un module "
                "(pension, fiscal, voyages…) est activé, je peux aussi "
                "en résumer l'essentiel. Je reste en lecture seule et "
                "je cite toujours ma source et ma période.",
            )

        if any(w in q for w in ("composition", "qui compose", "membres",
                                 "famille", "foyer", "qui sommes")) \
                and "resume" not in q:
            members = tools.composition()
            if not members:
                return _answer("composition",
                               "Je ne trouve aucun membre actif encodé "
                               "dans le foyer. Vérifiez la fiche Foyer.",
                               links=[{"label": "Ouvrir le foyer", "href": "#household"}])
            rows = [[m.get("name") or "", m.get("relationship") or "—",
                     "À charge" if m.get("dependent") else "—"]
                    for m in members]
            names = ", ".join(m.get("name") or "" for m in members)
            return _answer(
                "composition",
                f"Le ménage compte {len(members)} membre(s) actif(s) : {names}.",
                table={"columns": ["Membre", "Lien", "Situation"], "rows": rows},
                links=[{"label": "Ouvrir le foyer", "href": "#household"}],
                sources=["Source : membres actifs du foyer."],
            )

        if any(w in q for w in ("projet",)):
            return self._projects(tools)

        if any(w in q for w in ("pension", "retraite")):
            return self._module_summary(tools, "pension", "Pension",
                                        "#module/pension")
        if any(w in q for w in ("fiscal", "impot", "declaration", "taxe")):
            return self._module_summary(tools, "fiscal", "Fiscal",
                                        "#module/fiscal")
        if any(w in q for w in ("voyage", "vacance", "sejour")):
            return self._module_summary(tools, "vacances", "Voyages",
                                        "#module/vacances")
        if any(w in q for w in ("loisir", "activite", "sport", "club")):
            return self._module_summary(tools, "loisirs", "Loisirs & activités",
                                        "#module/loisirs")
        if any(w in q for w in ("assurance", "protection", "police")):
            return self._module_summary(tools, "protection", "Protection",
                                        "#module/protection")
        if any(w in q for w in ("sante", "medecin", "praticien", "soin")):
            return self._module_summary(tools, "sante", "Santé",
                                        "#module/sante")

        if any(w in q for w in ("emprunt", "credit", "dette", "pret",
                                 "rembours")):
            loans = [l for l in tools.loans if l.get("active", 1)]
            if not loans:
                return _answer("emprunts",
                               "Aucun emprunt actif n'est encodé dans le "
                               "foyer. Si vous en avez un, encodez-le "
                               "dans Emprunts et je pourrai le suivre.",
                               links=[{"label": "Ouvrir Emprunts", "href": "#emprunts"}])
            rows = [[l.get("label") or "", l.get("lender") or "—",
                     money(l.get("monthly_payment")),
                     money(l.get("remaining")) if l.get("remaining") is not None else "—",
                     str(l.get("end_date") or "—")] for l in loans]
            monthly = round(sum(float(l.get("monthly_payment") or 0)
                                  for l in loans), 2)
            return _answer(
                "emprunts",
                f"{len(loans)} emprunt(s) en cours, pour "
                f"{money(monthly)} de mensualités au total.",
                table={"columns": ["Emprunt", "Prêteur", "Mensualité",
                                   "Restant indicatif", "Fin"],
                       "rows": rows},
                links=[{"label": "Ouvrir Emprunts", "href": "#emprunts"}],
                sources=["Restant indicatif : mensualité × mois restants "
                         "+ valeur résiduelle, d'après les fiches emprunts."],
            )

        if "plus grosse" in q or "plus importante" in q or "maximum" in q:
            tx = tools.biggest_expense(period)
            if not tx:
                return _answer("plus_grosse_depense",
                               f"Aucune dépense validée en {period_label}, "
                               "je n'ai donc rien à vous montrer.",
                               sources=[period_source])
            return _answer(
                "plus_grosse_depense",
                f"Votre plus grosse dépense de {period_label} : "
                f"« {tx.get('label') or ''} », "
                f"{money(abs(float(tx.get('amount') or 0)))}"
                f" le {tx.get('date') or ''}"
                + (f", pour {tx.get('member')}." if tx.get("member") else "."),
                table=_tx_table([tx]),
                links=[{"label": "Ouvrir les opérations", "href": "#transactions"}],
                sources=[period_source],
            )

        if "categorie" in q or "repartition" in q or "graphique" in q:
            categories = tools.expenses_by_category(period)
            if not categories:
                return _answer("categories",
                               f"Aucune dépense validée en {period_label}.",
                               sources=[period_source])
            total = round(sum(amount for _, amount in categories), 2)
            top_name, top_amount = categories[0]
            return _answer(
                "categories",
                f"En {period_label}, vos dépenses validées totalisent "
                f"{money(total)}. Le poste le plus important est "
                f"« {top_name} » avec {money(top_amount)}.",
                table={"columns": ["Catégorie", "Montant", "Part"],
                       "rows": [[name, money(amount),
                                 f"{(amount / total * 100 if total else 0):.1f} %"
                                 .replace(".", ",")]
                                for name, amount in categories]},
                chart={"title": f"Dépenses par catégorie — {period_label}",
                       "items": [{"label": name, "value": amount}
                                 for name, amount in categories[:8]]},
                links=[{"label": "Ouvrir les opérations", "href": "#transactions"}],
                sources=[period_source,
                         "Ventilation d'après les catégories des opérations."],
            )

        if any(w in q for w in ("solde", "compte", "epargne", "combien avons",
                                 "combien a t on", "argent")) \
                and "depense" not in q and "recette" not in q:
            rows_data, total = tools.balances()
            if not rows_data:
                return _answer("soldes",
                               "Aucun compte actif n'est encodé dans le foyer.",
                               links=[{"label": "Ouvrir les comptes", "href": "#comptes"}])
            rows = [[a.get("name") or "", a.get("bank") or "—",
                     a.get("account_type") or "—", money(a.get("balance"))]
                    for a in rows_data]
            return _answer(
                "soldes",
                f"Le solde total de vos {len(rows_data)} compte(s) actif(s) "
                f"est de {money(total)}.",
                table={"columns": ["Compte", "Banque", "Type", "Solde"],
                       "rows": rows},
                chart={"title": "Soldes par compte",
                       "items": [{"label": a.get("name") or "",
                                  "value": round(float(a.get("balance") or 0), 2)}
                                 for a in rows_data[:8]]},
                links=[{"label": "Ouvrir les comptes", "href": "#comptes"}],
                sources=["Source : soldes encodés des comptes actifs, "
                         "additionnés tels quels."],
            )

        if any(w in q for w in ("resume", "ensemble", "situation",
                                 "vue d ensemble", "bilan")):
            return self._summary(tools, period, period_label, period_source)

        if any(w in q for w in ("depense", "recette", "revenu", "salaire",
                                 "operation", "combien")):
            income, expense, pending = tools.totals(period)
            balance = round(income - expense, 2)
            word = "dépensé" if "depense" in q else "enregistré"
            text = (
                f"En {period_label}, vous avez {word} "
                f"{money(expense)} de dépenses validées, pour "
                f"{money(income)} de recettes validées, soit un solde "
                f"de période de {money(balance)}."
            )
            if pending:
                text += (f" {pending} opération(s) non validée(s) de la "
                         "période ne sont pas comptées.")
            recent = sorted(
                [tx for tx in tools.operations(period) if tx.get("validated", 1)],
                key=lambda tx: str(tx.get("date") or ""), reverse=True)
            return _answer(
                "operations",
                text,
                table=_tx_table(recent) if recent else None,
                chart={"title": f"Recettes et dépenses — {period_label}",
                       "items": [{"label": "Recettes", "value": income},
                                 {"label": "Dépenses", "value": expense}]},
                links=[{"label": "Ouvrir les opérations", "href": "#transactions"}],
                sources=[period_source],
            )

        # Recherche libre : un mot significatif de la question.
        stopwords = {"combien", "pour", "dans", "avec", "chez", "quel",
                     "quelle", "quels", "quelles", "est", "sont", "nous",
                     "vous", "avons", "avez", "mois", "cette", "annee"}
        keywords = [w for w in q.split() if len(w) >= 4 and w not in stopwords]
        for keyword in keywords:
            found = tools.search_operations(keyword)
            if found:
                total = round(sum(abs(float(tx.get("amount") or 0))
                                    for tx in found
                                    if tx.get("validated", 1)), 2)
                return _answer(
                    "recherche",
                    f"J'ai trouvé {len(found)} opération(s) contenant "
                    f"« {keyword} », pour {money(total)} au total "
                    "(validées, recettes et dépenses confondues en "
                    "valeur absolue).",
                    table=_tx_table(found),
                    links=[{"label": "Ouvrir les opérations",
                            "href": "#transactions"}],
                    sources=["Recherche dans les libellés, origines, "
                             "membres et catégories des opérations."],
                )

        return _answer(
            "incompris",
            "Je n'ai pas encore compris cette question, et je préfère "
            "vous le dire plutôt qu'inventer une réponse. Essayez par "
            "exemple une question sur les soldes, les dépenses du "
            "mois, les emprunts, les projets ou la composition du "
            "ménage — ou choisissez une suggestion ci-dessous.",
            sources=["Moteur local du MVP : intentions simples en français."],
        )

    # -- intentions composées ----------------------------------------
    def _projects(self, tools: HouseholdTools):
        if not tools.module_enabled("projets"):
            return _answer(
                "projets",
                "Le module Projets n'est pas activé pour ce foyer, je "
                "ne peux donc pas le consulter. Activez-le dans "
                "Paramètres > Plugins si vous voulez que je le suive.",
                links=[{"label": "Ouvrir les paramètres",
                        "href": "#parametres/theme-plugins"}],
            )
        projects = tools.modules.get("projets") or []
        if not projects:
            return _answer("projets",
                           "Aucun projet n'est encodé pour le moment.",
                           links=[{"label": "Ouvrir Projets",
                                   "href": "#module/projets"}])
        rows = []
        for project in projects:
            rows.append([
                project.get("title") or "",
                project.get("status") or "—",
                money(project.get("budget")),
                money(project.get("quotes_budget")),
                money(project.get("real_spent")),
            ])
        active = [p for p in projects if not p.get("archived_at")]
        return _answer(
            "projets",
            f"Vous avez {len(active)} projet(s) non archivé(s). "
            "Budget estimé, budget sur base des devis validés et "
            "dépenses réelles sont distingués, sans double comptage.",
            table={"columns": ["Projet", "Statut", "Estimé", "Devis",
                               "Dépenses réelles"], "rows": rows},
            links=[{"label": "Ouvrir Projets", "href": "#module/projets"}],
            sources=["Dépenses réelles : opérations rattachées + "
                     "opérations extra + paiements de jalons, chaque "
                     "montant compté une fois."],
        )

    def _module_summary(self, tools, module_id, label, href):
        if not tools.module_enabled(module_id):
            return _answer(
                module_id,
                f"Le module {label} n'est pas activé pour ce foyer, "
                "je ne peux donc pas le consulter. Activez-le dans "
                "Paramètres > Plugins si vous voulez que je le suive.",
                links=[{"label": "Ouvrir les paramètres",
                        "href": "#parametres/theme-plugins"}],
            )
        summary = tools.modules.get(module_id) or {}
        lines = summary.get("lines") or []
        if not lines:
            return _answer(
                module_id,
                f"Le module {label} est activé, mais je n'y trouve "
                "encore aucune donnée à résumer.",
                links=[{"label": f"Ouvrir {label}", "href": href}],
            )
        return _answer(
            module_id,
            f"Voici l'essentiel du module {label} : " + " ".join(lines),
            table=summary.get("table"),
            links=[{"label": f"Ouvrir {label}", "href": href}],
            sources=[f"Source : données encodées du module {label}, "
                     "lecture seule."],
        )

    def _summary(self, tools, period, period_label, period_source):
        members = tools.composition()
        _, total_balance = tools.balances()
        income, expense, pending = tools.totals(period)
        loans = [l for l in tools.loans if l.get("active", 1)]
        monthly_loans = round(sum(float(l.get("monthly_payment") or 0)
                                    for l in loans), 2)
        rows = [
            ["Membres actifs", str(len(members))],
            ["Solde total des comptes", money(total_balance)],
            [f"Recettes validées ({period_label})", money(income)],
            [f"Dépenses validées ({period_label})", money(expense)],
            [f"Solde de période ({period_label})", money(income - expense)],
            ["Emprunts en cours", f"{len(loans)} ({money(monthly_loans)}/mois)"],
        ]
        if tools.module_enabled("projets"):
            projects = [p for p in (tools.modules.get("projets") or [])
                        if not p.get("archived_at")]
            rows.append(["Projets non archivés", str(len(projects))])
        text = (
            f"Résumé du ménage : {len(members)} membre(s) actif(s), "
            f"{money(total_balance)} sur les comptes, et en "
            f"{period_label} {money(income)} de recettes pour "
            f"{money(expense)} de dépenses validées."
        )
        if pending:
            text += f" {pending} opération(s) restent à valider sur la période."
        return _answer(
            "resume", text,
            table={"columns": ["Indicateur", "Valeur"], "rows": rows},
            chart={"title": f"Recettes et dépenses — {period_label}",
                   "items": [{"label": "Recettes", "value": income},
                             {"label": "Dépenses", "value": expense}]},
            links=[{"label": "Vue d'ensemble", "href": "#overview"}],
            sources=[period_source,
                     "Soldes : comptes actifs encodés, additionnés tels quels."],
        )


class ExternalProviderStub:
    """Emplacement du futur moteur IA externe : jamais actif dans le MVP."""

    name = "external"

    def answer(self, question, data, today=None):  # pragma: no cover
        raise RuntimeError(
            "Le moteur IA externe n'est pas branché dans le MVP : "
            "aucune clé n'est stockée et aucun appel réseau n'est fait."
        )


def get_provider(settings: dict | None):
    """Retourne le moteur actif ; seul le moteur local existe dans le MVP."""
    # Quel que soit le réglage demandé, le MVP reste local : le
    # branchement externe demandera une décision explicite du
    # gestionnaire (fournisseur, confidentialité, stockage de clé).
    return LocalDeterministicProvider()
