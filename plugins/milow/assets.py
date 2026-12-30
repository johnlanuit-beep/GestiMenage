"""Avatar de Milow : image exacte de Muse, fond transparent.

Seule l'image WebP transparente est servie : les vidéos idle/working
du MVP avaient perdu leur canal alpha à la ré-encode (fond violet de
détourage visible, carré opaque sur iPad/Safari qui ne lit pas le
WebM alpha). Le personnage est donc l'image exacte, animée en CSS
(flottement doux, plus vif pendant la réponse), ce qui se fond dans
l'écran sur tous les navigateurs, fond clair comme fond sombre.

Le fichier est stocké en base64 dans ``assets/milow.webp.b64``,
fichier texte versionnable tel quel, et décodé à la volée par la
route ``/modules/milow/assets/<nom>``. Taille et empreinte SHA-256
sont vérifiées par les tests, coins transparents compris.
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
