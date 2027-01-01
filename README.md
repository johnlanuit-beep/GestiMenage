# GestiMénage

Application web locale pour suivre les recettes, les dépenses, les récurrences et les tendances (année, semestre, trimestre ou mois) d’un ménage. Les données sont conservées dans `instance/gestimenage.sqlite3` sur cet ordinateur.

## Démarrer sous Windows

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

Ouvrir ensuite http://127.0.0.1:5055.

## Connexion sécurisée

L’accès à l’application est protégé par un **écran de connexion** (`/login`) et une **session signée** :
cookie `HttpOnly`, `SameSite=Lax`, `Secure` automatiquement en HTTPS, jeton **CSRF** exigé sur chaque
modification (les requêtes d’une origine étrangère sont refusées) et **limitation des tentatives** (10 essais
faux maximum par quart d’heure et par adresse).

- **Première utilisation** : tant qu’aucune connexion n’est configurée, ouvrir `/login` affiche un formulaire
  « Première configuration ». Il demande un **code de configuration**, affiché dans la console du serveur au
  démarrage (`[GestiMénage] Code de première configuration : …`, visible dans `docker compose logs`), puis un
  **mot de passe de 12 caractères minimum**. Le mot de passe est enregistré sous forme d’empreinte **scrypt**,
  jamais en clair. On peut fixer soi-même le code avec la variable d’environnement `GESTIMENAGE_SETUP_CODE`.
- **Connexion Google (OAuth 2.0 / OpenID Connect)** : dans **Paramètres › Connexion à l’application**, saisir
  le **Client ID**, le **Client secret** et les **adresses e-mail autorisées** (liste blanche : seuls ces comptes
  Google peuvent se connecter ; l’adresse doit en outre être **vérifiée** par Google). Le bouton
  « Se connecter avec Google » apparaît alors sur `/login`, avec la double authentification de Google. Le flux
  utilise l’état anti-falsification et **PKCE (S256)**. L’URI de redirection à déclarer dans Google Cloud
  Console est affichée dans le panneau (par ex. `http://nas:5055/auth/google/callback` ou
  `https://gestimenage.mondomaine.be/auth/google/callback` si un nom de domaine est utilisé ; elle peut être
  forcée avec `GESTIMENAGE_BASE_URL`).
- **Mot de passe de secours** : le même panneau permet de définir ou changer le mot de passe (hors ligne).
  Changer le mot de passe déconnecte tous les autres appareils ; retirer une adresse de la liste blanche
  ferme immédiatement les sessions Google correspondantes.
- **Déconnexion** : bouton dans le bas de la barre latérale (e-mail ou « Gestionnaire » + méthode).
- **Clé de session** : générée au premier démarrage dans `instance/secret_key` (ou fournie par
  `GESTIMENAGE_SECRET_KEY`). La supprimer déconnecte tous les appareils.

Variables d’environnement utiles : `GESTIMENAGE_ANNUAIRE` (chemin de l’annuaire multi-clients), `GESTIMENAGE_TICKETS` (base des tickets), `GESTIMENAGE_AUTH=off` (désactive la connexion — réservé au développement),
`GESTIMENAGE_SECURE_COOKIES=1` (cookie `Secure` derrière un proxy HTTPS), `GESTIMENAGE_BASE_URL`,
`GESTIMENAGE_SETUP_CODE`, `GESTIMENAGE_SECRET_KEY`.

## Mode démo public (lecture seule)

Pour montrer l’application à un prospect sans lui donner accès à de vraies données, on lance une **instance
séparée** avec `GESTIMENAGE_DEMO=1` (service `gestimenage-demo` de `docker-compose.yml`, port 5056 ; en local :
```powershell
$env:GESTIMENAGE_DEMO = "1"; .venv\Scripts\waitress-serve.exe --listen=127.0.0.1:5057 app:app
```
) :

- **Base fictive dédiée** (`instance/demo/gestimenage-demo.sqlite3`, réglable par `GESTIMENAGE_DEMO_DB`) :
  `GESTIMENAGE_DB` est ignoré en mode démo et l’application refuse de démarrer si le chemin calculé tombe sur
  la base réelle. Le jeu de données (`demo_data.py`) est reconstruit au démarrage et à chaque changement de
  jour : 4 membres (Camille et Thomas Renard, Léa et Hugo), 13 comptes (courants, épargne, épargne gelée,
  titres, gestion discrétionnaire), 3 biens avec baux, locataires et 12 mois de loyers, 4 emprunts dont un
  renting, 24 mois d’opérations ventilées, 12 récurrences, **10 projets** et **5 voyages** avec leurs
  souvenirs. Chaque nouveauté livrée arrive donc dans la démo.
- **Entrée « Ghest »** : `/login` affiche l’écran « Démo GestiMénage » sans mot de passe ; le bouton
  « Découvrir la démo — entrer en consultation » ouvre la session de démonstration du login **Ghest**
  (`POST /auth/demo`, session `method="demo"`). L’**accès gestionnaire normal** (mot de passe ou Google)
  n’existe que sur l’**instance de production**, séparée : l’écran de démo le rappelle et renvoie vers elle si
  `GESTIMENAGE_PROD_URL` est renseignée. En local, la production reste sur http://127.0.0.1:5055/login et la
  démo sur http://127.0.0.1:5057/login.
- **Lien depuis l’instance réelle** : avec `GESTIMENAGE_DEMO_URL="https://gestimenage.ljinformatic.be/login"`,
  l’écran de connexion de production affiche l’encart « Découvrir GestiMénage — voir la démonstration → » :
  vos clients reçus sur l’adresse réelle découvrent la démo sans accéder à la production.
- **Lecture seule garantie trois fois** : garde HTTP qui refuse toute méthode autre que `GET`/`HEAD`/`OPTIONS`
  (HTTP 403 `demo_readonly` sur `/api/…`, avant même d’atteindre la route), **SQLite ouvert en `mode=ro`**
  (l’écriture est refusée par la base elle-même) et session invitée exigée (une session mot de passe ou Google
  n’ouvre aucun accès en démo).
- **Interface** : bandeau permanent « MODE DÉMO — base fictive en lecture seule », mention « Ghest (démo) ·
  Consultation seule » dans la barre latérale, boutons de création désactivés et message clair
  (« Mode démo — lecture seule : aucune modification n’est possible. ») sur toute tentative. Les options des
  sections et le thème peuvent être essayés le temps de la visite, sans être enregistrés.
- **Tous les écrans** restent consultables, toutes sections latérales activées.

## Déployer sur un NAS Synology (Docker)

L’application peut tourner sur un NAS Synology via **Container Manager** : `Dockerfile`, `docker-compose.yml` et `.dockerignore` sont fournis à la racine du projet, et le serveur WSGI de production (**Waitress**) est inclus dans `requirements.txt`. Les données restent dans `instance/`, monté en volume sur le NAS (elles survivent aux mises à jour de l’image). Guide détaillé : [DEPLOIEMENT-SYNOLOGY.md](DEPLOIEMENT-SYNOLOGY.md) (préparation des fichiers, construction du conteneur, publication LAN/VPN, mise à jour, sauvegardes, dépannage).

> 🔒 L’application est protégée par un **écran de connexion** (mot de passe scrypt et/ou **connexion Google** — voir « Connexion sécurisée » ci-dessus). Ne l’exposez malgré tout **jamais sans HTTPS** sur Internet : utilisez le réseau local, un VPN (Tailscale, VPN Server) ou un proxy HTTPS (voir la section « Publier l’application » du guide).

## Importer un bilan Excel

Dans l’application, choisir **Importer Excel**, sélectionner une feuille annuelle et vérifier l’aperçu avant de confirmer. L’import lit les montants mensuels sous les colonnes reconnues par leur nom de mois. Les postes sans catégorie restent « À classer ». Les anciennes feuilles sans détail de catégorie sont conservées ainsi pour éviter d’inventer une classification. Les totaux, soldes et avoirs ne sont pas importés comme des opérations. Le classeur source n’est jamais modifié.

Les opérations issues d’un import mensuel sont datées au premier jour du mois, car le classeur source ne fournit pas toujours un jour précis.

## Membres et comptes

Les comptes disposent de leur **écran dédié « Comptes »** (menu latéral, entre Mon ménage et Patrimoine). Le bouton **Comptes** de la carte d’un membre de **Mon ménage** bascule sur cet écran avec le bon propriétaire sélectionné.

Les comptes se gèrent **par membre** :

1. choisissez d’abord le membre (ou **Comptes communs** pour le foyer) dans les onglets du panneau « Comptes courants, épargne & placements » — le bouton **Comptes** sur la carte d’un membre y mène directement ;
2. ajoutez, modifiez ou supprimez ensuite ses comptes. Pour un membre, le propriétaire est verrouillé sur ce membre dans la fenêtre d’édition ; depuis les comptes communs, le propriétaire reste modifiable comme auparavant.

**Pointage et rapprochement bancaire** : chaque opération porte un état de pointage distinct de la validation budgétaire (**saisie → pointée → rapprochée**), pointable en un clic ou en lot depuis la liste et la fiche. Chaque compte peut recevoir des **jalons de solde** datés (extrait, import ou saisie manuelle) ; confirmer un jalon rapproche les opérations pointées jusqu'à sa date, et l'écran **Comptes → Rapprochement** affiche l'écart restant, explicable au clic (formule, entrées, dates). Le solde budgétaire global au pivot et le prévisionnel fin de mois restent inchangés par le seul pointage.

**Import bancaire CSV** : dans **Comptes → Importer un extrait CSV**, déposez l'export CSV de votre banque (séparateur, virgule décimale et dates belges détectés, mapping de colonnes mémorisé par compte). L'aperçu propose ligne par ligne, avec explication : nouvelle opération, doublon exact ou proche à fusionner, transfert interne reconnu par l'IBAN de la contrepartie, récurrence en attente à valider plutôt que créer. Rien n'est écrit avant validation (ligne par ligne ou propositions sûres en lot) ; les opérations importées arrivent **pointées**, date réelle du relevé et pivot d'imputation respectés. Le solde final du fichier ne propose qu'un jalon à confirmer. Chaque lot est journalisé dans la **file d'imports** et annulable en bloc. Les **règles de catégorisation** (Paramètres, ou « Toujours classer ainsi » depuis l'aperçu) sont explicites et inspectables : texte reconnu → nature/membre/origine proposés, compteur d'applications, désactivation, jamais d'application rétroactive sans aperçu.

Types de comptes disponibles : **Compte courant**, **Épargne**, **Compte titre**, **Gestion discrétionnaire**, **Compte crypto** et **Compte spécial**. Les comptes courants affichent un simple solde (sans objectif ni montant investi) ; les placements permettent de suivre le montant investi et la plus-value. Chaque compte accepte en option un **numéro de compte** et un **nom de banque / courtier**, ainsi qu’un **statut** : **Actif**, **Inactif**, **Gelé** ou **Bloqué** (affiché en badge sur la carte du compte). Le statut n’est qu’un indicateur : le solde reste compté dans les totaux du membre. Sur la carte d’un membre, les totaux « Comptes courants » et « Épargne & placements » sont présentés séparément.

Quand le membre possède plusieurs types de comptes, le panneau affiche un **sous-total par type** sous le total général, dont le **TOTAL ÉPARGNE** (somme des seuls comptes de type *Épargne*), mis en évidence. Il reste calculé sur l’ensemble des comptes du membre même lorsqu’un filtre de type est actif.

### Déplacer les lignes (membres et comptes)

L’ordre des **membres** (Composition du foyer) et des **comptes** (par propriétaire) est personnalisable et enregistré :

- **glisser-déposer** : attrapez la poignée ⠿ à gauche d’une ligne et déposez-la au-dessus ou en dessous d’une autre ligne du même tableau (un liseré vert indique la position d’insertion) ;
- **boutons ▲ / ▼** : déplacent la ligne d’un cran (accessibles au clavier et sur écran tactile) ; ils sont désactivés en début et en fin de liste.

L’ordre des membres est aussi celui des onglets de comptes et des listes de membres dans les formulaires d’opération et de récurrence. Pour un compte, l’ordre est enregistré par propriétaire ; un filtre de type actif ne permet de déplacer que les comptes affichés, les autres gardent leur place. Par défaut, un **compte courant** sans équivalent pour le propriétaire se place **en première position** ; les autres comptes s’ajoutent en fin de liste. Changer le propriétaire d’un compte le place en fin de liste du nouveau propriétaire.

### Carrière, situation professionnelle et pension d’un membre

La fiche d’un membre comporte cinq onglets : **Identité** (nom, place dans la famille, situation familiale, naissance, « à charge », et contact pour le CV : ville, téléphone, e-mail), **Carrière et situation professionnelle**, **Pension** (régime, âge légal, première date possible, date à l’âge légal, pension mensuelle estimée, compléments épargne/rente et date de mise à jour, modifiables), **Parcours & langues** et **CV**. Les boutons **Carrière** et **CV** sur la carte du membre ouvrent directement l’onglet correspondant (le CV est généré à l’ouverture).

- **Statut social** : Travailleur salarié, Indépendant, Fonctionnaire, Retraité / pensionné, Chômeur, Étudiant, Maladie / invalidité, Autre. Le statut choisi **affiche uniquement les champs utiles** et adapte les libellés (employeur, raison sociale, organisme de pension, organisme de paiement, allocation, indemnité…).
- **Activité** : depuis le (l’ancienneté est calculée en années et mois), employeur ou organisme, secteur d’activité, fonction actuelle, régime de travail (temps plein, temps partiel, autre).
- **Étudiant** : niveau d’études (secondaire, bachelier, master, doctorat, formation professionnelle…), domaine / orientation, établissement, date de fin d’études prévue et **objectifs / projet** en texte libre.
- **Rémunérations mensuelles** : salaire (ou revenu, pension, allocation) **brut et net par mois**. Un net supérieur au brut est refusé.
- **Primes** : **13e mois** et **pécule de vacances / congés payés** en **pourcentage d’un salaire mensuel** (100 % et 92 % par exemple), plus les **autres primes annuelles** en montant.
- **Chèques repas** : valeur faciale, jours par mois et part patronale en % ; la part de l’employeur et celle retenue du salaire sont distinguées.
- **Vue mensuelle** : mensuel brut et net, 13e mois et pécule **lissés sur 12 mois**, autres primes ÷ 12, chèques repas du mois. **Projection annuelle** : 12 mois + 13e mois + pécule + autres primes (le net applique aux autres primes le rapport net / brut du salaire déclaré).
- **Comparaison aux salaires médians** : le salaire mensuel brut est rapporté au **salaire médian belge** et au **salaire médian de l’Union européenne**, récupérés par l’**API Eurostat** (Structure of Earnings Survey `earn_ses_pub2s`, revenus horaires bruts médians convertis sur 38 h/semaine = 164,67 h/mois). Les valeurs sont mises en cache 30 jours dans `instance/salaires_reference.json` et remplacées par des valeurs intégrées si Eurostat est injoignable ; le bouton **↻ Actualiser les médianes** force la mise à jour. Position affichée : « Sous la médiane » (< 85 %), « Dans la médiane » (85–115 %), « Au-dessus de la médiane » (> 115 %).
- **Assistant de calcul brut ↔ net** : estime le net à partir du brut (ou l’inverse) avec un modèle belge simplifié — ONSS salarié 13,07 %, frais forfaitaires 27 % (max 5 750 €), quotité exemptée 10 910 €, barème fédéral 25/40/45/50 % et additionnels communaux 7 %, hors cotisation spéciale de sécurité sociale et charges de famille. C’est une **estimation indicative** ; un bouton reporte le brut et le net estimés dans la fiche.
- **Parcours et évolution de carrière** : l’onglet **Parcours & langues** réunit quatre listes alimentées par une même fenêtre d’ajout dont les champs s’adaptent à la piste choisie (**Scolarité**, **Professionnel**, **Projet**) :
  - **Parcours scolaire** : période (début, fin ou fin prévue), type (Année scolaire, Diplôme, Échange, Formation, Certificat, Autre), intitulé du diplôme ou de la formation, établissement, **niveau d’études** et mention / description.
  - **Parcours professionnel** : postes datés (fin vide = poste en cours) — type (Embauche, Poste, Promotion, Changement de fonction, Revalorisation, Chômage, Retraite, Autre), société / employeur, poste / fonction, salaire brut et net, missions / réalisations. La ligne **Aujourd’hui** reflète la situation actuelle ; l’**évolution** compare le salaire actuel au premier salaire du parcours professionnel (écart en € et en %).
  - **Projets majeurs** : période, type, nom du projet, client / organisation, contexte et description.
  - **Langues** : langue, **niveau CECRL** (Langue maternelle, C2, C1, B2, B1, A2, A1), certification (Selor, TOEFL, DELF…) et note ; liste triée par niveau.
- **CV génératif** (onglet **CV**) : sur base de la fiche, du parcours, des langues et des compétences, l’application produit un CV en sections classiques — en-tête (nom, accroche, ville · téléphone · e-mail, naissance · situation familiale), **Profil**, **Expérience professionnelle** (du plus récent au plus ancien, période `MM/AAAA – MM/AAAA` ou `MM/AAAA – aujourd’hui`), **Formation**, **Langues**, **Compétences**, **Projets**. Si aucun poste en cours n’est saisi, la situation actuelle complète l’expérience ; les sections manquantes sont signalées « à compléter ». Le CV peut être **imprimé / enregistré en PDF** (seule la feuille du CV est imprimée), **copié en texte** (Markdown) ou **téléchargé en `.md`**. Le champ **Profil / accroche** et la liste **Compétences** (une par ligne) se saisissent dans l’onglet CV ; le bouton **Générer le CV** enregistre la fiche puis recalcule le document.
- **Carte du membre et synthèse du ménage** : la carte affiche le statut, l’activité ou les études, l’ancienneté, les revenus mensuels et annuels, les primes et chèques repas, la comparaison aux médianes et l’évolution de carrière. Sous l’en-tête de la liste, le bloc **« Revenus déclarés du foyer »** totalise le net et le brut mensuels, le net et le brut annuels (primes comprises) et les chèques repas du mois.

## Patrimoine immobilier, géolocalisation et estimation de marché

Dans l’écran **Patrimoine**, chaque bien peut préciser, selon son type :

- **Maison / Villa** : surface habitable (m²), **nombre de chambres**, surface du terrain (m²), nombre de façades ;
- **Appartement** : surface habitable, **nombre de chambres**, surface du terrain et n° d’étage ;
- **Terrain** : statut (**À bâtir** ou **Autre**), surface ou dimensions (longueur, largeur, profondeur) ;
- **Statut du bien** (maisons, villas, appartements, immeubles) : **Modeste**, **Normal**, **Élevé** ou **Prestigieux** ;
- **Année d’acquisition** (facultative) : elle sert à indexer le prix d’achat sur l’évolution du marché local lors de l’estimation ;
- **Équipements** (maisons, villas, appartements, immeubles), simples à cocher : panneaux photovoltaïques, garage, cave, piscine (avec type : extérieure, intérieure, semi-enterrée ou autre) et **cuisine équipée** ;
- **Surfaces annexes** : surface du garage (m²), surface des caves (m²), surface des places de parking (m²) et description libre des **annexes** (buanderie, abri de jardin, grenier…). Une surface de garage ou de cave renseignée coche automatiquement l’équipement correspondant ;
- **Valeur énergétique PEB** du bien (de A+++ à G) ;
- **Sources d’énergie** (plusieurs choix possibles en cochant) : mazout, gaz, électricité, pompe à chaleur, bois, pellets ;
- **Revenu cadastral** (registre cadastral) ;
- pour les maisons, villas, appartements et immeubles : **Résidence principale**, **Seconde résidence** ou **En location** ; dans ce dernier cas, type de bail (**Bail classique**, **AIS (social)**, **RBnB**, **Autre**), loyer mensuel et **N° de compte du propriétaire (loyers)** — facultatif, il est repris sur les courriers de relance et de mise en demeure. Pour un **appartement en location**, précisez aussi les **charges locatives (mensuelles)** (provisions à remettre au syndic) ; elles se saisissent dans la fiche du bien comme dans **Gestion location** (section « Paiement du loyer »), et s’ajoutent au loyer pour les modules Financement et rentrées ;
- **Emprunt contracté** : dates de début et de fin, et en facultatif le **montant emprunté** et la **mensualité**, utilisés par la tuile « Financement et rentrées ».

La fiche bien approfondie (Lot 3) ajoute des volets repliables : **cadastre** (division, section, parcelle, CAPAKey, contenance), **urbanisme & terrain** (plan de secteur en zones % et m², parcelle exacte réservée à la construction, part constructible et verte/agricole, zone inondable, contraintes, règles communales, permis et certificats), **raccordements** en liste fermée (raccordé / raccordable à rue / avec extension / non raccordable / inconnu), **actes & droits** (servitudes, indivision, hypothèque, bail à ferme), **technique** (PEB daté avec échéance, chauffage, toiture, électricité, travaux) et **copropriété** (quotes-parts, syndic, fonds, provisions, assemblées). Les données urbanistiques sont consignées avec source et date, **sans conclusion juridique**. Chaque propriétaire porte sa **quote-part (%) et la nature de son droit** (total ≠ 100 % signalé, jamais bloquant). Un **registre de documents** référence les pièces du bien et leur emplacement, sans héberger aucun fichier. L'écran affiche l'**actif net historisé** du foyer (biens + comptes actifs − capital restant dû), le **score de complétude** de chaque fiche et l'explicabilité de chaque valeur.

Un **composant adresse réutilisable** équipe tous les champs d'adresse (bien, membre, projet, voyage, agence, praticien, compagnie, lieu d'activité, plugins) : autocomplétion **OpenStreetMap/Nominatim** sur saisie explicite, adresse structurée rue/numéro/code postal/commune/pays, latitude/longitude stockées avec source et date, carte d'aperçu **Leaflet vendorisé** (aucun CDN externe ; tuiles OpenStreetMap chargées seulement à l'ouverture de la carte), lien itinéraire, saisie manuelle toujours possible. **Google Maps API** est documenté comme option exigeant compte Google Cloud, clé API, facturation et choix explicite du foyer ; il n'est pas activé par défaut. En démo lecture seule, aucune autocomplétion ni écriture.

Un bien peut appartenir à **un ou plusieurs membres du foyer** (par exemple le père et la mère) : dans la fenêtre d’édition, cochez tous les propriétaires. Les biens en copropriété sont regroupés ensemble sur l’écran Patrimoine et le filtre par membre les affiche pour chacun de leurs propriétaires. Archiver un copropriétaire retire seulement sa quote-part d’appartenance ; le bien n’est archivé que lorsqu’il ne reste plus aucun propriétaire actif.

Le bien dont l’occupation est **Résidence principale** est la **résidence du ménage** : sa carte est **remontée en tête** de l’écran Patrimoine, dans un bloc dédié « Résidence du ménage », avant le filtre par membre et les groupes par propriétaire (elle n’est donc pas répétée dans ces groupes). Le filtre par membre s’y applique aussi.

### Gestion location

Chaque bien **En location** affiche, sous l’occupation, un bouton **« Gestion location »** (avec le nom du locataire actuel s’il est renseigné). Il ouvre une fenêtre dédiée avec deux onglets :

- **Locataire actuel** : identité du locataire principal (prénom, nom, date de naissance, état civil, **e-mail** et **téléphone** facultatifs — l’e-mail sert à l’envoi des courriers), **composition du ménage connue** (personnes vivant avec lui, avec prénom, nom, date de naissance et lien), **date de début d’occupation**, **indicateur de confiance** (de 1 · Très faible à 5 · Excellente), **commentaire**, **jour d’échéance du loyer** (voir Locations & rentes), **charges locatives mensuelles** (pour un **appartement** uniquement : provisions à remettre au syndic, ventilées à part des loyers et non comptées comme revenu ; champ masqué pour une maison ou une villa), **indexation automatique du loyer** et **garantie locative** ;
- **Historique** : les **anciens locataires** (nom et prénom du locataire principal, date d’entrée et date de sortie, raison, commentaire de sortie et commentaire du dossier).

**Indexation automatique du loyer.** À partir du loyer de base, de l’**indice santé de base** (celui du début du bail) et du **dernier indice santé connu** avec son mois, la fiche calcule automatiquement le **coefficient d’indexation** (dernier indice ÷ indice de base), le **loyer indexé** (mensuel et annuel), la **date de prise en compte du prochain indice** (date anniversaire du bail) et signale si l’indexation est **à appliquer** (dernier indice antérieur à l’anniversaire) ou **à jour**. L’indexation peut être désactivée pour un bail non indexé.

**Aide à l’encodage de l’indice santé.** Le bouton **« Dernier indice santé (Statbel) »** interroge l’open data Statbel (« Indice des prix à la consommation et indice santé »), dont le fichier est mis en cache 7 jours dans `instance/indice_sante_cache.json` ; il remplit le **dernier indice santé connu** (base 2013 = 100) et le **mois du dernier indice**, puis affiche la **date de prise en compte du prochain indice** (date anniversaire du bail). Les valeurs restent modifiables à la main. Un avertissement signale un indice de base qui semble appartenir à une autre base (coefficient aberrant).

**Loyer à payer ajustable.** Sous les indices, la zone **« Loyer à payer (mensuel) »** est **calculée automatiquement** : loyer indexé (loyer de base × dernier indice ÷ indice de base) lorsque l’indexation automatique est active, loyer de base sinon. Le propriétaire peut **l’ajuster** selon sa bonne volonté — **geste commercial** (montant inférieur, par exemple loyer maintenu à 925 € au lieu du loyer indexé) ou majoration — ; l’écart avec le loyer calculé est affiché par mois et par an. Tant que le champ n’est pas modifié, il **suit l’indexation** à chaque changement de loyer de base ou d’indice ; le lien **« Revenir au loyer calculé »** rétablit la valeur automatique. Le **loyer à payer** (ajusté ou calculé) est celui qui est attendu pour le suivi des loyers dans **Locations & rentes** ; un montant égal au loyer calculé n’est pas considéré comme un ajustement.

**Gestion de la location.** Pour chaque bail, précisez qui gère la location : le **Propriétaire**, une **Agence immobilière / expert** ou une **Agence sociale**. Si une agence gère le bien, renseignez ses coordonnées : **nom de l’agence**, personne de contact, téléphone, e-mail et adresse. Le mode de gestion et les coordonnées de l’agence sont conservés avec le locataire : lorsqu’il sort, ils restent visibles dans l’**historique** des anciens locataires.

**Garantie locative.** Montant, type (compte bloqué, garantie bancaire, garantie locative régionale, espèces, autre) et date de constitution. Elle n’est **pas proposée pour une gestion AIS (social)** : dans ce cas les champs sont masqués et les montants éventuels sont ignorés.

**Sortie.** Le bouton **« Enregistrer une sortie… »** demande la **date de sortie**, la **raison** (fin de bail, départ volontaire, non-paiement / litige, vente du bien, reprise du bien, autre) et une **explication** facultative. Le locataire actuel passe alors dans l’**historique**, et un nouveau locataire peut être enregistré pour le bien sans effacer les anciens.

**Dates en français.** Le sélecteur natif du navigateur s’affiche dans sa langue, souvent l’anglais : les dates de la gestion location (naissance, début d’occupation, mois de l’indice, garantie, sortie) utilisent donc un **calendrier français** (semaines du lundi au dimanche, mois en français, navigation mois par mois, et choix du mois seul pour le dernier indice santé). Les dates se saisissent au format **jj/mm/aaaa** (mois : **mm/aaaa**) et sont enregistrées au format standard AAAA-MM-JJ.

La tuile **« Financement et rentrées »**, sous le filtre par membre, synthétise les biens affichés :

- **Emprunts** (à gauche) : les emprunts contractés et en cours — ou terminés — pour chaque bien concerné, avec période, statut, mensualité et capital emprunté ; totaux des mensualités en cours et du capital des emprunts actifs ;
- **Rentrées locatives** (à droite) : les loyers des biens **En location**, par bien (type de bail, propriétaire) et au total, par mois et par an ;
- **Charges locatives des appartements** : pour la location d’un appartement, les charges imputées au locataire sont affichées **ventilées à part des loyers** (« Charges → syndic : à remettre, hors revenu »), car le propriétaire doit les remettre au syndic. Le **total encaissé** auprès du locataire (loyer + charges) est distingué du **revenu locatif** (loyer seul) ; sans charges renseignées, la tuile le signale ;
**Écart mensuel** loyers − mensualités des emprunts en cours (hors charges remises au syndic et fiscalité).

## Locations & rentes

L’écran **Locations & rentes** (menu latéral, avec un **badge** rouge égal au nombre de biens en alerte) suit les biens **En location** : il reprend le **locataire renseigné dans la gestion du bien** (Patrimoine › Gestion location), le **loyer en cours** (loyer indexé si l’indexation automatique s’applique), la **date de versement convenue au bail** (jour d’échéance du loyer, de 1 à 31 ; si le mois est plus court, l’échéance tombe le dernier jour du mois), l’**historique des paiements** et les **alertes** de loyers non enregistrés.

- **En-tête** : nombre de biens loués et de locataires en place, loyers attendus par mois, **paiements non enregistrés** (nombre et total à régulariser) et encaissé sur les 12 derniers mois ;
- **Alertes** : chaque bien dont au moins un mois échu n’est pas soldé **au-delà de la tolérance de 5 jours ouvrables** apparaît dans le bandeau « Paiements non enregistrés dans le système », avec accès direct au paiement, à la relance et à la mise en demeure ;
- **Fiche d’un bien** : identité du locataire (naissance, état civil, début d’occupation, confiance, e-mail, téléphone, ménage, agence), loyer de base et loyer attendu, échéance, prochaine échéance, compte du propriétaire, charges locatives et garantie ;
- **Historique des paiements** : les 12 derniers mois (plus les paiements antérieurs enregistrés), du plus récent au plus ancien, avec période, échéance, montant attendu, montant reçu, date, moyen et note, et un statut **Payé**, **Partiel**, **Non enregistré** ou **À venir** ; la ligne d’un mois **apparaît 3 jours ouvrables avant son échéance** ;
- **Recherche** par bien, locataire, adresse ou propriétaire.

**Un paiement n’est jamais créé automatiquement.** Un loyer en échu sans paiement enregistré reste « Non enregistré » ; il ne déclenche une **alerte** et ne permet la **relance** qu’après la **tolérance de 5 jours ouvrables** (voir ci-dessous). C’est l’utilisateur qui confirme l’encaissement :

- **« Enregistrer le paiement »** ouvre une fenêtre préremplie (montant attendu, montant restant à recevoir, date du jour, moyen de paiement Virement / Comptant / Chèque / Autre, note) ;
- **« Compléter »** (mois partiellement payé) ajoute le montant saisi au paiement existant ; le paiement d’un mois est unique et peut être modifié (✎) ou supprimé (×) ; le mois redevient alors « Non enregistré » ;
- un paiement ne peut pas concerner un mois antérieur au début du bail ; un mois futur n’est accepté que lorsque sa ligne de paiement est proposée (3 jours ouvrables avant l’échéance).

**Tolérance de relance et apparition de la ligne de paiement.** Les jours ouvrables retenus sont du **lundi au vendredi** (les jours fériés ne sont pas déduits).

- **Ligne de paiement** : la ligne d’un mois est proposée dans l’historique **3 jours ouvrables avant la date d’échéance convenue au bail** (ou dès qu’un paiement a déjà été enregistré pour ce mois). C’est à partir de ce moment qu’elle peut être enregistrée.
- **Tolérance** : un mois échu non soldé n’est compté comme **en retard** (alerte, bandeau, badge, relance, mise en demeure) qu’au **1er jour ouvrable qui suit 5 jours ouvrables** après l’échéance. Pendant la tolérance, le mois reste « Non enregistré » et affiche « Tolérance de 5 jours ouvrables · jusqu’au … ».
- **Exemples pour janvier 2027** :
  - **Appartement Leuze R05** (échéance le 1er janvier, vendredi) : ligne proposée dès le **mardi 29 décembre 2026** ; tolérance jusqu’au **vendredi 8 janvier 2027** ; retard et relance à partir du **lundi 11 janvier 2027**.
  - **Maison Thorembais** (échéance le 14 janvier, jeudi) : ligne proposée dès le **lundi 11 janvier 2027** ; tolérance jusqu’au **jeudi 21 janvier** ; retard et relance à partir du **vendredi 22 janvier 2027**.
  - **Appartement Leuze E14** (échéance le 17 janvier, dimanche) : ligne proposée dès le **mercredi 13 janvier 2027** ; tolérance jusqu’au **vendredi 22 janvier** ; retard et relance à partir du **lundi 25 janvier 2027**.

**Prorata du mois d’entrée.** Lorsque le bail commence un autre jour que le 1er du mois, **seul ce premier mois** est calculé au prorata des jours occupés :

`loyer du mois d’entrée = loyer attendu × jours occupés ÷ jours du mois`

où les **jours occupés** vont du **jour d’entrée (inclus) jusqu’au dernier jour du mois**. Les mois suivants restent au loyer complet. Exemples : loyer de 600 € et entrée le **16** d’un mois de 30 jours → 15 jours occupés → **300 €** (la moitié) ; entrée le 16 d’un mois de 31 jours (juillet) → 16 jours occupés → **309,68 €** ; entrée le 1er ou un mois ultérieur → loyer complet. Pour un appartement avec charges locatives, le prorata porte sur le **total loyer + charges** (ex. 685 € × 16/31 = **353,55 €**). Le prorata s’applique au **loyer attendu** partout : historique des paiements (mention « au prorata · 16/31 j » et « Mois d’entrée »), fiche du bien (« Premier loyer (prorata) »), fenêtre d’enregistrement du paiement, montant enregistré avec le paiement, annonces de retard, courriers de relance/mise en demeure et **archives annuelles**. Un paiement du montant proratisé solde le mois ; un paiement partiel laisse un reste calculé sur ce montant.

**Montant attendu : loyer + charges locatives.** Pour un **appartement en location**, le montant attendu chaque mois est le **loyer attendu (loyer à payer) + les charges locatives** du bien (ex. 600 € de loyer + 85 € de charges = **685 €**). C’est ce montant qui figure dans la colonne **Attendu** de l’historique des paiements (avec la mention « loyer + charges »), qui est **prérempli pour les paiements à venir**, qui est enregistré comme montant attendu du paiement (création et modification), et qui sert au calcul des restes à payer, des alertes, des relances, des mises en demeure et des archives annuelles. La fiche du bien affiche le loyer, les charges et le **total attendu (loyer + charges)**. Les maisons et les biens sans charges restent au loyer seul. L’en-tête « Loyers attendus / mois » demeure **hors charges locatives** : celles-ci sont encaissées pour le syndic et ne constituent pas un revenu (voir la carte « Rentrées locatives » du tableau de bord).

**Courriers.** Trois courriers sont générés à partir des données du bien, du locataire et des loyers en retard, prévisualisés dans une fenêtre **modifiable** (objet et texte ajustables avant envoi, bouton « Rétablir le texte généré », copier, télécharger en `.txt`, **imprimer toujours disponible**) et peuvent être **envoyés par e-mail** au locataire via la configuration SMTP des **Paramètres** :

- **Relance** : disponible dès **un** loyer non enregistré en retard ; rappelle les mois et montants dus, le total restant dû, une date de régularisation (8 jours) et le compte du propriétaire ;
- **Mise en demeure** : réservée aux retards de **plus de deux mois** de loyer ; somme les arriérés, accorde dix jours et annonce une procédure devant le juge de paix à défaut de paiement ou d’accord écrit ;
- **Congé (vente / travaux)** : courrier de renon (congé) pour **vente du bien** ou **travaux**, avec motif, précisions et **date de fin du bail** (3 mois à défaut), et rappel de vérifier les délais et formalités de préavis prévus par la législation régionale.

Le bouton **« Envoyer par e-mail »** n’est activé que si le locataire dispose d’une **adresse e-mail valide** (renseignée dans la gestion location) ; sinon il est désactivé et un message explique la raison (adresse absente ou invalide), tandis que l’**impression reste toujours possible**. L’**objet et le texte par défaut** de chaque courrier se modifient dans **Paramètres › Gestion des lettres et documents location** (voir plus bas) ; les retouches faites dans l’aperçu valent pour le courrier en cours (copie, téléchargement, impression et e-mail). Les courriers sont des modèles indicatifs : ils ne remplacent pas un conseil juridique.

**Archivage d’une année.** Le bouton **« 🗄 Archiver l’année… »** (dans les actions de la fiche, actif dès qu’une année de loyers est disponible et pas encore archivée) ouvre une fenêtre de **vérification** : choix de l’année, nombre de loyers suivis, mois payés, **total versé par le locataire**, montant attendu, restant dû et **liste des loyers impayés éventuels**. Après confirmation, le **tableau des paiements de l’année disparaît** au profit d’une **tuile d’archive** qui indique l’année, le locataire, la date d’archivage, le **total versé par le locataire**, le nombre de loyers payés et, le cas échéant, les **mois impayés repris sur la tuile** avec le montant restant dû. Une seule archive par bien et par année. Le bouton **« Désarchiver »** de la tuile supprime l’archive : le tableau des paiements de l’année réapparaît, avec ses paiements intacts. L’archive est conservée même si le locataire a quitté le bien.

L’adresse peut être géocodée avec **OpenStreetMap / Nominatim** (bouton « Localiser l’adresse ») ou ajustée en cliquant/glissant le repère sur la carte Leaflet. Le code commune NIS est récupéré automatiquement (géocodage inverse si nécessaire).

Le bouton **« Estimer le marché »** calcule une valeur indicative à partir des prix médians publics **Statbel** :

- ventes récentes par secteur statistique (2013-2024), agrégées par commune et par arrondissement ;
- ventes communales historiques (2010-2017), y compris le prix au m² des terrains à bâtir ;
- pour les petites communes sans prix récent (secret statistique), le dernier prix communal connu est recalé sur l’évolution de l’arrondissement.

L’estimation tient compte du type de bien, de l’état, de la surface, de l’étage, et pour un bien loué du rendement locatif brut. Depuis l’écran Patrimoine, elle intègre aussi :

- le **statut du bien** (modeste, normal, élevé, prestigieux) et la **valeur énergétique PEB** ;
- les **équipements** (piscine, panneaux photovoltaïques, cuisine équipée) ;
- les **surfaces annexes** (garage, caves, places de parking), valorisées au m² selon le prix du bâti local ;
- le **terrain excédentaire** d’une maison : au-delà d’une parcelle type déjà comprise dans le prix médian (400 m²), la surface supplémentaire est valorisée au prix local du terrain à bâtir (recalé sur l’arrondissement) ;
- le **prix d’achat** saisi pour le bien : c’est une transaction réelle sur ce bien, il est donc croisé avec le modèle de marché (60 % modèle / 40 % prix d’achat, poids réduit de moitié si l’écart est extrême). Si l’**année d’acquisition** est renseignée, le prix d’achat est d’abord indexé sur l’évolution du marché local entre cette année et l’année de référence.

Elle affiche une fourchette, la tendance du marché sur 1 an et 5 ans, un conseil indicatif (« Plutôt garder », « À surveiller », « Envisager la vente ») et la méthode utilisée, détaillant chaque ajustement. **Il s’agit d’une estimation indicative** qui ne remplace pas une expertise immobilière ni un conseil en investissement. Le dernier résultat est enregistré avec le bien. Modifier un paramètre qui influence l’estimation (surface, standing, équipements, terrain, prix d’achat…) signale l’estimation comme obsolète jusqu’à une nouvelle demande.

Les données Statbel sont téléchargées une fois (quelques mégaoctets) puis mises en cache dans `instance/marche_cache.json.gz` (reconstruit automatiquement après 30 jours). Sans connexion Internet, la carte Leaflet et les appels de géocodage/estimation sont indisponibles avec un message explicite, mais les biens déjà enregistrés et leurs estimations restent consultables.

## Emprunts

L’écran **Emprunts** (menu latéral) gère tous les crédits du foyer et de ses membres : **voiture**, **véhicule / moto**, **appartement**, **maison**, **terrain**, **immeuble**, **travaux / rénovation**, **études** ou **autre**.

- **Un emprunt par contrat** : libellé, type, **banque / organisme prêteur**, n° de contrat, objet financé, éventuel **bien financé** (lien vers le patrimoine) et note.
- **Emprunteur** : **Commun (foyer)** pour un crédit du ménage, ou **un membre** précis. Les filtres par emprunteur (chips au-dessus des cartes) et la **recherche** (libellé, banque, objet, bien) permettent de retrouver un crédit ; les **KPI** en tête résument le nombre d’emprunts (en cours / total), le capital emprunté, le capital restant dû (et le % remboursé) et les mensualités par mois (hors assurance, avec le montant d’assurance en sous-titre).
- **Conditions du capital** : capital emprunté, **taux annuel (%)**, durée en mois, date de signature, première mensualité, jour d’échéance (1 à 31, ramené au dernier jour si le mois est plus court), **mensualité hors assurance** — laissée vide, elle est **calculée automatiquement** par amortissement constant (annuité) —, assurance mensuelle et frais de dossier. Le bouton **« Calculer la mensualité »** et l’aperçu en direct donnent la mensualité, les intérêts totaux prévus, le coût total du crédit et la fin prévue. Un **taux à 0 %** est accepté (mensualité = capital ÷ durée).
- **Échéancier prévisionnel** (bouton **📅 Échéancier**) : chaque mensualité avec sa date, la part d’intérêts, la part de capital et le **capital restant** après paiement ; la dernière échéance est ajustée pour solder exactement le capital. Le total remboursé, les intérêts et le coût total prévu sont rappelés en tête.
- **Versements (facultatifs)** : le suivi des versements n’est jamais obligatoire — sans versement, le capital restant dû reste le capital emprunté et l’échéancier suit le contrat. Le bouton **« ＋ Enregistrer un versement »** ouvre une fenêtre **préremplie** (date, moyen : Prélèvement, Virement, Comptant, Chèque, Autre, montant = mensualité + assurance). La **répartition est automatique** : assurance du contrat, **intérêts du mois** (capital restant × taux mensuel), puis **capital** (le reste) ; le bouton **« Répartir automatiquement »** la recalcule et chaque part (capital, intérêts, assurance, frais / pénalités) reste modifiable. Si les parts sont saisies à la main, leur somme doit correspondre au montant versé et le capital ne peut pas dépasser le capital restant dû. Un versement peut être modifié (✎) ou supprimé (×) : le capital restant dû, les mensualités restantes et la progression sont recalculés.
- **Suivi du remboursement** : progression (barre et %), capital remboursé, intérêts payés, assurance payée, frais, total versé, capital restant dû, **mensualités encore à verser** (calculées sur le capital restant), prochaine échéance, dernier versement, et l’**historique des versements** avec le **solde restant après chaque versement**. Un emprunt soldé passe au statut **Remboursé**.
- **Modification et suppression** : chaque emprunt peut être modifié (✎) ou supprimé (🗑) ; supprimer un emprunt retire aussi ses versements.

### Renting financier (voiture / véhicule)

La **formule de financement** d’un emprunt peut être **Prêt / crédit classique** (par défaut) ou **Renting financier (voiture / véhicule)**. Le renting financier est un accord entre la société de leasing (ou l’organisme prêteur) et l’acheteur (le foyer ou un membre) portant sur un **montant à financer**, une **durée de 1 à 60 mois maximum**, une **valeur de rachat du véhicule en fin de renting** et des **loyers fixes** échelonnés sur toute la durée.

- **Champs propres au renting** : type de véhicule (**Voiture** ou **Véhicule / Moto** uniquement), **montant à financer**, taux annuel, **durée limitée à 60 mois**, **premier loyer**, **valeur de rachat (fin de renting)**, **taux de TVA** et **loyer mensuel hors assurance**. Les libellés du formulaire s’adaptent (montant à financer, loyer, premier loyer, « Calculer le loyer ») et la valeur de rachat n’apparaît que pour un renting.
- **Montants hors TVA** : montant à financer, premier loyer, loyer mensuel et valeur de rachat sont saisis **HTVA**. Le taux de TVA (21 % proposé par défaut) n’influence pas l’amortissement : il sert à afficher le **loyer TVAC** et le coût total TVAC à titre d’information.
- **Premier loyer** : montant hors TVA de la première échéance, souvent majoré (facultatif : vide ou 0 → identique au loyer mensuel). Il est **hors capital** : c’est un apport versé avant les loyers mensuels, qui n’amortit rien et n’a donc pas à couvrir d’intérêts. Un renting avec premier loyer dure au moins 2 mois.
- **Calcul du loyer** : laissé vide, le loyer constant est calculé pour couvrir le **capital engagé** (`montant à financer − valeur de rachat` actualisée). Avec un premier loyer distinct, il reste `durée − 1` loyers (le premier loyer occupe la première échéance) : un taux à 0 % donne `(montant à financer − valeur de rachat) ÷ (durée − 1)` ; un taux positif donne une annuité constante sur `durée − 1` échéances.
- **Taux annuel déduit du loyer (formule TAUX d’Excel)** : dans un renting, le loyer est la donnée du contrat et le taux en découle : `=TAUX(nb de loyers; loyer; montant à financer; −valeur de rachat) × 12` (taux mensuel résolu par dichotomie tel que `capital = loyer × (1 − (1 + r)^−n) / r + rachat × (1 + r)^−n`). Dès qu’un loyer est saisi, le champ « Taux annuel » affiche ce taux déduit (le taux saisi est remplacé par celui du loyer). Un loyer qui ne couvre pas le capital au taux 0 % est refusé. Laissez le loyer vide pour calculer le loyer à partir d’un taux.
- **Répartition intérêts / capital** : à chaque loyer mensuel, `intérêts = capital restant × taux mensuel` (part qui **diminue** de mois en mois) et `capital = loyer − intérêts` (part qui **augmente**). L’aperçu affiche le taux déduit, le premier et le dernier loyer décomposés, ainsi que le loyer hors assurance HTVA et TVAC, le loyer avec assurance, le premier loyer HTVA/TVAC (mention « apport hors capital »), les intérêts totaux prévus, la valeur de rachat HTVA/TVAC et le **coût total prévu du renting HTVA et TVAC (rachat compris)**.
- **Échéancier** : la première ligne est le **1er loyer** (badge « 1er loyer », intérêts et capital à zéro, capital restant inchangé), suivie des loyers fixes qui amortissent le capital entier ; la part d’intérêts est calculée sur le capital restant (valeur de rachat comprise) au taux annuel déduit du loyer et la part de capital amortit le montant financé — les intérêts baissent et le capital monte à chaque échéance. La dernière échéance ramène le capital restant à la **valeur de rachat** (ajustement au centime) et une ligne **Rachat** apparaît ensuite dans l’échéancier, à la date d’échéance de l’option d’achat (un mois après le dernier loyer). Lorsqu’un taux de TVA est renseigné, l’échéancier ajoute les colonnes **TVA** et **Loyer TVAC** (informatif) et le récapitulatif donne le total TVA et le coût total TVAC. La progression est mesurée sur le **capital amorti** (montant à financer − valeur de rachat).
- **Versements** : le premier loyer est enregistré comme part « **premier loyer (apport)** » : il ne réduit pas le capital restant dû. Les loyers suivants se répartissent comme les mensualités d’un crédit (intérêts du mois puis capital, assurance du contrat comprise). Le **capital restant dû** inclut la valeur de rachat non encore payée ; les **loyers restants** correspondent aux échéances de l’échéancier non encore couvertes par le capital remboursé.
- **Levée de l’option d’achat** : lorsque tous les loyers sont réglés, la carte passe au badge **Rachat à lever** (ou « Fin de renting ») et affiche le bouton **🔑 Lever l’option d’achat**. La fenêtre de versement est alors préremplie avec la **valeur de rachat**, affectée au capital **sans intérêts** (montant modifiable, frais éventuels possibles). Un versement de la valeur de rachat solde l’emprunt, qui passe au statut **Remboursé**. Un remboursement anticipé du capital amorti est également possible : il ne reste alors que la valeur de rachat.

## Projets du ménage et des membres

L’écran **Projets** (menu latéral, **sous Emprunts**, séparé par un trait) gère tous les **projets de vie** du foyer et de ses membres : mariage, fête d’anniversaire, club de sport ou course à pied, cours de danse ou autre activité artistique, voyage, célébration religieuse (toutes religions), achat d’un bien en Belgique ou à l’étranger, achat d’un véhicule, projet professionnel, projet privé…

- **Périmètre** : un projet est **commun au foyer** (« Commun (foyer) ») ou **individuel** (rattaché à un membre). Les **chips** sous la barre de recherche filtrent la liste par périmètre (`Tous les projets`, `Commun (foyer)`, nom du membre) ; la **recherche** porte sur le nom, le type, l’objectif, la note, le périmètre, le statut et la priorité.
- **Champs d’un projet** : nom, **type d’activité** (liste déroulante de suggestions — Vie / famille, Sport, Artistique, Voyage, Célébration religieuse, Achat immobilier (Belgique), Achat immobilier (étranger), Achat véhicule, Professionnel, Privé — complétée par les types déjà utilisés et par l’option **« Autre type (préciser)… »** qui ouvre un champ de saisie libre : votre propre type est conservé et proposé ensuite), objectif, **priorité** (Haute, Moyenne, Basse), **statut** (À l’étude, En cours, Réalisé, Abandonné), **budget prévu** (alloué ou attendu), **montant dépensé / engagé**, **seuil de dépassement accepté** (10 % par défaut), **date de début** (facultative), **date cible** et note.
- **Étapes et phases** : chaque projet peut contenir des étapes ordonnées (libellé, date prévue, montant prévu, note, case **réalisée**). La carte affiche l’avancement (`réalisées / total`, pourcentage) et le total chiffré des étapes par rapport au budget ; une étape se coche directement sur la carte, se modifie (✎) ou se supprime (×).
- **Budget et seuil de dépassement** : la jauge de consommation est graduée jusqu’à la **limite acceptée** (`budget + seuil %`) et un trait vertical marque le budget prévu. Elle passe en **orange** dès que la dépense dépasse le budget et en **rouge** lorsque le seuil accepté est dépassé ; le montant du dépassement est alors affiché. Rien n’est bloqué.
- **Assistant d’adéquation** : l’assistant compare l’**effort mensuel** (besoin de trésorerie ÷ mois restants jusqu’à la date cible) au **revenu net mensuel** de référence — somme des revenus nets des membres pour un projet commun, revenu du seul membre pour un projet individuel (données de la situation sociale, voir « Situation sociale d’un membre »). Verdict : **Réalisable sur l’épargne**, **Très confortable** (≤ 10 %), **Confortable** (≤ 25 %), **Tendu** (≤ 40 %), **Risqué** (> 40 %), **Échéance dépassée**, **Budget couvert**, **Échéance non définie** ou **Revenus non renseignés**. Le bouton **« Évaluer l’adéquation »** et l’aperçu en direct donnent le reste à financer, l’épargne mobilisable, le reste après épargne, l’effort mensuel, la part du revenu net et le seuil accepté.
- **Vue générale** : KPI en tête (nombre de projets dont en cours / réalisés, budget total, dépensé et part du budget, reste à financer et projets en dépassement), puis une carte par projet (type, périmètre, date cible, priorité, statut, budget, adéquation, étapes). Le classement place les projets **En cours** d’abord, puis **En pause**, **À l’étude**, **Réalisé** et **Arrêté**, puis par priorité et date cible.
- **Filtre de périmètre** : le sélecteur **Périmètre** de la barre d’outils filtre les projets sur **Ménage (tous)**, **Commun (foyer)** ou **un membre** du ménage (le nombre de projets est rappelé dans chaque option). Il se combine avec la recherche.
- **Suivi du projet** : une fois créé, un projet se pilote depuis sa carte : **▶ Lancer** (statut En cours, date de lancement), **⏸ Geler** (statut En pause, reprise possible plus tard), **▶ Reprendre**, **🏁 Réalisé** (clôture), **⛔ Arrêter** (fenêtre demandant un **motif facultatif**) et **↻ Rouvrir**. Le statut suit ces actions (À l’étude, En cours, En pause, Réalisé, Arrêté) ; la carte affiche les dates clés (lancé le, gelé le, clôturé le), le **motif d’arrêt** et la **chronologie** des actions.
- **Automatisation** (bouton **⚙ Automatiser**) : le système crée préremplis les éléments que le projet génère, puis les rattache au projet (« Éléments liés au projet », avec lien vers l’écran) : **bien au patrimoine** pour un achat immobilier (nom, type, valeur d’achat, année, propriétaire à choisir), **emprunt du véhicule** pour un achat auto, **voyage** pour un projet Voyage, **compte d’épargne dédié** (« Projet : nom », objectif = budget) pour tous les projets. Rien n’est imputé ni prélevé : la fiche est créée, vous la complétez dans son écran.

- **Épargne du périmètre et liquidité** : l’assistant tient compte de l’état des **comptes du ménage**. Pour un projet **commun**, seuls les **comptes communs** sont pris en compte ; pour un projet **individuel**, seuls les **comptes du membre**. L’**épargne mobilisable** (compte courant, épargne, compte spécial) est un **levier** : elle réduit le besoin de financement (`reste à financer − épargne disponible`) et peut rendre le projet **Réalisable sur l’épargne** (aucun effort mensuel). Les comptes à délai sont signalés par un **avis** — le système ne gère pas ces délais, il alerte :
  - **gestion discrétionnaire** : *avis de risque* — les fonds ne se libèrent pas dans l’heure (demande écrite à la banque, signatures, délai) ; anticipez la demande avant l’échéance ;
  - **compte titre / crypto** : *avertissement* — vente au cours du marché puis virement (quelques jours ouvrés), montant non garanti ;
  - **compte gelé ou bloqué** : *avertissement* — montant non mobilisable, exclu de l’épargne du projet ;
  - **épargne totale insuffisante** : le complément devra venir des revenus ou d’un financement ;
  - aucun compte du périmètre : l’épargne n’est pas prise en compte.
  Aucun prélèvement n’est exécuté sur les comptes : ce sont des avis.
- **Suppression** : supprimer un projet retire aussi ses étapes ; aucune migration rétroactive n’est appliquée aux données existantes.

## Voyages du ménage et des membres (option facultative)

L’option **Voyages** (menu latéral, sous Projets) est **pilotée par le plugin Voyages**, désactivé par défaut : activez-la dans **Paramètres › Plugins**. Activée, elle affiche les voyages passés, en cours et à venir, données déjà en base reprises ; désactivée, toute l’option disparaît, données conservées. Les fiches historiques décrites ci-dessous (statuts, projet lié, souvenirs) restent la base de données de l’option refondue.

- **Champs** : nom, **destination** et **pays**, **type de voyage**, **périmètre** (commun au foyer ou membre), **dates de départ et de retour**, **budget prévu** et **montant dépensé**, **nombre de voyageurs**, **moyen de transport**, **statut** (Projet, En cours, Terminé, Annulé), **note** de 0 à 5 étoiles et note libre.
- **Calculs** : durée en **jours** et **nuits**, reste à dépenser, part du budget consommée et **dépassement** signalé si le dépensé dépasse le budget. La carte affiche une jauge de budget (corail en dépassement).
- **Vue** : KPI (voyages et terminés, jours de voyage et destinations, budget total, dépensé et part du budget), **recherche** (nom, destination, pays, type, transport, notes, statut, projet), **filtre de périmètre** (tout le ménage, commun, membre) et cartes (dates, durée, voyageurs, transport, étoiles, projet d’origine).
- **Un voyage est d’office un projet** : créer un voyage crée le **projet lié** (catégorie « Voyage », même budget, dépensé, dates, périmètre, note) et les deux fiches restent **synchronisées** — modifier le voyage (budget, dépensé, dates, nom, périmètre, statut) met à jour le projet, et modifier le projet (ou son statut) met à jour le voyage. Correspondance des statuts : Projet ↔ À l’étude, En cours ↔ En cours, Terminé ↔ Réalisé, Annulé ↔ Arrêté.
- **Budget et couverture dans Projets** : l’aspect budgétaire du voyage (jauge, seuil de dépassement, étapes, assistant d’adéquation) se consulte dans l’écran **Projets** ; la carte du voyage propose le lien « Budget & couverture dans Projets » qui ouvre Projets filtré sur le projet. **Le suivi du voyage se fait dans Voyages**.
- **Analyse de financement** : le système évalue si les **fonds des comptes du périmètre** (comptes communs pour un voyage du foyer, comptes du membre pour un voyage individuel) permettent le voyage : épargne mobilisable, comptes à délai (titres/crypto, gestion discrétionnaire), comptes gelés, effort mensuel restant comparé au revenu net jusqu’à la date de retour. L’aperçu s’affiche dans la fenêtre du voyage (« Analyser le financement ») et sur la carte.
- **Souvenirs** : un voyage **Terminé** ou **Annulé** reste affiché à titre informatif (badge « Souvenir », bordure pointillée, note en étoiles, notes) sans analyse de financement.
- **Suppression** : supprimer un voyage supprime le projet qu’il a créé ; un projet préexistant (voyage créé par l’automatisation d’un projet) est conservé. Supprimer un projet supprime le voyage lié. Un projet de type Voyage peut aussi créer le voyage automatiquement (bouton **⚙ Automatiser** du projet).

## Modules internes : Projets, Voyages, Loisirs & activités, Protection, Santé, Fiscal, Pension et Milow

GestiMénage peut grandir par **modules internes enfichables**, activables par foyer dans **Paramètres › Plugins**, sans alourdir le cœur famille, ménage et comptes. Seuls les modules livrés avec l’application et présents dans la liste blanche du code sont chargés ; aucun plugin tiers téléchargé n’est exécuté. Un module désactivé disparaît du menu et de la Vue d’ensemble, ses données sont conservées, et un module en erreur n’empêche pas l’application de démarrer. Architecture et contrat : [docs/MODULES.md](docs/MODULES.md).

Deuxième module, **Voyages** (désactivé par défaut) : refonte de l’ancien écran Voyages en une seule option pilotée par le plugin, **intégrée dans l’application** — barre latérale visible, mêmes cartes, badges, jauges et formulaires que le reste de GestiMénage, sans page supplémentaire. Activée, elle affiche les voyages passés, en cours et à venir, données déjà en base reprises sans perte, avec **dépensé et reste calculés depuis les opérations réelles rattachées** — on rattache une dépense déjà encodée au lieu de ressaisir un montant, donc aucun double comptage — et tuile « Prochain voyage » sur la Vue d’ensemble. Chaque voyage est un **dossier complet** : statut modifiable (Idée à Terminé), modification, suppression et archivage (distinct du statut : hors liste et totaux, consultable dans Archives, désarchivage sans perte), **sources de financement ouvertes** même hors base (voyage gagné, emprunt, épargne, compte commun non renseigné) avec rattachement facultatif à une opération ou un compte, **équilibre forcé** indicatif pour les voyages anciens non traçables, **étapes** avec budgets, infos pratiques (agence, compagnie, aéroports, réservation, commentaires) et souvenirs en liens d’albums. Désactivée, toute l’option disparaît, données conservées.

Premier module de la famille, **Projets** (désactivé par défaut, même approche) : refonte de l’ancien écran Projets en une seule option pilotée par le plugin, intégrée au shell, en tête de **Projets & Loisirs**. Gestion de projet dans un cadre ménage : objectif concret en une phrase, type (Maison, Jardin, Équipement, Administratif, Famille, Autre), responsable et membres concernés, statut modifiable (Idée, Planifié, En cours, En pause, Terminé, Annulé), **jalons attribués** déplaçables et triables par date cible, à double statut tâche (à faire, en cours, fait) et montant (devis proposé, devis validé, payé en acompte ou en totalité), validation du jalon fait, bouton Payer (la totalité passe la tâche à « Fait ») et **clôture définitive** des jalons faits et payés en totalité — libellé « 🔒 Clôturé définitivement », modification, suppression et retrait du paiement bloqués côté interface et serveur, réouverture explicite du gestionnaire confirmée et tracée (qui, quand, note) avec reclôture explicite ou automatique, acompte jamais verrouillé, budget estimé inchangé et tuile **budget sur base des devis** avec déviance, dépenses réelles sans double comptage (opérations existantes rattachées avec recherche, opérations extra carte Visa/Mastercard ou espèces, paiements de jalons), **financement ouvert** (épargne, compte commun, emprunt, prime ou aide, revente, participation…), **équilibre forcé** indicatif pour les anciens projets sans détails, **retour sur investissement** optionnel (coût total, gain estimé par an, délai de retour indicatif), **baromètre graphique de santé** sur carte et fiche (avancement, délais, budget, en vert / orange / rouge avec libellés textuels), souvenirs en liens, gestion complète modifier, supprimer, archiver, filtres par période, statut et responsable, et tuile « Prochains jalons » sur la Vue d’ensemble. Les projets déjà en base, leurs étapes, leur suivi et leurs liens — voyage lié compris — sont repris sans perte ; désactivée, l’option disparaît, données conservées.

Troisième module, **Loisirs & activités** (désactivé par défaut, même approche) : refonte de l’ancien écran en une seule option pilotée par le plugin, intégrée au shell. Chaque activité est un **dossier** : type (Sport, Culture, Musique, Cours, Club, Sortie, Autre), membre concerné ou famille entière, statut modifiable (Idée, Inscrit, En cours, En pause, Terminé, Annulé), rythme ponctuel ou récurrent avec jour, horaire, lieu et saison, budget par saison ou par an, dépenses réelles rattachées de façon facultative, **financement ouvert** (participation, remboursement mutuelle ou employeur, activité offerte, compte commun…), **équilibre forcé** indicatif, souvenirs en liens, gestion complète modifier, supprimer, archiver, filtres par période, membre et type, et tuile « Activités en cours » sur la Vue d’ensemble. Les abonnements, cartes et cours déjà en base, avec leur historique, sont repris sans perte ; désactivée, l’option disparaît, données conservées.

Quatrième et cinquième modules, **Protection** et **Santé** (même approche, famille *Protection & santé*) : refonte des anciennes options Assurances et Santé en deux plugins intégrés au shell. Au premier passage, leur activation reprend l’ancien réglage des sections (actives par défaut) ; ensuite, elle se pilote dans **Paramètres › Plugins**. La branche Protection & Santé ne s’affiche que si au moins un des deux plugins est activé. **Protection** : compagnies et courtiers, dossier par police (type, numéro, membre, titulaire, dates, renouvellement, prime et équivalents mensuel/annuel, couverture), statut modifiable, historique du contrat, documents en liens, dépenses rattachées facultatives sans double comptage — primes théoriques et dépenses réelles jamais additionnées —, gestion complète modifier, supprimer, archiver, filtres et tuile « Prochains renouvellements ». **Santé** : praticiens de la famille, ligne du temps médicale par membre (type, statut, dates, prochain suivi, diagnostic, traitement), documents en liens, dépenses rattachées facultatives, gestion complète, filtres par membre et type, accès filtré depuis Mon ménage et tuile « Prochains suivis ». Les compagnies, polices, historique, praticiens et entrées déjà en base sont repris sans perte ; désactivée, chaque option disparaît, données conservées.

Sixième module, **Fiscal** (désactivé par défaut, même approche) : imposition belge **générale**, pour n'importe quel ménage — salarié, indépendant, pensionné, revenus locatifs ou autres, enfants à charge, déclaration commune ou séparée — avec les liens au ménage au centre. Branche *Fiscalité* affichée seulement si le plugin est sélectionné. Dossier par année de revenus : statut, revenus par membre, précompte, versements anticipés, réductions, résultat, échéances, compte, gestion complète et archivage. **Import du document officiel** (avertissement-extrait de rôle ou déclaration) : montants lisibles proposés avec résumé, toujours à relire et corriger avant validation, scan ou PDF chiffré dit clairement, fichier non hébergé, saisie manuelle toujours possible. Checklist de préparation selon les situations du foyer, comparaison d'une année à l'autre avec graphique et écarts expliqués, avis d'optimisation **indicatifs** chiffrés en ordre de grandeur et estimateur simple — pas un avis fiscal officiel, aucune promesse de gain —, opérations du foyer rattachées sans double comptage et tuile « Échéances fiscales ».

Septième module, **Pension** (désactivé par défaut, même approche, branche *Fiscalité & Pension*) : dossier par membre actif — salarié, indépendant, fonctionnaire, chômeur, maladie — avec **guidance pas à pas** pour recopier depuis **mypension.be** après connexion **itsme par l’utilisateur lui-même** (aucun code demandé ni stocké, aucune connexion automatique ; encodage manuel complet toujours possible). Première date possible, âge légal, date choisie, montants estimés, carrière, **piliers complémentaires** (épargne pension, assurance groupe, rente…), puis **prédictif du foyer** : somme nette encore à percevoir, train de vie minima/maxima depuis les opérations réelles, comparaison des dates de départ, taux de remplacement, impact sur le bilan du ménage, emprunts restant à solder, épargnes simulées prudemment sur hypothèses affichées et modifiables. **Avis préventifs indicatifs** : trou de revenu sans pilier chiffré avec l’épargne mensuelle pour le couvrir, piliers existants mis en évidence, rappel annuel de rafraîchissement des données officielles. Chaque pilier a un mode de comptage explicite (rente comptée, capital étalé compté ou informatif seulement, jamais les deux additionnés) et le dossier affiche **malus, bonus et conditions** de carrière avec progression et avis. Aucun calcul officiel reproduit, aucune promesse ; tuile « Première date de pension ». Le volet **Pension** léger de la fiche membre garde l’essentiel, le plugin garde le détail.

Huitième module, **Milow — Assistant** (désactivé par défaut, lecture seule) : petit assistant du ménage, avatar flottant reprenant à l'identique l'image de Muse (personnage crème pelucheux, lunettes de soleil noires, pull et short en maille verte ; WebP transparent animé en CSS, fondu dans l'écran sans fond opaque ni carré, fond clair comme fond sombre, image statique si mouvement réduit) dans tout le shell, panneau de chat intégré et vue complète. Ses gestes sobres suivent l'échange : repos vivant (respiration, léger balancement), écoute pendant la frappe, réflexion pendant le calcul, petit geste de réussite, clarification interrogative, incompréhension douce, salutation à l'ouverture et au revoir à la fermeture. Il répond, chiffres et sources à l'appui, aux questions naturelles sur les liens du foyer (« qui est mon conjoint ? », « qui vit ici ? », « qui sont les enfants ? », « qui paie quoi ? ») en distinguant fait encodé, déduction présentée comme telle à confirmer (jamais retenue sans accord, jamais tirée du seul nom de famille) et information absente avouée, ainsi que sur la composition du foyer, les soldes, les opérations (mois d'imputation, pivot), les dépenses par catégorie et par membre avec graphique, les emprunts, les projets (estimé, devis, dépenses réelles sans double comptage) et les modules activés, avec tableaux, liens vers l'écran concerné, questions suggérées, historique par foyer et par utilisateur, dialogue consenti (identité du compte, membre lié et souvenirs uniquement après accord, visibles et effaçables) et **export PDF** recalculé côté serveur. Moteur **local déterministe** dans le MVP : aucun appel réseau, aucune clé API stockée, aucune écriture dans les données du ménage ; un module désactivé reste invisible. Fournisseur IA externe, voix et écriture confirmée sont des phases suivantes, à décider explicitement.

## Portraits, arbre de la famille et animaux du foyer

Dans **Mon ménage** :

- **Portrait d’un membre** : onglet **Identité** de la fiche membre → bloc « Portrait du membre » → **Choisir une photo** (PC, tablette ou GSM ; sur téléphone, la galerie ou l’appareil photo est proposé). L’image est **recadrée à 480 px** dans le navigateur avant l’envoi, donc légère. Le sélecteur **Style** choisit **Photo** ou **Dessin animé** : le rendu cartoon est un filtre affiché par-dessus la photo (réversible, sans modifier l’image). Sans photo, les **initiales** du membre s’affichent.
- **Arbre de la famille** : organigramme du foyer — parents en haut, enfants en dessous, animaux au pied de l’arbre — avec portrait, place dans la famille et âge. Un clic sur une personne ouvre sa fiche. L’arbre est **replié par défaut** : le bouton **Afficher l’arbre / Replier l’arbre** l’étend ou le masque pour dégager la page.
- **Animaux du foyer** : chiens, chats, lapins, hamsters, cochons d’Inde, perroquets, perruches et tortues terrestres (liste fermée) — nom, race, sexe, date de naissance, arrivée, robe, membre rattaché, photo et notes.

## Vie du foyer : évènements et départ d’un membre

Dans **Mon ménage**, le panneau **Évènements de vie du ménage** garde la trace des moments importants, heureux ou tristes : **Arrivée, Naissance, Adoption, Mariage, Déménagement, Départ, Décès, Séparation, Autre**, avec date, intitulé, membre concerné (facultatif), **ton** (heureux 🎉, neutre 📌, triste 🕯) et note. Chaque évènement se modifie ou se supprime.

Le bouton × d’un membre ouvre la fenêtre **Faire quitter le foyer** : date, **motif** (Départ volontaire, Études / indépendance, Mise en couple, Séparation, Décès, Autre) et note. Le membre devient inactif, ses comptes sont archivés, sa part de copropriété est retirée et un évènement est consigné automatiquement avec le ton correspondant (études et mise en couple = heureux, décès et séparation = triste).

## Protection (assurances) : contrats, primes et vue « hélicoptère »

L’option **Protection** (menu latéral, famille *Protection & santé*, pilotée par le plugin Protection dans Paramètres › Plugins ; active au premier passage si l’ancienne section Assurances l’était) répond à deux questions : **ce que l’on paie** et **sur quoi l’on est vraiment assuré**.

- **Compagnies, courtiers & agences** : assureur, courtier, agence, banque / bancassurance, comparateur — contact, téléphone, e-mail, adresse, site, notes.
- **Polices** du ménage ou d’un membre : type parmi **Assurance vie, Assurance décès, Incendie, Habitation / Maison, Perte de salaire, Garantie de revenu, Assurance groupe, Assurance complémentaire (hospitalisation), Voiture / Véhicule, Assistance mobilité, Assistance juridique, Protection juridique, Assurance voyage, Assurance animaux, Assurance scolaire, Épargne-pension, Autre** ; numéro de police, souscripteur, assureur, courtier, **prime** et **fréquence** (mensuel, trimestriel, semestriel, annuel, unique), jour de paiement, statut (active, suspendue, résiliée, échue), dates, **garanties principales** (« sur quoi je suis assuré »), nature d’opération liée et notes.
- **Équivalent mensuel et annuel** calculés automatiquement selon la fréquence ; seules les polices **actives** comptent dans les totaux.
- **Historique par police** : souscription, avenant, renouvellement, revalorisation, changement de bénéficiaire, résiliation, sinistre — avec date, prime à cette date et note.
- **Vue hélicoptère** : KPI (polices, primes / mois, coût annuel, sociétés), recherche, filtres par périmètre et par type, et panneau comparant les **primes théoriques** aux **dépenses réellement enregistrées** de l’année (la nature « Assurances » est mise en évidence), avec répartition par type de police et par membre.

## Loisirs & activités : abonnements, cartes et cours

L’option **Loisirs & activités** (menu latéral, famille *Projets & loisirs*) est **pilotée par le plugin Loisirs**, désactivé par défaut : activez-la dans **Paramètres › Plugins**. Elle gère les abonnements et loisirs du ménage ou d’un membre ; les fiches historiques décrites ci-dessous restent la base de données de l’option refondue.

- **Catégories** : Sport, Arts, Cinéma, Danse, Activité extra-scolaire, Abonnement, Autre. **Formules** : Abonnement, Carte de fidélité, Cours, Stage, Entrée libre, Autre.
- **Champs** : organisme / club, lieu, adresse, téléphone, site, **coût** et **fréquence** (mensuel, trimestriel, semestriel, annuel, par séance, unique), **budget consacré** sur l’année, nature d’opération liée, statut (actif, en pause, terminé, résilié), dates et notes.
- **Historique par activité** : inscription, renouvellement, changement de formule ou de tarif, interruption, reprise, fin — avec date, montant et note.
- **Lien avec les dépenses** : coût mensuel et annuel, budget consacré, dépenses de l’année dans les natures **Loisirs** et **Activités**, répartition par catégorie et par membre.

## Santé : praticiens et ligne du temps médicale

L’option **Santé** (menu latéral, famille *Protection & santé*, pilotée par le plugin Santé dans Paramètres › Plugins ; active au premier passage si l’ancienne section Santé l’était) suit la santé des **membres humains** du foyer :

- **Praticiens de la famille** : médecin traitant, généraliste, spécialiste, pédiatre, kinésithérapeute, dentiste, ophtalmologue… avec spécialité, lieu, téléphone, e-mail, adresse et notes. Retirer un praticien conserve les entrées du suivi qui le mentionnaient.
- **Ligne du temps médicale par membre** : pour chaque membre, les **pathologies, maladies, traitements, hospitalisations, chirurgies, vaccinations, allergies et suivis** — avec dates de début et de fin, statut (en cours / terminé), praticien, diagnostic, traitement suivi et notes. Filtres par membre et par type, recherche plein texte ; les suivis en cours s’affichent en premier.
- **Fiche médicale du membre** : dès qu’un membre est sélectionné, une synthèse apparaît : pathologies et antécédents, traitements suivis, allergies, praticiens impliqués.
- Depuis **Mon ménage**, le bouton **Santé** d’un membre ouvre l’écran filtré sur lui.

## Menu latéral et options des sections

Le menu latéral est organisé en **cinq familles** : **BUDGET DU FOYER** (Vue d’ensemble, Opérations, Récurrences), **FOYER & PATRIMOINE** (Mon ménage, Comptes, Patrimoine, Locations & rentes, Emprunts), **PROTECTION & SANTÉ** (Protection, Santé — branche affichée seulement si au moins un des deux plugins est activé), **FISCALITÉ** (Fiscal — branche affichée seulement si le plugin est activé) et **PROJETS & LOISIRS** (Projets, Voyages, Loisirs & activités). **Aide**, **Nouveautés** et **Support** sont des icônes de la **barre du haut**, à côté de la boîte à outils. **Paramètres** est placé **au fond de la colonne**, séparé du reste par un **trait linéaire**.

### Replier une famille d’options (panneau latéral allégé)

Chaque légende de famille (**BUDGET DU FOYER**, **FOYER & PATRIMOINE**, **PROTECTION & SANTÉ**,
**PROJETS & LOISIRS**) est un **bouton** : un clic la replie ou la déplie, le chevron
indique l’état. Le choix est **mémorisé dans le navigateur** (`gestimenage_nav_familles`), donc retrouvé à la
prochaine visite.

- Au **premier affichage**, seule la famille de l’écran en cours est ouverte : le menu tient en quelques lignes.
- Le bouton **« Tout replier / Tout déplier »**, en tête du menu, agit sur les quatre familles d’un coup.
- Un **lien qui change d’écran** (alerte, bouton « Projets », raccourci) **ouvre la famille concernée** : on
  n’atterrit jamais sur une entrée restée repliée.
- Quand la famille de l’écran en cours est repliée, sa légende reste **mise en évidence**.
- Rien n’est envoyé au serveur : c’est une préférence d’affichage, sans effet sur les données ni sur les
  options des sections.

Le panneau **Visuel › Options des sections** active ou masque la section facultative **Emprunts**. Les options **Projets**, **Voyages**, **Loisirs & activités**, **Protection** et **Santé** se pilotent dans le thème **Plugins** des Paramètres. Une section ou un plugin désactivé disparaît du menu ; ses données sont conservées et réapparaissent dès la réactivation. Si la vue affichée est masquée, l’application revient à la Vue d’ensemble ; le titre d’une famille sans aucune entrée visible disparaît.

## Multi-clients : un espace et une base par client

GestiMénage peut servir **plusieurs clients depuis la même installation**. Chaque client a **son espace**,
**sa base de données** et **son compte** ; rien ne se mélange.

### Ce que contient le dossier `instance/`

| Chemin | Rôle |
| --- | --- |
| `instance/annuaire.db` | **Annuaire** : espaces, comptes (empreinte scrypt), demandes, sessions, abonnements, versements. C’est sa seule présence qui **active** le multi-clients. |
| `instance/clients/<clé>.sqlite3` | **La base d’un espace** (les données budgétaires du client). |
| `instance/backups/<clé>/` | **Ses sauvegardes** (rétention et automatisation propres à chaque espace). |
| `instance/tickets.db` | La file d’**assistance** client ↔ éditeur. |
| `instance/clients/archives/<clé>-<horodatage>/` | Un espace supprimé : sa base et ses sauvegardes sont **rangées** là, jamais effacées. |

Sans `annuaire.db`, l’application reste exactement le **mono-ménage** historique (une base, un mot de passe).

### Rôles

- **gestionnaire** : accède à l’application cliente de **son espace** uniquement.
- **super-admin** (l’éditeur) : accède à la **console d’administration** `/admin` (demandes, espaces, comptes,
  tickets, facturation, nouveautés) et peut ouvrir **son propre espace ménage** (bouton « Ouvrir mon espace
  ménage »).

La séparation est stricte : un gestionnaire qui demande `/admin` ou `/api/admin/…` reçoit un refus (403) ; un
super-admin sans espace sélectionné est dirigé vers l’administration. La clé de l’espace est portée par la
session et **recontrôlée à chaque requête** : la modifier dans le cookie invalide la session au lieu d’ouvrir
l’espace d’un autre. Un **espace suspendu**, un **compte désactivé** ou un **mot de passe réinitialisé**
ferment immédiatement les sessions concernées.

### Demande d’espace

Depuis l’écran de connexion, le lien **« Demander un espace »** envoie une demande (e-mail, nom, foyer, besoin).
Elle n’ouvre **aucun accès** : dans l’administration, on l’**accepte** (l’espace, sa base et le compte sont créés,
un **mot de passe provisoire** est affiché une seule fois) ou on la refuse.

### Passer le ménage existant en multi-clients

```powershell
# 1) simulation : montre le plan sans rien écrire
.venv\Scripts\python tools\migrer_multiclient.py --email john.lanuit@gmail.com --cle lanuit --nom "Mon ménage" --simulation
# 2) migration réelle
.venv\Scripts\python tools\migrer_multiclient.py --email john.lanuit@gmail.com --cle lanuit --nom "Mon ménage"
```

Le script crée l’annuaire, **copie** la base dans `instance/clients/lanuit.sqlite3`, reprend l’**empreinte du mot
de passe existant** pour un compte super-admin rattaché à cet espace, et range les sauvegardes déjà présentes dans
`instance/backups/lanuit/`. **La base d’origine n’est ni modifiée ni supprimée** : pour revenir en arrière, il
suffit de supprimer `instance/annuaire.db`.

Créations en ligne de commande (sans passer par l’interface) :

```powershell
.venv\Scripts\python tools\creer_admin.py --email moi@exemple.be --provisoire
.venv\Scripts\python tools\creer_societe.py --nom "Famille Dupont" --email dupont@exemple.be --provisoire
```

### Sauvegardes en multi-clients

Chaque espace a **son dossier** `instance/backups/<clé>/` : sa rétention, sa fréquence automatique et son alerte
système. La sauvegarde automatique parcourt **tous les espaces actifs**. En administration, `GET
/api/admin/espaces/<clé>/exporter` télécharge une copie cohérente de la base d’un client.

## Facturation : abonnement, paiements et relances (administration)

Onglet **Facturation** de l’administration (`/admin`). Chaque espace client a **sa tuile**, qui réunit tout :

- **Abonnement saisi en une fois** : formule, montant, cycle (**mensuel, trimestriel, semestriel, annuel**),
  début, prochaine échéance, statut, mode de paiement, communication / référence, notes.
- **Modifier un abonnement en cours (montant)** : un champ **date d’effet** accompagne le formulaire. Changer le
  montant (ou le cycle, ou la formule) **ouvre une période tarifaire** au lieu d’écraser le passé : les échéances
  déjà dues gardent leur montant et le retard constaté ne bouge pas. L’historique des tarifs s’affiche sous le
  formulaire.
- **Échéancier** : une ligne par échéance depuis le début de l’abonnement, avec le montant attendu, la part payée
  et l’état (**Payée**, **Partiellement payée**, **En retard — n jours**, **À échoir**). Un paiement solde d’abord
  la dette **la plus ancienne**, ce qui rend le dû et le retard lisibles sans comptabilité.
- **Paiements** : date, montant, moyen, référence, note — saisis en une fois, supprimables d’un clic (l’échéancier
  est recalculé aussitôt). Un paiement ne peut pas être daté dans le futur.
- **Relances** : dès qu’une échéance est en retard, trois niveaux sont proposés — **relance amiable**, **rappel
  ferme**, **mise en demeure** — le niveau suggéré montant d’un cran à chaque relance déjà adressée. Le texte est
  **calculé** depuis l’échéancier (montant dû, échéances en retard et jours, mode de paiement, IBAN, date limite)
  et reste modifiable. Envoi par **lettre PDF**, par la messagerie du poste (`mailto:`) ou **directement par
  SMTP**. Chaque relance est notée au journal de l’espace.
- **Expéditeur des relances** (réglages de l’onglet) : nom, e-mail, téléphone, IBAN, mention de bas de lettre, et
  serveur SMTP (serveur, port, expéditeur, mot de passe d’application — jamais renvoyé par l’API).

Revenu mensuel (abonnements actifs ramenés au mois selon le cycle), encaissé et **en retard** sont rappelés en
tête de l’onglet et sur le tableau de bord.

## Support, aide et nouveautés (barre du haut)

- **Aide** : centre d’aide intégré, construit à partir de `docs/AIDE-CLIENT.md` (fiches réunies par thème,
  sommaire, recherche). Pour corriger l’aide, on modifie ce Markdown.
- **Nouveautés** : journal des versions `data/journal_versions.json` (version, date, type, nouveautés /
  améliorations / correctifs), trié par version numérique décroissante.
- **Support** : tickets d’assistance client ↔ éditeur. On choisit une **nature** (incident, évolution, question,
  facturation, accès), un **sujet**, une **description**, l’**impact** et l’**urgence** : la **priorité est
  calculée** (matrice impact × urgence, plafonnée par la nature : une évolution n’est jamais prioritaire). Chaque
  ticket reçoit une référence `GM-AAAA-NNNN`. Le fil comporte les messages du client et de l’éditeur, plus des
  **notes internes** que le client ne voit jamais ; les changements de statut suivent des transitions propres à
  chaque rôle (le client peut confirmer une résolution ou rouvrir, pas déclarer son ticket résolu). Un ticket
  n’est visible que de l’espace qui l’a ouvert.

## Documentation fonctionnelle (analyse, glossaire, aide en ligne)

L’analyse fonctionnelle complète de l’application est disponible en deux formats :

- `docs/ANALYSE-FONCTIONNELLE.md` (Markdown, lisible dans VS Code et utilisable comme base d’aide en ligne) ;
- `docs/ANALYSE-FONCTIONNELLE.pdf` (PDF avec sommaire et signets).

Elle contient la présentation générale, le **glossaire**, la cartographie des écrans, le détail des fonctionnalités et des règles de gestion, le modèle de données, l’API REST, la sécurité, l’exploitation et le catalogue des tests.

La **charte graphique et les patterns d’interface** (tokens de couleur, typographie, thèmes et palettes, composants, mise en page, accessibilité, recettes d’ajout d’un écran) sont décrits dans `docs/DESIGN-UI.md`.

**Mise à jour automatique.** Les parties structurelles (écrans, routes API, tables SQL, catégories, variables de courriers, constats, tests) sont extraites du code par un générateur. À chaque évolution, exécuter :

```powershell
.venv\Scripts\python -m pip install -r requirements-docs.txt
.venv\Scripts\python tools\generer_analyse.py
```

Le test `tests/test_docs.py` (inclus dans la commande de vérification ci-dessous) échoue si le document n’est plus aligné sur le code : il suffit de relancer le générateur. Les sections narratives (règles, glossaire, fiches d’écran) s’éditent directement dans le Markdown avant de régénérer le PDF.

## Vérifier

```powershell
.venv\Scripts\python -m unittest discover -s tests -v
```

Les récurrences sont générées à la demande depuis l’écran **Récurrences**. Une même récurrence ne peut être générée deux fois pour le même mois.

### Transformer une opération en récurrence (bouton ↻ du tableau des opérations)

Dans l’écran **Opérations** (vue **Par ligne** comme vue **Par nature**), chaque recette ou dépense porte un bouton **↻** dans sa colonne d’actions : il transforme l’opération enregistrée en **récurrence mensuelle automatique**.

- La récurrence **reprend à l’identique** tous les champs de l’opération d’origine : type (recette ou dépense), libellé, montant, **jour du mois** (jour de la date de l’opération), origine / destinataire, membre, compte, **ventilation par nature** (un ou plusieurs postes) et **note**.
- Elle porte l’option **Auto** : **le mois suivant**, l’occurrence est créée automatiquement avec ces mêmes champs (jour ramené au dernier jour si le mois est plus court). L’opération d’origine en est la **première occurrence** : elle est liée à la récurrence (mention « ↻ Récurrence » dans la liste) et **n’est pas dupliquée** pour son propre mois.
- **Alerte anti-doublon** : avant de créer, l’application cherche une récurrence existante **identique** (même type, même libellé, même montant) ou **proche** (même libellé, même origine, ou même montant le même jour) — ainsi que la récurrence déjà créée depuis cette opération. Le cas échéant, un message détaille la ou les récurrences trouvées et demande au gestionnaire de **vérifier** ou de **créer quand même** (bouton « OK » pour forcer). Rien n’est créé sans confirmation.
- Un **transfert interne** ne peut pas devenir une récurrence (message explicite).
- Le gestionnaire **garde le contrôle** : la récurrence apparaît dans l’écran **Récurrences** (badge **Auto** et mention **Depuis opération**), où elle peut être modifiée (libellé, montant, jour, catégorie, origine, membre, compte, note, option Auto) ou supprimée à tout moment ; les occurrences déjà générées ne sont pas modifiées par l’édition.

### Récurrences « Auto » et mois en cours

Chaque modèle de récurrence possède une option **Auto**. Quand elle est cochée, le système crée automatiquement l’occurrence du mois en cours dès qu’on entre dans un nouveau mois (à l’ouverture de l’application ou au retour dans l’application le mois suivant). La création est idempotente :

- si l’occurrence du mois existe déjà, elle est laissée telle quelle (aucun écrasement) ;
- si une opération **manuelle** équivalente a déjà été introduite dans le mois (même type et même libellé, ou même origine), aucune opération automatique n’est créée pour ce modèle.

Les modèles sans option Auto restent générés uniquement à la demande.

### Récurrence mensuelle ou ponctuelle (date unique)

Dans la fenêtre **Nouvelle récurrence**, le sélecteur de **cadence** propose deux choix :

- **Chaque mois** (par défaut) : modèle mensuel classique, avec le **jour du mois** (1 à 31, ramené au dernier jour des mois plus courts).
- **Ponctuelle (date unique)** : pour une opération qui ne se répète pas, comme une **prime de fin d’année** ou une facture annuelle. Le champ **Date unique** remplace le jour du mois ; le modèle ne produit **qu’une seule occurrence**, exactement à cette date. Lors d’une génération pour un mois, un trimestre ou une année, les autres mois ne créent rien pour ce modèle ; il n’est également pris en compte par « Auto » et « Préparer le mois suivant » que si cette date tombe dans le mois concerné. La liste des modèles affiche le badge **Unique** et la mention « Ponctuelle · &lt;date&gt; ».

Les **opérations peuvent être datées dans le futur** : une opération enregistrée sur un mois ou une année à venir est acceptée, rattachée à ce mois, et l’écran **Opérations** bascule sur cette période (le mois et l’année deviennent consultables, y compris dans la Vue d’ensemble). Si la case **« À imputer au mois suivant »** est cochée, ou si le mois d’imputation est postérieur au **mois en cours**, l’opération reste **« à valider »** (badge et bouton ✓) : elle n’est comptée dans le bilan de ce mois — et, pour un transfert, ne bouge les soldes des comptes — qu’après votre confirmation. L’année en cours et l’année suivante sont toujours proposées dans les sélecteurs d’année. La **génération des récurrences** reste bornée au mois courant (ou au mois préparé) : une génération trimestrielle ou annuelle sur l’année en cours s’arrête à cette borne.

### Comptes des opérations du ménage

Dans **Mon ménage**, le bloc « Comptes des opérations du ménage » permet de **désigner le ou les comptes courants** utilisés pour les recettes et dépenses du foyer : aucun, un seul (par exemple le compte courant d’un membre), ou plusieurs (compte commun + comptes personnels). Cliquez sur un compte courant pour le cocher/décocher — ou utilisez la case « Opérations du ménage » dans la fiche d’un compte courant. Seuls les comptes courants actifs peuvent être désignés ; retirer le type « Compte courant » à un compte efface la désignation.

Les comptes désignés portent le badge « Opérations du ménage ». Leur nom est repris dans le bilan du mois (« MONTANT SUR COMPTE · compte : … »), dans la fenêtre de passage au nouveau mois (« Montant sur le compte … en … ») et dans la légende de la Vue d’ensemble. Sans compte désigné, ces libellés l’indiquent (« aucun compte désigné »).

Parmi les comptes désignés, une **étoile ★** permet de choisir le **compte proposé par défaut** pour les opérations (badge et hint « proposé par défaut »). S’il n’y a qu’un seul compte désigné, il est automatiquement proposé par défaut ; s’il y en a plusieurs, le compte marqué ★ est présélectionné et reste modifiable au moment de la saisie. Dans la base fournie, le compte personnel de John est ainsi le compte par défaut, et toutes les opérations reprises de l’import Excel lui ont été rattachées.

Un compte courant désigné « Opérations du ménage » porte une petite option de **synchronisation** (bouton ⟳ sur sa ligne). Elle **remplace le solde du compte par le solde du mois en cours calculé dans Opérations** (montant sur compte + recettes − dépenses du mois, opérations validées et transferts comptés compris) après une demande de confirmation. La synchronisation est **toujours manuelle** — jamais automatique — et le solde saisi reste inchangé tant que vous ne l’avez pas déclenchée. Si **plusieurs comptes** sont désignés pour les opérations du ménage, le bilan leur est commun : l’option est alors **grisée** (et refusée par le serveur).

### Opérations : compte et transferts entre comptes du ménage

Le tableau des **Opérations** comporte une colonne **COMPTE** qui indique le compte courant qui perçoit la recette ou supporte la dépense :

- lorsqu’un **seul** compte est désigné pour le ménage, son nom est affiché dans une pastille ;
- lorsque **plusieurs** comptes sont désignés, la cellule est un sélecteur : le compte proposé par défaut est présélectionné et chaque ligne peut être réaffectée à un autre compte, immédiatement enregistré.

Le formulaire **Ajouter une opération** comporte le sélecteur **Compte** (compte proposé par défaut d’après l’étoile ★, ou seul compte désigné). Les modèles de **récurrences** portent eux aussi un compte, recopié sur les occurrences générées, et l’import Excel rattache les lignes au compte proposé par défaut.

Le formulaire propose un troisième mode **⇄ Transfert** pour les opérations **entre comptes du ménage** (apports au compte commun, remboursements, alimentation d’une épargne…) :

- on choisit le **compte source (débité)** et le **compte destinataire (crédité)** parmi les comptes actifs du ménage ;
- aucune répartition par nature n’est demandée ;
- **soldes des comptes** : enregistrer le transfert **débite le compte source** (`solde − montant`) et **crédite le compte destinataire** (`solde + montant`). Corriger le transfert (montant, sens, comptes, ou conversion en recette/dépense) rétablit d’abord l’ancien effet puis applique le nouveau ; le supprimer annule son effet. Un transfert « à valider » n’a d’effet qu’à sa validation. Les recettes et dépenses ordinaires ne modifient pas les soldes (seule la synchronisation manuelle ⟳ le fait) ;
- les transferts sont visualisés distinctement dans le journal (icône ⇄, badge « Transfert interne », trajet `source → destinataire`, fond bleuté), dans la vue **Par nature** (section « TRANSFERTS INTERNES ») et dans l’activité récente ;
- **effet sur les comptes des opérations du ménage** : un transfert qui **alimente un compte courant** des opérations depuis un autre compte (épargne, placements, compte d’un autre membre…) apporte une **recette** au compte courant : son montant **s’ajoute aux entrées** (Vue d’ensemble, bilan du mois, séries et répartition par nature « Transfert entrant (autre compte) »). À l’inverse, un transfert qui **quitte un compte des opérations** vers un autre compte (épargne, placements…) est compté en **dépense** (« Transfert sortant (autre compte) »). Un transfert **entre deux comptes courants du ménage** ne fait que déplacer l’argent d’un compte suivi à l’autre : il reste **hors des recettes, des dépenses et du solde** ;
- les transferts restent visualisés distinctement (icône ⇄, badge « Transfert interne », trajet `source → destinataire`, fond bleuté) et la mention sous la nature indique **« Compté en recette »**, **« Compté en dépense »** ou « Hors recettes & dépenses » ; les notes de la Vue d’ensemble et du bilan du mois détaillent le nombre et le montant des transferts comptés en recette, comptés en dépense et neutres, et le filtre **Type** permet de les isoler (`Transferts internes`).

### Opérations : mois, filtres et vue « Par nature »

La liste des opérations et le **bilan du mois** partagent le même mois de référence, pour que les chiffres affichés soient toujours cohérents :

- à l’ouverture de l’écran, la liste démarre sur **le mois du bilan** (le mois en cours) ;
- changer de mois — flèches ‹ ›, liste « Mois analysé » ou filtre **Mois** — met à jour le bilan **et** la liste ;
- choisir **Tous les mois** étend la liste à **toute l’année** : le libellé sous le tableau le rappelle (« 491 opérations affichées · toute l’année 2026 ») et le bilan du mois reste celui du mois sélectionné (« BILAN DU MOIS — Novembre 2026 ») ; la vue **Par nature** regroupe alors exactement les opérations de la portée indiquée, avec les mêmes totaux ;
- les filtres **Nature** et **Origine** ne proposent que les valeurs présentes dans le mois (ou l’année) affiché — ils ne renvoient donc plus toute l’année quand un mois est choisi ;
- le libellé du tableau indique toujours la portée et le mode : « 36 opérations affichées · novembre 2026 · regroupées par nature » ;
- enregistrer une opération datée d’un autre mois que le filtre actif bascule le filtre (et le bilan) sur ce mois, pour que l’opération reste visible ;
- **Effacer les filtres** revient au mois par défaut (mois en cours) et efface type, nature, origine et recherche ;
- chaque chargement porte un numéro de requête : une réponse plus lente (par exemple « toute l’année ») ne peut plus écraser l’affichage du mois ou de la nature sélectionnés ensuite ; pendant le chargement, le libellé indique « Chargement des opérations… ».

### Montant sur compte

Au passage dans un nouveau mois, l’application demande le **montant disponible sur le compte des opérations du ménage** (celui d’où arrivent les recettes et les dépenses) à la fin du mois précédent : c’est le point de départ du nouveau mois. À défaut, il vaut **0 €**.

Dans le bilan du mois (écran **Opérations**), la métrique **MONTANT SUR COMPTE** affiche ce montant et reste modifiable à tout moment par le gestionnaire : cliquez sur ✎ ou sur le montant, saisissez la nouvelle valeur, validez par ✓ ou Entrée (Échap annule). Le **SOLDE DU COMPTE** affiché est alors calculé comme :

**montant sur compte + total des entrées − total des dépenses**

avec le détail sous la valeur (par exemple `425,00 € + 9 361,92 € − 9 788,64 €`). Le solde du compte calculé en fin de mois devient la référence proposée pour le mois suivant.

### Vue d’ensemble par période

La **Vue d’ensemble** présente les **mouvements des seuls comptes courants du ménage** — comptes courants privés (par membre) ou communs — ceux qui sont **désignés pour la gestion du foyer** (bloc « Comptes des opérations du ménage » dans Mon ménage). La ligne **PORTÉE**, sous la barre de période, rappelle cette portée et nomme les comptes courants suivis (ou signale qu’aucun n’est encore désigné, avec un lien vers Mon ménage) ; la légende du solde du compte reprend leur nom.

L’écran peut être consulté sur quatre périodes, choisies dans la barre **Période analysée** :

| Période | Sous-choix | Graphique | Libellé des totaux |
| --- | --- | --- | --- |
| **Année** | 12 mois du 1er janvier au 31 décembre | 12 barres (une par mois) | Annuel |
| **Semestre** | 1er ou 2e semestre | 6 barres | Semestriel |
| **Trimestre** | T1 à T4 | 3 barres | Trimestriel |
| **Mois** | un mois de l’année | une barre par semaine du mois (S1 à S5) | Mensuel |

Les indicateurs (recettes, dépenses, solde, taux d’épargne), les répartitions par catégorie, les dernières opérations et l’encart de conseil sont recalculés sur la période choisie. Les libellés s’adaptent (« RECETTES DU TRIMESTRE », « RYTHME DU MOIS », badge « TOTAL SEMESTRIEL »…). Un mois ou une période postérieure au mois en cours reste inaccessible : les options sont désactivées et l’API refuse la requête.

Les **transferts entre comptes du ménage** sont comptés selon leur effet sur les comptes courants des opérations : un transfert **reçu** sur un compte courant depuis un autre compte (épargne, placements…) est une **recette** ; un transfert **sortant** d’un compte courant vers un autre compte est une **dépense** ; un transfert entre deux comptes courants du ménage reste **hors des totaux**. Lorsqu’ils existent sur la période, une ligne « ⇄ TRANSFERTS INTERNES » sous la ligne PORTÉE indique leur nombre, leur montant et le détail des transferts comptés en recette, comptés en dépense et neutres.

Le **montant sur compte** saisi au 1er du premier mois de la période est intégré aux totaux de la Vue d’ensemble : positif, il est traité comme la **première entrée** de la période ; négatif, il est traité comme une **dette** (première sortie). La tuile **RECETTES** ou **DÉPENSES** le précise dans sa légende (« dont 425,00 € de montant sur compte » / « dont 300,00 € de dette »), et la répartition par catégorie comporte la part correspondante (« Montant sur compte » ou « Dette (montant sur compte) »). Ainsi **recettes − dépenses = SOLDE DU COMPTE**, toujours exactement, et pour un mois ce solde est identique à celui affiché dans l’écran Opérations (par exemple `9 786,92 € − 9 788,64 € = −1,72 €` pour décembre, soit `425,00 € + 9 361,92 € − 9 788,64 €`). Le survol de la valeur affiche le calcul détaillé. Sans montant sur compte saisi pour le premier mois de la période, il vaut 0 € et rien n’est ajouté.

## Paramètres par thèmes

L’écran **Paramètres** (dernière entrée du menu) regroupe les réglages de l’application, enregistrés localement dans la base SQLite, rangés en **cinq thèmes** — un thème ouvert à la fois, cartes de vue d’ensemble et **recherche d’un réglage** (ex. « pivot », « palette », « SMTP », « sauvegarde ») :

- **Visuel** : Options des sections (menu latéral), Thème de l’application, Palette de couleurs.
- **Produit et budget** : Début du mois budgétaire (pivot), Natures d’opération, Gestion des lettres et documents location.
- **Plugins** : activation par foyer des huit modules (Projets, Voyages, Loisirs & activités, Protection, Santé, Fiscal, Pension, Milow).
- **Connexion et mail** : Configuration Email (SMTP), Connexion à l’application.
- **Données et base** : Sauvegarde de la base de données.

Liens directs : `#parametres/theme-visuel`, `#parametres/theme-produit`, `#parametres/theme-plugins`, `#parametres/theme-connexion`, `#parametres/theme-donnees`. Le détail des tuiles suit :

- **Thème de l’application** : basculez entre le thème **Clair** et le thème **Sombre** (fond noir, accents verts). Le choix s’applique immédiatement à toute l’interface et reste mémorisé sur l’appareil et dans l’application ; la page se rouvre directement dans le thème enregistré.
- **Palette de couleurs** (tuile placée sous le thème) : choisissez un **trio de couleurs** — le fond, la teinte douce et l’accent — parmi **Émeraude** (Blanc · Vert tendre · Émeraude, la palette d’origine), **Rose poudré** (Blanc · Rose pâle · Rouge framboise), **Lavande** (Blanc · Lilas pâle · Violet), **Ambre** (Blanc · Crème dorée · Cuivre), **Océan** (Blanc · Bleu pâle · Bleu profond) ou composez une **palette personnalisée** : le bouton « Personnalisée » ouvre trois sélecteurs de couleur — **Accent** (boutons, liens, sélections), **Teinte douce** (fonds des encarts, bordures) et **Foncée** (barre latérale, surfaces foncées) — chacun avec un code `#RRGGBB` modifiable. La première fois, la palette personnalisée démarre avec les trois couleurs de la palette affichée ; vos trois couleurs sont ensuite **conservées** : en revenant sur « Personnalisée » après une autre palette, après un changement d’écran ou un rechargement, ce sont vos couleurs qui sont restaurées (jamais remplacées par celles de la palette affichée). Les réglages s’appliquent en direct (aperçu immédiat) et sont enregistrés automatiquement (dès la fermeture du sélecteur de couleur ou la validation d’un code hexadécimal), la commande « Couleurs par défaut » rétablissant le trio Émeraude. Chaque carte montre le trio en clair et un mini-aperçu du trio en sombre. La palette choisie s’applique immédiatement à toute l’interface (fond, barre latérale, boutons, accents, tableaux), se combine avec le thème **Clair** ou **Sombre**, et reste mémorisée sur l’appareil et dans l’application (`palette` et `palette_custom` : `accent`, `soft`, `ink` au format `#RRGGBB`). Pour la palette personnalisée, `static/js/palette.js` relit les nuances des deux thèmes dans la feuille de style et les recalcule à partir de vos trois couleurs (une teinte d’accent, une teinte douce et une teinte foncée), en conservant les contrastes et la hiérarchie. Les couleurs **sémantiques** restent stables dans toutes les palettes : recettes, montants positifs, paiements soldés et états « OK » demeurent verts, dépenses et soldes négatifs en corail, éléments neutres en bleu.
- **Dates pivots (début du mois budgétaire)** : choisissez le **jour pivot** entre 1 et 31 (par défaut le 1er), par exemple le jour où votre salaire, votre chômage ou une indemnité est versé. Une opération datée **avant** ce jour est imputée au **mois précédent** ; à partir de ce jour, elle appartient au mois en cours. Exemple avec le 25 : le mois budgétaire « janvier » couvre du 25 janvier au 24 février. Le **mois en cours** (mois affiché par défaut, mois courant du bilan, borne des mois futurs, préparation du mois suivant, synchronisation du solde) suit aussi ce jour pivot : du 1er au 24, c’est le mois calendaire ; à partir du 25, c’est le mois suivant — le 24 décembre 2026, le mois en cours est décembre 2026 ; le 25 décembre 2026, c’est janvier 2027. Modifier le jour pivot **ne modifie aucune opération existante** (ni la base) : le nouveau jour s’applique aux opérations créées ou modifiées ensuite (réglage `pivot_day`). Dans le formulaire d’une opération, la case **« À imputer au mois suivant »** (non cochée par défaut) permet de décaler manuellement l’opération d’un mois supplémentaire : un montant ainsi imputé — ou imputé à un **mois à venir** par sa date — est créé **« à valider »** : il porte le badge « À valider » et le bouton **✓** dans le tableau, n’entre dans les totaux et, pour un transfert, ne bouge les soldes des comptes qu’après votre confirmation. Les totaux, le bilan du mois, la Vue d’ensemble et les listes utilisent le mois d’imputation.
- **Natures d’opération** : le panneau **Natures d’opération** reprend toutes les natures existantes (par défaut, déjà utilisées et ajoutées) pour les **recettes** et les **dépenses**, et permet d’en **ajouter** ou d’en **retirer** (les natures ajoutées portent le badge « Ajoutée » et un bouton × ; les natures par défaut ou utilisées ne peuvent pas être retirées). Les **doublons sont refusés** sans distinction de casse, d’accent ni de pluriel simple (« salaire » et « Salaires » sont refusés si « Salaire » existe). Les **synonymes** (par exemple **Salaire** et **Revenu**, **Courses** et **Alimentation**, **Loyer** et **Location**) et les termes **très proches** (« Transpor » et « Transport ») déclenchent une **alerte** : vous pouvez alors **forcer l’ajout** ou y renoncer. Les nouvelles natures sont immédiatement proposées dans la « Répartition par nature » des opérations et dans les récurrences (réglage `operation_categories`).
- **Configuration Email (SMTP)** : choisissez un **fournisseur** (Gmail, Outlook, Office 365, Yahoo, Orange, Proximus, Telenet, Hotmail, iCloud, GMX, La Poste, Free, SFR, Bouygues, Personnalisé ou Standard) pour préremplir le serveur et le port, ou saisissez les valeurs de votre serveur : **serveur SMTP**, **port** (587 par défaut), **nom d’expéditeur**, **adresse email / username** et **mot de passe**. Le **chiffrement est déduit du port** — 465 = SSL direct, 587 = STARTTLS, autre port = connexion en clair — et affiché à côté du titre. Le mot de passe enregistré n’est jamais renvoyé par l’API : laissez le champ vide lors d’une modification pour le conserver. Le bouton **« Tester l’envoi »** envoie un e-mail de test (au destinataire indiqué, sinon à votre propre adresse) et affiche un message d’erreur accompagné d’un conseil en cas d’échec (authentification, serveur ou port).
- **Gestion des lettres et documents location** : sélectionnez le courrier à adapter (**Courrier de relance**, **Mise en demeure**, **Congé — Vente du bien**, **Congé — Travaux**), modifiez son **objet** et son **texte**, puis enregistrez. Les **variables** entre accolades (`{bailleur}`, `{bien}`, `{adresse}`, `{adresse_ligne}`, `{locataire}`, `{date_lettre}`, `{type_bail}`, `{debut_bail}`, `{compte}`, `{lignes_impayes}`, `{nb_impayes}`, `{total_du}`, `{date_limite}`, `{motif}`, `{motif_titre}`, `{date_fin_bail}`, `{details}`, `{paragraphe_pratique}`, `{signature}`) sont remplacées automatiquement lors de la préparation du courrier ; la liste complète est affichée dans la page (section « Variables disponibles »). Le bouton **« Rétablir le modèle par défaut »** recharge le texte d’origine (il faut ensuite cliquer sur **« Enregistrer le modèle »**). Les modèles sont stockés dans la base SQLite et utilisés pour tous les nouveaux courriers ; le gestionnaire garde la possibilité de modifier le texte dans l’aperçu avant l’impression ou l’envoi.

### Sauvegarde et restauration de la base (Paramètres)

Le panneau **Données et base › Sauvegarde de la base de données** (Paramètres) copie et restaure la base SQLite, qui contient toutes vos données.

- **Télécharger la base sur ce poste** : une copie complète et cohérente (`gestimenage-AAAA-MM-JJ-HHMMSS.sqlite3`) est fabriquée à la demande et enregistrée dans le dossier de téléchargement du navigateur. C’est votre copie de secours hors serveur.
- **Créer une copie sur le serveur** : une copie est déposée dans `instance/backups/` (ou dans le dossier désigné par la variable `GESTIMENAGE_BACKUP_DIR`). Chaque copie est relue et contrôlée juste après sa création (intégrité SQLite, présence des tables de l’application) : une copie illisible n’est jamais annoncée comme réussie.
- **Sauvegarde automatique** : cochez **Activer la sauvegarde automatique**, choisissez la **fréquence** (Chaque jour, Chaque semaine, Chaque mois) et le nombre de **copies conservées** (1 à 30, 7 par défaut), puis **Enregistrer l’automatisation**. Le contrôle se fait au fil des requêtes (au plus une fois toutes les 5 minutes) : aucune tâche planifiée externe n’est nécessaire. Les copies les plus anciennes sont retirées au-delà du nombre conservé (la dernière copie « avant restauration » reste toujours protégée).
- **Restaurer** : choisissez un fichier `.sqlite3` téléchargé depuis GestiMénage (**Restaurer depuis ce fichier**) ou une copie de la liste (**Restaurer**). L’application vérifie d’abord le fichier (lisibilité SQLite, `PRAGMA integrity_check`, tables de l’application), crée une **copie de sécurité « avant restauration »** de la base en service, puis remplace la base et réapplique ses migrations. Un fichier vide, endommagé ou étranger à GestiMénage est refusé **sans toucher** à la base. Une confirmation est demandée ; la page se recharge ensuite.
- **Alertes** : la cloche de la barre supérieure signale une **sauvegarde en échec**, une sauvegarde automatique **jamais exécutée ou en retard** (au-delà de deux fois la fréquence choisie) ou l’**absence de toute copie** ; l’alerte s’efface d’elle-même dès qu’une sauvegarde est refaite. Le panneau affiche aussi la dernière sauvegarde, le dernier échec éventuel, la dernière restauration et le poids des copies.
- **Mode démo** : la sauvegarde est désactivée (aucune copie, aucun téléchargement, aucune restauration) ; seul l’état est consultable.
