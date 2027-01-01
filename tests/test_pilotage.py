# -*- coding: utf-8 -*-
"""Pilotage du foyer (Lot 2 transversal) : alertes, checklist, calendrier,
trésorerie, recherche, engagements.

Mémoire d'alerte (vu/reporter/écarter/ne plus signaler, retour si la
situation change), seuils réglables et niveaux, adoption par familles,
fournisseurs d'échéances des plugins actifs seulement, checklist
vivante adoptable + manuelle + revue au pivot, calendrier 60 jours,
prévision 30/60/90 par compte sans double comptage (cas chiffré au
centime), recherche globale, engagements lecture seule avec doublons
exclus, isolation par foyer, démo lecture seule, Dockerfile.
Données entièrement fictives.
"""
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault(
    "GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-pilotage.sqlite3"))

import app as budget_app
import plugins
import transversal

TODAY = date.today()


def iso(days):
    return (TODAY + timedelta(days=days)).isoformat()


class PilotageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            transversal.init_schema(db)
            for table in ("transversal_checklist_items",
                          "transversal_alert_memory", "transversal_settings",
                          "allocations", "transactions", "recurring",
                          "account_balance_milestones", "month_balances",
                          "rent_payments", "property_tenancies",
                          "property_owners", "properties", "loan_payments",
                          "loans", "insurance_policies", "leisure_activities",
                          "household_projects", "savings_accounts",
                          "app_settings", "members"):
                db.execute(f"DELETE FROM {table}")
            for table in ("projets_jalons", "projets_projets",
                          "protection_polices", "fiscal_checklist",
                          "fiscal_annees", "sante_entrees",
                          "vacances_etapes", "vacances_voyages",
                          "loisirs_activites", "pension_piliers",
                          "pension_dossiers", "protection_documents",
                          "fiscal_documents"):
                try:
                    db.execute(f"DELETE FROM {table}")
                except Exception:
                    pass

    # ---- utilitaires ---------------------------------------------------
    def compte(self, name="Compte courant fictif", balance=1000.0, operations=1):
        response = self.client.post("/api/savings", json={
            "name": name, "bank": "Banque fictive", "member_id": None,
            "account_type": "Compte courant", "balance": balance,
            "operations_account": operations})
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["id"]

    def membre(self, name="Alex Fictif"):
        response = self.client.post("/api/members", json={
            "name": name, "relationship": "Père", "dependent": False,
            "marital_status": "Marié", "birth_date": "1980-03-12"})
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["id"]

    def operation(self, day, kind="expense", label="Courses fictives",
                  amount=42.50, account_id=None, validated=None):
        payload = {"date": day, "kind": kind, "label": label,
                   "amount": amount, "account_id": account_id,
                   "member": "Alex Fictif",
                   "allocations": [{"category": "Divers", "amount": amount}]}
        response = self.client.post("/api/transactions", json=payload)
        self.assertEqual(response.status_code, 201, response.get_json())
        tx = response.get_json()
        if validated is not None:
            with budget_app.connect_db() as db:
                db.execute("UPDATE transactions SET validated=? WHERE id=?",
                           (validated, tx["id"]))
        return tx

    def reglages(self, payload):
        response = self.client.put("/api/pilotage/reglages", json=payload)
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def activer(self, module_id, enabled=True):
        response = self.client.put(
            "/api/settings", json={"modules_enabled": {module_id: enabled}})
        self.assertIn(response.status_code, (200, 201), response.get_json())

    # ---- contrat plugin --------------------------------------------------
    def test_plugin_integre_actif_par_defaut_et_desactivable(self):
        settings = self.client.get("/api/settings").get_json()
        module = next(m for m in settings["modules"] if m["id"] == "pilotage")
        self.assertTrue(module["enabled"])
        self.assertEqual(module["integration"]["route"], "module/pilotage")
        fragment = self.client.get("/api/modules/pilotage/view")
        self.assertEqual(fragment.status_code, 200)
        self.assertIn("Pilotage du foyer", fragment.get_data(as_text=True))
        script = self.client.get("/modules/pilotage/static/pilotage.js")
        self.assertEqual(script.status_code, 200)
        self.activer("pilotage", False)
        self.assertEqual(self.client.get("/api/modules/pilotage/view").status_code, 403)
        self.assertEqual(self.client.get("/api/pilotage/alertes").status_code, 403)
        # La cloche du noyau répond toujours, mémoire comprise.
        self.assertEqual(self.client.get("/api/alerts").status_code, 200)
        self.activer("pilotage", True)
        self.assertEqual(self.client.get("/api/pilotage/alertes").status_code, 200)

    def test_fournisseurs_declares_par_chaque_plugin(self):
        for module_id in plugins.ALLOWED_MODULES:
            module = plugins._load_module(module_id)
            self.assertIn("echeances", module.MANIFEST, module_id)
            self.assertTrue(callable(getattr(module, "deadlines", None)), module_id)
        providers = plugins.deadline_providers({"projets", "milow", "pilotage"})
        self.assertEqual(set(providers), {"projets"})  # milow/pilotage : aucun

    def test_dockerfile_copie_transversal(self):
        dockerfile = Path("Dockerfile").read_text()
        self.assertIn("transversal.py", dockerfile)

    # ---- alertes : mémoire, seuils, adoption ------------------------------
    def _alerte_a_valider(self):
        self.compte()
        self.operation(iso(5), label="Facture fictive à valider", validated=0)
        payload = self.client.get("/api/alerts").get_json()
        alert = next(a for a in payload["alerts"] if a["id"] == "a_valider")
        return payload, alert

    def test_memoire_vu_reporter_ecarter_ne_plus_signaler(self):
        payload, alert = self._alerte_a_valider()
        self.assertGreaterEqual(payload["unseen_count"], 1)
        # Vu : reste visible, ne compte plus dans le badge.
        self.client.post("/api/alerts/memory", json={
            "alert_key": "a_valider", "state": "seen",
            "fingerprint": alert["fingerprint"]})
        payload = self.client.get("/api/alerts").get_json()
        seen = next(a for a in payload["alerts"] if a["id"] == "a_valider")
        self.assertTrue(seen["seen"])
        # Reporter : masquée, comptée, réaffichable depuis le centre.
        self.client.post("/api/alerts/memory", json={
            "alert_key": "a_valider", "state": "snoozed",
            "fingerprint": alert["fingerprint"]})
        payload = self.client.get("/api/alerts").get_json()
        self.assertNotIn("a_valider", [a["id"] for a in payload["alerts"]])
        self.assertGreaterEqual(payload["hidden_count"], 1)
        centre = self.client.get("/api/pilotage/alertes").get_json()
        hidden = next(a for a in centre["hidden"] if a["id"] == "a_valider")
        self.assertEqual(hidden["hidden_reason"], "reportee")
        self.client.post("/api/alerts/memory", json={
            "alert_key": "a_valider", "state": "clear"})
        payload = self.client.get("/api/alerts").get_json()
        self.assertIn("a_valider", [a["id"] for a in payload["alerts"]])
        # Écarter : masquée à empreinte inchangée, revient si ça change.
        alert = next(a for a in payload["alerts"] if a["id"] == "a_valider")
        self.client.post("/api/alerts/memory", json={
            "alert_key": "a_valider", "state": "dismissed",
            "fingerprint": alert["fingerprint"]})
        self.assertNotIn("a_valider",
                         [a["id"] for a in self.client.get("/api/alerts").get_json()["alerts"]])
        self.operation(iso(6), label="Autre facture fictive", validated=0)
        payload = self.client.get("/api/alerts").get_json()
        self.assertIn("a_valider", [a["id"] for a in payload["alerts"]],
                      "la situation a changé : l'alerte écartée doit revenir")
        # Ne plus signaler : masquée même si ça change, jusqu'à réaffichage.
        alert = next(a for a in payload["alerts"] if a["id"] == "a_valider")
        self.client.post("/api/alerts/memory", json={
            "alert_key": "a_valider", "state": "muted",
            "fingerprint": alert["fingerprint"]})
        self.operation(iso(7), label="Troisième facture fictive", validated=0)
        self.assertNotIn("a_valider",
                         [a["id"] for a in self.client.get("/api/alerts").get_json()["alerts"]])

    def test_adoption_famille_et_niveau_minimal(self):
        self._alerte_a_valider()
        self.reglages({"alert_families": {"operations": False}})
        payload = self.client.get("/api/alerts").get_json()
        self.assertNotIn("a_valider", [a["id"] for a in payload["alerts"]])
        centre = self.client.get("/api/pilotage/alertes").get_json()
        hidden = next(a for a in centre["hidden"] if a["id"] == "a_valider")
        self.assertEqual(hidden["hidden_reason"], "famille_non_adoptee")
        self.reglages({"alert_families": {"operations": True},
                       "thresholds": {"min_level": "urgent"}})
        payload = self.client.get("/api/alerts").get_json()
        self.assertNotIn("a_valider", [a["id"] for a in payload["alerts"]],
                         "attention < niveau minimal urgent")
        centre = self.client.get("/api/pilotage/alertes").get_json()
        hidden = next(a for a in centre["hidden"] if a["id"] == "a_valider")
        self.assertEqual(hidden["hidden_reason"], "sous_niveau_minimal")

    def test_seuils_reglables_bornes(self):
        response = self.client.put("/api/pilotage/reglages", json={
            "thresholds": {"deadline_alert_days": 999}})
        self.assertEqual(response.status_code, 400)
        response = self.client.put("/api/pilotage/reglages", json={
            "thresholds": {"debt_ratio_attention": 9, "debt_ratio_urgent": 4}})
        self.assertEqual(response.status_code, 400)
        payload = self.reglages({"thresholds": {"deadline_alert_days": 30,
                                                "liquidity_months": 1.5}})
        self.assertEqual(payload["settings"]["thresholds"]["deadline_alert_days"], 30)
        self.assertEqual(payload["settings"]["thresholds"]["liquidity_months"], 1.5)

    def test_echeance_plugin_alerte_si_famille_adoptee(self):
        self.compte()
        self.activer("projets", True)
        with budget_app.connect_db() as db:
            cursor = db.execute(
                "INSERT INTO projets_projets(household_id, title, status) "
                "VALUES('default', 'Toiture fictive', 'en_cours')")
            db.execute(
                "INSERT INTO projets_jalons(household_id, projet_id, label, due_date, state, amount) "
                "VALUES('default', ?, 'Devis couvreur', ?, 'a_faire', 4500)",
                (cursor.lastrowid, iso(5)))
        # Famille projets non adoptée par défaut : pas d'alerte (anti-fatigue).
        payload = self.client.get("/api/alerts").get_json()
        self.assertFalse(any(a["id"].startswith("echeance:projets")
                             for a in payload["alerts"]))
        self.reglages({"alert_families": {"projets": True}})
        payload = self.client.get("/api/alerts").get_json()
        alert = next(a for a in payload["alerts"]
                     if a["id"].startswith("echeance:projets:jalon"))
        self.assertEqual(alert["family"], "projets")
        self.assertIn("Toiture fictive", alert["title"])
        # Plugin désactivé : son fournisseur n'est plus interrogé.
        self.activer("projets", False)
        payload = self.client.get("/api/alerts").get_json()
        self.assertFalse(any(a["id"].startswith("echeance:projets")
                             for a in payload["alerts"]))

    # ---- checklist ---------------------------------------------------------
    def test_checklist_revue_pivot_manuelle_et_vivante(self):
        account = self.compte()
        self.client.put("/api/settings", json={"pivot_day": 23})
        payload = self.client.get("/api/pilotage/checklist").get_json()
        self.assertEqual(payload["pivot_day"], 23)
        titles = [item["title"] for item in payload["items"]]
        self.assertTrue(any("Revue du pivot" in title for title in titles))
        # Idempotente : relire ne duplique pas.
        again = self.client.get("/api/pilotage/checklist").get_json()
        self.assertEqual(len(again["items"]), len(payload["items"]))
        # Élément manuel : ajout, fait, suppression.
        created = self.client.post("/api/pilotage/checklist", json={
            "title": "Renouveler la carte fictive", "due_date": iso(10)})
        self.assertEqual(created.status_code, 201, created.get_json())
        item_id = created.get_json()["id"]
        updated = self.client.put(f"/api/pilotage/checklist/{item_id}",
                                  json={"status": "done"})
        self.assertEqual(updated.get_json()["status"], "done")
        self.assertEqual(
            self.client.delete(f"/api/pilotage/checklist/{item_id}").status_code, 200)
        # Automatique : pas de suppression, écartable, statut conservé.
        auto = next(i for i in payload["items"] if not i["manual"])
        self.assertEqual(
            self.client.delete(f"/api/pilotage/checklist/{auto['id']}").status_code, 400)
        self.client.put(f"/api/pilotage/checklist/{auto['id']}",
                        json={"status": "skipped"})
        again = self.client.get("/api/pilotage/checklist").get_json()
        kept = next(i for i in again["items"] if i["id"] == auto["id"])
        self.assertEqual(kept["status"], "skipped")
        # Famille désadoptée : masquée, données conservées.
        self.reglages({"checklist_families": {"revue_mensuelle": False}})
        payload = self.client.get("/api/pilotage/checklist").get_json()
        self.assertFalse(any(i["family"] == "revue_mensuelle"
                             for i in payload["items"]))
        self.reglages({"checklist_families": {"revue_mensuelle": True}})
        payload = self.client.get("/api/pilotage/checklist").get_json()
        self.assertTrue(any(i["family"] == "revue_mensuelle"
                            for i in payload["items"]))

    def test_checklist_condition_disparue_retiree(self):
        self.compte()
        self.operation(iso(3), label="À valider fictive", validated=0)
        payload = self.client.get("/api/pilotage/checklist").get_json()
        self.assertTrue(any(i["rule_key"] == "operations:a_valider"
                            for i in payload["items"]))
        with budget_app.connect_db() as db:
            db.execute("UPDATE transactions SET validated=1")
        payload = self.client.get("/api/pilotage/checklist").get_json()
        self.assertFalse(any(i["rule_key"] == "operations:a_valider"
                             for i in payload["items"]))

    # ---- calendrier ----------------------------------------------------------
    def test_calendrier_60_jours_fournisseurs(self):
        account = self.compte()
        self.activer("protection", True)
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO recurring(kind, label, category, amount, day, account_id, active) "
                "VALUES('expense', 'Électricité fictive', 'Énergie', 95.50, ?, ?, 1)",
                ((TODAY + timedelta(days=10)).day, account))
            db.execute(
                "INSERT INTO protection_polices(household_id, label, renewal_date, premium, status) "
                "VALUES('default', 'Habitation fictive', ?, 420, 'Active')", (iso(20),))
            db.execute(
                "INSERT INTO protection_polices(household_id, label, renewal_date, premium, status) "
                "VALUES('autre-foyer', 'Police autre foyer', ?, 999, 'Active')", (iso(20),))
        payload = self.client.get("/api/pilotage/calendrier").get_json()
        titles = [e["title"] for bucket in payload["by_date"]
                  for e in bucket["entries"]]
        self.assertIn("Habitation fictive", titles)
        self.assertNotIn("Police autre foyer", titles,
                         "isolation par foyer des fournisseurs")
        providers = {p["id"]: p for p in payload["providers"]}
        self.assertIn("noyau", providers)
        self.assertEqual(providers["protection"]["count"], 1)
        self.assertTrue(all(bucket["date"] <= iso(60)
                            for bucket in payload["by_date"]))

    # ---- trésorerie ------------------------------------------------------------
    def test_tresorerie_30_60_90_sans_double_comptage(self):
        account = self.compte(balance=1000.00)
        # À valider dans 10 jours : -200 ; en retard à valider : -50 (J0).
        self.operation(iso(10), label="Facture fictive", amount=200.00,
                       account_id=account, validated=0)
        self.operation(iso(-5), label="Facture en retard fictive", amount=50.00,
                       account_id=account, validated=0)
        # Récurrence mensuelle non générée : -100 chaque mois.
        day = (TODAY + timedelta(days=15)).day
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO recurring(kind, label, category, amount, day, account_id, active) "
                "VALUES('expense', 'Abonnement fictif', 'Divers', 100.00, ?, ?, 1)",
                (day, account))
            # Emprunt : échéance au calendrier, jamais additionnée ici.
            db.execute(
                "INSERT INTO loans(label, principal, duration_months, start_date, "
                "first_payment_date, payment_day, monthly_payment, active) "
                "VALUES('Crédit fictif', 10000, 24, ?, ?, ?, 450.00, 1)",
                (iso(-60), iso(-30), (TODAY + timedelta(days=12)).day))
        payload = self.client.get("/api/pilotage/tresorerie").get_json()
        account_payload = next(a for a in payload["accounts"]
                               if a["id"] == account)
        h30 = account_payload["horizons"]["30"]
        # 1000 - 50 (retard) - 200 (à valider) - 100 (récurrence) = 650.
        # L'emprunt de 450 n'est pas additionné (sinon double comptage
        # possible avec une récurrence équivalente).
        self.assertEqual(h30["projected_balance"], 650.00)
        self.assertEqual(h30["sorties"], 350.00)
        labels = [f["label"] for f in h30["flows"]]
        self.assertNotIn("Crédit fictif", labels)
        self.assertIn("formula", payload)
        self.assertTrue(payload["limits"])
        # Occurrence générée à valider : comptée une fois, pas deux.
        with budget_app.connect_db() as db:
            rec = db.execute("SELECT id FROM recurring").fetchone()
            occ_date = next(
                f["date"] for f in h30["flows"]
                if f["source"] == "recurrence_non_generee")
            db.execute(
                "INSERT INTO transactions(date, kind, label, amount, recurring_id, "
                "source_key, account_id, validated, imputation_month) "
                "VALUES(?, 'expense', 'Abonnement fictif', 100.00, ?, ?, ?, 0, ?)",
                (occ_date, rec["id"],
                 f"recurring:{rec['id']}:{occ_date[:7]}", account, occ_date[:7]))
        payload = self.client.get("/api/pilotage/tresorerie").get_json()
        h30 = next(a for a in payload["accounts"]
                   if a["id"] == account)["horizons"]["30"]
        self.assertEqual(h30["projected_balance"], 650.00,
                         "générée + à valider = un seul flux de 100")
        sources = [f["source"] for f in h30["flows"]
                   if f["label"] == "Abonnement fictif"]
        self.assertEqual(sources, ["operation_a_valider"])

    # ---- recherche --------------------------------------------------------------
    def test_recherche_globale_groupes_accents(self):
        member = self.membre("Camille Fictive")
        account = self.compte()
        self.operation(iso(-2), label="Assurance habitation fictive",
                       amount=420.00, account_id=account, validated=1)
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO properties(member_id, name, address, property_type, active) "
                "VALUES(?, 'Maison fictive', 'Rue des Lilas 1', 'Maison', 1)", (member,))
            db.execute(
                "INSERT INTO household_projects(label, category) "
                "VALUES('Toiture fictive', 'Travaux')")
        payload = self.client.get(
            "/api/pilotage/recherche?q=habitation").get_json()
        self.assertTrue(payload["groups"]["operations"])
        payload = self.client.get("/api/pilotage/recherche?q=camille").get_json()
        self.assertTrue(payload["groups"]["membres"])
        payload = self.client.get("/api/pilotage/recherche?q=lilas").get_json()
        self.assertTrue(payload["groups"]["biens"])
        payload = self.client.get("/api/pilotage/recherche?q=toiture").get_json()
        self.assertTrue(payload["groups"]["projets"])
        payload = self.client.get("/api/pilotage/recherche?q=zzzqqq").get_json()
        self.assertEqual(payload["total"], 0)

    # ---- engagements --------------------------------------------------------------
    def test_engagements_lecture_seule_doublon_exclu(self):
        account = self.compte()
        self.activer("protection", True)
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO recurring(kind, label, category, amount, day, account_id, active) "
                "VALUES('expense', 'Assurance habitation fictive', 'Assurances', 35.00, 5, ?, 1)",
                (account,))
            db.execute(
                "INSERT INTO protection_polices(household_id, label, premium, frequency, status) "
                "VALUES('default', 'Assurance habitation fictive', 420, 'Annuel', 'Active')")
            db.execute(
                "INSERT INTO loans(label, principal, duration_months, monthly_payment, active) "
                "VALUES('Crédit voiture fictif', 8000, 36, 240.00, 1)")
        payload = self.client.get("/api/pilotage/engagements").get_json()
        # Récurrence 35×12=420 + emprunt 240×12=2880 ; police en doublon exclue.
        self.assertEqual(payload["total_annual_sorties"], 3300.00)
        self.assertEqual(payload["duplicates_excluded"], 1)
        duplicate = next(i for i in payload["items"] if i["possible_duplicate"])
        self.assertEqual(duplicate["source"], "protection")

    # ---- isolation + démo ------------------------------------------------------------
    def test_isolation_par_foyer(self):
        with budget_app.connect_db() as db:
            transversal.save_settings(
                db, "foyer-a", transversal.validate_settings(
                    {"thresholds": {"deadline_alert_days": 45}},
                    transversal.default_settings()))
            transversal.set_memory(db, "foyer-a", "a_valider", "muted", "x")
            transversal.add_manual_item(db, "foyer-a", "Élément foyer A")
            settings_b = transversal.get_settings(db, "foyer-b")
            self.assertEqual(
                settings_b["thresholds"]["deadline_alert_days"], 14)
            self.assertEqual(transversal.get_memory(db, "foyer-b"), {})
            items_b = transversal.list_checklist(
                db, "foyer-b", settings_b, "2027-01")
            self.assertFalse(any(i["title"] == "Élément foyer A"
                                 for i in items_b))

    def test_demo_lecture_seule(self):
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            self.assertEqual(
                self.client.get("/api/pilotage/alertes").status_code, 200)
            self.assertEqual(
                self.client.get("/api/pilotage/tresorerie").status_code, 200)
            for url in ("/api/pilotage/checklist", "/api/pilotage/calendrier",
                        "/api/pilotage/engagements", "/api/pilotage/reglages",
                        "/api/pilotage/recherche?q=assurance"):
                self.assertEqual(self.client.get(url).status_code, 200, url)
            for method, url, payload in (
                    ("post", "/api/alerts/memory",
                     {"alert_key": "x", "state": "seen"}),
                    ("post", "/api/pilotage/checklist", {"title": "x"}),
                    ("put", "/api/pilotage/reglages", {"thresholds": {}})):
                response = getattr(self.client, method)(url, json=payload)
                self.assertEqual(response.status_code, 403, url)
                self.assertTrue(response.get_json().get("demo_readonly"))
        finally:
            budget_app.app.config.update(DEMO_MODE=False)


if __name__ == "__main__":
    unittest.main()
