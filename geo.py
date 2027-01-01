# -*- coding: utf-8 -*-
"""Géolocalisation et adresses structurées (Lot 3 patrimoine).

Fournisseur par défaut : OpenStreetMap / Nominatim, gratuit et sans clé.
C'est un choix de base, pas un choix définitif de John : l'adresse n'est
envoyée au service que sur action explicite de l'utilisateur (bouton
« Localiser » ou sélection d'une suggestion d'autocomplétion), jamais en
arrière-plan, jamais en mode démo, et la saisie manuelle reste toujours
possible. Les tuiles de carte OpenStreetMap ne se chargent qu'à
l'ouverture explicite d'une carte (Leaflet est vendorisé dans
``static/vendor/leaflet``, aucun CDN externe).

Option Google Maps Platform (NON activée, à décider par John) :
- Places API (autocomplétion) + Geocoding API donneraient des suggestions
  souvent plus riches, mais exigent un compte Google Cloud, une clé API
  à stocker de façon sûre (jamais en clair dans le code ni dans la base),
  l'activation de la facturation (quota gratuit puis paiement à l'usage)
  et l'envoi des adresses saisies à Google.
- Branchement prévu : implémenter un fournisseur ``google`` derrière
  ``search_addresses`` / ``reverse`` ci-dessous, sélectionné par la
  variable d'environnement ``GESTIMENAGE_GEO_PROVIDER=google`` et une clé
  lue dans l'environnement (``GESTIMENAGE_GOOGLE_MAPS_KEY``), après choix
  explicite de John sur le coût et la confidentialité. Tant que ce choix
  n'est pas fait, le fournisseur reste ``osm`` et aucune clé n'est lue.

Les appels réseau sont isolés dans ``_nominatim_get`` pour être mockés en
test : aucun test n'envoie d'adresse (réelle ou fictive) à un service
externe.
"""
from __future__ import annotations

import os
import re
import threading
import time
import unicodedata
from datetime import date
from urllib.parse import quote_plus

import requests

URL_NOMINATIM_SEARCH = "https://nominatim.openstreetmap.org/search"
URL_NOMINATIM_REVERSE = "https://nominatim.openstreetmap.org/reverse"
AGENT = "GestiMenage/1.0 (application locale de budget familial)"
DELAI_RESEAU = 15
# Politique d'usage Nominatim : 1 requête/seconde maximum.
INTERVALLE_MIN = 1.1

PROVIDERS = ("osm", "google")
GEO_SOURCES = ("nominatim", "google", "clic_carte", "gps", "cadastre", "manuel", "inconnu")
GEO_PRECISIONS = ("adresse", "rue", "commune", "parcelle", "approximative", "inconnue")

_verrou = threading.Lock()
_dernier_appel = [0.0]


class GeoIndisponible(Exception):
    """Erreur lisible lorsque le géocodage ne peut pas aboutir."""


def provider() -> str:
    """Fournisseur actif. Google exige un choix explicite (voir en-tête)."""
    choix = os.environ.get("GESTIMENAGE_GEO_PROVIDER", "osm").strip().lower()
    return choix if choix in PROVIDERS else "osm"


def provider_info() -> dict:
    actif = provider()
    return {
        "provider": actif,
        "label": "OpenStreetMap / Nominatim (gratuit, sans clé)" if actif == "osm"
                 else "Google Maps Platform (clé et facturation requises)",
        "google_option": (
            "Google Maps (Places + Geocoding) est une option non activée : "
            "elle exige une clé API, un compte de facturation Google Cloud "
            "et l'envoi des adresses à Google. À activer seulement sur "
            "choix explicite, après arbitrage coût/confidentialité."
        ),
        "manual_always_possible": True,
        "tiles": "Tuiles OpenStreetMap chargées seulement à l'ouverture d'une carte.",
    }


def _attendre() -> None:
    with _verrou:
        ecart = time.time() - _dernier_appel[0]
        if ecart < INTERVALLE_MIN:
            time.sleep(INTERVALLE_MIN - ecart)
        _dernier_appel[0] = time.time()


def _nominatim_get(url: str, params: dict):
    """Seul point d'appel réseau du module (mocké en test)."""
    _attendre()
    try:
        reponse = requests.get(
            url, params=params, headers={"User-Agent": AGENT}, timeout=DELAI_RESEAU)
        reponse.raise_for_status()
        return reponse.json()
    except requests.RequestException as exc:
        raise GeoIndisponible(
            "Le service de géocodage est momentanément indisponible. "
            "La saisie manuelle de l'adresse reste possible.") from exc


def _sans_accents(texte: str) -> str:
    return unicodedata.normalize("NFD", texte or "").encode("ascii", "ignore").decode().lower()


def normalize_structured(data: dict | None) -> dict:
    """Adresse structurée rue/numéro/CP/commune/pays, nettoyée et bornée."""
    data = data if isinstance(data, dict) else {}

    def texte(cle, limite):
        return str(data.get(cle) or "").strip()[:limite]

    structured = {
        "street": texte("street", 160),
        "house_number": texte("house_number", 20),
        "postal_code": texte("postal_code", 12),
        "locality": texte("locality", 120),
        "country": texte("country", 60) or "Belgique",
    }
    structured["label"] = format_address(structured)
    return structured


def format_address(structured: dict) -> str:
    rue = " ".join(p for p in (structured.get("street", ""),
                               structured.get("house_number", "")) if p).strip()
    ville = " ".join(p for p in (structured.get("postal_code", ""),
                                 structured.get("locality", "")) if p).strip()
    morceaux = [m for m in (rue, ville) if m]
    pays = (structured.get("country") or "").strip()
    if pays and _sans_accents(pays) not in ("belgique", "belgie", "belgium", "be"):
        morceaux.append(pays)
    return ", ".join(morceaux)


def parse_free_address(text: str) -> dict:
    """Découpe prudente d'une adresse libre belge en champs structurés.

    Ne devine jamais : ce qui n'est pas reconnu reste dans ``street``.
    Ex. « Rue de Namur 1, 5310 Eghezée » → rue/numéro/CP/commune.
    """
    brut = str(text or "").strip()[:240]
    structured = {"street": "", "house_number": "", "postal_code": "",
                  "locality": "", "country": "Belgique"}
    if not brut:
        structured["label"] = ""
        return structured
    morceaux = [m.strip() for m in brut.split(",") if m.strip()]
    reste = []
    for morceau in morceaux:
        match = re.fullmatch(r"(\d{4})\s+(.+)", morceau)
        if match and not structured["postal_code"]:
            structured["postal_code"] = match.group(1)
            structured["locality"] = match.group(2).strip()[:120]
        elif _sans_accents(morceau) in ("belgique", "belgie", "belgium"):
            continue
        else:
            reste.append(morceau)
    rue = ", ".join(reste)
    match = re.fullmatch(r"(.+?)\s+(\d+[A-Za-z]?(?:[/-]\d+[A-Za-z]?)?)", rue)
    if match:
        structured["street"] = match.group(1).strip()[:160]
        structured["house_number"] = match.group(2).strip()[:20]
    else:
        structured["street"] = rue[:160]
    structured["label"] = format_address(structured) or brut
    return structured


def _structured_from_nominatim(detail: dict) -> dict:
    detail = detail or {}
    return normalize_structured({
        "street": detail.get("road") or detail.get("pedestrian") or detail.get("path") or "",
        "house_number": detail.get("house_number") or "",
        "postal_code": detail.get("postcode") or "",
        "locality": (detail.get("town") or detail.get("city")
                     or detail.get("municipality") or detail.get("village") or ""),
        "country": detail.get("country") or "Belgique",
    })


def _result_from_nominatim(item: dict, source: str = "nominatim") -> dict:
    detail = item.get("address") or {}
    extra = item.get("extratags") or {}
    nis_brut = str(extra.get("ref:INS") or "")
    structured = _structured_from_nominatim(detail)
    try:
        latitude = round(float(item["lat"]), 7)
        longitude = round(float(item["lon"]), 7)
    except (KeyError, TypeError, ValueError) as exc:
        raise GeoIndisponible("Réponse de géocodage illisible.") from exc
    precision = "adresse" if structured["house_number"] else (
        "rue" if structured["street"] else "commune")
    return {
        "latitude": latitude,
        "longitude": longitude,
        "display_name": str(item.get("display_name") or structured["label"])[:300],
        "address": structured,
        "postal_code": structured["postal_code"],
        "city": structured["locality"],
        "commune_name": structured["locality"],
        "country_code": str(detail.get("country_code") or "").lower()[:2],
        "nis_code": nis_brut[:5] if len(nis_brut) >= 5 and nis_brut[:5].isdigit() else "",
        "source": source,
        "provider": "osm",
        "precision": precision,
        "checked_at": date.today().isoformat(),
        "itinerary_url": itinerary_url(latitude, longitude),
    }


def search_addresses(query: str, limit: int = 5) -> list[dict]:
    """Autocomplétion : suggestions Nominatim (action explicite requise)."""
    requete = str(query or "").strip()[:240]
    if len(requete) < 3:
        return []
    if provider() == "google":
        raise GeoIndisponible(
            "Le fournisseur Google Maps n'est pas activé : il exige une clé "
            "API et un compte de facturation, à décider explicitement.")
    resultats = _nominatim_get(URL_NOMINATIM_SEARCH, {
        "q": requete, "format": "jsonv2", "limit": max(1, min(int(limit or 5), 8)),
        "addressdetails": 1, "extratags": 1,
    })
    if not isinstance(resultats, list):
        raise GeoIndisponible("Réponse de géocodage illisible.")
    return [_result_from_nominatim(item) for item in resultats]


def geocode(query: str, postal_code: str = "", city: str = "",
            country: str = "Belgique") -> dict:
    """Géocode une adresse ; premier résultat, structuré et sourcé."""
    morceaux = [str(query or "").strip()]
    if postal_code and str(postal_code) not in morceaux[0]:
        morceaux.append(str(postal_code).strip())
    if city and _sans_accents(str(city)) not in _sans_accents(morceaux[0]):
        morceaux.append(str(city).strip())
    if country and "belg" not in _sans_accents(", ".join(morceaux)):
        morceaux.append(str(country).strip())
    requete = ", ".join(m for m in morceaux if m)
    if not requete:
        raise GeoIndisponible("Indiquez une adresse à localiser.")
    resultats = search_addresses(requete, limit=1)
    if not resultats:
        raise GeoIndisponible(
            "Adresse introuvable. Vérifiez la rue, le code postal et la commune, "
            "ou saisissez l'adresse manuellement.")
    resultat = resultats[0]
    if not resultat["nis_code"]:
        try:
            complement = reverse(resultat["latitude"], resultat["longitude"])
        except GeoIndisponible:
            complement = {}
        for cle in ("nis_code", "commune_name", "postal_code", "city", "country_code"):
            if not resultat.get(cle) and complement.get(cle):
                resultat[cle] = complement[cle]
    return resultat


def reverse(latitude: float, longitude: float) -> dict:
    """Géocodage inverse (clic carte) : adresse structurée + commune/NIS."""
    if provider() == "google":
        raise GeoIndisponible(
            "Le fournisseur Google Maps n'est pas activé : il exige une clé "
            "API et un compte de facturation, à décider explicitement.")
    donnees = _nominatim_get(URL_NOMINATIM_REVERSE, {
        "lat": latitude, "lon": longitude, "format": "jsonv2",
        "addressdetails": 1, "extratags": 1, "zoom": 18,
    })
    if not isinstance(donnees, dict) or "lat" not in donnees:
        # Point sans adresse connue : on garde les coordonnées du clic.
        return {
            "latitude": round(float(latitude), 7),
            "longitude": round(float(longitude), 7),
            "display_name": "", "address": normalize_structured({}),
            "postal_code": "", "city": "", "commune_name": "",
            "country_code": "", "nis_code": "", "source": "clic_carte",
            "provider": "osm", "precision": "approximative",
            "checked_at": date.today().isoformat(),
            "itinerary_url": itinerary_url(latitude, longitude),
        }
    resultat = _result_from_nominatim(donnees, source="clic_carte")
    resultat["latitude"] = round(float(latitude), 7)
    resultat["longitude"] = round(float(longitude), 7)
    resultat["itinerary_url"] = itinerary_url(latitude, longitude)
    return resultat


def itinerary_url(latitude, longitude, label: str = "") -> str:
    """Lien itinéraire sortant (OpenStreetMap, sans clé, ouvert au clic)."""
    try:
        lat = float(latitude)
        lng = float(longitude)
    except (TypeError, ValueError):
        if label:
            return "https://www.openstreetmap.org/search?query=" + quote_plus(str(label)[:240])
        return ""
    return (f"https://www.openstreetmap.org/directions?engine=fossgis_osrm_car"
            f"&route=%3B{lat:.7f}%2C{lng:.7f}")


def validate_geo_fields(data: dict, prefix: str = "") -> dict:
    """Valide lat/lng + source/date/précision d'un payload (listes fermées)."""
    def pick(cle):
        return data.get(prefix + cle)

    latitude, longitude = pick("latitude"), pick("longitude")
    if latitude in (None, "") or longitude in (None, ""):
        latitude = longitude = None
    else:
        try:
            latitude = round(float(latitude), 7)
            longitude = round(float(longitude), 7)
        except (TypeError, ValueError):
            raise ValueError("Coordonnées géographiques invalides.")
        if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
            raise ValueError("Coordonnées géographiques hors limites.")
    source = str(pick("geo_source") or "").strip()
    if source and source not in GEO_SOURCES:
        raise ValueError("Source de géolocalisation inconnue.")
    precision = str(pick("geo_precision") or "").strip()
    if precision and precision not in GEO_PRECISIONS:
        raise ValueError("Précision de géolocalisation inconnue.")
    checked = str(pick("geo_checked_at") or "").strip()[:10]
    if checked:
        try:
            date.fromisoformat(checked)
        except ValueError:
            raise ValueError("La date de vérification de la localisation n'est pas valide.")
    if latitude is None:
        source = source or ""
        precision = precision or ""
        checked = checked or ""
    elif not source:
        source = "manuel"
    return {
        "latitude": latitude, "longitude": longitude,
        "geo_source": source, "geo_precision": precision or ("inconnue" if latitude is not None else ""),
        "geo_checked_at": checked,
        "geo_provider": str(pick("geo_provider") or ("osm" if source == "nominatim" else "")).strip()[:20],
    }
