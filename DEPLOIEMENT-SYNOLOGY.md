# Déployer GestiMénage sur un NAS Synology (Docker / Container Manager)

GestiMénage est une application Flask + SQLite sans dépendance externe : elle tient dans un seul conteneur.
Toutes les données (base SQLite, caches) sont dans le dossier `instance/`, monté en volume sur le NAS : une
mise à jour de l'image ne touche jamais aux données.

> 🔒 **Sécurité.** L'application est protégée par un **écran de connexion** (`/login`) : au premier démarrage,
> un **code de configuration** est affiché dans les journaux (`docker compose logs`), puis vous définissez un
> mot de passe (scrypt) et/ou activez la **connexion Google (OAuth 2.0)** — voir « Connexion sécurisée » ci-dessous.
> Ne l'exposez malgré tout **jamais en HTTP sur Internet** : utilisez le réseau local (LAN), un **VPN**
> (Tailscale, VPN Server) ou un **proxy HTTPS** (voir « Publier l'application »).

## Fichiers fournis dans le projet

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Construit l'image (`python:3.13-slim` + Waitress, serveur WSGI de production) |
| `docker-compose.yml` | Définit le conteneur, le port, le volume `instance/`, le fuseau horaire — et un second service facultatif `gestimenage-demo` (mode démo public) |
| `.dockerignore` | Empêche d'embarquer la base, les tests et `.venv` dans l'image |

## 1. Préparer le dossier sur le NAS

1. Dans **File Station**, créer le dossier `/volume1/docker/gestimenage` (adapter le nom du volume si besoin).
2. Y créer un sous-dossier `instance`.
3. Copier à la racine de `gestimenage/` les fichiers de l'application :
   - `app.py`, `marche.py`, `demo_data.py`, `requirements.txt` ;
   - les dossiers `templates/` (`index.html`, `login.html`) et `static/` (`css/app.css`, `js/app.js`,
     `js/palette.js`) avec leur contenu ;
   - `Dockerfile`, `docker-compose.yml`, `.dockerignore`.
   - Inutiles dans le conteneur (mais utiles à garder sur le PC) : `README.md`, `DEPLOIEMENT-SYNOLOGY.md`,
     `tests/`, `Files/`, `.venv/`, `__pycache__/`, les `.bak`.
4. Copier vos données personnelles dans `instance/` :
   - **arrêter d'abord GestiMénage sur le PC** (sinon la copie d'un fichier en cours d'écriture peut être
     incohérente) ;
   - copier `instance\gestimenage.sqlite3` vers `/volume1/docker/gestimenage/instance/gestimenage.sqlite3` ;
   - copier aussi `instance\secret_key` (clé de signature de la session : sans elle, la connexion se refait
     au premier accès, sans perte de données — avec elle, votre session et votre configuration restent
     identiques) ;
   - Les caches (`indice_sante_cache.json`, `marche_cache.json.gz`) sont facultatifs : ils se reconstruisent
     seuls. Les fichiers `gestimenage.avant-*.bak` ne servent à rien dans le conteneur (gardez-les sur le PC).
   - La copie de la base reprend aussi tous les paramètres enregistrés dans l'application : thème, palettes,
     courriers modifiés, configuration e-mail **et connexion** (mot de passe scrypt, Client ID / secret
     Google, adresses e-mail autorisées). Sur le NAS, il suffit ensuite d'ajouter l'URI de redirection HTTPS
     dans Google Cloud Console (voir « Connexion Google sur le NAS »).

> Alternative sans arrêter l'application : sauvegarde cohérente à chaud avec la fonction `backup` de SQLite
> (à lancer sur le PC) :
>
> ```powershell
> .venv\Scripts\python.exe -c "import sqlite3; s=sqlite3.connect('instance/gestimenage.sqlite3'); d=sqlite3.connect('gestimenage-copie.sqlite3'); s.backup(d); d.close(); s.close()"
> ```
>
> puis copier `gestimenage-copie.sqlite3` sur le NAS sous le nom `gestimenage.sqlite3`.

## 2. Construire et lancer (Container Manager)

**Méthode graphique (recommandée, DSM 7.2+)**

1. **Container Manager** → **Projet** → **Créer**.
2. Nom du projet : `gestimenage` ; chemin : `/volume1/docker/gestimenage`.
3. Choisir « Utiliser un `docker-compose.yml` existant » (le fichier du dossier est détecté).
4. Suivant, puis **Terminer** : Docker construit l'image (quelques minutes la première fois) et démarre le
   conteneur. Le port **5055** est publié sur le NAS.
5. Ouvrir http://ADRESSE-DU-NAS:5055 depuis le réseau local.

**Méthode ligne de commande (SSH, facultative)**

```bash
ssh admin@adresse-du-nas
cd /volume1/docker/gestimenage
sudo docker compose up -d --build      # construire + démarrer
sudo docker compose ps                 # état + santé (healthy)
sudo docker compose logs --tail=50     # journaux
```

**Vérifications**

- `sudo docker compose ps` doit afficher `Up ... (healthy)` au bout d'une minute (contrôle sur `/`).
- En cas de souci : `sudo docker compose logs` (erreur de port occupé, permission sur `instance/`, etc.).
- Le conteneur a besoin d'un **accès Internet sortant** pour l'indice santé, l'estimation de marché
  (Statbel) et l'envoi d'e-mails SMTP : c'est le cas par défaut sur Synology, rien à ouvrir dans le
  pare-feu DSM pour une connexion sortante.

**Droits sur `instance/`** : les fichiers créés par le conteneur appartiennent à `root`. Si vous préférez
un autre propriétaire, créez le dossier `instance` et la base depuis File Station (ils seront alors
accessibles facilement), ou ajoutez `user: "1026:100"` (UID/GID de votre compte Synology) dans le service
du `docker-compose.yml`.

## 2 bis. Connexion sécurisée (mot de passe et Google)

Au **premier démarrage**, l'application n'a aucune connexion configurée. Le code de première configuration
apparaît dans les journaux :

```bash
sudo docker compose logs --tail=20 | grep "première configuration"
# [GestiMénage] Code de première configuration : 1CD5-2F59-8910
```

(ou fixez-le dans le `docker-compose.yml` : `GESTIMENAGE_SETUP_CODE: "MON-CODE-2026"`).

1. Ouvrir `http://ADRESSE-DU-NAS:5055/login`, saisir ce **code de configuration**, puis un **mot de passe de
   12 caractères minimum** (deux fois). La session s'ouvre ; le mot de passe est stocké sous forme d'empreinte
   **scrypt** dans la base.
2. **Connexion Google (facultatif mais recommandé)** — dans **Paramètres › Connexion à l'application** :
   - copier l'**URI de redirection** affichée (ex. `http://nas:5055/auth/google/callback`, ou
     `https://gestimenage.mondomaine.be/auth/google/callback` derrière le proxy HTTPS) ;
   - dans **Google Cloud Console** : créer un projet, **API et services › Écran de consentement OAuth**
     (type « Externe », mode « Test » ou « Production », ajouter votre adresse comme utilisateur de test si
     nécessaire), puis **Identifiants › Créer des identifiants › ID client OAuth** (type *Application Web*)
     et ajouter l'URI de redirection autorisée ci-dessus ;
   - relever le **Client ID** et le **Client secret**, les coller dans GestiMénage avec la ou les **adresses
     e-mail autorisées**, puis **Enregistrer Google** ; le bouton « Se connecter avec Google » apparaît sur
     `/login`. Seuls les comptes Google de cette liste (adresse vérifiée) sont acceptés.
3. **HTTPS et cookies** : sans HTTPS, le mot de passe circulerait en clair sur le réseau local. Derrière le
   proxy inversé HTTPS de Synology, l'application détecte `X-Forwarded-Proto: https` et marque le cookie de
   session `Secure` automatiquement, requête par requête (un accès local en HTTP continue donc de fonctionner).
   `GESTIMENAGE_SECURE_COOKIES: "1"` force le cookie `Secure` en permanence : à ne mettre que si **tous** les
   accès passent par HTTPS (sinon la connexion locale en HTTP est refusée par le navigateur).

Protections en place : session signée (clé persistante `instance/secret_key`), cookie `HttpOnly`/`SameSite=Lax`,
jeton **CSRF** sur chaque modification, refus des requêtes d'une origine étrangère, **limitation à 10 essais**
faux par quart d'heure, invalidation des sessions lors d'un changement de mot de passe ou d'un retrait de la
liste blanche. La **déconnexion** se fait par le bouton en bas de la barre latérale.

### Connexion Google sur le NAS : HTTPS obligatoire

Google **refuse** une URI de redirection en `http://` sauf pour `localhost` et `127.0.0.1`. Sur le NAS, la
connexion Google exige donc une adresse **HTTPS** (le mot de passe, lui, fonctionne aussi en HTTP local).
Deux chemins possibles ; choisissez-en un, puis déclarez son URI chez Google.

#### Chemin A — Nom de domaine / DDNS + certificat Let's Encrypt + proxy inversé Synology (recommandé)

1. **Nom d'hôte** : *Panneau de configuration › Accès externe › DDNS* → **Ajouter** (`xxx.synology.me`) ou
   utilisez votre propre domaine (CNAME vers le DDNS). Notez l'adresse, par ex. `gestimenage.xxx.synology.me`.
2. **Certificat** : *Panneau de configuration › Sécurité › Certificat › Ajouter › Obtenir un certificat ›
   Paramètres du domaine* → nom DDNS → Let's Encrypt (ports 80/443 accessibles depuis Internet le temps de
   l'émission).
3. **Proxy inversé** : *Panneau de configuration › Portail de connexion › Avancé › Proxy inversé › Créer* :
   - Source : **HTTPS**, nom d'hôte = `gestimenage.xxx.synology.me`, port **443** ;
   - Destination : **HTTP**, nom d'hôte **localhost**, port **5055** ;
   - *(Onglet « En-tête personnalisé » : rien à ajouter — l'application reconnaît l'adresse publique par
     `GESTIMENAGE_BASE_URL`.)*
   - Puis *Certificat › Paramètres › Configurer* : associer le certificat Let's Encrypt à cette règle.
4. **Pare-feu** : *Sécurité › Pare-feu* : n'ouvrir que **443** (et 80 si vous renouvelez le certificat) depuis
   Internet ; ne **jamais** rediriger 5055 sur la box.
5. **Réglages du conteneur** dans `docker-compose.yml` :

   ```yaml
   environment:
     TZ: Europe/Brussels
     GESTIMENAGE_DB: /app/instance/gestimenage.sqlite3
     GESTIMENAGE_BASE_URL: "https://gestimenage.xxx.synology.me"
     GESTIMENAGE_TRUST_PROXY: "1"
   ```

   Puis `sudo docker compose up -d` (relance). `GESTIMENAGE_BASE_URL` fixe l'URI de redirection affichée dans
   **Paramètres › Connexion à l'application** ; `GESTIMENAGE_TRUST_PROXY: "1"` laisse le proxy transmettre
   l'adresse publique (`X-Forwarded-Proto` / `X-Forwarded-Host`) et le cookie devient `Secure`.
6. **Google Cloud Console** : identifier l'application comme précédemment, mais avec les **deux** URI de
   redirection si vous voulez aussi vous connecter depuis le PC :

   - `https://gestimenage.xxx.synology.me/auth/google/callback` (NAS)
   - `http://127.0.0.1:5055/auth/google/callback` (tests sur le PC, facultatif)

7. Ouvrir `https://gestimenage.xxx.synology.me/login` : le bouton **« Se connecter avec Google »** apparaît.
   En bas de la barre latérale, la session affiche l'adresse Gmail et « Connexion Google ».

#### Chemin B — Tailscale Serve (pas de nom de domaine ni de port ouvert)

1. Installer **Tailscale** sur le NAS (paquet ou image Docker), appareil connecté au tailnet.
2. Exposer GestiMénage en HTTPS sur le tailnet :

   ```bash
   sudo tailscale serve --bg 5055
   # Tailscale affiche l’adresse : https://nas.tailnet-xxxx.ts.net
   ```

3. `docker-compose.yml` : `GESTIMENAGE_BASE_URL: "https://nas.tailnet-xxxx.ts.net"` et
   `GESTIMENAGE_TRUST_PROXY: "1"`, puis `sudo docker compose up -d`.
4. Google Cloud Console : ajouter l'URI
   `https://nas.tailnet-xxxx.ts.net/auth/google/callback` comme URI de redirection autorisée.
5. Se connecter depuis un appareil du tailnet sur `https://nas.tailnet-xxxx.ts.net/login`.

L'accès reste privé (aucun port ouvert sur la box), et Google accepte l'URI HTTPS.

#### Chemin C — Rester en HTTP sur le réseau local

La **connexion Google** ne fonctionnera pas (Google l'interdit hors HTTPS), mais le **mot de passe** reste
disponible : c'est la solution par défaut. Pour protéger le mot de passe sur le Wi-Fi local, il est conseillé
d'activer au moins le **HTTPS du DSM** ou de passer par le VPN. Le champ « Client ID Google » peut rester vide :
l'écran de connexion indique alors « Connexion Google non activée ».

#### Vérifier et dépanner

- L'**URI de redirection** exacte est toujours affichée dans **Paramètres › Connexion à l'application** :
  recopiez-la telle quelle dans Google Cloud Console (une seule différence de caractère provoque
  `redirect_uri_mismatch`).
- Derrière le proxy, si le login revient à l'accueil sans message ou si un enregistrement répond
  « Origine non autorisée » : vérifiez que `GESTIMENAGE_BASE_URL` correspond bien à l'adresse du navigateur
  (https, même nom, sans slash final) et que le conteneur a été relancé.
- `sudo docker compose logs --tail=30` montre les requêtes `POST /auth/login` et `GET /auth/google/callback`.
- En cas de retour `error=google_failed`, contrôlez le **Client secret** (recopié en entier) et que l'horloge
  du NAS est à l'heure (*Panneau de configuration › Régional › Heure* : synchronisation NTP).
- `error=not_allowed` : l'adresse Gmail n'est pas dans **Adresses e-mail autorisées** (ou n'est pas vérifiée
  chez Google) ; ajoutez-la en minuscules.
- `error=google_state` : l'écran de connexion a expiré (page restée ouverte trop longtemps, ou cookie bloqué) ;
  recommencez depuis `/login`.
- Derrière le proxy HTTPS, le cookie est `Secure` automatiquement ; si vous accédez aussi en HTTP local
  (`http://192.168.1.x:5055`), vous serez connecté sur les deux adresses séparément (normal : ce sont deux
  origines différentes).

## 2 ter. Mode démo public (portail prospects)

Le service **`gestimenage-demo`** de `docker-compose.yml` publie une **instance fictive en lecture seule**, à
montrer aux futurs clients (portail `gestimenage.ljinformatic.be`, par exemple).

| Point | Réalité |
|---|---|
| Base de données | **Fictive**, reconstruite à chaque démarrage et à chaque changement de jour (`demo_data.py`) : 4 membres, 13 comptes, 3 biens avec baux et loyers, 4 emprunts dont un renting, 24 mois d'opérations, 12 récurrences, 10 projets, 5 voyages |
| Dossier de données | Volume nommé **`gestimenage-demo-data`** monté sur `/app/instance-demo` (**jamais** `./instance`) ; `GESTIMENAGE_DB` est ignoré en démo et l'application refuse de démarrer si le chemin calculé tombe sur la base réelle. Variante dossier visible : monter `./instance-demo` (créer alors le dossier sur le NAS au préalable) |
| Port | `5056:5055` — joignable depuis le réseau local (`http://192.168.1.224:5056/login`) pour les tests, et par la règle de proxy inversé. Aucune redirection de ce port n'existe sur la box : il n'est **pas** exposé sur Internet |
| Accès du visiteur | `/login` → bouton **« Découvrir la démo — entrer en consultation »** (login **Ghest**, session de démonstration sans mot de passe). L’**accès gestionnaire normal** (mot de passe ou Google) reste sur l’**instance de production**, séparée : renseigner `GESTIMENAGE_PROD_URL` pour que l’écran de démo y renvoie par un lien |
| Lecture seule | Trois verrous : garde HTTP (toute écriture refusée, HTTP 403 `demo_readonly` sur `/api/…`), base SQLite ouverte en `mode=ro`, session invitée uniquement |
| Interface | Bandeau permanent « MODE DÉMO — base fictive en lecture seule », mention « Ghest (démo) · Consultation seule », boutons de création désactivés |

### Mise en service sur le NAS, pour que les clients voient la démo

1. **Rien à préparer sur le NAS** : le service démo monte un **volume nommé** `gestimenage-demo-data`
   que Docker crée tout seul. Si vous préférez un dossier visible dans File Station, créer d'abord
   `/volume1/docker/gestimenage/instance-demo` (`mkdir -p`) — **sinon Docker refuse de démarrer** avec
   `Bind mount failed: … does not exist` — puis remplacer dans `docker-compose.yml`
   `gestimenage-demo-data:/app/instance-demo` par `./instance-demo:/app/instance-demo`.
2. **Construire et lancer le second service** : dans **Container Manager** → projet `gestimenage` → après avoir mis à jour `docker-compose.yml` et `demo_data.py` (fichiers listés plus haut dans « Mettre à jour »), exécuter dans le dossier du projet :
   ```bash
   sudo docker compose up -d --build
   ```
   Le service `gestimenage` de production est simplement reconstruit à l'identique : **ses données ne sont pas touchées**. Vérifier :
   ```bash
   sudo docker compose ps            # deux services « running »
   sudo docker compose logs --tail=20 gestimenage-demo
   ```
   On doit lire :
   `Base démo reconstruite (version 1) : 4 membres, 10 projets, 5 voyages, …` puis `Mode démo actif : consultation seule de la base fictive.`
3. **Créer l'entrée du proxy inversé** — détail complet en **§ 2 quater** ci-dessous.
4. **Vérifier que le nom de domaine arrive sur le NAS** : dans le routeur, seuls les ports **80** (renouvellement du certificat) et **443** sont redirigés vers le NAS ; le port 5056 **ne doit pas** être ouvert sur Internet — il n'est atteint que par le proxy, en interne. Le certificat du portail doit couvrir `gestimenage.ljinformatic.be` (Let's Encrypt, ou certificat DSM).
5. **Deux façons pour un client d'atteindre la démo** :
   - **Lien direct à partager** (signature d'e-mail, QR code, page de contact) : `https://gestimenage.ljinformatic.be/login` — le visiteur voit la carte **« Démo GestiMénage »** et le bouton **« Découvrir la démo — entrer en consultation »** (login **Ghest**).
   - **Lien sur l'écran de connexion de l'instance réelle** : dans le service `gestimenage` (production) du `docker-compose.yml`, décommenter
     ```yaml
     GESTIMENAGE_DEMO_URL: "https://gestimenage.ljinformatic.be/login"
     ```
     puis `sudo docker compose up -d gestimenage`. `/login` affiche alors aussi un encart **« Découvrir GestiMénage — voir la démonstration → »**. Pratique quand un client reçoit l'adresse de l'instance réelle : il découvre la démo sans qu'on lui ouvre la production.
6. **Vérifier depuis l'extérieur** (sur un téléphone en 4G, hors du réseau de la maison) :
   - `https://…/login` affiche « Démo GestiMénage » et un cadenas valide ;
   - le bouton ouvre l'application sur le **bandeau « MODE DÉMO — base fictive en lecture seule »** ;
   - les boutons **+ Ajouter**, **Importer Excel** sont grisés ; toute tentative est refusée avec
     « Mode démo — lecture seule : aucune modification n'est possible. » ;
   - en choisissant **Paramètres › Options des sections** : les cases s'appliquent à l'écran mais
     « non enregistré » s'affiche (rien n'est écrit).
7. **Contrôle en ligne de commande** (optionnel, sur le NAS, sans navigateur) :
   ```bash
   curl -s -o /dev/null -w "%{http_code}\n" http://localhost:5056/login      # 200
   curl -s -X POST http://localhost:5056/api/transactions -H 'Content-Type: application/json' -d '{}'
   # → {"demo_readonly": true, "error": "Mode démo — lecture seule : …"}  (HTTP 403)
   ```

> ⚠️ Le conteneur démo n'a pas de mot de passe : il est **public par conception**. Ne l'utilisez jamais comme base de travail, et ne pointez jamais `GESTIMENAGE_DEMO_DB` sur `instance/gestimenage.sqlite3` (l'application le refuse).

> 💡 Chaque nouveauté livrée arrive dans la démo : il suffit d'incrémenter `DEMO_SEED_VERSION` dans `demo_data.py` (ou de laisser passer un jour) pour que le jeu fictif soit reconstruit.

> 🧹 **Repartir d'une démo vierge** : le jeu fictif est reconstruit au démarrage et à chaque changement de jour ; la clé de session vit dans le volume. Pour repartir de zéro :
> ```bash
> sudo docker compose rm -sf gestimenage-demo
> sudo docker volume rm gestimenage-demo-data
> sudo docker compose up -d gestimenage-demo
> ```

## 2 quater. Proxy inversé DSM pour la démo (pas à pas)

Objectif : `https://gestimenage.ljinformatic.be/login` (cadenas valide) arrive sur le conteneur démo
(`localhost:5056`), **sans jamais ouvrir 5056 sur la box**.

### Règle d'or : un nom d'hôte par instance

DSM associe une règle de proxy inversé par **couple (nom d'hôte source + port source)**. Deux règles ne
peuvent donc pas partager `:443` sur le même nom d'hôte. La production utilise déjà
`gestimenage.ljinformatic.be` : la démo doit donc avoir **son propre nom** (ou son propre port).

| Instance | Nom d'hôte (exemple) | Destination interne |
|---|---|---|
| Production (réelle) | `gestimenage.ljinformatic.be` (déjà en place) | `localhost:5055` |
| **Démo (publique)** | **`demo.ljinformatic.be`** | **`localhost:5056`** |

### Option A (recommandée) — sous-domaine `demo.ljinformatic.be`

#### Étape A — DNS

Le domaine `ljinformatic.be` est géré chez **one.com** (serveurs `ns01.one.com` / `ns02.one.com`). Dans
l'espace client one.com › **DNS** › *Ajouter un enregistrement* :

| Type | Nom / Hôte | Valeur |
|---|---|---|
| **A** | `demo` (donne `demo.ljinformatic.be`) | `85.201.188.163` (l'IP publique de la box, la même que `gestimenage`) |

Vérifier depuis un PC (résolution prise quelques minutes plus tard) :

```powershell
nslookup demo.ljinformatic.be        # doit renvoyer 85.201.188.163
```

#### Étape B — Certificat (Let's Encrypt)

1. *Panneau de configuration › Sécurité › Certificat › Ajouter › Obtenir un certificat › Paramètres du domaine*.
2. Description : `demo-ljinformatic` ; **Nom de domaine** : `demo.ljinformatic.be` ; e-mail : la vôtre.
3. *Appliquer* — les ports **80** et **443** doivent être accessibles depuis Internet pendant l'émission.
4. Attendre « Certificat obtenu » (renouvellement automatique).

#### Étape C — La règle de proxy inversé

*Panneau de configuration › Portail de connexion › Avancé › Proxy inversé › **Créer*** :

| Onglet | Champ | Valeur |
|---|---|---|
| Général | Nom de la règle | `gestimenage-demo` |
| Général | Source — Protocole | **HTTPS** |
| Général | Source — Nom d'hôte | `demo.ljinformatic.be` |
| Général | Source — Port | **443** |
| Général | Destinataire — Protocole | **HTTP** |
| Général | Destinataire — Nom d'hôte | **`localhost`** |
| Général | Destinataire — Port | **`5056`** |
| En-tête personnalisé | `X-Forwarded-Proto` | **`https`** |
| En-tête personnalisé | `Strict-Transport-Security` | `max-age=31536000` |

> **Glisser-déposer à l'écran** : dans l'onglet *En-tête personnalisé*, cliquer sur **Créer**, saisir le nom
> de l'en-tête (`X-Forwarded-Proto`) et sa valeur (`https`). L'en-tête `X-Forwarded-Proto` est ce qui indique à
> l'application qu'elle est servie en HTTPS : c'est lui qui rend le cookie de session `Secure` derrière le proxy
> (l'application tourne avec `GESTIMENAGE_TRUST_PROXY: "1"`). Le `Strict-Transport-Security` (HSTS) force le
> navigateur à revenir toujours en HTTPS pendant un an ; ne pas ajouter `includeSubDomains` que si **tous**
> vos sous-domaines quotidiens sont en HTTPS.
>
> Ne **pas** toucher à la règle de production (`localhost:5055`) : les deux instances restent séparées.

### Étape D — Associer le certificat à la règle

*Panneau de configuration › Sécurité › **Certificat** › Paramètres › **Configurer*** : dans la liste des
services, trouver la ligne **`gestimenage-demo`** (les règles de proxy inversé y figurent sous leur nom) et
choisir le certificat Let's Encrypt créé à l'étape B. *OK*. Sans cette association, le navigateur affiche un
avertissement de certificat (le nom ne correspond pas).

### Étape E — Pare-feu et box

- **Sécurité › Pare-feu** : autoriser le port **443** (et **80**, pour le renouvellement du certificat) depuis
  Internet. **Ne jamais** autoriser ni rediriger **5055** ni **5056** sur la box.
- Sur la box : seuls les ports **80** et **443** sont redirigés vers le NAS ; rien sur **5056** (le port reste
  donc interne au NAS et au réseau local).

### Étape F — Vérifier (dans l'ordre)

Depuis une console SSH sur le NAS :

```bash
curl -s -o /dev/null -w "conteneur %{http_code}\n" http://localhost:5056/login     # → conteneur 200
sudo docker compose ps                                                            # gestimenage + gestimenage-demo running
```

Depuis un PC (ou un téléphone en 4G, hors du réseau de la maison) :

```bash
curl -sI https://demo.ljinformatic.be/login | head -20
# Attendu : 200 + Set-Cookie: gestimenage_session=…; Secure; HttpOnly; SameSite=Lax
curl -s -X POST https://demo.ljinformatic.be/api/transactions \
     -H 'Content-Type: application/json' -d '{}'
# Attendu : {"demo_readonly": true, "error": "Mode démo — lecture seule : …"}   (HTTP 403)
```

Puis dans un navigateur : `https://demo.ljinformatic.be/login` → cadenas valide, titre **« Démo
GestiMénage »**, bouton **« Découvrir la démo — entrer en consultation »** → bandeau **MODE DÉMO** et mention
**Ghest (démo) · Consultation seule**, boutons **+ Ajouter** / **Importer Excel** grisés.

Enfin, pour afficher l'encart « Découvrir GestiMénage » sur l'écran de connexion de **production** :

```yaml
      GESTIMENAGE_DEMO_URL: "https://demo.ljinformatic.be/login"
```

puis `sudo docker compose up -d gestimenage`.

### Option B — sans nouveau sous-domaine : `https://gestimenage.ljinformatic.be:5056`

Si vous ne voulez pas toucher au DNS : la production reste sur `:443` et la démo écoute sur un **port dédié**
(certificat déjà valable pour ce nom, peu importe le port).

1. *Proxy inversé › Créer* : Source **HTTPS**, nom d'hôte `gestimenage.ljinformatic.be`, port **5056** ;
   Destinataire **HTTP**, `localhost`, port **5056** ; en-tête `X-Forwarded-Proto: https`.
2. Sur la box : rediriger **5056 → 5056** vers le NAS (seul port supplémentaire à ouvrir).
3. Adresse à donner aux clients : `https://gestimenage.ljinformatic.be:5056/login`.
4. Côté production : `GESTIMENAGE_DEMO_URL: "https://gestimenage.ljinformatic.be:5056/login"`.

> ⚠️ **Ne jamais commenter `GESTIMENAGE_BASE_URL` ni `GESTIMENAGE_TRUST_PROXY` sur le service de production** :
> sans `BASE_URL`, l'URI de redirection Google retombe en `http://…` et Google refuse la connexion
> (`redirect_uri_mismatch`) ; sans `TRUST_PROXY`, le cookie de session n'est plus `Secure` derrière le proxy.
> En cas de doute : `sudo docker inspect gestimenage --format '{{.Config.Env}}'` doit montrer les deux variables.

### Dépannage du proxy démo

| Symptôme | Cause probable | Correction |
|---|---|---|
| **502 Bad Gateway** | Le conteneur démo n'écoute pas / n'est pas lancé | `sudo docker compose ps` puis `sudo docker compose logs --tail=30 gestimenage-demo` ; `curl http://localhost:5056/login` doit répondre 200 |
| Page d'accueil DSM, panneau « Synology » | La règle n'a pas « accroché » (nom d'hôte mal orthographié, ou DNS pas propagé) | Comparer le nom d'hôte de la règle et `nslookup` ; le champ ne doit pas contenir `https://` ni `/` |
| Avertissement de certificat (NET::ERR_CERT_COMMON_NAME_INVALID) | Certificat non associé à la règle, ou nom absent du SAN | Refaites l'étape D ; vérifier le nom dans le certificat |
| Le site charge mais la connexion refuse / « Jeton de sécurité invalide » | Les en-têtes transmis sont incomplets (proxy partageant le port 443 avec un autre service) | Vérifier que `X-Forwarded-Proto: https` est bien ajouté et que `GESTIMENAGE_TRUST_PROXY: "1"` et `GESTIMENAGE_BASE_URL` correspondent exactement à l'adresse publique |
| Cookie présent mais **pas `Secure`** | `X-Forwarded-Proto` n'est pas transmis | Ajouter l'en-tête (étape C) puis relancer `sudo docker compose up -d gestimenage-demo` |
| `curl http://localhost:5056/login` refuse | Le conteneur est arrêté, ou le port a été remis sur `127.0.0.1` | `sudo docker compose ps` ; tester depuis le NAS en SSH si le port n'est lié qu'à la boucle locale |
| La production est aussi cassée / renvoie la démo | Les deux règles se disputent le même nom d'hôte | Chaque instance a son propre nom d'hôte (voir « Règle d'or ») ; la production garde `localhost:5055` |
| Connexion **Google** refusée sur la production | `GESTIMENAGE_BASE_URL` ou `GESTIMENAGE_TRUST_PROXY` manquantes dans le service `gestimenage` | Les remettre (voir l'avertissement ci-dessus), `sudo docker compose up -d gestimenage`, puis contrôler `curl -s 'https://gestimenage.ljinformatic.be/auth/google/start' -o /dev/null -D -` : `redirect_uri=` doit commencer par `https%3A%2F%2F` |

## 3. Publier l'application

### Option A — Réseau local uniquement (le plus simple, le plus sûr)

Rien à faire de plus : http://ADRESSE-DU-NAS:5055 fonctionne depuis les appareils du réseau de la maison.
Pour limiter la casse sur un Wi-Fi partagé, activez le **pare-feu DSM** (Panneau de configuration › Sécurité ›
Pare-feu) et n'autorisez le port **5055** que depuis votre sous-réseau (ex. `192.168.1.0/24`).

### Option B — Accès à distance par VPN (recommandé pour consulter ses comptes de l'extérieur)

- **Tailscale** (paquet disponible dans le Centre de paquets, ou image Docker) : l'application reste sur le
  réseau privé ; depuis un téléphone ou un PC distant, on l'ouvre par son adresse Tailscale. Aucun port à
  ouvrir sur la box.
- ou **VPN Server** de Synology (OpenVPN / L2TP), puis http://adresse-interne-du-NAS:5055 une fois connecté.

Aucun réglage dans GestiMénage n'est nécessaire.

### Option C — Publier derrière un nom de domaine (HTTPS)

Recommandé si vous voulez consulter l'application hors VPN :

1. **HTTPS obligatoire** (le mot de passe ne doit jamais transiter en clair). L'application a déjà sa propre
   connexion (mot de passe et/ou Google) ; vous pouvez ajouter un portail devant (Authenticator type
   **Authelia** ou **Cloudflare Access**) pour une double barrière.
2. Sur le NAS : **Panneau de configuration › Portail de connexion › Avancé › Proxy inversé** : source
   HTTPS `gestimenage.mondomaine.be:443` → destination HTTP `localhost:5055`. Le certificat Let's Encrypt
   se gère dans **Sécurité › Certificat** avec un nom de domaine DSM DDNS.
3. Sur la box : rediriger uniquement **443/80** vers le NAS, jamais 5055.

> **QuickConnect** ne fonctionne que pour les services DSM et les paquets Synology : il ne donne pas accès
> au port 5055 d'un conteneur. Pour un accès distant simple, préférez Tailscale ou le VPN.

## 4. Mettre à jour l'application

Les données restent dans `/volume1/docker/gestimenage/instance`, l'image peut être remplacée sans risque.
Les évolutions de schéma SQLite sont appliquées **automatiquement au démarrage** par l'application
(`init_db()`), sans manipulation.

1. **Sauvegarder la base** avant toute mise à jour (voir « Sauvegardes » ci-dessous).
2. Remplacer dans `/volume1/docker/gestimenage` les fichiers modifiés (`app.py`, `marche.py`, `demo_data.py`,
   `static/`, `templates/`, `requirements.txt`, `Dockerfile`, `docker-compose.yml` s'ils ont changé). Ne **jamais**
   écraser `instance/`.
3. Reconstruire et relancer :
   - **Container Manager** → **Projet** → `gestimenage` → **Action** → **Construire** puis **Démarrer**
     (ou **Réinitialiser** le projet) ;
   - ou en SSH : `cd /volume1/docker/gestimenage && sudo docker compose up -d --build`.
4. Vérifier l'écran et les journaux (`docker compose logs --tail=50`).

### Variante : image publiée sur un registre (Docker Hub privé, GHCR…)

Pratique si vous avez peu de place ou voulez déployer sans les sources sur le NAS :

1. sur le PC (avec Docker Desktop), construire et pousser l'image, idéalement pour les deux architectures
   (PC x86_64 + NAS ARM éventuel) :
   ```powershell
   docker buildx build --platform linux/amd64,linux/arm64 -t moncompte/gestimenage:2026.12 --push .
   ```
2. dans `docker-compose.yml` du NAS, remplacer `image: gestimenage:latest` par
   `image: moncompte/gestimenage:2026.12` (et supprimer le bloc `build:`), puis :
   ```bash
   sudo docker login
   sudo docker compose pull
   sudo docker compose up -d
   ```
3. à la mise à jour suivante : pousser un nouveau tag (`2027.01`), mettre à jour le `docker-compose.yml`,
   `pull` + `up -d`. Le retour arrière consiste à remettre le tag précédent.

### Rollback

Avant une mise à jour, notez le tag actuel (`sudo docker images`). Pour revenir en arrière : restaurer les
fichiers sources précédents (ou l'image précédente), puis reconstruire/redémarrer. Si une migration de base
avait eu lieu, restaurez la sauvegarde prise à l'étape 1.

## 5. Sauvegardes

- **Depuis l'application** (Paramètres › **Sauvegarde de la base de données**) : bouton
  *Télécharger la base sur ce poste* pour une copie hors serveur, *Créer une copie sur le serveur*
  et **sauvegarde automatique** (Chaque jour / Chaque semaine / Chaque mois, nombre de copies
  conservées réglable). Les copies sont déposées dans `instance/backups/` — donc **dans le dossier
  déjà couvert par Hyper Backup** — et la restauration (fichier du poste ou copie du serveur) crée
  d'abord une copie de sécurité « avant restauration ». Voir l'analyse fonctionnelle, § 5.11.8.
- **Hyper Backup** (paquet Synology) : planifier la sauvegarde du dossier
  `/volume1/docker/gestimenage/instance` (la base + les caches). C'est le seul dossier à sauvegarder ;
  le reste se reconstruit depuis le projet PC.
- **Copie cohérente à chaud** (sans arrêter le conteneur), depuis le NAS en SSH :
  ```bash
  sudo docker compose exec gestimenage python -c "import sqlite3; s=sqlite3.connect('/app/instance/gestimenage.sqlite3'); d=sqlite3.connect('/app/instance/gestimenage-sauvegarde-$(date +%F).sqlite3'); s.backup(d); d.close(); s.close()"
  ```
  Le fichier apparaît dans `instance/` sur le NAS ; pensez à supprimer les anciennes copies.
- Conserver aussi une copie hors du NAS (Hyper Backup vers un disque USB, un autre NAS ou un cloud),
  la base contenant toutes vos finances.

## 6. Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| Le projet ne démarre pas | Port 5055 déjà utilisé (autre conteneur/paquet) | Changer `ports: "5056:5055"` ou arrêter le service qui occupe 5055 |
| `/api/...` en erreur 500 ou page vide | Le dossier `instance/` n'est pas inscriptible | Vérifier les droits de `/volume1/docker/gestimenage/instance` (propriétaire/écriture) |
| Données absentes après mise à jour | Base copiée au mauvais endroit ou volume non monté | Vérifier le volume `./instance:/app/instance` dans Container Manager → Conteneur → Volume |
| Dates de loyers décalées d'un jour | Fuseau horaire non appliqué | Vérifier `TZ=Europe/Brussels` dans le compose et `tzdata` dans l'image |
| Indice santé / estimation de marché en échec | Pas d'Internet sortant depuis le conteneur | Tester `docker compose exec gestimenage python -c "import urllib.request; print(urllib.request.urlopen('https://statbel.fgov.be', timeout=5).status)"` |
| E-mail non envoyé | Réglages SMTP à refaire ou port 465/587 bloqué | Paramètres › Configuration e-mail : tester l'envoi ; le port 465 = SSL direct, 587 = STARTTLS |
| `/login` demande un « code de configuration » | Première utilisation : aucune connexion définie | Lire le code dans `docker compose logs` (ou fixer `GESTIMENAGE_SETUP_CODE`) |
| « Adresse Google non autorisée » | L'e-mail n'est pas dans la liste blanche ou n'est pas vérifié | Paramètres › Connexion à l'application : ajouter l'adresse exacte, puis réessayer |
| `redirect_uri_mismatch` chez Google | URI de redirection différente de celle déclarée | Copier l'URI affichée dans Paramètres › Connexion à l'application et la déclarer à l'identique dans Google Cloud Console |
| Déconnecté après redémarrage | Clé de session non persistée (`instance/` non monté/inscriptible) | Vérifier le volume `./instance:/app/instance` ou définir `GESTIMENAGE_SECRET_KEY` |
| `redirect_uri_mismatch` sur le NAS | URI déclarée en `http://…` ou avec un autre nom/port | Copier l'URI HTTPS affichée dans Paramètres › Connexion à l'application et la déclarer à l'identique chez Google |
| « Connexion Google non activée » sur `/login` | Client ID, secret ou adresse autorisée manquant | Paramètres › Connexion à l'application : renseigner les trois puis **Enregistrer Google** |
| Enregistrement refusé « Origine non autorisée » | Proxy inversé qui réécrit l'en-tête Host | Définir `GESTIMENAGE_BASE_URL` (adresse publique) et `GESTIMENAGE_TRUST_PROXY: "1"`, puis relancer |
| Sécurité du cookie | Accès HTTP local + HTTPS mélangés | Laisser `GESTIMENAGE_SECURE_COOKIES` vide (automatique par requête) ; ne le forcer que si tout passe par HTTPS |

## 7. Multi-clients sur le NAS (plusieurs ménages, une seule instance)

Rien à changer dans `docker-compose.yml` : le volume `./instance:/app/instance` contient déjà tout ce qu’il faut.
L’annuaire (`instance/annuaire.db`), les bases des clients (`instance/clients/<clé>.sqlite3`), leurs sauvegardes
(`instance/backups/<clé>/`) et la file d’assistance (`instance/tickets.db`) vivent dans ce volume.

### Activer le multi-clients (une fois)

```bash
cd /volume1/docker/gestimenage
# 1) sauvegarde de précaution de la base actuelle
cp instance/gestimenage.sqlite3 instance/gestimenage.avant-multiclient.bak
# 2) simulation, puis migration (dans le conteneur, l’application est déjà là)
docker compose exec gestimenage python tools/migrer_multiclient.py \
    --email john.lanuit@gmail.com --cle lanuit --nom "Mon ménage" --simulation
docker compose exec gestimenage python tools/migrer_multiclient.py \
    --email john.lanuit@gmail.com --cle lanuit --nom "Mon ménage"
# 3) redémarrer pour que l’application relise l’annuaire
sudo /usr/local/bin/docker compose restart gestimenage
```

> L’image contient les outils `tools/` (le `Dockerfile` les copie) : la migration et les créations peuvent donc
> être lancées directement depuis le conteneur, comme ci-dessus. Le script copie la base par l’API de sauvegarde
> SQLite : il est sans risque pour les données.

Après la migration : `/login` demande **e-mail + mot de passe**, `/admin` ouvre l’administration, et l’espace
ménage s’ouvre depuis l’administration (bouton « Ouvrir mon espace ménage »). L’annuaire vit dans le volume :
il survit aux mises à jour de l’image. **Ne le supprimez pas** pendant une mise à jour — sa suppression ramènerait
l’installation au mono-ménage.

### Facturation des clients (abonnements et relances)

Abonnements, périodes tarifaires, paiements et journal des relances sont dans **`instance/annuaire.db`** (avec les
espaces et les comptes) ; les réglages de l’expéditeur et du serveur SMTP aussi. Rien de plus à monter : ils
suivent le volume `./instance:/app/instance` et survivent aux mises à jour de l’image.

Les **lettres de relance** sont fabriquées à la volée (aucun fichier écrit sur le NAS) ; l’**envoi direct** des
e-mails passe par le serveur SMTP saisi dans Administration › Facturation › « Expéditeur des relances ». Si le NAS
ne peut pas joindre ce serveur (port 587 ou 465 bloqué), l’envoi direct échoue avec un message explicite : le
bouton « Ouvrir dans ma messagerie » et la lettre PDF restent utilisables.

### Sauvegardes

`instance/backups/<clé>/` **par espace** (rétention et automatisation propres à chaque client) : la sauvegarde
automatique parcourt tous les espaces actifs à chaque déclenchement. Une copie de `instance/` reste la sauvegarde
de référence (elle contient l’annuaire, les bases clients et les tickets).

### Nouveaux clients

Tout se fait dans l’administration (`/admin` → onglet **Demandes** pour accepter une demande, ou **Espaces** pour
créer directement un espace). En ligne de commande :

```bash
docker compose exec gestimenage python tools/creer_societe.py --nom "Famille Dupont" \
    --email dupont@exemple.be --provisoire
```

### Dépannage multi-clients

| Symptôme | Cause probable | Solution |
| --- | --- | --- |
| `/login` demande encore le seul mot de passe | `instance/annuaire.db` absent | Vérifier le volume (`docker compose exec gestimenage ls instance`) ou relancer la migration |
| Un client est redirigé vers `/login` sans cesse | espace suspendu, compte désactivé, ou session révoquée | Vérifier dans **Espaces** / **Comptes** (statut actif, sessions) |
| « Réservé à l’administrateur de l’installation » (403) | le compte utilisé est un **gestionnaire** | Se connecter avec le compte super-admin pour `/admin` |
| Un espace a disparu de la liste | il a été supprimé (archivé dans `instance/clients/archives/`) | Restaurer la base depuis l’archive, ou recréer l’espace puis y replacer le fichier |
| Les tickets ne s’ouvrent pas | volume en lecture seule ou `instance/tickets.db` verrouillé | Contrôler les droits du volume et redémarrer le conteneur |

## Sécurité de l'application sur le NAS

- L'application exige une **connexion** (mot de passe scrypt et/ou Google OAuth 2.0) : session signée,
  CSRF, limitation des essais, liste blanche d'adresses Google. La connexion Google exige **HTTPS** sur le
  NAS (`https://gestimenage.xxx.synology.me` via le proxy inversé, ou Tailscale Serve) ; en HTTP local,
  utilisez le mot de passe.
- **Utilisez HTTPS** (proxy inversé Synology ou VPN) : sans chiffrement, un mot de passe saisi sur le réseau
  local pourrait être intercepté. Le cookie de session devient `Secure` automatiquement en HTTPS.
- **Sauvegardez `instance/`** (base + `secret_key`) : sans `secret_key`, les sessions sont simplement
  réinitialisées ; la supprimer déconnecte tous les appareils.
- Ne redirigez pas le port 5055 en HTTP sur la box ; si accès public, uniquement 443/80 vers le proxy inversé.
- La connexion Apple (Sign in with Apple) n'est pas intégrée : elle exige un compte développeur Apple payant
  et un secret client JWT ; la connexion Google couvre le besoin sans dépendance supplémentaire.
