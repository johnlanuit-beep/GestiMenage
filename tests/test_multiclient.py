# -*- coding: utf-8 -*-
"""Multi-clients : annuaire, espaces, rôles, demandes, support, aide et nouveautés.

Le multi-clients s’active dès qu’un annuaire existe. Les tests isolent donc
l’annuaire dans un dossier temporaire (variables GESTIMENAGE_ANNUAIRE et
GESTIMENAGE_TICKETS), sans toucher au fonctionnement mono-espace des autres
tests.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

import app as budget_app
import tenancy
import tickets as tickets_module
import versions as versions_module
import aide as aide_module


def _csrf(html: str) -> str:
    found = re.search(r'name="csrf_token" value="([^"]+)"', html)
    return found.group(1) if found else ""


class MultiClientTests(unittest.TestCase):
    """Deux espaces (dupont, martin) et un super-admin, dans un annuaire temporaire."""

    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        dossier = Path(self.temp.name)
        self.annuaire = dossier / "annuaire.db"
        self.tickets_db = dossier / "tickets.db"
        self._env = {cle: os.environ.get(cle) for cle in ("GESTIMENAGE_ANNUAIRE", "GESTIMENAGE_TICKETS",
                                                           "GESTIMENAGE_BACKUP_DIR")}
        os.environ["GESTIMENAGE_ANNUAIRE"] = str(self.annuaire)
        os.environ["GESTIMENAGE_TICKETS"] = str(self.tickets_db)
        os.environ.pop("GESTIMENAGE_BACKUP_DIR", None)
        # La garde d’authentification est nécessaire pour tester les rôles.
        self._auth_avant = budget_app.app.config.get("AUTH_REQUIRED", True)
        budget_app.app.config["AUTH_REQUIRED"] = True
        self.addCleanup(self._restaurer_env)

        # Espaces et comptes : deux clients + le super-admin (qui a son propre espace).
        tenancy.societe_creer("dupont", "Famille Dupont")
        tenancy.societe_creer("martin", "Famille Martin")
        tenancy.societe_creer("lanuit", "Mon ménage")
        tenancy.compte_creer("dupont", "dupont@exemple.be", "mot-de-passe-dupont", tenancy.ROLE_GESTIONNAIRE)
        tenancy.compte_creer("martin", "martin@exemple.be", "mot-de-passe-martin", tenancy.ROLE_GESTIONNAIRE)
        tenancy.compte_creer("lanuit", "admin@exemple.be", "mot-de-passe-admin", tenancy.ROLE_SUPER_ADMIN)
        for cle in ("dupont", "martin", "lanuit"):
            budget_app._init_client_db(cle)

    def _restaurer_env(self):
        for cle, valeur in self._env.items():
            if valeur is None:
                os.environ.pop(cle, None)
            else:
                os.environ[cle] = valeur
        budget_app.app.config["AUTH_REQUIRED"] = self._auth_avant

    # ---- Utilitaires -----------------------------------------------------

    def connecter(self, client, email, password):
        page = client.get("/login").get_data(as_text=True)
        return client.post("/auth/login", data={
            "csrf_token": _csrf(page), "email": email, "password": password, "next": "/",
        })

    def jeton(self, client):
        """Jeton CSRF de la page en cours : l’espace client, sinon l’administration."""
        for adresse in ("/", "/admin"):
            page = client.get(adresse).get_data(as_text=True)
            found = re.search(r'<meta name="csrf-token" content="([^"]+)">', page)
            if found:
                return found.group(1)
        return ""

    def client_connecte(self, email, password):
        client = budget_app.app.test_client()
        reponse = self.connecter(client, email, password)
        self.assertEqual(reponse.status_code, 302, f"Connexion de {email} : {reponse.status_code}")
        return client

    def entetes(self, client):
        return {"X-Gesti-CSRF": self.jeton(client)}

    # ---- Annuaire & sessions ---------------------------------------------

    def test_annuaire_creation_compte_et_session(self):
        self.assertTrue(tenancy.existe())
        self.assertEqual([item["cle"] for item in tenancy.societes_lister()],
                         ["dupont", "martin", "lanuit"])
        self.assertIsNone(tenancy.societe("clé invalide!"))
        # Un doublon d’e-mail est refusé ; un mot de passe court aussi.
        with self.assertRaises(tenancy.ErreurAnnuaire):
            tenancy.compte_creer("dupont", "dupont@exemple.be", "un-autre-mot-de-passe")
        with self.assertRaises(tenancy.ErreurAnnuaire):
            tenancy.compte_creer("dupont", "court@exemple.be", "trop-court")
        with self.assertRaises(tenancy.ErreurAnnuaire):
            tenancy.compte_creer("", "orphelin@exemple.be", "mot-de-passe-assez-long")
        # Le mot de passe est vérifié sur l’empreinte, jamais en clair.
        compte = tenancy.compte_par_email("dupont@exemple.be")
        self.assertTrue(tenancy.compte_verifier_mot_de_passe(compte, "mot-de-passe-dupont"))
        self.assertFalse(tenancy.compte_verifier_mot_de_passe(compte, "mauvais-mot-de-passe"))
        self.assertNotIn("password_hash", tenancy.compte(compte["id"]))
        # Session : création, validité, révocation.
        jeton = tenancy.session_creer(compte["id"])
        self.assertIsNotNone(tenancy.session_compte(jeton))
        tenancy.session_revoquer(jeton)
        self.assertIsNone(tenancy.session_compte(jeton))

    def test_connexion_refusee_mauvais_mot_de_passe_ou_compte_inconnu(self):
        client = budget_app.app.test_client()
        reponse = self.connecter(client, "dupont@exemple.be", "mauvais-mot-de-passe")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("error=password", reponse.headers.get("Location", ""))
        reponse = self.connecter(client, "inconnu@exemple.be", "mot-de-passe-dupont")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("error=password", reponse.headers.get("Location", ""))
        # Aucune session n’a été ouverte.
        self.assertEqual(client.get("/api/bootstrap").status_code, 401)

    def test_espace_suspendu_refuse_la_connexion_et_les_sessions(self):
        client = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont")
        self.assertEqual(client.get("/api/members").status_code, 200)
        tenancy.societe_statut("dupont", "suspendu")
        # La session en cours ne vaut plus rien : l’accès est refusé.
        self.assertEqual(client.get("/api/members").status_code, 401)
        # Et la connexion elle-même est refusée.
        autre = budget_app.app.test_client()
        reponse = self.connecter(autre, "dupont@exemple.be", "mot-de-passe-dupont")
        self.assertIn("error=suspendu", reponse.headers.get("Location", ""))
        tenancy.societe_statut("dupont", "actif")
        nouveau = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont")
        self.assertEqual(nouveau.get("/api/members").status_code, 200)

    # ---- Isolation des espaces -------------------------------------------

    def test_isolation_des_bases_entre_deux_espaces(self):
        # Dupont crée un membre et une opération.
        dupont = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont")
        entetes = self.entetes(dupont)
        cree = dupont.post("/api/members", json={"name": "Camille Dupont"}, headers=entetes)
        self.assertEqual(cree.status_code, 201)
        self.assertEqual(dupont.post("/api/transactions", json={
            "date": "2026-03-05", "kind": "expense", "label": "Courses Dupont", "amount": 75,
            "allocations": [{"category": "Courses", "amount": 75}],
        }, headers=entetes).status_code, 201)
        self.assertEqual([item["name"] for item in dupont.get("/api/members").get_json()], ["Camille Dupont"])

        # Martin voit SON espace : rien de Dupont.
        martin = self.client_connecte("martin@exemple.be", "mot-de-passe-martin")
        self.assertEqual(martin.get("/api/members").get_json(), [])
        self.assertEqual(martin.get("/api/transactions?year=2026&month=3").get_json(), [])
        self.assertEqual(martin.post("/api/members", json={"name": "Paul Martin"},
                                     headers=self.entetes(martin)).status_code, 201)
        self.assertEqual([item["name"] for item in martin.get("/api/members").get_json()], ["Paul Martin"])

        # Les bases sont deux fichiers distincts.
        self.assertNotEqual(Path(tenancy.chemin_base("dupont")), Path(tenancy.chemin_base("martin")))
        self.assertTrue(Path(tenancy.chemin_base("dupont")).exists())
        self.assertTrue(Path(tenancy.chemin_base("martin")).exists())
        # Dupont n’a pas été pollué par Martin.
        self.assertEqual([item["name"] for item in dupont.get("/api/members").get_json()], ["Camille Dupont"])

    def test_la_session_ne_donne_pas_acces_a_un_autre_espace(self):
        dupont = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont")
        # On force dans le cookie signé la clé d’un autre espace : la session devient invalide.
        with dupont.session_transaction() as sess:
            sess["tenant"] = "martin"
        self.assertEqual(dupont.get("/api/members").status_code, 401)

    def test_sauvegardes_par_espace(self):
        dupont = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont")
        cree = dupont.post("/api/backup", headers=self.entetes(dupont))
        self.assertEqual(cree.status_code, 201)
        creneau = dupont.get("/api/backup").get_json()
        self.assertIn(os.path.join("backups", "dupont"), creneau["dir"])
        self.assertEqual(creneau["count"], 1)
        # Martin ne voit pas la copie de Dupont.
        martin = self.client_connecte("martin@exemple.be", "mot-de-passe-martin")
        self.assertEqual(martin.get("/api/backup").get_json()["count"], 0)

    # ---- Rôles : super-admin et gestionnaire ----------------------------

    def test_super_admin_voit_administration_et_pas_l_inverse(self):
        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        # Connexion du super-admin : il arrive sur l’administration.
        page = admin.get("/admin")
        self.assertEqual(page.status_code, 200)
        contenu = page.get_data(as_text=True)
        self.assertIn('id="adminTabs"', contenu)
        self.assertIn("Tableau de bord", contenu)
        # Sans espace sélectionné, l’application cliente n’est pas ouverte...
        self.assertEqual(admin.get("/").status_code, 302)
        self.assertEqual(admin.get("/api/members").status_code, 403)
        # ... mais l’administration répond.
        self.assertEqual(admin.get("/api/admin/overview").status_code, 200)
        # Il peut ouvrir son propre espace ménage.
        entre = admin.post("/api/admin/entrer-espace", json={}, headers=self.entetes(admin))
        self.assertEqual(entre.status_code, 200)
        self.assertEqual(admin.get("/").status_code, 200)
        self.assertEqual(admin.get("/api/members").status_code, 200)

        # Un gestionnaire n’atteint jamais l’administration.
        dupont = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont")
        self.assertEqual(dupont.get("/admin").status_code, 302)
        self.assertEqual(dupont.get("/api/admin/overview").status_code, 403)
        self.assertEqual(dupont.get("/api/admin/espaces").status_code, 403)

    # ---- Administration : espaces, comptes, demandes --------------------

    def test_admin_cree_un_espace_et_son_compte(self):
        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        entetes = self.entetes(admin)
        reponse = admin.post("/api/admin/espaces", json={
            "cle": "durand", "nom": "Famille Durand", "email": "durand@exemple.be",
        }, headers=entetes)
        self.assertEqual(reponse.status_code, 201)
        cree = reponse.get_json()
        self.assertEqual(cree["societe"]["cle"], "durand")
        self.assertEqual(cree["compte"]["role"], "gestionnaire")
        self.assertTrue(cree["mot_de_passe"], "Un mot de passe provisoire doit être renvoyé")
        self.assertGreaterEqual(len(cree["mot_de_passe"]), 12)
        # La base de l’espace existe et contient les tables de l’application.
        self.assertTrue(Path(tenancy.chemin_base("durand")).exists())
        self.assertEqual(budget_app._backup_validate_source(Path(tenancy.chemin_base("durand")))["members"], 0)
        # Le gestionnaire se connecte avec le mot de passe provisoire.
        durand = self.client_connecte("durand@exemple.be", cree["mot_de_passe"])
        self.assertEqual(durand.get("/api/members").get_json(), [])
        # Suspension / réactivation, puis suppression confirmée par la clé.
        self.assertEqual(admin.post("/api/admin/espaces/durand/statut", json={"statut": "suspendu"},
                                    headers=entetes).status_code, 200)
        self.assertEqual(durand.get("/api/members").status_code, 401)
        self.assertEqual(admin.post("/api/admin/espaces/durand/statut", json={"statut": "actif"},
                                    headers=entetes).status_code, 200)
        self.assertEqual(admin.post("/api/admin/espaces/durand/supprimer", json={"confirmer": "autre"},
                                    headers=entetes).status_code, 400)
        supprime = admin.post("/api/admin/espaces/durand/supprimer", json={"confirmer": "durand"},
                              headers=entetes)
        self.assertEqual(supprime.status_code, 200)
        self.assertIsNone(tenancy.societe("durand"))
        # Les fichiers sont archivés, pas effacés.
        self.assertTrue(Path(supprime.get_json()["archive"]).exists())
        self.assertFalse(Path(tenancy.chemin_base("durand")).exists())

    def test_gestion_comptes_depuis_l_administration(self):
        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        entetes = self.entetes(admin)
        liste = admin.get("/api/admin/comptes").get_json()
        self.assertEqual(len(liste["comptes"]), 3)
        self.assertEqual(liste["comptes"][0].get("password_hash", None), None)
        # Création d’un second gestionnaire pour dupont.
        cree = admin.post("/api/admin/comptes", json={
            "role": "gestionnaire", "societe_cle": "dupont", "email": "dupont2@exemple.be",
        }, headers=entetes)
        self.assertEqual(cree.status_code, 201)
        mot_de_passe = cree.get_json()["mot_de_passe"]
        second = self.client_connecte("dupont2@exemple.be", mot_de_passe)
        self.assertEqual(second.get("/api/members").status_code, 200)
        # Désactivation : la session tombe et la connexion est refusée.
        identifiant = cree.get_json()["compte"]["id"]
        self.assertEqual(admin.post(f"/api/admin/comptes/{identifiant}/actif", json={"actif": False},
                                    headers=entetes).status_code, 200)
        self.assertEqual(second.get("/api/members").status_code, 401)
        refus = self.connecter(budget_app.app.test_client(), "dupont2@exemple.be", mot_de_passe)
        self.assertIn("error=password", refus.headers.get("Location", ""))
        # Réinitialisation du mot de passe : ses sessions existantes sont fermées.
        admin.post(f"/api/admin/comptes/{identifiant}/actif", json={"actif": True}, headers=entetes)
        reconnecte = self.client_connecte("dupont2@exemple.be", mot_de_passe)
        reset = admin.post(f"/api/admin/comptes/{identifiant}/mot-de-passe", json={}, headers=entetes)
        self.assertEqual(reset.status_code, 200)
        nouveau = reset.get_json()["mot_de_passe"]
        self.assertNotEqual(nouveau, mot_de_passe)
        self.assertEqual(reconnecte.get("/api/members").status_code, 401)
        self.assertEqual(self.client_connecte("dupont2@exemple.be", nouveau).get("/api/members").status_code, 200)

    def test_demande_d_espace_depuis_l_ecran_de_connexion(self):
        client = budget_app.app.test_client()
        page = client.get("/login").get_data(as_text=True)
        # L’écran de connexion multi montre l’e-mail, pas le mot de passe seul.
        self.assertIn('name="email"', page)
        self.assertIn("Demander un espace", page)
        self.assertIn("Se connecter avec Google", page)
        page_demande = client.get("/login?demande=1").get_data(as_text=True)
        self.assertIn('action="/auth/demande"', page_demande)
        reponse = client.post("/auth/demande", data={
            "csrf_token": _csrf(page_demande), "email": "nouveau@exemple.be", "nom": "Jean Nouveau",
            "foyer": "Famille Nouveau", "message": "Je souhaite suivre mon budget.",
        })
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("envoye=1", reponse.headers.get("Location", ""))
        demandes = tenancy.demandes_lister("attente")
        self.assertEqual(len(demandes), 1)
        self.assertEqual(demandes[0]["email"], "nouveau@exemple.be")
        # Une seconde demande en attente pour la même adresse est refusée.
        page_demande = client.get("/login?demande=1").get_data(as_text=True)
        seconde = client.post("/auth/demande", data={
            "csrf_token": _csrf(page_demande), "email": "nouveau@exemple.be", "foyer": "Famille Nouveau",
        })
        self.assertIn("error=demande_deja", seconde.headers.get("Location", ""))
        # La demande n’ouvre aucun accès tant qu’elle n’est pas acceptée.
        connexion = self.connecter(client, "nouveau@exemple.be", "un-mot-de-passe-quelconque")
        self.assertIn("error=password", connexion.headers.get("Location", ""))

        # L’éditeur accepte : l’espace et le compte sont créés.
        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        entetes = self.entetes(admin)
        liste = admin.get("/api/admin/demandes").get_json()["demandes"]
        self.assertEqual(liste[0]["statut"], "attente")
        decision = admin.post(f"/api/admin/demandes/{liste[0]['id']}/decision", json={
            "decision": "accepter", "cle": "nouveau", "nom": "Famille Nouveau",
        }, headers=entetes)
        self.assertEqual(decision.status_code, 201)
        self.assertEqual(decision.get_json()["societe"]["cle"], "nouveau")
        mot_de_passe = decision.get_json()["mot_de_passe"]
        self.assertTrue(tenancy.societe("nouveau"))
        # Le demandeur se connecte désormais.
        nouveau = self.client_connecte("nouveau@exemple.be", mot_de_passe)
        self.assertEqual(nouveau.get("/api/members").get_json(), [])
        self.assertEqual(tenancy.demandes_lister("attente"), [])

    def test_facturation_abonnement_et_versements(self):
        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        entetes = self.entetes(admin)
        enregistre = admin.post("/api/admin/espaces/dupont/abonnement", json={
            "formule": "Famille", "montant": 9.9, "cycle": "mensuel", "prochaine_echeance": "2027-01-15",
        }, headers=entetes)
        self.assertEqual(enregistre.status_code, 200)
        self.assertEqual(enregistre.get_json()["abonnement"]["montant"], 9.9)
        self.assertEqual(admin.post("/api/admin/espaces/dupont/abonnement", json={
            "formule": "x", "montant": -5, "cycle": "mensuel"}, headers=entetes).status_code, 400)
        self.assertEqual(admin.post("/api/admin/espaces/dupont/abonnement", json={
            "formule": "x", "montant": 5, "cycle": "horaire"}, headers=entetes).status_code, 400)
        verse = admin.post("/api/admin/espaces/dupont/versements", json={
            "date": "2026-12-20", "montant": 9.9, "note": "Décembre"}, headers=entetes)
        self.assertEqual(verse.status_code, 201)
        versement_id = verse.get_json()["versement"]["id"]
        espaces = admin.get("/api/admin/espaces").get_json()
        facturation = espaces["facturation"]
        self.assertEqual(facturation["encaisse"], 9.9)
        self.assertGreaterEqual(facturation["mrr"], 9.9)
        self.assertEqual(admin.delete(f"/api/admin/espaces/dupont/versements/{versement_id}",
                                      headers=entetes).status_code, 200)
        self.assertEqual(admin.get("/api/admin/espaces").get_json()["facturation"]["encaisse"], 0.0)

    # ---- Support (tickets) -----------------------------------------------

    def test_ticket_client_echange_avec_l_editeur_et_isolation(self):
        dupont = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont")
        entetes = self.entetes(dupont)
        meta = dupont.get("/api/support/tickets").get_json()
        self.assertEqual(meta["tickets"], [])
        self.assertEqual(meta["non_lus"], 0)
        self.assertIn("incident", meta["meta"]["natures"])
        # Création : la priorité est CALCULÉE (incident qui bloque tout le ménage = P1).
        cree = dupont.post("/api/support/tickets", json={
            "nature": "incident", "sujet": "Impossible d’enregistrer une opération",
            "description": "Le bouton Enregistrer ne fait rien depuis ce matin.",
            "impact": "menage", "urgence": "bloquant",
        }, headers=entetes)
        self.assertEqual(cree.status_code, 201)
        ticket = cree.get_json()["ticket"]
        self.assertRegex(ticket["reference"], r"^GM-\d{4}-\d{4}$")
        self.assertEqual((ticket["priorite"], ticket["statut"]), ("P1", "nouveau"))
        self.assertEqual(len(ticket["messages"]), 1)
        # Validation : un sujet trop court est refusé.
        self.assertEqual(dupont.post("/api/support/tickets", json={
            "nature": "incident", "sujet": "bug", "description": "court", "impact": "moi",
            "urgence": "confort"}, headers=entetes).status_code, 400)
        # Plafond de nature : une évolution n’est jamais P1.
        evolution = dupont.post("/api/support/tickets", json={
            "nature": "evolution", "sujet": "Ajouter un export PDF du bilan",
            "description": "Ce serait pratique pour envoyer le bilan à la banque.",
            "impact": "menage", "urgence": "bloquant",
        }, headers=entetes)
        self.assertEqual(evolution.get_json()["ticket"]["priorite"], "P4")
        # Le client ne peut pas déclarer son ticket résolu tout seul.
        self.assertEqual(dupont.post(f"/api/support/tickets/{ticket['id']}/statut", json={"statut": "resolu"},
                                     headers=entetes).status_code, 400)
        # Martin ne voit pas les tickets de Dupont.
        martin = self.client_connecte("martin@exemple.be", "mot-de-passe-martin")
        self.assertEqual(martin.get("/api/support/tickets").get_json()["tickets"], [])
        self.assertEqual(martin.get(f"/api/support/tickets/{ticket['id']}").status_code, 404)
        self.assertEqual(martin.post(f"/api/support/tickets/{ticket['id']}/messages",
                                     json={"texte": "intrusion"}, headers=self.entetes(martin)).status_code, 404)

        # L’éditeur voit le ticket, y répond, et peut ajouter une note interne.
        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        admin_entetes = self.entetes(admin)
        liste = admin.get("/api/admin/tickets?filtre=a_traiter").get_json()
        self.assertEqual(len(liste["tickets"]), 2)
        detail = admin.get(f"/api/admin/tickets/{ticket['id']}").get_json()["ticket"]
        self.assertEqual(detail["societe_nom"], "Famille Dupont")
        reponse = admin.post(f"/api/admin/tickets/{ticket['id']}/messages", json={
            "texte": "Bonjour, je regarde cela aujourd’hui."}, headers=admin_entetes)
        self.assertEqual(reponse.status_code, 200)
        note = admin.post(f"/api/admin/tickets/{ticket['id']}/messages", json={
            "texte": "Vérifier la validation côté serveur.", "interne": True}, headers=admin_entetes)
        self.assertEqual(note.status_code, 200)
        self.assertEqual(admin.post(f"/api/admin/tickets/{ticket['id']}/statut", json={"statut": "resolu"},
                                    headers=admin_entetes).status_code, 200)

        # Le client lit la réponse mais PAS la note interne.
        fil = dupont.get(f"/api/support/tickets/{ticket['id']}").get_json()["ticket"]
        textes = [message["texte"] for message in fil["messages"]]
        self.assertIn("Bonjour, je regarde cela aujourd’hui.", textes)
        self.assertNotIn("Vérifier la validation côté serveur.", textes)
        self.assertEqual(fil["statut"], "resolu")
        # Il peut confirmer la résolution (resolu → clos) puis rouvrir (clos → en_cours).
        self.assertEqual(dupont.post(f"/api/support/tickets/{ticket['id']}/statut", json={"statut": "clos"},
                                     headers=entetes).status_code, 200)
        self.assertEqual(dupont.post(f"/api/support/tickets/{ticket['id']}/statut", json={"statut": "en_cours"},
                                     headers=entetes).status_code, 200)
        # Sa réponse relance le ticket ; « en attente de vous » redevient « en cours ».
        admin.post(f"/api/admin/tickets/{ticket['id']}/statut", json={"statut": "en_attente_client"},
                   headers=admin_entetes)
        dupont.post(f"/api/support/tickets/{ticket['id']}/messages", json={"texte": "C’est toujours en panne."},
                    headers=entetes)
        self.assertEqual(dupont.get(f"/api/support/tickets/{ticket['id']}").get_json()["ticket"]["statut"],
                         "en_cours")

    # ---- Nouveautés et aide ----------------------------------------------

    def test_nouveautes_et_aide_sont_servies(self):
        dupont = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont")
        journal = dupont.get("/api/nouveautes").get_json()
        self.assertTrue(journal["disponible"])
        self.assertGreaterEqual(len(journal["mises_a_jour"]), 5)
        # Tri : la version la plus récente d’abord, tri numérique (1.10 avant 1.9).
        versions_liste = [item["version"] for item in journal["mises_a_jour"]]
        self.assertEqual(versions_liste[0], journal["version_actuelle"])
        self.assertEqual(versions_module.verifier(), [], "Le journal livré doit être cohérent")
        aide = dupont.get("/api/aide").get_json()
        self.assertTrue(aide["disponible"])
        self.assertGreaterEqual(len(aide["sections"]), 20)
        titres = [section["titre"] for section in aide["sections"]]
        self.assertIn("Sauvegarder votre base", titres)
        self.assertIn("Ouvrir un ticket", titres)
        # Chaque fiche a un contenu HTML et un groupe (sommaire).
        self.assertTrue(all(section["html"] and section["groupe"] for section in aide["sections"]))
        self.assertEqual(sum(len(groupe["sections"]) for groupe in aide["groupes"]),
                         len(aide["sections"]))

    def test_outil_de_migration_reprend_le_mot_de_passe_et_garde_l_original(self):
        """Le script de migration : annuaire + copie + empreinte reprise, base d’origine intacte."""
        racine = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as dossier_texte:
            dossier = Path(dossier_texte)
            origine = dossier / "gestimenage.sqlite3"
            empreinte_origine = generate_password_hash("mot-de-passe-origine", method="scrypt")
            base = sqlite3.connect(str(origine))
            base.execute("CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '', "
                         "updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
            base.execute("INSERT INTO app_settings(key, value) VALUES('auth', ?)",
                         (json.dumps({"allowed_emails": ["migre@exemple.be"],
                                      "password_hash": empreinte_origine}),))
            base.commit()
            base.close()
            taille_origine = origine.stat().st_size
            # Une copie déjà faite sur le serveur (mono-espace) doit être rangée
            # dans le dossier de l’espace, sinon elle disparaîtrait de l’écran
            # « Sauvegarde » du client. Le dossier cible existe déjà et VIDE :
            # c’est le cas réel (l’application l’a créé en redémarrant).
            sauvegardes = dossier / "backups"
            sauvegardes.mkdir(parents=True)
            (sauvegardes / "gestimenage-manual-20261226-155623.sqlite3").write_bytes(b"copie")
            (sauvegardes / "migre").mkdir()

            environnement = {cle: valeur for cle, valeur in os.environ.items()
                             if cle not in ("GESTIMENAGE_ANNUAIRE", "GESTIMENAGE_TICKETS", "GESTIMENAGE_DB")}
            commande = [sys.executable, str(racine / "tools" / "migrer_multiclient.py"),
                        "--base", str(origine), "--cle", "migre", "--nom", "Ménage Migré"]
            # Simulation : rien n’est écrit.
            simulation = subprocess.run(commande + ["--simulation"], capture_output=True, text=True,
                                        env=environnement, cwd=str(racine))
            self.assertEqual(simulation.returncode, 0, simulation.stderr)
            self.assertFalse((dossier / "annuaire.db").exists(), "La simulation ne doit rien créer")
            self.assertFalse((dossier / "clients").exists(), "La simulation ne doit rien créer")

            resultat = subprocess.run(commande, capture_output=True, text=True, env=environnement, cwd=str(racine))
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertTrue((dossier / "annuaire.db").exists())
            copie = dossier / "clients" / "migre.sqlite3"
            self.assertTrue(copie.exists(), "La base de l’espace doit être copiée")
            self.assertEqual(origine.stat().st_size, taille_origine, "La base d’origine reste intacte")
            # Le compte créé garde le mot de passe d’origine (même empreinte scrypt).
            annuaire = sqlite3.connect(str(dossier / "annuaire.db"))
            annuaire.row_factory = sqlite3.Row
            try:
                ligne = annuaire.execute("SELECT * FROM comptes WHERE email = 'migre@exemple.be'").fetchone()
            finally:
                annuaire.close()
            self.assertIsNotNone(ligne)
            self.assertEqual(ligne["role"], tenancy.ROLE_SUPER_ADMIN)
            self.assertEqual(ligne["societe_cle"], "migre")
            self.assertTrue(check_password_hash(ligne["password_hash"], "mot-de-passe-origine"))
            # La copie existante a rejoint le dossier de l’espace, même s’il existait
            # déjà (vide) : sinon elle serait hors de portée de l’écran « Sauvegarde ».
            deplacee = dossier / "backups" / "migre" / "gestimenage-manual-20261226-155623.sqlite3"
            self.assertTrue(deplacee.exists(), "La copie existante doit être rangée dans le dossier de l’espace")
            self.assertEqual(deplacee.read_bytes(), b"copie")
            self.assertFalse((dossier / "backups" / "gestimenage-manual-20261226-155623.sqlite3").exists())

    # ---- Facturation : échéancier, tarifs, paiements, relances -----------

    @staticmethod
    def _mois_relatif(mois: int, jour: int = 15) -> str:
        """Date (AAAA-MM-JJ) située N mois avant aujourd’hui, au jour demandé."""
        aujourd_hui = date.today()
        total = aujourd_hui.month - 1 - mois
        annee = aujourd_hui.year + total // 12
        return date(annee, total % 12 + 1, jour).isoformat()

    def test_echeancier_retard_et_paiement_affecte_au_plus_ancien(self):
        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        entetes = self.entetes(admin)
        debut = self._mois_relatif(3)
        enregistre = admin.post("/api/admin/espaces/dupont/abonnement", json={
            "formule": "Famille", "montant": 10, "cycle": "mensuel", "debut": debut,
            "statut": "actif", "mode_paiement": "virement", "communication": "GM-DUPONT",
            "notes": "Payable par virement",
        }, headers=entetes)
        self.assertEqual(enregistre.status_code, 200)
        fiche = admin.get("/api/admin/espaces/dupont/facturation").get_json()
        self.assertEqual(fiche["abonnement"]["montant"], 10)
        self.assertEqual(fiche["abonnement"]["mode_paiement"], "virement")
        self.assertEqual(fiche["abonnement"]["communication"], "GM-DUPONT")
        echeances = fiche["echeancier"]
        self.assertGreaterEqual(len(echeances), 3, "Une échéance par mois depuis le début")
        self.assertEqual(echeances[0]["date"], debut)
        self.assertEqual(echeances[0]["statut"], "retard")
        self.assertTrue(all(ligne["jours_retard"] > 0 for ligne in echeances))
        self.assertEqual(fiche["totaux"]["nb_retard"], len(echeances))
        self.assertEqual(fiche["totaux"]["retard"], 10 * len(echeances))
        self.assertFalse(fiche["totaux"]["a_jour"])
        # Le premier paiement solde la dette la PLUS ANCIENNE.
        paiement = admin.post("/api/admin/espaces/dupont/versements", json={
            "date": date.today().isoformat(), "montant": 20, "moyen": "virement",
            "reference": "V-001", "note": "Double échéance",
        }, headers=entetes)
        self.assertEqual(paiement.status_code, 201)
        fiche = paiement.get_json()
        self.assertEqual(fiche["echeancier"][0]["statut"], "paye")
        self.assertEqual(fiche["echeancier"][1]["statut"], "paye")
        self.assertEqual(fiche["echeancier"][2]["statut"], "retard")
        self.assertEqual(fiche["totaux"]["retard"], 10 * (len(echeances) - 2))
        self.assertEqual(fiche["totaux"]["paye"], 20)
        self.assertEqual(fiche["versements"][0]["moyen"], "virement")
        self.assertEqual(fiche["versements"][0]["reference"], "V-001")
        # Un versement ne peut être daté dans le futur.
        self.assertEqual(admin.post("/api/admin/espaces/dupont/versements", json={
            "date": "2099-01-01", "montant": 10}, headers=entetes).status_code, 400)

    def test_modifier_le_montant_cree_une_periode_tarifaire(self):
        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        entetes = self.entetes(admin)
        debut = self._mois_relatif(2)
        admin.post("/api/admin/espaces/dupont/abonnement", json={
            "formule": "Famille", "montant": 10, "cycle": "mensuel", "debut": debut,
        }, headers=entetes)
        self.assertEqual(len(admin.get("/api/admin/espaces/dupont/facturation").get_json()["tarifs"]), 1)
        # Même montant : aucun bruit dans l’historique.
        admin.post("/api/admin/espaces/dupont/abonnement", json={
            "formule": "Famille", "montant": 10, "cycle": "mensuel", "debut": debut,
        }, headers=entetes)
        self.assertEqual(len(admin.get("/api/admin/espaces/dupont/facturation").get_json()["tarifs"]), 1)
        # Nouveau montant à effet du 1er du mois prochain.
        effet = tenancy._ajouter_mois(date.today().isoformat(), 1)[:8] + "01"
        modifie = admin.post("/api/admin/espaces/dupont/abonnement", json={
            "formule": "Famille", "montant": 12, "cycle": "mensuel", "debut": debut,
            "date_effet": effet,
        }, headers=entetes)
        self.assertEqual(modifie.status_code, 200)
        fiche = modifie.get_json()
        self.assertEqual(fiche["abonnement"]["montant"], 12, "Le montant courant est le nouveau")
        self.assertEqual(len(fiche["tarifs"]), 2)
        self.assertEqual([t["montant"] for t in fiche["tarifs"]], [10, 12])
        self.assertEqual(fiche["tarifs"][1]["date_effet"], effet)
        # Les échéances déjà passées gardent l’ancien montant : le retard ne bouge pas.
        self.assertTrue(all(ligne["montant"] == 10 for ligne in fiche["echeancier"]))
        self.assertEqual(fiche["totaux"]["retard"], 10 * len(fiche["echeancier"]))
        # Une date d’effet antérieure au tarif en cours est ramenée à ce tarif.
        ancienne = admin.post("/api/admin/espaces/dupont/abonnement", json={
            "formule": "Famille", "montant": 15, "cycle": "mensuel", "debut": debut,
            "date_effet": "2000-01-01",
        }, headers=entetes).get_json()
        self.assertEqual(ancienne["tarifs"][-1]["date_effet"], effet)
        self.assertEqual(ancienne["tarifs"][-1]["montant"], 15)

    def test_relance_email_pdf_et_journal(self):
        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        entetes = self.entetes(admin)
        # Sans échéance en retard, il n’y a rien à relancer.
        admin.post("/api/admin/espaces/dupont/abonnement", json={
            "formule": "Famille", "montant": 10, "cycle": "mensuel", "debut": self._mois_relatif(2),
        }, headers=entetes)
        sans_retard = admin.post("/api/admin/espaces/dupont/versements", json={
            "date": date.today().isoformat(), "montant": 500}, headers=entetes).get_json()
        self.assertTrue(sans_retard["totaux"]["a_jour"])
        self.assertEqual(admin.get("/api/admin/espaces/dupont/relance?niveau=1").status_code, 400)
        # On retire le paiement : le retard réapparaît.
        self.assertEqual(admin.delete(
            f"/api/admin/espaces/dupont/versements/{sans_retard['versements'][0]['id']}",
            headers=entetes).status_code, 200)
        # Coordonnées de l’expéditeur : elles habillent la relance.
        parametres = admin.put("/api/admin/parametres", json={
            "emetteur": {"nom": "LJInformatic", "email": "info@exemple.be", "telephone": "+32 470 00 00 00",
                         "iban": "BE68 5390 0754 7034", "mention": "TVA BE0123.456.789"},
            "email": {"smtp_server": "smtp.exemple.be", "smtp_port": 587, "username": "info@exemple.be",
                      "password": "secret-smtp"},
        }, headers=entetes)
        self.assertEqual(parametres.status_code, 200)
        self.assertTrue(parametres.get_json()["email"]["password_set"])
        self.assertNotIn("password", parametres.get_json()["email"], "Le mot de passe SMTP ne sort jamais de l’API")
        self.assertEqual(parametres.get_json()["emetteur"]["nom"], "LJInformatic")

        apercu = admin.get("/api/admin/espaces/dupont/relance?niveau=1").get_json()["relance"]
        self.assertEqual(apercu["destinataire"], "dupont@exemple.be")
        self.assertEqual(apercu["niveau_libelle"], "Relance amiable")
        self.assertGreater(apercu["montant_du"], 0)
        self.assertIn("Total restant dû", apercu["texte"])
        self.assertIn("LJInformatic", apercu["texte"])
        self.assertIn("BE68 5390 0754 7034", apercu["texte"])
        self.assertIn("Objet :", apercu["lettre"])
        # Niveau 3 : le texte devient une mise en demeure.
        self.assertIn("mettons en demeure",
                      admin.get("/api/admin/espaces/dupont/relance?niveau=3").get_json()["relance"]["texte"])

        # Lettre PDF : un vrai fichier PDF, avec la table des références correcte.
        pdf = admin.get("/api/admin/espaces/dupont/relance?format=pdf&niveau=2")
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.mimetype, "application/pdf")
        self.assertIn("relance-dupont-2-", pdf.headers.get("Content-Disposition", ""))
        contenu = pdf.get_data()
        pdf.close()
        self.assertTrue(contenu.startswith(b"%PDF-1.4"))
        self.assertTrue(contenu.rstrip().endswith(b"%%EOF"))
        debut_xref = int(re.search(rb"startxref\s+(\d+)", contenu).group(1))
        self.assertEqual(contenu[debut_xref:debut_xref + 4], b"xref", "startxref doit pointer sur la table")
        for numero, entree in enumerate(re.findall(rb"(\d{10}) (\d{5}) ([nf])", contenu[debut_xref:])):
            if entree[2] != b"n":
                continue
            attendu = ("%d 0 obj" % numero).encode("ascii")
            self.assertEqual(contenu[int(entree[0]):int(entree[0]) + len(attendu)], attendu,
                             f"L’objet {numero} n’est pas à la position annoncée")
        for longueur, flux in re.findall(rb"<< /Length (\d+) >>\nstream\n(.*?)\nendstream", contenu, re.S):
            self.assertEqual(int(longueur), len(flux), "La longueur annoncée du flux doit être exacte")

        # Journal : la relance est notée, et le niveau proposé monte d’un cran.
        note = admin.post("/api/admin/espaces/dupont/relances", json={
            "niveau": 1, "support": "courrier",
            "objet": apercu["objet"], "texte": apercu["texte"],
        }, headers=entetes)
        self.assertEqual(note.status_code, 201)
        fiche = note.get_json()
        self.assertEqual(len(fiche["relances"]), 1)
        self.assertEqual(fiche["relances"][0]["support"], "courrier")
        self.assertEqual(fiche["relances"][0]["envoye"], 0)
        self.assertEqual(fiche["totaux"]["niveau_suggere"], 2)
        # Envoyer par e-mail sans serveur SMTP configuré : refus explicite, rien n’est noté.
        admin.put("/api/admin/parametres", json={"email": {"smtp_server": "", "smtp_port": 587,
                                                           "username": ""}}, headers=entetes)
        echec = admin.post("/api/admin/espaces/dupont/relances", json={
            "niveau": 2, "support": "email", "envoyer": True}, headers=entetes)
        self.assertEqual(echec.status_code, 400)
        self.assertIn("SMTP", echec.get_json()["error"])
        self.assertEqual(len(admin.get("/api/admin/espaces/dupont/facturation").get_json()["relances"]), 1)

    def test_abonnement_sans_debut_ni_tarif_historise_est_signale_incomplet(self):
        """Un abonnement repris de l’ancienne interface : montant mais ni début ni période tarifaire."""
        admin = self.client_connecte("admin@exemple.be", "mot-de-passe-admin")
        entetes = self.entetes(admin)
        # On écrit l’abonnement comme le faisait l’ancienne version (sans tarif historisé).
        tenancy.abonnement_enregistrer("dupont", formule="Normal", montant=20, cycle="mensuel",
                                       statut="actif")
        base = sqlite3.connect(tenancy.chemin())
        base.execute("DELETE FROM abonnement_tarifs WHERE societe_cle = 'dupont'")
        base.execute("UPDATE abonnements SET debut = '' WHERE societe_cle = 'dupont'")
        base.commit()
        base.close()
        fiche = admin.get("/api/admin/espaces/dupont/facturation").get_json()
        self.assertEqual(fiche["echeancier"], [], "Sans date de début, aucune échéance n’est calculable")
        self.assertTrue(fiche["totaux"]["defini"])
        self.assertFalse(fiche["totaux"]["complet"],
                         "La tuile doit signaler que l’échéancier ne peut pas être calculé")
        # Le tarif courant reste lisible (période synthétisée, sans rien écrire en base).
        self.assertEqual(len(fiche["tarifs"]), 1)
        self.assertEqual(fiche["tarifs"][0]["montant"], 20)
        self.assertEqual(tenancy.tarifs("dupont"), [], "Aucune ligne ne doit être inventée en base")
        # Sans début, il n’y a rien à relancer (message explicite, pas un crash).
        self.assertEqual(admin.get("/api/admin/espaces/dupont/relance").status_code, 400)
        # Un abonnement avec début mais sans tarif historisé calcule quand même son échéancier.
        tenancy.abonnement_enregistrer("dupont", formule="Normal", montant=20, cycle="mensuel",
                                       debut=self._mois_relatif(2), statut="actif")
        base = sqlite3.connect(tenancy.chemin())
        base.execute("DELETE FROM abonnement_tarifs WHERE societe_cle = 'dupont'")
        base.commit()
        base.close()
        fiche = admin.get("/api/admin/espaces/dupont/facturation").get_json()
        self.assertTrue(fiche["totaux"]["complet"])
        self.assertEqual(len(fiche["echeancier"]), 3)
        self.assertEqual(fiche["totaux"]["retard"], 60)

    def test_facturation_reservee_au_super_admin(self):
        dupont = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont")
        for chemin in ("/api/admin/espaces/dupont/facturation", "/api/admin/espaces/dupont/relance",
                       "/api/admin/parametres"):
            self.assertEqual(dupont.get(chemin).status_code, 403, chemin)
        self.assertEqual(dupont.put("/api/admin/parametres", json={"emetteur": {"nom": "X"}}).status_code, 403)
        self.assertEqual(dupont.post("/api/admin/espaces/dupont/relances", json={"niveau": 1}).status_code, 403)

    def test_interface_contenu_aide_nouveautes_support(self):
        page = self.client_connecte("dupont@exemple.be", "mot-de-passe-dupont").get("/").get_data(as_text=True)
        for marqueur in ('data-view="aide"', 'data-view="nouveautes"', 'data-view="support"',
                         'id="view-aide"', 'id="view-nouveautes"', 'id="view-support"',
                         'id="aideSearch"', 'id="nouveautesList"', 'id="supportList"',
                         'id="openTicketNew"', 'id="supportBadge"'):
            self.assertIn(marqueur, page)
        script = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
        for marqueur in ("function loadAide", "function renderAide", "function loadNouveautes",
                         "function loadSupport", "function openSupportTicket", "function createSupportTicket"):
            self.assertIn(marqueur, script)


if __name__ == "__main__":
    unittest.main()
