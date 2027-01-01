# -*- coding: utf-8 -*-
"""Plans d'entretien : maison, véhicule, jardin, appareils.

Manifestes intégrés au shell et désactivés par défaut, prochaine
échéance calculée (intervalle, saisonnier, manuel, kilomètres)
explicable au clic, historique et coûts, bouton « Fait », refus des
plans incomplets, échéances Pilotage (familles opt-in) dédupliquées
contre le Lot 5, Milow lecture seule avec sources (actif et
inactif), isolation par foyer, démo fictive lecture seule,
Dockerfile et exceptions .gitignore. Données fictives.
"""
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault(
    "GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-plans.sqlite3"))

import app as budget_app
import plans_entretien as plans
import plugins
import quotidien
import transversal
from plugins.milow.engine import LocalDeterministicProvider as MilowEngine

TODAY = date.today()
MODULES = ("entretien_maison", "entretien_vehicule", "jardin",
           "appareils")
TABLES = tuple(f"{m}_{e}" for m in MODULES
               for e in ("realisations", "plans"))


def iso(days):
    return (TODAY + timedelta(days=days)).isoformat()


class PlansEntretienTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False,
                                     DEMO_MODE=False)
        with budget_app.connect_db() as db:
            plans.init_schema(db)
            quotidien.init_schema(db)
            transversal.init_schema(db)
            for table in TABLES + (
                    "vehicule_pleins", "vehicule_entretiens",
                    "vehicule_vehicules", "maison_entretiens",
                    "maison_equipements", "app_settings"):
                db.execute(f"DELETE FROM {table}")
        self.activer(True)

    def activer(self, enabled):
        response = self.client.put(
            "/api/settings",
            json={"modules_enabled": {m: enabled for m in MODULES}})
        self.assertEqual(response.status_code, 200,
                         response.get_json())

    def post(self, module, entity, body, status=201):
        response = self.client.post(f"/api/modules/{module}/{entity}",
                                    json=body)
        self.assertEqual(response.status_code, status,
                         response.get_json())
        return response.get_json()["item"]

    def data(self, module):
        response = self.client.get(f"/api/modules/{module}")
        self.assertEqual(response.status_code, 200,
                         response.get_json())
        return response.get_json()

    def plan_maison(self, **kw):
        body = {"label": "Entretien chaudière fictif",
                "target": "Chaudière fictive", "category": "chauffage",
                "mode": "intervalle", "interval_value": 12,
                "interval_unit": "mois", "estimated_cost": 150,
                "provider": "Chauffagiste fictif"}
        body.update(kw)
        return self.post("entretien_maison", "plans", body)

    # ---- manifestes -----------------------------------------------------
    def test_manifestes_integres_desactives_par_defaut(self):
        manifests = {m["id"]: m for m in plugins.manifests()}
        for module_id in MODULES:
            manifest = manifests[module_id]
            self.assertTrue(manifest["loaded"], manifest)
            self.assertFalse(manifest["default_enabled"])
            self.assertTrue(manifest["demo_enabled"])
            integration = manifest["integration"]
            self.assertEqual(integration["mode"], "integrated")
            self.assertEqual(integration["route"],
                             f"module/{module_id}")
            self.assertEqual(integration["group"], "foyer")
            self.assertTrue(manifest["echeances"]["fournisseur"])
            # Fragment intégré, jamais de page autonome.
            response = self.client.get(
                f"/api/modules/{module_id}/view")
            self.assertEqual(response.status_code, 200)
            page = response.get_data(as_text=True)
            self.assertNotIn("<html", page)
            self.assertIn(f'data-plans-module="{module_id}"', page)
            # Ancienne adresse : redirection vers la vue intégrée.
            legacy = self.client.get(f"/{module_id}")
            self.assertEqual(legacy.status_code, 302)
            self.assertIn(f"#module/{module_id}",
                          legacy.headers["Location"])
        # Désactivé : écran et API refusés, données conservées.
        self.plan_maison(start_date=iso(10))
        self.activer(False)
        response = self.client.get("/api/modules/entretien_maison")
        self.assertEqual(response.status_code, 403)
        self.assertTrue(response.get_json()["module_disabled"])
        self.activer(True)
        rows = self.data("entretien_maison")["entities"]["plans"]["rows"]
        self.assertEqual(len(rows), 1)

    def test_dockerfile_et_gitignore(self):
        root = Path(__file__).resolve().parent.parent
        dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("plans_entretien.py", dockerfile)
        gitignore = (root / ".gitignore").read_text(encoding="utf-8")
        for module_id in MODULES:
            self.assertIn(f"!plugins/{module_id}/__init__.py",
                          gitignore)

    # ---- échéance calculée ------------------------------------------------
    def test_intervalle_depuis_derniere_realisation(self):
        plan = self.plan_maison()
        # Sans réalisation ni départ : rien d'inventé.
        row = self.data("entretien_maison")["entities"]["plans"]["rows"][0]
        self.assertEqual(row["prochaine_echeance"], "")
        self.assertEqual(row["statut_echeance"],
                         "Sans échéance calculée")
        self.assertTrue(any("rien n'est inventé" in line for line
                            in row["echeance_detail"]["explain"]))
        self.post("entretien_maison", "realisations", {
            "plan_id": plan["id"], "date": iso(-340), "result": "fait",
            "cost": 145, "provider": "Chauffagiste fictif"})
        row = self.data("entretien_maison")["entities"]["plans"]["rows"][0]
        expected = plans._add_interval(TODAY - timedelta(days=340),
                                       12, "mois")
        self.assertEqual(row["prochaine_echeance"],
                         expected.isoformat())
        self.assertTrue(any("+ intervalle encodé 12 mois" in line
                            for line in
                            row["echeance_detail"]["explain"]))
        # Partiel : consigné, échéance inchangée.
        self.post("entretien_maison", "realisations", {
            "plan_id": plan["id"], "date": iso(-2),
            "result": "partiel", "cost": 20})
        row = self.data("entretien_maison")["entities"]["plans"]["rows"][0]
        self.assertEqual(row["prochaine_echeance"],
                         expected.isoformat())
        self.assertTrue(any("sans décaler" in line for line
                            in row["echeance_detail"]["explain"]))

    def test_saisonnier_et_manuel_et_retard(self):
        month = (TODAY.month % 12) + 1
        plan = self.post("jardin", "plans", {
            "label": "Taille haie fictive", "target": "Haie fictive",
            "category": "taille", "mode": "saisonnier",
            "season_month": str(month), "season_day": 15,
            "estimated_cost": 90})
        row = self.data("jardin")["entities"]["plans"]["rows"][0]
        self.assertEqual(row["prochaine_echeance"],
                         plans._season_date(TODAY.year, month, 15)
                         .isoformat()
                         if month > TODAY.month else
                         plans._season_date(TODAY.year + 1, month, 15)
                         .isoformat()
                         if not (month == TODAY.month) else
                         row["prochaine_echeance"])
        self.assertTrue(any("Saison encodée" in line for line
                            in row["echeance_detail"]["explain"]))
        # En retard : intervalle dépassé.
        late = self.post("appareils", "plans", {
            "label": "Filtres hotte fictifs", "target": "Hotte fictive",
            "category": "electromenager", "mode": "intervalle",
            "interval_value": 6, "interval_unit": "mois",
            "estimated_cost": 35})
        self.post("appareils", "realisations", {
            "plan_id": late["id"], "date": iso(-200),
            "result": "fait", "cost": 35})
        row = self.data("appareils")["entities"]["plans"]["rows"][0]
        self.assertEqual(row["echeance_detail"]["status"], "en_retard")
        self.assertIn("En retard", row["statut_echeance"])
        # Manuel : date de départ seule.
        self.post("jardin", "plans", {
            "label": "Plantation fictive", "target": "Massif fictif",
            "category": "plantation", "mode": "manuel",
            "start_date": iso(20)})
        rows = self.data("jardin")["entities"]["plans"]["rows"]
        manual = next(r for r in rows
                      if r["label"] == "Plantation fictive")
        self.assertEqual(manual["prochaine_echeance"], iso(20))

    def test_saisonnier_realise_avant_l_occurrence(self):
        # Réalisé 3 jours avant l'occurrence : elle est couverte,
        # échéance l'année suivante, pas en retard.
        plan = {"mode": "saisonnier", "season_month": "3",
                "season_day": "10", "start_date": "",
                "active": True, "archived": False}
        history = [{"id": 1, "date": "2026-03-07", "result": "fait",
                    "km": 0}]
        state = plans.plan_state(plan, history, date(2027, 1, 1))
        self.assertEqual(state["due"], "2027-03-10")
        self.assertNotEqual(state["status"], "en_retard")

    def test_kilometres_vehicule(self):
        plan = self.post("entretien_vehicule", "plans", {
            "label": "Révision fictive",
            "target": "Voiture fictive", "category": "revision",
            "mode": "intervalle", "interval_value": 12,
            "interval_unit": "mois", "interval_km": 15000,
            "estimated_cost": 300})
        self.post("entretien_vehicule", "realisations", {
            "plan_id": plan["id"], "date": iso(-100),
            "result": "fait", "cost": 280, "km": 40500})
        row = self.data("entretien_vehicule")["entities"]["plans"]["rows"][0]
        self.assertEqual(row["echeance_detail"]["next_km"], 55500)
        self.assertTrue(any("55500 km" in line for line
                            in row["echeance_detail"]["explain"]))

    def test_plans_incomplets_refuses(self):
        for module, body, fragment in (
                ("jardin", {"label": "X", "target": "Y",
                            "mode": "intervalle"}, "intervalle"),
                ("jardin", {"label": "X", "target": "Y",
                            "mode": "saisonnier"}, "mois"),
                ("jardin", {"label": "X", "target": "Y",
                            "mode": "manuel"}, "date de départ"),
                ("jardin", {"label": "", "target": "Y",
                            "mode": "manuel",
                            "start_date": iso(1)}, "requis")):
            response = self.client.post(
                f"/api/modules/{module}/plans", json=body)
            self.assertEqual(response.status_code, 400, body)
            self.assertIn(fragment, response.get_json()["error"])

    def test_bouton_fait_et_couts(self):
        plan = self.post("jardin", "plans", {
            "label": "Tonte fictive", "target": "Pelouse fictive",
            "category": "tonte", "mode": "intervalle",
            "interval_value": 2, "interval_unit": "semaines",
            "start_date": iso(0), "estimated_cost": 10})
        response = self.client.post(
            f"/api/modules/jardin/plans/{plan['id']}/fait", json={})
        self.assertEqual(response.status_code, 201,
                         response.get_json())
        data = self.data("jardin")
        row = data["entities"]["plans"]["rows"][0]
        self.assertEqual(row["prochaine_echeance"], iso(14))
        history = data["entities"]["realisations"]["rows"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["cost"], 10)
        cards = {c["key"]: c for c in data["summary"]["cards"]}
        self.assertEqual(cards["jardin-plans"]["value"], "1")
        # 10 € × 52/2 = 260 €/an estimés, 10 € réalisés sur 12 mois.
        self.assertEqual(cards["jardin-couts"]["value"], "10,00 €")
        self.assertTrue(any("260,00 €" in line for line
                            in cards["jardin-couts"]["explain"]))

    # ---- pilotage + déduplication Lot 5 -----------------------------------
    def test_familles_pilotage_opt_in(self):
        for module_id in MODULES:
            family = transversal.FAMILIES[module_id]
            self.assertFalse(family["alert_default"])
            self.assertFalse(family["checklist_default"])
            self.assertEqual(family["source"], module_id)
        providers = plugins.deadline_providers(set(MODULES))
        self.assertTrue(set(MODULES) <= set(providers))

    def test_echeances_et_deduplication_lot5(self):
        # Lot 5 Maison : chaudière, prochain entretien dans 25 jours.
        with budget_app.connect_db() as db:
            quotidien.save_item(db, "default", "maison",
                                "equipements", {
                                    "label": "Chaudière fictive",
                                    "category": "chauffage",
                                    "next_maintenance_date": iso(25),
                                    "maintenance_interval_months": 12})
            db.commit()
        # Même objet, même date (départ) : pas de doublon Pilotage.
        self.plan_maison(start_date=iso(25))
        # Autre objet, même date : échéance bien présente.
        self.post("entretien_maison", "plans", {
            "label": "Ramonage fictif", "target": "Cheminée fictive",
            "category": "ramonage", "mode": "intervalle",
            "interval_value": 12, "interval_unit": "mois",
            "start_date": iso(25), "estimated_cost": 85})
        with budget_app.connect_db() as db:
            items = plans.deadlines(db, "default", "entretien_maison",
                                    TODAY,
                                    TODAY + timedelta(days=90))
        titles = [i["title"] for i in items]
        self.assertEqual(len(items), 1, titles)
        self.assertIn("Ramonage", titles[0])
        self.assertEqual(items[0]["family"], "entretien_maison")
        self.assertEqual(items[0]["amount"], 85)
        self.assertEqual(items[0]["direction"], "sortie")
        # Véhicule : même déduplication contre la fiche Lot 5.
        with budget_app.connect_db() as db:
            quotidien.save_item(db, "default", "vehicule",
                                "vehicules", {
                                    "label": "Voiture fictive",
                                    "next_service_date": iso(30)})
            db.commit()
        self.post("entretien_vehicule", "plans", {
            "label": "Révision fictive", "target": "Voiture fictive",
            "category": "revision", "mode": "intervalle",
            "interval_value": 12, "interval_unit": "mois",
            "start_date": iso(30)})
        with budget_app.connect_db() as db:
            items = plans.deadlines(db, "default",
                                    "entretien_vehicule", TODAY,
                                    TODAY + timedelta(days=90))
        self.assertEqual(items, [])

    # ---- isolation ---------------------------------------------------------
    def test_isolation_par_foyer(self):
        plan = self.plan_maison(start_date=iso(10))
        with budget_app.connect_db() as db:
            plans.save_item(db, "autre-foyer", "entretien_maison",
                            "plans", {
                                "label": "Plan secret fictif",
                                "target": "Secret", "mode": "manuel",
                                "start_date": iso(5)})
            db.commit()
            mine = plans.list_items(db, "default",
                                    "entretien_maison", "plans")
            self.assertEqual([p["id"] for p in mine], [plan["id"]])
            other_id = plans.list_items(
                db, "autre-foyer", "entretien_maison", "plans")[0]["id"]
        response = self.client.post(
            "/api/modules/entretien_maison/realisations", json={
                "plan_id": other_id, "date": iso(0)})
        self.assertEqual(response.status_code, 400)

    # ---- Milow ---------------------------------------------------------------
    def test_milow_repond_avec_sources_si_actif(self):
        plan = self.post("jardin", "plans", {
            "label": "Taille haie fictive", "target": "Haie fictive",
            "category": "taille", "mode": "intervalle",
            "interval_value": 12, "interval_unit": "mois",
            "start_date": iso(20), "estimated_cost": 90})
        self.post("appareils", "plans", {
            "label": "Détartrage fictif",
            "target": "Lave-linge fictif",
            "category": "electromenager", "mode": "intervalle",
            "interval_value": 3, "interval_unit": "mois",
            "start_date": iso(15), "estimated_cost": 12})
        with budget_app.connect_db() as db:
            modules = {m: plans.milow_summary(db, "default", m, TODAY)
                       for m in MODULES}
        data = {"members": [], "accounts": [], "transactions": [],
                "loans": [], "pivot_day": 23,
                "current_period": TODAY.strftime("%Y-%m"),
                "modules": modules}
        answer = MilowEngine().answer(
            "Quels sont mes plans d'entretien du jardin ?", data,
            today=TODAY)
        self.assertEqual(answer["intent"], "jardin")
        self.assertIn("Taille haie fictive", answer["text"])
        self.assertIn(iso(20), answer["text"])
        self.assertTrue(answer["sources"])
        answer = MilowEngine().answer(
            "Et le détartrage des appareils ?", data, today=TODAY)
        self.assertEqual(answer["intent"], "appareils")
        self.assertIn("Détartrage fictif", answer["text"])
        answer = MilowEngine().answer(
            "Quels sont mes plans d'entretien ?", data, today=TODAY)
        self.assertIn("Taille haie fictive", answer["text"])
        self.assertIn("Détartrage fictif", answer["text"])
        # Plugins inactifs : Milow le dit, n'invente rien.
        data["modules"] = {}
        for question, intent in (
                ("Quels sont mes plans d'entretien du jardin ?",
                 "jardin"),
                ("Et le détartrage des appareils ?", "appareils"),
                ("Quels sont mes plans d'entretien maison ?",
                 "entretien_maison")):
            answer = MilowEngine().answer(question, data, today=TODAY)
            self.assertEqual(answer["intent"], intent, question)
            self.assertIn("pas", answer["text"])
            self.assertIn("activé", answer["text"])

    # ---- démo ------------------------------------------------------------------
    def test_demo_fictive_lecture_seule(self):
        import demo_data
        with budget_app.connect_db() as db:
            budget_app.init_db()
            demo_data.seed_demo(db, today=TODAY)
            db.commit()
            for module_id in MODULES:
                rows, _history = plans.plans_with_state(
                    db, "demo", module_id, TODAY)
                active = [p for p in rows if p.get("active")]
                self.assertGreaterEqual(len(active), 2, module_id)
                items = plans.deadlines(
                    db, "demo", module_id, TODAY - timedelta(days=60),
                    TODAY + timedelta(days=90), today=TODAY)
                self.assertTrue(items, module_id)
                self.assertTrue(
                    all(i["family"] == module_id for i in items))
            # Chaudière démo : échéance dédupliquée contre Maison.
            items = plans.deadlines(db, "demo", "entretien_maison",
                                    TODAY,
                                    TODAY + timedelta(days=90),
                                    today=TODAY)
            self.assertFalse(any("chaudière" in i["title"].lower()
                                 for i in items), items)
            maison_items = quotidien.deadlines(
                db, "demo", "maison", TODAY,
                TODAY + timedelta(days=90))
            self.assertTrue(any("chaudière" in i["title"].lower()
                                for i in maison_items))
        self.assertGreaterEqual(demo_data.DEMO_SEED_VERSION, 16)


if __name__ == "__main__":
    unittest.main()
