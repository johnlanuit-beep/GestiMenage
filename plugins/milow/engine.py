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
    "Qui suis-je ?",
    "Qu'est-ce que tu sais de moi ?",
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


# Souvenirs : jamais d'inférence sensible retenue, même sur demande
# explicite déguisée. Milow refuse poliment ces sujets.
SENSITIVE_WORDS = (
    "sante", "maladie", "malade", "diagnostic", "traitement medical",
    "opinion politique", "parti politique", "religion", "croyance",
    "sexualite", "orientation sexuelle", "ethnie", "race",
    "syndicat", "casier", "mot de passe", "code secret",
)


def is_sensitive(text: str) -> bool:
    normalized = normalize(text)
    return any(word in normalized for word in SENSITIVE_WORDS)


def _identity(data: dict) -> dict:
    return (data or {}).get("identity") or {}


def _memories(data: dict) -> list:
    return _identity(data).get("memories") or []


def _memory_date(memory: dict) -> str:
    return str(memory.get("created_at") or "")[:10]


def _preferred_name(data: dict) -> str:
    """Prénom d'usage confié explicitement (« appelle-moi X »)."""
    for memory in _memories(data):
        match = re.search(r"appelle[- ]moi\s+([A-Za-zÀ-ÿ' -]{2,40})",
                          str(memory.get("text") or ""), re.IGNORECASE)
        if match:
            return match.group(1).strip(" .")
    return ""


def _proposal(kind, text, payload, confirm_label="Oui, retiens-le",
              refuse_label="Non merci"):
    """Proposition à confirmer dans le chat : rien n'est retenu sans Oui."""
    return {
        "kind": kind,
        "text": text,
        "payload": payload,
        "confirm_label": confirm_label,
        "refuse_label": refuse_label,
        "requires_confirmation": True,
    }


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


def _answer(intent, text, table=None, chart=None, links=None, sources=None,
            proposal=None, action=None):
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
        "proposal": proposal,
        "action": action,
        "follow_up": None,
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
        result = self._answer_question(question, data, today=today)
        self._maybe_follow_up(result, question, data)
        return result

    def _maybe_follow_up(self, result, question, data):
        """Au plus une question de découverte par conversation.

        Le client signale ``discovery_asked`` dès qu'une question de
        suivi a été affichée ; le gestionnaire peut aussi désactiver
        ces questions dans la vue module. Jamais sur les réponses
        identité/mémoire elles-mêmes, pour ne pas harceler.
        """
        identity = _identity(data)
        if identity.get("demo"):
            return
        if not identity.get("discovery_enabled", True):
            return
        if (data or {}).get("discovery_asked"):
            return
        if result.get("intent") in ("identite", "memoire", "souvenir",
                                    "oubli", "accueil", "aide",
                                    "incompris", "deduction"):
            return
        if result.get("proposal"):
            return
        if not identity.get("linked_member"):
            result["follow_up"] = (
                "Au fait, pour mieux vous connaître : quel membre du "
                "foyer êtes-vous ? Dites-moi par exemple « je suis "
                + ((data.get("members") or [{}])[0].get("name")
                   or "…")
                + " » et je vous demanderai confirmation avant de "
                "le retenir.")
        elif not _memories(data):
            result["follow_up"] = (
                "Si vous voulez, apprenez-moi une préférence : dites "
                "« souviens-toi que je préfère les tableaux » et je "
                "la retiendrai pour nos prochaines conversations. "
                "Vous pourrez l'oublier à tout moment.")

    def _answer_question(self, question: str, data: dict, today: date | None = None) -> dict:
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
            preferred = _preferred_name(data)
            return _answer(
                "accueil",
                ("Bonjour " + preferred + ", je suis Milow, "
                 "l'assistant de votre ménage. " if preferred else
                 "Bonjour, je suis Milow, l'assistant de votre ménage. ") +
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

        # -- dialogue : identité, mémoire, déduction ------------------
        dialogue = self._dialogue(question, q, tools, data)
        if dialogue is not None:
            return dialogue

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

        if any(w in q for w in ("pointage", "pointee", "pointees", "rapproche",
                                 "rapprochement", "jalon", "ecart")):
            summaries = (data or {}).get("reconciliation") or []
            counts = {"saisie": 0, "pointee": 0, "rapprochee": 0}
            for tx in tools.transactions:
                status = tx.get("pointage_status") or "saisie"
                if status in counts:
                    counts[status] += 1
            rows = []
            for summary in summaries:
                gap = summary.get("gap")
                reference = summary.get("reference_milestone") or {}
                rows.append([
                    summary.get("account_name") or "",
                    (f"{money(reference.get('bank_balance'))} le {reference.get('date')}"
                     if reference else "aucun jalon confirmé"),
                    money(summary.get("pointed_since_total")),
                    money(gap) if gap is not None else "non calculable",
                ])
            gaps = [s for s in summaries if s.get("gap") is not None
                    and abs(float(s["gap"])) >= 0.005]
            text = (f"Pointage : {counts['rapprochee']} opération(s) rapprochée(s), "
                    f"{counts['pointee']} pointée(s), {counts['saisie']} en saisie. ")
            if gaps:
                text += "Écart(s) à expliquer : " + ", ".join(
                    f"{s.get('account_name')} {money(s.get('gap'))}" for s in gaps) + "."
            elif summaries:
                text += "Aucun écart de rapprochement non nul sur les comptes avec jalon confirmé."
            else:
                text += "Aucun jalon de solde confirmé pour l'instant."
            return _answer(
                "pointage", text,
                table={"columns": ["Compte", "Dernier jalon confirmé",
                                   "Pointées depuis", "Écart"],
                       "rows": rows} if rows else None,
                links=[{"label": "Ouvrir les comptes", "href": "#comptes"}],
                sources=["Écart = solde cible − (dernier jalon confirmé + "
                         "opérations pointées signées depuis ce jalon). "
                         "Lecture seule : Milow ne pointe rien."],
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

    # -- dialogue itératif : identité, mémoire, déduction ------------
    def _dialogue(self, question, q, tools, data):
        """Intentions de dialogue, ou None si la question est métier.

        Lecture seule sur le ménage : les seules écritures possibles
        sont les souvenirs de Milow, demandées explicitement ou
        confirmées dans le chat (proposition Oui/Non).
        """
        identity = _identity(data)
        memories = _memories(data)

        # Souvenir explicite : « souviens-toi que… », « retiens que… »
        explicit = re.search(
            r"(?:souviens[- ]toi|retiens|note|memorise|garde en memoire)"
            r"\s+(?:que\s+|de\s+)?(.+)$", question.strip(),
            re.IGNORECASE)
        if explicit and any(w in q for w in (
                "souviens", "retiens", "memorise", "garde en memoire")):
            text = explicit.group(1).strip(" .")
            if not text:
                return _answer(
                    "souvenir",
                    "Dites-moi quoi retenir, par exemple : "
                    "« souviens-toi que je préfère les tableaux ».")
            if is_sensitive(text):
                return _answer(
                    "souvenir",
                    "Je préfère ne pas retenir ce type d'information "
                    "sensible dans ma mémoire de dialogue. Je peux "
                    "retenir des préférences pratiques : affichage, "
                    "habitudes de gestion, objectifs du moment.")
            if identity.get("demo"):
                return _answer(
                    "souvenir",
                    "En démonstration, je ne retiens rien : aucun "
                    "souvenir n'est enregistré. Dans votre foyer, "
                    "je l'aurais noté pour nos prochaines "
                    "conversations.")
            return _answer(
                "souvenir",
                f"C'est noté, je retiens : « {text} ». Vous pouvez "
                "me demander « qu'est-ce que tu sais de moi ? » ou "
                "« oublie… » à tout moment.",
                sources=["Souvenir explicite, isolé par foyer et "
                         "par utilisateur, visible et effaçable "
                         "dans la vue Milow."],
                action={"type": "remember", "text": text,
                        "source": "explicite"})

        # Oubli : proposition de suppression confirmée.
        if q.startswith("oublie") or " oublie " in f" {q} ":
            target = re.sub(r"^.*oublie\s+", "", q).strip()
            if target in ("tout", "tous", "mes souvenirs",
                          "tout ce que tu sais"):
                if not memories:
                    return _answer("oubli",
                                   "Je n'ai aucun souvenir à oublier "
                                   "pour l'instant.")
                return _answer(
                    "oubli",
                    f"Vous voulez que j'oublie mes {len(memories)} "
                    "souvenir(s) sur vous ?",
                    proposal=_proposal(
                        "forget_all", "Tout oublier",
                        {"type": "forget_all"},
                        confirm_label="Oui, oublie tout"))
            matches = [m for m in memories
                       if target and target in normalize(m.get("text"))]
            if not matches:
                return _answer(
                    "oubli",
                    "Je ne trouve pas de souvenir correspondant. "
                    "Demandez-moi « qu'est-ce que tu sais de moi ? » "
                    "pour voir la liste, ou effacez-les dans la vue "
                    "Milow.",
                    links=[{"label": "Ouvrir Milow",
                            "href": "#module/milow"}])
            memory = matches[0]
            return _answer(
                "oubli",
                f"Vous voulez que j'oublie : « {memory.get('text')} » "
                f"(noté le {_memory_date(memory) or 'date inconnue'}) ?",
                proposal=_proposal(
                    "forget", "Oublier ce souvenir",
                    {"type": "forget", "memory_id": memory.get("id")},
                    confirm_label="Oui, oublie-le"))

        # « Je suis <membre> » : lien compte <-> membre, à confirmer.
        je_suis = re.search(r"\bje suis\s+(.+)$", q)
        if je_suis and "qui" not in q:
            wanted = je_suis.group(1).strip()
            member = next(
                (m for m in tools.composition()
                 if normalize(m.get("name")) == wanted
                 or normalize(m.get("name")).startswith(wanted)
                 or wanted in normalize(m.get("name"))),
                None)
            if member:
                if identity.get("demo"):
                    return _answer(
                        "identite",
                        "En démonstration, je ne retiens aucun lien "
                        "d'identité. Dans votre foyer, je vous "
                        "demanderais confirmation, puis je saurais "
                        f"que vous êtes {member.get('name')}.")
                return _answer(
                    "identite",
                    f"Vous êtes donc {member.get('name')}, membre "
                    "de ce foyer. Je retiens ce lien entre votre "
                    "compte et ce membre ?",
                    proposal=_proposal(
                        "link_member",
                        f"Lier votre compte à {member.get('name')}",
                        {"type": "link_member",
                         "member_id": member.get("id"),
                         "member_name": member.get("name")},
                        confirm_label="Oui, c'est moi"))
            return _answer(
                "identite",
                "Je ne trouve pas ce nom parmi les membres actifs "
                "du foyer. Vérifiez l'orthographe, ou encodez le "
                "membre dans la fiche Foyer.",
                links=[{"label": "Ouvrir le foyer", "href": "#household"}])

        # Préférence énoncée sans demande explicite : proposition.
        if any(w in q for w in ("je prefere", "j aime mieux",
                                "je veux toujours", "affiche toujours")):
            text = question.strip(" .")
            if is_sensitive(text):
                return _answer(
                    "souvenir",
                    "Je préfère ne pas retenir ce type d'information "
                    "sensible dans ma mémoire de dialogue.")
            if identity.get("demo"):
                return _answer(
                    "souvenir",
                    "En démonstration, je ne retiens rien. Dans "
                    "votre foyer, je vous proposerais de retenir "
                    "cette préférence.")
            return _answer(
                "souvenir",
                "Je peux retenir cette préférence pour nos "
                f"prochaines conversations : « {text} » ?",
                proposal=_proposal(
                    "remember", "Retenir cette préférence",
                    {"type": "remember", "text": text,
                     "source": "propose"}))

        # Identité : qui suis-je, mon nom, mon rôle, mon foyer.
        if any(w in q for w in ("qui suis je", "comment je m appelle",
                                "mon nom", "mon role",
                                "de quel foyer", "quel foyer",
                                "je fais partie")):
            return self._identity_answer(tools, data)

        # Ce que Milow sait de l'utilisateur.
        if any(w in q for w in ("que sais tu de moi",
                                "qu est ce que tu sais de moi",
                                "tes souvenirs", "ta memoire",
                                "que retiens tu", "souvenirs sur moi")):
            return self._memory_answer(tools, data)

        # Déductions prudentes, présentées comme telles.
        if any(w in q for w in ("deduis", "deduction", "observation",
                                "que remarques", "ton analyse de moi")):
            return self._deduction_answer(tools, data)

        return None

    def _identity_answer(self, tools, data):
        identity = _identity(data)
        email = identity.get("email") or ""
        method = identity.get("method") or ""
        role = identity.get("role") or ""
        household = identity.get("household_label") or ""
        linked = identity.get("linked_member") or {}
        preferred = _preferred_name(data)
        parts = []
        if identity.get("demo"):
            parts.append(
                "Vous visitez la démonstration de GestiMénage : "
                "compte fictif, foyer fictif, rien n'est retenu.")
        elif email and email != "Gestionnaire":
            parts.append(
                f"Votre compte connecté est {email}"
                + (f" (connexion {method})" if method else "")
                + (f", avec le rôle {role}" if role else "")
                + ".")
        elif email:
            parts.append(
                "Vous êtes connecté comme gestionnaire du foyer "
                "(compte local, sans adresse e-mail nominative).")
        else:
            parts.append(
                "Je ne vois pas de compte nominatif dans cette "
                "session.")
        if household:
            parts.append(f"Vous gérez le foyer « {household} ».")
        members = tools.composition()
        if linked.get("name"):
            parts.append(
                f"D'après le lien que vous m'avez confirmé, vous "
                f"êtes {linked['name']}"
                + (f" ({linked['relationship']})"
                   if linked.get("relationship") else "")
                + ", membre de ce foyer.")
        elif members and not identity.get("demo"):
            names = ", ".join(m.get("name") or "" for m in members)
            parts.append(
                "Je ne sais pas encore lequel des membres vous "
                f"êtes ({names}). Dites-moi « je suis … » et je "
                "vous demanderai confirmation avant de le retenir.")
        if preferred:
            parts.append(
                f"D'après ce que vous m'avez dit, je vous appelle "
                f"{preferred}.")
        return _answer(
            "identite", " ".join(parts),
            links=[{"label": "Ouvrir le foyer", "href": "#household"},
                   {"label": "Ouvrir Milow", "href": "#module/milow"}],
            sources=[
                "Compte et rôle : session de connexion. "
                "Membre lié : uniquement après votre confirmation. "
                "Ce que j'ignore, je le dis plutôt que de le deviner.",
            ])

    def _memory_answer(self, tools, data):
        identity = _identity(data)
        memories = _memories(data)
        linked = identity.get("linked_member") or {}
        intro = []
        if identity.get("demo"):
            intro.append("En démonstration, mes souvenirs sont "
                         "fictifs et rien n'est enregistré.")
        if linked.get("name"):
            intro.append(f"Vous m'avez confirmé être "
                         f"{linked['name']}, membre de ce foyer.")
        if not memories:
            return _answer(
                "memoire",
                " ".join(intro + [
                    "Je n'ai encore aucun souvenir retenu sur vous. "
                    "Dites-moi par exemple « souviens-toi que je "
                    "préfère les tableaux » et je le noterai, avec "
                    "votre accord, pour nos prochaines "
                    "conversations."]),
                links=[{"label": "Ouvrir Milow",
                        "href": "#module/milow"}],
                sources=["Mémoire de dialogue locale, isolée par "
                         "foyer et par utilisateur."])
        rows = [[m.get("text") or "",
                 _memory_date(m) or "—",
                 "dit explicitement" if m.get("source") == "explicite"
                 else "confirmé dans le chat"]
                for m in memories]
        return _answer(
            "memoire",
            " ".join(intro + [
                f"Voici ce que je retiens de vous "
                f"({len(memories)} souvenir(s)), uniquement parce "
                "que vous me l'avez dit ou confirmé :"]),
            table={"columns": ["Souvenir", "Noté le", "Source"],
                   "rows": rows},
            links=[{"label": "Gérer mes souvenirs",
                    "href": "#module/milow"}],
            sources=["Chaque souvenir peut être oublié : dites "
                     "« oublie… » ou effacez-le dans la vue Milow."])

    def _deduction_answer(self, tools, data):
        """Observations sourcées, présentées comme des déductions."""
        observations = []
        counts = {}
        for tx in tools.transactions:
            if tx.get("member") and tx.get("validated", 1):
                counts[tx["member"]] = counts.get(tx["member"], 0) + 1
        if counts:
            name, count = max(counts.items(), key=lambda item: item[1])
            observations.append(
                f"Le membre qui apparaît le plus dans les "
                f"opérations validées est {name} ({count} "
                "opération(s) sur la période lue) : c'est peut-être "
                "la personne qui encode le plus souvent, pas "
                "forcément vous.")
        rows_data, _total = tools.balances()
        if rows_data:
            main = max(rows_data,
                       key=lambda a: abs(float(a.get("balance") or 0)))
            observations.append(
                f"Le compte au solde le plus important semble être "
                f"« {main.get('name')} » "
                f"({money(main.get('balance'))}) : je le déduis du "
                "solde encodé, sans savoir si c'est votre compte "
                "principal au quotidien.")
        identity = _identity(data)
        if not identity.get("linked_member") and not identity.get("demo"):
            observations.append(
                "Je ne sais pas encore quel membre vous êtes : "
                "dites-moi « je suis … » et je retiendrai le lien "
                "après votre confirmation.")
        if not observations:
            return _answer(
                "deduction",
                "Je n'ai pas assez de données encodées pour déduire "
                "quoi que ce soit de prudent pour l'instant.")
        return _answer(
            "deduction",
            "Voici mes observations, à prendre comme des déductions "
            "à confirmer, pas comme des faits : "
            + " ".join(observations),
            sources=["Déductions datées du jour, calculées sur les "
                     "données encodées du foyer, lecture seule. "
                     "Rien n'est retenu sans votre accord explicite."])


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
