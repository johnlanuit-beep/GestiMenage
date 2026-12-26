#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bascule une installation mono-ménage en multi-clients.

CE QUE FAIT LE SCRIPT
---------------------
1. il crée l’**annuaire** (`instance/annuaire.db`) — c’est lui, et lui seul, qui
   active le mode multi-clients ;
2. il crée l’**espace** du ménage existant (`instance/clients/<clé>.sqlite3`)
   comme **copie** de la base actuelle ;
3. il reprend l’**empreinte du mot de passe existant** pour en faire un compte
   **super-admin** rattaché à cet espace : la même adresse et le même mot de
   passe ouvrent donc l’administration ET l’espace ménage, sans rien redemander ;
4. il déplace (facultatif) les sauvegardes existantes dans `backups/<clé>/`.

CE QU’IL NE FAIT PAS
--------------------
Il **ne supprime ni ne modifie** la base d’origine (`instance/gestimenage.sqlite3`) :
elle reste le filet de sécurité. Pour revenir en arrière, il suffit de retirer
l’annuaire (`annuaire.db`) — l’application redevient le mono-ménage historique.

UTILISATION
-----------
    python tools/migrer_multiclient.py --email john.lanuit@gmail.com --cle lanuit --nom "Mon ménage"
    python tools/migrer_multiclient.py --email ... --simulation     # montre sans rien écrire
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tenancy  # noqa: E402  (après ajustement du sys.path)

INSTANCE = ROOT / "instance"


def _parametres(parser: argparse.ArgumentParser) -> argparse.Namespace:
    parser.add_argument("--base", default=str(INSTANCE / "gestimenage.sqlite3"),
                        help="base de l’installation mono-ménage (défaut : instance/gestimenage.sqlite3)")
    parser.add_argument("--cle", default="", help="clé de l’espace à créer (défaut : depuis --nom)")
    parser.add_argument("--nom", default="Mon ménage", help="nom de l’espace (défaut : Mon ménage)")
    parser.add_argument("--email", default="", help="adresse du compte super-admin (défaut : 1re adresse autorisée)")
    parser.add_argument("--role", default=tenancy.ROLE_SUPER_ADMIN, choices=list(tenancy.ROLES),
                        help="rôle du compte créé (défaut : super-admin)")
    parser.add_argument("--sans-sauvegardes", action="store_true",
                        help="ne pas déplacer les sauvegardes existantes dans backups/<clé>/")
    parser.add_argument("--simulation", action="store_true", help="affiche le plan sans rien écrire")
    return parser.parse_args()


def _lire_auth(base: Path) -> dict:
    """Réglage `auth` de la base mono-ménage (empreinte + adresses autorisées)."""
    if not base.is_file():
        raise SystemExit(f"Base introuvable : {base}")
    connexion = sqlite3.connect(f"file:{base}?mode=ro", uri=True)
    connexion.row_factory = sqlite3.Row
    try:
        ligne = connexion.execute("SELECT value FROM app_settings WHERE key = 'auth'").fetchone()
    finally:
        connexion.close()
    if ligne is None:
        return {}
    try:
        valeur = json.loads(ligne["value"])
    except (TypeError, ValueError):
        return {}
    return valeur if isinstance(valeur, dict) else {}


def main() -> int:
    args = _parametres(argparse.ArgumentParser(description=__doc__,
                                               formatter_class=argparse.RawDescriptionHelpFormatter))
    base = Path(args.base).expanduser().resolve()
    tenancy.configure(base.parent)
    cle = args.cle.strip() or tenancy.cle_depuis_nom(args.nom)
    if not tenancy.cle_valide(cle):
        raise SystemExit(f"Clé d’espace invalide : « {cle} » (minuscules, chiffres, - et _, 33 caractères max).")

    auth = _lire_auth(base)
    empreinte = str(auth.get("password_hash") or "")
    email = args.email.strip() or (auth.get("allowed_emails") or [""])[0]
    if not tenancy.email_valide(email):
        raise SystemExit("Aucune adresse valide : passez --email (ou configurez la connexion dans la base).")
    if args.role == tenancy.ROLE_GESTIONNAIRE and not empreinte:
        raise SystemExit("La base ne contient aucune empreinte de mot de passe : créez le compte par mot de passe.")

    cible = Path(tenancy.chemin_base(cle))
    print(f"Annuaire      : {tenancy.chemin()} ({'existe déjà' if tenancy.existe() else 'à créer'})")
    print(f"Espace        : {cle} — {args.nom}")
    print(f"Base de l’espace : {cible} ({'existe déjà' if cible.exists() else 'copie de ' + base.name})")
    print(f"Compte        : {email} ({args.role})"
          f"{' — empreinte existante reprise' if empreinte else ' — ⚠ aucune empreinte trouvée'}")

    if args.simulation:
        print("\nSimulation : rien n’a été écrit.")
        return 0

    if not tenancy.societe(cle):
        tenancy.societe_creer(cle, args.nom)
    cible.parent.mkdir(parents=True, exist_ok=True)
    if not cible.exists():
        # Copie cohérente via l’API de sauvegarde SQLite (et non un simple copier-coller).
        source = sqlite3.connect(str(base))
        destination = sqlite3.connect(str(cible))
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        print(f"Base copiée : {cible} ({cible.stat().st_size} octets)")

    if not tenancy.compte_par_email(email):
        if empreinte:
            tenancy.compte_creer_empreinte(cle, email, empreinte, args.role)
        else:
            raise SystemExit("Mot de passe obligatoire pour créer le compte (base sans empreinte).")
        print(f"Compte créé : {email}")
    else:
        print(f"Compte déjà présent : {email}")

    # Les copies déjà faites sur le serveur deviennent celles de l’espace.
    # ⚠️ On déplace aussi quand le dossier de l’espace existe déjà MAIS QU’IL EST
    # VIDE : l’application, en redémarrant en multi-clients, peut l’avoir créé
    # avant que la migration ne range les copies — sans cette exception, la
    # sauvegarde resterait hors de portée de l’écran « Sauvegarde » du client.
    ancien_dossier = Path(base.parent) / "backups"
    nouveau_dossier = Path(tenancy.dossier_sauvegardes(cle))
    cible_libre = not nouveau_dossier.exists() or (nouveau_dossier.is_dir() and not any(nouveau_dossier.iterdir()))
    if not args.sans_sauvegardes and ancien_dossier.is_dir() and cible_libre:
        sauvegardes = [fichier for fichier in ancien_dossier.iterdir() if fichier.is_file()]
        if sauvegardes:
            nouveau_dossier.mkdir(parents=True, exist_ok=True)
            for fichier in sauvegardes:
                shutil.move(str(fichier), str(nouveau_dossier / fichier.name))
            print(f"{len(sauvegardes)} sauvegarde(s) déplacée(s) dans {nouveau_dossier}")
    elif not args.sans_sauvegardes and ancien_dossier.is_dir():
        restantes = [fichier.name for fichier in ancien_dossier.iterdir() if fichier.is_file()]
        if restantes:
            print(f"⚠️ {len(restantes)} copie(s) laissée(s) dans {ancien_dossier} : "
                  f"le dossier de l’espace {nouveau_dossier} n’est pas vide. Déplacez-les à la main.")

    print("\nTerminé. Redémarrez l’application : la connexion se fait désormais par e-mail et mot de passe,")
    print("l’administration est sur /admin et l’espace ménage s’ouvre depuis l’administration")
    print("(bouton « Ouvrir mon espace ménage »).")
    print("Pour annuler : supprimez instance/annuaire.db — la base d’origine est intacte.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
