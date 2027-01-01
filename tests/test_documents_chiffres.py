# -*- coding: utf-8 -*-
"""Documents chiffrés (audit §3.8/§5.7/§8.7) : registre + coffre.

Manifeste intégré désactivé par défaut, rattachements validés
(bien, véhicule, équipement, contrat, garantie/inventaire, facture,
registre d'un bien), chiffrement AES-256-GCM d'enveloppe (aller-
retour, altération et mauvaise clé refusées, rotation de KEK),
clé hors base et jamais exportée/journalisée, limites taille/type/
signature/quota, isolation foyer, visibilité gestionnaire, démo
fictive sans fichier ni écriture, export ZIP déchiffré confirmé,
effacement définitif tracé, échéances Pilotage, Dockerfile et
exception .gitignore. Données et fichiers 100 % fictifs.
"""
import io
import os
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault(
    "GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-documents.sqlite3"))
os.environ["GESTIMENAGE_DOCUMENTS_KEY_FILE"] = str(
    Path(TEMP_DIR.name) / "documents_key_test")

import app as budget_app
import demo_data
import documents_chiffres as docs
import maintenance
import plugins
import transversal

PDF_FICTIF = b"%PDF-1.4\n% document fictif de test, aucun contenu reel\n%%EOF\n"
TODAY = date.today()


def iso(days):
    return (TODAY + timedelta(days=days)).isoformat()


class DocumentsChiffresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        budget_app.app.config.update(AUTH_REQUIRED=False, DEMO_MODE=False)
        key_path = Path(os.environ["GESTIMENAGE_DOCUMENTS_KEY_FILE"])
        if key_path.exists():
            key_path.unlink()
        with budget_app.connect_db() as db:
            docs.init_schema(db)
            for table in ("documents_liens", "documents_fichiers",
                          "documents_registre", "audit_log",
                          "app_settings"):
                db.execute(f"DELETE FROM {table}")
        self.activer(True)

    def activer(self, enabled):
        response = self.client.put(
            "/api/settings",
            json={"modules_enabled": {"documents": enabled}})
        self.assertEqual(response.status_code, 200, response.get_json())

    def creer(self, **extra):
        body = {"title": "Acte fictif", "doc_type": "Acte",
                "reference": "Réf. fictive", "location": "Classeur fictif",
                "doc_date": iso(-100), "expiry_date": iso(40),
                "informed_person": "Personne fictive"}
        body.update(extra)
        response = self.client.post("/api/modules/documents", json=body)
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["document"]

    def deposer(self, document_id, content=PDF_FICTIF,
                filename="acte-fictif.pdf", status=201):
        response = self.client.post(
            f"/api/modules/documents/{document_id}/file",
            data={"file": (io.BytesIO(content), filename)},
            content_type="multipart/form-data")
        self.assertEqual(response.status_code, status,
                         response.get_data(as_text=True)[:300])
        return response

    # ---- contrat module -------------------------------------------------
    def test_manifeste_integre_desactive_par_defaut(self):
        manifest = {m["id"]: m for m in plugins.manifests()}["documents"]
        self.assertTrue(manifest["loaded"], manifest["error"])
        self.assertFalse(manifest["default_enabled"])
        self.assertTrue(manifest["demo_enabled"])
        self.assertEqual(manifest["integration"]["route"],
                         "module/documents")
        self.assertTrue(manifest["echeances"]["fournisseur"])
        fragment = self.client.get("/api/modules/documents/view")
        self.assertEqual(fragment.status_code, 200)
        self.assertNotIn(b"<html", fragment.data.lower())
        self.assertIn(b'data-module-view="documents"', fragment.data)
        script = self.client.get("/modules/documents/static/documents.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn("GestiModules.register", script.get_data(as_text=True))
        script.close()
        # Désactivé : écran fermé, données conservées à la réactivation.
        item = self.creer()
        self.activer(False)
        self.assertEqual(self.client.get("/api/modules/documents")
                         .status_code, 403)
        self.activer(True)
        payload = self.client.get("/api/modules/documents").get_json()
        self.assertEqual([d["id"] for d in payload["documents"]],
                         [item["id"]])

    def test_dockerfile_gitignore_requirements(self):
        root = Path(__file__).resolve().parent.parent
        self.assertIn("documents_chiffres.py",
                      (root / "Dockerfile").read_text(encoding="utf-8"))
        gitignore = (root / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("!plugins/documents/__init__.py", gitignore)
        self.assertIn("documents_key", gitignore)
        self.assertIn("cryptography",
                      (root / "requirements.txt").read_text(encoding="utf-8"))

    # ---- registre et rattachements --------------------------------------
    def test_registre_sans_fichier_et_validation(self):
        item = self.creer()
        self.assertIsNone(item["file"])
        self.assertEqual(item["location"], "Classeur fictif")
        for body in ({"title": ""},
                     {"title": "X", "doc_type": "Inconnu"},
                     {"title": "X", "doc_date": "pas-une-date"},
                     {"title": "X", "doc_date": iso(10),
                      "expiry_date": iso(5)},
                     {"title": "X", "visibility": "public"}):
            response = self.client.post("/api/modules/documents",
                                        json=body)
            self.assertEqual(response.status_code, 400, body)
        # Téléchargement d'une entrée registre seul : 404 explicite.
        response = self.client.get(f"/api/modules/documents/{item['id']}/file")
        self.assertEqual(response.status_code, 404)
        self.assertIn("sans fichier", response.get_json()["error"])

    def test_rattachements_valides_et_refuses(self):
        with budget_app.connect_db() as db:
            member = db.execute(
                "INSERT INTO members(name) VALUES ('Membre fictif docs')"
            ).lastrowid
            prop = db.execute(
                "INSERT INTO properties(member_id, name, address) "
                "VALUES (?, 'Maison fictive docs', 'Rue fictive 1')",
                (member,)).lastrowid
            vehicle = db.execute(
                "INSERT INTO vehicule_vehicules(household_id, label, plate) "
                "VALUES ('default', 'Voiture fictive docs', '1-AAA-111')"
            ).lastrowid
            equip = db.execute(
                "INSERT INTO maison_equipements(household_id, label, "
                "warranty_until) VALUES ('default', 'Chaudière fictive', ?)",
                (iso(200),)).lastrowid
            contrat = db.execute(
                "INSERT INTO protection_polices(household_id, label, "
                "policy_number) VALUES ('default', 'Police fictive', 'P-1')"
            ).lastrowid
            inventaire = db.execute(
                "INSERT INTO foyer_inventory(household_id, label, "
                "warranty_until) VALUES ('default', 'Lave-linge fictif', ?)",
                (iso(300),)).lastrowid
            facture = db.execute(
                "INSERT INTO transactions(date, kind, label, amount) "
                "VALUES (?, 'expense', 'Facture fictive', -100)",
                (iso(-5),)).lastrowid
            registre = db.execute(
                "INSERT INTO property_documents(property_id, doc_type, "
                "title, reference) VALUES (?, 'Acte d''achat', "
                "'Acte registre fictif', 'R-1')", (prop,)).lastrowid
        links = [
            {"entity_type": "bien", "entity_id": prop},
            {"entity_type": "vehicule", "entity_id": vehicle},
            {"entity_type": "equipement", "entity_id": equip},
            {"entity_type": "contrat", "entity_id": contrat},
            {"entity_type": "inventaire", "entity_id": inventaire},
            {"entity_type": "facture", "entity_id": facture},
            {"entity_type": "registre_bien", "entity_id": registre},
            {"entity_type": "membre", "entity_id": member},
        ]
        item = self.creer(title="Garantie fictive", doc_type="Garantie",
                          links=links)
        self.assertEqual(len(item["links"]), 8)
        labels = {link["entity_type"]: link["entity_label"]
                  for link in item["links"]}
        self.assertIn("Maison fictive", labels["bien"])
        self.assertIn("Chaudière fictive", labels["equipement"])
        # Fiche inexistante ou type inconnu : refus, rien créé.
        for bad in ([{"entity_type": "bien", "entity_id": 999999}],
                    [{"entity_type": "inconnu", "entity_id": 1}]):
            response = self.client.post(
                "/api/modules/documents",
                json={"title": "Refusé", "links": bad})
            self.assertEqual(response.status_code, 400)

    # ---- chiffrement -----------------------------------------------------
    def test_depot_chiffre_telechargement_et_audit(self):
        item = self.creer()
        self.deposer(item["id"])
        with budget_app.connect_db() as db:
            row = db.execute("SELECT * FROM documents_fichiers").fetchone()
            self.assertNotIn(b"document fictif", bytes(row["ciphertext"]))
            self.assertEqual(row["algo"], docs.ALGO)
            self.assertEqual(row["size_bytes"], len(PDF_FICTIF))
            # La clé n'est ni en base ni au journal.
            key_text = Path(os.environ["GESTIMENAGE_DOCUMENTS_KEY_FILE"]) \
                .read_text(encoding="utf-8").strip()
            audit = " ".join(str(r[0]) for r in db.execute(
                "SELECT COALESCE(before_json,'') || COALESCE(after_json,'') "
                "FROM audit_log"))
            self.assertNotIn(key_text, audit)
            actions = [r[0] for r in db.execute(
                "SELECT action FROM audit_log WHERE domain='documents' "
                "ORDER BY id")]
            self.assertEqual(actions, ["creation", "depot_fichier"])
        response = self.client.get(f"/api/modules/documents/{item['id']}/file")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, PDF_FICTIF)
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        with budget_app.connect_db() as db:
            actions = [r[0] for r in db.execute(
                "SELECT action FROM audit_log WHERE domain='documents' "
                "ORDER BY id")]
            self.assertEqual(actions[-1], "telechargement")

    def test_alteration_mauvaise_cle_et_rotation(self):
        item = self.creer()
        self.deposer(item["id"])
        with budget_app.connect_db() as db:
            kek, source = docs.load_or_create_kek(None)
            self.assertEqual(source, "fichier")
            _item, content = docs.read_file(db, "default", item["id"], kek)
            self.assertEqual(content, PDF_FICTIF)
            # Mauvaise clé : refus clair, rien livré.
            with self.assertRaises(docs.DocumentsError):
                docs.read_file(db, "default", item["id"], b"\x00" * 32)
            # Rotation de KEK (migration phrase de passe) : ré-enveloppe.
            new_kek = bytes(range(32))
            self.assertEqual(
                docs.rotate_kek(db, "default", kek, new_kek), 1)
            _item, content = docs.read_file(db, "default", item["id"],
                                            new_kek)
            self.assertEqual(content, PDF_FICTIF)
            # Altération du texte chiffré : GCM refuse.
            row = db.execute("SELECT ciphertext FROM documents_fichiers") \
                .fetchone()
            tampered = bytes([row[0][0] ^ 1]) + bytes(row[0][1:])
            db.execute("UPDATE documents_fichiers SET ciphertext=?",
                       (tampered,))
            with self.assertRaises(docs.DocumentsError):
                docs.read_file(db, "default", item["id"], new_kek)

    def test_cle_absente_avec_fichiers_fail_closed(self):
        item = self.creer()
        self.deposer(item["id"])
        Path(os.environ["GESTIMENAGE_DOCUMENTS_KEY_FILE"]).unlink()
        response = self.client.get(f"/api/modules/documents/{item['id']}/file")
        self.assertEqual(response.status_code, 400)
        self.assertIn("introuvable", response.get_json()["error"])
        # Aucune nouvelle clé générée en douce.
        self.assertFalse(
            Path(os.environ["GESTIMENAGE_DOCUMENTS_KEY_FILE"]).exists())
        payload = self.client.get("/api/modules/documents").get_json()
        self.assertFalse(payload["key_status"]["available"])
        self.assertEqual(payload["key_status"]["fingerprint"], "")

    def test_limites_taille_type_signature(self):
        item = self.creer()
        # Extension refusée (contenu actif).
        self.deposer(item["id"], b"<html>fictif</html>", "piege.html", 400)
        self.deposer(item["id"], b"<svg>fictif</svg>", "piege.svg", 400)
        # Signature incohérente avec l'extension.
        self.deposer(item["id"], b"pas un pdf", "faux.pdf", 400)
        # Trop volumineux.
        big = b"%PDF-" + b"x" * docs.MAX_FILE_BYTES
        self.deposer(item["id"], big, "gros.pdf", 400)
        # Vide.
        self.deposer(item["id"], b"", "vide.pdf", 400)
        payload = self.client.get("/api/modules/documents").get_json()
        self.assertIsNone(payload["documents"][0]["file"])

    def test_remplacement_versionne_et_quota(self):
        item = self.creer()
        self.deposer(item["id"])
        response = self.deposer(item["id"], PDF_FICTIF + b"% v2\n")
        self.assertEqual(response.get_json()["document"]["file"]["version"],
                         2)
        with budget_app.connect_db() as db:
            self.assertEqual(docs.file_count(db, "default"), 1)
        # Quota : plafond bas via environnement.
        os.environ["GESTIMENAGE_DOCUMENTS_QUOTA_MB"] = "10"
        try:
            with budget_app.connect_db() as db:
                kek, _ = docs.load_or_create_kek(None)
                # Simule un foyer presque plein sans déposer 10 Mo.
                db.execute("UPDATE documents_fichiers SET size_bytes=?",
                           (10 * 1024 * 1024,))
                autre = docs.create_document(
                    db, "default", {"title": "Autre fictif"})
                with self.assertRaises(docs.DocumentsError):
                    docs.attach_file(db, "default", autre["id"], kek,
                                     "autre.pdf", PDF_FICTIF)
        finally:
            del os.environ["GESTIMENAGE_DOCUMENTS_QUOTA_MB"]

    # ---- isolation, visibilité, archivage, effacement -------------------
    def test_isolation_foyer_et_visibilite(self):
        item = self.creer(visibility="gestionnaire")
        self.deposer(item["id"])
        with budget_app.connect_db() as db:
            # Autre foyer : invisible, illisible.
            self.assertIsNone(docs.get_document(db, "autre-foyer",
                                                item["id"],
                                                role="gestionnaire"))
            self.assertEqual(docs.list_documents(db, "autre-foyer"), [])
            # Rôle non gestionnaire : document gestionnaire masqué.
            self.assertIsNone(docs.get_document(db, "default", item["id"],
                                                role="consultation"))
            self.assertIsNotNone(docs.get_document(
                db, "default", item["id"], role="gestionnaire"))
            # Démo : seuls les fictifs foyer sont visibles.
            self.assertEqual(docs.list_documents(
                db, "default", demo=True), [])

    def test_archive_puis_effacement_definitif_trace(self):
        item = self.creer()
        self.deposer(item["id"])
        response = self.client.post(
            f"/api/modules/documents/{item['id']}/archive",
            json={"archived": True})
        self.assertTrue(response.get_json()["document"]["archived_at"])
        response = self.client.delete(f"/api/modules/documents/{item['id']}")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["deleted"]["had_file"])
        with budget_app.connect_db() as db:
            for table in ("documents_registre", "documents_fichiers",
                          "documents_liens"):
                self.assertEqual(db.execute(
                    f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
            actions = [r[0] for r in db.execute(
                "SELECT action FROM audit_log WHERE domain='documents' "
                "ORDER BY id")]
            self.assertIn("suppression", actions)

    # ---- export ----------------------------------------------------------
    def test_export_zip_confirme_et_export_foyer_sans_chiffre(self):
        item = self.creer()
        self.deposer(item["id"])
        refused = self.client.post("/api/modules/documents/export",
                                   json={})
        self.assertEqual(refused.status_code, 400)
        response = self.client.post("/api/modules/documents/export",
                                    json={"confirm": "EXPORTER"})
        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            names = archive.namelist()
            self.assertIn("manifest.json", names)
            doc_names = [n for n in names if n.startswith("documents/")]
            self.assertEqual(len(doc_names), 1)
            self.assertEqual(archive.read(doc_names[0]), PDF_FICTIF)
        # Export complet du foyer : métadonnées seules, aucun chiffré/clé.
        with budget_app.connect_db() as db:
            content, manifest = maintenance.build_export_zip(
                db, household_id="default", app_version="test",
                core_version="test", plugins=[], household_label="Fictif")
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            blob = b"".join(archive.read(name)
                            for name in archive.namelist())
        key_text = Path(os.environ["GESTIMENAGE_DOCUMENTS_KEY_FILE"]) \
            .read_bytes().strip()
        self.assertNotIn(key_text, blob)
        self.assertNotIn(b"ciphertext", blob)
        self.assertNotIn(b"wrapped_dek", blob)
        self.assertIn("documents_registre".encode(), blob)
        self.assertTrue(any("documents" in line
                            for line in manifest["excluded"]))

    # ---- échéances Pilotage ---------------------------------------------
    def test_echeances_expiration(self):
        self.creer(expiry_date=iso(30))
        self.creer(title="Lointain fictif", expiry_date=iso(300))
        with budget_app.connect_db() as db:
            items = docs.deadlines(db, "default", TODAY,
                                   TODAY + timedelta(days=90))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["family"], "documents")
        self.assertIn("documents", transversal.FAMILIES)
        self.assertFalse(
            transversal.FAMILIES["documents"]["alert_default"])

    # ---- démo -------------------------------------------------------------
    def test_demo_fictive_sans_fichier_ni_ecriture(self):
        self.assertGreaterEqual(demo_data.DEMO_SEED_VERSION, 17)
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        # Schéma minimal : tables touchées par le seed documents.
        docs.init_schema(conn)
        conn.executescript(
            "CREATE TABLE properties(id INTEGER PRIMARY KEY);"
            "CREATE TABLE vehicule_vehicules(id INTEGER PRIMARY KEY);"
            "CREATE TABLE maison_equipements(id INTEGER PRIMARY KEY);"
            "INSERT INTO properties VALUES (1);")
        # Le seed complet exige tout le schéma : on vérifie ici le
        # contrat démo du module, pas le seed entier (test_demo).
        conn.execute(
            "INSERT INTO documents_registre(household_id, title, doc_type,"
            " visibility, demo_fictif) VALUES ('demo', 'Acte fictif',"
            " 'Acte', 'foyer', 1)")
        items = docs.list_documents(conn, "demo", demo=True)
        self.assertEqual(len(items), 1)
        self.assertIsNone(items[0]["file"])
        self.assertEqual(docs.summary(conn, "demo", demo=True)["used_bytes"],
                         0)
        conn.close()
        # Routes en mode démo : écriture et téléchargement refusés.
        item = self.creer()
        self.deposer(item["id"])
        budget_app.app.config.update(DEMO_MODE=True)
        try:
            self.assertEqual(self.client.post(
                "/api/modules/documents", json={"title": "X"}).status_code,
                403)
            self.assertEqual(self.client.get(
                f"/api/modules/documents/{item['id']}/file").status_code,
                403)
            self.assertEqual(self.client.post(
                "/api/modules/documents/export",
                json={"confirm": "EXPORTER"}).status_code, 403)
        finally:
            budget_app.app.config.update(DEMO_MODE=False)


if __name__ == "__main__":
    unittest.main()
