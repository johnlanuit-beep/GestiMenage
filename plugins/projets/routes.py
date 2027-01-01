"""Routes de l'option Projets intégrée au shell.

Même approche que Voyages et Loisirs : fragment + API JSON, données
de l'ancien développement reprises de façon idempotente via le
service lecture seule du cœur (``context.list_project_history``),
aucune écriture directe dans les tables du cœur, aucun double
comptage. Le dépensé vient de trois entrées d'argent distinctes,
chacune comptée une seule fois : opérations existantes rattachées,
opérations « extra » hors opération courante (carte Visa ou
Mastercard, espèces…) et paiements de jalons. À défaut de toute
entrée, le montant historique du projet reste affiché comme
indicatif, jamais additionné. Les projets liés à un voyage sont
repris comme les autres, avec leur lien visible, sans casser la
synchronisation du cœur : une fiche déjà reprise et éditée dans le
module n'est plus écrasée par la resynchronisation.

Chaque jalon porte deux statuts : la tâche (à faire, en cours,
fait) et le montant (devis proposé, devis validé, payé en acompte
ou en totalité, ces deux derniers déduits des paiements encodés).
Les devis validés alimentent la tuile « Budget sur base des
devis », distincte du budget estimé d'origine.

Clôture définitive : tâche « Fait » ET devis payé en totalité
(payé >= devis, devis > 0) = jalon « Clôturé définitivement »,
verrouillé côté interface et serveur (modification, suppression,
déplacement, validation, nouveau paiement et retrait de paiement
refusés avec un message clair). Le bouton Payer, à la totalité,
passe la tâche à « Fait » puis clôture ; un paiement total constaté
autrement (migration douce, devis ajusté au montant payé) ne
clôture que si la tâche est « Fait ». Un acompte ne verrouille
rien. Le verrou est dérivé des conditions autant que du drapeau
``closed`` persisté : un jalon fait et payé en totalité est bloqué
même si le drapeau n'a pas encore été posé.

Réouverture : réservée au gestionnaire, explicite et confirmée,
note facultative, trace qui/quand journalisée
(``projets_jalons_journal``) et visible sur la fiche. Après
réouverture le jalon redevient modifiable et le reste tant que les
conditions demeurent vraies (``closure_reopened`` suspend le
verrou) ; le gestionnaire peut le reclôturer explicitement, ou il
se reclôture automatiquement si les conditions cessent d'être
vraies (paiement retiré, tâche repassée en cours, devis relevé)
puis redeviennent vraies.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template, request

MODULE_ID = "projets"

TYPES = {
    "maison": "Maison",
    "jardin": "Jardin",
    "equipement": "Équipement",
    "administratif": "Administratif",
    "famille": "Famille",
    "autre": "Autre",
}
STATUSES = {
    "idee": "Idée",
    "planifie": "Planifié",
    "en_cours": "En cours",
    "en_pause": "En pause",
    "termine": "Terminé",
    "annule": "Annulé",
}
HISTORY_STATUS_MAP = {
    "à l’étude": "idee", "a l'etude": "idee", "à l'etude": "idee",
    "idée": "idee", "idee": "idee", "planifié": "planifie",
    "en cours": "en_cours", "lancé": "en_cours", "lance": "en_cours",
    "en pause": "en_pause", "gelé": "en_pause", "gele": "en_pause",
    "réalisé": "termine", "realise": "termine", "terminé": "termine",
    "arrêté": "annule", "arrete": "annule", "annulé": "annule",
    "abandonné": "annule",
}
MILESTONE_STATES = {
    "a_faire": "À faire",
    "en_cours": "En cours",
    "fait": "Fait",
}
# Statut du montant d'un jalon. Seuls « proposé » et « validé » sont
# encodés ; « payé » est déduit des paiements, jamais saisi à la main.
QUOTE_STATES = {
    "propose": "Devis proposé",
    "valide": "Devis validé",
    "paye_acompte": "Payé en acompte",
    "paye_totalite": "Payé en totalité",
}
PAYMENT_SOURCES = {
    "visa": "Carte Visa",
    "mastercard": "Carte Mastercard",
    "carte": "Autre carte",
    "especes": "Espèces",
    "virement": "Virement",
    "compte": "Compte bancaire",
    "autre": "Autre source",
}
FUNDING_TYPES = {
    "epargne": "Épargne ou fonds propres",
    "compte_commun": "Compte commun",
    "emprunt": "Emprunt ou crédit",
    "prime": "Prime ou aide",
    "revente": "Revente",
    "participation": "Participation",
    "autre": "Autre",
}
PRIORITIES = ["Haute", "Moyenne", "Basse"]
PERIOD_LABELS = {
    "upcoming": "À venir",
    "current": "En cours",
    "past": "Passé",
}
CLOSED_LABEL = "Clôturé définitivement"
CLOSED_MESSAGE = (
    "Jalon clôturé définitivement (tâche faite et devis payé en "
    "totalité) : modification, suppression et retrait du paiement "
    "sont bloqués. Seule une réouverture explicite du gestionnaire "
    "peut le déverrouiller."
)
JOURNAL_ACTION_LABELS = {
    "cloture": "Clôture définitive",
    "reouverture": "Réouverture par le gestionnaire",
}


def _parse_date(value, label):
    text = str(value or "").strip()[:10]
    if not text:
        return ""
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"{label} n'est pas valide.")
    if not 1900 <= parsed.year <= 2200:
        raise ValueError(f"{label} n'est pas valide.")
    return parsed.isoformat()


def _money(value) -> float:
    return round(float(value or 0), 2)


def _period(item, today: str) -> str:
    status = str(item.get("status") or "")
    start = str(item.get("start_date") or "")
    target = str(item.get("target_date") or "")
    if status in ("termine", "annule") or (target and target < today and status not in ("en_cours", "en_pause")):
        return "past"
    if status in ("idee", "planifie") or (start and start > today):
        return "upcoming"
    return "current"


def _legacy_type(item) -> str:
    category = str(item.get("category") or "").casefold()
    label = str(item.get("label") or "").casefold()
    haystack = f"{category} {label}"
    if any(word in haystack for word in ("jardin", "terrasse", "potager", "clôture", "cloture")):
        return "jardin"
    if any(word in haystack for word in (
            "maison", "appartement", "immobilier", "rénovation", "renovation",
            "cuisine", "salle de bains", "toiture", "isolation", "chaudière")):
        return "maison"
    if any(word in haystack for word in (
            "véhicule", "vehicule", "voiture", "moto", "panneau", "solaire",
            "électroménager", "electromenager", "ordinateur", "équipement")):
        return "equipement"
    if any(word in haystack for word in (
            "administratif", "succession", "notaire", "papier", "dossier")):
        return "administratif"
    if any(word in haystack for word in (
            "famille", "mariage", "anniversaire", "célébration", "celebration",
            "voyage", "vacances", "sport", "artistique", "privé", "prive")):
        return "famille"
    return "autre"


def _health(item, milestones, today: str) -> dict:
    """Baromètre de santé : avancement, délais, budget.

    Trois signaux lisibles, chacun vert, orange ou rouge avec un
    libellé textuel, jamais la couleur seule. La couleur globale
    est le signal le plus défavorable ; un projet annulé est neutre.
    """
    status = str(item.get("status") or "")
    total = len(milestones)
    done = sum(1 for m in milestones if m.get("state") == "fait")
    progress = round(done / total * 100, 1) if total else 0
    overdue = [
        m for m in milestones
        if m.get("state") != "fait" and m.get("due_date") and m["due_date"] < today
    ]
    soon_limit = (date.fromisoformat(today) + timedelta(days=14)).isoformat()
    soon = [
        m for m in milestones
        if m.get("state") != "fait" and m.get("due_date")
        and today <= m["due_date"] <= soon_limit
    ]
    target = str(item.get("target_date") or "")
    budget = _money(item.get("budget"))
    spent = _money(item.get("spent"))

    if status == "annule":
        signals = [
            {"key": "avancement", "label": "Avancement", "level": "neutral",
             "detail": f"Projet annulé · {done}/{total} jalon(s) fait(s)"},
            {"key": "delais", "label": "Délais", "level": "neutral",
             "detail": "Projet annulé, plus d'échéance suivie"},
            {"key": "budget", "label": "Budget", "level": "neutral",
             "detail": "Projet annulé, budget non suivi"},
        ]
        return {"level": "neutral", "label": "Annulé", "score": 0,
                "progress": progress, "signals": signals}

    # Avancement des jalons.
    if status == "termine" or (total and done == total):
        avancement = ("green", f"Terminé · {done}/{total} jalon(s) fait(s)" if total
                      else "Projet marqué terminé")
    elif not total:
        avancement = ("orange", "Aucun jalon défini")
    elif progress >= 50:
        avancement = ("green", f"{done}/{total} jalon(s) fait(s) · {progress:g} %")
    elif progress > 0:
        avancement = ("orange", f"{done}/{total} jalon(s) fait(s) · {progress:g} %")
    else:
        avancement = ("orange", f"Pas encore commencé · 0/{total} jalon(s)")

    # Délais tenus ou en retard.
    if status == "termine":
        delais = ("green", "Projet terminé, délais clos")
    elif overdue:
        delais = ("red", f"{len(overdue)} jalon(s) en retard")
    elif target and target < today:
        delais = ("red", "Date cible dépassée")
    elif soon:
        delais = ("orange", f"{len(soon)} jalon(s) d'ici 14 jours")
    elif target and target <= soon_limit:
        delais = ("orange", "Date cible d'ici 14 jours")
    elif not target and not any(m.get("due_date") for m in milestones):
        delais = ("orange", "Aucune échéance définie")
    else:
        delais = ("green", "Délais tenus")

    # Budget sous contrôle, proche de la limite ou en dérive.
    if item.get("force_balance"):
        budget_signal = ("green", "Équilibré, indicatif")
    elif budget <= 0:
        budget_signal = ("orange", "Budget non renseigné")
    elif spent > budget:
        budget_signal = ("red", f"Dépassement de {_money(spent - budget)} €")
    elif spent >= budget * 0.85:
        budget_signal = ("orange", "Proche de la limite du budget")
    else:
        budget_signal = ("green", "Budget sous contrôle")

    signals = [
        {"key": "avancement", "label": "Avancement",
         "level": avancement[0], "detail": avancement[1]},
        {"key": "delais", "label": "Délais",
         "level": delais[0], "detail": delais[1]},
        {"key": "budget", "label": "Budget",
         "level": budget_signal[0], "detail": budget_signal[1]},
    ]
    levels = [signal["level"] for signal in signals]
    if "red" in levels:
        level, label, score = "red", "À risque", 20
    elif "orange" in levels:
        level, label, score = "orange", "À surveiller", 50
    else:
        level, label, score = "green", "En bonne santé", 85
    if status == "termine" and level == "green":
        label = "Terminé, en bonne santé"
    return {"level": level, "label": label, "score": score,
            "progress": progress, "signals": signals}


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "projets",
        __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/projets/static",
    )

    def _guard(db):
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="L'option Projets n'est pas activée pour ce foyer. "
                  "Activez-la dans Paramètres > Modules.",
            module_disabled=True,
        ), 403

    def _history(db) -> dict:
        try:
            history = context.list_project_history(db) or {}
        except Exception:
            history = {}
        projects = history.get("projects") or []
        return {
            "section_enabled": bool(history.get("section_enabled")),
            "projects": projects,
            "by_id": {int(i["id"]): i for i in projects if i.get("id") is not None},
        }

    def _members(db):
        try:
            return context.list_members(db) or []
        except Exception:
            return []

    def _actor() -> str:
        """Qui agit, pour la trace de clôture / réouverture.

        Compte connecté quand il est connu, sinon le gestionnaire du
        foyer (connexion par mot de passe du foyer, sans e-mail).
        Aucun secret n'est journalisé.
        """
        try:
            user = context.current_user() or {}
        except Exception:
            user = {}
        email = str(user.get("email") or "").strip()
        if email and not user.get("demo"):
            return email
        return "Gestionnaire du foyer"

    def _now() -> str:
        return datetime.now().isoformat(timespec="seconds")

    def _paid_total(db, jalon_id, household) -> float:
        row = db.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total FROM projets_paiements "
            "WHERE jalon_id = ? AND household_id = ?",
            (jalon_id, household),
        ).fetchone()
        return _money(row["total"])

    def _closure_conditions(amount, paid, task_state) -> bool:
        """Clôture définitive : tâche faite ET payé >= devis > 0."""
        return bool(
            task_state == "fait" and _money(amount) > 0
            and _money(paid) >= _money(amount))

    def _is_locked(item, paid) -> bool:
        """Verrou effectif : drapeau posé ou conditions remplies,
        sauf réouverture explicite du gestionnaire en cours."""
        if item.get("closure_reopened"):
            return False
        return bool(item.get("closed")) or _closure_conditions(
            item.get("amount"), paid, item.get("state") or "a_faire")

    def _journal(db, projet_id, jalon_id, household, action, actor, note=""):
        db.execute(
            "INSERT INTO projets_jalons_journal("
            "household_id, projet_id, jalon_id, action, actor, note, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            (household, projet_id, jalon_id, action, actor,
             context.clean_text(note, 600), _now()),
        )

    def _audit(db, action, object_type, object_id, label, before=None,
               after=None):
        """Journal d'audit du noyau (§8.3), même transaction."""
        context.audit_log(db, "projets", action, object_type, object_id,
                          label, before=before, after=after)

    def _apply_closure(db, projet_id, jalon_id, household, actor, note=""):
        """Pose le verrou définitif et journalise la clôture."""
        db.execute(
            "UPDATE projets_jalons SET closed = 1, closure_reopened = 0, "
            "closed_at = ?, closed_by = ?, edited = 1, "
            "updated_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND projet_id = ? AND household_id = ?",
            (_now(), actor, jalon_id, projet_id, household),
        )
        _journal(db, projet_id, jalon_id, household, "cloture", actor,
                 note or "Jalon fait et payé en totalité : "
                         "clôturé définitivement.")

    def _refresh_closure(db, projet_id, jalon_id, household, actor):
        """Après une modification d'un jalon non verrouillé.

        Conditions devenues vraies et pas de réouverture en cours :
        clôture automatique journalisée. Réouverture en cours et
        conditions devenues fausses : la suspension est levée, la
        prochaine fois que les conditions redeviendront vraies le
        jalon se reclôturera automatiquement. Retourne True si le
        jalon vient d'être clôturé.
        """
        row = db.execute(
            "SELECT * FROM projets_jalons "
            "WHERE id = ? AND projet_id = ? AND household_id = ?",
            (jalon_id, projet_id, household),
        ).fetchone()
        if row is None:
            return False
        item = dict(row)
        paid = _paid_total(db, jalon_id, household)
        conditions = _closure_conditions(
            item.get("amount"), paid, item.get("state") or "a_faire")
        if conditions and not item.get("closure_reopened") \
                and not item.get("closed"):
            _apply_closure(db, projet_id, jalon_id, household, actor)
            return True
        if not conditions and item.get("closure_reopened"):
            db.execute(
                "UPDATE projets_jalons SET closure_reopened = 0, "
                "updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (jalon_id, projet_id, household),
            )
        return False

    def _locked_response():
        return jsonify(error=CLOSED_MESSAGE, closed=True,
                       closed_label=CLOSED_LABEL), 409

    def _milestone_view(item, paid, history=None):
        """Vue complète d'un jalon : tâche, montant, reste, clôture.

        Le statut du montant « payé » est déduit des paiements
        encodés ; seuls le devis proposé ou validé et l'état de la
        tâche sont saisis. Le verrou « Clôturé définitivement » est
        dérivé des conditions (fait + payé en totalité) autant que
        du drapeau persisté, sauf réouverture explicite en cours.
        """
        item["amount"] = _money(item.get("amount"))
        item["paid_amount"] = _money(paid)
        item["remaining_amount"] = _money(
            max(item["amount"] - item["paid_amount"], 0))
        item["validated"] = bool(item.get("validated"))
        item["task_state"] = item.get("state") or "a_faire"
        paid_in_full = item["amount"] > 0 and item["paid_amount"] >= item["amount"]
        item["paid_in_full"] = bool(paid_in_full)
        item["closure_conditions"] = _closure_conditions(
            item["amount"], item["paid_amount"], item["task_state"])
        item["reopened"] = bool(item.get("closure_reopened"))
        item["closure_reopened"] = item["reopened"]
        locked = _is_locked(item, item["paid_amount"])
        item["closed"] = locked
        item["locked"] = locked
        item["closed_label"] = CLOSED_LABEL if locked else ""
        item["can_reopen"] = locked
        item["can_reclose"] = bool(item["reopened"] and item["closure_conditions"])
        for key in ("closed_at", "closed_by", "reopened_at",
                    "reopened_by", "reopen_note"):
            item[key] = str(item.get(key) or "")
        item["closure_history"] = history or []
        # L'état affiché est celui de la tâche ; le bouton Payer à la
        # totalité passe lui-même la tâche à « Fait » avant de clôturer.
        item["state"] = item["task_state"]
        item["state_label"] = MILESTONE_STATES.get(item["state"], "À faire")
        base_quote = item.get("quote_state") or "propose"
        if paid_in_full:
            quote_state = "paye_totalite"
        elif item["paid_amount"] > 0:
            quote_state = "paye_acompte"
        elif base_quote == "valide" or item["validated"]:
            quote_state = "valide"
        else:
            quote_state = "propose"
        item["quote_state"] = quote_state
        item["quote_state_label"] = QUOTE_STATES[quote_state]
        # Un devis validé ou payé entre dans le budget sur base des devis.
        item["quote_counted"] = quote_state != "propose"
        item["can_validate"] = bool(
            item["state"] == "fait" and not item["validated"]
            and not item["closed"] and item["amount"] > 0
            and quote_state == "propose")
        item["can_pay"] = bool(not item["closed"] and not paid_in_full)
        return item

    def _milestones(db, projet_id, household):
        rows = db.execute(
            "SELECT * FROM projets_jalons WHERE projet_id = ? AND household_id = ? "
            "ORDER BY position, due_date = '', due_date, id",
            (projet_id, household),
        ).fetchall()
        paid_by_jalon = {
            int(row["jalon_id"]): _money(row["total"])
            for row in db.execute(
                "SELECT jalon_id, COALESCE(SUM(amount), 0) AS total "
                "FROM projets_paiements WHERE projet_id = ? AND household_id = ? "
                "GROUP BY jalon_id",
                (projet_id, household),
            ).fetchall()
        }
        history_by_jalon = {}
        try:
            journal_rows = db.execute(
                "SELECT * FROM projets_jalons_journal "
                "WHERE projet_id = ? AND household_id = ? ORDER BY id",
                (projet_id, household),
            ).fetchall()
        except Exception:
            journal_rows = []
        for journal_row in journal_rows:
            entry = dict(journal_row)
            entry["action_label"] = JOURNAL_ACTION_LABELS.get(
                entry.get("action"), entry.get("action") or "")
            history_by_jalon.setdefault(int(entry["jalon_id"]), []).append(entry)
        today = date.today().isoformat()
        result = []
        for row in rows:
            item = _milestone_view(
                dict(row), paid_by_jalon.get(int(row["id"]), 0),
                history_by_jalon.get(int(row["id"]), []))
            item["member_label"] = item.get("member_name") or "Non attribué"
            item["overdue"] = bool(
                item.get("state") != "fait" and item.get("due_date")
                and item["due_date"] < today)
            result.append(item)
        return result

    def _payload(db, row, history=None, milestones=None) -> dict:
        item = dict(row)
        household = item["household_id"]
        spent_row = db.execute(
            """
            SELECT COALESCE(SUM(ABS(t.amount)), 0) AS spent, COUNT(*) AS total
            FROM projets_depenses d
            JOIN transactions t ON t.id = d.transaction_id
            WHERE d.projet_id = ? AND d.household_id = ?
            """,
            (item["id"], household),
        ).fetchone()
        extra_row = db.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS total_count "
            "FROM projets_operations_extra WHERE projet_id = ? AND household_id = ?",
            (item["id"], household),
        ).fetchone()
        payments_row = db.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS total_count "
            "FROM projets_paiements WHERE projet_id = ? AND household_id = ?",
            (item["id"], household),
        ).fetchone()
        funding_row = db.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS total_count "
            "FROM projets_financements WHERE projet_id = ? AND household_id = ?",
            (item["id"], household),
        ).fetchone()
        if milestones is None:
            milestones = _milestones(db, item["id"], household)
        item["budget"] = _money(item.get("budget"))
        item["legacy_spent"] = _money(item.get("legacy_spent"))
        item["annual_gain"] = _money(item.get("annual_gain"))
        item["funding_total"] = _money(funding_row["total"])
        item["funding_count"] = int(funding_row["total_count"] or 0)
        item["force_balance"] = bool(item.get("force_balance"))
        item["archived_at"] = str(item.get("archived_at") or "")
        item["archived"] = bool(item["archived_at"])
        item["expenses_count"] = int(spent_row["total"] or 0)
        item["linked_total"] = _money(spent_row["spent"])
        item["extra_total"] = _money(extra_row["total"])
        item["extra_count"] = int(extra_row["total_count"] or 0)
        item["payments_total"] = _money(payments_row["total"])
        item["payments_count"] = int(payments_row["total_count"] or 0)
        # Dépenses réelles : trois entrées distinctes, chacune comptée
        # une seule fois. Une opération rattachée ou payée via une
        # opération existante est bloquée partout ailleurs.
        item["spent"] = _money(
            item["linked_total"] + item["extra_total"] + item["payments_total"])
        item["spent_source"] = "operations"
        if (item["expenses_count"] == 0 and item["extra_count"] == 0
                and item["payments_count"] == 0 and item["legacy_spent"] > 0):
            item["spent"] = item["legacy_spent"]
            item["spent_source"] = "historique"
        item["spent_real"] = item["spent"]
        # Budget sur base des devis : devis validés ou payés des
        # jalons, sans jamais réécrire le budget estimé d'origine.
        item["quote_budget"] = _money(sum(
            m["amount"] for m in milestones if m.get("quote_counted")))
        item["quote_count"] = sum(1 for m in milestones if m.get("quote_counted"))
        item["quote_gap"] = _money(item["quote_budget"] - item["budget"])
        item["quote_deviation_pct"] = (
            round(item["quote_gap"] / item["budget"] * 100, 1)
            if item["budget"] > 0 else None)
        item["quote_covered"] = bool(
            item["budget"] > 0 and item["quote_budget"] <= item["budget"])
        item["remaining_to_pay"] = _money(sum(
            m["remaining_amount"] for m in milestones if m.get("quote_counted")))
        if item["force_balance"]:
            item["spent"] = item["budget"]
            item["spent_source"] = "equilibre"
        item["remaining"] = _money(item["budget"] - item["spent"])
        item["progress"] = (
            round(min(100, item["spent"] / item["budget"] * 100), 1)
            if item["budget"] > 0 else 0
        )
        item["funding_gap"] = _money(item["funding_total"] - item["spent"])
        # Retour sur investissement indicatif : coût total rapporté au
        # gain ou à l'économie estimée par an.
        roi_cost = item["spent"] if item["spent"] > 0 else item["budget"]
        item["roi_cost"] = _money(roi_cost)
        item["roi_years"] = (
            round(roi_cost / item["annual_gain"], 1)
            if item["annual_gain"] > 0 and roi_cost > 0 else None
        )
        item["roi_months"] = (
            round(item["roi_years"] * 12) if item["roi_years"] is not None else None
        )
        core_id = item.get("core_project_id")
        item["core_project_id"] = int(core_id) if core_id else None
        linked = None
        if item["core_project_id"]:
            if history is None:
                history = _history(db)
            linked = history["by_id"].get(item["core_project_id"])
        item["history_project"] = linked
        item["linked_trip"] = (linked or {}).get("linked_trip")
        item["links"] = (linked or {}).get("links", [])
        item["virtual"] = False
        status = str(item.get("status") or "")
        if status not in STATUSES:
            status = HISTORY_STATUS_MAP.get(
                str((linked or {}).get("status") or "").strip().casefold(), "planifie")
        item["status"] = status
        item["status_label"] = STATUSES[status]
        item["type_label"] = TYPES.get(item.get("project_type"), "Autre")
        item["member_label"] = item.get("member_name") or "Foyer entier"
        period = _period(item, date.today().isoformat())
        item["period"] = period
        item["period_label"] = PERIOD_LABELS[period]
        item["milestones"] = milestones
        item["milestones_total"] = len(milestones)
        item["milestones_done"] = sum(1 for m in milestones if m["state"] == "fait")
        item["milestones_closed"] = sum(1 for m in milestones if m.get("closed"))
        item["milestones_overdue"] = sum(1 for m in milestones if m["overdue"])
        upcoming = [m for m in milestones if m["state"] != "fait" and m.get("due_date")]
        item["next_milestone"] = upcoming[0] if upcoming else None
        item["health"] = _health(item, milestones, date.today().isoformat())
        return item

    def _summary(items) -> dict:
        summary = {}
        for period in ("upcoming", "current", "past"):
            subset = [i for i in items if i["period"] == period]
            summary[period] = {
                "label": PERIOD_LABELS[period],
                "count": len(subset),
                "budget": _money(sum(i["budget"] for i in subset)),
                "quote_budget": _money(sum(i.get("quote_budget", 0) for i in subset)),
                "spent": _money(sum(i["spent"] for i in subset)),
                "remaining": _money(sum(i["remaining"] for i in subset)),
                "remaining_to_pay": _money(
                    sum(i.get("remaining_to_pay", 0) for i in subset)),
            }
        summary["all"] = {
            "label": "Tous",
            "count": len(items),
            "budget": _money(sum(i["budget"] for i in items)),
            "quote_budget": _money(sum(i.get("quote_budget", 0) for i in items)),
            "spent": _money(sum(i["spent"] for i in items)),
            "remaining": _money(sum(i["remaining"] for i in items)),
            "remaining_to_pay": _money(
                sum(i.get("remaining_to_pay", 0) for i in items)),
            "overdue_milestones": sum(i["milestones_overdue"] for i in items),
            "at_risk": sum(1 for i in items if i["health"]["level"] == "red"),
        }
        return summary

    def _get(db, projet_id):
        return db.execute(
            "SELECT * FROM projets_projets WHERE id = ? AND household_id = ?",
            (projet_id, context.household_id()),
        ).fetchone()

    def _optional_id(value, label):
        if value in (None, "", 0, "0"):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ValueError(label)

    def _member_fields(db, data, current):
        def pick(key, default=""):
            return data[key] if key in data else current.get(key, default)

        member_id = _optional_id(pick("member_id"), "Choisissez un membre valide.")
        member_name = context.clean_text(pick("member_name"), 120)
        if member_id is not None:
            members = {int(m["id"]): m for m in _members(db)}
            if member_id not in members:
                raise ValueError("Ce membre est introuvable.")
            member_name = members[member_id].get("name") or member_name
        else:
            member_name = ""
        return member_id, member_name

    def _fields(db, data, current=None):
        current = dict(current) if current is not None else {}

        def pick(key, default=""):
            return data[key] if key in data else current.get(key, default)

        title = context.clean_text(pick("title"), 160)
        if not title:
            raise ValueError("Indiquez le nom du projet.")
        project_type = str(pick("project_type", "autre") or "autre")
        if project_type not in TYPES:
            raise ValueError("Choisissez un type de projet valide.")
        status = str(pick("status") or "").strip()
        if status and status not in STATUSES:
            raise ValueError("Choisissez un statut valide.")
        if not status:
            status = "planifie"
        priority = context.clean_text(pick("priority", "Moyenne"), 20) or "Moyenne"
        if priority not in PRIORITIES:
            raise ValueError("Choisissez une priorité valide.")
        start_date = _parse_date(pick("start_date"), "La date de début")
        target_date = _parse_date(pick("target_date"), "La date cible")
        if start_date and target_date and target_date < start_date:
            raise ValueError("La date cible précède la date de début.")
        budget = _money(pick("budget", 0))
        annual_gain = _money(pick("annual_gain", 0))
        if not 0 <= budget < 100_000_000 or not 0 <= annual_gain < 100_000_000:
            raise ValueError("Les montants doivent être positifs.")
        member_id, member_name = _member_fields(db, data, current)
        force = pick("force_balance", 0)
        return {
            "title": title,
            "objective": context.clean_text(pick("objective"), 600),
            "project_type": project_type,
            "category": context.clean_text(pick("category"), 80),
            "member_id": member_id,
            "member_name": member_name,
            "members_text": context.clean_text(pick("members_text"), 300),
            "status": status,
            "priority": priority,
            "start_date": start_date,
            "target_date": target_date,
            "budget": budget,
            "annual_gain": annual_gain,
            "roi_notes": context.clean_text(pick("roi_notes"), 600),
            "contact": context.clean_text(pick("contact"), 300),
            "reference": context.clean_text(pick("reference"), 200),
            "comments": context.clean_text(pick("comments"), 2000),
            "force_balance": 1 if force in (1, True, "1", "true", "on") else 0,
        }

    def _milestone_fields(db, data, current=None):
        current = dict(current) if current is not None else {}

        def pick(key, default=""):
            return data[key] if key in data else current.get(key, default)

        label = context.clean_text(pick("label"), 200)
        if not label:
            raise ValueError("Indiquez le libellé du jalon.")
        state = str(pick("state", "a_faire") or "a_faire")
        if state not in MILESTONE_STATES:
            raise ValueError("Choisissez un état de jalon valide.")
        amount = _money(pick("amount", 0))
        if not 0 <= amount < 100_000_000:
            raise ValueError("Le montant du jalon doit être positif.")
        quote_state = str(pick("quote_state", "propose") or "propose")
        if quote_state in ("paye_acompte", "paye_totalite"):
            raise ValueError(
                "Le statut « payé » vient du bouton Payer, pas d'une saisie directe.")
        if quote_state not in ("propose", "valide"):
            raise ValueError("Choisissez un statut de devis valide.")
        member_id, member_name = _member_fields(db, data, current)
        try:
            position = int(pick("position", 0) or 0)
        except (TypeError, ValueError):
            position = 0
        return {
            "label": label,
            "due_date": _parse_date(pick("due_date"), "La date cible du jalon"),
            "member_id": member_id,
            "member_name": member_name,
            "state": state,
            "amount": amount,
            "quote_state": quote_state,
            "note": context.clean_text(pick("note"), 600),
            "position": position,
        }

    def _funding_fields(db, data, current=None):
        current = dict(current) if current is not None else {}

        def pick(key, default=""):
            return data[key] if key in data else current.get(key, default)

        source_type = str(pick("source_type", "autre") or "autre")
        if source_type not in FUNDING_TYPES:
            raise ValueError("Choisissez un type de financement valide.")
        amount = _money(pick("amount", 0))
        if not 0 <= amount < 100_000_000:
            raise ValueError("Le montant apporté doit être positif.")
        transaction_id = _optional_id(pick("transaction_id"), "Choisissez une opération valide.")
        if transaction_id is not None:
            known = {int(i["id"]) for i in context.list_transactions(db)}
            if transaction_id not in known:
                raise ValueError("Cette opération est introuvable.")
        account_id = _optional_id(pick("account_id"), "Choisissez un compte valide.")
        account_label = context.clean_text(pick("account_label"), 160)
        if account_id is not None:
            accounts = {int(a["id"]): a for a in context.list_accounts(db)}
            if account_id not in accounts:
                raise ValueError("Ce compte est introuvable.")
            if not account_label:
                account = accounts[account_id]
                account_label = " · ".join(
                    part for part in (account.get("name"), account.get("bank")) if part)
        return {
            "source_type": source_type,
            "label": context.clean_text(pick("label"), 200),
            "amount": amount,
            "transaction_id": transaction_id,
            "account_id": account_id,
            "account_label": account_label,
        }

    def _money_entry_fields(data, current=None, label_required=True):
        """Opération extra ou paiement de jalon : source, date, montant."""
        current = dict(current) if current is not None else {}

        def pick(key, default=""):
            return data[key] if key in data else current.get(key, default)

        source = str(pick("source", "autre") or "autre")
        if source not in PAYMENT_SOURCES:
            raise ValueError("Choisissez une source valide.")
        label = context.clean_text(pick("label"), 200)
        if label_required and not label:
            raise ValueError("Indiquez le libellé de l'opération extra.")
        amount = _money(pick("amount", 0))
        if not 0 < amount < 100_000_000:
            raise ValueError("Le montant doit être positif.")
        entry_date = _parse_date(pick("date"), "La date") or date.today().isoformat()
        return {
            "source": source,
            "label": label,
            "date": entry_date,
            "amount": amount,
            "note": context.clean_text(pick("note"), 600),
        }

    def _sync_milestones(db, projet_id, household, legacy_steps):
        rows = db.execute(
            "SELECT * FROM projets_jalons WHERE projet_id = ? AND household_id = ?",
            (projet_id, household),
        ).fetchall()
        by_core = {int(r["core_step_id"]): r for r in rows if r["core_step_id"]}
        for step in legacy_steps or []:
            core_step_id = int(step["id"])
            state = "fait" if step.get("done") else "a_faire"
            if core_step_id in by_core:
                row = by_core[core_step_id]
                # Un jalon clôturé définitivement n'est jamais écrasé
                # par la resynchronisation historique.
                if _is_locked(dict(row), _paid_total(db, row["id"], household)):
                    continue
                if not row["edited"]:
                    db.execute(
                        "UPDATE projets_jalons SET label = ?, due_date = ?, "
                        "amount = ?, note = ?, position = ?, "
                        "state = CASE WHEN state = 'en_cours' AND ? = 'a_faire' "
                        "THEN state ELSE ? END, updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = ?",
                        (step.get("label") or "", step.get("due_date") or "",
                         _money(step.get("amount")), step.get("note") or "",
                         int(step.get("position") or 0), state, state, row["id"]),
                    )
                continue
            db.execute(
                """
                INSERT INTO projets_jalons(
                    household_id, projet_id, label, due_date, state, amount,
                    note, position, core_step_id)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (household, projet_id, step.get("label") or "",
                 step.get("due_date") or "", state, _money(step.get("amount")),
                 step.get("note") or "", int(step.get("position") or 0),
                 core_step_id),
            )

    def _sync_history(db) -> dict:
        """Reprend l'ancien développement Projets, idempotent.

        Import des fiches inconnues, rapprochement d'un projet du
        module manifestement identique, jalons historiques repris, et
        une fiche déjà reprise et éditée dans le module n'est jamais
        écrasée. En démo, aucune écriture : affichage virtuel.
        """
        history = _history(db)
        if context.demo_mode():
            return history
        household = context.household_id()
        rows = db.execute(
            "SELECT * FROM projets_projets WHERE household_id = ?", (household,)
        ).fetchall()
        by_core = {int(r["core_project_id"]): r for r in rows if r["core_project_id"]}
        unlinked = [r for r in rows if not r["core_project_id"]]

        def _norm(value):
            return " ".join(str(value or "").strip().casefold().split())

        for item in history["projects"]:
            core_id = int(item["id"])
            title = item.get("label") or "Projet"
            status = HISTORY_STATUS_MAP.get(
                str(item.get("status") or "").strip().casefold(), "planifie")
            if core_id in by_core:
                row = by_core[core_id]
                if not row["edited"]:
                    db.execute(
                        """
                        UPDATE projets_projets SET title = ?, objective = ?,
                            category = ?, member_id = ?, member_name = ?,
                            status = ?, priority = ?, start_date = ?,
                            target_date = ?, budget = ?, legacy_spent = ?,
                            comments = ?, updated_at = CURRENT_TIMESTAMP
                        WHERE id = ?
                        """,
                        (title, item.get("objective") or "",
                         item.get("category") or "", item.get("member_id"),
                         item.get("member_name") or "", status,
                         item.get("priority") or "Moyenne",
                         item.get("start_date") or "",
                         item.get("target_date") or "",
                         _money(item.get("budget")), _money(item.get("spent")),
                         item.get("notes") or "", row["id"]),
                    )
                _sync_milestones(db, row["id"], household, item.get("steps"))
                continue
            match = next(
                (r for r in unlinked
                 if _norm(r["title"]) == _norm(title)
                 and ((item.get("target_date") and r["target_date"] == item["target_date"])
                      or (item.get("start_date") and r["start_date"] == item["start_date"]))),
                None,
            )
            if match is not None:
                db.execute(
                    "UPDATE projets_projets SET core_project_id = ?, "
                    "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (core_id, match["id"]),
                )
                unlinked.remove(match)
                _sync_milestones(db, match["id"], household, item.get("steps"))
                continue
            cursor = db.execute(
                """
                INSERT INTO projets_projets(
                    household_id, title, objective, project_type, category,
                    member_id, member_name, status, priority, start_date,
                    target_date, budget, legacy_spent, comments, core_project_id)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    household, title, item.get("objective") or "",
                    _legacy_type(item), item.get("category") or "",
                    item.get("member_id"), item.get("member_name") or "",
                    status, item.get("priority") or "Moyenne",
                    item.get("start_date") or "", item.get("target_date") or "",
                    _money(item.get("budget")), _money(item.get("spent")),
                    item.get("notes") or "", core_id,
                ),
            )
            _sync_milestones(db, cursor.lastrowid, household, item.get("steps"))
        return history

    def _virtual(item) -> dict:
        status = HISTORY_STATUS_MAP.get(
            str(item.get("status") or "").strip().casefold(), "planifie")
        budget = _money(item.get("budget"))
        spent = _money(item.get("spent"))
        milestones = []
        today = date.today().isoformat()
        for step in item.get("steps") or []:
            state = "fait" if step.get("done") else "a_faire"
            milestones.append({
                "id": -int(step["id"]), "label": step.get("label") or "",
                "due_date": step.get("due_date") or "", "member_id": None,
                "member_name": "", "member_label": "Non attribué",
                "state": state, "state_label": MILESTONE_STATES[state],
                "task_state": state,
                "amount": _money(step.get("amount")), "note": step.get("note") or "",
                "quote_state": "propose",
                "quote_state_label": QUOTE_STATES["propose"],
                "quote_counted": False, "validated": False, "closed": False,
                "locked": False, "closed_label": "", "can_reopen": False,
                "can_reclose": False, "reopened": False,
                "closure_reopened": False, "closure_conditions": False,
                "closed_at": "", "closed_by": "", "reopened_at": "",
                "reopened_by": "", "reopen_note": "", "closure_history": [],
                "paid_amount": 0, "remaining_amount": _money(step.get("amount")),
                "paid_in_full": False, "can_validate": False, "can_pay": False,
                "position": int(step.get("position") or 0),
                "overdue": bool(state != "fait" and step.get("due_date")
                                and step["due_date"] < today),
            })
        base = {
            "id": -int(item["id"]), "household_id": context.household_id(),
            "title": item.get("label") or "Projet",
            "objective": item.get("objective") or "",
            "project_type": _legacy_type(item),
            "category": item.get("category") or "",
            "member_id": item.get("member_id"),
            "member_name": item.get("member_name") or "",
            "members_text": "", "status": status,
            "priority": item.get("priority") or "Moyenne",
            "start_date": item.get("start_date") or "",
            "target_date": item.get("target_date") or "",
            "budget": budget, "legacy_spent": spent,
            "annual_gain": 0, "roi_notes": "", "contact": "", "reference": "",
            "comments": item.get("notes") or "",
            "force_balance": False, "archived": False, "archived_at": "",
            "core_project_id": int(item["id"]), "history_project": item,
            "linked_trip": item.get("linked_trip"), "links": item.get("links", []),
            "virtual": True, "expenses_count": 0,
            "linked_total": 0, "extra_total": 0, "extra_count": 0,
            "payments_total": 0, "payments_count": 0,
            "quote_budget": 0, "quote_count": 0,
            "quote_gap": _money(0 - budget),
            "quote_deviation_pct": -100.0 if budget > 0 else None,
            "quote_covered": bool(budget > 0),
            "remaining_to_pay": 0,
            "spent": spent, "spent_real": spent, "spent_source": "historique",
            "remaining": _money(budget - spent),
            "progress": round(min(100, spent / budget * 100), 1) if budget > 0 else 0,
            "funding_total": 0, "funding_count": 0,
            "funding_gap": _money(0 - spent),
            "roi_cost": spent if spent > 0 else budget,
            "roi_years": None, "roi_months": None,
            "status_label": STATUSES[status],
            "type_label": TYPES[_legacy_type(item)],
            "member_label": item.get("member_name") or "Foyer entier",
            "milestones": milestones,
            "milestones_total": len(milestones),
            "milestones_done": sum(1 for m in milestones if m["state"] == "fait"),
            "milestones_closed": 0,
            "milestones_overdue": sum(1 for m in milestones if m["overdue"]),
        }
        upcoming = [m for m in milestones if m["state"] != "fait" and m.get("due_date")]
        base["next_milestone"] = upcoming[0] if upcoming else None
        period = _period(base, today)
        base["period"] = period
        base["period_label"] = PERIOD_LABELS[period]
        base["health"] = _health(base, milestones, today)
        return base

    def _linked_transaction_ids(db):
        ids = {
            item["transaction_id"]
            for item in db.execute("SELECT transaction_id FROM projets_depenses").fetchall()
        }
        # Une opération déjà utilisée pour payer un jalon ne peut pas
        # être rattachée en plus : le paiement la compte déjà.
        try:
            ids.update(
                item["transaction_id"]
                for item in db.execute(
                    "SELECT transaction_id FROM projets_paiements "
                    "WHERE transaction_id IS NOT NULL").fetchall()
            )
        except Exception:
            pass
        # Une opération déjà rattachée à un voyage ou une activité n'est
        # pas re-proposée : pas de double comptage entre modules.
        for table in ("vacances_depenses", "loisirs_depenses", "protection_depenses", "sante_depenses", "fiscal_depenses"):
            try:
                ids.update(
                    item["transaction_id"]
                    for item in db.execute(
                        f"SELECT transaction_id FROM {table}").fetchall()
                )
            except Exception:
                pass
        return ids

    @blueprint.get("/api/modules/projets/view")
    def projets_fragment():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template("projets/fragment.html", demo_mode=context.demo_mode())

    @blueprint.get("/projets")
    def projets_page():
        return redirect("/#module/projets", code=302)

    @blueprint.get("/projets/<int:projet_id>")
    def projets_detail_page(projet_id):
        return redirect(f"/#module/projets/project/{projet_id}", code=302)

    @blueprint.get("/api/modules/projets/projects")
    def list_projects():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            history = _sync_history(db)
            rows = db.execute(
                "SELECT * FROM projets_projets WHERE household_id = ? "
                "ORDER BY CASE WHEN status IN ('en_cours','planifie') THEN 0 ELSE 1 END, "
                "target_date = '', target_date, title COLLATE NOCASE, id",
                (context.household_id(),),
            ).fetchall()
            all_items = [_payload(db, row, history) for row in rows]
            items = [i for i in all_items if not i["archived"]]
            archived = [i for i in all_items if i["archived"]]
            if context.demo_mode():
                linked = {i["core_project_id"] for i in items if i["core_project_id"]}
                items.extend(
                    _virtual(item) for item in history["projects"]
                    if int(item["id"]) not in linked
                )
            return jsonify({
                "projects": items,
                "archived_projects": archived,
                "summary": _summary(items),
                "archived_summary": _summary(archived),
                "members": _members(db),
                "types": TYPES,
                "statuses": STATUSES,
                "history": {
                    "section_enabled": history["section_enabled"],
                    "count": len(history["projects"]),
                },
            })

    @blueprint.post("/api/modules/projets/projects")
    def create_project():
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            try:
                fields = _fields(db, data)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc) or "Le projet n'est pas valide."), 400
            core_id = None
            if context.create_project_history is not None:
                created = context.create_project_history(db, fields)
                core_id = int(created["id"])
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO projets_projets(household_id, {', '.join(columns)}, core_project_id) "
                f"VALUES(?, {', '.join('?' for _ in columns)}, ?)",
                (context.household_id(), *fields.values(), core_id),
            )
            _audit(db, "creation", "projet", cursor.lastrowid,
                   fields.get("title", ""), after=dict(fields))
            return jsonify({"project": _payload(db, _get(db, cursor.lastrowid))}), 201

    @blueprint.get("/api/modules/projets/projects/<int:projet_id>")
    def project_detail(projet_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            row = _get(db, projet_id)
            if row is None:
                return jsonify(error="Projet introuvable."), 404
            history = _history(db)
            project = _payload(db, row, history)
            expenses = db.execute(
                """
                SELECT d.id AS link_id, t.id AS transaction_id, t.date, t.label,
                       t.origin, t.member, ABS(t.amount) AS amount
                FROM projets_depenses d
                JOIN transactions t ON t.id = d.transaction_id
                WHERE d.projet_id = ? AND d.household_id = ?
                ORDER BY t.date, t.id
                """,
                (projet_id, context.household_id()),
            ).fetchall()
            linked_ids = _linked_transaction_ids(db)
            candidates = [
                item for item in context.list_expense_transactions(db)
                if item["id"] not in linked_ids
            ]
            financements = []
            for item in db.execute(
                "SELECT * FROM projets_financements "
                "WHERE projet_id = ? AND household_id = ? ORDER BY id",
                (projet_id, context.household_id()),
            ).fetchall():
                entry = dict(item)
                entry["source_label"] = FUNDING_TYPES.get(
                    entry["source_type"], entry["source_type"])
                entry["amount"] = _money(entry["amount"])
                financements.append(entry)
            souvenirs = [dict(item) for item in db.execute(
                "SELECT * FROM projets_souvenirs "
                "WHERE projet_id = ? AND household_id = ? ORDER BY id",
                (projet_id, context.household_id()),
            ).fetchall()]
            extra_operations = []
            for item in db.execute(
                "SELECT * FROM projets_operations_extra "
                "WHERE projet_id = ? AND household_id = ? ORDER BY date, id",
                (projet_id, context.household_id()),
            ).fetchall():
                entry = dict(item)
                entry["source_label"] = PAYMENT_SOURCES.get(
                    entry["source"], entry["source"])
                entry["amount"] = _money(entry["amount"])
                extra_operations.append(entry)
            payments = []
            locked_by_jalon = {
                int(m["id"]): bool(m.get("closed"))
                for m in project["milestones"]
            }
            for item in db.execute(
                """
                SELECT p.*, j.label AS jalon_label
                FROM projets_paiements p
                JOIN projets_jalons j ON j.id = p.jalon_id
                WHERE p.projet_id = ? AND p.household_id = ?
                ORDER BY p.date, p.id
                """,
                (projet_id, context.household_id()),
            ).fetchall():
                entry = dict(item)
                entry["source_label"] = PAYMENT_SOURCES.get(
                    entry["source"], entry["source"])
                entry["amount"] = _money(entry["amount"])
                # Verrou dérivé (fait + payé en totalité), pas le seul
                # drapeau persisté : le retrait est bloqué pareil.
                entry["jalon_closed"] = locked_by_jalon.get(
                    int(entry["jalon_id"]), False)
                entry["jalon_closed_label"] = (
                    CLOSED_LABEL if entry["jalon_closed"] else "")
                payments.append(entry)
            return jsonify({
                "project": project,
                "milestones": project["milestones"],
                "milestone_states": MILESTONE_STATES,
                "quote_states": QUOTE_STATES,
                "payment_sources": PAYMENT_SOURCES,
                "expenses": [dict(item) for item in expenses],
                "extra_operations": extra_operations,
                "payments": payments,
                "candidates": candidates,
                "financements": financements,
                "funding_types": FUNDING_TYPES,
                "statuses": STATUSES,
                "types": TYPES,
                "souvenirs": souvenirs,
                "accounts": context.list_accounts(db),
                "funding_candidates": context.list_transactions(db),
                "members": _members(db),
                "history_entries": (project.get("history_project") or {}).get("events", []),
            })

    @blueprint.put("/api/modules/projets/projects/<int:projet_id>")
    def update_project(projet_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get(db, projet_id)
            if current is None:
                return jsonify(error="Projet introuvable."), 404
            try:
                fields = _fields(db, data, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE projets_projets SET {assignments}, edited = 1, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND household_id = ?",
                (*fields.values(), projet_id, context.household_id()),
            )
            _audit(db, "modification", "projet", projet_id,
                   fields.get("title", ""),
                   before={k: current[k] for k in fields if k in current.keys()},
                   after=dict(fields))
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.patch("/api/modules/projets/projects/<int:projet_id>")
    def patch_project(projet_id):
        data = request.get_json(silent=True) or {}
        allowed = {
            key: data[key]
            for key in ("status", "force_balance", "archived") if key in data
        }
        if not allowed:
            return jsonify(error="Rien à modifier."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get(db, projet_id)
            if current is None:
                return jsonify(error="Projet introuvable."), 404
            try:
                fields = _fields(db, allowed, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            archived_at = str(current["archived_at"] or "")
            if "archived" in allowed:
                want = allowed["archived"] in (1, True, "1", "true", "on")
                archived_at = (
                    archived_at or datetime.now().isoformat(timespec="seconds")
                    if want else ""
                )
            db.execute(
                "UPDATE projets_projets SET status = ?, force_balance = ?, "
                "archived_at = ?, edited = 1, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND household_id = ?",
                (fields["status"], fields["force_balance"], archived_at,
                 projet_id, context.household_id()),
            )
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.delete("/api/modules/projets/projects/<int:projet_id>")
    def delete_project(projet_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get(db, projet_id)
            if current is None:
                return jsonify(error="Projet introuvable."), 404
            household = context.household_id()
            # Supprimer le projet ne doit pas contourner le verrou
            # d'un jalon clôturé définitivement.
            locked = [m for m in _milestones(db, projet_id, household)
                      if m.get("closed")]
            if locked:
                return jsonify(
                    error="Ce projet contient un jalon clôturé "
                          "définitivement (« " + locked[0]["label"] + " ») : "
                          "rouvrez-le explicitement avant de supprimer "
                          "le projet.",
                    closed=True, closed_label=CLOSED_LABEL), 409
            for table in ("projets_jalons_journal", "projets_depenses",
                          "projets_operations_extra",
                          "projets_paiements", "projets_financements",
                          "projets_souvenirs", "projets_jalons"):
                db.execute(
                    f"DELETE FROM {table} WHERE projet_id = ? AND household_id = ?",
                    (projet_id, household),
                )
            db.execute(
                "DELETE FROM projets_projets WHERE id = ? AND household_id = ?",
                (projet_id, household),
            )
            _audit(db, "suppression", "projet", projet_id, current["title"],
                   before={"title": current["title"],
                           "status": current["status"],
                           "budget": current["budget"]})
            return jsonify({"deleted": True})

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/expenses")
    def link_expense(projet_id):
        data = request.get_json(silent=True) or {}
        try:
            transaction_id = int(data.get("transaction_id"))
        except (TypeError, ValueError):
            return jsonify(error="Choisissez une opération à rattacher."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, projet_id) is None:
                return jsonify(error="Projet introuvable."), 404
            if context.get_expense_transaction(db, transaction_id) is None:
                return jsonify(error="Opération introuvable ou non rattachable."), 404
            if transaction_id in _linked_transaction_ids(db):
                return jsonify(
                    error="Cette opération est déjà rattachée à un projet, "
                          "un voyage ou une activité, ou déjà utilisée "
                          "pour payer un jalon."
                ), 409
            db.execute(
                "INSERT INTO projets_depenses(household_id, projet_id, transaction_id) "
                "VALUES(?, ?, ?)",
                (context.household_id(), projet_id, transaction_id),
            )
            return jsonify({"project": _payload(db, _get(db, projet_id))}), 201

    @blueprint.delete("/api/modules/projets/projects/<int:projet_id>/expenses/<int:link_id>")
    def unlink_expense(projet_id, link_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, projet_id) is None:
                return jsonify(error="Projet introuvable."), 404
            cursor = db.execute(
                "DELETE FROM projets_depenses "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (link_id, projet_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Rattachement introuvable."), 404
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/operations-extra")
    def create_extra_operation(projet_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, projet_id) is None:
                return jsonify(error="Projet introuvable."), 404
            try:
                fields = _money_entry_fields(data)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO projets_operations_extra(household_id, projet_id, {', '.join(columns)}) "
                f"VALUES(?, ?, {', '.join('?' for _ in columns)})",
                (context.household_id(), projet_id, *fields.values()),
            )
            _audit(db, "creation", "jalon_projet", cursor.lastrowid,
                   fields.get("label", ""),
                   after={**dict(fields), "projet_id": projet_id})
            return jsonify({"id": cursor.lastrowid,
                            "project": _payload(db, _get(db, projet_id))}), 201

    @blueprint.put("/api/modules/projets/projects/<int:projet_id>/operations-extra/<int:child_id>")
    def update_extra_operation(projet_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "projets_operations_extra", projet_id, child_id)
            if current is None:
                return jsonify(error="Opération extra introuvable."), 404
            try:
                fields = _money_entry_fields(data, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE projets_operations_extra SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (*fields.values(), child_id, projet_id, context.household_id()),
            )
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.delete("/api/modules/projets/projects/<int:projet_id>/operations-extra/<int:child_id>")
    def delete_extra_operation(projet_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM projets_operations_extra "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (child_id, projet_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Opération extra introuvable."), 404
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/jalons/reorder")
    def reorder_milestones(projet_id):
        data = request.get_json(silent=True) or {}
        order = data.get("order")
        if not isinstance(order, list) or not order:
            return jsonify(error="Indiquez le nouvel ordre des jalons."), 400
        try:
            order = [int(value) for value in order]
        except (TypeError, ValueError):
            return jsonify(error="Ordre de jalons invalide."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, projet_id) is None:
                return jsonify(error="Projet introuvable."), 404
            existing = {
                int(row["id"]) for row in db.execute(
                    "SELECT id FROM projets_jalons "
                    "WHERE projet_id = ? AND household_id = ?",
                    (projet_id, context.household_id()),
                ).fetchall()
            }
            if set(order) != existing or len(order) != len(existing):
                return jsonify(
                    error="L'ordre doit reprendre tous les jalons du projet, "
                          "une seule fois chacun."), 400
            current = _milestones(db, projet_id, context.household_id())
            current_order = [int(m["id"]) for m in current]
            locked_ids = {int(m["id"]) for m in current if m.get("closed")}
            if any(order.index(jalon_id) != current_order.index(jalon_id)
                   for jalon_id in locked_ids):
                return _locked_response()
            for position, jalon_id in enumerate(order, 1):
                db.execute(
                    "UPDATE projets_jalons SET position = ?, edited = 1, "
                    "updated_at = CURRENT_TIMESTAMP "
                    "WHERE id = ? AND projet_id = ? AND household_id = ?",
                    (position, jalon_id, projet_id, context.household_id()),
                )
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/jalons/trier-date")
    def sort_milestones_by_date(projet_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, projet_id) is None:
                return jsonify(error="Projet introuvable."), 404
            rows = db.execute(
                "SELECT id FROM projets_jalons "
                "WHERE projet_id = ? AND household_id = ? "
                "ORDER BY due_date = '', due_date, position, id",
                (projet_id, context.household_id()),
            ).fetchall()
            new_order = [int(row["id"]) for row in rows]
            current = _milestones(db, projet_id, context.household_id())
            current_order = [int(m["id"]) for m in current]
            locked_ids = {int(m["id"]) for m in current if m.get("closed")}
            if any(new_order.index(jalon_id) != current_order.index(jalon_id)
                   for jalon_id in locked_ids):
                return _locked_response()
            for position, row in enumerate(rows, 1):
                db.execute(
                    "UPDATE projets_jalons SET position = ?, edited = 1, "
                    "updated_at = CURRENT_TIMESTAMP "
                    "WHERE id = ? AND projet_id = ? AND household_id = ?",
                    (position, row["id"], projet_id, context.household_id()),
                )
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/jalons/<int:child_id>/valider")
    def validate_milestone(projet_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "projets_jalons", projet_id, child_id)
            if current is None:
                return jsonify(error="Jalon introuvable."), 404
            view = next(
                (m for m in _milestones(db, projet_id, context.household_id())
                 if int(m["id"]) == child_id), None)
            if view["closed"]:
                return _locked_response()
            if view["validated"] or view["quote_counted"]:
                return jsonify({"project": _payload(db, _get(db, projet_id))})
            if view["state"] != "fait":
                return jsonify(
                    error="Le jalon se valide quand sa tâche est « Fait »."), 400
            if view["amount"] <= 0:
                return jsonify(
                    error="Indiquez d'abord le montant du devis du jalon."), 400
            db.execute(
                "UPDATE projets_jalons SET validated = 1, quote_state = 'valide', "
                "edited = 1, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (child_id, projet_id, context.household_id()),
            )
            _audit(db, "validation", "jalon_projet", child_id,
                   current["label"], before={"validated": 0},
                   after={"validated": 1, "quote_state": "valide",
                          "projet_id": projet_id})
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/jalons/<int:child_id>/payer")
    def pay_milestone(projet_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "projets_jalons", projet_id, child_id)
            if current is None:
                return jsonify(error="Jalon introuvable."), 404
            view = next(
                (m for m in _milestones(db, projet_id, context.household_id())
                 if int(m["id"]) == child_id), None)
            if view["closed"]:
                return _locked_response()
            if view["paid_in_full"]:
                return jsonify(
                    error="Jalon déjà payé en totalité : relevez le devis "
                          "ou retirez un paiement avant d'en ajouter un."), 409
            try:
                fields = _money_entry_fields(data, label_required=False)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            if not fields["label"]:
                fields["label"] = f"Paiement — {view['label']}"
            if view["amount"] > 0 and fields["amount"] > view["remaining_amount"]:
                return jsonify(
                    error=f"Le paiement dépasse le reste à payer du jalon "
                          f"({view['remaining_amount']:.2f} €)."), 400
            transaction_id = _optional_id(
                data.get("transaction_id"), "Choisissez une opération valide.")
            if transaction_id is not None:
                if context.get_expense_transaction(db, transaction_id) is None:
                    return jsonify(
                        error="Opération introuvable ou non rattachable."), 404
                if transaction_id in _linked_transaction_ids(db):
                    return jsonify(
                        error="Cette opération est déjà rattachée ou déjà "
                              "utilisée pour un paiement : elle serait "
                              "comptée deux fois."), 409
            cursor = db.execute(
                "INSERT INTO projets_paiements("
                "household_id, projet_id, jalon_id, source, label, date, "
                "amount, note, transaction_id) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (context.household_id(), projet_id, child_id, fields["source"],
                 fields["label"], fields["date"], fields["amount"],
                 fields["note"], transaction_id),
            )
            paid_total = _money(view["paid_amount"] + fields["amount"])
            quote_amount = view["amount"]
            if quote_amount <= 0:
                # Sans devis encodé, le paiement définit le montant.
                quote_amount = paid_total
            closed = paid_total >= quote_amount
            # Payer la totalité passe la tâche à « Fait » : les deux
            # conditions de clôture sont alors remplies ensemble.
            db.execute(
                "UPDATE projets_jalons SET amount = ?, quote_state = 'valide', "
                "validated = 1, state = CASE WHEN ? THEN 'fait' ELSE state END, "
                "edited = 1, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (quote_amount, 1 if closed else 0,
                 child_id, projet_id, context.household_id()),
            )
            if closed:
                _apply_closure(
                    db, projet_id, child_id, context.household_id(), _actor(),
                    "Paiement en totalité : tâche passée à « Fait » et "
                    "jalon clôturé définitivement.")
            else:
                _refresh_closure(db, projet_id, child_id,
                                 context.household_id(), _actor())
            _audit(db, "creation", "paiement_jalon", cursor.lastrowid,
                   fields["label"] or current["label"],
                   after={"projet_id": projet_id, "jalon_id": child_id,
                          "amount": fields["amount"], "closed": closed})
            return jsonify({"id": cursor.lastrowid, "closed": closed,
                            "closed_label": CLOSED_LABEL if closed else "",
                            "project": _payload(db, _get(db, projet_id))}), 201

    @blueprint.delete("/api/modules/projets/projects/<int:projet_id>/paiements/<int:child_id>")
    def delete_payment(projet_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "projets_paiements", projet_id, child_id)
            if current is None:
                return jsonify(error="Paiement introuvable."), 404
            jalon = _child(db, "projets_jalons", projet_id, current["jalon_id"])
            if jalon is not None and _is_locked(
                    dict(jalon),
                    _paid_total(db, jalon["id"], context.household_id())):
                return _locked_response()
            db.execute(
                "DELETE FROM projets_paiements "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (child_id, projet_id, context.household_id()),
            )
            if jalon is not None:
                # Conditions devenues fausses après réouverture : la
                # suspension tombe, la reclôture redevient automatique.
                _refresh_closure(db, projet_id, jalon["id"],
                                 context.household_id(), _actor())
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    def _confirmed(data) -> bool:
        return data.get("confirm") in (1, True, "1", "true", "on")

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/jalons/<int:child_id>/rouvrir")
    def reopen_milestone(projet_id, child_id):
        """Réouverture explicite, réservée au gestionnaire.

        Confirmation obligatoire, note facultative, trace qui/quand
        journalisée et visible sur la fiche. Le jalon redevient
        modifiable ; il se reclôture explicitement, ou
        automatiquement si les conditions cessent puis redeviennent
        vraies.
        """
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if context.demo_mode():
                return jsonify(
                    error="Mode démo — lecture seule : la réouverture "
                          "d'un jalon clôturé est réservée au gestionnaire "
                          "du foyer réel."), 403
            current = _child(db, "projets_jalons", projet_id, child_id)
            if current is None:
                return jsonify(error="Jalon introuvable."), 404
            view = next(
                (m for m in _milestones(db, projet_id, context.household_id())
                 if int(m["id"]) == child_id), None)
            if not view["closed"]:
                return jsonify(
                    error="Ce jalon n'est pas clôturé définitivement : "
                          "il est déjà modifiable."), 409
            if not _confirmed(data):
                return jsonify(
                    error="Confirmez explicitement la réouverture de ce "
                          "jalon clôturé définitivement."), 400
            note = context.clean_text(data.get("note"), 600)
            actor = _actor()
            db.execute(
                "UPDATE projets_jalons SET closed = 0, closure_reopened = 1, "
                "reopened_at = ?, reopened_by = ?, reopen_note = ?, "
                "edited = 1, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (_now(), actor, note, child_id, projet_id,
                 context.household_id()),
            )
            _journal(db, projet_id, child_id, context.household_id(),
                     "reouverture", actor, note)
            _audit(db, "reouverture", "jalon_projet", child_id,
                   current["label"], before={"closed": 1},
                   after={"closed": 0, "projet_id": projet_id, "note": note})
            return jsonify({"reopened": True,
                            "project": _payload(db, _get(db, projet_id))})

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/jalons/<int:child_id>/recloturer")
    def reclose_milestone(projet_id, child_id):
        """Reclôture explicite d'un jalon rouvert, conditions remplies."""
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if context.demo_mode():
                return jsonify(
                    error="Mode démo — lecture seule : la reclôture "
                          "d'un jalon est réservée au gestionnaire du "
                          "foyer réel."), 403
            current = _child(db, "projets_jalons", projet_id, child_id)
            if current is None:
                return jsonify(error="Jalon introuvable."), 404
            view = next(
                (m for m in _milestones(db, projet_id, context.household_id())
                 if int(m["id"]) == child_id), None)
            if view["closed"]:
                return _locked_response()
            if not view["can_reclose"]:
                return jsonify(
                    error="Ce jalon ne peut pas être reclôturé : il faut "
                          "une tâche « Fait » et un devis payé en "
                          "totalité, après une réouverture."), 409
            if not _confirmed(data):
                return jsonify(
                    error="Confirmez explicitement la reclôture "
                          "définitive de ce jalon."), 400
            _apply_closure(
                db, projet_id, child_id, context.household_id(), _actor(),
                context.clean_text(data.get("note"), 600)
                or "Reclôture explicite après réouverture.")
            _audit(db, "confirmation", "jalon_projet", child_id,
                   current["label"], before={"closed": 0},
                   after={"closed": 1, "projet_id": projet_id})
            return jsonify({"closed": True, "closed_label": CLOSED_LABEL,
                            "project": _payload(db, _get(db, projet_id))})

    def _child(db, table, projet_id, child_id):
        return db.execute(
            f"SELECT * FROM {table} WHERE id = ? AND projet_id = ? AND household_id = ?",
            (child_id, projet_id, context.household_id()),
        ).fetchone()

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/jalons")
    def create_milestone(projet_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, projet_id) is None:
                return jsonify(error="Projet introuvable."), 404
            try:
                fields = _milestone_fields(db, data)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            if not fields["position"]:
                row = db.execute(
                    "SELECT COALESCE(MAX(position), 0) AS last FROM projets_jalons "
                    "WHERE projet_id = ? AND household_id = ?",
                    (projet_id, context.household_id()),
                ).fetchone()
                fields["position"] = int(row["last"] or 0) + 1
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO projets_jalons(household_id, projet_id, {', '.join(columns)}) "
                f"VALUES(?, ?, {', '.join('?' for _ in columns)})",
                (context.household_id(), projet_id, *fields.values()),
            )
            return jsonify({"id": cursor.lastrowid,
                            "project": _payload(db, _get(db, projet_id))}), 201

    @blueprint.put("/api/modules/projets/projects/<int:projet_id>/jalons/<int:child_id>")
    def update_milestone(projet_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "projets_jalons", projet_id, child_id)
            if current is None:
                return jsonify(error="Jalon introuvable."), 404
            if _is_locked(dict(current), _paid_total(
                    db, child_id, context.household_id())):
                return _locked_response()
            try:
                fields = _milestone_fields(db, data, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            paid = db.execute(
                "SELECT COALESCE(SUM(amount), 0) AS total FROM projets_paiements "
                "WHERE jalon_id = ? AND household_id = ?",
                (child_id, context.household_id()),
            ).fetchone()["total"]
            if fields["amount"] < _money(paid):
                return jsonify(
                    error="Le montant du devis ne peut pas passer sous "
                          "le montant déjà payé."), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE projets_jalons SET {assignments}, edited = 1, "
                "updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (*fields.values(), child_id, projet_id, context.household_id()),
            )
            # Devis ajusté au montant payé avec tâche « Fait » : les
            # conditions deviennent vraies, clôture automatique.
            closed_now = _refresh_closure(
                db, projet_id, child_id, context.household_id(), _actor())
            _audit(db, "modification", "jalon_projet", child_id,
                   fields.get("label", ""),
                   before={k: current[k] for k in fields if k in current.keys()},
                   after={**dict(fields), "projet_id": projet_id,
                          "closed": closed_now})
            return jsonify({"closed": closed_now,
                            "closed_label": CLOSED_LABEL if closed_now else "",
                            "project": _payload(db, _get(db, projet_id))})

    @blueprint.patch("/api/modules/projets/projects/<int:projet_id>/jalons/<int:child_id>")
    def patch_milestone(projet_id, child_id):
        data = request.get_json(silent=True) or {}
        if "state" not in data:
            return jsonify(error="Rien à modifier."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "projets_jalons", projet_id, child_id)
            if current is None:
                return jsonify(error="Jalon introuvable."), 404
            if _is_locked(dict(current), _paid_total(
                    db, child_id, context.household_id())):
                return _locked_response()
            try:
                fields = _milestone_fields(db, {"state": data["state"]}, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            db.execute(
                "UPDATE projets_jalons SET state = ?, edited = 1, "
                "updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (fields["state"], child_id, projet_id, context.household_id()),
            )
            # Tâche passée à « Fait » alors que le devis est déjà
            # payé en totalité : clôture définitive automatique.
            closed_now = _refresh_closure(
                db, projet_id, child_id, context.household_id(), _actor())
            return jsonify({"closed": closed_now,
                            "closed_label": CLOSED_LABEL if closed_now else "",
                            "project": _payload(db, _get(db, projet_id))})

    @blueprint.delete("/api/modules/projets/projects/<int:projet_id>/jalons/<int:child_id>")
    def delete_milestone(projet_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "projets_jalons", projet_id, child_id)
            if current is None:
                return jsonify(error="Jalon introuvable."), 404
            if _is_locked(dict(current), _paid_total(
                    db, child_id, context.household_id())):
                return _locked_response()
            payments = db.execute(
                "SELECT COUNT(*) AS total FROM projets_paiements "
                "WHERE jalon_id = ? AND household_id = ?",
                (child_id, context.household_id()),
            ).fetchone()["total"]
            if payments:
                return jsonify(
                    error="Retirez d'abord les paiements de ce jalon : "
                          "ils alimentent les dépenses réelles."), 409
            db.execute(
                "DELETE FROM projets_jalons_journal "
                "WHERE jalon_id = ? AND projet_id = ? AND household_id = ?",
                (child_id, projet_id, context.household_id()),
            )
            cursor = db.execute(
                "DELETE FROM projets_jalons "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (child_id, projet_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Jalon introuvable."), 404
            _audit(db, "suppression", "jalon_projet", child_id,
                   current["label"],
                   before={"label": current["label"],
                           "amount": current["amount"],
                           "state": current["state"],
                           "projet_id": projet_id})
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/financements")
    def create_financement(projet_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, projet_id) is None:
                return jsonify(error="Projet introuvable."), 404
            try:
                fields = _funding_fields(db, data)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO projets_financements(household_id, projet_id, {', '.join(columns)}) "
                f"VALUES(?, ?, {', '.join('?' for _ in columns)})",
                (context.household_id(), projet_id, *fields.values()),
            )
            return jsonify({"id": cursor.lastrowid,
                            "project": _payload(db, _get(db, projet_id))}), 201

    @blueprint.put("/api/modules/projets/projects/<int:projet_id>/financements/<int:child_id>")
    def update_financement(projet_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "projets_financements", projet_id, child_id)
            if current is None:
                return jsonify(error="Financement introuvable."), 404
            try:
                fields = _funding_fields(db, data, current)
            except (TypeError, ValueError) as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{column} = ?" for column in fields)
            db.execute(
                f"UPDATE projets_financements SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND projet_id = ? AND household_id = ?",
                (*fields.values(), child_id, projet_id, context.household_id()),
            )
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.delete("/api/modules/projets/projects/<int:projet_id>/financements/<int:child_id>")
    def delete_financement(projet_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM projets_financements "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (child_id, projet_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Financement introuvable."), 404
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    def _souvenir_fields(data, current=None):
        current = dict(current) if current is not None else {}

        def pick(key):
            return data[key] if key in data else current.get(key, "")

        label = context.clean_text(pick("label"), 200)
        reference = context.clean_text(pick("reference"), 1000)
        if not label and not reference:
            raise ValueError("Indiquez un libellé ou une référence de souvenir.")
        if "://" in reference and not reference.lower().startswith(("http://", "https://")):
            raise ValueError("Le lien souvenir doit commencer par http:// ou https://.")
        return {"label": label or reference, "reference": reference}

    @blueprint.post("/api/modules/projets/projects/<int:projet_id>/souvenirs")
    def create_souvenir(projet_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, projet_id) is None:
                return jsonify(error="Projet introuvable."), 404
            try:
                fields = _souvenir_fields(data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            cursor = db.execute(
                "INSERT INTO projets_souvenirs(household_id, projet_id, label, reference) "
                "VALUES(?, ?, ?, ?)",
                (context.household_id(), projet_id, fields["label"], fields["reference"]),
            )
            return jsonify({"id": cursor.lastrowid,
                            "project": _payload(db, _get(db, projet_id))}), 201

    @blueprint.put("/api/modules/projets/projects/<int:projet_id>/souvenirs/<int:child_id>")
    def update_souvenir(projet_id, child_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _child(db, "projets_souvenirs", projet_id, child_id)
            if current is None:
                return jsonify(error="Souvenir introuvable."), 404
            try:
                fields = _souvenir_fields(data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            db.execute(
                "UPDATE projets_souvenirs SET label = ?, reference = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND projet_id = ? AND household_id = ?",
                (fields["label"], fields["reference"], child_id, projet_id,
                 context.household_id()),
            )
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.delete("/api/modules/projets/projects/<int:projet_id>/souvenirs/<int:child_id>")
    def delete_souvenir(projet_id, child_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM projets_souvenirs "
                "WHERE id = ? AND projet_id = ? AND household_id = ?",
                (child_id, projet_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Souvenir introuvable."), 404
            return jsonify({"project": _payload(db, _get(db, projet_id))})

    @blueprint.get("/api/modules/projets/summary")
    def projets_summary():
        """Tuile tableau de bord : prochains jalons et retards."""
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return jsonify({"enabled": False, "next_milestones": [],
                                "overdue_count": 0, "current_count": 0})
            history = _sync_history(db)
            rows = db.execute(
                "SELECT * FROM projets_projets WHERE household_id = ? AND archived_at = ''",
                (context.household_id(),),
            ).fetchall()
            items = [_payload(db, row, history) for row in rows]
            if context.demo_mode():
                linked = {i["core_project_id"] for i in items if i["core_project_id"]}
                items.extend(
                    _virtual(item) for item in history["projects"]
                    if int(item["id"]) not in linked
                )
            active = [i for i in items if i["status"] in ("en_cours", "planifie", "en_pause")]
            next_milestones = []
            for item in active:
                for milestone in item["milestones"]:
                    if milestone["state"] != "fait" and milestone.get("due_date"):
                        next_milestones.append({
                            "project_id": item["id"],
                            "project_title": item["title"],
                            "label": milestone["label"],
                            "due_date": milestone["due_date"],
                            "member_label": milestone["member_label"],
                            "overdue": milestone["overdue"],
                        })
            next_milestones.sort(key=lambda m: (m["due_date"], m["project_title"]))
            return jsonify({
                "enabled": True,
                "current_count": len([i for i in items if i["period"] == "current"]),
                "upcoming_count": len([i for i in items if i["period"] == "upcoming"]),
                "overdue_count": sum(i["milestones_overdue"] for i in active),
                "at_risk_count": sum(1 for i in active if i["health"]["level"] == "red"),
                "next_milestones": next_milestones[:5],
            })

    return blueprint
