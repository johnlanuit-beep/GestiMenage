#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Crée un compte administrateur (super-admin) dans l’annuaire.

Sert au premier démarrage d’une installation multi-clients neuve, ou pour
recréer un accès si l’interface d’administration est inaccessible.

    python tools/creer_admin.py --email moi@exemple.be
    python tools/creer_admin.py --email moi@exemple.be --espace lanuit   # rattaché à un espace

Le mot de passe est **demandé au clavier** (jamais passé en argument, pour ne
pas rester dans l’historique du terminal), ou généré et affiché une seule fois
avec --provisoire.
"""
from __future__ import annotations

import argparse
import getpass
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tenancy  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", required=True, help="adresse du compte administrateur")
    parser.add_argument("--espace", default="", help="clé de l’espace ménage à rattacher (facultatif)")
    parser.add_argument("--provisoire", action="store_true", help="génère un mot de passe provisoire")
    parser.add_argument("--base", default=str(ROOT / "instance"), help="dossier de l’instance (défaut : instance/)")
    args = parser.parse_args()

    tenancy.configure(Path(args.base).expanduser().resolve())
    email = tenancy.normaliser_email(args.email)
    if not tenancy.email_valide(email):
        raise SystemExit("Adresse e-mail invalide.")
    if tenancy.compte_par_email(email):
        raise SystemExit("Cette adresse possède déjà un compte.")
    cle = args.espace.strip()
    if cle and not tenancy.societe(cle):
        raise SystemExit(f"Espace inconnu : {cle}")

    if args.provisoire:
        mot_de_passe = secrets.token_urlsafe(9)
    else:
        mot_de_passe = getpass.getpass("Mot de passe (12 caractères minimum) : ")
        if mot_de_passe != getpass.getpass("Confirmez le mot de passe : "):
            raise SystemExit("Les deux saisies diffèrent.")
        if not tenancy.mot_de_passe_valide(mot_de_passe):
            raise SystemExit("Le mot de passe doit contenir au moins 12 caractères.")

    compte = tenancy.compte_creer(cle, email, mot_de_passe, tenancy.ROLE_SUPER_ADMIN)
    print(f"Compte administrateur créé : {compte['email']} (id {compte['id']})")
    print(f"Annuaire : {tenancy.chemin()}")
    if cle:
        print(f"Rattaché à l’espace : {cle}")
    if args.provisoire:
        print(f"Mot de passe provisoire (à noter maintenant) : {mot_de_passe}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
