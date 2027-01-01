from __future__ import annotations

import base64
import calendar
from contextlib import contextmanager
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import smtplib
import sqlite3
import ssl
import tempfile
import time
import unicodedata
from urllib.parse import urlencode, urlparse
import zipfile
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

import requests
from flask import Flask, Response, abort, g, jsonify, render_template, request, redirect, send_file, session, url_for
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import bank_import
import geo
import maintenance
import patrimoine
import transversal
import monitoring
import marche
import aide
import courrier_pdf
import tenancy
import tickets
import versions
import plugins
import pwa


def _env_flag(name: str, default: str = "") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "on", "yes")


BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
INSTANCE_DIR.mkdir(exist_ok=True)
# Mode démo (GESTIMENAGE_DEMO=1) : instance séparée, base fictive et lecture seule.
# La variable GESTIMENAGE_DB (base réelle) est volontairement ignorée : la démo ne peut
# pas pointer sur les données de production. Le chemin se règle avec GESTIMENAGE_DEMO_DB.
DEMO_MODE = _env_flag("GESTIMENAGE_DEMO")
DEMO_DB_DEFAULT = INSTANCE_DIR / "demo" / "gestimenage-demo.sqlite3"
# Adresse de l’instance de production (réelle), proposée en lien discret depuis l’écran de
# connexion de la démo (« Vous cherchez l’accès gestionnaire ? »). Vide = aucun lien.
DEMO_PROD_URL = os.environ.get("GESTIMENAGE_PROD_URL", "").strip()
if DEMO_PROD_URL and not DEMO_PROD_URL.lower().startswith(("http://", "https://")):
    DEMO_PROD_URL = ""
# Adresse publique de l’instance de démonstration, proposée en lien sur l’écran de connexion
# de l’instance réelle (« Découvrir GestiMénage »). Vide = aucun lien.
DEMO_URL = os.environ.get("GESTIMENAGE_DEMO_URL", "").strip()
if DEMO_URL and not DEMO_URL.lower().startswith(("http://", "https://")):
    DEMO_URL = ""
if DEMO_MODE:
    DB_PATH = Path(os.environ.get("GESTIMENAGE_DEMO_DB") or DEMO_DB_DEFAULT)
else:
    DB_PATH = Path(os.environ.get("GESTIMENAGE_DB", INSTANCE_DIR / "gestimenage.sqlite3"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
# Multi-clients : l’annuaire et les tickets vivent à côté de la base, dans le dossier
# de l’instance (même dossier que la base par défaut).
tenancy.configure(DB_PATH.parent)
tickets.configure(DB_PATH.parent)
MONTHS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"]
MONTH_INDEX = {unicodedata.normalize("NFD", name.casefold()).encode("ascii", "ignore").decode(): i for i, name in enumerate(MONTHS, 1)}

def _load_secret_key() -> str:
    """Clé de signature de la session : environnement, sinon fichier local persistant."""
    env_key = os.environ.get("GESTIMENAGE_SECRET_KEY", "").strip()
    if env_key:
        return env_key
    secret_path = DB_PATH.parent / "secret_key"
    try:
        if secret_path.exists():
            existing = secret_path.read_text(encoding="utf-8").strip()
            if len(existing) >= 32:
                return existing
        generated = secrets.token_hex(32)
        secret_path.write_text(generated, encoding="utf-8")
        try:
            os.chmod(secret_path, 0o600)
        except OSError:
            pass
        return generated
    except OSError:
        return secrets.token_hex(32)


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
app.config.update(
    SECRET_KEY=_load_secret_key(),
    SESSION_COOKIE_NAME="gestimenage_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # True = cookie « Secure » forcé (GESTIMENAGE_SECURE_COOKIES=1). Sinon, la valeur suit
    # la requête (HTTPS derrière le proxy inversé → Secure, HTTP local → non Secure).
    SESSION_COOKIE_SECURE=os.environ.get("GESTIMENAGE_SECURE_COOKIES", "").strip().lower() in ("1", "true", "on"),
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    # GESTIMENAGE_AUTH=off désactive la connexion (tests, usage local de développement).
    # En mode démo, la connexion invitée reste toujours demandée (on ne peut pas la désactiver).
    AUTH_REQUIRED=DEMO_MODE or os.environ.get("GESTIMENAGE_AUTH", "on").strip().lower() not in ("off", "0", "false", "no"),
    # GESTIMENAGE_TRUST_PROXY=1 : l’application est derrière un proxy inversé (Synology, Tailscale...)
    # qui transmet X-Forwarded-Proto / X-Forwarded-Host. Désactivé par défaut (sécurité).
    TRUST_PROXY=os.environ.get("GESTIMENAGE_TRUST_PROXY", "").strip().lower() in ("1", "true", "on"),
    # Mode démo : instance fictive en lecture seule (GESTIMENAGE_DEMO=1).
    DEMO_MODE=DEMO_MODE,
    # Passe à True dès que la base démo est prête : toutes les connexions deviennent
    # alors strictement en lecture seule (SQLite mode=ro).
    DB_READONLY=False,
)
if app.config["TRUST_PROXY"]:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1, x_host=1, x_prefix=0)

DEFAULT_CATEGORIES = {
    "income": ["Salaire", "Chèques-repas", "Location", "Remboursement", "Cadeau", "Épargne", "Transfert", "Autre", "À classer"],
    "expense": ["Logement", "Énergie", "Assurances", "Santé", "École", "Courses", "Transport", "Épargne", "Loisirs", "Activités", "Voyages", "Entretien", "Impôts", "Crédit", "Famille", "Vêtements", "Autre", "À classer"],
}
CATEGORY_KINDS = ("income", "expense")
CATEGORY_NAME_MAX = 40
# Groupes de synonymes des natures d’opération : ajouter un terme alors qu’un autre
# terme du même groupe existe déjà (dans le même type d’opération) déclenche une
# alerte que l’utilisateur peut forcer.
CATEGORY_SYNONYMS = (
    ("salaire", "revenu", "revenus", "remuneration", "paie", "paye", "traitement", "gage", "appointements", "wage"),
    ("courses", "alimentation", "nourriture", "vivres", "epicerie", "supermarche"),
    ("loyer", "location", "louer", "bail"),
    ("logement", "habitation", "maison", "immobilier"),
    ("transport", "deplacement", "deplacements", "mobilite", "carburant", "essence", "voiture", "auto"),
    ("sante", "medical", "medecin", "soins", "pharmacie", "medicaments", "mutualite", "mutuelle"),
    ("energie", "electricite", "chauffage", "gaz", "mazout"),
    ("assurance", "assurances", "assurances diverses"),
    ("epargne", "economies", "economie", "placement", "placements", "investissement", "investissements"),
    ("loisirs", "detente", "sorties", "divertissement", "plaisirs"),
    ("impots", "impot", "taxes", "taxe", "fiscalite", "contributions"),
    ("credit", "emprunt", "emprunts", "pret", "prets", "remboursement credit"),
    ("cadeau", "cadeaux", "don", "dons", "etrennes"),
    ("ecole", "scolarite", "frais scolaires", "education"),
    ("famille", "familial", "soutien familial"),
    ("restaurant", "restaurants", "restauration", "repas"),
    ("voyage", "voyages", "vacances", "tourisme"),
    ("vetement", "vetements", "habillement", "mode", "chaussures"),
    ("telecom", "telephone", "internet", "gsm", "abonnements mobiles"),
    ("eau", "distribution eau", "voirie"),
)
RELATIONSHIPS = ["Père", "Mère", "Fils", "Beau-fils", "Fille", "Belle-fille", "Autre parenté"]
MARITAL_STATUSES = ["Célibataire", "Marié", "Cohabitant"]
# Situation sociale des membres du foyer : statut, activité, rémunérations et parcours.
SOCIAL_STATUSES = [
    "Travailleur salarié", "Indépendant", "Fonctionnaire", "Retraité / pensionné",
    "Chômeur", "Étudiant", "Maladie / invalidité", "Autre",
]
SOCIAL_WORK_REGIMES = ["Temps plein", "Temps partiel", "Autre"]
PENSION_REGIMES = ["Salarié", "Indépendant", "Fonctionnaire", "Mixte", "Autre"]
SOCIAL_SECTORS = [
    "Santé", "Enseignement", "Administration publique", "Finance / assurances",
    "Informatique / télécoms", "Industrie", "Construction", "Commerce / Horeca",
    "Services aux entreprises", "Transport / logistique", "Énergie / environnement", "Autre",
]
SOCIAL_STUDY_LEVELS = [
    "Secondaire inférieur", "Secondaire supérieur", "Bachelier", "Master", "Doctorat",
    "Formation professionnelle", "Autre",
]
# Parcours de vie : trois pistes (professionnel, scolaire, projets) et leurs types d’étape.
SOCIAL_TRACKS = ["professionnel", "scolarite", "projet"]
SOCIAL_TRACK_LABELS = {
    "professionnel": "Parcours professionnel",
    "scolarite": "Parcours scolaire",
    "projet": "Projets majeurs",
}
SOCIAL_EVENT_KINDS_BY_TRACK = {
    "professionnel": ["Embauche", "Poste", "Promotion", "Changement de fonction", "Revalorisation", "Chômage", "Retraite", "Autre"],
    "scolarite": ["Année scolaire", "Diplôme", "Échange", "Formation", "Certificat", "Autre"],
    "projet": ["Projet", "Mission", "Réalisation", "Publication", "Autre"],
}
SOCIAL_EVENT_KINDS = SOCIAL_EVENT_KINDS_BY_TRACK["professionnel"]
# Langues : niveaux du Cadre européen commun de référence (CECRL).
SOCIAL_CEFR_LEVELS = ["Langue maternelle", "C2", "C1", "B2", "B1", "A2", "A1"]
SOCIAL_CEFR_RANK = {"Langue maternelle": 0, "C2": 1, "C1": 2, "B2": 3, "B1": 4, "A2": 5, "A1": 6}
CURRENT_ACCOUNT_TYPE = "Compte courant"
ACCOUNT_TYPES = [CURRENT_ACCOUNT_TYPE, "Épargne", "Compte titre", "Gestion discrétionnaire", "Compte crypto", "Compte spécial"]
ACCOUNT_STATUSES = ["Actif", "Inactif", "Gelé", "Bloqué"]
DEFAULT_ACCOUNT_STATUS = "Actif"
SAVINGS_COLUMNS = (
    "name", "bank", "member_id", "account_type", "balance", "target", "invested", "notes",
    "account_number", "status", "operations_account",
)
PROPERTY_ORIGINS = patrimoine.ORIGINS
PROPERTY_TYPES = ["Maison", "Villa", "Appartement", "Terrain", "Immeuble", "Garage", "Parking", "Autre"]
PROPERTY_STATES = ["Excellent", "Bon", "À rafraîchir", "À rénover", "En travaux", "Autre"]
LAND_STATUSES = ["À bâtir", "Autre"]
OCCUPANCY_STATUSES = ["Résidence principale", "Seconde résidence", "En location"]
LEASE_TYPES = ["Bail classique", "AIS (social)", "RBnB", "Autre"]
HOME_PROPERTY_TYPES = {"Maison", "Villa", "Appartement", "Immeuble"}
PEB_LABELS = ["A+++", "A++", "A+", "A", "B", "C", "D", "E", "F", "G"]
POOL_TYPES = ["Extérieure", "Intérieure", "Semi-enterrée", "Autre"]
PROPERTY_STANDING = ["Modeste", "Normal", "Élevé", "Prestigieux"]
ENERGY_SOURCES = ["Mazout", "Gaz", "Électricité", "Pompe à chaleur", "Bois", "Pellets"]
TENANT_MARITAL_STATUSES = ["Célibataire", "Marié", "Cohabitant", "Divorcé", "Veuf/Veuve", "Séparé"]
TENANT_HOUSEHOLD_LINKS = ["Conjoint(e)", "Cohabitant(e)", "Fils", "Fille", "Autre enfant", "Parent", "Autre"]
TENANT_CONFIDENCE_LABELS = {1: "Très faible", 2: "Faible", 3: "Correcte", 4: "Bonne", 5: "Excellente"}
TENANT_EXIT_REASONS = ["Fin de bail", "Départ volontaire", "Non-paiement / litige", "Vente du bien", "Reprise du bien", "Autre"]
TENANT_DEPOSIT_TYPES = ["Compte bloqué (banque)", "Garantie bancaire", "Garantie locative régionale", "Espèces", "Autre"]
RENTAL_MANAGER_TYPES = ["Propriétaire", "Agence immobilière / expert", "Agence sociale"]
RENT_PAYMENT_METHODS = ["Virement", "Comptant", "Chèque", "Autre"]
# Gestion des emprunts : types de crédit et moyens de versement.
LOAN_TYPES = ["Voiture", "Véhicule / Moto", "Appartement", "Maison", "Terrain", "Immeuble", "Travaux / Rénovation", "Études", "Autre"]
LOAN_PAYMENT_METHODS = ["Prélèvement", "Virement", "Comptant", "Chèque", "Autre"]
# Formules de financement : prêt amortissable classique ou renting financier (véhicules, 60 mois maximum).
LOAN_FINANCINGS = ["credit", "renting"]
LOAN_RENTING_TYPES = ["Voiture", "Véhicule / Moto"]
LOAN_RENTING_MAX_MONTHS = 60
# Gestion des projets du ménage et des membres : types suggérés (la liste reste ouverte),
# priorités, statuts et seuil de dépassement de budget par défaut.
PROJECT_CATEGORY_SUGGESTIONS = [
    "Vie / famille", "Sport", "Artistique", "Voyage", "Célébration religieuse",
    "Achat immobilier (Belgique)", "Achat immobilier (étranger)", "Achat véhicule",
    "Professionnel", "Privé",
]
PROJECT_PRIORITIES = ["Haute", "Moyenne", "Basse"]
PROJECT_PRIORITY_RANK = {"Haute": 0, "Moyenne": 1, "Basse": 2}
PROJECT_STATUSES = ["À l’étude", "En cours", "En pause", "Réalisé", "Arrêté"]
# Anciens libellés (projets enregistrés avant le suivi) : normalisés vers le statut courant.
PROJECT_STATUS_ALIASES = {
    "Abandonné": "Arrêté", "Annulé": "Arrêté", "Gelé": "En pause", "Terminé": "Réalisé",
    "Lancé": "En cours",
}
PROJECT_STATUS_RANK = {"En cours": 0, "En pause": 1, "À l’étude": 2, "Réalisé": 3, "Arrêté": 4}
# Suivi d’un projet : lancer, geler (freeze) pour reprise ultérieure, reprendre, réaliser, arrêter (motif facultatif), rouvrir.
PROJECT_ACTIONS = {
    "start": {"label": "Lancer le projet", "short": "Lancer", "status": "En cours", "reason": False, "date": "started_at"},
    "pause": {"label": "Geler le projet", "short": "Geler", "status": "En pause", "reason": False, "date": "paused_at"},
    "resume": {"label": "Reprendre le projet", "short": "Reprendre", "status": "En cours", "reason": False, "date": "started_at"},
    "finish": {"label": "Marquer comme réalisé", "short": "Réalisé", "status": "Réalisé", "reason": False, "date": "ended_at"},
    "stop": {"label": "Arrêter le projet", "short": "Arrêter", "status": "Arrêté", "reason": True, "date": "ended_at"},
    "reopen": {"label": "Rouvrir le projet", "short": "Rouvrir", "status": "En cours", "reason": False, "date": "started_at"},
}
# Gestion des voyages (option latérale désactivée par défaut).
TRIP_TYPES = ["Vacances", "Week-end", "City trip", "Voyage familial", "Voyage d’affaires", "Aventure", "Pèlerinage", "Autre"]
TRIP_STATUSES = ["Projet", "En cours", "Terminé", "Annulé"]
TRIP_TRANSPORTS = ["Voiture", "Avion", "Train", "Bateau", "Bus", "Vélo", "Autre"]
# Options des sections latérales : activables dans Paramètres (Emprunts, Assurances, Projets, Voyages, Loisirs, Santé).
SIDEBAR_OPTIONS = {
    "emprunts": {"label": "Emprunts", "hint": "Gestion des crédits et des rentings financiers du foyer et des membres.", "default": True},
    "assurances": {"label": "Assurances", "hint": "Contrats d’assurance du ménage et des membres : polices, primes, compagnies et historique.", "default": True},
    "projets": {"label": "Projets", "hint": "Projets du ménage et des membres : budget, étapes, suivi et automatisations.", "default": True},
    "voyages": {"label": "Voyages", "hint": "Gestion et historique des voyages du ménage et des membres.", "default": False},
    "loisirs": {"label": "Loisirs & activités", "hint": "Abonnements et activités du foyer et des membres : coûts, lieux, budget et historique.", "default": True},
    "sante": {"label": "Santé", "hint": "Suivi médical des membres : praticiens, pathologies, traitements et ligne du temps.", "default": True},
}
# Assurances : annuaire des compagnies (assureur, courtier, agence…) et polices du ménage ou d’un membre.
INSURANCE_COMPANY_TYPES = ["Assureur", "Courtier", "Agence", "Banque / bancassurance", "Comparateur", "Autre"]
INSURANCE_POLICY_TYPES = [
    "Assurance vie", "Assurance décès", "Incendie", "Habitation / Maison",
    "Perte de salaire", "Garantie de revenu", "Assurance groupe",
    "Assurance complémentaire (hospitalisation)", "Voiture / Véhicule",
    "Assistance mobilité", "Assistance juridique", "Protection juridique",
    "Assurance voyage", "Assurance animaux", "Assurance scolaire",
    "Épargne-pension", "Autre",
]
INSURANCE_FREQUENCIES = ["Mensuel", "Trimestriel", "Semestriel", "Annuel", "Unique"]
INSURANCE_FREQUENCY_MONTHS = {"Mensuel": 1.0, "Trimestriel": 3.0, "Semestriel": 6.0, "Annuel": 12.0, "Unique": 0.0}
INSURANCE_STATUSES = ["Active", "Suspendue", "Résiliée", "Échue"]
INSURANCE_HISTORY_KINDS = [
    "Souscription", "Avenant", "Renouvellement", "Revalorisation",
    "Changement de bénéficiaire", "Résiliation", "Sinistre", "Autre",
]
# Loisirs & activités : abonnements, cartes de fidélité, cours et activités du foyer ou d’un membre.
LEISURE_CATEGORIES = ["Sport", "Arts", "Cinéma", "Danse", "Activité extra-scolaire", "Abonnement", "Autre"]
LEISURE_KINDS = ["Abonnement", "Carte de fidélité", "Cours", "Stage", "Entrée libre", "Autre"]
LEISURE_FREQUENCIES = ["Mensuel", "Trimestriel", "Semestriel", "Annuel", "Par séance", "Unique"]
LEISURE_FREQUENCY_MONTHS = {"Mensuel": 1.0, "Trimestriel": 3.0, "Semestriel": 6.0, "Annuel": 12.0, "Par séance": 0.0, "Unique": 0.0}
LEISURE_STATUSES = ["Actif", "En pause", "Terminé", "Résilié"]
LEISURE_HISTORY_KINDS = [
    "Inscription", "Renouvellement", "Changement de formule", "Changement de tarif",
    "Interruption", "Reprise", "Fin", "Autre",
]
# Vie du foyer : arrivées, naissances, mariages, départs, décès, séparations… (trace conservée).
HOUSEHOLD_EVENT_KINDS = [
    "Arrivée", "Naissance", "Adoption", "Mariage", "Déménagement",
    "Départ", "Décès", "Séparation", "Autre",
]
HOUSEHOLD_EVENT_MOODS = {
    "heureux": "Évènement heureux",
    "neutre": "Évènement neutre",
    "triste": "Évènement triste",
}
# Motifs de départ d’un membre : l’humeur qualifie l’évènement (heureux, neutre ou triste).
HOUSEHOLD_DEPARTURE_KINDS = {
    "Départ volontaire": "neutre",
    "Études / indépendance": "heureux",
    "Mise en couple": "heureux",
    "Séparation": "triste",
    "Décès": "triste",
    "Autre": "neutre",
}
# Portraits des membres : photo réelle ou rendu « façon dessin animé » (filtre appliqué à l’affichage).
MEMBER_PHOTO_STYLES = {"normal": "Photo", "cartoon": "Dessin animé"}
# Format accepté pour un portrait : image encodée en data URL (recadrée côté interface, ~60 Ko).
MEMBER_PHOTO_PATTERN = re.compile(r"^data:image/(png|jpe?g|webp|gif|svg\+xml);base64,[A-Za-z0-9+/=\s]+$")
MEMBER_PHOTO_MAX_CHARS = 900_000
# Animaux domestiques du foyer : espèces admises (liste fermée, animaux classiques).
PET_SPECIES = ["Chien", "Chat", "Lapin", "Hamster", "Cochon d’Inde", "Perroquet", "Perruche", "Tortue terrestre"]
PET_SEXES = ["Mâle", "Femelle"]
# Suivi médical (option latérale) : praticiens de la famille et ligne du temps par membre.
HEALTH_PRACTITIONER_TYPES = [
    "Médecin traitant", "Médecin généraliste", "Spécialiste", "Pédiatre", "Gynécologue",
    "Kinésithérapeute", "Dentiste", "Ophtalmologue", "Dermatologue", "ORL", "Psychologue",
    "Diététicien", "Infirmier", "Ostéopathe", "Autre",
]
HEALTH_RECORD_KINDS = [
    "Pathologie", "Maladie", "Traitement", "Hospitalisation", "Chirurgie", "Vaccination",
    "Allergie", "Suivi", "Autre",
]
HEALTH_RECORD_STATUSES = ["En cours", "Terminé"]
PROJECT_DEFAULT_OVERSHOOT_PCT = 10
# Part du revenu net mensuel consacrée au projet au-delà de laquelle le budget est jugé tendu ou risqué.
PROJECT_ADEQUACY_THRESHOLDS = {"comfortable": 0.10, "acceptable": 0.25, "tight": 0.40}
# Liquidité de l’épargne : ce que l’on peut libérer tout de suite, ce qui exige une vente ou une demande à la banque.
PROJECT_LIQUIDITY_BY_TYPE = {
    "Compte courant": {"level": "available", "delay": "disponible immédiatement"},
    "Épargne": {"level": "available", "delay": "virement possible le jour même"},
    "Compte spécial": {"level": "available", "delay": "compte dédié au projet"},
    "Compte titre": {"level": "conditional", "delay": "vente des titres puis virement (quelques jours ouvrés)"},
    "Compte crypto": {"level": "conditional", "delay": "vente puis virement (quelques jours ouvrés)"},
    "Gestion discrétionnaire": {"level": "managed", "delay": "demande à la banque, signatures puis délai"},
}
PROJECT_LIQUIDITY_DEFAULT = {"level": "available", "delay": "disponible"}
PROJECT_LIQUIDITY_LEVELS = {
    "available": "disponible immédiatement",
    "conditional": "à vendre avant de disposer des fonds",
    "managed": "à demander à la banque (délai)",
    "blocked": "gelé ou bloqué : non mobilisable",
}
PROJECT_FROZEN_STATUSES = ("Gelé", "Bloqué")
RENT_LETTER_TYPES = {"relance": "Courrier de relance", "mise_en_demeure": "Mise en demeure", "renon": "Courrier de congé (renon)"}
RENON_REASONS = {"vente": "Vente du bien", "travaux": "Travaux"}

# Modèles de courriers de location : modifiables dans Paramètres › Lettres et documents location.
_RENON_LETTER_BODY = """{bailleur}
Bailleur du bien « {bien} »{adresse_ligne}

À l’attention de {locataire}
{adresse_locataire}

Le {date_lettre}

Objet : congé du bail — {motif_titre} — {bien}

Madame, Monsieur,

Par la présente, nous vous notifions le congé du logement sis {adresse_locataire}, que vous occupez en vertu du bail ({type_bail}) débuté le {debut_bail}.

Motif du congé : {motif}.

Le bail prendra fin le {date_fin_bail}.

{paragraphe_pratique}

Les délais et formalités de congé prévus par la législation régionale applicable (Wallonie, Bruxelles ou Flandre) doivent être respectés ; nous vous invitons à les vérifier avant l’envoi du présent courrier.

Nous vous prions d’agréer, Madame, Monsieur, l’expression de nos salutations distinguées.

{signature}"""

DEFAULT_RENTAL_LETTER_TEMPLATES = {
    "relance": {
        "subject": "Rappel de paiement — loyer(s) en retard — {bien}",
        "body": """{bailleur}
Bailleur du bien « {bien} »{adresse_ligne}

À l’attention de {locataire}
{adresse_locataire}

Le {date_lettre}

Objet : rappel de paiement de loyer(s) — {bien}

Madame, Monsieur,

Sauf erreur de notre part, le(s) loyer(s) suivant(s) ne nous est/ne nous sont pas parvenu(s) à ce jour :

{lignes_impayes}

Total restant dû : {total_du}.

Nous vous invitons à procéder à la régularisation au plus tard le {date_limite}, sur {compte}, en mentionnant le mois concerné en communication.

Si un paiement a déjà été effectué, nous vous remercions de nous le signaler afin de mettre nos données à jour.

Nous restons à votre disposition pour toute question.

Veuillez agréer, Madame, Monsieur, l’expression de nos salutations distinguées.

{signature}""",
    },
    "mise_en_demeure": {
        "subject": "Mise en demeure — défaut de paiement des loyers — {bien}",
        "body": """{bailleur}
Bailleur du bien « {bien} »{adresse_ligne}

À l’attention de {locataire}
{adresse_locataire}

Le {date_lettre}

Objet : mise en demeure de payer les loyers échus — {bien}

Madame, Monsieur,

En dépit de nos précédentes demandes, nous constatons que les loyers suivants demeurent impayés :

{lignes_impayes}

Total restant dû : {total_du}, soit plus de deux mois de loyer.

Par la présente, nous vous mettons en demeure de régler cette somme dans un délai de dix jours, au plus tard le {date_limite}, sur {compte}.

À défaut de paiement ou d’accord écrit dans ce délai, nous nous verrons contraints d’introduire une procédure devant le juge de paix compétent afin d’obtenir le paiement des arriérés, la résiliation du bail et l’expulsion, sans préjudice des intérêts et des frais de procédure qui resteront à votre charge.

Nous restons ouverts à une proposition d’apurement écrite et réaliste.

Veuillez agréer, Madame, Monsieur, l’expression de nos salutations distinguées.

{signature}""",
    },
    "renon_vente": {
        "subject": "Congé du bail — vente du bien — {bien}",
        "body": _RENON_LETTER_BODY,
    },
    "renon_travaux": {
        "subject": "Congé du bail — travaux — {bien}",
        "body": _RENON_LETTER_BODY,
    },
}

RENTAL_LETTER_META = [
    {"key": "relance", "type": "relance", "title": "Courrier de relance"},
    {"key": "mise_en_demeure", "type": "mise_en_demeure", "title": "Mise en demeure"},
    {"key": "renon_vente", "type": "renon", "reason": "vente", "title": "Congé — Vente du bien"},
    {"key": "renon_travaux", "type": "renon", "reason": "travaux", "title": "Congé — Travaux"},
]

RENTAL_LETTER_PLACEHOLDERS = [
    {"token": "{bailleur}", "label": "Nom du ou des propriétaires (bailleur)"},
    {"token": "{signature}", "label": "Signature en bas de courrier (propriétaires)"},
    {"token": "{bien}", "label": "Désignation du bien"},
    {"token": "{adresse}", "label": "Adresse du bien"},
    {"token": "{adresse_ligne}", "label": "« — adresse du bien » (vide si pas d’adresse)"},
    {"token": "{adresse_locataire}", "label": "Adresse du logement (ou [Adresse du logement])"},
    {"token": "{locataire}", "label": "Prénom et nom du locataire"},
    {"token": "{date_lettre}", "label": "Date du jour (ex. 19 décembre 2026)"},
    {"token": "{type_bail}", "label": "Type de bail (Bail classique, AIS (social)…)"},
    {"token": "{debut_bail}", "label": "Date de début d’occupation"},
    {"token": "{compte}", "label": "« le compte BE… » ou « le compte habituel »"},
    {"token": "{lignes_impayes}", "label": "Liste des loyers impayés (une ligne par mois)"},
    {"token": "{nb_impayes}", "label": "Nombre de loyers impayés"},
    {"token": "{total_du}", "label": "Total restant dû"},
    {"token": "{date_limite}", "label": "Date limite de régularisation (relance, mise en demeure)"},
    {"token": "{motif}", "label": "Motif du congé (vente du bien, travaux) avec précisions"},
    {"token": "{motif_titre}", "label": "Motif du congé (Vente du bien, Travaux)"},
    {"token": "{date_fin_bail}", "label": "Date de fin du bail"},
    {"token": "{details}", "label": "Précisions saisies pour le congé"},
    {"token": "{paragraphe_pratique}", "label": "Paragraphe pratique du congé (visites ou travaux)"},
]

RENT_TRACKING_MONTHS = 12
# Relances : un loyer n’est considéré en retard qu’après une tolérance de 5 jours ouvrables
# (jours ouvrables = lundi au vendredi ; les jours fériés ne sont pas déduits).
RENT_REMINDER_GRACE_BUSINESS_DAYS = 5
# La ligne de paiement d’un mois est proposée à partir de 3 jours ouvrables avant l’échéance.
RENT_PAYMENT_LINE_BUSINESS_DAYS_BEFORE = 3
# Indice santé belge (Statbel — open data « Indice des prix à la consommation et indice santé »).
HEALTH_INDEX_URL = "https://statbel.fgov.be/sites/default/files/files/opendata/Consumptieprijsindex%20en%20gezondheidsindex/CPI%20All%20base%20years.zip"
HEALTH_INDEX_CACHE_PATH = INSTANCE_DIR / "indice_sante_cache.json"
HEALTH_INDEX_CACHE_DAYS = 7
HEALTH_INDEX_BASE_DEFAULT = 2013
SETTINGS_THEMES = ("light", "dark")
# Palettes de couleurs (trios) : une teinte d’accent, une encre et une teinte douce.
# « custom » laisse l’utilisateur choisir ses trois couleurs (voir SETTINGS_PALETTE_CUSTOM_DEFAULT).
SETTINGS_PALETTES = ("emeraude", "rose", "lavande", "ambre", "ocean", "custom")
SETTINGS_PALETTE_DEFAULT = "emeraude"
SETTINGS_PALETTE_CUSTOM_DEFAULT = {"accent": "#14856b", "soft": "#e9f5ef", "ink": "#18332e"}
SETTINGS_PALETTE_CUSTOM_KEYS = ("accent", "soft", "ink")
# Fournisseurs SMTP : le port détermine le chiffrement (465 = SSL direct, 587 = STARTTLS).
EMAIL_PROVIDERS = {
    "": {"label": "Standard", "server": "", "port": 587},
    "gmail": {"label": "Gmail", "server": "smtp.gmail.com", "port": 587},
    "outlook": {"label": "Outlook", "server": "smtp-mail.outlook.com", "port": 587},
    "office365": {"label": "Office 365", "server": "smtp.office365.com", "port": 587},
    "yahoo": {"label": "Yahoo Mail", "server": "smtp.mail.yahoo.com", "port": 587},
    "orange": {"label": "Orange", "server": "smtp.orange.fr", "port": 587},
    "proximus": {"label": "Proximus", "server": "smtp.proximus.be", "port": 587},
    "telenet": {"label": "Telenet", "server": "smtp.telenet.be", "port": 587},
    "hotmail": {"label": "Hotmail", "server": "smtp-mail.outlook.com", "port": 587},
    "icloud": {"label": "iCloud", "server": "smtp.mail.me.com", "port": 587},
    "gmx": {"label": "GMX", "server": "mail.gmx.com", "port": 587},
    "laposte": {"label": "La Poste", "server": "smtp.laposte.net", "port": 587},
    "free": {"label": "Free", "server": "smtp.free.fr", "port": 587},
    "sfr": {"label": "SFR", "server": "smtp.sfr.fr", "port": 587},
    "bouygues": {"label": "Bouygues", "server": "smtp.bouyguestelecom.fr", "port": 587},
    "custom": {"label": "Personnalisé", "server": "", "port": 587},
}
PROPERTY_COLUMNS = (
    "member_id", "name", "address", "origin", "property_type",
    "purchase_value", "current_value", "state", "has_loan", "loan_start", "loan_end",
    "loan_amount", "loan_monthly", "notes",
    "surface_m2", "bedrooms", "land_length", "land_width", "land_depth", "facades", "floor_number",
    "land_status", "occupancy", "lease_type", "rent_amount", "rent_charges", "rent_account", "cadastral_income",
    "land_area_m2", "solar_panels", "garage", "pool", "pool_type", "cellar", "peb", "energy_sources",
    "standing", "equipped_kitchen", "garage_area_m2", "cellar_area_m2", "parking_area_m2", "annexes",
    "purchase_year",
    "latitude", "longitude", "commune_name", "nis_code", "market_json",
    # Lot 3 patrimoine : adresse structurée, géolocalisation sourcée,
    # valeurs datées, technique, copropriété et détail structuré validé.
    *patrimoine.PROPERTY_EXTRA_COLUMNS.keys(),
)


def ensure_column(db: sqlite3.Connection, table: str, column: str, definition: str) -> bool:
    columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        return True
    return False


def _demo_mode() -> bool:
    """True lorsque l’instance tourne en mode démo (lecture seule)."""
    return bool(app.config.get("DEMO_MODE"))


def _multi_mode() -> bool:
    """True quand l’instance gère plusieurs espaces (un annuaire existe).

    Tant qu’aucun annuaire n’existe, l’application reste dans son
    fonctionnement historique : un seul ménage, une seule base, le mot de
    passe rangé dans cette base. La migration (`tools/migrer_multiclient.py`)
    crée l’annuaire et bascule l’instance en multi-clients.
    """
    if app.config.get("DEMO_MODE"):
        return False
    return tenancy.existe()


# Espace actif forcé, hors requête HTTP (démarrage, sauvegarde automatique de
# tous les espaces) : une variable de module plutôt qu’un attribut de requête,
# car `flask.g` n’existe pas en dehors d’un contexte de requête.
_FORCED_TENANT: str | None = None


@contextmanager
def _tenant_context(cle: str | None):
    """Force l’espace actif le temps d’un bloc (démarrage, tâches sur tous les espaces)."""
    global _FORCED_TENANT
    previous = _FORCED_TENANT
    _FORCED_TENANT = cle
    try:
        yield
    finally:
        _FORCED_TENANT = previous


def _active_tenant() -> str | None:
    """Clé de l’espace actif : forcée, sinon celle de la session (posée par le routeur)."""
    if _FORCED_TENANT is not None:
        return _FORCED_TENANT or None
    try:
        cle = getattr(g, "tenant", None)
    except RuntimeError:
        cle = None
    return cle or None


def _active_db_path() -> Path:
    """Fichier de la base à ouvrir : celle de l’espace actif, sinon la base par défaut."""
    cle = _active_tenant()
    if cle and not _demo_mode() and _multi_mode():
        try:
            return Path(tenancy.chemin_base(cle))
        except Exception:
            return DB_PATH
    return DB_PATH


DEMO_READONLY_MESSAGE = (
    "Mode démo — lecture seule : cette démonstration utilise une base fictive, "
    "aucune modification n’est enregistrée."
)


def _demo_db_connection(readonly: bool) -> sqlite3.Connection:
    """Connexion SQLite ; en lecture seule (démo), la base est ouverte en `mode=ro`.

    Le verrou SQLite est le dernier rempart : même une route oubliée par la garde HTTP
    ne peut pas écrire dans la base démo.
    """
    chemin = _active_db_path()
    if readonly:
        uri = f"file:{chemin.as_posix()}?mode=ro"
        return sqlite3.connect(uri, uri=True)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(chemin)


@contextmanager
def connect_db():
    """Ouvre la base de l’espace actif (multi-clients) ou la base par défaut.

    ⚠️ C’EST LE SEUL POINT QUI OUVRE LA BASE DE L’APPLICATION. Toutes les
    requêtes passent par ici : le routage par espace se branche donc à cet
    endroit, sans toucher aux routes.
    """
    connection = _demo_db_connection(bool(app.config.get("DB_READONLY")))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.before_request
def _tenant_router():
    """Pose l’espace actif de la requête à partir de la session signée.

    ⚠️ ENREGISTRÉ AVANT LA GARDE D’AUTHENTIFICATION (Flask exécute les
    fonctions `before_request` dans leur ordre de déclaration) : la garde ouvre
    la base pour vérifier la session, elle doit donc déjà savoir quel espace
    ouvrir.

    ⚠️ LA CLÉ VIENT DE LA SESSION, JAMAIS DE LA REQUÊTE. Le cookie de session
    est signé : un client ne peut pas changer la valeur. Et une clé à la forme
    invalide est écartée avant tout chemin de fichier.
    """
    cle = str(session.get("tenant") or "").strip().lower()
    if cle and not _demo_mode() and _multi_mode() and tenancy.cle_valide(cle):
        g.tenant = cle
    else:
        g.tenant = None


@app.before_request
def _monitoring_start():
    g.monitoring_started = time.monotonic()


@app.after_request
def _monitoring_record(response):
    """Agrégats de temps de réponse pour la page Santé (super-admin).

    Aucune donnée personnelle : route modèle, méthode, statut, durée.
    """
    started = getattr(g, "monitoring_started", None)
    if started is not None and request.url_rule is not None:
        monitoring.record_request(
            request.url_rule.rule, request.method, response.status_code,
            (time.monotonic() - started) * 1000)
    return response


def _migrate_transactions_transfer_kind(db: sqlite3.Connection) -> None:
    """Ajoute le type « transfert » au CHECK de la table transactions.

    SQLite ne permet pas de modifier une contrainte CHECK : la table est
    reconstruite à l’identique, en conservant ids, clés étrangères et nombre
    de lignes. L’opération est annulée si les compteurs changent.
    """
    row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='transactions'").fetchone()
    if not row or "'transfer'" in (row["sql"] or ""):
        return
    before_transactions = db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    before_allocations = db.execute("SELECT COUNT(*) FROM allocations").fetchone()[0]
    db.commit()
    db.execute("PRAGMA foreign_keys = OFF")
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            CREATE TABLE transactions_migrated (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('income', 'expense', 'transfer')),
                label TEXT NOT NULL,
                origin TEXT NOT NULL DEFAULT '',
                member TEXT NOT NULL DEFAULT '',
                amount REAL NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                recurring_id INTEGER REFERENCES recurring(id) ON DELETE SET NULL,
                source_key TEXT UNIQUE,
                account_id INTEGER,
                transfer_account_id INTEGER,
                validated INTEGER NOT NULL DEFAULT 1,
                imputation_month TEXT NOT NULL DEFAULT '',
                next_month INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("""
            INSERT INTO transactions_migrated(
                id, date, kind, label, origin, member, amount, notes, recurring_id, source_key,
                account_id, transfer_account_id, validated, imputation_month, next_month, created_at
            )
            SELECT id, date, kind, label, origin, member, amount, notes, recurring_id, source_key,
                   account_id, transfer_account_id, validated, imputation_month, next_month, created_at
            FROM transactions
        """)
        db.execute("DROP TABLE transactions")
        db.execute("ALTER TABLE transactions_migrated RENAME TO transactions")
        db.execute("CREATE INDEX IF NOT EXISTS ix_transactions_date ON transactions(date)")
        db.execute("CREATE INDEX IF NOT EXISTS ix_transactions_kind_date ON transactions(kind, date)")
        db.commit()
    except Exception:
        db.rollback()
        db.execute("PRAGMA foreign_keys = ON")
        raise
    db.execute("PRAGMA foreign_keys = ON")
    after_transactions = db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    after_allocations = db.execute("SELECT COUNT(*) FROM allocations").fetchone()[0]
    if (before_transactions, before_allocations) != (after_transactions, after_allocations):
        raise RuntimeError("La migration de la table transactions a modifié le nombre de lignes.")


def init_db() -> None:
    with connect_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                active INTEGER NOT NULL DEFAULT 1,
                relationship TEXT NOT NULL DEFAULT '',
                dependent INTEGER NOT NULL DEFAULT 0,
                marital_status TEXT NOT NULL DEFAULT '',
                birth_date TEXT NOT NULL DEFAULT '',
                position INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS savings_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                bank TEXT NOT NULL DEFAULT '',
                member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
                account_type TEXT NOT NULL DEFAULT 'Épargne',
                balance REAL NOT NULL DEFAULT 0,
                target REAL,
                invested REAL,
                notes TEXT NOT NULL DEFAULT '',
                account_number TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Actif',
                operations_account INTEGER NOT NULL DEFAULT 0,
                default_operations_account INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                position INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS properties (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                address TEXT NOT NULL DEFAULT '',
                origin TEXT NOT NULL DEFAULT 'Achat',
                property_type TEXT NOT NULL DEFAULT 'Maison',
                purchase_value REAL NOT NULL DEFAULT 0,
                current_value REAL NOT NULL DEFAULT 0,
                state TEXT NOT NULL DEFAULT 'Bon',
                has_loan INTEGER NOT NULL DEFAULT 0,
                loan_start TEXT NOT NULL DEFAULT '',
                loan_end TEXT NOT NULL DEFAULT '',
                loan_amount REAL,
                loan_monthly REAL,
                notes TEXT NOT NULL DEFAULT '',
                surface_m2 REAL,
                bedrooms INTEGER,
                land_length REAL,
                land_width REAL,
                land_depth REAL,
                facades INTEGER,
                floor_number TEXT NOT NULL DEFAULT '',
                land_status TEXT NOT NULL DEFAULT '',
                occupancy TEXT NOT NULL DEFAULT '',
                lease_type TEXT NOT NULL DEFAULT '',
                rent_amount REAL,
                rent_charges REAL,
                rent_account TEXT NOT NULL DEFAULT '',
                cadastral_income REAL,
                land_area_m2 REAL,
                solar_panels INTEGER NOT NULL DEFAULT 0,
                garage INTEGER NOT NULL DEFAULT 0,
                pool INTEGER NOT NULL DEFAULT 0,
                pool_type TEXT NOT NULL DEFAULT '',
                cellar INTEGER NOT NULL DEFAULT 0,
                peb TEXT NOT NULL DEFAULT '',
                energy_sources TEXT NOT NULL DEFAULT '',
                standing TEXT NOT NULL DEFAULT '',
                equipped_kitchen INTEGER NOT NULL DEFAULT 0,
                garage_area_m2 REAL,
                cellar_area_m2 REAL,
                parking_area_m2 REAL,
                annexes TEXT NOT NULL DEFAULT '',
                purchase_year INTEGER,
                latitude REAL,
                longitude REAL,
                commune_name TEXT NOT NULL DEFAULT '',
                nis_code TEXT NOT NULL DEFAULT '',
                market_json TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS property_owners (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
                member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                UNIQUE(property_id, member_id)
            );
            CREATE TABLE IF NOT EXISTS property_tenancies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
                status TEXT NOT NULL DEFAULT 'current' CHECK(status IN ('current', 'ended')),
                first_name TEXT NOT NULL DEFAULT '',
                last_name TEXT NOT NULL DEFAULT '',
                birth_date TEXT NOT NULL DEFAULT '',
                marital_status TEXT NOT NULL DEFAULT '',
                household_json TEXT NOT NULL DEFAULT '',
                start_date TEXT NOT NULL DEFAULT '',
                confidence INTEGER NOT NULL DEFAULT 3,
                comment TEXT NOT NULL DEFAULT '',
                manager_type TEXT NOT NULL DEFAULT 'Propriétaire',
                agency_name TEXT NOT NULL DEFAULT '',
                agency_contact TEXT NOT NULL DEFAULT '',
                agency_phone TEXT NOT NULL DEFAULT '',
                agency_email TEXT NOT NULL DEFAULT '',
                agency_address TEXT NOT NULL DEFAULT '',
                tenant_email TEXT NOT NULL DEFAULT '',
                tenant_phone TEXT NOT NULL DEFAULT '',
                rent_due_day INTEGER NOT NULL DEFAULT 1,
                rent_payable REAL,
                rent_base REAL,
                index_base REAL,
                index_current REAL,
                index_month TEXT NOT NULL DEFAULT '',
                auto_index INTEGER NOT NULL DEFAULT 1,
                deposit_amount REAL,
                deposit_type TEXT NOT NULL DEFAULT '',
                deposit_date TEXT NOT NULL DEFAULT '',
                end_date TEXT NOT NULL DEFAULT '',
                end_reason TEXT NOT NULL DEFAULT '',
                end_comment TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS recurring (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL CHECK(kind IN ('income', 'expense')),
                label TEXT NOT NULL,
                category TEXT NOT NULL,
                origin TEXT NOT NULL DEFAULT '',
                member TEXT NOT NULL DEFAULT '',
                amount REAL NOT NULL,
                cadence TEXT NOT NULL DEFAULT 'monthly',
                day INTEGER NOT NULL DEFAULT 1,
                auto INTEGER NOT NULL DEFAULT 0,
                account_id INTEGER,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('income', 'expense', 'transfer')),
                label TEXT NOT NULL,
                origin TEXT NOT NULL DEFAULT '',
                member TEXT NOT NULL DEFAULT '',
                amount REAL NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                recurring_id INTEGER REFERENCES recurring(id) ON DELETE SET NULL,
                source_key TEXT UNIQUE,
                account_id INTEGER,
                transfer_account_id INTEGER,
                validated INTEGER NOT NULL DEFAULT 1,
                imputation_month TEXT NOT NULL DEFAULT '',
                next_month INTEGER NOT NULL DEFAULT 0,
                pointage_status TEXT NOT NULL DEFAULT 'saisie',
                pointage_milestone_id INTEGER,
                pointed_at TEXT NOT NULL DEFAULT '',
                import_batch_id INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS account_balance_milestones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL REFERENCES savings_accounts(id) ON DELETE CASCADE,
                date TEXT NOT NULL,
                bank_balance REAL NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT 'manuel',
                note TEXT NOT NULL DEFAULT '',
                confirmed INTEGER NOT NULL DEFAULT 0,
                confirmed_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS bank_import_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL REFERENCES savings_accounts(id) ON DELETE CASCADE,
                filename TEXT NOT NULL DEFAULT '',
                fingerprint TEXT NOT NULL DEFAULT '',
                delimiter TEXT NOT NULL DEFAULT ';',
                mapping_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'applied',
                lines_total INTEGER NOT NULL DEFAULT 0,
                created_count INTEGER NOT NULL DEFAULT 0,
                ignored_count INTEGER NOT NULL DEFAULT 0,
                merged_count INTEGER NOT NULL DEFAULT 0,
                transfer_count INTEGER NOT NULL DEFAULT 0,
                recurrence_count INTEGER NOT NULL DEFAULT 0,
                milestone_id INTEGER,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                cancelled_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS bank_import_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL REFERENCES bank_import_batches(id) ON DELETE CASCADE,
                transaction_id INTEGER,
                action TEXT NOT NULL DEFAULT 'created',
                previous_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS bank_import_mappings (
                account_id INTEGER PRIMARY KEY REFERENCES savings_accounts(id) ON DELETE CASCADE,
                mapping_json TEXT NOT NULL DEFAULT '{}',
                delimiter TEXT NOT NULL DEFAULT ';',
                date_format TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS categorization_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pattern TEXT NOT NULL,
                field TEXT NOT NULL DEFAULT 'any',
                kind TEXT NOT NULL DEFAULT 'any',
                category TEXT NOT NULL DEFAULT '',
                member TEXT NOT NULL DEFAULT '',
                origin TEXT NOT NULL DEFAULT '',
                account_id INTEGER,
                amount_min REAL,
                amount_max REAL,
                active INTEGER NOT NULL DEFAULT 1,
                hits INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS allocations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
                category TEXT NOT NULL,
                amount REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS month_balances (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                year INTEGER NOT NULL,
                month INTEGER NOT NULL,
                opening_balance REAL NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(year, month)
            );
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS rent_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
                tenancy_id INTEGER REFERENCES property_tenancies(id) ON DELETE CASCADE,
                period TEXT NOT NULL,
                due_date TEXT NOT NULL DEFAULT '',
                expected_amount REAL NOT NULL DEFAULT 0,
                amount REAL NOT NULL DEFAULT 0,
                paid_date TEXT NOT NULL DEFAULT '',
                method TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(property_id, tenancy_id, period)
            );
            CREATE TABLE IF NOT EXISTS rent_year_archives (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
                year INTEGER NOT NULL,
                tenancy_id INTEGER REFERENCES property_tenancies(id) ON DELETE SET NULL,
                tenant_name TEXT NOT NULL DEFAULT '',
                total_paid REAL NOT NULL DEFAULT 0,
                total_expected REAL NOT NULL DEFAULT 0,
                months_count INTEGER NOT NULL DEFAULT 0,
                paid_months INTEGER NOT NULL DEFAULT 0,
                unpaid_total REAL NOT NULL DEFAULT 0,
                unpaid_months_json TEXT NOT NULL DEFAULT '',
                periods_json TEXT NOT NULL DEFAULT '',
                archived_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(property_id, year)
            );
            CREATE TABLE IF NOT EXISTS member_social_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                track TEXT NOT NULL DEFAULT 'professionnel',
                date TEXT NOT NULL,
                end_date TEXT NOT NULL DEFAULT '',
                kind TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL DEFAULT '',
                employer TEXT NOT NULL DEFAULT '',
                job_title TEXT NOT NULL DEFAULT '',
                level TEXT NOT NULL DEFAULT '',
                salary_gross REAL NOT NULL DEFAULT 0,
                salary_net REAL NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS member_languages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                language TEXT NOT NULL DEFAULT '',
                cefr_level TEXT NOT NULL DEFAULT '',
                certification TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS loans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                label TEXT NOT NULL,
                loan_type TEXT NOT NULL DEFAULT 'Autre',
                financing_type TEXT NOT NULL DEFAULT 'credit',
                lender TEXT NOT NULL DEFAULT '',
                loan_number TEXT NOT NULL DEFAULT '',
                member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
                property_id INTEGER REFERENCES properties(id) ON DELETE SET NULL,
                purpose TEXT NOT NULL DEFAULT '',
                principal REAL NOT NULL DEFAULT 0,
                interest_rate REAL NOT NULL DEFAULT 0,
                duration_months INTEGER NOT NULL DEFAULT 0,
                start_date TEXT NOT NULL DEFAULT '',
                first_payment_date TEXT NOT NULL DEFAULT '',
                payment_day INTEGER NOT NULL DEFAULT 1,
                monthly_payment REAL NOT NULL DEFAULT 0,
                residual_value REAL NOT NULL DEFAULT 0,
                first_rent REAL NOT NULL DEFAULT 0,
                vat_rate REAL NOT NULL DEFAULT 0,
                insurance_monthly REAL NOT NULL DEFAULT 0,
                file_fees REAL NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS loan_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                loan_id INTEGER NOT NULL REFERENCES loans(id) ON DELETE CASCADE,
                date TEXT NOT NULL,
                amount REAL NOT NULL DEFAULT 0,
                capital_part REAL NOT NULL DEFAULT 0,
                interest_part REAL NOT NULL DEFAULT 0,
                insurance_part REAL NOT NULL DEFAULT 0,
                fees_part REAL NOT NULL DEFAULT 0,
                rent_part REAL NOT NULL DEFAULT 0,
                method TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS household_projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                label TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '',
                member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
                objective TEXT NOT NULL DEFAULT '',
                budget REAL NOT NULL DEFAULT 0,
                spent REAL NOT NULL DEFAULT 0,
                priority TEXT NOT NULL DEFAULT 'Moyenne',
                start_date TEXT NOT NULL DEFAULT '',
                target_date TEXT NOT NULL DEFAULT '',
                overshoot_pct REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'À l’étude',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS project_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL REFERENCES household_projects(id) ON DELETE CASCADE,
                label TEXT NOT NULL DEFAULT '',
                due_date TEXT NOT NULL DEFAULT '',
                amount REAL NOT NULL DEFAULT 0,
                done INTEGER NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                position INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS project_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL REFERENCES household_projects(id) ON DELETE CASCADE,
                action TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT '',
                date TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS project_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL REFERENCES household_projects(id) ON DELETE CASCADE,
                kind TEXT NOT NULL DEFAULT '',
                entity_id INTEGER NOT NULL DEFAULT 0,
                label TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS trips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                label TEXT NOT NULL,
                destination TEXT NOT NULL DEFAULT '',
                country TEXT NOT NULL DEFAULT '',
                member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
                project_id INTEGER REFERENCES household_projects(id) ON DELETE SET NULL,
                trip_type TEXT NOT NULL DEFAULT '',
                start_date TEXT NOT NULL DEFAULT '',
                end_date TEXT NOT NULL DEFAULT '',
                budget REAL NOT NULL DEFAULT 0,
                spent REAL NOT NULL DEFAULT 0,
                travelers INTEGER NOT NULL DEFAULT 1,
                transport TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Terminé',
                rating INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS household_pets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                species TEXT NOT NULL DEFAULT 'Chien',
                breed TEXT NOT NULL DEFAULT '',
                birth_date TEXT NOT NULL DEFAULT '',
                sex TEXT NOT NULL DEFAULT '',
                color TEXT NOT NULL DEFAULT '',
                member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
                acquired_date TEXT NOT NULL DEFAULT '',
                photo TEXT NOT NULL DEFAULT '',
                photo_style TEXT NOT NULL DEFAULT 'normal',
                notes TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS health_practitioners (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                specialty TEXT NOT NULL DEFAULT 'Médecin généraliste',
                practice TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT '',
                address TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS health_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                kind TEXT NOT NULL DEFAULT 'Pathologie',
                title TEXT NOT NULL,
                start_date TEXT NOT NULL DEFAULT '',
                end_date TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'En cours',
                practitioner_id INTEGER REFERENCES health_practitioners(id) ON DELETE SET NULL,
                diagnosis TEXT NOT NULL DEFAULT '',
                treatment TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS insurance_companies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                company_type TEXT NOT NULL DEFAULT 'Assureur',
                contact_name TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT '',
                address TEXT NOT NULL DEFAULT '',
                website TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS insurance_policies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                label TEXT NOT NULL,
                policy_type TEXT NOT NULL DEFAULT 'Autre',
                policy_number TEXT NOT NULL DEFAULT '',
                member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
                insurer_id INTEGER REFERENCES insurance_companies(id) ON DELETE SET NULL,
                broker_id INTEGER REFERENCES insurance_companies(id) ON DELETE SET NULL,
                holder_name TEXT NOT NULL DEFAULT '',
                start_date TEXT NOT NULL DEFAULT '',
                end_date TEXT NOT NULL DEFAULT '',
                premium REAL NOT NULL DEFAULT 0,
                frequency TEXT NOT NULL DEFAULT 'Mensuel',
                payment_day INTEGER NOT NULL DEFAULT 1,
                coverage TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Active',
                notes TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS insurance_policy_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                policy_id INTEGER NOT NULL REFERENCES insurance_policies(id) ON DELETE CASCADE,
                date TEXT NOT NULL DEFAULT '',
                event TEXT NOT NULL DEFAULT 'Avenant',
                premium REAL NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS leisure_activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                label TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Autre',
                kind TEXT NOT NULL DEFAULT 'Abonnement',
                member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
                provider TEXT NOT NULL DEFAULT '',
                place TEXT NOT NULL DEFAULT '',
                address TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                website TEXT NOT NULL DEFAULT '',
                start_date TEXT NOT NULL DEFAULT '',
                end_date TEXT NOT NULL DEFAULT '',
                cost REAL NOT NULL DEFAULT 0,
                frequency TEXT NOT NULL DEFAULT 'Mensuel',
                budget REAL NOT NULL DEFAULT 0,
                category_expense TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Actif',
                notes TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS leisure_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                activity_id INTEGER NOT NULL REFERENCES leisure_activities(id) ON DELETE CASCADE,
                date TEXT NOT NULL DEFAULT '',
                event TEXT NOT NULL DEFAULT 'Renouvellement',
                amount REAL NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS household_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL DEFAULT '',
                kind TEXT NOT NULL DEFAULT 'Autre',
                title TEXT NOT NULL DEFAULT '',
                member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
                member_name TEXT NOT NULL DEFAULT '',
                mood TEXT NOT NULL DEFAULT 'neutre',
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS ix_transactions_date ON transactions(date);
            CREATE INDEX IF NOT EXISTS ix_household_projects_member ON household_projects(member_id);
            CREATE INDEX IF NOT EXISTS ix_project_steps_project ON project_steps(project_id, position);
            CREATE INDEX IF NOT EXISTS ix_project_events_project ON project_events(project_id, id);
            CREATE INDEX IF NOT EXISTS ix_project_links_project ON project_links(project_id);
            CREATE INDEX IF NOT EXISTS ix_trips_member ON trips(member_id, start_date);
            CREATE INDEX IF NOT EXISTS ix_household_pets_active ON household_pets(active, name);
            CREATE INDEX IF NOT EXISTS ix_health_records_member ON health_records(member_id, start_date);
            CREATE INDEX IF NOT EXISTS ix_health_practitioners_active ON health_practitioners(active, name);
            CREATE INDEX IF NOT EXISTS ix_insurance_companies_active ON insurance_companies(active, name);
            CREATE INDEX IF NOT EXISTS ix_insurance_policies_active ON insurance_policies(active, policy_type);
            CREATE INDEX IF NOT EXISTS ix_insurance_policy_history_policy ON insurance_policy_history(policy_id, date);
            CREATE INDEX IF NOT EXISTS ix_leisure_activities_active ON leisure_activities(active, category);
            CREATE INDEX IF NOT EXISTS ix_leisure_history_activity ON leisure_history(activity_id, date);
            CREATE INDEX IF NOT EXISTS ix_household_events_date ON household_events(date, id);
            CREATE INDEX IF NOT EXISTS ix_member_social_events_member ON member_social_events(member_id, date);
            CREATE INDEX IF NOT EXISTS ix_member_languages_member ON member_languages(member_id);
            CREATE INDEX IF NOT EXISTS ix_transactions_kind_date ON transactions(kind, date);
            CREATE INDEX IF NOT EXISTS ix_loans_member ON loans(member_id);
            CREATE INDEX IF NOT EXISTS ix_loan_payments_loan ON loan_payments(loan_id, date);
            CREATE INDEX IF NOT EXISTS ix_savings_member ON savings_accounts(member_id);
            CREATE INDEX IF NOT EXISTS ix_properties_member ON properties(member_id);
            CREATE INDEX IF NOT EXISTS ix_property_owners_member ON property_owners(member_id);
            CREATE INDEX IF NOT EXISTS ix_property_tenancies_property ON property_tenancies(property_id, status);
            CREATE INDEX IF NOT EXISTS ix_rent_payments_property ON rent_payments(property_id, period);
            CREATE INDEX IF NOT EXISTS ix_rent_year_archives_property ON rent_year_archives(property_id, year);
        """)
        for column, definition in (
            ("relationship", "TEXT NOT NULL DEFAULT ''"),
            ("dependent", "INTEGER NOT NULL DEFAULT 0"),
            ("marital_status", "TEXT NOT NULL DEFAULT ''"),
            ("birth_date", "TEXT NOT NULL DEFAULT ''"),
            ("position", "INTEGER NOT NULL DEFAULT 0"),
            # Situation sociale : statut, activité, rémunérations, primes, chèques repas et études.
            ("social_status", "TEXT NOT NULL DEFAULT ''"),
            ("social_since", "TEXT NOT NULL DEFAULT ''"),
            ("employer", "TEXT NOT NULL DEFAULT ''"),
            ("sector", "TEXT NOT NULL DEFAULT ''"),
            ("job_title", "TEXT NOT NULL DEFAULT ''"),
            ("work_regime", "TEXT NOT NULL DEFAULT ''"),
            ("salary_gross", "REAL NOT NULL DEFAULT 0"),
            ("salary_net", "REAL NOT NULL DEFAULT 0"),
            ("prime_13th", "REAL NOT NULL DEFAULT 0"),
            ("prime_holiday", "REAL NOT NULL DEFAULT 0"),
            ("prime_annual", "REAL NOT NULL DEFAULT 0"),
            ("meal_voucher_value", "REAL NOT NULL DEFAULT 0"),
            ("meal_voucher_days", "INTEGER NOT NULL DEFAULT 0"),
            ("meal_voucher_share", "REAL NOT NULL DEFAULT 0"),
            ("study_level", "TEXT NOT NULL DEFAULT ''"),
            ("study_field", "TEXT NOT NULL DEFAULT ''"),
            ("school", "TEXT NOT NULL DEFAULT ''"),
            ("study_end", "TEXT NOT NULL DEFAULT ''"),
            ("social_goal", "TEXT NOT NULL DEFAULT ''"),
            ("social_note", "TEXT NOT NULL DEFAULT ''"),
            # Contact du membre et contenu du CV (accroche et compétences).
            ("email", "TEXT NOT NULL DEFAULT ''"),
            ("phone", "TEXT NOT NULL DEFAULT ''"),
            ("city", "TEXT NOT NULL DEFAULT ''"),
            ("cv_profile", "TEXT NOT NULL DEFAULT ''"),
            ("cv_skills", "TEXT NOT NULL DEFAULT ''"),
            # Portrait du membre (data URL) et style d’affichage (photo ou dessin animé).
            ("photo", "TEXT NOT NULL DEFAULT ''"),
            ("photo_style", "TEXT NOT NULL DEFAULT 'normal'"),
            # Vie du foyer : trace du départ du membre (date, motif, note).
            ("departed_at", "TEXT NOT NULL DEFAULT ''"),
            ("departure_kind", "TEXT NOT NULL DEFAULT ''"),
            ("departure_note", "TEXT NOT NULL DEFAULT ''"),
            # Volet Pension léger de la fiche membre (le détail vit dans le plugin Pension).
            ("pension_legal_age", "REAL NOT NULL DEFAULT 0"),
            ("pension_first_date", "TEXT NOT NULL DEFAULT ''"),
            ("pension_legal_date", "TEXT NOT NULL DEFAULT ''"),
            ("pension_regime", "TEXT NOT NULL DEFAULT ''"),
            ("pension_monthly_amount", "REAL NOT NULL DEFAULT 0"),
            ("pension_complements_monthly", "REAL NOT NULL DEFAULT 0"),
            ("pension_complements_note", "TEXT NOT NULL DEFAULT ''"),
            ("pension_updated_at", "TEXT NOT NULL DEFAULT ''"),
        ):
            ensure_column(db, "members", column, definition)
        # Parcours de vie : piste (professionnel, scolaire, projet), fin de période et niveau d’études.
        for column, definition in (
            ("track", "TEXT NOT NULL DEFAULT 'professionnel'"),
            ("end_date", "TEXT NOT NULL DEFAULT ''"),
            ("level", "TEXT NOT NULL DEFAULT ''"),
        ):
            ensure_column(db, "member_social_events", column, definition)
        # Suivi des projets : dates de lancement, de gel et de clôture, motif d’arrêt.
        for column, definition in (
            ("started_at", "TEXT NOT NULL DEFAULT ''"),
            ("paused_at", "TEXT NOT NULL DEFAULT ''"),
            ("ended_at", "TEXT NOT NULL DEFAULT ''"),
            ("stop_reason", "TEXT NOT NULL DEFAULT ''"),
        ):
            ensure_column(db, "household_projects", column, definition)
        for column, definition in (
            ("account_type", "TEXT NOT NULL DEFAULT 'Épargne'"),
            ("invested", "REAL"),
            ("account_number", "TEXT NOT NULL DEFAULT ''"),
            ("status", "TEXT NOT NULL DEFAULT 'Actif'"),
            ("position", "INTEGER NOT NULL DEFAULT 0"),
            ("operations_account", "INTEGER NOT NULL DEFAULT 0"),
            ("default_operations_account", "INTEGER NOT NULL DEFAULT 0"),
        ):
            ensure_column(db, "savings_accounts", column, definition)
        for column, definition in (
            ("surface_m2", "REAL"),
            ("bedrooms", "INTEGER"),
            ("land_length", "REAL"),
            ("land_width", "REAL"),
            ("land_depth", "REAL"),
            ("facades", "INTEGER"),
            ("floor_number", "TEXT NOT NULL DEFAULT ''"),
            ("land_status", "TEXT NOT NULL DEFAULT ''"),
            ("occupancy", "TEXT NOT NULL DEFAULT ''"),
            ("lease_type", "TEXT NOT NULL DEFAULT ''"),
            ("rent_amount", "REAL"),
            ("rent_charges", "REAL"),
            ("rent_account", "TEXT NOT NULL DEFAULT ''"),
            ("loan_amount", "REAL"),
            ("loan_monthly", "REAL"),
            ("cadastral_income", "REAL"),
            ("land_area_m2", "REAL"),
            ("solar_panels", "INTEGER NOT NULL DEFAULT 0"),
            ("garage", "INTEGER NOT NULL DEFAULT 0"),
            ("pool", "INTEGER NOT NULL DEFAULT 0"),
            ("pool_type", "TEXT NOT NULL DEFAULT ''"),
            ("cellar", "INTEGER NOT NULL DEFAULT 0"),
            ("peb", "TEXT NOT NULL DEFAULT ''"),
            ("energy_sources", "TEXT NOT NULL DEFAULT ''"),
            ("standing", "TEXT NOT NULL DEFAULT ''"),
            ("equipped_kitchen", "INTEGER NOT NULL DEFAULT 0"),
            ("garage_area_m2", "REAL"),
            ("cellar_area_m2", "REAL"),
            ("parking_area_m2", "REAL"),
            ("annexes", "TEXT NOT NULL DEFAULT ''"),
            ("purchase_year", "INTEGER"),
            ("latitude", "REAL"),
            ("longitude", "REAL"),
            ("commune_name", "TEXT NOT NULL DEFAULT ''"),
            ("nis_code", "TEXT NOT NULL DEFAULT ''"),
            ("market_json", "TEXT NOT NULL DEFAULT ''"),
        ):
            ensure_column(db, "properties", column, definition)
        for column, definition in (
            ("manager_type", "TEXT NOT NULL DEFAULT 'Propriétaire'"),
            ("agency_name", "TEXT NOT NULL DEFAULT ''"),
            ("agency_contact", "TEXT NOT NULL DEFAULT ''"),
            ("agency_phone", "TEXT NOT NULL DEFAULT ''"),
            ("agency_email", "TEXT NOT NULL DEFAULT ''"),
            ("agency_address", "TEXT NOT NULL DEFAULT ''"),
            ("tenant_email", "TEXT NOT NULL DEFAULT ''"),
            ("tenant_phone", "TEXT NOT NULL DEFAULT ''"),
            ("rent_due_day", "INTEGER NOT NULL DEFAULT 1"),
            ("rent_payable", "REAL"),
        ):
            ensure_column(db, "property_tenancies", column, definition)
        ensure_column(db, "recurring", "auto", "INTEGER NOT NULL DEFAULT 0")
        ensure_column(db, "recurring", "account_id", "INTEGER")
        # Renting financier : formule de financement et valeur de rachat du véhicule.
        ensure_column(db, "loans", "financing_type", "TEXT NOT NULL DEFAULT 'credit'")
        ensure_column(db, "loans", "residual_value", "REAL NOT NULL DEFAULT 0")
        # Renting : premier loyer (hors TVA) et taux de TVA (pour l’affichage TVAC des loyers).
        ensure_column(db, "loans", "first_rent", "REAL NOT NULL DEFAULT 0")
        ensure_column(db, "loans", "vat_rate", "REAL NOT NULL DEFAULT 0")
        # Part « premier loyer » d’un versement de renting : apport hors capital, il n’amortit rien.
        ensure_column(db, "loan_payments", "rent_part", "REAL NOT NULL DEFAULT 0")
        # Récurrence créée depuis une opération : note, ventilation exacte et lien vers l’opération d’origine.
        ensure_column(db, "recurring", "notes", "TEXT NOT NULL DEFAULT ''")
        ensure_column(db, "recurring", "allocations_json", "TEXT NOT NULL DEFAULT ''")
        ensure_column(db, "recurring", "source_transaction_id", "INTEGER")
        # Cadence d’un modèle récurrent : mensuelle (répétée) ou ponctuelle (date unique).
        ensure_column(db, "recurring", "cadence", "TEXT NOT NULL DEFAULT 'monthly'")
        ensure_column(db, "recurring", "once_date", "TEXT NOT NULL DEFAULT ''")
        ensure_column(db, "transactions", "account_id", "INTEGER")
        ensure_column(db, "transactions", "transfer_account_id", "INTEGER")
        # Une opération récurrente générée automatiquement reste « à valider »
        # (validated = 0) jusqu’à confirmation : elle n’est alors pas comptée dans les totaux.
        ensure_column(db, "transactions", "validated", "INTEGER NOT NULL DEFAULT 1")
        # Imputation budgétaire : mois de rattachement (selon le jour pivot et l’option
        # « à imputer au mois suivant ») et indicateur de décalage manuel.
        ensure_column(db, "transactions", "imputation_month", "TEXT NOT NULL DEFAULT ''")
        ensure_column(db, "transactions", "next_month", "INTEGER NOT NULL DEFAULT 0")
        # Migration : accepte le type « transfert » dans la table transactions.
        _migrate_transactions_transfer_kind(db)
        # Pointage bancaire (Lot 1) : état distinct de la validation budgétaire.
        # Migration douce : les opérations existantes restent en « saisie »,
        # aucun jalon n'est inventé et aucun solde n'est modifié.
        ensure_column(db, "transactions", "pointage_status", "TEXT NOT NULL DEFAULT 'saisie'")
        ensure_column(db, "transactions", "pointage_milestone_id", "INTEGER")
        ensure_column(db, "transactions", "pointed_at", "TEXT NOT NULL DEFAULT ''")
        db.execute("""CREATE TABLE IF NOT EXISTS account_balance_milestones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL REFERENCES savings_accounts(id) ON DELETE CASCADE,
                date TEXT NOT NULL,
                bank_balance REAL NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT 'manuel',
                note TEXT NOT NULL DEFAULT '',
                confirmed INTEGER NOT NULL DEFAULT 0,
                confirmed_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
        db.execute("CREATE INDEX IF NOT EXISTS ix_milestones_account_date "
                   "ON account_balance_milestones(account_id, date, id)")
        db.execute("CREATE INDEX IF NOT EXISTS ix_transactions_pointage "

                   "ON transactions(pointage_status, account_id, date)")
        # Import bancaire CSV (Lot 1, §6.2/§6.3/§8.5) : lots annulables,
        # mapping mémorisé par compte, règles de catégorisation inspectables.
        ensure_column(db, "transactions", "import_batch_id", "INTEGER")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS bank_import_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL REFERENCES savings_accounts(id) ON DELETE CASCADE,
                filename TEXT NOT NULL DEFAULT '', fingerprint TEXT NOT NULL DEFAULT '',
                delimiter TEXT NOT NULL DEFAULT ';', mapping_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'applied', lines_total INTEGER NOT NULL DEFAULT 0,
                created_count INTEGER NOT NULL DEFAULT 0, ignored_count INTEGER NOT NULL DEFAULT 0,
                merged_count INTEGER NOT NULL DEFAULT 0, transfer_count INTEGER NOT NULL DEFAULT 0,
                recurrence_count INTEGER NOT NULL DEFAULT 0, milestone_id INTEGER,
                note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                cancelled_at TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS bank_import_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL REFERENCES bank_import_batches(id) ON DELETE CASCADE,
                transaction_id INTEGER, action TEXT NOT NULL DEFAULT 'created',
                previous_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS bank_import_mappings (
                account_id INTEGER PRIMARY KEY REFERENCES savings_accounts(id) ON DELETE CASCADE,
                mapping_json TEXT NOT NULL DEFAULT '{}', delimiter TEXT NOT NULL DEFAULT ';',
                date_format TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS categorization_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT, pattern TEXT NOT NULL,
                field TEXT NOT NULL DEFAULT 'any', kind TEXT NOT NULL DEFAULT 'any',
                category TEXT NOT NULL DEFAULT '', member TEXT NOT NULL DEFAULT '',
                origin TEXT NOT NULL DEFAULT '', account_id INTEGER,
                amount_min REAL, amount_max REAL, active INTEGER NOT NULL DEFAULT 1,
                hits INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        """)
        db.execute("CREATE INDEX IF NOT EXISTS ix_bank_import_items_batch "
                   "ON bank_import_items(batch_id)")
        ensure_column(db, "transactions", "validated", "INTEGER NOT NULL DEFAULT 1")
        ensure_column(db, "transactions", "imputation_month", "TEXT NOT NULL DEFAULT ''")
        ensure_column(db, "transactions", "next_month", "INTEGER NOT NULL DEFAULT 0")
        # Un insert direct (ou hérité) sans mois d’imputation reçoit le mois calendaire.
        db.execute("""
            CREATE TRIGGER IF NOT EXISTS trg_transactions_imputation_insert
            AFTER INSERT ON transactions
            WHEN NEW.imputation_month IS NULL OR NEW.imputation_month = ''
            BEGIN
                UPDATE transactions SET imputation_month = substr(NEW.date, 1, 7) WHERE id = NEW.id;
            END
        """)
        db.execute("""
            CREATE TRIGGER IF NOT EXISTS trg_transactions_imputation_update
            AFTER UPDATE OF date ON transactions
            WHEN NEW.imputation_month IS NULL OR NEW.imputation_month = ''
            BEGIN
                UPDATE transactions SET imputation_month = substr(NEW.date, 1, 7) WHERE id = NEW.id;
            END
        """)
        _backfill_imputation_months(db)
        # Migration : ordre d’affichage (position) des membres et des comptes.
        # Les positions ne sont calculées qu’une fois, quand aucune n’est encore définie.
        if not db.execute("SELECT 1 FROM members WHERE position > 0 LIMIT 1").fetchone():
            rows = db.execute("SELECT id FROM members ORDER BY name COLLATE NOCASE").fetchall()
            for index, row in enumerate(rows, start=1):
                db.execute("UPDATE members SET position=? WHERE id=?", (index, row["id"]))
        if not db.execute("SELECT 1 FROM savings_accounts WHERE position > 0 LIMIT 1").fetchone():
            rows = db.execute(
                """SELECT s.id, s.member_id FROM savings_accounts s
                   LEFT JOIN members m ON m.id = s.member_id
                   ORDER BY CASE WHEN s.member_id IS NULL THEN 0 ELSE 1 END,
                            COALESCE(m.name, '') COLLATE NOCASE,
                            CASE WHEN s.account_type = ? THEN 0 ELSE 1 END,
                            s.name COLLATE NOCASE""",
                (CURRENT_ACCOUNT_TYPE,),
            ).fetchall()
            compteurs: dict = {}
            for row in rows:
                proprietaire = row["member_id"] if row["member_id"] is not None else "common"
                compteurs[proprietaire] = compteurs.get(proprietaire, 0) + 1
                db.execute("UPDATE savings_accounts SET position=? WHERE id=?", (compteurs[proprietaire], row["id"]))
        # Migration : chaque bien existant reçoit son propriétaire historique.
        db.execute("""
            INSERT OR IGNORE INTO property_owners(property_id, member_id)
            SELECT p.id, p.member_id FROM properties p
            WHERE NOT EXISTS (SELECT 1 FROM property_owners o WHERE o.property_id = p.id)
        """)
        # Compte proposé par défaut parmi les comptes des opérations du ménage.
        _normalize_default_operations_account(db)
        # Chaque opération (et récurrence) sans compte reçoit le compte par défaut.
        default_account_id = _default_transaction_account_id(db)
        if default_account_id is not None:
            db.execute("UPDATE transactions SET account_id=? WHERE account_id IS NULL", (default_account_id,))
            db.execute("UPDATE recurring SET account_id=? WHERE account_id IS NULL", (default_account_id,))
        # Maintenance du foyer (Lot 1, §8.2/§8.3/§8.4) : journal d'audit
        # en ajout seul et mémoire des constats qualité ignorés. Migration
        # douce : tables nouvelles, aucune donnée existante modifiée.
        maintenance.init_schema(db)
        # Couche transversale (Lot 2, §3.7) : mémoire des alertes, seuils
        # et adoption par familles, checklist vivante. Migration douce :
        # tables nouvelles, aucune donnée existante modifiée.
        transversal.init_schema(db)
        # Modules internes : chaque module crée ses tables préfixées dans la
        # base du foyer. Un module en erreur est signalé, jamais bloquant.
        for erreur in plugins.init_schemas(db):
            print(f"[GestiMénage] Schéma de module non appliqué : {erreur}", flush=True)
        # Patrimoine bien approfondi (Lot 3, §5) : migration douce,
        # colonnes et tables nouvelles, aucune donnée existante modifiée.
        patrimoine.init_schema(db)
        db.commit()


def clean_text(value: object, limit: int = 160) -> str:
    return str(value or "").strip()[:limit]


def _audit_actor() -> str:
    """Acteur du journal : compte connecté, sinon « Gestionnaire ».

    En démo, identité fictive. Aucun secret : seulement l'e-mail de
    session quand il existe.
    """
    try:
        identity = _module_current_user()
    except Exception:
        identity = {}
    return str(identity.get("email") or "") or "Gestionnaire"


def _audit(db: sqlite3.Connection, domain: str, action: str,
           object_type: str = "", object_id: object = "",
           object_label: str = "", before=None, after=None,
           origin: str = "interface") -> None:
    """Journalise une écriture sensible, dans la même transaction.

    Noyau toujours actif (§8.3) : même si le plugin Entretien est
    désactivé, l'écriture laisse sa trace. ``maintenance.sanitize``
    retire secrets et masque les numéros de compte.
    """
    if _demo_mode():
        return
    maintenance.record(
        db, household_id=_module_household_id(), actor=_audit_actor(),
        domain=domain, action=action, object_type=object_type,
        object_id=object_id, object_label=object_label,
        before=before, after=after, origin=origin)


def _audit_summary(row, fields: tuple = ()) -> dict | None:
    """Résumé avant/après d'une ligne, champs sensibles exclus par sanitize."""
    if row is None:
        return None
    item = dict(row)
    if fields:
        item = {key: item.get(key) for key in fields if key in item}
    return item


_TX_AUDIT_FIELDS = ("date", "kind", "label", "origin", "member", "amount",
                    "account_id", "transfer_account_id", "validated",
                    "imputation_month", "pointage_status")
_ACCOUNT_AUDIT_FIELDS = ("name", "bank", "member_id", "account_type",
                         "balance", "target", "invested", "account_number",
                         "status", "operations_account",
                         "default_operations_account", "active")
_MILESTONE_AUDIT_FIELDS = ("account_id", "date", "bank_balance", "source",
                           "note", "confirmed")
_MEMBER_AUDIT_FIELDS = ("name", "active", "relationship", "dependent",
                        "marital_status", "birth_date")


def current_period() -> tuple[int, int]:
    """Année et mois en cours (le système est bloqué dans le mois courant)."""
    today = date.today()
    return today.year, today.month


def is_future_period(year: int, month: int, current: tuple[int, int] | None = None) -> bool:
    return (year, month) > (current or current_period())


def next_period(year: int, month: int) -> tuple[int, int]:
    """Mois suivant une période donnée."""
    return (year + 1, 1) if month == 12 else (year, month + 1)


PIVOT_DAY_DEFAULT = 1
PIVOT_DAY_MIN = 1
PIVOT_DAY_MAX = 31


def _clamp_pivot_day(value: object) -> int:
    try:
        day = int(value)
    except (TypeError, ValueError):
        return PIVOT_DAY_DEFAULT
    return max(PIVOT_DAY_MIN, min(PIVOT_DAY_MAX, day))


def _pivot_day(db: sqlite3.Connection) -> int:
    """Jour pivot du mois budgétaire (1 = le 1er du mois, réglage par défaut)."""
    try:
        raw = _get_setting(db, "pivot_day", PIVOT_DAY_DEFAULT)
    except sqlite3.Error:
        return PIVOT_DAY_DEFAULT
    return _clamp_pivot_day(raw)


def _budget_current_period(reference: date | None = None, pivot_day: int = PIVOT_DAY_DEFAULT) -> tuple[int, int]:
    """Mois en cours, selon le jour pivot défini dans Paramètres.

    Jour pivot = 1 (défaut) : le mois en cours est le mois calendaire.
    Avec un jour pivot à 25 : du 1er au 24, le mois en cours reste le mois
    calendaire ; à partir du 25, c’est le mois suivant (avec passage à l’année
    suivante en décembre). Exemple : le 24 décembre 2026, le mois en cours est
    décembre 2026 ; le 25 décembre 2026, c’est janvier 2027.
    """
    today = reference or date.today()
    pivot = _clamp_pivot_day(pivot_day)
    if pivot > PIVOT_DAY_MIN and today.day >= pivot:
        return next_period(today.year, today.month)
    return today.year, today.month


def _current_period(db: sqlite3.Connection) -> tuple[int, int]:
    """Année et mois en cours (mois budgétaire), tenant compte du jour pivot."""
    return _budget_current_period(date.today(), _pivot_day(db))


def _imputation_is_future(db: sqlite3.Connection, imputation_month: object) -> bool:
    """Vrai si le mois d’imputation est postérieur au mois en cours (jour pivot compris).

    Sert à créer « à valider » (validated = 0) toute opération imputée à un mois
    à venir : le mois suivant (option « À imputer au mois suivant », préparation)
    ou un mois plus lointain. Rien n’entre dans les totaux avant validation.
    """
    text = str(imputation_month or "").strip()
    if len(text) < 7:
        return False
    try:
        target = (int(text[:4]), int(text[5:7]))
    except ValueError:
        return False
    return target > _current_period(db)


def _transaction_starts_pending(db: sqlite3.Connection, imputation_month: object, next_month: object) -> int:
    """Statut initial d’une opération créée manuellement.

    Elle est créée « à valider » (`validated = 0`) lorsqu’elle est imputée au
    mois suivant (case « À imputer au mois suivant ») ou à un mois postérieur au
    mois en cours : l’utilisateur la confirme (✓) pour la compter dans les totaux
    et, s’il s’agit d’un transfert, pour en appliquer le débit et le crédit.
    """
    if _flag(next_month) or _imputation_is_future(db, imputation_month):
        return 0
    return 1


def _imputation_month(date_text: object, pivot_day: int = PIVOT_DAY_DEFAULT, next_month: bool = False) -> str:
    """Mois budgétaire (AAAA-MM) d’une opération selon le jour pivot.

    Le mois budgétaire commence au jour pivot (ramené au dernier jour du mois s’il
    est plus court) : une date antérieure au jour pivot est imputée au mois précédent,
    une date au jour pivot ou après appartient au mois en cours. L’option « à imputer
    au mois suivant » ajoute un mois au résultat.
    """
    text = str(date_text or "").strip()
    try:
        parsed = datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return text[:7]
    year, month, day = parsed.year, parsed.month, parsed.day
    pivot = min(_clamp_pivot_day(pivot_day), calendar.monthrange(year, month)[1])
    if day < pivot:
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    if next_month:
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return f"{year}-{month:02d}"


def _day_in_imputed_month(date_text: object, pivot_day: int = PIVOT_DAY_DEFAULT) -> int:
    """Position (1 à 31) d’une date à l’intérieur de son mois budgétaire."""
    try:
        parsed = datetime.strptime(str(date_text or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return 1
    pivot = min(_clamp_pivot_day(pivot_day), calendar.monthrange(parsed.year, parsed.month)[1])
    if parsed.day >= pivot:
        return parsed.day - pivot + 1
    previous_year, previous_month = (parsed.year - 1, 12) if parsed.month == 1 else (parsed.year, parsed.month - 1)
    previous_days = calendar.monthrange(previous_year, previous_month)[1]
    previous_pivot = min(_clamp_pivot_day(pivot_day), previous_days)
    return (previous_days - previous_pivot + 1) + parsed.day


def _backfill_imputation_months(db: sqlite3.Connection) -> None:
    """Renseigne le mois d’imputation des opérations qui n’en ont pas encore.

    Le complément se fait toujours sur base du mois calendaire (jour pivot 1) :
    il ne modifie jamais une opération déjà imputée et ne réimpute donc pas
    l’historique si le jour pivot a changé entre-temps.
    """
    rows = db.execute(
        "SELECT id, date, next_month FROM transactions WHERE imputation_month IS NULL OR imputation_month = ''"
    ).fetchall()
    if not rows:
        return
    for row in rows:
        db.execute(
            "UPDATE transactions SET imputation_month=? WHERE id=?",
            (_imputation_month(row["date"], PIVOT_DAY_DEFAULT, bool(row["next_month"])), row["id"]),
        )


def _prepared_period(db: sqlite3.Connection) -> tuple[int, int] | None:
    """Mois suivant explicitement préparé (« Préparer le mois suivant »), s’il existe."""
    try:
        row = db.execute("SELECT value FROM app_settings WHERE key='prepared_period'").fetchone()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    raw = str(row["value"] or "").strip()
    try:
        year_text, month_text = raw.split("-", 1)
        year, month = int(year_text), int(month_text)
    except (ValueError, AttributeError):
        return None
    if not (1900 <= year <= 2200 and 1 <= month <= 12):
        return None
    return year, month


def _normalise_text(value: object) -> str:
    text = unicodedata.normalize("NFD", str(value or "").casefold()).encode("ascii", "ignore").decode()
    return " ".join(text.split())


def _flag(value: object) -> int:
    return 1 if value in (True, 1, "1", "true", "on") else 0


def parse_month(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    normalized = unicodedata.normalize("NFD", value.casefold()).encode("ascii", "ignore").decode().strip()
    normalized = re.sub(r"[^a-z]", "", normalized)
    return MONTH_INDEX.get(normalized)


def parse_workbook(content: bytes) -> list[dict]:
    try:
        import openpyxl
    except ImportError as exc:
        raise ValueError("Le lecteur Excel manque. Installez les dépendances du projet.") from exc

    try:
        workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError("Ce fichier Excel ne peut pas être lu.") from exc

    sheets = []
    for worksheet in workbook.worksheets:
        year_match = re.search(r"20\d{2}", worksheet.title)
        if not year_match:
            continue
        year = int(year_match.group())
        rows = list(worksheet.iter_rows(values_only=True))
        month_columns: dict[int, int] = {}
        for row_index, row in enumerate(rows):
            found = {column: month for column, value in enumerate(row) if (month := parse_month(value))}
            if len(found) >= 10:
                month_columns = found
                header_row = row_index
                break
        if not month_columns:
            continue

        current_kind = None
        imported = []
        for row_index in range(header_row + 1, len(rows)):
            row = rows[row_index]
            first = clean_text(row[0] if row else "")
            normalized_first = unicodedata.normalize("NFD", first.casefold()).encode("ascii", "ignore").decode()
            if normalized_first.startswith("entrees"):
                current_kind = "income"
            elif normalized_first.startswith("depenses"):
                current_kind = "expense"
            if normalized_first.startswith("total"):
                current_kind = None
                continue
            if not current_kind:
                continue

            label = clean_text(row[1] if len(row) > 1 and row[1] is not None else first)
            if not label or label.casefold() in {"entrees", "dépenses", "depenses"}:
                continue
            first_month_column = min(month_columns)
            category_value = next((clean_text(row[column]) for column in range(2, first_month_column) if column < len(row) and clean_text(row[column])), "")
            category = category_value or "À classer"
            for column, month in month_columns.items():
                value = row[column] if column < len(row) else None
                if not isinstance(value, (int, float)) or isinstance(value, bool) or value == 0:
                    continue
                imported.append({
                    "row": row_index + 1,
                    "kind": current_kind,
                    "label": label,
                    "category": category,
                    "amount": round(float(value), 2),
                    "date": date(year, month, 1).isoformat(),
                })

        if imported:
            sheets.append({"name": worksheet.title, "year": year, "items": imported})
    workbook.close()
    return sheets


def serialize_transaction(db: sqlite3.Connection, row: sqlite3.Row, accounts: dict[int, dict] | None = None,
                          operations_account_ids: set[int] | None = None) -> dict:
    allocations = db.execute(
        "SELECT category, amount FROM allocations WHERE transaction_id = ? ORDER BY id", (row["id"],)
    ).fetchall()
    accounts = accounts if accounts is not None else _savings_account_map(db)
    data = dict(row)
    account = accounts.get(data.get("account_id"))
    transfer_account = accounts.get(data.get("transfer_account_id"))
    data["account_name"] = account["name"] if account else ""
    data["account_bank"] = account["bank"] if account else ""
    data["account_member_name"] = (account.get("member_name") or "") if account else ""
    data["transfer_account_name"] = transfer_account["name"] if transfer_account else ""
    ids = operations_account_ids if operations_account_ids is not None else _operations_account_ids(db)
    data["transfer_effect"] = _transfer_effect(data, ids)
    data["pointage_status"] = data.get("pointage_status") or "saisie"
    data["pointage_label"] = POINTAGE_LABELS.get(data["pointage_status"], "Saisie")
    data["allocations"] = [dict(item) for item in allocations]
    return data


# ---- PWA installable : manifeste, icônes, service worker, page hors-ligne ----
# Ces quatre routes sont publiques (installation depuis l'écran de connexion,
# avant authentification) et ne servent que des ressources d'interface :
# aucune donnée du foyer. Le service worker ne met en cache que ces assets
# publics ; hors-ligne = lecture seule, écritures refusées, jamais en file.

@app.context_processor
def _pwa_template_context():
    demo = _demo_mode()
    icons = pwa.icon_names(demo)
    return {
        "pwa_mode": pwa.mode_name(demo),
        "pwa_version": pwa.version(demo),
        "pwa_apple_icon": icons["apple"],
        "pwa_icon_192": icons["192"],
        "demo_mode": demo,
    }


@app.get("/manifest.webmanifest")
def pwa_manifest():
    demo = _demo_mode()
    response = jsonify(pwa.manifest(demo))
    response.mimetype = "application/manifest+json"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/sw.js")
def pwa_service_worker():
    demo = _demo_mode()
    return Response(
        pwa.service_worker(demo),
        mimetype="application/javascript",
        headers={
            # Toujours revalidé : une nouvelle empreinte d'assets installe
            # un nouveau worker et purge l'ancien cache.
            "Cache-Control": "no-cache",
            "Service-Worker-Allowed": "/",
        },
    )


@app.get("/pwa/icons/<name>")
def pwa_icon(name):
    # Liste blanche stricte ; icônes publiques stockées en base64 texte
    # (le connecteur GitHub ne pousse pas de binaire), taille et SHA-256
    # vérifiés au décodage. Aucune donnée sensible.
    if name not in pwa.ICONS:
        abort(404)
    mime, _size, sha256 = pwa.ICONS[name]
    if request.headers.get("If-None-Match") == f'"{sha256}"':
        return Response(status=304)
    return Response(
        pwa.load_icon(name),
        mimetype=mime,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "ETag": f'"{sha256}"',
        },
    )


@app.get("/offline")
def pwa_offline():
    demo = _demo_mode()
    icons = pwa.icon_names(demo)
    response = Response(render_template(
        "offline.html", demo_mode=demo,
        apple_icon=icons["apple"], icon_192=icons["192"],
    ), mimetype="text/html")
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/")
def index():
    return render_template("index.html", csrf_token=_csrf_token())


@app.get("/api/bootstrap")
def bootstrap():
    with connect_db() as db:
        year_now, month_now = _current_period(db)
        pivot_day = _pivot_day(db)
        years = [
            row[0] for row in db.execute(
                "SELECT DISTINCT CAST(substr(imputation_month, 1, 4) AS INTEGER) FROM transactions ORDER BY 1 DESC"
            ) if row[0] is not None
        ]
        members = _members_payload(db)
        savings_accounts = _active_savings_accounts(db)
        transaction_accounts = _transaction_accounts(db)
        default_account_id = _default_transaction_account_id(db)
        rental_alerts = _rental_alerts_count(db)
        prepared = _prepared_period(db)
        categories = _operation_categories(db)
        modules = _modules_payload(db)
    if year_now not in years:
        years.append(year_now)
    # L’année suivante est toujours proposée pour permettre d’anticiper des opérations.
    if (year_now + 1) not in years:
        years.append(year_now + 1)
    if prepared and prepared[0] > year_now and prepared[0] not in years:
        years.append(prepared[0])
    years = sorted(set(years), reverse=True)
    return jsonify({
        "years": years, "members": members, "categories": categories, "months": MONTHS,
        "savings_accounts": savings_accounts,
        "transaction_accounts": transaction_accounts,
        "default_account_id": default_account_id,
        "rental_alerts": rental_alerts,
        "prepared_period": {"year": prepared[0], "month": prepared[1]} if prepared else None,
        "current": {"year": year_now, "month": month_now},
        "pivot_day": pivot_day,
        "auth": _auth_session_payload(),
        "modules": modules,
    })


DASHBOARD_PERIODS = {
    "year": {"badge": "ANNUEL", "genitive": "de l’année", "kpi": "DE L’ANNÉE", "rythme": "rythme de l’année"},
    "semester": {"badge": "SEMESTRIEL", "genitive": "du semestre", "kpi": "DU SEMESTRE", "rythme": "rythme du semestre"},
    "quarter": {"badge": "TRIMESTRIEL", "genitive": "du trimestre", "kpi": "DU TRIMESTRE", "rythme": "rythme du trimestre"},
    "month": {"badge": "MENSUEL", "genitive": "du mois", "kpi": "DU MOIS", "rythme": "rythme du mois"},
}


def _ordinal_fr(value: int) -> str:
    return "1er" if value == 1 else f"{value}e"


MONTHS_SHORT = ["Janv.", "Févr.", "Mars", "Avr.", "Mai", "Juin", "Juil.", "Août", "Sept.", "Oct.", "Nov.", "Déc."]


def _month_short(month: int) -> str:
    return MONTHS_SHORT[month - 1]


# ---------------------------------------------------------------------------
# Assistant budget (avis & conseil) et alertes système
# ---------------------------------------------------------------------------
# Ces repères servent uniquement à faire remonter une information utile au
# gestionnaire : ils n’attribuent aucune note au ménage, ne bloquent rien et
# ne disent jamais « bien » ou « mal ». Un seuil franchi est un point à regarder.
ADVICE_DEBT_RATIO_ATTENTION = 4.0      # capital restant dû > 4 × recettes des 12 derniers mois
ADVICE_DEBT_RATIO_URGENT = 8.0
ADVICE_DEBT_PAYMENT_SHARE = 0.40        # mensualités (assurance comprise) > 40 % des recettes mensuelles
ADVICE_LIQUIDITY_MONTHS = 0.5           # liquidités < ½ mois de dépenses moyennes
ADVICE_ALERT_LOAN_GRACE_DAYS = 7        # échéance d’emprunt dépassée de plus de 7 jours
ALERT_GRAVITY_ORDER = {"urgent": 0, "attention": 1, "info": 2}
ALERT_TYPE_LABELS = {
    "loyers": "Locations & rentes",
    "liquidite": "Liquidités",
    "dette": "Emprunts",
    "deficit": "Budget du mois",
    "a_valider": "Opérations",
    "a_classer": "Opérations",
    "comptes": "Comptes",
    "echeance_emprunt": "Emprunts",
    "assurance_echeance": "Assurances",
    "releve": "Bilan du mois",
    "sauvegarde": "Sauvegarde",
}


def _month_key(year: int, month: int) -> str:
    return f"{year}-{month:02d}"


def _month_bounds(first_key: str, last_key: str) -> list[str]:
    """Tous les mois « AAAA-MM » entre deux mois, bornes comprises."""
    try:
        year, month = int(first_key[:4]), int(first_key[5:7])
        end_year, end_month = int(last_key[:4]), int(last_key[5:7])
    except (TypeError, ValueError):
        return []
    keys: list[str] = []
    while (year, month) <= (end_year, end_month) and len(keys) < 240:
        keys.append(f"{year}-{month:02d}")
        year, month = _month_add(year, month, 1)
    return keys


def _monthly_totals_window(db: sqlite3.Connection, account_ids: set[int],
                           start_key: str, end_key: str) -> dict[str, dict]:
    """Recettes, dépenses, solde et nombre d’opérations par mois d’imputation.

    Mêmes règles que les totaux de la Vue d’ensemble : opérations validées,
    transferts comptés compris (alimentation du compte courant = recette, sortie
    vers un autre compte = dépense), montant sur compte exclu.
    """
    totals: dict[str, dict] = {
        key: {"income": 0.0, "expense": 0.0, "balance": 0.0, "operations": 0}
        for key in _month_bounds(start_key, end_key)
    }
    for row in db.execute(
        "SELECT imputation_month, kind, SUM(amount) AS total FROM transactions "
        "WHERE imputation_month BETWEEN ? AND ? AND kind <> 'transfer' AND validated=1 "
        "GROUP BY imputation_month, kind",
        (start_key, end_key),
    ):
        key = row["imputation_month"] or ""
        bucket = totals.setdefault(key, {"income": 0.0, "expense": 0.0, "balance": 0.0, "operations": 0})
        if row["kind"] in ("income", "expense"):
            bucket[row["kind"]] = round(bucket[row["kind"]] + float(row["total"] or 0), 2)
    for row in db.execute(
        "SELECT imputation_month, COUNT(*) AS n FROM transactions "
        "WHERE imputation_month BETWEEN ? AND ? AND validated=1 GROUP BY imputation_month",
        (start_key, end_key),
    ):
        key = row["imputation_month"] or ""
        bucket = totals.setdefault(key, {"income": 0.0, "expense": 0.0, "balance": 0.0, "operations": 0})
        bucket["operations"] = int(row["n"] or 0)
    transfers = _scoped_transfer_totals(db, account_ids, start_key=start_key, end_key=end_key)
    for direction in ("income", "expense"):
        for item in transfers[direction]:
            key = item.get("imputation_month") or str(item.get("date") or "")[:7]
            if not key:
                continue
            bucket = totals.setdefault(key, {"income": 0.0, "expense": 0.0, "balance": 0.0, "operations": 0})
            bucket[direction] = round(bucket[direction] + float(item["amount"] or 0), 2)
    for bucket in totals.values():
        bucket["balance"] = round(bucket["income"] - bucket["expense"], 2)
    return totals


def _month_rows(window: dict[str, dict], year: int) -> list[dict]:
    """Les douze mois d’une année, dans l’ordre."""
    rows = []
    for month_number in range(1, 13):
        key = _month_key(year, month_number)
        bucket = window.get(key, {"income": 0.0, "expense": 0.0, "balance": 0.0, "operations": 0})
        rows.append({
            "key": key, "month": month_number, "label": MONTHS[month_number - 1],
            "short": _month_short(month_number),
            "income": round(float(bucket.get("income") or 0), 2),
            "expense": round(float(bucket.get("expense") or 0), 2),
            "balance": round(float(bucket.get("balance") or 0), 2),
            "operations": int(bucket.get("operations") or 0),
        })
    return rows


def _advice_pct(reference: float, current: float):
    """Variation en % par rapport à une référence ; None si la référence est nulle."""
    try:
        reference = float(reference or 0)
        current = float(current or 0)
    except (TypeError, ValueError):
        return None
    if reference <= 0:
        return None
    return round((current - reference) / reference * 100.0, 1)


def _decimal_fr(value: object, digits: int = 1) -> str:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        number = 0.0
    return f"{number:,.{digits}f}".replace(",", "\u202f").replace(".", ",")


def _months_sum(window: dict[str, dict], keys: list[str]) -> dict:
    income = round(sum(float(window.get(key, {}).get("income") or 0) for key in keys), 2)
    expense = round(sum(float(window.get(key, {}).get("expense") or 0) for key in keys), 2)
    operations = sum(int(window.get(key, {}).get("operations") or 0) for key in keys)
    return {"income": income, "expense": expense, "balance": round(income - expense, 2),
            "operations": operations}


def _budget_advice(*, month_window: dict[str, dict], year: int, period: str, month_value: int | None,
                   start_month: int, end_month: int, period_name: str,
                   income: float, expense: float, net_income: float, net_expense: float,
                   categories: dict, savings_rate,
                   current_period: tuple[int, int],
                   unclassified_total: float, unclassified_count: int, pending_count: int,
                   operations_account_count: int) -> dict:
    """Lecture neutre du budget : répartition, tendances, statistiques annuelles.

    Les montants du partage entrées / dépenses sont ceux des tuiles (montant sur
    compte compris) ; les tendances comparent des mois entre eux sur les seuls
    mouvements (montant sur compte exclu) pour rester comparables.
    """
    income = round(float(income or 0), 2)
    expense = round(float(expense or 0), 2)
    net_income = round(float(net_income or 0), 2)
    net_expense = round(float(net_expense or 0), 2)
    remainder = round(income - expense, 2)
    expense_ratio = round(expense / income * 100.0, 1) if income > 0 else None
    observations: list[dict] = []
    advice: dict = {
        "split": {
            "income": income, "expense": expense, "remainder": remainder,
            "expense_ratio": expense_ratio, "savings_rate": savings_rate,
            "net_income": net_income, "net_expense": net_expense,
            "net_balance": round(net_income - net_expense, 2),
        },
        "trends": [],
        "observations": observations,
        "annual": None,
    }

    rows = _month_rows(month_window, year)
    rows_previous = _month_rows(month_window, year - 1)
    months_with_ops = [row for row in rows if row["operations"] > 0]
    tracked = len(months_with_ops)

    def trend(key: str, label: str, reference_income: float, reference_expense: float) -> dict:
        reference_income = round(float(reference_income or 0), 2)
        reference_expense = round(float(reference_expense or 0), 2)
        return {
            "key": key, "label": label,
            "income": net_income, "expense": net_expense,
            "ref_income": reference_income, "ref_expense": reference_expense,
            "income_delta": round(net_income - reference_income, 2),
            "expense_delta": round(net_expense - reference_expense, 2),
            "income_change": _advice_pct(reference_income, net_income),
            "expense_change": _advice_pct(reference_expense, net_expense),
        }

    average_income = round(sum(row["income"] for row in months_with_ops) / tracked, 2) if tracked else 0.0
    average_expense = round(sum(row["expense"] for row in months_with_ops) / tracked, 2) if tracked else 0.0

    if period == "month":
        previous_year, previous_month = _month_add(year, month_value or 1, -1)
        previous2_year, previous2_month = _month_add(year, month_value or 1, -2)
        previous = month_window.get(_month_key(previous_year, previous_month),
                                    {"income": 0.0, "expense": 0.0})
        previous2 = month_window.get(_month_key(previous2_year, previous2_month),
                                     {"income": 0.0, "expense": 0.0})
        advice["trends"].append(trend(
            "m-1", f"Mois -1 · {_month_short(previous_month)} {previous_year}",
            previous.get("income", 0.0), previous.get("expense", 0.0)))
        advice["trends"].append(trend(
            "m-2", f"Mois -2 · {_month_short(previous2_month)} {previous2_year}",
            previous2.get("income", 0.0), previous2.get("expense", 0.0)))
        # Base annuelle : moyenne des 12 derniers mois (mois choisi compris), pour
        # comparer un mois à une année entière même en janvier.
        trailing_keys = [_month_key(*_month_add(year, month_value or 1, -offset)) for offset in range(12)]
        trailing_filled = [month_window.get(key, {}) for key in trailing_keys]
        trailing_filled = [bucket for bucket in trailing_filled if int(bucket.get("operations") or 0) > 0]
        if trailing_filled:
            advice["trends"].append(trend(
                "annee", "Base annuelle · moyenne des 12 derniers mois",
                round(sum(float(bucket.get("income") or 0) for bucket in trailing_filled)
                      / len(trailing_filled), 2),
                round(sum(float(bucket.get("expense") or 0) for bucket in trailing_filled)
                      / len(trailing_filled), 2)))
    elif period == "year":
        previous_totals = _months_sum(month_window, [_month_key(year - 1, m) for m in range(1, 13)])
        if previous_totals["operations"]:
            advice["trends"].append(trend("annee-1", f"Année précédente · {year - 1}",
                                          previous_totals["income"], previous_totals["expense"]))
        if tracked:
            advice["trends"].append(trend("moyenne", f"Moyenne mensuelle {year}",
                                          average_income, average_expense))
    else:
        span = end_month - start_month + 1
        start_year, start_month_value = _month_add(year, start_month, -span)
        previous_keys = [_month_key(*_month_add(start_year, start_month_value, offset)) for offset in range(span)]
        previous_totals = _months_sum(month_window, previous_keys)
        if previous_totals["operations"] or net_income or net_expense:
            advice["trends"].append(trend("precedente", "Période précédente",
                                          previous_totals["income"], previous_totals["expense"]))
        last_year_totals = _months_sum(
            month_window, [_month_key(year - 1, m) for m in range(start_month, end_month + 1)])
        if last_year_totals["operations"]:
            advice["trends"].append(trend("annee-1", f"Même période · {year - 1}",
                                          last_year_totals["income"], last_year_totals["expense"]))

    # ---- Observations : lecture du partage entrées / dépenses ---------------
    if income <= 0 and expense <= 0:
        observations.append({
            "tone": "info", "title": "Aucune opération sur cette période",
            "detail": "Ajoutez ou importez des opérations : la lecture du budget apparaîtra ici dès les premières saisies.",
        })
    elif income <= 0:
        observations.append({
            "tone": "info", "title": "Aucune recette enregistrée sur cette période",
            "detail": f"Dépenses enregistrées : {_money_fr(expense)}. La part des dépenses dans les entrées ne peut pas encore être calculée.",
        })
    elif expense <= income:
        rate = round(remainder / income * 100.0, 1)
        observations.append({
            "tone": "positive", "title": f"Budget équilibré · {period_name}",
            "detail": f"{_decimal_fr(expense_ratio)} % des entrées couvrent les dépenses ; il reste {_money_fr(remainder)}, soit {_decimal_fr(rate)} % des entrées.",
        })
    else:
        gap = round(expense - income, 2)
        observations.append({
            "tone": "watch", "title": f"Dépenses supérieures aux entrées · {period_name}",
            "detail": f"Écart de {_money_fr(gap)} : les dépenses ({_money_fr(expense)}) représentent {_decimal_fr(expense_ratio)} % des entrées ({_money_fr(income)}).",
        })

    # ---- Tendances ------------------------------------------------------------
    for item in advice["trends"]:
        change = item["expense_change"]
        if change is None or abs(change) < 5:
            continue
        direction = "en hausse" if change > 0 else "en baisse"
        if change < 0:
            tone = "positive"
        elif change >= 15:
            tone = "watch"
        else:
            tone = "info"
        observations.append({
            "tone": tone,
            "title": f"Dépenses {direction} de {_decimal_fr(abs(change))} % · {item['label']}",
            "detail": f"{_money_fr(item['ref_expense'])} → {_money_fr(item['expense'])} (écart de {_money_fr(item['expense_delta'])}).",
        })

    # ---- Poste de dépense le plus lourd --------------------------------------
    expense_categories = [
        item for item in (categories.get("expense") or [])
        if float(item.get("amount") or 0) > 0
        and not str(item.get("category") or "").startswith("Dette (montant sur compte)")
    ]
    if expense > 0 and expense_categories:
        top = expense_categories[0]
        share = round(float(top["amount"]) / expense * 100.0, 1)
        observations.append({
            "tone": "info", "title": f"Poste le plus lourd : {top['category']}",
            "detail": f"{_money_fr(top['amount'])} sur {period_name.lower()}, soit {_decimal_fr(share)} % des dépenses.",
        })

    # ---- Statistiques de l’année ---------------------------------------------
    if period == "year":
        current_year, current_month = current_period
        if year < current_year:
            elapsed = 12
        elif year == current_year:
            elapsed = current_month
        else:
            elapsed = 0
        elapsed_rows = [row for row in rows if row["month"] <= elapsed] if elapsed else []
        missing_months = [row for row in elapsed_rows if row["operations"] == 0]
        difficult = [
            {"month": row["month"], "label": row["label"], "income": row["income"],
             "expense": row["expense"], "gap": round(row["expense"] - row["income"], 2)}
            for row in months_with_ops if row["balance"] < 0
        ]
        best = max(months_with_ops, key=lambda row: row["balance"], default=None)
        worst = min(months_with_ops, key=lambda row: row["balance"], default=None)

        def month_summary(row: dict | None):
            if not row:
                return None
            return {"month": row["month"], "label": row["label"], "income": row["income"],
                    "expense": row["expense"], "balance": row["balance"]}

        advice["annual"] = {
            "months_tracked": tracked,
            "months_elapsed": elapsed,
            "months_missing": [row["label"] for row in missing_months],
            "average_income": average_income,
            "average_expense": average_expense,
            "average_balance": round(average_income - average_expense, 2),
            "difficult_months": difficult,
            "difficult_total": round(sum(item["gap"] for item in difficult), 2),
            "best_month": month_summary(best),
            # Un seul mois renseigné : « le plus tendu » répéterait « le plus confortable ».
            "worst_month": month_summary(worst) if (best and worst and worst["month"] != best["month"]) else None,
            "month_balances": [
                {"label": row["short"], "balance": row["balance"], "operations": row["operations"]}
                for row in rows
            ],
            "top_categories": [
                {"category": item["category"], "amount": round(float(item["amount"]), 2),
                 "share": round(float(item["amount"]) / expense * 100.0, 1)}
                for item in expense_categories[:5]
            ] if expense > 0 else [],
            "unclassified_total": round(float(unclassified_total or 0), 2),
            "unclassified_count": int(unclassified_count or 0),
            "pending_count": int(pending_count or 0),
        }

        if difficult:
            labels = ", ".join(item["label"] for item in difficult[:4])
            if len(difficult) > 4:
                labels += "…"
            observations.append({
                "tone": "watch",
                "title": f"{len(difficult)} mois où les dépenses dépassent les entrées",
                "detail": f"{labels} — écart cumulé de {_money_fr(advice['annual']['difficult_total'])}.",
            })
        elif tracked >= 2:
            observations.append({
                "tone": "positive", "title": "Aucun mois déficitaire sur l’année",
                "detail": f"Les {tracked} mois renseignés présentent tous un solde positif.",
            })
        if best and tracked >= 2:
            observations.append({
                "tone": "positive", "title": f"Mois le plus confortable : {best['label']}",
                "detail": f"Solde de {_money_fr(best['balance'])} (recettes {_money_fr(best['income'])} – dépenses {_money_fr(best['expense'])}).",
            })
        if worst and tracked >= 2 and worst["balance"] < 0:
            observations.append({
                "tone": "info", "title": f"Mois le plus tendu : {worst['label']}",
                "detail": f"Solde de {_money_fr(worst['balance'])} (recettes {_money_fr(worst['income'])} – dépenses {_money_fr(worst['expense'])}).",
            })
        if missing_months and elapsed:
            labels = ", ".join(row["label"] for row in missing_months[:4])
            if len(missing_months) > 4:
                labels += "…"
            observations.append({
                "tone": "info", "title": f"{len(missing_months)} mois sans opération",
                "detail": f"Aucune opération enregistrée en {labels} : les moyennes ne portent que sur les {tracked} mois renseignés.",
            })
        if unclassified_count:
            observations.append({
                "tone": "info", "title": "Des dépenses restent à classer",
                "detail": f"{_money_fr(unclassified_total)} en nature « À classer » sur {unclassified_count} ventilation(s) : les répartitions par nature en tiennent compte.",
            })
        if pending_count:
            observations.append({
                "tone": "info", "title": f"{pending_count} opération(s) en attente de validation",
                "detail": "Elles n’entrent dans les totaux qu’après confirmation (bouton ✓ dans Opérations).",
            })
        if not operations_account_count:
            observations.append({
                "tone": "info", "title": "Aucun compte courant désigné pour les opérations",
                "detail": "Désignez un compte dans Comptes pour que la trésorerie et le solde du compte soient suivis.",
            })

    return advice


def _alert_entry(alert_id: str, gravity: str, alert_type: str, title: str, message: str,
                 view: str, action: str) -> dict:
    return {
        "id": alert_id, "gravite": gravity, "type": alert_type,
        "type_label": ALERT_TYPE_LABELS.get(alert_type, alert_type),
        "title": title, "message": message, "view": view, "action": action,
    }


def _compute_alerts(db: sqlite3.Connection) -> list[dict]:
    """Alertes système : calculées à chaque lecture, jamais stockées.

    Comme dans GestiDocu, une alerte n’est pas un ÉVÈNEMENT mais un ÉTAT : elle
    disparaît dès que la situation est corrigée (paiement enregistré, opération
    validée, compte désigné…) sans qu’aucune ligne n’ait à être effacée. On ne
    peut donc pas « marquer lu » : une alerte s’éteint quand on a agi.

    Chaque source est protégée : une donnée inattendue ne doit jamais empêcher
    l’écran de s’afficher.
    """
    alerts: list[dict] = []
    today = date.today()
    today_iso = today.isoformat()
    year_now, month_now = _current_period(db)
    # Seuils réglables du centre transversal (Lot 2) : les constantes
    # ADVICE_* restent les valeurs par défaut du foyer.
    try:
        thresholds = transversal.get_settings(
            db, _module_household_id())["thresholds"]
    except Exception:
        thresholds = dict(transversal.THRESHOLD_DEFAULTS)

    try:
        operations_accounts = _operations_accounts(db)
        operation_ids = {account["id"] for account in operations_accounts}
        window_start = _month_key(*_month_add(year_now, month_now, -11))
        window_end = _month_key(year_now, month_now)
        recent_window = _monthly_totals_window(db, operation_ids, window_start, window_end)
    except Exception:
        operations_accounts, operation_ids, recent_window = [], set(), {}

    # 1. Loyers non enregistrés dans le système (locations).
    try:
        rows = db.execute(
            "SELECT * FROM properties WHERE active=1 AND occupancy='En location' ORDER BY name COLLATE NOCASE"
        ).fetchall()
        if rows:
            ids = [row["id"] for row in rows]
            tenancies = _property_tenancies_map(db, ids)
            payments = _rent_payments_map(db, ids)
            archives = _rent_archives_map(db, ids)
            late = []
            for row in rows:
                summary = _rental_summary(
                    row, [], tenancies.get(row["id"], {"current": None, "history": []}),
                    payments.get(row["id"], []), archives.get(row["id"], []))
                if summary.get("alert"):
                    late.append((row, summary))
            if late:
                months = sum(int(pair[1].get("unpaid_count") or 0) for pair in late)
                total = round(sum(float(pair[1].get("unpaid_total") or 0) for pair in late), 2)
                worst_delay = max(int(pair[1].get("max_delay_days") or 0) for pair in late)
                names = ", ".join(pair[0]["name"] for pair in late[:2])
                if len(late) > 2:
                    names += "…"
                alerts.append(_alert_entry(
                    "loyers", "urgent" if (worst_delay >= 30 or months > 2) else "attention", "loyers",
                    f"{months} loyer{'s' if months > 1 else ''} non enregistré{'s' if months > 1 else ''} dans le système",
                    f"{_money_fr(total)} attendus sur {names}. Confirmez l’encaissement, ou préparez une relance depuis Locations & rentes.",
                    "locations", "Ouvrir Locations & rentes"))
    except Exception:
        pass

    # 2. Compte courant désigné pour les opérations du ménage.
    try:
        if not operations_accounts:
            alerts.append(_alert_entry(
                "comptes", "attention", "comptes",
                "Aucun compte courant désigné pour les opérations",
                "La Vue d’ensemble suit les comptes courants désignés. Choisissez-en un dans Comptes pour que recettes, dépenses et solde du compte soient suivis.",
                "comptes", "Ouvrir Comptes"))
    except Exception:
        pass

    # 3. Liquidité : solde des comptes des opérations face aux dépenses moyennes.
    try:
        if operations_accounts:
            balance_total = round(sum(float(account.get("balance") or 0) for account in operations_accounts), 2)
            keys = [_month_key(*_month_add(year_now, month_now, delta)) for delta in (-2, -1, 0)]
            expenses = [float(recent_window.get(key, {}).get("expense") or 0) for key in keys]
            filled = [value for value in expenses if value > 0]
            average_expense = round(sum(filled) / len(filled), 2) if filled else 0.0
            if balance_total < 0:
                alerts.append(_alert_entry(
                    "liquidite", "urgent", "liquidite",
                    "Solde des comptes courants négatif",
                    f"Le solde cumulé des comptes des opérations est de {_money_fr(balance_total)}. Vérifiez un virement ou une saisie manquante.",
                    "comptes", "Ouvrir Comptes"))
            elif average_expense > 0 and balance_total < average_expense * float(thresholds.get('liquidity_months', ADVICE_LIQUIDITY_MONTHS)):
                alerts.append(_alert_entry(
                    "liquidite", "attention", "liquidite",
                    "Peu de liquidités d’avance",
                    f"{_money_fr(balance_total)} disponibles pour des dépenses mensuelles moyennes de {_money_fr(average_expense)}. À garder en tête avant les prochaines échéances.",
                    "comptes", "Ouvrir Comptes"))
    except Exception:
        pass

    # 4. Endettement : capital restant dû et mensualités des emprunts actifs.
    try:
        active_loans = []
        for row in db.execute("SELECT * FROM loans").fetchall():
            summary = _loan_summary(db, row)
            if summary.get("status") == "active" and not summary.get("settled"):
                active_loans.append(summary)
        if active_loans:
            remaining_total = round(sum(loan["remaining"] for loan in active_loans), 2)
            monthly_total = round(sum(loan["monthly_total"] for loan in active_loans), 2)
            annual_income = round(sum(float(recent_window.get(_month_key(*_month_add(year_now, month_now, delta)),
                                                              {}).get("income") or 0)
                                      for delta in range(-11, 1)), 2)
            if annual_income > 0:
                ratio = remaining_total / annual_income
                monthly_income = annual_income / 12.0
                share = (monthly_total / monthly_income) if monthly_income > 0 else None
                gravity = ""
                if ratio >= float(thresholds.get('debt_ratio_urgent', ADVICE_DEBT_RATIO_URGENT)) or (share is not None and share >= 0.5):
                    gravity = "urgent"
                elif ratio >= float(thresholds.get('debt_ratio_attention', ADVICE_DEBT_RATIO_ATTENTION)) or (share is not None and share >= ADVICE_DEBT_PAYMENT_SHARE):
                    gravity = "attention"
                if gravity:
                    parts = [
                        f"capital restant dû de {_money_fr(remaining_total)}",
                        f"soit {_decimal_fr(ratio)} × les recettes des 12 derniers mois ({_money_fr(annual_income)})",
                    ]
                    if share is not None:
                        parts.append(f"mensualités de {_money_fr(monthly_total)} ({_decimal_fr(share * 100)} % des recettes mensuelles)")
                    alerts.append(_alert_entry(
                        "dette", gravity, "dette",
                        "Endettement élevé" if gravity == "urgent" else "Endettement à surveiller",
                        " ; ".join(parts).capitalize()
                        + ". Consultez Emprunts pour le détail du capital restant dû.",
                        "emprunts", "Ouvrir Emprunts"))
    except Exception:
        pass

    # 5. Dernier mois renseigné : dépenses au-dessus des entrées.
    try:
        latest_key = ""
        latest_bucket = None
        for delta in range(0, 12):
            key = _month_key(*_month_add(year_now, month_now, -delta))
            bucket = recent_window.get(key)
            if bucket and int(bucket.get("operations") or 0) > 0:
                latest_key, latest_bucket = key, bucket
                break
        if latest_bucket is not None:
            income = float(latest_bucket.get("income") or 0)
            expense = float(latest_bucket.get("expense") or 0)
            if expense > income:
                gap = round(expense - income, 2)
                alerts.append(_alert_entry(
                    "deficit", "attention", "deficit",
                    f"Dépenses supérieures aux entrées en {_period_label(latest_key)}",
                    f"Écart de {_money_fr(gap)} : dépenses {_money_fr(expense)} pour {_money_fr(income)} de recettes.",
                    "overview", "Voir la Vue d’ensemble"))
    except Exception:
        pass

    # 6. Opérations en attente de validation.
    try:
        pending = int(db.execute("SELECT COUNT(*) FROM transactions WHERE validated=0").fetchone()[0] or 0)
        if pending:
            alerts.append(_alert_entry(
                "a_valider", "attention", "a_valider",
                f"{pending} opération{'s' if pending > 1 else ''} en attente de validation",
                "Elles n’entrent dans les totaux qu’après confirmation (bouton ✓ dans Opérations).",
                "transactions", "Ouvrir Opérations"))
    except Exception:
        pass

    # 7. Dépenses de l’année encore « À classer ».
    try:
        row = db.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(a.amount), 0) AS total FROM allocations a "
            "JOIN transactions t ON t.id = a.transaction_id "
            "WHERE t.kind='expense' AND t.validated=1 AND t.imputation_month BETWEEN ? AND ? "
            "AND trim(a.category) = 'À classer'",
            (f"{year_now}-01", f"{year_now}-12"),
        ).fetchone()
        if row and int(row["n"] or 0) > 0:
            alerts.append(_alert_entry(
                "a_classer", "info", "a_classer",
                f"{int(row['n'])} dépense{'s' if int(row['n']) > 1 else ''} à classer",
                f"{_money_fr(row['total'])} en nature « À classer » sur {year_now}. Leur donner une nature affine les répartitions par nature.",
                "transactions", "Ouvrir Opérations"))
    except Exception:
        pass

    # 8. Échéances d’emprunt non enregistrées.
    try:
        overdue = []
        for row in db.execute("SELECT * FROM loans").fetchall():
            summary = _loan_summary(db, row)
            if summary.get("status") != "active" or summary.get("settled"):
                continue
            next_due = str(summary.get("next_due_date") or "")
            if not next_due:
                continue
            try:
                due_date = date.fromisoformat(next_due)
            except ValueError:
                continue
            delay = (today - due_date).days
            if delay > int(thresholds.get('loan_grace_days', ADVICE_ALERT_LOAN_GRACE_DAYS)):
                overdue.append((summary, delay))
        if overdue:
            names = ", ".join(item["label"] for item, _ in overdue[:2])
            if len(overdue) > 2:
                names += "…"
            longest = max(delay for _, delay in overdue)
            alerts.append(_alert_entry(
                "echeance_emprunt", "attention", "echeance_emprunt",
                f"{len(overdue)} échéance{'s' if len(overdue) > 1 else ''} d’emprunt non enregistrée{'s' if len(overdue) > 1 else ''}",
                f"{names} : la prochaine échéance était due il y a {longest} jours. Enregistrez le versement pour tenir le suivi à jour.",
                "emprunts", "Ouvrir Emprunts"))
    except Exception:
        pass

    # 9. Polices d’assurance encore actives malgré une date de fin dépassée.
    try:
        rows = db.execute(
            "SELECT label FROM insurance_policies WHERE active=1 AND status='Active' "
            "AND end_date <> '' AND end_date < ?", (today_iso,)
        ).fetchall()
        if rows:
            names = ", ".join(row["label"] for row in rows[:3])
            if len(rows) > 3:
                names += "…"
            alerts.append(_alert_entry(
                "assurance_echeance", "info", "assurance_echeance",
                f"{len(rows)} police{'s' if len(rows) > 1 else ''} arrivée{'s' if len(rows) > 1 else ''} à échéance",
                f"{names} : la date de fin est dépassée alors que la police est toujours « Active ». Vérifiez si elle a été renouvelée.",
                "protection", "Ouvrir Protection"))
    except Exception:
        pass

    # 10. Relevé du mois en cours : montant sur compte non saisi.
    try:
        if operations_accounts or recent_window:
            row = db.execute(
                "SELECT 1 FROM month_balances WHERE year=? AND month=?", (year_now, month_now)).fetchone()
            if row is None:
                alerts.append(_alert_entry(
                    "releve", "info", "releve",
                    "Montant sur compte du mois non saisi",
                    f"Le montant sur compte de {MONTHS[month_now - 1].lower()} {year_now} n’est pas renseigné : le solde du compte est calculé sans.",
                    "overview", "Voir la Vue d’ensemble"))
    except Exception:
        pass

    # 11. Sauvegarde de la base : échec, retard, ou aucune copie.
    try:
        if not _demo_mode():
            backup_settings = _backup_settings(db)
            backup_state = _backup_state(db)
            backup_files = _backup_files()
            last_error = str(backup_state.get("last_error") or "").strip()
            last_at = str(backup_state.get("last_at") or "").strip()
            last_moment = None
            if last_at:
                try:
                    last_moment = datetime.fromisoformat(last_at)
                except ValueError:
                    last_moment = None
            if last_moment is None and backup_files:
                try:
                    last_moment = datetime.fromisoformat(backup_files[0]["created_at"])
                except ValueError:
                    last_moment = None
            frequency_label = BACKUP_FREQUENCIES[backup_settings["frequency"]]["label"].lower()
            frequency_days = BACKUP_FREQUENCIES[backup_settings["frequency"]]["days"]
            if last_error:
                alerts.append(_alert_entry(
                    "sauvegarde", "attention", "sauvegarde",
                    "Sauvegarde de la base en échec",
                    f"La dernière sauvegarde a échoué : {last_error}. Vérifiez l’espace disque et les droits du dossier de sauvegarde dans Paramètres.",
                    "parametres", "Ouvrir Paramètres"))
            elif backup_settings["auto"]:
                if last_moment is None:
                    alerts.append(_alert_entry(
                        "sauvegarde", "attention", "sauvegarde",
                        "Sauvegarde automatique jamais exécutée",
                        f"La sauvegarde automatique est activée ({frequency_label}) mais aucune copie n’a encore été créée. Vérifiez le dossier de sauvegarde dans Paramètres.",
                        "parametres", "Ouvrir Paramètres"))
                elif (datetime.now() - last_moment) > timedelta(days=frequency_days * BACKUP_ALERT_LATE_FACTOR):
                    days_late = (datetime.now() - last_moment).days
                    alerts.append(_alert_entry(
                        "sauvegarde", "attention", "sauvegarde",
                        "Sauvegarde automatique en retard",
                        f"Dernière sauvegarde il y a {days_late} jour{'s' if days_late > 1 else ''} alors que la fréquence choisie est « {frequency_label} ». Vérifiez le dossier de sauvegarde dans Paramètres.",
                        "parametres", "Ouvrir Paramètres"))
            elif last_moment is None and not backup_files:
                alerts.append(_alert_entry(
                    "sauvegarde", "info", "sauvegarde",
                    "Aucune sauvegarde de la base",
                    "Aucune copie de la base n’a encore été créée. Paramètres › Sauvegarde permet de télécharger une copie sur ce poste et d’activer une sauvegarde automatique.",
                    "parametres", "Ouvrir Paramètres"))
    except Exception:
        pass

    # 12. Échéances déclarées par chaque plugin actif (Lot 2) : seules les
    # familles adoptées alertent, dans la fenêtre réglable. Le noyau
    # (loyers, emprunts, polices) a déjà ses alertes ci-dessus : ses
    # échéances ne sont pas ré-alertées ici, pour ne pas doubler.
    try:
        settings = transversal.get_settings(db, _module_household_id())
        enabled = {item["id"] for item in _modules_payload(db) if item["enabled"]}
        providers = plugins.deadline_providers(enabled)
        window = int(settings["thresholds"].get("deadline_alert_days", 14))
        plugin_deadlines = []
        for plugin_id, provider in providers.items():
            try:
                plugin_deadlines.extend(provider(
                    db, _module_household_id(),
                    today - timedelta(days=30), today + timedelta(days=window)) or [])
            except Exception:
                continue
        for item in plugin_deadlines:
            item.setdefault("family", item.get("source", "operations"))
        alerts.extend(transversal.deadline_alerts(plugin_deadlines, settings, today))
    except Exception:
        pass

    alerts.sort(key=lambda item: (ALERT_GRAVITY_ORDER.get(item["gravite"], 9), item["id"]))
    return alerts


@app.get("/api/alerts")
def list_alerts():
    """Alertes de l'état du foyer, mémoire et adoption appliquées (Lot 2).

    Recalculées à chaque ouverture ; la mémoire (vu / reporter /
    écarter / ne plus signaler), les seuils et l'adoption par
    familles décident de ce que la cloche montre. Les masquées sont
    comptées, jamais perdues : le centre les réaffiche.
    """
    with connect_db() as db:
        household_id = _module_household_id()
        settings = transversal.get_settings(db, household_id)
        memory = transversal.get_memory(db, household_id)
        visible, hidden = transversal.apply_memory(
            _compute_alerts(db), memory, settings)
    counts = {gravity: sum(1 for item in visible if item["gravite"] == gravity)
              for gravity in ALERT_GRAVITY_ORDER}
    return jsonify({
        "alerts": visible, "count": len(visible), "counts": counts,
        "unseen_count": sum(1 for item in visible if not item["seen"]),
        "hidden_count": len(hidden),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    })


@app.post("/api/alerts/memory")
def set_alert_memory():
    """Mémoire d'une alerte : vu, reporter, écarter, ne plus signaler, réafficher."""
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        household_id = _module_household_id()
        settings = transversal.get_settings(db, household_id)
        try:
            result = transversal.set_memory(
                db, household_id, clean_text(data.get("alert_key"), 200),
                clean_text(data.get("state"), 20),
                clean_text(data.get("fingerprint"), 64),
                snooze_days=int(data.get("snooze_days")
                                or settings["thresholds"].get("snooze_days", 7)))
        except (ValueError, TypeError) as exc:
            return jsonify(error=str(exc)), 400
        _audit(db, "pilotage", "memoire_alerte", "alerte",
               result["alert_key"], result["state"])
    return jsonify(result)


# ---------------------------------------------------------------------------
# Pilotage du foyer (Lot 2) : centre transversal, gardé par le plugin.
# La logique vit dans transversal.py ; ces routes ne font que brancher
# foyer actif, plugins actifs, jour pivot et journal d'audit.
# ---------------------------------------------------------------------------

def _pilotage_gate(db):
    if not _module_enabled(db, "pilotage"):
        return jsonify(
            error="L'option Pilotage du foyer n'est pas activée pour ce "
                  "foyer. Activez-la dans Paramètres > Plugins.",
            module_disabled=True), 403
    return None


def _pilotage_context(db):
    household_id = _module_household_id()
    settings = transversal.get_settings(db, household_id)
    enabled = {item["id"] for item in _modules_payload(db) if item["enabled"]}
    return household_id, settings, enabled


def _pilotage_deadlines(db, household_id, enabled, days=60, past_days=0):
    today = date.today()
    providers = plugins.deadline_providers(enabled)
    return transversal.collect_deadlines(
        db, household_id, providers,
        today - timedelta(days=past_days), today + timedelta(days=days))


@app.get("/api/pilotage/alertes")
def pilotage_alertes():
    """Centre d'alertes : visibles et masquées, avec raison du masquage."""
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        household_id, settings, _enabled = _pilotage_context(db)
        memory = transversal.get_memory(db, household_id)
        visible, hidden = transversal.apply_memory(
            _compute_alerts(db), memory, settings)
    reason_labels = {
        "famille_non_adoptee": "Famille non adoptée",
        "sous_niveau_minimal": "Sous le niveau minimal",
        "ne_plus_signaler": "Ne plus signaler",
        "reportee": "Reportée",
        "ecartee": "Écartée",
    }
    for item in hidden:
        item["hidden_reason_label"] = reason_labels.get(
            item.get("hidden_reason", ""), "Masquée")
    return jsonify({
        "alerts": visible, "hidden": hidden,
        "unseen_count": sum(1 for item in visible if not item["seen"]),
        "settings": settings,
        "families": transversal.families_payload(settings),
    })


@app.get("/api/pilotage/checklist")
def pilotage_checklist():
    """Checklist vivante du mois budgétaire, synchronisée à la lecture."""
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        household_id, settings, enabled = _pilotage_context(db)
        pivot_day = _pivot_day(db)
        year, month = _current_period(db)
        period_key = f"{year}-{month:02d}"
        deadlines, _providers = _pilotage_deadlines(db, household_id, enabled)
        if _demo_mode():
            # Démo lecture seule : la checklist fictive est semée, jamais synchronisée.
            items = transversal.list_checklist(db, household_id, settings, period_key)
        else:
            items = transversal.sync_checklist(
                db, household_id, settings, period_key, pivot_day, deadlines)
    return jsonify({
        "items": items, "period": period_key, "pivot_day": pivot_day,
        "next_review": transversal.next_review_date(date.today(), pivot_day).isoformat(),
        "total": len(items),
        "done": sum(1 for item in items if item["status"] == "done"),
        "families": transversal.families_payload(settings),
    })


@app.post("/api/pilotage/checklist")
def pilotage_checklist_create():
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        household_id, _settings, _enabled = _pilotage_context(db)
        year, month = _current_period(db)
        try:
            item = transversal.add_manual_item(
                db, household_id, clean_text(data.get("title"), 200),
                clean_text(data.get("detail"), 500),
                clean_text(data.get("due_date"), 10),
                period_key=f"{year}-{month:02d}")
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        _audit(db, "pilotage", "creation", "checklist", item["id"], item["title"])
    return jsonify(item), 201


@app.put("/api/pilotage/checklist/<int:item_id>")
def pilotage_checklist_update(item_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        household_id, _settings, _enabled = _pilotage_context(db)
        try:
            item = transversal.update_checklist_item(
                db, household_id, item_id, data)
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        _audit(db, "pilotage", "modification", "checklist", item["id"],
               f"{item['title']} — {item['status']}")
    return jsonify(item)


@app.delete("/api/pilotage/checklist/<int:item_id>")
def pilotage_checklist_delete(item_id: int):
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        household_id, _settings, _enabled = _pilotage_context(db)
        try:
            transversal.delete_manual_item(db, household_id, item_id)
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        _audit(db, "pilotage", "suppression", "checklist", item_id, "")
    return jsonify(deleted=True)


@app.get("/api/pilotage/calendrier")
def pilotage_calendrier():
    """Calendrier unifié des 60 prochains jours, fournisseurs déclarés."""
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        household_id, settings, enabled = _pilotage_context(db)
        deadlines, providers = _pilotage_deadlines(db, household_id, enabled)
        year, month = _current_period(db)
        items = transversal.list_checklist(
            db, household_id, settings, f"{year}-{month:02d}")
        payload = transversal.calendar_payload(deadlines, items, date.today(), 60)
    payload["providers"] = providers
    return jsonify(payload)


@app.get("/api/pilotage/tresorerie")
def pilotage_tresorerie():
    """Prévision de trésorerie 30/60/90 jours par compte, explicable."""
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        payload = transversal.cash_forecast(db)
    return jsonify(payload)


@app.get("/api/pilotage/recherche")
def pilotage_recherche():
    """Recherche globale v1, lecture seule, insensible aux accents."""
    query = clean_text(request.args.get("q"), 120)
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        household_id, _settings, enabled = _pilotage_context(db)
        payload = transversal.global_search(db, household_id, query, enabled)
    return jsonify(payload)


@app.get("/api/pilotage/engagements")
def pilotage_engagements():
    """Engagements récurrents unifiés, lecture seule, doublons signalés."""
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        household_id, _settings, enabled = _pilotage_context(db)
        payload = transversal.commitments(db, household_id, enabled)
    return jsonify(payload)


@app.get("/api/pilotage/reglages")
def pilotage_reglages():
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        _household_id, settings, _enabled = _pilotage_context(db)
    return jsonify({
        "settings": settings,
        "families": transversal.families_payload(settings),
        "threshold_defaults": transversal.THRESHOLD_DEFAULTS,
    })


@app.put("/api/pilotage/reglages")
def pilotage_reglages_update():
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        gate = _pilotage_gate(db)
        if gate:
            return gate
        household_id, settings, _enabled = _pilotage_context(db)
        try:
            updated = transversal.validate_settings(data, settings)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        transversal.save_settings(db, household_id, updated)
        _audit(db, "pilotage", "reglages", "seuils", household_id,
               "Seuils et adoption par familles")
    return jsonify({
        "settings": updated,
        "families": transversal.families_payload(updated),
    })


@app.get("/api/dashboard")
def dashboard_data():
    year = request.args.get("year", str(date.today().year), type=int)
    period = clean_text(request.args.get("period"), 20) or "year"
    if period not in DASHBOARD_PERIODS:
        return jsonify(error="Choisissez une période valide (année, semestre, trimestre ou mois)."), 400
    with connect_db() as db:
        year_now, month_now = _current_period(db)
    if year is None or year < 1900 or year > 2200:
        return jsonify(error="Choisissez une année valide."), 400

    quarter_value = semester_value = month_value = None
    try:
        if period == "month":
            month_value = int(request.args.get("month", month_now))
            if not 1 <= month_value <= 12:
                raise ValueError
            start_month, end_month = month_value, month_value
        elif period == "quarter":
            quarter_value = int(request.args.get("quarter", ((month_now - 1) // 3) + 1))
            if not 1 <= quarter_value <= 4:
                raise ValueError
            start_month = (quarter_value - 1) * 3 + 1
            end_month = start_month + 2
        elif period == "semester":
            semester_value = int(request.args.get("semester", 1 if month_now <= 6 else 2))
            if semester_value not in (1, 2):
                raise ValueError
            start_month = 1 if semester_value == 1 else 7
            end_month = start_month + 5
        else:
            start_month, end_month = 1, 12
    except (TypeError, ValueError):
        return jsonify(error="Choisissez une période valide (année, semestre, trimestre ou mois)."), 400

    start_key = f"{year}-{start_month:02d}"
    end_key = f"{year}-{end_month:02d}"
    meta = DASHBOARD_PERIODS[period]

    if period == "year":
        period_name = str(year)
        period_short = f"Année {year}"
    elif period == "semester":
        period_name = f"{_ordinal_fr(semester_value)} semestre {year}"
        period_short = f"S{semester_value} {year}"
    elif period == "quarter":
        period_name = f"{_ordinal_fr(quarter_value)} trimestre {year}"
        period_short = f"T{quarter_value} {year}"
    else:
        period_name = f"{MONTHS[month_value - 1]} {year}"
        period_short = f"{_month_short(month_value)} {year}"

    with connect_db() as db:
        operations_account_ids = _operations_account_ids(db)
        transfer_scope = _scoped_transfer_totals(
            db, operations_account_ids, start_key=start_key, end_key=end_key
        )
        totals = {r["kind"]: r["total"] or 0 for r in db.execute(
            "SELECT kind, SUM(amount) AS total FROM transactions "
            "WHERE imputation_month BETWEEN ? AND ? AND kind <> 'transfer' AND validated=1 GROUP BY kind",
            (start_key, end_key),
        )}
        pivot_day = _pivot_day(db)

        series: list[dict] = []
        if period == "month":
            days_in_month = calendar.monthrange(year, month_value)[1]
            last_day = days_in_month
            current_imputation = _imputation_month(date.today().isoformat(), pivot_day)
            if start_key == current_imputation:
                last_day = min(last_day, _day_in_imputed_month(date.today(), pivot_day))
            by_day: dict[int, dict[str, float]] = {}
            for row in db.execute(
                "SELECT date, kind, SUM(amount) AS total "
                "FROM transactions WHERE imputation_month = ? AND kind <> 'transfer' AND validated=1 GROUP BY date, kind",
                (start_key,),
            ):
                day_value = _day_in_imputed_month(row["date"], pivot_day)
                by_day.setdefault(day_value, {})[row["kind"]] = round(row["total"] or 0, 2)
            # Transferts comptés en recette (alimentation du compte courant) ou en dépense.
            for direction_key, items in (("income", transfer_scope["income"]), ("expense", transfer_scope["expense"])):
                for transfer in items:
                    date_text = transfer["date"]
                    if len(date_text) < 10:
                        continue
                    day_value = _day_in_imputed_month(date_text, pivot_day)
                    bucket = by_day.setdefault(day_value, {})
                    bucket[direction_key] = round(bucket.get(direction_key, 0) + transfer["amount"], 2)
            week_start = 1
            week_number = 1
            while week_start <= last_day:
                week_end = min(days_in_month, week_start + 6)
                if last_day < days_in_month:
                    week_end = min(week_end, last_day)
                income = sum(values.get("income", 0) for day, values in by_day.items() if week_start <= day <= week_end)
                expense = sum(values.get("expense", 0) for day, values in by_day.items() if week_start <= day <= week_end)
                series.append({
                    "key": f"w{week_number}",
                    "label": f"S{week_number}",
                    "full_label": f"Semaine {week_number} ({week_start}–{week_end} {MONTHS[month_value - 1].lower()})",
                    "month": month_value,
                    "income": round(income, 2),
                    "expense": round(expense, 2),
                })
                week_start += 7
                week_number += 1
        else:
            by_month: dict[int, dict[str, float]] = {}
            for row in db.execute(
                "SELECT CAST(substr(imputation_month, 6, 2) AS INTEGER) AS month, kind, SUM(amount) AS total "
                "FROM transactions WHERE imputation_month BETWEEN ? AND ? AND kind <> 'transfer' AND validated=1 GROUP BY month, kind",
                (start_key, end_key),
            ):
                by_month.setdefault(row["month"], {})[row["kind"]] = round(row["total"] or 0, 2)
            # Transferts comptés en recette ou en dépense sur la période.
            for direction_key, items in (("income", transfer_scope["income"]), ("expense", transfer_scope["expense"])):
                for transfer in items:
                    imputation_key = transfer.get("imputation_month") or transfer["date"][:7]
                    if len(imputation_key) < 7:
                        continue
                    try:
                        transfer_month = int(imputation_key[5:7])
                    except ValueError:
                        continue
                    if start_month <= transfer_month <= end_month:
                        bucket = by_month.setdefault(transfer_month, {})
                        bucket[direction_key] = round(bucket.get(direction_key, 0) + transfer["amount"], 2)
            for month_number in range(start_month, end_month + 1):
                values = by_month.get(month_number, {})
                series.append({
                    "key": f"m{month_number}",
                    "label": _month_short(month_number),
                    "full_label": MONTHS[month_number - 1],
                    "month": month_number,
                    "income": round(values.get("income", 0), 2),
                    "expense": round(values.get("expense", 0), 2),
                })

        categories = {"income": [], "expense": []}
        for row in db.execute(
            "SELECT t.kind, a.category, SUM(a.amount) AS total FROM transactions t JOIN allocations a ON a.transaction_id=t.id "
            "WHERE t.imputation_month BETWEEN ? AND ? AND t.kind <> 'transfer' AND t.validated=1 "
            "GROUP BY t.kind, a.category ORDER BY total DESC",
            (start_key, end_key),
        ):
            categories[row["kind"]].append({"category": row["category"], "amount": round(row["total"] or 0, 2)})
        # Transferts comptés dans les totaux : une part dédiée dans chaque répartition.
        if transfer_scope["income_total"] > 0:
            categories["income"].append({"category": "Transfert entrant (autre compte)", "amount": transfer_scope["income_total"]})
            categories["income"].sort(key=lambda item: item["amount"], reverse=True)
        if transfer_scope["expense_total"] > 0:
            categories["expense"].append({"category": "Transfert sortant (autre compte)", "amount": transfer_scope["expense_total"]})
            categories["expense"].sort(key=lambda item: item["amount"], reverse=True)

        latest = db.execute(
            "SELECT t.* FROM transactions t WHERE t.imputation_month BETWEEN ? AND ? ORDER BY date DESC, id DESC LIMIT 8",
            (start_key, end_key),
        ).fetchall()
        accounts = _savings_account_map(db)
        recent = [serialize_transaction(db, row, accounts, operations_account_ids) for row in latest]
        transaction_count = db.execute(
            "SELECT COUNT(*) FROM transactions WHERE imputation_month BETWEEN ? AND ? AND validated=1",
            (start_key, end_key),
        ).fetchone()[0]
        transfer_row = db.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(amount), 0) AS total FROM transactions "
            "WHERE imputation_month BETWEEN ? AND ? AND kind = 'transfer' AND validated=1",
            (start_key, end_key),
        ).fetchone()
        transfer_count = transfer_row["count"] or 0
        transfer_total = round(float(transfer_row["total"] or 0), 2)
        opening_row = db.execute(
            "SELECT opening_balance FROM month_balances WHERE year=? AND month=?",
            (year, start_month),
        ).fetchone()
        operations_accounts = _operations_accounts(db)
        month_window = _monthly_totals_window(db, operations_account_ids, f"{year - 1}-01", f"{year}-12")
        unclassified_row = db.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(a.amount), 0) AS total FROM allocations a "
            "JOIN transactions t ON t.id = a.transaction_id "
            "WHERE t.kind='expense' AND t.validated=1 AND t.imputation_month BETWEEN ? AND ? "
            "AND trim(a.category) = 'À classer'",
            (f"{year}-01", f"{year}-12"),
        ).fetchone()
        pending_count = db.execute("SELECT COUNT(*) FROM transactions WHERE validated=0").fetchone()[0]

    # Totaux des opérations de la période, transferts comptés inclus : un transfert qui
    # alimente un compte courant des opérations est une recette ; un transfert qui le
    # quitte vers un autre compte est une dépense.
    net_income = round(totals.get("income", 0) + transfer_scope["income_total"], 2)
    net_expense = round(totals.get("expense", 0) + transfer_scope["expense_total"], 2)
    net_balance = round(net_income - net_expense, 2)
    # Montant sur compte au début de la période (1er mois) : positif, c'est la première
    # entrée de la période ; négatif, c'est une dette (première sortie). Ainsi
    # recettes − dépenses donne toujours exactement le solde du compte affiché.
    opening_balance = round(float(opening_row["opening_balance"] or 0), 2) if opening_row is not None else 0.0
    opening_recorded = opening_row is not None
    income_total = net_income
    expense_total = net_expense
    if opening_balance > 0:
        income_total = round(net_income + opening_balance, 2)
        categories["income"].append({"category": "Montant sur compte", "amount": opening_balance})
        categories["income"].sort(key=lambda item: item["amount"], reverse=True)
    elif opening_balance < 0:
        dette = round(abs(opening_balance), 2)
        expense_total = round(net_expense + dette, 2)
        categories["expense"].append({"category": "Dette (montant sur compte)", "amount": dette})
        categories["expense"].sort(key=lambda item: item["amount"], reverse=True)
    balance = round(income_total - expense_total, 2)
    account_balance = balance

    suggestions = []
    if period == "month":
        month_series = series
        filled = [item for item in month_series if item["expense"] > 0]
        if len(filled) >= 2:
            before, now = filled[-2]["expense"], filled[-1]["expense"]
            if before > 0 and now > 0:
                change = (now - before) / before * 100
                if abs(change) >= 15:
                    direction = "augmenté" if change > 0 else "diminué"
                    suggestions.append({
                        "title": f"Vos dépenses ont {direction} de {abs(change):.0f} %",
                        "detail": f"{filled[-1]['full_label']} comparé à {filled[-2]['full_label']}. Regardez les postes qui ont le plus évolué.",
                    })
    else:
        monthly_expenses = [item["expense"] for item in series]
        filled_months = [i for i, amount in enumerate(monthly_expenses) if amount]
        if len(filled_months) >= 2:
            previous, current = filled_months[-2:]
            before, now = monthly_expenses[previous], monthly_expenses[current]
            if before > 0 and now > 0:
                change = (now - before) / before * 100
                if abs(change) >= 15:
                    direction = "augmenté" if change > 0 else "diminué"
                    suggestions.append({
                        "title": f"Vos dépenses ont {direction} de {abs(change):.0f} %",
                        "detail": f"{series[current]['full_label']} comparé à {series[previous]['full_label']}. Regardez les postes qui ont le plus évolué.",
                    })
    if income_total > 0 and expense_total > income_total:
        suggestions.append({
            "title": "Les dépenses dépassent les recettes",
            "detail": f"Sur {period_name.lower()}, les dépenses enregistrées sont supérieures aux recettes.",
        })

    savings_rate = round(net_balance / net_income * 100, 1) if net_income > 0 else None
    advice = _budget_advice(
        month_window=month_window, year=year, period=period, month_value=month_value,
        start_month=start_month, end_month=end_month, period_name=period_name,
        income=income_total, expense=expense_total, net_income=net_income, net_expense=net_expense,
        categories=categories, savings_rate=savings_rate,
        current_period=(year_now, month_now),
        unclassified_total=float(unclassified_row["total"] or 0),
        unclassified_count=int(unclassified_row["n"] or 0),
        pending_count=int(pending_count or 0),
        operations_account_count=len(operations_accounts),
    )

    return jsonify({
        "year": year,
        "period": period,
        "period_name": period_name,
        "period_short": period_short,
        "period_badge": meta["badge"],
        "period_genitive": meta["genitive"],
        "period_kpi": meta["kpi"],
        "period_rythme": meta["rythme"],
        "start_month": start_month,
        "end_month": end_month,
        "month": month_value if period == "month" else None,
        "quarter": quarter_value,
        "semester": semester_value,
        "income": income_total,
        "expense": expense_total,
        "balance": balance,
        "net_income": net_income,
        "net_expense": net_expense,
        "net_balance": net_balance,
        "opening_balance": opening_balance,
        "opening_recorded": opening_recorded,
        "account_balance": account_balance,
        "closing_balance": account_balance,
        "operations_accounts": operations_accounts,
        "savings_rate": savings_rate,
        "series": series,
        "categories": categories,
        "recent": recent,
        "transaction_count": transaction_count,
        "transfer_count": transfer_count,
        "transfer_total": transfer_total,
        "transfer_income_count": len(transfer_scope["income"]),
        "transfer_income_total": transfer_scope["income_total"],
        "transfer_expense_count": len(transfer_scope["expense"]),
        "transfer_expense_total": transfer_scope["expense_total"],
        "transfer_neutral_count": len(transfer_scope["neutral"]),
        "transfer_neutral_total": transfer_scope["neutral_total"],
        "suggestions": suggestions,
        "advice": advice,
    })


@app.get("/api/month-summary")
def month_summary():
    with connect_db() as db:
        default_year, default_month = _current_period(db)
    year = request.args.get("year", default_year, type=int)
    month = request.args.get("month", default_month, type=int)
    if not year or not month or year < 1900 or year > 2200 or not 1 <= month <= 12:
        return jsonify(error="Choisissez un mois valide."), 400
    with connect_db() as db:
        year_now, month_now = _current_period(db)

    def totals_for_month(db: sqlite3.Connection, target_year: int, target_month: int,
                         account_ids: set[int]) -> tuple[float, float, float]:
        period_key = f"{target_year}-{target_month:02d}"
        rows = db.execute(
            "SELECT kind, SUM(amount) AS total FROM transactions "
            "WHERE imputation_month = ? AND kind <> 'transfer' AND validated=1 GROUP BY kind",
            (period_key,),
        ).fetchall()
        values = {row["kind"]: round(row["total"] or 0, 2) for row in rows}
        # Transferts comptés : alimentation du compte courant (recette) ou sortie (dépense).
        transfers = _scoped_transfer_totals(db, account_ids, period_key=period_key)
        income = round(values.get("income", 0.0) + transfers["income_total"], 2)
        expense = round(values.get("expense", 0.0) + transfers["expense_total"], 2)
        return income, expense, round(income - expense, 2)

    def opening_for(db: sqlite3.Connection, target_year: int, target_month: int) -> tuple[float, bool]:
        row = db.execute(
            "SELECT opening_balance FROM month_balances WHERE year=? AND month=?",
            (target_year, target_month),
        ).fetchone()
        if row is None:
            return 0.0, False
        return round(float(row["opening_balance"] or 0), 2), True

    with connect_db() as db:
        operations_account_ids = _operations_account_ids(db)
        income, expense, balance = totals_for_month(db, year, month, operations_account_ids)
        previous_year, previous_month = (year - 1, 12) if month == 1 else (year, month - 1)
        previous_income, previous_expense, previous_balance = totals_for_month(
            db, previous_year, previous_month, operations_account_ids
        )
        opening_balance, opening_recorded = opening_for(db, year, month)
        previous_opening, _ = opening_for(db, previous_year, previous_month)
        operations_accounts = _operations_accounts(db)
        transfer_row = db.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(amount), 0) AS total FROM transactions "
            "WHERE imputation_month = ? AND kind = 'transfer' AND validated=1",
            (f"{year}-{month:02d}",),
        ).fetchone()
        transfer_count = transfer_row["count"] or 0
        transfer_total = round(float(transfer_row["total"] or 0), 2)
        transfer_scope = _scoped_transfer_totals(db, operations_account_ids, period_key=f"{year}-{month:02d}")
        # Prévisionnel fin de mois : opérations non validées imputées à ce mois,
        # transferts classés comme dans les totaux validés (neutres exclus).
        pending_rows = db.execute(
            "SELECT kind, SUM(amount) AS total, COUNT(*) AS count FROM transactions "
            "WHERE imputation_month = ? AND kind <> 'transfer' AND validated=0 GROUP BY kind",
            (f"{year}-{month:02d}",),
        ).fetchall()
        pending_values = {row["kind"]: (round(row["total"] or 0, 2), row["count"] or 0) for row in pending_rows}
        pending_transfers = _scoped_transfer_totals(
            db, operations_account_ids, period_key=f"{year}-{month:02d}", validated=0)
        pending_income = round(pending_values.get("income", (0.0, 0))[0] + pending_transfers["income_total"], 2)
        pending_expense = round(pending_values.get("expense", (0.0, 0))[0] + pending_transfers["expense_total"], 2)
        pending_income_count = pending_values.get("income", (0.0, 0))[1] + len(pending_transfers["income"])
        pending_expense_count = pending_values.get("expense", (0.0, 0))[1] + len(pending_transfers["expense"])
        series = []
        for target_month in range(1, 13):
            month_income, month_expense, month_balance = totals_for_month(db, year, target_month, operations_account_ids)
            series.append({
                "month": target_month,
                "income": month_income,
                "expense": month_expense,
                "balance": month_balance,
            })

    def percent_change(current: float, previous: float) -> float | None:
        if previous <= 0:
            return None
        return round((current - previous) / previous * 100, 1)

    previous_closing = round(previous_opening + previous_balance, 2)
    return jsonify({
        "year": year,
        "month": month,
        "income": income,
        "expense": expense,
        "balance": balance,
        "opening_balance": opening_balance,
        "opening_recorded": opening_recorded,
        "closing_balance": round(opening_balance + balance, 2),
        "pending_income": pending_income,
        "pending_expense": pending_expense,
        "pending_income_count": pending_income_count,
        "pending_expense_count": pending_expense_count,
        "forecast_balance": round(opening_balance + balance + pending_income - pending_expense, 2),
        "operations_accounts": operations_accounts,
        "transfer_count": transfer_count,
        "transfer_total": transfer_total,
        "transfer_income_count": len(transfer_scope["income"]),
        "transfer_income_total": transfer_scope["income_total"],
        "transfer_expense_count": len(transfer_scope["expense"]),
        "transfer_expense_total": transfer_scope["expense_total"],
        "transfer_neutral_count": len(transfer_scope["neutral"]),
        "transfer_neutral_total": transfer_scope["neutral_total"],
        "previous_closing": previous_closing,
        "previous": {
            "year": previous_year,
            "month": previous_month,
            "income": previous_income,
            "expense": previous_expense,
            "balance": previous_balance,
            "opening_balance": previous_opening,
            "closing_balance": previous_closing,
        },
        "is_current_month": (year, month) == (year_now, month_now),
        "current_period": {"year": year_now, "month": month_now},
        "savings_rate": round(balance / income * 100, 1) if income > 0 else None,
        "income_change_pct": percent_change(income, previous_income),
        "expense_change_pct": percent_change(expense, previous_expense),
        "balance_change": round(balance - previous_balance, 2),
        "series": series,
    })


@app.put("/api/month-opening")
def set_month_opening():
    data = request.get_json(silent=True) or {}
    try:
        year = int(data.get("year"))
        month = int(data.get("month"))
        opening = round(float(data.get("opening") or 0), 2)
    except (TypeError, ValueError):
        return jsonify(error="Le solde de départ n’est pas valide."), 400
    if not 1900 <= year <= 2200 or not 1 <= month <= 12:
        return jsonify(error="Choisissez un mois valide."), 400
    if abs(opening) > 1_000_000_000:
        return jsonify(error="Le solde de départ est trop élevé."), 400
    with connect_db() as db:
        previous = db.execute(
            "SELECT opening_balance FROM month_balances WHERE year=? AND month=?",
            (year, month)).fetchone()
        db.execute(
            "INSERT INTO month_balances(year, month, opening_balance, updated_at) VALUES(?, ?, ?, CURRENT_TIMESTAMP) "
            "ON CONFLICT(year, month) DO UPDATE SET opening_balance=excluded.opening_balance, updated_at=CURRENT_TIMESTAMP",
            (year, month, opening),
        )
        _audit(db, "comptes", "modification", "solde_ouverture",
               f"{year}-{month:02d}", f"Montant sur compte {month:02d}/{year}",
               before={"opening_balance": previous["opening_balance"] if previous else None},
               after={"opening_balance": opening})
    return jsonify(year=year, month=month, opening_balance=opening, opening_recorded=True)


@app.get("/api/transaction-options")
def transaction_options():
    """Natures et origines disponibles pour les filtres : sur l’année ou sur le mois choisi."""
    year = clean_text(request.args.get("year"), 4) or str(date.today().year)
    raw_month = clean_text(request.args.get("month"), 2)
    month = None
    if raw_month:
        try:
            month = int(raw_month)
        except (TypeError, ValueError):
            return jsonify(error="Choisissez un mois valide pour les filtres."), 400
        if not 1 <= month <= 12:
            return jsonify(error="Choisissez un mois valide pour les filtres."), 400
    # Un mois sélectionné restreint les natures et origines proposées à ce mois : les filtres
    # restent cohérents avec la période affichée au lieu de renvoyer toute l’année.
    date_column, period_value = ("t.imputation_month", f"{year}-{month:02d}") if month else ("substr(t.imputation_month, 1, 4)", year)
    origin_column, origin_value = ("imputation_month", f"{year}-{month:02d}") if month else ("substr(imputation_month, 1, 4)", year)
    with connect_db() as db:
        categories = [row[0] for row in db.execute(
            "SELECT DISTINCT a.category FROM allocations a JOIN transactions t ON t.id = a.transaction_id "
            f"WHERE {date_column}=? AND trim(a.category) <> '' ORDER BY a.category COLLATE NOCASE",
            (period_value,),
        )]
        origins = [row[0] for row in db.execute(
            "SELECT DISTINCT origin FROM transactions "
            f"WHERE {origin_column}=? AND trim(origin) <> '' "
            "AND kind <> 'transfer' ORDER BY origin COLLATE NOCASE",
            (origin_value,),
        )]
        accounts = _active_savings_accounts(db)
    return jsonify({"categories": categories, "origins": origins, "accounts": accounts, "month": month, "year": int(year) if year.isdigit() else year})


@app.get("/api/transactions")
def list_transactions():
    year = request.args.get("year", str(date.today().year))
    month = request.args.get("month", "")
    kind = request.args.get("kind", "")
    category = clean_text(request.args.get("category"))
    origin = clean_text(request.args.get("origin"))
    try:
        year_int = int(year)
    except (TypeError, ValueError):
        return jsonify(error="Année invalide."), 400
    month_int: int | None = None
    if month:
        try:
            month_int = int(month)
        except (TypeError, ValueError):
            return jsonify(error="Choisissez un mois valide."), 400
        if not 1 <= month_int <= 12:
            return jsonify(error="Choisissez un mois valide."), 400
    query = "SELECT * FROM transactions WHERE substr(imputation_month, 1, 4)=?"
    params: list = [year]
    if month_int is not None:
        query += " AND substr(imputation_month, 6, 2)=?"
        params.append(f"{month_int:02d}")
    if kind in ("income", "expense", "transfer"):
        query += " AND kind=?"
        params.append(kind)
    if category:
        query += " AND EXISTS (SELECT 1 FROM allocations a WHERE a.transaction_id = transactions.id AND a.category = ?)"
        params.append(category)
    if origin:
        query += " AND origin = ?"
        params.append(origin)
    query += " ORDER BY CASE WHEN kind = 'expense' THEN 0 WHEN kind = 'income' THEN 1 ELSE 2 END, date DESC, id DESC"
    with connect_db() as db:
        rows = db.execute(query, params).fetchall()
        accounts = _savings_account_map(db)
        operations_account_ids = _operations_account_ids(db)
        result = [serialize_transaction(db, row, accounts, operations_account_ids) for row in rows]
    return jsonify(result)


@app.post("/api/transactions")
def create_transaction():
    data = request.get_json(silent=True) or {}
    kind = data.get("kind")
    label = clean_text(data.get("label"))
    date_value = clean_text(data.get("date"), 10)
    try:
        amount = round(float(data.get("amount")), 2)
        date_obj = datetime.strptime(date_value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return jsonify(error="La date ou le montant n’est pas valide."), 400
    if not 1900 <= date_obj.year <= 2200:
        return jsonify(error="Choisissez une date valide."), 400
    is_transfer = kind == "transfer" or (kind in ("income", "expense") and data.get("transfer_account_id") not in (None, ""))
    next_month = _flag(data.get("next_month"))
    if is_transfer:
        if not label or not (0 < amount < 100000000):
            return jsonify(error="Vérifiez le libellé et le montant du transfert (positif)."), 400
        with connect_db() as db:
            try:
                from_account, to_account = _resolve_transfer_accounts(db, data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            imputation_month = _imputation_month(date_value, _pivot_day(db), bool(next_month))
            # Une opération imputée au mois suivant (ou à un mois à venir) reste
            # « à valider » : l’utilisateur la confirme (✓) pour la compter dans les totaux.
            validated_value = _transaction_starts_pending(db, imputation_month, next_month)
            cursor = db.execute(
                "INSERT INTO transactions(date, kind, label, origin, member, amount, notes, account_id, transfer_account_id, validated, imputation_month, next_month) "
                "VALUES(?, 'transfer', ?, '', ?, ?, ?, ?, ?, ?, ?, ?)",
                (date_value, label, clean_text(data.get("member")), amount, clean_text(data.get("notes"), 500),
                 from_account, to_account, validated_value, imputation_month, next_month),
            )
            # Cohérence des comptes : le compte source est débité, le destinataire crédité.
            # Un transfert « à valider » n’a d’effet sur les soldes qu’à sa validation.
            if validated_value == 1:
                _apply_transfer_balances(db, from_account, to_account, amount, sign=1)
            saved = db.execute("SELECT * FROM transactions WHERE id=?", (cursor.lastrowid,)).fetchone()
            result = serialize_transaction(db, saved)
            _audit(db, "operations", "creation", "operation", saved["id"],
                   saved["label"], after=_audit_summary(saved, _TX_AUDIT_FIELDS))
        return jsonify(result), 201
    if kind not in ("income", "expense") or not label or not (-100000000 < amount < 100000000):
        return jsonify(error="Vérifiez le type, le libellé et le montant."), 400
    allocations = data.get("allocations") or []
    if not allocations:
        allocations = [{"category": "À classer", "amount": amount}]
    try:
        normalized = [{"category": clean_text(item.get("category")) or "À classer", "amount": round(float(item.get("amount")), 2)} for item in allocations]
    except (TypeError, ValueError, AttributeError):
        return jsonify(error="La ventilation contient un montant non valide."), 400
    if any(not (-100000000 < item["amount"] < 100000000) for item in normalized) or abs(sum(i["amount"] for i in normalized) - amount) > 0.011:
        return jsonify(error="La somme des catégories doit correspondre au montant de l’opération."), 400

    with connect_db() as db:
        try:
            account_id = _resolve_transaction_account(db, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        imputation_month = _imputation_month(date_value, _pivot_day(db), bool(next_month))
        # Une opération imputée au mois suivant (ou à un mois à venir) reste
        # « à valider » : l’utilisateur la confirme (✓) pour la compter dans les totaux.
        validated_value = _transaction_starts_pending(db, imputation_month, next_month)
        cursor = db.execute(
            "INSERT INTO transactions(date, kind, label, origin, member, amount, notes, account_id, validated, imputation_month, next_month) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (date_value, kind, label, clean_text(data.get("origin")), clean_text(data.get("member")), amount,
             clean_text(data.get("notes"), 500), account_id, validated_value, imputation_month, next_month),
        )
        db.executemany("INSERT INTO allocations(transaction_id, category, amount) VALUES(?, ?, ?)", [(cursor.lastrowid, item["category"], item["amount"]) for item in normalized])
        saved = db.execute("SELECT * FROM transactions WHERE id=?", (cursor.lastrowid,)).fetchone()
        result = serialize_transaction(db, saved)
        _audit(db, "operations", "creation", "operation", saved["id"],
               saved["label"],
               after={**_audit_summary(saved, _TX_AUDIT_FIELDS),
                      "allocations": normalized})
    return jsonify(result), 201


@app.put("/api/transactions/<int:transaction_id>/account")
def update_transaction_account(transaction_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        row = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
        if row is None:
            return jsonify(error="Opération introuvable."), 404
        if _pointage_status(row) == "rapprochee":
            return jsonify(error="Opération rapprochée : rouvrez d’abord le jalon de solde confirmé (Comptes → Rapprochement) pour changer son compte."), 409
        if row["kind"] == "transfer":
            return jsonify(error="Le compte d’un transfert ne peut pas être modifié directement."), 400
        if data.get("account_id") in (None, ""):
            return jsonify(error="Choisissez un compte du ménage."), 400
        try:
            account_id = _resolve_transaction_account(db, data, required=True)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        db.execute("UPDATE transactions SET account_id=? WHERE id=?", (account_id, transaction_id))
        saved = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
        result = serialize_transaction(db, saved)
        _audit(db, "operations", "modification", "operation", transaction_id,
               saved["label"],
               before={"account_id": row["account_id"]},
               after={"account_id": account_id})
    return jsonify(result)


@app.put("/api/transactions/<int:transaction_id>")
def update_transaction(transaction_id: int):
    """Modifie une opération existante (correction ou ajustement)."""
    data = request.get_json(silent=True) or {}
    kind = data.get("kind")
    label = clean_text(data.get("label"))
    date_value = clean_text(data.get("date"), 10)
    try:
        amount = round(float(data.get("amount")), 2)
        date_obj = datetime.strptime(date_value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return jsonify(error="La date ou le montant n’est pas valide."), 400
    if not 1900 <= date_obj.year <= 2200:
        return jsonify(error="Choisissez une date valide."), 400
    with connect_db() as db:
        existing = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
        if existing is None:
            return jsonify(error="Opération introuvable."), 404
        _before_tx = _audit_summary(existing, _TX_AUDIT_FIELDS)
        if _pointage_status(existing) == "rapprochee":
            return jsonify(error="Opération rapprochée : elle est incluse dans un jalon de solde confirmé. Rouvrez d’abord ce jalon (Comptes → Rapprochement) pour la modifier."), 409
        next_month = _flag(data.get("next_month")) if "next_month" in data else int(existing["next_month"] or 0)
        imputation_month = _imputation_month(date_value, _pivot_day(db), bool(next_month))
        is_transfer = kind == "transfer" or (kind in ("income", "expense") and data.get("transfer_account_id") not in (None, ""))
        if is_transfer:
            if not label or not (0 < amount < 100000000):
                return jsonify(error="Vérifiez le libellé et le montant du transfert (positif)."), 400
            try:
                from_account, to_account = _resolve_transfer_accounts(db, data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            # Annule l’effet de l’ancien transfert (comptes, montant ou sens éventuellement différents).
            if existing["kind"] == "transfer" and int(existing["validated"] or 0) == 1:
                _apply_transfer_balances(db, existing["account_id"], existing["transfer_account_id"],
                                         existing["amount"], sign=-1)
            db.execute(
                "UPDATE transactions SET date=?, kind='transfer', label=?, origin='', member=?, amount=?, notes=?, "
                "account_id=?, transfer_account_id=?, imputation_month=?, next_month=? WHERE id=?",
                (date_value, label, clean_text(data.get("member")), amount, clean_text(data.get("notes"), 500),
                 from_account, to_account, imputation_month, next_month, transaction_id),
            )
            db.execute("DELETE FROM allocations WHERE transaction_id=?", (transaction_id,))
            if int(existing["validated"] or 0) == 1:
                _apply_transfer_balances(db, from_account, to_account, amount, sign=1)
            saved = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
            result = serialize_transaction(db, saved)
        else:
            if kind not in ("income", "expense") or not label or not (-100000000 < amount < 100000000):
                return jsonify(error="Vérifiez le type, le libellé et le montant."), 400
            allocations = data.get("allocations") or []
            if not allocations:
                allocations = [{"category": "À classer", "amount": amount}]
            try:
                normalized = [
                    {"category": clean_text(item.get("category")) or "À classer", "amount": round(float(item.get("amount")), 2)}
                    for item in allocations
                ]
            except (TypeError, ValueError, AttributeError):
                return jsonify(error="La ventilation contient un montant non valide."), 400
            if any(not (-100000000 < item["amount"] < 100000000) for item in normalized) or abs(sum(i["amount"] for i in normalized) - amount) > 0.011:
                return jsonify(error="La somme des catégories doit correspondre au montant de l’opération."), 400
            try:
                account_id = _resolve_transaction_account(db, data)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            # Une opération qui était un transfert rend aux comptes leur solde d’avant.
            if existing["kind"] == "transfer" and int(existing["validated"] or 0) == 1:
                _apply_transfer_balances(db, existing["account_id"], existing["transfer_account_id"],
                                         existing["amount"], sign=-1)
            db.execute(
                "UPDATE transactions SET date=?, kind=?, label=?, origin=?, member=?, amount=?, notes=?, "
                "account_id=?, transfer_account_id=NULL, imputation_month=?, next_month=? WHERE id=?",
                (date_value, kind, label, clean_text(data.get("origin")), clean_text(data.get("member")), amount,
                 clean_text(data.get("notes"), 500), account_id, imputation_month, next_month, transaction_id),
            )
            db.execute("DELETE FROM allocations WHERE transaction_id=?", (transaction_id,))
            db.executemany(
                "INSERT INTO allocations(transaction_id, category, amount) VALUES(?, ?, ?)",
                [(transaction_id, item["category"], item["amount"]) for item in normalized],
            )
            saved = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
            result = serialize_transaction(db, saved)
        _audit(db, "operations", "modification", "operation", transaction_id,
               saved["label"], before=_before_tx,
               after=_audit_summary(saved, _TX_AUDIT_FIELDS))
    return jsonify(result)


@app.post("/api/transactions/<int:transaction_id>/validate")
def validate_transaction(transaction_id: int):
    """Valide une opération récurrente en attente : elle est dès lors comptée dans les totaux."""
    with connect_db() as db:
        row = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
        if row is None:
            return jsonify(error="Opération introuvable."), 404
        was_pending = int(row["validated"] or 0) == 0
        db.execute("UPDATE transactions SET validated=1 WHERE id=?", (transaction_id,))
        # Un transfert validé seulement maintenant produit son effet sur les comptes à ce moment.
        if was_pending and row["kind"] == "transfer":
            _apply_transfer_balances(db, row["account_id"], row["transfer_account_id"], row["amount"], sign=1)
        saved = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
        result = serialize_transaction(db, saved)
        if was_pending:
            _audit(db, "operations", "validation", "operation", transaction_id,
                   saved["label"], before={"validated": 0},
                   after={"validated": 1})
    return jsonify(result)


@app.delete("/api/transactions/<int:transaction_id>")
def delete_transaction(transaction_id: int):
    with connect_db() as db:
        row = db.execute(
            "SELECT * FROM transactions WHERE id=?",
            (transaction_id,),
        ).fetchone()
        if row is not None and _pointage_status(row) == "rapprochee":
            return jsonify(error="Opération rapprochée : elle est incluse dans un jalon de solde confirmé. Rouvrez d’abord ce jalon (Comptes → Rapprochement) pour la supprimer."), 409
        if row is not None and row["kind"] == "transfer" and int(row["validated"] or 0) == 1:
            # Supprimer un transfert rend le montant au compte source et le retire au destinataire.
            _apply_transfer_balances(db, row["account_id"], row["transfer_account_id"], row["amount"], sign=-1)
        cursor = db.execute("DELETE FROM transactions WHERE id=?", (transaction_id,))
        if cursor.rowcount and row is not None:
            _audit(db, "operations", "suppression", "operation", transaction_id,
                   row["label"],
                   before=_audit_summary(row, _TX_AUDIT_FIELDS))
    if not cursor.rowcount:
        return jsonify(error="Opération introuvable."), 404
    return jsonify(ok=True)


@app.post("/api/transactions/<int:transaction_id>/to-recurring")
def transaction_to_recurring(transaction_id: int):
    """Transforme une opération enregistrée en récurrence mensuelle automatique.

    La récurrence reprend exactement les champs de l’opération d’origine (type, libellé,
    montant, jour du mois, origine, membre, compte, ventilation et note) et sera générée
    automatiquement le mois suivant. Avant de créer, l’application vérifie qu’une récurrence
    identique ou proche n’existe pas déjà : si oui, elle répond 409 et demande une
    confirmation explicite (`force`) pour créer quand même.
    """
    data = request.get_json(silent=True) or {}
    force = data.get("force") in (True, 1, "1", "true", "on")
    with connect_db() as db:
        row = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
        if row is None:
            return jsonify(error="Opération introuvable."), 404
        if row["kind"] not in ("income", "expense"):
            return jsonify(error="Un transfert interne ne peut pas devenir une récurrence."), 400
        amount = round(float(row["amount"] or 0), 2)
        allocations = [
            {"category": clean_text(item["category"]) or "À classer", "amount": round(float(item["amount"] or 0), 2)}
            for item in db.execute(
                "SELECT category, amount FROM allocations WHERE transaction_id=? ORDER BY id", (transaction_id,)
            ).fetchall()
        ]
        if not allocations:
            allocations = [{"category": "À classer", "amount": amount}]
        main_allocation = max(allocations, key=lambda item: abs(item["amount"]))
        template_category = main_allocation["category"]
        try:
            day = int(str(row["date"] or "")[8:10])
        except (TypeError, ValueError):
            day = 1
        day = min(31, max(1, day))
        notes = clean_text(row["notes"], 500)
        accounts = _savings_account_map(db)
        account_id = row["account_id"] if row["account_id"] is not None else _default_transaction_account_id(db)

        # 1. Récurrence déjà créée depuis cette opération.
        linked = db.execute(
            "SELECT * FROM recurring WHERE source_transaction_id=? AND active=1 ORDER BY id LIMIT 1",
            (transaction_id,),
        ).fetchone()
        if linked is not None and not force:
            return jsonify({
                "error": "Cette opération a déjà été convertie en récurrence.",
                "requires_confirmation": True,
                "conflicts": [{
                    "id": linked["id"], "label": linked["label"], "amount": round(float(linked["amount"] or 0), 2),
                    "day": int(linked["day"] or 1), "category": linked["category"], "origin": linked["origin"],
                    "auto": int(linked["auto"] or 0), "reason": "already_linked",
                }],
            }), 409

        # 2. Récurrence identique ou proche encore active (même type).
        label_key = _normalise_text(row["label"])
        origin_key = _normalise_text(row["origin"])
        conflicts: list[dict] = []
        for template in db.execute("SELECT * FROM recurring WHERE active=1 ORDER BY id").fetchall():
            if linked is not None and template["id"] == linked["id"]:
                continue
            if template["kind"] != row["kind"]:
                continue
            template_amount = round(float(template["amount"] or 0), 2)
            template_day = int(template["day"] or 1)
            same_amount = abs(template_amount - amount) < 0.005
            same_label = bool(label_key) and _normalise_text(template["label"]) == label_key
            same_origin = bool(origin_key) and _normalise_text(template["origin"]) == origin_key
            if same_label and same_amount:
                reason = "identical"
            elif same_label or same_origin or (same_amount and template_day == day):
                reason = "close"
            else:
                continue
            conflicts.append({
                "id": template["id"], "label": template["label"], "amount": template_amount,
                "day": template_day, "category": template["category"], "origin": template["origin"],
                "auto": int(template["auto"] or 0), "reason": reason,
            })
        if conflicts and not force:
            return jsonify({
                "error": "Une récurrence identique ou proche existe déjà. Vérifiez-la avant de créer un doublon.",
                "requires_confirmation": True,
                "conflicts": conflicts,
            }), 409

        # 3. Création : récurrence mensuelle automatique reprenant l’opération à l’identique.
        cursor = db.execute(
            "INSERT INTO recurring(kind,label,category,origin,member,amount,cadence,day,auto,account_id,notes,allocations_json,source_transaction_id) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                row["kind"], row["label"], template_category, row["origin"], row["member"], amount, "monthly", day, 1,
                account_id, notes, json.dumps(allocations, ensure_ascii=False), transaction_id,
            ),
        )
        recurring_id = cursor.lastrowid
        # L’opération d’origine devient la première occurrence de cette récurrence : elle n’est
        # pas dupliquée pour son propre mois (elle est reconnue par son lien vers le modèle).
        if row["recurring_id"] is None:
            db.execute("UPDATE transactions SET recurring_id=? WHERE id=?", (recurring_id, transaction_id))
        saved = db.execute("SELECT * FROM recurring WHERE id=?", (recurring_id,)).fetchone()
        payload = _serialize_recurring(saved, accounts)
        # Prochaine occurrence : le mois suivant l’opération (ou le mois en cours s’il est postérieur).
        now_year, now_month = _current_period(db)
        current_key = f"{now_year}-{now_month:02d}"
        source_month = str(row["date"] or "")[:7]
        if source_month and source_month < current_key:
            target_year, target_month = now_year, now_month
        else:
            total = now_year * 12 + (now_month - 1) + 1
            target_year, target_month = total // 12, total % 12 + 1
        payload["next_occurrence"] = _due_date_for_period(f"{target_year}-{target_month:02d}", day)
    return jsonify(payload), 201


def _recurring_field(row, key: str, default: str = "") -> str:
    """Champ d’une ligne `recurring` (tolère une colonne absente sur un ancien dict)."""
    try:
        value = row[key]
    except (KeyError, IndexError):
        return default
    return value if value is not None else default


RECURRING_CADENCES = ("monthly", "once")


def _recurring_cadence(row) -> str:
    """Cadence d’un modèle récurrent : « monthly » (répété) ou « once » (date unique)."""
    raw = str(_recurring_field(row, "cadence", "monthly") or "monthly").strip().lower()
    return "once" if raw == "once" else "monthly"


def _recurring_once_date(row) -> date | None:
    """Date unique d’un modèle récurrent ponctuel, ou None si absente/invalide."""
    raw = str(_recurring_field(row, "once_date", "") or "").strip()[:10]
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def _recurring_occurrence_date(template, year: int, month: int) -> date | None:
    """Date d’occurrence du modèle pour le mois demandé.

    Un modèle mensuel produit une occurrence chaque mois (jour ramené au dernier
    jour du mois). Un modèle ponctuel ne produit une occurrence que pour le mois
    de sa date unique, à cette date exacte ; il n’en produit aucune les autres mois.
    """
    if _recurring_cadence(template) == "once":
        once = _recurring_once_date(template)
        if once is None or (once.year, once.month) != (year, month):
            return None
        return once
    raw_day = _recurring_field(template, "day", 1)
    try:
        day = int(raw_day or 1)
    except (TypeError, ValueError):
        day = 1
    day = min(max(day, 1), calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _recurring_cadence_payload(data: dict, default_cadence: str = "monthly") -> tuple[str, str]:
    """Lit et valide la cadence d’un modèle récurrent.

    Retourne (cadence, once_date). Pour « monthly », once_date est vide ; pour
    « once », once_date est la date unique au format AAAA-MM-JJ.
    """
    raw = clean_text(data.get("cadence"), 20).lower() or default_cadence
    if raw not in RECURRING_CADENCES:
        raise ValueError("Choisissez une récurrence mensuelle ou ponctuelle.")
    if raw == "monthly":
        return "monthly", ""
    raw_date = clean_text(data.get("once_date") or data.get("date"), 10)
    try:
        parsed = datetime.strptime(raw_date, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Indiquez la date unique de la récurrence (jj/mm/aaaa).")
    if not 1900 <= parsed.year <= 2200:
        raise ValueError("Choisissez une date unique valide.")
    return "once", parsed.isoformat()


def _recurring_allocations(row) -> list[dict]:
    """Ventilation exacte d’un modèle récurrent (plusieurs postes), vide si ventilation unique."""
    raw = str(_recurring_field(row, "allocations_json", "") or "")
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    result: list[dict] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        try:
            value = round(float(item.get("amount")), 2)
        except (TypeError, ValueError):
            continue
        result.append({"category": clean_text(item.get("category")) or "À classer", "amount": value})
    return result


def _recurring_template_allocations(template, amount: float) -> list[dict]:
    """Postes à créer pour une occurrence : ventilation d’origine si elle existe, sinon la catégorie."""
    stored = _recurring_allocations(template)
    if stored:
        return stored
    return [{"category": template["category"], "amount": round(float(amount), 2)}]


def _same_allocations(rows, expected: list[dict]) -> bool:
    if len(rows) != len(expected):
        return False
    for row, item in zip(rows, expected):
        if clean_text(row["category"]) != clean_text(item["category"]):
            return False
        if abs(float(row["amount"] or 0) - float(item["amount"] or 0)) >= 0.005:
            return False
    return True


def _serialize_recurring(row, accounts: dict[int, dict] | None = None) -> dict:
    item = dict(row)
    item["account_name"] = ((accounts or {}).get(item.get("account_id")) or {}).get("name", "")
    item["notes"] = item.get("notes") or ""
    item["allocations"] = _recurring_allocations(row)
    item["source_transaction_id"] = item.get("source_transaction_id")
    item["auto"] = int(item.get("auto") or 0)
    item["active"] = int(item.get("active") or 0)
    item["cadence"] = _recurring_cadence(row)
    item["once_date"] = str(_recurring_field(row, "once_date", "") or "")
    return item


@app.get("/api/recurring")
def list_recurring():
    with connect_db() as db:
        rows = db.execute("SELECT * FROM recurring ORDER BY active DESC, kind, label").fetchall()
        accounts = _savings_account_map(db)
    return jsonify([_serialize_recurring(row, accounts) for row in rows])


@app.post("/api/recurring")
def create_recurring():
    data = request.get_json(silent=True) or {}
    try:
        amount = round(float(data.get("amount")), 2)
    except (TypeError, ValueError):
        return jsonify(error="Montant ou jour invalide."), 400
    try:
        cadence, once_date = _recurring_cadence_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    if cadence == "once":
        day = datetime.strptime(once_date, "%Y-%m-%d").date().day
    else:
        try:
            day = int(data.get("day", 1))
        except (TypeError, ValueError):
            return jsonify(error="Montant ou jour invalide."), 400
    if data.get("kind") not in ("income", "expense") or not clean_text(data.get("label")) or not 1 <= day <= 31 or amount < 0:
        return jsonify(error="Complétez le type, le nom, le montant positif et le jour du mois."), 400
    with connect_db() as db:
        try:
            account_id = _resolve_recurring_account(db, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        cursor = db.execute(
            "INSERT INTO recurring(kind,label,category,origin,member,amount,cadence,day,auto,account_id,notes,once_date) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                data["kind"], clean_text(data["label"]), clean_text(data.get("category")) or "À classer",
                clean_text(data.get("origin")), clean_text(data.get("member")), amount, cadence, day,
                _flag(data.get("auto")), account_id, clean_text(data.get("notes"), 500), once_date,
            ),
        )
        row = db.execute("SELECT * FROM recurring WHERE id=?", (cursor.lastrowid,)).fetchone()
        payload = _serialize_recurring(row, _savings_account_map(db))
    return jsonify(payload), 201


@app.put("/api/recurring/<int:recurring_id>")
def update_recurring(recurring_id: int):
    data = request.get_json(silent=True) or {}
    try:
        amount = round(float(data.get("amount")), 2)
    except (TypeError, ValueError):
        return jsonify(error="Montant ou jour invalide."), 400
    with connect_db() as db:
        existing = db.execute("SELECT * FROM recurring WHERE id=?", (recurring_id,)).fetchone()
        if existing is None:
            return jsonify(error="Récurrence introuvable."), 404
        current_cadence = _recurring_cadence(existing)
        if "cadence" in data or "once_date" in data or "date" in data:
            try:
                cadence, once_date = _recurring_cadence_payload(data, current_cadence)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
        else:
            cadence = current_cadence
            once_date = str(_recurring_field(existing, "once_date", "") or "")
        if cadence == "once":
            day = datetime.strptime(once_date, "%Y-%m-%d").date().day
        else:
            try:
                day = int(data.get("day", 1))
            except (TypeError, ValueError):
                return jsonify(error="Montant ou jour invalide."), 400
        if data.get("kind") not in ("income", "expense") or not clean_text(data.get("label")) or not 1 <= day <= 31 or amount < 0:
            return jsonify(error="Complétez le type, le nom, le montant positif et le jour du mois."), 400
        try:
            account_id = _resolve_recurring_account(db, data) if "account_id" in data else existing["account_id"]
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        category = clean_text(data.get("category")) or "À classer"
        # La ventilation détaillée d’origine est conservée tant que la catégorie principale
        # ne change pas ; éditer le modèle avec une autre catégorie reprend la main sur un poste unique.
        allocations_json = _recurring_field(existing, "allocations_json", "") if category == existing["category"] else ""
        cursor = db.execute(
            "UPDATE recurring SET kind=?,label=?,category=?,origin=?,member=?,amount=?,cadence=?,day=?,once_date=?,auto=?,account_id=?,notes=?,allocations_json=? WHERE id=?",
            (data["kind"], clean_text(data["label"]), category, clean_text(data.get("origin")), clean_text(data.get("member")), amount, cadence, day, once_date, _flag(data.get("auto")), account_id, clean_text(data.get("notes"), 500), allocations_json, recurring_id),
        )
        if not cursor.rowcount:
            return jsonify(error="Récurrence introuvable."), 404
        row = db.execute("SELECT * FROM recurring WHERE id=?", (recurring_id,)).fetchone()
        payload = _serialize_recurring(row, _savings_account_map(db))
    return jsonify(payload)


@app.delete("/api/recurring/<int:recurring_id>")
def delete_recurring(recurring_id: int):
    with connect_db() as db:
        cursor = db.execute("DELETE FROM recurring WHERE id=?", (recurring_id,))
    if not cursor.rowcount:
        return jsonify(error="Récurrence introuvable."), 404
    return jsonify(ok=True)


@app.post("/api/recurring/generate")
def generate_recurring():
    data = request.get_json(silent=True) or {}
    period = clean_text(data.get("period") or "month", 20)
    try:
        year = int(data["year"])
        if not 1900 <= year <= 2200:
            raise ValueError
        if period == "year":
            months = list(range(1, 13))
        elif period == "quarter":
            quarter_raw = data.get("quarter")
            if quarter_raw in (None, ""):
                quarter = ((int(data.get("month", 1)) - 1) // 3) + 1
            else:
                quarter = int(quarter_raw)
            if not 1 <= quarter <= 4:
                raise ValueError
            months = list(range((quarter - 1) * 3 + 1, quarter * 3 + 1))
        else:
            period = "month"
            raw_months = data.get("months")
            if raw_months is None:
                raw_months = [data.get("month")]
            months = sorted({int(value) for value in raw_months})
            if not months or any(month < 1 or month > 12 for month in months):
                raise ValueError
    except (KeyError, TypeError, ValueError):
        return jsonify(error="Choisissez une période valide (mois, trimestre ou année)."), 400

    with connect_db() as db:
        current = _current_period(db)
    allowed_months = [month for month in months if not is_future_period(year, month, current)]
    if not allowed_months:
        return jsonify(error="Les mois à venir ne sont pas accessibles. Générez le mois en cours ou des mois passés."), 400
    clamped_future = len(allowed_months) != len(months)
    months = allowed_months

    force = data.get("force") in (True, 1, "1", "true", "on")
    with connect_db() as db:
        templates = db.execute("SELECT * FROM recurring WHERE active=1").fetchall()
        conflicts = []
        existing_by_key: dict[tuple[int, int], sqlite3.Row] = {}
        for template in templates:
            for month in months:
                # Un modèle ponctuel n’a d’occurrence que pour le mois de sa date unique.
                if _recurring_occurrence_date(template, year, month) is None:
                    continue
                key = f"recurring:{template['id']}:{year}-{month:02d}"
                existing = db.execute(
                    "SELECT * FROM transactions WHERE source_key = ? OR (recurring_id = ? AND substr(date, 1, 7) = ?) "
                    "ORDER BY CASE WHEN source_key = ? THEN 0 ELSE 1 END LIMIT 1",
                    (key, template["id"], f"{year}-{month:02d}", key),
                ).fetchone()
                if existing:
                    existing_by_key[(template["id"], month)] = existing
                    template_amount = round(float(template["amount"]), 2)
                    existing_amount = round(float(existing["amount"] or 0), 2)
                    conflicts.append({
                        "recurring_id": template["id"],
                        "label": template["label"],
                        "month": month,
                        "existing_amount": existing_amount,
                        "template_amount": template_amount,
                        "reason": "amount_diff" if abs(existing_amount - template_amount) >= 0.005 else "already_exists",
                    })
        if conflicts and not force:
            return jsonify({
                "error": "Des récurrences existent déjà pour la période sélectionnée. Confirmez pour les mettre à jour.",
                "requires_confirmation": True,
                "conflicts": conflicts,
                "months": months,
                "clamped_future": clamped_future,
            }), 409

        created = updated = skipped = 0
        default_account_id = _default_transaction_account_id(db)
        pivot_day = _pivot_day(db)
        for template in templates:
            for month in months:
                occurrence_date = _recurring_occurrence_date(template, year, month)
                if occurrence_date is None:
                    continue
                occurrence = occurrence_date.isoformat()
                imputation_month = _imputation_month(occurrence, pivot_day)
                key = f"recurring:{template['id']}:{year}-{month:02d}"
                existing = existing_by_key.get((template["id"], month))
                amount = round(float(template["amount"]), 2)
                account_id = template["account_id"] if template["account_id"] is not None else default_account_id
                template_allocations = _recurring_template_allocations(template, amount)
                template_notes = clean_text(_recurring_field(template, "notes", ""), 500)
                if existing:
                    allocations = db.execute(
                        "SELECT category, amount FROM allocations WHERE transaction_id=? ORDER BY id", (existing["id"],)
                    ).fetchall()
                    same = (
                        existing["date"] == occurrence
                        and existing["kind"] == template["kind"]
                        and existing["label"] == template["label"]
                        and existing["origin"] == template["origin"]
                        and existing["member"] == template["member"]
                        and abs(float(existing["amount"]) - amount) < 0.005
                        and clean_text(existing["notes"] or "", 500) == template_notes
                        and (existing["account_id"] or 0) == (account_id or 0)
                        and _same_allocations(allocations, template_allocations)
                    )
                    if same:
                        skipped += 1
                        continue
                    db.execute(
                        "UPDATE transactions SET date=?, kind=?, label=?, origin=?, member=?, amount=?, notes=?, account_id=?, recurring_id=?, imputation_month=? WHERE id=?",
                        (occurrence, template["kind"], template["label"], template["origin"], template["member"], amount, template_notes, account_id, template["id"], imputation_month, existing["id"]),
                    )
                    db.execute("DELETE FROM allocations WHERE transaction_id=?", (existing["id"],))
                    db.executemany(
                        "INSERT INTO allocations(transaction_id, category, amount) VALUES(?, ?, ?)",
                        [(existing["id"], item["category"], item["amount"]) for item in template_allocations],
                    )
                    updated += 1
                else:
                    cursor = db.execute(
                        "INSERT INTO transactions(date,kind,label,origin,member,amount,notes,recurring_id,source_key,account_id,imputation_month) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (occurrence, template["kind"], template["label"], template["origin"], template["member"], amount, template_notes, template["id"], key, account_id, imputation_month),
                    )
                    db.executemany(
                        "INSERT INTO allocations(transaction_id, category, amount) VALUES(?, ?, ?)",
                        [(cursor.lastrowid, item["category"], item["amount"]) for item in template_allocations],
                    )
                    created += 1
    return jsonify(created=created, updated=updated, skipped=skipped, months=months, clamped_future=clamped_future)


def _manual_match(manual_rows: list[sqlite3.Row], template: sqlite3.Row) -> sqlite3.Row | None:
    """Cherche une opération manuelle équivalente à un modèle récurrent."""
    label = _normalise_text(template["label"])
    origin = _normalise_text(template["origin"])
    for row in manual_rows:
        if row["kind"] != template["kind"]:
            continue
        if _normalise_text(row["label"]) == label:
            return row
        if origin and _normalise_text(row["origin"]) == origin:
            return row
    return None


def run_auto_recurring(db: sqlite3.Connection, year: int, month: int) -> dict:
    """Crée les occurrences du mois pour les modèles marqués « Auto ».

    Ne crée jamais en double : ignore un modèle qui a déjà une occurrence
    générée pour ce mois, et ignore un modèle pour lequel une opération
    manuelle équivalente (même type et même libellé, ou même origine) a déjà
    été introduite par l'utilisateur.
    """
    templates = db.execute("SELECT * FROM recurring WHERE active=1 AND auto=1 ORDER BY id").fetchall()
    month_key = f"{year}-{month:02d}"
    # Mois encore vide : les occurrences générées restent « à valider » et ne sont
    # comptées dans les totaux qu’après confirmation dans le tableau des opérations.
    pending = db.execute(
        "SELECT 1 FROM transactions WHERE substr(date, 1, 7)=? LIMIT 1", (month_key,)
    ).fetchone() is None
    manual_rows = db.execute(
        "SELECT * FROM transactions WHERE substr(date, 1, 7)=? AND recurring_id IS NULL ORDER BY id",
        (month_key,),
    ).fetchall()
    created = skipped_existing = skipped_manual = 0
    pending_created = 0
    details: list[dict] = []
    pivot_day = _pivot_day(db)
    for template in templates:
        # Un modèle ponctuel ne se génère que pour le mois de sa date unique.
        occurrence_date = _recurring_occurrence_date(template, year, month)
        if occurrence_date is None:
            continue
        key = f"recurring:{template['id']}:{month_key}"
        existing = db.execute(
            "SELECT id FROM transactions WHERE source_key=? OR (recurring_id=? AND substr(date, 1, 7)=?) LIMIT 1",
            (key, template["id"], month_key),
        ).fetchone()
        if existing:
            skipped_existing += 1
            details.append({"label": template["label"], "kind": template["kind"], "reason": "existing"})
            continue
        manual = _manual_match(manual_rows, template)
        if manual is not None:
            skipped_manual += 1
            details.append({
                "label": template["label"], "kind": template["kind"], "reason": "manual",
                "manual_label": manual["label"], "manual_id": manual["id"],
            })
            continue
        occurrence = occurrence_date.isoformat()
        amount = round(float(template["amount"]), 2)
        account_id = template["account_id"] if template["account_id"] is not None else _default_transaction_account_id(db)
        template_allocations = _recurring_template_allocations(template, amount)
        template_notes = clean_text(_recurring_field(template, "notes", ""), 500)
        validated_value = 0 if pending else 1
        cursor = db.execute(
            "INSERT INTO transactions(date,kind,label,origin,member,amount,notes,recurring_id,source_key,account_id,validated,imputation_month) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (occurrence, template["kind"], template["label"], template["origin"], template["member"], amount, template_notes, template["id"], key, account_id, validated_value, _imputation_month(occurrence, pivot_day)),
        )
        db.executemany(
            "INSERT INTO allocations(transaction_id, category, amount) VALUES(?, ?, ?)",
            [(cursor.lastrowid, item["category"], item["amount"]) for item in template_allocations],
        )
        created += 1
        if validated_value == 0:
            pending_created += 1
        details.append({"label": template["label"], "kind": template["kind"], "reason": "created", "pending": validated_value == 0})
    return {
        "year": year,
        "month": month,
        "created": created,
        "pending_created": pending_created,
        "skipped_existing": skipped_existing,
        "skipped_manual": skipped_manual,
        "details": details,
        "auto_templates": len(templates),
    }


@app.post("/api/recurring/auto-run")
def recurring_auto_run():
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        year_now, month_now = _current_period(db)
    try:
        year = int(data.get("year") or year_now)
        month = int(data.get("month") or month_now)
    except (TypeError, ValueError):
        return jsonify(error="Choisissez un mois valide."), 400
    if not 1900 <= year <= 2200 or not 1 <= month <= 12:
        return jsonify(error="Choisissez un mois valide."), 400
    if is_future_period(year, month, (year_now, month_now)):
        return jsonify(error="Les mois à venir ne sont pas accessibles."), 400
    with connect_db() as db:
        result = run_auto_recurring(db, year, month)
    result["current_period"] = {"year": year_now, "month": month_now}
    return jsonify(result)


@app.post("/api/recurring/prepare-next-month")
def prepare_next_month():
    """Prépare le mois suivant : crée ses occurrences récurrentes « Auto », non validées.

    Le mois préparé devient consultable dans le journal des opérations ; chaque
    occurrence y attend sa validation pour être comptée dans les totaux.
    """
    with connect_db() as db:
        year_now, month_now = _current_period(db)
        year, month = next_period(year_now, month_now)
        month_key = f"{year}-{month:02d}"
        templates = db.execute("SELECT * FROM recurring WHERE active=1 AND auto=1 ORDER BY id").fetchall()
        default_account_id = _default_transaction_account_id(db)
        created = skipped = 0
        created_labels: list[str] = []
        skipped_labels: list[str] = []
        pivot_day = _pivot_day(db)
        for template in templates:
            occurrence_date = _recurring_occurrence_date(template, year, month)
            if occurrence_date is None:
                continue
            key = f"recurring:{template['id']}:{month_key}"
            existing = db.execute(
                "SELECT id FROM transactions WHERE source_key=? OR (recurring_id=? AND substr(date, 1, 7)=?) LIMIT 1",
                (key, template["id"], month_key),
            ).fetchone()
            if existing:
                skipped += 1
                skipped_labels.append(template["label"])
                continue
            occurrence = occurrence_date.isoformat()
            amount = round(float(template["amount"]), 2)
            account_id = template["account_id"] if template["account_id"] is not None else default_account_id
            template_allocations = _recurring_template_allocations(template, amount)
            template_notes = clean_text(_recurring_field(template, "notes", ""), 500)
            cursor = db.execute(
                "INSERT INTO transactions(date,kind,label,origin,member,amount,notes,recurring_id,source_key,account_id,validated,imputation_month) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,0,?)",
                (occurrence, template["kind"], template["label"], template["origin"], template["member"], amount, template_notes, template["id"], key, account_id, _imputation_month(occurrence, pivot_day)),
            )
            db.executemany(
                "INSERT INTO allocations(transaction_id, category, amount) VALUES(?, ?, ?)",
                [(cursor.lastrowid, item["category"], item["amount"]) for item in template_allocations],
            )
            created += 1
            created_labels.append(template["label"])
        if templates:
            db.execute(
                "INSERT INTO app_settings(key, value, updated_at) VALUES('prepared_period', ?, CURRENT_TIMESTAMP) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
                (month_key,),
            )
    return jsonify(
        year=year, month=month, period=month_key, created=created, skipped=skipped,
        labels=created_labels, skipped_labels=skipped_labels, auto_templates=len(templates),
    )


# Colonnes de la situation sociale d’un membre (ordre utilisé par les INSERT et UPDATE).
MEMBER_SOCIAL_COLUMNS = (
    "social_status", "social_since", "employer", "sector", "job_title", "work_regime",
    "salary_gross", "salary_net", "prime_13th", "prime_holiday", "prime_annual",
    "meal_voucher_value", "meal_voucher_days", "meal_voucher_share",
    "study_level", "study_field", "school", "study_end", "social_goal", "social_note",
    "email", "phone", "city", "address", "cv_profile", "cv_skills",
    "pension_legal_age", "pension_first_date", "pension_legal_date", "pension_regime",
    "pension_monthly_amount", "pension_complements_monthly",
    "pension_complements_note", "pension_updated_at",
)


def _social_amount(value, label: str, maximum: float = 10_000_000.0) -> float:
    """Montant social (salaire, prime, valeur d’un chèque repas) : positif ou nul."""
    if value in (None, ""):
        return 0.0
    try:
        number = round(float(value), 2)
    except (TypeError, ValueError):
        raise ValueError(f"Le montant « {label} » n’est pas valide.")
    if number < 0 or number > maximum:
        raise ValueError(f"Le montant « {label} » doit être compris entre 0 et {_money_fr(maximum)}.")
    return number


def _social_percent(value, label: str, maximum: float) -> float:
    """Pourcentage social (13e mois, pécule de vacances, part patronale des chèques repas)."""
    if value in (None, ""):
        return 0.0
    try:
        number = round(float(value), 2)
    except (TypeError, ValueError):
        raise ValueError(f"Le pourcentage « {label} » n’est pas valide.")
    if number < 0 or number > maximum:
        raise ValueError(f"Le pourcentage « {label} » doit être compris entre 0 et {maximum:g} %.")
    return number


def _social_date(value, label: str) -> str:
    text = clean_text(value, 10)
    if not text:
        return ""
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"La date « {label} » n’est pas valide.")
    return text


def _member_photo(value, label: str = "photo") -> str:
    """Portrait encodé en data URL (image) : format reconnu et taille bornée."""
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) > MEMBER_PHOTO_MAX_CHARS:
        raise ValueError(f"La {label} est trop volumineuse : choisissez une image plus petite (moins de 600 Ko).")
    if not MEMBER_PHOTO_PATTERN.match(text):
        raise ValueError(f"Le format de la {label} n’est pas reconnu : utilisez une image PNG, JPEG, WebP ou GIF.")
    return text


def member_payload(data: dict) -> dict:
    name = clean_text(data.get("name"), 80)
    if not name:
        raise ValueError("Indiquez un prénom ou un nom.")
    relationship = clean_text(data.get("relationship"), 40)
    if relationship and relationship not in RELATIONSHIPS:
        raise ValueError("Choisissez une place dans la famille valide.")
    marital_status = clean_text(data.get("marital_status"), 40)
    if marital_status and marital_status not in MARITAL_STATUSES:
        raise ValueError("Choisissez une situation familiale valide.")
    birth_date = clean_text(data.get("birth_date"), 10)
    if birth_date:
        try:
            datetime.strptime(birth_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError("La date de naissance n’est pas valide.")
    dependent = 1 if data.get("dependent") in (True, 1, "1", "true", "on") else 0
    # Situation sociale : statut, activité et rémunérations.
    social_status = clean_text(data.get("social_status"), 40)
    if social_status and social_status not in SOCIAL_STATUSES:
        raise ValueError("Choisissez un statut social valide.")
    social_since = _social_date(data.get("social_since"), "depuis le")
    employer = clean_text(data.get("employer"), 160)
    sector = clean_text(data.get("sector"), 60)
    if sector and sector not in SOCIAL_SECTORS:
        raise ValueError("Choisissez un secteur d’activité valide.")
    job_title = clean_text(data.get("job_title"), 120)
    work_regime = clean_text(data.get("work_regime"), 40)
    if work_regime and work_regime not in SOCIAL_WORK_REGIMES:
        raise ValueError("Choisissez un régime de travail valide (temps plein, temps partiel ou autre).")
    salary_gross = _social_amount(data.get("salary_gross"), "salaire brut mensuel")
    salary_net = _social_amount(data.get("salary_net"), "salaire net mensuel")
    if salary_gross > 0 and salary_net > salary_gross + 0.005:
        raise ValueError("Le salaire net ne peut pas dépasser le salaire brut.")
    prime_13th = _social_percent(data.get("prime_13th"), "13e mois", 500)
    prime_holiday = _social_percent(data.get("prime_holiday"), "pécule de vacances", 500)
    prime_annual = _social_amount(data.get("prime_annual"), "autres primes annuelles")
    meal_voucher_value = _social_amount(data.get("meal_voucher_value"), "chèque repas", 100)
    meal_voucher_days = 0
    raw_days = data.get("meal_voucher_days")
    if raw_days not in (None, ""):
        try:
            meal_voucher_days = int(raw_days)
        except (TypeError, ValueError):
            raise ValueError("Le nombre de jours de chèques repas par mois n’est pas valide.")
        if meal_voucher_days < 0 or meal_voucher_days > 31:
            raise ValueError("Le nombre de jours de chèques repas par mois doit être compris entre 0 et 31.")
    meal_voucher_share = _social_percent(data.get("meal_voucher_share"), "part patronale des chèques repas", 100)
    study_level = clean_text(data.get("study_level"), 60)
    if study_level and study_level not in SOCIAL_STUDY_LEVELS:
        raise ValueError("Choisissez un niveau d’études valide.")
    study_field = clean_text(data.get("study_field"), 120)
    school = clean_text(data.get("school"), 160)
    study_end = _social_date(data.get("study_end"), "fin d’études prévue")
    social_goal = clean_text(data.get("social_goal"), 500)
    social_note = clean_text(data.get("social_note"), 500)
    # Contact du membre et contenu du CV.
    email = clean_text(data.get("email"), 120)
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise ValueError("L’adresse e-mail n’est pas valide.")
    phone = clean_text(data.get("phone"), 40)
    city = clean_text(data.get("city"), 80)
    address = clean_text(data.get("address"), 240)
    cv_profile = clean_text(data.get("cv_profile"), 800)
    cv_skills = clean_text(data.get("cv_skills"), 800)
    # Volet Pension léger : âge légal, dates, montant estimé, compléments.
    pension_regime = clean_text(data.get("pension_regime"), 30)
    if pension_regime and pension_regime not in PENSION_REGIMES:
        raise ValueError("Choisissez un régime de pension valide.")
    pension_first_date = _social_date(data.get("pension_first_date"), "première date de pension")
    pension_legal_date = _social_date(data.get("pension_legal_date"), "date de pension à l’âge légal")
    if pension_first_date and pension_legal_date and pension_legal_date < pension_first_date:
        raise ValueError("L’âge légal ne peut pas précéder la première date de pension possible.")
    try:
        pension_legal_age = round(float(data.get("pension_legal_age") or 0), 1)
    except (TypeError, ValueError):
        raise ValueError("L’âge légal de la pension n’est pas valide.")
    if pension_legal_age and not 50 <= pension_legal_age <= 80:
        raise ValueError("L’âge légal de la pension doit être entre 50 et 80 ans.")
    pension_monthly_amount = _social_amount(
        data.get("pension_monthly_amount"), "pension mensuelle estimée", 100_000)
    pension_complements_monthly = _social_amount(
        data.get("pension_complements_monthly"), "compléments de pension mensuels", 100_000)
    pension_complements_note = clean_text(data.get("pension_complements_note"), 500)
    pension_updated_at = _social_date(data.get("pension_updated_at"), "mise à jour pension")
    # Portrait du membre (photo ou rendu dessin animé) : facultatif.
    photo = _member_photo(data.get("photo"))
    photo_style = clean_text(data.get("photo_style"), 20) or "normal"
    if photo_style not in MEMBER_PHOTO_STYLES:
        raise ValueError("Choisissez un style de portrait valide (photo ou dessin animé).")
    return {
        "name": name, "relationship": relationship, "dependent": dependent,
        "marital_status": marital_status, "birth_date": birth_date,
        "social_status": social_status, "social_since": social_since, "employer": employer,
        "sector": sector, "job_title": job_title, "work_regime": work_regime,
        "salary_gross": salary_gross, "salary_net": salary_net,
        "prime_13th": prime_13th, "prime_holiday": prime_holiday, "prime_annual": prime_annual,
        "meal_voucher_value": meal_voucher_value, "meal_voucher_days": meal_voucher_days,
        "meal_voucher_share": meal_voucher_share,
        "study_level": study_level, "study_field": study_field, "school": school,
        "study_end": study_end, "social_goal": social_goal, "social_note": social_note,
        "email": email, "phone": phone, "city": city, "address": address, "cv_profile": cv_profile, "cv_skills": cv_skills,
        "photo": photo, "photo_style": photo_style,
        "pension_legal_age": pension_legal_age,
        "pension_first_date": pension_first_date,
        "pension_legal_date": pension_legal_date,
        "pension_regime": pension_regime,
        "pension_monthly_amount": pension_monthly_amount,
        "pension_complements_monthly": pension_complements_monthly,
        "pension_complements_note": pension_complements_note,
        "pension_updated_at": pension_updated_at,
    }


def savings_payload(data: dict) -> tuple:
    name = clean_text(data.get("name"), 120)
    if not name:
        raise ValueError("Indiquez le nom du compte.")
    bank = clean_text(data.get("bank"), 80)
    account_type = clean_text(data.get("account_type")) or "Épargne"
    if account_type not in ACCOUNT_TYPES:
        raise ValueError("Choisissez un type de compte valide.")
    try:
        balance = round(float(data.get("balance") or 0), 2)
    except (TypeError, ValueError):
        raise ValueError("Le solde doit être un nombre.")
    target_raw = data.get("target")
    target = None
    if target_raw not in (None, ""):
        try:
            target = round(float(target_raw), 2)
        except (TypeError, ValueError):
            raise ValueError("L’objectif doit être un nombre.")
        if target < 0:
            raise ValueError("L’objectif ne peut pas être négatif.")
    invested_raw = data.get("invested")
    invested = None
    if invested_raw not in (None, ""):
        try:
            invested = round(float(invested_raw), 2)
        except (TypeError, ValueError):
            raise ValueError("Le montant investi doit être un nombre.")
        if invested < 0:
            raise ValueError("Le montant investi ne peut pas être négatif.")
    member_raw = data.get("member_id")
    member_id = None
    if member_raw not in (None, "", "common"):
        try:
            member_id = int(member_raw)
        except (TypeError, ValueError):
            raise ValueError("Le propriétaire du compte n’est pas valide.")
    notes = clean_text(data.get("notes"), 500)
    account_number = clean_text(data.get("account_number"), 60)
    status = clean_text(data.get("status"), 20) or DEFAULT_ACCOUNT_STATUS
    if status not in ACCOUNT_STATUSES:
        raise ValueError("Choisissez un statut de compte valide (Actif, Inactif, Gelé ou Bloqué).")
    # Seuls les comptes courants peuvent être désignés pour les opérations du ménage.
    operations_account = 1 if data.get("operations_account") in (True, 1, "1", "true", "on") else 0
    if account_type != CURRENT_ACCOUNT_TYPE:
        operations_account = 0
    return {
        "name": name,
        "bank": bank,
        "member_id": member_id,
        "account_type": account_type,
        "balance": balance,
        "target": target,
        "invested": invested,
        "notes": notes,
        "account_number": account_number,
        "status": status,
        "operations_account": operations_account,
    }


# --- Situation sociale des membres : référence des salaires médians ---------

SOCIAL_REFERENCE_CACHE_PATH = INSTANCE_DIR / "salaires_reference.json"
SOCIAL_REFERENCE_URL = (
    "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/earn_ses_pub2s"
    "?geo=EU27_2020&geo=BE&sex=T&unit=EUR&format=JSON&lang=FR"
)
SOCIAL_REFERENCE_SOURCE_URL = "https://ec.europa.eu/eurostat/databrowser/view/earn_ses_pub2s/default/table?lang=fr"
SOCIAL_REFERENCE_DAYS = 30
# Heures mensuelles d’un temps plein belge : 38 h/semaine × 52 semaines / 12 mois.
SOCIAL_HOURS_PER_MONTH = 164.67
SOCIAL_REFERENCE_FALLBACK = {"year": 2022, "hourly_belgium": 23.84, "hourly_europe": 14.91}

# Assistant de calcul brut ↔ net : modèle belge simplifié (indicatif).
PAYROLL_ONSS_EMPLOYEE = 0.1307
PAYROLL_PRO_FEES_RATE = 0.27
PAYROLL_PRO_FEES_MAX = 5750.0
PAYROLL_TAX_FREE_ALLOWANCE = 10910.0
PAYROLL_MUNICIPAL_SURCHARGE = 0.07
PAYROLL_TAX_BRACKETS = ((16320.0, 0.25), (28800.0, 0.40), (49840.0, 0.45), (None, 0.50))
PAYROLL_MODEL_LABEL = (
    "Estimation indicative : ONSS salarié 13,07 %, frais forfaitaires 27 % (max 5 750 €), "
    "quotité exemptée 10 910 €, barème 25/40/45/50 % et additionnels communaux 7 %. "
    "Hors cotisation spéciale de sécurité sociale, réductions d’impôt et charges de famille."
)


def _eurostat_medians(payload: dict) -> tuple:
    """Extrait (revenu horaire médian Belgique, Union européenne, année) d’une réponse Eurostat."""
    ids = payload.get("id") or []
    sizes = payload.get("size") or []
    dims = payload.get("dimension") or {}
    if not ids or len(ids) != len(sizes):
        raise ValueError("Réponse Eurostat inattendue.")
    codes: dict[str, str] = {}
    for dim, _size in zip(ids, sizes):
        index = ((dims.get(dim) or {}).get("category") or {}).get("index") or {}
        if not index:
            raise ValueError("Réponse Eurostat inattendue.")
        if dim == "geo":
            codes[dim] = "BE"
        elif dim == "unit":
            codes[dim] = "EUR"
        elif dim == "sex":
            codes[dim] = "T" if "T" in index else next(iter(index))
        elif dim == "time":
            codes[dim] = max(index, key=lambda key: int(key) if str(key).isdigit() else 0)
        elif dim == "sizeclas":
            codes[dim] = "GE10" if "GE10" in index else next(iter(index))
        elif len(index) == 1:
            codes[dim] = next(iter(index))
        else:
            raise ValueError("Réponse Eurostat inattendue.")
    values = payload.get("value") or {}

    def value_for(geo: str):
        position = 0
        for dim, size in zip(ids, sizes):
            index = dims[dim]["category"]["index"]
            code = geo if dim == "geo" else codes[dim]
            position = position * int(size) + int(index[code])
        raw = values.get(str(position))
        return None if raw is None else float(raw)

    belgium = value_for("BE")
    europe = value_for("EU27_2020")
    year_raw = codes.get("time") or ""
    year = int(year_raw) if str(year_raw).isdigit() else 0
    if belgium is None or europe is None:
        raise ValueError("Valeur Eurostat introuvable.")
    return belgium, europe, year


def _social_reference_payload(year: int, hourly_belgium: float, hourly_europe: float,
                              origin: str, stale: bool = False) -> dict:
    return {
        "year": year,
        "hourly_belgium": round(hourly_belgium, 2),
        "hourly_europe": round(hourly_europe, 2),
        "hours_per_month": SOCIAL_HOURS_PER_MONTH,
        "monthly_belgium": round(hourly_belgium * SOCIAL_HOURS_PER_MONTH, 2),
        "monthly_europe": round(hourly_europe * SOCIAL_HOURS_PER_MONTH, 2),
        "source": "Eurostat — Structure of Earnings Survey (earn_ses_pub2s), revenus horaires bruts médians",
        "source_url": SOCIAL_REFERENCE_SOURCE_URL,
        "hours_note": "Converti en équivalent mensuel sur 38 h/semaine (164,67 h/mois).",
        "origin": origin,
        "stale": stale,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
    }


def _load_social_reference(force: bool = False) -> dict:
    """Salaires médians de référence (Belgique et Union européenne), avec cache local et repli intégré."""
    cache = SOCIAL_REFERENCE_CACHE_PATH

    def read_cache(allow_stale: bool = False):
        if not cache.exists():
            return None
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not data.get("monthly_belgium") or not data.get("monthly_europe"):
            return None
        if not allow_stale and time.time() - cache.stat().st_mtime >= SOCIAL_REFERENCE_DAYS * 86400:
            return None
        return data

    if not force:
        cached = read_cache()
        if cached:
            return cached
    try:
        response = requests.get(SOCIAL_REFERENCE_URL, headers={"User-Agent": "GestiMenage/1.0"}, timeout=30)
        response.raise_for_status()
        hourly_belgium, hourly_europe, year = _eurostat_medians(response.json())
        data = _social_reference_payload(year, hourly_belgium, hourly_europe, "eurostat")
    except Exception:
        cached = read_cache(allow_stale=True)
        if cached:
            cached["stale"] = True
            return cached
        return _social_reference_payload(
            SOCIAL_REFERENCE_FALLBACK["year"], SOCIAL_REFERENCE_FALLBACK["hourly_belgium"],
            SOCIAL_REFERENCE_FALLBACK["hourly_europe"], "intégré", stale=True,
        )
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return data


def _member_number(value) -> float:
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _social_seniority(since: str) -> dict:
    """Ancienneté (années et mois) depuis la date de début de la situation sociale."""
    try:
        start = date.fromisoformat(str(since or ""))
    except ValueError:
        return {"months": 0, "label": ""}
    today = date.today()
    months = (today.year - start.year) * 12 + (today.month - start.month)
    if today.day < start.day:
        months -= 1
    months = max(0, months)
    years, rest = divmod(months, 12)
    if years and rest:
        label = f"{years} an{'s' if years > 1 else ''} {rest} mois"
    elif years:
        label = f"{years} an{'s' if years > 1 else ''}"
    elif rest:
        label = f"{rest} mois"
    else:
        label = "moins d’un mois"
    return {"months": months, "label": label}


def _social_summary(member: dict) -> dict:
    """Vue mensuelle et projection annuelle des revenus d’un membre (salaire, primes, chèques repas)."""
    gross = _member_number(member.get("salary_gross"))
    net = _member_number(member.get("salary_net"))
    pct_13th = _member_number(member.get("prime_13th"))
    pct_holiday = _member_number(member.get("prime_holiday"))
    other_annual = _member_number(member.get("prime_annual"))
    meal_value = _member_number(member.get("meal_voucher_value"))
    meal_days = int(_member_number(member.get("meal_voucher_days")))
    meal_share = _member_number(member.get("meal_voucher_share"))
    ratio = (net / gross) if gross > 0 else 0.0

    def percent(amount: float, pct: float, divisor: float = 1.0) -> float:
        return round(amount * pct / 100.0 / divisor, 2)

    # Primes : le 13e mois et le pécule de vacances sont un pourcentage d’un salaire mensuel,
    # comptés sur le brut et sur le net ; les autres primes annuelles sont réparties sur 12 mois.
    monthly_13th_gross = percent(gross, pct_13th, 12)
    monthly_holiday_gross = percent(gross, pct_holiday, 12)
    monthly_other_gross = round(other_annual / 12.0, 2)
    monthly_13th_net = percent(net, pct_13th, 12)
    monthly_holiday_net = percent(net, pct_holiday, 12)
    monthly_other_net = round(other_annual * ratio / 12.0, 2)
    # Chèques repas : valeur faciale × jours par mois, partagés entre l’employeur et le travailleur.
    meal_month_total = round(meal_value * meal_days, 2)
    meal_month_employer = round(meal_month_total * meal_share / 100.0, 2)
    meal_month_employee = round(meal_month_total - meal_month_employer, 2)

    annual_13th_gross = percent(gross, pct_13th)
    annual_holiday_gross = percent(gross, pct_holiday)
    annual_13th_net = percent(net, pct_13th)
    annual_holiday_net = percent(net, pct_holiday)

    return {
        "status": (member.get("social_status") or "").strip(),
        "since": (member.get("social_since") or "").strip(),
        "seniority": _social_seniority(member.get("social_since") or ""),
        "employer": (member.get("employer") or "").strip(),
        "sector": (member.get("sector") or "").strip(),
        "job_title": (member.get("job_title") or "").strip(),
        "work_regime": (member.get("work_regime") or "").strip(),
        "study_level": (member.get("study_level") or "").strip(),
        "study_field": (member.get("study_field") or "").strip(),
        "school": (member.get("school") or "").strip(),
        "study_end": (member.get("study_end") or "").strip(),
        "goal": (member.get("social_goal") or "").strip(),
        "note": (member.get("social_note") or "").strip(),
        "monthly": {
            "gross_base": gross,
            "net_base": net,
            "prime_13th": monthly_13th_gross,
            "prime_holiday": monthly_holiday_gross,
            "prime_other": monthly_other_gross,
            "gross": round(gross + monthly_13th_gross + monthly_holiday_gross + monthly_other_gross, 2),
            "net": round(net + monthly_13th_net + monthly_holiday_net + monthly_other_net, 2),
            "meal_vouchers": meal_month_total,
            "meal_vouchers_employer": meal_month_employer,
            "meal_vouchers_employee": meal_month_employee,
        },
        "annual": {
            "gross": round(12 * gross + annual_13th_gross + annual_holiday_gross + other_annual, 2),
            "net": round(12 * net + annual_13th_net + annual_holiday_net + round(other_annual * ratio, 2), 2),
            "prime_13th": annual_13th_gross,
            "prime_13th_net": annual_13th_net,
            "prime_holiday": annual_holiday_gross,
            "prime_holiday_net": annual_holiday_net,
            "prime_other": other_annual,
            "meal_vouchers": round(meal_month_total * 12, 2),
            "meal_vouchers_employer": round(meal_month_employer * 12, 2),
            "meal_vouchers_employee": round(meal_month_employee * 12, 2),
        },
    }


def _salary_comparison(gross_monthly: float, reference: dict) -> dict:
    """Position du salaire mensuel brut par rapport aux salaires médians belge et européen."""
    gross = max(0.0, _member_number(gross_monthly))

    def entry(median: float) -> dict:
        median = round(float(median or 0), 2)
        if median <= 0:
            return {"median": 0.0, "ratio": 0.0, "percent": 0, "delta": 0.0, "position": ""}
        ratio = gross / median
        if gross <= 0:
            position = ""
        elif ratio < 0.85:
            position = "Sous la médiane"
        elif ratio <= 1.15:
            position = "Dans la médiane"
        else:
            position = "Au-dessus de la médiane"
        return {
            "median": median,
            "ratio": round(ratio, 3),
            "percent": round(ratio * 100),
            "delta": round(gross - median, 2),
            "position": position,
        }

    return {
        "year": reference.get("year"),
        "source": reference.get("source"),
        "source_url": reference.get("source_url"),
        "hours_note": reference.get("hours_note"),
        "belgium": entry(reference.get("monthly_belgium") or 0),
        "europe": entry(reference.get("monthly_europe") or 0),
    }


def _social_career(member: dict, events: list[dict]) -> dict:
    """Évolution de carrière : premier salaire du parcours professionnel, salaire actuel et progression."""
    current = _member_number(member.get("salary_gross"))
    dated = [item for item in events
             if item.get("track", "professionnel") == "professionnel" and _member_number(item.get("salary_gross")) > 0]
    if not dated:
        return {"start_gross": 0.0, "start_date": "", "start_title": "", "delta": 0.0, "delta_percent": 0.0}
    first = dated[0]
    start = _member_number(first.get("salary_gross"))
    delta = round(current - start, 2) if current > 0 else 0.0
    percent = round(delta / start * 100.0, 1) if start > 0 and current > 0 else 0.0
    return {
        "start_gross": start,
        "start_date": first.get("date") or "",
        "start_title": (first.get("title") or first.get("kind") or "").strip(),
        "delta": delta,
        "delta_percent": percent,
    }


def _social_event_rows(db: sqlite3.Connection, member_id: int) -> list[dict]:
    rows = [dict(row) for row in db.execute(
        "SELECT * FROM member_social_events WHERE member_id=? ORDER BY date, id", (member_id,)
    ).fetchall()]
    for item in rows:
        if not item.get("track"):
            item["track"] = "professionnel"
        item["salary_gross"] = _member_number(item.get("salary_gross"))
        item["salary_net"] = _member_number(item.get("salary_net"))
    return rows


def _language_rows(db: sqlite3.Connection, member_id: int) -> list[dict]:
    rows = [dict(row) for row in db.execute(
        "SELECT * FROM member_languages WHERE member_id=?", (member_id,)
    ).fetchall()]
    # Langue maternelle d’abord, puis du niveau le plus élevé au plus faible.
    rows.sort(key=lambda item: (SOCIAL_CEFR_RANK.get(item.get("cefr_level") or "", 9),
                                (item.get("language") or "").casefold(), item.get("id") or 0))
    return rows


def _member_record(db: sqlite3.Connection, row, reference: dict | None = None) -> dict:
    """Fiche complète d’un membre : champs, soldes, situation sociale, parcours, langues et comparaison."""
    member = dict(row)
    for key in ("salary_gross", "salary_net", "prime_13th", "prime_holiday", "prime_annual",
                "meal_voucher_value", "meal_voucher_share", "current_total", "savings_total",
                "pension_legal_age", "pension_monthly_amount",
                "pension_complements_monthly"):
        member[key] = _member_number(member.get(key))
    member["meal_voucher_days"] = int(_member_number(member.get("meal_voucher_days")))
    reference = reference or _load_social_reference()
    events = _social_event_rows(db, member["id"])
    member["social"] = _social_summary(member)
    member["social"]["comparison"] = _salary_comparison(member["social"]["monthly"]["gross_base"], reference)
    member["social"]["career"] = _social_career(member, events)
    member["social_events"] = events
    member["languages"] = _language_rows(db, member["id"])
    return member


def _cv_month_label(value: str) -> str:
    try:
        parsed = date.fromisoformat(str(value or ""))
    except ValueError:
        return ""
    return f"{parsed.month:02d}/{parsed.year}"


def _cv_period(start: str, end: str, current: bool = False) -> str:
    start_label = _cv_month_label(start)
    if end:
        end_label = _cv_month_label(end)
        return f"{start_label} – {end_label}" if start_label else end_label
    if current:
        return f"{start_label} – aujourd’hui" if start_label else "aujourd’hui"
    return start_label


def _cv_entry(event: dict, track: str) -> dict:
    """Une ligne de CV à partir d’une étape de parcours, adaptée à sa piste."""
    end = event.get("end_date") or ""
    current = track == "professionnel" and not end
    if track == "scolarite":
        title = event.get("title") or event.get("kind") or ""
        organisation = event.get("employer") or ""
        role = event.get("level") or ""
    elif track == "projet":
        title = event.get("title") or event.get("kind") or ""
        organisation = event.get("employer") or ""
        role = event.get("job_title") or ""
    else:
        title = event.get("job_title") or event.get("title") or event.get("kind") or ""
        organisation = event.get("employer") or ""
        role = event.get("kind") or ""
    return {
        "id": event.get("id"),
        "track": track,
        "kind": event.get("kind") or "",
        "title": title,
        "organisation": organisation,
        "role": role,
        "start": event.get("date") or "",
        "end": end,
        "current": current,
        "period": _cv_period(event.get("date") or "", end, current),
        "description": event.get("note") or "",
        "synthetic": bool(event.get("synthetic")),
    }


def _cv_skills_list(raw: str) -> list[str]:
    return [chunk.strip(" -•\t") for chunk in re.split(r"[\n;]+", str(raw or "")) if chunk.strip(" -•\t")]


def _cv_payload(member: dict, events: list[dict], languages: list[dict]) -> dict:
    """Construit un CV structuré (sections classiques) et sa version Markdown, à partir de la fiche."""
    name = (member.get("name") or "").strip()
    profile = (member.get("cv_profile") or "").strip() or (member.get("social_goal") or "").strip()
    skills = _cv_skills_list(member.get("cv_skills") or "")
    experiences = [_cv_entry(item, "professionnel") for item in events if item.get("track", "professionnel") == "professionnel"]
    education = [_cv_entry(item, "scolarite") for item in events if item.get("track") == "scolarite"]
    projects = [_cv_entry(item, "projet") for item in events if item.get("track") == "projet"]
    # La situation actuelle complète le parcours professionnel si aucun poste en cours n’est saisi.
    if not any(entry["current"] for entry in experiences):
        employer = (member.get("employer") or "").strip()
        job_title = (member.get("job_title") or "").strip()
        if employer or job_title:
            since = member.get("social_since") or ""
            experiences.append({
                "id": None, "track": "professionnel", "kind": "Situation actuelle",
                "title": job_title or employer, "organisation": employer if job_title else "",
                "role": "Situation actuelle", "start": since, "end": "",
                "current": True, "period": _cv_period(since, "", True) if since else "aujourd’hui",
                "description": member.get("social_note") or "", "synthetic": True,
            })
    # Le plus récent d’abord (les périodes en cours ont la date de début la plus récente).
    experiences.sort(key=lambda entry: (entry["start"] or "", entry["id"] or 0), reverse=True)
    education.sort(key=lambda entry: (entry["start"] or "", entry["id"] or 0), reverse=True)
    projects.sort(key=lambda entry: (entry["start"] or "", entry["id"] or 0), reverse=True)

    birth_date = (member.get("birth_date") or "").strip()
    contact = {
        "city": (member.get("city") or "").strip(),
        "phone": (member.get("phone") or "").strip(),
        "email": (member.get("email") or "").strip(),
        "birth_date": birth_date,
        "birth_label": f"Né(e) le {date.fromisoformat(birth_date).strftime('%d/%m/%Y')}" if birth_date else "",
        "marital_status": (member.get("marital_status") or "").strip(),
        "relationship": (member.get("relationship") or "").strip(),
    }
    headline_bits = [value for value in ((member.get("job_title") or "").strip(),
                                         (member.get("employer") or "").strip()) if value]
    headline = " · ".join(headline_bits) or (member.get("social_status") or "").strip()

    missing = []
    if not (contact["city"] or contact["phone"] or contact["email"]):
        missing.append("coordonnées (ville, téléphone, e-mail)")
    if not profile:
        missing.append("profil / accroche")
    if not experiences:
        missing.append("expérience professionnelle")
    if not education:
        missing.append("formation")
    if not languages:
        missing.append("langues")
    if not skills:
        missing.append("compétences")

    # Rendu Markdown (copier/coller dans un traitement de texte).
    lines = [f"# {name}"]
    if headline:
        lines.append(f"*{headline}*")
    contact_line = " · ".join(value for value in (contact["city"], contact["phone"], contact["email"]) if value)
    if contact_line:
        lines.append(contact_line)
    personal = " · ".join(value for value in (contact["birth_label"], contact["marital_status"]) if value)
    if personal:
        lines.append(personal)
    if profile:
        lines.extend(["", "## Profil", profile])
    if experiences:
        lines.extend(["", "## Expérience professionnelle"])
        for entry in experiences:
            lines.append(f"### {entry['title']}" + (f" — {entry['organisation']}" if entry["organisation"] and entry["organisation"] != entry["title"] else ""))
            if entry["period"]:
                lines.append(entry["period"])
            if entry["description"]:
                lines.append(entry["description"])
            lines.append("")
    if education:
        lines.extend(["", "## Formation"])
        for entry in education:
            role = entry["role"]
            suffix = f" ({role})" if role and role.casefold() not in entry["title"].casefold() else ""
            title = entry["title"] + suffix
            lines.append(f"### {title}" + (f" — {entry['organisation']}" if entry["organisation"] else ""))
            if entry["period"]:
                lines.append(entry["period"])
            if entry["description"]:
                lines.append(entry["description"])
            lines.append("")
    if languages:
        lines.extend(["", "## Langues"])
        for item in languages:
            detail = item.get("cefr_level") or ""
            if item.get("certification"):
                detail = f"{detail} — {item['certification']}".strip(" —")
            lines.append(f"- {(item.get('language') or '').strip()}" + (f" : {detail}" if detail else ""))
    if skills:
        lines.extend(["", "## Compétences"])
        lines.extend(f"- {skill}" for skill in skills)
    if projects:
        lines.extend(["", "## Projets"])
        for entry in projects:
            lines.append(f"### {entry['title']}" + (f" — {entry['organisation']}" if entry["organisation"] else ""))
            if entry["period"]:
                lines.append(entry["period"])
            if entry["description"]:
                lines.append(entry["description"])
            lines.append("")
    markdown = "\n".join(lines).strip() + "\n"

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "name": name,
        "headline": headline,
        "profile": profile,
        "contact": contact,
        "experiences": experiences,
        "education": education,
        "projects": projects,
        "languages": [
            {"id": item.get("id"), "language": item.get("language") or "",
             "cefr_level": item.get("cefr_level") or "", "certification": item.get("certification") or "",
             "note": item.get("note") or ""}
            for item in languages
        ],
        "skills": skills,
        "missing": missing,
        "markdown": markdown,
    }


@app.get("/api/members/<int:member_id>/cv")
def member_cv(member_id: int):
    with connect_db() as db:
        row = db.execute("SELECT * FROM members WHERE id=? AND active=1", (member_id,)).fetchone()
        if row is None:
            return jsonify(error="Membre introuvable."), 404
        member = dict(row)
        events = _social_event_rows(db, member_id)
        languages = _language_rows(db, member_id)
    return jsonify(_cv_payload(member, events, languages))


def _members_payload(db: sqlite3.Connection) -> list[dict]:
    rows = db.execute("""
        SELECT m.*,
               COALESCE((SELECT SUM(s.balance) FROM savings_accounts s
                         WHERE s.member_id = m.id AND s.active = 1 AND s.account_type = ?), 0) AS current_total,
               COALESCE((SELECT SUM(s.balance) FROM savings_accounts s
                         WHERE s.member_id = m.id AND s.active = 1 AND s.account_type != ?), 0) AS savings_total
        FROM members m ORDER BY m.position, m.name COLLATE NOCASE
    """, (CURRENT_ACCOUNT_TYPE, CURRENT_ACCOUNT_TYPE)).fetchall()
    reference = _load_social_reference()
    return [_member_record(db, row, reference) for row in rows]


@app.get("/api/members")
def list_members():
    with connect_db() as db:
        return jsonify(_members_payload(db))


@app.get("/api/social/reference")
def social_reference():
    return jsonify(_load_social_reference())


@app.post("/api/social/reference/refresh")
def social_reference_refresh():
    reference = _load_social_reference(force=True)
    if reference.get("origin") == "intégré":
        return jsonify(error="Impossible de joindre Eurostat pour le moment : les valeurs de référence intégrées sont utilisées.", reference=reference), 503
    return jsonify(reference)


def _payroll_tax(income: float) -> float:
    """Impôt des personnes physiques (barème fédéral, hors quotité exemptée et additionnels)."""
    tax = 0.0
    previous = 0.0
    for ceiling, rate in PAYROLL_TAX_BRACKETS:
        if income <= previous:
            break
        upper = income if ceiling is None else min(income, ceiling)
        tax += (upper - previous) * rate
        if ceiling is None or income <= ceiling:
            break
        previous = ceiling
    return tax


def _payroll_net_from_gross(gross_monthly: float) -> dict:
    """Estimation du salaire net belge à partir du brut mensuel (modèle simplifié)."""
    gross = max(0.0, _member_number(gross_monthly))
    annual_gross = gross * 12.0
    onss_annual = annual_gross * PAYROLL_ONSS_EMPLOYEE
    after_onss = annual_gross - onss_annual
    fees = min(after_onss * PAYROLL_PRO_FEES_RATE, PAYROLL_PRO_FEES_MAX)
    taxable = max(0.0, after_onss - fees)
    base_tax = max(0.0, _payroll_tax(taxable) - _payroll_tax(PAYROLL_TAX_FREE_ALLOWANCE))
    tax_annual = base_tax * (1.0 + PAYROLL_MUNICIPAL_SURCHARGE)
    net_annual = max(0.0, after_onss - tax_annual)
    net = round(net_annual / 12.0, 2)
    onss = round(onss_annual / 12.0, 2)
    tax = round(tax_annual / 12.0, 2)
    return {
        "gross_monthly": gross,
        "net_monthly": net,
        "onss_monthly": onss,
        "tax_monthly": tax,
        "taxable_annual": round(taxable, 2),
        "annual_gross": round(annual_gross, 2),
        "annual_net": round(net_annual, 2),
        "effective_rate": round((1 - net / gross) * 100, 1) if gross > 0 else 0.0,
        "model": PAYROLL_MODEL_LABEL,
    }


def _payroll_gross_from_net(net_monthly: float) -> dict:
    """Estimation du salaire brut belge correspondant à un net mensuel (résolution par dichotomie)."""
    target = max(0.0, _member_number(net_monthly))
    if target <= 0:
        result = _payroll_net_from_gross(0.0)
        return result
    low, high = target, target * 4.0
    for _ in range(80):
        middle = (low + high) / 2.0
        if _payroll_net_from_gross(middle)["net_monthly"] < target:
            low = middle
        else:
            high = middle
        if high - low < 0.01:
            break
    return _payroll_net_from_gross((low + high) / 2.0)


@app.post("/api/social/salary-conversion")
def social_salary_conversion():
    data = request.get_json(silent=True) or {}
    raw_gross = data.get("gross")
    raw_net = data.get("net")
    if raw_gross not in (None, ""):
        try:
            return jsonify(_payroll_net_from_gross(_social_amount(raw_gross, "salaire brut", 1_000_000)))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
    if raw_net not in (None, ""):
        try:
            return jsonify(_payroll_gross_from_net(_social_amount(raw_net, "salaire net", 1_000_000)))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
    return jsonify(error="Indiquez un montant brut ou net à convertir."), 400


def _parse_order_ids(data: dict) -> list[int]:
    raw = data.get("ids")
    if not isinstance(raw, list) or not raw:
        raise ValueError("L’ordre fourni n’est pas valide.")
    ids: list[int] = []
    for item in raw:
        if isinstance(item, bool):
            raise ValueError("L’ordre fourni n’est pas valide.")
        try:
            value = int(item)
        except (TypeError, ValueError):
            raise ValueError("L’ordre fourni n’est pas valide.")
        if value in ids:
            raise ValueError("L’ordre fourni contient un doublon.")
        ids.append(value)
    return ids


@app.put("/api/members/order")
def reorder_members():
    data = request.get_json(silent=True) or {}
    try:
        ids = _parse_order_ids(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        active_ids = {row["id"] for row in db.execute("SELECT id FROM members WHERE active=1")}
        if set(ids) != active_ids:
            return jsonify(error="L’ordre des membres ne correspond pas aux membres actifs."), 400
        for index, member_id in enumerate(ids, start=1):
            db.execute("UPDATE members SET position=? WHERE id=?", (index, member_id))
    return jsonify(ok=True, ids=ids)


MEMBERS_BASE_COLUMNS = ("name", "relationship", "dependent", "marital_status", "birth_date",
                        "photo", "photo_style") + MEMBER_SOCIAL_COLUMNS


@app.post("/api/members")
def create_member():
    data = request.get_json(silent=True) or {}
    try:
        fields = member_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    columns = ", ".join(MEMBERS_BASE_COLUMNS)
    placeholders = ", ".join("?" for _ in MEMBERS_BASE_COLUMNS)
    try:
        with connect_db() as db:
            cursor = db.execute(
                f"INSERT INTO members({columns}, position) VALUES({placeholders}, "
                "COALESCE((SELECT MAX(position) FROM members), 0) + 1)",
                tuple(fields[column] for column in MEMBERS_BASE_COLUMNS),
            )
            member_id = cursor.lastrowid
            row = db.execute("SELECT * FROM members WHERE id=?", (member_id,)).fetchone()
            record = _member_record(db, row)
            _audit(db, "membres", "creation", "membre", member_id, row["name"],
                   after=_audit_summary(row, _MEMBER_AUDIT_FIELDS))
    except sqlite3.IntegrityError:
        return jsonify(error="Ce membre existe déjà."), 409
    return jsonify(record), 201


@app.put("/api/members/<int:member_id>")
def update_member(member_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = member_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    assignments = ", ".join(f"{column}=?" for column in MEMBERS_BASE_COLUMNS)
    try:
        with connect_db() as db:
            previous = db.execute("SELECT * FROM members WHERE id=? AND active=1", (member_id,)).fetchone()
            cursor = db.execute(
                f"UPDATE members SET {assignments} WHERE id=? AND active=1",
                (*(fields[column] for column in MEMBERS_BASE_COLUMNS), member_id),
            )
            updated = cursor.rowcount
            if updated and previous and previous["name"] != fields["name"]:
                db.execute("UPDATE transactions SET member=? WHERE member=?", (fields["name"], previous["name"]))
                db.execute("UPDATE recurring SET member=? WHERE member=?", (fields["name"], previous["name"]))
            row = db.execute("SELECT * FROM members WHERE id=?", (member_id,)).fetchone() if updated else None
            record = _member_record(db, row) if row is not None else None
            if updated and row is not None:
                _audit(db, "membres", "modification", "membre", member_id,
                       row["name"],
                       before=_audit_summary(previous, _MEMBER_AUDIT_FIELDS),
                       after=_audit_summary(row, _MEMBER_AUDIT_FIELDS))
    except sqlite3.IntegrityError:
        return jsonify(error="Un membre porte déjà ce nom."), 409
    if not updated:
        return jsonify(error="Membre introuvable."), 404
    return jsonify(record or {"ok": True})


def _social_event_payload(data: dict) -> dict:
    track = clean_text(data.get("track"), 20) or "professionnel"
    if track not in SOCIAL_TRACKS:
        raise ValueError("Choisissez une piste de parcours valide (professionnel, scolarité ou projet).")
    event_date = _social_date(data.get("date"), "date de début")
    if not event_date:
        raise ValueError("Indiquez la date de début de l’étape.")
    end_date = _social_date(data.get("end_date"), "date de fin")
    if end_date and end_date < event_date:
        raise ValueError("La date de fin ne peut pas précéder la date de début.")
    kind = clean_text(data.get("kind"), 40)
    if kind and kind not in SOCIAL_EVENT_KINDS_BY_TRACK[track]:
        raise ValueError("Choisissez un type d’étape valide pour cette piste de parcours.")
    title = clean_text(data.get("title"), 160)
    employer = clean_text(data.get("employer"), 160)
    job_title = clean_text(data.get("job_title"), 120)
    level = clean_text(data.get("level"), 60)
    if level and level not in SOCIAL_STUDY_LEVELS:
        raise ValueError("Choisissez un niveau d’études valide.")
    salary_gross = _social_amount(data.get("salary_gross"), "salaire brut mensuel")
    salary_net = _social_amount(data.get("salary_net"), "salaire net mensuel")
    if salary_gross > 0 and salary_net > salary_gross + 0.005:
        raise ValueError("Le salaire net ne peut pas dépasser le salaire brut.")
    if not (kind or title or employer or job_title or level or salary_gross or salary_net):
        raise ValueError("Renseignez au moins le type d’étape, un intitulé ou un salaire.")
    note = clean_text(data.get("note"), 500)
    return {
        "track": track, "date": event_date, "end_date": end_date, "kind": kind, "title": title,
        "employer": employer, "job_title": job_title, "level": level,
        "salary_gross": salary_gross, "salary_net": salary_net, "note": note,
    }


EVENT_COLUMNS = ("track", "date", "end_date", "kind", "title", "employer", "job_title", "level",
                 "salary_gross", "salary_net", "note")


@app.post("/api/members/<int:member_id>/social-events")
def create_social_event(member_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _social_event_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        member = db.execute("SELECT * FROM members WHERE id=? AND active=1", (member_id,)).fetchone()
        if member is None:
            return jsonify(error="Membre introuvable."), 404
        columns = ", ".join(EVENT_COLUMNS)
        placeholders = ", ".join("?" for _ in EVENT_COLUMNS)
        db.execute(
            f"INSERT INTO member_social_events(member_id, {columns}) VALUES(?, {placeholders})",
            (member_id, *(fields[column] for column in EVENT_COLUMNS)),
        )
        row = db.execute("SELECT * FROM members WHERE id=?", (member_id,)).fetchone()
        record = _member_record(db, row)
    return jsonify(record), 201


@app.put("/api/member-social-events/<int:event_id>")
def update_social_event(event_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _social_event_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        existing = db.execute("SELECT member_id FROM member_social_events WHERE id=?", (event_id,)).fetchone()
        if existing is None:
            return jsonify(error="Étape de parcours introuvable."), 404
        assignments = ", ".join(f"{column}=?" for column in EVENT_COLUMNS)
        db.execute(
            f"UPDATE member_social_events SET {assignments} WHERE id=?",
            (*(fields[column] for column in EVENT_COLUMNS), event_id),
        )
        row = db.execute("SELECT * FROM members WHERE id=?", (existing["member_id"],)).fetchone()
        record = _member_record(db, row)
    return jsonify(record)


@app.delete("/api/member-social-events/<int:event_id>")
def delete_social_event(event_id: int):
    with connect_db() as db:
        existing = db.execute("SELECT member_id FROM member_social_events WHERE id=?", (event_id,)).fetchone()
        if existing is None:
            return jsonify(error="Étape de parcours introuvable."), 404
        db.execute("DELETE FROM member_social_events WHERE id=?", (event_id,))
        row = db.execute("SELECT * FROM members WHERE id=?", (existing["member_id"],)).fetchone()
        record = _member_record(db, row)
    return jsonify(record)


def _language_payload(data: dict) -> dict:
    language = clean_text(data.get("language"), 60)
    if not language:
        raise ValueError("Indiquez la langue.")
    cefr_level = clean_text(data.get("cefr_level"), 30)
    if cefr_level and cefr_level not in SOCIAL_CEFR_LEVELS:
        raise ValueError("Choisissez un niveau CECRL valide (A1 à C2, ou langue maternelle).")
    certification = clean_text(data.get("certification"), 120)
    note = clean_text(data.get("note"), 300)
    return {"language": language, "cefr_level": cefr_level, "certification": certification, "note": note}


LANGUAGE_COLUMNS = ("language", "cefr_level", "certification", "note")


@app.post("/api/members/<int:member_id>/languages")
def create_member_language(member_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _language_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        member = db.execute("SELECT id FROM members WHERE id=? AND active=1", (member_id,)).fetchone()
        if member is None:
            return jsonify(error="Membre introuvable."), 404
        columns = ", ".join(LANGUAGE_COLUMNS)
        placeholders = ", ".join("?" for _ in LANGUAGE_COLUMNS)
        db.execute(
            f"INSERT INTO member_languages(member_id, {columns}) VALUES(?, {placeholders})",
            (member_id, *(fields[column] for column in LANGUAGE_COLUMNS)),
        )
        row = db.execute("SELECT * FROM members WHERE id=?", (member_id,)).fetchone()
        record = _member_record(db, row)
    return jsonify(record), 201


@app.put("/api/member-languages/<int:language_id>")
def update_member_language(language_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _language_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        existing = db.execute("SELECT member_id FROM member_languages WHERE id=?", (language_id,)).fetchone()
        if existing is None:
            return jsonify(error="Langue introuvable."), 404
        assignments = ", ".join(f"{column}=?" for column in LANGUAGE_COLUMNS)
        db.execute(
            f"UPDATE member_languages SET {assignments} WHERE id=?",
            (*(fields[column] for column in LANGUAGE_COLUMNS), language_id),
        )
        row = db.execute("SELECT * FROM members WHERE id=?", (existing["member_id"],)).fetchone()
        record = _member_record(db, row)
    return jsonify(record)


@app.delete("/api/member-languages/<int:language_id>")
def delete_member_language(language_id: int):
    with connect_db() as db:
        existing = db.execute("SELECT member_id FROM member_languages WHERE id=?", (language_id,)).fetchone()
        if existing is None:
            return jsonify(error="Langue introuvable."), 404
        db.execute("DELETE FROM member_languages WHERE id=?", (language_id,))
        row = db.execute("SELECT * FROM members WHERE id=?", (existing["member_id"],)).fetchone()
        record = _member_record(db, row)
    return jsonify(record)


@app.delete("/api/members/<int:member_id>")
def delete_member(member_id: int):
    with connect_db() as db:
        cursor = db.execute("UPDATE members SET active=0 WHERE id=? AND active=1", (member_id,))
        archived = cursor.rowcount
        if archived:
            _archive_member_assets(db, member_id)
            # Trace de l’évènement : un membre archivé sans passage par « Quitter le foyer ».
            name_row = db.execute("SELECT name FROM members WHERE id=?", (member_id,)).fetchone()
            member_name = name_row["name"] if name_row else ""
            db.execute(
                "INSERT INTO household_events(date, kind, title, member_id, member_name, mood, note) "
                "VALUES(?, 'Départ', ?, ?, ?, 'neutre', ?)",
                (date.today().isoformat(), f"Archivage — {member_name}", member_id, member_name,
                 "Membre retiré du foyer depuis la liste des membres."),
            )
            _audit(db, "membres", "suppression", "membre", member_id,
                   member_name, before={"active": 1}, after={"active": 0})
    if not archived:
        return jsonify(error="Membre introuvable."), 404
    return jsonify(ok=True)


# ---------------------------------------------------------------------------
# Animaux domestiques du foyer
# ---------------------------------------------------------------------------

PET_COLUMNS = ("name", "species", "breed", "birth_date", "sex", "color", "member_id",
               "acquired_date", "photo", "photo_style", "notes")


def _pet_payload(data: dict) -> dict:
    name = clean_text(data.get("name"), 80)
    if not name:
        raise ValueError("Indiquez le nom de l’animal.")
    species = clean_text(data.get("species"), 40)
    if species not in PET_SPECIES:
        raise ValueError("Choisissez une espèce dans la liste : chien, chat, lapin, hamster, "
                         "cochon d’Inde, perroquet, perruche ou tortue terrestre.")
    breed = clean_text(data.get("breed"), 80)
    birth_date = _social_date(data.get("birth_date"), "date de naissance")
    sex = clean_text(data.get("sex"), 20)
    if sex and sex not in PET_SEXES:
        raise ValueError("Choisissez le sexe de l’animal (mâle ou femelle).")
    color = clean_text(data.get("color"), 60)
    acquired_date = _social_date(data.get("acquired_date"), "date d’arrivée")
    photo = _member_photo(data.get("photo"), "photo de l’animal")
    photo_style = clean_text(data.get("photo_style"), 20) or "normal"
    if photo_style not in MEMBER_PHOTO_STYLES:
        raise ValueError("Choisissez un style de portrait valide (photo ou dessin animé).")
    notes = clean_text(data.get("notes"), 500)
    member_id = _optional_id(data.get("member_id"), "Le membre choisi n’est pas valide.")
    return {
        "name": name, "species": species, "breed": breed, "birth_date": birth_date, "sex": sex,
        "color": color, "member_id": member_id, "acquired_date": acquired_date,
        "photo": photo, "photo_style": photo_style, "notes": notes,
    }


def _optional_id(value, message: str) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ValueError(message)
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(message)


def _pet_rows(db: sqlite3.Connection, pet_id: int | None = None) -> list[dict]:
    query = """SELECT p.*, m.name AS member_name FROM household_pets p
               LEFT JOIN members m ON m.id = p.member_id WHERE p.active=1"""
    params: tuple = ()
    if pet_id is not None:
        query += " AND p.id=?"
        params = (pet_id,)
    query += " ORDER BY p.name COLLATE NOCASE, p.id"
    rows = []
    for row in db.execute(query, params).fetchall():
        item = dict(row)
        item["photo_style"] = item.get("photo_style") or "normal"
        rows.append(item)
    return rows


@app.get("/api/pets")
def list_pets():
    with connect_db() as db:
        return jsonify(_pet_rows(db))


@app.post("/api/pets")
def create_pet():
    data = request.get_json(silent=True) or {}
    try:
        fields = _pet_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if fields["member_id"] is not None and db.execute(
            "SELECT 1 FROM members WHERE id=? AND active=1", (fields["member_id"],)
        ).fetchone() is None:
            return jsonify(error="Le membre choisi pour cet animal est introuvable."), 400
        columns = ", ".join(PET_COLUMNS)
        placeholders = ", ".join("?" for _ in PET_COLUMNS)
        cursor = db.execute(
            f"INSERT INTO household_pets({columns}) VALUES({placeholders})",
            tuple(fields[column] for column in PET_COLUMNS),
        )
        record = _pet_rows(db, cursor.lastrowid)[0]
    return jsonify(record), 201


@app.put("/api/pets/<int:pet_id>")
def update_pet(pet_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _pet_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        existing = db.execute("SELECT id FROM household_pets WHERE id=? AND active=1", (pet_id,)).fetchone()
        if existing is None:
            return jsonify(error="Animal introuvable."), 404
        if fields["member_id"] is not None and db.execute(
            "SELECT 1 FROM members WHERE id=? AND active=1", (fields["member_id"],)
        ).fetchone() is None:
            return jsonify(error="Le membre choisi pour cet animal est introuvable."), 400
        assignments = ", ".join(f"{column}=?" for column in PET_COLUMNS)
        db.execute(
            f"UPDATE household_pets SET {assignments} WHERE id=?",
            (*(fields[column] for column in PET_COLUMNS), pet_id),
        )
        record = _pet_rows(db, pet_id)[0]
    return jsonify(record)


@app.delete("/api/pets/<int:pet_id>")
def delete_pet(pet_id: int):
    with connect_db() as db:
        cursor = db.execute("DELETE FROM household_pets WHERE id=? AND active=1", (pet_id,))
        if not cursor.rowcount:
            return jsonify(error="Animal introuvable."), 404
    return jsonify(ok=True)


# ---------------------------------------------------------------------------
# Suivi médical : praticiens de la famille et ligne du temps par membre
# ---------------------------------------------------------------------------

PRACTITIONER_COLUMNS = ("name", "specialty", "practice", "phone", "email", "address", "notes")


def _practitioner_payload(data: dict) -> dict:
    name = clean_text(data.get("name"), 120)
    if not name:
        raise ValueError("Indiquez le nom du praticien ou du cabinet.")
    specialty = clean_text(data.get("specialty"), 60) or "Médecin généraliste"
    if specialty not in HEALTH_PRACTITIONER_TYPES:
        raise ValueError("Choisissez une spécialité parmi la liste proposée.")
    practice = clean_text(data.get("practice"), 160)
    phone = clean_text(data.get("phone"), 40)
    email = clean_text(data.get("email"), 120)
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise ValueError("L’adresse e-mail du praticien n’est pas valide.")
    address = clean_text(data.get("address"), 240)
    notes = clean_text(data.get("notes"), 500)
    return {"name": name, "specialty": specialty, "practice": practice, "phone": phone,
            "email": email, "address": address, "notes": notes}


def _practitioner_rows(db: sqlite3.Connection) -> list[dict]:
    rows = [dict(row) for row in db.execute(
        """SELECT p.*, (SELECT COUNT(*) FROM health_records r
                        WHERE r.practitioner_id = p.id) AS records_total
           FROM health_practitioners p WHERE p.active=1
           ORDER BY p.name COLLATE NOCASE, p.id"""
    ).fetchall()]
    return rows


@app.get("/api/health/practitioners")
def list_health_practitioners():
    with connect_db() as db:
        return jsonify(_practitioner_rows(db))


@app.post("/api/health/practitioners")
def create_health_practitioner():
    data = request.get_json(silent=True) or {}
    try:
        fields = _practitioner_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        columns = ", ".join(PRACTITIONER_COLUMNS)
        placeholders = ", ".join("?" for _ in PRACTITIONER_COLUMNS)
        cursor = db.execute(f"INSERT INTO health_practitioners({columns}) VALUES({placeholders})",
                            tuple(fields[column] for column in PRACTITIONER_COLUMNS))
        rows = _practitioner_rows(db)
    record = next((row for row in rows if row["id"] == cursor.lastrowid), None)
    return jsonify(record), 201


@app.put("/api/health/practitioners/<int:practitioner_id>")
def update_health_practitioner(practitioner_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _practitioner_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        existing = db.execute(
            "SELECT id FROM health_practitioners WHERE id=? AND active=1", (practitioner_id,)
        ).fetchone()
        if existing is None:
            return jsonify(error="Praticien introuvable."), 404
        assignments = ", ".join(f"{column}=?" for column in PRACTITIONER_COLUMNS)
        db.execute(f"UPDATE health_practitioners SET {assignments} WHERE id=?",
                   (*(fields[column] for column in PRACTITIONER_COLUMNS), practitioner_id))
        rows = _practitioner_rows(db)
    record = next((row for row in rows if row["id"] == practitioner_id), None)
    return jsonify(record or {"ok": True})


@app.delete("/api/health/practitioners/<int:practitioner_id>")
def delete_health_practitioner(practitioner_id: int):
    """Retire un praticien de la liste ; les entrées du suivi le mentionnant sont conservées."""
    with connect_db() as db:
        cursor = db.execute(
            "DELETE FROM health_practitioners WHERE id=? AND active=1", (practitioner_id,)
        )
        if not cursor.rowcount:
            return jsonify(error="Praticien introuvable."), 404
    return jsonify(ok=True)


HEALTH_RECORD_COLUMNS = ("member_id", "kind", "title", "start_date", "end_date", "status",
                         "practitioner_id", "diagnosis", "treatment", "notes")


def _health_record_payload(data: dict) -> dict:
    member_id = _optional_id(data.get("member_id"), "Le membre choisi n’est pas valide.")
    if member_id is None:
        raise ValueError("Choisissez le membre concerné par cette entrée médicale.")
    kind = clean_text(data.get("kind"), 40) or "Pathologie"
    if kind not in HEALTH_RECORD_KINDS:
        raise ValueError("Choisissez un type d’entrée médicale valide.")
    title = clean_text(data.get("title"), 160)
    if not title:
        raise ValueError("Indiquez l’intitulé (pathologie, maladie, traitement, examen…).")
    start_date = _social_date(data.get("start_date"), "date de début")
    end_date = _social_date(data.get("end_date"), "date de fin")
    if end_date and not start_date:
        raise ValueError("Indiquez la date de début avant la date de fin.")
    if start_date and end_date and end_date < start_date:
        raise ValueError("La date de fin ne peut pas précéder la date de début.")
    status = clean_text(data.get("status"), 20) or "En cours"
    if status not in HEALTH_RECORD_STATUSES:
        raise ValueError("Choisissez le statut du suivi (en cours ou terminé).")
    practitioner_id = _optional_id(data.get("practitioner_id"), "Le praticien choisi n’est pas valide.")
    diagnosis = clean_text(data.get("diagnosis"), 1000)
    treatment = clean_text(data.get("treatment"), 1000)
    notes = clean_text(data.get("notes"), 800)
    return {
        "member_id": member_id, "kind": kind, "title": title, "start_date": start_date,
        "end_date": end_date, "status": status, "practitioner_id": practitioner_id,
        "diagnosis": diagnosis, "treatment": treatment, "notes": notes,
    }


def _health_record_rows(db: sqlite3.Connection, member_id: int | None = None) -> list[dict]:
    query = """SELECT r.*, m.name AS member_name, p.name AS practitioner_name,
                      p.specialty AS practitioner_specialty
               FROM health_records r
               JOIN members m ON m.id = r.member_id
               LEFT JOIN health_practitioners p ON p.id = r.practitioner_id
               WHERE m.active=1"""
    params: tuple = ()
    if member_id is not None:
        query += " AND r.member_id=?"
        params = (member_id,)
    # Les entrées en cours d’abord, puis de la plus récente à la plus ancienne.
    query += " ORDER BY CASE WHEN r.status='En cours' THEN 0 ELSE 1 END, r.start_date DESC, r.id DESC"
    rows = []
    for row in db.execute(query, params).fetchall():
        item = dict(row)
        item["is_active"] = item.get("status") == "En cours"
        rows.append(item)
    return rows


@app.get("/api/health/records")
def list_health_records():
    raw_member = request.args.get("member_id", "")
    member_id = None
    if raw_member not in ("", None):
        try:
            member_id = int(raw_member)
        except (TypeError, ValueError):
            return jsonify(error="Le membre demandé n’est pas valide."), 400
    with connect_db() as db:
        return jsonify(_health_record_rows(db, member_id))


@app.post("/api/health/records")
def create_health_record():
    data = request.get_json(silent=True) or {}
    try:
        fields = _health_record_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if db.execute("SELECT 1 FROM members WHERE id=? AND active=1", (fields["member_id"],)).fetchone() is None:
            return jsonify(error="Membre introuvable."), 400
        if fields["practitioner_id"] is not None and db.execute(
            "SELECT 1 FROM health_practitioners WHERE id=? AND active=1", (fields["practitioner_id"],)
        ).fetchone() is None:
            return jsonify(error="Praticien introuvable."), 400
        columns = ", ".join(HEALTH_RECORD_COLUMNS)
        placeholders = ", ".join("?" for _ in HEALTH_RECORD_COLUMNS)
        cursor = db.execute(
            f"INSERT INTO health_records({columns}) VALUES({placeholders})",
            tuple(fields[column] for column in HEALTH_RECORD_COLUMNS),
        )
        record = next((row for row in _health_record_rows(db) if row["id"] == cursor.lastrowid), None)
    return jsonify(record), 201


@app.put("/api/health/records/<int:record_id>")
def update_health_record(record_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _health_record_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        existing = db.execute("SELECT id FROM health_records WHERE id=?", (record_id,)).fetchone()
        if existing is None:
            return jsonify(error="Entrée médicale introuvable."), 404
        if db.execute("SELECT 1 FROM members WHERE id=? AND active=1", (fields["member_id"],)).fetchone() is None:
            return jsonify(error="Membre introuvable."), 400
        if fields["practitioner_id"] is not None and db.execute(
            "SELECT 1 FROM health_practitioners WHERE id=? AND active=1", (fields["practitioner_id"],)
        ).fetchone() is None:
            return jsonify(error="Praticien introuvable."), 400
        assignments = ", ".join(f"{column}=?" for column in HEALTH_RECORD_COLUMNS)
        db.execute(
            f"UPDATE health_records SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (*(fields[column] for column in HEALTH_RECORD_COLUMNS), record_id),
        )
        record = next((row for row in _health_record_rows(db) if row["id"] == record_id), None)
    return jsonify(record or {"ok": True})


@app.delete("/api/health/records/<int:record_id>")
def delete_health_record(record_id: int):
    with connect_db() as db:
        cursor = db.execute("DELETE FROM health_records WHERE id=?", (record_id,))
        if not cursor.rowcount:
            return jsonify(error="Entrée médicale introuvable."), 404
    return jsonify(ok=True)


# ---------------------------------------------------------------------------
# Assurances : compagnies (assureur, courtier, agence…) et polices du foyer
# ---------------------------------------------------------------------------

def _frequency_monthly(amount: float, frequency: str, factors: dict) -> float:
    """Équivalent mensuel d’une prime ou d’un coût selon sa fréquence."""
    months = factors.get(frequency, 1.0)
    if months <= 0:
        return 0.0
    return round(float(amount or 0) / months, 2)


def _expense_categories_year(db: sqlite3.Connection, year: int) -> dict:
    """Dépenses réellement enregistrées par nature d’opération pour une année."""
    rows = db.execute(
        "SELECT a.category, SUM(a.amount) AS total FROM transactions t "
        "JOIN allocations a ON a.transaction_id = t.id "
        "WHERE t.kind='expense' AND t.validated=1 AND substr(t.imputation_month, 1, 4)=? "
        "GROUP BY a.category ORDER BY total DESC",
        (str(year),),
    ).fetchall()
    return {row["category"]: round(float(row["total"] or 0), 2) for row in rows}


INSURANCE_COMPANY_COLUMNS = ("name", "company_type", "contact_name", "phone", "email",
                             "address", "website", "notes")


def _insurance_company_payload(data: dict) -> dict:
    name = clean_text(data.get("name"), 120)
    if not name:
        raise ValueError("Indiquez le nom de la compagnie, du courtier ou de l’agence.")
    company_type = clean_text(data.get("company_type"), 40) or "Assureur"
    if company_type not in INSURANCE_COMPANY_TYPES:
        raise ValueError("Choisissez le type de société (assureur, courtier, agence…).")
    email = clean_text(data.get("email"), 120)
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise ValueError("L’adresse e-mail de la société n’est pas valide.")
    return {
        "name": name, "company_type": company_type,
        "contact_name": clean_text(data.get("contact_name"), 120),
        "phone": clean_text(data.get("phone"), 40), "email": email,
        "address": clean_text(data.get("address"), 240),
        "website": clean_text(data.get("website"), 200),
        "notes": clean_text(data.get("notes"), 500),
    }


def _insurance_company_rows(db: sqlite3.Connection) -> list[dict]:
    rows = [dict(row) for row in db.execute(
        """SELECT c.*,
                  (SELECT COUNT(*) FROM insurance_policies p
                    WHERE p.active=1 AND (p.insurer_id = c.id OR p.broker_id = c.id)) AS policies_total
           FROM insurance_companies c WHERE c.active=1
           ORDER BY c.name COLLATE NOCASE, c.id"""
    ).fetchall()]
    return rows


@app.get("/api/insurance/companies")
def list_insurance_companies():
    with connect_db() as db:
        return jsonify(_insurance_company_rows(db))


@app.post("/api/insurance/companies")
def create_insurance_company():
    data = request.get_json(silent=True) or {}
    try:
        fields = _insurance_company_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        columns = ", ".join(INSURANCE_COMPANY_COLUMNS)
        placeholders = ", ".join("?" for _ in INSURANCE_COMPANY_COLUMNS)
        cursor = db.execute(
            f"INSERT INTO insurance_companies({columns}) VALUES({placeholders})",
            tuple(fields[column] for column in INSURANCE_COMPANY_COLUMNS),
        )
        record = next((row for row in _insurance_company_rows(db) if row["id"] == cursor.lastrowid), None)
    return jsonify(record), 201


@app.put("/api/insurance/companies/<int:company_id>")
def update_insurance_company(company_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _insurance_company_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if db.execute("SELECT 1 FROM insurance_companies WHERE id=? AND active=1", (company_id,)).fetchone() is None:
            return jsonify(error="Société d’assurance introuvable."), 404
        assignments = ", ".join(f"{column}=?" for column in INSURANCE_COMPANY_COLUMNS)
        db.execute(
            f"UPDATE insurance_companies SET {assignments} WHERE id=?",
            (*(fields[column] for column in INSURANCE_COMPANY_COLUMNS), company_id),
        )
        record = next((row for row in _insurance_company_rows(db) if row["id"] == company_id), None)
    return jsonify(record or {"ok": True})


@app.delete("/api/insurance/companies/<int:company_id>")
def delete_insurance_company(company_id: int):
    """Retire une société de l’annuaire ; les polices qui la référencent sont conservées."""
    with connect_db() as db:
        cursor = db.execute("DELETE FROM insurance_companies WHERE id=? AND active=1", (company_id,))
        if not cursor.rowcount:
            return jsonify(error="Société d’assurance introuvable."), 404
    return jsonify(ok=True)


INSURANCE_POLICY_COLUMNS = (
    "label", "policy_type", "policy_number", "member_id", "insurer_id", "broker_id",
    "holder_name", "start_date", "end_date", "premium", "frequency", "payment_day",
    "coverage", "category", "status", "notes",
)


def _insurance_policy_payload(data: dict) -> dict:
    label = clean_text(data.get("label"), 140)
    if not label:
        raise ValueError("Indiquez l’intitulé de la police (ex. « Habitation familiale »).")
    policy_type = clean_text(data.get("policy_type"), 60) or "Autre"
    if policy_type not in INSURANCE_POLICY_TYPES:
        raise ValueError("Choisissez un type de police dans la liste proposée.")
    start_date = _social_date(data.get("start_date"), "date de souscription")
    end_date = _social_date(data.get("end_date"), "date de fin")
    if start_date and end_date and end_date < start_date:
        raise ValueError("La date de fin ne peut pas précéder la date de début.")
    frequency = clean_text(data.get("frequency"), 20) or "Mensuel"
    if frequency not in INSURANCE_FREQUENCIES:
        raise ValueError("Choisissez la fréquence de paiement de la prime.")
    raw_day = data.get("payment_day")
    if raw_day in (None, ""):
        payment_day = 1
    elif isinstance(raw_day, bool):
        raise ValueError("Le jour de paiement doit être compris entre 1 et 31.")
    else:
        try:
            payment_day = int(raw_day)
        except (TypeError, ValueError):
            raise ValueError("Le jour de paiement doit être compris entre 1 et 31.")
        if not 1 <= payment_day <= 31:
            raise ValueError("Le jour de paiement doit être compris entre 1 et 31.")
    status = clean_text(data.get("status"), 20) or "Active"
    if status not in INSURANCE_STATUSES:
        raise ValueError("Choisissez un statut valide (active, suspendue, résiliée ou échue).")
    return {
        "label": label, "policy_type": policy_type,
        "policy_number": clean_text(data.get("policy_number"), 80),
        "member_id": _optional_id(data.get("member_id"), "Le membre choisi n’est pas valide."),
        "insurer_id": _optional_id(data.get("insurer_id"), "La compagnie d’assurance choisie n’est pas valide."),
        "broker_id": _optional_id(data.get("broker_id"), "Le courtier choisi n’est pas valide."),
        "holder_name": clean_text(data.get("holder_name"), 140),
        "start_date": start_date, "end_date": end_date,
        "premium": _social_amount(data.get("premium"), "prime"),
        "frequency": frequency, "payment_day": payment_day,
        "coverage": clean_text(data.get("coverage"), 800),
        "category": clean_text(data.get("category"), 60),
        "status": status, "notes": clean_text(data.get("notes"), 600),
    }


def _policy_history_rows(db: sqlite3.Connection, policy_id: int | None = None) -> list[dict]:
    query = "SELECT * FROM insurance_policy_history"
    params: tuple = ()
    if policy_id is not None:
        query += " WHERE policy_id=?"
        params = (policy_id,)
    query += " ORDER BY date DESC, id DESC"
    return [dict(row) for row in db.execute(query, params).fetchall()]


def _insurance_policy_rows(db: sqlite3.Connection) -> list[dict]:
    rows = []
    for row in db.execute(
        """SELECT p.*, m.name AS member_name,
                  ic.name AS insurer_name, ic.company_type AS insurer_type,
                  bc.name AS broker_name, bc.company_type AS broker_type
           FROM insurance_policies p
           LEFT JOIN members m ON m.id = p.member_id
           LEFT JOIN insurance_companies ic ON ic.id = p.insurer_id
           LEFT JOIN insurance_companies bc ON bc.id = p.broker_id
           WHERE p.active=1
           ORDER BY CASE WHEN p.status='Active' THEN 0 ELSE 1 END, p.label COLLATE NOCASE, p.id"""
    ).fetchall():
        item = dict(row)
        item["premium"] = round(float(item.get("premium") or 0), 2)
        item["monthly_equivalent"] = _frequency_monthly(item["premium"], item.get("frequency") or "Mensuel",
                                                       INSURANCE_FREQUENCY_MONTHS)
        item["annual_equivalent"] = round(item["monthly_equivalent"] * 12, 2)
        item["is_active"] = item.get("status") == "Active"
        rows.append(item)
    histories: dict[int, list[dict]] = {}
    for entry in _policy_history_rows(db):
        histories.setdefault(entry["policy_id"], []).append(entry)
    for item in rows:
        item["history"] = histories.get(item["id"], [])
    return rows


@app.get("/api/insurance/policies")
def list_insurance_policies():
    with connect_db() as db:
        return jsonify(_insurance_policy_rows(db))


@app.post("/api/insurance/policies")
def create_insurance_policy():
    data = request.get_json(silent=True) or {}
    try:
        fields = _insurance_policy_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if fields["member_id"] is not None and db.execute(
            "SELECT 1 FROM members WHERE id=? AND active=1", (fields["member_id"],)
        ).fetchone() is None:
            return jsonify(error="Le membre choisi pour cette police est introuvable."), 400
        for key, label in (("insurer_id", "La compagnie d’assurance"), ("broker_id", "Le courtier")):
            if fields[key] is not None and db.execute(
                "SELECT 1 FROM insurance_companies WHERE id=? AND active=1", (fields[key],)
            ).fetchone() is None:
                return jsonify(error=f"{label} choisie est introuvable."), 400
        columns = ", ".join(INSURANCE_POLICY_COLUMNS)
        placeholders = ", ".join("?" for _ in INSURANCE_POLICY_COLUMNS)
        cursor = db.execute(
            f"INSERT INTO insurance_policies({columns}) VALUES({placeholders})",
            tuple(fields[column] for column in INSURANCE_POLICY_COLUMNS),
        )
        record = next((row for row in _insurance_policy_rows(db) if row["id"] == cursor.lastrowid), None)
    return jsonify(record), 201


@app.put("/api/insurance/policies/<int:policy_id>")
def update_insurance_policy(policy_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _insurance_policy_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if db.execute("SELECT 1 FROM insurance_policies WHERE id=? AND active=1", (policy_id,)).fetchone() is None:
            return jsonify(error="Police introuvable."), 404
        if fields["member_id"] is not None and db.execute(
            "SELECT 1 FROM members WHERE id=? AND active=1", (fields["member_id"],)
        ).fetchone() is None:
            return jsonify(error="Le membre choisi pour cette police est introuvable."), 400
        for key, label in (("insurer_id", "La compagnie d’assurance"), ("broker_id", "Le courtier")):
            if fields[key] is not None and db.execute(
                "SELECT 1 FROM insurance_companies WHERE id=? AND active=1", (fields[key],)
            ).fetchone() is None:
                return jsonify(error=f"{label} choisie est introuvable."), 400
        assignments = ", ".join(f"{column}=?" for column in INSURANCE_POLICY_COLUMNS)
        db.execute(
            f"UPDATE insurance_policies SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (*(fields[column] for column in INSURANCE_POLICY_COLUMNS), policy_id),
        )
        record = next((row for row in _insurance_policy_rows(db) if row["id"] == policy_id), None)
    return jsonify(record or {"ok": True})


@app.delete("/api/insurance/policies/<int:policy_id>")
def delete_insurance_policy(policy_id: int):
    with connect_db() as db:
        cursor = db.execute("DELETE FROM insurance_policies WHERE id=? AND active=1", (policy_id,))
        if not cursor.rowcount:
            return jsonify(error="Police introuvable."), 404
    return jsonify(ok=True)


def _insurance_history_payload(data: dict) -> dict:
    date_value = _social_date(data.get("date"), "date de l’évènement")
    if not date_value:
        raise ValueError("Indiquez la date de l’évènement du contrat.")
    event = clean_text(data.get("event"), 40) or "Avenant"
    if event not in INSURANCE_HISTORY_KINDS:
        raise ValueError("Choisissez un type d’évènement (avenant, renouvellement, sinistre…).")
    return {
        "date": date_value, "event": event,
        "premium": _social_amount(data.get("premium"), "prime"),
        "note": clean_text(data.get("note"), 600),
    }


@app.post("/api/insurance/policies/<int:policy_id>/history")
def create_insurance_history(policy_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _insurance_history_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if db.execute("SELECT 1 FROM insurance_policies WHERE id=? AND active=1", (policy_id,)).fetchone() is None:
            return jsonify(error="Police introuvable."), 404
        cursor = db.execute(
            "INSERT INTO insurance_policy_history(policy_id, date, event, premium, note) VALUES(?, ?, ?, ?, ?)",
            (policy_id, fields["date"], fields["event"], fields["premium"], fields["note"]),
        )
        record = next((row for row in _insurance_policy_rows(db) if row["id"] == policy_id), None)
        history = next((item for item in (record or {}).get("history", []) if item["id"] == cursor.lastrowid), None)
    return jsonify({"policy": record, "history": history}), 201


@app.put("/api/insurance/policy-history/<int:history_id>")
def update_insurance_history(history_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _insurance_history_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        existing = db.execute("SELECT policy_id FROM insurance_policy_history WHERE id=?", (history_id,)).fetchone()
        if existing is None:
            return jsonify(error="Évènement du contrat introuvable."), 404
        db.execute(
            "UPDATE insurance_policy_history SET date=?, event=?, premium=?, note=? WHERE id=?",
            (fields["date"], fields["event"], fields["premium"], fields["note"], history_id),
        )
        record = next((row for row in _insurance_policy_rows(db) if row["id"] == existing["policy_id"]), None)
    return jsonify(record or {"ok": True})


@app.delete("/api/insurance/policy-history/<int:history_id>")
def delete_insurance_history(history_id: int):
    with connect_db() as db:
        existing = db.execute("SELECT policy_id FROM insurance_policy_history WHERE id=?", (history_id,)).fetchone()
        if existing is None:
            return jsonify(error="Évènement du contrat introuvable."), 404
        db.execute("DELETE FROM insurance_policy_history WHERE id=?", (history_id,))
        record = next((row for row in _insurance_policy_rows(db) if row["id"] == existing["policy_id"]), None)
    return jsonify(record or {"ok": True})


@app.get("/api/insurance/overview")
def insurance_overview():
    """Vue « hélicoptère » : primes mensuelles par type et par membre, dépenses réellement enregistrées."""
    year = request.args.get("year", str(date.today().year), type=int)
    with connect_db() as db:
        policies = _insurance_policy_rows(db)
        companies = _insurance_company_rows(db)
        expense_categories = _expense_categories_year(db, year)
    active = [item for item in policies if item.get("status") == "Active"]
    monthly_total = round(sum(item["monthly_equivalent"] for item in active), 2)
    by_type: dict[str, dict] = {}
    by_member: dict[str, dict] = {}
    for item in active:
        type_key = item.get("policy_type") or "Autre"
        bucket = by_type.setdefault(type_key, {"label": type_key, "monthly": 0.0, "count": 0})
        bucket["monthly"] = round(bucket["monthly"] + item["monthly_equivalent"], 2)
        bucket["count"] += 1
        member_key = item.get("member_name") or "Ménage"
        member_bucket = by_member.setdefault(member_key, {"label": member_key, "monthly": 0.0, "count": 0})
        member_bucket["monthly"] = round(member_bucket["monthly"] + item["monthly_equivalent"], 2)
        member_bucket["count"] += 1
    return jsonify({
        "year": year,
        "policies": len(policies),
        "active": len(active),
        "monthly_total": monthly_total,
        "annual_total": round(monthly_total * 12, 2),
        "by_type": sorted(by_type.values(), key=lambda item: (-item["monthly"], item["label"])),
        "by_member": sorted(by_member.values(), key=lambda item: (-item["monthly"], item["label"])),
        "expense_categories": expense_categories,
        "companies": len(companies),
    })


# ---------------------------------------------------------------------------
# Loisirs & activités : abonnements, cartes de fidélité, cours et activités
# ---------------------------------------------------------------------------

LEISURE_COLUMNS = (
    "label", "category", "kind", "member_id", "provider", "place", "address", "phone",
    "website", "start_date", "end_date", "cost", "frequency", "budget", "category_expense",
    "status", "notes",
)


def _leisure_payload(data: dict) -> dict:
    label = clean_text(data.get("label"), 140)
    if not label:
        raise ValueError("Indiquez l’intitulé de l’activité ou de l’abonnement.")
    category = clean_text(data.get("category"), 40) or "Autre"
    if category not in LEISURE_CATEGORIES:
        raise ValueError("Choisissez une catégorie d’activité dans la liste proposée.")
    kind = clean_text(data.get("kind"), 40) or "Abonnement"
    if kind not in LEISURE_KINDS:
        raise ValueError("Choisissez un type (abonnement, carte de fidélité, cours…).")
    frequency = clean_text(data.get("frequency"), 20) or "Mensuel"
    if frequency not in LEISURE_FREQUENCIES:
        raise ValueError("Choisissez la fréquence de paiement.")
    status = clean_text(data.get("status"), 20) or "Actif"
    if status not in LEISURE_STATUSES:
        raise ValueError("Choisissez un statut valide (actif, en pause, terminé ou résilié).")
    start_date = _social_date(data.get("start_date"), "date de début")
    end_date = _social_date(data.get("end_date"), "date de fin")
    if start_date and end_date and end_date < start_date:
        raise ValueError("La date de fin ne peut pas précéder la date de début.")
    return {
        "label": label, "category": category, "kind": kind,
        "member_id": _optional_id(data.get("member_id"), "Le membre choisi n’est pas valide."),
        "provider": clean_text(data.get("provider"), 140),
        "place": clean_text(data.get("place"), 160),
        "address": clean_text(data.get("address"), 240),
        "phone": clean_text(data.get("phone"), 40),
        "website": clean_text(data.get("website"), 200),
        "start_date": start_date, "end_date": end_date,
        "cost": _social_amount(data.get("cost"), "coût"),
        "frequency": frequency,
        "budget": _social_amount(data.get("budget"), "budget consacré"),
        "category_expense": clean_text(data.get("category_expense"), 60),
        "status": status, "notes": clean_text(data.get("notes"), 600),
    }


def _leisure_history_rows(db: sqlite3.Connection, activity_id: int | None = None) -> list[dict]:
    query = "SELECT * FROM leisure_history"
    params: tuple = ()
    if activity_id is not None:
        query += " WHERE activity_id=?"
        params = (activity_id,)
    query += " ORDER BY date DESC, id DESC"
    return [dict(row) for row in db.execute(query, params).fetchall()]


def _leisure_rows(db: sqlite3.Connection) -> list[dict]:
    rows = []
    for row in db.execute(
        """SELECT l.*, m.name AS member_name FROM leisure_activities l
           LEFT JOIN members m ON m.id = l.member_id
           WHERE l.active=1
           ORDER BY CASE WHEN l.status='Actif' THEN 0 ELSE 1 END, l.label COLLATE NOCASE, l.id"""
    ).fetchall():
        item = dict(row)
        item["cost"] = round(float(item.get("cost") or 0), 2)
        item["budget"] = round(float(item.get("budget") or 0), 2)
        item["monthly_equivalent"] = _frequency_monthly(item["cost"], item.get("frequency") or "Mensuel",
                                                       LEISURE_FREQUENCY_MONTHS)
        item["annual_equivalent"] = round(item["monthly_equivalent"] * 12, 2)
        item["is_active"] = item.get("status") == "Actif"
        rows.append(item)
    histories: dict[int, list[dict]] = {}
    for entry in _leisure_history_rows(db):
        histories.setdefault(entry["activity_id"], []).append(entry)
    for item in rows:
        item["history"] = histories.get(item["id"], [])
    return rows


@app.get("/api/leisures")
def list_leisures():
    with connect_db() as db:
        return jsonify(_leisure_rows(db))


@app.post("/api/leisures")
def create_leisure():
    data = request.get_json(silent=True) or {}
    try:
        fields = _leisure_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if fields["member_id"] is not None and db.execute(
            "SELECT 1 FROM members WHERE id=? AND active=1", (fields["member_id"],)
        ).fetchone() is None:
            return jsonify(error="Le membre choisi pour cette activité est introuvable."), 400
        columns = ", ".join(LEISURE_COLUMNS)
        placeholders = ", ".join("?" for _ in LEISURE_COLUMNS)
        cursor = db.execute(
            f"INSERT INTO leisure_activities({columns}) VALUES({placeholders})",
            tuple(fields[column] for column in LEISURE_COLUMNS),
        )
        record = next((row for row in _leisure_rows(db) if row["id"] == cursor.lastrowid), None)
    return jsonify(record), 201


@app.put("/api/leisures/<int:activity_id>")
def update_leisure(activity_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _leisure_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if db.execute("SELECT 1 FROM leisure_activities WHERE id=? AND active=1", (activity_id,)).fetchone() is None:
            return jsonify(error="Activité introuvable."), 404
        if fields["member_id"] is not None and db.execute(
            "SELECT 1 FROM members WHERE id=? AND active=1", (fields["member_id"],)
        ).fetchone() is None:
            return jsonify(error="Le membre choisi pour cette activité est introuvable."), 400
        assignments = ", ".join(f"{column}=?" for column in LEISURE_COLUMNS)
        db.execute(
            f"UPDATE leisure_activities SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (*(fields[column] for column in LEISURE_COLUMNS), activity_id),
        )
        record = next((row for row in _leisure_rows(db) if row["id"] == activity_id), None)
    return jsonify(record or {"ok": True})


@app.delete("/api/leisures/<int:activity_id>")
def delete_leisure(activity_id: int):
    with connect_db() as db:
        cursor = db.execute("DELETE FROM leisure_activities WHERE id=? AND active=1", (activity_id,))
        if not cursor.rowcount:
            return jsonify(error="Activité introuvable."), 404
    return jsonify(ok=True)


def _leisure_history_payload(data: dict) -> dict:
    date_value = _social_date(data.get("date"), "date de l’évènement")
    if not date_value:
        raise ValueError("Indiquez la date de l’évènement de l’activité.")
    event = clean_text(data.get("event"), 40) or "Renouvellement"
    if event not in LEISURE_HISTORY_KINDS:
        raise ValueError("Choisissez un type d’évènement (inscription, renouvellement, tarif…).")
    return {
        "date": date_value, "event": event,
        "amount": _social_amount(data.get("amount"), "montant"),
        "note": clean_text(data.get("note"), 600),
    }


@app.post("/api/leisures/<int:activity_id>/history")
def create_leisure_history(activity_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _leisure_history_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if db.execute("SELECT 1 FROM leisure_activities WHERE id=? AND active=1", (activity_id,)).fetchone() is None:
            return jsonify(error="Activité introuvable."), 404
        cursor = db.execute(
            "INSERT INTO leisure_history(activity_id, date, event, amount, note) VALUES(?, ?, ?, ?, ?)",
            (activity_id, fields["date"], fields["event"], fields["amount"], fields["note"]),
        )
        record = next((row for row in _leisure_rows(db) if row["id"] == activity_id), None)
        history = next((item for item in (record or {}).get("history", []) if item["id"] == cursor.lastrowid), None)
    return jsonify({"activity": record, "history": history}), 201


@app.put("/api/leisure-history/<int:history_id>")
def update_leisure_history(history_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _leisure_history_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        existing = db.execute("SELECT activity_id FROM leisure_history WHERE id=?", (history_id,)).fetchone()
        if existing is None:
            return jsonify(error="Évènement de l’activité introuvable."), 404
        db.execute(
            "UPDATE leisure_history SET date=?, event=?, amount=?, note=? WHERE id=?",
            (fields["date"], fields["event"], fields["amount"], fields["note"], history_id),
        )
        record = next((row for row in _leisure_rows(db) if row["id"] == existing["activity_id"]), None)
    return jsonify(record or {"ok": True})


@app.delete("/api/leisure-history/<int:history_id>")
def delete_leisure_history(history_id: int):
    with connect_db() as db:
        existing = db.execute("SELECT activity_id FROM leisure_history WHERE id=?", (history_id,)).fetchone()
        if existing is None:
            return jsonify(error="Évènement de l’activité introuvable."), 404
        db.execute("DELETE FROM leisure_history WHERE id=?", (history_id,))
        record = next((row for row in _leisure_rows(db) if row["id"] == existing["activity_id"]), None)
    return jsonify(record or {"ok": True})


@app.get("/api/leisures/overview")
def leisure_overview():
    """Vue d’ensemble des loisirs : coût mensuel, budget annuel et dépenses réellement enregistrées."""
    year = request.args.get("year", str(date.today().year), type=int)
    with connect_db() as db:
        activities = _leisure_rows(db)
        expense_categories = _expense_categories_year(db, year)
    active = [item for item in activities if item.get("status") == "Actif"]
    monthly_total = round(sum(item["monthly_equivalent"] for item in active), 2)
    by_category: dict[str, dict] = {}
    by_member: dict[str, dict] = {}
    for item in active:
        category_key = item.get("category") or "Autre"
        bucket = by_category.setdefault(category_key, {"label": category_key, "monthly": 0.0, "count": 0})
        bucket["monthly"] = round(bucket["monthly"] + item["monthly_equivalent"], 2)
        bucket["count"] += 1
        member_key = item.get("member_name") or "Ménage"
        member_bucket = by_member.setdefault(member_key, {"label": member_key, "monthly": 0.0, "count": 0})
        member_bucket["monthly"] = round(member_bucket["monthly"] + item["monthly_equivalent"], 2)
        member_bucket["count"] += 1
    return jsonify({
        "year": year,
        "activities": len(activities),
        "active": len(active),
        "monthly_total": monthly_total,
        "annual_total": round(monthly_total * 12, 2),
        "budget_total": round(sum(item["budget"] for item in active), 2),
        "by_category": sorted(by_category.values(), key=lambda item: (-item["monthly"], item["label"])),
        "by_member": sorted(by_member.values(), key=lambda item: (-item["monthly"], item["label"])),
        "expense_categories": expense_categories,
    })


# ---------------------------------------------------------------------------
# Vie du foyer : évènements marquants et départ d’un membre
# ---------------------------------------------------------------------------

HOUSEHOLD_EVENT_COLUMNS = ("date", "kind", "title", "member_id", "member_name", "mood", "note")


def _household_event_payload(data: dict) -> dict:
    date_value = _social_date(data.get("date"), "date de l’évènement")
    if not date_value:
        raise ValueError("Indiquez la date de l’évènement.")
    kind = clean_text(data.get("kind"), 40) or "Autre"
    if kind not in HOUSEHOLD_EVENT_KINDS:
        raise ValueError("Choisissez un type d’évènement (arrivée, naissance, mariage, départ, décès…).")
    title = clean_text(data.get("title"), 160)
    if not title:
        raise ValueError("Indiquez l’intitulé de l’évènement.")
    mood = clean_text(data.get("mood"), 20) or "neutre"
    if mood not in HOUSEHOLD_EVENT_MOODS:
        raise ValueError("Choisissez le ton de l’évènement (heureux, neutre ou triste).")
    return {
        "date": date_value, "kind": kind, "title": title,
        "member_id": _optional_id(data.get("member_id"), "Le membre choisi n’est pas valide."),
        "member_name": clean_text(data.get("member_name"), 120),
        "mood": mood, "note": clean_text(data.get("note"), 800),
    }


def _household_event_rows(db: sqlite3.Connection) -> list[dict]:
    rows = []
    for row in db.execute(
        """SELECT e.*, m.name AS linked_member_name FROM household_events e
           LEFT JOIN members m ON m.id = e.member_id
           ORDER BY e.date DESC, e.id DESC"""
    ).fetchall():
        item = dict(row)
        if not item.get("member_name") and item.get("linked_member_name"):
            item["member_name"] = item["linked_member_name"]
        rows.append(item)
    return rows


@app.get("/api/household-events")
def list_household_events():
    with connect_db() as db:
        return jsonify(_household_event_rows(db))


@app.post("/api/household-events")
def create_household_event():
    data = request.get_json(silent=True) or {}
    try:
        fields = _household_event_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if fields["member_id"] is not None:
            member = db.execute("SELECT name FROM members WHERE id=?", (fields["member_id"],)).fetchone()
            if member is None:
                return jsonify(error="Membre introuvable."), 400
            if not fields["member_name"]:
                fields["member_name"] = member["name"]
        placeholders = ", ".join("?" for _ in HOUSEHOLD_EVENT_COLUMNS)
        cursor = db.execute(
            f"INSERT INTO household_events({', '.join(HOUSEHOLD_EVENT_COLUMNS)}) VALUES({placeholders})",
            tuple(fields[column] for column in HOUSEHOLD_EVENT_COLUMNS),
        )
        record = next((row for row in _household_event_rows(db) if row["id"] == cursor.lastrowid), None)
    return jsonify(record), 201


@app.put("/api/household-events/<int:event_id>")
def update_household_event(event_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _household_event_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        if db.execute("SELECT 1 FROM household_events WHERE id=?", (event_id,)).fetchone() is None:
            return jsonify(error="Évènement introuvable."), 404
        if fields["member_id"] is not None:
            member = db.execute("SELECT name FROM members WHERE id=?", (fields["member_id"],)).fetchone()
            if member is None:
                return jsonify(error="Membre introuvable."), 400
            if not fields["member_name"]:
                fields["member_name"] = member["name"]
        assignments = ", ".join(f"{column}=?" for column in HOUSEHOLD_EVENT_COLUMNS)
        db.execute(
            f"UPDATE household_events SET {assignments} WHERE id=?",
            (*(fields[column] for column in HOUSEHOLD_EVENT_COLUMNS), event_id),
        )
        record = next((row for row in _household_event_rows(db) if row["id"] == event_id), None)
    return jsonify(record or {"ok": True})


@app.delete("/api/household-events/<int:event_id>")
def delete_household_event(event_id: int):
    with connect_db() as db:
        cursor = db.execute("DELETE FROM household_events WHERE id=?", (event_id,))
        if not cursor.rowcount:
            return jsonify(error="Évènement introuvable."), 404
    return jsonify(ok=True)


def _archive_member_assets(db: sqlite3.Connection, member_id: int) -> None:
    """Archivage des comptes et sortie des copropriétés d’un membre qui quitte le foyer."""
    db.execute("UPDATE savings_accounts SET active=0 WHERE member_id=?", (member_id,))
    owned_ids = [
        row["property_id"]
        for row in db.execute(
            "SELECT DISTINCT property_id FROM property_owners WHERE member_id=?", (member_id,)
        )
    ]
    legacy_ids = [
        row["id"]
        for row in db.execute("SELECT id FROM properties WHERE member_id=? AND active=1", (member_id,))
        if row["id"] not in owned_ids
    ]
    for property_id in set(owned_ids + legacy_ids):
        db.execute("DELETE FROM property_owners WHERE property_id=? AND member_id=?", (property_id, member_id))
        remaining = db.execute(
            """SELECT o.member_id FROM property_owners o
               JOIN members m ON m.id = o.member_id
               WHERE o.property_id=? AND m.active=1 ORDER BY o.id""",
            (property_id,),
        ).fetchall()
        if remaining:
            db.execute("UPDATE properties SET member_id=? WHERE id=?", (remaining[0]["member_id"], property_id))
        else:
            db.execute("UPDATE properties SET active=0 WHERE id=?", (property_id,))
    _normalize_default_operations_account(db)


@app.post("/api/members/<int:member_id>/departure")
def member_departure(member_id: int):
    """Fait quitter un membre du foyer : archive ses comptes et conserve la trace de l’évènement."""
    data = request.get_json(silent=True) or {}
    date_value = _social_date(data.get("date"), "date du départ")
    if not date_value:
        return jsonify(error="Indiquez la date du départ."), 400
    kind = clean_text(data.get("kind"), 40) or "Départ volontaire"
    if kind not in HOUSEHOLD_DEPARTURE_KINDS:
        return jsonify(error="Choisissez le motif du départ (départ, études, séparation, décès…)."), 400
    note = clean_text(data.get("note"), 800)
    with connect_db() as db:
        row = db.execute("SELECT * FROM members WHERE id=? AND active=1", (member_id,)).fetchone()
        if row is None:
            return jsonify(error="Membre introuvable."), 404
        db.execute(
            "UPDATE members SET active=0, departed_at=?, departure_kind=?, departure_note=? WHERE id=?",
            (date_value, kind, note, member_id),
        )
        _archive_member_assets(db, member_id)
        event_kind = "Décès" if kind == "Décès" else ("Séparation" if kind == "Séparation" else "Départ")
        cursor = db.execute(
            "INSERT INTO household_events(date, kind, title, member_id, member_name, mood, note) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            (date_value, event_kind, f"{kind} — {row['name']}", member_id, row["name"],
             HOUSEHOLD_DEPARTURE_KINDS[kind], note),
        )
        member = db.execute("SELECT * FROM members WHERE id=?", (member_id,)).fetchone()
        record = _member_record(db, member)
        _audit(db, "membres", "modification", "membre", member_id, row["name"],
               before=_audit_summary(row, _MEMBER_AUDIT_FIELDS),
               after={"active": 0, "departure_kind": kind,
                      "departed_at": date_value})
        event = next((item for item in _household_event_rows(db) if item["id"] == cursor.lastrowid), None)
    return jsonify({"member": record, "event": event, "ok": True})


@app.get("/api/savings")
def list_savings():
    with connect_db() as db:
        accounts = _active_savings_accounts(db)
    return jsonify(accounts)


@app.put("/api/savings/operations")
def set_operations_accounts():
    """Désigne le ou les comptes courants utilisés pour les opérations du ménage."""
    data = request.get_json(silent=True) or {}
    raw = data.get("ids", [])
    if not isinstance(raw, list):
        return jsonify(error="La sélection des comptes des opérations n’est pas valide."), 400
    ids: list[int] = []
    for item in raw:
        if isinstance(item, bool):
            return jsonify(error="La sélection des comptes des opérations n’est pas valide."), 400
        try:
            value = int(item)
        except (TypeError, ValueError):
            return jsonify(error="La sélection des comptes des opérations n’est pas valide."), 400
        if value not in ids:
            ids.append(value)
    explicit_default = "default_id" in data
    requested_default: int | None = None
    if explicit_default and data.get("default_id") not in (None, ""):
        if isinstance(data.get("default_id"), bool):
            return jsonify(error="Le compte proposé par défaut n’est pas valide."), 400
        try:
            requested_default = int(data.get("default_id"))
        except (TypeError, ValueError):
            return jsonify(error="Le compte proposé par défaut n’est pas valide."), 400
        if requested_default not in ids:
            return jsonify(error="Le compte proposé par défaut doit faire partie des comptes des opérations."), 400
    with connect_db() as db:
        current_ids = {row["id"] for row in db.execute(
            "SELECT id FROM savings_accounts WHERE active=1 AND account_type=?", (CURRENT_ACCOUNT_TYPE,)
        )}
        if not set(ids) <= current_ids:
            return jsonify(error="Seuls les comptes courants actifs peuvent servir aux opérations du ménage."), 400
        previous_default = None
        if ids:
            placeholders = ", ".join("?" for _ in ids)
            previous_default = db.execute(
                f"SELECT id FROM savings_accounts WHERE default_operations_account=1 AND id IN ({placeholders})",
                ids,
            ).fetchone()
        db.execute("UPDATE savings_accounts SET operations_account=0 WHERE account_type=?", (CURRENT_ACCOUNT_TYPE,))
        for savings_id in ids:
            db.execute("UPDATE savings_accounts SET operations_account=1 WHERE id=?", (savings_id,))
        db.execute("UPDATE savings_accounts SET default_operations_account=0 WHERE default_operations_account <> 0")
        if not ids:
            default_id = None
        elif explicit_default:
            default_id = requested_default if requested_default is not None else _preferred_operations_account_id(db, ids)
        elif previous_default is not None:
            default_id = previous_default["id"]
        else:
            default_id = _preferred_operations_account_id(db, ids)
        if default_id is not None:
            db.execute("UPDATE savings_accounts SET default_operations_account=1 WHERE id=?", (default_id,))
        _audit(db, "comptes", "modification", "comptes_operations", "",
               "Comptes des opérations",
               after={"ids": ids, "default_id": default_id})
    return jsonify(ok=True, ids=ids, default_id=default_id)


@app.put("/api/savings/order")
def reorder_savings():
    data = request.get_json(silent=True) or {}
    try:
        ids = _parse_order_ids(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        rows = db.execute("SELECT id, member_id FROM savings_accounts WHERE active=1").fetchall()
        owners = {row["id"]: row["member_id"] for row in rows}
        if set(ids) != set(owners):
            return jsonify(error="L’ordre des comptes ne correspond pas aux comptes actifs."), 400
        # Les positions sont recalculées par propriétaire, dans l’ordre fourni.
        compteurs: dict = {}
        for savings_id in ids:
            proprietaire = owners[savings_id]
            compteurs[proprietaire] = compteurs.get(proprietaire, 0) + 1
            db.execute(
                "UPDATE savings_accounts SET position=? WHERE id=?",
                (compteurs[proprietaire], savings_id),
            )
    return jsonify(ok=True, ids=ids)


def validate_savings_owner(db: sqlite3.Connection, member_id: int | None) -> str | None:
    if member_id is None:
        return None
    owner = db.execute("SELECT id FROM members WHERE id=? AND active=1", (member_id,)).fetchone()
    return None if owner else "Le membre sélectionné est introuvable."


def _active_savings_accounts(db: sqlite3.Connection) -> list[dict]:
    """Comptes actifs, dans l’ordre d’affichage de Mon ménage."""
    rows = db.execute(
        """SELECT s.id, s.name, s.bank, s.member_id, s.account_type, s.balance, s.target, s.invested, s.notes,
                  s.account_number, s.status, s.operations_account, s.default_operations_account,
                  m.name AS member_name
           FROM savings_accounts s
           LEFT JOIN members m ON m.id = s.member_id
           WHERE s.active = 1
           ORDER BY CASE WHEN s.member_id IS NULL THEN 0 ELSE 1 END,
                    COALESCE(m.name, '') COLLATE NOCASE,
                    s.position, s.name COLLATE NOCASE"""
    ).fetchall()
    return [dict(row) for row in rows]


def _savings_account_map(db: sqlite3.Connection) -> dict[int, dict]:
    """Index id → compte (y compris les comptes archivés, pour l’historique)."""
    rows = db.execute(
        """SELECT s.id, s.name, s.bank, s.account_type, s.member_id, m.name AS member_name
           FROM savings_accounts s LEFT JOIN members m ON m.id = s.member_id"""
    ).fetchall()
    return {row["id"]: dict(row) for row in rows}


def _operations_accounts(db: sqlite3.Connection) -> list[dict]:
    """Comptes courants désignés comme comptes des opérations du ménage."""
    rows = db.execute(
        """SELECT s.id, s.name, s.bank, s.member_id, s.balance, s.operations_account,
                  s.default_operations_account, m.name AS member_name
           FROM savings_accounts s
           LEFT JOIN members m ON m.id = s.member_id
           WHERE s.active = 1 AND s.account_type = ? AND s.operations_account = 1
           ORDER BY CASE WHEN s.member_id IS NULL THEN 0 ELSE 1 END,
                    COALESCE(m.name, '') COLLATE NOCASE,
                    s.position, s.name COLLATE NOCASE""",
        (CURRENT_ACCOUNT_TYPE,),
    ).fetchall()
    return [dict(row) for row in rows]


def _transaction_accounts(db: sqlite3.Connection) -> list[dict]:
    """Comptes proposés pour une opération : les comptes désignés du ménage,
    à défaut l’ensemble des comptes courants actifs."""
    designated = _operations_accounts(db)
    if designated:
        return designated
    rows = db.execute(
        """SELECT s.id, s.name, s.bank, s.member_id, s.balance, s.operations_account,
                  s.default_operations_account, m.name AS member_name
           FROM savings_accounts s
           LEFT JOIN members m ON m.id = s.member_id
           WHERE s.active = 1 AND s.account_type = ?
           ORDER BY CASE WHEN s.member_id IS NULL THEN 0 ELSE 1 END,
                    COALESCE(m.name, '') COLLATE NOCASE,
                    s.position, s.name COLLATE NOCASE""",
        (CURRENT_ACCOUNT_TYPE,),
    ).fetchall()
    return [dict(row) for row in rows]


def _operations_account_ids(db: sqlite3.Connection) -> set[int]:
    """Identifiants des comptes courants qui portent les opérations du ménage."""
    return {account["id"] for account in _transaction_accounts(db)}


def _transfer_effect(data: dict, account_ids: set[int]) -> str:
    """Effet d’un transfert vu des comptes des opérations du ménage.

    - « income » : le transfert alimente un compte des opérations depuis un autre
      compte (épargne, placements, compte d’un autre membre…) : c’est une recette
      pour le compte courant.
    - « expense » : le transfert quitte un compte des opérations vers un autre
      compte : c’est une dépense.
    - « » : transfert entre deux comptes des opérations (ou entre deux comptes hors
      opérations) : neutre, hors des totaux.
    """
    if data.get("kind") != "transfer":
        return ""
    source_in = data.get("account_id") in account_ids
    target_in = data.get("transfer_account_id") in account_ids
    if target_in and not source_in:
        return "income"
    if source_in and not target_in:
        return "expense"
    return ""


def _scoped_transfer_totals(db: sqlite3.Connection, account_ids: set[int], *, period_key: str | None = None,
                            start_key: str | None = None, end_key: str | None = None,
                            validated: int = 1) -> dict:
    """Transferts d’une période classés vus des comptes des opérations du ménage.

    Retourne les transferts comptés en recette (alimentation du compte courant), ceux
    comptés en dépense (sortie vers un autre compte) et les transferts neutres.
    """
    if period_key:
        clause, params = "imputation_month = ?", (period_key,)
    else:
        clause, params = "imputation_month BETWEEN ? AND ?", (start_key, end_key)
    rows = db.execute(
        f"SELECT date, imputation_month, amount, account_id, transfer_account_id, kind FROM transactions "
        f"WHERE {clause} AND kind = 'transfer' AND validated=?", (*params, validated),
    ).fetchall()
    income_items: list[dict] = []
    expense_items: list[dict] = []
    neutral_items: list[dict] = []
    for row in rows:
        item = {
            "date": row["date"] or "",
            "imputation_month": row["imputation_month"] or "",
            "amount": round(float(row["amount"] or 0), 2),
        }
        effect = _transfer_effect(dict(row), account_ids)
        if effect == "income":
            income_items.append(item)
        elif effect == "expense":
            expense_items.append(item)
        else:
            neutral_items.append(item)
    return {
        "income": income_items,
        "expense": expense_items,
        "neutral": neutral_items,
        "income_total": round(sum(item["amount"] for item in income_items), 2),
        "expense_total": round(sum(item["amount"] for item in expense_items), 2),
        "neutral_total": round(sum(item["amount"] for item in neutral_items), 2),
    }


def _operations_month_totals(db: sqlite3.Connection, year: int, month: int,
                             account_ids: set[int]) -> tuple[float, float, float]:
    """Recettes, dépenses et variation d’un mois pour les comptes des opérations.

    Même calcul que le bilan mensuel de l’écran Opérations : opérations validées
    (hors transferts) complétées des transferts comptés selon les comptes désignés.
    """
    period_key = f"{year}-{month:02d}"
    rows = db.execute(
        "SELECT kind, SUM(amount) AS total FROM transactions "
        "WHERE imputation_month = ? AND kind <> 'transfer' AND validated=1 GROUP BY kind",
        (period_key,),
    ).fetchall()
    values = {row["kind"]: round(row["total"] or 0, 2) for row in rows}
    transfers = _scoped_transfer_totals(db, account_ids, period_key=period_key)
    income = round(values.get("income", 0.0) + transfers["income_total"], 2)
    expense = round(values.get("expense", 0.0) + transfers["expense_total"], 2)
    return income, expense, round(income - expense, 2)


def _default_transaction_account_id(db: sqlite3.Connection) -> int | None:
    """Compte proposé par défaut : le compte marqué, sinon le premier de la liste."""
    accounts = _transaction_accounts(db)
    if not accounts:
        return None
    for account in accounts:
        if account.get("default_operations_account"):
            return account["id"]
    return accounts[0]["id"]


def _preferred_operations_account_id(db: sqlite3.Connection, ids: list[int]) -> int | None:
    """Parmi des comptes désignés, privilégie un compte personnel puis l’ordre d’affichage."""
    if not ids:
        return None
    placeholders = ", ".join("?" for _ in ids)
    row = db.execute(
        f"""SELECT s.id FROM savings_accounts s
            LEFT JOIN members m ON m.id = s.member_id
            WHERE s.id IN ({placeholders}) AND s.active = 1 AND s.account_type = ?
              AND s.operations_account = 1
            ORDER BY CASE WHEN s.member_id IS NULL THEN 1 ELSE 0 END,
                     COALESCE(m.name, '') COLLATE NOCASE,
                     s.position, s.name COLLATE NOCASE
            LIMIT 1""",
        (*ids, CURRENT_ACCOUNT_TYPE),
    ).fetchone()
    return row["id"] if row else None


def _normalize_default_operations_account(db: sqlite3.Connection) -> int | None:
    """Garantit qu’un seul compte désigné porte le drapeau « proposé par défaut »."""
    rows = db.execute(
        """SELECT s.id FROM savings_accounts s
           LEFT JOIN members m ON m.id = s.member_id
           WHERE s.active = 1 AND s.account_type = ? AND s.operations_account = 1
           ORDER BY CASE WHEN s.member_id IS NULL THEN 1 ELSE 0 END,
                    COALESCE(m.name, '') COLLATE NOCASE,
                    s.position, s.name COLLATE NOCASE""",
        (CURRENT_ACCOUNT_TYPE,),
    ).fetchall()
    designated = [row["id"] for row in rows]
    chosen: int | None = None
    if designated:
        placeholders = ", ".join("?" for _ in designated)
        current = db.execute(
            f"SELECT id FROM savings_accounts WHERE default_operations_account = 1 AND id IN ({placeholders})",
            designated,
        ).fetchone()
        if current:
            chosen = current["id"]
        else:
            chosen = designated[0]
    db.execute("UPDATE savings_accounts SET default_operations_account=0 WHERE default_operations_account <> 0")
    if chosen is not None:
        db.execute("UPDATE savings_accounts SET default_operations_account=1 WHERE id=?", (chosen,))
    return chosen


def _parse_account_id(value: object, message: str) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ValueError(message)
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(message)


def _resolve_transaction_account(db: sqlite3.Connection, data: dict, *, required: bool = False) -> int | None:
    """Valide le compte d’une opération (ou retient le compte proposé par défaut)."""
    accounts = _transaction_accounts(db)
    if data.get("account_id") in (None, ""):
        default_id = _default_transaction_account_id(db)
        if default_id is not None:
            return default_id
        if required:
            raise ValueError("Choisissez le compte courant du ménage concerné par l’opération.")
        return None
    account_id = _parse_account_id(data.get("account_id"), "Le compte choisi n’est pas valide.")
    allowed = {account["id"] for account in accounts}
    if account_id not in allowed:
        raise ValueError("Choisissez un compte des opérations du ménage.")
    return account_id


def _resolve_transfer_accounts(db: sqlite3.Connection, data: dict) -> tuple[int, int]:
    """Valide les deux comptes d’un transfert interne (source → destinataire)."""
    active = {row["id"] for row in db.execute("SELECT id FROM savings_accounts WHERE active=1")}
    from_id = _parse_account_id(data.get("account_id"), "Le compte source du transfert n’est pas valide.")
    to_id = _parse_account_id(data.get("transfer_account_id"), "Le compte destinataire du transfert n’est pas valide.")
    if from_id is None or to_id is None:
        raise ValueError("Choisissez le compte source et le compte destinataire du transfert.")
    if from_id not in active or to_id not in active:
        raise ValueError("Le compte choisi pour le transfert est introuvable.")
    if from_id == to_id:
        raise ValueError("Le compte source et le compte destinataire doivent être différents.")
    return from_id, to_id


def _apply_transfer_balances(db: sqlite3.Connection, from_account: int | None, to_account: int | None,
                             amount: object, *, sign: int = 1) -> None:
    """Débite le compte source et crédite le compte destinataire d’un transfert.

    `sign = 1` applique le transfert (source − montant, destinataire + montant) ;
    `sign = -1` l’annule (avant modification ou suppression). Seuls les comptes
    existants sont touchés ; une opération non validée (validated = 0) n’a pas
    d’effet tant qu’elle n’est pas confirmée.
    """
    if sign not in (1, -1):
        raise ValueError("Sens du transfert invalide.")
    try:
        delta = round(abs(float(amount or 0)) * sign, 2)
    except (TypeError, ValueError):
        return
    if delta == 0:
        return
    if from_account is not None:
        db.execute(
            "UPDATE savings_accounts SET balance = ROUND(COALESCE(balance, 0) - ?, 2) WHERE id = ?",
            (delta, from_account),
        )
    if to_account is not None:
        db.execute(
            "UPDATE savings_accounts SET balance = ROUND(COALESCE(balance, 0) + ?, 2) WHERE id = ?",
            (delta, to_account),
        )


def _resolve_recurring_account(db: sqlite3.Connection, data: dict) -> int | None:
    if "account_id" not in data:
        return _default_transaction_account_id(db)
    if data.get("account_id") in (None, ""):
        return _default_transaction_account_id(db)
    account_id = _parse_account_id(data.get("account_id"), "Le compte choisi n’est pas valide.")
    allowed = {account["id"] for account in _transaction_accounts(db)}
    if account_id not in allowed:
        raise ValueError("Choisissez un compte des opérations du ménage.")
    return account_id


@app.post("/api/savings")
def create_savings():
    data = request.get_json(silent=True) or {}
    try:
        fields = savings_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        owner_error = validate_savings_owner(db, fields["member_id"])
        if owner_error:
            return jsonify(error=owner_error), 400
        position = _next_savings_position(db, fields["member_id"], fields["account_type"])
        columns = (*SAVINGS_COLUMNS, "position")
        placeholders = ", ".join("?" for _ in columns)
        cursor = db.execute(
            f"INSERT INTO savings_accounts({', '.join(columns)}) VALUES({placeholders})",
            (*tuple(fields[column] for column in SAVINGS_COLUMNS), position),
        )
        _normalize_default_operations_account(db)
        row = db.execute("SELECT * FROM savings_accounts WHERE id=?", (cursor.lastrowid,)).fetchone()
        _audit(db, "comptes", "creation", "compte", row["id"], row["name"],
               after=_audit_summary(row, _ACCOUNT_AUDIT_FIELDS))
    return jsonify(dict(row)), 201


def _next_savings_position(db: sqlite3.Connection, member_id: int | None, account_type: str) -> int:
    """Position d’un nouveau compte : un compte courant sans équivalent pour le
    propriétaire se place en premier, les autres à la fin."""
    if member_id is None:
        clause, params = "member_id IS NULL", ()
    else:
        clause, params = "member_id = ?", (member_id,)
    stats = db.execute(
        f"SELECT MAX(position) AS maxi, MIN(position) AS mini, "
        f"SUM(CASE WHEN account_type = ? THEN 1 ELSE 0 END) AS courants "
        f"FROM savings_accounts WHERE active = 1 AND {clause}",
        (CURRENT_ACCOUNT_TYPE, *params),
    ).fetchone()
    if account_type == CURRENT_ACCOUNT_TYPE and not stats["courants"]:
        return (stats["mini"] if stats["mini"] is not None else 1) - 1
    return (stats["maxi"] or 0) + 1


@app.put("/api/savings/<int:savings_id>")
def update_savings(savings_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = savings_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        owner_error = validate_savings_owner(db, fields["member_id"])
        if owner_error:
            return jsonify(error=owner_error), 400
        assignments = ", ".join(f"{column}=?" for column in SAVINGS_COLUMNS)
        previous = db.execute(
            "SELECT * FROM savings_accounts WHERE id=? AND active=1", (savings_id,)
        ).fetchone()
        position_clause = ""
        position_values: tuple = ()
        if previous is not None and previous["member_id"] != fields["member_id"]:
            # Changement de propriétaire : le compte passe en fin de liste du nouveau propriétaire.
            position_clause = ", position=?"
            position_values = (_next_savings_position(db, fields["member_id"], "Épargne"),)
        cursor = db.execute(
            f"UPDATE savings_accounts SET {assignments}{position_clause} WHERE id=? AND active=1",
            (*tuple(fields[column] for column in SAVINGS_COLUMNS), *position_values, savings_id),
        )
        updated = cursor.rowcount
        if updated:
            _normalize_default_operations_account(db)
        row = db.execute("SELECT * FROM savings_accounts WHERE id=?", (savings_id,)).fetchone() if updated else None
        if updated and row is not None:
            _audit(db, "comptes", "modification", "compte", savings_id,
                   row["name"],
                   before=_audit_summary(previous, _ACCOUNT_AUDIT_FIELDS),
                   after=_audit_summary(row, _ACCOUNT_AUDIT_FIELDS))
    if not updated:
        return jsonify(error="Compte d’épargne introuvable."), 404
    return jsonify(dict(row))


@app.delete("/api/savings/<int:savings_id>")
def delete_savings(savings_id: int):
    with connect_db() as db:
        previous = db.execute(
            "SELECT * FROM savings_accounts WHERE id=? AND active=1", (savings_id,)
        ).fetchone()
        cursor = db.execute("UPDATE savings_accounts SET active=0 WHERE id=? AND active=1", (savings_id,))
        deleted = cursor.rowcount
        if deleted:
            _normalize_default_operations_account(db)
            _audit(db, "comptes", "suppression", "compte", savings_id,
                   previous["name"] if previous else "",
                   before=_audit_summary(previous, _ACCOUNT_AUDIT_FIELDS),
                   after={"active": 0})
    if not deleted:
        return jsonify(error="Compte d’épargne introuvable."), 404
    return jsonify(ok=True)


@app.post("/api/savings/<int:savings_id>/sync-balance")
def sync_savings_balance(savings_id: int):
    """Synchronise, à la demande, le solde d’un compte courant des opérations.

    Le solde du compte reçoit le solde du mois en cours calculé dans Opérations
    (montant sur compte + recettes − dépenses). La synchronisation n’est possible
    que si un seul compte porte les opérations du ménage : avec plusieurs comptes
    désignés, le bilan leur est commun et ne peut pas être attribué à l’un d’eux.
    """
    with connect_db() as db:
        account = db.execute(
            "SELECT * FROM savings_accounts WHERE id=? AND active=1", (savings_id,)
        ).fetchone()
        if account is None:
            return jsonify(error="Compte introuvable."), 404
        if account["account_type"] != CURRENT_ACCOUNT_TYPE or not account["operations_account"]:
            return jsonify(error="Seul un compte courant désigné pour les opérations du ménage peut être synchronisé."), 400
        designated = _operations_accounts(db)
        if len(designated) != 1 or designated[0]["id"] != savings_id:
            return jsonify(
                error="Plusieurs comptes portent les opérations du ménage : la synchronisation du solde est grisée. "
                      "Ne désignez qu’un seul compte des opérations pour l’utiliser."
            ), 400
        year_now, month_now = _current_period(db)
        income, expense, balance = _operations_month_totals(db, year_now, month_now, {account["id"]})
        opening_row = db.execute(
            "SELECT opening_balance FROM month_balances WHERE year=? AND month=?",
            (year_now, month_now),
        ).fetchone()
        opening = round(float(opening_row["opening_balance"] or 0), 2) if opening_row is not None else 0.0
        closing = round(opening + balance, 2)
        previous_balance = round(float(account["balance"] or 0), 2)
        db.execute("UPDATE savings_accounts SET balance=? WHERE id=?", (closing, savings_id))
        _audit(db, "comptes", "synchronisation", "compte", savings_id,
               account["name"], before={"balance": previous_balance},
               after={"balance": closing})
        db.commit()
        row = db.execute("SELECT * FROM savings_accounts WHERE id=?", (savings_id,)).fetchone()
    return jsonify({
        "ok": True,
        "account": dict(row),
        "balance": closing,
        "previous_balance": previous_balance,
        "month": {"year": year_now, "month": month_now},
        "opening_balance": opening,
        "income": income,
        "expense": expense,
        "closing_balance": closing,
    })


# ---------------------------------------------------------------------------
# Pointage des opérations et jalons de solde des comptes (Lot 1, §6.1/§6.4)
# ---------------------------------------------------------------------------
# État de pointage, distinct de la validation budgétaire (`validated`) :
#   saisie     -> encodée, pas encore vue sur un extrait bancaire
#   pointee    -> vue sur extrait (pointée)
#   rapprochee -> incluse dans un jalon de solde bancaire confirmé
# Le solde budgétaire global au pivot (`month_balances`) reste inchangé :
# les deux lectures coexistent, étiquetées, et ne s'additionnent jamais.
# Pointer/dépointer ne touche ni aux totaux ni au prévisionnel fin de mois.

POINTAGE_STATUSES = ("saisie", "pointee", "rapprochee")
POINTAGE_LABELS = {"saisie": "Saisie", "pointee": "Pointée", "rapprochee": "Rapprochée"}
MILESTONE_SOURCES = {"extrait": "Extrait bancaire", "import": "Import",
                     "manuel": "Saisie manuelle"}
# Une opération validée restée en « saisie » depuis plus de 30 jours est
# signalée comme ancienne dans l'écran de rapprochement.
POINTAGE_OLD_DAYS = 30
# Contrôle v1 : compte sans jalon de solde depuis plus de 60 jours.
MILESTONE_STALE_DAYS = 60


def _pointage_status(row) -> str:
    try:
        value = row["pointage_status"]
    except (KeyError, IndexError, TypeError):
        value = None
    return value if value in POINTAGE_STATUSES else "saisie"


def _signed_amount_for_account(row, account_id: int) -> float:
    """Effet signé d'une opération sur le solde bancaire d'un compte.

    Recette : +, dépense : −, transfert : − sur le compte source,
    + sur le compte destinataire, 0 pour tout autre compte.
    """
    amount = round(abs(float(row["amount"] or 0)), 2)
    if row["kind"] == "income":
        return amount if row["account_id"] == account_id else 0.0
    if row["kind"] == "expense":
        return -amount if row["account_id"] == account_id else 0.0
    if row["kind"] == "transfer":
        if row["account_id"] == account_id:
            return -amount
        if row["transfer_account_id"] == account_id:
            return amount
    return 0.0


def _serialize_milestone(row) -> dict:
    item = dict(row)
    item["bank_balance"] = round(float(item.get("bank_balance") or 0), 2)
    item["confirmed"] = int(item.get("confirmed") or 0)
    item["source_label"] = MILESTONE_SOURCES.get(item.get("source"), "Saisie manuelle")
    return item


def _account_milestones(db: sqlite3.Connection, account_id: int) -> list[dict]:
    rows = db.execute(
        "SELECT * FROM account_balance_milestones WHERE account_id=? "
        "ORDER BY date DESC, id DESC", (account_id,),
    ).fetchall()
    return [_serialize_milestone(row) for row in rows]


def _reconciliation(db: sqlite3.Connection, account: dict, *, today: date | None = None,
                    detail: bool = False) -> dict:
    """Rapprochement d'un compte : dernier jalon confirmé, pointées depuis, écart.

    Formule (explicable au clic, entrées et dates fournies) :
      solde bancaire théorique = solde du dernier jalon confirmé
                                 + Σ effets signés des opérations pointées
                                   postérieures à la date du jalon
      écart = solde cible − solde bancaire théorique
    Le solde cible est le prochain jalon non confirmé (solde d'extrait à
    prouver) s'il existe après le jalon de référence, sinon le solde du
    compte encodé dans l'application. Sans jalon confirmé, il n'y a pas
    d'écart calculable : le contrôle « sans jalon » prend le relais.
    """
    today = today or date.today()
    account_id = int(account["id"])
    milestones = _account_milestones(db, account_id)
    confirmed = [m for m in milestones if m["confirmed"]]
    reference = confirmed[0] if confirmed else None
    pending = None
    for milestone in milestones:
        if milestone["confirmed"]:
            continue
        if reference and milestone["date"] <= reference["date"]:
            continue
        pending = milestone  # le plus récent non confirmé après la référence
        break
    rows = db.execute(
        "SELECT * FROM transactions WHERE account_id=? OR transfer_account_id=? "
        "ORDER BY date, id", (account_id, account_id),
    ).fetchall()
    counts = {"saisie": 0, "pointee": 0, "rapprochee": 0}
    pointed_since: list[dict] = []
    pointed_total = 0.0
    old_unpointed: list[dict] = []
    old_limit = (today - timedelta(days=POINTAGE_OLD_DAYS)).isoformat()
    for row in rows:
        status = _pointage_status(row)
        counts[status] += 1
        signed = _signed_amount_for_account(row, account_id)
        if status == "pointee" and (reference is None or row["date"] > reference["date"]):
            pointed_total = round(pointed_total + signed, 2)
            if detail:
                pointed_since.append({
                    "id": row["id"], "date": row["date"], "label": row["label"],
                    "kind": row["kind"], "amount": round(float(row["amount"] or 0), 2),
                    "signed_amount": signed, "pointage_status": status,
                })
        if (status == "saisie" and int(row["validated"] or 0) == 1
                and row["date"] <= old_limit):
            if detail:
                old_unpointed.append({
                    "id": row["id"], "date": row["date"], "label": row["label"],
                    "kind": row["kind"], "amount": round(float(row["amount"] or 0), 2),
                    "signed_amount": signed,
                })
    old_unpointed_count = sum(
        1 for row in rows
        if _pointage_status(row) == "saisie" and int(row["validated"] or 0) == 1
        and row["date"] <= old_limit)
    app_balance = round(float(account.get("balance") or 0), 2)
    theoretical = None
    gap = None
    gap_target = None
    if reference is not None:
        theoretical = round(reference["bank_balance"] + pointed_total, 2)
        if pending is not None:
            # Écart à prouver avant de confirmer le jalon d'extrait : seules
            # les pointées jusqu'à sa date comptent dans le théorique visé.
            pointed_until = round(sum(
                _signed_amount_for_account(row, account_id) for row in rows
                if _pointage_status(row) == "pointee"
                and reference["date"] < row["date"] <= pending["date"]), 2)
            theoretical = round(reference["bank_balance"] + pointed_until, 2)
            pointed_total = pointed_until
            gap_target = {"kind": "jalon_non_confirme", "date": pending["date"],
                          "balance": pending["bank_balance"],
                          "label": "Solde bancaire du jalon non confirmé"}
        else:
            gap_target = {"kind": "solde_compte", "date": today.isoformat(),
                          "balance": app_balance,
                          "label": "Solde du compte encodé dans l'application"}
        gap = round(gap_target["balance"] - theoretical, 2)
    last_milestone_date = milestones[0]["date"] if milestones else None
    days_since_milestone = None
    if last_milestone_date:
        try:
            days_since_milestone = (today - date.fromisoformat(last_milestone_date)).days
        except ValueError:
            days_since_milestone = None
    warnings: list[dict] = []
    if days_since_milestone is None or days_since_milestone > MILESTONE_STALE_DAYS:
        warnings.append({
            "code": "sans_jalon_60_jours",
            "message": ("Aucun jalon de solde pour ce compte."
                        if days_since_milestone is None else
                        f"Dernier jalon de solde il y a {days_since_milestone} jours "
                        f"(plus de {MILESTONE_STALE_DAYS} jours)."),
        })
    if gap is not None and abs(gap) >= 0.005:
        warnings.append({
            "code": "ecart_non_nul",
            "message": f"Écart de rapprochement de {gap:.2f} € à expliquer.".replace(".", ","),
        })
    if account.get("account_type") == "Épargne" and app_balance < 0:
        warnings.append({
            "code": "solde_negatif_epargne",
            "message": "Solde négatif sur un compte d'épargne.",
        })
    if old_unpointed_count:
        warnings.append({
            "code": "operations_anciennes_non_pointees",
            "message": (f"{old_unpointed_count} opération(s) validée(s) non pointée(s) "
                        f"depuis plus de {POINTAGE_OLD_DAYS} jours."),
        })
    result = {
        "account_id": account_id,
        "account_name": account.get("name") or "",
        "account_type": account.get("account_type") or "",
        "app_balance": app_balance,
        "counts": counts,
        "reference_milestone": reference,
        "pending_milestone": pending,
        "milestones": milestones if detail else milestones[:5],
        "pointed_since_total": pointed_total,
        "pointed_since_count": sum(
            1 for row in rows if _pointage_status(row) == "pointee"
            and (reference is None or row["date"] > reference["date"])
            and (pending is None or reference is None or row["date"] <= pending["date"])),
        "theoretical_balance": theoretical,
        "gap": gap,
        "gap_target": gap_target,
        "old_unpointed_count": old_unpointed_count,
        "last_milestone_date": last_milestone_date,
        "days_since_milestone": days_since_milestone,
        "warnings": warnings,
        "explanation": {
            "formula": ("Écart = solde cible − (solde bancaire du dernier jalon "
                        "confirmé + Σ effets signés des opérations pointées depuis "
                        "ce jalon). Recette +, dépense −, transfert −/+ selon le compte."),
            "inputs": [
                {"label": "Dernier jalon confirmé",
                 "value": reference["bank_balance"] if reference else None,
                 "date": reference["date"] if reference else None,
                 "source": reference["source_label"] if reference else None},
                {"label": "Opérations pointées depuis le jalon (total signé)",
                 "value": pointed_total,
                 "date": (f"après le {reference['date']}" if reference else "toutes dates"),
                 "source": "Pointage des opérations du compte"},
                {"label": "Solde bancaire théorique", "value": theoretical,
                 "date": gap_target["date"] if gap_target else None,
                 "source": "Calculé, jamais encodé"},
                {"label": gap_target["label"] if gap_target else "Solde cible",
                 "value": gap_target["balance"] if gap_target else None,
                 "date": gap_target["date"] if gap_target else None,
                 "source": ("Jalon non confirmé" if gap_target and gap_target["kind"] == "jalon_non_confirme"
                            else "Solde encodé du compte")},
                {"label": "Écart restant", "value": gap,
                 "date": today.isoformat(), "source": "À expliquer ou à pointer"},
            ],
            "note": ("Le solde budgétaire global au pivot (montant sur compte du "
                     "bilan mensuel) est une autre lecture : il n'est ni remplacé "
                     "ni additionné à ce rapprochement par compte."),
        },
    }
    if detail:
        result["pointed_since"] = pointed_since
        result["old_unpointed"] = old_unpointed
    return result


def _reconciliation_controls(db: sqlite3.Connection, summaries: list[dict]) -> list[dict]:
    """Contrôles v1 affichés sobrement dans l'écran Comptes / rapprochement."""
    controls: list[dict] = []
    for summary in summaries:
        for warning in summary["warnings"]:
            if warning["code"] == "operations_anciennes_non_pointees":
                continue  # signalé dans le détail du compte, pas en contrôle global
            controls.append({**warning, "account_id": summary["account_id"],
                             "account_name": summary["account_name"]})
    without_account = db.execute(
        "SELECT COUNT(*) FROM transactions WHERE account_id IS NULL").fetchone()[0]
    if without_account:
        controls.append({
            "code": "operation_sans_compte", "account_id": None, "account_name": "",
            "message": f"{without_account} opération(s) sans compte : impossible à pointer.",
        })
    return controls


def _apply_pointage(db: sqlite3.Connection, row, action: str) -> tuple[str | None, str | None]:
    """Transition de pointage. Retourne (nouvel état, erreur éventuelle)."""
    status = _pointage_status(row)
    if action == "pointer":
        if status == "rapprochee":
            return status, None  # déjà incluse dans un solde confirmé
        if row["account_id"] is None and row["transfer_account_id"] is None:
            return None, "Cette opération n'a pas de compte : attribuez-lui un compte avant de la pointer."
        db.execute(
            "UPDATE transactions SET pointage_status='pointee', pointed_at=CURRENT_TIMESTAMP "
            "WHERE id=?", (row["id"],))
        return "pointee", None
    if action == "depointer":
        if status == "rapprochee":
            return None, ("Opération rapprochée : elle est incluse dans un jalon de solde "
                          "confirmé. Rouvrez d'abord ce jalon (écran Comptes → "
                          "Rapprochement) pour la dépointer.")
        db.execute(
            "UPDATE transactions SET pointage_status='saisie', pointed_at='' WHERE id=?",
            (row["id"],))
        return "saisie", None
    return None, "Action de pointage inconnue."


@app.post("/api/transactions/<int:transaction_id>/pointage")
def transaction_pointage(transaction_id: int):
    """Pointer / dépointer une opération en un clic (liste et fiche)."""
    data = request.get_json(silent=True) or {}
    action = clean_text(data.get("action"), 20).lower()
    if action not in ("pointer", "depointer", "toggle"):
        return jsonify(error="Choisissez « pointer » ou « dépointer »."), 400
    with connect_db() as db:
        row = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
        if row is None:
            return jsonify(error="Opération introuvable."), 404
        if action == "toggle":
            action = "depointer" if _pointage_status(row) == "pointee" else "pointer"
        _new_status, error = _apply_pointage(db, row, action)
        if error:
            return jsonify(error=error), 409
        saved = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
        result = serialize_transaction(db, saved)
        _audit(db, "operations", "pointage", "operation", transaction_id,
               saved["label"],
               before={"pointage_status": _pointage_status(row)},
               after={"pointage_status": _pointage_status(saved)})
    return jsonify(result)


@app.post("/api/transactions/pointage/batch")
def transactions_pointage_batch():
    """Pointage / dépointage en lot d'une sélection d'opérations."""
    data = request.get_json(silent=True) or {}
    action = clean_text(data.get("action"), 20).lower()
    raw_ids = data.get("ids")
    if action not in ("pointer", "depointer") or not isinstance(raw_ids, list) or not raw_ids:
        return jsonify(error="Sélectionnez au moins une opération à pointer ou dépointer."), 400
    ids: list[int] = []
    for item in raw_ids[:500]:
        try:
            value = int(item)
        except (TypeError, ValueError):
            continue
        if value not in ids:
            ids.append(value)
    updated: list[dict] = []
    skipped: list[dict] = []
    with connect_db() as db:
        for transaction_id in ids:
            row = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
            if row is None:
                skipped.append({"id": transaction_id, "reason": "Opération introuvable."})
                continue
            _new_status, error = _apply_pointage(db, row, action)
            if error:
                skipped.append({"id": transaction_id, "label": row["label"], "reason": error})
                continue
            saved = db.execute("SELECT * FROM transactions WHERE id=?", (transaction_id,)).fetchone()
            updated.append(serialize_transaction(db, saved))
            _audit(db, "operations", "pointage", "operation", transaction_id,
                   saved["label"],
                   before={"pointage_status": _pointage_status(row)},
                   after={"pointage_status": _pointage_status(saved)})
    return jsonify({"ok": True, "action": action, "updated": updated,
                    "updated_count": len(updated), "skipped": skipped})


def _milestone_payload(data: dict) -> dict:
    date_value = clean_text(data.get("date"), 10)
    try:
        parsed = datetime.strptime(date_value, "%Y-%m-%d").date()
        balance = round(float(data.get("bank_balance")), 2)
    except (TypeError, ValueError):
        raise ValueError("Indiquez la date et le solde bancaire du jalon.")
    if not 1900 <= parsed.year <= 2200 or abs(balance) >= 100000000:
        raise ValueError("La date ou le solde bancaire du jalon n'est pas valide.")
    source = clean_text(data.get("source"), 20).lower() or "manuel"
    if source not in MILESTONE_SOURCES:
        raise ValueError("Choisissez la source du jalon : extrait, import ou saisie manuelle.")
    return {"date": date_value, "bank_balance": balance, "source": source,
            "note": clean_text(data.get("note"), 500)}


def _confirm_milestone(db: sqlite3.Connection, milestone) -> int:
    """Confirme un jalon : les pointées du compte jusqu'à sa date deviennent rapprochées."""
    db.execute(
        "UPDATE account_balance_milestones SET confirmed=1, "
        "confirmed_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (milestone["id"],))
    cursor = db.execute(
        "UPDATE transactions SET pointage_status='rapprochee', pointage_milestone_id=? "
        "WHERE pointage_status='pointee' AND date<=? "
        "AND (account_id=? OR transfer_account_id=?)",
        (milestone["id"], milestone["date"], milestone["account_id"], milestone["account_id"]))
    return cursor.rowcount or 0


@app.get("/api/accounts/reconciliation")
def accounts_reconciliation():
    """Résumé de rapprochement de tous les comptes actifs + contrôles v1."""
    with connect_db() as db:
        accounts = _active_savings_accounts(db)
        summaries = [_reconciliation(db, account) for account in accounts]
        controls = _reconciliation_controls(db, summaries)
    return jsonify({"accounts": summaries, "controls": controls})


@app.get("/api/savings/<int:savings_id>/reconciliation")
def savings_reconciliation(savings_id: int):
    with connect_db() as db:
        account = db.execute(
            "SELECT * FROM savings_accounts WHERE id=? AND active=1", (savings_id,)).fetchone()
        if account is None:
            return jsonify(error="Compte introuvable."), 404
        result = _reconciliation(db, dict(account), detail=True)
    return jsonify(result)


@app.post("/api/savings/<int:savings_id>/milestones")
def create_milestone(savings_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _milestone_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        account = db.execute(
            "SELECT id FROM savings_accounts WHERE id=? AND active=1", (savings_id,)).fetchone()
        if account is None:
            return jsonify(error="Compte introuvable."), 404
        cursor = db.execute(
            "INSERT INTO account_balance_milestones(account_id, date, bank_balance, source, note) "
            "VALUES(?, ?, ?, ?, ?)",
            (savings_id, fields["date"], fields["bank_balance"], fields["source"], fields["note"]))
        milestone = db.execute(
            "SELECT * FROM account_balance_milestones WHERE id=?", (cursor.lastrowid,)).fetchone()
        reconciled = 0
        if data.get("confirmed") in (True, 1, "1", "true", "on"):
            reconciled = _confirm_milestone(db, milestone)
            milestone = db.execute(
                "SELECT * FROM account_balance_milestones WHERE id=?", (cursor.lastrowid,)).fetchone()
        result = _serialize_milestone(milestone)
        _audit(db, "jalons", "confirmation" if reconciled or int(milestone["confirmed"] or 0) else "creation",
               "jalon_solde", milestone["id"],
               f"Jalon {milestone['date']} — compte {savings_id}",
               after={**_audit_summary(milestone, _MILESTONE_AUDIT_FIELDS),
                      "reconciled_count": reconciled})
    return jsonify({**result, "reconciled_count": reconciled}), 201


@app.put("/api/milestones/<int:milestone_id>")
def update_milestone(milestone_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = _milestone_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        milestone = db.execute(
            "SELECT * FROM account_balance_milestones WHERE id=?", (milestone_id,)).fetchone()
        if milestone is None:
            return jsonify(error="Jalon de solde introuvable."), 404
        if int(milestone["confirmed"] or 0) == 1:
            return jsonify(error="Jalon confirmé : rouvrez-le d'abord pour le modifier "
                                 "(les opérations rapprochées repasseront pointées)."), 409
        db.execute(
            "UPDATE account_balance_milestones SET date=?, bank_balance=?, source=?, note=?, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (fields["date"], fields["bank_balance"], fields["source"], fields["note"], milestone_id))
        saved = db.execute(
            "SELECT * FROM account_balance_milestones WHERE id=?", (milestone_id,)).fetchone()
        result = _serialize_milestone(saved)
        _audit(db, "jalons", "modification", "jalon_solde", milestone_id,
               f"Jalon {saved['date']} — compte {saved['account_id']}",
               before=_audit_summary(milestone, _MILESTONE_AUDIT_FIELDS),
               after=_audit_summary(saved, _MILESTONE_AUDIT_FIELDS))
    return jsonify(result)


@app.delete("/api/milestones/<int:milestone_id>")
def delete_milestone(milestone_id: int):
    with connect_db() as db:
        milestone = db.execute(
            "SELECT * FROM account_balance_milestones WHERE id=?", (milestone_id,)).fetchone()
        if milestone is None:
            return jsonify(error="Jalon de solde introuvable."), 404
        if int(milestone["confirmed"] or 0) == 1:
            return jsonify(error="Jalon confirmé : rouvrez-le d'abord pour le supprimer "
                                 "(les opérations rapprochées repasseront pointées)."), 409
        db.execute("DELETE FROM account_balance_milestones WHERE id=?", (milestone_id,))
        _audit(db, "jalons", "suppression", "jalon_solde", milestone_id,
               f"Jalon {milestone['date']} — compte {milestone['account_id']}",
               before=_audit_summary(milestone, _MILESTONE_AUDIT_FIELDS))
    return jsonify(ok=True)


@app.post("/api/milestones/<int:milestone_id>/confirm")
def confirm_milestone(milestone_id: int):
    with connect_db() as db:
        milestone = db.execute(
            "SELECT * FROM account_balance_milestones WHERE id=?", (milestone_id,)).fetchone()
        if milestone is None:
            return jsonify(error="Jalon de solde introuvable."), 404
        reconciled = _confirm_milestone(db, milestone)
        saved = db.execute(
            "SELECT * FROM account_balance_milestones WHERE id=?", (milestone_id,)).fetchone()
        result = _serialize_milestone(saved)
        _audit(db, "jalons", "confirmation", "jalon_solde", milestone_id,
               f"Jalon {saved['date']} — compte {saved['account_id']}",
               before=_audit_summary(milestone, _MILESTONE_AUDIT_FIELDS),
               after={**_audit_summary(saved, _MILESTONE_AUDIT_FIELDS),
                      "reconciled_count": reconciled})
    return jsonify({**result, "reconciled_count": reconciled})


@app.post("/api/milestones/<int:milestone_id>/reopen")
def reopen_milestone(milestone_id: int):
    """Réouverture d'un jalon confirmé, confirmation explicite exigée."""
    data = request.get_json(silent=True) or {}
    if data.get("confirm") not in (True, 1, "1", "true", "on"):
        return jsonify({
            "error": "Rouvrir ce jalon confirmé ? Les opérations rapprochées par ce "
                     "jalon repasseront « pointées ».",
            "requires_confirmation": True}), 409
    with connect_db() as db:
        milestone = db.execute(
            "SELECT * FROM account_balance_milestones WHERE id=?", (milestone_id,)).fetchone()
        if milestone is None:
            return jsonify(error="Jalon de solde introuvable."), 404
        cursor = db.execute(
            "UPDATE transactions SET pointage_status='pointee', pointage_milestone_id=NULL "
            "WHERE pointage_milestone_id=? AND pointage_status='rapprochee'", (milestone_id,))
        released = cursor.rowcount or 0
        db.execute(
            "UPDATE account_balance_milestones SET confirmed=0, confirmed_at='', "
            "updated_at=CURRENT_TIMESTAMP WHERE id=?", (milestone_id,))
        saved = db.execute(
            "SELECT * FROM account_balance_milestones WHERE id=?", (milestone_id,)).fetchone()
        result = _serialize_milestone(saved)
        _audit(db, "jalons", "reouverture", "jalon_solde", milestone_id,
               f"Jalon {saved['date']} — compte {saved['account_id']}",
               before=_audit_summary(milestone, _MILESTONE_AUDIT_FIELDS),
               after={**_audit_summary(saved, _MILESTONE_AUDIT_FIELDS),
                      "released_count": released})
    return jsonify({**result, "released_count": released})


# ---------------------------------------------------------------------------
# Import bancaire CSV, file d'imports et règles de catégorisation
# (Lot 1, §6.2/§6.3/§8.5)
# ---------------------------------------------------------------------------
# Patron d'import : dépôt du fichier -> aperçu ligne par ligne avec
# propositions explicables -> validation humaine (ligne par ligne ou lot des
# propositions sûres) -> écriture en un lot annulable, journalisé.
# Aucune ligne n'entre sans validation. Les opérations importées arrivent
# pointées (vues sur extrait), date réelle du relevé, pivot d'imputation
# respecté. Le solde final du CSV ne propose qu'un jalon à confirmer,
# jamais créé en silence. Règles de catégorisation explicites et
# inspectables, jamais rétroactives sans aperçu.

BANK_IMPORT_ACTIONS = ("create", "ignore", "merge", "transfer", "recurrence")
RULE_FIELDS = ("any", "counterparty", "label", "communication")
RULE_KINDS = ("any", "income", "expense")


def _serialize_rule(row) -> dict:
    item = dict(row)
    item["active"] = int(item.get("active") or 0)
    item["hits"] = int(item.get("hits") or 0)
    return item


def _rule_payload(db: sqlite3.Connection, data: dict) -> dict:
    pattern = clean_text(data.get("pattern"), 160)
    if len(pattern) < 2:
        raise ValueError("Indiquez le texte à reconnaître (au moins 2 caractères), "
                         "par exemple « Luminus ».")
    field = clean_text(data.get("field"), 20).lower() or "any"
    if field not in RULE_FIELDS:
        raise ValueError("Choisissez où chercher le texte : contrepartie, libellé, "
                         "communication ou partout.")
    kind = clean_text(data.get("kind"), 20).lower() or "any"
    if kind not in RULE_KINDS:
        raise ValueError("Choisissez le type concerné : recette, dépense ou les deux.")
    category = clean_text(data.get("category"), CATEGORY_NAME_MAX)
    if category and kind in CATEGORY_KINDS:
        known = _operation_categories(db)[kind]
        match = next((name for name in known
                      if _category_key(name) == _category_key(category)), None)
        if match is None:
            raise ValueError(f"Nature inconnue pour ce type : « {category} ». "
                             "Créez-la d'abord dans Paramètres → Natures d'opération.")
        category = match
    account_id = _parse_account_id(data.get("account_id"), "Le compte de la règle n'est pas valide.")
    if account_id is not None and not db.execute(
            "SELECT 1 FROM savings_accounts WHERE id=? AND active=1", (account_id,)).fetchone():
        raise ValueError("Le compte choisi pour la règle est introuvable.")
    amounts = {}
    for key in ("amount_min", "amount_max"):
        raw = data.get(key)
        if raw in (None, ""):
            amounts[key] = None
            continue
        try:
            amounts[key] = round(abs(float(raw)), 2)
        except (TypeError, ValueError):
            raise ValueError("La fourchette de montant de la règle n'est pas valide.")
    if (amounts["amount_min"] is not None and amounts["amount_max"] is not None
            and amounts["amount_min"] > amounts["amount_max"]):
        raise ValueError("La fourchette de montant est inversée (minimum supérieur au maximum).")
    if not category and not clean_text(data.get("member")) and not clean_text(data.get("origin")):
        raise ValueError("La règle doit proposer au moins une nature, un membre ou une origine.")
    return {
        "pattern": pattern, "field": field, "kind": kind, "category": category,
        "member": clean_text(data.get("member")), "origin": clean_text(data.get("origin")),
        "account_id": account_id, "amount_min": amounts["amount_min"],
        "amount_max": amounts["amount_max"],
        "active": _flag(data.get("active", 1)),
    }


def _matching_rule(db: sqlite3.Connection, line: dict, kind: str, account_id: int):
    """Première règle active qui reconnaît la ligne (ordre de création)."""
    haystacks = {
        "counterparty": bank_import.normalize_text(line.get("counterparty")),
        "label": bank_import.normalize_text(line.get("label")),
        "communication": bank_import.normalize_text(line.get("communication")),
    }
    haystacks["any"] = " ".join(haystacks.values())
    amount = abs(float(line["amount"]))
    for row in db.execute(
            "SELECT * FROM categorization_rules WHERE active=1 ORDER BY id").fetchall():
        if row["kind"] not in ("any", kind):
            continue
        if row["account_id"] is not None and int(row["account_id"]) != int(account_id):
            continue
        if row["amount_min"] is not None and amount < float(row["amount_min"]):
            continue
        if row["amount_max"] is not None and amount > float(row["amount_max"]):
            continue
        pattern = bank_import.normalize_text(row["pattern"])
        if pattern and pattern in haystacks.get(row["field"], haystacks["any"]):
            return row
    return None


@app.get("/api/categorization-rules")
def list_categorization_rules():
    with connect_db() as db:
        rows = db.execute("SELECT * FROM categorization_rules ORDER BY id").fetchall()
        accounts = _savings_account_map(db)
    rules = []
    for row in rows:
        item = _serialize_rule(row)
        account = accounts.get(item.get("account_id"))
        item["account_name"] = account["name"] if account else ""
        rules.append(item)
    with connect_db() as db:
        categories = _operation_categories(db)
    return jsonify({"rules": rules, "categories": categories})


@app.post("/api/categorization-rules")
def create_categorization_rule():
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        try:
            fields = _rule_payload(db, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        cursor = db.execute(
            "INSERT INTO categorization_rules(pattern, field, kind, category, member, origin, "
            "account_id, amount_min, amount_max, active) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (fields["pattern"], fields["field"], fields["kind"], fields["category"],
             fields["member"], fields["origin"], fields["account_id"],
             fields["amount_min"], fields["amount_max"], fields["active"]))
        saved = db.execute("SELECT * FROM categorization_rules WHERE id=?",
                           (cursor.lastrowid,)).fetchone()
        result = _serialize_rule(saved)
        _audit(db, "regles", "creation", "regle_categorisation", saved["id"],
               saved["pattern"], after=dict(saved))
    return jsonify(result), 201


@app.put("/api/categorization-rules/<int:rule_id>")
def update_categorization_rule(rule_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        existing = db.execute("SELECT * FROM categorization_rules WHERE id=?",
                              (rule_id,)).fetchone()
        if existing is None:
            return jsonify(error="Règle de catégorisation introuvable."), 404
        merged = {**dict(existing), **data}
        try:
            fields = _rule_payload(db, merged)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        db.execute(
            "UPDATE categorization_rules SET pattern=?, field=?, kind=?, category=?, member=?, "
            "origin=?, account_id=?, amount_min=?, amount_max=?, active=?, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (fields["pattern"], fields["field"], fields["kind"], fields["category"],
             fields["member"], fields["origin"], fields["account_id"],
             fields["amount_min"], fields["amount_max"], fields["active"], rule_id))
        saved = db.execute("SELECT * FROM categorization_rules WHERE id=?", (rule_id,)).fetchone()
        result = _serialize_rule(saved)
        _audit(db, "regles", "modification", "regle_categorisation", rule_id,
               saved["pattern"], before=dict(existing), after=dict(saved))
    return jsonify(result)


@app.delete("/api/categorization-rules/<int:rule_id>")
def delete_categorization_rule(rule_id: int):
    with connect_db() as db:
        existing = db.execute("SELECT * FROM categorization_rules WHERE id=?",
                              (rule_id,)).fetchone()
        cursor = db.execute("DELETE FROM categorization_rules WHERE id=?", (rule_id,))
        if cursor.rowcount and existing is not None:
            _audit(db, "regles", "suppression", "regle_categorisation", rule_id,
                   existing["pattern"], before=dict(existing))
    if not cursor.rowcount:
        return jsonify(error="Règle de catégorisation introuvable."), 404
    return jsonify(ok=True)


def _bank_import_account(db: sqlite3.Connection, raw_account_id) -> dict:
    account_id = _parse_account_id(raw_account_id, "Choisissez le compte de cet import.")
    if account_id is None:
        raise ValueError("Choisissez le compte de cet import.")
    row = db.execute(
        "SELECT s.*, m.name AS member_name FROM savings_accounts s "
        "LEFT JOIN members m ON m.id = s.member_id WHERE s.id=? AND s.active=1",
        (account_id,)).fetchone()
    if row is None:
        raise ValueError("Le compte choisi pour l'import est introuvable.")
    return dict(row)


def _uploaded_csv():
    file = request.files.get("file")
    if not file or not file.filename:
        raise ValueError("Sélectionnez le fichier CSV exporté par votre banque.")
    if not file.filename.lower().endswith((".csv", ".txt")):
        raise ValueError("Sélectionnez un fichier .csv (export de votre banque).")
    content = file.read()
    if not content:
        raise ValueError("Le fichier CSV est vide.")
    return file.filename, content


def _bank_import_request(db: sqlite3.Connection):
    """Lit fichier + compte + mapping de la requête (aperçu et écriture)."""
    filename, content = _uploaded_csv()
    account = _bank_import_account(db, request.form.get("account_id"))
    mapping = None
    raw_mapping = request.form.get("mapping")
    if raw_mapping:
        try:
            mapping = json.loads(raw_mapping)
        except ValueError:
            raise ValueError("Le mapping des colonnes n'est pas lisible.")
    delimiter = clean_text(request.form.get("delimiter"), 2)
    if delimiter == "tab":
        delimiter = "\t"
    date_format = clean_text(request.form.get("date_format"), 20)
    remembered = None
    if mapping is None:
        row = db.execute(
            "SELECT * FROM bank_import_mappings WHERE account_id=?",
            (account["id"],)).fetchone()
        if row is not None:
            try:
                remembered = json.loads(row["mapping_json"] or "{}")
            except ValueError:
                remembered = None
            if remembered:
                mapping = remembered
                delimiter = delimiter or row["delimiter"]
                date_format = date_format or row["date_format"]
    parsed = bank_import.parse_csv(content, delimiter=delimiter, mapping=mapping,
                                   date_format=date_format)
    parsed["filename"] = filename
    parsed["mapping_remembered"] = bool(remembered)
    return account, parsed


def _duplicate_candidates(db: sqlite3.Connection, account_id: int, line: dict,
                          kind: str, fingerprint: str) -> list[dict]:
    """Doublons probables : même compte, montant exact, date ±3 jours, libellé proche."""
    exact = db.execute("SELECT * FROM transactions WHERE source_key=?",
                       (fingerprint,)).fetchone()
    candidates = []
    if exact is not None:
        candidates.append({"transaction": exact, "exact": True,
                           "reason": "Même empreinte d'import déjà présente "
                                     "(compte, date, montant et libellé identiques)."})
        return candidates
    day = date.fromisoformat(line["date"])
    rows = db.execute(
        "SELECT * FROM transactions WHERE (account_id=? OR transfer_account_id=?) "
        "AND ABS(amount)=? AND date BETWEEN ? AND ? ORDER BY date, id",
        (account_id, account_id, abs(line["amount"]),
         (day - timedelta(days=3)).isoformat(),
         (day + timedelta(days=3)).isoformat())).fetchall()
    line_text = bank_import.normalize_text(
        f"{line.get('label') or ''} {line.get('counterparty') or ''}")
    for row in rows:
        if row["kind"] == "transfer":
            signed = _signed_amount_for_account(row, account_id)
            if round(signed, 2) != round(line["amount"], 2):
                continue
        elif row["kind"] != kind:
            continue
        row_text = bank_import.normalize_text(f"{row['label']} {row['origin']}")
        shared = set(line_text.split()) & set(row_text.split())
        meaningful = {token for token in shared if len(token) >= 4}
        if meaningful or row["date"] == line["date"]:
            candidates.append({
                "transaction": row, "exact": False,
                "reason": (f"Même montant sur ce compte à "
                           f"{abs((date.fromisoformat(row['date']) - day).days)} jour(s) "
                           "d'écart, libellé proche."),
            })
    return candidates


def _recurrence_candidate(db: sqlite3.Connection, account_id: int, line: dict,
                          kind: str):
    """Occurrence récurrente en attente qui correspond à la ligne bancaire."""
    rows = db.execute(
        "SELECT * FROM transactions WHERE validated=0 AND recurring_id IS NOT NULL "
        "AND account_id=? AND kind=? AND ABS(amount)=? ORDER BY date, id",
        (account_id, kind, abs(line["amount"]))).fetchall()
    line_text = bank_import.normalize_text(
        f"{line.get('label') or ''} {line.get('counterparty') or ''}")
    day = date.fromisoformat(line["date"])
    for row in rows:
        if abs((date.fromisoformat(row["date"]) - day).days) > 31:
            continue
        row_text = bank_import.normalize_text(f"{row['label']} {row['origin']}")
        shared = {token for token in set(line_text.split()) & set(row_text.split())
                  if len(token) >= 4}
        if shared:
            return row
    return None


def _transfer_candidate(db: sqlite3.Connection, account: dict, line: dict):
    """Autre compte du foyer reconnu par l'IBAN de la contrepartie."""
    iban = re.sub(r"\s+", "", line.get("counterparty_account") or "").upper()
    if not iban:
        return None
    for row in db.execute(
            "SELECT * FROM savings_accounts WHERE active=1 AND id<>? "
            "AND trim(account_number)<>''", (account["id"],)).fetchall():
        if re.sub(r"\s+", "", row["account_number"] or "").upper() == iban:
            return dict(row)
    return None


def _bank_import_proposals(db: sqlite3.Connection, account: dict, parsed: dict) -> list[dict]:
    proposals = []
    categories = _operation_categories(db)
    for line in parsed["lines"]:
        kind = "income" if line["amount"] > 0 else "expense"
        fingerprint = bank_import.line_fingerprint(account["id"], line)
        rule = _matching_rule(db, line, kind, account["id"])
        label = (line["counterparty"] or line["label"] or "Opération bancaire")[:160]
        origin = line["counterparty"] or ""
        category = "À classer"
        member = account.get("member_name") or ""
        rule_info = None
        if rule is not None:
            if rule["category"]:
                category = rule["category"]
            if rule["member"]:
                member = rule["member"]
            if rule["origin"]:
                origin = rule["origin"]
            rule_info = {"id": rule["id"], "pattern": rule["pattern"],
                         "category": rule["category"], "member": rule["member"],
                         "origin": rule["origin"], "hits": int(rule["hits"] or 0)}
        duplicates = _duplicate_candidates(db, account["id"], line, kind, fingerprint)
        transfer = _transfer_candidate(db, account, line)
        recurrence = None if duplicates and duplicates[0]["exact"] else \
            _recurrence_candidate(db, account["id"], line, kind)
        if duplicates and duplicates[0]["exact"]:
            action, explanation = "ignore", duplicates[0]["reason"]
        elif transfer is not None:
            action = "transfer"
            explanation = (f"IBAN de la contrepartie reconnu : compte du foyer "
                           f"« {transfer['name']} ». Transfert interne proposé, "
                           "hors recettes et dépenses du ménage.")
        elif recurrence is not None:
            action = "recurrence"
            explanation = (f"Occurrence récurrente en attente « {recurrence['label']} » "
                           f"du {recurrence['date']} : la valider avec la date du relevé "
                           "plutôt que créer une seconde ligne.")
        elif duplicates:
            action, explanation = "merge", duplicates[0]["reason"]
        else:
            action = "create"
            explanation = ("Nouvelle opération, aucune ligne proche sur ce compte."
                           if category != "À classer" else
                           "Nouvelle opération, nature à classer (aucune règle ne la reconnaît).")
        duplicate_info = None
        if duplicates:
            tx = duplicates[0]["transaction"]
            duplicate_info = {
                "id": tx["id"], "date": tx["date"], "label": tx["label"],
                "kind": tx["kind"], "amount": round(float(tx["amount"] or 0), 2),
                "validated": int(tx["validated"] or 0),
                "pointage_status": _pointage_status(tx),
                "exact": duplicates[0]["exact"],
            }
        proposals.append({
            "row": line["row"], "date": line["date"], "amount": line["amount"],
            "kind": kind, "label": label, "origin": origin, "member": member,
            "category": category, "categories": categories.get(kind, ["À classer"]),
            "counterparty": line["counterparty"],
            "counterparty_account": line["counterparty_account"],
            "communication": line["communication"], "balance": line["balance"],
            "bank_label": line["label"], "fingerprint": fingerprint,
            "action": action, "explanation": explanation,
            "safe": action == "create" and category != "À classer",
            "duplicate": duplicate_info,
            "transfer_account": ({"id": transfer["id"], "name": transfer["name"]}
                                 if transfer else None),
            "recurrence": ({"id": recurrence["id"], "label": recurrence["label"],
                            "date": recurrence["date"],
                            "amount": round(float(recurrence["amount"] or 0), 2)}
                           if recurrence else None),
            "rule": rule_info,
        })
    return proposals


def _bank_import_preview_payload(db: sqlite3.Connection, account: dict, parsed: dict) -> dict:
    proposals = _bank_import_proposals(db, account, parsed)
    counts = {action: sum(1 for item in proposals if item["action"] == action)
              for action in BANK_IMPORT_ACTIONS}
    proposed_milestone = None
    if parsed["final_balance"] is not None:
        proposed_milestone = {
            "date": parsed["final_balance_date"], "bank_balance": parsed["final_balance"],
            "source": "import",
            "note": f"Solde final du CSV {parsed['filename']}",
            "explanation": ("Solde porté par le fichier : jalon proposé seulement, "
                            "à confirmer par vous, jamais créé en silence."),
        }
    return {
        "filename": parsed["filename"], "fingerprint": parsed["fingerprint"],
        "account": {"id": account["id"], "name": account["name"],
                    "bank": account.get("bank") or ""},
        "headers": parsed["headers"], "delimiter": parsed["delimiter"],
        "date_format": parsed["date_format"], "mapping": parsed["mapping"],
        "mapping_fields": bank_import.MAPPING_FIELDS,
        "mapping_remembered": parsed["mapping_remembered"],
        "proposals": proposals, "counts": counts,
        "safe_count": sum(1 for item in proposals if item["safe"]),
        "errors": parsed["errors"], "proposed_milestone": proposed_milestone,
        "demo_readonly": _demo_mode(),
    }


@app.post("/api/bank-import/preview")
def bank_import_preview():
    """Aperçu d'import CSV : aucune écriture, propositions explicables.

    Autorisé en démo (aperçu seulement) : l'écriture reste refusée par la
    garde lecture seule.
    """
    try:
        with connect_db() as db:
            account, parsed = _bank_import_request(db)
            payload = _bank_import_preview_payload(db, account, parsed)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(payload)


def _serialize_import_batch(row, account_name: str = "") -> dict:
    item = dict(row)
    item.pop("mapping_json", None)
    item["account_name"] = account_name
    return item


@app.get("/api/bank-import/batches")
def bank_import_batches():
    """Journal des imports : fichier, compte, compteurs, annulation."""
    with connect_db() as db:
        rows = db.execute(
            "SELECT b.*, s.name AS account_name FROM bank_import_batches b "
            "LEFT JOIN savings_accounts s ON s.id = b.account_id "
            "ORDER BY b.id DESC LIMIT 100").fetchall()
        rules = [_serialize_rule(row) for row in db.execute(
            "SELECT * FROM categorization_rules ORDER BY id").fetchall()]
    return jsonify({
        "batches": [_serialize_import_batch(row, row["account_name"] or "") for row in rows],
        "rules": rules,
    })


@app.post("/api/bank-import/commit")
def bank_import_commit():
    """Écriture de l'import validé : un lot journalisé, annulable en bloc."""
    try:
        decisions_raw = request.form.get("decisions") or "[]"
        decisions = json.loads(decisions_raw)
        if not isinstance(decisions, list):
            raise ValueError("Les décisions de l'aperçu ne sont pas lisibles.")
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    decision_by_row = {}
    for decision in decisions:
        if isinstance(decision, dict) and decision.get("row") is not None:
            decision_by_row[int(decision["row"])] = decision
    create_milestone = request.form.get("create_milestone") in ("1", "true", "on")
    try:
        with connect_db() as db:
            account, parsed = _bank_import_request(db)
            proposals = {item["row"]: item
                         for item in _bank_import_proposals(db, account, parsed)}
            pivot_day = _pivot_day(db)
            cursor = db.execute(
                "INSERT INTO bank_import_batches(account_id, filename, fingerprint, delimiter, "
                "mapping_json, lines_total) VALUES(?, ?, ?, ?, ?, ?)",
                (account["id"], parsed["filename"], parsed["fingerprint"],
                 parsed["delimiter"], json.dumps(parsed["mapping"]),
                 len(parsed["lines"])))
            batch_id = cursor.lastrowid
            counts = {action: 0 for action in BANK_IMPORT_ACTIONS}
            for row_number, proposal in proposals.items():
                decision = decision_by_row.get(row_number) or {}
                action = clean_text(decision.get("action"), 20).lower() or "ignore"
                if action not in BANK_IMPORT_ACTIONS:
                    action = "ignore"
                counts[action] += 1
                if action == "ignore":
                    continue
                label = clean_text(decision.get("label"), 160) or proposal["label"]
                origin = clean_text(decision.get("origin")) or proposal["origin"]
                member = clean_text(decision.get("member")) or proposal["member"]
                category = clean_text(decision.get("category"), CATEGORY_NAME_MAX) \
                    or proposal["category"]
                amount = abs(proposal["amount"])
                imputation_month = _imputation_month(proposal["date"], pivot_day)
                validated = _transaction_starts_pending(db, imputation_month, 0)
                notes = clean_text(proposal["communication"], 500)
                if action == "create":
                    existing = db.execute(
                        "SELECT id FROM transactions WHERE source_key=?",
                        (proposal["fingerprint"],)).fetchone()
                    if existing is not None:
                        counts["create"] -= 1
                        counts["ignore"] += 1
                        continue
                    cursor = db.execute(
                        "INSERT INTO transactions(date, kind, label, origin, member, amount, "
                        "notes, source_key, account_id, validated, imputation_month, "
                        "pointage_status, pointed_at, import_batch_id) "
                        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pointee', CURRENT_TIMESTAMP, ?)",
                        (proposal["date"], proposal["kind"], label, origin, member, amount,
                         notes, proposal["fingerprint"], account["id"], validated,
                         imputation_month, batch_id))
                    db.execute(
                        "INSERT INTO allocations(transaction_id, category, amount) VALUES(?, ?, ?)",
                        (cursor.lastrowid, category, amount))
                    db.execute(
                        "INSERT INTO bank_import_items(batch_id, transaction_id, action) "
                        "VALUES(?, ?, 'created')", (batch_id, cursor.lastrowid))
                elif action == "transfer":
                    transfer_id = _parse_account_id(
                        decision.get("transfer_account_id")
                        or (proposal["transfer_account"] or {}).get("id"),
                        "Choisissez le compte du transfert interne.")
                    if transfer_id is None or transfer_id == account["id"] or not db.execute(
                            "SELECT 1 FROM savings_accounts WHERE id=? AND active=1",
                            (transfer_id,)).fetchone():
                        raise ValueError("Le compte du transfert interne est introuvable.")
                    if proposal["amount"] < 0:
                        from_account, to_account = account["id"], transfer_id
                    else:
                        from_account, to_account = transfer_id, account["id"]
                    cursor = db.execute(
                        "INSERT INTO transactions(date, kind, label, origin, member, amount, "
                        "notes, source_key, account_id, transfer_account_id, validated, "
                        "imputation_month, pointage_status, pointed_at, import_batch_id) "
                        "VALUES(?, 'transfer', ?, '', ?, ?, ?, ?, ?, ?, ?, ?, 'pointee', "
                        "CURRENT_TIMESTAMP, ?)",
                        (proposal["date"], label, member, amount, notes,
                         proposal["fingerprint"], from_account, to_account, validated,
                         imputation_month, batch_id))
                    if validated == 1:
                        _apply_transfer_balances(db, from_account, to_account, amount, sign=1)
                    db.execute(
                        "INSERT INTO bank_import_items(batch_id, transaction_id, action, "
                        "previous_json) VALUES(?, ?, 'transfer_created', ?)",
                        (batch_id, cursor.lastrowid,
                         json.dumps({"validated": validated,
                                     "from_account": from_account,
                                     "to_account": to_account, "amount": amount})))
                elif action in ("merge", "recurrence"):
                    candidate = proposal["duplicate"] if action == "merge" \
                        else proposal["recurrence"]
                    target_id = _parse_account_id(
                        decision.get("transaction_id") or (candidate or {}).get("id"),
                        "Choisissez l'opération à fusionner.")
                    target = db.execute("SELECT * FROM transactions WHERE id=?",
                                        (target_id,)).fetchone() if target_id else None
                    if target is None:
                        raise ValueError("L'opération à fusionner est introuvable.")
                    if _pointage_status(target) == "rapprochee":
                        raise ValueError(
                            "Opération rapprochée : rouvrez d'abord le jalon confirmé "
                            "avant de fusionner cette ligne d'import.")
                    previous = {
                        "date": target["date"], "validated": int(target["validated"] or 0),
                        "pointage_status": _pointage_status(target),
                        "source_key": target["source_key"], "origin": target["origin"],
                        "member": target["member"], "notes": target["notes"],
                        "imputation_month": target["imputation_month"],
                    }
                    new_date = proposal["date"] if action == "recurrence" else target["date"]
                    db.execute(
                        "UPDATE transactions SET date=?, validated=1, "
                        "pointage_status='pointee', pointed_at=CURRENT_TIMESTAMP, "
                        "source_key=COALESCE(source_key, ?), "
                        "origin=CASE WHEN trim(origin)='' THEN ? ELSE origin END, "
                        "member=CASE WHEN trim(member)='' THEN ? ELSE member END, "
                        "notes=CASE WHEN trim(notes)='' THEN ? ELSE notes END, "
                        "imputation_month=? WHERE id=?",
                        (new_date, proposal["fingerprint"], origin, member, notes,
                         _imputation_month(new_date, pivot_day), target_id))
                    db.execute(
                        "INSERT INTO bank_import_items(batch_id, transaction_id, action, "
                        "previous_json) VALUES(?, ?, ?, ?)",
                        (batch_id, target_id,
                         "merged" if action == "merge" else "recurrence_validated",
                         json.dumps(previous)))
                if proposal["rule"] and action in ("create", "transfer"):
                    db.execute("UPDATE categorization_rules SET hits=hits+1 WHERE id=?",
                               (proposal["rule"]["id"],))
            milestone_id = None
            if create_milestone and parsed["final_balance"] is not None:
                cursor = db.execute(
                    "INSERT INTO account_balance_milestones(account_id, date, bank_balance, "
                    "source, note) VALUES(?, ?, ?, 'import', ?)",
                    (account["id"], parsed["final_balance_date"], parsed["final_balance"],
                     f"Solde final du CSV {parsed['filename']} (lot d'import n°{batch_id})"))
                milestone_id = cursor.lastrowid
            db.execute(
                "UPDATE bank_import_batches SET created_count=?, ignored_count=?, "
                "merged_count=?, transfer_count=?, recurrence_count=?, milestone_id=? "
                "WHERE id=?",
                (counts["create"], counts["ignore"], counts["merge"], counts["transfer"],
                 counts["recurrence"], milestone_id, batch_id))
            # Mapping mémorisé par compte pour le prochain export de cette banque.
            db.execute(
                "INSERT INTO bank_import_mappings(account_id, mapping_json, delimiter, "
                "date_format, updated_at) VALUES(?, ?, ?, ?, CURRENT_TIMESTAMP) "
                "ON CONFLICT(account_id) DO UPDATE SET mapping_json=excluded.mapping_json, "
                "delimiter=excluded.delimiter, date_format=excluded.date_format, "
                "updated_at=CURRENT_TIMESTAMP",
                (account["id"], json.dumps(parsed["mapping"]), parsed["delimiter"],
                 parsed["date_format"]))
            batch = db.execute("SELECT * FROM bank_import_batches WHERE id=?",
                               (batch_id,)).fetchone()
            result = _serialize_import_batch(batch, account["name"])
            _audit(db, "imports", "creation", "lot_import", batch_id,
                   parsed["filename"],
                   after={"account_id": account["id"], "counts": counts,
                          "milestone_id": milestone_id,
                          "lines_total": len(parsed["lines"])},
                   origin="import")
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify({"ok": True, "batch": result, "counts": counts,
                    "milestone_id": milestone_id}), 201


@app.post("/api/bank-import/batches/<int:batch_id>/cancel")
def bank_import_cancel(batch_id: int):
    """Annule un lot d'import en bloc : créées supprimées, fusionnées restaurées."""
    data = request.get_json(silent=True) or {}
    if data.get("confirm") not in (True, 1, "1", "true", "on"):
        return jsonify({
            "error": "Annuler ce lot d'import en bloc ? Les opérations créées seront "
                     "supprimées et les opérations fusionnées restaurées.",
            "requires_confirmation": True}), 409
    with connect_db() as db:
        batch = db.execute("SELECT * FROM bank_import_batches WHERE id=?",
                           (batch_id,)).fetchone()
        if batch is None:
            return jsonify(error="Lot d'import introuvable."), 404
        if batch["status"] == "cancelled":
            return jsonify(error="Ce lot d'import est déjà annulé."), 409
        if batch["milestone_id"]:
            milestone = db.execute(
                "SELECT * FROM account_balance_milestones WHERE id=?",
                (batch["milestone_id"],)).fetchone()
            if milestone is not None and int(milestone["confirmed"] or 0) == 1:
                return jsonify(error="Le jalon créé par cet import est confirmé : "
                                     "rouvrez-le d'abord (Comptes → Rapprochement) "
                                     "avant d'annuler le lot."), 409
        items = db.execute(
            "SELECT * FROM bank_import_items WHERE batch_id=? ORDER BY id DESC",
            (batch_id,)).fetchall()
        for item in items:
            tx = db.execute("SELECT * FROM transactions WHERE id=?",
                            (item["transaction_id"],)).fetchone()
            if tx is not None and _pointage_status(tx) == "rapprochee":
                return jsonify(error="Une opération de ce lot est rapprochée dans un "
                                     "jalon confirmé : rouvrez ce jalon avant "
                                     "d'annuler le lot."), 409
        removed = restored = 0
        for item in items:
            tx = db.execute("SELECT * FROM transactions WHERE id=?",
                            (item["transaction_id"],)).fetchone()
            if tx is None:
                continue
            try:
                previous = json.loads(item["previous_json"] or "{}")
            except ValueError:
                previous = {}
            if item["action"] in ("created", "transfer_created"):
                if tx["kind"] == "transfer" and int(tx["validated"] or 0) == 1:
                    _apply_transfer_balances(db, tx["account_id"],
                                             tx["transfer_account_id"],
                                             tx["amount"], sign=-1)
                db.execute("DELETE FROM transactions WHERE id=?", (tx["id"],))
                removed += 1
            elif item["action"] in ("merged", "recurrence_validated"):
                db.execute(
                    "UPDATE transactions SET date=?, validated=?, pointage_status=?, "
                    "pointed_at=CASE WHEN ?='pointee' THEN pointed_at ELSE '' END, "
                    "source_key=?, origin=?, member=?, notes=?, imputation_month=? "
                    "WHERE id=?",
                    (previous.get("date") or tx["date"],
                     int(previous.get("validated") or 0),
                     previous.get("pointage_status") or "saisie",
                     previous.get("pointage_status") or "saisie",
                     previous.get("source_key"), previous.get("origin") or "",
                     previous.get("member") or "", previous.get("notes") or "",
                     previous.get("imputation_month") or tx["imputation_month"],
                     tx["id"]))
                restored += 1
        if batch["milestone_id"]:
            db.execute("DELETE FROM account_balance_milestones WHERE id=? AND confirmed=0",
                       (batch["milestone_id"],))
        db.execute(
            "UPDATE bank_import_batches SET status='cancelled', "
            "cancelled_at=CURRENT_TIMESTAMP WHERE id=?", (batch_id,))
        saved = db.execute("SELECT * FROM bank_import_batches WHERE id=?",
                           (batch_id,)).fetchone()
        account = db.execute("SELECT name FROM savings_accounts WHERE id=?",
                             (batch["account_id"],)).fetchone()
        result = _serialize_import_batch(saved, account["name"] if account else "")
        _audit(db, "imports", "annulation", "lot_import", batch_id,
               batch["filename"],
               before={"status": batch["status"]},
               after={"status": "cancelled", "removed": removed,
                      "restored": restored},
               origin="import")
    return jsonify({"ok": True, "batch": result, "removed": removed, "restored": restored})


# ---------------------------------------------------------------------------
# Entretien du foyer (Lot 1, §8.2/§8.3/§8.4) : journal, export, qualité
# ---------------------------------------------------------------------------
# Noyau toujours actif : journalisation et export ne dépendent pas du
# plugin. L'écran intégré « Entretien du foyer » (plugin activable,
# actif par défaut) consulte ces routes ; la qualité des données est
# gardée par l'activation du plugin. Aucune route ne modifie ni ne
# supprime une entrée du journal. La restauration proposée est une
# restauration de TEST dans un foyer isolé : pas d'écrasement de la
# production depuis cet écran.

def _entretien_plugins_payload(db: sqlite3.Connection) -> list[dict]:
    return [{"id": item["id"], "version": item["version"]}
            for item in _modules_payload(db)]


def _entretien_household_label() -> str:
    identity = _module_current_user()
    return identity.get("household_label") or "Foyer"


def _entretien_manifest(db: sqlite3.Connection) -> dict:
    collected = maintenance.collect_export(
        db, household_id=_module_household_id())
    return maintenance.build_manifest(
        app_version=str(versions.charger().get("version_actuelle") or ""),
        core_version=plugins.CORE_VERSION,
        plugins=_entretien_plugins_payload(db),
        household_label=_entretien_household_label(),
        counters=collected["counters"])


@app.get("/api/entretien/journal")
def entretien_journal():
    """Consultation filtrée du journal d'audit, isolée par foyer."""
    with connect_db() as db:
        result = maintenance.query_audit(
            db, household_id=_module_household_id(),
            date_from=clean_text(request.args.get("from"), 10),
            date_to=clean_text(request.args.get("to"), 10),
            domain=clean_text(request.args.get("domain"), 60),
            action=clean_text(request.args.get("action"), 60),
            actor=clean_text(request.args.get("actor"), 160),
            search=clean_text(request.args.get("q"), 160),
            limit=request.args.get("limit", 200, type=int) or 200,
            offset=request.args.get("offset", 0, type=int) or 0)
    result["demo"] = _demo_mode()
    return jsonify(result)


@app.get("/api/entretien/journal/export.csv")
def entretien_journal_export():
    """Export CSV du journal (mêmes filtres). Lecture seule."""
    with connect_db() as db:
        content = maintenance.audit_csv(
            db, household_id=_module_household_id(),
            date_from=clean_text(request.args.get("from"), 10),
            date_to=clean_text(request.args.get("to"), 10),
            domain=clean_text(request.args.get("domain"), 60),
            action=clean_text(request.args.get("action"), 60),
            actor=clean_text(request.args.get("actor"), 160),
            search=clean_text(request.args.get("q"), 160))
    return app.response_class(
        content, mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition":
                 "attachment; filename=journal-changements.csv"})


@app.get("/api/entretien/export/manifeste")
def entretien_export_manifest():
    """Manifeste de l'export complet : versions, compteurs, exclusions."""
    with connect_db() as db:
        manifest = _entretien_manifest(db)
    return jsonify({"manifest": manifest, "demo": _demo_mode()})


@app.get("/api/entretien/export")
def entretien_export_download():
    """Archive ZIP de l'export complet du foyer, sans secrets.

    Jamais en démo (§8.2) ; journalisée avant construction pour que
    l'archive contienne sa propre trace d'export.
    """
    if _demo_mode():
        return jsonify(
            error="L'export complet du foyer n'est pas disponible en mode "
                  "démo (données fictives) ; le manifeste et la "
                  "restauration de test restent consultables.",
            demo_readonly=True), 403
    with connect_db() as db:
        _audit(db, "export", "export", "export_foyer", "",
               "Export complet du foyer")
        content, manifest = maintenance.build_export_zip(
            db, household_id=_module_household_id(),
            app_version=str(versions.charger().get("version_actuelle") or ""),
            core_version=plugins.CORE_VERSION,
            plugins=_entretien_plugins_payload(db),
            household_label=_entretien_household_label())
    stamp = manifest["generated_at"][:10]
    return send_file(
        io.BytesIO(content), mimetype="application/zip",
        as_attachment=True,
        download_name=f"gestimenage-export-foyer-{stamp}.zip")


@app.post("/api/entretien/restauration-test")
def entretien_restore_test():
    """Restauration de test : archive importée dans un foyer isolé.

    Deux sources : l'export actuel du foyer (``source=actuel``) ou une
    archive déposée. Aucune écriture dans la base en service, donc
    autorisée en démo sur données fictives. Rapport de contrôle :
    compteurs manifeste vs restauré, écarts, intégrité.
    """
    upload = request.files.get("archive")
    with connect_db() as db:
        if upload is not None and upload.filename:
            content = upload.read()
            source_label = clean_text(upload.filename, 160)
        else:
            content, _manifest = maintenance.build_export_zip(
                db, household_id=_module_household_id(),
                app_version=str(versions.charger().get("version_actuelle") or ""),
                core_version=plugins.CORE_VERSION,
                plugins=_entretien_plugins_payload(db),
                household_label=_entretien_household_label())
            source_label = "Export actuel du foyer"
        try:
            report = maintenance.restore_test(db, content)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        _audit(db, "export", "restauration_test", "export_foyer", "",
               source_label,
               after={"ok": report["ok"], "gaps": report["gaps"],
                      "total_rows": report["manifest"]["total_rows"]})
    report["demo"] = _demo_mode()
    return jsonify(report)


def _entretien_quality_guard(db: sqlite3.Connection):
    if _module_enabled(db, "entretien"):
        return None
    return jsonify(
        error="L'option Entretien du foyer n'est pas activée pour ce "
              "foyer. Activez-la dans Paramètres > Plugins.",
        module_disabled=True), 403


@app.get("/api/entretien/qualite")
def entretien_quality():
    """Constats qualité v1 (§8.4), écarts de rapprochement du cœur inclus."""
    with connect_db() as db:
        blocked = _entretien_quality_guard(db)
        if blocked:
            return blocked
        accounts = _active_savings_accounts(db)
        summaries = [_reconciliation(db, account) for account in accounts]
        result = maintenance.compute_findings(
            db, household_id=_module_household_id(),
            reconciliation=summaries)
    result["demo"] = _demo_mode()
    return jsonify(result)


@app.post("/api/entretien/qualite/ignorer")
def entretien_quality_ignore():
    """Ignore un constat avec mémoire (clé + empreinte des données)."""
    data = request.get_json(silent=True) or {}
    key = clean_text(data.get("key"), 200)
    fingerprint = clean_text(data.get("fingerprint"), 64)
    if not key or not fingerprint:
        return jsonify(error="Constat à ignorer non identifié."), 400
    with connect_db() as db:
        blocked = _entretien_quality_guard(db)
        if blocked:
            return blocked
        result = maintenance.ignore_finding(
            db, household_id=_module_household_id(), finding_key=key,
            fingerprint=fingerprint, actor=_audit_actor(),
            note=clean_text(data.get("note"), 300))
        _audit(db, "qualite", "ignorer", "constat_qualite", key,
               key, after={"fingerprint": fingerprint})
    return jsonify(result)


def _property_number(value, label: str, maximum: float | None = None, allow_zero: bool = False) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} doit être un nombre.")
    if number < 0 or (not allow_zero and number == 0):
        raise ValueError(f"{label} doit être supérieur à zéro.")
    if maximum is not None and number > maximum:
        raise ValueError(f"{label} dépasse la valeur maximale autorisée.")
    return round(number, 2)


def _market_snapshot(value: object) -> str:
    """Valide et sérialise l'instantané d'estimation de marché (ou '' si absent)."""
    if not isinstance(value, dict) or not value:
        return ""

    def nombre(cle: str) -> float | None:
        brut = value.get(cle)
        if brut in (None, ""):
            return None
        try:
            return float(brut)
        except (TypeError, ValueError):
            return None

    def entier(cle: str) -> int | None:
        brut = nombre(cle)
        return int(round(brut)) if brut is not None else None

    estimate_value = nombre("estimate_value")
    if estimate_value is None or estimate_value <= 0:
        return ""
    details = value.get("market_advice_detail")
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except ValueError:
            details = []
    if not isinstance(details, list):
        details = []
    conseil = clean_text(value.get("market_advice"), 40)
    if conseil not in ("Plutôt garder", "Envisager la vente", "À surveiller"):
        conseil = ""
    snapshot = {
        "estimate_value": round(estimate_value, 2),
        "estimate_low": nombre("estimate_low"),
        "estimate_high": nombre("estimate_high"),
        "market_year": entier("market_year"),
        "market_median": nombre("market_median"),
        "market_median_year": entier("market_median_year"),
        "market_median_unit": clean_text(value.get("market_median_unit"), 10),
        "market_scope": clean_text(value.get("market_scope"), 40),
        "market_scope_label": clean_text(value.get("market_scope_label"), 180),
        "market_change_1y": nombre("market_change_1y"),
        "market_change_5y": nombre("market_change_5y"),
        "market_trend": clean_text(value.get("market_trend"), 240),
        "market_advice": conseil,
        "market_advice_detail": [clean_text(item, 400) for item in details if clean_text(item, 400)][:20],
        "market_method": clean_text(value.get("market_method"), 600),
        "market_confidence": clean_text(value.get("market_confidence"), 20),
        "market_note": clean_text(value.get("market_note"), 600),
        "market_source": clean_text(value.get("market_source"), 200),
        "market_disclaimer": clean_text(value.get("market_disclaimer"), 400),
        "market_fetched_at": clean_text(value.get("market_fetched_at"), 40),
        "type_retenu": clean_text(value.get("type_retenu"), 10),
        "type_libelle": clean_text(value.get("type_libelle"), 140),
        "transactions_reference": entier("transactions_reference"),
        "commune_name": clean_text(value.get("commune_name"), 120),
        "nis_code": clean_text(value.get("nis_code"), 5),
    }
    return json.dumps(snapshot, ensure_ascii=False)


def _property_dict(row: sqlite3.Row, owners: list[dict] | None = None, tenancies: dict | None = None) -> dict:
    item = dict(row)
    brut = item.pop("market_json", "") or ""
    marche_snapshot = None
    if brut:
        try:
            marche_snapshot = json.loads(brut)
        except ValueError:
            marche_snapshot = None
    item["market"] = marche_snapshot
    sources_brutes = item.pop("energy_sources", "") or ""
    sources: list[str] = []
    if sources_brutes:
        try:
            charge = json.loads(sources_brutes)
            if isinstance(charge, list):
                sources = [source for source in charge if isinstance(source, str) and source in ENERGY_SOURCES]
        except ValueError:
            sources = []
    item["energy_sources"] = sources
    item["solar_panels"] = int(item.get("solar_panels") or 0)
    item["equipped_kitchen"] = int(item.get("equipped_kitchen") or 0)
    item["garage"] = int(item.get("garage") or 0)
    item["pool"] = int(item.get("pool") or 0)
    item["cellar"] = int(item.get("cellar") or 0)
    item["rent_account"] = item.get("rent_account") or ""
    owners = owners or []
    item["owners"] = owners
    item["member_ids"] = [owner["id"] for owner in owners]
    if owners:
        item["member_name"] = " & ".join(owner["name"] for owner in owners)
    else:
        item["member_name"] = item.get("member_name") or ""
    tenancies = tenancies or {"current": None, "history": []}
    item["current_tenant"] = tenancies.get("current")
    item["tenancy_history_count"] = len(tenancies.get("history", []))
    # Lot 3 : détail structuré, adresse structurée, complétude, valeur expliquée.
    item["detail"] = patrimoine.parse_detail(item.pop("detail_json", "") or "")
    item["structured_address"] = geo.normalize_structured(item)
    if not item["structured_address"]["label"] and item.get("address"):
        item["structured_address"] = geo.parse_free_address(item["address"])
    item["itinerary_url"] = geo.itinerary_url(
        item.get("latitude"), item.get("longitude"), item.get("address") or "")
    item["owners_share"] = patrimoine.owners_share_summary(
        owners, item["detail"].get("external_owners"))
    item["completeness"] = patrimoine.completeness(item)
    item["value_explanation"] = patrimoine.explain_value(item)
    item["disclaimer"] = patrimoine.DISCLAIMER
    return item


def _parse_property_owners(data: dict) -> list[int]:
    raw_owners = data.get("member_ids")
    if raw_owners in (None, ""):
        raw_owners = data.get("member_id")
    if isinstance(raw_owners, (int, float, str)):
        raw_owners = [raw_owners]
    if not isinstance(raw_owners, (list, tuple)):
        raw_owners = []
    member_ids: list[int] = []
    for raw in raw_owners:
        if raw in (None, "", "common"):
            continue
        try:
            member_id = int(raw)
        except (TypeError, ValueError):
            raise ValueError("Les membres propriétaires ne sont pas valides.")
        if member_id not in member_ids:
            member_ids.append(member_id)
    if not member_ids:
        raise ValueError("Choisissez au moins un membre propriétaire du bien.")
    return member_ids


def _validate_property_owners(db: sqlite3.Connection, member_ids: list[int]) -> str | None:
    placeholders = ", ".join("?" for _ in member_ids)
    rows = db.execute(
        f"SELECT id FROM members WHERE active=1 AND id IN ({placeholders})", member_ids
    ).fetchall()
    found = {row["id"] for row in rows}
    if found != set(member_ids):
        return "Un des membres propriétaires sélectionnés est introuvable."
    return None


def _set_property_owners(db: sqlite3.Connection, property_id: int, owners) -> None:
    """Propriétaires avec quote-part % et nature du droit (Lot 3).

    Accepte l'ancien format (liste d'identifiants) et le nouveau
    (liste de dicts member_id/share_pct/right_type).
    """
    db.execute("DELETE FROM property_owners WHERE property_id=?", (property_id,))
    for owner in owners:
        if isinstance(owner, dict):
            member_id = owner["member_id"]
            share = owner.get("share_pct")
            right = owner.get("right_type") or ""
        else:
            member_id, share, right = owner, None, ""
        db.execute(
            "INSERT OR IGNORE INTO property_owners"
            "(property_id, member_id, share_pct, right_type) VALUES(?, ?, ?, ?)",
            (property_id, member_id, share, right),
        )


def _property_owners_map(db: sqlite3.Connection, property_ids: list[int]) -> dict[int, list[dict]]:
    owners: dict[int, list[dict]] = {}
    if not property_ids:
        return owners
    placeholders = ", ".join("?" for _ in property_ids)
    rows = db.execute(
        f"""SELECT o.property_id, m.id, m.name, m.relationship,
                   o.share_pct, o.right_type
            FROM property_owners o
            JOIN members m ON m.id = o.member_id
            WHERE o.property_id IN ({placeholders}) AND m.active = 1
            ORDER BY o.id""",
        property_ids,
    ).fetchall()
    for row in rows:
        owners.setdefault(row["property_id"], []).append(
            {"id": row["id"], "name": row["name"], "relationship": row["relationship"],
             "share_pct": row["share_pct"], "right_type": row["right_type"] or ""}
        )
    return owners


def _property_with_owners(db: sqlite3.Connection, property_id: int) -> dict | None:
    row = db.execute("SELECT * FROM properties WHERE id=? AND active=1", (property_id,)).fetchone()
    if not row:
        return None
    owners = _property_owners_map(db, [property_id]).get(property_id, [])
    tenancies = _property_tenancies_map(db, [property_id]).get(property_id, {"current": None, "history": []})
    item = _property_dict(row, owners, tenancies)
    try:
        item["documents_count"] = db.execute(
            "SELECT COUNT(*) FROM property_documents WHERE property_id=?",
            (property_id,)).fetchone()[0]
    except sqlite3.OperationalError:
        item["documents_count"] = 0
    item["completeness"] = patrimoine.completeness(item)
    return item


def property_payload(data: dict) -> dict:
    name = clean_text(data.get("name"), 140)
    if not name:
        raise ValueError("Indiquez le nom ou la désignation du bien.")
    owners = patrimoine.parse_owners(data)
    member_ids = [owner["member_id"] for owner in owners]
    member_id = member_ids[0]
    origin = clean_text(data.get("origin"), 40) or "Achat"
    if origin not in PROPERTY_ORIGINS:
        raise ValueError("Choisissez une origine valide ("
                         + ", ".join(PROPERTY_ORIGINS) + ").")
    property_type = clean_text(data.get("property_type"), 40) or "Maison"
    if property_type not in PROPERTY_TYPES:
        raise ValueError("Choisissez un type de bien valide.")
    try:
        purchase_value = round(float(data.get("purchase_value") or 0), 2)
        current_value = round(float(data.get("current_value") or 0), 2)
    except (TypeError, ValueError):
        raise ValueError("Les valeurs d’achat et actuelle doivent être des nombres.")
    if purchase_value < 0 or current_value < 0:
        raise ValueError("Les valeurs d’un bien ne peuvent pas être négatives.")
    state = clean_text(data.get("state"), 40) or "Bon"
    if state not in PROPERTY_STATES:
        raise ValueError("Choisissez un état valide pour le bien.")
    has_loan = 1 if data.get("has_loan") in (True, 1, "1", "true", "on") else 0
    loan_start = clean_text(data.get("loan_start"), 10)
    loan_end = clean_text(data.get("loan_end"), 10)
    loan_amount = None
    loan_monthly = None
    if has_loan:
        if not loan_start or not loan_end:
            raise ValueError("Indiquez la date de début et la date de fin de l’emprunt.")
        try:
            start = datetime.strptime(loan_start, "%Y-%m-%d").date()
            end = datetime.strptime(loan_end, "%Y-%m-%d").date()
        except ValueError:
            raise ValueError("Les dates de l’emprunt ne sont pas valides.")
        if end < start:
            raise ValueError("La date de fin de l’emprunt doit être postérieure à la date de début.")
        loan_amount = _property_number(data.get("loan_amount"), "Le montant emprunté", maximum=100_000_000)
        loan_monthly = _property_number(data.get("loan_monthly"), "La mensualité de l’emprunt", maximum=1_000_000)
    else:
        loan_start = ""
        loan_end = ""

    address = clean_text(data.get("address"), 240)
    notes = clean_text(data.get("notes"), 500)

    surface_m2 = _property_number(data.get("surface_m2"), "La surface (m²)", maximum=5_000_000)
    bedrooms = None
    if data.get("bedrooms") not in (None, ""):
        try:
            bedrooms = int(float(data.get("bedrooms")))
        except (TypeError, ValueError):
            raise ValueError("Le nombre de chambres doit être un nombre entier.")
        if bedrooms < 1 or bedrooms > 50:
            raise ValueError("Le nombre de chambres doit être compris entre 1 et 50.")
    land_length = _property_number(data.get("land_length"), "La longueur du terrain", maximum=100_000)
    land_width = _property_number(data.get("land_width"), "La largeur du terrain", maximum=100_000)
    land_depth = _property_number(data.get("land_depth"), "La profondeur du terrain", maximum=100_000)

    facades = None
    if data.get("facades") not in (None, ""):
        try:
            facades = int(float(data.get("facades")))
        except (TypeError, ValueError):
            raise ValueError("Le nombre de façades doit être un nombre entier.")
        if facades < 1 or facades > 8:
            raise ValueError("Le nombre de façades doit être compris entre 1 et 8.")
    floor_number = clean_text(data.get("floor_number"), 20)

    land_status = clean_text(data.get("land_status"), 30)
    if land_status and land_status not in LAND_STATUSES:
        raise ValueError("Choisissez un statut de terrain valide (À bâtir ou Autre).")

    occupancy = clean_text(data.get("occupancy"), 40)
    if occupancy and occupancy not in OCCUPANCY_STATUSES:
        raise ValueError("Choisissez une occupation valide (Résidence principale, Seconde résidence ou En location).")
    lease_type = clean_text(data.get("lease_type"), 40)
    rent_amount = _property_number(data.get("rent_amount"), "Le loyer mensuel", maximum=100_000)
    rent_charges = None
    rent_account = ""
    if occupancy == "En location":
        if not lease_type:
            raise ValueError("Précisez le type de bail (Bail classique, AIS (social), RBnB ou Autre).")
        if lease_type not in LEASE_TYPES:
            raise ValueError("Choisissez un type de bail valide.")
        if rent_amount is None:
            raise ValueError("Indiquez le montant mensuel du loyer.")
        # Charges locatives : elles ne concernent que les appartements en location.
        # Elles sont encaissées pour le syndic et ne constituent pas un revenu.
        if property_type == "Appartement":
            rent_charges = _property_number(
                data.get("rent_charges"),
                "Les charges mensuelles imputées au locataire",
                maximum=100_000,
                allow_zero=True,
            )
        else:
            rent_charges = None
        # Compte bancaire du propriétaire sur lequel le locataire verse le loyer (facultatif).
        rent_account = clean_text(data.get("rent_account"), 60)
    else:
        lease_type = ""
        rent_amount = None
        rent_charges = None
        rent_account = ""

    # Champs spécifiques au type de bien : on efface ce qui ne s'applique pas.
    if property_type == "Terrain":
        if not land_status:
            land_status = "À bâtir"
    else:
        land_length = land_width = land_depth = None
        land_status = ""
    if property_type not in ("Maison", "Villa"):
        facades = None
    if property_type != "Appartement":
        floor_number = ""
    if property_type not in HOME_PROPERTY_TYPES:
        occupancy = ""
        lease_type = ""
        rent_amount = None
        rent_charges = None
        rent_account = ""

    cadastral_income = _property_number(
        data.get("cadastral_income"), "Le revenu cadastral", maximum=1_000_000, allow_zero=True
    )
    land_area_m2 = _property_number(data.get("land_area_m2"), "La surface du terrain", maximum=5_000_000)
    solar_panels = _flag(data.get("solar_panels"))
    garage = _flag(data.get("garage"))
    pool = _flag(data.get("pool"))
    cellar = _flag(data.get("cellar"))
    pool_type = clean_text(data.get("pool_type"), 30)
    if pool:
        if pool_type and pool_type not in POOL_TYPES:
            raise ValueError("Choisissez un type de piscine valide (Extérieure, Intérieure, Semi-enterrée ou Autre).")
        if not pool_type:
            pool_type = "Extérieure"
    else:
        pool_type = ""
    peb = clean_text(data.get("peb"), 10)
    if peb and peb not in PEB_LABELS:
        raise ValueError("Choisissez une valeur PEB valide (de A+++ à G).")
    raw_sources = data.get("energy_sources")
    if isinstance(raw_sources, str):
        try:
            raw_sources = json.loads(raw_sources)
        except ValueError:
            raw_sources = [raw_sources]
    if raw_sources in (None, ""):
        raw_sources = []
    if not isinstance(raw_sources, (list, tuple)):
        raise ValueError("Les sources d’énergie ne sont pas valides.")
    sources_retenues: list[str] = []
    for source in raw_sources:
        nom = clean_text(source, 40)
        if not nom:
            continue
        if nom not in ENERGY_SOURCES:
            raise ValueError(f"Source d’énergie inconnue : {nom}.")
        if nom not in sources_retenues:
            sources_retenues.append(nom)
    sources_retenues = [source for source in ENERGY_SOURCES if source in sources_retenues]
    energy_sources = json.dumps(sources_retenues, ensure_ascii=False) if sources_retenues else ""
    standing = clean_text(data.get("standing"), 20)
    if standing and standing not in PROPERTY_STANDING:
        raise ValueError("Choisissez un statut de bien valide (Modeste, Normal, Élevé ou Prestigieux).")
    equipped_kitchen = _flag(data.get("equipped_kitchen"))
    garage_area_m2 = _property_number(data.get("garage_area_m2"), "La surface du garage", maximum=100_000)
    cellar_area_m2 = _property_number(data.get("cellar_area_m2"), "La surface des caves", maximum=100_000)
    parking_area_m2 = _property_number(data.get("parking_area_m2"), "La surface des places de parking", maximum=100_000)
    annexes = clean_text(data.get("annexes"), 300)
    purchase_year = None
    if data.get("purchase_year") not in (None, ""):
        try:
            purchase_year = int(float(data.get("purchase_year")))
        except (TypeError, ValueError):
            raise ValueError("L’année d’acquisition doit être une année valide.")
        if purchase_year < 1900 or purchase_year > date.today().year:
            raise ValueError("L’année d’acquisition doit être comprise entre 1900 et l’année en cours.")
    if garage_area_m2:
        garage = 1
    if cellar_area_m2:
        cellar = 1
    if property_type not in HOME_PROPERTY_TYPES:
        bedrooms = None
        land_area_m2 = None
        solar_panels = garage = pool = cellar = 0
        pool_type = ""
        peb = ""
        energy_sources = ""
        standing = ""
        equipped_kitchen = 0
        garage_area_m2 = cellar_area_m2 = parking_area_m2 = None
        annexes = ""

    latitude = data.get("latitude")
    longitude = data.get("longitude")
    if latitude in (None, "") or longitude in (None, ""):
        latitude = longitude = None
    else:
        try:
            latitude = round(float(latitude), 7)
            longitude = round(float(longitude), 7)
        except (TypeError, ValueError):
            raise ValueError("Coordonnées géographiques invalides.")
        if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
            raise ValueError("Coordonnées géographiques hors limites.")
    commune_name = clean_text(data.get("commune_name"), 120)
    nis_code = clean_text(data.get("nis_code"), 5)
    if nis_code and (not nis_code.isdigit() or len(nis_code) != 5):
        nis_code = ""

    # Lot 3 : socle approfondi validé par patrimoine.extra_fields.
    # Surface totale de référence pour déduire % <-> m² des zones.
    total_m2 = surface_m2 if property_type == "Terrain" else (
        land_area_m2 or surface_m2)
    if property_type == "Terrain" and not total_m2 and land_length and land_width:
        total_m2 = round(land_length * land_width, 2)
    extra = patrimoine.extra_fields(
        {**data, "latitude": latitude, "longitude": longitude},
        property_type, total_m2)
    detail = extra.pop("_detail")
    structured = extra.pop("_structured_address")
    if structured["label"]:
        address = structured["label"]
    return {
        "member_id": member_id,
        "member_ids": member_ids,
        "owners": owners,
        **extra,
        "name": name,
        "address": address,
        "origin": origin,
        "property_type": property_type,
        "purchase_value": purchase_value,
        "current_value": current_value,
        "state": state,
        "has_loan": has_loan,
        "loan_start": loan_start,
        "loan_end": loan_end,
        "loan_amount": loan_amount,
        "loan_monthly": loan_monthly,
        "notes": notes,
        "surface_m2": surface_m2,
        "bedrooms": bedrooms,
        "land_length": land_length,
        "land_width": land_width,
        "land_depth": land_depth,
        "facades": facades,
        "floor_number": floor_number,
        "land_status": land_status,
        "occupancy": occupancy,
        "lease_type": lease_type,
        "rent_amount": rent_amount,
        "rent_charges": rent_charges,
        "rent_account": rent_account,
        "cadastral_income": cadastral_income,
        "land_area_m2": land_area_m2,
        "solar_panels": solar_panels,
        "garage": garage,
        "pool": pool,
        "pool_type": pool_type,
        "cellar": cellar,
        "peb": peb,
        "energy_sources": energy_sources,
        "standing": standing,
        "equipped_kitchen": equipped_kitchen,
        "garage_area_m2": garage_area_m2,
        "cellar_area_m2": cellar_area_m2,
        "parking_area_m2": parking_area_m2,
        "annexes": annexes,
        "purchase_year": purchase_year,
        "latitude": latitude,
        "longitude": longitude,
        "commune_name": commune_name,
        "nis_code": nis_code,
        "market_json": _market_snapshot(data.get("market")),
    }


def _parse_iso_date(value: object, label: str) -> str:
    text = clean_text(value, 10)
    if not text:
        return ""
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"{label} n’est pas une date valide.")
    return text


def _tenancy_household(data: object) -> list[dict]:
    if data in (None, ""):
        return []
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            raise ValueError("La composition du ménage n’est pas valide.")
    if not isinstance(data, (list, tuple)):
        raise ValueError("La composition du ménage n’est pas valide.")
    household: list[dict] = []
    for item in data:
        if not isinstance(item, dict):
            raise ValueError("La composition du ménage n’est pas valide.")
        first_name = clean_text(item.get("first_name"), 80)
        last_name = clean_text(item.get("last_name"), 80)
        if not first_name and not last_name:
            continue
        birth_date = _parse_iso_date(item.get("birth_date"), "La date de naissance d’une personne du ménage")
        relationship = clean_text(item.get("relationship"), 40)
        if relationship and relationship not in TENANT_HOUSEHOLD_LINKS:
            relationship = ""
        household.append({
            "first_name": first_name,
            "last_name": last_name,
            "birth_date": birth_date,
            "relationship": relationship,
        })
    return household


def _tenancy_payload(data: dict, property_row: sqlite3.Row) -> dict:
    first_name = clean_text(data.get("first_name"), 80)
    last_name = clean_text(data.get("last_name"), 80)
    if not first_name or not last_name:
        raise ValueError("Indiquez le prénom et le nom du locataire.")
    birth_date = _parse_iso_date(data.get("birth_date"), "La date de naissance")
    marital_status = clean_text(data.get("marital_status"), 40)
    if marital_status and marital_status not in TENANT_MARITAL_STATUSES:
        raise ValueError("Choisissez un état civil valide.")
    household = _tenancy_household(data.get("household"))
    start_date = _parse_iso_date(data.get("start_date"), "La date de début d’occupation")
    if not start_date:
        raise ValueError("Indiquez la date de début d’occupation.")
    try:
        confidence = int(data.get("confidence", 3))
    except (TypeError, ValueError):
        raise ValueError("L’indicateur de confiance doit être un nombre de 1 à 5.")
    if confidence not in TENANT_CONFIDENCE_LABELS:
        raise ValueError("L’indicateur de confiance doit être compris entre 1 et 5.")
    comment = clean_text(data.get("comment"), 500)
    tenant_email = clean_text(data.get("tenant_email"), 160)
    if tenant_email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", tenant_email):
        raise ValueError("L’adresse e-mail du locataire n’est pas valide.")
    tenant_phone = clean_text(data.get("tenant_phone"), 60)
    raw_due_day = data.get("rent_due_day")
    if raw_due_day in (None, ""):
        rent_due_day = 1
    else:
        try:
            rent_due_day = int(float(raw_due_day))
        except (TypeError, ValueError):
            raise ValueError("Le jour d’échéance du loyer doit être un nombre entier.")
        if rent_due_day < 1 or rent_due_day > 31:
            raise ValueError("Le jour d’échéance du loyer doit être compris entre 1 et 31.")
    manager_type = clean_text(data.get("manager_type"), 60) or RENTAL_MANAGER_TYPES[0]
    if manager_type not in RENTAL_MANAGER_TYPES:
        raise ValueError("Choisissez un mode de gestion valide (Propriétaire, Agence immobilière / expert ou Agence sociale).")
    agency_name = agency_contact = agency_phone = agency_email = agency_address = ""
    if manager_type != RENTAL_MANAGER_TYPES[0]:
        agency_name = clean_text(data.get("agency_name"), 140)
        if not agency_name:
            raise ValueError("Indiquez le nom de l’agence qui gère la location.")
        agency_contact = clean_text(data.get("agency_contact"), 120)
        agency_phone = clean_text(data.get("agency_phone"), 60)
        agency_email = clean_text(data.get("agency_email"), 160)
        if agency_email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", agency_email):
            raise ValueError("L’adresse e-mail de l’agence n’est pas valide.")
        agency_address = clean_text(data.get("agency_address"), 240)
    property_rent = round(float(property_row["rent_amount"] or 0), 2)
    rent_base = _property_number(data.get("rent_base"), "Le loyer de base", maximum=100_000)
    if rent_base is None:
        rent_base = property_rent if property_rent > 0 else None
    index_base = _property_number(data.get("index_base"), "L’indice santé de base", maximum=10_000)
    index_current = _property_number(data.get("index_current"), "Le dernier indice santé", maximum=10_000)
    index_month = clean_text(data.get("index_month"), 7)
    if index_month:
        if not re.fullmatch(r"\d{4}-\d{2}", index_month) or not 1 <= int(index_month[5:7]) <= 12:
            raise ValueError("Le mois du dernier indice santé n’est pas valide (format AAAA-MM).")
    auto_index = _flag(data.get("auto_index", 1))
    # Loyer à payer : NULL = loyer calculé (loyer indexé si l’indexation automatique
    # s’applique, sinon loyer de base). Une valeur enregistrée est un ajustement du
    # propriétaire (geste commercial ou majoration) qui prime sur le calcul.
    rent_payable = _property_number(data.get("rent_payable"), "Le loyer à payer", maximum=100_000)
    # Charges locatives : réservées aux appartements en location (provisions remises au syndic,
    # ventilées à part des loyers et non comptées comme revenu).
    if (property_row["property_type"] or "") == "Appartement":
        if "rent_charges" in data:
            rent_charges = _property_number(
                data.get("rent_charges"), "Les charges locatives mensuelles", maximum=100_000, allow_zero=True
            )
        else:
            rent_charges = property_row["rent_charges"]
    else:
        rent_charges = None
    is_ais = (property_row["lease_type"] or "") == "AIS (social)"
    deposit_amount = None
    deposit_type = ""
    deposit_date = ""
    if not is_ais:
        deposit_amount = _property_number(
            data.get("deposit_amount"), "La garantie locative", maximum=10_000_000, allow_zero=True
        )
        deposit_type = clean_text(data.get("deposit_type"), 60)
        if deposit_type and deposit_type not in TENANT_DEPOSIT_TYPES:
            raise ValueError("Choisissez un type de garantie locative valide.")
        deposit_date = _parse_iso_date(data.get("deposit_date"), "La date de constitution de la garantie locative")
        if deposit_amount and deposit_amount > 0 and not deposit_type:
            raise ValueError("Précisez le type de garantie locative.")
    return {
        "first_name": first_name,
        "last_name": last_name,
        "birth_date": birth_date,
        "marital_status": marital_status,
        "household_json": json.dumps(household, ensure_ascii=False) if household else "",
        "start_date": start_date,
        "confidence": confidence,
        "comment": comment,
        "tenant_email": tenant_email,
        "tenant_phone": tenant_phone,
        "rent_due_day": rent_due_day,
        "manager_type": manager_type,
        "agency_name": agency_name,
        "agency_contact": agency_contact,
        "agency_phone": agency_phone,
        "agency_email": agency_email,
        "agency_address": agency_address,
        "rent_base": rent_base,
        "index_base": index_base,
        "index_current": index_current,
        "index_month": index_month,
        "auto_index": auto_index,
        "rent_payable": rent_payable,
        "rent_charges": rent_charges,
        "deposit_amount": deposit_amount,
        "deposit_type": deposit_type,
        "deposit_date": deposit_date,
    }


def _tenancy_index_metrics(start_date: str, rent_base, index_base, index_current, index_month: str) -> dict:
    """Indexation automatique du loyer sur l’indice santé (anniversaire du bail)."""
    metrics = {
        "index_coefficient": None,
        "indexed_rent": None,
        "next_indexation_date": "",
        "last_anniversary_date": "",
        "index_due": False,
        "years_rented": None,
    }
    try:
        rent_value = float(rent_base or 0)
        base_value = float(index_base or 0)
        current_value = float(index_current or 0)
    except (TypeError, ValueError):
        rent_value = base_value = current_value = 0
    if rent_value > 0 and base_value > 0 and current_value > 0:
        coefficient = round(current_value / base_value, 4)
        metrics["index_coefficient"] = coefficient
        metrics["indexed_rent"] = round(rent_value * coefficient, 2)
    start = None
    if start_date:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
        except ValueError:
            start = None
    if start is None:
        return metrics
    today = date.today()

    def anniversary(year: int) -> date:
        day = min(start.day, calendar.monthrange(year, start.month)[1])
        return date(year, start.month, day)

    years = today.year - start.year - ((today.month, today.day) < (start.month, start.day))
    metrics["years_rented"] = max(0, years)
    if years >= 1:
        year_candidate = today.year
        while year_candidate >= start.year + 1:
            candidate = anniversary(year_candidate)
            if candidate <= today:
                metrics["last_anniversary_date"] = candidate.isoformat()
                break
            year_candidate -= 1
    next_year = max(today.year, start.year + 1)
    while next_year <= start.year + 100:
        candidate = anniversary(next_year)
        if candidate >= today:
            metrics["next_indexation_date"] = candidate.isoformat()
            break
        next_year += 1
    if metrics["last_anniversary_date"] and index_month:
        metrics["index_due"] = index_month[:7] < metrics["last_anniversary_date"][:7]
    return metrics


def _serialize_tenancy(row: sqlite3.Row) -> dict:
    item = dict(row)
    raw_household = item.pop("household_json", "") or ""
    household: list[dict] = []
    if raw_household:
        try:
            parsed = json.loads(raw_household)
            if isinstance(parsed, list):
                household = [entry for entry in parsed if isinstance(entry, dict)]
        except ValueError:
            household = []
    item["household"] = household
    item["full_name"] = f"{item.get('first_name', '')} {item.get('last_name', '')}".strip()
    item["confidence"] = int(item.get("confidence") or 3)
    item["confidence_label"] = TENANT_CONFIDENCE_LABELS.get(item["confidence"], "Correcte")
    item["manager_type"] = item.get("manager_type") or RENTAL_MANAGER_TYPES[0]
    for field in ("agency_name", "agency_contact", "agency_phone", "agency_email", "agency_address"):
        item[field] = item.get(field) or ""
    item["auto_index"] = int(item.get("auto_index") or 0)
    item.update(_tenancy_index_metrics(
        item.get("start_date", ""), item.get("rent_base"), item.get("index_base"),
        item.get("index_current"), item.get("index_month", ""),
    ))
    item["tenant_email"] = item.get("tenant_email") or ""
    item["tenant_phone"] = item.get("tenant_phone") or ""
    try:
        item["rent_due_day"] = min(31, max(1, int(item.get("rent_due_day") or 1)))
    except (TypeError, ValueError):
        item["rent_due_day"] = 1
    # Loyer calculé : loyer indexé si l’indexation automatique s’applique, sinon loyer de base.
    if item["auto_index"] and item.get("indexed_rent"):
        auto_payable = round(float(item["indexed_rent"]), 2)
    else:
        auto_payable = round(float(item.get("rent_base") or 0), 2)
    override_value = None
    raw_payable = item.get("rent_payable")
    if raw_payable not in (None, ""):
        try:
            override_value = round(float(raw_payable), 2)
        except (TypeError, ValueError):
            override_value = None
    # Un ajustement égal au loyer calculé n’en est pas un : le loyer reste automatique.
    adjusted = override_value is not None and abs(override_value - auto_payable) > 0.005
    effective = override_value if adjusted else auto_payable
    item["rent_payable_auto"] = auto_payable
    item["rent_payable_override"] = override_value if adjusted else None
    item["rent_payable"] = round(effective, 2)
    item["rent_payable_adjusted"] = adjusted
    item["rent_payable_delta"] = round(effective - auto_payable, 2) if adjusted else 0.0
    # Loyer réellement attendu : le loyer à payer (ajusté ou calculé).
    item["effective_rent"] = round(effective, 2)
    return item


def _property_tenancies_map(db: sqlite3.Connection, property_ids: list[int]) -> dict[int, dict]:
    result = {property_id: {"current": None, "history": []} for property_id in property_ids}
    if not property_ids:
        return result
    placeholders = ", ".join("?" for _ in property_ids)
    rows = db.execute(
        f"""SELECT * FROM property_tenancies WHERE property_id IN ({placeholders})
            ORDER BY CASE WHEN status = 'current' THEN 0 ELSE 1 END,
                     COALESCE(end_date, '') DESC, id DESC""",
        property_ids,
    ).fetchall()
    for row in rows:
        item = _serialize_tenancy(row)
        bucket = result.setdefault(row["property_id"], {"current": None, "history": []})
        if item["status"] == "current":
            if bucket["current"] is None:
                bucket["current"] = item
        else:
            bucket["history"].append(item)
    return result


@app.get("/api/properties/<int:property_id>/tenancies")
def get_property_tenancies(property_id: int):
    with connect_db() as db:
        row = db.execute("SELECT * FROM properties WHERE id=? AND active=1", (property_id,)).fetchone()
        if row is None:
            return jsonify(error="Bien immobilier introuvable."), 404
        tenancies = _property_tenancies_map(db, [property_id]).get(property_id, {"current": None, "history": []})
    info = {
        "id": row["id"],
        "name": row["name"],
        "property_type": row["property_type"],
        "occupancy": row["occupancy"],
        "lease_type": row["lease_type"],
        "rent_amount": row["rent_amount"],
        "rent_charges": row["rent_charges"],
        "is_ais": (row["lease_type"] or "") == "AIS (social)",
    }
    return jsonify({"property": info, "current": tenancies["current"], "history": tenancies["history"]})


@app.put("/api/properties/<int:property_id>/tenancy")
def save_property_tenancy(property_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        row = db.execute("SELECT * FROM properties WHERE id=? AND active=1", (property_id,)).fetchone()
        if row is None:
            return jsonify(error="Bien immobilier introuvable."), 404
        if row["occupancy"] != "En location":
            return jsonify(error="La gestion locative est réservée aux biens en location."), 400
        try:
            fields = _tenancy_payload(data, row)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        columns = (
            "first_name", "last_name", "birth_date", "marital_status", "household_json", "start_date",
            "confidence", "comment", "tenant_email", "tenant_phone", "rent_due_day",
            "manager_type", "agency_name", "agency_contact", "agency_phone",
            "agency_email", "agency_address", "rent_base", "rent_payable", "index_base", "index_current", "index_month",
            "auto_index", "deposit_amount", "deposit_type", "deposit_date",
        )
        current = db.execute(
            "SELECT * FROM property_tenancies WHERE property_id=? AND status='current' ORDER BY id DESC LIMIT 1",
            (property_id,),
        ).fetchone()
        if current is None:
            placeholders = ", ".join("?" for _ in columns)
            cursor = db.execute(
                f"INSERT INTO property_tenancies(property_id, status, {', '.join(columns)}) "
                f"VALUES(?, 'current', {placeholders})",
                (property_id, *[fields[column] for column in columns]),
            )
            tenancy_id = cursor.lastrowid
        else:
            assignments = ", ".join(f"{column}=?" for column in columns)
            db.execute(
                f"UPDATE property_tenancies SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (*[fields[column] for column in columns], current["id"]),
            )
            tenancy_id = current["id"]
        if (row["property_type"] or "") == "Appartement":
            db.execute("UPDATE properties SET rent_charges=? WHERE id=?", (fields["rent_charges"], property_id))
        saved = db.execute("SELECT * FROM property_tenancies WHERE id=?", (tenancy_id,)).fetchone()
    return jsonify(_serialize_tenancy(saved))


@app.post("/api/properties/<int:property_id>/tenancy/exit")
def exit_property_tenancy(property_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        row = db.execute("SELECT * FROM properties WHERE id=? AND active=1", (property_id,)).fetchone()
        if row is None:
            return jsonify(error="Bien immobilier introuvable."), 404
        current = db.execute(
            "SELECT * FROM property_tenancies WHERE property_id=? AND status='current' ORDER BY id DESC LIMIT 1",
            (property_id,),
        ).fetchone()
        if current is None:
            return jsonify(error="Aucun locataire actuel à faire sortir."), 400
        try:
            end_date = _parse_iso_date(data.get("end_date"), "La date de sortie")
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if not end_date:
            end_date = date.today().isoformat()
        if current["start_date"] and end_date < current["start_date"]:
            return jsonify(error="La date de sortie doit être postérieure à la date d’entrée."), 400
        end_reason = clean_text(data.get("end_reason"), 80)
        if end_reason and end_reason not in TENANT_EXIT_REASONS:
            return jsonify(error="Choisissez une raison de sortie valide."), 400
        end_comment = clean_text(data.get("end_comment"), 500)
        db.execute(
            "UPDATE property_tenancies SET status='ended', end_date=?, end_reason=?, end_comment=?, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (end_date, end_reason, end_comment, current["id"]),
        )
        saved = db.execute("SELECT * FROM property_tenancies WHERE id=?", (current["id"],)).fetchone()
    return jsonify(_serialize_tenancy(saved))


# ---- Locations & rentes : échéances, paiements, alertes et courriers ----

def _month_add(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    return total // 12, total % 12 + 1


def _period_label(period: str) -> str:
    try:
        year = int(period[:4])
        month = int(period[5:7])
    except (TypeError, ValueError):
        return str(period or "")
    if not 1 <= month <= 12:
        return str(period or "")
    return f"{MONTHS[month - 1].lower()} {year}"


def _date_fr(iso: str) -> str:
    text = clean_text(iso, 10)
    if not text:
        return ""
    try:
        value = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return text
    return f"{value.day} {MONTHS[value.month - 1].lower()} {value.year}"


def _money_fr(value: object) -> str:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        number = 0.0
    text_value = f"{number:,.2f}".replace(",", " ").replace(".", ",")
    return f"{text_value} €"


def _due_date_for_period(period: str, due_day: int) -> str:
    try:
        year = int(period[:4])
        month = int(period[5:7])
    except (TypeError, ValueError):
        return ""
    if not 1 <= month <= 12:
        return ""
    day = min(max(int(due_day or 1), 1), calendar.monthrange(year, month)[1])
    return date(year, month, day).isoformat()


def _is_business_day(day: date) -> bool:
    """Jour ouvrable retenu pour les loyers : du lundi au vendredi."""
    return day.weekday() < 5


def _shift_business_days(day: date, count: int) -> date:
    """Décale une date de `count` jours ouvrables (négatif pour remonter dans le temps)."""
    current = day
    remaining = abs(int(count))
    step = 1 if count >= 0 else -1
    while remaining:
        current += timedelta(days=step)
        if _is_business_day(current):
            remaining -= 1
    return current


def _rent_due_date_value(due_date: str) -> date | None:
    try:
        return date.fromisoformat(clean_text(due_date, 10))
    except (TypeError, ValueError):
        return None


def _rent_payment_visible_from(due_date: str) -> str:
    """Premier jour où la ligne de paiement d’un mois est proposée à l’utilisateur.

    La ligne apparaît 3 jours ouvrables avant la date d’échéance convenue au bail.
    """
    value = _rent_due_date_value(due_date)
    if value is None:
        return ""
    return _shift_business_days(value, -RENT_PAYMENT_LINE_BUSINESS_DAYS_BEFORE).isoformat()


def _rent_reminder_grace_end(due_date: str) -> str:
    """Dernier jour de tolérance après l’échéance : 5 jours ouvrables."""
    value = _rent_due_date_value(due_date)
    if value is None:
        return ""
    return _shift_business_days(value, RENT_REMINDER_GRACE_BUSINESS_DAYS).isoformat()


def _rent_reminder_late_from(due_date: str) -> str:
    """Premier jour de retard : le 1er jour ouvrable qui suit la tolérance de 5 jours ouvrables."""
    value = _rent_due_date_value(due_date)
    if value is None:
        return ""
    return _shift_business_days(value, RENT_REMINDER_GRACE_BUSINESS_DAYS + 1).isoformat()


def _prorated_rent_for_period(period: str, effective_rent: float, start_date: str) -> tuple[float, int, int]:
    """Loyer du mois d’entrée au prorata des jours occupés.

    Seul le mois d’entrée est concerné : si le bail commence un autre jour que le 1er,
    le loyer attendu de ce mois est réduit à hauteur des jours occupés depuis la date
    d’entrée jusqu’à la fin du mois (jour d’entrée inclus). Exemple : 600 € pour un mois
    de 30 jours et une entrée le 16 → 15 jours occupés → 300 €. Une entrée le 1er laisse
    le loyer complet. Retourne (loyer attendu, jours occupés, jours du mois) ; les jours
    valent 0 quand aucun prorata n’est appliqué.
    """
    expected = round(float(effective_rent or 0), 2)
    try:
        year = int(period[:4])
        month = int(period[5:7])
    except (TypeError, ValueError):
        return expected, 0, 0
    if not 1 <= month <= 12:
        return expected, 0, 0
    start = clean_text(start_date, 10)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start) or start[:7] != period:
        return expected, 0, 0
    try:
        start_day = int(start[8:10])
    except ValueError:
        return expected, 0, 0
    days_in_month = calendar.monthrange(year, month)[1]
    if start_day <= 1 or start_day > days_in_month:
        return expected, 0, 0
    days_occupied = days_in_month - start_day + 1
    return round(expected * days_occupied / days_in_month, 2), days_occupied, days_in_month


def _rental_monthly_charges(property_row) -> float:
    """Charges locatives mensuelles imputées au locataire (appartements en location).

    Elles s’ajoutent au loyer pour former le montant attendu chaque mois ; elles sont
    encaissées pour le syndic et ne constituent pas un revenu locatif.
    """
    if property_row is None:
        return 0.0
    row = dict(property_row)
    if (row.get("property_type") or "") != "Appartement":
        return 0.0
    try:
        value = round(float(row.get("rent_charges") or 0), 2)
    except (TypeError, ValueError):
        return 0.0
    return value if value > 0 else 0.0


def _rental_expected_monthly(effective_rent, charges) -> float:
    """Montant attendu pour un mois complet : loyer attendu + charges locatives."""
    return round(float(effective_rent or 0) + float(charges or 0), 2)


def _add_months_iso(iso: str, months: int) -> str:
    try:
        base = datetime.strptime(clean_text(iso, 10), "%Y-%m-%d").date()
    except ValueError:
        base = date.today()
    year, month = _month_add(base.year, base.month, months)
    day = min(base.day, calendar.monthrange(year, month)[1])
    return date(year, month, day).isoformat()


def _serialize_rent_payment(row: sqlite3.Row) -> dict:
    item = dict(row)
    item["period_label"] = _period_label(item.get("period", ""))
    item["expected_amount"] = round(float(item.get("expected_amount") or 0), 2)
    item["amount"] = round(float(item.get("amount") or 0), 2)
    return item


def _rent_payments_map(db: sqlite3.Connection, property_ids: list[int]) -> dict[int, list[dict]]:
    result: dict[int, list[dict]] = {property_id: [] for property_id in property_ids}
    if not property_ids:
        return result
    placeholders = ", ".join("?" for _ in property_ids)
    rows = db.execute(
        f"SELECT * FROM rent_payments WHERE property_id IN ({placeholders}) ORDER BY period DESC, id DESC",
        property_ids,
    ).fetchall()
    for row in rows:
        result.setdefault(row["property_id"], []).append(_serialize_rent_payment(row))
    return result



def _serialize_rent_archive(row: sqlite3.Row) -> dict:
    item = dict(row)
    for key, target in (("unpaid_months_json", "unpaid_months"), ("periods_json", "periods")):
        raw = item.pop(key, "") or ""
        parsed: list = []
        if raw:
            try:
                value = json.loads(raw)
                if isinstance(value, list):
                    parsed = value
            except ValueError:
                parsed = []
        item[target] = parsed
    item["year"] = int(item.get("year") or 0)
    item["total_paid"] = round(float(item.get("total_paid") or 0), 2)
    item["total_expected"] = round(float(item.get("total_expected") or 0), 2)
    item["unpaid_total"] = round(float(item.get("unpaid_total") or 0), 2)
    item["months_count"] = int(item.get("months_count") or 0)
    item["paid_months"] = int(item.get("paid_months") or 0)
    item["tenant_name"] = item.get("tenant_name") or ""
    item["archived_at"] = item.get("archived_at") or ""
    return item


def _rent_archives_map(db: sqlite3.Connection, property_ids: list[int]) -> dict[int, list[dict]]:
    result: dict[int, list[dict]] = {property_id: [] for property_id in property_ids}
    if not property_ids:
        return result
    placeholders = ", ".join("?" for _ in property_ids)
    rows = db.execute(
        f"SELECT * FROM rent_year_archives WHERE property_id IN ({placeholders}) ORDER BY year DESC",
        property_ids,
    ).fetchall()
    for row in rows:
        result.setdefault(row["property_id"], []).append(_serialize_rent_archive(row))
    return result


def _rental_summary(property_row, owners: list[dict], tenancy_bucket: dict, payments: list[dict], archives: list[dict] | None = None) -> dict:
    """Synthèse locative d’un bien : locataire, loyer attendu, échéances, paiements et alertes.

    Un paiement de loyer n’est JAMAIS créé automatiquement : chaque mois échu sans
    paiement enregistré déclenche une alerte jusqu’à ce que l’utilisateur confirme
    l’encaissement.
    """
    today = date.today()
    today_iso = today.isoformat()
    row = dict(property_row)
    owners = owners or []
    archives = archives or []
    archived_years = sorted({int(item.get("year") or 0) for item in archives if item.get("year")}, reverse=True)
    base = {
        "id": row["id"],
        "name": row.get("name") or "",
        "address": row.get("address") or "",
        "commune_name": row.get("commune_name") or "",
        "property_type": row.get("property_type") or "",
        "lease_type": row.get("lease_type") or "",
        "occupancy": row.get("occupancy") or "",
        "rent_amount": row.get("rent_amount"),
        "rent_charges": row.get("rent_charges"),
        "rent_account": row.get("rent_account") or "",
        "bedrooms": row.get("bedrooms"),
        "surface_m2": row.get("surface_m2"),
        "is_ais": (row.get("lease_type") or "") == "AIS (social)",
        "owners": owners,
        "owner_names": " & ".join(owner["name"] for owner in owners),
        "current_tenant": tenancy_bucket.get("current"),
        "tenancy_history_count": len(tenancy_bucket.get("history") or []),
        "payments": [],
        "periods": [],
        "effective_rent": 0.0,
        "monthly_expected": 0.0,
        "due_day": 1,
        "next_due_date": "",
        "unpaid_count": 0,
        "arrears_months": 0,
        "unpaid_total": 0.0,
        "paid_total": 0.0,
        "oldest_unpaid_period": "",
        "oldest_unpaid_due_date": "",
        "max_delay_days": 0,
        "periods_start": "",
        "months_tracked": 0,
        "reminder_grace_business_days": RENT_REMINDER_GRACE_BUSINESS_DAYS,
        "payment_line_business_days_before": RENT_PAYMENT_LINE_BUSINESS_DAYS_BEFORE,
        "alert": None,
        "reminder_allowed": False,
        "formal_notice_allowed": False,
        "archives": archives,
        "archived_years": archived_years,
        "archivable_years": [],
    }
    current = tenancy_bucket.get("current")
    if not current:
        return base

    effective_rent = round(float(current.get("effective_rent") or current.get("rent_base") or 0), 2)
    # Montant attendu chaque mois : loyer attendu + charges locatives (appartements).
    charges = _rental_monthly_charges(row)
    monthly_expected = _rental_expected_monthly(effective_rent, charges)
    due_day = min(31, max(1, int(current.get("rent_due_day") or 1)))
    start_month = (current.get("start_date") or "")[:7]
    if not re.fullmatch(r"\d{4}-\d{2}", start_month):
        start_month = ""
    current_period_str = f"{today.year}-{today.month:02d}"
    window_year, window_month = _month_add(today.year, today.month, -(RENT_TRACKING_MONTHS - 1))
    window_start = f"{window_year}-{window_month:02d}"
    periods_start = max(window_start, start_month) if start_month else window_start

    current_id = current.get("id")
    start_date_for_prorata = current.get("start_date") or ""
    tenancy_payments = [payment for payment in payments if payment.get("tenancy_id") == current_id]
    payment_by_period: dict[str, dict] = {}
    for payment in tenancy_payments:
        existing = payment_by_period.get(payment["period"])
        if existing is None or payment["id"] > existing["id"]:
            payment_by_period[payment["period"]] = payment

    periods: list[dict] = []
    generated_count = 0
    last_year, last_month = _month_add(today.year, today.month, 1)
    if re.fullmatch(r"\d{4}-\d{2}", periods_start) and periods_start <= f"{last_year}-{last_month:02d}":
        year, month = int(periods_start[:4]), int(periods_start[5:7])
        while (year, month) <= (last_year, last_month):
            period = f"{year}-{month:02d}"
            due_date = _due_date_for_period(period, due_day)
            payment = payment_by_period.get(period)
            visible_from = _rent_payment_visible_from(due_date)
            # La ligne de paiement d’un mois apparaît 3 jours ouvrables avant l’échéance
            # (ou dès qu’un paiement existe déjà pour ce mois). Les mois suivants étant
            # encore plus lointains, on arrête dès qu’un mois n’est pas encore proposé.
            if not payment and visible_from and today_iso < visible_from:
                break
            expected, prorated_days, prorated_month_days = _prorated_rent_for_period(
                period, monthly_expected, start_date_for_prorata
            )
            amount = round(float(payment["amount"]), 2) if payment else 0.0
            if payment and expected > 0 and amount + 0.005 >= expected:
                status = "paid"
            elif payment and amount > 0:
                status = "partial"
            elif due_date and due_date > today_iso:
                status = "upcoming"
            else:
                status = "unpaid"
            remaining = 0.0 if status == "paid" else max(0.0, round(expected - amount, 2))
            grace_end = _rent_reminder_grace_end(due_date)
            late_from = _rent_reminder_late_from(due_date)
            # Tolérance : un mois échu n’est en retard (alerte, relance) qu’après 5 jours ouvrables.
            late = status in ("unpaid", "partial") and bool(late_from) and today_iso >= late_from
            in_grace = (status in ("unpaid", "partial") and bool(due_date)
                        and due_date <= today_iso and not late)
            delay_days = max(0, (today - date.fromisoformat(due_date)).days) if late and due_date else 0
            periods.append({
                "period": period,
                "label": _period_label(period),
                "due_date": due_date,
                "expected": expected,
                "prorated": bool(prorated_days),
                "prorated_days": prorated_days,
                "prorated_month_days": prorated_month_days,
                "paid": bool(payment),
                "amount": amount if payment else 0.0,
                "remaining": remaining,
                "status": status,
                "visible_from": visible_from,
                "grace_end": grace_end,
                "late_from": late_from,
                "in_grace": in_grace,
                "late": late,
                "delay_days": delay_days,
                "payment": payment,
            })
            generated_count += 1
            year, month = _month_add(year, month, 1)

    # Paiements enregistrés pour des mois antérieurs à la fenêtre de suivi : conservés dans l’historique.
    listed = {item["period"] for item in periods}
    for payment in tenancy_payments:
        period = payment.get("period") or ""
        if period in listed or not re.fullmatch(r"\d{4}-\d{2}", period):
            continue
        prorated_expected, prorated_days, prorated_month_days = _prorated_rent_for_period(
            period, monthly_expected, start_date_for_prorata
        )
        expected = prorated_expected if prorated_days else monthly_expected
        amount = round(float(payment.get("amount")), 2)
        if expected > 0 and amount + 0.005 >= expected:
            status = "paid"
        elif amount > 0:
            status = "partial"
        else:
            status = "unpaid"
        due_date = payment.get("due_date") or _due_date_for_period(period, due_day)
        periods.append({
            "period": period,
            "label": _period_label(period),
            "due_date": due_date,
            "expected": expected,
            "prorated": bool(prorated_days),
            "prorated_days": prorated_days,
            "prorated_month_days": prorated_month_days,
            "paid": True,
            "amount": amount,
            "remaining": max(0.0, round(expected - amount, 2)),
            "status": status,
            "visible_from": _rent_payment_visible_from(due_date),
            "grace_end": _rent_reminder_grace_end(due_date),
            "late_from": "",
            "in_grace": False,
            "late": False,
            "delay_days": 0,
            "payment": payment,
        })
    periods.sort(key=lambda item: item["period"], reverse=True)

    # Années de loyers présentes et non encore archivées (proposées au gestionnaire).
    period_years = sorted(
        {int(item["period"][:4]) for item in periods
         if re.fullmatch(r"\d{4}-\d{2}", str(item.get("period") or "")) and item.get("status") != "upcoming"},
        reverse=True,
    )
    base["archivable_years"] = [year for year in period_years if year not in set(archived_years)]

    late_periods = sorted((item for item in periods if item["late"]), key=lambda item: item["period"])
    arrears = len(late_periods)
    unpaid_total = round(sum(item["remaining"] for item in late_periods), 2)
    paid_total = round(sum(item["amount"] for item in periods), 2)
    base.update({
        "effective_rent": effective_rent,
        "monthly_expected": monthly_expected,
        "due_day": due_day,
        "payments": tenancy_payments,
        "periods": periods,
        "months_tracked": generated_count,
        "periods_start": periods_start,
        "unpaid_count": arrears,
        "arrears_months": arrears,
        "unpaid_total": unpaid_total,
        "paid_total": paid_total,
        "oldest_unpaid_period": late_periods[0]["period"] if late_periods else "",
        "oldest_unpaid_due_date": late_periods[0]["due_date"] if late_periods else "",
        "max_delay_days": max((item["delay_days"] for item in late_periods), default=0),
        "reminder_allowed": arrears >= 1,
        "formal_notice_allowed": arrears > 2,
    })
    if arrears > 2:
        base["alert"] = {
            "level": "formal",
            "months": arrears,
            "total": unpaid_total,
            "message": f"{arrears} loyers non enregistrés dans le système ({_money_fr(unpaid_total)}) — plus de 2 mois : mise en demeure possible",
        }
    elif arrears >= 1:
        base["alert"] = {
            "level": "reminder",
            "months": arrears,
            "total": unpaid_total,
            "message": f"{arrears} loyer{'s' if arrears > 1 else ''} non enregistré{'s' if arrears > 1 else ''} dans le système ({_money_fr(unpaid_total)}) — relance recommandée",
        }

    current_item = next((item for item in periods if item["period"] == current_period_str), None)
    current_paid = bool(current_item and current_item["status"] == "paid")
    current_due = _due_date_for_period(current_period_str, due_day)
    next_year, next_month = _month_add(today.year, today.month, 1)
    if not current_paid and current_due and current_due >= today_iso:
        base["next_due_date"] = current_due
    else:
        base["next_due_date"] = _due_date_for_period(f"{next_year}-{next_month:02d}", due_day)
    return base


def _rental_context(db: sqlite3.Connection, property_id: int):
    row = db.execute("SELECT * FROM properties WHERE id=? AND active=1", (property_id,)).fetchone()
    if row is None:
        raise LookupError("Bien immobilier introuvable.")
    owners = _property_owners_map(db, [property_id]).get(property_id, [])
    tenancies = _property_tenancies_map(db, [property_id]).get(property_id, {"current": None, "history": []})
    payments = _rent_payments_map(db, [property_id]).get(property_id, [])
    archives = _rent_archives_map(db, [property_id]).get(property_id, [])
    summary = _rental_summary(row, owners, tenancies, payments, archives)
    return row, owners, summary


def _rental_alerts_count(db: sqlite3.Connection) -> int:
    rows = db.execute("SELECT * FROM properties WHERE active=1 AND occupancy='En location'").fetchall()
    if not rows:
        return 0
    ids = [row["id"] for row in rows]
    tenancies = _property_tenancies_map(db, ids)
    payments = _rent_payments_map(db, ids)
    archives = _rent_archives_map(db, ids)
    count = 0
    for row in rows:
        bucket = tenancies.get(row["id"], {"current": None, "history": []})
        summary = _rental_summary(row, [], bucket, payments.get(row["id"], []), archives.get(row["id"], []))
        if summary.get("alert"):
            count += 1
    return count


@app.get("/api/rentals")
def list_rentals():
    with connect_db() as db:
        rows = db.execute(
            "SELECT * FROM properties WHERE active=1 AND occupancy='En location' ORDER BY name COLLATE NOCASE"
        ).fetchall()
        ids = [row["id"] for row in rows]
        owners = _property_owners_map(db, ids)
        tenancies = _property_tenancies_map(db, ids)
        payments = _rent_payments_map(db, ids)
        archives = _rent_archives_map(db, ids)
    items = [
        _rental_summary(row, owners.get(row["id"], []), tenancies.get(row["id"], {"current": None, "history": []}), payments.get(row["id"], []), archives.get(row["id"], []))
        for row in rows
    ]
    items.sort(key=lambda item: (0 if item["alert"] else 1, item["name"].casefold()))
    return jsonify(items)


@app.get("/api/properties/<int:property_id>/rent-payments")
def get_property_rent_payments(property_id: int):
    with connect_db() as db:
        try:
            _row, _owners, summary = _rental_context(db, property_id)
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
    return jsonify(summary)


def _rent_payment_payload(data: dict) -> dict:
    period = clean_text(data.get("period"), 7)
    if not re.fullmatch(r"\d{4}-\d{2}", period) or not 1 <= int(period[5:7]) <= 12:
        raise ValueError("Choisissez un mois valide (format AAAA-MM).")
    try:
        amount = round(float(data.get("amount")), 2)
    except (TypeError, ValueError):
        raise ValueError("Le montant reçu doit être un nombre.")
    if amount < 0 or amount > 1_000_000:
        raise ValueError("Le montant reçu doit être compris entre 0 et 1 000 000 €.")
    paid_date = _parse_iso_date(data.get("paid_date"), "La date du paiement")
    if not paid_date:
        paid_date = date.today().isoformat()
    method = clean_text(data.get("method"), 40)
    if method and method not in RENT_PAYMENT_METHODS:
        raise ValueError("Choisissez un moyen de paiement valide (Virement, Comptant, Chèque ou Autre).")
    note = clean_text(data.get("note"), 500)
    # « add » : le montant saisi complète un paiement partiel déjà enregistré pour le mois.
    add = _flag(data.get("add"))
    return {"period": period, "amount": amount, "paid_date": paid_date, "method": method, "note": note, "add": add}


@app.post("/api/properties/<int:property_id>/rent-payments")
def create_rent_payment(property_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        row = db.execute("SELECT * FROM properties WHERE id=? AND active=1", (property_id,)).fetchone()
        if row is None:
            return jsonify(error="Bien immobilier introuvable."), 404
        if row["occupancy"] != "En location":
            return jsonify(error="Les paiements de loyer concernent les biens en location."), 400
        tenancy = db.execute(
            "SELECT * FROM property_tenancies WHERE property_id=? AND status='current' ORDER BY id DESC LIMIT 1",
            (property_id,),
        ).fetchone()
        if tenancy is None:
            return jsonify(error="Enregistrez d’abord le locataire actuel dans la gestion location."), 400
        try:
            fields = _rent_payment_payload(data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        start_month = (tenancy["start_date"] or "")[:7]
        if start_month and fields["period"] < start_month:
            return jsonify(error="Le mois choisi est antérieur au début du bail."), 400
        year_now, month_now = current_period()
        current_month = f"{year_now}-{month_now:02d}"
        if fields["period"] > current_month:
            candidate_due = _due_date_for_period(fields["period"], int(tenancy["rent_due_day"] or 1))
            visible_from = _rent_payment_visible_from(candidate_due)
            if not visible_from or date.today().isoformat() < visible_from:
                return jsonify(
                    error="Ce mois n’est pas encore proposé : la ligne de paiement apparaît 3 jours ouvrables avant l’échéance."
                ), 400
        serialized = _serialize_tenancy(tenancy)
        expected_full = _rental_expected_monthly(
            serialized.get("effective_rent"), _rental_monthly_charges(row)
        )
        expected, _prorated_days, _prorated_month_days = _prorated_rent_for_period(
            fields["period"], expected_full, tenancy["start_date"] or ""
        )
        due_date = _due_date_for_period(fields["period"], int(tenancy["rent_due_day"] or 1))
        existing = db.execute(
            "SELECT * FROM rent_payments WHERE property_id=? AND tenancy_id=? AND period=?",
            (property_id, tenancy["id"], fields["period"]),
        ).fetchone()
        amount = fields["amount"]
        if existing is not None and fields.get("add"):
            amount = round(float(existing["amount"] or 0) + amount, 2)
            if amount > 1_000_000:
                return jsonify(error="Le montant reçu dépasse la valeur maximale autorisée."), 400
        if existing is not None:
            db.execute(
                "UPDATE rent_payments SET due_date=?, expected_amount=?, amount=?, paid_date=?, method=?, note=?, "
                "updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (due_date, expected, amount, fields["paid_date"], fields["method"], fields["note"], existing["id"]),
            )
            payment_id = existing["id"]
            created = False
        else:
            cursor = db.execute(
                "INSERT INTO rent_payments(property_id, tenancy_id, period, due_date, expected_amount, amount, paid_date, method, note) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (property_id, tenancy["id"], fields["period"], due_date, expected, amount,
                 fields["paid_date"], fields["method"], fields["note"]),
            )
            payment_id = cursor.lastrowid
            created = True
        saved = db.execute("SELECT * FROM rent_payments WHERE id=?", (payment_id,)).fetchone()
    return jsonify(_serialize_rent_payment(saved)), 201 if created else 200


@app.put("/api/rent-payments/<int:payment_id>")
def update_rent_payment(payment_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        row = db.execute("SELECT * FROM rent_payments WHERE id=?", (payment_id,)).fetchone()
        if row is None:
            return jsonify(error="Paiement de loyer introuvable."), 404
        payload = dict(data)
        payload.setdefault("period", row["period"])
        try:
            fields = _rent_payment_payload(payload)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        expected_amount = row["expected_amount"]
        due_date_value = row["due_date"]
        tenancy = db.execute("SELECT * FROM property_tenancies WHERE id=?", (row["tenancy_id"],)).fetchone()
        if tenancy is not None:
            property_row = db.execute("SELECT * FROM properties WHERE id=?", (row["property_id"],)).fetchone()
            tenancy_data = _serialize_tenancy(tenancy)
            expected_full = _rental_expected_monthly(
                tenancy_data.get("effective_rent"), _rental_monthly_charges(property_row)
            )
            expected_amount, _prorated_days, _prorated_month_days = _prorated_rent_for_period(
                row["period"], expected_full, tenancy["start_date"] or ""
            )
            due_date_value = _due_date_for_period(row["period"], int(tenancy["rent_due_day"] or 1))
        db.execute(
            "UPDATE rent_payments SET due_date=?, expected_amount=?, amount=?, paid_date=?, method=?, note=?, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (due_date_value, expected_amount, fields["amount"], fields["paid_date"], fields["method"], fields["note"], payment_id),
        )
        saved = db.execute("SELECT * FROM rent_payments WHERE id=?", (payment_id,)).fetchone()
    return jsonify(_serialize_rent_payment(saved))


@app.delete("/api/rent-payments/<int:payment_id>")
def delete_rent_payment(payment_id: int):
    with connect_db() as db:
        cursor = db.execute("DELETE FROM rent_payments WHERE id=?", (payment_id,))
        deleted = cursor.rowcount
    if not deleted:
        return jsonify(error="Paiement de loyer introuvable."), 404
    return jsonify(deleted=True)


@app.post("/api/properties/<int:property_id>/rent-archives")
def create_rent_archive(property_id: int):
    """Archive une année complète de loyers pour un bien (après vérification du gestionnaire)."""
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        try:
            row, _owners, summary = _rental_context(db, property_id)
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        if row["occupancy"] != "En location":
            return jsonify(error="L’archivage des loyers concerne les biens en location."), 400
        try:
            year = int(data.get("year"))
        except (TypeError, ValueError):
            return jsonify(error="Choisissez une année valide à archiver."), 400
        today = date.today()
        if year < 1900 or year > today.year:
            return jsonify(error="Choisissez une année valide à archiver."), 400
        current = summary.get("current_tenant")
        if not current:
            return jsonify(error="Aucun locataire actuel : impossible d’archiver une année."), 400
        existing = db.execute(
            "SELECT 1 FROM rent_year_archives WHERE property_id=? AND year=?", (property_id, year)
        ).fetchone()
        if existing is not None:
            return jsonify(error=f"L’année {year} est déjà archivée pour ce bien."), 400
        prefix = f"{year}-"
        year_periods = sorted(
            (item for item in summary.get("periods", []) if str(item.get("period") or "").startswith(prefix)),
            key=lambda item: item["period"],
        )
        # Les mois à venir (non échus) ne sont pas archivés comme loyers.
        countable = [item for item in year_periods if item.get("status") != "upcoming"]
        if not countable:
            return jsonify(error=f"Aucun loyer suivi pour l’année {year}."), 400
        unpaid = [
            {
                "period": item["period"],
                "label": item.get("label") or _period_label(item["period"]),
                "due_date": item.get("due_date") or "",
                "expected": round(float(item.get("expected") or 0), 2),
                "amount": round(float(item.get("amount") or 0), 2),
                "remaining": round(float(item.get("remaining") or 0), 2),
                "status": item.get("status") or "unpaid",
            }
            for item in countable
            if item.get("status") in ("unpaid", "partial")
        ]
        snapshot = [
            {
                "period": item["period"],
                "label": item.get("label") or _period_label(item["period"]),
                "due_date": item.get("due_date") or "",
                "expected": round(float(item.get("expected") or 0), 2),
                "amount": round(float(item.get("amount") or 0), 2),
                "remaining": round(float(item.get("remaining") or 0), 2),
                "status": item.get("status") or "unpaid",
            }
            for item in countable
        ]
        total_paid = round(sum(float(item.get("amount") or 0) for item in countable), 2)
        total_expected = round(sum(float(item.get("expected") or 0) for item in countable), 2)
        unpaid_total = round(sum(item["remaining"] for item in unpaid), 2)
        cursor = db.execute(
            "INSERT INTO rent_year_archives(property_id, year, tenancy_id, tenant_name, total_paid, total_expected, "
            "months_count, paid_months, unpaid_total, unpaid_months_json, periods_json) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                property_id, year, current.get("id"), current.get("full_name") or "",
                total_paid, total_expected, len(countable),
                sum(1 for item in countable if item.get("status") == "paid"),
                unpaid_total,
                json.dumps(unpaid, ensure_ascii=False),
                json.dumps(snapshot, ensure_ascii=False),
            ),
        )
        saved = db.execute("SELECT * FROM rent_year_archives WHERE id=?", (cursor.lastrowid,)).fetchone()
    return jsonify(_serialize_rent_archive(saved)), 201


@app.delete("/api/properties/<int:property_id>/rent-archives/<int:year>")
def delete_rent_archive(property_id: int, year: int):
    """Désarchive une année : le tableau des paiements redevient visible pour cette année."""
    with connect_db() as db:
        cursor = db.execute(
            "DELETE FROM rent_year_archives WHERE property_id=? AND year=?", (property_id, year)
        )
        deleted = cursor.rowcount
    if not deleted:
        return jsonify(error="Archive introuvable pour cette année."), 404
    return jsonify(deleted=True, year=year)


def _rental_letter_unpaid_lines(late_periods: list[dict]) -> list[str]:
    lines = []
    for item in late_periods:
        due = _date_fr(item.get("due_date") or "")
        lines.append(
            f"- {item['label']} : {_money_fr(item['expected'])} (échéance du {due} — reste à payer {_money_fr(item['remaining'])})"
        )
    return lines



def _default_rental_letters() -> dict:
    return {key: {"subject": value["subject"], "body": value["body"]} for key, value in DEFAULT_RENTAL_LETTER_TEMPLATES.items()}


def _rental_letter_templates(db: sqlite3.Connection) -> dict:
    templates = _default_rental_letters()
    stored = _get_setting(db, "rental_letters", {}) or {}
    if isinstance(stored, dict):
        for key in templates:
            raw = stored.get(key)
            if not isinstance(raw, dict):
                continue
            subject = clean_text(raw.get("subject"), 300)
            body = clean_text(raw.get("body"), 8000)
            if subject or body:
                templates[key] = {
                    "subject": subject or templates[key]["subject"],
                    "body": body or templates[key]["body"],
                }
    return templates


def _render_rental_template(template: str, context: dict) -> str:
    def replace(match: re.Match) -> str:
        name = match.group(1)
        if name in context:
            value = context[name]
            return "" if value is None else str(value)
        return match.group(0)
    return re.sub(r"\{([a-z_]+)\}", replace, template or "")

def _build_rental_letter(summary: dict, letter_type: str, reason: str = "", notice_end: str = "", details: str = "", templates: dict | None = None) -> dict:
    if letter_type not in RENT_LETTER_TYPES:
        raise ValueError("Choisissez un type de courrier valide (relance, mise en demeure ou congé).")
    tenant = summary.get("current_tenant")
    if not tenant:
        raise ValueError("Aucun locataire actuel : impossible de préparer un courrier.")
    today = date.today()
    today_iso = today.isoformat()
    property_name = summary.get("name") or "le logement"
    address = summary.get("address") or ""
    owners = summary.get("owner_names") or "Le bailleur"
    rent_account = summary.get("rent_account") or ""
    tenant_name = tenant.get("full_name") or "Locataire"
    lease_type = summary.get("lease_type") or "location"
    # Mois échus non soldés (paiement absent ou partiel), du plus ancien au plus récent.
    late_periods = sorted((item for item in summary.get("periods", []) if item.get("late")), key=lambda item: item["period"])
    total_due = round(sum(item["remaining"] for item in late_periods), 2)
    unpaid_lines = _rental_letter_unpaid_lines(late_periods)

    deadline = ""
    end_iso = ""
    reason_clean = ""
    reason_label = ""
    details_text = ""
    practical = ""
    template_key = letter_type
    if letter_type == "relance":
        if not late_periods:
            raise ValueError("Aucun loyer en retard : aucune relance à préparer.")
        deadline = (today + timedelta(days=8)).isoformat()
        meta = {
            "unpaid_months": len(late_periods),
            "unpaid_total": total_due,
            "unpaid_periods": [item["period"] for item in late_periods],
            "deadline": deadline,
        }
    elif letter_type == "mise_en_demeure":
        if len(late_periods) <= 2:
            raise ValueError("La mise en demeure est réservée aux retards de plus de deux mois de loyer.")
        deadline = (today + timedelta(days=10)).isoformat()
        meta = {
            "unpaid_months": len(late_periods),
            "unpaid_total": total_due,
            "unpaid_periods": [item["period"] for item in late_periods],
            "deadline": deadline,
        }
    else:  # renon (congé pour vente ou travaux)
        reason_clean = clean_text(reason, 20) or "vente"
        if reason_clean not in RENON_REASONS:
            raise ValueError("Choisissez un motif de congé valide (Vente du bien ou Travaux).")
        end_iso = clean_text(notice_end, 10)
        if end_iso:
            end_iso = _parse_iso_date(end_iso, "La date de fin du bail")
        if not end_iso:
            end_iso = _add_months_iso(today_iso, 3)
        if end_iso <= today_iso:
            raise ValueError("La date de fin du bail doit être postérieure à aujourd’hui.")
        reason_label = RENON_REASONS[reason_clean]
        details_text = clean_text(details, 600)
        template_key = f"renon_{reason_clean}"
        if reason_clean == "vente":
            practical = ("Le bien étant destiné à la vente, nous vous remercions de bien vouloir faciliter l’organisation "
                         "des visites par des tiers, dans le respect de votre vie privée.")
        else:
            practical = ("Les travaux envisagés sont les suivants : " + (details_text or "travaux de rénovation du logement")
                         + ". Nous vous tiendrons informé(e) du calendrier des travaux et des modalités pratiques.")
        meta = {
            "reason": reason_clean,
            "reason_label": reason_label,
            "notice_end": end_iso,
            "unpaid_months": len(late_periods),
            "unpaid_total": total_due,
            "unpaid_periods": [item["period"] for item in late_periods],
        }

    context = {
        "bailleur": owners,
        "signature": owners,
        "bien": property_name,
        "adresse": address or "[Adresse du bien]",
        "adresse_ligne": f" — {address}" if address else "",
        "adresse_locataire": address or "[Adresse du logement]",
        "locataire": tenant_name,
        "date_lettre": _date_fr(today_iso),
        "type_bail": lease_type,
        "debut_bail": _date_fr(tenant.get("start_date") or ""),
        "compte": f"le compte {rent_account}" if rent_account else "le compte habituel",
        "lignes_impayes": "\n".join(unpaid_lines) if unpaid_lines else "Aucun loyer en retard.",
        "nb_impayes": str(len(late_periods)),
        "total_du": _money_fr(total_due),
        "date_limite": _date_fr(deadline),
        "motif": (reason_label.lower() + (f" — {details_text}" if details_text else "")) if reason_label else "",
        "motif_titre": reason_label,
        "date_fin_bail": _date_fr(end_iso),
        "details": details_text,
        "paragraphe_pratique": practical,
    }
    available = templates if isinstance(templates, dict) and templates else _default_rental_letters()
    template = available.get(template_key) or _default_rental_letters().get(template_key) or DEFAULT_RENTAL_LETTER_TEMPLATES["relance"]
    subject = _render_rental_template(template.get("subject") or "", context).strip()
    body = _render_rental_template(template.get("body") or "", context).strip()
    meta.update({
        "property_id": summary.get("id"),
        "property_name": property_name,
        "address": address,
        "tenant_name": tenant_name,
        "tenant_email": tenant.get("tenant_email") or "",
        "tenant_phone": tenant.get("tenant_phone") or "",
        "rent_account": rent_account,
        "template_key": template_key,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    })
    return {"type": letter_type, "title": RENT_LETTER_TYPES[letter_type], "subject": subject, "body": body, "meta": meta}


@app.get("/api/properties/<int:property_id>/letter")
def get_property_rental_letter(property_id: int):
    letter_type = clean_text(request.args.get("type"), 30) or "relance"
    reason = clean_text(request.args.get("reason"), 20) or "vente"
    notice_end = clean_text(request.args.get("notice_end"), 10)
    details = clean_text(request.args.get("details"), 600)
    with connect_db() as db:
        try:
            _row, _owners, summary = _rental_context(db, property_id)
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        templates = _rental_letter_templates(db)
        try:
            letter = _build_rental_letter(summary, letter_type, reason, notice_end, details, templates)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
    return jsonify(letter)


@app.post("/api/properties/<int:property_id>/letter/send")
def send_property_rental_letter(property_id: int):
    data = request.get_json(silent=True) or {}
    letter_type = clean_text(data.get("type"), 30) or "relance"
    reason = clean_text(data.get("reason"), 20) or "vente"
    notice_end = clean_text(data.get("notice_end"), 10)
    details = clean_text(data.get("details"), 600)
    with connect_db() as db:
        try:
            _row, _owners, summary = _rental_context(db, property_id)
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        templates = _rental_letter_templates(db)
        try:
            letter = _build_rental_letter(summary, letter_type, reason, notice_end, details, templates)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        email_config = _get_setting(db, "email", {}) or {}
    if not isinstance(email_config, dict):
        email_config = {}
    # Le gestionnaire peut ajuster l’objet et le texte dans l’aperçu avant l’envoi.
    override_subject = clean_text(data.get("subject"), 300)
    override_body = clean_text(data.get("body"), 8000)
    if override_subject:
        letter["subject"] = override_subject
    if override_body:
        letter["body"] = override_body
    recipient = clean_text((letter.get("meta") or {}).get("tenant_email"), 160)
    if not recipient:
        return jsonify(
            error="Le locataire n’a pas d’adresse e-mail. Renseignez-la dans la gestion location.",
            conseil="Ouvrez la fiche du locataire dans Patrimoine › Gestion location et ajoutez son adresse e-mail.",
        ), 400
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", recipient):
        return jsonify(
            error="L’adresse e-mail du locataire n’est pas valide.",
            conseil="Corrigez l’adresse e-mail dans la gestion location avant l’envoi.",
        ), 400
    try:
        target = _smtp_send_email(email_config, recipient, letter["subject"], letter["body"])
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except smtplib.SMTPAuthenticationError:
        return jsonify(
            error="Échec d’authentification SMTP.",
            conseil="Vérifiez les paramètres e-mail dans Paramètres. Pour Gmail, activez la validation en deux étapes puis créez un mot de passe d’application.",
        ), 400
    except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
        return jsonify(
            error=f"Connexion SMTP impossible : {exc}",
            conseil="Vérifiez le serveur SMTP, le port (587 = STARTTLS, 465 = SSL direct) et votre connexion réseau.",
        ), 400
    return jsonify(success=True, message=f"Courrier envoyé à {target}.", letter=letter)



@app.get("/api/properties")
def list_properties():
    with connect_db() as db:
        rows = db.execute("""
            SELECT p.*, m.name AS member_name,
                   (SELECT COUNT(*) FROM property_documents d
                    WHERE d.property_id = p.id) AS documents_count
            FROM properties p
            LEFT JOIN members m ON m.id = p.member_id
            WHERE p.active = 1
            ORDER BY p.name COLLATE NOCASE
        """).fetchall()
        owners = _property_owners_map(db, [row["id"] for row in rows])
        tenancies = _property_tenancies_map(db, [row["id"] for row in rows])
    items = [_property_dict(row, owners.get(row["id"], []), tenancies.get(row["id"])) for row in rows]
    items.sort(key=lambda item: (
        (item["owners"][0]["name"] if item["owners"] else item.get("member_name") or "").casefold(),
        item["name"].casefold(),
    ))
    return jsonify(items)


@app.post("/api/properties")
def create_property():
    data = request.get_json(silent=True) or {}
    try:
        fields = property_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        owner_error = _validate_property_owners(db, fields["member_ids"])
        if owner_error:
            return jsonify(error=owner_error), 400
        placeholders = ", ".join("?" for _ in PROPERTY_COLUMNS)
        cursor = db.execute(
            f"INSERT INTO properties({', '.join(PROPERTY_COLUMNS)}) VALUES({placeholders})",
            tuple(fields[column] for column in PROPERTY_COLUMNS),
        )
        property_id = cursor.lastrowid
        _set_property_owners(db, property_id, fields["owners"])
        _record_property_valuation(db, property_id, fields)
        _audit(db, "patrimoine", "creation", "bien", property_id, fields["name"],
               after={"name": fields["name"], "property_type": fields["property_type"],
                      "current_value": fields["current_value"]})
    return jsonify(id=property_id), 201


@app.put("/api/properties/<int:property_id>")
def update_property(property_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = property_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        owner_error = _validate_property_owners(db, fields["member_ids"])
        if owner_error:
            return jsonify(error=owner_error), 400
        before = db.execute(
            "SELECT * FROM properties WHERE id=? AND active=1", (property_id,)).fetchone()
        if before is not None and "detail" not in data:
            # Un client qui ne connaît pas encore le volet détaillé ne doit
            # pas l'effacer : on conserve le détail consigné.
            fields["detail_json"] = before["detail_json"] or fields["detail_json"]
        assignments = ", ".join(f"{column}=?" for column in PROPERTY_COLUMNS)
        cursor = db.execute(
            f"UPDATE properties SET {assignments} WHERE id=? AND active=1",
            (*tuple(fields[column] for column in PROPERTY_COLUMNS), property_id),
        )
        updated = cursor.rowcount
        if updated:
            _set_property_owners(db, property_id, fields["owners"])
            if before is not None and (
                    float(before["current_value"] or 0) != float(fields["current_value"] or 0)
                    or (before["current_value_date"] or "") != fields["current_value_date"]):
                _record_property_valuation(db, property_id, fields)
            _audit(db, "patrimoine", "modification", "bien", property_id, fields["name"],
                   before={"name": before["name"], "current_value": before["current_value"]}
                   if before is not None else None,
                   after={"name": fields["name"], "current_value": fields["current_value"]})
        row = _property_with_owners(db, property_id) if updated else None
    if not updated or row is None:
        return jsonify(error="Bien immobilier introuvable."), 404
    return jsonify(row)


@app.delete("/api/properties/<int:property_id>")
def delete_property(property_id: int):
    with connect_db() as db:
        before = db.execute(
            "SELECT name FROM properties WHERE id=? AND active=1", (property_id,)).fetchone()
        cursor = db.execute("UPDATE properties SET active=0 WHERE id=? AND active=1", (property_id,))
        deleted = cursor.rowcount
        if deleted:
            _audit(db, "patrimoine", "suppression", "bien", property_id,
                   before["name"] if before else "")
    if not deleted:
        return jsonify(error="Bien immobilier introuvable."), 404
    return jsonify(ok=True)


def _record_property_valuation(db, property_id: int, fields: dict) -> None:
    """Historise la valeur actuelle au lieu de l'écraser (audit §5.2)."""
    value = float(fields.get("current_value") or 0)
    if value <= 0:
        return
    db.execute(
        "INSERT INTO property_valuations(property_id, value, value_date, source, note) "
        "VALUES(?, ?, ?, ?, ?)",
        (property_id, value,
         fields.get("current_value_date") or date.today().isoformat(),
         fields.get("current_value_source") or "",
         "Valeur actuelle consignée dans la fiche du bien."))


@app.get("/api/properties/<int:property_id>")
def get_property_detail(property_id: int):
    with connect_db() as db:
        item = _property_with_owners(db, property_id)
        if item is None:
            return jsonify(error="Bien immobilier introuvable."), 404
        item["documents"] = [dict(row) for row in db.execute(
            "SELECT * FROM property_documents WHERE property_id=? "
            "ORDER BY doc_type, COALESCE(NULLIF(doc_date,''),'9999'), id", (property_id,))]
        item["valuations"] = [dict(row) for row in db.execute(
            "SELECT * FROM property_valuations WHERE property_id=? "
            "ORDER BY value_date DESC, id DESC", (property_id,))]
        item["documents_count"] = len(item["documents"])
        item["completeness"] = patrimoine.completeness(item)
    return jsonify(item)


@app.post("/api/properties/<int:property_id>/documents")
def create_property_document(property_id: int):
    """Registre documents du bien : référence et lieu, aucun fichier hébergé."""
    data = request.get_json(silent=True) or {}
    try:
        fields = patrimoine.document_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        prop = db.execute("SELECT name FROM properties WHERE id=? AND active=1",
                          (property_id,)).fetchone()
        if prop is None:
            return jsonify(error="Bien immobilier introuvable."), 404
        cursor = db.execute(
            "INSERT INTO property_documents(property_id, doc_type, title, reference, "
            "location, doc_date, expiry_date, summary, informed_person) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (property_id, fields["doc_type"], fields["title"], fields["reference"],
             fields["location"], fields["doc_date"], fields["expiry_date"],
             fields["summary"], fields["informed_person"]))
        doc_id = cursor.lastrowid
        _audit(db, "patrimoine", "creation", "document_bien", doc_id,
               f"{prop['name']} — {fields['doc_type']}")
        row = db.execute("SELECT * FROM property_documents WHERE id=?", (doc_id,)).fetchone()
    return jsonify(dict(row)), 201


@app.put("/api/properties/<int:property_id>/documents/<int:doc_id>")
def update_property_document(property_id: int, doc_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = patrimoine.document_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        cursor = db.execute(
            "UPDATE property_documents SET doc_type=?, title=?, reference=?, location=?, "
            "doc_date=?, expiry_date=?, summary=?, informed_person=?, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=? AND property_id=?",
            (fields["doc_type"], fields["title"], fields["reference"], fields["location"],
             fields["doc_date"], fields["expiry_date"], fields["summary"],
             fields["informed_person"], doc_id, property_id))
        if not cursor.rowcount:
            return jsonify(error="Document introuvable pour ce bien."), 404
        _audit(db, "patrimoine", "modification", "document_bien", doc_id, fields["doc_type"])
        row = db.execute("SELECT * FROM property_documents WHERE id=?", (doc_id,)).fetchone()
    return jsonify(dict(row))


@app.delete("/api/properties/<int:property_id>/documents/<int:doc_id>")
def delete_property_document(property_id: int, doc_id: int):
    with connect_db() as db:
        cursor = db.execute(
            "DELETE FROM property_documents WHERE id=? AND property_id=?",
            (doc_id, property_id))
        if not cursor.rowcount:
            return jsonify(error="Document introuvable pour ce bien."), 404
        _audit(db, "patrimoine", "suppression", "document_bien", doc_id, "")
    return jsonify(ok=True)


@app.post("/api/properties/<int:property_id>/valuations")
def create_property_valuation(property_id: int):
    data = request.get_json(silent=True) or {}
    try:
        fields = patrimoine.valuation_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        prop = db.execute("SELECT name FROM properties WHERE id=? AND active=1",
                          (property_id,)).fetchone()
        if prop is None:
            return jsonify(error="Bien immobilier introuvable."), 404
        cursor = db.execute(
            "INSERT INTO property_valuations(property_id, value, value_date, source, note) "
            "VALUES(?, ?, ?, ?, ?)",
            (property_id, fields["value"], fields["value_date"],
             fields["source"], fields["note"]))
        if data.get("make_current"):
            db.execute(
                "UPDATE properties SET current_value=?, current_value_date=?, "
                "current_value_source=? WHERE id=?",
                (fields["value"], fields["value_date"], fields["source"], property_id))
        _audit(db, "patrimoine", "creation", "valorisation_bien", cursor.lastrowid,
               prop["name"], after=fields)
        row = db.execute("SELECT * FROM property_valuations WHERE id=?",
                         (cursor.lastrowid,)).fetchone()
    return jsonify(dict(row)), 201


def _net_worth_payload(db) -> dict:
    loans = []
    total_remaining = 0.0
    for row in db.execute("SELECT * FROM loans WHERE active=1 ORDER BY label"):
        summary = _loan_summary(db, row)
        remaining = float(summary.get("remaining") or 0)
        if remaining > 0:
            loans.append({"id": row["id"], "label": row["label"],
                          "remaining": round(remaining, 2),
                          "property_id": row["property_id"]})
            total_remaining += remaining
    return patrimoine.net_worth(db, total_remaining, loans)


@app.get("/api/patrimoine/net-worth")
def get_net_worth():
    with connect_db() as db:
        payload = _net_worth_payload(db)
        payload["history"] = [dict(row) for row in db.execute(
            "SELECT * FROM net_worth_snapshots ORDER BY snapshot_date DESC LIMIT 60")]
        for snap in payload["history"]:
            snap.pop("detail_json", None)
    return jsonify(payload)


@app.post("/api/patrimoine/net-worth/snapshots")
def create_net_worth_snapshot():
    """Instantané daté de l'actif net : historisé, jamais écrasé en silence."""
    data = request.get_json(silent=True) or {}
    snapshot_date = clean_text(data.get("snapshot_date"), 10) or date.today().isoformat()
    try:
        date.fromisoformat(snapshot_date)
    except ValueError:
        return jsonify(error="La date de l'instantané n'est pas valide."), 400
    with connect_db() as db:
        payload = _net_worth_payload(db)
        existing = db.execute(
            "SELECT id FROM net_worth_snapshots WHERE snapshot_date=?",
            (snapshot_date,)).fetchone()
        if existing and not data.get("replace"):
            return jsonify(
                error=f"Un instantané existe déjà au {snapshot_date}. "
                      "Confirmez son remplacement pour l'écraser.",
                existing_id=existing["id"]), 409
        detail = {key: payload[key] for key in
                  ("formula", "properties", "accounts", "loans", "limits",
                   "undated_properties")}
        db.execute(
            "INSERT INTO net_worth_snapshots(snapshot_date, properties_value, "
            "accounts_value, loans_remaining, net_worth, detail_json, note) "
            "VALUES(?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(snapshot_date) DO UPDATE SET properties_value=excluded.properties_value, "
            "accounts_value=excluded.accounts_value, loans_remaining=excluded.loans_remaining, "
            "net_worth=excluded.net_worth, detail_json=excluded.detail_json, note=excluded.note",
            (snapshot_date, payload["properties_value"], payload["accounts_value"],
             payload["loans_remaining"], payload["net_worth"],
             json.dumps(detail, ensure_ascii=False), clean_text(data.get("note"), 300)))
        _audit(db, "patrimoine", "creation", "actif_net", snapshot_date,
               "Instantané d'actif net", after={"net_worth": payload["net_worth"]})
        row = db.execute("SELECT * FROM net_worth_snapshots WHERE snapshot_date=?",
                         (snapshot_date,)).fetchone()
    result = dict(row)
    result.pop("detail_json", None)
    return jsonify(result), 201


@app.get("/api/geo/provider")
def geo_provider():
    return jsonify(geo.provider_info())


@app.post("/api/geo/search")
def geo_search():
    """Autocomplétion d'adresse (action explicite ; bloquée en démo)."""
    data = request.get_json(silent=True) or {}
    query = clean_text(data.get("query") or data.get("address"), 240)
    if len(query) < 3:
        return jsonify(results=[])
    try:
        results = geo.search_addresses(query, limit=int(data.get("limit") or 5))
    except (TypeError, ValueError):
        return jsonify(error="Recherche d'adresse invalide."), 400
    except geo.GeoIndisponible as exc:
        return jsonify(error=str(exc)), 502
    return jsonify(results=results, provider=geo.provider_info())


@app.get("/api/geo-locations")
def list_geo_locations():
    entity_type = clean_text(request.args.get("entity_type"), 40)
    with connect_db() as db:
        if entity_type:
            rows = db.execute(
                "SELECT * FROM geo_locations WHERE entity_type=? ORDER BY entity_id",
                (entity_type,)).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM geo_locations ORDER BY entity_type, entity_id").fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["itinerary_url"] = geo.itinerary_url(
            item.get("latitude"), item.get("longitude"), item.get("label") or "")
        items.append(item)
    return jsonify(items)


@app.put("/api/geo-locations")
def upsert_geo_location():
    """Localisation stockée d'une entité (membre, contact, voyage…)."""
    data = request.get_json(silent=True) or {}
    try:
        fields = patrimoine.geo_location_payload(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect_db() as db:
        db.execute(
            "INSERT INTO geo_locations(entity_type, entity_id, label, street, "
            "house_number, postal_code, locality, country, latitude, longitude, "
            "geo_source, geo_precision, geo_checked_at, geo_provider) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(entity_type, entity_id) DO UPDATE SET label=excluded.label, "
            "street=excluded.street, house_number=excluded.house_number, "
            "postal_code=excluded.postal_code, locality=excluded.locality, "
            "country=excluded.country, latitude=excluded.latitude, "
            "longitude=excluded.longitude, geo_source=excluded.geo_source, "
            "geo_precision=excluded.geo_precision, "
            "geo_checked_at=excluded.geo_checked_at, geo_provider=excluded.geo_provider, "
            "updated_at=CURRENT_TIMESTAMP",
            (fields["entity_type"], fields["entity_id"], fields["label"],
             fields["street"], fields["house_number"], fields["postal_code"],
             fields["locality"], fields["country"], fields["latitude"],
             fields["longitude"], fields["geo_source"], fields["geo_precision"],
             fields["geo_checked_at"], fields["geo_provider"]))
        row = db.execute(
            "SELECT * FROM geo_locations WHERE entity_type=? AND entity_id=?",
            (fields["entity_type"], fields["entity_id"])).fetchone()
    item = dict(row)
    item["itinerary_url"] = fields["itinerary_url"]
    return jsonify(item)


@app.post("/api/geocode")
def geocode():
    data = request.get_json(silent=True) or {}
    latitude = data.get("latitude")
    longitude = data.get("longitude")
    try:
        if latitude not in (None, "") and longitude not in (None, ""):
            resultat = geo.reverse(float(latitude), float(longitude))
        else:
            adresse = clean_text(data.get("address") or data.get("query"), 240)
            code_postal = clean_text(data.get("postal_code"), 20)
            ville = clean_text(data.get("city") or data.get("locality"), 120)
            if not adresse and not code_postal and not ville:
                return jsonify(error="Indiquez une adresse à localiser."), 400
            resultat = geo.geocode(adresse, postal_code=code_postal, city=ville)
    except (TypeError, ValueError):
        return jsonify(error="Coordonnées géographiques invalides."), 400
    except geo.GeoIndisponible as exc:
        return jsonify(error=str(exc)), 502
    return jsonify(resultat)


@app.post("/api/properties/market-estimate")
def market_estimate():
    data = request.get_json(silent=True) or {}
    commune_name = clean_text(data.get("commune_name"), 120)
    nis_code = clean_text(data.get("nis_code"), 5)
    if nis_code and (not nis_code.isdigit() or len(nis_code) != 5):
        nis_code = ""
    latitude = data.get("latitude")
    longitude = data.get("longitude")
    try:
        if latitude not in (None, "") and longitude not in (None, ""):
            latitude = float(latitude)
            longitude = float(longitude)
        else:
            latitude = longitude = None
    except (TypeError, ValueError):
        return jsonify(error="Coordonnées géographiques invalides."), 400

    try:
        if not nis_code:
            if latitude is not None and longitude is not None:
                localisation = marche.inverser_geocodage(latitude, longitude)
                nis_code = localisation.get("nis_code") or ""
                commune_name = commune_name or localisation.get("commune_name") or localisation.get("city") or ""
            else:
                adresse = clean_text(data.get("address"), 240)
                if not adresse:
                    return jsonify(error="Localisez d’abord l’adresse du bien pour obtenir le code commune."), 400
                localisation = marche.geocoder(
                    adresse,
                    code_postal=clean_text(data.get("postal_code"), 20),
                    ville=clean_text(data.get("city"), 120),
                )
                nis_code = localisation.get("nis_code") or ""
                commune_name = commune_name or localisation.get("commune_name") or localisation.get("city") or ""
                latitude = localisation.get("latitude")
                longitude = localisation.get("longitude")
        if not nis_code:
            return jsonify(error="Commune belge introuvable pour cette adresse. Vérifiez la localisation."), 400
        donnees = marche.charger_donnees()
        resultat = marche.calculer_estimation(
            data,
            donnees,
            {"nis_code": nis_code, "commune_name": commune_name, "latitude": latitude, "longitude": longitude},
        )
    except marche.MarcheIndisponible as exc:
        return jsonify(error=str(exc)), 502

    resultat["latitude"] = latitude
    resultat["longitude"] = longitude
    resultat["commune_name"] = resultat.get("commune_name") or commune_name
    resultat["nis_code"] = nis_code
    return jsonify(resultat)


@app.get("/api/market/status")
def market_status():
    if request.args.get("force") in ("1", "true", "yes"):
        try:
            marche.charger_donnees(force=True)
        except marche.MarcheIndisponible as exc:
            return jsonify(error=str(exc)), 502
    return jsonify(marche.statut_cache())


def uploaded_workbook():
    file = request.files.get("file")
    if not file or not file.filename.lower().endswith(".xlsx"):
        raise ValueError("Sélectionnez un fichier .xlsx.")
    content = file.read()
    if not content:
        raise ValueError("Le fichier est vide.")
    return content


@app.post("/api/import/preview")
def import_preview():
    try:
        content = uploaded_workbook()
        sheets = parse_workbook(content)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    if not sheets:
        return jsonify(error="Aucune feuille annuelle avec des mois reconnus n’a été trouvée."), 400
    summary = []
    for sheet in sheets:
        income = sum(item["amount"] for item in sheet["items"] if item["kind"] == "income")
        expense = sum(item["amount"] for item in sheet["items"] if item["kind"] == "expense")
        summary.append({"name": sheet["name"], "year": sheet["year"], "count": len(sheet["items"]), "income": round(income, 2), "expense": round(expense, 2), "unclassified": sum(item["category"] == "À classer" for item in sheet["items"])})
    return jsonify({"sheets": summary, "fingerprint": hashlib.sha256(content).hexdigest()})


@app.post("/api/import/commit")
def import_commit():
    try:
        content = uploaded_workbook()
        sheets = parse_workbook(content)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    selected_name = clean_text(request.form.get("sheet"))
    sheet = next((item for item in sheets if item["name"] == selected_name), None)
    if not sheet:
        return jsonify(error="Choisissez une feuille reconnue dans l’aperçu."), 400
    fingerprint = hashlib.sha256(content).hexdigest()
    inserted = 0
    with connect_db() as db:
        default_account_id = _default_transaction_account_id(db)
        pivot_day = _pivot_day(db)
        for item in sheet["items"]:
            source_key = hashlib.sha256(f"{fingerprint}:{sheet['name']}:{item['row']}:{item['date']}".encode()).hexdigest()
            cursor = db.execute(
                "INSERT OR IGNORE INTO transactions(date,kind,label,amount,source_key,account_id,imputation_month) VALUES(?,?,?,?,?,?,?)",
                (item["date"], item["kind"], item["label"], item["amount"], source_key, default_account_id, _imputation_month(item["date"], pivot_day)),
            )
            if cursor.rowcount:
                db.execute("INSERT INTO allocations(transaction_id,category,amount) VALUES(?,?,?)", (cursor.lastrowid, item["category"], item["amount"]))
                inserted += 1
    return jsonify(imported=inserted, year=sheet["year"], sheet=sheet["name"])


# ---- Natures d’opération (catégories de la répartition par nature) ----

def _category_key(name: object) -> str:
    """Clé de comparaison d’une nature : sans accent, sans casse, sans ponctuation.

    Un pluriel simple final (« s » ou « x ») est retiré : « Courses » et « course »
    désignent la même nature.
    """
    text = _normalise_text(name)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    tokens = []
    for token in text.split():
        if len(token) >= 4 and token.endswith(("s", "x")) and not token.endswith("ss"):
            token = token[:-1]
        tokens.append(token)
    return " ".join(tokens)


def _category_synonym_index() -> dict:
    index = {}
    for group, terms in enumerate(CATEGORY_SYNONYMS):
        for term in terms:
            key = _category_key(term)
            if key:
                index[key] = group
    return index


CATEGORY_SYNONYM_INDEX = _category_synonym_index()


def _levenshtein_distance(left: str, right: str) -> int:
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list(range(len(right) + 1))
    for i, char_left in enumerate(left, start=1):
        current = [i]
        for j, char_right in enumerate(right, start=1):
            cost = 0 if char_left == char_right else 1
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost))
        previous = current
    return previous[-1]


def _category_close_match(name: object, existing: list[str]) -> tuple[str, str] | None:
    """Retourne (raison, nature existante) si le nom est un synonyme ou un terme proche.

    Raison : « synonyme » (même groupe de synonymes) ou « proche » (terme contenu
    dans l’autre ou orthographe très voisine). Les doublons exacts sont traités à part.
    """
    key = _category_key(name)
    if not key:
        return None
    group = CATEGORY_SYNONYM_INDEX.get(key)
    best: tuple[int, str, str] | None = None
    for candidate in existing:
        other = _category_key(candidate)
        if not other or other == key:
            continue
        reason, weight = None, None
        if group is not None and CATEGORY_SYNONYM_INDEX.get(other) == group:
            reason, weight = "synonyme", 0
        else:
            shorter, longer = (key, other) if len(key) <= len(other) else (other, key)
            if len(shorter) >= 4 and f" {shorter} " in f" {longer} ":
                reason, weight = "proche", 3
            else:
                distance = _levenshtein_distance(key, other)
                limit = 2 if len(key) >= 8 and len(other) >= 8 else (1 if len(key) >= 5 and len(other) >= 5 else 0)
                if 0 < distance <= limit:
                    reason, weight = "proche", distance
        if reason and (best is None or weight < best[0]):
            best = (weight, reason, candidate)
    return (best[1], best[2]) if best else None


def _custom_categories(db: sqlite3.Connection) -> dict:
    """Natures ajoutées par le gestionnaire (mémorisées dans app_settings)."""
    raw = _get_setting(db, "operation_categories", {}) or {}
    result = {kind: [] for kind in CATEGORY_KINDS}
    if not isinstance(raw, dict):
        return result
    for kind in CATEGORY_KINDS:
        values = raw.get(kind)
        if not isinstance(values, list):
            continue
        seen = set()
        for value in values:
            text = clean_text(value, CATEGORY_NAME_MAX)
            key = _category_key(text)
            if text and key and key not in seen:
                seen.add(key)
                result[kind].append(text)
    return result


def _used_categories(db: sqlite3.Connection) -> dict:
    """Natures effectivement utilisées par des opérations ou des récurrences."""
    used = {kind: [] for kind in CATEGORY_KINDS}
    queries = (
        "SELECT DISTINCT t.kind, a.category FROM allocations a JOIN transactions t ON t.id = a.transaction_id "
        "WHERE t.kind IN ('income', 'expense') AND trim(a.category) <> '' ORDER BY a.category COLLATE NOCASE",
        "SELECT DISTINCT kind, category FROM recurring WHERE kind IN ('income', 'expense') "
        "AND trim(category) <> '' ORDER BY category COLLATE NOCASE",
    )
    for query in queries:
        try:
            rows = db.execute(query).fetchall()
        except sqlite3.Error:
            continue
        for row in rows:
            kind = row[0]
            name = clean_text(row[1], CATEGORY_NAME_MAX)
            if kind in used and name and name not in used[kind]:
                used[kind].append(name)
    return used


def _operation_categories(db: sqlite3.Connection) -> dict:
    """Toutes les natures par type : par défaut, déjà utilisées, puis ajoutées."""
    used = _used_categories(db)
    custom = _custom_categories(db)
    merged: dict = {}
    for kind in CATEGORY_KINDS:
        names: list = []
        keys = set()
        for source in (DEFAULT_CATEGORIES.get(kind, []), used[kind], custom[kind]):
            for name in source:
                text = clean_text(name, CATEGORY_NAME_MAX)
                key = _category_key(text)
                if text and key and key not in keys:
                    keys.add(key)
                    names.append(text)
        merged[kind] = names
    return merged


# ---------------------------------------------------------------------------
# Espaces clients : support (tickets), nouveautés, aide
# ---------------------------------------------------------------------------

def _support_tenant() -> str:
    """Espace actif pour une route de support (vide si l’instance gère un seul ménage)."""
    if not _multi_mode():
        return ""
    return str(_active_tenant() or "")


def _support_meta() -> dict:
    return {
        "natures": tickets.NATURES,
        "impacts": tickets.IMPACTS,
        "urgences": tickets.URGENCES,
        "statuts": tickets.STATUTS,
        "priorites": tickets.PRIORITES,
        "transitions_client": {cle: list(valeurs) for cle, valeurs in tickets.TRANSITIONS_CLIENT.items()},
        "transitions_support": {cle: list(valeurs) for cle, valeurs in tickets.TRANSITIONS_SUPPORT.items()},
    }


def _ticket_payload(ticket_dict: dict, *, role: str) -> dict:
    """Ticket + son fil, prêt pour l’interface (les notes internes sont filtrées par role)."""
    identifiant = int(ticket_dict["id"])
    ticket = dict(ticket_dict)
    ticket["messages"] = tickets.messages(identifiant, role)
    ticket["evenements"] = tickets.evenements(identifiant)
    # Côté éditeur, le ticket porte la CLÉ de l’espace : on joint son nom lisible,
    # sinon l’écran afficherait « lanuit » au lieu de « Mon ménage ».
    if role == tickets.ROLE_SUPPORT:
        societe = tenancy.societe(ticket.get("societe") or "")
        ticket["societe_nom"] = societe.get("nom") if societe else (ticket.get("societe") or "")
    return ticket


@app.get("/api/support/tickets")
def support_tickets():
    cle = _support_tenant()
    if not cle:
        return jsonify(error="Le support s’utilise depuis votre espace client.", support_disabled=True), 403
    liste = tickets.lister(societe=cle, tri="activite")
    return jsonify({
        "tickets": liste,
        "non_lus": tickets.non_lus(cle, tickets.ROLE_CLIENT),
        "meta": _support_meta(),
    })


@app.post("/api/support/tickets")
def support_ticket_create():
    cle = _support_tenant()
    if not cle:
        return jsonify(error="Le support s’utilise depuis votre espace client.", support_disabled=True), 403
    data = request.get_json(silent=True) or {}
    try:
        ticket = tickets.creer(
            cle, str((session.get("auth_user") or {}).get("email") or ""),
            clean_text(data.get("nature"), 20), clean_text(data.get("sujet"), 200),
            str(data.get("description") or "")[:6000], clean_text(data.get("impact"), 20),
            clean_text(data.get("urgence"), 20),
            contexte={"page": clean_text(data.get("page"), 80)})
    except tickets.ErreurTicket as exc:
        return jsonify(error=str(exc)), 400
    return jsonify({"ticket": _ticket_payload(ticket, role=tickets.ROLE_CLIENT)}), 201


def _support_ticket_for_client(ticket_id: int, cle: str) -> dict | None:
    ticket = tickets.lire(ticket_id)
    if not ticket or str(ticket.get("societe") or "") != cle:
        return None
    return ticket


@app.get("/api/support/tickets/<int:ticket_id>")
def support_ticket_detail(ticket_id: int):
    cle = _support_tenant()
    if not cle:
        return jsonify(error="Le support s’utilise depuis votre espace client.", support_disabled=True), 403
    ticket = _support_ticket_for_client(ticket_id, cle)
    if not ticket:
        return jsonify(error="Ticket introuvable."), 404
    # Ouvrir un ticket vaut lecture pour le client (pastille « non lu » éteinte).
    tickets.marquer_vu(ticket_id, tickets.ROLE_CLIENT)
    return jsonify({"ticket": _ticket_payload(ticket, role=tickets.ROLE_CLIENT), "meta": _support_meta()})


@app.post("/api/support/tickets/<int:ticket_id>/messages")
def support_ticket_message(ticket_id: int):
    cle = _support_tenant()
    if not cle:
        return jsonify(error="Le support s’utilise depuis votre espace client.", support_disabled=True), 403
    ticket = _support_ticket_for_client(ticket_id, cle)
    if not ticket:
        return jsonify(error="Ticket introuvable."), 404
    data = request.get_json(silent=True) or {}
    auteur = str((session.get("auth_user") or {}).get("email") or "")
    try:
        tickets.ajouter_message(ticket_id, auteur, tickets.ROLE_CLIENT, str(data.get("texte") or ""))
        # Une réponse du client relance le ticket : « en attente de vous » redevient « en cours ».
        if str(ticket.get("statut") or "") == "en_attente_client":
            tickets.changer_statut(ticket_id, "en_cours", tickets.ROLE_SUPPORT, "système")
    except tickets.ErreurTicket as exc:
        return jsonify(error=str(exc)), 400
    tickets.marquer_vu(ticket_id, tickets.ROLE_CLIENT)
    return jsonify({"ticket": _ticket_payload(tickets.lire(ticket_id), role=tickets.ROLE_CLIENT)})


@app.post("/api/support/tickets/<int:ticket_id>/statut")
def support_ticket_statut(ticket_id: int):
    cle = _support_tenant()
    if not cle:
        return jsonify(error="Le support s’utilise depuis votre espace client.", support_disabled=True), 403
    ticket = _support_ticket_for_client(ticket_id, cle)
    if not ticket:
        return jsonify(error="Ticket introuvable."), 404
    data = request.get_json(silent=True) or {}
    auteur = str((session.get("auth_user") or {}).get("email") or "")
    try:
        tickets.changer_statut(ticket_id, clean_text(data.get("statut"), 30), tickets.ROLE_CLIENT, auteur)
    except tickets.ErreurTicket as exc:
        return jsonify(error=str(exc)), 400
    return jsonify({"ticket": _ticket_payload(tickets.lire(ticket_id), role=tickets.ROLE_CLIENT)})


@app.get("/api/nouveautes")
def nouveautes():
    """Journal des versions livrées (donnée d’éditeur, livrée avec le code)."""
    return jsonify(versions.charger())


@app.get("/api/aide")
def aide_centre():
    """Centre d’aide du client : fiches, sommaire et texte de recherche."""
    return jsonify(aide.charger())


# ---------------------------------------------------------------------------
# Administration de l’installation (super-admin)
# ---------------------------------------------------------------------------

def _est_super_admin() -> bool:
    return _multi_mode() and str(session.get("auth_role") or "") == tenancy.ROLE_SUPER_ADMIN


def _admin_refus():
    """Réponse JSON de refus si l’appelant n’est pas le super-administrateur."""
    if not _multi_mode():
        return jsonify(error="L’administration n’est disponible que sur une installation multi-clients."), 404
    if not _est_super_admin():
        return jsonify(error="Réservé à l’administrateur de l’installation.", acces_admin=True), 403
    return None


def _mot_de_passe_provisoire() -> str:
    # 12 caractères minimum (règle de l’application) ; lisible au téléphone.
    return secrets.token_urlsafe(9)


def _creer_espace(cle: str, nom: str, email: str, password: str = "") -> dict:
    """Crée un espace client : registre + base initialisée + compte gestionnaire."""
    societe_dict = tenancy.societe_creer(cle, nom)
    mot_de_passe = str(password or "").strip() or _mot_de_passe_provisoire()
    try:
        compte_dict = tenancy.compte_creer(cle, email, mot_de_passe, tenancy.ROLE_GESTIONNAIRE)
    except tenancy.ErreurAnnuaire:
        # Le compte est refusé (e-mail déjà pris) : on ne laisse pas un espace vide.
        tenancy.societe_supprimer(cle)
        raise
    _init_client_db(cle)
    return {"societe": societe_dict, "compte": compte_dict,
            "mot_de_passe": "" if str(password or "").strip() else mot_de_passe}


def _archiver_espace(cle: str) -> str:
    """Range la base et les sauvegardes d’un espace supprimé dans `clients/archives/`.

    ⚠️ ON NE SUPPRIME PAS LES FICHIERS : supprimer une base cliente est
    irréversible. Ils sont rangés de côté, hors de portée de l’application,
    avec leur horodatage — libre à l’éditeur de les effacer plus tard.
    """
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
    cible = Path(tenancy.dossier_clients()) / "archives" / f"{cle}-{horodatage}"
    cible.mkdir(parents=True, exist_ok=True)
    base = Path(tenancy.chemin_base(cle))
    if base.exists():
        shutil.move(str(base), str(cible / base.name))
    sauvegardes = Path(tenancy.dossier_sauvegardes(cle))
    if sauvegardes.exists():
        shutil.move(str(sauvegardes), str(cible / "backups"))
    return str(cible)


@app.get("/admin")
def admin_page():
    """Écran d’administration de l’éditeur (super-admin uniquement)."""
    if not _multi_mode():
        return redirect("/")
    if not _est_super_admin():
        return redirect("/")
    compte_courant = tenancy.session_compte(str(session.get("auth_sid") or "")) or {}
    return render_template(
        "admin.html",
        csrf_token=_csrf_token(),
        email=str(compte_courant.get("email") or ""),
        societe_propre=str(compte_courant.get("societe_cle") or ""),
        version=versions.charger().get("version_actuelle") or "",
    )


@app.post("/api/admin/entrer-espace")
def admin_entrer_espace():
    """Le super-administrateur ouvre SON espace ménage (celui de son compte)."""
    refus = _admin_refus()
    if refus:
        return refus
    compte_courant = tenancy.session_compte(str(session.get("auth_sid") or "")) or {}
    cle = str(compte_courant.get("societe_cle") or "")
    societe = tenancy.societe(cle) if cle else None
    if not societe or societe.get("statut") != tenancy.STATUT_ESPACE_ACTIF:
        return jsonify(error="Aucun espace ménage n’est rattaché à votre compte."), 400
    session["tenant"] = cle
    return jsonify({"ok": True, "espace": cle, "redirection": "/"})


@app.get("/api/admin/overview")
def admin_overview():
    refus = _admin_refus()
    if refus:
        return refus
    journal = versions.charger()
    return jsonify({
        "stats": tenancy.stats(),
        "tickets": tickets.stats(),
        "version": journal.get("version_actuelle") or "",
        "nouveautes_disponibles": journal.get("disponible", False),
    })


def _admin_sante_rapport() -> dict:
    espaces = []
    for societe_dict in tenancy.societes_lister():
        cle = societe_dict["cle"]
        espaces.append({
            "cle": cle,
            "database": monitoring.database_stats(Path(tenancy.chemin_base(cle))),
            "backups": monitoring.backups_stats(Path(tenancy.dossier_sauvegardes(cle))),
        })
    return monitoring.health_report(
        Path(__file__).resolve().parent, app.url_map,
        app_version=str(versions.charger().get("version_actuelle") or ""),
        core_version=plugins.CORE_VERSION,
        plugins=[{"id": str(manifest.get("id") or ""),
                  "version": str(manifest.get("version") or "")}
                 for manifest in plugins.manifests()],
        espaces=espaces)


@app.get("/api/admin/sante")
def admin_sante():
    """Santé / monitoring de l'installation (super-admin uniquement)."""
    refus = _admin_refus()
    if refus:
        return refus
    return jsonify(_admin_sante_rapport())


@app.get("/api/admin/sante/rapport.md")
def admin_sante_rapport():
    """Rapport technique daté, exportable (super-admin uniquement)."""
    refus = _admin_refus()
    if refus:
        return refus
    texte = monitoring.report_markdown(_admin_sante_rapport())
    horodatage = datetime.now().strftime("%Y%m%d-%H%M")
    return app.response_class(
        texte, mimetype="text/markdown; charset=utf-8",
        headers={"Content-Disposition":
                 f'attachment; filename="gestimenage-rapport-technique-{horodatage}.md"'})


@app.get("/api/admin/espaces")
def admin_espaces():
    refus = _admin_refus()
    if refus:
        return refus
    espaces = []
    for societe_dict in tenancy.societes_lister():
        cle = societe_dict["cle"]
        resume = tenancy.resume_espace(cle)
        resume["abonnement"] = tenancy.abonnement(cle) if resume else {}
        resume["versements"] = tenancy.versements(cle)[:8] if resume else []
        espaces.append(resume)
    return jsonify({"espaces": espaces, "facturation": tenancy.facturation_resume(),
                    "versions": list(tenancy.STATUTS_ESPACE.items()),
                    "cycles": list(tenancy.CYCLES_FACTURATION.items())})


@app.post("/api/admin/espaces")
def admin_espace_creer():
    refus = _admin_refus()
    if refus:
        return refus
    data = request.get_json(silent=True) or {}
    cle = clean_text(data.get("cle"), 40).lower() or tenancy.cle_depuis_nom(data.get("nom") or "")
    nom = clean_text(data.get("nom"), 120)
    email = clean_text(data.get("email"), 160)
    password = str(data.get("password") or "")
    if password and not tenancy.mot_de_passe_valide(password):
        return jsonify(error=f"Le mot de passe doit contenir au moins 12 caractères."), 400
    try:
        cree = _creer_espace(cle, nom, email, password)
    except (tenancy.ErreurAnnuaire, sqlite3.Error) as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(cree), 201


@app.post("/api/admin/espaces/<cle>/statut")
def admin_espace_statut(cle: str):
    refus = _admin_refus()
    if refus:
        return refus
    data = request.get_json(silent=True) or {}
    statut = clean_text(data.get("statut"), 20)
    try:
        societe_dict = tenancy.societe_statut(cle, statut)
    except tenancy.ErreurAnnuaire as exc:
        return jsonify(error=str(exc)), 400
    if statut != tenancy.STATUT_ESPACE_ACTIF:
        tenancy.sessions_revoquer_societe(cle)
    return jsonify({"espace": societe_dict})


def _facturation_meta() -> dict:
    """Listes fermées proposées par l’interface (cycles, moyens, statuts, niveaux)."""
    return {
        "cycles": tenancy.CYCLES_FACTURATION,
        "moyens": tenancy.MOYENS_PAIEMENT,
        "statuts": tenancy.STATUTS_ABONNEMENT,
        "niveaux": [{"niveau": niveau, "libelle": libelle}
                    for niveau, libelle in sorted(tenancy.NIVEAUX_RELANCE.items())],
    }


def _facturation_payload(cle: str) -> dict:
    """Tout l’état de facturation d’un espace, prêt pour la tuile d’administration."""
    societe_dict = tenancy.societe(cle) or {}
    etat = tenancy.situation(cle)
    comptes = tenancy.compte_par_societe(cle)
    gestionnaires = [item["email"] for item in comptes if item.get("role") == tenancy.ROLE_GESTIONNAIRE]
    return {
        "espace": {
            **societe_dict,
            "comptes": [item["email"] for item in comptes],
            "compte_principal": (gestionnaires[0] if gestionnaires
                                 else (comptes[0]["email"] if comptes else "")),
            "taille": tenancy.taille_base(cle),
        },
        **etat,
        "meta": _facturation_meta(),
    }


def _parametres_facturation() -> dict:
    """Réglages de l’éditeur : coordonnées de l’expéditeur et serveur d’envoi."""
    emetteur = tenancy.parametre("emetteur", {}) or {}
    config = tenancy.parametre("email", {}) or {}
    return {
        "emetteur": {
            "nom": emetteur.get("nom", ""),
            "email": emetteur.get("email", ""),
            "telephone": emetteur.get("telephone", ""),
            "iban": emetteur.get("iban", ""),
            "mention": emetteur.get("mention", ""),
        },
        "email": {
            "smtp_server": config.get("smtp_server", ""),
            "smtp_port": config.get("smtp_port", 587),
            "sender_name": config.get("sender_name", ""),
            "username": config.get("username", ""),
            "password_set": bool(config.get("password")),
        },
    }


@app.get("/api/admin/espaces/<cle>/facturation")
def admin_espace_facturation(cle: str):
    """Tuile d’abonnement : abonnement, tarifs, échéancier, paiements et relances."""
    refus = _admin_refus()
    if refus:
        return refus
    if not tenancy.societe(cle):
        return jsonify(error="Espace introuvable."), 404
    return jsonify(_facturation_payload(cle))


@app.post("/api/admin/espaces/<cle>/abonnement")
def admin_espace_abonnement(cle: str):
    """Enregistre l’abonnement en une fois ; un montant modifié ouvre une période tarifaire."""
    refus = _admin_refus()
    if refus:
        return refus
    data = request.get_json(silent=True) or {}
    try:
        tenancy.abonnement_enregistrer(
            cle, formule=clean_text(data.get("formule"), 120), montant=data.get("montant") or 0,
            cycle=clean_text(data.get("cycle"), 20) or "mensuel",
            debut=clean_text(data.get("debut"), 10),
            prochaine_echeance=clean_text(data.get("prochaine_echeance"), 10),
            statut=clean_text(data.get("statut"), 20) or "actif",
            mode_paiement=clean_text(data.get("mode_paiement"), 20),
            communication=clean_text(data.get("communication"), 120),
            notes=clean_text(data.get("notes"), 400),
            date_effet=clean_text(data.get("date_effet"), 10))
    except tenancy.ErreurAnnuaire as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(_facturation_payload(cle))


@app.post("/api/admin/espaces/<cle>/versements")
def admin_espace_versement(cle: str):
    """Enregistre un paiement (date, montant, moyen, référence, note) en une fois."""
    refus = _admin_refus()
    if refus:
        return refus
    data = request.get_json(silent=True) or {}
    try:
        versement = tenancy.versement_ajouter(
            cle, clean_text(data.get("date"), 10), data.get("montant") or 0,
            clean_text(data.get("note"), 300), moyen=clean_text(data.get("moyen"), 20),
            reference=clean_text(data.get("reference"), 120))
    except tenancy.ErreurAnnuaire as exc:
        return jsonify(error=str(exc)), 400
    payload = _facturation_payload(cle)
    payload["versement"] = versement
    return jsonify(payload), 201


@app.delete("/api/admin/espaces/<cle>/versements/<int:versement_id>")
def admin_espace_versement_supprimer(cle: str, versement_id: int):
    refus = _admin_refus()
    if refus:
        return refus
    cible = tenancy.versement(versement_id)
    if not cible or cible.get("societe_cle") != cle:
        return jsonify(error="Versement introuvable."), 404
    tenancy.versement_supprimer(versement_id)
    return jsonify(_facturation_payload(cle))


@app.get("/api/admin/espaces/<cle>/relance")
def admin_espace_relance(cle: str):
    """Aperçu de la relance (JSON) — ou la lettre en PDF avec ?format=pdf."""
    refus = _admin_refus()
    if refus:
        return refus
    if not tenancy.societe(cle):
        return jsonify(error="Espace introuvable."), 404
    try:
        niveau = int(request.args.get("niveau") or 1)
    except (TypeError, ValueError):
        niveau = 1
    try:
        relance = tenancy.relance_texte(cle, niveau)
    except tenancy.ErreurAnnuaire as exc:
        return jsonify(error=str(exc)), 400
    if clean_text(request.args.get("format"), 10) == "pdf":
        emetteur = relance.get("emetteur") or {}
        entete = " · ".join(element for element in (
            emetteur.get("nom"), emetteur.get("email"), emetteur.get("telephone")) if element)
        pied = " · ".join(element for element in (
            emetteur.get("nom"), emetteur.get("mention")) if element)
        contenu = courrier_pdf.lettre_pdf(relance["lettre"], entete=entete, pied=pied)
        return send_file(io.BytesIO(contenu), mimetype="application/pdf", as_attachment=True,
                         download_name=relance["fichier"])
    return jsonify({"relance": relance, "meta": _facturation_meta()})


@app.post("/api/admin/espaces/<cle>/relances")
def admin_espace_relance_envoyer(cle: str):
    """Enregistre la relance au journal (et l’envoie par e-mail si demandé)."""
    refus = _admin_refus()
    if refus:
        return refus
    if not tenancy.societe(cle):
        return jsonify(error="Espace introuvable."), 404
    data = request.get_json(silent=True) or {}
    try:
        niveau = int(data.get("niveau") or 1)
    except (TypeError, ValueError):
        niveau = 1
    support = "courrier" if clean_text(data.get("support"), 20) == "courrier" else "email"
    try:
        relance = tenancy.relance_texte(cle, niveau)
    except tenancy.ErreurAnnuaire as exc:
        return jsonify(error=str(exc)), 400
    objet = clean_text(data.get("objet"), 200) or relance["objet"]
    texte_relance = str(data.get("texte") or "").strip()[:8000] or relance["texte"]
    destinataire = clean_text(data.get("destinataire"), 160) or relance["destinataire"]
    envoye = False
    message = "Relance enregistrée au journal de l’espace."
    if data.get("envoyer"):
        if support != "email":
            return jsonify(error="L’envoi direct ne vaut que pour l’e-mail : "
                                 "pour un courrier, téléchargez la lettre PDF et joignez-la."), 400
        config = tenancy.parametre("email", {}) or {}
        try:
            _smtp_send_email(config, destinataire, objet, texte_relance)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except smtplib.SMTPAuthenticationError:
            return jsonify(error="Échec d’authentification SMTP : vérifiez l’adresse et le mot de passe "
                                 "(mot de passe d’application pour Gmail)."), 400
        except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
            return jsonify(error=f"Envoi impossible : {exc}"), 400
        envoye = True
        message = f"Relance envoyée par e-mail à {destinataire}."
    tenancy.relance_enregistrer(cle, niveau=niveau, support=support, destinataire=destinataire,
                                objet=objet, texte=texte_relance, montant_du=relance["montant_du"],
                                envoye=envoye)
    payload = _facturation_payload(cle)
    payload["message"] = message
    payload["envoye"] = envoye
    return jsonify(payload), 201


@app.get("/api/admin/parametres")
def admin_parametres():
    """Réglages de l’éditeur : coordonnées de l’expéditeur et serveur d’envoi des relances."""
    refus = _admin_refus()
    if refus:
        return refus
    return jsonify(_parametres_facturation())


@app.put("/api/admin/parametres")
def admin_parametres_enregistrer():
    refus = _admin_refus()
    if refus:
        return refus
    data = request.get_json(silent=True) or {}
    if isinstance(data.get("emetteur"), dict):
        brut = data["emetteur"]
        tenancy.parametre_enregistrer("emetteur", {
            "nom": clean_text(brut.get("nom"), 120),
            "email": clean_text(brut.get("email"), 160),
            "telephone": clean_text(brut.get("telephone"), 60),
            "iban": clean_text(brut.get("iban"), 60),
            "mention": clean_text(brut.get("mention"), 200),
        })
    if isinstance(data.get("email"), dict):
        brut = data["email"]
        precedent = tenancy.parametre("email", {}) or {}
        try:
            port = int(brut.get("smtp_port") or 587)
        except (TypeError, ValueError):
            return jsonify(error="Le port SMTP doit être un nombre entier."), 400
        if not 1 <= port <= 65535:
            return jsonify(error="Le port SMTP doit être compris entre 1 et 65535."), 400
        username = clean_text(brut.get("username"), 160)
        if username and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", username):
            return jsonify(error="L’adresse d’expédition n’est pas valide."), 400
        mot_de_passe = brut.get("password")
        if mot_de_passe in (None, ""):
            mot_de_passe = precedent.get("password") or ""
        else:
            mot_de_passe = str(mot_de_passe)[:200]
        tenancy.parametre_enregistrer("email", {
            "smtp_server": clean_text(brut.get("smtp_server"), 160),
            "smtp_port": port,
            "sender_name": clean_text(brut.get("sender_name"), 120) or username,
            "username": username,
            "password": mot_de_passe,
        })
    return jsonify(_parametres_facturation())


@app.post("/api/admin/parametres/email/test")
def admin_parametres_email_test():
    """Envoie un e-mail de test avec le serveur configuré pour les relances."""
    refus = _admin_refus()
    if refus:
        return refus
    data = request.get_json(silent=True) or {}
    config = tenancy.parametre("email", {}) or {}
    try:
        cible = _smtp_send_test(config, clean_text(data.get("recipient"), 160))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except smtplib.SMTPAuthenticationError:
        return jsonify(error="Échec d’authentification SMTP : vérifiez l’adresse et le mot de passe."), 400
    except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
        return jsonify(error=f"Connexion SMTP impossible : {exc}"), 400
    return jsonify(message=f"E-mail de test envoyé à {cible}.")


@app.get("/api/admin/espaces/<cle>/exporter")
def admin_espace_exporter(cle: str):
    """Télécharge la base d’un espace (copie cohérente) — à faire AVANT toute suppression."""
    refus = _admin_refus()
    if refus:
        return refus
    if not tenancy.societe(cle):
        return jsonify(error="Espace introuvable."), 404
    try:
        with _tenant_context(cle):
            content = _sqlite_snapshot_bytes()
    except Exception as exc:
        return jsonify(error=f"Export impossible : {exc}"), 500
    nom_fichier = f"gestimenage-{cle}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.sqlite3"
    return send_file(io.BytesIO(content), mimetype="application/vnd.sqlite3",
                     as_attachment=True, download_name=nom_fichier)


@app.post("/api/admin/espaces/<cle>/supprimer")
def admin_espace_supprimer(cle: str):
    """Retire un espace : la base et ses sauvegardes sont archivées, pas effacées."""
    refus = _admin_refus()
    if refus:
        return refus
    data = request.get_json(silent=True) or {}
    if clean_text(data.get("confirmer"), 40).lower() != cle:
        return jsonify(error=f"Pour confirmer, recopiez la clé de l’espace : {cle}"), 400
    if not tenancy.societe(cle):
        return jsonify(error="Espace introuvable."), 404
    tenancy.sessions_revoquer_societe(cle)
    try:
        archive = _archiver_espace(cle)
    except OSError as exc:
        return jsonify(error=f"Archivage impossible : {exc}. Aucune suppression n’a été faite."), 500
    tenancy.societe_supprimer(cle)
    return jsonify({"supprime": cle, "archive": archive})


@app.get("/api/admin/demandes")
def admin_demandes():
    refus = _admin_refus()
    if refus:
        return refus
    return jsonify({"demandes": tenancy.demandes_lister(),
                    "statuts": list(tenancy.STATUTS_DEMANDE.items())})


@app.post("/api/admin/demandes/<int:demande_id>/decision")
def admin_demande_decision(demande_id: int):
    refus = _admin_refus()
    if refus:
        return refus
    data = request.get_json(silent=True) or {}
    decision = clean_text(data.get("decision"), 20)
    demande = tenancy.demande(demande_id)
    if not demande:
        return jsonify(error="Demande introuvable."), 404
    if decision == "refuser":
        tenancy.demande_statut(demande_id, tenancy.STATUT_DEMANDE_REFUSEE, clean_text(data.get("note"), 400))
        return jsonify({"demande": tenancy.demande(demande_id)})
    if decision != "accepter":
        return jsonify(error="Décision attendue : accepter ou refuser."), 400
    cle = clean_text(data.get("cle"), 40).lower() or tenancy.cle_depuis_nom(
        data.get("nom") or demande.get("foyer") or demande.get("nom") or demande.get("email"))
    nom = clean_text(data.get("nom"), 120) or clean_text(demande.get("foyer"), 120) or clean_text(
        demande.get("nom"), 120) or cle
    password = str(data.get("password") or "")
    if password and not tenancy.mot_de_passe_valide(password):
        return jsonify(error="Le mot de passe doit contenir au moins 12 caractères."), 400
    try:
        cree = _creer_espace(cle, nom, str(demande.get("email") or ""), password)
    except (tenancy.ErreurAnnuaire, sqlite3.Error) as exc:
        return jsonify(error=str(exc)), 400
    tenancy.demande_statut(demande_id, tenancy.STATUT_DEMANDE_VALIDEE, cle)
    return jsonify({"demande": tenancy.demande(demande_id), **cree}), 201


@app.get("/api/admin/comptes")
def admin_comptes():
    refus = _admin_refus()
    if refus:
        return refus
    comptes = tenancy.comptes_lister()
    for compte_dict in comptes:
        if compte_dict.get("societe_cle"):
            societe = tenancy.societe(compte_dict["societe_cle"])
            compte_dict["societe_nom"] = societe.get("nom") if societe else ""
    return jsonify({"comptes": comptes, "roles": list(tenancy.ROLES),
                    "societes": tenancy.societes_lister()})


@app.post("/api/admin/comptes")
def admin_compte_creer():
    refus = _admin_refus()
    if refus:
        return refus
    data = request.get_json(silent=True) or {}
    role = clean_text(data.get("role"), 20) or tenancy.ROLE_GESTIONNAIRE
    password = str(data.get("password") or "")
    if password and not tenancy.mot_de_passe_valide(password):
        return jsonify(error="Le mot de passe doit contenir au moins 12 caractères."), 400
    mot_de_passe = password or _mot_de_passe_provisoire()
    try:
        compte_dict = tenancy.compte_creer(
            clean_text(data.get("societe_cle"), 40).lower(), clean_text(data.get("email"), 160),
            mot_de_passe, role)
    except tenancy.ErreurAnnuaire as exc:
        return jsonify(error=str(exc)), 400
    return jsonify({"compte": compte_dict,
                    "mot_de_passe": "" if password else mot_de_passe}), 201


@app.post("/api/admin/comptes/<int:compte_id>/mot-de-passe")
def admin_compte_mot_de_passe(compte_id: int):
    refus = _admin_refus()
    if refus:
        return refus
    if not tenancy.compte(compte_id):
        return jsonify(error="Compte introuvable."), 404
    data = request.get_json(silent=True) or {}
    password = str(data.get("password") or "")
    if password and not tenancy.mot_de_passe_valide(password):
        return jsonify(error="Le mot de passe doit contenir au moins 12 caractères."), 400
    mot_de_passe = password or _mot_de_passe_provisoire()
    tenancy.compte_maj_mot_de_passe(compte_id, mot_de_passe)
    tenancy.sessions_revoquer_compte(compte_id)
    return jsonify({"ok": True, "mot_de_passe": "" if password else mot_de_passe})


@app.post("/api/admin/comptes/<int:compte_id>/actif")
def admin_compte_actif(compte_id: int):
    refus = _admin_refus()
    if refus:
        return refus
    if not tenancy.compte(compte_id):
        return jsonify(error="Compte introuvable."), 404
    data = request.get_json(silent=True) or {}
    tenancy.compte_actif(compte_id, bool(data.get("actif")))
    return jsonify({"compte": tenancy.compte(compte_id)})


@app.post("/api/admin/comptes/<int:compte_id>/sessions/revoquer")
def admin_compte_sessions(compte_id: int):
    refus = _admin_refus()
    if refus:
        return refus
    if not tenancy.compte(compte_id):
        return jsonify(error="Compte introuvable."), 404
    tenancy.sessions_revoquer_compte(compte_id)
    return jsonify({"ok": True})


@app.delete("/api/admin/comptes/<int:compte_id>")
def admin_compte_supprimer(compte_id: int):
    refus = _admin_refus()
    if refus:
        return refus
    compte_dict = tenancy.compte(compte_id)
    if not compte_dict:
        return jsonify(error="Compte introuvable."), 404
    if compte_dict.get("role") == tenancy.ROLE_SUPER_ADMIN and compte_id == int(
            (tenancy.session_compte(str(session.get("auth_sid") or "")) or {}).get("id") or 0):
        return jsonify(error="Impossible de supprimer votre propre compte d’administration."), 400
    tenancy.compte_supprimer(compte_id)
    return jsonify({"supprime": compte_id})


@app.get("/api/admin/tickets")
def admin_tickets():
    refus = _admin_refus()
    if refus:
        return refus
    statuts = request.args.get("statuts", "")
    filtre_statuts = [element for element in statuts.split(",") if element] if statuts else None
    if clean_text(request.args.get("filtre"), 20) == "a_traiter":
        filtre_statuts = list(tickets.STATUTS_A_TRAITER)
    liste = tickets.lister(societe=clean_text(request.args.get("societe"), 40) or None,
                           statuts=filtre_statuts, tri="priorite")
    societes = {item["cle"]: item["nom"] for item in tenancy.societes_lister()}
    for ticket in liste:
        ticket["societe_nom"] = societes.get(ticket.get("societe") or "", ticket.get("societe") or "")
    return jsonify({"tickets": liste, "meta": _support_meta(),
                    "a_traiter": tickets.a_traiter(), "non_lus": tickets.non_lus(None, tickets.ROLE_SUPPORT),
                    "societes": societes})


@app.get("/api/admin/tickets/<int:ticket_id>")
def admin_ticket_detail(ticket_id: int):
    refus = _admin_refus()
    if refus:
        return refus
    ticket = tickets.lire(ticket_id)
    if not ticket:
        return jsonify(error="Ticket introuvable."), 404
    tickets.marquer_vu(ticket_id, tickets.ROLE_SUPPORT)
    societe = tenancy.societe(ticket.get("societe") or "")
    payload = _ticket_payload(ticket, role=tickets.ROLE_SUPPORT)
    payload["societe_nom"] = societe.get("nom") if societe else ""
    return jsonify({"ticket": payload, "meta": _support_meta()})


@app.post("/api/admin/tickets/<int:ticket_id>/messages")
def admin_ticket_message(ticket_id: int):
    refus = _admin_refus()
    if refus:
        return refus
    if not tickets.lire(ticket_id):
        return jsonify(error="Ticket introuvable."), 404
    data = request.get_json(silent=True) or {}
    auteur = str((session.get("auth_user") or {}).get("email") or "support")
    try:
        tickets.ajouter_message(ticket_id, auteur, tickets.ROLE_SUPPORT,
                                str(data.get("texte") or ""), interne=bool(data.get("interne")))
    except tickets.ErreurTicket as exc:
        return jsonify(error=str(exc)), 400
    tickets.marquer_vu(ticket_id, tickets.ROLE_SUPPORT)
    return jsonify({"ticket": _ticket_payload(tickets.lire(ticket_id), role=tickets.ROLE_SUPPORT)})


@app.post("/api/admin/tickets/<int:ticket_id>/statut")
def admin_ticket_statut(ticket_id: int):
    refus = _admin_refus()
    if refus:
        return refus
    if not tickets.lire(ticket_id):
        return jsonify(error="Ticket introuvable."), 404
    data = request.get_json(silent=True) or {}
    auteur = str((session.get("auth_user") or {}).get("email") or "support")
    try:
        tickets.changer_statut(ticket_id, clean_text(data.get("statut"), 30), tickets.ROLE_SUPPORT, auteur)
    except tickets.ErreurTicket as exc:
        return jsonify(error=str(exc)), 400
    return jsonify({"ticket": _ticket_payload(tickets.lire(ticket_id), role=tickets.ROLE_SUPPORT)})


# ---- Paramètres de l’application (thème et configuration e-mail) ----

def _get_setting(db: sqlite3.Connection, key: str, default=None):
    row = db.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    if row is None:
        return default
    try:
        return json.loads(row["value"])
    except (TypeError, ValueError):
        return default


def _set_setting(db: sqlite3.Connection, key: str, value) -> None:
    db.execute(
        "INSERT INTO app_settings(key, value, updated_at) VALUES(?, ?, CURRENT_TIMESTAMP) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
        (key, json.dumps(value, ensure_ascii=False)),
    )


def _normalize_palette_custom(raw, base=None) -> dict:
    """Valide et normalise les trois couleurs d’une palette personnalisée (#RRGGBB)."""
    result = dict(base or SETTINGS_PALETTE_CUSTOM_DEFAULT)
    if raw is None:
        return result
    if not isinstance(raw, dict):
        raise ValueError("Les couleurs de la palette personnalisée sont invalides.")
    for key in SETTINGS_PALETTE_CUSTOM_KEYS:
        if key not in raw:
            continue
        value = str(raw.get(key) or "").strip()
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError("Choisissez trois couleurs valides au format #RRGGBB (accent, teinte douce et couleur foncée).")
        result[key] = value.lower()
    return result


def _sidebar_options(db: sqlite3.Connection) -> dict:
    """Options des sections latérales : activées ou non (Emprunts, Projets, Voyages)."""
    raw = _get_setting(db, "sidebar_options", {}) or {}
    if not isinstance(raw, dict):
        raw = {}
    options: dict[str, bool] = {}
    for key, meta in SIDEBAR_OPTIONS.items():
        options[key] = bool(raw.get(key, meta["default"]))
    return options


def _modules_payload(db: sqlite3.Connection) -> list[dict]:
    """Modules internes autorisés et leur activation pour ce foyer.

    L'activation vit dans les réglages de la base du foyer : chaque espace
    multi-clients a donc ses propres modules, et désactiver un module ne
    supprime jamais ses données. En démo, un module marqué demo_enabled
    est consultable en lecture seule.
    """
    raw = _get_setting(db, "modules_enabled", {}) or {}
    if not isinstance(raw, dict):
        raw = {}
    registry = {
        entry.get("id"): entry
        for entry in app.extensions.get("gestimenage_modules", [])
    }
    payload = []
    for manifest in plugins.manifests():
        entry = registry.get(manifest["id"], {})
        loaded = bool(entry.get("loaded", manifest.get("loaded")))
        if _demo_mode() and manifest.get("demo_enabled"):
            enabled = loaded
        elif manifest["id"] in raw:
            enabled = loaded and bool(raw.get(manifest["id"]))
        elif manifest["id"] in ("protection", "sante"):
            # Reprise de l'ancienne option latérale : Assurances et Santé
            # étaient actives par défaut, elles ne disparaissent pas au
            # passage en plugins tant que le foyer n'a pas tranché.
            legacy_key = "assurances" if manifest["id"] == "protection" else "sante"
            enabled = loaded and bool(_sidebar_options(db).get(legacy_key))
        else:
            enabled = loaded and bool(manifest.get("default_enabled", False))
        payload.append({
            "id": manifest["id"],
            "label": manifest.get("label", manifest["id"]),
            "version": manifest.get("version", ""),
            "description": manifest.get("description", ""),
            "default_enabled": bool(manifest.get("default_enabled", False)),
            "menu": manifest.get("menu", {}),
            "integration": manifest.get("integration", {}),
            "loaded": loaded,
            "enabled": enabled,
            "error": entry.get("error") or manifest.get("error", ""),
        })
    return payload


def _module_enabled(db: sqlite3.Connection, module_id: str) -> bool:
    return any(
        item["id"] == module_id and item["enabled"]
        for item in _modules_payload(db)
    )


def _settings_payload(db: sqlite3.Connection) -> dict:
    theme = _get_setting(db, "theme", "light")
    if theme not in SETTINGS_THEMES:
        theme = "light"
    palette = _get_setting(db, "palette", SETTINGS_PALETTE_DEFAULT)
    if palette not in SETTINGS_PALETTES:
        palette = SETTINGS_PALETTE_DEFAULT
    try:
        palette_custom = _normalize_palette_custom(_get_setting(db, "palette_custom", None))
    except ValueError:
        palette_custom = dict(SETTINGS_PALETTE_CUSTOM_DEFAULT)
    # Vrai dès que l’utilisateur a enregistré lui-même ses trois couleurs : au retour sur
    # « Personnalisée », on les restaure au lieu de repartir de la palette affichée.
    palette_custom_saved = bool(_get_setting(db, "palette_custom_saved", False))
    email = _get_setting(db, "email", {}) or {}
    if not isinstance(email, dict):
        email = {}
    try:
        port = int(email.get("smtp_port") or 587)
    except (TypeError, ValueError):
        port = 587
    if not 1 <= port <= 65535:
        port = 587
    return {
        "theme": theme,
        "palette": palette,
        "palette_allowed": list(SETTINGS_PALETTES),
        "palette_custom": palette_custom,
        "palette_custom_saved": palette_custom_saved,
        "palette_custom_default": dict(SETTINGS_PALETTE_CUSTOM_DEFAULT),
        "pivot_day": _pivot_day(db),
        "operation_categories": _operation_categories(db),
        "operation_categories_custom": _custom_categories(db),
        "sidebar_options": _sidebar_options(db),
        "sidebar_options_meta": [
            {"key": key, "label": meta["label"], "hint": meta["hint"], "default": meta["default"]}
            for key, meta in SIDEBAR_OPTIONS.items()
        ],
        "modules": _modules_payload(db),
        "rental_letters": _rental_letter_templates(db),
        "rental_letter_defaults": _default_rental_letters(),
        "rental_letter_meta": RENTAL_LETTER_META,
        "rental_letter_placeholders": RENTAL_LETTER_PLACEHOLDERS,
        "email": {
            "provider": clean_text(email.get("provider"), 30),
            "smtp_server": clean_text(email.get("smtp_server"), 160),
            "smtp_port": port,
            "sender_name": clean_text(email.get("sender_name"), 120),
            "username": clean_text(email.get("username"), 160),
            "password_set": bool(email.get("password")),
        },
        "email_providers": [
            {"key": key, "label": value["label"], "server": value["server"], "port": value["port"]}
            for key, value in EMAIL_PROVIDERS.items()
        ],
        "auth": _auth_payload(db),
        "backup": _backup_settings(db),
    }


# ---- Aide à l’encodage : dernier indice santé publié par Statbel ----

def _parse_health_index_zip(content: bytes) -> dict:
    """Lit l’archive Statbel « CPI All base years » (colonnes séparées par |)."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise ValueError("Le fichier Statbel de l’indice santé est illisible.") from exc
    name = next((entry for entry in archive.namelist() if entry.lower().endswith(".txt")), None)
    if name is None:
        raise ValueError("Aucune série d’indice santé dans le fichier Statbel.")
    text_data = archive.read(name).decode("utf-8-sig", errors="replace")
    lines = [line for line in text_data.splitlines() if line.strip()]
    if not lines:
        raise ValueError("Le fichier Statbel de l’indice santé est vide.")
    header = [part.strip() for part in lines[0].split("|")]
    positions = {column: index for index, column in enumerate(header)}
    needed = ("NM_YR", "NM_MTH", "MS_HLTH_IDX", "NM_BASE_YR")
    if any(column not in positions for column in needed):
        raise ValueError("Format Statbel inattendu pour l’indice santé.")
    series: dict[int, dict] = {}
    for line in lines[1:]:
        parts = line.split("|")
        if len(parts) <= max(positions[column] for column in needed):
            continue
        raw_value = parts[positions["MS_HLTH_IDX"]].strip()
        if not raw_value or raw_value == ".":
            continue
        try:
            year = int(parts[positions["NM_YR"]])
            month = int(parts[positions["NM_MTH"]])
            base = int(parts[positions["NM_BASE_YR"]])
            value = float(raw_value)
        except ValueError:
            continue
        if not 1 <= month <= 12:
            continue
        current = series.get(base)
        if current is None or (year, month) > (current["year"], current["month"]):
            series[base] = {"year": year, "month": month, "value": round(value, 2)}
    if not series:
        raise ValueError("Aucun indice santé n’a été trouvé dans les données Statbel.")
    return {
        "bases": sorted(series),
        "series": {str(base): data for base, data in series.items()},
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "source": "Statbel — Indice des prix à la consommation et indice santé",
    }


def _load_health_index_data(force: bool = False) -> dict:
    cache = HEALTH_INDEX_CACHE_PATH
    if cache.exists() and not force:
        try:
            if time.time() - cache.stat().st_mtime < HEALTH_INDEX_CACHE_DAYS * 86400:
                cached = json.loads(cache.read_text(encoding="utf-8"))
                if cached.get("series"):
                    return cached
        except (OSError, ValueError):
            pass
    try:
        response = requests.get(HEALTH_INDEX_URL, headers={"User-Agent": "GestiMenage/1.0"}, timeout=60)
        response.raise_for_status()
        data = _parse_health_index_zip(response.content)
    except Exception as exc:
        if cache.exists():
            try:
                cached = json.loads(cache.read_text(encoding="utf-8"))
                if cached.get("series"):
                    cached["stale"] = True
                    return cached
            except (OSError, ValueError):
                pass
        raise RuntimeError("Impossible de récupérer l’indice santé auprès de Statbel pour le moment.") from exc
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return data


@app.get("/api/health-index/latest")
def health_index_latest():
    raw_base = request.args.get("base", str(HEALTH_INDEX_BASE_DEFAULT))
    try:
        base = int(raw_base)
    except (TypeError, ValueError):
        return jsonify(error="Choisissez une base d’indice valide (base 2013 = 100 par défaut)."), 400
    try:
        data = _load_health_index_data()
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 503
    series = data.get("series") or {}
    bases = sorted(int(key) for key in series.keys())
    if str(base) not in series:
        return jsonify(error=f"Base {base} indisponible. Bases disponibles : {', '.join(str(item) for item in bases)}."), 400
    item = series[str(base)]
    return jsonify({
        "base_year": base,
        "bases": bases,
        "year": item["year"],
        "month": item["month"],
        "value": item["value"],
        "month_iso": f"{item['year']}-{item['month']:02d}",
        "month_label": f"{MONTHS[item['month'] - 1].lower()} {item['year']}",
        "source": data.get("source") or "Statbel — Indice des prix à la consommation et indice santé",
        "stale": bool(data.get("stale")),
    })



@app.get("/api/settings")
def get_settings():
    with connect_db() as db:
        return jsonify(_settings_payload(db))


@app.put("/api/settings")
def update_settings():
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        _settings_before = {
            key: _get_setting(db, key, None)
            for key in ("theme", "palette", "palette_custom", "pivot_day",
                        "email", "rental_letters", "sidebar_options",
                        "modules_enabled", "backup")
            if key in data
        }
        _modules_before = {
            item["id"]: item["enabled"] for item in _modules_payload(db)
        } if "modules_enabled" in data else {}
        if "theme" in data:
            theme = clean_text(data.get("theme"), 10) or "light"
            if theme not in SETTINGS_THEMES:
                return jsonify(error="Choisissez un thème valide (clair ou sombre)."), 400
            _set_setting(db, "theme", theme)
        if "palette" in data:
            palette = clean_text(data.get("palette"), 20) or SETTINGS_PALETTE_DEFAULT
            if palette not in SETTINGS_PALETTES:
                return jsonify(error="Choisissez une palette de couleurs valide."), 400
            _set_setting(db, "palette", palette)
        if "palette_custom" in data:
            try:
                previous_custom = _normalize_palette_custom(_get_setting(db, "palette_custom", None))
                palette_custom = _normalize_palette_custom(data.get("palette_custom"), previous_custom)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            _set_setting(db, "palette_custom", palette_custom)
            _set_setting(db, "palette_custom_saved", True)
        if "pivot_day" in data:
            raw_pivot = data.get("pivot_day")
            if isinstance(raw_pivot, bool):
                return jsonify(error="Choisissez un jour pivot entre 1 et 31."), 400
            try:
                pivot_day = int(raw_pivot)
            except (TypeError, ValueError):
                return jsonify(error="Choisissez un jour pivot entre 1 et 31."), 400
            if not PIVOT_DAY_MIN <= pivot_day <= PIVOT_DAY_MAX:
                return jsonify(error="Choisissez un jour pivot entre 1 et 31."), 400
            _set_setting(db, "pivot_day", pivot_day)
            # Aucune migration rétroactive : les opérations déjà enregistrées gardent
            # leur mois d’imputation. Le nouveau jour pivot s’applique aux opérations
            # créées (ou modifiées explicitement) après ce réglage.
        if "email" in data:
            raw = data.get("email") or {}
            if not isinstance(raw, dict):
                return jsonify(error="Paramètres e-mail invalides."), 400
            previous = _get_setting(db, "email", {}) or {}
            if not isinstance(previous, dict):
                previous = {}
            provider = clean_text(raw.get("provider"), 30)
            if provider and provider not in EMAIL_PROVIDERS:
                return jsonify(error="Choisissez un fournisseur e-mail valide."), 400
            smtp_server = clean_text(raw.get("smtp_server"), 160)
            raw_port = raw.get("smtp_port")
            if raw_port in (None, ""):
                smtp_port = 587
            else:
                try:
                    smtp_port = int(raw_port)
                except (TypeError, ValueError):
                    return jsonify(error="Le port SMTP doit être un nombre entier."), 400
            if not 1 <= smtp_port <= 65535:
                return jsonify(error="Le port SMTP doit être compris entre 1 et 65535."), 400
            sender_name = clean_text(raw.get("sender_name"), 120)
            username = clean_text(raw.get("username"), 160)
            if username and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", username):
                return jsonify(error="L’adresse e-mail d’expédition n’est pas valide."), 400
            password = raw.get("password")
            if password in (None, ""):
                password = previous.get("password") or ""
            else:
                password = str(password)[:200]
            # Le chiffrement n’est pas stocké : il se déduit du port (voir _smtp_send_test).
            _set_setting(db, "email", {
                "provider": provider,
                "smtp_server": smtp_server,
                "smtp_port": smtp_port,
                "sender_name": sender_name,
                "username": username,
                "password": password,
            })
        if "rental_letters" in data:
            raw_letters = data.get("rental_letters")
            if not isinstance(raw_letters, dict):
                return jsonify(error="Modèles de courriers invalides."), 400
            current = _rental_letter_templates(db)
            defaults = _default_rental_letters()
            merged = dict(current)
            for key in defaults:
                if key not in raw_letters:
                    continue
                item = raw_letters.get(key)
                if item is None:
                    merged[key] = defaults[key]
                    continue
                if not isinstance(item, dict):
                    return jsonify(error="Modèle de courrier invalide."), 400
                subject = clean_text(item.get("subject"), 300)
                body = clean_text(item.get("body"), 8000)
                if not subject and not body:
                    merged[key] = defaults[key]
                else:
                    merged[key] = {
                        "subject": subject or current[key]["subject"],
                        "body": body or current[key]["body"],
                    }
            _set_setting(db, "rental_letters", merged)
        if "sidebar_options" in data:
            raw_options = data.get("sidebar_options")
            if not isinstance(raw_options, dict):
                return jsonify(error="Options de sections invalides."), 400
            merged_options = _sidebar_options(db)
            for key, value in raw_options.items():
                if key not in SIDEBAR_OPTIONS:
                    return jsonify(error="Option de section inconnue."), 400
                if not isinstance(value, bool):
                    return jsonify(error="Choisissez une valeur oui / non pour chaque option."), 400
                merged_options[key] = value
            _set_setting(db, "sidebar_options", merged_options)
        if "modules_enabled" in data:
            raw_modules = data.get("modules_enabled")
            if not isinstance(raw_modules, dict):
                return jsonify(error="Activation des modules invalide."), 400
            known = {item["id"] for item in _modules_payload(db)}
            current = _get_setting(db, "modules_enabled", {}) or {}
            if not isinstance(current, dict):
                current = {}
            for key, value in raw_modules.items():
                if key not in known:
                    return jsonify(error="Module inconnu."), 400
                if not isinstance(value, bool):
                    return jsonify(error="Choisissez une valeur oui / non pour chaque module."), 400
                current[key] = value
            _set_setting(db, "modules_enabled", current)
        if "backup" in data:
            raw_backup = data.get("backup")
            if not isinstance(raw_backup, dict):
                return jsonify(error="Paramètres de sauvegarde invalides."), 400
            current_backup = _backup_settings(db)
            if "auto" in raw_backup:
                if not isinstance(raw_backup.get("auto"), bool):
                    return jsonify(error="Choisissez une valeur oui / non pour la sauvegarde automatique."), 400
                current_backup["auto"] = raw_backup["auto"]
            if "frequency" in raw_backup:
                frequency = clean_text(raw_backup.get("frequency"), 20)
                if frequency not in BACKUP_FREQUENCIES:
                    return jsonify(error="Choisissez une fréquence de sauvegarde valide (jour, semaine ou mois)."), 400
                current_backup["frequency"] = frequency
            if "keep" in raw_backup:
                message_keep = (f"Le nombre de copies conservées doit être compris entre "
                                f"{BACKUP_KEEP_MIN} et {BACKUP_KEEP_MAX}.")
                raw_keep = raw_backup.get("keep")
                if isinstance(raw_keep, bool):
                    return jsonify(error=message_keep), 400
                try:
                    keep = int(raw_keep)
                except (TypeError, ValueError):
                    return jsonify(error=message_keep), 400
                if not BACKUP_KEEP_MIN <= keep <= BACKUP_KEEP_MAX:
                    return jsonify(error=message_keep), 400
                current_backup["keep"] = keep
            _set_setting(db, "backup", current_backup)
            # La rétention s’applique immédiatement.
            try:
                _backup_prune(current_backup["keep"])
            except OSError:
                pass
        # Journal (§8.3) : paramètres et activations de plugins, secrets
        # retirés par sanitize (mot de passe SMTP jamais journalisé).
        _settings_after = {
            key: _get_setting(db, key, None) for key in _settings_before
        }
        if _settings_before != _settings_after:
            _audit(db, "parametres", "modification", "parametres", "",
                   "Paramètres du foyer",
                   before=_settings_before, after=_settings_after)
        if "modules_enabled" in data:
            for item in _modules_payload(db):
                if _modules_before.get(item["id"]) != item["enabled"]:
                    _audit(db, "plugins",
                           "activation" if item["enabled"] else "desactivation",
                           "plugin", item["id"], item["label"],
                           before={"enabled": _modules_before.get(item["id"])},
                           after={"enabled": item["enabled"]})
        payload = _settings_payload(db)
    return jsonify(payload)


@app.post("/api/settings/categories")
def add_setting_category():
    """Ajoute une nature d’opération : doublons refusés, synonymes ou termes proches signalés."""
    data = request.get_json(silent=True) or {}
    kind = clean_text(data.get("kind"), 20)
    if kind not in CATEGORY_KINDS:
        return jsonify(error="Choisissez un type d’opération valide (recette ou dépense)."), 400
    name = clean_text(data.get("name"), CATEGORY_NAME_MAX)
    if not name:
        return jsonify(error="Saisissez le nom de la nouvelle nature d’opération."), 400
    key = _category_key(name)
    if not key:
        return jsonify(error="Le nom de la nature d’opération n’est pas valide."), 400
    force = _flag(data.get("force"))
    with connect_db() as db:
        existing = _operation_categories(db)[kind]
        for candidate in existing:
            if _category_key(candidate) == key:
                return jsonify(error=f"Cette nature existe déjà : « {candidate} ». Les doublons ne sont pas autorisés."), 400
        match = _category_close_match(name, existing)
        if match and not force:
            reason, candidate = match
            qualifier = "un synonyme" if reason == "synonyme" else "très proche"
            return jsonify(
                error=f"« {name} » semble être {qualifier} de « {candidate} », déjà présent dans les natures. Confirmez pour forcer l’ajout.",
                warning=True,
                conflict={"kind": reason, "candidate": candidate},
            ), 409
        custom = _custom_categories(db)
        custom[kind].append(name)
        _set_setting(db, "operation_categories", custom)
        _audit(db, "parametres", "creation", "nature_operation", kind, name,
               after={"kind": kind, "name": name})
        db.commit()
        payload = _settings_payload(db)
    payload["added"] = name
    payload["forced"] = bool(match and force)
    return jsonify(payload), 201


@app.delete("/api/settings/categories")
def delete_setting_category():
    """Retire une nature ajoutée par le gestionnaire (les opérations existantes sont conservées)."""
    data = request.get_json(silent=True) or {}
    kind = clean_text(data.get("kind") or request.args.get("kind"), 20)
    if kind not in CATEGORY_KINDS:
        return jsonify(error="Choisissez un type d’opération valide (recette ou dépense)."), 400
    name = clean_text(data.get("name") or request.args.get("name"), CATEGORY_NAME_MAX)
    key = _category_key(name)
    if not key:
        return jsonify(error="Indiquez la nature d’opération à retirer."), 400
    with connect_db() as db:
        custom = _custom_categories(db)
        kept = [item for item in custom[kind] if _category_key(item) != key]
        if len(kept) == len(custom[kind]):
            return jsonify(error="Seules les natures que vous avez ajoutées peuvent être retirées."), 400
        custom[kind] = kept
        _set_setting(db, "operation_categories", custom)
        _audit(db, "parametres", "suppression", "nature_operation", kind, name,
               before={"kind": kind, "name": name})
        db.commit()
        payload = _settings_payload(db)
    return jsonify(payload)




# ---------------------------------------------------------------------------
# Sauvegarde et restauration de la base de données
# ---------------------------------------------------------------------------
# La base SQLite est le seul fichier de données : une sauvegarde est une copie
# complète et cohérente de ce fichier (API de sauvegarde « en ligne » de SQLite,
# donc lisible même pendant que l’application travaille). Les copies automatiques
# sont déposées dans un dossier dédié, la copie « poste de travail » est
# téléchargée par le navigateur, et la restauration remplace la base après
# contrôle d’intégrité — jamais à l’aveugle.
BACKUP_FREQUENCIES = {
    "daily": {"label": "Chaque jour", "days": 1},
    "weekly": {"label": "Chaque semaine", "days": 7},
    "monthly": {"label": "Chaque mois", "days": 30},
}
BACKUP_KIND_LABELS = {
    "auto": "Automatique",
    "manual": "Manuelle",
    "avant-restauration": "Avant restauration",
}
BACKUP_KEEP_MIN = 1
BACKUP_KEEP_MAX = 30
BACKUP_KEEP_DEFAULT = 7
# Une sauvegarde automatique est signalée « en retard » après deux fois la fréquence.
BACKUP_ALERT_LATE_FACTOR = 2
BACKUP_TICK_SECONDS = 300
BACKUP_REQUIRED_TABLES = ("members", "transactions", "app_settings")
BACKUP_NAME_RE = re.compile(
    r"^gestimenage-(auto|manual|avant-restauration)-\d{8}-\d{6}(?:-\d+)?\.sqlite3$"
)
_BACKUP_TICK_AT = 0.0


def _backup_dir_path() -> Path:
    """Dossier des copies : GESTIMENAGE_BACKUP_DIR, sinon un dossier par espace.

    Mono-espace : `instance/backups`. Multi-clients : `instance/backups/<cle>`,
    de sorte qu’une sauvegarde d’un client ne puisse jamais contenir — ni
    écraser — les données d’un autre.
    """
    custom = os.environ.get("GESTIMENAGE_BACKUP_DIR", "").strip()
    if custom:
        return Path(custom)
    cle = _active_tenant()
    if cle and not _demo_mode() and _multi_mode():
        try:
            return Path(tenancy.dossier_sauvegardes(cle))
        except Exception:
            pass
    return Path(DB_PATH).parent / "backups"


def _backup_settings(db: sqlite3.Connection) -> dict:
    """Réglages de la sauvegarde automatique : activation, fréquence, copies conservées."""
    raw = _get_setting(db, "backup", {}) or {}
    if not isinstance(raw, dict):
        raw = {}
    frequency = str(raw.get("frequency") or "daily")
    if frequency not in BACKUP_FREQUENCIES:
        frequency = "daily"
    try:
        keep = int(raw.get("keep", BACKUP_KEEP_DEFAULT))
    except (TypeError, ValueError):
        keep = BACKUP_KEEP_DEFAULT
    keep = max(BACKUP_KEEP_MIN, min(BACKUP_KEEP_MAX, keep))
    return {"auto": raw.get("auto") is True, "frequency": frequency, "keep": keep}


def _backup_state(db: sqlite3.Connection) -> dict:
    """État de la dernière sauvegarde : dernier succès, dernier échec, restauration."""
    raw = _get_setting(db, "backup_state", {}) or {}
    if not isinstance(raw, dict):
        raw = {}
    state: dict[str, str] = {}
    for key in ("last_at", "last_kind", "last_file", "last_error", "last_error_at",
                "last_auto_at", "restored_at", "restored_from"):
        value = raw.get(key)
        state[key] = str(value) if value not in (None, "") else ""
    return state


def _bytes_fr(size: object) -> str:
    try:
        value = float(size or 0)
    except (TypeError, ValueError):
        value = 0.0
    if value >= 1024 * 1024:
        return f"{value / (1024 * 1024):.1f} Mo".replace(".", ",")
    if value >= 1024:
        return f"{value / 1024:.0f} Ko"
    return f"{value:.0f} o"


def _backup_stamp_label(value: str) -> str:
    """Horodatage ISO rendu lisible (26/12/2026 à 14:35) ; vide si absent."""
    try:
        moment = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return ""
    return f"{moment.day:02d}/{moment.month:02d}/{moment.year} à {moment.hour:02d}:{moment.minute:02d}"


def _backup_files() -> list[dict]:
    """Copies présentes dans le dossier de sauvegarde, la plus récente d’abord."""
    directory = _backup_dir_path()
    if not directory.exists():
        return []
    items: list[dict] = []
    try:
        entries = list(directory.iterdir())
    except OSError:
        return []
    for entry in entries:
        match = BACKUP_NAME_RE.match(entry.name)
        if not match:
            continue
        try:
            if not entry.is_file():
                continue
            stats = entry.stat()
        except OSError:
            continue
        moment = datetime.fromtimestamp(stats.st_mtime)
        items.append({
            "name": entry.name, "path": entry, "kind": match.group(1),
            "kind_label": BACKUP_KIND_LABELS.get(match.group(1), match.group(1)),
            "size": int(stats.st_size), "size_label": _bytes_fr(stats.st_size),
            "created_at": moment.isoformat(timespec="seconds"),
            "created_label": moment.strftime("%d/%m/%Y à %H:%M"),
        })
    items.sort(key=lambda item: (item["created_at"], item["name"]), reverse=True)
    return items


def _sqlite_snapshot_to(target: Path) -> None:
    """Copie cohérente de la base vers un fichier : API backup de SQLite (à chaud)."""
    source = sqlite3.connect(_active_db_path())
    try:
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
            destination.commit()
        finally:
            destination.close()
    finally:
        source.close()


def _sqlite_snapshot_bytes() -> bytes:
    """Copie cohérente de la base en mémoire, prête à être téléchargée."""
    source = sqlite3.connect(_active_db_path())
    try:
        memory = sqlite3.connect(":memory:")
        try:
            source.backup(memory)
            if hasattr(memory, "serialize"):
                return bytes(memory.serialize())
        finally:
            memory.close()
    finally:
        source.close()
    # Repli pour un Python sans Connection.serialize : copie dans un fichier temporaire.
    directory = _backup_dir_path()
    directory.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(suffix=".sqlite3", dir=str(directory))
    os.close(handle)
    temp_path = Path(temp_name)
    try:
        _sqlite_snapshot_to(temp_path)
        return temp_path.read_bytes()
    finally:
        try:
            temp_path.unlink()
        except OSError:
            pass


def _backup_validate_source(path: Path) -> dict:
    """Contrôle qu’un fichier est une base GestiMénage saine ; rend le nombre de lignes clés.

    Un fichier n’est JAMAIS restauré sans avoir passé ces contrôles : lisibilité
    SQLite, intégrité, et présence des tables de l’application.
    """
    if not path.exists():
        raise ValueError("Le fichier de sauvegarde est introuvable.")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ValueError("Le fichier de sauvegarde est illisible.") from exc
    if size == 0:
        raise ValueError("Le fichier de sauvegarde est vide.")
    uri = f"file:{path.as_posix()}?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise ValueError("Le fichier n’est pas une base SQLite lisible.") from exc
    try:
        connection.row_factory = sqlite3.Row
        try:
            check = connection.execute("PRAGMA integrity_check").fetchone()
            verdict = str(check[0] if check else "").strip().lower()
        except sqlite3.DatabaseError as exc:
            raise ValueError("Le fichier n’est pas une base SQLite valide.") from exc
        if verdict != "ok":
            raise ValueError("La base de sauvegarde est endommagée : le contrôle d’intégrité a échoué.")
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        missing = [name for name in BACKUP_REQUIRED_TABLES if name not in tables]
        if missing:
            raise ValueError("Ce fichier ne contient pas les tables de GestiMénage attendues.")
        counts: dict[str, int] = {}
        for table in ("members", "transactions", "savings_accounts", "properties", "loans"):
            if table in tables:
                counts[table] = int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] or 0)
        return counts
    finally:
        connection.close()


def _backup_create(kind: str) -> dict:
    """Crée une copie de la base dans le dossier de sauvegarde et la contrôle."""
    if kind not in BACKUP_KIND_LABELS:
        raise ValueError("Type de sauvegarde inconnu.")
    directory = _backup_dir_path()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"gestimenage-{kind}-{stamp}.sqlite3"
    target = directory / name
    suffix = 2
    while target.exists():
        name = f"gestimenage-{kind}-{stamp}-{suffix}.sqlite3"
        target = directory / name
        suffix += 1
    _sqlite_snapshot_to(target)
    # Une copie qui ne serait pas relisible ne doit jamais être annoncée comme réussie.
    _backup_validate_source(target)
    stats = target.stat()
    moment = datetime.fromtimestamp(stats.st_mtime)
    return {
        "name": name, "kind": kind, "kind_label": BACKUP_KIND_LABELS[kind],
        "size": int(stats.st_size), "size_label": _bytes_fr(stats.st_size),
        "created_at": moment.isoformat(timespec="seconds"),
        "created_label": moment.strftime("%d/%m/%Y à %H:%M"),
    }


def _backup_prune(keep: int) -> list[str]:
    """Ne garde que les `keep` copies les plus récentes (la dernière « avant restauration » est protégée)."""
    files = _backup_files()
    protected = next((item["name"] for item in files if item["kind"] == "avant-restauration"), "")
    removed: list[str] = []
    kept = 0
    for item in files:
        if item["name"] == protected:
            continue
        kept += 1
        if kept <= keep:
            continue
        try:
            item["path"].unlink()
            removed.append(item["name"])
        except OSError:
            pass
    return removed


def _backup_resolve(name: str) -> Path:
    """Chemin d’une copie du serveur à partir de son nom (motif strictement contrôlé)."""
    text = str(name or "").strip()
    if not BACKUP_NAME_RE.match(text):
        raise ValueError("Sauvegarde introuvable.")
    directory = _backup_dir_path().resolve()
    target = (directory / text).resolve()
    if target.parent != directory or not target.is_file():
        raise ValueError("Sauvegarde introuvable.")
    return target


def _backup_record(db: sqlite3.Connection, *, kind: str, info: dict | None = None, error: str = "") -> None:
    """Note le résultat d’une sauvegarde (succès ou échec) : alimente le bandeau et l’alerte."""
    state = _backup_state(db)
    now_iso = datetime.now().isoformat(timespec="seconds")
    if error:
        state["last_error"] = str(error)[:300]
        state["last_error_at"] = now_iso
    elif info:
        state["last_at"] = info["created_at"]
        state["last_kind"] = kind
        state["last_file"] = info["name"]
        state["last_error"] = ""
        state["last_error_at"] = ""
        if kind == "auto":
            state["last_auto_at"] = info["created_at"]
    _set_setting(db, "backup_state", state)


def _backup_sync_state(db: sqlite3.Connection) -> None:
    """Recale l’état sur la copie la plus récente encore présente (après une suppression)."""
    state = _backup_state(db)
    files = _backup_files()
    if files:
        newest = files[0]
        state["last_at"] = newest["created_at"]
        state["last_kind"] = newest["kind"]
        state["last_file"] = newest["name"]
        if newest["kind"] == "auto":
            state["last_auto_at"] = newest["created_at"]
    else:
        state["last_at"] = ""
        state["last_kind"] = ""
        state["last_file"] = ""
        state["last_auto_at"] = ""
    _set_setting(db, "backup_state", state)


def _backup_auto_due(settings: dict, state: dict, now: datetime | None = None) -> bool:
    """Vrai si la sauvegarde automatique est activée et que sa fréquence est écoulée."""
    if not settings.get("auto"):
        return False
    moment = now or datetime.now()
    last = state.get("last_at") or state.get("last_auto_at") or ""
    if not last:
        return True
    try:
        previous = datetime.fromisoformat(last)
    except ValueError:
        return True
    delay = timedelta(days=BACKUP_FREQUENCIES[settings["frequency"]]["days"])
    return (moment - previous) >= delay


def _backup_run_if_due(force: bool = False) -> dict | None:
    """Crée la sauvegarde automatique si elle est due ; n’interrompt jamais la requête."""
    if _demo_mode():
        return None
    try:
        with connect_db() as db:
            settings = _backup_settings(db)
            state = _backup_state(db)
            if not force and not _backup_auto_due(settings, state):
                return None
    except Exception:
        return None
    try:
        info = _backup_create("auto")
        _backup_prune(settings["keep"])
    except Exception as exc:
        try:
            with connect_db() as db:
                _backup_record(db, kind="auto", error=str(exc) or exc.__class__.__name__)
        except Exception:
            pass
        return None
    try:
        with connect_db() as db:
            _backup_record(db, kind="auto", info=info)
    except Exception:
        pass
    return info


def _backup_auto_tick(force: bool = False) -> None:
    """Contrôle périodique de la sauvegarde automatique (au plus une fois toutes les 5 minutes)."""
    global _BACKUP_TICK_AT
    if _demo_mode():
        return
    now = time.monotonic()
    if not force and now - _BACKUP_TICK_AT < BACKUP_TICK_SECONDS:
        return
    _BACKUP_TICK_AT = now
    try:
        if _multi_mode():
            # Chaque espace a son propre réglage et son propre dossier : on fait
            # le tour de tous les espaces actifs, pas seulement celui de la requête.
            for societe in tenancy.societes_lister():
                if societe.get("statut") != tenancy.STATUT_ESPACE_ACTIF:
                    continue
                with _tenant_context(societe["cle"]):
                    _backup_run_if_due()
        else:
            _backup_run_if_due()
    except Exception:
        pass


def _backup_restore(source: Path, label: str = "") -> dict:
    """Remplace la base par une sauvegarde, après contrôle et copie de sécurité."""
    counts = _backup_validate_source(source)
    safety = _backup_create("avant-restauration")
    target_db = _active_db_path()
    temp_target = Path(str(target_db) + ".restore.tmp")
    try:
        with open(source, "rb") as reader, open(temp_target, "wb") as writer:
            while True:
                chunk = reader.read(1024 * 1024)
                if not chunk:
                    break
                writer.write(chunk)
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(target_db) + suffix)
            if sidecar.exists():
                try:
                    sidecar.unlink()
                except OSError:
                    pass
        os.replace(temp_target, target_db)
    except Exception:
        if temp_target.exists():
            try:
                temp_target.unlink()
            except OSError:
                pass
        raise
    # Un fichier restauré peut venir d’une version antérieure : on applique les migrations.
    init_db()
    now_iso = datetime.now().isoformat(timespec="seconds")
    with connect_db() as db:
        state = _backup_state(db)
        state["restored_at"] = now_iso
        state["restored_from"] = (label or source.name)[:160]
        state["last_error"] = ""
        state["last_error_at"] = ""
        _set_setting(db, "backup_state", state)
    return {"counts": counts, "safety_backup": safety, "restored_at": now_iso}


def _backup_payload(db: sqlite3.Connection) -> dict:
    """Tout ce qu’affiche la section « Sauvegarde » des Paramètres."""
    settings = _backup_settings(db)
    state = _backup_state(db)
    demo = _demo_mode()
    files = [] if demo else _backup_files()
    public = [{key: value for key, value in item.items() if key != "path"} for item in files]
    try:
        database_size = _active_db_path().stat().st_size if _active_db_path().exists() else 0
    except OSError:
        database_size = 0
    total_size = sum(item["size"] for item in public)
    return {
        "enabled": not demo,
        "demo": demo,
        "dir": "" if demo else str(_backup_dir_path()),
        "database_size": int(database_size),
        "database_size_label": _bytes_fr(database_size),
        "total_size": total_size,
        "total_size_label": _bytes_fr(total_size),
        "settings": settings,
        "frequencies": [{"key": key, "label": value["label"], "days": value["days"]}
                        for key, value in BACKUP_FREQUENCIES.items()],
        "keep_min": BACKUP_KEEP_MIN,
        "keep_max": BACKUP_KEEP_MAX,
        "auto_due": False if demo else _backup_auto_due(settings, state),
        "state": {
            **state,
            "last_at_label": _backup_stamp_label(state.get("last_at", "")),
            "last_error_at_label": _backup_stamp_label(state.get("last_error_at", "")),
            "restored_at_label": _backup_stamp_label(state.get("restored_at", "")),
        },
        "backups": public,
        "count": len(public),
    }


@app.get("/api/backup")
def backup_status():
    """État de la sauvegarde : réglages, copies présentes sur le serveur, dernier résultat."""
    with connect_db() as db:
        return jsonify(_backup_payload(db))


@app.post("/api/backup")
def backup_create_now():
    """Crée tout de suite une copie de la base dans le dossier de sauvegarde du serveur."""
    if _demo_mode():
        return jsonify(error=DEMO_READONLY_MESSAGE, demo_readonly=True), 403
    try:
        info = _backup_create("manual")
    except Exception as exc:
        message = str(exc) or "le dossier de sauvegarde est inaccessible"
        try:
            with connect_db() as db:
                _backup_record(db, kind="manual", error=message)
        except Exception:
            pass
        return jsonify(error=f"La sauvegarde a échoué : {message}"), 500
    with connect_db() as db:
        settings = _backup_settings(db)
        _backup_record(db, kind="manual", info=info)
        try:
            _backup_prune(settings["keep"])
        except OSError:
            pass
        payload = _backup_payload(db)
    payload["created"] = info
    return jsonify(payload), 201


@app.get("/api/backup/download")
def backup_download():
    """Télécharge sur le poste de travail une copie cohérente de la base (fichier .sqlite3)."""
    if _demo_mode():
        return jsonify(error="La sauvegarde n’est pas disponible en mode démo.", demo_readonly=True), 403
    try:
        content = _sqlite_snapshot_bytes()
    except Exception as exc:
        return jsonify(error=f"La copie de la base a échoué : {exc}"), 500
    name = f"gestimenage-{datetime.now().strftime('%Y%m%d-%H%M%S')}.sqlite3"
    return send_file(io.BytesIO(content), mimetype="application/vnd.sqlite3",
                     as_attachment=True, download_name=name)


@app.get("/api/backup/<name>/download")
def backup_download_named(name: str):
    """Télécharge une copie déjà présente dans le dossier de sauvegarde du serveur."""
    if _demo_mode():
        return jsonify(error="La sauvegarde n’est pas disponible en mode démo.", demo_readonly=True), 403
    try:
        path = _backup_resolve(name)
    except ValueError as exc:
        return jsonify(error=str(exc)), 404
    return send_file(path, mimetype="application/vnd.sqlite3", as_attachment=True, download_name=path.name)


@app.delete("/api/backup/<name>")
def backup_delete(name: str):
    """Retire une copie du dossier de sauvegarde (la base courante n’est pas modifiée)."""
    try:
        path = _backup_resolve(name)
    except ValueError as exc:
        return jsonify(error=str(exc)), 404
    try:
        path.unlink()
    except OSError as exc:
        return jsonify(error=f"Impossible de supprimer cette copie : {exc}"), 500
    with connect_db() as db:
        _backup_sync_state(db)
        payload = _backup_payload(db)
    payload["deleted"] = path.name
    return jsonify(payload)


@app.post("/api/backup/restore")
def backup_restore():
    """Restaure la base depuis un fichier envoyé du poste ou une copie présente sur le serveur."""
    if _demo_mode():
        return jsonify(error=DEMO_READONLY_MESSAGE, demo_readonly=True), 403
    upload = request.files.get("file")
    temp_path = None
    try:
        if upload is not None and upload.filename:
            directory = _backup_dir_path()
            directory.mkdir(parents=True, exist_ok=True)
            temp_path = directory / "restauration-entrante.tmp"
            upload.save(temp_path)
            label = clean_text(upload.filename, 160)
            source = temp_path
        else:
            data = request.get_json(silent=True) or {}
            label = clean_text(data.get("name"), 160)
            source = _backup_resolve(label)
        result = _backup_restore(source, label=label)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except Exception as exc:
        return jsonify(error=f"La restauration a échoué : {exc}"), 500
    finally:
        if temp_path is not None and temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass
    with connect_db() as db:
        payload = _backup_payload(db)
    payload.update({
        "restored": True, "source": label, "counts": result["counts"],
        "restored_at": result["restored_at"], "safety_backup": result["safety_backup"],
    })
    return jsonify(payload)


def _smtp_send_email(config: dict, recipient: str, subject: str, body: str) -> str:
    """Envoie un e-mail via SMTP. Le chiffrement se déduit du PORT, et de rien d’autre."""
    server = clean_text(config.get("smtp_server"), 160)
    if not server:
        raise ValueError("Renseignez le serveur SMTP (ex. smtp.gmail.com).")
    try:
        port = int(config.get("smtp_port") or 587)
    except (TypeError, ValueError):
        port = 587
    username = clean_text(config.get("username"), 160)
    password = config.get("password") or ""
    sender_name = clean_text(config.get("sender_name"), 120) or username or "GestiMénage"
    sender_email = username if "@" in username else ""
    if not sender_email:
        raise ValueError("Renseignez l’adresse e-mail d’expédition (champ Adresse email / Username).")
    target = clean_text(recipient, 160)
    if not target or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", target):
        raise ValueError("L’adresse e-mail du destinataire n’est pas valide.")
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr((sender_name, sender_email))
    message["To"] = target
    message.set_content(body)
    context = ssl.create_default_context()
    if port == 465:
        connection = smtplib.SMTP_SSL(server, port, timeout=10, context=context)
    else:
        connection = smtplib.SMTP(server, port, timeout=10)
    try:
        if port == 587:
            connection.starttls(context=context)
        if username and password:
            connection.login(username, password)
        connection.send_message(message)
    finally:
        try:
            connection.quit()
        except Exception:
            pass
    return target


def _smtp_send_test(config: dict, recipient: str = "") -> str:
    """Envoie un e-mail de test à l’adresse indiquée, sinon à l’adresse d’expédition."""
    username = clean_text(config.get("username"), 160)
    sender_email = username if "@" in username else ""
    target = clean_text(recipient, 160) or sender_email
    if not sender_email and clean_text(config.get("smtp_server"), 160):
        raise ValueError("Renseignez l’adresse e-mail d’expédition (champ Adresse email / Username).")
    return _smtp_send_email(
        config,
        target,
        "Test de configuration e-mail · GestiMénage",
        "Cet e-mail confirme que la configuration SMTP de GestiMénage fonctionne.",
    )


@app.post("/api/settings/email/test")
def test_settings_email():
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        email_config = _get_setting(db, "email", {}) or {}
    if not isinstance(email_config, dict):
        email_config = {}
    try:
        recipient = _smtp_send_test(email_config, clean_text(data.get("recipient"), 160))
    except ValueError as exc:
        return jsonify(success=False, error=str(exc)), 400
    except smtplib.SMTPAuthenticationError as exc:
        return jsonify(
            success=False,
            error="Échec d’authentification SMTP.",
            conseil="Vérifiez l’adresse et le mot de passe. Pour Gmail, activez la validation en deux étapes "
                    "puis créez un mot de passe d’application.",
        ), 400
    except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
        return jsonify(
            success=False,
            error=f"Connexion SMTP impossible : {exc}",
            conseil="Vérifiez le serveur SMTP, le port (587 = STARTTLS, 465 = SSL direct) et votre connexion réseau.",
        ), 400
    return jsonify(success=True, message=f"E-mail de test envoyé à {recipient}.")


# ---- Gestion des emprunts : crédits du foyer et des membres, historique des versements ----

def _loan_num(value: object) -> float:
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _loan_parse_date(value: object, message: str, *, required: bool = False) -> str:
    text = clean_text(value, 10)
    if not text:
        if required:
            raise ValueError(message)
        return ""
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise ValueError(message)
    return text


def _loan_optional_id(value: object, message: str) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(message)


def _loan_monthly_rate(loan: dict) -> float:
    try:
        rate = float(loan.get("interest_rate") or 0)
    except (TypeError, ValueError):
        rate = 0.0
    return max(0.0, rate) / 100.0 / 12.0


def _loan_add_months(base: date, months: int) -> date:
    total = base.year * 12 + (base.month - 1) + int(months)
    year, month = total // 12, total % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(base.day, last_day))


def _loan_annuity_monthly(principal: float, annual_rate: float, months: int) -> float:
    """Mensualité constante d’un emprunt amortissable (formule d’annuité)."""
    principal = _loan_num(principal)
    months = int(months or 0)
    if principal <= 0 or months <= 0:
        return 0.0
    rate = max(0.0, float(annual_rate or 0)) / 100.0 / 12.0
    if rate <= 0:
        return round(principal / months, 2)
    return round(principal * rate / (1.0 - (1.0 + rate) ** (-months)), 2)


def _loan_vat(amount: float, vat_rate: float) -> float:
    """TVA d’un montant hors taxe (information : l’amortissement reste calculé hors TVA)."""
    return round(max(0.0, _loan_num(amount)) * max(0.0, _loan_num(vat_rate)) / 100.0, 2)


def _loan_renting_payment(principal: float, annual_rate: float, months: int, residual: float,
                          first_rent: float = 0.0) -> float:
    """Loyer constant d’un renting financier.

    Le capital amorti par les loyers est le montant à financer diminué de la valeur de rachat
    (actualisée), qui reste due en fin de contrat si l’acheteur lève l’option d’achat.

    Le **premier loyer** (`first_rent > 0`, montant hors TVA) est **hors capital** : c’est un apport
    versé avant les loyers, qui n’amortit rien. Il occupe la première échéance du contrat ; les
    loyers mensuels couvrent donc la totalité du capital sur les `months - 1` échéances restantes.
    Sans premier loyer distinct, il y a `months` loyers et le premier loyer est le loyer mensuel.
    """
    principal = _loan_num(principal)
    residual = max(0.0, _loan_num(residual))
    first_rent = max(0.0, _loan_num(first_rent))
    months = int(months or 0)
    if principal <= 0 or months <= 0:
        return 0.0
    amortized = principal - residual
    if amortized <= 0:
        return 0.0
    # Un premier loyer hors capital occupe le premier mois : il reste months - 1 loyers à calculer.
    count = months - 1 if (first_rent > 0 and months > 1) else months
    if count <= 0:
        return 0.0
    rate = max(0.0, float(annual_rate or 0)) / 100.0 / 12.0
    if rate <= 0:
        return round(amortized / count, 2)
    discount = (1.0 + rate) ** (-count)
    return round((principal - residual * discount) * rate / (1.0 - discount), 2)


def _loan_implied_rate(principal: float, monthly: float, months: int, residual: float = 0.0):
    """Taux annuel implicite d’un financement — formule TAUX d’Excel.

    `=TAUX(n; loyer; capital; −option d’achat) × 12` : on cherche le taux mensuel `r` tel que

        capital = loyer × (1 − (1 + r)^−n) / r + rachat × (1 + r)^−n

    puis on renvoie le taux annuel en pourcentage. La valeur présente décroît strictement avec `r` :
    une dichotomie suffit. Renvoie `None` si le loyer ne couvre même pas le capital au taux 0 %
    (le financement est alors impossible avec ce loyer).
    """
    principal = _loan_num(principal)
    monthly = _loan_num(monthly)
    months = int(months or 0)
    residual = max(0.0, _loan_num(residual))
    if principal <= 0 or monthly <= 0 or months <= 0:
        return None

    def present_value(rate: float) -> float:
        if rate <= 0:
            return monthly * months + residual
        factor = (1.0 + rate) ** (-months)
        return monthly * (1.0 - factor) / rate + residual * factor

    at_zero = present_value(0.0)
    if at_zero < principal - 0.005:
        return None
    if at_zero <= principal + 0.005:
        return 0.0
    low, high = 0.0, 1.0
    while present_value(high) > principal and high < 1e6:
        high *= 2.0
    for _ in range(200):
        mid = (low + high) / 2.0
        if present_value(mid) > principal:
            low = mid
        else:
            high = mid
        if high - low < 1e-12:
            break
    annual = (low + high) / 2.0 * 12.0 * 100.0
    # Un écart de quelques centimes sur un loyer donne un taux quasi nul : on le considère nul.
    return 0.0 if annual < 0.001 else round(annual, 4)


def _loan_schedule(loan: dict) -> list[dict]:
    """Échéancier prévisionnel : mois par mois, part d’intérêts, part de capital, capital restant dû.

    Pour un renting financier, la dernière échéance ramène le capital restant à la valeur de rachat
    (option d’achat) au lieu de zéro : les loyers amortissent le montant à financer hors valeur de rachat.
    Le **premier loyer** (hors TVA) est **hors capital** : apport payé avant les loyers, il n’amortit
    rien (intérêts et capital à zéro, capital restant inchangé) et le capital est couvert par les
    loyers mensuels des échéances suivantes. La TVA est indiquée à titre informatif (loyers TVAC) :
    elle n’entre pas dans l’amortissement.
    """
    principal = _loan_num(loan.get("principal"))
    monthly = _loan_num(loan.get("monthly_payment"))
    rate = _loan_monthly_rate(loan)
    months = max(0, int(loan.get("duration_months") or 0))
    is_renting = (loan.get("financing_type") or "credit") == "renting"
    residual = max(0.0, _loan_num(loan.get("residual_value"))) if is_renting else 0.0
    residual = min(residual, principal)
    first_rent = max(0.0, _loan_num(loan.get("first_rent"))) if is_renting else 0.0
    vat_rate = max(0.0, _loan_num(loan.get("vat_rate"))) if is_renting else 0.0
    try:
        first = date.fromisoformat(str(loan.get("first_payment_date") or loan.get("start_date") or ""))
    except ValueError:
        first = None
    if first is None or principal <= 0 or months <= 0:
        return []
    balance = principal
    rows: list[dict] = []
    if first_rent > 0:
        # Premier loyer : apport hors capital — ni intérêts ni capital remboursé, solde inchangé.
        vat = _loan_vat(first_rent, vat_rate)
        rows.append({
            "index": 1,
            "due_date": first.isoformat(),
            "label": "1er loyer",
            "payment": round(first_rent, 2),
            "vat": vat,
            "payment_ttc": round(first_rent + vat, 2),
            "interest": 0.0,
            "capital": 0.0,
            "remaining": round(balance, 2),
        })
    if monthly <= 0:
        return rows
    rent_count = months - 1 if first_rent > 0 else months
    offset = 1 if first_rent > 0 else 0
    for step in range(rent_count):
        if balance <= residual + 0.005:
            break
        interest = round(balance * rate, 2)
        if step == rent_count - 1:
            # Dernière échéance : elle ramène le capital restant à la valeur de rachat (renting)
            # ou à zéro (prêt classique), avec ajustement au centime.
            capital = round(balance - residual, 2)
        else:
            capital = round(min(balance - residual, max(0.0, monthly - interest)), 2)
        if capital <= 0 and interest >= monthly:
            # Le loyer (ou mensualité) ne couvre pas les intérêts : le capital ne s’amortit pas.
            break
        payment = round(interest + capital, 2)
        balance = round(max(residual, balance - capital), 2)
        vat = _loan_vat(payment, vat_rate)
        rows.append({
            "index": offset + step + 1,
            "due_date": _loan_add_months(first, offset + step).isoformat(),
            "label": "Loyer" if is_renting else "Mensualité",
            "payment": payment,
            "vat": vat,
            "payment_ttc": round(payment + vat, 2),
            "interest": interest,
            "capital": capital,
            "remaining": balance,
        })
    return rows


def _loan_remaining_months(balance: float, monthly: float, rate: float, maximum: int) -> int:
    """Nombre de mensualités encore nécessaires pour solder le capital restant dû."""
    if balance <= 0.005:
        return 0
    if monthly <= 0:
        return maximum
    remaining = balance
    count = 0
    # La dernière mensualité peut être ajustée de quelques centimes : on tolère 1 % de la mensualité.
    tolerance = max(0.005, round(monthly * 0.01, 2))
    limit = max(maximum, 1) + 12
    while remaining > tolerance and count < limit:
        interest = round(remaining * rate, 2)
        capital = min(remaining, max(0.0, monthly - interest))
        if capital <= 0:
            return maximum
        remaining = round(max(0.0, remaining - capital), 2)
        count += 1
    return count


def _loan_payment_rows(db: sqlite3.Connection, loan_id: int) -> list[dict]:
    rows = [dict(row) for row in db.execute(
        "SELECT * FROM loan_payments WHERE loan_id=? ORDER BY date, id", (loan_id,)
    ).fetchall()]
    for item in rows:
        for key in ("amount", "capital_part", "interest_part", "insurance_part", "fees_part", "rent_part"):
            item[key] = _loan_num(item.get(key))
    return rows


def _loan_summary(db: sqlite3.Connection, row) -> dict:
    """Synthèse d’un emprunt : capital restant, parts payées, mensualités restantes, versements."""
    loan = dict(row)
    principal = _loan_num(loan.get("principal"))
    monthly = _loan_num(loan.get("monthly_payment"))
    insurance = _loan_num(loan.get("insurance_monthly"))
    file_fees = _loan_num(loan.get("file_fees"))
    rate = _loan_monthly_rate(loan)
    duration = max(0, int(loan.get("duration_months") or 0))
    financing_type = loan.get("financing_type") or "credit"
    is_renting = financing_type == "renting"
    residual_value = max(0.0, _loan_num(loan.get("residual_value"))) if is_renting else 0.0
    residual_value = min(residual_value, principal)
    # Renting : premier loyer (hors TVA) et taux de TVA pour l’information TVAC des loyers.
    first_rent = max(0.0, _loan_num(loan.get("first_rent"))) if is_renting else 0.0
    vat_rate = max(0.0, _loan_num(loan.get("vat_rate"))) if is_renting else 0.0
    loan["first_rent"] = first_rent
    loan["vat_rate"] = vat_rate
    first_payment_amount = first_rent if (is_renting and first_rent > 0) else monthly
    payments = _loan_payment_rows(db, loan["id"])
    running = principal
    for item in payments:
        running = round(max(0.0, running - item["capital_part"]), 2)
        item["balance_after"] = running
    paid_capital = round(sum(item["capital_part"] for item in payments), 2)
    paid_interest = round(sum(item["interest_part"] for item in payments), 2)
    paid_insurance = round(sum(item["insurance_part"] for item in payments), 2)
    paid_fees = round(sum(item["fees_part"] for item in payments), 2)
    # Part « premier loyer » des versements de renting : apport hors capital (n’amortit rien).
    paid_rent = round(sum(_loan_num(item.get("rent_part")) for item in payments), 2)
    paid_total = round(sum(item["amount"] for item in payments), 2)
    remaining = round(max(0.0, principal - paid_capital), 2)
    # Renting financier : les loyers amortissent le capital hors valeur de rachat (option d’achat).
    amortized_capital = round(max(0.0, principal - residual_value), 2)
    progress_base = amortized_capital if is_renting and amortized_capital > 0 else principal
    progress = round(min(100.0, (paid_capital / progress_base * 100.0) if progress_base > 0 else 0.0), 1)
    # Taux annuel implicite du renting (formule TAUX d’Excel) : le loyer est la donnée du contrat,
    # le taux en découle et répartit chaque échéance entre intérêts décroissants et capital croissant.
    rent_count = duration - 1 if (is_renting and first_rent > 0 and duration > 1) else duration
    implied_rate = 0.0
    if is_renting and monthly > 0 and rent_count > 0:
        implied_rate = _loan_implied_rate(principal, monthly, rent_count, residual_value) or 0.0
    schedule = _loan_schedule(loan)
    planned_interest = round(sum(item["interest"] for item in schedule), 2)
    planned_payments = round(sum(item["payment"] for item in schedule), 2)
    planned_vat = round(sum(item["vat"] for item in schedule), 2)
    residual_vat = _loan_vat(residual_value, vat_rate)
    total_vat = round(planned_vat + residual_vat, 2)
    total_cost = round(planned_payments + residual_value + insurance * duration + file_fees, 2)
    total_cost_ttc = round(total_cost + total_vat, 2)
    settled = remaining <= 0.005
    if is_renting:
        # Loyers restants : échéances de l’échéancier dont le capital n’est pas encore couvert
        # (la valeur de rachat n’est jamais amortie par les loyers ; le premier loyer, hors capital,
        # n’est pas compté parmi les loyers mensuels restants).
        tolerance = max(0.005, round(monthly * 0.01, 2)) if monthly > 0 else 0.005
        covered = 0
        cumulative = 0.0
        rent_rows = [item for item in schedule if item["label"] != "1er loyer"]
        for item in rent_rows:
            next_cumulative = round(cumulative + item["capital"], 2)
            if next_cumulative <= paid_capital + tolerance:
                covered += 1
                cumulative = next_cumulative
            else:
                break
        remaining_months = max(0, len(rent_rows) - covered)
    else:
        remaining_months = _loan_remaining_months(remaining, monthly, rate, duration)
    first = None
    try:
        first = date.fromisoformat(str(loan.get("first_payment_date") or loan.get("start_date") or ""))
    except ValueError:
        first = None
    planned_end = _loan_add_months(first, duration - 1).isoformat() if first is not None and duration > 0 else ""
    buyout_date = _loan_add_months(first, duration).isoformat() if is_renting and first is not None and duration > 0 else ""
    rents_finished = bool(is_renting and not settled and remaining_months == 0)
    # Prochaine échéance : le premier loyer (s’il est distinct) tant qu’aucun versement n’existe.
    next_is_first_rent = bool(is_renting and first_rent > 0 and not payments and not settled)
    next_payment = first_payment_amount if next_is_first_rent else monthly
    next_due = ""
    if first is not None and not settled and monthly > 0 and not rents_finished:
        next_due = _loan_add_months(first, len(payments)).isoformat()
    if settled:
        expected_interest = 0.0
        expected_capital = 0.0
    elif rents_finished:
        # Tous les loyers sont réglés : il reste l’option d’achat (valeur de rachat), sans intérêts.
        expected_interest = 0.0
        expected_capital = remaining
    elif next_is_first_rent:
        # Premier loyer de renting : apport hors capital — ni intérêts, ni capital remboursé.
        expected_interest = 0.0
        expected_capital = 0.0
    else:
        expected_interest = round(remaining * rate, 2)
        cap_limit = max(0.0, remaining - residual_value) if is_renting else remaining
        expected_capital = round(max(0.0, min(cap_limit, next_payment - expected_interest)), 2)
    first_payment_vat = _loan_vat(first_payment_amount, vat_rate)
    monthly_vat = _loan_vat(monthly, vat_rate)
    member_name = ""
    if loan.get("member_id") is not None:
        member_row = db.execute("SELECT name FROM members WHERE id=?", (loan["member_id"],)).fetchone()
        member_name = member_row["name"] if member_row else ""
    property_name = ""
    if loan.get("property_id") is not None:
        property_row = db.execute("SELECT name FROM properties WHERE id=?", (loan["property_id"],)).fetchone()
        property_name = property_row["name"] if property_row else ""
    loan.update({
        "loan_type": loan.get("loan_type") or "Autre",
        "financing_type": financing_type,
        "principal": principal,
        "residual_value": residual_value,
        "residual_vat": residual_vat,
        "residual_ttc": round(residual_value + residual_vat, 2),
        "first_rent": first_rent,
        "first_payment": round(first_payment_amount, 2),
        "first_payment_vat": first_payment_vat,
        "first_payment_ttc": round(first_payment_amount + first_payment_vat, 2),
        "vat_rate": vat_rate,
        "monthly_vat": monthly_vat,
        "monthly_ttc": round(monthly + monthly_vat, 2),
        "amortized_capital": amortized_capital,
        "monthly_payment": monthly,
        "insurance_monthly": insurance,
        "file_fees": file_fees,
        "interest_rate": round(float(loan.get("interest_rate") or 0), 4),
        "implied_rate": implied_rate,
        "duration_months": duration,
        "payment_day": int(loan.get("payment_day") or 1),
        "member_id": loan.get("member_id"),
        "member_name": member_name,
        "borrower_label": member_name or "Commun (foyer)",
        "property_id": loan.get("property_id"),
        "property_name": property_name,
        "monthly_total": round(monthly + insurance, 2),
        "payments": payments,
        "payments_count": len(payments),
        "paid_capital": paid_capital,
        "paid_interest": paid_interest,
        "paid_insurance": paid_insurance,
        "paid_fees": paid_fees,
        "paid_rent": paid_rent,
        "paid_total": paid_total,
        "remaining": remaining,
        "progress": progress,
        "planned_interest": planned_interest,
        "planned_payments": planned_payments,
        "planned_vat": planned_vat,
        "total_vat": total_vat,
        "total_cost": total_cost,
        "total_cost_ttc": total_cost_ttc,
        "planned_end_date": planned_end,
        "buyout_date": buyout_date,
        "rents_finished": rents_finished,
        "remaining_months": remaining_months,
        "next_due_date": next_due,
        "next_is_first_rent": next_is_first_rent,
        "next_payment": round(next_payment, 2),
        "expected_interest": expected_interest,
        "expected_capital": expected_capital,
        "settled": settled,
        "status": "settled" if settled else "active",
    })
    return loan


def _loan_payload(db: sqlite3.Connection, data: dict) -> dict:
    label = clean_text(data.get("label"), 160)
    if not label:
        raise ValueError("Indiquez le libellé de l’emprunt (ex. Crédit voiture).")
    loan_type = clean_text(data.get("loan_type"), 40) or "Autre"
    if loan_type not in LOAN_TYPES:
        raise ValueError("Choisissez un type d’emprunt valide.")
    financing_type = clean_text(data.get("financing_type"), 20) or "credit"
    if financing_type not in LOAN_FINANCINGS:
        raise ValueError("Choisissez une formule de financement valide (prêt classique ou renting financier).")
    is_renting = financing_type == "renting"
    if is_renting and loan_type not in LOAN_RENTING_TYPES:
        raise ValueError("Le renting financier est réservé aux véhicules : choisissez « Voiture » ou « Véhicule / Moto ».")
    lender = clean_text(data.get("lender"), 160)
    if not lender:
        raise ValueError("Indiquez la banque ou l’organisme prêteur.")
    loan_number = clean_text(data.get("loan_number"), 80)
    purpose = clean_text(data.get("purpose"), 240)
    notes = clean_text(data.get("notes"), 1000)
    member_id = _loan_optional_id(data.get("member_id"), "Le membre emprunteur sélectionné n’est pas valide.")
    if member_id is not None and not db.execute("SELECT 1 FROM members WHERE id=?", (member_id,)).fetchone():
        raise ValueError("Le membre emprunteur sélectionné est introuvable.")
    property_id = _loan_optional_id(data.get("property_id"), "Le bien financé sélectionné n’est pas valide.")
    if property_id is not None and not db.execute(
        "SELECT 1 FROM properties WHERE id=? AND active=1", (property_id,)
    ).fetchone():
        raise ValueError("Le bien financé sélectionné est introuvable.")
    try:
        principal = round(float(data.get("principal")), 2)
    except (TypeError, ValueError):
        raise ValueError("Indiquez le montant à financer (montant positif)." if is_renting else "Indiquez le capital emprunté (montant positif).")
    if not (0 < principal <= 100_000_000):
        raise ValueError("Le montant à financer doit être un montant positif (maximum 100 000 000 €)." if is_renting
                         else "Le capital emprunté doit être un montant positif (maximum 100 000 000 €).")
    try:
        interest_rate = round(float(data.get("interest_rate") or 0), 3)
    except (TypeError, ValueError):
        raise ValueError("Le taux d’intérêt annuel n’est pas valide.")
    if not (0 <= interest_rate <= 100):
        raise ValueError("Le taux d’intérêt annuel doit être compris entre 0 et 100 %.")
    max_months = LOAN_RENTING_MAX_MONTHS if is_renting else 600
    try:
        duration_months = int(data.get("duration_months"))
    except (TypeError, ValueError):
        raise ValueError("Indiquez la durée du renting en mois (1 à 60)." if is_renting
                         else "Indiquez la durée de l’emprunt en mois (1 à 600).")
    if not (1 <= duration_months <= max_months):
        raise ValueError("La durée du renting financier doit être comprise entre 1 et 60 mois." if is_renting
                         else "La durée de l’emprunt doit être comprise entre 1 et 600 mois.")
    residual_value = 0.0
    first_rent = 0.0
    vat_rate = 0.0
    if is_renting:
        try:
            residual_value = round(float(data.get("residual_value")), 2)
        except (TypeError, ValueError):
            raise ValueError("Indiquez la valeur de rachat du véhicule en fin de renting.")
        if not (0 < residual_value < principal):
            raise ValueError("La valeur de rachat doit être un montant positif inférieur au montant à financer.")
        # Premier loyer (hors TVA) : facultatif. 0 ou vide = premier loyer identique au loyer mensuel.
        try:
            first_rent = round(float(data.get("first_rent") or 0), 2)
        except (TypeError, ValueError):
            raise ValueError("Le premier loyer (hors TVA) n’est pas valide.")
        if not (0 <= first_rent <= 10_000_000):
            raise ValueError("Le premier loyer (hors TVA) doit être un montant positif ou nul (maximum 10 000 000 €).")
        # Le premier loyer hors capital occupe le premier mois : il faut au moins un loyer mensuel après.
        if first_rent > 0 and duration_months < 2:
            raise ValueError(
                "Un renting avec un premier loyer doit durer au moins 2 mois : le premier loyer occupe le premier mois."
            )
        # Taux de TVA : sert uniquement à afficher les loyers TVAC (pour information).
        try:
            vat_rate = round(float(data.get("vat_rate") or 0), 2)
        except (TypeError, ValueError):
            raise ValueError("Le taux de TVA n’est pas valide.")
        if not (0 <= vat_rate <= 30):
            raise ValueError("Le taux de TVA doit être compris entre 0 et 30 %.")
    start_date = _loan_parse_date(data.get("start_date"), "La date de signature de l’emprunt n’est pas valide.", required=True)
    first_payment_date = _loan_parse_date(data.get("first_payment_date"), "La date de la première mensualité n’est pas valide.")
    if not first_payment_date:
        first_payment_date = _loan_add_months(date.fromisoformat(start_date), 1).isoformat()
    raw_day = data.get("payment_day")
    if raw_day in (None, ""):
        payment_day = date.fromisoformat(first_payment_date).day
    else:
        try:
            payment_day = int(raw_day)
        except (TypeError, ValueError):
            raise ValueError("Le jour de l’échéance doit être compris entre 1 et 31.")
    if not (1 <= payment_day <= 31):
        raise ValueError("Le jour de l’échéance doit être compris entre 1 et 31.")
    raw_monthly = data.get("monthly_payment")
    if raw_monthly in (None, ""):
        if is_renting:
            monthly = _loan_renting_payment(principal, interest_rate, duration_months, residual_value, first_rent)
        else:
            monthly = _loan_annuity_monthly(principal, interest_rate, duration_months)
        if monthly <= 0:
            raise ValueError("Indiquez le loyer mensuel (hors assurance)." if is_renting
                             else "Indiquez la mensualité (hors assurance).")
    else:
        try:
            monthly = round(float(raw_monthly), 2)
        except (TypeError, ValueError):
            raise ValueError("Le loyer mensuel (hors assurance) n’est pas valide." if is_renting
                             else "La mensualité (hors assurance) n’est pas valide.")
    if not (0 < monthly <= 10_000_000):
        raise ValueError("Le loyer doit être un montant positif (maximum 10 000 000 €)." if is_renting
                         else "La mensualité doit être un montant positif (maximum 10 000 000 €).")
    if is_renting:
        # Renting : le loyer est la donnée du contrat ; le taux annuel en est déduit par la formule
        # TAUX d’Excel (=TAUX(nb de loyers; loyer; montant à financer; −valeur de rachat) × 12) et
        # sert à répartir chaque échéance entre intérêts (décroissants) et capital (croissants).
        rent_count = duration_months - 1 if (first_rent > 0 and duration_months > 1) else duration_months
        implied = _loan_implied_rate(principal, monthly, rent_count, residual_value)
        if implied is None:
            minimum = round(max(0.0, principal - residual_value) / rent_count, 2) if rent_count > 0 else 0.0
            raise ValueError(
                f"Le loyer ({_money_fr(monthly)}) ne couvre pas le montant à financer : au taux 0 %, "
                f"il faut au moins {_money_fr(minimum)} par loyer sur {rent_count} loyer{'s' if rent_count > 1 else ''} "
                f"(hors valeur de rachat)."
            )
        if implied > 100:
            raise ValueError(
                f"Le loyer ({_money_fr(monthly)}) correspond à un taux annuel supérieur à 100 % : "
                f"vérifiez le montant à financer, la durée, la valeur de rachat et le loyer."
            )
        interest_rate = round(implied, 4)
    first_interest = round(principal * (interest_rate / 100.0 / 12.0), 2)
    # Le premier loyer d’un renting est hors capital : il n’amortit rien et n’a pas à couvrir les
    # intérêts. Ce sont les loyers mensuels qui amortissent le capital : le loyer doit donc couvrir
    # les intérêts du premier mois calculés sur le capital entier.
    if monthly <= first_interest:
        if is_renting:
            raise ValueError(
                f"Le loyer ({_money_fr(monthly)}) ne couvre pas les intérêts du premier mois ({_money_fr(first_interest)}) : augmentez le loyer ou la durée."
            )
        raise ValueError(
            f"La mensualité ({_money_fr(monthly)}) ne couvre pas les intérêts du premier mois ({_money_fr(first_interest)}) : augmentez la mensualité ou la durée."
        )
    try:
        insurance = round(float(data.get("insurance_monthly") or 0), 2)
        file_fees = round(float(data.get("file_fees") or 0), 2)
    except (TypeError, ValueError):
        raise ValueError("L’assurance mensuelle et les frais de dossier doivent être des montants positifs ou nuls.")
    if insurance < 0 or insurance > 1_000_000:
        raise ValueError("L’assurance mensuelle doit être un montant positif ou nul (maximum 1 000 000 €).")
    if file_fees < 0 or file_fees > 10_000_000:
        raise ValueError("Les frais de dossier doivent être un montant positif ou nul (maximum 10 000 000 €).")
    return {
        "label": label, "loan_type": loan_type, "financing_type": financing_type,
        "lender": lender, "loan_number": loan_number,
        "member_id": member_id, "property_id": property_id, "purpose": purpose,
        "principal": principal, "interest_rate": interest_rate, "duration_months": duration_months,
        "residual_value": residual_value, "first_rent": first_rent, "vat_rate": vat_rate,
        "start_date": start_date, "first_payment_date": first_payment_date, "payment_day": payment_day,
        "monthly_payment": monthly, "insurance_monthly": insurance, "file_fees": file_fees, "notes": notes,
    }


def _loan_payment_payload(loan: dict, remaining_before: float, data: dict) -> dict:
    payment_date = _loan_parse_date(data.get("date"), "La date du versement n’est pas valide.")
    if not payment_date:
        payment_date = date.today().isoformat()

    def parse_part(key: str, label: str) -> float | None:
        value = data.get(key)
        if value in (None, ""):
            return None
        try:
            number = round(float(value), 2)
        except (TypeError, ValueError):
            raise ValueError(f"Le montant « {label} » n’est pas valide.")
        if number < 0 or number > 100_000_000:
            raise ValueError(f"Le montant « {label} » doit être un montant positif ou nul.")
        return number

    capital_in = parse_part("capital_part", "Capital remboursé")
    interest_in = parse_part("interest_part", "Intérêts")
    insurance_in = parse_part("insurance_part", "Assurance")
    fees_in = parse_part("fees_part", "Frais / pénalités")
    rent_in = parse_part("rent_part", "Premier loyer (apport)")
    fees = fees_in if fees_in is not None else 0.0
    rent = rent_in if rent_in is not None else 0.0
    insurance_default = _loan_num(loan.get("insurance_monthly"))
    rate = _loan_monthly_rate(loan)
    raw_amount = data.get("amount")
    if raw_amount in (None, ""):
        if capital_in is None and interest_in is None and rent_in is None:
            raise ValueError("Indiquez le montant versé.")
        amount = round(
            (capital_in or 0) + (interest_in or 0) + rent
            + (insurance_in if insurance_in is not None else insurance_default) + fees, 2,
        )
    else:
        try:
            amount = round(float(raw_amount), 2)
        except (TypeError, ValueError):
            raise ValueError("Le montant versé n’est pas valide.")
    if not (0 < amount <= 100_000_000):
        raise ValueError("Le montant versé doit être un montant positif (maximum 100 000 000 €).")
    if capital_in is not None or interest_in is not None or rent_in is not None:
        if insurance_in is None:
            insurance = min(
                insurance_default,
                max(0.0, round(amount - fees - rent - (capital_in or 0) - (interest_in or 0), 2)),
            )
        else:
            insurance = insurance_in
        capital = capital_in if capital_in is not None else max(
            0.0, round(amount - fees - rent - insurance - (interest_in or 0), 2)
        )
        interest = interest_in if interest_in is not None else max(
            0.0, round(amount - fees - rent - insurance - (capital_in or 0), 2)
        )
        total = round(capital + interest + insurance + fees + rent, 2)
        if abs(total - amount) > 0.011:
            raise ValueError(
                f"La somme capital + intérêts + assurance + frais ({_money_fr(total)}) doit correspondre au montant versé ({_money_fr(amount)})."
            )
    elif loan.get("next_is_first_rent"):
        # Prochaine échéance d’un renting = premier loyer : apport hors capital, ni intérêts ni capital.
        insurance = insurance_in if insurance_in is not None else min(insurance_default, max(0.0, round(amount - fees, 2)))
        rent = max(0.0, round(amount - insurance - fees, 2))
        interest = 0.0
        capital = 0.0
    else:
        insurance = insurance_in if insurance_in is not None else min(insurance_default, max(0.0, round(amount - fees, 2)))
        available = max(0.0, round(amount - insurance - fees, 2))
        interest = round(min(available, remaining_before * rate), 2)
        capital = round(max(0.0, available - interest), 2)
    if capital > remaining_before + 0.011:
        raise ValueError(
            f"Le capital remboursé ({_money_fr(capital)}) dépasse le capital restant dû ({_money_fr(remaining_before)})."
        )
    method = clean_text(data.get("method"), 40)
    if method and method not in LOAN_PAYMENT_METHODS:
        raise ValueError("Choisissez un moyen de versement valide (Prélèvement, Virement, Comptant, Chèque ou Autre).")
    note = clean_text(data.get("note"), 500)
    return {
        "date": payment_date, "amount": amount, "capital_part": capital, "interest_part": interest,
        "insurance_part": insurance, "fees_part": fees, "rent_part": rent, "method": method, "note": note,
    }


@app.get("/api/loans")
def list_loans():
    with connect_db() as db:
        rows = db.execute("SELECT * FROM loans ORDER BY id").fetchall()
        items = [_loan_summary(db, row) for row in rows]
    items.sort(key=lambda item: (0 if item["status"] == "active" else 1, item["label"].casefold(), item["id"]))
    return jsonify(items)


@app.get("/api/loans/<int:loan_id>")
def get_loan(loan_id: int):
    with connect_db() as db:
        row = db.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
        if row is None:
            return jsonify(error="Emprunt introuvable."), 404
        item = _loan_summary(db, row)
    item["schedule"] = _loan_schedule(item)
    return jsonify(item)


@app.post("/api/loans")
def create_loan():
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        try:
            fields = _loan_payload(db, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        cursor = db.execute(
            "INSERT INTO loans(label,loan_type,financing_type,lender,loan_number,member_id,property_id,purpose,principal,"
            "interest_rate,duration_months,residual_value,first_rent,vat_rate,start_date,first_payment_date,payment_day,"
            "monthly_payment,insurance_monthly,file_fees,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                fields["label"], fields["loan_type"], fields["financing_type"], fields["lender"], fields["loan_number"],
                fields["member_id"], fields["property_id"], fields["purpose"], fields["principal"],
                fields["interest_rate"], fields["duration_months"], fields["residual_value"], fields["first_rent"],
                fields["vat_rate"], fields["start_date"],
                fields["first_payment_date"], fields["payment_day"], fields["monthly_payment"],
                fields["insurance_monthly"], fields["file_fees"], fields["notes"],
            ),
        )
        saved = db.execute("SELECT * FROM loans WHERE id=?", (cursor.lastrowid,)).fetchone()
        payload = _loan_summary(db, saved)
    return jsonify(payload), 201


@app.put("/api/loans/<int:loan_id>")
def update_loan(loan_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        existing = db.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
        if existing is None:
            return jsonify(error="Emprunt introuvable."), 404
        try:
            fields = _loan_payload(db, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        db.execute(
            "UPDATE loans SET label=?,loan_type=?,financing_type=?,lender=?,loan_number=?,member_id=?,property_id=?,"
            "purpose=?,principal=?,interest_rate=?,duration_months=?,residual_value=?,first_rent=?,vat_rate=?,start_date=?,"
            "first_payment_date=?,payment_day=?,monthly_payment=?,insurance_monthly=?,file_fees=?,notes=?,"
            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (
                fields["label"], fields["loan_type"], fields["financing_type"], fields["lender"], fields["loan_number"],
                fields["member_id"], fields["property_id"], fields["purpose"], fields["principal"],
                fields["interest_rate"], fields["duration_months"], fields["residual_value"], fields["first_rent"],
                fields["vat_rate"], fields["start_date"],
                fields["first_payment_date"], fields["payment_day"], fields["monthly_payment"],
                fields["insurance_monthly"], fields["file_fees"], fields["notes"], loan_id,
            ),
        )
        saved = db.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
        payload = _loan_summary(db, saved)
    return jsonify(payload)


@app.delete("/api/loans/<int:loan_id>")
def delete_loan(loan_id: int):
    with connect_db() as db:
        cursor = db.execute("DELETE FROM loans WHERE id=?", (loan_id,))
    if not cursor.rowcount:
        return jsonify(error="Emprunt introuvable."), 404
    return jsonify(ok=True)


@app.post("/api/loans/<int:loan_id>/payments")
def create_loan_payment(loan_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        row = db.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
        if row is None:
            return jsonify(error="Emprunt introuvable."), 404
        loan = _loan_summary(db, row)
        try:
            fields = _loan_payment_payload(loan, loan["remaining"], data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        cursor = db.execute(
            "INSERT INTO loan_payments(loan_id,date,amount,capital_part,interest_part,insurance_part,fees_part,rent_part,method,note) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                loan_id, fields["date"], fields["amount"], fields["capital_part"], fields["interest_part"],
                fields["insurance_part"], fields["fees_part"], fields["rent_part"], fields["method"], fields["note"],
            ),
        )
        payload = _loan_summary(db, db.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone())
        payload["payment_id"] = cursor.lastrowid
    return jsonify(payload), 201


@app.put("/api/loan-payments/<int:payment_id>")
def update_loan_payment(payment_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        row = db.execute("SELECT * FROM loan_payments WHERE id=?", (payment_id,)).fetchone()
        if row is None:
            return jsonify(error="Versement introuvable."), 404
        loan_row = db.execute("SELECT * FROM loans WHERE id=?", (row["loan_id"],)).fetchone()
        if loan_row is None:
            return jsonify(error="Emprunt introuvable."), 404
        loan = _loan_summary(db, loan_row)
        # Capital restant dû avant ce versement : on neutralise l’ancienne part de capital.
        remaining_before = round(max(0.0, loan["remaining"] + float(row["capital_part"] or 0)), 2)
        try:
            fields = _loan_payment_payload(loan, remaining_before, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        db.execute(
            "UPDATE loan_payments SET date=?,amount=?,capital_part=?,interest_part=?,insurance_part=?,fees_part=?,"
            "rent_part=?,method=?,note=? WHERE id=?",
            (
                fields["date"], fields["amount"], fields["capital_part"], fields["interest_part"],
                fields["insurance_part"], fields["fees_part"], fields["rent_part"], fields["method"], fields["note"],
                payment_id,
            ),
        )
        payload = _loan_summary(db, db.execute("SELECT * FROM loans WHERE id=?", (loan_row["id"],)).fetchone())
    return jsonify(payload)


@app.delete("/api/loan-payments/<int:payment_id>")
def delete_loan_payment(payment_id: int):
    with connect_db() as db:
        row = db.execute("SELECT loan_id FROM loan_payments WHERE id=?", (payment_id,)).fetchone()
        if row is None:
            return jsonify(error="Versement introuvable."), 404
        db.execute("DELETE FROM loan_payments WHERE id=?", (payment_id,))
        loan_row = db.execute("SELECT * FROM loans WHERE id=?", (row["loan_id"],)).fetchone()
        payload = _loan_summary(db, loan_row) if loan_row is not None else {"deleted": True}
    return jsonify(payload)


# ---- Projets du ménage et des membres : budget, étapes, seuil de dépassement et adéquation ----

def _project_income_context(db: sqlite3.Connection) -> dict:
    """Revenu net mensuel de référence : par membre et pour le foyer (somme des membres)."""
    per_member: dict[int, float] = {}
    rows = db.execute("SELECT * FROM members ORDER BY position, name COLLATE NOCASE").fetchall()
    for row in rows:
        member = dict(row)
        per_member[member["id"]] = _member_number(_social_summary(member)["monthly"]["net"])
    return {"members": per_member, "household": round(sum(per_member.values()), 2)}


def _project_months_left(target_date: str) -> int | None:
    """Mois civils restants avant la date cible (0 si l’échéance est dépassée, None si non renseignée)."""
    try:
        target = date.fromisoformat(str(target_date or ""))
    except ValueError:
        return None
    today = date.today()
    if target < today:
        return 0
    months = (target.year - today.year) * 12 + (target.month - today.month)
    return max(1, months)


def _project_step_rows(db: sqlite3.Connection, project_id: int) -> list[dict]:
    rows = db.execute(
        "SELECT * FROM project_steps WHERE project_id=? ORDER BY position, id", (project_id,)
    ).fetchall()
    steps: list[dict] = []
    for row in rows:
        step = dict(row)
        step["label"] = str(step.get("label") or "")
        step["due_date"] = str(step.get("due_date") or "")
        step["amount"] = _member_number(step.get("amount"))
        step["done"] = bool(step.get("done"))
        step["note"] = str(step.get("note") or "")
        step["position"] = int(step.get("position") or 0)
        steps.append(step)
    return steps


def _project_savings_accounts(db: sqlite3.Connection, member_id: int | None) -> list[dict]:
    """Comptes du périmètre du projet (communs ou du membre) avec leur liquidité."""
    if member_id:
        rows = db.execute(
            """SELECT id, name, bank, account_type, balance, status FROM savings_accounts
               WHERE active = 1 AND member_id = ? ORDER BY position, name COLLATE NOCASE""",
            (member_id,),
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT id, name, bank, account_type, balance, status FROM savings_accounts
               WHERE active = 1 AND member_id IS NULL ORDER BY position, name COLLATE NOCASE"""
        ).fetchall()
    accounts: list[dict] = []
    for row in rows:
        account = dict(row)
        account_type = str(account.get("account_type") or "Épargne")
        status = str(account.get("status") or "Actif")
        balance = max(0.0, _member_number(account.get("balance")))
        # Un compte gelé ou bloqué ne libère rien : il est signalé mais exclu de l’épargne mobilisable.
        if status in PROJECT_FROZEN_STATUSES:
            level = "blocked"
            delay = "compte gelé ou bloqué : aucune libération possible"
        else:
            rule = PROJECT_LIQUIDITY_BY_TYPE.get(account_type, PROJECT_LIQUIDITY_DEFAULT)
            level = rule["level"]
            delay = rule["delay"]
        accounts.append({
            "id": account["id"],
            "name": str(account.get("name") or ""),
            "bank": str(account.get("bank") or ""),
            "account_type": account_type,
            "status": status,
            "balance": balance,
            "liquidity": level,
            "liquidity_label": PROJECT_LIQUIDITY_LEVELS[level],
            "delay": delay,
        })
    order = {"available": 0, "conditional": 1, "managed": 2, "blocked": 3}
    accounts.sort(key=lambda item: (order.get(item["liquidity"], 9), -item["balance"], item["name"].casefold()))
    return accounts


def _project_savings(db: sqlite3.Connection, member_id: int | None) -> dict:
    """Épargne du périmètre d’un projet, ventilée selon sa disponibilité réelle."""
    scope = "member" if member_id else "common"
    accounts = _project_savings_accounts(db, member_id)
    totals = {"available": 0.0, "conditional": 0.0, "managed": 0.0, "blocked": 0.0}
    for account in accounts:
        totals[account["liquidity"]] = round(totals[account["liquidity"]] + account["balance"], 2)
    return {
        "scope": scope,
        "scope_label": "du membre" if scope == "member" else "du foyer",
        "accounts": accounts,
        "count": len(accounts),
        "available": totals["available"],
        "conditional": totals["conditional"],
        "managed": totals["managed"],
        "blocked": totals["blocked"],
        "total": round(sum(totals.values()), 2),
        "releasable": round(totals["available"] + totals["conditional"] + totals["managed"], 2),
    }


def _project_savings_warnings(savings: dict, remaining: float, cash_needed: float) -> list[dict]:
    """Avis de liquidité : l’épargne existe-t-elle, et peut-on la libérer à temps ?"""
    warnings: list[dict] = []
    if remaining <= 0:
        return warnings
    if not savings["count"]:
        warnings.append({
            "level": "info",
            "message": (
                f"Aucun compte de ce périmètre n’est renseigné dans Mon ménage : "
                f"l’épargne mobilisable n’est pas prise en compte."
            ),
        })
        return warnings
    available = savings["available"]
    if available >= remaining:
        warnings.append({
            "level": "info",
            "message": (
                f"L’épargne disponible immédiatement ({_money_fr(available)}) couvre le reste à financer "
                f"({_money_fr(remaining)}) : le projet est réalisable sans effort d’épargne supplémentaire."
            ),
        })
    # Le complément à trouver au-delà de l’épargne immédiatement disponible.
    if cash_needed > 0:
        if savings["managed"] > 0:
            warnings.append({
                "level": "risk",
                "message": (
                    f"Gestion discrétionnaire : {_money_fr(savings['managed'])} ne se libèrent pas dans l’heure — "
                    f"une demande écrite à la banque, des signatures et un délai sont nécessaires. "
                    f"Le système ne gère pas ce délai : anticipez la demande avant l’échéance du projet."
                ),
            })
        if savings["conditional"] > 0:
            warnings.append({
                "level": "warn",
                "message": (
                    f"Comptes titres / crypto : {_money_fr(savings['conditional'])} doivent être vendus au cours "
                    f"du marché puis virés (quelques jours ouvrés) — le montant encaissé n’est pas garanti."
                ),
            })
        if savings["available"] > 0:
            cash_with_assets = round(savings["available"] + savings["conditional"] + savings["managed"], 2)
            gap = round(remaining - cash_with_assets, 2)
            if gap > 0:
                warnings.append({
                    "level": "info",
                    "message": (
                        f"Épargne totale mobilisable ({_money_fr(cash_with_assets)}) inférieure au reste à financer : "
                        f"{_money_fr(gap)} devront venir des revenus ou d’un financement."
                    ),
                })
    if savings["blocked"] > 0:
        warnings.append({
            "level": "warn",
            "message": (
                f"{_money_fr(savings['blocked'])} placés sur des comptes gelés ou bloqués ne sont pas mobilisables "
                f"et ne sont pas comptés dans l’épargne du projet."
            ),
        })
    return warnings


def _project_adequacy(project: dict, income: float, months_left: int | None, savings: dict | None = None) -> dict:
    """Assistant d’adéquation : épargne mobilisable, puis effort mensuel comparé au revenu net."""
    budget = _member_number(project.get("budget"))
    spent = _member_number(project.get("spent"))
    remaining = round(max(0.0, budget - spent), 2)
    scope = "member" if project.get("member_id") else "common"
    scope_label = "du membre" if scope == "member" else "du foyer"
    savings = savings or {
        "scope": scope, "scope_label": scope_label, "accounts": [], "count": 0,
        "available": 0.0, "conditional": 0.0, "managed": 0.0, "blocked": 0.0,
        "total": 0.0, "releasable": 0.0,
    }
    # L’épargne immédiatement disponible est un levier : elle réduit d’autant ce qu’il reste à financer.
    available = round(savings["available"], 2)
    usable = round(min(remaining, available), 2)
    cash_needed = round(max(0.0, remaining - usable), 2)
    result = {
        "scope": scope,
        "scope_label": scope_label,
        "income": round(income, 2),
        "remaining": remaining,
        "cash_needed": cash_needed,
        "savings_used": usable,
        "months_left": months_left,
        "monthly_needed": 0.0,
        "ratio": None,
        "percent": 0,
        "level": "unknown",
        "label": "Revenus non renseignés",
        "advice": "Renseignez le salaire net dans Mon ménage › Carrière et situation professionnelle pour évaluer l’adéquation du budget.",
        "warnings": _project_savings_warnings(savings, remaining, cash_needed),
    }
    if remaining <= 0:
        result.update(
            level="covered",
            label="Budget couvert",
            advice="Le montant dépensé couvre déjà le budget prévu : aucun effort d’épargne n’est nécessaire.",
        )
        return result
    # Épargne disponible suffisante : le projet est réalisable sans effort mensuel.
    if cash_needed <= 0:
        result.update(
            level="savings",
            label="Réalisable sur l’épargne",
            savings_used=remaining,
            advice=(
                f"Le reste à financer de {_money_fr(remaining)} est couvert par l’épargne disponible immédiatement "
                f"({_money_fr(available)} sur les comptes {scope_label}). Aucun effort mensuel n’est nécessaire ; "
                f"vérifiez seulement que ces fonds ne sont pas déjà réservés à autre chose."
            ),
        )
        return result
    if months_left is None:
        result.update(
            label="Échéance non définie",
            advice=(
                f"Il reste {_money_fr(cash_needed)} à financer après l’épargne mobilisable. "
                f"Indiquez une date cible pour calculer l’effort mensuel nécessaire et juger de l’adéquation."
            ),
        )
        return result
    if months_left == 0:
        monthly = cash_needed
    else:
        monthly = round(cash_needed / months_left, 2)
    result["monthly_needed"] = monthly
    if income <= 0:
        result["level"] = "unknown"
        result["label"] = "Revenus non renseignés"
        result["advice"] = (
            f"Il reste {_money_fr(remaining)} à financer"
            + (f" (soit {_money_fr(cash_needed)} après l’épargne mobilisable)" if usable > 0 else "")
            + (f" en {months_left} mois ({_money_fr(monthly)}/mois)." if months_left else " immédiatement.")
        )
        return result
    ratio = monthly / income
    percent = int(round(ratio * 100))
    result["ratio"] = round(ratio, 4)
    result["percent"] = percent
    if months_left == 0:
        level, label = "risky", "Échéance dépassée"
        tail = "La date cible est dépassée : le reste à financer doit être disponible maintenant."
    elif ratio <= PROJECT_ADEQUACY_THRESHOLDS["comfortable"]:
        level, label = "comfortable", "Très confortable"
        tail = "Le projet tient sans effort particulier."
    elif ratio <= PROJECT_ADEQUACY_THRESHOLDS["acceptable"]:
        level, label = "ok", "Confortable"
        tail = "Le projet reste soutenable : provisionnez la somme chaque mois."
    elif ratio <= PROJECT_ADEQUACY_THRESHOLDS["tight"]:
        level, label = "tight", "Tendu"
        tail = "Allongez la date cible ou réduisez le budget pour revenir sous 25 % du revenu net."
    else:
        level, label = "risky", "Risqué"
        tail = "Le budget dépasse la capacité d’épargne : revoyez le montant ou la date cible."
    effort = (
        f"{_money_fr(monthly)} par mois pendant {months_left} mois"
        if months_left
        else f"{_money_fr(monthly)} à débloquer immédiatement"
    )
    savings_note = (
        f" (l’épargne mobilisable de {_money_fr(usable)} ramène le besoin de {_money_fr(remaining)} à {_money_fr(cash_needed)})"
        if usable > 0 else ""
    )
    result.update(
        level=level,
        label=label,
        advice=f"{effort} = {percent} % du revenu net mensuel {scope_label} ({_money_fr(income)}){savings_note}. {tail}",
    )
    return result


def _project_normalize_status(value: object) -> str:
    """Statut de projet : libellé courant, anciens libellés normalisés, sinon statut initial."""
    text = clean_text(value, 20)
    if not text:
        return PROJECT_STATUSES[0]
    if text in PROJECT_STATUSES:
        return text
    if text in PROJECT_STATUS_ALIASES:
        return PROJECT_STATUS_ALIASES[text]
    return ""


def _project_event_rows(db: sqlite3.Connection, project_id: int) -> list[dict]:
    """Journal de suivi d’un projet (lancement, gel, reprise, réalisation, arrêt, réouverture)."""
    rows = db.execute(
        "SELECT * FROM project_events WHERE project_id=? ORDER BY id", (project_id,)
    ).fetchall()
    events: list[dict] = []
    for row in rows:
        event = dict(row)
        action = PROJECT_ACTIONS.get(str(event.get("action") or ""), {})
        event["action"] = str(event.get("action") or "")
        event["label"] = action.get("short") or str(event.get("action") or "")
        event["date"] = str(event.get("date") or "")
        event["note"] = str(event.get("note") or "")
        events.append(event)
    return events


def _project_link_rows(db: sqlite3.Connection, project_id: int) -> list[dict]:
    """Éléments créés depuis un projet par l’automatisation (bien, emprunt, voyage, compte)."""
    rows = db.execute(
        "SELECT * FROM project_links WHERE project_id=? ORDER BY id", (project_id,)
    ).fetchall()
    links: list[dict] = []
    for row in rows:
        link = dict(row)
        kind = str(link.get("kind") or "")
        link["kind_label"] = PROJECT_AUTOMATION_KINDS.get(kind, {}).get("label", kind)
        link["view"] = PROJECT_AUTOMATION_KINDS.get(kind, {}).get("view", "")
        links.append(link)
    return links


# Automatisations proposées selon le type d’activité du projet : l’élément est créé prérempli,
# le gestionnaire le complète ensuite dans l’écran correspondant.
PROJECT_AUTOMATION_KINDS = {
    "property": {"label": "Bien au patrimoine", "view": "patrimoine", "screen": "Patrimoine", "icon": "🏠"},
    "loan": {"label": "Emprunt du véhicule", "view": "emprunts", "screen": "Emprunts", "icon": "🏦"},
    "trip": {"label": "Voyage", "view": "voyages", "screen": "Voyages", "icon": "✈️"},
    "savings": {"label": "Compte d’épargne dédié", "view": "household", "screen": "Mon ménage", "icon": "💰"},
    # Lien inverse : le projet a été créé par le voyage (un voyage est toujours un projet).
    "trip_source": {"label": "Voyage (projet du voyage)", "view": "voyages", "screen": "Voyages", "icon": "✈️"},
}
# Un voyage est toujours un projet : statuts synchronisés entre les deux fiches.
TRIP_TO_PROJECT_STATUS = {
    "Projet": "À l’étude", "En cours": "En cours", "Terminé": "Réalisé", "Annulé": "Arrêté",
}
PROJECT_TO_TRIP_STATUS = {
    "À l’étude": "Projet", "En cours": "En cours", "En pause": "En cours", "Réalisé": "Terminé", "Arrêté": "Annulé",
}
# Action de suivi journalisée quand le statut du projet change à cause du voyage.
TRIP_TO_PROJECT_ACTION = {
    "À l’étude": "reopen", "En cours": "start", "Réalisé": "finish", "Arrêté": "stop",
}
# Lien créé par un voyage : le projet existe parce que le voyage a été créé.
TRIP_SOURCE_LINK = "trip_source"


def _project_automations(project: dict) -> list[dict]:
    """Automatisations possibles pour un projet, d’après son type d’activité et son statut."""
    category = str(project.get("category") or "").casefold()
    label = str(project.get("label") or "").casefold()
    haystack = f"{category} {label}"
    proposals: list[dict] = []
    if "immobil" in haystack or "maison" in haystack or "appartement" in haystack or "terrain" in haystack:
        proposals.append({
            "key": "property",
            "label": PROJECT_AUTOMATION_KINDS["property"]["label"],
            "hint": "Ajoute un bien au patrimoine avec le nom, le type, la valeur d’achat et l’année du projet — à compléter ensuite dans Patrimoine.",
        })
    if "véhicule" in haystack or "vehicule" in haystack or "voiture" in haystack or "moto" in haystack:
        proposals.append({
            "key": "loan",
            "label": PROJECT_AUTOMATION_KINDS["loan"]["label"],
            "hint": "Crée l’emprunt du véhicule correspondant au budget ou au montant dépensé, à compléter ensuite dans Emprunts.",
        })
    if "voyage" in haystack or "vacances" in haystack or "city trip" in haystack:
        proposals.append({
            "key": "trip",
            "label": PROJECT_AUTOMATION_KINDS["trip"]["label"],
            "hint": "Crée le voyage dans la gestion des voyages (destination, dates, budget) — à compléter ensuite dans Voyages.",
        })
    proposals.append({
        "key": "savings",
        "label": PROJECT_AUTOMATION_KINDS["savings"]["label"],
        "hint": "Ouvre un compte spécial au nom du projet, avec le budget prévu comme objectif d’épargne.",
    })
    return proposals


def _project_summary(db: sqlite3.Connection, row, income_ctx: dict | None = None) -> dict:
    """Synthèse d’un projet : étapes, budget, épargne, adéquation, suivi et automatisations."""
    project = dict(row)
    context = income_ctx if income_ctx is not None else _project_income_context(db)
    budget = _member_number(project.get("budget"))
    spent = _member_number(project.get("spent"))
    overshoot_pct = max(0.0, _member_number(project.get("overshoot_pct")))
    member_id = project.get("member_id")
    member_name = ""
    if member_id:
        member_row = db.execute("SELECT name FROM members WHERE id=?", (member_id,)).fetchone()
        member_name = member_row["name"] if member_row is not None else ""
    steps = _project_step_rows(db, project["id"])
    steps_done = sum(1 for step in steps if step["done"])
    steps_amount = round(sum(step["amount"] for step in steps), 2)
    remaining = round(max(0.0, budget - spent), 2)
    overshoot_limit = round(budget * (1.0 + overshoot_pct / 100.0), 2)
    overshoot = bool(budget > 0 and spent > overshoot_limit + 0.005)
    overshoot_over = round(max(0.0, spent - overshoot_limit), 2) if overshoot else 0.0
    spent_pct = round(spent / budget * 100.0, 1) if budget > 0 else 0.0
    months_left = _project_months_left(project.get("target_date") or "")
    income = (
        _member_number(context["members"].get(member_id))
        if member_id else _member_number(context["household"])
    )
    savings = _project_savings(db, member_id)
    adequacy = _project_adequacy(project, income, months_left, savings)
    days_left = None
    if project.get("target_date"):
        try:
            days_left = (date.fromisoformat(str(project["target_date"])) - date.today()).days
        except ValueError:
            days_left = None
    status = _project_normalize_status(project.get("status")) or PROJECT_STATUSES[0]
    events = _project_event_rows(db, project["id"])
    links = _project_link_rows(db, project["id"])
    linked_kinds = {link["kind"] for link in links}
    # Un voyage est d’office un projet : le lien « trip_source » (projet né du voyage) vaut
    # automatisation « voyage » déjà réalisée, comme le lien « trip ».
    if db.execute("SELECT 1 FROM trips WHERE project_id=?", (project["id"],)).fetchone():
        linked_kinds.add("trip")
    project.update({
        "category": str(project.get("category") or ""),
        "objective": str(project.get("objective") or ""),
        "notes": str(project.get("notes") or ""),
        "start_date": str(project.get("start_date") or ""),
        "target_date": str(project.get("target_date") or ""),
        "priority": str(project.get("priority") or "Moyenne"),
        "status": status,
        "started_at": str(project.get("started_at") or ""),
        "paused_at": str(project.get("paused_at") or ""),
        "ended_at": str(project.get("ended_at") or ""),
        "stop_reason": str(project.get("stop_reason") or ""),
        "member_id": member_id,
        "member_name": member_name,
        "scope": "member" if member_id else "common",
        "scope_label": member_name or "Commun (foyer)",
        "budget": budget,
        "spent": spent,
        "overshoot_pct": overshoot_pct,
        "remaining": remaining,
        "overshoot_limit": overshoot_limit,
        "overshoot": overshoot,
        "overshoot_over": overshoot_over,
        "limit_pct": round(100.0 + overshoot_pct, 1),
        "spent_pct": spent_pct,
        "steps": steps,
        "steps_total": len(steps),
        "steps_done": steps_done,
        "steps_amount": steps_amount,
        "steps_progress": round(steps_done / len(steps) * 100.0, 1) if steps else 0.0,
        "months_left": months_left,
        "days_left": days_left,
        "savings": savings,
        "adequacy": adequacy,
        "events": events,
        "links": links,
        "actions": _project_available_actions(status),
        "automations": [
            {**item, "done": item["key"] in linked_kinds}
            for item in _project_automations(project)
        ],
    })
    return project


def _project_available_actions(status: str) -> list[dict]:
    """Actions de suivi proposées selon le statut courant du projet."""
    by_status = {
        "À l’étude": ["start", "stop"],
        "En cours": ["pause", "finish", "stop"],
        "En pause": ["resume", "finish", "stop"],
        "Réalisé": ["reopen"],
        "Arrêté": ["reopen"],
    }
    return [
        {"action": key, "short": PROJECT_ACTIONS[key]["short"], "label": PROJECT_ACTIONS[key]["label"],
         "reason": PROJECT_ACTIONS[key]["reason"]}
        for key in by_status.get(status, ["start", "stop"])
    ]


def _project_payload(db: sqlite3.Connection, data: dict) -> dict:
    label = clean_text(data.get("label"), 160)
    if not label:
        raise ValueError("Indiquez le nom du projet (ex. Mariage, Voyage au Japon).")
    # Type d’activité : la liste proposée est ouverte, le gestionnaire peut saisir le sien.
    category = clean_text(data.get("category"), 60)
    member_id = _loan_optional_id(data.get("member_id"), "Le membre sélectionné n’est pas valide.")
    if member_id is not None and not db.execute("SELECT 1 FROM members WHERE id=?", (member_id,)).fetchone():
        raise ValueError("Le membre sélectionné est introuvable.")
    objective = clean_text(data.get("objective"), 600)
    try:
        budget = round(float(data.get("budget") or 0), 2)
    except (TypeError, ValueError):
        raise ValueError("Le budget prévu n’est pas valide.")
    if not (0 <= budget <= 100_000_000):
        raise ValueError("Le budget prévu doit être un montant positif (maximum 100 000 000 €).")
    try:
        spent = round(float(data.get("spent") or 0), 2)
    except (TypeError, ValueError):
        raise ValueError("Le montant dépensé n’est pas valide.")
    if not (0 <= spent <= 100_000_000):
        raise ValueError("Le montant dépensé doit être un montant positif (maximum 100 000 000 €).")
    priority = clean_text(data.get("priority"), 20) or "Moyenne"
    if priority not in PROJECT_PRIORITIES:
        raise ValueError("Choisissez une priorité valide (Haute, Moyenne ou Basse).")
    status = _project_normalize_status(data.get("status"))
    if not status:
        raise ValueError("Choisissez un statut de projet valide.")
    raw_pct = data.get("overshoot_pct")
    if raw_pct in (None, ""):
        overshoot_pct = float(PROJECT_DEFAULT_OVERSHOOT_PCT)
    else:
        try:
            overshoot_pct = round(float(raw_pct), 2)
        except (TypeError, ValueError):
            raise ValueError("Le seuil de dépassement n’est pas valide.")
    if not (0 <= overshoot_pct <= 100):
        raise ValueError("Le seuil de dépassement doit être compris entre 0 et 100 %.")
    start_date = _loan_parse_date(data.get("start_date"), "La date de début du projet n’est pas valide.")
    target_date = _loan_parse_date(data.get("target_date"), "La date cible du projet n’est pas valide.")
    if start_date and target_date and target_date < start_date:
        raise ValueError("La date cible doit être postérieure à la date de début du projet.")
    notes = clean_text(data.get("notes"), 1000)
    address = clean_text(data.get("address"), 240)
    return {
        "label": label, "category": category, "member_id": member_id, "objective": objective,
        "address": address,
        "budget": budget, "spent": spent, "priority": priority, "start_date": start_date,
        "target_date": target_date, "overshoot_pct": overshoot_pct, "status": status, "notes": notes,
    }


def _project_step_payload(data: dict) -> dict:
    label = clean_text(data.get("label"), 160)
    if not label:
        raise ValueError("Indiquez le libellé de l’étape ou de la phase du projet.")
    due_date = _loan_parse_date(data.get("due_date"), "La date de l’étape n’est pas valide.")
    try:
        amount = round(float(data.get("amount") or 0), 2)
    except (TypeError, ValueError):
        raise ValueError("Le montant prévu pour l’étape n’est pas valide.")
    if not (0 <= amount <= 100_000_000):
        raise ValueError("Le montant de l’étape doit être un montant positif (maximum 100 000 000 €).")
    done = 1 if data.get("done") in (True, 1, "1", "true", "True", "on") else 0
    note = clean_text(data.get("note"), 300)
    try:
        position = int(data.get("position") or 0)
    except (TypeError, ValueError):
        position = 0
    return {"label": label, "due_date": due_date, "amount": amount, "done": done, "note": note, "position": position}


@app.get("/api/projects")
def list_projects():
    with connect_db() as db:
        context = _project_income_context(db)
        rows = db.execute("SELECT * FROM household_projects ORDER BY id").fetchall()
        items = [_project_summary(db, row, context) for row in rows]
    items.sort(key=lambda item: (
        PROJECT_STATUS_RANK.get(item["status"], 9),
        PROJECT_PRIORITY_RANK.get(item["priority"], 1),
        item["target_date"] or "9999-12-31",
        item["label"].casefold(),
        item["id"],
    ))
    return jsonify(items)


@app.get("/api/projects/<int:project_id>")
def get_project(project_id: int):
    with connect_db() as db:
        row = db.execute("SELECT * FROM household_projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            return jsonify(error="Projet introuvable."), 404
        item = _project_summary(db, row)
    return jsonify(item)


@app.post("/api/projects")
def create_project():
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        try:
            fields = _project_payload(db, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        cursor = db.execute(
            "INSERT INTO household_projects(label,category,member_id,objective,budget,spent,priority,start_date,"
            "target_date,overshoot_pct,status,notes,address) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                fields["label"], fields["category"], fields["member_id"], fields["objective"], fields["budget"],
                fields["spent"], fields["priority"], fields["start_date"], fields["target_date"],
                fields["overshoot_pct"], fields["status"], fields["notes"], fields["address"],
            ),
        )
        saved = db.execute("SELECT * FROM household_projects WHERE id=?", (cursor.lastrowid,)).fetchone()
        payload = _project_summary(db, saved)
    return jsonify(payload), 201


@app.put("/api/projects/<int:project_id>")
def update_project(project_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        existing = db.execute("SELECT * FROM household_projects WHERE id=?", (project_id,)).fetchone()
        if existing is None:
            return jsonify(error="Projet introuvable."), 404
        try:
            fields = _project_payload(db, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        db.execute(
            "UPDATE household_projects SET label=?,category=?,member_id=?,objective=?,budget=?,spent=?,priority=?,"
            "start_date=?,target_date=?,overshoot_pct=?,status=?,notes=?,address=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (
                fields["label"], fields["category"], fields["member_id"], fields["objective"], fields["budget"],
                fields["spent"], fields["priority"], fields["start_date"], fields["target_date"],
                fields["overshoot_pct"], fields["status"], fields["notes"], fields["address"], project_id,
            ),
        )
        saved = db.execute("SELECT * FROM household_projects WHERE id=?", (project_id,)).fetchone()
        # Un projet de voyage et sa fiche voyage restent synchronisés (budget, dates, statut).
        _sync_trip_from_project(db, saved)
        payload = _project_summary(db, saved)
    return jsonify(payload)


@app.delete("/api/projects/<int:project_id>")
def delete_project(project_id: int):
    with connect_db() as db:
        # Un voyage est lié à un seul projet : le projet supprimé emporte le voyage.
        # Les voyages sont supprimés avant le projet (la clé étrangère les mettrait sinon à NULL).
        trips = db.execute("SELECT id FROM trips WHERE project_id=?", (project_id,)).fetchall()
        for trip in trips:
            db.execute("DELETE FROM trips WHERE id=?", (trip["id"],))
            db.execute("DELETE FROM project_links WHERE kind=? AND entity_id=?", ("trip", trip["id"]))
        cursor = db.execute("DELETE FROM household_projects WHERE id=?", (project_id,))
    if not cursor.rowcount:
        return jsonify(error="Projet introuvable."), 404
    return jsonify(ok=True)


@app.post("/api/projects/<int:project_id>/steps")
def create_project_step(project_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        project_row = db.execute("SELECT * FROM household_projects WHERE id=?", (project_id,)).fetchone()
        if project_row is None:
            return jsonify(error="Projet introuvable."), 404
        try:
            fields = _project_step_payload(data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if not fields["position"]:
            last = db.execute(
                "SELECT COALESCE(MAX(position), 0) AS last FROM project_steps WHERE project_id=?", (project_id,)
            ).fetchone()
            fields["position"] = int(last["last"] or 0) + 1
        db.execute(
            "INSERT INTO project_steps(project_id,label,due_date,amount,done,note,position) VALUES(?,?,?,?,?,?,?)",
            (project_id, fields["label"], fields["due_date"], fields["amount"], fields["done"], fields["note"],
             fields["position"]),
        )
        payload = _project_summary(db, project_row)
    return jsonify(payload), 201


@app.put("/api/project-steps/<int:step_id>")
def update_project_step(step_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        row = db.execute("SELECT * FROM project_steps WHERE id=?", (step_id,)).fetchone()
        if row is None:
            return jsonify(error="Étape de projet introuvable."), 404
        try:
            fields = _project_step_payload(data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if not fields["position"]:
            fields["position"] = int(row["position"] or 0)
        db.execute(
            "UPDATE project_steps SET label=?,due_date=?,amount=?,done=?,note=?,position=? WHERE id=?",
            (fields["label"], fields["due_date"], fields["amount"], fields["done"], fields["note"],
             fields["position"], step_id),
        )
        project_row = db.execute("SELECT * FROM household_projects WHERE id=?", (row["project_id"],)).fetchone()
        payload = _project_summary(db, project_row) if project_row is not None else {"deleted": True}
    return jsonify(payload)


@app.delete("/api/project-steps/<int:step_id>")
def delete_project_step(step_id: int):
    with connect_db() as db:
        row = db.execute("SELECT * FROM project_steps WHERE id=?", (step_id,)).fetchone()
        if row is None:
            return jsonify(error="Étape de projet introuvable."), 404
        db.execute("DELETE FROM project_steps WHERE id=?", (step_id,))
        project_row = db.execute("SELECT * FROM household_projects WHERE id=?", (row["project_id"],)).fetchone()
        payload = _project_summary(db, project_row) if project_row is not None else {"deleted": True}
    return jsonify(payload)


@app.post("/api/projects/<int:project_id>/status")
def set_project_status(project_id: int):
    """Fait avancer le suivi d’un projet : lancer, geler, reprendre, réaliser, arrêter (motif facultatif) ou rouvrir."""
    data = request.get_json(silent=True) or {}
    action = clean_text(data.get("action"), 20)
    if action not in PROJECT_ACTIONS:
        return jsonify(error="Choisissez une action de suivi valide (lancer, geler, reprendre, réaliser, arrêter, rouvrir)."), 400
    reason = clean_text(data.get("reason"), 300)
    with connect_db() as db:
        row = db.execute("SELECT * FROM household_projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            return jsonify(error="Projet introuvable."), 404
        project = dict(row)
        current = _project_normalize_status(project.get("status")) or PROJECT_STATUSES[0]
        rule = PROJECT_ACTIONS[action]
        today = date.today().isoformat()
        # L’arrêt accepte un motif facultatif ; les autres actions effacent un motif d’arrêt antérieur.
        updates: dict[str, str] = {
            "status": rule["status"],
            "stop_reason": reason if action == "stop" else "",
        }
        if action in ("start", "resume", "reopen"):
            if not project.get("started_at"):
                updates["started_at"] = today
            updates["ended_at"] = ""
        elif action == "pause":
            updates["paused_at"] = today
            updates["ended_at"] = ""
        else:  # finish, stop
            updates["ended_at"] = today
        sets = ", ".join(f"{column}=?" for column in updates)
        db.execute(
            f"UPDATE household_projects SET {sets}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (*updates.values(), project_id),
        )
        db.execute(
            "INSERT INTO project_events(project_id, action, status, date, note) VALUES(?,?,?,?,?)",
            (project_id, action, rule["status"], today, reason if action == "stop" else ""),
        )
        saved = db.execute("SELECT * FROM household_projects WHERE id=?", (project_id,)).fetchone()
        # Le voyage lié suit le statut du projet (Projet, En cours, Terminé, Annulé).
        _sync_trip_from_project(db, saved)
        payload = _project_summary(db, saved)
    payload["status_before"] = current
    payload["action_done"] = action
    return jsonify(payload)


@app.post("/api/projects/<int:project_id>/automate")
def automate_project(project_id: int):
    """Crée préremplie l’entité liée au projet (bien, emprunt, voyage ou compte d’épargne), à compléter ensuite."""
    data = request.get_json(silent=True) or {}
    action = clean_text(data.get("action") or data.get("kind"), 20)
    if action not in PROJECT_AUTOMATION_KINDS:
        return jsonify(error="Choisissez une automatisation valide (bien, emprunt, voyage ou compte d’épargne)."), 400
    with connect_db() as db:
        row = db.execute("SELECT * FROM household_projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            return jsonify(error="Projet introuvable."), 404
        project = _project_summary(db, row)
        if action not in {item["key"] for item in project["automations"]}:
            return jsonify(error="Cette automatisation n’est pas proposée pour ce projet."), 400
        if db.execute(
            "SELECT 1 FROM project_links WHERE project_id=? AND kind=?", (project_id, action)
        ).fetchone():
            return jsonify(error="Cet élément a déjà été créé depuis ce projet : retrouvez-le dans l’écran correspondant."), 400
        if action == "trip" and db.execute("SELECT 1 FROM trips WHERE project_id=?", (project_id,)).fetchone():
            return jsonify(error="Un voyage est déjà rattaché à ce projet : retrouvez-le dans l’écran Voyages."), 400
        try:
            link = _project_automate_entity(db, project, action, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        payload = _project_summary(db, db.execute("SELECT * FROM household_projects WHERE id=?", (project_id,)).fetchone())
    return jsonify({"project": payload, "created": link}), 201


def _project_automate_entity(db: sqlite3.Connection, project: dict, action: str, data: dict) -> dict:
    """Crée l’entité préremplie depuis un projet et la rattache au projet (table project_links)."""
    label = project["label"]
    budget = _member_number(project.get("budget"))
    spent = _member_number(project.get("spent"))
    amount = spent if spent > 0 else budget
    member_id = project.get("member_id")
    today = date.today().isoformat()
    haystack = f"{project.get('category') or ''} {label}".casefold()
    created: dict
    if action == "property":
        # Propriétaire : celui du projet, sinon le membre choisi dans la boîte d’automatisation, sinon le premier membre actif.
        owner = _loan_optional_id(data.get("owner_id") or member_id, "Le propriétaire choisi n’est pas valide.")
        if owner is not None and not db.execute("SELECT 1 FROM members WHERE id=? AND active=1", (owner,)).fetchone():
            raise ValueError("Le propriétaire choisi est introuvable.")
        if owner is None:
            first = db.execute("SELECT id FROM members WHERE active=1 ORDER BY position, name COLLATE NOCASE LIMIT 1").fetchone()
            if first is None:
                raise ValueError("Créez au moins un membre dans Mon ménage avant de rattacher un bien au patrimoine.")
            owner = first["id"]
        if "appartement" in haystack:
            property_type = "Appartement"
        elif "terrain" in haystack:
            property_type = "Terrain"
        elif "immeuble" in haystack:
            property_type = "Immeuble"
        elif "villa" in haystack:
            property_type = "Villa"
        elif "garage" in haystack:
            property_type = "Garage"
        else:
            property_type = "Maison"
        fields = property_payload({
            "name": label, "member_ids": [owner], "origin": "Achat", "property_type": property_type,
            "purchase_value": amount, "current_value": amount, "state": "Bon",
            "purchase_year": int(today[:4]),
            "notes": f"Ajouté depuis le projet « {label} » : complétez les informations du bien.",
        })
        placeholders = ", ".join("?" for _ in PROPERTY_COLUMNS)
        cursor = db.execute(
            f"INSERT INTO properties({', '.join(PROPERTY_COLUMNS)}) VALUES({placeholders})",
            tuple(fields[column] for column in PROPERTY_COLUMNS),
        )
        entity_id = cursor.lastrowid
        _set_property_owners(db, entity_id, fields["owners"])
        created = {"kind": "property", "id": entity_id, "label": label}
    elif action == "loan":
        # Emprunt du véhicule : capital = montant dépensé ou budget, sur la durée restante (60 mois par défaut).
        months = project.get("months_left") or 0
        months = int(months) if months and months > 0 else 60
        principal = round(amount, 2)
        if principal <= 0:
            raise ValueError("Renseignez le budget ou le montant dépensé du projet avant de créer l’emprunt.")
        loan_type = "Véhicule / Moto" if ("moto" in haystack and "voiture" not in haystack) else "Voiture"
        monthly = _loan_annuity_monthly(principal, 0.0, months)
        cursor = db.execute(
            "INSERT INTO loans(label,loan_type,financing_type,lender,loan_number,member_id,property_id,purpose,principal,"
            "interest_rate,duration_months,residual_value,first_rent,vat_rate,start_date,first_payment_date,payment_day,"
            "monthly_payment,insurance_monthly,file_fees,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                label, loan_type, "credit", "À renseigner", "", member_id, None,
                f"Projet « {label} »", principal, 0.0, months, 0.0, 0.0, 0.0,
                today, today, int(today[8:10]), monthly, 0.0, 0.0,
                f"Créé depuis le projet « {label} » : complétez la banque, le taux et les conditions.",
            ),
        )
        created = {"kind": "loan", "id": cursor.lastrowid, "label": label}
    elif action == "trip":
        trip_status = PROJECT_TO_TRIP_STATUS.get(project["status"], "Projet")
        cursor = db.execute(
            "INSERT INTO trips(label,destination,country,member_id,project_id,trip_type,start_date,end_date,budget,spent,"
            "travelers,transport,status,rating,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                label, project.get("objective") or "", "", member_id, project["id"], "Vacances",
                project.get("start_date") or today, project.get("target_date") or "", budget, spent,
                1, "", trip_status, 0,
                f"Créé depuis le projet « {label} » : complétez la destination et les dates.",
            ),
        )
        created = {"kind": "trip", "id": cursor.lastrowid, "label": label}
    else:  # savings
        position = _next_savings_position(db, member_id, "Compte spécial")
        cursor = db.execute(
            "INSERT INTO savings_accounts(name,bank,member_id,account_type,balance,target,invested,notes,"
            "account_number,status,operations_account,position) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                f"Projet : {label}", "", member_id, "Compte spécial", 0.0, budget if budget > 0 else None,
                None, f"Compte dédié au projet « {label} ».", "", "Actif", 0, position,
            ),
        )
        created = {"kind": "savings", "id": cursor.lastrowid, "label": f"Projet : {label}"}
    db.execute(
        "INSERT INTO project_links(project_id, kind, entity_id, label) VALUES(?,?,?,?)",
        (project["id"], action, created["id"], created["label"]),
    )
    meta = PROJECT_AUTOMATION_KINDS[action]
    return {
        **created,
        "kind_label": meta["label"],
        "view": meta["view"],
        "icon": meta["icon"],
        "message": f"{meta['label']} créé depuis le projet « {label} » : complétez-le dans « {meta['screen']} ».",
    }


# ---- Voyages du ménage et des membres (option latérale) ----

def _trip_days(start_date: str, end_date: str) -> int:
    try:
        start = date.fromisoformat(str(start_date or ""))
        end = date.fromisoformat(str(end_date or "")) if end_date else start
    except ValueError:
        return 0
    if end < start:
        return 0
    return (end - start).days + 1


def _trip_finance(db: sqlite3.Connection, trip: dict) -> dict:
    """Analyse de financement d’un voyage : les fonds des comptes du périmètre permettent-ils le voyage ?"""
    member_id = trip.get("member_id")
    context = _project_income_context(db)
    income = (
        _member_number(context["members"].get(member_id))
        if member_id else _member_number(context["household"])
    )
    savings = _project_savings(db, member_id)
    target_date = str(trip.get("end_date") or trip.get("start_date") or "")
    months_left = _project_months_left(target_date)
    adequacy = _project_adequacy(
        {"budget": trip.get("budget"), "spent": trip.get("spent"), "member_id": member_id},
        income, months_left, savings,
    )
    return {"savings": savings, "adequacy": adequacy}


def _trip_summary(db: sqlite3.Connection, row, projects: dict[int, dict] | None = None) -> dict:
    """Synthèse d’un voyage : durée, budget, périmètre, projet lié et financement possible."""
    trip = dict(row)
    budget = _member_number(trip.get("budget"))
    spent = _member_number(trip.get("spent"))
    start_date = str(trip.get("start_date") or "")
    end_date = str(trip.get("end_date") or "")
    days = _trip_days(start_date, end_date)
    overshoot = bool(budget > 0 and spent > budget + 0.005)
    member_id = trip.get("member_id")
    project_id = trip.get("project_id")
    if projects is None and project_id:
        row_project = db.execute("SELECT id, label FROM household_projects WHERE id=?", (project_id,)).fetchone()
        projects = {row_project["id"]: {"label": row_project["label"]}} if row_project is not None else {}
    project = (projects or {}).get(project_id) if project_id else None
    finance = _trip_finance(db, {"budget": budget, "spent": spent, "member_id": member_id,
                                 "start_date": start_date, "end_date": end_date})
    status = str(trip.get("status") or "Terminé")
    trip.update({
        "destination": str(trip.get("destination") or ""),
        "country": str(trip.get("country") or ""),
        "trip_type": str(trip.get("trip_type") or ""),
        "transport": str(trip.get("transport") or ""),
        "status": status,
        "notes": str(trip.get("notes") or ""),
        "start_date": start_date,
        "end_date": end_date,
        "budget": budget,
        "spent": spent,
        "travelers": max(1, int(_member_number(trip.get("travelers")) or 1)),
        "rating": max(0, min(5, int(_member_number(trip.get("rating"))))),
        "days": days,
        "nights": max(0, days - 1),
        "remaining": round(max(0.0, budget - spent), 2),
        "spent_pct": round(spent / budget * 100.0, 1) if budget > 0 else 0.0,
        "overshoot": overshoot,
        "member_id": member_id,
        "member_name": str(trip.get("member_name") or ""),
        "scope": "member" if member_id else "common",
        "scope_label": str(trip.get("member_name") or "") or "Commun (foyer)",
        "project_id": trip.get("project_id"),
        "project_label": str(project.get("label") or "") if project else "",
        # Un voyage terminé ou annulé devient un souvenir : plus d’analyse de financement.
        "is_memory": status in ("Terminé", "Annulé"),
        "savings": finance["savings"],
        "adequacy": finance["adequacy"],
    })
    return trip


def _trip_project_values(trip_fields: dict) -> dict:
    """Champs du projet créé ou synchronisé depuis la fiche voyage (le budget vit dans le projet)."""
    objective = "Voyage"
    if trip_fields["destination"]:
        objective = f"Voyage à {trip_fields['destination']}"
        if trip_fields["country"]:
            objective += f" ({trip_fields['country']})"
    return {
        "label": trip_fields["label"],
        "category": "Voyage",
        "member_id": trip_fields["member_id"],
        "objective": objective,
        "budget": trip_fields["budget"],
        "spent": trip_fields["spent"],
        "priority": "Moyenne",
        "start_date": trip_fields["start_date"],
        "target_date": trip_fields["end_date"],
        "overshoot_pct": float(PROJECT_DEFAULT_OVERSHOOT_PCT),
        "notes": trip_fields["notes"],
        "status": TRIP_TO_PROJECT_STATUS.get(trip_fields["status"], "À l’étude"),
    }


def _create_project_for_trip(db: sqlite3.Connection, trip_id: int, trip_fields: dict) -> int:
    """Un voyage est d’office un projet : crée le projet lié et le rattache au voyage."""
    values = _trip_project_values(trip_fields)
    cursor = db.execute(
        "INSERT INTO household_projects(label,category,member_id,objective,budget,spent,priority,start_date,"
        "target_date,overshoot_pct,status,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            values["label"], values["category"], values["member_id"], values["objective"], values["budget"],
            values["spent"], values["priority"], values["start_date"], values["target_date"],
            values["overshoot_pct"], values["status"], values["notes"],
        ),
    )
    project_id = cursor.lastrowid
    db.execute(
        "INSERT INTO project_links(project_id, kind, entity_id, label) VALUES(?,?,?,?)",
        (project_id, TRIP_SOURCE_LINK, trip_id, values["label"]),
    )
    return project_id


def _sync_project_from_trip(db: sqlite3.Connection, project_id: int, trip_fields: dict) -> None:
    """Reporte sur le projet lié les informations saisies dans la fiche voyage (budget, dates, statut)."""
    row = db.execute("SELECT * FROM household_projects WHERE id=?", (project_id,)).fetchone()
    if row is None:
        return
    values = _trip_project_values(trip_fields)
    previous_status = _project_normalize_status(row["status"]) or PROJECT_STATUSES[0]
    today = date.today().isoformat()
    updates: dict[str, str] = {
        "label": values["label"], "category": values["category"] or "Voyage",
        "member_id": values["member_id"], "budget": values["budget"], "spent": values["spent"],
        "start_date": values["start_date"], "target_date": values["target_date"],
        "status": values["status"], "notes": values["notes"],
    }
    action = None
    if values["status"] != previous_status:
        action = TRIP_TO_PROJECT_ACTION.get(values["status"])
        if action == "start" and not row["started_at"]:
            updates["started_at"] = today
        if action in ("finish", "stop"):
            updates["ended_at"] = today
        if action == "reopen":
            updates["ended_at"] = ""
    columns = ", ".join(f"{column}=?" for column in updates)
    db.execute(
        f"UPDATE household_projects SET {columns}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (*updates.values(), project_id),
    )
    if action:
        db.execute(
            "INSERT INTO project_events(project_id, action, status, date, note) VALUES(?,?,?,?,?)",
            (project_id, action, values["status"], today, "Mis à jour depuis la fiche voyage."),
        )


def _sync_trip_from_project(db: sqlite3.Connection, project_row) -> None:
    """Reporte sur le voyage lié les informations saisies dans le projet (budget, dates, statut)."""
    project = dict(project_row)
    trip = db.execute("SELECT * FROM trips WHERE project_id=?", (project["id"],)).fetchone()
    if trip is None:
        return
    status = PROJECT_TO_TRIP_STATUS.get(_project_normalize_status(project.get("status")) or "", trip["status"])
    db.execute(
        "UPDATE trips SET label=?, member_id=?, start_date=?, end_date=?, budget=?, spent=?, status=?, "
        "updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (
            clean_text(project.get("label"), 160) or trip["label"], project.get("member_id"),
            str(project.get("start_date") or ""), str(project.get("target_date") or ""),
            _member_number(project.get("budget")), _member_number(project.get("spent")),
            status, trip["id"],
        ),
    )


def _trip_payload(db: sqlite3.Connection, data: dict) -> dict:
    label = clean_text(data.get("label"), 160)
    if not label:
        raise ValueError("Indiquez le nom du voyage (ex. Voyage au Japon, Week-end à Rome).")
    destination = clean_text(data.get("destination"), 160)
    country = clean_text(data.get("country"), 80)
    member_id = _loan_optional_id(data.get("member_id"), "Le membre sélectionné n’est pas valide.")
    if member_id is not None and not db.execute("SELECT 1 FROM members WHERE id=?", (member_id,)).fetchone():
        raise ValueError("Le membre sélectionné est introuvable.")
    trip_type = clean_text(data.get("trip_type"), 40) or TRIP_TYPES[0]
    if trip_type not in TRIP_TYPES:
        raise ValueError("Choisissez un type de voyage valide.")
    status = clean_text(data.get("status"), 20) or TRIP_STATUSES[-2]
    if status not in TRIP_STATUSES:
        raise ValueError("Choisissez un statut de voyage valide (Projet, En cours, Terminé ou Annulé).")
    start_date = _loan_parse_date(data.get("start_date"), "La date de départ du voyage n’est pas valide.")
    end_date = _loan_parse_date(data.get("end_date"), "La date de retour du voyage n’est pas valide.")
    if start_date and end_date and end_date < start_date:
        raise ValueError("La date de retour doit être postérieure à la date de départ.")
    try:
        budget = round(float(data.get("budget") or 0), 2)
    except (TypeError, ValueError):
        raise ValueError("Le budget du voyage n’est pas valide.")
    if not (0 <= budget <= 100_000_000):
        raise ValueError("Le budget du voyage doit être un montant positif (maximum 100 000 000 €).")
    try:
        spent = round(float(data.get("spent") or 0), 2)
    except (TypeError, ValueError):
        raise ValueError("Le montant dépensé n’est pas valide.")
    if not (0 <= spent <= 100_000_000):
        raise ValueError("Le montant dépensé doit être un montant positif (maximum 100 000 000 €).")
    try:
        travelers = int(data.get("travelers") or 1)
    except (TypeError, ValueError):
        raise ValueError("Le nombre de voyageurs n’est pas valide.")
    if not (1 <= travelers <= 50):
        raise ValueError("Le nombre de voyageurs doit être compris entre 1 et 50.")
    try:
        rating = int(data.get("rating") or 0)
    except (TypeError, ValueError):
        rating = 0
    rating = max(0, min(5, rating))
    transport = clean_text(data.get("transport"), 40)
    if transport and transport not in TRIP_TRANSPORTS:
        raise ValueError("Choisissez un moyen de transport valide.")
    notes = clean_text(data.get("notes"), 1000)
    return {
        "label": label, "destination": destination, "country": country, "member_id": member_id,
        "trip_type": trip_type, "start_date": start_date, "end_date": end_date, "budget": budget,
        "spent": spent, "travelers": travelers, "transport": transport, "status": status,
        "rating": rating, "notes": notes,
    }


def _trip_projects(db: sqlite3.Connection) -> dict[int, dict]:
    rows = db.execute("SELECT id, label FROM household_projects").fetchall()
    return {row["id"]: {"label": row["label"]} for row in rows}


def _trip_with_member(db: sqlite3.Connection, trip_id: int):
    return db.execute(
        "SELECT t.*, m.name AS member_name FROM trips t LEFT JOIN members m ON m.id = t.member_id WHERE t.id=?",
        (trip_id,),
    ).fetchone()


@app.get("/api/trips")
def list_trips():
    with connect_db() as db:
        rows = db.execute(
            """SELECT t.*, m.name AS member_name FROM trips t
               LEFT JOIN members m ON m.id = t.member_id
               ORDER BY COALESCE(NULLIF(t.start_date, ''), '9999-12-31') DESC, t.id DESC"""
        ).fetchall()
        projects = _trip_projects(db)
        items = [_trip_summary(db, row, projects) for row in rows]
    return jsonify(items)


@app.post("/api/trips")
def create_trip():
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        try:
            fields = _trip_payload(db, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        columns = ("label", "destination", "country", "member_id", "trip_type", "start_date", "end_date",
                   "budget", "spent", "travelers", "transport", "status", "rating", "notes")
        placeholders = ", ".join("?" for _ in columns)
        cursor = db.execute(
            f"INSERT INTO trips({', '.join(columns)}) VALUES({placeholders})",
            tuple(fields[column] for column in columns),
        )
        trip_id = cursor.lastrowid
        # Un voyage est d’office un projet : le budget et sa couverture se suivent dans Projets.
        project_id = _create_project_for_trip(db, trip_id, fields)
        db.execute("UPDATE trips SET project_id=? WHERE id=?", (project_id, trip_id))
        saved = _trip_with_member(db, trip_id)
        payload = _trip_summary(db, saved)
    return jsonify(payload), 201


@app.put("/api/trips/<int:trip_id>")
def update_trip(trip_id: int):
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        existing = db.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()
        if existing is None:
            return jsonify(error="Voyage introuvable."), 404
        try:
            fields = _trip_payload(db, data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        db.execute(
            "UPDATE trips SET label=?,destination=?,country=?,member_id=?,trip_type=?,start_date=?,end_date=?,"
            "budget=?,spent=?,travelers=?,transport=?,status=?,rating=?,notes=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (
                fields["label"], fields["destination"], fields["country"], fields["member_id"], fields["trip_type"],
                fields["start_date"], fields["end_date"], fields["budget"], fields["spent"], fields["travelers"],
                fields["transport"], fields["status"], fields["rating"], fields["notes"], trip_id,
            ),
        )
        project_id = existing["project_id"]
        if project_id:
            _sync_project_from_trip(db, project_id, fields)
        else:
            # Voyage plus ancien sans projet : on le rattache maintenant.
            project_id = _create_project_for_trip(db, trip_id, fields)
            db.execute("UPDATE trips SET project_id=? WHERE id=?", (project_id, trip_id))
        saved = _trip_with_member(db, trip_id)
        payload = _trip_summary(db, saved)
    return jsonify(payload)


@app.delete("/api/trips/<int:trip_id>")
def delete_trip(trip_id: int):
    with connect_db() as db:
        row = db.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()
        if row is None:
            return jsonify(error="Voyage introuvable."), 404
        # Le projet créé par le voyage disparaît avec lui ; un projet préexistant est conservé.
        sources = db.execute(
            "SELECT project_id FROM project_links WHERE kind=? AND entity_id=?",
            (TRIP_SOURCE_LINK, trip_id),
        ).fetchall()
        db.execute("DELETE FROM trips WHERE id=?", (trip_id,))
        for link in sources:
            db.execute("DELETE FROM household_projects WHERE id=?", (link["project_id"],))
        db.execute("DELETE FROM project_links WHERE kind=? AND entity_id=?", ("trip", trip_id))
    return jsonify(ok=True)


@app.errorhandler(413)
def file_too_large(_error):
    return jsonify(error="Le fichier dépasse la limite de 20 Mo."), 413


# ---- Connexion sécurisée : session, mot de passe (scrypt) et Google (OAuth 2.0 / OpenID Connect) ----

AUTH_PUBLIC_ENDPOINTS = {
    "login_page", "auth_setup", "auth_login", "auth_logout", "auth_demo",
    "auth_google_start", "auth_google_callback", "auth_demande",
    # PWA : manifeste, service worker, icônes et page hors-ligne sont
    # publics (installation avant connexion) et sans donnée du foyer.
    "pwa_manifest", "pwa_service_worker", "pwa_icon", "pwa_offline",
}
AUTH_PASSWORD_MIN_LENGTH = 12
AUTH_MAX_FAILED_ATTEMPTS = 10
AUTH_FAILURE_WINDOW_SECONDS = 15 * 60
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GOOGLE_SCOPE = "openid email profile"
AUTH_ERROR_MESSAGES = {
    "password": "Mot de passe incorrect.",
    "rate": "Trop de tentatives : réessayez dans quelques minutes.",
    "csrf": "Session expirée : rechargez la page et réessayez.",
    "setup_code": "Code de configuration incorrect (il est affiché dans la console du serveur au démarrage).",
    "password_short": f"Le mot de passe doit contenir au moins {AUTH_PASSWORD_MIN_LENGTH} caractères.",
    "password_match": "Les deux mots de passe ne correspondent pas.",
    "configured": "La connexion est déjà configurée : connectez-vous.",
    "google_config": "La connexion Google n’est pas complète (client ID, client secret et adresse e-mail autorisée).",
    "google_denied": "Connexion Google annulée.",
    "google_state": "Session Google expirée : recommencez la connexion.",
    "google_failed": "La connexion Google a échoué. Réessayez.",
    "google_unverified": "Cette adresse Google n’est pas vérifiée.",
    "not_allowed": "Cette adresse Google n’est pas autorisée sur cette application.",
    "demo_readonly": "Mode démo — lecture seule : cette démonstration utilise une base fictive, aucune modification n’est enregistrée.",
    "demo_disabled": "Le mode démo n’est pas actif sur cette instance.",
    "suspendu": "Cet espace a été suspendu. Contactez l’éditeur pour le réactiver.",
    "google_espace": "Aucun espace actif n’est associé à cette adresse e-mail : vérifiez l’adresse, ou demandez un espace.",
    "google_non_configure": "La connexion Google n’est pas configurée pour cet espace.",
    "demande_invalide": "La demande n’a pas pu être enregistrée : indiquez une adresse e-mail valide.",
    "demande_deja": "Une demande est déjà en attente pour cette adresse e-mail.",
    "acces_admin": "Cette page est réservée à l’administrateur de l’installation.",
}

_auth_failures: dict[str, list[float]] = {}
_setup_code_cache: str = ""


def _auth_config(db: sqlite3.Connection) -> dict:
    raw = _get_setting(db, "auth", {}) or {}
    if not isinstance(raw, dict):
        raw = {}
    try:
        version = int(raw.get("version") or 0)
    except (TypeError, ValueError):
        version = 0
    return {
        "google_client_id": clean_text(raw.get("google_client_id"), 200),
        "google_client_secret": clean_text(raw.get("google_client_secret"), 300),
        "allowed_emails": _auth_allowed_emails(raw.get("allowed_emails")),
        "password_hash": str(raw.get("password_hash") or ""),
        "version": version,
    }


def _auth_allowed_emails(raw) -> list[str]:
    """Normalise la liste des adresses autorisées (minuscules, dédoublonnée)."""
    if isinstance(raw, str):
        raw = re.split(r"[\s,;]+", raw)
    if not isinstance(raw, (list, tuple, set)):
        return []
    result: list[str] = []
    for item in raw:
        email = str(item or "").strip().lower()
        if email and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) and email not in result:
            result.append(email)
    return result


def _set_auth_config(db: sqlite3.Connection, cfg: dict) -> None:
    _set_setting(db, "auth", {
        "google_client_id": clean_text(cfg.get("google_client_id"), 200),
        "google_client_secret": clean_text(cfg.get("google_client_secret"), 300),
        "allowed_emails": _auth_allowed_emails(cfg.get("allowed_emails")),
        "password_hash": str(cfg.get("password_hash") or ""),
        "version": int(cfg.get("version") or 0),
    })


def _auth_google_ready(cfg: dict) -> bool:
    return bool(cfg.get("google_client_id") and cfg.get("google_client_secret") and cfg.get("allowed_emails"))


def _auth_configured(cfg: dict) -> bool:
    return bool(cfg.get("password_hash") or _auth_google_ready(cfg))


def _auth_setup_code() -> str:
    """Code de première configuration : variable d’environnement, sinon généré et affiché au démarrage."""
    global _setup_code_cache
    env_code = os.environ.get("GESTIMENAGE_SETUP_CODE", "").strip()
    if env_code:
        return env_code
    if not _setup_code_cache:
        _setup_code_cache = "-".join(secrets.token_hex(2).upper() for _ in range(3))
        print(f"[GestiMénage] Code de première configuration : {_setup_code_cache}", flush=True)
    return _setup_code_cache


def _csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def _auth_login_user(method: str, email: str, version: int = 0) -> None:
    """Ouvre une session neuve (nouveau jeton CSRF : protection contre la fixation de session)."""
    session.clear()
    session.permanent = True
    session["auth_user"] = {"method": method, "email": email}
    session["auth_version"] = version
    session["csrf_token"] = secrets.token_urlsafe(32)


def _auth_session_valid(db: sqlite3.Connection) -> bool:
    user = session.get("auth_user")
    if not isinstance(user, dict):
        return False
    if _multi_mode():
        # ⚠️ EN MULTI-CLIENTS, LA SESSION EST UN JETON DU REGISTRE : elle peut
        # être révoquée (déconnexion forcée, mot de passe changé, compte
        # désactivé, espace suspendu). Une session forgée ou révoquée ne vaut rien.
        jeton = str(session.get("auth_sid") or "")
        compte_session = tenancy.session_compte(jeton)
        if not compte_session:
            return False
        if str(compte_session.get("email") or "").lower() != str(user.get("email") or "").lower():
            return False
        role = str(compte_session.get("role") or "")
        if role == tenancy.ROLE_GESTIONNAIRE:
            societe = tenancy.societe(compte_session.get("societe_cle") or "")
            if not societe or societe.get("statut") != tenancy.STATUT_ESPACE_ACTIF:
                return False
            # L’espace de la session doit être celui du compte : un cookie
            # signé d’une autre époque ne doit pas ouvrir un espace étranger.
            if str(session.get("tenant") or "") != str(compte_session.get("societe_cle") or ""):
                return False
        else:
            # Super-admin : il peut ouvrir son propre espace ménage, et lui seul.
            tenant = str(session.get("tenant") or "")
            if tenant and tenant != str(compte_session.get("societe_cle") or ""):
                return False
        return True
    # En mode démo, seule la session invitée (connexion sans mot de passe) est acceptée :
    # une session « password » ou « google » n’y ouvre aucun accès.
    if _demo_mode():
        return user.get("method") == "demo"
    if user.get("method") not in ("password", "google"):
        return False
    cfg = _auth_config(db)
    if int(session.get("auth_version") or -1) != cfg["version"]:
        return False
    if user.get("method") == "google":
        email = str(user.get("email") or "").lower()
        return bool(email) and email in cfg["allowed_emails"]
    return bool(cfg["password_hash"])


def _auth_session_payload() -> dict:
    required = bool(app.config.get("AUTH_REQUIRED", True))
    with connect_db() as db:
        cfg = _auth_config(db)
    user = dict(session.get("auth_user") or {}) if required else {}
    return {
        "required": required,
        "configured": _auth_configured(cfg),
        "google_ready": _auth_google_ready(cfg),
        "password_set": bool(cfg["password_hash"]),
        "method": user.get("method", ""),
        "email": user.get("email", ""),
        # Mode démo : instance fictive, lecture seule, connexion invitée.
        "demo": _demo_mode(),
        "read_only": _demo_mode(),
        # Multi-clients : rôle de la session (« super-admin » ou « gestionnaire »).
        "role": str(session.get("auth_role") or ""),
        "multi": _multi_mode(),
    }


def _request_allowed_origins() -> set[str]:
    """Hôtes d’origine acceptés pour une modification (contrôle CSRF).

    Derrière un proxy inversé qui réécrit l’en-tête Host (Synology : localhost:5055), l’origine
    envoyée par le navigateur est celle de l’adresse publique : on la reconnaît via l’adresse
    publique configurée (GESTIMENAGE_BASE_URL) ou X-Forwarded-Host quand le proxy est de confiance.
    """
    hosts: set[str] = set()
    if request.host:
        hosts.add(request.host.lower())
    base = os.environ.get("GESTIMENAGE_BASE_URL", "").strip().rstrip("/")
    if base:
        netloc = urlparse(base).netloc.lower()
        if netloc:
            hosts.add(netloc)
    if app.config.get("TRUST_PROXY"):
        forwarded_host = request.headers.get("X-Forwarded-Host", "").split(",")[0].strip().lower()
        if forwarded_host:
            hosts.add(forwarded_host)
    return hosts


def _google_redirect_uri() -> str:
    base = os.environ.get("GESTIMENAGE_BASE_URL", "").strip().rstrip("/")
    if base:
        return f"{base}/auth/google/callback"
    try:
        return url_for("auth_google_callback", _external=True)
    except RuntimeError:
        return "/auth/google/callback"


def _auth_payload(db: sqlite3.Connection) -> dict:
    cfg = _auth_config(db)
    return {
        "required": bool(app.config.get("AUTH_REQUIRED", True)),
        "configured": _auth_configured(cfg) or _multi_mode(),
        # Multi-clients : le mot de passe du gestionnaire vit dans l’annuaire,
        # pas dans la base de l’espace (celle-ci ne porte que la connexion Google).
        "password_set": bool(cfg["password_hash"]) or _multi_mode(),
        "password_min_length": AUTH_PASSWORD_MIN_LENGTH,
        "google_client_id": cfg["google_client_id"],
        "google_client_secret_set": bool(cfg["google_client_secret"]),
        "google_ready": _auth_google_ready(cfg),
        "google_redirect_uri": _google_redirect_uri(),
        "allowed_emails": cfg["allowed_emails"],
    }


def _auth_client_key() -> str:
    return request.remote_addr or "local"


def _auth_rate_limited() -> bool:
    now = time.time()
    key = _auth_client_key()
    attempts = [stamp for stamp in _auth_failures.get(key, []) if now - stamp < AUTH_FAILURE_WINDOW_SECONDS]
    if attempts:
        _auth_failures[key] = attempts
    else:
        _auth_failures.pop(key, None)
    return len(attempts) >= AUTH_MAX_FAILED_ATTEMPTS


def _auth_record_failure() -> None:
    _auth_failures.setdefault(_auth_client_key(), []).append(time.time())


def _auth_clear_failures() -> None:
    _auth_failures.pop(_auth_client_key(), None)


def _safe_next(value: object) -> str:
    """N’accepte qu’un chemin local (pas de redirection vers un autre site)."""
    target = str(value or "").strip()
    if not target.startswith("/") or target.startswith("//") or "\\" in target or "@" in target:
        return "/"
    if target.startswith(("/auth/", "/api/auth", "/login")):
        return "/"
    return target


def _auth_form_csrf_ok() -> bool:
    sent = request.form.get("csrf_token", "") or request.headers.get("X-Gesti-CSRF", "")
    expected = session.get("csrf_token") or ""
    return bool(sent and expected and hmac.compare_digest(str(sent), str(expected)))


def _login_error(code: str, next_target: str = "/"):
    params = {"error": code}
    if next_target and next_target != "/":
        params["next"] = next_target
    return redirect(url_for("login_page") + "?" + urlencode(params))


@app.before_request
def _auth_guard():
    # Cookie de session « Secure » dès que la requête arrive en HTTPS (direct ou via le proxy
    # inversé). On suit la requête courante — et non un drapeau global — pour qu’un accès local
    # en HTTP continue de fonctionner après une visite en HTTPS.
    forwarded_proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
    secure_request = request.is_secure or forwarded_proto == "https"
    if app.config.get("TRUST_PROXY"):
        secure_request = request.is_secure
    forced_secure = os.environ.get("GESTIMENAGE_SECURE_COOKIES", "").strip().lower() in ("1", "true", "on")
    app.config["SESSION_COOKIE_SECURE"] = forced_secure or secure_request
    # Mode démo : tout est en lecture seule. Seules les pages et l’API de lecture répondent ;
    # l’invité ne peut ni créer, ni modifier, ni supprimer, ni importer, ni envoyer.
    # Seules la connexion invitée et la déconnexion traversent cette garde.
    if _demo_mode() and request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.endpoint in ("auth_demo", "auth_logout", "bank_import_preview",
                                "entretien_restore_test",
                                "milow.milow_ask", "milow.milow_export_pdf"):
            return None
        if request.path.startswith("/api/"):
            return jsonify(error=DEMO_READONLY_MESSAGE, demo_readonly=True), 403
        return redirect(url_for("login_page") + "?" + urlencode({"error": "demo_readonly"}))
    if not app.config.get("AUTH_REQUIRED", True):
        return None
    if request.endpoint in AUTH_PUBLIC_ENDPOINTS:
        return None
    # PWA : seul ce fichier d'interface public est servi avant connexion
    # (enregistrement du service worker depuis l'écran de connexion).
    # Tout autre statique, app.css compris, reste protégé.
    if request.endpoint == "static" and (request.view_args or {}).get("filename") == "js/pwa.js":
        return None
    with connect_db() as db:
        logged_in = _auth_session_valid(db)
    if not logged_in:
        if request.path.startswith("/api/"):
            return jsonify(error="Connexion requise.", auth_required=True), 401
        target = request.path if request.method == "GET" else "/"
        if target and target != "/":
            return redirect(url_for("login_page") + "?" + urlencode({"next": target}))
        return redirect(url_for("login_page"))
    if _multi_mode():
        # ⚠️ DEUX MONDES SÉPARÉS : l’administration de l’éditeur, et les espaces
        # des clients. Un gestionnaire n’atteint jamais /admin ; un super-admin
        # sans espace sélectionné ne peut pas ouvrir l’application d’un client.
        role = str(session.get("auth_role") or "")
        chemin = request.path
        zone_admin = chemin.startswith("/admin") or chemin.startswith("/api/admin")
        if role == tenancy.ROLE_SUPER_ADMIN:
            if not zone_admin and request.endpoint != "static" and not session.get("tenant"):
                if chemin.startswith("/api/"):
                    return jsonify(error="Aucun espace sélectionné : passez par l’administration."), 403
                return redirect("/admin")
        elif zone_admin:
            if chemin.startswith("/api/"):
                return jsonify(error="Réservé à l’administrateur de l’installation."), 403
            return redirect("/")
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("Origin", "").strip()
        if origin:
            origin_host = urlparse(origin).netloc.lower()
            if not origin_host or origin_host not in _request_allowed_origins():
                return jsonify(error="Origine non autorisée."), 403
        sent = request.headers.get("X-Gesti-CSRF", "") or request.form.get("csrf_token", "")
        expected = session.get("csrf_token") or ""
        if not sent or not expected or not hmac.compare_digest(str(sent), str(expected)):
            return jsonify(error="Jeton de sécurité invalide. Rechargez la page."), 403
    return None


@app.before_request
def _backup_tick_guard():
    """Sauvegarde automatique : vérifiée au fil des requêtes (au plus toutes les 5 minutes).

    Enregistrée après la garde d’authentification : elle ne s’exécute que sur une
    requête autorisée. Le mode démo est ignoré (base fictive en lecture seule).
    """
    _backup_auto_tick()


@app.get("/login")
def login_page():
    next_target = _safe_next(request.args.get("next"))
    with connect_db() as db:
        cfg = _auth_config(db)
        configured = _auth_configured(cfg)
        if _auth_session_valid(db):
            return redirect(next_target)
    error_code = clean_text(request.args.get("error"), 40)
    if _multi_mode():
        return render_template(
            "login.html",
            csrf_token=_csrf_token(),
            demo_mode=False,
            prod_url="",
            demo_url=DEMO_URL,
            setup_mode=False,
            # En multi-clients, Google se règle PAR ESPACE : l’écran de connexion
            # ne peut pas savoir lequel avant de connaître l’adresse saisie.
            google_enabled=False,
            google_possible=True,
            password_enabled=True,
            multi=True,
            demande_form=request.args.get("demande") == "1",
            demande_envoyee=request.args.get("envoye") == "1",
            error_message=AUTH_ERROR_MESSAGES.get(error_code, ""),
            next=next_target,
        )
    return render_template(
        "login.html",
        csrf_token=_csrf_token(),
        # En mode démo, l’écran de connexion est celui de l’invité (pas de mot de passe à créer).
        demo_mode=_demo_mode(),
        # Lien facultatif vers l’instance réelle : la connexion « gestionnaire » (mot de passe,
        # Google) se fait sur l’instance de production, jamais sur la démonstration.
        prod_url=DEMO_PROD_URL if _demo_mode() else "",
        # Lien facultatif vers la démonstration publique, depuis l’instance réelle.
        demo_url=DEMO_URL if not _demo_mode() else "",
        setup_mode=(not configured) and not _demo_mode(),
        google_enabled=_auth_google_ready(cfg) and not _demo_mode(),
        password_enabled=bool(cfg["password_hash"]) and not _demo_mode(),
        error_message=AUTH_ERROR_MESSAGES.get(error_code, ""),
        next=next_target,
    )


@app.post("/auth/setup")
def auth_setup():
    """Première configuration : code de sécurité du serveur + mot de passe (12 caractères min.)."""
    if _multi_mode():
        # En multi-clients, les comptes sont créés dans l’annuaire (éditeur) :
        # il n’y a pas de « première configuration » à faire depuis cet écran.
        return _login_error("configured")
    with connect_db() as db:
        cfg = _auth_config(db)
        if _auth_configured(cfg):
            return _login_error("configured")
    next_target = _safe_next(request.form.get("next"))
    if _auth_rate_limited():
        return _login_error("rate", next_target)
    if not _auth_form_csrf_ok():
        return _login_error("csrf", next_target)
    code = clean_text(request.form.get("setup_code"), 80).upper()
    password = str(request.form.get("password") or "")
    confirm = str(request.form.get("confirm_password") or "")
    if not code or not hmac.compare_digest(code, _auth_setup_code().upper()):
        _auth_record_failure()
        return _login_error("setup_code", next_target)
    if len(password) < AUTH_PASSWORD_MIN_LENGTH:
        return _login_error("password_short", next_target)
    if password != confirm:
        return _login_error("password_match", next_target)
    with connect_db() as db:
        current = _auth_config(db)
        version = current["version"] + 1
        _set_auth_config(db, {**current, "password_hash": generate_password_hash(password, method="scrypt"), "version": version})
    _auth_clear_failures()
    _auth_login_user("password", "Gestionnaire", version)
    return redirect(next_target)


def _multi_login(compte: dict, method: str) -> None:
    """Ouvre la session d’un compte de l’annuaire (multi-clients).

    ⚠️ LA CLÉ D’ESPACE EST INSCRITE DANS LA SESSION SIGNÉE au moment de la
    connexion : elle ne sera jamais lue depuis la requête.
    """
    jeton = tenancy.session_creer(
        int(compte["id"]), request.headers.get("User-Agent", "")[:200], request.remote_addr or "")
    _auth_login_user(method, str(compte["email"]))
    session["auth_role"] = str(compte["role"])
    session["auth_sid"] = jeton
    if compte["role"] == tenancy.ROLE_GESTIONNAIRE:
        session["tenant"] = str(compte.get("societe_cle") or "")
    else:
        session["tenant"] = ""
    tenancy.compte_toucher_acces(int(compte["id"]))


@app.post("/auth/login")
def auth_login():
    next_target = _safe_next(request.form.get("next"))
    if _auth_rate_limited():
        return _login_error("rate", next_target)
    if not _auth_form_csrf_ok():
        return _login_error("csrf", next_target)
    password = str(request.form.get("password") or "")
    if _multi_mode():
        email = tenancy.normaliser_email(request.form.get("email"))
        compte_annuaire = tenancy.compte_par_email(email)
        if not compte_annuaire or not int(compte_annuaire.get("actif") or 0) \
                or not tenancy.compte_verifier_mot_de_passe(compte_annuaire, password):
            _auth_record_failure()
            return _login_error("password", next_target)
        if compte_annuaire["role"] == tenancy.ROLE_GESTIONNAIRE:
            societe = tenancy.societe(compte_annuaire.get("societe_cle") or "")
            if not societe or societe.get("statut") != tenancy.STATUT_ESPACE_ACTIF:
                _auth_record_failure()
                return _login_error("suspendu", next_target)
        _auth_clear_failures()
        _multi_login(compte_annuaire, "password")
        if compte_annuaire["role"] == tenancy.ROLE_SUPER_ADMIN:
            return redirect("/admin")
        return redirect(next_target)
    with connect_db() as db:
        cfg = _auth_config(db)
    if not cfg["password_hash"]:
        return _login_error("google_config", next_target)
    if not check_password_hash(cfg["password_hash"], password):
        _auth_record_failure()
        return _login_error("password", next_target)
    _auth_clear_failures()
    _auth_login_user("password", "Gestionnaire", cfg["version"])
    return redirect(next_target)


@app.post("/auth/demande")
def auth_demande():
    """Demande d’espace déposée depuis l’écran de connexion.

    ⚠️ ELLE N’OUVRE AUCUN ACCÈS : c’est une demande, pas un compte. L’éditeur
    l’accepte ou la refuse depuis l’administration.
    """
    if not _multi_mode():
        return _login_error("demo_disabled")
    if _auth_rate_limited():
        return redirect(url_for("login_page") + "?" + urlencode({"demande": "1", "error": "rate"}))
    if not _auth_form_csrf_ok():
        return redirect(url_for("login_page") + "?" + urlencode({"demande": "1", "error": "csrf"}))
    try:
        tenancy.demande_creer(
            request.form.get("email"), request.form.get("nom"),
            request.form.get("foyer"), request.form.get("message"))
    except tenancy.ErreurAnnuaire as exc:
        code = "demande_deja" if "déjà" in str(exc) else "demande_invalide"
        return redirect(url_for("login_page") + "?" + urlencode({"demande": "1", "error": code}))
    return redirect(url_for("login_page") + "?" + urlencode({"demande": "1", "envoye": "1"}))


@app.post("/auth/demo")
def auth_demo():
    """Connexion de démonstration (« Ghest ») : consultation seule de la base fictive, sans mot de passe."""
    next_target = _safe_next(request.form.get("next"))
    if not _demo_mode():
        return _login_error("demo_disabled", next_target)
    if not _auth_form_csrf_ok():
        return _login_error("csrf", next_target)
    _auth_login_user("demo", "Ghest")
    return redirect(next_target)


@app.post("/auth/logout")
def auth_logout():
    if app.config.get("AUTH_REQUIRED", True) and session.get("auth_user"):
        sent = request.headers.get("X-Gesti-CSRF", "") or request.form.get("csrf_token", "")
        expected = session.get("csrf_token") or ""
        if not sent or not expected or not hmac.compare_digest(str(sent), str(expected)):
            return jsonify(error="Jeton de sécurité invalide."), 403
    if _multi_mode():
        # Le jeton du registre est révoqué : la session ne pourra plus resservir.
        tenancy.session_revoquer(str(session.get("auth_sid") or ""))
    session.clear()
    return redirect(url_for("login_page"))


@app.get("/auth/google/start")
def auth_google_start():
    """Départ du flux Google : état + PKCE (S256), stockés dans la session.

    En multi-clients, Google se règle PAR ESPACE : l’adresse saisie désigne
    l’espace, dont on lit la configuration (client ID, client secret, adresses
    autorisées) dans SA base.
    """
    next_target = _safe_next(request.args.get("next"))
    cle_google = ""
    if _multi_mode():
        email = tenancy.normaliser_email(request.args.get("email"))
        compte_annuaire = tenancy.compte_par_email(email)
        societe = tenancy.societe(compte_annuaire.get("societe_cle") or "") if compte_annuaire else None
        if (not compte_annuaire or not int(compte_annuaire.get("actif") or 0)
                or not societe or societe.get("statut") != tenancy.STATUT_ESPACE_ACTIF):
            return _login_error("google_espace", next_target)
        cle_google = str(compte_annuaire.get("societe_cle") or "")
        with _tenant_context(cle_google):
            with connect_db() as db:
                cfg = _auth_config(db)
        if not _auth_google_ready(cfg):
            return _login_error("google_non_configure", next_target)
    else:
        with connect_db() as db:
            cfg = _auth_config(db)
    if not _auth_google_ready(cfg):
        return _login_error("google_config", next_target)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    session["google_oauth"] = {"state": state, "verifier": verifier, "next": next_target,
                               "tenant": cle_google}
    params = {
        "client_id": cfg["google_client_id"],
        "redirect_uri": _google_redirect_uri(),
        "response_type": "code",
        "scope": GOOGLE_SCOPE,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
        "access_type": "online",
    }
    return redirect(f"{GOOGLE_AUTH_URL}?{urlencode(params)}")


@app.get("/auth/google/callback")
def auth_google_callback():
    """Retour de Google : vérifie l’état, échange le code, contrôle l’adresse autorisée."""
    stored = session.pop("google_oauth", None)
    stored = stored if isinstance(stored, dict) else {}
    next_target = _safe_next(stored.get("next"))
    if request.args.get("error"):
        return _login_error("google_denied", next_target)
    state = request.args.get("state", "")
    code = request.args.get("code", "")
    if not stored or not state or not code or not hmac.compare_digest(str(state), str(stored.get("state") or "")):
        return _login_error("google_state", next_target)
    cle_google = str(stored.get("tenant") or "") if _multi_mode() else ""
    if _multi_mode() and not tenancy.cle_valide(cle_google):
        return _login_error("google_state", next_target)
    if _multi_mode():
        with _tenant_context(cle_google):
            with connect_db() as db:
                cfg = _auth_config(db)
    else:
        with connect_db() as db:
            cfg = _auth_config(db)
    if not _auth_google_ready(cfg):
        return _login_error("google_config", next_target)
    try:
        token_response = requests.post(GOOGLE_TOKEN_URL, data={
            "code": code,
            "client_id": cfg["google_client_id"],
            "client_secret": cfg["google_client_secret"],
            "redirect_uri": _google_redirect_uri(),
            "grant_type": "authorization_code",
            "code_verifier": stored.get("verifier") or "",
        }, timeout=15)
        token_response.raise_for_status()
        access_token = (token_response.json() or {}).get("access_token") or ""
        if not access_token:
            raise ValueError("Jeton d’accès absent.")
        info_response = requests.get(
            GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}, timeout=15
        )
        info_response.raise_for_status()
        info = info_response.json() or {}
    except Exception:
        return _login_error("google_failed", next_target)
    email = str(info.get("email") or "").strip().lower()
    verified = info.get("email_verified")
    if verified not in (True, "true", "True", 1):
        return _login_error("google_unverified", next_target)
    if not email or email not in cfg["allowed_emails"]:
        return _login_error("not_allowed", next_target)
    if _multi_mode():
        # L’adresse vérifiée doit être un compte actif DE CET ESPACE.
        compte_annuaire = tenancy.compte_par_email(email)
        societe = tenancy.societe(cle_google)
        if (not compte_annuaire or not int(compte_annuaire.get("actif") or 0)
                or not societe or societe.get("statut") != tenancy.STATUT_ESPACE_ACTIF
                or str(compte_annuaire.get("societe_cle") or "") != cle_google):
            return _login_error("not_allowed", next_target)
        _auth_clear_failures()
        _multi_login(compte_annuaire, "google")
        return redirect(next_target)
    _auth_clear_failures()
    _auth_login_user("google", email, cfg["version"])
    return redirect(next_target)


@app.put("/api/auth/google")
def update_auth_google():
    data = request.get_json(silent=True) or {}
    client_id = clean_text(data.get("client_id"), 200)
    raw_secret = data.get("client_secret")
    raw_emails = data.get("allowed_emails")
    if isinstance(raw_emails, str):
        candidates = [item for item in re.split(r"[\s,;]+", raw_emails) if item.strip()]
    elif isinstance(raw_emails, (list, tuple)):
        candidates = [str(item) for item in raw_emails if str(item or "").strip()]
    else:
        candidates = []
    for candidate in candidates:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", candidate.strip().lower()):
            return jsonify(error=f"Adresse e-mail non valide : {candidate.strip()}."), 400
    with connect_db() as db:
        current = _auth_config(db)
        if not client_id:
            # Client ID vide : la connexion Google est désactivée.
            secret = ""
            allowed: list[str] = []
        else:
            secret = str(raw_secret or "").strip()[:300] or current["google_client_secret"]
            if not secret:
                return jsonify(error="Renseignez le client secret Google (ou videz le client ID pour désactiver Google)."), 400
            allowed = _auth_allowed_emails(candidates)
        _set_auth_config(db, {
            "google_client_id": client_id,
            "google_client_secret": secret,
            "allowed_emails": allowed,
            "password_hash": current["password_hash"],
            "version": current["version"],
        })
        payload = _settings_payload(db)
    return jsonify(payload)


@app.put("/api/auth/password")
def update_auth_password():
    data = request.get_json(silent=True) or {}
    current_password = str(data.get("current_password") or "")
    new_password = str(data.get("new_password") or "")
    confirm = str(data.get("confirm_password", new_password) or "")
    if _multi_mode():
        # En multi-clients, l’empreinte du mot de passe vit dans l’ANNURAIRE
        # (l’annuaire des accès), pas dans la base de l’espace.
        compte_session = tenancy.session_compte(str(session.get("auth_sid") or ""))
        if not compte_session:
            return jsonify(error="Session expirée : reconnectez-vous."), 401
        complet = tenancy.compte_par_email(compte_session["email"])
        if not complet or not tenancy.compte_verifier_mot_de_passe(complet, current_password):
            return jsonify(error="Le mot de passe actuel est incorrect."), 400
        if len(new_password) < AUTH_PASSWORD_MIN_LENGTH:
            return jsonify(error=f"Le nouveau mot de passe doit contenir au moins {AUTH_PASSWORD_MIN_LENGTH} caractères."), 400
        if new_password != confirm:
            return jsonify(error="Les deux mots de passe ne correspondent pas."), 400
        tenancy.compte_maj_mot_de_passe(int(complet["id"]), new_password)
        # Les autres appareils sont déconnectés ; la session en cours reste valide.
        tenancy.sessions_revoquer_compte(int(complet["id"]), sauf_jeton=str(session.get("auth_sid") or ""))
        with connect_db() as db:
            payload = _settings_payload(db)
        return jsonify(payload)
    with connect_db() as db:
        current = _auth_config(db)
        if current["password_hash"] and not check_password_hash(current["password_hash"], current_password):
            return jsonify(error="Le mot de passe actuel est incorrect."), 400
        if len(new_password) < AUTH_PASSWORD_MIN_LENGTH:
            return jsonify(error=f"Le nouveau mot de passe doit contenir au moins {AUTH_PASSWORD_MIN_LENGTH} caractères."), 400
        if new_password != confirm:
            return jsonify(error="Les deux mots de passe ne correspondent pas."), 400
        version = current["version"] + 1
        _set_auth_config(db, {
            "google_client_id": current["google_client_id"],
            "google_client_secret": current["google_client_secret"],
            "allowed_emails": current["allowed_emails"],
            "password_hash": generate_password_hash(new_password, method="scrypt"),
            "version": version,
        })
        # La session en cours reste valide ; toutes les autres sont déconnectées (version incrémentée).
        if session.get("auth_user"):
            session["auth_version"] = version
        payload = _settings_payload(db)
    return jsonify(payload)


def _announce_auth_setup() -> None:
    if not app.config.get("AUTH_REQUIRED", True):
        return
    try:
        with connect_db() as db:
            configured = _auth_configured(_auth_config(db))
    except sqlite3.Error:
        return
    if not configured:
        _auth_setup_code()
        print("[GestiMénage] Connexion non configurée : ouvrez /login et saisissez le code de configuration affiché ci-dessus.", flush=True)


def _demo_prepare() -> None:
    """Prépare l’instance de démonstration : base fictive dédiée, jeu de données à jour, lecture seule.

    Appelée une seule fois au démarrage, juste après `init_db()` :
    1. refuse de travailler sur la base réelle ;
    2. reconstruit le jeu de données si sa version a changé (chaque nouveauté livrée
       arrive ainsi dans la démo) ;
    3. bascule toutes les connexions en lecture seule (`PRAGMA`-free, SQLite `mode=ro`).
    """
    if not _demo_mode():
        return
    real_paths = {(INSTANCE_DIR / "gestimenage.sqlite3").resolve()}
    real_env = os.environ.get("GESTIMENAGE_DB", "").strip()
    if real_env:
        real_paths.add(Path(real_env).resolve())
    if Path(DB_PATH).resolve() in real_paths:
        raise RuntimeError(
            "Mode démo : la base de démonstration ne peut pas être la base réelle. "
            "Réglez GESTIMENAGE_DEMO_DB sur un fichier dédié (la variable GESTIMENAGE_DB est ignorée en mode démo)."
        )
    import demo_data

    with connect_db() as db:
        def _setting(name: str):
            row = db.execute("SELECT value FROM app_settings WHERE key=?", (name,)).fetchone()
            if row is None:
                return None
            try:
                return json.loads(row["value"])
            except (TypeError, ValueError):
                return None

        seeded_version = _setting("demo_seed")
        seeded_date = str(_setting("demo_seed_date") or "")
        members_total = db.execute("SELECT COUNT(*) AS total FROM members").fetchone()["total"]
        # Le jeu de données est construit « autour d’aujourd’hui » (mois en cours, échéances) :
        # il est donc reconstruit le lendemain, pour que la démo reste toujours d’actualité.
        if (seeded_version != demo_data.DEMO_SEED_VERSION or not members_total
                or seeded_date != date.today().isoformat()):
            summary = demo_data.seed_demo(db)
            print(
                f"[GestiMénage] Base démo reconstruite (version {summary['version']}) : "
                f"{summary['members']} membres, {summary['projects']} projets, "
                f"{summary['trips']} voyages, {summary['transactions']} opérations.",
                flush=True,
            )
    # Dernier rempart : SQLite ouvre désormais la base en lecture seule (mode=ro).
    app.config["DB_READONLY"] = True
    print("[GestiMénage] Mode démo actif : consultation seule de la base fictive.", flush=True)


def init_db_all() -> None:
    """Applique les migrations à la base par défaut, ou à chaque espace en multi-clients.

    ⚠️ CHAQUE ESPACE EST ISOLÉ : une base en erreur (droits, disque) est
    signalée et n’empêche pas les autres d’être mises à jour — sinon une seule
    base abîmée bloquerait le démarrage de toute l’installation.
    """
    if _multi_mode():
        for societe in tenancy.societes_lister():
            try:
                with _tenant_context(societe["cle"]):
                    init_db()
            except Exception as exc:
                print(
                    f"[GestiMénage] Migration impossible pour l’espace « {societe['cle']} » : {exc}",
                    flush=True,
                )
        return
    init_db()


def _init_client_db(cle: str) -> None:
    """Crée (ou met à niveau) la base d’un espace qui vient d’être créé."""
    with _tenant_context(cle):
        init_db()


def _module_household_id() -> str:
    """Identifiant du foyer actif pour les tables des modules."""
    if _demo_mode():
        return "demo"
    return _active_tenant() or "default"


def _module_expense_transactions(db: sqlite3.Connection) -> list[dict]:
    """Service cœur (lecture seule) : dépenses du foyer rattachables."""
    rows = db.execute(
        "SELECT id, date, label, origin, member, ABS(amount) AS amount "
        "FROM transactions WHERE kind = 'expense' ORDER BY date DESC, id DESC LIMIT 200"
    ).fetchall()
    return [dict(row) for row in rows]


def _module_expense_transaction(db: sqlite3.Connection, transaction_id: int):
    row = db.execute(
        "SELECT id, date, label, origin, member, ABS(amount) AS amount "
        "FROM transactions WHERE id = ? AND kind = 'expense'",
        (transaction_id,),
    ).fetchone()
    return dict(row) if row else None


def _module_trip_history(db: sqlite3.Connection) -> dict:
    """Service cœur (lecture seule) : historique de la section Voyages.

    Le module Voyages complète cette section sans la remplacer : il peut
    afficher le pont de navigation et associer un de ses voyages à une
    fiche historique existante, sans jamais écrire dans ``trips`` ni
    additionner le dépensé historique à ses propres totaux.
    """
    rows = db.execute(
        """SELECT t.id, t.label, t.destination, t.country, t.start_date,
                  t.end_date, t.status, t.budget, t.spent, t.travelers,
                  t.notes, t.updated_at, t.project_id,
                  p.label AS project_label
           FROM trips t
           LEFT JOIN household_projects p ON p.id = t.project_id
           ORDER BY COALESCE(NULLIF(t.start_date, ''), '9999-12-31') DESC, t.id DESC
           LIMIT 200"""
    ).fetchall()
    return {
        "section_enabled": bool(_sidebar_options(db).get("voyages")),
        "trips": [dict(row) for row in rows],
    }


def _module_transactions(db: sqlite3.Connection) -> list[dict]:
    """Service cœur (lecture seule) : opérations rattachables à un financement."""
    rows = db.execute(
        "SELECT id, date, label, origin, member, kind, ABS(amount) AS amount "
        "FROM transactions ORDER BY date DESC, id DESC LIMIT 300"
    ).fetchall()
    return [dict(row) for row in rows]


def _module_accounts(db: sqlite3.Connection) -> list[dict]:
    """Service cœur (lecture seule) : comptes du foyer, sans solde exposé."""
    rows = db.execute(
        "SELECT id, name, bank, account_type FROM savings_accounts "
        "WHERE active = 1 ORDER BY position, name LIMIT 200"
    ).fetchall()
    return [dict(row) for row in rows]


def _module_create_trip_history(db: sqlite3.Connection, fields: dict) -> dict:
    """Service cœur : crée la fiche Voyages historique d'un nouveau voyage.

    L'option Voyages refondue est l'écran unique, mais la fiche historique
    et son projet lié restent créés par le cœur, avec ses règles de
    synchronisation, pour préserver les données et les automatisations.
    """
    start_date = str(fields.get("start_date") or "")
    end_date = str(fields.get("end_date") or "")
    today = date.today().isoformat()
    if end_date and end_date < today:
        status = "Terminé"
    elif start_date and start_date <= today and (not end_date or end_date >= today):
        status = "En cours"
    else:
        status = "Projet"
    participants = clean_text(fields.get("participants"), 300)
    travelers = max(1, len([part for part in participants.split(",") if part.strip()]))
    trip_fields = _trip_payload(db, {
        "label": fields.get("title"),
        "destination": fields.get("destination"),
        "country": "",
        "member_id": None,
        "trip_type": "Vacances",
        "start_date": start_date,
        "end_date": end_date,
        "budget": fields.get("budget") or 0,
        "spent": 0,
        "travelers": travelers,
        "transport": "",
        "status": status,
        "rating": 0,
        "notes": fields.get("notes") or "",
    })
    columns = ("label", "destination", "country", "member_id", "trip_type", "start_date", "end_date",
               "budget", "spent", "travelers", "transport", "status", "rating", "notes")
    cursor = db.execute(
        f"INSERT INTO trips({', '.join(columns)}) VALUES({', '.join('?' for _ in columns)})",
        tuple(trip_fields[column] for column in columns),
    )
    trip_id = cursor.lastrowid
    project_id = _create_project_for_trip(db, trip_id, trip_fields)
    db.execute("UPDATE trips SET project_id=? WHERE id=?", (project_id, trip_id))
    row = db.execute(
        """SELECT t.id, t.label, t.destination, t.country, t.start_date,
                  t.end_date, t.status, t.budget, t.spent, t.travelers,
                  t.notes, t.updated_at, t.project_id,
                  p.label AS project_label
           FROM trips t LEFT JOIN household_projects p ON p.id = t.project_id
           WHERE t.id = ?""",
        (trip_id,),
    ).fetchone()
    return dict(row)


def _module_leisure_history(db: sqlite3.Connection) -> dict:
    """Service cœur (lecture seule) : historique Loisirs & activités.

    Le module Loisirs refond l'ancienne section en une seule option :
    il reprend ses fiches et leur historique sans écrire dans
    ``leisure_activities`` ni additionner le coût historique à ses
    propres totaux.
    """
    rows = _leisure_rows(db)
    return {
        "section_enabled": bool(_sidebar_options(db).get("loisirs")),
        "activities": rows,
    }


def _module_members(db: sqlite3.Connection) -> list[dict]:
    """Service cœur (lecture seule) : membres actifs du foyer."""
    rows = db.execute(
        "SELECT id, name FROM members WHERE active = 1 ORDER BY position, name LIMIT 100"
    ).fetchall()
    return [dict(row) for row in rows]


def _module_create_leisure_history(db: sqlite3.Connection, fields: dict) -> dict:
    """Service cœur : crée la fiche Loisirs historique d'une activité.

    L'option refondue est l'écran unique, mais la fiche historique
    reste créée par le cœur, avec ses règles, pour préserver les
    données et les automatisations existantes.
    """
    category_map = {
        "sport": "Sport", "culture": "Arts", "musique": "Arts",
        "cours": "Activité extra-scolaire", "club": "Sport",
        "sortie": "Cinéma", "autre": "Autre",
    }
    status_map = {
        "idee": "En pause", "inscrit": "Actif", "en_cours": "Actif",
        "en_pause": "En pause", "termine": "Terminé", "annule": "Résilié",
    }
    leisure_fields = _leisure_payload({
        "label": fields.get("title"),
        "category": category_map.get(fields.get("activity_type"), "Autre"),
        "kind": "Cours" if fields.get("activity_type") == "cours"
                else "Entrée libre" if fields.get("rhythm") == "ponctuel"
                else "Abonnement",
        "member_id": fields.get("member_id"),
        "provider": fields.get("provider") or "",
        "place": fields.get("place") or "",
        "address": "",
        "phone": "",
        "website": "",
        "start_date": fields.get("start_date") or "",
        "end_date": fields.get("end_date") or "",
        "cost": fields.get("cost") or 0,
        "frequency": fields.get("frequency") or (
            "Unique" if fields.get("rhythm") == "ponctuel" else "Mensuel"),
        "budget": fields.get("budget") or 0,
        "category_expense": "Loisirs",
        "status": status_map.get(fields.get("status"), "Actif"),
        "notes": fields.get("comments") or "",
    })
    columns = LEISURE_COLUMNS
    cursor = db.execute(
        f"INSERT INTO leisure_activities({', '.join(columns)}) "
        f"VALUES({', '.join('?' for _ in columns)})",
        tuple(leisure_fields[column] for column in columns),
    )
    record = next(
        (row for row in _leisure_rows(db) if row["id"] == cursor.lastrowid), None
    )
    return record or {"id": cursor.lastrowid}



def _module_project_history(db: sqlite3.Connection) -> dict:
    """Service cœur (lecture seule) : historique Projets.

    Le module Projets refond l'ancienne section en une seule option :
    il reprend ses fiches, étapes, journal de suivi et liens, dont le
    voyage lié, sans écrire dans ``household_projects`` ni additionner
    le dépensé historique à ses propres totaux.
    """
    projects = []
    for row in db.execute(
        """SELECT p.*, m.name AS member_name FROM household_projects p
           LEFT JOIN members m ON m.id = p.member_id
           ORDER BY p.id LIMIT 200"""
    ).fetchall():
        item = dict(row)
        item["budget"] = round(float(item.get("budget") or 0), 2)
        item["spent"] = round(float(item.get("spent") or 0), 2)
        item["steps"] = _project_step_rows(db, item["id"])
        item["events"] = _project_event_rows(db, item["id"])
        item["links"] = _project_link_rows(db, item["id"])
        trip = db.execute(
            "SELECT id, label, destination, status FROM trips WHERE project_id=?",
            (item["id"],),
        ).fetchone()
        item["linked_trip"] = dict(trip) if trip is not None else None
        projects.append(item)
    return {
        "section_enabled": bool(_sidebar_options(db).get("projets")),
        "projects": projects,
    }


def _module_create_project_history(db: sqlite3.Connection, fields: dict) -> dict:
    """Service cœur : crée la fiche Projets historique d'un nouveau projet.

    L'option refondue est l'écran unique, mais la fiche historique
    reste créée par le cœur, avec ses règles, pour préserver les
    données, les automatisations et les liens existants.
    """
    type_map = {
        "maison": "Privé", "jardin": "Privé", "equipement": "Privé",
        "administratif": "Privé", "famille": "Vie / famille", "autre": "Privé",
    }
    status_map = {
        "idee": "À l’étude", "planifie": "À l’étude", "en_cours": "En cours",
        "en_pause": "En pause", "termine": "Réalisé", "annule": "Arrêté",
    }
    project_fields = _project_payload(db, {
        "label": fields.get("title"),
        "category": fields.get("category") or type_map.get(fields.get("project_type"), "Privé"),
        "member_id": fields.get("member_id"),
        "objective": fields.get("objective") or "",
        "budget": fields.get("budget") or 0,
        "spent": 0,
        "priority": fields.get("priority") or "Moyenne",
        "start_date": fields.get("start_date") or "",
        "target_date": fields.get("target_date") or "",
        "status": status_map.get(fields.get("status"), "À l’étude"),
        "notes": fields.get("comments") or "",
    })
    cursor = db.execute(
        "INSERT INTO household_projects(label,category,member_id,objective,budget,spent,priority,start_date,"
        "target_date,overshoot_pct,status,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            project_fields["label"], project_fields["category"], project_fields["member_id"],
            project_fields["objective"], project_fields["budget"], project_fields["spent"],
            project_fields["priority"], project_fields["start_date"], project_fields["target_date"],
            project_fields["overshoot_pct"], project_fields["status"], project_fields["notes"],
        ),
    )
    record = next(
        (row for row in _module_project_history(db)["projects"]
         if row["id"] == cursor.lastrowid), None
    )
    return record or {"id": cursor.lastrowid}


def _module_protection_history(db: sqlite3.Connection) -> dict:
    """Service cœur (lecture seule) : historique Assurances.

    Le module Protection refond l'ancienne section en une seule option :
    compagnies, polices et historique des contrats sont repris sans
    écrire dans les tables du cœur.
    """
    return {
        "section_enabled": bool(_sidebar_options(db).get("assurances")),
        "companies": _insurance_company_rows(db),
        "policies": _insurance_policy_rows(db),
    }


def _module_create_protection_history(db: sqlite3.Connection, kind: str, fields: dict) -> dict:
    """Service cœur : crée la fiche historique d'une compagnie ou police."""
    if kind == "company":
        clean = _insurance_company_payload(fields)
        columns = INSURANCE_COMPANY_COLUMNS
        cursor = db.execute(
            f"INSERT INTO insurance_companies({', '.join(columns)}) "
            f"VALUES({', '.join('?' for _ in columns)})",
            tuple(clean[column] for column in columns),
        )
        return next((row for row in _insurance_company_rows(db)
                     if row["id"] == cursor.lastrowid), {"id": cursor.lastrowid})
    if kind == "policy":
        clean = _insurance_policy_payload(fields)
        columns = INSURANCE_POLICY_COLUMNS
        cursor = db.execute(
            f"INSERT INTO insurance_policies({', '.join(columns)}) "
            f"VALUES({', '.join('?' for _ in columns)})",
            tuple(clean[column] for column in columns),
        )
        return next((row for row in _insurance_policy_rows(db)
                     if row["id"] == cursor.lastrowid), {"id": cursor.lastrowid})
    raise ValueError("Type de fiche Protection inconnu.")


def _module_sante_history(db: sqlite3.Connection) -> dict:
    """Service cœur (lecture seule) : historique Santé.

    Praticiens et ligne du temps médicale sont repris par le module
    sans écrire dans les tables du cœur.
    """
    return {
        "section_enabled": bool(_sidebar_options(db).get("sante")),
        "practitioners": _practitioner_rows(db),
        "records": _health_record_rows(db),
    }


def _module_create_sante_history(db: sqlite3.Connection, kind: str, fields: dict) -> dict:
    """Service cœur : crée la fiche historique d'un praticien ou d'une entrée."""
    if kind == "practitioner":
        clean = _practitioner_payload(fields)
        columns = PRACTITIONER_COLUMNS
        cursor = db.execute(
            f"INSERT INTO health_practitioners({', '.join(columns)}) "
            f"VALUES({', '.join('?' for _ in columns)})",
            tuple(clean[column] for column in columns),
        )
        return next((row for row in _practitioner_rows(db)
                     if row["id"] == cursor.lastrowid), {"id": cursor.lastrowid})
    if kind == "record":
        clean = _health_record_payload(fields)
        columns = HEALTH_RECORD_COLUMNS
        cursor = db.execute(
            f"INSERT INTO health_records({', '.join(columns)}) "
            f"VALUES({', '.join('?' for _ in columns)})",
            tuple(clean[column] for column in columns),
        )
        return next((row for row in _health_record_rows(db)
                     if row["id"] == cursor.lastrowid), {"id": cursor.lastrowid})
    raise ValueError("Type de fiche Santé inconnu.")


def _module_pension_context(db: sqlite3.Connection) -> dict:
    """Service cœur (lecture seule) : contexte du plugin Pension.

    Membres actifs enrichis (net mensuel lissé primes comprises,
    volet Pension léger), train de vie mensuel du foyer depuis les
    opérations (hors transferts, 24 derniers mois), emprunts en
    cours avec restant indicatif et comptes du foyer.
    """
    members = []
    for row in db.execute(
        "SELECT * FROM members WHERE active = 1 ORDER BY position, name LIMIT 100"
    ).fetchall():
        member = dict(row)
        net = float(member.get("salary_net") or 0)
        primes = (
            net * float(member.get("prime_13th") or 0) / 100.0
            + net * float(member.get("prime_holiday") or 0) / 100.0
            + float(member.get("prime_annual") or 0)
        ) / 12.0
        members.append({
            "id": member["id"], "name": member["name"],
            "birth_date": member.get("birth_date") or "",
            "social_status": member.get("social_status") or "",
            "net_monthly": round(net + primes, 2),
            "pension_legal_age": member.get("pension_legal_age") or 0,
            "pension_first_date": member.get("pension_first_date") or "",
            "pension_legal_date": member.get("pension_legal_date") or "",
            "pension_regime": member.get("pension_regime") or "",
            "pension_monthly_amount": member.get("pension_monthly_amount") or 0,
            "pension_complements_monthly": member.get("pension_complements_monthly") or 0,
        })
    monthly = {}
    for row in db.execute(
        "SELECT COALESCE(NULLIF(imputation_month, ''), substr(date, 1, 7)) AS period, "
        "kind, SUM(ABS(amount)) AS total FROM transactions "
        "WHERE kind IN ('income', 'expense') "
        "AND date >= date('now', '-24 months') "
        "GROUP BY period, kind ORDER BY period"
    ).fetchall():
        monthly.setdefault(row["period"], {"income": 0.0, "expense": 0.0})
        monthly[row["period"]][row["kind"]] = round(float(row["total"] or 0), 2)
    periods = sorted(monthly)[-24:]
    loans = []
    today = date.today()
    for row in db.execute(
        "SELECT * FROM loans WHERE active = 1 ORDER BY monthly_payment DESC LIMIT 100"
    ).fetchall():
        loan = dict(row)
        start_text = loan.get("first_payment_date") or loan.get("start_date") or ""
        try:
            start = date.fromisoformat(str(start_text)[:10])
        except ValueError:
            start = None
        duration = int(loan.get("duration_months") or 0)
        elapsed = 0
        if start:
            elapsed = max(0, (today.year - start.year) * 12
                          + (today.month - start.month)
                          + (1 if today.day >= start.day else 0))
        remaining_months = max(0, duration - elapsed) if duration else 0
        end_date = ""
        if start and duration:
            total = start.year * 12 + (start.month - 1) + duration
            end_date = date(total // 12, total % 12 + 1, min(start.day, 28)).isoformat()
        loans.append({
            "id": loan["id"], "label": loan.get("label") or "",
            "lender": loan.get("lender") or "",
            "member_id": loan.get("member_id"),
            "monthly_payment": round(float(loan.get("monthly_payment") or 0), 2),
            "remaining_months": remaining_months,
            "remaining": round(
                float(loan.get("monthly_payment") or 0) * remaining_months
                + float(loan.get("residual_value") or 0), 2),
            "end_date": end_date,
        })
    accounts = [dict(row) for row in db.execute(
        "SELECT id, name, bank, account_type, balance, member_id "
        "FROM savings_accounts WHERE active = 1 ORDER BY position, name LIMIT 200"
    ).fetchall()]
    return {
        "members": members,
        "monthly_incomes": [monthly[p]["income"] for p in periods],
        "monthly_expenses": [monthly[p]["expense"] for p in periods],
        "loans": loans,
        "accounts": accounts,
    }


def _module_current_user() -> dict:
    """Service cœur : identité de session pour l'assistant Milow.

    Compte connecté (e-mail ou « Gestionnaire »), méthode, rôle
    éventuel et libellé du foyer actif. Aucun secret, aucun jeton.
    En démo, identité fictive clairement signalée.
    """
    if _demo_mode():
        return {"email": "demo@gestimenage.local", "method": "demo",
                "role": "visiteur démo", "household_label": "Foyer de démonstration",
                "demo": True}
    user = session.get("auth_user") or {}
    label = ""
    tenant = _active_tenant()
    if tenant and _multi_mode():
        societe = tenancy.societe(tenant)
        label = str((societe or {}).get("nom") or "")
    return {
        "email": str(user.get("email") or ""),
        "method": str(user.get("method") or ""),
        "role": str(session.get("auth_role") or ""),
        "household_label": label,
        "demo": False,
    }


def _module_assistant_context(db: sqlite3.Connection) -> dict:
    """Service cœur (lecture seule) : instantané pour l'assistant Milow.

    Membres actifs, comptes actifs avec soldes, opérations des
    36 derniers mois avec ventilation par catégorie, emprunts actifs
    avec restant indicatif, jour pivot et mois budgétaire courant.
    Aucune écriture, aucun numéro de compte exposé.
    """
    members = [dict(row) for row in db.execute(
        "SELECT id, name, relationship, dependent, active, "
        "marital_status FROM members "
        "WHERE active = 1 ORDER BY position, name LIMIT 100"
    ).fetchall()]
    accounts = [dict(row) for row in db.execute(
        "SELECT id, name, bank, account_type, balance, member_id "
        "FROM savings_accounts WHERE active = 1 "
        "ORDER BY position, name LIMIT 200"
    ).fetchall()]
    allocations = {}
    for row in db.execute(
        "SELECT transaction_id, category, amount FROM allocations "
        "ORDER BY transaction_id, id"
    ).fetchall():
        allocations.setdefault(row["transaction_id"], []).append(
            {"category": row["category"], "amount": round(float(row["amount"] or 0), 2)})
    transactions = []
    for row in db.execute(
        "SELECT id, date, kind, label, origin, member, amount, validated, "
        "imputation_month, account_id, transfer_account_id, pointage_status "
        "FROM transactions "
        "WHERE date >= date('now', '-36 months') "
        "ORDER BY date DESC, id DESC LIMIT 5000"
    ).fetchall():
        item = dict(row)
        item["amount"] = round(float(item.get("amount") or 0), 2)
        item["allocations"] = allocations.get(item["id"], [])
        transactions.append(item)
    loans = []
    today = date.today()
    for row in db.execute(
        "SELECT * FROM loans WHERE active = 1 "
        "ORDER BY monthly_payment DESC LIMIT 100"
    ).fetchall():
        loan = dict(row)
        start_text = loan.get("first_payment_date") or loan.get("start_date") or ""
        try:
            start = date.fromisoformat(str(start_text)[:10])
        except ValueError:
            start = None
        duration = int(loan.get("duration_months") or 0)
        elapsed = 0
        if start:
            elapsed = max(0, (today.year - start.year) * 12
                          + (today.month - start.month)
                          + (1 if today.day >= start.day else 0))
        remaining_months = max(0, duration - elapsed) if duration else 0
        end_date = ""
        if start and duration:
            total = start.year * 12 + (start.month - 1) + duration
            end_date = date(total // 12, total % 12 + 1, min(start.day, 28)).isoformat()
        loans.append({
            "id": loan["id"], "label": loan.get("label") or "",
            "lender": loan.get("lender") or "", "active": 1,
            "monthly_payment": round(float(loan.get("monthly_payment") or 0), 2),
            "remaining_months": remaining_months,
            "remaining": round(
                float(loan.get("monthly_payment") or 0) * remaining_months
                + float(loan.get("residual_value") or 0), 2),
            "end_date": end_date,
        })
    pivot = _pivot_day(db)
    year, month = _budget_current_period(pivot_day=pivot)
    reconciliation = []
    try:
        reconciliation = [_reconciliation(db, account) for account in accounts]
    except Exception:
        reconciliation = []
    return {
        "members": members,
        "accounts": accounts,
        "reconciliation": reconciliation,
        "transactions": transactions,
        "loans": loans,
        "pivot_day": pivot,
        "current_period": f"{year}-{month:02d}",
    }



# ---------------------------------------------------------------------------
# Écriture confirmée Milow (§7.7 audit) : services du cœur.
#
# Milow ne prépare que des propositions structurées du périmètre sûr
# v1 (opération simple, plan d'entretien fait, note ou échéance).
# L'écriture, après confirmation explicite sur la carte, passe par
# ces services — mêmes validations que l'interface (compte des
# opérations, catégories fermées par sens, pivot et statut « à
# valider », plans et checklist des modules activés) — jamais par
# une écriture directe du plugin dans les tables du cœur. Chaque
# écriture et chaque annulation est journalisée dans le journal
# d'audit du Lot 1, origine « milow », dans la même transaction.
# Jamais de suppression d'une donnée existante, jamais de
# modification de solde, jamais de transfert : hors périmètre v1.
# L'annulation ne retire que l'enregistrement créé par la
# proposition confirmée, s'il est inchangé depuis.
# ---------------------------------------------------------------------------

_MILOW_PLAN_MODULES = ("entretien_maison", "entretien_vehicule",
                       "jardin", "appareils")


def _module_assistant_write_options(db: sqlite3.Connection) -> dict:
    """Options de proposition pour Milow, modules activés seulement."""
    household_id = _module_household_id()
    members = [dict(row) for row in db.execute(
        "SELECT id, name FROM members WHERE active = 1 "
        "ORDER BY position, name LIMIT 100").fetchall()]
    accounts = [
        {"id": account["id"], "name": account["name"],
         "member_name": account.get("member_name") or ""}
        for account in _transaction_accounts(db)]
    plans = []
    try:
        import plans_entretien as _plans
        _plans.init_schema(db)
        for module_id in _MILOW_PLAN_MODULES:
            if not _module_enabled(db, module_id):
                continue
            for plan in _plans.list_items(
                    db, household_id, module_id, "plans"):
                if not plan.get("active", 1):
                    continue
                plans.append({
                    "id": plan["id"], "module_id": module_id,
                    "module_label": _plans.LABELS[module_id],
                    "label": plan.get("label") or "",
                    "target": plan.get("target") or "",
                    "provider": plan.get("provider") or "",
                    "estimated_cost": round(
                        float(plan.get("estimated_cost") or 0), 2),
                })
    except Exception:
        plans = []
    recent = [dict(row) for row in db.execute(
        "SELECT date, kind, label, amount FROM transactions "
        "WHERE date >= date('now', '-62 days') "
        "ORDER BY date DESC, id DESC LIMIT 300").fetchall()]
    return {
        "categories": _operation_categories(db),
        "accounts": accounts,
        "default_account_id": _default_transaction_account_id(db),
        "members": members,
        "plans": plans,
        "pilotage_enabled": _module_enabled(db, "pilotage"),
        "pivot_day": _pivot_day(db),
        "recent_operations": recent,
    }


def _milow_write_date(value: object, label: str = "date") -> str:
    text = clean_text(value, 10)
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"La {label} n'est pas valide.")
    if not 1900 <= parsed.year <= 2200:
        raise ValueError(f"La {label} n'est pas valide.")
    return parsed.isoformat()


def _module_assistant_apply_write(db: sqlite3.Connection,
                                  write: dict) -> dict:
    """Applique une proposition confirmée, journalisée, annulable.

    Lève ValueError avec un message présentable si la proposition
    corrigée sur la carte sort du périmètre ou des validations de
    l'interface. Ne committe pas : l'appelant committe proposition
    et écriture ensemble.
    """
    if _demo_mode():
        raise ValueError(
            "Mode démo : aucune écriture réelle n'est enregistrée.")
    write = dict(write or {})
    write_type = write.get("type")
    household_id = _module_household_id()
    proposal_id = write.get("proposal_id")

    if write_type == "operation":
        kind = write.get("kind")
        if kind not in ("income", "expense"):
            raise ValueError(
                "Milow ne prépare que des recettes et dépenses "
                "simples, jamais de transfert.")
        label = clean_text(write.get("label"))
        if not label:
            raise ValueError("Donnez un libellé à l'opération.")
        try:
            amount = round(abs(float(write.get("amount"))), 2)
        except (TypeError, ValueError):
            raise ValueError("Le montant n'est pas valide.")
        if not 0 < amount < 100_000_000:
            raise ValueError("Le montant n'est pas valide.")
        date_value = _milow_write_date(write.get("date"))
        category = clean_text(write.get("category")) or "À classer"
        known = _operation_categories(db).get(kind) or []
        if category != "À classer" and category not in known:
            raise ValueError(
                f"La catégorie « {category} » n'existe pas pour "
                f"les {'dépenses' if kind == 'expense' else 'recettes'} "
                f"de ce foyer : choisissez-en une de la liste.")
        member = clean_text(write.get("member"))
        if member:
            names = {row["name"] for row in db.execute(
                "SELECT name FROM members WHERE active = 1")}
            if member not in names:
                raise ValueError(
                    "Le membre choisi n'est pas un membre actif "
                    "du foyer.")
        account_id = _resolve_transaction_account(
            db, {"account_id": write.get("account_id")})
        imputation_month = _imputation_month(
            date_value, _pivot_day(db), False)
        validated_value = _transaction_starts_pending(
            db, imputation_month, 0)
        cursor = db.execute(
            "INSERT INTO transactions(date, kind, label, origin, "
            "member, amount, notes, account_id, validated, "
            "imputation_month, next_month) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
            (date_value, kind, label, clean_text(write.get("origin")),
             member, amount, clean_text(write.get("notes"), 500),
             account_id, validated_value, imputation_month))
        db.execute(
            "INSERT INTO allocations(transaction_id, category, amount) "
            "VALUES(?, ?, ?)", (cursor.lastrowid, category, amount))
        saved = db.execute(
            "SELECT * FROM transactions WHERE id=?",
            (cursor.lastrowid,)).fetchone()
        _audit(db, "operations", "creation", "operation",
               saved["id"], saved["label"],
               after={**_audit_summary(saved, _TX_AUDIT_FIELDS),
                      "allocations": [{"category": category,
                                       "amount": amount}],
                      "via": "milow", "proposal_id": proposal_id},
               origin="milow")
        account_name = ""
        if account_id is not None:
            row = db.execute(
                "SELECT name FROM savings_accounts WHERE id=?",
                (account_id,)).fetchone()
            account_name = row["name"] if row else ""
        return {"type": "operation", "id": saved["id"],
                "label": label, "kind": kind, "amount": amount,
                "date": date_value, "category": category,
                "member": member, "account_id": account_id,
                "account_name": account_name,
                "imputation_month": imputation_month,
                "validated": validated_value}

    if write_type == "plan_fait":
        module_id = clean_text(write.get("module_id"), 40)
        if module_id not in _MILOW_PLAN_MODULES \
                or not _module_enabled(db, module_id):
            raise ValueError(
                "Ce module d'entretien n'est pas activé pour ce "
                "foyer : le plan ne peut pas être marqué fait.")
        try:
            plan_id = int(write.get("plan_id"))
        except (TypeError, ValueError):
            raise ValueError("Plan d'entretien introuvable.")
        date_value = _milow_write_date(
            write.get("date"), "date de réalisation")
        try:
            cost = round(abs(float(write.get("cost") or 0)), 2)
        except (TypeError, ValueError):
            raise ValueError("Le coût n'est pas valide.")
        import plans_entretien as _plans
        item = _plans.mark_done(db, household_id, module_id, plan_id, {
            "date": date_value, "cost": cost,
            "provider": clean_text(write.get("provider")),
            "notes": clean_text(write.get("notes"), 500),
        })
        _audit(db, module_id, "creation", "realisations",
               item["id"], item.get("plan_label") or "",
               after={"plan_id": plan_id, "date": date_value,
                      "cost": cost, "via": "milow",
                      "proposal_id": proposal_id},
               origin="milow")
        return {"type": "plan_fait", "id": item["id"],
                "module_id": module_id, "plan_id": plan_id,
                "plan_label": item.get("plan_label") or
                clean_text(write.get("plan_label")),
                "date": date_value, "cost": cost}

    if write_type == "note_echeance":
        if not _module_enabled(db, "pilotage"):
            raise ValueError(
                "Le Pilotage n'est pas activé pour ce foyer : la "
                "note ou l'échéance ne peut pas être ajoutée.")
        title = clean_text(write.get("title"), 200)
        if not title:
            raise ValueError("Donnez un titre à la note.")
        due_date = clean_text(write.get("due_date"), 10)
        if due_date:
            due_date = _milow_write_date(due_date, "échéance")
        year, month = _current_period(db)
        item = transversal.add_manual_item(
            db, household_id, title,
            clean_text(write.get("detail"), 500), due_date,
            period_key=f"{year}-{month:02d}")
        _audit(db, "pilotage", "creation", "checklist", item["id"],
               item["title"],
               after={"due_date": due_date, "via": "milow",
                      "proposal_id": proposal_id},
               origin="milow")
        return {"type": "note_echeance", "id": item["id"],
                "title": title, "due_date": due_date}

    raise ValueError(
        "Cette écriture est hors du périmètre confirmé de Milow "
        "(opération simple, plan d'entretien fait, note ou échéance).")


def _module_assistant_undo_write(db: sqlite3.Connection, write: dict,
                                 result: dict) -> dict:
    """Annule l'écriture créée par une proposition, tracée.

    Ne retire que l'enregistrement créé par la proposition, et
    seulement s'il est inchangé depuis (sinon, refus explicite :
    la correction se fait dans l'écran concerné). Aucun solde de
    compte n'est touché : les opérations simples n'en modifient
    pas, seuls les transferts le font et ils sont hors périmètre.
    """
    if _demo_mode():
        raise ValueError(
            "Mode démo : aucune écriture réelle à annuler.")
    write = dict(write or {})
    result = dict(result or {})
    household_id = _module_household_id()
    proposal_id = write.get("proposal_id")
    write_type = result.get("type") or write.get("type")

    if write_type == "operation":
        row = db.execute(
            "SELECT * FROM transactions WHERE id=?",
            (result.get("id"),)).fetchone()
        if row is None:
            raise ValueError("Opération déjà absente : rien à annuler.")
        if _pointage_status(row) == "rapprochee":
            raise ValueError(
                "Opération rapprochée depuis : elle est incluse "
                "dans un jalon de solde confirmé, l'annulation "
                "se fait dans Comptes → Rapprochement.")
        if row["kind"] != result.get("kind") \
                or row["label"] != result.get("label") \
                or round(float(row["amount"] or 0), 2) \
                != round(float(result.get("amount") or 0), 2) \
                or row["date"] != result.get("date"):
            raise ValueError(
                "L'opération a été modifiée depuis sa création "
                "par Milow : annulez-la dans l'écran Opérations.")
        before = _audit_summary(row, _TX_AUDIT_FIELDS)
        db.execute("DELETE FROM allocations WHERE transaction_id=?",
                   (row["id"],))
        db.execute("DELETE FROM transactions WHERE id=?", (row["id"],))
        _audit(db, "operations", "annulation", "operation",
               row["id"], row["label"], before=before,
               after={"via": "milow", "proposal_id": proposal_id},
               origin="milow")
        return {"type": "operation", "id": row["id"],
                "label": row["label"]}

    if write_type == "plan_fait":
        module_id = clean_text(result.get("module_id"), 40)
        if module_id not in _MILOW_PLAN_MODULES:
            raise ValueError("Réalisation introuvable.")
        table = f"{module_id}_realisations"
        row = db.execute(
            f"SELECT * FROM {table} WHERE id=? AND household_id=?",
            (result.get("id"), household_id)).fetchone()
        if row is None:
            raise ValueError("Réalisation déjà absente : rien à annuler.")
        if int(row["plan_id"] or 0) != int(result.get("plan_id") or 0) \
                or row["date"] != result.get("date"):
            raise ValueError(
                "La réalisation a été modifiée depuis : corrigez-la "
                "dans l'écran du plan.")
        db.execute(
            f"DELETE FROM {table} WHERE id=? AND household_id=?",
            (row["id"], household_id))
        _audit(db, module_id, "annulation", "realisations",
               row["id"], result.get("plan_label") or "",
               before={"plan_id": row["plan_id"], "date": row["date"],
                       "cost": row["cost"]},
               after={"via": "milow", "proposal_id": proposal_id},
               origin="milow")
        return {"type": "plan_fait", "id": row["id"],
                "plan_label": result.get("plan_label") or ""}

    if write_type == "note_echeance":
        row = db.execute(
            "SELECT * FROM transversal_checklist_items "
            "WHERE id=? AND household_id=?",
            (result.get("id"), household_id)).fetchone()
        if row is None:
            raise ValueError("Note déjà absente : rien à annuler.")
        if not row["manual"] or row["title"] != result.get("title"):
            raise ValueError(
                "L'élément a été modifié depuis : gérez-le dans "
                "le Pilotage.")
        transversal.delete_manual_item(
            db, household_id, int(result["id"]))
        _audit(db, "pilotage", "annulation", "checklist",
               result["id"], row["title"],
               before={"due_date": row["due_date"]},
               after={"via": "milow", "proposal_id": proposal_id},
               origin="milow")
        return {"type": "note_echeance", "id": result["id"],
                "title": row["title"]}

    raise ValueError("Annulation hors du périmètre confirmé de Milow.")


# Modules internes en liste blanche (voir plugins/__init__.py et docs/MODULES.md).
# Un module qui échoue à se charger est signalé et n'empêche pas le démarrage.
plugins.register_modules(app, plugins.ModuleContext(
    connect_db=connect_db,
    clean_text=clean_text,
    module_enabled=_module_enabled,
    household_id=_module_household_id,
    demo_mode=_demo_mode,
    csrf_token=_csrf_token,
    list_expense_transactions=_module_expense_transactions,
    get_expense_transaction=_module_expense_transaction,
    list_trip_history=_module_trip_history,
    create_trip_history=_module_create_trip_history,
    list_transactions=_module_transactions,
    list_accounts=_module_accounts,
    list_leisure_history=_module_leisure_history,
    create_leisure_history=_module_create_leisure_history,
    list_members=_module_members,
    list_project_history=_module_project_history,
    create_project_history=_module_create_project_history,
    list_protection_history=_module_protection_history,
    create_protection_history=_module_create_protection_history,
    list_sante_history=_module_sante_history,
    create_sante_history=_module_create_sante_history,
    list_pension_context=_module_pension_context,
    list_assistant_context=_module_assistant_context,
    assistant_write_options=_module_assistant_write_options,
    assistant_apply_write=_module_assistant_apply_write,
    assistant_undo_write=_module_assistant_undo_write,
    current_user=_module_current_user,
    audit_log=_audit,
    documents_key_dir=lambda: _active_db_path().parent,
))

init_db_all()
if _demo_mode():
    _demo_prepare()
elif not _multi_mode():
    _announce_auth_setup()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5055, debug=False)