# -*- coding: utf-8 -*-
"""Journal des versions : ce que le client a reçu, et quand.

POURQUOI UN FICHIER JSON PLUTÔT QUE DES DONNÉES EN BASE
-------------------------------------------------------
L’écran « Nouveautés » raconte ce que le client a REÇU. Cette information ne
dépend d’aucun espace, ne change qu’à la livraison, et doit rester lisible par
un humain — y compris par quelqu’un qui n’a pas accès à l’application.

Un fichier versionné avec le code répond aux trois :
  * il est LÀ où on le déploie (`data/journal_versions.json`), donc l’écran ne
    peut pas annoncer une version que l’application ne sert pas ;
  * il se relit dans un diff, et une modification se voit en revue ;
  * il survit à une base perdue — c’est une donnée d’ÉDITEUR, pas de client.

CE MODULE NE LÈVE JAMAIS AU CHARGEMENT DE LA PAGE
--------------------------------------------------
Un journal illisible (JSON cassé lors d’une copie, entrée incomplète) ne doit
pas rendre l’écran inaccessible : on retourne un état dégradé, et le problème
se voit à l’écran plutôt que dans les journaux.
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime

FICHIER = os.path.join("data", "journal_versions.json")

TYPE_INITIALE = "initiale"
TYPE_EVOLUTION = "evolution"
TYPE_CORRECTIF = "correctif"

TYPES = {
    TYPE_INITIALE: "Version initiale",
    TYPE_EVOLUTION: "Évolution",
    TYPE_CORRECTIF: "Correctif",
}

# Ordre d’affichage des sections : d’abord ce que le client gagne, ensuite ce
# qui s’améliore, enfin ce qui est réparé.
SECTIONS = (
    ("nouveautes", "Nouveautés"),
    ("ameliorations", "Améliorations"),
    ("correctifs", "Correctifs"),
)

CHAMPS_OBLIGATOIRES = ("version", "date", "titre", "resume", "type")


class ErreurJournal(Exception):
    """Le journal est incohérent. Levée par `verifier()`, jamais au rendu."""


def chemin(racine: str | None = None) -> str:
    base = racine or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, FICHIER)


def _vide(motif: str) -> dict:
    return {
        "disponible": False,
        "motif": motif,
        "produit": "GestiMénage",
        "editeur": "LJInformatic",
        "version_actuelle": "",
        "mise_en_production_le": "",
        "mises_a_jour": [],
    }


def charger(racine: str | None = None) -> dict:
    """Journal complet, ou état dégradé si le fichier est illisible."""
    fichier = chemin(racine)
    if not os.path.isfile(fichier):
        return _vide("Le journal des versions est absent de cette installation.")
    try:
        with open(fichier, encoding="utf-8") as flux:
            donnees = json.load(flux)
    except (OSError, ValueError) as exc:
        return _vide("Le journal des versions est illisible : %s" % exc)
    if not isinstance(donnees, dict) or not donnees.get("mises_a_jour"):
        return _vide("Le journal des versions ne contient aucune entrée.")
    try:
        return normaliser(donnees)
    except ErreurJournal as exc:
        return _vide(str(exc))


def _rang(version: str) -> tuple:
    """Clé de tri numérique : « 1.10 » doit passer AVANT « 1.9 »."""
    morceaux = []
    for element in str(version or "").replace("-", ".").split("."):
        chiffres = "".join(caractere for caractere in element if caractere.isdigit())
        morceaux.append(int(chiffres) if chiffres else 0)
    while len(morceaux) < 3:
        morceaux.append(0)
    return tuple(morceaux)


def _date(texte: str):
    try:
        return datetime.strptime(str(texte)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def jours_depuis(date_texte: str, aujourd_hui: date | None = None) -> int | None:
    jour = _date(date_texte)
    if not jour:
        return None
    return (aujourd_hui or date.today() - jour).days if aujourd_hui else (date.today() - jour).days


def anciennete(date_texte: str) -> str:
    jours = jours_depuis(date_texte)
    if jours is None:
        return ""
    if jours <= 0:
        return "aujourd’hui"
    if jours == 1:
        return "hier"
    if jours < 31:
        return "il y a %d jours" % jours
    mois = jours // 30
    if mois < 12:
        return "il y a %d mois" % mois
    return "il y a %d an%s" % (mois // 12, "s" if mois >= 24 else "")


def normaliser(donnees: dict) -> dict:
    """Complète et ordonne un journal valide (version décroissante)."""
    entrees = donnees.get("mises_a_jour")
    if not isinstance(entrees, list) or not entrees:
        raise ErreurJournal("Le journal ne contient aucune mise à jour.")
    propre = []
    for item in entrees:
        if not isinstance(item, dict):
            raise ErreurJournal("Entrée de journal invalide.")
        for champ in CHAMPS_OBLIGATOIRES:
            if not str(item.get(champ) or "").strip():
                raise ErreurJournal("Entrée de journal incomplète : « %s » manquant." % champ)
        if item.get("type") not in TYPES:
            raise ErreurJournal("Type de version inconnu : « %s »." % item.get("type"))
        sections = {}
        for cle, _libelle in SECTIONS:
            valeurs = item.get(cle) or []
            if not isinstance(valeurs, list):
                raise ErreurJournal("La section « %s » doit être une liste." % cle)
            sections[cle] = [str(valeur).strip() for valeur in valeurs if str(valeur).strip()]
        propre.append({
            "version": str(item["version"]).strip(),
            "date": str(item["date"])[:10],
            "type": item["type"],
            "type_libelle": TYPES[item["type"]],
            "titre": str(item["titre"]).strip(),
            "resume": str(item["resume"]).strip(),
            "sections": sections,
            "anciennete": anciennete(str(item["date"])),
        })
    propre.sort(key=lambda entree: (_rang(entree["version"]), entree["date"]), reverse=True)
    return {
        "disponible": True,
        "motif": "",
        "produit": str(donnees.get("produit") or "GestiMénage"),
        "editeur": str(donnees.get("editeur") or "LJInformatic"),
        "version_actuelle": str(donnees.get("version_actuelle") or propre[0]["version"]),
        "mise_en_production_le": str(donnees.get("mise_en_production_le") or ""),
        "mises_a_jour": propre,
    }


def verifier(racine: str | None = None) -> list[str]:
    """Contrôle la cohérence du journal ; retourne la liste des anomalies (vide si tout va bien)."""
    anomalies: list[str] = []
    fichier = chemin(racine)
    if not os.path.isfile(fichier):
        return ["Journal absent : %s" % fichier]
    try:
        with open(fichier, encoding="utf-8") as flux:
            donnees = json.load(flux)
    except (OSError, ValueError) as exc:
        return ["Journal illisible : %s" % exc]
    try:
        propre = normaliser(donnees)
    except ErreurJournal as exc:
        return [str(exc)]
    versions = [entree["version"] for entree in propre["mises_a_jour"]]
    if len(versions) != len(set(versions)):
        anomalies.append("Deux entrées portent le même numéro de version.")
    if propre["version_actuelle"] and propre["version_actuelle"] not in versions:
        anomalies.append("La version annoncée comme actuelle (%s) n’a pas d’entrée dans le journal."
                         % propre["version_actuelle"])
    for entree in propre["mises_a_jour"]:
        if _date(entree["date"]) is None:
            anomalies.append("Date illisible pour la version %s : %s" % (entree["version"], entree["date"]))
    return anomalies
