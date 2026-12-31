# -*- coding: utf-8 -*-
"""Pointage des opérations et jalons de solde des comptes (Lot 1, §6.1/§6.4).

État de pointage distinct de la validation budgétaire :
saisie → pointée (vue sur extrait) → rapprochée (jalon confirmé).
L'écart est reproduit au centime sur un cas connu, le prévisionnel fin
de mois est invariant au seul pointage, et l'isolation par foyer est
vérifiée sur deux bases distinctes (le cœur est isolé par base).
"""
import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault("GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-pointage.sqlite3"))

import app as budget_app


class PointageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        with budget_app.connect_db() as db:
            for table in ("allocations", "transactions", "account_balance_milestones",
                          "recurring", "month_balances", "savings_accounts",
                          "app_settings", "members"):
                db.execute(f"DELETE FROM {table}")

    # ---- utilitaires ---------------------------------------------------
    def compte(self, name="Compte courant du ménage", account_type="Compte courant",
               balance=0.0, operations=1):
        response = self.client.post("/api/savings", json={
            "name": name, "bank": "Banque fictive", "member_id": None,
            "account_type": account_type, "balance": balance,
            "operations_account": operations,
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["id"]

    def operation(self, day, kind, label, amount, account_id):
        response = self.client.post("/api/transactions", json={
            "date": day, "kind": kind, "label": label, "amount": amount,
            "account_id": account_id,
            "allocations": [{"category": "Divers", "amount": amount}],
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def pointer(self, transaction_id, action="pointer"):
        return self.client.post(f"/api/transactions/{transaction_id}/pointage",
                                json={"action": action})

    def jalon(self, account_id, day, balance, confirmed=False, source="extrait"):
        response = self.client.post(f"/api/savings/{account_id}/milestones", json={
            "date": day, "bank_balance": balance, "source": source,
            "note": "Extrait fictif", "confirmed": confirmed,
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def rapprochement(self, account_id):
        response = self.client.get(f"/api/savings/{account_id}/reconciliation")
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    # ---- transitions ---------------------------------------------------
    def test_transitions_saisie_pointee_saisie_et_distinct_validation(self):
        account = self.compte()
        tx = self.operation("2026-01-10", "expense", "Courses fictives", 42.50, account)
        self.assertEqual(tx["pointage_status"], "saisie")
        self.assertEqual(tx["validated"], 1)
        pointed = self.pointer(tx["id"])
        self.assertEqual(pointed.status_code, 200)
        self.assertEqual(pointed.get_json()["pointage_status"], "pointee")
        self.assertEqual(pointed.get_json()["validated"], 1)
        back = self.pointer(tx["id"], "depointer")
        self.assertEqual(back.get_json()["pointage_status"], "saisie")

    def test_ecart_au_centime_cas_connu(self):
        # Cas connu : jalon confirmé 1 000,00 € au 31/01, pointées depuis
        # +2 000,00 − 500,25, solde du compte encodé 2 450,00 €.
        # Théorique = 2 499,75 €, écart = 2 450,00 − 2 499,75 = −49,75 €.
        account = self.compte(balance=2450.00)
        old = self.operation("2026-01-15", "expense", "Ancienne dépense", 100, account)
        self.pointer(old["id"])
        milestone = self.jalon(account, "2026-01-31", 1000.00, confirmed=True)
        self.assertEqual(milestone["reconciled_count"], 1)
        income = self.operation("2026-02-01", "income", "Salaire fictif", 2000, account)
        expense = self.operation("2026-02-03", "expense", "Loyer fictif", 500.25, account)
        self.operation("2026-02-04", "expense", "Non pointée", 100, account)
        self.pointer(income["id"])
        self.pointer(expense["id"])
        detail = self.rapprochement(account)
        self.assertEqual(detail["reference_milestone"]["bank_balance"], 1000.00)
        self.assertEqual(detail["pointed_since_total"], 1499.75)
        self.assertEqual(detail["theoretical_balance"], 2499.75)
        self.assertEqual(detail["gap"], -49.75)
        self.assertEqual(detail["counts"], {"saisie": 1, "pointee": 2, "rapprochee": 1})
        # Explicabilité : formule, entrées, dates, sources.
        inputs = detail["explanation"]["inputs"]
        self.assertIn("Écart =", detail["explanation"]["formula"])
        self.assertEqual(inputs[0]["value"], 1000.00)
        self.assertEqual(inputs[0]["date"], "2026-01-31")
        self.assertEqual(inputs[-1]["value"], -49.75)

    def test_ecart_vers_jalon_non_confirme(self):
        account = self.compte(balance=9999)
        self.jalon(account, "2026-01-31", 1000.00, confirmed=True)
        income = self.operation("2026-02-01", "income", "Salaire fictif", 2000, account)
        expense = self.operation("2026-02-03", "expense", "Loyer fictif", 500.25, account)
        self.pointer(income["id"])
        self.pointer(expense["id"])
        self.jalon(account, "2026-02-28", 2500.00, confirmed=False)
        detail = self.rapprochement(account)
        self.assertEqual(detail["gap_target"]["kind"], "jalon_non_confirme")
        self.assertEqual(detail["gap"], 0.25)

    def test_confirmation_jalon_et_depointage_rapprochee_bloque(self):
        account = self.compte()
        tx = self.operation("2026-01-10", "expense", "Courses fictives", 42.50, account)
        later = self.operation("2026-02-10", "expense", "Après le jalon", 10, account)
        self.pointer(tx["id"])
        self.pointer(later["id"])
        milestone = self.jalon(account, "2026-01-31", 900, confirmed=False)
        response = self.client.post(f"/api/milestones/{milestone['id']}/confirm")
        self.assertEqual(response.get_json()["reconciled_count"], 1)
        rows = {row["id"]: row for row in self.client.get(
            "/api/transactions?year=2026").get_json()}
        self.assertEqual(rows[tx["id"]]["pointage_status"], "rapprochee")
        self.assertEqual(rows[later["id"]]["pointage_status"], "pointee")
        blocked = self.pointer(tx["id"], "depointer")
        self.assertEqual(blocked.status_code, 409)
        self.assertIn("Rouvrez", blocked.get_json()["error"])
        # Modification et suppression d'une rapprochée : bloquées aussi.
        edited = self.client.put(f"/api/transactions/{tx['id']}", json={
            "date": "2026-01-10", "kind": "expense", "label": "Corrigée",
            "amount": 43, "account_id": account,
            "allocations": [{"category": "Divers", "amount": 43}]})
        self.assertEqual(edited.status_code, 409)
        deleted = self.client.delete(f"/api/transactions/{tx['id']}")
        self.assertEqual(deleted.status_code, 409)

    def test_reouverture_jalon_avec_confirmation(self):
        account = self.compte()
        tx = self.operation("2026-01-10", "expense", "Courses fictives", 42.50, account)
        self.pointer(tx["id"])
        milestone = self.jalon(account, "2026-01-31", 900, confirmed=True)
        # Sans confirmation explicite : refusé.
        refused = self.client.post(f"/api/milestones/{milestone['id']}/reopen", json={})
        self.assertEqual(refused.status_code, 409)
        self.assertTrue(refused.get_json()["requires_confirmation"])
        # Jalon confirmé non modifiable / non supprimable avant réouverture.
        self.assertEqual(self.client.put(f"/api/milestones/{milestone['id']}", json={
            "date": "2026-01-31", "bank_balance": 901, "source": "extrait"}).status_code, 409)
        self.assertEqual(self.client.delete(
            f"/api/milestones/{milestone['id']}").status_code, 409)
        reopened = self.client.post(f"/api/milestones/{milestone['id']}/reopen",
                                    json={"confirm": True})
        self.assertEqual(reopened.status_code, 200)
        self.assertEqual(reopened.get_json()["released_count"], 1)
        self.assertEqual(reopened.get_json()["confirmed"], 0)
        rows = {row["id"]: row for row in self.client.get(
            "/api/transactions?year=2026").get_json()}
        self.assertEqual(rows[tx["id"]]["pointage_status"], "pointee")
        # Après réouverture, le dépointage redevient possible.
        self.assertEqual(self.pointer(tx["id"], "depointer").status_code, 200)

    def test_crud_jalon_non_confirme(self):
        account = self.compte()
        milestone = self.jalon(account, "2026-01-31", 900, source="manuel")
        updated = self.client.put(f"/api/milestones/{milestone['id']}", json={
            "date": "2026-02-01", "bank_balance": 950.50, "source": "import",
            "note": "Corrigé"})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["bank_balance"], 950.50)
        self.assertEqual(updated.get_json()["source_label"], "Import")
        self.assertEqual(self.client.delete(
            f"/api/milestones/{milestone['id']}").status_code, 200)
        self.assertEqual(self.rapprochement(account)["milestones"], [])

    def test_pointage_en_lot(self):
        account = self.compte()
        first = self.operation("2026-01-10", "expense", "Un", 10, account)
        second = self.operation("2026-01-11", "expense", "Deux", 20, account)
        third = self.operation("2026-01-12", "expense", "Trois", 30, account)
        self.pointer(third["id"])
        self.jalon(account, "2026-01-31", 900, confirmed=True)
        result = self.client.post("/api/transactions/pointage/batch", json={
            "ids": [first["id"], second["id"], third["id"]], "action": "pointer"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.get_json()["updated_count"], 3)
        # Dépointer en lot : la rapprochée est ignorée avec raison, les autres passent.
        result = self.client.post("/api/transactions/pointage/batch", json={
            "ids": [first["id"], second["id"], third["id"]], "action": "depointer"})
        body = result.get_json()
        self.assertEqual(body["updated_count"], 2)
        self.assertEqual(len(body["skipped"]), 1)
        self.assertEqual(body["skipped"][0]["id"], third["id"])

    def test_previsionnel_invariant_au_seul_pointage(self):
        account = self.compte(balance=1000)
        today = date.today()
        period = f"{today.year}-{today.month:02d}"
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO month_balances(year, month, opening_balance) VALUES(?, ?, ?)",
                (today.year, today.month, 1000))
        income = self.operation(f"{period}-05", "income", "Salaire fictif", 2000, account)
        expense = self.operation(f"{period}-06", "expense", "Loyer fictif", 700, account)
        # Une opération à valider alimente le prévisionnel.
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO transactions(date, kind, label, amount, account_id, "
                "validated, imputation_month) VALUES(?, 'expense', 'À venir', 100, ?, 0, ?)",
                (f"{period}-20", account, period))
        before = self.client.get(
            f"/api/month-summary?year={today.year}&month={today.month}").get_json()
        self.pointer(income["id"])
        self.pointer(expense["id"])
        self.jalon(account, f"{period}-28", 2300, confirmed=True)
        after = self.client.get(
            f"/api/month-summary?year={today.year}&month={today.month}").get_json()
        for key in ("income", "expense", "balance", "closing_balance",
                    "forecast_balance", "pending_expense"):
            self.assertEqual(before[key], after[key], key)

    def test_controles_v1(self):
        courant = self.compte(balance=100)
        epargne = self.compte(name="Épargne fictive", account_type="Épargne",
                              balance=-25, operations=0)
        old_day = (date.today() - timedelta(days=90)).isoformat()
        self.jalon(courant, old_day, 100, confirmed=True)
        # Opération sans compte (insertion directe, aucun compte par défaut retiré).
        with budget_app.connect_db() as db:
            db.execute("UPDATE savings_accounts SET operations_account=0, "
                       "default_operations_account=0")
            db.execute(
                "INSERT INTO transactions(date, kind, label, amount, account_id, "
                "validated, imputation_month) VALUES(?, 'expense', 'Sans compte', 10, "
                "NULL, 1, ?)", (old_day, old_day[:7]))
        data = self.client.get("/api/accounts/reconciliation").get_json()
        codes = {(c["code"], c["account_id"]) for c in data["controls"]}
        self.assertIn(("sans_jalon_60_jours", courant), codes)
        self.assertIn(("sans_jalon_60_jours", epargne), codes)
        self.assertIn(("solde_negatif_epargne", epargne), codes)
        self.assertIn(("operation_sans_compte", None), codes)

    def test_operation_ancienne_non_pointee_signalee(self):
        account = self.compte()
        old_day = (date.today() - timedelta(days=45)).isoformat()
        self.operation(old_day, "expense", "Vieille dépense", 33, account)
        detail = self.rapprochement(account)
        self.assertEqual(detail["old_unpointed_count"], 1)
        self.assertEqual(detail["old_unpointed"][0]["label"], "Vieille dépense")

    def test_transfert_signe_des_deux_cotes(self):
        courant = self.compte(balance=1000)
        epargne = self.compte(name="Épargne fictive", account_type="Épargne",
                              balance=500, operations=0)
        self.jalon(courant, "2026-01-31", 1000, confirmed=True)
        self.jalon(epargne, "2026-01-31", 500, confirmed=True)
        response = self.client.post("/api/transactions", json={
            "date": "2026-02-02", "kind": "transfer", "label": "Épargne mensuelle",
            "amount": 300, "account_id": courant, "transfer_account_id": epargne})
        self.assertEqual(response.status_code, 201, response.get_json())
        self.pointer(response.get_json()["id"])
        self.assertEqual(self.rapprochement(courant)["pointed_since_total"], -300)
        self.assertEqual(self.rapprochement(epargne)["pointed_since_total"], 300)

    def test_migration_douce_operations_existantes_en_saisie(self):
        # Base « ancienne » : on retire les colonnes/table du Lot 1 d'une base
        # complète, puis init_db doit les ré-ajouter en « saisie », sans jalon
        # inventé ni solde modifié.
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ancienne.sqlite3"
            original = budget_app.DB_PATH
            try:
                budget_app.DB_PATH = path
                budget_app.init_db()
                with budget_app.connect_db() as db:
                    db.execute(
                        "INSERT INTO savings_accounts(name, account_type, balance, "
                        "operations_account, active) VALUES('Compte', 'Compte courant', "
                        "123.45, 1, 1)")
                    account_id = db.execute(
                        "SELECT id FROM savings_accounts").fetchone()["id"]
                    db.execute(
                        "INSERT INTO transactions(date, kind, label, amount, account_id, "
                        "validated, imputation_month) VALUES('2026-01-05', 'expense', "
                        "'Historique', 10, ?, 1, '2026-01')", (account_id,))
                    db.execute("DROP INDEX IF EXISTS ix_transactions_pointage")
                    db.execute("DROP TABLE account_balance_milestones")
                    db.execute("ALTER TABLE transactions DROP COLUMN pointage_status")
                    db.execute("ALTER TABLE transactions DROP COLUMN pointage_milestone_id")
                    db.execute("ALTER TABLE transactions DROP COLUMN pointed_at")
                budget_app.init_db()
                with budget_app.connect_db() as db:
                    row = db.execute("SELECT pointage_status FROM transactions").fetchone()
                    self.assertEqual(row["pointage_status"], "saisie")
                    self.assertEqual(db.execute(
                        "SELECT COUNT(*) FROM account_balance_milestones").fetchone()[0], 0)
                    self.assertEqual(db.execute(
                        "SELECT balance FROM savings_accounts").fetchone()[0], 123.45)
            finally:
                budget_app.DB_PATH = original

    def test_isolation_par_foyer_deux_bases(self):
        # Le cœur est isolé par base (un espace par foyer) : le jalon et le
        # pointage d'un foyer ne fuient pas dans l'autre.
        account = self.compte(balance=1000)
        tx = self.operation("2026-01-10", "expense", "Foyer A", 10, account)
        self.pointer(tx["id"])
        self.jalon(account, "2026-01-31", 990, confirmed=True)
        with tempfile.TemporaryDirectory() as folder:
            original = budget_app.DB_PATH
            try:
                budget_app.DB_PATH = Path(folder) / "foyer-b.sqlite3"
                budget_app.init_db()
                with budget_app.connect_db() as db:
                    self.assertEqual(db.execute(
                        "SELECT COUNT(*) FROM transactions").fetchone()[0], 0)
                    self.assertEqual(db.execute(
                        "SELECT COUNT(*) FROM account_balance_milestones").fetchone()[0], 0)
                data = self.client.get("/api/accounts/reconciliation").get_json()
                self.assertEqual(data["accounts"], [])
            finally:
                budget_app.DB_PATH = original
        # Le foyer A retrouve ses données intactes.
        self.assertEqual(self.rapprochement(account)["counts"]["rapprochee"], 1)

    def test_milow_repond_pointage_et_ecart(self):
        from plugins.milow.engine import LocalDeterministicProvider
        account = self.compte(balance=2450)
        self.jalon(account, "2026-01-31", 1000, confirmed=True)
        income = self.operation("2026-02-01", "income", "Salaire fictif", 2000, account)
        self.pointer(income["id"])
        with budget_app.connect_db() as db:
            context = budget_app._module_assistant_context(db)
        answer = LocalDeterministicProvider().answer(
            "Quel est l'écart de rapprochement de mon compte ?", context)
        self.assertEqual(answer["intent"], "pointage")
        self.assertIn("550", answer["text"].replace("\u202f", " ").replace("\xa0", " "))


if __name__ == "__main__":
    unittest.main()
