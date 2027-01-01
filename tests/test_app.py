import os
import re
import tempfile
import unittest
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from openpyxl import Workbook


TEMP_DIR = tempfile.TemporaryDirectory()
os.environ["GESTIMENAGE_DB"] = str(Path(TEMP_DIR.name) / "test.sqlite3")

import app as budget_app


def workbook_bytes():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Bilan année 2026"
    months = ["Janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
    sheet.append([None, None, "Origine", *months])
    sheet.append(["Entrées spéciales:", "Salaire", "Salaire", 1000, *([0] * 11)])
    sheet.append(["Dépenses :", "Énergie", "Énergie", 125, *([0] * 11)])
    sheet.append(["Total:", None, None, 1125, *([0] * 11)])
    sheet.append(["Compte titres", "Patrimoine", "Placement", 99999, *([0] * 11)])

    old_sheet = workbook.create_sheet("Bilan année 2025")
    old_sheet.append([None, None, *months])
    old_sheet.append(["Entrées spéciales:", "Loyer", 700, *([0] * 11)])
    old_sheet.append(["Dépenses :", "À catégoriser", 90, *([0] * 11)])

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


class BudgetAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        with budget_app.connect_db() as db:
            db.execute("DELETE FROM transactions")
            db.execute("DELETE FROM recurring")
            db.execute("DELETE FROM month_balances")
            db.execute("DELETE FROM rent_year_archives")
            db.execute("DELETE FROM rent_payments")
            db.execute("DELETE FROM loan_payments")
            db.execute("DELETE FROM loans")
            db.execute("DELETE FROM property_tenancies")
            db.execute("DELETE FROM app_settings")
            db.execute("DELETE FROM properties")
            db.execute("DELETE FROM savings_accounts")
            db.execute("DELETE FROM member_social_events")
            db.execute("DELETE FROM member_languages")
            db.execute("DELETE FROM project_links")
            db.execute("DELETE FROM project_events")
            db.execute("DELETE FROM project_steps")
            db.execute("DELETE FROM trips")
            db.execute("DELETE FROM household_projects")
            db.execute("DELETE FROM insurance_policy_history")
            db.execute("DELETE FROM insurance_policies")
            db.execute("DELETE FROM insurance_companies")
            db.execute("DELETE FROM leisure_history")
            db.execute("DELETE FROM leisure_activities")
            db.execute("DELETE FROM household_events")
            db.execute("DELETE FROM members")
        # Les copies de sauvegarde du test précédent ne doivent pas interférer,
        # et le contrôle périodique de la sauvegarde automatique repart à zéro.
        backup_dir = budget_app._backup_dir_path()
        if backup_dir.exists():
            for entry in backup_dir.iterdir():
                if entry.is_file():
                    entry.unlink()
        budget_app._BACKUP_TICK_AT = 0.0

    def test_import_parser_recognizes_shifted_month_columns_and_sections(self):
        sheets = budget_app.parse_workbook(workbook_bytes())
        self.assertEqual([sheet["year"] for sheet in sheets], [2026, 2025])
        current = sheets[0]["items"]
        self.assertEqual([(item["kind"], item["label"], item["category"], item["amount"]) for item in current], [
            ("income", "Salaire", "Salaire", 1000.0),
            ("expense", "Énergie", "Énergie", 125.0),
        ])
        self.assertEqual(sheets[1]["items"][0]["category"], "À classer")

    def test_split_transaction_is_reflected_in_dashboard_categories(self):
        response = self.client.post("/api/transactions", json={
            "date": "2026-03-05", "kind": "expense", "label": "Courses",
            "amount": 150, "allocations": [
                {"category": "Courses", "amount": 100},
                {"category": "Famille", "amount": 50},
            ],
        })
        self.assertEqual(response.status_code, 201)
        dashboard = self.client.get("/api/dashboard?year=2026").get_json()
        self.assertEqual(dashboard["expense"], 150)
        categories = {item["category"]: item["amount"] for item in dashboard["categories"]["expense"]}
        self.assertEqual(categories, {"Courses": 100, "Famille": 50})

    def test_dashboard_periods_year_semester_quarter_and_month(self):
        past_year = budget_app.date.today().year - 1
        entries = [
            (f"{past_year}-01-10", "income", "Salaire", "Salaire", 1000),
            (f"{past_year}-01-15", "expense", "Loyer", "Logement", 400),
            (f"{past_year}-04-10", "income", "Salaire", "Salaire", 900),
            (f"{past_year}-04-15", "expense", "Loyer", "Logement", 300),
            (f"{past_year}-07-10", "income", "Salaire", "Salaire", 800),
            (f"{past_year}-07-15", "expense", "Loyer", "Logement", 500),
            (f"{past_year}-10-10", "income", "Salaire", "Salaire", 700),
            (f"{past_year}-10-15", "expense", "Loyer", "Logement", 600),
        ]
        for day, kind, label, category, amount in entries:
            self.assertEqual(self.client.post("/api/transactions", json={
                "date": day, "kind": kind, "label": label, "amount": amount,
                "allocations": [{"category": category, "amount": amount}],
            }).status_code, 201)

        year_data = self.client.get(f"/api/dashboard?year={past_year}").get_json()
        self.assertEqual(year_data["period"], "year")
        self.assertEqual((year_data["income"], year_data["expense"], year_data["balance"]), (3400, 1800, 1600))
        self.assertEqual(len(year_data["series"]), 12)
        self.assertEqual(year_data["series"][0]["label"], "Janv.")
        self.assertEqual(year_data["series"][3]["label"], "Avr.")
        self.assertEqual(year_data["series"][4]["label"], "Mai")
        self.assertEqual(year_data["transaction_count"], 8)
        self.assertEqual(year_data["period_badge"], "ANNUEL")

        quarter_data = self.client.get(f"/api/dashboard?year={past_year}&period=quarter&quarter=1").get_json()
        self.assertEqual((quarter_data["income"], quarter_data["expense"]), (1000, 400))
        self.assertEqual((quarter_data["start_month"], quarter_data["end_month"]), (1, 3))
        self.assertEqual([item["month"] for item in quarter_data["series"]], [1, 2, 3])
        self.assertEqual(quarter_data["period_short"], f"T1 {past_year}")
        self.assertEqual(quarter_data["period_badge"], "TRIMESTRIEL")
        self.assertEqual(quarter_data["transaction_count"], 2)

        last_quarter = self.client.get(f"/api/dashboard?year={past_year}&period=quarter&quarter=4").get_json()
        self.assertEqual((last_quarter["income"], last_quarter["expense"]), (700, 600))
        self.assertEqual([item["month"] for item in last_quarter["series"]], [10, 11, 12])

        semester_data = self.client.get(f"/api/dashboard?year={past_year}&period=semester&semester=1").get_json()
        self.assertEqual((semester_data["income"], semester_data["expense"]), (1900, 700))
        self.assertEqual(len(semester_data["series"]), 6)
        self.assertEqual(semester_data["period_short"], f"S1 {past_year}")
        second_semester = self.client.get(f"/api/dashboard?year={past_year}&period=semester&semester=2").get_json()
        self.assertEqual((second_semester["income"], second_semester["expense"]), (1500, 1100))
        self.assertEqual([item["month"] for item in second_semester["series"]], [7, 8, 9, 10, 11, 12])

        month_data = self.client.get(f"/api/dashboard?year={past_year}&period=month&month=4").get_json()
        self.assertEqual((month_data["income"], month_data["expense"]), (900, 300))
        self.assertEqual(month_data["period_short"], f"Avr. {past_year}")
        self.assertEqual(month_data["period_badge"], "MENSUEL")
        self.assertLessEqual(len(month_data["series"]), 5)
        self.assertEqual(month_data["series"][0]["label"], "S1")
        self.assertEqual(sum(item["income"] for item in month_data["series"]), 900)
        self.assertEqual(sum(item["expense"] for item in month_data["series"]), 300)
        self.assertEqual({item["category"] for item in month_data["categories"]["income"]}, {"Salaire"})

        # Catégories et activité récente limitées à la période.
        self.assertEqual({item["category"] for item in quarter_data["categories"]["expense"]}, {"Logement"})
        self.assertEqual(quarter_data["transaction_count"], 2)

        # Validation de période.
        self.assertEqual(self.client.get(f"/api/dashboard?year={past_year}&period=quarter&quarter=9").status_code, 400)
        self.assertEqual(self.client.get(f"/api/dashboard?year={past_year}&period=semester&semester=3").status_code, 400)
        self.assertEqual(self.client.get(f"/api/dashboard?year={past_year}&period=month&month=13").status_code, 400)
        self.assertEqual(self.client.get(f"/api/dashboard?year={past_year}&period=decade").status_code, 400)

        # Les périodes à venir sont désormais consultables (opérations futures autorisées).
        today = budget_app.date.today()
        future_month = self.client.get(f"/api/dashboard?year={today.year + 1}&period=month&month=1")
        self.assertEqual(future_month.status_code, 200)
        self.assertEqual((future_month.get_json()["income"], future_month.get_json()["expense"]), (0, 0))
        future_quarter = self.client.get(f"/api/dashboard?year={today.year + 1}&period=quarter&quarter=1")
        self.assertEqual(future_quarter.status_code, 200)
        current_month = self.client.get(f"/api/dashboard?year={today.year}&period=month&month={today.month}")
        self.assertEqual(current_month.status_code, 200)
        self.assertEqual(current_month.get_json()["period"], "month")

    def test_dashboard_account_balance_includes_the_opening_amount(self):
        past_year = budget_app.date.today().year - 1
        for day, kind, label, category, amount in (
            (f"{past_year}-10-05", "income", "Salaire", "Salaire", 2000),
            (f"{past_year}-10-15", "expense", "Loyer", "Logement", 700),
            (f"{past_year}-11-05", "income", "Salaire", "Salaire", 2000),
            (f"{past_year}-11-15", "expense", "Loyer", "Logement", 800),
        ):
            self.assertEqual(self.client.post("/api/transactions", json={
                "date": day, "kind": kind, "label": label, "amount": amount,
                "allocations": [{"category": category, "amount": amount}],
            }).status_code, 201)

        # Sans montant sur compte : recettes − dépenses = solde du compte.
        no_opening = self.client.get(f"/api/dashboard?year={past_year}&period=month&month=11").get_json()
        self.assertFalse(no_opening["opening_recorded"])
        self.assertEqual(no_opening["opening_balance"], 0)
        self.assertEqual((no_opening["income"], no_opening["expense"]), (2000, 800))
        self.assertEqual((no_opening["net_balance"], no_opening["balance"], no_opening["account_balance"]), (1200, 1200, 1200))
        self.assertEqual(
            [item["category"] for item in no_opening["categories"]["income"]], ["Salaire"],
        )

        # Montant sur compte positif au 1er novembre : c'est la première entrée du mois.
        self.assertEqual(self.client.put("/api/month-opening", json={
            "year": past_year, "month": 11, "opening": 500,
        }).status_code, 200)
        month = self.client.get(f"/api/dashboard?year={past_year}&period=month&month=11").get_json()
        self.assertTrue(month["opening_recorded"])
        self.assertEqual((month["opening_balance"], month["net_income"], month["net_expense"], month["net_balance"]),
                         (500, 2000, 800, 1200))
        self.assertEqual((month["income"], month["expense"], month["balance"]), (2500, 800, 1700))
        self.assertEqual(month["account_balance"], month["balance"])
        self.assertEqual(month["closing_balance"], 1700)
        # La différence des montants affichés donne bien le solde.
        self.assertEqual(round(month["income"] - month["expense"], 2), month["account_balance"])
        income_categories = {item["category"]: item["amount"] for item in month["categories"]["income"]}
        self.assertEqual(income_categories, {"Salaire": 2000, "Montant sur compte": 500})
        # Le montant sur compte figure en tête du classement des recettes (tri décroissant).
        self.assertEqual(month["categories"]["income"][0]["category"], "Salaire")
        self.assertEqual(sum(item["amount"] for item in month["categories"]["income"]), month["income"])
        # Identique au solde du compte affiché dans Opérations pour le même mois.
        summary = self.client.get(f"/api/month-summary?year={past_year}&month=11").get_json()
        self.assertEqual(month["account_balance"], summary["closing_balance"])
        self.assertEqual(month["account_balance"], round(summary["opening_balance"] + summary["income"] - summary["expense"], 2))

        # Montant sur compte négatif : c'est une dette, comptée en dépenses.
        self.assertEqual(self.client.put("/api/month-opening", json={
            "year": past_year, "month": 11, "opening": -300,
        }).status_code, 200)
        negative = self.client.get(f"/api/dashboard?year={past_year}&period=month&month=11").get_json()
        self.assertEqual((negative["opening_balance"], negative["income"], negative["expense"], negative["balance"]),
                         (-300, 2000, 1100, 900))
        self.assertEqual(negative["account_balance"], 900)
        self.assertEqual(round(negative["income"] - negative["expense"], 2), negative["account_balance"])
        expense_categories = {item["category"]: item["amount"] for item in negative["categories"]["expense"]}
        self.assertEqual(expense_categories, {"Logement": 800, "Dette (montant sur compte)": 300})
        self.assertEqual(sum(item["amount"] for item in negative["categories"]["expense"]), negative["expense"])
        negative_summary = self.client.get(f"/api/month-summary?year={past_year}&month=11").get_json()
        self.assertEqual(negative["account_balance"], negative_summary["closing_balance"])
        # Le taux d'épargne reste calculé sur les opérations réelles.
        self.assertEqual(month["savings_rate"], 60.0)

        # Trimestre : part du montant sur compte du 1er mois de la période (octobre).
        self.assertEqual(self.client.put("/api/month-opening", json={
            "year": past_year, "month": 10, "opening": 1000,
        }).status_code, 200)
        self.assertEqual(self.client.put("/api/month-opening", json={
            "year": past_year, "month": 11, "opening": 500,
        }).status_code, 200)
        quarter = self.client.get(f"/api/dashboard?year={past_year}&period=quarter&quarter=4").get_json()
        self.assertTrue(quarter["opening_recorded"])
        self.assertEqual((quarter["opening_balance"], quarter["income"], quarter["expense"], quarter["balance"]),
                         (1000, 5000, 1500, 3500))
        self.assertEqual(quarter["account_balance"], 3500)
        self.assertEqual({item["category"] for item in quarter["categories"]["income"]},
                         {"Salaire", "Montant sur compte"})
        # Le mois de novembre suit toujours son propre montant sur compte.
        self.assertEqual(self.client.get(f"/api/dashboard?year={past_year}&period=month&month=11").get_json()["account_balance"], 1700)

        # Année : janvier n'a pas de montant sur compte, le solde reste la balance nette.
        year_data = self.client.get(f"/api/dashboard?year={past_year}").get_json()
        self.assertFalse(year_data["opening_recorded"])
        self.assertEqual(year_data["opening_balance"], 0)
        self.assertEqual((year_data["income"], year_data["expense"]), (4000, 1500))
        self.assertEqual(year_data["account_balance"], year_data["balance"])
        self.assertEqual(year_data["account_balance"], 2500)

    def test_recurring_generation_is_idempotent_for_a_month(self):
        created = self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Électricité", "category": "Énergie", "amount": 80, "day": 31,
        })
        self.assertEqual(created.status_code, 201)
        first = self.client.post("/api/recurring/generate", json={"year": 2026, "month": 2})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.get_json()["created"], 1)

        second = self.client.post("/api/recurring/generate", json={"year": 2026, "month": 2})
        self.assertEqual(second.status_code, 409)
        payload = second.get_json()
        self.assertTrue(payload["requires_confirmation"])
        self.assertEqual(payload["conflicts"][0]["reason"], "already_exists")
        self.assertEqual(payload["conflicts"][0]["existing_amount"], 80)
        self.assertEqual(payload["conflicts"][0]["template_amount"], 80)

        forced = self.client.post("/api/recurring/generate", json={"year": 2026, "month": 2, "force": True})
        self.assertEqual(forced.status_code, 200)
        self.assertEqual((forced.get_json()["created"], forced.get_json()["updated"], forced.get_json()["skipped"]), (0, 0, 1))

        transactions = self.client.get("/api/transactions?year=2026&month=2").get_json()
        self.assertEqual(len(transactions), 1)
        self.assertEqual(transactions[0]["date"], "2026-02-28")

    def test_recurring_generation_for_quarter_and_year(self):
        past_year = budget_app.date.today().year - 1
        self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Assurance", "category": "Assurances", "amount": 60, "day": 15,
        })
        quarter = self.client.post("/api/recurring/generate", json={"year": past_year, "period": "quarter", "quarter": 2})
        self.assertEqual(quarter.status_code, 200)
        self.assertEqual(quarter.get_json()["created"], 3)
        self.assertEqual(quarter.get_json()["months"], [4, 5, 6])
        self.assertEqual(len(self.client.get(f"/api/transactions?year={past_year}").get_json()), 3)

        year = self.client.post("/api/recurring/generate", json={"year": past_year, "period": "year", "force": True})
        self.assertEqual(year.status_code, 200)
        self.assertEqual((year.get_json()["created"], year.get_json()["skipped"]), (9, 3))
        self.assertEqual(year.get_json()["months"], list(range(1, 13)))
        months = sorted({item["date"][5:7] for item in self.client.get(f"/api/transactions?year={past_year}").get_json()})
        self.assertEqual(months, [f"{month:02d}" for month in range(1, 13)])

    def test_recurring_generation_detects_amount_difference_and_updates_on_confirmation(self):
        created = self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Énergie", "category": "Énergie", "amount": 80, "day": 1,
        })
        recurring_id = created.get_json()["id"]
        self.client.post("/api/recurring/generate", json={"year": 2026, "month": 3})
        self.client.put(f"/api/recurring/{recurring_id}", json={
            "kind": "expense", "label": "Énergie", "category": "Énergie", "amount": 95, "day": 1,
        })

        conflict = self.client.post("/api/recurring/generate", json={"year": 2026, "month": 3})
        self.assertEqual(conflict.status_code, 409)
        details = conflict.get_json()["conflicts"][0]
        self.assertEqual(details["reason"], "amount_diff")
        self.assertEqual((details["existing_amount"], details["template_amount"]), (80, 95))

        forced = self.client.post("/api/recurring/generate", json={"year": 2026, "month": 3, "force": True})
        self.assertEqual(forced.status_code, 200)
        self.assertEqual((forced.get_json()["created"], forced.get_json()["updated"], forced.get_json()["skipped"]), (0, 1, 0))
        transaction = self.client.get("/api/transactions?year=2026&month=3").get_json()[0]
        self.assertEqual(transaction["amount"], 95)

    def test_editing_recurring_model_does_not_change_existing_occurrences(self):
        created = self.client.post("/api/recurring", json={
            "kind": "income", "label": "Salaire", "category": "Salaire", "amount": 2400, "day": 28,
        })
        recurring_id = created.get_json()["id"]
        self.client.post("/api/recurring/generate", json={"year": 2026, "month": 2})

        updated = self.client.put(f"/api/recurring/{recurring_id}", json={
            "kind": "income", "label": "Salaire ajusté", "category": "Salaire", "amount": 2500, "day": 28,
        })
        transaction = self.client.get("/api/transactions?year=2026&month=2").get_json()[0]
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["amount"], 2500)
        self.assertEqual(transaction["amount"], 2400)
        self.assertEqual(transaction["label"], "Salaire")

    def test_month_summary_compares_income_expense_and_previous_month(self):
        for payload in (
            {"date": "2026-01-10", "kind": "income", "label": "Salaire", "amount": 1000},
            {"date": "2026-01-15", "kind": "expense", "label": "Loyer", "amount": 400},
            {"date": "2026-02-10", "kind": "income", "label": "Salaire", "amount": 1000},
            {"date": "2026-02-15", "kind": "expense", "label": "Loyer", "amount": 600},
        ):
            self.assertEqual(self.client.post("/api/transactions", json=payload).status_code, 201)

        response = self.client.get("/api/month-summary?year=2026&month=2")
        data = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual((data["income"], data["expense"], data["balance"]), (1000, 600, 400))
        self.assertEqual(data["savings_rate"], 40.0)
        self.assertEqual(data["previous"]["expense"], 400)
        self.assertEqual(data["expense_change_pct"], 50.0)
        self.assertEqual(data["balance_change"], -200.0)
        self.assertEqual(len(data["series"]), 12)
        self.assertEqual(data["series"][1]["balance"], 400)

    def test_member_profile_fields_are_saved_and_updateable(self):
        created = self.client.post("/api/members", json={
            "name": "Alex", "relationship": "Père", "dependent": True,
            "marital_status": "Marié", "birth_date": "1980-03-12",
        })
        self.assertEqual(created.status_code, 201)
        member_id = created.get_json()["id"]
        member = self.client.get("/api/members").get_json()[0]
        self.assertEqual((member["relationship"], member["dependent"], member["marital_status"], member["birth_date"]),
                         ("Père", 1, "Marié", "1980-03-12"))

        self.client.post("/api/transactions", json={
            "date": "2026-03-01", "kind": "income", "label": "Salaire", "member": "Alex", "amount": 100,
        })
        updated = self.client.put(f"/api/members/{member_id}", json={
            "name": "Alexandre", "relationship": "Autre parenté", "dependent": False,
            "marital_status": "Cohabitant", "birth_date": "1981-04-20",
        })
        self.assertEqual(updated.status_code, 200)
        member = self.client.get("/api/members").get_json()[0]
        self.assertEqual((member["name"], member["relationship"], member["dependent"], member["marital_status"], member["birth_date"]),
                         ("Alexandre", "Autre parenté", 0, "Cohabitant", "1981-04-20"))
        transaction = self.client.get("/api/transactions?year=2026").get_json()[0]
        self.assertEqual(transaction["member"], "Alexandre")

        invalid = self.client.post("/api/members", json={"name": "Sam", "relationship": "Cousin"})
        self.assertEqual(invalid.status_code, 400)

    def test_member_social_situation_pay_primes_career_and_medians(self):
        # Situation sociale : statut, salaire mensuel, primes, chèques repas, vue mensuelle et
        # projection annuelle, comparaison aux médianes et parcours de carrière.
        reference = {
            "year": 2022, "hourly_belgium": 23.84, "hourly_europe": 14.91,
            "hours_per_month": 164.67, "monthly_belgium": 3925.73, "monthly_europe": 2455.23,
            "source": "Eurostat — test", "source_url": "https://example.test", "hours_note": "38 h",
            "origin": "eurostat", "stale": False, "fetched_at": "2026-01-01T00:00:00",
        }
        with patch.object(budget_app, "_load_social_reference", return_value=reference):
            created = self.client.post("/api/members", json={
                "name": "Alex", "relationship": "Père", "birth_date": "1980-03-12",
                "social_status": "Travailleur salarié", "social_since": "2019-09-01",
                "employer": "Banque Fortis", "sector": "Finance / assurances",
                "job_title": "Analyste crédit", "work_regime": "Temps plein",
                "salary_gross": 3850, "salary_net": 2480,
                "prime_13th": 100, "prime_holiday": 92, "prime_annual": 1200,
                "meal_voucher_value": 8, "meal_voucher_days": 20, "meal_voucher_share": 75,
            })
            self.assertEqual(created.status_code, 201)
            member = created.get_json()
            member_id = member["id"]
            social = member["social"]
            self.assertEqual(social["status"], "Travailleur salarié")
            self.assertEqual((social["employer"], social["sector"], social["job_title"]), ("Banque Fortis", "Finance / assurances", "Analyste crédit"))
            # Vue mensuelle : salaire + 13e mois (100 %) + pécule (92 %) + autres primes lissées.
            monthly = social["monthly"]
            self.assertEqual(monthly["gross_base"], 3850)
            self.assertEqual(monthly["net_base"], 2480)
            self.assertEqual(monthly["prime_13th"], 320.83)       # 3 850 × 100 % ÷ 12
            self.assertEqual(monthly["prime_holiday"], 295.17)    # 3 850 × 92 % ÷ 12
            self.assertEqual(monthly["prime_other"], 100.0)       # 1 200 ÷ 12
            self.assertEqual(monthly["gross"], 4566.0)
            self.assertEqual(monthly["net"], 2941.22)
            # Chèques repas : 8 € × 20 jours = 160 €, dont 75 % employeur et 25 % travailleur.
            self.assertEqual(monthly["meal_vouchers"], 160.0)
            self.assertEqual(monthly["meal_vouchers_employer"], 120.0)
            self.assertEqual(monthly["meal_vouchers_employee"], 40.0)
            # Projection annuelle : 12 mois + 13e mois + pécule + autres primes.
            annual = social["annual"]
            self.assertEqual(annual["prime_13th"], 3850.0)
            self.assertEqual(annual["prime_holiday"], 3542.0)
            self.assertEqual(annual["gross"], 54792.0)            # 46 200 + 3 850 + 3 542 + 1 200
            self.assertEqual(annual["net"], 35294.59)
            self.assertEqual(annual["meal_vouchers"], 1920.0)
            self.assertEqual(annual["meal_vouchers_employee"], 480.0)
            # Comparaison aux salaires médians (mensuels bruts).
            comparison = social["comparison"]
            self.assertEqual(comparison["belgium"]["percent"], 98)   # 3 850 / 3 925,73
            self.assertEqual(comparison["belgium"]["position"], "Dans la médiane")
            self.assertEqual(comparison["europe"]["percent"], 157)   # 3 850 / 2 455,23
            self.assertEqual(comparison["europe"]["position"], "Au-dessus de la médiane")
            self.assertAlmostEqual(comparison["belgium"]["delta"], -75.73, places=2)
            self.assertTrue(social["seniority"]["months"] > 0)

            # Parcours de carrière : embauche puis promotion, avec évolution calculée.
            step_one = self.client.post(f"/api/members/{member_id}/social-events", json={
                "date": "2019-09-01", "kind": "Embauche", "title": "Analyste junior",
                "employer": "Banque Fortis", "salary_gross": 2950,
            })
            self.assertEqual(step_one.status_code, 201)
            self.assertEqual(step_one.get_json()["social"]["career"]["start_gross"], 2950.0)
            step_two = self.client.post(f"/api/members/{member_id}/social-events", json={
                "date": "2023-05-01", "kind": "Promotion", "title": "Analyste crédit", "salary_gross": 3850,
            })
            self.assertEqual(step_two.status_code, 201)
            career = step_two.get_json()["social"]["career"]
            self.assertEqual(career["start_gross"], 2950.0)
            self.assertEqual(career["delta"], 900.0)
            self.assertEqual(career["delta_percent"], 30.5)
            self.assertEqual(len(step_two.get_json()["social_events"]), 2)
            event_id = step_two.get_json()["social_events"][-1]["id"]
            edited = self.client.put(f"/api/member-social-events/{event_id}", json={
                "date": "2023-06-01", "kind": "Promotion", "title": "Analyste crédit senior", "salary_gross": 3900,
            })
            self.assertEqual(edited.status_code, 200)
            self.assertEqual(edited.get_json()["social_events"][-1]["title"], "Analyste crédit senior")
            removed = self.client.delete(f"/api/member-social-events/{event_id}")
            self.assertEqual(removed.status_code, 200)
            self.assertEqual(len(removed.get_json()["social_events"]), 1)
            self.assertEqual(self.client.delete(f"/api/member-social-events/{event_id}").status_code, 404)

            # L’étape exige une date ; un membre sans statut étudiant garde les champs vides.
            self.assertEqual(self.client.post(f"/api/members/{member_id}/social-events", json={"kind": "Diplôme"}).status_code, 400)
            student = self.client.post("/api/members", json={
                "name": "Léa", "social_status": "Étudiant", "study_level": "Master",
                "study_field": "Économie", "study_end": "2027-06-30", "social_goal": "Diplôme en 2027",
            }).get_json()
            self.assertEqual((student["study_level"], student["study_field"], student["study_end"]), ("Master", "Économie", "2027-06-30"))
            self.assertEqual(student["social"]["goal"], "Diplôme en 2027")
            self.assertEqual(student["social"]["monthly"]["gross"], 0)

            # La liste des membres porte la situation sociale complète.
            listed = self.client.get("/api/members").get_json()
            self.assertEqual(len(listed), 2)
            self.assertIn("social", listed[0])
            self.assertIn("social_events", listed[0])

        # Validations propres à la situation sociale.
        invalid = [
            ({"name": "X", "social_status": "Sans statut connu"}, "statut social"),
            ({"name": "X", "salary_gross": 2000, "salary_net": 2500}, "net"),
            ({"name": "X", "prime_13th": 900}, "13e mois"),
            ({"name": "X", "prime_holiday": -5}, "pécule de vacances"),
            ({"name": "X", "meal_voucher_days": 40}, "chèques repas"),
            ({"name": "X", "meal_voucher_share": 120}, "part patronale"),
            ({"name": "X", "study_level": "Doctorat honoris causa"}, "études"),
            ({"name": "X", "sector": "Pêche spatiale"}, "secteur"),
            ({"name": "X", "work_regime": "Nuit"}, "régime"),
        ]
        for payload, expected in invalid:
            with self.subTest(payload=list(payload.values())):
                response = self.client.post("/api/members", json=payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn(expected, response.get_json()["error"].lower())

        # Assistant de calcul brut ↔ net (modèle belge simplifié) et aller-retour.
        converted = self.client.post("/api/social/salary-conversion", json={"gross": 3926})
        self.assertEqual(converted.status_code, 200)
        body = converted.get_json()
        self.assertAlmostEqual(body["net_monthly"], 2590.17, places=2)
        self.assertAlmostEqual(body["onss_monthly"], 513.13, places=2)
        self.assertAlmostEqual(body["net_monthly"] + body["onss_monthly"] + body["tax_monthly"], 3926.0, delta=0.02)
        reverse = self.client.post("/api/social/salary-conversion", json={"net": body["net_monthly"]}).get_json()
        self.assertAlmostEqual(reverse["gross_monthly"], 3926.0, delta=1.0)
        self.assertEqual(self.client.post("/api/social/salary-conversion", json={}).status_code, 400)

        # Référence des salaires médians : valeurs positives, source Eurostat et conversion mensuelle.
        reference_response = self.client.get("/api/social/reference")
        self.assertEqual(reference_response.status_code, 200)
        loaded = reference_response.get_json()
        self.assertGreater(loaded["monthly_belgium"], loaded["monthly_europe"])
        self.assertGreater(loaded["hourly_belgium"], 0)
        self.assertIn("Eurostat", loaded["source"])
        self.assertAlmostEqual(loaded["monthly_belgium"], round(loaded["hourly_belgium"] * loaded["hours_per_month"], 2), places=2)

        # L’interface expose les onglets, les champs sociaux, le parcours et l’assistant.
        page = self.client.get("/").get_data(as_text=True)
        for marker in ('id="memberTabSocial"', 'name="prime_13th"', 'name="prime_holiday"', 'name="meal_voucher_value"',
                       'id="memberCareerEvents"', 'id="memberPayrollCompute"', 'id="householdSocialSummary"'):
            self.assertIn(marker, page)
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("SOCIAL_FIELD_GROUPS", script)
        self.assertIn("memberSocialLine", script)
        self.assertIn("computeMemberPayroll", script)

    def test_member_school_path_languages_projects_and_generative_cv(self):
        # Parcours scolaire, langues (CECRL), projets majeurs et CV génératif (sections + Markdown).
        created = self.client.post("/api/members", json={
            "name": "Alex Dupont", "relationship": "Père", "birth_date": "1980-03-12",
            "marital_status": "Marié", "city": "Bruxelles", "phone": "+32 470 12 34 56",
            "email": "alex@example.be", "cv_profile": "Analyste crédit, 10 ans d’expérience.",
            "cv_skills": "Analyse financière\nExcel avancé; SQL\nGestion de projet",
            "social_status": "Travailleur salarié", "social_since": "2019-09-01",
            "employer": "Banque Fortis", "job_title": "Analyste crédit",
            "salary_gross": 3850, "salary_net": 2480,
        })
        self.assertEqual(created.status_code, 201)
        member_id = created.get_json()["id"]

        # Parcours scolaire : deux formations avec période et niveau d'études.
        school = [
            {"track": "scolarite", "date": "2014-09-01", "end_date": "2019-06-30", "kind": "Diplôme",
             "title": "Master en sciences économiques", "employer": "UCLouvain", "level": "Master",
             "note": "Grande distinction"},
            {"track": "scolarite", "date": "2011-09-01", "end_date": "2014-06-30", "kind": "Année scolaire",
             "title": "Secondaire supérieur", "employer": "Athénée Royal Uccle", "level": "Secondaire supérieur"},
        ]
        for payload in school:
            response = self.client.post(f"/api/members/{member_id}/social-events", json=payload)
            self.assertEqual(response.status_code, 201)
        # Parcours professionnel : un poste clos et un poste en cours.
        poste = self.client.post(f"/api/members/{member_id}/social-events", json={
            "track": "professionnel", "date": "2019-09-01", "end_date": "2023-04-30", "kind": "Poste",
            "job_title": "Analyste junior", "employer": "Banque Fortis", "salary_gross": 2950, "salary_net": 1950,
        })
        self.assertEqual(poste.status_code, 201)
        self.client.post(f"/api/members/{member_id}/social-events", json={
            "track": "professionnel", "date": "2023-05-01", "end_date": "", "kind": "Promotion",
            "job_title": "Analyste crédit", "employer": "Banque Fortis", "salary_gross": 3850, "salary_net": 2480,
            "note": "Responsable du portefeuille PME.",
        })
        # Projet majeur.
        project = self.client.post(f"/api/members/{member_id}/social-events", json={
            "track": "projet", "date": "2024-01-01", "end_date": "2024-12-31", "kind": "Projet",
            "title": "Migration du scoring crédit", "employer": "Banque Fortis", "job_title": "Chef de projet",
            "note": "Refonte du modèle, équipe de 6 personnes.",
        })
        self.assertEqual(project.status_code, 201)
        # Langues : la langue maternelle est classée avant les niveaux CECRL.
        for payload in (
            {"language": "Néerlandais", "cefr_level": "B1", "certification": "Certificat Selor"},
            {"language": "Français", "cefr_level": "Langue maternelle"},
            {"language": "Anglais", "cefr_level": "C1"},
        ):
            self.assertEqual(self.client.post(f"/api/members/{member_id}/languages", json=payload).status_code, 201)
        record = self.client.get("/api/members").get_json()[0]
        self.assertEqual([item["language"] for item in record["languages"]], ["Français", "Anglais", "Néerlandais"])
        self.assertEqual([item["track"] for item in record["social_events"]].count("scolarite"), 2)
        self.assertEqual([item["track"] for item in record["social_events"]].count("projet"), 1)
        # L'évolution de carrière ne tient compte que du parcours professionnel.
        self.assertEqual(record["social"]["career"]["start_gross"], 2950.0)
        self.assertEqual(record["social"]["career"]["delta"], 900.0)

        # CV génératif : sections classiques, ordre chronologique inverse et période lisible.
        cv = self.client.get(f"/api/members/{member_id}/cv").get_json()
        self.assertEqual(cv["name"], "Alex Dupont")
        self.assertEqual(cv["headline"], "Analyste crédit · Banque Fortis")
        self.assertEqual(cv["contact"]["city"], "Bruxelles")
        self.assertEqual(cv["contact"]["birth_label"], "Né(e) le 12/03/1980")
        self.assertEqual(cv["profile"], "Analyste crédit, 10 ans d’expérience.")
        self.assertEqual(cv["skills"], ["Analyse financière", "Excel avancé", "SQL", "Gestion de projet"])
        self.assertEqual(cv["missing"], [])
        # Expériences : la plus récente d'abord, celle en cours marquée « aujourd'hui ».
        self.assertEqual([item["title"] for item in cv["experiences"]], ["Analyste crédit", "Analyste junior"])
        self.assertEqual(cv["experiences"][0]["period"], "05/2023 – aujourd’hui")
        self.assertTrue(cv["experiences"][0]["current"])
        self.assertEqual(cv["experiences"][1]["period"], "09/2019 – 04/2023")
        self.assertFalse(cv["experiences"][1]["current"])
        # Formation : la plus récente d'abord, avec le niveau d'études et la période.
        self.assertEqual([item["title"] for item in cv["education"]], ["Master en sciences économiques", "Secondaire supérieur"])
        self.assertEqual(cv["education"][0]["period"], "09/2014 – 06/2019")
        self.assertEqual(cv["education"][0]["role"], "Master")
        self.assertEqual(cv["projects"][0]["title"], "Migration du scoring crédit")
        self.assertEqual(cv["projects"][0]["period"], "01/2024 – 12/2024")
        self.assertEqual([(item["language"], item["cefr_level"]) for item in cv["languages"]],
                         [("Français", "Langue maternelle"), ("Anglais", "C1"), ("Néerlandais", "B1")])
        markdown = cv["markdown"]
        for heading in ("# Alex Dupont", "## Profil", "## Expérience professionnelle", "## Formation",
                        "## Langues", "## Compétences", "## Projets"):
            self.assertIn(heading, markdown)
        self.assertIn("05/2023 – aujourd’hui", markdown)
        self.assertIn("Master en sciences économiques — UCLouvain", markdown)
        self.assertIn("- Néerlandais : B1 — Certificat Selor", markdown)
        self.assertIn("- Français : Langue maternelle", markdown)
        self.assertIn("### Migration du scoring crédit — Banque Fortis", markdown)

        # CV d'un membre sans parcours : la situation actuelle complète l'expérience, les manques sont listés.
        other = self.client.post("/api/members", json={
            "name": "Sam", "social_status": "Travailleur salarié", "social_since": "2022-01-01",
            "employer": "Belgacom", "job_title": "Technicien",
        }).get_json()
        cv_other = self.client.get(f"/api/members/{other['id']}/cv").get_json()
        self.assertEqual(len(cv_other["experiences"]), 1)
        self.assertTrue(cv_other["experiences"][0]["synthetic"])
        self.assertTrue(cv_other["experiences"][0]["current"])
        self.assertEqual(cv_other["experiences"][0]["period"], "01/2022 – aujourd’hui")
        self.assertIn("compétences", cv_other["missing"])
        self.assertIn("formation", cv_other["missing"])
        self.assertEqual(self.client.get("/api/members/999999/cv").status_code, 404)

        # Langues : modification, suppression et validations.
        language_id = record["languages"][1]["id"]
        edited = self.client.put(f"/api/member-languages/{language_id}", json={
            "language": "Anglais", "cefr_level": "C2", "certification": "TOEFL",
        })
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.get_json()["languages"][1]["cefr_level"], "C2")
        removed = self.client.delete(f"/api/member-languages/{language_id}")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(len(removed.get_json()["languages"]), 2)
        self.assertEqual(self.client.delete(f"/api/member-languages/{language_id}").status_code, 404)
        self.assertEqual(self.client.post(f"/api/members/{member_id}/languages", json={"language": "X", "cefr_level": "Z9"}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/members/{member_id}/languages", json={"cefr_level": "B1"}).status_code, 400)

        # Validations du parcours par piste.
        invalid_events = [
            ({"track": "voyage", "date": "2020-01-01", "kind": "Poste"}, "piste"),
            ({"kind": "Poste"}, "date de début"),
            ({"track": "professionnel", "date": "2020-01-01", "end_date": "2019-01-01", "kind": "Poste"}, "fin"),
            ({"track": "scolarite", "date": "2020-01-01", "kind": "Poste"}, "type d’étape"),
            ({"track": "scolarite", "date": "2020-01-01", "title": "X", "level": "Pirate"}, "niveau d’études"),
        ]
        for payload, expected in invalid_events:
            with self.subTest(payload=payload):
                response = self.client.post(f"/api/members/{member_id}/social-events", json=payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn(expected, response.get_json()["error"].lower())
        self.assertEqual(self.client.post("/api/members", json={"name": "X", "email": "pas-un-email"}).status_code, 400)

        # L'interface expose les onglets Parcours / CV, les listes et les actions du CV.
        page = self.client.get("/").get_data(as_text=True)
        for marker in ('id="memberTabParcours"', 'id="memberTabCv"', 'id="memberSchoolList"', 'id="memberProjectList"',
                       'id="memberLanguageList"', 'id="memberEventTrack"', 'id="memberCvOutput"', 'name="cv_profile"',
                       'name="cv_skills"', 'name="event_end"', 'id="memberCvPrint"'):
            self.assertIn(marker, page)
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        for marker in ("renderMemberParcours", "generateMemberCv", "memberFormPayload", "SOCIAL_EVENT_KINDS_BY_TRACK",
                       "printMemberCv", "cv-printing"):
            self.assertIn(marker, script)

    def test_savings_accounts_for_common_and_member(self):
        member_id = self.client.post("/api/members", json={
            "name": "Léa", "relationship": "Fille", "dependent": True,
        }).get_json()["id"]
        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Épargne foyer", "bank": "Belfius", "member_id": None, "balance": 1500, "target": 3000,
        }).status_code, 201)
        created_member_account = self.client.post("/api/savings", json={
            "name": "Livret études", "member_id": member_id, "balance": 450,
        })
        self.assertEqual(created_member_account.status_code, 201)
        account_id = created_member_account.get_json()["id"]

        accounts = self.client.get("/api/savings").get_json()
        self.assertEqual(len(accounts), 2)
        self.assertEqual({account["name"]: account["member_id"] for account in accounts},
                         {"Épargne foyer": None, "Livret études": member_id})
        self.assertEqual({account["account_type"] for account in accounts}, {"Épargne"})

        portfolio = self.client.post("/api/savings", json={
            "name": "Portefeuille actions", "account_type": "Compte titre", "member_id": None,
            "bank": "Keytrade", "balance": 1250, "invested": 1000,
        })
        self.assertEqual(portfolio.status_code, 201)
        self.assertEqual(portfolio.get_json()["account_type"], "Compte titre")
        self.assertEqual(portfolio.get_json()["invested"], 1000)

        for account_type, name in (
            ("Gestion discrétionnaire", "Mandat géré"),
            ("Compte crypto", "Bitcoin"),
            ("Compte spécial", "Réserve projet"),
        ):
            response = self.client.post("/api/savings", json={
                "name": name, "account_type": account_type, "balance": 100,
            })
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.get_json()["account_type"], account_type)

        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Compte inconnu", "account_type": "Assurance-vie", "balance": 10,
        }).status_code, 400)

        updated = self.client.put(f"/api/savings/{account_id}", json={
            "name": "Livret études", "account_type": "Compte spécial", "member_id": member_id,
            "balance": 600, "target": 2000, "invested": 500,
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual((updated.get_json()["balance"], updated.get_json()["account_type"], updated.get_json()["invested"]),
                         (600, "Compte spécial", 500))

        self.client.delete(f"/api/members/{member_id}")
        remaining = self.client.get("/api/savings").get_json()
        self.assertEqual({account["name"] for account in remaining},
                         {"Épargne foyer", "Portefeuille actions", "Mandat géré", "Bitcoin", "Réserve projet"})

    def test_current_accounts_belong_to_members_and_are_counted_separately(self):
        member_id = self.client.post("/api/members", json={
            "name": "Noé", "relationship": "Fils",
        }).get_json()["id"]
        other_id = self.client.post("/api/members", json={
            "name": "Zoé", "relationship": "Fille",
        }).get_json()["id"]

        current = self.client.post("/api/savings", json={
            "name": "Compte courant Noé", "account_type": "Compte courant", "member_id": member_id,
            "bank": "Belfius", "balance": 1250,
        })
        self.assertEqual(current.status_code, 201)
        self.assertEqual(current.get_json()["account_type"], "Compte courant")
        current_id = current.get_json()["id"]

        savings = self.client.post("/api/savings", json={
            "name": "Épargne Noé", "member_id": member_id, "balance": 3000, "target": 5000,
        })
        self.assertEqual(savings.status_code, 201)
        self.client.post("/api/savings", json={
            "name": "Compte courant commun", "account_type": "Compte courant", "member_id": None, "balance": 800,
        })
        self.client.post("/api/savings", json={
            "name": "Compte courant Zoé", "account_type": "Compte courant", "member_id": other_id, "balance": 400,
        })

        members = {member["name"]: member for member in self.client.get("/api/members").get_json()}
        self.assertEqual((members["Noé"]["current_total"], members["Noé"]["savings_total"]), (1250, 3000))
        self.assertEqual((members["Zoé"]["current_total"], members["Zoé"]["savings_total"]), (400, 0))
        self.assertEqual(self.client.get("/api/savings").get_json().__len__(), 4)

        # Un compte courant ne conserve ni objectif ni montant investi.
        updated = self.client.put(f"/api/savings/{current_id}", json={
            "name": "Compte courant Noé", "account_type": "Compte courant", "member_id": member_id,
            "bank": "Belfius", "balance": 1400, "target": None, "invested": None,
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual((updated.get_json()["balance"], updated.get_json()["target"], updated.get_json()["invested"]),
                         (1400, None, None))

        # Le compte courant peut être réaffecté à un membre ou au foyer.
        moved = self.client.put(f"/api/savings/{current_id}", json={
            "name": "Compte courant Noé", "account_type": "Compte courant", "member_id": None, "balance": 1400,
        })
        self.assertEqual(moved.status_code, 200)
        self.assertIsNone(moved.get_json()["member_id"])
        members = {member["name"]: member for member in self.client.get("/api/members").get_json()}
        self.assertEqual((members["Noé"]["current_total"], members["Noé"]["savings_total"]), (0, 3000))

        # Archiver un membre masque ses comptes courants comme ses autres comptes.
        self.client.delete(f"/api/members/{other_id}")
        self.assertEqual({account["name"] for account in self.client.get("/api/savings").get_json()},
                         {"Compte courant Noé", "Épargne Noé", "Compte courant commun"})

    def test_savings_account_number_and_status(self):
        member_id = self.client.post("/api/members", json={"name": "Mila", "relationship": "Fille"}).get_json()["id"]
        created = self.client.post("/api/savings", json={
            "name": "Compte courant Mila", "account_type": "Compte courant", "member_id": member_id,
            "bank": "ING", "account_number": "BE68 5390 0754 7034", "status": "Gelé", "balance": 250,
        })
        self.assertEqual(created.status_code, 201)
        account = created.get_json()
        self.assertEqual((account["account_number"], account["status"]), ("BE68 5390 0754 7034", "Gelé"))
        account_id = account["id"]

        default = self.client.post("/api/savings", json={
            "name": "Épargne par défaut", "bank": "Belfius", "balance": 100,
        })
        self.assertEqual(default.status_code, 201)
        self.assertEqual((default.get_json()["account_number"], default.get_json()["status"]), ("", "Actif"))

        invalid = self.client.post("/api/savings", json={
            "name": "Compte bizarre", "status": "Perdu", "balance": 10,
        })
        self.assertEqual(invalid.status_code, 400)

        updated = self.client.put(f"/api/savings/{account_id}", json={
            "name": "Compte courant Mila", "account_type": "Compte courant", "member_id": member_id,
            "bank": "ING", "account_number": "BE68-5390-0754-7034", "status": "Bloqué", "balance": 250,
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual((updated.get_json()["account_number"], updated.get_json()["status"]),
                         ("BE68-5390-0754-7034", "Bloqué"))

        stored = {item["name"]: item for item in self.client.get("/api/savings").get_json()}
        self.assertEqual((stored["Compte courant Mila"]["account_number"], stored["Compte courant Mila"]["status"]),
                         ("BE68-5390-0754-7034", "Bloqué"))
        self.assertEqual(stored["Épargne par défaut"]["status"], "Actif")

        # Le statut ne retire pas le solde des totaux du membre.
        members = {member["name"]: member for member in self.client.get("/api/members").get_json()}
        self.assertEqual(members["Mila"]["current_total"], 250)
        self.assertEqual(members["Mila"]["savings_total"], 0)

    def test_savings_subtotal_by_type_for_a_member(self):
        member_id = self.client.post("/api/members", json={"name": "John", "relationship": "Père"}).get_json()["id"]
        entries = [
            {"name": "Compte courant John", "account_type": "Compte courant", "bank": "PNB Fortis", "balance": 425},
            {"name": "Épargne + (cpt 2289)", "account_type": "Épargne", "bank": "PNB Fortis",
             "account_number": "2289", "balance": 13000},
            {"name": "Libre (cpt 2868)", "account_type": "Épargne", "bank": "PNB Fortis",
             "account_number": "2868", "balance": 1075},
            {"name": "Épargne Chalon", "account_type": "Épargne", "bank": "Vivium", "balance": 107590},
            {"name": "Compte Titre", "account_type": "Gestion discrétionnaire", "bank": "PNB Fortis",
             "balance": 33587.84},
        ]
        for entry in entries:
            response = self.client.post("/api/savings", json={**entry, "member_id": member_id})
            self.assertEqual(response.status_code, 201)

        accounts = [a for a in self.client.get("/api/savings").get_json() if a["member_id"] == member_id]
        self.assertEqual(len(accounts), 5)
        # Le sous-total « épargne » ne reprend que les comptes de type Épargne.
        savings_accounts = [a for a in accounts if a["account_type"] == "Épargne"]
        self.assertEqual(len(savings_accounts), 3)
        self.assertEqual(round(sum(a["balance"] for a in savings_accounts), 2), 121665.0)
        self.assertEqual({a["bank"] for a in savings_accounts}, {"PNB Fortis", "Vivium"})
        self.assertTrue(any(a["account_number"] == "2289" for a in savings_accounts))
        # Le total « épargne & placements » du membre inclut la gestion discrétionnaire, pas le compte courant.
        members = {member["name"]: member for member in self.client.get("/api/members").get_json()}
        self.assertEqual(members["John"]["current_total"], 425)
        self.assertEqual(members["John"]["savings_total"], round(121665 + 33587.84, 2))

    def test_operations_accounts_designation_and_labels(self):
        john = self.client.post("/api/members", json={"name": "John", "relationship": "Père"}).get_json()["id"]
        vanessa = self.client.post("/api/members", json={"name": "Vanessa", "relationship": "Mère"}).get_json()["id"]

        def create(payload):
            response = self.client.post("/api/savings", json=payload)
            self.assertEqual(response.status_code, 201)
            return response.get_json()

        john_current = create({"name": "Fortis Cpt courant John", "account_type": "Compte courant",
                               "member_id": john, "bank": "PNB Fortis", "balance": 425})
        common_current = create({"name": "Compte du ménage", "account_type": "Compte courant",
                                 "member_id": None, "balance": 1000})
        vanessa_current = create({"name": "Compte Vanessa", "account_type": "Compte courant",
                                  "member_id": vanessa, "balance": 300})
        # Un compte non courant ne peut pas être désigné : le drapeau est ignoré.
        savings = create({"name": "Épargne John", "account_type": "Épargne", "member_id": john,
                          "balance": 5000, "operations_account": True})
        self.assertEqual(savings["operations_account"], 0)
        self.assertEqual(john_current["operations_account"], 0)
        # Par défaut, aucun compte n'est désigné.
        self.assertEqual(self.client.get("/api/savings").get_json()[0]["operations_account"], 0)

        year = budget_app.date.today().year
        month = budget_app.date.today().month
        before = self.client.get(f"/api/month-summary?year={year}&month={month}").get_json()
        self.assertEqual(before["operations_accounts"], [])
        self.assertEqual(self.client.get(f"/api/dashboard?year={year}&period=month&month={month}")
                         .get_json()["operations_accounts"], [])

        # Désignation d'un seul compte (celui de John).
        saved = self.client.put("/api/savings/operations", json={"ids": [john_current["id"]]})
        self.assertEqual(saved.status_code, 200)
        stored = {item["name"]: item for item in self.client.get("/api/savings").get_json()}
        self.assertEqual(stored["Fortis Cpt courant John"]["operations_account"], 1)
        self.assertEqual(stored["Compte du ménage"]["operations_account"], 0)
        self.assertEqual(stored["Épargne John"]["operations_account"], 0)

        summary = self.client.get(f"/api/month-summary?year={year}&month={month}").get_json()
        self.assertEqual([item["name"] for item in summary["operations_accounts"]], ["Fortis Cpt courant John"])
        dashboard = self.client.get(f"/api/dashboard?year={year}&period=month&month={month}").get_json()
        self.assertEqual([item["name"] for item in dashboard["operations_accounts"]], ["Fortis Cpt courant John"])
        self.assertEqual(dashboard["operations_accounts"][0]["member_name"], "John")

        # Plusieurs comptes : compte commun + compte personnel.
        both = [common_current["id"], john_current["id"]]
        self.assertEqual(self.client.put("/api/savings/operations", json={"ids": both}).status_code, 200)
        summary = self.client.get(f"/api/month-summary?year={year}&month={month}").get_json()
        self.assertEqual([item["name"] for item in summary["operations_accounts"]],
                         ["Compte du ménage", "Fortis Cpt courant John"])

        # Aucun compte désigné : la liste redevient vide.
        self.assertEqual(self.client.put("/api/savings/operations", json={"ids": []}).status_code, 200)
        self.assertEqual(self.client.get(f"/api/month-summary?year={year}&month={month}")
                         .get_json()["operations_accounts"], [])

        # Validations : seuls des comptes courants actifs sont acceptés.
        for payload in ({"ids": [savings["id"]]}, {"ids": [9999]}, {"ids": "abc"}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.put("/api/savings/operations", json=payload).status_code, 400)

        # Depuis la fiche d'un compte courant, on peut cocher/décocher le drapeau.
        flagged = self.client.put(f"/api/savings/{vanessa_current['id']}", json={
            "name": "Compte Vanessa", "account_type": "Compte courant", "member_id": vanessa,
            "balance": 300, "operations_account": True,
        })
        self.assertEqual(flagged.status_code, 200)
        self.assertEqual(flagged.get_json()["operations_account"], 1)
        # Changer le type du compte efface le drapeau (ce n'est plus un compte courant).
        converted = self.client.put(f"/api/savings/{vanessa_current['id']}", json={
            "name": "Compte Vanessa", "account_type": "Épargne", "member_id": vanessa,
            "balance": 300, "operations_account": True,
        })
        self.assertEqual(converted.status_code, 200)
        self.assertEqual(converted.get_json()["operations_account"], 0)

        # Archiver le membre retire son compte de la liste des comptes des opérations.
        self.assertEqual(self.client.put("/api/savings/operations", json={"ids": [john_current["id"]]}).status_code, 200)
        self.assertEqual(self.client.delete(f"/api/members/{john}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/month-summary?year={year}&month={month}")
                         .get_json()["operations_accounts"], [])

    def test_sync_operations_account_balance_with_current_month(self):
        today = budget_app.date.today()
        year, month = today.year, today.month
        period_date = f"{year}-{month:02d}-10"

        account = self.client.post("/api/savings", json={
            "name": "Compte synchronisé", "account_type": "Compte courant", "member_id": None,
            "balance": 100, "operations_account": True,
        }).get_json()
        savings = self.client.post("/api/savings", json={
            "name": "Épargne non synchronisable", "account_type": "Épargne", "member_id": None, "balance": 500,
        }).get_json()
        # Avec un seul compte désigné, la synchronisation est disponible.
        self.assertEqual(self.client.put("/api/savings/operations", json={"ids": [account["id"]]}).status_code, 200)

        # Bilan du mois en cours : montant sur compte 500, recette 1200, dépense 400,
        # transfert sortant de 100 vers l’épargne (compté en dépense), opération non validée exclue.
        self.assertEqual(self.client.put("/api/month-opening", json={"year": year, "month": month, "opening": 500}).status_code, 200)
        for payload in (
            {"date": period_date, "kind": "income", "label": "Salaire du mois", "amount": 1200,
             "allocations": [{"category": "Salaire", "amount": 1200}]},
            {"date": period_date, "kind": "expense", "label": "Courses du mois", "amount": 400,
             "allocations": [{"category": "Courses", "amount": 400}]},
            {"date": period_date, "kind": "transfer", "label": "Vers l’épargne", "amount": 100,
             "account_id": account["id"], "transfer_account_id": savings["id"]},
            {"date": period_date, "kind": "expense", "label": "À valider", "amount": 999,
             "allocations": [{"category": "Autre", "amount": 999}]},
        ):
            self.assertEqual(self.client.post("/api/transactions", json=payload).status_code, 201)
        with budget_app.connect_db() as db:
            db.execute("UPDATE transactions SET validated=0 WHERE label='À valider'")

        # Le transfert de 100 vers l’épargne a débité le compte courant (100 → 0) et
        # crédité l’épargne (500 → 600) ; la synchronisation, elle, n’est pas automatique.
        summary = self.client.get(f"/api/month-summary?year={year}&month={month}").get_json()
        self.assertEqual(summary["closing_balance"], 1200)  # 500 + 1200 − 400 − 100
        stored = {item["id"]: item for item in self.client.get("/api/savings").get_json()}
        self.assertEqual((stored[account["id"]]["balance"], stored[savings["id"]]["balance"]), (0, 600))

        # La synchronisation, déclenchée à la demande, reprend le solde du mois en cours.
        synced = self.client.post(f"/api/savings/{account['id']}/sync-balance")
        self.assertEqual(synced.status_code, 200)
        payload = synced.get_json()
        self.assertEqual(payload["balance"], 1200)
        self.assertEqual(payload["previous_balance"], 0)
        self.assertEqual((payload["opening_balance"], payload["income"], payload["expense"]), (500, 1200, 500))
        self.assertEqual(payload["month"], {"year": year, "month": month})
        stored = {item["id"]: item for item in self.client.get("/api/savings").get_json()}
        self.assertEqual(stored[account["id"]]["balance"], 1200)

        # Un compte non courant, non désigné ou inexistant est refusé.
        refused_savings = self.client.post(f"/api/savings/{savings['id']}/sync-balance")
        self.assertEqual(refused_savings.status_code, 400)
        self.assertIn("compte courant désigné", refused_savings.get_json()["error"])
        self.assertEqual(self.client.post("/api/savings/999999/sync-balance").status_code, 404)
        undesignated = self.client.post("/api/savings", json={
            "name": "Compte courant non désigné", "account_type": "Compte courant", "member_id": None,
            "balance": 70,
        }).get_json()
        self.assertEqual(self.client.post(f"/api/savings/{undesignated['id']}/sync-balance").status_code, 400)

        # Un second compte courant est désigné lui aussi : la synchronisation devient grisée.
        other = self.client.post("/api/savings", json={
            "name": "Second compte courant", "account_type": "Compte courant", "member_id": None,
            "balance": 50,
        }).get_json()
        other_id = other["id"]
        self.assertEqual(self.client.put("/api/savings/operations", json={"ids": [account["id"], other_id]}).status_code, 200)
        self.assertEqual(self.client.post(f"/api/savings/{other_id}/sync-balance").status_code, 400)

        # Plusieurs comptes désignés : l’option est grisée (refusée côté serveur) et aucun solde ne change.
        refused = self.client.post(f"/api/savings/{account['id']}/sync-balance")
        self.assertEqual(refused.status_code, 400)
        self.assertIn("grisée", refused.get_json()["error"])
        stored = {item["id"]: item for item in self.client.get("/api/savings").get_json()}
        self.assertEqual((stored[account["id"]]["balance"], stored[other_id]["balance"]), (1200, 50))

        # L’interface prévoit la petite option de synchronisation et son état grisé.
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("data-savings-sync", script)
        self.assertIn("Synchronisation grisée", script)
        self.assertIn("sync-balance", script)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="savingsList"', page)

    def test_members_can_be_reordered(self):
        created = {}
        for name, relationship in (("Père Test", "Père"), ("Mère Test", "Mère"), ("Fils Test", "Fils")):
            created[name] = self.client.post("/api/members", json={
                "name": name, "relationship": relationship,
            }).get_json()["id"]

        def names():
            return [item["name"] for item in self.client.get("/api/members").get_json()]

        self.assertEqual(names(), ["Père Test", "Mère Test", "Fils Test"])

        # Déplacer la mère sous le père : nouvel ordre enregistré.
        order = [created["Mère Test"], created["Fils Test"], created["Père Test"]]
        self.assertEqual(self.client.put("/api/members/order", json={"ids": order}).status_code, 200)
        self.assertEqual(names(), ["Mère Test", "Fils Test", "Père Test"])
        bootstrap = self.client.get("/api/bootstrap").get_json()
        self.assertEqual([item["name"] for item in bootstrap["members"] if item["active"]],
                         ["Mère Test", "Fils Test", "Père Test"])

        # Un nouveau membre est ajouté en fin de liste.
        fourth = self.client.post("/api/members", json={"name": "Fille Test", "relationship": "Fille"}).get_json()["id"]
        self.assertEqual(names(), ["Mère Test", "Fils Test", "Père Test", "Fille Test"])

        # Validations : liste vide, doublon, membre manquant ou inconnu.
        for payload in ({"ids": []}, {"ids": "abc"}, {"ids": [order[0], order[0]]},
                        {"ids": order}, {"ids": order + [9999]}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.put("/api/members/order", json=payload).status_code, 400)
        self.assertEqual(names(), ["Mère Test", "Fils Test", "Père Test", "Fille Test"])

        self.assertEqual(self.client.put("/api/members/order", json={"ids": order + [fourth]}).status_code, 200)
        self.assertEqual(names(), ["Mère Test", "Fils Test", "Père Test", "Fille Test"])

    def test_forecast_balance_uses_pending_operations_of_imputed_month(self):
        today = budget_app.date.today()
        year, month = today.year, today.month
        next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
        account = self.client.post("/api/savings", json={
            "name": "Compte prévisionnel", "account_type": "Compte courant", "member_id": None,
            "balance": 1000, "operations_account": True,
        }).get_json()
        savings = self.client.post("/api/savings", json={
            "name": "Épargne prévisionnel", "account_type": "Épargne", "member_id": None, "balance": 0,
        }).get_json()
        self.client.put("/api/savings/operations", json={"ids": [account["id"]]})
        self.client.put("/api/month-opening", json={"year": year, "month": month, "opening": 1000})
        self.client.put("/api/month-opening", json={"year": next_year, "month": next_month, "opening": 1000})
        date = f"{year}-{month:02d}-10"
        # Mois sans non-validées : prévisionnel égal au solde actuel.
        summary = self.client.get(f"/api/month-summary?year={year}&month={month}").get_json()
        self.assertEqual(summary["forecast_balance"], summary["closing_balance"])
        # Entrée et dépense non validées du mois, plus transfert sortant non validé.
        for payload in (
            {"date": date, "kind": "income", "label": "Prime à valider", "amount": 300,
             "allocations": [{"category": "Salaire", "amount": 300}]},
            {"date": date, "kind": "expense", "label": "Facture à valider", "amount": 450,
             "allocations": [{"category": "Autre", "amount": 450}]},
            {"date": date, "kind": "transfer", "label": "Vers épargne à valider", "amount": 100,
             "account_id": account["id"], "transfer_account_id": savings["id"]},
            {"date": date, "kind": "expense", "label": "Grosse dépense mois suivant", "amount": 2000,
             "next_month": True, "allocations": [{"category": "Autre", "amount": 2000}]},
        ):
            self.assertEqual(self.client.post("/api/transactions", json=payload).status_code, 201)
        with budget_app.connect_db() as db:
            db.execute("UPDATE transactions SET validated=0")
            pending_id = db.execute(
                "SELECT id FROM transactions WHERE label='Facture à valider'").fetchone()[0]
        summary = self.client.get(f"/api/month-summary?year={year}&month={month}").get_json()
        self.assertEqual((summary["pending_income"], summary["pending_expense"]), (300, 550))
        self.assertEqual(summary["forecast_balance"], 750)  # 1000 + 300 - 450 - 100
        # L'opération imputée au mois suivant compte dans le mois suivant, prévisionnel négatif.
        following = self.client.get(f"/api/month-summary?year={next_year}&month={next_month}").get_json()
        self.assertEqual(following["pending_expense"], 2000)
        self.assertEqual(following["forecast_balance"], -1000)
        # Valider la facture la fait passer dans les totaux : le prévisionnel ne bouge pas,
        # le solde actuel baisse d'autant.
        self.assertEqual(self.client.post(f"/api/transactions/{pending_id}/validate").status_code, 200)
        summary = self.client.get(f"/api/month-summary?year={year}&month={month}").get_json()
        self.assertEqual(summary["closing_balance"], 550)
        self.assertEqual(summary["pending_expense"], 100)
        self.assertEqual(summary["forecast_balance"], 750)

    def test_savings_accounts_can_be_reordered_and_current_account_comes_first(self):
        member_id = self.client.post("/api/members", json={"name": "John Test", "relationship": "Père"}).get_json()["id"]
        other_id = self.client.post("/api/members", json={"name": "Autre Test", "relationship": "Mère"}).get_json()["id"]
        for payload in (
            {"name": "Épargne A", "account_type": "Épargne", "member_id": member_id, "balance": 100},
            {"name": "Épargne B", "account_type": "Épargne", "member_id": member_id, "balance": 200},
            {"name": "Compte courant John", "account_type": "Compte courant", "member_id": member_id, "balance": 50},
            {"name": "Épargne Autre", "account_type": "Épargne", "member_id": other_id, "balance": 300},
        ):
            self.assertEqual(self.client.post("/api/savings", json=payload).status_code, 201)

        def owner_names(member):
            return [item["name"] for item in self.client.get("/api/savings").get_json()
                    if item["member_id"] == member]

        # Le compte courant (créé en dernier) vient en première position.
        self.assertEqual(owner_names(member_id), ["Compte courant John", "Épargne A", "Épargne B"])
        self.assertEqual(owner_names(other_id), ["Épargne Autre"])

        # Un second compte courant n'est pas prioritaire : il s'ajoute en fin de liste.
        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Compte courant bis", "account_type": "Compte courant", "member_id": member_id, "balance": 10,
        }).status_code, 201)
        self.assertEqual(owner_names(member_id),
                         ["Compte courant John", "Épargne A", "Épargne B", "Compte courant bis"])

        before = self.client.get("/api/savings").get_json()
        by_name = {item["name"]: item["id"] for item in before}
        other_ids = [item["id"] for item in before if item["member_id"] != member_id]
        desired = ["Épargne B", "Compte courant bis", "Compte courant John", "Épargne A"]
        new_order = [by_name[name] for name in desired] + other_ids
        self.assertEqual(self.client.put("/api/savings/order", json={"ids": new_order}).status_code, 200)
        self.assertEqual(owner_names(member_id), desired)
        # L'ordre des comptes d'un autre propriétaire n'est pas modifié.
        self.assertEqual(owner_names(other_id), ["Épargne Autre"])

        # Validations : doublon, compte manquant ou inconnu.
        for payload in ({"ids": []}, {"ids": [new_order[0], new_order[0]]},
                        {"ids": new_order[:-1]}, {"ids": new_order + [9999]}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.put("/api/savings/order", json=payload).status_code, 400)

        # Changer de propriétaire place le compte en fin de liste du nouveau propriétaire.
        moved = self.client.put(f"/api/savings/{by_name['Épargne A']}", json={
            "name": "Épargne A", "account_type": "Épargne", "member_id": other_id, "balance": 100,
        })
        self.assertEqual(moved.status_code, 200)
        self.assertEqual(owner_names(other_id), ["Épargne Autre", "Épargne A"])
        self.assertEqual(owner_names(member_id), ["Épargne B", "Compte courant bis", "Compte courant John"])

    def test_property_multiple_owners_and_member_archive(self):
        father = self.client.post("/api/members", json={"name": "Marc", "relationship": "Père"}).get_json()["id"]
        mother = self.client.post("/api/members", json={"name": "Hélène", "relationship": "Mère"}).get_json()["id"]
        base = {
            "name": "Résidence familiale", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 250000, "current_value": 320000, "state": "Bon",
        }
        shared = self.client.post("/api/properties", json={**base, "member_ids": [father, mother]})
        self.assertEqual(shared.status_code, 201)
        shared_id = shared.get_json()["id"]

        solo = self.client.post("/api/properties", json={
            **base, "name": "Garage de Marc", "property_type": "Garage", "member_id": father,
        })
        self.assertEqual(solo.status_code, 201)

        stored = {item["name"]: item for item in self.client.get("/api/properties").get_json()}
        residence = stored["Résidence familiale"]
        self.assertEqual(residence["member_ids"], [father, mother])
        self.assertEqual([owner["name"] for owner in residence["owners"]], ["Marc", "Hélène"])
        self.assertEqual([owner["relationship"] for owner in residence["owners"]], ["Père", "Mère"])
        self.assertEqual(residence["member_name"], "Marc & Hélène")
        self.assertEqual(stored["Garage de Marc"]["member_ids"], [father])
        self.assertEqual(stored["Garage de Marc"]["member_name"], "Marc")

        # Doublons dédupliqués.
        deduped = self.client.post("/api/properties", json={
            **base, "name": "Doublon", "member_ids": [mother, str(mother)],
        })
        self.assertEqual(deduped.status_code, 201)
        doublon = next(item for item in self.client.get("/api/properties").get_json() if item["name"] == "Doublon")
        self.assertEqual(doublon["member_ids"], [mother])

        # Validation : au moins un propriétaire actif existant.
        self.assertEqual(self.client.post("/api/properties", json={**base, "name": "Sans propriétaire"}).status_code, 400)
        self.assertEqual(self.client.post("/api/properties", json={**base, "name": "Sans proprio", "member_ids": []}).status_code, 400)
        self.assertEqual(self.client.post("/api/properties", json={**base, "name": "Inconnu", "member_ids": [father, 9999]}).status_code, 400)

        # Modifier les propriétaires (retirer le père de la maison, la mère reste).
        updated = self.client.put(f"/api/properties/{shared_id}", json={**base, "member_ids": [mother]})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["member_ids"], [mother])
        self.assertEqual(updated.get_json()["member_name"], "Hélène")

        # Relever un copropriétaire : remettre Marc et Hélène sur la maison.
        self.assertEqual(self.client.put(f"/api/properties/{shared_id}", json={**base, "member_ids": [father, mother]}).status_code, 200)

        # Archiver le père : la maison reste (copropriété), le garage est archivé.
        self.assertEqual(self.client.delete(f"/api/members/{father}").status_code, 200)
        remaining = {item["name"]: item for item in self.client.get("/api/properties").get_json()}
        self.assertNotIn("Garage de Marc", remaining)
        self.assertIn("Résidence familiale", remaining)
        self.assertEqual(remaining["Résidence familiale"]["member_ids"], [mother])
        self.assertEqual(remaining["Résidence familiale"]["member_name"], "Hélène")

        # Archiver la dernière propriétaire archive la maison et le doublon.
        self.assertEqual(self.client.delete(f"/api/members/{mother}").status_code, 200)
        self.assertEqual(self.client.get("/api/properties").get_json(), [])

    def test_real_estate_property_crud_with_loan_and_inheritance(self):
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]

        house = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Maison familiale", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 180000, "current_value": 260000, "state": "Bon",
            "address": "Rue du Moulin 12", "has_loan": True,
            "loan_start": "2010-05-01", "loan_end": "2030-05-01", "notes": "Bien loué",
        })
        self.assertEqual(house.status_code, 201)
        property_id = house.get_json()["id"]

        inherit = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Terrain de famille", "origin": "Héritage/Succession",
            "property_type": "Terrain", "purchase_value": 0, "current_value": 45000,
            "state": "À rénover", "has_loan": False,
        })
        self.assertEqual(inherit.status_code, 201)

        properties = self.client.get("/api/properties").get_json()
        self.assertEqual(len(properties), 2)
        stored = {item["name"]: item for item in properties}
        self.assertEqual(stored["Maison familiale"]["member_name"], "Paul")
        self.assertEqual((stored["Maison familiale"]["has_loan"], stored["Maison familiale"]["loan_start"], stored["Maison familiale"]["loan_end"]),
                         (1, "2010-05-01", "2030-05-01"))
        self.assertEqual(stored["Terrain de famille"]["origin"], "Héritage/Succession")
        self.assertEqual((stored["Terrain de famille"]["has_loan"], stored["Terrain de famille"]["loan_start"]),
                         (0, ""))

        updated = self.client.put(f"/api/properties/{property_id}", json={
            "member_id": member_id, "name": "Maison familiale", "origin": "Achat", "property_type": "Villa",
            "purchase_value": 180000, "current_value": 295000, "state": "Excellent",
            "has_loan": False,
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual((updated.get_json()["property_type"], updated.get_json()["current_value"], updated.get_json()["has_loan"], updated.get_json()["loan_start"]),
                         ("Villa", 295000, 0, ""))

        self.assertEqual(self.client.delete(f"/api/properties/{property_id}").status_code, 200)
        remaining = [item["name"] for item in self.client.get("/api/properties").get_json()]
        self.assertEqual(remaining, ["Terrain de famille"])

        self.client.delete(f"/api/members/{member_id}")
        self.assertEqual(self.client.get("/api/properties").get_json(), [])

    def test_real_estate_property_validation(self):
        member_id = self.client.post("/api/members", json={"name": "Claire", "relationship": "Mère"}).get_json()["id"]
        base = {"member_id": member_id, "name": "Appartement", "origin": "Achat", "property_type": "Appartement",
                "purchase_value": 100000, "current_value": 120000, "state": "Bon"}

        self.assertEqual(self.client.post("/api/properties", json={**base, "has_loan": True}).status_code, 400)
        self.assertEqual(self.client.post("/api/properties", json={**base, "has_loan": True, "loan_start": "2030-01-01", "loan_end": "2020-01-01"}).status_code, 400)
        self.assertEqual(self.client.post("/api/properties", json={**base, "property_type": "Château"}).status_code, 400)
        self.assertEqual(self.client.post("/api/properties", json={**base, "origin": "Trouvaille"}).status_code, 400)
        self.assertEqual(self.client.post("/api/properties", json={**base, "name": "Donation acceptée", "origin": "Donation"}).status_code, 201)
        self.assertEqual(self.client.post("/api/properties", json={**base, "member_id": 9999}).status_code, 400)
        self.assertEqual(self.client.post("/api/properties", json={**base, "purchase_value": -5}).status_code, 400)

    def test_transactions_can_be_filtered_by_nature_and_origin(self):
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-03-05", "kind": "expense", "label": "Courses et loisirs", "origin": "Colruyt",
            "amount": 150, "allocations": [
                {"category": "Courses", "amount": 100},
                {"category": "Loisirs", "amount": 50},
            ],
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-03-06", "kind": "expense", "label": "Livre", "origin": "Librairie",
            "amount": 30, "allocations": [{"category": "Loisirs", "amount": 30}],
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-03-07", "kind": "income", "label": "Salaire", "origin": "Employeur",
            "amount": 2000, "allocations": [{"category": "Salaire", "amount": 2000}],
        }).status_code, 201)

        options = self.client.get("/api/transaction-options?year=2026").get_json()
        self.assertEqual(options["categories"], ["Courses", "Loisirs", "Salaire"])
        self.assertEqual(options["origins"], ["Colruyt", "Employeur", "Librairie"])

        by_nature = self.client.get("/api/transactions?year=2026&category=Loisirs").get_json()
        self.assertEqual({item["label"] for item in by_nature}, {"Courses et loisirs", "Livre"})

        by_origin = self.client.get("/api/transactions?year=2026&origin=Colruyt").get_json()
        self.assertEqual([item["label"] for item in by_origin], ["Courses et loisirs"])

        combined = self.client.get("/api/transactions?year=2026&category=Loisirs&origin=Librairie").get_json()
        self.assertEqual([item["label"] for item in combined], ["Livre"])

    def test_transactions_list_shows_expenses_first_sorted_by_date(self):
        for payload in (
            {"date": "2026-04-02", "kind": "income", "label": "Salaire récent", "amount": 2000},
            {"date": "2026-03-15", "kind": "expense", "label": "Dépense ancienne", "amount": 80},
            {"date": "2026-04-10", "kind": "expense", "label": "Dépense récente", "amount": 40},
            {"date": "2026-04-05", "kind": "income", "label": "Remboursement ancien", "amount": 50},
        ):
            self.assertEqual(self.client.post("/api/transactions", json=payload).status_code, 201)

        transactions = self.client.get("/api/transactions?year=2026").get_json()
        self.assertEqual([(item["kind"], item["label"]) for item in transactions], [
            ("expense", "Dépense récente"),
            ("expense", "Dépense ancienne"),
            ("income", "Remboursement ancien"),
            ("income", "Salaire récent"),
        ])

    def test_import_preview_then_commit_does_not_duplicate_rows(self):
        content = workbook_bytes()
        preview = self.client.post("/api/import/preview", data={"file": (BytesIO(content), "budget.xlsx")}, content_type="multipart/form-data")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(len(preview.get_json()["sheets"]), 2)

        def commit():
            return self.client.post("/api/import/commit", data={"file": (BytesIO(content), "budget.xlsx"), "sheet": "Bilan année 2026"}, content_type="multipart/form-data")

        self.assertEqual(commit().get_json()["imported"], 2)
        self.assertEqual(commit().get_json()["imported"], 0)
        self.assertEqual(len(self.client.get("/api/transactions?year=2026").get_json()), 2)

    def test_property_extended_fields_house_apartment_and_terrain(self):
        member_id = self.client.post("/api/members", json={"name": "Nora", "relationship": "Fille"}).get_json()["id"]

        market = {
            "estimate_value": 315000, "estimate_low": 250000, "estimate_high": 390000,
            "market_year": 2024, "market_median": 313000, "market_median_year": 2024,
            "market_median_unit": "€", "market_scope": "commune_historique_extrapolee",
            "market_scope_label": "prix communal extrapolé selon l’arrondissement",
            "market_change_1y": 6.2, "market_change_5y": 25.2,
            "market_trend": "Marché en nette hausse : +6.2 % sur un an (2024 vs 2023)",
            "market_advice": "Plutôt garder",
            "market_advice_detail": ["Évolution sur 5 ans : +25.2 %", "Résidence principale"],
            "market_method": "médiane 2024 : 313 000 € · prix communal 2017 recalé",
            "market_confidence": "faible", "market_note": "Note indicative",
            "market_source": "Statbel", "market_disclaimer": "Estimation indicative",
            "market_fetched_at": "2026-06-01T10:00:00+00:00", "type_retenu": "B001",
            "type_libelle": "Maisons avec 2 ou 3 façades", "transactions_reference": 72,
            "commune_name": "Eghezée", "nis_code": "92035",
        }
        house = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Maison louée", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 220000, "current_value": 300000, "state": "Bon",
            "address": "Rue de Namur 1, 5310 Eghezée", "surface_m2": 180, "facades": 4,
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 1200,
            "cadastral_income": 850, "latitude": 50.6081838, "longitude": 4.9158327,
            "commune_name": "Eghezée", "nis_code": "92035", "land_status": "À bâtir",
            "land_length": 40, "land_width": 25, "floor_number": "2", "market": market,
        })
        self.assertEqual(house.status_code, 201)
        house_id = house.get_json()["id"]

        apartment = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Appartement centre", "property_type": "Appartement",
            "purchase_value": 150000, "current_value": 180000, "state": "Bon",
            "surface_m2": 85, "facades": 2, "floor_number": "3",
            "occupancy": "Seconde résidence", "lease_type": "RBnB", "rent_amount": 900,
            "cadastral_income": 420,
        })
        self.assertEqual(apartment.status_code, 201)

        terrain = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Terrain à bâtir", "property_type": "Terrain",
            "purchase_value": 60000, "current_value": 90000, "state": "Bon",
            "land_length": 40, "land_width": 25, "land_depth": 12, "surface_m2": 1000,
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 500,
            "facades": 2, "floor_number": "1", "cadastral_income": 120,
        })
        self.assertEqual(terrain.status_code, 201)

        stored = {item["name"]: item for item in self.client.get("/api/properties").get_json()}
        maison = stored["Maison louée"]
        self.assertEqual((maison["surface_m2"], maison["facades"], maison["floor_number"]), (180, 4, ""))
        self.assertEqual((maison["occupancy"], maison["lease_type"], maison["rent_amount"]), ("En location", "Bail classique", 1200))
        self.assertEqual((maison["cadastral_income"], maison["commune_name"], maison["nis_code"]), (850, "Eghezée", "92035"))
        self.assertEqual((maison["latitude"], maison["longitude"]), (50.6081838, 4.9158327))
        self.assertEqual((maison["land_status"], maison["land_length"], maison["land_width"], maison["land_depth"]), ("", None, None, None))
        self.assertEqual(maison["market"]["estimate_value"], 315000)
        self.assertEqual(maison["market"]["market_advice"], "Plutôt garder")
        self.assertEqual(maison["market"]["market_advice_detail"], ["Évolution sur 5 ans : +25.2 %", "Résidence principale"])

        appartement = stored["Appartement centre"]
        self.assertEqual((appartement["facades"], appartement["floor_number"]), (None, "3"))
        self.assertEqual((appartement["occupancy"], appartement["lease_type"], appartement["rent_amount"]), ("Seconde résidence", "", None))

        terrain_stored = stored["Terrain à bâtir"]
        self.assertEqual((terrain_stored["land_status"], terrain_stored["surface_m2"], terrain_stored["land_length"], terrain_stored["land_width"], terrain_stored["land_depth"]),
                         ("À bâtir", 1000, 40, 25, 12))
        self.assertEqual((terrain_stored["occupancy"], terrain_stored["lease_type"], terrain_stored["rent_amount"], terrain_stored["facades"], terrain_stored["floor_number"]),
                         ("", "", None, None, ""))

        # Un terrain sans statut explicite devient "À bâtir".
        terrain_default = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Terrain sans statut", "property_type": "Terrain",
            "purchase_value": 0, "current_value": 0, "state": "Bon",
        })
        self.assertEqual(terrain_default.status_code, 201)
        self.assertEqual(
            next(item for item in self.client.get("/api/properties").get_json() if item["name"] == "Terrain sans statut")["land_status"],
            "À bâtir",
        )

        # La mise à jour conserve l'instantané de marché transmis.
        updated = self.client.put(f"/api/properties/{house_id}", json={
            "member_id": member_id, "name": "Maison louée", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 220000, "current_value": 305000, "state": "Bon",
            "surface_m2": 180, "facades": 4, "occupancy": "En location", "lease_type": "Bail classique",
            "rent_amount": 1250, "cadastral_income": 850, "market": {**market, "estimate_value": 320000},
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["market"]["estimate_value"], 320000)
        self.assertEqual(updated.get_json()["rent_amount"], 1250)

    def test_property_features_peb_and_energy_sources(self):
        member_id = self.client.post("/api/members", json={"name": "Noa", "relationship": "Fils"}).get_json()["id"]
        base = {
            "member_id": member_id, "origin": "Achat", "property_type": "Maison",
            "purchase_value": 200000, "current_value": 260000, "state": "Bon",
        }
        created = self.client.post("/api/properties", json={
            **base, "name": "Maison équipée", "surface_m2": 180, "land_area_m2": 650, "peb": "B",
            "solar_panels": True, "garage": True, "pool": True, "pool_type": "Intérieure", "cellar": True,
            "energy_sources": ["Pellets", "Gaz", "Mazout", "Pellets"],
        })
        self.assertEqual(created.status_code, 201)

        stored = {item["name"]: item for item in self.client.get("/api/properties").get_json()}
        maison = stored["Maison équipée"]
        self.assertEqual((maison["land_area_m2"], maison["peb"]), (650, "B"))
        self.assertEqual((maison["solar_panels"], maison["garage"], maison["pool"], maison["pool_type"], maison["cellar"]),
                         (1, 1, 1, "Intérieure", 1))
        # Doublons retirés et ordre des sources normalisé.
        self.assertEqual(maison["energy_sources"], ["Mazout", "Gaz", "Pellets"])

        # Piscine cochée sans type => type par défaut "Extérieure" ; sans piscine => type effacé.
        pool_default = self.client.post("/api/properties", json={
            **base, "name": "Maison piscine", "pool": True,
        })
        self.assertEqual(pool_default.status_code, 201)
        self.assertEqual(next(item for item in self.client.get("/api/properties").get_json() if item["name"] == "Maison piscine")["pool_type"], "Extérieure")

        no_pool = self.client.post("/api/properties", json={
            **base, "name": "Maison sans piscine", "pool": False, "pool_type": "Intérieure",
        })
        self.assertEqual(no_pool.status_code, 201)
        no_pool_item = next(item for item in self.client.get("/api/properties").get_json() if item["name"] == "Maison sans piscine")
        self.assertEqual((no_pool_item["pool"], no_pool_item["pool_type"]), (0, ""))

        # Un terrain ne conserve pas les équipements d'un bâtiment.
        terrain = self.client.post("/api/properties", json={
            **base, "name": "Terrain nu", "property_type": "Terrain", "land_area_m2": 900, "peb": "A",
            "solar_panels": True, "garage": True, "pool": True, "pool_type": "Extérieure", "cellar": True,
            "energy_sources": ["Bois"], "surface_m2": 900,
        })
        self.assertEqual(terrain.status_code, 201)
        terrain_item = next(item for item in self.client.get("/api/properties").get_json() if item["name"] == "Terrain nu")
        self.assertEqual((terrain_item["land_area_m2"], terrain_item["peb"], terrain_item["energy_sources"]), (None, "", []))
        self.assertEqual((terrain_item["solar_panels"], terrain_item["garage"], terrain_item["pool"], terrain_item["pool_type"], terrain_item["cellar"]),
                         (0, 0, 0, "", 0))

        # Mise à jour des équipements.
        updated = self.client.put(f"/api/properties/{created.get_json()['id']}", json={
            **base, "name": "Maison équipée", "surface_m2": 180, "land_area_m2": 700, "peb": "A",
            "solar_panels": True, "garage": False, "pool": False, "pool_type": "Intérieure", "cellar": False,
            "energy_sources": ["Électricité", "Pompe à chaleur"],
        })
        self.assertEqual(updated.status_code, 200)
        updated_item = updated.get_json()
        self.assertEqual((updated_item["peb"], updated_item["garage"], updated_item["pool"], updated_item["pool_type"], updated_item["cellar"]),
                         ("A", 0, 0, "", 0))
        self.assertEqual(updated_item["energy_sources"], ["Électricité", "Pompe à chaleur"])

        invalid_payloads = [
            {**base, "name": "PEB invalide", "peb": "Z"},
            {**base, "name": "Énergie invalide", "energy_sources": ["Nucléaire"]},
            {**base, "name": "Énergie forme invalide", "energy_sources": 42},
            {**base, "name": "Piscine invalide", "pool": True, "pool_type": "Lagon"},
            {**base, "name": "Terrain négatif", "land_area_m2": -5},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post("/api/properties", json=payload).status_code, 400)

    def test_property_standing_kitchen_and_auxiliary_areas(self):
        member_id = self.client.post("/api/members", json={"name": "Mia", "relationship": "Fille"}).get_json()["id"]
        base = {
            "member_id": member_id, "origin": "Achat", "property_type": "Maison",
            "purchase_value": 250000, "current_value": 320000, "state": "Bon",
        }
        house = self.client.post("/api/properties", json={
            **base, "name": "Maison standing", "surface_m2": 190, "standing": "Prestigieux",
            "equipped_kitchen": True, "garage_area_m2": 24, "cellar_area_m2": 15,
            "parking_area_m2": 30, "annexes": "Buanderie, abri de jardin",
        })
        self.assertEqual(house.status_code, 201)
        stored = {item["name"]: item for item in self.client.get("/api/properties").get_json()}
        maison = stored["Maison standing"]
        self.assertEqual(maison["standing"], "Prestigieux")
        self.assertEqual(maison["equipped_kitchen"], 1)
        self.assertEqual((maison["garage_area_m2"], maison["cellar_area_m2"], maison["parking_area_m2"]), (24, 15, 30))
        self.assertEqual(maison["annexes"], "Buanderie, abri de jardin")
        # Une surface renseignée implique la présence de l’équipement correspondant.
        self.assertEqual((maison["garage"], maison["cellar"]), (1, 1))

        apartment = self.client.post("/api/properties", json={
            **base, "name": "Appartement standing", "property_type": "Appartement",
            "surface_m2": 95, "standing": "Élevé", "equipped_kitchen": False,
            "garage_area_m2": None, "cellar_area_m2": "", "parking_area_m2": "", "annexes": "",
        })
        self.assertEqual(apartment.status_code, 201)
        appartement = next(item for item in self.client.get("/api/properties").get_json() if item["name"] == "Appartement standing")
        self.assertEqual((appartement["standing"], appartement["equipped_kitchen"]), ("Élevé", 0))
        self.assertEqual((appartement["garage_area_m2"], appartement["cellar_area_m2"], appartement["parking_area_m2"]), (None, None, None))
        self.assertEqual((appartement["garage"], appartement["cellar"]), (0, 0))

        # Un terrain ne conserve aucune caractéristique de bâtiment.
        terrain = self.client.post("/api/properties", json={
            **base, "name": "Terrain avec standing", "property_type": "Terrain", "land_area_m2": 800,
            "standing": "Prestigieux", "equipped_kitchen": True, "garage_area_m2": 20,
            "cellar_area_m2": 10, "parking_area_m2": 15, "annexes": "Abri",
        })
        self.assertEqual(terrain.status_code, 201)
        terrain_item = next(item for item in self.client.get("/api/properties").get_json() if item["name"] == "Terrain avec standing")
        self.assertEqual((terrain_item["standing"], terrain_item["equipped_kitchen"], terrain_item["annexes"]), ("", 0, ""))
        self.assertEqual((terrain_item["garage_area_m2"], terrain_item["cellar_area_m2"], terrain_item["parking_area_m2"]), (None, None, None))

        # Mise à jour : changement de statut et effacement de surfaces.
        updated = self.client.put(f"/api/properties/{house.get_json()['id']}", json={
            **base, "name": "Maison standing", "surface_m2": 190, "standing": "Normal",
            "equipped_kitchen": False, "garage_area_m2": 24, "cellar_area_m2": "",
            "parking_area_m2": "", "annexes": "",
        })
        self.assertEqual(updated.status_code, 200)
        updated_item = updated.get_json()
        self.assertEqual((updated_item["standing"], updated_item["equipped_kitchen"], updated_item["annexes"]), ("Normal", 0, ""))
        self.assertEqual((updated_item["garage_area_m2"], updated_item["cellar_area_m2"], updated_item["parking_area_m2"]), (24, None, None))

        invalid_payloads = [
            {**base, "name": "Statut invalide", "standing": "Luxe"},
            {**base, "name": "Garage négatif", "garage_area_m2": -5},
            {**base, "name": "Cave invalide", "cellar_area_m2": "grand"},
            {**base, "name": "Parking négatif", "parking_area_m2": -1},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post("/api/properties", json=payload).status_code, 400)

    def test_property_extended_field_validation(self):
        member_id = self.client.post("/api/members", json={"name": "Léo", "relationship": "Fils"}).get_json()["id"]
        base = {
            "member_id": member_id, "name": "Bien", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 100000, "current_value": 120000, "state": "Bon",
        }
        invalid_payloads = [
            {**base, "occupancy": "En location"},
            {**base, "occupancy": "En location", "rent_amount": 900},
            {**base, "occupancy": "En location", "lease_type": "Airbnb", "rent_amount": 900},
            {**base, "occupancy": "En location", "lease_type": "Bail classique"},
            {**base, "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": -5},
            {**base, "occupancy": "Colocation"},
            {**base, "facades": 0},
            {**base, "facades": 9},
            {**base, "facades": "beaucoup"},
            {**base, "surface_m2": -10},
            {**base, "surface_m2": "grand"},
            {**base, "land_length": -1},
            {**base, "land_status": "Marécageux"},
            {**base, "cadastral_income": -1},
            {**base, "latitude": 120, "longitude": 4},
            {**base, "latitude": "nord", "longitude": 4},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post("/api/properties", json=payload).status_code, 400)

        valid = self.client.post("/api/properties", json={
            **base, "occupancy": "En location", "lease_type": "AIS (social)", "rent_amount": 650,
            "cadastral_income": 0, "facades": 3, "surface_m2": 150,
        })
        self.assertEqual(valid.status_code, 201)

    def test_geocode_route_uses_nominatim_and_fills_location(self):
        geocode_result = {
            "latitude": 50.6081838, "longitude": 4.9158327, "display_name": "Eghezée, Belgique",
            "postal_code": "5310", "city": "Eghezée", "country_code": "be",
            "nis_code": "92035", "commune_name": "Eghezée",
        }
        with patch.object(budget_app.geo, "geocode", return_value=geocode_result) as mocked:
            response = self.client.post("/api/geocode", json={"address": "Rue de Namur 1", "postal_code": "5310", "city": "Eghezée"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["nis_code"], "92035")
        mocked.assert_called_once_with("Rue de Namur 1", postal_code="5310", city="Eghezée")

        inverse_result = {**geocode_result, "postal_code": ""}
        with patch.object(budget_app.geo, "reverse", return_value=inverse_result) as mocked_inverse:
            response = self.client.post("/api/geocode", json={"latitude": 50.6081838, "longitude": 4.9158327})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["commune_name"], "Eghezée")
        mocked_inverse.assert_called_once_with(50.6081838, 4.9158327)

        self.assertEqual(self.client.post("/api/geocode", json={}).status_code, 400)
        with patch.object(budget_app.geo, "geocode", side_effect=budget_app.geo.GeoIndisponible("Adresse introuvable.")):
            response = self.client.post("/api/geocode", json={"address": "Rue inexistante"})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.get_json()["error"], "Adresse introuvable.")

    def test_geocoder_avoids_duplicate_country_and_completes_nis_by_reverse(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        search = [{
            "lat": "50.6081838", "lon": "4.9158327",
            "display_name": "Eghezée, Belgique",
            "address": {"postcode": "5310", "town": "Eghezée", "country_code": "be"},
            "extratags": {},
        }]
        reverse = {
            "lat": "50.6081838", "lon": "4.9158327",
            "display_name": "Eghezée, Belgique",
            "address": {"postcode": "5310", "town": "Eghezée", "country_code": "be"},
            "extratags": {"ref:INS": "92035F"},
        }
        appels = []

        def faux_get(url, params=None, headers=None, timeout=None):
            appels.append((url, params))
            return FakeResponse(reverse if "reverse" in url else search)

        with patch.object(budget_app.marche.requests, "get", side_effect=faux_get), \
                patch.object(budget_app.marche.time, "sleep", return_value=None):
            resultat = budget_app.marche.geocoder("Rue de Namur 1, 5310 Eghezée, Belgique")
        self.assertEqual(appels[0][1]["q"], "Rue de Namur 1, 5310 Eghezée, Belgique")
        self.assertEqual(len(appels), 2)
        self.assertEqual(resultat["nis_code"], "92035")
        self.assertEqual(resultat["commune_name"], "Eghezée")

    def fake_market_data(self):
        return {
            "communes": {},
            "arrondissements": {
                "92": {
                    "2017": {"B001": [100, 180000, 220000, 260000]},
                    "2019": {"B001": [100, 170000, 210000, 250000]},
                    "2023": {"B001": [100, 195000, 240000, 285000]},
                    "2024": {"B001": [100, 205000, 252000, 300000]},
                },
            },
            "communes_historique": {
                "92035": {
                    "2017": {"B001": [70, 172000, 227500, 275000], "T001": [54, 60, 72, 95]},
                },
            },
        }

    def test_market_estimate_route_with_recent_data(self):
        with patch.object(budget_app.marche, "charger_donnees", return_value=self.fake_market_data()):
            response = self.client.post("/api/properties/market-estimate", json={
                "property_type": "Maison", "state": "Bon", "surface_m2": 180, "facades": 2,
                "occupancy": "Résidence principale", "nis_code": "92035", "commune_name": "Eghezée",
            })
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["market_scope"], "commune_historique_extrapolee")
        self.assertEqual(result["market_year"], 2024)
        self.assertEqual(result["type_retenu"], "B001")
        self.assertEqual(result["market_median_unit"], "€")
        self.assertGreater(result["estimate_value"], result["market_median"] * 0.95)
        self.assertEqual(result["market_advice"], "Plutôt garder")
        self.assertIn("recalé", result["market_note"])
        self.assertEqual(result["nis_code"], "92035")

        with patch.object(budget_app.marche, "charger_donnees", return_value=self.fake_market_data()):
            terrain = self.client.post("/api/properties/market-estimate", json={
                "property_type": "Terrain", "state": "Bon", "land_length": 40, "land_width": 25,
                "land_status": "À bâtir", "nis_code": "92035",
            })
        self.assertEqual(terrain.status_code, 200)
        terrain_result = terrain.get_json()
        self.assertEqual(terrain_result["type_retenu"], "T001")
        self.assertEqual(terrain_result["market_median_unit"], "€/m²")
        self.assertEqual(terrain_result["transactions_reference"], 54)
        self.assertGreater(terrain_result["estimate_value"], 0)
        self.assertEqual(terrain_result["estimate_low"], round(terrain_result["estimate_value"] * 0.70))

    def test_market_estimate_uses_features_and_purchase_price(self):
        base = {
            "property_type": "Maison", "state": "Bon", "surface_m2": 180, "facades": 2,
            "occupancy": "Résidence principale", "nis_code": "92035", "commune_name": "Eghezée",
        }
        with patch.object(budget_app.marche, "charger_donnees", return_value=self.fake_market_data()):
            simple = self.client.post("/api/properties/market-estimate", json=base).get_json()
            equipped = self.client.post("/api/properties/market-estimate", json={
                **base, "standing": "Prestigieux", "peb": "A", "pool": True, "solar_panels": True,
                "equipped_kitchen": True, "garage_area_m2": 30, "cellar_area_m2": 15,
                "parking_area_m2": 25, "land_area_m2": 900,
            }).get_json()

            # Le prix d'achat est croisé avec le modèle (40 % ici, écart modéré).
            purchase = simple["estimate_value"] * 1.5
            anchored = self.client.post("/api/properties/market-estimate", json={
                **base, "purchase_value": purchase,
            }).get_json()
            # Un prix d'achat très éloigné du modèle ne pèse que pour moitié.
            far = self.client.post("/api/properties/market-estimate", json={
                **base, "purchase_value": simple["estimate_value"] * 3,
            }).get_json()
            # Année d'acquisition connue : le prix d'achat est indexé sur le marché local
            # (arrondissement : 210 000 en 2019 -> 252 000 en 2024, soit ×1,20).
            indexed = self.client.post("/api/properties/market-estimate", json={
                **base, "purchase_value": purchase, "purchase_year": 2019,
            }).get_json()

        # Les caractéristiques du bien (statut, PEB, équipements, annexes, terrain) élèvent l'estimation.
        self.assertGreater(equipped["estimate_value"], simple["estimate_value"] * 1.2)
        for marker in ("statut « Prestigieux »", "PEB A", "piscine", "garage 30 m²",
                       "cave 15 m²", "parking 25 m²", "terrain excédentaire 500 m²"):
            self.assertIn(marker, equipped["market_method"])

        # Ancrage au prix d'achat : 60 % modèle + 40 % prix d'achat.
        self.assertEqual(anchored["estimate_value"], round(simple["estimate_value"] * 0.6 + purchase * 0.4))
        self.assertIn("prix d’achat", anchored["market_method"])
        self.assertTrue(any("croisée" in line for line in anchored["market_advice_detail"]))
        self.assertLessEqual(anchored["estimate_low"], anchored["estimate_value"])
        self.assertGreaterEqual(anchored["estimate_high"], anchored["estimate_value"])

        # Écart extrême (prix d'achat = 3 × le modèle) : poids réduit à 20 %.
        self.assertEqual(far["estimate_value"], round(simple["estimate_value"] * 0.8 + simple["estimate_value"] * 3 * 0.2))

        # Prix d'achat indexé avant croisement.
        expected_indexed = round(simple["estimate_value"] * 0.6 + purchase * 1.2 * 0.4)
        self.assertEqual(indexed["estimate_value"], expected_indexed)
        self.assertIn("actualisé", indexed["market_method"])

    def test_property_purchase_year_validation(self):
        member_id = self.client.post("/api/members", json={"name": "Zoé", "relationship": "Fille"}).get_json()["id"]
        base = {
            "member_id": member_id, "name": "Maison acquise", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 300000, "current_value": 350000, "state": "Bon",
        }
        self.assertEqual(self.client.post("/api/properties", json={**base, "purchase_year": 1800}).status_code, 400)
        self.assertEqual(self.client.post("/api/properties", json={**base, "purchase_year": "hier"}).status_code, 400)
        self.assertEqual(self.client.post("/api/properties", json={
            **base, "purchase_year": budget_app.date.today().year + 1,
        }).status_code, 400)

        created = self.client.post("/api/properties", json={**base, "purchase_year": 2021})
        self.assertEqual(created.status_code, 201)
        stored = next(item for item in self.client.get("/api/properties").get_json() if item["name"] == "Maison acquise")
        self.assertEqual(stored["purchase_year"], 2021)

        cleared = self.client.put(f"/api/properties/{created.get_json()['id']}", json={**base, "purchase_year": ""})
        self.assertEqual(cleared.status_code, 200)
        self.assertIsNone(cleared.get_json()["purchase_year"])

    def test_market_estimate_route_uses_reverse_geocoding_and_reports_errors(self):
        localisation = {
            "latitude": 50.6081838, "longitude": 4.9158327, "nis_code": "92035",
            "commune_name": "Eghezée", "city": "Eghezée", "postal_code": "5310",
        }
        with patch.object(budget_app.marche, "charger_donnees", return_value=self.fake_market_data()), \
                patch.object(budget_app.marche, "inverser_geocodage", return_value=localisation) as mocked_inverse:
            response = self.client.post("/api/properties/market-estimate", json={
                "property_type": "Appartement", "state": "Bon", "surface_m2": 85,
                "latitude": 50.6081838, "longitude": 4.9158327,
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["commune_name"], "Eghezée")
        mocked_inverse.assert_called_once_with(50.6081838, 4.9158327)

        self.assertEqual(self.client.post("/api/properties/market-estimate", json={
            "property_type": "Maison", "state": "Bon",
        }).status_code, 400)

        with patch.object(budget_app.marche, "charger_donnees", return_value=self.fake_market_data()):
            missing = self.client.post("/api/properties/market-estimate", json={
                "property_type": "Maison", "state": "Bon", "nis_code": "99999",
            })
        self.assertEqual(missing.status_code, 502)
        self.assertIn("Aucune donnée de marché", missing.get_json()["error"])

        with patch.object(budget_app.marche, "geocoder", return_value=localisation):
            # Sans code NIS ni coordonnées, l'adresse est géocodée à la volée.
            with patch.object(budget_app.marche, "charger_donnees", return_value=self.fake_market_data()):
                via_address = self.client.post("/api/properties/market-estimate", json={
                    "property_type": "Maison", "state": "Bon", "address": "Rue de Namur 1, 5310 Eghezée",
                })
        self.assertEqual(via_address.status_code, 200)
        self.assertEqual(via_address.get_json()["nis_code"], "92035")

    @staticmethod
    def next_month(year: int, month: int) -> tuple[int, int]:
        return (year + 1, 1) if month == 12 else (year, month + 1)

    def test_auto_recurring_creates_current_month_once_and_respects_manual_entries(self):
        today = budget_app.date.today()
        year_now, month_now = today.year, today.month

        # Par défaut, une récurrence n'est pas automatique.
        manual_model = self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Abonnement manuel", "category": "Loisirs", "amount": 15, "day": 5,
        })
        self.assertEqual(manual_model.status_code, 201)
        self.assertEqual(manual_model.get_json()["auto"], 0)

        salary = self.client.post("/api/recurring", json={
            "kind": "income", "label": "Salaire mensuel", "category": "Salaire", "origin": "Employeur",
            "amount": 2500, "day": 1, "auto": True,
        })
        self.assertEqual(salary.status_code, 201)
        self.assertEqual(salary.get_json()["auto"], 1)

        rent = self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Loyer", "category": "Logement", "origin": "Propriétaire",
            "amount": 900, "day": 3, "auto": True,
        })
        self.assertEqual(rent.status_code, 201)

        # Une opération manuelle équivalente au loyer existe déjà ce mois-ci.
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": f"{year_now}-{month_now:02d}-02", "kind": "expense", "label": "loyer ",
            "origin": "Propriétaire", "amount": 910,
        }).status_code, 201)

        run = self.client.post("/api/recurring/auto-run", json={"year": year_now, "month": month_now})
        self.assertEqual(run.status_code, 200)
        result = run.get_json()
        self.assertEqual((result["created"], result["skipped_existing"], result["skipped_manual"]), (1, 0, 1))
        self.assertEqual(result["auto_templates"], 2)
        reasons = {detail["label"]: detail["reason"] for detail in result["details"]}
        self.assertEqual(reasons, {"Salaire mensuel": "created", "Loyer": "manual"})

        transactions = self.client.get(f"/api/transactions?year={year_now}").get_json()
        labels = sorted(item["label"] for item in transactions)
        self.assertEqual(labels, ["Salaire mensuel", "loyer"])
        created = next(item for item in transactions if item["label"] == "Salaire mensuel")
        self.assertEqual(created["amount"], 2500)
        self.assertEqual(created["allocations"], [{"category": "Salaire", "amount": 2500}])
        self.assertTrue(created["date"].startswith(f"{year_now}-{month_now:02d}-"))

        # Deuxième passage : idempotent.
        second = self.client.post("/api/recurring/auto-run", json={"year": year_now, "month": month_now})
        self.assertEqual(second.status_code, 200)
        self.assertEqual((second.get_json()["created"], second.get_json()["skipped_existing"], second.get_json()["skipped_manual"]),
                         (0, 1, 1))
        self.assertEqual(len(self.client.get(f"/api/transactions?year={year_now}").get_json()), 2)

        # Désactiver Auto empêche la génération automatique d'un autre modèle.
        self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Netflix", "category": "Loisirs", "amount": 12, "day": 8, "auto": True,
        })
        netflix = next(item for item in self.client.get("/api/recurring").get_json() if item["label"] == "Netflix")
        updated = self.client.put(f"/api/recurring/{netflix['id']}", json={
            "kind": "expense", "label": "Netflix", "category": "Loisirs", "amount": 12, "day": 8, "auto": False,
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["auto"], 0)
        run_again = self.client.post("/api/recurring/auto-run", json={"year": year_now, "month": month_now})
        self.assertEqual(run_again.get_json()["created"], 0)

        # Un mois passé est accepté, un mois futur est refusé.
        past_year, past_month = (year_now - 1, 12) if month_now == 1 else (year_now, month_now - 1)
        self.assertEqual(self.client.post("/api/recurring/auto-run", json={"year": past_year, "month": past_month}).status_code, 200)
        future_year, future_month = self.next_month(year_now, month_now)
        future = self.client.post("/api/recurring/auto-run", json={"year": future_year, "month": future_month})
        self.assertEqual(future.status_code, 400)
        self.assertIn("mois à venir", future.get_json()["error"])

    def test_future_operations_can_be_recorded_and_viewed(self):
        today = budget_app.date.today()
        year_now, month_now = today.year, today.month
        future_year, future_month = self.next_month(year_now, month_now)
        future_key = f"{future_year}-{future_month:02d}"

        # Une opération datée dans le futur est acceptée ; imputée à un mois à venir,
        # elle reste « à valider » et n’entre dans les totaux qu’après confirmation (✓).
        created = self.client.post("/api/transactions", json={
            "date": f"{future_key}-10", "kind": "expense", "label": "Provision école", "amount": 250,
            "allocations": [{"category": "École", "amount": 250}],
        })
        self.assertEqual(created.status_code, 201)
        transaction = created.get_json()
        self.assertEqual((transaction["date"], transaction["validated"]), (f"{future_key}-10", 0))

        # Le mois futur est consultable dans la liste, le bilan et le tableau de bord ;
        # tant qu’elle n’est pas validée, l’opération est exclue des totaux.
        listed = self.client.get(f"/api/transactions?year={future_year}&month={future_month}")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([item["label"] for item in listed.get_json()], ["Provision école"])
        summary = self.client.get(f"/api/month-summary?year={future_year}&month={future_month}")
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(summary.get_json()["expense"], 0)
        future_dashboard = self.client.get(f"/api/dashboard?year={future_year}&period=month&month={future_month}")
        self.assertEqual(future_dashboard.status_code, 200)
        self.assertEqual(future_dashboard.get_json()["net_expense"], 0)

        # La validation (✓) fait entrer l’opération dans les totaux de son mois.
        self.assertEqual(self.client.post(f"/api/transactions/{transaction['id']}/validate").status_code, 200)
        summary = self.client.get(f"/api/month-summary?year={future_year}&month={future_month}")
        self.assertEqual(summary.get_json()["expense"], 250)
        future_dashboard = self.client.get(f"/api/dashboard?year={future_year}&period=month&month={future_month}")
        self.assertEqual(future_dashboard.get_json()["net_expense"], 250)

        # L’opération future peut être modifiée vers une autre date future.
        later_year, later_month = self.next_month(future_year, future_month)
        edited = self.client.put(f"/api/transactions/{transaction['id']}", json={
            "kind": "expense", "label": "Provision école", "date": f"{later_year}-{later_month:02d}-12",
            "amount": 300, "allocations": [{"category": "École", "amount": 300}],
        })
        self.assertEqual(edited.status_code, 200)
        self.assertEqual((edited.get_json()["date"], edited.get_json()["amount"]),
                         (f"{later_year}-{later_month:02d}-12", 300))

        # Un transfert interne futur est également accepté.
        member = self.client.post("/api/members", json={"name": "Noé", "relationship": "Fils"}).get_json()["id"]
        courant = self.client.post("/api/savings", json={
            "name": "Courant futur", "account_type": "Compte courant", "member_id": member, "balance": 100,
        }).get_json()
        epargne = self.client.post("/api/savings", json={
            "name": "Épargne future", "account_type": "Épargne", "member_id": member, "balance": 100,
        }).get_json()
        transfer = self.client.post("/api/transactions", json={
            "date": f"{future_key}-15", "kind": "transfer", "label": "Épargne programmée", "amount": 50,
            "account_id": courant["id"], "transfer_account_id": epargne["id"],
        })
        self.assertEqual(transfer.status_code, 201)

        # Des opérations insérées directement dans un mois futur restent visibles.
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO transactions(date, kind, label, amount) VALUES(?, 'expense', 'Futur direct', 99)",
                (f"{future_key}-20",),
            )
        whole_year = self.client.get(f"/api/transactions?year={future_year}")
        self.assertEqual(whole_year.status_code, 200)
        labels = [item["label"] for item in whole_year.get_json()]
        self.assertIn("Futur direct", labels)
        self.assertIn("Épargne programmée", labels)

        # L’année future et l’année suivante sont proposées dans le calendrier.
        bootstrap = self.client.get("/api/bootstrap").get_json()
        self.assertIn(future_year, bootstrap["years"])
        self.assertIn(year_now + 1, bootstrap["years"])
        self.assertEqual(bootstrap["current"], {"year": year_now, "month": month_now})

        # L’interface signale qu’une date future est acceptée.
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("Une date future est acceptée", page)
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("maxControlMonthForYear", script)

        # La génération des récurrences reste bornée aux mois accessibles du mois courant.
        self.assertEqual(self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Assurance", "category": "Assurances", "amount": 60, "day": 15,
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/recurring/generate", json={"year": future_year, "month": future_month}).status_code, 400)
        if month_now < 12:
            bounded = self.client.post("/api/recurring/generate", json={"year": year_now, "period": "year"})
            self.assertEqual(bounded.status_code, 200)
            self.assertEqual(bounded.get_json()["months"], list(range(1, month_now + 1)))
            self.assertTrue(bounded.get_json()["clamped_future"])

    def test_month_opening_balance_defaults_to_zero_and_can_be_adjusted(self):
        today = budget_app.date.today()
        year_now, month_now = today.year, today.month
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": f"{year_now}-{month_now:02d}-01", "kind": "income", "label": "Salaire", "amount": 1000,
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": f"{year_now}-{month_now:02d}-02", "kind": "expense", "label": "Loyer", "amount": 400,
        }).status_code, 201)

        summary = self.client.get(f"/api/month-summary?year={year_now}&month={month_now}").get_json()
        self.assertEqual((summary["opening_balance"], summary["opening_recorded"]), (0, False))
        self.assertEqual(summary["closing_balance"], summary["balance"])
        self.assertTrue(summary["is_current_month"])

        saved = self.client.put("/api/month-opening", json={"year": year_now, "month": month_now, "opening": 1500})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.get_json()["opening_balance"], 1500)

        summary = self.client.get(f"/api/month-summary?year={year_now}&month={month_now}").get_json()
        self.assertEqual((summary["opening_balance"], summary["opening_recorded"]), (1500, True))
        self.assertEqual(summary["closing_balance"], round(1500 + 1000 - 400, 2))

        adjusted = self.client.put("/api/month-opening", json={"year": year_now, "month": month_now, "opening": 1750.5})
        self.assertEqual(adjusted.status_code, 200)
        summary = self.client.get(f"/api/month-summary?year={year_now}&month={month_now}").get_json()
        self.assertEqual((summary["opening_balance"], summary["closing_balance"]), (1750.5, 2350.5))

        # Le solde de départ d'un mois devient le solde final du mois précédent.
        previous_year, previous_month = (year_now - 1, 12) if month_now == 1 else (year_now, month_now - 1)
        if month_now == 1:
            self.client.put("/api/month-opening", json={"year": previous_year, "month": previous_month, "opening": 500})
        previous = self.client.get(f"/api/month-summary?year={previous_year}&month={previous_month}").get_json()
        self.assertEqual(summary["previous_closing"], previous["closing_balance"])
        self.assertEqual(summary["previous"]["closing_balance"], previous["closing_balance"])

        future_year, future_month = self.next_month(year_now, month_now)
        future_opening = self.client.put("/api/month-opening", json={
            "year": future_year, "month": future_month, "opening": 100,
        })
        self.assertEqual(future_opening.status_code, 200)
        self.assertEqual(future_opening.get_json()["opening_balance"], 100)
        self.assertEqual(self.client.put("/api/month-opening", json={
            "year": year_now, "month": month_now, "opening": "beaucoup",
        }).status_code, 400)

        # Le solde de départ est inclus dans les totaux mensuels sans modifier les opérations.
        self.assertEqual(len(self.client.get(f"/api/transactions?year={year_now}").get_json()), 2)


    def test_transaction_account_default_and_inline_change(self):
        john = self.client.post("/api/members", json={"name": "John", "relationship": "Père"}).get_json()["id"]

        def create(payload):
            response = self.client.post("/api/savings", json=payload)
            self.assertEqual(response.status_code, 201)
            return response.get_json()

        john_current = create({"name": "Fortis Cpt courant John", "account_type": "Compte courant", "member_id": john, "balance": 425})
        common_current = create({"name": "Lanuit - Chauvier", "account_type": "Compte courant", "member_id": None, "balance": 100})
        savings = create({"name": "Épargne John", "account_type": "Épargne", "member_id": john, "balance": 5000})

        # Deux comptes désignés : le compte personnel est proposé par défaut.
        result = self.client.put("/api/savings/operations", json={"ids": [common_current["id"], john_current["id"]]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.get_json()["default_id"], john_current["id"])
        stored = {item["id"]: item for item in self.client.get("/api/savings").get_json()}
        self.assertEqual(stored[john_current["id"]]["default_operations_account"], 1)
        self.assertEqual(stored[common_current["id"]]["default_operations_account"], 0)

        # Une opération sans compte reçoit le compte proposé par défaut.
        saved = self.client.post("/api/transactions", json={
            "date": "2026-11-12", "kind": "expense", "label": "Courses", "amount": 42,
            "allocations": [{"category": "Courses", "amount": 42}],
        })
        self.assertEqual(saved.status_code, 201)
        transaction = saved.get_json()
        self.assertEqual(transaction["account_id"], john_current["id"])
        self.assertEqual(transaction["account_name"], "Fortis Cpt courant John")
        self.assertIsNone(transaction["transfer_account_id"])

        # Un compte explicite est accepté s'il fait partie des comptes du ménage.
        chosen = self.client.post("/api/transactions", json={
            "date": "2026-11-13", "kind": "income", "label": "Remboursement", "amount": 30,
            "account_id": common_current["id"], "allocations": [{"category": "Remboursement", "amount": 30}],
        })
        self.assertEqual(chosen.status_code, 201)
        self.assertEqual(chosen.get_json()["account_id"], common_current["id"])

        # Un compte hors opérations du ménage est refusé.
        invalid = self.client.post("/api/transactions", json={
            "date": "2026-11-13", "kind": "expense", "label": "Refusé", "amount": 10,
            "account_id": savings["id"],
        })
        self.assertEqual(invalid.status_code, 400)

        # Changement de compte d'une ligne existante.
        changed = self.client.put(f"/api/transactions/{transaction['id']}/account", json={"account_id": common_current["id"]})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.get_json()["account_name"], "Lanuit - Chauvier")
        listed = {item["id"]: item for item in self.client.get("/api/transactions?year=2026").get_json()}
        self.assertEqual(listed[transaction["id"]]["account_id"], common_current["id"])
        self.assertEqual(self.client.put(f"/api/transactions/{transaction['id']}/account", json={"account_id": savings["id"]}).status_code, 400)
        self.assertEqual(self.client.put("/api/transactions/999999/account", json={"account_id": john_current["id"]}).status_code, 404)

        # Un seul compte désigné : il devient proposé par défaut.
        single = self.client.put("/api/savings/operations", json={"ids": [common_current["id"]]})
        self.assertEqual(single.status_code, 200)
        self.assertEqual(single.get_json()["default_id"], common_current["id"])
        # Le choix explicite du compte par défaut est conservé.
        explicit = self.client.put("/api/savings/operations", json={"ids": [common_current["id"], john_current["id"]], "default_id": common_current["id"]})
        self.assertEqual(explicit.status_code, 200)
        self.assertEqual(explicit.get_json()["default_id"], common_current["id"])
        self.assertEqual(self.client.put("/api/savings/operations", json={"ids": [common_current["id"]], "default_id": john_current["id"]}).status_code, 400)

    def test_transfers_between_household_accounts_do_not_affect_totals(self):
        john = self.client.post("/api/members", json={"name": "John", "relationship": "Père"}).get_json()["id"]

        def create(payload):
            response = self.client.post("/api/savings", json=payload)
            self.assertEqual(response.status_code, 201)
            return response.get_json()

        john_current = create({"name": "Fortis Cpt courant John", "account_type": "Compte courant", "member_id": john, "balance": 425})
        common_current = create({"name": "Lanuit - Chauvier", "account_type": "Compte courant", "member_id": None, "balance": 100})
        savings = create({"name": "Épargne John", "account_type": "Épargne", "member_id": john, "balance": 5000})
        self.client.put("/api/savings/operations", json={"ids": [john_current["id"], common_current["id"]]})

        # Une recette et une dépense classiques.
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-11-01", "kind": "income", "label": "Salaire", "amount": 1000,
            "allocations": [{"category": "Salaire", "amount": 1000}],
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-11-02", "kind": "expense", "label": "Loyer", "amount": 300,
            "allocations": [{"category": "Logement", "amount": 300}],
        }).status_code, 201)

        # Apport du compte personnel de John vers le compte commun.
        transfer = self.client.post("/api/transactions", json={
            "date": "2026-11-05", "kind": "transfer", "label": "Apport compte commun", "amount": 250,
            "account_id": john_current["id"], "transfer_account_id": common_current["id"],
        })
        self.assertEqual(transfer.status_code, 201)
        created = transfer.get_json()
        self.assertEqual(created["kind"], "transfer")
        self.assertEqual(created["account_name"], "Fortis Cpt courant John")
        self.assertEqual(created["transfer_account_name"], "Lanuit - Chauvier")
        self.assertEqual(created["allocations"], [])
        # Les deux comptes sont des comptes des opérations : le transfert est neutre.
        self.assertEqual(created["transfer_effect"], "")

        # Remboursement du compte commun vers le compte personnel.
        repayment = self.client.post("/api/transactions", json={
            "date": "2026-11-06", "kind": "transfer", "label": "Remboursement", "amount": 50,
            "account_id": common_current["id"], "transfer_account_id": john_current["id"],
        })
        self.assertEqual(repayment.status_code, 201)

        # Les transferts entre comptes courants des opérations restent hors des totaux.
        dashboard = self.client.get("/api/dashboard?year=2026&period=month&month=11").get_json()
        self.assertEqual(dashboard["income"], 1000)
        self.assertEqual(dashboard["expense"], 300)
        self.assertEqual(dashboard["balance"], 700)
        self.assertEqual(dashboard["transfer_count"], 2)
        self.assertEqual(dashboard["transfer_total"], 300)
        self.assertEqual((dashboard["transfer_income_count"], dashboard["transfer_income_total"]), (0, 0))
        self.assertEqual((dashboard["transfer_expense_count"], dashboard["transfer_expense_total"]), (0, 0))
        self.assertEqual((dashboard["transfer_neutral_count"], dashboard["transfer_neutral_total"]), (2, 300))
        categories = {item["category"]: item["amount"] for item in dashboard["categories"]["expense"]}
        self.assertEqual(categories, {"Logement": 300})
        summary = self.client.get("/api/month-summary?year=2026&month=11").get_json()
        self.assertEqual(summary["income"], 1000)
        self.assertEqual(summary["expense"], 300)
        self.assertEqual(summary["balance"], 700)
        self.assertEqual(summary["transfer_count"], 2)
        self.assertEqual((summary["transfer_neutral_count"], summary["transfer_neutral_total"]), (2, 300))

        # Le journal distingue les trois types.
        self.assertEqual([item["label"] for item in self.client.get("/api/transactions?year=2026&month=11&kind=transfer").get_json()],
                         ["Remboursement", "Apport compte commun"])
        self.assertEqual([item["label"] for item in self.client.get("/api/transactions?year=2026&month=11&kind=income").get_json()], ["Salaire"])
        self.assertEqual([item["label"] for item in self.client.get("/api/transactions?year=2026&month=11&kind=expense").get_json()], ["Loyer"])
        all_transactions = self.client.get("/api/transactions?year=2026&month=11").get_json()
        self.assertEqual(len(all_transactions), 4)
        self.assertEqual(all_transactions[-1]["kind"], "transfer")

        # Le compte d'un transfert ne se modifie pas comme une opération classique.
        self.assertEqual(self.client.put(f"/api/transactions/{created['id']}/account", json={"account_id": common_current["id"]}).status_code, 400)

        # Un transfert peut aussi viser un compte d'épargne.
        to_savings = self.client.post("/api/transactions", json={
            "date": "2026-11-07", "kind": "transfer", "label": "Épargne mensuelle", "amount": 100,
            "account_id": john_current["id"], "transfer_account_id": savings["id"],
        })
        self.assertEqual(to_savings.status_code, 201)
        self.assertEqual(to_savings.get_json()["transfer_account_name"], "Épargne John")
        # Le transfert quitte un compte des opérations vers l'épargne : c'est une sortie.
        self.assertEqual(to_savings.get_json()["transfer_effect"], "expense")

        # Validations.
        invalid_payloads = [
            {"date": "2026-11-08", "kind": "transfer", "label": "Sans destination", "amount": 10, "account_id": john_current["id"]},
            {"date": "2026-11-08", "kind": "transfer", "label": "Même compte", "amount": 10, "account_id": john_current["id"], "transfer_account_id": john_current["id"]},
            {"date": "2026-11-08", "kind": "transfer", "label": "Montant nul", "amount": 0, "account_id": john_current["id"], "transfer_account_id": common_current["id"]},
            {"date": "2026-11-08", "kind": "transfer", "label": "Montant négatif", "amount": -25, "account_id": john_current["id"], "transfer_account_id": common_current["id"]},
            {"date": "2026-11-08", "kind": "transfer", "label": "Compte inconnu", "amount": 10, "account_id": 999999, "transfer_account_id": common_current["id"]},
        ]
        for payload in invalid_payloads:
            with self.subTest(label=payload["label"]):
                self.assertEqual(self.client.post("/api/transactions", json=payload).status_code, 400)

        # Le transfert vers l'épargne compte en dépense ; les deux autres restent neutres.
        dashboard = self.client.get("/api/dashboard?year=2026&period=month&month=11").get_json()
        self.assertEqual((dashboard["income"], dashboard["expense"], dashboard["balance"]), (1000, 400, 600))
        self.assertEqual(dashboard["transfer_count"], 3)
        self.assertEqual(dashboard["transfer_total"], 400)
        self.assertEqual((dashboard["transfer_expense_count"], dashboard["transfer_expense_total"]), (1, 100))
        self.assertEqual((dashboard["transfer_neutral_count"], dashboard["transfer_neutral_total"]), (2, 300))
        summary = self.client.get("/api/month-summary?year=2026&month=11").get_json()
        self.assertEqual((summary["income"], summary["expense"], summary["balance"]), (1000, 400, 600))
        self.assertEqual((summary["transfer_expense_count"], summary["transfer_expense_total"]), (1, 100))

    def test_transfer_feeding_current_account_counts_as_income(self):
        john = self.client.post("/api/members", json={"name": "John", "relationship": "Père"}).get_json()["id"]

        def create(payload):
            response = self.client.post("/api/savings", json=payload)
            self.assertEqual(response.status_code, 201)
            return response.get_json()

        john_current = create({"name": "Fortis Cpt courant John", "account_type": "Compte courant", "member_id": john, "balance": 425})
        common_current = create({"name": "Lanuit - Chauvier", "account_type": "Compte courant", "member_id": None, "balance": 100})
        savings = create({"name": "Épargne + (cpt 2289)", "account_type": "Épargne", "member_id": john, "balance": 13000})
        investments = create({"name": "Gestion Titre", "account_type": "Gestion discrétionnaire", "member_id": john, "balance": 527965})
        self.client.put("/api/savings/operations", json={"ids": [john_current["id"], common_current["id"]]})

        # Une recette et une dépense classiques.
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-11-02", "kind": "income", "label": "Salaire", "amount": 1000,
            "allocations": [{"category": "Salaire", "amount": 1000}],
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-11-03", "kind": "expense", "label": "Loyer", "amount": 300,
            "allocations": [{"category": "Logement", "amount": 300}],
        }).status_code, 201)

        # Retrait du compte de placements vers le compte courant : recette du compte courant.
        transfer = self.client.post("/api/transactions", json={
            "date": "2026-11-10", "kind": "transfer", "label": "Transfert compte épargne", "amount": 849,
            "account_id": investments["id"], "transfer_account_id": john_current["id"],
        })
        self.assertEqual(transfer.status_code, 201)
        created = transfer.get_json()
        self.assertEqual(created["kind"], "transfer")
        self.assertEqual(created["transfer_effect"], "income")
        self.assertEqual(created["account_name"], "Gestion Titre")
        self.assertEqual(created["transfer_account_name"], "Fortis Cpt courant John")

        dashboard = self.client.get("/api/dashboard?year=2026&period=month&month=11").get_json()
        self.assertEqual((dashboard["income"], dashboard["expense"], dashboard["balance"]), (1849, 300, 1549))
        self.assertEqual((dashboard["transfer_count"], dashboard["transfer_total"]), (1, 849))
        self.assertEqual((dashboard["transfer_income_count"], dashboard["transfer_income_total"]), (1, 849))
        self.assertEqual((dashboard["transfer_expense_count"], dashboard["transfer_expense_total"]), (0, 0))
        self.assertEqual((dashboard["transfer_neutral_count"], dashboard["transfer_neutral_total"]), (0, 0))
        categories = {item["category"]: item["amount"] for item in dashboard["categories"]["income"]}
        self.assertEqual(categories, {"Salaire": 1000, "Transfert entrant (autre compte)": 849})
        # Série du mois par semaine : S1 (1–7) = salaire et loyer, S2 (8–14) = transfert.
        self.assertEqual([item["income"] for item in dashboard["series"]], [1000, 849, 0, 0, 0])
        self.assertEqual([item["expense"] for item in dashboard["series"]], [300, 0, 0, 0, 0])

        # Série annuelle par mois : novembre intègre le transfert.
        yearly = self.client.get("/api/dashboard?year=2026&period=year").get_json()
        november = next(item for item in yearly["series"] if item["month"] == 11)
        self.assertEqual((november["income"], november["expense"]), (1849, 300))

        # Bilan du mois : mêmes totaux, détail des transferts et série annuelle.
        summary = self.client.get("/api/month-summary?year=2026&month=11").get_json()
        self.assertEqual((summary["income"], summary["expense"], summary["balance"]), (1849, 300, 1549))
        self.assertEqual((summary["transfer_income_count"], summary["transfer_income_total"]), (1, 849))
        self.assertEqual((summary["transfer_expense_count"], summary["transfer_expense_total"]), (0, 0))
        self.assertEqual(summary["series"][10]["income"], 1849)
        self.assertEqual(summary["series"][10]["expense"], 300)

        # Le journal expose l'effet du transfert (pour l'affichage recette / dépense).
        rows = self.client.get("/api/transactions?year=2026&month=11").get_json()
        journal_transfer = next(item for item in rows if item["kind"] == "transfer")
        self.assertEqual(journal_transfer["transfer_effect"], "income")
        self.assertEqual(journal_transfer["transfer_account_name"], "Fortis Cpt courant John")

        # Un transfert qui alimente le compte courant commun compte aussi en recette.
        to_common = self.client.post("/api/transactions", json={
            "date": "2026-11-12", "kind": "transfer", "label": "Apport compte commun", "amount": 100,
            "account_id": savings["id"], "transfer_account_id": common_current["id"],
        })
        self.assertEqual(to_common.status_code, 201)
        self.assertEqual(to_common.get_json()["transfer_effect"], "income")
        dashboard = self.client.get("/api/dashboard?year=2026&period=month&month=11").get_json()
        self.assertEqual(dashboard["income"], 1949)
        self.assertEqual((dashboard["transfer_income_count"], dashboard["transfer_income_total"]), (2, 949))

        # Transfert entre deux comptes hors opérations : neutre.
        outside = self.client.post("/api/transactions", json={
            "date": "2026-11-13", "kind": "transfer", "label": "Placement", "amount": 500,
            "account_id": savings["id"], "transfer_account_id": investments["id"],
        })
        self.assertEqual(outside.status_code, 201)
        self.assertEqual(outside.get_json()["transfer_effect"], "")
        dashboard = self.client.get("/api/dashboard?year=2026&period=month&month=11").get_json()
        self.assertEqual((dashboard["income"], dashboard["expense"], dashboard["balance"]), (1949, 300, 1649))
        self.assertEqual((dashboard["transfer_neutral_count"], dashboard["transfer_neutral_total"]), (1, 500))
        self.assertEqual((dashboard["transfer_count"], dashboard["transfer_total"]), (3, 1449))

        # Transfert d'un compte courant vers l'épargne : dépense.
        outgoing = self.client.post("/api/transactions", json={
            "date": "2026-11-14", "kind": "transfer", "label": "Mise en épargne", "amount": 200,
            "account_id": common_current["id"], "transfer_account_id": savings["id"],
        })
        self.assertEqual(outgoing.status_code, 201)
        self.assertEqual(outgoing.get_json()["transfer_effect"], "expense")
        dashboard = self.client.get("/api/dashboard?year=2026&period=month&month=11").get_json()
        self.assertEqual((dashboard["income"], dashboard["expense"], dashboard["balance"]), (1949, 500, 1449))
        self.assertEqual((dashboard["transfer_expense_count"], dashboard["transfer_expense_total"]), (1, 200))
        expense_categories = {item["category"]: item["amount"] for item in dashboard["categories"]["expense"]}
        self.assertEqual(expense_categories, {"Logement": 300, "Transfert sortant (autre compte)": 200})

    def test_transfer_debits_source_and_credits_destination(self):
        def create(payload):
            response = self.client.post("/api/savings", json=payload)
            self.assertEqual(response.status_code, 201)
            return response.get_json()

        courant = create({"name": "Compte courant transfert", "account_type": "Compte courant",
                          "member_id": None, "balance": 1000})
        epargne = create({"name": "Épargne transfert", "account_type": "Épargne",
                          "member_id": None, "balance": 500})

        def balances():
            stored = {item["id"]: round(float(item["balance"]), 2) for item in self.client.get("/api/savings").get_json()}
            return stored[courant["id"]], stored[epargne["id"]]

        self.assertEqual(balances(), (1000.0, 500.0))

        # Créer un transfert débite le compte source et crédite le compte destinataire.
        created = self.client.post("/api/transactions", json={
            "date": "2026-11-05", "kind": "transfer", "label": "Mise en épargne", "amount": 200,
            "account_id": courant["id"], "transfer_account_id": epargne["id"],
        })
        self.assertEqual(created.status_code, 201)
        transfer_id = created.get_json()["id"]
        self.assertEqual(balances(), (800.0, 700.0))

        # Une recette ou une dépense ordinaire ne touche pas aux soldes des comptes.
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-11-06", "kind": "expense", "label": "Courses", "amount": 50,
            "allocations": [{"category": "Courses", "amount": 50}],
        }).status_code, 201)
        self.assertEqual(balances(), (800.0, 700.0))

        # Modifier le montant ajuste les deux soldes (200 → 300).
        edited = self.client.put(f"/api/transactions/{transfer_id}", json={
            "date": "2026-11-05", "kind": "transfer", "label": "Mise en épargne", "amount": 300,
            "account_id": courant["id"], "transfer_account_id": epargne["id"],
        })
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(balances(), (700.0, 800.0))

        # Inverser le sens du transfert remet chaque compte à sa juste place.
        reversed_transfer = self.client.put(f"/api/transactions/{transfer_id}", json={
            "date": "2026-11-05", "kind": "transfer", "label": "Retrait de l’épargne", "amount": 250,
            "account_id": epargne["id"], "transfer_account_id": courant["id"],
        })
        self.assertEqual(reversed_transfer.status_code, 200)
        self.assertEqual(balances(), (1250.0, 250.0))

        # Changer de compte destinataire réajuste les soldes des trois comptes concernés.
        autre = create({"name": "Seconde épargne", "account_type": "Épargne", "member_id": None, "balance": 100})
        moved = self.client.put(f"/api/transactions/{transfer_id}", json={
            "date": "2026-11-05", "kind": "transfer", "label": "Retrait de l’épargne", "amount": 250,
            "account_id": epargne["id"], "transfer_account_id": autre["id"],
        })
        self.assertEqual(moved.status_code, 200)
        stored = {item["id"]: round(float(item["balance"]), 2) for item in self.client.get("/api/savings").get_json()}
        self.assertEqual((stored[courant["id"]], stored[epargne["id"]], stored[autre["id"]]), (1000.0, 250.0, 350.0))

        # Transformer le transfert en dépense rend aux comptes leur solde d’avant.
        converted = self.client.put(f"/api/transactions/{transfer_id}", json={
            "date": "2026-11-05", "kind": "expense", "label": "Retrait corrigé", "amount": 250,
            "allocations": [{"category": "Autre", "amount": 250}],
        })
        self.assertEqual(converted.status_code, 200)
        stored = {item["id"]: round(float(item["balance"]), 2) for item in self.client.get("/api/savings").get_json()}
        self.assertEqual((stored[epargne["id"]], stored[autre["id"]]), (500.0, 100.0))

        # À l’inverse, une dépense modifiée en transfert produit son effet sur les comptes.
        back_to_transfer = self.client.put(f"/api/transactions/{transfer_id}", json={
            "date": "2026-11-05", "kind": "transfer", "label": "Vers épargne", "amount": 150,
            "account_id": courant["id"], "transfer_account_id": epargne["id"],
        })
        self.assertEqual(back_to_transfer.status_code, 200)
        self.assertEqual(balances(), (850.0, 650.0))

        # Supprimer le transfert annule son effet.
        self.assertEqual(self.client.delete(f"/api/transactions/{transfer_id}").status_code, 200)
        self.assertEqual(balances(), (1000.0, 500.0))

        # Un transfert en attente (validated = 0) n’a pas d’effet avant validation.
        pending = self.client.post("/api/transactions", json={
            "date": "2026-11-07", "kind": "transfer", "label": "Transfert à valider", "amount": 100,
            "account_id": courant["id"], "transfer_account_id": epargne["id"],
        }).get_json()
        with budget_app.connect_db() as db:
            db.execute("UPDATE transactions SET validated=0 WHERE id=?", (pending["id"],))
            db.execute("UPDATE savings_accounts SET balance=1000 WHERE id=?", (courant["id"],))
            db.execute("UPDATE savings_accounts SET balance=500 WHERE id=?", (epargne["id"],))
        self.assertEqual(balances(), (1000.0, 500.0))
        self.assertEqual(self.client.post(f"/api/transactions/{pending['id']}/validate").status_code, 200)
        self.assertEqual(balances(), (900.0, 600.0))
        # La validation d’une dépense en attente ne change pas les soldes.
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-11-08", "kind": "expense", "label": "Dépense à valider", "amount": 40,
            "allocations": [{"category": "Autre", "amount": 40}],
        }).status_code, 201)
        expense_id = next(item["id"] for item in self.client.get("/api/transactions?year=2026&month=11").get_json()
                          if item["label"] == "Dépense à valider")
        with budget_app.connect_db() as db:
            db.execute("UPDATE transactions SET validated=0 WHERE id=?", (expense_id,))
        self.assertEqual(self.client.post(f"/api/transactions/{expense_id}/validate").status_code, 200)
        self.assertEqual(balances(), (900.0, 600.0))

        # Un transfert invalide ne modifie aucun solde.
        for payload in (
            {"date": "2026-11-09", "kind": "transfer", "label": "Même compte", "amount": 10,
             "account_id": courant["id"], "transfer_account_id": courant["id"]},
            {"date": "2026-11-09", "kind": "transfer", "label": "Montant négatif", "amount": -10,
             "account_id": courant["id"], "transfer_account_id": epargne["id"]},
            {"date": "2026-11-09", "kind": "transfer", "label": "Compte inconnu", "amount": 10,
             "account_id": 999999, "transfer_account_id": epargne["id"]},
        ):
            with self.subTest(label=payload["label"]):
                self.assertEqual(self.client.post("/api/transactions", json=payload).status_code, 400)
                self.assertEqual(balances(), (900.0, 600.0))

        # L’interface rafraîchit les soldes après un transfert et l’explique.
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("refreshSavingsAccounts", script)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("le compte source est débité du montant", page)

    def test_recurring_and_import_use_default_account(self):
        john = self.client.post("/api/members", json={"name": "John", "relationship": "Père"}).get_json()["id"]
        john_current = self.client.post("/api/savings", json={"name": "Fortis Cpt courant John", "account_type": "Compte courant", "member_id": john, "balance": 425}).get_json()
        common = self.client.post("/api/savings", json={"name": "Lanuit - Chauvier", "account_type": "Compte courant", "member_id": None, "balance": 100}).get_json()
        self.client.put("/api/savings/operations", json={"ids": [common["id"], john_current["id"]], "default_id": john_current["id"]})

        recurring = self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Assurance", "category": "Assurances", "amount": 80, "day": 5,
        })
        self.assertEqual(recurring.status_code, 201)
        self.assertEqual(recurring.get_json()["account_id"], john_current["id"])
        self.assertEqual(recurring.get_json()["account_name"], "Fortis Cpt courant John")

        generated = self.client.post("/api/recurring/generate", json={"year": 2026, "month": 3})
        self.assertEqual(generated.status_code, 200)
        transaction = self.client.get("/api/transactions?year=2026&month=3").get_json()[0]
        self.assertEqual(transaction["account_id"], john_current["id"])

        # Modèle explicitement rattaché au compte commun.
        other = self.client.post("/api/recurring", json={
            "kind": "income", "label": "Loyer", "category": "Location", "amount": 700, "day": 10,
            "account_id": common["id"],
        })
        self.assertEqual(other.status_code, 201)
        self.assertEqual(other.get_json()["account_id"], common["id"])

        # Import Excel : les lignes importées reçoivent le compte proposé par défaut.
        data = {"file": (BytesIO(workbook_bytes()), "bilan.xlsx"), "sheet": "Bilan année 2026"}
        imported = self.client.post("/api/import/commit", data=data, content_type="multipart/form-data")
        self.assertEqual(imported.status_code, 200)
        rows = self.client.get("/api/transactions?year=2026").get_json()
        imported_rows = [item for item in rows if item["label"] in {"Salaire", "Énergie"}]
        self.assertEqual(len(imported_rows), 2)
        self.assertTrue(all(item["account_id"] == john_current["id"] for item in imported_rows))


    def test_property_finance_fields_loan_amounts_and_rental_charges(self):
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]
        apartment = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Appartement loué", "origin": "Achat", "property_type": "Appartement",
            "purchase_value": 200000, "current_value": 230000, "state": "Bon",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 750, "rent_charges": 85,
            "has_loan": True, "loan_start": "2020-01-01", "loan_end": "2040-01-01",
            "loan_amount": 180000, "loan_monthly": 950.5,
        })
        self.assertEqual(apartment.status_code, 201)
        house = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Maison louée", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 300000, "current_value": 320000, "state": "Bon",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 1200, "rent_charges": 50,
            "has_loan": False, "loan_amount": 1000, "loan_monthly": 500,
        })
        self.assertEqual(house.status_code, 201)
        stored = {item["name"]: item for item in self.client.get("/api/properties").get_json()}
        apt = stored["Appartement loué"]
        self.assertEqual((apt["rent_charges"], apt["loan_amount"], apt["loan_monthly"]), (85, 180000, 950.5))
        self.assertEqual((apt["rent_amount"], apt["occupancy"], apt["lease_type"]), (750, "En location", "Bail classique"))
        # Une maison en location n'a pas de charges de syndic : le montant est ignoré.
        home = stored["Maison louée"]
        self.assertIsNone(home["rent_charges"])
        self.assertEqual(home["rent_amount"], 1200)
        # Sans emprunt, les montants d'emprunt sont effacés.
        self.assertEqual((home["has_loan"], home["loan_amount"], home["loan_monthly"], home["loan_start"], home["loan_end"]),
                         (0, None, None, "", ""))

        apartment_id = apt["id"]
        # Mise à jour : charges modifiables.
        updated = self.client.put(f"/api/properties/{apartment_id}", json={
            "member_id": member_id, "name": "Appartement loué", "origin": "Achat", "property_type": "Appartement",
            "purchase_value": 200000, "current_value": 230000, "state": "Bon",
            "occupancy": "En location", "lease_type": "AIS (social)", "rent_amount": 720, "rent_charges": 60,
            "has_loan": True, "loan_start": "2020-01-01", "loan_end": "2040-01-01",
            "loan_amount": 180000, "loan_monthly": 925,
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual((updated.get_json()["rent_charges"], updated.get_json()["loan_monthly"]), (60, 925))

        # Un bien qui n'est plus loué ne conserve ni loyer ni charges locatives.
        occupied = self.client.put(f"/api/properties/{apartment_id}", json={
            "member_id": member_id, "name": "Appartement occupé", "origin": "Achat", "property_type": "Appartement",
            "purchase_value": 200000, "current_value": 230000, "state": "Bon",
            "occupancy": "Résidence principale", "rent_amount": 700, "rent_charges": 80,
            "has_loan": True, "loan_start": "2020-01-01", "loan_end": "2040-01-01",
        })
        self.assertEqual(occupied.status_code, 200)
        result = occupied.get_json()
        self.assertEqual((result["occupancy"], result["lease_type"], result["rent_amount"], result["rent_charges"]),
                         ("Résidence principale", "", None, None))
        # L'emprunt continue de couvrir un bien occupé par son propriétaire.
        self.assertEqual(result["has_loan"], 1)

        # Validations.
        base = {"member_id": member_id, "name": "Appartement test", "origin": "Achat", "property_type": "Appartement",
                "purchase_value": 100000, "current_value": 120000, "state": "Bon",
                "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 600}
        for extra in ({"rent_charges": -10}, {"rent_charges": "beaucoup"},
                      {"has_loan": True, "loan_start": "2020-01-01", "loan_end": "2040-01-01", "loan_monthly": -5},
                      {"has_loan": True, "loan_start": "2020-01-01", "loan_end": "2040-01-01", "loan_amount": -1}):
            with self.subTest(extra=extra):
                self.assertEqual(self.client.post("/api/properties", json={**base, **extra}).status_code, 400)


    def test_rental_management_tenants_history_indexation_and_deposit(self):
        today = budget_app.date.today()
        start_date = budget_app.date(today.year - 2, today.month, 1).isoformat()
        last_anniversary = budget_app.date(today.year, today.month, 1).isoformat()
        next_indexation = budget_app.date(today.year + 1, today.month, 1).isoformat()
        current_month = f"{today.year}-{today.month:02d}"
        overdue_month = f"{today.year - 1}-{today.month:02d}"

        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]

        def create_property(payload):
            response = self.client.post("/api/properties", json={
                "member_id": member_id, "origin": "Achat", "state": "Bon",
                "purchase_value": 200000, "current_value": 220000, **payload,
            })
            self.assertEqual(response.status_code, 201)
            return response.get_json()["id"]

        apartment_id = create_property({
            "name": "Appartement géré", "property_type": "Appartement",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 700,
        })
        ais_id = create_property({
            "name": "Appartement AIS", "property_type": "Appartement",
            "occupancy": "En location", "lease_type": "AIS (social)", "rent_amount": 500,
        })
        home_id = create_property({
            "name": "Maison occupée", "property_type": "Maison", "occupancy": "Résidence principale",
        })

        # Aucun locataire au départ.
        empty = self.client.get(f"/api/properties/{apartment_id}/tenancies").get_json()
        self.assertEqual(empty["current"], None)
        self.assertEqual(empty["history"], [])
        self.assertFalse(empty["property"]["is_ais"])

        payload = {
            "first_name": "Jean", "last_name": "Dupont", "birth_date": "1980-04-12", "marital_status": "Marié",
            "household": [
                {"first_name": "Claire", "last_name": "Dupont", "birth_date": "1982-07-03", "relationship": "Conjoint(e)"},
                {"first_name": "Léo", "last_name": "Dupont", "birth_date": "2015-01-20", "relationship": "Fils"},
            ],
            "start_date": start_date, "confidence": 4, "comment": "Locataire sérieux",
            "rent_base": 700, "index_base": 120, "index_current": 138, "index_month": current_month,
            "auto_index": True,
            "deposit_amount": 1400, "deposit_type": "Compte bloqué (banque)", "deposit_date": "2024-06-01",
        }
        saved = self.client.put(f"/api/properties/{apartment_id}/tenancy", json=payload)
        self.assertEqual(saved.status_code, 200)
        tenant = saved.get_json()
        self.assertEqual(tenant["full_name"], "Jean Dupont")
        self.assertEqual(tenant["confidence_label"], "Bonne")
        self.assertEqual(len(tenant["household"]), 2)
        self.assertEqual(tenant["household"][0]["relationship"], "Conjoint(e)")
        self.assertEqual(tenant["household"][1]["birth_date"], "2015-01-20")
        self.assertEqual(tenant["index_coefficient"], 1.15)
        self.assertEqual(tenant["indexed_rent"], 805)
        self.assertEqual(tenant["last_anniversary_date"], last_anniversary)
        self.assertEqual(tenant["next_indexation_date"], next_indexation)
        self.assertFalse(tenant["index_due"])
        self.assertEqual((tenant["deposit_amount"], tenant["deposit_type"], tenant["deposit_date"]),
                         (1400, "Compte bloqué (banque)", "2024-06-01"))

        # Indexation en retard : le dernier indice est antérieur à l’anniversaire.
        overdue = self.client.put(f"/api/properties/{apartment_id}/tenancy", json={**payload, "index_month": overdue_month})
        self.assertEqual(overdue.status_code, 200)
        self.assertTrue(overdue.get_json()["index_due"])

        # AIS (social) : la garantie locative n’est pas reprise.
        ais_tenant = self.client.put(f"/api/properties/{ais_id}/tenancy", json={
            "first_name": "Amina", "last_name": "Bodson", "start_date": start_date, "confidence": 5,
            "rent_base": 500, "deposit_amount": 1000, "deposit_type": "Compte bloqué (banque)",
            "deposit_date": "2025-01-01",
        })
        self.assertEqual(ais_tenant.status_code, 200)
        self.assertIsNone(ais_tenant.get_json()["deposit_amount"])
        self.assertEqual(ais_tenant.get_json()["deposit_type"], "")
        ais_info = self.client.get(f"/api/properties/{ais_id}/tenancies").get_json()
        self.assertTrue(ais_info["property"]["is_ais"])

        # La gestion locative est refusée pour un bien non loué.
        self.assertEqual(self.client.put(f"/api/properties/{home_id}/tenancy", json={
            "first_name": "A", "last_name": "B", "start_date": start_date,
        }).status_code, 400)

        # Les biens exposent le locataire actuel et le compteur d’historique.
        properties = {item["id"]: item for item in self.client.get("/api/properties").get_json()}
        self.assertEqual(properties[apartment_id]["current_tenant"]["full_name"], "Jean Dupont")
        self.assertEqual(properties[ais_id]["current_tenant"]["full_name"], "Amina Bodson")
        self.assertEqual(properties[apartment_id]["tenancy_history_count"], 0)

        # Sortie : le locataire rejoint l’historique avec la raison et l’explication.
        end_date = today.isoformat()
        exit_response = self.client.post(f"/api/properties/{apartment_id}/tenancy/exit", json={
            "end_date": end_date, "end_reason": "Départ volontaire",
            "end_comment": "Déménagement pour un nouveau travail.",
        })
        self.assertEqual(exit_response.status_code, 200)
        ended = exit_response.get_json()
        self.assertEqual((ended["status"], ended["end_date"], ended["end_reason"], ended["end_comment"]),
                         ("ended", end_date, "Départ volontaire", "Déménagement pour un nouveau travail."))
        after = self.client.get(f"/api/properties/{apartment_id}/tenancies").get_json()
        self.assertIsNone(after["current"])
        self.assertEqual(len(after["history"]), 1)
        history_item = after["history"][0]
        self.assertEqual(history_item["full_name"], "Jean Dupont")
        self.assertEqual((history_item["start_date"], history_item["end_date"]), (start_date, end_date))
        self.assertEqual((history_item["end_reason"], history_item["end_comment"]),
                         ("Départ volontaire", "Déménagement pour un nouveau travail."))

        # Un nouveau locataire peut être enregistré ; l’historique est conservé.
        new_tenant = self.client.put(f"/api/properties/{apartment_id}/tenancy", json={
            "first_name": "Nadia", "last_name": "Martin", "start_date": end_date, "confidence": 3,
        })
        self.assertEqual(new_tenant.status_code, 200)
        refreshed = self.client.get(f"/api/properties/{apartment_id}/tenancies").get_json()
        self.assertEqual(refreshed["current"]["full_name"], "Nadia Martin")
        self.assertEqual(len(refreshed["history"]), 1)
        # Le loyer de base est repris du bien s’il n’est pas précisé.
        self.assertEqual(refreshed["current"]["rent_base"], 700)
        listed = {item["id"]: item for item in self.client.get("/api/properties").get_json()}
        self.assertEqual(listed[apartment_id]["tenancy_history_count"], 1)

        # Validations.
        invalid_payloads = [
            {"last_name": "Sans prénom", "start_date": start_date},
            {"first_name": "Sans", "last_name": "Date"},
            {"first_name": "Mauvais", "last_name": "État", "start_date": start_date, "marital_status": "Inconnu"},
            {"first_name": "Mauvais", "last_name": "Indice", "start_date": start_date, "confidence": 9},
            {"first_name": "Mauvais", "last_name": "Mois", "start_date": start_date, "index_month": "2026-13"},
            {"first_name": "Mauvais", "last_name": "Garantie", "start_date": start_date, "deposit_amount": 500},
            {"first_name": "Mauvais", "last_name": "Ménage", "start_date": start_date, "household": "invalide"},
        ]
        for bad_payload in invalid_payloads:
            with self.subTest(bad=bad_payload):
                self.assertEqual(self.client.put(f"/api/properties/{apartment_id}/tenancy", json=bad_payload).status_code, 400)

        # Sortie impossible sans locataire actuel ou avec des données invalides.
        empty_rental_id = create_property({
            "name": "Studio vide", "property_type": "Appartement",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 450,
        })
        self.assertEqual(self.client.post(f"/api/properties/{empty_rental_id}/tenancy/exit",
                                          json={"end_date": end_date}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/properties/{apartment_id}/tenancy/exit",
                                          json={"end_date": "2000-01-01"}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/properties/{apartment_id}/tenancy/exit",
                                          json={"end_date": end_date, "end_reason": "Inconnue"}).status_code, 400)
        self.assertEqual(self.client.get("/api/properties/999999/tenancies").status_code, 404)


    def test_property_bedrooms_field_validation_and_persistence(self):
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]
        base = {
            "member_id": member_id, "name": "Maison familiale", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 250000, "current_value": 270000, "state": "Bon", "surface_m2": 180, "bedrooms": 4,
        }
        created = self.client.post("/api/properties", json=base)
        self.assertEqual(created.status_code, 201)
        property_id = created.get_json()["id"]
        stored = self.client.get("/api/properties").get_json()[0]
        self.assertEqual(stored["bedrooms"], 4)

        # Modifiable sur un appartement.
        updated = self.client.put(f"/api/properties/{property_id}", json={
            **base, "name": "Appartement famille", "property_type": "Appartement", "bedrooms": 2,
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["bedrooms"], 2)

        # Un terrain ne conserve pas de nombre de chambres.
        terrain = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Terrain", "origin": "Achat", "property_type": "Terrain",
            "purchase_value": 50000, "current_value": 55000, "state": "Bon", "bedrooms": 3,
        })
        self.assertEqual(terrain.status_code, 201)
        by_name = {item["name"]: item for item in self.client.get("/api/properties").get_json()}
        self.assertIsNone(by_name["Terrain"]["bedrooms"])

        for invalid in (0, 51, "beaucoup"):
            with self.subTest(bedrooms=invalid):
                response = self.client.post("/api/properties", json={**base, "name": "Invalide", "bedrooms": invalid})
                self.assertEqual(response.status_code, 400)

    def test_rental_manager_and_agency_history_kept(self):
        start_date = budget_app.date.today().isoformat()
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]
        apartment_id = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Appartement agence", "origin": "Achat", "property_type": "Appartement",
            "purchase_value": 180000, "current_value": 200000, "state": "Bon",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 800,
        }).get_json()["id"]

        agency_payload = {
            "first_name": "Jean", "last_name": "Dupont", "start_date": start_date,
            "manager_type": "Agence immobilière / expert",
            "agency_name": "Agence Immobilière du Centre", "agency_contact": "Madame Martin",
            "agency_phone": "081/12 34 56", "agency_email": "contact@agence.be",
            "agency_address": "Rue de Namur 1, 5310 Eghezée",
        }
        saved = self.client.put(f"/api/properties/{apartment_id}/tenancy", json=agency_payload)
        self.assertEqual(saved.status_code, 200)
        tenant = saved.get_json()
        self.assertEqual(tenant["manager_type"], "Agence immobilière / expert")
        self.assertEqual(tenant["agency_name"], "Agence Immobilière du Centre")
        self.assertEqual(tenant["agency_contact"], "Madame Martin")
        self.assertEqual(tenant["agency_phone"], "081/12 34 56")
        self.assertEqual(tenant["agency_email"], "contact@agence.be")
        self.assertEqual(tenant["agency_address"], "Rue de Namur 1, 5310 Eghezée")

        # Le mode de gestion et les coordonnées de l’agence sont conservés dans l’historique.
        ended = self.client.post(f"/api/properties/{apartment_id}/tenancy/exit", json={
            "end_date": start_date, "end_reason": "Fin de bail",
        })
        self.assertEqual(ended.status_code, 200)
        self.assertEqual(ended.get_json()["agency_name"], "Agence Immobilière du Centre")
        history = self.client.get(f"/api/properties/{apartment_id}/tenancies").get_json()["history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["manager_type"], "Agence immobilière / expert")
        self.assertEqual((history[0]["agency_name"], history[0]["agency_email"]),
                         ("Agence Immobilière du Centre", "contact@agence.be"))

        # Propriétaire : les champs d’agence sont ignorés.
        owner_tenant = self.client.put(f"/api/properties/{apartment_id}/tenancy", json={
            "first_name": "Nadia", "last_name": "Martin", "start_date": start_date,
            "manager_type": "Propriétaire", "agency_name": "Ne devrait pas rester",
            "agency_contact": "Personne", "agency_phone": "000", "agency_email": "x@y.be", "agency_address": "Rue",
        })
        self.assertEqual(owner_tenant.status_code, 200)
        owner_data = owner_tenant.get_json()
        self.assertEqual(owner_data["manager_type"], "Propriétaire")
        self.assertEqual((owner_data["agency_name"], owner_data["agency_contact"], owner_data["agency_phone"],
                          owner_data["agency_email"], owner_data["agency_address"]), ("", "", "", "", ""))
        # Sans précision, le gestionnaire par défaut est le propriétaire.
        self.assertEqual(history[0]["manager_type"], "Agence immobilière / expert")

        # Validations : agence sans nom, e-mail invalide, mode de gestion inconnu.
        invalid_payloads = [
            {"first_name": "A", "last_name": "B", "start_date": start_date,
             "manager_type": "Agence sociale"},
            {"first_name": "A", "last_name": "B", "start_date": start_date,
             "manager_type": "Agence sociale", "agency_name": "AIS", "agency_email": "pas-un-email"},
            {"first_name": "A", "last_name": "B", "start_date": start_date, "manager_type": "Syndic"},
        ]
        for bad in invalid_payloads:
            with self.subTest(bad=bad):
                self.assertEqual(self.client.put(f"/api/properties/{apartment_id}/tenancy", json=bad).status_code, 400)

    def test_settings_theme_and_email_configuration(self):
        default = self.client.get("/api/settings").get_json()
        self.assertEqual(default["theme"], "light")
        self.assertEqual(default["email"]["smtp_port"], 587)
        self.assertNotIn("password", default["email"])
        self.assertFalse(default["email"]["password_set"])
        providers = {item["key"]: item for item in default["email_providers"]}
        self.assertEqual(providers["gmail"]["server"], "smtp.gmail.com")
        self.assertEqual(providers["proximus"]["port"], 587)

        # Thème : enregistré et relu ; thème inconnu refusé.
        switched = self.client.put("/api/settings", json={"theme": "dark"})
        self.assertEqual(switched.status_code, 200)
        self.assertEqual(switched.get_json()["theme"], "dark")
        self.assertEqual(self.client.get("/api/settings").get_json()["theme"], "dark")
        self.assertEqual(self.client.put("/api/settings", json={"theme": "neon"}).status_code, 400)

        # E-mail : le mot de passe n’est jamais renvoyé en clair.
        saved = self.client.put("/api/settings", json={"email": {
            "provider": "gmail", "smtp_server": "smtp.gmail.com", "smtp_port": 587,
            "sender_name": "Famille John", "username": "john@gmail.com", "password": "mot-de-passe-secret",
        }})
        self.assertEqual(saved.status_code, 200)
        email = saved.get_json()["email"]
        self.assertEqual((email["provider"], email["smtp_server"], email["smtp_port"],
                          email["sender_name"], email["username"]),
                         ("gmail", "smtp.gmail.com", 587, "Famille John", "john@gmail.com"))
        self.assertTrue(email["password_set"])
        self.assertNotIn("mot-de-passe-secret", saved.get_data(as_text=True))
        self.assertNotIn("mot-de-passe-secret", self.client.get("/api/settings").get_data(as_text=True))
        with budget_app.connect_db() as db:
            stored = budget_app._get_setting(db, "email", {})
        self.assertEqual(stored["password"], "mot-de-passe-secret")

        # Mot de passe laissé vide : l’ancien est conservé.
        kept = self.client.put("/api/settings", json={"email": {
            "provider": "gmail", "smtp_server": "smtp.gmail.com", "smtp_port": 587,
            "sender_name": "Famille John", "username": "john@gmail.com", "password": "",
        }})
        self.assertEqual(kept.status_code, 200)
        self.assertTrue(kept.get_json()["email"]["password_set"])
        with budget_app.connect_db() as db:
            self.assertEqual(budget_app._get_setting(db, "email", {})["password"], "mot-de-passe-secret")

        # Validations e-mail.
        self.assertEqual(self.client.put("/api/settings", json={"email": {
            "provider": "gmail", "smtp_server": "smtp.gmail.com", "smtp_port": 0,
        }}).status_code, 400)
        self.assertEqual(self.client.put("/api/settings", json={"email": {
            "provider": "fournisseur-inconnu", "smtp_server": "smtp.test.be", "smtp_port": 587,
        }}).status_code, 400)
        self.assertEqual(self.client.put("/api/settings", json={"email": {
            "provider": "custom", "smtp_server": "smtp.test.be", "smtp_port": 587,
            "username": "pas-un-email",
        }}).status_code, 400)

        # Test d’envoi : succès simulé.
        with patch("app._smtp_send_test", return_value="john@gmail.com") as sender:
            success = self.client.post("/api/settings/email/test", json={"recipient": "john@gmail.com"})
        self.assertEqual(success.status_code, 200)
        self.assertTrue(success.get_json()["success"])
        self.assertIn("john@gmail.com", success.get_json()["message"])
        sender.assert_called_once()

        # Test d’envoi : erreur d’authentification clairement expliquée.
        auth_error = budget_app.smtplib.SMTPAuthenticationError(535, b"bad credentials")
        with patch("app._smtp_send_test", side_effect=auth_error):
            failure = self.client.post("/api/settings/email/test", json={})
        self.assertEqual(failure.status_code, 400)
        body = failure.get_json()
        self.assertFalse(body["success"])
        self.assertIn("authentification", body["error"].lower())
        self.assertIn("Gmail", body["conseil"])

        # Le chiffrement se déduit du port : 465 = SSL direct, 587 = STARTTLS.
        config_ssl = {"smtp_server": "smtp.gmail.com", "smtp_port": 465,
                      "username": "john@gmail.com", "password": "secret", "sender_name": "John"}
        with patch.object(budget_app.smtplib, "SMTP_SSL") as ssl_cls:
            ssl_cls.return_value.send_message.return_value = {}
            target = budget_app._smtp_send_test(config_ssl, "")
        self.assertEqual(target, "john@gmail.com")
        ssl_cls.assert_called_once()
        self.assertEqual(ssl_cls.call_args.args[:2], ("smtp.gmail.com", 465))
        ssl_conn = ssl_cls.return_value
        ssl_conn.starttls.assert_not_called()
        ssl_conn.login.assert_called_once_with("john@gmail.com", "secret")
        ssl_conn.send_message.assert_called_once()
        ssl_conn.quit.assert_called_once()

        config_tls = {**config_ssl, "smtp_port": 587}
        with patch.object(budget_app.smtplib, "SMTP") as smtp_cls:
            smtp_cls.return_value.send_message.return_value = {}
            budget_app._smtp_send_test(config_tls, "autre@example.be")
        smtp_cls.assert_called_once()
        self.assertEqual(smtp_cls.call_args.args[:2], ("smtp.gmail.com", 587))
        tls_conn = smtp_cls.return_value
        tls_conn.starttls.assert_called_once()
        tls_conn.login.assert_called_once_with("john@gmail.com", "secret")
        tls_conn.send_message.assert_called_once()
        sent_message = tls_conn.send_message.call_args.args[0]
        self.assertEqual(sent_message["To"], "autre@example.be")

        # Serveur manquant : erreur lisible.
        with patch.object(budget_app.smtplib, "SMTP") as smtp_cls:
            with self.assertRaises(ValueError):
                budget_app._smtp_send_test({"smtp_port": 587, "username": "john@gmail.com"}, "")
            smtp_cls.assert_not_called()


    def test_health_index_helper_owner_account_and_tenancy_payment_fields(self):
        import io as _io
        import zipfile as _zipfile

        sample = (
            "NM_YR|NM_MTH|MS_CPI_IDX|MS_CPI_INFL|MS_WT_CPI|MS_HLTH_IDX|_FREQ_|NM_BASE_YR\n"
            "2026|10|143.13|.|1000|142.90|.|2013\n"
            "2026|9|142.80|.|1000|142.10|.|2013\n"
            "2026|11|144.00|.|1000|143.70|.|2013\n"
            "2026|11|105.79|.|1000|105.41|.|2025\n"
            "2026|10|105.60|.|1000|105.20|.|2025\n"
        )
        buffer = _io.BytesIO()
        with _zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("CPI All base years.txt", sample)
        parsed = budget_app._parse_health_index_zip(buffer.getvalue())
        self.assertEqual(parsed["bases"], [2013, 2025])
        self.assertEqual(parsed["series"]["2013"], {"year": 2026, "month": 11, "value": 143.7})
        self.assertEqual(parsed["series"]["2025"]["value"], 105.41)

        with patch("app._load_health_index_data", return_value=parsed):
            latest = self.client.get("/api/health-index/latest")
            self.assertEqual(latest.status_code, 200)
            body = latest.get_json()
            self.assertEqual((body["base_year"], body["year"], body["month"], body["value"], body["month_iso"]),
                             (2013, 2026, 11, 143.7, "2026-11"))
            self.assertEqual(body["month_label"], "novembre 2026")
            other = self.client.get("/api/health-index/latest?base=2025").get_json()
            self.assertEqual(other["value"], 105.41)
            self.assertEqual(self.client.get("/api/health-index/latest?base=1999").status_code, 400)
        with patch("app._load_health_index_data", side_effect=RuntimeError("Statbel indisponible")):
            self.assertEqual(self.client.get("/api/health-index/latest").status_code, 503)

        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]
        created = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Appartement compte", "origin": "Achat", "property_type": "Appartement",
            "purchase_value": 180000, "current_value": 200000, "state": "Bon",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 750,
            "rent_account": "BE68 5390 0754 7034",
        })
        self.assertEqual(created.status_code, 201)
        property_id = created.get_json()["id"]
        stored = next(item for item in self.client.get("/api/properties").get_json() if item["id"] == property_id)
        self.assertEqual(stored["rent_account"], "BE68 5390 0754 7034")

        # Un bien qui n'est plus loué ne conserve pas de compte de propriétaire.
        occupied = self.client.put(f"/api/properties/{property_id}", json={
            "member_id": member_id, "name": "Appartement occupé", "origin": "Achat", "property_type": "Appartement",
            "purchase_value": 180000, "current_value": 200000, "state": "Bon",
            "occupancy": "Résidence principale", "rent_account": "BE68 5390 0754 7034",
        })
        self.assertEqual(occupied.status_code, 200)
        self.assertEqual(occupied.get_json()["rent_account"], "")

        self.client.put(f"/api/properties/{property_id}", json={
            "member_id": member_id, "name": "Appartement compte", "origin": "Achat", "property_type": "Appartement",
            "purchase_value": 180000, "current_value": 200000, "state": "Bon",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 750,
            "rent_account": "BE68 5390 0754 7034",
        })
        start_date = budget_app.date.today().isoformat()
        tenancy = self.client.put(f"/api/properties/{property_id}/tenancy", json={
            "first_name": "Jean", "last_name": "Dupont", "start_date": start_date,
            "rent_base": 750, "auto_index": False, "rent_due_day": 5,
            "tenant_email": "jean.dupont@example.be", "tenant_phone": "0470/12 34 56",
        })
        self.assertEqual(tenancy.status_code, 200)
        tenant = tenancy.get_json()
        self.assertEqual(tenant["rent_due_day"], 5)
        self.assertEqual(tenant["tenant_email"], "jean.dupont@example.be")
        self.assertEqual(tenant["tenant_phone"], "0470/12 34 56")
        self.assertEqual(tenant["effective_rent"], 750)

        # Jour d'échéance par défaut et validations.
        other_property = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Studio", "origin": "Achat", "property_type": "Appartement",
            "purchase_value": 100000, "current_value": 110000, "state": "Bon",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 450,
        }).get_json()["id"]
        default_tenant = self.client.put(f"/api/properties/{other_property}/tenancy", json={
            "first_name": "Nadia", "last_name": "Martin", "start_date": start_date,
        }).get_json()
        self.assertEqual(default_tenant["rent_due_day"], 1)
        for bad in (0, 32, "abc"):
            with self.subTest(due_day=bad):
                self.assertEqual(self.client.put(f"/api/properties/{other_property}/tenancy", json={
                    "first_name": "Nadia", "last_name": "Martin", "start_date": start_date, "rent_due_day": bad,
                }).status_code, 400)
        self.assertEqual(self.client.put(f"/api/properties/{other_property}/tenancy", json={
            "first_name": "Nadia", "last_name": "Martin", "start_date": start_date, "tenant_email": "pas-un-email",
        }).status_code, 400)

    def test_rental_tracking_payments_alerts_and_letters(self):
        today = budget_app.date.today()

        def month_shift(months):
            total = today.year * 12 + (today.month - 1) + months
            return total // 12, total % 12 + 1

        def period_of(months):
            year, month = month_shift(months)
            return f"{year}-{month:02d}"

        start_year, start_month = month_shift(-4)
        start_date = budget_app.date(start_year, start_month, 1).isoformat()
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]

        def create_rental(name, rent=700, **extra):
            response = self.client.post("/api/properties", json={
                "member_id": member_id, "name": name, "origin": "Achat", "property_type": "Appartement",
                "purchase_value": 180000, "current_value": 200000, "state": "Bon",
                "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": rent, **extra,
            })
            self.assertEqual(response.status_code, 201)
            return response.get_json()["id"]

        property_id = create_rental("Appartement suivi", rent_account="BE00 1234 5678 9012")
        tenancy = self.client.put(f"/api/properties/{property_id}/tenancy", json={
            "first_name": "Jean", "last_name": "Dupont", "start_date": start_date,
            "rent_base": 700, "auto_index": False, "rent_due_day": 5,
            "tenant_email": "jean.dupont@example.be", "tenant_phone": "0470/12 34 56",
        })
        self.assertEqual(tenancy.status_code, 200)

        # Alertes : chaque mois échu sans paiement enregistré est signalé (jamais créé automatiquement).
        rentals = self.client.get("/api/rentals").get_json()
        self.assertEqual(len(rentals), 1)
        rental = rentals[0]
        self.assertEqual(rental["rent_account"], "BE00 1234 5678 9012")
        self.assertEqual(rental["current_tenant"]["full_name"], "Jean Dupont")
        self.assertEqual((rental["effective_rent"], rental["due_day"]), (700, 5))
        self.assertEqual(len(rental["periods"]), 5)
        expected_late = sum(
            1 for item in rental["periods"]
            if item["due_date"] and budget_app._rent_reminder_late_from(item["due_date"]) <= today.isoformat()
        )
        self.assertGreaterEqual(expected_late, 4)
        self.assertEqual(rental["arrears_months"], expected_late)
        self.assertEqual(rental["unpaid_total"], round(expected_late * 700, 2))
        self.assertTrue(rental["formal_notice_allowed"])
        self.assertTrue(rental["reminder_allowed"])
        self.assertEqual(rental["alert"]["level"], "formal")
        self.assertEqual(rental["oldest_unpaid_period"], period_of(-4))
        self.assertRegex(rental["next_due_date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(rental["payments"], [])

        # Enregistrement d'un paiement complet (action de l'utilisateur).
        previous_period = period_of(-1)
        created = self.client.post(f"/api/properties/{property_id}/rent-payments", json={
            "period": previous_period, "amount": 700, "paid_date": today.isoformat(),
            "method": "Virement", "note": "Virement reçu",
        })
        self.assertEqual(created.status_code, 201)
        payment = created.get_json()
        self.assertEqual(payment["due_date"], budget_app._due_date_for_period(previous_period, 5))
        self.assertEqual((payment["amount"], payment["method"], payment["note"]), (700, "Virement", "Virement reçu"))
        rental = self.client.get(f"/api/properties/{property_id}/rent-payments").get_json()
        entry = {item["period"]: item for item in rental["periods"]}[previous_period]
        self.assertEqual((entry["status"], entry["amount"], entry["remaining"]), ("paid", 700, 0))
        self.assertEqual(rental["arrears_months"], expected_late - 1)

        # Paiement partiel : le mois reste signalé, avec le reste à payer.
        partial_period = period_of(-2)
        partial = self.client.post(f"/api/properties/{property_id}/rent-payments", json={
            "period": partial_period, "amount": 300, "paid_date": today.isoformat(), "method": "Comptant",
        })
        self.assertEqual(partial.status_code, 201)
        rental = self.client.get("/api/rentals").get_json()[0]
        entry = {item["period"]: item for item in rental["periods"]}[partial_period]
        self.assertEqual((entry["status"], entry["amount"], entry["remaining"]), ("partial", 300, 400))
        self.assertEqual(rental["arrears_months"], expected_late - 1)
        # Un mois complet soldé, un mois partiel (reste 400 €) et les autres mois échus à 700 €.
        self.assertEqual(rental["unpaid_total"], round((expected_late - 2) * 700 + 400, 2))

        # « Compléter » (add) : le montant saisi s’ajoute au paiement partiel existant.
        completed = self.client.post(f"/api/properties/{property_id}/rent-payments", json={
            "period": partial_period, "amount": 400, "paid_date": today.isoformat(), "method": "Virement", "add": True,
        })
        self.assertEqual(completed.status_code, 200)
        self.assertEqual(completed.get_json()["amount"], 700)
        self.assertEqual(completed.get_json()["id"], partial.get_json()["id"])
        rental = self.client.get("/api/rentals").get_json()[0]
        entry = {item["period"]: item for item in rental["periods"]}[partial_period]
        self.assertEqual((entry["status"], entry["remaining"]), ("paid", 0))
        self.assertEqual(rental["arrears_months"], expected_late - 2)
        self.assertEqual(len(rental["payments"]), 2)

        # Modification puis suppression d'un paiement.
        updated = self.client.put(f"/api/rent-payments/{payment['id']}", json={
            "amount": 500, "paid_date": today.isoformat(), "method": "Virement", "note": "Acompte",
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual((updated.get_json()["amount"], updated.get_json()["note"]), (500, "Acompte"))
        self.assertEqual(self.client.delete(f"/api/rent-payments/{payment['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/rent-payments/{payment['id']}").status_code, 404)
        self.assertEqual(self.client.put("/api/rent-payments/999999", json={"amount": 100}).status_code, 404)
        rental = self.client.get("/api/rentals").get_json()[0]
        entry = {item["period"]: item for item in rental["periods"]}[previous_period]
        self.assertEqual((entry["status"], entry["paid"]), ("unpaid", False))

        # Validations des paiements.
        future_year, future_month = month_shift(1)
        old_year, old_month = month_shift(-6)
        invalid_payments = [
            {"period": "2026-13", "amount": 700},
            {"period": f"{old_year}-{old_month:02d}", "amount": 700},
            {"period": f"{future_year}-{future_month:02d}", "amount": 700},
            {"period": previous_period, "amount": -5},
            {"period": previous_period, "amount": 700, "method": "Bitcoin"},
            {"period": previous_period, "amount": 700, "paid_date": "2026-99-99"},
        ]
        for bad in invalid_payments:
            with self.subTest(bad=bad):
                self.assertEqual(self.client.post(f"/api/properties/{property_id}/rent-payments", json=bad).status_code, 400)

        # Loyer indexé : le montant attendu suit l'indexation automatique.
        indexed_id = create_rental("Appartement indexé", rent=700)
        self.client.put(f"/api/properties/{indexed_id}/tenancy", json={
            "first_name": "Claire", "last_name": "Martin", "start_date": start_date,
            "rent_base": 700, "auto_index": True, "index_base": 120, "index_current": 138, "rent_due_day": 15,
        })
        indexed = next(item for item in self.client.get("/api/rentals").get_json() if item["id"] == indexed_id)
        self.assertEqual(indexed["effective_rent"], 805)
        self.assertTrue(all(item["expected"] == 805 for item in indexed["periods"]))
        indexed_payment = self.client.post(f"/api/properties/{indexed_id}/rent-payments", json={
            "period": previous_period, "amount": 805, "paid_date": today.isoformat(), "method": "Virement",
        })
        self.assertEqual(indexed_payment.status_code, 201)
        self.assertEqual(indexed_payment.get_json()["expected_amount"], 805)

        # Bien non loué / sans locataire : pas de suivi possible.
        non_rental_id = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Maison occupée", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 300000, "current_value": 320000, "state": "Bon", "occupancy": "Résidence principale",
        }).get_json()["id"]
        self.assertEqual(self.client.post(f"/api/properties/{non_rental_id}/rent-payments", json={
            "period": previous_period, "amount": 500,
        }).status_code, 400)
        empty_rental_id = create_rental("Studio vide", rent=450)
        empty_summary = self.client.get(f"/api/properties/{empty_rental_id}/rent-payments").get_json()
        self.assertIsNone(empty_summary["current_tenant"])
        self.assertEqual(empty_summary["periods"], [])
        self.assertIsNone(empty_summary["alert"])
        self.assertEqual(self.client.post(f"/api/properties/{empty_rental_id}/rent-payments", json={
            "period": previous_period, "amount": 450,
        }).status_code, 400)
        self.assertEqual(self.client.get("/api/properties/999999/rent-payments").status_code, 404)

        # ---- Courriers ----
        relance = self.client.get(f"/api/properties/{property_id}/letter?type=relance")
        self.assertEqual(relance.status_code, 200)
        relance_data = relance.get_json()
        self.assertIn("relance", relance_data["title"].lower())
        self.assertIn("Rappel de paiement", relance_data["subject"])
        self.assertIn("Jean Dupont", relance_data["body"])
        self.assertIn("Appartement suivi", relance_data["body"])
        self.assertIn("BE00 1234 5678 9012", relance_data["body"])
        self.assertIn("Total restant dû", relance_data["body"])
        self.assertEqual(relance_data["meta"]["tenant_email"], "jean.dupont@example.be")
        self.assertGreaterEqual(relance_data["meta"]["unpaid_months"], 3)

        formal = self.client.get(f"/api/properties/{property_id}/letter?type=mise_en_demeure")
        self.assertEqual(formal.status_code, 200)
        formal_data = formal.get_json()
        self.assertIn("mise en demeure", formal_data["subject"].lower())
        self.assertIn("juge de paix", formal_data["body"])
        self.assertIn("plus de deux mois", formal_data["body"])
        self.assertIn("Jean Dupont", formal_data["body"])
        self.assertGreaterEqual(formal_data["meta"]["unpaid_months"], 3)

        # Deux mois de retard au plus : relance autorisée, mise en demeure refusée.
        two_year, two_month = month_shift(-1)
        two_id = create_rental("Appartement deux mois", rent=500)
        self.client.put(f"/api/properties/{two_id}/tenancy", json={
            "first_name": "Hugo", "last_name": "Petit", "start_date": budget_app.date(two_year, two_month, 1).isoformat(),
            "rent_base": 500, "auto_index": False, "rent_due_day": 31,
        })
        two_summary = self.client.get(f"/api/properties/{two_id}/rent-payments").get_json()
        self.assertLessEqual(two_summary["arrears_months"], 2)
        self.assertTrue(two_summary["reminder_allowed"])
        self.assertFalse(two_summary["formal_notice_allowed"])
        self.assertEqual(self.client.get(f"/api/properties/{two_id}/letter?type=relance").status_code, 200)
        self.assertEqual(self.client.get(f"/api/properties/{two_id}/letter?type=mise_en_demeure").status_code, 400)

        # Sans aucun retard (mois courant soldé), aucune relance n'est préparée.
        paid_id = create_rental("Studio payé", rent=450)
        self.client.put(f"/api/properties/{paid_id}/tenancy", json={
            "first_name": "Ines", "last_name": "Leroy", "start_date": today.replace(day=1).isoformat(),
            "rent_base": 450, "auto_index": False, "rent_due_day": 31,
        })
        paid_summary = self.client.get(f"/api/properties/{paid_id}/rent-payments").get_json()
        current_period = f"{today.year}-{today.month:02d}"
        self.client.post(f"/api/properties/{paid_id}/rent-payments", json={
            "period": current_period, "amount": 450, "paid_date": today.isoformat(), "method": "Virement",
        })
        paid_summary = self.client.get(f"/api/properties/{paid_id}/rent-payments").get_json()
        self.assertEqual(paid_summary["arrears_months"], 0)
        self.assertIsNone(paid_summary["alert"])
        self.assertFalse(paid_summary["reminder_allowed"])
        self.assertEqual(self.client.get(f"/api/properties/{paid_id}/letter?type=relance").status_code, 400)
        self.assertEqual(self.client.get(f"/api/properties/{paid_id}/letter?type=mise_en_demeure").status_code, 400)

        # Courrier de renon (congé pour vente ou travaux).
        renon = self.client.get(f"/api/properties/{property_id}/letter?type=renon&reason=vente")
        self.assertEqual(renon.status_code, 200)
        renon_data = renon.get_json()
        self.assertIn("congé", renon_data["title"].lower())
        self.assertIn("congé", renon_data["subject"].lower())
        self.assertIn("vente", renon_data["body"].lower())
        self.assertEqual(renon_data["meta"]["reason"], "vente")
        self.assertGreater(renon_data["meta"]["notice_end"], today.isoformat())
        notice_end = budget_app.date.fromordinal(today.toordinal() + 120).isoformat()
        travaux = self.client.get(
            f"/api/properties/{property_id}/letter?type=renon&reason=travaux&notice_end={notice_end}"
            "&details=Réfection%20de%20la%20toiture"
        )
        self.assertEqual(travaux.status_code, 200)
        travaux_data = travaux.get_json()
        self.assertEqual(travaux_data["meta"]["notice_end"], notice_end)
        self.assertEqual(travaux_data["meta"]["reason"], "travaux")
        self.assertIn("Réfection de la toiture", travaux_data["body"])
        self.assertIn("travaux", travaux_data["body"].lower())
        self.assertEqual(self.client.get(f"/api/properties/{property_id}/letter?type=renon&reason=inconnu").status_code, 400)
        self.assertEqual(self.client.get(f"/api/properties/{property_id}/letter?type=renon&notice_end=2000-01-01").status_code, 400)
        self.assertEqual(self.client.get(f"/api/properties/{property_id}/letter?type=inconnu").status_code, 400)
        self.assertEqual(self.client.get("/api/properties/999999/letter?type=relance").status_code, 404)

        # Envoi par e-mail via la configuration SMTP des paramètres.
        self.client.put("/api/settings", json={"email": {
            "provider": "custom", "smtp_server": "smtp.example.be", "smtp_port": 587,
            "sender_name": "Famille", "username": "famille@example.be", "password": "secret",
        }})
        with patch("app._smtp_send_email", return_value="jean.dupont@example.be") as sender:
            sent = self.client.post(f"/api/properties/{property_id}/letter/send", json={"type": "relance"})
        self.assertEqual(sent.status_code, 200)
        self.assertTrue(sent.get_json()["success"])
        self.assertIn("jean.dupont@example.be", sent.get_json()["message"])
        sender.assert_called_once()
        call_args = sender.call_args.args
        self.assertEqual(call_args[1], "jean.dupont@example.be")
        self.assertIn("Rappel", call_args[2])
        self.assertIn("Jean Dupont", call_args[3])

        # Envoi d'un courrier de renon par e-mail.
        with patch("app._smtp_send_email", return_value="jean.dupont@example.be") as sender:
            sent_renon = self.client.post(f"/api/properties/{property_id}/letter/send", json={
                "type": "renon", "reason": "vente", "notice_end": notice_end,
            })
        self.assertEqual(sent_renon.status_code, 200)
        self.assertIn("Congé", sender.call_args.args[2])

        # Locataire sans adresse e-mail : envoi refusé avec un message explicite.
        self.client.put(f"/api/properties/{empty_rental_id}/tenancy", json={
            "first_name": "Sans", "last_name": "Email", "start_date": start_date, "rent_base": 450,
        })
        no_email = self.client.post(f"/api/properties/{empty_rental_id}/letter/send", json={"type": "relance"})
        self.assertEqual(no_email.status_code, 400)
        self.assertIn("adresse e-mail", no_email.get_json()["error"])

        # Configuration SMTP incomplète : erreur claire.
        with patch("app._smtp_send_email", side_effect=ValueError("Renseignez le serveur SMTP (ex. smtp.gmail.com).")):
            failed = self.client.post(f"/api/properties/{property_id}/letter/send", json={"type": "relance"})
        self.assertEqual(failed.status_code, 400)
        self.assertIn("serveur SMTP", failed.get_json()["error"])


    def test_rent_payable_auto_and_landlord_adjustment(self):
        today = budget_app.date.today()
        start_date = budget_app.date(today.year - 1, today.month, 1).isoformat()
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]

        def create_rental(name, rent=700):
            response = self.client.post("/api/properties", json={
                "member_id": member_id, "name": name, "origin": "Achat", "property_type": "Appartement",
                "purchase_value": 180000, "current_value": 200000, "state": "Bon",
                "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": rent,
            })
            self.assertEqual(response.status_code, 201)
            return response.get_json()["id"]

        property_id = create_rental("Appartement loyer ajustable")
        base_payload = {
            "first_name": "Jean", "last_name": "Dupont", "start_date": start_date,
            "rent_base": 700, "auto_index": True, "index_base": 120, "index_current": 138,
            "rent_due_day": 5,
        }
        saved = self.client.put(f"/api/properties/{property_id}/tenancy", json=base_payload)
        self.assertEqual(saved.status_code, 200)
        tenant = saved.get_json()
        # Sans ajustement, le loyer à payer est le loyer indexé (700 × 1,15 = 805).
        self.assertEqual(tenant["indexed_rent"], 805)
        self.assertEqual((tenant["rent_payable_auto"], tenant["rent_payable"], tenant["effective_rent"]),
                         (805, 805, 805))
        self.assertFalse(tenant["rent_payable_adjusted"])
        self.assertIsNone(tenant["rent_payable_override"])
        self.assertEqual(tenant["rent_payable_delta"], 0)

        # Geste du propriétaire : loyer à payer ramené à 750, le calcul indexé reste 805.
        adjusted = self.client.put(f"/api/properties/{property_id}/tenancy", json={**base_payload, "rent_payable": 750})
        self.assertEqual(adjusted.status_code, 200)
        data = adjusted.get_json()
        self.assertEqual(data["indexed_rent"], 805)
        self.assertEqual((data["rent_payable"], data["effective_rent"]), (750, 750))
        self.assertTrue(data["rent_payable_adjusted"])
        self.assertEqual(data["rent_payable_override"], 750)
        self.assertEqual(data["rent_payable_delta"], -55)

        # Le suivi des loyers attend le loyer ajusté, pas le loyer indexé.
        rental = next(item for item in self.client.get("/api/rentals").get_json() if item["id"] == property_id)
        self.assertEqual(rental["effective_rent"], 750)
        self.assertEqual(rental["current_tenant"]["rent_payable_adjusted"], True)
        self.assertTrue(all(entry["expected"] == 750 for entry in rental["periods"]))
        period = rental["periods"][-1]["period"]
        payment = self.client.post(f"/api/properties/{property_id}/rent-payments", json={
            "period": period, "amount": 750, "paid_date": today.isoformat(), "method": "Virement",
        })
        self.assertEqual(payment.status_code, 201)
        self.assertEqual(payment.get_json()["expected_amount"], 750)

        # Le loyer à payer suit l’indexation tant qu’il n’est pas ajusté.
        indexed_again = self.client.put(f"/api/properties/{property_id}/tenancy", json={
            **base_payload, "index_current": 144, "rent_payable": None,
        })
        self.assertEqual(indexed_again.status_code, 200)
        data = indexed_again.get_json()
        self.assertEqual(data["indexed_rent"], 840)
        self.assertEqual(data["rent_payable"], 840)
        self.assertFalse(data["rent_payable_adjusted"])

        # Un montant égal au loyer calculé n’est pas un ajustement.
        equal = self.client.put(f"/api/properties/{property_id}/tenancy", json={**base_payload, "index_current": 144, "rent_payable": 840})
        self.assertEqual(equal.status_code, 200)
        self.assertFalse(equal.get_json()["rent_payable_adjusted"])
        self.assertIsNone(equal.get_json()["rent_payable_override"])

        # Majoration possible aussi (au-dessus du loyer calculé).
        above = self.client.put(f"/api/properties/{property_id}/tenancy", json={**base_payload, "index_current": 144, "rent_payable": 900})
        self.assertEqual(above.status_code, 200)
        self.assertEqual((above.get_json()["rent_payable"], above.get_json()["rent_payable_delta"]), (900, 60))

        # Sans indexation automatique, le loyer calculé est le loyer de base ; l’ajustement reste possible.
        no_index = self.client.put(f"/api/properties/{property_id}/tenancy", json={
            **base_payload, "auto_index": False, "rent_payable": 650,
        })
        self.assertEqual(no_index.status_code, 200)
        data = no_index.get_json()
        self.assertEqual((data["rent_payable_auto"], data["rent_payable"], data["rent_payable_adjusted"]),
                         (700, 650, True))

        # Validations : un loyer à payer nul, négatif ou non numérique est refusé.
        for invalid in (0, -10, "beaucoup"):
            with self.subTest(rent_payable=invalid):
                response = self.client.put(f"/api/properties/{property_id}/tenancy", json={
                    **base_payload, "rent_payable": invalid,
                })
                self.assertEqual(response.status_code, 400)


    def test_rent_year_archive_tile_unpaid_months_and_unarchive(self):
        today = budget_app.date.today()
        year = today.year
        start_date = budget_app.date(year, 1, 1).isoformat()
        # Nombre de mois suivis dans l'année en cours : de janvier au mois courant.
        months = today.month
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]

        def create_rental(name, rent=700):
            response = self.client.post("/api/properties", json={
                "member_id": member_id, "name": name, "origin": "Achat", "property_type": "Appartement",
                "purchase_value": 180000, "current_value": 200000, "state": "Bon",
                "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": rent,
            })
            self.assertEqual(response.status_code, 201)
            return response.get_json()["id"]

        property_id = create_rental("Appartement archivage")
        saved = self.client.put(f"/api/properties/{property_id}/tenancy", json={
            "first_name": "Jean", "last_name": "Dupont", "start_date": start_date,
            "rent_base": 700, "auto_index": False, "rent_due_day": 1,
        })
        self.assertEqual(saved.status_code, 200)
        summary = self.client.get(f"/api/properties/{property_id}/rent-payments").get_json()
        self.assertEqual(len(summary["periods"]), months)
        self.assertEqual(summary["archivable_years"], [year])
        self.assertEqual(summary["archives"], [])

        # Premier mois : paiement partiel (300 sur 700). Dernier mois (si distinct) : paiement complet.
        first_period = f"{year}-01"
        partial = self.client.post(f"/api/properties/{property_id}/rent-payments", json={
            "period": first_period, "amount": 300, "paid_date": today.isoformat(), "method": "Virement",
        })
        self.assertEqual(partial.status_code, 201)
        if months >= 2:
            last_period = f"{year}-{months:02d}"
            full = self.client.post(f"/api/properties/{property_id}/rent-payments", json={
                "period": last_period, "amount": 700, "paid_date": today.isoformat(), "method": "Virement",
            })
            self.assertEqual(full.status_code, 201)

        expected_paid_months = 1 if months >= 2 else 0
        expected_total_paid = 1000.0 if months >= 2 else 300.0
        expected_unpaid_count = 1 if months == 1 else months - 1
        # Premier mois partiel (reste 400) + mois intermédiaires non payés (sauf le dernier, soldé).
        expected_unpaid_total = 400.0 if months == 1 else round(400 + (months - 2) * 700, 2)

        # Archivage refusé pour une année future ou sans loyers suivis.
        future = self.client.post(f"/api/properties/{property_id}/rent-archives", json={"year": year + 1})
        self.assertEqual(future.status_code, 400)
        empty_year = self.client.post(f"/api/properties/{property_id}/rent-archives", json={"year": year - 5})
        self.assertEqual(empty_year.status_code, 400)
        self.assertEqual(self.client.post(f"/api/properties/{property_id}/rent-archives", json={"year": "abc"}).status_code, 400)
        self.assertEqual(self.client.post("/api/properties/999999/rent-archives", json={"year": year}).status_code, 404)

        # Archivage de l'année complète après vérification.
        archived = self.client.post(f"/api/properties/{property_id}/rent-archives", json={"year": year})
        self.assertEqual(archived.status_code, 201)
        archive = archived.get_json()
        self.assertEqual(archive["year"], year)
        self.assertEqual(archive["tenant_name"], "Jean Dupont")
        self.assertEqual((archive["months_count"], archive["paid_months"]), (months, expected_paid_months))
        self.assertEqual(archive["total_paid"], expected_total_paid)
        self.assertEqual(archive["total_expected"], round(months * 700, 2))
        self.assertEqual((len(archive["unpaid_months"]), archive["unpaid_total"]),
                         (expected_unpaid_count, expected_unpaid_total))
        first_unpaid = archive["unpaid_months"][0]
        self.assertEqual(first_unpaid["period"], first_period)
        self.assertEqual((first_unpaid["status"], first_unpaid["amount"], first_unpaid["remaining"]),
                         ("partial", 300.0, 400.0))
        if months >= 2:
            # Le dernier mois payé n'est pas repris dans les impayés.
            periods_unpaid = [item["period"] for item in archive["unpaid_months"]]
            self.assertNotIn(f"{year}-{months:02d}", periods_unpaid)
            self.assertIn(f"{year}-02", periods_unpaid)
        self.assertIn("archived_at", archive)

        # Une seule archive par année.
        duplicate = self.client.post(f"/api/properties/{property_id}/rent-archives", json={"year": year})
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("déjà archivée", duplicate.get_json()["error"])

        # La synthèse expose l'archive et ne propose plus l'année ; les périodes restent disponibles pour le calcul.
        rental = self.client.get("/api/rentals").get_json()[0]
        self.assertEqual(len(rental["archives"]), 1)
        self.assertEqual(rental["archived_years"], [year])
        self.assertEqual(rental["archivable_years"], [])
        self.assertEqual(rental["archives"][0]["total_paid"], expected_total_paid)
        self.assertEqual(rental["archives"][0]["unpaid_months"], archive["unpaid_months"])
        self.assertEqual(len(rental["periods"]), months)

        # Le détail par bien contient aussi les archives.
        detail = self.client.get(f"/api/properties/{property_id}/rent-payments").get_json()
        self.assertEqual(len(detail["archives"]), 1)
        self.assertEqual(detail["archivable_years"], [])

        # Archivage impossible sans locataire actuel.
        empty_rental_id = create_rental("Studio vide", rent=450)
        no_tenant = self.client.post(f"/api/properties/{empty_rental_id}/rent-archives", json={"year": year})
        self.assertEqual(no_tenant.status_code, 400)
        self.assertIn("locataire", no_tenant.get_json()["error"])

        # Bien non loué refusé.
        non_rental_id = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Maison occupée", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 300000, "current_value": 320000, "state": "Bon", "occupancy": "Résidence principale",
        }).get_json()["id"]
        self.assertEqual(self.client.post(f"/api/properties/{non_rental_id}/rent-archives", json={"year": year}).status_code, 400)

        # L'archive reste visible même après la sortie du locataire.
        exit_response = self.client.post(f"/api/properties/{property_id}/tenancy/exit", json={
            "end_date": today.isoformat(), "end_reason": "Fin de bail",
        })
        self.assertEqual(exit_response.status_code, 200)
        after_exit = self.client.get("/api/rentals").get_json()[0]
        self.assertEqual(len(after_exit["archives"]), 1)
        self.assertEqual(after_exit["archivable_years"], [])
        self.assertIsNone(after_exit["current_tenant"])

        # Désarchivage : la tuile disparaît, l'année redevient archivale (aucun locataire → tableau vide).
        removed = self.client.delete(f"/api/properties/{property_id}/rent-archives/{year}")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(self.client.delete(f"/api/properties/{property_id}/rent-archives/{year}").status_code, 404)
        restored = self.client.get(f"/api/properties/{property_id}/rent-payments").get_json()
        self.assertEqual(restored["archives"], [])
        self.assertEqual(restored["archived_years"], [])


    def test_rental_letter_templates_are_editable_and_used_for_send(self):
        today = budget_app.date.today()

        def month_shift(months):
            total = today.year * 12 + (today.month - 1) + months
            return total // 12, total % 12 + 1

        start_year, start_month = month_shift(-4)
        start_date = budget_app.date(start_year, start_month, 1).isoformat()
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]

        property_id = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Appartement modèle", "origin": "Achat", "property_type": "Appartement",
            "purchase_value": 180000, "current_value": 200000, "state": "Bon",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 700,
        }).get_json()["id"]
        tenancy = self.client.put(f"/api/properties/{property_id}/tenancy", json={
            "first_name": "Jean", "last_name": "Dupont", "start_date": start_date,
            "rent_base": 700, "auto_index": False, "rent_due_day": 5,
            "tenant_email": "jean.dupont@example.be",
        })
        self.assertEqual(tenancy.status_code, 200)

        # Les paramètres exposent les modèles par défaut, leurs variables et les courriers disponibles.
        settings = self.client.get("/api/settings").get_json()
        self.assertEqual(set(settings["rental_letters"].keys()),
                         {"relance", "mise_en_demeure", "renon_vente", "renon_travaux"})
        self.assertIn("Rappel de paiement", settings["rental_letters"]["relance"]["subject"])
        self.assertEqual(settings["rental_letters"], settings["rental_letter_defaults"])
        self.assertEqual([item["key"] for item in settings["rental_letter_meta"]],
                         ["relance", "mise_en_demeure", "renon_vente", "renon_travaux"])
        tokens = {item["token"] for item in settings["rental_letter_placeholders"]}
        self.assertTrue({"{bien}", "{locataire}", "{total_du}", "{signature}"}.issubset(tokens))

        # Modification d’un modèle : le courrier généré utilise le texte enregistré et remplace les variables.
        updated = self.client.put("/api/settings", json={"rental_letters": {
            "relance": {
                "subject": "Relance personnalisée — {bien}",
                "body": "Bonjour {locataire},\n\nLe loyer de {bien} reste dû : {total_du}.\n\n{signature}",
            },
        }})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["rental_letters"]["relance"]["subject"], "Relance personnalisée — {bien}")
        self.assertIn("Mise en demeure", updated.get_json()["rental_letters"]["mise_en_demeure"]["subject"])

        relance = self.client.get(f"/api/properties/{property_id}/letter?type=relance")
        self.assertEqual(relance.status_code, 200)
        relance_data = relance.get_json()
        self.assertEqual(relance_data["subject"], "Relance personnalisée — Appartement modèle")
        self.assertIn("Bonjour Jean Dupont,", relance_data["body"])
        self.assertIn("Le loyer de Appartement modèle reste dû :", relance_data["body"])
        self.assertNotIn("{locataire}", relance_data["body"])
        self.assertNotIn("{bien}", relance_data["body"])
        self.assertNotIn("{total_du}", relance_data["body"])

        # Congé pour travaux : modèle distinct de celui pour vente.
        self.assertEqual(self.client.put("/api/settings", json={"rental_letters": {
            "renon_travaux": {
                "subject": "Travaux — {bien}",
                "body": "Travaux à {bien} pour {locataire}, fin le {date_fin_bail}.",
            },
        }}).status_code, 200)
        notice_end = budget_app.date.fromordinal(today.toordinal() + 120).isoformat()
        travaux = self.client.get(
            f"/api/properties/{property_id}/letter?type=renon&reason=travaux&notice_end={notice_end}"
        ).get_json()
        self.assertEqual(travaux["subject"], "Travaux — Appartement modèle")
        self.assertIn("Travaux à Appartement modèle pour Jean Dupont, fin le", travaux["body"])
        vente = self.client.get(f"/api/properties/{property_id}/letter?type=renon&reason=vente").get_json()
        self.assertIn("Congé du bail — vente du bien", vente["subject"])

        # Envoi : le texte ajusté dans l’aperçu prime sur le modèle.
        with patch("app._smtp_send_email", return_value="jean.dupont@example.be") as sender:
            sent = self.client.post(f"/api/properties/{property_id}/letter/send", json={
                "type": "relance", "subject": "Objet ajusté à la main",
                "body": "Texte ajusté pour ce locataire.\n\nCordialement.",
            })
        self.assertEqual(sent.status_code, 200)
        self.assertEqual(sender.call_args.args[2], "Objet ajusté à la main")
        self.assertEqual(sender.call_args.args[3], "Texte ajusté pour ce locataire.\n\nCordialement.")

        # Rétablissement du modèle par défaut (objet et texte vides).
        reset = self.client.put("/api/settings", json={"rental_letters": {
            "relance": {"subject": "", "body": ""},
        }})
        self.assertEqual(reset.status_code, 200)
        defaults = reset.get_json()["rental_letter_defaults"]
        self.assertEqual(reset.get_json()["rental_letters"]["relance"], defaults["relance"])

        # Validation de la structure.
        self.assertEqual(self.client.put("/api/settings", json={"rental_letters": []}).status_code, 400)
        self.assertEqual(self.client.put("/api/settings", json={"rental_letters": {"relance": "texte"}}).status_code, 400)

        # Adresse e-mail invalide : l’envoi est refusé avec une explication (l’impression reste possible côté interface).
        with budget_app.connect_db() as db:
            db.execute(
                "UPDATE property_tenancies SET tenant_email=? WHERE property_id=? AND status='current'",
                ("pas-un-email", property_id),
            )
        invalid = self.client.post(f"/api/properties/{property_id}/letter/send", json={"type": "relance"})
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("valide", invalid.get_json()["error"])
        self.assertIn("conseil", invalid.get_json())


    def test_settings_color_palettes(self):
        default = self.client.get("/api/settings").get_json()
        self.assertEqual(default["palette"], "emeraude")
        self.assertEqual(default["palette_allowed"],
                         ["emeraude", "rose", "lavande", "ambre", "ocean", "custom"])
        self.assertEqual(default["palette_custom"],
                         {"accent": "#14856b", "soft": "#e9f5ef", "ink": "#18332e"})
        self.assertEqual(default["palette_custom_default"], default["palette_custom"])
        self.assertFalse(default["palette_custom_saved"])

        # Choix d’une palette : enregistrée et relue, indépendamment du thème.
        self.assertEqual(self.client.put("/api/settings", json={"theme": "dark"}).status_code, 200)
        saved = self.client.put("/api/settings", json={"palette": "rose"})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.get_json()["palette"], "rose")
        self.assertEqual(saved.get_json()["theme"], "dark")
        reloaded = self.client.get("/api/settings").get_json()
        self.assertEqual((reloaded["theme"], reloaded["palette"]), ("dark", "rose"))
        with budget_app.connect_db() as db:
            self.assertEqual(budget_app._get_setting(db, "palette"), "rose")

        # Palette inconnue refusée, précédente conservée.
        self.assertEqual(self.client.put("/api/settings", json={"palette": "neon"}).status_code, 400)
        self.assertEqual(self.client.get("/api/settings").get_json()["palette"], "rose")

        # L’interface propose chaque palette et le CSS définit les trios clair et sombre.
        root = Path(__file__).resolve().parent.parent
        page = (root / "templates" / "index.html").read_text(encoding="utf-8")
        stylesheet = (root / "static" / "css" / "app.css").read_text(encoding="utf-8")
        for key in default["palette_allowed"]:
            self.assertIn(f'data-palette-choice="{key}"', page)
        for key in ("rose", "lavande", "ambre", "ocean"):
            self.assertIn(f'html[data-palette="{key}"]{{', stylesheet)
            self.assertIn(f'html[data-theme="dark"][data-palette="{key}"]{{', stylesheet)

        # Le trio « Terre & ciel » a été retiré de l’interface et du CSS.
        self.assertNotIn("terre_ciel", page)
        self.assertNotIn("Terre &amp; ciel", page)
        self.assertNotIn("terre_ciel", stylesheet)

        # Palette personnalisée : moteur chargé après la feuille de style et trois sélecteurs de couleur.
        self.assertIn("js/palette.js", page)
        self.assertLess(page.index("css/app.css"), page.index("js/palette.js"))
        for field_id in ("paletteCustomAccent", "paletteCustomSoft", "paletteCustomInk"):
            self.assertIn(f'id="{field_id}"', page)

    def test_settings_custom_palette(self):
        saved = self.client.put("/api/settings", json={
            "palette": "custom",
            "palette_custom": {"accent": "#E11D48", "soft": "#FFE4E6", "ink": "#1E1B4B"},
        })
        self.assertEqual(saved.status_code, 200)
        body = saved.get_json()
        self.assertEqual(body["palette"], "custom")
        self.assertEqual(body["palette_custom"],
                         {"accent": "#e11d48", "soft": "#ffe4e6", "ink": "#1e1b4b"})
        reloaded = self.client.get("/api/settings").get_json()
        self.assertEqual(reloaded["palette_custom"], body["palette_custom"])
        with budget_app.connect_db() as db:
            self.assertEqual(budget_app._get_setting(db, "palette_custom"),
                             {"accent": "#e11d48", "soft": "#ffe4e6", "ink": "#1e1b4b"})

        # Mise à jour partielle : seules les couleurs fournies changent.
        partial = self.client.put("/api/settings", json={"palette_custom": {"accent": "#0ea5e9"}})
        self.assertEqual(partial.status_code, 200)
        self.assertEqual(partial.get_json()["palette_custom"],
                         {"accent": "#0ea5e9", "soft": "#ffe4e6", "ink": "#1e1b4b"})

        # Validations : format #RRGGBB obligatoire, structure refusée, réglage précédent conservé.
        for bad in ("rouge", "#12345", "#gggggg", "#1234567", ""):
            with self.subTest(bad=bad):
                response = self.client.put("/api/settings", json={"palette_custom": {"accent": bad}})
                self.assertEqual(response.status_code, 400)
                self.assertIn("#RRGGBB", response.get_json()["error"])
        self.assertEqual(self.client.put("/api/settings", json={"palette_custom": ["#14856b"]}).status_code, 400)
        self.assertEqual(self.client.get("/api/settings").get_json()["palette_custom"]["accent"], "#0ea5e9")

        # Le réglage porte la trace d’une palette personnalisée enregistrée : au retour sur
        # « Personnalisée », l’interface restaure ces couleurs au lieu d’en proposer d’autres.
        self.assertTrue(body["palette_custom_saved"])
        self.assertTrue(reloaded["palette_custom_saved"])
        # Rejeter une couleur invalide ne modifie pas ce drapeau.
        self.assertTrue(self.client.get("/api/settings").get_json()["palette_custom_saved"])

        # Les palettes intégrées restent disponibles et reviennent en un clic.
        builtin = self.client.put("/api/settings", json={"palette": "ocean"})
        self.assertEqual(builtin.status_code, 200)
        self.assertEqual(builtin.get_json()["palette"], "ocean")
        # Les couleurs personnalisées sont conservées pour le retour vers « custom ».
        self.assertEqual(builtin.get_json()["palette_custom"]["accent"], "#0ea5e9")
        self.assertTrue(builtin.get_json()["palette_custom_saved"])
        # Retour sur « custom » : rien n’est écrasé, les couleurs reviennent identiques.
        back = self.client.put("/api/settings", json={"palette": "custom"})
        self.assertEqual(back.status_code, 200)
        self.assertEqual(back.get_json()["palette_custom"],
                         {"accent": "#0ea5e9", "soft": "#ffe4e6", "ink": "#1e1b4b"})
        # Même après un changement de thème, les couleurs personnalisées restent acquises.
        self.assertEqual(self.client.put("/api/settings", json={"theme": "light"}).status_code, 200)
        final = self.client.get("/api/settings").get_json()
        self.assertEqual((final["palette"], final["palette_custom_saved"]), ("custom", True))
        self.assertEqual(final["palette_custom"]["accent"], "#0ea5e9")

    def test_operation_categories_management_duplicates_synonyms_and_force(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="settingsCategoriesPanel"', page)
        self.assertIn('id="newCategoryName"', page)
        self.assertIn("Natures d’opération", page)

        # Les natures existantes (par défaut) sont reprises dans l’amorçage et les paramètres.
        bootstrap = self.client.get("/api/bootstrap").get_json()
        self.assertIn("Salaire", bootstrap["categories"]["income"])
        self.assertIn("Courses", bootstrap["categories"]["expense"])
        # « Vêtements » est une nature de dépense par défaut (pas une recette) :
        # elle est proposée aux foyers existants sans migration, par la fusion
        # des natures par défaut, utilisées et personnalisées.
        self.assertIn("Vêtements", bootstrap["categories"]["expense"])
        self.assertNotIn("Vêtements", bootstrap["categories"]["income"])
        settings = self.client.get("/api/settings").get_json()
        self.assertEqual(settings["operation_categories"]["income"], budget_app.DEFAULT_CATEGORIES["income"])
        self.assertEqual(settings["operation_categories"]["expense"], budget_app.DEFAULT_CATEGORIES["expense"])
        self.assertEqual(settings["operation_categories_custom"], {"income": [], "expense": []})

        # Doublon refusé, quelle que soit la casse, les accents ou le pluriel.
        for duplicate in ("Salaire", "salaire", "SALAIRE", "Salaires"):
            with self.subTest(duplicate=duplicate):
                response = self.client.post("/api/settings/categories", json={"kind": "income", "name": duplicate})
                self.assertEqual(response.status_code, 400)
                self.assertIn("doublons ne sont pas autorisés", response.get_json()["error"])
        # Un doublon n’est jamais forcé.
        forced_duplicate = self.client.post("/api/settings/categories", json={"kind": "income", "name": "Salaire", "force": True})
        self.assertEqual(forced_duplicate.status_code, 400)

        # Synonyme : alerte (409) sans ajout tant que l’utilisateur n’a pas forcé.
        synonym = self.client.post("/api/settings/categories", json={"kind": "income", "name": "Revenu"})
        self.assertEqual(synonym.status_code, 409)
        payload = synonym.get_json()
        self.assertTrue(payload["warning"])
        self.assertEqual(payload["conflict"]["kind"], "synonyme")
        self.assertEqual(payload["conflict"]["candidate"], "Salaire")
        self.assertIn("Salaire", payload["error"])
        self.assertNotIn("Revenu", self.client.get("/api/bootstrap").get_json()["categories"]["income"])
        # L’utilisateur force l’ajout : la nature est enregistrée et proposée dans les formulaires.
        forced = self.client.post("/api/settings/categories", json={"kind": "income", "name": "Revenu", "force": True})
        self.assertEqual(forced.status_code, 201)
        self.assertTrue(forced.get_json()["forced"])
        self.assertIn("Revenu", forced.get_json()["operation_categories"]["income"])
        self.assertIn("Revenu", forced.get_json()["operation_categories_custom"]["income"])
        self.assertIn("Revenu", self.client.get("/api/bootstrap").get_json()["categories"]["income"])
        self.assertIn("Revenu", self.client.get("/api/settings").get_json()["operation_categories"]["income"])

        # Ajout sans ambiguïté : accepté directement.
        added = self.client.post("/api/settings/categories", json={"kind": "expense", "name": "Animaux"})
        self.assertEqual(added.status_code, 201)
        self.assertFalse(added.get_json()["forced"])
        self.assertIn("Animaux", added.get_json()["operation_categories"]["expense"])

        # Terme très proche (orthographe voisine) : alerte également.
        close = self.client.post("/api/settings/categories", json={"kind": "expense", "name": "Transpor"})
        self.assertEqual(close.status_code, 409)
        self.assertEqual(close.get_json()["conflict"]["kind"], "proche")
        self.assertEqual(close.get_json()["conflict"]["candidate"], "Transport")
        # Synonyme dans les dépenses (« Alimentation » ≈ « Courses »).
        alimentation = self.client.post("/api/settings/categories", json={"kind": "expense", "name": "Alimentation"})
        self.assertEqual(alimentation.status_code, 409)
        self.assertEqual(alimentation.get_json()["conflict"], {"kind": "synonyme", "candidate": "Courses"})
        self.assertNotIn("Alimentation", self.client.get("/api/bootstrap").get_json()["categories"]["expense"])

        # Une nature déjà utilisée par une opération est reprise et protégée du doublon.
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-05-10", "kind": "expense", "label": "Entretien piscine",
            "amount": 80, "allocations": [{"category": "Piscine", "amount": 80}],
        }).status_code, 201)
        bootstrap = self.client.get("/api/bootstrap").get_json()
        self.assertIn("Piscine", bootstrap["categories"]["expense"])
        self.assertEqual(self.client.post("/api/settings/categories", json={"kind": "expense", "name": "piscine"}).status_code, 400)

        # Validation des entrées.
        self.assertEqual(self.client.post("/api/settings/categories", json={"kind": "transfer", "name": "Test"}).status_code, 400)
        self.assertEqual(self.client.post("/api/settings/categories", json={"kind": "expense", "name": "   "}).status_code, 400)
        self.assertEqual(self.client.delete("/api/settings/categories?kind=expense&name=Transpor").status_code, 400)

        # Retrait d’une nature ajoutée uniquement ; les natures par défaut ou utilisées restent.
        removed = self.client.delete("/api/settings/categories?kind=income&name=Revenu")
        self.assertEqual(removed.status_code, 200)
        self.assertNotIn("Revenu", removed.get_json()["operation_categories"]["income"])
        self.assertEqual(removed.get_json()["operation_categories_custom"]["income"], [])
        self.assertEqual(self.client.delete("/api/settings/categories?kind=income&name=Salaire").status_code, 400)
        self.assertEqual(self.client.delete("/api/settings/categories?kind=expense&name=Piscine").status_code, 400)
        removed_animals = self.client.delete("/api/settings/categories?kind=expense&name=Animaux")
        self.assertEqual(removed_animals.status_code, 200)
        self.assertNotIn("Animaux", self.client.get("/api/bootstrap").get_json()["categories"]["expense"])

    def test_transaction_filter_options_follow_selected_month(self):
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-03-05", "kind": "expense", "label": "Courses mars", "origin": "Colruyt",
            "amount": 100, "allocations": [{"category": "Courses", "amount": 100}],
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-04-10", "kind": "expense", "label": "Livre avril", "origin": "Librairie",
            "amount": 30, "allocations": [{"category": "Loisirs", "amount": 30}],
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-04-12", "kind": "income", "label": "Salaire avril", "origin": "Employeur",
            "amount": 2000, "allocations": [{"category": "Salaire", "amount": 2000}],
        }).status_code, 201)

        # Année entière : toutes les natures et origines de l’année.
        year_options = self.client.get("/api/transaction-options?year=2026").get_json()
        self.assertEqual(year_options["categories"], ["Courses", "Loisirs", "Salaire"])
        self.assertEqual(year_options["origins"], ["Colruyt", "Employeur", "Librairie"])
        self.assertIsNone(year_options["month"])

        # Mois sélectionné : seules les natures et origines présentes dans ce mois sont proposées.
        april = self.client.get("/api/transaction-options?year=2026&month=4").get_json()
        self.assertEqual(april["categories"], ["Loisirs", "Salaire"])
        self.assertEqual(april["origins"], ["Employeur", "Librairie"])
        self.assertEqual(april["month"], 4)
        march = self.client.get("/api/transaction-options?year=2026&month=3").get_json()
        self.assertEqual(march["categories"], ["Courses"])
        self.assertEqual(march["origins"], ["Colruyt"])
        empty = self.client.get("/api/transaction-options?year=2026&month=2").get_json()
        self.assertEqual((empty["categories"], empty["origins"]), ([], []))

        # Mois invalide refusé.
        for bad in ("0", "13", "abc", "4.5"):
            with self.subTest(bad=bad):
                self.assertEqual(self.client.get(f"/api/transaction-options?year=2026&month={bad}").status_code, 400)

        # Les filtres liste + mois + nature restent cohérents : le mois choisi limite bien la liste.
        april_all = self.client.get("/api/transactions?year=2026&month=4").get_json()
        self.assertEqual({item["label"] for item in april_all}, {"Livre avril", "Salaire avril"})
        april_loisirs = self.client.get("/api/transactions?year=2026&month=4&category=Loisirs").get_json()
        self.assertEqual([item["label"] for item in april_loisirs], ["Livre avril"])
        # Une nature absente de ce mois ne remonte jamais d’opérations d’un autre mois.
        self.assertEqual(self.client.get("/api/transactions?year=2026&month=4&category=Courses").get_json(), [])


    def test_rental_charges_editable_from_tenancy_management(self):
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]

        apartment = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Appartement charges", "origin": "Achat", "property_type": "Appartement",
            "purchase_value": 180000, "current_value": 200000, "state": "Bon",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 600, "rent_charges": 85,
        })
        self.assertEqual(apartment.status_code, 201)
        apartment_id = apartment.get_json()["id"]
        house = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Maison sans charges", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 300000, "current_value": 320000, "state": "Bon",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 900,
        })
        self.assertEqual(house.status_code, 201)
        house_id = house.get_json()["id"]

        tenant_payload = {
            "first_name": "Jean", "last_name": "Dupont", "start_date": "2026-07-01",
            "rent_base": 600, "auto_index": False, "rent_due_day": 1,
        }
        saved = self.client.put(f"/api/properties/{apartment_id}/tenancy", json={**tenant_payload, "rent_charges": 95})
        self.assertEqual(saved.status_code, 200)
        data = self.client.get(f"/api/properties/{apartment_id}/tenancies").get_json()
        self.assertEqual(data["property"]["property_type"], "Appartement")
        self.assertEqual(data["property"]["rent_charges"], 95)
        listed = {item["id"]: item for item in self.client.get("/api/properties").get_json()}
        self.assertEqual(listed[apartment_id]["rent_charges"], 95)

        # Le suivi des loyers (Locations & rentes) reprend les charges mises à jour.
        rentals = {item["id"]: item for item in self.client.get("/api/rentals").get_json()}
        self.assertEqual(rentals[apartment_id]["rent_charges"], 95)

        # Mise à jour des charges sans renvoyer le champ : la valeur enregistrée est conservée.
        kept = self.client.put(f"/api/properties/{apartment_id}/tenancy", json=tenant_payload)
        self.assertEqual(kept.status_code, 200)
        self.assertEqual(self.client.get(f"/api/properties/{apartment_id}/tenancies").get_json()["property"]["rent_charges"], 95)

        # Charges ramenées à zéro : autorisé (aucune charge).
        zero = self.client.put(f"/api/properties/{apartment_id}/tenancy", json={**tenant_payload, "rent_charges": 0})
        self.assertEqual(zero.status_code, 200)
        self.assertEqual(self.client.get(f"/api/properties/{apartment_id}/tenancies").get_json()["property"]["rent_charges"], 0)

        # Validation : négatif, texte ou montant excessif refusés ; la valeur précédente reste en place.
        for bad in (-10, "beaucoup", 100001):
            with self.subTest(bad=bad):
                response = self.client.put(f"/api/properties/{apartment_id}/tenancy", json={**tenant_payload, "rent_charges": bad})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get(f"/api/properties/{apartment_id}/tenancies").get_json()["property"]["rent_charges"], 0)

        # Une maison en location n'a pas de charges locatives : le champ est ignoré.
        house_tenant = self.client.put(f"/api/properties/{house_id}/tenancy", json={
            "first_name": "Claire", "last_name": "Martin", "start_date": "2026-07-01",
            "rent_base": 900, "auto_index": False, "rent_charges": 50,
        })
        self.assertEqual(house_tenant.status_code, 200)
        house_data = self.client.get(f"/api/properties/{house_id}/tenancies").get_json()
        self.assertIsNone(house_data["property"]["rent_charges"])


    def test_rent_first_month_prorated_by_days(self):
        # Règle : le mois d’entrée est proratisé selon les jours occupés (jour d’entrée inclus).
        self.assertEqual(budget_app._prorated_rent_for_period("2026-07", 600, "2026-07-16"),
                         (round(600 * 16 / 31, 2), 16, 31))
        self.assertEqual(budget_app._prorated_rent_for_period("2026-04", 600, "2026-04-16"), (300.0, 15, 30))
        self.assertEqual(budget_app._prorated_rent_for_period("2026-07", 600, "2026-07-01"), (600.0, 0, 0))
        self.assertEqual(budget_app._prorated_rent_for_period("2026-08", 600, "2026-07-16"), (600.0, 0, 0))
        self.assertEqual(budget_app._prorated_rent_for_period("2026-07", 600, ""), (600.0, 0, 0))

        today = budget_app.date.today()

        def month_shift(months):
            total = today.year * 12 + (today.month - 1) + months
            return total // 12, total % 12 + 1

        entry_year, entry_month = month_shift(-1)
        entry_period = f"{entry_year}-{entry_month:02d}"
        days_in_month = budget_app.calendar.monthrange(entry_year, entry_month)[1]
        occupied_days = days_in_month - 16 + 1
        prorated_expected = round(600 * occupied_days / days_in_month, 2)
        start_date = budget_app.date(entry_year, entry_month, 16).isoformat()
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]

        def create_rental(name, start, rent=600):
            property_id = self.client.post("/api/properties", json={
                "member_id": member_id, "name": name, "origin": "Achat", "property_type": "Appartement",
                "purchase_value": 180000, "current_value": 200000, "state": "Bon",
                "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": rent,
            }).get_json()["id"]
            tenancy = self.client.put(f"/api/properties/{property_id}/tenancy", json={
                "first_name": "Jean", "last_name": "Dupont", "start_date": start,
                "rent_base": rent, "auto_index": False, "rent_due_day": 5,
            })
            self.assertEqual(tenancy.status_code, 200)
            rental = next(item for item in self.client.get("/api/rentals").get_json() if item["id"] == property_id)
            return property_id, rental

        # Entrée le 16 : seul le mois d’entrée est proratisé, les mois suivants restent au loyer complet.
        property_id, rental = create_rental("Appartement prorata", start_date)
        periods = {item["period"]: item for item in rental["periods"]}
        entry = periods[entry_period]
        self.assertEqual(entry["expected"], prorated_expected)
        self.assertTrue(entry["prorated"])
        self.assertEqual((entry["prorated_days"], entry["prorated_month_days"]), (occupied_days, days_in_month))
        for period, item in periods.items():
            self.assertEqual(item["prorated"], period == entry_period, period)
            if period != entry_period:
                self.assertEqual(item["expected"], 600.0, period)

        # Entrée le 1er : aucun prorata, loyer complet dès le premier mois.
        first_id, first_rental = create_rental("Appartement premier du mois",
                                               budget_app.date(entry_year, entry_month, 1).isoformat())
        first_entry = next(item for item in first_rental["periods"] if item["period"] == entry_period)
        self.assertEqual(first_entry["expected"], 600.0)
        self.assertFalse(first_entry["prorated"])
        self.assertEqual((first_entry["prorated_days"], first_entry["prorated_month_days"]), (0, 0))

        # Paiement du mois d’entrée : le montant attendu enregistré est le loyer proratisé,
        # et un règlement de ce montant solde le mois.
        payment = self.client.post(f"/api/properties/{property_id}/rent-payments", json={
            "period": entry_period, "amount": prorated_expected,
            "paid_date": today.isoformat(), "method": "Virement",
        })
        self.assertEqual(payment.status_code, 201)
        self.assertEqual(payment.get_json()["expected_amount"], prorated_expected)
        refreshed = next(item for item in self.client.get("/api/rentals").get_json() if item["id"] == property_id)
        entry_after = next(item for item in refreshed["periods"] if item["period"] == entry_period)
        self.assertEqual((entry_after["status"], entry_after["remaining"], entry_after["amount"]),
                         ("paid", 0.0, prorated_expected))

        # Modification du paiement : le loyer attendu proratisé est réappliqué.
        edited = self.client.put(f"/api/rent-payments/{payment.get_json()['id']}", json={
            "amount": prorated_expected, "paid_date": today.isoformat(), "method": "Comptant",
        })
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.get_json()["expected_amount"], prorated_expected)

        # Un paiement partiel du mois d’entrée laisse un reste à payer calculé sur le montant proratisé.
        partial_id, _partial_rental = create_rental("Studio prorata partiel", start_date, rent=600)
        partial = self.client.post(f"/api/properties/{partial_id}/rent-payments", json={
            "period": entry_period, "amount": 100, "paid_date": today.isoformat(), "method": "Virement",
        })
        self.assertEqual(partial.status_code, 201)
        partial_rental = next(item for item in self.client.get("/api/rentals").get_json() if item["id"] == partial_id)
        partial_entry = next(item for item in partial_rental["periods"] if item["period"] == entry_period)
        self.assertEqual((partial_entry["status"], partial_entry["remaining"]),
                         ("partial", round(prorated_expected - 100, 2)))

        # L’archive de l’année reprend le loyer proratisé dans le total attendu.
        year_periods = [item for item in refreshed["periods"]
                        if item["period"].startswith(f"{entry_year}-") and item["status"] != "upcoming"]
        expected_year = round(sum(item["expected"] for item in year_periods), 2)
        archived = self.client.post(f"/api/properties/{property_id}/rent-archives", json={"year": entry_year})
        self.assertEqual(archived.status_code, 201)
        self.assertEqual(archived.get_json()["total_expected"], expected_year)
        self.assertIn(entry_period, [item["period"] for item in archived.get_json()["periods"]])
        archived_entry = next(item for item in archived.get_json()["periods"] if item["period"] == entry_period)
        self.assertEqual(archived_entry["expected"], prorated_expected)
        self.assertEqual(first_entry["expected"], 600.0)

    def test_rent_expected_includes_apartment_charges(self):
        # Montant attendu d’un appartement en location = loyer + charges locatives, pour les mois
        # suivis comme pour les paiements à venir ; proratisé sur cette base le mois d’entrée.
        today = budget_app.date.today()
        current_period = f"{today.year}-{today.month:02d}"
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]

        def create_apartment(name, start_date, due_day, rent=600, charges=85):
            property_id = self.client.post("/api/properties", json={
                "member_id": member_id, "name": name, "origin": "Achat", "property_type": "Appartement",
                "purchase_value": 180000, "current_value": 200000, "state": "Bon",
                "occupancy": "En location", "lease_type": "AIS (social)", "rent_amount": rent, "rent_charges": charges,
            }).get_json()["id"]
            tenancy = self.client.put(f"/api/properties/{property_id}/tenancy", json={
                "first_name": "Augustin", "last_name": "Dubuisson", "start_date": start_date,
                "rent_base": rent, "auto_index": False, "rent_due_day": due_day,
            })
            self.assertEqual(tenancy.status_code, 200)
            rental = next(item for item in self.client.get("/api/rentals").get_json() if item["id"] == property_id)
            return property_id, rental

        # 1. Bail depuis le 1er janvier : chaque mois attendu = 600 + 85 = 685 €.
        full_id, full_rental = create_apartment("Appartement charges complet", f"{today.year}-01-01", 31)
        self.assertEqual(full_rental["effective_rent"], 600.0)
        self.assertEqual(full_rental["rent_charges"], 85.0)
        self.assertEqual(full_rental["monthly_expected"], 685.0)
        periods = full_rental["periods"]
        for item in periods:
            self.assertEqual(item["expected"], 685.0, item["period"])
        # Les mois échus non soldés totalisent loyer + charges.
        unpaid_periods = [item for item in periods if item["status"] in ("unpaid", "partial")]
        self.assertEqual(full_rental["unpaid_total"], round(685.0 * len(unpaid_periods), 2))

        # Paiement (mois en cours, même s’il est encore « À venir ») : attendu enregistré = 685 €.
        payment = self.client.post(f"/api/properties/{full_id}/rent-payments", json={
            "period": current_period, "amount": 685, "paid_date": today.isoformat(), "method": "Virement",
        })
        self.assertEqual(payment.status_code, 201)
        self.assertEqual(payment.get_json()["expected_amount"], 685.0)
        # Modification du paiement : le montant attendu reste loyer + charges.
        edited = self.client.put(f"/api/rent-payments/{payment.get_json()['id']}", json={
            "amount": 685, "paid_date": today.isoformat(), "method": "Comptant",
        })
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.get_json()["expected_amount"], 685.0)

        # Archive de l’année : total attendu calculé sur loyer + charges (mois à venir exclus).
        refreshed_full = next(item for item in self.client.get("/api/rentals").get_json() if item["id"] == full_id)
        countable = [item for item in refreshed_full["periods"] if item["status"] != "upcoming"]
        if countable:
            archived = self.client.post(f"/api/properties/{full_id}/rent-archives", json={"year": today.year})
            self.assertEqual(archived.status_code, 201)
            self.assertEqual(archived.get_json()["total_expected"], round(sum(item["expected"] for item in countable), 2))

        # 2. Entrée le 16 du mois précédent : prorata du loyer + charges sur ce seul mois.
        shifted = today.year * 12 + (today.month - 1) - 1
        entry_year, entry_month = shifted // 12, shifted % 12 + 1
        entry_period = f"{entry_year}-{entry_month:02d}"
        days_in_month = budget_app.calendar.monthrange(entry_year, entry_month)[1]
        occupied_days = days_in_month - 16 + 1
        prorated = round(685 * occupied_days / days_in_month, 2)
        entry_id, entry_rental = create_apartment(
            "Appartement charges prorata", budget_app.date(entry_year, entry_month, 16).isoformat(), 5
        )
        entry = next(item for item in entry_rental["periods"] if item["period"] == entry_period)
        self.assertEqual(entry["expected"], prorated)
        self.assertTrue(entry["prorated"])
        self.assertEqual((entry["prorated_days"], entry["prorated_month_days"]), (occupied_days, days_in_month))
        following = next(item for item in entry_rental["periods"] if item["period"] == current_period)
        self.assertEqual(following["expected"], 685.0)
        self.assertFalse(following["prorated"])
        entry_payment = self.client.post(f"/api/properties/{entry_id}/rent-payments", json={
            "period": entry_period, "amount": prorated, "paid_date": today.isoformat(), "method": "Virement",
        })
        self.assertEqual(entry_payment.status_code, 201)
        self.assertEqual(entry_payment.get_json()["expected_amount"], prorated)
        entry_refreshed = next(item for item in self.client.get("/api/rentals").get_json() if item["id"] == entry_id)
        entry_after = next(item for item in entry_refreshed["periods"] if item["period"] == entry_period)
        self.assertEqual((entry_after["status"], entry_after["remaining"]), ("paid", 0.0))

        # 3. Un bien sans charges (maison) reste au loyer seul : 900 €.
        house_id = self.client.post("/api/properties", json={
            "member_id": member_id, "name": "Maison sans charges loyer", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 300000, "current_value": 320000, "state": "Bon",
            "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 900,
        }).get_json()["id"]
        self.assertEqual(self.client.put(f"/api/properties/{house_id}/tenancy", json={
            "first_name": "Claire", "last_name": "Martin", "start_date": f"{today.year}-01-01",
            "rent_base": 900, "auto_index": False, "rent_due_day": 31,
        }).status_code, 200)
        house_rental = next(item for item in self.client.get("/api/rentals").get_json() if item["id"] == house_id)
        self.assertEqual(house_rental["monthly_expected"], 900.0)
        self.assertTrue(all(item["expected"] == 900.0 for item in house_rental["periods"]))

    def test_rent_reminder_tolerance_and_payment_line_visibility(self):
        # Jours ouvrables retenus : lundi au vendredi.
        # La ligne de paiement est proposée 3 jours ouvrables avant l’échéance.
        self.assertEqual(budget_app._rent_payment_visible_from("2027-01-01"), "2026-12-29")  # 1er janv. (vend.) → mardi 29 déc.
        self.assertEqual(budget_app._rent_payment_visible_from("2027-01-17"), "2027-01-13")  # 17 janv. (dim.) → mercredi 13 janv.
        self.assertEqual(budget_app._rent_payment_visible_from("2026-12-18"), "2026-12-15")  # vendredi → mardi
        # Tolérance de 5 jours ouvrables après l’échéance : l’alerte ne démarre qu’au 1er jour
        # ouvrable suivant la tolérance (échéance vendredi 1er janv. → tolérance jusqu’au 8, retard le 11).
        self.assertEqual(budget_app._rent_reminder_grace_end("2027-01-01"), "2027-01-08")
        self.assertEqual(budget_app._rent_reminder_late_from("2027-01-01"), "2027-01-11")
        self.assertEqual(budget_app._rent_reminder_late_from("2026-12-05"), "2026-12-14")  # samedi 5 → lundi 14

        today = budget_app.date.today()
        member_id = self.client.post("/api/members", json={"name": "Paul", "relationship": "Père"}).get_json()["id"]

        def period_of(offset):
            total = today.year * 12 + (today.month - 1) + offset
            year, month = total // 12, total % 12 + 1
            return year, month

        def month_start(offset):
            year, month = period_of(offset)
            return budget_app.date(year, month, 1).isoformat()

        def period_key(offset):
            year, month = period_of(offset)
            return f"{year}-{month:02d}"

        def create_rental(name, start_offset):
            year, month = period_of(start_offset)
            property_id = self.client.post("/api/properties", json={
                "member_id": member_id, "name": name, "origin": "Achat", "property_type": "Appartement",
                "purchase_value": 180000, "current_value": 200000, "state": "Bon",
                "occupancy": "En location", "lease_type": "Bail classique", "rent_amount": 600,
            }).get_json()["id"]
            response = self.client.put(f"/api/properties/{property_id}/tenancy", json={
                "first_name": "Jean", "last_name": "Dupont",
                "start_date": budget_app.date(year, month, 1).isoformat() if start_offset != 0 else month_start(0),
                "rent_base": 600, "auto_index": False, "rent_due_day": today.day,
            })
            self.assertEqual(response.status_code, 200)
            summary = self.client.get(f"/api/properties/{property_id}/rent-payments").get_json()
            return property_id, summary

        # 1. Échéance du jour : le mois est échu mais reste dans la tolérance de 5 jours ouvrables.
        grace_id, grace = create_rental("Appartement tolérance", 0)
        self.assertEqual([item["period"] for item in grace["periods"]], [period_key(0)])
        entry = grace["periods"][0]
        self.assertEqual(entry["due_date"], today.isoformat())
        self.assertEqual(entry["status"], "unpaid")
        self.assertTrue(entry["in_grace"])
        self.assertFalse(entry["late"])
        self.assertEqual(entry["delay_days"], 0)
        self.assertEqual(entry["grace_end"], budget_app._rent_reminder_grace_end(today.isoformat()))
        self.assertGreaterEqual(entry["grace_end"], today.isoformat())
        self.assertEqual(entry["visible_from"], budget_app._rent_payment_visible_from(today.isoformat()))
        # Aucune alerte, aucune relance, aucun impayé compté pendant la tolérance.
        self.assertEqual((grace["arrears_months"], grace["unpaid_total"]), (0, 0.0))
        self.assertIsNone(grace["alert"])
        self.assertFalse(grace["reminder_allowed"])
        self.assertFalse(grace["formal_notice_allowed"])
        self.assertEqual(self.client.get(f"/api/properties/{grace_id}/letter?type=relance").status_code, 400)
        # La ligne du mois suivant n’est pas encore proposée et son paiement est refusé.
        future_period = period_key(1)
        self.assertNotIn(future_period, [item["period"] for item in grace["periods"]])
        future_payment = self.client.post(f"/api/properties/{grace_id}/rent-payments", json={
            "period": future_period, "amount": 600, "paid_date": today.isoformat(), "method": "Virement",
        })
        self.assertEqual(future_payment.status_code, 400)
        self.assertIn("3 jours ouvrables", future_payment.get_json()["error"])

        # 2. Bail commencé le mois précédent : seul le mois précédent, hors tolérance, est en retard.
        late_id, late = create_rental("Appartement retard", -1)
        periods = {item["period"]: item for item in late["periods"]}
        self.assertIn(period_key(-1), periods)
        self.assertIn(period_key(0), periods)
        previous = periods[period_key(-1)]
        current = periods[period_key(0)]
        self.assertTrue(previous["late"])
        self.assertFalse(previous["in_grace"])
        self.assertGreater(previous["delay_days"], 0)
        self.assertTrue(current["in_grace"])
        self.assertFalse(current["late"])
        self.assertEqual(late["arrears_months"], 1)
        self.assertEqual(late["unpaid_total"], 600.0)
        self.assertTrue(late["reminder_allowed"])
        self.assertFalse(late["formal_notice_allowed"])
        self.assertEqual(late["alert"]["level"], "reminder")
        self.assertEqual(late["alert"]["months"], 1)
        self.assertEqual(self.client.get(f"/api/properties/{late_id}/letter?type=relance").status_code, 200)

    def test_transaction_can_be_turned_into_recurring(self):
        today = budget_app.date.today()

        def month_shift(months):
            total = today.year * 12 + (today.month - 1) + months
            return total // 12, total % 12 + 1

        def month_key(months):
            year, month = month_shift(months)
            return f"{year}-{month:02d}"

        member = self.client.post("/api/members", json={"name": "John", "relationship": "Père"}).get_json()
        account = self.client.post("/api/savings", json={
            "name": "Compte courant John", "account_type": "Compte courant", "member_id": member["id"], "balance": 500,
        }).get_json()
        other_account = self.client.post("/api/savings", json={
            "name": "Épargne John", "account_type": "Épargne", "member_id": member["id"], "balance": 1000,
        }).get_json()
        self.client.put("/api/savings/operations", json={"ids": [account["id"]]})

        # 1. Une opération enregistrée le mois précédent devient une récurrence automatique.
        source_date = f"{month_key(-1)}-15"
        created = self.client.post("/api/transactions", json={
            "date": source_date, "kind": "expense", "label": "Électricité", "origin": "Luminus",
            "member": "John", "amount": 80, "notes": "Facture mensuelle", "account_id": account["id"],
            "allocations": [{"category": "Énergie", "amount": 80}],
        })
        self.assertEqual(created.status_code, 201)
        transaction = created.get_json()

        converted = self.client.post(f"/api/transactions/{transaction['id']}/to-recurring", json={})
        self.assertEqual(converted.status_code, 201)
        template = converted.get_json()
        # Tous les champs de l’opération d’origine sont repris, jour du mois compris.
        self.assertEqual((template["kind"], template["label"], template["category"], template["origin"], template["member"]),
                         ("expense", "Électricité", "Énergie", "Luminus", "John"))
        self.assertEqual((template["amount"], template["day"], template["auto"]), (80, 15, 1))
        self.assertEqual(template["account_id"], account["id"])
        self.assertEqual(template["notes"], "Facture mensuelle")
        self.assertEqual(template["source_transaction_id"], transaction["id"])
        self.assertEqual(template["allocations"], [{"category": "Énergie", "amount": 80}])
        self.assertEqual(template["next_occurrence"], f"{month_key(0)}-15")
        # L’opération d’origine est la première occurrence : elle est liée à la récurrence.
        linked = next(item for item in self.client.get(f"/api/transactions?year={month_key(-1)[:4]}").get_json()
                      if item["id"] == transaction["id"])
        self.assertEqual(linked["recurring_id"], template["id"])

        # Le mois de l’opération d’origine n’est pas dupliqué par la génération automatique.
        same_month = self.client.post("/api/recurring/auto-run", json={
            "year": int(month_key(-1)[:4]), "month": int(month_key(-1)[5:7]),
        })
        self.assertEqual(same_month.status_code, 200)
        self.assertEqual((same_month.get_json()["created"], same_month.get_json()["skipped_existing"]), (0, 1))
        self.assertEqual(len(self.client.get(f"/api/transactions?year={month_key(-1)[:4]}&month={int(month_key(-1)[5:7])}").get_json()), 1)

        # Le mois suivant, l’occurrence est générée automatiquement avec les champs exacts.
        next_month = self.client.post("/api/recurring/auto-run", json={
            "year": int(month_key(0)[:4]), "month": int(month_key(0)[5:7]),
        })
        self.assertEqual(next_month.status_code, 200)
        self.assertEqual(next_month.get_json()["created"], 1)
        generated = next(item for item in self.client.get(
            f"/api/transactions?year={month_key(0)[:4]}&month={int(month_key(0)[5:7])}"
        ).get_json() if item["recurring_id"] == template["id"])
        self.assertEqual(
            (generated["kind"], generated["label"], generated["origin"], generated["member"], generated["amount"],
             generated["notes"], generated["account_id"]),
            ("expense", "Électricité", "Luminus", "John", 80.0, "Facture mensuelle", account["id"]),
        )
        self.assertEqual(generated["date"], f"{month_key(0)}-15")
        self.assertEqual(generated["allocations"], [{"category": "Énergie", "amount": 80}])

        # 2. Une opération identique déclenche une alerte : rien n’est créé sans confirmation.
        twin = self.client.post("/api/transactions", json={
            "date": source_date, "kind": "expense", "label": "Électricité ", "origin": "Luminus",
            "member": "John", "amount": 80, "account_id": account["id"],
            "allocations": [{"category": "Énergie", "amount": 80}],
        }).get_json()
        duplicate = self.client.post(f"/api/transactions/{twin['id']}/to-recurring", json={})
        self.assertEqual(duplicate.status_code, 409)
        duplicate_payload = duplicate.get_json()
        self.assertTrue(duplicate_payload["requires_confirmation"])
        self.assertEqual(duplicate_payload["conflicts"][0]["id"], template["id"])
        self.assertEqual(duplicate_payload["conflicts"][0]["reason"], "identical")
        self.assertEqual(len(self.client.get("/api/recurring").get_json()), 1)
        # Confirmé (« forcer ») : la récurrence est créée quand même.
        forced = self.client.post(f"/api/transactions/{twin['id']}/to-recurring", json={"force": True})
        self.assertEqual(forced.status_code, 201)
        self.assertEqual(forced.get_json()["label"], "Électricité")
        self.assertEqual(len(self.client.get("/api/recurring").get_json()), 2)

        # Opération proche (même libellé, montant différent) : alerte « proche ».
        close_tx = self.client.post("/api/transactions", json={
            "date": source_date, "kind": "expense", "label": "Électricité", "origin": "Autre",
            "amount": 95, "account_id": account["id"], "allocations": [{"category": "Énergie", "amount": 95}],
        }).get_json()
        close = self.client.post(f"/api/transactions/{close_tx['id']}/to-recurring", json={})
        self.assertEqual(close.status_code, 409)
        self.assertIn("close", {conflict["reason"] for conflict in close.get_json()["conflicts"]})

        # Déjà convertie : nouvelle alerte spécifique.
        again = self.client.post(f"/api/transactions/{transaction['id']}/to-recurring", json={})
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.get_json()["conflicts"][0]["reason"], "already_linked")

        # 3. Le gestionnaire peut éditer la récurrence à tout moment (et la note est conservée).
        edited = self.client.put(f"/api/recurring/{template['id']}", json={
            "kind": "expense", "label": "Électricité (Luminus)", "category": "Énergie", "origin": "Luminus",
            "member": "John", "amount": 85, "day": 20, "notes": "Nouveau contrat", "auto": True,
            "account_id": account["id"],
        })
        self.assertEqual(edited.status_code, 200)
        edited_payload = edited.get_json()
        self.assertEqual((edited_payload["label"], edited_payload["amount"], edited_payload["day"], edited_payload["notes"]),
                         ("Électricité (Luminus)", 85, 20, "Nouveau contrat"))
        self.assertEqual(edited_payload["source_transaction_id"], transaction["id"])

        # 4. Ventilation multiple et note : reproduites à l’identique le mois suivant.
        split_tx = self.client.post("/api/transactions", json={
            "date": f"{month_key(-2)}-10", "kind": "expense", "label": "Grandes courses", "origin": "Colruyt",
            "member": "John", "amount": 100, "notes": "Partagé ménage", "account_id": account["id"],
            "allocations": [{"category": "Courses", "amount": 60}, {"category": "Famille", "amount": 40}],
        }).get_json()
        split_template = self.client.post(f"/api/transactions/{split_tx['id']}/to-recurring", json={}).get_json()
        self.assertEqual(split_template["category"], "Courses")
        self.assertEqual(split_template["allocations"], [{"category": "Courses", "amount": 60}, {"category": "Famille", "amount": 40}])
        self.assertEqual(split_template["day"], 10)
        split_next = self.client.post("/api/recurring/auto-run", json={
            "year": int(month_key(-1)[:4]), "month": int(month_key(-1)[5:7]),
        })
        self.assertEqual(split_next.status_code, 200)
        next_month_transactions = self.client.get(
            f"/api/transactions?year={month_key(-1)[:4]}&month={int(month_key(-1)[5:7])}"
        ).get_json()
        split_generated = next(item for item in next_month_transactions if item["label"] == "Grandes courses")
        self.assertEqual(split_generated["notes"], "Partagé ménage")
        self.assertEqual(split_generated["amount"], 100)
        self.assertEqual(split_generated["allocations"], [{"category": "Courses", "amount": 60}, {"category": "Famille", "amount": 40}])

        # 5. Un transfert interne ne peut pas devenir une récurrence.
        transfer = self.client.post("/api/transactions", json={
            "date": source_date, "kind": "transfer", "label": "Mise en épargne", "amount": 50,
            "account_id": account["id"], "transfer_account_id": other_account["id"],
        }).get_json()
        self.assertEqual(self.client.post(f"/api/transactions/{transfer['id']}/to-recurring", json={}).status_code, 400)
        self.assertEqual(self.client.post("/api/transactions/999999/to-recurring", json={}).status_code, 404)



    def test_loan_management_schedule_and_payments(self):
        member = self.client.post("/api/members", json={"name": "John", "relationship": "Père"}).get_json()
        property_id = self.client.post("/api/properties", json={
            "member_id": member["id"], "name": "Maison Thorembais", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 300000, "current_value": 320000, "state": "Bon", "occupancy": "Résidence principale",
        }).get_json()["id"]

        # 1. Emprunt individuel (voiture) : la mensualité est calculée automatiquement si elle est absente.
        created = self.client.post("/api/loans", json={
            "label": "Crédit voiture", "loan_type": "Voiture", "lender": "PNB Fortis", "loan_number": "CAR-2026-01",
            "member_id": member["id"], "purpose": "Achat Peugeot 2008", "principal": 10000, "interest_rate": 4.5,
            "duration_months": 48, "start_date": "2026-01-15", "first_payment_date": "2026-02-15", "payment_day": 15,
            "insurance_monthly": 25, "file_fees": 100, "notes": "Taux fixe",
        })
        self.assertEqual(created.status_code, 201)
        loan = created.get_json()
        expected_monthly = budget_app._loan_annuity_monthly(10000, 4.5, 48)
        self.assertAlmostEqual(loan["monthly_payment"], expected_monthly, places=2)
        self.assertEqual((loan["loan_type"], loan["borrower_label"], loan["property_name"]), ("Voiture", "John", ""))
        self.assertEqual((loan["principal"], loan["remaining"], loan["progress"], loan["status"]), (10000, 10000, 0, "active"))
        self.assertEqual((loan["insurance_monthly"], loan["file_fees"], loan["payment_day"]), (25, 100, 15))
        self.assertEqual((loan["first_payment_date"], loan["next_due_date"], loan["planned_end_date"]),
                         ("2026-02-15", "2026-02-15", "2030-01-15"))
        self.assertEqual(loan["remaining_months"], 48)
        self.assertEqual(loan["payments"], [])
        self.assertAlmostEqual(loan["monthly_total"], expected_monthly + 25, places=2)
        self.assertGreater(loan["planned_interest"], 0)
        self.assertAlmostEqual(loan["total_cost"], loan["planned_payments"] + 25 * 48 + 100, places=2)
        first_interest = round(10000 * 4.5 / 100 / 12, 2)
        self.assertEqual(loan["expected_interest"], first_interest)
        self.assertAlmostEqual(loan["expected_capital"], round(min(10000, expected_monthly - first_interest), 2), places=2)

        # 2. Emprunt commun du foyer (immobilier), lié à un bien.
        common = self.client.post("/api/loans", json={
            "label": "Hypothèque maison", "loan_type": "Maison", "lender": "ING", "member_id": None,
            "property_id": property_id, "principal": 240000, "interest_rate": 3.2, "duration_months": 240,
            "start_date": "2025-06-01", "first_payment_date": "2025-07-01", "payment_day": 1,
            "monthly_payment": 1300, "insurance_monthly": 0, "file_fees": 0,
        })
        self.assertEqual(common.status_code, 201)
        common_loan = common.get_json()
        self.assertEqual((common_loan["borrower_label"], common_loan["member_id"]), ("Commun (foyer)", None))
        self.assertEqual(common_loan["property_name"], "Maison Thorembais")
        self.assertEqual((common_loan["monthly_payment"], common_loan["monthly_total"]), (1300, 1300))

        # 3. Liste et détail (échéancier prévisionnel amortissable).
        listed = self.client.get("/api/loans").get_json()
        self.assertEqual(len(listed), 2)
        detail = self.client.get(f"/api/loans/{loan['id']}").get_json()
        schedule = detail["schedule"]
        self.assertEqual(len(schedule), 48)
        self.assertEqual(schedule[0]["due_date"], "2026-02-15")
        self.assertEqual(schedule[0]["interest"], first_interest)
        self.assertAlmostEqual(schedule[0]["capital"], round(expected_monthly - first_interest, 2), places=2)
        self.assertEqual(schedule[-1]["due_date"], "2030-01-15")
        self.assertLessEqual(schedule[-1]["remaining"], 0.01)
        self.assertEqual([row["index"] for row in schedule], list(range(1, 49)))

        # 4. Versement : sans répartition fournie, l’application répartit (intérêts du mois puis capital).
        payment = self.client.post(f"/api/loans/{loan['id']}/payments", json={
            "date": "2026-02-15", "amount": expected_monthly + 25, "method": "Prélèvement", "note": "Mensualité février",
        })
        self.assertEqual(payment.status_code, 201)
        after_first = payment.get_json()
        self.assertEqual(len(after_first["payments"]), 1)
        recorded = after_first["payments"][0]
        self.assertEqual(recorded["interest_part"], first_interest)
        self.assertEqual(recorded["insurance_part"], 25)
        self.assertAlmostEqual(recorded["capital_part"], round(expected_monthly - first_interest, 2), places=2)
        self.assertAlmostEqual(recorded["amount"], expected_monthly + 25, places=2)
        expected_remaining = round(10000 - (expected_monthly - first_interest), 2)
        self.assertAlmostEqual(after_first["remaining"], expected_remaining, places=2)
        self.assertAlmostEqual(recorded["balance_after"], expected_remaining, places=2)
        self.assertEqual(after_first["next_due_date"], "2026-03-15")
        self.assertEqual(after_first["remaining_months"], 47)
        self.assertTrue(after_first["progress"] > 0)

        # 5. Versement avec répartition explicite ; contrôle de cohérence et du capital restant.
        explicit = self.client.post(f"/api/loans/{loan['id']}/payments", json={
            "date": "2026-03-15", "amount": 165, "capital_part": 100, "interest_part": 50,
            "insurance_part": 10, "fees_part": 5, "method": "Virement",
        })
        self.assertEqual(explicit.status_code, 201)
        after_second = explicit.get_json()
        self.assertEqual(len(after_second["payments"]), 2)
        self.assertAlmostEqual(after_second["remaining"], round(expected_remaining - 100, 2), places=2)
        self.assertEqual(after_second["paid_interest"], round(first_interest + 50, 2))
        self.assertEqual(after_second["paid_fees"], 5)

        mismatch = self.client.post(f"/api/loans/{loan['id']}/payments", json={
            "date": "2026-04-15", "amount": 200, "capital_part": 100, "interest_part": 50,
            "insurance_part": 10, "fees_part": 5,
        })
        self.assertEqual(mismatch.status_code, 400)
        self.assertIn("correspondre", mismatch.get_json()["error"])
        too_much_capital = self.client.post(f"/api/loans/{loan['id']}/payments", json={
            "date": "2026-04-15", "amount": 50000, "capital_part": 50000, "interest_part": 0,
        })
        self.assertEqual(too_much_capital.status_code, 400)
        self.assertIn("dépasse", too_much_capital.get_json()["error"])

        # 6. Modification puis suppression d’un versement.
        edited = self.client.put(f"/api/loan-payments/{recorded['id']}", json={
            "date": "2026-02-14", "amount": expected_monthly + 25, "capital_part": recorded["capital_part"],
            "interest_part": first_interest, "insurance_part": 25, "method": "Virement", "note": "Corrigé",
        })
        self.assertEqual(edited.status_code, 200)
        edited_loan = edited.get_json()
        self.assertEqual(len(edited_loan["payments"]), 2)
        first_now = next(item for item in edited_loan["payments"] if item["id"] == recorded["id"])
        self.assertEqual((first_now["date"], first_now["method"], first_now["note"]), ("2026-02-14", "Virement", "Corrigé"))

        deleted = self.client.delete(f"/api/loan-payments/{recorded['id']}")
        self.assertEqual(deleted.status_code, 200)
        deleted_loan = deleted.get_json()
        self.assertEqual(len(deleted_loan["payments"]), 1)
        # Il ne reste que le versement explicite (100 € de capital remboursé) : solde dû = 9 900 €.
        self.assertAlmostEqual(deleted_loan["remaining"], 9900.0, places=2)
        self.assertEqual(deleted_loan["paid_capital"], 100.0)
        self.assertEqual(self.client.delete(f"/api/loan-payments/{recorded['id']}").status_code, 404)

        # 7. Modification et suppression de l’emprunt.
        updated = self.client.put(f"/api/loans/{loan['id']}", json={
            "label": "Crédit voiture (assurance comprise)", "loan_type": "Voiture", "lender": "PNB Fortis",
            "member_id": member["id"], "principal": 10000, "interest_rate": 4.5, "duration_months": 48,
            "start_date": "2026-01-15", "first_payment_date": "2026-02-15", "payment_day": 15,
            "monthly_payment": expected_monthly, "insurance_monthly": 30, "file_fees": 100,
        })
        self.assertEqual(updated.status_code, 200)
        updated_loan = updated.get_json()
        self.assertEqual((updated_loan["label"], updated_loan["insurance_monthly"]), ("Crédit voiture (assurance comprise)", 30))
        self.assertEqual(len(updated_loan["payments"]), 1)
        self.assertEqual(self.client.delete(f"/api/loans/{loan['id']}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/loans/{loan['id']}").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/loans/{loan['id']}").status_code, 404)

    def test_loan_rates_zero_and_validation(self):
        member = self.client.post("/api/members", json={"name": "Claire", "relationship": "Mère"}).get_json()

        # Taux zéro : mensualité = capital / durée, aucun intérêt dans l’échéancier.
        zero = self.client.post("/api/loans", json={
            "label": "Prêt à taux zéro", "loan_type": "Travaux / Rénovation", "lender": "Organisme public",
            "principal": 1200, "interest_rate": 0, "duration_months": 12,
            "start_date": "2026-01-01", "first_payment_date": "2026-02-01",
        })
        self.assertEqual(zero.status_code, 201)
        zero_loan = zero.get_json()
        self.assertEqual(zero_loan["monthly_payment"], 100)
        self.assertEqual((zero_loan["borrower_label"], zero_loan["payment_day"]), ("Commun (foyer)", 1))
        detail = self.client.get(f"/api/loans/{zero_loan['id']}").get_json()
        self.assertEqual(len(detail["schedule"]), 12)
        self.assertTrue(all(row["interest"] == 0 for row in detail["schedule"]))
        self.assertEqual(detail["schedule"][-1]["remaining"], 0)
        self.assertEqual(detail["planned_interest"], 0)

        # Versement soldant l’emprunt : statut « Remboursé », plus de mensualité à verser.
        payment = self.client.post(f"/api/loans/{zero_loan['id']}/payments", json={
            "date": "2026-02-01", "amount": 1200,
        })
        self.assertEqual(payment.status_code, 201)
        settled = payment.get_json()
        self.assertEqual((settled["status"], settled["settled"], settled["remaining"], settled["remaining_months"]),
                         ("settled", True, 0, 0))
        self.assertEqual(settled["next_due_date"], "")

        # Validations de l’emprunt.
        base = {
            "label": "Crédit test", "loan_type": "Autre", "lender": "Banque", "principal": 5000,
            "interest_rate": 5, "duration_months": 24, "start_date": "2026-01-01",
            "first_payment_date": "2026-02-01", "monthly_payment": 250,
        }
        invalid_loans = [
            {**base, "label": ""},
            {**base, "lender": ""},
            {**base, "loan_type": "Inconnu"},
            {**base, "principal": 0},
            {**base, "principal": -100},
            {**base, "interest_rate": 150},
            {**base, "duration_months": 0},
            {**base, "duration_months": 601},
            {**base, "start_date": "2026-13-01"},
            {**base, "first_payment_date": "pas-une-date"},
            {**base, "monthly_payment": 10},  # ne couvre pas les intérêts du premier mois (20,83 €)
            {**base, "member_id": 999999},
            {**base, "property_id": 999999},
            {**base, "payment_day": 40},
        ]
        for payload in invalid_loans:
            with self.subTest(payload={k: payload[k] for k in ("label", "principal", "interest_rate", "monthly_payment")}):
                self.assertEqual(self.client.post("/api/loans", json=payload).status_code, 400)
        self.assertEqual(len(self.client.get("/api/loans").get_json()), 1)

        # Versement sur un emprunt inconnu.
        self.assertEqual(self.client.post("/api/loans/999999/payments", json={"date": "2026-02-01", "amount": 100}).status_code, 404)
        # Versement à 0 refusé.
        renewed = self.client.post("/api/loans", json={**base, "member_id": member["id"]})
        self.assertEqual(renewed.status_code, 201)
        self.assertEqual(self.client.post(f"/api/loans/{renewed.get_json()['id']}/payments", json={
            "date": "2026-02-01", "amount": 0,
        }).status_code, 400)

    def test_renting_financement_and_buyout(self):
        member = self.client.post("/api/members", json={"name": "John", "relationship": "Père"}).get_json()
        base = {
            "label": "Renting Peugeot 2008", "loan_type": "Voiture", "financing_type": "renting",
            "lender": "LeasePlan", "member_id": member["id"], "purpose": "Véhicule familial",
            "principal": 20000, "interest_rate": 6, "duration_months": 48, "residual_value": 8000,
            "start_date": "2026-01-10", "first_payment_date": "2026-02-10", "payment_day": 10,
            "insurance_monthly": 30, "file_fees": 300, "notes": "Renting financier 48 mois",
        }

        # 1. Loyer constant calculé automatiquement : montant à financer − valeur de rachat actualisée.
        created = self.client.post("/api/loans", json=base)
        self.assertEqual(created.status_code, 201)
        loan = created.get_json()
        self.assertEqual(loan["financing_type"], "renting")
        self.assertEqual(loan["residual_value"], 8000)
        self.assertEqual(loan["amortized_capital"], 12000)
        self.assertAlmostEqual(loan["monthly_payment"], 321.82, places=2)
        self.assertAlmostEqual(loan["monthly_total"], 351.82, places=2)
        self.assertEqual(loan["borrower_label"], "John")
        self.assertEqual((loan["planned_end_date"], loan["buyout_date"]), ("2030-01-10", "2030-02-10"))
        self.assertEqual((loan["remaining_months"], loan["next_due_date"]), (48, "2026-02-10"))
        self.assertEqual((loan["remaining"], loan["progress"], loan["status"], loan["settled"]), (20000, 0, "active", False))
        self.assertFalse(loan["rents_finished"])
        self.assertEqual(loan["expected_interest"], 100.0)
        self.assertAlmostEqual(loan["expected_capital"], 221.82, places=2)
        self.assertAlmostEqual(loan["planned_payments"], 15447.4, places=2)
        self.assertAlmostEqual(loan["planned_interest"], 3447.4, places=2)
        # Coût total du renting : loyers + valeur de rachat (option d’achat) + assurance + frais.
        self.assertAlmostEqual(loan["total_cost"], 25187.4, places=2)

        # 2. Échéancier : 48 loyers fixes amortissant 12 000 € puis capital restant = valeur de rachat.
        detail = self.client.get(f"/api/loans/{loan['id']}").get_json()
        schedule = detail["schedule"]
        self.assertEqual(len(schedule), 48)
        self.assertEqual(schedule[0]["due_date"], "2026-02-10")
        self.assertEqual(schedule[0]["interest"], 100.0)
        self.assertAlmostEqual(schedule[0]["capital"], 221.82, places=2)
        self.assertAlmostEqual(schedule[0]["remaining"], 19778.18, places=2)
        self.assertEqual(schedule[-1]["due_date"], "2030-01-10")
        self.assertEqual(schedule[-1]["remaining"], 8000)
        self.assertAlmostEqual(schedule[-1]["payment"], 321.86, places=2)
        self.assertAlmostEqual(sum(row["capital"] for row in schedule), 12000.0, places=2)

        # 3. Versement d’un loyer : répartition automatique (intérêts du mois puis capital).
        payment = self.client.post(f"/api/loans/{loan['id']}/payments", json={
            "date": "2026-02-10", "amount": 351.82, "method": "Prélèvement", "note": "Loyer février",
        })
        self.assertEqual(payment.status_code, 201)
        after_first = payment.get_json()
        recorded = after_first["payments"][0]
        self.assertEqual(recorded["interest_part"], 100.0)
        self.assertEqual(recorded["insurance_part"], 30)
        self.assertAlmostEqual(recorded["capital_part"], 221.82, places=2)
        self.assertAlmostEqual(after_first["remaining"], 19778.18, places=2)
        self.assertEqual(after_first["remaining_months"], 47)
        self.assertEqual(after_first["next_due_date"], "2026-03-10")
        self.assertAlmostEqual(after_first["progress"], 1.8, places=1)

        # 4. Remboursement anticipé du capital amortissable : il ne reste que la valeur de rachat.
        early = self.client.post(f"/api/loans/{loan['id']}/payments", json={
            "date": "2026-03-10", "amount": 11778.18, "capital_part": 11778.18,
            "interest_part": 0, "insurance_part": 0, "fees_part": 0, "method": "Virement",
            "note": "Solde du capital amorti",
        })
        self.assertEqual(early.status_code, 201)
        after_early = early.get_json()
        self.assertAlmostEqual(after_early["remaining"], 8000, places=2)
        self.assertEqual(after_early["remaining_months"], 0)
        self.assertEqual((after_early["next_due_date"], after_early["status"], after_early["settled"]), ("", "active", False))
        self.assertTrue(after_early["rents_finished"])
        self.assertEqual((after_early["expected_interest"], after_early["expected_capital"]), (0, 8000))
        self.assertAlmostEqual(after_early["progress"], 100, places=1)

        # 5. Levée de l’option d’achat : la valeur de rachat est affectée au capital, sans intérêts.
        buyout = self.client.post(f"/api/loans/{loan['id']}/payments", json={
            "date": "2030-02-10", "amount": 8000, "capital_part": 8000, "interest_part": 0,
            "insurance_part": 0, "fees_part": 0, "method": "Virement", "note": "Levée d’option d’achat",
        })
        self.assertEqual(buyout.status_code, 201)
        settled = buyout.get_json()
        self.assertEqual((settled["remaining"], settled["status"], settled["settled"]), (0, "settled", True))
        self.assertFalse(settled["rents_finished"])
        self.assertEqual(settled["paid_capital"], 20000.0)

        # 6. Renting à taux zéro : loyer = (montant à financer − valeur de rachat) ÷ durée.
        zero = self.client.post("/api/loans", json={
            **base, "label": "Renting électrique taux zéro", "interest_rate": 0,
            "principal": 12000, "duration_months": 48, "residual_value": 6000,
            "insurance_monthly": 0, "file_fees": 0,
        })
        self.assertEqual(zero.status_code, 201)
        zero_loan = zero.get_json()
        self.assertEqual(zero_loan["monthly_payment"], 125)
        self.assertAlmostEqual(zero_loan["total_cost"], 12000, places=2)
        zero_detail = self.client.get(f"/api/loans/{zero_loan['id']}").get_json()
        self.assertEqual(len(zero_detail["schedule"]), 48)
        self.assertTrue(all(row["interest"] == 0 for row in zero_detail["schedule"]))
        self.assertEqual(zero_detail["schedule"][-1]["remaining"], 6000)
        self.assertEqual(zero_detail["schedule"][-1]["capital"], 125)

        # 7. Validations propres au renting financier.
        invalid_renting = [
            ({**base, "loan_type": "Maison"}, "véhicules"),
            ({**base, "financing_type": "inconnu"}, "financement"),
            ({**base, "duration_months": 61}, "60"),
            ({**base, "duration_months": 0}, "60"),
            ({**base, "residual_value": 0}, "valeur de rachat"),
            ({**base, "residual_value": None}, "valeur de rachat"),
            ({**base, "residual_value": 20000}, "valeur de rachat"),
            ({**base, "residual_value": 25000}, "valeur de rachat"),
            ({**base, "monthly_payment": 50}, "loyer"),  # ne couvre pas les intérêts du premier mois (100 €)
        ]
        for payload, expected in invalid_renting:
            with self.subTest(payload=payload):
                response = self.client.post("/api/loans", json=payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn(expected, response.get_json()["error"].lower())
        self.assertEqual(len(self.client.get("/api/loans").get_json()), 2)

    def test_renting_first_rent_htva_and_vat_ttc(self):
        # Renting : premier loyer, montants hors TVA, loyer proposé HTVA et TVAC (information).
        base = {
            "label": "Renting Citadine", "loan_type": "Voiture", "financing_type": "renting",
            "lender": "LeasePlan", "principal": 20000, "interest_rate": 6, "duration_months": 48,
            "residual_value": 8000, "start_date": "2026-01-10", "first_payment_date": "2026-02-10",
            "payment_day": 10, "insurance_monthly": 0, "file_fees": 0,
        }

        # 1. Premier loyer majoré et TVA : le premier loyer est hors capital (apport), les loyers
        # mensuels amortissent donc tout le montant à financer hors valeur de rachat sur durée − 1.
        created = self.client.post("/api/loans", json={
            **base, "first_rent": 3000, "vat_rate": 21,
        })
        self.assertEqual(created.status_code, 201)
        loan = created.get_json()
        self.assertEqual((loan["first_rent"], loan["vat_rate"]), (3000, 21))
        self.assertAlmostEqual(loan["monthly_payment"], 327.13, places=2)  # 20 000 − 8 000 sur 47 loyers
        self.assertEqual(loan["first_payment"], 3000)
        self.assertEqual(loan["first_payment_ttc"], 3630)
        self.assertAlmostEqual(loan["monthly_ttc"], round(327.13 * 1.21, 2), places=2)
        self.assertAlmostEqual(loan["residual_ttc"], 9680, places=2)
        self.assertEqual(loan["next_payment"], 3000)
        # La TVA n’entre pas dans l’amortissement : coût total HTVA + TVA = coût TVAC.
        self.assertAlmostEqual(loan["total_cost_ttc"], round(loan["total_cost"] + loan["total_vat"], 2), places=2)
        self.assertGreater(loan["total_vat"], 0)

        # 2. Échéancier : 1er loyer (apport hors capital) en tête, loyers ensuite ; le capital reste
        # entier après le premier loyer et n’est amorti que par les loyers mensuels.
        detail = self.client.get(f"/api/loans/{loan['id']}").get_json()
        schedule = detail["schedule"]
        self.assertEqual(len(schedule), 48)
        self.assertEqual(schedule[0]["label"], "1er loyer")
        self.assertEqual(schedule[0]["payment"], 3000)
        self.assertEqual(schedule[0]["interest"], 0.0)
        self.assertEqual(schedule[0]["capital"], 0.0)
        self.assertEqual(schedule[0]["remaining"], 20000.0)
        self.assertEqual(schedule[0]["vat"], 630)
        self.assertEqual(schedule[0]["payment_ttc"], 3630)
        self.assertEqual(schedule[1]["label"], "Loyer")
        self.assertAlmostEqual(schedule[1]["payment"], 327.13, places=2)
        self.assertEqual(schedule[1]["interest"], 100.0)
        self.assertEqual(schedule[1]["capital"], 227.13)
        self.assertAlmostEqual(schedule[1]["payment_ttc"], round(327.13 * 1.21, 2), places=2)
        self.assertEqual(schedule[-1]["remaining"], 8000)
        self.assertAlmostEqual(sum(row["capital"] for row in schedule), 12000, places=2)
        self.assertAlmostEqual(sum(row["payment"] for row in schedule), detail["planned_payments"], places=2)
        # La somme des loyers TVAC est bien loyers + TVA.
        self.assertAlmostEqual(
            sum(row["payment_ttc"] for row in schedule),
            round(sum(row["payment"] for row in schedule) + sum(row["vat"] for row in schedule), 2),
            places=2,
        )

        # 3. Après le premier loyer (apport), le capital restant est toujours entier :
        # la prochaine échéance est le loyer mensuel.
        paid = self.client.post(f"/api/loans/{loan['id']}/payments", json={
            "date": "2026-02-10", "amount": 3000, "method": "Virement",
        })
        self.assertEqual(paid.status_code, 201)
        after_first = paid.get_json()
        self.assertEqual(after_first["paid_rent"], 3000)
        self.assertEqual(after_first["paid_capital"], 0)
        self.assertEqual(after_first["remaining"], 20000)
        self.assertEqual(after_first["remaining_months"], 47)
        self.assertAlmostEqual(after_first["next_payment"], 327.13, places=2)
        self.assertEqual(after_first["expected_interest"], 100.0)
        self.assertAlmostEqual(after_first["expected_capital"], 227.13, places=2)

        # 4. Modification : retirer le premier loyer et la TVA revient au calcul classique.
        updated = self.client.put(f"/api/loans/{loan['id']}", json={
            **base, "first_rent": 0, "vat_rate": 0,
        })
        self.assertEqual(updated.status_code, 200)
        plain = updated.get_json()
        self.assertEqual((plain["first_rent"], plain["vat_rate"]), (0, 0))
        self.assertAlmostEqual(plain["monthly_payment"], 321.82, places=2)
        self.assertEqual(plain["first_payment"], 321.82)
        self.assertEqual(plain["monthly_ttc"], plain["monthly_payment"])
        plain_schedule = self.client.get(f"/api/loans/{loan['id']}").get_json()["schedule"]
        self.assertEqual(plain_schedule[0]["label"], "Loyer")
        self.assertEqual(plain_schedule[0]["vat"], 0)

        # 5. Taux zéro avec premier loyer hors capital : loyer = (montant − rachat) ÷ (durée − 1).
        zero = self.client.post("/api/loans", json={
            **base, "label": "Renting taux zéro", "interest_rate": 0, "principal": 12000,
            "residual_value": 6000, "duration_months": 48, "first_rent": 1500, "vat_rate": 21,
        })
        self.assertEqual(zero.status_code, 201)
        self.assertEqual(zero.get_json()["monthly_payment"], 127.66)  # (12 000 − 6 000) ÷ 47
        self.assertEqual(zero.get_json()["first_rent"], 1500)

        # 6. Validations propres au premier loyer et à la TVA.
        invalid = [
            ({**base, "first_rent": -10}, "premier loyer"),
            ({**base, "first_rent": 20000000}, "premier loyer"),
            ({**base, "first_rent": 3000, "duration_months": 1}, "2 mois"),
            ({**base, "first_rent": 3000, "monthly_payment": 20}, "loyer"),  # ne couvre pas les intérêts (100 €)
            ({**base, "vat_rate": 31}, "tva"),
            ({**base, "vat_rate": -1}, "tva"),
        ]
        for payload, expected in invalid:
            with self.subTest(payload={k: payload.get(k) for k in ("first_rent", "monthly_payment", "vat_rate")}):
                response = self.client.post("/api/loans", json=payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn(expected, response.get_json()["error"].lower())

        # 7. L’interface propose le premier loyer et la TVA, et l’échéancier a un en-tête dynamique.
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('name="first_rent"', page)
        self.assertIn('name="vat_rate"', page)
        self.assertIn('id="loanScheduleHead"', page)
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("loanVatAmount", script)
        self.assertIn("loan-first-rent-tag", script)

    def test_renting_rate_from_rent_taux_formula_and_split(self):
        # Renting : le taux annuel est déduit du loyer par la formule TAUX d’Excel
        # (=TAUX(nb de loyers; loyer; montant à financer; −valeur de rachat) × 12) et la part
        # d’intérêts diminue de mois en mois tandis que la part de capital augmente.
        base = {
            "label": "Renting TAUX", "loan_type": "Voiture", "financing_type": "renting",
            "lender": "LeasePlan", "principal": 20000, "duration_months": 48,
            "residual_value": 8000, "first_rent": 3000, "vat_rate": 21,
            "start_date": "2026-01-10", "first_payment_date": "2026-02-10",
            "payment_day": 10, "insurance_monthly": 0, "file_fees": 0,
        }
        created = self.client.post("/api/loans", json={**base, "monthly_payment": 400})
        self.assertEqual(created.status_code, 201)
        loan = created.get_json()
        # 47 loyers mensuels (le premier loyer est hors capital), 400 €, capital 20 000 €, rachat 8 000 €.
        self.assertAlmostEqual(loan["implied_rate"], 11.9001, places=4)
        self.assertAlmostEqual(loan["interest_rate"], 11.9001, places=4)
        # Le taux déduit redonne exactement le loyer du contrat.
        self.assertAlmostEqual(
            budget_app._loan_renting_payment(20000, loan["interest_rate"], 48, 8000, 3000), 400.0, places=2
        )
        detail = self.client.get(f"/api/loans/{loan['id']}").get_json()
        schedule = detail["schedule"]
        rents = [row for row in schedule if row["label"] == "Loyer"]
        self.assertEqual(len(rents), 47)
        # 1er loyer mensuel : intérêts sur le capital entier (20 000 € × 0,9917 %), puis la part
        # d’intérêts baisse et la part de capital monte à chaque échéance.
        self.assertEqual((rents[0]["interest"], rents[0]["capital"]), (198.34, 201.66))
        for previous, current in zip(rents, rents[1:]):
            self.assertGreaterEqual(previous["interest"], current["interest"])
            self.assertLessEqual(previous["capital"], current["capital"])
        self.assertLess(rents[-1]["interest"], rents[0]["interest"])
        self.assertGreater(rents[-1]["capital"], rents[0]["capital"])
        self.assertEqual(schedule[-1]["remaining"], 8000)
        self.assertAlmostEqual(sum(row["capital"] for row in rents), 12000, places=2)
        # Intérêts totaux = loyers versés − capital amorti (le premier loyer, apport, n’y entre pas).
        self.assertAlmostEqual(
            sum(row["interest"] for row in rents),
            round(sum(row["payment"] for row in rents) - 12000, 2), places=2,
        )
        self.assertAlmostEqual(detail["planned_interest"], sum(row["interest"] for row in rents), places=2)
        # Sans premier loyer distinct : la formule porte sur les 48 loyers.
        plain = self.client.post("/api/loans", json={
            **base, "label": "Renting sans 1er loyer", "first_rent": 0, "monthly_payment": 400,
        }).get_json()
        self.assertAlmostEqual(
            budget_app._loan_renting_payment(20000, plain["interest_rate"], 48, 8000, 0), 400.0, places=2
        )
        # Un loyer qui ne couvre pas le capital au taux 0 % est refusé.
        too_low = self.client.post("/api/loans", json={**base, "monthly_payment": 20})
        self.assertEqual(too_low.status_code, 400)
        self.assertIn("loyer", too_low.get_json()["error"].lower())
        # L’interface présente la formule TAUX et la répartition intérêts / capital.
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="loanRateHelp"', page)
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("loanImpliedRate", script)
        self.assertIn("loanRentingSplit", script)

    def test_auto_recurring_empty_month_creates_pending_and_validation_counts_totals(self):
        today = budget_app.date.today()
        year_now, month_now = today.year, today.month
        salary = self.client.post("/api/recurring", json={
            "kind": "income", "label": "Salaire mensuel", "category": "Salaire",
            "amount": 2500, "day": 1, "auto": True,
        })
        self.assertEqual(salary.status_code, 201)
        rent = self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Loyer", "category": "Logement",
            "amount": 800, "day": 3, "auto": True,
        })
        self.assertEqual(rent.status_code, 201)

        run = self.client.post("/api/recurring/auto-run", json={"year": year_now, "month": month_now})
        self.assertEqual(run.status_code, 200)
        body = run.get_json()
        self.assertEqual((body["created"], body["pending_created"]), (2, 2))

        listed = self.client.get(f"/api/transactions?year={year_now}&month={month_now}").get_json()
        self.assertEqual(len(listed), 2)
        self.assertTrue(all(item["validated"] == 0 for item in listed))

        # Tant qu’elles restent à valider, elles ne sont pas comptées.
        summary = self.client.get(f"/api/month-summary?year={year_now}&month={month_now}").get_json()
        self.assertEqual((summary["income"], summary["expense"], summary["balance"]), (0, 0, 0))
        dashboard = self.client.get(f"/api/dashboard?year={year_now}&period=month&month={month_now}").get_json()
        self.assertEqual((dashboard["net_income"], dashboard["net_expense"]), (0, 0))

        # Modifier une occurrence en attente ne la valide pas.
        salary_row = next(item for item in listed if item["label"] == "Salaire mensuel")
        edited = self.client.put(f"/api/transactions/{salary_row['id']}", json={
            "kind": "income", "label": "Salaire mensuel", "date": salary_row["date"],
            "amount": 2600, "origin": "Employeur", "member": "", "notes": "Prime incluse",
            "allocations": [{"category": "Salaire", "amount": 2600}],
        })
        self.assertEqual(edited.status_code, 200)
        self.assertEqual((edited.get_json()["amount"], edited.get_json()["validated"]), (2600, 0))
        summary = self.client.get(f"/api/month-summary?year={year_now}&month={month_now}").get_json()
        self.assertEqual(summary["income"], 0)

        # Validation : l’opération entre dans les totaux.
        validated = self.client.post(f"/api/transactions/{salary_row['id']}/validate")
        self.assertEqual(validated.status_code, 200)
        self.assertEqual(validated.get_json()["validated"], 1)
        summary = self.client.get(f"/api/month-summary?year={year_now}&month={month_now}").get_json()
        self.assertEqual((summary["income"], summary["expense"]), (2600, 0))
        dashboard = self.client.get(f"/api/dashboard?year={year_now}&period=month&month={month_now}").get_json()
        self.assertEqual(dashboard["net_income"], 2600)

        rent_row = next(item for item in listed if item["label"] == "Loyer")
        self.assertEqual(self.client.post(f"/api/transactions/{rent_row['id']}/validate").status_code, 200)
        summary = self.client.get(f"/api/month-summary?year={year_now}&month={month_now}").get_json()
        self.assertEqual((summary["income"], summary["expense"], summary["balance"]), (2600, 800, 1800))

    def test_transaction_can_be_edited(self):
        today = budget_app.date.today()
        year_now, month_now = today.year, today.month
        created = self.client.post("/api/transactions", json={
            "date": f"{year_now}-{month_now:02d}-05", "kind": "expense", "label": "Courses",
            "origin": "Colruyt", "amount": 100,
            "allocations": [{"category": "Courses", "amount": 60}, {"category": "Famille", "amount": 40}],
        })
        self.assertEqual(created.status_code, 201)
        tx = created.get_json()

        edited = self.client.put(f"/api/transactions/{tx['id']}", json={
            "kind": "income", "label": "Remboursement", "date": f"{year_now}-{month_now:02d}-07",
            "amount": 120, "origin": "Mutuelle", "member": "", "notes": "Correction",
            "allocations": [{"category": "Santé", "amount": 120}],
        })
        self.assertEqual(edited.status_code, 200)
        body = edited.get_json()
        self.assertEqual(
            (body["kind"], body["label"], body["amount"], body["origin"], body["notes"]),
            ("income", "Remboursement", 120, "Mutuelle", "Correction"),
        )
        self.assertEqual(
            (body["date"], body["allocations"]),
            (f"{year_now}-{month_now:02d}-07", [{"category": "Santé", "amount": 120}]),
        )
        listed = self.client.get(f"/api/transactions?year={year_now}&month={month_now}").get_json()
        self.assertEqual([item["label"] for item in listed], ["Remboursement"])

        # Ventilation incohérente refusée, opération inchangée.
        bad = self.client.put(f"/api/transactions/{tx['id']}", json={
            "kind": "income", "label": "Remboursement", "date": f"{year_now}-{month_now:02d}-07",
            "amount": 120, "allocations": [{"category": "Santé", "amount": 100}],
        })
        self.assertEqual(bad.status_code, 400)
        still = self.client.get(f"/api/transactions?year={year_now}&month={month_now}").get_json()[0]
        self.assertEqual(still["amount"], 120)
        self.assertEqual(self.client.put("/api/transactions/999999", json={
            "kind": "expense", "label": "Absente", "date": f"{year_now}-{month_now:02d}-01", "amount": 10,
        }).status_code, 404)

        # Un transfert existant peut aussi être corrigé.
        member = self.client.post("/api/members", json={"name": "Alex", "relationship": "Père"}).get_json()["id"]
        a = self.client.post("/api/savings", json={
            "name": "Courant", "account_type": "Compte courant", "member_id": member, "balance": 100,
        }).get_json()
        b = self.client.post("/api/savings", json={
            "name": "Épargne", "account_type": "Épargne", "member_id": member, "balance": 100,
        }).get_json()
        transfer = self.client.post("/api/transactions", json={
            "date": f"{year_now}-{month_now:02d}-03", "kind": "transfer", "label": "Épargne mensuelle",
            "amount": 50, "account_id": a["id"], "transfer_account_id": b["id"],
        })
        self.assertEqual(transfer.status_code, 201)
        transfer_id = transfer.get_json()["id"]
        changed = self.client.put(f"/api/transactions/{transfer_id}", json={
            "kind": "transfer", "label": "Épargne corrigée", "date": f"{year_now}-{month_now:02d}-04",
            "amount": 75, "member": "Alex", "notes": "Ajusté",
            "account_id": a["id"], "transfer_account_id": b["id"],
        })
        self.assertEqual(changed.status_code, 200)
        self.assertEqual((changed.get_json()["label"], changed.get_json()["amount"]), ("Épargne corrigée", 75))

    def test_pivot_day_and_next_month_imputation(self):
        year = 2026
        previous_year = year - 1

        # L’interface propose le réglage et l’option du formulaire d’opération.
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="pivotDay"', page)
        self.assertIn('name="next_month"', page)
        self.assertIn("À imputer au mois suivant", page)

        # Par défaut, le jour pivot est le 1er : le mois reste calendaire.
        settings = self.client.get("/api/settings").get_json()
        self.assertEqual(settings["pivot_day"], 1)

        # Le gestionnaire choisit le 25 comme début de son mois budgétaire.
        saved = self.client.put("/api/settings", json={"pivot_day": 25})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.get_json()["pivot_day"], 25)

        before_pivot = self.client.post("/api/transactions", json={
            "date": f"{year}-01-10", "kind": "expense", "label": "Avant pivot",
            "amount": 100, "allocations": [{"category": "Courses", "amount": 100}],
        })
        self.assertEqual(before_pivot.status_code, 201)
        self.assertEqual(before_pivot.get_json()["imputation_month"], f"{previous_year}-12")

        at_pivot = self.client.post("/api/transactions", json={
            "date": f"{year}-01-25", "kind": "expense", "label": "Au pivot",
            "amount": 200, "allocations": [{"category": "Logement", "amount": 200}],
        })
        self.assertEqual(at_pivot.status_code, 201)
        self.assertEqual(at_pivot.get_json()["imputation_month"], f"{year}-01")

        # La liste et le bilan suivent le mois d’imputation, pas le mois calendaire.
        december = self.client.get(f"/api/transactions?year={previous_year}&month=12").get_json()
        self.assertEqual([item["label"] for item in december], ["Avant pivot"])
        january = self.client.get(f"/api/transactions?year={year}&month=1").get_json()
        self.assertEqual([item["label"] for item in january], ["Au pivot"])
        summary_december = self.client.get(f"/api/month-summary?year={previous_year}&month=12").get_json()
        self.assertEqual(summary_december["expense"], 100)
        summary_january = self.client.get(f"/api/month-summary?year={year}&month=1").get_json()
        self.assertEqual(summary_january["expense"], 200)
        dashboard_december = self.client.get(f"/api/dashboard?year={previous_year}&period=month&month=12").get_json()
        self.assertEqual(dashboard_december["net_expense"], 100)

        # Option « à imputer au mois suivant » : la date du 10 janvier reste dans janvier.
        next_month = self.client.post("/api/transactions", json={
            "date": f"{year}-01-10", "kind": "income", "label": "Salaire anticipé",
            "amount": 2500, "next_month": True,
            "allocations": [{"category": "Salaire", "amount": 2500}],
        })
        self.assertEqual(next_month.status_code, 201)
        self.assertEqual(next_month.get_json()["imputation_month"], f"{year}-01")
        self.assertEqual(next_month.get_json()["next_month"], 1)

        # Modifier l’opération permet d’activer ou de retirer l’option.
        transaction_id = before_pivot.get_json()["id"]
        edited = self.client.put(f"/api/transactions/{transaction_id}", json={
            "kind": "expense", "label": "Avant pivot", "date": f"{year}-01-10", "amount": 100,
            "next_month": True, "allocations": [{"category": "Courses", "amount": 100}],
        })
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.get_json()["imputation_month"], f"{year}-01")
        reverted = self.client.put(f"/api/transactions/{transaction_id}", json={
            "kind": "expense", "label": "Avant pivot", "date": f"{year}-01-10", "amount": 100,
            "next_month": False, "allocations": [{"category": "Courses", "amount": 100}],
        })
        self.assertEqual(reverted.get_json()["imputation_month"], f"{previous_year}-12")

        # Un transfert interne suit la même règle.
        member = self.client.post("/api/members", json={"name": "Léa", "relationship": "Mère"}).get_json()["id"]
        courant = self.client.post("/api/savings", json={
            "name": "Courant pivot", "account_type": "Compte courant", "member_id": member, "balance": 100,
        }).get_json()
        epargne = self.client.post("/api/savings", json={
            "name": "Épargne pivot", "account_type": "Épargne", "member_id": member, "balance": 100,
        }).get_json()
        transfer = self.client.post("/api/transactions", json={
            "date": f"{year}-01-10", "kind": "transfer", "label": "Transfert avant pivot", "amount": 50,
            "account_id": courant["id"], "transfer_account_id": epargne["id"], "next_month": True,
        })
        self.assertEqual(transfer.status_code, 201)
        self.assertEqual(transfer.get_json()["imputation_month"], f"{year}-01")

        # Une récurrence générée le 5 est imputée au mois précédent avec le pivot au 25.
        self.assertEqual(self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Loyer récurrent", "category": "Logement",
            "amount": 700, "day": 5, "auto": False,
        }).status_code, 201)
        generated = self.client.post("/api/recurring/generate", json={"year": year, "month": 2})
        self.assertEqual(generated.status_code, 200)
        loyer = next(item for item in self.client.get(f"/api/transactions?year={year}&month=1").get_json()
                     if item["label"] == "Loyer récurrent")
        self.assertEqual(loyer["imputation_month"], f"{year}-01")
        self.assertEqual(loyer["date"], f"{year}-02-05")

        # Changer le jour pivot ne réimpute JAMAIS les opérations existantes :
        # chacune conserve le mois d’imputation qui lui a été attribué.
        reset = self.client.put("/api/settings", json={"pivot_day": 1})
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(reset.get_json()["pivot_day"], 1)
        december_after_reset = self.client.get(f"/api/transactions?year={previous_year}&month=12").get_json()
        self.assertEqual([item["label"] for item in december_after_reset], ["Avant pivot"])
        january_after_reset = self.client.get(f"/api/transactions?year={year}&month=1").get_json()
        labels = {item["label"] for item in january_after_reset}
        self.assertIn("Loyer récurrent", labels)
        self.assertIn("Transfert avant pivot", labels)
        self.assertIn("Salaire anticipé", labels)
        february_after_reset = self.client.get(f"/api/transactions?year={year}&month=2").get_json()
        self.assertEqual([item["label"] for item in february_after_reset], [])

        # Les opérations créées après le retour au 1er suivent à nouveau le mois calendaire.
        after_reset = self.client.post("/api/transactions", json={
            "date": f"{year}-02-05", "kind": "expense", "label": "Après retour au 1er",
            "amount": 30, "allocations": [{"category": "Courses", "amount": 30}],
        })
        self.assertEqual(after_reset.status_code, 201)
        self.assertEqual(after_reset.get_json()["imputation_month"], f"{year}-02")
        february_after_reset = self.client.get(f"/api/transactions?year={year}&month=2").get_json()
        self.assertEqual([item["label"] for item in february_after_reset], ["Après retour au 1er"])

        # Un jour pivot invalide est refusé sans modifier le réglage.
        for invalid in (0, 32, "jour", True, None):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.client.put("/api/settings", json={"pivot_day": invalid}).status_code, 400)
                self.assertEqual(self.client.get("/api/settings").get_json()["pivot_day"], 1)

    def test_current_month_follows_pivot_day(self):
        # Règle du mois en cours selon le jour pivot (calcul pur, sans toucher à la base).
        self.assertEqual(budget_app._budget_current_period(budget_app.date(2026, 12, 24), 25), (2026, 12))
        self.assertEqual(budget_app._budget_current_period(budget_app.date(2026, 12, 25), 25), (2027, 1))
        self.assertEqual(budget_app._budget_current_period(budget_app.date(2026, 12, 31), 25), (2027, 1))
        self.assertEqual(budget_app._budget_current_period(budget_app.date(2026, 1, 24), 25), (2026, 1))
        self.assertEqual(budget_app._budget_current_period(budget_app.date(2026, 1, 25), 25), (2026, 2))
        self.assertEqual(budget_app._budget_current_period(budget_app.date(2026, 6, 30), 31), (2026, 6))
        self.assertEqual(budget_app._budget_current_period(budget_app.date(2026, 7, 31), 31), (2026, 8))
        # Jour pivot = 1 : le mois en cours reste toujours le mois calendaire.
        for day in (1, 10, 28, 31):
            self.assertEqual(budget_app._budget_current_period(budget_app.date(2026, 3, day), 1), (2026, 3))

        # API : avec un pivot au 25, le 25 décembre 2026 le mois en cours est janvier 2027.
        self.assertEqual(self.client.put("/api/settings", json={"pivot_day": 25}).status_code, 200)
        self.assertEqual(self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Assurance habitation", "category": "Assurances",
            "amount": 60, "day": 15, "auto": True,
        }).status_code, 201)
        with patch.object(budget_app, "_current_period", return_value=(2027, 1)):
            bootstrap = self.client.get("/api/bootstrap").get_json()
            self.assertEqual(bootstrap["current"], {"year": 2027, "month": 1})
            self.assertEqual(bootstrap["pivot_day"], 25)
            # Le bilan sans mois précisé porte sur le mois en cours calculé (janvier 2027).
            summary = self.client.get("/api/month-summary").get_json()
            self.assertEqual((summary["year"], summary["month"]), (2027, 1))
            self.assertTrue(summary["is_current_month"])
            self.assertEqual(summary["current_period"], {"year": 2027, "month": 1})
            self.assertFalse(self.client.get("/api/month-summary?year=2026&month=12").get_json()["is_current_month"])
            # Génération des récurrences : janvier 2027 est le mois en cours, février est futur.
            self.assertEqual(self.client.post("/api/recurring/generate", json={"year": 2027, "month": 1}).status_code, 200)
            self.assertEqual(self.client.post("/api/recurring/generate", json={"year": 2027, "month": 2}).status_code, 400)
            # Auto-génération sans mois précisé : elle vise le mois en cours.
            auto = self.client.post("/api/recurring/auto-run", json={}).get_json()
            self.assertEqual(auto["current_period"], {"year": 2027, "month": 1})
            # Préparer le mois suivant prépare février 2027.
            prepared = self.client.post("/api/recurring/prepare-next-month").get_json()
            self.assertEqual((prepared["year"], prepared["month"], prepared["period"]), (2027, 2, "2027-02"))

        # La synchronisation du solde d’un compte des opérations suit le mois en cours calculé.
        account = self.client.post("/api/savings", json={
            "name": "Compte pivot", "account_type": "Compte courant", "member_id": None,
            "balance": 100, "operations_account": True,
        }).get_json()
        self.assertEqual(self.client.put("/api/savings/operations", json={"ids": [account["id"]]}).status_code, 200)
        with patch.object(budget_app, "_current_period", return_value=(2027, 1)):
            self.assertEqual(self.client.post("/api/transactions", json={
                "date": "2027-01-25", "kind": "income", "label": "Salaire pivot", "amount": 500,
                "allocations": [{"category": "Salaire", "amount": 500}],
            }).status_code, 201)
            synced = self.client.post(f"/api/savings/{account['id']}/sync-balance")
            self.assertEqual(synced.status_code, 200)
            self.assertEqual(synced.get_json()["month"], {"year": 2027, "month": 1})
            self.assertEqual(synced.get_json()["balance"], 500)

        # L’interface calcule le mois en cours avec le jour pivot.
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("function pivotDayValue", script)
        self.assertIn("pivotDay", script)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("Le <strong>mois en cours</strong> suit ce jour pivot", page)

    def test_next_month_imputation_is_pending_until_validated(self):
        today = budget_app.date.today()
        year_now, month_now = today.year, today.month
        next_year, next_month = self.next_month(year_now, month_now)
        next_key = f"{next_year}-{next_month:02d}"

        # Une opération du mois en cours est validée d’office.
        current_month_date = f"{year_now}-{month_now:02d}-05"
        current_op = self.client.post("/api/transactions", json={
            "date": current_month_date, "kind": "expense", "label": "Dépense du mois",
            "amount": 40, "allocations": [{"category": "Courses", "amount": 40}],
        })
        self.assertEqual(current_op.status_code, 201)
        self.assertEqual(current_op.get_json()["validated"], 1)

        # Un montant « à imputer au mois suivant » arrive dans le mois suivant en
        # statut « à valider » : il n’est pas compté dans les totaux tant qu’il n’est
        # pas confirmé par l’utilisateur (bouton ✓).
        next_op = self.client.post("/api/transactions", json={
            "date": current_month_date, "kind": "expense", "label": "Prime imputée au mois suivant",
            "amount": 120, "next_month": True,
            "allocations": [{"category": "Assurances", "amount": 120}],
        })
        self.assertEqual(next_op.status_code, 201)
        created = next_op.get_json()
        self.assertEqual(created["imputation_month"], next_key)
        self.assertEqual((created["validated"], created["next_month"]), (0, 1))

        # Le mois suivant liste l’opération, mais son bilan l’exclut encore.
        listed = self.client.get(f"/api/transactions?year={next_year}&month={next_month}").get_json()
        pending = next(item for item in listed if item["label"] == "Prime imputée au mois suivant")
        self.assertEqual(pending["validated"], 0)
        summary = self.client.get(f"/api/month-summary?year={next_year}&month={next_month}").get_json()
        self.assertEqual(summary["expense"], 0)
        dashboard = self.client.get(f"/api/dashboard?year={next_year}&period=month&month={next_month}").get_json()
        self.assertEqual(dashboard["net_expense"], 0)

        # Modifier l’opération en attente ne la valide pas.
        edited = self.client.put(f"/api/transactions/{created['id']}", json={
            "kind": "expense", "label": "Prime imputée au mois suivant", "date": current_month_date,
            "amount": 150, "next_month": True,
            "allocations": [{"category": "Assurances", "amount": 150}],
        })
        self.assertEqual(edited.status_code, 200)
        self.assertEqual((edited.get_json()["amount"], edited.get_json()["validated"]), (150, 0))

        # La validation par l’utilisateur fait entrer l’opération dans les totaux.
        validated = self.client.post(f"/api/transactions/{created['id']}/validate")
        self.assertEqual(validated.status_code, 200)
        self.assertEqual(validated.get_json()["validated"], 1)
        summary = self.client.get(f"/api/month-summary?year={next_year}&month={next_month}").get_json()
        self.assertEqual(summary["expense"], 150)
        dashboard = self.client.get(f"/api/dashboard?year={next_year}&period=month&month={next_month}").get_json()
        self.assertEqual(dashboard["net_expense"], 150)

        # Un transfert « à imputer au mois suivant » reste à valider et ne bouge les
        # soldes qu’à sa validation.
        def create_savings(payload):
            response = self.client.post("/api/savings", json=payload)
            self.assertEqual(response.status_code, 201)
            return response.get_json()

        courant = create_savings({"name": "Courant mois suivant", "account_type": "Compte courant",
                                  "member_id": None, "balance": 1000})
        epargne = create_savings({"name": "Épargne mois suivant", "account_type": "Épargne",
                                  "member_id": None, "balance": 500})
        transfer = self.client.post("/api/transactions", json={
            "date": current_month_date, "kind": "transfer", "label": "Épargne du mois suivant",
            "amount": 200, "next_month": True,
            "account_id": courant["id"], "transfer_account_id": epargne["id"],
        })
        self.assertEqual(transfer.status_code, 201)
        transfer_body = transfer.get_json()
        self.assertEqual((transfer_body["imputation_month"], transfer_body["validated"]), (next_key, 0))

        def balances():
            stored = {item["id"]: round(float(item["balance"]), 2) for item in self.client.get("/api/savings").get_json()}
            return stored[courant["id"]], stored[epargne["id"]]

        self.assertEqual(balances(), (1000.0, 500.0))
        self.assertEqual(self.client.post(f"/api/transactions/{transfer_body['id']}/validate").status_code, 200)
        self.assertEqual(balances(), (800.0, 700.0))

        # La case « À imputer au mois suivant » suffit à créer l’opération « à valider »,
        # même si le mois visé n’est pas postérieur au mois en cours.
        prev_year, prev_month = (year_now, month_now - 1) if month_now > 1 else (year_now - 1, 12)
        flagged = self.client.post("/api/transactions", json={
            "date": f"{prev_year}-{prev_month:02d}-10", "kind": "expense", "label": "Décalée manuellement",
            "amount": 30, "next_month": True,
            "allocations": [{"category": "Autre", "amount": 30}],
        })
        self.assertEqual(flagged.status_code, 201)
        self.assertEqual(flagged.get_json()["validated"], 0)
        # Sans la case et dans un mois passé, l’opération reste validée d’office.
        unflagged = self.client.post("/api/transactions", json={
            "date": f"{prev_year}-{prev_month:02d}-11", "kind": "expense", "label": "Mois passé",
            "amount": 20, "allocations": [{"category": "Autre", "amount": 20}],
        })
        self.assertEqual(unflagged.status_code, 201)
        self.assertEqual(unflagged.get_json()["validated"], 1)

        # L’interface affiche le badge « À valider » et le bouton ✓ sur les lignes en attente.
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("data-transaction-validate", script)
        self.assertIn("transactionPending", script)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("À imputer au mois suivant", page)

    def test_prepare_next_month_creates_pending_occurrences_only_for_auto_recurring(self):
        today = budget_app.date.today()
        year_now, month_now = today.year, today.month
        next_year, next_month = self.next_month(year_now, month_now)
        next_key = f"{next_year}-{next_month:02d}"

        self.assertEqual(self.client.post("/api/recurring", json={
            "kind": "income", "label": "Salaire anticipé", "category": "Salaire",
            "amount": 2500, "day": 25, "auto": True,
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/recurring", json={
            "kind": "expense", "label": "Manuel", "category": "Loisirs",
            "amount": 50, "day": 5, "auto": False,
        }).status_code, 201)

        # Sans préparation, le mois suivant est vide mais consultable (opérations futures autorisées).
        empty_next = self.client.get(f"/api/transactions?year={next_year}&month={next_month}")
        self.assertEqual(empty_next.status_code, 200)
        self.assertEqual(empty_next.get_json(), [])
        self.assertIsNone(self.client.get("/api/bootstrap").get_json()["prepared_period"])

        prepared = self.client.post("/api/recurring/prepare-next-month", json={})
        self.assertEqual(prepared.status_code, 200)
        body = prepared.get_json()
        self.assertEqual((body["year"], body["month"], body["created"], body["skipped"]), (next_year, next_month, 1, 0))

        bootstrap = self.client.get("/api/bootstrap").get_json()
        self.assertEqual(bootstrap["prepared_period"], {"year": next_year, "month": next_month})
        self.assertIn(next_year, bootstrap["years"])

        listed = self.client.get(f"/api/transactions?year={next_year}&month={next_month}")
        self.assertEqual(listed.status_code, 200)
        rows = listed.get_json()
        self.assertEqual([row["label"] for row in rows], ["Salaire anticipé"])
        self.assertEqual((rows[0]["validated"], rows[0]["amount"]), (0, 2500))
        self.assertTrue(rows[0]["date"].startswith(next_key))

        # Non validée : aucun effet sur les totaux du mois préparé.
        summary = self.client.get(f"/api/month-summary?year={next_year}&month={next_month}")
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(summary.get_json()["income"], 0)

        validated = self.client.post(f"/api/transactions/{rows[0]['id']}/validate")
        self.assertEqual(validated.status_code, 200)
        summary = self.client.get(f"/api/month-summary?year={next_year}&month={next_month}").get_json()
        self.assertEqual(summary["income"], 2500)

        again = self.client.post("/api/recurring/prepare-next-month", json={})
        self.assertEqual(again.status_code, 200)
        self.assertEqual((again.get_json()["created"], again.get_json()["skipped"]), (0, 1))
        self.assertEqual(len(self.client.get(f"/api/transactions?year={next_year}&month={next_month}").get_json()), 1)

        # La saisie manuelle dans un mois futur est désormais autorisée.
        manual = self.client.post("/api/transactions", json={
            "date": f"{next_key}-10", "kind": "expense", "label": "Ajout direct", "amount": 10,
        })
        self.assertEqual(manual.status_code, 201)
        rows_after = self.client.get(f"/api/transactions?year={next_year}&month={next_month}").get_json()
        self.assertEqual(sorted(row["label"] for row in rows_after), ["Ajout direct", "Salaire anticipé"])

    def test_recurring_cadence_monthly_or_once(self):
        today = budget_app.date.today()
        past_year = today.year - 1
        once_date = f"{past_year}-12-24"

        # L’interface propose le choix de cadence et le champ de date unique.
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('data-recurring-cadence="once"', page)
        self.assertIn('name="once_date"', page)
        self.assertIn("Ponctuelle (date unique)", page)

        # Modèle ponctuel : date unique (ex. prime de fin d’année).
        created = self.client.post("/api/recurring", json={
            "kind": "income", "label": "Prime de fin d’année", "category": "Salaire",
            "origin": "Employeur", "amount": 2000, "cadence": "once", "once_date": once_date,
        })
        self.assertEqual(created.status_code, 201)
        template = created.get_json()
        self.assertEqual((template["cadence"], template["once_date"], template["day"]), ("once", once_date, 24))
        template_id = template["id"]

        # Un mois sans correspondance ne génère rien.
        other_month = self.client.post("/api/recurring/generate", json={"year": past_year, "month": 11})
        self.assertEqual(other_month.status_code, 200)
        self.assertEqual(other_month.get_json()["created"], 0)
        self.assertEqual(self.client.get(f"/api/transactions?year={past_year}&month=11").get_json(), [])

        # Le mois de la date unique produit exactement l’occurrence à cette date.
        december = self.client.post("/api/recurring/generate", json={"year": past_year, "month": 12})
        self.assertEqual(december.status_code, 200)
        self.assertEqual(december.get_json()["created"], 1)
        rows = self.client.get(f"/api/transactions?year={past_year}&month=12").get_json()
        self.assertEqual([(row["label"], row["date"], row["amount"], row["recurring_id"]) for row in rows],
                         [("Prime de fin d’année", once_date, 2000, template_id)])

        # Idempotent : une nouvelle génération signale l’occurrence existante, puis ne crée pas de doublon.
        again = self.client.post("/api/recurring/generate", json={"year": past_year, "month": 12})
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.get_json()["conflicts"][0]["month"], 12)
        forced = self.client.post("/api/recurring/generate", json={"year": past_year, "month": 12, "force": True})
        self.assertEqual((forced.get_json()["created"], forced.get_json()["skipped"]), (0, 1))
        self.assertEqual(len(self.client.get(f"/api/transactions?year={past_year}&month=12").get_json()), 1)

        # Une génération annuelle ne crée l’occurrence qu’une seule fois (le mois de décembre).
        yearly = self.client.post("/api/recurring/generate", json={
            "year": past_year, "period": "year", "force": True,
        })
        self.assertEqual(yearly.status_code, 200)
        self.assertEqual(yearly.get_json()["created"], 0)
        self.assertEqual(self.client.get(f"/api/transactions?year={past_year}").get_json()[0]["date"], once_date)

        # Passage du modèle ponctuel en mensuel : la date unique disparaît, le jour est conservé.
        converted = self.client.put(f"/api/recurring/{template_id}", json={
            "kind": "income", "label": "Prime de fin d’année", "category": "Salaire",
            "origin": "Employeur", "amount": 2000, "cadence": "monthly", "day": 15, "auto": False,
        })
        self.assertEqual(converted.status_code, 200)
        self.assertEqual((converted.get_json()["cadence"], converted.get_json()["once_date"]),
                         ("monthly", ""))
        january = self.client.post("/api/recurring/generate", json={"year": past_year, "month": 1})
        self.assertEqual(january.status_code, 200)
        january_rows = self.client.get(f"/api/transactions?year={past_year}&month=1").get_json()
        self.assertEqual([(row["date"], row["label"]) for row in january_rows],
                         [(f"{past_year}-01-15", "Prime de fin d’année")])

        # Validation : cadence inconnue, date unique manquante ou invalide refusées.
        invalid_payloads = [
            {"cadence": "weekly", "day": 5},
            {"cadence": "once"},
            {"cadence": "once", "once_date": "2026-99-99"},
            {"cadence": "once", "once_date": "pas-une-date"},
        ]
        base = {"kind": "expense", "label": "Test", "category": "Loisirs", "amount": 10}
        for invalid in invalid_payloads:
            with self.subTest(invalid=invalid):
                self.assertEqual(self.client.post("/api/recurring", json={**base, **invalid}).status_code, 400)
        # Une date unique sans cadence explicite reste un modèle mensuel (compatibilité).
        default_cadence = self.client.post("/api/recurring", json={**base, "day": 5})
        self.assertEqual(default_cadence.get_json()["cadence"], "monthly")
        self.assertEqual(default_cadence.get_json()["once_date"], "")

        # Modèle ponctuel « Auto » : généré le mois de sa date unique.
        today_key = today.isoformat()
        auto_once = self.client.post("/api/recurring", json={
            "kind": "income", "label": "Prime auto", "category": "Salaire",
            "amount": 500, "cadence": "once", "once_date": today_key, "auto": True,
        })
        self.assertEqual(auto_once.status_code, 201)
        auto_date = today
        run = self.client.post("/api/recurring/auto-run", json={"year": today.year, "month": today.month})
        self.assertEqual(run.status_code, 200)
        self.assertEqual(run.get_json()["created"], 1)
        generated = self.client.get(f"/api/transactions?year={today.year}&month={today.month}").get_json()
        self.assertEqual([(row["label"], row["date"], row["validated"]) for row in generated],
                         [("Prime auto", auto_date.isoformat(), 0)])

        # « Préparer le mois suivant » : une prime ponctuelle du mois suivant est préparée à sa date.
        year_now, month_now = today.year, today.month
        next_year, next_month = (year_now + 1, 1) if month_now == 12 else (year_now, month_now + 1)
        next_date = f"{next_year}-{next_month:02d}-05"
        once_next = self.client.post("/api/recurring", json={
            "kind": "income", "label": "Prime mois suivant", "category": "Salaire",
            "amount": 750, "cadence": "once", "once_date": next_date, "auto": True,
        })
        self.assertEqual(once_next.status_code, 201)
        prepared = self.client.post("/api/recurring/prepare-next-month", json={})
        self.assertEqual(prepared.status_code, 200)
        self.assertIn("Prime mois suivant", prepared.get_json()["labels"])
        next_rows = self.client.get(f"/api/transactions?year={next_year}&month={next_month}").get_json()
        prepared_row = next(item for item in next_rows if item["label"] == "Prime mois suivant")
        self.assertEqual((prepared_row["date"], prepared_row["validated"]), (next_date, 0))

    def test_operations_year_selection_filters_list_and_month_summary(self):
        today = budget_app.date.today()
        current_year, current_month = today.year, today.month
        previous_year = current_year - 2

        # Données de deux années différentes, toutes deux accessibles.
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": f"{current_year}-{current_month:02d}-05", "kind": "expense",
            "label": "Dépense courante", "amount": 40,
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": f"{previous_year}-03-10", "kind": "income",
            "label": "Recette ancienne", "amount": 900,
        }).status_code, 201)

        # Le sélecteur d’année est présent dans l’écran Opérations (en-tête du bilan).
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="summaryYear"', page)
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("summaryYear", script)

        # Choisir une année passée restitue ses opérations et son bilan mensuel.
        listed = self.client.get(f"/api/transactions?year={previous_year}&month=3").get_json()
        self.assertEqual([(item["label"], item["amount"]) for item in listed], [("Recette ancienne", 900)])
        summary = self.client.get(f"/api/month-summary?year={previous_year}&month=3").get_json()
        self.assertEqual((summary["year"], summary["month"], summary["income"]), (previous_year, 3, 900))
        options = self.client.get(f"/api/transaction-options?year={previous_year}&month=3").get_json()
        self.assertEqual(options["year"], previous_year)

        # Toute l’année passée est disponible, y compris les mois après le mois courant.
        whole_year = self.client.get(f"/api/transactions?year={previous_year}").get_json()
        self.assertEqual([item["label"] for item in whole_year], ["Recette ancienne"])
        future_month = self.client.get(f"/api/transactions?year={previous_year}&month=12")
        self.assertEqual(future_month.status_code, 200)
        bootstrap = self.client.get("/api/bootstrap").get_json()
        self.assertIn(previous_year, bootstrap["years"])

    def test_household_projects_budget_steps_overshoot_and_adequacy(self):
        # Projets du ménage et des membres : portée, budget, seuil de dépassement, étapes et adéquation.
        # Deux membres : 2 500 € net (Claire) et 1 500 € net (Paul) → revenu du foyer 4 000 €.
        claire = self.client.post("/api/members", json={
            "name": "Claire Martin", "relationship": "Mère", "salary_net": 2500,
        })
        self.assertEqual(claire.status_code, 201)
        claire_id = claire.get_json()["id"]
        self.assertEqual(self.client.post("/api/members", json={
            "name": "Paul Martin", "relationship": "Fils", "salary_net": 1500,
        }).status_code, 201)

        target = (date.today() + timedelta(days=365)).isoformat()
        start = (date.today() - timedelta(days=10)).isoformat()

        # Projet commun (ménage) : le revenu de référence est celui du foyer (4 000 €).
        common = self.client.post("/api/projects", json={
            "label": "Mariage", "category": "Célébration religieuse", "member_id": None,
            "objective": "Célébrer le mariage avec 80 invités", "budget": 12000, "spent": 3000,
            "priority": "Haute", "status": "En cours", "overshoot_pct": 10,
            "start_date": start, "target_date": target,
        })
        self.assertEqual(common.status_code, 201)
        project = common.get_json()
        self.assertEqual(project["scope"], "common")
        self.assertEqual(project["scope_label"], "Commun (foyer)")
        self.assertEqual(project["remaining"], 9000.0)
        self.assertEqual(project["overshoot_limit"], 13200.0)
        self.assertFalse(project["overshoot"])
        self.assertEqual(project["adequacy"]["income"], 4000.0)
        self.assertEqual(project["adequacy"]["level"], "ok")
        self.assertGreater(project["adequacy"]["months_left"], 0)
        self.assertGreater(project["adequacy"]["monthly_needed"], 0)

        # Projet individuel : type d'activité libre, revenu de référence = celui du membre seul.
        own = self.client.post("/api/projects", json={
            "label": "Voiture de collection", "category": "Club de voitures anciennes",
            "member_id": claire_id, "budget": 15000, "spent": 0,
            "priority": "Basse", "status": "À l’étude", "target_date": target,
        })
        self.assertEqual(own.status_code, 201)
        individual = own.get_json()
        self.assertEqual(individual["scope"], "member")
        self.assertEqual(individual["scope_label"], "Claire Martin")
        self.assertEqual(individual["category"], "Club de voitures anciennes")
        self.assertEqual(individual["adequacy"]["income"], 2500.0)
        self.assertEqual(individual["adequacy"]["level"], "risky")
        # Seuil de dépassement accepté par défaut : 10 %.
        self.assertEqual(individual["overshoot_pct"], 10.0)

        # Le même budget porté par le ménage (4 000 €) devient seulement tendu.
        shared = self.client.post("/api/projects", json={
            "label": "Rénovation", "member_id": None, "budget": 15000, "target_date": target,
        })
        self.assertEqual(shared.status_code, 201)
        self.assertEqual(shared.get_json()["adequacy"]["income"], 4000.0)
        self.assertEqual(shared.get_json()["adequacy"]["level"], "tight")

        # Échéance dépassée : le reste à financer est exigé immédiatement.
        late = self.client.post("/api/projects", json={
            "label": "Fête passée", "budget": 1200, "spent": 0,
            "target_date": (date.today() - timedelta(days=30)).isoformat(),
        })
        self.assertEqual(late.status_code, 201)
        late_project = late.get_json()
        self.assertEqual(late_project["adequacy"]["level"], "risky")
        self.assertEqual(late_project["adequacy"]["label"], "Échéance dépassée")
        self.assertEqual(late_project["adequacy"]["months_left"], 0)

        # Classement de la liste : les projets « En cours » d'abord, puis priorité et date cible.
        listed = self.client.get("/api/projects").get_json()
        self.assertEqual(listed[0]["label"], "Mariage")
        self.assertEqual({item["label"] for item in listed}, {"Mariage", "Voiture de collection", "Rénovation", "Fête passée"})

        # Seuil de dépassement : 12 000 € + 10 % = 13 200 € ; 14 000 € dépensés dépassent le seuil accepté.
        updated = self.client.put(f"/api/projects/{project['id']}", json={
            "label": "Mariage", "category": "Célébration religieuse", "budget": 12000, "spent": 14000,
            "overshoot_pct": 10, "priority": "Haute", "status": "En cours", "target_date": target,
        })
        self.assertEqual(updated.status_code, 200)
        over = updated.get_json()
        self.assertTrue(over["overshoot"])
        self.assertEqual(over["overshoot_over"], 800.0)
        self.assertEqual(over["remaining"], 0.0)
        self.assertEqual(over["adequacy"]["level"], "covered")

        # Étapes / phases : montants, avancement, modification et suppression.
        step = self.client.post(f"/api/projects/{project['id']}/steps", json={
            "label": "Réserver la salle", "due_date": target, "amount": 2500, "note": "Acompte 30 %",
        })
        self.assertEqual(step.status_code, 201)
        with_step = step.get_json()
        self.assertEqual((with_step["steps_total"], with_step["steps_done"]), (1, 0))
        self.assertEqual(with_step["steps_amount"], 2500.0)
        step_id = with_step["steps"][0]["id"]
        self.assertEqual(self.client.post(f"/api/projects/{project['id']}/steps", json={
            "label": "Choisir le traiteur", "amount": 4000,
        }).status_code, 201)
        # L'étape est marquée réalisée (progression), puis modifiée et supprimée.
        done = self.client.put(f"/api/project-steps/{step_id}", json={
            "label": "Réserver la salle", "due_date": target, "amount": 2500, "done": True,
        })
        self.assertEqual(done.status_code, 200)
        progress = done.get_json()
        self.assertEqual((progress["steps_total"], progress["steps_done"], progress["steps_progress"]), (2, 1, 50.0))
        edited = self.client.put(f"/api/project-steps/{step_id}", json={
            "label": "Salle réservée", "amount": 2700, "done": True,
        })
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.get_json()["steps_amount"], 6700.0)
        removed = self.client.delete(f"/api/project-steps/{step_id}")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.get_json()["steps_total"], 1)

        # Épargne du périmètre : seuls les comptes communs comptent pour un projet du foyer,
        # seuls les comptes du membre pour un projet individuel, et la liquidité est prise en compte.
        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Épargne foyer", "account_type": "Épargne", "member_id": None, "balance": 3000,
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Mandat géré foyer", "account_type": "Gestion discrétionnaire",
            "member_id": None, "balance": 20000,
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Épargne bloquée", "account_type": "Épargne", "member_id": None,
            "balance": 5000, "status": "Gelé",
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Livret Claire", "account_type": "Épargne", "member_id": claire_id, "balance": 16000,
        }).status_code, 201)

        # Projet individuel de Claire (15 000 €) : son livret de 16 000 € couvre tout le budget.
        covered = self.client.put(f"/api/projects/{individual['id']}", json={
            "label": "Voiture de collection", "category": "Club de voitures anciennes",
            "member_id": claire_id, "budget": 15000, "spent": 0,
            "priority": "Basse", "status": "À l’étude", "target_date": target,
        })
        self.assertEqual(covered.status_code, 200)
        covered_project = covered.get_json()
        self.assertEqual(covered_project["savings"]["available"], 16000.0)
        # Le livret de Claire n'entre pas dans l'épargne d'un projet commun, ni les comptes communs dans le sien.
        self.assertEqual(covered_project["savings"]["conditional"], 0.0)
        self.assertEqual(covered_project["savings"]["managed"], 0.0)
        self.assertEqual(covered_project["adequacy"]["level"], "savings")
        self.assertEqual(covered_project["adequacy"]["label"], "Réalisable sur l’épargne")
        self.assertEqual(covered_project["adequacy"]["cash_needed"], 0.0)
        self.assertEqual(covered_project["adequacy"]["monthly_needed"], 0.0)

        # Projet commun (foyer) : 3 000 € disponibles, 20 000 € en gestion discrétionnaire (délai bancaire),
        # 5 000 € gelés (non mobilisables). L'épargne disponible réduit le besoin mensuel.
        shared_checked = self.client.put(f"/api/projects/{shared.get_json()['id']}", json={
            "label": "Rénovation", "member_id": None, "budget": 15000, "spent": 0, "target_date": target,
        })
        self.assertEqual(shared_checked.status_code, 200)
        household = shared_checked.get_json()
        self.assertEqual(household["savings"]["available"], 3000.0)
        self.assertEqual(household["savings"]["managed"], 20000.0)
        self.assertEqual(household["savings"]["blocked"], 5000.0)
        self.assertEqual(household["savings"]["count"], 3)
        self.assertEqual(household["adequacy"]["savings_used"], 3000.0)
        self.assertEqual(household["adequacy"]["cash_needed"], 12000.0)
        # 12 000 € restants sur 12 mois = 1 000 €/mois, soit 25 % de 4 000 € → confortable (limite haute).
        self.assertEqual(household["adequacy"]["percent"], 25)
        self.assertEqual(household["adequacy"]["level"], "ok")
        warnings = household["adequacy"]["warnings"]
        self.assertTrue(any("Gestion discrétionnaire" in item["message"] and item["level"] == "risk"
                            for item in warnings))
        self.assertTrue(any("gelés ou bloqués" in item["message"] for item in warnings))
        # Les comptes sont classés par liquidité : disponible, gestion, gelé.
        self.assertEqual([account["liquidity"] for account in household["savings"]["accounts"]],
                         ["available", "managed", "blocked"])
        # Un compte gelé ne rend rien mobilisable : projet individuel sans épargne disponible.
        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Livret gelé Claire", "account_type": "Gestion discrétionnaire",
            "member_id": claire_id, "balance": 100, "status": "Bloqué",
        }).status_code, 201)
        frozen = self.client.get(f"/api/projects/{individual['id']}").get_json()
        self.assertEqual(frozen["savings"]["blocked"], 100.0)
        self.assertEqual(frozen["savings"]["available"], 16000.0)

        # Validations : nom obligatoire, priorité, seuil, budget, dates cohérentes et membre existant.
        self.assertEqual(self.client.post("/api/projects", json={"label": "", "budget": 100}).status_code, 400)
        self.assertEqual(self.client.post("/api/projects", json={"label": "Test", "priority": "Urgente"}).status_code, 400)
        self.assertEqual(self.client.post("/api/projects", json={"label": "Test", "overshoot_pct": 150}).status_code, 400)
        self.assertEqual(self.client.post("/api/projects", json={"label": "Test", "budget": -5}).status_code, 400)
        self.assertEqual(self.client.post("/api/projects", json={
            "label": "Test", "start_date": "2027-01-01", "target_date": "2026-01-01"}).status_code, 400)
        self.assertEqual(self.client.post("/api/projects", json={"label": "Test", "member_id": 9999}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/projects/{project['id']}/steps", json={"label": ""}).status_code, 400)

        # Suppression : le projet disparaît avec ses étapes ; identifiant inconnu → 404.
        self.assertEqual(self.client.delete(f"/api/projects/{project['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/projects/{project['id']}").status_code, 404)
        with budget_app.connect_db() as db:
            orphans = db.execute("SELECT COUNT(*) FROM project_steps WHERE project_id=?", (project["id"],)).fetchone()[0]
        self.assertEqual(orphans, 0)
        self.assertEqual(len(self.client.get("/api/projects").get_json()), 3)

    def test_project_follow_up_statuses_automation_trips_and_sidebar_options(self):
        # Suivi d’un projet : lancer, geler, reprendre, arrêter (avec motif), rouvrir, réaliser.
        member = self.client.post("/api/members", json={"name": "Julie Test", "relationship": "Fille", "salary_net": 3000})
        self.assertEqual(member.status_code, 201)
        member_id = member.get_json()["id"]
        target = (date.today() + timedelta(days=180)).isoformat()
        created = self.client.post("/api/projects", json={
            "label": "Achat maison", "category": "Achat immobilier (Belgique)", "budget": 250000,
            "spent": 240000, "priority": "Haute", "target_date": target,
        })
        self.assertEqual(created.status_code, 201)
        project = created.get_json()
        project_id = project["id"]
        self.assertEqual(project["status"], "À l’étude")
        self.assertEqual([item["action"] for item in project["actions"]], ["start", "stop"])

        started = self.client.post(f"/api/projects/{project_id}/status", json={"action": "start"})
        self.assertEqual(started.status_code, 200)
        state = started.get_json()
        self.assertEqual(state["status"], "En cours")
        self.assertEqual(state["started_at"], date.today().isoformat())
        self.assertEqual([item["action"] for item in state["events"]], ["start"])
        self.assertEqual([item["action"] for item in state["actions"]], ["pause", "finish", "stop"])

        paused = self.client.post(f"/api/projects/{project_id}/status", json={"action": "pause"}).get_json()
        self.assertEqual(paused["status"], "En pause")
        self.assertEqual(paused["paused_at"], date.today().isoformat())
        self.assertEqual([item["action"] for item in paused["actions"]], ["resume", "finish", "stop"])

        resumed = self.client.post(f"/api/projects/{project_id}/status", json={"action": "resume"}).get_json()
        self.assertEqual(resumed["status"], "En cours")
        self.assertEqual([item["action"] for item in resumed["events"]], ["start", "pause", "resume"])

        # Arrêt avec motif facultatif : le motif est conservé, le projet reste visible et peut être rouvert.
        stopped = self.client.post(f"/api/projects/{project_id}/status", json={
            "action": "stop", "reason": "Budget insuffisant cette année",
        }).get_json()
        self.assertEqual(stopped["status"], "Arrêté")
        self.assertEqual(stopped["stop_reason"], "Budget insuffisant cette année")
        self.assertEqual(stopped["ended_at"], date.today().isoformat())
        self.assertEqual(stopped["events"][-1]["note"], "Budget insuffisant cette année")
        self.assertEqual([item["action"] for item in stopped["actions"]], ["reopen"])

        reopened = self.client.post(f"/api/projects/{project_id}/status", json={"action": "reopen"}).get_json()
        self.assertEqual(reopened["status"], "En cours")
        self.assertEqual(reopened["stop_reason"], "")
        self.assertEqual(reopened["ended_at"], "")

        finished = self.client.post(f"/api/projects/{project_id}/status", json={"action": "finish"}).get_json()
        self.assertEqual(finished["status"], "Réalisé")
        self.assertEqual(finished["ended_at"], date.today().isoformat())
        self.assertEqual(self.client.post(f"/api/projects/{project_id}/status", json={"action": "inconnue"}).status_code, 400)
        # Ancien libellé de statut normalisé.
        legacy = self.client.put(f"/api/projects/{project_id}", json={
            "label": "Achat maison", "category": "Achat immobilier (Belgique)", "budget": 250000,
            "spent": 240000, "status": "Abandonné",
        }).get_json()
        self.assertEqual(legacy["status"], "Arrêté")

        # Automatisation : projet immobilier → bien au patrimoine prérempli, puis compte d’épargne dédié.
        keys = [item["key"] for item in legacy["automations"]]
        self.assertIn("property", keys)
        self.assertIn("savings", keys)
        self.assertEqual([item["done"] for item in legacy["automations"] if item["key"] == "property"], [False])
        automated = self.client.post(f"/api/projects/{project_id}/automate", json={
            "action": "property", "owner_id": member_id,
        })
        self.assertEqual(automated.status_code, 201)
        result = automated.get_json()
        self.assertEqual(result["created"]["kind"], "property")
        self.assertEqual(result["created"]["view"], "patrimoine")
        property_id = result["created"]["id"]
        properties = self.client.get("/api/properties").get_json()
        maison = [item for item in properties if item["id"] == property_id]
        self.assertEqual(len(maison), 1)
        self.assertEqual(maison[0]["name"], "Achat maison")
        self.assertEqual(maison[0]["property_type"], "Maison")
        self.assertEqual(maison[0]["purchase_value"], 240000.0)
        self.assertEqual(maison[0]["purchase_year"], date.today().year)
        self.assertEqual([owner["id"] for owner in maison[0]["owners"]], [member_id])
        self.assertEqual(result["project"]["links"][0]["kind"], "property")
        # Un même élément n’est pas créé deux fois depuis le même projet.
        self.assertEqual(self.client.post(f"/api/projects/{project_id}/automate", json={
            "action": "property", "owner_id": member_id,
        }).status_code, 400)
        saved_account = self.client.post(f"/api/projects/{project_id}/automate", json={"action": "savings"})
        self.assertEqual(saved_account.status_code, 201)
        self.assertEqual(saved_account.get_json()["created"]["label"], "Projet : Achat maison")
        accounts = self.client.get("/api/savings").get_json()
        special = [item for item in accounts if item["name"] == "Projet : Achat maison"]
        self.assertEqual(len(special), 1)
        self.assertEqual(special[0]["account_type"], "Compte spécial")
        self.assertEqual(special[0]["target"], 250000.0)
        # Automatisation non proposée pour ce type de projet.
        self.assertEqual(self.client.post(f"/api/projects/{project_id}/automate", json={"action": "trip"}).status_code, 400)

        # Projet de voyage → voyage créé et rattaché au projet.
        voyage = self.client.post("/api/projects", json={
            "label": "Voyage au Japon", "category": "Voyage", "member_id": member_id,
            "budget": 6000, "start_date": "2027-04-10", "target_date": "2027-04-25",
        }).get_json()
        automated_trip = self.client.post(f"/api/projects/{voyage['id']}/automate", json={"action": "trip"})
        self.assertEqual(automated_trip.status_code, 201)
        trip_id = automated_trip.get_json()["created"]["id"]
        trips = self.client.get("/api/trips").get_json()
        created_trip = [item for item in trips if item["id"] == trip_id][0]
        self.assertEqual(created_trip["label"], "Voyage au Japon")
        self.assertEqual(created_trip["project_id"], voyage["id"])
        self.assertEqual(created_trip["project_label"], "Voyage au Japon")
        self.assertEqual(created_trip["budget"], 6000.0)
        self.assertEqual(created_trip["status"], "Projet")
        self.assertEqual(created_trip["days"], 16)
        self.assertEqual(created_trip["nights"], 15)

        # Voyages : création, mise à jour, dépenses et durée, validations, suppression.
        rome = self.client.post("/api/trips", json={
            "label": "Week-end à Rome", "destination": "Rome", "country": "Italie",
            "trip_type": "Week-end", "transport": "Avion", "travelers": 2,
            "start_date": "2027-05-01", "end_date": "2027-05-03", "budget": 500, "spent": 620,
            "status": "Terminé", "rating": 5,
        })
        self.assertEqual(rome.status_code, 201)
        rome_trip = rome.get_json()
        self.assertEqual(rome_trip["scope"], "common")
        self.assertEqual(rome_trip["days"], 3)
        self.assertTrue(rome_trip["overshoot"])
        self.assertEqual(rome_trip["remaining"], 0.0)
        updated = self.client.put(f"/api/trips/{rome_trip['id']}", json={
            "label": "Week-end à Rome", "destination": "Rome", "country": "Italie",
            "trip_type": "Week-end", "start_date": "2027-05-01", "end_date": "2027-05-04",
            "budget": 800, "spent": 620, "travelers": 2, "status": "Terminé", "rating": 4,
        })
        self.assertEqual(updated.status_code, 200)
        self.assertFalse(updated.get_json()["overshoot"])
        self.assertEqual(updated.get_json()["days"], 4)
        self.assertEqual(self.client.post("/api/trips", json={"label": ""}).status_code, 400)
        self.assertEqual(self.client.post("/api/trips", json={
            "label": "Dates inversées", "start_date": "2027-05-10", "end_date": "2027-05-01",
        }).status_code, 400)
        self.assertEqual(self.client.post("/api/trips", json={
            "label": "Statut inconnu", "status": "Peut-être",
        }).status_code, 400)
        self.assertEqual(self.client.delete(f"/api/trips/{rome_trip['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/trips/{rome_trip['id']}").status_code, 404)

        # Options des sections latérales : valeurs par défaut, activation, validation.
        settings = self.client.get("/api/settings").get_json()
        self.assertEqual(settings["sidebar_options"],
                         {"emprunts": True, "assurances": True, "projets": True, "voyages": False,
                          "loisirs": True, "sante": True})
        self.assertEqual([item["key"] for item in settings["sidebar_options_meta"]],
                         ["emprunts", "assurances", "projets", "voyages", "loisirs", "sante"])
        changed = self.client.put("/api/settings", json={
            "sidebar_options": {"voyages": True, "emprunts": False},
        })
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.get_json()["sidebar_options"],
                         {"emprunts": False, "assurances": True, "projets": True, "voyages": True,
                          "loisirs": True, "sante": True})
        self.assertEqual(self.client.put("/api/settings", json={
            "sidebar_options": {"inconnue": True},
        }).status_code, 400)
        self.assertEqual(self.client.put("/api/settings", json={
            "sidebar_options": {"voyages": "oui"},
        }).status_code, 400)

    def test_trip_is_a_project_synced_with_funds_analysis(self):
        # Un voyage est d’office un projet : création, synchro budget/dates/statut et analyse des fonds.
        member = self.client.post("/api/members", json={
            "name": "Léa Voyage", "relationship": "Fille", "salary_net": 2200,
        })
        self.assertEqual(member.status_code, 201)
        member_id = member.get_json()["id"]
        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Épargne foyer", "account_type": "Épargne", "member_id": None, "balance": 1200,
        }).status_code, 201)
        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Épargne Léa", "account_type": "Épargne", "member_id": member_id, "balance": 4500,
        }).status_code, 201)

        created = self.client.post("/api/trips", json={
            "label": "Voyage au Japon", "destination": "Tokyo", "country": "Japon",
            "trip_type": "Vacances", "member_id": member_id,
            "start_date": "2027-04-10", "end_date": "2027-04-25",
            "budget": 6000, "spent": 1500, "travelers": 2, "status": "Projet",
        })
        self.assertEqual(created.status_code, 201)
        trip = created.get_json()
        # Le projet est créé automatiquement et rattaché au voyage.
        self.assertTrue(trip["project_id"])
        project = self.client.get(f"/api/projects/{trip['project_id']}").get_json()
        self.assertEqual(project["label"], "Voyage au Japon")
        self.assertEqual(project["category"], "Voyage")
        self.assertEqual(project["member_id"], member_id)
        self.assertEqual(project["objective"], "Voyage à Tokyo (Japon)")
        self.assertEqual(project["budget"], 6000.0)
        self.assertEqual(project["spent"], 1500.0)
        self.assertEqual(project["start_date"], "2027-04-10")
        self.assertEqual(project["target_date"], "2027-04-25")
        self.assertEqual(project["status"], "À l’étude")
        self.assertEqual([link["kind"] for link in project["links"]], ["trip_source"])
        self.assertEqual(project["links"][0]["view"], "voyages")
        self.assertEqual(trip["project_label"], "Voyage au Japon")

        # Analyse des fonds : l’épargne du membre (4 500 €) couvre le reste à financer (4 500 €).
        self.assertEqual(trip["savings"]["available"], 4500.0)
        self.assertEqual(trip["adequacy"]["level"], "savings")
        self.assertEqual(trip["adequacy"]["label"], "Réalisable sur l’épargne")
        self.assertEqual(trip["adequacy"]["cash_needed"], 0.0)
        self.assertEqual(trip["adequacy"]["income"], 2200.0)
        self.assertFalse(trip["is_memory"])

        # Modifier le voyage met à jour le projet (labels, budget, dépensé, dates, statut).
        updated = self.client.put(f"/api/trips/{trip['id']}", json={
            "label": "Voyage au Japon 2027", "destination": "Tokyo", "country": "Japon",
            "trip_type": "Vacances", "member_id": member_id,
            "start_date": "2027-04-10", "end_date": "2027-04-30",
            "budget": 8000, "spent": 2000, "travelers": 2, "status": "En cours",
        })
        self.assertEqual(updated.status_code, 200)
        synced = updated.get_json()
        # 8 000 € − 2 000 € dépensés = 6 000 € à financer, moins 4 500 € d’épargne disponible = 1 500 €.
        self.assertEqual(synced["adequacy"]["cash_needed"], 1500.0)
        self.assertEqual(synced["adequacy"]["savings_used"], 4500.0)
        self.assertGreater(synced["adequacy"]["monthly_needed"], 0)
        self.assertIn(synced["adequacy"]["level"], ("ok", "comfortable", "tight", "risky", "unknown"))
        project = self.client.get(f"/api/projects/{trip['project_id']}").get_json()
        self.assertEqual(project["label"], "Voyage au Japon 2027")
        self.assertEqual(project["budget"], 8000.0)
        self.assertEqual(project["spent"], 2000.0)
        self.assertEqual(project["target_date"], "2027-04-30")
        self.assertEqual(project["status"], "En cours")
        self.assertEqual([event["action"] for event in project["events"]], ["start"])

        # Modifier le projet met à jour le voyage (budget, dépensé, dates, statut).
        project_update = self.client.put(f"/api/projects/{trip['project_id']}", json={
            "label": "Voyage au Japon 2027", "category": "Voyage", "member_id": member_id,
            "objective": "Découvrir le Japon", "budget": 9000, "spent": 2500, "priority": "Haute",
            "status": "Réalisé", "start_date": "2027-04-10", "target_date": "2027-05-02",
        })
        self.assertEqual(project_update.status_code, 200)
        trips = self.client.get("/api/trips").get_json()
        linked = [item for item in trips if item["id"] == trip["id"]][0]
        self.assertEqual(linked["budget"], 9000.0)
        self.assertEqual(linked["spent"], 2500.0)
        self.assertEqual(linked["end_date"], "2027-05-02")
        self.assertEqual(linked["status"], "Terminé")
        # Un voyage terminé est un souvenir : plus d’analyse de financement.
        self.assertTrue(linked["is_memory"])

        # Le suivi du voyage (statut Terminé → Annulé) se répercute sur le projet.
        cancelled = self.client.put(f"/api/trips/{trip['id']}", json={
            "label": "Voyage au Japon 2027", "destination": "Tokyo", "country": "Japon",
            "trip_type": "Vacances", "member_id": member_id,
            "start_date": "2027-04-10", "end_date": "2027-05-02",
            "budget": 9000, "spent": 2500, "status": "Annulé",
        })
        self.assertEqual(cancelled.status_code, 200)
        project = self.client.get(f"/api/projects/{trip['project_id']}").get_json()
        self.assertEqual(project["status"], "Arrêté")
        self.assertEqual(project["events"][-1]["action"], "stop")

        # Supprimer le voyage supprime le projet qu’il a créé.
        self.assertEqual(self.client.delete(f"/api/trips/{trip['id']}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/projects/{trip['project_id']}").status_code, 404)
        self.assertEqual(len(self.client.get("/api/projects").get_json()), 0)
        self.assertEqual(len(self.client.get("/api/trips").get_json()), 0)

        # Un projet de voyage créé dans Projets puis « Automatisé » garde son projet quand le voyage est supprimé.
        voyage_project = self.client.post("/api/projects", json={
            "label": "Week-end à Lisbonne", "category": "Voyage", "budget": 900,
            "start_date": "2027-06-01", "target_date": "2027-06-04",
        }).get_json()
        automated = self.client.post(f"/api/projects/{voyage_project['id']}/automate", json={"action": "trip"})
        self.assertEqual(automated.status_code, 201)
        created_trip_id = automated.get_json()["created"]["id"]
        # Le voyage reprend le statut du projet (À l’étude → Projet).
        trips = self.client.get("/api/trips").get_json()
        self.assertEqual(trips[0]["status"], "Projet")
        self.assertEqual(self.client.delete(f"/api/trips/{created_trip_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/projects/{voyage_project['id']}").status_code, 200)
        # Supprimer le projet supprime le voyage qui lui est lié.
        self.client.post("/api/projects", json={
            "label": "Projet lié", "category": "Voyage", "budget": 500,
        })
        all_projects = self.client.get("/api/projects").get_json()
        target = [item for item in all_projects if item["label"] == "Projet lié"][0]
        self.assertEqual(self.client.post(f"/api/projects/{target['id']}/automate", json={"action": "trip"}).status_code, 201)
        self.assertEqual(len(self.client.get("/api/trips").get_json()), 1)
        self.assertEqual(self.client.delete(f"/api/projects/{target['id']}").status_code, 200)
        self.assertEqual(len(self.client.get("/api/trips").get_json()), 0)

    # ---- Portraits, animaux du foyer et suivi médical ----

    PHOTO_PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4"
                 "2mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")

    def test_member_portrait_and_cartoon_style(self):
        member = self.client.post("/api/members", json={"name": "Alex Portrait"}).get_json()
        self.assertEqual(member["photo"], "")
        updated = self.client.put(f"/api/members/{member['id']}", json={
            "name": "Alex Portrait", "photo": self.PHOTO_PNG, "photo_style": "cartoon",
        })
        self.assertEqual(updated.status_code, 200)
        record = updated.get_json()
        self.assertEqual(record["photo"], self.PHOTO_PNG)
        self.assertEqual(record["photo_style"], "cartoon")
        listed = [item for item in self.client.get("/api/members").get_json() if item["id"] == member["id"]][0]
        self.assertEqual(listed["photo"], self.PHOTO_PNG, "Le portrait doit être renvoyé avec la liste des membres")
        # Un texte qui n’est pas une image, un style inconnu et une image trop lourde sont refusés.
        not_image = self.client.put(f"/api/members/{member['id']}", json={
            "name": "Alex Portrait", "photo": "https://example.be/portrait.png",
        })
        self.assertEqual(not_image.status_code, 400)
        self.assertIn("format", not_image.get_json()["error"])
        bad_style = self.client.put(f"/api/members/{member['id']}", json={
            "name": "Alex Portrait", "photo_style": "aquarelle",
        })
        self.assertEqual(bad_style.status_code, 400)
        too_big = self.client.put(f"/api/members/{member['id']}", json={
            "name": "Alex Portrait", "photo": "data:image/png;base64," + "A" * 1_000_000,
        })
        self.assertEqual(too_big.status_code, 400)
        # Retirer le portrait.
        cleared = self.client.put(f"/api/members/{member['id']}", json={"name": "Alex Portrait", "photo": ""}).get_json()
        self.assertEqual(cleared["photo"], "")

    def test_household_pets_are_limited_to_classic_animals(self):
        member = self.client.post("/api/members", json={"name": "Camille Animaux"}).get_json()
        created = self.client.post("/api/pets", json={
            "name": "Nala", "species": "Chat", "breed": "Européen", "sex": "Femelle",
            "birth_date": "2021-04-15", "member_id": member["id"], "notes": "Puce 356097001234567",
        })
        self.assertEqual(created.status_code, 201)
        pet = created.get_json()
        self.assertEqual(pet["species"], "Chat")
        self.assertEqual(pet["member_name"], "Camille Animaux")
        self.assertEqual([item["name"] for item in self.client.get("/api/pets").get_json()], ["Nala"])
        # Espèces admises : liste fermée ; nom obligatoire ; membre existant.
        for species in ("Chien", "Lapin", "Hamster", "Cochon d’Inde", "Perroquet", "Perruche", "Tortue terrestre"):
            self.assertEqual(self.client.post("/api/pets", json={"name": f"Test {species}", "species": species}).status_code, 201)
        self.assertEqual(self.client.post("/api/pets", json={"name": "Rex", "species": "Crocodile"}).status_code, 400)
        self.assertEqual(self.client.post("/api/pets", json={"name": "  ", "species": "Chien"}).status_code, 400)
        self.assertEqual(self.client.post("/api/pets", json={"name": "Rex", "species": "Chien", "member_id": 99999}).status_code, 400)
        updated = self.client.put(f"/api/pets/{pet['id']}", json={
            "name": "Nala", "species": "Chat", "photo_style": "cartoon", "photo": self.PHOTO_PNG,
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["photo_style"], "cartoon")
        self.assertIsNone(updated.get_json()["member_id"])
        self.assertEqual(self.client.delete(f"/api/pets/{pet['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/pets/{pet['id']}").status_code, 404)
        self.assertNotIn("Nala", [item["name"] for item in self.client.get("/api/pets").get_json()])

    def test_health_practitioners_and_member_medical_timeline(self):
        member = self.client.post("/api/members", json={"name": "Léa Santé"}).get_json()
        other = self.client.post("/api/members", json={"name": "Hugo Santé"}).get_json()
        created = self.client.post("/api/health/practitioners", json={
            "name": "Dr Lemaire", "specialty": "Médecin traitant", "practice": "Cabinet des Tilleuls",
            "phone": "+32 2 345 67 89", "email": "cabinet@example.be",
        })
        self.assertEqual(created.status_code, 201)
        practitioner = created.get_json()
        self.assertEqual(practitioner["specialty"], "Médecin traitant")
        self.assertEqual(self.client.post("/api/health/practitioners", json={"name": "X", "specialty": "Chaman"}).status_code, 400)
        self.assertEqual(self.client.post("/api/health/practitioners", json={"name": "X", "email": "pas-un-email"}).status_code, 400)
        self.assertEqual(self.client.post("/api/health/practitioners", json={"name": ""}).status_code, 400)

        record = self.client.post("/api/health/records", json={
            "member_id": member["id"], "kind": "Maladie", "title": "Mononucléose",
            "start_date": "2025-03-10", "end_date": "2025-04-10", "status": "Terminé",
            "practitioner_id": practitioner["id"], "treatment": "Repos, quatre semaines sans sport.",
            "diagnosis": "EBV confirmé par sérologie.",
        })
        self.assertEqual(record.status_code, 201)
        entry = record.get_json()
        self.assertEqual(entry["practitioner_name"], "Dr Lemaire")
        self.assertEqual(entry["member_name"], "Léa Santé")
        self.assertFalse(entry["is_active"])
        active = self.client.post("/api/health/records", json={
            "member_id": other["id"], "kind": "Allergie", "title": "Allergie aux arachides", "status": "En cours",
        }).get_json()
        self.assertTrue(active["is_active"])

        # Validations : titre, membre, dates cohérentes, type et statut.
        self.assertEqual(self.client.post("/api/health/records", json={"member_id": member["id"], "title": ""}).status_code, 400)
        self.assertEqual(self.client.post("/api/health/records", json={"title": "Sans membre"}).status_code, 400)
        self.assertEqual(self.client.post("/api/health/records", json={
            "member_id": member["id"], "title": "Dates inversées", "start_date": "2026-01-10", "end_date": "2026-01-01",
        }).status_code, 400)
        self.assertEqual(self.client.post("/api/health/records", json={
            "member_id": member["id"], "title": "Type inconnu", "kind": "Sorcellerie",
        }).status_code, 400)

        # Ligne du temps : tous les membres (suivis en cours d’abord), puis filtrage par membre.
        every = self.client.get("/api/health/records").get_json()
        self.assertEqual(len(every), 2)
        self.assertEqual(every[0]["title"], "Allergie aux arachides")
        only_member = self.client.get(f"/api/health/records?member_id={member['id']}").get_json()
        self.assertEqual([item["title"] for item in only_member], ["Mononucléose"])

        # Modification : le suivi est clôturé.
        updated = self.client.put(f"/api/health/records/{active['id']}", json={
            "member_id": other["id"], "kind": "Allergie", "title": "Allergie aux arachides",
            "status": "Terminé", "start_date": "2012-06-01", "end_date": "2026-02-01",
        })
        self.assertEqual(updated.status_code, 200)
        self.assertFalse(updated.get_json()["is_active"])

        # Retirer le praticien conserve les entrées du suivi (lien vidé).
        self.assertEqual(self.client.delete(f"/api/health/practitioners/{practitioner['id']}").status_code, 200)
        self.assertEqual(self.client.get("/api/health/practitioners").get_json(), [])
        remaining = self.client.get("/api/health/records").get_json()
        self.assertEqual(len(remaining), 2)
        self.assertTrue(all(item["practitioner_id"] is None for item in remaining))

        self.assertEqual(self.client.delete(f"/api/health/records/{entry['id']}").status_code, 200)
        self.assertEqual(len(self.client.get("/api/health/records").get_json()), 1)

    def test_health_sidebar_option(self):
        settings = self.client.get("/api/settings").get_json()
        self.assertTrue(settings["sidebar_options"]["sante"], "La section Santé est active par défaut")
        self.assertIn("sante", [item["key"] for item in settings["sidebar_options_meta"]])
        disabled = self.client.put("/api/settings", json={"sidebar_options": {"sante": False}}).get_json()
        self.assertFalse(disabled["sidebar_options"]["sante"])
        self.assertTrue(disabled["sidebar_options"]["emprunts"], "Les autres options ne changent pas")
        enabled = self.client.put("/api/settings", json={"sidebar_options": {"sante": True}}).get_json()
        self.assertTrue(enabled["sidebar_options"]["sante"])

    # ---- Assurances, loisirs & activités, vie du foyer ----------------------

    def test_insurance_companies_policies_history_and_overview(self):
        year = date.today().year
        member = self.client.post("/api/members", json={"name": "Camille Assurance"}).get_json()

        company = self.client.post("/api/insurance/companies", json={
            "name": "Axa Test", "company_type": "Assureur", "phone": "+32 2 000 00 00",
            "contact_name": "Mme Test",
        })
        self.assertEqual(company.status_code, 201)
        company_id = company.get_json()["id"]
        broker = self.client.post("/api/insurance/companies", json={
            "name": "Courtier Test", "company_type": "Courtier",
        }).get_json()
        self.assertEqual(self.client.post("/api/insurance/companies", json={"name": ""}).status_code, 400)
        self.assertEqual(self.client.post("/api/insurance/companies", json={
            "name": "X", "company_type": "Chaman"}).status_code, 400)
        self.assertEqual(self.client.post("/api/insurance/companies", json={
            "name": "X", "email": "pas-un-email"}).status_code, 400)
        self.assertEqual(self.client.put(f"/api/insurance/companies/{company_id}", json={
            "name": "Axa Test modifié", "company_type": "Banque / bancassurance",
        }).status_code, 200)
        self.assertEqual(self.client.put("/api/insurance/companies/99999", json={
            "name": "Fantôme"}).status_code, 404)

        policy = self.client.post("/api/insurance/policies", json={
            "label": "Habitation test", "policy_type": "Habitation / Maison",
            "member_id": None, "insurer_id": company_id, "broker_id": broker["id"],
            "premium": 60, "frequency": "Mensuel", "coverage": "Incendie et vol",
            "category": "Assurances", "status": "Active",
        })
        self.assertEqual(policy.status_code, 201)
        created = policy.get_json()
        self.assertEqual(created["monthly_equivalent"], 60.0)
        self.assertEqual(created["annual_equivalent"], 720.0)
        self.assertEqual(created["insurer_name"], "Axa Test modifié")
        self.assertEqual(created["broker_name"], "Courtier Test")
        self.assertEqual(created["history"], [])
        # Fréquence annuelle : l’équivalent mensuel vaut la prime divisée par douze.
        yearly = self.client.post("/api/insurance/policies", json={
            "label": "Auto annuelle", "policy_type": "Voiture / Véhicule", "member_id": member["id"],
            "premium": 480, "frequency": "Annuel", "status": "Active",
        }).get_json()
        self.assertEqual(yearly["monthly_equivalent"], 40.0)
        self.assertEqual(yearly["member_name"], "Camille Assurance")
        # Polices classiques acceptées, y compris les assurances de personnes.
        for index, policy_type in enumerate(("Assurance vie", "Perte de salaire", "Assurance groupe",
                                             "Assurance complémentaire (hospitalisation)",
                                             "Assistance mobilité", "Assistance juridique")):
            response = self.client.post("/api/insurance/policies", json={
                "label": f"Police {index}", "policy_type": policy_type,
                "premium": 1, "frequency": "Mensuel", "status": "Suspendue",
            })
            self.assertEqual(response.status_code, 201, policy_type)
        self.assertEqual(self.client.post("/api/insurance/policies", json={
            "label": "Type invalide", "policy_type": "Téléportation"}).status_code, 400)
        self.assertEqual(self.client.post("/api/insurance/policies", json={
            "label": "Fréquence invalide", "frequency": "Chaque lune"}).status_code, 400)
        self.assertEqual(self.client.post("/api/insurance/policies", json={
            "label": "Statut invalide", "status": "Peut-être"}).status_code, 400)
        self.assertEqual(self.client.post("/api/insurance/policies", json={
            "label": "Membre inconnu", "member_id": 99999}).status_code, 400)
        self.assertEqual(self.client.post("/api/insurance/policies", json={
            "label": "Compagnie inconnue", "insurer_id": 99999}).status_code, 400)
        self.assertEqual(self.client.post("/api/insurance/policies", json={
            "label": "Prime invalide", "premium": -5}).status_code, 400)
        self.assertEqual(self.client.post("/api/insurance/policies", json={
            "label": "Jour invalide", "payment_day": 45}).status_code, 400)

        # Historique du contrat : ajout, modification, suppression.
        first = self.client.post(f"/api/insurance/policies/{created['id']}/history", json={
            "date": f"{year}-09-01", "event": "Avenant", "premium": 62.5, "note": "Extension véranda",
        })
        self.assertEqual(first.status_code, 201)
        second = self.client.post(f"/api/insurance/policies/{created['id']}/history", json={
            "date": f"{year}-01-01", "event": "Renouvellement", "premium": 60,
        }).get_json()
        entry_id = second["history"]["id"]
        self.assertEqual(self.client.post(f"/api/insurance/policies/{created['id']}/history", json={
            "date": "", "event": "Avenant"}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/insurance/policies/{created['id']}/history", json={
            "date": f"{year}-01-01", "event": "Explosion"}).status_code, 400)
        self.assertEqual(self.client.post("/api/insurance/policies/99999/history", json={
            "date": f"{year}-01-01", "event": "Avenant"}).status_code, 404)
        updated = self.client.put(f"/api/insurance/policy-history/{entry_id}", json={
            "date": f"{year}-02-01", "event": "Revalorisation", "premium": 61, "note": "Indexation",
        })
        self.assertEqual(updated.status_code, 200)
        listed = self.client.get("/api/insurance/policies").get_json()
        habitation = next(item for item in listed if item["id"] == created["id"])
        self.assertEqual(len(habitation["history"]), 2)
        # Les plus récents d’abord : l’avenant de septembre avant la revalorisation de février.
        self.assertEqual([item["event"] for item in habitation["history"]],
                         ["Avenant", "Revalorisation"])

        # Lien avec les dépenses : une dépense de l’année dans la nature « Assurances ».
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": f"{year}-03-05", "kind": "expense", "label": "Primes d’assurance",
            "amount": 720, "allocations": [{"category": "Assurances", "amount": 720}],
        }).status_code, 201)
        overview = self.client.get(f"/api/insurance/overview?year={year}").get_json()
        # Seules les polices actives comptent dans les primes : 60 € par mois.
        self.assertEqual(overview["active"], 2)
        self.assertEqual(overview["monthly_total"], 100.0)
        self.assertEqual(overview["annual_total"], 1200.0)
        self.assertEqual(overview["policies"], 8)
        self.assertEqual(overview["companies"], 2)
        self.assertTrue(any(row["label"] == "Ménage" for row in overview["by_member"]))
        self.assertTrue(any(row["label"] == "Camille Assurance" for row in overview["by_member"]))
        self.assertTrue(any(row["label"] == "Habitation / Maison" for row in overview["by_type"]))
        self.assertEqual(overview["expense_categories"].get("Assurances"), 720.0)

        self.assertEqual(self.client.delete(f"/api/insurance/policy-history/{entry_id}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/insurance/policy-history/{entry_id}").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/insurance/policies/{created['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/insurance/policies/{created['id']}").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/insurance/companies/{company_id}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/insurance/companies/{company_id}").status_code, 404)

    def test_leisure_activities_history_and_budget_comparison(self):
        year = date.today().year
        member = self.client.post("/api/members", json={"name": "Léa Loisirs"}).get_json()

        football = self.client.post("/api/leisures", json={
            "label": "Club de football", "category": "Sport", "kind": "Abonnement",
            "member_id": member["id"], "provider": "RSC Test", "place": "Hall omnisports",
            "cost": 240, "frequency": "Annuel", "budget": 300, "category_expense": "Activités",
            "status": "Actif",
        })
        self.assertEqual(football.status_code, 201)
        created = football.get_json()
        self.assertEqual(created["monthly_equivalent"], 20.0)
        self.assertEqual(created["annual_equivalent"], 240.0)
        self.assertEqual(created["member_name"], "Léa Loisirs")
        cinema = self.client.post("/api/leisures", json={
            "label": "Cinéma", "category": "Cinéma", "kind": "Carte de fidélité",
            "member_id": None, "cost": 30, "frequency": "Mensuel", "budget": 300,
            "category_expense": "Loisirs", "status": "Actif",
        }).get_json()
        self.assertEqual(cinema["monthly_equivalent"], 30.0)
        # Catégories et formules variées : sport, arts, cinéma, danse, activité extra-scolaire.
        for index, (category, kind) in enumerate((("Arts", "Cours"), ("Danse", "Cours"),
                                                  ("Activité extra-scolaire", "Abonnement"),
                                                  ("Abonnement", "Carte de fidélité"))):
            self.assertEqual(self.client.post("/api/leisures", json={
                "label": f"Activité {index}", "category": category, "kind": kind,
                "cost": 10, "frequency": "Mensuel", "status": "En pause",
            }).status_code, 201, category)
        self.assertEqual(self.client.post("/api/leisures", json={
            "label": "Catégorie invalide", "category": "Yoga sur Mars"}).status_code, 400)
        self.assertEqual(self.client.post("/api/leisures", json={
            "label": "Formule invalide", "kind": "Troc"}).status_code, 400)
        self.assertEqual(self.client.post("/api/leisures", json={
            "label": "Fréquence invalide", "frequency": "Chaque été"}).status_code, 400)
        self.assertEqual(self.client.post("/api/leisures", json={
            "label": "Statut invalide", "status": "Peut-être"}).status_code, 400)
        self.assertEqual(self.client.post("/api/leisures", json={
            "label": "Coût négatif", "cost": -1}).status_code, 400)
        self.assertEqual(self.client.post("/api/leisures", json={
            "label": "Fin avant début", "start_date": f"{year}-09-01", "end_date": f"{year}-01-01",
        }).status_code, 400)
        self.assertEqual(self.client.post("/api/leisures", json={
            "label": "Membre inconnu", "member_id": 99999}).status_code, 400)

        # Historique par activité.
        self.assertEqual(self.client.post(f"/api/leisures/{created['id']}/history", json={
            "date": f"{year}-09-01", "event": "Inscription", "amount": 240,
            "note": "Saison complète",
        }).status_code, 201)
        entry = self.client.post(f"/api/leisures/{created['id']}/history", json={
            "date": f"{year}-01-01", "event": "Renouvellement", "amount": 230,
        }).get_json()["history"]
        self.assertEqual(self.client.post(f"/api/leisures/{created['id']}/history", json={
            "date": "", "event": "Inscription"}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/leisures/{created['id']}/history", json={
            "date": f"{year}-01-01", "event": "Kermesse"}).status_code, 400)
        self.assertEqual(self.client.put(f"/api/leisure-history/{entry['id']}", json={
            "date": f"{year}-02-01", "event": "Changement de tarif", "amount": 250, "note": "Hausse",
        }).status_code, 200)

        # Lien avec les dépenses enregistrées.
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": f"{year}-04-10", "kind": "expense", "label": "Cotisation club",
            "amount": 180, "allocations": [
                {"category": "Activités", "amount": 120},
                {"category": "Loisirs", "amount": 60},
            ],
        }).status_code, 201)
        overview = self.client.get(f"/api/leisures/overview?year={year}").get_json()
        self.assertEqual(overview["activities"], 6)
        self.assertEqual(overview["active"], 2)
        self.assertEqual(overview["monthly_total"], 50.0)
        self.assertEqual(overview["annual_total"], 600.0)
        self.assertEqual(overview["budget_total"], 600.0)
        self.assertTrue(any(row["label"] == "Sport" for row in overview["by_category"]))
        self.assertTrue(any(row["label"] == "Léa Loisirs" for row in overview["by_member"]))
        self.assertEqual(overview["expense_categories"].get("Activités"), 120.0)
        self.assertEqual(overview["expense_categories"].get("Loisirs"), 60.0)

        listed = self.client.get("/api/leisures").get_json()
        activity = next(item for item in listed if item["id"] == created["id"])
        self.assertEqual(len(activity["history"]), 2)
        self.assertEqual(activity["history"][0]["event"], "Inscription")
        self.assertEqual(self.client.delete(f"/api/leisure-history/{entry['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/leisure-history/{entry['id']}").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/leisures/{created['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/leisures/{created['id']}").status_code, 404)

    def test_household_events_and_member_departure_are_traced(self):
        year = date.today().year
        member = self.client.post("/api/members", json={"name": "Léa Départ"}).get_json()
        self.assertEqual(self.client.post("/api/savings", json={
            "name": "Épargne de Léa", "account_type": "Épargne", "member_id": member["id"], "balance": 500,
        }).status_code, 201)

        event = self.client.post("/api/household-events", json={
            "date": f"{year}-06-21", "kind": "Mariage", "title": "Mariage des parents",
            "member_id": member["id"], "mood": "heureux", "note": "Grande fête",
        })
        self.assertEqual(event.status_code, 201)
        created = event.get_json()
        self.assertEqual(created["member_name"], "Léa Départ")
        self.assertEqual(created["mood"], "heureux")
        self.assertEqual(self.client.post("/api/household-events", json={
            "date": "", "kind": "Mariage", "title": "Sans date"}).status_code, 400)
        self.assertEqual(self.client.post("/api/household-events", json={
            "date": f"{year}-01-01", "kind": "Kermesse", "title": "Type inconnu"}).status_code, 400)
        self.assertEqual(self.client.post("/api/household-events", json={
            "date": f"{year}-01-01", "kind": "Autre", "title": ""}).status_code, 400)
        self.assertEqual(self.client.post("/api/household-events", json={
            "date": f"{year}-01-01", "kind": "Autre", "title": "Ton inconnu", "mood": "gris"}).status_code, 400)
        self.assertEqual(self.client.put(f"/api/household-events/{created['id']}", json={
            "date": f"{year}-06-22", "kind": "Mariage", "title": "Mariage des parents (bis)",
            "mood": "heureux",
        }).status_code, 200)

        # Départ du membre : archives des comptes et trace automatique dans l’évènement.
        departure = self.client.post(f"/api/members/{member['id']}/departure", json={
            "date": f"{year}-09-15", "kind": "Études / indépendance",
            "note": "Léa part étudier à Louvain.",
        })
        self.assertEqual(departure.status_code, 200)
        body = departure.get_json()
        self.assertEqual(body["member"]["active"], 0)
        self.assertEqual(body["member"]["departed_at"], f"{year}-09-15")
        self.assertEqual(body["member"]["departure_kind"], "Études / indépendance")
        self.assertEqual(body["event"]["kind"], "Départ")
        self.assertEqual(body["event"]["mood"], "heureux")
        self.assertIn("Léa Départ", body["event"]["title"])
        self.assertEqual(body["event"]["note"], "Léa part étudier à Louvain.")
        self.assertEqual(body["event"]["member_name"], "Léa Départ")
        # Le membre quitte la composition active et ses comptes sont archivés.
        active_names = [item["name"] for item in self.client.get("/api/members").get_json() if item["active"]]
        self.assertNotIn("Léa Départ", active_names)
        account_ids = [item["id"] for item in self.client.get("/api/savings").get_json() if item["name"] == "Épargne de Léa"]
        self.assertEqual(account_ids, [])
        self.assertEqual(self.client.post(f"/api/members/{member['id']}/departure", json={
            "date": f"{year}-09-15", "kind": "Départ volontaire"}).status_code, 404)
        self.assertEqual(self.client.post(f"/api/members/{member['id']}/departure", json={
            "date": "", "kind": "Départ volontaire"}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/members/{member['id']}/departure", json={
            "date": f"{year}-09-15", "kind": "Fuite en douce"}).status_code, 400)

        # Un décès est consigné comme triste ; un archivage simple laisse aussi une trace.
        other = self.client.post("/api/members", json={"name": "Ancien Membre"}).get_json()
        dead = self.client.post(f"/api/members/{other['id']}/departure", json={
            "date": f"{year}-11-05", "kind": "Décès", "note": "Entouré des siens.",
        }).get_json()
        self.assertEqual(dead["event"]["kind"], "Décès")
        self.assertEqual(dead["event"]["mood"], "triste")
        archived = self.client.post("/api/members", json={"name": "Membre Archivé"}).get_json()
        self.assertEqual(self.client.delete(f"/api/members/{archived['id']}").status_code, 200)

        events = self.client.get("/api/household-events").get_json()
        kinds = [item["kind"] for item in events]
        self.assertIn("Départ", kinds)
        self.assertIn("Décès", kinds)
        # Le plus récent d’abord : l’archivage du membre date d’aujourd’hui.
        dates = [item["date"] for item in events]
        self.assertEqual(dates, sorted(dates, reverse=True))
        self.assertEqual(dates[0], date.today().isoformat())
        self.assertTrue(any(item["date"] == f"{year}-11-05" for item in events))
        self.assertEqual(self.client.delete(f"/api/household-events/{created['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/household-events/{created['id']}").status_code, 404)

    def test_navigation_grouped_and_dedicated_accounts_view(self):
        page = self.client.get("/").get_data(as_text=True)
        # Regroupements du menu de gauche et Paramètres séparé au fond.
        self.assertEqual(page.count('data-nav-group='), 5)
        self.assertIn('BUDGET DU FOYER', page)
        self.assertIn('FOYER &amp; PATRIMOINE', page)
        self.assertIn('PROTECTION &amp; SANTÉ', page)
        self.assertIn('PROJETS &amp; LOISIRS', page)
        self.assertNotIn('AIDE &amp; SUPPORT', page)
        self.assertNotIn('data-nav-group="aide"', page)
        self.assertIn('class="nav-settings"', page)
        self.assertIn('data-view="comptes"', page)
        # Protection et Santé sont pilotés par les plugins : plus
        # d'entrée codée en dur, le menu vient des manifestes.
        self.assertNotIn('data-view="assurances"', page)
        self.assertNotIn('data-view="sante"', page)
        self.assertIn('id="moduleProtectionPanel"', page)
        self.assertIn('id="moduleSantePanel"', page)
        # Loisirs & activités est piloté par le plugin : plus d'entrée
        # codée en dur, le menu est construit depuis le manifeste.
        self.assertNotIn('data-view="loisirs"', page)
        self.assertIn('id="moduleLoisirsPanel"', page)
        # Aide, Nouveautés et Support vivent dans la barre du haut, à côté
        # de la boîte à outils, plus dans le menu latéral.
        for view, label in (('aide', 'Aide'), ('nouveautes', 'Nouveautés'), ('support', 'Support')):
            self.assertIn(f'class="top-icon top-nav-icon" data-view="{view}" aria-label="{label}" title="{label}"', page)
            self.assertNotIn(f'class="nav-item" data-view="{view}"', page)
        self.assertIn('class="top-help" role="group" aria-label="Aide et support"', page)
        self.assertIn('class="top-badge" id="supportBadge"', page)
        self.assertLess(page.index('id="toolboxButton"'), page.index('class="top-help"'))
        self.assertLess(page.index('data-view="support"'), page.index('id="openImport"'))
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("$$('.nav-item:not([data-module-nav]), .top-nav-icon')", script)
        self.assertIn("button.setAttribute('aria-current', 'page')", script)
        for view in ('aide', 'nouveautes', 'support'):
            self.assertIn(f"'{view}'", script[script.index('const knownViews'):script.index('const knownViews') + 220])
        # Les comptes ont leur propre écran : le panneau n’est plus dans Mon ménage.
        household = page[page.index('id="view-household"'):page.index('id="view-comptes"')]
        comptes = page[page.index('id="view-comptes"'):page.index('id="view-patrimoine"')]
        self.assertNotIn('savings-panel', household)
        self.assertIn('savings-panel', comptes)
        self.assertIn('id="openSavingsTop"', comptes)
        # L’arbre de la famille est repliable : corps masqué par défaut et bouton dédié.
        self.assertIn('id="toggleFamilyTree"', page)
        self.assertIn('id="familyTreeBody" hidden', page)
        # Le bouton Comptes reste au niveau de chaque ligne de membre (rendu par app.js).
        app_js = budget_app.APP_JS_PATH.read_text(encoding='utf-8') if hasattr(budget_app, 'APP_JS_PATH') else ''
        if not app_js:
            app_js = (Path(__file__).resolve().parent.parent / 'static' / 'js' / 'app.js').read_text(encoding='utf-8')
        self.assertIn('data-member-accounts=', app_js)
        # Les nouvelles fenêtres et les évènements de vie sont présents.
        for marker in ('id="insuranceCompanyModal"', 'id="insurancePolicyModal"',
                       'id="insuranceHistoryModal"', 'id="leisureModal"',
                       'id="leisureHistoryModal"', 'id="householdEventModal"',
                       'id="memberDepartureModal"', 'id="householdEventTimeline"'):
            self.assertIn(marker, page)

    def test_sidebar_families_collapsible(self):
        """Panneau latéral allégé : chaque famille est un bouton repliable."""
        page = self.client.get("/").get_data(as_text=True)
        # Chaque légende de famille est un bouton qui pilote sa famille.
        for cle in ('budget', 'foyer', 'protection', 'fiscal', 'projets'):
            self.assertIn(f'id="nav-group-{cle}"', page)
            self.assertIn(f'data-nav-toggle="{cle}"', page)
            self.assertIn(f'aria-controls="nav-group-{cle}"', page)
        self.assertIn('aria-expanded="true"', page)
        # La légende n’est plus un simple titre : un chevron signale le repli.
        self.assertEqual(page.count('class="nav-chevron"'), 5)
        self.assertNotIn('<div class="nav-caption">', page,
                         "Les légendes doivent être des boutons, plus des titres")
        # Commande globale : tout replier / tout déplier.
        self.assertIn('id="navToggleAll"', page)
        self.assertIn('Tout replier', page)
        # Le comportement (état mémorisé, ouverture de la famille active) est dans app.js.
        app_js = (Path(__file__).resolve().parent.parent / 'static' / 'js' / 'app.js').read_text(encoding='utf-8')
        for marqueur in ('function appliquerFamillesNav', 'function basculerFamilleNav',
                         'function basculerToutesFamilles', 'function ouvrirFamilleDeLaVue',
                         'function familleDeLaVue', "gestimenage_nav_familles"):
            self.assertIn(marqueur, app_js)
        # setView ouvre la famille de l’écran demandé (un lien d’alerte ne mène pas
        # vers une entrée restée repliée) puis réapplique l’état.
        depart = app_js.index('function setView(name, options = {}) {')
        corps = app_js[depart:app_js.index('\n}', depart)]
        self.assertIn('ouvrirFamilleDeLaVue(name);', corps)
        self.assertIn('appliquerFamillesNav();', corps)
        # Le style replie réellement les entrées de la famille.
        css = (Path(__file__).resolve().parent.parent / 'static' / 'css' / 'app.css').read_text(encoding='utf-8')
        self.assertIn('.nav-group.is-collapsed .nav-item{display:none}', css)
        self.assertIn('.nav-group.is-collapsed .nav-chevron', css)

    @staticmethod
    def months_back(year: int, month: int, offset: int) -> tuple[int, int]:
        """Année et mois situés `offset` mois avant (year, month)."""
        total = year * 12 + (month - 1) - offset
        return total // 12, total % 12 + 1

    def add_settled(self, account_id: int, year: int, month: int, day: int, kind: str, label: str,
                    amount: float, category: str) -> None:
        created = self.client.post("/api/transactions", json={
            "date": f"{year}-{month:02d}-{day:02d}", "kind": kind, "label": label, "amount": amount,
            "account_id": account_id,
            "allocations": [{"category": category, "amount": amount}],
        })
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.get_json()["validated"], 1, f"{label} doit être validée d’office")

    def test_assistant_budget_avis_tendances_et_statistiques_annuelles(self):
        today = budget_app.date.today()
        year_now, month_now = today.year, today.month
        account = self.client.post("/api/savings", json={
            "name": "Compte du ménage", "account_type": "Compte courant", "member_id": None,
            "balance": 2500, "operations_account": True,
        }).get_json()
        self.assertEqual(
            self.client.put("/api/savings/operations", json={"ids": [account["id"]]}).status_code, 200)

        # Trois mois : le mois -2 est déficitaire, le mois -1 équilibré, le mois en cours confortable.
        y2, m2 = self.months_back(year_now, month_now, 2)
        y1, m1 = self.months_back(year_now, month_now, 1)
        self.add_settled(account["id"], y2, m2, 5, "income", "Salaire", 1000, "Salaire")
        self.add_settled(account["id"], y2, m2, 6, "expense", "Courses", 2200, "Courses")
        self.add_settled(account["id"], y1, m1, 5, "income", "Salaire", 2800, "Salaire")
        self.add_settled(account["id"], y1, m1, 6, "expense", "Courses", 1000, "Courses")
        self.add_settled(account["id"], year_now, month_now, 5, "income", "Salaire", 3000, "Salaire")
        self.add_settled(account["id"], year_now, month_now, 6, "expense", "Courses", 1200, "Courses")
        self.add_settled(account["id"], year_now, month_now, 7, "expense", "Logement", 400, "Logement")

        dashboard = self.client.get(
            f"/api/dashboard?year={year_now}&period=month&month={month_now}").get_json()
        advice = dashboard["advice"]
        split = advice["split"]
        self.assertEqual(split["expense"], 1600)
        self.assertGreaterEqual(split["income"], 3000, "Les recettes introduites doivent figurer dans le partage")
        self.assertEqual(split["remainder"], round(split["income"] - 1600, 2))
        self.assertIsNotNone(split["expense_ratio"])
        self.assertEqual(split["net_balance"], round(split["net_income"] - split["net_expense"], 2))

        # Tendances : mois -1, mois -2 puis base annuelle (moyenne des mois renseignés).
        trends = {item["key"]: item for item in advice["trends"]}
        self.assertEqual([item["key"] for item in advice["trends"]][:2], ["m-1", "m-2"])
        self.assertIn("annee", trends)
        previous = trends["m-1"]
        self.assertEqual((previous["ref_income"], previous["ref_expense"]), (2800, 1000))
        self.assertEqual((previous["expense_delta"], previous["expense_change"]), (600, 60.0))
        self.assertEqual(trends["m-2"]["ref_expense"], 2200)
        self.assertEqual((trends["m-2"]["expense_delta"], trends["m-2"]["expense_change"]), (-600, -27.3))

        # Observations : tons variés, aucun jugement, chiffres présents.
        tones = {item["tone"] for item in advice["observations"]}
        self.assertIn("positive", tones)
        self.assertIn("watch", tones)
        titles = " | ".join(item["title"] for item in advice["observations"])
        self.assertIn("Budget équilibré", titles)
        self.assertIn("Dépenses en hausse de 60,0 %", titles)
        self.assertIn("Dépenses en baisse de 27,3 %", titles)
        self.assertIn("Poste le plus lourd : Courses", titles)
        for item in advice["observations"]:
            self.assertIn(item["tone"], ("positive", "watch", "info"))
            self.assertTrue(item["title"] and item["detail"])

        # Statistiques annuelles de la période Année.
        year_dashboard = self.client.get(f"/api/dashboard?year={year_now}&period=year").get_json()
        annual = year_dashboard["advice"]["annual"]
        self.assertIsNotNone(annual, "La période Année doit fournir les statistiques annuelles")
        in_year = [
            (expense, income)
            for (year, expense, income) in ((y2, 2200, 1000), (y1, 1000, 2800), (year_now, 1600, 3000))
            if year == year_now
        ]
        tracked = len(in_year)
        self.assertEqual(annual["months_tracked"], tracked)
        self.assertEqual(annual["months_elapsed"], month_now)
        self.assertEqual(len(annual["month_balances"]), 12)
        self.assertAlmostEqual(
            annual["average_expense"], round(sum(row[0] for row in in_year) / tracked, 2), places=2)
        self.assertEqual(annual["top_categories"][0]["category"], "Courses")
        self.assertIn("moyenne", [item["key"] for item in year_dashboard["advice"]["trends"]])
        deficit = annual["difficult_months"]
        if y2 == year_now:
            self.assertEqual(len(deficit), 1)
            self.assertEqual((deficit[0]["label"], deficit[0]["gap"]), (annual["difficult_months"][0]["label"], 1200))
            self.assertEqual(annual["difficult_total"], 1200)
            self.assertIn("mois où les dépenses dépassent les entrées",
                          " | ".join(item["title"] for item in year_dashboard["advice"]["observations"]))
        else:
            self.assertEqual(deficit, [])

        # Reste à classer : une dépense « À classer » validée est comptée et signalée.
        self.add_settled(account["id"], year_now, month_now, 8, "expense", "Achat à classer", 90, "À classer")
        year_dashboard = self.client.get(f"/api/dashboard?year={year_now}&period=year").get_json()
        annual = year_dashboard["advice"]["annual"]
        self.assertEqual((annual["unclassified_count"], annual["unclassified_total"]), (1, 90.0))

        # Opérations à valider : signalées sans entrer dans les totaux.
        before = annual["months_tracked"]
        pending = self.client.post("/api/transactions", json={
            "date": f"{year_now}-{month_now:02d}-10", "kind": "expense", "label": "Prime à valider",
            "amount": 120, "next_month": True, "account_id": account["id"],
            "allocations": [{"category": "Assurances", "amount": 120}],
        })
        self.assertEqual(pending.status_code, 201)
        self.assertEqual(pending.get_json()["validated"], 0)
        year_dashboard = self.client.get(f"/api/dashboard?year={year_now}&period=year").get_json()
        self.assertEqual(year_dashboard["advice"]["annual"]["pending_count"], 1)
        self.assertEqual(year_dashboard["advice"]["annual"]["months_tracked"], before)

    def test_alertes_systeme_calculees_et_extinction(self):
        today = budget_app.date.today()
        year_now, month_now = today.year, today.month

        # Sans compte des opérations : l’alerte est là, avec la forme attendue.
        payload = self.client.get("/api/alerts").get_json()
        self.assertEqual(payload["count"], len(payload["alerts"]))
        self.assertTrue(payload["generated_at"])
        self.assertEqual(set(payload["counts"]), {"urgent", "attention", "info"})
        self.assertIn("comptes", [item["type"] for item in payload["alerts"]])
        for item in payload["alerts"]:
            for key in ("id", "gravite", "type", "type_label", "title", "message", "view", "action"):
                self.assertIn(key, item)
            self.assertIn(item["gravite"], ("urgent", "attention", "info"))

        # Désigner un compte des opérations : l’alerte s’éteint d’elle-même (état, pas évènement).
        account = self.client.post("/api/savings", json={
            "name": "Compte du ménage", "account_type": "Compte courant", "member_id": None,
            "balance": 4000, "operations_account": True,
        }).get_json()
        self.assertEqual(
            self.client.put("/api/savings/operations", json={"ids": [account["id"]]}).status_code, 200)
        payload = self.client.get("/api/alerts").get_json()
        self.assertNotIn("comptes", [item["type"] for item in payload["alerts"]])
        self.assertEqual(
            payload["counts"]["urgent"] + payload["counts"]["attention"] + payload["counts"]["info"],
            payload["count"])

        # Mois en cours sans recette : déficit signalé.
        self.add_settled(account["id"], year_now, month_now, 6, "expense", "Courses", 500, "Courses")
        payload = self.client.get("/api/alerts").get_json()
        deficit = next((item for item in payload["alerts"] if item["type"] == "deficit"), None)
        self.assertIsNotNone(deficit, "Des dépenses sans recette doivent déclencher une alerte de déficit")
        self.assertEqual(deficit["view"], "overview")

        # Une recette équilibre le mois : l’alerte disparaît sans aucune écriture d’état.
        self.add_settled(account["id"], year_now, month_now, 5, "income", "Salaire", 500, "Salaire")
        payload = self.client.get("/api/alerts").get_json()
        self.assertNotIn("deficit", [item["type"] for item in payload["alerts"]])

        # Dépense « À classer » : alerte d’information.
        self.add_settled(account["id"], year_now, month_now, 7, "expense", "Achat à classer", 80, "À classer")
        payload = self.client.get("/api/alerts").get_json()
        classified = next((item for item in payload["alerts"] if item["type"] == "a_classer"), None)
        self.assertIsNotNone(classified)
        self.assertEqual(classified["gravite"], "info")

        # Opération à valider : alerte comptée, puis éteinte par la validation.
        pending = self.client.post("/api/transactions", json={
            "date": f"{year_now}-{month_now:02d}-09", "kind": "expense", "label": "Prime à valider",
            "amount": 120, "next_month": True, "account_id": account["id"],
            "allocations": [{"category": "Assurances", "amount": 120}],
        }).get_json()
        payload = self.client.get("/api/alerts").get_json()
        waiting = next((item for item in payload["alerts"] if item["type"] == "a_valider"), None)
        self.assertIsNotNone(waiting)
        self.assertEqual(waiting["view"], "transactions")
        self.assertEqual(self.client.post(f"/api/transactions/{pending['id']}/validate").status_code, 200)
        payload = self.client.get("/api/alerts").get_json()
        self.assertNotIn("a_valider", [item["type"] for item in payload["alerts"]])

        # Police active dont la date de fin est dépassée : alerte d’information.
        company = self.client.post("/api/insurance/companies", json={"name": "Assureur Alerte"}).get_json()
        policy = self.client.post("/api/insurance/policies", json={
            "label": "Habitation échue", "policy_type": "Habitation / Maison", "insurer_id": company["id"],
            "premium": 60, "frequency": "Mensuel", "status": "Active", "category": "Assurances",
            "end_date": (today - timedelta(days=10)).isoformat(),
        })
        self.assertEqual(policy.status_code, 201)
        payload = self.client.get("/api/alerts").get_json()
        expired = next((item for item in payload["alerts"] if item["type"] == "assurance_echeance"), None)
        self.assertIsNotNone(expired, "Une police active échue doit remonter")
        self.assertEqual(expired["view"], "protection")

        # La cloche et la boîte à outils sont présentes dans l’interface.
        page = self.client.get("/").get_data(as_text=True)
        for marker in ('id="alertsTool"', 'id="alertsBell"', 'id="alertsPanel"', 'id="alertsList"',
                       'id="toolboxTool"', 'id="toolboxButton"', 'id="toolboxPanel"',
                       'id="toolWindows"', 'id="advicePanel"', 'id="adviceAnnual"'):
            self.assertIn(marker, page)
        self.assertIn('data-tool="calculator"', page)
        self.assertIn('data-tool="notes"', page)

    def test_sauvegarde_creation_liste_telechargement_et_suppression(self):
        status = self.client.get("/api/backup").get_json()
        self.assertTrue(status["enabled"])
        self.assertFalse(status["demo"])
        self.assertEqual(status["settings"], {"auto": False, "frequency": "daily", "keep": 7})
        self.assertEqual((status["count"], status["backups"]), (0, []))
        self.assertEqual([item["key"] for item in status["frequencies"]], ["daily", "weekly", "monthly"])
        self.assertEqual(status["state"]["last_at"], "")

        # Données réelles dans la base avant la copie.
        self.assertEqual(self.client.post("/api/members", json={"name": "Camille"}).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-03-05", "kind": "expense", "label": "Courses", "amount": 50,
            "allocations": [{"category": "Courses", "amount": 50}],
        }).status_code, 201)

        # Créer une copie sur le serveur : fichier contrôlé, listé, annoncé.
        created_response = self.client.post("/api/backup")
        self.assertEqual(created_response.status_code, 201)
        created = created_response.get_json()["created"]
        self.assertRegex(created["name"], r"^gestimenage-manual-\d{8}-\d{6}(-\d+)?\.sqlite3$")
        self.assertEqual(created["kind"], "manual")
        self.assertGreater(created["size"], 0)
        backup_path = budget_app._backup_dir_path() / created["name"]
        self.assertTrue(backup_path.exists(), "La copie doit exister dans le dossier de sauvegarde")
        # La copie contient bel et bien les données (ce n’est pas un fichier vide ou factice).
        counts = budget_app._backup_validate_source(backup_path)
        self.assertEqual(counts["members"], 1)
        self.assertEqual(counts["transactions"], 1)

        listed = self.client.get("/api/backup").get_json()
        self.assertEqual(listed["count"], 1)
        self.assertEqual(listed["backups"][0]["name"], created["name"])
        self.assertEqual(listed["state"]["last_file"], created["name"])
        self.assertEqual(listed["state"]["last_kind"], "manual")
        self.assertTrue(listed["state"]["last_at_label"])

        # Téléchargement d’une copie existante : en pièce jointe, au format SQLite.
        download = self.client.get(f"/api/backup/{created['name']}/download")
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment", download.headers.get("Content-Disposition", ""))
        self.assertIn(created["name"], download.headers.get("Content-Disposition", ""))
        self.assertTrue(download.data.startswith(b"SQLite format 3\x00"))
        download.close()  # referme le fichier (Windows le verrouille sinon).

        # Téléchargement direct de la base (copie cohérente fabriquée à la demande).
        direct = self.client.get("/api/backup/download")
        self.assertEqual(direct.status_code, 200)
        self.assertTrue(direct.data.startswith(b"SQLite format 3\x00"))
        self.assertIn("attachment", direct.headers.get("Content-Disposition", ""))
        self.assertGreater(len(direct.data), 1024)
        direct.close()

        # Réglages de l’automatisation, validés.
        saved = self.client.put("/api/settings", json={"backup": {
            "auto": True, "frequency": "weekly", "keep": 3}})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.get_json()["backup"], {"auto": True, "frequency": "weekly", "keep": 3})
        self.assertEqual(self.client.get("/api/settings").get_json()["backup"],
                         {"auto": True, "frequency": "weekly", "keep": 3})
        for invalid in ({"frequency": "horaire"}, {"keep": 0}, {"keep": 31}, {"keep": "deux"},
                        {"auto": "oui"}, {"keep": True}):
            with self.subTest(reglage=invalid):
                self.assertEqual(self.client.put("/api/settings", json={"backup": invalid}).status_code, 400)
        self.assertEqual(self.client.put("/api/settings", json={"backup": "oui"}).status_code, 400)

        # Suppression d’une copie : la base courante et les données ne bougent pas.
        removed = self.client.delete(f"/api/backup/{created['name']}")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.get_json()["deleted"], created["name"])
        self.assertFalse(backup_path.exists())
        self.assertEqual(self.client.get("/api/backup").get_json()["count"], 0)
        # Plus aucune copie : l’état est recalé et l’alerte de sauvegarde revient.
        self.assertEqual(removed.get_json()["state"]["last_at"], "")
        self.assertEqual(removed.get_json()["state"]["last_file"], "")
        alerts = self.client.get("/api/alerts").get_json()["alerts"]
        self.assertIn("sauvegarde", [item["type"] for item in alerts])
        self.assertEqual(self.client.delete(f"/api/backup/{created['name']}").status_code, 404)
        # Nom hors du dossier de sauvegarde : refusé.
        self.assertEqual(self.client.delete("/api/backup/..%2Fgestimenage.sqlite3").status_code, 404)
        self.assertEqual(self.client.get("/api/backup/gestimenage-manual-20260101-000000.sqlite3/download").status_code, 404)
        self.assertEqual(len(self.client.get("/api/members").get_json()), 1)

    def test_sauvegarde_automatique_frequence_et_retention(self):
        # Le contrôle périodique ne fausse pas les mesures de ce test.
        budget_app._BACKUP_TICK_AT = budget_app.time.monotonic() + 10 ** 6
        self.assertIsNone(budget_app._backup_run_if_due(), "Automatisation désactivée : rien à créer")
        self.assertEqual(self.client.put("/api/settings", json={"backup": {
            "auto": True, "frequency": "daily", "keep": 3}}).status_code, 200)

        first = budget_app._backup_run_if_due()
        self.assertIsNotNone(first, "La première sauvegarde automatique doit être créée")
        self.assertEqual(first["kind"], "auto")
        self.assertTrue((budget_app._backup_dir_path() / first["name"]).exists())
        # La fréquence n’est pas encore écoulée : pas de nouvelle copie.
        self.assertIsNone(budget_app._backup_run_if_due())

        # Fréquence écoulée (dernière copie vieille de deux jours) : elle repart.
        with budget_app.connect_db() as db:
            state = budget_app._backup_state(db)
            state["last_at"] = (budget_app.datetime.now()
                                - budget_app.timedelta(days=2)).isoformat(timespec="seconds")
            budget_app._set_setting(db, "backup_state", state)
        second = budget_app._backup_run_if_due()
        self.assertIsNotNone(second)
        self.assertNotEqual(second["name"], first["name"])
        self.assertEqual(self.client.get("/api/backup").get_json()["state"]["last_kind"], "auto")

        # « Chaque mois » attend trente jours.
        self.assertEqual(self.client.put("/api/settings", json={"backup": {
            "auto": True, "frequency": "monthly", "keep": 3}}).status_code, 200)
        self.assertIsNone(budget_app._backup_run_if_due())

        # Rétention : on repart d’un dossier vide pour mesurer précisément quelles
        # copies restent, et vérifier que la dernière « avant restauration » est protégée.
        self.assertEqual(self.client.put("/api/settings", json={"backup": {
            "auto": False, "frequency": "monthly", "keep": 2}}).status_code, 200)
        for item in budget_app._backup_files():
            item["path"].unlink()
        reserved = budget_app._backup_create("avant-restauration")
        directory = budget_app._backup_dir_path()
        base = budget_app.time.time() - 500
        manual_names = []
        for index in range(3):
            info = budget_app._backup_create("manual")
            path = directory / info["name"]
            os.utime(path, (base + index * 10, base + index * 10))
            manual_names.append(info["name"])
        budget_app._backup_prune(2)
        remaining = [item["name"] for item in budget_app._backup_files()]
        self.assertEqual(sorted(remaining), sorted([manual_names[1], manual_names[2], reserved["name"]]))
        self.assertNotIn(manual_names[0], remaining, "La copie la plus ancienne doit être retirée")

    def test_restauration_depuis_le_serveur_et_depuis_un_fichier(self):
        budget_app._BACKUP_TICK_AT = budget_app.time.monotonic() + 10 ** 6
        self.assertEqual(self.client.post("/api/members", json={"name": "Camille Avant"}).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-03-05", "kind": "expense", "label": "Courses", "amount": 50,
            "allocations": [{"category": "Courses", "amount": 50}],
        }).status_code, 201)
        created = self.client.post("/api/backup").get_json()["created"]
        backup_path = budget_app._backup_dir_path() / created["name"]

        # Données ajoutées APRÈS la copie : elles doivent disparaître à la restauration.
        self.assertEqual(self.client.post("/api/members", json={"name": "Léa Après"}).status_code, 201)
        self.assertEqual(self.client.post("/api/transactions", json={
            "date": "2026-03-06", "kind": "expense", "label": "Après la copie", "amount": 70,
            "allocations": [{"category": "Courses", "amount": 70}],
        }).status_code, 201)
        self.assertIn("Léa Après", [item["name"] for item in self.client.get("/api/members").get_json()])

        # 1) Restauration depuis une copie du serveur.
        restored = self.client.post("/api/backup/restore", json={"name": created["name"]})
        self.assertEqual(restored.status_code, 200)
        payload = restored.get_json()
        self.assertTrue(payload["restored"])
        self.assertEqual(payload["source"], created["name"])
        self.assertEqual(payload["safety_backup"]["kind"], "avant-restauration")
        self.assertGreaterEqual(payload["counts"]["members"], 1)
        self.assertGreaterEqual(payload["counts"]["transactions"], 1)
        member_names = [item["name"] for item in self.client.get("/api/members").get_json()]
        self.assertEqual(member_names, ["Camille Avant"])
        labels = [item["label"] for item in self.client.get("/api/transactions?year=2026&month=3").get_json()]
        self.assertEqual(labels, ["Courses"])

        # L’état garde la trace de la restauration ; la copie de sécurité est listée
        # et contient l’état d’avant la restauration (les deux membres d’alors).
        after = self.client.get("/api/backup").get_json()
        self.assertTrue(after["state"]["restored_at"])
        self.assertEqual(after["state"]["restored_from"], created["name"])
        self.assertEqual(after["state"]["last_error"], "")
        kinds = [item["kind"] for item in after["backups"]]
        self.assertIn("avant-restauration", kinds)
        safety = next(item for item in after["backups"] if item["kind"] == "avant-restauration")
        safety_counts = budget_app._backup_validate_source(budget_app._backup_dir_path() / safety["name"])
        self.assertEqual(safety_counts["members"], 2, "La copie de sécurité doit contenir l’état d’avant")
        self.assertEqual(safety_counts["transactions"], 2)

        # Les alertes restent calculables après restauration.
        self.assertEqual(self.client.get("/api/alerts").status_code, 200)

        # 2) Restauration depuis un fichier envoyé (comme un téléchargement sur le poste).
        self.assertEqual(self.client.post("/api/members", json={"name": "Après fichier"}).status_code, 201)
        upload = self.client.post("/api/backup/restore", data={
            "file": (BytesIO(backup_path.read_bytes()), "gestimenage-poste.sqlite3"),
        }, content_type="multipart/form-data")
        self.assertEqual(upload.status_code, 200)
        self.assertEqual(upload.get_json()["source"], "gestimenage-poste.sqlite3")
        self.assertEqual([item["name"] for item in self.client.get("/api/members").get_json()], ["Camille Avant"])

        # 3) Fichiers refusés, sans jamais toucher à la base en service.
        not_sqlite = self.client.post("/api/backup/restore", data={
            "file": (BytesIO(b"ceci n est pas une base"), "notes.txt")}, content_type="multipart/form-data")
        self.assertEqual(not_sqlite.status_code, 400)
        self.assertIn("SQLite", not_sqlite.get_json()["error"])
        empty = self.client.post("/api/backup/restore", data={
            "file": (BytesIO(b""), "vide.sqlite3")}, content_type="multipart/form-data")
        self.assertEqual(empty.status_code, 400)
        self.assertIn("vide", empty.get_json()["error"].lower())
        # Base SQLite étrangère (sans les tables de GestiMénage).
        directory = budget_app._backup_dir_path()
        foreign_path = directory / "etrangere.sqlite3"
        foreign = budget_app.sqlite3.connect(foreign_path)
        foreign.execute("CREATE TABLE foo (id INTEGER)")
        foreign.commit()
        foreign.close()
        foreign_bytes = foreign_path.read_bytes()
        foreign_path.unlink()
        foreign_response = self.client.post("/api/backup/restore", data={
            "file": (BytesIO(foreign_bytes), "autre.sqlite3")}, content_type="multipart/form-data")
        self.assertEqual(foreign_response.status_code, 400)
        self.assertIn("tables", foreign_response.get_json()["error"])
        unknown = self.client.post("/api/backup/restore", json={"name": "gestimenage-manual-20200101-000000.sqlite3"})
        self.assertEqual(unknown.status_code, 400)
        # La base en service est intacte après tous ces refus.
        self.assertEqual([item["name"] for item in self.client.get("/api/members").get_json()], ["Camille Avant"])
        self.assertEqual(len(self.client.get("/api/transactions?year=2026&month=3").get_json()), 1)

    def test_alerte_sauvegarde_absente_en_echec_et_en_retard(self):
        budget_app._BACKUP_TICK_AT = budget_app.time.monotonic() + 10 ** 6

        # Aucune copie : alerte d’information qui renvoie vers les Paramètres.
        alerts = self.client.get("/api/alerts").get_json()["alerts"]
        missing = next((item for item in alerts if item["type"] == "sauvegarde"), None)
        self.assertIsNotNone(missing)
        self.assertEqual(missing["gravite"], "info")
        self.assertIn("Aucune sauvegarde", missing["title"])
        self.assertEqual(missing["view"], "parametres")

        # Une copie créée : l’alerte s’éteint d’elle-même.
        self.assertEqual(self.client.post("/api/backup").status_code, 201)
        alerts = self.client.get("/api/alerts").get_json()["alerts"]
        self.assertNotIn("sauvegarde", [item["type"] for item in alerts])

        # Échec enregistré : alerte d’attention.
        with budget_app.connect_db() as db:
            state = budget_app._backup_state(db)
            state["last_error"] = "disque plein"
            state["last_error_at"] = budget_app.datetime.now().isoformat(timespec="seconds")
            budget_app._set_setting(db, "backup_state", state)
        alerts = self.client.get("/api/alerts").get_json()["alerts"]
        failure = next((item for item in alerts if item["type"] == "sauvegarde"), None)
        self.assertIsNotNone(failure)
        self.assertEqual(failure["gravite"], "attention")
        self.assertIn("échec", failure["title"].lower())
        self.assertIn("disque plein", failure["message"])

        # Échec effacé, automatisation quotidienne en retard (dernière copie il y a 5 jours).
        with budget_app.connect_db() as db:
            state = budget_app._backup_state(db)
            state["last_error"] = ""
            state["last_error_at"] = ""
            state["last_at"] = (budget_app.datetime.now()
                                - budget_app.timedelta(days=5)).isoformat(timespec="seconds")
            budget_app._set_setting(db, "backup_state", state)
            budget_app._set_setting(db, "backup", {"auto": True, "frequency": "daily", "keep": 5})
        alerts = self.client.get("/api/alerts").get_json()["alerts"]
        late = next((item for item in alerts if item["type"] == "sauvegarde"), None)
        self.assertIsNotNone(late, "Une sauvegarde automatique en retard doit remonter")
        self.assertIn("retard", late["title"].lower())
        self.assertEqual(late["view"], "parametres")

        # Une sauvegarde fraîche l’éteint : l’alerte suit l’état, rien n’est stocké.
        with budget_app.connect_db() as db:
            state = budget_app._backup_state(db)
            state["last_at"] = budget_app.datetime.now().isoformat(timespec="seconds")
            budget_app._set_setting(db, "backup_state", state)
        alerts = self.client.get("/api/alerts").get_json()["alerts"]
        self.assertNotIn("sauvegarde", [item["type"] for item in alerts])

    def test_interface_sauvegarde_presente_dans_les_parametres(self):
        page = self.client.get("/").get_data(as_text=True)
        for marker in ('id="settingsBackupPanel"', 'id="backupAuto"', 'id="backupFrequency"',
                       'id="backupKeep"', 'id="saveBackupSettings"', 'id="downloadBackup"',
                       'id="createBackup"', 'id="restoreBackupFile"', 'id="restoreBackupUpload"',
                       'id="backupState"', 'id="backupList"', 'id="backupBadge"'):
            self.assertIn(marker, page)
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        for marker in ("function renderBackup", "function loadBackup", "function saveBackupSettings",
                       "function createBackupOnServer", "function downloadBackupNow",
                       "function restoreBackupFromServer", "function restoreBackupFromFile",
                       "function runBackupRestore", "data-backup-restore", "data-backup-delete"):
            self.assertIn(marker, script)
        # La section est chargée à l’ouverture des Paramètres.
        self.assertIn("renderSettings(data);\n    await loadBackup();", script)



class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class AuthTests(unittest.TestCase):
    """Connexion sécurisée : session, mot de passe (scrypt), Google OAuth 2.0 / OIDC, CSRF."""

    EMAIL = "john@example.be"
    PASSWORD = "motdepasse-solide-2026"
    SETUP_CODE = "TEST-CODE-123"

    @classmethod
    def setUpClass(cls):
        cls._previous_auth = budget_app.app.config.get("AUTH_REQUIRED", True)
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=True)

    @classmethod
    def tearDownClass(cls):
        budget_app.app.config["AUTH_REQUIRED"] = cls._previous_auth
        budget_app._auth_failures.clear()
        os.environ.pop("GESTIMENAGE_SETUP_CODE", None)

    def setUp(self):
        with budget_app.connect_db() as db:
            db.execute("DELETE FROM app_settings")
        budget_app._auth_failures.clear()
        os.environ["GESTIMENAGE_SETUP_CODE"] = self.SETUP_CODE
        self.client = budget_app.app.test_client()

    # ---- aides ----

    def _csrf_from_page(self, html):
        match = re.search(r'name="csrf_token" value="([^"]+)"', html) or re.search(r'name="csrf-token" content="([^"]+)"', html)
        self.assertIsNotNone(match, "Jeton CSRF introuvable dans la page")
        return match.group(1)

    def _configure_password(self, password=None):
        password = password or self.PASSWORD
        with budget_app.connect_db() as db:
            budget_app._set_auth_config(db, {
                "google_client_id": "", "google_client_secret": "", "allowed_emails": [],
                "password_hash": budget_app.generate_password_hash(password, method="scrypt"), "version": 1,
            })
        return password

    def _configure_google(self):
        with budget_app.connect_db() as db:
            current = budget_app._auth_config(db)
            budget_app._set_auth_config(db, {
                **current,
                "google_client_id": "cid-123.apps.googleusercontent.com",
                "google_client_secret": "GOCSPX-secret-test",
                "allowed_emails": [self.EMAIL],
            })

    def _login_password(self, client=None, password=None):
        client = client or self.client
        page = client.get("/login")
        self.assertEqual(page.status_code, 200)
        csrf = self._csrf_from_page(page.get_data(as_text=True))
        return client.post("/auth/login", data={"password": password or self.PASSWORD, "csrf_token": csrf})

    def _csrf_header(self, client=None):
        client = client or self.client
        page = client.get("/")
        self.assertEqual(page.status_code, 200)
        return self._csrf_from_page(page.get_data(as_text=True))

    # ---- tests ----

    def test_auth_requires_login_session_csrf_and_logout(self):
        # Sans session : API refusée (401), pages redirigées vers /login.
        api_response = self.client.get("/api/bootstrap")
        self.assertEqual(api_response.status_code, 401)
        self.assertTrue(api_response.get_json()["auth_required"])
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertIn("/login", self.client.get("/").headers["Location"])
        self.assertEqual(self.client.get("/static/css/app.css").status_code, 302)

        # Première configuration : formulaire avec code de configuration.
        page = self.client.get("/login")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("Code de configuration", html)
        csrf = self._csrf_from_page(html)
        # Mauvais code : refus, toujours pas connecté.
        wrong_code = self.client.post("/auth/setup", data={
            "csrf_token": csrf, "setup_code": "MAUVAIS-CODE", "password": self.PASSWORD, "confirm_password": self.PASSWORD,
        })
        self.assertEqual(wrong_code.status_code, 302)
        self.assertIn("error=setup_code", wrong_code.headers["Location"])
        self.assertEqual(self.client.get("/api/bootstrap").status_code, 401)
        # Code correct mais mot de passe trop court : refus.
        page = self.client.get("/login")
        csrf = self._csrf_from_page(page.get_data(as_text=True))
        short = self.client.post("/auth/setup", data={
            "csrf_token": csrf, "setup_code": self.SETUP_CODE, "password": "court", "confirm_password": "court",
        })
        self.assertIn("error=password_short", short.headers["Location"])
        # Code correct et mot de passe valide : le compte est créé et la session ouverte.
        page = self.client.get("/login")
        csrf = self._csrf_from_page(page.get_data(as_text=True))
        created = self.client.post("/auth/setup", data={
            "csrf_token": csrf, "setup_code": self.SETUP_CODE,
            "password": self.PASSWORD, "confirm_password": self.PASSWORD,
        })
        self.assertEqual(created.status_code, 302)
        self.assertEqual(created.headers["Location"], "/")
        boot = self.client.get("/api/bootstrap")
        self.assertEqual(boot.status_code, 200)
        auth_info = boot.get_json()["auth"]
        self.assertEqual((auth_info["required"], auth_info["method"], auth_info["password_set"], auth_info["configured"]),
                         (True, "password", True, True))
        # Le mot de passe n’est jamais stocké en clair.
        with budget_app.connect_db() as db:
            stored = budget_app._auth_config(db)
        self.assertNotIn(self.PASSWORD, stored["password_hash"])
        self.assertTrue(stored["password_hash"].startswith("scrypt:"))

        # CSRF : toute modification sans jeton valide est refusée.
        payload = {"date": "2026-11-01", "kind": "income", "label": "Salaire", "amount": 100,
                   "allocations": [{"category": "Salaire", "amount": 100}]}
        self.assertEqual(self.client.post("/api/transactions", json=payload).status_code, 403)
        self.assertEqual(self.client.post("/api/transactions", json=payload,
                                          headers={"X-Gesti-CSRF": "mauvais"}).status_code, 403)
        csrf = self._csrf_header()
        # Origine étrangère refusée même avec le bon jeton.
        self.assertEqual(self.client.post("/api/transactions", json=payload,
                                          headers={"X-Gesti-CSRF": csrf, "Origin": "http://evil.example"}).status_code, 403)
        # Requête légitime (même origine, bon jeton) acceptée.
        self.assertEqual(self.client.post("/api/transactions", json=payload, headers={"X-Gesti-CSRF": csrf}).status_code, 201)

        # Déconnexion : le jeton CSRF est exigé, puis la session est fermée.
        self.assertEqual(self.client.post("/auth/logout").status_code, 403)
        logout = self.client.post("/auth/logout", headers={"X-Gesti-CSRF": csrf})
        self.assertEqual(logout.status_code, 302)
        self.assertEqual(self.client.get("/api/bootstrap").status_code, 401)

        # Connexion : mauvais mot de passe refusé, bon mot de passe accepté.
        wrong = self._login_password(password="ce-nest-pas-le-bon")
        self.assertIn("error=password", wrong.headers["Location"])
        self.assertEqual(self.client.get("/api/bootstrap").status_code, 401)
        ok = self._login_password()
        self.assertEqual(ok.status_code, 302)
        self.assertEqual(ok.headers["Location"], "/")
        self.assertEqual(self.client.get("/api/bootstrap").status_code, 200)

        # Déjà configuré : le formulaire de première configuration est refusé.
        page = self.client.get("/login")
        # page déconnectée : on crée un client vierge pour voir l’écran de connexion.
        anon = budget_app.app.test_client()
        html = anon.get("/login").get_data(as_text=True)
        self.assertIn("Se connecter", html)
        self.assertNotIn("Code de configuration", html)
        csrf_anon = self._csrf_from_page(html)
        again = anon.post("/auth/setup", data={
            "csrf_token": csrf_anon, "setup_code": self.SETUP_CODE,
            "password": "un-autre-mot-de-passe", "confirm_password": "un-autre-mot-de-passe",
        })
        self.assertIn("error=configured", again.headers["Location"])

    def test_login_page_shows_demo_link_when_configured(self):
        """Le lien « Découvrir GestiMénage » n'apparaît sur /login que si GESTIMENAGE_DEMO_URL est réglée."""
        self._configure_password()
        page = self.client.get("/login").get_data(as_text=True)
        self.assertNotIn('class="login-demo-link"', page)

        previous_url = budget_app.DEMO_URL
        budget_app.DEMO_URL = "https://gestimenage.ljinformatic.be/login"
        try:
            page = self.client.get("/login").get_data(as_text=True)
        finally:
            budget_app.DEMO_URL = previous_url
        self.assertIn('class="login-demo-link" href="https://gestimenage.ljinformatic.be/login"', page)
        self.assertIn("Découvrir GestiMénage", page)

        # En mode démo, ce lien n'a pas de sens : il reste masqué.
        previous_url = budget_app.DEMO_URL
        budget_app.DEMO_URL = "https://gestimenage.ljinformatic.be/login"
        budget_app.app.config["DEMO_MODE"] = True
        try:
            page = self.client.get("/login").get_data(as_text=True)
        finally:
            budget_app.DEMO_URL = previous_url
            budget_app.app.config["DEMO_MODE"] = False
        self.assertNotIn('class="login-demo-link"', page)
        self.assertIn("Découvrir la démo", page)

    def test_auth_password_change_invalidates_other_sessions(self):
        self._configure_password()
        other_client = budget_app.app.test_client()
        self.assertEqual(self._login_password(client=other_client).status_code, 302)
        self.assertEqual(other_client.get("/api/bootstrap").status_code, 200)
        self.assertEqual(self._login_password().status_code, 302)
        csrf = self._csrf_header()

        # Mot de passe actuel obligatoire, longueur minimale, confirmation identique.
        bad = self.client.put("/api/auth/password", json={
            "current_password": "faux", "new_password": "nouveau-mot-de-passe-2026", "confirm_password": "nouveau-mot-de-passe-2026",
        }, headers={"X-Gesti-CSRF": csrf})
        self.assertEqual(bad.status_code, 400)
        self.assertIn("actuel", bad.get_json()["error"])
        too_short = self.client.put("/api/auth/password", json={
            "current_password": self.PASSWORD, "new_password": "court", "confirm_password": "court",
        }, headers={"X-Gesti-CSRF": csrf})
        self.assertEqual(too_short.status_code, 400)
        mismatch = self.client.put("/api/auth/password", json={
            "current_password": self.PASSWORD, "new_password": "nouveau-mot-de-passe-2026", "confirm_password": "autre-mot-de-passe-2026",
        }, headers={"X-Gesti-CSRF": csrf})
        self.assertEqual(mismatch.status_code, 400)

        new_password = "nouveau-mot-de-passe-2026"
        changed = self.client.put("/api/auth/password", json={
            "current_password": self.PASSWORD, "new_password": new_password, "confirm_password": new_password,
        }, headers={"X-Gesti-CSRF": csrf})
        self.assertEqual(changed.status_code, 200)
        self.assertTrue(changed.get_json()["auth"]["password_set"])
        # La session en cours reste valide, l’autre appareil est déconnecté.
        self.assertEqual(self.client.get("/api/bootstrap").status_code, 200)
        self.assertEqual(other_client.get("/api/bootstrap").status_code, 401)
        # L’ancien mot de passe ne fonctionne plus, le nouveau oui.
        fresh = budget_app.app.test_client()
        self.assertIn("error=password", self._login_password(client=fresh, password=self.PASSWORD).headers["Location"])
        self.assertEqual(self._login_password(client=fresh, password=new_password).status_code, 302)
        self.assertEqual(fresh.get("/api/bootstrap").status_code, 200)

    def test_auth_google_flow_and_allowlist(self):
        self._configure_password()
        self.assertEqual(self._login_password().status_code, 302)
        csrf = self._csrf_header()

        # Validation des réglages Google.
        invalid_email = self.client.put("/api/auth/google", json={
            "client_id": "cid.apps.googleusercontent.com", "client_secret": "GOCSPX-x", "allowed_emails": "pas-un-email",
        }, headers={"X-Gesti-CSRF": csrf})
        self.assertEqual(invalid_email.status_code, 400)
        missing_secret = self.client.put("/api/auth/google", json={
            "client_id": "cid.apps.googleusercontent.com", "client_secret": "", "allowed_emails": self.EMAIL,
        }, headers={"X-Gesti-CSRF": csrf})
        self.assertEqual(missing_secret.status_code, 400)
        saved = self.client.put("/api/auth/google", json={
            "client_id": "cid-123.apps.googleusercontent.com",
            "client_secret": "GOCSPX-secret-test",
            "allowed_emails": f" {self.EMAIL.upper()} , autre@example.be , ",
        }, headers={"X-Gesti-CSRF": csrf})
        self.assertEqual(saved.status_code, 200)
        auth_payload = saved.get_json()["auth"]
        self.assertTrue(auth_payload["google_ready"])
        self.assertTrue(auth_payload["google_client_secret_set"])
        self.assertEqual(auth_payload["allowed_emails"], [self.EMAIL, "autre@example.be"])
        # Le secret Google n’est jamais renvoyé au navigateur.
        self.assertNotIn("GOCSPX-secret-test", str(saved.get_json()))
        self.assertNotIn("google_client_secret", auth_payload)
        self.assertTrue(auth_payload["google_redirect_uri"].endswith("/auth/google/callback"))

        # L’écran de connexion propose le bouton Google.
        anon = budget_app.app.test_client()
        login_html = anon.get("/login").get_data(as_text=True)
        self.assertIn("Se connecter avec Google", login_html)
        self.assertIn("/auth/google/start", login_html)

        # Départ du flux : état + PKCE (S256) et redirection vers Google.
        started = anon.get("/auth/google/start?next=/transactions")
        self.assertEqual(started.status_code, 302)
        location = started.headers["Location"]
        self.assertTrue(location.startswith(budget_app.GOOGLE_AUTH_URL))
        query = parse_qs(urlparse(location).query)
        self.assertEqual(query["client_id"], ["cid-123.apps.googleusercontent.com"])
        self.assertEqual(query["response_type"], ["code"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["scope"], ["openid email profile"])
        self.assertTrue(query["redirect_uri"][0].endswith("/auth/google/callback"))
        state = query["state"][0]
        self.assertTrue(query["code_challenge"][0])

        # État inconnu : refus (protection contre la falsification de la requête).
        forged = anon.get("/auth/google/callback?code=abc&state=etat-inconnu")
        self.assertIn("error=google_state", forged.headers["Location"])
        self.assertEqual(anon.get("/api/bootstrap").status_code, 401)

        def start_again(client):
            response = client.get("/auth/google/start?next=/transactions")
            params = parse_qs(urlparse(response.headers["Location"]).query)
            return params["state"][0]

        # Compte Google non autorisé (même si vérifié) : refusé.
        state = start_again(anon)
        with patch.object(budget_app.requests, "post", return_value=_FakeResponse({"access_token": "tok"})) as post_call, \
             patch.object(budget_app.requests, "get", return_value=_FakeResponse({"email": "intrus@example.com", "email_verified": True})):
            denied = anon.get(f"/auth/google/callback?code=abc&state={state}")
        self.assertIn("error=not_allowed", denied.headers["Location"])
        self.assertEqual(anon.get("/api/bootstrap").status_code, 401)
        self.assertEqual(post_call.call_args.args[0], budget_app.GOOGLE_TOKEN_URL)

        # Adresse non vérifiée : refusée même si autorisée.
        state = start_again(anon)
        with patch.object(budget_app.requests, "post", return_value=_FakeResponse({"access_token": "tok"})), \
             patch.object(budget_app.requests, "get", return_value=_FakeResponse({"email": self.EMAIL, "email_verified": False})):
            unverified = anon.get(f"/auth/google/callback?code=abc&state={state}")
        self.assertIn("error=google_unverified", unverified.headers["Location"])
        self.assertEqual(anon.get("/api/bootstrap").status_code, 401)

        # Adresse autorisée et vérifiée : session Google ouverte, redirection vers la page demandée.
        state = start_again(anon)
        with patch.object(budget_app.requests, "post", return_value=_FakeResponse({"access_token": "tok"})), \
             patch.object(budget_app.requests, "get", return_value=_FakeResponse({"email": self.EMAIL.upper(), "email_verified": True})):
            success = anon.get(f"/auth/google/callback?code=abc&state={state}")
        self.assertEqual(success.status_code, 302)
        self.assertEqual(success.headers["Location"], "/transactions")
        boot = anon.get("/api/bootstrap")
        self.assertEqual(boot.status_code, 200)
        self.assertEqual((boot.get_json()["auth"]["method"], boot.get_json()["auth"]["email"]), ("google", self.EMAIL))
        # Le même jeton d’état ne peut pas resservir.
        replay = anon.get(f"/auth/google/callback?code=abc&state={state}")
        self.assertIn("error=google_state", replay.headers["Location"])

        # Retirer l’adresse de la liste autorisée invalide immédiatement la session Google.
        removed = self.client.put("/api/auth/google", json={
            "client_id": "cid-123.apps.googleusercontent.com", "client_secret": "", "allowed_emails": "autre@example.be",
        }, headers={"X-Gesti-CSRF": csrf})
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.get_json()["auth"]["allowed_emails"], ["autre@example.be"])
        self.assertEqual(anon.get("/api/bootstrap").status_code, 401)

        # Désactivation de Google : client ID vidé → réglages effacés.
        disabled = self.client.put("/api/auth/google", json={
            "client_id": "", "client_secret": "", "allowed_emails": self.EMAIL,
        }, headers={"X-Gesti-CSRF": csrf})
        self.assertEqual(disabled.status_code, 200)
        self.assertFalse(disabled.get_json()["auth"]["google_ready"])
        self.assertEqual(disabled.get_json()["auth"]["allowed_emails"], [])

        # Normalisation de la liste d’adresses.
        self.assertEqual(budget_app._auth_allowed_emails(" A@B.be, a@b.be ; c@d.be "), ["a@b.be", "c@d.be"])
        self.assertEqual(budget_app._auth_allowed_emails(["x@y.be", "invalid", ""]), ["x@y.be"])

    def test_auth_secure_cookie_follows_scheme_and_public_origin(self):
        # Derrière le proxy inversé HTTPS du NAS (Synology), le cookie devient « Secure » et
        # l’origine publique est acceptée ; un accès local en HTTP continue de fonctionner.
        self._configure_password()

        def login(client, base_url):
            page = client.get("/login", base_url=base_url)
            csrf = self._csrf_from_page(page.get_data(as_text=True))
            return client.post("/auth/login", data={"password": self.PASSWORD, "csrf_token": csrf}, base_url=base_url)

        # 1. Requête HTTPS (directe ou via proxy) : cookie Secure.
        https_client = budget_app.app.test_client()
        https_login = login(https_client, "https://gestimenage.example.be")
        self.assertEqual(https_login.status_code, 302)
        cookie_header = https_login.headers.get("Set-Cookie", "")
        self.assertIn(budget_app.app.config["SESSION_COOKIE_NAME"], cookie_header)
        self.assertIn("Secure", cookie_header)
        self.assertIn("HttpOnly", cookie_header)
        self.assertEqual(https_client.get("/api/bootstrap", base_url="https://gestimenage.example.be").status_code, 200)

        # 2. Accès local en HTTP après une visite HTTPS : cookie non Secure, connexion acceptée.
        local_client = budget_app.app.test_client()
        local_login = login(local_client, "http://192.168.1.50:5055")
        self.assertEqual(local_login.status_code, 302)
        self.assertNotIn("Secure", local_login.headers.get("Set-Cookie", ""))
        self.assertFalse(budget_app.app.config["SESSION_COOKIE_SECURE"])
        self.assertEqual(local_client.get("/api/bootstrap", base_url="http://192.168.1.50:5055").status_code, 200)

        # 3. En-tête X-Forwarded-Proto: https (proxy Synology sans ProxyFix) → cookie Secure.
        proxy_client = budget_app.app.test_client()
        page = proxy_client.get("/login", base_url="http://localhost:5055")
        csrf = self._csrf_from_page(page.get_data(as_text=True))
        proxy_login = proxy_client.post(
            "/auth/login", data={"password": self.PASSWORD, "csrf_token": csrf},
            base_url="http://localhost:5055", headers={"X-Forwarded-Proto": "https"},
        )
        self.assertEqual(proxy_login.status_code, 302)
        self.assertIn("Secure", proxy_login.headers.get("Set-Cookie", ""))

        # 4. Origine publique acceptée pour une modification derrière le proxy (Host réécrit).
        base_url = "http://192.168.1.50:5055"
        home = local_client.get("/", base_url=base_url)
        self.assertEqual(home.status_code, 200)
        csrf = self._csrf_from_page(home.get_data(as_text=True))
        payload = {"date": "2026-10-01", "kind": "income", "label": "Salaire", "amount": 50,
                   "allocations": [{"category": "Salaire", "amount": 50}]}
        with patch.dict(os.environ, {"GESTIMENAGE_BASE_URL": "https://gestimenage.example.be"}):
            self.assertEqual(local_client.post(
                "/api/transactions", json=payload, base_url=base_url,
                headers={"X-Gesti-CSRF": csrf, "Origin": "https://gestimenage.example.be"},
            ).status_code, 201)
            self.assertEqual(local_client.post(
                "/api/transactions", json=payload, base_url=base_url,
                headers={"X-Gesti-CSRF": csrf, "Origin": "https://autre.example"},
            ).status_code, 403)
            # URI de redirection Google construite sur l’adresse publique configurée.
            self.assertEqual(budget_app._google_redirect_uri(), "https://gestimenage.example.be/auth/google/callback")

        # 5. Proxy de confiance (GESTIMENAGE_TRUST_PROXY=1) : X-Forwarded-Host reconnu.
        previous_trust = budget_app.app.config.get("TRUST_PROXY")
        budget_app.app.config["TRUST_PROXY"] = True
        try:
            forwarded = local_client.post(
                "/api/transactions", json=payload, base_url=base_url,
                headers={"X-Gesti-CSRF": csrf, "Origin": "https://nas.tailnet-name.ts.net",
                         "X-Forwarded-Host": "nas.tailnet-name.ts.net"},
            )
            self.assertEqual(forwarded.status_code, 201)
        finally:
            budget_app.app.config["TRUST_PROXY"] = previous_trust



if __name__ == "__main__":
    unittest.main()
