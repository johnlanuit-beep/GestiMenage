#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Crée un espace client (et son compte gestionnaire) sans passer par l’interface.

    python tools/creer_societe.py --nom "Famille Dupont" --email dupont@exemple.be

L’espace reçoit sa base dédiée `instance/clients/<clé>.sqlite3`, créée et migrée
avec toutes les tables de l’application. Le mot de passe du gestionnaire est
demandé au clavier, ou généré et affiché une seule fois avec --provisoire.
"""
from __future__ import annotations

import argparse
import getpass
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tenancy  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--nom", required=True, help="nom de l’espace (ex. « Famille Dupont »)")
    parser.add_argument("--email", required=True, help="adresse du compte gestionnaire")
    parser.add_argument("--cle", default="", help="clé d’espace (défaut : déduite du nom)")
    parser.add_argument("--provisoire", action="store_true", help="génère un mot de passe provisoire")
    parser.add_argument("--base", default=str(ROOT / "instance"), help="dossier de l’instance (défaut : instance/)")
    args = parser.parse_args()

    tenancy.configure(Path(args.base).expanduser().resolve())
    cle = args.cle.strip() or tenancy.cle_depuis_nom(args.nom)
    if not tenancy.cle_valide(cle):
        raise SystemExit(f"Clé d’espace invalide : « {cle} ». Précisez --cle (minuscules, chiffres, - et _).")
    if tenancy.societe(cle):
        raise SystemExit(f"Un espace porte déjà la clé « {cle} ».")
    email = tenancy.normaliser_email(args.email)
    if not tenancy.email_valide(email):
        raise SystemExit("Adresse e-mail invalide.")
    if tenancy.compte_par_email(email):
        raise SystemExit("Cette adresse possède déjà un compte.")

    if args.provisoire:
        mot_de_passe = secrets.token_urlsafe(9)
    else:
        mot_de_passe = getpass.getpass("Mot de passe du gestionnaire (12 caractères minimum) : ")
        if mot_de_passe != getpass.getpass("Confirmez le mot de passe : "):
            raise SystemExit("Les deux saisies diffèrent.")
        if not tenancy.mot_de_passe_valide(mot_de_passe):
            raise SystemExit("Le mot de passe doit contenir au moins 12 caractères.")

    societe = tenancy.societe_creer(cle, args.nom)
    compte = tenancy.compte_creer(cle, email, mot_de_passe, tenancy.ROLE_GESTIONNAIRE)

    # La base de l’espace est créée et migrée par l’application elle-même (même
    # code que la création depuis l’administration : aucune divergence possible).
    # ⚠️ L’import d’`app` fige le dossier de l’instance depuis l’environnement :
    # on le désigne AVANT, sinon les migrations partiraient sur l’instance réelle.
    dossier = Path(args.base).expanduser().resolve()
    os.environ.setdefault("GESTIMENAGE_DB", str(dossier / "gestimenage.sqlite3"))
    os.environ.setdefault("GESTIMENAGE_ANNUAIRE", str(dossier / "annuaire.db"))
    sys.path.insert(0, str(ROOT))
    import app as budget_app  # noqa: PLC0415  (import tardif volontaire)

    budget_app._init_client_db(cle)

    print(f"Espace créé : {societe['cle']} — {societe['nom']}")
    print(f"Base        : {tenancy.chemin_base(cle)}")
    print(f"Gestionnaire: {compte['email']} (id {compte['id']})")
    if args.provisoire:
        print(f"Mot de passe provisoire (à noter maintenant) : {mot_de_passe}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
