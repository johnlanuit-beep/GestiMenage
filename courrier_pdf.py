# -*- coding: utf-8 -*-
"""Lettre PDF minimale (A4, Helvetica) — sans dépendance externe.

POURQUOI CE MODULE
------------------
`reportlab` n’est pas une dépendance de production (il ne sert qu’à fabriquer
l’analyse fonctionnelle). Une lettre de relance n’a besoin que de texte : un
fichier PDF valide se construit avec quatre types d’objets (catalogue, pages,
police, flux de contenu). C’est ce que fait ce module, sans rien installer.

CE QUI EST GÉRÉ
---------------
- A4 portrait, marges de 60 points, police Helvetica (F1) et Helvetica-Bold (F2) ;
- accents et symboles français : encodage cp1252, déclaré en /WinAnsiEncoding ;
- retour à la ligne automatique et passage à la page suivante ;
- en-tête (émetteur) et pied de page avec la pagination.

Ce module n’écrit que du texte : aucune donnée n’est interprétée comme du code.
"""
from __future__ import annotations

LARGEUR_PAGE = 595.0
HAUTEUR_PAGE = 842.0
MARGE = 60.0
MARGE_BAS = 58.0

# style → (police, taille, interligne)
STYLES = {
    "titre": ("F2", 14.0, 22.0),
    "sous-titre": ("F2", 11.0, 17.0),
    "gras": ("F2", 10.5, 15.0),
    "texte": ("F1", 10.5, 15.0),
    "petit": ("F1", 8.5, 12.0),
}


def _latin(texte: str) -> bytes:
    """Chaîne → octets WinAnsi (cp1252), les caractères inconnus devenant « ? »."""
    return str(texte or "").encode("cp1252", errors="replace")


def _echapper(texte: str) -> bytes:
    """Échappe les caractères réservés dans une chaîne PDF littérale."""
    return _latin(texte.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)"))


def _envelopper(texte: str, taille: float, largeur: float = LARGEUR_PAGE - 2 * MARGE) -> list[str]:
    """Découpe un paragraphe en lignes qui tiennent dans la largeur disponible.

    La largeur d’un caractère Helvetica est estimée à 0,5 × la taille : c’est
    volontairement pessimiste, une ligne n’est jamais coupée par la marge.
    """
    if not texte:
        return [""]
    caracteres = max(20, int(largeur / (taille * 0.5)))
    lignes: list[str] = []
    courante = ""
    for mot in str(texte).split(" "):
        while len(mot) > caracteres:
            if courante:
                lignes.append(courante)
                courante = ""
            lignes.append(mot[:caracteres])
            mot = mot[caracteres:]
        essai = f"{courante} {mot}".strip()
        if len(essai) <= caracteres:
            courante = essai
        else:
            lignes.append(courante)
            courante = mot
    if courante:
        lignes.append(courante)
    return lignes


def _lignes_du_texte(texte: str) -> list[tuple[str, str]]:
    """Interprète le texte de la lettre : 1re ligne en titre, « Objet : » en gras."""
    sortie: list[tuple[str, str]] = []
    titre_pris = False
    for brute in str(texte or "").splitlines():
        ligne = brute.rstrip()
        if not titre_pris and ligne.strip():
            sortie.append(("titre", ligne.strip()))
            titre_pris = True
            continue
        if not ligne.strip():
            sortie.append(("espace", ""))
        elif ligne.startswith("Objet :") or ligne.startswith("Date :"):
            sortie.append(("gras", ligne))
        else:
            sortie.append(("texte", ligne))
    return sortie


def _composer(lignes: list[tuple[str, str]]) -> list[list[tuple[str, float, float, float, str]]]:
    """Répartit les lignes sur des pages : chaque page est une liste de (police, taille, x, y, texte)."""
    pages: list[list[tuple[str, float, float, float, str]]] = []
    page: list[tuple[str, float, float, float, str]] = []
    y = HAUTEUR_PAGE - MARGE
    bas = MARGE_BAS

    def nouvelle_page() -> None:
        nonlocal page, y
        pages.append(page)
        page = []
        y = HAUTEUR_PAGE - MARGE

    for style, texte in lignes:
        if style == "espace":
            y -= 9.0
            if y < bas:
                nouvelle_page()
            continue
        police, taille, interligne = STYLES.get(style, STYLES["texte"])
        for morceau in _envelopper(texte, taille):
            if y - interligne < bas:
                nouvelle_page()
            y -= interligne
            page.append((police, taille, MARGE, y, morceau))
    pages.append(page)
    return [une for une in pages if une] or [[]]


def _flux(page: list[tuple[str, float, float, float, str]], numero: int, total: int, pied: str) -> bytes:
    """Flux de contenu d’une page (un bloc BT/ET par ligne, positions absolues)."""
    morceaux: list[bytes] = [b"BT"]
    for police, taille, x, y, texte in page:
        morceaux.append(
            b"/" + police.encode("ascii") + b" " + ("%.2f" % taille).encode("ascii") + b" Tf "
            + ("1 0 0 1 %.2f %.2f Tm " % (x, y)).encode("ascii")
            + b"(" + _echapper(texte) + b") Tj")
    morceaux.append(b"ET")
    # Pied de page : mention éventuelle à gauche, pagination à droite.
    pied_texte = pied or ""
    if total > 1:
        pied_texte = (pied_texte + "   " if pied_texte else "") + "page %d / %d" % (numero, total)
    if pied_texte:
        morceaux.append(b"BT /F1 8.00 Tf 1 0 0 1 %.2f 34.00 Tm (" % MARGE + _echapper(pied_texte) + b") Tj ET")
    return b"\n".join(morceaux)


def _assembler(objets: list[bytes]) -> bytes:
    """Concatène les objets et écrit la table des références croisées (xref)."""
    sortie = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    positions: list[int] = []
    for numero, contenu in enumerate(objets, start=1):
        positions.append(len(sortie))
        sortie += ("%d 0 obj\n" % numero).encode("ascii") + contenu + b"\nendobj\n"
    debut_xref = len(sortie)
    sortie += ("xref\n0 %d\n" % (len(objets) + 1)).encode("ascii")
    sortie += b"0000000000 65535 f \n"
    for position in positions:
        sortie += ("%010d 00000 n \n" % position).encode("ascii")
    sortie += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
               % (len(objets) + 1, debut_xref)).encode("ascii")
    return bytes(sortie)


def lettre_pdf(texte: str, *, entete: str = "", pied: str = "") -> bytes:
    """Fabrique une lettre A4 à partir d’un texte multiligne.

    `entete` est une ligne discrète en haut de page (expéditeur) ; `pied` une
    mention de bas de page. La première ligne du texte devient le titre.
    """
    lignes: list[tuple[str, str]] = []
    if entete:
        lignes.append(("petit", entete))
        lignes.append(("espace", ""))
    lignes.extend(_lignes_du_texte(texte))
    pages = _composer(lignes)

    # Objets : 1 catalogue, 2 pages, 3-4 polices, puis (page, flux) par page.
    objets: list[bytes] = []
    objets.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    enfants = " ".join("%d 0 R" % (5 + 2 * index) for index in range(len(pages)))
    objets.append(("<< /Type /Pages /Kids [%s] /Count %d >>" % (enfants, len(pages))).encode("ascii"))
    objets.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objets.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    for index, page in enumerate(pages):
        numero = index + 1
        contenu = _flux(page, numero, len(pages), pied)
        objets.append(
            ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.0f %.0f] "
             "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R >>"
             % (LARGEUR_PAGE, HAUTEUR_PAGE, 6 + 2 * index)).encode("ascii"))
        objets.append(("<< /Length %d >>\nstream\n" % len(contenu)).encode("ascii")
                      + contenu + b"\nendstream")
    return _assembler(objets)
