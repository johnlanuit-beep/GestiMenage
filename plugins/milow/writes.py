"""Écriture confirmée Milow : propositions structurées, jamais directes.

Moteur local déterministe (aucun appel réseau, aucun fournisseur IA) :
une demande en français du périmètre sûr v1 devient une proposition
structurée affichée sur une carte de validation montrant exactement
ce qui sera écrit. Rien n'est écrit sans confirmation explicite sur
la carte ; l'écriture elle-même passe par les services du cœur
(mêmes validations que l'interface), est journalisée dans le journal
d'audit (Lot 1) et reste annulable, annulation tracée elle aussi.

Périmètre sûr v1, et rien d'autre :
- une opération simple (recette ou dépense, jamais un transfert) ;
- un plan d'entretien marqué « fait » (modules d'entretien activés) ;
- une note ou une échéance (élément manuel de la checklist Pilotage).

Hors périmètre, refusé poliment sans proposition : suppression,
modification de solde, transfert/virement, récurrence, modification
d'une opération existante, envoi externe (mail, paiement). Ces
actions restent dans les écrans dédiés, avec leurs gardes propres.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

WRITE_TYPES = ("operation", "plan_fait", "note_echeance")

MONTHS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]

# Verbes qui ouvrent une demande d'écriture. Sans l'un d'eux, la
# question reste une question de lecture pour le moteur habituel.
_WRITE_VERBS = (
    "ajoute", "ajouter", "encode", "encoder", "enregistre",
    "enregistrer", "cree", "creer", "note", "noter", "inscris",
    "inscrire", "marque", "marquer", "rappelle", "rappeler",
    "mets", "mettre",
)

# Demandes hors périmètre v1 : refus explicite, aucune proposition.
_REFUSALS = (
    (("supprim", "efface", "effacer", "enleve", "retire"),
     "Je ne supprime rien : la suppression reste dans les écrans "
     "dédiés, avec leurs confirmations propres. Je peux préparer "
     "une opération simple, marquer un plan d'entretien fait, ou "
     "ajouter une note ou une échéance — toujours après votre "
     "validation sur la carte."),
    (("solde",),
     "Je ne modifie jamais un solde : les soldes et jalons se "
     "gèrent dans Comptes → Rapprochement. Je peux préparer une "
     "opération simple, qui sera comptée comme les autres après "
     "votre validation."),
    (("transfert", "virement"),
     "Les transferts entre comptes restent dans l'écran "
     "Opérations : je ne prépare que des recettes et dépenses "
     "simples, sans effet direct sur les soldes des comptes."),
    (("recurrence", "recurrent", "chaque mois", "tous les mois"),
     "Je ne crée pas de récurrence dans cette première version : "
     "encodez-la dans Opérations → Récurrences. Je peux préparer "
     "l'opération ponctuelle correspondante si vous le souhaitez."),
    (("modifie", "modifier", "corrige", "corriger", "change le montant"),
     "Je ne modifie pas une donnée existante dans cette première "
     "version : la correction se fait dans l'écran concerné. Je "
     "peux préparer une nouvelle opération simple, un plan "
     "d'entretien fait, ou une note ou échéance."),
    (("envoie", "envoyer", "paie ", "payer", "mail", "email"),
     "Je n'envoie rien à l'extérieur et je ne paie rien : mes "
     "propositions restent dans le foyer, après votre validation."),
)


def normalize(text: str) -> str:
    value = unicodedata.normalize("NFD", str(text or "").lower())
    value = "".join(ch for ch in value
                    if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9,.'€-]+", " ", value).strip()


def _tokens(text: str) -> set:
    return {t for t in normalize(text).split() if len(t) >= 3}


def money(value) -> str:
    amount = round(float(value or 0), 2)
    whole, cents = f"{abs(amount):.2f}".split(".")
    parts = []
    while len(whole) > 3:
        parts.append(whole[-3:])
        whole = whole[:-3]
    parts.append(whole)
    sign = "-" if amount < 0 else ""
    return f"{sign}{' '.join(reversed(parts))},{cents} €"


def parse_amount(question: str):
    """Premier montant explicite (« 42,50 € », « 42.50 euros »)."""
    match = re.search(
        r"(-?\d{1,3}(?:[ .]\d{3})*(?:[,.]\d{1,2})?|-?\d+(?:[,.]\d{1,2})?)"
        r"\s*(?:€|euros?|eur\b)",
        str(question or ""), re.IGNORECASE)
    if not match:
        match = re.search(
            r"(?:de|pour|:)\s*(-?\d+(?:[,.]\d{1,2})?)\b",
            str(question or ""), re.IGNORECASE)
    if not match:
        return None
    raw = match.group(1).replace(" ", "").replace(".", ",")
    try:
        return round(float(raw.replace(",", ".")), 2), match
    except ValueError:
        return None


def parse_date(question: str, today: date):
    """Date explicite ou relative simple ; None si absente."""
    text = normalize(question)
    if "aujourd hui" in text or "aujourd'hui" in str(question).lower():
        return today
    if "hier" in text.split():
        return today - timedelta(days=1)
    if "demain" in text.split():
        return today + timedelta(days=1)
    iso = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", str(question or ""))
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)),
                        int(iso.group(3)))
        except ValueError:
            return None
    fr = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?\b",
                   str(question or ""))
    if fr:
        try:
            return date(int(fr.group(3) or today.year),
                        int(fr.group(2)), int(fr.group(1)))
        except ValueError:
            return None
    for index, name in enumerate(MONTHS_FR, start=1):
        match = re.search(
            r"\b(\d{1,2})(?:er)?\s+" + normalize(name)
            + r"(?:\s+(20\d{2}))?\b", text)
        if match:
            try:
                found = date(int(match.group(2) or today.year),
                             index, int(match.group(1)))
            except ValueError:
                return None
            # « le 15 janvier » sans année, déjà passé : l'année
            # suivante pour une échéance future ; l'appelant décide
            # selon le type (opération passée = année en cours).
            return found
    return None


def _clean_label(raw: str) -> str:
    label = re.sub(r"\s+", " ", str(raw or "")).strip(" :,-–—.")
    label = re.sub(r"^(de|des|du|pour|en|au|aux|le|la|les)\s+", "",
                   label, flags=re.IGNORECASE)
    return label[:1].upper() + label[1:] if label else ""


def _strip_fragments(question: str, member_names, category_names):
    """Retire date, membre et catégorie explicites du libellé."""
    text = str(question or "")
    text = re.sub(r"\b(20\d{2})-(\d{2})-(\d{2})\b", " ", text)
    text = re.sub(r"\b\d{1,2}/\d{1,2}(?:/20\d{2})?\b", " ", text)
    for name in MONTHS_FR:
        text = re.sub(r"\ble\s+\d{1,2}(?:er)?\s+" + name
                      + r"(?:\s+20\d{2})?\b", " ", text,
                      flags=re.IGNORECASE)
    text = re.sub(r"\b(aujourd'hui|hier|demain)\b", " ", text,
                  flags=re.IGNORECASE)
    for name in member_names:
        text = re.sub(r"\bpour\s+" + re.escape(name) + r"\b", " ",
                      text, flags=re.IGNORECASE)
    for name in category_names:
        text = re.sub(r"\bcat[ée]gorie\s+" + re.escape(name) + r"\b",
                      " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


def _match_named(question_norm: str, names):
    """Nom le plus long présent tel quel dans la demande."""
    best = None
    for name in names or []:
        key = normalize(name)
        if key and key in question_norm:
            if best is None or len(key) > len(normalize(best)):
                best = name
    return best


def _field(name, label, value, type_="text", options=None,
           display=None, help_text=""):
    field = {"name": name, "label": label, "value": value,
             "type": type_, "editable": True}
    if options is not None:
        field["options"] = options
    if display is not None:
        field["display"] = display
    if help_text:
        field["help"] = help_text
    return field


def _proposal(write, title, fields, warnings=None):
    return {"kind": "proposal", "write": write, "title": title,
            "fields": fields, "warnings": warnings or []}


def _clarification(text):
    return {"kind": "clarification", "text": text}


def _refused(text):
    return {"kind": "refused", "text": text}


def _is_write_request(q: str) -> bool:
    words = set(q.split())
    if words & set(_WRITE_VERBS):
        return True
    # Demandes hors périmètre : reconnues pour être refusées
    # explicitement plutôt que mal comprises.
    if any(trigger in q for triggers, _msg in _REFUSALS
           for trigger in triggers
           if trigger not in ("solde", "mail", "email")):
        return True
    return "rappelle moi" in q or "plan" in words and "fait" in words


def parse_write_request(question, options, today=None):
    """Demande -> proposition / clarification / refus, ou None.

    ``options`` vient des services du cœur : catégories par type,
    comptes des opérations, membres actifs, plans d'entretien des
    modules activés, Pilotage activé ou non, jour pivot et membre
    lié. Aucune écriture ici : seulement une proposition à valider.
    """
    today = today or date.today()
    options = options or {}
    q = normalize(question)
    if not q or not _is_write_request(q):
        return None

    for triggers, message in _REFUSALS:
        if any(trigger in q for trigger in triggers):
            # « marque le plan X fait » contient ni suppression ni
            # solde ; « note le solde » reste un refus solde.
            return _refused(message)

    # -- plan d'entretien fait -------------------------------------
    if ("fait" in q.split() or "termine" in q or "realise" in q) \
            and ("plan" in q or "entretien" in q or "marque" in q):
        return _parse_plan_done(question, q, options, today)

    # -- note / échéance (sauf opération chiffrée explicite) -------
    if ("note" in q.split() or "echeance" in q
            or "rappelle" in q or "checklist" in q) \
            and not (parse_amount(question) and any(
                w in q for w in ("depense", "revenu", "recette"))):
        return _parse_note(question, q, options, today)

    # -- opération simple ------------------------------------------
    return _parse_operation(question, q, options, today)


def _parse_operation(question, q, options, today):
    amount_info = parse_amount(question)
    kind = None
    if any(w in q for w in ("depense", "achat", "paye", "sortie")):
        kind = "expense"
    elif any(w in q for w in ("revenu", "recette", "rentree",
                              "recu", "salaire", "prime")):
        kind = "income"
    if amount_info is None and kind is None:
        return None  # pas une demande d'opération reconnaissable
    if amount_info is None:
        return _clarification(
            "Je peux préparer cette opération, mais il me manque le "
            "montant. Dites par exemple : « ajoute une dépense de "
            "42,50 € courses ». Rien n'a été écrit.")
    amount, amount_match = amount_info
    if amount == 0 or abs(amount) >= 100_000_000:
        return _clarification(
            "Ce montant ne me semble pas valide pour une opération "
            "simple. Rien n'a été écrit.")
    if kind is None:
        kind = "expense" if amount < 0 else "expense"
        # Sans mot de sens, on propose une dépense — visible et
        # corrigeable sur la carte avant toute écriture.
    amount = abs(amount)

    categories = (options.get("categories") or {}).get(kind) or []
    members = options.get("members") or []
    member_names = [m.get("name") or "" for m in members]
    accounts = options.get("accounts") or []

    category = _match_named(q, categories)
    member = _match_named(q, member_names) or ""
    if not member:
        linked = options.get("linked_member_name") or ""
        if linked in member_names:
            member = linked
    account = None
    account_name = _match_named(
        q, [a.get("name") or "" for a in accounts])
    if account_name:
        account = next(a for a in accounts
                       if a.get("name") == account_name)
    if account is None:
        default_id = options.get("default_account_id")
        account = next((a for a in accounts
                        if a.get("id") == default_id), None)
    if account is None and accounts:
        account = accounts[0]

    # Libellé : ce qui reste après le montant, nettoyé des fragments
    # déjà compris (date, membre, catégorie explicite).
    tail = str(question or "")[amount_match.end():]
    tail = _strip_fragments(tail, member_names, categories)
    tail = re.sub(r"^(de|des|du|pour|en)\s+", "", tail,
                  flags=re.IGNORECASE)
    label = _clean_label(tail)
    if not label:
        head = _strip_fragments(
            str(question or "")[:amount_match.start()],
            member_names, categories)
        head = re.sub(
            r"\b(ajoute|ajouter|encode|encoder|enregistre|"
            r"enregistrer|cree|creer|inscris|inscrire|mets|"
            r"une|un|depense|revenu|recette|de|pour)\b", " ",
            normalize(head))
        label = _clean_label(head)
    if category and normalize(label) == normalize(category):
        label = category
    if not label:
        label = category or "Opération"
    if not category:
        # Le libellé lui-même peut être une catégorie connue.
        category = _match_named(normalize(label), categories) \
            or "À classer"

    when = parse_date(question, today) or today
    write = {
        "type": "operation",
        "kind": kind,
        "label": label,
        "amount": amount,
        "date": when.isoformat(),
        "category": category,
        "member": member,
        "account_id": account.get("id") if account else None,
        "origin": "",
        "notes": "",
    }
    warnings = []
    duplicates = options.get("recent_operations") or []
    for other in duplicates:
        if other.get("kind") == kind \
                and abs(float(other.get("amount") or 0) - amount) < 0.005 \
                and normalize(other.get("label")) == normalize(label):
            warnings.append(
                f"Une opération semblable existe déjà le "
                f"{other.get('date') or ''} (« {other.get('label')} », "
                f"{money(amount)}). Vérifiez qu'il ne s'agit pas d'un "
                f"doublon avant de confirmer.")
            break
    if category == "À classer":
        warnings.append(
            "Aucune catégorie reconnue : « À classer » est proposé, "
            "corrigeable sur la carte.")
    fields = [
        _field("kind", "Type", kind, "select",
               options=[{"value": "expense", "label": "Dépense"},
                        {"value": "income", "label": "Recette"}]),
        _field("label", "Libellé", label),
        _field("amount", "Montant (€)", amount, "number",
               display=money(amount)),
        _field("date", "Date réelle", when.isoformat(), "date"),
        _field("category", "Catégorie", category, "select",
               options=[{"value": name, "label": name}
                        for name in categories] or
               [{"value": "À classer", "label": "À classer"}]),
        _field("member", "Membre", member, "select",
               options=[{"value": "", "label": "— Foyer —"}] +
               [{"value": name, "label": name}
                for name in member_names]),
        _field("account_id", "Compte des opérations",
               account.get("id") if account else "",
               "select",
               options=[{"value": a.get("id"),
                         "label": a.get("name") or ""}
                        for a in accounts],
               display=account.get("name") if account else "—"),
    ]
    title = ("Nouvelle dépense" if kind == "expense"
             else "Nouvelle recette")
    return _proposal(write, title, fields, warnings)


def _parse_plan_done(question, q, options, today):
    plans = options.get("plans") or []
    if not plans:
        return _clarification(
            "Je ne trouve aucun plan d'entretien dans les modules "
            "activés pour ce foyer. Activez Entretien maison, "
            "véhicule, Jardin ou Appareils, ou créez d'abord le plan "
            "dans son écran. Rien n'a été écrit.")
    asked = _tokens(question) - {
        "marque", "marquer", "note", "noter", "plan", "entretien",
        "fait", "faite", "termine", "realise", "comme", "le", "la",
        "les", "des", "aujourd", "hui", "hier", "demain"}
    scored = []
    for plan in plans:
        haystack = _tokens(
            f"{plan.get('label') or ''} {plan.get('target') or ''} "
            f"{plan.get('module_label') or ''}")
        score = len(asked & haystack)
        if score:
            scored.append((score, plan))
    if not scored:
        names = ", ".join(
            f"« {p.get('label')} » ({p.get('target')})"
            for p in plans[:6])
        return _clarification(
            "Quel plan dois-je marquer fait ? Plans connus : "
            + names + ". Rien n'a été écrit.")
    scored.sort(key=lambda item: -item[0])
    best = scored[0][0]
    winners = [plan for score, plan in scored if score == best]
    if len(winners) > 1:
        names = ", ".join(
            f"« {p.get('label')} » ({p.get('target')}, "
            f"{p.get('module_label')})" for p in winners)
        return _clarification(
            "Plusieurs plans correspondent : " + names
            + ". Précisez lequel, je ne choisis pas à votre place. "
              "Rien n'a été écrit.")
    plan = winners[0]
    when = parse_date(question, today) or today
    amount_info = parse_amount(question)
    cost = abs(amount_info[0]) if amount_info else \
        float(plan.get("estimated_cost") or 0)
    write = {
        "type": "plan_fait",
        "module_id": plan.get("module_id"),
        "plan_id": plan.get("id"),
        "plan_label": plan.get("label") or "",
        "target": plan.get("target") or "",
        "module_label": plan.get("module_label") or "",
        "date": when.isoformat(),
        "cost": round(cost, 2),
        "provider": plan.get("provider") or "",
        "notes": "",
    }
    fields = [
        _field("plan_label", "Plan d'entretien",
               f"{plan.get('label')} — {plan.get('target')} "
               f"({plan.get('module_label')})", "readonly"),
        _field("date", "Date de réalisation", when.isoformat(),
               "date"),
        _field("cost", "Coût (€)", round(cost, 2), "number",
               display=money(cost),
               help_text="Coût de suivi du plan : aucun montant "
                         "n'entre dans le budget."),
        _field("provider", "Prestataire / fait par",
               plan.get("provider") or ""),
        _field("notes", "Notes", ""),
    ]
    return _proposal(write, "Plan d'entretien fait", fields)


def _parse_note(question, q, options, today):
    if not options.get("pilotage_enabled"):
        return _clarification(
            "Les notes et échéances vivent dans la checklist du "
            "Pilotage, qui n'est pas activé pour ce foyer. "
            "Activez-le dans Paramètres > Plugins, puis redemandez-moi. "
            "Rien n'a été écrit.")
    text = str(question or "")
    title = re.sub(
        r"^\s*(ajoute|ajouter|encode|encoder|cree|creer|note|noter|"
        r"inscris|inscrire|mets|mettre)\s+"
        r"(une\s+|un\s+)?(note|echeance|échéance|rappel)?\s*[:\-]?\s*",
        "", text, flags=re.IGNORECASE)
    title = re.sub(r"^\s*rappelle[-\s]moi\s+(de\s+|d')?", "",
                   title, flags=re.IGNORECASE)
    due = parse_date(question, today)
    if due and due < today and "hier" not in q:
        # Échéance énoncée sans année et déjà passée : année suivante.
        try:
            due = due.replace(year=due.year + 1)
        except ValueError:
            pass
    title = _strip_fragments(title, [], [])
    title = re.sub(r"\ble\s*$", "", title).strip(" :,-–—.")
    title = _clean_label(title)
    if not title:
        return _clarification(
            "Quelle note ou échéance dois-je préparer ? Dites par "
            "exemple : « ajoute une échéance contrôle technique le "
            "15 mars ». Rien n'a été écrit.")
    write = {
        "type": "note_echeance",
        "title": title,
        "detail": "",
        "due_date": due.isoformat() if due else "",
    }
    fields = [
        _field("title", "Titre", title),
        _field("due_date", "Échéance (vide = simple note)",
               due.isoformat() if due else "", "date"),
        _field("detail", "Détail", ""),
    ]
    return _proposal(
        write, "Échéance" if due else "Note", fields)


def describe_write(write) -> str:
    """Phrase exacte de ce qui sera écrit, pour la carte et l'audit."""
    write = write or {}
    if write.get("type") == "operation":
        kind = "dépense" if write.get("kind") == "expense" \
            else "recette"
        return (f"{kind} « {write.get('label')} » de "
                f"{money(write.get('amount'))} le {write.get('date')}, "
                f"catégorie {write.get('category')}"
                + (f", pour {write['member']}" if write.get("member")
                   else ""))
    if write.get("type") == "plan_fait":
        return (f"plan « {write.get('plan_label')} » "
                f"({write.get('target')}) marqué fait le "
                f"{write.get('date')}, coût de suivi "
                f"{money(write.get('cost'))}")
    if write.get("type") == "note_echeance":
        return (f"note « {write.get('title')} »"
                + (f" échéance le {write['due_date']}"
                   if write.get("due_date") else " sans échéance"))
    return "écriture Milow"
