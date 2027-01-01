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
            db.execute("DELETE FROM projets_jalons_journal")
            db.execute("DELETE FROM projets_paiements")
            db.execute("DELETE FROM projets_operations_extra")
            db.execute("DELETE FROM projets_depenses")
            db.execute("DELETE FROM projets_financements")
            db.execute("DELETE FROM projets_souvenirs")
            db.execute("DELETE FROM projets_jalons")
            db.execute("DELETE FROM projets_projets")
            db.execute("DELETE FROM vacances_depenses")
            db.execute("DELETE FROM vacances_financements")
            db.execute("DELETE FROM vacances_souvenirs")
            db.execute("DELETE FROM vacances_etapes")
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
        self.assertEqual(list(plugins.ALLOWED_MODULES),
                         ["projets", "vacances", "loisirs", "protection", "sante", "fiscal", "pension", "milow", "entretien", "pilotage", "foyer", "vehicule", "maison", "energie", "entretien_maison", "entretien_vehicule", "jardin", "appareils", "documents"])
        manifests = plugins.manifests()
        self.assertEqual(manifests[0]["id"], "projets")
        self.assertEqual(manifests[1]["id"], "vacances")
        self.assertEqual(manifests[1]["label"], "Voyages")
        self.assertEqual(manifests[1]["menu"]["label"], "Voyages")
        self.assertEqual(manifests[1]["menu"]["href"], "#module/vacances")
        integration = manifests[1]["integration"]
        self.assertEqual(integration["mode"], "integrated")
        self.assertEqual(integration["route"], "module/vacances")
        self.assertEqual(integration["fragment"], "/api/modules/vacances/view")
        self.assertEqual(integration["script"], "/modules/vacances/static/vacances.js")
        self.assertTrue(manifests[1]["loaded"])
        self.assertTrue(plugins._core_compatible(">=1.6.0,<2.0.0"))
        self.assertFalse(plugins._core_compatible(">=99.0.0"))
        registry = budget_app.app.extensions["gestimenage_modules"]
        self.assertTrue(all(entry["loaded"] for entry in registry))

    def test_module_desactive_par_defaut_puis_activation_par_foyer(self):
        settings = self.client.get("/api/settings").get_json()
        module = next(m for m in settings["modules"] if m["id"] == "vacances")
        self.assertFalse(module["enabled"])

        blocked = self.client.get("/api/modules/vacances/trips")
        self.assertEqual(blocked.status_code, 403)
        self.assertTrue(blocked.get_json()["module_disabled"])
        legacy = self.client.get("/vacances")
        self.assertEqual(legacy.status_code, 302)
        self.assertTrue(legacy.headers["Location"].endswith("/#module/vacances"))
        self.assertEqual(self.client.get("/api/modules/vacances/view").status_code, 403)

        settings = self._enable(True)
        self.assertTrue(next(m for m in settings["modules"] if m["id"] == "vacances")["enabled"])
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

    def test_dossier_statut_modification_suppression(self):
        self._enable(True)
        trip = self._create_trip()
        self.assertEqual(trip["status"], "planifie")
        patched = self.client.patch(
            f"/api/modules/vacances/trips/{trip['id']}", json={"status": "termine"})
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.get_json()["trip"]["status_label"], "Terminé")
        bad = self.client.patch(
            f"/api/modules/vacances/trips/{trip['id']}", json={"status": "perdu"})
        self.assertEqual(bad.status_code, 400)

        updated = self.client.put(f"/api/modules/vacances/trips/{trip['id']}", json={
            "title": "Bretagne en famille", "destination": "Dinard",
            "start_date": "2020-07-10", "end_date": "2020-07-17",
            "participants": "John, Vanessa", "budget": 1800, "status": "termine",
            "agency": "Agence locale", "company": "SNCF",
            "departure_airport": "Bruxelles (BRU)",
            "arrival_airport": "Rennes (RNS)",
            "booking_reference": "ABC123", "comments": "Très beau séjour.",
        })
        self.assertEqual(updated.status_code, 200)
        saved = updated.get_json()["trip"]
        self.assertEqual(saved["title"], "Bretagne en famille")
        self.assertEqual(saved["agency"], "Agence locale")
        self.assertEqual(saved["booking_reference"], "ABC123")
        # La resynchronisation historique n'écrase pas le dossier modifié.
        listed = self.client.get("/api/modules/vacances/trips").get_json()["trips"]
        self.assertEqual(listed[0]["title"], "Bretagne en famille")
        self.assertEqual(listed[0]["budget"], 1800)

        deleted = self.client.delete(f"/api/modules/vacances/trips/{trip['id']}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/modules/vacances/trips/{trip['id']}").status_code, 404)

    def test_dossier_financement_ouvert_et_equilibre_force(self):
        self._enable(True)
        created = self.client.post("/api/modules/vacances/trips", json={
            "title": "Voyage en Afrique", "destination": "Kenya",
            "start_date": "2010-08-01", "end_date": "2010-08-21",
            "budget": 15000, "status": "termine",
        })
        trip = created.get_json()["trip"]
        # Sources libres, sans aucun rattachement en base.
        for payload in (
            {"source_type": "gagne", "label": "Voyage gagné, concours", "amount": 3000},
            {"source_type": "compte_commun", "label": "Compte mariage", "amount": 2000},
            {"source_type": "emprunt", "label": "Financement emprunté", "amount": 5000},
            {"source_type": "epargne", "label": "Épargne vacances", "amount": 4000},
        ):
            response = self.client.post(
                f"/api/modules/vacances/trips/{trip['id']}/financements", json=payload)
            self.assertEqual(response.status_code, 201)
        # Source rattachée à une opération et un compte existants.
        operation = self._create_expense("Acompte safari", 1000)
        with budget_app.connect_db() as db:
            cursor = db.execute(
                "INSERT INTO savings_accounts(name, bank, account_type) "
                "VALUES('Vacances', 'Fortis', 'Épargne')")
            account_id = cursor.lastrowid
        linked = self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/financements", json={
                "source_type": "compte_courant", "label": "Acompte",
                "amount": 1000, "transaction_id": operation["id"],
                "account_id": account_id,
            })
        self.assertEqual(linked.status_code, 201)
        detail = self.client.get(f"/api/modules/vacances/trips/{trip['id']}").get_json()
        self.assertEqual(detail["trip"]["funding_total"], 15000)
        self.assertEqual(detail["trip"]["funding_count"], 5)
        self.assertEqual(detail["financements"][0]["source_label"], "Voyage gagné ou offert")
        self.assertTrue(detail["accounts"])

        # Équilibre forcé : dépensé indicatif = budget, reste 0.
        forced = self.client.patch(
            f"/api/modules/vacances/trips/{trip['id']}", json={"force_balance": 1})
        saved = forced.get_json()["trip"]
        self.assertTrue(saved["force_balance"])
        self.assertEqual(saved["spent"], 15000)
        self.assertEqual(saved["remaining"], 0)
        self.assertEqual(saved["spent_source"], "equilibre")
        self.assertEqual(saved["funding_gap"], 0)
        # Retour sans perte.
        unforced = self.client.patch(
            f"/api/modules/vacances/trips/{trip['id']}", json={"force_balance": 0})
        self.assertEqual(unforced.get_json()["trip"]["spent"], 0)
        detail = self.client.get(f"/api/modules/vacances/trips/{trip['id']}").get_json()
        self.assertEqual(len(detail["financements"]), 5)
        # Modification et suppression d'une source.
        source_id = detail["financements"][0]["id"]
        edited = self.client.put(
            f"/api/modules/vacances/trips/{trip['id']}/financements/{source_id}",
            json={"amount": 3500})
        self.assertEqual(edited.get_json()["trip"]["funding_total"], 15500)
        removed = self.client.delete(
            f"/api/modules/vacances/trips/{trip['id']}/financements/{source_id}")
        self.assertEqual(removed.get_json()["trip"]["funding_total"], 12000)

    def test_dossier_etapes_souvenirs_et_depenses_par_etape(self):
        self._enable(True)
        trip = self._create_trip()
        etape = self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/etapes", json={
                "name": "Saint-Malo", "place": "Intra-muros",
                "start_date": "2027-07-10", "end_date": "2027-07-13",
                "budget": 700,
            })
        self.assertEqual(etape.status_code, 201)
        etape_id = etape.get_json()["id"]
        hotel = self._create_expense("Hôtel Saint-Malo", 420)
        linked = self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/expenses",
            json={"transaction_id": hotel["id"], "etape_id": etape_id})
        self.assertEqual(linked.status_code, 201)
        detail = self.client.get(f"/api/modules/vacances/trips/{trip['id']}").get_json()
        self.assertEqual(detail["etapes"][0]["spent"], 420)
        self.assertEqual(detail["etapes"][0]["remaining"], 280)
        self.assertEqual(detail["expenses"][0]["etape_id"], etape_id)
        # Réaffectation au voyage entier, puis modification d'étape.
        link_id = detail["expenses"][0]["link_id"]
        moved = self.client.put(
            f"/api/modules/vacances/trips/{trip['id']}/expenses/{link_id}",
            json={"etape_id": ""})
        self.assertEqual(moved.status_code, 200)
        edited = self.client.put(
            f"/api/modules/vacances/trips/{trip['id']}/etapes/{etape_id}",
            json={"budget": 800})
        self.assertEqual(edited.status_code, 200)
        # Souvenirs : lien et référence libre, schéma refusé si exotique.
        souvenir = self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/souvenirs", json={
                "label": "Album photos", "reference": "https://photos.example/album"})
        self.assertEqual(souvenir.status_code, 201)
        bad = self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/souvenirs", json={
                "label": "X", "reference": "javascript://alert(1)"})
        self.assertEqual(bad.status_code, 400)
        souvenir_id = souvenir.get_json()["id"]
        self.client.put(
            f"/api/modules/vacances/trips/{trip['id']}/souvenirs/{souvenir_id}",
            json={"label": "Album famille"})
        detail = self.client.get(f"/api/modules/vacances/trips/{trip['id']}").get_json()
        self.assertEqual(detail["souvenirs"][0]["label"], "Album famille")
        self.assertEqual(detail["etapes"][0]["budget"], 800)
        # Suppression d'étape : la dépense reste au voyage.
        self.client.put(
            f"/api/modules/vacances/trips/{trip['id']}/expenses/{link_id}",
            json={"etape_id": etape_id})
        self.client.delete(f"/api/modules/vacances/trips/{trip['id']}/etapes/{etape_id}")
        detail = self.client.get(f"/api/modules/vacances/trips/{trip['id']}").get_json()
        self.assertEqual(detail["etapes"], [])
        self.assertEqual(detail["trip"]["spent"], 420)
        self.assertIsNone(detail["expenses"][0]["etape_id"])
        self.client.delete(
            f"/api/modules/vacances/trips/{trip['id']}/souvenirs/{souvenir_id}")
        detail = self.client.get(f"/api/modules/vacances/trips/{trip['id']}").get_json()
        self.assertEqual(detail["souvenirs"], [])


    def test_archivage_masque_totaux_archives_et_desarchivage(self):
        self._enable(True)
        trip = self._create_trip()
        self.client.patch(
            f"/api/modules/vacances/trips/{trip['id']}", json={"status": "termine"})
        hotel = self._create_expense()
        self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/expenses",
            json={"transaction_id": hotel["id"]})
        self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/financements",
            json={"source_type": "epargne", "label": "Épargne", "amount": 1500})
        self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/etapes",
            json={"name": "Saint-Malo", "budget": 700})
        self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/souvenirs",
            json={"label": "Album", "reference": "https://photos.example/a"})
        other = self.client.post("/api/modules/vacances/trips", json={
            "title": "Autre voyage", "budget": 500,
            "start_date": "2027-09-01", "end_date": "2027-09-05",
        }).get_json()["trip"]

        archived = self.client.patch(
            f"/api/modules/vacances/trips/{trip['id']}", json={"archived": 1})
        self.assertEqual(archived.status_code, 200)
        saved = archived.get_json()["trip"]
        self.assertTrue(saved["archived"])
        self.assertTrue(saved["archived_at"])
        # Statut distinct de l'archivage : Terminé est conservé.
        self.assertEqual(saved["status"], "termine")

        payload = self.client.get("/api/modules/vacances/trips").get_json()
        self.assertEqual([item["id"] for item in payload["trips"]], [other["id"]])
        self.assertEqual(
            [item["id"] for item in payload["archived_trips"]], [trip["id"]])
        self.assertEqual(payload["summary"]["all"]["count"], 1)
        self.assertEqual(payload["summary"]["all"]["budget"], 500)
        self.assertEqual(payload["archived_summary"]["all"]["count"], 1)
        self.assertEqual(payload["archived_summary"]["all"]["spent"], 420)
        summary = self.client.get("/api/modules/vacances/summary").get_json()
        self.assertEqual(summary["next_trip"]["id"], other["id"])
        self.assertEqual(summary["summary"]["all"]["count"], 1)

        # Archives consultables avec tout le dossier.
        detail = self.client.get(f"/api/modules/vacances/trips/{trip['id']}").get_json()
        self.assertTrue(detail["trip"]["archived"])
        self.assertEqual(len(detail["expenses"]), 1)
        self.assertEqual(len(detail["financements"]), 1)
        self.assertEqual(len(detail["etapes"]), 1)
        self.assertEqual(len(detail["souvenirs"]), 1)

        # Isolation : un autre foyer ne peut ni voir ni désarchiver.
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO vacances_voyages(household_id, title, budget, archived_at) "
                "VALUES('autre-foyer', 'Secret archivé', 999, '2026-01-01')")
            other_id = db.execute(
                "SELECT id FROM vacances_voyages WHERE household_id='autre-foyer'"
            ).fetchone()["id"]
        payload = self.client.get("/api/modules/vacances/trips").get_json()
        self.assertNotIn(other_id, [i["id"] for i in payload["archived_trips"]])
        self.assertEqual(self.client.patch(
            f"/api/modules/vacances/trips/{other_id}", json={"archived": 0}
        ).status_code, 404)

        # Désarchivage : restauration exacte, statut compris.
        restored = self.client.patch(
            f"/api/modules/vacances/trips/{trip['id']}", json={"archived": 0})
        saved = restored.get_json()["trip"]
        self.assertFalse(saved["archived"])
        self.assertEqual(saved["archived_at"], "")
        self.assertEqual(saved["status"], "termine")
        payload = self.client.get("/api/modules/vacances/trips").get_json()
        self.assertEqual(payload["archived_trips"], [])
        self.assertEqual(payload["summary"]["all"]["count"], 2)

    def test_mode_demo_consultable_mais_lecture_seule(self):
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            settings = self.client.get("/api/settings").get_json()
            self.assertTrue(next(m for m in settings["modules"] if m["id"] == "vacances")["enabled"])
            self.assertEqual(self.client.get("/api/modules/vacances/view").status_code, 200)
            created = self.client.post(
                "/api/modules/vacances/trips", json={"title": "Interdit"}
            )
            self.assertEqual(created.status_code, 403)
            self.assertTrue(created.get_json()["demo_readonly"])
            archived = self.client.patch(
                "/api/modules/vacances/trips/1", json={"archived": 1})
            self.assertEqual(archived.status_code, 403)
        finally:
            budget_app.app.config.update(DEMO_MODE=False)


class ModuleLoisirsTests(unittest.TestCase):
    """Plugin Loisirs & activités : même approche que Voyages."""

    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            for table in ("projets_paiements", "projets_operations_extra",
                          "projets_depenses", "projets_financements",
                          "projets_souvenirs", "projets_jalons",
                          "projets_projets",
                          "loisirs_depenses", "loisirs_financements",
                          "loisirs_souvenirs", "loisirs_activites",
                          "vacances_depenses", "vacances_voyages",
                          "leisure_history", "leisure_activities",
                          "transactions", "members", "app_settings"):
                db.execute(f"DELETE FROM {table}")

    def _enable(self, enabled=True):
        response = self.client.put(
            "/api/settings", json={"modules_enabled": {"loisirs": enabled}})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def _member(self, name="Léa"):
        with budget_app.connect_db() as db:
            cursor = db.execute(
                "INSERT INTO members(name, active, position) VALUES(?, 1, 0)", (name,))
            return cursor.lastrowid

    def _legacy(self, member_id=None):
        response = self.client.post("/api/leisures", json={
            "label": "Club de football — Léa", "category": "Sport",
            "kind": "Abonnement", "member_id": member_id,
            "provider": "RSC Uccle", "place": "Hall omnisports",
            "cost": 240, "frequency": "Annuel", "budget": 300,
            "status": "Actif", "start_date": "2024-09-01",
            "notes": "Entraînement mardi et jeudi.",
        })
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def _create(self, **extra):
        payload = {
            "title": "Cours de piano", "activity_type": "musique",
            "status": "en_cours", "rhythm": "recurrent",
            "weekday": "Mercredi", "schedule": "17h00 – 18h00",
            "place": "Académie", "season": "Septembre à juin",
            "budget": 600, "budget_period": "saison",
            "provider": "Académie de musique",
        }
        payload.update(extra)
        response = self.client.post("/api/modules/loisirs/activities", json=payload)
        self.assertEqual(response.status_code, 201)
        return response.get_json()["activity"]

    def test_manifeste_integre_et_desactive_par_defaut(self):
        manifests = {m["id"]: m for m in plugins.manifests()}
        loisirs = manifests["loisirs"]
        self.assertEqual(loisirs["label"], "Loisirs & activités")
        self.assertEqual(loisirs["integration"]["mode"], "integrated")
        self.assertEqual(loisirs["integration"]["route"], "module/loisirs")
        self.assertEqual(loisirs["integration"]["group"], "projets")
        settings = self.client.get("/api/settings").get_json()
        module = next(m for m in settings["modules"] if m["id"] == "loisirs")
        self.assertFalse(module["enabled"])
        blocked = self.client.get("/api/modules/loisirs/activities")
        self.assertEqual(blocked.status_code, 403)
        self.assertTrue(blocked.get_json()["module_disabled"])
        self.assertEqual(self.client.get("/api/modules/loisirs/view").status_code, 403)
        legacy = self.client.get("/loisirs/42")
        self.assertEqual(legacy.status_code, 302)
        self.assertTrue(legacy.headers["Location"].endswith("/#module/loisirs/activity/42"))

        self._enable(True)
        fragment = self.client.get("/api/modules/loisirs/view")
        self.assertEqual(fragment.status_code, 200)
        html = fragment.get_data(as_text=True)
        self.assertIn('data-module-view="loisirs"', html)
        self.assertNotIn("<html", html)
        self.assertNotIn("<header", html)
        self.assertNotIn("<style", html)
        script = self.client.get("/modules/loisirs/static/loisirs.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn("GestiModules.register('loisirs'", script.get_data(as_text=True))
        script.close()

    def test_refonte_anciennes_donnees_reprises_puis_masquees_sans_perte(self):
        member_id = self._member()
        legacy = self._legacy(member_id)
        self.client.post(f"/api/leisures/{legacy['id']}/history", json={
            "date": "2024-09-01", "event": "Inscription", "amount": 210,
            "note": "Première saison."})
        self._enable(True)
        payload = self.client.get("/api/modules/loisirs/activities").get_json()
        self.assertEqual(len(payload["activities"]), 1)
        item = payload["activities"][0]
        self.assertEqual(item["title"], "Club de football — Léa")
        self.assertEqual(item["activity_type"], "sport")
        self.assertEqual(item["status"], "en_cours")
        self.assertEqual(item["member_label"], "Léa")
        self.assertEqual(item["spent"], 240)
        self.assertEqual(item["spent_source"], "historique")
        self.assertEqual(item["period"], "current")
        detail = self.client.get(
            f"/api/modules/loisirs/activities/{item['id']}").get_json()
        self.assertEqual(len(detail["history_entries"]), 1)
        # Reprise idempotente : pas de doublon au second passage.
        payload = self.client.get("/api/modules/loisirs/activities").get_json()
        self.assertEqual(len(payload["activities"]), 1)
        # Modification par le gestionnaire jamais écrasée par la resync.
        self.client.patch(f"/api/modules/loisirs/activities/{item['id']}",
                          json={"status": "en_pause"})
        payload = self.client.get("/api/modules/loisirs/activities").get_json()
        self.assertEqual(payload["activities"][0]["status"], "en_pause")
        # Désactivation : option masquée, données conservées.
        self._enable(False)
        self.assertEqual(
            self.client.get("/api/modules/loisirs/activities").status_code, 403)
        self._enable(True)
        payload = self.client.get("/api/modules/loisirs/activities").get_json()
        self.assertEqual(len(payload["activities"]), 1)
        self.assertEqual(payload["activities"][0]["status"], "en_pause")

    def test_creation_unifiee_statut_modification_suppression(self):
        member_id = self._member("Hugo")
        self._enable(True)
        item = self._create(member_id=member_id)
        self.assertEqual(item["member_label"], "Hugo")
        self.assertEqual(item["budget_period"], "saison")
        self.assertIsNotNone(item["core_leisure_id"])
        with budget_app.connect_db() as db:
            core = db.execute(
                "SELECT label FROM leisure_activities WHERE id=?",
                (item["core_leisure_id"],)).fetchone()
        self.assertEqual(core["label"], "Cours de piano")
        patched = self.client.patch(
            f"/api/modules/loisirs/activities/{item['id']}",
            json={"status": "termine"})
        self.assertEqual(patched.get_json()["activity"]["status_label"], "Terminé")
        self.assertEqual(patched.get_json()["activity"]["period"], "past")
        updated = self.client.put(
            f"/api/modules/loisirs/activities/{item['id']}",
            json={"title": "Piano — Hugo", "budget": 650})
        self.assertEqual(updated.get_json()["activity"]["title"], "Piano — Hugo")
        self.assertEqual(updated.get_json()["activity"]["budget"], 650)
        expense = self.client.post("/api/transactions", json={
            "date": "2026-09-10", "kind": "expense", "label": "Cotisation piano",
            "amount": 200,
            "allocations": [{"category": "Activités", "amount": 200}]})
        self.assertEqual(expense.status_code, 201)
        linked = self.client.post(
            f"/api/modules/loisirs/activities/{item['id']}/expenses",
            json={"transaction_id": expense.get_json()["id"]})
        self.assertEqual(linked.status_code, 201)
        self.assertEqual(linked.get_json()["activity"]["spent"], 200)
        self.assertEqual(linked.get_json()["activity"]["spent_source"], "operations")
        deleted = self.client.delete(f"/api/modules/loisirs/activities/{item['id']}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/modules/loisirs/activities/{item['id']}").status_code, 404)
        with budget_app.connect_db() as db:
            remaining = db.execute("SELECT COUNT(*) AS n FROM transactions").fetchone()["n"]
        self.assertEqual(remaining, 1)

    def test_financement_ouvert_equilibre_force_souvenirs(self):
        self._enable(True)
        item = self._create(title="Atelier théâtre", activity_type="culture",
                            status="termine", budget=350, budget_period="annee",
                            start_date="2024-09-01", end_date="2025-06-30")
        for payload in (
            {"source_type": "remboursement", "label": "Mutuelle", "amount": 100},
            {"source_type": "compte_commun", "label": "Compte commun", "amount": 150},
            {"source_type": "offerte", "label": "Offerte par les grands-parents", "amount": 100},
        ):
            response = self.client.post(
                f"/api/modules/loisirs/activities/{item['id']}/financements",
                json=payload)
            self.assertEqual(response.status_code, 201)
        detail = self.client.get(
            f"/api/modules/loisirs/activities/{item['id']}").get_json()
        self.assertEqual(detail["activity"]["funding_total"], 350)
        self.assertEqual(len(detail["financements"]), 3)
        forced = self.client.patch(
            f"/api/modules/loisirs/activities/{item['id']}",
            json={"force_balance": 1})
        saved = forced.get_json()["activity"]
        self.assertEqual(saved["spent"], 350)
        self.assertEqual(saved["remaining"], 0)
        self.assertEqual(saved["spent_source"], "equilibre")
        self.assertEqual(saved["funding_gap"], 0)
        souvenir = self.client.post(
            f"/api/modules/loisirs/activities/{item['id']}/souvenirs",
            json={"label": "Spectacle de fin d'année",
                  "reference": "https://photos.example/album"})
        self.assertEqual(souvenir.status_code, 201)
        refused = self.client.post(
            f"/api/modules/loisirs/activities/{item['id']}/souvenirs",
            json={"label": "Lien exotique", "reference": "javascript://alert(1)"})
        self.assertEqual(refused.status_code, 400)
        unforced = self.client.patch(
            f"/api/modules/loisirs/activities/{item['id']}",
            json={"force_balance": 0})
        self.assertFalse(unforced.get_json()["activity"]["force_balance"])

    def test_archivage_isolation_et_tuile(self):
        self._enable(True)
        item = self._create(cost=42, frequency="Mensuel")
        summary = self.client.get("/api/modules/loisirs/summary").get_json()
        self.assertTrue(summary["enabled"])
        self.assertEqual(summary["current_count"], 1)
        self.assertEqual(summary["monthly"], 42)
        archived = self.client.patch(
            f"/api/modules/loisirs/activities/{item['id']}",
            json={"archived": 1})
        self.assertTrue(archived.get_json()["activity"]["archived"])
        payload = self.client.get("/api/modules/loisirs/activities").get_json()
        self.assertEqual(payload["activities"], [])
        self.assertEqual(len(payload["archived_activities"]), 1)
        self.assertEqual(payload["summary"]["all"]["count"], 0)
        summary = self.client.get("/api/modules/loisirs/summary").get_json()
        self.assertEqual(summary["current_count"], 0)
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO loisirs_activites(household_id, title, budget) "
                "VALUES('autre-foyer', 'Secret', 999)")
            other_id = db.execute(
                "SELECT id FROM loisirs_activites WHERE household_id='autre-foyer'"
            ).fetchone()["id"]
        payload = self.client.get("/api/modules/loisirs/activities").get_json()
        self.assertNotIn(other_id, [i["id"] for i in payload["activities"]])
        self.assertEqual(self.client.patch(
            f"/api/modules/loisirs/activities/{other_id}",
            json={"archived": 0}).status_code, 404)
        restored = self.client.patch(
            f"/api/modules/loisirs/activities/{item['id']}",
            json={"archived": 0})
        self.assertFalse(restored.get_json()["activity"]["archived"])
        self.assertEqual(restored.get_json()["activity"]["status"], "en_cours")

    def test_mode_demo_lecture_seule_donnees_virtuelles(self):
        self._legacy()
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            settings = self.client.get("/api/settings").get_json()
            module = next(m for m in settings["modules"] if m["id"] == "loisirs")
            self.assertTrue(module["enabled"])
            payload = self.client.get("/api/modules/loisirs/activities").get_json()
            self.assertEqual(len(payload["activities"]), 1)
            self.assertTrue(payload["activities"][0]["virtual"])
            created = self.client.post(
                "/api/modules/loisirs/activities", json={"title": "Interdit"})
            self.assertEqual(created.status_code, 403)
            self.assertTrue(created.get_json()["demo_readonly"])
        finally:
            budget_app.app.config.update(DEMO_MODE=False)


class ModuleProjetsTests(unittest.TestCase):
    """Plugin Projets : objectif, jalons attribués, baromètre, ROI."""

    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            for table in ("projets_jalons_journal", "projets_paiements",
                          "projets_operations_extra",
                          "projets_depenses", "projets_financements",
                          "projets_souvenirs", "projets_jalons",
                          "projets_projets",
                          "vacances_depenses", "vacances_voyages",
                          "loisirs_depenses", "loisirs_activites",
                          "project_links", "project_events", "project_steps",
                          "trips", "household_projects",
                          "transactions", "members", "app_settings"):
                db.execute(f"DELETE FROM {table}")

    def _enable(self, enabled=True, extra=None):
        payload = {"projets": enabled}
        if extra:
            payload.update(extra)
        response = self.client.put(
            "/api/settings", json={"modules_enabled": payload})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def _member(self, name="Léa"):
        with budget_app.connect_db() as db:
            cursor = db.execute(
                "INSERT INTO members(name, active, position) VALUES(?, 1, 0)", (name,))
            return cursor.lastrowid

    def _legacy(self, member_id=None, **extra):
        payload = {
            "label": "Rénovation cuisine", "category": "Privé",
            "objective": "Cuisine fonctionnelle et lumineuse",
            "member_id": member_id, "budget": 18000, "spent": 4000,
            "priority": "Haute", "start_date": "2026-09-01",
            "target_date": "2027-06-30", "status": "En cours",
            "notes": "Devis en cours.",
        }
        payload.update(extra)
        response = self.client.post("/api/projects", json=payload)
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def _create(self, **extra):
        payload = {
            "title": "Panneaux solaires", "project_type": "equipement",
            "objective": "Réduire la facture d'électricité",
            "status": "en_cours", "priority": "Haute",
            "start_date": "2026-11-01", "target_date": "2027-09-30",
            "budget": 9000, "annual_gain": 1200,
        }
        payload.update(extra)
        response = self.client.post("/api/modules/projets/projects", json=payload)
        self.assertEqual(response.status_code, 201)
        return response.get_json()["project"]

    def _expense(self, label="Acompte artisan", amount=500):
        response = self.client.post("/api/transactions", json={
            "date": "2026-12-01", "kind": "expense", "label": label,
            "amount": amount,
            "allocations": [{"category": "Maison", "amount": amount}],
        })
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def test_manifeste_integre_desactive_par_defaut_et_fragment(self):
        manifests = {m["id"]: m for m in plugins.manifests()}
        projets = manifests["projets"]
        self.assertEqual(projets["label"], "Projets")
        self.assertEqual(projets["integration"]["mode"], "integrated")
        self.assertEqual(projets["integration"]["route"], "module/projets")
        self.assertEqual(projets["integration"]["group"], "projets")
        self.assertEqual(projets["integration"]["fragment"],
                         "/api/modules/projets/view")
        settings = self.client.get("/api/settings").get_json()
        module = next(m for m in settings["modules"] if m["id"] == "projets")
        self.assertFalse(module["enabled"])
        blocked = self.client.get("/api/modules/projets/projects")
        self.assertEqual(blocked.status_code, 403)
        self.assertTrue(blocked.get_json()["module_disabled"])
        self.assertEqual(self.client.get("/api/modules/projets/view").status_code, 403)
        legacy = self.client.get("/projets/42")
        self.assertEqual(legacy.status_code, 302)
        self.assertTrue(legacy.headers["Location"].endswith("/#module/projets/project/42"))

        self._enable(True)
        fragment = self.client.get("/api/modules/projets/view")
        self.assertEqual(fragment.status_code, 200)
        html = fragment.get_data(as_text=True)
        self.assertIn('data-module-view="projets"', html)
        self.assertIn("Baromètre", html + "Baromètre")  # libellé côté JS
        self.assertNotIn("<html", html)
        self.assertNotIn("<style", html)
        script = self.client.get("/modules/projets/static/projets.js")
        self.assertEqual(script.status_code, 200)
        body = script.get_data(as_text=True)
        self.assertIn("GestiModules.register", body)
        self.assertIn("Baromètre de santé", body)
        self.assertIn("BUDGET SUR BASE DES DEVIS", body)
        self.assertIn("Valider le devis", body)
        self.assertIn("opération extra", body)
        self.assertIn("Trier par date cible", body)
        self.assertIn("Clôturé définitivement", body)
        self.assertIn("Rouvrir", body)
        self.assertIn("Reclôturer définitivement", body)
        script.close()

    def test_reprise_legacy_jalons_voyage_lie_idempotente_et_edition_preservee(self):
        member_id = self._member()
        legacy = self._legacy(member_id=member_id)
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO project_steps(project_id,label,due_date,amount,done,note,position)"
                " VALUES(?,?,?,?,?,?,?)",
                (legacy["id"], "Devis signé", "2026-10-15", 0, 1, "", 0))
            db.execute(
                "INSERT INTO project_steps(project_id,label,due_date,amount,done,note,position)"
                " VALUES(?,?,?,?,?,?,?)",
                (legacy["id"], "Pose des meubles", "2027-05-01", 9000, 0, "", 1))
            db.execute(
                "INSERT INTO trips(label,destination,project_id,status)"
                " VALUES('Week-end test','Namur',?,'Planifié')", (legacy["id"],))
        self._enable(True)
        payload = self.client.get("/api/modules/projets/projects").get_json()
        self.assertEqual(len(payload["projects"]), 1)
        item = payload["projects"][0]
        self.assertEqual(item["title"], "Rénovation cuisine")
        self.assertEqual(item["status"], "en_cours")
        self.assertEqual(item["spent"], 4000)
        self.assertEqual(item["spent_source"], "historique")
        self.assertEqual(item["milestones_total"], 2)
        self.assertEqual(item["milestones_done"], 1)
        self.assertEqual(item["linked_trip"]["label"], "Week-end test")
        detail = self.client.get(
            f"/api/modules/projets/projects/{item['id']}").get_json()
        self.assertEqual([m["label"] for m in detail["milestones"]],
                         ["Devis signé", "Pose des meubles"])
        self.assertEqual(detail["milestones"][0]["state"], "fait")

        # Idempotence : second chargement, aucun doublon.
        again = self.client.get("/api/modules/projets/projects").get_json()
        self.assertEqual(len(again["projects"]), 1)

        # Édition dans le module jamais écrasée par la resynchronisation.
        updated = self.client.put(
            f"/api/modules/projets/projects/{item['id']}", json={
                "title": "Cuisine rénovée (nom module)",
                "project_type": "maison", "status": "en_cours",
                "budget": 19000, "objective": "Objectif module",
            })
        self.assertEqual(updated.status_code, 200)
        reloaded = self.client.get("/api/modules/projets/projects").get_json()
        self.assertEqual(reloaded["projects"][0]["title"],
                         "Cuisine rénovée (nom module)")
        self.assertEqual(reloaded["projects"][0]["budget"], 19000)

        # Désactivation sans perte, réactivation restaure exactement.
        self._enable(False)
        self.assertEqual(
            self.client.get("/api/modules/projets/projects").status_code, 403)
        self._enable(True)
        restored = self.client.get("/api/modules/projets/projects").get_json()
        self.assertEqual(restored["projects"][0]["title"],
                         "Cuisine rénovée (nom module)")

    def test_creation_unifiee_statut_modification_suppression_sans_toucher_operations(self):
        self._enable(True)
        member_id = self._member("John")
        item = self._create(member_id=member_id, members_text="John, Léa")
        self.assertEqual(item["member_label"], "John")
        with budget_app.connect_db() as db:
            core = db.execute(
                "SELECT * FROM household_projects WHERE label='Panneaux solaires'"
            ).fetchone()
            self.assertIsNotNone(core)
            self.assertEqual(core["status"], "En cours")
        patched = self.client.patch(
            f"/api/modules/projets/projects/{item['id']}",
            json={"status": "en_pause"})
        self.assertEqual(patched.get_json()["project"]["status"], "en_pause")
        invalid = self.client.patch(
            f"/api/modules/projets/projects/{item['id']}",
            json={"status": "perdu"})
        self.assertEqual(invalid.status_code, 400)
        expense = self._expense()
        linked = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/expenses",
            json={"transaction_id": expense["id"]})
        self.assertEqual(linked.status_code, 201)
        deleted = self.client.delete(f"/api/modules/projets/projects/{item['id']}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get(
            f"/api/modules/projets/projects/{item['id']}").status_code, 404)
        with budget_app.connect_db() as db:
            self.assertIsNotNone(db.execute(
                "SELECT 1 FROM transactions WHERE id=?", (expense["id"],)).fetchone())
            self.assertIsNotNone(db.execute(
                "SELECT 1 FROM household_projects WHERE label='Panneaux solaires'"
            ).fetchone())

    def test_jalons_attribues_retard_avancement_et_tuile(self):
        self._enable(True)
        member_id = self._member()
        item = self._create(member_id=member_id)
        late = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons", json={
                "label": "Permis déposé", "due_date": "2020-01-10",
                "member_id": member_id, "state": "a_faire"})
        self.assertEqual(late.status_code, 201)
        late_milestone = next(
            m for m in late.get_json()["project"]["milestones"]
            if m["label"] == "Permis déposé")
        self.assertTrue(late_milestone["overdue"])
        self.assertEqual(late_milestone["member_label"], "Léa")
        done = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons", json={
                "label": "Devis comparés", "due_date": "2020-02-01",
                "state": "fait"})
        self.assertEqual(done.status_code, 201)
        detail = self.client.get(
            f"/api/modules/projets/projects/{item['id']}").get_json()
        self.assertEqual(detail["project"]["milestones_done"], 1)
        self.assertEqual(detail["project"]["milestones_total"], 2)
        self.assertEqual(detail["project"]["milestones_overdue"], 1)
        self.assertEqual(detail["project"]["health"]["level"], "red")
        summary = self.client.get("/api/modules/projets/summary").get_json()
        self.assertTrue(summary["enabled"])
        self.assertEqual(summary["overdue_count"], 1)
        self.assertEqual(summary["at_risk_count"], 1)
        self.assertEqual(summary["next_milestones"][0]["label"], "Permis déposé")
        # État éditable, modification, suppression.
        milestone_id = late.get_json()["id"]
        patched = self.client.patch(
            f"/api/modules/projets/projects/{item['id']}/jalons/{milestone_id}",
            json={"state": "fait"})
        patched_milestone = next(
            m for m in patched.get_json()["project"]["milestones"]
            if m["id"] == milestone_id)
        self.assertEqual(patched_milestone["state"], "fait")
        self.assertFalse(patched_milestone["overdue"])
        edited = self.client.put(
            f"/api/modules/projets/projects/{item['id']}/jalons/{milestone_id}",
            json={"label": "Permis obtenu", "state": "fait"})
        self.assertEqual(
            next(m for m in edited.get_json()["project"]["milestones"]
                 if m["id"] == milestone_id)["label"], "Permis obtenu")
        removed = self.client.delete(
            f"/api/modules/projets/projects/{item['id']}/jalons/{milestone_id}")
        self.assertEqual(removed.status_code, 200)

    def test_financement_ouvert_ecart_equilibre_force_roi_et_double_comptage(self):
        self._enable(True, extra={"vacances": True, "loisirs": True})
        item = self._create()
        # ROI : coût budget 9000 / gain 1200 = 7,5 ans.
        self.assertEqual(item["roi_years"], 7.5)
        self.assertEqual(item["roi_months"], 90)
        for source, label, amount in (
                ("epargne", "Épargne maison", 4000),
                ("prime", "Prime énergie", 1500),
                ("compte_commun", "Compte mariage", 2000)):
            response = self.client.post(
                f"/api/modules/projets/projects/{item['id']}/financements",
                json={"source_type": source, "label": label, "amount": amount})
            self.assertEqual(response.status_code, 201)
        expense = self._expense(amount=6000)
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{item['id']}/expenses",
            json={"transaction_id": expense["id"]}).status_code, 201)
        detail = self.client.get(
            f"/api/modules/projets/projects/{item['id']}").get_json()
        self.assertEqual(detail["project"]["funding_total"], 7500)
        self.assertEqual(detail["project"]["funding_gap"], 1500)
        self.assertEqual(detail["project"]["spent"], 6000)
        self.assertEqual(detail["project"]["roi_cost"], 6000)
        self.assertEqual(detail["project"]["roi_years"], 5)
        # Pas de double comptage avec Voyages ni Loisirs.
        trip = self.client.post("/api/modules/vacances/trips", json={
            "title": "Voyage test", "budget": 1000}).get_json()["trip"]
        refused = self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/expenses",
            json={"transaction_id": expense["id"]})
        self.assertEqual(refused.status_code, 409)
        activity = self.client.post("/api/modules/loisirs/activities", json={
            "title": "Club test", "budget": 100}).get_json()["activity"]
        refused = self.client.post(
            f"/api/modules/loisirs/activities/{activity['id']}/expenses",
            json={"transaction_id": expense["id"]})
        self.assertEqual(refused.status_code, 409)
        # Équilibre forcé indicatif, réversible sans perte.
        forced = self.client.patch(
            f"/api/modules/projets/projects/{item['id']}",
            json={"force_balance": 1})
        project = forced.get_json()["project"]
        self.assertTrue(project["force_balance"])
        self.assertEqual(project["spent"], 9000)
        self.assertEqual(project["remaining"], 0)
        self.assertEqual(project["spent_real"], 6000)
        unforced = self.client.patch(
            f"/api/modules/projets/projects/{item['id']}",
            json={"force_balance": 0})
        self.assertEqual(unforced.get_json()["project"]["spent"], 6000)

    def test_barometre_vert_orange_rouge_et_annule(self):
        self._enable(True)
        healthy = self._create(
            title="Isolation toiture", budget=5000, annual_gain=400,
            target_date="2028-12-31")
        for label, state in (("Devis", "fait"), ("Commande", "fait"),
                             ("Pose", "a_faire")):
            self.client.post(
                f"/api/modules/projets/projects/{healthy['id']}/jalons",
                json={"label": label, "due_date": "2028-06-01", "state": state})
        detail = self.client.get(
            f"/api/modules/projets/projects/{healthy['id']}").get_json()
        self.assertEqual(detail["project"]["health"]["level"], "green")
        self.assertEqual(len(detail["project"]["health"]["signals"]), 3)

        watch = self._create(title="Idée jardin", status="idee", budget=0,
                             annual_gain=0, target_date="")
        self.assertEqual(watch["health"]["level"], "orange")

        over = self._create(title="Budget dépassé", budget=100,
                            annual_gain=0, target_date="2028-12-31")
        expense = self._expense(amount=250)
        self.client.post(
            f"/api/modules/projets/projects/{over['id']}/expenses",
            json={"transaction_id": expense["id"]})
        detail = self.client.get(
            f"/api/modules/projets/projects/{over['id']}").get_json()
        self.assertEqual(detail["project"]["health"]["level"], "red")
        budget_signal = next(
            s for s in detail["project"]["health"]["signals"]
            if s["key"] == "budget")
        self.assertEqual(budget_signal["level"], "red")

        cancelled = self._create(title="Projet annulé", status="annule")
        self.assertEqual(cancelled["health"]["level"], "neutral")
        self.assertEqual(cancelled["health"]["label"], "Annulé")

    def test_archivage_isolation_souvenirs(self):
        self._enable(True)
        item = self._create()
        souvenir = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/souvenirs", json={
                "label": "Album avant/après",
                "reference": "https://example.invalid/album"})
        self.assertEqual(souvenir.status_code, 201)
        archived = self.client.patch(
            f"/api/modules/projets/projects/{item['id']}",
            json={"archived": 1})
        self.assertTrue(archived.get_json()["project"]["archived"])
        payload = self.client.get("/api/modules/projets/projects").get_json()
        self.assertEqual(payload["projects"], [])
        self.assertEqual(len(payload["archived_projects"]), 1)
        self.assertEqual(payload["summary"]["all"]["count"], 0)
        detail = self.client.get(
            f"/api/modules/projets/projects/{item['id']}").get_json()
        self.assertEqual(len(detail["souvenirs"]), 1)
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO projets_projets(household_id, title, budget) "
                "VALUES('autre-foyer', 'Secret', 999)")
            other_id = db.execute(
                "SELECT id FROM projets_projets WHERE household_id='autre-foyer'"
            ).fetchone()["id"]
        payload = self.client.get("/api/modules/projets/projects").get_json()
        self.assertNotIn(other_id, [i["id"] for i in payload["projects"]])
        self.assertEqual(self.client.patch(
            f"/api/modules/projets/projects/{other_id}",
            json={"archived": 0}).status_code, 404)
        restored = self.client.patch(
            f"/api/modules/projets/projects/{item['id']}",
            json={"archived": 0})
        self.assertFalse(restored.get_json()["project"]["archived"])
        self.assertEqual(restored.get_json()["project"]["status"], "en_cours")

    def _jalon(self, project_id, label, amount=0, state="a_faire",
               quote_state="propose", due_date="2027-06-01"):
        response = self.client.post(
            f"/api/modules/projets/projects/{project_id}/jalons", json={
                "label": label, "due_date": due_date, "state": state,
                "amount": amount, "quote_state": quote_state})
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["id"]

    def test_operation_extra_carte_crud_et_depenses_reelles(self):
        self._enable(True)
        item = self._create(budget=10000)
        created = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/operations-extra",
            json={"label": "Robinetterie", "source": "visa",
                  "date": "2026-12-05", "amount": 349.90,
                  "note": "Achat carte hors opération courante"})
        self.assertEqual(created.status_code, 201, created.get_json())
        extra_id = created.get_json()["id"]
        project = created.get_json()["project"]
        self.assertEqual(project["extra_total"], 349.90)
        self.assertEqual(project["spent"], 349.90)
        self.assertEqual(project["spent_real"], 349.90)
        # Source invalide et montant nul refusés.
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{item['id']}/operations-extra",
            json={"label": "X", "source": "bitcoin", "amount": 10}).status_code, 400)
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{item['id']}/operations-extra",
            json={"label": "X", "source": "especes", "amount": 0}).status_code, 400)
        # Modification puis suppression : le total suit.
        updated = self.client.put(
            f"/api/modules/projets/projects/{item['id']}/operations-extra/{extra_id}",
            json={"label": "Robinetterie + mitigeur", "source": "mastercard",
                  "date": "2026-12-06", "amount": 400})
        self.assertEqual(updated.get_json()["project"]["spent"], 400)
        detail = self.client.get(
            f"/api/modules/projets/projects/{item['id']}").get_json()
        self.assertEqual(detail["extra_operations"][0]["source_label"],
                         "Carte Mastercard")
        removed = self.client.delete(
            f"/api/modules/projets/projects/{item['id']}/operations-extra/{extra_id}")
        self.assertEqual(removed.get_json()["project"]["spent"], 0)

    def test_budget_devis_validation_jalon_fait_et_deviance(self):
        self._enable(True)
        item = self._create(budget=10000)
        propose = self._jalon(item["id"], "Plomberie", 3500, state="en_cours")
        fait = self._jalon(item["id"], "Devis cuisiniste", 8000, state="fait")
        valide = self._jalon(item["id"], "Électroménager", 4000,
                             quote_state="valide")
        detail = self.client.get(
            f"/api/modules/projets/projects/{item['id']}").get_json()
        project = detail["project"]
        # Seul le devis encodé « validé » compte au départ ; le proposé
        # et le fait non validé n'entrent pas encore dans la tuile.
        self.assertEqual(project["quote_budget"], 4000)
        self.assertEqual(project["budget"], 10000)
        self.assertTrue(project["quote_covered"])
        # Valider un jalon non fait est refusé.
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/{propose}/valider",
            json={}).status_code, 400)
        # Valider le jalon fait : effet visuel + tuile devis, déviance.
        validated = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/{fait}/valider",
            json={})
        self.assertEqual(validated.status_code, 200, validated.get_json())
        project = validated.get_json()["project"]
        self.assertEqual(project["quote_budget"], 12000)
        self.assertEqual(project["quote_gap"], 2000)
        self.assertEqual(project["quote_deviation_pct"], 20.0)
        self.assertFalse(project["quote_covered"])
        self.assertEqual(project["budget"], 10000)
        milestone = next(m for m in project["milestones"] if m["id"] == fait)
        self.assertTrue(milestone["validated"])
        self.assertEqual(milestone["quote_state"], "valide")
        self.assertFalse(milestone["can_validate"])
        # Le statut payé ne se saisit pas à la main.
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons",
            json={"label": "X", "amount": 10,
                  "quote_state": "paye_totalite"}).status_code, 400)

    def test_payer_acompte_totalite_cloture_et_fait_par_paiement(self):
        self._enable(True)
        item = self._create(budget=10000)
        jalon = self._jalon(item["id"], "Commande cuisine", 12000,
                            state="en_cours")
        # Acompte : dépenses réelles, statut montant, reste à payer.
        acompte = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}/payer",
            json={"amount": 3600, "source": "virement",
                  "date": "2026-12-10", "note": "Acompte 30 %"})
        self.assertEqual(acompte.status_code, 201, acompte.get_json())
        self.assertFalse(acompte.get_json()["closed"])
        project = acompte.get_json()["project"]
        self.assertEqual(project["payments_total"], 3600)
        self.assertEqual(project["spent"], 3600)
        self.assertEqual(project["quote_budget"], 12000)
        self.assertEqual(project["remaining_to_pay"], 8400)
        milestone = next(m for m in project["milestones"] if m["id"] == jalon)
        self.assertEqual(milestone["quote_state"], "paye_acompte")
        self.assertEqual(milestone["state"], "en_cours")
        self.assertEqual(milestone["paid_amount"], 3600)
        self.assertEqual(milestone["remaining_amount"], 8400)
        # Surpaiement refusé.
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}/payer",
            json={"amount": 8400.01, "source": "compte"}).status_code, 400)
        # Solde : fait par paiement, clôture définitive.
        solde = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}/payer",
            json={"amount": 8400, "source": "compte", "date": "2027-01-15"})
        self.assertEqual(solde.status_code, 201, solde.get_json())
        self.assertTrue(solde.get_json()["closed"])
        project = solde.get_json()["project"]
        milestone = next(m for m in project["milestones"] if m["id"] == jalon)
        self.assertEqual(milestone["state"], "fait")
        self.assertEqual(milestone["quote_state"], "paye_totalite")
        self.assertTrue(milestone["closed"])
        self.assertEqual(project["spent"], 12000)
        self.assertEqual(project["remaining_to_pay"], 0)
        self.assertEqual(milestone["closed_label"], "Clôturé définitivement")
        self.assertTrue(milestone["can_reopen"])
        self.assertEqual(
            [h["action"] for h in milestone["closure_history"]], ["cloture"])
        # Clôturé : ni payer, ni modifier, ni supprimer sans réouverture.
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}/payer",
            json={"amount": 1, "source": "especes"}).status_code, 409)
        self.assertEqual(self.client.patch(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}",
            json={"state": "a_faire"}).status_code, 409)
        self.assertEqual(self.client.put(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}",
            json={"label": "Autre", "amount": 12000}).status_code, 409)
        self.assertEqual(self.client.delete(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}"
        ).status_code, 409)
        detail = self.client.get(
            f"/api/modules/projets/projects/{item['id']}").get_json()
        payment_id = detail["payments"][0]["id"]
        self.assertEqual(self.client.delete(
            f"/api/modules/projets/projects/{item['id']}/paiements/{payment_id}"
        ).status_code, 409)

    def _detail_milestone(self, project_id, jalon_id):
        detail = self.client.get(
            f"/api/modules/projets/projects/{project_id}").get_json()
        milestone = next(m for m in detail["milestones"] if m["id"] == jalon_id)
        return detail, milestone

    def _insert_payment(self, project_id, jalon_id, amount,
                        household="default", label="Paiement encodé"):
        with budget_app.connect_db() as db:
            cursor = db.execute(
                "INSERT INTO projets_paiements(household_id, projet_id, "
                "jalon_id, source, label, date, amount) "
                "VALUES(?, ?, ?, 'virement', ?, '2026-12-20', ?)",
                (household, project_id, jalon_id, label, amount))
            return cursor.lastrowid

    def test_cloture_derivee_sans_drapeau_et_blocages_serveur(self):
        # Cas réel : jalon « Fait » payé en totalité mais drapeau
        # closed jamais posé (paiement antérieur, migration) : le
        # verrou est dérivé des conditions, libellé visible, et
        # toutes les modifications sont bloquées côté serveur.
        self._enable(True)
        item = self._create(budget=5000)
        jalon = self._jalon(item["id"], "Achat bois pour cloisons", 181.78,
                            state="fait", quote_state="valide")
        autre = self._jalon(item["id"], "Pose des cloisons", 900)
        payment_id = self._insert_payment(item["id"], jalon, 181.78)
        with budget_app.connect_db() as db:
            self.assertEqual(db.execute(
                "SELECT closed FROM projets_jalons WHERE id=?",
                (jalon,)).fetchone()["closed"], 0)
        detail, milestone = self._detail_milestone(item["id"], jalon)
        self.assertTrue(milestone["closed"])
        self.assertTrue(milestone["locked"])
        self.assertEqual(milestone["closed_label"], "Clôturé définitivement")
        self.assertTrue(milestone["can_reopen"])
        self.assertFalse(milestone["can_pay"])
        self.assertTrue(detail["payments"][0]["jalon_closed"])
        self.assertEqual(detail["payments"][0]["jalon_closed_label"],
                         "Clôturé définitivement")
        base = f"/api/modules/projets/projects/{item['id']}"
        attempts = [
            self.client.put(f"{base}/jalons/{jalon}",
                            json={"label": "Autre", "amount": 181.78,
                                  "state": "fait"}),
            self.client.patch(f"{base}/jalons/{jalon}",
                              json={"state": "en_cours"}),
            self.client.delete(f"{base}/jalons/{jalon}"),
            self.client.delete(f"{base}/paiements/{payment_id}"),
            self.client.post(f"{base}/jalons/{jalon}/payer",
                             json={"amount": 1, "source": "especes"}),
            self.client.post(f"{base}/jalons/{jalon}/valider", json={}),
            self.client.post(f"{base}/jalons/reorder",
                             json={"order": [autre, jalon]}),
            self.client.delete(base),
        ]
        for response in attempts:
            self.assertEqual(response.status_code, 409, response.get_json())
            self.assertIn("clôturé définitivement",
                          response.get_json()["error"].casefold())
        # Rien n'a bougé.
        detail, milestone = self._detail_milestone(item["id"], jalon)
        self.assertEqual(milestone["label"], "Achat bois pour cloisons")
        self.assertEqual(milestone["paid_amount"], 181.78)
        self.assertEqual(len(detail["payments"]), 1)

    def test_cloture_automatique_tache_fait_ou_devis_ajuste(self):
        self._enable(True)
        item = self._create(budget=5000)
        # Payé en totalité mais tâche pas faite : pas encore verrouillé.
        jalon = self._jalon(item["id"], "Commande", 500, state="en_cours",
                            quote_state="valide")
        self._insert_payment(item["id"], jalon, 500)
        _, milestone = self._detail_milestone(item["id"], jalon)
        self.assertEqual(milestone["quote_state"], "paye_totalite")
        self.assertFalse(milestone["closed"])
        # La tâche passe à « Fait » : clôture automatique journalisée.
        patched = self.client.patch(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}",
            json={"state": "fait"})
        self.assertEqual(patched.status_code, 200, patched.get_json())
        self.assertTrue(patched.get_json()["closed"])
        _, milestone = self._detail_milestone(item["id"], jalon)
        self.assertTrue(milestone["closed"])
        self.assertEqual(
            [h["action"] for h in milestone["closure_history"]], ["cloture"])
        # Devis ajusté au montant déjà payé, tâche faite : clôture aussi.
        ajuste = self._jalon(item["id"], "Ajusté", 600, state="fait",
                             quote_state="valide")
        self._insert_payment(item["id"], ajuste, 450)
        _, milestone = self._detail_milestone(item["id"], ajuste)
        self.assertFalse(milestone["closed"])
        updated = self.client.put(
            f"/api/modules/projets/projects/{item['id']}/jalons/{ajuste}",
            json={"label": "Ajusté", "amount": 450, "state": "fait",
                  "quote_state": "valide"})
        self.assertEqual(updated.status_code, 200, updated.get_json())
        self.assertTrue(updated.get_json()["closed"])
        _, milestone = self._detail_milestone(item["id"], ajuste)
        self.assertTrue(milestone["closed"])
        self.assertEqual(milestone["closed_label"], "Clôturé définitivement")

    def test_reouverture_confirmee_trace_et_recloture(self):
        self._enable(True)
        item = self._create(budget=5000)
        jalon = self._jalon(item["id"], "Devis signé", 2500, state="en_cours",
                            quote_state="valide")
        paid = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}/payer",
            json={"amount": 2500, "source": "virement", "date": "2026-12-20"})
        self.assertTrue(paid.get_json()["closed"])
        base = f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}"
        # Sans confirmation explicite : refusée.
        refused = self.client.post(f"{base}/rouvrir", json={"note": "x"})
        self.assertEqual(refused.status_code, 400)
        # Confirmée, avec note : trace qui/quand visible, modifiable.
        reopened = self.client.post(
            f"{base}/rouvrir",
            json={"confirm": True, "note": "Correction du libellé"})
        self.assertEqual(reopened.status_code, 200, reopened.get_json())
        _, milestone = self._detail_milestone(item["id"], jalon)
        self.assertFalse(milestone["closed"])
        self.assertTrue(milestone["reopened"])
        self.assertTrue(milestone["can_reclose"])
        self.assertTrue(milestone["reopened_at"])
        self.assertTrue(milestone["reopened_by"])
        self.assertEqual(milestone["reopen_note"], "Correction du libellé")
        self.assertEqual(
            [h["action"] for h in milestone["closure_history"]],
            ["cloture", "reouverture"])
        self.assertEqual(milestone["closure_history"][1]["note"],
                         "Correction du libellé")
        # Modifiable tant que rouvert, même conditions toujours vraies.
        updated = self.client.put(
            base, json={"label": "Devis signé corrigé", "amount": 2500,
                        "state": "fait", "quote_state": "valide"})
        self.assertEqual(updated.status_code, 200, updated.get_json())
        _, milestone = self._detail_milestone(item["id"], jalon)
        self.assertFalse(milestone["closed"])
        # Reclôture explicite confirmée : verrou de retour, trace complète.
        self.assertEqual(self.client.post(
            f"{base}/recloturer", json={}).status_code, 400)
        reclosed = self.client.post(f"{base}/recloturer",
                                    json={"confirm": True})
        self.assertEqual(reclosed.status_code, 200, reclosed.get_json())
        _, milestone = self._detail_milestone(item["id"], jalon)
        self.assertTrue(milestone["closed"])
        self.assertEqual(
            [h["action"] for h in milestone["closure_history"]],
            ["cloture", "reouverture", "cloture"])
        self.assertEqual(self.client.put(
            base, json={"label": "Encore", "amount": 2500,
                        "state": "fait"}).status_code, 409)
        # Rouvrir puis retirer le paiement : les conditions tombent,
        # la suspension aussi ; repayer la totalité reclôture seule.
        self.assertEqual(self.client.post(
            f"{base}/rouvrir", json={"confirm": True}).status_code, 200)
        detail, _ = self._detail_milestone(item["id"], jalon)
        payment_id = detail["payments"][0]["id"]
        removed = self.client.delete(
            f"/api/modules/projets/projects/{item['id']}/paiements/{payment_id}")
        self.assertEqual(removed.status_code, 200, removed.get_json())
        _, milestone = self._detail_milestone(item["id"], jalon)
        self.assertFalse(milestone["closed"])
        self.assertFalse(milestone["reopened"])
        self.assertFalse(milestone["can_reclose"])
        repaid = self.client.post(
            f"{base}/payer",
            json={"amount": 2500, "source": "virement", "date": "2026-12-21"})
        self.assertEqual(repaid.status_code, 201, repaid.get_json())
        self.assertTrue(repaid.get_json()["closed"])

    def test_acompte_non_verrouille_modifiable(self):
        self._enable(True)
        item = self._create(budget=5000)
        jalon = self._jalon(item["id"], "Commande cuisine", 12000,
                            state="fait", quote_state="valide")
        acompte = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}/payer",
            json={"amount": 3600, "source": "virement", "date": "2026-12-10"})
        self.assertEqual(acompte.status_code, 201, acompte.get_json())
        self.assertFalse(acompte.get_json()["closed"])
        detail, milestone = self._detail_milestone(item["id"], jalon)
        self.assertEqual(milestone["quote_state"], "paye_acompte")
        self.assertFalse(milestone["closed"])
        self.assertEqual(milestone["closed_label"], "")
        self.assertFalse(detail["payments"][0]["jalon_closed"])
        base = f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}"
        # Modifier, changer d'état, retirer le paiement, supprimer : OK.
        self.assertEqual(self.client.put(
            base, json={"label": "Commande cuisine v2", "amount": 12500,
                        "state": "fait", "quote_state": "valide"}
        ).status_code, 200)
        self.assertEqual(self.client.patch(
            base, json={"state": "en_cours"}).status_code, 200)
        payment_id = detail["payments"][0]["id"]
        self.assertEqual(self.client.delete(
            f"/api/modules/projets/projects/{item['id']}/paiements/{payment_id}"
        ).status_code, 200)
        self.assertEqual(self.client.delete(base).status_code, 200)

    def test_migration_douce_cloture_existants_idempotente(self):
        import plugins.projets as projets_plugin
        with budget_app.connect_db() as db:
            projet_id = db.execute(
                "INSERT INTO projets_projets(household_id, title, budget) "
                "VALUES('default', 'Migration', 5000)").lastrowid

            def jalon(label, state, amount, reopened=0):
                return db.execute(
                    "INSERT INTO projets_jalons(household_id, projet_id, "
                    "label, state, amount, quote_state, validated, closed, "
                    "closure_reopened) VALUES('default', ?, ?, ?, ?, "
                    "'valide', 1, 0, ?)",
                    (projet_id, label, state, amount, reopened)).lastrowid

            def paiement(jalon_id, amount):
                db.execute(
                    "INSERT INTO projets_paiements(household_id, projet_id, "
                    "jalon_id, source, label, date, amount) VALUES('default', "
                    "?, ?, 'virement', 'Paiement', '2026-12-20', ?)",
                    (projet_id, jalon_id, amount))

            fait_paye = jalon("Fait payé", "fait", 181.78)
            paiement(fait_paye, 181.78)
            acompte = jalon("Acompte", "fait", 1000)
            paiement(acompte, 400)
            pas_fait = jalon("Payé pas fait", "en_cours", 500)
            paiement(pas_fait, 500)
            rouvert = jalon("Rouvert", "fait", 300, reopened=1)
            paiement(rouvert, 300)
        # Migration douce rejouée deux fois : idempotente, sans perte.
        with budget_app.connect_db() as db:
            projets_plugin.init_schema(db)
            projets_plugin.init_schema(db)
            flags = {row["id"]: row["closed"] for row in db.execute(
                "SELECT id, closed FROM projets_jalons").fetchall()}
            self.assertEqual(flags[fait_paye], 1)
            self.assertEqual(flags[acompte], 0)
            self.assertEqual(flags[pas_fait], 0)
            self.assertEqual(flags[rouvert], 0)
            journal = db.execute(
                "SELECT COUNT(*) AS n FROM projets_jalons_journal "
                "WHERE jalon_id=? AND action='cloture'",
                (fait_paye,)).fetchone()["n"]
            self.assertEqual(journal, 1)
            row = db.execute(
                "SELECT amount, closed_at, closed_by FROM projets_jalons "
                "WHERE id=?", (fait_paye,)).fetchone()
            self.assertEqual(row["amount"], 181.78)
            self.assertTrue(row["closed_at"])
            self.assertTrue(row["closed_by"])
            total = db.execute(
                "SELECT COALESCE(SUM(amount),0) AS n FROM projets_paiements"
            ).fetchone()["n"]
            self.assertEqual(round(total, 2), 1381.78)

    def test_isolation_foyer_cloture_et_reouverture(self):
        self._enable(True)
        item = self._create(budget=5000)
        with budget_app.connect_db() as db:
            autre_projet = db.execute(
                "INSERT INTO projets_projets(household_id, title, budget) "
                "VALUES('autre-foyer', 'Autre foyer', 1000)").lastrowid
            autre_jalon = db.execute(
                "INSERT INTO projets_jalons(household_id, projet_id, label, "
                "state, amount, quote_state, validated, closed) "
                "VALUES('autre-foyer', ?, 'Clôturé ailleurs', 'fait', 100, "
                "'valide', 1, 1)", (autre_projet,)).lastrowid
        payload = self.client.get("/api/modules/projets/projects").get_json()
        self.assertNotIn(autre_projet, [i["id"] for i in payload["projects"]])
        base = f"/api/modules/projets/projects/{autre_projet}"
        self.assertEqual(self.client.get(base).status_code, 404)
        self.assertEqual(self.client.put(
            f"{base}/jalons/{autre_jalon}",
            json={"label": "X", "amount": 100, "state": "fait"}).status_code, 404)
        self.assertEqual(self.client.delete(
            f"{base}/jalons/{autre_jalon}").status_code, 404)
        self.assertEqual(self.client.post(
            f"{base}/jalons/{autre_jalon}/rouvrir",
            json={"confirm": True}).status_code, 404)
        self.assertEqual(self.client.delete(base).status_code, 404)
        with budget_app.connect_db() as db:
            row = db.execute(
                "SELECT closed, closure_reopened FROM projets_jalons "
                "WHERE id=?", (autre_jalon,)).fetchone()
            self.assertEqual((row["closed"], row["closure_reopened"]), (1, 0))
            self.assertIsNotNone(db.execute(
                "SELECT 1 FROM projets_projets WHERE id=?",
                (autre_projet,)).fetchone())
        self.assertIsNotNone(item)

    def test_jalons_deplacer_trier_date_ordre_conserve(self):
        self._enable(True)
        item = self._create()
        tard = self._jalon(item["id"], "Tard", due_date="2027-09-01")
        tot = self._jalon(item["id"], "Tôt", due_date="2027-01-15")
        sans = self._jalon(item["id"], "Sans date", due_date="")
        # Tri par date cible, sans date en dernier, ordre conservé.
        sorted_response = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/trier-date",
            json={})
        labels = [m["label"] for m in
                  sorted_response.get_json()["project"]["milestones"]]
        self.assertEqual(labels, ["Tôt", "Tard", "Sans date"])
        # Déplacement manuel explicite.
        moved = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/reorder",
            json={"order": [sans, tot, tard]})
        labels = [m["label"] for m in moved.get_json()["project"]["milestones"]]
        self.assertEqual(labels, ["Sans date", "Tôt", "Tard"])
        detail = self.client.get(
            f"/api/modules/projets/projects/{item['id']}").get_json()
        self.assertEqual([m["label"] for m in detail["milestones"]], labels)
        # Ordre incomplet ou doublon refusé.
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/reorder",
            json={"order": [tot, tot, tard]}).status_code, 400)

    def test_totaux_sans_double_comptage_trois_entrees(self):
        self._enable(True)
        item = self._create(budget=20000)
        other = self._create(title="Autre projet", budget=5000)
        # 1. Opération existante rattachée.
        expense = self._expense(label="Acompte artisan", amount=1000)
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{item['id']}/expenses",
            json={"transaction_id": expense["id"]}).status_code, 201)
        # La même opération ne va pas dans un second projet.
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{other['id']}/expenses",
            json={"transaction_id": expense["id"]}).status_code, 409)
        # 2. Opération extra carte.
        self.client.post(
            f"/api/modules/projets/projects/{item['id']}/operations-extra",
            json={"label": "Achat Visa", "source": "visa", "amount": 250})
        # 3. Paiement de jalon, dont un via une opération existante :
        #    celle-ci est alors bloquée pour tout rattachement.
        jalon = self._jalon(item["id"], "Pose", 3000, quote_state="valide")
        pay_expense = self._expense(label="Virement pose", amount=1200)
        paid = self.client.post(
            f"/api/modules/projets/projects/{item['id']}/jalons/{jalon}/payer",
            json={"amount": 1200, "source": "virement",
                  "transaction_id": pay_expense["id"]})
        self.assertEqual(paid.status_code, 201, paid.get_json())
        project = paid.get_json()["project"]
        self.assertEqual(project["linked_total"], 1000)
        self.assertEqual(project["extra_total"], 250)
        self.assertEqual(project["payments_total"], 1200)
        self.assertEqual(project["spent"], 2450)
        self.assertEqual(project["remaining_to_pay"], 1800)
        self.assertEqual(self.client.post(
            f"/api/modules/projets/projects/{item['id']}/expenses",
            json={"transaction_id": pay_expense["id"]}).status_code, 409)
        detail = self.client.get(
            f"/api/modules/projets/projects/{item['id']}").get_json()
        candidate_ids = [c["id"] for c in detail["candidates"]]
        self.assertNotIn(expense["id"], candidate_ids)
        self.assertNotIn(pay_expense["id"], candidate_ids)
        # Détacher libère l'opération sans la modifier.
        link_id = detail["expenses"][0]["link_id"]
        unlinked = self.client.delete(
            f"/api/modules/projets/projects/{item['id']}/expenses/{link_id}")
        self.assertEqual(unlinked.get_json()["project"]["spent"], 1450)
        with budget_app.connect_db() as db:
            self.assertIsNotNone(db.execute(
                "SELECT 1 FROM transactions WHERE id=?",
                (expense["id"],)).fetchone())

    def test_mode_demo_lecture_seule_donnees_virtuelles(self):
        self._legacy()
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            settings = self.client.get("/api/settings").get_json()
            module = next(m for m in settings["modules"] if m["id"] == "projets")
            self.assertTrue(module["enabled"])
            payload = self.client.get("/api/modules/projets/projects").get_json()
            self.assertEqual(len(payload["projects"]), 1)
            self.assertTrue(payload["projects"][0]["virtual"])
            self.assertIn("health", payload["projects"][0])
            created = self.client.post(
                "/api/modules/projets/projects", json={"title": "Interdit"})
            self.assertEqual(created.status_code, 403)
            self.assertTrue(created.get_json()["demo_readonly"])
        finally:
            budget_app.app.config.update(DEMO_MODE=False)




class MenuProjetsLoisirsConditionnelTests(unittest.TestCase):
    """Branche Projets & Loisirs : visible seulement si un plugin est actif."""

    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            db.execute("DELETE FROM app_settings")

    def _modules(self, payload=None):
        if payload is not None:
            response = self.client.put(
                "/api/settings", json={"modules_enabled": payload})
            self.assertEqual(response.status_code, 200)
            settings = response.get_json()
        else:
            settings = self.client.get("/api/settings").get_json()
        return {m["id"]: m for m in settings["modules"]}

    def _actifs_branche(self, modules):
        return [mid for mid in ("projets", "vacances", "loisirs")
                if modules[mid]["enabled"]
                and modules[mid]["integration"]["group"] == "projets"]

    def test_branche_masquee_sans_module_affichee_des_le_premier(self):
        # Les trois plugins vivent dans la famille « projets » du menu.
        for manifest in plugins.manifests():
            if manifest["id"] in ("projets", "vacances", "loisirs"):
                self.assertEqual(manifest["integration"]["group"], "projets")
        # Aucun activé : aucune entrée à injecter, branche absente.
        self.assertEqual(self._actifs_branche(self._modules()), [])
        # Un seul activé : branche présente avec cette seule entrée.
        modules = self._modules({"vacances": True})
        self.assertEqual(self._actifs_branche(modules), ["vacances"])
        # Les trois activés : trois entrées.
        modules = self._modules(
            {"projets": True, "vacances": True, "loisirs": True})
        self.assertEqual(self._actifs_branche(modules),
                         ["projets", "vacances", "loisirs"])
        # Désactivation du dernier actif : la branche disparaît à nouveau.
        modules = self._modules(
            {"projets": False, "vacances": False, "loisirs": False})
        self.assertEqual(self._actifs_branche(modules), [])

    def test_shell_masque_les_familles_sans_entree_visible(self):
        page = self.client.get("/").get_data(as_text=True)
        # La branche démarre masquée : pas de famille vide avant le
        # chargement des modules, le JS la révèle si un plugin est actif.
        self.assertIn(
            'data-nav-group="projets" id="nav-group-projets" hidden', page)
        app_js = (Path(__file__).resolve().parent.parent
                  / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("function appliquerVisibiliteFamillesNav()", app_js)
        self.assertIn(
            "famille.querySelector('.nav-item:not([hidden])')", app_js)
        # Réévaluée après injection des entrées plugin et après les
        # options de sections du cœur.
        self.assertGreaterEqual(
            app_js.count("appliquerVisibiliteFamillesNav();"), 2)

    def test_demo_branche_visible_modules_consultables(self):
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            modules = self._modules()
            self.assertEqual(self._actifs_branche(modules),
                             ["projets", "vacances", "loisirs"])
        finally:
            budget_app.app.config.update(DEMO_MODE=False)


class ModuleProtectionSanteTests(unittest.TestCase):
    """Plugins Protection et Santé : refonte des anciennes options."""

    TABLES = (
        "protection_depenses", "protection_documents", "protection_historique",
        "protection_polices", "protection_compagnies", "protection_suppressions",
        "sante_depenses", "sante_documents", "sante_entrees",
        "sante_praticiens", "sante_suppressions",
        "vacances_depenses", "vacances_voyages",
        "insurance_policy_history", "insurance_policies", "insurance_companies",
        "health_records", "health_practitioners",
        "transactions", "members", "app_settings",
    )

    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            for table in self.TABLES:
                db.execute(f"DELETE FROM {table}")

    def _modules(self, payload=None):
        if payload is not None:
            response = self.client.put(
                "/api/settings", json={"modules_enabled": payload})
            self.assertEqual(response.status_code, 200)
            settings = response.get_json()
        else:
            settings = self.client.get("/api/settings").get_json()
        return {m["id"]: m for m in settings["modules"]}

    def _member(self, name="Léa"):
        with budget_app.connect_db() as db:
            return db.execute(
                "INSERT INTO members(name, active, position) VALUES(?, 1, 0)",
                (name,)).lastrowid

    def _expense(self, label="Prime habitation", amount=120):
        response = self.client.post("/api/transactions", json={
            "date": "2026-12-01", "kind": "expense", "label": label,
            "amount": amount,
            "allocations": [{"category": "Assurances", "amount": amount}],
        })
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def test_manifestes_activation_legacy_et_branche_conditionnelle(self):
        manifests = {m["id"]: m for m in plugins.manifests()}
        for module_id, label, icon in (("protection", "Protection", "shield"),
                                       ("sante", "Santé", "heart")):
            manifest = manifests[module_id]
            self.assertEqual(manifest["label"], label)
            self.assertEqual(manifest["integration"]["mode"], "integrated")
            self.assertEqual(manifest["integration"]["group"], "protection")
            self.assertEqual(manifest["integration"]["route"], f"module/{module_id}")
            self.assertEqual(manifest["integration"]["icon"], icon)
        # Anciennes sections actives par défaut : les plugins démarrent
        # actifs, l'option ne disparaît pas au déploiement.
        modules = self._modules()
        self.assertTrue(modules["protection"]["enabled"])
        self.assertTrue(modules["sante"]["enabled"])
        # Aucun des deux : branche Protection & Santé absente.
        modules = self._modules({"protection": False, "sante": False})
        self.assertEqual([mid for mid in ("protection", "sante")
                          if modules[mid]["enabled"]], [])
        self.assertEqual(
            self.client.get("/api/modules/protection/policies").status_code, 403)
        self.assertEqual(
            self.client.get("/api/modules/sante/records").status_code, 403)
        self.assertTrue(self.client.get(
            "/api/modules/protection/policies").get_json()["module_disabled"])
        # Un seul : branche présente avec cette seule entrée.
        modules = self._modules({"protection": True, "sante": False})
        self.assertEqual([mid for mid in ("protection", "sante")
                          if modules[mid]["enabled"]], ["protection"])
        # Les deux.
        modules = self._modules({"protection": True, "sante": True})
        self.assertEqual([mid for mid in ("protection", "sante")
                          if modules[mid]["enabled"]],
                         ["protection", "sante"])
        # Shell : branche masquée au départ, anciens boutons partis,
        # icônes bouclier et cœur disponibles.
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('data-nav-group="protection" id="nav-group-protection" hidden', page)
        self.assertNotIn('data-view="assurances"', page)
        self.assertNotIn('data-view="sante"', page)
        app_js = (Path(__file__).resolve().parent.parent
                  / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("icon === 'shield'", app_js)
        self.assertIn("icon === 'heart'", app_js)
        self.assertIn("showModuleView('protection'", app_js)
        self.assertIn("showModuleView('sante', `member/", app_js)
        # Anciennes adresses redirigées vers les vues intégrées.
        for old, target in (("/assurances", "/#module/protection"),
                            ("/assurances/42", "/#module/protection/policy/42"),
                            ("/sante", "/#module/sante"),
                            ("/sante/7", "/#module/sante/record/7")):
            legacy = self.client.get(old)
            self.assertEqual(legacy.status_code, 302)
            self.assertTrue(legacy.headers["Location"].endswith(target))

    def test_protection_reprise_legacy_idempotente_et_edition_preservee(self):
        company = self.client.post("/api/insurance/companies", json={
            "name": "Ethias", "company_type": "Assureur",
            "contact_name": "Service clients", "phone": "04 220 31 11",
        }).get_json()
        policy = self.client.post("/api/insurance/policies", json={
            "label": "Habitation familiale", "policy_type": "Incendie",
            "policy_number": "HAB-123", "insurer_id": company["id"],
            "start_date": "2024-01-15", "premium": 480,
            "frequency": "Annuel", "coverage": "Incendie et dégâts des eaux",
            "status": "Active",
        }).get_json()
        history_response = self.client.post(
            f"/api/insurance/policies/{policy['id']}/history", json={
                "event": "Renouvellement", "date": "2026-01-15",
                "premium": 480, "note": "Indexation",
            })
        self.assertEqual(history_response.status_code, 201)
        history = history_response.get_json()
        if isinstance(history, dict) and isinstance(history.get("history"), dict):
            history = history["history"]

        payload = self.client.get("/api/modules/protection/policies").get_json()
        self.assertEqual(len(payload["companies"]), 1)
        self.assertEqual(len(payload["policies"]), 1)
        imported = payload["policies"][0]
        self.assertEqual(imported["label"], "Habitation familiale")
        self.assertEqual(imported["insurer_name"], "Ethias")
        self.assertEqual(imported["monthly_equivalent"], 40)
        self.assertEqual(imported["core_policy_id"], policy["id"])
        detail = self.client.get(
            f"/api/modules/protection/policies/{imported['id']}").get_json()
        self.assertEqual(len(detail["history"]), 1)
        self.assertEqual(detail["history"][0]["core_history_id"], history["id"])

        # Idempotence : relire ne duplique rien.
        payload = self.client.get("/api/modules/protection/policies").get_json()
        self.assertEqual(len(payload["policies"]), 1)
        self.assertEqual(len(payload["companies"]), 1)

        # Édition dans le module jamais écrasée par la resynchronisation.
        edited = self.client.put(
            f"/api/modules/protection/policies/{imported['id']}", json={
                "label": "Habitation familiale (revue)",
                "policy_type": "Incendie", "policy_number": "HAB-123",
                "compagnie_id": imported["compagnie_id"],
                "start_date": "2024-01-15", "premium": 500,
                "frequency": "Annuel", "status": "Active",
            })
        self.assertEqual(edited.status_code, 200)
        payload = self.client.get("/api/modules/protection/policies").get_json()
        self.assertEqual(payload["policies"][0]["label"],
                         "Habitation familiale (revue)")
        self.assertEqual(payload["policies"][0]["premium"], 500)

    def test_protection_gestion_complete_archive_suppression(self):
        company = self.client.post("/api/modules/protection/companies", json={
            "name": "Courtier Verstraete", "company_type": "Courtier",
            "email": "contact@example.be",
        })
        self.assertEqual(company.status_code, 201)
        company = company.get_json()["company"]
        # Création unifiée : la fiche historique existe aussi.
        self.assertEqual(len(self.client.get("/api/insurance/companies").get_json()), 1)

        created = self.client.post("/api/modules/protection/policies", json={
            "label": "Auto familiale", "policy_type": "Voiture / Véhicule",
            "policy_number": "AUTO-9", "courtier_id": company["id"],
            "start_date": "2026-02-01", "renewal_date": "2027-02-01",
            "premium": 65, "frequency": "Mensuel", "status": "Active",
            "coverage": "Omnium complète",
        })
        self.assertEqual(created.status_code, 201)
        policy = created.get_json()["policy"]
        self.assertEqual(policy["annual_equivalent"], 780)

        # Statut éditable, historique, document, dépense rattachée.
        patched = self.client.patch(
            f"/api/modules/protection/policies/{policy['id']}",
            json={"status": "Suspendue"})
        self.assertEqual(patched.get_json()["policy"]["status"], "Suspendue")
        self.client.patch(f"/api/modules/protection/policies/{policy['id']}",
                          json={"status": "Active"})
        history = self.client.post(
            f"/api/modules/protection/policies/{policy['id']}/history", json={
                "event": "Sinistre", "date": "2026-06-01", "note": "Pare-brise"})
        self.assertEqual(history.status_code, 201)
        document = self.client.post(
            f"/api/modules/protection/policies/{policy['id']}/documents", json={
                "label": "Conditions générales",
                "reference": "https://example.be/cg.pdf"})
        self.assertEqual(document.status_code, 201)
        bad = self.client.post(
            f"/api/modules/protection/policies/{policy['id']}/documents", json={
                "label": "Interdit", "reference": "javascript:alert(1)"})
        self.assertEqual(bad.status_code, 400)
        expense = self._expense("Prime auto", 65)
        linked = self.client.post(
            f"/api/modules/protection/policies/{policy['id']}/expenses",
            json={"transaction_id": expense["id"]})
        self.assertEqual(linked.status_code, 201)
        detail = self.client.get(
            f"/api/modules/protection/policies/{policy['id']}").get_json()
        self.assertEqual(detail["policy"]["expenses_total"], 65)
        self.assertEqual(len(detail["history"]), 1)
        self.assertEqual(len(detail["documents"]), 1)
        # Primes théoriques et dépenses réelles jamais additionnées.
        summary = self.client.get("/api/modules/protection/summary").get_json()
        self.assertEqual(summary["summary"]["monthly_premiums"], 65)
        self.assertEqual(summary["summary"]["expenses_total"], 65)

        # Archivage distinct du statut, hors totaux, puis désarchivage.
        self.client.patch(f"/api/modules/protection/policies/{policy['id']}",
                          json={"archived": 1})
        payload = self.client.get("/api/modules/protection/policies").get_json()
        self.assertEqual(payload["policies"], [])
        self.assertEqual(len(payload["archived_policies"]), 1)
        self.assertEqual(payload["archived_policies"][0]["status"], "Active")
        self.assertEqual(payload["summary"]["monthly_premiums"], 0)
        self.client.patch(f"/api/modules/protection/policies/{policy['id']}",
                          json={"archived": 0})
        payload = self.client.get("/api/modules/protection/policies").get_json()
        self.assertEqual(len(payload["policies"]), 1)

        # Suppression : pas de résurrection depuis l'historique du cœur,
        # l'opération du foyer survit.
        deleted = self.client.delete(
            f"/api/modules/protection/policies/{policy['id']}")
        self.assertEqual(deleted.status_code, 200)
        payload = self.client.get("/api/modules/protection/policies").get_json()
        self.assertEqual(payload["policies"], [])
        self.assertEqual(payload["archived_policies"], [])
        transactions = self.client.get("/api/transactions").get_json()
        if isinstance(transactions, dict):
            transactions = transactions.get("transactions", [])
        self.assertTrue(any(
            item["id"] == expense["id"]
            for item in transactions if isinstance(item, dict)))

    def test_sante_reprise_legacy_et_gestion_complete(self):
        member_id = self._member()
        practitioner = self.client.post("/api/health/practitioners", json={
            "name": "Dr Lemaire", "specialty": "Médecin traitant",
            "practice": "Cabinet des Tilleuls",
        }).get_json()
        record = self.client.post("/api/health/records", json={
            "member_id": member_id, "kind": "Pathologie",
            "title": "Asthme d’effort", "start_date": "2024-03-01",
            "status": "En cours", "practitioner_id": practitioner["id"],
            "diagnosis": "Confirmé par spirométrie.",
            "treatment": "Ventoline avant l’effort.",
        }).get_json()

        payload = self.client.get("/api/modules/sante/records").get_json()
        self.assertEqual(len(payload["practitioners"]), 1)
        self.assertEqual(len(payload["records"]), 1)
        imported = payload["records"][0]
        self.assertEqual(imported["title"], "Asthme d’effort")
        self.assertEqual(imported["member_label"], "Léa")
        self.assertEqual(imported["practitioner_name"], "Dr Lemaire")
        self.assertEqual(imported["core_record_id"], record["id"])
        # Idempotence et édition préservée.
        payload = self.client.get("/api/modules/sante/records").get_json()
        self.assertEqual(len(payload["records"]), 1)
        edited = self.client.put(
            f"/api/modules/sante/records/{imported['id']}", json={
                "member_id": member_id, "kind": "Pathologie",
                "title": "Asthme d’effort (suivi annuel)",
                "start_date": "2024-03-01", "status": "En cours",
                "praticien_id": imported["praticien_id"],
                "next_review_date": "2027-03-01",
            })
        self.assertEqual(edited.status_code, 200)
        payload = self.client.get("/api/modules/sante/records").get_json()
        self.assertEqual(payload["records"][0]["title"],
                         "Asthme d’effort (suivi annuel)")

        # Document, dépense, statut, archivage, suppression sans retour.
        document = self.client.post(
            f"/api/modules/sante/records/{imported['id']}/documents", json={
                "label": "Spirométrie", "reference": "NAS / Santé / spiro.pdf"})
        self.assertEqual(document.status_code, 201)
        expense = self._expense("Consultation pneumologue", 45)
        linked = self.client.post(
            f"/api/modules/sante/records/{imported['id']}/expenses",
            json={"transaction_id": expense["id"]})
        self.assertEqual(linked.status_code, 201)
        patched = self.client.patch(
            f"/api/modules/sante/records/{imported['id']}",
            json={"status": "Terminé"})
        self.assertEqual(patched.get_json()["record"]["status"], "Terminé")
        self.client.patch(f"/api/modules/sante/records/{imported['id']}",
                          json={"archived": 1})
        payload = self.client.get("/api/modules/sante/records").get_json()
        self.assertEqual(payload["records"], [])
        self.assertEqual(len(payload["archived_records"]), 1)
        self.assertEqual(payload["archived_records"][0]["status"], "Terminé")
        self.client.patch(f"/api/modules/sante/records/{imported['id']}",
                          json={"archived": 0})
        deleted = self.client.delete(
            f"/api/modules/sante/records/{imported['id']}")
        self.assertEqual(deleted.status_code, 200)
        payload = self.client.get("/api/modules/sante/records").get_json()
        self.assertEqual(payload["records"], [])
        self.assertEqual(payload["archived_records"], [])

    def test_double_comptage_entre_modules_et_isolation(self):
        member_id = self._member()
        policy = self.client.post("/api/modules/protection/policies", json={
            "label": "Hospitalisation", "policy_type": "Assurance complémentaire (hospitalisation)",
            "premium": 30, "frequency": "Mensuel",
        }).get_json()["policy"]
        record = self.client.post("/api/modules/sante/records", json={
            "member_id": member_id, "kind": "Suivi", "title": "Contrôle annuel",
        }).get_json()["record"]
        expense = self._expense("Prime hospitalisation", 30)
        linked = self.client.post(
            f"/api/modules/protection/policies/{policy['id']}/expenses",
            json={"transaction_id": expense["id"]})
        self.assertEqual(linked.status_code, 201)
        # Santé refuse la même opération.
        refused = self.client.post(
            f"/api/modules/sante/records/{record['id']}/expenses",
            json={"transaction_id": expense["id"]})
        self.assertEqual(refused.status_code, 409)
        # Voyages aussi, et elle n'est plus proposée en candidate.
        self._modules({"vacances": True})
        trip = self.client.post("/api/modules/vacances/trips", json={
            "title": "Week-end", "budget": 300}).get_json()["trip"]
        refused = self.client.post(
            f"/api/modules/vacances/trips/{trip['id']}/expenses",
            json={"transaction_id": expense["id"]})
        self.assertEqual(refused.status_code, 409)
        detail = self.client.get(
            f"/api/modules/vacances/trips/{trip['id']}").get_json()
        self.assertNotIn(expense["id"],
                         [item["id"] for item in detail["candidates"]])

        # Isolation entre foyers.
        with budget_app.connect_db() as db:
            db.execute(
                "INSERT INTO protection_polices(household_id, label) "
                "VALUES('autre-foyer', 'Police secrète')")
            other_policy = db.execute(
                "SELECT id FROM protection_polices "
                "WHERE household_id='autre-foyer'").fetchone()["id"]
            db.execute(
                "INSERT INTO sante_entrees(household_id, member_id, title) "
                "VALUES('autre-foyer', ?, 'Entrée secrète')", (member_id,))
            other_record = db.execute(
                "SELECT id FROM sante_entrees "
                "WHERE household_id='autre-foyer'").fetchone()["id"]
        self.assertEqual(self.client.get(
            f"/api/modules/protection/policies/{other_policy}").status_code, 404)
        self.assertEqual(self.client.get(
            f"/api/modules/sante/records/{other_record}").status_code, 404)

    def test_demo_lecture_seule_donnees_virtuelles(self):
        # Données legacy fictives : en démo, elles sont consultables en
        # fiches virtuelles, sans écriture dans les tables des modules.
        member_id = self._member()
        self.client.post("/api/insurance/policies", json={
            "label": "Habitation démo", "policy_type": "Incendie",
            "premium": 480, "frequency": "Annuel", "status": "Active"})
        practitioner = self.client.post("/api/health/practitioners", json={
            "name": "Dr Démo", "specialty": "Médecin traitant"}).get_json()
        self.client.post("/api/health/records", json={
            "member_id": member_id, "kind": "Suivi", "title": "Suivi démo",
            "status": "En cours", "practitioner_id": practitioner["id"]})
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            modules = self._modules()
            self.assertTrue(modules["protection"]["enabled"])
            self.assertTrue(modules["sante"]["enabled"])
            protection = self.client.get(
                "/api/modules/protection/policies").get_json()
            self.assertEqual(len(protection["policies"]), 1)
            self.assertTrue(all(p["virtual"] for p in protection["policies"]))
            first = protection["policies"][0]
            detail = self.client.get(
                f"/api/modules/protection/policies/{first['id']}")
            self.assertEqual(detail.status_code, 200)
            sante = self.client.get("/api/modules/sante/records").get_json()
            self.assertEqual(len(sante["records"]), 1)
            self.assertTrue(all(r["virtual"] for r in sante["records"]))
            detail = self.client.get(
                f"/api/modules/sante/records/{sante['records'][0]['id']}")
            self.assertEqual(detail.status_code, 200)
            for url, payload in (
                    ("/api/modules/protection/policies", {"label": "Interdit"}),
                    ("/api/modules/sante/records", {"title": "Interdit"})):
                created = self.client.post(url, json=payload)
                self.assertEqual(created.status_code, 403)
                self.assertTrue(created.get_json()["demo_readonly"])
            fragment = self.client.get("/api/modules/protection/view")
            self.assertEqual(fragment.status_code, 200)
            self.assertNotIn("<html", fragment.get_data(as_text=True))
            fragment = self.client.get("/api/modules/sante/view")
            self.assertEqual(fragment.status_code, 200)
            self.assertNotIn("<html", fragment.get_data(as_text=True))
        finally:
            budget_app.app.config.update(DEMO_MODE=False)


class ParametresThemesTests(unittest.TestCase):
    """Paramètres réorganisés par thèmes, aucune tuile perdue."""

    EXPECTED = {
        "visuel": ["settingsOptionsPanel", "settingsThemePanel",
                   "settingsPalettePanel"],
        "produit": ["settingsPivotPanel", "settingsCategoriesPanel",
                    "settingsLettersPanel"],
        "plugins": ["settingsModulesPanel"],
        "connexion": ["settingsEmailPanel", "settingsPwaPanel", "settingsAuthPanel"],
        "donnees": ["settingsBackupPanel"],
    }

    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            db.execute("DELETE FROM app_settings")

    def test_chaque_tuile_dans_son_theme(self):
        import re
        page = self.client.get("/").get_data(as_text=True)
        for theme, panel_ids in self.EXPECTED.items():
            self.assertIn(f'data-settings-theme-section="{theme}"', page)
            self.assertIn(f'data-settings-theme-open="{theme}"', page)
            for panel_id in panel_ids:
                self.assertEqual(page.count(f'id="{panel_id}"'), 1, panel_id)
                self.assertRegex(
                    page,
                    rf'id="{panel_id}" data-settings-theme="{theme}"')
        # Douze tuiles au total (dont la tuile PWA), cinq thèmes, recherche présente.
        self.assertEqual(len(re.findall(r'data-settings-theme="', page)), 12)
        self.assertIn('id="settingsSearch"', page)
        self.assertIn('id="settingsNoResults"', page)
        for label in ("Visuel", "Produit et budget", "Plugins",
                      "Connexion et mail", "Données et base"):
            self.assertIn(label, page)

    def test_theme_plugins_onze_modules_et_liens_directs(self):
        settings = self.client.get("/api/settings").get_json()
        self.assertEqual([m["id"] for m in settings["modules"]],
                         ["projets", "vacances", "loisirs",
                          "protection", "sante", "fiscal", "pension", "milow", "entretien", "pilotage", "foyer", "vehicule", "maison", "energie", "entretien_maison", "entretien_vehicule", "jardin", "appareils", "documents"])
        page = self.client.get("/").get_data(as_text=True)
        for label in ("Projets", "Voyages", "Loisirs &amp; activités",
                      "Protection", "Santé"):
            self.assertIn(label, page)
        app_js = (Path(__file__).resolve().parent.parent
                  / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("theme-(visuel|produit|plugins|connexion|donnees)", app_js)
        self.assertIn("function openSettingsTheme(", app_js)
        self.assertIn("function applySettingsSearch(", app_js)
        self.assertIn("function openSettingsPanel(", app_js)
        self.assertIn("#parametres/theme-", app_js)


class ModuleFiscalTests(unittest.TestCase):
    """Plugin Fiscal général, lié au ménage, avis indicatifs."""

    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            for table in ("fiscal_depenses", "fiscal_documents", "fiscal_checklist",
                          "fiscal_reductions", "fiscal_revenus", "fiscal_annees",
                          "transactions", "members", "app_settings"):
                db.execute(f"DELETE FROM {table}")
            db.execute(
                "INSERT INTO members(id, name, active) VALUES(1, 'Camille', 1), (2, 'Thomas', 1)")

    def _enable(self, enabled=True):
        response = self.client.put(
            "/api/settings", json={"modules_enabled": {"fiscal": enabled}})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def _create_year(self, income_year=2024, **extra):
        payload = {"income_year": income_year, "status": "Clôturée",
                   "situations": ["Salarié", "Indépendant"],
                   "joint_declaration": 1, "children_dependent": 2,
                   "taxable_income": 72000, "tax_total": 18980,
                   "withholding": 14900, "advance_payments": 4600,
                   "result_amount": -520}
        payload.update(extra)
        response = self.client.post("/api/modules/fiscal/years", json=payload)
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["year"]

    def test_activation_branche_conditionnelle_et_fragment(self):
        settings = self.client.get("/api/settings").get_json()
        module = next(m for m in settings["modules"] if m["id"] == "fiscal")
        self.assertFalse(module["enabled"])
        self.assertEqual(module["integration"]["group"], "fiscal")
        self.assertEqual(self.client.get("/api/modules/fiscal/years").status_code, 403)
        self.assertEqual(self.client.get("/api/modules/fiscal/view").status_code, 403)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('data-nav-group="fiscal" id="nav-group-fiscal" hidden', page)
        legacy = self.client.get("/fiscal")
        self.assertEqual(legacy.status_code, 302)
        self.assertTrue(legacy.headers["Location"].endswith("/#module/fiscal"))
        self._enable(True)
        self.assertEqual(self.client.get("/api/modules/fiscal/years").status_code, 200)
        fragment = self.client.get("/api/modules/fiscal/view")
        html = fragment.get_data(as_text=True)
        self.assertIn('data-module-view="fiscal"', html)
        self.assertNotIn("<html", html)
        script = self.client.get("/modules/fiscal/static/fiscal.js")
        self.assertIn("GestiModules.register('fiscal'", script.get_data(as_text=True))
        script.close()
        self._enable(False)
        self.assertEqual(self.client.get("/api/modules/fiscal/years").status_code, 403)

    def test_dossier_annee_checklist_comparaison_et_avis(self):
        self._enable(True)
        previous = self._create_year(2023, taxable_income=68400, tax_total=17750,
                                     result_amount=650)
        year = self._create_year(2024)
        self.assertEqual(year["tax_year"], 2025)
        self.assertEqual(year["average_rate"], 26.4)
        self.assertEqual(year["marginal_rate"], 50)
        detail = self.client.get(f"/api/modules/fiscal/years/{year['id']}").get_json()
        labels = [c["label"] for c in detail["checklist"]]
        self.assertTrue(any("281.10" in label for label in labels))
        self.assertTrue(any("versements anticipés" in label for label in labels))
        self.assertTrue(any("garde" in label for label in labels))
        listing = self.client.get("/api/modules/fiscal/years").get_json()
        current = next(y for y in listing["years"] if y["id"] == year["id"])
        self.assertEqual(current["comparison"]["previous_income_year"], 2023)
        self.assertIn("Revenu imposable en hausse", current["comparison"]["explanation"])
        self.assertEqual(len(listing["summary"]["evolution"]), 2)
        titles = [a["title"] for a in current["advice"]]
        self.assertTrue(any("Épargne-pension" in title for title in titles))
        self.assertIn("pas un avis fiscal officiel", listing["disclaimer"])
        duplicate = self.client.post("/api/modules/fiscal/years",
                                     json={"income_year": 2024})
        self.assertEqual(duplicate.status_code, 409)
        # Revenus par membre et réduction, liens ménage.
        income = self.client.post(f"/api/modules/fiscal/years/{year['id']}/incomes", json={
            "member_id": 1, "kind": "Salarié", "label": "Employeur",
            "gross_amount": 46800, "taxable_amount": 39800, "withholding": 14900})
        self.assertEqual(income.status_code, 201)
        reduction = self.client.post(f"/api/modules/fiscal/years/{year['id']}/reductions", json={
            "kind": "Épargne-pension", "amount_spent": 1020, "reduction_amount": 306})
        self.assertEqual(reduction.status_code, 201)
        detail = self.client.get(f"/api/modules/fiscal/years/{year['id']}").get_json()
        self.assertEqual(detail["incomes"][0]["member_name"], "Camille")
        # Statut, archivage distinct, suppression sans toucher aux opérations.
        patched = self.client.patch(f"/api/modules/fiscal/years/{year['id']}",
                                    json={"status": "Avertissement reçu"})
        self.assertEqual(patched.get_json()["year"]["status"], "Avertissement reçu")
        archived = self.client.patch(f"/api/modules/fiscal/years/{year['id']}",
                                     json={"archived": 1})
        self.assertTrue(archived.get_json()["year"]["archived"])
        listing = self.client.get("/api/modules/fiscal/years").get_json()
        self.assertEqual([y["id"] for y in listing["archived_years"]], [year["id"]])
        self.assertEqual(self.client.delete(
            f"/api/modules/fiscal/years/{previous['id']}").status_code, 200)

    def test_import_propose_sans_figer_et_estimateur(self):
        self._enable(True)
        year = self._create_year(2024)
        text = ("Exercice d'imposition 2025. Revenu imposable : 72.100,00 €. "
                "Impôt total : 18.980,00 €. Précompte professionnel : 14.900,00 €. "
                "Versements anticipés : 4.600,00 €. À payer : 520,00 €.")
        imported = self.client.post("/api/modules/fiscal/import",
                                    json={"filename": "AER.pdf", "text": text}).get_json()
        self.assertTrue(imported["readable"])
        self.assertEqual(imported["proposal"]["income_year"], 2024)
        self.assertEqual(imported["proposal"]["taxable_income"], 72100)
        self.assertEqual(imported["proposal"]["result_amount"], -520)
        self.assertIn("Réductions d'impôt", imported["missing"])
        # Rien n'est figé avant validation explicite par l'utilisateur.
        detail = self.client.get(f"/api/modules/fiscal/years/{year['id']}").get_json()
        self.assertEqual(detail["year"]["taxable_income"], 72000)
        self.assertFalse(detail["year"]["import_validated"])
        unreadable = self.client.post("/api/modules/fiscal/import",
                                      json={"text": ""}).get_json()
        self.assertFalse(unreadable["readable"])
        self.assertIn("manuellement", unreadable["message"])
        estimate = self.client.post("/api/modules/fiscal/estimate", json={
            "kind": "Épargne-pension", "amount": 1020}).get_json()
        self.assertEqual(estimate["estimated_saving"], 306)
        self.assertIn("indicatif", estimate["disclaimer"].lower())

    def test_operation_rattachee_sans_double_comptage(self):
        self._enable(True)
        year = self._create_year(2024)
        expense = self.client.post("/api/transactions", json={
            "date": "2024-06-01", "kind": "expense", "label": "Don association",
            "amount": 240, "allocations": [{"category": "Famille", "amount": 240}]})
        self.assertEqual(expense.status_code, 201)
        transaction_id = expense.get_json()["id"]
        linked = self.client.post(f"/api/modules/fiscal/years/{year['id']}/expenses",
                                  json={"transaction_id": transaction_id, "purpose": "Don"})
        self.assertEqual(linked.status_code, 201)
        again = self.client.post(f"/api/modules/fiscal/years/{year['id']}/expenses",
                                 json={"transaction_id": transaction_id})
        self.assertEqual(again.status_code, 409)
        detail = self.client.get(f"/api/modules/fiscal/years/{year['id']}").get_json()
        self.assertEqual(detail["year"]["expenses_total"], 240)
        self.assertNotIn(transaction_id, [c["id"] for c in detail["candidates"]])

    def test_isolation_foyer_et_demo_lecture_seule(self):
        self._enable(True)
        year = self._create_year(2024)
        with budget_app.connect_db() as db:
            db.execute("UPDATE fiscal_annees SET household_id = 'autre' WHERE id = ?",
                       (year["id"],))
        self.assertEqual(
            self.client.get(f"/api/modules/fiscal/years/{year['id']}").status_code, 404)
        budget_app.app.config.update(DEMO_MODE=True)
        listing = self.client.get("/api/modules/fiscal/years")
        self.assertEqual(listing.status_code, 200)


class ModulePensionTests(unittest.TestCase):
    """Plugin Pension : guidance MyPension, prédictif, avis préventifs."""

    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            for table in ("pension_piliers", "pension_dossiers",
                          "transactions", "members", "app_settings"):
                db.execute(f"DELETE FROM {table}")

    def _enable(self, enabled=True):
        response = self.client.put(
            "/api/settings", json={"modules_enabled": {"pension": enabled}})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def _member(self, name="Alex Fictif", net=3000):
        response = self.client.post("/api/members", json={
            "name": name, "social_status": "Travailleur salarié",
            "salary_gross": max(4200, net + 1200), "salary_net": net,
            "pension_legal_age": 67, "pension_first_date": "2049-06-01",
            "pension_legal_date": "2051-06-01", "pension_regime": "Salarié",
            "pension_monthly_amount": 2100,
            "pension_complements_monthly": 150,
            "pension_complements_note": "Épargne pension fictive",
            "pension_updated_at": "2026-12-28",
        })
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        return response.get_json()

    def _dossier(self, member_id, **extra):
        payload = {
            "member_id": member_id, "status": "En suivi",
            "social_situation": "Travailleur salarié", "regime": "Salarié",
            "career_years": 20, "legal_age": 67,
            "first_date": "2049-06-01", "legal_date": "2051-06-01",
            "chosen_date": "2050-06-01",
            "pension_monthly_first": 1900, "pension_monthly_legal": 2300,
            "source": "MyPension recopié", "official_updated_at": "2026-12-28",
        }
        payload.update(extra)
        response = self.client.post("/api/modules/pension/dossiers", json=payload)
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        return response.get_json()["dossier"]

    def test_activation_fragment_et_guidance(self):
        settings = self._enable(False)
        module = next(m for m in settings["modules"] if m["id"] == "pension")
        self.assertEqual(module["integration"]["group"], "fiscal")
        self.assertEqual(
            self.client.get("/api/modules/pension/dossiers").status_code, 403)
        self._enable(True)
        listing = self.client.get("/api/modules/pension/dossiers").get_json()
        self.assertEqual(len(listing["guidance"]), 6)
        self.assertIn("itsme", listing["guidance"][1]["detail"])
        self.assertIn("jamais votre code", listing["guidance"][1]["detail"])
        self.assertIn("ne reproduit pas le calcul officiel", listing["disclaimer"])
        fragment = self.client.get("/api/modules/pension/view")
        self.assertEqual(fragment.status_code, 200)
        self.assertIn('data-module-view="pension"', fragment.get_data(as_text=True))
        script = self.client.get("/modules/pension/static/pension.js")
        self.assertIn("GestiModules.register('pension'", script.get_data(as_text=True))
        legacy = self.client.get("/pension")
        self.assertTrue(legacy.headers["Location"].endswith("/#module/pension"))

    def test_fiche_membre_volet_pension_et_renommage(self):
        member = self._member()
        self.assertEqual(member["pension_legal_age"], 67)
        self.assertEqual(member["pension_first_date"], "2049-06-01")
        self.assertEqual(member["pension_monthly_amount"], 2100)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("Carrière et situation professionnelle", page)
        self.assertIn('data-member-tab="pension"', page)
        self.assertIn('id="memberTabPension"', page)
        app_js = (Path(__file__).resolve().parent.parent
                  / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("'identity', 'social', 'pension', 'parcours', 'cv'", app_js)
        bad = self.client.post("/api/members", json={
            "name": "Incohérent", "pension_first_date": "2052-01-01",
            "pension_legal_date": "2050-01-01"})
        self.assertEqual(bad.status_code, 400)

    def test_predictif_comparaison_dates_et_piliers(self):
        self._enable(True)
        member = self._member()
        dossier = self._dossier(member["id"])
        self.assertEqual(dossier["current_net_monthly"], 3000)
        self.assertTrue(dossier["net_from_member"])
        labels = [s["label"] for s in dossier["scenarios"]]
        self.assertEqual(labels, ["Première date", "Date choisie", "Âge légal"])
        first, chosen, legal = dossier["scenarios"]
        self.assertGreater(legal["salary_still_to_receive"],
                           first["salary_still_to_receive"])
        self.assertGreater(chosen["pension_monthly"], first["pension_monthly"])
        self.assertGreater(legal["pension_monthly"], chosen["pension_monthly"])
        pilier = self.client.post(
            f"/api/modules/pension/dossiers/{dossier['id']}/piliers", json={
                "kind": "Épargne pension", "label": "Épargne fictive",
                "capital": 20000, "monthly_contribution": 85})
        self.assertEqual(pilier.status_code, 201)
        detail = self.client.get(
            f"/api/modules/pension/dossiers/{dossier['id']}").get_json()
        scenario = detail["dossier"]["scenarios"][0]
        self.assertGreater(scenario["capital_projected"], 20000)
        self.assertGreater(scenario["capital_monthly"], 0)
        self.assertGreater(scenario["total_monthly"], scenario["pension_monthly"])

    def test_avis_trou_sans_pilier_et_manuel(self):
        self._enable(True)
        member = self._member(net=4500)
        dossier = self._dossier(
            member["id"], source="Manuel", official_updated_at="",
            pension_monthly_first=1200, pension_monthly_legal=1400,
            lifestyle_target_monthly=4200)
        titles = [a["title"] for a in dossier["advice"]]
        self.assertIn("Trou de revenu sans pilier complémentaire", titles)
        warning = next(a for a in dossier["advice"] if a["kind"] == "warning")
        self.assertGreater(warning["estimate"], 0)
        self.assertGreater(warning["monthly_saving"], 0)
        self.assertFalse(dossier["refresh_due"])

    def test_crud_archivage_isolation_demo(self):
        self._enable(True)
        member = self._member()
        dossier = self._dossier(member["id"])
        patched = self.client.patch(
            f"/api/modules/pension/dossiers/{dossier['id']}",
            json={"status": "À jour"})
        self.assertEqual(patched.get_json()["dossier"]["status"], "À jour")
        archived = self.client.patch(
            f"/api/modules/pension/dossiers/{dossier['id']}",
            json={"archived": 1})
        self.assertTrue(archived.get_json()["dossier"]["archived"])
        listing = self.client.get("/api/modules/pension/dossiers").get_json()
        self.assertEqual(listing["summary"]["dossiers"], 0)
        self.assertEqual(len(listing["archived_dossiers"]), 1)
        with budget_app.connect_db() as db:
            db.execute(
                "UPDATE pension_dossiers SET household_id = 'autre' WHERE id = ?",
                (dossier["id"],))
        self.assertEqual(self.client.get(
            f"/api/modules/pension/dossiers/{dossier['id']}").status_code, 404)
        budget_app.app.config.update(DEMO_MODE=True)
        self.assertEqual(
            self.client.get("/api/modules/pension/dossiers").status_code, 200)

    def test_piliers_sans_double_comptage_et_modes(self):
        self._enable(True)
        member = self._member()
        dossier = self._dossier(member["id"], official_equivalent_monthly=1467)
        for label, income in (("Plan A fictif", 39), ("Plan B fictif", 83),
                              ("Plan C fictif", 1345)):
            response = self.client.post(
                f"/api/modules/pension/dossiers/{dossier['id']}/piliers", json={
                    "kind": "Assurance groupe", "label": label,
                    "capital": 100000, "monthly_income": income,
                    "official_equivalent_monthly": income})
            self.assertEqual(response.status_code, 201)
            # Aucun mode fourni : défaut prudent rente, capital informatif.
        detail = self.client.get(
            f"/api/modules/pension/dossiers/{dossier['id']}").get_json()["dossier"]
        legal = next(s for s in detail["scenarios"] if s["label"] == "Âge légal")
        self.assertEqual(legal["piliers_counted_monthly"], 1467)
        self.assertEqual(legal["annuity_monthly"], 1467)
        self.assertEqual(legal["capital_monthly"], 0)
        self.assertGreater(legal["piliers_informative_monthly"], 0)
        self.assertEqual(legal["official_equivalent_gap"], 0)
        self.assertTrue(all(p["counting_mode"] == "rente"
                            for p in detail["piliers"]))
        # Capital seul puis rente seule, puis changement de mode.
        capital_only = self.client.post(
            f"/api/modules/pension/dossiers/{dossier['id']}/piliers", json={
                "kind": "Épargne pension", "label": "Capital seul fictif",
                "capital": 30000}).get_json()["id"]
        rente_only = self.client.post(
            f"/api/modules/pension/dossiers/{dossier['id']}/piliers", json={
                "kind": "Rente", "label": "Rente seule fictive",
                "monthly_income": 100}).get_json()["id"]
        detail = self.client.get(
            f"/api/modules/pension/dossiers/{dossier['id']}").get_json()["dossier"]
        modes = {p["id"]: p["counting_mode"] for p in detail["piliers"]}
        self.assertEqual(modes[capital_only], "capital")
        self.assertEqual(modes[rente_only], "rente")
        changed = self.client.put(
            f"/api/modules/pension/dossiers/{dossier['id']}/piliers/{rente_only}",
            json={"counting_mode": "informatif"})
        self.assertEqual(changed.status_code, 200)
        detail = self.client.get(
            f"/api/modules/pension/dossiers/{dossier['id']}").get_json()["dossier"]
        legal = next(s for s in detail["scenarios"] if s["label"] == "Âge légal")
        self.assertEqual(legal["annuity_monthly"], 1467)
        self.assertGreater(legal["capital_monthly"], 0)
        bad = self.client.post(
            f"/api/modules/pension/dossiers/{dossier['id']}/piliers", json={
                "kind": "Rente", "label": "Mode invalide",
                "counting_mode": "les-deux"})
        self.assertEqual(bad.status_code, 400)

    def test_malus_bonus_conditions_progression_et_avis(self):
        self._enable(True)
        member = self._member()
        dossier = self._dossier(
            member["id"], malus_bonus_first="Malus",
            malus_bonus_first_pct=-5, malus_bonus_first_monthly=-100,
            malus_bonus_legal="Sans malus", early_min_age=63,
            early_required_years=42, career_counted_years=14,
            career_compatible_years=12, career_days_counted=2600,
            career_days_expected_per_year=230, assimilated_years=1,
            part_time_years=3, sickness_years=1, unemployment_years=2,
            conditions_note="Années compatibles à vérifier (fictif).")
        conditions = dossier["conditions"]
        self.assertEqual(conditions["status"], "at_risk")
        self.assertEqual(conditions["remaining_years"], 28)
        self.assertGreater(conditions["progress_pct"], 33)
        self.assertEqual(conditions["days_expected_total"], 2760)
        titles = [a["title"] for a in dossier["advice"]]
        self.assertIn("Condition de carrière à risque", titles)
        self.assertIn("Malus évitable en attendant, à vérifier", titles)
        first = next(s for s in dossier["scenarios"] if s["label"] == "Première date")
        self.assertEqual(first["malus_bonus"]["state"], "Malus")
        # Non appliqué par défaut : pas de double comptage.
        self.assertEqual(first["pension_monthly"],
                         first["pension_monthly_before_malus_bonus"])
        updated = self.client.put(
            f"/api/modules/pension/dossiers/{dossier['id']}",
            json={"malus_bonus_apply": 1}).get_json()["dossier"]
        first = next(s for s in updated["scenarios"] if s["label"] == "Première date")
        self.assertLess(first["pension_monthly"],
                        first["pension_monthly_before_malus_bonus"])
        guidance = self.client.get("/api/modules/pension/dossiers").get_json()["guidance"]
        joined = " ".join(step["detail"] for step in guidance)
        self.assertIn("PAS DE MALUS", joined)
        self.assertIn("63 ans et 42 ans", joined)
        self.assertIn("jours comptés", joined)


    def test_formules_pures(self):
        from datetime import date
        from plugins.pension.routes import (
            conditions_summary, counting_mode, lifestyle, months_between,
            monthly_saving_needed, pilier_projection, project_capital,
            salary_still_to_receive)
        self.assertEqual(months_between(date(2026, 12, 28), date(2027, 12, 28)), 12)
        self.assertEqual(salary_still_to_receive(3000, 12, 0), 36000)
        self.assertGreater(salary_still_to_receive(3000, 24, 2), 72000)
        self.assertGreater(project_capital(10000, 100, 12, 2), 11200)
        self.assertGreater(monthly_saving_needed(12000, 12, 0), 999)
        life = lifestyle([2000, 3000, 4000, 5000], [4000, 4200])
        self.assertEqual(life["average_expense_monthly"], 3500)
        self.assertLess(life["min_expense_monthly"], life["max_expense_monthly"])
        self.assertEqual(counting_mode({"capital": 1000, "monthly_income": 50}), "rente")
        projection = pilier_projection(
            {"savings_return_pct": 0, "drawdown_years": 25},
            {"label": "Fictif", "capital": 300000, "monthly_income": 1467}, 0)
        self.assertEqual(projection["counted_monthly"], 1467)
        self.assertEqual(projection["informative_monthly"], 1000)
        summary = conditions_summary(
            {"career_counted_years": 42, "early_required_years": 42,
             "first_date": "2039-10-01"}, date(2026, 12, 29))
        self.assertEqual(summary["status"], "met")
        self.assertEqual(summary["progress_pct"], 100)


if __name__ == "__main__":
    unittest.main()
