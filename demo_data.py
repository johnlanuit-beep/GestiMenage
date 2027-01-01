"""Jeu de données fictif du mode démo de GestiMénage.

Le module est volontairement autonome (il n’importe pas `app.py`) : il ne manipule que la
base SQLite déjà créée par `init_db()`. `seed_demo()` vide les tables puis reconstruit une
famille fictive complète et cohérente :

- membres (identité, situation sociale, primes, parcours, langues, CV) ;
- comptes du foyer et des membres (comptes courants, épargnes, compte titre, gestion
  discrétionnaire, compte spécial de projet, épargne gelée) ;
- biens (maison familiale, appartement en location avec bail et loyers, garage en location) ;
- emprunts (crédit maison, crédit voiture, crédit travaux, renting financier) ;
- récurrences, deux années d’opérations (avec ventilations et transferts) et soldes
  mensuels qui suivent réellement les opérations ;
- projets (étapes, suivi, liens, automatisations) et voyages (dont souvenirs et annulé).

`DEMO_SEED_VERSION` est stocké dans les réglages : quand il change, la base démo est
reconstruite au démarrage — chaque nouveauté livrée se retrouve donc dans la démo.
"""

from __future__ import annotations

import base64
import calendar
import json
import sqlite3
from datetime import date, timedelta

DEMO_SEED_VERSION = 17

TABLES_TO_CLEAR = (
    "documents_liens", "documents_fichiers", "documents_registre",
    "audit_log", "quality_ignored",
    "transversal_checklist_items", "transversal_alert_memory", "transversal_settings",
    "foyer_shared_shares", "foyer_shared_expenses", "foyer_reimbursements",
    "foyer_children", "foyer_pet_care", "foyer_inventory", "foyer_member_roles",
    "vehicule_pleins", "vehicule_entretiens", "vehicule_vehicules",
    "maison_entretiens", "maison_equipements",
    "energie_releves", "energie_compteurs",
    "entretien_maison_realisations", "entretien_maison_plans",
    "entretien_vehicule_realisations", "entretien_vehicule_plans",
    "jardin_realisations", "jardin_plans",
    "appareils_realisations", "appareils_plans",
    "bank_import_items", "bank_import_batches", "bank_import_mappings",
    "categorization_rules", "allocations", "transactions",
    "account_balance_milestones", "recurring", "month_balances",
    "rent_payments", "rent_year_archives", "property_tenancies", "property_owners", "properties",
    "property_documents", "property_valuations", "net_worth_snapshots", "geo_locations",
    "loan_payments", "loans", "project_links", "project_events", "project_steps",
    "household_projects", "trips", "health_records", "health_practitioners", "household_pets",
    "insurance_policy_history", "insurance_policies", "insurance_companies",
    "leisure_history", "leisure_activities", "household_events",
    "member_social_events", "member_languages",
    "fiscal_depenses", "fiscal_documents", "fiscal_checklist", "fiscal_reductions",
    "fiscal_revenus", "fiscal_annees",
    "pension_piliers", "pension_dossiers",
    "milow_messages", "milow_settings",
    "projets_jalons_journal",
    "projets_paiements", "projets_operations_extra", "projets_depenses",
    "projets_financements", "projets_souvenirs", "projets_jalons",
    "projets_projets",
    "savings_accounts", "members", "app_settings",
)


# ---------------------------------------------------------------------------
# Calendrier, calculs d’emprunt
# ---------------------------------------------------------------------------

def _shift(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    return total // 12, total % 12 + 1


def _period(year: int, month: int) -> str:
    return f"{year}-{month:02d}"


def _date(year: int, month: int, day: int) -> date:
    """Date bornée au dernier jour du mois (les jours 29–31 sont ramenés le 28)."""
    return date(year, month, min(day, 28))


def _imputation(day: date, pivot: int) -> str:
    """Mois d’imputation d’une opération (même règle que l’application)."""
    year, month = day.year, day.month
    if pivot > 1 and day.day < pivot:
        year, month = _shift(year, month, -1)
    return f"{year}-{month:02d}"


def _months_between(first: date, today: date) -> int:
    """Nombre d’échéances mensuelles écoulées depuis une première échéance."""
    months = (today.year - first.year) * 12 + (today.month - first.month)
    if today.day < first.day:
        months -= 1
    return max(0, months + 1)


def _annuity(principal: float, annual_rate: float, months: int) -> float:
    rate = max(0.0, annual_rate) / 100.0 / 12.0
    if principal <= 0 or months <= 0:
        return 0.0
    if rate <= 0:
        return round(principal / months, 2)
    return round(principal * rate / (1.0 - (1.0 + rate) ** (-months)), 2)


def _amortization(principal: float, annual_rate: float, months: int,
                  first_payment: date, count: int, payment: float | None = None) -> list[dict]:
    """Échéances d’un prêt amortissable : capital, intérêts et solde restant après."""
    rate = max(0.0, annual_rate) / 100.0 / 12.0
    payment = _annuity(principal, annual_rate, months) if payment is None else payment
    balance = principal
    rows: list[dict] = []
    year, month = first_payment.year, first_payment.month
    for index in range(max(0, min(months, count))):
        interest = round(balance * rate, 2)
        capital = round(payment - interest, 2)
        if index == months - 1:
            capital = round(balance, 2)
        balance = round(max(0.0, balance - capital), 2)
        rows.append({"date": _date(year, month, first_payment.day), "capital": capital,
                     "interest": interest, "balance": balance})
        year, month = _shift(year, month, 1)
    return rows


def _implied_monthly_rate(principal: float, payment: float, count: int, residual: float) -> float:
    """Taux mensuel implicite d’un renting (formule TAUX : loyer, nombre de loyers, rachat)."""
    if principal <= 0 or payment <= 0 or count <= 0:
        return 0.0

    def present(rate: float) -> float:
        if rate <= 0:
            return payment * count + residual
        return payment * (1.0 - (1.0 + rate) ** (-count)) / rate + residual * (1.0 + rate) ** (-count)

    low, high = 0.0, 1.0
    if present(high) > principal:
        return high
    for _ in range(200):
        mid = (low + high) / 2.0
        if present(mid) > principal:
            low = mid
        else:
            high = mid
    return (low + high) / 2.0


def _renting_schedule(principal: float, payment: float, residual: float, count: int,
                      first_payment: date, elapsed: int) -> tuple[float, list[dict]]:
    """Échéancier d’un renting : loyers mensuels amortissant le capital jusqu’à la valeur de rachat."""
    rate = _implied_monthly_rate(principal, payment, count, residual)
    balance = principal
    rows: list[dict] = []
    year, month = first_payment.year, first_payment.month
    for index in range(max(0, min(count, elapsed))):
        interest = round(balance * rate, 2)
        capital = round(payment - interest, 2)
        balance = round(max(residual, balance - capital), 2)
        rows.append({"date": _date(year, month, first_payment.day), "capital": capital,
                     "interest": interest, "balance": balance})
        year, month = _shift(year, month, 1)
    return rate, rows


# ---------------------------------------------------------------------------
# Outils d’insertion
# ---------------------------------------------------------------------------

def _insert(conn: sqlite3.Connection, table: str, **fields) -> int:
    columns = ", ".join(fields)
    marks = ", ".join("?" for _ in fields)
    cursor = conn.execute(f"INSERT INTO {table}({columns}) VALUES({marks})", tuple(fields.values()))
    return cursor.lastrowid


def _set_setting(conn: sqlite3.Connection, key: str, value) -> None:
    conn.execute(
        "INSERT INTO app_settings(key, value, updated_at) VALUES(?, ?, CURRENT_TIMESTAMP) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
        (key, json.dumps(value, ensure_ascii=False)),
    )


def _portrait(background: str, skin: str, hair: str, shirt: str, long_hair: bool = False) -> str:
    """Portrait fictif du jeu démo : un visage souriant dessiné en SVG (data URL base64)."""
    if long_hair:
        hair_shape = (f'<path d="M26 58c-4-26 12-38 34-38s38 12 34 38c-1 6-3 11-6 14 2-20-10-30-28-30'
                      f's-30 10-28 30c-3-3-5-8-6-14z" fill="{hair}"/>')
    else:
        hair_shape = (f'<path d="M32 50c2-16 12-26 28-26s26 10 28 26c-8-10-17-14-28-14s-20 4-28 14z" '
                      f'fill="{hair}"/>')
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
        f'<rect width="120" height="120" rx="60" fill="{background}"/>'
        f'<circle cx="60" cy="52" r="30" fill="{skin}"/>'
        f'{hair_shape}'
        '<circle cx="49" cy="53" r="3.6" fill="#2f2a26"/>'
        '<circle cx="71" cy="53" r="3.6" fill="#2f2a26"/>'
        '<path d="M50 66q10 8 20 0" stroke="#8a4b3c" stroke-width="3" fill="none" stroke-linecap="round"/>'
        f'<path d="M16 120c0-24 20-36 44-36s44 12 44 36z" fill="{shirt}"/>'
        '</svg>'
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


# ---------------------------------------------------------------------------
# Jeu de données
# ---------------------------------------------------------------------------

def seed_demo(conn: sqlite3.Connection, today: date | None = None) -> dict:
    """Vide les tables et reconstruit le jeu de données fictif. Retourne un résumé."""
    today = today or date.today()
    year, month = today.year, today.month
    previous_year = year - 1
    pivot = 25
    conn.execute("PRAGMA foreign_keys = OFF")
    for table in TABLES_TO_CLEAR:
        try:
            conn.execute(f"DELETE FROM {table}")
        except sqlite3.OperationalError:
            pass
    try:
        conn.execute("DELETE FROM sqlite_sequence")
    except sqlite3.OperationalError:
        pass

    # ---- Réglages -------------------------------------------------------
    _set_setting(conn, "theme", "light")
    _set_setting(conn, "palette", "emeraude")
    _set_setting(conn, "pivot_day", pivot)
    # La démo montre toutes les sections : Emprunts, Projets et Voyages activés.
    _set_setting(conn, "sidebar_options", {"emprunts": True, "assurances": True, "projets": True,
                                           "voyages": True, "loisirs": True, "sante": True})

    # ---- Membres --------------------------------------------------------
    camille = _insert(
        conn, "members", name="Camille Renard", active=1, relationship="Mère", dependent=0,
        marital_status="Marié", birth_date="1984-05-12", position=0, social_status="Travailleur salarié",
        social_since="2015-09-01", employer="AXA Banque Belgique", sector="Finance / assurances",
        job_title="Responsable crédits hypothécaires", work_regime="Temps plein",
        salary_gross=3900, salary_net=2650, prime_13th=100, prime_holiday=92, prime_annual=500,
        meal_voucher_value=8, meal_voucher_days=20, meal_voucher_share=50, study_level="Master",
        study_field="Sciences économiques", school="UCLouvain", study_end="2008-06-30", social_goal="",
        social_note="Télétravail deux jours par semaine.", email="camille.renard@example.be",
        phone="+32 470 11 22 33", city="Uccle",
        pension_legal_age=67, pension_first_date=f"{year + 23}-06-01",
        pension_legal_date=f"{year + 25}-06-01", pension_regime="Salarié",
        pension_monthly_amount=2150, pension_complements_monthly=180,
        pension_complements_note="Épargne pension + assurance groupe (fictif).",
        pension_updated_at=today.isoformat(),
        cv_profile="Responsable crédits hypothécaires, 11 ans d’expérience dans la banque de détail.",
        cv_skills="Crédit hypothécaire\nAnalyse financière\nGestion d’équipe\nExcel avancé",
        photo=_portrait("#e9f5ef", "#f2c9a8", "#6b4226", "#14856b", long_hair=True),
        photo_style="normal",
    )
    thomas = _insert(
        conn, "members", name="Thomas Renard", active=1, relationship="Père", dependent=0,
        marital_status="Marié", birth_date="1981-11-03", position=1, social_status="Indépendant",
        social_since="2012-04-01", employer="Atelier Renard — Architectes", sector="Services aux entreprises",
        job_title="Architecte associé", work_regime="Temps plein", salary_gross=5200, salary_net=3700,
        prime_13th=0, prime_holiday=0, prime_annual=0, meal_voucher_value=0, meal_voucher_days=0,
        meal_voucher_share=0, study_level="Master", study_field="Architecture",
        school="La Cambre Horta — ULB", study_end="2006-06-30", social_goal="",
        social_note="Société en personne physique — acomptes trimestriels.", email="thomas.renard@example.be",
        phone="+32 472 44 55 66", city="Uccle",
        pension_legal_age=67, pension_first_date=f"{year + 20}-11-01",
        pension_legal_date=f"{year + 22}-11-01", pension_regime="Indépendant",
        pension_monthly_amount=1480, pension_complements_monthly=0,
        pension_complements_note="", pension_updated_at="",
        cv_profile="Architecte associé, spécialisé en réhabilitation et logement collectif.",
        cv_skills="Conception architecturale\nPermis d’urbanisme\nSuivi de chantier\nAutoCAD, Revit",
        photo=_portrait("#edf2fc", "#eec4a2", "#3a2d25", "#4b78cf"),
        photo_style="normal",
    )
    lea = _insert(
        conn, "members", name="Léa Renard", active=1, relationship="Fille", dependent=1,
        marital_status="Célibataire", birth_date="2010-02-20", position=2, social_status="Étudiant",
        social_since="2023-09-01", employer="", sector="", job_title="Élève en secondaire supérieur",
        work_regime="", salary_gross=0, salary_net=0, prime_13th=0, prime_holiday=0, prime_annual=0,
        meal_voucher_value=0, meal_voucher_days=0, meal_voucher_share=0, study_level="Secondaire supérieur",
        study_field="Sciences", school="Athénée Royal de Woluwe-Saint-Lambert", study_end="2028-06-30",
        social_goal="Réussir son CESS et intégrer des études de médecine vétérinaire.",
        social_note="Cours particulier de mathématiques le mercredi.", email="lea.renard@example.be",
        phone="", city="Uccle",
        cv_profile="Étudiante en 5e secondaire, sciences fortes, passionnée de biologie animale.",
        cv_skills="Anglais C1\nNéerlandais A2\nExcel\nPhotographie",
        photo=_portrait("#fcf0ed", "#f6cfb2", "#a8692d", "#df725f", long_hair=True),
        photo_style="cartoon",
    )
    hugo = _insert(
        conn, "members", name="Hugo Renard", active=1, relationship="Fils", dependent=1,
        marital_status="Célibataire", birth_date="2014-09-07", position=3, social_status="Étudiant",
        social_since="2020-09-01", employer="", sector="", job_title="Élève en secondaire inférieur",
        work_regime="", salary_gross=0, salary_net=0, prime_13th=0, prime_holiday=0, prime_annual=0,
        meal_voucher_value=0, meal_voucher_days=0, meal_voucher_share=0, study_level="Secondaire inférieur",
        study_field="", school="Athénée Royal de Woluwe-Saint-Lambert", study_end="2034-06-30",
        social_goal="Passer son permis de conduire à 18 ans.", social_note="Club de football le samedi matin.",
        email="", phone="", city="Uccle",
        cv_profile="Élève en 1re secondaire, passionné de football et d’informatique.",
        cv_skills="Anglais A2\nInformatique\nFootball",
        photo=_portrait("#f5efdf", "#f4cba9", "#7a5a35", "#bd8b39"),
        photo_style="cartoon",
    )

    # Parcours de vie : professionnel, scolaire et projets.
    for track, start, end, kind, title, employer, job_title, level, gross, net, note in (
        ("professionnel", "2012-04-01", "", "Embauche", "Architecte indépendant", "Atelier Renard — Architectes",
         "Architecte indépendant", "", 4200, 3000, "Début d’activité à titre principal."),
        ("professionnel", "2019-01-01", "", "Revalorisation", "Revalorisation des honoraires",
         "Atelier Renard — Architectes", "Architecte", "", 4800, 3400, ""),
        ("professionnel", "2025-01-01", "", "Poste", "Architecte associé", "Atelier Renard — Architectes",
         "Architecte associé", "", 5200, 3700, "Association avec deux confrères."),
        ("projet", "2021-03-01", "2021-12-15", "Projet", "Réhabilitation d’une ferme à Wavre",
         "Atelier Renard — Architectes", "Architecte responsable", "", 0, 0, "Huit logements, onze mois de chantier."),
        ("projet", "2024-09-01", "2025-06-30", "Projet", "Extension du cabinet",
         "Atelier Renard — Architectes", "Architecte associé", "", 0, 0, "120 m² d’extension, permis obtenu en 2024."),
    ):
        _insert(conn, "member_social_events", member_id=thomas, track=track, date=start, end_date=end,
                kind=kind, title=title, employer=employer, job_title=job_title, level=level,
                salary_gross=gross, salary_net=net, note=note)
    for track, start, end, kind, title, employer, job_title, level, gross, net, note in (
        ("professionnel", "2015-09-01", "", "Embauche", "Analyste crédit", "AXA Banque Belgique",
         "Analyste crédit", "", 3100, 2100, ""),
        ("professionnel", "2019-04-01", "", "Promotion", "Responsable crédits hypothécaires",
         "AXA Banque Belgique", "Responsable crédits hypothécaires", "", 3500, 2400, "Équipe de six personnes."),
        ("professionnel", "2024-01-01", "", "Revalorisation", "Responsable crédits hypothécaires",
         "AXA Banque Belgique", "Responsable crédits hypothécaires", "", 3900, 2650, "Augmentation de 11 %."),
    ):
        _insert(conn, "member_social_events", member_id=camille, track=track, date=start, end_date=end,
                kind=kind, title=title, employer=employer, job_title=job_title, level=level,
                salary_gross=gross, salary_net=net, note=note)
    for start, end, kind, title, level, note in (
        ("2024-09-01", "2025-06-30", "Année scolaire", "4e secondaire — Sciences", "Secondaire supérieur", ""),
        ("2025-09-01", "2026-06-30", "Année scolaire", "5e secondaire — Sciences", "Secondaire supérieur", ""),
        ("2025-10-01", "2025-12-20", "Échange", "Échange linguistique — Victoria High School",
         "Secondaire supérieur", "Trois mois d’échange en anglais au Canada."),
    ):
        _insert(conn, "member_social_events", member_id=lea, track="scolarite", date=start, end_date=end,
                kind=kind, title=title, employer="Victoria High School, Canada" if kind == "Échange" else
                "Athénée Royal de Woluwe-Saint-Lambert", level=level, note=note)
    _insert(conn, "member_social_events", member_id=hugo, track="scolarite", date="2025-09-01",
            end_date="2026-06-30", kind="Année scolaire", title="1re secondaire",
            employer="Athénée Royal de Woluwe-Saint-Lambert", level="Secondaire inférieur", note="")

    # Langues (niveau CECRL).
    for member_id, language, cefr, certification, note in (
        (camille, "Français", "Langue maternelle", "", ""),
        (camille, "Anglais", "C1", "Cambridge CAE", ""),
        (camille, "Néerlandais", "B2", "Certificat Selor", ""),
        (thomas, "Français", "Langue maternelle", "", ""),
        (thomas, "Anglais", "B2", "", ""),
        (thomas, "Allemand", "B1", "", ""),
        (lea, "Français", "Langue maternelle", "", ""),
        (lea, "Anglais", "C1", "Cambridge Advanced", ""),
        (lea, "Néerlandais", "A2", "", ""),
        (lea, "Espagnol", "A2", "", "Cours depuis la 3e secondaire."),
        (hugo, "Français", "Langue maternelle", "", ""),
        (hugo, "Anglais", "A2", "", ""),
    ):
        _insert(conn, "member_languages", member_id=member_id, language=language, cefr_level=cefr,
                certification=certification, note=note)

    # ---- Comptes --------------------------------------------------------
    def account(name: str, account_type: str, balance: float, member_id: int | None, bank: str,
                position: int, **extra) -> int:
        return _insert(conn, "savings_accounts", name=name, bank=bank, member_id=member_id,
                       account_type=account_type, balance=balance, target=extra.get("target"),
                       invested=extra.get("invested"), notes=extra.get("notes", ""),
                       account_number=extra.get("account_number", ""),
                       status=extra.get("status", "Actif"),
                       operations_account=extra.get("operations_account", 0),
                       default_operations_account=extra.get("default_operations_account", 0),
                       active=1, position=position)

    caution = account("Épargne nantie (caution)", "Épargne", 2500, thomas, "KBC", 4,
                      notes="Caution locative nantie — libération soumise à l’accord de la banque.",
                      status="Gelé")
    precaution = account("Épargne de précaution", "Épargne", 12400, None, "Belfius", 1, target=15000,
                         notes="Trois mois de dépenses — ne pas toucher sauf imprévu.")
    renovation = account("Réserve rénovation", "Compte spécial", 8500, None, "Belfius", 2, target=16000,
                         notes="Épargne dédiée au projet de rénovation de la cuisine.")
    voiture_reserve = account("Projet : Voiture électrique", "Compte spécial", 4500, None, "Belfius", 3,
                              target=20000, notes="Compte dédié au projet « Voiture électrique ».")
    camille_savings = account("Épargne Camille", "Épargne", 7800, camille, "ING", 1, target=12000)
    thomas_savings = account("Épargne Thomas", "Épargne", 18200, thomas, "KBC", 1)
    account("Portefeuille actions Belgique", "Compte titre", 24500, thomas, "Bolero", 2, invested=19800,
            notes="Dividendes réinvestis.")
    account("Mandat géré", "Gestion discrétionnaire", 86000, thomas, "KBC Private", 3, invested=72000,
            notes="Mandat confié à KBC Private — toute sortie exige une demande écrite.")
    account("Compte courant professionnel", "Compte courant", 6120, thomas, "KBC", 0)
    account("Compte courant Camille", "Compte courant", 2350, camille, "ING", 0)
    account("Compte courant Hugo", "Compte courant", 320, hugo, "ING", 0, notes="Argent de poche et anniversaires.")
    account("Compte courant Léa", "Compte courant", 540, lea, "ING", 0)

    # ---- Biens ----------------------------------------------------------
    maison = _insert(
        conn, "properties", member_id=camille, name="Maison familiale", address="12 avenue des Églises, 1180 Uccle",
        origin="Achat", property_type="Maison", purchase_value=520000, current_value=610000, state="Bon",
        has_loan=1, loan_start="2016-06-15", loan_end="2036-06-15", loan_amount=380000, loan_monthly=1950.70,
        notes="Rénovée en 2021 (toiture et chaudière).", surface_m2=165, bedrooms=4, facades=3,
        land_area_m2=420, land_depth=0, land_length=0, land_width=0, land_status="", floor_number="",
        occupancy="Résidence principale", lease_type="", rent_amount=None, rent_charges=None, rent_account="",
        cadastral_income=2150, solar_panels=1, garage=1, pool=0, pool_type="", cellar=1, peb="C",
        energy_sources=json.dumps(["Gaz", "Électricité"], ensure_ascii=False), standing="Élevé",
        equipped_kitchen=1, garage_area_m2=22, cellar_area_m2=14, parking_area_m2=0,
        annexes="Jardin 180 m², terrasse couverte", purchase_year=2016,
        latitude=50.8000, longitude=4.3450, commune_name="Uccle", nis_code="21009", market_json="", active=1,
    )
    appartement = _insert(
        conn, "properties", member_id=camille, name="Appartement meublé — Liège",
        address="45 rue Sainte-Marguerite, 4000 Liège", origin="Achat", property_type="Appartement",
        purchase_value=185000, current_value=215000, state="Bon", has_loan=1, loan_start="2019-05-01",
        loan_end="2039-05-01", loan_amount=120000, loan_monthly=720.00,
        notes="Bail en cours depuis septembre 2023.", surface_m2=78, bedrooms=2, facades=1,
        land_area_m2=0, land_depth=0, land_length=0, land_width=0, land_status="", floor_number="3",
        occupancy="En location", lease_type="Bail de résidence principale (9 ans)", rent_amount=850,
        rent_charges=45, rent_account="Compte courant du ménage", cadastral_income=1450,
        solar_panels=0, garage=0, pool=0, pool_type="", cellar=1, peb="D",
        energy_sources=json.dumps(["Électricité"], ensure_ascii=False), standing="Normal",
        equipped_kitchen=1, garage_area_m2=0, cellar_area_m2=6, parking_area_m2=0, annexes="",
        purchase_year=2019, latitude=50.6326, longitude=5.5797, commune_name="Liège", nis_code="62063",
        market_json="", active=1,
    )
    garage = _insert(
        conn, "properties", member_id=camille, name="Garage — Namur", address="8 rue de Bruxelles, 5000 Namur",
        origin="Achat", property_type="Garage", purchase_value=22000, current_value=26000, state="Bon",
        has_loan=0, loan_start="", loan_end="", loan_amount=None, loan_monthly=None, notes="",
        surface_m2=18, bedrooms=0, facades=0, land_area_m2=0, land_depth=0, land_length=0, land_width=0,
        land_status="", floor_number="", occupancy="En location", lease_type="Bail de garage (1 an)",
        rent_amount=75, rent_charges=0, rent_account="Compte courant du ménage", cadastral_income=120,
        solar_panels=0, garage=0, pool=0, pool_type="", cellar=0, peb="", energy_sources="", standing="",
        equipped_kitchen=0, garage_area_m2=0, cellar_area_m2=0, parking_area_m2=0, annexes="",
        purchase_year=2021, latitude=50.4669, longitude=4.8675, commune_name="Namur", nis_code="92094",
        market_json="", active=1,
    )
    # Terrain fictif complet (Lot 3) : cadastre, plan de secteur en % et m²,
    # parcelle réservée, inondable, raccordements, actes — tout est fictif,
    # consigné avec source et date, sans conclusion juridique.
    terrain_detail = {
        "cadastre": {"division": "Namur 2e division (fictif)", "section": "C",
                     "parcel_number": "456", "exponent": "B",
                     "capakey": "92094C0456/00B000", "cadastral_area_m2": 1980,
                     "nature": "Terrain à bâtir", "surveyor": "Géomètre fictif",
                     "survey_date": f"{year - 1}-05-12", "division_project": "inconnu",
                     "source": "Cadastre fictif", "checked_at": f"{year - 1}-06-01",
                     "note": "Données fictives de démonstration."},
        "urbanisme": {"zones": [{"kind": "Habitat", "pct": 60, "area_m2": 1200, "note": "Avant du terrain"},
                                {"kind": "Agricole", "pct": 40, "area_m2": 800, "note": "Arrière du terrain"}],
                      "flood_level": "faible", "flood_source": "Géoportail fictif",
                      "flood_checked_at": f"{year - 1}-06-01",
                      "landscape_interest": "inconnu", "reservation_zone": "non",
                      "redevelopment_site": "non", "natura2000": "non",
                      "water_protection": "inconnu", "classified_nearby": "non",
                      "preemption_right": "inconnu", "polluted_soil": "inconnu",
                      "remarkable_trees": "oui", "power_line": "",
                      "communal_scheme": "Guide communal fictif",
                      "communal_rules": "Recul avant fictif de 5 m, hauteur fictive max 9 m.",
                      "permit_number": "", "permit_date": "", "permit_object": "",
                      "permit_expiry": "", "certificate_kind": "Certificat d'urbanisme n°1",
                      "certificate_date": f"{year - 1}-07-01",
                      "certificate_summary": "Conclusion fictive consignée telle quelle.",
                      "official_opinion": "", "official_opinion_date": "",
                      "source": "Géoportail fictif", "checked_at": f"{year - 1}-06-01", "note": ""},
        "terrain": {"buildable_area_m2": 1200, "buildable_pct": 60,
                    "reserved_parcel": "Les 60 premiers mètres fictifs depuis la rue",
                    "reserved_depth_m": 60, "reserved_width_m": 20,
                    "green_area_m2": 800, "green_pct": 40,
                    "green_use": "Prairie fictive, à vendre séparément ou jardin",
                    "dwellings_possible": 2, "division_possible": "inconnu",
                    "price_per_m2_buildable": 120, "price_per_m2_green": 10,
                    "value_source": "Estimation fictive", "value_date": f"{year - 1}-06-15",
                    "source": "Estimation fictive", "checked_at": f"{year - 1}-06-15", "note": "",
                    "value_buildable": 144000, "value_green": 8000},
        "raccordements": {
            "eau": {"state": "raccordable_rue", "distance_m": None, "operator": "SWDE (fictif)",
                    "estimated_cost": 1500, "sewer_kind": "", "note": ""},
            "egouttage": {"state": "raccordable_extension", "distance_m": 80,
                          "operator": "Commune fictive", "estimated_cost": 9000,
                          "sewer_kind": "Égout public",
                          "note": "Extension fictive à charge de l'acheteur."},
            "electricite": {"state": "raccordable_rue", "distance_m": None,
                            "operator": "ORES (fictif)", "estimated_cost": 1200,
                            "sewer_kind": "", "note": ""},
            "gaz": {"state": "non_raccordable", "distance_m": None, "operator": "",
                    "estimated_cost": None, "sewer_kind": "", "note": ""},
            "telecom": {"state": "inconnu", "distance_m": None, "operator": "",
                        "estimated_cost": None, "sewer_kind": "", "note": ""},
            "voirie": {"state": "raccorde", "distance_m": None, "operator": "",
                       "estimated_cost": None, "sewer_kind": "", "note": "Accès fictif à rue."}},
        "actes": {"deed_notary": "Notaire fictif", "deed_date": f"{year - 6}-03-15",
                  "deed_reference": "Répertoire fictif 1234", "servitudes": [
                      {"kind": "Passage", "direction": "Passive (à charge du bien)",
                       "other_fund": "Parcelle fictive voisine",
                       "deed_source": "Acte fictif", "note": ""}],
                  "indivision": "non", "indivision_note": "", "mortgage": "non",
                  "mortgage_note": "", "farm_lease": "non", "farm_lease_occupant": "",
                  "farm_lease_end": "", "land_rental": "",
                  "source": "Acte fictif", "checked_at": f"{year - 1}-06-01", "note": ""},
        "travaux": [], "external_owners": [], "notes_by_section": {},
    }
    terrain = _insert(
        conn, "properties", member_id=camille, name="Terrain fictif — rue des Prés",
        address="Rue des Prés 12, 5000 Namur", origin="Héritage/Succession",
        property_type="Terrain", purchase_value=90000, current_value=152000, state="Bon",
        has_loan=0, loan_start="", loan_end="", loan_amount=None, loan_monthly=None,
        notes="Terrain fictif de démonstration (Lot 3).", surface_m2=2000, bedrooms=0,
        land_length=100, land_width=20, land_depth=100, land_status="À bâtir",
        floor_number="", occupancy="", lease_type="", rent_amount=None, rent_charges=None,
        rent_account="", cadastral_income=85, land_area_m2=0, solar_panels=0, garage=0,
        pool=0, pool_type="", cellar=0, peb="", energy_sources="", standing="",
        equipped_kitchen=0, garage_area_m2=0, cellar_area_m2=0, parking_area_m2=0,
        annexes="", purchase_year=year - 6, latitude=50.4669, longitude=4.8675,
        commune_name="Namur", nis_code="92094", market_json="", active=1,
        street="Rue des Prés", house_number="12", postal_code="5000", locality="Namur",
        country="Belgique", geo_source="manuel", geo_precision="adresse",
        geo_checked_at=f"{year - 1}-06-01", geo_provider="",
        origin_date=f"{year - 6}-03-15", succession_value=90000,
        current_value_date=f"{year - 1}-06-15", current_value_source="Estimation propre",
        cadastral_notified_at=f"{year - 6}-04-01", cadastral_indexed="oui",
        detail_json=json.dumps(terrain_detail, ensure_ascii=False),
    )
    # Maison et appartement : technique, PEB daté, copropriété fictifs.
    conn.execute(
        "UPDATE properties SET street='Avenue des Églises', house_number='12', "
        "postal_code='1180', locality='Uccle', geo_source='manuel', "
        "geo_precision='adresse', geo_checked_at=?, current_value_date=?, "
        "current_value_source='Estimation propre', construction_year=1998, "
        "peb_value_kwh=180, peb_date=?, peb_expiry=?, peb_certifier='Certificateur fictif', "
        "heating_type='Chaudière gaz', heating_year=2019, roof_year=2021, "
        "roof_material='Tuiles', electrical_date=?, electrical_state='Conforme' WHERE id=?",
        (f"{year - 1}-01-10", f"{year - 1}-01-10", f"{year - 2}-03-01",
         f"{year + 8}-03-01", f"{year - 3}-06-01", maison))
    conn.execute(
        "UPDATE properties SET street='Rue Sainte-Marguerite', house_number='45', "
        "postal_code='4000', locality='Liège', geo_source='manuel', "
        "geo_precision='adresse', geo_checked_at=?, current_value_date=?, "
        "current_value_source='Estimation propre', construction_year=1975, "
        "peb_value_kwh=320, peb_date=?, peb_expiry=?, heating_type='Collectif (copropriété)', "
        "copro_name='Résidence fictive Les Tilleuls', copro_shares_num=125, "
        "copro_shares_den=1000, copro_lots='Lot fictif 12, cave 4', "
        "syndic_name='Syndic fictif', syndic_email='syndic@example.be', "
        "copro_reserve_fund=18500, copro_working_fund=3200, "
        "copro_monthly_provision=145, copro_last_ag_date=?, "
        "copro_planned_works='Toiture fictive votée, appel de fonds à venir.' WHERE id=?",
        (f"{year - 1}-02-01", f"{year - 1}-02-01", f"{year - 4}-05-01",
         f"{year + 6}-05-01", f"{year - 1}-11-20", appartement))
    for property_id in (maison, appartement, garage, terrain):
        for member_id, share in ((camille, 50), (thomas, 50)):
            _insert(conn, "property_owners", property_id=property_id,
                    member_id=member_id, share_pct=share,
                    right_type="Pleine propriété")
    # Registre documents fictif (aucun fichier hébergé) + valorisations.
    for property_id, doc_type, title, location, doc_date, expiry in (
        (terrain, "Acte de succession/donation", "Acte fictif du terrain",
         "Classeur fictif Patrimoine", f"{year - 6}-03-15", ""),
        (terrain, "Certificat d'urbanisme", "Certificat fictif n°1",
         "Classeur fictif Patrimoine", f"{year - 1}-07-01", f"{year + 1}-07-01"),
        (maison, "Certificat PEB", "PEB fictif maison", "Classeur fictif Maison",
         f"{year - 2}-03-01", f"{year + 8}-03-01"),
        (appartement, "Acte de base / règlement de copropriété",
         "Acte de base fictif", "Chez le syndic fictif", f"{year - 10}-01-15", ""),
        (appartement, "Bail signé", "Bail fictif appartement",
         "Classeur fictif Locations", f"{year - 3}-09-01", ""),
    ):
        _insert(conn, "property_documents", property_id=property_id, doc_type=doc_type,
                title=title, reference="Référence fictive", location=location,
                doc_date=doc_date, expiry_date=expiry,
                summary="Document fictif de démonstration.",
                informed_person="Camille et Thomas (fictifs)")
    for property_id, value, value_date, source in (
        (terrain, 120000, f"{year - 3}-06-15", "Estimation propre"),
        (terrain, 152000, f"{year - 1}-06-15", "Estimation propre"),
        (maison, 580000, f"{year - 2}-01-10", "Estimation propre"),
        (maison, 610000, f"{year - 1}-01-10", "Estimation propre"),
    ):
        _insert(conn, "property_valuations", property_id=property_id, value=value,
                value_date=value_date, source=source, note="Valorisation fictive.")
    # Actif net historisé fictif (instantanés datés).
    for months_ago, net in ((12, 812000), (6, 845000), (1, 872000)):
        snap_year, snap_month = _shift(year, month, -months_ago)
        _insert(conn, "net_worth_snapshots",
                snapshot_date=f"{snap_year}-{snap_month:02d}-01",
                properties_value=net + 210000, accounts_value=180000,
                loans_remaining=390000, net_worth=net,
                detail_json="{}", note="Instantané fictif de démonstration.")

    # Baux : un bail actif (appartement), un bail terminé (historique), un bail de garage actif.
    _insert(conn, "property_tenancies", property_id=appartement, status="ended", first_name="Marc",
            last_name="Leclerc", birth_date="1985-07-22", marital_status="Célibataire", household_json="[]",
            start_date="2020-03-01", confidence=4, comment="Ancien locataire, parti à Bruxelles.",
            manager_type="Propriétaire", rent_due_day=5, rent_base=780, index_base=116.4, index_current=116.4,
            index_month="2020-03", auto_index=1, deposit_amount=1560, deposit_type="Compte bloqué (banque)",
            deposit_date="2020-03-01", end_date="2023-08-31", end_reason="Fin de bail",
            end_comment="Déménagement à Bruxelles.")
    bail_appartement = _insert(
        conn, "property_tenancies", property_id=appartement, status="current", first_name="Julie",
        last_name="Dubois", birth_date="1992-03-18", marital_status="Célibataire", household_json="[]",
        start_date="2023-09-01", confidence=5, comment="Locataire sérieuse, virement automatique le 5.",
        manager_type="Propriétaire", tenant_email="julie.dubois@example.be", tenant_phone="+32 471 22 33 44",
        rent_due_day=5, rent_base=850, rent_payable=None, index_base=118.5, index_current=121.2,
        index_month="2025-09", auto_index=1, deposit_amount=1700, deposit_type="Compte bloqué (banque)",
        deposit_date="2023-09-01",
    )
    bail_garage = _insert(
        conn, "property_tenancies", property_id=garage, status="current", first_name="Karim",
        last_name="Benali", birth_date="1979-11-30", marital_status="Marié", household_json="[]",
        start_date="2022-01-01", confidence=4, comment="", manager_type="Propriétaire",
        tenant_email="karim.benali@example.be", tenant_phone="+32 476 55 66 77", rent_due_day=1,
        rent_base=75, rent_payable=None, index_base=116.4, index_current=121.2, index_month="2025-01",
        auto_index=0, deposit_amount=150, deposit_type="Espèces", deposit_date="2022-01-01",
    )

    def due_date_for(period: str, day_number: int) -> str:
        year_p, month_p = int(period[:4]), int(period[5:7])
        last_day = calendar.monthrange(year_p, month_p)[1]
        return date(year_p, month_p, min(day_number, last_day)).isoformat()

    def rent_payments(property_id: int, tenancy_id: int, amount: float, due_day: int) -> None:
        """Douze mois de loyers : payés, un mois partiel et le mois en cours selon l’échéance."""
        for delta in range(11, -1, -1):
            py, pm = _shift(year, month, -delta)
            period = _period(py, pm)
            due = due_date_for(period, due_day)
            if due > today.isoformat():
                continue
            paid_date = (date.fromisoformat(due) + timedelta(days=1)).isoformat()
            if delta == 0:
                # Le loyer du mois en cours n’est pas encore reçu (échéance passée).
                continue
            if property_id == appartement and delta == 6:
                _insert(conn, "rent_payments", property_id=property_id, tenancy_id=tenancy_id, period=period,
                        due_date=due, expected_amount=amount, amount=600.0, paid_date=paid_date,
                        method="Virement", note="Acompte — solde promis le mois suivant.")
                continue
            _insert(conn, "rent_payments", property_id=property_id, tenancy_id=tenancy_id, period=period,
                    due_date=due, expected_amount=amount, amount=amount, paid_date=paid_date,
                    method="Virement", note="")

    rent_payments(appartement, bail_appartement, 850.0, 5)
    rent_payments(garage, bail_garage, 75.0, 1)

    # ---- Emprunts et renting --------------------------------------------
    def loan(label: str, loan_type: str, financing_type: str, lender: str, loan_number: str,
             member_id: int | None, property_id: int | None, purpose: str, principal: float,
             interest_rate: float, duration_months: int, start_date: str, first_payment_date: str,
             payment_day: int, monthly_payment: float, insurance_monthly: float, file_fees: float,
             notes: str = "", residual_value: float = 0.0, first_rent: float = 0.0, vat_rate: float = 0.0) -> int:
        return _insert(
            conn, "loans", label=label, loan_type=loan_type, financing_type=financing_type, lender=lender,
            loan_number=loan_number, member_id=member_id, property_id=property_id, purpose=purpose,
            principal=principal, interest_rate=interest_rate, duration_months=duration_months,
            start_date=start_date, first_payment_date=first_payment_date, payment_day=payment_day,
            monthly_payment=monthly_payment, residual_value=residual_value, first_rent=first_rent,
            vat_rate=vat_rate, insurance_monthly=insurance_monthly, file_fees=file_fees, notes=notes,
            active=1,
        )

    def loan_payments(loan_id: int, rows: list[dict], method: str = "Prélèvement") -> None:
        for row in rows:
            _insert(conn, "loan_payments", loan_id=loan_id, date=row["date"].isoformat(), amount=row["amount"],
                    capital_part=row["capital"], interest_part=row["interest"],
                    insurance_part=row.get("insurance", 0.0), fees_part=0.0, rent_part=row.get("rent", 0.0),
                    method=method, note=row.get("note", ""))

    # Crédit maison : 380 000 € sur 240 mois à 2,15 % depuis juillet 2016.
    taux_maison, mensualite_maison = 2.15, _annuity(380000, 2.15, 240)
    premiere_maison = date(2016, 7, 1)
    maison_loan = loan(
        "Crédit maison — Maison familiale", "Maison", "credit", "Belfius Banque", "2016-778899", thomas, maison,
        "Achat de la maison familiale à Uccle", 380000, taux_maison, 240, "2016-06-15", "2016-07-01", 1,
        mensualite_maison, 48.0, 3200.0, "Taux fixe — remboursement anticipé possible sans indemnité.",
    )
    echeances_maison = _amortization(380000, taux_maison, 240, premiere_maison,
                                     _months_between(premiere_maison, today), mensualite_maison)
    loan_payments(maison_loan, [
        {"date": item["date"], "amount": round(mensualite_maison + 48.0, 2), "capital": item["capital"],
         "interest": item["interest"], "insurance": 48.0}
        for item in echeances_maison
    ])

    # Crédit voiture : 28 000 € sur 60 mois à 4,49 % depuis avril 2024.
    premiere_voiture = date(2024, 4, 5)
    mensualite_voiture = _annuity(28000, 4.49, 60)
    voiture_loan = loan(
        "Crédit voiture — Peugeot 3008", "Voiture", "credit", "Cofidis", "COF-445566", camille, None,
        "Achat d’une voiture familiale d’occasion", 28000, 4.49, 60, "2024-03-10", "2024-04-05", 5,
        mensualite_voiture, 22.0, 250.0,
    )
    echeances_voiture = _amortization(28000, 4.49, 60, premiere_voiture,
                                      _months_between(premiere_voiture, today), mensualite_voiture)
    loan_payments(voiture_loan, [
        {"date": item["date"], "amount": round(mensualite_voiture + 22.0, 2), "capital": item["capital"],
         "interest": item["interest"], "insurance": 22.0}
        for item in echeances_voiture
    ])

    # Renting Tesla : 52 000 € sur 48 mois, valeur de rachat 21 000 €, premier loyer 6 500 €, loyer 790 €.
    premiere_rente = date(2025, 12, 1)
    _taux_renting, echeances_renting = _renting_schedule(52000, 790.0, 21000.0, 47, premiere_rente,
                                                         _months_between(premiere_rente, today))
    renting = loan(
        "Renting — Tesla Model Y", "Voiture", "renting", "Alphabet Lease Belgium", "AL-2025-0912", thomas, None,
        "Véhicule de société — leasing 48 mois", 52000, 0.0, 48, "2025-11-15", "2025-12-01", 1, 790.0,
        0.0, 0.0, "Premier loyer majoré, valeur de rachat de 21 000 € en fin de contrat.",
        residual_value=21000.0, first_rent=6500.0, vat_rate=21.0,
    )
    # Le premier loyer, hors capital, est enregistré comme part « premier loyer » (apport).
    _insert(conn, "loan_payments", loan_id=renting, date="2025-12-01", amount=6500.0, capital_part=0.0,
            interest_part=0.0, insurance_part=0.0, fees_part=0.0, rent_part=6500.0, method="Virement",
            note="Premier loyer (apport hors capital).")
    for item in echeances_renting:
        _insert(conn, "loan_payments", loan_id=renting, date=item["date"].isoformat(), amount=790.0,
                capital_part=item["capital"], interest_part=item["interest"], insurance_part=0.0,
                fees_part=0.0, rent_part=0.0, method="Prélèvement", note="")

    # Crédit travaux cuisine : 15 000 € sur 60 mois à 3,99 % depuis avril 2026.
    premiere_travaux = date(2026, 4, 1)
    mensualite_travaux = _annuity(15000, 3.99, 60)
    travaux_loan = loan(
        "Crédit travaux — rénovation cuisine", "Travaux / Rénovation", "credit", "Belfius Banque",
        "2026-112233", camille, maison, "Rénovation de la cuisine et de la salle de bains", 15000, 3.99, 60,
        "2026-03-01", "2026-04-01", 1, mensualite_travaux, 7.0, 150.0,
    )
    echeances_travaux = _amortization(15000, 3.99, 60, premiere_travaux,
                                      _months_between(premiere_travaux, today), mensualite_travaux)
    loan_payments(travaux_loan, [
        {"date": item["date"], "amount": round(mensualite_travaux + 7.0, 2), "capital": item["capital"],
         "interest": item["interest"], "insurance": 7.0}
        for item in echeances_travaux
    ])

    # ---- Opérations, récurrences et soldes mensuels ---------------------
    operations = account("Compte courant du ménage", "Compte courant", 0.0, None, "Belfius", 0,
                         operations_account=1, default_operations_account=1,
                         notes="Compte des opérations du ménage (salaire le 25).")

    transactions: list[dict] = []

    def add(day_value: date, kind: str, label: str, amount: float, category: str | None,
            origin: str = "", member: str = "", notes: str = "", transfer_to: int | None = None,
            validated: int = 1, allocations: list[tuple[str, float]] | None = None) -> None:
        if day_value > today:
            return
        entry = {
            "date": day_value.isoformat(), "kind": kind, "label": label, "amount": round(amount, 2),
            "origin": origin, "member": member, "notes": notes, "transfer_to": transfer_to,
            "validated": validated, "allocations": allocations or ([(category, round(amount, 2))] if category else []),
        }
        transactions.append(entry)

    energy_by_month = {1: 215, 2: 205, 3: 175, 4: 140, 5: 120, 6: 105, 7: 98, 8: 98, 9: 115, 10: 140, 11: 180, 12: 210}
    courses_by_month = {1: 540, 2: 495, 3: 520, 4: 480, 5: 510, 6: 525, 7: 560, 8: 545, 9: 505, 10: 530, 11: 515, 12: 610}

    months_total = 12 + (month - 1) + 1  # de janvier de l’année précédente à décembre de l’année en cours
    for index in range(months_total):
        y, m = _shift(previous_year, 1, index)

        def on(day_number: int) -> date:
            return _date(y, m, day_number)

        # Revenus
        add(on(25), "income", "Salaire Camille", 2650, "Salaire", origin="AXA Banque Belgique",
            member="Camille Renard")
        add(on(28), "income", "Honoraires Thomas", 3700, "Salaire", origin="Atelier Renard — Architectes",
            member="Thomas Renard", notes="Facturation du mois.")
        add(on(5), "income", "Loyer appartement Liège", 850, "Location", origin="Appartement meublé — Liège",
            member="", notes="Virement de Julie Dubois.")
        add(on(1), "income", "Loyer garage Namur", 75, "Location", origin="Garage — Namur")

        # Crédits et loyer mensuel
        add(on(1), "expense", "Crédit maison", mensualite_maison, "Crédit", origin="Belfius Banque")
        if (y, m) >= (2024, 4):
            add(on(5), "expense", "Crédit voiture", mensualite_voiture, "Crédit", origin="Cofidis")
        if (y, m) >= (2025, 12):
            add(on(1), "expense", "Renting Tesla", 790.0, "Crédit", origin="Alphabet Lease Belgium",
                notes="Loyer mensuel HTVA.")
        if (y, m) >= (2026, 4):
            add(on(1), "expense", "Crédit travaux cuisine", mensualite_travaux, "Crédit", origin="Belfius Banque")

        # Charges mensuelles
        add(on(3), "expense", "Abonnements numériques", 32, "Loisirs", origin="Netflix, Spotify")
        add(on(8), "expense", "Énergie — Luminus", energy_by_month[m], "Énergie", origin="Luminus")
        add(on(12), "expense", "Assurances — Ethias", 128, "Assurances", origin="Ethias",
            notes="Auto, incendie et familiale.")
        add(on(15), "expense", "Mutuelle — Solidaris", 45, "Santé", origin="Solidaris")
        if m == 11:
            add(on(20), "expense", "Courses & droguerie", courses_by_month[m], None, origin="Delhaize",
                allocations=[("Courses", 480.0), ("Entretien", round(courses_by_month[m] - 480.0, 2))])
        else:
            add(on(20), "expense", "Courses", courses_by_month[m], "Courses", origin="Delhaize")
        add(on(20), "expense", "Transport — abonnement & carburant", 170, "Transport", origin="STIB, Total",
            allocations=[("Transport", 170.0)])
        if m not in (7, 8):
            add(on(20), "expense", "École — repas & activités", 80, "École",
                origin="Athénée Royal de Woluwe-Saint-Lambert")
        add(on(22), "expense", "Loisirs & sport", 95, "Loisirs", origin="Basic-Fit, cinéma")
        add(on(22), "expense", "Cours de danse Léa", 110, "Activités", origin="École de danse Étoile")
        add(on(28), "expense", "Entretien & petits travaux", 60, "Entretien", origin="Brico")

        # Virement mensuel vers l’épargne (transfert interne).
        add(on(26), "transfer", "Épargne mensuelle", 300, None, notes="Virement automatique vers l’épargne.",
            transfer_to=precaution)

        # Événements ponctuels selon le mois.
        if m in (1, 4, 7, 10):
            add(on(15), "expense", "Précompte professionnel (trimestre)", 1850, "Impôts", origin="SPF Finances",
                member="Thomas Renard")
        if m == 2:
            add(on(10), "income", "Remboursement impôts", 640, "Remboursement", origin="SPF Finances")
        if m == 3:
            add(on(14), "expense", "Réparation voiture", 310, "Entretien", origin="Garage Peugeot",
                notes="Plaquettes et disques avant.")
        if m == 4:
            add(on(18), "expense", "Week-end à Rome", 1020, "Voyages", origin="Voyage à Rome",
                notes="Vols, hôtel et repas.")
        if m == 5:
            add(on(25), "income", "Pécule de vacances Camille", 2438, "Salaire", origin="AXA Banque Belgique",
                member="Camille Renard", notes="Double pécule de vacances (92 % d’un salaire).")
        if m == 6:
            add(on(10), "expense", "Dentiste Léa", 180, "Santé", origin="Cabinet dentaire du Parc")
            add(on(20), "income", "Remboursement mutualité", 120, "Remboursement", origin="Solidaris")
        if m == 7:
            add(on(12), "expense", "Été en Bretagne", 2180, "Voyages", origin="Voyage en Bretagne",
                notes="Gîte, trajets et activités.")
        if m == 8:
            add(on(12), "expense", "Fournitures scolaires", 165, "École", origin="Vanier")
        if m == 12:
            add(on(20), "income", "Prime de fin d’année (13e mois)", 2650, "Salaire",
                origin="AXA Banque Belgique", member="Camille Renard", notes="13e mois complet.")
            add(on(10), "expense", "Cadeaux de Noël", 380, "Famille", origin="Famille")
            add(on(18), "expense", "Acompte séjour au ski", 1400, "Voyages", origin="Séjour au ski — Tignes")
            add(on(20), "expense", "Acompte voyage au Japon", 1200, "Voyages", origin="Voyage au Japon",
                notes="Acompte versé à l’agence.")

    # ---- Opérations planifiées, encore « à valider » ---------------------
    # Le mois budgétaire court du jour pivot (25) au 24 du mois suivant : les dates
    # postérieures au pivot ne sont pas encore passées, elles restent donc à valider.
    next_year, next_month = _shift(year, month, 1)

    def plan(day_value: date, kind: str, label: str, amount: float, category: str, origin: str = "",
             member: str = "", transfer_to: int | None = None) -> None:
        transaction_id = _insert(
            conn, "transactions", date=day_value.isoformat(), kind=kind, label=label, origin=origin,
            member=member, amount=float(amount), notes="", account_id=operations,
            transfer_account_id=transfer_to, validated=0,
            imputation_month=_imputation(day_value, pivot), next_month=0)
        if category:
            _insert(conn, "allocations", transaction_id=transaction_id, category=category,
                    amount=round(float(amount), 2))

    plan(_date(year, month, 25), "income", "Salaire Camille", 2650, "Salaire",
         origin="AXA Banque Belgique", member="Camille Renard")
    plan(_date(year, month, 28), "income", "Honoraires Thomas", 3700, "Salaire",
         origin="Atelier Renard — Architectes", member="Thomas Renard")
    plan(_date(next_year, next_month, 1), "income", "Loyer garage Namur", 75, "Location",
         origin="Garage — Namur")
    plan(_date(next_year, next_month, 5), "income", "Loyer appartement Liège", 850, "Location",
         origin="Appartement meublé — Liège")
    plan(_date(next_year, next_month, 1), "expense", "Crédit maison", mensualite_maison, "Crédit",
         origin="Belfius Banque")
    plan(_date(next_year, next_month, 1), "expense", "Renting Tesla", 790, "Crédit",
         origin="Alphabet Lease Belgium")
    plan(_date(next_year, next_month, 5), "expense", "Crédit voiture", mensualite_voiture, "Crédit",
         origin="Cofidis")
    plan(_date(next_year, next_month, 10), "expense", "Énergie — acompte", 210, "Énergie", origin="Engie")
    plan(_date(next_year, next_month, 12), "expense", "Courses du mois", 480, "Courses", origin="Delhaize")
    plan(_date(next_year, next_month, 20), "expense", "Assurance incendie — échéance annuelle", 520,
         "Assurances", origin="Ethias")
    plan(_date(next_year, next_month, 20), "expense", "Acompte voyage au Japon (2e versement)", 1500,
         "Voyages", origin="Voyage au Japon")
    plan(_date(next_year, next_month, 24), "transfer", "Épargne mensuelle", 300, "",
         origin="Épargne de précaution", transfer_to=precaution)

    # Le mois budgétaire en cours bascule sur le mois suivant dès le jour pivot :
    # à partir de ce jour, le foyer a déjà saisi son mois. Le mois qui vient de se
    # terminer (mois -1) et le début du mois en cours reçoivent donc leurs opérations
    # confirmées : les tendances de l’assistant budget ont ainsi des chiffres réels.
    if today.day >= pivot:
        current_label_year, current_label_month = _shift(year, month, 1)

        def label_start(label_year: int, label_month: int):
            """Fonction d’accès aux dates d’un mois budgétaire (offset 0 = jour pivot)."""
            first = date(label_year, label_month,
                         min(pivot, calendar.monthrange(label_year, label_month)[1]))
            return lambda offset: first + timedelta(days=offset)

        previous_day = label_start(year, month)
        current_day = label_start(current_label_year, current_label_month)

        def confirmed(day_value: date, kind: str, label: str, amount: float, category: str | None,
                      origin: str = "", member: str = "", transfer_to: int | None = None,
                      notes: str = "") -> None:
            transactions.append({
                "date": day_value.isoformat(), "kind": kind, "label": label, "amount": round(amount, 2),
                "origin": origin, "member": member, "notes": notes, "transfer_to": transfer_to,
                "validated": 1,
                "allocations": [(category, round(amount, 2))] if category else [],
            })

        # Mois précédent : le salaire du jour pivot vient déjà de la boucle mensuelle.
        confirmed(previous_day(1), "transfer", "Épargne mensuelle", 300, None, transfer_to=precaution)
        confirmed(previous_day(3), "income", "Honoraires Thomas", 3700, "Salaire",
                  origin="Atelier Renard — Architectes", member="Thomas Renard")
        confirmed(previous_day(7), "income", "Loyer garage Namur", 75, "Location", origin="Garage — Namur")
        confirmed(previous_day(7), "expense", "Crédit maison", mensualite_maison, "Crédit",
                  origin="Belfius Banque")
        confirmed(previous_day(7), "expense", "Renting Tesla", 790.0, "Crédit",
                  origin="Alphabet Lease Belgium")
        confirmed(previous_day(9), "expense", "Abonnements numériques", 32, "Loisirs",
                  origin="Netflix, Spotify")
        confirmed(previous_day(11), "income", "Loyer appartement Liège", 850, "Location",
                  origin="Appartement meublé — Liège")
        confirmed(previous_day(11), "expense", "Crédit voiture", mensualite_voiture, "Crédit",
                  origin="Cofidis")
        confirmed(previous_day(14), "expense", "Énergie — Luminus", 210, "Énergie", origin="Luminus")
        confirmed(previous_day(18), "expense", "Assurances — Ethias", 128, "Assurances", origin="Ethias",
                  notes="Auto, incendie et familiale.")
        confirmed(previous_day(21), "expense", "Mutuelle — Solidaris", 45, "Santé", origin="Solidaris")
        confirmed(previous_day(26), "expense", "Courses", 515, "Courses", origin="Delhaize")
        confirmed(previous_day(26), "expense", "Transport — abonnement & carburant", 170, "Transport",
                  origin="STIB, Total")
        confirmed(previous_day(26), "expense", "École — repas & activités", 80, "École",
                  origin="Athénée Royal de Woluwe-Saint-Lambert")
        confirmed(previous_day(28), "expense", "Loisirs & sport", 95, "Loisirs",
                  origin="Basic-Fit, cinéma")
        confirmed(previous_day(28), "expense", "Cours de danse Léa", 110, "Activités",
                  origin="École de danse Étoile")
        confirmed(previous_day(30), "expense", "Entretien & petits travaux", 60, "Entretien", origin="Brico")

        # Mois en cours : le foyer vient d’y saisir son salaire et ses charges fixes.
        confirmed(current_day(0), "income", "Salaire Camille", 2650, "Salaire",
                  origin="AXA Banque Belgique", member="Camille Renard")
        confirmed(current_day(1), "transfer", "Épargne mensuelle", 300, None, transfer_to=precaution)
        confirmed(current_day(3), "income", "Honoraires Thomas", 3700, "Salaire",
                  origin="Atelier Renard — Architectes", member="Thomas Renard")
        confirmed(current_day(7), "income", "Loyer garage Namur", 75, "Location", origin="Garage — Namur")
        confirmed(current_day(7), "expense", "Crédit maison", mensualite_maison, "Crédit",
                  origin="Belfius Banque")
        confirmed(current_day(7), "expense", "Renting Tesla", 790.0, "Crédit",
                  origin="Alphabet Lease Belgium")
        confirmed(current_day(11), "income", "Loyer appartement Liège", 850, "Location",
                  origin="Appartement meublé — Liège")
        confirmed(current_day(11), "expense", "Crédit voiture", mensualite_voiture, "Crédit",
                  origin="Cofidis")

    # Insertion chronologique des opérations passées et calcul des soldes mensuels.
    transactions.sort(key=lambda item: (item["date"], item["kind"]))
    flow: dict[str, dict[str, float]] = {}

    def flow_for(period: str) -> dict[str, float]:
        return flow.setdefault(period, {"income": 0.0, "expense": 0.0, "transfer_out": 0.0})

    for entry in transactions:
        transaction_id = _insert(
            conn, "transactions", date=entry["date"], kind=entry["kind"], label=entry["label"],
            origin=entry["origin"], member=entry["member"], amount=entry["amount"], notes=entry["notes"],
            account_id=operations, transfer_account_id=entry["transfer_to"], validated=entry["validated"],
            imputation_month=_imputation(date.fromisoformat(entry["date"]), pivot),
        )
        for category, amount in entry["allocations"]:
            _insert(conn, "allocations", transaction_id=transaction_id, category=category,
                    amount=round(float(amount), 2))
        period = _imputation(date.fromisoformat(entry["date"]), pivot)
        bucket = flow_for(period)
        if entry["kind"] == "income":
            bucket["income"] += entry["amount"]
        elif entry["kind"] == "expense":
            bucket["expense"] += entry["amount"]
        else:  # transfert sortant du compte des opérations
            bucket["transfer_out"] += entry["amount"]

    # Solde de départ au 1er janvier de l’année précédente, puis mois par mois.
    opening = 3600.0
    for index in range(months_total + 1):
        y, m = _shift(previous_year, 1, index)
        if y <= year:
            _insert(conn, "month_balances", year=y, month=m, opening_balance=round(opening, 2))
        bucket = flow.get(_period(y, m), {"income": 0.0, "expense": 0.0, "transfer_out": 0.0})
        opening = round(opening + bucket["income"] - bucket["expense"] - bucket["transfer_out"], 2)
    # Le solde du compte des opérations reflète le solde du mois en cours.
    conn.execute("UPDATE savings_accounts SET balance=? WHERE id=?", (round(opening, 2), operations))

    # ---- Pointage et jalon de solde (démonstration) ---------------------
    # Jalon confirmé il y a 40 jours sur le compte des opérations : les
    # opérations validées jusqu'à cette date sont « rapprochées », celles
    # des semaines suivantes « pointées », les plus récentes restent en
    # « saisie ». Le solde bancaire du jalon est construit pour laisser un
    # écart de rapprochement de 37,42 € à expliquer dans l'écran Comptes.
    milestone_date = today - timedelta(days=40)
    pointed_limit = today - timedelta(days=7)
    pointed_total = 0.0
    for entry in transactions:
        entry_date = date.fromisoformat(entry["date"])
        if not entry["validated"] or entry_date > pointed_limit:
            continue
        signed = entry["amount"] if entry["kind"] == "income" else -entry["amount"]
        if milestone_date < entry_date <= pointed_limit:
            pointed_total = round(pointed_total + signed, 2)
    bank_balance = round(opening - pointed_total - 37.42, 2)
    milestone_id = _insert(
        conn, "account_balance_milestones", account_id=operations,
        date=milestone_date.isoformat(), bank_balance=bank_balance,
        source="extrait", note="Extrait bancaire fictif de démonstration.",
        confirmed=1, confirmed_at=milestone_date.isoformat())
    conn.execute(
        "UPDATE transactions SET pointage_status='rapprochee', "
        "pointage_milestone_id=?, pointed_at=? "
        "WHERE account_id=? AND validated=1 AND date<=?",
        (milestone_id, milestone_date.isoformat(), operations,
         milestone_date.isoformat()))
    conn.execute(
        "UPDATE transactions SET pointage_status='pointee', pointed_at=? "
        "WHERE account_id=? AND validated=1 AND date>? AND date<=?",
        (pointed_limit.isoformat(), operations, milestone_date.isoformat(),
         pointed_limit.isoformat()))

    # ---- Import bancaire CSV fictif (journal + règle) -------------------
    # La démo reste en lecture seule : l'aperçu d'import y est possible,
    # l'écriture refusée. Le journal montre un lot fictif déjà appliqué et
    # une règle de catégorisation inspectable.
    try:
        _insert(conn, "categorization_rules", pattern="Luminus", field="counterparty",
                kind="expense", category="Énergie", member="", origin="Luminus",
                account_id=None, amount_min=None, amount_max=None, active=1, hits=12)
        _insert(conn, "categorization_rules", pattern="Solidaris", field="any",
                kind="expense", category="Santé", member="", origin="Solidaris",
                account_id=None, amount_min=None, amount_max=None, active=1, hits=6)
        _insert(conn, "bank_import_batches", account_id=operations,
                filename="extrait-fictif.csv", fingerprint="demo",
                delimiter=";", mapping_json="{}", status="applied",
                lines_total=24, created_count=18, ignored_count=3,
                merged_count=2, transfer_count=1, recurrence_count=0,
                milestone_id=milestone_id,
                note="Lot fictif de démonstration.")
    except Exception:
        pass

    # Récurrences (modèles) : elles ne sont pas générées, elles servent de bibliothèque.
    for kind, label, category, origin, member, amount, day_number, auto, notes in (
        ("income", "Salaire Camille", "Salaire", "AXA Banque Belgique", "Camille Renard", 2650, 25, 1, ""),
        ("income", "Honoraires Thomas", "Salaire", "Atelier Renard — Architectes", "Thomas Renard", 3700, 28, 1,
         "Facturation mensuelle."),
        ("income", "Loyer appartement Liège", "Location", "Appartement meublé — Liège", "", 850, 5, 1, ""),
        ("income", "Loyer garage Namur", "Location", "Garage — Namur", "", 75, 1, 1, ""),
        ("expense", "Crédit maison", "Crédit", "Belfius Banque", "", mensualite_maison, 1, 1, ""),
        ("expense", "Crédit voiture", "Crédit", "Cofidis", "", mensualite_voiture, 5, 1, ""),
        ("expense", "Renting Tesla", "Crédit", "Alphabet Lease Belgium", "", 790, 1, 1, "Loyer HTVA."),
        ("expense", "Énergie — Luminus", "Énergie", "Luminus", "", 165, 8, 1, "Montant variable selon la saison."),
        ("expense", "Assurances — Ethias", "Assurances", "Ethias", "", 128, 12, 1, ""),
        ("expense", "Mutuelle — Solidaris", "Santé", "Solidaris", "", 45, 15, 1, ""),
        ("expense", "Abonnements numériques", "Loisirs", "Netflix, Spotify", "", 32, 3, 1, ""),
    ):
        _insert(conn, "recurring", kind=kind, label=label, category=category, origin=origin, member=member,
                amount=float(amount), cadence="monthly", day=day_number, once_date="", auto=auto,
                account_id=operations, active=1, notes=notes, allocations_json="")
    _insert(conn, "recurring", kind="expense", label="Assurance incendie — échéance annuelle",
            category="Assurances", origin="Ethias", member="", amount=520.0, cadence="once",
            day=_date(next_year, next_month, 15).day, once_date=_date(next_year, next_month, 15).isoformat(),
            auto=0, account_id=operations, active=1, notes="Modèle ponctuel (date unique).", allocations_json="")

    # ---- Projets --------------------------------------------------------
    def project(label: str, category: str, member_id: int | None, objective: str, budget: float,
                spent: float, priority: str, start_date: str, target_date: str, status: str,
                notes: str = "", started_at: str = "", paused_at: str = "", ended_at: str = "",
                stop_reason: str = "") -> int:
        return _insert(
            conn, "household_projects", label=label, category=category, member_id=member_id,
            objective=objective, budget=budget, spent=spent, priority=priority, start_date=start_date,
            target_date=target_date, overshoot_pct=10, status=status, notes=notes, started_at=started_at,
            paused_at=paused_at, ended_at=ended_at, stop_reason=stop_reason,
        )

    def steps(project_id: int, rows: list[tuple[str, str, float, int, str]]) -> None:
        for position, (label, due_date, amount, done, note) in enumerate(rows, 1):
            _insert(conn, "project_steps", project_id=project_id, label=label, due_date=due_date,
                    amount=amount, done=done, note=note, position=position)

    def events(project_id: int, rows: list[tuple[str, str, str, str]]) -> None:
        for action, status, event_date, note in rows:
            _insert(conn, "project_events", project_id=project_id, action=action, status=status,
                    date=event_date, note=note)

    def link(project_id: int, kind: str, entity_id: int, label: str) -> None:
        _insert(conn, "project_links", project_id=project_id, kind=kind, entity_id=entity_id, label=label)

    cuisine = project(
        "Rénovation de la cuisine", "Privé", None, "Remplacer la cuisine et la salle de bains des enfants",
        24000, 8500, "Haute", "2026-02-01", "2027-06-30", "En cours",
        notes="Cuisiniste : Atelier Bois & Co. Plomberie à revoir avant la pose.", started_at="2026-02-01",
    )
    steps(cuisine, [
        ("Devis cuisiniste", "2026-03-15", 2500, 1, "Devis signé le 14 mars."),
        ("Commande de la cuisine", "2026-05-20", 12000, 1, "Acompte de 30 % versé."),
        ("Travaux de plomberie", "2026-11-10", 3500, 0, "Deux devis reçus."),
        ("Peinture & finitions", "2027-02-01", 2000, 0, ""),
        ("Pose de l’électroménager", "2027-04-15", 4000, 0, ""),
    ])
    events(cuisine, [
        ("start", "En cours", "2026-02-01", ""),
        ("pause", "En pause", "2026-07-10", "Congés d’été — report de la pose."),
        ("resume", "En cours", "2026-09-01", "Reprise des travaux."),
    ])
    link(cuisine, "savings", renovation, "Réserve rénovation")
    link(cuisine, "loan", travaux_loan, "Crédit travaux — rénovation cuisine")

    voiture = project(
        "Voiture électrique", "Achat véhicule", thomas, "Passer à l’électrique — SUV familial",
        46000, 6500, "Moyenne", "2026-09-01", "2027-05-31", "En cours",
        notes="Commande passée, livraison prévue en mars 2027.", started_at="2026-09-15",
    )
    steps(voiture, [
        ("Choix du modèle", "2026-10-01", 0, 1, "Essais réalisés."),
        ("Essai & devis", "2026-11-05", 0, 1, ""),
        ("Commande", "2026-11-20", 6500, 1, "Acompte versé."),
        ("Livraison", "2027-03-15", 39500, 0, ""),
    ])
    events(voiture, [("start", "En cours", "2026-09-15", "")])
    link(voiture, "loan", renting, "Renting — Tesla Model Y")
    link(voiture, "savings", voiture_reserve, "Projet : Voiture électrique")

    anniversaire_lea = project(
        "Anniversaire — 16 ans de Léa", "Vie / famille", lea, "Fêter les 16 ans de Léa avec ses amies",
        1200, 400, "Moyenne", "2027-02-01", "2027-02-20", "À l’étude",
        notes="Idée : bowling puis repas à la maison.",
    )
    steps(anniversaire_lea, [
        ("Réserver la salle", "2027-01-10", 300, 0, ""),
        ("Gâteau & décorations", "2027-02-15", 250, 0, ""),
        ("Animation DJ", "2027-02-20", 400, 0, ""),
        ("Cadeau (billet de concert)", "2026-12-10", 400, 1, "Acheté en prévente."),
    ])

    foot_hugo = project(
        "Club de football de Hugo", "Sport", hugo, "Saison de football 2026-2027",
        650, 195, "Basse", "2026-09-01", "2027-06-30", "En cours", notes="", started_at="2026-09-05",
    )
    steps(foot_hugo, [
        ("Inscription saison", "2026-09-05", 195, 1, "Cotisation payée."),
        ("Équipement", "2026-10-01", 180, 0, "Chaussures et protège-tibias."),
        ("Déplacements tournois", "2027-03-01", 150, 0, ""),
    ])
    events(foot_hugo, [("start", "En cours", "2026-09-05", "")])

    fete_10_ans = project(
        "Fête des 10 ans de mariage", "Vie / famille", None, "Fêter nos dix ans avec la famille et les amis",
        2500, 2900, "Moyenne", "2026-06-01", "2026-09-20", "Réalisé",
        notes="Superbe soirée — le traiteur a dépassé le budget prévu.", started_at="2026-06-10",
        ended_at="2026-09-21",
    )
    steps(fete_10_ans, [
        ("Salle & traiteur", "2026-07-01", 1800, 1, ""),
        ("Décorations", "2026-08-15", 300, 1, ""),
        ("Photographe", "2026-09-20", 400, 1, ""),
        ("DJ", "2026-09-20", 400, 1, "A réservé le 400 € en supplément."),
    ])
    events(fete_10_ans, [("start", "En cours", "2026-06-10", ""), ("finish", "Réalisé", "2026-09-21", "")])

    def trip_project(label: str, budget: float, spent: float, priority: str, start_date: str,
                     target_date: str, status: str, member_id: int | None, objective: str,
                     notes: str = "", started_at: str = "", ended_at: str = "",
                     stop_reason: str = "") -> int:
        project_id = project(label, "Voyage", member_id, objective, budget, spent, priority, start_date,
                             target_date, status, notes=notes, started_at=started_at, ended_at=ended_at,
                             stop_reason=stop_reason)
        return project_id

    japon_project = trip_project(
        "Voyage au Japon", 9500, 1200, "Haute", "2027-04-10", "2027-04-25", "À l’étude", None,
        "Voyage à Tokyo et Kyoto (Japon)", notes="Itinéraire en cours de préparation.",
    )
    steps(japon_project, [
        ("Billets d’avion", "2027-01-15", 4800, 0, "Vol direct Bruxelles–Tokyo."),
        ("Réservation des hôtels", "2027-02-15", 3200, 0, ""),
        ("Pass transports & JR", "2027-03-15", 1400, 0, ""),
        ("Activités & visites", "2027-04-01", 900, 0, ""),
        ("Acompte agence de voyage", "2026-11-20", 1200, 1, "Acompte versé."),
    ])

    ski_project = trip_project(
        "Séjour au ski — Tignes", 3200, 2100, "Moyenne", "2026-12-26", "2027-01-02", "En cours", None,
        "Séjour au ski à Tignes (France)", notes="Chalet « Les Arolles » — 6 nuits.", started_at="2026-12-10",
    )
    steps(ski_project, [
        ("Réservation du chalet", "2026-11-15", 1800, 1, "Acompte versé."),
        ("Forfaits & location du matériel", "2026-12-20", 900, 0, ""),
        ("Trajet", "2026-12-26", 500, 0, "Voiture — péages et carburant."),
    ])
    events(ski_project, [("start", "En cours", "2026-12-10", "")])

    bretagne_project = trip_project(
        "Été en Bretagne", 2400, 2180, "Moyenne", "2026-07-12", "2026-07-26", "Réalisé", None,
        "Voyage à Quiberon et Carnac (France)", notes="Gîte à Quiberon, très beau séjour.",
        started_at="2026-05-20", ended_at="2026-07-27",
    )
    steps(bretagne_project, [
        ("Location du gîte", "2026-06-01", 1200, 1, ""),
        ("Trajet & péages", "2026-07-12", 300, 1, ""),
        ("Activités", "2026-07-15", 500, 1, "Sortie en mer, mégalithes."),
    ])
    events(bretagne_project, [("start", "En cours", "2026-05-20", ""), ("finish", "Réalisé", "2026-07-27", "")])

    rome_project = trip_project(
        "Week-end à Rome", 900, 1020, "Moyenne", "2026-04-18", "2026-04-21", "Réalisé", None,
        "Week-end à Rome (Italie)", notes="Week-end de Pâques — city trip en amoureux.",
        started_at="2026-03-01", ended_at="2026-04-22",
    )
    steps(rome_project, [
        ("Vols", "2026-03-10", 320, 1, ""),
        ("Hôtel", "2026-03-15", 380, 1, "Trois nuits près du Trastevere."),
        ("Restaurants & visites", "2026-04-18", 300, 1, "Colisée et Vatican."),
    ])
    events(rome_project, [("start", "En cours", "2026-03-01", ""), ("finish", "Réalisé", "2026-04-22", "")])

    disney_project = trip_project(
        "Anniversaire à Disneyland", 1600, 0, "Basse", "2027-02-20", "2027-02-22", "Arrêté", None,
        "Week-end à Disneyland pour l’anniversaire de Hugo",
        notes="Reporté à l’an prochain — budget réaffecté à la cuisine.",
        ended_at="2026-11-28", stop_reason="Reporté à l’an prochain — budget réaffecté à la cuisine.",
    )
    steps(disney_project, [
        ("Billets d’entrée", "2027-01-20", 900, 0, ""),
        ("Hôtel", "2027-02-15", 600, 0, ""),
    ])
    events(disney_project, [("stop", "Arrêté", "2026-11-28", "Reporté à l’an prochain — budget réaffecté à la cuisine.")])

    # ---- Voyages --------------------------------------------------------
    # Chaque voyage est lié à son projet (le projet a été créé par le voyage).
    def trip(label: str, destination: str, country: str, trip_type: str, project_id: int,
             start_date: str, end_date: str, budget: float, spent: float, travelers: int, transport: str,
             status: str, rating: int, notes: str) -> int:
        trip_id = _insert(
            conn, "trips", label=label, destination=destination, country=country, member_id=None,
            project_id=project_id, trip_type=trip_type, start_date=start_date, end_date=end_date,
            budget=budget, spent=spent, travelers=travelers, transport=transport, status=status,
            rating=rating, notes=notes,
        )
        link(project_id, "trip_source", trip_id, label)
        return trip_id

    trip("Voyage au Japon", "Tokyo & Kyoto", "Japon", "Voyage familial", japon_project, "2027-04-10",
         "2027-04-25", 9500, 1200, 4, "Avion", "Projet", 0,
         "Trois semaines envisagées, deux semaines réservées. Acompte agence versé.")
    trip("Séjour au ski — Tignes", "Tignes", "France", "Vacances", ski_project, "2026-12-26", "2027-01-02",
         3200, 2100, 4, "Voiture", "En cours", 0, "Chalet « Les Arolles » — 6 nuits.")
    trip("Été en Bretagne", "Quiberon & Carnac", "France", "Vacances", bretagne_project, "2026-07-12",
         "2026-07-26", 2400, 2180, 4, "Voiture", "Terminé", 4,
         "Gîte à Quiberon, sortie en mer et mégalithes de Carnac.")
    trip("Week-end à Rome", "Rome", "Italie", "Week-end", rome_project, "2026-04-18", "2026-04-21",
         900, 1020, 2, "Avion", "Terminé", 5, "Colisée le matin, Trastevere le soir.")
    trip("Anniversaire à Disneyland", "Marne-la-Vallée", "France", "Voyage familial", disney_project,
         "2027-02-20", "2027-02-22", 1600, 0, 4, "Train", "Annulé", 0,
         "Reporté à l’an prochain.")
    # Les projets de voyage partagent le même budget que leur voyage.
    for project_id, budget, spent, start_date, target_date in (
        (japon_project, 9500, 1200, "2027-04-10", "2027-04-25"),
        (ski_project, 3200, 2100, "2026-12-26", "2027-01-02"),
        (bretagne_project, 2400, 2180, "2026-07-12", "2026-07-26"),
        (rome_project, 900, 1020, "2026-04-18", "2026-04-21"),
        (disney_project, 1600, 0, "2027-02-20", "2027-02-22"),
    ):
        conn.execute(
            "UPDATE household_projects SET budget=?, spent=?, start_date=?, target_date=? WHERE id=?",
            (budget, spent, start_date, target_date, project_id),
        )

    # ---- Animaux domestiques du foyer -----------------------------------
    _insert(
        conn, "household_pets", name="Nala", species="Chat", breed="Européen", sex="Femelle",
        birth_date="2021-04-15", acquired_date="2021-06-20", color="Tigrée grise", member_id=camille,
        photo=_portrait("#fcf0ed", "#d9b08c", "#6d6a66", "#df725f"), photo_style="normal",
        notes="Puce 356097001234567 — vétérinaire : Clinique des Tilleuls.",
    )
    _insert(
        conn, "household_pets", name="Pixel", species="Chien", breed="Border collie", sex="Mâle",
        birth_date="2019-08-02", acquired_date="2019-10-12", color="Noir et blanc", member_id=thomas,
        photo=_portrait("#e9f5ef", "#f0c7a4", "#2f2a26", "#14856b"), photo_style="normal",
        notes="Puce 356097007654321 — école de chiens à Rhode-Saint-Genèse.",
    )
    _insert(
        conn, "household_pets", name="Noisette", species="Lapin", breed="Nain bélier", sex="Femelle",
        birth_date="2024-05-20", acquired_date="2024-07-01", color="Fauve", member_id=lea,
        photo=_portrait("#f5efdf", "#e8c9a6", "#a97c50", "#bd8b39"), photo_style="cartoon",
        notes="Cage dans le bureau ; foin à volonté.",
    )
    _insert(
        conn, "household_pets", name="Cracotte", species="Hamster", breed="Doré", sex="Femelle",
        birth_date="2026-09-01", acquired_date="2026-10-05", color="Doré et blanc", member_id=hugo,
        photo=_portrait("#edf2fc", "#e9c6a3", "#c99a5f", "#4b78cf"), photo_style="cartoon",
        notes="Cage dans la chambre de Hugo.",
    )
    _insert(
        conn, "household_pets", name="Coco", species="Perruche", breed="Ondulée", sex="Mâle",
        birth_date="2023-03-10", acquired_date="2023-05-01", color="Bleu et blanc", member_id=lea,
        photo=_portrait("#e9f5ef", "#dce8f5", "#4b78cf", "#69a4a2"), photo_style="cartoon",
        notes="Baguée 1-B-2023 ; cage près de la fenêtre.",
    )
    _insert(
        conn, "household_pets", name="Céleste", species="Tortue terrestre", breed="Tortue d’Hermann",
        sex="Femelle", birth_date="2005-06-01", acquired_date="2005-08-15", color="Brun et jaune",
        member_id=camille, photo_style="normal",
        notes="Enclos dans le jardin ; hibernation de novembre à mars.",
    )

    # ---- Suivi médical : praticiens de la famille ------------------------
    lemaire = _insert(
        conn, "health_practitioners", name="Dr Lemaire", specialty="Médecin traitant",
        practice="Cabinet médical des Tilleuls", phone="+32 2 345 67 89",
        email="cabinet.tilleuls@example.be", address="Rue de Stalle 42, 1180 Uccle",
        notes="Médecin traitant de toute la famille depuis 2015.",
    )
    vandenberghe = _insert(
        conn, "health_practitioners", name="Dr Vandenberghe", specialty="Pédiatre",
        practice="Centre médical du Parc", phone="+32 2 345 12 34",
        address="Avenue du Parc 8, 1180 Uccle",
        notes="Suit les enfants jusqu’à 16 ans.",
    )
    dupuis = _insert(
        conn, "health_practitioners", name="Mme Dupuis", specialty="Kinésithérapeute",
        practice="Cabinet Kiné Uccle", phone="+32 2 345 22 33",
        address="Chaussée d’Alsemberg 210, 1180 Uccle",
        notes="Kinésithérapie respiratoire et lombalgie.",
    )
    moreau = _insert(
        conn, "health_practitioners", name="Dr Moreau", specialty="Dentiste",
        practice="Dentaire Uccle", phone="+32 2 345 44 55",
        email="cabinet@dentaire-uccle.example.be", address="Rue Wandsworth 3, 1180 Uccle",
        notes="Contrôle annuel pour les quatre membres.",
    )
    peeters = _insert(
        conn, "health_practitioners", name="Dr Peeters", specialty="Spécialiste",
        practice="CHU Saint-Luc — Pneumologie", phone="+32 2 764 12 11",
        address="Avenue Hippocrate 10, 1200 Bruxelles",
        notes="Suivi de l’asthme et des rhinites allergiques.",
    )

    # ---- Suivi médical : ligne du temps par membre ----------------------
    def health(member_id: int, kind: str, title: str, start: str, end: str = "",
               status: str = "Terminé", practitioner: int | None = None,
               diagnosis: str = "", treatment: str = "", notes: str = "") -> None:
        _insert(
            conn, "health_records", member_id=member_id, kind=kind, title=title, start_date=start,
            end_date=end, status=status, practitioner_id=practitioner, diagnosis=diagnosis,
            treatment=treatment, notes=notes,
        )

    # Camille : asthme d’effort, appendicectomie, allergie aux pollens.
    health(camille, "Pathologie", "Asthme d’effort", "2005-03-01", status="En cours",
           practitioner=peeters, diagnosis="Asthme induit par l’effort, diagnostiqué à l’université.",
           treatment="Ventoline à la demande, avant l’effort.",
           notes="Aucune crise sévère depuis 2019 ; débit de pointe stable.")
    health(camille, "Chirurgie", "Appendicectomie", "1996-06-14", "1996-06-21",
           practitioner=lemaire, diagnosis="Appendicite aiguë.", notes="Convalescence de deux semaines.")
    health(camille, "Allergie", "Allergie aux pollens", "2001-04-01", status="En cours",
           practitioner=lemaire, treatment="Antihistaminique en saison (avril à juin).",
           notes="Rhinite et yeux qui piquent.")
    # Thomas : lombalgie chronique, coloscopie de contrôle, rappel antitétanique.
    health(thomas, "Pathologie", "Lombalgie chronique", "2018-02-01", status="En cours",
           practitioner=dupuis, diagnosis="Hernie discale L4-L5.",
           treatment="Séances de kinésithérapie (2×/semaine pendant 6 semaines).",
           notes="Poste de travail adapté : siège ergonomique, pauses debout.")
    health(thomas, "Suivi", "Coloscopie de contrôle", "2025-05-12", practitioner=lemaire,
           diagnosis="Examen de contrôle à 50 ans : aucun polype détecté.",
           notes="Prochain contrôle dans 10 ans.")
    health(thomas, "Vaccination", "Rappel antitétanique", "2023-09-10", practitioner=lemaire,
           notes="Valable 10 ans.")
    # Léa : mononucléose, allergie aux arachides, suivi pédiatrique.
    health(lea, "Maladie", "Mononucléose infectieuse", "2025-03-10", "2025-04-10",
           practitioner=vandenberghe, diagnosis="EBV confirmé par sérologie.",
           treatment="Repos, quatre semaines sans sport.",
           notes="Convalescence de quatre semaines ; fatigue persistante jusqu’en mai.")
    health(lea, "Allergie", "Allergie aux arachides", "2012-06-01", status="En cours",
           practitioner=vandenberghe, diagnosis="Épisode d’urticaire le 20 juin 2012.",
           treatment="Aucun traitement de fond ; trousse d’urgence à l’école.",
           notes="Éviction stricte : aucun produit contenant des arachides.")
    health(lea, "Suivi", "Visite pédiatrique annuelle", "2026-06-15", practitioner=vandenberghe,
           notes="Croissance et vaccins à jour.")
    # Hugo : otites à répétition, pose de drains, rhinite allergique.
    health(hugo, "Maladie", "Otites à répétition", "2022-11-01", "2023-03-31",
           practitioner=vandenberghe, treatment="Antibiothérapie ; pose de drains le 12 janvier 2023.")
    health(hugo, "Chirurgie", "Pose de drains transtympaniques", "2023-01-12",
           practitioner=vandenberghe, diagnosis="Otites séreuses récidivantes.",
           notes="Contrôle à six mois : audition normale.")
    health(hugo, "Traitement", "Rhinite allergique aux graminées", "2026-04-01", status="En cours",
           practitioner=peeters, diagnosis="Rhinite allergique confirmée par tests cutanés.",
           treatment="Cétirizine 10 mg le soir pendant la saison des graminées (3 mois).",
           notes="Éviter les terrains tondus en mai et juin.")

    # ---- Assurances : compagnies, polices et historique des contrats -------
    axa = _insert(
        conn, "insurance_companies", name="AXA Banque Belgique", company_type="Banque / bancassurance",
        contact_name="Mme Lambert", phone="+32 2 678 90 12", email="agence.uccle@example.be",
        address="Avenue Churchill 120, 1180 Uccle", website="www.axa.be",
        notes="Agence de quartier — rendez-vous possible le samedi matin.",
    )
    verstraete = _insert(
        conn, "insurance_companies", name="Courtier Verstraete & Cie", company_type="Courtier",
        contact_name="M. Verstraete", phone="+32 2 345 66 77", email="courtier@verstraete.example.be",
        address="Rue du Trône 88, 1050 Bruxelles", website="www.verstraete-assurances.example.be",
        notes="Courtier indépendant : compare les offres chaque année.",
    )
    ethias = _insert(
        conn, "insurance_companies", name="Ethias", company_type="Assureur",
        phone="+32 4 220 30 40", website="www.ethias.be",
        notes="Contrat habitation, hospitalisation et assistance juridique.",
    )

    def policy_history(policy_id: int, entries: list) -> None:
        for entry in entries:
            _insert(conn, "insurance_policy_history", policy_id=policy_id, **entry)

    habitation = _insert(
        conn, "insurance_policies", label="Habitation familiale", policy_type="Habitation / Maison",
        policy_number="HAB-2021-884213", member_id=None, insurer_id=ethias, broker_id=verstraete,
        holder_name="Camille & Thomas Renard", start_date=f"{year - 5}-06-15",
        premium=58.5, frequency="Mensuel", payment_day=5, category="Assurances", status="Active",
        coverage="Incendie, dégâts d’eau, vol et responsabilité civile — résidence principale et annexes, jardin compris.",
        notes="Franchise 250 € ; déclaration de sinistre via le courtier.",
    )
    policy_history(habitation, [
        {"date": f"{year - 5}-06-15", "event": "Souscription", "premium": 52.0,
         "note": "Souscription à l’achat de la maison."},
        {"date": f"{year - 1}-06-15", "event": "Renouvellement", "premium": 55.0, "note": ""},
        {"date": f"{year}-01-01", "event": "Revalorisation", "premium": 58.5,
         "note": "Indexation annuelle de 6 %."},
    ])
    auto = _insert(
        conn, "insurance_policies", label="Voiture — Thomas", policy_type="Voiture / Véhicule",
        policy_number="AUTO-2019-552014", member_id=thomas, insurer_id=axa, broker_id=None,
        holder_name="Thomas Renard", start_date=f"{year - 7}-09-01",
        premium=78.0, frequency="Mensuel", payment_day=1, category="Assurances", status="Active",
        coverage="Responsabilité civile, omnium partielle (bris de glace, vol, incendie) et assistance routière.",
    )
    policy_history(auto, [
        {"date": f"{year - 7}-09-01", "event": "Souscription", "premium": 72.0, "note": ""},
        {"date": f"{year - 2}-03-15", "event": "Avenant", "premium": 78.0,
         "note": "Ajout de la garantie bris de glace et du véhicule de remplacement."},
        {"date": f"{year - 1}-09-01", "event": "Renouvellement", "premium": 78.0, "note": ""},
    ])
    _insert(
        conn, "insurance_policies", label="Assistance mobilité & juridique", policy_type="Assistance mobilité",
        policy_number="ASS-2023-1104", member_id=None, insurer_id=axa, broker_id=None,
        holder_name="Ménage Renard", start_date=f"{year - 3}-01-01",
        premium=9.5, frequency="Mensuel", payment_day=1, category="Assurances", status="Active",
        coverage="Assistance véhicule 0 km, assistance à domicile et protection juridique du conducteur.",
    )
    vie = _insert(
        conn, "insurance_policies", label="Assurance vie — épargne", policy_type="Assurance vie",
        policy_number="VIE-2016-77331", member_id=camille, insurer_id=axa, broker_id=verstraete,
        holder_name="Camille Renard", start_date=f"{year - 10}-01-01",
        premium=150.0, frequency="Mensuel", payment_day=25, category="Épargne", status="Active",
        coverage="Épargne-vie avec couverture décès de 75 000 € ; capital rachetable à tout moment.",
        notes="Rendement garanti + participation bénéficiaire ; ne pas confondre avec l’épargne-pension.",
    )
    policy_history(vie, [
        {"date": f"{year - 10}-01-01", "event": "Souscription", "premium": 150.0, "note": ""},
        {"date": f"{year - 4}-01-01", "event": "Changement de bénéficiaire", "premium": 150.0,
         "note": "Bénéficiaires : les enfants, à parts égales."},
        {"date": f"{year - 1}-01-01", "event": "Revalorisation", "premium": 150.0,
         "note": "Participation bénéficiaire créditée sur le contrat."},
    ])
    _insert(
        conn, "insurance_policies", label="Assurance complémentaire (hospitalisation)",
        policy_type="Assurance complémentaire (hospitalisation)", policy_number="COMP-2020-20418",
        member_id=None, insurer_id=ethias, broker_id=verstraete, holder_name="Famille Renard",
        start_date=f"{year - 6}-09-01", premium=96.0, frequency="Mensuel", payment_day=5,
        category="Assurances", status="Active",
        coverage="Chambre particulière, frais de séjour et de maternité pour les quatre membres de la famille.",
    )
    _insert(
        conn, "insurance_policies", label="Assurance groupe — Atelier Renard", policy_type="Assurance groupe",
        policy_number="GRP-2018-9012", member_id=thomas, insurer_id=axa, broker_id=verstraete,
        holder_name="Atelier Renard — Architectes", start_date=f"{year - 8}-04-01",
        premium=210.0, frequency="Mensuel", payment_day=25, category="Assurances", status="Active",
        coverage="Plan de pension complémentaire des travailleurs : garantie décès et épargne-retraite.",
        notes="Cotisation patronale prise en charge par la société.",
    )
    _insert(
        conn, "insurance_policies", label="Perte de salaire — Camille", policy_type="Perte de salaire",
        policy_number="PS-2022-4410", member_id=camille, insurer_id=axa, broker_id=verstraete,
        holder_name="Camille Renard", start_date=f"{year - 4}-01-01",
        premium=34.0, frequency="Mensuel", payment_day=25, category="Assurances", status="Active",
        coverage="Garantie de revenu en cas d’incapacité de travail de longue durée : 80 % du salaire net.",
    )
    _insert(
        conn, "insurance_policies", label="Assistance juridique", policy_type="Assistance juridique",
        policy_number="JUR-2021-3007", member_id=None, insurer_id=ethias, broker_id=verstraete,
        holder_name="Ménage Renard", start_date=f"{year - 5}-01-01",
        premium=11.0, frequency="Mensuel", payment_day=5, category="Assurances", status="Active",
        coverage="Protection juridique familiale : litiges de consommation, louage, conflits professionnels.",
    )
    ancien = _insert(
        conn, "insurance_policies", label="Incendie — appartement rue Dandoy", policy_type="Incendie",
        policy_number="INC-2017-4402", member_id=None, insurer_id=ethias, broker_id=None,
        holder_name="Thomas Renard", start_date=f"{year - 9}-01-01", end_date=f"{year - 2}-12-31",
        premium=31.0, frequency="Mensuel", payment_day=5, category="Assurances", status="Résiliée",
        coverage="Incendie et dégâts d’eau de l’appartement mis en location (vendu depuis).",
        notes="Police conservée pour mémoire : bien vendu fin {year - 2}.".replace("{year - 2}", str(year - 2)),
    )
    policy_history(ancien, [
        {"date": f"{year - 9}-01-01", "event": "Souscription", "premium": 29.0, "note": ""},
        {"date": f"{year - 2}-12-31", "event": "Résiliation", "premium": 0.0,
         "note": "Vente de l’appartement : résiliation au 31 décembre."},
    ])

    # ---- Loisirs & activités : abonnements, cartes et cours ---------------
    def leisure_history(activity_id: int, entries: list) -> None:
        for entry in entries:
            _insert(conn, "leisure_history", activity_id=activity_id, **entry)

    football = _insert(
        conn, "leisure_activities", label="Club de football — Léa", category="Sport", kind="Abonnement",
        member_id=lea, provider="RSC Uccle", place="Hall omnisports d’Uccle",
        address="Rue de la Brassine 12, 1180 Uccle", phone="+32 2 345 11 22",
        website="www.rscuccle.example.be", start_date=f"{year - 3}-09-01",
        cost=240.0, frequency="Annuel", budget=300.0, category_expense="Activités",
        status="Actif", notes="Entraînement mardi et jeudi ; cotisation payée en septembre.",
    )
    leisure_history(football, [
        {"date": f"{year - 3}-09-01", "event": "Inscription", "amount": 210.0, "note": "Première saison."},
        {"date": f"{year - 2}-09-01", "event": "Renouvellement", "amount": 220.0, "note": ""},
        {"date": f"{year - 1}-09-01", "event": "Renouvellement", "amount": 240.0,
         "note": "Saison complète, licence et équipement compris."},
    ])
    danse = _insert(
        conn, "leisure_activities", label="Cours de danse — Léa", category="Danse", kind="Cours",
        member_id=lea, provider="École Arabesque", place="Centre culturel d’Uccle",
        address="Rue Rouge 15, 1180 Uccle", phone="+32 2 345 33 44",
        start_date=f"{year - 2}-09-15", cost=42.0, frequency="Mensuel", budget=600.0,
        category_expense="Activités", status="Actif", notes="Deux heures par semaine, spectacle en juin.",
    )
    leisure_history(danse, [
        {"date": f"{year - 2}-09-15", "event": "Inscription", "amount": 38.0, "note": "Une heure par semaine."},
        {"date": f"{year}-01-01", "event": "Changement de tarif", "amount": 42.0,
         "note": "Passage à deux heures par semaine."},
    ])
    _insert(
        conn, "leisure_activities", label="Académie de musique — Hugo", category="Arts", kind="Cours",
        member_id=hugo, provider="Académie d’Uccle", place="Académie de musique",
        address="Avenue des Écoles 4, 1180 Uccle", phone="+32 2 345 55 66",
        start_date=f"{year - 1}-09-01", cost=30.0, frequency="Mensuel", budget=360.0,
        category_expense="Activités", status="Actif", notes="Formation musicale et initiation au piano.",
    )
    cinema = _insert(
        conn, "leisure_activities", label="Cinéma UGC — Camille", category="Cinéma", kind="Carte de fidélité",
        member_id=camille, provider="UGC", place="UGC Toison d’Or",
        address="Avenue de la Toison d’Or 8, 1050 Bruxelles", website="www.ugc.be",
        start_date=f"{year - 4}-02-01", cost=22.9, frequency="Mensuel", budget=280.0,
        category_expense="Loisirs", status="Actif", notes="Abonnement illimité, trois séances par mois en moyenne.",
    )
    leisure_history(cinema, [
        {"date": f"{year - 4}-02-01", "event": "Inscription", "amount": 19.9, "note": ""},
        {"date": f"{year - 1}-06-01", "event": "Changement de tarif", "amount": 22.9, "note": ""},
    ])
    _insert(
        conn, "leisure_activities", label="Piscine communale — abonnement", category="Sport", kind="Abonnement",
        member_id=None, provider="Piscine d’Uccle", place="Piscine communale d’Uccle",
        address="Rue de l’Aurore 26, 1180 Uccle", start_date=f"{year - 2}-01-01",
        cost=48.0, frequency="Trimestriel", budget=200.0, category_expense="Loisirs",
        status="En pause", notes="Abonnement suspendu pendant les travaux de la piscine.",
    )
    _insert(
        conn, "leisure_activities", label="Médiathèque — carte de fidélité Hugo", category="Abonnement",
        kind="Carte de fidélité", member_id=hugo, provider="Bibliothèque d’Uccle",
        place="Bibliothèque communale", address="Rue du Doyenné 2, 1180 Uccle",
        start_date=f"{year}-01-15", cost=12.0, frequency="Annuel", budget=20.0,
        category_expense="Loisirs", status="Actif", notes="Prêt de livres et d’albums, ateliers le mercredi.",
    )
    theatre = _insert(
        conn, "leisure_activities", label="Atelier théâtre — Hugo", category="Arts", kind="Cours",
        member_id=hugo, provider="Compagnie Les Tréteaux", place="Salle communale",
        start_date=f"{year - 2}-09-01", end_date=f"{year - 1}-06-30", cost=35.0, frequency="Mensuel",
        budget=350.0, category_expense="Activités", status="Terminé",
        notes="Un an d’atelier, arrêté en fin de saison.",
    )
    leisure_history(theatre, [
        {"date": f"{year - 2}-09-01", "event": "Inscription", "amount": 35.0, "note": ""},
        {"date": f"{year - 1}-06-30", "event": "Fin", "amount": 0.0, "note": "Représentation de fin d’année."},
    ])
    _insert(
        conn, "leisure_activities", label="Padel en famille", category="Sport", kind="Autre",
        member_id=None, provider="Padel Club Uccle", place="Padel Club Uccle",
        address="Rue de Stalle 300, 1180 Uccle", start_date=f"{year - 1}-05-01",
        cost=18.0, frequency="Par séance", budget=220.0, category_expense="Loisirs",
        status="Actif", notes="Une séance par mois environ le dimanche matin.",
    )

    # ---- Vie du foyer : évènements heureux et tristes ---------------------
    def household_event(date_value: str, kind: str, title: str, mood: str,
                        member_id: int | None = None, member_name: str = "", note: str = "") -> None:
        _insert(
            conn, "household_events", date=date_value, kind=kind, title=title,
            member_id=member_id, member_name=member_name, mood=mood, note=note,
        )

    household_event("2008-06-21", "Mariage", "Mariage de Camille et Thomas", "heureux",
                    member_name="Camille & Thomas Renard",
                    note="Célébration à l’église Saint-Pierre puis réception en famille.")
    household_event("2010-03-14", "Naissance", "Naissance de Léa", "heureux", member_id=lea,
                    note="Grand moment pour toute la famille ; tout le monde a veillé tard.")
    household_event("2012-11-02", "Naissance", "Naissance de Hugo", "heureux", member_id=hugo,
                    note="Le petit frère est arrivé un vendredi matin.")
    household_event("2019-10-12", "Arrivée", "Arrivée de Pixel à la maison", "heureux",
                    member_name="Mr. & Mrs. Pixel (toute la famille attendue au tournant)",
                    note="Le border collie du papa a vite pris ses marques.")
    household_event("2021-06-20", "Arrivée", "Arrivée de Nala, la chatonne", "heureux",
                    member_id=camille, note="Tigrée et déjà très curieuse.")
    household_event(f"{year - 5}-06-15", "Déménagement", "Installation dans la maison familiale",
                    "heureux", member_name="Famille Renard",
                    note="La maison d’Uccle est devenue le nid de la famille.")
    household_event("2023-11-05", "Décès", "Décès de Mamie Jeanne", "triste",
                    member_name="Mamie Jeanne",
                    note="La grand-mère de Thomas s’est éteinte entourée des siens.")
    household_event(f"{year - 2}-12-31", "Départ", "Vente de l’appartement rue Dandoy", "neutre",
                    member_name="Famille Renard",
                    note="Ancien investissement locatif vendu : on tourne une page.")
    household_event(f"{year - 1}-09-01", "Autre", "Reprise du cours de danse de Léa", "heureux",
                    member_id=lea, note="Léa a choisi la danse contemporaine.")


    # ---- Fiscal : trois années fictives, ménage salarié + indépendant ----
    try:
        fiscal_years = [
            (year - 3, "Clôturée", 68400, 18900, 1150, 17750, 14200, 4200, 650),
            (year - 2, "Clôturée", 72100, 20300, 1320, 18980, 14900, 4600, -520),
            (year - 1, "À préparer", 74800, 0, 0, 0, 15400, 4800, 0),
        ]
        for income_year, status, taxable, before, reductions, tax, withholding, advances, result in fiscal_years:
            fiscal_id = _insert(
                conn, "fiscal_annees", household_id="default", income_year=income_year,
                status=status, situations=json.dumps(["Salarié", "Indépendant", "Revenus locatifs"], ensure_ascii=False),
                joint_declaration=1, children_dependent=2, taxable_income=taxable,
                tax_before_reductions=before, reductions_total=reductions, tax_total=tax,
                withholding=withholding, advance_payments=advances, result_amount=result,
                filing_deadline=f"{income_year + 1}-07-15",
                filing_date=f"{income_year + 1}-06-20" if status == "Clôturée" else "",
                refund_date=f"{income_year + 1}-11-30" if result > 0 else "",
                account_label="Compte courant commun",
                document_name="Avertissement-extrait de rôle (fictif).pdf" if status == "Clôturée" else "",
                import_validated=1 if status == "Clôturée" else 0,
                notes="Données fictives de démonstration.",
            )
            _insert(conn, "fiscal_revenus", household_id="default", annee_id=fiscal_id,
                    member_id=camille, member_name="Camille Renard", kind="Salarié",
                    label="Employeur fictif", gross_amount=46800, taxable_amount=39800,
                    withholding=withholding)
            _insert(conn, "fiscal_revenus", household_id="default", annee_id=fiscal_id,
                    member_id=thomas, member_name="Thomas Renard", kind="Indépendant",
                    label="Activité fictive", gross_amount=62400, taxable_amount=taxable - 39800 - 4200,
                    withholding=0)
            _insert(conn, "fiscal_revenus", household_id="default", annee_id=fiscal_id,
                    member_id=None, member_name="Foyer", kind="Locatif",
                    label="Appartement loué (fictif)", gross_amount=8400, taxable_amount=4200,
                    withholding=0)
            _insert(conn, "fiscal_reductions", household_id="default", annee_id=fiscal_id,
                    kind="Épargne-pension", label="Versement annuel", member_name="Camille Renard",
                    amount_spent=1020, reduction_amount=306)
            _insert(conn, "fiscal_reductions", household_id="default", annee_id=fiscal_id,
                    kind="Dons", label="Association agréée fictive", member_name="Foyer",
                    amount_spent=240, reduction_amount=108)
            for label, category, state in [
                ("Fiche de rémunération 281.10", "Revenus", "Reçu"),
                ("Revenus et frais de l'activité indépendante", "Revenus",
                 "Manquant" if status == "À préparer" else "Reçu"),
                ("Attestations épargne-pension", "Réductions", "Reçu"),
                ("Attestations frais de garde", "Réductions",
                 "Manquant" if status == "À préparer" else "Reçu"),
            ]:
                _insert(conn, "fiscal_checklist", household_id="default", annee_id=fiscal_id,
                        label=label, category=category, status=state)
    except Exception:
        pass

    # ---- Pension : deux dossiers fictifs, un avec piliers, un sans ----
    # household_id "demo" : c'est l'identifiant du foyer en mode démo.
    try:
        camille_pension = _insert(
            conn, "pension_dossiers", household_id="demo", member_id=camille,
            member_name="Camille Renard", status="À jour",
            social_situation="Travailleur salarié", regime="Salarié",
            career_years=18, career_note="Carrière salariée continue (fictif).",
            legal_age=67, first_date=f"{year + 23}-06-01",
            legal_date=f"{year + 25}-06-01", chosen_date=f"{year + 24}-06-01",
            pension_monthly_first=1980, pension_monthly_legal=2310,
            pension_monthly_chosen=0, current_net_monthly=0,
            source="MyPension recopié", official_updated_at=today.isoformat(),
            salary_growth_pct=1, pension_index_pct=1, savings_return_pct=2,
            lifestyle_target_monthly=0, drawdown_years=25,
            official_equivalent_monthly=210,
            malus_bonus_first="Sans malus", malus_bonus_chosen="Sans malus",
            malus_bonus_legal="Sans malus", malus_bonus_apply=0,
            early_min_age=63, early_required_years=40,
            career_counted_years=18, career_compatible_years=18,
            career_days_counted=4050, career_days_expected_per_year=225,
            assimilated_years=1, part_time_years=2, sickness_years=0,
            unemployment_years=0,
            conditions_note="Fictif : PAS DE MALUS, 63 ans et 40 ans requis, trajectoire suffisante.",
            notes="Données fictives de démonstration.")
        _insert(conn, "pension_piliers", household_id="demo",
                dossier_id=camille_pension, kind="Épargne pension",
                label="Épargne pension (fictif)", capital=12400,
                monthly_contribution=85, monthly_income=0,
                counting_mode="capital",
                notes="Capital étalé compté, aucune rente encodée (fictif).")
        _insert(conn, "pension_piliers", household_id="demo",
                dossier_id=camille_pension, kind="Assurance groupe",
                label="Assurance groupe employeur (fictif)", capital=18900,
                monthly_contribution=120, monthly_income=210,
                counting_mode="rente", official_equivalent_monthly=210,
                notes="Rente comptée, capital seulement informatif (fictif).")
        thomas_pension = _insert(
            conn, "pension_dossiers", household_id="demo", member_id=thomas,
            member_name="Thomas Renard", status="En suivi",
            social_situation="Indépendant", regime="Indépendant",
            career_years=14, career_note="Indépendant depuis 2012 (fictif).",
            legal_age=67, first_date=f"{year + 20}-11-01",
            legal_date=f"{year + 22}-11-01", chosen_date="",
            pension_monthly_first=1320, pension_monthly_legal=1560,
            pension_monthly_chosen=0, current_net_monthly=0,
            source="Manuel", official_updated_at="",
            salary_growth_pct=1, pension_index_pct=1, savings_return_pct=2,
            lifestyle_target_monthly=0, drawdown_years=25,
            malus_bonus_first="Malus", malus_bonus_first_pct=-8,
            malus_bonus_first_monthly=-105,
            malus_bonus_chosen="Malus", malus_bonus_chosen_pct=-4,
            malus_bonus_chosen_monthly=-55,
            malus_bonus_legal="Sans malus", malus_bonus_apply=0,
            early_min_age=63, early_required_years=42,
            career_counted_years=14, career_compatible_years=12,
            career_days_counted=2600, career_days_expected_per_year=230,
            assimilated_years=0, part_time_years=3, sickness_years=1,
            unemployment_years=2,
            conditions_note="Fictif : années compatibles et jours à vérifier, condition à risque.",
            notes="Données fictives : aucun pilier, malus et condition à risque, avis préventifs attendus.")
    except Exception:
        pass

    # ---- Projets (plugin) : un dossier ouvrable en démo -----------------
    # La cuisine historique est reprise comme fiche plugin, avec jalons
    # à double statut, devis validés, paiements et opération extra
    # carte, pour montrer la tuile devis et les dépenses réelles.
    # household_id "demo" : identifiant du foyer en mode démo.
    try:
        cuisine_plugin = _insert(
            conn, "projets_projets", household_id="demo",
            title="Rénovation de la cuisine",
            objective="Remplacer la cuisine et la salle de bains des enfants",
            project_type="maison", category="Privé", member_id=None,
            member_name="", members_text="Camille, Thomas", status="en_cours",
            priority="Haute", start_date="2026-02-01", target_date="2027-06-30",
            budget=24000, legacy_spent=8500, annual_gain=0,
            contact="Atelier Bois & Co", reference="DEV-2026-114",
            comments="Données fictives : devis, paiements et achat carte de démonstration.",
            force_balance=0, archived_at="", edited=1, core_project_id=cuisine)

        def jalon(label, due_date, state, amount, quote_state, validated,
                  closed, position, note="", closed_at="", closed_by=""):
            return _insert(
                conn, "projets_jalons", household_id="demo",
                projet_id=cuisine_plugin, label=label, due_date=due_date,
                member_id=None, member_name="", state=state, amount=amount,
                quote_state=quote_state, validated=validated, closed=closed,
                closed_at=closed_at, closed_by=closed_by,
                note=note, position=position, edited=1)

        # Fait + payé en totalité : « Clôturé définitivement » en démo,
        # lecture seule, avec sa trace de clôture fictive.
        jalon_devis = jalon("Devis cuisiniste", "2026-03-15", "fait", 2500,
                            "valide", 1, 1, 1, "Devis signé et payé (fictif).",
                            closed_at="2026-03-16T10:00:00",
                            closed_by="Gestionnaire du foyer")
        jalon_commande = jalon("Commande de la cuisine", "2026-05-20", "fait",
                               12000, "valide", 1, 0, 2, "Acompte de 30 % versé.")
        jalon("Travaux de plomberie", "2026-11-10", "en_cours", 3500,
              "propose", 0, 0, 3, "Deux devis reçus, pas encore validé.")
        jalon("Peinture & finitions", "2027-02-01", "a_faire", 2000,
              "propose", 0, 0, 4)
        jalon("Pose de l’électroménager", "2027-04-15", "a_faire", 4000,
              "valide", 1, 0, 5, "Devis validé, pose à venir.")
        _insert(conn, "projets_paiements", household_id="demo",
                projet_id=cuisine_plugin, jalon_id=jalon_devis,
                source="virement", label="Paiement — Devis cuisiniste",
                date="2026-03-16", amount=2500,
                note="Totalité, jalon clôturé (fictif).")
        _insert(conn, "projets_paiements", household_id="demo",
                projet_id=cuisine_plugin, jalon_id=jalon_commande,
                source="compte", label="Acompte commande cuisine",
                date="2026-05-21", amount=3600,
                note="Acompte de 30 % (fictif).")
        try:
            _insert(conn, "projets_jalons_journal", household_id="demo",
                    projet_id=cuisine_plugin, jalon_id=jalon_devis,
                    action="cloture", actor="Gestionnaire du foyer",
                    note="Paiement en totalité (fictif) : jalon clôturé "
                         "définitivement.",
                    created_at="2026-03-16T10:00:00")
        except Exception:
            pass
        _insert(conn, "projets_operations_extra", household_id="demo",
                projet_id=cuisine_plugin, source="visa",
                label="Robinetterie — achat carte Visa", date="2026-06-12",
                amount=349.90,
                note="Achat carte hors opération courante (fictif).")
    except Exception:
        pass


    # Pilotage du foyer fictif (Lot 2) : familles adoptées, seuils,
    # élément manuel et mémoire d'alerte — lecture seule en démo.
    try:
        import transversal as _transversal
        _transversal.init_schema(conn)
        _settings = _transversal.default_settings()
        for _family in ("projets", "protection", "sante", "fiscal", "vacances", "loisirs",
                        "vehicule", "maison", "energie",
                        "entretien_maison", "entretien_vehicule",
                        "jardin", "appareils"):
            _settings["alert_families"][_family] = True
            _settings["checklist_families"][_family] = True
        _settings["checklist_families"]["locations"] = True
        _settings["checklist_families"]["emprunts"] = True
        _settings["thresholds"]["deadline_alert_days"] = 21
        _transversal.save_settings(conn, "demo", _settings)
        _demo_period = f"{year}-{month:02d}" if today.day < pivot else (
            f"{year + (month == 12)}-{month % 12 + 1:02d}")
        _transversal.add_manual_item(
            conn, "demo", "Renouveler la carte d'identité de Léa (fictif)",
            "Élément manuel de démonstration.",
            (today + timedelta(days=18)).isoformat(), period_key=_demo_period)
        _transversal.add_manual_item(
            conn, "demo", "Comparer l'assurance habitation avant renouvellement (fictif)",
            "", (today + timedelta(days=35)).isoformat(), period_key=_demo_period)
        _transversal.set_memory(conn, "demo", "a_classer", "seen", "", today=today)
        # Éléments automatiques fictifs semés : en démo, la checklist
        # est lue telle quelle (base en lecture seule, pas de synchro).
        _transversal.sync_checklist(
            conn, "demo", _settings, _demo_period, pivot, [], today=today)
    except Exception:
        pass

    # Journal d'audit fictif (Entretien du foyer) : qui, quand, quoi,
    # avant/après résumé, sans secret ni numéro de compte complet.
    try:
        import maintenance as _maintenance
        _maintenance.init_schema(conn)
        for domain, action, object_type, label, before, after in (
            ("operations", "creation", "operation", "Courses fictives",
             None, {"amount": 86.40, "kind": "expense"}),
            ("comptes", "modification", "compte", "Compte courant fictif",
             {"balance": 2400.00}, {"balance": 2450.00}),
            ("jalons", "confirmation", "jalon_solde", "Jalon de solde fictif",
             {"confirmed": 0}, {"confirmed": 1, "reconciled_count": 12}),
            ("imports", "creation", "lot_import", "extrait-fictif.csv",
             None, {"counts": {"create": 18, "ignore": 2}}),
            ("projets", "reouverture", "jalon_projet", "Devis cuisiniste",
             {"closed": 1}, {"closed": 0, "note": "Réouverture fictive"}),
            ("parametres", "modification", "parametres", "Paramètres du foyer",
             {"pivot_day": 23}, {"pivot_day": 25}),
            ("plugins", "activation", "plugin", "Entretien du foyer",
             {"enabled": False}, {"enabled": True}),
            ("export", "restauration_test", "export_foyer",
             "Export actuel du foyer", None, {"ok": True, "gaps": []}),
        ):
            _maintenance.record(
                conn, household_id="demo", actor="camille.renard@example.be",
                domain=domain, action=action, object_type=object_type,
                object_label=label, before=before, after=after)
    except Exception:
        pass


    # Foyer réel fictif (Lot 4) : rôles déclarés, dépenses partagées
    # et remboursements (soldes non soldés, règlement proposé),
    # garde et pension alimentaire, soins animaux, inventaire —
    # lecture seule en démo, aucune donnée réelle.
    try:
        import foyer as _foyer
        _foyer.init_schema(conn)
        for _member, _role, _presence, _mode, _amount, _percent in (
            (camille, "gestionnaire", "resident", "parts_egales", 0, 0),
            (thomas, "contributeur", "resident", "parts_egales", 0, 0),
            (lea, "enfant", "garde_alternee", "aucune", 0, 0),
            (hugo, "enfant", "resident", "aucune", 0, 0),
        ):
            _foyer.upsert_role(conn, "demo", {
                "member_id": _member, "role": _role,
                "presence": _presence, "participation_mode": _mode,
                "participation_amount": _amount,
                "participation_percent": _percent,
                "notes": "Rôle fictif de démonstration."})
        _courses = _foyer.save_expense(conn, "demo", {
            "label": "Courses du samedi (fictif)",
            "date": (today - timedelta(days=6)).isoformat(),
            "amount": 96.40, "payer_member_id": camille,
            "category": "Courses", "split_mode": "egal",
            "participants": [{"member_id": camille},
                             {"member_id": thomas}],
            "notes": "Donnée fictive de démonstration."})
        _foyer.save_expense(conn, "demo", {
            "label": "Frais de garde partagés (fictif)",
            "date": (today - timedelta(days=12)).isoformat(),
            "amount": 180.00, "payer_member_id": thomas,
            "category": "Enfants", "split_mode": "pourcentage",
            "participants": [
                {"member_id": camille, "percent": 50},
                {"name": "Autre parent (fictif)", "percent": 50}],
            "notes": "Tiers fictif : l'autre parent partage les frais."})
        _foyer.save_reimbursement(conn, "demo", {
            "from_member_id": thomas, "to_member_id": camille,
            "date": (today - timedelta(days=3)).isoformat(),
            "amount": 20.00, "method": "Virement",
            "expense_id": _courses["id"],
            "notes": "Remboursement partiel fictif."})
        _foyer.save_child(conn, "demo", {
            "member_id": lea, "name": "Léa",
            "school": "Collège fictif des Tilleuls",
            "garde_mode": "alternee", "garde_rythme": "semaines_paires",
            "other_parent_name": "Autre parent (fictif)",
            "pension_direction": "recue", "pension_amount": 150.00,
            "pension_day": 5,
            "frais_partages": "Frais extraordinaires partagés 50/50 "
                              "(fictif).",
            "next_review_date": (today + timedelta(days=45)).isoformat(),
            "notes": "Fiche fictive de démonstration."})
        _foyer.save_child(conn, "demo", {
            "member_id": hugo, "name": "Hugo",
            "school": "École fictive du Centre",
            "garde_mode": "principale", "garde_rythme": "",
            "pension_direction": "aucune",
            "notes": "Fiche fictive de démonstration."})
        for _pet_name, _vet, _chip, _vaccin, _rdv in (
            ("Nala", "Clinique fictive des Tilleuls", "356097001234567",
             today + timedelta(days=24), today + timedelta(days=24)),
            ("Pixel", "Clinique fictive des Tilleuls", "356097007654321",
             today + timedelta(days=52), today + timedelta(days=10)),
        ):
            _pet = conn.execute(
                "SELECT id FROM household_pets WHERE name=?",
                (_pet_name,)).fetchone()
            if _pet:
                _foyer.save_pet_care(conn, "demo", _pet[0], {
                    "vet_name": _vet, "chip_number": _chip,
                    "sterilized": True,
                    "next_vaccine_date": _vaccin.isoformat(),
                    "next_vet_date": _rdv.isoformat(),
                    "food_notes": "Alimentation fictive de démonstration.",
                    "notes": "Suivi fictif."})
        for _label, _cat, _room, _owner, _buy, _value, _warranty in (
            ("Canapé 3 places (fictif)", "Mobilier", "Salon", None,
             1299.00, 700.00, ""),
            ("Lave-linge (fictif)", "Électroménager", "Buanderie", None,
             649.00, 420.00, (today + timedelta(days=38)).isoformat()),
            ("Vélo électrique (fictif)", "Sport & loisirs", "Garage",
             thomas, 1899.00, 1250.00,
             (today + timedelta(days=120)).isoformat()),
            ("Ordinateur portable (fictif)", "Informatique & hi-fi",
             "Bureau", camille, 1149.00, 650.00, ""),
        ):
            _foyer.save_inventory(conn, "demo", {
                "label": _label, "category": _cat, "room": _room,
                "owner_member_id": _owner,
                "purchase_value": _buy, "current_value": _value,
                "warranty_until": _warranty, "insured": True,
                "condition": "Bon état",
                "notes": "Objet fictif de démonstration."})
    except Exception:
        pass


    # Véhicule, Maison, Énergie fictifs (Lot 5) : consommation de
    # plein à plein, garanties et entretiens, relevés et coût estimé
    # — lecture seule en démo, aucune donnée réelle.
    try:
        import quotidien as _quotidien
        _quotidien.init_schema(conn)
        _voiture = _quotidien.save_item(conn, "demo", "vehicule",
            "vehicules", {
                "label": "Voiture familiale (fictive)", "kind": "voiture",
                "brand": "Marque fictive", "model": "Modèle fictif",
                "plate": "1-ABC-123",
                "first_registration": (today - timedelta(days=1500)).isoformat(),
                "purchase_date": (today - timedelta(days=900)).isoformat(),
                "purchase_price": 18500, "current_value": 11900,
                "owner_name": "Camille et Thomas (fictif)",
                "fuel_type": "essence", "odometer_km": 43200,
                "odometer_date": (today - timedelta(days=5)).isoformat(),
                "insurance_company": "Assureur fictif",
                "insurance_policy_ref": "POL-FICTIVE-001",
                "insurance_renewal_date": (today + timedelta(days=50)).isoformat(),
                "insurance_annual_cost": 720,
                "technical_inspection_until": (today + timedelta(days=35)).isoformat(),
                "next_service_date": (today + timedelta(days=70)).isoformat(),
                "next_service_km": 45000,
                "tires_current": "hiver",
                "tires_since": (today - timedelta(days=40)).isoformat(),
                "tires_next_swap": (today + timedelta(days=80)).isoformat(),
                "notes": "Véhicule fictif de démonstration."})
        _quotidien.save_item(conn, "demo", "vehicule", "vehicules", {
            "label": "Vélo électrique (fictif)", "kind": "velo_electrique",
            "fuel_type": "electrique", "odometer_km": 2840,
            "notes": "Véhicule fictif de démonstration."})
        for _days, _km, _qty, _cost, _full in (
                (90, 42000, 40.0, 68.00, 1), (60, 42300, 15.0, 25.50, 0),
                (30, 42600, 18.0, 30.60, 1), (5, 43200, 33.0, 56.10, 1)):
            _quotidien.save_item(conn, "demo", "vehicule", "pleins", {
                "vehicle_id": _voiture["id"],
                "date": (today - timedelta(days=_days)).isoformat(),
                "km": _km, "quantity": _qty, "total_cost": _cost,
                "full_tank": _full, "station": "Station fictive",
                "notes": "Plein fictif."})
        for _kind, _label, _days, _km, _cost, _next, _result in (
                ("entretien", "Révision annuelle (fictive)", 200, 40500,
                 280.00, 70, ""),
                ("controle_technique", "Contrôle technique (fictif)", 330,
                 39800, 45.00, 35, "remarques"),
                ("pneus", "Permutation pneus hiver (fictive)", 40, 42900,
                 60.00, 80, "")):
            _quotidien.save_item(conn, "demo", "vehicule", "entretiens", {
                "vehicle_id": _voiture["id"], "kind": _kind,
                "label": _label,
                "date": (today - timedelta(days=_days)).isoformat(),
                "km": _km, "cost": _cost, "provider": "Garage fictif",
                "result": _result,
                "next_date": (today + timedelta(days=_next)).isoformat(),
                "notes": "Intervention fictive."})
        _chaudiere = _quotidien.save_item(conn, "demo", "maison",
            "equipements", {
                "label": "Chaudière gaz (fictive)", "category": "chauffage",
                "location": "Buanderie", "brand": "Marque fictive",
                "installed_date": (today - timedelta(days=1400)).isoformat(),
                "purchase_price": 4200, "installer": "Chauffagiste fictif",
                "warranty_until": (today + timedelta(days=400)).isoformat(),
                "manual_ref": "Classeur Maison (fictif), onglet Chauffage",
                "condition": "bon",
                "next_maintenance_date": (today + timedelta(days=25)).isoformat(),
                "maintenance_interval_months": 12,
                "notes": "Équipement fictif de démonstration."})
        for _label, _cat, _loc, _warranty, _next in (
                ("Lave-linge (fictif)", "electromenager", "Buanderie", 38, None),
                ("VMC double flux (fictive)", "ventilation", "Grenier", 700, 15),
                ("Toiture tuiles (fictive)", "toiture", "Toit", 1500, None)):
            _quotidien.save_item(conn, "demo", "maison", "equipements", {
                "label": _label, "category": _cat, "location": _loc,
                "warranty_until": (today + timedelta(days=_warranty)).isoformat(),
                "next_maintenance_date": (
                    (today + timedelta(days=_next)).isoformat()
                    if _next else ""),
                "manual_ref": "Classeur Maison (fictif)",
                "condition": "bon", "notes": "Équipement fictif."})
        for _kind, _label, _days, _cost, _next, _equip in (
                ("chaudiere", "Entretien annuel chaudière (fictif)", 340,
                 145.00, 25, _chaudiere["id"]),
                ("ramonage", "Ramonage cheminée (fictif)", 300, 85.00, 65,
                 None),
                ("vmc", "Filtres VMC (fictif)", 170, 40.00, 15, None),
                ("gouttieres", "Nettoyage gouttières (fictif)", 120, 110.00,
                 45, None)):
            _quotidien.save_item(conn, "demo", "maison", "entretiens", {
                "kind": _kind, "label": _label,
                "equipment_id": _equip or "",
                "date": (today - timedelta(days=_days)).isoformat(),
                "cost": _cost, "provider": "Prestataire fictif",
                "next_date": (today + timedelta(days=_next)).isoformat(),
                "notes": "Entretien fictif, résultat conforme."})
        for _label, _type, _price, _fixed, _contract, _readings in (
                ("Électricité maison (fictif)", "electricite", 0.32, 120,
                 55, ((180, 12000), (90, 13500), (2, 14800))),
                ("Gaz maison (fictif)", "gaz", 1.05, 180, 55,
                 ((180, 3200), (90, 3650), (2, 3980))),
                ("Eau maison (fictif)", "eau", 4.50, 60, None,
                 ((180, 450), (90, 478), (2, 503)))):
            _meter = _quotidien.save_item(conn, "demo", "energie",
                "compteurs", {
                    "label": _label, "energy_type": _type,
                    "meter_number": "COMPTEUR-FICTIF",
                    "supplier": "Fournisseur fictif",
                    "contract_ref": "CONTRAT-FICTIF",
                    "contract_end_date": (
                        (today + timedelta(days=_contract)).isoformat()
                        if _contract else ""),
                    "unit_price": _price, "fixed_annual_fee": _fixed,
                    "next_reading_date": (today + timedelta(days=20)).isoformat(),
                    "notes": "Compteur fictif de démonstration."})
            for _days, _reading in _readings:
                _quotidien.save_item(conn, "demo", "energie", "releves", {
                    "meter_id": _meter["id"],
                    "date": (today - timedelta(days=_days)).isoformat(),
                    "reading": _reading, "notes": "Relevé fictif."})
        _cuve = _quotidien.save_item(conn, "demo", "energie", "compteurs", {
            "label": "Cuve mazout (fictive)", "energy_type": "mazout",
            "supplier": "Livreur fictif", "unit_price": 1.05,
            "capacity": 3000, "notes": "Cuve fictive de démonstration."})
        for _days, _qty, _cost in ((300, 1200, 1260.00),
                                   (60, 900, 945.00)):
            _quotidien.save_item(conn, "demo", "energie", "releves", {
                "meter_id": _cuve["id"],
                "date": (today - timedelta(days=_days)).isoformat(),
                "delivered_quantity": _qty, "cost": _cost,
                "notes": "Livraison fictive."})
    except Exception:
        pass

    # Plans d'entretien fictifs (maison, véhicule, jardin,
    # appareils) : rythmes récurrents et saisonniers, historique et
    # coûts — lecture seule en démo, aucune donnée réelle. Le plan
    # chaudière tombe le même jour que l'échéance Maison (Lot 5) :
    # le Pilotage n'en montre qu'une (déduplication).
    try:
        import plans_entretien as _plans
        _plans.init_schema(conn)
        def _plan(module, label, target, category, mode, history,
                  **kw):
            plan = _plans.save_item(conn, "demo", module, "plans", {
                "label": label, "target": target,
                "category": category, "mode": mode, **kw})
            for days, cost, provider, km in history:
                _plans.save_item(conn, "demo", module,
                                 "realisations", {
                    "plan_id": plan["id"],
                    "date": (today - timedelta(days=days)).isoformat(),
                    "result": "fait", "cost": cost,
                    "provider": provider, "km": km or "",
                    "notes": "Réalisation fictive."})
            return plan
        _due_chaudiere = today + timedelta(days=25)
        _last_chaudiere = _due_chaudiere.replace(
            year=_due_chaudiere.year - 1)
        _plan("entretien_maison", "Entretien annuel chaudière (fictif)",
              "Chaudière gaz (fictive)", "chauffage", "intervalle",
              [((today - _last_chaudiere).days, 145.00,
                "Chauffagiste fictif", None)],
              interval_value=12, interval_unit="mois",
              estimated_cost=150, provider="Chauffagiste fictif",
              notes="Plan fictif ; échéance dédupliquée contre Maison.")
        _plan("entretien_maison", "Nettoyage des gouttières (fictif)",
              "Gouttières (fictives)", "toiture_gouttieres",
              "saisonnier", [(200, 110.00, "Prestataire fictif", None)],
              season_month=str((today.month % 12) + 1), season_day=15,
              estimated_cost=110, provider="Prestataire fictif",
              notes="Plan saisonnier fictif.")
        _plan("entretien_maison", "Filtres VMC (fictif)",
              "VMC double flux (fictive)", "ventilation",
              "intervalle", [(210, 40.00, "Soi-même (fictif)", None)],
              interval_value=6, interval_unit="mois",
              estimated_cost=40, provider="Soi-même (fictif)",
              notes="Plan fictif, en retard pour la démonstration.")
        _plan("entretien_vehicule", "Révision annuelle (fictive)",
              "Voiture familiale (fictive)", "revision",
              "intervalle",
              [(200, 280.00, "Garage fictif", 40500)],
              interval_value=12, interval_unit="mois",
              interval_km=15000, estimated_cost=300,
              provider="Garage fictif",
              notes="Plan fictif temps + kilomètres.")
        _plan("entretien_vehicule", "Permutation pneus (fictive)",
              "Voiture familiale (fictive)", "pneus", "saisonnier",
              [(40, 60.00, "Garage fictif", 42900)],
              season_month=str(((today.month + 2) % 12) + 1),
              season_day=1, estimated_cost=60,
              provider="Garage fictif", notes="Plan saisonnier fictif.")
        _plan("jardin", "Tonte de la pelouse (fictive)",
              "Pelouse (fictive)", "tonte", "intervalle",
              [(10, 0, "Soi-même (fictif)", None)],
              interval_value=2, interval_unit="semaines",
              estimated_cost=0, provider="Soi-même (fictif)",
              notes="Plan fictif récurrent.")
        _plan("jardin", "Taille de la haie (fictive)",
              "Haie du fond (fictive)", "taille", "saisonnier",
              [(300, 90.00, "Jardinier fictif", None)],
              season_month=str(((today.month + 1) % 12) + 1),
              season_day=10, estimated_cost=90,
              provider="Jardinier fictif",
              notes="Plan saisonnier fictif.")
        _plan("jardin", "Hivernage du potager (fictif)",
              "Potager (fictif)", "hivernage", "saisonnier",
              [(60, 25.00, "Soi-même (fictif)", None)],
              season_month="11", season_day=15,
              estimated_cost=25, provider="Soi-même (fictif)",
              notes="Plan saisonnier fictif.")
        _plan("appareils", "Détartrage lave-linge (fictif)",
              "Lave-linge (fictif)", "electromenager", "intervalle",
              [(80, 12.00, "Soi-même (fictif)", None)],
              interval_value=3, interval_unit="mois",
              estimated_cost=12, provider="Soi-même (fictif)",
              notes="Plan fictif.")
        _plan("appareils", "Filtres hotte et four (fictif)",
              "Hotte de cuisine (fictive)", "electromenager",
              "intervalle", [(215, 35.00, "Soi-même (fictif)", None)],
              interval_value=6, interval_unit="mois",
              estimated_cost=35, provider="Soi-même (fictif)",
              notes="Plan fictif, en retard pour la démonstration.")
        _plan("appareils", "Révision tondeuse (fictive)",
              "Tondeuse (fictive)", "outillage", "saisonnier",
              [(320, 75.00, "Atelier fictif", None)],
              season_month=str(((today.month + 1) % 12) + 1),
              season_day=5, estimated_cost=75,
              provider="Atelier fictif", notes="Plan saisonnier fictif.")
    except Exception:
        pass

    # ---- Documents fictifs (registre seul, aucun fichier hébergé) -------
    # Métadonnées inventées rattachées aux fiches fictives existantes ;
    # demo_fictif=1 : la démo ne montre que celles-ci, sans téléchargement.
    try:
        def _first_id(table):
            row = conn.execute(
                f"SELECT id FROM {table} ORDER BY id LIMIT 1").fetchone()
            return row[0] if row else None

        _demo_docs = (
            ("Acte d'achat fictif — maison", "Acte", "bien",
             _first_id("properties"), f"{year - 9}-04-18", "",
             "Classeur fictif Patrimoine"),
            ("Certificat PEB fictif", "Certificat (PEB, électrique…)",
             "bien", _first_id("properties"), f"{year - 2}-03-01",
             f"{year + 8}-03-01", "Classeur fictif Maison"),
            ("Carte grise fictive", "Contrat / police", "vehicule",
             _first_id("vehicule_vehicules"), f"{year - 3}-06-12",
             "", "Boîte à gants fictive"),
            ("Garantie chaudière fictive", "Garantie", "equipement",
             _first_id("maison_equipements"), f"{year - 1}-10-05",
             f"{year + 1}-10-05", "Classeur fictif Maison"),
            ("Testament fictif (registre seul)", "Testament / procuration",
             "membre", camille, f"{year - 4}-01-20", "",
             "Chez le notaire fictif"),
        )
        for title, doc_type, entity_type, entity_id, doc_date, expiry, lieu in _demo_docs:
            doc_id = _insert(
                conn, "documents_registre", household_id="demo",
                title=title, doc_type=doc_type,
                reference="Référence fictive", location=lieu,
                summary="Document fictif de démonstration, aucun fichier.",
                informed_person="Camille et Thomas (fictifs)",
                doc_date=doc_date, expiry_date=expiry,
                visibility="foyer", demo_fictif=1,
                created_by="demo@gestimenage.local")
            if entity_id:
                _insert(conn, "documents_liens", household_id="demo",
                        document_id=doc_id, entity_type=entity_type,
                        entity_id=entity_id, entity_label="Fiche fictive")
    except Exception:
        pass

    # La démo utilise le compte des opérations : ses courants n’agissent pas comme compte ménage.
    conn.execute("PRAGMA foreign_keys = ON")
    _set_setting(conn, "demo_seed", DEMO_SEED_VERSION)
    _set_setting(conn, "demo_seed_date", today.isoformat())
    return {
        "version": DEMO_SEED_VERSION,
        "members": 4,
        "projects": 10,
        "trips": 5,
        "pets": 6,
        "practitioners": 5,
        "health_records": 12,
        "insurance_companies": 3,
        "insurance_policies": 9,
        "leisure_activities": 8,
        "household_events": 9,
        "transactions": len(transactions),
        "generated_on": today.isoformat(),
    }
