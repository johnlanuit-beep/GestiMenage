"""PWA installable : manifeste, icônes, service worker prudent, hors-ligne.

Invariants vérifiés :
- production et démo distinguées (nom, icônes, id, cache) ;
- icônes base64 texte en liste blanche, taille et SHA-256 vérifiés,
  aucun binaire PNG dans le dépôt ;
- service worker : aucun cache de page authentifiée ni d'API, écritures
  jamais mises en file, invalidation par empreinte des assets ;
- routes PWA publiques avant connexion, autres statiques protégés.
"""

import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault(
    "GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test-pwa.sqlite3"))
os.environ.setdefault("GESTIMENAGE_AUTH", "off")

import app as budget_app
import pwa

ROOT = Path(__file__).resolve().parent.parent


class PwaManifestTests(unittest.TestCase):
    def setUp(self):
        self.client = budget_app.app.test_client()

    def test_manifeste_production_installable_plein_ecran(self):
        response = self.client.get("/manifest.webmanifest")
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/manifest+json", response.mimetype)
        manifest = json.loads(response.data)
        self.assertEqual(manifest["name"], "GestiMénage")
        self.assertEqual(manifest["short_name"], "GestiMénage")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/?source=pwa")
        self.assertEqual(manifest["scope"], "/")
        self.assertEqual(manifest["lang"], "fr")
        sizes = {(icon["sizes"], icon["purpose"]) for icon in manifest["icons"]}
        self.assertIn(("192x192", "any"), sizes)
        self.assertIn(("512x512", "any"), sizes)
        self.assertIn(("512x512", "maskable"), sizes)
        for icon in manifest["icons"]:
            self.assertTrue(icon["src"].startswith("/pwa/icons/icon-"), icon)
            self.assertNotIn("demo", icon["src"])

    def test_manifeste_demo_distinct(self):
        prod = pwa.manifest(False)
        demo = pwa.manifest(True)
        self.assertEqual(demo["name"], "GestiMénage Démo")
        self.assertEqual(demo["short_name"], "GM Démo")
        self.assertNotEqual(prod["id"], demo["id"])
        self.assertIn("lecture seule", demo["description"])
        for icon in demo["icons"]:
            self.assertIn("icon-demo-", icon["src"])
        self.assertNotEqual(pwa.cache_name(False), pwa.cache_name(True))
        self.assertTrue(pwa.cache_name(True).startswith("gestimenage-demo-"))
        self.assertTrue(pwa.cache_name(False).startswith("gestimenage-production-"))


class PwaIconTests(unittest.TestCase):
    def setUp(self):
        self.client = budget_app.app.test_client()

    def test_icones_base64_verifiees_et_dimensions(self):
        from PIL import Image
        expected = {
            "icon-192.png": (192, 192), "icon-512.png": (512, 512),
            "icon-maskable-512.png": (512, 512), "icon-apple-180.png": (180, 180),
            "icon-demo-192.png": (192, 192), "icon-demo-512.png": (512, 512),
            "icon-demo-maskable-512.png": (512, 512),
            "icon-demo-apple-180.png": (180, 180),
        }
        self.assertEqual(set(pwa.ICONS), set(expected))
        for name, (mime, size, sha256) in pwa.ICONS.items():
            response = self.client.get(f"/pwa/icons/{name}")
            self.assertEqual(response.status_code, 200, name)
            self.assertEqual(response.mimetype, mime)
            self.assertEqual(len(response.data), size, name)
            self.assertEqual(hashlib.sha256(response.data).hexdigest(), sha256, name)
            self.assertEqual(response.headers.get("ETag"), f'"{sha256}"')
            image = Image.open(io.BytesIO(response.data))
            self.assertEqual(image.size, expected[name], name)
            # Source texte uniquement : le binaire n'est pas dans le dépôt.
            self.assertTrue((pwa.ICONS_DIR / f"{name}.b64").exists(), name)
            self.assertFalse((pwa.ICONS_DIR / name).exists(), name)

    def test_icone_hors_liste_blanche_refusee(self):
        for name in ("icon-999.png", "..%2Fapp.py", "milow.webp"):
            self.assertEqual(
                self.client.get(f"/pwa/icons/{name}").status_code, 404, name)


class PwaServiceWorkerTests(unittest.TestCase):
    def setUp(self):
        self.client = budget_app.app.test_client()

    def test_service_worker_versionne_et_revalide(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn("javascript", response.mimetype)
        self.assertEqual(response.headers.get("Service-Worker-Allowed"), "/")
        self.assertIn("no-cache", response.headers.get("Cache-Control", ""))
        body = response.get_data(as_text=True)
        self.assertIn(pwa.cache_name(False), body)
        self.assertIn(pwa.version(False), body)
        self.assertNotIn("__PWA_", body)
        for url in pwa.precache_urls(False):
            self.assertIn(url, body)

    def test_service_worker_ne_cache_aucune_donnee(self):
        body = pwa.service_worker(False)
        # API / auth / admin : réseau uniquement.
        self.assertIn("url.pathname.indexOf('/api/') === 0", body)
        self.assertIn("url.pathname.indexOf('/auth/') === 0", body)
        # Écritures : jamais de file d'attente silencieuse.
        self.assertIn("request.method !== 'GET'", body)
        self.assertIn("offlineJson()", body)
        self.assertNotIn("BackgroundSync", body)
        self.assertNotIn("sync.register", body)
        # Précache limité aux assets publics : ni page, ni API.
        for url in pwa.precache_urls(False) + pwa.precache_urls(True):
            self.assertNotIn("/api/", url)
            self.assertNotIn("/auth/", url)
            self.assertNotEqual(url, "/")
            self.assertNotEqual(url, "/login")
        # Invalidation : purge des anciens caches gestimenage-*.
        self.assertIn("caches.delete(name)", body)
        self.assertIn("SKIP_WAITING", body)

    def test_version_change_avec_les_assets(self):
        # L'empreinte couvre les assets : deux modes, deux versions, et
        # le format est stable (12 hexadécimaux).
        self.assertRegex(pwa.version(False), r"^[0-9a-f]{12}$")
        self.assertNotEqual(pwa.version(False), pwa.version(True))

    def test_page_hors_ligne_lecture_seule_sans_donnee(self):
        response = self.client.get("/offline")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Hors ligne", body)
        self.assertIn("lecture seule", body.lower())
        self.assertIn("aucune modification n’est enregistrée", body)
        self.assertIn("/pwa/icons/icon-192.png", body)


class PwaIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.client = budget_app.app.test_client()

    def test_ecrans_portent_manifeste_et_metas_ios(self):
        for path in ("/", "/login"):
            body = self.client.get(path).get_data(as_text=True)
            self.assertIn('rel="manifest" href="/manifest.webmanifest"', body, path)
            self.assertIn('name="apple-mobile-web-app-capable"', body, path)
            self.assertIn('rel="apple-touch-icon"', body, path)
            self.assertIn('name="gestimenage-pwa-mode" content="production"', body, path)
            self.assertIn("/static/js/pwa.js", body, path)

    def test_panneau_parametres_installation(self):
        body = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="settingsPwaPanel"', body)
        self.assertIn("Installer GestiMénage (PWA)", body)
        self.assertIn("Sur l’écran d’accueil", body)       # iPhone/iPad Safari
        self.assertIn("Android (Chrome)", body)
        self.assertIn("Hors-ligne = lecture seule", body)
        self.assertIn('id="pwaInstallButton"', body)

    def test_client_pwa_bloque_les_ecritures_hors_ligne(self):
        body = (ROOT / "static" / "js" / "pwa.js").read_text(encoding="utf-8")
        self.assertIn("beforeinstallprompt", body)
        self.assertIn("serviceWorker.register('/sw.js'", body)
        self.assertIn("navigator.onLine", body)
        self.assertIn("lecture seule", body)
        # Aucune file d'attente d'écriture côté client non plus.
        self.assertNotIn("indexedDB", body)

    def test_dockerfile_et_gitignore_couvrent_les_nouveaux_fichiers(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("pwa.py", dockerfile)
        self.assertIn("COPY static ./static", dockerfile)
        self.assertIn("COPY templates ./templates", dockerfile)
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("static/pwa/icons/*.png", gitignore)


class PwaPublicAccessTests(unittest.TestCase):
    """Avant connexion : PWA publique, reste protégé."""

    def setUp(self):
        self.previous = budget_app.app.config.get("AUTH_REQUIRED")
        budget_app.app.config["AUTH_REQUIRED"] = True
        self.client = budget_app.app.test_client()

    def tearDown(self):
        budget_app.app.config["AUTH_REQUIRED"] = self.previous

    def test_routes_pwa_publiques_sans_connexion(self):
        for path in ("/manifest.webmanifest", "/sw.js", "/offline",
                     "/pwa/icons/icon-192.png", "/pwa/icons/icon-demo-192.png",
                     "/static/js/pwa.js"):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_autres_statiques_et_api_restent_proteges(self):
        response = self.client.get("/static/css/app.css")
        self.assertIn(response.status_code, (302, 401))
        response = self.client.get("/static/js/app.js")
        self.assertIn(response.status_code, (302, 401))
        response = self.client.get("/api/bootstrap")
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
