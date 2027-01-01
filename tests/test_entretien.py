# -*- coding: utf-8 -*-
"""Entretien du foyer (Lot 1, §8.2/§8.3/§8.4) : journal, export, qualité.

Journal d'audit en ajout seul (aucune route de modification ou de
suppression), export complet sans secrets puis restauration de test
avec compteurs identiques, constats qualité sur cas construits avec
ignorer mémorisé, isolation par foyer, démo lecture seule.
Données entièrement fictives.
"""
import io
import json
import os
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault(
    "GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-entretien.sqlite3"))

import app as budget_app
import maintenance


class EntretienTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            maintenance.init_schema(db)
            for table in ("audit_log", "quality_ignored", "allocations",
                          "transactions", "account_balance_milestones",
                          "bank_import_items", "bank_import_batches",
                          "categorization_rules", "recurring",
                          "month_balances", "savings_accounts",
                          "properties", "app_settings", "members"):
                db.execute(f"DELETE FROM {table}")

    # ---- utilitaires ---------------------------------------------------
    def compte(self, name="Compte courant fictif",
               account_type="Compte courant", balance=1000.0, operations=1,
               account_number="BE68539007547034"):
        response = self.client.post("/api/savings", json={
            "name": name, "bank": "Banque fictive", "member_id": None,
            "account_type": account_type, "balance": balance,
            "operations_account": operations,
            "account_number": account_number,
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["id"]

    def membre(self, name="Alex Fictif", **extra):
        payload = {"name": name, "relationship": "Père", "dependent": False,
                   "marital_status": "Marié", "birth_date": "1980-03-12"}
        payload.update(extra)
        response = self.client.post("/api/members", json=payload)
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["id"]

    def operation(self, day="2026-12-10", kind="expense",
                  label="Courses fictives", amount=42.50, account_id=None,
                  member="Alex Fictif", category="Divers"):
        response = self.client.post("/api/transactions", json={
            "date": day, "kind": kind, "label": label, "amount": amount,
            "account_id": account_id, "member": member,
            "allocations": [{"category": category, "amount": amount}],
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def journal(self, query=""):
        response = self.client.get(f"/api/entretien/journal{query}")
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    # ---- journal d'audit ----------------------------------------------
    def test_journalisation_operations_comptes_membres_avant_apres(self):
        member_id = self.membre()
        account = self.compte()
        tx = self.operation(account_id=account)
        edited = self.client.put(f"/api/transactions/{tx['id']}", json={
            "date": "2026-12-10", "kind": "expense",
            "label": "Courses fictives corrigées", "amount": 43.00,
            "account_id": account, "member": "Alex Fictif",
            "allocations": [{"category": "Divers", "amount": 43.00}]})
        self.assertEqual(edited.status_code, 200, edited.get_json())
        self.client.post(f"/api/transactions/{tx['id']}/pointage",
                         json={"action": "pointer"})
        milestone = self.client.post(
            f"/api/savings/{account}/milestones",
            json={"date": "2026-12-31", "bank_balance": 957.00,
                  "source": "extrait", "confirmed": True})
        self.assertEqual(milestone.status_code, 201, milestone.get_json())
        reopened = self.client.post(
            f"/api/milestones/{milestone.get_json()['id']}/reopen",
            json={"confirm": True})
        self.assertEqual(reopened.status_code, 200, reopened.get_json())
        self.client.delete(f"/api/transactions/{tx['id']}")
        self.client.delete(f"/api/members/{member_id}")

        entries = self.journal()["entries"]
        seen = {(e["domain"], e["action"]) for e in entries}
        for expected in (("membres", "creation"), ("comptes", "creation"),
                         ("operations", "creation"),
                         ("operations", "modification"),
                         ("operations", "pointage"),
                         ("jalons", "confirmation"),
                         ("jalons", "reouverture"),
                         ("operations", "suppression"),
                         ("membres", "suppression")):
            self.assertIn(expected, seen)
        modification = next(e for e in entries
                            if e["domain"] == "operations"
                            and e["action"] == "modification")
        self.assertEqual(modification["before"]["amount"], 42.50)
        self.assertEqual(modification["after"]["amount"], 43.00)
        self.assertTrue(modification["actor"])
        self.assertTrue(modification["created_at"])
        # Aucun numéro de compte complet dans le journal.
        self.assertNotIn("BE68539007547034", json.dumps(entries))
        self.assertIn("****7034", json.dumps(entries))

    def test_journal_filtres_et_export_csv(self):
        account = self.compte()
        self.operation(account_id=account, label="Pharmacie fictive")
        self.operation(account_id=account, label="Boulangerie fictive",
                       amount=6.20)
        filtered = self.journal("?domain=operations&q=Pharmacie")
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["entries"][0]["object_label"],
                         "Pharmacie fictive")
        today = date.today().isoformat()
        self.assertGreaterEqual(
            self.journal(f"?from={today}&to={today}")["total"], 2)
        self.assertEqual(self.journal("?from=2999-01-01")["total"], 0)
        csv_response = self.client.get(
            "/api/entretien/journal/export.csv?domain=operations")
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn("Pharmacie fictive",
                      csv_response.get_data(as_text=True))

    def test_journal_immuable_aucune_route_modification_suppression(self):
        account = self.compte()
        self.operation(account_id=account)
        entry_id = self.journal()["entries"][0]["id"]
        for method, url in (
                ("PUT", "/api/entretien/journal"),
                ("PATCH", "/api/entretien/journal"),
                ("DELETE", "/api/entretien/journal"),
                ("PUT", f"/api/entretien/journal/{entry_id}"),
                ("DELETE", f"/api/entretien/journal/{entry_id}"),
                ("POST", "/api/entretien/journal")):
            response = self.client.open(url, method=method, json={})
            self.assertIn(response.status_code, (404, 405),
                          f"{method} {url} -> {response.status_code}")
        self.assertGreaterEqual(self.journal()["total"], 1)
        self.assertTrue(self.journal()["immutable"])

    def test_journal_parametres_plugins_regles_sans_secret(self):
        self.client.put("/api/settings", json={
            "pivot_day": 24,
            "email": {"provider": "custom", "smtp_server": "smtp.example.be",
                      "smtp_port": 587, "sender_name": "Fictif",
                      "username": "fictif@example.be",
                      "password": "mot-de-passe-fictif-a-ne-pas-journaliser"},
            "modules_enabled": {"entretien": False},
        })
        rule = self.client.post("/api/categorization-rules", json={
            "pattern": "LUMINUS", "field": "any", "kind": "expense",
            "category": "Énergie", "member": "", "origin": "Luminus"})
        self.assertEqual(rule.status_code, 201, rule.get_json())
        self.client.delete(
            f"/api/categorization-rules/{rule.get_json()['id']}")
        entries = self.journal()["entries"]
        seen = {(e["domain"], e["action"]) for e in entries}
        self.assertIn(("parametres", "modification"), seen)
        self.assertIn(("plugins", "desactivation"), seen)
        self.assertIn(("regles", "creation"), seen)
        self.assertIn(("regles", "suppression"), seen)
        self.assertNotIn("mot-de-passe-fictif-a-ne-pas-journaliser",
                         json.dumps(entries))
        # Plugin désactivé : écran et qualité fermés, journal toujours lu
        # et toujours alimenté (noyau).
        self.assertEqual(
            self.client.get("/api/modules/entretien/view").status_code, 403)
        self.assertEqual(
            self.client.get("/api/entretien/qualite").status_code, 403)
        before = self.journal()["total"]
        self.compte(name="Autre compte fictif")
        self.assertEqual(self.journal()["total"], before + 1)
        self.client.put("/api/settings",
                        json={"modules_enabled": {"entretien": True}})
        self.assertIn(("plugins", "activation"),
                      {(e["domain"], e["action"])
                       for e in self.journal()["entries"]})

    def test_journal_isolation_par_foyer(self):
        with budget_app.connect_db() as db:
            maintenance.record(
                db, household_id="foyer-a", actor="a@example.be",
                domain="operations", action="creation",
                object_type="operation", object_label="Foyer A")
            maintenance.record(
                db, household_id="foyer-b", actor="b@example.be",
                domain="operations", action="creation",
                object_type="operation", object_label="Foyer B")
            result_a = maintenance.query_audit(db, household_id="foyer-a")
            result_b = maintenance.query_audit(db, household_id="foyer-b")
        self.assertEqual([e["object_label"] for e in result_a["entries"]],
                         ["Foyer A"])
        self.assertEqual([e["object_label"] for e in result_b["entries"]],
                         ["Foyer B"])

    # ---- export + restauration de test ---------------------------------
    def test_export_manifeste_sans_secrets_et_restauration_compteurs(self):
        self.membre()
        account = self.compte()
        self.operation(account_id=account)
        self.client.put("/api/settings", json={
            "email": {"provider": "custom", "smtp_server": "smtp.example.be",
                      "smtp_port": 587, "sender_name": "Fictif",
                      "username": "fictif@example.be",
                      "password": "secret-smtp-fictif"}})
        manifest = self.client.get(
            "/api/entretien/export/manifeste").get_json()["manifest"]
        self.assertEqual(manifest["format"], "gestimenage-export-foyer")
        self.assertTrue(manifest["app"]["version"])
        self.assertTrue(manifest["app"]["core_version"])
        self.assertIn("entretien",
                      [p["id"] for p in manifest["plugins"]])
        self.assertGreater(manifest["counters"]["operations"]
                           ["transactions"], 0)

        download = self.client.get("/api/entretien/export")
        self.assertEqual(download.status_code, 200)
        archive = zipfile.ZipFile(io.BytesIO(download.data))
        names = archive.namelist()
        self.assertIn("manifest.json", names)
        self.assertIn("LISEZ-MOI.txt", names)
        self.assertIn("donnees/operations.json", names)
        self.assertIn("csv/transactions.csv", names)
        blob = b"".join(archive.read(name) for name in names)
        self.assertNotIn(b"secret-smtp-fictif", blob)
        self.assertNotIn(b"BE68539007547034", blob)
        self.assertIn(b"****7034", blob)

        # Restauration de test de l'archive téléchargée : compteurs
        # identiques au manifeste, production intacte.
        before = self.journal()["total"]
        report = self.client.post(
            "/api/entretien/restauration-test",
            data={"archive": (io.BytesIO(download.data), "export.zip")},
            content_type="multipart/form-data").get_json()
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["gaps"], [])
        self.assertFalse(report["production_touched"])
        for row in report["tables"]:
            self.assertEqual(row["expected"], row["restored"], row)
        # Seule trace en production : l'entrée de journal du test.
        self.assertEqual(self.journal()["total"], before + 1)

        current = self.client.post("/api/entretien/restauration-test",
                                   json={"source": "actuel"}).get_json()
        self.assertTrue(current["ok"], current)

    def test_restauration_archive_invalide_refusee(self):
        response = self.client.post(
            "/api/entretien/restauration-test",
            data={"archive": (io.BytesIO(b"pas un zip"), "x.zip")},
            content_type="multipart/form-data")
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())

    # ---- qualité des données -------------------------------------------
    def _seed_quality_cases(self):
        self.membre()
        account = self.compte(balance=500.0)
        # Doublon probable.
        self.operation(account_id=account, day="2026-12-10")
        self.operation(account_id=account, day="2026-12-11")
        # Orpheline : membre inconnu, sans nature impossible via API
        # (ventilation par défaut) -> insertion directe construite.
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO transactions(date, kind, label, member, amount,"
                " account_id, validated, imputation_month)"
                " VALUES('2026-12-05', 'expense', 'Orpheline fictive',"
                " 'Personne Inconnue', 12.00, ?, 1, '2026-12')", (account,))
            db.execute(
                "INSERT INTO transactions(date, kind, label, member, amount,"
                " account_id, validated, imputation_month)"
                " VALUES('2026-12-06', 'expense', 'Sans compte fictive',"
                " 'Alex Fictif', 9.00, NULL, 1, '2026-12')")
            db.execute(
                "INSERT INTO allocations(transaction_id, category, amount)"
                " SELECT id, 'Divers', 9.00 FROM transactions"
                " WHERE label='Sans compte fictive'")
            # Épargne négative + fiche compte incomplète.
            db.execute(
                "INSERT INTO savings_accounts(name, bank, account_type,"
                " balance, account_number, active)"
                " VALUES('Épargne fictive', '', 'Épargne', -25.00, '', 1)")
            # Membre et bien incomplets.
            db.execute(
                "INSERT INTO members(name, active, relationship, birth_date)"
                " VALUES('Sans Date Fictif', 1, '', '')")
            owner = db.execute(
                "SELECT id FROM members WHERE name='Alex Fictif'"
            ).fetchone()["id"]
            db.execute(
                "INSERT INTO properties(member_id, name, address,"
                " property_type, peb, cadastral_income, current_value,"
                " active) VALUES(?, 'Maison fictive', '', 'Maison', '',"
                " NULL, 0, 1)", (owner,))
            # Jalon ancien (> 60 jours) sur le compte courant.
            old = (date.today() - timedelta(days=90)).isoformat()
            db.execute(
                "INSERT INTO account_balance_milestones(account_id, date,"
                " bank_balance, source, confirmed) VALUES(?, ?, 500.00,"
                " 'extrait', 1)", (account, old))
        return account

    def test_qualite_chaque_type_de_constat(self):
        account = self._seed_quality_cases()
        # Écart de rapprochement : solde compte 500, jalon confirmé
        # 500 il y a 90 jours, aucune pointée depuis -> écart nul ;
        # on déplace le solde encodé pour créer l'écart.
        with budget_app.connect_db() as db:
            db.execute("UPDATE savings_accounts SET balance=450.00"
                       " WHERE id=?", (account,))
        data = self.client.get("/api/entretien/qualite").get_json()
        kinds = {f["kind"] for f in data["findings"]}
        for expected in ("doublon_probable", "operation_orpheline",
                         "compte_sans_jalon_60_jours", "ecart_rapprochement",
                         "epargne_negative", "fiche_incomplete"):
            self.assertIn(expected, kinds, kinds)
        for finding in data["findings"]:
            self.assertIn(finding["severity"], ("haute", "moyenne", "basse"))
            self.assertTrue(finding["explanation"])
            self.assertTrue(finding["link"].startswith("#"))
            self.assertTrue(finding["fingerprint"])
        # Aucune correction automatique : les données sont intactes.
        with budget_app.connect_db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM transactions"
                           ).fetchone()[0], 4)

    def test_qualite_ignorer_avec_memoire_et_reapparition(self):
        account = self.compte()
        data = self.client.get("/api/entretien/qualite").get_json()
        finding = next(f for f in data["findings"]
                       if f["kind"] == "compte_sans_jalon_60_jours")
        ignored = self.client.post("/api/entretien/qualite/ignorer", json={
            "key": finding["key"], "fingerprint": finding["fingerprint"]})
        self.assertEqual(ignored.status_code, 200, ignored.get_json())
        data = self.client.get("/api/entretien/qualite").get_json()
        self.assertNotIn(finding["key"],
                         [f["key"] for f in data["findings"]])
        self.assertEqual(data["ignored_count"], 1)
        # Les données changent (jalon posé puis ancien) : le constat
        # réapparaît car l'empreinte a changé.
        old = (date.today() - timedelta(days=90)).isoformat()
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO account_balance_milestones(account_id, date,"
                " bank_balance, source) VALUES(?, ?, 1000.00, 'extrait')",
                (account, old))
        data = self.client.get("/api/entretien/qualite").get_json()
        self.assertIn(finding["key"], [f["key"] for f in data["findings"]])

    def test_qualite_isolation_ignores_par_foyer(self):
        with budget_app.connect_db() as db:
            maintenance.ignore_finding(
                db, household_id="foyer-a", finding_key="x:1",
                fingerprint="abc", actor="a@example.be")
            rows = db.execute(
                "SELECT household_id FROM quality_ignored").fetchall()
        self.assertEqual([r[0] for r in rows], ["foyer-a"])

    # ---- plugin, démo, sidebar -----------------------------------------
    def test_plugin_actif_par_defaut_fragment_et_script(self):
        settings = self.client.get("/api/settings").get_json()
        module = next(m for m in settings["modules"]
                      if m["id"] == "entretien")
        self.assertTrue(module["enabled"])
        self.assertTrue(module["default_enabled"])
        fragment = self.client.get("/api/modules/entretien/view")
        self.assertEqual(fragment.status_code, 200)
        html = fragment.get_data(as_text=True)
        self.assertIn('data-module-view="entretien"', html)
        self.assertNotIn("<html", html)
        self.assertNotIn("<style", html)
        script = self.client.get("/modules/entretien/static/entretien.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn("GestiModules.register",
                      script.get_data(as_text=True))
        script.close()
        legacy = self.client.get("/entretien")
        self.assertEqual(legacy.status_code, 302)
        self.assertTrue(legacy.headers["Location"].endswith(
            "/#module/entretien"))

    def test_demo_lecture_seule_journal_fictif(self):
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            with budget_app.connect_db() as db:
                maintenance.record(
                    db, household_id="demo", actor="demo@example.be",
                    domain="operations", action="creation",
                    object_type="operation", object_label="Fictive démo")
            # Le foyer démo est « demo » : journal fictif consultable.
            data = self.journal()
            self.assertTrue(data["demo"])
            self.assertIn("Fictive démo",
                          [e["object_label"] for e in data["entries"]])
            # Export jamais en démo, restauration de test autorisée.
            self.assertEqual(
                self.client.get("/api/entretien/export").status_code, 403)
            report = self.client.post("/api/entretien/restauration-test",
                                      json={"source": "actuel"})
            self.assertEqual(report.status_code, 200, report.get_json())
            # Écritures refusées par la garde démo.
            self.assertEqual(
                self.client.post("/api/entretien/qualite/ignorer",
                                 json={"key": "x", "fingerprint": "y"}
                                 ).status_code, 403)
        finally:
            budget_app.app.config.update(DEMO_MODE=False)

    def test_sidebar_parametres_actif_sans_chevauchement_css(self):
        css = (Path(__file__).resolve().parent.parent
               / "static" / "css" / "app.css").read_text(encoding="utf-8")
        self.assertIn(".nav-settings .nav-item{width:100%;height:44px;"
                      "max-height:44px", css)
        self.assertIn(".sidebar-bottom{flex:0 0 auto", css)
        self.assertIn(".sidebar{overflow:hidden}", css)

    def test_dockerfile_copie_maintenance(self):
        dockerfile = (Path(__file__).resolve().parent.parent
                      / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("maintenance.py", dockerfile)


if __name__ == "__main__":
    unittest.main()
