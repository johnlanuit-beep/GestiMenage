"""Contrat des modules internes et module Vacances (issue GitHub n°2)."""

import os
import tempfile
import unittest
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault("GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-modules.sqlite3"))

import app as budget_app
import plugins


class ModuleVacancesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            db.execute("DELETE FROM vacances_depenses")
            db.execute("DELETE FROM vacances_voyages")
            db.execute("DELETE FROM transactions")
            db.execute("DELETE FROM project_links")
            db.execute("DELETE FROM trips")
            db.execute("DELETE FROM household_projects")
            db.execute("DELETE FROM app_settings")

    def _enable(self, enabled=True):
        response = self.client.put(
            "/api/settings", json={"modules_enabled": {"vacances": enabled}}
        )
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def _create_trip(self):
        response = self.client.post("/api/modules/vacances/trips", json={
            "title": "Semaine en Bretagne",
            "destination": "Saint-Malo",
            "start_date": "2027-07-10",
            "end_date": "2027-07-17",
            "participants": "John, Vanessa",
            "budget": 1500,
        })
        self.assertEqual(response.status_code, 201)
        return response.get_json()["trip"]

    def _create_expense(self, label="Hôtel", amount=420):
        response = self.client.post("/api/transactions", json={
            "date": "2027-07-11", "kind": "expense", "label": label,
            "amount": amount,
            "allocations": [{"category": "Voyages", "amount": amount}],
        })
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def test_registre_liste_blanche_et_compatibilite(self):
        self.assertEqual(list(plugins.ALLOWED_MODULES), ["vacances"])
        manifests = plugins.manifests()
        self.assertEqual(manifests[0]["id"], "vacances")
        self.assertEqual(manifests[0]["label"], "Voyages")
        self.assertEqual(manifests[0]["menu"]["label"], "Voyages")
        self.assertEqual(manifests[0]["menu"]["href"], "#module/vacances")
        integration = manifests[0]["integration"]
        self.assertEqual(integration["mode"], "integrated")
        self.assertEqual(integration["route"], "module/vacances")
        self.assertEqual(integration["fragment"], "/api/modules/vacances/view")
        self.assertEqual(integration["script"], "/modules/vacances/static/vacances.js")
        self.assertTrue(manifests[0]["loaded"])
        self.assertTrue(plugins._core_compatible(">=1.6.0,<2.0.0"))
        self.assertFalse(plugins._core_compatible(">=99.0.0"))
        registry = budget_app.app.extensions["gestimenage_modules"]
        self.assertTrue(registry[0]["loaded"])

    def test_module_desactive_par_defaut_puis_activation_par_foyer(self):
        settings = self.client.get("/api/settings").get_json()
        module = settings["modules"][0]
        self.assertEqual(module["id"], "vacances")
        self.assertFalse(module["enabled"])

        blocked = self.client.get("/api/modules/vacances/trips")
        self.assertEqual(blocked.status_code, 403)
        self.assertTrue(blocked.get_json()["module_disabled"])
        legacy = self.client.get("/vacances")
        self.assertEqual(legacy.status_code, 302)
        self.assertTrue(legacy.headers["Location"].endswith("/#module/vacances"))
        self.assertEqual(self.client.get("/api/modules/vacances/view").status_code, 403)

        settings = self._enable(True)
        self.assertTrue(settings["modules"][0]["enabled"])
        self.assertEqual(self.client.get("/api/modules/vacances/trips").status_code, 200)
        fragment = self.client.get("/api/modules/vacances/view")
        self.assertEqual(fragment.status_code, 200)
        html = fragment.get_data(as_text=True)
        self.assertIn('data-module-view="vacances"', html)
        self.assertIn('class="page-heading"', html)
        self.assertNotIn("<html", html)
        self.assertNotIn("<header", html)
        self.assertNotIn("<style", html)
        script = self.client.get("/modules/vacances/static/vacances.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn("GestiModules.register", script.get_data(as_text=True))
        script.close()
        legacy = self.client.get("/vacances/42")
        self.assertEqual(legacy.status_code, 302)
        self.assertTrue(
            legacy.headers["Location"].endswith("/#module/vacances/trip/42")
        )

        unknown = self.client.put(
            "/api/settings", json={"modules_enabled": {"inconnu": True}}
        )
        self.assertEqual(unknown.status_code, 400)

    def test_voyage_rattachement_depenses_et_totaux(self):
        self._enable(True)
        trip = self._create_trip()
        self.assertEqual(trip["budget"], 1500)
        self.assertEqual(trip["spent"], 0)
        self.assertEqual(trip["remaining"], 1500)

        hotel = self._create_expense()
        train = self._create_expense("Train", 180)
        for transaction in (hotel, train):
            linked = self.client.post(
                f"/api/modules/vacances/trips/{trip['id']}/expenses",
                json={"transaction_id": transaction["id"]},
            )
            self.assertEqual(linked.status_code, 201)

        detail = self.client.get(f"/api/modules/vacances/trips/{trip['id']}").get_json()
        self.assertEqual(detail["trip"]["spent"], 600)
        self.assertEqual(detail["trip"]["remaining"], 900)
        self.assertEqual(detail["trip"]["expenses_count"], 2)
        self.assertEqual(len(detail["expenses"]), 2)
        self.assertEqual(detail["candidates"], [])

        duplicate = self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/expenses",
            json={"transaction_id": hotel["id"]},
        )
        self.assertEqual(duplicate.status_code, 409)

        summary = self.client.get("/api/modules/vacances/summary").get_json()
        self.assertTrue(summary["enabled"])
        self.assertEqual(summary["next_trip"]["id"], trip["id"])

        link_id = detail["expenses"][0]["link_id"]
        unlinked = self.client.delete(
            f"/api/modules/vacances/trips/{trip['id']}/expenses/{link_id}"
        )
        self.assertEqual(unlinked.status_code, 200)
        self.assertEqual(unlinked.get_json()["trip"]["spent"], 180)

    def test_isolation_entre_foyers_et_desactivation_sans_perte(self):
        self._enable(True)
        trip = self._create_trip()
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO vacances_voyages(household_id, title, budget) "
                "VALUES('autre-foyer', 'Voyage secret', 999)"
            )
            other_id = db.execute(
                "SELECT id FROM vacances_voyages WHERE household_id='autre-foyer'"
            ).fetchone()["id"]

        trips = self.client.get("/api/modules/vacances/trips").get_json()["trips"]
        self.assertEqual([item["id"] for item in trips], [trip["id"]])
        self.assertEqual(
            self.client.get(f"/api/modules/vacances/trips/{other_id}").status_code, 404
        )

        self._enable(False)
        self.assertEqual(self.client.get("/api/modules/vacances/trips").status_code, 403)
        summary = self.client.get("/api/modules/vacances/summary").get_json()
        self.assertFalse(summary["enabled"])

        self._enable(True)
        trips = self.client.get("/api/modules/vacances/trips").get_json()["trips"]
        self.assertEqual([item["id"] for item in trips], [trip["id"]])

    def _create_history_trip(self, label="Ancien voyage", start="2025-05-01",
                             end="2025-05-08", budget=900, spent=850):
        response = self.client.post("/api/trips", json={
            "label": label, "destination": "Rome", "country": "Italie",
            "trip_type": "City trip", "start_date": start, "end_date": end,
            "budget": budget, "spent": spent, "travelers": 2,
            "status": "Terminé", "notes": "Souvenir",
        })
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def test_refonte_anciennes_donnees_visibles_puis_masquees_sans_perte(self):
        history = self._create_history_trip()
        # Plugin désactivé : fragment fermé, données historiques intactes.
        self.assertEqual(self.client.get("/api/modules/vacances/view").status_code, 403)
        self.assertEqual(len(self.client.get("/api/trips").get_json()), 1)

        self._enable(True)
        payload = self.client.get("/api/modules/vacances/trips").get_json()
        self.assertEqual(len(payload["trips"]), 1)
        trip = payload["trips"][0]
        self.assertEqual(trip["title"], "Ancien voyage")
        self.assertEqual(trip["core_trip_id"], history["id"])
        self.assertEqual(trip["period"], "past")
        self.assertEqual(trip["spent"], 850)
        self.assertEqual(trip["spent_source"], "historique")
        self.assertEqual(trip["history_trip"]["status"], "Terminé")
        self.assertTrue(trip["history_trip"]["project_label"])
        self.assertEqual(payload["summary"]["past"]["count"], 1)

        # Reprise idempotente : relire ne duplique pas.
        again = self.client.get("/api/modules/vacances/trips").get_json()
        self.assertEqual(len(again["trips"]), 1)

        # Désactivation : option masquée, rien n'est perdu.
        self._enable(False)
        self.assertEqual(self.client.get("/api/modules/vacances/view").status_code, 403)
        self.assertEqual(
            self.client.get("/api/modules/vacances/trips").status_code, 403
        )
        self.assertEqual(len(self.client.get("/api/trips").get_json()), 1)
        with budget_app.connect_db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM vacances_voyages").fetchone()[0], 1
            )

        # Réactivation : tout redevient visible, toujours sans doublon.
        self._enable(True)
        trips = self.client.get("/api/modules/vacances/trips").get_json()["trips"]
        self.assertEqual([item["title"] for item in trips], ["Ancien voyage"])

    def test_refonte_periodes_et_creation_unifiee(self):
        from datetime import date, timedelta
        today = date.today()
        self._create_history_trip(
            "Passé", (today - timedelta(days=30)).isoformat(),
            (today - timedelta(days=20)).isoformat(), 500, 450,
        )
        self._enable(True)
        created = self.client.post("/api/modules/vacances/trips", json={
            "title": "Futur voyage", "destination": "Lisbonne",
            "start_date": (today + timedelta(days=60)).isoformat(),
            "end_date": (today + timedelta(days=67)).isoformat(),
            "participants": "John, Vanessa", "budget": 1200,
        })
        self.assertEqual(created.status_code, 201)
        trip = created.get_json()["trip"]
        self.assertEqual(trip["period"], "upcoming")
        # Création unifiée : fiche historique et projet créés par le cœur.
        self.assertIsNotNone(trip["core_trip_id"])
        history = self.client.get("/api/trips").get_json()
        self.assertEqual(
            sorted(item["label"] for item in history),
            ["Futur voyage", "Passé"],
        )
        payload = self.client.get("/api/modules/vacances/trips").get_json()
        self.assertEqual(payload["summary"]["past"]["count"], 1)
        self.assertEqual(payload["summary"]["upcoming"]["count"], 1)
        self.assertEqual(payload["summary"]["all"]["count"], 2)
        self.assertEqual(payload["summary"]["upcoming"]["budget"], 1200)

    def test_shell_integre_sans_page_autonome(self):
        shell = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="view-module"', shell)
        self.assertIn('id="moduleViewHost"', shell)
        self.assertIn('href="#module/vacances"', shell)
        self.assertNotIn('href="/vacances"', shell)
        self.assertNotIn('id="navModuleVacances"', shell)
        root = Path(__file__).resolve().parent.parent
        self.assertFalse(
            (root / "plugins/vacances/templates/vacances/base.html").exists()
        )
        app_js = (root / "static/js/app.js").read_text(encoding="utf-8")
        self.assertIn("window.GestiModules", app_js)
        self.assertIn("showModuleView", app_js)
        self.assertIn("routeFromHash", app_js)
        self.assertNotIn("window.location.href = '/vacances'", app_js)

    def test_mode_demo_consultable_mais_lecture_seule(self):
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            settings = self.client.get("/api/settings").get_json()
            self.assertTrue(settings["modules"][0]["enabled"])
            self.assertEqual(self.client.get("/api/modules/vacances/view").status_code, 200)
            created = self.client.post(
                "/api/modules/vacances/trips", json={"title": "Interdit"}
            )
            self.assertEqual(created.status_code, 403)
            self.assertTrue(created.get_json()["demo_readonly"])
        finally:
            budget_app.app.config.update(DEMO_MODE=False)


if __name__ == "__main__":
    unittest.main()
