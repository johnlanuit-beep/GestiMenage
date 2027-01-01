# -*- coding: utf-8 -*-
"""Santé / monitoring : réservé au super-admin, agrégats sans données perso."""
import os
import re
import tempfile
import unittest
from pathlib import Path

import app as budget_app
import monitoring
import tenancy


def _csrf(html: str) -> str:
    found = re.search(r'name="csrf_token" value="([^"]+)"', html)
    return found.group(1) if found else ""


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        dossier = Path(self.temp.name)
        self._env = {cle: os.environ.get(cle) for cle in
                     ("GESTIMENAGE_ANNUAIRE", "GESTIMENAGE_TICKETS", "GESTIMENAGE_BACKUP_DIR")}
        os.environ["GESTIMENAGE_ANNUAIRE"] = str(dossier / "annuaire.db")
        os.environ["GESTIMENAGE_TICKETS"] = str(dossier / "tickets.db")
        os.environ.pop("GESTIMENAGE_BACKUP_DIR", None)
        self._auth_avant = budget_app.app.config.get("AUTH_REQUIRED", True)
        budget_app.app.config["AUTH_REQUIRED"] = True
        budget_app.app.config.update(TESTING=True)
        self.addCleanup(self._restaurer)
        tenancy.societe_creer("dupont", "Famille Dupont")
        tenancy.societe_creer("lanuit", "Mon ménage")
        tenancy.compte_creer("dupont", "dupont@exemple.be", "mot-de-passe-dupont",
                             tenancy.ROLE_GESTIONNAIRE)
        tenancy.compte_creer("lanuit", "admin@exemple.be", "mot-de-passe-admin",
                             tenancy.ROLE_SUPER_ADMIN)
        for cle in ("dupont", "lanuit"):
            budget_app._init_client_db(cle)
        monitoring.reset_for_tests()

    def _restaurer(self):
        for cle, valeur in self._env.items():
            if valeur is None:
                os.environ.pop(cle, None)
            else:
                os.environ[cle] = valeur
        budget_app.app.config["AUTH_REQUIRED"] = self._auth_avant

    def client_connecte(self, email, password):
        client = budget_app.app.test_client()
        page = client.get("/login").get_data(as_text=True)
        reponse = client.post("/auth/login", data={
            "csrf_token": _csrf(page), "email": email, "password": password, "next": "/"})
        self.assertEqual(reponse.status_code, 302)
        return client

    def test_sante_reservee_super_admin(self):
        gestionnaire = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont")
        self.assertEqual(gestionnaire.get("/api/admin/sante").status_code, 403)
        self.assertEqual(gestionnaire.get("/api/admin/sante/rapport.md").status_code, 403)

        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        reponse = admin.get("/api/admin/sante")
        self.assertEqual(reponse.status_code, 200)
        rapport = reponse.get_json()
        self.assertGreater(rapport["code"]["total_lines"], 0)
        self.assertGreater(rapport["routes"]["total"], 0)
        self.assertIn("/api/admin", rapport["routes"]["by_domain"])
        self.assertTrue(any(item["id"] == "entretien" for item in rapport["plugins"]))
        self.assertEqual({item["cle"] for item in rapport["espaces"]}, {"dupont", "lanuit"})
        for espace in rapport["espaces"]:
            self.assertGreater(espace["database"]["bytes"], 0)
            self.assertIn("transactions", espace["database"]["tables"])
        # Temps de réponse mesurés pendant le test, agrégats seulement.
        self.assertGreater(rapport["timings"]["requests_total"], 0)
        self.assertNotIn("dupont@exemple.be", str(rapport["timings"]))
        self.assertIn("candidates", rapport["dead_code"])
        self.assertEqual(rapport["dead_code"]["removed"], [])

        export = admin.get("/api/admin/sante/rapport.md")
        self.assertEqual(export.status_code, 200)
        self.assertIn("attachment", export.headers.get("Content-Disposition", ""))
        texte = export.get_data(as_text=True)
        self.assertIn("rapport technique", texte)
        self.assertIn("Temps de réponse", texte)
        self.assertNotIn("mot-de-passe", texte)

    def test_agregats_et_erreurs_sans_donnees_personnelles(self):
        monitoring.record_request("/api/exemple", "GET", 200, 10)
        monitoring.record_request("/api/exemple", "GET", 500, 30)
        resume = monitoring.timings_summary()
        self.assertEqual(resume["requests_total"], 2)
        self.assertEqual(resume["median_ms"], 20.0)
        self.assertEqual(resume["recent_errors"][0]["status"], 500)
        self.assertEqual(set(resume["recent_errors"][0]), {"at", "route", "status"})

    def test_dockerfile_copie_monitoring(self):
        dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text(
            encoding="utf-8")
        self.assertIn("monitoring.py", dockerfile)


if __name__ == "__main__":
    unittest.main()
