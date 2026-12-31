# -*- coding: utf-8 -*-
"""Import bancaire CSV, file d'imports et règles (Lot 1, §6.2/§6.3/§8.5).

Aperçu sans écriture, propositions (nouvelle, doublon exact/proche,
transfert interne par IBAN, récurrence en attente), lot annulable en bloc,
jalon de solde proposé jamais créé sans confirmation, règles explicites
inspectables, isolation par foyer (deux bases), démo aperçu seulement.
"""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault("GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-import.sqlite3"))

import app as budget_app
import bank_import


CSV_FORTIS = (
    "Date;Libellé;Contrepartie;Compte contrepartie;Communication;Montant;Solde\n"
    "02/01/2026;Paiement carte;Luminus;;Facture janvier;-78,50;1.921,50\n"
    "03/01/2026;Virement reçu;Employeur fictif;;Salaire janvier;2.000,00;3.921,50\n"
    "05/01/2026;Virement épargne;Moi-même;BE68 5390 0754 7034;Épargne;-200,00;3.721,50\n"
).encode("utf-8")


class ParsingTests(unittest.TestCase):
    def test_variantes_belges_point_virgule_virgule_decimale_dates(self):
        parsed = bank_import.parse_csv(CSV_FORTIS)
        self.assertEqual(parsed["delimiter"], ";")
        self.assertEqual(parsed["date_format"], "%d/%m/%Y")
        self.assertEqual([line["amount"] for line in parsed["lines"]],
                         [-78.50, 2000.00, -200.00])
        self.assertEqual(parsed["lines"][0]["date"], "2026-01-02")
        self.assertEqual(parsed["final_balance"], 3721.50)
        self.assertEqual(parsed["final_balance_date"], "2026-01-05")

    def test_virgule_separateur_point_decimal_debit_credit(self):
        content = (
            "Booking date,Description,Counterparty,Debit amount,Credit amount,Balance\n"
            "2026-01-02,Card payment,Shop,45.10,,954.90\n"
            "2026-01-03,Salary,Employer,,2000.00,2954.90\n"
        ).encode()
        parsed = bank_import.parse_csv(content)
        self.assertEqual(parsed["delimiter"], ",")
        self.assertEqual([line["amount"] for line in parsed["lines"]], [-45.10, 2000.00])
        self.assertEqual(parsed["final_balance"], 2954.90)

    def test_montants_belges(self):
        self.assertEqual(bank_import.parse_amount("1.234,56"), 1234.56)
        self.assertEqual(bank_import.parse_amount("-45,00"), -45.00)
        self.assertEqual(bank_import.parse_amount("(45,00)"), -45.00)
        self.assertEqual(bank_import.parse_amount("1 234,56 €"), 1234.56)
        self.assertEqual(bank_import.parse_amount("45.00"), 45.00)
        self.assertIsNone(bank_import.parse_amount("abc"))

    def test_entetes_neerlandais(self):
        content = (
            "Boekingsdatum;Omschrijving;Tegenpartij;Bedrag;Saldo\n"
            "02/01/2026;Kaartbetaling;Winkel;-12,34;987,66\n"
        ).encode()
        parsed = bank_import.parse_csv(content)
        self.assertEqual(parsed["lines"][0]["counterparty"], "Winkel")
        self.assertEqual(parsed["lines"][0]["amount"], -12.34)


class ImportCsvTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        with budget_app.connect_db() as db:
            for table in ("bank_import_items", "bank_import_batches",
                          "bank_import_mappings", "categorization_rules",
                          "allocations", "transactions",
                          "account_balance_milestones", "recurring",
                          "month_balances", "savings_accounts",
                          "app_settings", "members"):
                db.execute(f"DELETE FROM {table}")

    # ---- utilitaires ---------------------------------------------------
    def compte(self, name="Compte courant du ménage", balance=2000.0,
               account_type="Compte courant", number="", operations=1):
        response = self.client.post("/api/savings", json={
            "name": name, "bank": "Banque fictive", "member_id": None,
            "account_type": account_type, "balance": balance,
            "account_number": number, "operations_account": operations,
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["id"]

    def preview(self, account_id, content=CSV_FORTIS, **form):
        data = {"file": (io.BytesIO(content), "extrait.csv"),
                "account_id": str(account_id), **form}
        return self.client.post("/api/bank-import/preview", data=data,
                                content_type="multipart/form-data")

    def commit(self, account_id, decisions, content=CSV_FORTIS, **form):
        data = {"file": (io.BytesIO(content), "extrait.csv"),
                "account_id": str(account_id),
                "decisions": json.dumps(decisions), **form}
        return self.client.post("/api/bank-import/commit", data=data,
                                content_type="multipart/form-data")

    def transactions(self):
        with budget_app.connect_db() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM transactions ORDER BY id").fetchall()]

    # ---- aperçu ---------------------------------------------------------
    def test_apercu_sans_ecriture_propositions_expliquees(self):
        account = self.compte()
        self.compte(name="Épargne fictive", account_type="Épargne",
                    number="BE68 5390 0754 7034", operations=0)
        response = self.preview(account)
        self.assertEqual(response.status_code, 200, response.get_json())
        payload = response.get_json()
        self.assertEqual(self.transactions(), [])
        actions = [item["action"] for item in payload["proposals"]]
        self.assertEqual(actions, ["create", "create", "transfer"])
        self.assertIn("IBAN", payload["proposals"][2]["explanation"])
        self.assertEqual(payload["proposed_milestone"]["bank_balance"], 3721.50)
        with budget_app.connect_db() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM account_balance_milestones").fetchone()[0], 0)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM bank_import_batches").fetchone()[0], 0)

    def test_regle_categorisation_proposee_et_compteur(self):
        account = self.compte()
        rule = self.client.post("/api/categorization-rules", json={
            "pattern": "Luminus", "field": "counterparty", "kind": "expense",
            "category": "Énergie", "origin": "Luminus",
        })
        self.assertEqual(rule.status_code, 201, rule.get_json())
        payload = self.preview(account).get_json()
        first = payload["proposals"][0]
        self.assertEqual(first["category"], "Énergie")
        self.assertTrue(first["safe"])
        self.assertEqual(first["rule"]["pattern"], "Luminus")
        decisions = [{"row": item["row"], "action": item["action"]}
                     for item in payload["proposals"]]
        committed = self.commit(account, decisions)
        self.assertEqual(committed.status_code, 201, committed.get_json())
        rules = self.client.get("/api/categorization-rules").get_json()["rules"]
        self.assertEqual(rules[0]["hits"], 1)

    def test_regle_desactivee_et_crud(self):
        account = self.compte()
        rule = self.client.post("/api/categorization-rules", json={
            "pattern": "Luminus", "kind": "expense", "category": "Énergie",
        }).get_json()
        updated = self.client.put(f"/api/categorization-rules/{rule['id']}",
                                  json={"active": 0})
        self.assertEqual(updated.get_json()["active"], 0)
        payload = self.preview(account).get_json()
        self.assertEqual(payload["proposals"][0]["category"], "À classer")
        deleted = self.client.delete(f"/api/categorization-rules/{rule['id']}")
        self.assertEqual(deleted.status_code, 200)
        bad = self.client.post("/api/categorization-rules", json={
            "pattern": "X", "kind": "expense", "category": "Nature inventée"})
        self.assertEqual(bad.status_code, 400)

    # ---- écriture --------------------------------------------------------
    def test_commit_pointees_pivot_mapping_memorise_journal(self):
        account = self.compte()
        savings = self.compte(name="Épargne fictive", account_type="Épargne",
                              number="BE68539007547034", operations=0, balance=500)
        payload = self.preview(account).get_json()
        decisions = [{"row": item["row"], "action": item["action"],
                      "category": item["category"]}
                     for item in payload["proposals"]]
        committed = self.commit(account, decisions)
        self.assertEqual(committed.status_code, 201, committed.get_json())
        rows = self.transactions()
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(row["pointage_status"] == "pointee" for row in rows))
        self.assertTrue(all(row["import_batch_id"] for row in rows))
        transfer = next(row for row in rows if row["kind"] == "transfer")
        self.assertEqual((transfer["account_id"], transfer["transfer_account_id"]),
                         (account, savings))
        with budget_app.connect_db() as db:
            balance = db.execute("SELECT balance FROM savings_accounts WHERE id=?",
                                 (savings,)).fetchone()[0]
            self.assertEqual(balance, 700.0)
            mapping = db.execute(
                "SELECT * FROM bank_import_mappings WHERE account_id=?",
                (account,)).fetchone()
            self.assertIsNotNone(mapping)
        again = self.preview(account).get_json()
        self.assertTrue(again["mapping_remembered"])
        # Réimport du même fichier : doublons exacts proposés en ignorer.
        self.assertEqual([item["action"] for item in again["proposals"]],
                         ["ignore", "ignore", "ignore"])
        journal = self.client.get("/api/bank-import/batches").get_json()
        self.assertEqual(len(journal["batches"]), 1)
        self.assertEqual(journal["batches"][0]["created_count"], 2)
        self.assertEqual(journal["batches"][0]["transfer_count"], 1)

    def test_doublon_proche_fusion_et_annulation_restaure(self):
        account = self.compte()
        existing = self.client.post("/api/transactions", json={
            "date": "2026-01-03", "kind": "expense", "label": "Luminus facture",
            "amount": 78.50, "account_id": account,
            "allocations": [{"category": "Énergie", "amount": 78.50}],
        }).get_json()
        payload = self.preview(account).get_json()
        first = payload["proposals"][0]
        self.assertEqual(first["action"], "merge")
        self.assertEqual(first["duplicate"]["id"], existing["id"])
        decisions = [{"row": first["row"], "action": "merge",
                      "transaction_id": existing["id"]}]
        committed = self.commit(account, decisions).get_json()
        rows = self.transactions()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["pointage_status"], "pointee")
        batch_id = committed["batch"]["id"]
        cancelled = self.client.post(
            f"/api/bank-import/batches/{batch_id}/cancel", json={"confirm": True})
        self.assertEqual(cancelled.status_code, 200, cancelled.get_json())
        rows = self.transactions()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["pointage_status"], "saisie")
        self.assertIsNone(rows[0]["source_key"])

    def test_recurrence_en_attente_validee_pas_de_doublon(self):
        account = self.compte()
        with budget_app.connect_db() as db:
            cursor = db.execute(
                "INSERT INTO recurring(kind, label, category, origin, amount, day, account_id) "
                "VALUES('expense', 'Luminus', 'Énergie', 'Luminus', 78.50, 1, ?)",
                (account,))
            recurring_id = cursor.lastrowid
            cursor = db.execute(
                "INSERT INTO transactions(date, kind, label, origin, amount, recurring_id, "
                "account_id, validated, imputation_month) VALUES('2026-01-01', 'expense', "
                "'Luminus', 'Luminus', 78.50, ?, ?, 0, '2026-01')",
                (recurring_id, account))
            pending_id = cursor.lastrowid
            db.execute("INSERT INTO allocations(transaction_id, category, amount) "
                       "VALUES(?, 'Énergie', 78.50)", (pending_id,))
        payload = self.preview(account).get_json()
        first = payload["proposals"][0]
        self.assertEqual(first["action"], "recurrence")
        self.assertEqual(first["recurrence"]["id"], pending_id)
        committed = self.commit(account, [{"row": first["row"],
                                           "action": "recurrence",
                                           "transaction_id": pending_id}])
        self.assertEqual(committed.status_code, 201, committed.get_json())
        rows = self.transactions()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["validated"], 1)
        self.assertEqual(rows[0]["date"], "2026-01-02")
        self.assertEqual(rows[0]["pointage_status"], "pointee")

    def test_jalon_propose_non_cree_sans_confirmation_puis_cree(self):
        account = self.compte()
        payload = self.preview(account).get_json()
        decisions = [{"row": item["row"], "action": "ignore"}
                     for item in payload["proposals"]]
        self.commit(account, decisions)
        with budget_app.connect_db() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM account_balance_milestones").fetchone()[0], 0)
        committed = self.commit(account, decisions, create_milestone="1")
        self.assertEqual(committed.status_code, 201, committed.get_json())
        self.assertIsNotNone(committed.get_json()["milestone_id"])
        with budget_app.connect_db() as db:
            milestone = db.execute(
                "SELECT * FROM account_balance_milestones").fetchone()
            self.assertEqual(milestone["bank_balance"], 3721.50)
            self.assertEqual(milestone["confirmed"], 0)
            self.assertEqual(milestone["source"], "import")

    def test_annulation_lot_en_bloc(self):
        account = self.compte()
        payload = self.preview(account).get_json()
        decisions = [{"row": item["row"], "action": "create"}
                     for item in payload["proposals"][:2]]
        committed = self.commit(account, decisions).get_json()
        self.assertEqual(len(self.transactions()), 2)
        batch_id = committed["batch"]["id"]
        refused = self.client.post(f"/api/bank-import/batches/{batch_id}/cancel",
                                   json={})
        self.assertEqual(refused.status_code, 409)
        cancelled = self.client.post(f"/api/bank-import/batches/{batch_id}/cancel",
                                     json={"confirm": True})
        self.assertEqual(cancelled.get_json()["removed"], 2)
        self.assertEqual(self.transactions(), [])
        journal = self.client.get("/api/bank-import/batches").get_json()
        self.assertEqual(journal["batches"][0]["status"], "cancelled")

    def test_isolation_deux_bases(self):
        # Le cœur est isolé par base de foyer : un import dans une base ne
        # crée rien dans une autre.
        account = self.compte()
        payload = self.preview(account).get_json()
        self.commit(account, [{"row": payload["proposals"][0]["row"],
                               "action": "create"}])
        self.assertEqual(len(self.transactions()), 1)
        other = Path(TEMP_DIR.name) / "autre-foyer.sqlite3"
        original = budget_app.DB_PATH
        try:
            budget_app.DB_PATH = other
            budget_app.init_db()
            with budget_app.connect_db() as db:
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM transactions").fetchone()[0], 0)
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM bank_import_batches").fetchone()[0], 0)
        finally:
            budget_app.DB_PATH = original

    def test_demo_apercu_seulement_ecriture_refusee(self):
        account = self.compte()
        budget_app.app.config["DEMO_MODE"] = True
        try:
            preview = self.preview(account)
            self.assertEqual(preview.status_code, 200, preview.get_json())
            self.assertTrue(preview.get_json()["demo_readonly"])
            commit = self.commit(account, [])
            self.assertEqual(commit.status_code, 403)
            rule = self.client.post("/api/categorization-rules", json={
                "pattern": "Luminus", "kind": "expense", "category": "Énergie"})
            self.assertEqual(rule.status_code, 403)
        finally:
            budget_app.app.config["DEMO_MODE"] = False
        self.assertEqual(self.transactions(), [])


if __name__ == "__main__":
    unittest.main()
