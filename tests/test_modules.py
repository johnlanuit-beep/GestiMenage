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
        self.assertEqual(self.client.get("/vacances").status_code, 403)

        settings = self._enable(True)
        self.assertTrue(settings["modules"][0]["enabled"])
        self.assertEqual(self.client.get("/api/modules/vacances/trips").status_code, 200)
        self.assertEqual(self.client.get("/vacances").status_code, 200)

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

    def test_mode_demo_consultable_mais_lecture_seule(self):
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            settings = self.client.get("/api/settings").get_json()
            self.assertTrue(settings["modules"][0]["enabled"])
            self.assertEqual(self.client.get("/vacances").status_code, 200)
            created = self.client.post(
                "/api/modules/vacances/trips", json={"title": "Interdit"}
            )
            self.assertEqual(created.status_code, 403)
            self.assertTrue(created.get_json()["demo_readonly"])
        finally:
            budget_app.app.config.update(DEMO_MODE=False)


if __name__ == "__main__":
    unittest.main()
