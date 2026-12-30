"""Avatar de Milow : image exacte de Muse, animée.

Les cinq fichiers média (image WebP et vidéos idle/working en WebM
et MP4) sont stockés en base64 dans ``assets/*.b64``, fichiers texte
versionnables tels quels, et décodés à la volée par la route
``/modules/milow/assets/<nom>``. Le personnage servi est strictement
identique aux fichiers d'origine : taille et empreinte SHA-256 sont
vérifiées par les tests.
"""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

# Nom servi -> (type MIME, taille en octets, SHA-256 du fichier décodé)
ASSETS = {
    "milow.webp": (
        "image/webp", 39488,
        "470f4d6b977bfec8d4ddc85a2ede96ff6dfda96bc49eaf7f6feac802e6e812b8"),
    "milow-idle.webm": (
        "video/webm", 41831,
        "8017720664640fc3634baf02cb6ec03f4d3f3373606c75fa4aabfd936d5f346b"),
    "milow-idle.mp4": (
        "video/mp4", 43836,
        "238467b9ab1505f2b3ae8920fc8c992d7073ca3284cd3b824653e94a5d81af79"),
    "milow-working.webm": (
        "video/webm", 48242,
        "1e43181de9089bde516f4687e3dc6eed6ad2aea651fc1ef7cc2aff8e36aa82e9"),
    "milow-working.mp4": (
        "video/mp4", 40006,
        "d989283c74d84df74c4dc294dcde4dc660928eed900892a87ea88a525b371957"),
}


@lru_cache(maxsize=None)
def load_asset(name: str) -> bytes:
    """Décode un asset base64 et vérifie taille et empreinte."""
    _mime, size, sha256 = ASSETS[name]
    encoded = (ASSETS_DIR / f"{name}.b64").read_text(encoding="ascii")
    data = base64.b64decode("".join(encoded.split()), validate=True)
    if len(data) != size or hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"Asset Milow corrompu : {name}")
    return data
