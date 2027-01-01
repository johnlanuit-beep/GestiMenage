"""Moteur de Milow : outils de lecture + intentions en français.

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

import difflib
import re
import unicodedata
from datetime import date

MONTHS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]

SUGGESTIONS = [
    "Qui est mon conjoint ?",
    "Qui vit dans le foyer ?",
    "Qui sont les enfants ?",
    "Qui paie quoi ce mois-ci ?",
    "Quel est le solde total de nos comptes ?",
    "Combien avons-nous dépensé ce mois-ci ?",
    "Quelles sont nos dépenses par catégorie ce mois-ci ?",
    "Quelle est notre plus grosse dépense ce mois-ci ?",
    "Où en sont nos projets ?",
    "Quels emprunts sont encore en cours ?",
    "Fais-moi un résumé du ménage",
    "Qui suis-je ?",
    "Qu'est-ce que tu sais de moi ?",
    "Ajoute une dépense de 42,50 € courses",
    "Ajoute une échéance contrôle technique le 15 mars",
]

# États d'avatar pilotés par l'échange (voir milow.js / app.css) :
# repos vivant, écoute pendant la frappe, réflexion pendant le calcul,
# petit geste de réussite, clarification interrogative, incompréhension
# douce, salutation à l'ouverture, au revoir à la fermeture. L'image
# reste l'identité visuelle exacte, transparente, animée en CSS.
AVATAR_STATES = (
    "idle", "listening", "thinking", "success",
    "question", "error", "greeting", "farewell",
)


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


# -- liens familiaux : encodés, déductibles ou inconnus ----------------
# Le champ « relationship » est la place dans la famille (Père, Mère,
# Fils, Fille, Conjoint(e)…), « marital_status » l'état civil encodé
# (Célibataire, Marié, Cohabitant). Milow ne déduit un lien que de ces
# champs explicites, présente la déduction comme telle avec sa source
# et ne la retient qu'après confirmation (mémoire consentie). Le seul
# nom de famille commun ne suffit jamais à conclure.
SPOUSE_ROLES = {
    "conjoint", "conjointe", "conjoint e", "cohabitant", "cohabitante",
    "cohabitant e", "epoux", "epouse", "mari", "femme", "partenaire",
    "compagnon", "compagne",
}
CHILD_ROLES = {
    "fils", "fille", "beau fils", "belle fille", "autre enfant", "enfant",
}
PARENT_ROLES = {"pere", "mere", "parent"}
COUPLE_STATUSES = {"marie", "mariee", "cohabitant", "cohabitante",
                   "en couple"}


def _role(member) -> str:
    return normalize((member or {}).get("relationship"))


def _marital(member) -> str:
    return normalize((member or {}).get("marital_status"))


def _is_adult(member) -> bool:
    return _role(member) not in CHILD_ROLES and not member.get("dependent")


def _linked_member(tools, data):
    """Membre lié au compte après confirmation, retrouvé dans le foyer."""
    linked = _identity(data).get("linked_member") or {}
    if not linked:
        return None
    for member in tools.composition():
        if member.get("id") == linked.get("id") or (
                linked.get("name")
                and normalize(member.get("name")) == normalize(linked["name"])):
            return member
    return linked


def _member_named(tools, question_norm):
    """Membre actif dont le nom complet apparaît dans la question."""
    candidates = [
        m for m in tools.composition()
        if normalize(m.get("name"))
        and normalize(m.get("name")) in question_norm
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda m: len(normalize(m.get("name"))))


def _spouse_label(member, question_norm="") -> str:
    role = _role(member)
    if role in ("mere", "femme", "epouse", "conjointe", "compagne",
                "cohabitante"):
        if ("epouse" in question_norm or "femme" in question_norm) and (
                _marital(member) in ("marie", "mariee")
                or role in ("epouse", "femme")):
            return "épouse"
        return "conjointe"
    if role in ("pere", "mari", "epoux", "conjoint", "compagnon",
                "cohabitant"):
        if ("epoux" in question_norm or "mari" in question_norm) and (
                _marital(member) in ("marie", "mariee")
                or role in ("epoux", "mari")):
            return "époux"
        return "conjoint"
    return "conjoint(e)"


def _spouse_from_memory(tools, data):
    """Conjoint retenu après confirmation explicite de l'utilisateur."""
    patterns = (
        r"(?:mon conjoint|ma conjointe|mon epouse|mon epoux|ma femme|"
        r"mon mari|mon partenaire|ma partenaire|mon compagnon|"
        r"ma compagne)\s+est\s+(.+)$",
        r"^(.+?)\s+est\s+(?:mon conjoint|ma conjointe|mon epouse|"
        r"mon epoux|ma femme|mon mari|mon partenaire|ma partenaire)$",
    )
    for memory in _memories(data):
        text = normalize(memory.get("text"))
        for pattern in patterns:
            match = re.search(pattern, text)
            if not match:
                continue
            name_norm = match.group(1).strip()
            member = next(
                (m for m in tools.composition()
                 if normalize(m.get("name")) == name_norm
                 or normalize(m.get("name")).startswith(name_norm)),
                None)
            return {"member": member,
                    "name": (member or {}).get("name") or name_norm.title(),
                    "memory": memory}
    return None


def _children(tools):
    return [m for m in tools.composition() if _role(m) in CHILD_ROLES]


def _resolve_spouse(tools, data):
    """Résout le conjoint sans jamais inventer.

    Retourne un dict : status encode/deduit/memoire/inconnu/ambigu/
    sans_lien, member éventuel, evidence (sources explicites) et,
    quand le compte n'est lié à aucun membre, couple éventuel du foyer.
    """
    members = tools.composition()
    linked = _linked_member(tools, data)
    remembered = _spouse_from_memory(tools, data)
    if remembered:
        return {"status": "memoire", "member": remembered["member"],
                "name": remembered["name"], "memory": remembered["memory"],
                "evidence": ["souvenir confirmé par vous dans le chat"]}
    spouse_role = [m for m in members if _role(m) in SPOUSE_ROLES]
    fathers = [m for m in members if _role(m) == "pere"]
    mothers = [m for m in members if _role(m) == "mere"]
    couple = None
    if len(fathers) == 1 and len(mothers) == 1 and (
            _marital(fathers[0]) in COUPLE_STATUSES
            and _marital(mothers[0]) in COUPLE_STATUSES):
        couple = (fathers[0], mothers[0])
    if linked is None:
        if len(spouse_role) == 2:
            return {"status": "sans_lien", "member": None,
                    "couple": tuple(spouse_role),
                    "evidence": ["deux membres encodés « Conjoint(e) »"]}
        if len(spouse_role) == 1:
            return {"status": "sans_lien", "member": spouse_role[0],
                    "couple": None,
                    "evidence": [f"{spouse_role[0].get('name')} est le seul "
                                 "membre encodé « Conjoint(e) »"]}
        if couple:
            return {"status": "sans_lien", "member": None, "couple": couple,
                    "evidence": ["un membre encodé « Père » et un membre "
                                 "encodé « Mère », tous deux d'état civil "
                                 "en couple"]}
        return {"status": "inconnu", "member": None, "evidence": []}
    others = [m for m in spouse_role if m.get("id") != linked.get("id")]
    if len(others) == 1:
        return {"status": "encode", "member": others[0],
                "evidence": [f"lien encodé « {others[0].get('relationship')} » "
                             "dans la fiche du foyer",
                             f"votre compte est lié à {linked.get('name')} "
                             "après votre confirmation"]}
    if len(others) > 1:
        return {"status": "ambigu", "member": None, "candidates": others,
                "evidence": ["plusieurs membres encodés « Conjoint(e) »"]}
    if couple and linked.get("id") in (couple[0].get("id"),
                                       couple[1].get("id")):
        partner = couple[1] if linked.get("id") == couple[0].get("id") \
            else couple[0]
        evidence = [
            f"vous êtes encodé « {linked.get('relationship')} » et "
            f"{partner.get('name')} est encodé(e) "
            f"« {partner.get('relationship')} »",
            "état civil encodé en couple des deux côtés",
        ]
        if _children(tools):
            evidence.append("des enfants sont encodés dans le foyer")
        return {"status": "deduit", "member": partner, "evidence": evidence}
    # Deux seuls adultes, tous deux d'état civil en couple : déduction
    # des champs explicites, à confirmer, jamais un fait.
    adults = [m for m in members if _is_adult(m)]
    if len(adults) == 2 and _marital(linked) in COUPLE_STATUSES:
        partner = next((m for m in adults
                        if m.get("id") != linked.get("id")), None)
        if partner and _marital(partner) in COUPLE_STATUSES:
            return {"status": "deduit", "member": partner,
                    "evidence": [
                        "vous êtes les deux seuls adultes actifs du foyer",
                        "état civil encodé en couple des deux côtés"]}
    if _role(linked) in ("pere", "mere"):
        opposite = mothers if _role(linked) == "pere" else fathers
        if len(opposite) == 1:
            return {"status": "inconnu", "member": opposite[0],
                    "evidence": [
                        f"{opposite[0].get('name')} est encodé(e) "
                        f"« {opposite[0].get('relationship')} », mais "
                        "l'état civil en couple des deux côtés n'est pas "
                        "encodé : je ne conclus pas à un lien conjugal"]}
    return {"status": "inconnu", "member": None, "evidence": []}


def _deduction_badge(status, evidence):
    labels = {
        "encode": "Fait encodé dans le foyer",
        "deduit": "Déduction à confirmer",
        "memoire": "Confirmé par vous, retenu avec votre accord",
        "inconnu": "Information absente, rien n'est inventé",
        "ambigu": "Plusieurs possibilités encodées",
        "sans_lien": "Compte non lié à un membre",
    }
    return {"certainty": status,
            "label": labels.get(status, status),
            "evidence": list(evidence or [])}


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


def _avatar_state_for(intent, proposal=None, explicit=None):
    """État d'avatar correspondant à la réponse, sobre et transparent."""
    if explicit in AVATAR_STATES:
        return explicit
    if intent == "incompris":
        return "error"
    if intent == "accueil":
        return "greeting"
    if intent == "au_revoir":
        return "farewell"
    if proposal or intent == "clarification":
        return "question"
    return "success"


def _answer(intent, text, table=None, chart=None, links=None, sources=None,
            proposal=None, action=None, avatar_state=None, deduction=None):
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
        # État visuel de l'avatar pour cette réponse et, quand la
        # réponse repose sur un lien familial, son degré de certitude
        # sourcé : "encode", "deduit", "memoire" ou "inconnu".
        "avatar_state": _avatar_state_for(intent, proposal, avatar_state),
        "deduction": deduction,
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
                                    "incompris", "deduction",
                                    "relationnel", "clarification",
                                    "au_revoir", "conversation"):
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
                "Je réponds chiffres à l'appui, sur "
                "vos comptes, vos opérations, vos emprunts, vos projets "
                "et les modules activés. Je peux aussi préparer une "
                "écriture simple (opération, plan d'entretien fait, "
                "note ou échéance) que vous validez sur une carte "
                "avant tout enregistrement. Posez-moi une question, ou "
                "choisissez-en une ci-dessous.",
                sources=["Milow n'écrit rien sans votre confirmation sur la carte."],
            )

        if any(w in q for w in ("aide", "que peux tu",
                                 "tes competences", "fonctionnalite")) \
                or ("que sais tu" in q and "de moi" not in q):
            return _answer(
                "aide",
                "Je peux vous dire qui vit dans le foyer, qui est "
                "votre conjoint ou vos enfants d'après les liens "
                "encodés, qui paie quoi, le solde de vos comptes, "
                "vos recettes et dépenses d'un mois ou d'une année, "
                "vos dépenses par catégorie, votre plus grosse "
                "dépense, vos emprunts en cours, l'avancement de vos "
                "projets, qui doit quoi dans les dépenses partagées, "
                "la garde et la pension alimentaire, les soins des "
                "animaux, l'inventaire et les rôles du foyer réel, "
                "la consommation et les échéances du véhicule, les "
                "garanties et entretiens de la maison, les relevés "
                "et la consommation d'énergie, vos plans "
                "d'entretien (maison, véhicule, jardin, appareils) "
                "et leurs prochaines échéances (si ces modules "
                "sont activés), et un résumé d'ensemble. Si un module "
                "(pension, fiscal, voyages…) est activé, je peux "
                "aussi en résumer l'essentiel. Quand un lien n'est "
                "que déductible, je le présente comme une déduction "
                "à confirmer, jamais comme un fait. Je cite toujours ma "
                "source. Pour écrire : « ajoute une dépense de "
                "42,50 € courses », « marque l'entretien chaudière "
                "fait », « ajoute une échéance contrôle technique "
                "le 15 mars » — je prépare une carte de validation, "
                "rien n'est écrit sans votre confirmation, tout "
                "est journalisé et annulable. Jamais de suppression, "
                "de modification de solde ni de transfert.",
            )

        # -- foyer réel (Lot 4) : avant le relationnel et les emprunts,
        # « qui doit quoi » et « remboursements entre membres » ne sont
        # ni une question de lien ni un crédit.
        foyer_answer = self._foyer(q, tools)
        if foyer_answer is not None:
            return foyer_answer

        # -- plans d'entretien (maison, véhicule, jardin,
        # appareils) : avant le Lot 5, leurs déclencheurs sont
        # spécifiques (« plan d'entretien », jardin, appareils) ;
        # les questions génériques restent au Lot 5.
        plans_answer = self._plans_entretien(q, tools)
        if plans_answer is not None:
            return plans_answer

        # -- véhicule, maison, énergie (Lot 5) : lecture seule.
        quotidien_answer = self._quotidien(q, tools)
        if quotidien_answer is not None:
            return quotidien_answer

        # -- conversation et questions relationnelles -----------------
        # Avant le dialogue identité/mémoire pour « X est mon épouse »
        # ou « je suis marié avec X », mais le gestionnaire laisse
        # passer souvenirs explicites, oublis et préférences.
        relational = self._relational(
            question, q, tools, data, period, period_label, period_source)
        if relational is not None:
            return relational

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
                     m.get("marital_status") or "—",
                     "À charge" if m.get("dependent") else "—"]
                    for m in members]
            names = ", ".join(m.get("name") or "" for m in members)
            return _answer(
                "composition",
                f"Le ménage compte {len(members)} membre(s) actif(s) : {names}.",
                table={"columns": ["Membre", "Lien", "État civil",
                                   "Situation"], "rows": rows},
                links=[{"label": "Ouvrir le foyer", "href": "#household"}],
                sources=["Source : membres actifs du foyer, lien et "
                         "état civil tels qu'encodés."],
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
            "vous le dire plutôt qu'inventer une réponse. Vous pouvez "
            "la reformuler simplement, par exemple : « qui est mon "
            "conjoint ? », « qui vit ici ? », « qui paie quoi ce "
            "mois-ci ? », « quel est le solde de nos comptes ? » ou "
            "« combien avons-nous dépensé ce mois-ci ? » — ou "
            "choisissez une suggestion ci-dessous.",
            sources=["Moteur local déterministe : compréhension du "
                     "français courant du foyer, aucun appel externe."],
        )

    # -- conversation et relations familiales -------------------------
    def _foyer(self, q, tools):
        """Foyer réel (Lot 4) : lecture seule, sources citées.

        Ne répond que si le plugin est actif pour le foyer ; sinon le
        dit et indique où l'activer, sans inventer de chiffres.
        """
        triggers = (
            "qui doit quoi", "doit quoi", "depenses partagees",
            "depense partagee", "remboursement entre", "remboursements entre",
            "soldes entre", "solde entre", "reglement propose",
            "pension alimentaire", "garde alternee", "rythme de garde",
            "inventaire", "garanties des objets", "vaccin",
            "veterinaire", "roles du foyer", "droits des membres",
            "foyer reel", "participation aux charges",
        )
        if not any(w in q for w in triggers):
            return None
        foyer = (tools.data.get("modules") or {}).get("foyer")
        if foyer is None:
            return _answer(
                "foyer",
                "Le module Foyer réel n'est pas activé pour ce foyer : "
                "je ne peux donc pas répondre sur les dépenses "
                "partagées, la garde, les soins des animaux ou "
                "l'inventaire. Activez-le dans Paramètres > Plugins, "
                "encodez-y vos données, et je répondrai chiffres à "
                "l'appui.",
                links=[{"label": "Ouvrir les paramètres",
                        "href": "#parametres"}],
                sources=["Source : activation des plugins du foyer."],
            )
        link = [{"label": "Ouvrir Foyer réel", "href": "#module/foyer"}]
        if any(w in q for w in ("pension alimentaire", "garde")):
            children = foyer.get("children") or []
            if not children:
                return _answer(
                    "foyer_garde",
                    "Aucune fiche enfant n'est encodée dans Foyer réel : "
                    "ni rythme de garde, ni pension alimentaire à "
                    "suivre pour l'instant.",
                    links=link,
                    sources=["Source : fiches enfants du module "
                             "Foyer réel."])
            rows = [[
                c.get("name") or "",
                c.get("garde_label") or "—",
                c.get("rythme_label") or "—",
                (money(c.get("pension_amount"))
                 + (" reçue" if c.get("pension_direction") == "recue"
                    else " versée")
                 + f", le {c.get('pension_day')}")
                if c.get("pension_direction") in ("recue", "versee")
                else "—",
                c.get("next_review_date") or "—",
            ] for c in children]
            return _answer(
                "foyer_garde",
                f"{len(children)} fiche(s) enfant dans Foyer réel. "
                "Rythmes et pensions sont informatifs : je constate, "
                "je n'arbitre pas.",
                table={"columns": ["Enfant", "Garde", "Rythme",
                                   "Pension alimentaire", "Révision"],
                       "rows": rows},
                links=link,
                sources=["Source : fiches enfants et garde du module "
                         "Foyer réel, telles qu'encodées."])
        if any(w in q for w in ("vaccin", "veterinaire", "animal",
                                "animaux")):
            pets = foyer.get("pets") or []
            if not pets:
                return _answer(
                    "foyer_animaux",
                    "Aucun animal n'est encodé dans le foyer : "
                    "ajoutez-les dans Mon ménage, leur suivi de soins "
                    "vivra dans Foyer réel.",
                    links=link,
                    sources=["Source : animaux du foyer et suivi de "
                             "soins Foyer réel."])
            rows = [[p.get("name") or "", p.get("species") or "—",
                     p.get("vet_name") or "—",
                     p.get("next_vaccine_date") or "—",
                     p.get("next_vet_date") or "—"] for p in pets]
            return _answer(
                "foyer_animaux",
                f"{len(pets)} animal(aux) suivi(s) dans le foyer.",
                table={"columns": ["Animal", "Espèce", "Vétérinaire",
                                   "Prochain vaccin",
                                   "Prochain rendez-vous"],
                       "rows": rows},
                links=link,
                sources=["Source : fiches animaux du foyer et suivi "
                         "de soins du module Foyer réel."])
        if "inventaire" in q or "garanties des objets" in q:
            inv = foyer.get("inventory") or {}
            rows = [[c.get("category") or "", str(c.get("count") or 0),
                     money(c.get("current_value"))]
                    for c in inv.get("by_category") or []]
            return _answer(
                "foyer_inventaire",
                f"L'inventaire du foyer compte {inv.get('count') or 0} "
                f"objet(s), pour une valeur actuelle estimée de "
                f"{money(inv.get('current_total'))} "
                f"({inv.get('insured_count') or 0} assuré(s)).",
                table={"columns": ["Catégorie", "Objets",
                                   "Valeur estimée"], "rows": rows}
                if rows else None,
                links=link,
                sources=[inv.get("formula") or
                         "Source : inventaire du module Foyer réel."])
        if any(w in q for w in ("roles du foyer", "droits des membres",
                                "participation aux charges")):
            members = foyer.get("members") or []
            rows = [[m.get("name") or "", m.get("role_label") or "—",
                     m.get("presence_label") or "—",
                     m.get("participation_label") or "—",
                     "déclaré" if m.get("declared") else "proposé"]
                    for m in members]
            return _answer(
                "foyer_roles",
                "Rôles, présences et participations tels que déclarés "
                "dans Foyer réel. Un rôle « proposé » n'a pas encore "
                "été tranché par le gestionnaire.",
                table={"columns": ["Membre", "Rôle", "Présence",
                                   "Participation", "État"],
                       "rows": rows},
                links=link,
                sources=["Source : membres du foyer et rôles déclarés "
                         "dans le module Foyer réel."])
        # Par défaut : qui doit quoi.
        persons = foyer.get("persons") or []
        open_persons = [p for p in persons
                        if abs(float(p.get("balance") or 0)) >= 0.01]
        if not persons:
            return _answer(
                "foyer_soldes",
                "Aucune dépense partagée n'est encodée dans Foyer "
                "réel : personne ne doit rien à personne pour "
                "l'instant, du moins dans l'outil.",
                links=link,
                sources=["Source : dépenses partagées et "
                         "remboursements du module Foyer réel."])
        if not open_persons:
            return _answer(
                "foyer_soldes",
                "Tout le monde est à jour : les soldes des dépenses "
                "partagées sont à 0 € pour chaque membre et tiers.",
                links=link,
                sources=[foyer.get("formula") or
                         "Source : module Foyer réel."])
        rows = [[p.get("name") or ""
                 + (" (tiers)" if p.get("is_tiers") else ""),
                 money(p.get("advanced")), money(p.get("owed")),
                 money(p.get("balance")),
                 "on lui doit" if float(p.get("balance") or 0) > 0
                 else "il/elle doit"] for p in open_persons]
        settlements = foyer.get("settlements") or []
        proposal = ""
        if settlements:
            proposal = " Règlement proposé en un minimum de " \
                "virements : " + " ; ".join(
                    f"{s.get('from_name')} → {s.get('to_name')} : "
                    f"{money(s.get('amount'))}" for s in settlements) + "."
        return _answer(
            "foyer_soldes",
            "Voici qui doit quoi dans les dépenses partagées."
            + proposal,
            table={"columns": ["Personne", "Avancé", "Parts dues",
                               "Solde", "Sens"], "rows": rows},
            links=link,
            sources=[foyer.get("formula") or
                     "Source : module Foyer réel."])

    def _plans_entretien(self, q, tools):
        """Plans d'entretien : lecture seule, sources.

        Ne répond que si le plugin concerné est actif pour le
        foyer ; sinon le dit et indique où l'activer, sans
        inventer. « Plans d'entretien » sans domaine résume les
        plugins d'entretien actifs.
        """
        labels = {"entretien_maison": "Entretien maison",
                  "entretien_vehicule": "Entretien véhicule",
                  "jardin": "Jardin", "appareils": "Appareils"}
        if any(w in q for w in (
                "jardin", "pelouse", "tonte", "tondre", "potager",
                "haie", "taille des arbustes", "hivernage")):
            wanted = ["jardin"]
        elif any(w in q for w in (
                "appareil", "electromenager", "detartrage",
                "lave linge", "lave vaisselle")):
            wanted = ["appareils"]
        elif any(w in q for w in (
                "plan d entretien vehicule",
                "plans d entretien vehicule",
                "plan d entretien voiture",
                "plans d entretien voiture",
                "entretien vehicule planifie",
                "entretiens vehicule planifies")):
            wanted = ["entretien_vehicule"]
        elif any(w in q for w in (
                "plan d entretien maison",
                "plans d entretien maison",
                "plan d entretien du logement",
                "entretien maison planifie",
                "entretiens maison planifies")):
            wanted = ["entretien_maison"]
        elif any(w in q for w in (
                "plan d entretien", "plans d entretien",
                "entretiens planifies", "entretien planifie")):
            wanted = list(labels)
        elif any(w in q for w in (
                "prochains entretiens", "prochain entretien")):
            # Ambigu avec le Lot 5 : ne répondre ici que si un
            # plugin d'entretien est actif, sinon laisser Véhicule /
            # Maison répondre.
            modules = tools.data.get("modules") or {}
            if not any(modules.get(m) is not None for m in labels):
                return None
            wanted = list(labels)
        else:
            return None
        modules = tools.data.get("modules") or {}
        active = [m for m in wanted if modules.get(m) is not None]
        if not active:
            names = " / ".join(labels[m] for m in wanted)
            return _answer(
                wanted[0],
                f"Le(s) module(s) {names} n'est (ne sont) pas "
                "activé(s) pour ce foyer : je ne peux donc pas "
                "répondre sur les plans d'entretien sans inventer. "
                "Activez-le(s) dans Paramètres > Plugins, "
                "encodez-y vos plans, et je répondrai échéances "
                "à l'appui.",
                links=[{"label": "Ouvrir les paramètres",
                        "href": "#parametres"}],
                sources=["Source : activation des plugins du foyer."],
            )
        lines, table = [], None
        for module_id in active:
            summary = modules.get(module_id) or {}
            lines.extend(summary.get("lines") or [])
            if table is None and summary.get("table"):
                table = summary["table"]
        if not lines:
            names = " / ".join(labels[m] for m in active)
            return _answer(
                active[0],
                f"Le(s) module(s) {names} est (sont) activé(s), "
                "mais aucun plan actif n'y est encodé pour "
                "l'instant : je n'ai donc aucune échéance à vous "
                "donner sur ce sujet.",
                links=[{"label": f"Ouvrir {labels[active[0]]}",
                        "href": f"#module/{active[0]}"}],
                sources=[f"Source : module(s) {names}, tel(s) "
                         "qu'encodé(s)."],
            )
        return _answer(
            active[0],
            " ".join(lines),
            table=table,
            links=[{"label": f"Ouvrir {labels[m]}",
                    "href": f"#module/{m}"} for m in active],
            sources=[
                "Source : plans d'entretien encodés par le foyer, "
                "prochaines échéances calculées (dernière "
                "réalisation « faite » + intervalle, ou saison "
                "encodée), détail explicable dans l'écran du "
                "module. Lecture seule : je ne modifie rien."],
        )

    def _quotidien(self, q, tools):
        """Véhicule, Maison, Énergie (Lot 5) : lecture seule, sources.

        Ne répond que si le plugin concerné est actif pour le foyer ;
        sinon le dit et indique où l'activer, sans inventer.
        """
        vehicule_triggers = (
            "vehicule", "voiture", "moto", "controle technique",
            "carburant", "plein", "pneus", "kilometrage",
            "consommation de la voiture", "entretien de la voiture",
            "assurance auto", "assurance voiture")
        maison_triggers = (
            "chaudiere", "ramonage", "vmc", "gouttieres",
            "equipement", "entretien de la maison",
            "entretiens de la maison", "manuel de", "garantie")
        energie_triggers = (
            "electricite", "compteur", "releve", "mazout", "pellets",
            "consommation d'energie", "consommation electrique",
            "consommation de gaz", "consommation d'eau",
            "contrat d'energie", "contrat energie", "facture d'energie")
        if any(w in q for w in vehicule_triggers):
            module_id, label = "vehicule", "Véhicule"
        elif any(w in q for w in energie_triggers) or (
                "consommation" in q and "voiture" not in q):
            module_id, label = "energie", "Énergie"
        elif any(w in q for w in maison_triggers) \
                and "garanties des objets" not in q:
            module_id, label = "maison", "Maison"
        else:
            return None
        summary = (tools.data.get("modules") or {}).get(module_id)
        if summary is None:
            return _answer(
                module_id,
                f"Le module {label} n'est pas activé pour ce foyer : "
                "je ne peux donc pas répondre sur ce sujet sans "
                "inventer. Activez-le dans Paramètres > Plugins, "
                "encodez-y vos données, et je répondrai chiffres à "
                "l'appui.",
                links=[{"label": "Ouvrir les paramètres",
                        "href": "#parametres"}],
                sources=["Source : activation des plugins du foyer."],
            )
        lines = summary.get("lines") or []
        if not lines:
            return _answer(
                module_id,
                f"Le module {label} est activé, mais rien n'y est "
                "encodé pour l'instant : je n'ai donc aucun chiffre "
                "à vous donner sur ce sujet.",
                links=[{"label": f"Ouvrir {label}",
                        "href": f"#module/{module_id}"}],
                sources=[f"Source : module {label}, tel qu'encodé."],
            )
        return _answer(
            module_id,
            " ".join(lines),
            table=summary.get("table"),
            links=[{"label": f"Ouvrir {label}",
                    "href": f"#module/{module_id}"}],
            sources=[
                f"Source : module {label} (Lot 5), données encodées "
                "par le foyer, calculs explicables dans l'écran du "
                "module. Lecture seule : je ne modifie rien."],
        )

    def _relational(self, question, q, tools, data, period,
                    period_label, period_source):
        """Questions naturelles sur le foyer et ses liens, ou None.

        Lecture seule : réponses sourcées sur les membres actifs, leur
        lien et leur état civil encodés, le membre lié confirmé et les
        souvenirs consentis. Une déduction est présentée comme telle
        et n'est retenue qu'après un Oui explicite dans le chat.
        """
        # Souvenirs explicites, oublis et préférences : dialogue.
        if any(w in q for w in ("souviens", "retiens que", "memorise",
                                "garde en memoire", "oublie",
                                "je prefere", "j aime mieux")):
            return None
        identity = _identity(data)
        demo = bool(identity.get("demo"))
        linked = _linked_member(tools, data)
        members = tools.composition()
        is_question = "?" in str(question or "") or q.startswith(
            ("qui ", "quel", "quelle", "est ce que", "avec qui",
             "combien", "comment", "pourquoi", "ou ", "quand"))

        # -- conversation courante ------------------------------------
        if q in ("merci", "merci milow", "merci beaucoup", "super merci"):
            return _answer(
                "conversation",
                "Avec plaisir. Autre chose sur le foyer, les comptes "
                "ou les projets ?")
        if any(w in q for w in ("comment vas tu", "comment ca va",
                                "ca va milow", "tu vas bien")):
            return _answer(
                "conversation",
                "Je vais bien, merci — prêt à regarder les données du "
                "foyer avec vous, en lecture seule. Et vous, que "
                "voulez-vous vérifier ?")
        if any(w in q for w in ("qui es tu", "tu es qui",
                                "presente toi", "ton nom",
                                "comment tu t appelles")):
            return _answer(
                "conversation",
                "Je suis Milow, l'assistant du ménage intégré à "
                "GestiMénage. Je lis uniquement les données du foyer "
                "actif — membres, liens encodés, comptes, opérations "
                "et modules activés — avec un moteur local, sans "
                "appel externe et sans jamais modifier vos données. "
                "Ce que je retiens de vous ne l'est qu'avec votre "
                "accord, et reste visible et effaçable.",
                sources=["Moteur local déterministe, lecture seule."])
        if any(w in q for w in ("au revoir", "a bientot", "bonne nuit",
                                "je te laisse", "a plus tard")):
            preferred = _preferred_name(data)
            return _answer(
                "au_revoir",
                ("À bientôt" + (f" {preferred}" if preferred else "")
                 + " ! Je reste là, en lecture seule, quand vous "
                 "voudrez revoir un chiffre ou un lien du foyer."))
        if q in ("oui", "non", "oui merci", "non merci", "d accord",
                 "ok", "entendu"):
            return _answer(
                "clarification",
                "Je ne sais pas à quoi vous répondez dans le fil de "
                "la conversation. Si je vous ai proposé de retenir "
                "quelque chose, utilisez les boutons Oui / Non sous "
                "ma proposition ; sinon, dites-moi simplement ce "
                "que vous voulez vérifier.")
        if q in ("et elle", "et lui", "et eux", "et elles", "et ca",
                 "et cela", "pourquoi", "comment ca"):
            return _answer(
                "clarification",
                "De qui ou de quoi parlez-vous exactement ? Nommez "
                "la personne ou le sujet — par exemple « qui est "
                "Camille ? » ou « qui paie quoi ce mois-ci ? » — et "
                "je vous répondrai avec la source.")

        spouse_terms = ("conjoint", "conjointe", "epouse", "epoux",
                        "ma femme", "mon mari", "partenaire",
                        "compagnon", "compagne", "ma moitie",
                        "partage ma vie", "en couple avec qui",
                        "avec qui suis je marie", "avec qui je suis marie")
        # Tolérance aux reformulations et petites fautes : un mot
        # proche d'« épouse » ou « conjoint » dans une question en
        # « qui » suffit à comprendre l'intention.
        fuzzy_spouse = False
        if q.startswith("qui") or "avec qui" in q:
            for token in q.split():
                if len(token) >= 5 and any(
                        difflib.SequenceMatcher(
                            None, token, target).ratio() >= 0.82
                        for target in ("epouse", "conjoint", "conjointe")):
                    fuzzy_spouse = True
        named = _member_named(tools, q)

        # -- affirmation d'un lien : proposition de retenir -----------
        statement_member = None
        if not is_question:
            if named and any(term in q for term in spouse_terms) and (
                    " est " in f" {q} " or " c est " in f" {q} "):
                statement_member = named
            married_with = re.search(
                r"(?:marie|mariee|en couple|fiance|fiancee)\s+"
                r"(?:avec|a)\s+(.+)$", q)
            if married_with and named:
                statement_member = named
        if statement_member is not None:
            return self._spouse_statement(
                statement_member, q, tools, data, demo)
        # -- vérification : « est-ce que X est mon épouse ? » ---------
        if named and any(term in q for term in spouse_terms) and (
                q.startswith("est ce que") or " est il " in f" {q} "
                or " est elle " in f" {q} "):
            resolved = _resolve_spouse(tools, data)
            known = resolved.get("member")
            if known and known.get("id") == named.get("id"):
                return self._spouse_answer(q, tools, data, demo)
            if resolved["status"] in ("encode", "memoire") and known:
                return _answer(
                    "relationnel",
                    f"Non, d'après les données dont je dispose : "
                    f"votre {_spouse_label(known, q)} est "
                    f"{known.get('name')}, pas {named.get('name')}.",
                    sources=["; ".join(resolved.get("evidence") or [])],
                    deduction=_deduction_badge(
                        resolved["status"], resolved.get("evidence")))
            return _answer(
                "clarification",
                f"Je ne peux pas le confirmer : aucun lien conjugal "
                f"avec {named.get('name')} n'est encodé dans le "
                "foyer, et je ne déduis pas un conjoint d'un simple "
                "nom de famille commun. Si c'est bien votre "
                f"conjoint(e), dites-moi « {named.get('name')} est "
                "mon conjoint » et je vous proposerai de le retenir "
                "avec votre accord ; vous pouvez aussi encoder le "
                "lien dans la fiche Foyer.",
                links=[{"label": "Ouvrir le foyer", "href": "#household"}],
                sources=["Source consultée : liens et états civils "
                         "encodés des membres actifs."],
                deduction=_deduction_badge("inconnu", []))

        # -- qui est mon conjoint / mon épouse / mon mari… ------------
        if any(term in q for term in spouse_terms) or fuzzy_spouse or (
                "suis je marie" in q or "je suis marie" in q
                and is_question):
            return self._spouse_answer(q, tools, data, demo)

        # -- enfants, parents, fratrie --------------------------------
        if any(w in q for w in ("enfant", "mes fils", "mes filles",
                                "les petits", "gamin")):
            children = _children(tools)
            dependents = [m for m in members if m.get("dependent")
                          and m not in children]
            if not children:
                return _answer(
                    "relationnel",
                    "Aucun enfant n'est encodé comme tel dans le foyer "
                    "(lien Fils, Fille, Beau-fils, Belle-fille ou "
                    "Autre enfant). "
                    + (f"{', '.join(m.get('name') or '' for m in dependents)} "
                       "est/sont à charge, mais je ne les appelle pas "
                       "enfants sans lien encodé. "
                       if dependents else "")
                    + "Encodez le lien dans la fiche Foyer et je "
                    "pourrai vous répondre précisément.",
                    links=[{"label": "Ouvrir le foyer",
                            "href": "#household"}],
                    sources=["Source : liens encodés des membres actifs."],
                    deduction=_deduction_badge("inconnu", []),
                    avatar_state="question")
            names = ", ".join(m.get("name") or "" for m in children)
            relation = ""
            certainty = "encode"
            if linked and _role(linked) in PARENT_ROLES | SPOUSE_ROLES:
                relation = (" D'après votre rôle encodé dans le foyer, "
                            "ce sont vraisemblablement vos enfants : "
                            "c'est une déduction des rôles, pas un lien "
                            "parent-enfant encodé nommément.")
                certainty = "deduit"
            elif linked and _role(linked) in CHILD_ROLES:
                relation = (" Vous êtes vous-même encodé(e) comme "
                            "enfant du foyer : les autres sont "
                            "vraisemblablement votre fratrie, déduction "
                            "des rôles encodés.")
                certainty = "deduit"
            return _answer(
                "relationnel",
                f"Les enfants encodés dans le foyer : {names}."
                + relation,
                table={"columns": ["Enfant", "Lien encodé", "Situation"],
                       "rows": [[m.get("name") or "",
                                 m.get("relationship") or "—",
                                 "À charge" if m.get("dependent") else "—"]
                                for m in children]},
                links=[{"label": "Ouvrir le foyer", "href": "#household"}],
                sources=["Source : liens Fils/Fille/Beau-fils/"
                         "Belle-fille/Autre enfant encodés."],
                deduction=_deduction_badge(
                    certainty, ["liens encodés des membres actifs"]))
        if any(w in q for w in ("mon pere", "ma mere", "les parents",
                                "mes parents", "qui sont les parents")):
            fathers = [m for m in members if _role(m) == "pere"]
            mothers = [m for m in members if _role(m) == "mere"]
            parents = fathers + mothers
            if not parents:
                return _answer(
                    "relationnel",
                    "Aucun membre n'est encodé « Père » ou « Mère » "
                    "dans le foyer, je ne peux donc pas nommer les "
                    "parents. Encodez le lien dans la fiche Foyer si "
                    "vous voulez que je le sache.",
                    links=[{"label": "Ouvrir le foyer",
                            "href": "#household"}],
                    deduction=_deduction_badge("inconnu", []),
                    avatar_state="question")
            names = ", ".join(
                f"{m.get('name')} ({m.get('relationship')})"
                for m in parents)
            note = ""
            certainty = "encode"
            if linked and _role(linked) in CHILD_ROLES:
                note = (" Comme vous êtes encodé(e) comme enfant du "
                        "foyer, ce sont vraisemblablement vos parents : "
                        "déduction des rôles, pas un lien encodé "
                        "nommément.")
                certainty = "deduit"
            elif linked and _role(linked) in PARENT_ROLES:
                note = (" Attention : ce rôle désigne le parent dans "
                        "ce foyer — il peut s'agir de vous ou de votre "
                        "conjoint(e), pas de vos propres parents, qui "
                        "ne sont pas encodés ici.")
            return _answer(
                "relationnel",
                f"Les parents encodés dans le foyer : {names}." + note,
                table={"columns": ["Membre", "Lien encodé"],
                       "rows": [[m.get("name") or "",
                                 m.get("relationship") or "—"]
                                for m in parents]},
                links=[{"label": "Ouvrir le foyer", "href": "#household"}],
                sources=["Source : liens Père/Mère encodés."],
                deduction=_deduction_badge(
                    certainty, ["liens encodés des membres actifs"]))
        if any(w in q for w in ("frere", "soeur", "fratrie")):
            children = _children(tools)
            others = [m for m in children
                      if not linked or m.get("id") != linked.get("id")]
            if linked and _role(linked) in CHILD_ROLES and others:
                names = ", ".join(m.get("name") or "" for m in others)
                return _answer(
                    "relationnel",
                    f"D'après les rôles encodés, votre fratrie dans "
                    f"le foyer serait : {names}. C'est une déduction "
                    "(plusieurs enfants encodés dans le même foyer), "
                    "pas un lien frère/sœur encodé nommément.",
                    links=[{"label": "Ouvrir le foyer",
                            "href": "#household"}],
                    deduction=_deduction_badge(
                        "deduit", ["rôles Fils/Fille encodés"]))
            return _answer(
                "clarification",
                "Je ne peux pas établir la fratrie : il me faudrait "
                "savoir quel membre vous êtes (dites « je suis … ») "
                "et des liens Fils/Fille encodés dans le foyer.",
                links=[{"label": "Ouvrir le foyer", "href": "#household"}],
                deduction=_deduction_badge("inconnu", []))

        # -- qui vit ici / combien sommes-nous -------------------------
        if any(w in q for w in ("qui vit", "qui habite", "vit ici",
                                "habite ici", "combien sommes nous",
                                "combien de personnes",
                                "qui sont les membres",
                                "qui fait partie du foyer",
                                "sous le meme toit")):
            if not members:
                return _answer(
                    "relationnel",
                    "Aucun membre actif n'est encodé dans le foyer.",
                    links=[{"label": "Ouvrir le foyer",
                            "href": "#household"}],
                    deduction=_deduction_badge("inconnu", []),
                    avatar_state="question")
            names = ", ".join(m.get("name") or "" for m in members)
            return _answer(
                "relationnel",
                f"Vous êtes {len(members)} dans le foyer : {names}. "
                "Je me base sur les membres actifs encodés ; ce "
                "n'est pas une preuve de résidence, juste la "
                "composition déclarée du ménage.",
                table={"columns": ["Membre", "Lien encodé",
                                   "État civil encodé", "Situation"],
                       "rows": [[m.get("name") or "",
                                 m.get("relationship") or "—",
                                 m.get("marital_status") or "—",
                                 "À charge" if m.get("dependent") else "—"]
                                for m in members]},
                links=[{"label": "Ouvrir le foyer", "href": "#household"}],
                sources=["Source : membres actifs du foyer."],
                deduction=_deduction_badge(
                    "encode", ["membres actifs encodés"]))

        # -- liens familiaux d'ensemble --------------------------------
        if any(w in q for w in ("liens familiaux", "qui est qui",
                                "relations entre", "liens entre",
                                "arbre de la famille",
                                "composition de la famille")):
            if not members:
                return _answer(
                    "relationnel",
                    "Aucun membre actif n'est encodé, je n'ai aucun "
                    "lien à décrire.",
                    links=[{"label": "Ouvrir le foyer",
                            "href": "#household"}],
                    deduction=_deduction_badge("inconnu", []),
                    avatar_state="question")
            resolved = _resolve_spouse(tools, data)
            sentences = []
            certainty = "encode"
            couple = resolved.get("couple")
            if resolved["status"] in ("encode", "memoire") \
                    and resolved.get("member"):
                sentences.append(
                    f"Votre {_spouse_label(resolved['member'], q)} est "
                    f"{resolved['member'].get('name')}.")
            elif resolved["status"] == "deduit" and resolved.get("member"):
                certainty = "deduit"
                sentences.append(
                    f"Je déduis que votre conjoint(e) est "
                    f"{resolved['member'].get('name')} "
                    f"({'; '.join(resolved.get('evidence') or [])}).")
            elif couple:
                certainty = "deduit"
                sentences.append(
                    f"Le couple du foyer semble être "
                    f"{couple[0].get('name')} et {couple[1].get('name')} "
                    f"({'; '.join(resolved.get('evidence') or [])}).")
            children = _children(tools)
            if children:
                sentences.append(
                    "Enfants encodés : "
                    + ", ".join(m.get("name") or "" for m in children)
                    + ".")
            if not sentences:
                sentences.append(
                    "Les liens encodés ne permettent pas encore de "
                    "décrire un couple ou des enfants ; le tableau "
                    "montre ce qui est encodé, sans rien inventer.")
                certainty = "inconnu"
            return _answer(
                "relationnel", " ".join(sentences),
                table={"columns": ["Membre", "Lien encodé",
                                   "État civil encodé"],
                       "rows": [[m.get("name") or "",
                                 m.get("relationship") or "—",
                                 m.get("marital_status") or "—"]
                                for m in members]},
                links=[{"label": "Ouvrir le foyer", "href": "#household"}],
                sources=["Source : liens et états civils encodés ; "
                         "toute déduction est signalée comme telle."],
                deduction=_deduction_badge(
                    certainty, resolved.get("evidence") or []))

        # -- qui paie quoi / montants par membre -----------------------
        if any(w in q for w in ("qui paie", "qui a paye", "qui depense",
                                "qui gagne", "qui contribue",
                                "qui rapporte", "chacun paie",
                                "repartition entre", "par membre",
                                "depenses de chacun",
                                "revenus de chacun")):
            return self._who_pays(
                q, tools, period, period_label, period_source)
        if named and any(w in q for w in ("depense", "paie", "gagne",
                                          "recette", "revenu",
                                          "salaire")):
            return self._member_amounts(
                named, tools, period, period_label, period_source)

        # -- qui est X ? ------------------------------------------------
        if named and any(w in q for w in ("qui est", "parle moi de",
                                          "que sais tu de",
                                          "presente moi")) \
                and "qui suis" not in q:
            return self._who_is(named, q, tools, data, linked)
        if q.startswith("qui est ") and not named:
            wanted = q[len("qui est "):].strip()
            if wanted and wanted not in ("ce", "la", "le"):
                return _answer(
                    "relationnel",
                    f"Je ne trouve pas « {wanted} » parmi les membres "
                    "actifs du foyer. Vérifiez l'orthographe, ou "
                    "encodez cette personne dans la fiche Foyer si "
                    "elle fait partie du ménage.",
                    links=[{"label": "Ouvrir le foyer",
                            "href": "#household"}],
                    sources=["Source consultée : membres actifs du "
                             "foyer uniquement, aucun autre foyer."],
                    deduction=_deduction_badge("inconnu", []),
                    avatar_state="question")
        return None

    def _spouse_statement(self, member, q, tools, data, demo):
        """« X est mon épouse » : proposer de retenir, jamais en silence."""
        remembered = _spouse_from_memory(tools, data)
        if remembered and remembered.get("member") \
                and remembered["member"].get("id") == member.get("id"):
            return _answer(
                "relationnel",
                f"Je le sais déjà : vous m'avez confirmé que "
                f"{member.get('name')} est votre "
                f"{_spouse_label(member, q)}, et je l'ai retenu avec "
                "votre accord.",
                deduction=_deduction_badge(
                    "memoire", ["souvenir confirmé par vous"]))
        label = _spouse_label(member, q)
        article = "ma" if label == "conjointe" else "mon"
        text = f"{article} {label} est {member.get('name')}"
        if demo:
            return _answer(
                "relationnel",
                f"Entendu : {member.get('name')} est votre {label}. "
                "En démonstration, je ne retiens rien ; dans votre "
                "foyer, je vous proposerais de le noter avec votre "
                "accord pour nos prochaines conversations.",
                deduction=_deduction_badge(
                    "inconnu", ["démo fictive, rien n'est retenu"]))
        return _answer(
            "relationnel",
            f"Entendu : {member.get('name')} est votre {label}. "
            "Je retiens ce lien pour nos prochaines conversations ? "
            "Il restera visible et effaçable dans la vue Milow, et "
            "je ne l'utiliserai que pour vous répondre.",
            sources=["Rien n'est retenu sans votre Oui."],
            proposal=_proposal(
                "remember", f"Retenir : {text}",
                {"type": "remember", "text": text, "source": "propose"},
                confirm_label="Oui, retiens-le"),
            deduction=_deduction_badge(
                "inconnu", ["lien affirmé par vous, à confirmer"]))

    def _spouse_answer(self, q, tools, data, demo):
        resolved = _resolve_spouse(tools, data)
        status = resolved["status"]
        member = resolved.get("member")
        evidence = resolved.get("evidence") or []
        badge = _deduction_badge(status, evidence)
        household_link = [{"label": "Ouvrir le foyer", "href": "#household"}]
        if status == "encode" and member:
            return _answer(
                "relationnel",
                f"Votre {_spouse_label(member, q)} est "
                f"{member.get('name')}, d'après le lien encodé dans "
                "le foyer.",
                links=household_link,
                sources=["Source : " + "; ".join(evidence) + "."],
                deduction=badge)
        if status == "memoire":
            name = resolved.get("name") or (member or {}).get("name")
            label = _spouse_label(member, q) if member else "conjoint(e)"
            extra = ("" if member else
                     " Cette personne n'apparaît plus parmi les "
                     "membres actifs du foyer ; dites-moi si je dois "
                     "oublier ce souvenir.")
            return _answer(
                "relationnel",
                f"D'après ce que vous m'avez confirmé et que j'ai "
                f"retenu avec votre accord, votre {label} est "
                f"{name}.{extra}",
                links=household_link,
                sources=["Source : souvenir de dialogue confirmé, "
                         "visible et effaçable dans la vue Milow."],
                deduction=badge)
        if status == "deduit" and member:
            label = _spouse_label(member, q)
            article = "ma" if label == "conjointe" else "mon"
            proposal = None
            closing = ("En démonstration, je ne retiens rien : dans "
                       "votre foyer, je vous proposerais de le noter "
                       "après votre confirmation."
                       if demo else
                       "C'est bien elle/lui ? Si vous confirmez, je "
                       "peux retenir ce lien pour ne plus avoir à le "
                       "déduire ; sinon, encodez le lien exact dans "
                       "la fiche Foyer.")
            if not demo:
                proposal = _proposal(
                    "remember",
                    f"Retenir : {article} {label} est "
                    f"{member.get('name')}",
                    {"type": "remember",
                     "text": f"{article} {label} est "
                             f"{member.get('name')}",
                     "source": "propose"},
                    confirm_label="Oui, c'est bien mon conjoint")
            return _answer(
                "relationnel",
                f"Ce n'est pas encodé comme tel, mais je déduis que "
                f"votre {label} est {member.get('name')} : "
                + "; ".join(evidence) + ". " + closing,
                links=household_link,
                sources=["Déduction présentée comme telle, calculée "
                         "sur les champs explicites du foyer ; rien "
                         "n'est retenu sans votre accord."],
                proposal=proposal, deduction=badge)
        if status == "ambigu":
            names = ", ".join(m.get("name") or ""
                              for m in resolved.get("candidates") or [])
            return _answer(
                "clarification",
                f"Plusieurs membres sont encodés « Conjoint(e) » : "
                f"{names}. Je ne peux pas trancher seul. Dites-moi "
                "lequel est votre conjoint, par exemple « X est mon "
                "conjoint », ou corrigez les liens dans la fiche "
                "Foyer.",
                links=household_link,
                sources=["Source : " + "; ".join(evidence) + "."],
                deduction=badge)
        if status == "sans_lien":
            couple = resolved.get("couple")
            if couple:
                intro = (
                    f"Je vois le couple du foyer — {couple[0].get('name')} "
                    f"et {couple[1].get('name')} — d'après "
                    + "; ".join(evidence)
                    + ". Mais je ne sais pas encore lequel des deux "
                    "vous êtes, donc je ne peux pas dire qui est "
                    "votre conjoint(e) sans risquer de me tromper.")
            elif member:
                intro = (
                    f"Un membre est encodé comme conjoint : "
                    f"{member.get('name')}. Mais je ne sais pas encore "
                    "quel membre vous êtes, donc je préfère ne pas "
                    "conclure que c'est votre conjoint(e).")
            else:
                intro = ("Je ne sais pas encore quel membre du foyer "
                         "vous êtes.")
            demo_note = (" En démonstration, le visiteur n'est lié à "
                         "aucun membre fictif et rien n'est retenu."
                         if demo else
                         " Dites-moi « je suis … » avec votre nom et "
                         "je vous demanderai confirmation avant de "
                         "retenir le lien ; ensuite je pourrai "
                         "répondre directement.")
            return _answer(
                "clarification", intro + demo_note,
                links=household_link,
                sources=["Source : liens et états civils encodés ; "
                         "compte non lié à un membre."],
                deduction=badge)
        # Inconnu : avouer ce qui manque et proposer d'encoder/retenir.
        members = tools.composition()
        adults = [m for m in members if _is_adult(m)]
        linked = _linked_member(tools, data)
        others = [m for m in adults
                  if not linked or m.get("id") != linked.get("id")]
        candidate_note = ""
        if member:
            candidate_note = (" " + "; ".join(evidence) + ".")
        elif others:
            candidate_note = (
                " Les autres adultes encodés sont : "
                + ", ".join(m.get("name") or "" for m in others)
                + " — mais aucun lien conjugal n'est encodé pour "
                "eux, et un nom de famille commun ne suffit pas à "
                "conclure.")
        marital_note = ""
        if linked and _marital(linked) == "celibataire":
            marital_note = (" Votre état civil encodé est d'ailleurs "
                            "« Célibataire » ; s'il a changé, mettez-le "
                            "à jour dans la fiche Foyer.")
        return _answer(
            "clarification",
            "Je ne sais pas qui est votre conjoint(e) : aucun lien "
            "« Conjoint(e) » n'est encodé dans le foyer et les "
            "champs explicites ne permettent pas de le déduire "
            "prudemment." + candidate_note + marital_note
            + " Vous pouvez encoder le lien dans la fiche Foyer, "
            "ou me le dire simplement — « X est mon épouse » — et "
            "je vous proposerai de le retenir avec votre accord.",
            links=household_link,
            sources=["Ce qui manque : lien conjugal encodé ou "
                     "états civils en couple des deux côtés."],
            deduction=badge)

    def _who_pays(self, q, tools, period, period_label, period_source):
        # « Qui paie le loyer ? » : attribution des opérations visées.
        specific = re.search(r"qui (?:a )?(?:paie|paye|depense)\s+"
                             r"(?:le |la |les |l )?([a-z]{3,})", q)
        if specific and specific.group(1) not in (
                "quoi", "combien", "plus", "mois"):
            found = [tx for tx in tools.search_operations(
                specific.group(1), period)
                if tx.get("kind") == "expense" and tx.get("validated", 1)]
            if found:
                by_member = {}
                for tx in found:
                    name = tx.get("member") or "Non attribué"
                    by_member[name] = by_member.get(name, 0.0) + abs(
                        float(tx.get("amount") or 0))
                detail = ", ".join(
                    f"{name} ({money(total)})"
                    for name, total in sorted(
                        by_member.items(), key=lambda item: -item[1]))
                return _answer(
                    "relationnel",
                    f"En {period_label}, les dépenses « "
                    f"{specific.group(1)} » sont attribuées à : "
                    f"{detail}.",
                    table=_tx_table(found),
                    links=[{"label": "Ouvrir les opérations",
                            "href": "#transactions"}],
                    sources=[period_source,
                             "Attribution d'après le membre encodé sur "
                             "chaque opération, pas d'après le titulaire "
                             "du compte bancaire."])
        expenses, incomes = {}, {}
        for tx in tools.operations(period):
            if not tx.get("validated", 1):
                continue
            name = tx.get("member") or "Non attribué"
            amount = abs(float(tx.get("amount") or 0))
            if tx.get("kind") == "expense":
                expenses[name] = expenses.get(name, 0.0) + amount
            elif tx.get("kind") == "income":
                incomes[name] = incomes.get(name, 0.0) + amount
        names = sorted(set(expenses) | set(incomes),
                       key=lambda name: -expenses.get(name, 0.0))
        if not names:
            return _answer(
                "relationnel",
                f"Aucune opération validée en {period_label}, je ne "
                "peux donc pas dire qui paie quoi sur cette période.",
                sources=[period_source], avatar_state="question")
        total_expense = round(sum(expenses.values()), 2)
        rows = [[name, money(expenses.get(name, 0.0)),
                 (f"{expenses.get(name, 0.0) / total_expense * 100:.1f} %"
                  .replace(".", ",") if total_expense else "—"),
                 money(incomes.get(name, 0.0))] for name in names]
        top = names[0]
        if top == "Non attribué" and total_expense:
            intro = (
                f"En {period_label}, l'essentiel des dépenses "
                f"({money(expenses.get(top, 0.0))} sur "
                f"{money(total_expense)}) n'est attribué à aucun "
                "membre dans les opérations encodées : je ne peux "
                "donc pas dire qui les a payées. Les recettes, "
                "elles, sont attribuées par membre dans le tableau.")
        else:
            intro = (
                f"En {period_label}, {top} porte la plus grosse "
                f"part des dépenses attribuées : "
                f"{money(expenses.get(top, 0.0))} sur "
                f"{money(total_expense)}. Le tableau détaille "
                "dépenses et recettes par membre ; « Non attribué » "
                "regroupe les opérations sans membre encodé.")
        return _answer(
            "relationnel", intro,
            table={"columns": ["Membre", "Dépenses", "Part",
                               "Recettes"], "rows": rows},
            chart={"title": f"Dépenses par membre — {period_label}",
                   "items": [{"label": name,
                              "value": round(expenses.get(name, 0.0), 2)}
                             for name in names[:8]]},
            links=[{"label": "Ouvrir les opérations",
                    "href": "#transactions"}],
            sources=[period_source,
                     "Attribution d'après le membre encodé sur chaque "
                     "opération validée ; cela ne prouve pas qui a "
                     "physiquement payé."])

    def _member_amounts(self, member, tools, period, period_label,
                        period_source):
        income = expense = 0.0
        count = 0
        for tx in tools.operations(period):
            if not tx.get("validated", 1):
                continue
            if normalize(tx.get("member")) != normalize(member.get("name")):
                continue
            count += 1
            if tx.get("kind") == "income":
                income += abs(float(tx.get("amount") or 0))
            elif tx.get("kind") == "expense":
                expense += abs(float(tx.get("amount") or 0))
        return _answer(
            "relationnel",
            f"En {period_label}, {count} opération(s) validée(s) "
            f"sont attribuées à {member.get('name')} : "
            f"{money(round(expense, 2))} de dépenses et "
            f"{money(round(income, 2))} de recettes.",
            links=[{"label": "Ouvrir les opérations",
                    "href": "#transactions"}],
            sources=[period_source,
                     "Attribution d'après le membre encodé sur chaque "
                     "opération."])

    def _who_is(self, member, q, tools, data, linked):
        facts = []
        if member.get("relationship"):
            facts.append(f"lien encodé « {member['relationship']} »")
        if member.get("marital_status"):
            facts.append(f"état civil encodé "
                         f"« {member['marital_status']} »")
        if member.get("dependent"):
            facts.append("à charge")
        relation = ""
        certainty = "encode"
        if linked and linked.get("id") == member.get("id"):
            relation = " C'est vous, d'après le lien que vous m'avez confirmé."
        elif linked:
            resolved = _resolve_spouse(tools, data)
            known = resolved.get("member")
            if known and known.get("id") == member.get("id"):
                if resolved["status"] in ("encode", "memoire"):
                    relation = (f" C'est votre "
                                f"{_spouse_label(member, q)}.")
                elif resolved["status"] == "deduit":
                    certainty = "deduit"
                    relation = (f" Je déduis que c'est votre "
                                f"{_spouse_label(member, q)} "
                                f"({'; '.join(resolved.get('evidence') or [])})"
                                " — à confirmer.")
            elif _role(member) in CHILD_ROLES \
                    and _role(linked) in PARENT_ROLES | SPOUSE_ROLES:
                certainty = "deduit"
                relation = (" D'après les rôles encodés, c'est "
                            "vraisemblablement votre enfant : "
                            "déduction, pas un lien encodé nommément.")
            elif _role(member) in PARENT_ROLES \
                    and _role(linked) in CHILD_ROLES:
                certainty = "deduit"
                relation = (" D'après les rôles encodés, c'est "
                            "vraisemblablement votre parent : "
                            "déduction, pas un lien encodé nommément.")
            elif _role(member) in CHILD_ROLES \
                    and _role(linked) in CHILD_ROLES:
                certainty = "deduit"
                relation = (" D'après les rôles encodés, c'est "
                            "vraisemblablement votre frère ou votre "
                            "sœur : déduction des rôles du foyer.")
        fact_text = (" (" + ", ".join(facts) + ")") if facts else (
            " (aucun lien ni état civil encodé)")
        return _answer(
            "relationnel",
            f"{member.get('name')} est un membre actif du foyer"
            f"{fact_text}.{relation}",
            links=[{"label": "Ouvrir le foyer", "href": "#household"}],
            sources=["Source : fiche membre encodée du foyer actif "
                     "uniquement."],
            deduction=_deduction_badge(
                certainty, facts or ["membre actif encodé"]))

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
        if linked.get("name"):
            resolved = _resolve_spouse(tools, data)
            spouse = resolved.get("member")
            if spouse and resolved["status"] in ("encode", "memoire"):
                parts.append(
                    f"Votre {_spouse_label(spouse)} est "
                    f"{spouse.get('name')}.")
            elif spouse and resolved["status"] == "deduit":
                parts.append(
                    f"Je déduis que votre conjoint(e) est "
                    f"{spouse.get('name')} "
                    f"({'; '.join(resolved.get('evidence') or [])}) : "
                    "demandez-moi « qui est mon conjoint ? » pour "
                    "confirmer et, si vous le souhaitez, le retenir.")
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
        resolved = _resolve_spouse(tools, data)
        spouse = resolved.get("member")
        if spouse and resolved["status"] == "deduit":
            observations.append(
                f"Votre conjoint(e) semble être {spouse.get('name')} "
                f"({'; '.join(resolved.get('evidence') or [])}) : "
                "demandez-moi « qui est mon conjoint ? » pour "
                "confirmer avant que je retienne quoi que ce soit.")
        elif resolved.get("couple"):
            couple = resolved["couple"]
            observations.append(
                f"Le couple du foyer semble être "
                f"{couple[0].get('name')} et {couple[1].get('name')} "
                f"({'; '.join(resolved.get('evidence') or [])}), "
                "sans que je sache lequel des deux vous êtes.")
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
