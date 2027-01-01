# Documents chiffrés — la question de la clé, à trancher

Plugin **Documents** (audit expert §3.8/§5.7/§8.7) : registre
transversal du foyer et, en option par document, fichier hébergé
**chiffré au repos**. Ce document pose la décision de clé en
connaissance de cause : ce qui est implémenté par défaut, ce que
ça protège, ce que ça ne protège pas, et les alternatives — toutes
atteignables **sans rechiffrer les fichiers**, grâce au modèle en
enveloppe.

## Modèle implémenté (défaut sûr et réversible)

- Chaque fichier reçoit une **clé de données (DEK)** aléatoire de
  256 bits, propre au document. Le fichier est chiffré en
  **AES-256-GCM** (bibliothèque `cryptography`, aucun chiffrement
  maison), avec données associées liant foyer + document : un texte
  chiffré copié dans un autre foyer/document ne se déchiffre pas.
- La DEK est elle-même chiffrée (« enveloppée ») par la **clé du
  foyer (KEK)**, 256 bits aléatoires.
- Le texte chiffré et la DEK enveloppée vivent **en base** : la
  sauvegarde SQLite existante les emporte, la restauration les
  retrouve.
- La KEK ne vit **jamais** en base, ni dans le dépôt, ni dans le
  journal d'audit, ni dans l'export du foyer. Deux emplacements,
  par ordre de priorité :
  1. variable d'environnement `GESTIMENAGE_DOCUMENTS_KEY`
     (32 octets en base64) — l'idéal si le NAS sait injecter un
     secret hors du volume de données ;
  2. fichier `documents_key` (permissions 0600) **à côté de la base
     du foyer** (en multi-clients : un fichier par espace), ou
     chemin explicite `GESTIMENAGE_DOCUMENTS_KEY_FILE`.
- L'écran affiche la source et une **empreinte courte** de la clé
  (8 hexadécimaux du SHA-256) pour l'identifier sans la montrer.
- **Fail-closed** : bibliothèque absente, clé invalide, ou clé
  introuvable alors que des fichiers existent → dépôt et
  téléchargement refusés avec explication. Aucune régénération
  silencieuse (elle rendrait l'existant illisible), aucun repli
  en clair. Le registre (métadonnées) reste consultable.

### Ce que ça protège / ne protège pas

| Menace | Protégé ? |
|---|---|
| Copie de la seule base (sauvegarde, export, fuite) | **Oui** — aucun contenu sans la KEK |
| Export complet du foyer partagé par erreur | **Oui** — métadonnées seules, ni texte chiffré ni clé |
| Autre foyer / autre espace multi-clients | **Oui** — isolation `household_id` + base et clé par espace |
| Vol du NAS entier / du volume (base + fichier de clé) | **Non** si la clé est dans le fichier à côté de la base ; **oui** si elle vient de l'environnement hors volume |
| Compte gestionnaire compromis, session ouverte | **Non** — l'application déchiffre pour le gestionnaire connecté ; c'est le rôle du mot de passe/2FA et du journal d'audit |
| Perte de la KEK | Documents **définitivement illisibles** — d'où la copie hors NAS ci-dessous |

## Options pour la décision

### A. Clé serveur hors base (implémentée, recommandée pour démarrer)

Zéro friction, sauvegarde de la base inchangée, restauration
simple, partage foyer naturel. À condition de **copier la clé hors
du NAS** (gestionnaire de mots de passe), séparée des sauvegardes
de la base, et idéalement de la passer par l'environnement plutôt
que par le fichier. C'est le défaut livré ; aucun document réel ne
devrait être déposé avant que cette copie de clé existe.

### B. Phrase de passe du foyer (KEK dérivée, déverrouillage)

La KEK est dérivée d'une phrase de passe (scrypt/Argon2) saisie au
déverrouillage, jamais stockée. Protège aussi contre le vol du
NAS. Prix : déverrouillage à chaque session/redémarrage, phrase
oubliée = perte définitive (clé de secours à imprimer), partage
entre membres à organiser, Milow/recherche aveugles quand verrouillé.
Migration depuis A : simple **ré-enveloppement des DEK**
(`documents_chiffres.rotate_kek`, testé), aucun fichier rechiffré.

### C. Chiffrement côté client, par utilisateur (E2E)

Le serveur ne voit jamais ni clé ni contenu. Le plus fort, le plus
lourd : partage/révocation par membre, aperçu et recherche
impossibles côté serveur, récupération de compte = récupération de
clé, export à repenser. Hors de proportion pour un foyer tant que
les droits par membre (§8.9) n'existent pas.

### D. Gestionnaire de clés externe (KMS, coffre NAS…)

Dépendance, coût et mode hors-ligne à assumer ; la KEK enveloppée
par le KMS reste une variante de A. À réévaluer si plusieurs
ménages hébergés arrivent.

**Recommandation** : valider A pour la v1, avec deux gestes avant
le premier document réel — (1) copie de la clé hors NAS, (2) si le
NAS le permet, clé par variable d'environnement hors du volume de
données. Garder B comme chantier suivant si le vol du NAS est la
menace qui compte ; l'enveloppe le rend bon marché.

## Règles de vie du coffre (implémentées)

- **Limites** : 10 Mo par fichier, quota foyer 500 Mo
  (`GESTIMENAGE_DOCUMENTS_QUOTA_MB`), types fermés vérifiés par
  extension **et** signature binaire (PDF, JPEG, PNG, WebP, texte
  UTF-8, DOCX, XLSX, ODT). SVG/HTML/exécutables refusés (contenu
  actif). Pas d'antivirus : dit dans l'écran ; téléchargement
  toujours en pièce jointe (`attachment`, `nosniff`, `no-store`),
  aucun aperçu en ligne.
- **Un fichier par document**, remplacement versionné (l'ancien
  texte chiffré est effacé). Entrée de registre sans fichier
  possible : le papier chez le notaire se consigne.
- **Rattachements validés** : bien, véhicule, équipement,
  inventaire/garantie, contrat Protection, compteur/contrat
  Énergie, facture/opération, membre, registre documents d'un
  bien, projet. Fiche supprimée ensuite : le rattachement le dit,
  le document reste.
- **Visibilité** : foyer / gestionnaire uniquement. Les droits fins
  par membre (§8.9) n'existent pas encore : tous les comptes
  connectés d'un foyer sont gestionnaires, la visibilité prépare
  ce chantier sans le simuler.
- **Journal d'audit** : création, modification, archivage, dépôt,
  téléchargement, export, effacement — sans contenu ni clé.
- **Export** : l'export complet du foyer n'emporte que les
  métadonnées. Les fichiers s'exportent en ZIP **déchiffré**
  séparé, confirmation tapée (`EXPORTER`), journalisé, jamais en
  démo. À conserver comme les originaux.
- **Effacement** : définitif dans l'application (métadonnées,
  liens, texte chiffré), tracé. Les sauvegardes antérieures
  gardent leur copie jusqu'à rotation — dit dans l'écran.
- **Démo** : métadonnées fictives seulement (`demo_fictif`),
  aucun fichier, aucun téléchargement, aucune clé touchée,
  écritures refusées par la garde globale et désactivées à l'écran.
- **Dépendance** : `cryptography` ajoutée à `requirements.txt`
  (roues précompilées x86_64/aarch64). Sur une architecture sans
  roue, l'image ne se construit pas ou le dépôt est refusé
  (fail-closed) : à vérifier au déploiement, jamais de repli clair.
