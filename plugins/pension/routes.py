"""Routes du plugin Pension intégré au shell.

Dossier par membre actif, guidance de recopie depuis mypension.be
(l'utilisateur se connecte lui-même avec itsme, l'app ne demande
jamais de code et ne se connecte à rien), encodage manuel complet,
piliers complémentaires, prédictif du foyer et avis préventifs.

Formules (indicatives, hypothèses modifiables par dossier) :
- somme nette encore à percevoir : net mensuel actuel projeté
  jusqu'à la date de départ, revalorisé chaque année de
  ``salary_growth_pct`` ;
- train de vie : dépenses mensuelles réelles du foyer (opérations,
  hors transferts), moyenne, minima (25e centile) et maxima
  (75e centile) ; cible manuelle possible ;
- pension à la date choisie : montant encodé, sinon interpolation
  linéaire entre première date et âge légal, indexée de
  ``pension_index_pct`` par an jusqu'au départ ;
- piliers : chaque pilier a UN mode de comptage explicite —
  rente mensuelle encodée comptée (capital seulement informatif),
  capital projeté étalé sur ``drawdown_years`` années compté
  (rente seulement informative), ou informatif seulement. Les
  deux lectures ne sont jamais additionnées ;
- impact foyer : autres entrées du foyer (moyenne des entrées
  moins le net du membre) + pension totale, comparées au train
  de vie ;
- trou éventuel : train de vie moyen moins pension totale ;
  capital indicatif pour le couvrir et épargne mensuelle pour
  l'atteindre d'ici la première date.
- explicabilité : chaque chiffre du prédictif porte son détail
  (formule, valeurs d'entrée, hypothèses, source et date), affiché
  au clic dans une tuile de détail, sans alourdir le tableau.
Aucun calcul officiel n'est reproduit : les montants de pension
viennent de mypension.be ou de la saisie manuelle.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template, request

MODULE_ID = "pension"
STATUSES = ["À compléter", "En suivi", "À jour"]
SITUATIONS = ["Travailleur salarié", "Indépendant", "Fonctionnaire",
              "Chômeur", "Maladie / invalidité", "Retraité / pensionné", "Autre"]
REGIMES = ["Salarié", "Indépendant", "Fonctionnaire", "Mixte", "Autre"]
SOURCES = ["Manuel", "MyPension recopié", "Mixte"]
PILIER_KINDS = ["Épargne pension", "Assurance groupe",
                "Assurance complémentaire", "Rente", "Épargne libre", "Autre"]
COUNTING_MODES = ["rente", "capital", "informatif"]
COUNTING_LABELS = {
    "rente": "Rente comptée, capital informatif",
    "capital": "Capital étalé compté, rente informative",
    "informatif": "Informatif seulement, rien compté",
}
MALUS_BONUS_STATES = ["", "Sans malus", "Malus", "Bonus", "À confirmer"]
DISCLAIMER = (
    "Estimations indicatives, en ordre de grandeur : GestiMénage ne "
    "reproduit pas le calcul officiel de la pension et ne promet "
    "aucun montant. Les chiffres de référence restent ceux de "
    "mypension.be et de votre organisme de pension ; les hypothèses "
    "(revalorisation, indexation, rendement) sont affichées et "
    "modifiables. Un avis, jamais une décision à votre place."
)
GUIDANCE_STEPS = [
    {"title": "Ouvrir le site officiel",
     "detail": "Ouvrez mypension.be dans votre navigateur. C'est le "
               "site officiel belge de la pension, commun aux "
               "salariés, indépendants et fonctionnaires."},
    {"title": "Vous connecter avec itsme",
     "detail": "Cliquez sur « Se connecter » et confirmez avec "
               "l'app itsme sur votre téléphone. GestiMénage ne "
               "demande jamais votre code itsme, ne le voit pas et "
               "ne se connecte à rien à votre place."},
    {"title": "Lire la première date possible",
     "detail": "Dans « Ma pension » / l'estimation, repérez la "
               "première date à laquelle vous pouvez partir et la "
               "date à l'âge légal. Recopiez aussi la mention "
               "malus/bonus affichée (par exemple « PAS DE MALUS ») "
               "et les conditions, par exemple 63 ans et 42 ans "
               "travaillés pour la pension anticipée."},
    {"title": "Lire le montant estimé",
     "detail": "Notez le montant mensuel estimé à la première "
               "date et celui à l'âge légal. Ce sont des "
               "estimations officielles, pas des garanties."},
    {"title": "Vérifier la carrière",
     "detail": "Parcourez « Ma carrière » : années prestées, "
               "périodes assimilées, éventuels trous. Notez les "
               "années comptabilisées, les années compatibles, les "
               "jours comptés et attendus par année, les périodes "
               "assimilées, temps partiel, maladie et chômage : ce "
               "sont eux qui influencent l'accès anticipé et le "
               "malus ou bonus."},
    {"title": "Reporter et dater",
     "detail": "Enregistrez le dossier avec la source « MyPension "
               "recopié » et la date du jour : GestiMénage vous "
               "rappellera de rafraîchir dans un an. Sans confiance "
               "dans le site, l'encodage manuel complet reste "
               "possible, champ par champ, malus, bonus et "
               "conditions compris."},
]


def _money(value):
    return round(float(value or 0), 2)


def _eur(value):
    return f"{float(value or 0):,.2f} €".replace(",", " ").replace(".", ",")


def _num(value, digits=2):
    text = f"{float(value or 0):,.{digits}f}".replace(",", " ").replace(".", ",")
    return text.rstrip("0").rstrip(",") if "," in text else text


def _explain(title, formula, rows, note=""):
    return {"title": title, "formula": formula,
            "rows": [{"label": label, "value": value} for label, value in rows],
            "note": note}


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


def _as_date(text):
    try:
        return datetime.strptime(str(text or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def months_between(start: date, end: date) -> int:
    """Mois entiers entre deux dates, jamais négatif."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    return max(0, months)


def salary_still_to_receive(net_monthly, months, growth_pct):
    """Somme nette projetée sur ``months`` mois, revalorisée par an."""
    total = 0.0
    for month in range(max(0, months)):
        total += net_monthly * (1 + growth_pct / 100.0) ** (month // 12)
    return _money(total)


def project_capital(capital, monthly_contribution, months, return_pct):
    """Capital projeté : rendement prudent + versements mensuels."""
    monthly_rate = (1 + return_pct / 100.0) ** (1 / 12.0) - 1
    value = float(capital or 0)
    for _ in range(max(0, months)):
        value = value * (1 + monthly_rate) + float(monthly_contribution or 0)
    return _money(value)


def monthly_saving_needed(target_capital, months, return_pct):
    """Épargne mensuelle pour atteindre un capital en ``months`` mois."""
    if target_capital <= 0 or months <= 0:
        return 0.0
    monthly_rate = (1 + return_pct / 100.0) ** (1 / 12.0) - 1
    if monthly_rate <= 0:
        return _money(target_capital / months)
    factor = ((1 + monthly_rate) ** months - 1) / monthly_rate
    return _money(target_capital / factor)


def percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = (len(ordered) - 1) * pct / 100.0
    low, high = math.floor(rank), math.ceil(rank)
    if low == high:
        return _money(ordered[int(rank)])
    return _money(ordered[low] + (ordered[high] - ordered[low]) * (rank - low))


def lifestyle(monthly_expenses, monthly_incomes, target=0, periods=None,
              window_months=24):
    """Train de vie du foyer depuis les opérations réelles.

    ``periods`` nomme les mois d'imputation retenus (AAAA-MM) pour
    que la tuile puisse dire exactement d'où vient le chiffre.
    """
    expenses = [float(v) for v in monthly_expenses if v is not None]
    incomes = [float(v) for v in monthly_incomes if v is not None]
    periods = [str(p) for p in (periods or [])]
    average_expense = _money(sum(expenses) / len(expenses)) if expenses else 0.0
    average_income = _money(sum(incomes) / len(incomes)) if incomes else 0.0
    target_monthly = _money(target) if target else average_expense
    months_with_expenses = sum(1 for v in expenses if v > 0)
    months_with_incomes = sum(1 for v in incomes if v > 0)
    period_label = (f"{periods[0]} → {periods[-1]}" if len(periods) > 1
                    else periods[0] if periods else "aucun mois avec opérations")
    rows = [
        ("Période retenue", f"{window_months} derniers mois, mois d'imputation "
                            f"des opérations ({period_label})"),
        ("Opérations prises en compte",
         "Entrées et dépenses réelles du foyer, transferts entre comptes exclus"),
        ("Mois observés", f"{len(expenses)} mois dans la fenêtre, dont "
                          f"{months_with_expenses} avec dépenses et "
                          f"{months_with_incomes} avec entrées"),
        ("Dépenses totales de la période", _eur(sum(expenses))),
        ("Train de vie moyen",
         f"{_eur(sum(expenses))} ÷ {len(expenses)} mois = {_eur(average_expense)}/mois"
         if expenses else "Aucune dépense observée"),
        ("Minima (25e centile des mois)", f"{_eur(percentile(expenses, 25))}/mois"),
        ("Maxima (75e centile des mois)", f"{_eur(percentile(expenses, 75))}/mois"),
        ("Entrées moyennes", f"{_eur(average_income)}/mois, soit "
                             f"{_eur(average_income * 12)}/an"),
        ("Dépenses moyennes annuelles", f"{_eur(average_expense * 12)}/an"),
        ("Cible retenue dans le prédictif",
         f"{_eur(target_monthly)}/mois"
         + (" (cible manuelle encodée dans le dossier, elle remplace la moyenne)"
            if target else " (la moyenne réelle, aucune cible manuelle encodée)")),
    ]
    return {
        "months_observed": len(expenses),
        "months_with_expenses": months_with_expenses,
        "months_with_incomes": months_with_incomes,
        "window_months": window_months,
        "period_start": periods[0] if periods else "",
        "period_end": periods[-1] if periods else "",
        "total_expenses": _money(sum(expenses)),
        "total_incomes": _money(sum(incomes)),
        "average_income_monthly": average_income,
        "average_expense_monthly": average_expense,
        "min_expense_monthly": percentile(expenses, 25),
        "max_expense_monthly": percentile(expenses, 75),
        "annual_income_average": _money(average_income * 12),
        "annual_expense_average": _money(average_expense * 12),
        "target_monthly": target_monthly,
        "target_is_manual": bool(target),
        "explanation": _explain(
            "Train de vie moyen — d'où vient ce chiffre ?",
            "Moyenne des dépenses mensuelles réelles du foyer sur la "
            "fenêtre retenue, transferts exclus ; minima et maxima "
            "sont les 25e et 75e centiles des mois observés.",
            rows,
            "Un mois sans opération encodée compte pour 0 dans la "
            "moyenne : un historique incomplet tire donc le train de "
            "vie vers le bas. La cible manuelle du dossier, si elle "
            "est encodée, remplace la moyenne dans le prédictif."),
    }

def pension_detail(dossier, target: date, today: date):
    """Chaîne de calcul complète de la pension à une date de départ.

    Montant encodé pour la date choisie s'il existe, sinon
    interpolation linéaire première date → âge légal, puis
    indexation annuelle jusqu'au départ.
    """
    first = _as_date(dossier.get("first_date"))
    legal = _as_date(dossier.get("legal_date"))
    chosen = _as_date(dossier.get("chosen_date"))
    amount_first = float(dossier.get("pension_monthly_first") or 0)
    amount_legal = float(dossier.get("pension_monthly_legal") or 0)
    amount_chosen = float(dossier.get("pension_monthly_chosen") or 0)
    detail = {"amount_first": _money(amount_first),
              "amount_legal": _money(amount_legal),
              "amount_chosen": _money(amount_chosen),
              "interpolation_ratio": None, "interpolation_span_months": None,
              "interpolation_done_months": None}
    if chosen and target == chosen and amount_chosen:
        base = amount_chosen
        detail["base_origin"] = "montant encodé pour la date choisie"
    elif first and legal and legal > first and amount_first and amount_legal:
        span = months_between(first, legal)
        done = months_between(first, target) if target > first else 0
        ratio = min(1.0, done / span) if span else 1.0
        base = amount_first + (amount_legal - amount_first) * ratio
        detail.update(base_origin="interpolation linéaire première date → âge légal",
                      interpolation_ratio=round(ratio, 4),
                      interpolation_span_months=span,
                      interpolation_done_months=min(done, span))
    elif legal and target >= legal and amount_legal:
        base = amount_legal
        detail["base_origin"] = "montant encodé à l'âge légal"
    else:
        base = amount_first or amount_legal
        detail["base_origin"] = ("montant encodé à la première date"
                                 if amount_first else
                                 "montant encodé à l'âge légal"
                                 if amount_legal else
                                 "aucun montant encodé (estimation officielle "
                                 "pas encore disponible ou non recopiée)")
    years = months_between(today, target) / 12.0
    index_pct = float(dossier.get("pension_index_pct") or 0)
    factor = (1 + index_pct / 100.0) ** years
    detail.update(base_monthly=_money(base), index_pct=index_pct,
                  index_years=round(years, 2), index_factor=round(factor, 4),
                  indexed_monthly=_money(base * factor))
    return detail


def pension_at(dossier, target: date, today: date):
    """Pension mensuelle estimée à une date de départ, indexée."""
    return pension_detail(dossier, target, today)["indexed_monthly"]

def counting_mode(pilier):
    """Mode explicite, avec le défaut prudent des anciens piliers."""
    mode = str(pilier.get("counting_mode") or "").strip()
    if mode in COUNTING_MODES:
        return mode
    if float(pilier.get("monthly_income") or 0) > 0:
        return "rente"
    if float(pilier.get("capital") or 0) > 0 or float(
            pilier.get("monthly_contribution") or 0) > 0:
        return "capital"
    return "informatif"


def pilier_projection(dossier, pilier, months):
    """Les deux lectures d'un pilier, une seule comptée."""
    mode = counting_mode(pilier)
    capital_projected = project_capital(
        pilier.get("capital"), pilier.get("monthly_contribution"), months,
        dossier.get("savings_return_pct") or 0)
    drawdown_months = max(12, int(dossier.get("drawdown_years") or 25) * 12)
    capital_monthly = _money(capital_projected / drawdown_months)
    annuity = _money(pilier.get("monthly_income") or 0)
    counted = annuity if mode == "rente" else capital_monthly if mode == "capital" else 0.0
    informative = capital_monthly if mode == "rente" else annuity if mode == "capital" else _money(capital_monthly + annuity)
    capital_now = _money(pilier.get("capital") or 0)
    contribution = _money(pilier.get("monthly_contribution") or 0)
    contributions_total = _money(contribution * max(0, months))
    return {
        "id": pilier.get("id"), "label": pilier.get("label") or pilier.get("kind") or "Pilier",
        "kind": pilier.get("kind") or "", "counting_mode": mode,
        "counting_label": COUNTING_LABELS[mode],
        "capital_now": capital_now,
        "monthly_contribution": contribution,
        "contributions_total": contributions_total,
        "growth_amount": _money(capital_projected - capital_now - contributions_total),
        "projection_months": max(0, months),
        "return_pct": float(dossier.get("savings_return_pct") or 0),
        "drawdown_years": max(5, int(dossier.get("drawdown_years") or 25)),
        "notes": pilier.get("notes") or "",
        "capital_projected": capital_projected,
        "capital_monthly_indicative": capital_monthly,
        "annuity_monthly": annuity,
        "counted_monthly": _money(counted),
        "informative_monthly": _money(informative),
        "official_equivalent_monthly": _money(
            pilier.get("official_equivalent_monthly") or 0),
    }


def malus_bonus_for(dossier, label):
    suffix = {"Première date": "first", "Date choisie": "chosen",
              "Âge légal": "legal"}.get(label, "")
    if not suffix:
        return {"state": "", "pct": 0.0, "monthly": 0.0, "applied_monthly": 0.0}
    state = str(dossier.get(f"malus_bonus_{suffix}") or "")
    pct = round(float(dossier.get(f"malus_bonus_{suffix}_pct") or 0), 2)
    monthly = _money(dossier.get(f"malus_bonus_{suffix}_monthly") or 0)
    return {"state": state, "pct": pct, "monthly": monthly,
            "applied_monthly": monthly if dossier.get("malus_bonus_apply") else 0.0}


def conditions_summary(dossier, today):
    """Progression carrière/conditions, sans calcul officiel."""
    counted = float(dossier.get("career_counted_years") or dossier.get("career_years") or 0)
    required = float(dossier.get("early_required_years") or 0)
    compatible = float(dossier.get("career_compatible_years") or 0)
    days_counted = float(dossier.get("career_days_counted") or 0)
    days_per_year = float(dossier.get("career_days_expected_per_year") or 0)
    first = _as_date(dossier.get("first_date"))
    years_to_first = round(months_between(today, first) / 12.0, 1) if first else 0.0
    projected = round(counted + years_to_first, 1) if first else counted
    remaining = _money(max(0.0, required - counted)) if required else 0.0
    progress = round(min(100.0, 100 * counted / required), 1) if required else None
    if not required:
        status, label = "unknown", "Conditions à encoder"
    elif counted >= required:
        status, label = "met", "Condition de carrière remplie"
    elif first and projected >= required:
        status, label = "on_track", "En cours, trajectoire suffisante"
    else:
        status, label = "at_risk", "Condition à risque"
    expected_days = _money(days_per_year * (compatible or counted)) if days_per_year else 0.0
    days_progress = round(min(100.0, 100 * days_counted / expected_days), 1) if expected_days else None
    return {
        "early_min_age": float(dossier.get("early_min_age") or 0),
        "required_years": required, "counted_years": counted,
        "compatible_years": compatible, "remaining_years": remaining,
        "progress_pct": progress, "projected_years_at_first": projected,
        "years_to_first": years_to_first, "status": status, "status_label": label,
        "days_counted": days_counted, "days_expected_per_year": days_per_year,
        "days_expected_total": expected_days, "days_progress_pct": days_progress,
        "assimilated_years": float(dossier.get("assimilated_years") or 0),
        "part_time_years": float(dossier.get("part_time_years") or 0),
        "sickness_years": float(dossier.get("sickness_years") or 0),
        "unemployment_years": float(dossier.get("unemployment_years") or 0),
        "note": dossier.get("conditions_note") or "",
        "malus_bonus": {
            "first": malus_bonus_for(dossier, "Première date"),
            "chosen": malus_bonus_for(dossier, "Date choisie"),
            "legal": malus_bonus_for(dossier, "Âge légal"),
            "apply_to_forecast": bool(dossier.get("malus_bonus_apply")),
        },
    }


def _source_rows(dossier):
    return [("Source des chiffres", dossier.get("source") or "Manuel"),
            ("Données officielles mises à jour le",
             dossier.get("official_updated_at") or "non daté")]


def _pension_explanation(dossier, label, target, detail, malus_bonus, pension):
    rows = [
        ("Montant encodé à la première date", f"{_eur(detail['amount_first'])}/mois"),
        ("Montant encodé à l'âge légal", f"{_eur(detail['amount_legal'])}/mois"),
    ]
    if detail["amount_chosen"]:
        rows.append(("Montant encodé à la date choisie",
                     f"{_eur(detail['amount_chosen'])}/mois"))
    rows.append(("Base retenue pour ce départ",
                 f"{_eur(detail['base_monthly'])}/mois ({detail['base_origin']})"))
    if detail["interpolation_ratio"] is not None:
        rows.append(("Interpolation",
                     f"{detail['interpolation_done_months']} mois écoulés sur "
                     f"{detail['interpolation_span_months']} entre première date "
                     f"et âge légal, soit {_num(detail['interpolation_ratio'] * 100, 1)} % "
                     f"du chemin : {_eur(detail['amount_first'])} + "
                     f"({_eur(detail['amount_legal'])} − {_eur(detail['amount_first'])}) "
                     f"× {_num(detail['interpolation_ratio'], 4)}"))
    rows.append(("Indexation jusqu'au départ",
                 f"{_eur(detail['base_monthly'])} × (1 + {_num(detail['index_pct'])} %) "
                 f"puissance {_num(detail['index_years'])} ans "
                 f"(facteur {_num(detail['index_factor'], 4)}) "
                 f"= {_eur(detail['indexed_monthly'])}/mois"))
    state = malus_bonus.get("state") or "non encodé"
    applied = bool(dossier.get("malus_bonus_apply"))
    rows.append(("Malus / bonus à cette date",
                 f"{state}"
                 + (f", {_num(malus_bonus['pct'])} % encodé" if malus_bonus.get("pct") else "")
                 + (f", {_eur(malus_bonus['monthly'])}/mois encodé" if malus_bonus.get("monthly") else "")
                 + (" — appliqué au prédictif sur votre choix explicite"
                    if applied and (malus_bonus.get("pct") or malus_bonus.get("monthly"))
                    else " — affiché seulement, non réappliqué pour éviter un double comptage")))
    if applied and (malus_bonus.get("applied_monthly") or malus_bonus.get("pct_impact_monthly")):
        rows.append(("Impact malus/bonus appliqué",
                     f"{_eur(malus_bonus.get('applied_monthly') or 0)} + "
                     f"{_eur(malus_bonus.get('pct_impact_monthly') or 0)} (part en %)"))
    rows.append(("Pension retenue dans le tableau", f"{_eur(pension)}/mois"))
    rows += _source_rows(dossier)
    return _explain(
        f"Pension / mois — départ {label.lower()} ({target.isoformat()})",
        "Base encodée (ou interpolée entre première date et âge "
        "légal), indexée chaque année jusqu'au départ, malus/bonus "
        "seulement s'il est appliqué sur choix explicite.",
        rows,
        "L'indexation est une hypothèse modifiable du dossier : elle "
        "projette le montant encodé en euros du départ, ce n'est pas "
        "un calcul officiel. Si le site officiel ne donne pas encore "
        "d'estimation, la base vaut 0 et ce chiffre reste à compléter.")


def _piliers_explanation(dossier, label, target, projections, counted,
                         informative, official, gap, capital_projected):
    rows = []
    for proj in projections:
        rows.append((
            f"{proj['label']} ({proj['kind'] or 'pilier'})",
            f"capital actuel {_eur(proj['capital_now'])}"
            + (f" + versements {_eur(proj['monthly_contribution'])}/mois × "
               f"{proj['projection_months']} mois = {_eur(proj['contributions_total'])}"
               if proj["monthly_contribution"] else " + aucun versement encodé")
            + f", rendement prudent {_num(proj['return_pct'])} %/an pendant "
              f"{proj['projection_months']} mois (intérêts composés mensuels, "
              f"gain projeté {_eur(proj['growth_amount'])})"
            + f" → capital projeté au départ {_eur(proj['capital_projected'])}"))
        rows.append((
            f"  ↳ lecture retenue : {proj['counting_label']}",
            f"compté {_eur(proj['counted_monthly'])}/mois · informatif non compté "
            f"{_eur(proj['informative_monthly'])}/mois (rente encodée "
            f"{_eur(proj['annuity_monthly'])}/mois ; capital projeté étalé sur "
            f"{proj['drawdown_years']} ans = {_eur(proj['capital_projected'])} ÷ "
            f"{proj['drawdown_years'] * 12} mois = "
            f"{_eur(proj['capital_monthly_indicative'])}/mois)"
            + (f" · équivalent officiel de ce pilier "
               f"{_eur(proj['official_equivalent_monthly'])}/mois"
               if proj["official_equivalent_monthly"] else "")))
    if not projections:
        rows.append(("Piliers encodés", "aucun pilier complémentaire dans le dossier"))
    rows.append(("Capital projeté total (tous piliers)",
                 f"{_eur(capital_projected)} — somme des capitaux projetés "
                 "ci-dessus, chaque pilier projeté séparément"))
    rows.append(("Total compté dans le tableau",
                 f"{_eur(counted)}/mois — une seule lecture par pilier, "
                 "jamais rente + capital étalé du même plan"))
    rows.append(("Informatif non compté", f"{_eur(informative)}/mois"))
    if official:
        rows.append(("Équivalent officiel encodé",
                     f"{_eur(official)}/mois · écart avec le total compté : "
                     f"{'+' if gap >= 0 else ''}{_eur(gap)}/mois"))
    rows += _source_rows(dossier)
    return _explain(
        f"Piliers / mois — départ {label.lower()} ({target.isoformat()})",
        "Chaque pilier (assurance groupe, épargne pension, rente, "
        "épargne libre) est projeté jusqu'au départ, puis lu d'une "
        "seule façon : rente encodée comptée ou capital projeté "
        "étalé compté, l'autre lecture reste informative.",
        rows,
        "Le capital projeté vient du capital actuel encodé, des "
        "versements mensuels encodés et du rendement prudent "
        "modifiable du dossier. Sans versement encodé pour un plan "
        "actif, la projection reste sous l'estimation de l'organisme.")


def scenario(dossier, piliers, life, label, target, today, other_income):
    if target is None:
        return None
    months = months_between(today, target)
    net = float(dossier.get("current_net_monthly") or 0)
    detail = pension_detail(dossier, target, today)
    pension_base = detail["indexed_monthly"]
    malus_bonus = malus_bonus_for(dossier, label)
    # L'impact % n'est appliqué que si le gestionnaire l'a demandé
    # explicitement, pour ne pas le compter deux fois quand le
    # montant officiel encodé le reflète déjà.
    pct_impact = _money(pension_base * malus_bonus["pct"] / 100.0) if dossier.get("malus_bonus_apply") else 0.0
    malus_bonus = {**malus_bonus, "pct_impact_monthly": pct_impact}
    pension = _money(max(0.0, pension_base + malus_bonus["applied_monthly"] + pct_impact))
    projections = [pilier_projection(dossier, p, months) for p in piliers]
    capital_projected = _money(sum(p["capital_projected"] for p in projections))
    capital_monthly = _money(sum(
        p["counted_monthly"] for p in projections if p["counting_mode"] == "capital"))
    annuity = _money(sum(
        p["counted_monthly"] for p in projections if p["counting_mode"] == "rente"))
    piliers_counted = _money(capital_monthly + annuity)
    piliers_informative = _money(sum(p["informative_monthly"] for p in projections))
    official_equivalent = _money(dossier.get("official_equivalent_monthly") or 0)
    total_monthly = _money(pension + piliers_counted)
    household_after = _money(other_income + total_monthly)
    target_lifestyle = life["target_monthly"]
    explanations = {
        "pension": _pension_explanation(dossier, label, target, detail,
                                        malus_bonus, pension),
        "piliers": _piliers_explanation(
            dossier, label, target, projections, piliers_counted,
            piliers_informative, official_equivalent,
            _money(piliers_counted - official_equivalent) if official_equivalent else 0,
            capital_projected),
        "total": _explain(
            f"Total / mois — départ {label.lower()}",
            "Pension mensuelle + piliers comptés, rien d'autre.",
            [("Pension", f"{_eur(pension)}/mois"),
             ("Piliers comptés", f"{_eur(piliers_counted)}/mois"),
             ("Total", f"{_eur(pension)} + {_eur(piliers_counted)} "
                       f"= {_eur(total_monthly)}/mois")],
            "Les autres entrées du foyer ne sont pas dans ce total : "
            "elles apparaissent dans « Foyer après »."),
        "replacement": _explain(
            f"Taux de remplacement — départ {label.lower()}",
            "Total pension + piliers comptés, rapporté au net mensuel "
            "actuel du membre.",
            [("Total pension + piliers", f"{_eur(total_monthly)}/mois"),
             ("Net mensuel actuel", f"{_eur(net)}/mois"
              + (" (fiche membre, primes lissées)" if dossier.get("net_from_member")
                 else " (encodé dans le dossier)")),
             ("Taux", f"{_eur(total_monthly)} ÷ {_eur(net)} = "
                      f"{_num(100 * total_monthly / net, 1)} %"
                      if net else "net actuel non encodé, taux non calculable"),
             ("Perte de revenu mensuelle",
              f"{_eur(net)} − {_eur(total_monthly)} = {_eur(net - total_monthly)}/mois"
              if net else "—")],
            "Hors autres entrées du foyer et hors pension légale si "
            "son estimation n'est pas encore encodée."),
        "household": _explain(
            f"Foyer après — départ {label.lower()}",
            "Autres entrées moyennes du foyer + total pension et "
            "piliers comptés du membre.",
            [("Entrées moyennes du foyer",
              f"{_eur(life['average_income_monthly'])}/mois "
              f"({life['months_observed']} mois observés, transferts exclus)"),
             ("Moins le net actuel du membre", f"− {_eur(net)}/mois"),
             ("Autres entrées retenues", f"{_eur(other_income)}/mois"),
             ("Plus pension + piliers comptés", f"+ {_eur(total_monthly)}/mois"),
             ("Foyer après", f"{_eur(other_income)} + {_eur(total_monthly)} "
                             f"= {_eur(household_after)}/mois")],
            "Les autres entrées sont supposées continuer au même "
            "rythme moyen : si le conjoint part aussi à la pension, "
            "créez son dossier pour comparer."),
        "balance": _explain(
            f"Écart vs train de vie — départ {label.lower()}",
            "Foyer après moins la cible de train de vie retenue.",
            [("Foyer après", f"{_eur(household_after)}/mois"),
             ("Cible de train de vie",
              f"{_eur(target_lifestyle)}/mois"
              + (" (cible manuelle du dossier)" if life["target_is_manual"]
                 else f" (moyenne réelle, {life['months_observed']} mois observés)")),
             ("Écart", f"{_eur(household_after)} − {_eur(target_lifestyle)} "
                       f"= {'+' if household_after - target_lifestyle >= 0 else ''}"
                       f"{_eur(household_after - target_lifestyle)}/mois"),
             ("Minima / maxima du train de vie",
              f"{_eur(life['min_expense_monthly'])} / "
              f"{_eur(life['max_expense_monthly'])} par mois "
              "(25e et 75e centiles)")],
            "Positif : le foyer couvre la cible en ordre de grandeur. "
            "Négatif : trou mensuel à couvrir par un pilier, une "
            "épargne ou un départ plus tardif."),
        "salary": _explain(
            f"Net encore à percevoir — départ {label.lower()}",
            "Net mensuel actuel projeté mois par mois jusqu'au "
            "départ, revalorisé chaque année.",
            [("Net mensuel actuel", f"{_eur(net)}/mois"),
             ("Mois jusqu'au départ", f"{months} mois ({_num(months / 12.0, 1)} ans)"),
             ("Revalorisation hypothèse",
              f"+{_num(dossier.get('salary_growth_pct') or 0)} %/an, "
              "appliquée par palier de 12 mois"),
             ("Somme projetée",
              _eur(salary_still_to_receive(net, months,
                                           dossier.get("salary_growth_pct") or 0)))],
            "Ordre de grandeur avant pension, hors primes "
            "exceptionnelles et changements de carrière."),
    }
    return {
        "label": label,
        "date": target.isoformat(),
        "months_to_go": months,
        "years_to_go": round(months / 12.0, 1),
        "salary_still_to_receive": salary_still_to_receive(
            net, months, dossier.get("salary_growth_pct") or 0),
        "pension_monthly": pension,
        "pension_monthly_before_malus_bonus": pension_base,
        "malus_bonus": malus_bonus,
        "capital_projected": capital_projected,
        "capital_monthly": capital_monthly,
        "annuity_monthly": annuity,
        "piliers_counted_monthly": piliers_counted,
        "piliers_informative_monthly": piliers_informative,
        "piliers_detail": projections,
        "official_equivalent_monthly": official_equivalent,
        "official_equivalent_gap": _money(piliers_counted - official_equivalent) if official_equivalent else None,
        "total_monthly": total_monthly,
        "replacement_rate": round(100 * total_monthly / net, 1) if net else None,
        "income_loss_monthly": _money(net - total_monthly) if net else None,
        "household_income_after": household_after,
        "household_balance_vs_lifestyle": _money(household_after - target_lifestyle),
        "gap_vs_lifestyle": _money(target_lifestyle - total_monthly - other_income),
        "covers_min": household_after >= life["min_expense_monthly"] if life["min_expense_monthly"] else None,
        "covers_average": household_after >= life["average_expense_monthly"] if life["average_expense_monthly"] else None,
        "covers_max": household_after >= life["max_expense_monthly"] if life["max_expense_monthly"] else None,
        "explanations": explanations,
    }


def advice(dossier, piliers, life, scenarios, today):
    """Avis préventifs chiffrés en ordre de grandeur, jamais promis."""
    items = []
    first = next((s for s in scenarios if s and s["label"] == "Première date"), None)
    legal = next((s for s in scenarios if s and s["label"] == "Âge légal"), None)
    reference = first or legal
    has_pilier = any(
        (p.get("capital") or 0) > 0 or (p.get("monthly_contribution") or 0) > 0
        or (p.get("monthly_income") or 0) > 0 for p in piliers)
    if not dossier.get("first_date") or not (
            dossier.get("pension_monthly_first") or dossier.get("pension_monthly_legal")):
        items.append({
            "title": "Données de pension à compléter",
            "detail": "Première date ou montant estimé manquant : suivez "
                      "la guidance MyPension ci-dessous, ou encodez "
                      "manuellement ce que vous connaissez déjà.",
            "estimate": None, "kind": "info"})
    if reference and reference["gap_vs_lifestyle"] > 0:
        gap = reference["gap_vs_lifestyle"]
        capital_needed = _money(gap * 12 * 20)
        saving = monthly_saving_needed(
            capital_needed, reference["months_to_go"],
            dossier.get("savings_return_pct") or 0)
        if not has_pilier:
            items.append({
                "title": "Trou de revenu sans pilier complémentaire",
                "detail": f"À la {reference['label'].lower()}, le foyer "
                          f"serait environ {gap:,.0f} €/mois sous son "
                          "train de vie moyen, sans épargne pension ni "
                          "assurance complémentaire encodée. Un pilier "
                          "du type épargne pension ou assurance "
                          "complémentaire est la piste classique pour "
                          "couvrir ce trou, en tout ou partie."
                          .replace(",", " "),
                "estimate": capital_needed, "kind": "warning",
                "estimate_label": "Capital indicatif pour couvrir le trou",
                "monthly_saving": saving})
        else:
            items.append({
                "title": "Piliers présents, trou restant à surveiller",
                "detail": f"Vos piliers projetés apportent environ "
                          f"{reference['piliers_counted_monthly']:,.0f} €/mois "
                          f"indicatifs ; il resterait environ {gap:,.0f} €/mois "
                          "sous le train de vie moyen. Renforcer un "
                          "pilier ou décaler la date sont les deux "
                          "leviers, chiffres à l'appui ci-dessus."
                          .replace(",", " "),
                "estimate": capital_needed, "kind": "warning",
                "estimate_label": "Capital indicatif pour couvrir le trou",
                "monthly_saving": saving})
    elif reference and has_pilier:
        items.append({
            "title": "Choix de date renforcé par les piliers",
            "detail": f"À la {reference['label'].lower()}, pension et "
                      f"piliers couvrent le train de vie moyen du foyer "
                      f"({reference['total_monthly']:,.0f} €/mois indicatifs, "
                      f"taux de remplacement {reference['replacement_rate']} %)."
                      .replace(",", " "),
            "estimate": None, "kind": "good"})
    elif reference:
        items.append({
            "title": "Train de vie couvert à cette date",
            "detail": "La pension estimée et les autres entrées du "
                      "foyer couvrent le train de vie moyen encodé. "
                      "Un pilier complémentaire reste une marge de "
                      "sécurité, pas une obligation.",
            "estimate": None, "kind": "good"})
    if first and legal and legal["total_monthly"] > first["total_monthly"]:
        items.append({
            "title": "Attendre rapporte, en ordre de grandeur",
            "detail": f"Entre la première date et l'âge légal, le "
                      f"revenu mensuel indicatif passerait de "
                      f"{first['total_monthly']:,.0f} € à "
                      f"{legal['total_monthly']:,.0f} €, et la somme nette "
                      f"encore à percevoir d'ici l'âge légal est de "
                      f"{legal['salary_still_to_receive']:,.0f} €."
                      .replace(",", " "),
            "estimate": _money(legal["total_monthly"] - first["total_monthly"]),
            "estimate_label": "Gain mensuel indicatif en attendant",
            "kind": "info"})

    conditions = conditions_summary(dossier, today)
    if conditions["status"] == "at_risk":
        items.append({
            "title": "Condition de carrière à risque",
            "detail": f"{conditions['counted_years']:g} année(s) comptabilisée(s) "
                      f"pour {conditions['required_years']:g} requise(s) : même en "
                      f"continuant jusqu'à la première date, la projection "
                      f"atteint environ {conditions['projected_years_at_first']:g} "
                      "année(s). Vérifiez années compatibles, jours attendus et "
                      "périodes assimilées sur le site officiel ; cela peut "
                      "influencer l'accès anticipé et le malus ou bonus.",
            "estimate": None, "kind": "warning"})
    first_mb = conditions["malus_bonus"]["first"]
    legal_mb = conditions["malus_bonus"]["legal"]
    if first_mb["state"] == "Malus" and legal_mb["state"] != "Malus":
        avoidable = abs(first_mb["monthly"]) or None
        items.append({
            "title": "Malus évitable en attendant, à vérifier",
            "detail": "Un malus est encodé à la première date mais pas à "
                      "l'âge légal. Comparer les deux dates ci-dessus montre "
                      "l'ordre de grandeur ; la règle officielle reste celle "
                      "de mypension.be.",
            "estimate": avoidable, "kind": "warning",
            "estimate_label": "Malus mensuel encodé à la première date"})
    if legal_mb["state"] == "Bonus" or conditions["malus_bonus"]["chosen"]["state"] == "Bonus":
        items.append({
            "title": "Bonus possible selon vos données encodées",
            "detail": "Un bonus est encodé à la date choisie ou à l'âge "
                      "légal. Il n'est appliqué au prédictif que si vous avez "
                      "coché son application explicite, pour éviter de le "
                      "compter deux fois.",
            "estimate": None, "kind": "good"})
    updated = _as_date(dossier.get("official_updated_at"))
    if dossier.get("source") != "Manuel" and (
            updated is None or months_between(updated, today) >= 12):
        items.append({
            "title": "Rafraîchir les données officielles",
            "detail": "Les chiffres MyPension datent de plus d'un an "
                      "(ou ne sont pas datés) : une relecture annuelle "
                      "sur mypension.be garde l'estimation fiable.",
            "estimate": None, "kind": "info"})
    return items


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "pension", __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/pension/static",
    )

    def _guard(db):
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="L'option Pension n'est pas activée pour ce foyer. "
                  "Activez-la dans Paramètres > Plugins.",
            module_disabled=True,
        ), 403

    def _context_data(db):
        try:
            return context.list_pension_context(db) or {}
        except Exception:
            return {}

    def _get(db, dossier_id):
        return db.execute(
            "SELECT * FROM pension_dossiers WHERE id = ? AND household_id = ?",
            (dossier_id, context.household_id()),
        ).fetchone()

    def _piliers(db, dossier_id):
        return [dict(r) for r in db.execute(
            "SELECT * FROM pension_piliers WHERE dossier_id = ? "
            "AND household_id = ? ORDER BY id",
            (dossier_id, context.household_id()),
        ).fetchall()]

    def _payload(db, row, ctx):
        item = dict(row)
        item["archived"] = bool(item.get("archived_at"))
        member = next((m for m in ctx.get("members", [])
                       if item.get("member_id") and int(m["id"]) == int(item["member_id"])),
                      None)
        if not item["current_net_monthly"] and member:
            item["current_net_monthly"] = _money(member.get("net_monthly") or 0)
            item["net_from_member"] = True
        else:
            item["net_from_member"] = False
        if member:
            item["member_birth_date"] = member.get("birth_date") or ""
            item["member_social_status"] = member.get("social_status") or ""
        piliers = _piliers(db, item["id"])
        life = lifestyle(ctx.get("monthly_expenses", []),
                         ctx.get("monthly_incomes", []),
                         item.get("lifestyle_target_monthly") or 0,
                         ctx.get("monthly_periods", []),
                         ctx.get("lifestyle_window_months") or 24)
        other_income = _money(max(
            0.0, life["average_income_monthly"] - item["current_net_monthly"]))
        today = date.today()
        scenarios = [
            scenario(item, piliers, life, "Première date",
                     _as_date(item.get("first_date")), today, other_income),
            scenario(item, piliers, life, "Date choisie",
                     _as_date(item.get("chosen_date")), today, other_income),
            scenario(item, piliers, life, "Âge légal",
                     _as_date(item.get("legal_date")), today, other_income),
        ]
        scenarios = [s for s in scenarios if s]
        for pilier in piliers:
            pilier["counting_mode"] = counting_mode(pilier)
            pilier["counting_label"] = COUNTING_LABELS[pilier["counting_mode"]]
        item["piliers"] = piliers
        item["conditions"] = conditions_summary(item, date.today())
        item["piliers_capital"] = _money(sum(p["capital"] for p in piliers))
        item["piliers_contribution"] = _money(
            sum(p["monthly_contribution"] for p in piliers))
        item["piliers_annuity"] = _money(sum(p["monthly_income"] for p in piliers))
        item["lifestyle"] = life
        item["other_household_income"] = other_income
        item["scenarios"] = scenarios
        item["advice"] = advice(item, piliers, life, scenarios, today)
        updated = _as_date(item.get("official_updated_at"))
        item["refresh_due"] = bool(
            item.get("source") != "Manuel"
            and (updated is None or months_between(updated, today) >= 12))
        return item

    def _all(db):
        ctx = _context_data(db)
        rows = db.execute(
            "SELECT * FROM pension_dossiers WHERE household_id = ? "
            "ORDER BY archived_at, member_name, id",
            (context.household_id(),),
        ).fetchall()
        return [_payload(db, row, ctx) for row in rows], ctx

    def _summary(dossiers, ctx):
        current = [d for d in dossiers if not d["archived"]]
        next_first = sorted(
            (d["first_date"], d["member_name"]) for d in current if d["first_date"])
        return {
            "dossiers": len(current),
            "refresh_due": sum(1 for d in current if d["refresh_due"]),
            "next_first_date": next_first[0][0] if next_first else "",
            "next_first_member": next_first[0][1] if next_first else "",
            "loans": ctx.get("loans", []),
            "accounts_total": _money(sum(
                float(a.get("balance") or 0) for a in ctx.get("accounts", []))),
            "lifestyle": lifestyle(ctx.get("monthly_expenses", []),
                                   ctx.get("monthly_incomes", []), 0,
                                   ctx.get("monthly_periods", []),
                                   ctx.get("lifestyle_window_months") or 24),
        }

    def _fields(db, data, current=None):
        current = dict(current) if current is not None else {}
        pick = lambda key, default="": data[key] if key in data else current.get(key, default)

        def amount(key, maximum=10_000_000.0):
            try:
                value = _money(float(str(pick(key, 0) or 0).replace(",", ".")))
            except ValueError:
                raise ValueError("Un montant n'est pas valide.")
            if value < 0 or value > maximum:
                raise ValueError("Un montant est hors limites.")
            return value

        def signed_amount(key, maximum=100_000.0):
            try:
                value = _money(float(str(pick(key, 0) or 0).replace(",", ".")))
            except ValueError:
                raise ValueError("Un montant n'est pas valide.")
            if value < -maximum or value > maximum:
                raise ValueError("Un montant est hors limites.")
            return value

        def number(key, maximum=100.0):
            try:
                value = round(float(str(pick(key, 0) or 0).replace(",", ".")), 2)
            except ValueError:
                raise ValueError("Un nombre n'est pas valide.")
            if value < 0 or value > maximum:
                raise ValueError("Un nombre est hors limites.")
            return value

        def signed_pct(key):
            try:
                value = round(float(str(pick(key, 0) or 0).replace(",", ".")), 2)
            except ValueError:
                raise ValueError("Un pourcentage n'est pas valide.")
            if value < -100 or value > 100:
                raise ValueError("Un pourcentage malus/bonus doit rester entre -100 et 100.")
            return value

        def pct(key, default):
            try:
                value = round(float(str(pick(key, default)).replace(",", ".")), 2)
            except ValueError:
                raise ValueError("Une hypothèse en % n'est pas valide.")
            if value < -5 or value > 20:
                raise ValueError("Une hypothèse en % doit rester entre -5 et 20.")
            return value

        member_id = pick("member_id")
        member_name = context.clean_text(pick("member_name"), 120)
        ctx = _context_data(db)
        if member_id not in (None, "", 0, "0"):
            try:
                member_id = int(member_id)
            except (TypeError, ValueError):
                raise ValueError("Choisissez un membre valide.")
            member = next((m for m in ctx.get("members", [])
                           if int(m["id"]) == member_id), None)
            if member is None:
                raise ValueError("Ce membre est introuvable.")
            member_name = member.get("name") or member_name
        else:
            member_id = None
        if not member_name:
            raise ValueError("Choisissez le membre du dossier pension.")
        status = context.clean_text(pick("status", "À compléter"), 30) or "À compléter"
        if status not in STATUSES:
            raise ValueError("Choisissez un statut valide.")
        situation = context.clean_text(pick("social_situation"), 40)
        if situation and situation not in SITUATIONS:
            raise ValueError("Choisissez une situation sociale valide.")
        regime = context.clean_text(pick("regime"), 30)
        if regime and regime not in REGIMES:
            raise ValueError("Choisissez un régime de pension valide.")
        source = context.clean_text(pick("source", "Manuel"), 30) or "Manuel"
        if source not in SOURCES:
            raise ValueError("Choisissez une source valide.")
        first = _parse_date(pick("first_date"), "La première date possible")
        legal = _parse_date(pick("legal_date"), "La date à l'âge légal")
        chosen = _parse_date(pick("chosen_date"), "La date choisie")
        malus_states = {}
        for suffix in ("first", "chosen", "legal"):
            state = context.clean_text(pick(f"malus_bonus_{suffix}"), 30)
            if state not in MALUS_BONUS_STATES:
                raise ValueError("Choisissez une mention malus/bonus valide.")
            malus_states[suffix] = state
        if first and legal and legal < first:
            raise ValueError("L'âge légal ne peut pas précéder la première date possible.")
        try:
            legal_age = round(float(str(pick("legal_age", 0) or 0).replace(",", ".")), 1)
            career_years = round(float(str(pick("career_years", 0) or 0).replace(",", ".")), 1)
            drawdown = int(pick("drawdown_years", 25) or 25)
        except ValueError:
            raise ValueError("Un nombre n'est pas valide.")
        if legal_age and not 50 <= legal_age <= 80:
            raise ValueError("L'âge légal doit être entre 50 et 80 ans.")
        if not 5 <= drawdown <= 50:
            raise ValueError("L'étalement du capital doit être entre 5 et 50 ans.")
        return {
            "member_id": member_id, "member_name": member_name,
            "status": status, "social_situation": situation, "regime": regime,
            "career_years": max(0.0, career_years),
            "career_note": context.clean_text(pick("career_note"), 1000),
            "legal_age": legal_age, "first_date": first, "legal_date": legal,
            "chosen_date": chosen,
            "pension_monthly_first": amount("pension_monthly_first", 100_000),
            "pension_monthly_legal": amount("pension_monthly_legal", 100_000),
            "pension_monthly_chosen": amount("pension_monthly_chosen", 100_000),
            "current_net_monthly": amount("current_net_monthly", 1_000_000),
            "source": source,
            "official_updated_at": _parse_date(
                pick("official_updated_at"), "La date de mise à jour officielle"),
            "salary_growth_pct": pct("salary_growth_pct", 1),
            "pension_index_pct": pct("pension_index_pct", 1),
            "savings_return_pct": pct("savings_return_pct", 2),
            "lifestyle_target_monthly": amount("lifestyle_target_monthly", 1_000_000),
            "drawdown_years": drawdown,
            "official_equivalent_monthly": amount("official_equivalent_monthly", 1_000_000),
            "malus_bonus_first": malus_states["first"],
            "malus_bonus_first_pct": signed_pct("malus_bonus_first_pct"),
            "malus_bonus_first_monthly": signed_amount("malus_bonus_first_monthly"),
            "malus_bonus_chosen": malus_states["chosen"],
            "malus_bonus_chosen_pct": signed_pct("malus_bonus_chosen_pct"),
            "malus_bonus_chosen_monthly": signed_amount("malus_bonus_chosen_monthly"),
            "malus_bonus_legal": malus_states["legal"],
            "malus_bonus_legal_pct": signed_pct("malus_bonus_legal_pct"),
            "malus_bonus_legal_monthly": signed_amount("malus_bonus_legal_monthly"),
            "malus_bonus_apply": 1 if pick("malus_bonus_apply") in (1, True, "1", "true", "on") else 0,
            "early_min_age": number("early_min_age", 80),
            "early_required_years": number("early_required_years", 60),
            "career_counted_years": number("career_counted_years", 70),
            "career_compatible_years": number("career_compatible_years", 70),
            "career_days_counted": number("career_days_counted", 100_000),
            "career_days_expected_per_year": number("career_days_expected_per_year", 400),
            "assimilated_years": number("assimilated_years", 70),
            "part_time_years": number("part_time_years", 70),
            "sickness_years": number("sickness_years", 70),
            "unemployment_years": number("unemployment_years", 70),
            "conditions_note": context.clean_text(pick("conditions_note"), 1500),
            "notes": context.clean_text(pick("notes"), 2000),
        }

    @blueprint.get("/api/modules/pension/view")
    def pension_fragment():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template("pension/fragment.html", demo_mode=context.demo_mode())

    @blueprint.get("/pension")
    def pension_page():
        return redirect("/#module/pension", code=302)

    @blueprint.get("/pension/<int:dossier_id>")
    def pension_detail_page(dossier_id):
        return redirect(f"/#module/pension/dossier/{dossier_id}", code=302)

    @blueprint.get("/api/modules/pension")
    @blueprint.get("/api/modules/pension/dossiers")
    def list_dossiers():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            dossiers, ctx = _all(db)
            return jsonify({
                "dossiers": [d for d in dossiers if not d["archived"]],
                "archived_dossiers": [d for d in dossiers if d["archived"]],
                "summary": _summary(dossiers, ctx),
                "members": ctx.get("members", []),
                "loans": ctx.get("loans", []),
                "accounts": ctx.get("accounts", []),
                "statuses": STATUSES, "situations": SITUATIONS,
                "regimes": REGIMES, "sources": SOURCES,
                "pilier_kinds": PILIER_KINDS, "counting_modes": COUNTING_MODES,
                "counting_labels": COUNTING_LABELS, "malus_bonus_states": MALUS_BONUS_STATES,
                "guidance": GUIDANCE_STEPS,
                "disclaimer": DISCLAIMER,
            })

    @blueprint.post("/api/modules/pension/dossiers")
    def create_dossier():
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            try:
                fields = _fields(db, data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO pension_dossiers(household_id, {', '.join(columns)}) "
                f"VALUES(?, {', '.join('?' for _ in columns)})",
                (context.household_id(), *fields.values()),
            )
            dossiers, _ = _all(db)
            created = next(d for d in dossiers if d["id"] == cursor.lastrowid)
            return jsonify({"dossier": created}), 201

    @blueprint.get("/api/modules/pension/dossiers/<int:dossier_id>")
    def dossier_detail(dossier_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, dossier_id) is None:
                return jsonify(error="Dossier pension introuvable."), 404
            dossiers, ctx = _all(db)
            dossier = next(d for d in dossiers if d["id"] == dossier_id)
            return jsonify({
                "dossier": dossier, "members": ctx.get("members", []),
                "loans": ctx.get("loans", []), "accounts": ctx.get("accounts", []),
                "statuses": STATUSES, "situations": SITUATIONS,
                "regimes": REGIMES, "sources": SOURCES,
                "pilier_kinds": PILIER_KINDS, "counting_modes": COUNTING_MODES,
                "counting_labels": COUNTING_LABELS, "malus_bonus_states": MALUS_BONUS_STATES, "guidance": GUIDANCE_STEPS,
                "disclaimer": DISCLAIMER,
            })

    @blueprint.put("/api/modules/pension/dossiers/<int:dossier_id>")
    def update_dossier(dossier_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get(db, dossier_id)
            if current is None:
                return jsonify(error="Dossier pension introuvable."), 404
            try:
                fields = _fields(db, data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{c} = ?" for c in fields)
            db.execute(
                f"UPDATE pension_dossiers SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND household_id = ?",
                (*fields.values(), dossier_id, context.household_id()),
            )
            dossiers, _ = _all(db)
            return jsonify({"dossier": next(
                d for d in dossiers if d["id"] == dossier_id)})

    @blueprint.patch("/api/modules/pension/dossiers/<int:dossier_id>")
    def patch_dossier(dossier_id):
        data = request.get_json(silent=True) or {}
        allowed = {k: data[k] for k in ("status", "archived") if k in data}
        if not allowed:
            return jsonify(error="Rien à modifier."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get(db, dossier_id)
            if current is None:
                return jsonify(error="Dossier pension introuvable."), 404
            status = current["status"]
            if "status" in allowed:
                status = context.clean_text(allowed["status"], 30)
                if status not in STATUSES:
                    return jsonify(error="Choisissez un statut valide."), 400
            archived_at = str(current["archived_at"] or "")
            if "archived" in allowed:
                archived_at = (
                    archived_at or datetime.now().isoformat(timespec="seconds")
                    if allowed["archived"] in (1, True, "1", "true", "on") else "")
            db.execute(
                "UPDATE pension_dossiers SET status = ?, archived_at = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND household_id = ?",
                (status, archived_at, dossier_id, context.household_id()),
            )
            dossiers, _ = _all(db)
            return jsonify({"dossier": next(
                d for d in dossiers if d["id"] == dossier_id)})

    @blueprint.delete("/api/modules/pension/dossiers/<int:dossier_id>")
    def delete_dossier(dossier_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, dossier_id) is None:
                return jsonify(error="Dossier pension introuvable."), 404
            db.execute(
                "DELETE FROM pension_piliers WHERE dossier_id = ? AND household_id = ?",
                (dossier_id, context.household_id()),
            )
            db.execute(
                "DELETE FROM pension_dossiers WHERE id = ? AND household_id = ?",
                (dossier_id, context.household_id()),
            )
            return jsonify({"deleted": True})

    def _pilier_fields(data, current=None):
        current = dict(current) if current is not None else {}
        pick = lambda key, default="": data[key] if key in data else current.get(key, default)
        kind = context.clean_text(pick("kind", "Épargne pension"), 40) or "Épargne pension"
        if kind not in PILIER_KINDS:
            raise ValueError("Choisissez un type de pilier valide.")

        def amount(key):
            try:
                value = _money(float(str(pick(key, 0) or 0).replace(",", ".")))
            except ValueError:
                raise ValueError("Un montant n'est pas valide.")
            if value < 0:
                raise ValueError("Un montant ne peut pas être négatif.")
            return value

        mode = context.clean_text(pick("counting_mode"), 30)
        if mode and mode not in COUNTING_MODES:
            raise ValueError("Choisissez un mode de comptage valide.")
        values = {
            "capital": amount("capital"),
            "monthly_contribution": amount("monthly_contribution"),
            "monthly_income": amount("monthly_income"),
        }
        if not mode:
            mode = counting_mode(values)
        return {
            "kind": kind,
            "label": context.clean_text(pick("label"), 160) or kind,
            **values,
            "counting_mode": mode,
            "official_equivalent_monthly": amount("official_equivalent_monthly"),
            "start_date": _parse_date(pick("start_date"), "La date de début"),
            "end_date": _parse_date(pick("end_date"), "La date de fin"),
            "notes": context.clean_text(pick("notes"), 1000),
        }

    @blueprint.post("/api/modules/pension/dossiers/<int:dossier_id>/piliers")
    def create_pilier(dossier_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get(db, dossier_id) is None:
                return jsonify(error="Dossier pension introuvable."), 404
            try:
                fields = _pilier_fields(data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO pension_piliers(household_id, dossier_id, {', '.join(columns)}) "
                f"VALUES(?, ?, {', '.join('?' for _ in columns)})",
                (context.household_id(), dossier_id, *fields.values()),
            )
            return jsonify({"id": cursor.lastrowid}), 201

    @blueprint.put("/api/modules/pension/dossiers/<int:dossier_id>/piliers/<int:pilier_id>")
    def update_pilier(dossier_id, pilier_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = db.execute(
                "SELECT * FROM pension_piliers WHERE id = ? AND dossier_id = ? "
                "AND household_id = ?",
                (pilier_id, dossier_id, context.household_id()),
            ).fetchone()
            if current is None:
                return jsonify(error="Pilier introuvable."), 404
            try:
                fields = _pilier_fields(data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{c} = ?" for c in fields)
            db.execute(
                f"UPDATE pension_piliers SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (*fields.values(), pilier_id),
            )
            return jsonify({"ok": True})

    @blueprint.delete("/api/modules/pension/dossiers/<int:dossier_id>/piliers/<int:pilier_id>")
    def delete_pilier(dossier_id, pilier_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM pension_piliers WHERE id = ? AND dossier_id = ? "
                "AND household_id = ?",
                (pilier_id, dossier_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Pilier introuvable."), 404
            return jsonify({"deleted": True})

    @blueprint.get("/api/modules/pension/summary")
    def pension_summary():
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return jsonify({"enabled": False})
            dossiers, ctx = _all(db)
            summary = _summary(dossiers, ctx)
            return jsonify({"enabled": True, "summary": summary, **summary})

    return blueprint
