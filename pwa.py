# -*- coding: utf-8 -*-
"""PWA installable de GestiMénage : manifeste, icônes et service worker.

PRINCIPES (confidentialité d'abord)
-----------------------------------
- Le service worker ne met en cache QUE des ressources publiques de
  l'interface (page hors-ligne, manifeste, icônes, CSS/JS statiques).
  Aucune page authentifiée, aucune réponse d'API, aucune donnée du foyer
  n'entre dans le cache du navigateur : hors-ligne, l'application affiche
  une page d'attente en lecture seule et refuse toute écriture, sans
  jamais la mettre en file pour un envoi silencieux ultérieur.
- La production et la démo sont distinguées partout : nom, icônes
  (bandeau « DÉMO »), identifiant du manifeste et nom du cache.
- La version du cache est l'empreinte des assets servis : dès qu'un
  asset change, le service worker servi change, le navigateur l'installe
  et l'ancien cache est purgé à l'activation (invalidation par version).
- Les icônes PNG sont stockées en base64 texte (``static/pwa/icons/
  *.png.b64``), comme l'avatar de Milow : le connecteur GitHub ne pousse
  pas de binaire. Elles sont décodées par une route en liste blanche et
  vérifiées (taille + SHA-256) à chaque chargement. Ce sont des assets
  publics de l'interface, sans aucune donnée sensible ; le dépôt étant
  public, elles le sont aussi, encodées ou non.
"""
from __future__ import annotations

import base64
import hashlib
import json
from functools import lru_cache
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ICONS_DIR = BASE_DIR / "static" / "pwa" / "icons"
SW_PATH = BASE_DIR / "static" / "pwa" / "sw.js"

THEME_COLOR = "#18332e"
BACKGROUND_COLOR = "#f3f6f4"

# Nom servi -> (type MIME, taille en octets, SHA-256 du PNG décodé)
ICONS = {
    "icon-192.png": ("image/png", 7567,
                     "a16d1e51bb9099ea4ce2595a00d5e6df2cf5b29b1113bd16bf77b78b30af036a"),
    "icon-512.png": ("image/png", 15961,
                     "20ff27789005aac8216dd9cbbd9a46e6883b0c1ec89f55adfa144e64eeb0a410"),
    "icon-maskable-512.png": ("image/png", 15555,
                              "16a7f3c2dd8ed67f15efd745340768686e347b763868912c0d8f7f91a6d0fc72"),
    "icon-apple-180.png": ("image/png", 7164,
                           "4afbcffbe194c224bb828c4d0756843e8c72dc42b6946f71b65afcf9891a9c91"),
    "icon-demo-192.png": ("image/png", 9796,
                          "0fe5172f155eaf8aa0bf678fc54edbdc04a094aee9f85b2c0ca40efc97571fb7"),
    "icon-demo-512.png": ("image/png", 21919,
                          "0d000652fd24477bc7da7a2913704f0f593246a618762fe070ca823c2ac750f1"),
    "icon-demo-maskable-512.png": ("image/png", 21522,
                                   "bd5045c4030a4097fee2e225af8971f6425ee2d8b6a8b54aa395c8a675e17f94"),
    "icon-demo-apple-180.png": ("image/png", 9193,
                                "1e0fea27d0c7144c2d34b92cb5cd1fda89531b9e0bb357506ee1fc10d4de0169"),
}


def mode_name(demo: bool) -> str:
    return "demo" if demo else "production"


def icon_names(demo: bool) -> dict:
    prefix = "icon-demo" if demo else "icon"
    return {
        "192": f"{prefix}-192.png",
        "512": f"{prefix}-512.png",
        "maskable": f"{prefix}-maskable-512.png",
        "apple": f"{prefix}-apple-180.png",
    }


@lru_cache(maxsize=None)
def load_icon(name: str) -> bytes:
    """Décode une icône base64 de la liste blanche et vérifie son empreinte."""
    _mime, size, sha256 = ICONS[name]
    encoded = (ICONS_DIR / f"{name}.b64").read_text(encoding="ascii")
    data = base64.b64decode("".join(encoded.split()), validate=True)
    if len(data) != size or hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"Icône PWA corrompue : {name}")
    return data


def manifest(demo: bool) -> dict:
    """Manifeste Web App, distinct entre production et démo."""
    icons = icon_names(demo)
    return {
        "name": "GestiMénage Démo" if demo else "GestiMénage",
        "short_name": "GM Démo" if demo else "GestiMénage",
        "description": (
            "Démonstration fictive de GestiMénage, en lecture seule."
            if demo else
            "Le budget du foyer : opérations, comptes, patrimoine et projets."
        ),
        # Identifiant stable et distinct par instance : démo et production
        # installées côte à côte ne se confondent pas.
        "id": "/?pwa=demo" if demo else "/?pwa=production",
        "start_url": "/?source=pwa",
        "scope": "/",
        # Plein écran applicatif : plus de barre de navigateur, la barre
        # système (heure, batterie) reste visible.
        "display": "standalone",
        "display_override": ["standalone", "minimal-ui"],
        "orientation": "any",
        "lang": "fr",
        "dir": "ltr",
        "categories": ["finance", "productivity"],
        "theme_color": THEME_COLOR,
        "background_color": BACKGROUND_COLOR,
        "icons": [
            {"src": f"/pwa/icons/{icons['192']}", "sizes": "192x192",
             "type": "image/png", "purpose": "any"},
            {"src": f"/pwa/icons/{icons['512']}", "sizes": "512x512",
             "type": "image/png", "purpose": "any"},
            {"src": f"/pwa/icons/{icons['maskable']}", "sizes": "512x512",
             "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": "Vue d'ensemble", "url": "/#overview",
             "icons": [{"src": f"/pwa/icons/{icons['192']}",
                        "sizes": "192x192", "type": "image/png"}]},
            {"name": "Opérations", "url": "/#transactions",
             "icons": [{"src": f"/pwa/icons/{icons['192']}",
                        "sizes": "192x192", "type": "image/png"}]},
        ],
    }


def _asset_bytes(relative: str) -> bytes:
    try:
        return (BASE_DIR / relative).read_bytes()
    except OSError:
        return b""


@lru_cache(maxsize=None)
def version(demo: bool) -> str:
    """Empreinte des assets PWA : tout changement invalide le cache."""
    digest = hashlib.sha256()
    digest.update(mode_name(demo).encode())
    digest.update(json.dumps(manifest(demo), sort_keys=True).encode("utf-8"))
    for relative in ("static/pwa/sw.js", "static/js/pwa.js",
                     "static/css/app.css", "static/js/app.js",
                     "templates/offline.html"):
        digest.update(_asset_bytes(relative))
    for name in sorted(ICONS):
        digest.update(ICONS[name][2].encode())
    return digest.hexdigest()[:12]


def cache_name(demo: bool) -> str:
    return f"gestimenage-{mode_name(demo)}-{version(demo)}"


def precache_urls(demo: bool) -> list:
    """Seules ressources précachées : publiques, sans donnée du foyer."""
    icons = icon_names(demo)
    return [
        "/offline",
        "/manifest.webmanifest",
        "/static/js/pwa.js",
        f"/pwa/icons/{icons['192']}",
        f"/pwa/icons/{icons['512']}",
        f"/pwa/icons/{icons['maskable']}",
        f"/pwa/icons/{icons['apple']}",
    ]


def service_worker(demo: bool) -> str:
    """Service worker servi à la racine, versionné par empreinte d'assets."""
    source = SW_PATH.read_text(encoding="utf-8")
    return (source
            .replace("__PWA_CACHE__", cache_name(demo))
            .replace("__PWA_MODE__", mode_name(demo))
            .replace("__PWA_VERSION__", version(demo))
            .replace("__PWA_PRECACHE__", json.dumps(precache_urls(demo))))
