"""Milow : lecture seule, avatar fondu, chat tactile, mémoire consentie."""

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
        "identity": {
            "email": "camille@exemple.be", "method": "google",
            "role": "gestionnaire", "household_label": "Foyer Renard",
            "linked_member": None, "memories": [],
            "discovery_enabled": True, "demo": False,
        },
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

    def test_identite_sans_membre_lie_puis_lie(self):
        answer = self.ask("Qui suis-je ?")
        self.assertEqual(answer["intent"], "identite")
        self.assertIn("camille@exemple.be", answer["text"])
        self.assertIn("Foyer Renard", answer["text"])
        self.assertIn("Je ne sais pas encore", answer["text"])
        self.data["identity"]["linked_member"] = {
            "id": 1, "name": "Camille Renard",
            "relationship": "Conjoint(e)"}
        linked = self.ask("Comment je m'appelle ?")
        self.assertIn("vous êtes Camille Renard", linked["text"])

    def test_souvenir_explicite_proposition_et_sensible(self):
        explicit = self.ask("Souviens-toi que je préfère les tableaux")
        self.assertEqual(explicit["action"]["type"], "remember")
        self.assertEqual(explicit["action"]["text"],
                         "je préfère les tableaux")
        proposal = self.ask("Je préfère les graphiques")
        self.assertIsNone(proposal["action"])
        self.assertTrue(proposal["proposal"]["requires_confirmation"])
        sensitive = self.ask(
            "Souviens-toi de mon opinion politique fictive")
        self.assertIsNone(sensitive["action"])
        self.assertIn("sensible", sensitive["text"])

    def test_je_suis_membre_a_confirmer(self):
        answer = self.ask("Je suis Camille Renard")
        self.assertEqual(answer["proposal"]["kind"], "link_member")
        self.assertEqual(answer["proposal"]["payload"]["member_id"], 1)

    def test_memoire_et_oubli_a_confirmer(self):
        self.data["identity"]["memories"] = [{
            "id": 7, "text": "je préfère les tableaux",
            "source": "explicite", "created_at": "2026-12-30 10:00:00"}]
        memory = self.ask("Qu'est-ce que tu sais de moi ?")
        self.assertIn("je préfère les tableaux", str(memory["table"]))
        forget = self.ask("Oublie les tableaux")
        self.assertEqual(forget["proposal"]["kind"], "forget")
        self.assertEqual(forget["proposal"]["payload"]["memory_id"], 7)

    def test_deduction_prudente_et_suivi_unique(self):
        deduction = self.ask("Que déduis-tu de moi ?")
        self.assertEqual(deduction["intent"], "deduction")
        self.assertIn("pas comme des faits", deduction["text"])
        first = self.ask("Quel est le solde total de nos comptes ?")
        self.assertTrue(first["follow_up"])
        self.data["discovery_asked"] = True
        second = self.ask("Quel est le solde total de nos comptes ?")
        self.assertIsNone(second["follow_up"])


class MilowModuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        with budget_app.connect_db() as db:
            for table in ("milow_messages", "milow_settings",
                          "milow_memories", "milow_user_prefs",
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

    def test_avatar_image_exacte_fondue_sans_carre(self):
        self._enable(True)
        fragment = self.client.get("/api/modules/milow/view")
        html = fragment.get_data(as_text=True)
        self.assertIn("/modules/milow/assets/milow.webp", html)
        self.assertIn("milow-avatar-animated", html)
        self.assertNotIn("<video", html)
        self.assertNotIn("webm", html)
        self.assertNotIn("mp4", html)
        script = self.client.get("/modules/milow/static/milow.js")
        js = script.get_data(as_text=True)
        script.close()
        self.assertNotIn("video", js.lower())
        self.assertNotIn("webm", js)
        self.assertIn("milow-scroll-down", js)
        self.assertIn("nearBottom", js)
        self.assertIn("visualViewport", js)
        self.assertIn("data-milow-confirm", js)
        css = (Path(__file__).resolve().parent.parent
               / "static" / "css" / "app.css").read_text(encoding="utf-8")
        self.assertIn("@keyframes milow-float", css)
        self.assertIn("drop-shadow", css)
        self.assertIn("-webkit-overflow-scrolling:touch", css)
        self.assertIn("touch-action:pan-y", css)
        self.assertIn("overscroll-behavior:contain", css)
        import hashlib
        import io

        from PIL import Image

        from plugins.milow import assets as milow_assets

        self.assertEqual(list(milow_assets.ASSETS), ["milow.webp"])
        for name, (mime, size, sha256) in milow_assets.ASSETS.items():
            asset = self.client.get(f"/modules/milow/assets/{name}")
            self.assertEqual(asset.status_code, 200, name)
            self.assertEqual(asset.mimetype, mime, name)
            self.assertEqual(len(asset.data), size, name)
            self.assertEqual(hashlib.sha256(asset.data).hexdigest(),
                             sha256, name)
            image = Image.open(io.BytesIO(asset.data)).convert("RGBA")
            for corner in [(0, 0), (image.width - 1, 0),
                           (0, image.height - 1),
                           (image.width - 1, image.height - 1)]:
                self.assertEqual(image.getpixel(corner)[3], 0, corner)
            asset.close()
        self.assertEqual(
            self.client.get("/modules/milow/assets/milow-idle.webm")
            .status_code, 404)

    def test_identite_memoire_confirmation_et_isolation(self):
        self._enable(True)
        with self.client.session_transaction() as session:
            session["auth_user"] = {
                "method": "google", "email": "camille@exemple.be"}
            session["auth_role"] = "gestionnaire"
        identity = self.client.post(
            "/api/modules/milow/ask",
            json={"question": "Qui suis-je ?"}).get_json()["answer"]
        self.assertIn("camille@exemple.be", identity["text"])
        self.assertIn("Je ne sais pas encore", identity["text"])
        # Proposition seule : rien n'est retenu sans Oui.
        proposal = self.client.post(
            "/api/modules/milow/ask",
            json={"question": "Je préfère les graphiques"}
        ).get_json()["answer"]
        self.assertTrue(proposal["proposal"])
        with budget_app.connect_db() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM milow_memories").fetchone()[0], 0)
            # Souvenir d'un autre utilisateur et d'un autre foyer.
            db.execute(
                "INSERT INTO milow_memories(household_id, user_key, "
                "text) VALUES ('default', 'autre@exemple.be', "
                "'secret autre utilisateur')")
            db.execute(
                "INSERT INTO milow_memories(household_id, user_key, "
                "text) VALUES ('autre-foyer', 'camille@exemple.be', "
                "'secret autre foyer')")
            db.commit()
            other_id = db.execute(
                "SELECT id FROM milow_memories WHERE user_key = "
                "'autre@exemple.be'").fetchone()[0]
        confirmed = self.client.post(
            "/api/modules/milow/confirm",
            json={"action": proposal["proposal"]["payload"]})
        self.assertEqual(confirmed.status_code, 200)
        memories = confirmed.get_json()["memories"]
        self.assertEqual(len(memories), 1)
        self.assertNotIn("secret", str(memories))
        # Suppression du souvenir d'autrui refusée.
        refused = self.client.delete(
            f"/api/modules/milow/memories/{other_id}")
        self.assertEqual(refused.status_code, 404)
        # Souvenir explicite + lien membre confirmé.
        self.client.post(
            "/api/modules/milow/ask",
            json={"question": "Souviens-toi que je préfère les tableaux"})
        link = self.client.post(
            "/api/modules/milow/ask",
            json={"question": "Je suis Camille Renard"}
        ).get_json()["answer"]
        self.assertEqual(self.client.post(
            "/api/modules/milow/confirm",
            json={"action": link["proposal"]["payload"]}
        ).status_code, 200)
        known = self.client.post(
            "/api/modules/milow/ask",
            json={"question": "Qu'est-ce que tu sais de moi ?"}
        ).get_json()["answer"]
        self.assertIn("Camille Renard", known["text"])
        self.assertIn("tableaux", str(known["table"]))
        summary = self.client.get("/api/modules/milow/summary").get_json()
        self.assertEqual(len(summary["memories"]), 2)
        self.assertEqual(
            summary["identity"]["linked_member"]["name"],
            "Camille Renard")
        # Découverte désactivable, tout oublier.
        self.client.put("/api/modules/milow/prefs",
                        json={"discovery_enabled": False})
        summary = self.client.get("/api/modules/milow/summary").get_json()
        self.assertFalse(summary["identity"]["discovery_enabled"])
        cleared = self.client.delete("/api/modules/milow/memories")
        self.assertEqual(cleared.get_json()["memories"], [])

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
            summary = self.client.get(
                "/api/modules/milow/summary").get_json()
            self.assertIn("fictif", str(summary["memories"]))
            confirm = self.client.post(
                "/api/modules/milow/confirm",
                json={"action": {"type": "remember", "text": "test"}})
            self.assertEqual(confirm.status_code, 403)
            with budget_app.connect_db() as db:
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM milow_memories"
                ).fetchone()[0], 0)
        finally:
            budget_app.app.config.update(DEMO_MODE=False)


if __name__ == "__main__":
    unittest.main()
