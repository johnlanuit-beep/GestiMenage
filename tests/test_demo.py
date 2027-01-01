"""Mode démo public : base fictive isolée, lecture seule de bout en bout.

Le mode démo se décide au démarrage (variables d'environnement lues à l'import de
`app.py`) : la vérification est donc menée dans un sous-processus, sur une base démo
temporaire, par la sonde `tests/demo_probe.py` qui rend un rapport JSON.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROBE = Path(__file__).resolve().parent / "demo_probe.py"


class DemoModeTests(unittest.TestCase):
    """Une seule sonde : le scénario complet (démarrage, connexion invité, verrous)."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.demo_db = Path(cls.temp.name) / "demo.sqlite3"
        env = dict(os.environ)
        env["GESTIMENAGE_DEMO"] = "1"
        env["GESTIMENAGE_DEMO_DB"] = str(cls.demo_db)
        # Même dans une instance réelle, ces deux variables ne doivent pas être prises en compte.
        env["GESTIMENAGE_DB"] = str(Path(cls.temp.name) / "reelle-ne-doit-pas-etre-touchee.sqlite3")
        env["GESTIMENAGE_AUTH"] = "off"
        # Adresse de l'instance réelle : proposée en lien discret depuis l'écran de démo.
        env["GESTIMENAGE_PROD_URL"] = "http://127.0.0.1:5055/login"
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONIOENCODING"] = "utf-8"
        process = subprocess.run(
            [sys.executable, str(PROBE)], cwd=str(ROOT), env=env,
            capture_output=True, text=True, encoding="utf-8",
        )
        cls.stdout = process.stdout
        cls.stderr = process.stderr
        cls.returncode = process.returncode
        cls.data = None
        for line in reversed((process.stdout or "").splitlines()):
            line = line.strip()
            if line.startswith("{"):
                cls.data = json.loads(line)
                break

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.assertEqual(self.returncode, 0, f"La sonde a échoué :\n{self.stderr}\n{self.stdout}")
        self.assertIsNotNone(self.data, f"Rapport JSON introuvable :\n{self.stdout}\n{self.stderr}")

    def test_base_demo_est_dediee_et_verrouillee(self):
        self.assertTrue(self.data["demo_mode"])
        self.assertTrue(self.data["db_readonly"], "La base démo doit être ouverte en lecture seule")
        self.assertTrue(self.data["auth_required"], "La connexion invitée reste exigée en démo")
        self.assertEqual(Path(self.data["db_path"]).resolve(), self.demo_db.resolve(),
                         "GESTIMENAGE_DB ne doit jamais être utilisé en mode démo")
        self.assertTrue(self.data["sqlite_write"].startswith("refusee"),
                        f"SQLite doit refuser l'écriture : {self.data['sqlite_write']}")

    def test_jeu_de_donnees_complet_et_coherent(self):
        counts = self.data["counts"]
        self.assertGreaterEqual(counts["members"], 4)
        self.assertGreaterEqual(counts["savings_accounts"], 10)
        self.assertGreaterEqual(counts["properties"], 2)
        self.assertGreaterEqual(counts["property_tenancies"], 2)
        self.assertGreaterEqual(counts["loans"], 3)
        self.assertGreater(counts["loan_payments"], 50)
        self.assertGreater(counts["transactions"], 200)
        self.assertGreaterEqual(counts["household_projects"], 8)
        self.assertGreater(counts["project_steps"], 10)
        self.assertGreaterEqual(counts["trips"], 4)
        self.assertGreater(counts["rent_payments"], 10)
        self.assertGreaterEqual(counts["recurring"], 8)
        self.assertGreaterEqual(counts["month_balances"], 12)
        self.assertGreaterEqual(counts["household_pets"], 5)
        self.assertGreaterEqual(counts["health_practitioners"], 4)
        self.assertGreaterEqual(counts["health_records"], 10)
        self.assertGreaterEqual(counts["insurance_companies"], 3)
        self.assertGreaterEqual(counts["insurance_policies"], 8)
        self.assertGreaterEqual(counts["insurance_policy_history"], 8)
        self.assertGreaterEqual(counts["leisure_activities"], 7)
        self.assertGreaterEqual(counts["leisure_history"], 5)
        self.assertGreaterEqual(counts["household_events"], 8)
        self.assertEqual(self.data["seed_version"], 12)
        # Le mois budgétaire en cours ne doit pas être vide : c'est le premier écran vu.
        self.assertGreater(self.data["months_with_operations"], 18)
        self.assertGreater(self.data["current_period_ops"], 0,
                           f"Aucune opération sur le mois en cours ({self.data['current_period']})")

    def test_ecran_de_connexion_demo_sans_mot_de_passe(self):
        page = self.data["login_page"]
        self.assertTrue(page["demo_badge"], "Le bouton « Découvrir la démo » doit être proposé")
        self.assertTrue(page["demo_title"], "Le titre de l'onglet doit annoncer la démo")
        self.assertFalse(page["password_field"], "Pas de formulaire mot de passe en démo")
        self.assertFalse(page["setup_field"], "Pas de création de mot de passe en démo")
        self.assertTrue(page["csrf"])
        # L'accès gestionnaire reste sur l'instance de production, signalé par un lien.
        self.assertEqual(page["prod_link"], "http://127.0.0.1:5055/login")
        self.assertTrue(page["prod_hint"], "L'écran de démo doit renvoyer vers l'instance de production")
        self.assertEqual(self.data["root_before_login"]["status"], 302)
        self.assertIn("/login", self.data["root_before_login"]["location"])
        self.assertEqual(self.data["api_before_login"]["status"], 401)
        self.assertEqual(self.data["guest_login"]["status"], 302)
        self.assertEqual(self.data["guest_login"]["location"], "/")

    def test_tous_les_ecrans_sont_consultables(self):
        auth = self.data["bootstrap"]["auth"]
        self.assertEqual(self.data["bootstrap"]["status"], 200)
        self.assertEqual(auth["method"], "demo")
        self.assertEqual(auth["email"], "Ghest", "Le login de démonstration doit être « Ghest »")
        self.assertTrue(auth["demo"])
        self.assertTrue(auth["read_only"])
        self.assertGreaterEqual(self.data["bootstrap"]["members"], 4)
        self.assertEqual(self.data["projects"]["status"], 200)
        self.assertGreaterEqual(self.data["projects"]["count"], 8)
        self.assertEqual(self.data["trips"]["status"], 200)
        self.assertGreaterEqual(self.data["trips"]["count"], 4)
        self.assertGreaterEqual(self.data["loans"]["count"], 3)
        self.assertGreaterEqual(self.data["properties"]["count"], 2)
        self.assertGreaterEqual(self.data["recurring"]["count"], 8)
        self.assertEqual(self.data["transactions_current_period"]["status"], 200)
        self.assertGreater(self.data["transactions_current_period"]["count"], 0)
        self.assertEqual(self.data["dashboard"]["status"], 200)
        # Toutes les sections latérales sont activées dans la démo.
        self.assertEqual(self.data["settings"]["sidebar_options"],
                         {"emprunts": True, "assurances": True, "projets": True,
                          "voyages": True, "loisirs": True, "sante": True})
        # Animaux, praticiens et suivi médical sont alimentés.
        self.assertEqual(self.data["pets"]["status"], 200)
        self.assertGreaterEqual(self.data["pets"]["count"], 5)
        self.assertEqual(self.data["health_practitioners"]["status"], 200)
        self.assertGreaterEqual(self.data["health_practitioners"]["count"], 4)
        self.assertEqual(self.data["health_records"]["status"], 200)
        self.assertGreaterEqual(self.data["health_records"]["count"], 10)
        # Assurances, loisirs et évènements de vie du foyer sont alimentés.
        self.assertEqual(self.data["insurance_companies"]["status"], 200)
        self.assertGreaterEqual(self.data["insurance_companies"]["count"], 3)
        self.assertEqual(self.data["insurance_policies"]["status"], 200)
        self.assertGreaterEqual(self.data["insurance_policies"]["count"], 8)
        self.assertEqual(self.data["insurance_overview"]["status"], 200)
        self.assertEqual(self.data["leisures"]["status"], 200)
        self.assertGreaterEqual(self.data["leisures"]["count"], 7)
        self.assertEqual(self.data["leisure_overview"]["status"], 200)
        self.assertEqual(self.data["household_events"]["status"], 200)
        self.assertGreaterEqual(self.data["household_events"]["count"], 8)
        # Sauvegarde : état consultable, mais désactivée dans la démo (aucune copie, aucun téléchargement).
        self.assertEqual(self.data["backup"]["status"], 200)
        self.assertFalse(self.data["backup"]["enabled"])
        self.assertTrue(self.data["backup"]["demo"])
        self.assertEqual(self.data["backup"]["count"], 0)
        self.assertEqual(self.data["backup_download"]["status"], 403)
        self.assertTrue(self.data["backup_download"]["demo_readonly"])
        # Alertes système consultables ; la démo n’expose pas d’alerte de sauvegarde.
        self.assertEqual(self.data["alerts"]["status"], 200)
        self.assertFalse(self.data["alerts"]["backup_alert"])
        self.assertEqual(self.data["root_after_login"]["status"], 200)
        # Projets en démo : jalon clôturé définitivement visible avec
        # sa trace, acompte non verrouillé, réouverture refusée.
        jalons = self.data["projets_jalons"]
        self.assertEqual(jalons["status"], 200)
        self.assertTrue(jalons["closed"])
        self.assertEqual(jalons["closed"][0]["closed_label"],
                         "Clôturé définitivement")
        self.assertGreaterEqual(jalons["closed"][0]["history"], 1)
        self.assertTrue(jalons["acompte"])
        self.assertEqual(jalons["reopen_write"]["status"], 403)
        self.assertTrue(jalons["reopen_write"]["demo_readonly"])
        # Pointage en démo : jalon confirmé, rapprochées + pointées, écart
        # de 37,42 € construit, réouverture refusée (lecture seule).
        pointage = self.data["pointage"]
        self.assertEqual(pointage["status"], 200)
        self.assertGreaterEqual(pointage["accounts_with_confirmed_milestone"], 1)
        self.assertEqual(pointage["gap"], 37.42)
        self.assertGreater(pointage["counts"]["rapprochee"], 0)
        self.assertGreater(pointage["counts"]["pointee"], 0)
        self.assertEqual(pointage["reopen_write"]["status"], 403)
        self.assertTrue(pointage["reopen_write"]["demo_readonly"])

    def test_aucune_ecriture_n_est_possible(self):
        for name, outcome in self.data["writes"].items():
            with self.subTest(requete=name):
                self.assertEqual(outcome["status"], 403, f"{name} doit être refusé en mode démo")
                self.assertTrue(outcome["demo_readonly"], f"{name} doit signaler le mode lecture seule")
        self.assertEqual(self.data["post_page"]["status"], 302)
        self.assertIn("error=demo_readonly", self.data["post_page"]["location"])
        # Les données n'ont pas bougé et aucun mot de passe n'a été créé.
        unchanged = self.data["unchanged"]
        self.assertEqual(unchanged["members"], self.data["counts"]["members"])
        self.assertEqual(unchanged["household_projects"], self.data["counts"]["household_projects"])
        self.assertEqual(unchanged["trips"], self.data["counts"]["trips"])
        self.assertTrue(self.data["no_password_set"])

    def test_session_etrangere_refusee_et_deconnexion(self):
        forged = self.data["forged_password_session"]
        self.assertEqual(forged["status"], 401, "Une session « mot de passe » ne vaut rien en démo")
        self.assertTrue((forged["body"] or {}).get("auth_required"))
        self.assertEqual(self.data["logout"]["status"], 302)
        self.assertEqual(self.data["after_logout"]["status"], 401)
        self.assertFalse(self.data["after_logout"]["csrf"])


if __name__ == "__main__":
    unittest.main()
