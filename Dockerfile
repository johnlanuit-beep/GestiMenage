# GestiMénage — image Docker de production (Waitress + SQLite)
# Fonctionne sur toutes les architectures (x86_64 et ARM des NAS Synology) :
# aucune dépendance à compiler.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Brussels

# Fuseau horaire : les dates de loyers, le prorata et les relances dépendent
# de la date du jour locale (Europe/Brussels).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py marche.py demo_data.py bank_import.py maintenance.py monitoring.py geo.py patrimoine.py transversal.py foyer.py quotidien.py plans_entretien.py documents_chiffres.py pwa.py ./
# Multi-clients : annuaire (tenancy), tickets d’assistance, journal des versions
# et centre d’aide ; leurs données (journal + aide client) sont livrées avec le code.
COPY tenancy.py tickets.py versions.py aide.py courrier_pdf.py ./
COPY data ./data
# Modules internes enfichables (liste blanche dans plugins/__init__.py).
COPY plugins ./plugins
COPY docs/AIDE-CLIENT.md ./docs/AIDE-CLIENT.md
COPY templates ./templates
COPY static ./static
# Outils d’exploitation utilisables dans le conteneur (migration multi-clients,
# création d’un espace ou d’un administrateur, générateur de l’analyse).
COPY tools ./tools

# Données persistantes : base SQLite, caches (indice santé, marché) et sauvegardes.
# Ce dossier est monté en volume : les données survivent aux mises à jour de l'image.
RUN mkdir -p /app/instance
VOLUME ["/app/instance"]

EXPOSE 5055

HEALTHCHECK --interval=60s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5055/', timeout=4)" || exit 1

# Serveur WSGI de production (au lieu du serveur de développement Flask).
CMD ["waitress-serve", "--listen=0.0.0.0:5055", "--threads=8", "app:app"]
