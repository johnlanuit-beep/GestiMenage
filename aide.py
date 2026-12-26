# -*- coding: utf-8 -*-
"""Aide en ligne du client : lecture de `docs/AIDE-CLIENT.md`.

Le contenu est un fichier Markdown livré avec l’application : il se relit dans
un diff et il est TOUJOURS celui de la version servie. Le rendu est fait ici,
en Python, sans dépendance : le Markdown de l’aide se limite volontairement à
ce que ce convertisseur sait faire (titres, listes, gras, code, liens).

Structure du document : `# Titre`, puis `## Groupe` (une famille de fiches) et
`### Fiche` (un sujet). Le sommaire est construit à partir des titres — pas de
liste à tenir à jour séparément, donc aucun risque d’oublier une fiche.
"""
from __future__ import annotations

import html
import os
import re
import unicodedata

FICHIER = os.path.join("docs", "AIDE-CLIENT.md")


def chemin(racine: str | None = None) -> str:
    base = racine or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, FICHIER)


def _slug(texte: str) -> str:
    normalise = unicodedata.normalize("NFD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", normalise).strip("-").lower() or "section"


def _inline(texte: str) -> str:
    """Gras, code et liens — dans cet ordre, sur du texte déjà échappé."""
    valeur = html.escape(texte)
    valeur = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", valeur)
    valeur = re.sub(r"`(.+?)`", r"<code>\1</code>", valeur)
    valeur = re.sub(r"\[(.+?)\]\(([^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', valeur)
    return valeur


def _rendre(markdown: str) -> str:
    """Markdown → HTML (le sous-ensemble utilisé par l’aide)."""
    lignes = markdown.splitlines()
    sortie: list[str] = []
    paragraphe: list[str] = []
    liste: list[str] | None = None  # "ul" ou "ol"
    liste_items: list[str] = []

    def vider_paragraphe():
        nonlocal paragraphe
        if paragraphe:
            sortie.append("<p>%s</p>" % _inline(" ".join(paragraphe)))
            paragraphe = []

    def vider_liste():
        nonlocal liste, liste_items
        if liste:
            sortie.append("<%s>%s</%s>" % (
                liste, "".join("<li>%s</li>" % item for item in liste_items), liste))
            liste, liste_items = None, []

    for ligne in lignes:
        texte = ligne.strip()
        if not texte:
            vider_paragraphe()
            vider_liste()
            continue
        if texte.startswith("# "):
            vider_paragraphe()
            vider_liste()
            sortie.append("<h1>%s</h1>" % _inline(texte[2:]))
            continue
        if texte.startswith("## "):
            vider_paragraphe()
            vider_liste()
            titre = texte[3:]
            sortie.append('<h2 id="%s">%s</h2>' % (_slug(titre), _inline(titre)))
            continue
        if texte.startswith("### "):
            vider_paragraphe()
            vider_liste()
            titre = texte[4:]
            sortie.append('<h3 id="%s">%s</h3>' % (_slug(titre), _inline(titre)))
            continue
        if texte.startswith(("- ", "* ")):
            vider_paragraphe()
            if liste != "ul":
                vider_liste()
                liste = "ul"
            liste_items.append(_inline(texte[2:]))
            continue
        if re.match(r"^\d+\.\s", texte):
            vider_paragraphe()
            if liste != "ol":
                vider_liste()
                liste = "ol"
            liste_items.append(_inline(re.sub(r"^\d+\.\s+", "", texte)))
            continue
        if texte.startswith("> "):
            vider_paragraphe()
            vider_liste()
            sortie.append("<blockquote>%s</blockquote>" % _inline(texte[2:]))
            continue
        vider_liste()
        paragraphe.append(texte)
    vider_paragraphe()
    vider_liste()
    return "\n".join(sortie)


def _sections(markdown: str) -> list[dict]:
    """Découpe le document par fiche (`###`) dans son groupe (`##`)."""
    sections: list[dict] = []
    groupe = ""
    titre = ""
    lignes: list[str] = []

    def enregistrer():
        if not titre:
            return
        contenu = "\n".join(lignes).strip()
        sections.append({
            "id": _slug(titre),
            "titre": titre,
            "groupe": groupe,
            "html": _rendre(contenu),
            "texte": re.sub(r"\s+", " ", (titre + " " + contenu)).strip(),
        })

    for ligne in markdown.splitlines():
        texte = ligne.strip()
        if texte.startswith("## ") and not texte.startswith("### "):
            enregistrer()
            groupe = texte[3:].strip()
            titre = ""
            lignes = []
        elif texte.startswith("### "):
            enregistrer()
            titre = texte[4:].strip()
            lignes = []
        elif titre:
            lignes.append(ligne)
    enregistrer()
    return sections


def charger(racine: str | None = None) -> dict:
    """Aide complète, ou état dégradé si le fichier est illisible."""
    fichier = chemin(racine)
    if not os.path.isfile(fichier):
        return {"disponible": False, "motif": "Le centre d’aide est absent de cette installation.",
                "titre": "Aide", "sections": [], "groupes": []}
    try:
        with open(fichier, encoding="utf-8") as flux:
            markdown = flux.read()
    except OSError as exc:
        return {"disponible": False, "motif": "Le centre d’aide est illisible : %s" % exc,
                "titre": "Aide", "sections": [], "groupes": []}
    titre_document = "Aide"
    for ligne in markdown.splitlines():
        if ligne.startswith("# "):
            titre_document = ligne[2:].strip()
            break
    sections = _sections(markdown)
    groupes: list[dict] = []
    for section in sections:
        if not groupes or groupes[-1]["titre"] != section["groupe"]:
            groupes.append({"titre": section["groupe"], "sections": []})
        groupes[-1]["sections"].append({"id": section["id"], "titre": section["titre"]})
    return {
        "disponible": bool(sections),
        "motif": "" if sections else "Le centre d’aide ne contient aucune fiche.",
        "titre": titre_document,
        "sections": sections,
        "groupes": groupes,
    }
