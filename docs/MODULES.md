# Modules internes de GestiMénage

Note d'architecture issue de la discussion du 26 décembre 2026 et de
l'issue GitHub n°2. Le premier module livré en prototype est **Vacances**.

## Principe

GestiMénage reste un cœur stable : authentification, foyers, comptes,
opérations, catégories, budgets, paramètres et sauvegarde. Les domaines
spécifiques grandissent comme **modules internes enfichables**, activables
par foyer, plutôt que d'alourdir le cœur.

Ce ne sont pas des plugins tiers : seuls les modules présents dans la
liste blanche `ALLOWED_MODULES` de `plugins/__init__.py`, livrés avec
l'application, peuvent être chargés. Aucun code téléchargé n'est exécuté.

## Contrat d'un module

Un module est un paquet Python sous `plugins/<id>/` qui fournit :

- `MANIFEST` : identifiant, libellé, version, version du cœur requise
  (`core_requires`, par exemple `>=1.6.0,<2.0.0`), description,
  activation par défaut, entrée de menu et réglages ;
- `init_schema(db)` : création idempotente de ses tables, préfixées par
  l'identifiant du module (`vacances_voyages`, `vacances_depenses`) et
  portant toutes un `household_id` ;
- `create_blueprint(context)` : un Blueprint Flask avec ses pages et son
  API.

Le `context` (`plugins.ModuleContext`) expose uniquement les services du
cœur nécessaires : connexion à la base du foyer actif, activation du
module, identifiant du foyer, mode démo, jeton CSRF et lecture des
opérations de dépense. **Un module n'écrit jamais directement dans les
tables du cœur.** Pour rattacher une dépense, Vacances relie une opération
existante ; le montant reste compté une seule fois.

Un module qui échoue à s'importer, dont le manifeste est incohérent ou
dont la version du cœur est incompatible est signalé dans les journaux et
dans Paramètres > Modules, sans empêcher le cœur de démarrer.

## Activation par foyer

L'activation vit dans les réglages de la base du foyer
(`modules_enabled`). En multi-clients, chaque espace a donc ses propres
modules. Un module désactivé disparaît du menu et de la Vue d'ensemble,
ses routes répondent 403, et ses données sont conservées pour une
réactivation ultérieure.

En mode démo, un module marqué `demo_enabled` est consultable en lecture
seule : la garde du cœur refuse toute écriture et SQLite est ouvert en
lecture seule.

## Module Vacances (prototype 0.1.0)

- Liste des voyages du foyer et création : titre, destination, dates,
  participants, budget prévisionnel, notes.
- Fiche voyage : budget prévu, dépensé calculé depuis les opérations
  rattachées, reste et jauge.
- Rattachement et détachement d'opérations de dépense existantes ; une
  opération ne peut être rattachée qu'à un seul voyage.
- Tuile « Prochain voyage » sur la Vue d'ensemble quand le module est actif.
- Tables `vacances_voyages` et `vacances_depenses`, isolées par
  `household_id` en plus de la séparation des bases par foyer.

Le module complète la section **Voyages** existante (historique et projet
lié) sans la remplacer : Vacances suit le voyage comme un budget alimenté
par de vraies opérations. La convergence des deux écrans est une question
ouverte avant toute mise en production.

## Limites du prototype

- Pas de modification ni de suppression d'un voyage après création.
- Pas de répartition entre participants, documents, checklist ni rappels.
- Pas de création d'opération depuis le module : on rattache l'existant.
- Pas de plugins tiers, pas de marketplace, pas de signature de code.
- L'écran du module est une page autonome dans le style du projet, pas
  encore une vue intégrée à l'application monopage.

## Ajouter un module

1. Créer `plugins/<id>/` avec manifeste, schéma préfixé et Blueprint.
2. Ajouter l'identifiant à la liste blanche `ALLOWED_MODULES`.
3. Ajouter le paquet à l'image Docker si nécessaire (déjà couvert par
   `COPY plugins ./plugins`).
4. Écrire les tests de contrat : activation/désactivation, isolation
   entre foyers, mode démo, parcours principal.
5. Documenter le module ici et dans le journal des versions.
