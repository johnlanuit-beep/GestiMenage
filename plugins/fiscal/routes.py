"""Routes du plugin Fiscal intégré au shell.

Dossier par année d'imposition, général pour tout ménage belge :
revenus par membre et par type selon les situations du foyer,
réductions, checklist de préparation, import du document officiel
avec chiffres toujours à valider, comparaison, avis indicatifs et
estimateur. Aucune écriture directe dans les tables du cœur ; les
opérations rattachées ne sont jamais comptées deux fois.

Limite honnête de l'import : aucune bibliothèque PDF n'est en
production. L'extraction lit le texte quand le PDF l'expose en clair
(flux compressés décompressés, chaînes Tj/TJ) et propose les
montants trouvés près de mots-clés connus. Un PDF scanné ou chiffré
ne donne rien : c'est dit, et la saisie manuelle reste la voie sûre.
"""

from __future__ import annotations

import json
import re
import zlib
from datetime import date, datetime
from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template, request

MODULE_ID = "fiscal"
STATUSES = ["À préparer", "Déposée", "Avertissement reçu", "Clôturée"]
SITUATIONS = ["Salarié", "Indépendant", "Pensionné", "Revenus locatifs", "Autres revenus"]
INCOME_KINDS = ["Salarié", "Indépendant", "Pension", "Locatif", "Mobilier", "Autre"]
REDUCTION_KINDS = [
    "Épargne-pension", "Dons", "Titres-services", "Frais de garde",
    "Emprunt logement", "Travaux économie d'énergie", "Assurance-vie",
    "Frais professionnels réels", "Autre",
]
CHECKLIST_STATUSES = ["Reçu", "Manquant", "Sans objet"]
LINK_TABLES = (
    "fiscal_depenses", "sante_depenses", "protection_depenses",
    "vacances_depenses", "loisirs_depenses", "projets_depenses",
)
DISCLAIMER = (
    "Avis indicatifs, en ordre de grandeur : ce n'est pas un avis "
    "fiscal officiel et aucune économie n'est promise. Les barèmes, "
    "plafonds et conditions changent selon l'année et la situation ; "
    "un comptable reste la référence pour décider."
)

# Barème indicatif par tranches (ordre de grandeur belge récent),
# uniquement pour l'estimateur et le taux marginal affiché.
BRACKETS = [(0, 25), (15200, 40), (26830, 45), (46440, 50)]


def _money(value):
    return round(float(value or 0), 2)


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


def marginal_rate(taxable):
    rate = BRACKETS[0][1]
    for threshold, bracket_rate in BRACKETS:
        if taxable >= threshold:
            rate = bracket_rate
    return rate


def _amount_from_text(text):
    """Montant belge « 1.234,56 » ou « 1234.56 » vers float, ou None."""
    cleaned = str(text or "").replace("\u202f", "").replace(" ", "").strip()
    cleaned = cleaned.replace("€", "").replace("EUR", "")
    if not cleaned:
        return None
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


def extract_pdf_text(data: bytes) -> str:
    """Texte d'un PDF, au mieux, avec la seule bibliothèque standard.

    Décompresse les flux FlateDecode et collecte les chaînes des
    opérateurs Tj/TJ. Retourne '' si rien n'est lisible (scan, PDF
    chiffré, polices sans table de correspondance…) : l'appelant le
    dit clairement plutôt que d'inventer des chiffres.
    """
    chunks = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        raw = match.group(1)
        try:
            raw = zlib.decompress(raw)
        except Exception:
            pass
        for string in re.findall(rb"\((?:\\.|[^()\\])*\)\s*(?:Tj|TJ|'|\")", raw):
            inner = string[1:string.rfind(b")")]
            inner = inner.replace(b"\\(", b"(").replace(b"\\)", b")").replace(b"\\\\", b"\\")
            for encoding in ("utf-8", "latin-1"):
                try:
                    chunks.append(inner.decode(encoding))
                    break
                except UnicodeDecodeError:
                    continue
        for array in re.findall(rb"\[(.*?)\]\s*TJ", raw, re.S):
            parts = re.findall(rb"\((?:\\.|[^()\\])*\)", array)
            text = b"".join(p[1:-1] for p in parts)
            try:
                chunks.append(text.decode("utf-8"))
            except UnicodeDecodeError:
                chunks.append(text.decode("latin-1", "ignore"))
    if not chunks:
        # PDF texte brut ou document texte déposé tel quel.
        try:
            plain = data.decode("utf-8")
        except UnicodeDecodeError:
            plain = data.decode("latin-1", "ignore")
        if plain.count("\x00") < 5:
            chunks.append(plain)
    return "\n".join(chunks)


IMPORT_FIELDS = [
    ("taxable_income", "Revenu imposable",
     [r"revenu[s]?\s+(?:net\s+)?imposable", r"base\s+imposable"]),
    ("tax_before_reductions", "Impôt avant réductions",
     [r"imp[ôo]t\s+(?:de\s+base|avant\s+r[ée]ductions|calcul[ée])"]),
    ("reductions_total", "Réductions d'impôt",
     [r"r[ée]ductions?\s+d['’]imp[ôo]t", r"total\s+des\s+r[ée]ductions"]),
    ("tax_total", "Impôt total",
     [r"imp[ôo]t\s+(?:total|d[ûu])\b", r"solde\s+de\s+l['’]imp[ôo]t"]),
    ("withholding", "Précompte professionnel",
     [r"pr[ée]compte\s+professionnel"]),
    ("advance_payments", "Versements anticipés",
     [r"versements?\s+anticip[ée]s?"]),
    ("refund", "À rembourser", [r"[àa]\s+rembourser", r"remboursement"]),
    ("to_pay", "À payer", [r"[àa]\s+payer", r"montant\s+d[ûu]"]),
]


def parse_official_text(text):
    """Propose les montants trouvés près des mots-clés ; dit le reste."""
    proposal, found, missing = {}, [], []
    flat = re.sub(r"\s+", " ", text or "")
    amount_re = r"(-?\d{1,3}(?:[.\u202f ]\d{3})*(?:,\d{2})|-?\d+(?:[.,]\d{2})?)\s*(?:€|EUR)?"
    for key, label, patterns in IMPORT_FIELDS:
        value = None
        for pattern in patterns:
            match = re.search(pattern + r"[^0-9-]{0,60}" + amount_re, flat, re.I)
            if match:
                value = _amount_from_text(match.group(1))
                if value is not None:
                    break
        if value is None:
            missing.append(label)
        else:
            proposal[key] = abs(value)
            found.append(label)
    if "refund" in proposal or "to_pay" in proposal:
        proposal["result_amount"] = _money(
            proposal.pop("refund", 0) - proposal.pop("to_pay", 0))
        found.append("Résultat (remboursement positif, à payer négatif)")
    year_match = re.search(r"exercice\s+d['’]imposition\s+(\d{4})", flat, re.I)
    if year_match:
        proposal["tax_year"] = int(year_match.group(1))
        proposal["income_year"] = proposal["tax_year"] - 1
    return proposal, found, missing


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "fiscal", __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/fiscal/static",
    )

    def _guard(db):
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="L'option Fiscal n'est pas activée pour ce foyer. "
                  "Activez-la dans Paramètres > Plugins.",
            module_disabled=True,
        ), 403

    def _members(db):
        try:
            return context.list_members(db) or []
        except Exception:
            return []

    def _accounts(db):
        try:
            return context.list_accounts(db) or []
        except Exception:
            return []

    def _get_year(db, year_id):
        return db.execute(
            "SELECT * FROM fiscal_annees WHERE id = ? AND household_id = ?",
            (year_id, context.household_id()),
        ).fetchone()

    def _children(db, table, year_id):
        return [dict(r) for r in db.execute(
            f"SELECT * FROM {table} WHERE annee_id = ? AND household_id = ? ORDER BY id",
            (year_id, context.household_id()),
        ).fetchall()]

    def _advice(year, incomes, reductions, checklist):
        """Avis indicatifs chiffrés en ordre de grandeur, jamais promis."""
        advice = []
        taxable = year["taxable_income"] or sum(i["taxable_amount"] for i in incomes)
        rate = marginal_rate(taxable) if taxable else 40
        by_kind = {}
        for item in reductions:
            by_kind.setdefault(item["kind"], []).append(item)
        situations = year["situations"]
        spent = lambda kind: sum(i["amount_spent"] for i in by_kind.get(kind, []))

        def add(title, detail, estimate=None):
            advice.append({"title": title, "detail": detail,
                           "estimate": _money(estimate) if estimate else None})

        if taxable > 0 and spent("Épargne-pension") <= 0:
            add("Épargne-pension non utilisée",
                "Aucun versement d'épargne-pension encodé : la réduction "
                "vaut, selon le régime choisi, de l'ordre de 25 à 30 % du "
                "versement, plafonds annuels à vérifier.",
                min(1020, taxable) * 0.30)
        elif 0 < spent("Épargne-pension") < 900:
            add("Épargne-pension sous le plafond usuel",
                "Le versement encodé semble inférieur au plafond donnant "
                "la réduction maximale ; compléter avant le 31 décembre "
                "peut augmenter la réduction, plafonds à vérifier.",
                (1020 - spent("Épargne-pension")) * 0.30)
        if spent("Dons") < 40:
            add("Dons déductibles",
                "Les dons à des associations agréées ouvrent une réduction "
                "de l'ordre de 45 % dès le seuil annuel minimal, attestations "
                "à conserver.", 100 * 0.45)
        if spent("Titres-services") <= 0:
            add("Titres-services",
                "Aucun titre-service encodé : aide ménagère, repassage ou "
                "courses via titres-services ouvrent une réduction régionale, "
                "plafonds et taux selon la Région.", None)
        if year["children_dependent"] > 0 and spent("Frais de garde") <= 0:
            add("Frais de garde d'enfants",
                "Des enfants à charge sont déclarés mais aucun frais de "
                "garde n'est encodé : crèche, garderie et stages ouvrent "
                "une réduction sur attestation.", None)
        if "Indépendant" in situations and year["advance_payments"] <= 0:
            add("Versements anticipés (indépendant)",
                "Aucun versement anticipé encodé alors qu'une activité "
                "indépendante est déclarée : ils évitent la majoration "
                "pour absence de versements, échéances trimestrielles.", None)
        if year["result_amount"] > 1500:
            add("Remboursement important",
                "Un remboursement élevé revient chaque année : ajuster le "
                "précompte ou les versements anticipés rend l'argent au "
                "ménage plus tôt dans l'année.", year["result_amount"])
        if year["result_amount"] < -1500:
            add("Solde à payer important",
                "Le solde à payer est conséquent : des versements "
                "anticipés ou une provision mensuelle lissent la charge "
                "et peuvent éviter une majoration.", abs(year["result_amount"]))
        if year["joint_declaration"] and len({i["member_name"] for i in incomes if i["member_name"]}) > 1:
            add("Répartition entre conjoints",
                "Déclaration commune avec plusieurs revenus : vérifier "
                "quotient conjugal et répartition des réductions entre "
                "conjoints, l'ordre d'imputation change le résultat.", None)
        if spent("Frais professionnels réels") <= 0 and (
                "Salarié" in situations or "Indépendant" in situations):
            add("Frais réels contre forfait",
                "Aucun frais professionnel réel encodé : comparer forfait "
                "légal et frais réels justifiés, surtout avec de longs "
                "déplacements domicile-travail.", None)
        missing = [c for c in checklist if c["status"] == "Manquant"]
        if missing:
            add("Documents encore manquants",
                f"{len(missing)} document(s) de la checklist sont encore "
                "manquants pour préparer la déclaration.", None)
        return advice

    def _year_payload(db, row, previous=None):
        item = dict(row)
        try:
            item["situations"] = json.loads(item.get("situations") or "[]")
        except Exception:
            item["situations"] = []
        item["tax_year"] = item["income_year"] + 1
        item["joint_declaration"] = bool(item["joint_declaration"])
        item["forced_balance"] = bool(item["forced_balance"])
        item["import_validated"] = bool(item["import_validated"])
        item["archived"] = bool(item.get("archived_at"))
        incomes = _children(db, "fiscal_revenus", item["id"])
        reductions = _children(db, "fiscal_reductions", item["id"])
        checklist = _children(db, "fiscal_checklist", item["id"])
        item["incomes_total"] = _money(sum(i["taxable_amount"] for i in incomes))
        if not item["taxable_income"] and item["incomes_total"]:
            item["taxable_income"] = item["incomes_total"]
        if not item["reductions_total"] and reductions:
            item["reductions_total"] = _money(
                sum(r["reduction_amount"] for r in reductions))
        if item["forced_balance"]:
            item["display_result"] = item["result_amount"]
            item["balance_badge"] = "Équilibré, indicatif"
        else:
            item["display_result"] = item["result_amount"]
            item["balance_badge"] = ""
        item["average_rate"] = (
            round(100 * item["tax_total"] / item["taxable_income"], 1)
            if item["taxable_income"] and item["tax_total"] else None)
        item["marginal_rate"] = marginal_rate(item["taxable_income"]) if item["taxable_income"] else None
        spent = db.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(ABS(t.amount)), 0) AS amount "
            "FROM fiscal_depenses d JOIN transactions t ON t.id = d.transaction_id "
            "WHERE d.annee_id = ? AND d.household_id = ?",
            (item["id"], context.household_id()),
        ).fetchone()
        item["expenses_count"] = int(spent["total"] or 0)
        item["expenses_total"] = _money(spent["amount"])
        item["checklist_total"] = len(checklist)
        item["checklist_done"] = len(
            [c for c in checklist if c["status"] in ("Reçu", "Sans objet")])
        item["checklist_missing"] = len(
            [c for c in checklist if c["status"] == "Manquant"])
        if previous is not None:
            def delta(key):
                return _money(item[key] - previous[key])
            item["comparison"] = {
                "previous_income_year": previous["income_year"],
                "taxable_income_delta": delta("taxable_income"),
                "tax_total_delta": delta("tax_total"),
                "result_delta": delta("result_amount"),
                "average_rate_delta": (
                    round(item["average_rate"] - previous["average_rate"], 1)
                    if item["average_rate"] is not None
                    and previous["average_rate"] is not None else None),
                "explanation": _explain(item, previous),
            }
        item["advice"] = _advice(item, incomes, reductions, checklist)
        return item

    def _explain(item, previous):
        parts = []
        income_delta = item["taxable_income"] - previous["taxable_income"]
        tax_delta = item["tax_total"] - previous["tax_total"]
        if income_delta:
            parts.append(
                f"Revenu imposable {'en hausse' if income_delta > 0 else 'en baisse'} "
                f"de {abs(income_delta):,.0f} €".replace(",", " "))
        if tax_delta:
            parts.append(
                f"impôt {'en hausse' if tax_delta > 0 else 'en baisse'} "
                f"de {abs(tax_delta):,.0f} €".replace(",", " "))
        if item["average_rate"] is not None and previous["average_rate"] is not None:
            rate_delta = item["average_rate"] - previous["average_rate"]
            if rate_delta:
                parts.append(
                    f"taux moyen {'+' if rate_delta > 0 else ''}{rate_delta:.1f} point")
        return " ; ".join(parts) + "." if parts else "Année comparable à la précédente."

    def _all_years(db):
        rows = db.execute(
            "SELECT * FROM fiscal_annees WHERE household_id = ? "
            "ORDER BY income_year DESC, id DESC", (context.household_id(),),
        ).fetchall()
        payloads = [_year_payload(db, row) for row in rows]
        by_year = {p["income_year"]: p for p in payloads if not p["archived"]}
        for payload in payloads:
            previous = by_year.get(payload["income_year"] - 1)
            if previous is not None and not payload["archived"]:
                payload["comparison"] = {
                    "previous_income_year": previous["income_year"],
                    "taxable_income_delta": _money(
                        payload["taxable_income"] - previous["taxable_income"]),
                    "tax_total_delta": _money(payload["tax_total"] - previous["tax_total"]),
                    "result_delta": _money(
                        payload["result_amount"] - previous["result_amount"]),
                    "average_rate_delta": (
                        round(payload["average_rate"] - previous["average_rate"], 1)
                        if payload["average_rate"] is not None
                        and previous["average_rate"] is not None else None),
                    "explanation": _explain(payload, previous),
                }
        return payloads

    def _summary(years):
        current = [y for y in years if not y["archived"]]
        latest = current[0] if current else None
        deadlines = []
        for year in current:
            for key, label in (("filing_deadline", "Dépôt déclaration"),
                               ("payment_deadline", "Paiement solde"),
                               ("refund_date", "Remboursement attendu")):
                if year.get(key):
                    deadlines.append({"id": year["id"], "income_year": year["income_year"],
                                      "label": label, "date": year[key]})
        deadlines.sort(key=lambda d: d["date"])
        upcoming = [d for d in deadlines if d["date"] >= date.today().isoformat()]
        return {
            "years": len(current),
            "latest_income_year": latest["income_year"] if latest else None,
            "latest_status": latest["status"] if latest else "",
            "latest_result": latest["result_amount"] if latest else 0,
            "latest_average_rate": latest["average_rate"] if latest else None,
            "checklist_missing": sum(y["checklist_missing"] for y in current),
            "next_deadlines": upcoming[:5],
            "evolution": [
                {"income_year": y["income_year"], "taxable_income": y["taxable_income"],
                 "tax_total": y["tax_total"], "result_amount": y["result_amount"],
                 "average_rate": y["average_rate"]}
                for y in sorted(current, key=lambda y: y["income_year"])
            ],
        }

    def _default_checklist(situations, children):
        items = [
            ("Carte d'identité et accès Tax-on-web / MyMinfin", "Accès"),
            ("Avertissement-extrait de rôle de l'année précédente", "Document officiel"),
            ("Attestations épargne-pension / assurance-vie", "Réductions"),
            ("Attestations de dons", "Réductions"),
            ("Attestations titres-services", "Réductions"),
        ]
        if "Salarié" in situations:
            items.append(("Fiche de rémunération 281.10 de l'employeur", "Revenus"))
        if "Indépendant" in situations:
            items += [("Revenus et frais professionnels de l'activité", "Revenus"),
                      ("Preuves des versements anticipés", "Paiements"),
                      ("Attestations cotisations sociales", "Réductions")]
        if "Pensionné" in situations:
            items.append(("Fiche de pension 281.11", "Revenus"))
        if "Revenus locatifs" in situations:
            items += [("Revenu cadastral et loyers perçus", "Revenus"),
                      ("Intérêts d'emprunt du bien loué", "Réductions")]
        if children:
            items.append(("Attestations frais de garde des enfants", "Réductions"))
        items.append(("Attestations emprunt logement (capital et intérêts)", "Réductions"))
        return items

    def _year_fields(data, current=None):
        current = dict(current) if current is not None else {}
        pick = lambda key, default="": data[key] if key in data else current.get(key, default)
        try:
            income_year = int(pick("income_year"))
        except (TypeError, ValueError):
            raise ValueError("Indiquez l'année des revenus (ex. 2025).")
        if not 1950 <= income_year <= 2200:
            raise ValueError("Indiquez une année des revenus valide.")
        status = context.clean_text(pick("status", "À préparer"), 30) or "À préparer"
        if status not in STATUSES:
            raise ValueError("Choisissez un statut valide.")
        situations = pick("situations", [])
        if isinstance(situations, str):
            try:
                situations = json.loads(situations)
            except Exception:
                situations = [s.strip() for s in situations.split(",") if s.strip()]
        situations = [s for s in (situations or []) if s in SITUATIONS]

        def amount(key):
            try:
                return _money(float(str(pick(key, 0) or 0).replace(",", ".")))
            except ValueError:
                raise ValueError("Un montant n'est pas valide.")

        def integer(key):
            try:
                return max(0, int(pick(key, 0) or 0))
            except (TypeError, ValueError):
                raise ValueError("Un nombre n'est pas valide.")

        def boolean(key):
            return 1 if pick(key, 0) in (1, True, "1", "true", "on") else 0

        reference = context.clean_text(pick("document_reference"), 1000)
        if re.match(r"^[a-z][a-z0-9+.-]*:", reference, re.I) and not reference.lower().startswith(("http://", "https://")):
            raise ValueError("Le lien document doit commencer par http:// ou https://.")
        return {
            "income_year": income_year, "status": status,
            "situations": json.dumps(situations, ensure_ascii=False),
            "joint_declaration": boolean("joint_declaration"),
            "children_dependent": integer("children_dependent"),
            "taxable_income": amount("taxable_income"),
            "tax_before_reductions": amount("tax_before_reductions"),
            "reductions_total": amount("reductions_total"),
            "tax_total": amount("tax_total"),
            "withholding": amount("withholding"),
            "advance_payments": amount("advance_payments"),
            "other_credits": amount("other_credits"),
            "result_amount": amount("result_amount"),
            "filing_deadline": _parse_date(pick("filing_deadline"), "L'échéance de dépôt"),
            "filing_date": _parse_date(pick("filing_date"), "La date de dépôt"),
            "payment_deadline": _parse_date(pick("payment_deadline"), "L'échéance de paiement"),
            "refund_date": _parse_date(pick("refund_date"), "La date de remboursement"),
            "account_label": context.clean_text(pick("account_label"), 160),
            "forced_balance": boolean("forced_balance"),
            "document_name": context.clean_text(pick("document_name"), 240),
            "document_reference": reference,
            "import_validated": boolean("import_validated"),
            "notes": context.clean_text(pick("notes"), 2000),
        }

    def _linked_transaction_ids(db):
        ids = set()
        for table in LINK_TABLES:
            try:
                ids.update(row["transaction_id"] for row in db.execute(
                    f"SELECT transaction_id FROM {table}").fetchall())
            except Exception:
                pass
        return ids

    @blueprint.get("/api/modules/fiscal/view")
    def fiscal_fragment():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template("fiscal/fragment.html", demo_mode=context.demo_mode())

    @blueprint.get("/fiscal")
    def fiscal_page():
        return redirect("/#module/fiscal", code=302)

    @blueprint.get("/fiscal/<int:year_id>")
    def fiscal_detail_page(year_id):
        return redirect(f"/#module/fiscal/year/{year_id}", code=302)

    @blueprint.get("/api/modules/fiscal")
    @blueprint.get("/api/modules/fiscal/years")
    def list_years():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            years = _all_years(db)
            return jsonify({
                "years": [y for y in years if not y["archived"]],
                "archived_years": [y for y in years if y["archived"]],
                "summary": _summary(years),
                "members": _members(db), "accounts": _accounts(db),
                "statuses": STATUSES, "situations": SITUATIONS,
                "income_kinds": INCOME_KINDS, "reduction_kinds": REDUCTION_KINDS,
                "checklist_statuses": CHECKLIST_STATUSES,
                "disclaimer": DISCLAIMER,
            })

    @blueprint.post("/api/modules/fiscal/years")
    def create_year():
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            try:
                fields = _year_fields(data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            exists = db.execute(
                "SELECT id FROM fiscal_annees WHERE household_id = ? AND income_year = ?",
                (context.household_id(), fields["income_year"]),
            ).fetchone()
            if exists:
                return jsonify(
                    error=f"Un dossier existe déjà pour les revenus {fields['income_year']}."
                ), 409
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO fiscal_annees(household_id, {', '.join(columns)}) "
                f"VALUES(?, {', '.join('?' for _ in columns)})",
                (context.household_id(), *fields.values()),
            )
            situations = json.loads(fields["situations"])
            for label, category in _default_checklist(
                    situations, fields["children_dependent"]):
                db.execute(
                    "INSERT INTO fiscal_checklist(household_id, annee_id, label, category) "
                    "VALUES(?, ?, ?, ?)",
                    (context.household_id(), cursor.lastrowid, label, category),
                )
            return jsonify({"year": _year_payload(db, _get_year(db, cursor.lastrowid))}), 201

    @blueprint.get("/api/modules/fiscal/years/<int:year_id>")
    def year_detail(year_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            row = _get_year(db, year_id)
            if row is None:
                return jsonify(error="Dossier fiscal introuvable."), 404
            years = _all_years(db)
            year = next(y for y in years if y["id"] == year_id)
            expenses = [dict(r) for r in db.execute(
                "SELECT d.id AS link_id, d.purpose, t.id AS transaction_id, t.date, "
                "t.label, t.origin, t.member, ABS(t.amount) AS amount "
                "FROM fiscal_depenses d JOIN transactions t ON t.id = d.transaction_id "
                "WHERE d.annee_id = ? AND d.household_id = ? ORDER BY t.date, t.id",
                (year_id, context.household_id()),
            ).fetchall()]
            linked = _linked_transaction_ids(db)
            candidates = [item for item in context.list_expense_transactions(db)
                          if item["id"] not in linked]
            return jsonify({
                "year": year,
                "incomes": _children(db, "fiscal_revenus", year_id),
                "reductions": _children(db, "fiscal_reductions", year_id),
                "checklist": _children(db, "fiscal_checklist", year_id),
                "documents": _children(db, "fiscal_documents", year_id),
                "expenses": expenses, "candidates": candidates,
                "members": _members(db), "accounts": _accounts(db),
                "statuses": STATUSES, "situations": SITUATIONS,
                "income_kinds": INCOME_KINDS, "reduction_kinds": REDUCTION_KINDS,
                "checklist_statuses": CHECKLIST_STATUSES,
                "disclaimer": DISCLAIMER,
            })

    @blueprint.put("/api/modules/fiscal/years/<int:year_id>")
    def update_year(year_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_year(db, year_id)
            if current is None:
                return jsonify(error="Dossier fiscal introuvable."), 404
            try:
                fields = _year_fields(data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            duplicate = db.execute(
                "SELECT id FROM fiscal_annees WHERE household_id = ? "
                "AND income_year = ? AND id != ?",
                (context.household_id(), fields["income_year"], year_id),
            ).fetchone()
            if duplicate:
                return jsonify(
                    error=f"Un dossier existe déjà pour les revenus {fields['income_year']}."
                ), 409
            assignments = ", ".join(f"{c} = ?" for c in fields)
            db.execute(
                f"UPDATE fiscal_annees SET {assignments}, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND household_id = ?",
                (*fields.values(), year_id, context.household_id()),
            )
            return jsonify({"year": _year_payload(db, _get_year(db, year_id))})

    @blueprint.patch("/api/modules/fiscal/years/<int:year_id>")
    def patch_year(year_id):
        data = request.get_json(silent=True) or {}
        allowed = {k: data[k] for k in ("status", "archived") if k in data}
        if not allowed:
            return jsonify(error="Rien à modifier."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = _get_year(db, year_id)
            if current is None:
                return jsonify(error="Dossier fiscal introuvable."), 404
            try:
                fields = _year_fields(
                    {k: v for k, v in allowed.items() if k == "status"}, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            archived_at = str(current["archived_at"] or "")
            if "archived" in allowed:
                archived_at = (
                    archived_at or datetime.now().isoformat(timespec="seconds")
                    if allowed["archived"] in (1, True, "1", "true", "on") else "")
            db.execute(
                "UPDATE fiscal_annees SET status = ?, archived_at = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND household_id = ?",
                (fields["status"], archived_at, year_id, context.household_id()),
            )
            return jsonify({"year": _year_payload(db, _get_year(db, year_id))})

    @blueprint.delete("/api/modules/fiscal/years/<int:year_id>")
    def delete_year(year_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_year(db, year_id) is None:
                return jsonify(error="Dossier fiscal introuvable."), 404
            for table in ("fiscal_depenses", "fiscal_documents", "fiscal_checklist",
                          "fiscal_reductions", "fiscal_revenus"):
                db.execute(
                    f"DELETE FROM {table} WHERE annee_id = ? AND household_id = ?",
                    (year_id, context.household_id()),
                )
            db.execute(
                "DELETE FROM fiscal_annees WHERE id = ? AND household_id = ?",
                (year_id, context.household_id()),
            )
            return jsonify({"deleted": True})

    # -- Lignes enfants : revenus, réductions, checklist, documents --
    CHILD_TABLES = {
        "incomes": "fiscal_revenus", "reductions": "fiscal_reductions",
        "checklist": "fiscal_checklist", "documents": "fiscal_documents",
    }

    def _child_fields(db, kind, data, current=None):
        current = dict(current) if current is not None else {}
        pick = lambda key, default="": data[key] if key in data else current.get(key, default)

        def amount(key):
            try:
                return _money(float(str(pick(key, 0) or 0).replace(",", ".")))
            except ValueError:
                raise ValueError("Un montant n'est pas valide.")

        if kind == "incomes":
            income_kind = context.clean_text(pick("kind", "Salarié"), 30) or "Salarié"
            if income_kind not in INCOME_KINDS:
                raise ValueError("Choisissez un type de revenu valide.")
            member_id = pick("member_id")
            member_name = context.clean_text(pick("member_name"), 120)
            if member_id not in (None, "", 0, "0"):
                try:
                    member_id = int(member_id)
                except (TypeError, ValueError):
                    raise ValueError("Choisissez un membre valide.")
                member = next((m for m in _members(db) if int(m["id"]) == member_id), None)
                if member is None:
                    raise ValueError("Ce membre est introuvable.")
                member_name = member.get("name") or member_name
            else:
                member_id = None
            label = context.clean_text(pick("label"), 160)
            if not label and not member_name:
                raise ValueError("Indiquez le membre ou l'intitulé du revenu.")
            return {"member_id": member_id, "member_name": member_name,
                    "kind": income_kind, "label": label or income_kind,
                    "gross_amount": amount("gross_amount"),
                    "taxable_amount": amount("taxable_amount"),
                    "withholding": amount("withholding")}
        if kind == "reductions":
            reduction_kind = context.clean_text(pick("kind", "Autre"), 40) or "Autre"
            if reduction_kind not in REDUCTION_KINDS:
                raise ValueError("Choisissez un type de réduction valide.")
            return {"kind": reduction_kind,
                    "label": context.clean_text(pick("label"), 160) or reduction_kind,
                    "member_name": context.clean_text(pick("member_name"), 120),
                    "amount_spent": amount("amount_spent"),
                    "reduction_amount": amount("reduction_amount")}
        if kind == "checklist":
            label = context.clean_text(pick("label"), 200)
            if not label:
                raise ValueError("Indiquez le document à rassembler.")
            status = context.clean_text(pick("status", "Manquant"), 20) or "Manquant"
            if status not in CHECKLIST_STATUSES:
                raise ValueError("Choisissez un état valide (reçu, manquant, sans objet).")
            return {"label": label,
                    "category": context.clean_text(pick("category", "Document"), 60) or "Document",
                    "status": status,
                    "due_date": _parse_date(pick("due_date"), "L'échéance"),
                    "notes": context.clean_text(pick("notes"), 600)}
        label = context.clean_text(pick("label"), 200)
        reference = context.clean_text(pick("reference"), 1000)
        if not label and not reference:
            raise ValueError("Indiquez un libellé ou une référence de document.")
        if re.match(r"^[a-z][a-z0-9+.-]*:", reference, re.I) and not reference.lower().startswith(("http://", "https://")):
            raise ValueError("Le lien document doit commencer par http:// ou https://.")
        return {"label": label or reference, "reference": reference,
                "kind": context.clean_text(pick("kind", "Document officiel"), 60) or "Document officiel",
                "extracted_summary": context.clean_text(pick("extracted_summary"), 2000),
                "validated": 1 if pick("validated", 0) in (1, True, "1", "true", "on") else 0}

    @blueprint.post("/api/modules/fiscal/years/<int:year_id>/<kind>")
    def create_child(year_id, kind):
        if kind not in CHILD_TABLES:
            return jsonify(error="Section introuvable."), 404
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_year(db, year_id) is None:
                return jsonify(error="Dossier fiscal introuvable."), 404
            try:
                fields = _child_fields(db, kind, data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            columns = list(fields)
            cursor = db.execute(
                f"INSERT INTO {CHILD_TABLES[kind]}(household_id, annee_id, {', '.join(columns)}) "
                f"VALUES(?, ?, {', '.join('?' for _ in columns)})",
                (context.household_id(), year_id, *fields.values()),
            )
            return jsonify({"id": cursor.lastrowid}), 201

    @blueprint.put("/api/modules/fiscal/years/<int:year_id>/<kind>/<int:child_id>")
    def update_child(year_id, kind, child_id):
        if kind not in CHILD_TABLES:
            return jsonify(error="Section introuvable."), 404
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            current = db.execute(
                f"SELECT * FROM {CHILD_TABLES[kind]} "
                "WHERE id = ? AND annee_id = ? AND household_id = ?",
                (child_id, year_id, context.household_id()),
            ).fetchone()
            if current is None:
                return jsonify(error="Ligne introuvable."), 404
            try:
                fields = _child_fields(db, kind, data, current)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            assignments = ", ".join(f"{c} = ?" for c in fields)
            db.execute(
                f"UPDATE {CHILD_TABLES[kind]} SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (*fields.values(), child_id),
            )
            return jsonify({"ok": True})

    @blueprint.delete("/api/modules/fiscal/years/<int:year_id>/<kind>/<int:child_id>")
    def delete_child(year_id, kind, child_id):
        if kind not in CHILD_TABLES:
            return jsonify(error="Section introuvable."), 404
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                f"DELETE FROM {CHILD_TABLES[kind]} "
                "WHERE id = ? AND annee_id = ? AND household_id = ?",
                (child_id, year_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Ligne introuvable."), 404
            return jsonify({"deleted": True})

    @blueprint.post("/api/modules/fiscal/years/<int:year_id>/expenses")
    def link_expense(year_id):
        data = request.get_json(silent=True) or {}
        try:
            transaction_id = int(data.get("transaction_id"))
        except (TypeError, ValueError):
            return jsonify(error="Choisissez une opération à rattacher."), 400
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if _get_year(db, year_id) is None:
                return jsonify(error="Dossier fiscal introuvable."), 404
            if context.get_expense_transaction(db, transaction_id) is None:
                return jsonify(error="Opération introuvable ou non rattachable."), 404
            if transaction_id in _linked_transaction_ids(db):
                return jsonify(
                    error="Cette opération est déjà rattachée à un dossier d'un module."
                ), 409
            db.execute(
                "INSERT INTO fiscal_depenses(household_id, annee_id, transaction_id, purpose) "
                "VALUES(?, ?, ?, ?)",
                (context.household_id(), year_id, transaction_id,
                 context.clean_text(data.get("purpose"), 160)),
            )
            return jsonify({"year": _year_payload(db, _get_year(db, year_id))}), 201

    @blueprint.delete("/api/modules/fiscal/years/<int:year_id>/expenses/<int:link_id>")
    def unlink_expense(year_id, link_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            cursor = db.execute(
                "DELETE FROM fiscal_depenses WHERE id = ? AND annee_id = ? AND household_id = ?",
                (link_id, year_id, context.household_id()),
            )
            if cursor.rowcount == 0:
                return jsonify(error="Rattachement introuvable."), 404
            return jsonify({"year": _year_payload(db, _get_year(db, year_id))})

    @blueprint.post("/api/modules/fiscal/import")
    def import_document():
        """Analyse un document officiel déposé ; ne sauvegarde rien.

        Les chiffres proposés doivent être relus, corrigés si besoin,
        puis validés explicitement par l'utilisateur avant figement.
        """
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        filename, text = "", ""
        upload = request.files.get("document") if request.files else None
        if upload is not None and upload.filename:
            filename = Path(upload.filename).name[:240]
            data = upload.read(8 * 1024 * 1024)
            text = extract_pdf_text(data)
        else:
            payload = request.get_json(silent=True) or {}
            filename = context.clean_text(payload.get("filename"), 240)
            text = str(payload.get("text") or "")
        if not text.strip():
            return jsonify({
                "proposal": {}, "found": [],
                "missing": [label for _, label, _ in IMPORT_FIELDS],
                "readable": False, "filename": filename,
                "message": "Aucun texte lisible dans ce document (scan, PDF "
                           "chiffré ou format non pris en charge). Rien n'a "
                           "été repris : encodez les chiffres manuellement, "
                           "ils restent modifiables.",
            })
        proposal, found, missing = parse_official_text(text)
        summary_parts = []
        if proposal.get("taxable_income"):
            summary_parts.append(f"revenu imposable {proposal['taxable_income']:,.2f} €")
        if proposal.get("tax_total"):
            summary_parts.append(f"impôt total {proposal['tax_total']:,.2f} €")
        if "result_amount" in proposal:
            summary_parts.append(
                f"résultat {proposal['result_amount']:+,.2f} € "
                "(positif : remboursement, négatif : à payer)")
        return jsonify({
            "proposal": proposal, "found": found, "missing": missing,
            "readable": True, "filename": filename,
            "summary": " ; ".join(summary_parts).replace(",", " "),
            "message": "Chiffres proposés à relire et corriger avant "
                       "validation : rien n'est figé automatiquement. "
                       + ("Non lu : " + ", ".join(missing) + "." if missing else ""),
        })

    @blueprint.post("/api/modules/fiscal/estimate")
    def estimate():
        """Estimateur indicatif, pas un simulateur officiel."""
        data = request.get_json(silent=True) or {}
        try:
            amount = max(0.0, float(str(data.get("amount") or 0).replace(",", ".")))
            taxable = max(0.0, float(str(data.get("taxable_income") or 0).replace(",", ".")))
        except ValueError:
            return jsonify(error="Montants non valides."), 400
        kind = context.clean_text(data.get("kind"), 40) or "Dépense déductible"
        if kind == "Épargne-pension":
            rate = 30 if amount <= 1020 else 25
            saving = amount * rate / 100
            basis = f"réduction de l'ordre de {rate} % du versement, plafond à vérifier"
        elif kind == "Dons":
            rate, saving = 45, amount * 0.45
            basis = "réduction de l'ordre de 45 % du don, seuil et plafond à vérifier"
        else:
            rate = marginal_rate(taxable) if taxable else 40
            saving = amount * rate / 100
            basis = f"taux marginal indicatif de {rate} % sur le revenu imposable indiqué"
        return jsonify({
            "kind": kind, "amount": _money(amount), "rate": rate,
            "estimated_saving": _money(saving), "basis": basis,
            "disclaimer": DISCLAIMER,
        })

    @blueprint.get("/api/modules/fiscal/summary")
    def fiscal_summary():
        with context.connect_db() as db:
            if not context.module_enabled(db, MODULE_ID):
                return jsonify({"enabled": False})
            summary = _summary(_all_years(db))
            return jsonify({"enabled": True, "summary": summary, **summary})

    return blueprint
