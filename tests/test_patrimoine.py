"""Tests Lot 3 : patrimoine bien approfondi + composant adresse.

Données 100 % fictives. Aucun appel réseau réel : Nominatim est mocké
(`geo._nominatim_get`), Google n'est jamais activé.
"""

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ.setdefault("GESTIMENAGE_DB", str(Path(TEMP_DIR.name) / "test.sqlite3"))

import app as budget_app
import geo
import patrimoine

ROOT = Path(__file__).resolve().parent.parent


def terrain_detail():
    return {
        "cadastre": {"division": "Division fictive", "section": "C",
                     "parcel_number": "456", "exponent": "B",
                     "capakey": "92094C0456/00B000", "cadastral_area_m2": 1980,
                     "nature": "Terrain à bâtir", "source": "Cadastre fictif",
                     "checked_at": "2026-06-01"},
        "urbanisme": {"zones": [{"kind": "Habitat", "pct": 60},
                                {"kind": "Agricole", "area_m2": 800}],
                      "flood_level": "faible", "flood_source": "Géoportail fictif",
                      "flood_checked_at": "2026-06-01", "natura2000": "inconnu",
                      "source": "Géoportail fictif", "checked_at": "2026-06-01"},
        "terrain": {"buildable_pct": 60, "green_pct": 40,
                    "reserved_parcel": "60 premiers mètres fictifs",
                    "reserved_depth_m": 60, "reserved_width_m": 20,
                    "dwellings_possible": 2, "price_per_m2_buildable": 120,
                    "price_per_m2_green": 10},
        "raccordements": {
            "eau": {"state": "raccordable_rue"},
            "egouttage": {"state": "raccordable_extension", "distance_m": 80,
                          "sewer_kind": "Égout public"},
            "gaz": {"state": "non_raccordable"},
            "telecom": {"state": "inconnu"}},
        "actes": {"farm_lease": "non",
                  "servitudes": [{"kind": "Passage",
                                  "direction": "Passive (à charge du bien)",
                                  "other_fund": "Parcelle fictive voisine"}]},
    }


class PatrimoineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        budget_app.app.config.update(TESTING=True, AUTH_REQUIRED=False)
        cls.client = budget_app.app.test_client()

    def setUp(self):
        with budget_app.connect_db() as db:
            for table in ("property_documents", "property_valuations",
                          "net_worth_snapshots", "geo_locations",
                          "property_tenancies", "property_owners", "properties",
                          "loan_payments", "loans", "savings_accounts", "members"):
                db.execute(f"DELETE FROM {table}")
            db.commit()
        self.alice = self.client.post(
            "/api/members", json={"name": "Alice Fictive", "relationship": "Mère"}).get_json()["id"]
        self.bob = self.client.post(
            "/api/members", json={"name": "Bob Fictif", "relationship": "Père"}).get_json()["id"]

    def create_terrain(self, **overrides):
        payload = {
            "name": "Terrain fictif", "origin": "Donation", "property_type": "Terrain",
            "purchase_value": 90000, "current_value": 152000, "state": "Bon",
            "surface_m2": 2000, "land_status": "À bâtir",
            "address": "Rue des Prés 12, 5000 Namur",
            "owners": [{"member_id": self.alice, "share_pct": 60,
                        "right_type": "Pleine propriété"},
                       {"member_id": self.bob, "share_pct": 40,
                        "right_type": "Nue-propriété"}],
            "succession_value": 90000, "current_value_date": "2026-06-15",
            "current_value_source": "Estimation propre",
            "cadastral_income": 85, "cadastral_indexed": "oui",
            "detail": terrain_detail(),
        }
        payload.update(overrides)
        return self.client.post("/api/properties", json=payload)

    # --- Quotes-parts ----------------------------------------------------
    def test_quotes_parts_et_droits(self):
        response = self.create_terrain()
        self.assertEqual(response.status_code, 201, response.get_json())
        item = self.client.get("/api/properties").get_json()[0]
        owners = {o["name"]: o for o in item["owners"]}
        self.assertEqual(owners["Alice Fictive"]["share_pct"], 60)
        self.assertEqual(owners["Bob Fictif"]["right_type"], "Nue-propriété")
        self.assertEqual(item["owners_share"]["total_known_pct"], 100)
        self.assertTrue(item["owners_share"]["complete"])
        self.assertEqual(item["owners_share"]["warning"], "")

    def test_quotes_parts_total_different_signale_non_bloquant(self):
        response = self.create_terrain(owners=[
            {"member_id": self.alice, "share_pct": 50, "right_type": "Indivision"},
            {"member_id": self.bob, "share_pct": 30, "right_type": "Indivision"}])
        self.assertEqual(response.status_code, 201)
        item = self.client.get("/api/properties").get_json()[0]
        self.assertIn("80", item["owners_share"]["warning"])

    def test_ancien_payload_member_ids_toujours_accepte(self):
        response = self.create_terrain(owners=None, member_ids=[self.alice, self.bob])
        self.assertEqual(response.status_code, 201)
        item = self.client.get("/api/properties").get_json()[0]
        self.assertEqual(len(item["owners"]), 2)
        self.assertIsNone(item["owners"][0]["share_pct"])  # jamais inventé
        self.assertFalse(item["owners_share"]["complete"])

    def test_quote_part_hors_bornes_refusee(self):
        response = self.create_terrain(owners=[
            {"member_id": self.alice, "share_pct": 150}])
        self.assertEqual(response.status_code, 400)

    # --- Terrain : zones, constructible, raccordements -------------------
    def test_zones_pct_m2_deduits_et_valeurs_par_partie(self):
        self.assertEqual(self.create_terrain().status_code, 201)
        item = self.client.get("/api/properties").get_json()[0]
        zones = item["detail"]["urbanisme"]["zones"]
        self.assertEqual(zones[0]["area_m2"], 1200)   # 60 % de 2000 m²
        self.assertEqual(zones[1]["pct"], 40)          # 800 m² sur 2000 m²
        terrain = item["detail"]["terrain"]
        self.assertEqual(terrain["buildable_area_m2"], 1200)
        self.assertEqual(terrain["green_area_m2"], 800)
        self.assertEqual(terrain["value_buildable"], 144000)
        self.assertEqual(terrain["value_green"], 8000)
        self.assertIn("ne conclut ni sur la constructibilité", item["disclaimer"])

    def test_listes_fermees_refusent_les_valeurs_libres(self):
        detail = terrain_detail()
        detail["raccordements"]["eau"] = {"state": "peut-être"}
        self.assertEqual(self.create_terrain(detail=detail).status_code, 400)
        detail = terrain_detail()
        detail["urbanisme"]["flood_level"] = "beaucoup"
        self.assertEqual(self.create_terrain(detail=detail).status_code, 400)
        detail = terrain_detail()
        detail["actes"]["farm_lease"] = "sans doute"
        self.assertEqual(self.create_terrain(detail=detail).status_code, 400)
        detail = terrain_detail()
        detail["cadastre"]["capakey"] = "CAPA@KEY!"
        self.assertEqual(self.create_terrain(detail=detail).status_code, 400)

    def test_detail_preserve_si_put_sans_detail(self):
        property_id = self.create_terrain().get_json()["id"]
        item = self.client.get("/api/properties").get_json()[0]
        payload = {"name": "Terrain renommé", "origin": "Donation",
                   "property_type": "Terrain", "purchase_value": 90000,
                   "current_value": 152000, "state": "Bon", "surface_m2": 2000,
                   "member_ids": [self.alice, self.bob]}
        self.assertEqual(self.client.put(
            f"/api/properties/{property_id}", json=payload).status_code, 200)
        updated = self.client.get(f"/api/properties/{property_id}").get_json()
        self.assertEqual(updated["detail"]["cadastre"]["capakey"],
                         item["detail"]["cadastre"]["capakey"])

    def test_completude_terrain_et_inconnu_explicite(self):
        self.create_terrain()
        item = self.client.get("/api/properties").get_json()[0]
        completeness = item["completeness"]
        self.assertGreaterEqual(completeness["pct"], 80)
        # Natura 2000 « inconnu » consigné compte comme renseigné.
        self.assertNotIn("Contraintes urbanistiques consignées",
                         completeness["missing"])

    def test_completude_fiche_minimale(self):
        response = self.client.post("/api/properties", json={
            "name": "Maison minimale", "origin": "Achat", "property_type": "Maison",
            "purchase_value": 100000, "current_value": 110000, "state": "Bon",
            "member_ids": [self.alice]})
        self.assertEqual(response.status_code, 201)
        item = self.client.get("/api/properties").get_json()[0]
        self.assertLess(item["completeness"]["pct"], 60)
        self.assertTrue(item["completeness"]["missing"])

    # --- Appartement / copropriété ---------------------------------------
    def test_appartement_copropriete_peb(self):
        response = self.client.post("/api/properties", json={
            "name": "Appartement fictif", "origin": "Achat",
            "property_type": "Appartement", "purchase_value": 180000,
            "current_value": 210000, "state": "Bon", "surface_m2": 85,
            "occupancy": "En location", "lease_type": "Bail classique",
            "rent_amount": 750, "peb": "D", "peb_value_kwh": 320,
            "peb_date": "2022-05-01", "peb_expiry": "2032-05-01",
            "heating_type": "Collectif (copropriété)",
            "copro_name": "Résidence fictive", "copro_shares_num": 125,
            "copro_shares_den": 1000, "syndic_name": "Syndic fictif",
            "copro_reserve_fund": 18500, "copro_monthly_provision": 145,
            "member_ids": [self.alice]})
        self.assertEqual(response.status_code, 201, response.get_json())
        item = self.client.get("/api/properties").get_json()[0]
        self.assertEqual(item["copro_shares_num"], 125)
        self.assertEqual(item["peb_expiry"], "2032-05-01")
        self.assertNotIn("Quotes-parts de copropriété",
                         item["completeness"]["missing"])

    # --- Registre documents ----------------------------------------------
    def test_registre_documents_crud(self):
        property_id = self.create_terrain().get_json()["id"]
        created = self.client.post(f"/api/properties/{property_id}/documents", json={
            "doc_type": "Certificat d'urbanisme", "title": "Certificat fictif",
            "location": "Classeur fictif", "doc_date": "2026-07-01",
            "expiry_date": "2028-07-01", "informed_person": "Alice Fictive"})
        self.assertEqual(created.status_code, 201)
        doc_id = created.get_json()["id"]
        detail = self.client.get(f"/api/properties/{property_id}").get_json()
        self.assertEqual(len(detail["documents"]), 1)
        self.assertEqual(detail["documents_count"], 1)
        # Type hors liste fermée refusé ; bien inconnu 404.
        self.assertEqual(self.client.post(
            f"/api/properties/{property_id}/documents",
            json={"doc_type": "Photo de famille"}).status_code, 400)
        self.assertEqual(self.client.post(
            "/api/properties/99999/documents",
            json={"doc_type": "Autre", "title": "Fictif"}).status_code, 404)
        updated = self.client.put(
            f"/api/properties/{property_id}/documents/{doc_id}",
            json={"doc_type": "Certificat d'urbanisme", "title": "Corrigé",
                  "location": "Coffre fictif"})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["title"], "Corrigé")
        self.assertEqual(self.client.delete(
            f"/api/properties/{property_id}/documents/{doc_id}").status_code, 200)
        self.assertEqual(self.client.get(
            f"/api/properties/{property_id}").get_json()["documents"], [])

    # --- Valorisations + actif net ----------------------------------------
    def test_valorisations_historisees(self):
        property_id = self.create_terrain().get_json()["id"]
        detail = self.client.get(f"/api/properties/{property_id}").get_json()
        self.assertEqual(len(detail["valuations"]), 1)  # historisation initiale
        added = self.client.post(f"/api/properties/{property_id}/valuations", json={
            "value": 160000, "value_date": "2026-12-01",
            "source": "Expertise", "make_current": True})
        self.assertEqual(added.status_code, 201)
        detail = self.client.get(f"/api/properties/{property_id}").get_json()
        self.assertEqual(detail["current_value"], 160000)
        self.assertEqual(len(detail["valuations"]), 2)

    def test_actif_net_formule_et_snapshot(self):
        self.create_terrain()
        with budget_app.connect_db() as db:
            db.execute("INSERT INTO savings_accounts (name, account_type, balance, active) "
                       "VALUES ('Compte fictif', 'courant', 10000, 1)")
            db.commit()
        data = self.client.get("/api/patrimoine/net-worth").get_json()
        self.assertEqual(data["properties_value"], 152000)
        self.assertEqual(data["accounts_value"], 10000)
        self.assertEqual(data["loans_remaining"], 0)
        self.assertEqual(data["net_worth"], 162000)
        self.assertIn("pension complémentaire", data["limits"])
        first = self.client.post("/api/patrimoine/net-worth/snapshots", json={})
        self.assertEqual(first.status_code, 201)
        second = self.client.post("/api/patrimoine/net-worth/snapshots", json={})
        self.assertEqual(second.status_code, 409)
        replaced = self.client.post(
            "/api/patrimoine/net-worth/snapshots", json={"replace": True})
        self.assertEqual(replaced.status_code, 201)
        history = self.client.get("/api/patrimoine/net-worth").get_json()["history"]
        self.assertEqual(len(history), 1)

    # --- Adresse structurée / géo ------------------------------------------
    def test_adresse_libre_parsee_en_structuree(self):
        self.create_terrain()
        item = self.client.get("/api/properties").get_json()[0]
        structured = item["structured_address"]
        self.assertEqual(structured["street"], "Rue des Prés")
        self.assertEqual(structured["house_number"], "12")
        self.assertEqual(structured["postal_code"], "5000")
        self.assertEqual(structured["locality"], "Namur")

    def test_parse_adresse_prudent(self):
        parsed = geo.parse_free_address("Avenue Fictive 3B, 4000 Liège")
        self.assertEqual(parsed["house_number"], "3B")
        self.assertEqual(geo.parse_free_address("quelque part")["street"],
                         "quelque part")
        self.assertEqual(geo.format_address(parsed),
                         "Avenue Fictive 3B, 4000 Liège")

    def test_geo_fields_invalides_refuses(self):
        response = self.create_terrain(latitude=120, longitude=4)
        self.assertEqual(response.status_code, 400)
        response = self.create_terrain(geo_source="devine")
        self.assertEqual(response.status_code, 400)

    def test_nominatim_mocke_search_et_reverse(self):
        search_payload = [{
            "lat": "50.4669", "lon": "4.8675",
            "display_name": "Rue des Prés 12, 5000 Namur, Belgique",
            "address": {"road": "Rue des Prés", "house_number": "12",
                        "postcode": "5000", "city": "Namur",
                        "country": "Belgique", "country_code": "be"},
            "extratags": {"ref:INS": "92094"}}]
        with patch.object(geo, "_nominatim_get", return_value=search_payload), \
                patch.object(geo.time, "sleep", return_value=None):
            results = geo.search_addresses("Rue des Prés 12 Namur")
        self.assertEqual(results[0]["address"]["street"], "Rue des Prés")
        self.assertEqual(results[0]["nis_code"], "92094")
        self.assertEqual(results[0]["source"], "nominatim")
        self.assertIn("openstreetmap.org/directions", results[0]["itinerary_url"])

        reverse_payload = dict(search_payload[0])
        with patch.object(geo, "_nominatim_get", return_value=reverse_payload), \
                patch.object(geo.time, "sleep", return_value=None):
            reversed_result = geo.reverse(50.4669, 4.8675)
        self.assertEqual(reversed_result["commune_name"], "Namur")

    def test_route_geo_search_mockee_et_provider(self):
        provider = self.client.get("/api/geo/provider").get_json()
        self.assertEqual(provider["provider"], "osm")
        self.assertIn("non activée", provider["google_option"])
        with patch.object(geo, "search_addresses", return_value=[{"label": "x"}]):
            response = self.client.post("/api/geo/search",
                                        json={"query": "Rue fictive"})
        self.assertEqual(response.status_code, 200)
        short = self.client.post("/api/geo/search", json={"query": "ab"})
        self.assertEqual(short.get_json()["results"], [])

    def test_google_non_active_erreur_explicite(self):
        with patch.dict(os.environ, {"GESTIMENAGE_GEO_PROVIDER": "google"}):
            with self.assertRaises(geo.GeoIndisponible) as ctx:
                geo.search_addresses("Rue fictive 1, 5000 Namur")
        self.assertIn("décider explicitement", str(ctx.exception))

    def test_geo_locations_upsert_et_entite_invalide(self):
        payload = {"entity_type": "trip", "entity_id": 7,
                   "label": "Rue Fictive 1, 5000 Namur", "latitude": 50.46,
                   "longitude": 4.86, "source": "nominatim",
                   "precision": "adresse", "checked_at": "2026-06-01",
                   "address": {"street": "Rue Fictive", "house_number": "1",
                               "postal_code": "5000", "locality": "Namur"}}
        self.assertEqual(self.client.put("/api/geo-locations",
                                         json=payload).status_code, 200)
        listed = self.client.get("/api/geo-locations?entity_type=trip").get_json()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["locality"], "Namur")
        self.assertEqual(self.client.put(
            "/api/geo-locations",
            json={**payload, "entity_type": "Type Invalide!"}).status_code, 400)

    def test_membre_et_projet_adresse(self):
        member = self.client.post("/api/members", json={
            "name": "Carol Fictive", "relationship": "Fille",
            "address": "Rue Fictive 2, 4000 Liège"})
        self.assertEqual(member.status_code, 201)
        members = self.client.get("/api/members").get_json()
        carol = [m for m in members if m["name"] == "Carol Fictive"][0]
        self.assertEqual(carol["address"], "Rue Fictive 2, 4000 Liège")


class DemoEtAssetsTests(unittest.TestCase):
    def test_demo_lecture_seule_et_terrain_fictif(self):
        # Seed démo dans un sous-processus sur base temporaire (comme test_demo).
        import json as _json
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ)
            env["GESTIMENAGE_DB"] = str(Path(tmp) / "demo.sqlite3")
            env["GESTIMENAGE_AUTH"] = "off"
            env["PYTHONPATH"] = str(ROOT)
            code = (
                "import app, demo_data, json, sqlite3;"
                "app.init_db();"
                "import os; conn = sqlite3.connect(os.environ['GESTIMENAGE_DB']);"
                "summary = demo_data.seed_demo(conn); conn.commit();"
                "terrain = conn.execute(\"SELECT id, name FROM properties "
                "WHERE property_type='Terrain'\").fetchone();"
                "print(json.dumps({'version': summary['version'],"
                "'terrain': terrain[1] if terrain else None,"
                "'docs': conn.execute('SELECT COUNT(*) FROM property_documents').fetchone()[0],"
                "'snaps': conn.execute('SELECT COUNT(*) FROM net_worth_snapshots').fetchone()[0],"
                "'shares': sorted(r[0] for r in conn.execute("
                "\"SELECT share_pct FROM property_owners WHERE property_id=?\","
                "(terrain[0],)))}))"
            )
            process = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                                     env=env, capture_output=True, text=True,
                                     encoding="utf-8")
            self.assertEqual(process.returncode, 0, process.stderr)
            data = _json.loads(process.stdout.strip().splitlines()[-1])
        self.assertIsNotNone(data["terrain"])
        self.assertIn("fictif", data["terrain"].lower())
        self.assertGreaterEqual(data["docs"], 5)
        self.assertEqual(data["snaps"], 3)
        self.assertEqual(data["shares"], [50, 50])

    def test_leaflet_vendorise_sans_cdn(self):
        template = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("unpkg", template)
        self.assertIn("vendor/leaflet/leaflet.js", template)
        for name in ("leaflet.js", "leaflet.css", "LICENSE"):
            path = ROOT / "static" / "vendor" / "leaflet" / name
            self.assertTrue(path.exists(), name)
            self.assertGreater(path.stat().st_size, 100)
        address_js = (ROOT / "static" / "js" / "address.js").read_text(encoding="utf-8")
        self.assertIn("data-address-autocomplete", address_js)
        self.assertIn("demo-readonly", address_js)

    def test_dockerfile_copie_les_nouveaux_modules(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("geo.py", dockerfile)
        self.assertIn("patrimoine.py", dockerfile)
        self.assertIn("COPY static ./static", dockerfile)

    def test_migration_douce_ancienne_base(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE properties (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("CREATE TABLE property_owners (property_id INTEGER, member_id INTEGER)")
        conn.execute("CREATE TABLE members (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("CREATE TABLE household_projects (id INTEGER PRIMARY KEY)")
        conn.execute("INSERT INTO properties (id, name) VALUES (1, 'Ancien bien')")
        conn.execute("INSERT INTO property_owners VALUES (1, 2)")
        patrimoine.init_schema(conn)
        row = conn.execute("SELECT name, detail_json FROM properties WHERE id = 1").fetchone()
        self.assertEqual(row[0], "Ancien bien")
        self.assertEqual(row[1], "")
        share = conn.execute("SELECT share_pct FROM property_owners").fetchone()[0]
        self.assertIsNone(share)  # quote-part absente, jamais inventée
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertTrue({"property_documents", "property_valuations",
                         "net_worth_snapshots", "geo_locations"} <= tables)


if __name__ == "__main__":
    unittest.main()
