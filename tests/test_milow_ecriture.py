"""Milow écriture confirmée (§7.7) : carte, confirmation, audit, annulation.

Périmètre sûr v1 uniquement : opération simple, plan d'entretien
fait, note ou échéance. Rien n'est écrit sans confirmation
explicite ; suppression, solde et transfert sont refusés ; la démo
est fictive ; isolation foyer + utilisateur ; annulations tracées.
Données entièrement fictives.
"""

import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault(
    "GESTIMENAGE_DB",
    str(Path(TEMP_DIR.name) / "test-milow-ecriture.sqlite3"))

import app as budget_app
from plugins.milow import writes


def fictitious_options():
    return {
        "categories": {
            "expense": ["Courses", "Logement", "À classer"],
            "income": ["Salaire", "Prime", "À classer"],
        },
        "accounts": [{"id": 1, "name": "Compte courant fictif"}],
        "default_account_id": 1,
        "members": [{"id": 1, "name": "Camille Renard"},
                    {"id": 2, "name": "Thomas Renard"}],
        "linked_member_name": "Camille Renard",
        "plans": [
            {"id": 3, "module_id": "entretien_maison",
             "module_label": "Entretien maison",
             "label": "Entretien annuel", "target": "Chaudière",
             "provider": "Chauffagiste fictif",
             "estimated_cost": 120.0},
            {"id": 4, "module_id": "jardin",
             "module_label": "Jardin", "label": "Taille de printemps",
             "target": "Haie du fond", "provider": "",
             "estimated_cost": 0.0},
        ],
        "pilotage_enabled": True,
        "recent_operations": [],
    }


class MilowWriteParserTests(unittest.TestCase):
    def setUp(self):
        self.options = fictitious_options()
        self.today = date(2027, 1, 1)

    def parse(self, question):
        return writes.parse_write_request(
            question, self.options, today=self.today)

    def test_operation_simple_carte_exacte(self):
        result = self.parse("Ajoute une dépense de 42,50 € courses")
        self.assertEqual(result["kind"], "proposal")
        write = result["write"]
        self.assertEqual(write["type"], "operation")
        self.assertEqual(write["kind"], "expense")
        self.assertEqual(write["amount"], 42.50)
        self.assertEqual(write["label"], "Courses")
        self.assertEqual(write["category"], "Courses")
        self.assertEqual(write["member"], "Camille Renard")
        self.assertEqual(write["account_id"], 1)
        names = [f["name"] for f in result["fields"]]
        self.assertEqual(names, ["kind", "label", "amount", "date",
                                 "category", "member", "account_id"])
        self.assertIn("42,50 €", writes.describe_write(write))

    def test_recette_hier_et_membre_explicite(self):
        result = self.parse(
            "Encode un revenu de 100 € prime hier pour Thomas Renard")
        write = result["write"]
        self.assertEqual(write["kind"], "income")
        self.assertEqual(write["date"], "2026-12-31")
        self.assertEqual(write["member"], "Thomas Renard")

    def test_montant_manquant_clarification_sans_ecriture(self):
        result = self.parse("Ajoute une dépense courses")
        self.assertEqual(result["kind"], "clarification")
        self.assertIn("Rien n'a été écrit", result["text"])

    def test_doublon_probable_signale_sur_la_carte(self):
        self.options["recent_operations"] = [
            {"date": "2026-12-30", "kind": "expense",
             "label": "Courses", "amount": 42.50}]
        result = self.parse("Ajoute une dépense de 42,50 € courses")
        self.assertTrue(any("doublon" in w
                            for w in result["warnings"]))

    def test_plan_fait_et_ambiguite(self):
        result = self.parse("Marque l'entretien chaudière fait")
        self.assertEqual(result["write"]["type"], "plan_fait")
        self.assertEqual(result["write"]["plan_id"], 3)
        self.assertEqual(result["write"]["cost"], 120.0)
        unknown = self.parse("Marque le plan piscine fait")
        self.assertEqual(unknown["kind"], "clarification")

    def test_note_et_echeance(self):
        note = self.parse("Ajoute une note : penser au cadeau")
        self.assertEqual(note["write"]["type"], "note_echeance")
        self.assertEqual(note["write"]["due_date"], "")
        due = self.parse(
            "Ajoute une échéance contrôle technique le 15 mars")
        self.assertEqual(due["write"]["title"], "Contrôle technique")
        self.assertEqual(due["write"]["due_date"], "2027-03-15")
        self.options["pilotage_enabled"] = False
        blocked = self.parse("Ajoute une note : penser au cadeau")
        self.assertEqual(blocked["kind"], "clarification")
        self.assertIn("Pilotage", blocked["text"])

    def test_hors_perimetre_refuse(self):
        for question in (
                "Supprime l'opération courses",
                "Mets le solde du compte à 1 000 €",
                "Ajoute un transfert de 200 € vers l'épargne",
                "Crée une récurrence de 50 € chaque mois",
                "Modifie le montant de l'opération courses",
                "Envoie un mail au bailleur"):
            result = self.parse(question)
            self.assertIsNotNone(result, question)
            self.assertEqual(result["kind"], "refused", question)

    def test_question_lecture_pas_une_ecriture(self):
        self.assertIsNone(
            self.parse("Combien avons-nous dépensé ce mois-ci ?"))
        self.assertIsNone(
            self.parse("Quel est le solde total de nos comptes ?"))


class MilowWriteRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False,
                                     DEMO_MODE=False)
        with budget_app.connect_db() as db:
            for table in ("milow_write_proposals", "milow_messages",
                          "milow_memories", "milow_user_prefs",
                          "allocations", "transactions",
                          "savings_accounts", "members", "loans",
                          "app_settings", "audit_log",
                          "transversal_checklist_items",
                          "entretien_maison_plans",
                          "entretien_maison_realisations"):
                db.execute(f"DELETE FROM {table}")
            db.execute(
                "INSERT INTO members(id, name, relationship, active) "
                "VALUES (1, 'Camille Renard', 'Conjoint(e)', 1)")
            db.execute(
                "INSERT INTO savings_accounts(id, name, bank, "
                "account_type, balance, active, operations_account, "
                "default_operations_account) VALUES (1, "
                "'Courant fictif', 'Banque fictive', "
                "'Compte courant', 1234.56, 1, 1, 1)")
            db.execute(
                "INSERT INTO entretien_maison_plans(id, household_id, "
                "label, target, category, mode, interval_value, "
                "interval_unit, estimated_cost, provider, active) "
                "VALUES (3, 'default', 'Entretien annuel', "
                "'Chaudière', 'chauffage', 'intervalle', 12, 'mois', "
                "120, 'Chauffagiste fictif', 1)")
            db.commit()
        self.client.put("/api/settings", json={"modules_enabled": {
            "milow": True, "pilotage": True,
            "entretien_maison": True}})

    def ask(self, question):
        response = self.client.post(
            "/api/modules/milow/ask", json={"question": question})
        self.assertEqual(response.status_code, 200)
        return response.get_json()["answer"]

    def count(self, table):
        with budget_app.connect_db() as db:
            return db.execute(
                f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def audit_rows(self):
        with budget_app.connect_db() as db:
            return [dict(row) for row in db.execute(
                "SELECT domain, action, object_type, origin "
                "FROM audit_log ORDER BY id")]

    def test_operation_confirmee_journalisee_annulable(self):
        answer = self.ask("Ajoute une dépense de 42,50 € courses")
        proposal = answer["write_proposal"]
        self.assertEqual(answer["avatar_state"], "question")
        self.assertFalse(answer["read_only"])
        # Rien d'écrit avant confirmation.
        self.assertEqual(self.count("transactions"), 0)
        confirmed = self.client.post(
            f"/api/modules/milow/write/{proposal['id']}/confirm",
            json={"fields": {"amount": 43.00}})
        self.assertEqual(confirmed.status_code, 200)
        result = confirmed.get_json()["result"]
        self.assertEqual(result["amount"], 43.00)  # correction carte
        self.assertEqual(self.count("transactions"), 1)
        # Solde du compte inchangé : opération simple, pas un transfert.
        with budget_app.connect_db() as db:
            balance = db.execute(
                "SELECT balance FROM savings_accounts WHERE id=1"
            ).fetchone()[0]
        self.assertEqual(balance, 1234.56)
        rows = self.audit_rows()
        self.assertEqual(rows[-1]["domain"], "operations")
        self.assertEqual(rows[-1]["action"], "creation")
        self.assertEqual(rows[-1]["origin"], "milow")
        # Double confirmation refusée, pas de doublon.
        again = self.client.post(
            f"/api/modules/milow/write/{proposal['id']}/confirm",
            json={"fields": {}})
        self.assertEqual(again.status_code, 409)
        self.assertEqual(self.count("transactions"), 1)
        # Annulation tracée.
        undone = self.client.post(
            f"/api/modules/milow/write/{proposal['id']}/undo",
            json={})
        self.assertEqual(undone.status_code, 200)
        self.assertEqual(self.count("transactions"), 0)
        self.assertEqual(self.audit_rows()[-1]["action"], "annulation")
        self.assertEqual(self.audit_rows()[-1]["origin"], "milow")

    def test_annulation_proposition_tracee_sans_ecriture(self):
        answer = self.ask("Ajoute une dépense de 10 € courses")
        proposal = answer["write_proposal"]
        cancelled = self.client.post(
            f"/api/modules/milow/write/{proposal['id']}/cancel",
            json={})
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(self.count("transactions"), 0)
        rows = self.audit_rows()
        self.assertEqual(rows[-1]["action"], "annulation_proposition")
        self.assertEqual(rows[-1]["origin"], "milow")

    def test_plan_fait_et_note_echeance(self):
        answer = self.ask("Marque l'entretien chaudière fait")
        proposal = answer["write_proposal"]
        self.assertEqual(proposal["type"], "plan_fait")
        self.assertEqual(
            self.count("entretien_maison_realisations"), 0)
        confirmed = self.client.post(
            f"/api/modules/milow/write/{proposal['id']}/confirm",
            json={"fields": {}})
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(
            self.count("entretien_maison_realisations"), 1)
        undone = self.client.post(
            f"/api/modules/milow/write/{proposal['id']}/undo", json={})
        self.assertEqual(undone.status_code, 200)
        self.assertEqual(
            self.count("entretien_maison_realisations"), 0)

        answer = self.ask(
            "Ajoute une échéance contrôle technique le 15 mars")
        proposal = answer["write_proposal"]
        self.assertEqual(proposal["type"], "note_echeance")
        confirmed = self.client.post(
            f"/api/modules/milow/write/{proposal['id']}/confirm",
            json={"fields": {}})
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(
            self.count("transversal_checklist_items"), 1)
        undone = self.client.post(
            f"/api/modules/milow/write/{proposal['id']}/undo", json={})
        self.assertEqual(undone.status_code, 200)
        self.assertEqual(
            self.count("transversal_checklist_items"), 0)
        actions = [row["action"] for row in self.audit_rows()]
        self.assertEqual(actions.count("annulation"), 2)

    def test_refus_hors_perimetre_sans_proposition(self):
        for question in ("Supprime l'opération courses",
                         "Mets le solde du compte à 1 000 €",
                         "Ajoute un transfert de 200 € vers l'épargne"):
            answer = self.ask(question)
            self.assertIsNone(answer["write_proposal"], question)
            self.assertIn("refused", answer["intent"], question)
        self.assertEqual(self.count("milow_write_proposals"), 0)
        self.assertEqual(self.count("transactions"), 0)

    def test_isolation_utilisateur_et_expiration(self):
        answer = self.ask("Ajoute une dépense de 10 € courses")
        proposal_id = answer["write_proposal"]["id"]
        with self.client.session_transaction() as session:
            session["auth_user"] = {
                "method": "google", "email": "autre@exemple.be"}
        refused = self.client.post(
            f"/api/modules/milow/write/{proposal_id}/confirm",
            json={"fields": {}})
        self.assertEqual(refused.status_code, 404)
        self.assertEqual(self.count("transactions"), 0)
        with self.client.session_transaction() as session:
            session.clear()
        with budget_app.connect_db() as db:
            db.execute(
                "UPDATE milow_write_proposals "
                "SET expires_at=datetime('now', '-1 minute') "
                "WHERE id=?", (proposal_id,))
            db.commit()
        expired = self.client.post(
            f"/api/modules/milow/write/{proposal_id}/confirm",
            json={"fields": {}})
        self.assertEqual(expired.status_code, 409)
        self.assertEqual(self.count("transactions"), 0)

    def test_categorie_invalide_refusee_a_la_confirmation(self):
        answer = self.ask("Ajoute une dépense de 10 € courses")
        proposal_id = answer["write_proposal"]["id"]
        refused = self.client.post(
            f"/api/modules/milow/write/{proposal_id}/confirm",
            json={"fields": {"category": "Catégorie inventée"}})
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(self.count("transactions"), 0)

    def test_demo_carte_fictive_sans_ecriture(self):
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            answer = self.ask("Ajoute une dépense de 42,50 € courses")
            proposal = answer["write_proposal"]
            self.assertEqual(proposal["id"], "demo")
            self.assertTrue(proposal["demo"])
            self.assertEqual(self.count("milow_write_proposals"), 0)
            self.assertEqual(self.count("transactions"), 0)
            blocked = self.client.post(
                "/api/modules/milow/write/1/confirm",
                json={"fields": {}})
            self.assertEqual(blocked.status_code, 403)
            self.assertTrue(blocked.get_json()["demo_readonly"])
        finally:
            budget_app.app.config.update(DEMO_MODE=False)

    def test_carte_tactile_dans_le_script_et_css(self):
        script = self.client.get("/modules/milow/static/milow.js")
        js = script.get_data(as_text=True)
        script.close()
        self.assertIn("milow-write-card", js)
        self.assertIn("data-milow-write-confirm", js)
        self.assertIn("data-milow-write-undo", js)
        self.assertIn("proposal.demo", js)
        css = (Path(__file__).resolve().parent.parent
               / "static" / "css" / "app.css").read_text(
                   encoding="utf-8")
        self.assertIn(".milow-write-card", css)
        self.assertIn("min-height:48px", css)
        self.assertIn("min-height:44px", css)


if __name__ == "__main__":
    unittest.main()
