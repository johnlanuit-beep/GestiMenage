# -*- coding: utf-8 -*-
"""Import bancaire CSV : parsing pur, sans base de données.

Formats visés : exports CSV des grandes banques belges (BNP Paribas Fortis,
KBC/CBC, Belfius, ING, Argenta, Beobank, Crelan, AXA, Keytrade…) :
séparateur point-virgule ou virgule, virgule décimale, dates jj/mm/aaaa,
en-têtes en français, néerlandais ou anglais, montant signé unique ou
colonnes débit/crédit séparées, solde après opération quand il est présent.

Ce module ne fait que lire : détection du séparateur et du mapping de
colonnes, normalisation des lignes. Les propositions (nouvelle opération,
doublon, transfert interne, récurrence), l'aperçu et l'écriture vivent
dans app.py, qui seul touche à la base du foyer.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
from datetime import date, datetime

# Champs du mapping : nom interne -> libellé affiché.
MAPPING_FIELDS = {
    "date": "Date",
    "amount": "Montant signé",
    "amount_debit": "Débit (montant sortant)",
    "amount_credit": "Crédit (montant entrant)",
    "label": "Libellé",
    "counterparty": "Contrepartie",
    "counterparty_account": "Compte de la contrepartie (IBAN)",
    "communication": "Communication",
    "balance": "Solde après opération",
}

# Synonymes d'en-têtes normalisés (sans accent, minuscules, espaces simples).
_HEADER_SYNONYMS = {
    "date": (
        "date", "date operation", "date de l operation", "date comptable",
        "date valeur", "date d execution", "datum", "boekingsdatum",
        "valutadatum", "uitvoeringsdatum", "booking date", "value date",
        "transaction date", "date de transaction",
    ),
    "amount": (
        "montant", "montant eur", "montant en eur", "bedrag", "bedrag eur",
        "amount", "amount eur", "montant de l operation",
    ),
    "amount_debit": ("debit", "montant debit", "debet", "debetbedrag", "debit amount"),
    "amount_credit": ("credit", "montant credit", "creditbedrag", "credit amount"),
    "label": (
        "libelle", "description", "description de l operation", "omschrijving",
        "mededeling omschrijving", "details", "detail", "intitule",
        "type d operation", "aard van de verrichting", "verrichting",
        "operation", "libelle operation",
    ),
    "counterparty": (
        "contrepartie", "nom contrepartie", "nom de la contrepartie",
        "beneficiaire", "donneur d ordre", "tegenpartij", "naam tegenpartij",
        "begunstigde", "opdrachtgever", "counterparty", "counterparty name",
        "nom", "naam",
    ),
    "counterparty_account": (
        "compte contrepartie", "compte de la contrepartie", "iban contrepartie",
        "rekening tegenpartij", "tegenrekening", "counterparty account",
        "compte beneficiaire", "iban beneficiaire",
    ),
    "communication": (
        "communication", "communication structuree", "mededeling",
        "gestructureerde mededeling", "reference", "referentie",
        "communication libre", "vrije mededeling",
    ),
    "balance": (
        "solde", "solde apres operation", "solde apres", "nouveau solde",
        "saldo", "saldo na verrichting", "nieuw saldo", "balance",
        "running balance",
    ),
}

DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%y",
                "%Y/%m/%d", "%d-%m-%y")

MAX_ROWS = 5000


def normalize_text(value: object) -> str:
    """Minuscules sans accents, ponctuation réduite à des espaces."""
    text = unicodedata.normalize("NFD", str(value or "").casefold())
    text = text.encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def decode_csv(content: bytes) -> str:
    """UTF-8 (avec ou sans BOM), sinon Windows-1252 (exports bancaires BE)."""
    if not content:
        raise ValueError("Le fichier CSV est vide.")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def detect_delimiter(text: str) -> str:
    """Séparateur le plus plausible sur les premières lignes non vides."""
    lines = [line for line in text.splitlines() if line.strip()][:20]
    if not lines:
        raise ValueError("Le fichier CSV est vide.")
    best, best_score = ";", -1
    for delimiter in (";", ",", "\t", "|"):
        counts = [line.count(delimiter) for line in lines]
        if not counts or max(counts) == 0:
            continue
        # Régularité : même nombre de séparateurs sur la plupart des lignes.
        common = max(set(counts), key=counts.count)
        score = common * 10 + counts.count(common)
        if score > best_score:
            best, best_score = delimiter, score
    return best


def read_rows(text: str, delimiter: str) -> list[list[str]]:
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [[(cell or "").strip() for cell in row] for row in reader]
    return [row for row in rows if any(cell for cell in row)]


def detect_mapping(headers: list[str]) -> dict:
    """Mapping proposé : champ interne -> index de colonne (ou None)."""
    normalized = [normalize_text(header) for header in headers]
    mapping: dict[str, int | None] = {field: None for field in MAPPING_FIELDS}
    used: set[int] = set()
    # Correspondances exactes d'abord, puis en-tête contenant le synonyme.
    for exact in (True, False):
        for field, synonyms in _HEADER_SYNONYMS.items():
            if mapping[field] is not None:
                continue
            for index, header in enumerate(normalized):
                if index in used or not header:
                    continue
                if exact and header in synonyms:
                    mapping[field] = index
                    used.add(index)
                    break
                if not exact and any(syn in header for syn in synonyms if len(syn) >= 5):
                    mapping[field] = index
                    used.add(index)
                    break
    return mapping


def parse_amount(value: object) -> float | None:
    """Montant belge : 1.234,56 / -45,00 / (45,00) / 45.00 / 1 234,56 €."""
    text = str(value or "").strip().replace("\u00a0", " ").replace("\u202f", " ")
    if not text:
        return None
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    text = re.sub(r"(?i)\b(eur|euro|euros)\b|€", "", text).strip()
    text = text.replace(" ", "").replace("'", "")
    if text.endswith("-"):
        negative = True
        text = text[:-1]
    if "," in text and "." in text:
        # Le dernier séparateur est le séparateur décimal.
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        amount = round(float(text), 2)
    except ValueError:
        return None
    return -abs(amount) if negative else amount


def parse_date(value: object, date_format: str = "") -> date | None:
    text = str(value or "").strip()[:19]
    if not text:
        return None
    formats = (date_format,) if date_format else DATE_FORMATS
    for fmt in formats:
        if not fmt:
            continue
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def detect_date_format(values: list[str]) -> str:
    """Format de date qui lit le plus de valeurs échantillonnées."""
    best, best_count = "", 0
    for fmt in DATE_FORMATS:
        count = sum(1 for value in values if parse_date(value, fmt))
        if count > best_count:
            best, best_count = fmt, count
    return best


def clean_mapping(raw: object, column_count: int) -> dict:
    """Valide un mapping fourni par l'interface (index ou None par champ)."""
    mapping: dict[str, int | None] = {field: None for field in MAPPING_FIELDS}
    if not isinstance(raw, dict):
        return mapping
    for field in MAPPING_FIELDS:
        value = raw.get(field)
        if value in (None, "", -1, "-1"):
            continue
        try:
            index = int(value)
        except (TypeError, ValueError):
            continue
        if 0 <= index < column_count:
            mapping[field] = index
    return mapping


def parse_csv(content: bytes, *, delimiter: str = "", mapping: dict | None = None,
              date_format: str = "") -> dict:
    """Lit un CSV bancaire et retourne en-têtes, mapping et lignes normalisées.

    Aucune écriture : l'aperçu décide ensuite, ligne par ligne.
    """
    text = decode_csv(content)
    delimiter = delimiter if delimiter in (";", ",", "\t", "|") else detect_delimiter(text)
    rows = read_rows(text, delimiter)
    if len(rows) < 2:
        raise ValueError("Le fichier CSV ne contient aucune ligne d'opération.")
    headers = rows[0]
    # Un fichier sans en-tête reconnaissable : la première ligne est une donnée.
    detected = detect_mapping(headers)
    has_header = detected["date"] is not None and (
        detected["amount"] is not None or detected["amount_debit"] is not None
        or detected["amount_credit"] is not None)
    if not has_header and mapping is None:
        raise ValueError(
            "En-têtes CSV non reconnus : il faut au minimum une colonne date et "
            "une colonne montant. Vérifiez le fichier exporté par votre banque.")
    data_rows = rows[1:]
    if len(data_rows) > MAX_ROWS:
        raise ValueError(f"Fichier trop grand : {len(data_rows)} lignes "
                         f"(maximum {MAX_ROWS} par import).")
    effective_mapping = clean_mapping(mapping, len(headers)) if mapping is not None else detected
    if effective_mapping["date"] is None:
        raise ValueError("Choisissez la colonne de la date dans le mapping.")
    if (effective_mapping["amount"] is None and effective_mapping["amount_debit"] is None
            and effective_mapping["amount_credit"] is None):
        raise ValueError("Choisissez la colonne du montant (ou débit/crédit) dans le mapping.")
    if not date_format and effective_mapping["date"] is not None:
        sample = [row[effective_mapping["date"]] for row in data_rows[:30]
                  if effective_mapping["date"] < len(row)]
        date_format = detect_date_format(sample)

    def cell(row: list[str], field: str) -> str:
        index = effective_mapping.get(field)
        return row[index].strip() if index is not None and index < len(row) else ""

    lines: list[dict] = []
    errors: list[dict] = []
    for offset, row in enumerate(data_rows):
        row_number = offset + 2  # ligne 1 = en-têtes
        parsed_date = parse_date(cell(row, "date"), date_format)
        amount = parse_amount(cell(row, "amount"))
        if amount is None and (effective_mapping["amount_debit"] is not None
                               or effective_mapping["amount_credit"] is not None):
            debit = parse_amount(cell(row, "amount_debit")) or 0.0
            credit = parse_amount(cell(row, "amount_credit")) or 0.0
            amount = round(abs(credit) - abs(debit), 2) if (debit or credit) else None
        if parsed_date is None or amount is None or amount == 0:
            errors.append({"row": row_number,
                           "reason": "Date ou montant illisible, ligne ignorée.",
                           "raw": row})
            continue
        balance = parse_amount(cell(row, "balance"))
        lines.append({
            "row": row_number,
            "date": parsed_date.isoformat(),
            "amount": round(amount, 2),
            "label": cell(row, "label")[:300],
            "counterparty": cell(row, "counterparty")[:200],
            "counterparty_account": re.sub(r"\s+", "", cell(row, "counterparty_account")).upper()[:40],
            "communication": cell(row, "communication")[:300],
            "balance": balance,
            "raw": row,
        })
    if not lines:
        raise ValueError("Aucune ligne lisible dans ce CSV : vérifiez le séparateur, "
                         "le mapping des colonnes et le format de date.")
    final_balance = None
    final_date = None
    for line in lines:
        if line["balance"] is not None and (final_date is None or line["date"] >= final_date):
            final_balance, final_date = line["balance"], line["date"]
    return {
        "headers": headers,
        "delimiter": delimiter,
        "date_format": date_format,
        "mapping": effective_mapping,
        "detected_mapping": detected,
        "lines": lines,
        "errors": errors,
        "final_balance": final_balance,
        "final_balance_date": final_date,
        "fingerprint": hashlib.sha256(content).hexdigest(),
    }


def line_fingerprint(account_id: int, line: dict) -> str:
    """Empreinte d'import (source_key) : compte + date + montant + libellé normalisé.

    Deux lignes strictement identiques le même jour sur le même compte
    partagent l'empreinte : la seconde sera proposée en doublon à trancher,
    jamais fusionnée en silence.
    """
    basis = "|".join([
        "bank-csv", str(account_id), line["date"], f"{line['amount']:.2f}",
        normalize_text(line.get("label") or line.get("counterparty") or ""),
        normalize_text(line.get("communication") or ""),
    ])
    return hashlib.sha256(basis.encode()).hexdigest()
