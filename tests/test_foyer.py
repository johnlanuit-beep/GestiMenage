# -*- coding: utf-8 -*-
"""Foyer réel (Lot 4) : rôles, partages, garde, animaux, inventaire.

Activation par foyer (désactivé par défaut, données conservées),
matrice de droits et blocage d'écriture du membre lecture seule
identifié, répartition au centime (égal/parts/pourcentages/montants),
soldes « qui doit quoi » somme zéro et règlement minimal (cas chiffré
au centime), tiers, archivage hors soldes, enfants/garde/pension,
soins animaux sans dupliquer la fiche du cœur, inventaire et totaux
explicables, échéances Pilotage famille foyer, Milow lecture seule
avec sources (actif et inactif), isolation par foyer, démo fictive
lecture seule, Dockerfile et exception .gitignore. Données fictives.
"""
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault(
    "GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-foyer.sqlite3"))

import app as budget_app
import foyer
import plugins
import transversal
from plugins.milow.engine import LocalDeterministicProvider as MilowEngine

TODAY = date.today()


def iso(days):
    return (TODAY + timedelta(days=days)).isoformat()


class FoyerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            foyer.init_schema(db)
            transversal.init_schema(db)
            for table in ("foyer_shared_shares", "foyer_shared_expenses",
                          "foyer_reimbursements", "foyer_children",
                          "foyer_pet_care", "foyer_inventory",
                          "foyer_member_roles", "household_pets",
                          "allocations", "transactions", "app_settings",
                          "members"):
                db.execute(f"DELETE FROM {table}")
        self.activer(True)

    # ---- utilitaires ---------------------------------------------------
    def activer(self, enabled):
        response = self.client.put(
            "/api/settings", json={"modules_enabled": {"foyer": enabled}})
        self.assertEqual(response.status_code, 200, response.get_json())

    def membre(self, name, dependent=False, email=""):
        response = self.client.post("/api/members", json={
            "name": name, "relationship": "Fille" if dependent else "Père",
            "dependent": dependent, "marital_status": "Marié",
            "birth_date": "1985-04-02", "email": email})
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["id"]

    def data(self):
        response = self.client.get("/api/modules/foyer")
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def depense(self, payer, amount=90.0, participants=None, mode="egal",
                label="Courses fictives"):
        response = self.client.post("/api/modules/foyer/expenses", json={
            "label": label, "date": iso(-2), "amount": amount,
            "payer_member_id": payer, "category": "Courses",
            "split_mode": mode, "participants": participants or []})
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["expense"]

    # ---- contrat module --------------------------------------------------
    def test_manifeste_integration_et_desactive_par_defaut(self):
        manifest = next(m for m in plugins.manifests()
                        if m["id"] == "foyer")
        self.assertTrue(manifest["loaded"], manifest["error"])
        self.assertFalse(manifest["default_enabled"])
        self.assertTrue(manifest["demo_enabled"])
        self.assertEqual(manifest["integration"]["mode"], "integrated")
        self.assertEqual(manifest["integration"]["route"], "module/foyer")
        self.assertEqual(manifest["integration"]["group"], "foyer")
        self.assertTrue(manifest["echeances"]["fournisseur"])
        # Désactivé : écran et API fermés, données conservées.
        alex = self.membre("Alex Fictif")
        self.depense(alex, participants=[{"member_id": alex}])
        self.activer(False)
        self.assertEqual(
            self.client.get("/api/modules/foyer/view").status_code, 403)
        self.assertEqual(
            self.client.get("/api/modules/foyer").status_code, 403)
        self.activer(True)
        self.assertEqual(len(self.data()["expenses"]), 1)
        # Fragment intégré, jamais page autonome ; ancienne adresse.
        fragment = self.client.get("/api/modules/foyer/view")
        self.assertEqual(fragment.status_code, 200)
        html = fragment.get_data(as_text=True)
        self.assertIn('data-module-view="foyer"', html)
        self.assertNotIn("<html", html)
        redirect = self.client.get("/foyer-reel")
        self.assertEqual(redirect.status_code, 302)
        self.assertIn("#module/foyer", redirect.headers["Location"])

    def test_dockerfile_et_gitignore(self):
        root = Path(__file__).resolve().parent.parent
        dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("foyer.py", dockerfile)
        gitignore = (root / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("!plugins/foyer/__init__.py", gitignore)
        self.assertTrue((root / "plugins/foyer/__init__.py").exists())

    # ---- membres, rôles, présence, participation -------------------------
    def test_roles_proposes_puis_declares_et_matrice(self):
        alex = self.membre("Alex Fictif")
        lea = self.membre("Léa Fictive", dependent=True)
        members = {m["name"]: m for m in self.data()["members"]}
        self.assertFalse(members["Alex Fictif"]["declared"])
        self.assertEqual(members["Alex Fictif"]["role"], "contributeur")
        self.assertEqual(members["Léa Fictive"]["role"], "enfant")
        response = self.client.post("/api/modules/foyer/roles", json={
            "member_id": alex, "role": "gestionnaire",
            "presence": "resident", "participation_mode": "fixe",
            "participation_amount": 450.0})
        self.assertEqual(response.status_code, 200, response.get_json())
        member = response.get_json()["member"]
        self.assertTrue(member["declared"])
        self.assertEqual(member["role_label"], "Gestionnaire")
        # Hébergé temporaire avec période et participation en %.
        response = self.client.post("/api/modules/foyer/roles", json={
            "member_id": lea, "role": "invite", "presence": "heberge",
            "presence_start": iso(-10), "presence_end": iso(20),
            "participation_mode": "pourcentage",
            "participation_percent": 25})
        self.assertEqual(response.status_code, 200, response.get_json())
        matrix = {r["role"]: r for r in self.data()["rights_matrix"]}
        self.assertTrue(matrix["gestionnaire"]["droits"]["roles"])
        self.assertFalse(matrix["lecture"]["droits"]["ecriture"])
        self.assertFalse(matrix["enfant"]["droits"]["reglages"])
        # Validations : rôle inconnu, période inversée, % hors bornes.
        for payload in (
                {"member_id": alex, "role": "roi"},
                {"member_id": alex, "role": "lecture",
                 "presence_start": iso(5), "presence_end": iso(-5)},
                {"member_id": alex, "role": "lecture",
                 "participation_mode": "pourcentage",
                 "participation_percent": 140}):
            self.assertEqual(
                self.client.post("/api/modules/foyer/roles",
                                 json=payload).status_code, 400)

    def test_lecture_seule_identifiee_ne_peut_pas_ecrire(self):
        with budget_app.connect_db() as db:
            foyer.init_schema(db)
            db.execute(
                "INSERT INTO members(name, email, active) VALUES (?, ?, 1)",
                ("Sam Lecture", "sam.lecture@example.be"))
            member_id = db.execute(
                "SELECT id FROM members WHERE name='Sam Lecture'"
            ).fetchone()[0]
            foyer.upsert_role(db, "default", {
                "member_id": member_id, "role": "lecture"})
            db.commit()
            self.assertTrue(foyer.write_block_reason(
                db, "default", "sam.lecture@example.be", "gestionnaire"))
            self.assertEqual(foyer.write_block_reason(
                db, "default", "sam.lecture@example.be", "super-admin"), "")
            self.assertEqual(foyer.write_block_reason(
                db, "default", "autre@example.be", "gestionnaire"), "")
            self.assertEqual(foyer.write_block_reason(
                db, "autre-foyer", "sam.lecture@example.be",
                "gestionnaire"), "")

    # ---- dépenses partagées : répartition au centime ---------------------
    def test_repartition_au_centime_tous_modes(self):
        parts = foyer.compute_shares(100.0, "egal", [
            {"name": "A"}, {"name": "B"}, {"name": "C"}])
        self.assertEqual([p["share_amount"] for p in parts],
                         [33.34, 33.33, 33.33])
        parts = foyer.compute_shares(90.0, "parts", [
            {"name": "A", "weight": 2}, {"name": "B", "weight": 1}])
        self.assertEqual([p["share_amount"] for p in parts], [60.0, 30.0])
        parts = foyer.compute_shares(180.0, "pourcentage", [
            {"name": "A", "percent": 50}, {"name": "B", "percent": 50}])
        self.assertEqual([p["share_amount"] for p in parts], [90.0, 90.0])
        parts = foyer.compute_shares(50.0, "montants", [
            {"name": "A", "amount": 20.0}, {"name": "B", "amount": 30.0}])
        self.assertEqual([p["share_amount"] for p in parts], [20.0, 30.0])
        for amount, mode, participants in (
                (100.0, "pourcentage",
                 [{"name": "A", "percent": 60}]),
                (50.0, "montants", [{"name": "A", "amount": 20.0}]),
                (50.0, "egal", [{"name": "A"}, {"name": "A"}]),
                (0.0, "egal", [{"name": "A"}]),
                (50.0, "parts", [{"name": "A", "weight": 0}])):
            with self.assertRaises(ValueError):
                foyer.compute_shares(amount, mode, participants)

    def test_soldes_qui_doit_quoi_et_reglement_minimal(self):
        alex = self.membre("Alex Fictif")
        sam = self.membre("Sam Fictif")
        # Alex avance 90 pour Alex+Sam (45 chacun) ; Sam avance 180
        # pour Alex 50 % + tiers 50 % ; Sam rembourse 20 à Alex.
        self.depense(alex, 90.0, [{"member_id": alex},
                                  {"member_id": sam}])
        self.depense(sam, 180.0,
                     [{"member_id": alex, "percent": 50},
                      {"name": "Autre parent fictif", "percent": 50}],
                     mode="pourcentage", label="Frais de garde fictifs")
        response = self.client.post(
            "/api/modules/foyer/reimbursements", json={
                "from_member_id": sam, "to_member_id": alex,
                "date": iso(-1), "amount": 20.0, "method": "Virement"})
        self.assertEqual(response.status_code, 201, response.get_json())
        balances = self.data()["balances"]
        persons = {p["name"]: p for p in balances["persons"]}
        # Alex : 90 − (45+90) + 0 − 20 = −65 ; Sam : 180 − 45 + 20 = 155 ;
        # tiers : 0 − 90 = −90. Somme zéro.
        self.assertEqual(persons["Alex Fictif"]["balance"], -65.0)
        self.assertEqual(persons["Sam Fictif"]["balance"], 155.0)
        self.assertEqual(persons["Autre parent fictif"]["balance"], -90.0)
        self.assertTrue(persons["Autre parent fictif"]["is_tiers"])
        self.assertEqual(balances["total_check"], 0.0)
        self.assertTrue(persons["Alex Fictif"]["lines"])
        self.assertIn("avancé", balances["formula"])
        settlements = balances["settlements"]
        self.assertEqual(
            [(s["from_name"], s["to_name"], s["amount"])
             for s in settlements],
            [("Autre parent fictif", "Sam Fictif", 90.0),
             ("Alex Fictif", "Sam Fictif", 65.0)])
        # Archivage : la dépense sort des soldes, sans suppression.
        expense_id = self.data()["expenses"][0]["id"]
        response = self.client.post(
            f"/api/modules/foyer/expenses/{expense_id}/archive",
            json={"archived": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.data()["balances"]["total_check"], 0.0)
        self.assertEqual(len(self.data()["expenses"]), 2)
        # Remboursement à soi-même refusé.
        self.assertEqual(self.client.post(
            "/api/modules/foyer/reimbursements", json={
                "from_member_id": alex, "to_member_id": alex,
                "amount": 10.0}).status_code, 400)

    def test_isolation_par_foyer(self):
        with budget_app.connect_db() as db:
            foyer.init_schema(db)
            foyer.save_expense(db, "foyer-a", {
                "label": "Dépense A", "amount": 60.0,
                "payer_name": "Tiers A", "split_mode": "egal",
                "participants": [{"name": "Tiers A"},
                                 {"name": "Tiers B"}]})
            db.commit()
            self.assertEqual(
                len(foyer.list_expenses(db, "foyer-a")), 1)
            self.assertEqual(foyer.list_expenses(db, "foyer-b"), [])
            self.assertEqual(
                foyer.balances(db, "foyer-b")["persons"], [])

    # ---- enfants et garde --------------------------------------------------
    def test_enfants_garde_pension_et_echeances(self):
        lea = self.membre("Léa Fictive", dependent=True)
        response = self.client.post("/api/modules/foyer/children", json={
            "member_id": lea, "name": "Léa", "garde_mode": "alternee",
            "garde_rythme": "semaines_paires",
            "other_parent_name": "Autre parent fictif",
            "pension_direction": "recue", "pension_amount": 150.0,
            "pension_day": 5, "next_review_date": iso(10)})
        self.assertEqual(response.status_code, 201, response.get_json())
        child = response.get_json()["child"]
        self.assertEqual(child["garde_label"], "Garde alternée")
        # Pension sans montant, jour impossible : refusés.
        for payload in (
                {"name": "X", "pension_direction": "versee"},
                {"name": "X", "pension_direction": "versee",
                 "pension_amount": 100, "pension_day": 31}):
            self.assertEqual(self.client.post(
                "/api/modules/foyer/children",
                json=payload).status_code, 400)
        with budget_app.connect_db() as db:
            items = foyer.deadlines(db, "default", TODAY,
                                    TODAY + timedelta(days=62))
        pension = [i for i in items if i["key"].startswith("foyer:pension")]
        self.assertGreaterEqual(len(pension), 2)
        self.assertTrue(all(i["amount"] == 150.0
                            and i["direction"] == "entree"
                            and i["family"] == "foyer"
                            and i["view"] == "module/foyer"
                            for i in pension))
        self.assertTrue(any(i["key"].startswith("foyer:garde")
                            for i in items))
        # Fournisseur déclaré du plugin, mêmes échéances.
        with budget_app.connect_db() as db:
            module_items = plugins.deadline_providers({"foyer"})["foyer"](
                db, "default", TODAY, TODAY + timedelta(days=62))
        self.assertEqual(len(module_items), len(items))

    # ---- animaux ------------------------------------------------------------
    def test_animaux_suivi_sans_dupliquer_la_fiche(self):
        response = self.client.post("/api/pets", json={
            "name": "Nala Fictive", "species": "Chat", "sex": "Femelle"})
        self.assertEqual(response.status_code, 201, response.get_json())
        pet_id = response.get_json()["id"]
        pets = self.data()["pets"]
        self.assertEqual(len(pets), 1)
        self.assertFalse(pets[0]["care"]["declared"])
        response = self.client.put(
            f"/api/modules/foyer/pets/{pet_id}/care", json={
                "vet_name": "Clinique fictive", "chip_number": "123",
                "sterilized": True, "next_vaccine_date": iso(15),
                "next_vet_date": iso(30)})
        self.assertEqual(response.status_code, 200, response.get_json())
        pet = self.data()["pets"][0]
        self.assertTrue(pet["care"]["declared"])
        self.assertEqual(pet["care"]["vet_name"], "Clinique fictive")
        with budget_app.connect_db() as db:
            items = foyer.deadlines(db, "default", TODAY,
                                    TODAY + timedelta(days=60))
            count = db.execute(
                "SELECT COUNT(*) FROM household_pets").fetchone()[0]
        self.assertEqual(count, 1)
        self.assertTrue(any("Vaccin" in i["title"] for i in items))
        self.assertEqual(self.client.put(
            "/api/modules/foyer/pets/99999/care",
            json={}).status_code, 400)

    # ---- inventaire -----------------------------------------------------------
    def test_inventaire_totaux_explicables_et_garantie(self):
        for label, category, value, warranty in (
                ("Canapé fictif", "Mobilier", 700.0, ""),
                ("Lave-linge fictif", "Électroménager", 420.0, iso(20)),
                ("Vélo fictif", "Sport & loisirs", 1250.0, iso(200))):
            response = self.client.post(
                "/api/modules/foyer/inventory", json={
                    "label": label, "category": category,
                    "purchase_value": value + 300,
                    "current_value": value, "warranty_until": warranty,
                    "insured": True})
            self.assertEqual(response.status_code, 201,
                             response.get_json())
        totals = self.data()["inventory_totals"]
        self.assertEqual(totals["count"], 3)
        self.assertEqual(totals["current_total"], 2370.0)
        self.assertEqual(totals["insured_count"], 3)
        self.assertIn("somme des valeurs", totals["formula"])
        self.assertEqual(totals["by_category"][0]["category"],
                         "Sport & loisirs")
        with budget_app.connect_db() as db:
            items = foyer.deadlines(db, "default", TODAY,
                                    TODAY + timedelta(days=60))
        self.assertTrue(any(i["key"].startswith("foyer:garantie")
                            for i in items))
        # Catégorie hors liste refusée ; archivage hors totaux.
        self.assertEqual(self.client.post(
            "/api/modules/foyer/inventory", json={
                "label": "X", "category": "Trésor"}).status_code, 400)
        item_id = self.data()["inventory"][0]["id"]
        self.client.post(f"/api/modules/foyer/inventory/{item_id}/archive",
                         json={"archived": True})
        self.assertEqual(self.data()["inventory_totals"]["count"], 2)

    # ---- Milow ----------------------------------------------------------------
    def test_milow_repond_avec_sources_si_actif(self):
        alex = self.membre("Alex Fictif")
        sam = self.membre("Sam Fictif")
        self.depense(alex, 90.0, [{"member_id": alex},
                                  {"member_id": sam}])
        with budget_app.connect_db() as db:
            foyer.init_schema(db)
            soldes = foyer.balances(db, "default")
            data = {"members": [], "accounts": [], "transactions": [],
                    "loans": [], "pivot_day": 23,
                    "current_period": TODAY.strftime("%Y-%m"),
                    "modules": {"foyer": {
                        "persons": soldes["persons"],
                        "settlements": soldes["settlements"],
                        "formula": soldes["formula"],
                        "children": [], "pets": [], "members": [],
                        "inventory": foyer.inventory_totals([])}}}
        answer = MilowEngine().answer("Qui doit quoi à qui ?", data,
                                      today=TODAY)
        self.assertEqual(answer["intent"], "foyer_soldes")
        self.assertIn("Sam Fictif", answer["text"])
        self.assertTrue(answer["sources"])
        self.assertEqual(answer["table"]["rows"][0][3], "45,00 €")
        # Plugin inactif : Milow le dit, n'invente rien.
        data["modules"] = {}
        answer = MilowEngine().answer(
            "Quelles sont nos dépenses partagées ?", data, today=TODAY)
        self.assertEqual(answer["intent"], "foyer")
        self.assertIn("pas activé", answer["text"])

    # ---- démo -------------------------------------------------------------------
    def test_demo_fictive_lecture_seule(self):
        import demo_data
        with budget_app.connect_db() as db:
            budget_app.init_db()
            demo_data.seed_demo(db, today=TODAY)
            db.commit()
            members = foyer.list_members(db, "demo")
            self.assertTrue(all(m["declared"] for m in members))
            balances = foyer.balances(db, "demo")
            self.assertEqual(balances["total_check"], 0.0)
            self.assertTrue(balances["settlements"])
            self.assertEqual(len(foyer.list_children(db, "demo")), 2)
            pets = foyer.list_pets(db, "demo")
            self.assertTrue(any(p["care"]["declared"] for p in pets))
            self.assertGreaterEqual(
                len(foyer.list_inventory(db, "demo")), 4)
            items = foyer.deadlines(db, "demo", TODAY,
                                    TODAY + timedelta(days=60))
            self.assertTrue(any(i["family"] == "foyer" for i in items))
        self.assertGreaterEqual(demo_data.DEMO_SEED_VERSION, 14)


if __name__ == "__main__":
    unittest.main()
