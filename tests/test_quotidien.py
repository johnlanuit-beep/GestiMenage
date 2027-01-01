# -*- coding: utf-8 -*-
"""Véhicule, Maison, Énergie (Lot 5) : trois plugins du quotidien.

Manifestes intégrés au shell et désactivés par défaut, consommation
de plein à plein chiffrée, coût annuel de roulement, garanties et
entretiens de la maison, consommation et coût estimé entre relevés
d'index, livraisons mazout, refus d'un index décroissant, échéances
Pilotage (familles vehicule/maison/energie opt-in), Milow lecture
seule avec sources (actif et inactif), isolation par foyer, démo
fictive lecture seule, Dockerfile et exceptions .gitignore.
Données fictives.
"""
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault(
    "GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-quotidien.sqlite3"))

import app as budget_app
import plugins
import quotidien
import transversal
from plugins.milow.engine import LocalDeterministicProvider as MilowEngine

TODAY = date.today()
MODULES = ("vehicule", "maison", "energie")
TABLES = ("vehicule_pleins", "vehicule_entretiens", "vehicule_vehicules",
          "maison_entretiens", "maison_equipements",
          "energie_releves", "energie_compteurs")


def iso(days):
    return (TODAY + timedelta(days=days)).isoformat()


class QuotidienTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            quotidien.init_schema(db)
            transversal.init_schema(db)
            for table in TABLES + ("app_settings",):
                db.execute(f"DELETE FROM {table}")
        self.activer(True)

    def activer(self, enabled):
        response = self.client.put(
            "/api/settings",
            json={"modules_enabled": {m: enabled for m in MODULES}})
        self.assertEqual(response.status_code, 200, response.get_json())

    def post(self, module, entity, body, status=201):
        response = self.client.post(f"/api/modules/{module}/{entity}",
                                    json=body)
        self.assertEqual(response.status_code, status,
                         response.get_json())
        return response.get_json()["item"]

    def data(self, module):
        response = self.client.get(f"/api/modules/{module}")
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def voiture(self):
        return self.post("vehicule", "vehicules", {
            "label": "Voiture fictive", "kind": "voiture",
            "fuel_type": "essence", "plate": "1-XYZ-999",
            "insurance_company": "Assureur fictif",
            "insurance_renewal_date": iso(50),
            "insurance_annual_cost": 720,
            "technical_inspection_until": iso(35),
            "next_service_date": iso(70), "next_service_km": 45000,
            "tires_current": "hiver", "tires_next_swap": iso(80)})

    # ---- contrat modules ------------------------------------------------
    def test_manifestes_integres_desactives_par_defaut(self):
        manifests = {m["id"]: m for m in plugins.manifests()}
        for module_id in MODULES:
            manifest = manifests[module_id]
            self.assertTrue(manifest["loaded"], manifest["error"])
            self.assertFalse(manifest["default_enabled"])
            self.assertTrue(manifest["demo_enabled"])
            self.assertEqual(manifest["integration"]["mode"], "integrated")
            self.assertEqual(manifest["integration"]["route"],
                             f"module/{module_id}")
            self.assertTrue(manifest["echeances"]["fournisseur"])
            fragment = self.client.get(f"/api/modules/{module_id}/view")
            self.assertEqual(fragment.status_code, 200)
            self.assertNotIn(b"<html", fragment.data.lower())
            self.assertIn(b"data-quotidien-module", fragment.data)
        # Désactivés : écran fermé, données conservées à la réactivation.
        vehicle = self.voiture()
        self.activer(False)
        for module_id in MODULES:
            self.assertEqual(
                self.client.get(f"/api/modules/{module_id}").status_code,
                403)
        self.activer(True)
        rows = self.data("vehicule")["entities"]["vehicules"]["rows"]
        self.assertEqual([r["id"] for r in rows], [vehicle["id"]])

    def test_dockerfile_et_gitignore(self):
        root = Path(__file__).resolve().parent.parent
        dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("quotidien.py", dockerfile)
        gitignore = (root / ".gitignore").read_text(encoding="utf-8")
        for module_id in MODULES:
            self.assertIn(f"!plugins/{module_id}/__init__.py", gitignore)

    # ---- véhicule ---------------------------------------------------------
    def test_consommation_plein_a_plein_et_cout_annuel(self):
        vehicle = self.voiture()
        # Plein complet, partiel, plein complet : 33 L / 600 km.
        for days, km, qty, cost, full in (
                (-90, 42000, 40.0, 68.00, 1), (-60, 42300, 15.0, 25.50, 0),
                (-30, 42600, 18.0, 30.60, 1), (-5, 43200, 33.0, 56.10, 1)):
            self.post("vehicule", "pleins", {
                "vehicle_id": vehicle["id"], "date": iso(days), "km": km,
                "quantity": qty, "total_cost": cost, "full_tank": full})
        self.post("vehicule", "entretiens", {
            "vehicle_id": vehicle["id"], "kind": "controle_technique",
            "label": "Contrôle technique fictif", "date": iso(-330),
            "km": 39800, "cost": 45.00, "result": "remarques",
            "next_date": iso(35)})
        self.post("vehicule", "entretiens", {
            "vehicle_id": vehicle["id"], "kind": "pneus",
            "label": "Permutation pneus hiver", "date": iso(-40),
            "km": 42900, "cost": 60.00, "next_date": iso(80)})
        with budget_app.connect_db() as db:
            stats = quotidien.vehicle_stats(
                db, "default",
                quotidien.list_items(db, "default", "vehicule",
                                     "vehicules")[0], TODAY)
        self.assertEqual(len(stats["segments"]), 2)
        self.assertEqual(stats["segments"][0]["quantity"], 33.0)
        self.assertEqual(stats["segments"][0]["per_100km"], 5.5)
        self.assertEqual(stats["average_per_100km"], 5.5)
        # Carburant 12 mois 180,20 + entretiens 105 + assurance 720.
        self.assertEqual(stats["fuel_12m"], 180.20)
        self.assertEqual(stats["service_12m"], 105.00)
        self.assertEqual(stats["annual_running_cost"], 1005.20)
        self.assertTrue(any("plein à plein" in line
                            for line in stats["explain"]))
        card = self.data("vehicule")["summary"]["cards"][0]
        self.assertIn("5,50 L/100 km", card["value"])
        # Échéances : CT, assurance, entretien, pneus.
        with budget_app.connect_db() as db:
            items = quotidien.deadlines(db, "default", "vehicule", TODAY,
                                        TODAY + timedelta(days=90))
        keys = {i["key"].split(":")[1] for i in items}
        self.assertTrue({"ct", "assurance", "entretien", "pneus"} <= keys)
        self.assertTrue(all(i["family"] == "vehicule" for i in items))
        # Fiche et intervention portent la même date de CT : une seule
        # échéance, pas de doublon dans le Pilotage.
        self.assertEqual(
            len([i for i in items if "Contrôle technique" in i["title"]]),
            1)
        assurance = next(i for i in items if ":assurance:" in i["key"])
        self.assertEqual(assurance["amount"], 720)
        self.assertEqual(assurance["direction"], "sortie")
        # Validation : type inconnu et plein sans quantité refusés.
        self.assertEqual(self.client.post(
            "/api/modules/vehicule/vehicules",
            json={"label": "X", "kind": "fusée"}).status_code, 400)
        self.assertEqual(self.client.post(
            "/api/modules/vehicule/pleins",
            json={"vehicle_id": vehicle["id"], "date": iso(0),
                  "km": 43300}).status_code, 400)

    # ---- maison -------------------------------------------------------------
    def test_maison_garanties_manuels_entretiens(self):
        boiler = self.post("maison", "equipements", {
            "label": "Chaudière fictive", "category": "chauffage",
            "location": "Buanderie", "warranty_until": iso(400),
            "manual_ref": "Classeur Maison, onglet Chauffage",
            "next_maintenance_date": iso(25),
            "maintenance_interval_months": 12, "condition": "bon"})
        self.post("maison", "equipements", {
            "label": "Lave-linge fictif", "category": "electromenager",
            "warranty_until": iso(38),
            "manual_ref": "https://example.invalid/manuel"})
        self.post("maison", "entretiens", {
            "kind": "chaudiere", "label": "Entretien annuel fictif",
            "equipment_id": boiler["id"], "date": iso(-340),
            "cost": 145.00, "provider": "Chauffagiste fictif",
            "next_date": iso(25)})
        self.post("maison", "entretiens", {
            "kind": "ramonage", "label": "Ramonage fictif",
            "date": iso(-300), "cost": 85.00, "next_date": iso(65)})
        summary = self.data("maison")["summary"]
        cards = {c["key"]: c for c in summary["cards"]}
        self.assertEqual(cards["maison-equipements"]["value"], "2")
        self.assertIn("1 garantie(s)", cards["maison-equipements"]["sub"])
        self.assertEqual(cards["maison-entretiens-12m"]["value"],
                         "230,00 €")
        with budget_app.connect_db() as db:
            items = quotidien.deadlines(db, "default", "maison", TODAY,
                                        TODAY + timedelta(days=90))
        titles = " ".join(i["title"] for i in items)
        self.assertIn("Fin de garantie — Lave-linge fictif", titles)
        self.assertIn("Ramonage", titles)
        self.assertTrue(all(i["family"] == "maison" for i in items))
        # Archivage hors synthèse, sans suppression.
        self.client.post(
            f"/api/modules/maison/equipements/{boiler['id']}/archive",
            json={"archived": True})
        cards = {c["key"]: c
                 for c in self.data("maison")["summary"]["cards"]}
        self.assertEqual(cards["maison-equipements"]["value"], "1")

    # ---- énergie -------------------------------------------------------------
    def test_energie_releves_cout_estime_et_mazout(self):
        meter = self.post("energie", "compteurs", {
            "label": "Électricité fictive", "energy_type": "electricite",
            "supplier": "Fournisseur fictif", "unit_price": 0.32,
            "fixed_annual_fee": 120, "contract_end_date": iso(55),
            "next_reading_date": iso(20)})
        self.assertEqual(meter["unit"], "kWh")
        for days, reading in ((-180, 12000), (-90, 13500), (-2, 14800)):
            self.post("energie", "releves", {
                "meter_id": meter["id"], "date": iso(days),
                "reading": reading})
        with budget_app.connect_db() as db:
            stats = quotidien.meter_stats(
                db, "default",
                quotidien.list_items(db, "default", "energie",
                                     "compteurs")[0], TODAY)
        last = stats["last_period"]
        self.assertEqual(last["consumption"], 1300)
        self.assertEqual(last["days"], 88)
        # 1300 × 0,32 = 416 + 120 × 88/365 = 28,93 → 444,93.
        self.assertEqual(last["energy_cost"], 416.00)
        self.assertEqual(last["estimated_cost"], 444.93)
        self.assertTrue(any("facture du fournisseur fait foi" in line
                            for line in stats["explain"]))
        # Index décroissant refusé, rien d'écrit.
        response = self.client.post("/api/modules/energie/releves", json={
            "meter_id": meter["id"], "date": iso(0), "reading": 14000})
        self.assertEqual(response.status_code, 400)
        self.assertIn("inférieur", response.get_json()["error"])
        # Mazout : livraisons, prix moyen, pas de fausse consommation.
        tank = self.post("energie", "compteurs", {
            "label": "Cuve fictive", "energy_type": "mazout",
            "unit_price": 1.05, "capacity": 3000})
        self.assertEqual(tank["unit"], "L")
        for days, qty, cost in ((-300, 1200, 1260.00), (-60, 900, 945.00)):
            self.post("energie", "releves", {
                "meter_id": tank["id"], "date": iso(days),
                "delivered_quantity": qty, "cost": cost})
        with budget_app.connect_db() as db:
            tank_row = next(
                m for m in quotidien.list_items(db, "default", "energie",
                                                "compteurs")
                if m["id"] == tank["id"])
            tank_stats = quotidien.meter_stats(db, "default", tank_row,
                                               TODAY)
            items = quotidien.deadlines(db, "default", "energie", TODAY,
                                        TODAY + timedelta(days=90))
        self.assertEqual(tank_stats["delivered_total"], 2100)
        self.assertEqual(tank_stats["avg_delivery_price"], 1.05)
        self.assertIsNone(tank_stats["last_period"])
        keys = {i["key"].split(":")[1] for i in items}
        self.assertEqual(keys, {"contrat", "releve"})

    # ---- pilotage -------------------------------------------------------------
    def test_familles_pilotage_opt_in(self):
        for module_id in MODULES:
            family = transversal.FAMILIES[module_id]
            self.assertFalse(family["alert_default"])
            self.assertFalse(family["checklist_default"])
            self.assertEqual(family["source"], module_id)
        providers = plugins.deadline_providers(set(MODULES))
        self.assertTrue(set(MODULES) <= set(providers))

    # ---- isolation -------------------------------------------------------------
    def test_isolation_par_foyer(self):
        vehicle = self.voiture()
        with budget_app.connect_db() as db:
            quotidien.save_item(db, "autre-foyer", "vehicule", "vehicules",
                                {"label": "Véhicule secret fictif"})
            db.commit()
            mine = quotidien.list_items(db, "default", "vehicule",
                                        "vehicules")
            self.assertEqual([v["id"] for v in mine], [vehicle["id"]])
            # Rattacher un plein au véhicule d'un autre foyer : refusé.
            other_id = quotidien.list_items(
                db, "autre-foyer", "vehicule", "vehicules")[0]["id"]
        response = self.client.post("/api/modules/vehicule/pleins", json={
            "vehicle_id": other_id, "date": iso(0), "km": 1000,
            "quantity": 10})
        self.assertEqual(response.status_code, 400)

    # ---- Milow -------------------------------------------------------------------
    def test_milow_repond_avec_sources_si_actif(self):
        vehicle = self.voiture()
        for days, km, qty, cost in ((-90, 42000, 40.0, 68.00),
                                    (-30, 42600, 33.0, 56.10)):
            self.post("vehicule", "pleins", {
                "vehicle_id": vehicle["id"], "date": iso(days), "km": km,
                "quantity": qty, "total_cost": cost, "full_tank": 1})
        meter = self.post("energie", "compteurs", {
            "label": "Électricité fictive", "energy_type": "electricite",
            "unit_price": 0.32, "fixed_annual_fee": 120})
        for days, reading in ((-90, 13500), (-2, 14800)):
            self.post("energie", "releves", {
                "meter_id": meter["id"], "date": iso(days),
                "reading": reading})
        with budget_app.connect_db() as db:
            modules = {m: quotidien.milow_summary(db, "default", m, TODAY)
                       for m in MODULES}
        data = {"members": [], "accounts": [], "transactions": [],
                "loans": [], "pivot_day": 23,
                "current_period": TODAY.strftime("%Y-%m"),
                "modules": modules}
        answer = MilowEngine().answer(
            "Quelle est la consommation de la voiture ?", data, today=TODAY)
        self.assertEqual(answer["intent"], "vehicule")
        self.assertIn("5,50 L/100 km", answer["text"])
        self.assertTrue(answer["sources"])
        answer = MilowEngine().answer(
            "Quelle est notre consommation d'électricité ?", data,
            today=TODAY)
        self.assertEqual(answer["intent"], "energie")
        self.assertIn("1 300", answer["text"])
        # Plugins inactifs : Milow le dit, n'invente rien.
        data["modules"] = {}
        for question, intent in (
                ("Quand passe le contrôle technique de la voiture ?",
                 "vehicule"),
                ("Quand l'entretien de la chaudière ?", "maison"),
                ("Quel est le relevé du compteur ?", "energie")):
            answer = MilowEngine().answer(question, data, today=TODAY)
            self.assertEqual(answer["intent"], intent, question)
            self.assertIn("pas activé", answer["text"])

    # ---- démo -------------------------------------------------------------------
    def test_demo_fictive_lecture_seule(self):
        import demo_data
        with budget_app.connect_db() as db:
            budget_app.init_db()
            demo_data.seed_demo(db, today=TODAY)
            db.commit()
            vehicles = quotidien.list_items(db, "demo", "vehicule",
                                            "vehicules")
            self.assertGreaterEqual(len(vehicles), 2)
            stats = quotidien.vehicle_stats(db, "demo", vehicles[0], TODAY)
            self.assertEqual(stats["average_per_100km"], 5.5)
            equipment = quotidien.list_items(db, "demo", "maison",
                                             "equipements")
            self.assertGreaterEqual(len(equipment), 4)
            meters = quotidien.list_items(db, "demo", "energie",
                                          "compteurs")
            self.assertEqual(len(meters), 4)
            elec = next(m for m in meters
                        if m["energy_type"] == "electricite")
            elec_stats = quotidien.meter_stats(db, "demo", elec, TODAY)
            self.assertEqual(elec_stats["last_period"]["consumption"],
                             1300)
            for module_id in MODULES:
                items = quotidien.deadlines(
                    db, "demo", module_id, TODAY,
                    TODAY + timedelta(days=60))
                self.assertTrue(items, module_id)
                self.assertTrue(
                    all(i["family"] == module_id for i in items))
        self.assertGreaterEqual(demo_data.DEMO_SEED_VERSION, 15)


if __name__ == "__main__":
    unittest.main()
