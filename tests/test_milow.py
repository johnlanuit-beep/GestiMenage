"""Milow, assistant du ménage en lecture seule (MVP local)."""

import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault(
    "GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-milow.sqlite3"))

import app as budget_app
import plugins
from plugins.milow import engine


def fictitious_data():
    return {
        "pivot_day": 23,
        "current_period": "2026-12",
        "members": [
            {"id": 1, "name": "Camille Renard", "relationship": "Conjoint(e)",
             "dependent": 0, "active": 1},
            {"id": 2, "name": "Thomas Renard", "relationship": "Conjoint(e)",
             "dependent": 0, "active": 1},
        ],
        "accounts": [
            {"id": 1, "name": "Compte courant", "bank": "Banque fictive",
             "account_type": "Compte courant", "balance": 2500.50},
            {"id": 2, "name": "Épargne", "bank": "Banque fictive",
             "account_type": "Épargne", "balance": 10000.0},
        ],
        "transactions": [
            {"id": 1, "date": "2026-12-01", "kind": "income",
             "label": "Salaire fictif", "origin": "Employeur",
             "member": "Camille Renard", "amount": 3000.0,
             "validated": 1, "imputation_month": "2026-12",
             "allocations": [{"category": "Salaire", "amount": 3000.0}]},
            {"id": 2, "date": "2026-12-05", "kind": "expense",
             "label": "Courses fictives", "origin": "Supermarché",
             "member": "Thomas Renard", "amount": 200.0,
             "validated": 1, "imputation_month": "2026-12",
             "allocations": [{"category": "Courses", "amount": 200.0}]},
            {"id": 3, "date": "2026-12-06", "kind": "expense",
             "label": "Loyer fictif", "origin": "Bailleur",
             "member": "Camille Renard", "amount": 900.0,
             "validated": 1, "imputation_month": "2026-12",
             "allocations": [{"category": "Logement", "amount": 900.0}]},
            {"id": 4, "date": "2026-12-07", "kind": "expense",
             "label": "À valider", "origin": "",
             "member": "", "amount": 50.0,
             "validated": 0, "imputation_month": "2026-12",
             "allocations": [{"category": "Courses", "amount": 50.0}]},
            {"id": 5, "date": "2026-12-08", "kind": "transfer",
             "label": "Virement interne", "origin": "",
             "member": "", "amount": 500.0,
             "validated": 1, "imputation_month": "2026-12",
             "allocations": []},
        ],
        "loans": [
            {"id": 1, "label": "Crédit auto fictif", "lender": "Banque",
             "active": 1, "monthly_payment": 250.0,
             "remaining": 6000.0, "end_date": "2028-12-01"},
        ],
        "modules": {
            "projets": [
                {"title": "Cuisine fictive", "status": "En cours",
                 "budget": 24000.0, "quotes_budget": 18500.0,
                 "real_spent": 6449.90, "archived_at": ""},
            ],
        },
    }


class MilowEngineTests(unittest.TestCase):
    def setUp(self):
        self.provider = engine.LocalDeterministicProvider()
        self.data = fictitious_data()
        self.today = date(2026, 12, 30)

    def ask(self, question):
        return self.provider.answer(question, self.data, today=self.today)

    def test_soldes(self):
        answer = self.ask("Quel est le solde total de nos comptes ?")
        self.assertEqual(answer["intent"], "soldes")
        self.assertIn("12 500,50 €", answer["text"])
        self.assertEqual(len(answer["table"]["rows"]), 2)
        self.assertTrue(answer["chart"]["items"])

    def test_depenses_mois_validees_sans_transfert(self):
        answer = self.ask("Combien avons-nous dépensé ce mois-ci ?")
        self.assertEqual(answer["intent"], "operations")
        self.assertIn("1 100,00 €", answer["text"])
        self.assertIn("3 000,00 €", answer["text"])
        self.assertIn("1 opération(s) non validée(s)", answer["text"])

    def test_categories_graphique(self):
        answer = self.ask("Quelles sont nos dépenses par catégorie ce mois-ci ?")
        self.assertEqual(answer["intent"], "categories")
        self.assertEqual(answer["chart"]["items"][0]["label"], "Logement")
        self.assertEqual(answer["chart"]["items"][0]["value"], 900.0)

    def test_plus_grosse_depense(self):
        answer = self.ask("Quelle est notre plus grosse dépense ce mois-ci ?")
        self.assertIn("Loyer fictif", answer["text"])
        self.assertIn("900,00 €", answer["text"])

    def test_composition_et_emprunts_et_projets(self):
        self.assertIn("Camille Renard",
                      self.ask("Qui compose le ménage ?")["text"])
        loans = self.ask("Quels emprunts sont encore en cours ?")
        self.assertIn("250,00 €", loans["text"])
        projects = self.ask("Où en sont nos projets ?")
        self.assertIn("Cuisine fictive", str(projects["table"]))
        self.assertIn("18 500,00 €", str(projects["table"]))

    def test_module_desactive_invisible(self):
        answer = self.ask("Où en est ma pension ?")
        self.assertEqual(answer["intent"], "pension")
        self.assertIn("n'est pas activé", answer["text"])

    def test_resume_et_incompris_sans_invention(self):
        summary = self.ask("Fais-moi un résumé du ménage")
        self.assertEqual(summary["intent"], "resume")
        unknown = self.ask("Zqxjkvb blorp ?")
        self.assertEqual(unknown["intent"], "incompris")
        self.assertIn("plutôt qu'inventer", unknown["text"])

    def test_aucun_appel_reseau_dans_le_moteur(self):
        source = (Path(__file__).resolve().parent.parent
                  / "plugins" / "milow" / "engine.py").read_text(
                      encoding="utf-8")
        for forbidden in ("urllib", "requests.", "http.client", "socket"):
            self.assertNotIn(forbidden, source)
        routes = (Path(__file__).resolve().parent.parent
                  / "plugins" / "milow" / "routes.py").read_text(
                      encoding="utf-8")
        for forbidden in ("urllib", "requests.", "http.client", "socket"):
            self.assertNotIn(forbidden, routes)


class MilowModuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            for table in ("milow_messages", "milow_settings",
                          "allocations", "transactions",
                          "savings_accounts", "members", "loans",
                          "app_settings"):
                db.execute(f"DELETE FROM {table}")
            db.execute(
                "INSERT INTO members(id, name, relationship, active) "
                "VALUES (1, 'Camille Renard', 'Conjoint(e)', 1)")
            db.execute(
                "INSERT INTO savings_accounts(id, name, bank, account_type, "
                "balance, active) VALUES (1, 'Courant fictif', 'Banque', "
                "'Compte courant', 1234.56, 1)")
            db.commit()

    def _enable(self, enabled=True, extra=None):
        payload = {"milow": enabled}
        if extra:
            payload.update(extra)
        response = self.client.put(
            "/api/settings", json={"modules_enabled": payload})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def test_registre_et_desactive_par_defaut(self):
        self.assertIn("milow", plugins.ALLOWED_MODULES)
        settings = self.client.get("/api/settings").get_json()
        module = next(m for m in settings["modules"] if m["id"] == "milow")
        self.assertFalse(module["enabled"])
        self.assertTrue(module["loaded"])
        blocked = self.client.post(
            "/api/modules/milow/ask", json={"question": "Solde ?"})
        self.assertEqual(blocked.status_code, 403)
        self.assertTrue(blocked.get_json()["module_disabled"])
        self.assertEqual(
            self.client.get("/api/modules/milow/view").status_code, 403)

    def test_ask_lecture_seule_et_historique_isole(self):
        self._enable(True)
        before = self.client.get("/api/settings").status_code
        response = self.client.post(
            "/api/modules/milow/ask",
            json={"question": "Quel est le solde total de nos comptes ?"})
        self.assertEqual(response.status_code, 200)
        answer = response.get_json()["answer"]
        self.assertIn("1 234,56 €", answer["text"])
        self.assertTrue(answer["read_only"])
        with budget_app.connect_db() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM transactions").fetchone()[0]
            history = db.execute(
                "SELECT COUNT(*) FROM milow_messages "
                "WHERE household_id = 'default'").fetchone()[0]
        self.assertEqual(count, 0)  # aucune écriture ménage
        self.assertEqual(history, 2)
        self.assertEqual(before, 200)

    def test_fragment_et_script_integres(self):
        self._enable(True)
        fragment = self.client.get("/api/modules/milow/view")
        self.assertEqual(fragment.status_code, 200)
        html = fragment.get_data(as_text=True)
        self.assertIn('data-module-view="milow"', html)
        self.assertNotIn("<html", html)
        script = self.client.get("/modules/milow/static/milow.js")
        self.assertEqual(script.status_code, 200)
        js = script.get_data(as_text=True)
        self.assertIn("GestiModules.register", js)
        self.assertIn("mountFloating", js)
        self.assertIn("aria-live", js)
        script.close()

    def test_avatar_image_exacte_animee(self):
        self._enable(True)
        fragment = self.client.get("/api/modules/milow/view")
        html = fragment.get_data(as_text=True)
        self.assertIn("/modules/milow/assets/milow.webp", html)
        self.assertIn("milow-idle.webm", html)
        self.assertIn("milow-idle.mp4", html)
        self.assertIn("autoplay muted loop playsinline", html)
        script = self.client.get("/modules/milow/static/milow.js")
        js = script.get_data(as_text=True)
        script.close()
        self.assertIn("milow-working", js)
        self.assertIn("prefers-reduced-motion", js)
        self.assertNotIn("AVATAR_SVG", js)
        import hashlib

        from plugins.milow import assets as milow_assets

        for name, (mime, size, sha256) in milow_assets.ASSETS.items():
            asset = self.client.get(f"/modules/milow/assets/{name}")
            self.assertEqual(asset.status_code, 200, name)
            self.assertEqual(asset.mimetype, mime, name)
            self.assertEqual(len(asset.data), size, name)
            self.assertEqual(hashlib.sha256(asset.data).hexdigest(),
                             sha256, name)
            asset.close()
        self.assertEqual(
            self.client.get("/modules/milow/assets/inconnu.webp")
            .status_code, 404)

    def test_export_pdf_recalcule(self):
        self._enable(True)
        response = self.client.post(
            "/api/modules/milow/export-pdf",
            json={"question": "Fais-moi un résumé du ménage"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data.startswith(b"%PDF-"))
        self.assertIn("milow-rapport.pdf",
                      response.headers.get("Content-Disposition", ""))

    def test_cle_api_jamais_stockee(self):
        self._enable(True)
        response = self.client.put(
            "/api/modules/milow/settings",
            json={"provider": "external", "api_key": "secret-fictif"})
        self.assertEqual(response.status_code, 400)
        with budget_app.connect_db() as db:
            rows = db.execute(
                "SELECT COUNT(*) FROM milow_settings").fetchone()[0]
        self.assertEqual(rows, 0)

    def test_demo_lecture_seule_sans_persistance(self):
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            response = self.client.post(
                "/api/modules/milow/ask",
                json={"question": "Qui compose le ménage ?"})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.get_json()["answer"]["demo_mode"])
            with budget_app.connect_db() as db:
                history = db.execute(
                    "SELECT COUNT(*) FROM milow_messages").fetchone()[0]
            self.assertEqual(history, 0)
            settings = self.client.put(
                "/api/modules/milow/settings", json={"provider": "local"})
            self.assertEqual(settings.status_code, 403)
        finally:
            budget_app.app.config.update(DEMO_MODE=False)


if __name__ == "__main__":
    unittest.main()
