# -*- coding: utf-8 -*-
"""Estimation indicative de marché pour les biens immobiliers.

Sources publiques, sans clé d'API :
- Géocodage / géocodage inverse : OpenStreetMap Nominatim.
- Prix médians récents par type (2013-2024) : Statbel, ventes par secteur
  statistique (`TF_IMMO_SECTOR`), agrégées par commune (NIS à 5 chiffres) et
  par arrondissement (2 premiers chiffres du NIS).
- Prix médians communaux historiques (2010-2017, y compris les terrains à
  bâtir au m²) : Statbel, ventes par commune.

Les fichiers sont agrégés une seule fois puis mis en cache dans
`instance/marche_cache.json.gz`. Le cache est reconstruit automatiquement
s'il a plus de 30 jours ou s'il est absent.

Les petites communes n'ont pas toujours de prix médian récent (secret
statistique). Dans ce cas, leur dernier prix communal connu est recalé sur
l'évolution de l'arrondissement pour l'année la plus récente.

L'estimation produite est INDICATIVE : elle ne remplace pas une expertise
immobilière. Elle est calculée à partir du prix médian local pour un type de
bien comparable, puis ajustée par l'état, la surface, l'étage, le statut, le
PEB, les équipements et les surfaces annexes (garage, caves, parking), avec
une valorisation du terrain excédentaire. Le prix d'achat, qui est une
transaction réelle sur le bien, est croisé avec ce modèle (et indexé sur
l'évolution du marché local si l'année d'acquisition est connue).
"""

from __future__ import annotations

import gzip
import io
import json
import threading
import time
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import openpyxl
import requests

BASE_DIR = Path(__file__).resolve().parent
CACHE_PATH = Path(BASE_DIR / "instance" / "marche_cache.json.gz")
CACHE_MAX_AGE_DAYS = 30

URL_SECTEUR = "https://statbel.fgov.be/sites/default/files/files/opendata/Immo%20sector/TF_IMMO_SECTOR.zip"
URL_COMMUNES = "https://statbel.fgov.be/sites/default/files/files/opendata/Verkoop%20van%20onroerende%20goederen%20per%20gemeente%20%282010-2019%29/immo_by_municipality_2010-2019.xlsx"
URL_NOMINATIM = "https://nominatim.openstreetmap.org/search"
URL_NOMINATIM_INVERSE = "https://nominatim.openstreetmap.org/reverse"
AGENT = "GestiMenage/1.0 (application locale de budget familial)"
DELAI_RESEAU = 25
INTERVALLE_NOMINATIM = 1.1

TYPES_MARCHE = {
    "B001": "Maisons avec 2 ou 3 façades",
    "B002": "Maisons avec 4 façades ou plus (villas)",
    "B00A": "Toutes les maisons (hors appartements)",
    "B015": "Appartements",
    "T001": "Terrains à bâtir (prix au m²)",
}

# Types du fichier communal historique (libellé français -> code).
TYPES_HISTORIQUE = {
    "maisons d'habitation": "B001",
    "villas, bungalows, maisons de campagne": "B002",
    "appartements, flats, studios": "B015",
    "terrains à bâtir": "T001",
}

# Surfaces de référence pour l'ajustement (moyennes courantes, indicatives).
SURFACE_REFERENCE = {"maison": 180.0, "appartement": 85.0}

FACTEUR_ETAT = {
    "Excellent": 1.08,
    "Bon": 1.00,
    "À rafraîchir": 0.90,
    "À rénover": 0.80,
    "En travaux": 0.88,
    "Autre": 0.95,
}

# Statut général du bien (modeste à prestigieux).
FACTEUR_STANDING = {
    "Modeste": 0.90,
    "Normal": 1.00,
    "Élevé": 1.07,
    "Prestigieux": 1.15,
}

# Valeur énergétique PEB (label -> coefficient indicatif).
FACTEUR_PEB = {
    "A+++": 1.06, "A++": 1.05, "A+": 1.04, "A": 1.03, "B": 1.02,
    "C": 1.00, "D": 0.98, "E": 0.96, "F": 0.94, "G": 0.92,
}

# Équipements : bonus en fraction du prix médian de référence.
BONUS_EQUIPEMENTS = {"pool": 0.03, "solar_panels": 0.01, "equipped_kitchen": 0.01}

# Surfaces annexes : valeur au m² en fraction du prix au m² du bâti de référence.
COEF_M2_ANNEXES = {"garage_area_m2": 0.10, "cellar_area_m2": 0.06, "parking_area_m2": 0.04}

# Terrain : parcelle type déjà comprise dans le prix médian d'une maison, et
# coefficient de valorisation du terrain excédentaire (un jardin vaut moins
# qu'un terrain à bâtir).
TERRAIN_INCLUS_MAISON = 400.0
COEF_TERRAIN_SUPPLEMENT = 0.35
COEF_TERRAIN_SUPPLEMENT_REPLI = 0.06

# Part du prix d'achat (transaction réelle sur le bien) dans l'estimation finale.
POIDS_PRIX_ACHAT = 0.40

# Terrain : coefficient appliqué au prix/m² "à bâtir" selon le statut.
COEF_STATUT_TERRAIN = {"À bâtir": 1.0, "Autre": 0.35}

# Repli si aucun prix/m² de terrain n'est disponible : part de la valeur du
# bâti médian attribuée au terrain.
COEF_TERRAIN_REPLI = {"À bâtir": 0.35, "Autre": 0.12}

_verrou_nominatim = threading.Lock()
_dernier_appel_nominatim = [0.0]


class MarcheIndisponible(Exception):
    """Erreur lisible lorsque l'estimation ne peut pas être calculée."""


def _sans_accents(texte: str) -> str:
    return unicodedata.normalize("NFD", texte or "").encode("ascii", "ignore").decode().lower().strip()


def _attendre_nominatim() -> None:
    with _verrou_nominatim:
        ecart = time.time() - _dernier_appel_nominatim[0]
        if ecart < INTERVALLE_NOMINATIM:
            time.sleep(INTERVALLE_NOMINATIM - ecart)
        _dernier_appel_nominatim[0] = time.time()


def _parse_float(valeur: str) -> float | None:
    texte = (valeur or "").strip().replace(",", ".")
    if not texte:
        return None
    try:
        return float(texte)
    except ValueError:
        return None


def _parse_int(valeur: str) -> int:
    texte = (valeur or "").strip()
    if not texte:
        return 0
    try:
        return int(float(texte.replace(",", ".")))
    except ValueError:
        return 0


def geocoder(adresse: str, code_postal: str = "", ville: str = "", pays: str = "Belgique") -> dict:
    """Géocode une adresse via Nominatim. Retourne lat/lng, libellé et infos."""
    adresse = (adresse or "").strip()
    code_postal = (code_postal or "").strip()
    ville = (ville or "").strip()
    pays = (pays or "").strip()
    adresse_norm = _sans_accents(adresse)
    morceaux = []
    if adresse:
        morceaux.append(adresse)
    if code_postal and code_postal not in adresse:
        morceaux.append(code_postal)
    if ville and _sans_accents(ville) not in adresse_norm:
        morceaux.append(ville)
    if pays and "belg" not in adresse_norm:
        morceaux.append(pays)
    requete = ", ".join(morceaux)
    if not requete:
        raise MarcheIndisponible("Indiquez une adresse à localiser.")
    _attendre_nominatim()
    try:
        reponse = requests.get(
            URL_NOMINATIM,
            params={"q": requete, "format": "jsonv2", "limit": 1, "addressdetails": 1, "extratags": 1},
            headers={"User-Agent": AGENT},
            timeout=DELAI_RESEAU,
        )
        reponse.raise_for_status()
        resultats = reponse.json()
    except requests.RequestException as exc:
        raise MarcheIndisponible("Le service de géocodage est momentanément indisponible.") from exc
    if not resultats:
        raise MarcheIndisponible("Adresse introuvable. Vérifiez la rue, le code postal et la commune.")
    premier = resultats[0]
    adresse_detail = premier.get("address") or {}
    extra = premier.get("extratags") or {}
    nis_brut = extra.get("ref:INS") or ""
    commune = (
        adresse_detail.get("town")
        or adresse_detail.get("city")
        or adresse_detail.get("municipality")
        or adresse_detail.get("village")
        or ""
    )
    resultat = {
        "latitude": float(premier["lat"]),
        "longitude": float(premier["lon"]),
        "display_name": premier.get("display_name") or requete,
        "postal_code": adresse_detail.get("postcode") or code_postal or "",
        "city": commune or ville or "",
        "country_code": (adresse_detail.get("country_code") or "").lower(),
        "nis_code": nis_brut[:5] if len(nis_brut) >= 5 and nis_brut[:5].isdigit() else "",
        "commune_name": commune,
    }
    if not resultat["nis_code"]:
        # Le géocodage direct ne renvoie pas toujours le code INS : on le
        # complète par un géocodage inverse (qui l'expose dans ses extratags).
        try:
            complement = inverser_geocodage(resultat["latitude"], resultat["longitude"])
        except MarcheIndisponible:
            complement = {}
        for cle in ("nis_code", "commune_name", "postal_code", "city", "country_code"):
            if not resultat.get(cle) and complement.get(cle):
                resultat[cle] = complement[cle]
    return resultat


def inverser_geocodage(latitude: float, longitude: float) -> dict:
    """Géocodage inverse : commune, code postal et code NIS (Belgique)."""
    _attendre_nominatim()
    try:
        reponse = requests.get(
            URL_NOMINATIM_INVERSE,
            params={"lat": latitude, "lon": longitude, "format": "jsonv2", "addressdetails": 1, "extratags": 1, "zoom": 12},
            headers={"User-Agent": AGENT},
            timeout=DELAI_RESEAU,
        )
        reponse.raise_for_status()
        donnees = reponse.json()
    except requests.RequestException as exc:
        raise MarcheIndisponible("Le service de géocodage inverse est momentanément indisponible.") from exc
    adresse = donnees.get("address") or {}
    extra = donnees.get("extratags") or {}
    nis_brut = extra.get("ref:INS") or ""
    commune = (
        adresse.get("town")
        or adresse.get("city")
        or adresse.get("municipality")
        or adresse.get("village")
        or ""
    )
    return {
        "latitude": float(donnees.get("lat", latitude)),
        "longitude": float(donnees.get("lon", longitude)),
        "display_name": donnees.get("display_name") or "",
        "postal_code": adresse.get("postcode") or "",
        "city": commune,
        "country_code": (adresse.get("country_code") or "").lower(),
        "nis_code": nis_brut[:5] if len(nis_brut) >= 5 and nis_brut[:5].isdigit() else "",
        "commune_name": commune,
    }


def _ajouter_agregat(cumul: dict, zone: str, annee: int, type_bien: str, transactions: int, p25, p50, p75) -> None:
    """Cumule des prix médians pondérés par le nombre de transactions."""
    entree = cumul.setdefault(zone, {}).setdefault(str(annee), {}).setdefault(
        type_bien, [0, 0.0, 0.0, 0, 0.0, 0.0, 0.0]
    )
    entree[0] += transactions
    if p25 is not None:
        entree[1] += p25 * transactions
        entree[2] += transactions
    entree[3] += p50 * transactions
    entree[4] += transactions
    if p75 is not None:
        entree[5] += p75 * transactions
        entree[6] += transactions


def _finaliser_agregat(cumul: dict) -> dict:
    """Transforme les cumuls en {zone: {annee: {type: [tx, p25, p50, p75]}}}."""
    resultat: dict[str, dict[str, dict[str, list]]] = {}
    for zone, par_annee in cumul.items():
        annees: dict[str, dict[str, list]] = {}
        for annee, par_type in par_annee.items():
            for type_bien, valeurs in par_type.items():
                tx, s25, w25, s50, w50, s75, w75 = valeurs
                if w50 <= 0:
                    continue
                annees.setdefault(str(annee), {})[type_bien] = [
                    tx,
                    round(s25 / w25) if w25 else None,
                    round(s50 / w50),
                    round(s75 / w75) if w75 else None,
                ]
        if annees:
            resultat[zone] = annees
    return resultat


def _agreger_secteurs(contenu_zip: bytes) -> tuple[dict, dict, list[int]]:
    """Agrège le fichier par secteur en prix médians par commune et arrondissement."""
    cumul_communes: dict = {}
    cumul_arrondissements: dict = {}
    annees: set[int] = set()
    with zipfile.ZipFile(io.BytesIO(contenu_zip)) as archive:
        nom = next((n for n in archive.namelist() if n.lower().endswith(".txt")), archive.namelist()[0])
        with archive.open(nom) as flux:
            entete = flux.readline()
            if not entete:
                return {}, {}, []
            for brut in flux:
                ligne = brut.decode("latin-1").rstrip("\r\n")
                if not ligne:
                    continue
                parties = ligne.split(";")
                if len(parties) < 9:
                    continue
                code_secteur = parties[0].strip()
                if len(code_secteur) < 5 or not code_secteur[:5].isdigit():
                    continue
                nis = code_secteur[:5]
                arrondissement = nis[:2]
                try:
                    annee = int(parties[1])
                except ValueError:
                    continue
                type_bien = parties[2].strip()
                if type_bien not in TYPES_MARCHE or type_bien == "T001":
                    continue
                transactions = _parse_int(parties[5])
                if transactions <= 0:
                    continue
                p25 = _parse_float(parties[6])
                p50 = _parse_float(parties[7])
                p75 = _parse_float(parties[8])
                if p50 is None:
                    continue
                annees.add(annee)
                _ajouter_agregat(cumul_communes, nis, annee, type_bien, transactions, p25, p50, p75)
                _ajouter_agregat(cumul_arrondissements, arrondissement, annee, type_bien, transactions, p25, p50, p75)

    return _finaliser_agregat(cumul_communes), _finaliser_agregat(cumul_arrondissements), sorted(annees)


def _agreger_historique(contenu_xlsx: bytes) -> tuple[dict, list[int]]:
    """Agrège le fichier communal historique (2010-2017, annuel) par commune."""
    cumul: dict = {}
    annees: set[int] = set()
    classeur = openpyxl.load_workbook(io.BytesIO(contenu_xlsx), read_only=True, data_only=True)
    try:
        feuille = classeur[classeur.sheetnames[0]]
        lignes = feuille.iter_rows(values_only=True)
        next(lignes, None)
        for ligne in lignes:
            if not ligne or len(ligne) < 16:
                continue
            if str(ligne[6] or "").strip() != "Y":
                continue
            type_fr = str(ligne[2] or "").strip().lower()
            code = TYPES_HISTORIQUE.get(type_fr)
            if not code:
                continue
            nis = str(ligne[3] or "").strip()
            if len(nis) != 5 or not nis.isdigit():
                continue
            try:
                annee = int(ligne[0])
            except (TypeError, ValueError):
                continue
            p50 = ligne[14]
            if p50 is None:
                continue
            try:
                p50 = float(p50)
                p25 = float(ligne[13]) if ligne[13] is not None else None
                p75 = float(ligne[15]) if ligne[15] is not None else None
                transactions = int(float(ligne[8] or 0))
            except (TypeError, ValueError):
                continue
            if p50 <= 0:
                continue
            transactions = max(transactions, 1)
            annees.add(annee)
            _ajouter_agregat(cumul, nis, annee, code, transactions, p25, p50, p75)
    finally:
        classeur.close()

    resultat = _finaliser_agregat(cumul)
    # "Toutes les maisons" (B00A) = fusion pondérée de B001 et B002.
    for par_annee in resultat.values():
        for par_type in par_annee.values():
            b001 = par_type.get("B001")
            b002 = par_type.get("B002")
            if not b001 and not b002:
                continue
            if b001 and b002:
                tx1, tx2 = b001[0], b002[0]
                total = tx1 + tx2
                if total > 0:
                    par_type["B00A"] = [
                        total,
                        round(((b001[1] or b001[2]) * tx1 + (b002[1] or b002[2]) * tx2) / total),
                        round((b001[2] * tx1 + b002[2] * tx2) / total),
                        round(((b001[3] or b001[2]) * tx1 + (b002[3] or b002[2]) * tx2) / total),
                    ]
            else:
                par_type["B00A"] = list(b001 or b002)
    return resultat, sorted(annees)


def charger_donnees(force: bool = False) -> dict:
    """Charge le cache de marché ; le reconstruit s'il est absent ou périmé."""
    if CACHE_PATH.exists() and not force:
        try:
            age = time.time() - CACHE_PATH.stat().st_mtime
            if age < CACHE_MAX_AGE_DAYS * 86400:
                with gzip.open(CACHE_PATH, "rt", encoding="utf-8") as flux:
                    donnees_cache = json.load(flux)
                if "arrondissements" in donnees_cache and "communes_historique" in donnees_cache:
                    return donnees_cache
        except (OSError, ValueError):
            pass

    erreurs = []
    try:
        reponse = requests.get(URL_SECTEUR, headers={"User-Agent": AGENT}, timeout=90)
        reponse.raise_for_status()
        communes, arrondissements, annees = _agreger_secteurs(reponse.content)
    except requests.RequestException as exc:
        erreurs.append(str(exc))
        communes, arrondissements, annees = {}, {}, []

    try:
        reponse = requests.get(URL_COMMUNES, headers={"User-Agent": AGENT}, timeout=120)
        reponse.raise_for_status()
        communes_historique, annees_historique = _agreger_historique(reponse.content)
    except (requests.RequestException, ValueError) as exc:
        erreurs.append(str(exc))
        communes_historique, annees_historique = {}, []

    if not communes and not communes_historique:
        raise MarcheIndisponible("Impossible de télécharger les données Statbel pour le moment.")

    donnees = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "Statbel — Ventes de biens immobiliers (secteur statistique 2013-2024 + commune 2010-2017)",
        "source_url": "https://statbel.fgov.be/fr/open-data",
        "years": annees,
        "years_historique": annees_historique,
        "types": TYPES_MARCHE,
        "communes": communes,
        "arrondissements": arrondissements,
        "communes_historique": communes_historique,
    }
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(CACHE_PATH, "wt", encoding="utf-8") as flux:
        json.dump(donnees, flux, ensure_ascii=False, separators=(",", ":"))
    return donnees


def statut_cache() -> dict:
    vide = {
        "available": False,
        "generated_at": None,
        "communes": 0,
        "arrondissements": 0,
        "communes_historique": 0,
        "years": [],
        "years_historique": [],
    }
    if not CACHE_PATH.exists():
        return vide
    try:
        with gzip.open(CACHE_PATH, "rt", encoding="utf-8") as flux:
            donnees = json.load(flux)
    except (OSError, ValueError):
        return vide
    return {
        "available": True,
        "generated_at": donnees.get("generated_at"),
        "communes": len(donnees.get("communes") or {}),
        "arrondissements": len(donnees.get("arrondissements") or {}),
        "communes_historique": len(donnees.get("communes_historique") or {}),
        "years": donnees.get("years") or [],
        "years_historique": donnees.get("years_historique") or [],
        "source": donnees.get("source"),
    }


def _choisir_type(property_data: dict) -> tuple[str | None, str]:
    """Retourne (code Statbel, libellé de méthode) pour le type de bien."""
    type_bien = (property_data.get("property_type") or "").strip()
    facades = property_data.get("facades")
    try:
        facades = int(facades) if facades not in (None, "") else None
    except (TypeError, ValueError):
        facades = None
    if type_bien == "Maison":
        if facades is not None and facades >= 4:
            return "B002", "maison 4 façades ou plus"
        return "B001", "maison 2 ou 3 façades"
    if type_bien == "Villa":
        return "B002", "villa (maison 4 façades ou plus)"
    if type_bien == "Appartement":
        return "B015", "appartement"
    if type_bien == "Immeuble":
        return "B015", "immeuble (référence appartements)"
    if type_bien in ("Garage", "Parking", "Autre"):
        return "B00A", f"{type_bien.lower()} (référence maisons, faute de statistique dédiée)"
    return "B00A", type_bien or "bien"


def _serie_commune(par_annee: dict, code: str) -> dict[int, list]:
    serie = {}
    for annee_txt, par_type in par_annee.items():
        if code in par_type:
            try:
                serie[int(annee_txt)] = par_type[code]
            except ValueError:
                continue
    return serie


def _serie_avec_repli(par_annee: dict, codes: list[str]) -> tuple[dict[int, list], str | None]:
    for code in codes:
        serie = _serie_commune(par_annee, code)
        if serie:
            return serie, code
    return {}, None


def _facteur_surface(surface: float | None, type_bien: str) -> tuple[float, str]:
    if not surface or surface <= 0:
        return 1.0, ""
    if type_bien in ("Appartement",):
        reference = SURFACE_REFERENCE["appartement"]
    elif type_bien in ("Terrain", "Garage", "Parking"):
        return 1.0, ""
    else:
        reference = SURFACE_REFERENCE["maison"]
    ratio = surface / reference
    facteur = max(0.65, min(2.0, ratio ** 0.7))
    return facteur, f"surface {surface:.0f} m² (référence {reference:.0f} m²)"


def _flag_marche(valeur) -> bool:
    return valeur in (True, 1, "1", "true", "on", "oui")


def _nombre_positif(valeur) -> float | None:
    if valeur in (None, ""):
        return None
    try:
        nombre = float(valeur)
    except (TypeError, ValueError):
        return None
    return nombre if nombre > 0 else None


def _facteur_standing(standing: str | None) -> tuple[float, str]:
    texte = (standing or "").strip()
    if not texte:
        return 1.0, ""
    return FACTEUR_STANDING.get(texte, 1.0), f"statut « {texte} »"


def _facteur_peb(peb: str | None) -> tuple[float, str]:
    texte = (peb or "").strip()
    if not texte:
        return 1.0, ""
    return FACTEUR_PEB.get(texte, 1.0), f"PEB {texte}"


def _prix_m2_reference(base_median: float, type_bien: str) -> float:
    reference = SURFACE_REFERENCE["appartement"] if type_bien == "Appartement" else SURFACE_REFERENCE["maison"]
    return base_median / reference if reference else base_median


def _prix_m2_terrain_local(par_hist: dict, par_arr: dict) -> float | None:
    """Prix au m² du terrain à bâtir local, recalé sur l'arrondissement."""
    serie_t, _ = _serie_avec_repli(par_hist, ["T001"])
    if not serie_t:
        return None
    annee_hist = max(serie_t)
    prix = serie_t[annee_hist][2]
    if not prix:
        return None
    serie_arr, _ = _serie_la_plus_recente(par_arr, ["B00A", "B001", "B002"])
    if serie_arr:
        annee_arr = max(serie_arr)
        annee_ref = _annee_proche(serie_arr, annee_hist, tolerance=3)
        if annee_ref and serie_arr[annee_ref][2]:
            prix *= max(0.6, min(2.0, serie_arr[annee_arr][2] / serie_arr[annee_ref][2]))
    return prix


def _indice_evolution(serie: dict[int, list], annee_depart: int, annee_arrivee: int) -> float | None:
    """Facteur d'évolution du marché local entre deux années (borné)."""
    annees = sorted(annee for annee, valeurs in serie.items() if valeurs and valeurs[2])
    if len(annees) < 2:
        return None
    depart = min(annees, key=lambda annee: (abs(annee - annee_depart), annee))
    arrivee = min(annees, key=lambda annee: (abs(annee - annee_arrivee), -annee))
    if depart == arrivee or not serie[depart][2]:
        return None
    return max(0.7, min(1.8, serie[arrivee][2] / serie[depart][2]))


def _facteur_etage(etage: str | None, type_bien: str) -> tuple[float, str]:
    if type_bien != "Appartement" or not etage:
        return 1.0, ""
    texte = (etage or "").strip().lower()
    if texte in ("rez", "rdc", "rez-de-chaussée", "0"):
        niveau = 0
    else:
        chiffres = "".join(caractere for caractere in texte if caractere.isdigit())
        if not chiffres:
            return 1.0, ""
        niveau = int(chiffres[:2])
    if niveau <= 0:
        return 0.97, "rez-de-chaussée"
    if niveau <= 2:
        return 1.0, f"étage {niveau}"
    if niveau <= 5:
        return 1.03, f"étage {niveau}"
    return 1.05, f"étage {niveau}"


def _surface_terrain(property_data: dict) -> float | None:
    surface = property_data.get("surface_m2")
    if surface not in (None, ""):
        try:
            valeur = float(surface)
            if valeur > 0:
                return valeur
        except (TypeError, ValueError):
            pass
    longueur = property_data.get("land_length")
    largeur = property_data.get("land_width")
    profondeur = property_data.get("land_depth")

    def positif(valeur) -> float | None:
        if valeur in (None, ""):
            return None
        try:
            nombre = float(valeur)
            return nombre if nombre > 0 else None
        except (TypeError, ValueError):
            return None

    valeurs = {"longueur": positif(longueur), "largeur": positif(largeur), "profondeur": positif(profondeur)}
    if valeurs["longueur"] and valeurs["largeur"]:
        return round(valeurs["longueur"] * valeurs["largeur"], 2)
    if valeurs["longueur"] and valeurs["profondeur"]:
        return round(valeurs["longueur"] * valeurs["profondeur"], 2)
    if valeurs["largeur"] and valeurs["profondeur"]:
        return round(valeurs["largeur"] * valeurs["profondeur"], 2)
    return None


ANNEE_MIN_RECENTE = 2020

LIBELLES_SOURCE = {
    "commune": "prix médian communal",
    "commune_historique_extrapolee": "prix communal extrapolé selon l’arrondissement",
    "arrondissement": "prix médian de l’arrondissement (données communales indisponibles)",
    "commune_historique": "dernière donnée communale disponible",
    "terrain": "prix au m² des terrains à bâtir",
    "proxy_maison": "proxy basé sur le prix bâti local",
}


def _annee_proche(serie: dict[int, list], cible: int, tolerance: int = 2) -> int | None:
    """Année de la série la plus proche de `cible` (dans la tolérance)."""
    candidates = [annee for annee, valeurs in serie.items() if valeurs[2] and abs(annee - cible) <= tolerance]
    if not candidates:
        return None
    return min(candidates, key=lambda annee: (abs(annee - cible), -annee))


def _variations(serie: dict[int, list], annee: int | None = None) -> tuple[float | None, float | None]:
    """Variations du prix médian sur 1 an et sur ~5 ans (en %)."""
    if not serie:
        return None, None
    if annee is None:
        annee = max(serie)
    valeurs = serie.get(annee)
    if not valeurs or not valeurs[2]:
        return None, None
    median = valeurs[2]
    precedent = serie.get(annee - 1)
    var1 = round((median - precedent[2]) / precedent[2] * 100, 1) if precedent and precedent[2] else None
    base = None
    for candidat in range(annee - 5, annee):
        if candidat in serie and serie[candidat][2]:
            base = candidat
            break
    var5 = round((median - serie[base][2]) / serie[base][2] * 100, 1) if base is not None else None
    return var1, var5


def _fmt_pct(valeur: float, signe: bool = True) -> str:
    texte = f"{valeur:+.1f}" if signe else f"{valeur:.1f}"
    return texte.replace(".", ",") + " %"


def _fmt_dec(valeur: float, decimales: int = 2) -> str:
    return f"{valeur:.{decimales}f}".replace(".", ",")


def _fmt_entier(valeur: float) -> str:
    return f"{valeur:,.0f}".replace(",", " ")


def _texte_tendance(var1: float | None, annee: int | None) -> str:
    if var1 is None or annee is None:
        return "Tendance non disponible (données historiques insuffisantes)"
    suffixe = f"{_fmt_pct(var1)} sur un an ({annee} vs {annee - 1})"
    if var1 >= 4:
        return f"Marché en nette hausse : {suffixe}"
    if var1 >= 1:
        return f"Marché en légère hausse : {suffixe}"
    if var1 <= -4:
        return f"Marché en nette baisse : {suffixe}"
    if var1 <= -1:
        return f"Marché en légère baisse : {suffixe}"
    return f"Marché stable : {suffixe}"


def _serie_la_plus_recente(par_annee: dict, codes: list[str]) -> tuple[dict, str | None]:
    """Parmi plusieurs codes de repli, retient la série dont l'année la plus
    récente est la plus élevée (à égalité, le code le plus spécifique)."""
    meilleure: dict = {}
    meilleur_code = None
    meilleure_annee = -1
    for code in codes:
        serie = _serie_commune(par_annee, code)
        if not serie:
            continue
        dernier = max(serie)
        if dernier > meilleure_annee:
            meilleure, meilleur_code, meilleure_annee = serie, code, dernier
    return meilleure, meilleur_code


def _reference_marche(par_commune: dict, par_arr: dict, par_hist: dict, chaine: list[str]) -> dict | None:
    """Sélectionne la meilleure référence de prix : commune récente, historique
    recalé sur l'arrondissement, arrondissement, puis historique brut."""
    serie_directe, code_direct = _serie_avec_repli(par_commune, chaine)
    if serie_directe and max(serie_directe) >= ANNEE_MIN_RECENTE:
        annee = max(serie_directe)
        valeurs = serie_directe[annee]
        return {
            "base_median": valeurs[2],
            "p25": valeurs[1],
            "p75": valeurs[3],
            "transactions": valeurs[0],
            "annee": annee,
            "source": "commune",
            "code": code_direct,
            "trend_serie": serie_directe,
            "notes": [],
            "annee_historique": None,
        }

    serie_hist, code_hist = _serie_avec_repli(par_hist, chaine)
    if serie_hist:
        annee_hist = max(serie_hist)
        median_hist = serie_hist[annee_hist][2]
        codes_arr = [code_hist] + [c for c in ("B00A", "B001", "B002", "B015") if c != code_hist]
        serie_arr, code_arr = _serie_la_plus_recente(par_arr, codes_arr)
        if serie_arr:
            annee_arr = max(serie_arr)
            annee_ref = _annee_proche(serie_arr, annee_hist, tolerance=3)
            if annee_ref and serie_arr[annee_ref][2]:
                facteur = serie_arr[annee_arr][2] / serie_arr[annee_ref][2]
                facteur = max(0.6, min(2.0, facteur))
                valeurs_hist = serie_hist[annee_hist]
                median_hist_txt = f"{median_hist:,.0f}".replace(",", " ")
                notes = [
                    f"Prix communal {annee_hist} ({median_hist_txt} €) recalé sur l’évolution de l’arrondissement "
                    f"{annee_ref}→{annee_arr} (×{_fmt_dec(facteur)})."
                ]
                return {
                    "base_median": median_hist * facteur,
                    "p25": (valeurs_hist[1] or median_hist * 0.8) * facteur,
                    "p75": (valeurs_hist[3] or median_hist * 1.2) * facteur,
                    "transactions": valeurs_hist[0],
                    "annee": annee_arr,
                    "source": "commune_historique_extrapolee",
                    "code": code_hist,
                    "trend_serie": serie_arr,
                    "notes": notes,
                    "annee_historique": annee_hist,
                }
        valeurs_hist = serie_hist[annee_hist]
        return {
            "base_median": median_hist,
            "p25": valeurs_hist[1],
            "p75": valeurs_hist[3],
            "transactions": valeurs_hist[0],
            "annee": annee_hist,
            "source": "commune_historique",
            "code": code_hist,
            "trend_serie": serie_hist,
            "notes": [f"Dernière donnée communale disponible : {annee_hist}."],
            "annee_historique": annee_hist,
        }

    serie_arr, code_arr = _serie_la_plus_recente(par_arr, chaine)
    if serie_arr:
        annee = max(serie_arr)
        valeurs = serie_arr[annee]
        return {
            "base_median": valeurs[2],
            "p25": valeurs[1],
            "p75": valeurs[3],
            "transactions": valeurs[0],
            "annee": annee,
            "source": "arrondissement",
            "code": code_arr,
            "trend_serie": serie_arr,
            "notes": ["Données communales récentes indisponibles : référence de l’arrondissement."],
            "annee_historique": None,
        }

    if serie_directe:
        annee = max(serie_directe)
        valeurs = serie_directe[annee]
        return {
            "base_median": valeurs[2],
            "p25": valeurs[1],
            "p75": valeurs[3],
            "transactions": valeurs[0],
            "annee": annee,
            "source": "commune",
            "code": code_direct,
            "trend_serie": serie_directe,
            "notes": [f"Dernière donnée communale disponible : {annee}."],
            "annee_historique": annee,
        }
    return None


def calculer_estimation(property_data: dict, donnees: dict, localisation: dict | None = None) -> dict:
    """Calcule l'estimation de marché à partir des données Statbel agrégées."""
    localisation = localisation or {}
    nis = (localisation.get("nis_code") or property_data.get("nis_code") or "").strip()
    if not nis or not nis.isdigit():
        raise MarcheIndisponible("Localisation belge introuvable (code commune NIS absent).")

    communes = donnees.get("communes") or {}
    arrondissements = donnees.get("arrondissements") or {}
    historique = donnees.get("communes_historique") or {}
    par_commune = communes.get(nis) or {}
    par_arr = arrondissements.get(nis[:2]) or {}
    par_hist = historique.get(nis) or {}
    if not par_commune and not par_arr and not par_hist:
        raise MarcheIndisponible("Aucune donnée de marché publique n’est disponible pour cette commune.")

    type_bien = (property_data.get("property_type") or "").strip()
    code, methode_type = _choisir_type(property_data)
    chaine = [code] + [c for c in ("B00A", "B001", "B002", "B015") if c != code]

    etat = (property_data.get("state") or "Bon").strip() or "Bon"
    facteur_etat = FACTEUR_ETAT.get(etat, 1.0)
    surface = None
    if property_data.get("surface_m2") not in (None, ""):
        try:
            surface = float(property_data.get("surface_m2"))
        except (TypeError, ValueError):
            surface = None
    facteur_surface, detail_surface = _facteur_surface(surface, type_bien)
    facteur_etage, detail_etage = _facteur_etage(property_data.get("floor_number"), type_bien)

    estimation = None
    fourchette_basse = None
    fourchette_haute = None
    niveau_confiance = "moyen"
    note = ""
    methodes: list[str] = []
    code_retenu = code
    transactions = 0
    base_median = None
    base_annee = None
    base_source = ""
    trend_serie: dict[int, list] = {}
    trend_annee = None
    unite_median = "€"

    if type_bien == "Terrain":
        surface_terrain = _surface_terrain(property_data)
        statut = (property_data.get("land_status") or "À bâtir").strip() or "À bâtir"
        if statut not in COEF_STATUT_TERRAIN:
            statut = "À bâtir"
        coef_statut = COEF_STATUT_TERRAIN[statut]

        serie_t, _ = _serie_avec_repli(par_hist, ["T001"])
        serie_arr, code_arr = _serie_la_plus_recente(par_arr, ["B00A", "B001", "B002"])
        serie_commune_maison, code_cm = _serie_avec_repli(par_commune, ["B00A", "B001", "B002"])

        if serie_commune_maison and max(serie_commune_maison) >= ANNEE_MIN_RECENTE:
            trend_serie = serie_commune_maison
        elif serie_arr:
            trend_serie = serie_arr
        elif serie_t:
            trend_serie = serie_t
        trend_annee = max(trend_serie) if trend_serie else None

        if not surface_terrain:
            note = "Renseignez la surface ou les dimensions du terrain pour obtenir une estimation."
            base_source = "terrain" if serie_t else "proxy_maison"
            code_retenu = "T001" if serie_t else (code_arr or code_cm or "B00A")
            methodes.append("surface du terrain manquante")
            niveau_confiance = "faible"
        elif serie_t:
            annee_hist = max(serie_t)
            valeurs_t = serie_t[annee_hist]
            prix_m2_hist = valeurs_t[2]
            prix_m2 = prix_m2_hist
            annee_prix = annee_hist
            if serie_arr:
                annee_arr = max(serie_arr)
                annee_ref = _annee_proche(serie_arr, annee_hist, tolerance=3)
                if annee_ref and serie_arr[annee_ref][2]:
                    facteur = serie_arr[annee_arr][2] / serie_arr[annee_ref][2]
                    facteur = max(0.6, min(2.0, facteur))
                    prix_m2 = prix_m2_hist * facteur
                    annee_prix = annee_arr
                    note = (
                        f"Prix au m² des terrains à bâtir (Statbel {annee_hist} : {prix_m2_hist:.0f} €/m²) "
                        f"extrapolé à {annee_arr} selon l’évolution des maisons de l’arrondissement "
                        f"{annee_ref}→{annee_arr} (×{_fmt_dec(facteur)})."
                    )
                else:
                    note = f"Prix au m² des terrains à bâtir (Statbel {annee_hist} : {prix_m2_hist:.0f} €/m²)."
            else:
                note = f"Prix au m² des terrains à bâtir (Statbel {annee_hist} : {prix_m2_hist:.0f} €/m²)."
            prix_m2_ajuste = prix_m2 * coef_statut
            estimation = round(surface_terrain * prix_m2_ajuste)
            fourchette_basse = round(estimation * 0.70)
            fourchette_haute = round(estimation * 1.30)
            code_retenu = "T001"
            transactions = valeurs_t[0]
            base_median = round(prix_m2_ajuste)
            base_annee = annee_prix
            base_source = "terrain"
            niveau_confiance = "faible"
            methodes.append(
                f"terrain {statut} : {_fmt_entier(surface_terrain)} m² × {prix_m2_ajuste:.0f} €/m² "
                f"({prix_m2:.0f} €/m² × {_fmt_dec(coef_statut)})"
            )
            if statut == "Autre":
                note += " Statut « Autre » : décote forfaitaire de 65 % appliquée, estimation très indicative."
        else:
            base_maison = None
            annee_maison = None
            code_maison = None
            tx_maison = 0
            if serie_commune_maison:
                annee_maison = max(serie_commune_maison)
                base_maison = serie_commune_maison[annee_maison][2]
                code_maison = code_cm
                tx_maison = serie_commune_maison[annee_maison][0]
            elif serie_arr:
                annee_maison = max(serie_arr)
                base_maison = serie_arr[annee_maison][2]
                code_maison = code_arr
                tx_maison = serie_arr[annee_maison][0]
            if not base_maison:
                raise MarcheIndisponible("Aucune transaction comparable n’est disponible dans cette commune.")
            coef_repli = COEF_TERRAIN_REPLI.get(statut, COEF_TERRAIN_REPLI["À bâtir"])
            prix_m2_terrain = base_maison / SURFACE_REFERENCE["maison"] * coef_repli
            estimation = round(prix_m2_terrain * surface_terrain)
            fourchette_basse = round(estimation * 0.70)
            fourchette_haute = round(estimation * 1.30)
            code_retenu = code_maison or "B00A"
            transactions = tx_maison
            base_median = round(base_maison)
            base_annee = annee_maison
            base_source = "proxy_maison"
            niveau_confiance = "faible"
            methodes.append(
                f"terrain {statut} : {_fmt_entier(surface_terrain)} m² × {prix_m2_terrain:.0f} €/m² "
                f"(proxy {coef_repli:.0%} du prix bâti médian {annee_maison})"
            )
            note = "Pas de statistique publique de prix des terrains par commune : estimation indicative basée sur le prix bâti local."
        type_libelle = TYPES_MARCHE.get(code_retenu, "Terrain")
        if code_retenu == "T001":
            unite_median = "€/m²"
            if statut == "Autre":
                type_libelle = "Terrains — référence « à bâtir » (prix au m²)"
    else:
        reference = _reference_marche(par_commune, par_arr, par_hist, chaine)
        if not reference:
            raise MarcheIndisponible("Aucune transaction comparable n’est disponible dans cette commune.")
        base_median = reference["base_median"]
        base_annee = reference["annee"]
        base_source = reference["source"]
        code_retenu = reference["code"]
        transactions = reference["transactions"]
        trend_serie = reference["trend_serie"]
        trend_annee = max(trend_serie)

        est_habitation = type_bien in ("Maison", "Villa", "Appartement", "Immeuble")
        facteur_standing, detail_standing = _facteur_standing(property_data.get("standing"))
        facteur_peb, detail_peb = _facteur_peb(property_data.get("peb"))

        # Équipements : bonus en fraction du prix médian de référence.
        bonus_equipements = 0.0
        details_equipements: list[str] = []
        if est_habitation:
            for champ, libelle, bonus in (
                ("pool", "piscine", BONUS_EQUIPEMENTS["pool"]),
                ("solar_panels", "photovoltaïque", BONUS_EQUIPEMENTS["solar_panels"]),
                ("equipped_kitchen", "cuisine équipée", BONUS_EQUIPEMENTS["equipped_kitchen"]),
            ):
                if _flag_marche(property_data.get(champ)):
                    bonus_equipements += bonus
                    details_equipements.append(f"{libelle} +{bonus:.0%}")

        # Surfaces annexes (garage, caves, parking) : valorisées au m².
        prix_m2_bati = _prix_m2_reference(base_median, type_bien)
        plus_values = 0.0
        details_annexes: list[str] = []
        if est_habitation:
            for champ, libelle, coef in (
                ("garage_area_m2", "garage", COEF_M2_ANNEXES["garage_area_m2"]),
                ("cellar_area_m2", "cave", COEF_M2_ANNEXES["cellar_area_m2"]),
                ("parking_area_m2", "parking", COEF_M2_ANNEXES["parking_area_m2"]),
            ):
                surface_annexe = _nombre_positif(property_data.get(champ))
                if surface_annexe:
                    valeur_annexe = round(surface_annexe * prix_m2_bati * coef, 2)
                    plus_values += valeur_annexe
                    details_annexes.append(f"{libelle} {surface_annexe:.0f} m² (+{_fmt_entier(valeur_annexe)} €)")

        # Terrain excédentaire d'une maison : au-delà de la parcelle type déjà
        # comprise dans le prix médian, la surface supplémentaire est valorisée.
        terrain_plus = 0.0
        detail_terrain = ""
        if type_bien in ("Maison", "Villa", "Immeuble"):
            terrain_surface = _nombre_positif(property_data.get("land_area_m2"))
            if terrain_surface and terrain_surface > TERRAIN_INCLUS_MAISON:
                excedent = terrain_surface - TERRAIN_INCLUS_MAISON
                prix_m2_terrain = _prix_m2_terrain_local(par_hist, par_arr)
                if not prix_m2_terrain:
                    prix_m2_terrain = prix_m2_bati * COEF_TERRAIN_SUPPLEMENT_REPLI
                terrain_plus = round(excedent * prix_m2_terrain * COEF_TERRAIN_SUPPLEMENT, 2)
                detail_terrain = (
                    f"terrain excédentaire {excedent:.0f} m² à {_fmt_entier(prix_m2_terrain)} €/m² "
                    f"(+{_fmt_entier(terrain_plus)} €)"
                )

        ajustement = facteur_etat * facteur_surface * facteur_etage * facteur_standing * facteur_peb * (1 + bonus_equipements)
        estimation = round(base_median * ajustement + plus_values + terrain_plus)
        fourchette_basse = round((reference["p25"] or base_median * 0.8) * ajustement + plus_values + terrain_plus)
        fourchette_haute = round((reference["p75"] or base_median * 1.2) * ajustement + plus_values + terrain_plus)
        if base_source == "commune":
            niveau_confiance = "moyen" if type_bien in ("Maison", "Villa", "Appartement") else "faible"
        else:
            niveau_confiance = "faible"
        note = " ".join(reference["notes"])
        methodes.append(f"médiane {base_annee} : {round(base_median):,} €".replace(",", " "))
        if base_source == "commune_historique_extrapolee":
            methodes.append(f"prix communal {reference['annee_historique']} recalé sur l’arrondissement")
        elif base_source == "arrondissement":
            methodes.append("référence arrondissement")
        if code_retenu and code_retenu != code:
            methodes.append("type de bien de repli utilisé")
        if type_bien in ("Immeuble", "Garage", "Parking", "Autre"):
            note = (note + " " if note else "") + "Type de bien peu représenté dans les statistiques publiques : estimation très indicative."
        methodes.append(f"état « {etat} » ({_fmt_dec(facteur_etat)})")
        if detail_surface:
            methodes.append(f"{detail_surface} ({_fmt_dec(facteur_surface)})")
        if detail_etage:
            methodes.append(f"{detail_etage} ({_fmt_dec(facteur_etage)})")
        if detail_standing:
            methodes.append(f"{detail_standing} ({_fmt_dec(facteur_standing)})")
        if detail_peb:
            methodes.append(f"{detail_peb} ({_fmt_dec(facteur_peb)})")
        if details_equipements:
            methodes.append("équipements : " + ", ".join(details_equipements))
        methodes.extend(details_annexes)
        if detail_terrain:
            methodes.append(detail_terrain)
        type_libelle = TYPES_MARCHE.get(code_retenu, methode_type)

    # Prix d'achat : transaction réelle sur ce bien. Il est croisé avec le modèle
    # de marché (et indexé sur l'évolution locale si l'année d'acquisition est connue)
    # pour une estimation plus réaliste.
    prix_achat_brut = _nombre_positif(property_data.get("purchase_value"))
    prix_achat = prix_achat_brut
    poids_achat = 0.0
    if prix_achat_brut and trend_serie:
        annee_achat = None
        if property_data.get("purchase_year") not in (None, ""):
            try:
                annee_achat = int(float(property_data.get("purchase_year")))
            except (TypeError, ValueError):
                annee_achat = None
        if annee_achat and trend_annee and annee_achat != trend_annee:
            facteur = _indice_evolution(trend_serie, annee_achat, trend_annee)
            if facteur:
                prix_achat = round(prix_achat_brut * facteur, 2)
                methodes.append(
                    f"prix d’achat {_fmt_entier(prix_achat_brut)} € ({annee_achat}) actualisé à "
                    f"{_fmt_entier(prix_achat)} € selon l’évolution locale (×{_fmt_dec(facteur)})"
                )
    if prix_achat and estimation:
        ratio_achat = prix_achat / estimation
        poids_achat = POIDS_PRIX_ACHAT
        if ratio_achat < 0.5 or ratio_achat > 2:
            poids_achat = POIDS_PRIX_ACHAT / 2
        estimation_marche = estimation

        def _ancrer(valeur: float) -> float:
            return valeur * (1 - poids_achat) + prix_achat * poids_achat

        estimation = round(_ancrer(estimation))
        if fourchette_basse is not None:
            fourchette_basse = round(min(_ancrer(fourchette_basse), estimation * 0.88))
        if fourchette_haute is not None:
            fourchette_haute = round(max(_ancrer(fourchette_haute), estimation * 1.12))
        methodes.append(
            f"prix d’achat {_fmt_entier(prix_achat)} € croisé avec le modèle "
            f"({_fmt_entier(estimation_marche)} €) à {poids_achat:.0%}"
        )
    else:
        estimation_marche = estimation

    var1, var5 = _variations(trend_serie, trend_annee)
    tendance_texte = _texte_tendance(var1, trend_annee)
    annee_marche = trend_annee or base_annee

    # Rendement locatif et recommandation indicative.
    raisons: list[str] = []
    score = 0.0
    loyer = None
    occupation = (property_data.get("occupancy") or "").strip()
    if occupation == "En location":
        try:
            loyer = float(property_data.get("rent_amount") or 0)
        except (TypeError, ValueError):
            loyer = None
        if loyer and loyer > 0 and estimation and estimation > 0:
            rendement = round(loyer * 12 / estimation * 100, 1)
            raisons.append(
                f"Rendement locatif brut estimé : {_fmt_pct(rendement, False)} "
                f"({_fmt_entier(loyer)} €/mois pour {_fmt_entier(estimation)} €)"
            )
            if rendement >= 5:
                score += 2
            elif rendement >= 3.5:
                score += 1
            elif rendement < 2.5:
                score -= 1
    if var1 is not None:
        raisons.append(f"Évolution du marché local : {_fmt_pct(var1)} sur un an ({trend_annee} vs {trend_annee - 1})")
        if var1 >= 2:
            score += 1
        elif var1 <= -2:
            score -= 1
    if var5 is not None:
        raisons.append(f"Évolution sur 5 ans : {_fmt_pct(var5)}")
        if var5 >= 10:
            score += 0.5
        elif var5 <= -5:
            score -= 0.5
    if occupation == "Résidence principale":
        raisons.append("Résidence principale : l’arbitrage doit d’abord tenir compte de votre projet de vie.")
    elif occupation == "Seconde résidence":
        raisons.append("Seconde résidence : coûts d’entretien et fiscalité à prendre en compte dans l’arbitrage.")

    valeur_actuelle = None
    try:
        valeur_actuelle = float(property_data.get("current_value") or 0) or None
    except (TypeError, ValueError):
        valeur_actuelle = None
    if valeur_actuelle and estimation:
        ecart = (estimation - valeur_actuelle) / valeur_actuelle * 100
        if abs(ecart) >= 10:
            raisons.append(
                f"Valeur actuelle renseignée {'inférieure' if ecart > 0 else 'supérieure'} de {_fmt_pct(abs(ecart), False)} à l’estimation."
            )
    valeur_achat = None
    try:
        valeur_achat = float(property_data.get("purchase_value") or 0) or None
    except (TypeError, ValueError):
        valeur_achat = None
    if valeur_achat and estimation:
        plus_value = (estimation - valeur_achat) / valeur_achat * 100
        raisons.append(f"Plus-value latente estimée : {_fmt_pct(plus_value)} par rapport à la valeur d’origine.")
    if poids_achat and estimation_marche:
        raisons.append(
            f"Estimation croisée : modèle de marché {_fmt_entier(estimation_marche)} € · "
            f"prix d’achat {_fmt_entier(prix_achat_brut)} € retenu à {poids_achat:.0%}."
        )

    if score >= 1.5:
        conseil = "Plutôt garder"
    elif score <= -1:
        conseil = "Envisager la vente"
    else:
        conseil = "À surveiller"
    if occupation == "Résidence principale" and conseil == "Envisager la vente":
        conseil = "À surveiller"

    return {
        "commune_name": localisation.get("commune_name") or property_data.get("commune_name") or "",
        "nis_code": nis,
        "estimate_value": estimation,
        "estimate_low": fourchette_basse,
        "estimate_high": fourchette_haute,
        "market_year": annee_marche,
        "market_median": round(base_median) if base_median is not None else None,
        "market_median_year": base_annee,
        "market_median_unit": unite_median,
        "market_scope": base_source,
        "market_scope_label": LIBELLES_SOURCE.get(base_source, base_source),
        "market_change_1y": var1,
        "market_change_5y": var5,
        "market_trend": tendance_texte,
        "market_advice": conseil,
        "market_advice_detail": raisons,
        "market_method": " · ".join(methodes),
        "market_confidence": niveau_confiance,
        "market_note": note,
        "market_source": "Statbel (prix médians par commune/arrondissement) + OpenStreetMap/Nominatim",
        "market_disclaimer": "Estimation indicative automatique, à partir de données publiques. Elle ne remplace pas une expertise immobilière ni un conseil en investissement.",
        "market_fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "type_retenu": code_retenu,
        "type_libelle": type_libelle,
        "transactions_reference": transactions,
    }
