# Analyse fonctionnelle de GestiMénage

Application web locale de suivi du budget du ménage, des comptes, du patrimoine immobilier, des locations et des emprunts. Ce document décrit ce que fait l’application, pour qui, selon quelles règles, et comment chaque fonction est exposée (écrans, API, données). Il sert à la fois de **référence fonctionnelle**, de **glossaire** et de **base d’aide en ligne**.

> **Document vivant.** Les sections marquées « générées automatiquement » (constats, écrans, catégories, tables SQL, routes API, variables de courriers, tests) sont recalculées depuis le code source par `tools/generer_analyse.py`. Toute évolution du code doit être suivie de la commande `python tools/generer_analyse.py` qui met à jour ce Markdown et régénère le PDF `docs/ANALYSE-FONCTIONNELLE.pdf`. Le test `tests/test_docs.py` échoue si le document n’est plus aligné sur le code.

## 1. Présentation générale

### 1.1 Objet

**GestiMénage** est une application web locale (« mon ordinateur » ou NAS du foyer) qui permet de tenir le budget d’un ménage et le patrimoine de ses membres :

- saisir et suivre les **recettes et dépenses** du foyer, ventilées par nature, rattachées à un compte courant et éventuellement à un membre ;
- gérer la liste des **natures d’opération** (natures par défaut, déjà utilisées et ajoutées par le gestionnaire, avec refus des doublons et alerte sur les synonymes) ;
- automatiser les **opérations récurrentes** (salaire, loyer, abonnements, assurances…) via des modèles **mensuels** ou **ponctuels (date unique)** et une option « Auto » ;
- régler le **jour pivot** du mois budgétaire (début du mois, mois en cours, option « À imputer au mois suivant ») ;
- gérer les **membres du foyer** (identité, **situation sociale** : statut, activité, revenus, primes, chèques repas, parcours de carrière) et leurs **comptes** (courants, épargne, placements, crypto, comptes spéciaux), avec **synchronisation à la demande** du solde d’un compte courant des opérations sur le solde du mois en cours ;
- suivre le **patrimoine immobilier** (biens, copropriété, équipements, localisation, estimation de marché, financement) ;
- gérer la **location immobilière** (baux, locataires, indexation, loyers, paiements, relances, mises en demeure, congés, archives) ;
- suivre les **emprunts** et le **renting financier** (échéanciers, versements, capital restant dû, levée d’option d’achat) ;
- importer un **bilan Excel** existant sans écraser le classeur source ;
- sécuriser l’accès par **mot de passe** et/ou **connexion Google** ;
- personnaliser l’interface (**thème clair/sombre**, **palettes de couleurs**) et configurer l’**envoi d’e-mails** (SMTP).

### 1.2 Périmètre fonctionnel

| Domaine | Inclus dans GestiMénage | Hors périmètre |
| --- | --- | --- |
| Budget | Recettes, dépenses, transferts internes (débit/crédit des comptes concernés), ventilation, filtres, bilan mensuel, vue d’ensemble par période, natures d’opération personnalisables, mois budgétaire (jour pivot, « à imputer au mois suivant »), opérations à valider (mois suivant, mois à venir), synchronisation du solde d’un compte des opérations | Comptabilité en partie double, TVA, déclarations fiscales |
| Récurrences | Modèles **mensuels** ou **ponctuels** (date unique), génération manuelle ou automatique, validation des occurrences et des opérations à valider, préparation du mois suivant | Récurrences à périodicité autre que mensuelle (hebdomadaire, annuelle…), abonnements liés à une carte bancaire |
| Patrimoine | Biens immobiliers approfondis (cadastre, urbanisme consigné, raccordements, copropriété), quotes-parts de propriété, registre de documents, actif net historisé, estimation indicative de marché | Expertise immobilière certifiée, conclusion juridique, hébergement de documents, gestion locative comptable complète |
| Locations | Baux, locataires, indexation, paiements, tolérance, courriers, archives annuelles | Comptabilité du syndic, encaissement bancaire automatisé |
| Emprunts | Crédits et renting, échéanciers, versements, suivi du capital | Offres de crédit, calcul de scoring |
| Sécurité | Session signée, CSRF, mot de passe scrypt, Google OAuth 2.0 / OIDC avec PKCE, limitation des tentatives | Authentification multi-utilisateurs avec rôles distincts |
| Exploitation | SQLite locale, sauvegardes par fichiers, image Docker, serveur WSGI Waitress | Haute disponibilité, multi-tenant, synchronisation cloud |

### 1.3 Utilisateurs et rôles

L’application s’adresse à un **gestionnaire du foyer** (un seul rôle applicatif). Toute personne qui se connecte dispose de l’ensemble des écrans et des opérations de modification. La sécurité repose sur :

- un **mot de passe local** (12 caractères minimum, empreinte scrypt) ;
- optionnellement, une **connexion Google** limitée à une liste blanche d’adresses e-mail vérifiées ;
- la **liste des membres du foyer** (qui n’est pas une liste de comptes de connexion : c’est une donnée métier, utilisée par les opérations, les comptes, le patrimoine et les emprunts).

Les notions de **propriétaire de compte**, **membre emprunteur**, **copropriétaire d’un bien** et **locataire** sont des attributs métier, pas des droits d’accès.

### 1.4 Architecture technique

| Couche | Technologie | Rôle |
| --- | --- | --- |
| Serveur applicatif | Python 3, Flask 3, Waitress en production | Sert la page unique, l’API JSON et les fichiers statiques |
| Base de données | SQLite (fichier `instance/gestimenage.sqlite3`) | Données du foyer, réglages, sessions d’authentification |
| Interface | HTML unique (`templates/index.html`), CSS et JavaScript sans framework (`static/js/app.js`, `static/js/palette.js`) | Écrans, formulaires, tableaux, graphiques SVG, fenêtres modales |
| Échange client/serveur | API REST JSON, jeton CSRF sur chaque modification | Toutes les données passent par `/api/...` |
| Intégrations externes | Statbel (indice santé, prix immobiliers), OpenStreetMap/Nominatim (géocodage), serveur SMTP | Valeurs de référence et envois d’e-mails |
| Déploiement | `venv` local ou conteneur Docker (NAS Synology) | Données conservées dans le volume `instance/` |

Le moteur est **mono-utilisateur** dans son fonctionnement : une base, un gestionnaire, plusieurs appareils possibles. Les **opérations peuvent être datées dans le futur** : leur mois et leur année deviennent consultables dans les Opérations, le bilan mensuel et la Vue d’ensemble ; imputées à un mois à venir, elles restent **à valider** (`validated = 0`) et ne comptent dans les totaux qu’après confirmation (✓, § 5.2.4). La génération automatique et manuelle des récurrences reste, elle, bornée aux mois accessibles du **mois en cours** (ou au mois préparé, voir § 5.3.4). Le **mois en cours** tient compte du **jour pivot** défini dans les Paramètres (§ 5.11.5) : avec un pivot au 25, il reste le mois calendaire jusqu’au 24 et devient le mois suivant à partir du 25.

### 1.5 Conventions de lecture

- Les montants sont en **euros**, arrondis au centime (`0,01 €`), au format belge (`fr-BE`).
- Les dates sont stockées au format `AAAA-MM-JJ` et affichées au format français (`jj/mm/aaaa` ou « 19 décembre 2026 »).
- Les périodes sont identifiées par `AAAA-MM` (ex. `2026-12`).
- Dans les tableaux de ce document, **« Auto »** désigne une récurrence dont une occurrence est créée automatiquement à l’entrée dans un nouveau mois.
- Les expressions entre chevrons `<...>` désignent les champs fixes des routes Flask (ex. `/api/transactions/<int:transaction_id>`).

### 1.6 Constats générés automatiquement

<!-- AUTO:CONSTATS:START -->
| Indicateur | Valeur |
| --- | --- |
| Écrans de l’application | 18 |
| Routes HTTP / API | 234 |
| Tables SQL | 35 |
| Colonnes SQL | 463 |
| Natures par défaut | 27 (9 recettes, 18 dépenses) |
| Modèles de courriers de location | 4 |
| Variables de courriers | 20 |
| Tests automatisés | 135 |
| Tolérance de retard de loyer | 5 jours ouvrables |
| Ligne de paiement proposée avant l’échéance | 3 jours ouvrables |
| Base par défaut de l’indice santé | 2013 |
| Durée maximale d’un renting | 60 mois |
| Lignes de code | `app.py` : 17085 · `static/js/app.js` : 14238 · `templates/index.html` : 2365 · `static/css/app.css` : 2854 · `tests/` : 8515 |
<!-- AUTO:CONSTATS:END -->

## 2. Glossaire

Le glossaire ci-dessous est la référence des termes employés dans l’interface, dans l’API et dans ce document. Il constitue la base du **système d’aide en ligne** : chaque libellé d’écran peut renvoyer à sa fiche.

| Terme | Définition | Où le trouver |
| --- | --- | --- |
| **Opération** | Une recette, une dépense ou un transfert interne enregistré à une date donnée. Une opération ventilée peut couvrir plusieurs natures. | Opérations |
| **Opération future** | Opération datée d’un mois postérieur au **mois en cours** (calculé avec le jour pivot). Elle est enregistrée dans son mois, mais reste **à valider** (`validated = 0`) : elle n’est **pas comptée** dans le bilan de son mois tant que l’utilisateur ne l’a pas confirmée (bouton ✓), et sa date provoque l’ajout de son année dans les sélecteurs. | Opérations, Vue d’ensemble |
| **Recette (income)** | Opération qui augmente les entrées du compte des opérations (salaire, remboursement, loyer perçu…). | Opérations |
| **Dépense (expense)** | Opération qui diminue le solde du compte des opérations (logement, énergie, assurances…). | Opérations |
| **Transfert interne** | Mouvement entre deux comptes du foyer. Il n’est compté en recette ou en dépense que s’il fait entrer ou sortir l’argent des comptes désignés pour les opérations du ménage ; entre deux comptes courants désignés, il est neutre. Il **débite le compte source et crédite le compte destinataire** du montant, et ces soldes sont rétablis en cas de modification ou de suppression. | Opérations, Formulaire |
| **Ventilation (allocation)** | Répartition d’une opération en plusieurs postes de nature (« Courses » 60 €, « Famille » 40 €). La somme des postes doit égaler le montant total. | Opérations, Formulaire |
| **Nature** | Catégorie d’une opération ou d’un poste de ventilation (ex. Logement, Courses, Salaire). Voir Annexe B. | Opérations, Récurrences, Paramètres |
| **Gestion des natures d’opération** | Panneau Paramètres permettant de consulter les natures existantes (par défaut, déjà utilisées et ajoutées) et d’en ajouter ou d’en retirer. Un **doublon est refusé** (sans accent, sans casse, pluriel simple confondu) ; un **synonyme** ou un terme **très proche** déclenche une **alerte** que le gestionnaire peut forcer ou non. | Paramètres |
| **Origine** | Tiers lié à l’opération : employeur, fournisseur, locataire, organisme (ex. « Luminus »). | Opérations, Récurrences |
| **Compte** | Compte du foyer ou d’un membre. Types : compte courant, épargne, compte titre, gestion discrétionnaire, compte crypto, compte spécial. | Mon ménage |
| **Compte courant** | Compte de trésorerie quotidienne. Seul ce type peut être désigné comme **compte des opérations du ménage**. | Mon ménage |
| **Compte des opérations du ménage** | Compte courant désigné comme support des recettes, dépenses et transferts comptabilisés dans les totaux. Plusieurs comptes peuvent être désignés. | Mon ménage, Vue d’ensemble |
| **Compte proposé par défaut** | Compte des opérations présélectionné pour les nouvelles opérations et les modèles récurrents, marqué d’une étoile. | Mon ménage |
| **Synchronisation du solde (compte des opérations)** | Action manuelle (bouton ⟳ sur la ligne d’un compte courant désigné « Opérations du ménage ») qui remplace le solde du compte par le solde du mois en cours calculé dans Opérations (montant sur compte + recettes − dépenses). Jamais automatique ; grisée dès que plusieurs comptes sont désignés pour les opérations du ménage. | Mon ménage, Opérations |
| **Avis & conseil (assistant budget)** | Tuile d’analyse de la Vue d’ensemble : répartition des recettes et dépenses introduites, tendances par rapport au mois − 1, au mois − 2 et à l’année, observations classées par ton, et statistiques annuelles (mois difficiles, moyennes, principales natures). Elle décrit les chiffres sans porter de jugement. | Vue d’ensemble |
| **Alerte système** | Point à traiter calculé à la demande par `GET /api/alerts` : loyers non payés, liquidité, dette, déficit, opérations à valider, dépenses non classées, échéance d’emprunt, police d’assurance échue, montant sur compte manquant. Une alerte est un **état** : elle disparaît dès que la situation est réglée, sans « marquer comme lu ». | Barre supérieure (cloche) |
| **Sauvegarde de la base** | Copie complète et cohérente du fichier SQLite (API de sauvegarde en ligne de SQLite). Elle se télécharge sur le poste de travail (`GET /api/backup/download`) ou se dépose sur le serveur dans `instance/backups/`, manuellement ou automatiquement selon la fréquence choisie. Chaque copie est relue et contrôlée (intégrité, tables de l’application). | Paramètres › Sauvegarde |
| **Restauration** | Remplacement de la base en service par une sauvegarde (fichier du poste ou copie du serveur), après contrôle d’intégrité et création d’une copie de sécurité `avant-restauration`. Les données postérieures à la copie sont perdues ; les migrations sont réappliquées. | Paramètres › Sauvegarde |
| **Sauvegarde automatique** | Copie déposée sur le serveur à la fréquence choisie (Chaque jour, Chaque semaine, Chaque mois), vérifiée au fil des requêtes (au plus toutes les 5 minutes) sans tâche planifiée externe ; nombre de copies conservées réglable (1 à 30). Une sauvegarde en retard, en échec ou absente déclenche une **alerte système**. | Paramètres › Sauvegarde, cloche Alertes |
| **Boîte à outils** | Menu de la barre supérieure ouvrant des fenêtres flottantes de calcul (calculatrice, dates, épargne, pourcentage) et de prise de notes, sans appel réseau. | Barre supérieure (menu Boîte à outils) || **Membre** | Personne du foyer (prénom/nom, place dans la famille, statut à charge, situation familiale, date de naissance). Peut être propriétaire de comptes, de biens et d’emprunts. | Mon ménage |
| **Foyer (commun)** | Propriétaire ou emprunteur collectif, distinct des membres, noté « Commun (foyer) » ou « Comptes communs ». | Mon ménage, Emprunts |
| **Projet** | Projet de vie du ménage ou d’un membre (mariage, voyage, achat, club de sport, cours artistique, célébration…). Porte un objectif, un budget prévu, un montant dépensé, une priorité, une date cible et un seuil de dépassement. | Projets |
| **Projet commun / individuel** | Un projet **commun** appartient au foyer (« Commun (foyer) », `member_id` vide) et son adéquation est rapportée aux revenus du foyer ; un projet **individuel** est rattaché à un membre et son adéquation est rapportée à ses seuls revenus. | Projets |
| **Étape de projet (phase)** | Élément ordonné d’un projet : libellé, date prévue, montant prévu, note et état réalisé / à faire. L’avancement est le rapport des étapes réalisées sur le total. | Projets |
| **Seuil de dépassement** | Pourcentage d’acceptation au-dessus du budget prévu (10 % par défaut). La limite acceptée vaut `budget × (1 + seuil / 100)` ; au-delà, le projet est signalé en dépassement, sans blocage. | Projets |
| **Assistant d’adéquation** | Évaluation de l’effort mensuel nécessaire (besoin de trésorerie ÷ mois restants jusqu’à la date cible) rapporté au revenu net mensuel de référence : Réalisable sur l’épargne, Très confortable (≤ 10 %), Confortable (≤ 25 %), Tendu (≤ 40 %), Risqué (> 40 %). | Projets |
| **Épargne mobilisable** | Somme des soldes des comptes du périmètre (foyer ou membre) libérables immédiatement : compte courant, épargne, compte spécial. Elle réduit le besoin de financement du projet. | Projets |
| **Liquidité d’un compte** | Délai et conditions pour disposer des fonds : `available` (immédiat), `conditional` (titres / crypto : vente puis virement, quelques jours ouvrés), `managed` (gestion discrétionnaire : demande à la banque, signatures, délai), `blocked` (gelé ou bloqué : non mobilisable). | Projets, Mon ménage |
| **Suivi d’un projet** | Journal des actions menées sur un projet : lancer, geler (freeze) pour reprise ultérieure, reprendre, réaliser, arrêter avec motif facultatif, rouvrir. Chaque action met à jour le statut et les dates du projet. | Projets |
| **Automatisation d’un projet** | Création préremplie, depuis un projet, de l’élément qu’il génère : bien au patrimoine (achat immobilier), emprunt du véhicule, voyage (projet Voyage) ou compte d’épargne dédié. L’élément est rattaché au projet et complété dans son écran. | Projets, Patrimoine, Emprunts, Voyages |
| **Voyage** | Séjour du ménage ou d’un membre (vacances, week-end, city trip…) : destination, dates, durée, budget et dépensé, voyageurs, transport, statut et note. Un voyage est d’office un projet (budget et couverture suivis dans Projets). Section facultative. | Voyages |
| **Voyage = projet** | Chaque voyage crée et synchronise un projet de catégorie « Voyage » (budget, dépensé, dates, périmètre, statut). L’aspect budgétaire est vu dans Projets, le suivi du voyage dans Voyages. | Voyages, Projets |
| **Souvenir (voyage)** | Voyage terminé ou annulé : conservé à titre informatif (notes, note en étoiles), sans analyse de financement. | Voyages |
| **Options des sections latérales** | Réglages activant ou masquant les sections facultatives du menu latéral : Emprunts, Projets, Voyages. Les données des sections masquées sont conservées. | Paramètres |
| **Actif / Inactif (membre, compte)** | Suppression logique : un élément supprimé est archivé (`active = 0`) et disparaît des écrans et des listes courantes. | Mon ménage |
| **Statut d’un compte** | Indicateur affiché sur la carte d’un compte : Actif, Inactif, Gelé ou Bloqué. Il n’affecte pas les totaux. | Mon ménage |
| **Valeur investie** | Montant placé sur un compte d’épargne ou de placement, servant à calculer la plus-value (`solde − investi`). | Mon ménage |
| **Objectif** | Montant visé pour un compte d’épargne ou spécial (facultatif). | Mon ménage |
| **Date pivot (jour pivot)** | Jour du mois choisi par le gestionnaire comme **début du mois budgétaire** (par exemple le jour du versement du salaire ou d’une allocation). Réglé dans Paramètres, de 1 à 31 (ramené au dernier jour des mois plus courts). Par défaut le 1er. | Paramètres |
| **Mois budgétaire (mois d’imputation)** | Mois auquel une opération est rattachée dans les totaux, le bilan et les graphiques. Avec un jour pivot à 25, le mois budgétaire « janvier » couvre du 25 janvier au 24 février : une date antérieure au jour pivot appartient au mois précédent. | Opérations, Vue d’ensemble |
| **Mois en cours** | Mois de référence de l’application (mois affiché par défaut, mois courant du bilan, borne des mois futurs, préparation du mois suivant, synchronisation du solde). Il tient compte du **jour pivot** : pivot = 1 → mois calendaire ; avec un pivot au 25, du 1er au 24 le mois en cours est le mois calendaire, à partir du 25 c’est le mois suivant (le 25 décembre 2026 → janvier 2027). Cette notion ne modifie pas les opérations enregistrées. | Paramètres, Opérations, Récurrences, Vue d’ensemble |
| **À imputer au mois suivant** | Option du formulaire d’opération (non cochée par défaut) qui ajoute un mois au mois budgétaire calculé : par exemple une dépense datée du 10 janvier avec un jour pivot au 25 est rattachée à janvier au lieu de décembre. Une opération dont la case est cochée est créée **à valider** (`validated = 0`) et n’entre dans les totaux qu’après confirmation (✓). | Opérations, Formulaire |
| **Montant sur compte** | Solde disponible sur le compte des opérations au 1er du mois (point de départ du bilan mensuel). Saisi à la main ou repris du mois précédent. | Opérations, Vue d’ensemble |
| **Solde du compte** | `montant sur compte + recettes − dépenses` pour un mois ; pour une période, solde cumulé des mouvements de la période à partir du montant sur compte initial. | Opérations, Vue d’ensemble |
| **Bilan du mois** | Synthèse mensuelle : entrées, dépenses, montant sur compte, solde, comparaison avec le mois précédent, tendance, transferts. | Opérations |
| **Vue d’ensemble** | Tableau de bord par période (année, semestre, trimestre, mois) limité aux comptes courants désignés pour les opérations du ménage. | Vue d’ensemble |
| **Période** | Granularité d’analyse : année, semestre, trimestre ou mois. Les périodes futures sont consultables depuis que les opérations peuvent y être datées. | Vue d’ensemble, Opérations |
| **Récurrence (modèle récurrent)** | Modèle décrivant une opération type : type, libellé, nature, origine, membre, montant, **cadence** (chaque mois ou date unique), jour du mois ou date unique, compte, note, option Auto. | Récurrences |
| **Récurrence ponctuelle (date unique)** | Modèle à cadence « once » (bouton « Ponctuelle (date unique) ») qui ne produit qu’**une seule occurrence**, à la date choisie (ex. prime de fin d’année, facture annuelle). Elle n’est générée que pour le mois de cette date, quelle que soit la période demandée. | Récurrences |
| **Occurrence** | Opération créée à partir d’un modèle récurrent pour un mois donné. Liée au modèle (`recurring_id`) et protégée contre les doublons (`source_key`). | Opérations, Récurrences |
| **Option Auto** | Case d’un modèle récurrent : l’occurrence du mois est créée automatiquement au changement de mois et lors de la préparation du mois suivant. | Récurrences |
| **Opération à valider** | Opération en attente de confirmation : occurrence récurrente générée automatiquement dans un mois encore vide ou dans le mois préparé, ou opération imputée au **mois suivant** (case « À imputer au mois suivant ») ou à un **mois à venir** (date future), transferts compris. Elle porte le badge « À valider », n’est **pas comptée dans les totaux** tant qu’elle n’est pas confirmée, et reste modifiable. | Opérations |
| **Validation** | Confirmation d’une opération à valider (bouton ✓). L’opération passe `validated = 1` et entre dans les totaux ; pour un transfert, le débit et le crédit des comptes sont appliqués à ce moment. | Opérations |
| **Mois préparé** | Mois qui suit le **mois en cours** (jour pivot compris), créé à la demande par « Préparer le mois suivant » : il est mémorisé et contient les occurrences « Auto » à valider. Un seul mois peut être préparé à la fois. | Opérations, Récurrences |
| **Préparer le mois suivant** | Action (bouton présent dans Opérations et Récurrences) qui crée les occurrences des récurrences « Auto » pour le mois suivant, non validées, et mémorise ce mois comme préparé. Idempotente. | Opérations, Récurrences |
| **Génération idempotente** | Créer les occurrences d’une période sans jamais dupliquer un mois déjà couvert ; une occurrence existante est laissée telle quelle ou mise à jour après confirmation explicite. | Récurrences |
| **Patrimoine** | Ensemble des biens immobiliers d’un ou plusieurs membres : maison, villa, appartement, terrain, immeuble, garage, parking, autre. | Patrimoine |
| **Bien** | Fiche d’un actif immobilier : localisation, surfaces, équipements, valeur d’achat/actuelle, occupation, financement, estimation de marché. | Patrimoine |
| **Copropriété** | Bien possédé par plusieurs membres. Archiver un copropriétaire retire sa part ; le bien n’est archivé que lorsque plus aucun propriétaire actif ne subsiste. | Patrimoine |
| **Résidence du ménage** | Bien d’occupation « Résidence principale ». Sa carte est remontée en tête du Patrimoine. | Patrimoine |
| **Standing** | Catégorie qualitative d’un bien (Modeste, Normal, Élevé, Prestigieux) utilisée dans l’estimation de marché. | Patrimoine |
| **PEB** | Performance énergétique du bien, de A+++ à G, utilisée comme critère d’estimation. | Patrimoine |
| **Sources d’énergie** | Chauffage ou énergie du bien : mazout, gaz, électricité, pompe à chaleur, bois, pellets. | Patrimoine |
| **Surface annexe** | Garage, caves, places de parking, annexes diverses, valorisées dans l’estimation selon le prix local du bâti. | Patrimoine |
| **Revenu cadastral** | Montant du registre cadastral du bien (information patrimoniale), avec date de notification et mention indexé ou non. | Patrimoine |
| **Quote-part de propriété** | Part (%) et nature du droit (pleine propriété, usufruit, nue-propriété, indivision…) de chaque propriétaire d'un bien. Un total différent de 100 % est signalé, jamais bloquant. | Patrimoine |
| **Registre de documents** | Liste des documents d'un bien (type, référence, où il se trouve, échéance, personne informée) : registre seul, aucun fichier n'est hébergé. | Patrimoine |
| **Actif net** | Biens + comptes actifs − capital restant dû des emprunts, historisé par instantanés datés. Hors pension complémentaire, assurance-vie et mobilier. | Patrimoine |
| **Complétude de fiche** | Score de remplissage d'une fiche bien ; « inconnu » consigné avec source et date compte comme renseigné, un vide non. | Patrimoine |
| **Estimation de marché** | Valeur indicative et fourchette calculées à partir des prix médians Statbel, ajustées des caractéristiques du bien et du prix d’achat. Résultat enregistré avec le bien. | Patrimoine |
| **Occupation** | Usage du bien : résidence principale, seconde résidence ou en location. | Patrimoine |
| **Location** | Bien loué, suivi par un **bail** et un **locataire** dans l’écran « Gestion location ». | Patrimoine, Locations & rentes |
| **Bail** | Contrat d’occupation d’un bien en location : début, type (classique, AIS social, RBnB, autre), jour d’échéance, loyer, charges, indexation, garantie. | Gestion location |
| **Locataire** | Personne occupant un bien loué : identité, ménage, coordonnées, confiance, dates d’entrée et de sortie. Un historique conserve les anciens locataires. | Gestion location, Locations & rentes |
| **Loyer de base** | Loyer contractuel initial avant indexation. | Gestion location |
| **Loyer indexé** | `loyer de base × dernier indice santé ÷ indice de base`. | Gestion location |
| **Loyer à payer** | Loyer attendu, calculé par l’indexation ou ajusté à la main par le propriétaire (geste commercial ou majoration). | Gestion location, Locations & rentes |
| **Charges locatives** | Provisions mensuelles dues par le locataire d’un appartement pour le syndic. Ajoutées au loyer attendu, elles ne constituent pas un revenu. | Gestion location, Locations & rentes |
| **Indice santé** | Indice belge des prix à la consommation (santé), téléchargé depuis Statbel (base 2013 = 100 par défaut) et mis en cache 7 jours. | Gestion location |
| **Échéance** | Jour du mois convenu au bail pour le paiement du loyer (1 à 31, ramené au dernier jour si le mois est plus court). | Locations & rentes |
| **Prorata du mois d’entrée** | Premier mois de bail calculé au prorata des jours occupés : `loyer attendu × jours occupés ÷ jours du mois`. | Locations & rentes |
| **Tolérance de retard** | 5 jours ouvrables (lundi–vendredi) après l’échéance pendant lesquels un loyer non enregistré n’est pas considéré comme en retard. | Locations & rentes |
| **Ligne de paiement** | Ligne d’un mois proposée 3 jours ouvrables avant l’échéance (ou dès qu’un paiement existe) pour permettre la saisie. | Locations & rentes |
| **Relance** | Courrier de rappel des loyers impayés, disponible dès un loyer en retard. | Locations & rentes |
| **Mise en demeure** | Courrier réservé aux retards de plus de deux mois de loyer. | Locations & rentes |
| **Congé (renon)** | Courrier de résiliation du bail pour vente du bien ou travaux, avec date de fin du bail. | Locations & rentes |
| **Archive annuelle** | Snapshot d’une année de loyers d’un bien (total versé, mois payés, impayés). Désarchiver restaure le tableau et les paiements. | Locations & rentes |
| **Emprunt** | Crédit du foyer ou d’un membre : capital, taux, durée, mensualité, assurance, frais, objet et bien financé éventuel. | Emprunts |
| **Capital restant dû** | Part du capital encore due au prêteur, après prise en compte des versements enregistrés. | Emprunts |
| **Échéancier** | Plan prévisionnel des mensualités ou loyers : date, intérêts, capital, capital restant après paiement. | Emprunts |
| **Versement** | Paiement enregistré d’une mensualité ou d’un loyer de leasing, réparti entre assurance, intérêts, capital et frais. | Emprunts |
| **Renting financier** | Formule de financement d’un véhicule sur 60 mois maximum, avec **premier loyer** éventuel (apport hors capital), loyers fixes et **valeur de rachat** en fin de contrat. Tous les montants (montant à financer, premier loyer, valeur de rachat, loyer mensuel) sont exprimés **hors TVA**. | Emprunts |
| **Premier loyer (renting)** | Montant hors TVA de la première échéance d’un renting, souvent majoré. **Hors capital** : c’est un apport versé avant les loyers mensuels, qui n’amortit rien. Facultatif : vide ou 0 = premier loyer identique au loyer mensuel. Il occupe la première échéance de l’échéancier, le capital restant étant inchangé. | Emprunts |
| **Taux annuel (renting)** | Taux déduit du loyer mensuel par la formule **TAUX** d’Excel : `=TAUX(nb de loyers; loyer; montant à financer; −valeur de rachat) × 12`. C’est lui qui répartit chaque échéance entre intérêts et capital. | Emprunts |
| **Valeur de rachat** | Montant hors TVA à payer en fin de renting pour acquérir le véhicule (levée de l’option d’achat). | Emprunts |
| **TVA (HTVA / TVAC)** | Les montants d’un renting sont saisis hors taxe. Un taux de TVA (21 % en Belgique par défaut) permet d’afficher le **loyer TVAC** à titre indicatif : l’amortissement et le coût total restent calculés hors TVA. | Emprunts |
| **Levée de l’option d’achat** | Versement de la valeur de rachat, affecté au capital sans intérêts, qui solde le renting. | Emprunts |
| **Import Excel** | Lecture d’un classeur de bilan annuel (feuilles par année, colonnes par mois) avec aperçu avant confirmation ; le fichier source n’est jamais modifié. | Importer Excel |
| **Statut social** | Statut d’un membre du foyer (travailleur salarié, indépendant, fonctionnaire, retraité/pensionné, chômeur, étudiant, maladie/invalidité, autre) : il détermine les champs d’activité et de revenus affichés. | Mon ménage |
| **13e mois / pécule de vacances** | Primes annuelles exprimées en pourcentage d’un salaire mensuel (ex. 100 % et 92 %) ; lissées sur 12 mois dans la vue mensuelle. | Mon ménage |
| **Chèques repas** | Valeur faciale × jours par mois, partagés entre l’employeur (part patronale) et le travailleur (le reste). | Mon ménage |
| **Salaire médian de référence** | Salaire médian belge et européen (Eurostat, revenus horaires bruts médians convertis en mensuel sur 38 h/semaine) servant à situer le salaire déclaré d’un membre. | Mon ménage |
| **Assistant brut ↔ net** | Estimation indicative du salaire net à partir du brut (ou l’inverse) selon un modèle belge simplifié : ONSS 13,07 %, frais forfaitaires, quotité exemptée, barème fédéral et additionnels communaux. | Mon ménage |
| **Parcours de carrière** | Liste datée d’étapes du parcours professionnel (embauche, poste, promotion, revalorisation, chômage, retraite…) avec période, société, fonction et salaire, utilisée pour calculer l’évolution du salaire. | Mon ménage |
| **Parcours scolaire** | Liste des formations (années scolaires, diplômes, échanges, formations, certificats) avec période, établissement, niveau d’études et mention. | Mon ménage |
| **Projets majeurs** | Grands projets, missions et réalisations datés, rattachés à une organisation, qui alimentent le CV. | Mon ménage |
| **Niveau CECRL** | Niveau de langue du Cadre européen commun de référence : langue maternelle, puis C2 à A1. | Mon ménage |
| **CV génératif** | Document produit à partir de la fiche du membre : profil, expérience professionnelle, formation, langues, compétences et projets ; imprimable, copiable ou téléchargeable en Markdown. | Mon ménage |
| **Thème** | Apparence claire ou sombre de l’interface, mémorisée avec la palette. | Paramètres |
| **Palette** | Trio de couleurs (accent, teinte douce, encre) : Émeraude, Rose, Lavande, Ambre, Océan ou personnalisée. | Paramètres |
| **CSRF** | Jeton de session exigé sur chaque requête de modification (POST, PUT, PATCH, DELETE). | Transparent |
| **Session** | Cookie signé, `HttpOnly`, `SameSite=Lax`, `Secure` en HTTPS, invalidable par incrément de version. | Transparent |
| **Taux d’épargne** | `solde ÷ recettes × 100` sur la période, affiché lorsqu’il y a des recettes. | Vue d’ensemble |
| **Activité récente** | Les 8 dernières opérations de la période analysée. | Vue d’ensemble |
| **Portrait (membre / animal)** | Photo du membre ou de l’animal, choisie depuis un PC, une tablette ou un GSM et **recadrée à 480 px** avant envoi ; stockée dans la base (data URL). Le style **Dessin animé** applique un filtre SVG (`#toonFilter`) à l’affichage : la même photo devient un rendu cartoon. | Mon ménage |
| **Arbre de la famille** | Organigramme du foyer : parents en haut, enfants en dessous, animaux au pied de l’arbre ; chaque nœud affiche le portrait (ou les initiales), le nom, la place dans la famille et l’âge. Un clic ouvre la fiche. | Mon ménage |
| **Animal du foyer** | Animal domestique du ménage : chien, chat, lapin, hamster, cochon d’Inde, perroquet, perruche ou tortue terrestre — avec espèce, nom, âge, robet, photo et membre rattaché. | Mon ménage |
| **Praticien** | Personne ou cabinet qui suit la famille : médecin traitant, généraliste, spécialiste, kinésithérapeute, dentiste… (spécialité, lieu, téléphone, e-mail, adresse). | Santé |
| **Entrée médicale** | Étape de la ligne du temps d’un membre : pathologie, maladie, traitement, hospitalisation, chirurgie, vaccination, allergie ou suivi — avec dates, statut (en cours / terminé), praticien, diagnostic, traitement et notes. | Santé |
| **Fiche médicale du membre** | Synthèse affichée quand un membre est sélectionné dans Santé : pathologies et antécédents, traitements suivis, allergies et praticiens impliqués. | Santé |
| **Police d’assurance** | Contrat d’assurance du ménage ou d’un membre : type, numéro, assureur, courtier, prime, fréquence, statut, garanties principales et historique. | Assurances |
| **Équivalent mensuel / annuel** | Prime (ou coût) ramenée au mois puis à l’année selon la fréquence : Mensuel = 1, Trimestriel = 3, Semestriel = 6, Annuel = 12 ; Unique = 0. Seules les polices actives sont comptées. | Assurances, Loisirs & activités |
| **Historique d’un contrat** | Suite datée d’évènements d’une police : souscription, avenant, renouvellement, revalorisation, changement de bénéficiaire, résiliation, sinistre. | Assurances |
| **Compagnie d’assurance** | Interlocuteur du ménage : assureur, courtier, agence, banque / bancassurance, comparateur ou autre. | Assurances |
| **Activité / loisir** | Abonnement, carte de fidélité, cours, stage ou activité d’un membre ou du ménage : catégorie, coût et fréquence, lieu, adresse, budget consacré et historique. | Loisirs & activités |
| **Évènement de vie du foyer** | Fait marquant du ménage — arrivée, naissance, adoption, mariage, déménagement, départ, décès, séparation — avec son **ton** (heureux, neutre, triste), sa date et une note libre. | Mon ménage |
| **Départ d’un membre** | Sortie d’un membre du foyer (départ volontaire, études / indépendance, mise en couple, séparation, décès) : date, motif et note. Le membre est archivé et un évènement de vie est consigné. | Mon ménage |
| **Espace (locataire de l’installation)** | Jeu de données d’un client : sa base SQLite dédiée (`instance/clients/<clé>.sqlite3`), ses sauvegardes et son compte gestionnaire. Au-delà d’un espace, l’application est en mode **multi-clients**. | Administration |
| **Annuaire** | Base `instance/annuaire.db` : espaces, comptes (e-mail unique, empreinte scrypt, rôle), demandes d’espace, sessions ouvertes, abonnements et versements. Elle ne contient aucune donnée budgétaire. | Administration |
| **Super-admin** | Compte qui administre l’installation : espaces, comptes, demandes, abonnements, file d’assistance. Il peut aussi ouvrir son propre espace ménage. | Administration |
| **Gestionnaire** | Compte rattaché à un espace : il accède à l’application cliente de son espace et à rien d’autre. | Connexion |
| **Demande d’espace** | Message laissé depuis l’écran de connexion (e-mail, foyer, besoin). Il n’ouvre aucun accès : l’éditeur l’accepte (création de l’espace et du compte, mot de passe provisoire) ou la refuse. | Connexion |
| **Ticket** | Demande d’assistance d’un client (référence `GM-AAAA-NNNN`) : nature, sujet, description, impact et urgence. La **priorité** (P1 à P4) est calculée par la matrice impact × urgence, plafonnée par la nature. | Support |
| **Note interne** | Message d’un ticket visible de l’éditeur seul : il n’est jamais renvoyé au client. | Support |
| **Centre d’aide** | Documentation client intégrée (`docs/AIDE-CLIENT.md`), présentée par fiches et par thèmes, avec recherche. | Aide |
| **Nouveautés** | Journal des versions livré avec l’application (`data/journal_versions.json`) : nouveautés, améliorations et correctifs de chaque version. | Nouveautés |
| **Période tarifaire** | Montant (et cycle, et formule) en vigueur à partir d’une date d’effet, jusqu’à la suivante. Modifier le montant d’un abonnement en cours **ajoute** une période : les échéances passées gardent leur montant. | Facturation |
| **Échéancier** | Échéances attendues d’un abonnement, générées depuis sa date de début selon son cycle ; chacune porte le tarif en vigueur à SA date, la part payée et son état (payée, partielle, en retard, à échoir). | Facturation |
| **Relance** | Message adressé à un client dont l’abonnement reste impayé : **amiable**, **rappel ferme** ou **mise en demeure**, en e-mail ou en lettre PDF. Chaque envoi est noté au journal de l’espace. | Facturation |

## 3. Accès, sécurité et première configuration

### 3.1 Écran de connexion (`/login`)

- Tant qu’aucun moyen de connexion n’est configuré, `/login` affiche le formulaire **« Première configuration »** : code de configuration affiché dans la console au démarrage (`[GestiMénage] Code de première configuration : …`), puis mot de passe et confirmation.
- Une fois configuré, `/login` propose le **mot de passe de secours** et, si elle est activée, le bouton **« Se connecter avec Google »**.
- Les erreurs sont renvoyées par code (`password`, `rate`, `csrf`, `setup_code`, `password_short`, `password_match`, `google_config`, `google_denied`, `google_state`, `google_failed`, `google_unverified`, `not_allowed`, `configured`, `demo_readonly`, `demo_disabled`) et traduites par `AUTH_ERROR_MESSAGES`.
- La déconnexion se fait depuis le bas de la barre latérale ; elle vide la session et redirige vers `/login`.

### 3.2 Première configuration

1. Au démarrage sans configuration, le serveur génère et affiche un **code de première configuration** (ou utilise `GESTIMENAGE_SETUP_CODE`).
2. L’utilisateur ouvre `/login`, saisit ce code et choisit un **mot de passe de 12 caractères minimum**.
3. Le mot de passe est stocké sous forme d’**empreinte scrypt** (`generate_password_hash(..., method="scrypt")`).
4. La session est ouverte immédiatement ; la version d’authentification est initialisée.

### 3.3 Mot de passe de secours et changement

- Depuis **Paramètres › Connexion à l’application**, l’utilisateur peut définir (si uniquement Google est actif) ou changer son mot de passe.
- Le changement exige le mot de passe actuel s’il existe, la confirmation du nouveau et une longueur minimale de 12 caractères.
- Changer le mot de passe **incrémente la version d’authentification** : toutes les autres sessions sont déconnectées, la session courante reste valide.

### 3.4 Connexion Google (OAuth 2.0 / OpenID Connect)

- Configuration dans **Paramètres › Connexion à l’application** : Client ID, Client secret, adresses e-mail autorisées (liste blanche).
- Le flux utilise l’**état anti-falsification** et **PKCE (S256)** ; le scope demandé est `openid email profile`.
- Au retour de Google, l’application vérifie l’état, échange le code contre un jeton d’accès, lit le profil, contrôle que `email_verified` est vrai et que l’adresse figure dans la liste blanche.
- L’URI de redirection à déclarer dans Google Cloud Console est affichée dans le panneau (dérivée de `GESTIMENAGE_BASE_URL` ou de la route `/auth/google/callback`).
- Retirer une adresse de la liste blanche ou changer le mot de passe invalide les sessions correspondantes (contrôle de version à chaque requête).

### 3.5 Session, CSRF et limitation des tentatives

- **Cookie de session** : clé secrète dans `instance/secret_key` ou `GESTIMENAGE_SECRET_KEY` ; `HttpOnly`, `SameSite=Lax`, `Secure` automatiquement en HTTPS (ou forcé par `GESTIMENAGE_SECURE_COOKIES=1`).
- **CSRF** : jeton dans la session, injecté dans la page (`meta name="csrf-token"` et champ caché des formulaires de connexion), envoyé en en-tête `X-Gesti-CSRF` sur chaque changement. Origine vérifiée (hôte de la requête, `GESTIMENAGE_BASE_URL`, `X-Forwarded-Host` si `TRUST_PROXY`).
- **Limitation des tentatives** : 10 échecs maximum par adresse sur une fenêtre de 15 minutes (mot de passe, code de configuration). Les succès réinitialisent le compteur.
- **Exception de développement** : `GESTIMENAGE_AUTH=off` désactive l’authentification (jamais en mode démo : la connexion invitée y reste obligatoire).
- Les routes publiques sont : `/login`, `/auth/setup`, `/auth/login`, `/auth/demo`, `/auth/logout`, `/auth/google/start`, `/auth/google/callback`.
- **Mode démo** : instance séparée (`GESTIMENAGE_DEMO=1`) dont la base est fictive et ouverte en **lecture seule** ; seule la session invitée (`method = "demo"`) y est acceptée, toute requête d’écriture est refusée avant d’atteindre la route (§ 5.12).

## 4. Cartographie des écrans

L’application est une **page unique** : la barre latérale bascule entre les vues sans rechargement. Chaque vue est une section `view-<nom>` du fichier `templates/index.html`.

<!-- AUTO:VIEWS:START -->
| Écran | Identifiant | En-tête |
| --- | --- | --- |
| **Vue d’ensemble** | `view-overview` | Vue d’ensemble · Les mouvements des seuls comptes courants du ménage — comptes courants privés ou communs utilisés pour la gestion du foyer. |
| **Opérations** | `view-transactions` | JOURNAL DU FOYER · Opérations · Chaque entrée et chaque dépense, au même endroit. |
| **Récurrences** | `view-recurring` | AUTOMATISEZ LE RÉPÉTITIF · Récurrences · Préparez vos opérations habituelles, sans ressaisie. |
| **Mon ménage** | `view-household` | PERSONNES & ORGANISATION · Mon ménage · Composez le foyer et gérez les comptes de chacun. |
| **Comptes** | `view-comptes` | COMPTES DU FOYER & DES MEMBRES · Comptes · Comptes courants, comptes d’épargne et placements du ménage et de chaque membre. Le bouton « Comptes » d’une ligne de membre ouvre directement s… |
| **Patrimoine** | `view-patrimoine` | BIENS IMMOBILIERS DU FOYER · Patrimoine · Les biens acquis par chaque membre, de l’achat à l’héritage. |
| **Locations & rentes** | `view-locations` | LOYERS, PAIEMENTS & COURRIERS · Locations & rentes · Suivi des biens en location : locataire repris de la gestion du bien, loyer attendu, échéance prévue au bail, historique des paiements… |
| **Emprunts** | `view-emprunts` | CRÉDITS DU FOYER & DES MEMBRES · Gestion des emprunts · Suivez chaque emprunt — voiture, véhicule, appartement, maison, terrain, travaux… — et chaque renting financier de véhicule, contra… |
| **Projets** | `view-projets` | PROJETS DU FOYER & DES MEMBRES · Gestion des projets · Pilotez les projets de vie du ménage — mariage, anniversaire, club de sport, cours de danse, voyage, célébration religieuse, achat d… |
| **Voyages** | `view-voyages` | VOYAGES DU FOYER & DES MEMBRES · Gestion des voyages · Historique et gestion des voyages — vacances, week-ends, city trips, voyages d’affaires ou familiaux — du ménage ou d’un membre : de… |
| **—** | `view-module` | SUIVI MÉDICAL DE LA FAMILLE · Santé · Praticiens de la famille et ligne du temps médicale de chaque membre — pathologies, traitements, hospitalisations et suivis. Seuls les membres humain… |
| **Santé** | `view-sante` | SUIVI MÉDICAL DE LA FAMILLE · Santé · Praticiens de la famille et ligne du temps médicale de chaque membre — pathologies, traitements, hospitalisations et suivis. Seuls les membres humain… |
| **Protection** | `view-assurances` | CONTRATS DU FOYER & DES MEMBRES · Assurances · Vue d’ensemble « hélicoptère » : ce que le ménage paie, pour qui et sur quoi il est réellement assuré. Compagnies, courtiers et agences, pol… |
| **Loisirs & activités** | `view-loisirs` | ABONNEMENTS & ACTIVITÉS DU FOYER · Loisirs & activités · Abonnements et loisirs du ménage ou d’un membre — sport, arts, cinéma, danse, activité extra-scolaire… : formule (abonnement, cart… |
| **Aide** | `view-aide` | CENTRE D’AIDE · Aide · Chaque fiche répond à une question concrète : où trouver l’écran, ce qu’il montre, ce qu’il faut faire. |
| **Nouveautés** | `view-nouveautes` | MISES À JOUR · Nouveautés · La ligne du temps des versions livrées : ce que vous avez gagné, ce qui s’est amélioré, ce qui a été corrigé. |
| **Support** | `view-support` | SUPPORT · Support · Un bug, une demande de correction, une nouvelle fonctionnalité, une question : échangez directement avec l’éditeur et suivez le traitement jusqu’à la clôture. |
| **Paramètres** | `view-parametres` | RÉGLAGES DE L’APPLICATION · Paramètres · Les réglages sont rangés par thèmes : visuel, produit et budget, plugins, connexion et mail, données et base. Aucune tuile n’a disparu. |
<!-- AUTO:VIEWS:END -->

**Organisation du menu latéral.** Les entrées sont regroupées en **quatre familles** précédées d’un titre :

1. **BUDGET DU FOYER** — Vue d’ensemble, Opérations, Récurrences.
2. **FOYER & PATRIMOINE** — Mon ménage, Comptes, Patrimoine, Locations & rentes, Emprunts (option).
3. **PROTECTION & SANTÉ** — Protection (plugin), Santé (plugin) ; branche affichée seulement si au moins un des deux est activé.
4. **PROJETS & LOISIRS** — Projets (option), Voyages (option), Loisirs & activités (option).

**Paramètres** est descendu **au bas de la colonne** et séparé du reste par un **trait linéaire** (`.nav-settings .nav-separator`), au-dessus du bloc de compte et de la mention de confidentialité. Quand toutes les sections d’une famille sont masquées (options des sections), le titre de cette famille disparaît aussi. La partie des groupes défile si la hauteur de fenêtre est insuffisante.

**Navigation transversale.** Chaque vue possède un en-tête (surtitre, titre, sous-titre et bouton d’action principal). Les sélecteurs d’**année** et de **période** sont partagés par la Vue d’ensemble, les Opérations et les Récurrences. Un **badge** sur l’entrée « Locations & rentes » indique le nombre de biens en alerte de paiement.

**Fenêtres modales.** Les formulaires s’ouvrent dans des dialogues : opération, récurrence, membre, compte, bien, locataire, paiement de loyer, courrier, archive, emprunt, versement, import, montant sur compte, paramètres de connexion.

## 5. Fonctionnalités détaillées

### 5.1 Vue d’ensemble

**Objet.** Suivre les mouvements des **comptes courants désignés pour les opérations du ménage** sur une période choisie.

- **Portée** : la ligne « PORTÉE » nomme les comptes suivis ou signale qu’aucun compte n’est désigné (lien vers Mon ménage).
- **Périodes** : année (12 barres mensuelles), semestre (6 barres), trimestre (3 barres), mois (une barre par semaine du mois). Tous les mois d’une année proposée sont sélectionnables, y compris les mois futurs (les opérations peuvent y être datées) ; la génération des récurrences reste bornée au **mois en cours** ou au mois préparé (voir § 5.3.2).
- **Indicateurs** : recettes, dépenses, solde, taux d’épargne, compteur d’opérations, détail des transferts (comptés en recette, en dépense, neutres).
- **Montant sur compte** : celui du premier mois de la période est intégré. S’il est positif, il apparaît comme première entrée « Montant sur compte » ; s’il est négatif, comme dette en dépense. Ainsi `recettes − dépenses = solde du compte`.
- **Répartitions par nature** : camembert et légende par catégorie pour les recettes et les dépenses ; les transferts comptés y figurent sous « Transfert entrant (autre compte) » et « Transfert sortant (autre compte) ».
- **Activité récente** : 8 dernières opérations de la période.
- **Période par défaut** : l’écran s’ouvre sur le **mois en cours** (calculé avec le jour pivot, § 6.1) ; les boutons **Année**, **Semestre**, **Trimestre** et **Mois** restent disponibles au-dessus du graphique.
- **Avis & conseil (assistant budget)** : analyse sans jugement de la répartition des recettes et des dépenses introduites, des tendances et des habitudes du ménage ; voir § 5.17.
- **Alertes système** : cloche de la barre supérieure, compteur par gravité et liste des points à traiter ; voir § 5.18.
- **Boîte à outils** : menu de la barre supérieure (calculatrice, calcul de dates, épargne, pourcentage, notes) ; voir § 5.19.
- **Conseils** : variation notable des dépenses (≥ 15 %) ou dépassement des dépenses sur les recettes.

### 5.2 Opérations

#### 5.2.1 Créer une opération

Le formulaire propose trois modes : **Dépense**, **Recette**, **⇄ Transfert**.

| Champ | Dépense / Recette | Transfert | Règle |
| --- | --- | --- | --- |
| Type | Obligatoire | `transfer` | `income`, `expense` ou `transfer` |
| Libellé | Obligatoire | Obligatoire | 160 caractères maximum |
| Montant | Peut être négatif (correction, remboursement) | Strictement positif | Bornes `±100 000 000` |
| Date | Obligatoire | Obligatoire | Date valide (année 1900 à 2200), passée, présente ou future |
| Origine | Facultative | Ignorée | 160 caractères |
| Membre | Facultatif | Facultatif | Nom d’un membre existant ou vide |
| Compte | Compte des opérations | Compte source débité | Compte proposé par défaut si absent |
| Compte destinataire | — | Obligatoire | Différent du compte source, compte actif |
| Ventilation | Une ou plusieurs natures | Aucune | Somme = montant ± 0,01 € |
| Note | Facultative | Facultative | 500 caractères |
| À imputer au mois suivant | Facultative | Facultative | Case à cocher, **décochée par défaut** : ajoute un mois au mois budgétaire calculé |

- Sans ventilation, l’opération est classée « À classer ».
- Le compte doit faire partie des **comptes des opérations du ménage** (comptes courants actifs désignés). À défaut de désignation, un compte est proposé par défaut s’il existe ; sinon l’opération est enregistrée sans compte.
- Une **date future est acceptée** : l’opération est enregistrée dans le mois correspondant et l’écran bascule sur ce mois et cette année après l’enregistrement. Le caractère « futur » s’apprécie par rapport au **mois en cours**, calculé avec le jour pivot (voir § 6.1).
- **Montant imputé au mois suivant (ou à un mois à venir)** : si la case **« À imputer au mois suivant »** est cochée, ou si le mois d’imputation calculé est postérieur au **mois en cours**, l’opération est créée en statut **« À valider »** (`validated = 0`) et **n’entre pas dans les totaux** de son mois tant que l’utilisateur ne l’a pas confirmée (badge **À valider** et bouton **✓**, § 5.2.4). C’est vrai pour une recette, une dépense ou un **transfert** ; pour ce dernier, les soldes des comptes ne sont débité/crédité qu’à la validation. Une opération du mois en cours ou d’un mois passé, sans la case, reste validée d’office.
- **Imputation selon la date pivot** : le mois budgétaire d’une opération est calculé à l’enregistrement à partir du jour pivot défini dans **Paramètres** (une date antérieure au jour pivot est rattachée au mois précédent). La case **« À imputer au mois suivant »**, si elle est cochée, ajoute un mois au résultat. Un badge **→ mois suivant** rappelle les opérations concernées.

#### 5.2.2 Modifier une opération

- Chaque ligne du tableau (vue par ligne ou par nature, transferts inclus) porte un bouton **✎** qui rouvre le formulaire prérempli : type, libellé, montant, date, origine, membre, compte, ventilation, note.
- La modification remplace la ventilation existante et ne change pas le statut de validation : une opération « À valider » (occurrence récurrente, mois suivant ou mois à venir) reste à valider après correction.
- Modifier un **transfert** annule d’abord son effet sur les comptes (source recréditée, destinataire redébité), puis applique celui du nouveau transfert (montant, sens, comptes éventuellement différents). Transformer un transfert en recette/dépense retire cet effet ; transformer une recette/dépense en transfert l’applique (§ 5.2.6).
- Endpoint : `PUT /api/transactions/<id>`. Les mêmes contrôles que la création s’appliquent (date, montant, ventilation, comptes).
- La ligne peut être une occurrence récurrente : le lien vers le modèle (`recurring_id`) et la clé `source_key` sont conservés.

#### 5.2.3 Supprimer une opération

- Bouton **×** sur chaque ligne, avec confirmation (« Supprimer cette opération ? Cette action est définitive. »).
- La suppression retire l’opération et sa ventilation (cascade). Elle ne touche pas au modèle récurrent.
- Supprimer un **transfert** annule son effet sur les comptes : le montant est rendu au compte source et retiré au compte destinataire (§ 5.2.6).
- Endpoint : `DELETE /api/transactions/<id>`.

#### 5.2.4 Valider une opération en attente

Sont « en attente » (`validated = 0`) :

- une occurrence récurrente créée automatiquement dans un **mois vide** ou dans le **mois préparé** ;
- une opération dont la case **« À imputer au mois suivant »** est cochée, ou dont le mois d’imputation est postérieur au **mois en cours** (date future), recette, dépense ou **transfert**.

Ces opérations portent le badge **À valider** et le bouton **✓**.

- Tant qu’elles ne sont pas validées (`validated = 0`), elles restent visibles dans le journal mais sont **exclues** :
  - des totaux du bilan mensuel (entrées, dépenses, solde, transferts) ;
  - du tableau de bord et des séries par période ;
  - du compteur de transactions ;
  - de la vue groupée par nature (elles sont présentées dans une section distincte « À VALIDER »).
- La validation (`POST /api/transactions/<id>/validate`) passe `validated = 1` et recalcule immédiatement les totaux. Pour un **transfert**, c’est à ce moment que le compte source est débité et le destinataire crédité (§ 5.2.6).
- Une opération en attente peut être modifiée ou supprimée avant validation ; la modification ne la valide pas.

#### 5.2.5 Tableau des opérations, filtres et vues

- **Vues** : « Par ligne » (une opération par ligne) et « Par nature » (groupes dépliables par nature et par type, part en pourcentage, détail des opérations). Les opérations à valider sont isolées en bas.
- **Filtres** : recherche libre (libellé, nature, origine, membre, compte), mois (ou tous les mois), type (recettes, dépenses, transferts), nature et origine. Les listes de natures et d’origines ne proposent que les valeurs présentes sur la période affichée.
- **Choix de l’année** : l’écran **Opérations** propose son propre sélecteur d’année (`ANNÉE`, à gauche des flèches de mois du bilan). Il est synchronisé avec le sélecteur global de la barre supérieure : changer l’un met à jour le bilan du mois, la liste des opérations, les filtres et la liste des années disponibles. Toutes les années proposées affichent leurs douze mois ; l’année en cours et l’année suivante sont toujours disponibles pour saisir une opération future.
- **Cohérence du mois** : le sélecteur de mois du bilan et le filtre de mois sont synchronisés ; changer l’un met à jour l’autre.
- **Mois budgétaire** : la liste, le bilan du mois, les natures et origines proposées et la Vue d’ensemble utilisent le **mois d’imputation** de chaque opération (voir § 6.1), et non son mois calendaire, dès que le jour pivot est différent du 1er.
- **Compteur** : nombre d’opérations affichées, nombre à valider hors totaux, détail des transferts, portée (mois ou toute l’année), mode d’affichage.
- **Chargement concurrencé** : chaque requête porte un numéro ; une réponse obsolète ne peut pas écraser une sélection plus récente.
- **Effacer les filtres** revient au mois en cours (jour pivot compris) et vide type, nature, origine et recherche.

#### 5.2.6 Transferts internes et effet sur les totaux

Un transfert implique deux comptes actifs du foyer. Son effet est calculé par rapport à l’ensemble des **comptes des opérations du ménage** :

| Situation | Effet | Affichage |
| --- | --- | --- |
| Le compte crédité est un compte des opérations, le compte débité non | Recette | « Compté en recette » ; catégorie « Transfert entrant (autre compte) » |
| Le compte débité est un compte des opérations, le compte crédité non | Dépense | « Compté en dépense » ; catégorie « Transfert sortant (autre compte) » |
| Les deux comptes sont des comptes des opérations (ou aucun) | Neutre | « Hors recettes & dépenses » ; section « Transferts internes » |

Les transferts apparaissent avec une icône ⇄, un badge « Transfert interne », le trajet `source → destinataire` et un fond bleuté.

**Soldes des comptes concernés.** Un transfert déplace réellement l’argent d’un compte à l’autre :

- **Création** : le compte source est **débité** du montant (`solde − montant`) et le compte destinataire **crédité** du même montant (`solde + montant`), arrondis au centime.
- **Modification** : l’effet de l’ancien transfert est d’abord annulé (source recréditée, destinataire redébité), puis celui du nouveau transfert est appliqué — que changent le montant, le sens, l’un des deux comptes, ou que l’opération devienne une recette/dépense (l’effet est alors simplement annulé).
- **Suppression** : l’effet est annulé (le montant est rendu au compte source et retiré au destinataire).
- **Validation** : un transfert encore « à valider » (`validated = 0`) n’a aucun effet sur les soldes tant qu’il n’est pas confirmé (✓) ; la validation applique le débit et le crédit.
- Une recette ou une dépense ordinaire ne modifie **jamais** le solde des comptes ; seule la synchronisation manuelle du solde (bouton ⟳, § 5.4.3) remplace un solde par le bilan du mois en cours.
- Aucune migration rétroactive : les transferts enregistrés avant cette règle ne sont pas réappliqués aux soldes.

#### 5.2.7 Bilan du mois et montant sur compte

- **Entrées**, **Dépenses**, **Montant sur compte**, **Solde du compte** avec la formule `montant sur compte + entrées − dépenses`, et **Prévisionnel fin de mois** : `solde du compte + entrées non validées du mois − dépenses non validées du mois`, recalculé à chaque ajout, modification, suppression ou validation d'opération et au changement de mois. Les opérations comptent dans leur mois d'imputation, transferts classés comme dans les totaux validés (neutres exclus). Le détail des montants à valider est affiché sous le prévisionnel, signalé sobrement s'il passe sous zéro ou en baisse marquée.
- Le montant sur compte se modifie en ligne (✎ ou clic sur la valeur, validation par ✓ ou Entrée, annulation par Échap).
- À l’entrée dans un nouveau mois sans montant enregistré, une fenêtre demande le montant disponible au 1er du mois (avec proposition du solde de clôture du mois précédent). À défaut, il vaut 0 €. L’entrée dans un nouveau mois s’apprécie selon le **mois en cours** (jour pivot) : avec un pivot au 25, le changement de mois survient le 25.
- Le bilan affiche aussi la comparaison au mois précédent (variation en %), la tendance et le graphique sparkline de l’année.
- Un mois futur est consultable dès qu’il est choisi dans les sélecteurs, y compris sans opération (bilan à zéro).

#### 5.2.8 Transformer une opération en récurrence

- Bouton **↻** sur une recette ou une dépense (transferts exclus).
- La nouvelle récurrence reprend type, libellé, montant, jour du mois (jour de la date), origine, membre, compte, ventilation exacte et note ; elle est marquée **Auto**.
- L’opération d’origine devient la **première occurrence** (lien `recurring_id`) et n’est pas dupliquée pour son mois.
- **Anti-doublon** : l’application détecte une récurrence déjà liée, identique (même type, libellé et montant) ou proche (même libellé, même origine, ou même montant le même jour). Elle répond `409` avec la liste des conflits et n’enregistre rien sans confirmation (`force`).
- La prochaine occurrence est calculée pour le mois suivant.

#### 5.2.9 Pointage des opérations et jalons de solde des comptes

Première livraison du Lot 1 « Confiance dans les chiffres » (audit expert du 31/12/2026, §6.1 et §6.4) : prouver les soldes des comptes, sans connexion bancaire automatique.

- **État de pointage par opération** (`transactions.pointage_status`), distinct de la validation budgétaire (`validated`) : **saisie** (encodée, pas encore vue sur extrait) → **pointée** (vue sur extrait bancaire) → **rapprochée** (incluse dans un jalon de solde confirmé). Pointer/dépointer se fait en un clic depuis la liste des opérations (colonne POINTAGE, ◎/↩) et depuis la fiche de l'opération, ou **en lot** sur une sélection (cases à cocher + barre de pointage). Une opération sans compte ne peut pas être pointée.
- **Jalons de solde par compte** (`account_balance_milestones`) : date, solde bancaire, source (**extrait**, **import**, **saisie manuelle**), note, confirmé ou non. CRUD complet ; un jalon confirmé ne se modifie ni ne se supprime sans réouverture.
- **Confirmer un jalon** passe les opérations **pointées** du compte jusqu'à sa date en **rapprochées** (transfert : effet signé des deux côtés, l'état vaut pour l'opération entière). Dépointer, modifier ou supprimer une rapprochée est bloqué (409, message clair) : il faut d'abord **rouvrir le jalon**, avec confirmation explicite, ce qui repasse ses rapprochées en pointées.
- **Écran de rapprochement par compte** (Comptes → bouton **Rapprochement**, intégré au shell) : solde bancaire au dernier jalon confirmé, opérations pointées depuis, solde bancaire théorique et **écart restant explicable au clic** (formule, chaque entrée, dates et sources). Formule : `écart = solde cible − (solde du dernier jalon confirmé + Σ effets signés des pointées depuis ce jalon)` (recette +, dépense −, transfert −/+ selon le compte). Le solde cible est le prochain jalon non confirmé (extrait à prouver) s'il existe, sinon le solde du compte encodé dans l'application. Les opérations validées non pointées depuis plus de 30 jours sont signalées.
- **Deux lectures qui coexistent** : le solde budgétaire global au pivot (montant sur compte du bilan mensuel, §5.2.7) reste inchangé et n'est jamais additionné au rapprochement par compte. Pointer ne change ni les totaux ni le **prévisionnel fin de mois** (invariant testé).
- **Contrôles v1** affichés sobrement dans l'écran Comptes : compte sans jalon depuis plus de 60 jours, écart de rapprochement non nul, opération sans compte, solde négatif sur un compte d'épargne.
- **Migration douce** : les opérations existantes arrivent en « saisie », aucun jalon n'est inventé, aucun solde n'est modifié. Démo lecture seule : seed fictif avec opérations pointées/rapprochées, un jalon confirmé et un écart de 37,42 €. Milow répond en lecture sur l'état de pointage et l'écart d'un compte.

#### 5.2.10 Import bancaire CSV, file d'imports et règles de catégorisation

Deuxième livraison du Lot 1 « Confiance dans les chiffres » (audit expert du 31/12/2026, §6.2, §6.3 et §8.5) : fichiers, pas d'agrégation bancaire automatique.

- **Parsing belge** (`bank_import.py`, pur, sans base) : séparateur point-virgule/virgule/tabulation détecté, virgule décimale et milliers, dates jj/mm/aaaa et variantes, en-têtes FR/NL/EN, montant signé ou colonnes débit/crédit séparées, solde après opération quand présent, encodages UTF-8 et Windows-1252.
- **Mapping de colonnes mémorisé par compte** (`bank_import_mappings` : date, montant, débit, crédit, libellé, contrepartie, IBAN contrepartie, communication, solde), détecté au premier import, corrigeable dans l'aperçu, relu ensuite directement.
- **Aperçu ligne par ligne avant toute écriture** (`POST /api/bank-import/preview`, autorisé en démo en lecture seule) : propositions explicables — **nouvelle opération**, **doublon exact** (empreinte `source_key` compte+date+montant+libellé normalisé, proposé en ignorer), **doublon proche** (même compte, montant exact, date ±3 jours, libellé proche, proposé en fusion garder la plus riche), **transfert interne** (IBAN de la contrepartie = autre compte du foyer), **récurrence en attente** reconnue (validée avec la date du relevé plutôt que créer une seconde ligne). Validation humaine ligne par ligne ou lot des propositions sûres (nouvelles déjà classées).
- **Écriture en lot journalisé annulable** (`bank_import_batches`, `bank_import_items`) : opérations importées **pointées**, date réelle du relevé, pivot d'imputation respecté, `import_batch_id` tracé. Annulation en bloc avec confirmation : créées supprimées (effet transfert inversé), fusionnées et récurrences restaurées dans leur état précédent ; lot bloqué si une opération est rapprochée ou si le jalon créé est confirmé. Journal visible dans Comptes (fichier, compte, compteurs créées/fusionnées/transferts/récurrences/ignorées).
- **Jalon de solde proposé** si le CSV porte un solde final : créé seulement si l'utilisateur coche la case, non confirmé, source import, à confirmer dans Rapprochement. Jamais créé en silence.
- **Règles de catégorisation** (`categorization_rules`, Paramètres et « Toujours classer ainsi » depuis l'aperçu) : texte reconnu dans contrepartie/libellé/communication/partout, type et fourchette de montant et compte optionnels, nature/membre/origine proposés, compteur d'applications, désactivation, suppression. Explicites et inspectables, jamais rétroactives sans aperçu.
- **Démo lecture seule** : aperçu d'import possible, écriture et règles refusées (403) ; seed fictif avec lot journalisé et deux règles. Isolation par foyer : tables dans la base du foyer, comme le reste du cœur.

### 5.3 Récurrences

#### 5.3.1 Modèle récurrent

Champs : type (recette/dépense), libellé, montant habituel, **cadence** (Chaque mois ou Ponctuelle), **jour du mois** (1 à 31) ou **date unique**, nature, origine, membre, compte, note, **option Auto**.

- **Cadence « Chaque mois » (`monthly`, défaut)** : le modèle produit une occurrence chaque mois. Le jour est ramené au dernier jour du mois si le mois est plus court (ex. 31 → 28/29/30).
- **Cadence « Ponctuelle (date unique) » (`once`)** : le modèle ne produit **qu’une seule occurrence**, exactement à la date choisie (ex. prime de fin d’année le 24 décembre). Le sélecteur « Date unique » remplace le champ « Jour du mois » ; le jour affiché (et `day`) est dérivé de cette date. Une date unique manquante ou invalide est refusée (HTTP 400), ainsi qu’une cadence inconnue.
- Changer la cadence dans l’édition d’un modèle est possible : passer de ponctuel à mensuel efface la date unique, passer de mensuel à ponctuel demande une date unique.
- Les modèles sans cadence explicite restent mensuels (compatibilité avec les appels existants).
- La liste des modèles affiche le badge **Unique** et la mention « Ponctuelle · <date> » pour un modèle ponctuel.
- Modifier un modèle ne modifie **pas** les occurrences déjà créées.
- Supprimer un modèle laisse les occurrences existantes dans le journal (le lien `recurring_id` est effacé par `ON DELETE SET NULL`).
- Les modèles peuvent avoir été créés depuis une opération (mention « Depuis opération », toujours mensuelle) ou manuellement.

#### 5.3.2 Génération manuelle

- Depuis l’écran Récurrences : période **Un mois**, **Un trimestre** ou **Toute l’année**, pour l’année sélectionnée.
- Un modèle **ponctuel** n’est généré que pour le mois de sa date unique : les autres mois de la période ne créent rien pour ce modèle. Une génération annuelle ne crée donc l’occurrence qu’une fois, à sa date exacte.
- Les mois à venir sont ignorés (année en cours bornée au **mois en cours**, calculé avec le jour pivot, ou au mois préparé) ; le résultat indique `clamped_future`.
- La génération est **idempotente** : si une occurrence existe déjà pour le modèle et le mois (`source_key` ou `recurring_id` + mois), elle est comparée au modèle. Identique → ignorée ; différente (montant, date, ventilation…) → `409` avec la liste des conflits, puis mise à jour après confirmation (`force`).
- Résultat : nombre créées, mises à jour, déjà à jour.

#### 5.3.3 Occurrences automatiques (« Auto »)

- **Au changement de mois** : à l’ouverture de l’application, au retour de focus ou de visibilité, si le **mois en cours** a changé (avec un jour pivot au 25, le changement survient le 25), l’application lance la génération automatique du mois en cours.
- **Modèles concernés** : actifs, option Auto, sans occurrence déjà existante pour le mois et sans opération manuelle équivalente (même type et même libellé, ou même origine) déjà saisie dans le mois. Un modèle ponctuel n’est concerné que le mois de sa date unique.
- **Statut selon le contenu du mois** :
  - le mois ne contient **aucune opération** : les occurrences créées sont **à valider** (`validated = 0`) et n’entrent pas dans les totaux ;
  - le mois contient **déjà au moins une opération** : les occurrences créées sont validées d’office (`validated = 1`), comme auparavant.
- Le résultat indique `created`, `pending_created`, `skipped_existing`, `skipped_manual` et le détail par modèle.
- Un mois passé peut être traité manuellement ; un mois futur est refusé.

#### 5.3.4 Préparer le mois suivant

Objectif : anticiper le mois qui vient sans attendre la fin du mois en cours (exemple : paie du 25, renouvellement anticipé). Le « mois suivant » est celui qui suit le **mois en cours** (calculé avec le jour pivot, § 5.11.5) : avec un pivot au 25, préparer le 25 décembre prépare janvier de l’année suivante.

- Bouton **« Préparer le mois suivant »** dans **Opérations** et dans **Récurrences**.
- Action : pour chaque modèle actif avec option Auto concerné par le mois suivant, crée l’occurrence avec `validated = 0`, sans doublon (idempotent). Les modèles sans option Auto ne sont pas préparés ; un modèle ponctuel n’est préparé que si sa date unique tombe dans le mois suivant.
- Le mois préparé est enregistré dans les réglages (`prepared_period`) et devient **consultable** : ses opérations, son bilan mensuel, son tableau de bord et les sélecteurs de mois l’incluent. Un seul mois préparé est mémorisé ; préparer un autre mois remplace la référence.
- Les occurrences préparées ne comptent dans les totaux qu’après validation individuelle (✓).
- La saisie manuelle d’une opération datée dans un mois futur est indépendamment autorisée (voir § 5.2.1) ; préparer le mois ne remplace pas cette possibilité.
- Si aucun modèle Auto n’existe, l’action ne prépare rien et l’interface le signale.

#### 5.3.5 Règles de liaison et de cohérence

- Une occurrence garde un lien vers son modèle tant que celui-ci existe.
- La clé `source_key = recurring:<id>:AAAA-MM` garantit l’unicité par modèle et par mois.
- Une opération manuelle équivalente (même libellé ou même origine) empêche la génération automatique pour ce modèle sur ce mois.

### 5.4 Mon ménage

#### 5.4.1 Membres

- Champs : nom (unique, obligatoire), place dans la famille (Père, Mère, Fils, Beau-fils, Fille, Belle-fille, Autre parenté), situation familiale (Célibataire, Marié, Cohabitant), date de naissance, statut « à charge ».
- La fiche membre comporte cinq onglets : **Identité**, **Carrière et situation professionnelle** (statut, activité, revenus, primes, chèques repas, parcours — voir § 5.4.4), **Pension** (régime, âge légal, première date possible, date à l’âge légal, pension mensuelle estimée, compléments épargne/rente, date de mise à jour ; le détail vit dans le plugin Pension § 5.31), **Parcours & langues** et **CV**.
- **Ordre personnalisable** : glisser-déposer par la poignée ⠿ ou boutons ▲ / ▼ ; l’ordre est enregistré et réutilisé dans les onglets de comptes et les listes de membres des formulaires.
- **Suppression (archivage)** : le membre devient inactif, ses comptes sont archivés, sa part de copropriété est retirée ; chaque bien dont il était propriétaire est réattribué à un autre copropriétaire actif s’il en reste, sinon archivé. Un évènement « Archivage — nom » est consigné dans l’histoire du foyer.
- **Départ d’un membre** (bouton × de la ligne, fenêtre « Faire quitter le foyer ») : date, **motif** (Départ volontaire, Études / indépendance, Mise en couple, Séparation, Décès, Autre) et note. Le membre devient inactif, ses comptes sont archivés, sa part de copropriété est retirée, et un **évènement de vie** est créé automatiquement dans l’histoire du foyer avec le **ton** correspondant (heureux, neutre ou triste) — voir § 5.4.8. Sa fiche conserve `departed_at`, `departure_kind` et `departure_note`.

#### 5.4.2 Comptes (écran dédié « Comptes »)

Les comptes du foyer et des membres disposent de leur **propre écran « Comptes »** dans le menu latéral (famille *Foyer & patrimoine*), entre Mon ménage et Patrimoine : le panneau « Comptes courants, épargne & placements » y est désormais **isolé**, avec son propre bouton **Ajouter un compte**. Le bouton **Comptes** de la ligne d’un membre reste présent dans **Mon ménage** : il bascule sur l’écran Comptes avec le bon propriétaire sélectionné et fait défiler jusqu’au panneau.

Types : **Compte courant**, **Épargne**, **Compte titre**, **Gestion discrétionnaire**, **Compte crypto**, **Compte spécial**.

Champs : nom, banque/courtier, propriétaire (membre ou « Comptes communs »), type, solde, objectif et montant investi (selon le type), numéro de compte, statut (Actif, Inactif, Gelé, Bloqué), note, indicateur « opérations du ménage ».

- Les comptes courants affichent un simple solde (sans objectif ni montant investi) ; les placements suivent le montant investi et la plus-value.
- Le statut est indicatif et n’exclut pas le compte des totaux du membre.
- Sous-totaux par type par membre, dont le **TOTAL ÉPARGNE** (comptes de type Épargne), calculés sur tous les comptes du membre même si un filtre de type est actif.
- **Ordre personnalisable par propriétaire** (glisser-déposer, ▲ / ▼). Un compte courant sans équivalent se place en première position ; changer le propriétaire d’un compte le place en fin de liste du nouveau propriétaire.
- Suppression : archivage logique (`active = 0`) ; les comptes désignés pour les opérations redeviennent neutres.

#### 5.4.3 Comptes des opérations du ménage

- Bloc dédié dans **Mon ménage** : cocher/décocher les comptes courants actifs utilisés pour les recettes et dépenses du foyer.
- Une étoile ★ désigne le **compte proposé par défaut** ; s’il n’y a qu’un compte désigné, il est automatiquement proposé par défaut.
- Sans compte désigné, les mentions indiquent « aucun compte désigné » et les opérations sont enregistrées sans compte.
- Seuls les comptes de type **Compte courant** actifs peuvent être désignés ; changer le type d’un compte efface la désignation.
- **Synchronisation du solde avec Opérations** : la ligne d’un compte **Compte courant** désigné « Opérations du ménage » porte une petite option ⟳ (bouton `data-savings-sync`). Elle n’est jamais appliquée automatiquement : un clic demande confirmation puis appelle `POST /api/savings/<id>/sync-balance`, qui remplace le solde du compte par le **solde du mois en cours** de l’écran Opérations (`montant sur compte` + recettes − dépenses de ce mois, opérations validées et transferts comptés compris). Le mois visé est le mois en cours calculé avec le jour pivot (§ 5.11.5). Le compte, le mois et les montants utilisés sont renvoyés.
- **Plusieurs comptes désignés** : le bilan des opérations leur est commun et ne peut pas être attribué à un seul compte ; l’option ⟳ est alors **grisée** (désactivée dans l’interface, refusée par l’API avec un message explicite). Un compte courant non désigné ou un compte d’un autre type ne propose pas l’option.

#### 5.4.4 Carrière et situation professionnelle du membre

- **Statut social** (onglet « Carrière et situation professionnelle » de la fiche membre, bouton **Carrière** sur la ligne du membre) : Travailleur salarié, Indépendant, Fonctionnaire, Retraité / pensionné, Chômeur, Étudiant, Maladie / invalidité, Autre. Le statut choisi **pilote les champs affichés** (les autres sont masqués) et adapte les libellés : employeur, raison sociale, organisme de pension, organisme de paiement, indemnité, etc.
- **Onglets de la fiche membre** : **Identité** (nom, famille, naissance, à charge, contact du CV : ville, téléphone, e-mail), **Carrière et situation professionnelle**, **Pension**, **Parcours & langues** et **CV**. Le bouton **CV** de la ligne ouvre directement l’onglet CV et génère le document.
- **Activité** : depuis le (ancienneté calculée en années et mois), employeur / organisme, secteur d’activité (Santé, Enseignement, Administration publique, Finance / assurances, Informatique / télécoms, Industrie, Construction, Commerce / Horeca, Services aux entreprises, Transport / logistique, Énergie / environnement, Autre), fonction actuelle, régime de travail (temps plein, temps partiel, autre).
- **Étudiant** : niveau d’études (secondaire inférieur, secondaire supérieur, bachelier, master, doctorat, formation professionnelle, autre), domaine / orientation, établissement, année ou date de fin d’études prévue, **objectifs / projet** (texte libre).
- **Rémunérations mensuelles** : brut et net mensuels saisis ; un net supérieur au brut est refusé.
- **Primes** : **13e mois** et **pécule de vacances / congés payés** exprimés en **pourcentage d’un salaire mensuel** (ex. 100 % et 92 %), et **autres primes annuelles** en montant (bonus, commission, prime d’ancienneté).
- **Chèques repas** : valeur faciale, nombre de jours par mois et part patronale (%) ; la part patronale et la part du travailleur (le reste) sont distinguées.
- **Vue mensuelle** : mensuel brut et net + 13e mois et pécule **lissés sur 12 mois** + autres primes ÷ 12 ; chèques repas du mois.
- **Projection annuelle** : `12 × mensuel + 13e mois + pécule + autres primes`. Le net annuel applique aux autres primes le rapport `net ÷ brut` du salaire déclaré.
- **Comparaison aux salaires médians** : le salaire mensuel brut est rapporté au **salaire médian belge** et au **salaire médian de l’Union européenne** (Eurostat, Structure of Earnings Survey `earn_ses_pub2s`, revenus horaires bruts médians convertis sur 38 h/semaine = 164,67 h/mois ; cache local 30 jours et valeurs de repli intégrées si l’API Eurostat est injoignable). Position affichée : « Sous la médiane » (< 85 %), « Dans la médiane » (85–115 %), « Au-dessus de la médiane » (> 115 %).
- **Assistant de calcul brut ↔ net** : `POST /api/social/salary-conversion` — modèle belge simplifié (ONSS salarié 13,07 %, frais forfaitaires 27 % plafonnés à 5 750 €, quotité exemptée 10 910 €, barème fédéral 25/40/45/50 %, additionnels communaux 7 %, hors cotisation spéciale de sécurité sociale et charges de famille). Estimation indicative, dans les deux sens, avec un bouton qui reporte le brut et le net estimés dans la fiche.
- **Parcours et évolution de carrière** : l’onglet **Parcours & langues** regroupe quatre listes alimentées par une même fenêtre d’ajout, dont les champs s’adaptent ne piste (scolarité, professionnel, projet) :
  - **Parcours scolaire** : période (début, fin ou fin prévue), type (**Année scolaire**, **Diplôme**, **Échange**, **Formation**, **Certificat**, **Autre**), intitulé du diplôme ou de la formation, établissement, **niveau d’études** (secondaire, bachelier, master, doctorat, formation professionnelle), mention / description.
  - **Parcours professionnel** : période (une fin vide = poste en cours), type (**Embauche**, **Poste**, **Promotion**, **Changement de fonction**, **Revalorisation**, **Chômage**, **Retraite**, **Autre**), intitulé, société / employeur, poste / fonction, salaire brut et net, missions / réalisations. La ligne **Aujourd’hui** reflète la situation actuelle si aucun poste n’est en cours ; l’**évolution** compare le salaire actuel au premier salaire du parcours professionnel (écart en € et en %).
  - **Projets majeurs** : période, type (**Projet**, **Mission**, **Réalisation**, **Publication**, **Autre**), nom du projet, client / organisation, contexte, description.
  - **Langues** : langue, **niveau CECRL** (Langue maternelle, C2, C1, B2, B1, A2, A1), certification (Selor, TOEFL, DELF…) et note ; la liste est triée par niveau décroissant.
  - Validations : date de début obligatoire, date de fin postérieure ou égale, type d’étape propre à la piste, niveau d’études dans la liste, net inférieur ou égal au brut.
- **CV génératif** (`GET /api/members/<id>/cv`) : sur base de la fiche, du parcours, des langues et des compétences, l’application produit un CV en **sections classiques** : en-tête (nom, accroche, ville · téléphone · e-mail, naissance · situation familiale), **Profil**, **Expérience professionnelle** (du plus récent au plus ancien, période `MM/AAAA – MM/AAAA` ou `MM/AAAA – aujourd’hui`), **Formation**, **Langues**, **Compétences**, **Projets**. Si aucun poste en cours n’est saisi, la situation actuelle complète l’expérience. Les sections vides sont listées comme « à compléter ». Le CV est affiché à l’écran, peut être **imprimé / enregistré en PDF** (seule la feuille du CV est imprimée), **copié en texte** ou **téléchargé en Markdown** (`.md`).
- **Ligne du membre (Mon ménage)** : badge de statut coloré, contexte (employeur · fonction · régime · secteur) ou études, ancienneté, revenus mensuels et annuels, primes et chèques repas, comparaison « % de la médiane » belge et européenne, évolution de carrière ; boutons **Comptes**, **Situation** et **CV**.
- **Synthèse du ménage** : bloc « Revenus déclarés du foyer » sous l’en-tête de la liste : net et brut mensuels, net et brut annuels (primes comprises), chèques repas mensuels.
- Archiver un membre supprime aussi ses étapes de parcours et ses langues (cascade `member_social_events`, `member_languages`).

#### 5.4.5 Portrait du membre (photo ou dessin animé)

- Onglet **Identité** de la fiche membre : bloc **Portrait du membre** (aperçu rond, bouton **Choisir une photo**, bouton **Retirer**, sélecteur **Style** : Photo ou Dessin animé).
- Le fichier est choisi depuis un **PC, une tablette ou un GSM** (`<input type="file" accept="image/*">` : sur téléphone, la galerie ou l’appareil photo est proposé).
- L’image est **recadrée et allégée dans le navigateur** (côté maximum 480 px, JPEG 0,82) avant l’envoi : la requête reste légère et la base compacte. Le serveur accepte une image en **data URL** (PNG, JPEG, WebP, GIF, SVG) de **900 000 caractères maximum** ; tout autre texte est refusé (HTTP 400).
- Colonnes `members.photo` (data URL) et `members.photo_style` (`normal` ou `cartoon`, défaut `normal`), ajoutées automatiquement aux bases existantes (`ensure_column`).
- **Style Dessin animé** : la même photo est affichée à travers le filtre SVG `#toonFilter` (lissage, postérisation des couleurs par palettes, puis contours) — aucun traitement n’est appliqué à l’image stockée : changer de style ne modifie pas la photo et reste réversible.
- Le portrait apparaît sur la **ligne du membre**, dans l’**arbre de la famille**, dans la **fiche médicale** et la ligne du temps (Santé), et sur les cartes d’animaux.
- À défaut de photo, les **initiales** du membre remplacent le portrait.

#### 5.4.6 Arbre de la famille (organigramme)

- Panneau **Arbre de la famille** dans **Mon ménage**, **replié par défaut** : le bouton **Afficher l’arbre / Replier l’arbre** (`#toggleFamilyTree`, attributs `aria-expanded` et `aria-controls`) ouvre ou ferme le corps (`.family-tree-body`) pour étendre la page ou la dégager. Le badge du panneau reste visible plié (personnes et animaux).
- Toujours dans **Mon ménage** : les **parents** (membres non à charge, ou place « Père », « Mère », « Autre parenté ») en haut, un trait de liaison, puis les **enfants** (statut « à charge » ou place Fils, Fille, Beau-fils, Belle-fille), puis les **animaux du foyer** au pied de l’arbre.
- Chaque nœud montre **portrait (ou initiales)**, nom, place dans la famille et **âge** (années, ou mois pour un bébé).
- Un clic sur une personne ouvre sa **fiche membre** (onglet Identité) ; un clic sur un animal ouvre sa fiche d’animal.
- Le badge du panneau compte les personnes et les animaux (« 4 PERSONNES · 6 ANIMAUX »).

#### 5.4.7 Animaux du foyer

- Panneau **Animaux du foyer** (Mon ménage) : cartes avec photo, nom, espèce, race, âge, sexe, robe, membre rattaché et notes ; boutons ✎ modifier et × supprimer.
- **Espèces admises (liste fermée)** : **Chien, Chat, Lapin, Hamster, Cochon d’Inde, Perroquet, Perruche, Tortue terrestre**. Toute autre espèce est refusée (HTTP 400).
- Champs : nom (obligatoire), espèce (obligatoire), race, sexe (Mâle / Femelle / non précisé), date de naissance, date d’arrivée au foyer, robe / couleur, membre rattaché (ou « animal du foyer »), notes, photo et style de portrait (mêmes règles que le portrait d’un membre).
- **API** : `GET /api/pets`, `POST /api/pets`, `PUT /api/pets/<id>`, `DELETE /api/pets/<id>`. La suppression est définitive (aucune donnée liée n’est perdue).
- Les animaux ne sont **pas** des membres : ils n’apparaissent ni dans les revenus, ni dans le suivi médical (réservé aux membres humains).

#### 5.4.8 Vie du foyer : évènements marquants et départs

Une famille évolue : les enfants grandissent et quittent le nid, un couple se sépare ou s’étend. L’écran **Mon ménage** conserve la **trace de chaque évènement de vie** du ménage, heureux ou triste.

- **Panneau « Évènements de vie du ménage »** : liste chronologique (le plus récent d’abord) avec icône de ton (🎉 heureux, 📌 neutre, 🕯 triste), intitulé, **type**, membre concerné, date et note ; boutons ✎ modifier et × supprimer.
- **Types d’évènement** : Arrivée, Naissance, Adoption, Mariage, Déménagement, Départ, Décès, Séparation, Autre.
- **Ton de l’évènement** : **heureux**, **neutre** ou **triste** — les évènements tristes (décès, séparation) sont présentés en corail, les heureux en vert, les neutres en bleu.
- **Champs** : date (obligatoire), type, intitulé (obligatoire), membre concerné (facultatif), ton, note. Le nom du membre est recopié dans `member_name` pour rester lisible même si le membre est ensuite retiré.
- **Départ d’un membre** : le bouton × de la ligne d’un membre ouvre la fenêtre **Faire quitter le foyer** — date (obligatoire), **motif** (Départ volontaire, Études / indépendance, Mise en couple, Séparation, Décès, Autre) et note. Le membre devient inactif, ses comptes sont archivés, sa part de copropriété est retirée, et un évènement est créé automatiquement : « Départ », « Décès » ou « Séparation » selon le motif, avec le ton correspondant (Études et mise en couple = heureux, décès et séparation = triste, autres = neutre).
- Un **archivage simple** (`DELETE /api/members/<id>`, par exemple depuis l’API) laisse lui aussi une trace « Départ » neutre dans l’histoire du foyer.
- **API** : `GET /api/household-events`, `POST /api/household-events`, `PUT /api/household-events/<id>`, `DELETE /api/household-events/<id>`, et `POST /api/members/<id>/departure` (date, motif, note) qui renvoie `{ok, member, event}`.

### 5.5 Patrimoine

#### 5.5.1 Fiche d’un bien

Champs communs : nom, adresse, origine (Achat, Succession…), type, valeur d’achat, valeur actuelle, état, note, année d’acquisition, propriétaires (un ou plusieurs membres), occupation, emprunt contracté (dates de début et de fin, montant emprunté, mensualité).

Champs par type :

- **Maison / Villa / Appartement / Immeuble** : surface habitable, nombre de chambres, surface du terrain, nombre de façades, statut (Modeste, Normal, Élevé, Prestigieux), équipements (panneaux photovoltaïques, garage, cave, piscine et son type, cuisine équipée), surfaces annexes (garage, caves, parking), description des annexes, PEB (A+++ à G), sources d’énergie, revenu cadastral, résidence principale / seconde résidence / en location (type de bail, loyer mensuel, compte du propriétaire, charges locatives pour un appartement), n° d’étage pour un appartement.
- **Terrain** : statut (À bâtir ou Autre), surface ou dimensions (longueur, largeur, profondeur).

#### 5.5.2 Copropriété et résidence du ménage

- Un bien peut appartenir à plusieurs membres ; archiver un copropriétaire retire sa quote-part et le bien n’est archivé que lorsqu’il ne reste plus aucun propriétaire actif.
- Le bien dont l’occupation est **Résidence principale** est la **résidence du ménage** : sa carte est remontée en tête, dans le bloc « Résidence du ménage », et n’est pas répétée dans les groupes par propriétaire. Le filtre par membre s’y applique aussi.

#### 5.5.3 Localisation et estimation de marché

- **Géocodage** : bouton « Localiser l’adresse » (OpenStreetMap / Nominatim) ou ajustement du repère sur une carte Leaflet ; le code commune NIS est complété par géocodage inverse si nécessaire.
- **Estimation** : bouton « Estimer le marché ». Calcul indicatif à partir des prix médians publics Statbel (secteur statistique agrégé par commune et arrondissement, ventes communales historiques, recalage des petites communes sur l’arrondissement), ajusté par :
  - le type de bien, l’état, la surface, l’étage ;
  - le statut, le PEB, les équipements (piscine, photovoltaïque, cuisine équipée) ;
  - les surfaces annexes (garage, cave, parking) et le terrain excédentaire au-delà de 400 m² ;
  - le prix d’achat (60 % modèle / 40 % prix d’achat, poids réduit si l’écart est extrême) et l’année d’acquisition (indexation sur l’évolution locale du marché) ;
  - pour un bien loué, le rendement locatif brut.
- Le résultat affiche une fourchette, la tendance à 1 an et 5 ans, un conseil indicatif (« Plutôt garder », « À surveiller », « Envisager la vente ») et le détail méthode. Il est enregistré avec le bien (`market_json`) ; modifier un paramètre influent marque l’estimation comme obsolète.
- **Cache** : données Statbel mises en cache 30 jours dans `instance/marche_cache.json.gz`. Sans Internet, la carte et les appels de géocodage/estimation sont indisponibles avec un message explicite ; les biens et estimations déjà enregistrés restent consultables.

#### 5.5.4 Tuile « Financement et rentrées »

Sous le filtre par membre, synthèse des biens affichés : emprunts (période, statut, mensualité, capital, totaux), rentrées locatives par bien et au total (par mois et par an), charges locatives des appartements ventilées à part (« à remettre au syndic, hors revenu »), total encaissé (loyer + charges) distingué du revenu locatif, écart mensuel loyers − mensualités.

#### 5.5.5 Fiche bien approfondie, registre, actif net (Lot 3)

- **Socle commun** : adresse structurée (rue, numéro, code postal, commune, pays), origine étendue (Achat, Héritage/Succession, Donation, Construction, Autre) avec date, valeur de succession, valeur actuelle datée et sourcée, revenu cadastral daté (indexé oui/non/inconnu). Propriétaires avec **quote-part (%) et nature du droit** chacun ; coïndivisaires externes consignables ; total ≠ 100 % signalé sans blocage ; quotes-parts absentes jamais inventées.
- **Volets repliables** dans le formulaire : Cadastre (division, section, parcelle, CAPAKey, contenance, nature, géomètre) ; Urbanisme & terrain (plan de secteur en zones % et m² déduits l'un de l'autre, parcelle exacte réservée à la construction, profondeur/largeur, part constructible et verte/agricole en % et m², prix au m² par partie, zone inondable, contraintes, règles communales, permis, certificat, avis officiel) ; Raccordements (eau, égouttage, électricité, gaz, télécom, voirie en liste fermée : raccordé / raccordable à rue / avec extension / non raccordable / inconnu / non applicable, distance, gestionnaire, coût estimé) ; Actes & droits (acte, servitudes, indivision, hypothèque, bail à ferme avec occupant et échéance) ; Technique (année de construction, PEB valeur/date/échéance/certificateur, chauffage, toiture, électricité, cuve, travaux) ; Copropriété (quotes-parts n/m, lots, syndic et contact, fonds de réserve/roulement, provision, dernière AG, travaux votés) ; Documents.
- **« Inconnu » explicite** : chaque champ de contrainte distingue « pas encore cherché » (vide) de « cherché, inconnu » ; les données urbanistiques sont **consignées avec source et date, sans aucune conclusion juridique** (mention affichée sur la fiche et la carte : à confirmer auprès de la commune, du Géoportail wallon ou du notaire).
- **Registre de documents du bien** : type (acte d'achat, acte de base, PEB, certificat d'urbanisme, plan cadastral, bail signé, assurance habitation, garantie…), titre, référence, **où se trouve le document**, dates, échéance, résumé, personne informée. **Registre seul : aucun fichier n'est hébergé.**
- **Valorisations historisées** : chaque changement de valeur actuelle (ou de sa date) est consigné ; ajout manuel possible avec option « en faire la valeur actuelle ».
- **Actif net historisé** : panneau en tête du Patrimoine, formule affichée (biens + comptes actifs − capital restant dû), limites explicites (hors pension complémentaire, assurance-vie, mobilier), biens sans date de valeur signalés, instantané du jour historisable (remplacement confirmé si déjà fait).
- **Score de complétude** par fiche (barre + éléments manquants), adapté au type de bien ; **explicabilité** « D'où vient cette valeur ? » sur chaque carte.
- **Composant adresse réutilisable** partout où une adresse se saisit (bien, membre, projet, voyage, agence, praticien, compagnie, lieu d'activité, plugins Santé/Protection/Loisirs/Vacances) : autocomplétion **OpenStreetMap/Nominatim** sur action explicite de saisie, saisie manuelle toujours possible, latitude/longitude stockées avec **source et date**, carte d'aperçu **Leaflet vendorisé** (aucun CDN ; tuiles OSM chargées seulement à l'ouverture de la carte), lien itinéraire, adresse structurée. Fournisseur par défaut gratuit et sans clé ; **Google Maps API** (Places/Geocoding) documenté comme option exigeant compte Google Cloud, clé API stockée de façon sûre, facturation et **choix explicite du foyer** — non activé. En démo lecture seule, aucune autocomplétion ni écriture ; en test, appels réseau mockés.
- **API** : `GET /api/properties/<id>` (détail, documents, valorisations), CRUD `.../documents`, `POST .../valuations`, `GET /api/patrimoine/net-worth`, `POST /api/patrimoine/net-worth/snapshots`, `POST /api/geo/search`, `GET /api/geo/provider`, `GET|PUT /api/geo-locations` (localisations génériques par entité). Migration douce : colonnes et tables ajoutées sans écraser l'existant.

### 5.6 Locations & rentes

#### 5.6.1 Locataire, bail et gestion

- **Locataire actuel** : identité, état civil, date de naissance, e-mail et téléphone facultatifs, composition du ménage connue, date de début d’occupation, indicateur de confiance (1 à 5), commentaire.
- **Bail** : type (Bail classique, AIS (social), RBnB, Autre), jour d’échéance (1 à 31), charges locatives mensuelles (appartement uniquement), garantie locative (montant, type, date — masquée et ignorée pour une gestion AIS), gestionnaire (Propriétaire, Agence immobilière / expert, Agence sociale) et coordonnées de l’agence.
- **Indexation automatique** : loyer de base, indice santé de base, dernier indice connu et son mois ; coefficient = dernier indice ÷ indice de base ; loyer indexé ; date anniversaire de prise en compte du prochain indice ; statut « à appliquer » ou « à jour ».
- **Indice santé Statbel** : bouton « Dernier indice santé (Statbel) » ; cache 7 jours (`instance/indice_sante_cache.json`) ; base 2013 = 100 par défaut ; valeurs modifiables ; avertissement si l’indice de base semble d’une autre base.
- **Loyer à payer** : calculé automatiquement (loyer indexé ou loyer de base si indexation désactivée), ajustable à la main (geste commercial ou majoration) ; écart affiché par mois et par an ; « Revenir au loyer calculé » rétablit la valeur automatique ; un montant égal au loyer calculé n’est pas un ajustement.
- **Sortie** : date, raison (fin de bail, départ volontaire, non-paiement / litige, vente, reprise, autre), explication. Le locataire passe dans l’historique ; un nouveau locataire peut être saisi sans effacer les anciens.
- Dates saisies en français (`jj/mm/aaaa`, mois `mm/aaaa`), enregistrées en `AAAA-MM-JJ`.

#### 5.6.2 Suivi des paiements

- **En-tête** : biens loués, locataires en place, loyers attendus/mois (hors charges), paiements non enregistrés, encaissé sur 12 mois.
- **Alertes** : un mois échu n’est en retard qu’au **1er jour ouvrable suivant 5 jours ouvrables** après l’échéance (jours ouvrables = lundi à vendredi, jours fériés non déduits). Pendant la tolérance, le mois reste « Non enregistré » avec la mention « Tolérance de 5 jours ouvrables · jusqu’au … ».
- **Ligne de paiement** : proposée 3 jours ouvrables avant l’échéance (ou dès qu’un paiement existe).
- **Statuts** : Payé, Partiel, Non enregistré, À venir.
- **Montant attendu** : loyer à payer + charges locatives pour un appartement ; loyer seul sinon.
- **Prorata du mois d’entrée** : `loyer attendu × jours occupés ÷ jours du mois` ; les jours occupés vont du jour d’entrée inclus au dernier jour du mois ; s’applique au total loyer + charges.
- **Paiement unique par mois**, jamais créé automatiquement ; fenêtre préremplie (montant attendu, restant dû, date du jour, moyen : Virement, Comptant, Chèque, Autre ; note) ; « Compléter » ajoute au paiement existant ; un paiement peut être modifié ou supprimé.
- Un paiement ne peut pas concerner un mois antérieur au début du bail ; un mois futur n’est accepté que si sa ligne est proposée.

#### 5.6.3 Courriers

Trois familles : **relance** (dès un loyer en retard ; délai de régularisation de 8 jours), **mise en demeure** (retards de plus de deux mois ; délai de 10 jours), **congé / renon** (vente ou travaux ; date de fin de bail, 3 mois à défaut). L’aperçu est modifiable (objet et texte), avec « Rétablir le texte généré », copie, téléchargement `.txt`, impression et **envoi par e-mail** au locataire si son adresse est valide et SMTP configuré. Les modèles par défaut sont modifiables dans **Paramètres › Gestion des lettres et documents location**. Ces courriers sont indicatifs et ne remplacent pas un conseil juridique.

#### 5.6.4 Archives annuelles

- Bouton « Archiver l’année… » : vérification (année, nombre de loyers suivis, mois payés, total versé, attendu, restant dû, impayés éventuels) puis confirmation.
- Après archivage : le tableau des paiements de l’année est remplacé par une tuile d’archive (locataire, date, total versé, mois payés, impayés et restant dû). Une seule archive par bien et par année.
- « Désarchiver » supprime l’archive : le tableau et les paiements intacts réapparaissent. L’archive est conservée même si le locataire a quitté le bien.

### 5.7 Emprunts

#### 5.7.1 Conditions et calculs

- Types : Voiture, Véhicule / Moto, Appartement, Maison, Terrain, Immeuble, Travaux / Rénovation, Études, Autre.
- Champs : libellé, type, banque/organisme, n° de contrat, objet financé, bien financé éventuel, emprunteur (Commun (foyer) ou membre), capital emprunté, taux annuel (%), durée en mois, date de signature, première mensualité, jour d’échéance, mensualité hors assurance (calculée automatiquement par annuité si vide), assurance mensuelle, frais de dossier, note, formule de financement.
- Taux 0 % accepté : `mensualité = capital ÷ durée`.
- Aperçu en direct : mensualité, intérêts totaux prévus, coût total du crédit, fin prévue.
- Échéancier prévisionnel : date, intérêts, capital, capital restant ; dernière échéance ajustée pour solder le capital.

#### 5.7.2 Versements et suivi

- Versements facultatifs ; sans versement, le capital restant dû reste le capital emprunté.
- Fenêtre préremplie (date, moyen : Prélèvement, Virement, Comptant, Chèque, Autre, montant = mensualité + assurance). Répartition automatique : assurance, intérêts du mois (capital restant × taux mensuel), puis capital ; chaque part reste modifiable ; la somme doit correspondre au montant et le capital ne peut pas dépasser le capital restant dû.
- Un versement peut être modifié ou supprimé : capital restant dû, mensualités restantes et progression sont recalculés.
- Suivi : progression (barre et %), capital remboursé, intérêts, assurance, frais, total versé, capital restant dû, mensualités restantes, prochaine échéance, dernier versement, historique avec solde restant après chaque versement. Emprunt soldé → statut **Remboursé**.
- Supprimer un emprunt retire aussi ses versements.

#### 5.7.3 Renting financier (véhicule)

- Formule **Renting financier (voiture / véhicule)** : type de véhicule limité à Voiture ou Véhicule / Moto, **montant à financer**, taux, durée de 1 à 60 mois, **premier loyer** (facultatif), loyer mensuel hors assurance, **valeur de rachat** et **taux de TVA**.
- **Montants hors TVA** : montant à financer, premier loyer, loyer mensuel et valeur de rachat sont saisis **HTVA**. Le taux de TVA (21 % proposé par défaut) sert uniquement à afficher le **loyer TVAC** et le coût TVAC à titre d’information ; l’amortissement reste calculé hors TVA.
- **Premier loyer** : montant hors TVA de la première échéance (souvent majoré). Il est **hors capital** : c’est un apport versé avant les loyers mensuels, il n’amortit rien et n’a donc pas à couvrir d’intérêts. Vide ou 0 → le premier loyer est le loyer mensuel (et les loyers couvrent alors `durée` échéances).
- **Loyer mensuel** : calculé pour couvrir le **capital engagé** (`montant à financer − valeur de rachat` actualisée). Avec un premier loyer distinct, il reste `durée − 1` loyers (le premier loyer occupe la première échéance) : taux 0 % → `(montant − valeur de rachat) ÷ (durée − 1)` ; taux > 0 → annuité constante sur `durée − 1` échéances.
- **Taux annuel déduit du loyer (formule TAUX d’Excel)** : en renting, le loyer est la donnée du contrat ; le taux annuel en découle par `=TAUX(nb de loyers; loyer; montant à financer; −valeur de rachat) × 12` (résolution par dichotomie du taux mensuel tel que `capital = loyer × (1 − (1 + r)^−n) / r + rachat × (1 + r)^−n`). Le champ « Taux annuel » affiche ce taux déduit dès qu’un loyer est saisi et le loyer saisi remplace le taux saisi. Si le loyer ne couvre pas le capital au taux 0 %, l’enregistrement est refusé (loyer trop bas). Laissez le loyer vide pour calculer le loyer à partir d’un taux.
- **Répartition intérêts / capital** : chaque loyer mensuel se décompose en `intérêts = capital restant × taux mensuel` (décroissants) et `capital = loyer − intérêts` (croissant) : la part de capital augmente de mois en mois à mesure que les intérêts diminuent. L’aperçu montre le taux déduit, le premier et le dernier loyer décomposés.
- **Aperçu et fiche** : loyer mensuel HTVA et TVAC, taux annuel déduit du loyer, premier loyer HTVA et TVAC, valeur de rachat HTVA et TVAC, coût total prévu HTVA et TVAC (avec la TVA sur loyers et rachat).
- **Échéancier** : première ligne = **1er loyer** (libellé « 1er loyer », intérêts et capital à zéro, capital restant inchangé), puis loyers mensuels fixes qui amortissent le capital entier ; intérêts sur le capital restant (valeur de rachat comprise) au taux annuel déduit du loyer ; dernière échéance ramenant le capital restant à la valeur de rachat, puis ligne **Rachat** un mois après le dernier loyer. Le récapitulatif rappelle le taux déduit et le passage du premier au dernier loyer (intérêts décroissants, capital croissant). Pour un renting avec TVA, l’échéancier ajoute les colonnes **TVA** et **Loyer TVAC** (montants informatifs, hors amortissement).
- Progression mesurée sur le capital amorti (`montant à financer − valeur de rachat`).
- Quand tous les loyers sont réglés : badge **Rachat à lever** et bouton **Lever l’option d’achat** ; versement prérempli avec la valeur de rachat, affecté au capital sans intérêts ; l’emprunt passe à **Remboursé**. Le remboursement anticipé du capital amorti est possible.

### 5.8 Projets du ménage et des membres

L’écran **Projets**, accessible depuis le panneau de gauche **sous Emprunts** (un trait sépare les deux groupes), gère l’ensemble des **projets de vie** du foyer et des membres : mariage, fête d’anniversaire, club de sport ou course à pied, cours de danse ou autre activité artistique, voyage, célébration religieuse (toutes religions), achat d’un bien en Belgique ou à l’étranger, achat d’un véhicule, projet professionnel, projet privé…

#### 5.8.1 Un projet, deux périmètres

Chaque projet est **commun au foyer** (`member_id` vide, « Commun (foyer) ») ou **individuel** (rattaché à un membre). L’écran présente tous les projets dans une **vue générale** (statistiques, recherche, filtres par périmètre) et la **fiche détaillée** de chaque projet, y compris individuel (objectif, budget, étapes, adéquation aux revenus du membre). Les boutons de périmètre (`Tous les projets`, `Commun (foyer)`, nom du membre) filtrent la liste et rappellent le budget du périmètre choisi.

| Champ | Règle |
| --- | --- |
| `label` | Nom du projet, obligatoire (160 caractères) |
| `category` | Type d’activité : **liste déroulante** des suggestions (Vie / famille, Sport, Artistique, Voyage, Célébration religieuse, Achat immobilier (Belgique), Achat immobilier (étranger), Achat véhicule, Professionnel, Privé), complétée par les types déjà utilisés et par l’option **« Autre type (préciser)… »** qui ouvre un champ de saisie libre : le type écrit est conservé puis proposé à son tour |
| `member_id` | Périmètre : vide = commun au foyer, sinon membre du foyer |
| `objective` | Objectif poursuivi (600 caractères) |
| `budget` | Budget alloué ou attendu, en € (0 à 100 000 000) |
| `spent` | Montant réellement dépensé ou engagé, en € |
| `priority` | Priorité : Haute, Moyenne (valeur par défaut) ou Basse |
| `start_date`, `target_date` | Date de début (facultative) et **date cible** ; la date cible doit être postérieure à la date de début |
| `overshoot_pct` | **Seuil de dépassement accepté** en %, de 0 à 100 ; 10 % par défaut |
| `status` | Statut : À l’étude, En cours, Réalisé, Abandonné |
| `notes` | Note libre (1 000 caractères) |

#### 5.8.2 Étapes et phases

Les étapes (`project_steps`) sont ordonnées (`position`) et portent un libellé obligatoire, une date prévue facultative, un montant prévu, une case **réalisée** et une note. La carte du projet affiche l’avancement (étapes réalisées / total, pourcentage), le total chiffré des étapes par rapport au budget, et permet de **cocher**, **modifier**, **supprimer** une étape ou d’en **ajouter**. La suppression du projet supprime ses étapes ; un identifiant inconnu renvoie **404**.

#### 5.8.3 Budget, seuil de dépassement et reste à financer

- **Reste à financer** : `max(0, budget − dépensé)`.
- **Limite acceptée** : `limite = budget × (1 + seuil / 100)`.
- **Dépassement** : `dépensé > limite` → le projet est signalé (`overshoot`) avec le montant du dépassement `dépensé − limite` ; rien n’est bloqué, l’alerte est informative.
- **Jauge** : la barre de consommation est graduée jusqu’à la limite acceptée ; un **repère vertical** marque le budget prévu. Elle passe en orange dès que la dépense dépasse le budget, en rouge lorsque le seuil accepté est dépassé.
- **Budget couvert** : lorsque la dépense égale ou dépasse le budget, le reste à financer est nul et l’assistant indique « Budget couvert ».

#### 5.8.4 Épargne du périmètre et liquidité

L’assistant tient compte de l’**état des comptes du ménage** : l’épargne constituée est un **levier de réalisation** du projet.

- **Périmètre des comptes** : pour un projet **commun**, seuls les comptes **communs au foyer** (`member_id` vide) sont pris en compte ; pour un projet **individuel**, seuls les comptes **du membre**. Les comptes archivés sont ignorés.

| Type de compte | Liquidité | Délai retenu |
| --- | --- | --- |
| Compte courant | `available` (disponible immédiatement) | disponible immédiatement |
| Épargne | `available` | virement possible le jour même |
| Compte spécial | `available` | compte dédié au projet |
| Compte titre | `conditional` (à vendre avant de disposer des fonds) | vente des titres puis virement (quelques jours ouvrés) |
| Compte crypto | `conditional` | vente puis virement (quelques jours ouvrés) |
| Gestion discrétionnaire | `managed` (à demander à la banque) | demande à la banque, signatures puis délai |

- **Comptes gelés ou bloqués** (statut `Gelé` ou `Bloqué`) : classés `blocked`, **exclus** de l’épargne mobilisable et signalés.
- **Épargne mobilisable (`available`)** : elle réduit d’autant le besoin de financement — `besoin de trésorerie = reste à financer − épargne disponible` (jamais négatif).
- **Avis de liquidité** (`warnings`, sans blocage de l’enregistrement) :
  - épargne disponible suffisante → avis informatif « couvre le reste à financer » ;
  - gestion discrétionnaire présente alors qu’il reste un besoin → avis **de risque** rappelant qu’une gestion discrétionnaire **ne se libère pas dans l’heure** (demande écrite à la banque, signatures, délai) et que le système ne gère pas ce délai ;
  - comptes titres / crypto présents → avis **d’avertissement** (vente au cours du marché, quelques jours ouvrés, montant non garanti) ;
  - épargne totale mobilisable inférieure au reste à financer → avis informatif sur le complément à financer sur les revenus ;
  - comptes gelés ou bloqués → avertissement sur les montants non mobilisables ;
  - aucun compte de ce périmètre → avis informatif (l’épargne n’est pas prise en compte).
- **Aucun prélèvement n’est exécuté** sur les comptes : le système alerte sur la disponibilité et le délai, à charge pour le gestionnaire d’anticiper (le délai bancaire n’est pas planifié).

#### 5.8.5 Assistant d’adéquation et priorité

L’assistant (calculé par le serveur et prévisualisé en direct dans la fenêtre du projet) compare l’**effort mensuel** nécessaire au **revenu net mensuel** de référence :

- **Revenu de référence** : somme des revenus nets mensuels des membres (salaire net + primes lissées + chèques repas, § 5.4.4) pour un projet **commun** ; revenu net mensuel du seul membre pour un projet **individuel**.
- **Besoin de trésorerie** : reste à financer diminué de l’épargne **immédiatement disponible** du périmètre (§ 5.8.4), jamais négatif.
- **Durée** : nombre de mois civils restant avant la date cible (au moins 1 mois si la date cible est future ; 0 si elle est dépassée).
- **Effort mensuel** : `besoin de trésorerie ÷ mois restants` (la totalité du besoin si l’échéance est dépassée).
- **Part du revenu net** : `effort mensuel ÷ revenu net de référence`, exprimée en %.
- **Verdict** : **Réalisable sur l’épargne** (l’épargne disponible couvre le reste à financer, aucun effort mensuel), **Très confortable** (≤ 10 %), **Confortable** (≤ 25 %), **Tendu** (≤ 40 %), **Risqué** (> 40 %), **Échéance dépassée** (date cible passée), **Budget couvert** (plus rien à financer), **Échéance non définie** ou **Revenus non renseignés** (données manquantes).
- **Conseil** : le message indique l’effort mensuel, le nombre de mois, le pourcentage, le revenu net de référence et, s’il y a lieu, l’épargne mobilisable qui ramène le besoin, puis propose d’allonger la date cible ou de réduire le budget lorsque le projet est tendu ou risqué.

Exemples : budget de 12 000 € pour un mariage, 3 000 € déjà dépensés, échéance dans un an → 750 €/mois, soit 18,8 % d’un revenu net du foyer de 4 000 € → **Confortable** ; le même budget porté par un membre dont le revenu net est de 2 500 € → 30 % → **Tendu** ; 15 000 € sur un an pour ce même membre → 50 % → **Risqué**.

#### 5.8.6 Classement, statistiques et API

- **Classement** de la liste : projets **En cours** d’abord, puis **En pause**, **À l’étude**, **Réalisé**, **Arrêté** ; à statut égal, priorité (Haute → Basse), date cible la plus proche, libellé.
- **Statistiques** : nombre de projets (dont en cours / réalisés), budget total, dépensé et pourcentage du budget, reste à financer, projets en dépassement de seuil.
- **API** : `GET /api/projects`, `GET /api/projects/<id>`, `POST /api/projects`, `PUT /api/projects/<id>`, `DELETE /api/projects/<id>` ; `POST /api/projects/<id>/steps`, `PUT /api/project-steps/<id>`, `DELETE /api/project-steps/<id>` ; `POST /api/projects/<id>/status` (§ 5.8.8) et `POST /api/projects/<id>/automate` (§ 5.8.9). Chaque réponse renvoie le projet complet recalculé (étapes, budget, dépassement, épargne du périmètre et adéquation, avis de liquidité, journal de suivi, liens créés et automatisations proposées).
- **Validations (HTTP 400)** : nom vide, membre ou étape inconnus, priorité ou statut hors liste, seuil de dépassement hors 0–100 %, budget négatif, date cible antérieure à la date de début.
- **Aucune migration rétroactive** : les tables `household_projects`, `project_steps`, `project_events`, `project_links` et `trips` sont créées au démarrage ; les projets existants reçoivent des colonnes de suivi vides.

#### 5.8.7 Filtre de périmètre

La barre d’outils propose un sélecteur **Périmètre** qui filtre les projets sur tout le ménage, sur les projets **communs (foyer)** ou sur **un membre** précis (le nombre de projets de chaque option est indiqué). Le sélecteur reste visible même sans projet et se combine avec la recherche.

#### 5.8.8 Suivi d’un projet

Un projet se pilote après sa création par un **suivi** qui fait évoluer son statut et garde un journal :

| Action | Statut obtenu | Effet |
| --- | --- | --- |
| **Lancer** (`start`) | En cours | Renseigne la date de lancement (`started_at`) |
| **Geler** (`pause`) | En pause (gelé) | Mémorise la date de gel (`paused_at`) : reprise ultérieure possible |
| **Reprendre** (`resume`) | En cours | Repart du gel ; la date de lancement est conservée |
| **Réalisé** (`finish`) | Réalisé | Clôture le projet (`ended_at`) |
| **Arrêter** (`stop`) | Arrêté | Clôture le projet avec un **motif d’arrêt facultatif** (`stop_reason`, 300 caractères) |
| **Rouvrir** (`reopen`) | En cours | Rouvre un projet réalisé ou arrêté, efface le motif d’arrêt |

- **Statuts** : À l’étude, En cours, En pause, Réalisé, Arrêté. Les anciens libellés sont normalisés (Abandonné ou Annulé → Arrêté, Gelé → En pause, Terminé → Réalisé, Lancé → En cours).
- **Actions proposées** : chaque statut n’expose que les actions pertinentes (À l’étude → Lancer, Arrêter ; En cours → Geler, Réalisé, Arrêter ; En pause → Reprendre, Réalisé, Arrêter ; Réalisé ou Arrêté → Rouvrir). L’arrêt ouvre une fenêtre demandant le motif (facultatif).
- **Journal de suivi** (`project_events`) : chaque action enregistre `action`, `status`, `date` et `note` (le motif pour un arrêt). La carte du projet affiche les dates clés (lancé le, gelé le, clôturé le) et la chronologie des actions.
- **Motif d’arrêt** : rappelé sur la carte d’un projet arrêté. Il est facultatif ; les autres actions effacent un motif antérieur.
- **API** : `POST /api/projects/<id>/status` avec `{"action": "start|pause|resume|finish|stop|reopen", "reason": "…"}` ; réponse = projet complet recalculé (`events`, `actions`, dates comprise). Action inconnue → HTTP 400.
- **Aucune migration rétroactive** : les colonnes de suivi sont ajoutées vides aux projets existants.

#### 5.8.9 Automatisation selon le type de projet

Lorsqu’un projet est lancé ou en cours, le système propose de **créer préremplis** dans les autres écrans les éléments que le projet va générer. Le gestionnaire coche ce qu’il veut créer, les éléments sont rattachés au projet (`project_links`) puis complétés dans leur écran.

| Automatisation | Proposée lorsque le type ou le nom contient… | Élément créé prérempli |
| --- | --- | --- |
| `property` — **Bien au patrimoine** | immobil, maison, appartement, terrain | Bien dans **Patrimoine** : nom du projet, type déduit (Maison, Appartement, Terrain, Immeuble, Villa, Garage), origine Achat, valeur d’achat et valeur actuelle = montant dépensé ou budget, année d’achat en cours, propriétaire choisi (membre du projet ou membre sélectionné dans la boîte d’automatisation) |
| `loan` — **Emprunt du véhicule** | véhicule, voiture, moto | Emprunt dans **Emprunts** : libellé du projet, type Voiture ou Véhicule / Moto, prêt classique, capital = dépensé ou budget, durée = mois restants (60 mois par défaut), mensualité calculée à taux 0 %, prêteur « À renseigner » |
| `trip` — **Voyage** | voyage, vacances, city trip | Voyage dans **Voyages** (si l’option est activée) : nom, dates de début et cible, budget, dépensé, membre, statut déduit du statut du projet (Projet, En cours, Terminé, Annulé), rattaché au projet |
| `savings` — **Compte d’épargne dédié** | toujours | Compte `Compte spécial` dans **Mon ménage** : « Projet : &lt;nom&gt; », objectif d’épargne = budget, propriétaire = membre du projet ou foyer |

- **Proposition** : l’API renvoie pour chaque projet `automations` (liste `{key, label, hint, done}`) ; les automatisations déjà réalisées sont marquées `done` et ne sont plus proposées.
- **Boîte d’automatisation** : bouton **⚙ Automatiser** sur la carte ; cases à cocher, choix du propriétaire pour un bien, message de confirmation.
- **API** : `POST /api/projects/<id>/automate` avec `{"action": "property|loan|trip|savings"}` (+ `owner_id` pour un bien). Réponse : `{"project": …, "created": {kind, id, label, kind_label, view, message}}`. Un élément déjà créé depuis ce projet est refusé (HTTP 400) ; une automatisation non proposée est refusée (HTTP 400).
- **Liens** : la carte du projet liste les éléments liés (« Éléments liés au projet » : bien, emprunt, voyage, compte créés depuis le projet, ou voyage dont ce projet assure le suivi) ; un clic ouvre l’écran correspondant.
- **Aucun prélèvement ni écriture comptable n’est exécuté** : l’automatisation crée la fiche préremplie, rien de plus.

### 5.9 Voyages du ménage et des membres

L’écran **Voyages** (menu latéral, sous Projets) est une **option facultative**, désactivée par défaut et activable dans Paramètres › Options des sections. Il conserve l’historique des voyages du ménage et des membres : vacances, week-ends, city trips, voyages familiaux ou d’affaires, aventures, pèlerinages.

| Champ | Règle |
| --- | --- |
| `label` | Nom du voyage, obligatoire (160 caractères) |
| `destination`, `country` | Destinations (texte libre) |
| `trip_type` | Vacances, Week-end, City trip, Voyage familial, Voyage d’affaires, Aventure, Pèlerinage, Autre |
| `member_id` | Périmètre : vide = commun au foyer, sinon membre du foyer |
| `start_date`, `end_date` | Dates de départ et de retour ; la date de retour doit être postérieure ou égale au départ |
| `budget`, `spent` | Budget prévu et montant dépensé (0 à 100 000 000 €) |
| `travelers` | Nombre de voyageurs (1 à 50, 1 par défaut) |
| `transport` | Voiture, Avion, Train, Bateau, Bus, Vélo, Autre |
| `status` | Projet, En cours, Terminé, Annulé |
| `rating` | Note de 0 à 5 étoiles (facultative) |
| `notes` | Note libre (1 000 caractères) |
| `project_id` | Toujours renseigné après la création : le voyage est lié à son projet (créé automatiquement, ou déjà existant si le voyage a été créé depuis un projet de type Voyage) |

- **Calculs** : durée en jours (`end − start + 1`), nuits (`jours − 1`), reste à dépenser, pourcentage du budget consommé et **dépassement** si le dépensé dépasse le budget. La jauge est verte ou corail en dépassement.
- **Un voyage est d’office un projet** : à la création d’un voyage, le système crée le **projet lié** (`household_projects`, catégorie « Voyage », objectif « Voyage à … », même budget, dépensé, dates, périmètre et note) et le rattache au voyage (`project_id` + lien `trip_source`). L’aspect budgétaire et la **couverture du budget** du voyage se consultent dans **Projets** (jauge, seuil de dépassement, étapes, assistant d’adéquation) ; la carte du voyage renvoie vers le projet (« Budget & couverture dans Projets ») et un clic ouvre Projets filtré sur le projet.
- **Vue** : KPI (nombre de voyages et terminés, jours de voyage et destinations, budget total, dépensé et part du budget), recherche (nom, destination, pays, type, transport, notes, statut, projet), **filtre de périmètre** (tout le ménage, commun, membre) et cartes (destination, pays, dates, durée, périmètre, type, transport, voyageurs, note en étoiles, jauge de budget, projet d’origine, analyse de financement).
- **Analyse de financement** : l’assistant vérifie si les **fonds des comptes du périmètre** (comptes communs pour un voyage du foyer, comptes du membre pour un voyage individuel) permettent le voyage. Il reprend la logique de l’assistant d’adéquation des projets (§ 5.8.4 et § 5.8.5) : épargne mobilisable (`available`), comptes à délai (titres/crypto, gestion discrétionnaire) et comptes gelés signalés par des avis ; reste à financer post-épargne comparé au revenu net et au nombre de mois restants avant la date de retour (ou de départ). L’aperçu est affiché dans la fenêtre du voyage (« Analyser le financement ») et sur la carte (badge de verdict, épargne du périmètre, avis de liquidité).
- **Synchronisation avec le projet** : modifier le voyage (nom, périmètre, budget, dépensé, dates, statut) met à jour le projet lié et, réciproquement, modifier le projet (ou son statut : lancer, geler, réaliser, arrêter, rouvrir) met à jour le voyage. Correspondance des statuts : voyage **Projet** ↔ projet **À l’étude** ; **En cours** ↔ **En cours** ; **Terminé** ↔ **Réalisé** ; **Annulé** ↔ **Arrêté** (et réciproquement, « En pause » revenant à « En cours » côté voyage). Les changements de statut venus du voyage sont journalisés dans le suivi du projet (`project_events`).
- **Souvenirs** : un voyage **Terminé** ou **Annulé** est un **souvenir** (`is_memory`) : il reste affiché à titre informatif (note en étoiles, notes, budget dépensé) mais l’analyse de financement n’est plus montrée ; la carte porte le badge « Souvenir » et un style discret (bordure pointillée).
- **Suppression** : supprimer un voyage supprime le **projet qu’il a créé** (lien `trip_source`) ; un projet préexistant (voyage créé par l’automatisation d’un projet, lien `trip`) est conservé. Supprimer un projet supprime le voyage qui lui est lié.
- **API** : `GET /api/trips` (du plus récent au plus ancien), `POST /api/trips`, `PUT /api/trips/<id>`, `DELETE /api/trips/<id>`. Réponse : voyage complet avec `project_id`, `project_label`, `is_memory`, `savings` et `adequacy`. Validations (HTTP 400) : nom vide, dates inversées, statut, type ou transport hors liste, montants négatifs, voyageurs hors 1–50.
- **Lien avec les projets** : un projet de type Voyage peut créer le voyage automatiquement (§ 5.8.9) ; le voyage reprend alors le statut du projet et reste synchronisé avec lui.

### 5.10 Import Excel

- Bouton **Importer Excel** : sélection d’un fichier `.xlsx`, analyse des feuilles annuelles, aperçu (lignes retenues, montants mensuels sous les colonnes reconnues par nom de mois, postes « À classer » si pas de catégorie) puis confirmation.
- Feuilles sans détail de catégorie conservées « À classer » ; totaux, soldes et avoirs ne sont pas importés comme opérations.
- Le fichier source n’est jamais modifié.
- Les opérations importées sont datées du **1er jour du mois** ; elles sont rattachées au compte proposé par défaut.
- L’import est idempotent : une même ligne n’est pas dupliquée lors d’une nouvelle confirmation.

### 5.11 Paramètres

#### 5.11.1 Thème et palettes

- **Thème** : Clair ou Sombre, appliqué immédiatement et mémorisé (`theme`).
- **Palettes** : Émeraude (défaut), Rose, Lavande, Ambre, Océan ou **personnalisée** (trois couleurs `#RRGGBB` : accent, teinte douce, foncée). La palette personnalisée mémorise son propre trio (`palette_custom`, `palette_custom_saved`) ; « Couleurs par défaut » rétablit Émeraude. `static/js/palette.js` recalcule les nuances claires et sombres à partir des trois couleurs.

#### 5.11.2 Configuration e-mail (SMTP)

- Fournisseur préréglé (Gmail, Outlook, Office 365, Yahoo, Orange, Proximus, Telenet, Hotmail, iCloud, GMX, La Poste, Free, SFR, Bouygues, Personnalisé, Standard) ou saisie libre : serveur, port (587 par défaut), nom d’expéditeur, adresse e-mail/username, mot de passe.
- **Chiffrement déduit du port** : 465 = SSL direct, 587 = STARTTLS, autre = connexion en clair.
- Le mot de passe n’est jamais renvoyé par l’API ; un champ vide le conserve.
- **Tester l’envoi** : envoi d’un e-mail de test, message d’erreur et conseil en cas d’échec.

#### 5.11.3 Lettres et documents location

Quatre modèles : Courrier de relance, Mise en demeure, Congé — Vente du bien, Congé — Travaux. Objet et texte modifiables, variables entre accolades remplacées à la génération (Annexe A), « Rétablir le modèle par défaut », enregistrement en base.

#### 5.11.4 Connexion à l’application

- Connexion Google : Client ID, Client secret, adresses autorisées ; URI de redirection affichée ; activation/désactivation en vidant le Client ID.
- Mot de passe de secours : définition ou changement (12 caractères minimum, confirmation), déconnexion des autres appareils.

#### 5.11.5 Dates pivots (début du mois budgétaire)

Le panneau **DATES PIVOTS › Début du mois budgétaire** permet de choisir le **jour pivot** (de 1 à 31) qui marque le début du mois budgétaire. Il correspond en général à la date de la source de revenu principale (salaire, chômage, indemnité).

- **Jour pivot = 1 (défaut)** : le mois budgétaire suit le mois calendaire (chaque opération reste dans son mois de date).
- **Jour pivot = 25** : le mois budgétaire **janvier** couvre du 25 janvier au 24 février. Une opération datée du 25 au 31 janvier, ou du 1er au 24 février, lui est rattachée ; le 25 février appartient déjà à février.
- Autre formulation : une date dont le **jour est inférieur au jour pivot** est rattachée au **mois précédent** ; à partir du jour pivot, elle appartient au mois en cours.
- **Mois plus court que le jour pivot** (ex. jour 31 dans un mois de 30 jours, ou dans février) : le mois commence le dernier jour de ce mois.
- **Mois en cours** : le mois de référence de l’application suit le jour pivot. Du 1er au jour précédent le pivot, le mois en cours reste le mois calendaire ; à partir du jour pivot, c’est le mois suivant, avec passage à l’année suivante en décembre. Exemples avec un pivot au 25 : le 24 décembre 2026, le mois en cours est décembre 2026 ; le 25 décembre 2026, c’est janvier 2027. Cette notion pilote le mois sélectionné par défaut, le « mois courant » du bilan, la borne des mois futurs, la génération/auto-génération des récurrences, la préparation du mois suivant et la synchronisation du solde d’un compte des opérations. Avec le pivot par défaut (1), le mois en cours reste le mois calendaire.
- **Aucune migration rétroactive** : enregistrer un nouveau jour pivot **ne modifie aucune opération existante**. Chacune conserve le mois d’imputation qui lui a été attribué lors de son enregistrement. Le nouveau jour pivot s’applique aux opérations créées ensuite (saisie, modification explicite, transfert, import Excel, génération des récurrences). La notion de mois en cours ne modifie pas davantage la base : elle change seulement le mois de référence utilisé par l’application.
- L’option « À imputer au mois suivant » est conservée et s’applique par-dessus le calcul en cours.
- L’enregistrement est refusé si le jour n’est pas un entier entre 1 et 31. Le réglage est mémorisé dans les paramètres (`pivot_day`) et exposé par l’API (`GET /api/settings` → `pivot_day`, `PUT /api/settings` avec `{"pivot_day": 25}`).

#### 5.11.6 Natures d’opération

Le panneau **OPÉRATIONS › Natures d’opération** liste, pour les **recettes** et pour les **dépenses**, toutes les natures disponibles : natures **par défaut**, natures **déjà utilisées** par une opération ou une récurrence, et natures **ajoutées** par le gestionnaire (badge « Ajoutée », bouton × pour les retirer). Les nouvelles natures sont aussitôt proposées dans les formulaires d’opération (« Répartition par nature ») et de récurrence.

- **Ajout** : choisir le type d’opération (Dépense ou Recette), saisir le nom (40 caractères maximum) puis « Ajouter la nature ».
- **Doublons refusés** : un nom identique à une nature existante du même type est refusé (HTTP 400, jamais forcé). La comparaison ignore les accents, la casse, la ponctuation et un pluriel simple final : « salaire », « SALAIRE » et « Salaires » sont des doublons de « Salaire » ; « Courses » et « course » aussi.
- **Synonymes et doutes** : si le nom appartient au même groupe de synonymes qu’une nature existante (ex. **Salaire** ↔ **Revenu**, **Courses** ↔ **Alimentation**, **Loyer** ↔ **Location**, **Santé** ↔ **Mutualité**), ou s’il en est **très proche** (terme contenu dans l’autre, ou orthographe voisine : « Transpor » ↔ « Transport »), le serveur répond **409** avec un avertissement et la nature existante en cause. L’interface demande confirmation ; **l’utilisateur peut forcer l’ajout** (`force: true`) ou y renoncer. Une fois forcée, la nature est enregistrée normalement.
- **Retrait** : seules les natures ajoutées par le gestionnaire peuvent être retirées (bouton ×) ; les natures par défaut ou utilisées restent disponibles. Les opérations déjà enregistrées conservent leur nature.
- **API** : `POST /api/settings/categories` avec `{"kind": "income|expense", "name": "…", "force": false}` ; `DELETE /api/settings/categories?kind=…&name=…`. `GET /api/settings` et `GET /api/bootstrap` renvoient les natures fusionnées (`operation_categories`, `categories`).

#### 5.11.7 Options des sections latérales

Le panneau **Visuel › Options des sections** (Paramètres par thèmes, § 5.29) permet d’activer ou de masquer la section facultative **Emprunts** du menu latéral. Les options **Projets**, **Voyages**, **Loisirs & activités**, **Protection** et **Santé** se pilotent dans le thème **Plugins** (§ 5.28).
- Une section désactivée **disparaît du menu** ; ses données sont conservées et réapparaissent dès que l’option est réactivée. Si la vue en cours est masquée, l’application revient à la Vue d’ensemble. Lorsque toutes les sections d’une famille du menu sont masquées, le **titre de la famille** disparaît également.
- **API** : `GET /api/settings` renvoie `sidebar_options` (objet booléen par section) et `sidebar_options_meta` (libellé, description, valeur par défaut). `PUT /api/settings` accepte `{"sidebar_options": {"voyages": true}}` : fusion avec les valeurs courantes ; clé inconnue ou valeur non booléenne → HTTP 400.

#### 5.11.8 Sauvegarde et restauration de la base

Le panneau **SAUVEGARDE & RESTAURATION › Sauvegarde de la base de données**, en bas des Paramètres, gère la copie et la remise en état de la base SQLite — le seul fichier de données de l’application.

- **Une sauvegarde = une copie complète et cohérente** de la base, fabriquée par l’API de sauvegarde « en ligne » de SQLite (`Connection.backup`) : elle est donc lisible même pendant que l’application travaille, sans arrêt de service.
- **Copie sur le poste de travail** (bouton *Télécharger la base sur ce poste*) : `GET /api/backup/download` fabrique une copie en mémoire et la renvoie en pièce jointe (`gestimenage-AAAAMMJJ-HHMMSS.sqlite3`). Le navigateur l’enregistre dans son dossier de téléchargement. C’est la copie de secours **hors serveur**.
- **Copies sur le serveur** (bouton *Créer une copie sur le serveur*) : `POST /api/backup` dépose une copie dans le dossier de sauvegarde — `instance/backups/` par défaut, ou `GESTIMENAGE_BACKUP_DIR` si la variable est définie. Chaque copie est **relue et contrôlée** juste après sa création (intégrité SQLite + présence des tables de l’application) : une copie illisible n’est jamais annoncée comme réussie. Nommage : `gestimenage-{auto|manual|avant-restauration}-AAAAMMJJ-HHMMSS.sqlite3`.
- **Sauvegarde automatique** : case **Activer la sauvegarde automatique**, **fréquence** au choix (Chaque jour, Chaque semaine, Chaque mois) et nombre de **copies conservées** (1 à 30, 7 par défaut). Le contrôle est fait **au fil des requêtes** (`_backup_auto_tick`, au plus une fois toutes les 5 minutes) : dès que la fréquence est écoulée depuis la dernière sauvegarde, une copie `auto` est créée ; aucune tâche planifiée externe n’est nécessaire. En mode démo, l’automatisation ne s’exécute jamais.
- **Rétention** : seules les N copies les plus récentes sont conservées (le réglage s’applique aussitôt) ; la dernière copie **« avant restauration »** est toujours protégée d’une suppression automatique.
- **Liste des copies** : nom, type (Automatique / Manuelle / Avant restauration), date et taille ; actions **Télécharger** (`GET /api/backup/<nom>/download`), **Restaurer**, **Supprimer** (`DELETE /api/backup/<nom>`). Le nom est validé par un motif strict et le chemin résolu doit rester dans le dossier de sauvegarde : aucune traversée de dossier n’est possible.
- **Restauration** (bouton *Restaurer depuis ce fichier* pour un fichier du poste, ou *Restaurer* sur une copie du serveur) : `POST /api/backup/restore` (multipart `file`, ou JSON `{"name": "…"}`). Déroulement : **contrôle** du fichier (lisibilité SQLite, `PRAGMA integrity_check`, présence des tables `members`, `transactions`, `app_settings`), **copie de sécurité `avant-restauration`** de la base en service, puis remplacement **atomique** de la base (`os.replace`, fichiers `-wal`/`-shm`/`-journal` retirés) et application des **migrations** (`init_db`) pour accepter une copie issue d’une version antérieure. Un fichier vide, illisible, endommagé ou étranger à GestiMénage est refusé (HTTP 400) **sans jamais toucher** à la base en service. L’interface demande confirmation avant d’agir, puis recharge l’application.
- **État affiché** : dernière sauvegarde (date, type, taille), dernier échec éventuel avec son message, dernière restauration, taille de la base, nombre et poids des copies, dossier utilisé.
- **API** : `GET /api/backup` (état complet : `enabled`, `dir`, `settings`, `frequencies`, `state`, `backups`, `count`, `auto_due`), `POST /api/backup`, `GET /api/backup/download`, `GET /api/backup/<nom>/download`, `DELETE /api/backup/<nom>`, `POST /api/backup/restore`. `GET`/`PUT /api/settings` portent le réglage `backup` : `{"auto": true, "frequency": "daily|weekly|monthly", "keep": 7}` (valeur non booléenne, fréquence inconnue ou nombre hors bornes → HTTP 400).

### 5.12 Mode démo public (lecture seule)

Le mode démo sert à montrer l’application à un prospect sans lui donner accès à de vraies données ni à la moindre écriture.

- **Activation** : variable d’environnement `GESTIMENAGE_DEMO=1`. L’instance utilise sa **propre base** (`GESTIMENAGE_DEMO_DB`, par défaut `instance/demo/gestimenage-demo.sqlite3`), sa propre clé de session (`instance/demo/secret_key`) et **ignore `GESTIMENAGE_DB`** : la base réelle est hors de portée. La démo refuse de démarrer si le chemin calculé correspond à la base de production.
- **Jeu de données fictif** (`demo_data.py`, `seed_demo`) : un foyer complet et cohérent, régénéré au démarrage. 4 membres (Camille et Thomas Renard, parents ; Léa 16 ans et Hugo 12 ans, enfants), leurs situations sociales, parcours scolaires et professionnels, langues (CECRL) et CV ; 13 comptes (courants, épargne, épargne gelée, projet, portefeuille de titres, gestion discrétionnaire) ; 3 biens immobiliers avec baux, locataires et 12 mois de loyers (dont un paiement partiel) ; 4 emprunts (crédit maison, crédit voiture, renting Tesla avec premier loyer et TVA, crédit travaux) avec leur échéancier réel ; 24 mois d’opérations ventilées, soldes mensuels chaînés, 12 récurrences ; **10 projets** (rénovation cuisine en cours avec gel/reprise, voiture électrique, anniversaire, club de football, noces de mariage réalisé avec dépassement, 5 projets Voyage) et **5 voyages** (Japon à l’étude, Ski en cours, Bretagne et Rome terminés avec souvenirs, Disneyland annulé) ; quelques opérations **à valider** sur le mois budgétaire en cours.
- **Reconstruction automatique** : le jeu est daté (`demo_seed`, `demo_seed_date`) et reconstruit dès que la version du modèle change **ou** que le jour change, pour que la démo reste « d’actualité » (mois en cours, échéances). Conséquence : **chaque nouveauté livrée arrive dans la démo** après reconstruction.
- **Entrée** : `/login` affiche l’écran **Démo GestiMénage** (aucun formulaire de mot de passe ni de configuration) et un bouton **« Découvrir la démo — entrer en consultation »** qui ouvre la **session de démonstration** du login **Ghest** (`POST /auth/demo`, `method = "demo"`, e-mail de session `Ghest`, sans mot de passe). `GET /api/bootstrap` renvoie `auth.demo = true` et `auth.read_only = true`.
- **Accès gestionnaire (mode normal)** : la connexion par mot de passe ou Google **n’existe pas** sur l’instance de démo (sa base fictive ne contient ni mot de passe ni configuration Google). Elle reste sur l’**instance de production**, séparée. L’écran de démo le rappelle et, si `GESTIMENAGE_PROD_URL` est renseignée, affiche un lien **« instance de production »** vers elle ; sinon il indique simplement que l’accès gestionnaire se fait sur l’instance de production. Le titre de l’onglet annonce « Démo (lecture seule) ».
- **Lien depuis l’instance réelle** : si `GESTIMENAGE_DEMO_URL` est renseignée (ex. `https://gestimenage.ljinformatic.be/login`), l’écran de connexion de production affiche, sous les formulaires, l’encart **« Découvrir GestiMénage — voir la démonstration → »** (`.login-demo-link`). Un client reçu sur l’adresse réelle découvre donc la démo sans qu’on lui ouvre la production. Ce lien n’est jamais rendu sur l’instance de démo elle-même.
- **Trois verrous de lecture seule** :
  1. **Garde HTTP** (`_auth_guard`) : en mode démo, toute méthode autre que `GET`/`HEAD`/`OPTIONS` est refusée **avant** d’atteindre la route — `/api/…` répond **403** avec `{error, demo_readonly: true}`, une page renvoie vers `/login?error=demo_readonly`. Seules la connexion invitée (`/auth/demo`) et la déconnexion (`/auth/logout`) traversent cette garde.
  2. **SQLite en lecture seule** : après le remplissage initial, `connect_db()` ouvre la base avec l’URI `file:…?mode=ro` ; toute tentative d’écriture lève `OperationalError: attempt to write a readonly database`.
  3. **Session** : `_auth_session_valid` n’accepte que `method = "demo"` ; une session « mot de passe » ou « Google » (y compris forgée) n’ouvre aucun accès.
- **Interface** : bandeau permanent « MODE DÉMO — base fictive en lecture seule » en tête de l’espace de travail, mention **Ghest (démo) · Consultation seule** dans la barre latérale, boutons de création de la coquille désactivés. `api()` court-circuite tout appel non-`GET` et affiche « Mode démo — lecture seule : aucune modification n’est possible. ». Les **options des sections** et le **thème** peuvent être essayés localement pour la visite, sans être enregistrés (`saveSidebarOptions`, `chooseTheme`). La génération automatique des récurrences est désactivée.
- **Consultation** : tous les écrans restent accessibles et alimentés — Vue d’ensemble, Opérations, Récurrences, Mon ménage, Patrimoine, Locations & rentes, Emprunts, Projets, Voyages, Paramètres — avec les options des sections **toutes activées**.
- **Sauvegarde** : l’état est consultable (`GET /api/backup` → `enabled: false`, `demo: true`, aucune copie), mais la création, le téléchargement et la restauration sont refusés (403 `demo_readonly`) ; l’automatisation ne s’exécute jamais et aucune alerte de sauvegarde n’est émise.
- **Déploiement** : service `gestimenage-demo` de `docker-compose.yml` (port 5056 → 5055, `GESTIMENAGE_DEMO=1`, volume nommé `gestimenage-demo-data` monté sur `/app/instance-demo`), exposé sur le portail public derrière le proxy inversé HTTPS ; l’instance de production reste séparée.

### 5.13 Système d’aide en ligne

Ce document est conçu pour alimenter l’aide en ligne :

- **Glossaire** (§ 2) : définition courte de chaque terme, à afficher dans une infobulle ou un panneau « ? » à côté du champ ou du libellé correspondant.
- **Fiches fonctionnelles** (§ 5) : une sous-section par écran ou par objet, reprenant les règles et exemples utiles.
- **Ancres stables** : chaque titre de section porte un intitulé explicite ; un lien `docs/ANALYSE-FONCTIONNELLE.md#glossaire` ou une recherche textuelle dans le PDF permet un accès direct.
- **Mise à jour** : quand un libellé, un champ ou une règle change dans le code, mettre à jour la fiche correspondante et régénérer le PDF ; le test de synchronisation rappelle cette obligation.

### 5.14 Santé — suivi médical des membres

Option **Santé** (menu latéral, famille *Protection & santé*, pilotée par le plugin Santé — § 5.28 ; active au premier passage si l’ancienne section l’était). Il ne traite que les **membres humains** du foyer : les animaux sont exclus.

#### 5.14.1 Annuaire des praticiens de la famille

- Panneau **Praticiens de la famille** : cartes avec icône, nom, spécialité, lieu / cabinet, adresse, téléphone (lien `tel:`), e-mail (lien `mailto:`), nombre d’entrées du suivi et notes.
- **Spécialités proposées** : Médecin traitant, Médecin généraliste, Spécialiste, Pédiatre, Gynécologue, Kinésithérapeute, Dentiste, Ophtalmologue, Dermatologue, ORL, Psychologue, Diététicien, Infirmier, Ostéopathe, Autre.
- Champs : nom du praticien ou du cabinet (obligatoire), spécialité, lieu / cabinet, téléphone, e-mail, adresse, notes. Un e-mail invalide est refusé.
- **Retrait** (bouton ×) : le praticien quitte l’annuaire, mais **les entrées du suivi qui le mentionnaient sont conservées** (le lien est vidé par `ON DELETE SET NULL`).
- **API** : `GET /api/health/practitioners`, `POST /api/health/practitioners`, `PUT /api/health/practitioners/<id>`, `DELETE /api/health/practitioners/<id>`.

#### 5.14.2 Ligne du temps médicale par membre

- Panneau **Ligne du temps médicale** : filtre **Membre** (tous ou un membre, avec le nombre d’entrées), filtre **Type**, **recherche** (intitulé, type, diagnostic, traitement, notes, praticien, membre, statut) et compteur « n entrées affichées sur m ».
- Chaque entrée est une carte : badge de **type**, intitulé, **statut** (En cours en corail, Terminé en gris), membre (portrait + nom), **période** (`depuis le …`, `… → …`), **praticien** (nom · spécialité), puis blocs **Diagnostic**, **Traitement** et **Notes** ; boutons ✎ modifier et × supprimer.
- **Tri** : les suivis **en cours d’abord**, puis de la date de début la plus récente à la plus ancienne.
- **Types d’entrée** : Pathologie, Maladie, Traitement, Hospitalisation, Chirurgie, Vaccination, Allergie, Suivi, Autre.
- **Fenêtre d’ajout / modification** : membre concerné (obligatoire), type, intitulé (obligatoire), date de début / de diagnostic, date de fin / de guérison, statut (En cours / Terminé), praticien (facultatif), diagnostic / description, traitement suivi, notes.
- **Validations** : date de fin sans date de début refusée, date de fin antérieure à la date de début refusée, membre et praticien devant exister, type et statut dans les listes.
- **API** : `GET /api/health/records` (filtre `?member_id=`), `POST /api/health/records`, `PUT /api/health/records/<id>`, `DELETE /api/health/records/<id>`. Chaque entrée est renvoyée avec `member_name`, `practitioner_name`, `practitioner_specialty` et `is_active`.

#### 5.14.3 Fiche médicale du membre

- Dès qu’un membre est sélectionné dans le filtre **Membre**, une **fiche médicale** s’affiche au-dessus de la ligne du temps : portrait, nom, nombre d’entrées, nombre de suivis en cours, âge, et quatre blocs — **Pathologies & antécédents** (Pathologie, Maladie, Chirurgie, Hospitalisation, avec période), **Traitements suivis** (traitement de chaque entrée), **Allergies**, **Praticiens impliqués**.
- La fiche se met à jour automatiquement après toute création, modification ou suppression d’entrée.
- Accès direct depuis **Mon ménage** : le bouton **Santé** de la ligne d’un membre ouvre l’écran Santé filtré sur ce membre.

#### 5.14.4 Indicateurs de l’écran

Quatre compteurs : **praticiens référencés**, **entrées médicales** (et nombre de membres suivis), **suivis en cours**, **membres suivis** (sur le nombre de membres actifs du foyer).

### 5.15 Assurances — contrats, primes et vue « hélicoptère »

Option **Protection** (menu latéral, famille *Protection & santé*, pilotée par le plugin Protection — § 5.28 ; active au premier passage si l’ancienne section Assurances l’était). Objectif : savoir **ce que l’on paie** et **sur quoi l’on est vraiment assuré**, pour le ménage comme pour un membre, sans saisir le contenu des contrats, et faire le **lien avec les dépenses mensuelles**.

#### 5.15.1 Interlocuteurs : compagnies, courtiers et agences

- Panneau **Compagnies, courtiers & agences** (`insurance_companies`) : cartes avec icône, nom, **type** (Assureur, Courtier, Agence, Banque / bancassurance, Comparateur, Autre), personne de contact, adresse, téléphone (lien `tel:`), e-mail (lien `mailto:`), site web, nombre de polices liées et notes.
- Le retrait d’une société conserve les polices qui la référencent (`ON DELETE SET NULL`).
- **API** : `GET /api/insurance/companies`, `POST`, `PUT /api/insurance/companies/<id>`, `DELETE`.

#### 5.15.2 Polices d’assurance

- **Types de police** : Assurance vie, Assurance décès, Incendie, Habitation / Maison, Perte de salaire, Garantie de revenu, Assurance groupe, Assurance complémentaire (hospitalisation), Voiture / Véhicule, Assistance mobilité, Assistance juridique, Protection juridique, Assurance voyage, Assurance animaux, Assurance scolaire, Épargne-pension, Autre.
- **Champs** : intitulé (obligatoire), type, numéro de police / contrat, **rattachement** (Ménage ou un membre), souscripteur / assuré, assureur, courtier / agence, **prime**, **fréquence** (Mensuel, Trimestriel, Semestriel, Annuel, Unique), jour de paiement (1–31), **statut** (Active, Suspendue, Résiliée, Échue), début / souscription, fin / échéance, **nature d’opération liée** (liste des natures de dépense), **sur quoi je suis assuré** (garanties principales, texte libre) et notes.
- **Calculs** : l’**équivalent mensuel** divise la prime par la durée de la période (`Mensuel` = 1, `Trimestriel` = 3, `Semestriel` = 6, `Annuel` = 12 ; `Unique` = 0), l’**équivalent annuel** vaut douze fois l’équivalent mensuel. Seules les polices **actives** entrent dans les totaux.
- **Validations** : type, fréquence, statut dans les listes ; jour de paiement entre 1 et 31 ; prime positive ou nulle ; date de fin postérieure ou égale au début ; membre, assureur et courtier devant exister.
- **Vue** : KPI (polices et actives, primes / mois, coût annuel, sociétés), **recherche** (intitulé, numéro, couverture, assureur, courtier, souscripteur, membre, notes, type), **filtre de périmètre** (tout, ménage, membre) et **filtre de type** ; cartes avec badges de statut et de périmètre, prime et équivalents, coordonnées, couverture, notes et historique.
- **API** : `GET /api/insurance/policies`, `POST`, `PUT /api/insurance/policies/<id>`, `DELETE`.

#### 5.15.3 Historique d’un contrat

- Chaque police tient un **historique** (`insurance_policy_history`, affiché dans la carte) : date, **évènement** (Souscription, Avenant, Renouvellement, Revalorisation, Changement de bénéficiaire, Résiliation, Sinistre, Autre), prime à cette date et note. Le plus récent d’abord ; ajout, modification et suppression (✎ / ×).
- **API** : `POST /api/insurance/policies/<id>/history`, `PUT /api/insurance/policy-history/<id>`, `DELETE /api/insurance/policy-history/<id>`.

#### 5.15.4 Lien avec les dépenses mensuelles

- Panneau **Primes théoriques & dépenses réellement enregistrées** : compare l’équivalent mensuel et annuel des polices actives aux dépenses de l’année ventilées dans les natures d’opérations (la nature **Assurances** est mise en évidence), puis répartit les primes **par type de police** et **par membre** (les polices du ménage apparaissent sous « Ménage »).
- **API** : `GET /api/insurance/overview?year=AAAA` renvoie `policies`, `active`, `monthly_total`, `annual_total`, `by_type`, `by_member`, `expense_categories` (dépenses validées de l’année par nature) et `companies`.

### 5.16 Loisirs & activités — module intégré, dossier par activité

Option **Loisirs & activités** (menu latéral, famille *Projets & loisirs*) **pilotée par le plugin Loisirs**, désactivé par défaut, activable par foyer dans **Paramètres › Plugins**, intégrée au shell sans page séparée. Elle refond l’ancien écran : les abonnements, cartes et cours déjà en base (`leisure_activities`, `leisure_history`) sont repris de façon idempotente et visibles à l’activation, coût historique annualisé affiché comme dépensé indicatif tant qu’aucune opération n’est rattachée. Désactivée, l’option disparaît sans perte.

Chaque activité est un **dossier** : type (Sport, Culture, Musique, Cours, Club, Sortie, Autre), membre concerné ou famille entière, **statut modifiable** (Idée, Inscrit, En cours, En pause, Terminé, Annulé) depuis carte et fiche, rythme ponctuel ou récurrent, jour, horaire, lieu, saison ou période, club ou organisateur, contact, numéro de membre, commentaires ; budget par saison ou par an ; **dépenses réelles rattachées de façon facultative**, sans double comptage avec Voyages ; **financement ouvert** typé (compte courant, épargne, compte commun, participation, remboursement mutuelle ou employeur, activité offerte, autre) avec écart financement moins dépenses ; **équilibre forcé** indicatif ; souvenirs en liens ; gestion complète modifier, supprimer, **archiver et désarchiver** (distinct du statut, hors totaux) ; filtres par période, membre et type, totaux et coût récurrent mensuel ; tuile **Activités en cours** sur la Vue d’ensemble. Hors périmètre : calendrier des séances, présences, rappels, répartition entre participants. Les fiches historiques ci-dessous restent la base de données de l’option.

#### 5.16.1 Activité

- **Catégories** : Sport, Arts, Cinéma, Danse, Activité extra-scolaire, Abonnement, Autre. **Formules** : Abonnement, Carte de fidélité, Cours, Stage, Entrée libre, Autre.
- **Champs** : intitulé (obligatoire), catégorie, formule, **rattachement** (Ménage ou membre), organisme / club, **lieu**, adresse, téléphone, site web, **coût**, **fréquence** (Mensuel, Trimestriel, Semestriel, Annuel, Par séance, Unique), **budget consacré** sur l’année, **nature d’opération liée**, **statut** (Actif, En pause, Terminé, Résilié), début, fin et notes.
- **Calculs** : coût **mensuel équivalent** (coût ÷ période ; « Par séance » et « Unique » ne sont pas lissés), coût **annuel équivalent**, budget consacré. Seules les activités **actives** entrent dans les totaux.
- **Validations** : catégorie, formule, fréquence et statut dans les listes ; coûts positifs ou nuls ; date de fin postérieure ou égale au début ; membre devant exister.
- **Vue** : KPI (activités et actives, coût mensuel, budget consacré, dépenses enregistrées), **recherche**, **filtre de périmètre** et **filtre de catégorie** (catégories réellement utilisées).
- **API** : `GET /api/leisures`, `POST`, `PUT /api/leisures/<id>`, `DELETE`.

#### 5.16.2 Historique par activité

- Chaque activité tient un **historique** (`leisure_history`) : date, **évènement** (Inscription, Renouvellement, Changement de formule, Changement de tarif, Interruption, Reprise, Fin, Autre), montant et note ; ajout, modification et suppression.
- **API** : `POST /api/leisures/<id>/history`, `PUT /api/leisure-history/<id>`, `DELETE /api/leisure-history/<id>`.

#### 5.16.3 Lien avec les dépenses

- Panneau **Coûts théoriques & dépenses réellement enregistrées** : coût mensuel, coût annuel et dépenses de l’année dans les natures **Loisirs** et **Activités** (mises en évidence), répartition des coûts **par catégorie d’activité** et **par membre**.
- **API** : `GET /api/leisures/overview?year=AAAA` renvoie `activities`, `active`, `monthly_total`, `annual_total`, `budget_total`, `by_category`, `by_member` et `expense_categories`.

### 5.17 Assistant budget — avis & conseil

Tuile **Avis & conseil** de la Vue d’ensemble, alimentée par la clé `advice` de `GET /api/dashboard`.

#### 5.17.1 Répartition des montants introduits

- **Recettes introduites**, **dépenses introduites**, **reste** et **part des dépenses** sur les recettes, présentés sous forme de barre comparée.
- **Taux d’épargne** de la période (`savings_rate`) et **solde** de la période.
- Les montants proviennent des seules opérations **validées** du mois d’imputation ; les transferts internes ne sont comptés que s’ils font entrer ou sortir l’argent des comptes des opérations (§ 5.2).

#### 5.17.2 Tendances

- Période **mois** : comparaison au **mois − 1**, au **mois − 2** et à la **base annuelle** (moyenne des douze derniers mois, mois choisi compris — en janvier, une moyenne de l’année civile ne porterait que sur janvier).
- Période **année** : comparaison à l’**année − 1** et à la **moyenne annuelle**.
- Autres périodes (semestre, trimestre) : comparaison à la période **précédente** et à l’**année − 1**.
- Une variation est présentée en pourcentage (`+12,4 %`) ou en montant quand la référence est nulle.

#### 5.17.3 Observations

Chaque observation porte un **ton** (`positive` favorable, `watch` à surveiller, `info` neutre), un titre et un détail chiffré. Elles sont déduites des montants de la période : part des dépenses, taux d’épargne, principales natures, évolution par rapport aux mois précédents, opérations à valider ou non classées. Aucune observation n’est bloquante ni normative : l’assistant décrit, il ne juge pas.

#### 5.17.4 Statistiques annuelles (période Année)

- **Mois suivis** et **mois écoulés** de l’année, **mois manquants** (sans opération validée).
- **Moyenne mensuelle** des recettes, des dépenses et du solde.
- **Mois difficiles** : mois dont les dépenses dépassent les recettes, avec leur nombre et le total du dépassement.
- **Meilleur** et **pire** mois de l’année (par solde) ; le pire mois n’est affiché que s’il diffère du meilleur (un seul mois renseigné laisse la place à « — »).
- **Trois principales natures de dépense** avec leur montant et leur part.
- **Montants non classés** (dépenses sans nature) et **opérations à valider** restant à confirmer.

### 5.18 Alertes système

Cloche **Alertes** de la barre supérieure : compteur global et compteur par gravité, panneau listant les alertes, bouton d’actualisation. L’API `GET /api/alerts` renvoie `alerts`, `count`, `counts` et `generated_at`.

- **Alertes calculées, jamais stockées** : chaque requête recalcule la situation. Une alerte est un **état** (loyers non payés, liquidité faible, dette élevée…), pas un évènement : elle **disparaît d’elle-même** dès que la situation est réglée. Il n’y a donc ni « marquer comme lu », ni historique d’alertes.
- **Gravités** : `urgent`, `attention`, `info` (ordre d’affichage `ALERT_GRAVITY_ORDER`).
- **Isolation** : chaque source est protégée ; une source en erreur n’empêche jamais les autres de remonter.
- **Sources** : loyers non enregistrés (bail en cours, échéance dépassée) ; aucun compte des opérations désigné ; liquidité faible (solde négatif ou inférieur à un demi-mois de dépenses) ; dette élevée (capital restant dû rapporté aux recettes des douze derniers mois, seuils `ADVICE_DEBT_RATIO_ATTENTION` 4 et `ADVICE_DEBT_RATIO_URGENT` 8) ou mensualités lourdes (part des recettes, seuil `ADVICE_DEBT_PAYMENT_SHARE` 40 %) ; déficit du dernier mois renseigné ; opérations à valider ; dépenses « À classer » ; échéances d’emprunt non enregistrées depuis plus de sept jours (`ADVICE_ALERT_LOAN_GRACE_DAYS`) ; polices d’assurance actives dont la date de fin est dépassée ; montant sur compte du mois non saisi ; **sauvegarde de la base** : dernier échec enregistré (`attention`), sauvegarde automatique jamais exécutée ou en retard (délai supérieur à `BACKUP_ALERT_LATE_FACTOR` × la fréquence, `attention`), ou aucune copie créée alors que l’automatisation est désactivée (`info`). L’alerte de sauvegarde renvoie vers **Paramètres**.
- Chaque alerte porte un **identifiant**, une **gravité** (`gravite`), un **type** et le libellé de l’écran concerné (`type_label`), un **titre**, un **message** chiffré, la **vue** à ouvrir (`view`) et le **libellé de l’action** (`action`). `counts` donne le total par gravité.

### 5.19 Boîte à outils

Menu **Boîte à outils** de la barre supérieure : cinq outils s’ouvrent dans des **fenêtres flottantes** déplaçables, dont la position est mémorisée d’une fois à l’autre, et **sans aucun appel réseau** (tout est calculé dans le navigateur).

- **Calculatrice** : expression évaluée par un analyseur en descente récursive (`+ − × ÷`, parenthèses, pourcentage), résultat copiable.
- **Calcul de dates** : écart en jours, semaines, mois et années entre deux dates, date à laquelle on ajoute ou retire un nombre de jours / semaines / mois.
- **Projection d’épargne** : capital de départ, versement périodique, taux annuel et durée → capital final et intérêts.
- **Pourcentage de variation** : de deux valeurs vers la variation et le multiplicateur, ou montant d’une part en pourcentage.
- **Notes rapides** : bloc-notes conservé dans le navigateur (`gestimenage_notes_rapides`), copiable.
- **Copie** : `navigator.clipboard` quand il est disponible, sinon repli sur `execCommand`, sinon sélection du texte et message honnête — l’application n’annonce jamais « Copié » sans confirmation.
### 5.20 Multi-clients : espaces, annuaire et rôles

L’installation sert **plusieurs clients** depuis la même instance : chacun dispose de **sa propre base**, de ses sauvegardes et de ses comptes. Le mode multi-clients s’active **de lui-même** dès qu’un annuaire existe (`instance/annuaire.db`) ; sans annuaire, l’application reste exactement le mono-ménage historique (un seul mot de passe, une seule base).

- **Annuaire (`tenancy.py`)** : base SQLite distincte des bases clients. Tables `societes` (les espaces : clé, nom, statut actif/suspendu), `comptes` (e-mail **unique** insensible à la casse, empreinte **scrypt**, rôle `super-admin` ou `gestionnaire`, actif, dernier accès), `demandes`, `sessions` (jeton, compte, création, révocation), `abonnements` et `versements`.
- **Clé d’espace** : `^[a-z0-9][a-z0-9_-]{0,32}$` (minuscules, chiffres, tiret et souligné). Elle nomme la base (`instance/clients/<clé>.sqlite3`) et le dossier de sauvegardes (`instance/backups/<clé>/`) ; elle est **immuable** et ne peut jamais être un chemin.
- **Mots de passe** : 12 caractères minimum, longueur maximale 200, empreinte scrypt à sel aléatoire. L’API d’administration ne renvoie **jamais** d’empreinte.
- **Sessions** : chaque ouverture de session crée un jeton dans l’annuaire (`session["auth_sid"]`). À chaque requête, l’application vérifie le jeton **et** la situation du compte et de l’espace : un espace suspendu, un compte désactivé ou un mot de passe réinitialisé **ferment** les sessions concernées (révocation en base, immédiate).
- **Routage par requête** : le cookie de session porte la clé de l’espace (`tenant`). `_tenant_router`, exécuté avant la garde d’authentification, installe le contexte (`g.tenant`) ; `_active_db_path()` en déduit la base à ouvrir. La clé du cookie est **recontrôlée** à chaque requête : forcer une autre clé dans la session invalide la session (401) au lieu de donner accès à l’espace d’autrui.
- **Séparation des mondes** : la console d’administration (`/admin`, `/api/admin/*`) est réservée au `super-admin` ; un gestionnaire y est **refusé** (403). Un super-admin sans espace sélectionné n’ouvre pas l’application cliente : il est dirigé vers l’administration, puis vers son propre espace ménage à la demande (`POST /api/admin/entrer-espace`).
- **Demande d’espace** : depuis l’écran de connexion (`/login?demande=1`, `POST /auth/demande`) — e-mail, nom, foyer, besoin. Une seconde demande en attente pour la même adresse est refusée. Une demande n’ouvre **aucun** accès tant que l’éditeur ne l’a pas acceptée.
- **Sauvegardes par espace** : `_backup_dir_path()` renvoie `instance/backups/<clé>/` en multi-clients ; la sauvegarde automatique parcourt **chaque espace actif** (chaque base a ses propres réglages) et l’alerte de sauvegarde de chaque client ne concerne que son dossier.
- **Activation (migration)** : `tools/migrer_multiclient.py` crée l’annuaire, copie la base existante dans `instance/clients/<clé>.sqlite3`, reprend l’empreinte du mot de passe déjà en place pour un compte **super-admin** rattaché à cet espace, et **laisse l’original** en filet. Les commandes `tools/creer_admin.py` et `tools/creer_societe.py` complètent la création sans passer par l’interface.

### 5.21 Administration de l’installation (console super-admin)

Écran `/admin`, servi par `templates/admin.html`, `static/js/admin.js` et `static/css/admin.css`, en sept onglets.

- **Tableau de bord** (`GET /api/admin/overview`) : nombre d’espaces actifs et suspendus, comptes, demandes en attente, tickets à traiter, recettes encaissées et revenu mensuel récurrent.
- **Demandes** (`GET /api/admin/demandes`, `POST /api/admin/demandes/<id>/decision`) : accepter — la clé et le nom sont proposés, l’espace, sa base et son compte gestionnaire sont créés, un **mot de passe provisoire** est affiché une seule fois — ou refuser (motif facultatif). La demande passe alors `acceptee` ou `refusee`.
- **Espaces** (`GET/POST /api/admin/espaces`, `…/statut`, `…/abonnement`, `…/versements`, `…/exporter`, `…/supprimer`) : création (clé, nom, compte gestionnaire, base initialisée et migrée), suspension/réactivation (la suspension **révoque** les sessions), abonnement (formule, montant, cycle, échéance), versements reçus, export d’une copie cohérente de la base, suppression **après recopie de la clé** pour confirmation. La suppression n’efface rien : la base, ses sauvegardes et son registre partent dans `instance/clients/archives/<clé>-<horodatage>/`.
- **Comptes** (`GET/POST /api/admin/comptes`, `…/mot-de-passe`, `…/actif`, `…/sessions/revoquer`, `DELETE`) : création (gestionnaire rattaché à un espace, ou super-admin), réinitialisation du mot de passe (sessions fermées), activation/désactivation, révocation des sessions, suppression. Le super-admin connecté **ne peut pas se supprimer lui-même**.
- **Tickets** (`GET /api/admin/tickets?filtre=…&societe=…`) : file d’assistance triée par priorité, avec les filtres « à traiter », statut et espace.
- **Facturation** : une **tuile par espace** — abonnement saisi en une fois, échéancier, paiements et relances (voir § 5.25).
- **Nouveautés** : le journal des versions tel que le voient les clients.

### 5.22 Support : tickets d’assistance

Onglet latéral **Support** côté client, onglet **Tickets** côté administration. Le module `tickets.py` tient sa propre base (`instance/tickets.db`, ou `GESTIMENAGE_TICKETS`), **hors des bases clients** : la file de l’éditeur ne dépend d’aucun espace.

- **Ouverture** (`POST /api/support/tickets`) : nature (incident, évolution, question, facturation, accès), sujet (4 caractères au moins), description (10 au moins), **impact** (tout le ménage, plusieurs personnes, moi seulement, aucun) et **urgence** (bloquant, contournable, confort). La **priorité est calculée**, jamais choisie : `PRIORITE = MATRICE_PRIORITE[impact][urgence]`, puis **plafonnée par la nature** (`PLAFOND_NATURE` : une évolution ne descend pas sous P4, une question ou une facturation sous P3). Le contexte technique (version, écran, navigateur) est joint automatiquement.
- **Référence** : `GM-AAAA-NNNN`, compteur par année (`ticket_compteurs`), attribuée dans la même transaction que la création.
- **Cycle de vie** : `nouveau` → `pris_en_compte` → `en_cours` → `en_attente_client` → `resolu` → `clos`. Les transitions autorisées diffèrent selon le côté : le **client** peut confirmer (`resolu` → `clos`), rouvrir (`resolu` ou `clos` → `en_cours`) et **ne peut pas** déclarer son ticket résolu (400) ; le **support** peut prendre en compte, passer en cours, demander une information au client, résoudre, clore et rouvrir. Quand le client répond à un ticket « en attente de vous », celui-ci repasse **en cours** automatiquement.
- **Fil et notes internes** : chaque message porte un indicateur `interne` ; `messages(ticket_id, role)` **filtre** les notes internes pour le client — elles ne sont pas seulement masquées à l’affichage, elles ne sortent pas de l’API.
- **Isolation** : un ticket appartient à un espace ; toute lecture, réponse ou changement de statut par un autre espace répond **404**. Le compteur de non-lus (`vu_client_le`, `vu_support_le`) alimente le badge du menu latéral et le compteur de l’onglet Tickets.
- **Évènements** : chaque étape (création, réponse, changement de statut) est consignée dans `ticket_evenements`.

### 5.23 Centre d’aide

Onglet latéral **Aide** (`GET /api/aide`, module `aide.py`). Le contenu vient de `docs/AIDE-CLIENT.md`, converti à la demande en HTML et découpé en **fiches** (`sections`) regroupées par **thèmes** (`groupes`).

- Fiches : recherche plein texte sur le titre et le corps, sommaire cliquable, contenu lisible sans quitter l’application.
- Le fichier est **la source unique** : corriger l’aide, c’est corriger ce Markdown. Si le fichier manque, l’API répond `disponible: false` avec un message invité, jamais une erreur.
- Le contenu traite : premiers pas, le budget au quotidien, le foyer et le patrimoine, protection et santé, projets et loisirs, suivi intelligent, sauvegarde et sécurité, support et nouveautés, questions fréquentes.

### 5.24 Nouveautés (journal des versions)

Onglet latéral **Nouveautés** (`GET /api/nouveautes`, module `versions.py`), alimenté par `data/journal_versions.json` livré avec le code.

- Chaque version porte sa date, son type (`initiale`, `evolution`, `correctif`) et trois listes : nouveautés, améliorations, correctifs.
- Le tri est **numérique** sur la version (1.10.0 avant 1.9.0), la version courante est signalée « installée ».
- Le lecteur ne lève **jamais** : un journal absent ou illisible donne `disponible: false` et un message, le reste de l’application n’est pas affecté.
- `versions.verifier()` contrôle la cohérence du fichier (versions uniques, dates valides, types connus) : le test de documentation l’exige vide.

### 5.25 Facturation : abonnement, échéancier, paiements et relances

Onglet **Facturation** de l’administration : un tableau de bord en haut (abonnements, revenu mensuel, encaissé, en retard), les **réglages de l’expéditeur**, puis **une tuile par espace**.

- **Abonnement saisi en une fois** (`POST /api/admin/espaces/<clé>/abonnement`) : formule, montant, cycle (**mensuel, trimestriel, semestriel, annuel**), début, prochaine échéance, statut (`actif`, `impaye`, `suspendu`), mode de paiement (`virement`, `prelevement`, `especes`, `autre`), communication / référence et notes. Plus de suite de fenêtres de saisie : tout se règle dans un formulaire et s’enregistre d’un geste.
- **Modifier un abonnement en cours (montant)** : un champ **date d’effet** accompagne le formulaire. Changer le montant, le cycle ou la formule **n’écrase rien** : une **période tarifaire** est ouverte à cette date (`abonnement_tarifs`), et l’historique des tarifs s’affiche sous le formulaire. Les échéances antérieures gardent donc leur montant, et le retard déjà constaté ne bouge pas. Un enregistrement sans changement de tarif n’ajoute aucune ligne. Une date d’effet antérieure au tarif en cours est ramenée à ce tarif (un tarif ne peut pas remplacer son prédécesseur avant sa date).
- **Échéancier** (`tenancy.echeancier`) : les échéances sont générées depuis la date de début, à la cadence du cycle, jusqu’à aujourd’hui — ou jusqu’à la **prochaine échéance** déclarée si celle-ci est future. Chaque ligne reçoit le **tarif en vigueur à sa date** (`tarif_a`) et la part des paiements qui lui revient : **un paiement solde d’abord la dette la plus ancienne**. États : *Payée*, *Partiellement payée*, *En retard* (avec le nombre de jours), *À échoir*, *Sans montant*.
- **Paiements** (`POST /api/admin/espaces/<clé>/versements`, `DELETE …/versements/<id>`) : date, montant, moyen, référence et note, saisis en une fois ; un paiement ne peut pas être daté dans le futur. La liste affiche date, montant, moyen, référence et note ; la suppression recalcule aussitôt l’échéancier.
- **Situation** : dû à ce jour, payé, en retard, première échéance impayée (ou prochaine échéance), avance éventuelle. Un abonnement décrit **sans date de début** (cas d’un abonnement repris d’une version antérieure) n’a pas d’échéancier calculable : la tuile affiche alors **« À compléter »** et invite à saisir la date de début, au lieu d’annoncer « à jour ». Son tarif courant reste lisible (`tarifs_effectifs` synthétise la période sans rien écrire en base).
- **Relances** (`GET /api/admin/espaces/<clé>/relance`, `POST …/relances`) : dès qu’une échéance est en retard, trois niveaux sont proposés — **relance amiable**, **rappel ferme**, **mise en demeure** — avec un **niveau suggéré** qui monte d’un cran à chaque relance déjà adressée depuis la première échéance impayée (plafonné à 3). Le texte est **calculé** depuis l’échéancier réel (jamais saisi à la main) : montant dû, échéances en retard avec leurs jours, mode de paiement et référence, IBAN de l’éditeur, date limite de règlement (`DELAI_RELANCE_JOURS` : 15, 10 puis 8 jours). Il reste modifiable avant envoi ; l’objet et le destinataire (le compte principal de l’espace) sont préremplis.
- **Envoi** : **lettre PDF** (`?format=pdf`, module `courrier_pdf.py` — A4 Helvetica, sans dépendance externe : en-tête expéditeur, texte, pied de page paginé), **e-mail** via le `mailto:` de l’interface ou **envoi direct** par le serveur SMTP de l’éditeur. Si aucun serveur n’est configuré, l’envoi direct est refusé avec un message explicite et **rien n’est noté** au journal.
- **Journal des relances** (`relances`) : date, niveau, support (e-mail ou courrier), destinataire, objet, texte conservé et montant réclamé. L’onglet affiche les relances déjà adressées à l’espace.
- **Réglages de l’éditeur** (`GET/PUT /api/admin/parametres`, `POST …/parametres/email/test`) : nom, e-mail, téléphone, IBAN et mention de bas de lettre de l’expéditeur, plus le serveur SMTP (serveur, port, nom affiché, adresse d’expédition, mot de passe d’application). Le mot de passe **n’est jamais renvoyé** (`password_set` seulement) et reste inchangé si le champ est laissé vide. Le port décide du chiffrement : 587 = STARTTLS, 465 = SSL direct.
- **Vue d’ensemble** : `facturation_resume()` alimente le tableau de bord — nombre d’abonnements, **revenu mensuel** (montants actifs ramenés au mois selon le cycle), **encaissé** (somme des paiements) et **en retard** (somme des échéances impayées de tous les espaces).
- **Accès** : toutes ces routes sont réservées au **super-admin** ; un gestionnaire reçoit un refus (403).


### 5.26 Panneau latéral allégé : familles repliables

Le menu de gauche est organisé en cinq **familles**. Chaque **légende de famille est un bouton** (et non plus un simple titre) : un clic la replie ou la déplie.

- **Repli d’une famille** : la famille reçoit la classe `is-collapsed` ; ses entrées sont masquées par le style (`.nav-group.is-collapsed .nav-item{display:none}`) et le chevron pivote. `aria-expanded` suit l’état, ce qui rend le bouton lisible par un lecteur d’écran.
- **Premier affichage** : seule la famille de **l’écran en cours** est ouverte ; les quatre autres sont repliées. Le menu tient alors en cinq lignes.
- **Mémorisation** : l’état par famille est rangé dans le navigateur (`localStorage`, clé `gestimenage_nav_familles`). Aucun appel réseau, aucune écriture en base ; si le stockage est refusé (navigation privée), l’état reste en mémoire pour la visite.
- **Commande globale** : le bouton `#navToggleAll`, en tête du menu, affiche « Tout replier » quand toutes les familles sont ouvertes et « Tout déplier » sinon.
- **Ouverture automatique** : `setView()` appelle `ouvrirFamilleDeLaVue()` puis `appliquerFamillesNav()` ; un changement d’écran venu d’un lien (alerte, raccourci, bouton « Projets ») ouvre donc la famille concernée — on n’atterrit jamais sur une entrée repliée.
- **Repère** : quand la famille de l’écran affiché est repliée, sa légende reste mise en évidence (`has-active`).
- **Indépendance** : ce repli est une préférence d’**affichage**. Il ne touche ni aux options des sections (`sidebar_options`, qui masquent définitivement une section et sont, elles, enregistrées côté serveur), ni aux droits, ni aux données.

### 5.27 Projets — module intégré, jalons attribués et baromètre de santé

Option **Projets** (menu latéral, famille *Projets & loisirs*, en tête) **pilotée par le plugin Projets**, désactivé par défaut, activable par foyer dans **Paramètres › Plugins**, intégrée au shell sans page séparée. Elle refond l'ancien écran (§ 5.8) : les projets déjà en base (`household_projects`, `project_steps`, `project_events`, `project_links`) sont repris de façon idempotente et visibles à l'activation, étapes reprises comme jalons, journal et liens visibles, **voyage lié compris** sans casser le lien voyage = projet ; dépensé historique affiché comme indicatif tant qu'aucune opération n'est rattachée, jamais additionné ; champs édités jamais écrasés par la resynchronisation. Désactivée, l'option disparaît sans perte, ancien écran compris. Création unifiée : la fiche historique est créée par le service du cœur.

Cadrage ménage, pas construction : chaque projet est un **dossier** — nom, **objectif en une phrase**, type (Maison, Jardin, Équipement, Administratif, Famille, Autre), responsable et membres concernés, dates de début et cible, priorité, **statut modifiable** (Idée, Planifié, En cours, En pause, Terminé, Annulé) depuis carte et fiche, contact, référence, commentaires ; **jalons attribués** déplaçables et triables par date cible, ordre conservé, à **double statut** — tâche (À faire / En cours / Fait) et montant (Devis proposé, Devis validé, Payé en acompte, Payé en totalité, ces deux derniers déduits des paiements) ; un jalon fait peut être **validé** (effet visuel), son devis entre alors dans la tuile **Budget sur base des devis** ; bouton **Payer** par jalon, acompte ou totalité (à la totalité la tâche passe à « Fait ») ; **clôture définitive** : tâche « Fait » et devis payé en totalité (payé >= devis > 0) = jalon « 🔒 Clôturé définitivement », verrouillé côté interface et serveur — modification, suppression, déplacement, validation, nouveau paiement et retrait de paiement bloqués avec message clair, suppression du projet comprise ; verrou dérivé des conditions autant que du drapeau persisté, migration douce idempotente des jalons déjà fait et payés en totalité sans perte ; un acompte ne verrouille rien ; seule une **réouverture explicite du gestionnaire**, confirmée, note facultative, trace qui/quand journalisée (`projets_jalons_journal`) et visible sur la fiche, rend le jalon modifiable, avec reclôture explicite ou automatique si les conditions cessent puis redeviennent vraies ; budget estimé facultatif et jamais réécrit par les devis, tuile devis à côté avec écart, déviance et budget couvert ou dépassé, reste à payer ; **dépenses réelles sans double comptage**, trois entrées distinctes comptées une seule fois — opérations existantes rattachées avec recherche (une opération ne va qu'à un seul projet, voyage ou activité), opérations « extra » hors opération courante (carte Visa ou Mastercard, espèces, virement, source et montant au choix), paiements de jalons — ; **financement ouvert** typé (épargne ou fonds propres, compte commun, emprunt ou crédit, prime ou aide, revente, participation, autre) avec écart financement moins dépenses ; **équilibre forcé** indicatif pour les anciens projets créés sans détails budgétaires ; **retour sur investissement** optionnel (coût total, gain ou économie estimée par an, délai de retour calculé, pur indicatif) ; **baromètre de santé** graphique sur carte et fiche — jauge à trois zones, couleur globale vert / orange / rouge, trois signaux textuels avancement, délais, budget, lisible sans la seule couleur ; souvenirs en liens ; gestion complète modifier, supprimer, **archiver et désarchiver** (distinct du statut, hors totaux) ; filtres par période, statut, responsable et archives, totaux ; tuile **Prochains jalons** sur la Vue d'ensemble. Hors périmètre : Gantt, dépendances entre jalons, rappels, pièces jointes hébergées. Les fiches historiques du § 5.8 restent la base de données de l'option.

### 5.28 Protection et Santé — modules intégrés, dossiers et échéances

Options **Protection** et **Santé** (menu latéral, famille *Protection & santé*) **pilotées par deux plugins**, intégrées au shell sans page séparée, activables par foyer dans **Paramètres › Plugins**. Elles refondent les anciennes options (§ 5.15 Assurances, § 5.14 Santé) : compagnies, polices, historique des contrats, praticiens et entrées médicales déjà en base sont repris de façon idempotente et visibles à l’activation, champs édités jamais écrasés par la resynchronisation, fiches supprimées sans résurrection. Au premier passage, l’activation de chaque plugin reprend l’ancien réglage de section (actif par défaut) ; ensuite le choix explicite dans Plugins fait foi. Désactivé, un plugin masque son entrée et ses routes répondent 403, données conservées ; **aucun des deux activé, la branche Protection & Santé disparaît**, un seul activé, elle ne montre que celui-là. Création unifiée par les services du cœur, aucune écriture directe dans ses tables ; démo lecture seule, fiches historiques en virtuel.

**Protection** : dossier par police — intitulé, type, numéro, membre ou ménage, titulaire, compagnie, courtier, dates de début, fin et **renouvellement** (explicite ou anniversaire calculé, signalé à 60 jours), **prime** et équivalents mensuel/annuel, jour de paiement, nature liée, couverture, commentaires ; **statut modifiable** (Active, Suspendue, Résiliée, Échue) ; annuaire des compagnies et courtiers (contact, téléphone, e-mail, adresse, site) ; **historique du contrat** ; **documents en liens ou références** ; **dépenses rattachées facultatives** sans double comptage avec les quatre autres modules, primes théoriques et dépenses réelles jamais additionnées ; gestion complète créer, modifier, supprimer, **archiver et désarchiver** (distinct du statut, hors totaux) ; filtres statut, membre, type, archives et recherche ; tuile **Prochains renouvellements** sur la Vue d’ensemble.

**Santé** : annuaire des **praticiens** (spécialité, cabinet, téléphone, e-mail, adresse, commentaires) et **ligne du temps médicale par membre** — type, statut modifiable (En cours, Terminé), dates de début, fin et **prochain suivi** (signalé à 60 jours), praticien, diagnostic, traitement, commentaires ; **documents en liens ou références** ; **dépenses rattachées facultatives** sans double comptage ; gestion complète créer, modifier, supprimer, archiver et désarchiver ; filtres statut, membre, type, archives et recherche ; accès filtré par membre depuis Mon ménage ; tuile **Prochains suivis** sur la Vue d’ensemble. Hors périmètre : rappels automatiques, pièces jointes hébergées. Les fiches historiques des § 5.14 et 5.15 restent la base de données des options.

### 5.29 Paramètres par thèmes

L’écran **Paramètres** range ses dix tuiles en **cinq thèmes**, un thème ouvert à la fois, cartes de vue d’ensemble avec compteur de tuiles et **recherche d’un réglage** insensible aux accents (« pivot », « palette », « SMTP », « sauvegarde ») : **Visuel** (Options des sections, Thème de l’application, Palette de couleurs), **Produit et budget** (Début du mois budgétaire, Natures d’opération, Gestion des lettres et documents location), **Plugins** (activation par foyer des huit modules), **Connexion et mail** (Configuration Email SMTP, Connexion à l’application), **Données et base** (Sauvegarde de la base de données). Aucune tuile ni fonction ne disparaît ; les anciens identifiants de panneaux restent valides en lien direct (`#parametres/settingsModulesPanel`), comme les liens par thème (`#parametres/theme-visuel`, `theme-produit`, `theme-plugins`, `theme-connexion`, `theme-donnees`). La démo reste en lecture seule : navigation et recherche consultables, enregistrements refusés.

### 5.30 Fiscal — module intégré, imposition belge du ménage

Option **Fiscal** (menu latéral, famille *Fiscalité* affichée seulement si le plugin est sélectionné) **pilotée par le plugin Fiscal**, désactivé par défaut, activable par foyer dans **Paramètres › Plugins**, intégrée au shell sans page séparée. Cadrage **général** : n'importe quel ménage belge, situations activables selon le foyer (salarié, indépendant, pensionné, revenus locatifs, autres revenus, enfants à charge, déclaration commune ou séparée), liens avec le ménage au centre — membres et qui déclare quoi, opérations rattachées aux réductions, compte de remboursement. Désactivée, l'option disparaît sans perte ; démo lecture seule avec trois années fictives.

Chaque année de revenus (exercice = année + 1) est un **dossier** : statut modifiable (À préparer, Déposée, Avertissement reçu, Clôturée) depuis carte et fiche, revenus par membre et par type, précompte, versements anticipés, réductions utilisées, résultat à payer ou à rembourser, échéances de dépôt, paiement et remboursement, gestion complète créer, modifier, supprimer, **archiver et désarchiver**, équilibre forcé indicatif pour les vieilles années. **Import du document officiel** (avertissement-extrait de rôle ou déclaration, PDF ou texte) : extraction au mieux avec la bibliothèque standard, montants proposés avec résumé et champs non lus nommés, **toujours à relire et corriger avant validation**, rien n'est figé automatiquement, fichier non hébergé, scan ou PDF chiffré dit clairement, saisie manuelle toujours possible. **Checklist de préparation** générée selon les situations ; **comparaison d'une année à l'autre** (graphique, taux moyen et marginal indicatif, écarts expliqués) ; **avis d'optimisation indicatifs** chiffrés en ordre de grandeur et **estimateur** simple, mention visible que ce n'est pas un avis fiscal officiel, aucune promesse de gain ; opérations du foyer rattachées sans double comptage avec les autres modules ; tuile **Échéances fiscales** sur la Vue d'ensemble. Hors périmètre : simulateur officiel, calcul d'impôt complet, hébergement du document officiel.

### 5.31 Pension — module intégré, préparer le départ

Option **Pension** (menu latéral, famille *Fiscalité & Pension* affichée seulement si Fiscal ou Pension est sélectionné) **pilotée par le plugin Pension**, désactivé par défaut, activable par foyer dans **Paramètres › Plugins**, intégrée au shell sans page séparée. Direction validée par John le 28 décembre 2026 : espace complet de gestion des pensions, préventif, sans reproduire le calcul officiel. Désactivée, l'option disparaît sans perte ; démo lecture seule avec deux dossiers fictifs.

Chaque membre actif (salarié, indépendant, fonctionnaire, chômeur, maladie…) a un **dossier** : statut modifiable (À compléter, En suivi, À jour), situation sociale, régime, années de carrière, âge légal, première date possible, date à l'âge légal, date choisie de simulation, pension mensuelle estimée à chaque date, net actuel (fiche membre par défaut), source (Manuel, MyPension recopié, Mixte), date de mise à jour officielle, hypothèses modifiables (revalorisation salaire, indexation pension, rendement prudent épargne, train de vie cible, étalement du capital), gestion complète créer, modifier, supprimer, **archiver et désarchiver**. **Guidance pas à pas** vers mypension.be : connexion itsme par l'utilisateur lui-même, recopie guidée première date, montant estimé et carrière ; aucun code demandé ni stocké, aucune connexion automatique, encodage manuel complet toujours possible. **Piliers complémentaires** (épargne pension, assurance groupe, assurance complémentaire, rente, épargne libre) en gestion complète. **Prédictif du foyer** : somme nette encore à percevoir jusqu'à chaque date, train de vie depuis les opérations réelles (moyenne, minima 25e centile, maxima 75e centile, entrées et dépenses annuelles moyennes), comparaison première date / date choisie / âge légal (pension interpolée si non encodée, indexée), taux de remplacement, perte de revenu, impact sur le bilan du ménage, emprunts restant à solder, épargnes et placements simulés prudemment. **Avis préventifs indicatifs** : trou de revenu sans pilier avec capital indicatif et épargne mensuelle pour le couvrir, piliers existants mis en évidence, gain d'attendre, rappel annuel de rafraîchissement MyPension ; avis, jamais décision, aucune promesse. Pas de financement ni d'équilibre forcé : un dossier pension n'est pas un dossier de dépenses. Chaque pilier porte un **mode de comptage explicite** (rente comptée et capital informatif, capital étalé compté et rente informative, ou informatif seulement ; défaut prudent rente si encodée, sinon capital), avec équivalent officiel rapproché du total compté, pour ne jamais additionner les deux lectures du même plan. Section **Malus, bonus et conditions** encodable : mentions et impacts signés aux trois dates, application au prédictif seulement sur choix explicite, âge minimum et années requises, années comptabilisées et compatibles, jours comptés et attendus par année, périodes assimilées, temps partiel, maladie et chômage, jauge de progression accessible et avis condition à risque, malus évitable et bonus possible ; guidance enrichie des mentions officielles type « PAS DE MALUS » et « 63 ans et 42 ans travaillés ». Tuile **Première date de pension** sur la Vue d'ensemble. Hors périmètre : connexion itsme automatique, calcul officiel de pension.

### 5.32 Milow — assistant du ménage en lecture seule

Option **Milow — Assistant** pilotée par le plugin Milow, désactivée par défaut, activable par foyer dans **Paramètres › Plugins**, intégrée au shell sans page séparée. Direction validée par John le 30 décembre 2026 : petit assistant nommé Milow, avatar flottant reprenant à l'identique l'image de Muse (personnage crème pelucheux, lunettes de soleil noires, pull et short en maille verte), WebP transparent animé en CSS (flottement, plus vif pendant la réponse, statique si prefers-reduced-motion), fondu dans l'écran sans fond ni bordure ni carré sur tous navigateurs (vidéos du MVP retirées : alpha perdu, carré violet sur iPad/Safari), chat scrollable au doigt avec bouton de retour aux derniers messages et position conservée à la réouverture, présent dans tout le shell quand le module est activé, panneau de chat intégré et vue complète (chat, paramètres, aide). Désactivé, avatar et entrée disparaissent sans perte ; démo lecture seule sur données fictives, sans persistance.

**Lecture seule stricte** : Milow répond aux questions du gestionnaire sur le périmètre du foyer actif — composition, soldes des comptes, opérations (période, catégorie, membre, recherche, totaux recettes/dépenses, plus grosse dépense), emprunts et dettes, projets (budget estimé, budget devis, dépenses réelles sans double comptage), résumé d'ensemble, et résumé des modules activés (pension, fiscal, voyages, loisirs, protection, santé ; un module désactivé reste invisible). Réponses en texte avec tableaux, graphique en barres, liens vers l'écran concerné, sources, période (mois d'imputation, pivot) et formule ; questions suggérées ; historique de conversation par foyer et par utilisateur, effaçable ; dialogue itératif consenti : identité du compte connecté, rôle et foyer, lien compte ↔ membre et souvenirs de dialogue uniquement explicites ou confirmés dans le chat (Oui/Non), jamais en silence, aucune inférence sensible, liste datée et sourcée, oubli unitaire ou total, au plus une question de découverte par conversation désactivable, déductions présentées comme telles ; **export PDF** recalculé côté serveur. Quand l'information est absente ou la question incomprise, Milow le dit plutôt que d'inventer.

**Moteur du MVP local et déterministe** : intentions simples en français, outils structurés en lecture seule (jamais de SQL libre généré), calculs Python, **aucun appel réseau, aucune clé API, aucune écriture** dans les données du ménage (seuls l'historique, les souvenirs consentis et les réglages du module vivent dans ses tables préfixées, isolées par foyer et par utilisateur ; en démo, souvenirs fictifs non persistés). Architecture fournisseur configurable prévue pour un futur moteur IA externe, désactivé par défaut ; champ clé API présent mais désactivé, aucune clé stockée en clair tant qu'un stockage sûr n'existe pas. Hors MVP : voix (bouton micro désactivé), capture d'écran, écriture confirmée, vraie IA externe.

## 6. Règles de gestion transverses

### 6.1 Bornes temporelles

- **Mois en cours** : calculé par `_budget_current_period(date.today(), pivot_day)` (côté serveur) et par `currentPeriod()` (côté interface), à partir du **jour pivot** des paramètres : pivot = 1 → mois calendaire de `date.today()` ; pivot supérieur à 1 → mois calendaire si le jour du mois est inférieur au pivot, mois suivant (avec passage à l’année suivante en décembre) à partir du jour pivot. Exemple : pivot au 25, le 24 décembre 2026 → décembre 2026 ; le 25 décembre 2026 → janvier 2027. Cette notion ne touche pas la base de données.
- **Mois budgétaire et jour pivot** : chaque opération porte un **mois d’imputation** (`imputation_month`, `AAAA-MM`), calculé à l’enregistrement : le mois budgétaire commence au jour pivot (`pivot_day`, 1 par défaut) ; une date dont le jour est inférieur au jour pivot est rattachée au mois précédent (le jour pivot est ramené au dernier jour des mois plus courts). L’option « À imputer au mois suivant » (`next_month`) ajoute un mois. Un changement de jour pivot ne modifie **aucune** opération existante : il s’applique aux opérations créées ou modifiées ensuite (imports Excel, occurrences récurrentes et transferts compris).
- **Opérations futures** : une opération peut être datée dans un mois futur (date valide, année 1900 à 2200). Imputée à un mois postérieur au mois en cours, elle est créée **à valider** (`validated = 0`) et n’est comptée dans le bilan de son mois qu’après confirmation (✓, § 5.2.4). La liste des opérations, le bilan mensuel, le montant sur compte et la Vue d’ensemble acceptent les mois et années futurs, sans borne supérieure autre que l’année 2200.
- **Calendrier proposé** : l’année en cours et l’année suivante sont toujours ajoutées aux sélecteurs, ainsi que toute année contenant déjà une opération ou le mois préparé. Tous les mois d’une année proposée sont sélectionnables.
- **Récurrences** : la génération manuelle et la génération automatique restent bornées aux mois non futurs du **mois en cours** (calculé avec le jour pivot) ou du mois préparé ; une génération trimestrielle ou annuelle sur l’année en cours s’arrête à cette borne et signale `clamped_future`.
- **Paiements de loyer** : la règle propre aux locations est inchangée (un mois futur n’est accepté que lorsque sa ligne de paiement est proposée, 3 jours ouvrables avant l’échéance).

### 6.2 Arrondis et tolérances

- Tous les montants sont arrondis à 2 décimales (`round(x, 2)`).
- La somme d’une ventilation doit correspondre au montant à `0,011 €` près.
- Un écart de montant entre deux occurrences est comparé avec un seuil de `0,005 €`.

### 6.3 Statut de validation des opérations

| Origine de l’opération | `validated` initial | Comptée dans les totaux |
| --- | --- | --- |
| Création manuelle — mois en cours ou passé, sans « À imputer au mois suivant » | 1 | Oui |
| Création manuelle — case « À imputer au mois suivant » cochée | 0 | Non, jusqu’à validation |
| Création manuelle — mois d’imputation postérieur au mois en cours | 0 | Non, jusqu’à validation |
| Transfert — validé d’office | 1 | Débit/crédit appliqués immédiatement |
| Transfert — « à valider » (mois suivant ou mois à venir) | 0 | Non, débit/crédit appliqués à la validation |
| Import Excel | 1 | Oui |
| Génération manuelle (écran Récurrences) | 1 | Oui |
| Génération automatique — mois déjà rempli | 1 | Oui |
| Génération automatique — mois vide | 0 | Non, jusqu’à validation |
| « Préparer le mois suivant » | 0 | Non, jusqu’à validation |
| Validation (✓) | 1 | Oui |

Les totaux, séries, répartitions, compteurs et transferts filtrés n’utilisent que les opérations `validated = 1`. Le « mois en cours » s’apprécie avec le jour pivot (§ 6.1) : toute opération dont le mois d’imputation est postérieur à ce mois — ou dont la case « À imputer au mois suivant » est cochée — est créée « à valider ».

### 6.4 Suppressions et archivages

- **Opération** : suppression définitive, ventilation supprimée en cascade ; pour un transfert validé, les soldes des comptes sont rétablis (source recréditée, destinataire redébité).
- **Modèle récurrent** : suppression définitive ; occurrences conservées, lien effacé.
- **Membre** : archivage (`active = 0`), archivage de ses comptes, retrait de ses copropriétés, réattribution ou archivage des biens.
- **Compte** : archivage (`active = 0`) ; désignation des opérations normalisée.
- **Bien** : archivage (`active = 0`) ; baux, paiements et archives sont supprimés en cascade.
- **Emprunt** : suppression définitive, versements supprimés en cascade.
- **Paiement de loyer** : suppression définitive ; le mois redevient « Non enregistré ».
- **Archive de loyer** : suppression de l’archive uniquement, les paiements restent.

### 6.5 Concurrence et idempotence

- Les générations de récurrences (manuelle, automatique, préparation) sont idempotentes : une occurrence existante pour le même modèle et le même mois n’est jamais dupliquée.
- La préparation du mois suivant peut être cliquée plusieurs fois sans effet supplémentaire.
- Côté interface, les requêtes de liste portent un numéro d’ordre pour ignorer les réponses obsolètes.
- Les modifications sensibles (changement de mot de passe) incrémentent une version pour invalider les autres sessions.

### 6.6 Chaînes d’erreur et messages

L’API renvoie systématiquement `{ "error": "message en français" }` avec un code HTTP approprié :

| Code | Signification | Exemples |
| --- | --- | --- |
| 400 | Requête invalide (champs, dates, bornes, ventilation) | « La somme des catégories doit correspondre au montant de l’opération. » |
| 401 | Connexion requise (`auth_required: true`) | Session expirée |
| 403 | Origine refusée ou jeton CSRF invalide | « Jeton de sécurité invalide. Rechargez la page. » |
| 404 | Objet introuvable | « Opération introuvable. » |
| 409 | Conflit nécessitant une confirmation (`requires_confirmation`) ou avertissement de synonyme (`warning`) | Doublon de récurrence, mise à jour d’occurrences, synonyme ou terme proche d’une nature d’opération |
| 503 | Service externe indisponible | Indice santé ou données de marché |

### 6.7 Natures d’opération : doublons et synonymes

- Les natures sont comparées par une clé normalisée : minuscules, sans accents, sans ponctuation, pluriel simple final retiré (`s` ou `x`).
- Un doublon (clé identique dans le même type recette/dépense) est **toujours refusé**.
- Un synonyme (même groupe de synonymes : Salaire/Revenu, Courses/Alimentation…) ou un terme très proche (mot contenu, distance d’édition faible) produit une **alerte** ; l’ajout n’a lieu qu’avec `force: true`.
- Les natures d’origine par défaut et celles déjà utilisées par les données ne sont jamais supprimées par le retrait d’une nature ajoutée ; les opérations existantes gardent leur nature.

### 6.8 Graphiques et présentations

- Les montants sont au format `fr-BE` (`1 234,56 €`), avec signe explicite pour les recettes (`+`) et les dépenses (`−`).
- Les couleurs sémantiques des recettes et dépenses restent stables quelle que soit la palette.
- Les tableaux alternent les fonds sur les lignes visibles (après filtrage).
- Les textes destinés à l’utilisateur respectent l’accord grammatical ; les formulations neutres (« 2 sur 12 ») sont préférées quand le genre est inconnu.

## 7. Modèle de données

La base SQLite est créée et migrée automatiquement au démarrage (`init_db`) : création des tables manquantes, ajout des colonnes manquantes par `ensure_column`, migrations de données (type `transfer` dans `transactions`, positions initiales, comptes par défaut).

### 7.1 Tables et colonnes

<!-- AUTO:TABLES:START -->
| Table | Rôle | Colonnes | Relations et contraintes |
| --- | --- | --- | --- |
| `members` | Membres du foyer (identité, situation sociale, revenus) | `id`, `name`, `active`, `relationship`, `dependent`, `marital_status`, `birth_date`, `position` | id : clé primaire; name unique |
| `savings_accounts` | Comptes courants, épargne et placements | `id`, `name`, `bank`, `member_id`, `account_type`, `balance`, `target`, `invested`, `notes`, `account_number`, `status`, `operations_account`, `default_operations_account`, `active`, `position`, `created_at` | member_id → members; id : clé primaire |
| `properties` | Biens immobiliers | `id`, `member_id`, `name`, `address`, `origin`, `property_type`, `purchase_value`, `current_value`, `state`, `has_loan`, `loan_start`, `loan_end`, `loan_amount`, `loan_monthly`, `notes`, `surface_m2`, `bedrooms`, `land_length`, `land_width`, `land_depth`, `facades`, `floor_number`, `land_status`, `occupancy`, `lease_type`, `rent_amount`, `rent_charges`, `rent_account`, `cadastral_income`, `land_area_m2`, `solar_panels`, `garage`, `pool`, `pool_type`, `cellar`, `peb`, `energy_sources`, `standing`, `equipped_kitchen`, `garage_area_m2`, `cellar_area_m2`, `parking_area_m2`, `annexes`, `purchase_year`, `latitude`, `longitude`, `commune_name`, `nis_code`, `market_json`, `active`, `created_at` | member_id → members; id : clé primaire |
| `property_owners` | Copropriétaires d’un bien (N—N membres / biens) | `id`, `property_id`, `member_id` | property_id → properties; member_id → members; id : clé primaire; unicité (property_id, member_id) |
| `property_tenancies` | Baux et locataires (actuels et historique) | `id`, `property_id`, `status`, `first_name`, `last_name`, `birth_date`, `marital_status`, `household_json`, `start_date`, `confidence`, `comment`, `manager_type`, `agency_name`, `agency_contact`, `agency_phone`, `agency_email`, `agency_address`, `tenant_email`, `tenant_phone`, `rent_due_day`, `rent_payable`, `rent_base`, `index_base`, `index_current`, `index_month`, `auto_index`, `deposit_amount`, `deposit_type`, `deposit_date`, `end_date`, `end_reason`, `end_comment`, `created_at`, `updated_at` | property_id → properties; id : clé primaire |
| `recurring` | Modèles de récurrences (mensuelles ou ponctuelles) | `id`, `kind`, `label`, `category`, `origin`, `member`, `amount`, `cadence`, `day`, `auto`, `account_id`, `active`, `created_at`, `notes`, `allocations_json`, `source_transaction_id`, `once_date` | id : clé primaire |
| `transactions` | Opérations (recettes, dépenses, transferts internes) | `id`, `date`, `kind`, `label`, `origin`, `member`, `amount`, `notes`, `recurring_id`, `source_key`, `account_id`, `transfer_account_id`, `validated`, `imputation_month`, `next_month`, `pointage_status`, `pointage_milestone_id`, `pointed_at`, `import_batch_id`, `created_at` | recurring_id → recurring; id : clé primaire; source_key unique |
| `account_balance_milestones` | Table du modèle (à documenter) | `id`, `account_id`, `date`, `bank_balance`, `source`, `note`, `confirmed`, `confirmed_at`, `created_at`, `updated_at` | account_id → savings_accounts; id : clé primaire |
| `bank_import_batches` | Table du modèle (à documenter) | `id`, `account_id`, `filename`, `fingerprint`, `delimiter`, `mapping_json`, `status`, `lines_total`, `created_count`, `ignored_count`, `merged_count`, `transfer_count`, `recurrence_count`, `milestone_id`, `note`, `created_at`, `cancelled_at` | account_id → savings_accounts; id : clé primaire |
| `bank_import_items` | Table du modèle (à documenter) | `id`, `batch_id`, `transaction_id`, `action`, `previous_json`, `created_at` | batch_id → bank_import_batches; id : clé primaire |
| `bank_import_mappings` | Table du modèle (à documenter) | `account_id`, `mapping_json`, `delimiter`, `date_format`, `updated_at` | account_id → savings_accounts; account_id : clé primaire |
| `categorization_rules` | Table du modèle (à documenter) | `id`, `pattern`, `field`, `kind`, `category`, `member`, `origin`, `account_id`, `amount_min`, `amount_max`, `active`, `hits`, `created_at`, `updated_at` | id : clé primaire |
| `allocations` | Ventilation des opérations par nature | `id`, `transaction_id`, `category`, `amount` | transaction_id → transactions; id : clé primaire |
| `month_balances` | Montant sur compte au 1er de chaque mois | `id`, `year`, `month`, `opening_balance`, `updated_at` | id : clé primaire; unicité (year, month) |
| `app_settings` | Réglages clé/valeur de l’application | `key`, `value`, `updated_at` | key : clé primaire |
| `rent_payments` | Paiements de loyer par bien, bail et mois | `id`, `property_id`, `tenancy_id`, `period`, `due_date`, `expected_amount`, `amount`, `paid_date`, `method`, `note`, `created_at`, `updated_at` | property_id → properties; tenancy_id → property_tenancies; id : clé primaire; unicité (property_id, tenancy_id, period) |
| `rent_year_archives` | Archives annuelles des loyers | `id`, `property_id`, `year`, `tenancy_id`, `tenant_name`, `total_paid`, `total_expected`, `months_count`, `paid_months`, `unpaid_total`, `unpaid_months_json`, `periods_json`, `archived_at` | property_id → properties; tenancy_id → property_tenancies; id : clé primaire; unicité (property_id, year) |
| `member_social_events` | Parcours de vie des membres (scolarité, professionnel, projets) | `id`, `member_id`, `track`, `date`, `end_date`, `kind`, `title`, `employer`, `job_title`, `level`, `salary_gross`, `salary_net`, `note`, `created_at` | member_id → members; id : clé primaire |
| `member_languages` | Langues des membres et niveau CECRL | `id`, `member_id`, `language`, `cefr_level`, `certification`, `note`, `created_at` | member_id → members; id : clé primaire |
| `loans` | Emprunts et rentings financiers | `id`, `label`, `loan_type`, `financing_type`, `lender`, `loan_number`, `member_id`, `property_id`, `purpose`, `principal`, `interest_rate`, `duration_months`, `start_date`, `first_payment_date`, `payment_day`, `monthly_payment`, `residual_value`, `first_rent`, `vat_rate`, `insurance_monthly`, `file_fees`, `notes`, `active`, `created_at`, `updated_at` | member_id → members; property_id → properties; id : clé primaire |
| `loan_payments` | Versements et loyers de leasing | `id`, `loan_id`, `date`, `amount`, `capital_part`, `interest_part`, `insurance_part`, `fees_part`, `rent_part`, `method`, `note`, `created_at` | loan_id → loans; id : clé primaire |
| `household_projects` | Projets du ménage et des membres (budget, priorité, date cible, seuil de dépassement) | `id`, `label`, `category`, `member_id`, `objective`, `budget`, `spent`, `priority`, `start_date`, `target_date`, `overshoot_pct`, `status`, `notes`, `created_at`, `updated_at` | member_id → members; id : clé primaire |
| `project_steps` | Étapes et phases ordonnées d’un projet | `id`, `project_id`, `label`, `due_date`, `amount`, `done`, `note`, `position`, `created_at` | project_id → household_projects; id : clé primaire |
| `project_events` | Journal de suivi d’un projet (lancement, gel, reprise, réalisation, arrêt, réouverture) | `id`, `project_id`, `action`, `status`, `date`, `note`, `created_at` | project_id → household_projects; id : clé primaire |
| `project_links` | Éléments créés depuis un projet par l’automatisation (bien, emprunt, voyage, compte) | `id`, `project_id`, `kind`, `entity_id`, `label`, `created_at` | project_id → household_projects; id : clé primaire |
| `trips` | Voyages du ménage et des membres (destination, dates, budget, statut) | `id`, `label`, `destination`, `country`, `member_id`, `project_id`, `trip_type`, `start_date`, `end_date`, `budget`, `spent`, `travelers`, `transport`, `status`, `rating`, `notes`, `created_at`, `updated_at` | member_id → members; project_id → household_projects; id : clé primaire |
| `household_pets` | Animaux domestiques du foyer (espèce, nom, âge, photo, rattachement) | `id`, `name`, `species`, `breed`, `birth_date`, `sex`, `color`, `member_id`, `acquired_date`, `photo`, `photo_style`, `notes`, `active`, `created_at` | member_id → members; id : clé primaire |
| `health_practitioners` | Praticiens de la famille (médecin traitant, spécialistes, kinésithérapeute…) | `id`, `name`, `specialty`, `practice`, `phone`, `email`, `address`, `notes`, `active`, `created_at` | id : clé primaire |
| `health_records` | Ligne du temps médicale par membre (pathologies, traitements, hospitalisations, suivis) | `id`, `member_id`, `kind`, `title`, `start_date`, `end_date`, `status`, `practitioner_id`, `diagnosis`, `treatment`, `notes`, `created_at`, `updated_at` | member_id → members; practitioner_id → health_practitioners; id : clé primaire |
| `insurance_companies` | Compagnies d’assurance, courtiers et agences du ménage | `id`, `name`, `company_type`, `contact_name`, `phone`, `email`, `address`, `website`, `notes`, `active`, `created_at` | id : clé primaire |
| `insurance_policies` | Polices d’assurance du ménage ou d’un membre (prime, fréquence, couverture, statut) | `id`, `label`, `policy_type`, `policy_number`, `member_id`, `insurer_id`, `broker_id`, `holder_name`, `start_date`, `end_date`, `premium`, `frequency`, `payment_day`, `coverage`, `category`, `status`, `notes`, `active`, `created_at`, `updated_at` | member_id → members; insurer_id → insurance_companies; broker_id → insurance_companies; id : clé primaire |
| `insurance_policy_history` | Historique d’une police (avenants, renouvellements, sinistres, résiliation) | `id`, `policy_id`, `date`, `event`, `premium`, `note`, `created_at` | policy_id → insurance_policies; id : clé primaire |
| `leisure_activities` | Loisirs, abonnements et activités du ménage ou d’un membre (coût, lieu, budget) | `id`, `label`, `category`, `kind`, `member_id`, `provider`, `place`, `address`, `phone`, `website`, `start_date`, `end_date`, `cost`, `frequency`, `budget`, `category_expense`, `status`, `notes`, `active`, `created_at`, `updated_at` | member_id → members; id : clé primaire |
| `leisure_history` | Historique d’une activité (inscription, renouvellement, changement de tarif, fin) | `id`, `activity_id`, `date`, `event`, `amount`, `note`, `created_at` | activity_id → leisure_activities; id : clé primaire |
| `household_events` | Évènements de vie du foyer (arrivées, naissances, mariages, départs, décès…) | `id`, `date`, `kind`, `title`, `member_id`, `member_name`, `mood`, `note`, `created_at` | member_id → members; id : clé primaire |
<!-- AUTO:TABLES:END -->

### 7.2 Relations principales

- `members` 1—N `savings_accounts` (propriétaire) ; 1—N `properties` ; N—N via `property_owners` ; 1—N `loans`.
- `transactions` N—1 `recurring` ; 1—N `allocations` (cascade) ; N—1 `savings_accounts` (compte et compte destinataire d’un transfert).
- `properties` 1—N `property_tenancies` ; 1—N `rent_payments` ; 1—N `rent_year_archives` ; N—1 `members` (propriétaire historique).
- `loans` 1—N `loan_payments` (cascade) ; N—1 `members` ; N—1 `properties`.
- `month_balances` : clé unique `(year, month)`.
- `app_settings` : réglages clé/valeur (thème, palette, e-mail, modèles de courriers, période préparée, jour pivot, natures d’opération ajoutées `operation_categories`, configuration d’authentification).
- `transactions.source_key` : clé unique d’idempotence des occurrences récurrentes.

### 7.3 Migrations automatiques notables

- Colonne `validated` sur `transactions` (défaut `1` pour les opérations existantes et les créations manuelles).
- Colonnes `imputation_month` (mois budgétaire `AAAA-MM`, rempli automatiquement par les opérations de l’application et par des déclencheurs pour les insertions directes) et `next_month` (option « À imputer au mois suivant ») sur `transactions`. Le complément d’une valeur manquante se fait sur le mois calendaire (jour pivot 1) et ne réimpute jamais une opération déjà renseignée.
- Réglage `pivot_day` dans `app_settings` (jour de début du mois budgétaire, 1 par défaut). Sa modification ne déclenche **aucune** migration ni réimputation des opérations existantes.
- Réglage `operation_categories` dans `app_settings` : natures d’opération ajoutées par le gestionnaire (`{"income": [], "expense": []}`). Les natures par défaut et celles déjà utilisées sont fusionnées à la lecture, sans migration des données existantes.
- Colonnes `cadence` (`monthly` ou `once`, défaut `monthly`) et `once_date` (date unique `AAAA-MM-JJ`, vide pour un modèle mensuel) sur `recurring` : un modèle ponctuel ne produit qu’une occurrence à cette date.
- Colonnes `account_id`, `transfer_account_id` sur `transactions`.
- Colonnes `auto`, `account_id`, `notes`, `allocations_json`, `source_transaction_id` sur `recurring`.
- Colonnes étendues des biens, des comptes et des baux ajoutées par `ensure_column`.
- Positions initiales des membres et des comptes calculées une seule fois.
- Reconstruction de `transactions` pour étendre la contrainte `CHECK(kind IN ('income','expense','transfer'))`, avec contrôle du nombre de lignes avant/après.

## 8. API REST

Toutes les routes renvoient du JSON, sauf `/` et `/login` (HTML) et les redirections d’authentification. Les modifications exigent le jeton CSRF et un en-tête `Origin` autorisé lorsque celui-ci est présent.

### 8.1 Routes générées automatiquement

<!-- AUTO:ROUTES:START -->
#### Application et amorçage

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/` | `index` | Page unique de l’application (HTML) |
| `GET` | `/api/bootstrap` | `bootstrap` | Données initiales : années, membres, comptes, natures, mois en cours (selon le jour pivot), mois préparé, session |

#### Authentification et session

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/login` | `login_page` | Écran de connexion, de première configuration ou d’entrée en démo |
| `POST` | `/auth/setup` | `auth_setup` | Première configuration : code de sécurité du serveur + mot de passe (12 caractères min.). |
| `POST` | `/auth/login` | `auth_login` | Connexion par mot de passe |
| `POST` | `/auth/demande` | `auth_demande` | Demande d’espace déposée depuis l’écran de connexion. |
| `POST` | `/auth/demo` | `auth_demo` | Connexion de démonstration (« Ghest ») : consultation seule de la base fictive, sans mot de passe. |
| `POST` | `/auth/logout` | `auth_logout` | Déconnexion |
| `GET` | `/auth/google/start` | `auth_google_start` | Départ du flux Google : état + PKCE (S256), stockés dans la session. |
| `GET` | `/auth/google/callback` | `auth_google_callback` | Retour de Google : vérifie l’état, échange le code, contrôle l’adresse autorisée. |
| `PUT` | `/api/auth/google` | `update_auth_google` | Configure ou désactive la connexion Google |
| `PUT` | `/api/auth/password` | `update_auth_password` | Définit ou change le mot de passe de secours |

#### Tableau de bord et bilan

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/dashboard` | `dashboard_data` | Vue d’ensemble par période (année, semestre, trimestre, mois), avec l’avis et les conseils de l’assistant budget |
| `GET` | `/api/month-summary` | `month_summary` | Bilan du mois (entrées, dépenses, solde, comparaison, transferts, série annuelle) |
| `PUT` | `/api/month-opening` | `set_month_opening` | Définit ou modifie le montant sur compte d’un mois |

#### Opérations

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/transaction-options` | `transaction_options` | Natures et origines disponibles pour les filtres : sur l’année ou sur le mois choisi. |
| `GET` | `/api/transactions` | `list_transactions` | Liste les opérations (filtres année, mois, type, nature, origine) |
| `POST` | `/api/transactions` | `create_transaction` | Crée une opération ou un transfert interne |
| `PUT` | `/api/transactions/<int:transaction_id>/account` | `update_transaction_account` | Réaffecte le compte d’une opération |
| `PUT` | `/api/transactions/<int:transaction_id>` | `update_transaction` | Modifie une opération existante (correction ou ajustement). |
| `POST` | `/api/transactions/<int:transaction_id>/validate` | `validate_transaction` | Valide une opération récurrente en attente : elle est dès lors comptée dans les totaux. |
| `DELETE` | `/api/transactions/<int:transaction_id>` | `delete_transaction` | Supprime une opération et sa ventilation |
| `POST` | `/api/transactions/<int:transaction_id>/to-recurring` | `transaction_to_recurring` | Transforme une opération enregistrée en récurrence mensuelle automatique. |
| `POST` | `/api/transactions/<int:transaction_id>/pointage` | `transaction_pointage` | Pointer / dépointer une opération en un clic (liste et fiche). |
| `POST` | `/api/transactions/pointage/batch` | `transactions_pointage_batch` | Pointage / dépointage en lot d'une sélection d'opérations. |

#### Récurrences

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/recurring` | `list_recurring` | Liste les modèles récurrents |
| `POST` | `/api/recurring` | `create_recurring` | Crée un modèle récurrent |
| `PUT` | `/api/recurring/<int:recurring_id>` | `update_recurring` | Modifie un modèle récurrent (les occurrences existantes ne changent pas) |
| `DELETE` | `/api/recurring/<int:recurring_id>` | `delete_recurring` | Supprime un modèle récurrent (les occurrences restent) |
| `POST` | `/api/recurring/generate` | `generate_recurring` | Génère les occurrences d’un mois, d’un trimestre ou d’une année (confirmation des conflits) |
| `POST` | `/api/recurring/auto-run` | `recurring_auto_run` | Crée les occurrences « Auto » du mois demandé (idempotent) |
| `POST` | `/api/recurring/prepare-next-month` | `prepare_next_month` | Prépare le mois suivant : crée ses occurrences récurrentes « Auto », non validées. |

#### Membres et comptes

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/members/<int:member_id>/cv` | `member_cv` | Génère le CV du membre (sections classiques + Markdown) |
| `GET` | `/api/members` | `list_members` | Liste les membres actifs avec leur situation sociale et leur parcours |
| `GET` | `/api/social/reference` | `social_reference` | Salaires médians de référence (Belgique et Union européenne, Eurostat) |
| `POST` | `/api/social/reference/refresh` | `social_reference_refresh` | Actualise les salaires médians de référence depuis Eurostat |
| `POST` | `/api/social/salary-conversion` | `social_salary_conversion` | Assistant de calcul brut ↔ net (modèle belge simplifié) |
| `PUT` | `/api/members/order` | `reorder_members` | Enregistre l’ordre des membres |
| `POST` | `/api/members` | `create_member` | Crée un membre (identité et situation sociale) |
| `PUT` | `/api/members/<int:member_id>` | `update_member` | Modifie un membre (identité et situation sociale) |
| `POST` | `/api/members/<int:member_id>/social-events` | `create_social_event` | Ajoute une étape de parcours (formation, poste, projet) |
| `PUT` | `/api/member-social-events/<int:event_id>` | `update_social_event` | Modifie une étape de parcours |
| `DELETE` | `/api/member-social-events/<int:event_id>` | `delete_social_event` | Supprime une étape de parcours |
| `POST` | `/api/members/<int:member_id>/languages` | `create_member_language` | Ajoute une langue au membre (niveau CECRL) |
| `PUT` | `/api/member-languages/<int:language_id>` | `update_member_language` | Modifie une langue du membre |
| `DELETE` | `/api/member-languages/<int:language_id>` | `delete_member_language` | Supprime une langue du membre |
| `DELETE` | `/api/members/<int:member_id>` | `delete_member` | Archive un membre (et ses comptes, copropriétés) et laisse une trace dans les évènements du foyer |
| `GET` | `/api/pets` | `list_pets` | Liste les animaux domestiques du foyer (espèce, âge, photo, membre) |
| `POST` | `/api/pets` | `create_pet` | Ajoute un animal du foyer (espèce parmi la liste fermée) |
| `PUT` | `/api/pets/<int:pet_id>` | `update_pet` | Modifie un animal (identité, photo, rattachement) |
| `DELETE` | `/api/pets/<int:pet_id>` | `delete_pet` | Supprime un animal du foyer |
| `POST` | `/api/members/<int:member_id>/departure` | `member_departure` | Fait quitter un membre du foyer : archive ses comptes et conserve la trace de l’évènement. |
| `GET` | `/api/savings` | `list_savings` | Liste les comptes actifs |
| `PUT` | `/api/savings/operations` | `set_operations_accounts` | Désigne le ou les comptes courants utilisés pour les opérations du ménage. |
| `PUT` | `/api/savings/order` | `reorder_savings` | Enregistre l’ordre des comptes d’un propriétaire |
| `POST` | `/api/savings` | `create_savings` | Crée un compte |
| `PUT` | `/api/savings/<int:savings_id>` | `update_savings` | Modifie un compte |
| `DELETE` | `/api/savings/<int:savings_id>` | `delete_savings` | Archive un compte |
| `POST` | `/api/savings/<int:savings_id>/sync-balance` | `sync_savings_balance` | Synchronise, à la demande, le solde d’un compte courant des opérations. |
| `GET` | `/api/savings/<int:savings_id>/reconciliation` | `savings_reconciliation` | Point d’entrée API |
| `POST` | `/api/savings/<int:savings_id>/milestones` | `create_milestone` | Crée un élément |

#### Locations et rentes

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/properties/<int:property_id>/tenancies` | `get_property_tenancies` | Liste les baux d’un bien (locataire actuel et historique) |
| `PUT` | `/api/properties/<int:property_id>/tenancy` | `save_property_tenancy` | Enregistre ou modifie le locataire actuel et le bail |
| `POST` | `/api/properties/<int:property_id>/tenancy/exit` | `exit_property_tenancy` | Enregistre la sortie du locataire (passage à l’historique) |
| `GET` | `/api/rentals` | `list_rentals` | Liste les biens en location avec alertes et échéances |
| `GET` | `/api/properties/<int:property_id>/rent-payments` | `get_property_rent_payments` | Historique des paiements de loyer d’un bien |
| `POST` | `/api/properties/<int:property_id>/rent-payments` | `create_rent_payment` | Enregistre le paiement de loyer d’un mois |
| `PUT` | `/api/rent-payments/<int:payment_id>` | `update_rent_payment` | Modifie un paiement de loyer |
| `DELETE` | `/api/rent-payments/<int:payment_id>` | `delete_rent_payment` | Supprime un paiement de loyer |
| `POST` | `/api/properties/<int:property_id>/rent-archives` | `create_rent_archive` | Archive une année complète de loyers pour un bien (après vérification du gestionnaire). |
| `DELETE` | `/api/properties/<int:property_id>/rent-archives/<int:year>` | `delete_rent_archive` | Désarchive une année : le tableau des paiements redevient visible pour cette année. |
| `GET` | `/api/properties/<int:property_id>/letter` | `get_property_rental_letter` | Prépare un courrier de location (relance, mise en demeure, congé) |
| `POST` | `/api/properties/<int:property_id>/letter/send` | `send_property_rental_letter` | Envoie un courrier de location par e-mail au locataire |

#### Patrimoine et marché

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/properties` | `list_properties` | Liste les biens actifs avec leurs estimations |
| `POST` | `/api/properties` | `create_property` | Crée un bien |
| `PUT` | `/api/properties/<int:property_id>` | `update_property` | Modifie un bien |
| `DELETE` | `/api/properties/<int:property_id>` | `delete_property` | Archive un bien |
| `GET` | `/api/properties/<int:property_id>` | `get_property_detail` | Consulte un élément |
| `POST` | `/api/properties/<int:property_id>/documents` | `create_property_document` | Registre documents du bien : référence et lieu, aucun fichier hébergé. |
| `PUT` | `/api/properties/<int:property_id>/documents/<int:doc_id>` | `update_property_document` | Met à jour un élément |
| `DELETE` | `/api/properties/<int:property_id>/documents/<int:doc_id>` | `delete_property_document` | Supprime un élément |
| `POST` | `/api/properties/<int:property_id>/valuations` | `create_property_valuation` | Crée un élément |
| `POST` | `/api/geocode` | `geocode` | Géocode une adresse (OpenStreetMap / Nominatim) |
| `POST` | `/api/properties/market-estimate` | `market_estimate` | Calcule une estimation de marché indicative pour un bien |
| `GET` | `/api/market/status` | `market_status` | État et fraîcheur des données de marché Statbel |

#### Emprunts

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/loans` | `list_loans` | Liste les emprunts avec leur suivi (capital restant, progression) |
| `GET` | `/api/loans/<int:loan_id>` | `get_loan` | Détail d’un emprunt, échéancier et versements |
| `POST` | `/api/loans` | `create_loan` | Crée un emprunt (crédit ou renting financier) |
| `PUT` | `/api/loans/<int:loan_id>` | `update_loan` | Modifie un emprunt |
| `DELETE` | `/api/loans/<int:loan_id>` | `delete_loan` | Supprime un emprunt et ses versements |
| `POST` | `/api/loans/<int:loan_id>/payments` | `create_loan_payment` | Enregistre un versement ou un loyer de renting |
| `PUT` | `/api/loan-payments/<int:payment_id>` | `update_loan_payment` | Modifie un versement |
| `DELETE` | `/api/loan-payments/<int:payment_id>` | `delete_loan_payment` | Supprime un versement |

#### Projets du ménage et des membres

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/projects` | `list_projects` | Liste les projets du ménage et des membres (budget consommé, seuil de dépassement, adéquation) |
| `GET` | `/api/projects/<int:project_id>` | `get_project` | Détail d’un projet avec ses étapes et l’assistant d’adéquation |
| `POST` | `/api/projects` | `create_project` | Crée un projet (commun au foyer ou individuel), avec son budget et sa date cible |
| `PUT` | `/api/projects/<int:project_id>` | `update_project` | Modifie un projet |
| `DELETE` | `/api/projects/<int:project_id>` | `delete_project` | Supprime un projet et ses étapes |
| `POST` | `/api/projects/<int:project_id>/steps` | `create_project_step` | Ajoute une étape ou une phase au projet |
| `PUT` | `/api/project-steps/<int:step_id>` | `update_project_step` | Modifie une étape de projet (avancement, date, montant) |
| `DELETE` | `/api/project-steps/<int:step_id>` | `delete_project_step` | Supprime une étape de projet |
| `POST` | `/api/projects/<int:project_id>/status` | `set_project_status` | Fait avancer le suivi d’un projet : lancer, geler, reprendre, réaliser, arrêter (motif facultatif) ou rouvrir. |
| `POST` | `/api/projects/<int:project_id>/automate` | `automate_project` | Crée préremplie l’entité liée au projet (bien, emprunt, voyage ou compte d’épargne), à compléter ensuite. |

#### Voyages

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/trips` | `list_trips` | Liste les voyages du ménage et des membres (durée, budget, périmètre) |
| `POST` | `/api/trips` | `create_trip` | Crée un voyage |
| `PUT` | `/api/trips/<int:trip_id>` | `update_trip` | Modifie un voyage |
| `DELETE` | `/api/trips/<int:trip_id>` | `delete_trip` | Supprime un voyage |

#### Santé

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/health/practitioners` | `list_health_practitioners` | Liste les praticiens de la famille (spécialité, coordonnées, nombre d’entrées) |
| `POST` | `/api/health/practitioners` | `create_health_practitioner` | Ajoute un praticien à l’annuaire médical |
| `PUT` | `/api/health/practitioners/<int:practitioner_id>` | `update_health_practitioner` | Modifie un praticien |
| `DELETE` | `/api/health/practitioners/<int:practitioner_id>` | `delete_health_practitioner` | Retire un praticien de la liste ; les entrées du suivi le mentionnant sont conservées. |
| `GET` | `/api/health/records` | `list_health_records` | Ligne du temps médicale (filtre facultatif par membre), suivis en cours d’abord |
| `POST` | `/api/health/records` | `create_health_record` | Ajoute une entrée médicale (pathologie, maladie, traitement, hospitalisation, vaccination…) |
| `PUT` | `/api/health/records/<int:record_id>` | `update_health_record` | Modifie une entrée médicale |
| `DELETE` | `/api/health/records/<int:record_id>` | `delete_health_record` | Supprime une entrée médicale |

#### Assurances

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/insurance/companies` | `list_insurance_companies` | Liste les compagnies, courtiers et agences du ménage |
| `POST` | `/api/insurance/companies` | `create_insurance_company` | Ajoute une société d’assurance |
| `PUT` | `/api/insurance/companies/<int:company_id>` | `update_insurance_company` | Modifie une société d’assurance |
| `DELETE` | `/api/insurance/companies/<int:company_id>` | `delete_insurance_company` | Retire une société de l’annuaire ; les polices qui la référencent sont conservées. |
| `GET` | `/api/insurance/policies` | `list_insurance_policies` | Liste les polices avec équivalent mensuel, annuel et historique |
| `POST` | `/api/insurance/policies` | `create_insurance_policy` | Crée une police d’assurance (ménage ou membre) |
| `PUT` | `/api/insurance/policies/<int:policy_id>` | `update_insurance_policy` | Modifie une police d’assurance |
| `DELETE` | `/api/insurance/policies/<int:policy_id>` | `delete_insurance_policy` | Supprime une police et son historique |
| `POST` | `/api/insurance/policies/<int:policy_id>/history` | `create_insurance_history` | Ajoute un évènement à l’historique d’une police (avenant, renouvellement, sinistre…) |
| `PUT` | `/api/insurance/policy-history/<int:history_id>` | `update_insurance_history` | Modifie un évènement de l’historique d’une police |
| `DELETE` | `/api/insurance/policy-history/<int:history_id>` | `delete_insurance_history` | Supprime un évènement de l’historique d’une police |
| `GET` | `/api/insurance/overview` | `insurance_overview` | Vue « hélicoptère » : primes mensuelles par type et par membre, dépenses réellement enregistrées. |

#### Loisirs et activités

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/leisures` | `list_leisures` | Liste les activités et abonnements du ménage et des membres |
| `POST` | `/api/leisures` | `create_leisure` | Crée une activité ou un abonnement |
| `PUT` | `/api/leisures/<int:activity_id>` | `update_leisure` | Modifie une activité ou un abonnement |
| `DELETE` | `/api/leisures/<int:activity_id>` | `delete_leisure` | Supprime une activité et son historique |
| `POST` | `/api/leisures/<int:activity_id>/history` | `create_leisure_history` | Ajoute un évènement à l’historique d’une activité |
| `PUT` | `/api/leisure-history/<int:history_id>` | `update_leisure_history` | Modifie un évènement de l’historique d’une activité |
| `DELETE` | `/api/leisure-history/<int:history_id>` | `delete_leisure_history` | Supprime un évènement de l’historique d’une activité |
| `GET` | `/api/leisures/overview` | `leisure_overview` | Vue d’ensemble des loisirs : coût mensuel, budget annuel et dépenses réellement enregistrées. |

#### Vie du foyer

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/household-events` | `list_household_events` | Liste les évènements de vie du foyer (heureux, neutres, tristes) |
| `POST` | `/api/household-events` | `create_household_event` | Ajoute un évènement de vie du ménage |
| `PUT` | `/api/household-events/<int:event_id>` | `update_household_event` | Modifie un évènement de vie du ménage |
| `DELETE` | `/api/household-events/<int:event_id>` | `delete_household_event` | Supprime un évènement de vie du ménage |

#### Alertes système

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/alerts` | `list_alerts` | Alertes de l'état du foyer, mémoire et adoption appliquées (Lot 2). |

#### Import Excel

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `POST` | `/api/import/preview` | `import_preview` | Analyse un classeur Excel et produit l’aperçu d’import |
| `POST` | `/api/import/commit` | `import_commit` | Confirme l’import Excel (création des opérations) |

#### Indice santé

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/health-index/latest` | `health_index_latest` | Dernier indice santé Statbel (cache 7 jours) |

#### Paramètres et e-mail

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/settings` | `get_settings` | Lit les réglages (thème, palette, e-mail sans mot de passe, courriers, jour pivot, natures, connexion, sauvegarde) |
| `PUT` | `/api/settings` | `update_settings` | Met à jour les réglages (thème, palette, e-mail, courriers, jour pivot, natures, sauvegarde automatique) |
| `POST` | `/api/settings/categories` | `add_setting_category` | Ajoute une nature d’opération : doublons refusés, synonymes ou termes proches signalés. |
| `DELETE` | `/api/settings/categories` | `delete_setting_category` | Retire une nature ajoutée par le gestionnaire (les opérations existantes sont conservées). |
| `POST` | `/api/settings/email/test` | `test_settings_email` | Envoie un e-mail de test avec la configuration SMTP |

#### Sauvegarde et restauration

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/backup` | `backup_status` | État de la sauvegarde : réglages, copies présentes sur le serveur, dernier résultat. |
| `POST` | `/api/backup` | `backup_create_now` | Crée tout de suite une copie de la base dans le dossier de sauvegarde du serveur. |
| `GET` | `/api/backup/download` | `backup_download` | Télécharge sur le poste de travail une copie cohérente de la base (fichier .sqlite3). |
| `GET` | `/api/backup/<name>/download` | `backup_download_named` | Télécharge une copie déjà présente dans le dossier de sauvegarde du serveur. |
| `DELETE` | `/api/backup/<name>` | `backup_delete` | Retire une copie du dossier de sauvegarde (la base courante n’est pas modifiée). |
| `POST` | `/api/backup/restore` | `backup_restore` | Restaure la base depuis un fichier envoyé du poste ou une copie présente sur le serveur. |

#### Support et tickets

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/support/tickets` | `support_tickets` | Liste les tickets de l’espace courant, avec compteurs et métadonnées (natures, impacts, urgences, transitions) |
| `POST` | `/api/support/tickets` | `support_ticket_create` | Ouvre un ticket d’assistance (priorité calculée selon nature, impact et urgence) |
| `GET` | `/api/support/tickets/<int:ticket_id>` | `support_ticket_detail` | Fil d’un ticket de l’espace courant (les notes internes sont masquées) |
| `POST` | `/api/support/tickets/<int:ticket_id>/messages` | `support_ticket_message` | Ajoute une réponse du client au ticket |
| `POST` | `/api/support/tickets/<int:ticket_id>/statut` | `support_ticket_statut` | Fait évoluer le ticket selon les transitions autorisées au client (confirmer, rouvrir) |

#### Centre d’aide et journal des versions

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/api/nouveautes` | `nouveautes` | Journal des versions livrées (donnée d’éditeur, livrée avec le code). |
| `GET` | `/api/aide` | `aide_centre` | Centre d’aide du client : fiches, sommaire et texte de recherche. |

#### Administration des espaces

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/admin` | `admin_page` | Écran d’administration de l’éditeur (super-admin uniquement). |
| `POST` | `/api/admin/entrer-espace` | `admin_entrer_espace` | Le super-administrateur ouvre SON espace ménage (celui de son compte). |
| `GET` | `/api/admin/overview` | `admin_overview` | Tableau de bord de l’installation : espaces, comptes, demandes, tickets, facturation |
| `GET` | `/api/admin/sante` | `admin_sante` | Santé / monitoring de l'installation (super-admin uniquement). |
| `GET` | `/api/admin/sante/rapport.md` | `admin_sante_rapport` | Rapport technique daté, exportable (super-admin uniquement). |
| `GET` | `/api/admin/espaces` | `admin_espaces` | Liste les espaces clients avec abonnement, facturation et statistiques d’usage |
| `POST` | `/api/admin/espaces` | `admin_espace_creer` | Crée un espace client : base SQLite dédiée, sauvegardes et compte gestionnaire |
| `POST` | `/api/admin/espaces/<cle>/statut` | `admin_espace_statut` | Active ou suspend un espace (la suspension ferme toutes ses sessions) |
| `GET` | `/api/admin/espaces/<cle>/facturation` | `admin_espace_facturation` | Tuile d’abonnement : abonnement, tarifs, échéancier, paiements et relances. |
| `POST` | `/api/admin/espaces/<cle>/abonnement` | `admin_espace_abonnement` | Enregistre l’abonnement en une fois ; un montant modifié ouvre une période tarifaire. |
| `POST` | `/api/admin/espaces/<cle>/versements` | `admin_espace_versement` | Enregistre un paiement (date, montant, moyen, référence, note) en une fois. |
| `DELETE` | `/api/admin/espaces/<cle>/versements/<int:versement_id>` | `admin_espace_versement_supprimer` | Supprime un versement enregistré |
| `GET` | `/api/admin/espaces/<cle>/relance` | `admin_espace_relance` | Aperçu de la relance (JSON) — ou la lettre en PDF avec ?format=pdf. |
| `POST` | `/api/admin/espaces/<cle>/relances` | `admin_espace_relance_envoyer` | Enregistre la relance au journal (et l’envoie par e-mail si demandé). |
| `GET` | `/api/admin/parametres` | `admin_parametres` | Réglages de l’éditeur : coordonnées de l’expéditeur et serveur d’envoi des relances. |
| `PUT` | `/api/admin/parametres` | `admin_parametres_enregistrer` | Enregistre les coordonnées de l’expéditeur et le serveur SMTP des relances |
| `POST` | `/api/admin/parametres/email/test` | `admin_parametres_email_test` | Envoie un e-mail de test avec le serveur configuré pour les relances. |
| `GET` | `/api/admin/espaces/<cle>/exporter` | `admin_espace_exporter` | Télécharge la base d’un espace (copie cohérente) — à faire AVANT toute suppression. |
| `POST` | `/api/admin/espaces/<cle>/supprimer` | `admin_espace_supprimer` | Retire un espace : la base et ses sauvegardes sont archivées, pas effacées. |
| `GET` | `/api/admin/demandes` | `admin_demandes` | Liste les demandes d’espace reçues depuis l’écran de connexion |
| `POST` | `/api/admin/demandes/<int:demande_id>/decision` | `admin_demande_decision` | Accepte (création de l’espace et du compte) ou refuse une demande |
| `GET` | `/api/admin/comptes` | `admin_comptes` | Liste les comptes de l’annuaire (sans empreinte de mot de passe) |
| `POST` | `/api/admin/comptes` | `admin_compte_creer` | Crée un compte (gestionnaire rattaché à un espace ou super-admin) |
| `POST` | `/api/admin/comptes/<int:compte_id>/mot-de-passe` | `admin_compte_mot_de_passe` | Réinitialise un mot de passe et ferme les sessions du compte |
| `POST` | `/api/admin/comptes/<int:compte_id>/actif` | `admin_compte_actif` | Active ou désactive un compte |
| `POST` | `/api/admin/comptes/<int:compte_id>/sessions/revoquer` | `admin_compte_sessions` | Révoque toutes les sessions d’un compte |
| `DELETE` | `/api/admin/comptes/<int:compte_id>` | `admin_compte_supprimer` | Supprime un compte (le super-admin connecté ne peut pas se supprimer) |
| `GET` | `/api/admin/tickets` | `admin_tickets` | File d’assistance de l’éditeur (filtres à traiter, statut, espace ; tri par priorité) |
| `GET` | `/api/admin/tickets/<int:ticket_id>` | `admin_ticket_detail` | Détail d’un ticket, avec le contexte technique et les notes internes |
| `POST` | `/api/admin/tickets/<int:ticket_id>/messages` | `admin_ticket_message` | Répond au client ou ajoute une note interne (invisible du client) |
| `POST` | `/api/admin/tickets/<int:ticket_id>/statut` | `admin_ticket_statut` | Fait évoluer le ticket selon les transitions du support |

#### Autres routes

| Méthode | Chemin | Fonction | Rôle |
| --- | --- | --- | --- |
| `GET` | `/manifest.webmanifest` | `pwa_manifest` | Point d’entrée API |
| `GET` | `/sw.js` | `pwa_service_worker` | Point d’entrée API |
| `GET` | `/pwa/icons/<name>` | `pwa_icon` | Point d’entrée API |
| `GET` | `/offline` | `pwa_offline` | Point d’entrée API |
| `POST` | `/api/alerts/memory` | `set_alert_memory` | Mémoire d'une alerte : vu, reporter, écarter, ne plus signaler, réafficher. |
| `GET` | `/api/pilotage/alertes` | `pilotage_alertes` | Centre d'alertes : visibles et masquées, avec raison du masquage. |
| `GET` | `/api/pilotage/checklist` | `pilotage_checklist` | Checklist vivante du mois budgétaire, synchronisée à la lecture. |
| `POST` | `/api/pilotage/checklist` | `pilotage_checklist_create` | Point d’entrée API |
| `PUT` | `/api/pilotage/checklist/<int:item_id>` | `pilotage_checklist_update` | Point d’entrée API |
| `DELETE` | `/api/pilotage/checklist/<int:item_id>` | `pilotage_checklist_delete` | Point d’entrée API |
| `GET` | `/api/pilotage/calendrier` | `pilotage_calendrier` | Calendrier unifié des 60 prochains jours, fournisseurs déclarés. |
| `GET` | `/api/pilotage/tresorerie` | `pilotage_tresorerie` | Prévision de trésorerie 30/60/90 jours par compte, explicable. |
| `GET` | `/api/pilotage/recherche` | `pilotage_recherche` | Recherche globale v1, lecture seule, insensible aux accents. |
| `GET` | `/api/pilotage/engagements` | `pilotage_engagements` | Engagements récurrents unifiés, lecture seule, doublons signalés. |
| `GET` | `/api/pilotage/reglages` | `pilotage_reglages` | Point d’entrée API |
| `PUT` | `/api/pilotage/reglages` | `pilotage_reglages_update` | Point d’entrée API |
| `GET` | `/api/accounts/reconciliation` | `accounts_reconciliation` | Résumé de rapprochement de tous les comptes actifs + contrôles v1. |
| `PUT` | `/api/milestones/<int:milestone_id>` | `update_milestone` | Met à jour un élément |
| `DELETE` | `/api/milestones/<int:milestone_id>` | `delete_milestone` | Supprime un élément |
| `POST` | `/api/milestones/<int:milestone_id>/confirm` | `confirm_milestone` | Point d’entrée API |
| `POST` | `/api/milestones/<int:milestone_id>/reopen` | `reopen_milestone` | Réouverture d'un jalon confirmé, confirmation explicite exigée. |
| `GET` | `/api/categorization-rules` | `list_categorization_rules` | Liste les éléments |
| `POST` | `/api/categorization-rules` | `create_categorization_rule` | Crée un élément |
| `PUT` | `/api/categorization-rules/<int:rule_id>` | `update_categorization_rule` | Met à jour un élément |
| `DELETE` | `/api/categorization-rules/<int:rule_id>` | `delete_categorization_rule` | Supprime un élément |
| `POST` | `/api/bank-import/preview` | `bank_import_preview` | Aperçu d'import CSV : aucune écriture, propositions explicables. |
| `GET` | `/api/bank-import/batches` | `bank_import_batches` | Journal des imports : fichier, compte, compteurs, annulation. |
| `POST` | `/api/bank-import/commit` | `bank_import_commit` | Écriture de l'import validé : un lot journalisé, annulable en bloc. |
| `POST` | `/api/bank-import/batches/<int:batch_id>/cancel` | `bank_import_cancel` | Annule un lot d'import en bloc : créées supprimées, fusionnées restaurées. |
| `GET` | `/api/entretien/journal` | `entretien_journal` | Consultation filtrée du journal d'audit, isolée par foyer. |
| `GET` | `/api/entretien/journal/export.csv` | `entretien_journal_export` | Export CSV du journal (mêmes filtres). Lecture seule. |
| `GET` | `/api/entretien/export/manifeste` | `entretien_export_manifest` | Manifeste de l'export complet : versions, compteurs, exclusions. |
| `GET` | `/api/entretien/export` | `entretien_export_download` | Archive ZIP de l'export complet du foyer, sans secrets. |
| `POST` | `/api/entretien/restauration-test` | `entretien_restore_test` | Restauration de test : archive importée dans un foyer isolé. |
| `GET` | `/api/entretien/qualite` | `entretien_quality` | Constats qualité v1 (§8.4), écarts de rapprochement du cœur inclus. |
| `POST` | `/api/entretien/qualite/ignorer` | `entretien_quality_ignore` | Ignore un constat avec mémoire (clé + empreinte des données). |
| `GET` | `/api/patrimoine/net-worth` | `get_net_worth` | Consulte un élément |
| `POST` | `/api/patrimoine/net-worth/snapshots` | `create_net_worth_snapshot` | Instantané daté de l'actif net : historisé, jamais écrasé en silence. |
| `GET` | `/api/geo/provider` | `geo_provider` | Point d’entrée API |
| `POST` | `/api/geo/search` | `geo_search` | Autocomplétion d'adresse (action explicite ; bloquée en démo). |
| `GET` | `/api/geo-locations` | `list_geo_locations` | Liste les éléments |
| `PUT` | `/api/geo-locations` | `upsert_geo_location` | Localisation stockée d'une entité (membre, contact, voyage…). |
<!-- AUTO:ROUTES:END -->

### 8.2 Conventions de réponse

- **Succès** : objet ou tableau JSON, HTTP 200 (ou 201 pour une création).
- **Erreur** : `{"error": "..."}` avec HTTP 400/401/403/404/409/503.
- **Conflits de génération** : HTTP 409 avec `requires_confirmation: true` et `conflicts` (liste détaillée) ; renvoyer la requête avec `force: true` pour confirmer.
- **Listes** : filtrables par paramètres de requête (`year`, `month`, `kind`, `category`, `origin` pour les opérations ; `year`, `period`, `month`, `quarter`, `semester` pour le tableau de bord).

## 9. Sécurité applicative

| Mesure | Mise en œuvre |
| --- | --- |
| Mot de passe | Empreinte scrypt, longueur minimale 12 caractères, confirmation |
| Session | Cookie signé `HttpOnly`, `SameSite=Lax`, `Secure` en HTTPS ; clé `instance/secret_key` |
| CSRF | Jeton de session vérifié sur POST/PUT/PATCH/DELETE ; en-tête `X-Gesti-CSRF` ou champ `csrf_token` |
| Origine | Contrôle de l’en-tête `Origin` contre l’hôte, `GESTIMENAGE_BASE_URL` et `X-Forwarded-Host` (si proxy de confiance) |
| Limitation des tentatives | 10 échecs par adresse sur 15 minutes |
| Google OAuth | État anti-falsification, PKCE S256, vérification `email_verified`, liste blanche d’adresses |
| Invalidation des sessions | Version d’authentification incrémentée au changement de mot de passe ou de configuration Google |
| Validation des entrées | Bornes de montants, dates valides, listes fermées (types, statuts, natures), comptes autorisés |
| Échappement | Interface : `escapeHtml` sur toutes les données insérées ; PDF/HTML échappés |
| Secrets | Mots de passe SMTP non renvoyés par l’API ; clé de session fichier ou variable d’environnement |
| Transport | HTTPS recommandé (proxy inversé ou VPN) ; cookies sécurisés derrière HTTPS |
| Mode démo | Base fictive dédiée ouverte en SQLite `mode=ro`, garde HTTP refusant toute méthode autre que `GET` (hors `/auth/demo` et `/auth/logout`), session invitée uniquement, aucune route password/Google |
| Portraits (photos) | Image recadrée à 480 px dans le navigateur avant envoi ; le serveur n’accepte qu’une image en data URL (PNG, JPEG, WebP, GIF, SVG) de 900 000 caractères maximum ; aucune autre donnée n’est interprétée comme une image |
| Multi-clients : comptes | Empreinte **scrypt** (sel aléatoire) dans l’annuaire ; mot de passe de 12 caractères au moins ; e-mail unique insensible à la casse ; aucune empreinte renvoyée par l’API |
| Multi-clients : sessions | Jeton **révocable** enregistré dans l’annuaire, contrôlé à chaque requête avec le statut du compte et de l’espace ; suspension, désactivation, réinitialisation et changement de mot de passe révoquent les sessions |
| Multi-clients : isolement | Une base SQLite par espace (`instance/clients/<clé>.sqlite3`), clé de cookie **recontrôlée** à chaque requête ; la clé d’espace ne peut pas contenir de chemin ; console `/admin` et `/api/admin/*` réservées au `super-admin` (403 sinon) |
| Multi-clients : suppression | La suppression d’un espace **archive** la base et ses sauvegardes au lieu de les effacer et exige la recopie de la clé ; le super-admin connecté ne peut pas supprimer son propre compte |

## 10. Déploiement et exploitation

### 10.1 Démarrage local

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

Ouvrir http://127.0.0.1:5055. En production locale ou NAS : serveur WSGI **Waitress** (dépendance de `requirements.txt`), ou conteneur Docker fourni (`Dockerfile`, `docker-compose.yml`, `.dockerignore`).

### 10.2 Variables d’environnement

| Variable | Effet |
| --- | --- |
| `GESTIMENAGE_DB` | Chemin du fichier SQLite (utilisé par les tests) |
| `GESTIMENAGE_AUTH` | `off` pour désactiver la connexion (développement uniquement) |
| `GESTIMENAGE_SECRET_KEY` | Clé de signature de session (sinon `instance/secret_key`) |
| `GESTIMENAGE_SETUP_CODE` | Code de première configuration imposé |
| `GESTIMENAGE_BASE_URL` | URL publique (redirection Google, contrôle d’origine) |
| `GESTIMENAGE_SECURE_COOKIES` | `1` pour forcer le cookie `Secure` |
| `GESTIMENAGE_DEMO` | `1` pour démarrer l’instance de **démonstration** (base fictive, lecture seule, connexion invitée) |
| `GESTIMENAGE_DEMO_DB` | Chemin de la base de démonstration (défaut `instance/demo/gestimenage-demo.sqlite3`) ; `GESTIMENAGE_DB` est ignoré en mode démo |
| `GESTIMENAGE_PROD_URL` | URL de l’instance de production, proposée en lien discret sur l’écran de connexion de la démo (vide = aucun lien) |
| `GESTIMENAGE_DEMO_URL` | URL publique de la démo, proposée en lien « Découvrir GestiMénage » sur l’écran de connexion de l’instance réelle (vide = aucun lien ; ignorée en mode démo) |
| `GESTIMENAGE_ANNUAIRE` | Chemin de l’annuaire multi-clients (défaut `instance/annuaire.db`) ; sa présence active le mode multi-clients |
| `GESTIMENAGE_TICKETS` | Chemin de la base des tickets d’assistance (défaut `instance/tickets.db` dans le dossier des données) |
| `GESTIMENAGE_BACKUP_DIR` | Dossier des copies du serveur ; en multi-clients, chaque espace y a son sous-dossier (`<clé>/`) |

### 10.3 Données, caches et sauvegardes

- `instance/gestimenage.sqlite3` : base principale.
- `instance/demo/gestimenage-demo.sqlite3` : base fictive de la démonstration (reconstruite au démarrage, jamais la base réelle) — volume nommé `gestimenage-demo-data` (monté sur `/app/instance-demo`) en conteneur démo.
- `instance/secret_key` : clé de session.
- `instance/indice_sante_cache.json` : cache de l’indice santé (7 jours).
- `instance/marche_cache.json.gz` : cache des prix Statbel (30 jours).
- Les fichiers `instance/gestimenage.avant-*.bak` sont des sauvegardes antérieures.
- `instance/backups/` : copies créées par la fonctionnalité **Sauvegarde** (Paramètres, § 5.11.8) — `GESTIMENAGE_BACKUP_DIR` permet de les loger ailleurs. Comme le dossier est dans `instance/`, il est monté sur le NAS (`./instance:/app/instance`) et conservé avec les données ; la rétention (nombre de copies) s’applique à chaque nouvelle sauvegarde.
- Une sauvegarde consiste à copier le dossier `instance/` (application arrêtée ou copie cohérente de SQLite). La suppression de `secret_key` déconnecte tous les appareils.
- `instance/annuaire.db` : **annuaire multi-clients** (espaces, comptes, demandes, sessions, abonnements, versements). Sa présence suffit à passer en mode multi-clients ; le supprimer ramène l’application au mono-ménage (la base `instance/gestimenage.sqlite3` reste intacte).
- `instance/clients/<clé>.sqlite3` : **une base par espace client** — c’est le fichier que l’espace ouvre à chaque requête. `instance/clients/archives/<clé>-<horodatage>/` reçoit la base et les sauvegardes d’un espace supprimé.
- `instance/backups/<clé>/` : copies du serveur **de cet espace** (rétention, sauvegarde automatique et alerte propres à chaque espace).
- `instance/tickets.db` : file d’assistance (tickets, messages, notes internes, évènements) — commune à l’installation, hors des bases clients.
- `data/journal_versions.json` : journal des versions affiché dans **Nouveautés** (livré avec le code).
- `docs/AIDE-CLIENT.md` : contenu du **Centre d’aide** (converti en HTML à la demande).

### 10.4 Supervision

- `/api/bootstrap` expose l’état courant (année/mois, année préparée, comptes, membres, alertes locatives).
- `/api/market/status` indique la disponibilité et la fraîcheur des données de marché.
- Les erreurs d’intégration (Statbel, Nominatim, SMTP) renvoient un message explicite avec un code 503 ou un champ d’erreur, sans bloquer le reste de l’application.

## 11. Tests et traçabilité

Les tests unitaires et d’intégration sont dans `tests/test_app.py` (Flask `test_client` sur une base temporaire), `tests/test_docs.py` (synchronisation de ce document) et `tests/test_demo.py` (mode démo, exécuté dans un sous-processus par la sonde `tests/demo_probe.py` sur une base démo temporaire). Commande :

```powershell
.venv\Scripts\python -m unittest discover -s tests -v
```

Le catalogue complet des tests figure en **Annexe C**. Les tests de ce dépôt couvrent notamment : import Excel, ventilation et natures, périodes du tableau de bord, transferts internes (effet sur les totaux, débit/crédit des comptes, modification et suppression), comptes des opérations (désignation, compte par défaut, synchronisation du solde), natures d’opération (doublons, synonymes, forçage, retrait), jour pivot et mois en cours, opérations à valider (mois suivant, mois à venir, validation), récurrences (génération, conflits, auto-run, validation, préparation du mois suivant, cadence mensuelle ou ponctuelle), opérations (édition, compte, suppression, opérations futures), membres et comptes, patrimoine et estimation, locations (bail, indexation, paiement, statuts, prorata, tolérance, courriers, archives), emprunts et renting, sécurités (session, CSRF, OAuth, rate limiting). `tests/test_multiclient.py` installe un annuaire temporaire et couvre le multi-clients création d’espaces et de comptes, connexion par l’annuaire, isolation des bases entre deux espaces, clé de cookie forcée, espace suspendu, séparation administration / espace client, demande d’espace puis acceptation, réinitialisation et désactivation de compte, abonnement et versements, tickets client ↔ éditeur (priorité calculée, plafond de nature, note interne invisible du client, transitions), aide, nouveautés et sauvegardes par espace, ainsi que la **facturation** : échéancier et retard, affectation des paiements, périodes tarifaires lors d’un changement de montant, relances (texte, lettre PDF contrôlée objet par objet, journal, refus d’envoi sans SMTP) et accès réservé au super-admin.

## 12. Maintenance de ce document

### 12.1 Principe

Le document est **piloté par le code** pour tout ce qui est structurel :

- les **routes API**, **tables SQL**, **écrans**, **catégories par défaut**, **variables de courriers**, **catalogue des tests** et **constats chiffrés** sont extraits de `app.py`, `templates/index.html`, `static/js/app.js` et des fichiers de `tests/` ;
- les sections narratives (règles, glossaire, fonctionnalités) sont éditées à la main.

### 12.2 Procédure à chaque changement

1. Modifier le code.
2. Mettre à jour, si nécessaire, les sections narratives de `docs/ANALYSE-FONCTIONNELLE.md` (glossaire, règles, description d’écran).
3. Régénérer le document et le PDF :

```powershell
.venv\Scripts\python tools\generer_analyse.py
```

4. Vérifier la synchronisation :

```powershell
.venv\Scripts\python tools\generer_analyse.py --check
.venv\Scripts\python -m unittest discover -s tests
```

### 12.3 Blocs automatiques

Le générateur remplace uniquement le contenu situé entre les marqueurs `<!-- AUTO:<NOM>:START -->` et `<!-- AUTO:<NOM>:END -->`. Ne pas supprimer ces marqueurs. Un nouveau bloc peut être ajouté en déclarant son nom dans le générateur.

### 12.4 Dépendances

Le générateur PDF utilise `reportlab` (voir `requirements-docs.txt`), nécessaire uniquement pour produire le PDF, pas pour exécuter l’application.

## 13. Journal des évolutions

| Date | Évolution | Impact fonctionnel |
| --- | --- | --- |
| 2026-12-23 | Analyse fonctionnelle versionnée | Création de ce document Markdown/PDF et du générateur automatique (`tools/generer_analyse.py`, `tests/test_docs.py`). |
| 2026-12-23 | Occurrences récurrentes à valider | Un mois vide ou un mois préparé reçoit ses occurrences « Auto » en statut « À valider », exclues des totaux jusqu’à confirmation (✓). |
| 2026-12-23 | Modification des opérations | Chaque recette, dépense ou transfert peut être corrigé après enregistrement (bouton ✎, `PUT /api/transactions/<id>`). |
| 2026-12-23 | Préparer le mois suivant | Bouton dédié (Opérations, Récurrences) créant les occurrences « Auto » du mois suivant, non validées, et rendant ce mois consultable. |
| 2026-12-23 | Choix de l’année dans Opérations | Sélecteur d’année ajouté à l’en-tête du bilan du mois, synchronisé avec la barre supérieure : bilan, liste et filtres des opérations suivent l’année choisie. |
| 2026-12-23 | Opérations dans le futur | Une opération peut être datée dans un mois ou une année future ; elle est enregistrée, comptée dans son mois, et l’écran bascule sur cette période. Les mois et années futurs sont consultables ; la génération des récurrences reste bornée. |
| 2026-12-23 | Récurrences ponctuelles (date unique) | Le formulaire de récurrence propose une cadence **Chaque mois** (défaut) ou **Ponctuelle (date unique)** (ex. prime de fin d’année). Un modèle ponctuel n’est généré qu’une fois, à sa date exacte, et n’apparaît que le mois correspondant dans la génération manuelle, automatique ou la préparation du mois suivant. |
| 2026-12-23 | Dates pivots et imputation au mois suivant | Paramètres › Dates pivots permet de choisir le jour qui commence le mois budgétaire (ex. le 25, jour du salaire) ; le formulaire d’opération propose l’option « À imputer au mois suivant » (décochée par défaut). Tous les totaux, bilans et listes utilisent le mois d’imputation. |
| 2026-12-23 | Aucune migration rétroactive du jour pivot | Les opérations existantes conservent leur mois d’imputation : un changement de jour pivot ne s’applique qu’aux opérations créées ou modifiées ensuite. |
| 2026-12-23 | Gestion des natures d’opération | Paramètres › Natures d’opération liste les natures existantes (défaut, utilisées, ajoutées) et permet d’en ajouter ou d’en retirer. Doublons refusés ; synonymes (Salaire/Revenu…) et termes proches signalés par une alerte que l’utilisateur peut forcer. |
| 2026-12-23 | Synchronisation du solde d’un compte des opérations | Une petite option ⟳ sur la ligne d’un compte courant désigné « Opérations du ménage » remplace son solde par le solde du mois en cours calculé dans Opérations (action manuelle, jamais automatique). Grise et refusée dès que plusieurs comptes portent les opérations du ménage. |
| 2026-12-23 | Mois en cours selon le jour pivot | Le mois en cours tient compte du jour pivot : du 1er au jour précédent le pivot, c’est le mois calendaire ; à partir du pivot, c’est le mois suivant (le 25 décembre 2026 → janvier 2027). Mois par défaut, mois courant du bilan, borne des mois futurs, récurrences, préparation du mois suivant et synchronisation du solde suivent cette notion. Aucune donnée n’est modifiée en base. |
| 2026-12-23 | Transferts : débit et crédit des comptes | Enregistrer un transfert débite le compte source et crédite le compte destinataire du montant ; modifier, convertir en recette/dépense ou supprimer le transfert rétablit les soldes. Un transfert à valider n’a d’effet qu’à sa validation. Aucune migration rétroactive des transferts existants. |
| 2026-12-23 | Montant imputé au mois suivant à valider | Une opération dont la case « À imputer au mois suivant » est cochée ou dont le mois d’imputation est postérieur au mois en cours — recette, dépense ou transfert — est créée en statut « À valider » (badge et bouton ✓) et n’entre dans les totaux, et pour un transfert ne bouge les soldes, qu’après confirmation par l’utilisateur. |
| 2026-12-23 | Renting : premier loyer et TVA | Pour un renting (véhicule), ajout du **premier loyer** (hors TVA, facultatif) et du **taux de TVA** (21 % proposé). Les montants (montant à financer, premier loyer, valeur de rachat, loyer) sont hors TVA ; le loyer est proposé HTVA et TVAC pour information. L’échéancier commence par le 1er loyer et affiche, avec TVA, les colonnes TVA et Loyer TVAC. |
| 2026-12-24 | Renting : premier loyer hors capital | Le premier loyer d’un renting est **hors capital** : c’est un apport versé avant les loyers, qui n’amortit rien (intérêts et capital à zéro, capital restant inchangé). Les loyers mensuels couvrent donc la totalité du capital engagé sur `durée − 1` échéances ; un versement du premier loyer est enregistré comme part « premier loyer (apport) » et ne réduit pas le capital restant dû. Un renting avec premier loyer doit durer au moins 2 mois. |
| 2026-12-24 | Renting : taux annuel déduit du loyer (formule TAUX) | Le taux annuel d’un renting est déduit du loyer mensuel par la formule TAUX d’Excel : `=TAUX(nb de loyers; loyer; montant à financer; −valeur de rachat) × 12`. C’est ce taux qui répartit chaque échéance : `intérêts = capital restant × taux mensuel` (décroissants) et `capital = loyer − intérêts` (croissant). Le champ « Taux annuel » affiche le taux déduit dès qu’un loyer est saisi ; un loyer insuffisant (ne couvrant pas le capital au taux 0 %) est refusé. L’aperçu, la fiche et l’échéancier affichent le taux déduit et l’évolution du 1er au dernier loyer. |
| 2026-12-24 | Situation sociale des membres | Nouvelle **situation sociale** par membre dans Mon ménage : statut social (salarié, indépendant, fonctionnaire, retraité, chômeur, étudiant, maladie, autre) qui pilote les champs affichés, activité (employeur, secteur, fonction, régime, ancienneté), études (niveau, domaine, établissement, fin prévue, objectifs), salaire **mensuel** brut et net, **13e mois** et **pécule de vacances** en % d’un salaire mensuel, autres primes annuelles, **chèques repas** (valeur, jours, part patronale). **Vue mensuelle** (primes lissées sur 12 mois) et **projection annuelle**. **Comparaison** du salaire brut aux salaires médians **belge** et **européen** (Eurostat, appel API avec cache et repli intégré). **Assistant de calcul brut ↔ net** (modèle belge simplifié, API locale). **Parcours de carrière** (étapes datées) avec **évolution** du salaire. Synthèse des revenus déclarés du foyer. |
| 2026-12-24 | Parcours scolaire, langues, projets et CV génératif | La fiche membre gagne un onglet **Parcours & langues** : **parcours scolaire** (période, établissement, diplôme, niveau d’études, mention), **parcours professionnel** en postes datés (société, fonction, missions, salaire), **projets majeurs** et **langues** avec le **niveau CECRL** (langue maternelle, C2 à A1) et la certification. Chaque étape porte une piste (scolarité, professionnel, projet) et une période (début, fin). Contact du membre (ville, téléphone, e-mail) pour le CV. Nouvel onglet **CV** : **CV génératif** (profil, expérience professionnelle, formation, langues, compétences, projets) produit à partir de la fiche, imprimable / PDF, copiable ou téléchargeable en Markdown ; le bouton **CV** de la ligne du membre l’ouvre directement. La situation actuelle complète l’expérience si aucun poste n’est en cours. |
| 2026-12-24 | Projets du ménage et des membres | Nouvel écran **Projets**, dans le panneau de gauche **sous Emprunts** (séparé par un trait) : projets **communs au foyer** ou **individuels**, type d’activité suggéré mais **ouvert** (sport, artistique, voyage, célébration religieuse, achat immobilier en Belgique ou à l’étranger, véhicule, professionnel, privé…), objectif, **priorité**, **budget prévu et dépensé**, **date cible**, **seuil de dépassement (%)**, **étapes** ordonnées et cochables. **Assistant d’adéquation** comparant l’effort mensuel au revenu net du ménage ou du membre (Très confortable / Confortable / Tendu / Risqué / Échéance dépassée / Budget couvert). Vue générale (statistiques, recherche, filtres par périmètre) et fiche détaillée ; suppression en cascade des étapes ; aucune migration rétroactive. |
| 2026-12-24 | Projets : périmètre, suivi et automatisations ; option Voyages ; options des sections | **Filtre de périmètre** dans Projets (tout le ménage, commun, membre). **Suivi d’un projet** : Lancer, Geler (freeze) pour reprise ultérieure, Reprendre, Réalisé, Arrêter avec **motif facultatif**, Rouvrir — statuts À l’étude, En cours, En pause, Réalisé, Arrêté ; dates clés et **journal de suivi** (`project_events`). **Automatisation** d’un projet : création préremplie du **bien au patrimoine** (achat immobilier), de l’**emprunt du véhicule**, du **voyage** ou du **compte d’épargne dédié**, rattachés au projet (`project_links`). Nouvel écran **Voyages** (option facultative) : historique, KPI, recherche, filtre de périmètre, budget, durée, note. **Paramètres › Options des sections** : activer ou masquer **Emprunts**, **Projets**, **Voyages** dans le menu latéral. |
| 2026-12-24 | Voyage = projet : financement, synchronisation et souvenirs | Chaque **voyage est d’office un projet** : création automatique du projet lié (catégorie « Voyage », même budget, dépensé, dates, périmètre, note) et **synchronisation bidirectionnelle** (budget, dépensé, dates, nom, périmètre, statut : Projet ↔ À l’étude, En cours ↔ En cours, Terminé ↔ Réalisé, Annulé ↔ Arrêté). L’aspect **budgétaire et la couverture** se consultent dans **Projets** (la carte voyage renvoie vers le projet) ; le **suivi** se fait dans **Voyages**. **Analyse de financement** du voyage : les fonds des comptes du périmètre (foyer ou membre) permettent-ils le voyage (épargne mobilisable, comptes à délai, comptes gelés, effort mensuel). Un voyage **Terminé** ou **Annulé** devient un **souvenir** (badge, sans analyse de financement). Suppression liée voyage ↔ projet. |
| 2026-12-24 | **Mode démo public en lecture seule** | Instance séparée (`GESTIMENAGE_DEMO=1`, base fictive dédiée `instance/demo/`, `GESTIMENAGE_DB` ignoré, refus de démarrer sur la base réelle) destinée aux prospects (portail gestimenage.ljinformatic.be). Jeu de données fictif complet reconstruit au démarrage et à chaque changement de jour (`demo_data.py`) : 4 membres, 13 comptes, 3 biens avec baux et loyers, 4 emprunts dont un renting, 24 mois d’opérations, 12 récurrences, 10 projets et 5 voyages, opérations à valider sur le mois en cours. **Entrée invitée** sans mot de passe (`POST /auth/demo`, écran `/login` dédié, session `method="demo"`). **Trois verrous** : garde HTTP refusant toute méthode autre que GET/HEAD/OPTIONS (403 `demo_readonly` sur `/api/…`), SQLite ouvert en `mode=ro`, session invitée exigée (une session mot de passe ou Google est refusée). Interface : bandeau permanent « MODE DÉMO — base fictive en lecture seule », mention « Ghest(démo) · Consultation seule », boutons de création désactivés, `api()` qui court-circuite toute écriture par un message clair ; options des sections et thème essayables localement sans enregistrement. Tous les écrans restent consultables, toutes sections activées. Service `gestimenage-demo` (port 5056) ajouté à `docker-compose.yml`, `demo_data.py` copié dans l’image. L’écran de démo renvoie vers l’instance de production (`GESTIMENAGE_PROD_URL`) pour la connexion gestionnaire normale. |
| 2026-12-24 | **Portraits des membres, arbre de la famille et animaux du foyer** | Chaque membre peut avoir un **portrait** (photo choisie depuis un PC, une tablette ou un GSM, recadrée à 480 px dans le navigateur, stockée dans la base) affiché en **Photo** ou en **Dessin animé** (filtre SVG appliqué à l’affichage, réversible). Les initiales remplacent la photo si elle est absente. **Arbre de la famille** dans Mon ménage : parents en haut, enfants en dessous, animaux au pied de l’arbre, avec portrait, place et âge ; un clic ouvre la fiche. **Animaux domestiques du foyer** (nouvelle table `household_pets`) : chien, chat, lapin, hamster, cochon d’Inde, perroquet, perruche, tortue terrestre — nom, race, sexe, dates, robe, membre rattaché, photo et notes ; CRUD complet (`/api/pets`). |
| 2026-12-24 | **Assurances : compagnies, polices, historique et vue « hélicoptère »** | Nouvel écran **Assurances** (option latérale activée par défaut). **Annuaire des compagnies** (`insurance_companies`) : assureur, courtier, agence, bancassurance, comparateur — contact, téléphone, e-mail, adresse, site, notes. **Polices** (`insurance_policies`) du ménage ou d’un membre : 17 types classiques (assurance vie, décès, incendie, habitation, perte de salaire, garantie de revenu, assurance groupe, assurance complémentaire hospitalisation, voiture, assistance mobilité, assistance juridique, protection juridique, voyage, animaux, scolaire, épargne-pension, autre), numéro, souscripteur, assureur, courtier, **prime** et **fréquence**, jour de paiement, statut, dates, **garanties principales**, nature d’opération liée. **Équivalent mensuel et annuel** calculés selon la fréquence. **Historique par police** (`insurance_policy_history`) : souscription, avenant, renouvellement, revalorisation, changement de bénéficiaire, résiliation, sinistre. **Vue hélicoptère** (`GET /api/insurance/overview`) : primes par type et par membre, comparaison aux dépenses de l’année ventilées par nature (la nature « Assurances » est mise en évidence). |
| 2026-12-24 | **Loisirs & activités : abonnements, cartes, cours et historique** | Nouvel écran **Loisirs & activités** (option latérale activée par défaut) : catégories Sport, Arts, Cinéma, Danse, Activité extra-scolaire, Abonnement, Autre ; formules Abonnement, Carte de fidélité, Cours, Stage, Entrée libre, Autre ; coût et fréquence, budget consacré, lieu, adresse, téléphone, site, organisme, nature d’opération liée, statut, dates. **Historique par activité** (`leisure_history`) : inscription, renouvellement, changement de formule ou de tarif, interruption, reprise, fin. **Lien avec les dépenses** (`GET /api/leisures/overview`) : coût mensuel et annuel, budget, dépenses de l’année dans les natures « Loisirs » et « Activités », répartition par catégorie et par membre. |
| 2026-12-24 | **Menu latéral regroupé, Comptes dédiés, arbre repliable et vie du foyer** | **Menu latéral** réorganisé en **quatre familles** (BUDGET DU FOYER · FOYER & PATRIMOINE · PROTECTION & SANTÉ · PROJETS & LOISIRS) et **Paramètres descendu au fond**, séparé par un **trait linéaire** ; le titre d’une famille disparaît lorsque toutes ses sections sont masquées. **Écran « Comptes » dédié** : le panneau des comptes quitte Mon ménage pour sa propre vue, le bouton **Comptes** de chaque membre y mène directement. **Arbre de la famille replié par défaut**, affiché ou masqué par le bouton « Afficher / Replier l’arbre » pour étendre ou dégager la page. **Vie du foyer** : panneau des **évènements de vie** (`household_events` — arrivée, naissance, adoption, mariage, déménagement, départ, décès, séparation, autre) avec ton **heureux / neutre / triste**, et **départ d’un membre** (date, motif, note) qui archive ses comptes et consigne automatiquement l’évènement ; un archivage simple laisse aussi une trace. |
| 2026-12-24 | **Option Santé : praticiens et ligne du temps médicale** | Nouvel écran **Santé** (option latérale activée par défaut, réglable dans Paramètres › Options des sections). **Annuaire des praticiens de la famille** (`health_practitioners`) : médecin traitant, généraliste, spécialiste, pédiatre, kinésithérapeute, dentiste… avec spécialité, lieu, téléphone, e-mail, adresse, notes. **Ligne du temps médicale par membre** (`health_records`) : type (pathologie, maladie, traitement, hospitalisation, chirurgie, vaccination, allergie, suivi, autre), intitulé, dates de début et de fin, statut (en cours / terminé), praticien, diagnostic, traitement suivi, notes ; suivis en cours d’abord. **Fiche médicale du membre** : synthèse pathologies et antécédents, traitements suivis, allergies, praticiens impliqués. Accès direct depuis le bouton **Santé** de chaque membre. Les animaux ne sont pas concernés. |
| 2026-12-25 | **Vue d’ensemble par défaut sur le mois en cours et assistant budget** | La Vue d’ensemble s’ouvre sur le **mois en cours** (jour pivot compris) au lieu de l’année. Nouvelle tuile **Avis & conseil** alimentée par `GET /api/dashboard` (`advice`) : répartition des recettes et des dépenses introduites, tendances mois − 1, mois − 2 et année, observations classées par ton (`positive`, `watch`, `info`), et sur la période **Année** des statistiques de budget (mois suivis, mois manquants, moyenne, mois difficiles, meilleur et pire mois, trois principales natures de dépense, montants non classés, opérations à valider). Aucune donnée modifiée. |
| 2026-12-25 | **Alertes système calculées et boîte à outils** | Cloche **Alertes** dans la barre supérieure (`GET /api/alerts`) : loyers non enregistrés, absence de compte des opérations, liquidité faible, dette élevée ou mensualités lourdes, déficit du dernier mois renseigné, opérations à valider, dépenses « À classer », échéances d’emprunt non enregistrées, polices d’assurance échues, montant sur compte non saisi. Alertes **calculées à la demande**, jamais stockées : elles disparaissent d’elles-mêmes dès que la situation est réglée (pas de « marquer comme lu »), chacune avec gravité (urgent, attention, information) et lien vers l’écran concerné. **Boîte à outils** dans la barre supérieure : calculatrice, calcul de dates, projection d’épargne, pourcentage de variation et notes rapides, en **fenêtres flottantes** mémorisées, sans aucun appel réseau. |
| 2026-12-26 | **Sauvegarde et restauration de la base (Paramètres)** | Nouvelle section **Sauvegarde de la base de données** dans les Paramètres. **Copie sur le poste de travail** (téléchargement d’une copie cohérente `gestimenage-AAAA-MM-JJ-HHMMSS.sqlite3`, `GET /api/backup/download`). **Copies sur le serveur** dans `instance/backups/` (`POST /api/backup`, `GET /api/backup`, `DELETE /api/backup/<nom>`, `GET /api/backup/<nom>/download`), chacune relue et contrôlée après création. **Sauvegarde automatique** avec fréquence au choix (jour, semaine, mois) et nombre de copies conservées (1–30) : vérifiée au fil des requêtes, au plus toutes les 5 minutes, sans tâche planifiée. **Restauration** depuis un fichier du poste ou une copie du serveur (`POST /api/backup/restore`) : contrôle d’intégrité et des tables, copie de sécurité `avant-restauration` créée d’abord, remplacement atomique de la base, migrations réappliquées ; un fichier invalide est refusé sans toucher à la base. **Alerte système** `sauvegarde` en cas d’échec, de retard ou d’absence de copie. Réglages `backup` dans `/api/settings` (`auto`, `frequency`, `keep`). Tout est désactivé en mode démo. |
| 2026-12-26 | **Multi-clients : un espace et une base par client** | L’installation peut servir plusieurs clients. Un **annuaire** (`instance/annuaire.db`) tient les espaces, les comptes (rôles `super-admin` et `gestionnaire`), les demandes, les sessions révocables, les abonnements et les versements ; chaque espace ouvre **sa propre base** (`instance/clients/<clé>.sqlite3`) et son propre dossier de sauvegardes. Le mode s’active dès que l’annuaire existe : sans annuaire, l’application reste le mono-ménage historique. La clé de l’espace est portée par la session et **recontrôlée à chaque requête** ; un espace suspendu, un compte désactivé ou un mot de passe réinitialisé ferment les sessions. Un **gestionnaire** n’accède qu’à son espace ; l’administration lui est refusée. Depuis l’écran de connexion, un visiteur peut **demander un espace** (aucun accès n’est créé avant l’acceptation). |
| 2026-12-26 | **Administration de l’installation (console super-admin)** | Écran `/admin` en sept onglets : tableau de bord, demandes, espaces, comptes, tickets, facturation, nouveautés. Création d’un espace (clé, nom, compte gestionnaire, mot de passe provisoire), suspension/réactivation avec révocation des sessions, abonnement et versements, export d’une copie de la base, **suppression archivée** après recopie de la clé. Gestion des comptes : création, réinitialisation du mot de passe, activation, révocation des sessions, suppression (le super-admin connecté ne peut pas se supprimer). Le super-admin ouvre son propre espace ménage d’un clic. |
| 2026-12-26 | **Support : tickets d’assistance client ↔ éditeur** | Onglet **Support** côté client, onglet **Tickets** côté administration : ouverture d’un ticket (nature, sujet, description, impact, urgence) avec **priorité calculée** (matrice impact × urgence, plafond par nature) et référence `GM-AAAA-NNNN`, fil de messages, **notes internes** invisibles du client (filtrées par l’API), transitions de statut propres à chaque rôle, relance automatique quand le client répond à un ticket « en attente de vous », compteurs de non-lus. Un ticket n’est lisible que par son espace (404 sinon). |
| 2026-12-26 | **Centre d’aide intégré** | Onglet **Aide** : le fichier `docs/AIDE-CLIENT.md` est converti en HTML et présenté en fiches regroupées par thèmes, avec sommaire et recherche. Le Markdown est la source unique du contenu. |
| 2026-12-26 | **Nouveautés : journal des versions** | Onglet **Nouveautés** : `data/journal_versions.json` livré avec le code, trié par version **numérique** décroissante, avec type de version et listes nouveautés / améliorations / correctifs. Le journal est contrôlé par un test de cohérence et ne peut jamais empêcher l’application de démarrer. |
| 2026-12-26 | Menu latéral : groupe **Aide & Support** | Cinquième groupe du menu de gauche, en fin de liste avant **Paramètres** : Aide, Nouveautés, Support (badge de tickets non lus). |
| 2026-12-26 | **Facturation : tuile Abonnement complète, échéancier et historique des paiements** | L’onglet **Facturation** de l’administration présente une **tuile par espace client** : abonnement saisi **en une fois** (formule, montant, cycle mensuel / trimestriel / semestriel / annuel, début, prochaine échéance, statut, mode de paiement, communication, notes), **échéancier** calculé depuis le début de l’abonnement, et **historique des paiements** (date, montant, moyen, référence, note). **Modifier le montant d’un abonnement en cours** ouvre une nouvelle **période tarifaire** à la date d’effet choisie : les échéances passées gardent leur montant et le retard déjà constaté n’est pas réécrit. Les paiements sont affectés à la dette la plus ancienne, ce qui donne le dû, le retard et la prochaine échéance. Le revenu mensuel tient compte du cycle. |
| 2026-12-26 | **Relances : e-mail type ou lettre PDF, et journal des relances** | Dès qu’une échéance est en retard, trois niveaux sont proposés — **relance amiable**, **rappel ferme**, **mise en demeure** — avec un niveau suggéré qui monte à chaque relance adressée. Le texte est **calculé** depuis l’échéancier (montant dû, échéances et jours de retard, mode de paiement, IBAN, date limite) et reste modifiable. Envoi par **lettre PDF** (A4, sans dépendance externe), par la messagerie du poste (`mailto:`) ou **directement par SMTP** avec les coordonnées de l’expéditeur saisies dans l’administration (le mot de passe SMTP n’est jamais renvoyé). Chaque relance est notée au journal de l’espace (date, niveau, support, destinataire, montant). |
| 2026-12-26 | **Panneau latéral allégé : familles repliables** | Chaque légende de famille du menu de gauche devient un **bouton** : un clic la replie ou la déplie (chevron et `aria-expanded`), l’état est **mémorisé dans le navigateur**. Au premier affichage, seule la famille de l’écran en cours est ouverte. Un bouton **« Tout replier / Tout déplier »** agit sur les cinq familles. Un changement d’écran venu d’un lien (alerte, raccourci) **ouvre la famille concernée**, et la légende de la famille active reste mise en évidence lorsqu’elle est repliée. Préférence d’affichage pure : ni données, ni droits, ni options des sections touchés. |

## Annexe A — Variables des courriers de location

Variables reconnues dans les modèles de courriers (substitution automatique lors de la génération) :

<!-- AUTO:VARIABLES:START -->
| Variable | Signification | Utilisée dans |
| --- | --- | --- |
| `{bailleur}` | Nom du ou des propriétaires (bailleur) | Relance, Mise en demeure, Congé — Vente, Congé — Travaux |
| `{signature}` | Signature en bas de courrier (propriétaires) | Relance, Mise en demeure, Congé — Vente, Congé — Travaux |
| `{bien}` | Désignation du bien | Relance, Mise en demeure, Congé — Vente, Congé — Travaux |
| `{adresse}` | Adresse du bien | — |
| `{adresse_ligne}` | « — adresse du bien » (vide si pas d’adresse) | Relance, Mise en demeure, Congé — Vente, Congé — Travaux |
| `{adresse_locataire}` | Adresse du logement (ou [Adresse du logement]) | Relance, Mise en demeure, Congé — Vente, Congé — Travaux |
| `{locataire}` | Prénom et nom du locataire | Relance, Mise en demeure, Congé — Vente, Congé — Travaux |
| `{date_lettre}` | Date du jour (ex. 19 décembre 2026) | Relance, Mise en demeure, Congé — Vente, Congé — Travaux |
| `{type_bail}` | Type de bail (Bail classique, AIS (social)…) | Congé — Vente, Congé — Travaux |
| `{debut_bail}` | Date de début d’occupation | Congé — Vente, Congé — Travaux |
| `{compte}` | « le compte BE… » ou « le compte habituel » | Relance, Mise en demeure |
| `{lignes_impayes}` | Liste des loyers impayés (une ligne par mois) | Relance, Mise en demeure |
| `{nb_impayes}` | Nombre de loyers impayés | — |
| `{total_du}` | Total restant dû | Relance, Mise en demeure |
| `{date_limite}` | Date limite de régularisation (relance, mise en demeure) | Relance, Mise en demeure |
| `{motif}` | Motif du congé (vente du bien, travaux) avec précisions | Congé — Vente, Congé — Travaux |
| `{motif_titre}` | Motif du congé (Vente du bien, Travaux) | Congé — Vente, Congé — Travaux |
| `{date_fin_bail}` | Date de fin du bail | Congé — Vente, Congé — Travaux |
| `{details}` | Précisions saisies pour le congé | — |
| `{paragraphe_pratique}` | Paragraphe pratique du congé (visites ou travaux) | Congé — Vente, Congé — Travaux |
<!-- AUTO:VARIABLES:END -->

## Annexe B — Catégories par défaut

Les natures ci-dessous sont proposées par défaut ; l’interface les complète avec les natures déjà présentes dans les opérations et les récurrences.

<!-- AUTO:CATEGORIES:START -->
**Recettes** : `Salaire`, `Chèques-repas`, `Location`, `Remboursement`, `Cadeau`, `Épargne`, `Transfert`, `Autre`, `À classer`.

**Dépenses** : `Logement`, `Énergie`, `Assurances`, `Santé`, `École`, `Courses`, `Transport`, `Épargne`, `Loisirs`, `Activités`, `Voyages`, `Entretien`, `Impôts`, `Crédit`, `Famille`, `Vêtements`, `Autre`, `À classer`.
<!-- AUTO:CATEGORIES:END -->

## Annexe C — Catalogue des tests

<!-- AUTO:TESTS:START -->
Total : **135 tests** (`BudgetAppTests` · `AuthTests` · `DocumentationTests` · `DemoModeTests` · `ToolboxCalculatorTests` · `MultiClientTests`).

| Classe | Test |
| --- | --- |
| `BudgetAppTests` | `test_import_parser_recognizes_shifted_month_columns_and_sections` |
| `BudgetAppTests` | `test_split_transaction_is_reflected_in_dashboard_categories` |
| `BudgetAppTests` | `test_dashboard_periods_year_semester_quarter_and_month` |
| `BudgetAppTests` | `test_dashboard_account_balance_includes_the_opening_amount` |
| `BudgetAppTests` | `test_recurring_generation_is_idempotent_for_a_month` |
| `BudgetAppTests` | `test_recurring_generation_for_quarter_and_year` |
| `BudgetAppTests` | `test_recurring_generation_detects_amount_difference_and_updates_on_confirmation` |
| `BudgetAppTests` | `test_editing_recurring_model_does_not_change_existing_occurrences` |
| `BudgetAppTests` | `test_month_summary_compares_income_expense_and_previous_month` |
| `BudgetAppTests` | `test_member_profile_fields_are_saved_and_updateable` |
| `BudgetAppTests` | `test_member_social_situation_pay_primes_career_and_medians` |
| `BudgetAppTests` | `test_member_school_path_languages_projects_and_generative_cv` |
| `BudgetAppTests` | `test_savings_accounts_for_common_and_member` |
| `BudgetAppTests` | `test_current_accounts_belong_to_members_and_are_counted_separately` |
| `BudgetAppTests` | `test_savings_account_number_and_status` |
| `BudgetAppTests` | `test_savings_subtotal_by_type_for_a_member` |
| `BudgetAppTests` | `test_operations_accounts_designation_and_labels` |
| `BudgetAppTests` | `test_sync_operations_account_balance_with_current_month` |
| `BudgetAppTests` | `test_members_can_be_reordered` |
| `BudgetAppTests` | `test_forecast_balance_uses_pending_operations_of_imputed_month` |
| `BudgetAppTests` | `test_savings_accounts_can_be_reordered_and_current_account_comes_first` |
| `BudgetAppTests` | `test_property_multiple_owners_and_member_archive` |
| `BudgetAppTests` | `test_real_estate_property_crud_with_loan_and_inheritance` |
| `BudgetAppTests` | `test_real_estate_property_validation` |
| `BudgetAppTests` | `test_transactions_can_be_filtered_by_nature_and_origin` |
| `BudgetAppTests` | `test_transactions_list_shows_expenses_first_sorted_by_date` |
| `BudgetAppTests` | `test_import_preview_then_commit_does_not_duplicate_rows` |
| `BudgetAppTests` | `test_property_extended_fields_house_apartment_and_terrain` |
| `BudgetAppTests` | `test_property_features_peb_and_energy_sources` |
| `BudgetAppTests` | `test_property_standing_kitchen_and_auxiliary_areas` |
| `BudgetAppTests` | `test_property_extended_field_validation` |
| `BudgetAppTests` | `test_geocode_route_uses_nominatim_and_fills_location` |
| `BudgetAppTests` | `test_geocoder_avoids_duplicate_country_and_completes_nis_by_reverse` |
| `BudgetAppTests` | `test_market_estimate_route_with_recent_data` |
| `BudgetAppTests` | `test_market_estimate_uses_features_and_purchase_price` |
| `BudgetAppTests` | `test_property_purchase_year_validation` |
| `BudgetAppTests` | `test_market_estimate_route_uses_reverse_geocoding_and_reports_errors` |
| `BudgetAppTests` | `test_auto_recurring_creates_current_month_once_and_respects_manual_entries` |
| `BudgetAppTests` | `test_future_operations_can_be_recorded_and_viewed` |
| `BudgetAppTests` | `test_month_opening_balance_defaults_to_zero_and_can_be_adjusted` |
| `BudgetAppTests` | `test_transaction_account_default_and_inline_change` |
| `BudgetAppTests` | `test_transfers_between_household_accounts_do_not_affect_totals` |
| `BudgetAppTests` | `test_transfer_feeding_current_account_counts_as_income` |
| `BudgetAppTests` | `test_transfer_debits_source_and_credits_destination` |
| `BudgetAppTests` | `test_recurring_and_import_use_default_account` |
| `BudgetAppTests` | `test_property_finance_fields_loan_amounts_and_rental_charges` |
| `BudgetAppTests` | `test_rental_management_tenants_history_indexation_and_deposit` |
| `BudgetAppTests` | `test_property_bedrooms_field_validation_and_persistence` |
| `BudgetAppTests` | `test_rental_manager_and_agency_history_kept` |
| `BudgetAppTests` | `test_settings_theme_and_email_configuration` |
| `BudgetAppTests` | `test_health_index_helper_owner_account_and_tenancy_payment_fields` |
| `BudgetAppTests` | `test_rental_tracking_payments_alerts_and_letters` |
| `BudgetAppTests` | `test_rent_payable_auto_and_landlord_adjustment` |
| `BudgetAppTests` | `test_rent_year_archive_tile_unpaid_months_and_unarchive` |
| `BudgetAppTests` | `test_rental_letter_templates_are_editable_and_used_for_send` |
| `BudgetAppTests` | `test_settings_color_palettes` |
| `BudgetAppTests` | `test_settings_custom_palette` |
| `BudgetAppTests` | `test_operation_categories_management_duplicates_synonyms_and_force` |
| `BudgetAppTests` | `test_transaction_filter_options_follow_selected_month` |
| `BudgetAppTests` | `test_rental_charges_editable_from_tenancy_management` |
| `BudgetAppTests` | `test_rent_first_month_prorated_by_days` |
| `BudgetAppTests` | `test_rent_expected_includes_apartment_charges` |
| `BudgetAppTests` | `test_rent_reminder_tolerance_and_payment_line_visibility` |
| `BudgetAppTests` | `test_transaction_can_be_turned_into_recurring` |
| `BudgetAppTests` | `test_loan_management_schedule_and_payments` |
| `BudgetAppTests` | `test_loan_rates_zero_and_validation` |
| `BudgetAppTests` | `test_renting_financement_and_buyout` |
| `BudgetAppTests` | `test_renting_first_rent_htva_and_vat_ttc` |
| `BudgetAppTests` | `test_renting_rate_from_rent_taux_formula_and_split` |
| `BudgetAppTests` | `test_auto_recurring_empty_month_creates_pending_and_validation_counts_totals` |
| `BudgetAppTests` | `test_transaction_can_be_edited` |
| `BudgetAppTests` | `test_pivot_day_and_next_month_imputation` |
| `BudgetAppTests` | `test_current_month_follows_pivot_day` |
| `BudgetAppTests` | `test_next_month_imputation_is_pending_until_validated` |
| `BudgetAppTests` | `test_prepare_next_month_creates_pending_occurrences_only_for_auto_recurring` |
| `BudgetAppTests` | `test_recurring_cadence_monthly_or_once` |
| `BudgetAppTests` | `test_operations_year_selection_filters_list_and_month_summary` |
| `BudgetAppTests` | `test_household_projects_budget_steps_overshoot_and_adequacy` |
| `BudgetAppTests` | `test_project_follow_up_statuses_automation_trips_and_sidebar_options` |
| `BudgetAppTests` | `test_trip_is_a_project_synced_with_funds_analysis` |
| `BudgetAppTests` | `test_member_portrait_and_cartoon_style` |
| `BudgetAppTests` | `test_household_pets_are_limited_to_classic_animals` |
| `BudgetAppTests` | `test_health_practitioners_and_member_medical_timeline` |
| `BudgetAppTests` | `test_health_sidebar_option` |
| `BudgetAppTests` | `test_insurance_companies_policies_history_and_overview` |
| `BudgetAppTests` | `test_leisure_activities_history_and_budget_comparison` |
| `BudgetAppTests` | `test_household_events_and_member_departure_are_traced` |
| `BudgetAppTests` | `test_navigation_grouped_and_dedicated_accounts_view` |
| `BudgetAppTests` | `test_sidebar_families_collapsible` |
| `BudgetAppTests` | `test_assistant_budget_avis_tendances_et_statistiques_annuelles` |
| `BudgetAppTests` | `test_alertes_systeme_calculees_et_extinction` |
| `BudgetAppTests` | `test_sauvegarde_creation_liste_telechargement_et_suppression` |
| `BudgetAppTests` | `test_sauvegarde_automatique_frequence_et_retention` |
| `BudgetAppTests` | `test_restauration_depuis_le_serveur_et_depuis_un_fichier` |
| `BudgetAppTests` | `test_alerte_sauvegarde_absente_en_echec_et_en_retard` |
| `BudgetAppTests` | `test_interface_sauvegarde_presente_dans_les_parametres` |
| `AuthTests` | `test_auth_requires_login_session_csrf_and_logout` |
| `AuthTests` | `test_login_page_shows_demo_link_when_configured` |
| `AuthTests` | `test_auth_password_change_invalidates_other_sessions` |
| `AuthTests` | `test_auth_google_flow_and_allowlist` |
| `AuthTests` | `test_auth_secure_cookie_follows_scheme_and_public_origin` |
| `DocumentationTests` | `test_analysis_matches_source_code` |
| `DocumentationTests` | `test_pdf_is_present_and_valid` |
| `DocumentationTests` | `test_markdown_contains_key_sections_and_glossary` |
| `DocumentationTests` | `test_auto_blocks_are_filled` |
| `DemoModeTests` | `test_base_demo_est_dediee_et_verrouillee` |
| `DemoModeTests` | `test_jeu_de_donnees_complet_et_coherent` |
| `DemoModeTests` | `test_ecran_de_connexion_demo_sans_mot_de_passe` |
| `DemoModeTests` | `test_tous_les_ecrans_sont_consultables` |
| `DemoModeTests` | `test_aucune_ecriture_n_est_possible` |
| `DemoModeTests` | `test_session_etrangere_refusee_et_deconnexion` |
| `ToolboxCalculatorTests` | `test_priorites_et_parentheses` |
| `ToolboxCalculatorTests` | `test_signes_decimale_et_erreurs` |
| `ToolboxCalculatorTests` | `test_conversion_des_saisies` |
| `ToolboxCalculatorTests` | `test_boite_a_outils_presente_et_sans_reseau` |
| `MultiClientTests` | `test_annuaire_creation_compte_et_session` |
| `MultiClientTests` | `test_connexion_refusee_mauvais_mot_de_passe_ou_compte_inconnu` |
| `MultiClientTests` | `test_espace_suspendu_refuse_la_connexion_et_les_sessions` |
| `MultiClientTests` | `test_isolation_des_bases_entre_deux_espaces` |
| `MultiClientTests` | `test_la_session_ne_donne_pas_acces_a_un_autre_espace` |
| `MultiClientTests` | `test_sauvegardes_par_espace` |
| `MultiClientTests` | `test_super_admin_voit_administration_et_pas_l_inverse` |
| `MultiClientTests` | `test_admin_cree_un_espace_et_son_compte` |
| `MultiClientTests` | `test_gestion_comptes_depuis_l_administration` |
| `MultiClientTests` | `test_demande_d_espace_depuis_l_ecran_de_connexion` |
| `MultiClientTests` | `test_facturation_abonnement_et_versements` |
| `MultiClientTests` | `test_ticket_client_echange_avec_l_editeur_et_isolation` |
| `MultiClientTests` | `test_nouveautes_et_aide_sont_servies` |
| `MultiClientTests` | `test_outil_de_migration_reprend_le_mot_de_passe_et_garde_l_original` |
| `MultiClientTests` | `test_echeancier_retard_et_paiement_affecte_au_plus_ancien` |
| `MultiClientTests` | `test_modifier_le_montant_cree_une_periode_tarifaire` |
| `MultiClientTests` | `test_relance_email_pdf_et_journal` |
| `MultiClientTests` | `test_abonnement_sans_debut_ni_tarif_historise_est_signale_incomplet` |
| `MultiClientTests` | `test_facturation_reservee_au_super_admin` |
| `MultiClientTests` | `test_interface_contenu_aide_nouveautes_support` |
<!-- AUTO:TESTS:END -->
